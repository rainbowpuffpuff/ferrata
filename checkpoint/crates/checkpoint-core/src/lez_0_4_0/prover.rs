//! The checkpoint-fee recipient of the LEZ v0.4.0 checkpoint programs (internal review 2026-11-27, F-1).
//!
//! A checkpoint proof's seal is public once it is submitted. Before F-1 the vault credited a candidate's checkpoint
//! fee to whoever sent it, so after a cancellation, a revocation or a stale candidate anyone could submit the same seal
//! again and take the fees. The v0.4.0 programs (`checkpoint_lez040`, `checkpoint_b_lez040`) commit the recipient:
//!
//! - the input is the rule's input as before ([`crate::input`]) followed by `prover(20)`, the recipient's address;
//! - the journal is the 17 words of [`CheckpointJournal::encode`] followed by word 17, `prover` (12 zero bytes, then
//!   the 20 bytes): 576 bytes, so the same seal fixes the checkpoint and who is paid for it. A zero prover is refused.
//!
//! The prover is public input, not a signature: anyone holding the witness can prove the same checkpoint for itself,
//! but nobody can move an existing seal to another recipient. Only this build (feature `lez-0-4-0`) compiles this
//! module; the release candidates' programs, whose journals stay 17 words, do not change. The vault that reads these
//! journals is `vault/src/FerrataVaultV040.sol`.

use alloc::vec::Vec;

use crate::journal::{CheckpointJournal, CHECKPOINT_JOURNAL_LEN};
use crate::Address;

/// The input's last field: the checkpoint-fee recipient.
pub const PROVER_LEN: usize = 20;

/// The v0.4.0 checkpoint journal: 18 words.
pub const JOURNAL_LEN: usize = CHECKPOINT_JOURNAL_LEN + 32;

/// Why an input or a journal carries no usable prover.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ProverError {
    /// Fewer bytes than the prover field.
    Missing,
    /// The zero address: no fee could ever be claimed, and it is what an unset field looks like.
    Zero,
    /// A journal that is not 576 bytes, or whose word 17 is not an address (nonzero padding).
    BadJournal,
}

/// Splits a v0.4.0 checkpoint input into the rule's input and the prover (its last 20 bytes).
pub fn split(input: &[u8]) -> Result<(&[u8], Address), ProverError> {
    let at = input.len().checked_sub(PROVER_LEN).ok_or(ProverError::Missing)?;
    let mut prover = [0u8; PROVER_LEN];
    prover.copy_from_slice(&input[at..]);
    if prover == [0u8; PROVER_LEN] {
        return Err(ProverError::Zero);
    }
    Ok((&input[..at], prover))
}

/// The v0.4.0 checkpoint input: the rule's input followed by the prover.
pub fn append(rule_input: &[u8], prover: &Address) -> Result<Vec<u8>, ProverError> {
    if *prover == [0u8; PROVER_LEN] {
        return Err(ProverError::Zero);
    }
    let mut out = Vec::with_capacity(rule_input.len() + PROVER_LEN);
    out.extend_from_slice(rule_input);
    out.extend_from_slice(prover);
    Ok(out)
}

/// The 18-word journal the v0.4.0 programs commit: `journal`'s 17 words, then the prover's.
pub fn journal(journal: &CheckpointJournal, prover: &Address) -> [u8; JOURNAL_LEN] {
    let mut out = [0u8; JOURNAL_LEN];
    out[..CHECKPOINT_JOURNAL_LEN].copy_from_slice(&journal.encode());
    out[JOURNAL_LEN - PROVER_LEN..].copy_from_slice(prover);
    out
}

/// The prover of an 18-word journal (what a relayer or monitor reads before it submits or checks a candidate).
pub fn prover_of(journal: &[u8]) -> Result<Address, ProverError> {
    if journal.len() != JOURNAL_LEN || journal[CHECKPOINT_JOURNAL_LEN..JOURNAL_LEN - PROVER_LEN].iter().any(|&b| b != 0)
    {
        return Err(ProverError::BadJournal);
    }
    let mut prover = [0u8; PROVER_LEN];
    prover.copy_from_slice(&journal[JOURNAL_LEN - PROVER_LEN..]);
    if prover == [0u8; PROVER_LEN] {
        return Err(ProverError::Zero);
    }
    Ok(prover)
}
