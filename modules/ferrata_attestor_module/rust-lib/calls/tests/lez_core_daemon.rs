//! The attestor's daemon with its LEZ node read through Logos Core's `lez_core` (ADR 0075). Every round asks a stand-in
//! for the module call (`getLastFinalizedBlockId`, `getBlockById`, answered as lez_core 0.8.1 answers); the Logos
//! Blockchain node is the zone of four's recorded answers (checkpoint/attestor/runs/zone), served over HTTP. A
//! `lez_core` that reports another hash, another block id or a status below final, or that refuses or stays silent:
//! every round refused or in error, nothing signed, recorded or published. The honest one: the tip signed and
//! published, the calls counted. A round inside a held call: `stop` replies at once (`stopping`), and the loop ends
//! once the call returns. Its own test binary: the module call is installed once per process. The recorded zone is a
//! release candidate's: not for the LEZ v0.4.x build.
#![cfg(not(feature = "lez-0-4-0"))]

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicUsize, Ordering};
use std::sync::OnceLock;
use std::time::{Duration, Instant};

use ferrata_attestor::{devnet_lez_standin, hex_str, NodeAnswers};
use ferrata_attestor_calls::Daemon;
use serde_json::{json, Value};

const HONEST: u8 = 0;
const OTHER_HASH: u8 = 1;
const OTHER_ID: u8 = 2;
const SAFE: u8 = 3;
const REFUSING: u8 = 4;
const SILENT: u8 = 5;
const HELD: u8 = 6;

/// The zone's inscribed blocks by id: their hashes (all applied in a LEZ node, as the zone run's blocks were).
static BLOCKS: OnceLock<BTreeMap<u64, [u8; 32]>> = OnceLock::new();
static MODE: AtomicU8 = AtomicU8::new(HONEST);
static HOLD: AtomicBool = AtomicBool::new(true);
static ENTERED: AtomicUsize = AtomicUsize::new(0);

/// Logos Core's call of `lez_core`, as the mode has it answer.
fn stand_in(module: &str, method: &str, args: &Value, _timeout: Duration) -> Result<String, String> {
    assert_eq!(module, "lez_core");
    let blocks = BLOCKS.get().expect("the blocks are set first");
    match method {
        "getLastFinalizedBlockId" => Ok(blocks.keys().max().expect("blocks").to_string()),
        "getBlockById" => {
            let id: u64 = args[0].as_str().expect("the id as a string").parse().expect("a decimal id");
            let Some(hash) = blocks.get(&id) else { return Ok(String::new()) };
            match MODE.load(Ordering::SeqCst) {
                HELD => {
                    ENTERED.fetch_add(1, Ordering::SeqCst);
                    while HOLD.load(Ordering::SeqCst) {
                        std::thread::sleep(Duration::from_millis(10));
                    }
                    Err("the stand-in lez_core is away".into())
                }
                REFUSING => Err("lez_core.getBlockById: refused".into()),
                SILENT => Err("lez_core.getBlockById did not answer: Timeout".into()),
                mode => {
                    let mut h = *hash;
                    if mode == OTHER_HASH {
                        h[31] ^= 1;
                    }
                    let got = if mode == OTHER_ID { id + 1 } else { id };
                    let status = if mode == SAFE { "Safe" } else { "Finalized" };
                    Ok(json!({"block_id": got.to_string(), "hash": hex::encode(h), "prev_block_hash": hex::encode([0u8; 32]),
                              "timestamp": 0, "bedrock_status": status, "transactions": []})
                    .to_string())
                }
            }
        }
        other => Err(format!("the stand-in lez_core has no {other}")),
    }
}

fn repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../..")
}

fn call(f: fn(&str) -> String, r: Value) -> Value {
    serde_json::from_str(&f(&r.to_string())).unwrap()
}

fn until(what: &str, secs: u64, f: impl Fn() -> bool) {
    let t0 = Instant::now();
    while !f() {
        assert!(t0.elapsed() < Duration::from_secs(secs), "{what}: not within {secs} s");
        std::thread::sleep(Duration::from_millis(20));
    }
}

fn status(d: &Daemon) -> Value {
    serde_json::from_str(&d.status()).unwrap()
}

