//! [`differential`] (checkpoint-core's v0.4.0 parser against LEZ v0.4.0's own decoder) over real LEZ v0.4.0 blocks and
//! one-byte changes, truncations and an extension of each:
//! - the four-key zone's 107 blocks (checkpoint-core's `tests/data/zone-v040-four-keys-1/blocks.hex`, inscribed by a
//!   v0.4.0 sequencer on Logos Blockchain 0.4.0-rc.2);
//! - the 169 blocks of the sequencer-attest run on v0.4.0 (`e2e/runs/ci-sequencer-attest-v040/records/blocks.borsh`,
//!   as the sequencer served them), among them blocks with privacy-preserving transactions (its private attestation).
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
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../../e2e/runs/ci-sequencer-attest-v040/records/blocks.borsh");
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

#[test]
fn one_byte_changes_truncations_and_an_extension_read_the_same_in_both_or_are_refused_by_both() {
    let (mut both, mut refused, mut unmatched, mut calls) = (0usize, 0usize, 0usize, 0usize);
    let mut failures = Vec::new();
    let mut tally = |name: &str, what: String, data: &[u8]| {
        calls += 1;
        match differential(data) {
            Ok(Outcome::BothAccept) => both += 1,
            Ok(Outcome::BothRefuse) => refused += 1,
            Ok(Outcome::ReceiptsUnmatched) => unmatched += 1,
            Err(e) => failures.push(format!("{name}, {what}: {e}")),
        }
    };
    for (k, (name, block)) in corpus().iter().enumerate() {
        let n = block.len();
        let mut b = block.clone();
        for at in positions(n, 0x9e37_79b9_7f4a_7c15 ^ k as u64) {
            for flip in [0x01u8, 0xff] {
                b[at] ^= flip;
                tally(name, format!("byte {at} xor {flip:#04x}"), &b);
                b[at] ^= flip;
            }
        }
        let cuts: Vec<usize> = if n <= 16 * 1024 { (0..n).collect() } else { positions(n, k as u64 + 7) };
        for cut in cuts {
            tally(name, format!("cut to {cut} bytes"), &block[..cut]);
        }
        let mut longer = block.clone();
        longer.push(0);
        tally(name, "a byte appended".into(), &longer);
    }
    println!(
        "{calls} changed inputs: {both} read the same by both, {refused} refused by both, {unmatched} with receipts \
         not numbering the user transactions (decoded by LEZ, refused by the parser, documented)"
    );
    assert!(
        failures.is_empty(),
        "{} of {calls} differ:\n{}",
        failures.len(),
        failures[..failures.len().min(20)].join("\n")
    );
    assert!(both > 0 && refused > 0, "the changes reach both outcomes");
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
