//! The private claims and burns of our run on LEZ's public testnet under LEZ v0.4.1's own proof check, as sent and altered
//! (RFP-022 Security #2 and #3, the LEZ side; feature `lez-041`, on the other tags this file is empty).
//!
//! LEZ asks `PrivacyPreservingTransaction::has_valid_proof` when a private transaction is submitted (its sequencer's
//! `admit`) and makes the same check when it settles one. Here that function runs, from LEZ v0.4.1's source with RISC Zero
//! 3.1.0's verifier, on transactions the public testnet applied, each with its real receipt:
//!
//! - as they were sent: accepted;
//! - with one byte changed anywhere in what the proof covers (the public actors, the calls to them, the nullifiers, the new
//!   notes, the validity window, the fee): refused, or no transaction any more;
//! - with each of those fields replaced by another valid value, the way a middleman would redirect a claim: refused;
//! - with another transaction's receipt, or a byte of its own changed: refused, but for 24 bits of the receipt that RISC
//!   Zero's check never reads: the same proof of the same message, under another transaction hash.
//!
//! What the proof does not cover is the rest of the message: the signers' nonces, a declared fee and the admission evidence.
//! [`what_the_proof_leaves_open_moves_nothing`] settles a claim of the harness with each of them changed: LEZ refuses it, or
//! applies the same claim for a fee that is higher by the added bytes (more evidence).
//!
//! Two transactions are in `tests/data/testnet041/`; `FERRATA_PUBLIC_TXS=DIR` reads more (`borsh(LeeTransaction)`, the bytes
//! the testnet's `getTransaction` answers in base64; a transaction's hash is SHA-256 of all but the first byte).
//! `FERRATA_STRIDE=1` changes every byte, not one in 211. Writes `results/public-transactions.md`.
//!
//! Run: `RISC0_DEV_MODE=1 cargo test -p harness --locked --test lez041_public_txs -- --nocapture` (in `lez/`, after
//! `lez/scripts/lez-select.sh v0.4.1`). Development mode changes nothing for these receipts: it only accepts fake ones.
#![cfg(feature = "lez-041")]

use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};

use fee_core::BlockFeeSummary;
use ferrata_lez_bridge_wire::{nullifier_seed, own_actor, HolderState, Holding};
use harness::{
    bridge::{catalog, private_keys, private_post_state, World, CHAIN_ID, DENOMINATIONS, ETH},
    compat,
    settle::{classify, opening_fee_state, settle_private_transaction, LeeTransaction},
};
use lee::{
    privacy_preserving_transaction::{Message, WitnessSet},
    test_utils::TestSigner,
    AccountId, FeeDeclaration, PrivacyPreservingTransaction, PublicAccountEvidence,
};
use lee_core::{
    account::Nonce,
    execution_state::BoundaryStep,
    program::{PdaSeed, ValidityWindows},
    ProgramImageClaim,
};
use risc0_zkvm::InnerReceipt;
use sha2::{Digest as _, Sha256};

/// The two transactions beside this file, with their hashes on the testnet (`e2e/runs/testnet041-bridge-1/transactions.tsv`,
/// steps I9 and B1).
const COMMITTED: [(&str, &str); 2] = [
    ("claim-22380-2f7790e6.borsh", "2f7790e66234c023be70d8d2dafa5d3e062c8bccd3ae206fd1ba97df7c9d6420"),
    ("burn-22443-89457105.borsh", "89457105a78ab91920e9159362354878b6b554d6bdd931dfdf3ab055598597f0"),
];
const RESERVE: u128 = 100_000_000;
const THREADS: usize = 4;

struct PublicTx {
    name: String,
    /// `borsh(PrivacyPreservingTransaction)`.
    bytes: Vec<u8>,
    tx: PrivacyPreservingTransaction,
}

