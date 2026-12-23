//! The LEZ side: what the tool reads from a zone, the calls it builds (claim, burn), the checks it
//! runs before sending — the bridge program's own check functions from `ferrata-lez-bridge-wire`,
//! so a refusal names the code the program would exit with — and submission through LEZ's own
//! wallet library to a sequencer endpoint.

use std::collections::HashSet;
use std::path::{Path, PathBuf};

use anyhow::{anyhow, bail, ensure, Context as _, Result};
use borsh::BorshDeserialize as _;
#[cfg(feature = "lez-wallet")]
use common::transaction::LeeTransaction;
use ferrata_bridge_core::{
    chain_id_u256,
    inbound::{self, DestKind, OwnedDeposit},
    outbound::{BurnNote, PublishedBurn, ReleaseTarget},
    BridgeKeys, Hash,
};
use ferrata_lez_bridge_wire::{
    self as bw, burn_actor, burn_seed, config_actor, config_seed, holder_actor, holder_seed, nullifier_actor,
    own_actor, root_actor, token_actor, token_seed, BridgeMessage, BridgeState, HolderState, RootState, TokenState,
};
use lee::AccountId;
use lee_core::{account::Actor, program::PdaSeed};
#[cfg(feature = "lez-wallet")]
use sequencer_service_rpc::SequencerClient;
#[cfg(feature = "lez-wallet")]
use wallet::{AccountIdentity, AccountMention, WalletCore, WalletSequencerClient as _};

use ferrata_wallet::claim;
use ferrata_wallet::deployed::{self, BridgeProgram};

#[cfg(feature = "lez-wallet")]
use crate::seed::{Seed, DEFAULT_GAP};
use crate::{codes::program_refusal, hx, units::u128_to_word};

/// The span of a block-range read, the live driver's (`lez/live/driver/src/span.rs`): halved on an error (LEZ's RPC
/// refuses an answer above 10 MiB, -32008 "Response is too big"), grown back after clean calls.
#[path = "../../lez/live/driver/src/span.rs"]
pub mod span;

/// The blocks one call of LEZ's wallet asks for while it syncs (its config's `seq_block_poll_max_amount`, LEZ's own
/// default): the cap [`Sequencer::sync_wallet`] halves from on an error and grows back to.
pub const WALLET_BLOCK_SPAN: u64 = 100;

/// How many unused burn counters end a burn scan (a counter is used once its tag is on the zone, applied or refused:
/// `scan::burns_past`).
pub const BURN_GAP: u64 = 20;

/// The `burn_index` of a note in [`History::refused_burns`]: a refused burn has no burn leaf.
pub const REFUSED: u64 = u64::MAX;

/// Which configuration of which bridge program, and the vault it pairs with (shared with
/// `ferrata_bridge_module` through `ferrata-wallet`).
pub use ferrata_wallet::Context;

/// What names a public account LEZ may admit: its public key up to v0.4.0-rc3; from v0.4.0 its initial key state
/// (LEZ #1135: an account's id is its nonce-0 key's).
#[cfg(not(feature = "lez-040"))]
pub type AdmissionKey = lee::PublicKey;
#[cfg(feature = "lez-040")]
pub type AdmissionKey = lee_core::signing_key::SigningKeyState;

/// One account a call declares.
#[derive(Clone, Debug)]
pub enum Mention {
    /// A PDA of the bridge program.
    Pda { actor: Actor, seed: PdaSeed },
    /// A public account that signs the call (a burn's holder).
    Signer(Actor),
    /// A public account named with its admission key when it may not exist yet (LEZ admits a new
    /// account on evidence). A claim credits `holder(account)` PDAs, named as [`Mention::Pda`].
    Other(Actor, Option<AdmissionKey>),
    /// The claimant's own private account, the root of a private claim.
    PrivateSelf(Actor),
}

impl Mention {
    pub fn actor(&self) -> Actor {
        match self {
            Mention::Pda { actor, .. }
            | Mention::Signer(actor)
            | Mention::Other(actor, _)
            | Mention::PrivateSelf(actor) => *actor,
        }
    }
}

impl From<ferrata_wallet::Mention> for Mention {
    fn from(m: ferrata_wallet::Mention) -> Self {
        match m {
            ferrata_wallet::Mention::Pda { actor, seed } => Mention::Pda { actor, seed },
            ferrata_wallet::Mention::Signer(actor) => Mention::Signer(actor),
            ferrata_wallet::Mention::PrivateSelf(actor) => Mention::PrivateSelf(actor),
            ferrata_wallet::Mention::Public(actor) => Mention::Other(actor, None),
        }
    }
}

/// A refusal of the shared wallet code as the tool reports it (with the program's code and meaning).
pub fn refused(r: ferrata_wallet::Refusal) -> anyhow::Error {
    match r {
        ferrata_wallet::Refusal::Program { code, detail } => anyhow!(program_refusal(u32::from(code), detail)),
        ferrata_wallet::Refusal::Wallet(detail) => anyhow!(detail),
    }
}

/// A call of the bridge program, ready to sign and send.
#[derive(Clone, Debug)]
pub struct LezCall {
    pub what: String,
    pub mentions: Vec<Mention>,
    pub root_index: usize,
    pub message: BridgeMessage,
    /// The bytes sent in place of `message`'s own encoding, for a program that reads another layout: a claim to the test
    /// network's `ferrata_bridge_b1` (`ferrata_wallet::deployed`). `None`: `message` as this tree's program reads it.
    pub wire: Option<Vec<u8>>,
}

impl LezCall {
    /// The bytes the bridge program receives.
    pub fn bytes(&self) -> Result<Vec<u8>> {
        match &self.wire {
            Some(w) => Ok(w.clone()),
            None => Ok(borsh::to_vec(&self.message)?),
        }
    }
}

/// One applied public call of the bridge program, in chain order.
#[derive(Clone, Debug)]
pub struct Applied {
    pub to: Actor,
    pub message: Vec<u8>,
}

/// What a zone's blocks hold for `program`, read in one pass ([`Ledger::included`]).
#[derive(Clone, Debug, Default)]
pub struct Included {
    /// [`Ledger::applied`].
    pub applied: Vec<Applied>,
    /// The calls whose root is an actor of `program` in transactions a block includes though they were refused: LEZ
    /// keeps a refused (charged) transaction in its block, and lists its position in the block's `reverted`
    /// (`lez-v03-return/STAGE2.md`, "block body"). A refused public call's message is in the clear; a refused private
    /// transaction gives what it delivers in the clear (a private burn's note). A refused plaintext `Claim` has
    /// published its witness all the same (RFP-022 F.8).
    pub refused: Vec<Applied>,
    /// The public accounts named by applied privacy-preserving transactions (a private claim names its nullifier
    /// account there).
    pub touched: HashSet<AccountId>,
}

/// What a zone serves the tool: applied calls, actor states, submission.
#[allow(async_fn_in_trait)]
pub trait Ledger {
    /// Every applied (not reverted) public call whose root is an actor of `program`, in chain order.
    async fn applied(&self, program: AccountId) -> Result<Vec<Applied>>;
    /// `applied`, the refused public calls to `program` its blocks include, and the public accounts named by applied
    /// privacy-preserving transactions, read in the same pass where the ledger can. Only `applied` by default.
    async fn included(&self, program: AccountId) -> Result<Included> {
        Ok(Included { applied: self.applied(program).await?, ..Included::default() })
    }
    /// The bridge state of `actor` (empty if none).
    async fn actor_state(&self, actor: Actor) -> Result<Vec<u8>>;
    /// The image id the zone's program loader names for the program at `program` (its header), where the ledger is a
    /// zone with a loader (a sequencer); `None` for an in-process zone, which runs this tree's program.
    async fn bridge_image(&self, program: AccountId) -> Result<Option<[u8; 32]>> {
        let _ = program;
        Ok(None)
    }
    /// Refuses, before anything is proven, journalled or asked of a relayer, a private call's program binary that is
    /// not the program the zone runs at `program` (the sequencer would refuse the proof). Nothing to check without a
    /// loader (an in-process zone runs this tree's program).
    async fn check_bridge_binary(&self, program: AccountId) -> Result<()> {
        let _ = program;
        Ok(())
    }
    /// Sign and send `call`; returns the transaction hash (hex).
    async fn submit(&mut self, call: &LezCall) -> Result<String>;
    /// The wallet's own view of its private account `id`, decrypted from the zone (LEZ's wallet
    /// syncs and decrypts it); `None` if the wallet does not know it.
    async fn private_account(&mut self, _id: AccountId) -> Result<Option<lee::Account>> {
        Ok(None)
    }
    /// Makes a gas drop's one-time account the fee payer of the next private transaction (bridge.md §6):
    /// the one-time private account for `ask.nullifier` (made now, or the one an earlier run recorded),
    /// the gas-drop receipt proven and handed to the relayer's inbox with that account's public keys, and
    /// the relayer's credit, sealed to it, awaited. A sequencer's wallet only.
    async fn gas_drop_fee_payer(&mut self, ask: &GasDropAsk) -> Result<GasDropDone> {
        let _ = ask;
        bail!("a gas drop needs a LEZ sequencer and its wallet (--sequencer)")
    }
    /// Makes the private account `id` (in the wallet) the fee payer of the next private transaction: a gas drop's
    /// one-time account whose credit an earlier claim swept, paying a private burn's fee from what it left.
    async fn set_private_fee_payer(&mut self, id: AccountId) -> Result<()> {
        let _ = id;
        bail!("a private fee payer needs a LEZ sequencer and its wallet (--sequencer)")
    }
}

/// What a claim asks of a relayer's gas drop ([`Ledger::gas_drop_fee_payer`]).
#[derive(Clone, Debug)]
pub struct GasDropAsk {
    /// The claim's witness under its imported root, with the configuration's chain and vault.
    pub claim: ferrata_bridge_core::encoding::ClaimInput,
    /// The claim's nullifier `N` (the relayer sends one credit per `N`).
    pub nullifier: Hash,
    /// The relayer's LEZ account: named in the receipt and in the claim, which pays it the relay fee.
    pub relayer: Hash,
    /// The relayer's inbox: a directory the job is written to, or a URL it is posted to (the network's relayer,
    /// `crate::gasdrop_net`).
    pub inbox: crate::gasdrop_net::Inbox,
    /// The gas-drop guest (ELF), proven over the receipt's input.
    pub elf: std::path::PathBuf,
    /// The record of this wallet's drops (`N` -> its one-time account and the job handed to each relayer asked),
    /// beside LEZ's wallet: a run killed after handing the job over asks nothing new of that relayer when it runs
    /// again; a run naming another relayer reuses the one-time account and hands that relayer a receipt of its own.
    pub record: std::path::PathBuf,
    /// How long to wait for the relayer's credit.
    pub wait_secs: u64,
}

/// A gas drop ready to pay a claim's fee.
#[derive(Clone, Debug)]
pub struct GasDropDone {
    pub one_time: AccountId,
    /// The credit pending to the one-time account (native LEZ).
    pub credit: u128,
    /// Whether that credit is sealed (its amount and recipient encrypted on the zone).
    pub sealed: bool,
    /// Where the job went (a file, or the inbox URL and the job's name there; `None`: an earlier run had handed it
    /// over).
    pub job: Option<String>,
    /// Other relayers an earlier run asked for this `N` (their LEZ accounts, hex), whose credit had not come.
    pub asked_before: Vec<String>,
    /// The one-time account was made by an earlier run, recorded for this `N`.
    pub resumed: bool,
    pub prove_secs: Option<f64>,
    pub secs: f64,
}

/// The bridge program's calls a privacy-preserving transaction makes in the clear: its public root,
/// if any, and its `PrivateToPublic` deliveries to the program's actors (a private burn's note
/// reaches `token(cid, token)` this way; the checkpoint counts the same calls).
pub fn visible_calls(tx: &lee::PrivacyPreservingTransaction, program: AccountId) -> Vec<Applied> {
    let execution = &tx.message.execution;
    let mut out = Vec::new();
    if let Some(root) = &execution.public_root {
        if root.to.program_account_id == program {
            out.push(Applied { to: root.to, message: root.message.clone() });
        }
    }
    for step in &execution.boundary {
        if let lee_core::execution_state::BoundaryStep::PrivateToPublic(d) = step {
            if d.envelope.to.program_account_id == program {
                out.push(Applied { to: d.envelope.to, message: d.envelope.message.clone() });
            }
        }
    }
    out
}

/// The amount of `token` under `ctx`'s configuration in a holder's bridge state (0 if none).
pub fn holding_in(state: &[u8], ctx: &Context, token: &[u8; 20]) -> u128 {
    match BridgeState::try_from_slice(state) {
        Ok(BridgeState::Holder(HolderState { holdings, .. })) => {
            holdings.iter().find(|h| h.config_id == ctx.cid && h.token == *token).map_or(0, |h| h.amount)
        }
        _ => 0,
    }
}

/// The bridge state of `actor`, if any.
pub async fn read<L: Ledger>(ledger: &L, actor: Actor) -> Result<Option<BridgeState>> {
    let bytes = ledger.actor_state(actor).await?;
    if bytes.is_empty() {
        return Ok(None);
    }
    Ok(Some(BridgeState::try_from_slice(&bytes).map_err(|e| anyhow!("the actor's state is not a bridge state: {e}"))?))
}

/// What the tool learns from the zone's public history in one pass (no per-item query).
#[derive(Clone, Debug, Default)]
pub struct History {
    /// Leaf counts of the imported roots of this configuration.
    pub roots: Vec<u64>,
    /// Each import of this configuration in order of application: (leaf count, the record slot it read).
    pub imports: Vec<(u64, u64)>,
    /// Published burn notes of this configuration, by burn index (order of application).
    pub burns: Vec<PublishedBurn>,
    /// Burn notes of this configuration in transactions a block includes though they were refused (`burn_index`
    /// [`REFUSED`]): nothing was burnt, but each tag is used, its memo public in its block.
    pub refused_burns: Vec<PublishedBurn>,
    /// Nullifiers of plaintext claims against this vault.
    pub claimed: HashSet<Hash>,
    /// The nonces of applied public `Echo` calls of the program (rule (A)'s beacons, whoever sent them).
    pub echoes: HashSet<Hash>,
    /// The deposit leaves (`inbound::deposit_leaf`) that plaintext claims have published, under any configuration of
    /// the program, applied or refused (a witness names its leaf index and `s`, and a refused transaction stays in its
    /// block): they leave every private claim's anonymity set (F.8, `ferrata_wallet::claim::anonymity_set`). Another
    /// vault's leaves match none of this vault's deposits.
    pub opened: HashSet<Hash>,
    /// Public accounts named by applied privacy-preserving transactions: the nullifier accounts of
    /// private claims among them.
    pub touched_privately: HashSet<AccountId>,
}

/// Reads the history of `ctx`'s configuration from `applied`.
pub fn history(ctx: &Context, applied: &[Applied]) -> History {
    let mut h = History::default();
    let chain = chain_id_u256(ctx.chain_id);
    for call in applied.iter().filter(|c| c.to.program_account_id == ctx.program) {
        // A plaintext claim of either layout (the test network's B1 names a fee range): `deployed::decode_claim`.
        if let Some(c) = deployed::decode_claim(&call.message).filter(|c| !c.private) {
            let Some(leaf) = published_leaf(&c.witness) else { continue };
            h.opened.insert(leaf);
            if c.config_id == ctx.cid {
                let fid = inbound::deposit_id(&chain, &ctx.vault, c.witness.leaf_index, &leaf);
                h.claimed.insert(inbound::nullifier(&c.witness.s, &fid));
            }
            continue;
        }
        let Ok(message) = BridgeMessage::try_from_slice(&call.message) else { continue };
        match message {
            BridgeMessage::ImportRoot { config_id, leaf_count, record_slot, .. } if config_id == ctx.cid => {
                h.roots.push(leaf_count);
                h.imports.push((leaf_count, record_slot));
            }
            BridgeMessage::Burn { config_id, r, memo, mac, token, amount, c_out } if config_id == ctx.cid => {
                let burn_index = h.burns.len() as u64;
                h.burns.push(PublishedBurn { burn_index, note: BurnNote { r, memo, mac, token, amount, c_out } });
            }
            BridgeMessage::Echo { nonce } => {
                h.echoes.insert(nonce);
            }
            _ => {}
        }
    }
    h.roots.sort_unstable();
    h.roots.dedup();
    h
}

/// The deposit leaf a plaintext claim's witness names (`None` for a destination kind no deposit has).
fn published_leaf(w: &ferrata_lez_bridge_wire::ClaimWitness) -> Option<Hash> {
    let kind = DestKind::from_byte(w.kind)?;
    let c = inbound::commitment(&w.s, kind, &w.dest);
    Some(inbound::deposit_leaf(w.leaf_index, &w.depositor, &w.token, &w.amount, &c))
}

impl History {
    /// Adds what refused calls (`Included::refused`) published: a refused plaintext `Claim`, under any configuration
    /// of the program, names its deposit as an applied one does, so its leaf joins `opened`; it spends no nullifier
    /// (the deposit stays claimable). A refused `Burn` of this configuration burnt nothing, but its tag is used (its
    /// memo is public in the block): it joins `refused_burns`. Nothing else of a refused call counts.
    pub fn note_refused(&mut self, ctx: &Context, refused: &[Applied]) {
        for call in refused.iter().filter(|c| c.to.program_account_id == ctx.program) {
            if let Some(c) = deployed::decode_claim(&call.message).filter(|c| !c.private) {
                self.opened.extend(published_leaf(&c.witness));
                continue;
            }
            match BridgeMessage::try_from_slice(&call.message) {
                Ok(BridgeMessage::Burn { config_id, r, memo, mac, token, amount, c_out }) if config_id == ctx.cid => {
                    self.refused_burns.push(PublishedBurn {
                        burn_index: REFUSED,
                        note: BurnNote { r, memo, mac, token, amount, c_out },
                    });
                }
                _ => {}
            }
        }
    }

