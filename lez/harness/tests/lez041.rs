//! What LEZ v0.4.1 changed for signatures (feature `lez-041`; `lez/scripts/lez-select.sh v0.4.1`). On the other tags
//! this file is empty.
//!
//! Zone-bound signatures (LEZ #1168): each signer signs
//! SHA-256(KEYED_PREFIX || zone || message_hash || next keys), with the v0.4 keyed prefixes
//! (`/LEE/v0.4/KeyedMessage/Public/` + 2 zero bytes, `/LEE/v0.4/KeyedMessage/Privacy/` + 1 zero byte; v0.4.0 signed
//! `/LEE/v0.3/...` with no zone), so a transaction made for one chain no longer verifies on another. The harness's
//! chain runs in a fixed non-zero zone ([`compat::ZONE`], set by `Chain::new`), so a signer that forgets the zone and
//! signs for LEZ's default zeros fails these tests:
//!
//! - a public transfer signed for the state's zone applies;
//! - the same transaction signed for another zone is refused;
//! - a private transaction paid by a public payer (the harness's `prove_private_with_declared_fee`) signed for
//!   another zone is refused;
//! - the signed value is LEZ's own known answer for the v0.4 prefix and a zone (`message_with_keys` in
//!   lee/state_machine/src/public_transaction/message.rs and privacy_preserving_transaction/message.rs).
#![cfg(feature = "lez-041")]

use std::collections::BTreeMap;

use fee_core::{market, BlockFeeSummary};
use harness::{
    compat,
    private::*,
    settle::{classify, opening_fee_state, settle_charged_transaction, Charge, LeeTransaction},
    Chain,
};
use lee::{
    privacy_preserving_transaction::{circuit::ProgramCatalog, Message as PrivateMessage, WitnessSet as PpWitnessSet},
    public_transaction::Message as PublicMessage,
    Account, AccountId, Actor, Authority, PrivacyPreservingTransaction, PublicTransaction,
};
use lee_core::{account::Nonce, native_token, signing_key::KeyType, signing_key::SigningKeyState};
use sha2::{Digest as _, Sha256};

/// A 32-byte hex literal, as an array.
fn h32(s: &str) -> [u8; 32] {
    let b = hex::decode(s).expect("hex");
    b.try_into().expect("32 bytes")
}

/// `s` padded with zero bytes to 32, as LEZ pads its domain prefixes.
fn pad32(s: &str) -> [u8; 32] {
    let mut prefix = [0; 32];
    prefix[..s.len()].copy_from_slice(s.as_bytes());
    prefix
}

const SENDER_BALANCE: u128 = 1 << 100;
const TRANSFER_AMOUNT: u128 = 1_000;

fn require_dev_mode() {
    assert_eq!(std::env::var("RISC0_DEV_MODE").as_deref(), Ok("1"), "run these tests with RISC0_DEV_MODE=1");
}

/// A funded public signer transferring native balance to `recipient`, following `Chain::submit_signed`, signed for
/// `zone`.
fn public_transfer_signed_for(recipient: AccountId, zone: [u8; 32]) -> (Chain, AccountId, PublicTransaction) {
    let mut chain = Chain::new();
    let key = compat::account_key([0x61; 32]);
    let sender = compat::account_of(&key);
    chain.state = std::mem::take(&mut chain.state).with_public_accounts([
        (sender, Account::funded(SENDER_BALANCE)),
        (recipient, Account::default()),
    ]);
    let root = Actor::native_balance(sender);
    let nonces = BTreeMap::from([(sender, chain.state.get_account_by_id(sender).nonce)]);
    let actors = compat::declared([root, Actor::native_balance(recipient)], [sender]);
    let fee = lee::FeeDeclaration::new(sender, market::MAX_GAS_EXEC, 0, u128::MAX);
    let message = PublicMessage::new(
        root,
        borsh::to_vec(&native_token::Message::Transfer { to: recipient, amount: TRANSFER_AMOUNT }).unwrap(),
        actors,
        nonces,
        Some(fee),
        Vec::new(),
    );
    let witnesses = compat::sign(&message, &zone, &[&key]);
    (chain, sender, PublicTransaction::new(message, witnesses))
}

fn settle_public(chain: &mut Chain, transaction: PublicTransaction) -> Result<Charge, String> {
    let transaction = LeeTransaction::Public(transaction);
    let view = classify(&transaction).expect("the signed transfer classifies as a public-fee transaction");
    let opening = opening_fee_state(&chain.state);
    settle_charged_transaction(
        &transaction,
        &view,
        &mut chain.state,
        &opening,
        chain.block_id,
        0,
        &mut BlockFeeSummary::default(),
    )
    .map(|(_, charge)| charge)
}

fn balance(chain: &Chain, account: AccountId) -> u128 {
    chain.state.get_account_by_id(account).data.native_balance().expect("a native balance actor")
}

