//! `seqnet-chain`: the two chains for `ferrata_bridge_module` inside Logos Core, on a running LEZ sequencer and
//! a local anvil (`e2e/seqnet/`, the mini-app's run). The module decides everything that is the bridge's:
//! the commitment and the vault call of a deposit, which imported root a claim goes under and the claim's
//! message and accounts, the burn note and its message, the release rule and journal, the wallet's recovery
//! and every position's state, with its own code (`ferrata-wallet`, the bridge core). This service only reads
//! the chains' state and signs and sends, as Logos Core's own modules would (`eth_rpc_module` and
//! `keystore_module`/`tx_sender_module` on Ethereum, `lez_core` on LEZ), which are not available here:
//!
//! - Ethereum: the vault's public reads (the `ferrata` tool's `eth.rs`), the user's deposit signed with its
//!   keystore (only when started with `--keystore`; with `--user ADDR` it holds no Ethereum key and refuses to
//!   sign, as on the `logoseth` path, where the module sends through Logos Core's own send stack), and a release
//!   handed to the relayer (`ferrata-relayer`, one round) after the stand-in prover
//!   (the vault tests' mock verifier accepts the exact journal: the Groth16 wrap is not run here);
//! - LEZ: LEZ's wallet library through the tool's own ledger (`ferrata_cli::lez::Sequencer`): actor states,
//!   the zone's applied bridge calls and the calls private transactions make in the clear (`lez::history_of`,
//!   `lez::visible_calls`), the wallet's own private accounts after a sync, and the module's messages sent
//!   as public transactions or as private ones executed and proven by the wallet.
//!
//! The gas drop (RFP-022 U.5, Priv.7): `module.gas_drop` reads the network's gas-drop relayer from the origin of the
//! sequencer in use, as `ferrata claim` does by default (`ferrata_cli::gasdrop_net`), and answers the claim's `fee payer:`
//! line in the tool's words (`flow::claim_fee_payer_line`). `module.submit` with `gas_drop` (`{"for": "claim"}` or
//! `{"for": "burn"}`) pays a private claim's LEZ fee from that relayer's sealed credit to a
//! one-time account (`Ledger::gas_drop_fee_payer`: the receipt proven, the job posted to the published inbox, the credit
//! awaited), and a private burn's from what a drop left (`flow::drop_remainder`), as the tool's claim and burn do; with no
//! `gas_drop` the private account that proves pays, and the reply's `fee_payer` says so.
//!
//! The endpoints are this service's (RFP-022 U.9): `module.set_endpoints {eth_rpc?, sequencer?, dry_run?}` switches the
//! Ethereum RPC and the LEZ sequencer it reads and sends through, each only after the new one answered for this
//! deployment (the chain, the vault and its `lezConfigId`; the configuration on the zone), both or neither; a refused
//! switch keeps the endpoints in use. `module.endpoints` names them.
//!
//! The method names and shapes are those of the mini-app devnet's `module.*` methods
//! (`cli/examples/miniapp_devnet.rs`), so the module's code runs over either. HTTP on 127.0.0.1:
//! `POST {"method", "params"}` -> `{"ok": true, "result"}` or `{"ok": false, "error"}`; every call is
//! appended to `--log` (one JSON line: method, params, reply, milliseconds).
//!
//!   seqnet-chain --listen 127.0.0.1:18700 --eth-rpc URL --chain-id N --vault ADDR --from-block N
//!     (--keystore FILE --password-file FILE | --user ADDR) --sequencer URL --seed FILE --lez-wallet DIR --lez-password-file FILE
//!     --bridge-account HEX --bridge-program FILE --relayer-bin FILE --relayer ADDR --relayer-state DIR
//!     --relayer-inbox DIR --mock ADDR --prover ADDR --release-image-id HEX --log FILE [--proofs dev|real]

use std::{
    io::{BufRead as _, BufReader, Read as _, Write as _},
    net::{TcpListener, TcpStream},
    path::PathBuf,
    process::Command,
    time::{Duration, Instant},
};

use alloy::{
    primitives::{Address, Bytes, B256, U256},
    providers::{DynProvider, Provider as _},
};
use anyhow::{anyhow, bail, ensure, Context as _, Result};
use borsh::BorshDeserialize as _;
use clap::Parser;
use common::transaction::LeeTransaction;
use ferrata_bridge_core::{inbound, outbound::BurnNote, sha256};
use ferrata_cli::{
    eth::{self, IVault},
    flow, h32, hx,
    lez::{self, Context, Ledger, LezCall, Mention, Sequencer},
    seed::{Seed, DEFAULT_GAP},
};
use ferrata_lez_bridge_wire::{self as bw, config_actor, token_actor, BridgeMessage};
use ferrata_wallet::deployed::{self, BridgeProgram};
use lee::AccountId;
use lee_core::{account::Actor, program::PdaSeed};
use sequencer_service_rpc::{SequencerClient, SequencerClientBuilder};
use serde_json::{json, Value};
use wallet::{WalletCore, WalletSequencerClient as _};

alloy::sol! {
    #[allow(missing_docs)]
    interface IMock {
        function accept(bytes32 imageId, bytes32 journalDigest) external;
    }
}

#[derive(Parser)]
struct Args {
    #[arg(long, default_value = "127.0.0.1:18700")]
    listen: String,
    #[arg(long)]
    eth_rpc: String,
    #[arg(long)]
    chain_id: u64,
    #[arg(long)]
    vault: Address,
    #[arg(long, default_value_t = 0)]
    from_block: u64,
    /// The user's Ethereum keystore, for the deposit this service signs on the plain path (`module.send_deposit`).
    /// Leave it out (give `--user`) where the module sends through Logos Core's send stack: then no Ethereum key is
    /// held here.
    #[arg(long, requires = "password_file", conflicts_with = "user")]
    keystore: Option<PathBuf>,
    #[arg(long, requires = "keystore")]
    password_file: Option<PathBuf>,
    /// The user's Ethereum address (the depositor) when no keystore is given.
    #[arg(long, required_unless_present = "keystore")]
    user: Option<Address>,
    #[arg(long)]
    sequencer: String,
    #[arg(long)]
    seed: PathBuf,
    #[arg(long)]
    lez_wallet: PathBuf,
    #[arg(long)]
    lez_password_file: PathBuf,
    #[arg(long)]
    bridge_account: String,
    #[arg(long)]
    bridge_program: PathBuf,
    #[arg(long)]
    relayer_bin: PathBuf,
    #[arg(long)]
    relayer: Address,
    #[arg(long)]
    relayer_state: PathBuf,
    #[arg(long)]
    relayer_inbox: PathBuf,
    #[arg(long)]
    mock: Address,
    #[arg(long)]
    prover: Address,
    #[arg(long)]
    release_image_id: String,
    #[arg(long)]
    log: PathBuf,
    #[arg(long, default_value = "dev")]
    proofs: String,
    /// The gas-drop guest (ELF) to prove a claim's receipt with, instead of the one the network serves
    /// (`/relayer/gas-drop/guest`); its image id must be the published one.
    #[arg(long)]
    gas_drop_elf: Option<PathBuf>,
    /// Seconds a claim waits for the relayer's credit (the tool's `--gas-drop-wait`).
    #[arg(long, default_value_t = 600)]
    gas_drop_wait: u64,
    /// A LEZ role's key, by its label in the run's key derivation (`lez/live/driver/src/keys.rs`, the crown's
    /// `crown/admin` and `crown/freeze-authority`), imported into the LEZ wallet so that the module's LEZ admin messages
    /// can be signed and sent in the run. Repeatable. A stand-in for the role's own wallet: a message one of these keys
    /// must sign is held until a person approves it (`module.approve_role` with the password of
    /// `--lez-role-password-file`), never signed on the request alone.
    #[arg(long = "lez-role-key")]
    lez_role_keys: Vec<String>,
    /// The password a person gives to approve a held role message (required with `--lez-role-key`).
    #[arg(long = "lez-role-password-file")]
    lez_role_password_file: Option<PathBuf>,
}

/// How long a held role message waits for the person before it expires (nothing signed).
const HOLD_FOR: Duration = Duration::from_secs(900);

/// The approval step in front of the role keys this wallet holds (the stand-in for each role's own LEZ wallet): a
/// message one of them must sign (`module.submit` whose `signer` account is a role key's) is HELD, not signed, until a
/// person approves exactly that message with the role password (`module.approve_role {approval_id, message_sha256,
/// password}`), as Logos's signer asks a person before `keystore_module` signs on Ethereum. A request may be rejected
/// (`module.reject_role`) or withdrawn by its requester (`module.cancel_role`); one left unanswered expires. Nothing
/// else signs with a role key: a request that names a role account as its fee `payer` (LEZ's wallet would make that
/// key co-sign, outside the message's accounts) is refused, never held or signed. Messages signed by the user's own
/// accounts (claims, burns) are not held.
struct RoleGate {
    accounts: Vec<[u8; 32]>,
    password_sha256: Option<[u8; 32]>,
    held: Vec<Held>,
    next: u64,
    hold_for: Duration,
}

struct Held {
    id: String,
    params: Value,
    what: String,
    message: String,
    /// The message as the program will read it (decoded from the bytes the person approves, not the requester's
    /// words).
    decoded: String,
    signer: String,
    message_sha256: String,
    at: Instant,
    state: &'static str,
    result: Option<Value>,
    error: Option<String>,
}

/// A password as typed into a file: without one trailing newline.
fn password_line(text: &str) -> &str {
    text.strip_suffix("\r\n").or_else(|| text.strip_suffix('\n')).unwrap_or(text)
}

impl RoleGate {
    fn new(accounts: Vec<[u8; 32]>, password: Option<&str>) -> Self {
        RoleGate { accounts, password_sha256: password.map(|p| sha256(password_line(p).as_bytes())), held: Vec::new(), next: 0, hold_for: HOLD_FOR }
    }

    /// What to do with a `module.submit` request: refuse it when its fee `payer` is a role account (LEZ's wallet would
    /// have that key co-sign without the person's approval); hold it when a role key must sign it; otherwise send it.
    fn screen(&self, params: &Value) -> Result<Screen> {
        if let Some(p) = params["payer"].as_str() {
            let id = h32(p).context("payer")?;
            ensure!(!self.accounts.contains(&id),
                    "refused: the fee payer {} is a role account: its key would co-sign without a person's approval (a role key signs only a held message, as its signer, after approve_role); nothing was signed", hx(&id));
        }
        Ok(match self.role_signer(params) {
            Some(signer) => Screen::Hold(signer),
            None => Screen::Now,
        })
    }

    /// The `signer` account of a `module.submit` request that is one of the role keys', if any.
    fn role_signer(&self, params: &Value) -> Option<String> {
        params["accounts"].as_array()?.iter().filter(|a| a["kind"] == "signer").find_map(|a| {
            let id = h32(a["account"].as_str()?).ok()?;
            self.accounts.contains(&id).then(|| hx(&id))
        })
    }

