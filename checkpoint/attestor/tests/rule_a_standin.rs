//! The stand-in zone of `ferrata_rule_a standin`: rule (A)'s Echo and finalisation rehearsed without a LEZ node or an
//! L1 node (out/rulea/runs/standin-burn, proven with checkpoint_lez040 and finalised on an anvil fork of Sepolia).
//! 4 test keys from public seeds (t = 3), the stand-in's own fork digest and channel, the public run's bridge program
//! id, blocks made from the real empty block 15706 of the public zone (`tests/data/rule-a-15706`), and in block 2 the 4
//! burns `ferrata-e2e crown-synthetic` made for the stand-in vault (`tests/data/rule-a-standin/burns.json`). Block `id`
//! is produced and inscribed by key `id mod 4`, so T = 2 is key 2's.
//!
//! The candidate (T0 = 1, T = 2, echo nonce 0) and the finalisation (the same T, `Echo{nonce}` in block 8, support after
//! it) are both accepted natively and give the same new state, and the checkpoint core's burn root is the bridge core's.
#![cfg(feature = "lez-0-4-0")]

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use anyhow::Result;
use ferrata_attestor::rule_a::{
    build, burn_messages, channel_inscriptions, config_from_params, load_blocks, parent_state, standin_keys, Ask, StandIn,
};
use ferrata_attestor::sha256;
use serde_json::Value;

/// The relayer named as the checkpoint-fee recipient (out/sepolia2/addresses.md).
const PROVER: &str = "727d18759b2F120e228275D00a9690450E896cfD";
/// A beacon's nonce (any nonzero value: the native rule does not see the vault).
const NONCE: [u8; 32] = [0x42; 32];

fn data() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data")
}

fn json(p: &Path) -> Value {
    serde_json::from_slice(&fs::read(p).unwrap()).unwrap()
}

fn hex32(s: &str) -> [u8; 32] {
    hex::decode(s.trim_start_matches("0x")).unwrap().try_into().unwrap()
}

/// The binary's defaults: SHA-256("ferrata rulea stand-in <what>").
fn seeded(what: &str) -> [u8; 32] {
    sha256(format!("ferrata rulea stand-in {what}").as_bytes())
}

fn params() -> Value {
    json(&data().join("rule-a-standin/params.json"))
}

fn standin() -> StandIn {
    let template = load_blocks(&data().join("rule-a-15706/blocks.txt")).unwrap().remove(&15706).unwrap();
    StandIn {
        template,
        keys: standin_keys(4),
        channel: seeded("channel"),
        digest: seeded("fork digest"),
        bridge: hex32(params()["lezConfig"]["bridgeHeader"].as_str().unwrap()),
        payer: seeded("payer"),
        start_ms: 1_797_600_000_000,
        slot0: 1_000,
    }
}

fn burns() -> Vec<(u64, Vec<u8>)> {
    burn_messages(&json(&data().join("rule-a-standin/burns.json"))).unwrap().into_iter().map(|m| (2, m)).collect()
}

/// The zone of `n` blocks (burns in block 2, `echo` as given), and rule (A) over T0 = 1, T = 2 asking `nonce`.
fn run(n: u64, echo: Option<(u64, [u8; 32])>, nonce: [u8; 32]) -> Result<(Value, BTreeMap<u64, Vec<u8>>)> {
    let z = standin();
    let config = config_from_params(&params())?;
    let (blocks, events) = z.zone(n, &burns(), echo)?;
    let view = z.view(&seeded("configuration"), 900);
    assert_eq!(view.fork_digest, config.bedrock_genesis_id, "the stand-in parameters name the stand-in digest");
    assert_eq!(z.channel, config.channel_id, "and its channel");
    let (ins, configs) = channel_inscriptions(&events, &config.channel_id, &config.bedrock_genesis_id)?;
    let parent = parent_state(1, &blocks[&1], view.keys()?, view.posting_timeframe()?, view.config_tip_hash()?)?;
    let prover = hex::decode(PROVER)?.try_into().unwrap();
    let ask = Ask { t0: 1, tip: 2, echo_nonce: nonce, prover, allow_short: false, max_support: None, config_seen: Vec::new() };
    let (_, meta) = build(&config, parent, &blocks, &ins, &configs, &ask)?;
    Ok((meta, blocks))
}

fn ids(meta: &Value) -> Vec<u64> {
    meta["support"].as_array().unwrap().iter().map(|x| x["id"].as_u64().unwrap()).collect()
}

fn word(meta: &Value, i: usize) -> Vec<u8> {
    let j = hex::decode(meta["journal"].as_str().unwrap().trim_start_matches("0x")).unwrap();
    j[i * 32..(i + 1) * 32].to_vec()
}

#[test]
fn the_candidate_counts_the_burns_of_block_2_as_the_bridge_core_does() {
    let (meta, _) = run(5, None, [0; 32]).unwrap();
    let file = json(&data().join("rule-a-standin/burns.json"));
    assert_eq!(meta["native"], "accepted");
    assert_eq!((meta["n"].as_u64(), meta["need"].as_u64()), (Some(4), Some(3)));
    assert_eq!(meta["y"], 2);
    assert_eq!(ids(&meta), vec![3, 4, 5]);
    assert_eq!(meta["burnCount"], 4);
    assert_eq!(meta["burnRoot"], file["burn_root"], "the checkpoint core's burn root is the bridge core's");
    assert_eq!(word(&meta, 12), vec![0u8; 32], "echo nonce 0: a candidate");
}

#[test]
fn the_finalisation_finds_the_echo_after_t_and_keeps_the_candidates_state() {
    let (candidate, cblocks) = run(5, None, [0; 32]).unwrap();
    let (fin, fblocks) = run(12, Some((8, NONCE)), NONCE).unwrap();
    for id in 1..=5 {
        assert_eq!(cblocks[&id], fblocks[&id], "block {id}: the candidate's bytes");
    }
    assert_eq!(fin["native"], "accepted");
    assert_eq!(fin["y"], 8);
    // After Y = 8: 9 (key 1), 10 (key 2, T's producer: not counted), 11 (key 3), 12 (key 0).
    assert_eq!(ids(&fin), vec![9, 11, 12]);
    assert_eq!(fin["newState"], candidate["newState"]);
    assert_eq!(fin["burnRoot"], candidate["burnRoot"]);
    assert_eq!(fin["tipId"], 2);
    assert_eq!(word(&fin, 12), NONCE.to_vec(), "the journal carries the beacon's nonce");
}

#[test]
fn an_echo_of_another_nonce_is_not_y() {
    let err = run(12, Some((8, NONCE)), [0x43; 32]).unwrap_err().to_string();
    assert!(err.contains("carries Echo"), "{err}");
}

#[test]
fn support_before_the_echo_does_not_count() {
    // Blocks 1..=10, the Echo in 8: after it only 9 (key 1) and 10 (T's producer), so 1 of the 3 keys.
    let err = run(10, Some((8, NONCE)), NONCE).unwrap_err().to_string();
    assert!(err.contains("only 1 of the 3 support keys"), "{err}");
}

#[test]
fn a_burn_file_whose_leaf_is_not_the_checkpoint_cores_is_refused() {
    let mut file = json(&data().join("rule-a-standin/burns.json"));
    file["burns"][1]["amount"] = Value::from(format!("0x{}", "00".repeat(31) + "01"));
    let err = burn_messages(&file).unwrap_err().to_string();
    assert!(err.contains("burn 1"), "{err}");
}
