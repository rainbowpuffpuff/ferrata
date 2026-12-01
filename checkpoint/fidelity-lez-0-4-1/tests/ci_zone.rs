//! `ci_zone_041`'s checkpoint (`fidelity_lez_0_4_1::ci_zone`, the shared code of the 0-4-0 crate) over real LEZ
//! v0.4.0 blocks — the four-key zone's blocks from its genesis (checkpoint-core's `tests/data/zone-v040-four-keys-1/`,
//! which a v0.4.1 zone's blocks encode alike; see this crate's lib doc) under the test committee from the vault's
//! genesis state — and the binary itself, run as a subprocess on files in Cargo's per-target temporary directory.
//! What this checks beyond the 0-4-0 crate's own tests: that the shared code builds and runs against LEZ v0.4.1's
//! crates (zone-sdk v0.2.1, Logos Blockchain 0.4.0) and that the binary names LEZ v0.4.1 in its answers. The fuller
//! behaviour (the zone round trip's blocks with their two burns, a published block log refused) is
//! fidelity-lez-0-4-0's `tests/ci_zone.rs`, whose data a v0.4.1 zone run will complement once one exists.

use fidelity_lez_0_4_1::ci_zone::{checkpoint, config, genesis_state, sequencer_key, stale_blocks, N};
use serde_json::json;
use std::path::{Path, PathBuf};
use std::process::Command;

fn identity() -> serde_json::Value {
    json!({
        "evm_chain_id": 31337,
        "vault": format!("0x{}", "aa".repeat(20)),
        "bedrock_genesis_id": format!("0x{}", "11".repeat(32)),
        "channel_id": format!("0x{}", "22".repeat(32)),
        "bridge_header": format!("0x{}", "33".repeat(32)),
        "bridge_image_id": format!("0x{}", "44".repeat(32)),
        "attestation_root_id": format!("0x{}", "55".repeat(32)),
        "salt": format!("0x{}", "66".repeat(32)),
    })
}

fn four_key_blocks() -> Vec<Vec<u8>> {
    include_str!("../../../crates/checkpoint-core/tests/data/zone-v040-four-keys-1/blocks.hex")
        .lines()
        .map(|l| hex::decode(l.trim()).unwrap())
        .collect()
}

#[test]
fn the_four_key_zones_blocks_from_genesis_check_under_the_test_committee() {
    use checkpoint_core::lez_0_4_0::{parse_block, NoVisitor};
    let blocks = four_key_blocks();
    let c = config(&identity()).unwrap();
    let genesis = genesis_state();
    assert_eq!(
        parse_block(&blocks[0], &mut NoVisitor).unwrap().header.prev_block_hash,
        [0; 32],
        "block 1 is a genesis"
    );
    let cp = checkpoint(&c, &genesis, &blocks[..12], 11).unwrap();
    let out = &cp.outcome;
    let j = &out.journal;
    assert_eq!((j.tip_id, j.burn_count, j.n, j.t, out.attestors), (12, 0, N, 3, 3));
    assert_eq!(j.parent_state, genesis.digest(), "the checkpoint starts at the vault's genesis state");
    assert_eq!(j.lez_config_id, c.config_id());
    assert_eq!(out.producer, sequencer_key(12 % N).verifying_key().to_bytes(), "T inscribed by key id(T) mod N");
    assert!(stale_blocks(&blocks).unwrap().is_empty(), "every block carries its own hash");
}

/// The checkpoint-fee recipient the binary is given in these tests (`--prover`): any nonzero address.
const PROVER: &str = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";

