//! The attestation side's monitor against real Sepolia data: the instance states of the R.7 stall test
//! (`lez/harness/tests/stall.rs`: the instance stalled at slot 11,549,664 and resumed at 11,608,192, written by
//! LEZ v0.4.0-rc1's state machine, `tests/fixtures/stall.json`), beacon providers on loopback serving the answers
//! Sepolia's public providers gave (publicnode's header at 11,549,664 from the attestation fixture, Lodestar's
//! genesis from `verify_checkpoint`'s recorded run, publicnode's root at 11,608,192 from the lab's record), and the
//! `attest-monitor` binary as an operator runs it.

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use ferrata_core::witness::CompactStore;
use ferrata_lez_wire::{instance_actor, InstanceState};
use lee_core::account::{Account, AccountId, ActorState};
use serde_json::{json, Value};

/// The binary: Cargo's `CARGO_BIN_EXE_attest-monitor`, else beside the test executable's `deps/`.
fn bin() -> PathBuf {
    option_env!("CARGO_BIN_EXE_attest-monitor").map(PathBuf::from).unwrap_or_else(|| {
        let exe = std::env::current_exe().unwrap();
        exe.parent().unwrap().parent().unwrap().join("attest-monitor")
    })
}

fn manifest() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn repo() -> PathBuf {
    manifest().join("../..")
}

fn scratch(name: &str) -> PathBuf {
    let d = manifest().join("target/test-scratch").join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

struct Fx {
    program: String,
    instance_id: String,
    stalled: Value,
    resumed: Value,
    ws_end: u64,
}

fn fx() -> Fx {
    let v: Value = serde_json::from_slice(&std::fs::read(manifest().join("tests/fixtures/stall.json")).unwrap()).unwrap();
    Fx {
        program: v["program"].as_str().unwrap().into(),
        instance_id: v["instance_id"].as_str().unwrap().into(),
        stalled: v["stalled"].clone(),
        resumed: v["resumed"].clone(),
        ws_end: v["ws_end_slot_of_stalled"].as_u64().unwrap(),
    }
}

fn state_of(v: &Value) -> InstanceState {
    borsh::from_slice(&hex::decode(v["instance_state"].as_str().unwrap().trim_start_matches("0x")).unwrap()).unwrap()
}

fn write_state(dir: &Path, name: &str, s: &InstanceState) -> PathBuf {
    let p = dir.join(name);
    std::fs::write(&p, format!("0x{}\n", hex::encode(borsh::to_vec(s).unwrap()))).unwrap();
    p
}

/// Lodestar's `/eth/v1/beacon/genesis` answer for Sepolia, as `verify_checkpoint`'s live run recorded it.
fn sepolia_genesis() -> String {
    let rec: Value = serde_json::from_slice(
        &std::fs::read(repo().join("modules/ferrata_attest_module/rust-lib/calls/tests/fixtures/verify-checkpoint-sepolia.record.json"))
            .unwrap(),
    )
    .unwrap();
    rec.as_array()
        .unwrap()
        .iter()
        .find(|r| r["url"].as_str().is_some_and(|u| u.ends_with("/eth/v1/beacon/genesis")))
        .map(|r| r["response"].as_str().expect("the recorded answer").to_string())
        .expect("a recorded genesis answer")
}

/// publicnode's `/eth/v1/beacon/headers/11549664` answer, from the attestation fixture.
fn header_11549664() -> String {
    String::from_utf8(
        std::fs::read(repo().join("crates/ferrata-spectests/fixtures/sepolia-attest-2026-11-10/beacon_header_11549664_second.json"))
            .unwrap(),
    )
    .unwrap()
}

/// publicnode's root at 11,608,192, as the lab's session of 18 Nov 2026 20:17Z recorded it.
fn root_11608192() -> String {
    let v: Value = serde_json::from_slice(
        &std::fs::read(repo().join("lez/lab/results/sessions/20261118T201706Z/fetch-sepolia.json")).unwrap(),
    )
    .unwrap();
    assert_eq!(v["finality_finalized_slot"].as_u64(), Some(11_608_192));
    v["second_provider_finalized_root"].as_str().unwrap().to_string()
}

fn header_json(root: &str, slot: u64) -> String {
    json!({ "execution_optimistic": false, "finalized": true,
            "data": { "root": root, "canonical": true, "header": { "message": { "slot": slot.to_string() } } } })
    .to_string()
}

/// The root in a header answer, with its last byte changed.
fn other_root(answer: &str) -> String {
    let v: Value = serde_json::from_str(answer).unwrap();
    let mut b = hex::decode(v["data"]["root"].as_str().unwrap().trim_start_matches("0x")).unwrap();
    b[31] ^= 0x5a;
    format!("0x{}", hex::encode(b))
}

type Routes = Arc<Mutex<HashMap<String, (u16, String)>>>;
type Post = Arc<dyn Fn(&str) -> String + Send + Sync>;

/// A loopback HTTP server answering GETs from `routes` (404 otherwise) and POSTs with `post` (the request body in,
/// the answer out).
struct Server {
    url: String,
    routes: Routes,
}

impl Server {
    fn start(routes: Vec<(String, u16, String)>, post: Option<Post>) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let routes: Routes = Arc::new(Mutex::new(routes.into_iter().map(|(p, c, b)| (p, (c, b))).collect()));
        let r = routes.clone();
        std::thread::spawn(move || {
            for stream in listener.incoming() {
                let Ok(mut stream) = stream else { continue };
                let mut reader = BufReader::new(stream.try_clone().unwrap());
                let mut line = String::new();
                if reader.read_line(&mut line).is_err() {
                    continue;
                }
                let mut len = 0usize;
                loop {
                    let mut h = String::new();
                    if reader.read_line(&mut h).is_err() || h == "\r\n" || h.is_empty() {
                        break;
                    }
                    if let Some(v) = h.to_ascii_lowercase().strip_prefix("content-length:") {
                        len = v.trim().parse().unwrap_or(0);
                    }
                }
                let mut body = vec![0; len];
                let _ = reader.read_exact(&mut body);
                let mut parts = line.split_whitespace();
                let (method, path) = (parts.next().unwrap_or(""), parts.next().unwrap_or("").to_string());
                let (code, text) = if method == "POST" {
                    match &post {
                        Some(f) => (200, f(&String::from_utf8_lossy(&body))),
                        None => (405, String::new()),
                    }
                } else {
                    r.lock().unwrap().get(&path).cloned().unwrap_or((404, json!({"code": 404, "message": "NOT_FOUND"}).to_string()))
                };
                let _ = write!(
                    stream,
                    "HTTP/1.1 {code} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{text}",
                    text.len()
                );
            }
        });
        Self { url, routes }
    }

    fn set(&self, path: &str, code: u16, body: String) {
        self.routes.lock().unwrap().insert(path.into(), (code, body));
    }
}

/// A beacon provider: `genesis`, the header at `slot` (`header` answer, or 404 when `None`), finalized at `finalized`.
fn provider(genesis: &str, slot: u64, header: Option<String>, finalized: u64) -> Server {
    let mut routes = vec![
        ("/eth/v1/beacon/genesis".to_string(), 200, genesis.to_string()),
        ("/eth/v1/beacon/headers/finalized".to_string(), 200, header_json("0x00", finalized)),
    ];
    if let Some(h) = header {
        routes.push((format!("/eth/v1/beacon/headers/{slot}"), 200, h));
    }
    Server::start(routes, None)
}

struct Out {
    code: i32,
    report: Value,
    stderr: String,
}

fn check(args: &[String]) -> Out {
    let out = Command::new(bin()).arg("check").args(args).output().unwrap();
    let stdout = String::from_utf8_lossy(&out.stdout);
    let stderr = String::from_utf8_lossy(&out.stderr).into_owned();
    let report = serde_json::from_str(&stdout).unwrap_or_else(|e| panic!("{e}: {stdout}\n{stderr}"));
    Out { code: out.status.code().unwrap_or(-1), report, stderr }
}

fn kinds(report: &Value) -> Vec<String> {
    report["alerts"].as_array().unwrap().iter().map(|a| a["kind"].as_str().unwrap().to_string()).collect()
}

fn args(state: &Path, providers: &[&Server], now_s: u64) -> Vec<String> {
    let mut a = vec!["--state".to_string(), format!("file:{}", state.display()), "--now".into(), now_s.to_string()];
    for (i, p) in providers.iter().enumerate() {
        a.extend(["--provider".to_string(), format!("p{i}={}", p.url)]);
    }
    a
}

fn secs(ms: &Value) -> u64 {
    ms.as_u64().unwrap() / 1000
}

#[test]
fn healthy_when_three_providers_confirm_the_finalized_header() {
    let f = fx();
    let d = scratch("healthy");
    let state = write_state(&d, "stalled.hex", &state_of(&f.stalled));
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let o = check(&args(&state, &ps.iter().collect::<Vec<_>>(), secs(&f.stalled["time_ms"]) + 60));
    assert_eq!(o.code, 0, "{}\n{}", o.report, o.stderr);
    assert_eq!(o.report["divergence"], "confirmed");
    assert_eq!(kinds(&o.report), Vec::<String>::new());
    assert_eq!(o.report["finalized_slot"].as_u64(), Some(slot));
    assert_eq!(o.report["lag_s"].as_u64(), Some(64 * 12));
    println!("healthy: {}", o.report["providers"]);
}

#[test]
fn the_r7_stall_raises_the_stall_and_half_weak_subjectivity_alarms_and_the_resume_clears_them() {
    let f = fx();
    let d = scratch("stall");
    let (s0, s1) = (f.stalled["finalized_slot"].as_u64().unwrap(), f.resumed["finalized_slot"].as_u64().unwrap());
    let now = secs(&f.resumed["time_ms"]);
    let g = sepolia_genesis();
    // Ethereum has finalized 11,608,192; the instance still holds 11,549,664.
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, s0, Some(header_11549664()), s1)).collect();
    let stalled = write_state(&d, "stalled.hex", &state_of(&f.stalled));
    let o = check(&args(&stalled, &ps.iter().collect::<Vec<_>>(), now));
    assert_eq!(o.code, 20, "{}", o.report);
    assert_eq!(o.report["divergence"], "confirmed", "a stalled instance is not a diverged one");
    assert_eq!(kinds(&o.report), vec!["instance-stalled", "ws-half"]);
    assert_eq!(o.report["lag_s"].as_u64(), Some((s1 - s0) * 12));
    println!("stalled: lag {} s, age {} s, ws half at slot {}, end at {}", o.report["lag_s"], o.report["age_s"], o.report["ws_half_slot"], o.report["ws_end_slot"]);

    // After the resume (the outstanding updates submitted at that time), the same providers: no alarm.
    for p in &ps {
        p.set(&format!("/eth/v1/beacon/headers/{s1}"), 200, header_json(&root_11608192(), s1));
    }
    let resumed = write_state(&d, "resumed.hex", &state_of(&f.resumed));
    let o = check(&args(&resumed, &ps.iter().collect::<Vec<_>>(), now));
    assert_eq!(o.code, 0, "{}", o.report);
    assert_eq!(o.report["divergence"], "confirmed", "the resumed header is publicnode's canonical root");
    assert_eq!(o.report["finalized_root"].as_str(), Some(root_11608192().as_str()));
}

#[test]
fn past_the_weak_subjectivity_period_the_instance_must_be_replaced() {
    let f = fx();
    let d = scratch("ws-expired");
    let s = state_of(&f.stalled);
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..2).map(|_| provider(&g, slot, Some(header_11549664()), f.ws_end + 10)).collect();
    let now = s.config.genesis_time + f.ws_end * s.config.seconds_per_slot + 60;
    let o = check(&args(&write_state(&d, "s.hex", &s), &ps.iter().collect::<Vec<_>>(), now));
    assert_eq!(o.code, 20);
    assert!(kinds(&o.report).contains(&"ws-expired".to_string()), "{}", o.report);
    assert!(!kinds(&o.report).contains(&"ws-half".to_string()));
}

/// What a captured committee leaves: the instance holds a finalized header no provider has at that slot.
fn forged(s: &InstanceState) -> InstanceState {
    let mut store = CompactStore::decode(&s.store).unwrap();
    store.finalized.state_root[0] ^= 1;
    InstanceState { store: store.encode(), ..s.clone() }
}

#[test]
fn a_forged_finalized_header_is_called_diverged_and_runs_the_consumers_freeze_hook() {
    let f = fx();
    let d = scratch("diverged");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let state = write_state(&d, "forged.hex", &forged(&state_of(&f.stalled)));
    let freeze = d.join("freeze-requests.jsonl");
    let log = d.join("alerts.jsonl");
    let mut a = args(&state, &ps.iter().collect::<Vec<_>>(), secs(&f.stalled["time_ms"]) + 60);
    a.extend([
        "--alert-cmd".into(),
        format!("cat >> {}", freeze.display()),
        "--alert-cmd-level".into(),
        "critical".into(),
        "--alert-log".into(),
        log.display().to_string(),
    ]);
    let o = check(&a);
    assert_eq!(o.code, 20, "{}", o.report);
    assert_eq!(o.report["divergence"], "diverged");
    assert_eq!(kinds(&o.report), vec!["instance-diverged"]);
    let lines: Vec<Value> =
        std::fs::read_to_string(&freeze).unwrap().lines().map(|l| serde_json::from_str(l).unwrap()).collect();
    assert_eq!(lines.len(), 1, "the freeze hook ran once, for the critical alert");
    assert_eq!(lines[0]["kind"], "instance-diverged");
    assert_eq!(lines[0]["instance"].as_str(), Some(f.instance_id.as_str()));
    assert_eq!(lines[0]["providers"].as_array().unwrap().len(), 3);
    assert_eq!(std::fs::read_to_string(&log).unwrap().lines().count(), 1);
    println!("freeze hook got: {}", lines[0]);
}