/// A Logos Blockchain node over HTTP serving saved answers (`GET` only: what `NodeAnswers::fetch` asks), as the calls
/// crate's own tests serve it.
fn serve_node(answers: &Path) -> String {
    use std::io::{BufRead as _, BufReader, Write as _};
    let info = fs::read(answers.join("info.json")).unwrap();
    let channel = fs::read(answers.join("channel.json")).unwrap();
    let blocks = NodeAnswers::load(answers).unwrap().blocks;
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut s) = stream else { continue };
            let mut r = BufReader::new(s.try_clone().unwrap());
            let mut line = String::new();
            if r.read_line(&mut line).is_err() {
                continue;
            }
            loop {
                let mut h = String::new();
                if r.read_line(&mut h).is_err() || h == "\r\n" || h.is_empty() {
                    break;
                }
            }
            let target = line.split_whitespace().nth(1).unwrap_or("").to_string();
            let body = if target == "/cryptarchia/info" {
                info.clone()
            } else if target.starts_with("/channel/") {
                channel.clone()
            } else if let Some(q) = target.strip_prefix("/cryptarchia/blocks?") {
                let get = |k: &str| -> u64 {
                    q.split('&')
                        .find_map(|kv| kv.strip_prefix(&format!("{k}=")))
                        .and_then(|v| v.parse().ok())
                        .unwrap_or(0)
                };
                let (from, to) = (get("slot_from"), get("slot_to"));
                let sel: Vec<&Value> = blocks
                    .iter()
                    .filter(|b| (from..=to).contains(&b["header"]["slot"].as_u64().unwrap_or(0)))
                    .collect();
                serde_json::to_vec(&sel).unwrap()
            } else {
                b"null".to_vec()
            };
            let head = format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                body.len()
            );
            let _ = s.write_all(head.as_bytes()).and_then(|()| s.write_all(&body));
        }
    });
    url
}

