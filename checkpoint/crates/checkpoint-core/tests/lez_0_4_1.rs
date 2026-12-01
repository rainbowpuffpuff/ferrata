//! The LEZ v0.4.1 pin (34782113): the v0.4.0 parser (`src/lez_0_4_0/`, feature `lez-0-4-0`) reads v0.4.1's bytes
//! unchanged, so the checkpoint guests and the vault's pins stay as they are.
//!
//! v0.4.1 changes no byte boundary of a block, header, receipt, transaction, witness entry, private action or fee
//! fallback (the whole source diff is in values: the note keystream keyed by the commitment, `lee/…/encryption/
//! mod.rs`; signatures bound to the zone, `lee/…/transaction_message.rs`; `InitChannelParams` and
//! `SequencerStakeConfig` gaining `salt`, message payloads the parser takes as opaque `MessageData`). What this
//! file pins, with vectors built here from v0.4.1's own rules (no LEZ build needed for them):
//! - v0.4.1's signed-message known answers (upstream's `message_with_keys_has_known_answers`, with the zone in the
//!   hash and the `/LEE/v0.4/KeyedMessage/…` prefixes), over the pinned messages `lez_0_4_0.rs` already replicates:
//!   the one change that rewrites every witness entry's `auth_data`;
//! - a v0.4.1-shaped block — a public transaction carrying v0.4.1's `InitChannelParams` (with `salt`) and a
//!   witness entry, and a privacy-preserving transaction with a private action (whose ciphertext v0.4.1 keys by its
//!   commitment) and a fee fallback — parses under the v0.4.0 parser with its exact bytes reported and its hash
//!   recomputed.
//!
//! Plainly: these vectors are this file's transcription of v0.4.1's encoding rules, not bytes LEZ v0.4.1 produced
//! (no v0.4.1 zone has been inscribed yet); a real zone's blocks would check the same parser through
//! `checkpoint/fidelity-lez-0-4-0`'s harness, which only the build machine can run.
#![cfg(feature = "lez-0-4-0")]

mod common;

use checkpoint_core::hash::{hex32, sha256_parts};
use checkpoint_core::lez_0_4_0::{hash_parsed_block, parse_block, Actor, Origin, TxKind, Visitor};
use common::u32le;

fn actor(account: u8, program: u8) -> Vec<u8> {
    [[account; 32], [program; 32]].concat()
}

// v0.4.1's prefixes (`lee/state_machine/src/public_transaction/message.rs:17`,
// `lee/state_machine/src/privacy_preserving_transaction/message.rs:12` at 34782113): the message prefixes are
// v0.4.0's (unchanged), the keyed prefixes moved from `/LEE/v0.3/` to `/LEE/v0.4/`.
const PUBLIC_PREFIX: &[u8; 32] = b"/LEE/v0.3/Message/Public/\x00\x00\x00\x00\x00\x00\x00";
const PRIVACY_PREFIX: &[u8; 32] = b"/LEE/v0.3/Message/Privacy/\x00\x00\x00\x00\x00\x00\x00";
const PUBLIC_KEYED_PREFIX_041: &[u8; 32] = b"/LEE/v0.4/KeyedMessage/Public/\x00\x00";
const PRIVACY_KEYED_PREFIX_041: &[u8; 32] = b"/LEE/v0.4/KeyedMessage/Privacy/\x00";

/// What a signer signs in zone `zone` on v0.4.1: `SHA256(keyed prefix ‖ zone ‖ SHA256(prefix ‖ message) ‖ next
/// keys)` (`lee/state_machine/src/transaction_message.rs:155-169` at 34782113: the zone between the domain and the
/// message hash), here with one next key `Schnorr, [7; 32]` as upstream's known answers have it.
fn keyed041(prefix: &[u8; 32], keyed_prefix: &[u8; 32], zone: &[u8; 32], message: &[u8]) -> [u8; 32] {
    let next = [&[0u8][..], &[7; 32]].concat();
    sha256_parts(&[keyed_prefix, zone, &sha256_parts(&[prefix, message]), &next])
}

