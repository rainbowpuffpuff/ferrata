//! Rule (A)'s collector as the module runs it (RFP-022 U.1): the relayer's requests, files in its state directory,
//! answered with `checkpoint-input` jobs in its inbox. The zone and the Logos Blockchain node are the stand-ins of
//! `checkpoint/attestor/tests/rule_a_standin.rs` (4 test keys, burns in block 2), served on one local port: LEZ's
//! JSON-RPC and the node's HTTP API. What the inputs are is tested in `checkpoint/attestor/tests/rule_a_collector.rs`;
//! here: one job a request, handed over whole, remembered across a restart, and never made twice by itself.
#![cfg(feature = "lez-0-4-0")]

use std::collections::BTreeMap;
use std::fs;
use std::io::{Read as _, Write as _};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use ferrata_attestor::rule_a::{burn_messages, load_blocks, parent_state, standin_keys, StandIn};
use ferrata_attestor::sha256;
use ferrata_attestor_calls::Collector;
use serde_json::{json, Value};

const NONCE: [u8; 32] = [0x42; 32];
const PROVER: &str = "0x7272727272727272727272727272727272727272";

fn data(name: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../../checkpoint/attestor/tests/data").join(name)
}

fn read(p: &Path) -> Value {
    serde_json::from_slice(&fs::read(p).unwrap()).unwrap()
}

fn seeded(what: &str) -> [u8; 32] {
    sha256(format!("ferrata rulea stand-in {what}").as_bytes())
}

fn hx(b: &[u8]) -> String {
    format!("0x{}", hex::encode(b))
}

fn standin() -> StandIn {
    let params = read(&data("rule-a-standin/params.json"));
    let bridge = params["lezConfig"]["bridgeHeader"].as_str().unwrap().trim_start_matches("0x").to_string();
    StandIn {
        template: load_blocks(&data("rule-a-15706/blocks.txt")).unwrap().remove(&15706).unwrap(),
        keys: standin_keys(4),
        channel: seeded("channel"),
        digest: seeded("fork digest"),
        bridge: hex::decode(bridge).unwrap().try_into().unwrap(),
        payer: seeded("payer"),
        start_ms: 1_797_600_000_000,
        slot0: 4_700,
    }
}

type Zone = (BTreeMap<u64, Vec<u8>>, Vec<Value>);

fn zone(n: u64, echo: Option<(u64, [u8; 32])>) -> Zone {
    let burns: Vec<_> =
        burn_messages(&read(&data("rule-a-standin/burns.json"))).unwrap().into_iter().map(|m| (2, m)).collect();
    standin().zone(n, &burns, echo).unwrap()
}

/// Standard base64, as LEZ's RPC gives a block.
fn base64(b: &[u8]) -> String {
    const A: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    for c in b.chunks(3) {
        let n = u32::from(c[0]) << 16 | u32::from(*c.get(1).unwrap_or(&0)) << 8 | u32::from(*c.get(2).unwrap_or(&0));
        for i in 0..4 {
            out.push(if i <= c.len() { char::from(A[(n >> (18 - 6 * i) & 63) as usize]) } else { '=' });
        }
    }
    out
}

/// The zone's RPC and the node's API on one port.
fn serve(world: Arc<Mutex<Zone>>) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut s) = stream else { return };
            let (mut request, mut chunk) = (Vec::new(), [0u8; 4096]);
            let body = loop {
                let Ok(n) = s.read(&mut chunk) else { break Vec::new() };
                request.extend_from_slice(&chunk[..n]);
                if let Some(at) = request.windows(4).position(|w| w == b"\r\n\r\n") {
                    let head = String::from_utf8_lossy(&request[..at]).to_ascii_lowercase();
                    let length = head.lines().find_map(|l| l.strip_prefix("content-length:")?.trim().parse().ok());
                    if request.len() >= at + 4 + length.unwrap_or(0) {
                        break request[at + 4..].to_vec();
                    }
                }
                if n == 0 {
                    break Vec::new();
                }
            };
            let line = String::from_utf8_lossy(&request).lines().next().unwrap_or_default().to_string();
            let path = line.split(' ').nth(1).unwrap_or_default().to_string();
            let answer = answer(&world.lock().unwrap(), &path, &body);
            let _ = write!(s, "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{answer}", answer.len());
        }
    });
    url
}

