//! [`differential`] (checkpoint-core's v0.4.0 parser against LEZ v0.4.0's own decoder) over real LEZ v0.4.0 blocks and
//! one-byte changes, truncations and an extension of each:
//! - the four-key zone's 107 blocks (checkpoint-core's `tests/data/zone-v040-four-keys-1/blocks.hex`, inscribed by a
//!   v0.4.0 sequencer on Logos Blockchain 0.4.0-rc.2);
//! - the 169 blocks of a sequencer-attest run on v0.4.0 (`tests/data/sequencer-attest-v040-1/blocks.borsh`: the
//!   `e2e/runs/ci-sequencer-attest-v040/records/blocks.borsh` of 6a539b7f, as the sequencer served them, kept here
//!   because that run's directory has since been replaced by a later run), among them a block with the run's private
//!   attestation (`attest-transaction.borsh`, as it was sent).
//!
//! In each block of at most 16 KiB every byte is changed twice (xor 0x01 and xor 0xff); in a larger one (a private
//! transaction's proof is some 223 KB) every byte of its first and last 8 KiB (the header, the private transaction's
//! message, the proof's end, the trailing transactions, the receipts and the status) and 2,000 bytes between, chosen by
//! a fixed xorshift. Run with `cargo test --release` (debug builds are slow over the large blocks).

use fidelity_lez_0_4_0::{differential, Outcome};

fn four_key_blocks() -> Vec<Vec<u8>> {
    include_str!("../../crates/checkpoint-core/tests/data/zone-v040-four-keys-1/blocks.hex")
        .lines()
        .map(|l| hex::decode(l.trim()).expect("hex"))
        .collect()
}

fn attest_run_blocks() -> Vec<Vec<u8>> {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/sequencer-attest-v040-1/blocks.borsh");
    let data = std::fs::read(path).expect("the sequencer-attest run's blocks");
    let blocks: Vec<common::block::Block> = borsh::from_slice(&data).expect("the run's blocks decode");
    let out: Vec<Vec<u8>> = blocks.iter().map(|b| borsh::to_vec(b).expect("re-encodes")).collect();
    // borsh is canonical: the blocks, re-encoded one by one, are the file's bytes.
    let mut again = u32::try_from(out.len()).unwrap().to_le_bytes().to_vec();
    out.iter().for_each(|b| again.extend_from_slice(b));
    assert!(again == data, "the run's blocks re-encode to the file's bytes");
    out
}

fn corpus() -> Vec<(String, Vec<u8>)> {
    let mut all: Vec<(String, Vec<u8>)> =
        four_key_blocks().into_iter().enumerate().map(|(i, b)| (format!("four-key block {}", i + 1), b)).collect();
    all.extend(attest_run_blocks().into_iter().enumerate().map(|(i, b)| (format!("attest-run block #{i}"), b)));
    all
}

fn private_transactions(block: &[u8]) -> usize {
    let block: common::block::Block = borsh::from_slice(block).unwrap();
    block
        .body
        .transactions
        .iter()
        .filter(|tx| matches!(tx, common::transaction::LeeTransaction::PrivacyPreserving(_)))
        .count()
}

#[test]
fn every_real_v040_block_reads_the_same_in_both() {
    let corpus = corpus();
    assert_eq!(corpus.len(), 107 + 169);
    for (name, block) in &corpus {
        assert_eq!(differential(block), Ok(Outcome::BothAccept), "{name}");
    }
    let private: usize = corpus.iter().map(|(_, b)| private_transactions(b)).sum();
    assert!(private >= 1, "the corpus holds a privacy-preserving transaction");
    println!(
        "{} real v0.4.0 blocks read the same by both, {private} privacy-preserving transactions among them",
        corpus.len()
    );
}

/// The positions changed in a block of `n` bytes (module documentation).
fn positions(n: usize, seed: u64) -> Vec<usize> {
    const WHOLE: usize = 16 * 1024;
    const EDGE: usize = 8 * 1024;
    if n <= WHOLE {
        return (0..n).collect();
    }
    let mut p: Vec<usize> = (0..EDGE).chain(n - EDGE..n).collect();
    let mut x = seed | 1;
    for _ in 0..2_000 {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        p.push(EDGE + (x % (n - 2 * EDGE) as u64) as usize);
    }
    p
}

/// The outcomes of many inputs, and those that broke a property.
#[derive(Default)]
struct Tally {
    both: usize,
    refused: usize,
    unmatched: usize,
    calls: usize,
    failures: Vec<String>,
}