/// Upstream's pinned public message, as `lez_0_4_0.rs`'s `Public::default().message()` replicates it
/// (`lee/state_machine/src/public_transaction/message.rs:141-160`: one actor `([42; 32], [0; 32])` with `Signer`
/// authority, its account authorized, a root call to it with message `[0]`, its nonce 1, no fee, no evidence).
fn pinned_public_message() -> Vec<u8> {
    let mut m = Vec::new();
    m.extend_from_slice(&u32le(1)); // public_context.actors
    m.extend_from_slice(&actor(42, 0));
    m.push(1);
    m.extend_from_slice(&u32le(1)); // authorized_accounts
    m.extend_from_slice(&[42; 32]);
    m.extend_from_slice(&u32le(0)); // promotions
    m.extend_from_slice(&u32le(0)); // private_signers
    m.extend_from_slice(&actor(42, 0)); // execution.root.to
    m.extend_from_slice(&u32le(1)); // execution.root.message
    m.push(0);
    m.extend_from_slice(&u32le(1)); // nonces
    m.extend_from_slice(&[42; 32]);
    m.extend_from_slice(&1u128.to_le_bytes());
    m.push(0); // fee: None
    m.extend_from_slice(&u32le(0)); // admission_evidence
    m
}

/// Upstream's pinned privacy message (the empty circuit output `lez_0_4_0.rs`'s `empty_pp` replicates, then its
/// `pp_message_tail`): no actors, boundary, publications, recoveries, public root, private actions, validity,
/// claims or fee; one nonce, no fee, one PDA evidence.
fn pinned_privacy_message() -> Vec<u8> {
    let empty_pp =
        [&[0u8; 16][..], &u32le(0), &u32le(0), &u32le(0), &[0], &u32le(0), &[0; 4], &u32le(0), &[0]].concat();
    let tail = [&u32le(1)[..], &[2; 32], &1u128.to_le_bytes(), &[0], &u32le(1), &[1], &[0; 32], &[1; 32]].concat();
    [empty_pp, tail].concat()
}

/// v0.4.1's `Message::InitChannelParams { params, channel_id, salt }`
/// (`lez/programs/sequencer_stake/core/src/lib.rs:123-130` at 34782113): tag 4, `ChannelParams`
/// (minimum_sequencer_stake u128, posting_timeframe u32, posting_timeout u32, max_block_size u64, finality_depth
/// u64 — v0.4.0's, unchanged), then `channel_id` and the new `salt`, 32 bytes each.
fn init_channel_params_041() -> Vec<u8> {
    let mut m = vec![4u8];
    m.extend_from_slice(&149u128.to_le_bytes());
    m.extend_from_slice(&300u32.to_le_bytes());
    m.extend_from_slice(&25u32.to_le_bytes());
    m.extend_from_slice(&1_048_576u64.to_le_bytes());
    m.extend_from_slice(&35u64.to_le_bytes());
    m.extend_from_slice(&[1u8; 32]); // channel_id
    m.extend_from_slice(&[2u8; 32]); // salt: new on v0.4.1 (LEZ #1168)
    m
}

/// A v0.4.1 public transaction: the pinned message's shape with `init_channel_params` as its root call (the
/// genesis transaction that carries the salt), a fee declaration and one witness entry whose `auth_data` is the
/// 64 bytes a v0.4.1 signature is (the signed hash changed, the entry's shape did not).
fn public_tx_041() -> Vec<u8> {
    let mut t = vec![0u8];
    t.extend_from_slice(&u32le(1)); // actors
    t.extend_from_slice(&actor(42, 0));
    t.push(1);
    t.extend_from_slice(&u32le(1)); // authorized_accounts
    t.extend_from_slice(&[42; 32]);
    t.extend_from_slice(&u32le(0)); // promotions
    t.extend_from_slice(&u32le(0)); // private_signers
    t.extend_from_slice(&actor(42, 0)); // root.to
    let message = init_channel_params_041();
    t.extend_from_slice(&u32le(message.len()));
    t.extend_from_slice(&message);
    t.extend_from_slice(&u32le(1)); // nonces
    t.extend_from_slice(&[42; 32]);
    t.extend_from_slice(&1u128.to_le_bytes());
    t.push(1); // fee: Some
    t.extend_from_slice(&[42; 32]);
    t.extend_from_slice(&5u64.to_le_bytes());
    t.extend_from_slice(&1u64.to_le_bytes());
    t.extend_from_slice(&9u128.to_le_bytes());
    t.extend_from_slice(&u32le(0)); // admission_evidence
    t.extend_from_slice(&u32le(1)); // one witness entry
    t.extend_from_slice(&u32le(64)); // auth_data: a v0.4.1 signature's 64 bytes
    t.extend_from_slice(&[0x55; 64]);
    t.push(0); // next key: Schnorr
    t.extend_from_slice(&[7; 32]);
    t
}

