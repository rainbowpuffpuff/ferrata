//! `ferrata_rule_a`: rule (A)'s input builder for a LEZ v0.4.x zone on Logos Blockchain 0.4.x (the module doc of
//! `ferrata_attestor::rule_a` says what it reads and checks). Built with the feature `lez-0-4-0`:
//!
//!   cargo build --release --features lez-0-4-0 --bin ferrata_rule_a
//!
//! Commands (options are `--name value`; nothing is ever sent):
//!   node        --node URL --channel HEX --out DIR
//!               our node's view: fork digest, tip and last irreversible block, the clock, the channel's live keys
//!   lez-blocks  --rpc URL --from ID --to ID --out DIR [--pace-ms 500] [--range 64]
//!               LEZ blocks FROM..=TO with getBlockRange: paced, halved on a refusal (the 10 MiB cap), grown back;
//!               each parsed, re-hashed and linked; written to DIR/blocks.txt (`id hex` lines), calls to DIR/calls.json
//!   l1          --node URL --slot-from S --slot-to S --out DIR [--window 5000]
//!               the node's blocks of those slots (its block stream), saved as DIR/blocks-<from>-<to>.ndjson
//!   l1-explorer --explorer URL --pages FILE[,FILE...] --lez-from A --lez-to B --out DIR [--pace-ms 1000]
//!               fallback without a node: the channel ops of LEZ blocks A..=B listed in saved explorer channel pages;
//!               each op's whole transaction fetched and put in the node's layout, DIR/explorer.ndjson
//!   build       --params FILE --lez FILE --l1 DIR --node-view DIR --t0 ID --tip ID --prover ADDR --out DIR
//!               [--echo-nonce HEX] [--name NAME] [--keys HEX,HEX...] [--config-tip HEX] [--posting-timeframe N]
//!               [--allow-short yes] [--max-support N] [--parent-tip ID [--parent-state HEX]] [--config-seen TX[,TX...]]
//!               the guest's input DIR/NAME.input (post-F-1: the prover appended) and DIR/NAME.json (its meta and the
//!               journal the rule gives natively); keys, posting timeframe and configuration tip default to the node
//!               view's channel (the live ones); --allow-short builds an input the rule refuses (negative probes);
//!               --parent-tip: a checkpoint after the first, whose parent is the state at T0 carried over the blocks
//!               T0+1..=ID by the rule itself (`replay_parent`; ID the last finalised checkpoint's tip), checked
//!               against --parent-state (the vault's finalState) when given; the input's blocks start at ID+1;
//!               --config-seen: channel configuration ops (tx hashes) that may lie inside the span, each only if it keeps
//!               every key of the parent state and its posting timeframe; recorded as seen, not applied
//!   parent      --params FILE --lez FILE --t0 ID --parent-tip ID [--parent-state HEX] [--node-view DIR]
//!               [--keys HEX,HEX...] [--config-tip HEX] [--posting-timeframe N]
//!               only that parent: its digest, tip, burn count and root, imported leaf count (exit 1 if it is not
//!               --parent-state)
//!   find-echo   --lez FILE --bridge HEX --nonce HEX --after ID
//!               the blocks after ID that carry a public Echo{nonce} call to the bridge (the first is rule (A)'s Y);
//!               exit 1 if none
//!   finality    --lez FILE --l1 DIR --node-view DIR --block ID [--fork-digest HEX] [--channel HEX]
//!               LEZ block ID's status and its inscription against the node's last irreversible block
//!   standin     --template FILE --template-id ID --bridge HEX --blocks N --out DIR [--echo-at ID --echo-nonce HEX]
//!               [--burns FILE --burns-at ID] [--keys 4] [--channel HEX] [--fork-digest HEX] [--payer HEX]
//!               [--config-tip HEX]
//!               (a burn whose entry in FILE has a numeric "block" goes in that block, the others in --burns-at)
//!               a stand-in zone for rehearsing rule (A)'s Echo and finalisation (the module's doc, "stand-in"): blocks
//!               1..=N from the real empty block ID of FILE, block --burns-at carrying the burns of --burns (a
//!               `ferrata-e2e crown-synthetic` burns.json) and block --echo-at carrying Echo{nonce}, both as public calls
//!               to --bridge, inscribed by test keys from public seeds; DIR/lez/blocks.txt, DIR/l1/*.ndjson,
//!               DIR/node-view/, DIR/standin.json
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::Duration;