impl Tally {
    fn run(&mut self, name: &str, what: &str, data: &[u8]) {
        self.calls += 1;
        match differential(data) {
            Ok(Outcome::BothAccept) => self.both += 1,
            Ok(Outcome::BothRefuse) => self.refused += 1,
            Ok(Outcome::ReceiptsUnmatched) => self.unmatched += 1,
            Err(e) => self.failures.push(format!("{name}, {what}: {e}")),
        }
    }

    /// One-byte changes, truncations and an extension of `block` (module documentation).
    fn sweep(&mut self, k: usize, name: &str, block: &[u8]) {
        let n = block.len();
        let mut b = block.to_vec();
        for at in positions(n, 0x9e37_79b9_7f4a_7c15 ^ k as u64) {
            for flip in [0x01u8, 0xff] {
                b[at] ^= flip;
                self.run(name, &format!("byte {at} xor {flip:#04x}"), &b);
                b[at] ^= flip;
            }
        }
        let cuts: Vec<usize> = if n <= 16 * 1024 { (0..n).collect() } else { positions(n, k as u64 + 7) };
        for cut in cuts {
            self.run(name, &format!("cut to {cut} bytes"), &block[..cut]);
        }
        let mut longer = block.to_vec();
        longer.push(0);
        self.run(name, "a byte appended", &longer);
    }

    fn report(&self, what: &str) {
        println!(
            "{what}: {} changed inputs: {} read the same by both, {} refused by both, {} with receipts not numbering \
             the user transactions (decoded by LEZ, refused by the parser, documented)",
            self.calls, self.both, self.refused, self.unmatched
        );
        assert!(
            self.failures.is_empty(),
            "{} of {} differ:\n{}",
            self.failures.len(),
            self.calls,
            self.failures[..self.failures.len().min(20)].join("\n")
        );
        assert!(self.both > 0 && self.refused > 0, "the changes reach both outcomes");
    }
}

#[test]
fn one_byte_changes_truncations_and_an_extension_read_the_same_in_both_or_are_refused_by_both() {
    let mut tally = Tally::default();
    for (k, (name, block)) in corpus().iter().enumerate() {
        tally.sweep(k, name, block);
    }
    tally.report("the real blocks");
}

