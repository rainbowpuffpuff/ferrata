//! `ci_zone_040`'s checkpoint (`fidelity_lez_0_4_0::ci_zone`) over real LEZ v0.4.0 blocks:
//! - the four-key zone's blocks from its genesis (checkpoint-core's `tests/data/zone-v040-four-keys-1/`, a v0.4.0
//!   sequencer's, from block 1 with parent hash zero, as CI's standalone sequencer serves its own), under the test
//!   committee from the vault's genesis state; only checkpoint-core's `lez-0-4-0` build reads them;
//! - the zone round trip's blocks 26..=114 (`tests/data/zone-bridge-v040/`, with the bridge's two burns) from a parent
//!   at block 25: the same two burns and burn root as the zone piece's real checkpoint over them;
//! - a driver's published block log (`tests/data/sequencer-attest-v040-1/blocks.borsh`, program bytecode removed):
//!   refused;
//! - and the binary itself (`ci_zone_040`, run as a subprocess on files in Cargo's per-target temporary directory).

use attestor_core::{verify_attestation, verify_certificate, Deployment};
use checkpoint_core::input::CheckpointInputB;
use checkpoint_core::lez_0_4_0::{parse_block, prover, NoVisitor};
use checkpoint_core::mantle::inscription_msg_id;
use checkpoint_core::state::key_set_hash;
use checkpoint_core::state::State;
use fidelity_lez_0_4_0::ci_zone::{
    checkpoint, config, genesis_state, sequencer_key, stale_blocks, Inscription, N, POSTING_TIMEFRAME,
};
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
    include_str!("../../crates/checkpoint-core/tests/data/zone-v040-four-keys-1/blocks.hex")
        .lines()
        .map(|l| hex::decode(l.trim()).unwrap())
        .collect()
}

#[test]
fn the_four_key_zones_blocks_from_genesis_check_under_the_test_committee() {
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

    // Only the v0.4.0 build reads these blocks: the release candidates' rule (B) programs refuse the same input.
    let input = CheckpointInputB::decode(&cp.input).unwrap();
    assert!(checkpoint_core::rule_b::run_checkpoint_b(&input).is_err());
    assert!(checkpoint_core::bedrock_0_3_5::rule::run_checkpoint_b(&input).is_err());

    // Every attestation attests T, with the message id of T's inscription in the input, under the committee's key set.
    let header = parse_block(&blocks[11], &mut NoVisitor).unwrap().header;
    let parent: [u8; 32] = input.producer.suffix[..32].try_into().unwrap();
    let signer: [u8; 32] = input.producer.suffix[32..64].try_into().unwrap();
    let final_msg_id = inscription_msg_id(&c.channel_id, &blocks[11], &parent, &signer);
    let d = Deployment {
        evm_chain_id: c.evm_chain_id,
        vault: c.vault,
        lez_config_id: c.config_id(),
        channel_id: c.channel_id,
    };
    let ksh = key_set_hash(&genesis.keys, POSTING_TIMEFRAME);
    assert_eq!(input.attestations.len(), 3);
    for a in &input.attestations {
        assert_eq!((a.tip.tip_id, a.tip.tip_hash, a.tip.final_msg_id), (12, header.hash, final_msg_id));
        assert!(genesis.keys.contains(&a.channel_key));
        assert!(verify_certificate(&a.channel_key, &d, &a.att_key, &a.certificate));
        assert!(verify_attestation(&a.att_key, &d, &ksh, &a.tip, &a.signature));
    }

    // Another key set than the committee's (the producer's key replaced): the checkpoint is refused.
    let mut other = genesis.clone();
    other.keys[(12 % N) as usize] = [0x77; 32];
    assert!(checkpoint(&c, &other, &blocks[..12], 11).is_err());
    // A T past the given blocks.
    assert!(checkpoint(&c, &genesis, &blocks[..12], 12).is_err());
}

#[test]
fn the_inscription_is_a_0_3_5_transaction_the_guest_checks() {
    let blocks = four_key_blocks();
    let c = config(&identity()).unwrap();
    let key = sequencer_key(1);
    let ins = Inscription::new(&key, &c, &blocks[4], &[9; 32]).unwrap();
    let checked =
        checkpoint_core::bedrock_0_3_5::mantle::check(&ins.elided(), &blocks[4], &c.channel_id, &c.bedrock_genesis_id)
            .unwrap();
    assert_eq!((checked.signer, checked.parent), (key.verifying_key().to_bytes(), [9; 32]));
    // Under another fork digest, or for another block, it does not check.
    assert!(
        checkpoint_core::bedrock_0_3_5::mantle::check(&ins.elided(), &blocks[4], &c.channel_id, &[0x12; 32]).is_err()
    );
    assert!(checkpoint_core::bedrock_0_3_5::mantle::check(
        &ins.elided(),
        &blocks[5],
        &c.channel_id,
        &c.bedrock_genesis_id
    )
    .is_err());
}

#[test]
fn the_zone_round_trips_blocks_give_its_two_burns() {
    let data = include_bytes!("data/zone-bridge-v040/zone-25-114.input");
    let real = CheckpointInputB::decode(data).unwrap();
    let blocks: Vec<Vec<u8>> = real.blocks.iter().map(|b| b.to_vec()).collect();
    let first = parse_block(&blocks[0], &mut NoVisitor).unwrap().header;
    assert_eq!((first.block_id, blocks.len()), (26, 89));
    let parent = State { tip_id: first.block_id - 1, tip_hash: first.prev_block_hash, ..genesis_state() };
    let cp = checkpoint(&real.config, &parent, &blocks, blocks.len() - 1).unwrap();
    let j = &cp.outcome.journal;
    assert_eq!((j.tip_id, j.burn_count), (114, 2));
    assert_eq!(hex::encode(j.burn_root), "e3a8e11501cdc6deb4696ad5020e8ae9ebd4615e1dcb86c260fb131a98cfc237");
}