use anyhow::{anyhow, bail, ensure, Context as _, Result};
use ferrata_attestor::rule_a::{
    build, burn_messages, channel_inscriptions, config_from_params, explorer_tx_as_node, finality_view, get, load_blocks,
    find_echo, load_node_events, node_blocks, node_view, parent_state, parse_hex, replay_parent, save_blocks,
    standin_keys, Ask, LezRpcRange, NodeView, Pace, RangeReader, StandIn,
};
use serde_json::{json, Value};

struct Args {
    command: String,
    options: HashMap<String, String>,
}

impl Args {
    fn parse() -> Result<Self> {
        let mut it = std::env::args().skip(1);
        let command = it.next().ok_or_else(|| anyhow!("usage: ferrata_rule_a <command> [--option value]... (see the source's doc)"))?;
        let mut options = HashMap::new();
        while let Some(a) = it.next() {
            let name = a.strip_prefix("--").ok_or_else(|| anyhow!("unexpected argument {a}"))?.to_string();
            let value = it.next().ok_or_else(|| anyhow!("--{name} needs a value"))?;
            options.insert(name, value);
        }
        Ok(Self { command, options })
    }
    fn get(&self, k: &str) -> Option<&str> {
        self.options.get(k).map(String::as_str)
    }
    fn req(&self, k: &str) -> Result<&str> {
        self.get(k).ok_or_else(|| anyhow!("--{k} is required"))
    }
    fn path(&self, k: &str) -> Result<PathBuf> {
        Ok(PathBuf::from(self.req(k)?))
    }
    fn u64(&self, k: &str) -> Result<u64> {
        self.req(k)?.parse::<u64>().with_context(|| format!("--{k}"))
    }
    fn u64_or(&self, k: &str, d: u64) -> Result<u64> {
        self.get(k).map_or(Ok(d), |v| v.parse::<u64>().with_context(|| format!("--{k}")))
    }
}

fn write_json(p: &Path, v: &Value) -> Result<()> {
    fs::write(p, serde_json::to_string_pretty(v)? + "\n")?;
    Ok(())
}

fn read_json(p: &Path) -> Result<Value> {
    serde_json::from_slice(&fs::read(p).with_context(|| p.display().to_string())?).with_context(|| p.display().to_string())
}

/// A node view saved by `node` (`chain-fork.json`, `cryptarchia-info.json`, `time-info.json`, `channel.json`).
fn load_view(dir: &Path) -> Result<NodeView> {
    let fork = read_json(&dir.join("chain-fork.json"))?;
    Ok(NodeView {
        fork_digest: parse_hex::<32>(fork["fork_digest"].as_str().context("fork_digest")?, "fork_digest")?,
        info: read_json(&dir.join("cryptarchia-info.json"))?,
        time: read_json(&dir.join("time-info.json"))?,
        channel: read_json(&dir.join("channel.json"))?,
    })
}

/// The parent state of `build` and `parent`: the state at --t0, carried to --parent-tip when given, checked against
/// --parent-state when given. Keys, posting timeframe and configuration tip as given, else the node view's.
fn parent_of(a: &Args, config: &checkpoint_core::state::Config, blocks: &std::collections::BTreeMap<u64, Vec<u8>>, view: Option<&NodeView>) -> Result<checkpoint_core::state::State> {
    let keys = match (a.get("keys"), view) {
        (Some(k), _) => k.split(',').map(|x| parse_hex::<32>(x, "--keys")).collect::<Result<Vec<_>>>()?,
        (None, Some(v)) => v.keys()?,
        (None, None) => bail!("--keys or --node-view is required"),
    };
    let config_tip = match (a.get("config-tip"), view) {
        (Some(x), _) => parse_hex::<32>(x, "--config-tip")?,
        (None, Some(v)) => v.config_tip_hash()?,
        (None, None) => bail!("--config-tip or --node-view is required"),
    };
    let ptf = match (a.get("posting-timeframe"), view) {
        (Some(x), _) => x.parse::<u32>()?,
        (None, Some(v)) => v.posting_timeframe()?,
        (None, None) => bail!("--posting-timeframe or --node-view is required"),
    };
    let t0 = a.u64("t0")?;
    let t0_block = blocks.get(&t0).with_context(|| format!("T0 = {t0} is not among the LEZ blocks read"))?;
    let mut parent = parent_state(t0, t0_block, keys, ptf, config_tip)?;
    if a.get("parent-tip").is_some() {
        parent = replay_parent(config, parent, blocks, a.u64("parent-tip")?)?;
    }
    if let Some(x) = a.get("parent-state") {
        let want = parse_hex::<32>(x, "--parent-state")?;
        ensure!(
            parent.digest() == want,
            "the parent state at {} is {}, not --parent-state {}",
            parent.tip_id,
            hex::encode(parent.digest()),
            hex::encode(want)
        );
    }
    Ok(parent)
}

