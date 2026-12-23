//! If LEZ's check of private-transaction receipts is unsound: what a forged receipt does to the bridge on LEZ, position by
//! position (RFP-022 Security #9; `docs/security/lez-receipt-unsound.md`, whose Ethereum side is
//! `vault/test/LezReceiptUnsound.t.sol`).
//!
//! A forger runs no program. It writes the journal it wants (the calls a private part is said to have made, each with the
//! sender it names) and a receipt that claims LEZ's privacy circuit wrote it. RISC Zero's development mode stands in for the
//! unsound verifier: under it LEZ's own check (`Receipt::verify`) accepts a receipt that proves nothing, as an unsound one
//! accepts a forged receipt. Nothing else is stood in: LEZ's settlement replays the calls and the bridge program runs on them.
//! [`a_sound_check_refuses_every_one_of_them`] settles the same bytes in a process without development mode, where LEZ
//! refuses each of them by its proof. No forged receipt of a sound-looking kind was made: whether RISC Zero's advisories
//! reach LEZ's check stays for Logos to confirm.
//!
//! For each transaction the test also asks the checkpoint program's own parser and decoder what it would collect, since that is
//! what Ethereum learns. Writes `results/receipt-unsound.md`.
//!
//! Run: `RISC0_DEV_MODE=1 cargo test -p harness --locked --test receipt_unsound -- --nocapture` (in `lez/`).

use std::{fs, path::PathBuf, process::Command};

#[cfg(not(feature = "lez-040"))]
use checkpoint_core::lez::{parse_block, Actor as CpActor, Origin, TxKind, Visitor};
#[cfg(feature = "lez-040")]
use checkpoint_core::lez_0_4_0::{parse_block, Actor as CpActor, Origin, TxKind, Visitor};
#[cfg(feature = "lez-040")]
mod lez_block040;
use checkpoint_core::wire::BridgeMessage as CpMessage;
use fee_core::BlockFeeSummary;
use ferrata_bridge_core::{inbound::DestKind, Hash};
use ferrata_lez_bridge_wire::{
    burn_actor, burn_seed, code, config_actor, config_seed, holder_seed, own_actor, root_actor, root_seed, token_actor,
    word_of_u128, BridgeMessage, BridgeState, CapParams, ConfigState, Gate, HolderState, Holding, Note, RootState,
};
use ferrata_lez_wire::{header_actor, header_seed, instance_actor, Message as AttestationMessage};
use harness::{
    bridge::{
        catalog, eth_entry, holder_of, nullifier_of, private_keys, private_post_state, registry_slots, role_account,
        role_key, Block, Deposit, Vault, VaultSlots, World, ADMIN_SEED, CHAIN_ID, DENOMINATIONS, ETH, FREEZE_SEED,
        GLOBAL_CAP, INSTANCE,
    },
    compat, ferrata_account,
    private::PrivateAccount,
    settle::{classify, opening_fee_state, settle_private_transaction, LeeTransaction},
    TxReport,
};
use lee::{
    privacy_preserving_transaction::{circuit::Proof, WitnessSet},
    Account, AccountId, Actor, PrivacyPreservingTransaction, PublicExecutionContext,
};
use lee_core::{
    execution_state::{BoundaryStep, Delivery},
    program::{MessageEnvelope, PdaSeed},
};
use risc0_zkvm::{sha::Digestible, Digest, FakeReceipt, InnerReceipt, MaybePruned, ReceiptClaim};

const RESERVE: u128 = 100_000_000;
const ETHER: u128 = 1_000_000_000_000_000_000;
const DAY_MS: u64 = 86_400_000;
/// The forger's private account, which pays the fee of its transactions inside their (fake) proofs.
const FORGER: u8 = 0x51;
/// Public accounts: the forger's own, and a holder who bridged honestly.
const THIEF: u8 = 0x61;
const HOLDER: u8 = 0x62;
/// A leaf count the vault's tree cannot reach (2^32 leaves).
const BEYOND_THE_TREE: u64 = 1 << 33;
/// Where the child process of [`a_sound_check_refuses_every_one_of_them`] finds the transactions.
const FORGED: &str = "FERRATA_FORGED_TRANSACTIONS";

// ---------------------------------------------------------------------------------------------
// The forger
// ---------------------------------------------------------------------------------------------

/// One call the forged journal says the private part made: sent by `from`, delivered to `to` with the PDA seed under which
/// LEZ admits an account that may not exist yet.
struct Call {
    from: Actor,
    to: Actor,
    message: Vec<u8>,
    seed: Option<PdaSeed>,
}