/// A driver's published block log (program-loader `WriteSegment`s without their bytecode, the original hashes kept) is
/// not the sequencer's chain: its 22 stripped blocks are named and the checkpoint is refused.
#[test]
fn a_published_block_log_is_refused() {
    let served: Vec<common::block::Block> =
        borsh::from_slice(include_bytes!("data/sequencer-attest-v040-1/blocks.borsh")).unwrap();
    let blocks: Vec<Vec<u8>> = served.iter().map(|b| borsh::to_vec(b).unwrap()).collect();
    let stale = stale_blocks(&blocks).unwrap();
    let expected: Vec<u64> = (2..=8).chain(10..=16).chain(18..=20).chain(83..=87).collect();
    assert_eq!(stale, expected, "the blocks of the run's 22 WriteSegments (its segments.tsv)");
    assert!(stale_blocks(&four_key_blocks()).unwrap().is_empty());
    let c = config(&identity()).unwrap();
    assert!(checkpoint(&c, &genesis_state(), &blocks, blocks.len() - 1).is_err());
}

fn tmp(name: &str) -> PathBuf {
    let dir = Path::new(env!("CARGO_TARGET_TMPDIR")).join("ci_zone").join(name);
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

fn ci_zone(args: &[&str]) -> (bool, String) {
    let out = Command::new(env!("CARGO_BIN_EXE_ci_zone_040")).args(args).output().unwrap();
    (out.status.success(), format!("{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr)))
}

/// The checkpoint-fee recipient the binary is given in these tests (`--prover`): any nonzero address.
const PROVER: &str = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";

/// The binary on files: genesis; the four-key zone's exact chain refused for collecting no burn (no file written),
/// accepted with `--allow-no-burn yes` (T the last block, or `--tip`); a published log refused, naming its cause. Every
/// checkpoint names its prover (F-1): the input is the rule's input then the prover, the journal 18 words whose word 17
/// is the prover; without `--prover`, or with the zero address, nothing is written.
#[test]
fn the_binary_writes_the_checkpoint_only_for_an_exact_chain_and_a_burn_or_the_flag() {
    let dir = tmp("cli");
    let identity_file = dir.join("identity.json");
    std::fs::write(&identity_file, identity().to_string()).unwrap();
    let id = identity_file.to_str().unwrap();
    let mut four = u32::try_from(four_key_blocks().len()).unwrap().to_le_bytes().to_vec();
    four_key_blocks().iter().for_each(|b| four.extend_from_slice(b));
    let exact = dir.join("four-key.borsh");
    std::fs::write(&exact, four).unwrap();
    let published = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/sequencer-attest-v040-1/blocks.borsh");

    let (ok, out) = ci_zone(&["genesis", "--identity", id]);
    assert!(ok, "{out}");
    let genesis: serde_json::Value = serde_json::from_str(&out).unwrap();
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
    let cases: [(Option<&str>, &str); 3] =
        [(None, "--prover <0x address>"), (Some(zero.as_str()), "zero address"), (Some("0x1234"), "40 hex digits")];
    for (bad, why) in cases {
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
    assert_eq!((meta["staleHashes"].as_u64(), meta["relinkedBlocks"].as_u64()), (Some(0), Some(0)));
    let input = std::fs::read(accepted.join("cp-ci-b.input")).unwrap();
    let (rule, named) = prover::split(&input).unwrap();
    assert_eq!(format!("0x{}", hex::encode(named)), PROVER, "the input's last 20 bytes are the prover");
    assert!(CheckpointInputB::decode(rule).is_ok(), "the input before the prover is the rule's input");
    assert!(CheckpointInputB::decode(&input).is_err(), "the whole input is not a bare rule input");
    assert_eq!(meta["inputBytes"].as_u64(), Some(input.len() as u64));
    let journal = hex::decode(meta["journal"].as_str().unwrap().trim_start_matches("0x")).unwrap();
    assert_eq!(journal.len(), prover::JOURNAL_LEN, "18 words");
    assert_eq!(format!("0x{}", hex::encode(prover::prover_of(&journal).unwrap())), PROVER, "journal word 17");
    assert_eq!(meta["prover"].as_str(), Some(PROVER));

    let tip = dir.join("tip");
    let args =
        ["checkpoint", "--identity", id, "--blocks", exact.to_str().unwrap(), "--out-dir", tip.to_str().unwrap()];
    let (ok, out) = ci_zone(&[&args[..], &["--allow-no-burn", "yes", "--tip", "50", "--prover", PROVER]].concat());
    assert!(ok, "{out}");
    let meta: serde_json::Value = serde_json::from_slice(&std::fs::read(tip.join("cp-ci-b.json")).unwrap()).unwrap();
    assert_eq!((meta["tipId"].as_u64(), meta["blocks"].as_u64()), (Some(50), Some(50)));

    let stale = dir.join("stale");
    let args = [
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
    ];
    let (ok, out) = ci_zone(&args);
    assert!(!ok && out.contains("run directory") && out.contains("WriteSegment"), "{out}");
    // Every stripped block named (round 10: the message named the first eight only, and no test read it).
    let ids: Vec<u64> = (2..=8).chain(10..=16).chain(18..=20).chain(83..=87).collect();
    assert!(out.contains(&format!("22 block(s) do not carry the hash of their own content (ids {ids:?})")), "{out}");
    assert!(!stale.join("cp-ci-b.input").exists() && !stale.join("cp-ci-b.json").exists());
}
