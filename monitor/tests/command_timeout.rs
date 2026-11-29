//! C-4: a hung node or alert command must fail within --command-timeout, not stop the poll loop forever.

use std::time::{Duration, Instant};

use clap::Parser;
use ferrata_monitor::alert::{Alerts, Level, DEFAULT_COMMAND_TIMEOUT};
use ferrata_monitor::cli::RunArgs;
use ferrata_monitor::node::NodeSource;

#[derive(Parser)]
struct Args {
    #[command(flatten)]
    run: RunArgs,
}

fn parse(extra: &[&str]) -> Result<RunArgs, clap::Error> {
    let mut argv = vec![
        "monitor",
        "--rpc",
        "http://127.0.0.1:9",
        "--vault",
        "0x0000000000000000000000000000000000000001",
        "--chain-id",
        "31337",
        "--node",
        "file:unused.json",
        "--state",
        "unused",
    ];
    argv.extend_from_slice(extra);
    Args::try_parse_from(argv).map(|a| a.run)
}

#[test]
fn command_timeout_is_configurable_and_defaults_to_thirty_seconds() {
    assert_eq!(DEFAULT_COMMAND_TIMEOUT, Duration::from_secs(30));
    assert_eq!(parse(&[]).unwrap().command_timeout, 30);
    assert_eq!(parse(&["--command-timeout", "2"]).unwrap().command_timeout, 2);
    assert!(parse(&["--command-timeout", "0"]).is_err(), "zero would disable a useful deadline");
}

#[test]
fn a_node_command_timeout_is_an_error_and_kills_its_children() {
    let dir = std::path::PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("node-command-timeout");
    std::fs::create_dir_all(&dir).unwrap();
    let late = dir.join("finished");
    let _ = std::fs::remove_file(&late);
    // The background subshell writes its marker a second after the start unless the command's whole process group
    // is killed at the deadline (killing the shell alone leaves it running).
    let node: NodeSource =
        format!("cmd:(sleep 1; printf finished > {}) & sleep 30", late.display()).parse().unwrap();
    let started = Instant::now();
    let error = node.read_with_timeout(Duration::from_millis(100)).unwrap_err();
    assert!(format!("{error:#}").contains("timed out"), "{error:#}");
    assert!(started.elapsed() < Duration::from_secs(3));
    std::thread::sleep(Duration::from_millis(1500));
    assert!(!late.exists(), "a process of the command's group outlived the deadline");
}

#[test]
fn an_alert_command_timeout_returns_and_kills_its_children() {
    let dir = std::path::PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("alert-command-timeout");
    std::fs::create_dir_all(&dir).unwrap();
    let late = dir.join("finished");
    let _ = std::fs::remove_file(&late);
    let alerts = Alerts {
        log: None,
        cmd: Some(format!("cat >/dev/null; (sleep 1; printf finished > {}) & sleep 30", late.display())),
        cmd_level: Some(Level::Info),
        cmd_timeout: Duration::from_millis(100),
        ..Alerts::default()
    };
    let started = Instant::now();
    alerts.emit(Level::Critical, "timeout-test", 0, serde_json::json!({}));
    assert!(started.elapsed() < Duration::from_secs(3));
    std::thread::sleep(Duration::from_millis(1500));
    assert!(!late.exists(), "a process of the command's group outlived the deadline");
}
