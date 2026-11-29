//! realblocks-crown's LEZ v0.4.0 build (cargo feature `lez-0-4-0`) over the record of the bridge's round trip on a v0.4.0
//! zone of four (`e2e/runs/zone-bridge-v040/`): from the node's recorded answers, session A's identity and three of the
//! four attestors' final attestations it re-derives, byte for byte, the rule (B) input that `checkpoint_b_lez040` proved
//! and the vault accepted, its journal and its burns; the default build (the release candidates' layout) refuses the
//! same blocks. The arguments are `checkpoint/attestor/zone-bridge.sh`'s (`rc_args`, stage `input`). Needs `zstd` and
//! `tar` (the answers are a `.tar.zst`); scratch under `CARGO_TARGET_TMPDIR`.
//!
//! Since internal review F-1 the v0.4.0 build takes `--prover`, the checkpoint-fee recipient LEZ v0.4.0's programs read
//! after the rule's input and commit as journal word 17: the recorded input (made before F-1) is re-derived followed by
//! the prover's 20 bytes, its journal followed by the prover's word; without `--prover` (or with a zero one) the v0.4.0
//! build refuses, and the default build refuses `--prover`.
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use serde_json::Value;

const NAME: &str = "zone-25-114";
/// A checkpoint-fee recipient (an anvil development account, as the post-F-1 proof of this input names).
const PROVER: &str = "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC";

fn run_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../e2e/runs/zone-bridge-v040")
}

/// The package's realblocks-crown, which cargo builds for its integration tests: `CARGO_BIN_EXE_realblocks-crown` where
/// cargo sets it, else beside this test's own executable (`<target>/<profile>/deps/..`).
fn realblocks_crown() -> PathBuf {
    match option_env!("CARGO_BIN_EXE_realblocks-crown") {
        Some(p) => PathBuf::from(p),
        None => std::env::current_exe().unwrap().parent().unwrap().parent().unwrap().join("realblocks-crown"),
    }
}

fn json(path: &Path) -> Value {
    serde_json::from_slice(&fs::read(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()))).unwrap()
}

/// The node's answers unpacked as `zone-bridge.sh`'s `node_dir` does, then realblocks-crown with `rc_args` (and
/// `--prover`, if given).
fn rederive(tag: &str, prover: Option<&str>) -> (PathBuf, Output) {
    let run = run_dir();
    let scratch =
        PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("zone-bridge-v040-{tag}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&scratch);
    fs::create_dir_all(&scratch).unwrap();
    let unpacked = Command::new("sh")
        .arg("-c")
        .arg(r#"zstd -q -d -c "$1" | tar -C "$2" -xf -"#)
        .arg("sh")
        .arg(run.join("zone/node-answers.tar.zst"))
        .arg(&scratch)
        .status()
        .expect("sh, zstd and tar");
    assert!(unpacked.success(), "the node's answers did not unpack");
    let identity = json(&run.join("identity.json"));
    let tip = json(&run.join("zone/attestor-0/final.json"))["tip_id"].as_u64().unwrap().to_string();
    let att = (0..3) // all but the last attestor, as stage input leaves it out
        .map(|i| run.join(format!("zone/attestor-{i}/final.json")).display().to_string())
        .collect::<Vec<_>>()
        .join(",");
    let out = scratch.join("out");
    let s = |v: &Value| v.as_str().unwrap().to_string();
    let output = Command::new(realblocks_crown())
        .arg("--node")
        .arg(scratch.join("node"))
        .arg("--genesis")
        .arg(run.join("lez/session-a/deployment-settings.yaml"))
        .arg("--session-a")
        .arg(run.join("lez/session-a/session-a.json"))
        .args(["--vault", &s(&identity["vault"]), "--config-id", &s(&identity["configId"])])
        .args(["--genesis-state", &s(&identity["genesisState"]), "--tip", &tip, "--n-min", "4", "--t-min", "3"])
        .args(["--att", &att])
        .args(prover.map(|p| ["--prover", p]).into_iter().flatten())
        .arg("--out")
        .arg(&out)
        .args(["--name", NAME])
        .output()
        .unwrap();
    (out, output)
}

#[cfg(feature = "lez-0-4-0")]
#[test]
fn the_v040_build_rederives_the_proven_input_byte_for_byte() {
    let run = run_dir();
    let (out, o) = rederive("v040", Some(PROVER));
    let report = String::from_utf8_lossy(&o.stdout);
    assert!(o.status.success(), "realblocks-crown refused:\n{report}\n{}", String::from_utf8_lossy(&o.stderr));
    assert!(report.contains("all 114 accepted"), "{report}");
    let recorded = run.join("checkpoint");
    let prover = hex::decode(PROVER.trim_start_matches("0x")).unwrap();
    // The input checkpoint_b_lez040 proved before F-1, then the prover: what the post-F-1 program reads.
    let mut want = fs::read(recorded.join(format!("{NAME}.input"))).unwrap();
    want.extend_from_slice(&prover);
    assert!(
        fs::read(out.join(format!("{NAME}.input"))).unwrap() == want,
        "the re-derived input is not the proven one followed by the prover"
    );
    let (meta, proved) = (json(&out.join(format!("{NAME}.json"))), json(&recorded.join(format!("{NAME}.json"))));
    for k in ["new_state", "burn_root", "tip", "first_block", "attestations"] {
        assert_eq!(meta[k], proved[k], "{k}");
    }
    assert_eq!(meta["input_bytes"].as_u64(), Some(want.len() as u64));
    assert_eq!(meta["prover"].as_str().map(str::to_lowercase), Some(PROVER.to_lowercase()));
    // The journal: the 17 words the vault took before F-1 (the Groth16 receipt's), then the prover's word.
    let receipt = fs::read_to_string(recorded.join("receipts/journal.hex")).unwrap();
    let words17 = receipt.trim().trim_start_matches("0x").to_string();
    assert_eq!(words17, proved["journal"].as_str().unwrap());
    let journal = meta["journal"].as_str().unwrap();
    assert_eq!(journal, format!("{words17}{}{}", "00".repeat(12), hex::encode(&prover)));
    let digest = checkpoint_core::hash::sha256_parts(&[hex::decode(journal).unwrap().as_slice()]);
    assert_eq!(hex::encode(digest), meta["journal_sha256"].as_str().unwrap());
    assert_eq!(json(&out.join("burns.json")), json(&recorded.join("burns.json")));
}

#[cfg(feature = "lez-0-4-0")]
#[test]
fn the_v040_build_needs_a_nonzero_prover() {
    let (_, o) = rederive("v040-no-prover", None);
    assert!(!o.status.success(), "the v0.4.0 build wrote an input without a checkpoint-fee recipient");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("--prover is required"), "{err}");
    let (_, o) = rederive("v040-zero-prover", Some("0x0000000000000000000000000000000000000000"));
    assert!(!o.status.success(), "the v0.4.0 build took a zero checkpoint-fee recipient");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("cannot be zero"), "{err}");
}

#[cfg(not(feature = "lez-0-4-0"))]
#[test]
fn the_default_build_refuses_the_v040_blocks() {
    let (_, o) = rederive("default", None);
    assert!(!o.status.success(), "the release candidates' layout accepted v0.4.0's blocks");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("parser refused it"), "{err}");
}

#[cfg(not(feature = "lez-0-4-0"))]
#[test]
fn the_default_build_refuses_a_prover() {
    let (_, o) = rederive("default-prover", Some(PROVER));
    assert!(!o.status.success(), "the release candidates' build took a checkpoint-fee recipient");
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("take no checkpoint-fee recipient"), "{err}");
}