fn main() {
    if let Err(e) = run() {
        eprintln!("ferrata_rule_a: {e:#}");
        std::process::exit(1);
    }
}

fn run() -> Result<()> {
    let a = Args::parse()?;
    match a.command.as_str() {
        "node" => {
            let out = a.path("out")?;
            let channel = parse_hex::<32>(a.req("channel")?, "--channel")?;
            let v = node_view(a.req("node")?, &channel, &out)?;
            let j = v.json();
            write_json(&out.join("node-view.json"), &j)?;
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "forkDigest": j["forkDigest"],
                    "state": v.info["cryptarchia_info"]["state"],
                    "tipSlot": v.info["cryptarchia_info"]["slot"],
                    "libSlot": v.lib_slot(),
                    "keys": v.keys()?.iter().map(hex::encode).collect::<Vec<_>>(),
                    "configTipHash": hex::encode(v.config_tip_hash()?),
                    "postingTimeframe": v.posting_timeframe()?,
                }))?
            );
        }
        "lez-blocks" => {
            let out = a.path("out")?;
            fs::create_dir_all(&out)?;
            let source = LezRpcRange {
                url: a.req("rpc")?.to_string(),
                dir: out.clone(),
                pace: Pace::new(Duration::from_millis(a.u64_or("pace-ms", 500)?.max(500))),
            };
            let mut reader = RangeReader::new(source, a.u64_or("range", 64)?);
            let blocks = reader.read(a.u64("from")?, a.u64("to")?)?;
            save_blocks(&out.join("blocks.txt"), &blocks)?;
            write_json(&out.join("calls.json"), &json!(reader.log))?;
            let bytes: usize = blocks.values().map(Vec::len).sum();
            let refused = reader.log.iter().filter(|l| l.get("refused").is_some()).count();
            println!("{} blocks, {bytes} bytes, {} calls ({refused} refused)", blocks.len(), reader.log.len());
        }
        "l1" => {
            let out = a.path("out")?;
            let ev = node_blocks(a.req("node")?, a.u64("slot-from")?, a.u64("slot-to")?, a.u64_or("window", 5000)?, &out)?;
            println!("{} node blocks", ev.len());
        }
        "l1-explorer" => {
            let out = a.path("out")?;
            fs::create_dir_all(&out)?;
            let (from, to) = (a.u64("lez-from")?, a.u64("lez-to")?);
            let explorer = a.req("explorer")?.trim_end_matches('/').to_string();
            let mut pace = Pace::new(Duration::from_millis(a.u64_or("pace-ms", 1000)?.max(500)));
            let mut lines = Vec::new();
            for page in a.req("pages")?.split(',') {
                let p = read_json(Path::new(page))?;
                for op in p["operations"].as_array().context("explorer page: operations")? {
                    let c = &op["content"];
                    if c["type"].as_str() != Some("ChannelInscribe") {
                        continue;
                    }
                    let ins = hex::decode(c["inscription"].as_str().unwrap_or_default())?;
                    if ins.len() < 8 {
                        continue;
                    }
                    let id = u64::from_le_bytes(ins[..8].try_into()?);
                    if id < from || id > to {
                        continue;
                    }
                    let txh = op["transaction_hash"].as_str().context("transaction_hash")?;
                    let saved = out.join(format!("tx-{txh}.json"));
                    if !saved.exists() {
                        pace.wait();
                        get(&format!("{explorer}/transactions/{txh}"), &saved, 60)?;
                    }
                    let tx = explorer_tx_as_node(&read_json(&saved)?)?;
                    let block = json!({"header": {"id": op["block_hash"], "slot": op["slot"]}, "transactions": [tx]});
                    lines.push(serde_json::to_string(&json!({"block": block}))?);
                }
            }
            fs::write(out.join("explorer.ndjson"), lines.join("\n") + "\n")?;
            println!("{} inscriptions from the explorer", lines.len());
        }
        "build" => {
            let out = a.path("out")?;
            fs::create_dir_all(&out)?;
            let params = read_json(&a.path("params")?)?;
            let config = config_from_params(&params)?;
            let view = load_view(&a.path("node-view")?)?;
            if view.fork_digest != config.bedrock_genesis_id {
                bail!(
                    "the parameters' bedrockGenesisId {} is not the node's fork digest {}",
                    hex::encode(config.bedrock_genesis_id),
                    hex::encode(view.fork_digest)
                );
            }
            let blocks = load_blocks(&a.path("lez")?)?;
            let (t0, tip) = (a.u64("t0")?, a.u64("tip")?);
            let parent = parent_of(&a, &config, &blocks, Some(&view))?;
            let events = load_node_events(&a.path("l1")?)?;
            let (ins, configs) = channel_inscriptions(&events, &config.channel_id, &config.bedrock_genesis_id)?;
            let ask = Ask {
                t0,
                tip,
                echo_nonce: a.get("echo-nonce").map_or(Ok([0u8; 32]), |x| parse_hex::<32>(x, "--echo-nonce"))?,
                prover: parse_hex::<20>(a.req("prover")?, "--prover")?,
                allow_short: a.get("allow-short") == Some("yes"),
                max_support: a.get("max-support").map(str::parse::<usize>).transpose()?,
                config_seen: a
                    .get("config-seen")
                    .map(|x| x.split(',').map(str::trim).filter(|t| !t.is_empty()).map(String::from).collect())
                    .unwrap_or_default(),
            };
            let (bytes, mut meta) = build(&config, parent, &blocks, &ins, &configs, &ask)?;
            let name = a.get("name").unwrap_or("checkpoint-a");
            let source = json!(format!(
                    "ferrata_rule_a build: LEZ blocks {}..={} from {}, inscriptions from {} ({} node blocks; {} \
                     inscriptions of {} LEZ blocks; {} channel configuration ops in the window)",
                    meta["blocks"]["from"],
                    meta["blocks"]["to"],
                    a.req("lez")?,
                    a.req("l1")?,
                    events.len(),
                    ins.values().map(Vec::len).sum::<usize>(),
                    ins.len(),
                    configs.len()
            ));
            meta.as_object_mut().unwrap().insert("_source".into(), source);
            fs::write(out.join(format!("{name}.input")), &bytes)?;
            write_json(&out.join(format!("{name}.json")), &meta)?;
            println!("{}", serde_json::to_string_pretty(&meta)?);
        }
        "parent" => {
            let params = read_json(&a.path("params")?)?;
            let config = config_from_params(&params)?;
            let view = match a.get("node-view") {
                Some(d) => Some(load_view(Path::new(d))?),
                None => None,
            };
            let blocks = load_blocks(&a.path("lez")?)?;
            let p = parent_of(&a, &config, &blocks, view.as_ref())?;
            let zeros = checkpoint_core::tree::zero_hashes();
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "t0": a.u64("t0")?,
                    "tipId": p.tip_id,
                    "tipHash": format!("0x{}", hex::encode(p.tip_hash)),
                    "state": format!("0x{}", hex::encode(p.digest())),
                    "burnCount": p.burns.count,
                    "burnRoot": format!("0x{}", hex::encode(p.burns.root(&zeros))),
                    "importedLeafCount": p.imported_leaf_count,
                    "sunset": p.sunset,
                    "keys": p.keys.iter().map(|k| format!("0x{}", hex::encode(k))).collect::<Vec<_>>(),
                    "postingTimeframe": p.posting_timeframe,
                    "configTipHash": format!("0x{}", hex::encode(p.config_tip_hash)),
                    "lezConfigId": format!("0x{}", hex::encode(config.config_id())),
                }))?
            );
        }
        "find-echo" => {
            let blocks = load_blocks(&a.path("lez")?)?;
            let bridge = parse_hex::<32>(a.req("bridge")?, "--bridge")?;
            let nonce = parse_hex::<32>(a.req("nonce")?, "--nonce")?;
            let after = a.u64("after")?;
            let found = find_echo(&blocks, &bridge, &nonce, after)?;
            let last = blocks.keys().last().copied().unwrap_or(0);
            println!(
                "{}",
                serde_json::to_string(&json!({"after": after, "readTo": last, "blocks": found, "y": found.first()}))?
            );
            ensure!(!found.is_empty(), "no block in {}..={last} carries Echo{{0x{}}}", after + 1, hex::encode(nonce));
        }
        "finality" => {
            let view = load_view(&a.path("node-view")?)?;
            let digest = match a.get("fork-digest") {
                Some(x) => parse_hex::<32>(x, "--fork-digest")?,
                None => view.fork_digest,
            };
            let channel = parse_hex::<32>(a.get("channel").unwrap_or(&"04".repeat(32)), "--channel")?;
            let blocks = load_blocks(&a.path("lez")?)?;
            let events = load_node_events(&a.path("l1")?)?;
            let (ins, _) = channel_inscriptions(&events, &channel, &digest)?;
            let id = a.u64("block")?;
            let v = finality_view(id, blocks.get(&id).map(Vec::as_slice), &ins, &view);
            println!("{}", serde_json::to_string_pretty(&v)?);
            ensure!(v["inscriptions"].as_array().is_some_and(|x| !x.is_empty()), "no inscription of block {id} in the L1 read");
        }
        "standin" => {
            let out = a.path("out")?;
            let seeded = |what: &str| ferrata_attestor::sha256(format!("ferrata rulea stand-in {what}").as_bytes());
            let hex_or = |k: &str, what: &str| -> Result<[u8; 32]> {
                a.get(k).map_or(Ok(seeded(what)), |x| parse_hex::<32>(x, k))
            };
            let tid = a.u64("template-id")?;
            let template = load_blocks(&a.path("template")?)?
                .remove(&tid)
                .with_context(|| format!("no block {tid} in the template file"))?;
            let z = StandIn {
                template,
                keys: standin_keys(usize::try_from(a.u64_or("keys", 4)?)?),
                channel: hex_or("channel", "channel")?,
                digest: hex_or("fork-digest", "fork digest")?,
                bridge: parse_hex::<32>(a.req("bridge")?, "--bridge")?,
                payer: hex_or("payer", "payer")?,
                start_ms: 1_797_600_000_000,
                slot0: 1_000,
            };
            let echo = match (a.get("echo-at"), a.get("echo-nonce")) {
                (Some(at), Some(n)) => Some((at.parse::<u64>()?, parse_hex::<32>(n, "--echo-nonce")?)),
                (None, None) => None,
                _ => bail!("--echo-at and --echo-nonce go together"),
            };
            let burns: Vec<(u64, Vec<u8>)> = match (a.get("burns"), a.get("burns-at")) {
                (Some(f), Some(at)) => {
                    let at = at.parse::<u64>()?;
                    let file: Value = serde_json::from_slice(&fs::read(f)?)?;
                    let list = file["burns"].as_array().context("burns file: no burns")?.clone();
                    burn_messages(&file)?
                        .into_iter()
                        .zip(list.iter())
                        .map(|(m, b)| (b["block"].as_u64().unwrap_or(at), m))
                        .collect()
                }
                (None, None) => Vec::new(),
                _ => bail!("--burns and --burns-at go together"),
            };
            let (blocks, events) = z.zone(a.u64("blocks")?, &burns, echo)?;
            let config_tip = hex_or("config-tip", "configuration")?;
            let view = z.view(&config_tip, 900);
            for d in ["lez", "l1", "node-view"] {
                fs::create_dir_all(out.join(d))?;
            }
            save_blocks(&out.join("lez/blocks.txt"), &blocks)?;
            let lines: Vec<String> = events.iter().map(serde_json::to_string).collect::<Result<_, _>>()?;
            fs::write(out.join("l1/blocks-0-0.ndjson"), lines.join("\n") + "\n")?;
            write_json(&out.join("node-view/chain-fork.json"), &json!({"fork_digest": hex::encode(view.fork_digest)}))?;
            write_json(&out.join("node-view/cryptarchia-info.json"), &view.info)?;
            write_json(&out.join("node-view/time-info.json"), &view.time)?;
            write_json(&out.join("node-view/channel.json"), &view.channel)?;
            let d = json!({
                "what": "a stand-in zone (rule (A)'s Echo and finalisation rehearsed locally; no LEZ node, no L1 node)",
                "template": format!("block {tid} of {}", a.req("template")?),
                "keys": view.channel["accredited_keys"],
                "keySeeds": "SHA-256(\"ferrata rulea stand-in key \" || i), i = 0..",
                "channel": hex::encode(z.channel), "forkDigest": hex::encode(z.digest), "bridge": hex::encode(z.bridge),
                "payer": hex::encode(z.payer), "configTipHash": hex::encode(config_tip), "postingTimeframe": 900,
                "blocks": blocks.len(), "echo": echo.map(|(at, n)| json!({"block": at, "nonce": hex::encode(n)})),
                "burns": json!({"file": a.get("burns"), "block": a.get("burns-at"), "count": burns.len(),
                    "blocks": burns.iter().map(|(at, _)| *at).collect::<Vec<_>>()}),
                "producers": "block id mod the number of keys",
            });
            write_json(&out.join("standin.json"), &d)?;
            println!("{}", serde_json::to_string_pretty(&d)?);
        }
        other => bail!("unknown command {other}"),
    }
    Ok(())
}
