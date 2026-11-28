//! `ci_zone` for LEZ v0.4.0 (`fidelity_lez_0_4_0::ci_zone`): the zone side of CI's round trip over the sequencer's own
//! v0.4.0 blocks, for the rule (B) guest `checkpoint_b_lez040`.
//!
//! ```text
//! ci_zone_040 genesis --identity <identity.json>
//!     the deployment the vault is built with: configId and genesisState (stdout, JSON)
//! ci_zone_040 checkpoint --identity <identity.json> --blocks <blocks.borsh> --out-dir <dir> [--tip <block id>]
//!     [--allow-no-burn yes]
//!     <dir>/cp-ci-b.input   the rule (B) guest's input
//!     <dir>/cp-ci-b.json    the journal the rule gives natively on those bytes, and its fields
//! ```
//!
//! `identity.json`: `ci_zone`'s format (`fidelity_lez_0_4_0::ci_zone::config`). `blocks.borsh`: `borsh(Vec<Block>)` of
//! LEZ v0.4.0, the sequencer's blocks from its first (id 1) on, byte for byte as it made them: the unabridged block log
//! a driver keeps in its run directory (`<--run-dir>/blocks.borsh`; not `crown-driver export`'s published log, whose
//! program bytecode is removed: refused, as any chain that does not carry its own hashes). `T` is the last block, or
//! the one with id `--tip`; a checkpoint that collects no burn is refused (as `ci_zone`'s), unless `--allow-no-burn
//! yes`.
use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;

use anyhow::{bail, ensure, Context as _, Result};
use checkpoint_core::hash::threshold;
use checkpoint_core::tree::zero_hashes;
use fidelity_lez_0_4_0::ci_zone::{checkpoint, config, genesis_state, stale_blocks, N_MIN, T_MIN};
use serde_json::{json, Value};

fn hx(bytes: &[u8]) -> String {
    format!("0x{}", hex::encode(bytes))
}

fn options(args: &[String]) -> Result<BTreeMap<String, String>> {
    let mut opts = BTreeMap::new();
    let mut it = args.iter();
    while let Some(k) = it.next() {
        let key = k.strip_prefix("--").with_context(|| format!("unexpected argument {k}"))?;
        opts.insert(key.to_string(), it.next().with_context(|| format!("--{key} wants a value"))?.clone());
    }
    Ok(opts)
}

fn read_json(path: &str) -> Result<Value> {
    serde_json::from_slice(&fs::read(path).with_context(|| format!("reading {path}"))?)
        .with_context(|| path.to_string())
}

fn cmd_genesis(opts: &BTreeMap<String, String>) -> Result<()> {
    let config = config(&read_json(opts.get("identity").context("--identity")?)?)?;
    let state = genesis_state();
    let n = u32::try_from(state.keys.len())?;
    let out = json!({
        "configId": hx(&config.config_id()),
        "genesisState": hx(&state.digest()),
        "nMin": N_MIN,
        "tMin": T_MIN,
        "n": n,
        "t": threshold(n),
        "genesisTip": {"id": state.tip_id, "hash": hx(&state.tip_hash)},
        "lez": "v0.4.0",
    });
    println!("{}", serde_json::to_string_pretty(&out)?);
    Ok(())
}

fn cmd_checkpoint(opts: &BTreeMap<String, String>) -> Result<()> {
    let config = config(&read_json(opts.get("identity").context("--identity")?)?)?;
    let path = opts.get("blocks").context("--blocks <blocks.borsh>")?;
    let data = fs::read(path).with_context(|| format!("reading {path}"))?;
    let served: Vec<common::block::Block> =
        borsh::from_slice(&data).with_context(|| format!("{path}: borsh(Vec<Block>) of LEZ v0.4.0"))?;
    let blocks: Vec<Vec<u8>> = served.iter().map(borsh::to_vec).collect::<std::io::Result<_>>()?;
    ensure!(!blocks.is_empty(), "{path}: no block");
    let t_index = match opts.get("tip") {
        None => blocks.len() - 1,
        Some(id) => {
            let id: u64 = id.parse().context("--tip: a block id")?;
            served.iter().position(|b| b.header.block_id == id).with_context(|| format!("no block {id} in {path}"))?
        }
    };
    let dir = PathBuf::from(opts.get("out-dir").context("--out-dir")?);
    fs::create_dir_all(&dir)?;

    let parent = genesis_state();
    let stale = stale_blocks(&blocks[..=t_index])?;
    if !stale.is_empty() {
        bail!(
            "{} block(s) do not carry the hash of their own content (ids {:?}{}): not the sequencer's chain as it \
             hashed it. A driver's published log (crown-driver export's blocks.borsh) has every program-loader \
             WriteSegment's bytecode removed (segments.tsv lists them); give the unabridged log of the driver's run \
             directory (<--run-dir>/blocks.borsh)",
            stale.len(),
            &stale[..stale.len().min(8)],
            if stale.len() > 8 { ", ..." } else { "" }
        );
    }
    let cp = checkpoint(&config, &parent, &blocks[..=t_index], t_index)?;
    let j = &cp.outcome.journal;
    if j.burn_count == 0 && opts.get("allow-no-burn").map(String::as_str) != Some("yes") {
        bail!("the checkpoint collected no burn from the given blocks");
    }
    let transactions: usize = served[..=t_index].iter().map(|b| b.body.transactions.len()).sum();
    let meta = json!({
        "kind": "checkpoint-b",
        "guest": "checkpoint_b_lez040",
        "description": format!(
            "CI round trip on LEZ v0.4.0: rule (B) over the sequencer's blocks {}..={} ({transactions} transactions), \
             T inscribed by test sequencer key {}, n = {}, t = {}",
            served[0].header.block_id, served[t_index].header.block_id, cp.producer_key, j.n, j.t
        ),
        "journal": hx(&j.encode()),
        "evmChainId": hx(&j.evm_chain_id),
        "vault": hx(&j.vault),
        "lezConfigId": hx(&j.lez_config_id),
        "nMin": j.n_min,
        "tMin": j.t_min,
        "parentState": hx(&j.parent_state),
        "newState": hx(&j.new_state),
        "burnRoot": hx(&j.burn_root),
        "burnCount": j.burn_count,
        "importedLeafCount": j.imported_leaf_count,
        "sunset": j.sunset,
        "echoNonce": hx(&j.echo_nonce),
        "tipId": j.tip_id,
        "tipHash": hx(&j.tip_hash),
        "n": j.n,
        "t": j.t,
        "attestors": cp.outcome.attestors,
        "burnRootCheck": hx(&cp.outcome.new_state.burns.root(&zero_hashes())),
        "blocks": t_index + 1,
        // Always 0: a chain whose blocks do not carry their own hashes is refused above (8eb24941's `--relink` is gone).
        "staleHashes": 0,
        "relinkedBlocks": 0,
        "inputBytes": cp.input.len(),
    });
    fs::write(dir.join("cp-ci-b.input"), &cp.input)?;
    fs::write(dir.join("cp-ci-b.json"), serde_json::to_string_pretty(&meta)? + "\n")?;
    println!("{}", serde_json::to_string(&meta)?);
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (cmd, rest) = args.split_first().context("ci_zone_040 genesis | checkpoint")?;
    let opts = options(rest)?;
    match cmd.as_str() {
        "genesis" => cmd_genesis(&opts),
        "checkpoint" => cmd_checkpoint(&opts),
        other => bail!("unknown command {other}"),
    }
}
