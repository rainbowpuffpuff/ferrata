//! `ferrata_key_changes`: puts a channel's key changes into a rule (A) input (`ferrata_attestor::key_changes`). Built
//! with the feature `lez-0-4-0`; it reads and writes files only.
//!
//!   ferrata_key_changes --input IN.input --meta IN.json --keys HEX,HEX... --config-tip HEX --changes TX.json,...
//!                       --out OUT
//!
//! IN is what `ferrata_rule_a build` gave over the keys the channel has after the changes; `--keys` and `--config-tip`
//! are those of the state the vault holds; the changes are the channel's transactions as a Logos Blockchain node serves
//! them, in their order. Writes OUT.input and OUT.json.
use std::collections::HashMap;
use std::fs;

use anyhow::{anyhow, Context as _, Result};
use checkpoint_core::input::CheckpointInput;
use checkpoint_core::lez_0_4_0::prover;
use ferrata_attestor::hex_str;
use ferrata_attestor::key_changes::{follow, key_change_of};
use serde_json::Value;

fn main() -> Result<()> {
    let mut options = HashMap::new();
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let name = a.strip_prefix("--").ok_or_else(|| anyhow!("unexpected argument {a} (see the source's doc)"))?;
        options.insert(name.to_string(), args.next().ok_or_else(|| anyhow!("--{name} needs a value"))?);
    }
    let get = |k: &str| options.get(k).with_context(|| format!("--{k} is missing"));
    let json = |path: &str| -> Result<Value> {
        serde_json::from_slice(&fs::read(path).with_context(|| path.to_string())?).with_context(|| path.to_string())
    };
    let input = fs::read(get("input")?)?;
    let (rule_input, _) = prover::split(&input).map_err(|e| anyhow!("--input: {e:?}"))?;
    let config = CheckpointInput::decode(rule_input).map_err(|e| anyhow!("--input: {e:?}"))?.config;
    let keys = get("keys")?.split(',').map(|k| hex_str(k, "--keys")).collect::<Result<Vec<_>>>()?;
    let changes = get("changes")?
        .split(',')
        .map(|f| {
            key_change_of(&json(f)?, &config.channel_id, &config.bedrock_genesis_id).with_context(|| f.to_string())
        })
        .collect::<Result<Vec<_>>>()?;
    let (bytes, meta) =
        follow(&input, &json(get("meta")?)?, keys, hex_str(get("config-tip")?, "--config-tip")?, &changes)?;
    let out = get("out")?;
    fs::write(format!("{out}.input"), &bytes)?;
    fs::write(format!("{out}.json"), serde_json::to_string_pretty(&meta)? + "\n")?;
    println!(
        "{out}: {} key changes, parent state {}, new state {}, n {}, support {}",
        changes.len(),
        meta["parentState"].as_str().unwrap_or("?"),
        meta["newState"].as_str().unwrap_or("?"),
        meta["n"],
        meta["have"]
    );
    Ok(())
}