/// A v0.4.1 privacy-preserving transaction: one boundary delivery, a public root, one private action (whose
/// ciphertext v0.4.1 keys by the action's commitment — values, not shape), a proven fee with a fallback (the
/// fallback's note without its ephemeral key, as v0.4.0 split it), one nonce, no fee declaration, one witness
/// entry and a proof.
fn pp_tx_041() -> Vec<u8> {
    let mut t = vec![1u8];
    t.extend_from_slice(&u32le(0)); // actors
    t.extend_from_slice(&u32le(0)); // authorized_accounts
    t.extend_from_slice(&u32le(0)); // promotions
    t.extend_from_slice(&u32le(0)); // private_signers
    t.extend_from_slice(&u32le(1)); // boundary: one PrivateToPublic step
    t.push(0);
    t.extend_from_slice(&actor(2, 3));
    t.extend_from_slice(&actor(0, 1));
    t.extend_from_slice(&u32le(1));
    t.push(6);
    t.extend_from_slice(&u32le(0)); // grants
    t.extend_from_slice(&u32le(0)); // pda_seeds
    t.extend_from_slice(&u32le(0)); // async_messages
    t.extend_from_slice(&u32le(0)); // recovery_bindings
    t.push(1); // public_root: Some
    t.extend_from_slice(&actor(0, 1));
    t.extend_from_slice(&u32le(2));
    t.extend_from_slice(&[16, 16]);
    t.extend_from_slice(&u32le(1)); // private_actions
    t.extend_from_slice(&[[17; 32], [18; 32], [19; 32]].concat()); // nullifier, root, commitment
    t.extend_from_slice(&[&u32le(3)[..], &[20; 3]].concat()); // the note's ciphertext
    t.extend_from_slice(&[&u32le(2)[..], &[21; 2]].concat()); // the note's ephemeral key
    t.extend_from_slice(&[0; 4]); // validity: four empty windows
    t.extend_from_slice(&u32le(0)); // program_image_claims
    t.push(1); // proven_fee: Some
    t.push(0); // refund_to: None
    t.extend_from_slice(&7u64.to_le_bytes()); // tip
    t.push(1); // fallback: Some
    t.extend_from_slice(&[[31; 32], [32; 32], [33; 32]].concat()); // nullifier, root, commitment
    t.extend_from_slice(&[&u32le(3)[..], &[34; 3]].concat()); // the fallback's ciphertext
    t.extend_from_slice(&u32le(1)); // the fallback's boundary: one step
    t.push(0);
    t.extend_from_slice(&actor(35, 36));
    t.extend_from_slice(&actor(37, 38));
    t.extend_from_slice(&[&u32le(1)[..], &[39], &u32le(0), &u32le(0)].concat());
    t.extend_from_slice(&u32le(1)); // nonces
    t.extend_from_slice(&[2; 32]);
    t.extend_from_slice(&1u128.to_le_bytes());
    t.push(0); // fee: None
    t.extend_from_slice(&u32le(0)); // admission_evidence
    t.extend_from_slice(&u32le(1)); // one witness entry
    t.extend_from_slice(&u32le(64));
    t.extend_from_slice(&[0x66; 64]); // a v0.4.1 signature: zone-bound, still 64 bytes
    t.push(0);
    t.extend_from_slice(&[7; 32]);
    t.extend_from_slice(&u32le(3)); // proof
    t.extend_from_slice(&[0xab; 3]);
    t
}

/// A stand-in for the fee or clock transaction, as `lez_0_4_0.rs`'s `system_tx`.
fn system_tx() -> Vec<u8> {
    let mut t = vec![0u8];
    t.extend_from_slice(&[0u8; 4 * 4]); // actors, authorized_accounts, promotions, private_signers: empty
    t.extend_from_slice(&[0u8; 64]); // root call: to
    t.extend_from_slice(&[0u8; 4]); // root call: message, empty
    t.extend_from_slice(&[0u8; 4]); // nonces: empty
    t.push(0); // fee: None
    t.extend_from_slice(&[0u8; 4]); // admission_evidence: empty
    t.extend_from_slice(&[0u8; 4]); // witness entries: empty
    t
}

/// `borsh(Block)` of the user transactions, one receipt per user transaction, then the fee and clock stand-ins,
/// as `lez_0_4_0.rs`'s `block040`.
fn block041(user: &[Vec<u8>]) -> Vec<u8> {
    let (id, prev, timestamp) = (9u64, [8u8; 32], 1_000u64);
    let mut body = u32le(user.len() + 2).to_vec();
    for tx in user {
        body.extend_from_slice(tx);
    }
    body.extend_from_slice(&system_tx());
    body.extend_from_slice(&system_tx());
    body.extend_from_slice(&u32le(user.len()));
    for k in 0..user.len() {
        body.push(1); // success
        body.extend_from_slice(&(k as u64).to_le_bytes()); // gas_exec
        body.extend_from_slice(&2u64.to_le_bytes()); // gas_stor
        for x in [3u128, 4, 5] {
            body.extend_from_slice(&x.to_le_bytes()); // fee_base, tip, refund
        }
    }
    let hash = sha256_parts(&[
        checkpoint_core::lez_0_4_0::BLOCK_HASH_PREFIX,
        &id.to_le_bytes(),
        &prev,
        &timestamp.to_le_bytes(),
        &body,
    ]);
    [&id.to_le_bytes()[..], &prev, &hash, &timestamp.to_le_bytes(), &body, &[1]].concat()
}