    /// The first burn counter of `keys` after the last one this history shows used, applied or refused, found as a
    /// recovery from the seed finds it (gap [`BURN_GAP`]).
    pub fn next_burn_counter(&self, keys: &BridgeKeys, ctx: &Context) -> u64 {
        let all: Vec<PublishedBurn> = self.burns.iter().chain(&self.refused_burns).copied().collect();
        ferrata_bridge_core::outbound::view_burns(&keys.view, &ctx.cid, &all, BURN_GAP).1
    }
}

/// The history of `ctx`'s configuration, private claims and refused plaintext claims included, from one pass over the
/// zone.
pub async fn history_of<L: Ledger>(ledger: &L, ctx: &Context) -> Result<History> {
    let included = ledger.included(ctx.program).await?;
    let mut h = history(ctx, &included.applied);
    h.note_refused(ctx, &included.refused);
    h.touched_privately = included.touched;
    Ok(h)
}

/// Whether the deposit with nullifier `n` is claimed in `history`: by a plaintext claim, or by a
/// private one, whose public part names `nullifier(cid, chain, vault, N)`. Matched locally: no per-item query.
pub fn is_claimed(ctx: &Context, history: &History, n: &Hash) -> bool {
    history.claimed.contains(n)
        || history
            .touched_privately
            .contains(&nullifier_actor(ctx.program, &ctx.cid, ctx.chain_id, &ctx.vault, n).account_id)
}

async fn token_state<L: Ledger>(ledger: &L, ctx: &Context, token: &[u8; 20]) -> Result<TokenState> {
    match read(ledger, token_actor(ctx.program, &ctx.cid, token)).await? {
        Some(BridgeState::Token(t)) => Ok(t),
        None => bail!(program_refusal(251, "checked before sending: no token(cid, token) account")),
        Some(other) => bail!("token(cid, token) holds another state: {other:?}"),
    }
}

/// Review M-1: the configuration `config(cid)` the zone holds is the one the tool reads on Ethereum. A burn binds
/// `ctx.chain_id` and `ctx.vault` into `COut`, and `ctx.chain_id` is what the Ethereum RPC says (`eth_chainId`): an RPC
/// of another chain (a local anvil's 31337; a fork started with another `--chain-id`: an anvil fork reports the forked
/// chain's id unless told otherwise) that returns the real vault's `lezConfigId` would make a burn that no release can
/// open. Refuses unless `config(cid)` is paired (`Ready`), is the
/// configuration of this program with this id, and names this chain and this vault.
pub async fn check_pairing<L: Ledger>(ledger: &L, ctx: &Context) -> Result<()> {
    let cid = hx(&ctx.cid);
    let config = match read(ledger, config_actor(ctx.program, &ctx.cid)).await? {
        Some(BridgeState::Config(bw::ConfigState::Ready { config, .. })) => config,
        Some(BridgeState::Config(_)) => bail!("the zone's configuration {cid} is not paired with its vault yet: nothing can be sent under it"),
        Some(other) => bail!("config(cid) of {cid} holds another state: {other:?}"),
        None => bail!(
            "the zone has no configuration {cid} (the vault's lezConfigId) at the bridge program {}: check --bridge-account, --vault and --sequencer",
            hx(ctx.program.value())
        ),
    };
    ensure!(
        config.id(ctx.program) == ctx.cid,
        "config(cid) at {cid} is not the configuration {cid} of the bridge program {}: refusing to go on",
        hx(ctx.program.value())
    );
    ensure!(
        config.evm_chain_id == ctx.chain_id,
        "the zone's configuration {cid} pairs with chain {}, but the Ethereum RPC serves chain {}: refusing to go on (a burn \
         binds the chain into COut, and no release could open it; use an RPC of chain {})",
        config.evm_chain_id,
        ctx.chain_id,
        config.evm_chain_id
    );
    ensure!(
        config.vault == ctx.vault,
        "the zone's configuration {cid} pairs with the vault {}, not {}: refusing to go on",
        hx(&config.vault),
        hx(&ctx.vault)
    );
    Ok(())
}

/// The freezes a mint (`mints`) or a burn of `token` meets, as the bridge program checks them: the token's
/// gate, then the configuration's (`Gate::admit` at `token(cid, token)` and at `config(cid)`), each frozen while
/// its attested clock is before the freeze's end. `None` when neither is frozen. The refusal says until when
/// and what to do, and names no deposit and no burn (U.08).
pub async fn gate_refusal<L: Ledger>(
    ledger: &L,
    ctx: &Context,
    token: &TokenState,
    mints: bool,
) -> Result<Option<crate::codes::Refusal>> {
    let what = if mints { "mints (claims)" } else { "burns" };
    let consumed = if mints {
        "nothing is sent and nothing is consumed: the deposit stays claimable"
    } else {
        "nothing is sent and nothing is burned: the holding stays yours"
    };
    let frozen = |g: &bw::Gate| {
        let until = if mints { g.mints_until } else { g.burns_until };
        (g.now_ms < until).then_some(until)
    };
    let mut scopes = vec![("of this token", frozen(&token.gate))];
    if let Some(BridgeState::Config(bw::ConfigState::Ready { gate, .. })) =
        read(ledger, config_actor(ctx.program, &ctx.cid)).await?
    {
        scopes.push(("of the whole configuration", frozen(&gate)));
    }
    Ok(scopes.into_iter().find_map(|(scope, until)| {
        until.map(|until| {
            program_refusal(
                bw::code::FROZEN as u32,
                format!(
                    "checked before sending: {what} {scope} are frozen until Ethereum time {} ({} as the bridge's \
                     attested clock counts it; a freeze authority may lift it sooner); {consumed}",
                    until / 1000,
                    crate::units::utc(until / 1000)
                ),
            )
        })
    }))
}

/// One gate's freezes in words, for `status`.
pub fn gate_line(scope: &str, g: &bw::Gate) -> String {
    let one = |until: u64| {
        if g.now_ms < until {
            format!("frozen until {} ({})", until / 1000, crate::units::utc(until / 1000))
        } else {
            "not frozen".to_string()
        }
    };
    format!(
        "  {scope}: mints {}; burns {}; clock {} ({})",
        one(g.mints_until),
        one(g.burns_until),
        g.now_ms / 1000,
        crate::units::utc(g.now_ms / 1000)
    )
}

/// The bridge program the zone runs at `ctx.program`, by the image id its loader header names ([`Ledger::bridge_image`]):
/// this tree's (`ferrata_bridge_lezfee`, ADR 0048) or the test network's (`ferrata_bridge_b1`); any other is refused before anything
/// is built, signed or sent.
pub async fn bridge_program<L: Ledger>(ledger: &L, ctx: &Context) -> Result<BridgeProgram> {
    match ledger.bridge_image(ctx.program).await? {
        None => Ok(BridgeProgram::F13),
        Some(id) => BridgeProgram::of_image_id(&id).map_err(|e| anyhow!(e)),
    }
}

/// Refuses a private call's program binary (`--bridge-program`) whose image id `binary` is not `zone`'s, the image the
/// zone's loader names for the bridge account: the sequencer would refuse the proof, after minutes of proving.
pub fn check_program_binary(path: &std::path::Path, binary: &[u8; 32], zone: &[u8; 32]) -> Result<()> {
    // A zone whose program this tool does not know is refused whatever the binary (review r2 M-B1): its messages may
    // read differently from both layouts the tool builds.
    BridgeProgram::of_image_id(zone).map_err(|e| anyhow!(e))?;
    if binary == zone {
        return Ok(());
    }
    let named = |id: &[u8; 32]| match BridgeProgram::of_image_id(id) {
        Ok(p) => format!("{} ({})", hx(id), p.name()),
        Err(_) => hx(id),
    };
    bail!(
        "refused before proving: --bridge-program {} is image {}, but the zone's bridge program runs {}; prove with the \
         binary of the program the zone runs (our test network: ferrata_bridge_b1.bin, docs/VERIFY.md §5)",
        path.display(),
        named(binary),
        named(zone)
    )
}

/// A claim, built and checked.
#[derive(Clone, Debug)]
pub struct ClaimPlan {
    pub call: LezCall,
    /// The program the claim is built for, and for the test network's B1 its range and mint fee.
    pub program: BridgeProgram,
    pub b1: Option<deployed::B1Claim>,
    /// The imported root the claim is proven under (`root(cid, leaf_count)`).
    pub root: Hash,
    pub leaf_count: u64,
    pub nullifier: Hash,
    pub relay_fee: u128,
}

/// Builds the claim of `owned` from the vault's whole leaf list `leaves`: the newest imported root
/// that covers the leaf, read with its token's state from the zone, whether it is spent from `history` (never a read
/// of its nullifier's account), then the shared builder (`ferrata_wallet::claim`: the path, the program's
/// checks, the accounts).
#[allow(clippy::too_many_arguments)]
pub async fn plan_claim<L: Ledger>(
    ledger: &L,
    ctx: &Context,
    leaves: &[Hash],
    owned: &OwnedDeposit,
    history: &History,
    private: bool,
    relayer: Option<Hash>,
    prover: Option<AccountId>,
) -> Result<ClaimPlan> {
    let n = match claim::pick_import(&history.roots, owned.deposit.leaf_index) {
        Ok(n) => n,
        // Insufficient finality (U.08): the refusal also says how long the configuration's own depth holds imports.
        Err(ferrata_wallet::Refusal::Program { code, detail }) => {
            // The depth is a note: a failed read of it leaves the refusal as it is.
            bail!(program_refusal(
                u32::from(code),
                format!("{detail}{}", depth_note(ledger, ctx).await.unwrap_or_default())
            ))
        }
        Err(r) => return Err(refused(r)),
    };
    let root_state: RootState = match read(ledger, root_actor(ctx.program, &ctx.cid, n)).await? {
        Some(BridgeState::Root(r)) => r,
        _ => bail!(program_refusal(245, format!("checked before sending: root(cid, {n}) is not on the zone"))),
    };
    let token = token_state(ledger, ctx, &owned.deposit.token).await?;
    if let Some(r) = gate_refusal(ledger, ctx, &token, true).await? {
        bail!(r);
    }
    // The program the zone runs decides the claim's layout: the test network's B1 reads a fee-schedule range that this
    // tree's program (`ferrata_bridge_lezfee`; dropped since ADR 0046) does not; any other program is refused here,
    // before the claim is built.
    let program = bridge_program(ledger, ctx).await?;
    // Spent or not from the downloaded history alone (review M-2): asking the sequencer for `nullifier(cid, chain,
    // vault, N)` would name this deposit to it before the claim, in a dry run or while the claim delay holds it.
    let spent = is_claimed(ctx, history, &owned.nullifier);
    let inputs = claim::ClaimInputs { leaves, leaf_count: n, root: &root_state, token: &token, spent };
    let plan = claim::build_claim(ctx, owned, &inputs, private, relayer, prover).map_err(refused)?;
    // B1's checks of the range its claim names run here, before anything is signed.
    let b1 = match program {
        BridgeProgram::B1 => Some(deployed::b1_claim(&plan.message, &token).map_err(refused)?),
        BridgeProgram::F13 => None,
    };
    Ok(ClaimPlan {
        call: LezCall {
            what: plan.what,
            mentions: plan.mentions.into_iter().map(Mention::from).collect(),
            root_index: plan.root_index,
            message: plan.message,
            wire: b1.as_ref().map(|b| b.bytes.clone()),
        },
        program,
        b1,
        root: root_state.root,
        leaf_count: plan.leaf_count,
        nullifier: plan.nullifier,
        relay_fee: plan.relay_fee,
    })
}

/// The configuration's inbound finality depth in words, for a claim no imported root covers yet: empty at depth 0
/// (Ethereum finality), else how much later than finality its imports apply (`Roles::inbound_depth_slots`, set by its
/// admin with `SetDepth`; 12-second beacon slots). Names no deposit.
async fn depth_note<L: Ledger>(ledger: &L, ctx: &Context) -> Result<String> {
    let slots = match read(ledger, config_actor(ctx.program, &ctx.cid)).await? {
        Some(BridgeState::Config(bw::ConfigState::Ready { roles, .. })) => roles.inbound_depth_slots,
        _ => 0,
    };
    Ok(if slots == 0 {
        String::new()
    } else {
        format!(
            "; this configuration imports a root only once the block it reads is {slots} beacon slots (about {} min) \
             past Ethereum finality (its inbound finality depth, set by its admin), so a deposit becomes claimable \
             that much later",
            (slots * 12).div_ceil(60)
        )
    })
}

/// A burn, built and checked.
#[derive(Clone, Debug)]
pub struct BurnPlan {
    pub call: LezCall,
    pub note: BurnNote,
    /// The burn counter `i` of the note's tag.
    pub i: u64,
}

/// Who burns: a public account (it signs; its holding is read from the zone) or a private account
/// of the wallet (it proves; its holding is the wallet's own view of it).
#[derive(Clone, Copy, Debug)]
pub enum BurnFrom {
    Public(AccountId),
    Private { account: AccountId, held: u128 },
}

/// Builds the burn of one denomination `amount` of `token` held by `holder` under `ctx`, to be
/// released to `recipient` on `ctx`'s vault.
#[allow(clippy::too_many_arguments)]
pub async fn plan_burn<L: Ledger>(
    ledger: &L,
    ctx: &Context,
    keys: &BridgeKeys,
    holder: BurnFrom,
    token: [u8; 20],
    amount: u128,
    recipient: [u8; 20],
    history: &History,
) -> Result<BurnPlan> {
    plan_burn_at(ledger, ctx, keys, holder, token, amount, recipient, history, None).await
}

/// A burn note's hash, `H(…/note ‖ r ‖ memo ‖ mac ‖ token ‖ amount ‖ COut)` (the wire's): tells a note from another
/// note with its tag.
pub fn note_id(note: &BurnNote) -> Hash {
    bw::Note { r: note.r, memo: note.memo, mac: note.mac, token: note.token, amount: note.amount, c_out: note.c_out }
        .hash()
}

/// The burn with counter `i` of `amount` of `token` to `recipient` as its note was built (deterministic in the
/// counter), for describing a burn an earlier run sent (R.07); its call names no account and is never sent.
pub fn described_burn(
    ctx: &Context,
    keys: &BridgeKeys,
    i: u64,
    token: [u8; 20],
    amount: u128,
    recipient: [u8; 20],
) -> BurnPlan {
    let target = ReleaseTarget { chain_id: chain_id_u256(ctx.chain_id), vault: ctx.vault, recipient };
    let note = BurnNote::create(keys, &ctx.cid, i, &target, token, u128_to_word(amount));
    let wire = bw::Note { r: note.r, memo: note.memo, mac: note.mac, token, amount: note.amount, c_out: note.c_out };
    let call = LezCall {
        what: format!("burn with tag counter {i} (sent by an earlier run)"),
        mentions: Vec::new(),
        root_index: 0,
        message: BridgeMessage::burn(ctx.cid, &wire),
        wire: None,
    };
    BurnPlan { call, note, i }
}

/// [`plan_burn`] with the burn counter given (`Some(i)`: the one the burn journal reserved, `crate::burns`) or the
/// next one this history shows unused ([`History::next_burn_counter`]: blind to burns in flight; the bridge program
/// refuses a second note with a used tag, ADR 0032).
#[allow(clippy::too_many_arguments)]
pub async fn plan_burn_at<L: Ledger>(
    ledger: &L,
    ctx: &Context,
    keys: &BridgeKeys,
    holder: BurnFrom,
    token: [u8; 20],
    amount: u128,
    recipient: [u8; 20],
    history: &History,
    counter: Option<u64>,
) -> Result<BurnPlan> {
    // A burn reads alike in the test network's B1 and this tree's program; a program the zone runs that this tool does
    // not know is refused here, before the burn is built (review r2 M-B1: a burn destroys the holding).
    bridge_program(ledger, ctx).await?;
    let t = token_state(ledger, ctx, &token).await?;
    if t.entry.index_of(amount).is_none() {
        bail!(program_refusal(251, "checked before sending: the amount is not one of the token's denominations"));
    }
    let held = match holder {
        BurnFrom::Public(account) => match read(ledger, holder_actor(ctx.program, &ctx.cid, account)).await? {
            Some(BridgeState::Holder(HolderState { holdings, .. })) => {
                holdings.iter().find(|h| h.config_id == ctx.cid && h.token == token).map_or(0, |h| h.amount)
            }
            _ => 0,
        },
        BurnFrom::Private { held, .. } => held,
    };
    if held < amount {
        bail!(program_refusal(254, format!("checked before sending: the holding is {held} base units")));
    }
    if let Some(r) = gate_refusal(ledger, ctx, &t, false).await? {
        bail!(r);
    }
    let chain = chain_id_u256(ctx.chain_id);
    let next_i = counter.unwrap_or_else(|| history.next_burn_counter(keys, ctx));
    let target = ReleaseTarget { chain_id: chain, vault: ctx.vault, recipient };
    let note = BurnNote::create(keys, &ctx.cid, next_i, &target, token, u128_to_word(amount));
    let wire = bw::Note { r: note.r, memo: note.memo, mac: note.mac, token, amount: note.amount, c_out: note.c_out };
    let mut mentions = match holder {
        // Signed at the holder's own actor, which forwards the note to its `holder(cid, account)`.
        BurnFrom::Public(account) => vec![
            Mention::Signer(own_actor(ctx.program, account)),
            Mention::Pda {
                actor: holder_actor(ctx.program, &ctx.cid, account),
                seed: holder_seed(&ctx.cid, account.value()),
            },
        ],
        // Proven at the private account's own actor, which debits its private holding and sends the
        // note to the token's account in the clear.
        BurnFrom::Private { account, .. } => vec![Mention::PrivateSelf(own_actor(ctx.program, account))],
    };
    mentions.extend([
        Mention::Pda { actor: token_actor(ctx.program, &ctx.cid, &token), seed: token_seed(&ctx.cid, &token) },
        Mention::Pda { actor: config_actor(ctx.program, &ctx.cid), seed: config_seed(&ctx.cid) },
        Mention::Pda { actor: burn_actor(ctx.program, &ctx.cid, &note.r), seed: burn_seed(&ctx.cid, &note.r) },
    ]);
    let call = LezCall {
        what: format!("burn with tag counter {next_i}"),
        mentions,
        root_index: 0,
        message: BridgeMessage::burn(ctx.cid, &wire),
        wire: None,
    };
    Ok(BurnPlan { call, note, i: next_i })
}