/// The forged instance's finalized root, as a provider colluding with the forger reports it.
fn forged_root(forged_state: &InstanceState) -> String {
    format!("0x{}", hex::encode(CompactStore::decode(&forged_state.store).unwrap().finalized.hash_tree_root()))
}

fn names(alert: &Value, field: &str) -> Vec<String> {
    alert[field].as_array().unwrap().iter().map(|n| n.as_str().unwrap().to_string()).collect()
}

#[test]
fn one_colluding_provider_cannot_hide_a_divergence_from_the_freeze_hook() {
    let f = fx();
    let d = scratch("colluder");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let now = secs(&f.stalled["time_ms"]) + 60;
    let forged_state = forged(&state_of(&f.stalled));
    let fstate = write_state(&d, "f.hex", &forged_state);
    let honest = [
        provider(&g, slot, Some(header_11549664()), slot + 64),
        provider(&g, slot, Some(header_11549664()), slot + 64),
    ];
    let colluders = [
        provider(&g, slot, Some(header_json(&forged_root(&forged_state), slot)), slot + 64),
        provider(&g, slot, Some(header_json(&forged_root(&forged_state), slot)), slot + 64),
    ];
    // A captured committee's forged header, two honest providers and one that colludes with the forger, wired as
    // the README says (the freeze tool at level critical): the alarm is critical and the freeze tool runs, once.
    let freeze = d.join("freeze-requests.jsonl");
    let mut a = args(&fstate, &[&honest[0], &honest[1], &colluders[0]], now);
    a.extend(["--alert-cmd".into(), format!("cat >> {}", freeze.display()), "--alert-cmd-level".into(), "critical".into()]);
    let o = check(&a);
    assert_eq!(o.code, 20, "{}", o.report);
    assert_eq!(o.report["divergence"], "diverged");
    assert_eq!(kinds(&o.report), vec!["instance-diverged"]);
    let lines: Vec<Value> =
        std::fs::read_to_string(&freeze).unwrap().lines().map(|l| serde_json::from_str(l).unwrap()).collect();
    assert_eq!(lines.len(), 1, "the freeze hook ran once");
    assert_eq!(lines[0]["kind"], "instance-diverged");
    assert_eq!(names(&lines[0], "providers"), vec!["p0", "p1"], "the honest providers, which disagree");
    assert_eq!(names(&lines[0], "agreeing"), vec!["p2"], "the colluder, named");
    println!("colluder: freeze hook got {}", lines[0]);
    // Two colluders of three: one honest provider still raises it (the default, --diverge-at 1).
    let o = check(&args(&fstate, &[&honest[0], &colluders[0], &colluders[1]], now));
    assert_eq!((o.code, o.report["divergence"].as_str()), (20, Some("diverged")), "{}", o.report);
    // The stated limit: when every provider that answers colludes, the forgery is not visible to the monitor.
    let o = check(&args(&fstate, &[&colluders[0], &colluders[1]], now));
    assert_eq!((o.code, o.report["divergence"].as_str()), (0, Some("confirmed")), "{}", o.report);
}

#[test]
fn the_divergence_rule_one_liar_raises_it_by_default_and_not_with_diverge_at_2() {
    let f = fx();
    let d = scratch("liar");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let now = secs(&f.stalled["time_ms"]) + 60;
    let honest = header_11549664();
    let lie = header_json(&other_root(&honest), slot);
    let ps = [
        provider(&g, slot, Some(honest.clone()), slot + 64),
        provider(&g, slot, Some(honest.clone()), slot + 64),
        provider(&g, slot, Some(lie), slot + 64),
    ];
    let state = write_state(&d, "s.hex", &state_of(&f.stalled));
    let with = |a: Vec<String>, n: &str| -> Vec<String> { a.into_iter().chain(["--diverge-at".to_string(), n.to_string()]).collect() };
    // A healthy instance, two honest providers and a liar. By default any disagreeing provider raises the alarm (a
    // false freeze costs a pause); the alert names the liar and the two that agree.
    let o = check(&args(&state, &ps.iter().collect::<Vec<_>>(), now));
    assert_eq!((o.code, o.report["divergence"].as_str()), (20, Some("diverged")), "{}", o.report);
    let alert = &o.report["alerts"][0];
    assert_eq!((names(alert, "providers"), names(alert, "agreeing")), (vec!["p2".to_string()], vec!["p0".to_string(), "p1".to_string()]));
    // --diverge-at 2: one liar cannot raise it, only a warning.
    let o = check(&with(args(&state, &ps.iter().collect::<Vec<_>>(), now), "2"));
    assert_eq!((o.code, o.report["divergence"].as_str()), (10, Some("contested")), "{}", o.report);
    assert_eq!(kinds(&o.report), vec!["providers-disagree"]);
    // --diverge-at 2 on a forged instance: one colluder of three cannot hide it (two honest still disagree) ...
    let forged_state = forged(&state_of(&f.stalled));
    let fstate = write_state(&d, "f.hex", &forged_state);
    let colluder = |_: usize| provider(&g, slot, Some(header_json(&forged_root(&forged_state), slot)), slot + 64);
    let (c0, c1) = (colluder(0), colluder(1));
    let o = check(&with(args(&fstate, &[&ps[0], &ps[1], &c0], now), "2"));
    assert_eq!((o.code, o.report["divergence"].as_str()), (20, Some("diverged")), "{}", o.report);
    // ... two of three can (f > n - diverge_at): the rule the README states.
    let o = check(&with(args(&fstate, &[&ps[0], &c0, &c1], now), "2"));
    assert_eq!((o.code, o.report["divergence"].as_str()), (10, Some("contested")), "{}", o.report);
    // --diverge-at 0 is refused (a usage error), and so is --min-agreeing 0 (it would confirm with no provider counted).
    let out = Command::new(bin()).arg("check").args(with(args(&state, &[&ps[0]], now), "0")).output().unwrap();
    assert_eq!(out.status.code(), Some(2));
    let zero_agreeing: Vec<String> = args(&state, &[&ps[0]], now).into_iter().chain(["--min-agreeing".to_string(), "0".to_string()]).collect();
    let out = Command::new(bin()).arg("check").args(zero_agreeing).output().unwrap();
    assert_eq!(out.status.code(), Some(2), "{}", String::from_utf8_lossy(&out.stderr));
    // A liar cannot raise the stall alarm alone: the stall is measured against the median of three finalized slots.
    let far = provider(&g, slot, Some(honest), slot + 1_000_000);
    let o = check(&args(&state, &[&ps[0], &ps[1], &far], now));
    assert!(!kinds(&o.report).contains(&"instance-stalled".to_string()), "{}", o.report);
}

#[test]
fn the_stall_resists_one_lying_provider_with_three_providers_not_with_two() {
    let f = fx();
    let d = scratch("stall-median");
    let (s0, s1) = (f.stalled["finalized_slot"].as_u64().unwrap(), f.resumed["finalized_slot"].as_u64().unwrap());
    let now = secs(&f.resumed["time_ms"]);
    let g = sepolia_genesis();
    let state = write_state(&d, "stalled.hex", &state_of(&f.stalled));
    // Honest providers have finalized 11,608,192; a liar claims the instance's own slot as its finalized one.
    let honest = [provider(&g, s0, Some(header_11549664()), s1), provider(&g, s0, Some(header_11549664()), s1)];
    let liar = provider(&g, s0, Some(header_11549664()), s0);
    let o = check(&args(&state, &[&honest[0], &honest[1], &liar], now));
    assert!(kinds(&o.report).contains(&"instance-stalled".to_string()), "three providers: the liar cannot hide it: {}", o.report);
    // With two providers the lower finalized slot counts: the liar hides the stall (the README's stated limit).
    let o = check(&args(&state, &[&honest[0], &liar], now));
    assert!(!kinds(&o.report).contains(&"instance-stalled".to_string()), "{}", o.report);
    assert_eq!(o.report["chain_finalized_slot"].as_u64(), Some(s0));
}

#[test]
fn unreachable_and_wrong_chain_providers_are_not_counted() {
    let f = fx();
    let d = scratch("unavailable");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let honest = provider(&g, slot, Some(header_11549664()), slot + 64);
    let broken = provider(&g, slot, None, slot + 64);
    broken.set("/eth/v1/beacon/genesis", 503, "{}".into());
    // Mainnet's genesis, answering for the same slot with Sepolia's header: another chain, not counted.
    let mainnet_genesis = json!({"data": {"genesis_validators_root": "0x4b363db94e286120d76eb905340fdd4e54bfe9f06bf33ff6cf5ad27f511bfe95",
        "genesis_time": "1606824023", "genesis_fork_version": "0x00000000"}})
    .to_string();
    let other_chain = provider(&mainnet_genesis, slot, Some(header_11549664()), slot + 64);
    let closed = TcpListener::bind("127.0.0.1:0").unwrap();
    let down_url = format!("http://{}", closed.local_addr().unwrap());
    drop(closed);
    let state = write_state(&d, "s.hex", &state_of(&f.stalled));
    let mut a = args(&state, &[&honest, &broken, &other_chain], secs(&f.stalled["time_ms"]) + 60);
    a.extend(["--provider".into(), format!("down={down_url}"), "--timeout".into(), "3".into()]);
    let o = check(&a);
    assert_eq!(o.code, 10, "{}", o.report);
    assert_eq!(o.report["divergence"], "unconfirmed");
    let k = kinds(&o.report);
    assert_eq!(k.iter().filter(|k| *k == "provider-unavailable").count(), 2, "{k:?}");
    assert_eq!(k.iter().filter(|k| *k == "provider-wrong-chain").count(), 1, "{k:?}");
    assert!(k.contains(&"instance-unconfirmed".to_string()));
}

#[test]
fn a_provider_behind_the_instance_is_not_counted() {
    let f = fx();
    let d = scratch("behind");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let now = secs(&f.stalled["time_ms"]) + 60;
    let state = write_state(&d, "s.hex", &state_of(&f.stalled));
    // One honest provider and two that have finalized only up to 32 slots before the instance's header: they answer
    // 404 at its slot (a block they have not seen), which is not a disagreement. Counted, they would have raised a
    // false divergence (critical) by default.
    let honest = provider(&g, slot, Some(header_11549664()), slot + 64);
    let lagging = [provider(&g, slot, None, slot - 32), provider(&g, slot, None, slot - 32)];
    // And one that answers the slot but not what it has finalized: not counted either.
    let no_finalized = provider(&g, slot, Some(header_11549664()), slot + 64);
    no_finalized.set("/eth/v1/beacon/headers/finalized", 404, "{}".into());
    let o = check(&args(&state, &[&honest, &lagging[0], &lagging[1], &no_finalized], now));
    assert_eq!((o.code, o.report["divergence"].as_str()), (10, Some("unconfirmed")), "{}", o.report);
    let k = kinds(&o.report);
    assert_eq!(k.iter().filter(|k| *k == "provider-behind").count(), 2, "{k:?}");
    assert_eq!(k.iter().filter(|k| *k == "provider-unavailable").count(), 1, "{k:?}");
    assert!(!k.contains(&"instance-diverged".to_string()), "{k:?}");
    // Once they have finalized past the slot and still have no block there, they do disagree: the instance's header is
    // not on their chain.
    for p in &lagging {
        p.set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot + 64));
    }
    let o = check(&args(&state, &[&honest, &lagging[0], &lagging[1]], now));
    assert_eq!((o.code, o.report["divergence"].as_str()), (20, Some("diverged")), "{}", o.report);
}

