//! More of ferrata_attestor's LEZ v0.4.0 build over the real zone of `e2e/runs/zone-v040-four-keys-1/answers` (with
//! `tests/lez_0_4_0.rs`): the CLI end to end (layout, tier, base with the fork digest, rekey, deployment, keygen,
//! certify, two attestors' rounds over saved answers, a repeated round signing the same tip byte for byte, verify,
//! collect of t and t - 1); a block whose receipt was changed after hashing is passed over; a tip whose transaction no
//! longer reproduces the node's hash falls back to the block below; a state of another history refuses, the state's own
//! history resumes. (A second reviewer wrote these tests; two mutations of lib.rs fail them.)
#![cfg(feature = "lez-0-4-0")]

mod support;

use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use checkpoint_core::hash::sha256_parts;
use checkpoint_core::input::CheckpointInputB;
use checkpoint_core::lez_0_4_0::{hash_parsed_block, parse_block, NoVisitor, BLOCK_HASH_PREFIX};
use ferrata_attestor::{
    attestation_from_json, base_from_answers, decode_input, devnet_lez_standin, final_tier, run_b, AttestorState,
    LastSigned, NodeAnswers,
};
use serde_json::{json, Value};
use support::*;

const BIN: &str = env!("CARGO_BIN_EXE_ferrata_attestor");

/// attestor-refusals, built beside this test. Its name has a hyphen, and a shell between cargo and rustc (CI's
/// compile-cache wrapper) drops such variables, so the compile-time path is optional (as in tests/real_refusals.rs).
fn refusals_bin() -> PathBuf {
    if let Some(p) = option_env!("CARGO_BIN_EXE_attestor-refusals") {
        return PathBuf::from(p);
    }
    let exe = std::env::current_exe().unwrap();
    exe.parent().and_then(Path::parent).unwrap().join("attestor-refusals")
}
const FORK_DIGEST: &str = "adcd39fbb80de06acd426a8adf0908d85eb9171140d7e6cb7e1fef9836db2411";
const TIP_SIGNER: &str = "4d5a2a28cd75c1f2a9e96e9a2558c9fbd18041dee124325d8cab3042101c8479";
const RECEIPT_LEN: usize = 65;
const CLI_PROVER: [u8; 20] = [0x42; 20];

fn zone_dir() -> PathBuf {
    dir().join("../../e2e/runs/zone-v040-four-keys-1/answers")
}

fn zone() -> NodeAnswers {
    NodeAnswers::load(&zone_dir()).unwrap()
}

fn honest_lez(a: &NodeAnswers) -> BTreeMap<u64, Option<Vec<u8>>> {
    devnet_lez_standin(a, &channel()).unwrap()
}

fn read(
    a: &NodeAnswers,
    lez: &BTreeMap<u64, Option<Vec<u8>>>,
    state: Option<&AttestorState>,
) -> ferrata_attestor::FinalTier {
    final_tier(a, &mut lez.clone(), &channel(), state).unwrap()
}

/// Locate a recorded inscription without relying on `final_inscriptions`: the adversarial cases are allowed to
/// put their transactions anywhere among a node block's operations.
fn inscription_at(a: &NodeAnswers, id: u64) -> (usize, usize, usize) {
    for (bi, b) in a.blocks.iter().enumerate() {
        for (ti, tx) in b["transactions"].as_array().unwrap().iter().enumerate() {
            for (oi, op) in tx["mantle_tx"]["ops"].as_array().unwrap().iter().enumerate() {
                let payload = op["payload"]["inscription"].as_str().and_then(|s| hex::decode(s).ok());
                if op["opcode"].as_u64() == Some(0x11)
                    && op["payload"]["channel_id"].as_str() == Some(CHANNEL)
                    && payload.is_some_and(|p| p.len() >= 8 && u64::from_le_bytes(p[..8].try_into().unwrap()) == id)
                {
                    return (bi, ti, oi);
                }
            }
        }
    }
    panic!("the recorded zone has no inscription of block {id}");
}