fn tmp(name: &str) -> PathBuf {
    let dir = Path::new(env!("CARGO_TARGET_TMPDIR")).join("ci_zone_041").join(name);
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

fn ci_zone(args: &[&str]) -> (bool, String) {
    let out = Command::new(env!("CARGO_BIN_EXE_ci_zone_041")).args(args).output().unwrap();
    (out.status.success(), format!("{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr)))
}

/// The binary on files: genesis names LEZ v0.4.1; the four-key zone's exact chain is refused for collecting no burn
/// (no file written) and accepted with `--allow-no-burn yes`; without `--prover`, or with the zero address, nothing is
/// written; a published log (program bytecode removed) is refused, naming its cause.
#[test]
fn the_binary_writes_the_checkpoint_only_for_an_exact_chain_and_a_burn_or_the_flag() {
    use checkpoint_core::input::CheckpointInputB;
    use checkpoint_core::lez_0_4_0::prover;
    let dir = tmp("cli");
    let identity_file = dir.join("identity.json");
    std::fs::write(&identity_file, identity().to_string()).unwrap();
    let id = identity_file.to_str().unwrap();
    let mut four = u32::try_from(four_key_blocks().len()).unwrap().to_le_bytes().to_vec();
    four_key_blocks().iter().for_each(|b| four.extend_from_slice(b));
    let exact = dir.join("four-key.borsh");
    std::fs::write(&exact, four).unwrap();
    let published =
        concat!(env!("CARGO_MANIFEST_DIR"), "/../fidelity-lez-0-4-0/tests/data/sequencer-attest-v040-1/blocks.borsh");

    let (ok, out) = ci_zone(&["genesis", "--identity", id]);
    assert!(ok, "{out}");
    let genesis: serde_json::Value = serde_json::from_str(&out).unwrap();
    assert_eq!(genesis["lez"], "v0.4.1");
    assert_eq!(genesis["genesisState"], format!("0x{}", hex::encode(genesis_state().digest())));

    let refused = dir.join("refused");
    let (ok, out) = ci_zone(&[
        "checkpoint",
        "--identity",
        id,
        "--blocks",
        exact.to_str().unwrap(),
        "--out-dir",
        refused.to_str().unwrap(),
        "--prover",
        PROVER,
    ]);
    assert!(!ok && out.contains("collected no burn"), "{out}");
    assert!(!refused.join("cp-ci-b.input").exists() && !refused.join("cp-ci-b.json").exists());

    let accepted = dir.join("accepted");
    let args =
        ["checkpoint", "--identity", id, "--blocks", exact.to_str().unwrap(), "--out-dir", accepted.to_str().unwrap()];
    let zero = format!("0x{}", "00".repeat(20));
    for (bad, why) in
        [(None, "--prover <0x address>"), (Some(zero.as_str()), "zero address"), (Some("0x1234"), "40 hex digits")]
    {
        let mut extra = vec!["--allow-no-burn", "yes"];
        if let Some(p) = bad {
            extra.extend(["--prover", p]);
        }
        let (ok, out) = ci_zone(&[&args[..], &extra[..]].concat());
        assert!(!ok && out.contains(why), "{bad:?}: {out}");
        assert!(!accepted.join("cp-ci-b.input").exists(), "{bad:?}: an input was written");
    }
    let (ok, out) = ci_zone(&[&args[..], &["--allow-no-burn", "yes", "--prover", PROVER]].concat());
    assert!(ok, "{out}");
    let meta: serde_json::Value =
        serde_json::from_slice(&std::fs::read(accepted.join("cp-ci-b.json")).unwrap()).unwrap();
    assert_eq!(
        (meta["tipId"].as_u64(), meta["burnCount"].as_u64(), meta["blocks"].as_u64()),
        (Some(107), Some(0), Some(107))
    );
    assert_eq!(meta["parentState"], genesis["genesisState"]);
    assert!(meta["description"].as_str().unwrap().contains("on LEZ v0.4.1"), "{}", meta["description"]);
    let input = std::fs::read(accepted.join("cp-ci-b.input")).unwrap();
    let (rule, named) = prover::split(&input).unwrap();
    assert_eq!(format!("0x{}", hex::encode(named)), PROVER, "the input's last 20 bytes are the prover");
    assert!(CheckpointInputB::decode(rule).is_ok(), "the input before the prover is the rule's input");

    let stale = dir.join("stale");
    let (ok, out) = ci_zone(&[
        "checkpoint",
        "--identity",
        id,
        "--blocks",
        published,
        "--out-dir",
        stale.to_str().unwrap(),
        "--allow-no-burn",
        "yes",
        "--prover",
        PROVER,
    ]);
    assert!(!ok && out.contains("run directory") && out.contains("WriteSegment"), "{out}");
    assert!(!stale.join("cp-ci-b.input").exists() && !stale.join("cp-ci-b.json").exists());
}
