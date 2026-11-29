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
//! development mode, as the driver's fake sessions run) and the sequencer refused that transaction at submission.

/// What LEZ v0.4.0's sequencer answers, at its RPC, to a privacy-preserving transaction whose proof it refuses.
pub const REFUSED_RECEIPT: &str = "Invalid privacy preserving execution circuit proof";

/// risc0-zkvm 3.1's borsh encoding of `InnerReceipt::Fake(FakeReceipt { claim: MaybePruned::Pruned(digest) })`: the
/// variant (Composite 0, Succinct 1, Groth16 2, Fake 3), the claim's (Value 0, Pruned 1), then the 32-byte digest.
pub fn is_canonical_fake_receipt(receipt: &[u8]) -> bool {
    receipt.len() == 34 && receipt[0] == 3 && receipt[1] == 1
}

/// Whether the sequencer's refusal (`error`, the RPC error's text) of a fake session's transaction shows that it verifies
/// receipts. `receipt`: the transaction's proof bytes; `verifies_in_dev_mode`: LEZ's own `has_valid_proof` on that
/// transaction in this process (RISC Zero's development mode: a fake receipt passes its integrity check, and its claim
/// must still be the one of the transaction's message under the privacy circuit's id). Ok: it shows it; Err: why not.
pub fn fake_receipt_refused(error: &str, receipt: &[u8], verifies_in_dev_mode: bool) -> Result<(), String> {
    if !error.contains(REFUSED_RECEIPT) {
        return Err(format!("refused, but not for its receipt (\"{REFUSED_RECEIPT}\"): {error}"));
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

    fn fake() -> Vec<u8> {
        let mut r = vec![3, 1];
        r.extend([0xab; 32]);
        r
    }

    #[test]
    fn a_canonical_fake_receipt_of_its_message_refused_at_submission_shows_verification() {
        let error = format!("SequencerClientError(Call(ErrorObject {{ code: -32000, message: \"{REFUSED_RECEIPT}\" }}))");
        assert_eq!(fake_receipt_refused(&error, &fake(), true), Ok(()));
    }

    #[test]
    fn a_malformed_or_other_receipt_refused_with_the_same_words_shows_nothing() {
        let malformed = [vec![3, 1, 0xab], vec![], vec![3, 0, 7, 7], {
            let mut r = fake();
            r.push(0);
            r
        }];
        for receipt in malformed.iter() {
            let got = fake_receipt_refused(REFUSED_RECEIPT, receipt, true);
            assert!(got.unwrap_err().contains("not LEZ's canonical fake receipt"), "{receipt:?}");
        }
        let mut succinct = vec![1u8];
        succinct.extend([0; 200]);
        assert!(fake_receipt_refused(REFUSED_RECEIPT, &succinct, true).is_err());
        let mut unpruned = fake();
        unpruned[1] = 0;
        assert!(!is_canonical_fake_receipt(&unpruned));
    }

    #[test]
    fn a_fake_receipt_of_another_message_shows_nothing() {
        let got = fake_receipt_refused(REFUSED_RECEIPT, &fake(), false);
        assert!(got.unwrap_err().contains("not the one of its message"));
    }

    #[test]
    fn another_refusal_shows_nothing() {
        let got = fake_receipt_refused("Fee payer holds 0", &fake(), true);
        assert!(got.unwrap_err().contains("not for its receipt"));
    }
}