fn answer(z: &Zone, path: &str, body: &[u8]) -> String {
    let slot = |e: &Value| e["block"]["header"]["slot"].as_u64().unwrap();
    let tip = slot(z.1.last().unwrap()) + 30;
    let v = match path.split('?').next().unwrap() {
        "/" => {
            let q: Value = serde_json::from_slice(body).unwrap();
            match q["method"].as_str().unwrap() {
                "getLastBlockId" => json!({ "result": z.0.keys().last() }),
                "getBlockRange" => {
                    let (from, to) = (q["params"][0].as_u64().unwrap(), q["params"][1].as_u64().unwrap());
                    json!({ "result": (from..=to).map(|i| z.0.get(&i).map(|b| base64(b))).collect::<Vec<_>>() })
                }
                m => panic!("the zone was asked {m}"),
            }
        }
        "/chain/fork" => json!({ "fork_digest": hex::encode(seeded("fork digest")) }),
        "/cryptarchia/info" => json!({ "cryptarchia_info": { "slot": tip, "lib_slot": tip, "state": "Online" } }),
        "/time/info" => {
            json!({ "genesis_time": "2026-12-18T12:01:40Z", "era_timings": { "0": { "slot_duration_ms": 1000 } } })
        }
        "/cryptarchia/blocks_range" => {
            let number =
                |k: &str| -> u64 { path.split(['?', '&']).find_map(|p| p.strip_prefix(k)).unwrap().parse().unwrap() };
            let window = number("slot_from=")..=number("slot_to=");
            return z.1.iter().filter(|e| window.contains(&slot(e))).map(|e| format!("{e}\n")).collect();
        }
        p if p.starts_with("/channel/") => standin().view(&seeded("configuration"), 900).channel,
        p => panic!("the node was asked {p}"),
    };
    v.to_string()
}

/// The status once `test` holds for it.
fn when(c: &Collector, what: &str, test: impl Fn(&Value) -> bool) -> Value {
    let start = Instant::now();
    loop {
        let s: Value = serde_json::from_str(&c.status()).unwrap();
        if test(&s) {
            return s;
        }
        assert!(start.elapsed() < Duration::from_secs(40), "{what}: {s:#}");
        std::thread::sleep(Duration::from_millis(20));
    }
}

