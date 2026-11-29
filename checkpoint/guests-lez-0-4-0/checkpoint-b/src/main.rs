//! Rule (B) checkpoint guest for a LEZ v0.4.0 zone (`checkpoint_b_lez040`): ../../guests/checkpoint-b with
//! checkpoint-core's LEZ v0.4.0 build (`lez_0_4_0::rule::run_checkpoint_b`: LEZ blocks in v0.4.0's layout, Mantle
//! transactions of Logos Blockchain 0.4.0-rc.2 carrying the zone's fork digest). Rule (B) (SPEC-v3 D7, D13): runs
//! `run_checkpoint_b` and commits the 576-byte journal: rule (A)'s 17 words with `echoNonce` = 0, then word 17, the
//! checkpoint-fee recipient the input ends with (`checkpoint_core::lez_0_4_0::prover`, internal review F-1; a zero one
//! is refused); a vault in mode (B) for a v0.4.0 zone (`FerrataVaultV040`) pins this guest's image id. When the input
//! continues from segments, each segment's journal is verified as a receipt of the v0.4.0 segment guest,
//! `segment_lez040` (`env::verify`), before the rule checks that they chain to the parent state.
#![no_main]

use checkpoint_core::input::CheckpointInputB;
use checkpoint_core::lez_0_4_0::prover;
use checkpoint_core::lez_0_4_0::rule::run_checkpoint_b;
use risc0_zkvm::guest::env;
use risc0_zkvm::sha::Digest;

risc0_zkvm::guest::entry!(main);

/// The v0.4.0 segment guest's image id, fixed when this guest is built (methods-lez-0-4-0/build.rs), as eight
/// comma-separated u32 words.
const SEGMENT_ID: &str = env!("FERRATA_SEGMENT_ID");

fn segment_id() -> Digest {
    let mut words = [0u32; 8];
    for (w, s) in words.iter_mut().zip(SEGMENT_ID.split(',')) {
        *w = s.parse().expect("segment image id");
    }
    Digest::new(words)
}

fn read_input() -> Vec<u8> {
    let mut len = [0u8; 4];
    env::read_slice(&mut len);
    let mut bytes = vec![0u8; u32::from_le_bytes(len) as usize];
    env::read_slice(&mut bytes);
    bytes
}

fn main() {
    let bytes = read_input();
    let (rule_input, fee_recipient) = prover::split(&bytes).unwrap_or_else(|e| panic!("checkpoint prover: {e:?}"));
    let input = CheckpointInputB::decode(rule_input).unwrap_or_else(|e| panic!("checkpoint input: {e:?}"));
    if !input.segments.is_empty() {
        let id = segment_id();
        for segment in &input.segments {
            env::verify(id, &segment.encode()).expect("segment receipt");
        }
    }
    let outcome = run_checkpoint_b(&input).unwrap_or_else(|e| panic!("checkpoint refused: {e:?}"));
    env::commit_slice(&prover::journal(&outcome.journal, &fee_recipient));
}
