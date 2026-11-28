//! Segment guest for a LEZ v0.4.0 zone (`segment_lez040`): ../../guests/segment with checkpoint-core's LEZ v0.4.0
//! build (`lez_0_4_0::rule::run_segment`: every block parsed and hashed in v0.4.0's layout). Proves `startState →
//! endState` over a bounded run of LEZ blocks (hashing, linking, extraction; no support check). Its journal is only
//! accepted by the v0.4.0 checkpoint guests (`checkpoint_lez040`, `checkpoint_b_lez040`), which verify it with
//! `env::verify` under this guest's image id (composition).
#![no_main]

use checkpoint_core::input::SegmentInput;
use checkpoint_core::lez_0_4_0::rule::run_segment;
use risc0_zkvm::guest::env;

risc0_zkvm::guest::entry!(main);

fn read_input() -> Vec<u8> {
    let mut len = [0u8; 4];
    env::read_slice(&mut len);
    let mut bytes = vec![0u8; u32::from_le_bytes(len) as usize];
    env::read_slice(&mut bytes);
    bytes
}

fn main() {
    let bytes = read_input();
    let input = SegmentInput::decode(&bytes).unwrap_or_else(|e| panic!("segment input: {e:?}"));
    let (journal, _) = run_segment(&input).unwrap_or_else(|e| panic!("segment refused: {e:?}"));
    env::commit_slice(&journal.encode());
}