/// Rule (A)'s `Echo { nonce }` (`ferrata echo`): a public call of the bridge program `program` at `payer`'s own actor,
/// signed by `payer`. The program accepts it anywhere and changes nothing (`BridgeMessage::Echo`, variant 3;
/// `lez/guests/bridge/src/main_lez040.rs`). The rule (A) finalisation proof takes as Y the first LEZ block after the
/// candidate's tip that carries a public call of the program with this nonce (checkpoint-core
/// `lez_0_4_0::rule::run_checkpoint`), so the root actor may be anyone's: the payer's own is the one it can sign.
pub fn echo_call(program: AccountId, payer: AccountId, nonce: [u8; 32]) -> LezCall {
    LezCall {
        what: format!("Echo of rule (A)'s nonce {}", hx(&nonce)),
        mentions: vec![Mention::Signer(own_actor(program, payer))],
        root_index: 0,
        message: BridgeMessage::Echo { nonce },
        wire: None,
    }
}

/// The bridge's `Transfer` of `amount` of `token` from `holder` to `holder(cid, to)` under `ctx`, as the harness's B2
/// builds it (lez/harness/src/bin/prove_bridge.rs, `private_transfer`). From a private account it is proven at the
/// account's own actor, which debits its private holding and sends the `Transfer` to `token(cid, token)` in the clear,
/// from an alias; from a public account it is signed at its own actor, which forwards it to its `holder(cid, account)`
/// for the debit. The token's account then credits `holder(cid, to)`, a public holding (`Credit`). Refused here as the
/// program would refuse it, before anything is built: an amount that is not a whole, nonzero number of the token's LEZ
/// units (240), more than the holding (254), a public holding sending to itself.
pub async fn plan_transfer<L: Ledger>(
    ledger: &L,
    ctx: &Context,
    holder: BurnFrom,
    token: [u8; 20],
    amount: u128,
    to: AccountId,
) -> Result<LezCall> {
    bridge_program(ledger, ctx).await?;
    let t = token_state(ledger, ctx, &token).await?;
    if amount == 0 || amount % t.entry.lez_unit != 0 {
        bail!(program_refusal(
            240,
            format!(
                "checked before sending: a transfer moves a whole, nonzero number of the token's LEZ units ({} base units)",
                t.entry.lez_unit
            )
        ));
    }
    let (account, held) = match holder {
        BurnFrom::Public(account) => {
            let held = match read(ledger, holder_actor(ctx.program, &ctx.cid, account)).await? {
                Some(BridgeState::Holder(HolderState { holdings, .. })) => {
                    holdings.iter().find(|h| h.config_id == ctx.cid && h.token == token).map_or(0, |h| h.amount)
                }
                _ => 0,
            };
            (account, held)
        }
        BurnFrom::Private { account, held } => (account, held),
    };
    if held < amount {
        bail!(program_refusal(254, format!("checked before sending: the holding is {held} base units")));
    }
    let mut mentions = match holder {
        BurnFrom::Public(_) => {
            ensure!(to != account, "refused before anything was signed or sent: a public holding transferring to itself moves nothing");
            vec![
                Mention::Signer(own_actor(ctx.program, account)),
                Mention::Pda {
                    actor: holder_actor(ctx.program, &ctx.cid, account),
                    seed: holder_seed(&ctx.cid, account.value()),
                },
            ]
        }
        BurnFrom::Private { .. } => vec![Mention::PrivateSelf(own_actor(ctx.program, account))],
    };
    mentions.extend([
        Mention::Pda { actor: token_actor(ctx.program, &ctx.cid, &token), seed: token_seed(&ctx.cid, &token) },
        Mention::Pda { actor: holder_actor(ctx.program, &ctx.cid, to), seed: holder_seed(&ctx.cid, to.value()) },
    ]);
    Ok(LezCall {
        what: format!("transfer of {amount} base units to holder(cid, {})", hx(to.value())),
        mentions,
        root_index: 0,
        message: BridgeMessage::Transfer { config_id: ctx.cid, token, amount, to: *to.value() },
        wire: None,
    })
}

// ---- a sequencer endpoint, through LEZ's wallet library --------------------------------------------

/// A zone reached through a sequencer's RPC with LEZ's wallet. The wallet's home (its config and
/// its storage, encrypted under the password) is the LEZ keystore the user names by path.
#[cfg(feature = "lez-wallet")]
pub struct Sequencer {
    pub wallet: WalletCore<SequencerClient>,
    /// The account that pays the fee (it must be in the wallet).
    pub payer: Option<AccountId>,
    /// The bridge program's binary, for private execution (`ClaimPrivately`, a private `Burn`).
    pub bridge_program: Option<PathBuf>,
    /// Whether the wallet has synced its private accounts with the zone since it last sent.
    pub synced: bool,
    /// The private account that pays a private transaction's fee: a gas drop's one-time account, whose
    /// sealed credit the transaction sweeps ([`Ledger::gas_drop_fee_payer`]); `None`: the account that proves.
    pub private_fee_payer: Option<AccountId>,
    /// A relayer's private account its gas drops are sent from (`relayer::Credit`).
    pub drop_from: Option<AccountId>,
    /// The blocks a call of the wallet's sync asks for ([`Sequencer::sync_wallet`]; start: `span::Span::new(WALLET_BLOCK_SPAN)`).
    pub wallet_span: span::Span,
}

#[cfg(feature = "lez-wallet")]
impl Sequencer {
    /// LEZ's wallet synced to the zone's head, one paced block-range call at a time ([`sync_wallet_paced`]).
    pub async fn sync_wallet(&mut self) -> Result<()> {
        sync_wallet_paced(&mut self.wallet, &mut self.wallet_span).await
    }

    /// The bridge program's binary (`--bridge-program`) for a private call, loaded and checked against the image the
    /// zone's loader names for `program`.
    async fn bridge_binary(&self, program: AccountId) -> Result<lee::program::Program> {
        let path = self.bridge_program.as_ref().ok_or_else(|| {
            anyhow!("a private claim or burn needs --bridge-program (the bridge program's binary) to prove its execution")
        })?;
        let bytes = std::fs::read(path).with_context(|| format!("reading {}", path.display()))?;
        let binary = lee::program::Program::new(std::borrow::Cow::Owned(bytes))
            .map_err(|e| anyhow!("the bridge program does not load: {e}"))?;
        if let Some(zone) = self.bridge_image(program).await? {
            check_program_binary(path, &deployed::program_id_bytes(&binary.id()), &zone)?;
        }
        Ok(binary)
    }

    /// The largest native credit pending to `id` in this wallet, and whether it is sealed, after a sync.
    async fn pending_credit(&mut self, id: AccountId) -> Result<Option<(u128, bool)>> {
        self.sync_wallet().await.map_err(|e| anyhow!("syncing the LEZ wallet with the zone: {e}"))?;
        self.synced = true;
        let pending =
            self.wallet.owned_pending_messages().await.map_err(|e| anyhow!("the wallet's pending messages: {e}"))?;
        Ok(pending
            .iter()
            .filter(|p| p.recipient.account_id() == id)
            .filter_map(|p| p.native_credit().map(|c| (c, matches!(p.publication, lee::Publication::Sealed(_)))))
            .max_by_key(|(c, _)| *c))
    }

    /// The private account `id`'s note: its native LEZ as the zone holds it now, pending credits not counted.
    #[cfg(feature = "lez-040")]
    async fn note_of(&mut self, id: AccountId) -> Result<u128> {
        self.sync_wallet().await.map_err(|e| anyhow!("syncing the LEZ wallet with the zone: {e}"))?;
        self.synced = true;
        Ok(self.wallet.get_account_private(id).and_then(|a| a.data.native_balance().ok()).unwrap_or(0))
    }

    /// The largest native credit pending to `id`, received into its note by a private transaction of its own (its fee
    /// paid from what it credits), and awaited until the note holds it (until `deadline`). Returns the note. A note that
    /// already holds native LEZ (a run killed after this step) is taken as it is.
    #[cfg(feature = "lez-040")]
    async fn receive_credit(&mut self, id: AccountId, deadline: std::time::Instant) -> Result<u128> {
        let held = self.note_of(id).await?;
        if held > 0 {
            return Ok(held);
        }
        let pending =
            self.wallet.owned_pending_messages().await.map_err(|e| anyhow!("the wallet's pending messages: {e}"))?;
        let message = pending
            .into_iter()
            .filter(|p| p.recipient.account_id() == id)
            .filter(|p| p.native_credit().is_some())
            .max_by_key(|p| p.native_credit())
            .ok_or_else(|| anyhow!("no native credit pending to the one-time account {id}"))?;
        let (hash, _) = self
            .wallet
            .receive_pending_message(message)
            .await
            .map_err(|e| anyhow!("receiving the gas drop's credit into the one-time account {id}: {e}: {e:?}"))?;
        eprintln!("gas drop: the one-time account {id} receives the relayer's credit (transaction {hash})");
        self.synced = false;
        loop {
            let held = self.note_of(id).await?;
            if held > 0 {
                return Ok(held);
            }
            ensure!(
                std::time::Instant::now() < deadline,
                "the one-time account {id} has not received the gas drop's credit (transaction {hash}); run the claim again to wait more"
            );
            tokio::time::sleep(std::time::Duration::from_secs(3)).await;
        }
    }
}

fn write_json_atomic(path: &Path, value: &serde_json::Value) -> Result<()> {
    use std::io::Write as _;
    let tmp = path.with_extension("part");
    // Owner-only, as LEZ's wallet storage beside it: the record links `N` to the one-time account (review-integ9d L8).
    let _ = std::fs::remove_file(&tmp);
    let mut o = std::fs::OpenOptions::new();
    o.write(true).create_new(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut o, 0o600);
    let mut f = o.open(&tmp).with_context(|| format!("writing {}", tmp.display()))?;
    f.write_all(&serde_json::to_vec_pretty(value)?)?;
    f.sync_all()?;
    std::fs::rename(&tmp, path)?;
    Ok(())
}

/// LEZ's wallet configuration for the sequencer at `rpc`, as `ferrata` and the seqnet tools write it: its `gas_limit`
/// is the tools' own, 4,000,000, on every tag (LEZ's wallet's default is 2,000,000 on the release candidates and
/// MAX_GAS_EXEC, 10,000,000, on v0.4.0: LEZ #1132). On v0.4.0 the wallet simulates a public transaction within it and
/// declares the measured gas plus its margin, at most this.
///
/// On v0.4.1 a zone pinned by FERRATA_ZONE_ID (`lezver::pinned_zone`, LEZ #1168) is written as the wallet's
/// `zone_id` — `WalletConfig.zone_id`, "The zone to sign for. Unset, the sequencer's is trusted"
/// (lez/wallet/src/config.rs:41-43) — as 64 lowercase hex digits with no prefix, the form `ZoneId` deserializes
/// (`#[serde(transparent)]`, serde_with's `Hex`, lez/sequencer/service/protocol/src/lib.rs:29-30) — so the wallet signs
/// for the pinned zone and nothing else: its `zone()` reads the configuration's zone, not another `getZoneId` answer,
/// when it signs (lez/wallet/src/lib.rs:1275-1289, used at :1732 and :2734). The version check has already held the pin
/// against the network's own answer; this holds it at every signature the wallet makes. Unset, or a build for another
/// tag, the configuration is byte for byte the same.
#[cfg(feature = "lez-wallet")]
pub fn wallet_config_json(rpc: &str) -> String {
    // A pin that is not a zone id never reaches here through a caller (each checks the version first, which refuses
    // such a pin before the wallet is opened); if one does anyway, it is written where a zone id goes, so the
    // configuration does not deserialize and LEZ's wallet refuses to open rather than sign for a zone the pin did
    // not name.
    #[cfg(feature = "lez-041")]
    let zone_id = match crate::lezver::pinned_zone() {
        Ok(None) => String::new(),
        Ok(Some(zone)) => format!(",\n  \"zone_id\": \"{}\"", hex::encode(zone)),
        Err(_) => ",\n  \"zone_id\": \"FERRATA_ZONE_ID is not a zone id\"".to_string(),
    };
    #[cfg(not(feature = "lez-041"))]
    let zone_id = String::new();
    format!(
        "{{\n  \"sequencer\": {{ \"sequencer_addr\": \"{rpc}\" }}{zone_id},\n  \"seq_poll_timeout\": \"1s\",\n  \
         \"seq_tx_poll_max_blocks\": 120,\n  \"seq_poll_max_retries\": 2,\n  \"seq_block_poll_max_amount\": {WALLET_BLOCK_SPAN},\n  \
         \"gas_limit\": 4000000\n}}\n"
    )
}

/// The pause before each call of a long read of the zone's JSON-RPC (the wallet's sync, the history's block ranges):
/// `FERRATA_RPC_PACE_MS` milliseconds, default 500 (at most two calls a second to a shared public endpoint such as
/// LEZ's public testnet; 0 for a sequencer of one's own).
pub fn rpc_pace() -> std::time::Duration {
    pace_of(std::env::var("FERRATA_RPC_PACE_MS").ok().as_deref())
}

/// [`rpc_pace`] from the variable's value: a whole number of milliseconds, else the default 500.
fn pace_of(value: Option<&str>) -> std::time::Duration {
    std::time::Duration::from_millis(value.and_then(|v| v.parse().ok()).unwrap_or(500))
}

/// Blocks `from..=last` read one `getBlockRange` call at a time, `pace` before each call ([`rpc_pace`], as the wallet's
/// sync waits, `sync_wallet_paced`), and handed to `each` in order: how `Sequencer`'s history (`included`: `ferrata
/// status`, `scan`, `claim` and `burn`) reads the zone from block 1. `read(start, end)` asks for at most the span's
/// blocks; the span is halved on an error (a public network's 10 MiB answer cap) and the range asked again after the
/// same pause, and grown back after clean calls ([`span`]). At one block a call an error is returned.
pub async fn read_ranges_paced<T, R, F>(
    from: u64,
    last: u64,
    pace: std::time::Duration,
    span: &mut span::Span,
    mut read: R,
    mut each: impl FnMut(T),
) -> Result<()>
where
    R: FnMut(u64, u64) -> F,
    F: std::future::Future<Output = Result<Vec<T>>>,
{
    let mut start = from;
    while start <= last {
        let (_, end) = span.range(start, last);
        tokio::time::sleep(pace).await;
        let blocks = match read(start, end).await {
            Ok(blocks) => {
                span.answered();
                blocks
            }
            Err(e) if span.failed() => {
                eprintln!("get_block_range {start}..{end}: {e}; again with {} blocks a call", span.get());
                continue;
            }
            Err(e) => bail!("get_block_range {start}..{end}: {e}"),
        };
        blocks.into_iter().for_each(&mut each);
        start = end + 1;
    }
    Ok(())
}

/// A wallet held outside a [`Sequencer`] (seqnet-fund's) synced to the zone's head as [`Sequencer::sync_wallet`] syncs
/// one ([`sync_wallet_paced`]).
#[cfg(feature = "lez-wallet")]
pub async fn sync_wallet_spanned(wallet: &mut WalletCore<SequencerClient>, span: &mut span::Span) -> Result<()> {
    sync_wallet_paced(wallet, span).await
}

/// LEZ's wallet synced to the zone's head one `getBlockRange` call at a time, at most two a second.
///
/// LEZ's poller (`lez/wallet/src/poller.rs`, `poll_block_range`) asks for `seq_block_poll_max_amount` blocks a call,
/// back to back with no pause and no fallback. So each `sync_to_block` here covers at most the span's blocks (one call
/// of the poller), [`rpc_pace`] apart (`FERRATA_RPC_PACE_MS`, default 500: a shared public endpoint). The span is
/// halved on an error (a public network's 10 MiB answer cap; LEZ's public testnet refused 12 blocks a call in its dense
/// stretch) and grown back after [`span::GROW_AFTER`] clean calls ([`span`]), so one dense stretch no longer keeps the
/// rest of a sync at a few blocks a call. At one block a call an error is returned. The wallet stores its progress
/// block by block, so a failed call loses nothing.
///
/// **Replaced blocks.** A sequencer that follows its own head can replace its newest blocks: LEZ's public testnet did
/// (19 Dec 2026 00:50Z, block 22388: a run's wallet had read the block's first, empty version a minute before the
/// sequencer replaced it with one holding the wallet's own transaction). LEZ's wallet never reads a block again, so
/// it would never see that transaction. So, within [`TRACK_DEPTH`] blocks of the head, each call's last block is read
/// before and after the wallet reads it (a change between: read again) and its hash is kept beside the wallet
/// ([`SYNCED_BLOCKS_FILE`], the newest [`TRACKED_BLOCKS`]). Each sync first reads the wallet's last block again: if
/// its hash changed, the zone replaced it (hashes chain: a replaced block below changes it too), and the wallet's
/// cursor goes back to the newest kept block the zone still holds ([`replaced_above`]); LEZ's `sync` keeps its
/// spent-nullifier cache to the cursor. `FERRATA_WALLET_REWIND_TO=<block>` moves the cursor back by hand (a wallet
/// that read a replaced block before it kept hashes).
#[cfg(feature = "lez-wallet")]
pub async fn sync_wallet_paced(wallet: &mut WalletCore<SequencerClient>, span: &mut span::Span) -> Result<()> {
    let pace = rpc_pace();
    let track_path = wallet.storage_path().with_file_name(SYNCED_BLOCKS_FILE);
    let mut tracked = read_synced_blocks(&track_path);
    if let Some(x) = std::env::var("FERRATA_WALLET_REWIND_TO").ok().and_then(|v| v.parse::<u64>().ok()) {
        let cursor = wallet.storage().last_synced_block();
        if cursor > x {
            eprintln!("LEZ wallet: its sync cursor goes back from block {cursor} to {x} (FERRATA_WALLET_REWIND_TO): the blocks above are read again");
            wallet.storage_mut().set_last_synced_block(x);
        }
    }
    let cursor = wallet.storage().last_synced_block();
    let kept = tracked.len();
    tracked.retain(|(b, _)| *b <= cursor);
    if tracked.last().map(|(b, _)| *b) == Some(cursor) {
        let w = &*wallet;
        let back = replaced_above(&tracked, |b| async move {
            tokio::time::sleep(pace).await;
            Ok(w.get_block(b).await?.map(|block| block.header.hash.0))
        })
        .await?;
        if let Some(back) = back {
            eprintln!(
                "LEZ wallet: the zone replaced its blocks above {back} after this wallet read them (block {cursor}'s hash changed): the wallet reads them again from block {}",
                back + 1
            );
            wallet.storage_mut().set_last_synced_block(back);
            tracked.retain(|(b, _)| *b <= back);
        }
    }
    if tracked.len() != kept {
        write_synced_blocks(&track_path, &tracked)?;
    }
    let head = wallet.get_last_block_id().await?;
    loop {
        let synced = wallet.storage().last_synced_block();
        if synced >= head {
            return Ok(());
        }
        let (_, to) = span.range(synced.saturating_add(1), head);
        let near_head = head.saturating_sub(to) < TRACK_DEPTH;
        let before = if near_head {
            tokio::time::sleep(pace).await;
            wallet.get_block(to).await?.map(|block| block.header.hash.0)
        } else {
            None
        };
        let mut config = wallet.config().clone();
        config.seq_block_poll_max_amount = span.get();
        wallet.set_config(config);
        tokio::time::sleep(pace).await;
        match wallet.sync_to_block(to).await {
            Ok(()) => {
                let now = wallet.storage().last_synced_block();
                ensure!(now > synced, "the LEZ wallet's sync made no progress past block {synced} (asked up to {to})");
                span.answered();
                if near_head {
                    tokio::time::sleep(pace).await;
                    let after = wallet.get_block(to).await?.map(|block| block.header.hash.0);
                    match (before, after) {
                        (Some(b), Some(a)) if a == b => {
                            tracked.retain(|(x, _)| *x < to);
                            tracked.push((to, a));
                            let extra = tracked.len().saturating_sub(TRACKED_BLOCKS);
                            tracked.drain(..extra);
                            write_synced_blocks(&track_path, &tracked)?;
                        }
                        (Some(_), Some(_)) => {
                            eprintln!(
                                "LEZ wallet: block {to} changed while the wallet read it (replaced by the zone): read again from block {}",
                                synced + 1
                            );
                            wallet.storage_mut().set_last_synced_block(synced);
                        }
                        _ => eprintln!("LEZ wallet: block {to} not served when its hash was read: not kept"),
                    }
                }
            }
            Err(e) => {
                let tried = span.get();
                if !span.failed() {
                    bail!("{e}");
                }
                eprintln!("LEZ wallet sync, {tried} blocks a call: {e}; again with {}", span.get());
            }
        }
    }
}

