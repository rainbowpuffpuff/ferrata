//! The attestor's LEZ node through Logos Core's `lez_core` (ADR 0075): the block's id, hash and bedrock status come
//! from `lez_core` (here a stand-in for the module call, answering what lez_core 0.8.1's `getBlockById` and
//! `getLastFinalizedBlockId` answer), the block's bytes from the inscription. It signs the tips that the bytes of LEZ's
//! JSON-RPC give, and nothing where `lez_core` reports another hash, another block id or a status below final, or
//! where it refuses or stays silent.
// The lab's blocks are in the release candidates' layout, which the default build reads (as tests/lez_check.rs).
#![cfg(not(feature = "lez-0-4-0"))]
mod support;

use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

use ferrata_attestor::{
    final_tier, is_node_fault, AttestorState, FinalTier, LezCore, LezNode, LezSaved, LezServed, NodeAnswers,
};
use serde_json::{json, Value};
use support::*;

/// What the stand-in answers for one block id.
#[derive(Clone)]
enum Ans {
    /// lez_core's block JSON with this id, hash and `bedrock_status`.
    Block(u64, [u8; 32], &'static str),
    /// This text, as the module's reply.
    Raw(String),
    /// No reply: the call failed (the module refused it, or did not answer in time).
    Fail(String),
}

/// A stand-in for `lez_core` behind Logos Core's module call: the newest block, the blocks, and the calls made.
struct StandIn {
    newest: Result<String, String>,
    blocks: BTreeMap<u64, Ans>,
    calls: Vec<String>,
}

/// The lab chain's real blocks 186..=`last`, as lez_core reports them, each with `status`.
fn lab(last: u64, status: &'static str) -> StandIn {
    let a = lab_answers();
    StandIn {
        newest: Ok(last.to_string()),
        blocks: (186..=last).map(|id| (id, Ans::Block(id, carried_hash(&payload_of(&a, id)), status))).collect(),
        calls: Vec::new(),
    }
}

/// The same blocks as the bytes of LEZ's JSON-RPC `getBlock`, each `Finalized`.
fn lab_bytes(last: u64) -> BTreeMap<u64, Option<Vec<u8>>> {
    let a = lab_answers();
    (186..=last).map(|id| (id, Some(with_status(&payload_of(&a, id), FINALIZED)))).collect()
}

fn block_json(id: u64, hash: &[u8; 32], status: &str) -> String {
    json!({"block_id": id.to_string(), "hash": hex::encode(hash), "prev_block_hash": hex::encode([0u8; 32]),
           "timestamp": 0, "bedrock_status": status, "transactions": []})
    .to_string()
}

fn save_dir(name: &str) -> PathBuf {
    let d = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("lez-core-{name}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&d);
    d
}

/// The final tier read through the stand-in; its answers are saved under the returned directory.
fn read(
    a: &NodeAnswers,
    s: StandIn,
    state: Option<&AttestorState>,
    name: &str,
) -> (anyhow::Result<FinalTier>, Arc<Mutex<StandIn>>, PathBuf) {
    let s = Arc::new(Mutex::new(s));
    let s2 = s.clone();
    let dir = save_dir(name);
    let mut lez = LezCore::new(
        Box::new(move |m: &str, args: &Value| {
            let mut s = s2.lock().unwrap();
            s.calls.push(format!("{m}{args}"));
            match m {
                "getLastFinalizedBlockId" => s.newest.clone(),
                "getBlockById" => {
                    let id: u64 = args[0].as_str().expect("lez_core takes the id as a string").parse().unwrap();
                    match s.blocks.get(&id) {
                        None => Ok(String::new()), // lez_core's answer for a block it does not hold
                        Some(Ans::Block(got, hash, status)) => Ok(block_json(*got, hash, status)),
                        Some(Ans::Raw(r)) => Ok(r.clone()),
                        Some(Ans::Fail(e)) => Err(e.clone()),
                    }
                }
                other => Err(format!("the stand-in has no method {other}")),
            }
        }),
        &dir,
    )
    .unwrap();
    (final_tier(a, &mut lez, &channel(), state), s, dir)
}

/// The state of an attestor that signed the real 200 (as tests/lez_check.rs's).
fn signed_200() -> AttestorState {
    let mut earlier = answers_with_keys(&n3_keys());
    earlier.lib_slot = slot_of(&earlier, 200);
    AttestorState::of(&final_tier(&earlier, &mut lab_bytes(200), &channel(), None).unwrap())
}

#[test]
fn through_lez_core_the_same_tips_are_signed_as_through_the_blocks_bytes() {
    let a = answers_with_keys(&n3_keys());
    let st200 = signed_200();
    for (last, state) in [(202, None), (201, None), (202, Some(&st200))] {
        let by_bytes = final_tier(&a, &mut lab_bytes(last), &channel(), state).unwrap();
        let (t, s, dir) = read(&a, lab(last, "Finalized"), state, "same");
        let t = t.unwrap();
        assert_eq!((t.tip, t.first_block, &t.hashes), (by_bytes.tip, by_bytes.first_block, &by_bytes.hashes));
        assert_eq!(t.tip.tip_id, last);
        let calls = s.lock().unwrap().calls.clone();
        assert_eq!(calls.iter().filter(|c| c.starts_with("getLastFinalizedBlockId")).count(), 1, "{calls:?}");
        assert!(calls.iter().all(|c| !c.starts_with("getBlockById") || c.contains('"')), "ids as strings: {calls:?}");
        // The saved answers replay to the same tier.
        let replay = final_tier(&a, &mut LezSaved::new(&dir), &channel(), state).unwrap();
        assert_eq!((replay.tip, replay.hashes), (t.tip, t.hashes));
        let _ = fs::remove_dir_all(&dir);
    }
    // A block above the node's newest is one it does not hold: the tier ends at the newest.
    let mut s = lab(202, "Finalized");
    s.newest = Ok("201".into());
    let (t, calls, _) = read(&a, s, None, "newest");
    assert_eq!(t.unwrap().tip.tip_id, 201);
    assert!(!calls.lock().unwrap().calls.iter().any(|c| c.contains("\"202\"")), "202 is not asked for");
}

#[test]
fn another_hash_is_never_signed() {
    let a = answers_with_keys(&n3_keys());
    let st200 = signed_200();
    let other = |h: [u8; 32]| {
        let mut o = h;
        o[0] ^= 1;
        o
    };
    // The top block with another hash: the tip is the block below it.
    let mut s = lab(202, "Finalized");
    if let Some(Ans::Block(_, h, _)) = s.blocks.get_mut(&202) {
        *h = other(*h);
    }
    let (t, _, _) = read(&a, s, None, "hash-top");
    let t = t.unwrap();
    assert_eq!(t.tip.tip_id, 201);
    assert!(t.notes.iter().any(|n| n.contains("202..=202: inscribed, but not final in the LEZ node")), "{:?}", t.notes);
    // Every block with another hash: refused.
    let mut s = lab(202, "Finalized");
    for b in s.blocks.values_mut() {
        if let Ans::Block(_, h, _) = b {
            *h = other(*h);
        }
    }
    let (t, _, _) = read(&a, s, None, "hash-all");
    let e = t.unwrap_err();
    assert!(!is_node_fault(&e) && e.to_string().contains("none of the blocks inscribed"), "{e:#}");
    // The signed tip with another hash: another history, refused.
    let mut s = lab(202, "Finalized");
    if let Some(Ans::Block(_, h, _)) = s.blocks.get_mut(&200) {
        *h = other(*h);
    }
    let (t, _, _) = read(&a, s, Some(&st200), "hash-signed");
    let e = t.unwrap_err();
    assert!(!is_node_fault(&e) && e.to_string().contains("another history"), "{e:#}");
}

#[test]
fn another_block_id_is_a_fault_and_nothing_is_signed() {
    let a = answers_with_keys(&n3_keys());
    let lab_a = lab_answers();
    let st200 = signed_200();
    // 202 is asked first on a first read; 200, the signed tip, first with the state.
    for (id, state) in [(202, None), (200, Some(&st200))] {
        let mut s = lab(202, "Finalized");
        s.blocks.insert(id, Ans::Block(id + 1, carried_hash(&payload_of(&lab_a, id)), "Finalized"));
        let (t, _, _) = read(&a, s, state, "id");
        let e = t.unwrap_err();
        assert!(is_node_fault(&e), "{e:#}");
        assert!(format!("{e:#}").contains(&format!("getBlockById({id}) answered block {}", id + 1)), "{e:#}");
    }
    // Any LEZ node that serves a header of another block is a fault of the read itself.
    struct Liar;
    impl LezNode for Liar {
        fn block(&mut self, id: u64) -> anyhow::Result<Option<LezServed>> {
            Ok(Some(LezServed::Header { id: id + 1, hash: [0; 32], status: FINALIZED }))
        }
    }
    let e = final_tier(&a, &mut Liar, &channel(), None).unwrap_err();
    assert!(is_node_fault(&e) && format!("{e:#}").contains("answered block 203 for block 202"), "{e:#}");
}

#[test]
fn a_status_below_final_is_never_signed() {
    let a = answers_with_keys(&n3_keys());
    let st200 = signed_200();
    for status in ["Pending", "Safe"] {
        let (t, _, _) = read(&a, lab(202, status), None, "status");
        let e = t.unwrap_err();
        assert!(!is_node_fault(&e) && e.to_string().contains("holds none of the blocks inscribed"), "{status}: {e:#}");
        // The signed tip below final: refused.
        let mut s = lab(202, "Finalized");
        s.blocks.insert(200, Ans::Block(200, st200.last.tip_hash, status));
        let (t, _, _) = read(&a, s, Some(&st200), "status-signed");
        let e = t.unwrap_err();
        let want = if status == "Pending" { "(status 0)" } else { "(status 1)" };
        assert!(!is_node_fault(&e) && e.to_string().contains(want), "{status}: {e:#}");
        // The top block below final: the tip is the one below it.
        let mut s = lab(202, "Finalized");
        if let Some(Ans::Block(_, _, st)) = s.blocks.get_mut(&202) {
            *st = status;
        }
        let (t, _, _) = read(&a, s, None, "status-top");
        assert_eq!(t.unwrap().tip.tip_id, 201, "{status}");
    }
}

#[test]
fn lez_core_refusing_or_silent_is_a_fault_and_nothing_is_signed() {
    let a = answers_with_keys(&n3_keys());
    let st200 = signed_200();
    let cases: Vec<(&str, StandIn, &str)> = vec![
        (
            "the call refused",
            {
                let mut s = lab(202, "Finalized");
                s.blocks.insert(202, Ans::Fail("lez_core.getBlockById: refused".into()));
                s
            },
            "refused",
        ),
        (
            "silent",
            {
                let mut s = lab(202, "Finalized");
                s.blocks.insert(202, Ans::Fail("did not answer: Timeout".into()));
                s
            },
            "did not answer",
        ),
        (
            "nothing at a held id",
            {
                let mut s = lab(202, "Finalized");
                s.blocks.remove(&202);
                s
            },
            "answered nothing, though the node's newest block is 202",
        ),
        (
            "not JSON",
            {
                let mut s = lab(202, "Finalized");
                s.blocks.insert(202, Ans::Raw("<html>".into()));
                s
            },
            "not JSON",
        ),
        (
            "an unknown status",
            {
                let mut s = lab(202, "Finalized");
                s.blocks.insert(202, Ans::Block(202, [1; 32], "Parked"));
                s
            },
            "bedrock_status",
        ),
        (
            "no newest block",
            {
                let mut s = lab(202, "Finalized");
                s.newest = Ok(String::new());
                s
            },
            "lez_core runs no LEZ node",
        ),
        (
            "the newest block's call silent",
            {
                let mut s = lab(202, "Finalized");
                s.newest = Err("did not answer: Timeout".into());
                s
            },
            "getLastFinalizedBlockId: did not answer",
        ),
    ];
    for (what, s, want) in cases {
        for state in [None, Some(&st200)] {
            let blocks = s.blocks.clone();
            let newest = s.newest.clone();
            let (t, _, _) = read(&a, StandIn { newest, blocks, calls: Vec::new() }, state, "fault");
            let e = t.unwrap_err();
            assert!(is_node_fault(&e), "{what}: {e:#}");
            assert!(format!("{e:#}").contains(want), "{what}: {e:#}");
        }
    }
}