#[test]
fn the_daemon_reads_lez_through_lez_core_and_signs_only_what_it_reports_final() {
    let zone = repo().join("checkpoint/attestor/runs/zone");
    let dev = repo().join("../upstream/lez-v0.4.0-rc1/lez/configs/docker-all-in-one/devnet");
    if !dev.exists() || !zone.exists() {
        eprintln!("skipped: {} or {} missing", dev.display(), zone.display());
        return;
    }
    let answers = zone.join("answers");
    let recorded = NodeAnswers::load(&answers).unwrap();
    let channel = hex_str::<32>(&"01".repeat(32), "channel").unwrap();
    let standin = devnet_lez_standin(&recorded, &channel).unwrap();
    // The hash a LEZ block carries: bytes 40..72 (after its id and its parent's hash).
    let hashes =
        standin.iter().filter_map(|(id, b)| b.as_ref().map(|b| (*id, b[40..72].try_into().unwrap()))).collect();
    BLOCKS.set(hashes).unwrap();

    // Natively there is no Logos Core: a daemon on lez_core is refused at its start.
    let tmp = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("lez-core-daemon-{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).unwrap();
    let key = tmp.join("attestation-0.key");
    let k = call(ferrata_attestor_calls::keygen, json!({"out": key, "seed_label": "zone-attestation-0"}));
    let c = call(
        ferrata_attestor_calls::certify,
        json!({"channel_key_file": dev.join("seq-0/channel_signing_key"), "att_pub": k["public_key"],
               "deployment_file": zone.join("deployment.json")}),
    );
    assert_eq!(c["verdict"], "certified", "{c}");
    let from = recorded.blocks.iter().filter_map(|b| b["header"]["slot"].as_u64()).min().unwrap();
    let node = serve_node(&answers);
    let request = |name: &str, max_rounds: Option<u64>| {
        let w = tmp.join(name);
        let mut r = json!({"deployment_file": zone.join("deployment.json"), "cert": c["cert"], "att_key_file": key,
            "node": node, "lez": "lez_core", "work_dir": w.join("work"), "publish_dir": w.join("pub"),
            "state_file": w.join("state.json"), "poll_ms": 100, "slot_from": from});
        if let Some(m) = max_rounds {
            r["max_rounds"] = json!(m);
        }
        r.to_string()
    };
    let refused = Daemon::start(&request("native", Some(1))).err().expect("refused without Logos Core");
    assert!(refused.contains("lez lez_core needs Logos Core"), "{refused}");

    ferrata_attestor_calls::set_module_call(stand_in);
    // The one-shot `attest` leaves lez_core to the daemon.
    let one_shot = call(
        ferrata_attestor_calls::attest,
        json!({"deployment_file": zone.join("deployment.json"), "cert": c["cert"], "att_key_file": key,
               "node": node, "lez": "lez_core", "save_dir": tmp.join("one-shot"), "state_file": tmp.join("one-shot.json")}),
    );
    assert_eq!(one_shot["verdict"], "invalid_request", "{one_shot}");

    // Refusals and faults: two rounds each, nothing signed, recorded or published.
    let cases: [(&str, u8, &str, &str); 5] = [
        ("another hash", OTHER_HASH, "refused", "none of the blocks inscribed"),
        ("another block id", OTHER_ID, "error", "answered block"),
        ("a status below final", SAFE, "refused", "holds none of the blocks inscribed"),
        ("lez_core refusing", REFUSING, "error", "getBlockById: refused"),
        ("lez_core silent", SILENT, "error", "did not answer"),
    ];
    for (i, (what, mode, outcome, want)) in cases.into_iter().enumerate() {
        MODE.store(mode, Ordering::SeqCst);
        let name = format!("case-{i}");
        let d = Daemon::start(&request(&name, Some(2))).unwrap();
        until(what, 60, || status(&d)["running"] == json!(false));
        let s = status(&d);
        assert_eq!((s["rounds"].clone(), s["attested"].clone()), (json!(2), json!(0)), "{what}: {s}");
        let last = &s["last_round"];
        assert_eq!(last["outcome"], outcome, "{what}: {s}");
        assert!(last["error"].as_str().unwrap_or("").contains(want), "{what}: {s}");
        assert_eq!((last["lezVia"].clone(), last["bedrockVia"].clone()), (json!("lez_core"), json!("http")), "{what}");
        let published = fs::read_dir(tmp.join(&name).join("pub")).unwrap().count();
        assert_eq!(published, 0, "{what}: nothing published");
        assert!(!tmp.join(&name).join("state.json").exists(), "{what}: nothing signed, nothing recorded");
    }

    // The honest lez_core: the zone's final tip signed and published, every call through the installed call.
    MODE.store(HONEST, Ordering::SeqCst);
    let d = Daemon::start(&request("honest", Some(1))).unwrap();
    until("the honest round", 60, || status(&d)["running"] == json!(false));
    let s = status(&d);
    assert_eq!((s["rounds"].clone(), s["attested"].clone()), (json!(1), json!(1)), "{s}");
    let tip = s["last_attestation"]["tip_id"].as_u64().unwrap();
    assert_eq!(tip, *BLOCKS.get().unwrap().keys().max().unwrap(), "{s}");
    assert!(tmp.join("honest/pub").join(format!("att-{tip}.json")).exists());
    assert!(tmp.join("honest/state.json").exists());
    let calls = &s["moduleCalls"];
    assert!(calls["lez_core.getBlockById"].as_u64().unwrap() > 0, "{s}");
    assert!(calls["lez_core.getLastFinalizedBlockId"].as_u64().unwrap() >= 1, "{s}");
    assert_eq!(s["config"]["lezVia"], "lez_core");

    // A round inside a held call: stop replies at once, the loop ends when the call returns.
    MODE.store(HELD, Ordering::SeqCst);
    let mut d = Daemon::start(&request("held", None)).unwrap();
    until("the round inside the call", 60, || ENTERED.load(Ordering::SeqCst) > 0);
    let t0 = Instant::now();
    let stop: Value = serde_json::from_str(&d.stop()).unwrap();
    assert!(t0.elapsed() < Duration::from_secs(5), "stop waited for the loop: {:?}", t0.elapsed());
    assert_eq!(
        (stop["running"].clone(), stop["stopping"].clone(), stop["waits"].clone()),
        (json!(true), json!(true), json!(false)),
        "{stop}"
    );
    HOLD.store(false, Ordering::SeqCst);
    until("the loop's end", 30, || status(&d)["running"] == json!(false));
    assert!(!tmp.join("held/state.json").exists(), "the held round signed nothing");
    drop(d);
    let _ = fs::remove_dir_all(&tmp);
}