impl PublicTx {
    fn read(path: &Path) -> Self {
        let raw = fs::read(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
        assert_eq!(raw[0], 1, "{}: a private transaction", path.display());
        let bytes = raw[1..].to_vec();
        let tx: PrivacyPreservingTransaction = borsh::from_slice(&bytes).expect("LEZ v0.4.1 decodes it");
        assert_eq!(borsh::to_vec(&tx).unwrap(), bytes, "one encoding per transaction");
        Self { name: path.file_stem().unwrap().to_string_lossy().into_owned(), bytes, tx }
    }

    fn hash(&self) -> String {
        hex::encode(Sha256::digest(&self.bytes))
    }

    /// How many of its first bytes the proof's journal commits: the public context and the execution.
    fn proven(&self) -> usize {
        let message = &self.tx.message;
        borsh::to_vec(&(&message.public_context, &message.execution)).unwrap().len()
    }

    /// Where its receipt is: the seal, then what comes after it (the recursion program's id, the claim, the hash
    /// function's name, the verifier's parameters, the inclusion proof), and where the index of that inclusion proof is.
    fn receipt(&self) -> (std::ops::Range<usize>, std::ops::Range<usize>, usize) {
        let proof = self.tx.witness_set.proof().clone().into_inner();
        let InnerReceipt::Succinct(receipt) = borsh::from_slice(&proof).unwrap() else { panic!("a succinct receipt") };
        let (start, end) = (self.bytes.len() - proof.len(), self.bytes.len());
        let seal_end = start + 1 + 4 + 4 * receipt.seal.len();
        let siblings = receipt.control_inclusion_proof.digests.len();
        assert_eq!(siblings, 8, "the recursion programs' tree has eight levels");
        (start..seal_end, seal_end..end, end - 32 * siblings - 4 - 4)
    }

    fn with_message(&self, message: Message) -> PrivacyPreservingTransaction {
        PrivacyPreservingTransaction::new(message, self.tx.witness_set.clone())
    }
}

fn data() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data/testnet041")
}

fn committed() -> Vec<PublicTx> {
    COMMITTED.iter().map(|(name, _)| PublicTx::read(&data().join(name))).collect()
}

/// The transactions of `FERRATA_PUBLIC_TXS`, or the two beside this file.
fn all() -> Vec<PublicTx> {
    let Some(dir) = std::env::var_os("FERRATA_PUBLIC_TXS") else { return committed() };
    let mut paths: Vec<_> = fs::read_dir(dir).unwrap().map(|entry| entry.unwrap().path()).collect();
    paths.retain(|path| path.extension().is_some_and(|ext| ext == "borsh"));
    paths.sort();
    paths.iter().map(|path| PublicTx::read(path)).collect()
}

fn stride() -> usize {
    std::env::var("FERRATA_STRIDE").map_or(211, |s| s.parse().expect("FERRATA_STRIDE is a number"))
}

/// What LEZ makes of `tx` with bit 0 of one byte flipped, for every `step`-th byte of `range`.
struct Flipped {
    tried: usize,
    /// The altered bytes are no transaction.
    undecodable: usize,
    refused: usize,
    /// Positions whose change LEZ's check does not see.
    accepted: Vec<usize>,
}

fn flip(tx: &PublicTx, range: std::ops::Range<usize>, step: usize) -> Flipped {
    let positions: Vec<usize> = range.step_by(step).collect();
    let (undecodable, refused) = (AtomicUsize::new(0), AtomicUsize::new(0));
    let accepted = std::sync::Mutex::new(Vec::new());
    std::thread::scope(|scope| {
        for chunk in positions.chunks(positions.len().div_ceil(THREADS)) {
            let (undecodable, refused, accepted) = (&undecodable, &refused, &accepted);
            scope.spawn(move || {
                let mut bytes = tx.bytes.clone();
                for &at in chunk {
                    bytes[at] ^= 1;
                    match borsh::from_slice::<PrivacyPreservingTransaction>(&bytes) {
                        Err(_) => _ = undecodable.fetch_add(1, Ordering::Relaxed),
                        Ok(altered) if !altered.has_valid_proof() => _ = refused.fetch_add(1, Ordering::Relaxed),
                        Ok(_) => accepted.lock().unwrap().push(at),
                    }
                    bytes[at] ^= 1;
                }
            });
        }
    });
    let mut accepted = accepted.into_inner().unwrap();
    accepted.sort_unstable();
    Flipped { tried: positions.len(), undecodable: undecodable.into_inner(), refused: refused.into_inner(), accepted }
}

