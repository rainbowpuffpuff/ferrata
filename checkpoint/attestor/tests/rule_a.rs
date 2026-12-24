//! `ferrata_attestor::rule_a` (the `ferrata_rule_a` tool) over a real stretch of the public LEZ testnet
//! (testnet.lez.logos.co, LEZ v0.4.1, on the public Logos Blockchain 0.4.x network whose fork digest is
//! `c0ec1cf2…6bbf`): LEZ blocks 15702..=15713 as `getBlockRange` served them on 18 December 2026, and the L1 blocks
//! (from our own node's block stream) that carry those blocks' inscriptions on channel `04…04`, each kept with only its
//! channel transactions (`tests/data/rule-a-15706/`). The channel's key set then was its configuration `64941f56…`
//! (5 keys, t = 4); block 15706 was inscribed by `09f5…`, and the other four keys inscribed 15707, 15708, 15710 and
//! 15713. Rule (A) over T0 = 15702, T = 15706 is accepted natively; the same input was proven with checkpoint_lez040.
#![cfg(feature = "lez-0-4-0")]

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use anyhow::Result;
use ferrata_attestor::rule_a::{
    build, channel_inscriptions, config_from_params, explorer_tx_as_node, inscription_of, load_blocks, load_node_events,
    parent_state, Ask, ConfigSeen, Ins, NodeView, RangeAnswer, RangeReader, RangeSource, GROW_AFTER,
};
use serde_json::Value;

const T0: u64 = 15702;
const TIP: u64 = 15706;
/// The relayer named as the checkpoint-fee recipient (out/sepolia2/addresses.md).
const PROVER: &str = "727d18759b2F120e228275D00a9690450E896cfD";
/// What `ferrata_rule_a build` gave for this span, and checkpoint_lez040 proved (out/rulea/runs/span-15706).
const INPUT_SHA256: &str = "0x938d9216112e03896fe12702d60f6bd47171ce29c8132f3659f9229202fdc5bf";
const JOURNAL_SHA256: &str = "0x397e7802cc4e6da957887efdbe9d5cd93a2f83043e343dfcee1e8e695993098c";
const PARENT_STATE: &str = "0xa74ce5a1507c8d45201efa9cb1534e8364e17f475e292167eb6bf76e3393f7dc";
const NEW_STATE: &str = "0xebd203395dd86926f0610d922dee2c7c75707f80d5be63f8e652ae21e4a83e3e";

fn dir() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data/rule-a-15706")
}

fn json(p: &Path) -> Value {
    serde_json::from_slice(&fs::read(p).unwrap()).unwrap()
}

fn view() -> NodeView {
    let d = dir().join("node-view");
    let fork = json(&d.join("chain-fork.json"));
    NodeView {
        fork_digest: hex32(fork["fork_digest"].as_str().unwrap()),
        info: json(&d.join("cryptarchia-info.json")),
        time: json(&d.join("time-info.json")),
        channel: json(&d.join("channel.json")),
    }
}

fn hex32(s: &str) -> [u8; 32] {
    hex::decode(s.trim_start_matches("0x")).unwrap().try_into().unwrap()
}

fn prover() -> [u8; 20] {
    hex::decode(PROVER).unwrap().try_into().unwrap()
}

struct Span {
    config: checkpoint_core::state::Config,
    blocks: BTreeMap<u64, Vec<u8>>,
    ins: BTreeMap<u64, Vec<Ins>>,
    configs: Vec<ConfigSeen>,
    view: NodeView,
}

fn span() -> Span {
    let config = config_from_params(&json(&dir().join("params.json"))).unwrap();
    let view = view();
    assert_eq!(view.fork_digest, config.bedrock_genesis_id, "the parameters name the node's fork digest");
    let blocks = load_blocks(&dir().join("blocks.txt")).unwrap();
    let events = load_node_events(&dir().join("l1")).unwrap();
    let (ins, configs) = channel_inscriptions(&events, &config.channel_id, &config.bedrock_genesis_id).unwrap();
    Span { config, blocks, ins, configs, view }
}

