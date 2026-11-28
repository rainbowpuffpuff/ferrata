//! fuzz/programs' `bridge_handle` on LEZ v0.4.0: the bridge program's own `handle` (its v0.4.0 source, compiled on the
//! host) over a sequence of up to six deliveries to one actor, its state carried from one to the next as LEZ carries
//! it, each delivery under LEZ v0.4.0's runtime types: a delivery holds a set of grants (LEZ #1144), not a flag.
//!
//! Input: `mode` (bits 0-2 and 4: which actor receives, named by the first message's fields, `fees(cid, token)`
//! included; bit 3: an initial state follows as `u16 len ‖ bytes`), then steps `flags ‖ u16 len ‖ message`, where
//! flags bits 0-2 pick the sender (none, the actor the state waits for, an actor named by the message, the receiver
//! itself), bit 5 makes it `fees(cid, token)`, bit 3 grants the receiver (LEZ's `is_authorized()`), bit 4 grants every
//! actor the message names (and, for a `Cosigned`, every signer's own actor).
//!
//! Properties, every delivery: as fuzz/programs' target (no panic, overflow checks on; a refusal is a code of the
//! program's block, 240..=255, never 0; a written state decodes as a `BridgeState` and re-encodes to the same bytes; a
//! sync message to the program's own actors decodes canonically as a `BridgeMessage`, a `StateReply` or the
//! attestation program's `Message`); and LEZ v0.4.0's, for a public sender: every grant a sync message attaches is one
//! the delivery holds (LEZ refuses the transaction otherwise: `lee/state_machine/core/src/execution_state.rs`, "A sync
//! message attaches a grant over .. that its sender does not hold"; a private sender may also attach a grant under
//! another address of a held actor's account, which this host-side target does not model, so it asserts the stricter
//! public rule).
#![no_main]

use std::collections::BTreeSet;

use ferrata_fuzz_programs_lez040::{actor, awaited, bridge_guest, names, program, Names};
use ferrata_lez_bridge_wire::{own_actor, BridgeMessage, BridgeState, CODE_BLOCK};
use lee_core::account::{AccountId, Actor};
use lee_core::program::{ReceiveInput, StateReply};
use libfuzzer_sys::fuzz_target;

fn take<'a>(data: &mut &'a [u8], n: usize) -> Option<&'a [u8]> {
    if data.len() < n {
        return None;
    }
    let (head, tail) = data.split_at(n);
    *data = tail;
    Some(head)
}

fn chunk<'a>(data: &mut &'a [u8]) -> Option<&'a [u8]> {
    let len = take(data, 2)?;
    let len = usize::from(u16::from_le_bytes([len[0], len[1]]));
    let len = len.min(data.len());
    take(data, len)
}

fn canonical<T: borsh::BorshDeserialize + borsh::BorshSerialize>(bytes: &[u8]) -> Option<T> {
    let value = borsh::from_slice::<T>(bytes).ok()?;
    assert_eq!(borsh::to_vec(&value).unwrap(), bytes, "a non-canonical encoding decodes");
    Some(value)
}

/// The grants of one delivery (flags bits 3 and 4).
fn grants(flags: u8, to: Actor, n: &Names, decoded: Option<&BridgeMessage>) -> BTreeSet<Actor> {
    let mut held = BTreeSet::new();
    if flags & 8 != 0 {
        held.insert(to);
    }
    if flags & 16 != 0 {
        held.extend((0..9).map(|k| actor(k, n)));
        if let Some(BridgeMessage::Cosigned { signers, .. }) = decoded {
            held.extend(signers.iter().map(|s| own_actor(program(), AccountId::new(*s))));
        }
    }
    held
}

fuzz_target!(|data: &[u8]| {
    let mut data = data;
    let Some(&[mode]) = take(&mut data, 1) else { return };
    let mut state: Vec<u8> = Vec::new();
    if mode & 8 != 0 {
        let Some(initial) = chunk(&mut data) else { return };
        state = initial.to_vec();
    }
    let mut receiver: Option<Actor> = None;
    for _ in 0..6 {
        let Some(&[flags]) = take(&mut data, 1) else { return };
        let Some(message) = chunk(&mut data) else { return };
        let decoded = borsh::from_slice::<BridgeMessage>(message).ok();
        let n = decoded.as_ref().map(names).unwrap_or(Names::default());
        let to = *receiver.get_or_insert_with(|| actor((mode & 7) | ((mode >> 4) & 1) << 3, &n));
        let current = if state.is_empty() { None } else { borsh::from_slice::<BridgeState>(&state).ok() };
        let from = match flags & 7 {
            _ if flags & 32 != 0 => Some(actor(8, &n)),
            0 => None,
            1 => current.as_ref().and_then(awaited),
            7 => Some(to),
            k => Some(actor(k - 2, &n)),
        };
        let input = ReceiveInput {
            receiver: to,
            from,
            grants: grants(flags, to, &n, decoded.as_ref()),
            pre_state: state.clone().into(),
            message: message.to_vec(),
        };
        match bridge_guest::run(&input) {
            Err(code) => {
                assert!(CODE_BLOCK.contains(&code), "refusal code {code} outside the program's block");
                return;
            }
            Ok(response) => {
                for sync in &response.sync_messages {
                    assert!(
                        sync.grants.is_subset(&input.grants),
                        "a sync message attaches a grant the delivery does not hold (LEZ v0.4.0 refuses such a call)"
                    );
                    if sync.to.program_account_id == program() {
                        // As in fuzz/programs: a configuration may name the bridge program itself as its attestation
                        // program, and then the attestation program's messages land on the program's own id.
                        let decodes = canonical::<BridgeMessage>(&sync.message).is_some()
                            || canonical::<StateReply>(&sync.message).is_some()
                            || canonical::<ferrata_lez_wire::Message>(&sync.message).is_some();
                        assert!(decodes, "a message to the program's own actor does not decode");
                    }
                }
                if let Some(post) = &response.post_state {
                    let post: &[u8] = post;
                    assert!(canonical::<BridgeState>(post).is_some(), "the program wrote a state it cannot read");
                    state = post.to_vec();
                }
            }
        }
    }
});