/// `tx`'s message with one field given another valid value: what a middleman would change to redirect or repeat it.
/// `other`: another private transaction, whose values are valid ones.
fn altered(tx: &PublicTx, other: &PublicTx) -> Vec<(&'static str, Message)> {
    let other = &other.tx.message.execution;
    let mut out = Vec::new();
    let mut with = |what: &'static str, change: &dyn Fn(&mut Message) -> bool| {
        let mut message = tx.tx.message.clone();
        if change(&mut message) {
            assert_ne!(message, tx.tx.message, "{what}: changed");
            out.push((what, message));
        }
    };
    let elsewhere = AccountId::new([0x5a; 32]);
    with("a new note given to another owner (its commitment)", &|m| {
        m.execution.private_actions[0].commitment = other.private_actions[0].commitment;
        true
    });
    with("the ciphertext its owner finds it by", &|m| {
        m.execution.private_actions[0].encrypted_post_state = other.private_actions[0].encrypted_post_state.clone();
        true
    });
    with("the spent note's nullifier", &|m| {
        m.execution.private_actions[0].nullifier = other.private_actions[0].nullifier;
        true
    });
    with("the state root the spent note is under", &|m| {
        m.execution.private_actions[0].root = [0x5a; 32];
        true
    });
    with("a private action left out", &|m| {
        m.execution.private_actions.pop();
        true
    });
    fn first(m: &mut Message) -> Option<&mut lee_core::execution_state::Delivery<lee::Actor>> {
        m.execution.boundary.iter_mut().find_map(|step| match step {
            BoundaryStep::PrivateToPublic(delivery) => Some(delivery),
            _ => None,
        })
    }
    with("the first public call's receiver", &|m| first(m).map(|d| d.envelope.to.account_id = elsewhere).is_some());
    with("the first public call's sender", &|m| first(m).map(|d| d.envelope.from.account_id = elsewhere).is_some());
    with("the first public call's message (its last byte)", &|m| {
        first(m).and_then(|d| d.envelope.message.last_mut()).map(|byte| *byte ^= 1).is_some()
    });
    with("the first public call left out", &|m| {
        let calls = m.execution.boundary.len();
        m.execution.boundary.drain(..2.min(calls));
        calls >= 2
    });
    with("a declared public actor left out", &|m| m.public_context.actors.pop_first().is_some());
    with("the validity window opened", &|m| {
        let open = ValidityWindows::new_unbounded();
        let changed = m.execution.validity != open;
        m.execution.validity = open;
        changed
    });
    with("the program the proof ran", &|m| match m.execution.program_image_claims.first_mut() {
        Some(ProgramImageClaim::Disclosed { image_id, .. }) => {
            image_id[0] ^= 1;
            true
        }
        _ => false,
    });
    with("where the unused fee goes", &|m| {
        m.execution.proven_fee.as_mut().map(|fee| fee.refund_to = Some(elsewhere)).is_some()
    });
    with("the producer's tip", &|m| m.execution.proven_fee.as_mut().map(|fee| fee.tip += 1).is_some());
    with("what stays of the fee if the public part fails", &|m| {
        m.execution.proven_fee.as_mut().and_then(|fee| fee.fallback.take()).is_some()
    });
    out
}