fn ask(max_support: Option<usize>, allow_short: bool) -> Ask {
    Ask { t0: T0, tip: TIP, echo_nonce: [0; 32], prover: prover(), allow_short, max_support, config_seen: Vec::new() }
}

fn run(s: &Span, blocks: &BTreeMap<u64, Vec<u8>>, a: &Ask) -> Result<(Vec<u8>, Value)> {
    let parent = parent_state(
        T0,
        &blocks[&T0],
        s.view.keys()?,
        s.view.posting_timeframe()?,
        s.view.config_tip_hash()?,
    )?;
    build(&s.config, parent, blocks, &s.ins, &s.configs, a)
}

#[test]
fn every_inscription_of_the_span_verifies_under_the_fork_digest() {
    let s = span();
    // 12 LEZ blocks, each inscribed once, each inscription's transaction hash reproduced from the fork digest and its
    // operations, and its Ed25519 signature checked as the guest checks it.
    assert_eq!(s.ins.keys().copied().collect::<Vec<_>>(), (T0..=15713).collect::<Vec<_>>());
    let keys = s.view.keys().unwrap();
    assert_eq!(keys.len(), 5);
    for (id, v) in &s.ins {
        assert_eq!(v.len(), 1, "LEZ block {id}: one inscription");
        assert!(keys.contains(&v[0].signer), "LEZ block {id}: an accredited key");
        let served = &s.blocks[id];
        let p = v[0].payload().unwrap();
        assert_eq!(&p[..p.len() - 1], &served[..served.len() - 1], "LEZ block {id}: the inscription is the served block");
    }
    assert!(s.configs.is_empty(), "no configuration op in the window");
}

#[test]
fn rule_a_accepts_the_public_span() {
    let s = span();
    let (bytes, meta) = run(&s, &s.blocks, &ask(None, false)).unwrap();
    assert_eq!(meta["native"], "accepted");
    assert_eq!(meta["n"], 5);
    assert_eq!(meta["need"], 4);
    assert_eq!(meta["have"], 4);
    assert_eq!(meta["y"], TIP);
    let support: Vec<u64> = meta["support"].as_array().unwrap().iter().map(|x| x["id"].as_u64().unwrap()).collect();
    assert_eq!(support, vec![15707, 15708, 15710, 15713]);
    assert_eq!(meta["t"]["producer"], "0x09f5c8bf61074ea79f2d298c8e963c007c2c9b44ee1729f72cde59508a1f5f7e");
    assert_eq!(meta["parentState"], PARENT_STATE);
    assert_eq!(meta["newState"], NEW_STATE);
    assert_eq!(meta["tipId"], TIP);
    assert_eq!(meta["burnCount"], 0);
    assert_eq!(meta["inputSha256"], INPUT_SHA256);
    assert_eq!(meta["journalSha256"], JOURNAL_SHA256);
    assert_eq!(bytes.len() as u64, meta["inputBytes"].as_u64().unwrap());
    // The journal: 18 words, the last naming the prover (post-F-1).
    let j = hex::decode(meta["journal"].as_str().unwrap().trim_start_matches("0x")).unwrap();
    assert_eq!(j.len(), 18 * 32);
    assert_eq!(&j[17 * 32 + 12..], &prover());
}

#[test]
fn three_of_the_four_support_keys_are_refused() {
    let s = span();
    let e = run(&s, &s.blocks, &ask(Some(3), false)).unwrap_err();
    assert!(format!("{e:#}").contains("only 3 of the 4 support keys"), "{e:#}");
    // Built anyway for a negative probe: the rule itself refuses it.
    let (_, meta) = run(&s, &s.blocks, &ask(Some(3), true)).unwrap();
    let native = meta["native"].as_str().unwrap();
    assert!(native.starts_with("refused: ") && native.contains("InsufficientSupport { have: 3, need: 4 }"), "{native}");
    assert_eq!(meta["have"], 3);
}