    fn expire(&mut self) {
        let hold_for = self.hold_for;
        for h in &mut self.held {
            if h.state == "awaiting_approval" && h.at.elapsed() >= hold_for {
                h.state = "expired";
            }
        }
        // Keep the last 64 answered requests for `module.role_status`.
        while self.held.len() > 64 {
            match self.held.iter().position(|h| h.state != "awaiting_approval") {
                Some(i) => {
                    self.held.remove(i);
                }
                None => break,
            }
        }
    }

    /// Holds `params` (signed by `signer`, a role key) for the person: nothing is signed.
    fn hold(&mut self, params: &Value, signer: String, message: &BridgeMessage, bytes: &[u8]) -> Value {
        self.expire();
        self.next += 1;
        let id = format!("lra_{}", self.next);
        let decoded = format!("{message:?}");
        let name = decoded.split(['(', ' ', '{']).next().unwrap_or("?").to_string();
        let what = params["what"].as_str().unwrap_or("a LEZ role message").to_string();
        let message_sha256 = hx(&sha256(bytes));
        self.held.push(Held { id: id.clone(), params: params.clone(), what: what.clone(), message: name.clone(), decoded: decoded.clone(),
                              signer: signer.clone(), message_sha256: message_sha256.clone(), at: Instant::now(), state: "awaiting_approval",
                              result: None, error: None });
        json!({
            "pending_approval": true, "approval_id": id, "what": what, "message": name, "decoded": decoded, "signer": signer,
            "message_sha256": message_sha256, "expires_in_s": self.hold_for.as_secs(),
            "approve_with": "module.approve_role {approval_id, message_sha256, password}: the person, with the role password (e2e/seqnet/ops.sh approve-lez)",
        })
    }

    fn find(&mut self, id: &str) -> Result<&mut Held> {
        self.expire();
        self.held.iter_mut().find(|h| h.id == id).ok_or_else(|| anyhow!("no held role message {id}"))
    }

    fn summary(h: &Held) -> Value {
        json!({ "approval_id": h.id, "state": h.state, "what": h.what, "message": h.message, "decoded": h.decoded, "signer": h.signer,
                "message_sha256": h.message_sha256, "age_s": h.at.elapsed().as_secs(), "result": h.result, "error": h.error })
    }

    fn pending(&mut self) -> Value {
        self.expire();
        json!({ "pending": self.held.iter().filter(|h| h.state == "awaiting_approval").map(Self::summary).collect::<Vec<_>>() })
    }

    fn status(&mut self, params: &Value) -> Result<Value> {
        let id = params["approval_id"].as_str().context("approval_id")?;
        Ok(Self::summary(self.find(id)?))
    }

    /// The person approves exactly the held message (its SHA-256) with the role password: the request to send.
    fn approve(&mut self, params: &Value) -> Result<(String, Value)> {
        let id = params["approval_id"].as_str().context("approval_id")?.to_string();
        let want = self.password_sha256.context("no role password configured: nothing can be approved")?;
        let given = sha256(password_line(params["password"].as_str().unwrap_or("")).as_bytes());
        let h = self.find(&id)?;
        ensure!(h.state == "awaiting_approval", "{id} is {}, not awaiting approval", h.state);
        ensure!(params["message_sha256"].as_str().map(str::to_lowercase) == Some(h.message_sha256.clone()),
                "message_sha256 is not the held message's ({}): approve exactly what was shown", h.message_sha256);
        ensure!(given == want, "wrong password for the role key: not approved");
        h.state = "approved";
        Ok((id, h.params.clone()))
    }

    fn finish(&mut self, id: &str, outcome: &Result<Value>) {
        if let Ok(h) = self.find(id) {
            match outcome {
                Ok(v) => {
                    h.state = "sent";
                    h.result = Some(v.clone());
                }
                Err(e) => {
                    h.state = "failed";
                    h.error = Some(format!("{e:#}"));
                }
            }
        }
    }

    /// `reject` (the person) or `cancel` (the requester withdraws): nothing is signed.
    fn decline(&mut self, params: &Value, state: &'static str) -> Result<Value> {
        let id = params["approval_id"].as_str().context("approval_id")?;
        let h = self.find(id)?;
        ensure!(h.state == "awaiting_approval", "{id} is {}, not awaiting approval", h.state);
        h.state = state;
        Ok(Self::summary(h))
    }

    fn describe(&self) -> Value {
        json!({ "approval": if self.password_sha256.is_some() { "password" } else { "none" },
                "role_accounts": self.accounts.iter().map(|a| hx(a)).collect::<Vec<_>>(), "hold_for_s": self.hold_for.as_secs(),
                "rule": "a message a role key must sign is held until a person approves it with the role password; nothing else signs with a role key (a role account named as the fee payer is refused)" })
    }
}

/// [`RoleGate::screen`]'s answer for a `module.submit` request.
#[derive(Debug, PartialEq)]
enum Screen {
    /// A role key must sign it: held for the person (the role account).
    Hold(String),
    /// Signed and sent now (no role key signs it).
    Now,
}

/// The run's throwaway key of `label`: SHA-256 of `ferrata-live/v1/key/`, the label and a counter (the first that is
/// a valid scalar), as `lez/live/driver/src/keys.rs` derives the crown's role keys (a copy: that crate is not a
/// dependency of this tool).
fn derived_key(label: &str) -> lee::PrivateKey {
    use sha2::{Digest, Sha256};
    let mut counter = 0u32;
    loop {
        let mut h = Sha256::new();
        h.update(b"ferrata-live/v1/key/");
        h.update(label.as_bytes());
        h.update(counter.to_le_bytes());
        let bytes: [u8; 32] = h.finalize().into();
        if let Ok(key) = lee::PrivateKey::try_new(bytes) {
            return key;
        }
        counter += 1;
    }
}

/// The role keys of `--lez-role-key`, imported into the LEZ wallet (at the start, and again when the wallet is opened on
/// another sequencer); their accounts.
fn import_role_keys(wallet: &mut WalletCore<SequencerClient>, labels: &[String], say: bool) -> Vec<[u8; 32]> {
    let mut accounts = Vec::new();
    for label in labels {
        let key = derived_key(label);
        #[cfg(not(feature = "lez-040"))]
        let (account, imported) = (AccountId::from(&lee::PublicKey::new_from_private_key(&key)), key);
        // LEZ v0.4.0: the key's 32 bytes are the account's secret, its id the hash of its nonce-0 key (LEZ #1135), as
        // lez/live/driver/src/keys.rs's `account_of`.
        #[cfg(feature = "lez-040")]
        let (account, imported) = {
            let secret = lee::signature::PublicAccountSecret::new(*key.value());
            (lee::signature::public_account_id(&secret), secret)
        };
        accounts.push(*account.value());
        wallet.storage_mut().key_chain_mut().add_imported_public_account(imported);
        if say {
            eprintln!("seqnet-chain: the LEZ wallet holds the role key {label} (account {account}); its messages wait for approval");
        }
    }
    accounts
}

/// How long one reading of a candidate endpoint may take: a closed port answers at once, a silent host does not, and a
/// view's call to a core module is cut at 20 s in Basecamp.
const PROBE: Duration = Duration::from_secs(6);

/// `f`, or an error once [`PROBE`] has passed.
async fn probe<T>(what: &str, f: impl std::future::Future<Output = Result<T>>) -> Result<T> {
    match tokio::time::timeout(PROBE, f).await {
        Ok(r) => r.with_context(|| what.to_string()),
        Err(_) => bail!("{what}: no answer within {} s", PROBE.as_secs()),
    }
}

/// `config(cid)`'s actor state as a candidate sequencer holds it (`state`), checked against the session's deployment: a
/// bridge configuration whose `BridgeConfig` hashes to `cid` under `program` and names `vault` and `chain_id`. Its
/// phase (`pairing` or `ready`) and the zone's channel the configuration names.
fn check_config_state(state: &[u8], program: AccountId, cid: &[u8; 32], vault: &[u8; 20], chain_id: u64) -> Result<(&'static str, [u8; 32])> {
    ensure!(
        !state.is_empty(),
        "its zone holds no configuration {} of the bridge program {}: another zone, or a sequencer that has not synced it",
        hx(cid),
        hx(program.value())
    );
    let config = match bw::BridgeState::try_from_slice(state) {
        Ok(bw::BridgeState::Config(c)) => c,
        _ => bail!("the account of config({}) there holds no bridge configuration", hx(cid)),
    };
    let phase = match &config {
        bw::ConfigState::Pairing { .. } => "pairing",
        bw::ConfigState::Ready { .. } => "ready",
    };
    let c = config.config();
    ensure!(c.id(program) == *cid, "the configuration there hashes to {}, not {}", hx(&c.id(program)), hx(cid));
    ensure!(
        c.vault == *vault && c.evm_chain_id == chain_id,
        "the configuration there pairs vault {} on chain {}, not the session's",
        hx(&c.vault),
        c.evm_chain_id
    );
    Ok((phase, c.channel_id))
}

/// The block an Ethereum endpoint holds final (`finalized`): its number and hash.
async fn final_block(p: &DynProvider) -> Result<(u64, String)> {
    let b: Value = p.raw_request("eth_getBlockByNumber".into(), ("finalized", false)).await?;
    let n = b["number"].as_str().and_then(|t| u64::from_str_radix(t.trim_start_matches("0x"), 16).ok()).context("the final block's number")?;
    let h = b["hash"].as_str().context("the final block's hash")?.to_lowercase();
    Ok((n, h))
}

/// An endpoint as given: trimmed, `http://` or `https://`.
fn endpoint_of(params: &Value, key: &str) -> Result<Option<String>> {
    let Some(u) = params[key].as_str().map(str::trim).filter(|u| !u.is_empty()) else { return Ok(None) };
    ensure!(u.starts_with("http://") || u.starts_with("https://"), "{key} {u}: an http:// or https:// URL");
    Ok(Some(u.to_string()))
}

struct Chain {
    a: Args,
    eth: flow::Eth,
    seq: Sequencer,
    ctx: Context,
    seed: Seed,
    user: Address,
    gate: RoleGate,
}

/// How LEZ's wallet proves in this process: `dev` (RISC0_DEV_MODE set: a fake receipt) or `real`.
fn proof_mode() -> &'static str {
    match std::env::var("RISC0_DEV_MODE").as_deref() {
        Ok("1") | Ok("true") => "dev",
        _ => "real",
    }
}

/// A module message: this tree's `BridgeMessage`, or a claim in B1's layout (`ferrata_wallet::deployed`), which is sent
/// as its own bytes (`LezCall::wire`) with this tree's message beside it for the descriptions.
fn message_of(bytes: &[u8]) -> Result<(BridgeMessage, Option<Vec<u8>>)> {
    if let Ok(message) = BridgeMessage::try_from_slice(bytes) {
        return Ok((message, None));
    }
    match deployed::decode_claim(bytes).filter(|c| c.range.is_some()) {
        Some(c) => {
            let message = if c.private {
                BridgeMessage::ClaimPrivately {
                    config_id: c.config_id,
                    leaf_count: c.leaf_count,
                    witness: c.witness,
                    relayer: c.relayer,
                }
            } else {
                BridgeMessage::Claim { config_id: c.config_id, leaf_count: c.leaf_count, witness: c.witness, relayer: c.relayer }
            };
            Ok((message, Some(bytes.to_vec())))
        }
        None => bail!("message: not a BridgeMessage (this tree's, or a claim in the layout of ferrata_bridge_b1)"),
    }
}