#[test]
fn lez_accepts_them_as_sent_and_refuses_each_one_altered() {
    let pair = committed();
    for (tx, (_, hash)) in pair.iter().zip(COMMITTED) {
        assert_eq!(tx.hash(), hash, "{}", tx.name);
    }
    let step = stride();
    let mut table = String::new();
    for (tx, other) in pair.iter().zip(pair.iter().rev()) {
        assert!(tx.tx.has_valid_proof(), "{}: as sent", tx.name);
        let proven = tx.proven();
        let covered = flip(tx, 0..proven, step);
        assert_eq!(covered.accepted, Vec::<usize>::new(), "{}: bytes the proof does not see", tx.name);
        assert_eq!(covered.undecodable + covered.refused, covered.tried);
        let (seal, rest, index) = tx.receipt();
        let seal = flip(tx, seal, step * 16 + 1);
        assert_eq!(seal.accepted, Vec::<usize>::new(), "{}: the seal", tx.name);
        // Of the index only the eight bits of the tree's levels count: RISC Zero's `MerkleProof::root` shifts the others out.
        let rest = flip(tx, rest, 1);
        assert_eq!(rest.accepted, [index + 1, index + 2, index + 3], "{}: the rest of the receipt", tx.name);
        let mut twin = tx.bytes.clone();
        twin[index + 3] ^= 0x80;
        let twin: PrivacyPreservingTransaction = borsh::from_slice(&twin).unwrap();
        assert!(twin.has_valid_proof() && twin.message == tx.tx.message && twin.hash() != tx.tx.hash());
        let swapped = PrivacyPreservingTransaction::new(tx.tx.message.clone(), other.tx.witness_set.clone());
        assert!(!swapped.has_valid_proof(), "{}: with the other's receipt", tx.name);
        table += &format!(
            "| `{}` | {} | {} | {} | {} | {} | {} | {} |\n",
            tx.name,
            tx.bytes.len(),
            proven,
            covered.tried,
            covered.refused,
            covered.undecodable,
            seal.tried,
            rest.tried,
        );
    }

    let public = all();
    let mut fields: BTreeMap<&str, usize> = BTreeMap::new();
    for (i, tx) in public.iter().enumerate() {
        assert!(tx.tx.has_valid_proof(), "{}: as sent", tx.name);
        assert!(tx.tx.message.nonces.is_empty() && tx.tx.message.fee.is_none(), "{}: no public signer", tx.name);
        let other = &public[(i + 1) % public.len()];
        for (what, message) in altered(tx, other) {
            assert!(!tx.with_message(message).has_valid_proof(), "{}: {what}", tx.name);
            *fields.entry(what).or_default() += 1;
        }
    }
    let mut md = format!(
        "# The public run's private claims and burns under LEZ v0.4.1's proof check\n\n\
         `lez/harness/tests/lez041_public_txs.rs`: `PrivacyPreservingTransaction::has_valid_proof` of LEZ v0.4.1, RISC Zero \
         3.1.0's verifier, on transactions of our run that LEZ's public testnet applied, each with its real receipt. All {} \
         are accepted as they were sent.\n\n\
         ## One byte changed\n\n\
         | Transaction | bytes | of them under the proof | changed, one at a time | refused by the proof check | no \
         transaction any more | bytes of the seal changed, all refused | bytes of the receipt after the seal changed, all but \
         three refused |\n|---|---|---|---|---|---|---|---|\n{table}\n\
         The three are the high bytes of the index in the receipt's inclusion proof (32 bits for a tree of eight levels): \
         RISC Zero's check never reads them. They say nothing about the transaction: with them changed LEZ sees the same \
         proof of the same message, under another hash.\n\n\
         ## One field changed\n\n| Field | transactions, each refused |\n|---|---|\n",
        public.len()
    );
    for (what, n) in &fields {
        md += &format!("| {what} | {n} |\n");
    }
    println!("{md}");
    let dir = harness::results_dir();
    fs::create_dir_all(&dir).unwrap();
    fs::write(dir.join("public-transactions.md"), md).unwrap();
}