#[test]
fn a_forged_block_in_the_span_is_refused() {
    let s = span();
    // A transaction byte of block 15704 changed (a forged burn would change one so): its hash no longer links 15705.
    let mut forged = s.blocks.clone();
    let b = forged.get_mut(&15704).unwrap();
    let k = b.len() / 2;
    b[k] ^= 1;
    let e = run(&s, &forged, &ask(None, false)).unwrap_err();
    assert!(format!("{e:#}").contains("the rule refuses this input"), "{e:#}");
}

#[test]
fn a_configuration_change_inside_the_span_is_refused() {
    let mut s = span();
    let t_slot = s.ins[&TIP][0].slot;
    s.configs.push(ConfigSeen { slot: t_slot + 1, tx_hash: "00".repeat(32), payload: Value::Null });
    let e = run(&s, &s.blocks, &ask(None, false)).unwrap_err();
    assert!(format!("{e:#}").contains("configuration change"), "{e:#}");
}

/// A configuration op inside the span that `config_seen` names and that keeps every key of the parent state and its
/// posting timeframe is let through and recorded, not applied: the input and the journal are those of the span without
/// it. Named but dropping a key, or changing the timeframe, it still refuses; not named, it refuses as before.
#[test]
fn a_named_configuration_change_that_keeps_the_keys_is_recorded_not_applied() {
    let mut s = span();
    let t_slot = s.ins[&TIP][0].slot;
    let keys: Vec<String> = s.view.keys().unwrap().iter().map(hex::encode).collect();
    let timeframe = s.view.posting_timeframe().unwrap();
    let op = |keys: &[String], timeframe: u32| {
        serde_json::json!({"channel": "04".repeat(32), "parent": "11".repeat(32), "keys": keys,
            "posting_timeframe": timeframe, "posting_timeout": 150, "configuration_threshold": 4, "transfer_threshold": 4})
    };
    let tx = "ab".repeat(32);
    let mut more = keys.clone();
    more.push("cd".repeat(32));
    s.configs.push(ConfigSeen { slot: t_slot + 1, tx_hash: tx.clone(), payload: op(&more, timeframe) });
    let mut a = ask(None, false);
    let e = run(&s, &s.blocks, &a).unwrap_err();
    assert!(format!("{e:#}").contains("lies inside the span"), "{e:#}");
    a.config_seen = vec![format!("0x{}", tx.to_uppercase())];
    let (_, meta) = run(&s, &s.blocks, &a).unwrap();
    assert_eq!(meta["native"], "accepted");
    assert_eq!(meta["inputSha256"], INPUT_SHA256);
    assert_eq!(meta["journalSha256"], JOURNAL_SHA256);
    assert_eq!(meta["configSeen"][0]["tx"], tx);
    assert_eq!(meta["configSeen"][0]["applied"], false);
    assert_eq!(meta["configSeen"][0]["keys"].as_array().unwrap().len(), keys.len() + 1);
    s.configs[0].payload = op(&keys[1..], timeframe);
    let e = run(&s, &s.blocks, &a).unwrap_err();
    assert!(format!("{e:#}").contains("drops the parent state's key"), "{e:#}");
    s.configs[0].payload = op(&more, timeframe + 1);
    let e = run(&s, &s.blocks, &a).unwrap_err();
    assert!(format!("{e:#}").contains("posting timeframe"), "{e:#}");
}

#[test]
fn another_fork_digest_is_refused() {
    let s = span();
    let events = load_node_events(&dir().join("l1")).unwrap();
    let mut other = s.config.bedrock_genesis_id;
    other[0] ^= 1;
    let e = channel_inscriptions(&events, &s.config.channel_id, &other).unwrap_err();
    assert!(format!("{e:#}").contains("no framing after the fork digest"), "{e:#}");
}