/// What the zone's program lets the module send, checked before anything is signed or proven (ADR 0048): a claim in
/// that program's layout only (our test network's B1 names a fee-schedule range), and none of the fee collection's
/// messages (`CollectFees`, `AccrueFees`, `MintFees`, variants 31-33) to B1, which has no such instruction. A program
/// this tool does not know was refused already, by `lez::bridge_program`.
fn check_for_program(program: BridgeProgram, bytes: &[u8], message: &BridgeMessage) -> Result<()> {
    if let Some(c) = deployed::decode_claim(bytes) {
        ensure!(
            c.range.is_some() == (program == BridgeProgram::B1),
            "refused before anything was signed: the module's claim is in {}'s layout, but the zone runs {}",
            if c.range.is_some() { BridgeProgram::B1.name() } else { BridgeProgram::F13.name() },
            program.name()
        );
    }
    let fee_message = match message {
        BridgeMessage::CollectFees { .. } => Some("CollectFees"),
        BridgeMessage::AccrueFees { .. } => Some("AccrueFees"),
        BridgeMessage::MintFees { .. } => Some("MintFees"),
        _ => None,
    };
    if let (BridgeProgram::B1, Some(name)) = (program, fee_message) {
        bail!(
            "refused before anything was signed: {name} is ADR 0048's fee collection, which the zone's program {} does \
             not have",
            program.name()
        );
    }
    Ok(())
}

fn hex_bytes(v: &Value, what: &str) -> Result<Vec<u8>> {
    hex::decode(v.as_str().with_context(|| format!("{what}: a hex string"))?.trim_start_matches("0x"))
        .with_context(|| format!("{what}: hex"))
}

fn actor_of(v: &Value) -> Result<Actor> {
    let id = |k: &str| -> Result<AccountId> { Ok(AccountId::new(h32(v[k].as_str().context("an account id")?)?)) };
    Ok(Actor::new(id("account")?, id("program")?))
}

fn note_value(n: &BurnNote) -> Value {
    json!({ "r": hx(&n.r), "memo": hx(&n.memo), "mac": hx(&n.mac), "token": hx(&n.token), "amount": hx(&n.amount), "c_out": hx(&n.c_out) })
}

fn token_of(params: &Value) -> Result<[u8; 20]> {
    Ok(match params["token"].as_str() {
        Some(t) => {
            <[u8; 20]>::try_from(hex::decode(t.trim_start_matches("0x"))?.as_slice()).context("token: 20 bytes")?
        }
        None => [0; 20],
    })
}

impl Chain {
    async fn state_hex(&self, actor: Actor) -> Result<String> {
        Ok(hx(&self.seq.actor_state(actor).await?))
    }

    async fn eth_time(&self) -> Result<u64> {
        eth::now(&self.eth.p).await
    }

    async fn call(&mut self, method: &str, params: &Value) -> Result<Value> {
        match method {
            "module.session" => self.session().await,
            "module.info" => self.info(params).await,
            "module.registry" => self.registry(params).await,
            "module.price" => self.price(params).await,
            "module.deposit_inputs" => self.deposit_inputs().await,
            "module.send_deposit" => self.send_deposit(params).await,
            "module.inputs" => self.inputs(params).await,
            "module.private" => self.private(params).await,
            "module.submit" => self.submit(params).await,
            "module.gas_drop" => self.gas_drop_info(params).await,
            "module.role_gate" => Ok(self.gate.describe()),
            "module.role_pending" => Ok(self.gate.pending()),
            "module.role_status" => self.gate.status(params),
            "module.approve_role" => {
                let (id, held) = self.gate.approve(params)?;
                let outcome = self.submit_now(&held).await;
                self.gate.finish(&id, &outcome);
                outcome
            }
            "module.reject_role" => self.gate.decline(params, "rejected"),
            "module.cancel_role" => self.gate.decline(params, "cancelled"),
            "module.tx" => self.tx(params).await,
            "module.vault_roots" => self.vault_roots(params).await,
            "module.vault_release" => self.vault_release(params).await,
            "module.prove_release" => self.prove_release(params).await,
            "module.endpoints" => Ok(self.endpoints()),
            "module.set_endpoints" => self.set_endpoints(params).await,
            "module.stop" => Ok(json!({ "stopping": true })),
            m => bail!("unknown method {m}"),
        }
    }

    /// What the wallet hands the module: its bridge seed (kAuth and kView are derived from it in the module),
    /// its accounts, and the configuration (the vault's `lezConfigId`, the bridge program's account).
    async fn session(&self) -> Result<Value> {
        // The image id the zone's loader names for the bridge account: the module builds its claims in that program's
        // layout (`ferrata_wallet::deployed`: our test network's B1 names a fee-schedule range).
        let bridge_image = self.seq.bridge_image(self.ctx.program).await?;
        Ok(json!({
            "bridge_image_id": bridge_image.map(|id| hx(&id)),
            "bridge_seed": hx(&self.seed.bridge_seed()),
            "chain_id": self.eth.chain_id,
            "vault": hx(&self.ctx.vault),
            "config_id": hx(&self.ctx.cid),
            "program": hx(self.ctx.program.value()),
            "depositor": hx(self.user.as_slice()),
            "gap": DEFAULT_GAP,
            "public_accounts": self.seed.public_accounts(DEFAULT_GAP)?.iter().map(|a| hx(a.id.value())).collect::<Vec<_>>(),
            "private_accounts": self.seed.private_account_ids(DEFAULT_GAP)?.iter().map(|a| hx(a.value())).collect::<Vec<_>>(),
            "proofs": proof_mode(),
            "eth_rpc": self.a.eth_rpc,
            "sequencer": self.a.sequencer,
            // Whether this service holds the user's Ethereum key (`--keystore`); without it, it signs nothing on
            // Ethereum for the user (the module sends through Logos Core's send stack).
            "holds_eth_key": self.a.keystore.is_some(),
        }))
    }

    /// `lez_only`: the module reads Ethereum itself through Logos Core's `eth_rpc_module` (its `eth` path), so this
    /// service answers for LEZ alone.
    async fn info(&self, params: &Value) -> Result<Value> {
        let head = self.seq.wallet.client().get_last_block_id().await.map_err(|e| anyhow!("get_last_block_id: {e}"))?;
        if params["lez_only"] == true {
            return Ok(json!({ "lez_head": head, "relayer": self.a.relayer.to_string(), "sequencer": self.a.sequencer }));
        }
        Ok(json!({
            "eth_block": self.eth.p.get_block_number().await?,
            "eth_time": self.eth_time().await?,
            "eth_balance_wei": self.eth.p.get_balance(self.user).await?.to_string(),
            "lez_head": head,
            "relayer": self.a.relayer.to_string(),
            "eth_rpc": self.a.eth_rpc,
            "sequencer": self.a.sequencer,
        }))
    }

    /// The endpoints this service reads and sends through, and the deployment they serve.
    fn endpoints(&self) -> Value {
        json!({
            "eth_rpc": self.a.eth_rpc,
            "sequencer": self.a.sequencer,
            "chain_id": self.eth.chain_id,
            "vault": hx(&self.ctx.vault),
            "config_id": hx(&self.ctx.cid),
            "program": hx(self.ctx.program.value()),
        })
    }

    /// A candidate Ethereum RPC, read without switching to it: it answers, serves the session's chain, holds the
    /// session's vault, whose `lezConfigId` is the session's configuration, and, when the endpoint in use answers, has
    /// the block that one holds final (not a fork, not another network with a copy of the vault). A check of the
    /// endpoint's configuration, not of its honesty: an endpoint that answers all of this falsely is not detected.
    async fn check_eth_rpc(&self, url: &str) -> Result<(DynProvider, Value)> {
        let p = eth::provider(url)?;
        let chain = probe("eth_chainId", async { anyhow::Ok(p.get_chain_id().await?) }).await?;
        ensure!(chain == self.eth.chain_id, "it serves chain {chain}, not the session's chain {}", self.eth.chain_id);
        let vault = self.eth.vault;
        let code = probe("eth_getCode", async { anyhow::Ok(p.get_code_at(vault).await?) }).await?;
        ensure!(!code.is_empty(), "chain {chain} there has no contract at the session's vault {vault}: not this deployment's network");
        let cid = probe("lezConfigId()", eth::view(&p, vault, IVault::lezConfigIdCall {}, None)).await?;
        ensure!(cid.0 == self.ctx.cid, "the vault {vault} there names configuration {}, not the session's {}", hx(&cid.0), hx(&self.ctx.cid));
        // The history: the endpoint in use's final block, the same on the candidate. Skipped when the endpoint in use
        // does not answer (a person often switches away from one that does not).
        let anchor = match probe("the final block of the endpoint in use", final_block(&self.eth.p)).await {
            Ok((n, h)) => {
                let b: Value = probe("eth_getBlockByNumber", async {
                    anyhow::Ok(p.raw_request::<_, Value>("eth_getBlockByNumber".into(), (format!("0x{n:x}"), false)).await?)
                })
                .await?;
                ensure!(!b.is_null(), "it has no block {n}, final on the endpoint in use: behind, or another network");
                let got = b["hash"].as_str().unwrap_or("").to_lowercase();
                ensure!(got == h, "its block {n} is {got}, not {h} as on the endpoint in use: another history (a fork, or another network)");
                json!({ "number": n, "hash": h })
            }
            Err(e) => json!({ "compared": false, "error": format!("{e:#}") }),
        };
        let block = probe("eth_blockNumber", async { anyhow::Ok(p.get_block_number().await?) }).await?;
        Ok((p, json!({ "url": url, "chain_id": chain, "vault": vault.to_string(), "vault_code_bytes": code.len(),
                       "config_id": hx(&cid.0), "block": block, "final_block_of_the_endpoint_in_use": anchor })))
    }