/// The file beside LEZ's wallet storage that keeps the hashes of the blocks [`sync_wallet_paced`] read near the head.
pub const SYNCED_BLOCKS_FILE: &str = "ferrata-synced-blocks.json";
/// How many of those blocks are kept (the newest).
pub const TRACKED_BLOCKS: usize = 64;
/// How near the head a block must be to be kept: a sequencer replaces only its newest blocks.
pub const TRACK_DEPTH: u64 = 32;

/// Where a wallet that read `tracked` (block id and hash when read, oldest first) must go back to: `None` when the
/// newest is unchanged on the zone now (`now`: a block's hash there, `None` if it has no such block); otherwise the
/// newest tracked block that is unchanged, or the block before the oldest tracked one when none is.
pub async fn replaced_above<F, Fut>(tracked: &[(u64, [u8; 32])], mut now: F) -> Result<Option<u64>>
where
    F: FnMut(u64) -> Fut,
    Fut: std::future::Future<Output = Result<Option<[u8; 32]>>>,
{
    let Some(&(top, top_hash)) = tracked.last() else { return Ok(None) };
    if now(top).await? == Some(top_hash) {
        return Ok(None);
    }
    for &(b, h) in tracked.iter().rev().skip(1) {
        if now(b).await? == Some(h) {
            return Ok(Some(b));
        }
    }
    Ok(Some(tracked[0].0.saturating_sub(1)))
}

/// The kept blocks ([`SYNCED_BLOCKS_FILE`]), oldest first; none if the file is missing or unreadable.
#[cfg(feature = "lez-wallet")]
pub fn read_synced_blocks(path: &Path) -> Vec<(u64, [u8; 32])> {
    let Ok(bytes) = std::fs::read(path) else { return Vec::new() };
    let Ok(rows) = serde_json::from_slice::<Vec<(u64, String)>>(&bytes) else { return Vec::new() };
    let mut out: Vec<(u64, [u8; 32])> = rows
        .into_iter()
        .filter_map(|(b, h)| {
            let v = hex::decode(h.trim_start_matches("0x")).ok()?;
            Some((b, <[u8; 32]>::try_from(v.as_slice()).ok()?))
        })
        .collect();
    out.sort_by_key(|(b, _)| *b);
    out
}

#[cfg(feature = "lez-wallet")]
fn write_synced_blocks(path: &Path, tracked: &[(u64, [u8; 32])]) -> Result<()> {
    let rows: Vec<(u64, String)> = tracked.iter().map(|(b, h)| (*b, format!("0x{}", hex::encode(h)))).collect();
    write_json_atomic(path, &serde_json::to_value(rows)?)
}

/// Opens (or creates from the seed) the LEZ wallet at `home`, its storage encrypted under the
/// password in `password_file`, and checks that its first accounts are the seed's.
#[cfg(feature = "lez-wallet")]
pub fn open_wallet(home: &Path, rpc: &str, password_file: &Path, seed: &Seed) -> Result<WalletCore<SequencerClient>> {
    let password = std::fs::read_to_string(password_file)
        .with_context(|| format!("reading the password file {}", password_file.display()))?;
    let password = password.trim_end_matches(['\n', '\r']);
    std::fs::create_dir_all(home)?;
    let config_path = home.join("wallet_config.json");
    let storage_path = home.join("storage.json");
    std::fs::write(&config_path, wallet_config_json(rpc))?;
    let wallet = if storage_path.exists() {
        #[cfg(not(feature = "lez-040"))]
        let wallet = WalletCore::new_update_chain(config_path, storage_path, None, password)?;
        // A wallet home made by an earlier LEZ holds private keys where v0.4.0 keeps account secrets (LEZ #1135).
        #[cfg(feature = "lez-040")]
        let wallet = WalletCore::new_update_chain(config_path, storage_path, None, password).with_context(|| {
            format!(
                "the LEZ wallet at {} did not open on LEZ v0.4.0: check --lez-password-file; if the password is right \
                 and the wallet was made by an earlier LEZ (which keeps private keys where v0.4.0 keeps account secrets, \
                 LEZ #1135), give ferrata a new --lez-wallet directory: it makes the wallet again from the seed",
                home.display()
            )
        })?;
        wallet
    } else {
        let (mut wallet, _fresh) = WalletCore::new_init_storage(config_path, storage_path, None, password)?;
        wallet.restore_storage(seed.mnemonic());
        let root = key_protocol::key_management::key_tree::chain_index::ChainIndex::root();
        let expected = seed.public_accounts(DEFAULT_GAP)?;
        for account in &expected {
            let (id, _) = wallet.create_new_account_public(Some(root.clone()));
            ensure!(id == account.id, "LEZ's wallet derived another public account /{} than the tool", account.index);
        }
        let private = seed.private_account_ids(DEFAULT_GAP)?;
        for (a, want) in private.iter().enumerate() {
            let (id, _) = wallet.create_new_account_private(Some(root.clone()));
            ensure!(id == *want, "LEZ's wallet derived another private account /{a} than the tool");
        }
        wallet.store_persistent_data()?;
        wallet
    };
    Ok(wallet)
}

#[cfg(feature = "lez-wallet")]
fn mention(m: &Mention) -> AccountMention {
    let actor = m.actor();
    let program = actor.program_account_id;
    match m {
        Mention::Pda { seed, .. } => {
            AccountIdentity::PublicPda { program, seed: *seed }.select_program_actor_state(program)
        }
        Mention::Signer(_) => AccountIdentity::Public(actor.account_id).select_program_actor_state(program),
        #[cfg(not(feature = "lez-040"))]
        Mention::Other(_, Some(key)) => AccountIdentity::PublicForeign(key.clone()).select_program_actor_state(program),
        // LEZ v0.4.0's only key type (Schnorr) is allowed as an initial key, so the key always names an account.
        #[cfg(feature = "lez-040")]
        Mention::Other(_, Some(key)) => AccountIdentity::public_foreign(*key)
            .expect("a Schnorr initial key names an account")
            .select_program_actor_state(program),
        Mention::Other(_, None) => AccountIdentity::PublicNoSign(actor.account_id).select_program_actor_state(program),
        Mention::PrivateSelf(_) => AccountIdentity::PrivateOwned(actor.account_id).select_program_actor_state(program),
    }
}

#[cfg(feature = "lez-wallet")]
impl Ledger for Sequencer {
    async fn applied(&self, program: AccountId) -> Result<Vec<Applied>> {
        Ok(self.included(program).await?.applied)
    }

    async fn included(&self, program: AccountId) -> Result<Included> {
        let client = self.wallet.client();
        let mut out = Included::default();
        let last = client.get_last_block_id().await.map_err(|e| anyhow!("get_last_block_id: {e}"))?;
        // LEZ's most blocks a call, halved on an error (a public network's large blocks pass its 10 MiB answer cap),
        // grown back after clean calls (span.rs, as the live driver's follower reads), `FERRATA_RPC_PACE_MS` before
        // each call as the wallet's sync waits (without it, `ferrata status` made at least 46 calls in 13.1 s of LEZ's
        // public testnet on 22 Dec 2026).
        let mut span = span::Span::new(span::MAX_SPAN);
        let read =
            |start: u64, end: u64| async move { client.get_block_range(start, end).await.map_err(|e| anyhow!("{e}")) };
        read_ranges_paced(1, last, rpc_pace(), &mut span, read, |block| {
            for (i, tx) in block.body.transactions.iter().enumerate() {
                let reverted = block.body.is_reverted(i);
                match tx {
                    LeeTransaction::Public(tx) => {
                        let root = &tx.message.execution.root;
                        if root.to.program_account_id == program {
                            let call = Applied { to: root.to, message: root.message.clone() };
                            if reverted {
                                out.refused.push(call)
                            } else {
                                out.applied.push(call)
                            }
                        }
                    }
                    // A refused private transaction's witness stays in its proof; what it delivers in the clear (a
                    // refused private burn's note) is a refused call: nothing was burnt, but its tag is used.
                    LeeTransaction::PrivacyPreserving(tx) if reverted => out.refused.extend(visible_calls(tx, program)),
                    LeeTransaction::PrivacyPreserving(tx) => {
                        out.touched.extend(tx.message.public_account_ids());
                        out.applied.extend(visible_calls(tx, program));
                    }
                }
            }
        })
        .await?;
        Ok(out)
    }

    async fn actor_state(&self, actor: Actor) -> Result<Vec<u8>> {
        let account =
            self.wallet.client().get_account(actor.account_id).await.map_err(|e| anyhow!("get_account: {e}"))?;
        Ok(account.map(|a| a.data.actor_state(actor.program_account_id).to_vec()).unwrap_or_default())
    }

    async fn check_bridge_binary(&self, program: AccountId) -> Result<()> {
        self.bridge_binary(program).await.map(|_| ())
    }

    async fn bridge_image(&self, program: AccountId) -> Result<Option<[u8; 32]>> {
        let state = self.actor_state(Actor::new(program, lee_core::program::PROGRAM_LOADER_ACCOUNT_ID)).await?;
        match deployed::loader_header_image_id(&state) {
            Some(id) => Ok(Some(id)),
            None => bail!(
                "refused before anything was signed or sent: the zone's program loader holds no program header at the \
                 bridge account {} ({} bytes there): --bridge-account must name the account of a deployed bridge program",
                hx(program.value()),
                state.len()
            ),
        }
    }

    async fn submit(&mut self, call: &LezCall) -> Result<String> {
        self.synced = false;
        let mentions: Vec<AccountMention> = call.mentions.iter().map(mention).collect();
        let message = call.bytes()?;
        if matches!(call.mentions.first(), Some(Mention::PrivateSelf(_))) {
            // The private accounts' newest states, as the zone holds them: a private transaction spends them, and
            // the sequencer refuses one built on a state an earlier transaction spent ("Nullifier already seen";
            // seqnet robust-1: the second claim of a new process, built on its stored pre-first-claim state).
            self.sync_wallet()
                .await
                .map_err(|e| anyhow!("syncing the LEZ wallet with the zone before a private transaction: {e}"))?;
            let program = call.mentions[0].actor().program_account_id;
            // A proof of another program's execution is refused by the sequencer: check the binary against the image
            // the zone's loader names for the bridge account before proving (the test network runs ferrata_bridge_b1,
            // this tree builds ferrata_bridge_lezfee). The flows check it earlier too, before a gas drop or a journal.
            let binary = self.bridge_binary(program).await?;
            let catalog =
                lee::privacy_preserving_transaction::circuit::ProgramCatalog::from([(program, binary)]);
            if let Some(payer) = self.private_fee_payer {
                // A dry run first: the transaction claims the gas drop's credit into the one-time account and
                // pays its fee from it.
                self.wallet.set_dry_run(true);
                let dry = self
                    .wallet
                    .send_privacy_preserving_tx_with_pre_check(
                        call.mentions.iter().map(mention).collect(),
                        call.root_index,
                        message.clone(),
                        &catalog,
                        Some(payer),
                        |_| Ok(()),
                    )
                    .await;
                self.wallet.set_dry_run(false);
                // LEZ v0.4.0-rc1's wallet prints its dry run (the fee payer, the pending credits it claims and
                // what they sweep to the payer) and ends it with `DryRun`.
                match dry {
                    #[cfg(feature = "lez-rc2")]
                    Err(wallet::ExecutionFailureKind::DryRun(_)) => eprintln!(
                        "(the dry run above: the LEZ fee paid by the one-time account {payer}, from the credit it claims)"
                    ),
                    #[cfg(not(feature = "lez-rc2"))]
                    Err(wallet::ExecutionFailureKind::DryRun) => eprintln!(
                        "(the dry run above: the LEZ fee paid by the one-time account {payer}, from the credit it claims)"
                    ),
                    Err(e) => bail!(
                        "the dry run of the private transaction with the one-time account {payer} as fee payer failed: {e}: {e:?}"
                    ),
                    Ok(_) => bail!("a dry run sent a transaction"),
                }
            }
            let (hash, _) = self
                .wallet
                .send_privacy_preserving_tx_with_pre_check(
                    mentions,
                    call.root_index,
                    message,
                    &catalog,
                    self.private_fee_payer,
                    |_| Ok(()),
                )
                .await
                .map_err(|e| anyhow!("the wallet did not send the private transaction: {e}: {e:?}"))?;
            return Ok(hash.to_string());
        }
        let hash = self
            .wallet
            .send_pub_tx_paid_by(mentions, call.root_index, message, self.payer)
            .await
            .map_err(|e| anyhow!("the wallet did not send it: {e}: {e:?}"))?;
        Ok(hash.to_string())
    }

