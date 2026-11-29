//! When a fake receipt's refusal shows that a LEZ v0.4.0 sequencer verifies receipts (standard library only, so its
//! tests run without LEZ: `rustc --edition 2021 --test lez/live/driver/src/refusal.rs`).
//!
//! LEZ v0.4.0's sequencer checks a new privacy-preserving transaction's proof when it is submitted
//! (`sequencer_core::SequencerCore::admit`: `has_valid_proof`) and refuses one that fails with
//! `LeeError::InvalidPrivacyPreservingProof`, "Invalid privacy preserving execution circuit proof". The same refusal
//! answers a receipt that does not decode, one in another encoding than LEZ's (a fake or succinct receipt, its claim
//! pruned) and one whose claim is not its message's (`Proof::is_valid_for`), so those words alone do not show that a
//! well-formed fake receipt met a verifier. A fake session shows it only if the transaction the wallet sent carries
//! LEZ's canonical fake receipt of exactly its message (which LEZ's own check accepts in a process in RISC Zero's
//! development mode, as the driver's fake sessions run) and the sequencer refused that transaction at submission. A
//! sequencer that took it did not verify it there; a later drop (an eviction, no producer, a timeout) shows nothing.
//!
//! The refusal counts only after the driver has asked the sequencer for `getProgramIds` and compared its
//! `privacy_preserving_circuit` with this LEZ build's `PRIVACY_PRESERVING_CIRCUIT_ID`. A sequencer in development mode
//! built with another circuit refuses the driver's canonical fake receipt with the same words; a missing or different
//! circuit id therefore shows no verification of the driver's receipts.

/// What LEZ v0.4.0's sequencer answers, at its RPC, to a privacy-preserving transaction whose proof it refuses.
pub const REFUSED_RECEIPT: &str = "Invalid privacy preserving execution circuit proof";

/// The key under which LEZ v0.4.0's `getProgramIds` RPC returns its privacy circuit's image id.
pub const PRIVACY_CIRCUIT_KEY: &str = "privacy_preserving_circuit";

/// risc0-zkvm 3.1's borsh encoding of `InnerReceipt::Fake(FakeReceipt { claim: MaybePruned::Pruned(digest) })`: the
/// variant (Composite 0, Succinct 1, Groth16 2, Fake 3), the claim's (Value 0, Pruned 1), then the 32-byte digest.
pub fn is_canonical_fake_receipt(receipt: &[u8]) -> bool {
    receipt.len() == 34 && receipt[0] == 3 && receipt[1] == 1
}

/// The sequencer's answer to the transaction the wallet sent: refused at submission (the RPC error's text) or taken.
pub enum Submission<'a> {
    Refused(&'a str),
    Taken,
}