impl Call {
    fn bridge(from: Actor, to: Actor, message: &BridgeMessage, seed: Option<PdaSeed>) -> Self {
        Self { from, to, message: borsh::to_vec(message).unwrap(), seed }
    }
}

#[cfg(not(feature = "lez-040"))]
fn delivery(call: &Call) -> Delivery<Actor> {
    Delivery {
        envelope: MessageEnvelope { from: call.from, to: call.to, message: call.message.clone() },
        inherited_authorizations: Default::default(),
        inherits_entry_authorizations: false,
        pda_seeds: call.seed.into_iter().collect(),
    }
}

#[cfg(feature = "lez-040")]
fn delivery(call: &Call) -> Delivery<Actor> {
    Delivery {
        envelope: MessageEnvelope { from: call.from, to: call.to, message: call.message.clone() },
        grants: Default::default(),
        pda_seeds: call.seed.into_iter().collect(),
    }
}

/// A private transaction whose journal says `calls` were made, over the public actors they touch (`touched`: the ones the
/// receivers go on to call), with a receipt no program run stands behind. Its shell is an honest private transaction of the
/// forger's that calls nothing (`Echo` at its own account): its fee, its note and its nullifier are real.
fn forge(w: &mut World, forger: &PrivateAccount, calls: &[Call], touched: &[Actor]) -> PrivacyPreservingTransaction {
    let before = (w.chain.state.clone(), w.chain.block_id);
    let echo = borsh::to_vec(&BridgeMessage::Echo { nonce: [0; 32] }).unwrap();
    let own = own_actor(w.program, forger.id());
    let shell = w
        .chain
        .prove_and_settle_private(forger, own, echo, vec![], &catalog(), RESERVE, w.time)
        .expect("the forger's own private transaction");
    assert_eq!(shell.charge.revert, None, "the shell applies as it is");
    (w.chain.state, w.chain.block_id) = before;

    let mut message = shell.tx.message.clone();
    let mut actors = compat::declared_actors(&message.public_context.actors);
    for actor in calls.iter().map(|call| call.to).chain(touched.iter().copied()) {
        if !actors.contains(&actor) {
            actors.push(actor);
        }
    }
    message.public_context =
        PublicExecutionContext::new(compat::declared(actors, []), message.public_context.authorized_accounts.clone());
    let mut boundary: Vec<BoundaryStep> = calls
        .iter()
        .flat_map(|call| [BoundaryStep::PrivateToPublic(delivery(call)), BoundaryStep::EndPublicSubtree])
        .collect();
    boundary.append(&mut message.execution.boundary);
    message.execution.boundary = boundary;

    let journal = lee_core::to_borsh_frame(&(&message.public_context, &message.execution));
    let claim = ReceiptClaim::ok(Digest::from(lee::PRIVACY_PRESERVING_CIRCUIT_ID), journal);
    let receipt = InnerReceipt::Fake(FakeReceipt::new(MaybePruned::Pruned(claim.digest())));
    let proof = Proof::from_inner(borsh::to_vec(&receipt).unwrap());
    PrivacyPreservingTransaction::new(message, WitnessSet::from_raw_parts(vec![], proof))
}

/// Settles `tx` as the sequencer does. `Err`: LEZ refuses the transaction; `Ok(Some(..))`: its public part reverted.
fn settle(w: &mut World, tx: &PrivacyPreservingTransaction) -> Result<Option<String>, String> {
    let lee_tx = LeeTransaction::PrivacyPreserving(tx.clone());
    let view = classify(&lee_tx)?;
    let opening = opening_fee_state(&w.chain.state);
    let (_, charge) = settle_private_transaction(
        &lee_tx,
        &view,
        &mut w.chain.state,
        &opening,
        w.chain.block_id,
        w.time,
        &mut BlockFeeSummary::default(),
    )?;
    w.chain.block_id += 1;
    Ok(charge.revert.map(|revert| format!("{revert:?}")))
}

// ---------------------------------------------------------------------------------------------
// What the checkpoint would collect
// ---------------------------------------------------------------------------------------------

#[cfg(not(feature = "lez-040"))]
fn block(tx: &[u8]) -> Vec<u8> {
    let mut b = Vec::new();
    b.extend_from_slice(&7u64.to_le_bytes());
    b.extend_from_slice(&[0u8; 64]);
    b.extend_from_slice(&1_700_000_000_000u64.to_le_bytes());
    b.extend_from_slice(&1u32.to_le_bytes());
    b.extend_from_slice(tx);
    b.extend_from_slice(&0u32.to_le_bytes());
    b.push(2);
    b
}

#[cfg(feature = "lez-040")]
fn block(tx: &[u8]) -> Vec<u8> {
    lez_block040::block(7, 1_700_000_000_000, &[tx], &[])
}