#[test]
fn reads_the_instance_from_a_lez_sequencers_get_account() {
    let f = fx();
    let program = AccountId::new(hex::decode(f.program.trim_start_matches("0x")).unwrap().try_into().unwrap());
    let id: [u8; 32] = hex::decode(f.instance_id.trim_start_matches("0x")).unwrap().try_into().unwrap();
    let actor = instance_actor(program, &id);
    let state_bytes = borsh::to_vec(&state_of(&f.stalled)).unwrap();
    // The account as LEZ holds it, with the program's actor state, served as the sequencer's `getAccount` serves it.
    let account = Account::default().with_actor_state(actor.program_account_id, ActorState::from(state_bytes));
    let want = serde_json::to_value(actor.account_id).unwrap();
    let calls = Arc::new(Mutex::new(Vec::<Value>::new()));
    let seen = calls.clone();
    let seq = Server::start(
        vec![],
        Some(Arc::new(move |body: &str| {
            let req: Value = serde_json::from_str(body).unwrap();
            seen.lock().unwrap().push(req.clone());
            let result = if req["method"] == "getAccount" && req["params"][0] == want { serde_json::to_value(Some(&account)).unwrap() } else { Value::Null };
            json!({"jsonrpc": "2.0", "id": req["id"], "result": result}).to_string()
        })),
    );
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..2).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let mut a = vec![
        "--state".to_string(),
        format!("lez:{}", seq.url),
        "--program".into(),
        f.program.clone(),
        "--instance".into(),
        f.instance_id.clone(),
        "--now".into(),
        (secs(&f.stalled["time_ms"]) + 60).to_string(),
    ];
    for p in &ps {
        a.extend(["--provider".to_string(), p.url.clone()]);
    }
    let o = check(&a);
    assert_eq!(o.code, 0, "{}\n{}", o.report, o.stderr);
    assert_eq!(o.report["instance_id"].as_str(), Some(f.instance_id.as_str()));
    assert_eq!(o.report["divergence"], "confirmed");
    let c = calls.lock().unwrap();
    assert_eq!(c.len(), 1);
    assert_eq!(c[0]["method"], "getAccount");
    // An instance id the account does not hold: an error, exit 1.
    let mut wrong = a.clone();
    let i = wrong.iter().position(|x| x == "--instance").unwrap();
    wrong[i + 1] = format!("0x{}", "11".repeat(32));
    let out = Command::new(bin()).arg("check").args(&wrong).output().unwrap();
    assert_eq!(out.status.code(), Some(1), "{}", String::from_utf8_lossy(&out.stderr));
}

#[test]
fn the_daemon_alerts_on_change_recovers_and_stops_on_sigterm() {
    let f = fx();
    let d = scratch("daemon");
    let (s0, s1) = (f.stalled["finalized_slot"].as_u64().unwrap(), f.resumed["finalized_slot"].as_u64().unwrap());
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, s0, Some(header_11549664()), s1)).collect();
    for p in &ps {
        p.set(&format!("/eth/v1/beacon/headers/{s1}"), 200, header_json(&root_11608192(), s1));
    }
    let current = d.join("current.hex");
    std::fs::copy(write_state(&d, "stalled.hex", &state_of(&f.stalled)), &current).unwrap();
    let resumed = write_state(&d, "resumed.hex", &state_of(&f.resumed));
    let (log, status, seen) = (d.join("alerts.jsonl"), d.join("status.json"), d.join("seen.json"));
    let mut cmd = Command::new(bin());
    cmd.arg("watch")
        .args(["--state", &format!("cmd:cat {}", current.display())])
        .args(["--now", &secs(&f.resumed["time_ms"]).to_string(), "--interval", "1", "--repeat", "3600"])
        .args(["--alert-log", &log.display().to_string(), "--status-file", &status.display().to_string()])
        .args(["--state-file", &seen.display().to_string()]);
    for (i, p) in ps.iter().enumerate() {
        cmd.args(["--provider", &format!("p{i}={}", p.url)]);
    }
    let child = Daemon(Some(cmd.stdout(Stdio::piped()).stderr(Stdio::null()).spawn().unwrap()));
    let wait_for = |pred: &dyn Fn(&[Value]) -> bool| {
        for _ in 0..100 {
            let lines: Vec<Value> = std::fs::read_to_string(&log)
                .unwrap_or_default()
                .lines()
                .filter_map(|l| serde_json::from_str(l).ok())
                .collect();
            if pred(&lines) {
                return lines;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
        panic!("timed out: {}", std::fs::read_to_string(&log).unwrap_or_default());
    };
    let has = |lines: &[Value], kind: &str| lines.iter().any(|l| l["kind"] == kind);
    wait_for(&|l| has(l, "ws-half") && has(l, "instance-stalled"));
    std::thread::sleep(Duration::from_millis(2500));
    let lines = wait_for(&|l| has(l, "ws-half"));
    assert_eq!(lines.iter().filter(|l| l["kind"] == "ws-half").count(), 1, "a holding alert is not repeated within --repeat");
    // Someone submits the outstanding updates: the instance shows the resumed state.
    std::fs::copy(&resumed, &current).unwrap();
    let lines = wait_for(&|l| l.iter().filter(|x| x["kind"] == "recovered").count() >= 2);
    let cleared: Vec<&str> = lines.iter().filter(|l| l["kind"] == "recovered").map(|l| l["cleared"].as_str().unwrap()).collect();
    assert!(cleared.contains(&"ws-half") && cleared.contains(&"instance-stalled"), "{cleared:?}");
    let st: Value = serde_json::from_str(&std::fs::read_to_string(&status).unwrap()).unwrap();
    assert_eq!(st["finalized_slot"].as_u64(), Some(s1));
    // SIGTERM: the poll in hand ends, `stopped` is logged, exit 0.
    let (status_code, out) = child.stop();
    assert!(status_code.success(), "{status_code}");
    let summary: Value = serde_json::from_str(out.trim()).unwrap();
    assert!(summary["polls"].as_u64().unwrap() >= 3);
    let lines = wait_for(&|l| has(l, "stopped"));
    assert!(has(&lines, "started"));
    let seen: Value = serde_json::from_str(&std::fs::read_to_string(&seen).unwrap()).unwrap();
    assert_eq!(seen[s0.to_string()]["divergence"], "confirmed");
    assert_eq!(seen[s1.to_string()]["divergence"], "confirmed");
    println!("daemon: {} alerts; seen {}", lines.len(), seen);
}

#[test]
fn the_daemon_holds_a_divergence_through_an_outage_and_retries_a_failed_freeze_hook() {
    let f = fx();
    let d = scratch("outage");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let current = d.join("current.hex");
    let forged_file = write_state(&d, "forged.hex", &forged(&state_of(&f.stalled)));
    let healthy = write_state(&d, "healthy.hex", &state_of(&f.stalled));
    std::fs::copy(&forged_file, &current).unwrap();
    let (log, freeze, up) = (d.join("alerts.jsonl"), d.join("freeze-requests.jsonl"), d.join("freeze-tool-up"));
    // The consumer's freeze tool fails until `up` exists (a pager or a signer's service that is down).
    let tool = format!("test -e {} && cat >> {}", up.display(), freeze.display());
    let mut cmd = Command::new(bin());
    cmd.arg("watch")
        .args(["--state", &format!("cmd:cat {}", current.display())])
        .args(["--now", &(secs(&f.stalled["time_ms"]) + 60).to_string(), "--interval", "1", "--repeat", "3600", "--timeout", "3"])
        .args(["--alert-log", &log.display().to_string(), "--alert-cmd", &tool, "--alert-cmd-level", "critical"]);
    for (i, p) in ps.iter().enumerate() {
        cmd.args(["--provider", &format!("p{i}={}", p.url)]);
    }
    let child = Daemon(Some(cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap()));
    let lines = || -> Vec<Value> {
        std::fs::read_to_string(&log).unwrap_or_default().lines().filter_map(|l| serde_json::from_str(l).ok()).collect()
    };
    let wait_for = |what: &str, pred: &dyn Fn(&[Value]) -> bool| -> Vec<Value> {
        for _ in 0..150 {
            let l = lines();
            if pred(&l) {
                return l;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
        panic!("timed out waiting for {what}: {}", std::fs::read_to_string(&log).unwrap_or_default());
    };
    let count = |l: &[Value], kind: &str| l.iter().filter(|x| x["kind"] == kind).count();
    let recovered = |l: &[Value], kind: &str| l.iter().any(|x| x["kind"] == "recovered" && x["cleared"] == kind);
    let freeze_lines = || std::fs::read_to_string(&freeze).map(|t| t.lines().count()).unwrap_or(0);
    // 1. The divergence is raised; the freeze tool fails, so the alert is emitted again at the next polls, not only
    //    after --repeat (an hour); once the tool is up it takes the alert, once.
    wait_for("the divergence emitted twice", &|l| count(l, "instance-diverged") >= 2);
    assert_eq!(freeze_lines(), 0);
    std::fs::write(&up, "").unwrap();
    let l = wait_for("the freeze tool to take it", &|_| freeze_lines() == 1);
    let emitted = count(&l, "instance-diverged");
    // 2. The instance cannot be read for a while: `instance-unreadable`, and the divergence is held.
    std::fs::write(&current, "not a state\n").unwrap();
    wait_for("instance-unreadable", &|l| count(l, "instance-unreadable") >= 1);
    std::thread::sleep(Duration::from_millis(2500));
    // 3. Readable again, every provider down: no verdict, the divergence still held.
    for p in &ps {
        p.set("/eth/v1/beacon/genesis", 503, "{}".into());
    }
    std::fs::copy(&forged_file, &current).unwrap();
    wait_for("the providers down", &|l| count(l, "provider-unavailable") >= 3 && recovered(l, "instance-unreadable"));
    std::thread::sleep(Duration::from_millis(2500));
    let l = lines();
    assert!(!recovered(&l, "instance-diverged"), "an outage is not a recovery: {l:?}");
    assert_eq!(count(&l, "instance-diverged"), emitted, "held, and not emitted again within --repeat once delivered");
    assert_eq!(freeze_lines(), 1, "the freeze tool ran once after it came up");
    // 4. Providers back and the honest header in the forged one's place at its slot: the providers' alarms clear, but
    //    the forged header stays raised (only its own settled confirmation clears it; before the record was kept by
    //    slot and root, the honest header's confirmation did) and the honest one raises `instance-conflict`.
    for p in &ps {
        p.set("/eth/v1/beacon/genesis", 200, g.clone());
    }
    std::fs::copy(&healthy, &current).unwrap();
    let l = wait_for("the conflict", &|l| count(l, "instance-conflict") >= 1 && recovered(l, "provider-unavailable"));
    assert!(child.stop().0.success());
    assert!(!recovered(&l, "instance-diverged"), "another header at its slot is not a recovery: {l:?}");
    println!("outage: {} alerts, instance-diverged emitted {emitted} times (failed tool retried), freeze tool ran once for it", l.len());
}

/// The time (UNIX seconds) at which `slot` starts on the instance's chain.
fn slot_time(s: &InstanceState, slot: u64) -> u64 {
    s.config.genesis_time + slot * s.config.seconds_per_slot
}

fn read_lines(path: &Path) -> Vec<Value> {
    std::fs::read_to_string(path).unwrap_or_default().lines().filter_map(|l| serde_json::from_str(l).ok()).collect()
}

// ---- the second review's two tests (its finding N1), which measured the hole, kept with their
// setups and inverted: they now expect the critical alarm. A captured committee's forged finalized header at a slot the
// honest providers have not finalized yet (a forged finality update is accepted with any finalized slot up to LEZ's
// clock, so the forger can keep the instance ahead of honest finality, about two epochs behind the head). The same forged
// state as `a_forged_finalized_header_is_called_diverged_and_runs_the_consumers_freeze_hook`; only the providers'
// finalized slot differs.

/// Was `b2_forged_instance_ahead_of_every_providers_finality_raises_no_critical_alert` (it asserted exit 10).
#[test]
fn b2_forged_instance_ahead_of_every_providers_finality_raises_a_critical_alert() {
    let f = fx();
    let d = scratch("b2-ahead");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let now = secs(&f.stalled["time_ms"]) + 60;
    let fstate = write_state(&d, "f.hex", &forged(&state_of(&f.stalled)));
    for behind in [64u64, 1] {
        // Three honest providers: their canonical block at `slot` is the real one (served if asked), finalized up to
        // `behind` slots before the forged header.
        let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot - behind)).collect();
        let freeze = d.join(format!("freeze-{behind}.jsonl"));
        let mut a = args(&fstate, &honest.iter().collect::<Vec<_>>(), now);
        a.extend(["--alert-cmd".into(), format!("cat >> {}", freeze.display()), "--alert-cmd-level".into(), "critical".into()]);
        let o = check(&a);
        println!(
            "b2 forged header {behind} slot(s) ahead of 3 honest providers' finality: exit {}, divergence {}, ahead {}, alerts {:?}, freeze tool ran: {}",
            o.code,
            o.report["divergence"],
            o.report["ahead"],
            kinds(&o.report),
            freeze.exists()
        );
        // They already hold another block at the slot: counted as disagreeing although not final for them; and no
        // provider has finalized or holds the instance's header there, 852 s after its slot (past two epochs and the grace).
        assert_eq!(o.code, 20, "{}", o.report);
        assert_eq!(o.report["divergence"], "diverged");
        assert_eq!(o.report["ahead"], "ahead-of-providers");
        let k = kinds(&o.report);
        assert!(k.contains(&"instance-diverged".to_string()) && k.contains(&"instance-ahead".to_string()), "{k:?}");
        assert_eq!(k.iter().filter(|k| *k == "provider-behind").count(), 3, "{k:?}");
        let lines = read_lines(&freeze);
        assert_eq!(lines.iter().map(|l| l["kind"].as_str().unwrap()).collect::<Vec<_>>(), vec!["instance-diverged", "instance-ahead"], "the freeze tool ran");
        assert_eq!(names(&lines[0], "providers"), vec!["p0", "p1", "p2"]);
    }
}

/// The daemon: the forger's next finality update moves the instance ahead again before the providers finalize the
/// first forged slot; once they have finalized it (their root there is the real one), the first forged header is still
/// raised. Was `b2_daemon_never_rechecks_a_forged_header_once_the_instance_has_moved_ahead_again` (it asserted that no
/// `instance-diverged` was raised and the freeze tool never ran).
#[test]
fn b2_daemon_keeps_a_forged_header_raised_once_the_instance_has_moved_ahead_again() {
    let f = fx();
    let d = scratch("b2-daemon-ahead");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot - 64)).collect();
    let s = state_of(&f.stalled);
    let forged1 = forged(&s);
    let forged2 = {
        let mut store = CompactStore::decode(&s.store).unwrap();
        store.finalized.slot += 128;
        store.finalized.state_root[0] ^= 2;
        InstanceState { store: store.encode(), ..s.clone() }
    };
    let (f1, f2) = (write_state(&d, "forged1.hex", &forged1), write_state(&d, "forged2.hex", &forged2));
    let current = d.join("current.hex");
    std::fs::copy(&f1, &current).unwrap();
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze-requests.jsonl"));
    let now = s.config.genesis_time + (slot + 128) * s.config.seconds_per_slot + 60;
    let mut cmd = Command::new(bin());
    cmd.arg("watch")
        .args(["--state", &format!("cmd:cat {}", current.display())])
        .args(["--now", &now.to_string(), "--interval", "1", "--repeat", "3600", "--timeout", "3"])
        .args(["--alert-log", &log.display().to_string(), "--alert-cmd", &format!("cat >> {}", freeze.display()), "--alert-cmd-level", "critical"]);
    for (i, p) in ps.iter().enumerate() {
        cmd.args(["--provider", &format!("p{i}={}", p.url)]);
    }
    let child = Daemon(Some(cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap()));
    std::thread::sleep(Duration::from_millis(3000)); // polls on forged1, ahead of the providers' finality
    std::fs::copy(&f2, &current).unwrap(); // the forger's next update: ahead again
    std::thread::sleep(Duration::from_millis(2000));
    for p in &ps {
        p.set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot + 64)); // forged1's slot now final for them
    }
    std::thread::sleep(Duration::from_millis(4000)); // more polls
    child.stop();
    let lines = read_lines(&log);
    let k: Vec<String> = lines.iter().map(|v| v["kind"].as_str().unwrap_or("").to_string()).collect();
    println!("b2 daemon, forger ahead twice: {} alerts {:?}; freeze tool ran: {}", k.len(), k, freeze.exists());
    assert!(k.iter().filter(|x| *x == "provider-behind").count() >= 3, "{k:?}");
    let at = |kind: &str, s: u64| lines.iter().any(|l| l["kind"] == kind && l["slot"].as_u64() == Some(s));
    assert!(at("instance-diverged", slot), "forged1 raised: {k:?}");
    assert!(at("instance-ahead", slot + 128), "forged2 is 60 s old: too new for any honest instance: {k:?}");
    assert!(!lines.iter().any(|l| l["kind"] == "recovered" && l["cleared"] == "instance-diverged"), "moving on is not a recovery: {k:?}");
    let ran = read_lines(&freeze);
    assert!(ran.iter().any(|l| l["kind"] == "instance-diverged" && l["slot"].as_u64() == Some(slot)), "the freeze tool ran for forged1");
    assert!(ran.iter().any(|l| l["kind"] == "instance-ahead" && l["slot"].as_u64() == Some(slot + 128) && l["why"] == "too-new"));
}