/// Whether the submission of a fake session's transaction shows that the sequencer verifies receipts. `receipt`: the
/// transaction's proof bytes; `verifies_in_dev_mode`: LEZ's own `has_valid_proof` on that transaction in this process
/// (RISC Zero's development mode: a fake receipt passes its integrity check, and its claim must still be the one of the
/// transaction's message under the privacy circuit's id). `expected_circuit`: that local LEZ build's privacy circuit id;
/// `observed_circuit`: the `privacy_preserving_circuit` returned by the sequencer's `getProgramIds`, if present. Ok: the
/// refusal shows verification; Err: why it does not. Unknown or mismatched circuit ids never count as verification.
pub fn fake_receipt_refused(
    submission: Submission<'_>,
    receipt: &[u8],
    verifies_in_dev_mode: bool,
    expected_circuit: &[u32; 8],
    observed_circuit: Option<&[u32; 8]>,
) -> Result<(), String> {
    let error = match submission {
        Submission::Taken => {
            return Err("the sequencer took the transaction of the fake receipt at its RPC: a sequencer that verifies \
                        receipts refuses a fake one when it is submitted (LEZ v0.4.0's admission checks the proof), \
                        so this shows no verification, whatever happens to the transaction later"
                .into())
        }
        Submission::Refused(error) => error,
    };
    if !error.contains(REFUSED_RECEIPT) {
        return Err(format!("refused, but not for its receipt (\"{REFUSED_RECEIPT}\"): {error}"));
    }
    let Some(observed_circuit) = observed_circuit else {
        return Err(format!(
            "the sequencer's getProgramIds response has no {PRIVACY_CIRCUIT_KEY} id: without observing the same privacy \
             circuit as the driver, its refusal of a fake receipt shows no verification"
        ));
    };
    if observed_circuit != expected_circuit {
        return Err(format!(
            "the sequencer's {PRIVACY_CIRCUIT_KEY} id {observed_circuit:?} does not match the driver's expected id \
             {expected_circuit:?}: a different privacy circuit's refusal of the driver's fake receipt shows no \
             verification"
        ));
    }
    if !is_canonical_fake_receipt(receipt) {
        return Err(format!(
            "its receipt ({} bytes) is not LEZ's canonical fake receipt (a fake receipt, its claim pruned): LEZ refuses a \
             receipt that does not decode or is in another encoding with the same words, so the refusal shows no \
             verification",
            receipt.len()
        ));
    }
    if !verifies_in_dev_mode {
        return Err("its fake receipt is not the one of its message (LEZ's own check refuses it in development mode \
                    too): refused for that, which shows no verification"
            .into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const EXPECTED_CIRCUIT: [u32; 8] = [0x0123_4567; 8];

    fn fake() -> Vec<u8> {
        let mut r = vec![3, 1];
        r.extend([0xab; 32]);
        r
    }

    fn refused_with_same_circuit(
        submission: Submission<'_>,
        receipt: &[u8],
        verifies_in_dev_mode: bool,
    ) -> Result<(), String> {
        fake_receipt_refused(submission, receipt, verifies_in_dev_mode, &EXPECTED_CIRCUIT, Some(&EXPECTED_CIRCUIT))
    }

    #[test]
    fn a_canonical_fake_receipt_of_its_message_refused_at_submission_shows_verification() {
        let error =
            format!("SequencerClientError(Call(ErrorObject {{ code: -32000, message: \"{REFUSED_RECEIPT}\" }}))");
        assert_eq!(refused_with_same_circuit(Submission::Refused(&error), &fake(), true), Ok(()));
    }

    #[test]
    fn a_refusal_from_another_privacy_circuit_shows_nothing() {
        let other = [0x7654_3210; 8];
        let got =
            fake_receipt_refused(Submission::Refused(REFUSED_RECEIPT), &fake(), true, &EXPECTED_CIRCUIT, Some(&other));
        let why = got.unwrap_err();
        assert!(why.contains("does not match"), "{why}");
        assert!(why.contains("different privacy circuit"), "{why}");
    }

    #[test]
    fn a_refusal_without_an_observed_privacy_circuit_id_shows_nothing() {
        let got = fake_receipt_refused(Submission::Refused(REFUSED_RECEIPT), &fake(), true, &EXPECTED_CIRCUIT, None);
        let why = got.unwrap_err();
        assert!(why.contains("getProgramIds"), "{why}");
        assert!(why.contains("no privacy_preserving_circuit id"), "{why}");
    }

    #[test]
    fn a_malformed_or_other_receipt_refused_with_the_same_words_shows_nothing() {
        let malformed = [vec![3, 1, 0xab], vec![], vec![3, 0, 7, 7], {
            let mut r = fake();
            r.push(0);
            r
        }];
        for receipt in malformed.iter() {
            let got = refused_with_same_circuit(Submission::Refused(REFUSED_RECEIPT), receipt, true);
            assert!(got.unwrap_err().contains("not LEZ's canonical fake receipt"), "{receipt:?}");
        }
        let mut succinct = vec![1u8];
        succinct.extend([0; 200]);
        assert!(refused_with_same_circuit(Submission::Refused(REFUSED_RECEIPT), &succinct, true).is_err());
        let mut unpruned = fake();
        unpruned[1] = 0;
        assert!(!is_canonical_fake_receipt(&unpruned));
    }

    #[test]
    fn a_fake_receipt_of_another_message_shows_nothing() {
        let got = refused_with_same_circuit(Submission::Refused(REFUSED_RECEIPT), &fake(), false);
        assert!(got.unwrap_err().contains("not the one of its message"));
    }

    #[test]
    fn another_refusal_shows_nothing() {
        let got = refused_with_same_circuit(Submission::Refused("Fee payer holds 0"), &fake(), true);
        assert!(got.unwrap_err().contains("not for its receipt"));
    }

    #[test]
    fn a_fake_receipt_the_sequencer_took_shows_nothing_even_if_it_is_dropped_later() {
        let got = refused_with_same_circuit(Submission::Taken, &fake(), true);
        assert!(got.unwrap_err().contains("took the transaction"));
    }
}
