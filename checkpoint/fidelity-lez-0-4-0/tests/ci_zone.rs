//! `ci_zone_040`'s checkpoint (`fidelity_lez_0_4_0::ci_zone`) over real LEZ v0.4.0 blocks:
//! - the four-key zone's blocks from its genesis (checkpoint-core's `tests/data/zone-v040-four-keys-1/`, a v0.4.0
//!   sequencer's, from block 1 with parent hash zero, as CI's standalone sequencer serves its own), under the test
//!   committee from the vault's genesis state; only checkpoint-core's `lez-0-4-0` build reads them;
//! - the zone round trip's blocks 26..=114 (`tests/data/zone-bridge-v040/`, with the bridge's two burns) from a parent
//!   at block 25: the same two burns and burn root as the zone piece's real checkpoint over them.

use checkpoint_core::input::CheckpointInputB;
use checkpoint_core::lez_0_4_0::{parse_block, NoVisitor};
use checkpoint_core::state::State;
use fidelity_lez_0_4_0::ci_zone::{checkpoint, config, genesis_state, relink, sequencer_key, Inscription, Relinked, N};
use serde_json::json;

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

#[test]
fn relinking_changes_nothing_in_a_chain_that_carries_its_own_hashes_and_links_one_that_does_not() {
    let c = config(&identity()).unwrap();
    let mut blocks = four_key_blocks()[..12].to_vec();
    assert_eq!(relink(&mut blocks, [0; 32]).unwrap(), Relinked { stale_hashes: 0, rewritten: 0 });
    assert!(blocks == four_key_blocks()[..12], "the zone's blocks carry their own hashes");

    // One byte of block 5's header changed: its stored hash is stale and the rule refuses the chain; relinked, the
    // blocks from it on carry new hashes and the checkpoint passes.
    let mut changed = four_key_blocks()[..12].to_vec();
    changed[4][72] ^= 1; // its timestamp's low byte: hashed, and any value parses
    assert!(checkpoint(&c, &genesis_state(), &changed, 11).is_err());
    assert_eq!(relink(&mut changed, [0; 32]).unwrap(), Relinked { stale_hashes: 1, rewritten: 8 });
    assert_eq!(checkpoint(&c, &genesis_state(), &changed, 11).unwrap().outcome.journal.tip_id, 12);
}

/// The case `--relink` is for: a v0.4.0 sequencer's chain as its RPC served it and the live driver re-encoded it
/// (`tests/data/sequencer-attest-v040-1/blocks.borsh`): 22 of its 169 blocks carry a hash of other bytes than their
/// own.
#[test]
fn a_chain_read_back_from_the_rpc_checks_once_relinked() {
    let data = include_bytes!("data/sequencer-attest-v040-1/blocks.borsh");
    let served: Vec<common::block::Block> = borsh::from_slice(data).unwrap();
    let mut blocks: Vec<Vec<u8>> = served.iter().map(|b| borsh::to_vec(b).unwrap()).collect();
    let c = config(&identity()).unwrap();
    let last = blocks.len() - 1;
    assert!(checkpoint(&c, &genesis_state(), &blocks, last).is_err(), "as served, the chain does not link");
    let relinked = relink(&mut blocks, [0; 32]).unwrap();
    assert_eq!(relinked.stale_hashes, 22);
    let cp = checkpoint(&c, &genesis_state(), &blocks, last).unwrap();
    assert_eq!(cp.outcome.journal.tip_id, served[last].header.block_id);
}