// ---- the rule that closes N1, each part on its own.

#[test]
fn a_header_younger_than_the_finality_delay_is_critical_whatever_the_providers_say() {
    let f = fx();
    let d = scratch("too-new");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let t = slot_time(&s, slot);
    let state = write_state(&d, "s.hex", &s);
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    // A checkpoint is finalized two epochs (64 slots, 768 s) after it at the earliest, so an honest instance holds a
    // finalized header that old at the least: at 64 slots, healthy; at 63, no honest instance can hold it.
    let o = check(&args(&state, &honest.iter().collect::<Vec<_>>(), t + 768));
    assert_eq!((o.code, o.report["ahead"].clone()), (0, Value::Null), "{}", o.report);
    assert_eq!(o.report["finality_delay_s"].as_u64(), Some(768));
    let o = check(&args(&state, &honest.iter().collect::<Vec<_>>(), t + 756));
    assert_eq!(o.code, 20, "{}", o.report);
    assert_eq!((o.report["ahead"].as_str(), kinds(&o.report)), (Some("too-new"), vec!["instance-ahead".to_string()]));
    // A forged header 30 slots old, every provider colluding (finalized past it, the forged root there): the divergence
    // is `confirmed`, and the alarm is critical all the same; the freeze tool runs.
    let forged_state = forged(&s);
    let fstate = write_state(&d, "f.hex", &forged_state);
    let colluders: Vec<Server> =
        (0..3).map(|_| provider(&g, slot, Some(header_json(&forged_root(&forged_state), slot)), slot + 64)).collect();
    let freeze = d.join("freeze.jsonl");
    let mut a = args(&fstate, &colluders.iter().collect::<Vec<_>>(), t + 360);
    a.extend(["--alert-cmd".into(), format!("cat >> {}", freeze.display()), "--alert-cmd-level".into(), "critical".into()]);
    let o = check(&a);
    assert_eq!((o.code, o.report["divergence"].as_str(), o.report["ahead"].as_str()), (20, Some("confirmed"), Some("too-new")), "{}", o.report);
    let ran = read_lines(&freeze);
    assert_eq!(ran.len(), 1);
    assert_eq!((ran[0]["kind"].as_str(), ran[0]["why"].as_str(), ran[0]["age_s"].as_u64()), (Some("instance-ahead"), Some("too-new"), Some(360)));
}

#[test]
fn a_header_ahead_of_every_providers_finality_is_critical_after_the_grace() {
    let f = fx();
    let d = scratch("ahead");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let t = slot_time(&s, slot);
    // A forged header at a slot where the honest providers have no block (an empty slot of their chain, or one they have
    // not seen) and that none of them has finalized: none disagrees yet.
    let fstate = write_state(&d, "f.hex", &forged(&s));
    let behind: Vec<Server> = (0..3).map(|_| provider(&g, slot, None, slot - 32)).collect();
    let ps = behind.iter().collect::<Vec<_>>();
    // Past the finality delay (768 s) and the grace (60 s by default): critical.
    let o = check(&args(&fstate, &ps, t + 829));
    assert_eq!((o.code, o.report["divergence"].as_str(), o.report["ahead"].as_str()), (20, Some("unconfirmed"), Some("ahead-of-providers")), "{}", o.report);
    let alert = o.report["alerts"].as_array().unwrap().iter().find(|a| a["kind"] == "instance-ahead").unwrap().clone();
    assert_eq!((alert["highest_provider_finalized_slot"].as_u64(), alert["ahead_grace_s"].as_u64()), (Some(slot - 32), Some(60)));
    assert_eq!(names(&alert, "providers"), vec!["p0", "p1", "p2"]);
    // Within the grace: warnings only (each provider behind; unconfirmed).
    let o = check(&args(&fstate, &ps, t + 828));
    assert_eq!((o.code, o.report["ahead"].clone()), (10, Value::Null), "{}", o.report);
    // --ahead-grace 0: critical as soon as the finality delay has passed.
    let mut a = args(&fstate, &ps, t + 769);
    a.extend(["--ahead-grace".into(), "0".into()]);
    let o = check(&a);
    assert_eq!((o.code, o.report["ahead"].as_str()), (20, Some("ahead-of-providers")), "{}", o.report);
    // An honest instance and every provider lagging in finality, but each already holding the instance's block at the
    // slot: not ahead of them, and their agreement is not final: warnings only.
    let state = write_state(&d, "s.hex", &s);
    let holding: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot - 32)).collect();
    let o = check(&args(&state, &holding.iter().collect::<Vec<_>>(), t + 852));
    assert_eq!((o.code, o.report["divergence"].as_str(), o.report["ahead"].clone()), (10, Some("unconfirmed"), Value::Null), "{}", o.report);
    let k = kinds(&o.report);
    assert_eq!((k.iter().filter(|k| *k == "provider-behind").count(), k.contains(&"instance-unconfirmed".to_string())), (3, true), "{k:?}");
}

/// A running `attest-monitor watch`, killed and reaped when dropped: a test that fails (a panic unwinds through it)
/// leaves no daemon behind to write into a later run's scratch files, which have the same names (review B3, L5).
struct Daemon(Option<std::process::Child>);

impl Daemon {
    /// SIGTERM, as an operator stops it; its exit status and standard output.
    fn stop(mut self) -> (std::process::ExitStatus, String) {
        let mut c = self.0.take().unwrap();
        Command::new("kill").args(["-TERM", &c.id().to_string()]).status().unwrap();
        let status = c.wait().unwrap();
        let mut out = String::new();
        if let Some(mut s) = c.stdout.take() {
            s.read_to_string(&mut out).unwrap();
        }
        (status, out)
    }
}

impl Drop for Daemon {
    fn drop(&mut self) {
        if let Some(c) = self.0.as_mut() {
            let _ = c.kill();
            let _ = c.wait();
        }
    }
}

/// A daemon wired to the freeze tool: start a `watch` on `current` with `ps`, `extra` arguments, at chain time `now`.
fn spawn_watch(current: &Path, ps: &[&Server], now: u64, log: &Path, freeze: &Path, extra: &[&str]) -> Daemon {
    let mut cmd = Command::new(bin());
    cmd.arg("watch")
        .args(["--state", &format!("cmd:cat {}", current.display())])
        .args(["--now", &now.to_string(), "--interval", "1", "--repeat", "3600", "--timeout", "3"])
        .args(["--alert-log", &log.display().to_string(), "--alert-cmd", &format!("cat >> {}", freeze.display()), "--alert-cmd-level", "critical"])
        .args(extra);
    for (i, p) in ps.iter().enumerate() {
        cmd.args(["--provider", &format!("p{i}={}", p.url)]);
    }
    Daemon(Some(cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap()))
}

fn wait_for_lines(log: &Path, what: &str, pred: &dyn Fn(&[Value]) -> bool) -> Vec<Value> {
    for _ in 0..150 {
        let l = read_lines(log);
        if pred(&l) {
            return l;
        }
        std::thread::sleep(Duration::from_millis(200));
    }
    panic!("timed out waiting for {what}: {}", std::fs::read_to_string(log).unwrap_or_default());
}

#[test]
fn the_daemon_judges_an_earlier_header_again_once_the_providers_finalize_its_slot() {
    let f = fx();
    let d = scratch("recheck");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let s1 = forged(&s);
    let s2 = {
        let mut store = CompactStore::decode(&s.store).unwrap();
        store.finalized.slot += 32;
        store.finalized.state_root[0] ^= 2;
        InstanceState { store: store.encode(), ..s.clone() }
    };
    let (f1, f2) = (write_state(&d, "s1.hex", &s1), write_state(&d, "s2.hex", &s2));
    // The second forged header 70 slots old, the first 102: neither too new.
    let now = slot_time(&s, slot + 32 + 70);
    // Two honest providers, finalized before both headers and with no block at either slot (empty in their chain); one
    // colluder claiming a finality past both, with the forged roots there.
    let honest = [provider(&g, slot, None, slot - 64), provider(&g, slot, None, slot - 64)];
    let colluder = provider(&g, slot, Some(header_json(&forged_root(&s1), slot)), slot + 32 + 64);
    colluder.set(&format!("/eth/v1/beacon/headers/{}", slot + 32), 200, header_json(&forged_root(&s2), slot + 32));
    let ps = [&honest[0], &honest[1], &colluder];
    // One check cannot judge it (the stated limit): a colluder claims the slot final, the honest ones hold nothing
    // there yet; a warning.
    let o = check(&args(&f1, &ps, now));
    assert_eq!((o.code, o.report["divergence"].as_str(), o.report["ahead"].clone()), (10, Some("unconfirmed"), Value::Null), "{}", o.report);
    // The daemon: the first header, then the second; then the honest providers finalize the first's slot.
    let current = d.join("current.hex");
    std::fs::copy(&f1, &current).unwrap();
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
    let child = spawn_watch(&current, &ps, now, &log, &freeze, &["--state-file", &d.join("seen.json").display().to_string()]);
    wait_for_lines(&log, "the first header unconfirmed", &|l| l.iter().any(|x| x["kind"] == "instance-unconfirmed"));
    std::thread::sleep(Duration::from_millis(1500));
    std::fs::copy(&f2, &current).unwrap();
    std::thread::sleep(Duration::from_millis(2500));
    assert!(!read_lines(&log).iter().any(|x| x["kind"] == "instance-diverged"), "nothing to judge yet");
    for p in &honest {
        p.set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot + 1));
    }
    // The first header is judged again although the instance has moved on: no block at a slot they have finalized.
    let l = wait_for_lines(&log, "the first header diverged", &|l| {
        l.iter().any(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot))
    });
    let first = l.iter().find(|x| x["kind"] == "instance-diverged").unwrap();
    assert_eq!((first["current"].as_bool(), first["instance_root"].as_str()), (Some(false), Some(forged_root(&s1).as_str())));
    assert!(!l.iter().any(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot + 32)), "the second's slot is not final for them yet");
    // Then they finalize the second's slot: raised too, and the first still raised.
    for p in &honest {
        p.set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot + 33));
    }
    let l = wait_for_lines(&log, "the second header diverged", &|l| {
        l.iter().any(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot + 32))
    });
    assert!(child.stop().0.success());
    assert!(!l.iter().any(|x| x["kind"] == "recovered" && x["cleared"] == "instance-diverged"));
    let ran: Vec<u64> = read_lines(&freeze).iter().filter(|x| x["kind"] == "instance-diverged").map(|x| x["slot"].as_u64().unwrap()).collect();
    assert_eq!(ran, vec![slot, slot + 32], "the freeze tool ran once for each forged header");
    let seen: Value = serde_json::from_str(&std::fs::read_to_string(d.join("seen.json")).unwrap()).unwrap();
    assert_eq!((seen[slot.to_string()]["divergence"].as_str(), seen[(slot + 32).to_string()]["divergence"].as_str()), (Some("diverged"), Some("diverged")));
    println!("recheck: freeze tool ran for slots {ran:?}; seen {seen}");
}