    async fn gas_drop_fee_payer(&mut self, ask: &GasDropAsk) -> Result<GasDropDone> {
        use ferrata_bridge_core::gasdrop::{verify_gas_drop, GasDropInput};
        use key_protocol::key_management::key_tree::chain_index::ChainIndex;
        let started = std::time::Instant::now();
        let key = hx(&ask.nullifier);
        let mut book: serde_json::Map<String, serde_json::Value> = match std::fs::read(&ask.record) {
            Ok(b) => serde_json::from_slice(&b).with_context(|| format!("reading {}", ask.record.display()))?,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => serde_json::Map::new(),
            Err(e) => return Err(e.into()),
        };
        let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs());
        // The one-time account: the one recorded for this N by an earlier run, or a new child of private
        // account /0 (LEZ's key tree; nothing on the zone links it to the wallet's other accounts).
        let recorded = book.get(&key).and_then(|v| v["oneTime"].as_str()).map(crate::h32).transpose()?;
        let (one_time, resumed) = match recorded {
            Some(id) => (AccountId::new(id), true),
            None => {
                let (id, _) = self.wallet.create_new_account_private(Some(ChainIndex::root().nth_child(0)));
                self.wallet.store_persistent_data()?;
                book.insert(key.clone(), serde_json::json!({ "oneTime": hx(id.value()), "at": now }));
                write_json_atomic(&ask.record, &serde_json::Value::Object(book.clone()))?;
                (id, false)
            }
        };
        let found = self.wallet.storage().key_chain().private_account(one_time).ok_or_else(|| {
            anyhow!("LEZ's wallet does not hold the one-time account {one_time} that {} names", ask.record.display())
        })?;
        let keys = crate::relayer::OneTimeKeys {
            npk: found.key_chain.nullifier_public_key.0,
            vpk: found.key_chain.viewing_public_key.to_bytes().to_vec(),
        };
        ensure!(keys.account_id()? == *one_time.value(), "the one-time account's keys do not derive its id");
        let mut credit = self.pending_credit(one_time).await?;
        // A credit an earlier run received already (`receive_credit`) is in the note, no longer pending.
        #[cfg(feature = "lez-040")]
        if credit.is_none() {
            let held = self.note_of(one_time).await?;
            if held > 0 {
                credit = Some((held, true));
            }
        }
        // The relayers asked for this N, each with its own receipt (the receipt names the relayer). A job handed to
        // this relayer is not handed to it again (a relayer sends one drop per N and resumes its own); another
        // relayer is asked with a receipt of its own, for the same one-time account. A record from before the
        // per-relayer jobs names one job: it counts for the relayer whose inbox holds it.
        let relayer_key = hx(&ask.relayer);
        let entry = book.get(&key).cloned().unwrap_or_default();
        let jobs = entry.get("jobs").and_then(|j| j.as_object()).cloned().unwrap_or_default();
        let legacy_here = match &ask.inbox {
            crate::gasdrop_net::Inbox::Dir(dir) => {
                entry.get("job").and_then(|j| j.as_str()).is_some_and(|j| Path::new(j).starts_with(dir))
            }
            crate::gasdrop_net::Inbox::Url(_) => false,
        };
        let handed_over = jobs.contains_key(&relayer_key) || legacy_here;
        let asked_before: Vec<String> = jobs.keys().filter(|r| **r != relayer_key).cloned().collect();
        let mut job = None;
        let mut prove_secs = None;
        if credit.is_none() && !handed_over {
            let input =
                GasDropInput { claim: ask.claim.clone(), one_time_address: *one_time.value(), relayer: ask.relayer };
            let journal =
                verify_gas_drop(&input).map_err(|e| anyhow!("the gas-drop statement does not hold natively: {e:?}"))?;
            ensure!(journal.nullifier == ask.nullifier, "the gas-drop receipt's N is not the claim's");
            let elf = std::fs::read(&ask.elf)
                .with_context(|| format!("reading the gas-drop guest {} (--gas-drop-elf)", ask.elf.display()))?;
            let env =
                risc0_zkvm::ExecutorEnv::builder().write_slice(&input.encode()).build().map_err(|e| anyhow!("{e}"))?;
            let t = std::time::Instant::now();
            let info = tokio::task::block_in_place(|| {
                risc0_zkvm::default_prover().prove_with_opts(env, &elf, &risc0_zkvm::ProverOpts::succinct())
            })
            .map_err(|e| anyhow!("proving the gas-drop receipt: {e}"))?;
            prove_secs = Some(t.elapsed().as_secs_f64());
            // Nothing leaves this machine but a receipt of this guest with exactly the journal computed above.
            crate::gasdrop_net::check_receipt(
                &info.receipt,
                &crate::gasdrop_net::image_id_of(&elf)?,
                &journal.encode(),
            )?;
            let value = serde_json::json!({
                "kind": "gas-drop",
                "receipt": serde_json::to_value(&info.receipt)?,
                "oneTimeNpk": hx(&keys.npk),
                "oneTimeVpk": hx(&keys.vpk),
            });
            let path = match &ask.inbox {
                crate::gasdrop_net::Inbox::Dir(dir) => {
                    std::fs::create_dir_all(dir).with_context(|| format!("the relayer's inbox {}", dir.display()))?;
                    let path = dir.join(format!("gas-drop-{}-{}.json", &key[2..18], &relayer_key[2..10]));
                    write_json_atomic(&path, &value)?;
                    path.display().to_string()
                }
                crate::gasdrop_net::Inbox::Url(url) => crate::gasdrop_net::post_job(url, &value).await?,
            };
            if let Some(entry) = book.get_mut(&key).and_then(|v| v.as_object_mut()) {
                let jobs = entry.entry("jobs").or_insert_with(|| serde_json::json!({}));
                if let Some(jobs) = jobs.as_object_mut() {
                    jobs.insert(relayer_key.clone(), serde_json::json!(path));
                }
            }
            write_json_atomic(&ask.record, &serde_json::Value::Object(book.clone()))?;
            job = Some(path);
        }
        // The relayer's credit, sealed to the one-time account and pending until it is received (from LEZ v0.4.0:
        // `receive_credit` below) or the claim sweeps it (the release candidates).
        let deadline = started + std::time::Duration::from_secs(ask.wait_secs);
        while credit.is_none() {
            ensure!(
                std::time::Instant::now() < deadline,
                "no credit to the one-time account {} after {} s: the relayer has not sent it (its log says why; it sends one drop per N, and a receipt for this N bound to another account is refused). Run the claim again to wait more, or name another relayer (--relayer, --gas-drop-inbox): it gets a receipt of its own for the same one-time account; or pay the LEZ fee from your own private account (--no-gas-drop: the dry run's fee payer line says what that reveals)",
                hx(one_time.value()),
                ask.wait_secs
            );
            tokio::time::sleep(std::time::Duration::from_secs(3)).await;
            credit = self.pending_credit(one_time).await?;
        }
        let (pending, sealed) = credit.expect("checked above");
        // From LEZ v0.4.0, a private transaction whose public part can fail pays its fee from its payer's note
        // alone. A claim's or a burn's can fail, because the bridge program may refuse it. The sequencer wants the
        // fee fallback, and only the note keeps it (lez/wallet/src/lib.rs, `public_part_can_fail`: "Fee payer …
        // holds 0, short of the fee"). A credit pending to the payer does not count. So the one-time account first
        // receives the relayer's credit in a private transaction of its own. The native program's credit cannot
        // fail, so that transaction's fee comes out of what it credits. The claim then pays from the note.
        #[cfg(feature = "lez-040")]
        let credit = {
            let _ = pending;
            self.receive_credit(one_time, deadline).await?
        };
        #[cfg(not(feature = "lez-040"))]
        let credit = pending;
        self.private_fee_payer = Some(one_time);
        Ok(GasDropDone {
            one_time,
            credit,
            sealed,
            job,
            asked_before,
            resumed,
            prove_secs,
            secs: started.elapsed().as_secs_f64(),
        })
    }

    async fn set_private_fee_payer(&mut self, id: AccountId) -> Result<()> {
        ensure!(
            self.wallet.storage().key_chain().private_account(id).is_some(),
            "LEZ's wallet does not hold the private account {id}"
        );
        self.private_fee_payer = Some(id);
        Ok(())
    }

    async fn private_account(&mut self, id: AccountId) -> Result<Option<lee::Account>> {
        if !self.synced {
            self.sync_wallet().await.map_err(|e| anyhow!("syncing the LEZ wallet with the zone: {e}"))?;
            self.synced = true;
        }
        Ok(self.wallet.get_account_private(id))
    }
}

// ---- the mini-app devnet's zone, over its HTTP methods (a stand-in for a sequencer) ----------------

/// The zone of the mini-app's devnet (`cli/examples/miniapp_devnet.rs`: LEZ v0.4.0-rc1's state transition
/// with the bridge program, in the LEZ harness), reached over the devnet's HTTP methods in place of a
/// sequencer's RPC. A stand-in for tests: reads are `zone.applied` and `zone.actor_state`; a call is
/// sent with `module.submit`, which the devnet signs and settles as LEZ's wallet sends a public call
/// (this side holds no LEZ key). Loopback addresses only.
#[derive(Clone, Debug)]
pub struct DevnetZone {
    /// The devnet's endpoint, `http://127.0.0.1:PORT/rpc`.
    pub url: String,
}

impl DevnetZone {
    pub fn new(url: &str) -> Result<Self> {
        let u = url::Url::parse(url).with_context(|| format!("the devnet's URL {url}"))?;
        if u.scheme() != "http" {
            bail!("the devnet's URL must be http:// (a local devnet), not {}", u.scheme());
        }
        match u.host_str() {
            Some("127.0.0.1" | "localhost" | "[::1]") => {}
            other => bail!("the devnet zone is a local stand-in: {other:?} is not a loopback address"),
        }
        Ok(Self { url: url.to_string() })
    }

    /// One method of the devnet: `{"method", "params"}` posted to its endpoint; its `result`, or its error.
    pub async fn call(&self, method: &str, params: serde_json::Value) -> Result<serde_json::Value> {
        use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
        let u = url::Url::parse(&self.url)?;
        let host = u.host_str().unwrap_or("127.0.0.1").trim_matches(['[', ']']).to_string();
        let port = u.port_or_known_default().unwrap_or(80);
        let path = if u.path().is_empty() { "/" } else { u.path() };
        let body = serde_json::json!({ "method": method, "params": params }).to_string();
        let request = format!(
            "POST {path} HTTP/1.1\r\nHost: {host}:{port}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\
             Connection: close\r\n\r\n{body}",
            body.len()
        );
        let mut stream = tokio::net::TcpStream::connect((host.as_str(), port))
            .await
            .with_context(|| format!("connection to the devnet at {}", self.url))?;
        stream.write_all(request.as_bytes()).await?;
        let mut raw = Vec::new();
        stream.read_to_end(&mut raw).await?;
        let at =
            raw.windows(4).position(|w| w == b"\r\n\r\n").ok_or_else(|| anyhow!("the devnet's reply has no body"))?;
        let reply: serde_json::Value =
            serde_json::from_slice(&raw[at + 4..]).with_context(|| format!("the devnet's reply to {method}"))?;
        if reply["ok"] != serde_json::Value::Bool(true) {
            bail!("the devnet refused {method}: {}", reply["error"].as_str().unwrap_or("no reason given"));
        }
        Ok(reply["result"].clone())
    }
}

fn devnet_account(v: &serde_json::Value, what: &str) -> Result<AccountId> {
    Ok(AccountId::new(crate::h32(v.as_str().ok_or_else(|| anyhow!("{what}: not a string"))?)?))
}

impl Ledger for DevnetZone {
    async fn applied(&self, program: AccountId) -> Result<Vec<Applied>> {
        Ok(self.included(program).await?.applied)
    }

    async fn included(&self, program: AccountId) -> Result<Included> {
        let r = self.call("zone.applied", serde_json::json!({ "program": hx(program.value()) })).await?;
        let calls = |list: &serde_json::Value| -> Result<Vec<Applied>> {
            let mut out = Vec::new();
            for a in list.as_array().into_iter().flatten() {
                let to =
                    Actor::new(devnet_account(&a["account"], "account")?, devnet_account(&a["program"], "program")?);
                let message = hex::decode(a["message"].as_str().unwrap_or_default().trim_start_matches("0x"))?;
                out.push(Applied { to, message });
            }
            Ok(out)
        };
        if !r["applied"].is_array() {
            bail!("zone.applied: no list");
        }
        let mut touched = HashSet::new();
        for t in r["touched"].as_array().ok_or_else(|| anyhow!("zone.applied: no touched list"))? {
            touched.insert(devnet_account(t, "touched")?);
        }
        // `refused`: a devnet older than the list sends none.
        Ok(Included { applied: calls(&r["applied"])?, refused: calls(&r["refused"])?, touched })
    }

    async fn actor_state(&self, actor: Actor) -> Result<Vec<u8>> {
        let r = self
            .call(
                "zone.actor_state",
                serde_json::json!({ "program": hx(actor.program_account_id.value()), "account": hx(actor.account_id.value()) }),
            )
            .await?;
        Ok(hex::decode(r["state"].as_str().unwrap_or_default().trim_start_matches("0x"))?)
    }

    async fn submit(&mut self, call: &LezCall) -> Result<String> {
        let mut accounts = Vec::new();
        for m in &call.mentions {
            let a = m.actor();
            let mut v =
                serde_json::json!({ "account": hx(a.account_id.value()), "program": hx(a.program_account_id.value()) });
            match m {
                Mention::Pda { seed, .. } => {
                    v["kind"] = "pda".into();
                    v["seed"] = hx(seed.as_bytes()).into();
                }
                Mention::Signer(_) => v["kind"] = "signer".into(),
                Mention::Other(_, None) => v["kind"] = "public".into(),
                Mention::Other(_, Some(_)) => bail!("the devnet zone admits no new public account by its key"),
                Mention::PrivateSelf(_) => v["kind"] = "private_self".into(),
            }
            accounts.push(v);
        }
        let r = self
            .call(
                "module.submit",
                serde_json::json!({
                    "what": call.what, "message": hx(&call.bytes()?),
                    "accounts": accounts, "root_index": call.root_index,
                }),
            )
            .await?;
        if r["settled"] != serde_json::Value::Bool(true) {
            match r["exit_code"].as_u64() {
                Some(code) => bail!(program_refusal(code as u32, "returned by the program on the devnet")),
                None => bail!("the devnet did not settle it: {}", r["revert"]),
            }
        }
        Ok(format!("devnet block {}", r["block"]))
    }
}

// ---- the operator's own LEZ node in Logos Core, through its lez_core module ----------------------------

/// Logos Core's LEZ module.
pub const LEZ_CORE: &str = "lez_core";

/// The zone through Logos Core's `lez_core` module (0.8.1; `--lez-core`, the relayer module only): nothing here opens
/// a LEZ connection.
///
/// - History: the blocks of the sequencer `lez_core` runs for the operator (`start_sequencer`, a follower of the zone's
///   channel from the operator's Logos Blockchain node), read incrementally by `ferrata_wallet::lezcore` and kept in
///   the relayer's state directory (`lez-core-scan.json`): each round reads the blocks after the last one read (and
///   that one again, to see it is still there).
/// - Actor states: `get_account_public`, from `lez_core`'s open wallet (its sequencer endpoint).
/// - Calls: `send_generic_public_transaction` by that wallet, paid by the relayer's LEZ account (`payer`, a key of the
///   wallet), then `poll_transaction_status` until the transaction is in a block. Public calls only (a root import, a
///   fee collection): a private call needs `send_generic_private_transaction_with_accounts`, which the relayer does
///   not make.
pub struct LezCoreZone {
    call: crate::logos_send::ModuleCall,
    pub payer: AccountId,
    pub tier: ferrata_wallet::lezcore::Tier,
    record: Option<PathBuf>,
    timeout: std::time::Duration,
    include_wait: std::time::Duration,
    scan: std::sync::Mutex<Option<ferrata_wallet::lezcore::Scan>>,
    last: std::sync::Mutex<serde_json::Value>,
    sequencer_addr: std::sync::Mutex<Option<String>>,
}

impl LezCoreZone {
    pub fn new(
        call: crate::logos_send::ModuleCall,
        payer: AccountId,
        tier: ferrata_wallet::lezcore::Tier,
        record: Option<PathBuf>,
        timeout: std::time::Duration,
        include_wait: std::time::Duration,
    ) -> Self {
        LezCoreZone {
            call,
            payer,
            tier,
            record,
            timeout,
            include_wait,
            scan: std::sync::Mutex::new(None),
            last: std::sync::Mutex::new(serde_json::Value::Null),
            sequencer_addr: std::sync::Mutex::new(None),
        }
    }

    fn lez(&self, method: &str, args: &serde_json::Value) -> Result<String> {
        let (call, timeout) = (self.call, self.timeout);
        blocking(|| call(LEZ_CORE, method, args, timeout)).map_err(|e| anyhow!("lez_core.{method}: {e}"))
    }

    /// At the start: `lez_core`'s sequencer answers and is not starting or failed, its wallet is open, and it holds the
    /// payer.
    pub fn preflight(&self) -> Result<()> {
        let status = self.lez("getStatus", &serde_json::json!([]))?;
        let v: serde_json::Value = serde_json::from_str(&status).unwrap_or(serde_json::Value::Null);
        ensure!(
            v["state"].as_str().is_some_and(|s| s != "Starting" && s != "StartFailed"),
            "lez_core runs no LEZ node (getStatus answered {status:?}): start the operator's node in Logos Core first \
             (setup_sequencer and start_sequencer; docs/guides/operator-guide.md)"
        );
        let addr = self.lez("get_sequencer_addr", &serde_json::json!([]))?;
        ensure!(
            !addr.trim().is_empty(),
            "lez_core's wallet is not open (get_sequencer_addr answered nothing): open it first (lez_core.open)"
        );
        *self.sequencer_addr.lock().unwrap_or_else(|e| e.into_inner()) = Some(addr.trim().to_string());
        let payer = self.lez("get_account_public", &serde_json::json!([hx(self.payer.value())]))?;
        ensure!(
            !payer.trim().is_empty(),
            "lez_core's wallet does not know the account {} (--lez-account), which pays the relayer's LEZ fees",
            hx(self.payer.value())
        );
        Ok(())
    }

    /// The `lezVia` of the daemon's lines: the path, the node's tier and the last round's reads.
    pub fn describe(&self) -> serde_json::Value {
        serde_json::json!({
            "path": "logos", "module": LEZ_CORE,
            "history": "getLastFinalizedBlockId, getBlocks (incremental) and getAccount, on the LEZ node lez_core runs",
            "states": "get_account_public (lez_core's wallet)",
            "sends": "send_generic_public_transaction, poll_transaction_status (lez_core's wallet)",
            "walletSequencer": self.sequencer_addr.lock().map(|a| a.clone()).unwrap_or_default(),
            "finalTier": self.tier.name(),
            "lastRound": self.last.lock().map(|l| l.clone()).unwrap_or_default(),
        })
    }

    fn load(&self, program: AccountId) -> ferrata_wallet::lezcore::Scan {
        use ferrata_wallet::lezcore::Scan;
        let kept = self
            .record
            .as_ref()
            .and_then(|p| std::fs::read(p).ok())
            .and_then(|b| serde_json::from_slice::<serde_json::Value>(&b).ok())
            .and_then(|v| Scan::from_json(&v).ok())
            .filter(|s| s.program == *program.value());
        kept.unwrap_or_else(|| Scan::new(*program.value()))
    }
}

/// A blocking call (Logos Core's module call) from async code: on a multi-threaded runtime, without holding up its
/// other tasks.
fn blocking<T>(f: impl FnOnce() -> T) -> T {
    match tokio::runtime::Handle::try_current().map(|h| h.runtime_flavor()) {
        Ok(tokio::runtime::RuntimeFlavor::MultiThread) => tokio::task::block_in_place(f),
        _ => f(),
    }
}

impl Ledger for LezCoreZone {
    async fn applied(&self, program: AccountId) -> Result<Vec<Applied>> {
        Ok(self.included(program).await?.applied)
    }

    async fn included(&self, program: AccountId) -> Result<Included> {
        let mut guard = self.scan.lock().unwrap_or_else(|e| e.into_inner());
        let mut scan = match guard.take() {
            Some(s) if s.program == *program.value() => s,
            _ => self.load(program),
        };
        let before = scan.clone();
        let (call, timeout) = (self.call, self.timeout);
        let mut f = |m: &str, a: &serde_json::Value| call(LEZ_CORE, m, a, timeout);
        let result = blocking(|| scan.round(&mut f, self.tier));
        let (round, all) = match result {
            Ok(x) => x,
            Err(e) => {
                *guard = Some(before);
                bail!("lez_core: the zone's blocks: {e}");
            }
        };
        if scan != before {
            if let Some(p) = &self.record {
                write_json_atomic(p, &scan.to_json())?;
            }
        }
        *self.last.lock().unwrap_or_else(|e| e.into_inner()) = serde_json::json!({
            "tip": round.tip, "blocksRead": round.blocks_read, "calls": round.calls, "keptTo": round.kept_to,
            "rescanned": round.rescanned, "privateTxs": round.private_txs,
        });
        *guard = Some(scan);
        let to = |s: &ferrata_wallet::lezcore::Seen| Applied {
            to: Actor::new(AccountId::new(s.account), AccountId::new(s.program)),
            message: s.message.clone(),
        };
        Ok(Included {
            applied: all.applied.iter().map(to).collect(),
            refused: all.refused.iter().map(to).collect(),
            touched: all.touched.iter().map(|a| AccountId::new(*a)).collect(),
        })
    }