    /// A candidate LEZ sequencer, read without switching to it: it answers, its zone holds the session's configuration
    /// (`config(cid)` of the session's bridge program, whose `BridgeConfig` hashes to `cid` under that program and names
    /// the session's vault and chain: [`check_config_state`]), and its channel (`getChannelId`) is the one the
    /// configuration names. Two zones on one channel id (two devnets with upstream's default) are told apart only by the
    /// configuration's presence.
    async fn check_sequencer(&self, url: &str) -> Result<Value> {
        // A candidate runs this build's LEZ, or nothing is switched (LEZ v0.4.0 changed the formats: src/lezver.rs).
        ferrata_cli::lezver::require_within(url, PROBE).await?;
        let client: SequencerClient =
            SequencerClientBuilder::default().request_timeout(PROBE).build(url).map_err(|e| anyhow!("not a sequencer URL: {e}"))?;
        let head = probe("getLastBlockId", async { client.get_last_block_id().await.map_err(|e| anyhow!("{e}")) }).await?;
        let (program, cid) = (self.ctx.program, self.ctx.cid);
        let actor = config_actor(program, &cid);
        let account = probe("getAccount", async { client.get_account(actor.account_id).await.map_err(|e| anyhow!("{e}")) }).await?;
        let state = account.map(|a| a.data.actor_state(actor.program_account_id).to_vec()).unwrap_or_default();
        let (phase, channel) = check_config_state(&state, program, &cid, &self.ctx.vault, self.ctx.chain_id)
            .with_context(|| format!("head {head}"))?;
        // The jsonrpsee client trait by path: in scope it would make the wallet trait's methods above ambiguous.
        let zone = probe("getChannelId", async {
            sequencer_service_rpc::RpcClient::get_channel_id(&client).await.map_err(|e| anyhow!("{e}"))
        })
        .await?;
        ensure!(zone.0 == channel, "its zone's channel is {}, not {}, the one the configuration names", hx(&zone.0), hx(&channel));
        Ok(json!({ "url": url, "head": head, "config_id": hx(&cid), "program": hx(program.value()), "phase": phase,
                   "channel_id": hx(&channel) }))
    }

    /// An endpoint in use, read once (reported, not required: a switch of the other one does not wait for it).
    async fn in_use(&self) -> Value {
        let eth = probe("eth_blockNumber", async { anyhow::Ok(self.eth.p.get_block_number().await?) }).await;
        let lez = probe("getLastBlockId", async {
            self.seq.wallet.client().get_last_block_id().await.map_err(|e| anyhow!("{e}"))
        })
        .await;
        json!({
            "eth_rpc": match eth { Ok(b) => json!({ "url": self.a.eth_rpc, "block": b }),
                                   Err(e) => json!({ "url": self.a.eth_rpc, "error": format!("{e:#}") }) },
            "sequencer": match lez { Ok(h) => json!({ "url": self.a.sequencer, "head": h }),
                                     Err(e) => json!({ "url": self.a.sequencer, "error": format!("{e:#}") }) },
        })
    }

    /// `module.set_endpoints {eth_rpc?, sequencer?, dry_run?}`: each endpoint given that is not the one in use is read
    /// first ([`Self::check_eth_rpc`], [`Self::check_sequencer`]); only when every one of them answers for this deployment
    /// does the service switch (the LEZ wallet opened again on the new sequencer, its role keys imported again; the
    /// Ethereum provider replaced), else it keeps both endpoints in use and says why. `dry_run`: read only, the
    /// refusals listed in the reply (`refused`) rather than returned as the error.
    async fn set_endpoints(&mut self, params: &Value) -> Result<Value> {
        let eth_new = endpoint_of(params, "eth_rpc")?.filter(|u| *u != self.a.eth_rpc);
        let seq_new = endpoint_of(params, "sequencer")?.filter(|u| *u != self.a.sequencer);
        let mut refused = Vec::new();
        let mut checks = json!({});
        let mut provider = None;
        if let Some(u) = &eth_new {
            match self.check_eth_rpc(u).await {
                Ok((p, c)) => {
                    checks["eth_rpc"] = c;
                    provider = Some(p);
                }
                Err(e) => refused.push(format!("the Ethereum RPC {u}: {e:#}")),
            }
        }
        if let Some(u) = &seq_new {
            match self.check_sequencer(u).await {
                Ok(c) => checks["sequencer"] = c,
                Err(e) => refused.push(format!("the LEZ sequencer {u}: {e:#}")),
            }
        }
        if params["dry_run"] == true {
            return Ok(json!({ "dry_run": true, "refused": refused, "would_switch": { "eth_rpc": eth_new, "sequencer": seq_new },
                              "checks": checks, "eth_rpc": self.a.eth_rpc, "sequencer": self.a.sequencer }));
        }
        if !refused.is_empty() {
            bail!(
                "not switched: {}. Kept: Ethereum RPC {}, LEZ sequencer {}",
                refused.join("; "),
                self.a.eth_rpc,
                self.a.sequencer
            );
        }
        let before = json!({ "eth_rpc": self.a.eth_rpc, "sequencer": self.a.sequencer });
        // LEZ first: opening the wallet on the new sequencer is the step that can fail; the provider swap cannot.
        if let Some(u) = &seq_new {
            match lez::open_wallet(&self.a.lez_wallet, u, &self.a.lez_password_file, &self.seed) {
                Ok(mut w) => {
                    import_role_keys(&mut w, &self.a.lez_role_keys, false);
                    self.seq.wallet = w;
                    self.seq.synced = false;
                    self.a.sequencer = u.clone();
                }
                Err(e) => {
                    // open_wallet wrote the new address into the wallet's config: write the one in use back.
                    let back = lez::open_wallet(&self.a.lez_wallet, &self.a.sequencer, &self.a.lez_password_file, &self.seed);
                    bail!("not switched: the LEZ wallet did not open on {u}: {e:#} (its config written back: {}). Kept: Ethereum RPC {}, LEZ sequencer {}",
                          back.is_ok(), self.a.eth_rpc, self.a.sequencer);
                }
            }
        }
        if let (Some(u), Some(p)) = (&eth_new, provider) {
            self.eth.p = p;
            self.a.eth_rpc = u.clone();
        }
        Ok(json!({
            "eth_rpc": self.a.eth_rpc,
            "sequencer": self.a.sequencer,
            "switched": { "eth_rpc": eth_new.is_some(), "sequencer": seq_new.is_some() },
            "before": before,
            "checks": checks,
            "in_use": self.in_use().await,
        }))
    }

    /// The vault's side of the registry (the module adds the bridge program's from `token(cid, token)`).
    async fn registry(&self, params: &Value) -> Result<Value> {
        let token = Address::from(token_of(params)?);
        let (p, v) = (&self.eth.p, self.eth.vault);
        let cfg = eth::view(p, v, IVault::tokenConfigCall { token }, None).await?;
        let fee_state = eth::view(p, v, IVault::feeStateCall { token }, None).await?;
        let mut denominations = Vec::new();
        for (d, amount) in cfg.denominations_.iter().enumerate() {
            let f = eth::view(
                p,
                v,
                IVault::feesCall { token, index: U256::from(fee_state.current), denomIndex: d as u8 },
                None,
            )
            .await?;
            denominations.push(json!({ "index": d, "amount": amount.to_string(), "mint_fee": f.mintFee.to_string(),
                "relay_fee": f.relayFee.to_string(), "burn_fee": f.burnFee.to_string(), "checkpoint_fee": f.checkpointFee.to_string() }));
        }
        let cap = |c: IVault::tokenCapReturn| json!({"capacity": c.capacity.to_string(), "refill_per_second": c.refillPerSecond.to_string(), "available": c.available.to_string()});
        let deposit_cap = eth::view(p, v, IVault::tokenCapCall { token, direction: 0 }, None).await?;
        let release_cap = eth::view(p, v, IVault::tokenCapCall { token, direction: 1 }, None).await?;
        Ok(json!({
            "token": {
                "token": token.to_string(),
                "registered": cfg.registered,
                "deposits_enabled": cfg.depositsEnabled,
                "lez_unit": cfg.lezUnit.to_string(),
                "fee_schedule": fee_state.current,
                "denominations": denominations,
                "escrowed": eth::view(p, v, IVault::escrowedCall { token }, None).await?.to_string(),
                "vault_deposit_cap": cap(deposit_cap),
                "vault_release_cap": cap(release_cap),
            },
            "vault": {
                "deposits_frozen_until": eth::view(p, v, IVault::depositsFrozenUntilCall {}, None).await?.to_string(),
                "releases_frozen_until": eth::view(p, v, IVault::releasesFrozenUntilCall {}, None).await?.to_string(),
                "retired": eth::view(p, v, IVault::retiredCall {}, None).await?,
                "deposits": eth::view(p, v, IVault::nextLeafIndexCall {}, None).await?,
                "checkpoints": eth::view(p, v, IVault::checkpointCountCall {}, None).await?.to_string(),
            },
        }))
    }

    async fn price(&self, params: &Value) -> Result<Value> {
        let d = params["denomination"].as_u64().unwrap_or(0) as u8;
        let price = eth::deposit_price(&self.eth.p, self.eth.vault, Address::from(token_of(params)?), d).await?;
        Ok(json!({ "denomination": price.denomination.to_string(), "mint_fee": price.mint_fee.to_string(),
                   "relay_fee": price.relay_fee.to_string(), "total": price.total.to_string(), "schedule": price.schedule }))
    }

    async fn deposit_inputs(&self) -> Result<Value> {
        let (p, v) = (&self.eth.p, self.eth.vault);
        Ok(json!({
            "j": eth::view(p, v, IVault::depositCountCall { depositor: self.user }, None).await?,
            "next_leaf": eth::view(p, v, IVault::nextLeafIndexCall {}, None).await?,
        }))
    }

    /// Signs the module's vault call with the user's keystore and sends it (an `eth_call` first).
    async fn send_deposit(&self, params: &Value) -> Result<Value> {
        let to: Address = params["to"].as_str().context("to")?.parse().context("to: an address")?;
        ensure!(to == self.eth.vault, "the deposit's call goes to the vault {}, not {to}", self.eth.vault);
        let data = Bytes::from(hex_bytes(&params["data"], "data")?);
        let value: U256 = params["value"].as_str().context("value")?.parse().context("value: a decimal amount")?;
        let (Some(keystore), Some(password_file)) = (&self.a.keystore, &self.a.password_file) else {
            bail!("refused: this chain service holds no Ethereum key (started with --user): the deposit is sent through Logos Core's send stack, not here");
        };
        let signer = eth::keystore_signer(keystore, password_file)?;
        let sp = eth::signing_provider(&self.a.eth_rpc, signer)?;
        let receipt = eth::send(&sp, self.eth.chain_id, self.user, to, data, value, 1).await?;
        let event = eth::deposit_of_receipt(&receipt).context("the receipt has no Deposit event")?;
        Ok(json!({
            "tx_hash": receipt.transaction_hash.to_string(),
            "block": receipt.block_number,
            "status": receipt.status(),
            "gas_used": receipt.gas_used,
            "leaf_index": event.leafIndex,
            "j": event.index,
            "commitment": event.commitment.to_string(),
            "signed_by": "the user's keystore (stand-in for Logos Core's keystore_module and tx_sender_module)",
        }))
    }

