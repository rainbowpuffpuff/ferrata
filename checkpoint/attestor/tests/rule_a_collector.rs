//! Rule (A)'s collector (`ferrata_attestor::rule_a::Collector`) against a stand-in zone and a stand-in Logos Blockchain
//! node on a local port (RFP-022 U.1): one vault from its genesis state through a candidate, its finalisation and the
//! next candidate, each input the very bytes the one-off builder makes; what is not there yet told apart from what is
//! wrong; a zone that replaces blocks before they are final; a folder that outlives a crash. The zone is
//! `tests/rule_a_standin.rs`'s: 4 test keys (t = 3), burns in block 2.
#![cfg(feature = "lez-0-4-0")]

use std::collections::BTreeMap;
use std::fs;
use std::io::{Read as _, Write as _};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use anyhow::Result;
use ferrata_attestor::rule_a::{
    build, burn_messages, channel_inscriptions, config_from_params, load_blocks, parent_state, standin_keys, Ask, Collector,
    Genesis, NotYet, RangeAnswer, RangeReader, RangeSource, StandIn, Want,
};
use ferrata_attestor::sha256;
use serde_json::{json, Value};

const PROVER: [u8; 20] = [0x72; 20];
const NONCE: [u8; 32] = [0x42; 32];
/// Block 1's L1 slot: blocks 1 to 5 lie in the collector's window 0..=4999, block 6 is at 5,000.
const SLOT0: u64 = 4_700;
/// The stand-in chain's start: `SLOT0` seconds before block 1 (2026-12-18 13:20:00 UTC).
const GENESIS_TIME: &str = "2026-12-18T12:01:40Z";

type Blocks = BTreeMap<u64, Vec<u8>>;

fn data() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data")
}

fn read(p: &Path) -> Value {
    serde_json::from_slice(&fs::read(p).unwrap()).unwrap()
}

fn seeded(what: &str) -> [u8; 32] {
    sha256(format!("ferrata rulea stand-in {what}").as_bytes())
}

fn params() -> Value {
    read(&data().join("rule-a-standin/params.json"))
}

fn standin() -> StandIn {
    let bridge = params()["lezConfig"]["bridgeHeader"].as_str().unwrap().trim_start_matches("0x").to_string();
    StandIn {
        template: load_blocks(&data().join("rule-a-15706/blocks.txt")).unwrap().remove(&15706).unwrap(),
        keys: standin_keys(4),
        channel: seeded("channel"),
        digest: seeded("fork digest"),
        bridge: hex::decode(bridge).unwrap().try_into().unwrap(),
        payer: seeded("payer"),
        start_ms: 1_797_600_000_000,
        slot0: SLOT0,
    }
}

/// The zone of `n` blocks: the file's four burns in block 2, its first burn again in block `more`, an Echo in `echo`.
fn zone(n: u64, more: Option<u64>, echo: Option<(u64, [u8; 32])>) -> (Blocks, Vec<Value>) {
    let messages = burn_messages(&read(&data().join("rule-a-standin/burns.json"))).unwrap();
    let mut burns: Vec<(u64, Vec<u8>)> = messages.iter().cloned().map(|m| (2, m)).collect();
    burns.extend(more.map(|at| (at, messages[0].clone())));
    standin().zone(n, &burns, echo).unwrap()
}

/// What the one-off builder makes of the same zone.
fn direct(z: &(Blocks, Vec<Value>), parent_tip: u64, tip: u64, echo_nonce: [u8; 32]) -> Value {
    let (config, s) = (config_from_params(&params()).unwrap(), standin());
    let v = s.view(&seeded("configuration"), 900);
    let (ins, configs) = channel_inscriptions(&z.1, &config.channel_id, &config.bedrock_genesis_id).unwrap();
    let genesis = parent_state(1, &z.0[&1], v.keys().unwrap(), 900, seeded("configuration")).unwrap();
    let parent = ferrata_attestor::rule_a::replay_parent(&config, genesis, &z.0, parent_tip).unwrap();
    let ask =
        Ask { t0: parent_tip, tip, echo_nonce, prover: PROVER, allow_short: false, max_support: None, config_seen: vec![] };
    build(&config, parent, &z.0, &ins, &configs, &ask).unwrap().1
}

/// The stand-in's two servers: the zone (a [`RangeSource`]) and the node (HTTP, as the collector's curl reads it).
#[derive(Clone)]
struct World(Arc<Mutex<Inner>>);