    async fn actor_state(&self, actor: Actor) -> Result<Vec<u8>> {
        let reply = self.lez("get_account_public", &serde_json::json!([hx(actor.account_id.value())]))?;
        Ok(ferrata_wallet::lezcore::actor_state(&reply, actor.program_account_id.value())
            .map_err(|e| anyhow!("lez_core.get_account_public: {e}"))?
            .unwrap_or_default())
    }

    async fn submit(&mut self, call: &LezCall) -> Result<String> {
        let mut ids = Vec::new();
        let mut signs = Vec::new();
        let mut programs = Vec::new();
        for m in &call.mentions {
            match m {
                Mention::PrivateSelf(_) => bail!("a private call is not sent through lez_core by the relayer"),
                Mention::Other(_, Some(_)) => bail!("lez_core's public send admits no new account by its key"),
                _ => {}
            }
            let a = m.actor();
            ids.push(hx(a.account_id.value()));
            signs.push(matches!(m, Mention::Signer(_)));
            programs.push(hx(a.program_account_id.value()));
        }
        let args = serde_json::json!([
            ids,
            call.root_index,
            signs,
            bytes_arg(&call.bytes()?),
            hx(self.payer.value()),
            programs,
            "",
            false
        ]);
        let reply = self.lez("send_generic_public_transaction", &args)?;
        let v: serde_json::Value = serde_json::from_str(&reply)
            .map_err(|e| anyhow!("lez_core.send_generic_public_transaction: not JSON ({e}): {reply}"))?;
        let tx = v["tx_hash"].as_str().unwrap_or_default().to_string();
        if v["success"] != serde_json::Value::Bool(true) || tx.is_empty() {
            bail!("lez_core did not send {}: {}", call.what, v["error"].as_str().unwrap_or(&reply));
        }
        // In a block: lez_core's wallet asks its sequencer.
        let deadline = std::time::Instant::now() + self.include_wait;
        loop {
            let found = self.lez("poll_transaction_status", &serde_json::json!([tx.trim_start_matches("0x")]))?;
            if found.trim() == "true" {
                return Ok(tx);
            }
            ensure!(
                std::time::Instant::now() < deadline,
                "lez_core sent {} as {tx}, not in a block within {} s (poll_transaction_status)",
                call.what,
                self.include_wait.as_secs()
            );
            tokio::time::sleep(std::time::Duration::from_secs(2)).await;
        }
    }
}

/// The canonical bytes argument of Logos Core's calls (`{"_bytes": base64url, unpadded}`), as
/// `ferrata_bridge_module` sends it (`calls/src/lez.rs`).
pub fn bytes_arg(b: &[u8]) -> serde_json::Value {
    const A: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut s = String::with_capacity(b.len().div_ceil(3) * 4);
    for c in b.chunks(3) {
        let n =
            (u32::from(c[0]) << 16) | (u32::from(*c.get(1).unwrap_or(&0)) << 8) | u32::from(*c.get(2).unwrap_or(&0));
        s.push(A[(n >> 18) as usize & 63] as char);
        s.push(A[(n >> 12) as usize & 63] as char);
        if c.len() > 1 {
            s.push(A[(n >> 6) as usize & 63] as char);
        }
        if c.len() > 2 {
            s.push(A[n as usize & 63] as char);
        }
    }
    serde_json::json!({ "_bytes": s })
}

/// The zone a relayer reaches: a sequencer through LEZ's wallet, the operator's own LEZ node through Logos Core's
/// `lez_core`, or the mini-app devnet's zone. One per daemon: the variants' sizes do not matter.
#[allow(clippy::large_enum_variant)]
pub enum Zone {
    #[cfg(feature = "lez-wallet")]
    Sequencer(Sequencer),
    LezCore(LezCoreZone),
    Devnet(DevnetZone),
}

impl Zone {
    /// `sequencer`, `lez_core` or `devnet`.
    pub fn kind(&self) -> &'static str {
        match self {
            #[cfg(feature = "lez-wallet")]
            Zone::Sequencer(_) => "sequencer",
            Zone::LezCore(_) => "lez_core",
            Zone::Devnet(_) => "devnet",
        }
    }
}

impl Ledger for Zone {
    async fn applied(&self, program: AccountId) -> Result<Vec<Applied>> {
        match self {
            #[cfg(feature = "lez-wallet")]
            Zone::Sequencer(s) => s.applied(program).await,
            Zone::LezCore(z) => z.applied(program).await,
            Zone::Devnet(d) => d.applied(program).await,
        }
    }

    async fn included(&self, program: AccountId) -> Result<Included> {
        match self {
            #[cfg(feature = "lez-wallet")]
            Zone::Sequencer(s) => s.included(program).await,
            Zone::LezCore(z) => z.included(program).await,
            Zone::Devnet(d) => d.included(program).await,
        }
    }

    async fn actor_state(&self, actor: Actor) -> Result<Vec<u8>> {
        match self {
            #[cfg(feature = "lez-wallet")]
            Zone::Sequencer(s) => s.actor_state(actor).await,
            Zone::LezCore(z) => z.actor_state(actor).await,
            Zone::Devnet(d) => d.actor_state(actor).await,
        }
    }

    async fn submit(&mut self, call: &LezCall) -> Result<String> {
        match self {
            #[cfg(feature = "lez-wallet")]
            Zone::Sequencer(s) => s.submit(call).await,
            Zone::LezCore(z) => z.submit(call).await,
            Zone::Devnet(d) => d.submit(call).await,
        }
    }

    async fn private_account(&mut self, id: AccountId) -> Result<Option<lee::Account>> {
        match self {
            #[cfg(feature = "lez-wallet")]
            Zone::Sequencer(s) => s.private_account(id).await,
            Zone::LezCore(z) => z.private_account(id).await,
            Zone::Devnet(d) => d.private_account(id).await,
        }
    }
}

// ---- the light-client instance a configuration reads ---------------------------------------------

/// `instance(id)` of the attestation program, as the zone holds it.
#[derive(Clone, Debug)]
pub struct InstanceView {
    pub active: bool,
    /// Jobs applied (the activation included).
    pub applied: u64,
    /// `finalized_header.beacon.slot` of the instance's store.
    pub finalized_slot: u64,
}

/// A `header(id, slot)` record: its beacon slot and what it binds of the execution block.
#[derive(Clone, Debug)]
pub struct RecordView {
    pub slot: u64,
    pub execution: ferrata_core::witness::ExecutionSummary,
}

impl RecordView {
    pub fn show(&self) -> String {
        use ferrata_core::witness::ExecutionSummary as E;
        match &self.execution {
            E::Payload { block_number, block_hash, timestamp, .. } => {
                format!(
                    "header(id, {}): execution block {block_number} {} (time {timestamp})",
                    self.slot,
                    hx(block_hash)
                )
            }
            E::BlockHash(h) => format!("header(id, {}): Gloas record, bound block hash {}", self.slot, hx(h)),
            E::None => format!("header(id, {}): Altair record, no execution data", self.slot),
        }
    }
}

/// `instance(id)`, if the zone holds it; its store's finalized slot read from the `CompactStore`.
pub async fn instance<L: Ledger>(
    ledger: &L,
    attestation: AccountId,
    instance_id: &Hash,
) -> Result<Option<InstanceView>> {
    let bytes = ledger.actor_state(ferrata_lez_wire::instance_actor(attestation, instance_id)).await?;
    if bytes.is_empty() {
        return Ok(None);
    }
    let state = ferrata_lez_wire::InstanceState::try_from_slice(&bytes)
        .map_err(|e| anyhow!("instance(id) holds no instance state: {e}"))?;
    let store = ferrata_core::witness::CompactStore::decode(&state.store)
        .map_err(|e| anyhow!("instance(id)'s store does not decode: {e:?}"))?;
    Ok(Some(InstanceView { active: state.active, applied: state.applied, finalized_slot: store.finalized.slot }))
}

/// `header(id, slot)`'s record, if written.
pub async fn record<L: Ledger>(
    ledger: &L,
    attestation: AccountId,
    instance_id: &Hash,
    slot: u64,
) -> Result<Option<RecordView>> {
    let bytes = ledger.actor_state(ferrata_lez_wire::header_actor(attestation, instance_id, slot)).await?;
    if bytes.is_empty() {
        return Ok(None);
    }
    let state = ferrata_lez_wire::RecordState::try_from_slice(&bytes)
        .map_err(|e| anyhow!("header(id, {slot}) holds no record: {e}"))?;
    let header = state.header().map_err(|code| {
        anyhow!("header(id, {slot})'s record does not decode (the attestation program's code {code})")
    })?;
    Ok(Some(RecordView { slot: header.beacon.slot, execution: header.execution }))
}

/// The zone's part of `status`: the configuration, its instance's newest record, the newest import
/// and the record it read, the burns published.
pub async fn zone_status<L: Ledger>(ledger: &L, ctx: &Context, history: &History) -> Result<Vec<String>> {
    let mut out = Vec::new();
    match ledger.bridge_image(ctx.program).await? {
        None => {}
        Some(id) => out.push(match BridgeProgram::of_image_id(&id) {
            Ok(BridgeProgram::B1) => format!(
                "zone: bridge program ferrata_bridge_b1 (image {}, the test network's, before ADR 0046): claims are sent \
                 in its layout, with a fee-schedule range",
                hx(&id)
            ),
            Ok(BridgeProgram::F13) => {
                format!("zone: bridge program ferrata_bridge_lezfee (image {}, this tree's, ADR 0048)", hx(&id))
            }
            Err(e) => format!("zone: {e}"),
        }),
    }
    let config = match read(ledger, config_actor(ctx.program, &ctx.cid)).await? {
        Some(BridgeState::Config(bw::ConfigState::Ready { config, gate, sunset, .. })) => {
            out.push(format!(
                "zone: configuration ready, sunset {sunset}; attestation program {}, instance {}",
                hx(config.attestation.value()),
                hx(&config.instance_id)
            ));
            out.push(gate_line("freezes of the whole configuration", &gate));
            if let Some(BridgeState::Token(t)) = read(ledger, token_actor(ctx.program, &ctx.cid, &[0; 20])).await? {
                out.push(gate_line("freezes of ETH", &t.gate));
            }
            out.push(format!("  gate {gate:?}"));
            config
        }
        other => {
            out.push(format!("zone: configuration {other:?}"));
            return Ok(out);
        }
    };
    match instance(ledger, config.attestation, &config.instance_id).await? {
        Some(i) => {
            out.push(format!(
                "  instance: active {}, {} jobs applied, finalized slot {}",
                i.active, i.applied, i.finalized_slot
            ));
            match record(ledger, config.attestation, &config.instance_id, i.finalized_slot).await? {
                Some(r) => out.push(format!("  newest record: {}", r.show())),
                None => out.push(format!("  newest record: header(id, {}) not written yet", i.finalized_slot)),
            }
        }
        None => out.push("  instance(id) is not on this zone (its records are read where written)".to_string()),
    }
    match history.imports.iter().max_by_key(|(n, _)| *n) {
        Some((n, slot)) => {
            let read_from = match record(ledger, config.attestation, &config.instance_id, *slot).await? {
                Some(r) => r.show(),
                None => format!("header(id, {slot}), not readable"),
            };
            out.push(format!(
                "  newest imported root: root(cid, {n}) ({} imports), from {read_from}",
                history.roots.len()
            ));
        }
        None => out.push("  no root imported yet".to_string()),
    }
    out.push(format!("  burns published: {}", history.burns.len()));
    Ok(out)
}