/// M4 of an independent review of the integrated monitor (30 November 2026): header A, forged, at slot S raised
/// `instance-diverged` and ran the freeze tool; the instance then shows header B, the real one, at the same S (a LEZ
/// reorg, a sequencer restored onto another history). Before, B's entry replaced A's in the record and B's confirmation
/// cleared A's alarm (`recovered`) with no confirmation of A. Now A stays raised, B is confirmed beside it and raises
/// `instance-conflict` (critical: the freeze tool runs for it too), and both survive a restart: the daemon started again
/// on the same state file raises A's divergence and the conflict from the record at its first poll.
#[test]
fn another_header_at_a_diverged_slot_keeps_its_divergence_and_raises_a_conflict_across_a_restart() {
    let f = fx();
    let d = scratch("m4-same-slot");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let ps: Vec<&Server> = honest.iter().collect();
    let s = state_of(&f.stalled);
    let a = forged(&s);
    let (root_a, root_b) = (forged_root(&a), forged_root(&s));
    let (fa, fb) = (write_state(&d, "a.hex", &a), write_state(&d, "b.hex", &s));
    let current = d.join("current.hex");
    std::fs::copy(&fa, &current).unwrap();
    let (log, freeze, seen) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"), d.join("seen.json"));
    let seen_arg = seen.display().to_string();
    let now = secs(&f.stalled["time_ms"]) + 60;
    let diverged_a = |l: &[Value]| l.iter().any(|x| x["kind"] == "instance-diverged" && x["instance_root"] == root_a.as_str());
    let conflict_b = |l: &[Value]| l.iter().any(|x| x["kind"] == "instance-conflict" && x["instance_root"] == root_b.as_str());
    let recovered = |l: &[Value]| -> Vec<String> {
        l.iter().filter(|x| x["kind"] == "recovered").map(|x| x["cleared"].as_str().unwrap_or("").to_string()).collect()
    };
    let daemon = spawn_watch(&current, &ps, now, &log, &freeze, &["--state-file", &seen_arg]);
    wait_for_lines(&log, "A diverged", &diverged_a);
    std::fs::copy(&fb, &current).unwrap();
    wait_for_lines(&log, "B judged", &|l| conflict_b(l) || !recovered(l).is_empty());
    std::thread::sleep(Duration::from_millis(2500)); // more polls on B
    let l = read_lines(&log);
    assert!(daemon.stop().0.success());
    assert!(recovered(&l).is_empty(), "B's confirmation is not A's: {:?}", recovered(&l));
    let conflict = l.iter().find(|x| x["kind"] == "instance-conflict").expect("instance-conflict");
    assert_eq!(
        (conflict["level"].as_str(), conflict["slot"].as_u64(), conflict["earlier_roots"].clone(), conflict["current"].as_bool()),
        (Some("critical"), Some(slot), json!([root_a]), Some(true))
    );
    let ran = |n: usize| -> Vec<(String, String)> {
        read_lines(&freeze).iter().take(n).map(|x| (x["kind"].as_str().unwrap().to_string(), x["instance_root"].as_str().unwrap().to_string())).collect()
    };
    let both = vec![("instance-diverged".to_string(), root_a.clone()), ("instance-conflict".to_string(), root_b.clone())];
    assert_eq!((ran(4), read_lines(&freeze).len()), (both.clone(), 2), "the freeze tool ran once for each");
    let st: Value = serde_json::from_str(&std::fs::read_to_string(&seen).unwrap()).unwrap();
    let at: Vec<(String, String)> = st[slot.to_string()]
        .as_array()
        .unwrap_or_else(|| panic!("both headers at the slot: {st}"))
        .iter()
        .map(|e| (e["root"].as_str().unwrap().to_string(), e["divergence"].as_str().unwrap().to_string()))
        .collect();
    assert_eq!(at, vec![(root_a.clone(), "diverged".to_string()), (root_b.clone(), "confirmed".to_string())]);
    // A restart on the same state file, the instance still showing B: A's divergence and the conflict are raised from
    // the record at the first poll (the freeze tool runs for each again); nothing recovers.
    let log2 = d.join("alerts-2.jsonl");
    let daemon = spawn_watch(&current, &ps, now + 10, &log2, &freeze, &["--state-file", &seen_arg]);
    wait_for_lines(&log2, "A and the conflict raised after the restart", &|l| diverged_a(l) && conflict_b(l));
    std::thread::sleep(Duration::from_millis(2500));
    let l = read_lines(&log2);
    assert!(daemon.stop().0.success());
    assert!(recovered(&l).is_empty(), "{:?}", recovered(&l));
    let raised = l.iter().find(|x| x["kind"] == "instance-diverged").unwrap();
    assert_eq!((raised["instance_root"].as_str(), raised["current"].as_bool()), (Some(root_a.as_str()), Some(false)));
    assert_eq!(read_lines(&freeze).len(), 4, "the restarted daemon ran the freeze tool for both again");
    println!("m4: A diverged, then B at its slot: {} alerts, no recovered; after the restart {} alerts; state file {}", l.len(), read_lines(&log2).len(), st[slot.to_string()]);
}

/// M5 of an independent review of the integrated monitor (30 November 2026): the status file was written only after a
/// poll that read the instance, so an instance that could no longer be read (its account gone, its state no longer
/// decoding) left the last healthy assessment, with its low lag, for the host's status and alarms to read. Now every poll
/// rewrites it: `status: unreadable`, the error class, no lag, the last successful poll and the status's age, the fraud
/// record (the forged header's `instance-diverged`) still listed, also by a daemon restarted into the outage.
#[test]
fn an_unreadable_instance_rewrites_the_status_file_as_unhealthy_and_keeps_its_fraud_records() {
    let f = fx();
    let d = scratch("m5-unreadable");
    let program = AccountId::new(hex::decode(f.program.trim_start_matches("0x")).unwrap().try_into().unwrap());
    let id: [u8; 32] = hex::decode(f.instance_id.trim_start_matches("0x")).unwrap().try_into().unwrap();
    let actor = instance_actor(program, &id);
    let forged_state = borsh::to_vec(&forged(&state_of(&f.stalled))).unwrap();
    let forged_account = Account::default().with_actor_state(actor.program_account_id, ActorState::from(forged_state));
    let garbage = Account::default().with_actor_state(actor.program_account_id, ActorState::from(vec![7u8; 40]));
    // What the sequencer serves at the instance's account: 0 the forged instance, 1 nothing (the account gone), 2 a
    // state of the program that does not decode.
    let mode = Arc::new(Mutex::new(0u8));
    let m = mode.clone();
    let want = serde_json::to_value(actor.account_id).unwrap();
    let seq = Server::start(
        vec![],
        Some(Arc::new(move |body: &str| {
            let req: Value = serde_json::from_str(body).unwrap();
            let result = match (*m.lock().unwrap(), req["params"][0] == want) {
                (0, true) => serde_json::to_value(Some(&forged_account)).unwrap(),
                (2, true) => serde_json::to_value(Some(&garbage)).unwrap(),
                _ => Value::Null,
            };
            json!({"jsonrpc": "2.0", "id": req["id"], "result": result}).to_string()
        })),
    );
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let (status, seen) = (d.join("status.json"), d.join("seen.json"));
    let watch = |log: &Path| -> Daemon {
        let mut cmd = Command::new(bin());
        cmd.arg("watch")
            .args(["--state", &format!("lez:{}", seq.url), "--program", &f.program, "--instance", &f.instance_id])
            .args(["--now", &(secs(&f.stalled["time_ms"]) + 60).to_string(), "--interval", "1", "--repeat", "3600", "--timeout", "3"])
            .args(["--alert-log", &log.display().to_string(), "--status-file", &status.display().to_string()])
            .args(["--state-file", &seen.display().to_string()]);
        for (i, p) in honest.iter().enumerate() {
            cmd.args(["--provider", &format!("p{i}={}", p.url)]);
        }
        Daemon(Some(cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap()))
    };
    let read_status = || -> Value { serde_json::from_str(&std::fs::read_to_string(&status).unwrap_or_default()).unwrap_or(Value::Null) };
    let wait_status = |what: &str, pred: &dyn Fn(&Value) -> bool| -> Value {
        for _ in 0..100 {
            let st = read_status();
            if pred(&st) {
                return st;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
        panic!("timed out waiting for {what}; the status file: {}", read_status());
    };
    let kinds_of = |st: &Value| -> Vec<String> {
        st["alerts"].as_array().map(|a| a.iter().map(|x| x["kind"].as_str().unwrap_or("").to_string()).collect()).unwrap_or_default()
    };
    let daemon = watch(&d.join("alerts.jsonl"));
    let healthy = wait_status("the divergence", &|st| kinds_of(st).contains(&"instance-diverged".to_string()));
    assert!(healthy["lag_s"].is_u64(), "{healthy}");
    // The account is gone: the status no longer shows the last assessment.
    *mode.lock().unwrap() = 1;
    let gone = wait_status("the status rewritten with the account gone", &|st| st.get("lag_s").is_none());
    assert_eq!(
        (gone["status"].as_str(), gone["error_class"].as_str(), gone["instance_id"].as_str()),
        (Some("unreadable"), Some("absent"), Some(f.instance_id.as_str())),
        "{gone}"
    );
    let (written, last) = (gone["written_s"].as_u64().unwrap(), gone["last_success_s"].as_u64().unwrap());
    assert!(last >= healthy["last_success_s"].as_u64().unwrap() && last <= written, "{gone}");
    assert_eq!(gone["status_age_s"].as_u64(), Some(written - last));
    let k = kinds_of(&gone);
    assert!(k.contains(&"instance-unreadable".to_string()) && k.contains(&"instance-diverged".to_string()), "the fraud record stays listed: {k:?}");
    // A state that does not decode.
    *mode.lock().unwrap() = 2;
    let undecodable = wait_status("the decode class", &|st| st["error_class"] == "decode");
    assert_eq!((undecodable.get("lag_s"), undecodable["last_success_s"].as_u64()), (None, Some(last)), "{undecodable}");
    assert!(daemon.stop().0.success());
    // A restart into the outage: the last successful poll is the one before the restart, and the forged header's alarm
    // is raised from the state file and listed although the instance cannot be read.
    let log2 = d.join("alerts-2.jsonl");
    let daemon = watch(&log2);
    let l = wait_for_lines(&log2, "the first poll after the restart", &|l| l.iter().any(|x| x["kind"] == "instance-unreadable"));
    let after = read_status();
    assert!(l.iter().any(|x| x["kind"] == "instance-diverged"), "raised from the record: {l:?}");
    assert_eq!((after["status"].as_str(), after["last_success_s"].as_u64()), (Some("unreadable"), Some(last)), "{after}");
    assert!(kinds_of(&after).contains(&"instance-diverged".to_string()), "{after}");
    // Readable again: an assessment, `status: ok`.
    *mode.lock().unwrap() = 0;
    let back = wait_status("readable again", &|st| st["status"] == "ok");
    assert!(back["lag_s"].is_u64() && back["last_success_s"].as_u64() > Some(last), "{back}");
    assert!(daemon.stop().0.success());
    println!("m5: account gone {gone}\nundecodable: error {}", undecodable["error"]);
}

// ---- M3 of an independent review of the integrated monitor (30 November 2026): the commands the monitor runs and the
// providers it asks, bounded.

fn wait_until(what: &str, secs: u64, done: &dyn Fn() -> bool, state: &dyn Fn() -> String) {
    let until = std::time::Instant::now() + Duration::from_secs(secs);
    while std::time::Instant::now() < until {
        if done() {
            return;
        }
        std::thread::sleep(Duration::from_millis(200));
    }
    panic!("timed out waiting for {what}: {}", state());
}

/// A hanging child: the consumer's freeze hook never exits. Before, `watch` waited for it for good: no later poll,
/// status or alert. Now each run is killed with its process group at --alert-cmd-timeout (the process it left behind
/// would write a marker 3 s later), the alert counts as not delivered and is emitted again at the next poll, and the
/// daemon stops on SIGTERM. When the hook first runs, the forged header's verdict is already in the state file (written
/// before any hook; before, after them).
#[test]
fn a_hanging_freeze_hook_is_killed_at_its_deadline_and_finds_the_finding_on_disk() {
    let f = fx();
    let d = scratch("m3-hanging-hook");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let state = write_state(&d, "forged.hex", &forged(&state_of(&f.stalled)));
    let (log, seen, runs, late) = (d.join("alerts.jsonl"), d.join("seen.json"), d.join("hook-runs.txt"), d.join("late"));
    let hook = format!(
        "if grep -q '\"diverged\"' {} 2>/dev/null; then echo persisted; else echo missing; fi >> {}; (sleep 3; touch {}) & sleep 617",
        seen.display(),
        runs.display(),
        late.display()
    );
    let mut cmd = Command::new(bin());
    cmd.arg("watch").args(args(&state, &honest.iter().collect::<Vec<_>>(), secs(&f.stalled["time_ms"]) + 60));
    cmd.args(["--interval", "1", "--repeat", "3600", "--alert-log", &log.display().to_string(), "--state-file", &seen.display().to_string()]);
    cmd.args(["--alert-cmd", &hook, "--alert-cmd-level", "critical", "--alert-cmd-timeout", "1"]);
    let daemon = Daemon(Some(cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap()));
    let hook_runs = || std::fs::read_to_string(&runs).unwrap_or_default();
    wait_until("the hook's second run (the first killed at its deadline)", 30, &|| hook_runs().lines().count() >= 2, &|| format!("hook runs so far: {:?}", hook_runs()));
    let started = std::time::Instant::now();
    let (st, _) = daemon.stop();
    assert!(st.success() && started.elapsed() < Duration::from_secs(5), "{st}, {:?}", started.elapsed());
    assert_eq!(hook_runs().lines().next(), Some("persisted"), "the record was on disk before the hook ran");
    let emitted = read_lines(&log).iter().filter(|x| x["kind"] == "instance-diverged").count();
    assert!(emitted >= 2, "not delivered, so emitted again at the next poll: {emitted}");
    std::thread::sleep(Duration::from_millis(3500));
    assert!(!late.exists(), "a process of the hook's group outlived its deadline");
    println!("m3 hanging hook: runs {:?}, instance-diverged emitted {emitted} times", hook_runs());
}

/// A noisy child: a `cmd:` state source that writes 50 MB. Before, it was read whole into memory (one that writes
/// without end could fill it). Now it is killed with its process group past 16 MiB: the instance is unreadable
/// (`source`) for that poll, at once, and the daemon goes on to its next poll.
#[test]
fn a_noisy_state_command_is_killed_past_its_output_bound() {
    let f = fx();
    let d = scratch("m3-noisy-source");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let (log, status) = (d.join("alerts.jsonl"), d.join("status.json"));
    let mut cmd = Command::new(bin());
    cmd.arg("watch").args(["--state", "cmd:head -c 50000000 /dev/zero", "--now", &(secs(&f.stalled["time_ms"]) + 60).to_string()]);
    for (i, p) in honest.iter().enumerate() {
        cmd.args(["--provider", &format!("p{i}={}", p.url)]);
    }
    cmd.args(["--interval", "1", "--max-polls", "2", "--alert-log", &log.display().to_string(), "--status-file", &status.display().to_string()]);
    let started = std::time::Instant::now();
    let st = cmd.stdout(Stdio::null()).stderr(Stdio::null()).status().unwrap();
    let took = started.elapsed();
    assert!(st.success(), "{st}");
    let s: Value = serde_json::from_str(&std::fs::read_to_string(&status).unwrap()).unwrap();
    let error = s["error"].as_str().unwrap_or("").to_string();
    assert!(error.contains("more than 16777216 bytes to its standard output"), "{s}");
    assert_eq!((s["status"].as_str(), s["error_class"].as_str()), (Some("unreadable"), Some("source")));
    assert!(took < Duration::from_secs(20), "two polls: {took:?}");
    assert!(read_lines(&log).iter().any(|x| x["kind"] == "stopped"), "the daemon went on and stopped");
    println!("m3 noisy source: {error} ({took:?} for two polls)");
}

/// A child that would see an inherited secret: the monitor's environment holds a variable (a sentinel name and value,
/// set for this test's runs only) that neither the alert command nor a `cmd:` source may see. Before, both inherited
/// the whole environment. Now they get PATH and the like, and what --pass-env names.
#[test]
fn the_alert_command_and_the_state_command_get_no_inherited_variable() {
    let f = fx();
    let d = scratch("m3-env");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let state = write_state(&d, "forged.hex", &forged(&state_of(&f.stalled)));
    let seen_by = d.join("seen-by-hook.txt");
    let hook = format!(
        "cat > /dev/null; printf '%s %s\\n' \"${{FERRATA_ATTEST_TEST_SENTINEL-hidden}}\" \"${{FERRATA_ATTEST_TEST_PASSED-missing}}\" >> {}",
        seen_by.display()
    );
    let run = |source: &str, extra: &[&str]| -> i32 {
        let mut a = args(&state, &honest.iter().collect::<Vec<_>>(), secs(&f.stalled["time_ms"]) + 60);
        a[1] = source.to_string();
        a.extend(["--alert-cmd".to_string(), hook.clone(), "--alert-cmd-level".into(), "critical".into()]);
        a.extend(extra.iter().map(|s| s.to_string()));
        let out = Command::new(bin())
            .arg("check")
            .args(&a)
            .env("FERRATA_ATTEST_TEST_SENTINEL", "sentinel-value-not-a-secret")
            .env("FERRATA_ATTEST_TEST_PASSED", "passed-value")
            .output()
            .unwrap();
        out.status.code().unwrap_or(-1)
    };
    let hook_saw = || std::fs::read_to_string(&seen_by).unwrap_or_default().lines().last().unwrap_or("").to_string();
    assert_eq!(run(&format!("file:{}", state.display()), &[]), 20, "the forged header: critical, the hook runs");
    assert_eq!(hook_saw(), "hidden missing", "the alert command saw only what it may");
    let probe = format!("cmd:test -z \"${{FERRATA_ATTEST_TEST_SENTINEL+set}}\" && cat {}", state.display());
    assert_eq!(run(&probe, &[]), 20, "the state command did not see the variable, so it read the state");
    assert_eq!(run(&format!("file:{}", state.display()), &["--pass-env", "FERRATA_ATTEST_TEST_PASSED"]), 20);
    assert_eq!(hook_saw(), "hidden passed-value", "--pass-env passes the variable it names");
}

/// A server that accepts connections and never answers.
fn hanging_provider() -> String {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        let mut held = Vec::new();
        for s in listener.incoming() {
            held.push(s);
        }
    });
    url
}

