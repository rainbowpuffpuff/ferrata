//! [`differential`] (checkpoint-core's v0.4.0 parser against LEZ v0.4.1's own decoder) over real LEZ v0.4.0 blocks and
//! one-byte changes, truncations and an extension of each — the same corpora and the same properties as
//! checkpoint/fidelity-lez-0-4-0's `tests/differential.rs`, whose module documentation spells them out. What this run
//! says is that v0.4.1's decoder (borsh, `common::block::Block` at LEZ v0.4.1, zone-sdk v0.2.1) reads v0.4.0's blocks
//! exactly as the parser does: LEZ v0.4.1 changes none of the block or transaction encoding (this crate's lib doc),
//! so the parser a v0.4.1 zone needs is the v0.4.0 one. No v0.4.1 zone has run yet; once one does, its own blocks
//! belong here beside these (and the synthetic private-transaction shapes stay covered by the 0-4-0 crate, which
//! builds them with LEZ's own types).
//!
//! In each block of at most 16 KiB every byte is changed twice (xor 0x01 and xor 0xff); in a larger one every byte of
//! its first and last 8 KiB and 2,000 bytes between, chosen by a fixed xorshift. Run with
//! `CARGO_TARGET_DIR=../target cargo test --release` (debug builds are slow over the large blocks).

use fidelity_lez_0_4_1::{differential, Outcome};

fn four_key_blocks() -> Vec<Vec<u8>> {
    include_str!("../../../crates/checkpoint-core/tests/data/zone-v040-four-keys-1/blocks.hex")
        .lines()
        .map(|l| hex::decode(l.trim()).expect("hex"))
        .collect()
}

fn attest_run_blocks() -> Vec<Vec<u8>> {
    let path =
        concat!(env!("CARGO_MANIFEST_DIR"), "/../fidelity-lez-0-4-0/tests/data/sequencer-attest-v040-1/blocks.borsh");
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
    all.extend(
        attest_run_blocks().into_iter().enumerate().map(|(i, b)| (format!("attest-run block #{i}"), b)).collect(),
    );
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