struct Inner {
    blocks: Blocks,
    events: Vec<Value>,
    lib: u64,
    /// `from-to` of each getBlockRange and blocks_range call.
    lez_calls: Vec<String>,
    l1_calls: Vec<String>,
}

impl World {
    fn new(z: (Blocks, Vec<Value>), lib: u64) -> (Self, String) {
        let w = Self(Arc::new(Mutex::new(Inner {
            blocks: z.0,
            events: z.1,
            lib,
            lez_calls: Vec::new(),
            l1_calls: Vec::new(),
        })));
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let served = w.clone();
        std::thread::spawn(move || {
            for stream in listener.incoming() {
                let Ok(mut s) = stream else { return };
                let (mut request, mut chunk) = (Vec::new(), [0u8; 4096]);
                while !request.windows(4).any(|w| w == b"\r\n\r\n") {
                    match s.read(&mut chunk) {
                        Ok(n) if n > 0 => request.extend_from_slice(&chunk[..n]),
                        _ => break,
                    }
                }
                let text = String::from_utf8_lossy(&request).into_owned();
                let body = served.answer(text.split(' ').nth(1).unwrap_or_default());
                let _ = write!(s, "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len());
            }
        });
        (w, url)
    }

    fn set(&self, z: (Blocks, Vec<Value>), lib: u64) {
        let mut i = self.0.lock().unwrap();
        (i.blocks, i.events, i.lib) = (z.0, z.1, lib);
    }

    fn answer(&self, path: &str) -> String {
        let mut i = self.0.lock().unwrap();
        let s = standin();
        let tip = i.events.last().unwrap()["block"]["header"]["slot"].as_u64().unwrap() + 30;
        let v = match path.split('?').next().unwrap() {
            "/chain/fork" => json!({ "fork_digest": hex::encode(s.digest) }),
            "/cryptarchia/info" => json!({ "cryptarchia_info": { "slot": tip, "lib_slot": i.lib, "state": "Online" } }),
            "/time/info" => {
                json!({ "genesis_time": GENESIS_TIME, "era_timings": { "0": { "slot_duration_ms": 1000 } } })
            }
            "/cryptarchia/blocks_range" => {
                let number = |k: &str| -> u64 {
                    path.split(['?', '&']).find_map(|p| p.strip_prefix(k)).unwrap().parse().unwrap()
                };
                let (from, to) = (number("slot_from="), number("slot_to="));
                i.l1_calls.push(format!("{from}-{to}"));
                let slot = |e: &&Value| e["block"]["header"]["slot"].as_u64().unwrap();
                return i.events.iter().filter(|e| (from..=to).contains(&slot(e))).map(|e| format!("{e}\n")).collect();
            }
            p if p == format!("/channel/{}", hex::encode(s.channel)) => {
                s.view(&seeded("configuration"), 900).channel
            }
            p => panic!("the node was asked {p}"),
        };
        v.to_string()
    }

    fn calls(&self) -> (Vec<String>, Vec<String>) {
        let mut i = self.0.lock().unwrap();
        (std::mem::take(&mut i.lez_calls), std::mem::take(&mut i.l1_calls))
    }
}

impl RangeSource for World {
    fn range(&mut self, from: u64, to: u64) -> Result<RangeAnswer> {
        let mut i = self.0.lock().unwrap();
        i.lez_calls.push(format!("{from}-{to}"));
        Ok(RangeAnswer::Blocks((from..=to).map(|id| i.blocks.get(&id).cloned()).collect()))
    }
    fn head(&mut self) -> Result<u64> {
        Ok(*self.0.lock().unwrap().blocks.keys().last().unwrap())
    }
}

fn genesis(blocks: &Blocks) -> Genesis {
    let keys = standin().view(&seeded("configuration"), 900).keys().unwrap();
    let s = parent_state(1, &blocks[&1], keys.clone(), 900, seeded("configuration")).unwrap();
    Genesis { t0: 1, keys, posting_timeframe: 900, config_tip: seeded("configuration"), state: s.digest() }
}

/// A folder of the test's own, gone with it.
struct Folder(PathBuf);

impl Folder {
    fn new(name: &str) -> Self {
        let d = std::env::temp_dir().join(format!("ferrata-collector-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        Self(d)
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn open(dir: &Path, w: &World, url: &str, g: &Genesis) -> Result<Collector<World>> {
    let config = config_from_params(&params()).unwrap();
    Collector::open(dir, config, url, RangeReader::new(w.clone(), 64), g, PROVER, vec![])
}

fn digest(v: &Value) -> [u8; 32] {
    hex::decode(v["newState"].as_str().unwrap().trim_start_matches("0x")).unwrap().try_into().unwrap()
}

/// The reason something cannot be built yet.
fn not_yet(r: Result<(Vec<u8>, Value)>) -> String {
    let e = r.unwrap_err();
    e.downcast_ref::<NotYet>().unwrap_or_else(|| panic!("an error, not a delay: {e:#}")).to_string()
}

fn wrong(r: Result<(Vec<u8>, Value)>) -> String {
    let e = r.unwrap_err();
    assert!(e.downcast_ref::<NotYet>().is_none(), "a delay, not an error: {e:#}");
    format!("{e:#}")
}

#[test]
fn a_vault_goes_through_candidate_finalisation_and_the_next_candidate() {
    const FINAL: u64 = 1_000_000;
    let (w, url) = World::new(zone(4, None, None), FINAL);
    let (folder, g) = (Folder::new("round-trip"), genesis(&zone(4, None, None).0));
    let mut c = open(&folder.0, &w, &url, &g).unwrap();
    let candidate = |burns| Want::Candidate { burns };

    // Four blocks: no block has blocks of three other keys after it.
    let why = not_yet(c.round(&g.state, &candidate(1)));
    assert!(why.contains("no LEZ block after 1") && why.contains("read up to 4"), "{why}");

    // Five: block 2 has. The same bytes as the one-off builder's.
    w.set(zone(5, None, None), FINAL);
    let (input, meta) = c.round(&g.state, &candidate(4)).unwrap();
    let want = direct(&zone(5, None, None), 1, 2, [0; 32]);
    assert_eq!((&meta["inputSha256"], &meta["journal"]), (&want["inputSha256"], &want["journal"]));
    assert_eq!(format!("0x{}", hex::encode(sha256(&input))), want["inputSha256"]);
    assert_eq!((&meta["tipId"], &meta["burnCount"], &meta["finality"]["inscriptions"][0]["finalOnL1"]), (&json!(2), &json!(4), &json!(true)));
    let why = not_yet(c.round(&g.state, &candidate(5)));
    assert!(why.contains("counts 4 of the 5 burns"), "{why}");

    // The candidate is on the vault, and its wait over: the second proof, step by step.
    let new_state = digest(&meta);
    let second = |nonce| Want::Finalization { tip: 2, new_state, nonce };
    let why = not_yet(c.round(&g.state, &second(NONCE)));
    assert!(why.contains("carries Echo"), "{why}");
    let echo = Some((8, NONCE));
    w.set(zone(10, None, echo), FINAL);
    let why = not_yet(c.round(&g.state, &second(NONCE)));
    assert!(why.contains("only 1 of the 3 support keys"), "{why}");
    w.set(zone(12, None, echo), SLOT0 + 59);
    let why = not_yet(c.round(&g.state, &second(NONCE)));
    assert!(why.contains("not final on Logos Blockchain yet"), "{why}");
    w.set(zone(12, None, echo), FINAL);
    let (_, meta) = c.round(&g.state, &second(NONCE)).unwrap();
    let want = direct(&zone(12, None, echo), 1, 2, NONCE);
    assert_eq!((&meta["inputSha256"], &meta["journal"], &meta["y"]), (&want["inputSha256"], &want["journal"], &json!(8)));
    assert_eq!(digest(&meta), new_state);
    // A candidate that is not the zone's state is no one's to finalise.
    let e = wrong(c.round(&g.state, &Want::Finalization { tip: 2, new_state: [9; 32], nonce: NONCE }));
    assert!(e.contains("is not the zone's state at its tip 2"), "{e}");

    // Final. A fifth burn, in block 14: the next candidate starts at the vault's new state, found by its digest.
    let after = zone(20, Some(14), echo);
    w.set((after.0.clone(), after.1.clone()), FINAL);
    let e = wrong(c.round(&[7; 32], &candidate(5)));
    assert!(e.contains("is the zone's at none of the LEZ blocks 1..=20"), "{e}");
    let (_, meta) = c.round(&new_state, &candidate(5)).unwrap();
    let want = direct(&after, 2, 17, [0; 32]);
    assert_eq!((&meta["inputSha256"], &meta["parentTipId"], &meta["tipId"]), (&want["inputSha256"], &json!(2), &json!(17)));
    assert_eq!((&meta["burnCount"], c.parent()), (&json!(5), (2, new_state)));
    // What was before that state is not kept.
    assert_eq!(load_blocks(&folder.0.join("blocks.txt")).unwrap().keys().copied().collect::<Vec<_>>(), (2..=20).collect::<Vec<_>>());
}

#[test]
fn a_round_reads_only_what_is_new_and_a_restart_goes_on() {
    let (w, url) = World::new(zone(8, None, None), 4_999);
    let (folder, g) = (Folder::new("restart"), genesis(&zone(8, None, None).0));
    let mut c = open(&folder.0, &w, &url, &g).unwrap();
    let want = Want::Candidate { burns: 4 };
    let (_, first) = c.round(&g.state, &want).unwrap();
    // Blocks 1 to 8 are at slots 4,700 to 5,120: the first window is final on the node, the second is not.
    assert_eq!(w.calls(), (vec!["1-1".into(), "2-8".into()], vec!["0-4999".into(), "5000-5150".into()]));
    w.set(zone(9, None, None), 4_999);
    c.round(&g.state, &want).unwrap();
    assert_eq!(w.calls(), (vec!["9-9".into()], vec!["5000-5210".into()]), "one new block; the final window is kept");
    drop(c);

    // A restart reads nothing it has; a line cut short by a crash is read again.
    let file = folder.0.join("blocks.txt");
    let text = fs::read_to_string(&file).unwrap();
    fs::write(&file, &text[..text.len() - 1_000]).unwrap();
    let mut c = open(&folder.0, &w, &url, &g).unwrap();
    assert_eq!((c.read_to(), c.parent()), (8, (1, g.state)));
    w.set(zone(8, None, None), 4_999);
    let (_, again) = c.round(&g.state, &want).unwrap();
    assert_eq!(again["inputSha256"], first["inputSha256"]);
    assert_eq!(w.calls().0, Vec::<String>::new());
    drop(c);
    // Without its blocks it reads them again from the state it kept.
    fs::remove_file(&file).unwrap();
    let mut c = open(&folder.0, &w, &url, &g).unwrap();
    assert_eq!(c.round(&g.state, &want).unwrap().1["inputSha256"], first["inputSha256"]);
    assert_eq!(w.calls().0, ["1-1", "2-8"]);

    // The folder is one vault's, and the genesis state is the vault's.
    let e = open(&folder.0, &w, &url, &Genesis { state: [1; 32], ..g.clone() }).err().unwrap().to_string();
    assert!(e.contains("another vault's collector"), "{e}");
    let mut keys = g.keys.clone();
    keys.swap(0, 1);
    let other = Folder::new("restart-2");
    let e = open(&other.0, &w, &url, &Genesis { keys, ..g.clone() }).err().unwrap().to_string();
    assert!(e.contains("not the vault's genesisState"), "{e}");
    // A parent whose contents were changed is not the one that was kept.
    let kept = folder.0.join("parent.json");
    let text = fs::read_to_string(&kept).unwrap().replace("\"burnCount\": 0", "\"burnCount\": 1");
    fs::write(&kept, text).unwrap();
    let e = format!("{:#}", open(&folder.0, &w, &url, &g).err().unwrap());
    assert!(e.contains("digest is not its contents'"), "{e}");
}

#[test]
fn a_zone_that_replaces_blocks_before_they_are_final_is_read_again() {
    // The zone as first served: 9 blocks, 6 to 9 not final yet. Then another block 7, and the zone goes on from it.
    let pending = |mut z: (Blocks, Vec<Value>), from: u64| {
        for (_, b) in z.0.range_mut(from..) {
            *b.last_mut().unwrap() = 0;
        }
        z
    };
    let (w, url) = World::new(pending(zone(9, None, None), 6), 1_000_000);
    let (folder, g) = (Folder::new("replaced"), genesis(&zone(9, None, None).0));
    let mut c = open(&folder.0, &w, &url, &g).unwrap();
    c.round(&g.state, &Want::Candidate { burns: 4 }).unwrap();
    w.calls();
    let changed = zone(12, Some(7), None);
    assert_ne!(changed.0[&7], zone(9, None, None).0[&7]);
    w.set((changed.0.clone(), changed.1.clone()), 1_000_000);
    let (_, meta) = c.round(&g.state, &Want::Candidate { burns: 5 }).unwrap();
    assert_eq!(meta["inputSha256"], direct(&changed, 1, 9, [0; 32])["inputSha256"]);
    assert_eq!(w.calls().0, ["10-12", "6-12"], "from the last final block on");
    // A block that was final when it was read cannot change: that is no zone to build on.
    w.set(zone(14, Some(5), None), 1_000_000);
    let e = wrong(c.round(&g.state, &Want::Candidate { burns: 5 }));
    assert!(e.contains("LEZ block 12, final when it was read, is not the zone's any more"), "{e}");
}