/// A provider set exceeding the poll's budget: three providers that accept a connection and never answer. Before, they
/// were asked one after another, each request with the whole --timeout (3 s here: 9 s for the three genesis requests;
/// with the default 15 s, 45 s), and a daemon's poll added eight earlier headers' requests per provider. Now they are
/// asked at once within one budget: `check` with --timeout 3 takes about 3 s; with --timeout 30 and --poll-budget 2,
/// about 2 s, each provider unavailable with the budget named; one `watch` poll with eight earlier headers due, two
/// honest providers and a hanging one, about its budget.
#[test]
fn hanging_providers_cost_a_poll_at_most_its_budget() {
    let f = fx();
    let d = scratch("m3-budget");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let state = write_state(&d, "s.hex", &state_of(&f.stalled));
    let now = (secs(&f.stalled["time_ms"]) + 60).to_string();
    let hang: Vec<String> = (0..3).map(|_| hanging_provider()).collect();
    let check_with = |extra: &[&str]| -> (Duration, Out) {
        let mut a = vec!["--state".to_string(), format!("file:{}", state.display()), "--now".into(), now.clone()];
        for (i, u) in hang.iter().enumerate() {
            a.extend(["--provider".to_string(), format!("h{i}={u}")]);
        }
        a.extend(extra.iter().map(|s| s.to_string()));
        let started = std::time::Instant::now();
        let o = check(&a);
        (started.elapsed(), o)
    };
    let (took, o) = check_with(&["--timeout", "3"]);
    assert!(took < Duration::from_secs(7), "asked at once: {took:?}");
    assert_eq!(kinds(&o.report).iter().filter(|k| *k == "provider-unavailable").count(), 3, "{}", o.report);
    let (took, o) = check_with(&["--timeout", "30", "--poll-budget", "2"]);
    assert!(took < Duration::from_secs(6), "within the budget: {took:?}");
    let errors: Vec<String> = o.report["providers"].as_array().unwrap().iter().map(|p| p["note"].as_str().unwrap_or("").to_string()).collect();
    assert!(errors.iter().all(|e| e.contains("budget")), "{errors:?}");
    // One daemon poll: two honest providers, one hanging, eight earlier headers due on record.
    let g = sepolia_genesis();
    let honest: Vec<Server> = (0..2).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let mut record = serde_json::Map::new();
    for k in 1..=8u64 {
        record.insert((slot - k).to_string(), json!({"root": format!("0x{}", "cd".repeat(32)), "first_seen_s": 1, "divergence": "unconfirmed", "settled": false}));
    }
    let (seen, status) = (d.join("seen.json"), d.join("status.json"));
    std::fs::write(&seen, Value::Object(record).to_string()).unwrap();
    let mut cmd = Command::new(bin());
    cmd.arg("watch").args(["--state", &format!("file:{}", state.display()), "--now", &now]);
    cmd.args(["--provider", &format!("a={}", honest[0].url), "--provider", &format!("b={}", honest[1].url), "--provider", &format!("h={}", hang[0])]);
    cmd.args(["--max-polls", "1", "--timeout", "30", "--poll-budget", "3"]);
    cmd.args(["--state-file", &seen.display().to_string(), "--status-file", &status.display().to_string()]);
    let started = std::time::Instant::now();
    let st = cmd.stdout(Stdio::null()).stderr(Stdio::null()).status().unwrap();
    let took = started.elapsed();
    assert!(st.success() && took < Duration::from_secs(9), "{st}, {took:?}");
    let s: Value = serde_json::from_str(&std::fs::read_to_string(&status).unwrap()).unwrap();
    assert_eq!(s["status"].as_str(), Some("ok"), "{s}");
    let rec: Value = serde_json::from_str(&std::fs::read_to_string(&seen).unwrap()).unwrap();
    let judged = (1..=8u64).filter(|k| rec[(slot - k).to_string()]["divergence"] == "diverged").count();
    assert_eq!(judged, 8, "the honest providers' answers for every earlier header counted: {rec}");
    println!("m3 budget: check with three hanging providers {took:?}; the daemon's poll within its 3 s budget");
}

#[test]
fn with_diverge_at_2_an_honest_provider_dropping_out_is_not_a_recovery() {
    let f = fx();
    let d = scratch("diverge-at-2-outage");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let forged_state = forged(&state_of(&f.stalled));
    let current = write_state(&d, "f.hex", &forged_state);
    let honest = [provider(&g, slot, Some(header_11549664()), slot + 64), provider(&g, slot, Some(header_11549664()), slot + 64)];
    let colluder = provider(&g, slot, Some(header_json(&forged_root(&forged_state), slot)), slot + 64);
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
    let now = secs(&f.stalled["time_ms"]) + 60;
    let child = spawn_watch(&current, &[&honest[0], &honest[1], &colluder], now, &log, &freeze, &["--diverge-at", "2"]);
    wait_for_lines(&log, "the divergence", &|l| l.iter().any(|x| x["kind"] == "instance-diverged"));
    // One honest provider drops out: one disagrees, one agrees (`contested`). Held, not recovered.
    honest[1].set("/eth/v1/beacon/genesis", 503, "{}".into());
    wait_for_lines(&log, "providers-disagree", &|l| l.iter().any(|x| x["kind"] == "providers-disagree"));
    std::thread::sleep(Duration::from_millis(2500));
    let l = read_lines(&log);
    assert!(child.stop().0.success());
    assert!(!l.iter().any(|x| x["kind"] == "recovered" && x["cleared"] == "instance-diverged"), "{l:?}");
    assert_eq!(l.iter().filter(|x| x["kind"] == "instance-diverged").count(), 1, "held, not emitted again");
    assert_eq!(read_lines(&freeze).len(), 1);
}