    /// The chains' state a module request needs (the devnet's `module.inputs`): the zone's configuration,
    /// token and root states and its history (imports, published burns, private claims' public part), the
    /// vault's deposit list and released nullifiers, Ethereum's time.
    async fn inputs(&self, params: &Value) -> Result<Value> {
        let program = self.ctx.program;
        let token = token_of(params)?;
        let history = lez::history_of(&self.seq, &self.ctx).await?;
        if params["lez_only"] == true {
            // The module's `eth` path: Ethereum's part (the deposit list, released nullifiers, refunds, time) is read
            // by the module through Logos Core's `eth_rpc_module`; this service answers for LEZ alone.
            return self.lez_inputs(params, &history).await;
        }
        let (p, v, from, chunk) = (&self.eth.p, self.eth.vault, self.eth.from_block, self.eth.chunk);
        let list = eth::deposit_list(p, v, from, chunk).await?;
        let leaves: Vec<String> = list
            .deposits
            .iter()
            .map(|d| hx(&inbound::deposit_leaf(d.leaf_index, &d.depositor, &d.token, &d.amount, &d.commitment)))
            .collect();
        let deposits: Vec<Value> = list
            .deposits
            .iter()
            .zip(&list.blocks)
            .map(|(d, b)| {
                json!({ "leaf_index": d.leaf_index, "depositor": hx(&d.depositor), "j": d.j, "token": hx(&d.token),
                                  "amount": hx(&d.amount), "commitment": hx(&d.commitment), "block": b })
            })
            .collect();
        let mut touched: Vec<String> = history.touched_privately.iter().map(|a| hx(a.value())).collect();
        touched.sort();
        let mut out = json!({
            "program": hx(program.value()),
            "config_id": hx(&self.ctx.cid),
            "chain_id": self.ctx.chain_id,
            "vault": hx(&self.ctx.vault),
            "config_state": self.state_hex(config_actor(program, &self.ctx.cid)).await?,
            "token_state": self.state_hex(token_actor(program, &self.ctx.cid, &token)).await?,
            "imported": history.roots,
            "leaves": leaves,
            "deposits": deposits,
            "deposit_root": list.root.to_string(),
            "eth_block": list.block,
            "burns": history.burns.iter().map(|b| json!({ "burn_index": b.burn_index, "note": note_value(&b.note) })).collect::<Vec<_>>(),
            // Burns LEZ refused: nothing was burnt, but each tag is used (the wallet's next burn takes another).
            "refused_burns": history.refused_burns.iter().map(|b| json!({ "note": note_value(&b.note) })).collect::<Vec<_>>(),
            "touched_privately": touched,
            "claimed_plaintext": history.claimed.iter().map(|n| hx(n)).collect::<Vec<_>>(),
            "eth_time": self.eth_time().await?,
            "released_nullifiers": eth::released_nullifiers(p, v, from, chunk).await?.iter().map(|n| hx(n)).collect::<Vec<_>>(),
            "refunded_leaves": eth::refunded_leaves(p, v, from, chunk).await?.into_iter().collect::<Vec<_>>(),
        });
        let n = params["leaf_count"].as_u64().or_else(|| history.roots.last().copied());
        if let Some(n) = n {
            out["leaf_count"] = json!(n);
            out["root_state"] = json!(self.state_hex(bw::root_actor(program, &self.ctx.cid, n)).await?);
        }
        if let Some(nf) = params["nullifier"].as_str() {
            let nf = h32(nf)?;
            out["nullifier_state"] = json!(
                self.state_hex(bw::nullifier_actor(program, &self.ctx.cid, self.ctx.chain_id, &self.ctx.vault, &nf))
                    .await?
            );
        }
        if let Some(holders) = params["public_holders"].as_array() {
            let mut states = Vec::new();
            for h in holders {
                let id = AccountId::new(h32(h.as_str().context("a public holder")?)?);
                states.push(
                    json!({ "account": hx(id.value()), "state": self.state_hex(bw::holder_actor(program, &self.ctx.cid, id)).await? }),
                );
            }
            out["public_holder_states"] = json!(states);
        }
        Ok(out)
    }

    /// `inputs`' LEZ part alone (the module's `eth` path reads the vault itself).
    async fn lez_inputs(&self, params: &Value, history: &lez::History) -> Result<Value> {
        let program = self.ctx.program;
        let token = token_of(params)?;
        let mut touched: Vec<String> = history.touched_privately.iter().map(|a| hx(a.value())).collect();
        touched.sort();
        let mut out = json!({
            "program": hx(program.value()),
            "config_id": hx(&self.ctx.cid),
            "chain_id": self.ctx.chain_id,
            "vault": hx(&self.ctx.vault),
            "config_state": self.state_hex(config_actor(program, &self.ctx.cid)).await?,
            "token_state": self.state_hex(token_actor(program, &self.ctx.cid, &token)).await?,
            "imported": history.roots,
            "burns": history.burns.iter().map(|b| json!({ "burn_index": b.burn_index, "note": note_value(&b.note) })).collect::<Vec<_>>(),
            // Burns LEZ refused: nothing was burnt, but each tag is used (the wallet's next burn takes another).
            "refused_burns": history.refused_burns.iter().map(|b| json!({ "note": note_value(&b.note) })).collect::<Vec<_>>(),
            "touched_privately": touched,
            "claimed_plaintext": history.claimed.iter().map(|n| hx(n)).collect::<Vec<_>>(),
            "lez_only": true,
        });
        let n = params["leaf_count"].as_u64().or_else(|| history.roots.last().copied());
        if let Some(n) = n {
            out["leaf_count"] = json!(n);
            out["root_state"] = json!(self.state_hex(bw::root_actor(program, &self.ctx.cid, n)).await?);
        }
        if let Some(nf) = params["nullifier"].as_str() {
            let nf = h32(nf)?;
            out["nullifier_state"] = json!(
                self.state_hex(bw::nullifier_actor(program, &self.ctx.cid, self.ctx.chain_id, &self.ctx.vault, &nf))
                    .await?
            );
        }
        if let Some(holders) = params["public_holders"].as_array() {
            let mut states = Vec::new();
            for h in holders {
                let id = AccountId::new(h32(h.as_str().context("a public holder")?)?);
                states.push(
                    json!({ "account": hx(id.value()), "state": self.state_hex(bw::holder_actor(program, &self.ctx.cid, id)).await? }),
                );
            }
            out["public_holder_states"] = json!(states);
        }
        Ok(out)
    }

    /// The stand-in prover alone (the module's `eth` path sends the release itself through Logos Core's send stack):
    /// the vault tests' mock verifier is told to accept the exact release journal; the seal the vault passes it.
    async fn prove_release(&self, params: &Value) -> Result<Value> {
        let journal = hex_bytes(&params["release"]["journal"], "release.journal")?;
        let image = B256::from(h32(&self.a.release_image_id)?);
        let data = {
            use alloy::sol_types::SolCall as _;
            IMock::acceptCall { imageId: image, journalDigest: B256::from(sha256(&journal)) }.abi_encode()
        };
        // Through eth::send, as every other Ethereum send: simulated, the session's chain re-read just before it and
        // named in the request (a second reviewer's L-3; the node signs for the unlocked prover account).
        let receipt =
            eth::send(&self.eth.p, self.eth.chain_id, self.a.prover, self.a.mock, Bytes::from(data), U256::ZERO, 1)
                .await
                .context("the stand-in prover's accept")?;
        Ok(json!({
            "seal": "0x5ea15ea1",
            "stand_in_prover": { "tx": receipt.transaction_hash.to_string(), "from": self.a.prover.to_string(),
                                 "what": "the vault tests' mock verifier accepts the release journal (no Groth16 wrap here)" },
        }))
    }

    /// The wallet's own view of one of its private accounts (LEZ's wallet decrypts it after a sync).
    async fn private(&mut self, params: &Value) -> Result<Value> {
        let id = AccountId::new(h32(params["account"].as_str().context("account")?)?);
        // Synced again at every read: another process of the wallet (the gas drop's stand-in) may have sent since.
        self.seq.synced = false;
        let account = self.seq.private_account(id).await?;
        Ok(match account {
            Some(a) => json!({
                "known": true,
                "native_balance": a.data.native_balance().map(|b| b.to_string()).unwrap_or_default(),
                "bridge_state": hx(a.data.actor_state(self.ctx.program)),
            }),
            None => json!({ "known": false }),
        })
    }

    /// The network's gas-drop relayer, read as `ferrata claim` reads it by default (`gasdrop_net::discover` at the
    /// origin of the sequencer in use; `claim_choice`): `published` its terms, or `null` when the network publishes
    /// none (404, 410: the private account that proves pays). Any other answer is an error that names the opt-out.
    /// `fee_payer`: the claim's line in the tool's words for that choice.
    async fn gas_drop_info(&self, params: &Value) -> Result<Value> {
        if params["no_gas_drop"] == true {
            // The opt-out (the tool's `--no-gas-drop`): nothing is read from the network.
            return Ok(json!({ "published": null, "opted_out": true, "fee_payer": flow::claim_fee_payer_line(None),
                              "burn_fee_payer": flow::burn_fee_payer_line(None) }));
        }
        let rpc = self.a.sequencer.clone();
        let info = ferrata_cli::gasdrop_net::info_url(&rpc).unwrap_or_default();
        let p = ferrata_cli::gasdrop_net::claim_choice(ferrata_cli::gasdrop_net::discover(&rpc).await, &info)?;
        Ok(json!({
            "published": p.as_ref().map(|p| json!({
                "relayer": hx(&p.relayer), "source": p.source, "inbox": p.inbox, "image_id": hx(&p.image_id),
                "amount": p.amount.to_string(), "covers": p.covers, "describe": p.describe(),
            })),
            "terms_url": info,
            "fee_payer": flow::claim_fee_payer_line(p.as_ref().map(Some)),
        }))
    }