struct Calls<'a> {
    bridge: Hash,
    calls: Vec<&'a [u8]>,
}

impl<'a> Visitor<'a> for Calls<'a> {
    fn tx(&mut self, _index: u32, _kind: TxKind, _bytes: &'a [u8]) {}
    fn call(&mut self, _index: u32, origin: Origin, _from: Option<CpActor<'a>>, to: CpActor<'a>, message: &'a [u8]) {
        if *to.program_account_id == self.bridge && origin.is_public_execution() {
            self.calls.push(message);
        }
    }
}

/// What the checkpoint program collects of an applied transaction (`borsh(LeeTransaction)`): burns, imports, `Sunset`.
fn collected(w: &World, tx: &[u8]) -> Vec<String> {
    let bytes = block(tx);
    let mut visitor = Calls { bridge: *w.program.value(), calls: Vec::new() };
    parse_block(&bytes, &mut visitor).expect("the checkpoint parses the block");
    visitor
        .calls
        .iter()
        .filter_map(|message| match CpMessage::decode(message).expect("a message the checkpoint reads") {
            Some(CpMessage::Burn(b)) => Some(format!("Burn of {} at tag {}", ether(&b.amount), hex::encode(&b.r[..4]))),
            Some(CpMessage::ImportRoot(m)) => Some(format!("ImportRoot with count {}", m.leaf_count)),
            Some(CpMessage::Sunset { .. }) => Some("Sunset".into()),
            Some(CpMessage::Echo { .. }) | None => None,
        })
        .collect()
}

fn private_bytes(tx: &PrivacyPreservingTransaction) -> Vec<u8> {
    borsh::to_vec(&LeeTransaction::PrivacyPreserving(tx.clone())).unwrap()
}

fn ether(word: &Hash) -> String {
    format!("{} ETH", u128::from_be_bytes(word[16..].try_into().unwrap()) / ETHER)
}

// ---------------------------------------------------------------------------------------------
// The world: configuration A with an honest holder, and what a freeze or a sunset leaves
// ---------------------------------------------------------------------------------------------

fn ok(report: &TxReport) {
    assert!(report.ok(), "{}: {:?} (exit {:?})", report.label, report.charge.revert, report.exit_code);
}

fn refused(report: &TxReport, with: u8) {
    assert_eq!(report.exit_code, Some(u32::from(with)), "{}: {:?}", report.label, report.charge.revert);
}

/// `World::with_roots` with the forger's private account and the two public ones, and [`HOLDER`] holding 10 ETH that a
/// deposit of the vault backs (the payer's claim of leaf 6, moved on).
fn world() -> (World, PrivateAccount) {
    let mut w = World::with_roots();
    let forger = w.chain.add_private_account(FORGER, 1_000_000_000_000);
    for seed in [THIEF, HOLDER] {
        w.chain.state.force_insert_account(role_account(seed), Account::default());
    }
    let (cid, va) = (w.cid_a, w.vault_a.address);
    let witness = w.vault_a.witness(&w.payer_deposit.clone(), 8);
    ok(&w.claim("Claim leaf 6 (10 ETH)", &cid, 8, &va, witness));
    ok(&w.transfer("Transfer 10 ETH to the holder", &cid, ETH, 10 * ETHER, role_account(HOLDER)));
    (w, forger)
}

/// The freeze authority stops every mint and burn of configuration A for a day.
fn freeze_everything(w: &mut World) {
    let (cid, record) = (w.cid_a, w.blocks[2].time_record());
    let until_ms = w.blocks[2].time_ms() + DAY_MS;
    let freeze = BridgeMessage::Freeze { config_id: cid, token: None, mints: true, burns: true, until_ms, record };
    ok(&w.role("Freeze mints and burns", FREEZE_SEED, &freeze, config_actor(w.program, &cid)));
}

fn gate(w: &World) -> Gate {
    match w.config_state(&w.cid_a) {
        Some(ConfigState::Ready { gate, .. }) => gate,
        other => panic!("not ready: {other:?}"),
    }
}

fn sunset(w: &World) -> bool {
    matches!(w.config_state(&w.cid_a), Some(ConfigState::Ready { sunset: true, .. }))
}

fn holds(w: &World, seed: u8) -> u128 {
    w.balance(role_account(seed), &w.cid_a)
}

fn note(tag: u8, amount: u128) -> Note {
    Note { r: [tag; 32], memo: [tag; 20], mac: [tag; 16], token: ETH, amount: word_of_u128(amount), c_out: [tag; 32] }
}