#[test]
fn an_explorer_transaction_reads_as_the_nodes() {
    // A public inscription with its fee transfer, read from the explorer's transaction API in wave 1
    // (out/return/raw/explorer/tx-d3db7d7e.json): its hash is reproduced from the fork digest and its operations, and
    // its signature verifies by one of the channel's keys, as from our node.
    let tx = explorer_tx_as_node(&json(&dir().join("explorer-tx-d3db7d7e.json"))).unwrap();
    let s = span();
    let i = inscription_of(&tx, 0, "explorer", 0, &s.config.channel_id, &s.config.bedrock_genesis_id).unwrap();
    assert!(s.view.keys().unwrap().contains(&i.signer));
    assert!(hex::encode(i.tx_hash).starts_with("d3db7d7e3909bfbf"));
    assert!(i.lez_id > 21_000, "a LEZ block of 18 December: {}", i.lez_id);
}

/// Blocks from the fixture; any call over `cap` blocks refused as the zone's 10 MiB cap refuses (`-32008`).
struct Capped {
    blocks: BTreeMap<u64, Vec<u8>>,
    cap: u64,
    calls: Vec<(u64, u64)>,
}

impl RangeSource for Capped {
    fn range(&mut self, from: u64, to: u64) -> Result<RangeAnswer> {
        self.calls.push((from, to));
        if to - from + 1 > self.cap {
            return Ok(RangeAnswer::Refused("-32008 response too large".into()));
        }
        Ok(RangeAnswer::Blocks((from..=to).map(|i| self.blocks.get(&i).cloned()).collect()))
    }
    fn head(&mut self) -> Result<u64> {
        Ok(*self.blocks.keys().last().unwrap())
    }
}

#[test]
fn block_ranges_halve_under_the_cap_and_every_block_is_rehashed_and_linked() {
    let blocks = load_blocks(&dir().join("blocks.txt")).unwrap();
    let mut r = RangeReader::new(Capped { blocks: blocks.clone(), cap: 2, calls: Vec::new() }, 8);
    let got = r.read(T0, 15713).unwrap();
    assert_eq!(got, blocks);
    // 8 refused, 4 refused, then 2 at a time: six clean calls; after GROW_AFTER clean calls the span grows back to
    // 4, which is refused and halved again.
    assert_eq!(r.source.calls[..3], [(15702, 15709), (15702, 15705), (15702, 15703)]);
    assert!(r.log.iter().filter(|l| l.get("refused").is_some()).count() >= 2);
    assert!(r.source.calls.iter().all(|(a, b)| *a >= T0 && *b <= 15713));
    // A block that does not link (one byte of 15705's changed) is refused.
    let mut bad = blocks.clone();
    let b = bad.get_mut(&15705).unwrap();
    b[20] ^= 1;
    let mut r = RangeReader::new(Capped { blocks: bad, cap: 64, calls: Vec::new() }, 64);
    assert!(r.read(T0, 15713).is_err());
}

#[test]
fn block_ranges_grow_back_after_clean_calls() {
    let blocks = load_blocks(&dir().join("blocks.txt")).unwrap();
    // A cap that lifts after the first refusal: the span halves once, then doubles back after GROW_AFTER clean calls.
    struct Once {
        inner: Capped,
        refused: bool,
    }
    impl RangeSource for Once {
        fn range(&mut self, from: u64, to: u64) -> Result<RangeAnswer> {
            if !self.refused {
                self.refused = true;
                self.inner.calls.push((from, to));
                return Ok(RangeAnswer::Refused("-32008".into()));
            }
            self.inner.range(from, to)
        }
        fn head(&mut self) -> Result<u64> {
            self.inner.head()
        }
    }
    let src = Once { inner: Capped { blocks, cap: 64, calls: Vec::new() }, refused: false };
    let mut r = RangeReader::new(src, 2);
    r.read(T0, 15713).unwrap();
    let sizes: Vec<u64> = r.source.inner.calls.iter().map(|(a, b)| b - a + 1).collect();
    // 2 refused; GROW_AFTER calls of 1; then 2 again.
    assert_eq!(sizes[0], 2);
    assert!(sizes[1..=GROW_AFTER as usize].iter().all(|&n| n == 1), "{sizes:?}");
    assert_eq!(sizes[GROW_AFTER as usize + 1], 2, "{sizes:?}");
}