    /// Before a private claim or burn is sent with `gas_drop`: its fee payer made a gas drop's one-time account, as the
    /// tool's claim and burn do. A claim: the network's relayer read again (it must be the one the claim names), the
    /// guest (the network's, or `--gas-drop-elf` at the published image id), the receipt proven over the claim's witness
    /// under the root the zone holds for its leaf count, with the nullifier computed here from that witness (neither
    /// taken from the module), handed to the published inbox, the credit awaited. A burn: the drop's one-time account that
    /// holds the most of what its credit left; with none, the account that proves pays only where the network publishes
    /// no relayer (404, 410), else the burn stops naming the opt-out. Returns what the reply carries.
    async fn gas_drop_payer(&mut self, gd: &Value, message: &BridgeMessage) -> Result<Value> {
        use ferrata_cli::gasdrop_net::{self as g, Inbox};
        let rpc = self.a.sequencer.clone();
        let info = g::info_url(&rpc).unwrap_or_default();
        let record = self.a.lez_wallet.join("ferrata-gas-drops.json");
        match gd["for"].as_str() {
            Some("claim") => {
                let BridgeMessage::ClaimPrivately { relayer: named, leaf_count, .. } = message else {
                    bail!("gas_drop for a claim: the message is not ClaimPrivately");
                };
                let named = named.context("gas_drop for a claim: the claim names no relayer (the gas drop's relayer is paid the relay fee)")?;
                let p = g::claim_choice(g::discover(&rpc).await, &info)?.ok_or_else(|| {
                    anyhow!("the network at {info} publishes no gas-drop relayer now (404/410): ask module.gas_drop again; the claim then pays its LEZ fee from your private account that proves")
                })?;
                ensure!(named == p.relayer, "the claim names relayer {} but the network's gas-drop relayer is now {}: build the claim again", hx(&named), hx(&p.relayer));
                // The binary that will prove the claim must be the program the zone runs: checked before a relayer is
                // asked for a gas drop, which a refused proof would waste (the tool's order).
                self.seq.check_bridge_binary(self.ctx.program).await?;
                let elf = match &self.a.gas_drop_elf {
                    Some(e) => {
                        let id = g::image_id_of(&std::fs::read(e).with_context(|| format!("--gas-drop-elf {}", e.display()))?)?;
                        ensure!(id == p.image_id, "--gas-drop-elf {} is guest {}, but the network's relayer verifies receipts of {}", e.display(), hx(&id), hx(&p.image_id));
                        e.clone()
                    }
                    None => g::fetch_guest(&p, &self.a.lez_wallet).await?,
                };
                let state = self.seq.actor_state(bw::root_actor(self.ctx.program, &self.ctx.cid, *leaf_count)).await?;
                let root = match bw::BridgeState::try_from_slice(&state) {
                    Ok(bw::BridgeState::Root(r)) => r.root,
                    _ => bail!("root(cid, {leaf_count}) is not on the zone: the claim's root"),
                };
                let claim = flow::claim_input_of(&self.ctx, root, message)?;
                let w = &claim.witness;
                let c = inbound::commitment(&w.s, w.kind, &w.dest);
                let leaf = inbound::deposit_leaf(w.leaf_index, &w.depositor, &w.token, &w.amount, &c);
                let nullifier = inbound::nullifier(&w.s, &inbound::deposit_id(&claim.chain_id, &claim.vault, w.leaf_index, &leaf));
                let ask = lez::GasDropAsk {
                    claim,
                    nullifier,
                    relayer: p.relayer,
                    inbox: Inbox::Url(p.inbox.clone()),
                    elf,
                    record,
                    wait_secs: self.a.gas_drop_wait,
                };
                let done = self.seq.gas_drop_fee_payer(&ask).await?;
                Ok(json!({
                    "fee_payer": flow::claim_fee_payer_line(Some(Some(&p))),
                    "gas_drop": {
                        "relayer": hx(&p.relayer), "published_at": p.source, "one_time": hx(done.one_time.value()),
                        "credit": done.credit.to_string(), "sealed": done.sealed, "job": done.job, "resumed": done.resumed,
                        "asked_before": done.asked_before, "receipt_prove_s": done.prove_secs, "secs": done.secs,
                    },
                }))
            }
            Some("burn") => {
                ensure!(matches!(message, BridgeMessage::Burn { .. }), "gas_drop for a burn: the message is not Burn");
                let drop_payer = flow::drop_remainder(&mut self.seq, &record).await?;
                match drop_payer {
                    Some((id, left)) => {
                        self.seq.set_private_fee_payer(id).await?;
                        Ok(json!({ "fee_payer": flow::burn_fee_payer_line(drop_payer),
                                   "gas_drop": { "one_time": hx(id.value()), "left": left.to_string() } }))
                    }
                    None => {
                        g::burn_without_remainder(g::discover(&rpc).await, &info)?;
                        Ok(json!({ "fee_payer": flow::burn_fee_payer_line(None), "gas_drop": null }))
                    }
                }
            }
            other => bail!("gas_drop.for: claim or burn, not {other:?}"),
        }
    }

    /// Sends the module's message: a public transaction signed by the wallet, or, when the call's root is
    /// a private account of the wallet, a private transaction executed and proven by LEZ's wallet; then
    /// waits for the block that applies it.
    async fn submit(&mut self, params: &Value) -> Result<Value> {
        match self.gate.screen(params)? {
            Screen::Hold(signer) => {
                // A role key must sign it: held for the person's approval (RoleGate), nothing signed now.
                let bytes = hex_bytes(&params["message"], "message")?;
                let message = BridgeMessage::try_from_slice(&bytes).context("message: not a BridgeMessage")?;
                Ok(self.gate.hold(params, signer, &message, &bytes))
            }
            Screen::Now => self.submit_now(params).await,
        }
    }

    /// Signs and sends a module message (after the gate, for a role key's).
    async fn submit_now(&mut self, params: &Value) -> Result<Value> {
        let bytes = hex_bytes(&params["message"], "message")?;
        let (message, wire) = message_of(&bytes)?;
        // Every message, not only a claim, goes to a program this tool knows, in what that program reads (review r1):
        // the zone's program is read and checked here, before anything is signed or proven.
        let program = lez::bridge_program(&self.seq, &self.ctx).await?;
        check_for_program(program, &bytes, &message)?;
        let accounts = params["accounts"].as_array().context("accounts")?;
        let root_index = params["root_index"].as_u64().unwrap_or(0) as usize;
        let mut mentions = Vec::new();
        for a in accounts {
            let actor = actor_of(a)?;
            mentions.push(match a["kind"].as_str().unwrap_or("") {
                "pda" => Mention::Pda { actor, seed: PdaSeed::new(h32(a["seed"].as_str().context("seed")?)?) },
                "signer" => Mention::Signer(actor),
                "private_self" => Mention::PrivateSelf(actor),
                "public" => Mention::Other(actor, None),
                k => bail!("account kind {k}"),
            });
        }
        let what = params["what"].as_str().unwrap_or("module call").to_string();
        let private = matches!(mentions.first(), Some(Mention::PrivateSelf(_)));
        let since =
            self.seq.wallet.client().get_last_block_id().await.map_err(|e| anyhow!("get_last_block_id: {e}"))?;
        let call = LezCall { what: what.clone(), mentions, root_index, message, wire };
        if private {
            // The wallet proves from its own view of the private account: brought up to the zone's head first
            // (another process of the wallet, the gas drop's stand-in, may have changed it).
            self.seq.wallet.sync_to_latest_block().await.map_err(|e| anyhow!("syncing the LEZ wallet: {e}"))?;
        }
        // `payer`: a public account of this wallet that pays the LEZ fee and co-signs, when the call's own signer is
        // unfunded (a LEZ admin message's role account in this run).
        let payer = match params["payer"].as_str() {
            Some(p) => Some(AccountId::new(h32(p)?)),
            None => None,
        };
        let next = payer.or(self.seq.payer);
        // A private claim's or burn's fee payer: a gas drop's one-time account (`gas_drop`), else the account that proves.
        let mut drop = Value::Null;
        if private && !params["gas_drop"].is_null() {
            let message = call.message.clone();
            drop = match self.gas_drop_payer(&params["gas_drop"], &message).await {
                Ok(d) => d,
                Err(e) => {
                    self.seq.private_fee_payer = None;
                    return Err(e);
                }
            };
        }
        // The proof's time (`prove_ms`): the call proven and sent, a gas drop's own steps not counted (`gas_drop.secs`).
        let t0 = Instant::now();
        let saved = std::mem::replace(&mut self.seq.payer, next);
        let hash = self.seq.submit(&call).await;
        self.seq.payer = saved;
        self.seq.private_fee_payer = None;
        let hash = hash?;
        let send_ms = t0.elapsed().as_millis() as u64;
        let (block, reverted, tx) = self.wait_applied(&hash, since).await?;
        let tx_bytes = borsh::to_vec(&tx).map(|b| b.len()).unwrap_or(0);
        // The receipt's size: a private transaction's witness set is (signatures, the proof), Borsh; with no
        // signature it is [0u32][proof length u32][proof].
        let receipt_bytes = match &tx {
            LeeTransaction::PrivacyPreserving(t) => borsh::to_vec(&t.witness_set).ok().and_then(|w| {
                (w.len() >= 8 && w[..4] == [0, 0, 0, 0]).then(|| u32::from_le_bytes([w[4], w[5], w[6], w[7]]) as usize)
            }),
            LeeTransaction::Public(_) => None,
        };
        let fee_payer = match (&drop["fee_payer"], private, &call.message) {
            (Value::String(_), _, _) => drop["fee_payer"].clone(),
            (_, true, BridgeMessage::ClaimPrivately { .. }) => json!(flow::claim_fee_payer_line(None)),
            (_, true, BridgeMessage::Burn { .. }) => json!(flow::burn_fee_payer_line(None)),
            _ => Value::Null,
        };
        Ok(json!({
            "settled": !reverted,
            "private": private,
            "what": what,
            "tx_hash": hash,
            "block": block,
            "reverted": reverted,
            "tx_bytes": tx_bytes,
            "fee_payer": fee_payer,
            "gas_drop": drop["gas_drop"],
            "proof": if private { json!({ "mode": proof_mode(), "prove_ms": send_ms, "receipt_bytes": receipt_bytes, "tx_bytes": tx_bytes,
                "by": "LEZ's wallet library (send_privacy_preserving_tx_with_pre_check): executed and proven on this machine, verified by the sequencer" }) } else { Value::Null },
        }))
    }

    /// The plain path's view of a transaction another sender made (Logos Core's `lez_core`, for the module's
    /// private claim and burn): the block that applied it, whether it reverted, its size and its receipt's.
    async fn tx(&self, params: &Value) -> Result<Value> {
        let hash = params["hash"].as_str().filter(|h| !h.is_empty()).context("hash")?.to_string();
        let since = params["since"].as_u64().unwrap_or(1);
        let (block, reverted, tx) = self.wait_applied(&hash, since).await?;
        let tx_bytes = borsh::to_vec(&tx).map(|b| b.len()).unwrap_or(0);
        let (private, receipt_bytes, visible) = match &tx {
            LeeTransaction::PrivacyPreserving(t) => (
                true,
                borsh::to_vec(&t.witness_set).ok().and_then(|w| {
                    (w.len() >= 8 && w[..4] == [0, 0, 0, 0])
                        .then(|| u32::from_le_bytes([w[4], w[5], w[6], w[7]]) as usize)
                }),
                lez::visible_calls(t, self.ctx.program)
                    .iter()
                    .map(|c| match BridgeMessage::try_from_slice(&c.message) {
                        Ok(m) => format!("{m:?}").split(['(', ' ', '{']).next().unwrap_or("?").to_string(),
                        Err(_) => "?".into(),
                    })
                    .collect::<Vec<_>>(),
            ),
            LeeTransaction::Public(_) => (false, None, Vec::new()),
        };
        Ok(json!({ "hash": hash, "block": block, "reverted": reverted, "private": private, "tx_bytes": tx_bytes,
                   "receipt_bytes": receipt_bytes, "visible_bridge_calls": visible,
                   "read_by": "seqnet-chain (LEZ's wallet library's sequencer client: getBlockRange until the hash appears)" }))
    }