fn burnt(w: &World, note: &Note) -> bool {
    let state = w.chain.actor_state(burn_actor(w.program, &w.cid_a, &note.r));
    !state.is_empty()
        && matches!(borsh::from_slice(&state), Ok(BridgeState::Burn(record)) if record.note == *note && record.config_id == w.cid_a)
}

/// The honest burn of `note` by [`HOLDER`], as its wallet sends it.
fn burn_by_holder(w: &mut World, label: &str, note: &Note) -> TxReport {
    let (cid, account) = (w.cid_a, role_account(HOLDER));
    let actors = w.public_burn_actors(account, &cid, note);
    w.submit_signed(
        label,
        own_actor(w.program, account),
        &BridgeMessage::burn(cid, note),
        actors,
        vec![],
        &[&role_key(HOLDER)],
    )
}

// ---------------------------------------------------------------------------------------------
// The forged transactions
// ---------------------------------------------------------------------------------------------

struct Forged {
    what: &'static str,
    tx: PrivacyPreservingTransaction,
}

fn forged(w: &mut World, forger: &PrivateAccount, what: &'static str, calls: &[Call], touched: &[Actor]) -> Forged {
    Forged { what, tx: forge(w, forger, calls, touched) }
}

/// A mint of `amount` to the forger's public account, from the actor of a nullifier no deposit has.
fn forged_mint(w: &mut World, forger: &PrivateAccount, amount: u128) -> Forged {
    let (program, cid, vault, nullifier) = (w.program, w.cid_a, w.vault_a.address, [0xaa; 32]);
    let to = role_account(THIEF);
    let mint = BridgeMessage::Mint {
        nullifier,
        config_id: cid,
        evm_chain_id: CHAIN_ID,
        vault,
        token: ETH,
        holder: *to.value(),
        amount,
    };
    let from = nullifier_of(program, &cid, CHAIN_ID, &vault, &nullifier);
    let call = Call::bridge(from, holder_of(program, &cid, to), &mint, Some(holder_seed(&cid, to.value())));
    forged(w, forger, "`Mint` in a nullifier's name", &[call], &[])
}

/// A burn record of `note` that no holder paid for, from the token's actor.
fn forged_burn(w: &mut World, forger: &PrivateAccount, note: &Note) -> Forged {
    let (program, cid) = (w.program, w.cid_a);
    let from = token_actor(program, &cid, &ETH);
    let to = burn_actor(program, &cid, &note.r);
    let call = Call::bridge(from, to, &BridgeMessage::burn(cid, note), Some(burn_seed(&cid, &note.r)));
    forged(w, forger, "`Burn` record in the token's name", &[call], &[])
}

/// The honest holder's public balance moved to the forger: `Transfer` at `holder(cid, holder)` in the name of the holder's
/// own actor, which forwards only what its owner signed.
fn forged_transfer(w: &mut World, forger: &PrivateAccount, amount: u128) -> Forged {
    let (program, cid) = (w.program, w.cid_a);
    let (victim, thief) = (role_account(HOLDER), role_account(THIEF));
    let transfer = BridgeMessage::Transfer { config_id: cid, token: ETH, amount, to: *thief.value() };
    let from = own_actor(program, victim);
    let call = Call::bridge(from, holder_of(program, &cid, victim), &transfer, Some(holder_seed(&cid, victim.value())));
    let touched = [token_actor(program, &cid, &ETH), holder_of(program, &cid, thief)];
    forged(w, forger, "`Transfer` in a holder's name", &[call], &touched)
}

/// The deposit tree of the forger's choosing: one leaf, 10 ETH to the forger's public account, never deposited.
fn forged_tree() -> (Deposit, Vault) {
    let deposit = Deposit {
        leaf_index: 0,
        depositor: [0xf0; 20],
        token: ETH,
        amount: word_of_u128(DENOMINATIONS[2]),
        s: [0xf1; 32],
        kind: DestKind::Public,
        dest: *role_account(THIEF).value(),
    };
    let leaves = vec![deposit.leaf()];
    (deposit, Vault { address: World::new().vault_a.address, leaves })
}

/// The root of [`forged_tree`] written at `root(cid, 1)` in the configuration's name.
fn forged_root(w: &mut World, forger: &PrivateAccount) -> Forged {
    let (program, cid) = (w.program, w.cid_a);
    let root = RootState {
        config_id: cid,
        evm_chain_id: CHAIN_ID,
        vault: w.vault_a.address,
        leaf_count: 1,
        root: forged_tree().1.root(1),
        record_slot: w.blocks[2].slot,
        block_number: 102,
    };
    let from = config_actor(program, &cid);
    let to = root_actor(program, &cid, 1);
    let call = Call::bridge(from, to, &BridgeMessage::WriteRoot { root }, Some(root_seed(&cid, 1)));
    forged(w, forger, "`WriteRoot` in the configuration's name", &[call], &[])
}