/// Shapes of a private transaction that the real blocks lack, made from the run's private attestation with LEZ's own
/// types and encoded by LEZ's encoder (proofs and signatures are not checked by either decoder, so each is a block both
/// must read): a clear publication, a declared public payer in place of the in-proof fee, public promotions and private
/// signers, an actor without authority and an authorized account, a grant and a PDA seed on a boundary delivery, a
/// public root, admission evidence, a refund address and a tip, and a fee fallback (the real one has none). Each reads
/// the same by both, and so does each of its one-byte changes, truncations and extension.
#[test]
fn private_transaction_shapes_absent_from_the_real_blocks_read_the_same_in_both() {
    use common::block::Block;
    use common::transaction::LeeTransaction;
    use lee::{FeeDeclaration, PrivacyPreservingTransaction, PublicAccountEvidence};
    use lee_core::{
        account::Actor,
        execution_state::{Authority, BoundaryStep},
        program::{MessageEnvelope, PdaSeed, Publication},
        FeeFallback, RootCall,
    };

    let with_private = attest_run_blocks().into_iter().find(|b| private_transactions(b) > 0).expect("the attestation");
    let block: Block = borsh::from_slice(&with_private).unwrap();
    let (at, tx) = block
        .body
        .transactions
        .iter()
        .enumerate()
        .find_map(|(i, t)| match t {
            LeeTransaction::PrivacyPreserving(p) => Some((i, p.clone())),
            LeeTransaction::Public(_) => None,
        })
        .unwrap();
    let sent = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/data/sequencer-attest-v040-1/attest-transaction.borsh"
    ))
    .expect("the attestation as the run sent it");
    let as_lee = borsh::to_vec(&LeeTransaction::PrivacyPreserving(tx.clone())).unwrap();
    println!(
        "the real private transaction: the run's attestation as sent (attest-transaction.borsh): {}; \
         its in-proof fee has a fallback: {:?}; {} boundary steps, public root: {}",
        sent == as_lee || sent == borsh::to_vec(&tx).unwrap(),
        tx.message.execution.proven_fee.as_ref().map(|f| f.fallback.is_some()),
        tx.message.execution.boundary.len(),
        tx.message.execution.public_root.is_some()
    );
    let delivery_to = tx
        .message
        .execution
        .boundary
        .iter()
        .find_map(|step| match step {
            BoundaryStep::PrivateToPublic(d) => Some(d.envelope.to),
            _ => None,
        })
        .expect("the fee's delivery");
    let other = Actor::new(delivery_to.program_account_id, delivery_to.account_id);
    let shape = |f: &dyn Fn(&mut PrivacyPreservingTransaction)| {
        let mut t = tx.clone();
        f(&mut t);
        t
    };
    let shapes: Vec<(&str, PrivacyPreservingTransaction)> = vec![
        (
            "a clear publication",
            shape(&|t| {
                t.message.execution.async_messages.push(Publication::Clear(MessageEnvelope {
                    from: other,
                    to: delivery_to,
                    message: vec![1, 2, 3],
                }))
            }),
        ),
        (
            "a declared public payer",
            shape(&|t| {
                t.message.execution.proven_fee = None;
                t.message.fee = Some(FeeDeclaration::new(delivery_to.account_id, 500_000, 7, 1_000_000_000_000));
            }),
        ),
        (
            "promotions and private signers",
            shape(&|t| {
                t.message.public_context.promotions.extend([1, 4]);
                t.message.public_context.private_signers.insert(other);
            }),
        ),
        (
            "an actor without authority, an authorized account",
            shape(&|t| {
                t.message.public_context.actors.insert(other, Authority::None);
                t.message.public_context.authorized_accounts.insert(other.account_id);
            }),
        ),
        (
            "a grant and a PDA seed on a delivery",
            shape(&|t| {
                for step in &mut t.message.execution.boundary {
                    if let BoundaryStep::PrivateToPublic(d) = step {
                        d.grants.insert(other);
                        d.pda_seeds.insert(PdaSeed::new([9; 32]));
                    }
                }
            }),
        ),
        (
            "a public root",
            shape(&|t| t.message.execution.public_root = Some(RootCall { to: other, message: vec![5, 6] })),
        ),
        (
            "admission evidence",
            shape(&|t| {
                t.message
                    .admission_evidence
                    .push(PublicAccountEvidence::Pda { program: other.program_account_id, seed: PdaSeed::new([3; 32]) })
            }),
        ),
        (
            "a refund address and a tip",
            shape(&|t| {
                let fee = t.message.execution.proven_fee.as_mut().expect("an in-proof fee");
                fee.refund_to = Some(other.account_id);
                fee.tip = 11;
            }),
        ),
        (
            "a fee fallback",
            shape(&|t| {
                // FeeFallback's fields are private to LEZ: made by LEZ's own decoder from its layout (nullifier, root,
                // commitment, ciphertext, then the boundary it replays: the fee's delivery alone).
                let delivery = t
                    .message
                    .execution
                    .boundary
                    .iter()
                    .find(|step| matches!(step, BoundaryStep::PrivateToPublic(_)))
                    .cloned()
                    .expect("the fee's delivery");
                let mut raw: Vec<u8> = [[1u8; 32], [2; 32], [3; 32]].concat();
                raw.extend(borsh::to_vec(&vec![7u8; 40]).unwrap());
                raw.extend(borsh::to_vec(&vec![delivery, BoundaryStep::EndPublicSubtree]).unwrap());
                let fallback: FeeFallback = borsh::from_slice(&raw).expect("a fee fallback, by LEZ's decoder");
                t.message.execution.proven_fee.as_mut().expect("an in-proof fee").fallback = Some(fallback);
            }),
        ),
    ];
    let mut tally = Tally::default();
    for (k, (name, t)) in shapes.into_iter().enumerate() {
        assert_ne!(borsh::to_vec(&t).unwrap(), borsh::to_vec(&tx).unwrap(), "{name}: a change");
        let mut b = block.clone();
        b.body.transactions[at] = LeeTransaction::PrivacyPreserving(t);
        let bytes = borsh::to_vec(&b).unwrap();
        assert_eq!(differential(&bytes), Ok(Outcome::BothAccept), "{name}");
        tally.sweep(k, name, &bytes);
    }
    tally.report("the synthetic shapes");
}

/// The one documented difference: LEZ decodes a block whose receipts do not number its user transactions, the parser
/// refuses it. Here the block with the private attestation, one receipt short and one too many.
#[test]
fn receipts_not_numbering_the_user_transactions_are_the_one_documented_difference() {
    let with_private = attest_run_blocks().into_iter().find(|b| private_transactions(b) > 0).expect("the attestation");
    let block: common::block::Block = borsh::from_slice(&with_private).unwrap();
    assert!(!block.body.receipts.is_empty(), "it has a receipt");
    let mut short = block.clone();
    short.body.receipts.pop();
    let mut long = block;
    long.body.receipts.push(long.body.receipts[0]);
    for (what, b) in [("a receipt short", short), ("a receipt too many", long)] {
        let bytes = borsh::to_vec(&b).unwrap();
        assert_eq!(differential(&bytes), Ok(Outcome::ReceiptsUnmatched), "{what}");
    }
}