type Call<'a> = (u32, Origin, Option<Actor<'a>>, Actor<'a>, &'a [u8]);

#[derive(Default)]
struct Record<'a> {
    txs: Vec<(u32, TxKind, &'a [u8])>,
    calls: Vec<Call<'a>>,
}

impl<'a> Visitor<'a> for Record<'a> {
    fn tx(&mut self, index: u32, kind: TxKind, bytes: &'a [u8]) {
        self.txs.push((index, kind, bytes));
    }
    fn call(&mut self, index: u32, origin: Origin, from: Option<Actor<'a>>, to: Actor<'a>, message: &'a [u8]) {
        self.calls.push((index, origin, from, to, message));
    }
}

#[test]
fn v041s_signed_message_known_answers_are_upstreams() {
    // `message_with_keys_has_known_answers` at 34782113: public_transaction/message.rs:170-173 and
    // privacy_preserving_transaction/message.rs:180-183, each with zone `[0; 32]` and one next key
    // `Schnorr, [7; 32]`, over the same pinned messages as v0.4.0's (`lez_0_4_0.rs`'s
    // `the_pinned_layouts_are_upstreams` reproduces v0.4.0's answers with these very builders).
    let public = pinned_public_message();
    assert_eq!(public.len(), 239, "the pinned public message, as on v0.4.0");
    assert_eq!(
        keyed041(PUBLIC_PREFIX, PUBLIC_KEYED_PREFIX_041, &[0; 32], &public),
        hex32("17129c53b9df268ef9ca62845d71543b0b13ccec7c8443cadb86b2d87e25a19d")
    );
    let privacy = pinned_privacy_message();
    assert_eq!(
        keyed041(PRIVACY_PREFIX, PRIVACY_KEYED_PREFIX_041, &[0; 32], &privacy),
        hex32("fc5cbf1fbd6d80fd98546fe2f842c5a4b643faa8866a948c96b3c80e20e5e9f9")
    );
    // The zone is bound: another zone signs another value (a transaction of one chain does not verify on another).
    assert_ne!(
        keyed041(PUBLIC_PREFIX, PUBLIC_KEYED_PREFIX_041, &[1; 32], &public),
        keyed041(PUBLIC_PREFIX, PUBLIC_KEYED_PREFIX_041, &[0; 32], &public)
    );
}

#[test]
fn a_v041_block_parses_under_the_v040_parser() {
    let (public, pp) = (public_tx_041(), pp_tx_041());
    let b = block041(&[public.clone(), pp.clone()]);
    let mut rec = Record::default();
    let s = parse_block(&b, &mut rec).unwrap();
    assert_eq!((s.tx_count, s.receipts.len()), (4, 2), "two user transactions, two receipts");
    // The parser reports each transaction's exact bytes: nothing in v0.4.1's shapes moved.
    assert_eq!(rec.txs[0], (0, TxKind::Public, public.as_slice()));
    assert_eq!(rec.txs[1], (1, TxKind::PrivacyPreserving, pp.as_slice()));
    assert_eq!(hash_parsed_block(&b).unwrap(), s.header.hash, "the block hash, as on v0.4.0");
    // The public transaction's root call carries v0.4.1's `InitChannelParams` (with its salt) unchanged.
    let root = &rec.calls[0];
    assert_eq!((root.1, root.2.is_none(), root.3.account_id[0]), (Origin::PublicRoot, true, 42));
    assert_eq!(root.4, init_channel_params_041().as_slice());
    assert_eq!(root.4.len(), 1 + 16 + 4 + 4 + 8 + 8 + 32 + 32, "the salt is the extra 32 bytes");
    // The privacy transaction's public root and the fallback's delivery are reported as on v0.4.0.
    let privacy_root = rec.calls.iter().find(|c| c.1 == Origin::PrivacyRoot).expect("the public root");
    assert_eq!(privacy_root.4, &[16u8, 16][..]);
    let fallback = rec.calls.iter().find(|c| c.1 == Origin::FallbackPrivateToPublic).expect("the fallback's delivery");
    assert_eq!((fallback.2.unwrap().account_id[0], fallback.3.program_account_id[0], fallback.4), (35, 38, &[39u8][..]));
}