    async fn wait_applied(&self, hash: &str, since: u64) -> Result<(u64, bool, LeeTransaction)> {
        let client = self.seq.wallet.client();
        let t0 = Instant::now();
        let mut from = since.max(1);
        loop {
            let last = client.get_last_block_id().await.map_err(|e| anyhow!("get_last_block_id: {e}"))?;
            if last >= from {
                for block in client.get_block_range(from, last).await.map_err(|e| anyhow!("get_block_range: {e}"))? {
                    for (i, tx) in block.body.transactions.iter().enumerate() {
                        if tx.hash().to_string() == hash {
                            return Ok((block.header.block_id, block.body.is_reverted(i), tx.clone()));
                        }
                    }
                }
                from = last + 1;
            }
            ensure!(t0.elapsed().as_secs() < 600, "transaction {hash} not applied within 10 min");
            tokio::time::sleep(std::time::Duration::from_secs(2)).await;
        }
    }

    async fn vault_roots(&self, params: &Value) -> Result<Value> {
        let token = Address::from(token_of(params)?);
        let roots = eth::accepted_roots(&self.eth.p, self.eth.vault, self.eth.from_block, self.eth.chunk).await?;
        let mut out = Vec::new();
        for r in &roots {
            let delay = eth::view(
                &self.eth.p,
                self.eth.vault,
                IVault::releaseDelayForCall { token, checkpointIndex: U256::from(r.index) },
                None,
            )
            .await?;
            out.push(
                json!({ "root": hx(&r.root.0), "count": r.count, "index": r.index, "finalized_at": r.finalized_at,
                             "delay": u64::try_from(delay).unwrap_or(u64::MAX) }),
            );
        }
        Ok(json!({ "roots": out, "now": self.eth_time().await? }))
    }

    /// Hands the module's release to the relayer: the stand-in prover (the mock verifier accepts the exact
    /// journal: the Groth16 wrap is not run here), the job in the relayer's inbox, one round of
    /// `ferrata-relayer`, which checks it and sends `release` from its own account.
    async fn vault_release(&self, params: &Value) -> Result<Value> {
        let rel = &params["release"];
        let journal = hex_bytes(&rel["journal"], "release.journal")?;
        let recipient: Address =
            Address::from_slice(&hex_bytes(&rel["public"]["recipient"], "release.public.recipient")?);
        let image = B256::from(h32(&self.a.release_image_id)?);
        let data = {
            use alloy::sol_types::SolCall as _;
            IMock::acceptCall { imageId: image, journalDigest: B256::from(sha256(&journal)) }.abi_encode()
        };
        // Through eth::send, as every other Ethereum send: simulated, the session's chain re-read just before it and
        // named in the request (a second reviewer's L-3; the node signs for the unlocked prover account).
        let receipt =
            eth::send(&self.eth.p, self.eth.chain_id, self.a.prover, self.a.mock, Bytes::from(data), U256::ZERO, 1)
                .await
                .context("the stand-in prover's accept")?;
        std::fs::create_dir_all(&self.a.relayer_inbox)?;
        let job = self.a.relayer_inbox.join(format!("release-{}.json", &hx(&sha256(&journal))[2..18]));
        std::fs::write(&job, json!({ "kind": "release", "journal": hx(&journal), "seal": "0x5ea15ea1" }).to_string())?;
        let before = self.eth.p.get_balance(recipient).await?;
        let out = Command::new(&self.a.relayer_bin)
            .args([
                "--eth-rpc",
                &self.a.eth_rpc,
                "--vault",
                &self.eth.vault.to_string(),
                "--chain-id",
                &self.eth.chain_id.to_string(),
                "--unlocked",
                &self.a.relayer.to_string(),
                "--from-block",
                &self.eth.from_block.to_string(),
            ])
            .arg("--state")
            .arg(&self.a.relayer_state)
            .args(["run", "--poll-secs", "1", "--rounds", "1"])
            .arg("--inbox")
            .arg(&self.a.relayer_inbox)
            .output()?;
        let lines = String::from_utf8_lossy(&out.stdout).to_string();
        let events: Vec<Value> = lines.lines().filter_map(|l| serde_json::from_str(l).ok()).collect();
        let paid = self.eth.p.get_balance(recipient).await? - before;
        let done = events.iter().find(|e| e["event"] == "job-done").cloned().unwrap_or(Value::Null);
        let tx_hash = done["result"]
            .as_object()
            .and_then(|o| {
                o.iter()
                    .find(|(k, v)| (k.contains("tx") || k.contains("hash")) && v.is_string())
                    .map(|(_, v)| v.clone())
            })
            .unwrap_or(Value::Null);
        let mut block = Value::Null;
        if let Some(h) = tx_hash.as_str() {
            if let Ok(h) = h.parse::<B256>() {
                if let Ok(Some(r)) = self.eth.p.get_transaction_receipt(h).await {
                    block = json!(r.block_number);
                }
            }
        }
        Ok(json!({
            "settled": paid > U256::ZERO,
            "tx_hash": tx_hash,
            "block": block,
            "relayer_result": done["result"],
            "recipient": recipient.to_string(),
            "paid_wei": paid.to_string(),
            "sent_by": format!("the relayer {} (ferrata-relayer, one round)", self.a.relayer),
            "relayer_events": events,
            "relayer_exit": out.status.code(),
            "stand_in_prover": { "tx": receipt.transaction_hash.to_string(), "what": "the mock verifier accepts the release journal (no Groth16 wrap here)" },
        }))
    }
}

fn read_request(stream: &mut TcpStream) -> Result<Vec<u8>> {
    let mut reader = BufReader::new(stream.try_clone()?);
    let mut line = String::new();
    reader.read_line(&mut line)?;
    let mut length = 0usize;
    loop {
        let mut h = String::new();
        if reader.read_line(&mut h)? == 0 || h == "\r\n" || h == "\n" {
            break;
        }
        if let Some((k, v)) = h.split_once(':') {
            if k.trim().eq_ignore_ascii_case("content-length") {
                length = v.trim().parse().unwrap_or(0);
            }
        }
    }
    ensure!(length <= 4 << 20, "request too large");
    let mut body = vec![0u8; length];
    reader.read_exact(&mut body)?;
    Ok(body)
}

fn respond(stream: &mut TcpStream, body: &str) {
    let head = format!(
        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        body.len()
    );
    let _ = stream.write_all(head.as_bytes());
    let _ = stream.write_all(body.as_bytes());
    let _ = stream.flush();
}