/// A role's message at `config(cid)` in the name of the role's own actor, which forwards only what the role signed.
fn forged_role(
    w: &mut World,
    forger: &PrivateAccount,
    what: &'static str,
    role: u8,
    message: &BridgeMessage,
) -> Forged {
    let (program, cid) = (w.program, w.cid_a);
    let from = own_actor(program, role_account(role));
    let call = Call::bridge(from, config_actor(program, &cid), message, Some(config_seed(&cid)));
    let header = header_actor(ferrata_account(), &INSTANCE, w.blocks[2].slot);
    forged(w, forger, what, &[call], &[header])
}

fn lift_the_freeze(w: &World) -> BridgeMessage {
    let record = w.blocks[2].time_record();
    BridgeMessage::Freeze { config_id: w.cid_a, token: None, mints: true, burns: true, until_ms: 0, record }
}

fn raise_the_cap(w: &World) -> BridgeMessage {
    let cap =
        CapParams { capacity: 1_000 * GLOBAL_CAP.capacity, refill_per_second: 1_000 * GLOBAL_CAP.refill_per_second };
    BridgeMessage::SetCap { config_id: w.cid_a, token: None, mints: true, cap }
}

/// An Ethereum block that never was, in whose state the vault holds [`forged_tree`]'s root and `count` leaves.
fn forged_block(w: &World, count: u64) -> Block {
    let root = forged_tree().1.root(1);
    let slots = VaultSlots {
        address: w.vault_a.address,
        root,
        count,
        config_id: w.cid_a,
        extra: registry_slots(&eth_entry(), &[]),
    };
    Block::new(w.next_slot(), 500, &[slots])
}

/// Its record written at `header(instance, slot)` in the light client's instance's name.
fn forged_record(w: &mut World, forger: &PrivateAccount, block: &Block) -> Forged {
    let program = ferrata_account();
    let message = AttestationMessage::Record {
        instance_id: INSTANCE,
        slot: block.slot,
        chain_id: CHAIN_ID,
        record: block.record.encode(),
        root_id: INSTANCE,
    };
    let call = Call {
        from: instance_actor(program, &INSTANCE),
        to: header_actor(program, &INSTANCE, block.slot),
        message: borsh::to_vec(&message).unwrap(),
        seed: Some(header_seed(&INSTANCE, block.slot)),
    };
    forged(w, forger, "the light client's `Record` in the instance's name", &[call], &[])
}

// ---------------------------------------------------------------------------------------------
// The tests
// ---------------------------------------------------------------------------------------------

fn require_dev_mode() {
    assert_eq!(std::env::var("RISC0_DEV_MODE").as_deref(), Ok("1"), "run these tests with RISC0_DEV_MODE=1");
}

/// Every forged transaction of this file, each made on [`world`] with everything frozen.
fn every_forgery(w: &mut World, forger: &PrivateAccount) -> Vec<Forged> {
    let (freeze, cap) = (lift_the_freeze(w), raise_the_cap(w));
    let sunset = BridgeMessage::Sunset { config_id: w.cid_a };
    let block = forged_block(w, BEYOND_THE_TREE);
    vec![
        forged_mint(w, forger, 1_000_000 * ETHER),
        forged_burn(w, forger, &note(0xb1, DENOMINATIONS[2])),
        forged_transfer(w, forger, 10 * ETHER),
        forged_root(w, forger),
        forged_role(w, forger, "`Freeze` until 0 in the freeze authority's name", FREEZE_SEED, &freeze),
        forged_role(w, forger, "`SetCap` in the admin's name", ADMIN_SEED, &cap),
        forged_role(w, forger, "`Sunset` in the freeze authority's name", FREEZE_SEED, &sunset),
        forged_record(w, forger, &block),
    ]
}