fn copy_answers(dst: &Path) {
    let src = zone_dir();
    fs::create_dir_all(dst.join("blocks")).unwrap();
    for name in ["channel.json", "info.json"] {
        fs::copy(src.join(name), dst.join(name)).unwrap();
    }
    for e in fs::read_dir(src.join("blocks")).unwrap() {
        let e = e.unwrap();
        fs::copy(e.path(), dst.join("blocks").join(e.file_name())).unwrap();
    }
}

fn cli<I, S>(cwd: &Path, args: I) -> Output
where
    I: IntoIterator<Item = S>,
    S: AsRef<OsStr>,
{
    Command::new(BIN).args(args).current_dir(cwd).output().unwrap()
}

fn ok<I, S>(cwd: &Path, args: I) -> Output
where
    I: IntoIterator<Item = S>,
    S: AsRef<OsStr>,
{
    let out = cli(cwd, args);
    assert!(
        out.status.success(),
        "stdout:\n{}\nstderr:\n{}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    out
}

fn read_json(path: impl AsRef<Path>) -> Value {
    serde_json::from_slice(&fs::read(path).unwrap()).unwrap()
}

// A second reviewer's CLI tests of the set-up commands on a complete post-F-1 input (review k51 M-2).
/// A complete v0.4.0 input over the recorded zone. The bare rule is also saved to construct invalid inputs.
fn bound_base(test_name: &str) -> (PathBuf, String) {
    let d = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("lez-0-4-0-{test_name}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    let mut a = zone();
    let keys = format!("{TIP_SIGNER},{},{}", hex::encode(pk(&key("channel-1"))), hex::encode(pk(&key("channel-2"))));
    a.channel["accredited_keys"] = json!(keys.split(',').collect::<Vec<_>>());
    let rule = base_from_answers(&a, &channel(), h(FORK_DIGEST), 90, 107, 3, 2).unwrap();
    let bound = checkpoint_core::lez_0_4_0::prover::append(&rule, &CLI_PROVER).unwrap();
    fs::write(d.join("rule.input"), rule).unwrap();
    fs::write(d.join("bound.input"), bound).unwrap();
    for i in 1..=2 {
        fs::write(d.join(format!("channel-{i}.key")), key(&format!("channel-{i}")).to_bytes()).unwrap();
    }
    (d, keys)
}

/// Read a mutation's output, requiring success from its decoder and the original prover in its final 20 bytes.
fn prover_preserving_output(d: &Path, path: &str) -> Vec<u8> {
    let bytes = fs::read(d.join(path)).unwrap();
    assert!(bytes.ends_with(&CLI_PROVER), "{path}: changed the trailing prover");
    let (_, restored) = decode_input(&bytes).unwrap();
    assert_eq!(restored, CLI_PROVER, "{path}: did not preserve the prover");
    bytes
}

#[test]
fn deployment_reads_a_prover_bound_input() {
    let (d, _) = bound_base("deployment-prover");
    ok(&d, ["deployment", "--input", "bound.input", "--out", "deployment.json"]);
    assert_eq!(read_json(d.join("deployment.json"))["channel_id"], json!(CHANNEL));
}

#[test]
fn retip_preserves_a_prover_bound_input_prover() {
    let (d, _) = bound_base("retip-prover");
    let answers = zone_dir().to_str().unwrap().to_string();
    ok(&d, ["retip", "--base", "bound.input", "--answers", &answers, "--tip", "106", "--out", "retipped.input"]);
    let bytes = prover_preserving_output(&d, "retipped.input");
    let (rule, _) = decode_input(&bytes).unwrap();
    assert_eq!((rule.t_index, rule.blocks.len()), (16, 18));
}

#[test]
fn rekey_preserves_a_prover_bound_input_prover() {
    let (d, keys) = bound_base("rekey-prover");
    ok(
        &d,
        ["rekey", "--base", "bound.input", "--keys", &keys, "--n-min", "3", "--t-min", "2", "--out", "rekeyed.input"],
    );
    let bytes = prover_preserving_output(&d, "rekeyed.input");
    let (rule, _) = decode_input(&bytes).unwrap();
    assert_eq!(rule.parent.keys, keys.split(',').map(h).collect::<Vec<_>>());
    assert_eq!((rule.config.n_min, rule.config.t_min), (3, 2));
}

#[test]
fn rotate_preserves_a_prover_bound_input_prover() {
    let (d, keys) = bound_base("rotate-prover");
    ok(
        &d,
        [
            "rotate",
            "--base",
            "bound.input",
            "--keys",
            &keys,
            "--threshold",
            "2",
            "--signer",
            "1:channel-1.key",
            "--signer",
            "2:channel-2.key",
            "--out",
            "rotated.input",
        ],
    );
    let bytes = prover_preserving_output(&d, "rotated.input");
    let (rule, _) = decode_input(&bytes).unwrap();
    assert_eq!(rule.config_changes.len(), 1);
    assert_eq!(rule.config_changes[0].signatures.len(), 2);
}

#[test]
fn complete_input_commands_refuse_a_zero_prover() {
    let (d, keys) = bound_base("zero-prover");
    let rule = fs::read(d.join("rule.input")).unwrap();
    fs::write(d.join("zero.input"), [rule, vec![0; 20]].concat()).unwrap();
    let answers = zone_dir().to_str().unwrap().to_string();
    let commands: Vec<Vec<&str>> = vec![
        vec!["deployment", "--input", "zero.input", "--out", "zero-deployment.json"],
        vec!["retip", "--base", "zero.input", "--answers", &answers, "--tip", "106", "--out", "zero-retip.input"],
        vec![
            "rekey",
            "--base",
            "zero.input",
            "--keys",
            &keys,
            "--n-min",
            "3",
            "--t-min",
            "2",
            "--out",
            "zero-rekey.input",
        ],
        vec![
            "rotate",
            "--base",
            "zero.input",
            "--keys",
            &keys,
            "--threshold",
            "2",
            "--signer",
            "1:channel-1.key",
            "--signer",
            "2:channel-2.key",
            "--out",
            "zero-rotate.input",
        ],
    ];
    for command in commands {
        let out = cli(&d, &command);
        assert!(!out.status.success(), "{command:?} accepted a zero prover");
        assert!(
            String::from_utf8_lossy(&out.stderr).contains("Zero"),
            "{command:?}: {}",
            String::from_utf8_lossy(&out.stderr)
        );
    }
}


#[test]
fn the_v040_cli_runs_the_zone_from_layout_to_an_accepted_rule_b_input() {
    let d = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("lez-0-4-0-more-cli-{}", std::process::id()));
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();

    assert_eq!(String::from_utf8_lossy(&ok(&d, ["layout"]).stdout).trim(), "v0.4.0");
    let recorded = zone_dir().to_str().unwrap().to_string();
    let tier = ok(&d, ["tier", "--answers", &recorded]);
    let tier: Value = serde_json::from_slice(&tier.stdout).unwrap();
    assert_eq!(tier["tip_id"].as_u64(), Some(107));
    assert_eq!(tier["tip_signer"].as_str(), Some(TIP_SIGNER));
    assert_eq!(tier["blocks_checked"].as_u64(), Some(106));

    ok(
        &d,
        [
            "base",
            "--answers",
            &recorded,
            "--fork-digest",
            FORK_DIGEST,
            "--from",
            "90",
            "--to",
            "107",
            "--n-min",
            "3",
            "--t-min",
            "2",
            "--out",
            "base.input",
        ],
    );

    // Generate every key through the CLI. Its deterministic labels are also the support helpers' devnet labels.
    let mut channel_pubs = Vec::new();
    let mut attestation_pubs = Vec::new();
    for i in 1..=2 {
        let channel = ok(&d, ["keygen", "--seed-label", &format!("channel-{i}"), "--out", &format!("channel-{i}.key")]);
        channel_pubs.push(String::from_utf8_lossy(&channel.stdout).trim().to_string());
        let attestation =
            ok(&d, ["keygen", "--seed-label", &format!("attestation-{i}"), "--out", &format!("attestation-{i}.key")]);
        attestation_pubs.push(String::from_utf8_lossy(&attestation.stdout).trim().to_string());
    }
    assert_eq!(channel_pubs, vec![hex::encode(pk(&key("channel-1"))), hex::encode(pk(&key("channel-2")))]);
    let keys = format!("{TIP_SIGNER},{},{}", channel_pubs[0], channel_pubs[1]);
    let rekey = ok(
        &d,
        ["rekey", "--base", "base.input", "--keys", &keys, "--n-min", "3", "--t-min", "2", "--out", "rekeyed.input"],
    );
    assert!(String::from_utf8_lossy(&rekey.stdout).contains("n = 3, nMin = 3, tMin = 2"));
    let base_bytes = fs::read(d.join("rekeyed.input")).unwrap();
    let base = CheckpointInputB::decode(&base_bytes).unwrap();
    assert_eq!(base.parent.keys, vec![h(TIP_SIGNER), h(&channel_pubs[0]), h(&channel_pubs[1])]);
    assert_eq!((base.parent.tip_id, base.t_index, base.blocks.len()), (89, 17, 18));
    assert_eq!(base.config.bedrock_genesis_id, h(FORK_DIGEST));

    ok(&d, ["deployment", "--input", "rekeyed.input", "--out", "deployment.json"]);
    assert_eq!(read_json(d.join("deployment.json"))["channel_id"], json!(CHANNEL));

    // DIR2 is the recorded zone except that its live channel key set is K. DIR3 is made by the CLI's LEZ stand-in.
    copy_answers(&d.join("answers-k3"));
    let channel_path = d.join("answers-k3/channel.json");
    let mut channel_json = read_json(&channel_path);
    channel_json["accredited_keys"] = json!([TIP_SIGNER, channel_pubs[0], channel_pubs[1]]);
    fs::write(&channel_path, serde_json::to_vec_pretty(&channel_json).unwrap()).unwrap();
    ok(&d, ["devnet-lez-standin", "--answers", "answers-k3", "--out", "lez-answers"]);
    assert_eq!(fs::read_dir(d.join("lez-answers/lez")).unwrap().count(), 107);

    for i in 1..=2 {
        let cert = ok(
            &d,
            [
                "certify",
                "--channel-key",
                &format!("channel-{i}.key"),
                "--att-pub",
                &attestation_pubs[i - 1],
                "--deployment",
                "deployment.json",
                "--out",
                &format!("certificate-{i}.json"),
            ],
        );
        assert!(String::from_utf8_lossy(&cert.stdout).contains(&format!("certified {}", attestation_pubs[i - 1])));
        let att = ok(
            &d,
            [
                "attest",
                "--deployment",
                "deployment.json",
                "--cert",
                &format!("certificate-{i}.json"),
                "--att-key",
                &format!("attestation-{i}.key"),
                "--out",
                &format!("attestation-{i}.json"),
                "--answers",
                "answers-k3",
                "--lez-answers",
                "lez-answers",
                "--state",
                &format!("state-{i}.json"),
            ],
        );
        let stdout = String::from_utf8_lossy(&att.stdout);
        assert!(stdout.contains("final tip 107"), "{stdout}");
        assert!(stdout.contains("blocks 107..=107 followed"), "{stdout}");
        assert!(stdout.contains(&format!("channel key {}", channel_pubs[i - 1])), "{stdout}");

        let published = read_json(d.join(format!("attestation-{i}.json")));
        assert_eq!(published["tip_id"].as_u64(), Some(107));
        assert_eq!(published["channel_key"], json!(channel_pubs[i - 1]));
        assert_eq!(published["attestation_key"], json!(attestation_pubs[i - 1]));
        assert_eq!(
            attestation_from_json(&published).unwrap().tip.tip_hash,
            carried_hash(&honest_lez(&zone())[&107].clone().unwrap())
        );

        // Current behavior: a repeat with the same state is an idempotent re-signing, not a refusal. Ed25519 and all
        // inputs are deterministic, so both the publication and state are exactly unchanged.
        let state_before = fs::read(d.join(format!("state-{i}.json"))).unwrap();
        let attestation_before = fs::read(d.join(format!("attestation-{i}.json"))).unwrap();
        let again = ok(
            &d,
            [
                "attest",
                "--deployment",
                "deployment.json",
                "--cert",
                &format!("certificate-{i}.json"),
                "--att-key",
                &format!("attestation-{i}.key"),
                "--out",
                &format!("attestation-{i}-again.json"),
                "--answers",
                "answers-k3",
                "--lez-answers",
                "lez-answers",
                "--state",
                &format!("state-{i}.json"),
            ],
        );
        assert!(String::from_utf8_lossy(&again.stdout).contains("final tip 107"));
        assert_eq!(fs::read(d.join(format!("attestation-{i}-again.json"))).unwrap(), attestation_before);
        assert_eq!(fs::read(d.join(format!("state-{i}.json"))).unwrap(), state_before);
        assert_eq!(read_json(d.join(format!("state-{i}.json")))["tip_id"].as_u64(), Some(107));
    }

    let verified = ok(
        &d,
        ["verify", "--deployment", "deployment.json", "--att", "attestation-1.json", "--att", "attestation-2.json"],
    );
    let verified = String::from_utf8_lossy(&verified.stdout);
    assert_eq!(verified.matches("verifies (channel key").count(), 2, "{verified}");
    assert_eq!(verified.matches("tip 107)").count(), 2, "{verified}");

    // realblocks-crown writes this post-F-1 form: the strict rule encoding followed by the fee recipient.
    let prover = [0x42; 20];
    let bound =
        checkpoint_core::lez_0_4_0::prover::append(&fs::read(d.join("rekeyed.input")).unwrap(), &prover).unwrap();
    fs::write(d.join("rekeyed.input"), bound).unwrap();

    let too_few = cli(
        &d,
        [
            "collect",
            "--base",
            "rekeyed.input",
            "--att",
            "attestation-1.json",
            "--out",
            "too-few.input",
            "--meta",
            "too-few.json",
            "--name",
            "v040-too-few",
        ],
    );
    assert!(!too_few.status.success());
    assert!(String::from_utf8_lossy(&too_few.stderr).contains("too few attestations"));
    assert!(!d.join("too-few.input").exists());

    ok(
        &d,
        [
            "collect",
            "--base",
            "rekeyed.input",
            "--att",
            "attestation-1.json",
            "--att",
            "attestation-2.json",
            "--out",
            "collected.input",
            "--meta",
            "collected.json",
            "--name",
            "v040-collected",
        ],
    );
    let collected = fs::read(d.join("collected.input")).unwrap();
    let (rule, restored) = decode_input(&collected).unwrap();
    assert_eq!(restored, prover);
    assert_eq!(rule.attestations.len(), 2);
    assert_eq!(run_b(&rule).unwrap().attestors, 2);
    let meta = read_json(d.join("collected.json"));
    assert!(meta["native"].as_str().unwrap().starts_with("accepted: n = 3, t = 2, 2 attestations counted"));
    assert_eq!(meta["tip"].as_u64(), Some(107));
    assert_eq!(meta["attestations"].as_array().unwrap().len(), 2);
    let journal = hex::decode(meta["journal"].as_str().unwrap()).unwrap();
    assert_eq!(checkpoint_core::lez_0_4_0::prover::prover_of(&journal).unwrap(), prover);

    let refusals = Command::new(refusals_bin())
        .current_dir(&d)
        .args([
            "--base",
            "rekeyed.input",
            "--real",
            "attestation-1.json,attestation-2.json",
            "--out-dir",
            "real-refusals",
            "--prefix",
            "v040",
        ])
        .output()
        .unwrap();
    assert!(refusals.status.success(), "{}", String::from_utf8_lossy(&refusals.stderr));
    for case in ["below-t", "outsider", "repeated"] {
        let bytes = fs::read(d.join(format!("real-refusals/v040-{case}.input"))).unwrap();
        let (rule, restored) = decode_input(&bytes).unwrap();
        assert_eq!(restored, prover, "{case}: the refusal input dropped its prover");
        let refusal = run_b(&rule).unwrap_err();
        let meta = read_json(d.join(format!("real-refusals/v040-{case}.json")));
        assert_eq!(meta["expect_refusal"].as_str(), Some(refusal.as_str()), "{case}");
    }
}

#[test]
fn an_extra_block_whose_receipt_success_byte_does_not_rehash_is_passed_over() {
    let mut a = zone();
    let lez = honest_lez(&a);
    let (bi, ti, oi) = inscription_at(&a, 107);
    let original = hex::decode(
        a.blocks[bi]["transactions"][ti]["mantle_tx"]["ops"][oi]["payload"]["inscription"].as_str().unwrap(),
    )
    .unwrap();
    let parsed = parse_block(&original, &mut NoVisitor).unwrap();
    assert_eq!(parsed.receipts.len(), 0, "this recorded idle-zone block has only its two system transactions");

    // Derive a candidate 108 from the recorded tip and its real transaction bytes. The zone's blocks all have empty
    // receipt lists, so put one recorded transaction before those two system transactions and give it one receipt.
    // This is a valid v0.4.0 block whose receipt has a success byte to flip, not an invalid receipt-count encoding.
    #[derive(Default)]
    struct Transactions(Vec<Vec<u8>>);
    impl<'a> checkpoint_core::lez_0_4_0::Visitor<'a> for Transactions {
        fn tx(&mut self, _index: u32, _kind: checkpoint_core::lez_0_4_0::TxKind, bytes: &'a [u8]) {
            self.0.push(bytes.to_vec());
        }
    }
    let mut transactions = Transactions::default();
    parse_block(&original, &mut transactions).unwrap();
    assert_eq!(transactions.0.len(), 2);
    let mut body = 3u32.to_le_bytes().to_vec();
    body.extend(&transactions.0[0]); // the added user transaction
    body.extend(&transactions.0[0]); // fee transaction
    body.extend(&transactions.0[1]); // clock transaction
    body.extend(1u32.to_le_bytes());
    body.push(1); // receipt success = true
    body.extend([0u8; RECEIPT_LEN - 1]);

    let id = 108u64;
    let prev = carried_hash(&original);
    let timestamp = u64::from_le_bytes(original[72..80].try_into().unwrap()) + 1;
    let hash = sha256_parts(&[BLOCK_HASH_PREFIX, &id.to_le_bytes(), &prev, &timestamp.to_le_bytes(), &body]);
    let valid = [&id.to_le_bytes()[..], &prev, &hash, &timestamp.to_le_bytes(), &body, &original[original.len() - 1..]]
        .concat();
    assert!(hash_parsed_block(&valid).unwrap() == carried_hash(&valid));
    let mut malformed = valid.clone();
    // Receipts are the last fixed-width body field before the one-byte Bedrock status. Flip success in the first.
    let success = malformed.len() - 1 - RECEIPT_LEN;
    assert_eq!(malformed[success], 1);
    malformed[success] = 0;
    assert!(parse_block(&malformed, &mut NoVisitor).is_ok());
    assert!(hash_parsed_block(&malformed).unwrap() != carried_hash(&malformed));

    let mut extra = a.blocks[bi]["transactions"][ti].clone();
    extra["mantle_tx"]["ops"][oi]["payload"]["inscription"] = json!(hex::encode(&malformed));
    a.blocks[bi]["transactions"].as_array_mut().unwrap().push(extra);
    let tier = read(&a, &lez, None);
    assert_eq!(tier.tip.tip_id, 107);
    assert_eq!(tier.tip.tip_hash, carried_hash(&lez[&107].clone().unwrap()));
    assert!(
        tier.notes.iter().any(|n| {
            n.contains("not a LEZ block") && n.contains("re-hash") && n.contains("!= carried") && n.contains("op 0")
        }),
        "the read did not explain the rejected receipt mutation: {:?}",
        tier.notes
    );
}

#[test]
fn a_changed_fee_value_in_the_tip_transaction_falls_back_to_block_106() {
    let mut a = zone();
    let lez = honest_lez(&a);
    let (bi, ti, _) = inscription_at(&a, 107);
    let ops = a.blocks[bi]["transactions"][ti]["mantle_tx"]["ops"].as_array_mut().unwrap();
    let fee = ops.iter_mut().find(|op| op["opcode"].as_u64() == Some(0)).unwrap();
    let value = &mut fee["payload"]["outputs"][0]["value"];
    *value = json!(value.as_u64().unwrap() + 1);

    // Resume from the recorded block 106 so the run contains both 106 and the now-bad tip. A stateless first read
    // deliberately starts at the highest final candidate (107), so it cannot demonstrate this fallback.
    let state = AttestorState {
        last: LastSigned { tip_id: 106, tip_hash: carried_hash(&lez[&106].clone().unwrap()) },
        record: None,
    };
    let tier = read(&a, &lez, Some(&state));
    assert_eq!(tier.tip.tip_id, 106);
    assert_eq!(tier.tip.tip_hash, carried_hash(&lez[&106].clone().unwrap()));
    assert!(!tier.hashes.contains_key(&107));
    assert!(
        tier.notes.iter().any(|n| {
            n.contains("block 107: its inscription does not check") && n.contains("no encoding reproduces its hash")
        }),
        "the read did not explain the rejected tip transaction: {:?}",
        tier.notes
    );
}

#[test]
fn a_state_with_the_wrong_hash_at_block_100_refuses_two_histories() {
    let a = zone();
    let lez = honest_lez(&a);
    let mut other = h("00".repeat(32).as_str());
    other[0] ^= 1;
    assert_ne!(other, carried_hash(&lez[&100].clone().unwrap()));
    let state = AttestorState { last: LastSigned { tip_id: 100, tip_hash: other }, record: None };
    let e = final_tier(&a, &mut lez.clone(), &channel(), Some(&state)).unwrap_err();
    assert!(e.to_string().contains("another history"), "{e}");
    assert!(e.to_string().contains("node's block 100"), "{e}");
}

#[test]
fn a_state_with_the_recorded_hash_at_block_100_resumes_at_the_same_tip() {
    let a = zone();
    let lez = honest_lez(&a);
    let state = AttestorState {
        last: LastSigned { tip_id: 100, tip_hash: carried_hash(&lez[&100].clone().unwrap()) },
        record: None,
    };
    let tier = read(&a, &lez, Some(&state));
    assert_eq!(tier.first_block, 100, "the read resumed at the signed block");
    assert_eq!(tier.hashes.keys().copied().collect::<Vec<_>>(), (100..=107).collect::<Vec<_>>());
    assert_eq!(tier.tip.tip_id, 107);
    assert_eq!(tier.tip.tip_hash, carried_hash(&lez[&107].clone().unwrap()));
}