/// The nonces, a declared fee, the signatures and the admission evidence are outside the proof, and a private transaction
/// paid inside its proof carries no signature: whoever passes it on can change them. None moves anything: a nonce, a
/// declared fee or a signature of the middleman's own makes LEZ refuse the transaction (the proof names who signs), and
/// more evidence leaves its effect as it was, under another hash and at a fee that grows with its size, out of the reserve
/// the payer proved.
#[test]
fn what_the_proof_leaves_open_moves_nothing() {
    assert_eq!(std::env::var("RISC0_DEV_MODE").as_deref(), Ok("1"), "the harness's own claim has a fake receipt");
    let mut w = World::with_roots();
    let (cid, va, seed) = (w.cid_a, w.vault_a.address, w.private_seed);
    let account = w.chain.add_private_account(seed, 1_000_000_000_000);
    let deposit = w.private_deposit.clone();
    let witness = w.vault_a.witness(&deposit, 8);
    let message = borsh::to_vec(&w.claim_privately(&cid, 8, witness)).unwrap();
    let actors = w.private_claim_actors(&cid, 8, &va, &deposit);
    let before = (w.chain.state.clone(), w.chain.block_id);
    let me = own_actor(w.program, account.id());
    let honest = w
        .chain
        .prove_and_settle_private(&account, me, message, actors.clone(), &catalog(), RESERVE, w.time)
        .expect("the claim")
        .tx;

    // What a settled copy did (the public actors of the claim, the claimed note), and its receipt.
    let claimed =
        HolderState { holdings: vec![Holding { config_id: cid, token: ETH, amount: DENOMINATIONS[1] }], pending: None };
    let payer = w.chain.payer;
    let program = w.program;
    let mut settle = |tx: &PrivacyPreservingTransaction| -> Result<_, String> {
        (w.chain.state, w.chain.block_id) = before.clone();
        let tx = LeeTransaction::PrivacyPreserving(tx.clone());
        let view = classify(&tx)?;
        let opening = opening_fee_state(&w.chain.state);
        let (_, charge) = settle_private_transaction(
            &tx,
            &view,
            &mut w.chain.state,
            &opening,
            w.chain.block_id,
            w.time,
            &mut BlockFeeSummary::default(),
        )?;
        assert_eq!(charge.revert, None);
        let public: Vec<_> = actors.iter().map(|actor| w.chain.actor_state(*actor)).collect();
        let note = private_post_state(&w.chain, &private_keys(seed), &account.account, RESERVE, &claimed);
        Ok(((public, note.expect("the claimed note")), charge.receipt))
    };
    let (did, paid) = settle(&honest).expect("as proven");

    let with = |change: &dyn Fn(&mut Message)| {
        let mut message = honest.message.clone();
        change(&mut message);
        PrivacyPreservingTransaction::new(message, honest.witness_set.clone())
    };
    let nullifier = nullifier_seed(&cid, CHAIN_ID, &va, &deposit.nullifier(CHAIN_ID, &va));
    for (what, program, seed) in [
        ("evidence for the nullifier it writes, as LEZ's wallet adds", program, nullifier),
        ("evidence for an account it never calls", AccountId::new([0x77; 32]), PdaSeed::new([0x5a; 32])),
    ] {
        let other = with(&|m| m.admission_evidence.push(PublicAccountEvidence::Pda { program, seed }));
        assert!(other.has_valid_proof() && other.hash() != honest.hash(), "{what}");
        let (effect, receipt) = settle(&other).expect(what);
        assert_eq!(effect, did, "{what}: the same effect");
        assert_eq!(
            receipt.fee_base - paid.fee_base,
            paid.refund - receipt.refund,
            "{what}: the payer's refund bears it"
        );
        println!(
            "{what}: {} bytes more, a fee of {} instead of {}",
            receipt.gas_stor - paid.gas_stor,
            receipt.fee_base,
            paid.fee_base
        );
    }

    let nonce = with(&|m| _ = m.nonces.insert(payer, Nonce(0)));
    let refusal = settle(&nonce).expect_err("a signer who did not sign");
    println!("a nonce added: {refusal}");
    let fee = with(&|m| m.fee = Some(FeeDeclaration::new(payer, 1_000_000, 0, 1_000_000_000)));
    let refusal = settle(&fee).expect_err("a payer who did not sign");
    println!("a declared fee added: {refusal}");
    let middleman = TestSigner::new(0x4d);
    let mut signed = honest.message.clone();
    signed.nonces.insert(middleman.account_id(), Nonce(0));
    let proof = honest.witness_set.proof().clone();
    let signature = WitnessSet::sign(&signed, proof, &compat::ZONE, &[middleman.signer(Nonce(0))]);
    let refusal = settle(&PrivacyPreservingTransaction::new(signed, signature)).expect_err("a signer the proof lacks");
    println!("the middleman's own signature added: {refusal}");
}