/// What each forged call does while the freeze authority has every mint and burn of the configuration frozen: LEZ applies
/// all of them, and neither the freezes, nor the caps, nor a holder's signature is in the way.
#[test]
fn an_unsound_check_lets_a_forger_past_freezes_caps_and_signatures() {
    require_dev_mode();
    let (mut w, forger) = world();
    freeze_everything(&mut w);
    let (cid, va) = (w.cid_a, w.vault_a.address);
    let mut rows: Vec<(String, String, Vec<String>)> = Vec::new();

    // The freeze holds what is honest.
    let honest = w.vault_a.witness(&w.vector.clone(), 5);
    refused(&w.claim("Claim while mints are frozen", &cid, 5, &va, honest), code::FROZEN);
    refused(&burn_by_holder(&mut w, "Burn 1 ETH while burns are frozen", &note(0xb0, ETHER)), code::FROZEN);

    let forgeries = every_forgery(&mut w, &forger);
    let frozen = w.chain.state.clone();
    for f in &forgeries {
        w.chain.state = frozen.clone();
        let before = (gate(&w), holds(&w, HOLDER), holds(&w, THIEF));
        assert_eq!(settle(&mut w, &f.tx), Ok(None), "{}", f.what);
        let after = (gate(&w), holds(&w, HOLDER), holds(&w, THIEF));
        let effect = match f.what {
            "`Mint` in a nullifier's name" => {
                assert_eq!(after, (before.0, before.1, 1_000_000 * ETHER), "minted, the gate untouched");
                assert!(w.nullifier(&cid, &va, &[0xaa; 32]).is_none(), "no deposit was spent for it");
                "1,000,000 ETH minted to the forger, no deposit spent, mints still frozen and the bucket unmoved"
                    .to_string()
            }
            "`Burn` record in the token's name" => {
                assert!(burnt(&w, &note(0xb1, DENOMINATIONS[2])), "the record is there");
                assert_eq!(after, before, "no holder paid for it, the gate untouched");
                "a burn record of 10 ETH that no holder paid for, burns still frozen and the bucket unmoved".into()
            }
            "`Transfer` in a holder's name" => {
                assert_eq!(after, (before.0, 0, 10 * ETHER), "the holder's 10 ETH are the forger's");
                "the honest holder's 10 ETH, held publicly, moved to the forger".into()
            }
            "`WriteRoot` in the configuration's name" => {
                assert_eq!(w.root_state(&cid, 1).map(|r| r.root), Some(forged_tree().1.root(1)));
                "a deposit root of the forger's choosing at `root(cid, 1)`".into()
            }
            "`Freeze` until 0 in the freeze authority's name" => {
                assert_eq!((after.0.mints_until, after.0.burns_until), (0, 0), "both freezes are gone");
                "both freezes lifted".into()
            }
            "`SetCap` in the admin's name" => {
                assert_ne!(after.0, before.0, "the global mint bucket is another one");
                "the global mint cap raised a thousandfold".into()
            }
            "`Sunset` in the freeze authority's name" => {
                assert!(sunset(&w));
                "the configuration's one-way sunset".into()
            }
            "the light client's `Record` in the instance's name" => {
                let block = forged_block(&w, BEYOND_THE_TREE);
                let state = w.chain.actor_state(header_actor(ferrata_account(), &INSTANCE, block.slot));
                assert!(!state.is_empty(), "the record is there");
                "a record of an Ethereum block that never was".into()
            }
            other => panic!("no expectation for {other}"),
        };
        rows.push((f.what.to_string(), effect, collected(&w, &private_bytes(&f.tx))));
    }

    // From the forged record anyone's plain `ImportRoot` follows, with a count the vault's tree can never reach.
    let block = forged_block(&w, BEYOND_THE_TREE);
    let index = w.blocks.len();
    w.blocks.push(block);
    let root = forged_tree().1.root(1);
    ok(&w.import("ImportRoot of the forged record", &cid, index, root, BEYOND_THE_TREE, &va));
    assert_eq!(w.root_state(&cid, BEYOND_THE_TREE).map(|r| r.root), Some(root));
    let import = w.txs.last().unwrap().1.clone();
    rows.push((
        "then `ImportRoot` under that record, a plain call by anyone".into(),
        format!("the forged root with a count of {BEYOND_THE_TREE}, 2^33"),
        collected(&w, &import),
    ));

    let collects: Vec<Vec<&str>> = rows.iter().map(|r| r.2.iter().map(String::as_str).collect()).collect();
    assert_eq!(
        collects,
        [
            vec![],
            vec!["Burn of 10 ETH at tag b1b1b1b1"],
            vec![],
            vec![],
            vec![],
            vec![],
            vec!["Sunset"],
            vec![],
            vec!["ImportRoot with count 8589934592"],
        ],
        "what Ethereum learns: the forged burn, the sunset and the count, as if they were honest"
    );

    // A claim under the forged root is an ordinary claim: the gate stops it while a freeze stands, and only that.
    let (mut w, forger) = world();
    let f = forged_root(&mut w, &forger);
    assert_eq!(settle(&mut w, &f.tx), Ok(None));
    let (deposit, vault) = forged_tree();
    let bucket = gate(&w);
    ok(&w.claim("Claim under the forged root", &cid, 1, &va, vault.witness(&deposit, 1)));
    assert_eq!(holds(&w, THIEF), DENOMINATIONS[2]);
    assert_ne!(gate(&w), bucket, "through the bucket, unlike a forged `Mint`");
    rows.push((
        "then `Claim` under the root of `WriteRoot`, a plain call by anyone (nothing frozen)".into(),
        "10 ETH minted for a deposit that never was, within the mint caps".into(),
        collected(&w, &w.txs.last().unwrap().1.clone()),
    ));
    write_results(&rows);
}