#[test]
fn a_state_file_from_before_settled_judges_its_unconfirmed_headers_again_not_its_confirmed_ones() {
    let f = fx();
    let d = scratch("old-state-file");
    let (s0, s1) = (f.stalled["finalized_slot"].as_u64().unwrap(), f.resumed["finalized_slot"].as_u64().unwrap());
    let g = sepolia_genesis();
    // The instance shows its resumed header, confirmed by three providers finalized at it; they serve the real header at
    // s0, and nothing at s0 - 32.
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, s0, Some(header_11549664()), s1)).collect();
    for p in &ps {
        p.set(&format!("/eth/v1/beacon/headers/{s1}"), 200, header_json(&root_11608192(), s1));
    }
    let current = write_state(&d, "resumed.hex", &state_of(&f.resumed));
    // A state file as the daemon wrote it before `settled`: a forged header at s0 left unconfirmed (the hole of the
    // second review), and a header at s0 - 32 confirmed long ago (no provider has a block there now).
    let forged_root0 = forged_root(&forged(&state_of(&f.stalled)));
    let seen = d.join("seen.json");
    std::fs::write(
        &seen,
        json!({ s0.to_string(): {"root": forged_root0, "first_seen_s": 1, "divergence": "unconfirmed"},
                (s0 - 32).to_string(): {"root": format!("0x{}", "ab".repeat(32)), "first_seen_s": 1, "divergence": "confirmed"} })
        .to_string(),
    )
    .unwrap();
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
    let child = spawn_watch(&current, &ps.iter().collect::<Vec<_>>(), secs(&f.resumed["time_ms"]), &log, &freeze, &["--state-file", &seen.display().to_string()]);
    let l = wait_for_lines(&log, "the old unconfirmed header judged", &|l| l.iter().any(|x| x["kind"] == "instance-diverged"));
    std::thread::sleep(Duration::from_millis(2500));
    assert!(child.stop().0.success());
    let l: Vec<Value> = read_lines(&log).into_iter().chain(l).collect();
    let diverged: std::collections::BTreeSet<u64> = l.iter().filter(|x| x["kind"] == "instance-diverged").map(|x| x["slot"].as_u64().unwrap()).collect();
    assert_eq!(diverged.into_iter().collect::<Vec<_>>(), vec![s0], "the old confirmed header is not judged again");
    let st: Value = serde_json::from_str(&std::fs::read_to_string(&seen).unwrap()).unwrap();
    assert_eq!(st[s0.to_string()]["divergence"], "diverged");
    assert_eq!((st[(s0 - 32).to_string()]["divergence"].as_str(), st[(s0 - 32).to_string()].get("settled")), (Some("confirmed"), None));
    assert_eq!((st[s1.to_string()]["divergence"].as_str(), st[s1.to_string()]["settled"].as_bool()), (Some("confirmed"), Some(true)));
    // Each judgement is stamped (the order of re-judgement): when, and the providers that had finalized the slot.
    let all = json!(["p0", "p1", "p2"]);
    assert_eq!((&st[s1.to_string()]["finalized_by"], &st[s0.to_string()]["finalized_by"]), (&all, &all));
    assert!(st[s1.to_string()]["last_judged_s"].is_u64() && st[s0.to_string()]["last_judged_s"].is_u64(), "{st}");
}

/// Review B3 L7: an operator who means "never" by a huge value gets it, not an overflow. `--ahead-grace` at u64::MAX
/// never raises rule 3 (before: a panic in a debug build; in a release build, which wraps, rule 3 at 768 s);
/// `--interval` at u64::MAX polls once and waits for SIGTERM (before: a panic after the first poll); `--now` at
/// u64::MAX keeps polling, its clock saturated (before: a panic at the second poll).
#[test]
fn huge_operator_values_do_not_overflow() {
    let f = fx();
    let d = scratch("overflow");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let t = slot_time(&s, slot);
    let max = u64::MAX.to_string();
    // The forged header ahead of three providers with no block at its slot: rule 3 past 828 s by default.
    let fstate = write_state(&d, "f.hex", &forged(&s));
    let behind: Vec<Server> = (0..3).map(|_| provider(&g, slot, None, slot - 32)).collect();
    for at in [t + 829, t + 100_000] {
        let mut a = args(&fstate, &behind.iter().collect::<Vec<_>>(), at);
        a.extend(["--ahead-grace".into(), max.clone()]);
        let o = check(&a);
        assert_eq!((o.code, o.report["ahead"].clone()), (10, Value::Null), "{}", o.report);
    }
    let state = write_state(&d, "s.hex", &s);
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let hs = honest.iter().collect::<Vec<_>>();
    let (log, status) = (d.join("alerts.jsonl"), d.join("status.json"));
    let mut cmd = Command::new(bin());
    cmd.arg("watch").args(args(&state, &hs, t + 900));
    cmd.args(["--interval", &max, "--alert-log", &log.display().to_string(), "--status-file", &status.display().to_string()]);
    let daemon = Daemon(Some(cmd.stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap()));
    for _ in 0..150 {
        if status.exists() {
            break;
        }
        std::thread::sleep(Duration::from_millis(200));
    }
    assert!(status.exists(), "the first poll");
    std::thread::sleep(Duration::from_millis(1500));
    let (st, _) = daemon.stop();
    assert!(st.success(), "{st}");
    assert!(read_lines(&log).iter().any(|x| x["kind"] == "stopped"));
    let st = Command::new(bin())
        .arg("watch")
        .args(args(&state, &hs, u64::MAX))
        .args(["--interval", "1", "--max-polls", "3"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .unwrap();
    assert!(st.success(), "{st}");
}

// ---- the third review's tests R2 to R5, kept as regression tests (inverted where they measured a gap), and the tests
// of the behaviours it found untested.

/// A forged header `plus` slots after `s`'s, with another state root (`flip`).
fn forged_at(s: &InstanceState, plus: u64, flip: u8) -> InstanceState {
    let mut store = CompactStore::decode(&s.store).unwrap();
    store.finalized.slot += plus;
    store.finalized.state_root[0] ^= flip;
    InstanceState { store: store.encode(), ..s.clone() }
}

/// Two colluders vouch for the forged header S1 (finality claimed past it, the forged root there) while the honest
/// provider cannot count: behind S1 with no block there (`honest_down` false), or down, HTTP 503 (true). The forger
/// moves on to S2; the honest provider is then up, finalizes S1 and has no block there. Returns the alert log once S1
/// is raised, S1's entry in the state file before the honest provider finalized it, and a `check` of S1 then.
fn colluders_confirm_while_the_honest_provider_cannot_count(tag: &str, honest_down: bool) -> (Vec<Value>, Value, Value) {
    let f = fx();
    let d = scratch(tag);
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let (s1, s2) = (forged(&s), forged_at(&s, 1, 2));
    let (f1, f2) = (write_state(&d, "s1.hex", &s1), write_state(&d, "s2.hex", &s2));
    let now = slot_time(&s, slot) + 815;
    let honest = provider(&g, slot, None, slot - 32);
    if honest_down {
        honest.set("/eth/v1/beacon/genesis", 503, "{}".into());
    }
    let colluders: Vec<Server> = (0..2)
        .map(|_| {
            let c = provider(&g, slot, Some(header_json(&forged_root(&s1), slot)), slot + 64);
            c.set(&format!("/eth/v1/beacon/headers/{}", slot + 1), 200, header_json(&forged_root(&s2), slot + 1));
            c
        })
        .collect();
    let ps = vec![&honest, &colluders[0], &colluders[1]];
    let current = d.join("current.hex");
    std::fs::copy(&f1, &current).unwrap();
    let (log, freeze, seen) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"), d.join("seen.json"));
    let daemon = spawn_watch(&current, &ps, now, &log, &freeze, &["--state-file", &seen.display().to_string()]);
    wait_for_lines(&log, "S1 polled", &|l| l.iter().any(|x| x["kind"] == "provider-behind" || x["kind"] == "provider-unavailable"));
    std::thread::sleep(Duration::from_millis(1500));
    std::fs::copy(&f2, &current).unwrap();
    std::thread::sleep(Duration::from_millis(2000));
    let before: Value = serde_json::from_str(&std::fs::read_to_string(&seen).unwrap()).unwrap();
    honest.set("/eth/v1/beacon/genesis", 200, g.clone());
    honest.set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot));
    let l = wait_for_lines(&log, "S1 raised", &|l| l.iter().any(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot)));
    assert!(daemon.stop().0.success());
    let ctl = check(&args(&f1, &ps, now + 10));
    let raised = l.iter().find(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot)).unwrap();
    println!(
        "{tag}: S1 in the state file before the honest provider finalized it: {}; then instance-diverged@S1 current {}; a check of S1 then: exit {} divergence {}",
        before[slot.to_string()], raised["current"], ctl.code, ctl.report["divergence"]
    );
    assert_eq!(raised["current"].as_bool(), Some(false), "the instance had moved on");
    assert!(read_lines(&freeze).iter().any(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot)), "the freeze tool ran for S1");
    (l, before[slot.to_string()].clone(), ctl.report)
}

/// R2 (review B3; kills the mutant that settles a header with a provider behind its slot): `confirmed` by the two
/// colluders while the honest provider is behind S1, not settled; raised once the honest provider finalizes S1.
#[test]
fn b3_r2_colluders_confirming_while_the_honest_provider_is_behind_do_not_settle_the_header() {
    let (_, s1, ctl) = colluders_confirm_while_the_honest_provider_cannot_count("b3-r2", false);
    assert_eq!((s1["divergence"].as_str(), s1["settled"].as_bool()), (Some("confirmed"), Some(false)));
    assert_eq!(ctl["divergence"].as_str(), Some("diverged"));
}

/// R3 (review B3, L1), inverted. Was `b3_r3_two_colluders_confirming_while_the_honest_provider_is_down_settle_it_for_good`:
/// it measured S1 `confirmed` and settled while the honest provider was down, and never judged again although the
/// honest provider, back, counted against it. Now the honest provider's outage leaves S1 unsettled, and it is raised.
#[test]
fn b3_r3_colluders_confirming_while_the_honest_provider_is_down_do_not_settle_the_header() {
    let (_, s1, ctl) = colluders_confirm_while_the_honest_provider_cannot_count("b3-r3", true);
    assert_eq!((s1["divergence"].as_str(), s1["settled"].as_bool()), (Some("confirmed"), Some(false)));
    assert_eq!(ctl["divergence"].as_str(), Some("diverged"));
}

/// Of L1's kind, found while fixing it: the default `--diverge-at 1`, the forged header, one honest provider and two
/// colluders: `instance-diverged`. The honest provider goes down and the colluders alone confirm the header. A
/// confirmation without every configured provider is no recovery: the alarm is held (before: `recovered`, and raised
/// again only when the honest provider came back).
#[test]
fn an_honest_providers_outage_while_colluders_confirm_is_not_a_recovery() {
    let f = fx();
    let d = scratch("honest-outage-colluders");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let forged_state = forged(&state_of(&f.stalled));
    let current = write_state(&d, "f.hex", &forged_state);
    let honest = provider(&g, slot, Some(header_11549664()), slot + 64);
    let colluders: Vec<Server> =
        (0..2).map(|_| provider(&g, slot, Some(header_json(&forged_root(&forged_state), slot)), slot + 64)).collect();
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
    let now = secs(&f.stalled["time_ms"]) + 60;
    let daemon = spawn_watch(&current, &[&honest, &colluders[0], &colluders[1]], now, &log, &freeze, &[]);
    wait_for_lines(&log, "the divergence", &|l| l.iter().any(|x| x["kind"] == "instance-diverged"));
    honest.set("/eth/v1/beacon/genesis", 503, "{}".into());
    wait_for_lines(&log, "the honest provider down", &|l| l.iter().any(|x| x["kind"] == "provider-unavailable"));
    std::thread::sleep(Duration::from_millis(2500));
    let l = read_lines(&log);
    assert!(daemon.stop().0.success());
    assert!(!l.iter().any(|x| x["kind"] == "recovered" && x["cleared"] == "instance-diverged"), "{l:?}");
    assert_eq!(l.iter().filter(|x| x["kind"] == "instance-diverged").count(), 1, "held, not emitted again");
    assert_eq!(read_lines(&freeze).len(), 1);
}

/// R5 (review B3, L2), inverted. Was `b3_r5_undecidable_older_headers_pin_the_recheck`: eight older headers on record
/// that never decide (every provider answers HTTP 500 there) took the eight re-judgements of every poll, and the forged
/// S1 behind them was never judged again after the providers finalized it (with seven it was). Now S1 is raised with
/// 7, 8 and 20 of them; with more due than the eight a poll judges, `recheck-backlog` (warning) says so.
#[test]
fn b3_r5_undecidable_older_headers_do_not_hold_the_recheck() {
    let f = fx();
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let (s1, s2) = (forged(&s), forged_at(&s, 1, 2));
    for pinned in [7u64, 8, 20] {
        let d = scratch(&format!("b3-r5-{pinned}"));
        let (f1, f2) = (write_state(&d, "s1.hex", &s1), write_state(&d, "s2.hex", &s2));
        let now = slot_time(&s, slot) + 815;
        let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, None, slot - 32)).collect();
        let mut seen = serde_json::Map::new();
        for k in 1..=pinned {
            for p in &honest {
                p.set(&format!("/eth/v1/beacon/headers/{}", slot - k), 500, "{}".into());
            }
            seen.insert((slot - k).to_string(), json!({"root": format!("0x{}", "cd".repeat(32)), "first_seen_s": 1, "divergence": "unconfirmed", "settled": false}));
        }
        let sf = d.join("seen.json");
        std::fs::write(&sf, Value::Object(seen).to_string()).unwrap();
        let ps: Vec<&Server> = honest.iter().collect();
        let current = d.join("current.hex");
        std::fs::copy(&f1, &current).unwrap();
        let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
        let daemon = spawn_watch(&current, &ps, now, &log, &freeze, &["--state-file", &sf.display().to_string()]);
        wait_for_lines(&log, "S1 unconfirmed", &|l| l.iter().any(|x| x["kind"] == "instance-unconfirmed"));
        std::thread::sleep(Duration::from_millis(1500));
        std::fs::copy(&f2, &current).unwrap();
        std::thread::sleep(Duration::from_millis(2000));
        for p in &honest {
            p.set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot));
        }
        let l = wait_for_lines(&log, "S1 raised", &|l| l.iter().any(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot)));
        assert!(daemon.stop().0.success());
        let backlog = l.iter().find(|x| x["kind"] == "recheck-backlog");
        println!("b3-r5: {pinned} undecidable older headers on record: S1 raised after the providers finalized it; recheck-backlog: {backlog:?}");
        assert_eq!(backlog.is_some(), pinned + 1 > 8, "{l:?}");
        if let Some(b) = backlog {
            assert_eq!((b["due"].as_u64(), b["per_poll"].as_u64(), b["polls"].as_u64()), (Some(pinned + 1), Some(8), Some((pinned + 1).div_ceil(8))));
        }
        assert!(read_lines(&freeze).iter().any(|x| x["kind"] == "instance-diverged" && x["slot"].as_u64() == Some(slot)));
    }
}