#[test]
fn the_relayers_requests_are_answered_with_one_job_each() {
    let root = std::env::temp_dir().join(format!("ferrata-collector-module-{}", std::process::id()));
    let _ = fs::remove_dir_all(&root);
    let (state, inbox) = (root.join("relayer"), root.join("relayer/inbox"));
    fs::create_dir_all(&state).unwrap();
    let world = Arc::new(Mutex::new(zone(5, None)));
    let url = serve(world.clone());

    // The vault's deployment files: its parameters, and the block and keys it started from.
    let s = standin();
    let keys = s.view(&seeded("configuration"), 900).keys().unwrap();
    let blocks = zone(5, None).0;
    let genesis = parent_state(1, &blocks[&1], keys.clone(), 900, seeded("configuration")).unwrap().digest();
    let mut params = read(&data("rule-a-standin/params.json"));
    params["genesisState"] = json!(hx(&genesis));
    let identity = json!({ "tip": { "id": 1 }, "channel": {
        "keys": keys.iter().map(|k| hx(k)).collect::<Vec<_>>(), "postingTimeframe": 900,
        "configTipHash": hx(&seeded("configuration")) } });
    let request = json!({
        "relayer_state": state, "work_dir": root.join("collector"), "node": url, "lez": url, "params": params,
        "identity": identity, "prover": PROVER, "poll_ms": 30, "pace_ms": 0,
    })
    .to_string();
    let missing = Collector::start(&json!({ "relayer_state": root.join("none") }).to_string()).err().unwrap();
    assert!(missing.contains("invalid_request"), "{missing}");

    let c = Collector::start(&request).unwrap();
    when(&c, "nothing is asked for", |s| s["rounds"].as_u64() > Some(1) && s["last_round"]["outcome"] == "idle");
    assert!(!inbox.exists() && !root.join("collector/zone").exists(), "nothing is read for nothing");

    // Burns the vault has not counted: a candidate's job.
    let ask = |v: Value, name: &str| fs::write(state.join(name), v.to_string()).unwrap();
    ask(json!({ "burns": 4, "accepted": 0, "finalState": hx(&genesis) }), "needs-checkpoint.json");
    let made = when(&c, "a candidate's job", |s| s["built"] == 1);
    assert_eq!((&made["last_job"]["job"], &made["last_job"]["burnCount"]), (&json!("checkpoint-2.json"), &json!(4)));
    let job = read(&inbox.join("checkpoint-2.json"));
    assert_eq!((&job["kind"], job.get("beaconIndex")), (&json!("checkpoint-input"), None));
    let input = hex::decode(job["input"].as_str().unwrap().trim_start_matches("0x")).unwrap();
    assert_eq!(json!(hx(&sha256(&input))), made["last_job"]["inputSha256"]);
    assert_eq!(job["journal"].as_str().unwrap().len(), 2 + 18 * 64, "the 18-word journal, which names the fees' recipient");
    // One request, one job, while the relayer proves it and after a restart of the collector.
    let with_the_relayer = |s: &Value| s["last_round"]["reason"].as_str().is_some_and(|r| r.contains("is with the relayer"));
    when(&c, "the job is with the relayer", with_the_relayer);
    drop(c);
    let c = Collector::start(&request).unwrap();
    assert_eq!(when(&c, "the same after a restart", with_the_relayer)["built"], 0);

    // The candidate is on the vault, its wait over: the second proof waits for the Echo, then for the other keys.
    fs::create_dir_all(state.join("done")).unwrap();
    fs::rename(inbox.join("checkpoint-2.json"), state.join("done/checkpoint-2.json")).unwrap();
    when(&c, "done, the request still there", |s| s["last_round"]["reason"].as_str().is_some_and(|r| r.contains("is done")));
    let new_state = made["last_job"]["newState"].clone();
    ask(
        json!({ "newState": new_state, "tipId": 2, "beaconIndex": 1, "nonce": hx(&NONCE), "finalState": hx(&genesis) }),
        "needs-finalization.json",
    );
    fs::remove_file(state.join("needs-checkpoint.json")).unwrap();
    let waits = |text: &'static str| move |s: &Value| s["last_round"]["reason"].as_str().is_some_and(|r| r.contains(text));
    when(&c, "no Echo yet", waits("carries Echo"));
    *world.lock().unwrap() = zone(10, Some((8, NONCE)));
    when(&c, "too few keys after the Echo", waits("of the 3 support keys"));
    *world.lock().unwrap() = zone(12, Some((8, NONCE)));
    let made = when(&c, "the second proof's job", |s| s["built"] == 1);
    let job = read(&inbox.join("finalize-2-1.json"));
    assert_eq!((&job["beaconIndex"], &made["last_job"]["newState"]), (&json!(1), &new_state));
    assert_eq!(&job["journal"].as_str().unwrap()[2 + 12 * 64..2 + 13 * 64], hex::encode(NONCE), "it echoes the beacon");
    assert_eq!(made["errors"], 0);

    // Refused by the relayer: said, and not made again until the operator says so.
    fs::create_dir_all(state.join("refused")).unwrap();
    fs::rename(inbox.join("finalize-2-1.json"), state.join("refused/finalize-2-1.json")).unwrap();
    let s = when(&c, "refused", waits("the relayer refused finalize-2-1.json"));
    assert!(s["last_round"]["reason"].as_str().unwrap().contains("last.json"), "{s:#}");
    fs::remove_file(root.join("collector/last.json")).unwrap();
    when(&c, "made again on the operator's word", |s| s["built"] == 2);
    assert!(inbox.join("finalize-2-1.json").exists());

    // The request is gone: the next one is a new one.
    fs::remove_file(state.join("needs-finalization.json")).unwrap();
    when(&c, "nothing is asked for any more", |s| s["last_round"]["outcome"] == "idle");
    assert!(!root.join("collector/last.json").exists());
    // A state the zone does not have: an error each round, and no job.
    ask(json!({ "burns": 4, "accepted": 0, "finalState": hx(&[9; 32]) }), "needs-checkpoint.json");
    let s = when(&c, "another chain's vault", |s| s["errors"].as_u64() > Some(1));
    assert!(s["last_round"]["error"].as_str().unwrap().contains("is the zone's at none of the LEZ blocks"), "{s:#}");
    drop(c);
    assert_eq!(fs::read_dir(&inbox).unwrap().count(), 1);
    let _ = fs::remove_dir_all(&root);
}
