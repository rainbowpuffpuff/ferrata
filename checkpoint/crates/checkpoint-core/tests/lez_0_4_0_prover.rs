//! F-1 (internal review 2026-11-27): the checkpoint-fee recipient in the LEZ v0.4.0 checkpoint programs' inputs and
//! journals (`src/lez_0_4_0/prover.rs`, what `checkpoint_lez040` and `checkpoint_b_lez040` run).
//!
//! - The input is the rule's input followed by the 20-byte prover; the journal is the rule's 17 words followed by the
//!   prover's word. A zero, a missing or a badly padded prover is refused.
//! - Over the v0.4.0 round trip's recorded checkpoint input (`e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.input`,
//!   built before F-1): the rule still accepts it and gives the recorded 17-word journal, and the post-F-1 input (that
//!   input and a prover) gives the recorded journal followed by the prover's word, as the post-F-1 proof's journal
//!   (`e2e/runs/zone-bridge-v040-f1/`) must be.
#![cfg(feature = "lez-0-4-0")]

use checkpoint_core::input::CheckpointInputB;
use checkpoint_core::journal::{CheckpointJournal, CHECKPOINT_JOURNAL_LEN};
use checkpoint_core::lez_0_4_0::prover::{self, ProverError, JOURNAL_LEN, PROVER_LEN};
use checkpoint_core::lez_0_4_0::rule::run_checkpoint_b;
use serde_json::Value;

const P: [u8; 20] = [0x5a; 20];

fn journal() -> CheckpointJournal {
    CheckpointJournal {
        evm_chain_id: [1; 32],
        vault: [2; 20],
        lez_config_id: [3; 32],
        n_min: 4,
        t_min: 3,
        parent_state: [5; 32],
        new_state: [6; 32],
        burn_root: [7; 32],
        burn_count: 8,
        imported_leaf_count: 9,
        sunset: false,
        echo_nonce: [0; 32],
        tip_id: 10,
        tip_hash: [11; 32],
        n: 4,
        t: 3,
    }
}

#[test]
fn the_input_ends_with_the_prover_and_splits_back() {
    let rule_input = b"the rule's input".to_vec();
    let input = prover::append(&rule_input, &P).unwrap();
    assert_eq!(input.len(), rule_input.len() + PROVER_LEN);
    assert_eq!(&input[..rule_input.len()], &rule_input[..]);
    assert_eq!(prover::split(&input).unwrap(), (&rule_input[..], P));
    // The prover alone (an empty rule input) splits; the rule's decoder then refuses the empty input.
    assert_eq!(prover::split(&P).unwrap(), (&[][..], P));
}

#[test]
fn a_zero_or_missing_prover_is_refused() {
    assert_eq!(prover::append(b"x", &[0; 20]), Err(ProverError::Zero));
    let mut zero = b"the rule's input".to_vec();
    zero.extend_from_slice(&[0; 20]);
    assert_eq!(prover::split(&zero), Err(ProverError::Zero));
    assert_eq!(prover::split(&[0x5a; 19]), Err(ProverError::Missing));
    assert_eq!(prover::split(&[]), Err(ProverError::Missing));
}

#[test]
fn the_journal_is_the_rules_seventeen_words_then_the_provers_word() {
    let j = journal();
    let bound = prover::journal(&j, &P);
    assert_eq!(JOURNAL_LEN, 18 * 32);
    assert_eq!(&bound[..CHECKPOINT_JOURNAL_LEN], &j.encode()[..]);
    assert_eq!(&bound[CHECKPOINT_JOURNAL_LEN..CHECKPOINT_JOURNAL_LEN + 12], &[0u8; 12]);
    assert_eq!(&bound[CHECKPOINT_JOURNAL_LEN + 12..], &P);
    assert_eq!(prover::prover_of(&bound), Ok(P));
    // Another prover changes word 17 and nothing else.
    let other = prover::journal(&j, &[0xa5; 20]);
    assert_eq!(bound[..CHECKPOINT_JOURNAL_LEN], other[..CHECKPOINT_JOURNAL_LEN]);
    assert_ne!(bound, other);
}

#[test]
fn a_journal_without_a_clean_prover_word_is_refused() {
    let bound = prover::journal(&journal(), &P);
    assert_eq!(prover::prover_of(&bound[..CHECKPOINT_JOURNAL_LEN]), Err(ProverError::BadJournal));
    assert_eq!(prover::prover_of(&[bound.as_slice(), &[0; 32]].concat()), Err(ProverError::BadJournal));
    let mut dirty = bound;
    dirty[CHECKPOINT_JOURNAL_LEN] = 1;
    assert_eq!(prover::prover_of(&dirty), Err(ProverError::BadJournal));
    assert_eq!(prover::prover_of(&prover::journal(&journal(), &[0; 20])), Err(ProverError::Zero));
}

fn run_file(name: &str) -> Vec<u8> {
    let path = format!("{}/../../../e2e/runs/zone-bridge-v040/checkpoint/{name}", env!("CARGO_MANIFEST_DIR"));
    std::fs::read(&path).unwrap_or_else(|e| panic!("{path}: {e}"))
}

#[test]
fn the_round_trips_recorded_input_with_a_prover_gives_its_journal_and_the_provers_word() {
    let old = run_file("zone-25-114.input");
    let meta: Value = serde_json::from_slice(&run_file("zone-25-114.json")).unwrap();
    let recorded = hex::decode(meta["journal"].as_str().unwrap()).unwrap();
    assert_eq!(recorded.len(), CHECKPOINT_JOURNAL_LEN);

    let outcome = run_checkpoint_b(&CheckpointInputB::decode(&old).unwrap()).unwrap();
    assert_eq!(outcome.journal.encode().as_slice(), recorded.as_slice(), "the pre-F-1 journal");

    let input = prover::append(&old, &P).unwrap();
    let (rule_input, fee_recipient) = prover::split(&input).unwrap();
    assert_eq!(fee_recipient, P);
    let outcome = run_checkpoint_b(&CheckpointInputB::decode(rule_input).unwrap()).unwrap();
    let bound = prover::journal(&outcome.journal, &fee_recipient);
    assert_eq!(&bound[..CHECKPOINT_JOURNAL_LEN], recorded.as_slice());
    assert_eq!(prover::prover_of(&bound), Ok(P));
    // The pre-F-1 decoder refuses the post-F-1 input as it stands (its last 20 bytes are left over), and a
    // pre-F-1 input read as a post-F-1 one loses its last 20 bytes to the prover and does not decode.
    assert!(CheckpointInputB::decode(&input).is_err());
    let (truncated, _) = prover::split(&old).unwrap();
    assert!(CheckpointInputB::decode(truncated).is_err());
}
