//! What LEZ v0.4.1 changed in the note keystream (LEZ #1165), held on v0.4.1 (feature `lez-041`,
//! which implies `lez-040`; `lez/scripts/lez-select.sh v0.4.1`). Dev mode (`RISC0_DEV_MODE=1`) for the
//! private transaction; on the other tags this file is empty.
//!
//! - the note keystream is keyed by the post-state's commitment, not its nullifier
//!   (`EncryptionScheme::encrypt/decrypt`, `lee/state_machine/core/src/encryption/mod.rs`): the sender decrypts its
//!   post-state with the commitment, and a wrong commitment does not;
//! - the fee fallback's note keeps its own key domain, now also keyed by its commitment
//!   (`encrypt_fee_fallback/decrypt_fee_fallback`, `lee/privacy_preserving_circuit/src/output.rs`).
//!
//! Everything else these tests touch is v0.4.0's: the transaction's shape, the fee fallback's split
//! (nullifier, root, commitment, ciphertext, LEZ #1146) and the settlement are unchanged on v0.4.1.
#![cfg(feature = "lez-041")]

use harness::{private::PrivateAccount, Chain};
use lee::{Actor, PrivacyPreservingTransaction};
use lee_core::{encryption::EncryptionScheme, Commitment, SharedSecretKey};

const TRANSFER_AMOUNT: u128 = 1_000;
const SENDER_BALANCE: u128 = 1_000_000_000;
/// The in-proof fee's reserve (as `lez040.rs`'s `in_proof_transfer`, whose shape this repeats).
const RESERVE: u128 = 100_000_000;

fn require_dev_mode() {
    assert_eq!(std::env::var("RISC0_DEV_MODE").as_deref(), Ok("1"), "run these tests with RISC0_DEV_MODE=1");
}

/// One private native transfer to a public recipient with an in-proof fee, as `lez040.rs`'s `in_proof_transfer`.
fn in_proof_transfer() -> (Chain, PrivateAccount, PrivacyPreservingTransaction) {
    let mut chain = Chain::new();
    let recipient = lee::AccountId::new([0x73; 32]);
    chain.state = std::mem::take(&mut chain.state).with_public_accounts([(recipient, lee::Account::default())]);
    let sender = chain.add_private_account(0x71, SENDER_BALANCE);
    let root = Actor::native_balance(sender.id());
    let message = lee_core::native_token::Message::Transfer { to: recipient, amount: TRANSFER_AMOUNT };
    let run = chain
        .prove_and_settle_private(
            &sender,
            root,
            borsh::to_vec(&message).unwrap(),
            vec![Actor::native_balance(recipient)],
            &lee::privacy_preserving_transaction::circuit::ProgramCatalog::default(),
            RESERVE,
            0,
        )
        .expect("the in-proof-fee transfer proves and settles");
    (chain, sender, run.tx)
}

/// The sender's shared secret for its own note.
fn shared_secret(action: &lee_core::PrivateAction, sender: &PrivateAccount) -> SharedSecretKey {
    SharedSecretKey::decapsulate(&action.encrypted_post_state.epk, &sender.keys.d, &sender.keys.z)
        .expect("the sender can decapsulate its note")
}

#[test]
fn the_sender_decrypts_its_post_state_with_the_commitment_and_not_the_nullifier() {
    require_dev_mode();
    let (_, sender, tx) = in_proof_transfer();
    let action = tx.message.execution.private_actions.first().expect("the sender's post-state note");
    assert_eq!(tx.message.execution.private_actions.len(), 1, "a bare transfer has no dummy actions");
    let shared = shared_secret(action, &sender);
    // v0.4.1 keys the keystream by the note's commitment: the sender decrypts its post-state with it, and what it
    // decrypts commits to that commitment (the check the keystream was keyed right, upstream's own rule).
    let (_, account) = EncryptionScheme::decrypt(&action.encrypted_post_state.ciphertext, &shared, &action.commitment)
        .expect("the sender decrypts its post-state with the commitment");
    assert_eq!(
        Commitment::new(&sender.id(), &account),
        action.commitment,
        "the decrypted post-state is the state the action commits"
    );
    // The private sender pays its transfer and the in-proof fee's reserve (the unspent part of the reserve is
    // refunded to the public refund target, not into the note).
    assert_eq!(
        account.data.native_balance(),
        Ok(SENDER_BALANCE - TRANSFER_AMOUNT - RESERVE),
        "the note is the post-state after the transfer and the reserve"
    );
    // v0.4.0's key, the nullifier, no longer decrypts the note: the keystream keyed by the nullifier's 32 bytes (what
    // v0.4.0 took, `nullifier.to_byte_array()`; a `Commitment` carrying them, through its borsh form) does not give
    // the committed state, nor does a commitment of another state.
    let nullifier_key: Commitment = borsh::from_slice(&action.nullifier.to_byte_array()).expect("32 bytes");
    let other = Commitment::new(&sender.id(), &lee::Account::funded(account.data.native_balance().unwrap() + 1));
    assert_ne!(other, action.commitment, "the stand-in is another state's commitment");
    for (what, key) in [("the nullifier (v0.4.0's key)", nullifier_key), ("another state's commitment", other)] {
        let wrong = EncryptionScheme::decrypt(&action.encrypted_post_state.ciphertext, &shared, &key);
        assert!(
            wrong.is_none_or(|(_, a)| Commitment::new(&sender.id(), &a) != action.commitment),
            "{what} must not decrypt the note to the committed state"
        );
    }
}

#[test]
fn the_fee_fallbacks_note_decrypts_under_its_own_domain_with_the_commitment() {
    require_dev_mode();
    let (_, sender, tx) = in_proof_transfer();
    let execution = &tx.message.execution;
    let fallback = execution
        .proven_fee
        .as_ref()
        .expect("an in-proof fee")
        .fallback
        .as_ref()
        .expect("the in-proof fee carries a fallback");
    // The fallback's note carries the ephemeral key of the payer's private action (LEZ #1146): the action that
    // spends the fallback's nullifier.
    let action = fallback.action(&execution.private_actions).expect("the fallback names its payer's action");
    let shared = shared_secret(&action, &sender);
    // The fallback's own domain, keyed from v0.4.1 by the fallback's commitment.
    let (_, account) = EncryptionScheme::decrypt_fee_fallback(&fallback.ciphertext, &shared, &fallback.commitment)
        .expect("the fallback's note decrypts under its own domain with the commitment");
    assert_eq!(
        Commitment::new(&sender.id(), &account),
        fallback.commitment,
        "the decrypted fallback note is the state the fallback commits"
    );
    // The main note's domain is apart: the same commitment under `decrypt` does not yield the committed state.
    let main_domain = EncryptionScheme::decrypt(&fallback.ciphertext, &shared, &fallback.commitment);
    assert!(
        main_domain.is_none_or(|(_, a)| Commitment::new(&sender.id(), &a) != fallback.commitment),
        "the main note's domain must not decrypt the fallback's note"
    );
}