/// The runbook's LEZ side (`docs/security/lez-receipt-unsound.md` §3 and §4): after the freeze authority's `Sunset` no root is
/// imported; a deposit imported before it is claimed as ever; a holder's burn, public or private, is recorded and the
/// checkpoint reads it; a freeze only delays them.
#[test]
fn every_honest_position_on_lez_outlasts_the_runbook() {
    require_dev_mode();
    let (mut w, _) = world();
    let (program, cid, va) = (w.program, w.cid_a, w.vault_a.address);

    // Held privately: 1 ETH, from the private claim of leaf 5.
    let keys = private_keys(w.private_seed);
    let holding = HolderState { holdings: vec![Holding { config_id: cid, token: ETH, amount: ETHER }], pending: None };
    let saver = w.chain.add_private_account(w.private_seed, 1_000_000_000_000);
    let own = own_actor(program, saver.id());
    let deposit = w.private_deposit.clone();
    let claim = borsh::to_vec(&w.claim_privately(&cid, 8, w.vault_a.witness(&deposit, 8))).unwrap();
    let publics = w.private_claim_actors(&cid, 8, &va, &deposit);
    let run = w.chain.prove_and_settle_private(&saver, own, claim, publics, &catalog(), RESERVE, w.time);
    assert_eq!(run.expect("the private claim settles").charge.revert, None);
    let account =
        private_post_state(&w.chain, &keys, &saver.account, RESERVE, &holding).expect("1 ETH, held privately");
    let mut saver = PrivateAccount { keys: private_keys(w.private_seed), account };
    let private_burn = note(0xb3, ETHER);
    let burn_privately = |w: &mut World, saver: &PrivateAccount| {
        let message = borsh::to_vec(&BridgeMessage::burn(cid, &private_burn)).unwrap();
        let publics = w.burn_actors(own, &cid, &private_burn)[1..].to_vec();
        w.chain.prove_and_settle_private(saver, own, message, publics, &catalog(), RESERVE, w.time)
    };
    // Its burn, proven before the freeze and on its way when the freeze comes.
    let now = (w.chain.state.clone(), w.chain.block_id);
    let on_its_way = burn_privately(&mut w, &saver).expect("the burn settles while nothing is frozen").tx;
    (w.chain.state, w.chain.block_id) = now;

    freeze_everything(&mut w);
    ok(&w.role("Sunset", FREEZE_SEED, &BridgeMessage::Sunset { config_id: cid }, config_actor(program, &cid)));
    assert!(sunset(&w));

    // Imported before the sunset, not yet claimed: held by the freeze, not lost. Burns wait too.
    let witness = w.vault_a.witness(&w.vector.clone(), 5);
    let dest = AccountId::new(witness.dest);
    let before = w.balance(dest, &cid);
    refused(&w.claim("Claim while frozen", &cid, 5, &va, witness.clone()), code::FROZEN);
    let burn = note(0xb2, 10 * ETHER);
    refused(&burn_by_holder(&mut w, "Burn while frozen", &burn), code::FROZEN);
    assert_eq!(holds(&w, HOLDER), 10 * ETHER, "a refused burn costs the holder nothing");
    let frozen = format!("code {}", code::FROZEN);
    let revert = settle(&mut w, &on_its_way).expect("LEZ takes the proven burn").expect("its public part is refused");
    assert!(revert.contains(&frozen), "{revert}");
    assert!(!burnt(&w, &private_burn));
    saver.account = private_post_state(&w.chain, &keys, &saver.account, RESERVE, &holding)
        .expect("only its fee is gone, not the 1 ETH");
    let refusal = burn_privately(&mut w, &saver).err().expect("a wallet that asks now learns it before it pays");
    assert!(refusal.contains(&frozen), "{refusal}");

    // The freeze lapses after a day of attested time.
    let later = w.finalize(w.blocks[2].time_ms() / 1000 + 86_400 + 3_600);
    ok(&w.tick("Tick the configuration", &cid, None, later));
    ok(&w.tick("Tick ETH", &cid, Some(ETH), later));
    let n = w.vault_a.leaves.len() as u64;
    let root = w.vault_a.root(n);
    refused(&w.import("ImportRoot after the sunset", &cid, 1, root, n, &va), code::FROZEN);
    ok(&w.claim("Claim after the sunset", &cid, 5, &va, witness));
    assert!(w.balance(dest, &cid) > before, "the imported deposit is minted");
    ok(&burn_by_holder(&mut w, "Burn after the sunset", &burn));
    assert!(burnt(&w, &burn));
    assert_eq!(holds(&w, HOLDER), 0);
    let burnt_tx = w.txs.last().unwrap().1.clone();
    assert_eq!(collected(&w, &burnt_tx), ["Burn of 10 ETH at tag b2b2b2b2"], "the next checkpoint carries it");
    let run = burn_privately(&mut w, &saver).expect("the private burn settles");
    assert_eq!(run.charge.revert, None);
    assert!(burnt(&w, &private_burn));
    assert_eq!(collected(&w, &private_bytes(&run.tx)), ["Burn of 1 ETH at tag b3b3b3b3"], "and the private one");
}