#[test]
fn a_public_transfer_signed_for_the_states_zone_applies() {
    let recipient = AccountId::new([0x63; 32]);
    let (mut chain, sender, transaction) = public_transfer_signed_for(recipient, compat::ZONE);
    assert_ne!(chain.state.zone(), [0; 32], "the harness's zone is non-zero, so a forgotten zone fails");
    let charge = settle_public(&mut chain, transaction).expect("the transfer signed for the state's zone applies");
    assert!(charge.revert.is_none(), "applied");
    assert_eq!(balance(&chain, recipient), TRANSFER_AMOUNT);
    assert_eq!(chain.state.get_account_by_id(sender).nonce, Nonce(1));
}

#[test]
fn the_same_transaction_signed_for_another_zone_is_refused() {
    let recipient = AccountId::new([0x63; 32]);
    for zone in [[0; 32], [0x5a; 32]] {
        let (mut chain, sender, transaction) = public_transfer_signed_for(recipient, zone);
        let error = settle_public(&mut chain, transaction)
            .expect_err("a transaction signed for another zone does not verify on this chain");
        assert!(
            error.contains("fails authentication"),
            "the refusal names the signer's authentication, not {error}"
        );
        assert_eq!(balance(&chain, recipient), 0, "nothing moved");
        assert_eq!(chain.state.get_account_by_id(sender).nonce, Nonce(0), "the nonce did not advance");
    }
}

/// One private native transfer paid by a public payer, as `lez040.rs`'s `declared_transfer` builds it, proved here
/// (dev mode) so its proof is real for the message it is attached to.
fn declared_transfer() -> (Chain, PrivateAccount, lee::test_utils::TestSigner, PrivacyPreservingTransaction) {
    let mut chain = Chain::new();
    let payer = lee::test_utils::TestSigner::new(0x72);
    let recipient = AccountId::new([0x73; 32]);
    chain.state = std::mem::take(&mut chain.state).with_public_accounts([
        (payer.account_id(), Account::funded(1 << 60)),
        (recipient, Account::default()),
    ]);
    let sender = chain.add_private_account(0x71, SENDER_BALANCE);
    let root = Actor::native_balance(sender.id());
    let message = native_token::Message::Transfer { to: recipient, amount: TRANSFER_AMOUNT };
    let fee = lee::FeeDeclaration::new(payer.account_id(), market::MAX_GAS_EXEC, 0, u128::MAX);
    let tx = chain
        .prove_private_with_declared_fee(
            &sender,
            root,
            borsh::to_vec(&message).unwrap(),
            vec![Actor::native_balance(recipient)],
            &ProgramCatalog::default(),
            &payer,
            fee,
        )
        .expect("the declared-fee transaction proves");
    (chain, sender, payer, tx)
}

#[test]
fn a_declared_fee_private_transaction_signed_for_another_zone_is_refused() {
    require_dev_mode();
    let (mut chain, _sender, payer, tx) = declared_transfer();
    // The same message and proof, re-signed by the payer for another zone: the proof still matches the message, so
    // the refusal is the signature's (LEE #1168 binds it to the zone).
    for zone in [[0; 32], [0x5a; 32]] {
        let signer = payer.signer(tx.message.nonces.get(&payer.account_id()).copied().expect("the payer's nonce"));
        let elsewhere = PpWitnessSet::sign(&tx.message, tx.witness_set.proof().clone(), &zone, &[signer]);
        let elsewhere = PrivacyPreservingTransaction::new(tx.message.clone(), elsewhere);
        let lee_tx = LeeTransaction::PrivacyPreserving(elsewhere);
        let view = classify(&lee_tx).expect("a declared fee without a proven fee classifies");
        let opening = opening_fee_state(&chain.state);
        let error = settle_charged_transaction(
            &lee_tx,
            &view,
            &mut chain.state,
            &opening,
            chain.block_id,
            0,
            &mut BlockFeeSummary::default(),
        )
        .expect_err("a private transaction signed for another zone does not verify on this chain");
        assert!(
            error.contains("fails authentication"),
            "the refusal names the signer's authentication, not {error}"
        );
    }
    // Signed for its own zone (as the harness signs it), the same message applies.
    let lee_tx = LeeTransaction::PrivacyPreserving(tx.clone());
    let view = classify(&lee_tx).expect("a declared fee without a proven fee classifies");
    let opening = opening_fee_state(&chain.state);
    settle_charged_transaction(
        &lee_tx,
        &view,
        &mut chain.state,
        &opening,
        chain.block_id,
        0,
        &mut BlockFeeSummary::default(),
    )
    .expect("the private transaction signed for the state's zone applies");
}

/// A key state of LEZ's own known-answer tests (public_transaction/message.rs `key`): a Schnorr type byte and a
/// commitment of one repeated byte.
fn key(commitment: u8) -> SigningKeyState {
    SigningKeyState { key_type: KeyType::Schnorr, key_commitment: [commitment; 32] }
}