/// A plain description of what `call` makes public.
pub fn reveals(call: &LezCall) -> &'static str {
    match &call.message {
        BridgeMessage::Claim { .. } => {
            "PLAINTEXT CLAIM: the whole witness is public — which deposit (leaf, depositor, j), the secret s, the destination; \
             anyone can link this mint to the Ethereum deposit"
        }
        BridgeMessage::ClaimPrivately { .. } if call.wire.is_some() => {
            "private claim to the test network's ferrata_bridge_b1: N, the token, the denomination, the root read, the fee \
             schedule range it names (deposits on the other side of a fee change are not in its set), the relayer, when \
             (its block); not the deposit, the path, s or the private destination"
        }
        BridgeMessage::ClaimPrivately { .. } => {
            "private claim: N, the token, the denomination, the root read, the relayer, when (its block); \
             not the deposit, the path, s, the private destination or a fee schedule range"
        }
        BridgeMessage::Burn { .. } if matches!(call.mentions.first(), Some(Mention::PrivateSelf(_))) => {
            "private burn: the note (r, memo, mac, COut), the token, the denomination and the time; \
             not the holder (a private account, shown as an alias) or the Ethereum recipient (encrypted in the memo)"
        }
        BridgeMessage::Burn { .. } => {
            "burn: the holder's account (a public holding), the token, the denomination, the time and the note (r, memo, mac, COut); \
             not the Ethereum recipient (encrypted in the memo)"
        }
        BridgeMessage::Transfer { .. } if matches!(call.mentions.first(), Some(Mention::PrivateSelf(_))) => {
            "private transfer: the token, the amount, the recipient's account and its public holding, the time; \
             not the sender (a private account, shown as an alias) or what it holds"
        }
        BridgeMessage::Transfer { .. } => {
            "transfer: the sender's account and its public holding, the token, the amount, the recipient's account and its \
             public holding, the time"
        }
        _ => "the whole message",
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use ferrata_lez_bridge_wire::ClaimWitness;

    /// Rule (A)'s Echo (`ferrata echo`): one public call of the bridge program at the payer's own actor, signed by
    /// it, whose bytes are `BridgeMessage::Echo`'s, variant 3 followed by the nonce: what checkpoint-core's wire
    /// decoder reads as `Echo { nonce }` when the rule (A) prover looks for Y (`lez_0_4_0::rule::run_checkpoint`).
    #[test]
    fn an_echo_is_variant_3_with_the_nonce_signed_at_the_payers_own_actor() {
        let program = AccountId::new([0xb1; 32]);
        let payer = AccountId::new([0x22; 32]);
        let nonce = [0xec; 32];
        let call = echo_call(program, payer, nonce);
        let bytes = call.bytes().unwrap();
        assert_eq!(bytes[0], 3, "BridgeMessage::Echo is variant 3");
        assert_eq!(&bytes[1..], &nonce, "then the nonce, nothing else");
        assert_eq!(BridgeMessage::try_from_slice(&bytes).unwrap(), BridgeMessage::Echo { nonce });
        assert_eq!(call.root_index, 0);
        assert!(call.wire.is_none());
        match call.mentions.as_slice() {
            [Mention::Signer(a)] => assert_eq!(*a, own_actor(program, payer)),
            other => panic!("one signer mention expected, got {other:?}"),
        }
    }

    /// A zone's blocks now, by id, for [`replaced_above`]: each read counted.
    fn zone_now<'a>(
        chain: &'a std::collections::HashMap<u64, [u8; 32]>,
        reads: &'a std::cell::Cell<usize>,
    ) -> impl FnMut(u64) -> std::future::Ready<Result<Option<[u8; 32]>>> + 'a {
        move |b| {
            reads.set(reads.get() + 1);
            std::future::ready(Ok(chain.get(&b).copied()))
        }
    }

    /// The public testnet's 19 Dec 00:50Z case and its neighbours: a wallet that read blocks 20-23 near the head, the
    /// zone then replacing its blocks above 21 (or none, or all of them).
    #[tokio::test]
    async fn a_wallet_goes_back_to_the_newest_block_the_zone_did_not_replace() {
        let h = |n: u8| [n; 32];
        let tracked = vec![(20, h(20)), (21, h(21)), (22, h(22)), (23, h(23))];
        let reads = std::cell::Cell::new(0);
        // Unchanged: one read (the newest), nothing to do.
        let same: std::collections::HashMap<u64, [u8; 32]> = tracked.iter().copied().collect();
        assert_eq!(replaced_above(&tracked, zone_now(&same, &reads)).await.unwrap(), None);
        assert_eq!(reads.get(), 1);
        // 22 and 23 replaced (new hashes): back to 21, the newest unchanged.
        let mut replaced = same.clone();
        replaced.insert(22, h(122));
        replaced.insert(23, h(123));
        reads.set(0);
        assert_eq!(replaced_above(&tracked, zone_now(&replaced, &reads)).await.unwrap(), Some(21));
        assert_eq!(reads.get(), 3, "23, then 22, then 21");
        // The newest gone (the zone's head below it now): back to the newest it still holds unchanged.
        let mut shorter = same.clone();
        shorter.remove(&23);
        assert_eq!(replaced_above(&tracked, zone_now(&shorter, &reads)).await.unwrap(), Some(22));
        // Every kept block replaced: back to the block before the oldest.
        let all: std::collections::HashMap<u64, [u8; 32]> = tracked.iter().map(|(b, _)| (*b, h(99))).collect();
        assert_eq!(replaced_above(&tracked, zone_now(&all, &reads)).await.unwrap(), Some(19));
        // Nothing kept: nothing to check.
        assert_eq!(replaced_above(&[], zone_now(&same, &reads)).await.unwrap(), None);
    }

    /// `FERRATA_RPC_PACE_MS` as the wallet's sync and the history's block ranges read it: milliseconds, else 500.
    #[test]
    fn the_rpc_pace_is_ferrata_rpc_pace_ms_or_half_a_second() {
        use std::time::Duration;
        assert_eq!(pace_of(None), Duration::from_millis(500), "unset: at most two calls a second");
        assert_eq!(pace_of(Some("1000")), Duration::from_secs(1));
        assert_eq!(pace_of(Some("0")), Duration::ZERO, "a sequencer of one's own");
        assert_eq!(pace_of(Some("fast")), Duration::from_millis(500), "not a number: the default");
    }

    /// The history (`included`: `ferrata status`, `scan`, `claim` and `burn`) reads the zone one call at a time, each
    /// call at least the pace after the one before (the first too), a refused range (the 10 MiB cap) asked again
    /// halved after the same pause, every block handed on once and in order. Before the pause, `ferrata status` made at
    /// least 46 calls in 13.1 s of LEZ's public testnet (22 Dec 2026).
    #[tokio::test]
    async fn the_history_is_read_one_paced_call_at_a_time() {
        let pace = std::time::Duration::from_millis(30);
        let calls = std::cell::RefCell::new(Vec::new());
        let mut got = Vec::new();
        let mut span = span::Span::new(span::MAX_SPAN);
        let t0 = std::time::Instant::now();
        // 3,000 blocks; a call for more than 600 of them is refused, as the public testnet's cap refuses a dense stretch.
        let read = |start: u64, end: u64| {
            calls.borrow_mut().push((std::time::Instant::now(), start, end));
            std::future::ready(if end - start + 1 > 600 {
                Err(anyhow!("-32008 Response is too big"))
            } else {
                Ok((start..=end).collect::<Vec<u64>>())
            })
        };
        read_ranges_paced(1, 3_000, pace, &mut span, read, |b| got.push(b)).await.unwrap();
        assert_eq!(got, (1..=3_000).collect::<Vec<u64>>(), "every block once, in order");
        let calls = calls.into_inner();
        let ranges: Vec<(u64, u64)> = calls.iter().map(|&(_, s, e)| (s, e)).collect();
        assert_eq!(
            ranges,
            [(1, 1024), (1, 512), (513, 1024), (1025, 1536), (1537, 2048), (2049, 3000), (2049, 2560), (2561, 3000)],
            "halved after each refusal, grown back after 4 clean calls"
        );
        assert!(calls[0].0 - t0 >= pace, "the first call waits the pace too");
        for w in calls.windows(2) {
            let (a, b) = ((w[0].1, w[0].2), (w[1].1, w[1].2));
            assert!(w[1].0 - w[0].0 >= pace, "the calls for {a:?} and {b:?} are closer than the pace");
        }
    }

    /// A range the zone refuses even at one block a call ends the read with the zone's error, after 11 calls (1,024
    /// blocks halved to 1).
    #[tokio::test]
    async fn a_history_read_refused_at_one_block_a_call_is_an_error() {
        let mut calls = 0;
        let mut span = span::Span::new(span::MAX_SPAN);
        let read = |_: u64, _: u64| {
            calls += 1;
            std::future::ready(Err::<Vec<u64>, _>(anyhow!("-32008 Response is too big")))
        };
        let e = read_ranges_paced(1, 10, std::time::Duration::ZERO, &mut span, read, |_| ()).await.unwrap_err();
        assert!(e.to_string().contains("get_block_range 1..1: -32008 Response is too big"), "{e}");
        assert_eq!(calls, 11);
    }

    /// The kept hashes round-trip through their file, oldest first; a missing or broken file is no blocks.
    #[cfg(feature = "lez-wallet")]
    #[test]
    fn the_kept_block_hashes_round_trip() {
        let dir = std::env::temp_dir().join(format!("ferrata-synced-blocks-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join(SYNCED_BLOCKS_FILE);
        assert!(read_synced_blocks(&path).is_empty());
        let kept = vec![(7u64, [7u8; 32]), (5, [5u8; 32])];
        write_synced_blocks(&path, &kept).unwrap();
        assert_eq!(read_synced_blocks(&path), vec![(5, [5u8; 32]), (7, [7u8; 32])]);
        std::fs::write(&path, b"not json").unwrap();
        assert!(read_synced_blocks(&path).is_empty());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// C16 (LEZ #1132): the configuration `ferrata`, seqnet-txs and seqnet-fund write names their own gas limit,
    /// 4,000,000, read back as such by the LEZ wallet this build links (v0.4.0's under `lez-040`), not LEZ's default.
    /// Under `lez-041` the configuration also reads FERRATA_ZONE_ID, so this test holds the pin tests' lock.
    #[cfg(feature = "lez-wallet")]
    #[test]
    fn the_wallet_configuration_names_the_tools_own_gas_limit() {
        #[cfg(feature = "lez-041")]
        let _pin = crate::lezver::ZONE_PIN_TEST_LOCK.lock().unwrap();
        let config: wallet::config::WalletConfig =
            serde_json::from_str(&wallet_config_json("http://127.0.0.1:1")).expect("LEZ's wallet reads the configuration");
        assert_eq!(config.gas_limit, 4_000_000);
        assert_ne!(config.gas_limit, wallet::DEFAULT_GAS_LIMIT, "not LEZ's own default");
        #[cfg(feature = "lez-040")]
        assert_eq!(wallet::DEFAULT_GAS_LIMIT, 10_000_000, "LEZ v0.4.0's default is MAX_GAS_EXEC (#1132)");
    }

    /// LEZ v0.4.1 (LEZ #1168): a zone pinned by FERRATA_ZONE_ID is written into LEZ's wallet configuration as its
    /// `zone_id`, in the form upstream's config deserializes (64 lowercase hex digits, no prefix: `ZoneId` is
    /// serde_with's `Hex`, `#[serde(transparent)]`, lez/sequencer/service/protocol/src/lib.rs:29-30), so the wallet
    /// signs for the pinned zone and nothing else — its `zone()` reads the configuration's zone, not another
    /// `getZoneId` answer, when it signs (lez/wallet/src/lib.rs:1275-1289). Unset, the configuration is byte for byte
    /// the one without the pin. A pin that is not a zone id is never written as a zone: the configuration does not
    /// deserialize, so the wallet refuses to open rather than sign for a zone the pin did not name.
    #[cfg(all(feature = "lez-wallet", feature = "lez-041"))]
    #[test]
    fn a_pinned_zone_is_written_into_the_wallet_configuration() {
        let _pin = crate::lezver::ZONE_PIN_TEST_LOCK.lock().unwrap();
        const ZONE: &str = "a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8";
        let unpinned = wallet_config_json("http://127.0.0.1:1");
        std::env::set_var("FERRATA_ZONE_ID", ZONE);
        let pinned = wallet_config_json("http://127.0.0.1:1");
        std::env::set_var("FERRATA_ZONE_ID", "not a zone id");
        let bad = wallet_config_json("http://127.0.0.1:1");
        std::env::remove_var("FERRATA_ZONE_ID");
        // Unset again: byte for byte the same configuration (the one every tag writes).
        assert_eq!(wallet_config_json("http://127.0.0.1:1"), unpinned);
        assert!(!unpinned.contains("zone_id"), "{unpinned}");
        // The pin, as LEZ's own wallet reads it back.
        let config: wallet::config::WalletConfig =
            serde_json::from_str(&pinned).expect("LEZ's wallet reads the configuration");
        assert_eq!(config.zone_id.map(|z| z.0), Some(crate::h32(ZONE).unwrap()));
        assert_eq!(config.gas_limit, 4_000_000, "the tools' own gas limit is untouched");
        assert!(pinned.contains(&format!("\"zone_id\": \"{ZONE}\"")), "{pinned}");
        // A pin that is not a zone id is not written as a zone: LEZ's wallet refuses the configuration.
        assert!(serde_json::from_str::<wallet::config::WalletConfig>(&bad).is_err(), "{bad}");
    }

    /// F.8: a plaintext claim publishes its deposit's leaf under any configuration of the program, so the leaf leaves
    /// every later private claim's anonymity set; only this configuration's claims spend a nullifier here.
    #[test]
    fn plaintext_claims_open_their_leaves_under_every_configuration() {
        let program = AccountId::new([7; 32]);
        let ctx = Context { program, cid: [1; 32], chain_id: 11_155_111, vault: [0xaa; 20] };
        let claim = |cid: Hash, leaf_index: u64, s: u8| {
            let witness = ClaimWitness {
                depositor: [0xd1; 20],
                token: [0; 20],
                amount: [2; 32],
                leaf_index,
                path: vec![[0; 32]; 32],
                s: [s; 32],
                kind: DestKind::Public as u8,
                dest: [9; 32],
            };
            let message = BridgeMessage::Claim { config_id: cid, leaf_count: 10, witness, relayer: None };
            Applied { to: config_actor(program, &cid), message: borsh::to_vec(&message).unwrap() }
        };
        let leaf = |leaf_index: u64, s: u8| {
            let c = inbound::commitment(&[s; 32], DestKind::Public, &[9; 32]);
            inbound::deposit_leaf(leaf_index, &[0xd1; 20], &[0; 20], &[2; 32], &c)
        };
        let h = history(&ctx, &[claim([1; 32], 3, 5), claim([2; 32], 4, 6)]);
        assert_eq!(h.opened, HashSet::from([leaf(3, 5), leaf(4, 6)]));
        assert_eq!(h.claimed.len(), 1, "only this configuration's claim spends a nullifier here");

        // A plaintext claim refused on chain (a full bucket, a frozen token) stays in its block with its witness: its
        // leaf is opened as well, under any configuration, but it spends no nullifier: the deposit stays claimable.
        // A refused call of another program, or a refused import, adds nothing (a refused burn's tag is used:
        // `refused_burns`).
        let other_program = Applied { to: config_actor(AccountId::new([8; 32]), &[1; 32]), ..claim([1; 32], 7, 9) };
        let import = BridgeMessage::ImportRoot {
            config_id: [1; 32],
            record_slot: 4,
            root: [3; 32],
            leaf_count: 12,
            proof: Default::default(),
        };
        let refused_import = Applied { to: config_actor(program, &[1; 32]), message: borsh::to_vec(&import).unwrap() };
        let mut refused = h.clone();
        refused.note_refused(&ctx, &[claim([1; 32], 5, 7), claim([2; 32], 6, 8), other_program, refused_import]);
        assert_eq!(refused.opened, HashSet::from([leaf(3, 5), leaf(4, 6), leaf(5, 7), leaf(6, 8)]));
        assert_eq!(refused.claimed, h.claimed, "a refused claim spends no nullifier");
        assert_eq!(refused.roots, h.roots, "a refused import imports nothing");
    }

    /// `history_of` reads a ledger's refused calls: the leaf of a refused plaintext claim leaves the anonymity set of
    /// every other deposit's private claim, and the owner of that deposit sees it opened (`flow::claim`'s line of 1).
    /// A zone serving a root and a token state, with the image id its loader names for the bridge account.
    struct Served {
        states: std::collections::HashMap<AccountId, Vec<u8>>,
        image: Option<[u8; 32]>,
    }
    impl Ledger for Served {
        async fn applied(&self, _: AccountId) -> Result<Vec<Applied>> {
            Ok(Vec::new())
        }
        async fn actor_state(&self, actor: Actor) -> Result<Vec<u8>> {
            Ok(self.states.get(&actor.account_id).cloned().unwrap_or_default())
        }
        async fn bridge_image(&self, _: AccountId) -> Result<Option<[u8; 32]>> {
            Ok(self.image)
        }
        async fn submit(&mut self, _: &LezCall) -> Result<String> {
            unreachable!("planning sends nothing")
        }
    }

    /// One deposit of 1000 to a public account, its root imported at 1, a token with one fee schedule from leaf 0
    /// (mint fee 5) known up to leaf `known_until`.
    fn served(image: Option<[u8; 32]>, known_until: u64) -> (Served, Context, OwnedDeposit, Vec<Hash>) {
        use ferrata_bridge_core::{chain_id_u256, inbound::VaultDeposit, tree::Tree};
        let program = AccountId::new([0x10; 32]);
        let ctx = Context { program, cid: [0x20; 32], chain_id: 11_155_111, vault: [0x30; 20] };
        let (s, dest) = ([0x50; 32], [0x40; 32]);
        let mut amount = [0u8; 32];
        amount[16..].copy_from_slice(&1_000u128.to_be_bytes());
        let commitment = inbound::commitment(&s, DestKind::Public, &dest);
        let leaf = inbound::deposit_leaf(0, &[0x60; 20], &[0; 20], &amount, &commitment);
        let fid = inbound::deposit_id(&chain_id_u256(ctx.chain_id), &ctx.vault, 0, &leaf);
        let deposit = VaultDeposit { depositor: [0x60; 20], j: 0, leaf_index: 0, token: [0; 20], amount, commitment };
        let owned = OwnedDeposit {
            deposit,
            s,
            kind: DestKind::Public,
            account_index: 0,
            dest,
            leaf,
            nullifier: inbound::nullifier(&s, &fid),
        };
        let unlimited = bw::CapParams { capacity: u128::MAX, refill_per_second: u128::MAX };
        let controls = bw::Controls {
            admin: [1; 32],
            freeze_authority: [2; 32],
            fee_recipient: [3; 32],
            floor: bw::CapParams { capacity: 1, refill_per_second: 1 },
            token_cap: unlimited,
            global_cap: unlimited,
        };
        let root = BridgeState::Root(RootState {
            config_id: ctx.cid,
            evm_chain_id: ctx.chain_id,
            vault: ctx.vault,
            leaf_count: 1,
            root: Tree::from_leaves(vec![leaf]).unwrap().root(),
            record_slot: 1,
            block_number: 2,
        });
        let token = BridgeState::Token(TokenState {
            config_id: ctx.cid,
            evm_chain_id: ctx.chain_id,
            vault: ctx.vault,
            attestation: AccountId::new([4; 32]),
            instance_id: [5; 32],
            entry: bw::TokenEntry {
                token: [0; 20],
                lez_definition: [6; 32],
                decimals: 18,
                lez_unit: 1,
                unit_weight: 1,
                denominations: vec![1_000],
                relay_fees: vec![7],
            },
            schedules: vec![bw::FeeSchedule {
                index: 0,
                from_leaf: 0,
                announced_at: 0,
                effective_at: 0,
                mint_fees: vec![5],
                burn_fees: vec![0],
                checkpoint_fees: vec![0],
            }],
            known_until,
            controls,
            gate: bw::Gate::new(unlimited, 0),
            pending: None,
            delisted: false,
            listing_slot: 0,
        });
        let states = [
            (root_actor(program, &ctx.cid, 1).account_id, borsh::to_vec(&root).unwrap()),
            (token_actor(program, &ctx.cid, &[0; 20]).account_id, borsh::to_vec(&token).unwrap()),
        ]
        .into_iter()
        .collect();
        (Served { states, image }, ctx, owned, vec![leaf])
    }

    /// The claim's layout is the zone's program's: no loader (an in-process zone) and this tree's image give this tree's
    /// message; the test network's B1 gives B1's bytes with the range and mint fee its token state gives; an unknown image
    /// is refused before anything is built.
    #[tokio::test]
    async fn the_claim_takes_the_layout_of_the_program_the_zone_runs() {
        let history = History { roots: vec![1], ..History::default() };
        for image in [None, Some(deployed::F13_IMAGE_ID)] {
            let (zone, ctx, owned, leaves) = served(image, 1);
            let plan = plan_claim(&zone, &ctx, &leaves, &owned, &history, false, None, None).await.unwrap();
            assert_eq!(plan.program, BridgeProgram::F13);
            assert!(plan.b1.is_none() && plan.call.wire.is_none());
            assert_eq!(plan.call.bytes().unwrap(), borsh::to_vec(&plan.call.message).unwrap());
            assert!(reveals(&plan.call).contains("PLAINTEXT CLAIM"));
        }
        let (zone, ctx, owned, leaves) = served(Some(deployed::B1_IMAGE_ID), 1);
        for private in [false, true] {
            let prover = private.then_some(AccountId::new([0x91; 32]));
            let plan = plan_claim(&zone, &ctx, &leaves, &owned, &history, private, None, prover).await.unwrap();
            assert_eq!(plan.program, BridgeProgram::B1);
            let b1 = plan.b1.as_ref().unwrap();
            assert_eq!(b1.range, deployed::ScheduleRange { index: 0, from_leaf: 0, until_leaf: 1 });
            assert_eq!(b1.mint_fee, 5);
            let bytes = plan.call.bytes().unwrap();
            assert_eq!(bytes, deployed::encode_b1(&plan.call.message, &b1.range).unwrap(), "B1's bytes are sent");
            assert!(BridgeMessage::try_from_slice(&bytes).is_err(), "not this tree's layout");
            let back = deployed::decode_claim(&bytes).unwrap();
            assert_eq!((back.private, back.range), (private, Some(b1.range)));
            if private {
                assert!(reveals(&plan.call).contains("fee schedule range"), "{}", reveals(&plan.call));
            }
        }
        // B1 refuses a leaf its imported fee schedules do not cover yet: so does the plan, with B1's code.
        let (zone, ctx, owned, leaves) = served(Some(deployed::B1_IMAGE_ID), 0);
        let e = plan_claim(&zone, &ctx, &leaves, &owned, &history, false, None, None).await.unwrap_err().to_string();
        assert!(e.contains("248") && e.contains("ferrata_bridge_b1"), "{e}");
        // The same leaf is claimable on this tree's program, which reads no schedule.
        let (zone, ctx, owned, leaves) = served(Some(deployed::F13_IMAGE_ID), 0);
        assert!(plan_claim(&zone, &ctx, &leaves, &owned, &history, false, None, None).await.is_ok());
        let (zone, ctx, owned, leaves) = served(Some([0x5a; 32]), 1);
        let e = plan_claim(&zone, &ctx, &leaves, &owned, &history, false, None, None).await.unwrap_err().to_string();
        assert!(e.contains("does not know") && e.contains("refused before anything was signed or sent"), "{e}");
    }

    /// A private call's binary must be the program the zone runs: B1's binary on B1's zone, this tree's on this tree's.
    #[test]
    fn a_binary_of_another_program_is_refused_before_proving() {
        let path = std::path::Path::new("ferrata_bridge.bin");
        assert!(check_program_binary(path, &deployed::B1_IMAGE_ID, &deployed::B1_IMAGE_ID).is_ok());
        let e = check_program_binary(path, &deployed::F13_IMAGE_ID, &deployed::B1_IMAGE_ID).unwrap_err().to_string();
        assert!(e.contains("refused before proving") && e.contains("ferrata_bridge_lezfee") && e.contains("ferrata_bridge_b1"), "{e}");
        assert!(check_program_binary(path, &[1; 32], &deployed::F13_IMAGE_ID).is_err());
        // A zone of a program this tool does not know: refused even with its own binary (review r2 M-B1).
        let e = check_program_binary(path, &[0x5a; 32], &[0x5a; 32]).unwrap_err().to_string();
        assert!(e.contains("does not know"), "{e}");
    }

    /// A burn reads the zone's program too (review r2 M-B1): B1's and this tree's programs read burns alike, so both
    /// plan it; a program this tool does not know is refused before the burn is built, as a claim is. Its keys come from
    /// the seed, which only the `lez-wallet` build has.
    #[cfg(feature = "lez-wallet")]
    #[tokio::test]
    async fn a_burn_is_refused_on_a_zone_whose_program_is_unknown() {
        let keys = crate::seed::Seed::from_phrase(
            "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about",
        )
        .unwrap()
        .bridge_keys();
        let holder = BurnFrom::Private { account: AccountId::new([0x91; 32]), held: 1_000 };
        let history = History::default();
        for image in [None, Some(deployed::F13_IMAGE_ID), Some(deployed::B1_IMAGE_ID)] {
            let (zone, ctx, _, _) = served(image, 1);
            let plan = plan_burn_at(&zone, &ctx, &keys, holder, [0; 20], 1_000, [0x77; 20], &history, None).await;
            assert!(plan.is_ok(), "{image:?}: {:?}", plan.err());
        }
        let (zone, ctx, _, _) = served(Some([0x5a; 32]), 1);
        let e = plan_burn_at(&zone, &ctx, &keys, holder, [0; 20], 1_000, [0x77; 20], &history, None)
            .await
            .unwrap_err()
            .to_string();
        assert!(e.contains("does not know") && e.contains("refused before anything was signed or sent"), "{e}");
    }

    /// `ferrata transfer` builds the harness's B2 (lez/harness/src/bin/prove_bridge.rs, `private_transfer`): from a private
    /// account, proven at its own actor, the token's account and `holder(cid, to)` public; from a public account, signed at
    /// its own actor with its `holder(cid, account)`. It refuses before building what the program would refuse: no
    /// amount, more than the holding, a public holding sending to itself, a program this tool does not know.
    #[tokio::test]
    async fn a_transfer_is_the_harness_b2_and_is_refused_as_the_program_would() {
        let (mut zone, ctx, _, _) = served(Some(deployed::F13_IMAGE_ID), 1);
        let (me, to) = (AccountId::new([0x91; 32]), AccountId::new([0x46; 32]));
        let token_pda = Mention::Pda { actor: token_actor(ctx.program, &ctx.cid, &[0; 20]), seed: token_seed(&ctx.cid, &[0; 20]) };
        let to_pda = Mention::Pda { actor: holder_actor(ctx.program, &ctx.cid, to), seed: holder_seed(&ctx.cid, to.value()) };
        let private = BurnFrom::Private { account: me, held: 1_000 };
        let call = plan_transfer(&zone, &ctx, private, [0; 20], 300, to).await.unwrap();
        assert_eq!(call.message, BridgeMessage::Transfer { config_id: ctx.cid, token: [0; 20], amount: 300, to: *to.value() });
        let shown = |m: &[Mention]| format!("{m:?}");
        assert_eq!(shown(&call.mentions), shown(&[Mention::PrivateSelf(own_actor(ctx.program, me)), token_pda.clone(), to_pda.clone()]));
        assert_eq!(call.bytes().unwrap(), borsh::to_vec(&call.message).unwrap());
        assert!(reveals(&call).starts_with("private transfer") && reveals(&call).contains("alias"), "{}", reveals(&call));
        for (amount, code) in [(0, "240"), (1_001, "254")] {
            let e = plan_transfer(&zone, &ctx, private, [0; 20], amount, to).await.unwrap_err().to_string();
            assert!(e.contains(code), "{amount}: {e}");
        }
        // A public holder: its holding read from holder(cid, account), the holder signs at its own actor.
        let e = plan_transfer(&zone, &ctx, BurnFrom::Public(me), [0; 20], 300, to).await.unwrap_err().to_string();
        assert!(e.contains("254"), "no holding yet: {e}");
        let holding = BridgeState::Holder(HolderState {
            holdings: vec![bw::Holding { config_id: ctx.cid, token: [0; 20], amount: 1_000 }],
            pending: None,
        });
        zone.states.insert(holder_actor(ctx.program, &ctx.cid, me).account_id, borsh::to_vec(&holding).unwrap());
        let call = plan_transfer(&zone, &ctx, BurnFrom::Public(me), [0; 20], 1_000, to).await.unwrap();
        let from_pda = Mention::Pda { actor: holder_actor(ctx.program, &ctx.cid, me), seed: holder_seed(&ctx.cid, me.value()) };
        assert_eq!(shown(&call.mentions), shown(&[Mention::Signer(own_actor(ctx.program, me)), from_pda, token_pda, to_pda]));
        assert!(reveals(&call).starts_with("transfer: the sender's account"), "{}", reveals(&call));
        assert!(plan_transfer(&zone, &ctx, BurnFrom::Public(me), [0; 20], 1_000, me).await.is_err(), "to itself");
        let (zone, ctx, _, _) = served(Some([0x5a; 32]), 1);
        let e = plan_transfer(&zone, &ctx, private, [0; 20], 300, to).await.unwrap_err().to_string();
        assert!(e.contains("does not know"), "{e}");
    }

    /// The history reads the plaintext claims of either layout (the test network's B1 names a range): each publishes its
    /// leaf, and this configuration's spend their nullifiers, applied or refused alike.
    #[test]
    fn the_history_reads_plaintext_claims_of_both_layouts() {
        use ferrata_bridge_core::chain_id_u256;
        let program = AccountId::new([7; 32]);
        let ctx = Context { program, cid: [1; 32], chain_id: 11_155_111, vault: [0xaa; 20] };
        let witness = |i: u64| ClaimWitness {
            depositor: [0xd1; 20],
            token: [0; 20],
            amount: [2; 32],
            leaf_index: i,
            path: vec![[0; 32]; 32],
            s: [i as u8 + 1; 32],
            kind: DestKind::Public as u8,
            dest: [9; 32],
        };
        let f13 = |i: u64| BridgeMessage::Claim { config_id: ctx.cid, leaf_count: 4, witness: witness(i), relayer: None };
        let range = deployed::ScheduleRange { index: 0, from_leaf: 0, until_leaf: 4 };
        let to = config_actor(program, &ctx.cid);
        let applied = vec![
            Applied { to, message: borsh::to_vec(&f13(0)).unwrap() },
            Applied { to, message: deployed::encode_b1(&f13(1), &range).unwrap() },
        ];
        let mut h = history(&ctx, &applied);
        h.note_refused(&ctx, &[Applied { to, message: deployed::encode_b1(&f13(2), &range).unwrap() }]);
        let leaf = |i: u64| {
            let w = witness(i);
            inbound::deposit_leaf(i, &w.depositor, &w.token, &w.amount, &inbound::commitment(&w.s, DestKind::Public, &w.dest))
        };
        for i in 0..3 {
            assert!(h.opened.contains(&leaf(i)), "leaf {i} published");
        }
        assert!(!h.opened.contains(&leaf(3)));
        let spent = |i: u64| {
            inbound::nullifier(&witness(i).s, &inbound::deposit_id(&chain_id_u256(ctx.chain_id), &ctx.vault, i, &leaf(i)))
        };
        assert!(h.claimed.contains(&spent(0)) && h.claimed.contains(&spent(1)), "both applied layouts spend");
        assert!(!h.claimed.contains(&spent(2)), "a refused claim spends nothing");
    }

    #[tokio::test]
    async fn history_of_counts_refused_plaintext_claims() {
        struct Blocks(Included);
        impl Ledger for Blocks {
            async fn applied(&self, _: AccountId) -> Result<Vec<Applied>> {
                Ok(self.0.applied.clone())
            }
            async fn included(&self, _: AccountId) -> Result<Included> {
                Ok(self.0.clone())
            }
            async fn actor_state(&self, _: Actor) -> Result<Vec<u8>> {
                Ok(Vec::new())
            }
            async fn submit(&mut self, _: &LezCall) -> Result<String> {
                unreachable!()
            }
        }
        let program = AccountId::new([7; 32]);
        let ctx = Context { program, cid: [1; 32], chain_id: 11_155_111, vault: [0xaa; 20] };
        let deposits: Vec<ferrata_bridge_core::inbound::VaultDeposit> = (0..4)
            .map(|i| {
                let s = [i as u8 + 1; 32];
                ferrata_bridge_core::inbound::VaultDeposit {
                    depositor: [0xd1; 20],
                    j: i,
                    leaf_index: i,
                    token: [0; 20],
                    amount: [2; 32],
                    commitment: inbound::commitment(&s, DestKind::Public, &[9; 32]),
                }
            })
            .collect();
        let witness = |i: u64| ClaimWitness {
            depositor: [0xd1; 20],
            token: [0; 20],
            amount: [2; 32],
            leaf_index: i,
            path: vec![[0; 32]; 32],
            s: [i as u8 + 1; 32],
            kind: DestKind::Public as u8,
            dest: [9; 32],
        };
        let refused_claim =
            BridgeMessage::Claim { config_id: [1; 32], leaf_count: 4, witness: witness(2), relayer: None };
        let ledger = Blocks(Included {
            refused: vec![Applied {
                to: config_actor(program, &[1; 32]),
                message: borsh::to_vec(&refused_claim).unwrap(),
            }],
            ..Included::default()
        });
        let h = history_of(&ledger, &ctx).await.unwrap();
        let set = |h: &History| ferrata_wallet::claim::anonymity_set(&deposits, &h.opened, &[0; 20], &[2; 32], 4);
        assert_eq!(set(&history(&ctx, &[])), 4, "nothing published: every deposit of the amount");
        assert_eq!(set(&h), 3, "the refused claim published leaf 2: it leaves the set");
        let d = &deposits[2];
        assert!(h.opened.contains(&inbound::deposit_leaf(2, &d.depositor, &d.token, &d.amount, &d.commitment)));
        assert!(h.claimed.is_empty(), "and leaf 2 is still claimable");
    }
}

/// The relayer's `--lez-core` zone against a stand-in for Logos Core's `lez_core` (a module call answering as lez_core
/// 0.8.1 does): the history read from the node's blocks once each, a root import sent by lez_core's wallet with the
/// payer named and waited for, actor states from `get_account_public` (RFP-022 U.3).
#[cfg(test)]
mod lez_core_zone {
    use super::*;
    use serde_json::{json, Value};
    use std::sync::Mutex;
    use std::time::Duration;

    const PROGRAM: [u8; 32] = [0x70; 32];
    const PAYER: [u8; 32] = [0x50; 32];
    const CID: [u8; 32] = [0x11; 32];
    static CALLS: Mutex<Vec<(String, String, Value)>> = Mutex::new(Vec::new());
    static BLOCKS: Mutex<Vec<Value>> = Mutex::new(Vec::new());
    static ROOT_STATE: Mutex<Option<Vec<u8>>> = Mutex::new(None);

    fn import(leaf_count: u64) -> Vec<u8> {
        borsh::to_vec(&BridgeMessage::ImportRoot {
            config_id: CID,
            record_slot: 4,
            root: [3; 32],
            leaf_count,
            proof: Default::default(),
        })
        .unwrap()
    }

    fn push_block(txs: Vec<Value>) {
        let mut b = BLOCKS.lock().unwrap();
        let id = b.len() as u64 + 1;
        let prev = b.last().map_or(hx(&[0; 32]), |p| p["hash"].as_str().unwrap().to_string());
        b.push(json!({"block_id": id.to_string(), "hash": hx(&[id as u8; 32]), "prev_block_hash": prev,
                      "timestamp": "0", "bedrock_status": "Pending", "transactions": txs}));
    }

    fn public_call(message: &[u8]) -> Value {
        json!({"type": "Public", "hash": hx(&[0xee; 32]), "program_account_id": hx(&PROGRAM),
               "accounts": [{"account_id": hx(&[0x33; 32]), "program_account_id": hx(&PROGRAM), "signer": false, "nonce": null}],
               "message": hx(message), "signature_count": 0, "fee": null, "receipt": {"success": true}})
    }

    fn stand_in(module: &str, method: &str, args: &Value, _: Duration) -> Result<String, String> {
        CALLS.lock().unwrap().push((module.to_string(), method.to_string(), args.clone()));
        assert_eq!(module, LEZ_CORE);
        let blocks = BLOCKS.lock().unwrap().clone();
        match method {
            "getStatus" => Ok(r#"{"state":"Online","height":2,"is_our_turn":false}"#.into()),
            "get_sequencer_addr" => Ok("http://127.0.0.1:19641".into()),
            "getLastFinalizedBlockId" => Ok(blocks.len().to_string()),
            "getBlocks" => {
                let before: usize = args[0].as_str().ok_or("expected string at arg0, got number")?.parse().unwrap();
                let limit: usize = args[1].as_str().ok_or("expected string at arg1, got number")?.parse().unwrap();
                let lo = (before - 1).saturating_sub(limit - 1).max(1);
                Ok(Value::Array((lo..before).rev().map(|i| blocks[i - 1].clone()).collect()).to_string())
            }
            "get_account_public" => {
                let id = args[0].as_str().unwrap();
                if id == hx(&PAYER) {
                    return Ok(r#"{"nonce":"3","actor_states":[]}"#.into());
                }
                let root = hx(root_actor(AccountId::new(PROGRAM), &CID, 12).account_id.value());
                match (&*ROOT_STATE.lock().unwrap(), id == root) {
                    (Some(state), true) => {
                        Ok(json!({"nonce": "0", "actor_states": [{"program": hx(&PROGRAM), "data": hx(state)}]})
                            .to_string())
                    }
                    _ => Ok(String::new()),
                }
            }
            "send_generic_public_transaction" => {
                // [account ids], root mention, [signing], {"_bytes": message}, payer, [actor-state programs], fee params, dry run
                let ids = args[0].as_array().unwrap();
                assert_eq!(args[1], json!(0));
                assert_eq!(args[2].as_array().unwrap().len(), ids.len());
                assert!(args[3]["_bytes"].is_string());
                assert_eq!(args[4], json!(hx(&PAYER)));
                assert_eq!(args[5].as_array().unwrap().len(), ids.len());
                assert_eq!((args[6].clone(), args[7].clone()), (json!(""), json!(false)));
                *ROOT_STATE.lock().unwrap() = Some(vec![1, 2, 3]);
                push_block(vec![public_call(&import(12))]);
                Ok(json!({"success": true, "tx_hash": "ab".repeat(32), "secrets": [], "error": ""}).to_string())
            }
            "poll_transaction_status" => Ok("true".into()),
            m => Err(format!("the stand-in does not answer {m}")),
        }
    }

    fn methods() -> Vec<String> {
        CALLS.lock().unwrap().drain(..).map(|(_, m, _)| m).collect()
    }

    #[tokio::test(flavor = "multi_thread")]
    async fn the_relayers_zone_reads_and_sends_through_lez_core_only() {
        push_block(vec![public_call(&import(10))]);
        push_block(vec![]);
        let program = AccountId::new(PROGRAM);
        let ctx = Context { program, cid: CID, chain_id: 31337, vault: [9; 20] };
        let mut zone = LezCoreZone::new(
            stand_in,
            AccountId::new(PAYER),
            ferrata_wallet::lezcore::Tier::Pending,
            None,
            Duration::from_secs(5),
            Duration::from_secs(5),
        );
        zone.preflight().unwrap();
        assert_eq!(methods(), ["getStatus", "get_sequencer_addr", "get_account_public"]);

        let h = history_of(&zone, &ctx).await.unwrap();
        assert_eq!(h.roots, vec![10]);
        assert_eq!(methods(), ["getLastFinalizedBlockId", "getBlocks"]);
        // Nothing new: the last block read is read again (its hash checked), nothing else.
        let h = history_of(&zone, &ctx).await.unwrap();
        assert_eq!(h.roots, vec![10]);
        let calls = CALLS.lock().unwrap().clone();
        assert_eq!(
            calls.iter().map(|(_, m, _)| m.as_str()).collect::<Vec<_>>(),
            ["getLastFinalizedBlockId", "getBlocks"]
        );
        assert_eq!(calls[1].2, json!(["3", "1"]));
        methods();

        // A root import: sent by lez_core's wallet, paid by the relayer's account, waited for; then read back.
        let call = LezCall {
            what: "import".into(),
            mentions: vec![
                Mention::Pda { actor: config_actor(program, &CID), seed: config_seed(&CID) },
                Mention::Other(Actor::new(AccountId::new([0x44; 32]), AccountId::new([0x45; 32])), None),
                Mention::Pda { actor: root_actor(program, &CID, 12), seed: bw::root_seed(&CID, 12) },
            ],
            root_index: 0,
            message: BridgeMessage::Echo { nonce: [0; 32] },
            wire: Some(import(12)),
        };
        let tx = zone.submit(&call).await.unwrap();
        assert_eq!(tx, "ab".repeat(32));
        assert_eq!(methods(), ["send_generic_public_transaction", "poll_transaction_status"]);
        let state = zone.actor_state(root_actor(program, &CID, 12)).await.unwrap();
        assert_eq!(state, vec![1, 2, 3]);
        let h = history_of(&zone, &ctx).await.unwrap();
        assert_eq!(h.roots, vec![10, 12]);
        // A private call is not the relayer's to send here.
        let private =
            LezCall { mentions: vec![Mention::PrivateSelf(own_actor(program, AccountId::new([1; 32])))], ..call };
        assert!(zone.submit(&private).await.unwrap_err().to_string().contains("private"));
        let d = zone.describe();
        assert_eq!(d["module"], json!("lez_core"));
        assert_eq!(d["lastRound"]["blocksRead"], json!(2));
    }
}