/// The same transactions where receipts are really checked: LEZ refuses each by its proof, and nothing changes.
#[test]
fn a_sound_check_refuses_every_one_of_them() {
    require_dev_mode();
    let (mut w, forger) = world();
    freeze_everything(&mut w);
    let forgeries = every_forgery(&mut w, &forger);
    let honest_shape =
        w.chain.state.get_proof_for_commitment(&lee_core::Commitment::new(&forger.id(), &forger.account));
    assert!(honest_shape.is_some(), "the forger's note is unspent, so only the proof can refuse");
    let path = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("forged-transactions.bin");
    let bytes: Vec<Vec<u8>> = forgeries.iter().map(|f| private_bytes(&f.tx)).collect();
    fs::write(&path, borsh::to_vec(&bytes).unwrap()).unwrap();
    let child = Command::new(std::env::current_exe().unwrap())
        .args(["--ignored", "--exact", "--nocapture", "settles_the_forged_transactions_without_dev_mode"])
        .env_remove("RISC0_DEV_MODE")
        .env(FORGED, &path)
        .output()
        .expect("the test binary runs itself");
    let said = format!("{}{}", String::from_utf8_lossy(&child.stdout), String::from_utf8_lossy(&child.stderr));
    assert!(child.status.success(), "{said}");
    assert!(said.contains(&format!("refused by their proofs: {} of {}", bytes.len(), bytes.len())), "{said}");
}

#[test]
#[ignore = "run by a_sound_check_refuses_every_one_of_them, in a process without development mode"]
fn settles_the_forged_transactions_without_dev_mode() {
    let Some(path) = std::env::var_os(FORGED) else { return };
    assert!(std::env::var_os("RISC0_DEV_MODE").is_none());
    let forged: Vec<Vec<u8>> = borsh::from_slice(&fs::read(path).unwrap()).unwrap();
    let (mut w, _) = world();
    freeze_everything(&mut w);
    let mut refused = 0;
    for bytes in &forged {
        let LeeTransaction::PrivacyPreserving(tx) = borsh::from_slice(bytes).unwrap() else { panic!("a private one") };
        let answer = settle(&mut w, &tx);
        let error = answer.expect_err("LEZ refuses the transaction");
        assert!(error.contains("Invalid privacy preserving execution circuit proof"), "{error}");
        refused += 1;
    }
    assert_eq!((holds(&w, HOLDER), holds(&w, THIEF), sunset(&w)), (10 * ETHER, 0, false));
    println!("refused by their proofs: {refused} of {}", forged.len());
}

fn write_results(rows: &[(String, String, Vec<String>)]) {
    let table: String = rows
        .iter()
        .map(|(what, effect, collected)| {
            let collected = if collected.is_empty() { "nothing".to_string() } else { collected.join(", ") };
            format!("| {what} | {effect} | {collected} |\n")
        })
        .collect();
    fs::write(
        harness::results_dir().join("receipt-unsound.md"),
        format!(
            "# If LEZ accepts a forged receipt: what it does to the bridge on LEZ (`harness/tests/receipt_unsound.rs`)\n\n\
             LEZ {}; bridge program image `{}`.\n\n\
             RISC Zero's development mode stands in for the unsound check: LEZ accepts a receipt that proves nothing. Without\n\
             it LEZ refuses every one of the forged transactions by its proof (`a_sound_check_refuses_every_one_of_them`).\n\
             Every forged call below is applied while the freeze authority has all mints and burns of the configuration\n\
             frozen.\n\n\
             | the forged journal's call | what it does | what the checkpoint collects |\n|---|---|---|\n{table}",
            harness::LEZ_TAG,
            hex::encode(harness::bridge::bridge_image_id()),
        ),
    )
    .unwrap();
}