/// LEZ's pinned public message (public_transaction/message.rs `pinned_message`).
fn pinned_public_message() -> PublicMessage {
    let to = Actor::new(AccountId::new([42; 32]), AccountId::new([0; 32]));
    PublicMessage::new_preserialized(
        to,
        vec![0],
        [(to, Authority::Signer)],
        BTreeMap::from([(to.account_id, Nonce(1))]),
        None,
    )
}

/// The v0.4 keyed prefix for public messages, as LEZ v0.4.1 pads it (`/LEE/v0.4/KeyedMessage/Public/` + 2 zeros).
fn public_keyed_prefix() -> [u8; 32] {
    pad32("/LEE/v0.4/KeyedMessage/Public/")
}

#[test]
fn the_signed_value_uses_the_v04_keyed_prefix_and_the_zone() {
    // public_transaction/message.rs `message_with_keys_has_known_answers`, at v0.4.1 (zone [0; 32]).
    let message = pinned_public_message();
    assert_eq!(
        message.message_with_keys(&[0; 32], &[key(7)]),
        h32("17129c53b9df268ef9ca62845d71543b0b13ccec7c8443cadb86b2d87e25a19d")
    );
    assert_eq!(
        message.message_with_keys(&[0; 32], &[key(1), key(2), key(3)]),
        h32("66ff4a6c2c393beac5f738ecb4e7bc24054c8af88eb79ac270979a4e2d8c7043")
    );
    // Another zone changes the signed value, and so does the v0.4.0 prefix (LEZ #1168's two halves).
    assert_ne!(message.message_with_keys(&compat::ZONE, &[key(7)]), message.message_with_keys(&[0; 32], &[key(7)]));
    // The message's own hash, under the public domain (`TransactionMessage::hash_under`): the value the keyed hash
    // takes after the zone.
    let h = {
        let mut hasher = Sha256::new();
        hasher.update(pad32("/LEE/v0.3/Message/Public/"));
        hasher.update(message.to_bytes());
        <[u8; 32]>::from(hasher.finalize())
    };
    // v0.4.0's signed value (LEZ v0.4.0 transaction_message.rs `hash_with_keys`): its keyed prefix, then the message
    // hash and the next keys, with no zone at all.
    let mut old = Sha256::new();
    old.update(pad32("/LEE/v0.3/KeyedMessage/Public/"));
    old.update(h);
    old.update(borsh::to_vec(&key(7)).unwrap());
    let old = <[u8; 32]>::from(old.finalize());
    for zone in [[0; 32], compat::ZONE] {
        assert_ne!(message.message_with_keys(&zone, &[key(7)]), old, "v0.4.1 does not sign the v0.4.0 value");
    }
    // The zone sits between the prefix and the message hash: the layout LEZ v0.4.1 signs.
    let mut hasher = Sha256::new();
    hasher.update(public_keyed_prefix());
    hasher.update([9; 32]);
    hasher.update(h);
    hasher.update(borsh::to_vec(&key(7)).unwrap());
    assert_eq!(message.message_with_keys(&[9; 32], &[key(7)]), <[u8; 32]>::from(hasher.finalize()));
    // privacy_preserving_transaction/message.rs `message_with_keys_has_known_answers` and
    // `a_public_and_a_privacy_message_with_the_same_bytes_and_next_keys_differ`, at v0.4.1: the public message's
    // bytes under the privacy keyed prefix (zone [0; 32], one next key).
    let privacy_hash = {
        let mut hasher = Sha256::new();
        hasher.update(pad32("/LEE/v0.3/Message/Privacy/"));
        hasher.update(message.to_bytes());
        <[u8; 32]>::from(hasher.finalize())
    };
    let mut cross = Sha256::new();
    cross.update(pad32("/LEE/v0.4/KeyedMessage/Privacy/"));
    cross.update([0; 32]);
    cross.update(privacy_hash);
    cross.update(borsh::to_vec(&key(7)).unwrap());
    assert_eq!(
        <[u8; 32]>::from(cross.finalize()),
        h32("3336107d31c5191f08d893652499418bd141b7144c37c9260685ae64353e742f")
    );
    // A privacy message signs the same layout: the v0.4 privacy keyed prefix, then the zone, then its message hash.
    let privacy = PrivateMessage::default();
    let privacy_own_hash = {
        let mut hasher = Sha256::new();
        hasher.update(pad32("/LEE/v0.3/Message/Privacy/"));
        hasher.update(borsh::to_vec(&privacy).unwrap());
        <[u8; 32]>::from(hasher.finalize())
    };
    let mut keyed = Sha256::new();
    keyed.update(pad32("/LEE/v0.4/KeyedMessage/Privacy/"));
    keyed.update(compat::ZONE);
    keyed.update(privacy_own_hash);
    keyed.update(borsh::to_vec(&key(7)).unwrap());
    assert_eq!(privacy.message_with_keys(&compat::ZONE, &[key(7)]), <[u8; 32]>::from(keyed.finalize()));
}