/// R4 (review B3, L3), inverted. Was `b3_r4_watch_raises_a_false_too_new_when_its_state_read_takes_longer_than_a_slot`:
/// `watch` took the poll's clock before reading the instance, so a state read of 15 s started when the honest header was
/// 766 s old (781 s once read, a legitimate age: an honest instance holds it from 780 s) raised `instance-ahead`
/// `too-new`, ran the freeze tool and held it. Now the clock is read once the state is in: no alarm, as `check` at 781 s.
#[test]
fn b3_r4_a_slow_state_read_does_not_make_an_honest_header_too_new() {
    let f = fx();
    let d = scratch("b3-r4");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let state = write_state(&d, "s.hex", &s);
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let ps: Vec<&Server> = honest.iter().collect();
    let o = check(&args(&state, &ps, slot_time(&s, slot) + 781));
    assert_eq!(o.code, 0, "{}", o.report);
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
    let mut cmd = Command::new(bin());
    cmd.arg("watch")
        .args(["--state", &format!("cmd:sleep 15; cat {}", state.display())])
        .args(["--now", &(slot_time(&s, slot) + 766).to_string(), "--interval", "1", "--repeat", "3600", "--timeout", "3", "--max-polls", "2"])
        .args(["--alert-log", &log.display().to_string(), "--alert-cmd", &format!("cat >> {}", freeze.display()), "--alert-cmd-level", "critical"]);
    for (i, p) in ps.iter().enumerate() {
        cmd.args(["--provider", &format!("p{i}={}", p.url)]);
    }
    let st = cmd.stdout(Stdio::null()).stderr(Stdio::null()).status().unwrap();
    let l = read_lines(&log);
    let k: Vec<String> = l.iter().map(|v| v["kind"].as_str().unwrap_or("").to_string()).collect();
    println!("b3-r4: check at 781 s: exit {}; watch (read 15 s, started at 766 s): exit {:?}, alerts {:?}", o.code, st.code(), k);
    assert!(st.success(), "{st}");
    assert_eq!(k, vec!["started", "stopped"], "no alarm");
    assert!(read_lines(&freeze).is_empty(), "the freeze tool did not run");
}

/// L3's other half: a `too-new` raised on an honest header (here the monitor's clock is slow: the header looks 766 s
/// old while every provider has already finalized it, so the freeze tool runs, the cost of a slow clock) clears once the
/// header is no longer too new by that clock and every configured provider confirms it. Before, it was kept on record
/// and raised for good.
#[test]
fn a_false_too_new_from_a_slow_clock_clears_once_every_provider_confirms_the_header() {
    let f = fx();
    let d = scratch("too-new-clears");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let state = write_state(&d, "s.hex", &s);
    let honest: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot + 64)).collect();
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
    let daemon = spawn_watch(&state, &honest.iter().collect::<Vec<_>>(), slot_time(&s, slot) + 766, &log, &freeze, &[]);
    let l = wait_for_lines(&log, "too-new cleared", &|l| l.iter().any(|x| x["kind"] == "recovered" && x["cleared"] == "instance-ahead"));
    assert!(daemon.stop().0.success());
    let raised = l.iter().find(|x| x["kind"] == "instance-ahead").unwrap();
    println!("too-new on an honest header (slow clock): raised at age {} s, then recovered", raised["age_s"]);
    assert_eq!((raised["why"].as_str(), raised["age_s"].as_u64()), (Some("too-new"), Some(766)));
    assert!(read_lines(&freeze).iter().any(|x| x["kind"] == "instance-ahead"), "the freeze tool ran");
}

/// L4 (review B3; its mutant M16, "too-new not kept on record", survived every test: none moved the instance off a
/// too-new header). The forger's header 60 s old (too new for any honest instance), the providers behind it with no
/// block there; the forger moves on to the next slot: the first header stays raised (no `recovered` for it), the
/// second is raised too, and the state file keeps the first as too new.
#[test]
fn a_too_new_header_stays_raised_after_the_instance_moves_on() {
    let f = fx();
    let d = scratch("too-new-held");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let (a, b) = (forged_at(&s, 128, 2), forged_at(&s, 129, 4));
    let (fa, fb) = (write_state(&d, "a.hex", &a), write_state(&d, "b.hex", &b));
    let now = slot_time(&s, slot + 128) + 60;
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, slot, None, slot - 64)).collect();
    let current = d.join("current.hex");
    std::fs::copy(&fa, &current).unwrap();
    let (log, freeze, seen) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"), d.join("seen.json"));
    let daemon = spawn_watch(&current, &ps.iter().collect::<Vec<_>>(), now, &log, &freeze, &["--state-file", &seen.display().to_string()]);
    let ahead_at = |l: &[Value], at: u64| l.iter().any(|x| x["kind"] == "instance-ahead" && x["slot"].as_u64() == Some(at));
    wait_for_lines(&log, "the first header too new", &|l| ahead_at(l, slot + 128));
    std::fs::copy(&fb, &current).unwrap();
    wait_for_lines(&log, "the second header too new", &|l| ahead_at(l, slot + 129));
    std::thread::sleep(Duration::from_millis(2500));
    let l = read_lines(&log);
    assert!(daemon.stop().0.success());
    let recovered: Vec<&Value> = l.iter().filter(|x| x["kind"] == "recovered" && x["cleared"] == "instance-ahead").collect();
    assert!(recovered.is_empty(), "moving on is not a recovery: {recovered:?}");
    let st: Value = serde_json::from_str(&std::fs::read_to_string(&seen).unwrap()).unwrap();
    assert_eq!((st[(slot + 128).to_string()]["ahead"].as_str(), st[(slot + 129).to_string()]["ahead"].as_str()), (Some("too-new"), Some("too-new")));
    let ran: Vec<u64> = read_lines(&freeze).iter().filter(|x| x["kind"] == "instance-ahead").map(|x| x["slot"].as_u64().unwrap()).collect();
    assert_eq!(ran, vec![slot + 128, slot + 129], "the freeze tool ran once for each");
}

/// L4 (review B3; its mutant M21, "ahead-of-providers cleared by any verdict", survived every test, against the
/// README: it clears only when a later poll confirms that header). The forged header at a slot where the two honest
/// providers have no block and which they have not finalized, the colluder down: `instance-ahead`
/// (`ahead-of-providers`) past the grace. Then, with `--diverge-at 2`, the colluder comes up vouching for it and one
/// honest provider finalizes the slot: `contested`; then the other: `diverged`. `instance-ahead` stays raised throughout.
#[test]
fn an_ahead_of_providers_header_stays_raised_when_it_turns_contested_or_diverged() {
    let f = fx();
    let d = scratch("ahead-held");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let s = state_of(&f.stalled);
    let fs = forged(&s);
    let current = write_state(&d, "f.hex", &fs);
    let honest = [provider(&g, slot, None, slot - 32), provider(&g, slot, None, slot - 32)];
    let colluder = provider(&g, slot, Some(header_json(&forged_root(&fs), slot)), slot + 64);
    colluder.set("/eth/v1/beacon/genesis", 503, "{}".into());
    let (log, freeze) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"));
    let ps = [&honest[0], &honest[1], &colluder];
    let daemon = spawn_watch(&current, &ps, slot_time(&s, slot) + 829, &log, &freeze, &["--diverge-at", "2"]);
    wait_for_lines(&log, "ahead-of-providers", &|l| l.iter().any(|x| x["kind"] == "instance-ahead" && x["why"] == "ahead-of-providers"));
    colluder.set("/eth/v1/beacon/genesis", 200, g.clone());
    honest[0].set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot + 64));
    wait_for_lines(&log, "contested", &|l| l.iter().any(|x| x["kind"] == "providers-disagree"));
    std::thread::sleep(Duration::from_millis(2500));
    honest[1].set("/eth/v1/beacon/headers/finalized", 200, header_json("0x00", slot + 64));
    wait_for_lines(&log, "diverged", &|l| l.iter().any(|x| x["kind"] == "instance-diverged"));
    std::thread::sleep(Duration::from_millis(1500));
    let l = read_lines(&log);
    assert!(daemon.stop().0.success());
    let k: Vec<&str> = l.iter().map(|x| x["kind"].as_str().unwrap_or("")).collect();
    println!("ahead-of-providers, then contested, then diverged: {k:?}");
    assert!(!l.iter().any(|x| x["kind"] == "recovered" && x["cleared"] == "instance-ahead"), "{k:?}");
    assert_eq!(l.iter().filter(|x| x["kind"] == "instance-ahead").count(), 1, "held, not emitted again");
    let ran: Vec<String> = read_lines(&freeze).iter().map(|x| x["kind"].as_str().unwrap_or("").to_string()).collect();
    assert_eq!(ran, vec!["instance-ahead", "instance-diverged"], "the freeze tool ran for each");
}

/// A fresh review of the attestation monitor's fixes: a state file that did not parse (one a later version wrote, a
/// hand edit, or a rollback to a binary before the record by slot and root) was read as empty and rewritten at the
/// first poll, so its fraud records were gone with nothing said. It is now moved aside, kept, and a critical
/// `state-unreadable` names where.
#[test]
fn a_state_file_that_does_not_parse_is_kept_and_said() {
    let f = fx();
    let d = scratch("unreadable-state");
    let slot = f.stalled["finalized_slot"].as_u64().unwrap();
    let g = sepolia_genesis();
    let ps: Vec<Server> = (0..3).map(|_| provider(&g, slot, Some(header_11549664()), slot)).collect();
    let current = write_state(&d, "stalled.hex", &state_of(&f.stalled));
    let seen = d.join("seen.json");
    // Not JSON, and not UTF-8 either (a review of the fix: such a file failed the text read and was taken for none).
    let text: Vec<u8> = [b"{ \"15625000\": [ {\"root\": \"0xab\" , ".as_slice(), &[0xff, 0xfe], b" not json"].concat();
    std::fs::write(&seen, &text).unwrap();
    let (log, freeze, status) = (d.join("alerts.jsonl"), d.join("freeze.jsonl"), d.join("status.json"));
    let child = spawn_watch(
        &current,
        &ps.iter().collect::<Vec<_>>(),
        secs(&f.stalled["time_ms"]),
        &log,
        &freeze,
        &["--state-file", &seen.display().to_string(), "--status-file", &status.display().to_string()],
    );
    let l = wait_for_lines(&log, "the unreadable state file said", &|l| l.iter().any(|x| x["kind"] == "state-unreadable"));
    // In the status file too (the host's alarms read it), not only once in the log (a review of the fix).
    let deadline = std::time::Instant::now() + Duration::from_secs(30);
    let in_status = loop {
        let st: Value = std::fs::read_to_string(&status).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default();
        let listed = st["alerts"].as_array().is_some_and(|a| a.iter().any(|x| x["kind"] == "state-unreadable"));
        if listed || std::time::Instant::now() > deadline {
            break listed;
        }
        std::thread::sleep(Duration::from_millis(200));
    };
    assert!(child.stop().0.success());
    assert!(in_status, "state-unreadable is not in the status file's alerts");
    let said = l.iter().find(|x| x["kind"] == "state-unreadable").unwrap();
    assert_eq!(said["level"], "critical", "{said}");
    let aside: Vec<_> = std::fs::read_dir(&d)
        .unwrap()
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.file_name().and_then(|n| n.to_str()).is_some_and(|n| n.starts_with("seen.unreadable-")))
        .collect();
    assert_eq!(aside.len(), 1, "the unreadable state file was not kept aside");
    assert_eq!(std::fs::read(&aside[0]).unwrap(), text);
    // A restart (the state file rewritten healthy by the run above): still said while the file moved aside is there.
    let log2 = d.join("alerts-2.jsonl");
    let child = spawn_watch(
        &current,
        &ps.iter().collect::<Vec<_>>(),
        secs(&f.stalled["time_ms"]),
        &log2,
        &freeze,
        &["--state-file", &seen.display().to_string()],
    );
    wait_for_lines(&log2, "the file kept aside said again after a restart", &|l| l.iter().any(|x| x["kind"] == "state-unreadable"));
    assert!(child.stop().0.success());
}