fn main() -> Result<()> {
    let a = Args::parse();
    let rt = tokio::runtime::Runtime::new()?;
    let mut chain = rt.block_on(async {
        let p = eth::provider(&a.eth_rpc)?;
        let chain_id = p.get_chain_id().await?;
        ensure!(chain_id == a.chain_id, "the Ethereum RPC serves chain {chain_id}, not {}", a.chain_id);
        let eth = flow::Eth { p, vault: a.vault, chain_id, from_block: a.from_block, chunk: 10_000 };
        let seed = Seed::from_file(&a.seed)?;
        // The sequencer's LEZ before the wallet is opened or anything is signed (src/lezver.rs).
        ferrata_cli::lezver::require(&a.sequencer).await?;
        let mut wallet = lez::open_wallet(&a.lez_wallet, &a.sequencer, &a.lez_password_file, &seed)?;
        let password = match &a.lez_role_password_file {
            Some(f) => Some(std::fs::read_to_string(f).with_context(|| format!("--lez-role-password-file {}", f.display()))?),
            None => None,
        };
        ensure!(a.lez_role_keys.is_empty() || password.is_some(),
                "--lez-role-key needs --lez-role-password-file: a role's message is signed only after a person approves it with that password");
        let role_accounts = import_role_keys(&mut wallet, &a.lez_role_keys, true);
        let gate = RoleGate::new(role_accounts, password.as_deref());
        let program = AccountId::new(h32(&a.bridge_account)?);
        let cid = eth::view(&eth.p, eth.vault, IVault::lezConfigIdCall {}, None).await?;
        let ctx = Context { program, cid: cid.0, chain_id, vault: eth.vault.into_array() };
        let seq = Sequencer {
            wallet,
            payer: None,
            bridge_program: Some(a.bridge_program.clone()),
            synced: false,
            private_fee_payer: None,
            drop_from: None,
            wallet_span: ferrata_cli::lez::span::Span::new(ferrata_cli::lez::WALLET_BLOCK_SPAN),
        };
        let user = match (&a.keystore, &a.password_file, a.user) {
            (Some(k), Some(p), _) => eth::keystore_signer(k, p)?.address(),
            (None, _, Some(u)) => {
                eprintln!("seqnet-chain: no Ethereum key held (--user {u}): the user's Ethereum sends go through Logos Core's send stack");
                u
            }
            _ => bail!("give --keystore and --password-file, or --user"),
        };
        anyhow::Ok(Chain { a, eth, seq, ctx, seed, user, gate })
    })?;
    let listener = TcpListener::bind(&chain.a.listen)?;
    println!(
        "seqnet-chain: http://{}/ (vault {}, configId {}, user {})",
        chain.a.listen,
        chain.eth.vault,
        hx(&chain.ctx.cid),
        chain.user
    );
    let mut log = std::fs::OpenOptions::new().create(true).append(true).open(&chain.a.log)?;
    for stream in listener.incoming() {
        let mut stream = match stream {
            Ok(s) => s,
            Err(_) => continue,
        };
        let body = match read_request(&mut stream) {
            Ok(b) => b,
            Err(e) => {
                respond(&mut stream, &json!({"ok": false, "error": e.to_string()}).to_string());
                continue;
            }
        };
        let req: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
        let method = req["method"].as_str().unwrap_or("").to_string();
        let t0 = Instant::now();
        let reply = match rt.block_on(chain.call(&method, &req["params"])) {
            Ok(v) => json!({"ok": true, "result": v}),
            Err(e) => json!({"ok": false, "error": format!("{e:#}")}),
        };
        let ms = t0.elapsed().as_millis() as u64;
        // A person's role password (module.approve_role) is never written to the log.
        let mut logged = req["params"].clone();
        if logged.get("password").is_some() {
            logged["password"] = json!("<redacted>");
        }
        let _ = writeln!(log, "{}", json!({"method": method, "params": logged, "reply": reply, "ms": ms}));
        respond(&mut stream, &reply.to_string());
        if method == "module.stop" {
            break;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A module message in this tree's layout is sent as encoded; a claim in B1's layout keeps its own bytes; anything
    /// else is refused.
    #[test]
    fn module_messages_of_either_claim_layout() {
        let witness = bw::ClaimWitness {
            depositor: [1; 20],
            token: [0; 20],
            amount: [2; 32],
            leaf_index: 3,
            path: vec![[4; 32]; 32],
            s: [5; 32],
            kind: 2,
            dest: [6; 32],
        };
        let claim = BridgeMessage::Claim { config_id: [7; 32], leaf_count: 4, witness, relayer: None };
        let f13 = borsh::to_vec(&claim).unwrap();
        assert_eq!(message_of(&f13).unwrap(), (claim.clone(), None));
        let range = deployed::ScheduleRange { index: 0, from_leaf: 0, until_leaf: 4 };
        let b1 = deployed::encode_b1(&claim, &range).unwrap();
        assert_eq!(message_of(&b1).unwrap(), (claim, Some(b1.clone())));
        assert!(message_of(&b1[..b1.len() - 1]).is_err());
    }

    /// ADR 0048: the zone's program decides what is sent. A claim goes in its program's layout only; the fee
    /// collection's messages never go to B1; every other message goes to either program.
    #[test]
    fn what_each_program_is_sent() {
        let witness = bw::ClaimWitness {
            depositor: [1; 20],
            token: [0; 20],
            amount: [2; 32],
            leaf_index: 3,
            path: vec![[4; 32]; 32],
            s: [5; 32],
            kind: 2,
            dest: [6; 32],
        };
        let claim = BridgeMessage::Claim { config_id: [7; 32], leaf_count: 4, witness, relayer: None };
        let this_tree = borsh::to_vec(&claim).unwrap();
        let range = deployed::ScheduleRange { index: 0, from_leaf: 0, until_leaf: 4 };
        let b1 = deployed::encode_b1(&claim, &range).unwrap();
        let (b1_message, _) = message_of(&b1).unwrap();
        let (b1p, lez) = (BridgeProgram::B1, BridgeProgram::F13);
        check_for_program(b1p, &b1, &b1_message).unwrap();
        check_for_program(lez, &this_tree, &claim).unwrap();
        assert!(check_for_program(b1p, &this_tree, &claim).unwrap_err().to_string().contains("refused before"));
        assert!(check_for_program(lez, &b1, &b1_message).unwrap_err().to_string().contains("refused before"));

        let proof = bw::VaultProof { account: vec![vec![1]], slots: vec![vec![vec![2]]] };
        let fees = [
            BridgeMessage::CollectFees { config_id: [7; 32], token: [0; 20], record_slot: 9, limit: u128::MAX, proof },
            BridgeMessage::AccrueFees { config_id: [7; 32], token: [0; 20], total: [0; 32], limit: 1 },
            BridgeMessage::MintFees { config_id: [7; 32], token: [0; 20], amount: 1 },
        ];
        for message in &fees {
            let bytes = borsh::to_vec(message).unwrap();
            check_for_program(lez, &bytes, message).unwrap();
            let refusal = check_for_program(b1p, &bytes, message).unwrap_err().to_string();
            assert!(refusal.contains("refused before anything was signed") && refusal.contains("ferrata_bridge_b1"));
        }
        let sunset = BridgeMessage::Sunset { config_id: [7; 32] };
        let bytes = borsh::to_vec(&sunset).unwrap();
        check_for_program(b1p, &bytes, &sunset).unwrap();
        check_for_program(lez, &bytes, &sunset).unwrap();
    }

    fn config(vault: [u8; 20], chain: u64) -> bw::BridgeConfig {
        let cap = bw::CapParams { capacity: 10, refill_per_second: 1 };
        bw::BridgeConfig {
            bedrock_genesis_id: [1; 32],
            channel_id: [5; 32],
            bridge_image_id: [2; 32],
            attestation: AccountId::new([3; 32]),
            instance_id: [4; 32],
            evm_chain_id: chain,
            vault,
            controls: bw::Controls { admin: [6; 32], freeze_authority: [7; 32], fee_recipient: [8; 32], floor: cap, token_cap: cap, global_cap: cap },
        }
    }

    /// RFP-022 U.9: a candidate sequencer's `config(cid)` is accepted only when it is this deployment's configuration.
    #[test]
    fn a_candidate_sequencers_configuration_must_be_the_sessions() {
        let program = AccountId::new([9; 32]);
        let (vault, chain) = ([0x11; 20], 11_155_111);
        let c = config(vault, chain);
        let cid = c.id(program);
        let state = |c: bw::BridgeConfig| borsh::to_vec(&bw::BridgeState::Config(bw::ConfigState::Pairing { config: c, record_slot: 2 })).unwrap();
        assert_eq!(check_config_state(&state(c.clone()), program, &cid, &vault, chain).unwrap(), ("pairing", [5; 32]));
        let refused = |r: Result<(&'static str, [u8; 32])>, part: &str| {
            let e = format!("{:#}", r.unwrap_err());
            assert!(e.contains(part), "{part:?} not in {e:?}");
        };
        refused(check_config_state(&[], program, &cid, &vault, chain), "holds no configuration");
        refused(check_config_state(&[0xff, 1, 2], program, &cid, &vault, chain), "holds no bridge configuration");
        refused(check_config_state(&state(c.clone()), AccountId::new([8; 32]), &cid, &vault, chain), "hashes to");
        refused(check_config_state(&state(c.clone()), program, &[0; 32], &vault, chain), "hashes to");
        refused(check_config_state(&state(c.clone()), program, &cid, &[0x22; 20], chain), "pairs vault");
        refused(check_config_state(&state(c.clone()), program, &cid, &vault, 560_048), "pairs vault");
        // Another configuration of the same program (its own vault) at that account: its id is not `cid`.
        refused(check_config_state(&state(config([0x33; 20], chain)), program, &cid, &vault, chain), "hashes to");
    }

    fn req(signer: &[u8; 32]) -> (Value, Vec<u8>) {
        let message = BridgeMessage::Sunset { config_id: [7; 32] };
        let bytes = borsh::to_vec(&message).unwrap();
        (json!({ "message": hx(&bytes), "what": "Sunset (admin view)", "root_index": 0,
                 "accounts": [{ "kind": "signer", "account": hx(signer), "program": hx(&[2; 32]) },
                              { "kind": "public", "account": hx(&[3; 32]), "program": hx(&[2; 32]) }] }), bytes)
    }

    /// No role message is signed on the request alone: it is held until the person approves exactly it with the role
    /// password; a wrong password or another message is refused; it can be rejected, withdrawn, or expire.
    #[test]
    fn a_role_message_waits_for_the_persons_approval() {
        let role = [9u8; 32];
        let mut g = RoleGate::new(vec![role], Some("ferrata devnet only\n"));
        let (p, bytes) = req(&role);
        assert_eq!(g.role_signer(&p), Some(hx(&role)));
        assert_eq!(g.role_signer(&req(&[1; 32]).0), None, "the user's own account is not held");
        let m = BridgeMessage::try_from_slice(&bytes).unwrap();
        let held = g.hold(&p, hx(&role), &m, &bytes);
        assert_eq!(held["pending_approval"], true);
        assert_eq!(held["message"], "Sunset");
        let id = held["approval_id"].as_str().unwrap().to_string();
        let sha = held["message_sha256"].as_str().unwrap().to_string();
        assert_eq!(g.pending()["pending"][0]["approval_id"], json!(id));
        let e = g.approve(&json!({ "approval_id": id, "message_sha256": sha, "password": "guess" })).unwrap_err();
        assert!(e.to_string().contains("wrong password"), "{e}");
        let e = g.approve(&json!({ "approval_id": id, "message_sha256": hx(&[0; 32]), "password": "ferrata devnet only" })).unwrap_err();
        assert!(e.to_string().contains("not the held message"), "{e}");
        assert_eq!(g.status(&json!({ "approval_id": id })).unwrap()["state"], "awaiting_approval");
        let (got, params) = g.approve(&json!({ "approval_id": id, "message_sha256": sha, "password": "ferrata devnet only" })).unwrap();
        assert_eq!((got.as_str(), &params), (id.as_str(), &p));
        assert!(g.approve(&json!({ "approval_id": id, "message_sha256": sha, "password": "ferrata devnet only" })).is_err(), "approved once");
        g.finish(&id, &Ok(json!({ "settled": true, "block": 5 })));
        assert_eq!(g.status(&json!({ "approval_id": id })).unwrap()["state"], "sent");
        // Rejected by the person, withdrawn by the requester: never approvable afterwards.
        let r = g.hold(&p, hx(&role), &m, &bytes)["approval_id"].as_str().unwrap().to_string();
        assert_eq!(g.decline(&json!({ "approval_id": r }), "rejected").unwrap()["state"], "rejected");
        assert!(g.approve(&json!({ "approval_id": r, "message_sha256": sha, "password": "ferrata devnet only" })).is_err());
        let c = g.hold(&p, hx(&role), &m, &bytes)["approval_id"].as_str().unwrap().to_string();
        assert_eq!(g.decline(&json!({ "approval_id": c }), "cancelled").unwrap()["state"], "cancelled");
        // Unanswered: expires.
        g.hold_for = Duration::ZERO;
        let x = g.hold(&p, hx(&role), &m, &bytes)["approval_id"].as_str().unwrap().to_string();
        assert_eq!(g.status(&json!({ "approval_id": x })).unwrap()["state"], "expired");
        assert!(g.pending()["pending"].as_array().unwrap().is_empty());
        // Without a password nothing can be approved.
        let mut none = RoleGate::new(vec![role], None);
        let id = none.hold(&p, hx(&role), &m, &bytes)["approval_id"].as_str().unwrap().to_string();
        assert!(none.approve(&json!({ "approval_id": id, "message_sha256": sha, "password": "" })).is_err());
        assert_eq!(password_line("a\r\n"), "a");
    }

    /// A role key never signs as a request's fee payer (LEZ's wallet makes an explicit payer whose key it holds
    /// co-sign, outside the message's accounts): such a request is refused, not held and not sent, whoever signs the
    /// message; the user's own payer is fine. The person sees the message decoded from its bytes.
    #[test]
    fn a_role_account_as_the_fee_payer_is_refused_and_the_held_message_is_decoded() {
        let role = [9u8; 32];
        let user = [1u8; 32];
        let g = RoleGate::new(vec![role], Some("ferrata devnet only"));
        // The user's own message, the role account as its payer: refused (before: signed at once, the role key co-signing).
        let (mut p, _) = req(&user);
        p["payer"] = json!(hx(&role));
        let e = g.screen(&p).unwrap_err();
        assert!(e.to_string().contains("is a role account") && e.to_string().contains("nothing was signed"), "{e}");
        // A role message with the role account as its payer too: refused, not held.
        let (mut p, _) = req(&role);
        p["payer"] = json!(hx(&role));
        assert!(g.screen(&p).is_err());
        // The user's account pays: a role message is held, the user's own is sent.
        let (mut p, bytes) = req(&role);
        p["payer"] = json!(hx(&user));
        assert_eq!(g.screen(&p).unwrap(), Screen::Hold(hx(&role)));
        let (mut q, _) = req(&user);
        q["payer"] = json!(hx(&user));
        assert_eq!(g.screen(&q).unwrap(), Screen::Now);
        assert_eq!(g.screen(&req(&user).0).unwrap(), Screen::Now, "no payer named: the wallet picks the message's own signer");
        assert!(g.screen(&json!({ "payer": "0x12" })).is_err(), "a payer that is not an account id");
        // The held message as the program reads it, not only the requester's words.
        let mut g = g;
        let m = BridgeMessage::try_from_slice(&bytes).unwrap();
        let held = g.hold(&p, hx(&role), &m, &bytes);
        assert!(held["decoded"].as_str().unwrap().starts_with("Sunset { config_id: [7, 7"), "{}", held["decoded"]);
        assert_eq!(g.pending()["pending"][0]["decoded"], held["decoded"]);
        assert!(g.describe()["rule"].as_str().unwrap().contains("fee payer is refused"));
    }
}
