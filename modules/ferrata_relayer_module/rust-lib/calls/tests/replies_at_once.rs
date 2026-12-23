//! A daemon that reads Ethereum through `eth_rpc_module` is inside a call of another module while it sets itself
//! up. In Logos Core that call is served on the module's Qt main thread, which every reply of the module holds:
//! `start` and `stop` must reply without waiting for the daemon (RFP-022 U.3: a clean stop path). The call here is
//! a stand-in held until the test lets it go, as the main thread would hold it. Its own test binary: the call is
//! installed once per process.

use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use ferrata_relayer_calls::Daemon;
use serde_json::{json, Value};

static HOLD: AtomicBool = AtomicBool::new(true);
static ENTERED: AtomicUsize = AtomicUsize::new(0);

/// Logos Core's call of another module, held until the test lets it go; then the module is away.
fn held(_module: &str, _method: &str, _args: &Value, _timeout: Duration) -> Result<String, String> {
    ENTERED.fetch_add(1, Ordering::SeqCst);
    while HOLD.load(Ordering::SeqCst) {
        std::thread::sleep(Duration::from_millis(10));
    }
    Err("the stand-in eth_rpc_module is away".to_string())
}

fn until(what: &str, secs: u64, f: impl Fn() -> bool) {
    let t0 = Instant::now();
    while !f() {
        assert!(t0.elapsed() < Duration::from_secs(secs), "{what}: not within {secs} s");
        std::thread::sleep(Duration::from_millis(20));
    }
}

#[test]
fn start_and_stop_reply_while_the_daemon_is_inside_a_module_call() {
    ferrata_relayer_calls::set_module_call(held);
    let dir = std::env::temp_dir().join(format!("ferrata-relayer-calls-at-once-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let (state, inbox) = (dir.join("state"), dir.join("inbox"));
    std::fs::create_dir_all(&inbox).unwrap();
    let request = json!({ "args": [
        "--eth-via", "eth_rpc_module", "--chain-id", "11155111",
        "--vault", "0x00000000000000000000000000000000000000f1",
        "--unlocked", "0x00000000000000000000000000000000000000e1",
        "--startup-wait", "0", "--state", state.to_str().unwrap(),
        "run", "--inbox", inbox.to_str().unwrap(), "--poll-secs", "1",
    ] })
    .to_string();

    let t0 = Instant::now();
    let mut d = Daemon::start(&request).expect("the daemon's thread started");
    assert!(t0.elapsed() < Duration::from_secs(5), "start waited for the daemon: {:?}", t0.elapsed());
    until("the daemon inside the module call", 30, || ENTERED.load(Ordering::SeqCst) > 0);
    let status: Value = serde_json::from_str(&d.status("")).unwrap();
    assert_eq!((status["running"].clone(), status["waits"].clone()), (json!(true), json!(false)), "{status}");

    let t1 = Instant::now();
    let stop: Value = serde_json::from_str(&d.stop(r#"{"reason":"SIGTERM"}"#)).unwrap();
    assert!(t1.elapsed() < Duration::from_secs(5), "stop waited for the daemon: {:?}", t1.elapsed());
    assert_eq!((stop["running"].clone(), stop["stopping"].clone()), (json!(true), json!(true)), "{stop}");

    // The call returns (the main thread free again): the daemon ends, and status says so.
    HOLD.store(false, Ordering::SeqCst);
    until("the daemon's end", 60, || !d.running());
    let end: Value = serde_json::from_str(&d.status("")).unwrap();
    assert_eq!((end["running"].clone(), end["stopping"].clone()), (json!(false), json!(false)), "{end}");
    let _ = std::fs::remove_dir_all(&dir);
}
