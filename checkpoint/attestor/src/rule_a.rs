//! Rule (A)'s input builder for a LEZ v0.4.x zone on Logos Blockchain 0.4.x (`ferrata_rule_a`; built with the
//! feature `lez-0-4-0`): the public LEZ testnet (LEZ v0.4.1 sequencers, Logos Blockchain 0.4.4 nodes) and zones like
//! it. It turns what a zone and its Bedrock node serve into the input of the guest `checkpoint_lez040`, and runs the
//! guest's rule natively on it first ([`checkpoint_core::lez_0_4_0::rule::run_checkpoint`]), so nothing is proven that
//! the guest would refuse.
//!
//! **Its three sources.**
//! - **The LEZ blocks**, from the zone's JSON-RPC (`getBlockRange`, base64 of `borsh(Block)` with the bedrock status
//!   as the last byte): [`RangeReader`]. Calls are paced (at least `gap` apart, 500 ms by default: at most two a
//!   second), a call that fails is tried again with half the range (the public RPC refuses an answer over 10 MiB with
//!   `-32008`), down to one block, and the range grows back to its first size after [`GROW_AFTER`] clean calls. Every
//!   block is parsed strictly as v0.4.0's (v0.4.1 keeps the layout), re-hashed, and must link to the one before it.
//! - **The channel's inscriptions**, from our own Bedrock node (`GET /cryptarchia/blocks_range`, a Logos Blockchain
//!   0.4.4 node's block stream: [`node_blocks`]), or from the explorer as a fallback ([`explorer_tx_as_node`] turns
//!   an explorer transaction into the node's layout). A 0.4.4 node serves a transaction's operations and hash but not
//!   its fork digest: [`inscription_of`] frames the operations after the digest the deployment pins (the node's
//!   `/chain/fork`) and keeps the transaction only if that framing reproduces the served hash. That is the check that
//!   the network's transactions carry exactly this digest; the guest makes it again (`bedrock_0_3_5::mantle::check`).
//! - **The node's view** ([`node_view`]): `/chain/fork`, `/cryptarchia/info` (tip, last irreversible block), `/time/info`
//!   and `/channel/<id>` (the live accredited keys, their order, the posting timeframe and the configuration's tip).
//!
//! **What it builds** ([`build`]): `blocks` = every LEZ block from the parent state's tip + 1 to the last support
//! block; `T` = the tip asked for, with its producer's inscription; `Y` = `T`, or with an echo nonce the first block
//! after `T` that carries a public `Echo{nonce}` call to the bridge program (rule (A)'s second proof); `support` = the
//! first inscription after `Y` by each accredited key other than the producer, in LEZ block order, until `t(n)` keys.
//! The blocks of `T` and of the support entries are the bytes that were inscribed (the zone serves the same bytes with
//! a later status byte, which lies outside the hash; any other difference refuses). A channel configuration change
//! between the parent state and the last block refuses: the parent's key set would not be the one in force. The one
//! exception is a change named in `Ask::config_seen` (`--config-seen`) that keeps every key of the parent state and its
//! posting timeframe: it is recorded in the metadata as seen and not applied, and the rule keeps the parent's key set.
//!
//! What it does not do: choose `T0` (the vault's genesis state is the deployer's choice), judge finality (the
//! finality view [`finality_view`] reports it; rule (A)'s watchers judge it), or send anything.
use std::collections::BTreeMap;
use std::fs;
use std::io::Write as _;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};

use anyhow::{anyhow, bail, ensure, Context as _, Result};
use checkpoint_core::bedrock_0_3_5;
use checkpoint_core::hash::threshold;
use checkpoint_core::input::{CheckpointInput, SegmentInput, Support};
use checkpoint_core::lez_0_4_0::{hash_parsed_block, parse_block, prover, rule, Actor, NoVisitor, Origin, Visitor};
use checkpoint_core::mantle::{tx_hash, ElidedInscription, OP_CHANNEL_CONFIG, OP_CHANNEL_INSCRIBE};
use checkpoint_core::state::{key_set_hash, Config, State};
use checkpoint_core::tree::Frontier;
use checkpoint_core::wire::BridgeMessage;
use checkpoint_core::Hash;
use serde_json::{json, Value};

use crate::{base64_decode, encode_ops, hexa};

/// Clean calls after which a halved range doubles again (as the CLI's history scan, `cli/src/span.rs`).
pub const GROW_AFTER: u32 = 4;
/// LEZ's `MAX_BLOCK_RANGE_LEN`: the most blocks one `getBlockRange` call may ask for.
pub const MAX_RANGE: u64 = 1024;

fn h(bytes: &[u8]) -> String {
    hex::encode(bytes)
}

fn hx(bytes: &[u8]) -> String {
    format!("0x{}", hex::encode(bytes))
}

/// `0x`-optional hex of exactly `N` bytes.
pub fn parse_hex<const N: usize>(text: &str, what: &str) -> Result<[u8; N]> {
    let t = text.trim().trim_start_matches("0x");
    let v = hex::decode(t).with_context(|| format!("{what}: not hex"))?;
    v.try_into().map_err(|v: Vec<u8>| anyhow!("{what}: {} bytes, not {N}", v.len()))
}

fn read_json(p: &Path) -> Result<Value> {
    serde_json::from_slice(&fs::read(p).with_context(|| p.display().to_string())?)
        .with_context(|| p.display().to_string())
}

// ---- HTTP, with curl as the attestor reads its nodes ----------------------------------------------------------

/// Spacing between calls to one server.
pub struct Pace {
    gap: Duration,
    last: Option<Instant>,
}

impl Pace {
    pub fn new(gap: Duration) -> Self {
        Self { gap, last: None }
    }
    pub fn wait(&mut self) {
        if let Some(last) = self.last {
            let since = last.elapsed();
            if since < self.gap {
                std::thread::sleep(self.gap - since);
            }
        }
        self.last = Some(Instant::now());
    }
}

/// `curl` GET `url` into `out`; an HTTP error or no answer is an error.
pub fn get(url: &str, out: &Path, timeout_s: u32) -> Result<()> {
    let status = Command::new("curl")
        .args(["-fsS", "-m", &timeout_s.to_string(), "-A", "curl", "-o"])
        .arg(out)
        .arg(url)
        .status()?;
    ensure!(status.success(), "GET {url}: curl exit {status}");
    Ok(())
}

/// `curl` POST of a JSON body; the answer (any HTTP status) into `out`.
fn post_json(url: &str, body: &str, out: &Path, timeout_s: u32) -> Result<()> {
    let status = Command::new("curl")
        .args(["-sS", "-m", &timeout_s.to_string(), "-A", "curl", "-H", "content-type: application/json", "-d"])
        .arg(body)
        .arg("-o")
        .arg(out)
        .arg(url)
        .status()?;
    ensure!(status.success(), "POST {url}: curl exit {status}");
    Ok(())
}

// ---- the LEZ blocks --------------------------------------------------------------------------------------------

/// One `getBlockRange` call's outcome, as [`RangeReader`] sees it.
pub enum RangeAnswer {
    /// `borsh(Block)` of each id asked, in order (`None`: the node holds no block at that id).
    Blocks(Vec<Option<Vec<u8>>>),
    /// The node refused or failed (for example `-32008`, an answer over its size cap).
    Refused(String),
}

/// Where the blocks come from: the zone's RPC, or a stand-in in tests.
pub trait RangeSource {
    fn range(&mut self, from: u64, to: u64) -> Result<RangeAnswer>;
    /// The zone's newest block.
    fn head(&mut self) -> Result<u64>;
}

/// The zone's JSON-RPC, every answer saved as `<dir>/getBlockRange-<from>-<to>.json`.
pub struct LezRpcRange {
    pub url: String,
    pub dir: PathBuf,
    pub pace: Pace,
}

impl RangeSource for LezRpcRange {
    fn range(&mut self, from: u64, to: u64) -> Result<RangeAnswer> {
        self.pace.wait();
        let out = self.dir.join(format!("getBlockRange-{from}-{to}.json"));
        let body = format!(r#"{{"jsonrpc":"2.0","id":1,"method":"getBlockRange","params":[{from},{to}]}}"#);
        if let Err(e) = post_json(&self.url, &body, &out, 120) {
            return Ok(RangeAnswer::Refused(format!("{e:#}")));
        }
        let v = match read_json(&out) {
            Ok(v) => v,
            Err(e) => return Ok(RangeAnswer::Refused(format!("{e:#}"))),
        };
        if let Some(e) = v.get("error") {
            // A refused answer is kept for the record but not as a block file.
            let _ = fs::rename(&out, self.dir.join(format!("refused-{from}-{to}.json")));
            return Ok(RangeAnswer::Refused(e.to_string()));
        }
        let arr = v["result"].as_array().with_context(|| format!("getBlockRange({from}, {to}): no result array"))?;
        let mut blocks = Vec::with_capacity(arr.len());
        for b in arr {
            blocks.push(match b {
                Value::Null => None,
                Value::String(s) => Some(base64_decode(s)?),
                other => bail!("getBlockRange({from}, {to}): {other} is not base64 or null"),
            });
        }
        Ok(RangeAnswer::Blocks(blocks))
    }

    fn head(&mut self) -> Result<u64> {
        self.pace.wait();
        let out = self.dir.join("getLastBlockId.json");
        post_json(&self.url, r#"{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}"#, &out, 60)?;
        let v = read_json(&out)?;
        v["result"].as_u64().with_context(|| format!("getLastBlockId: {v}"))
    }
}

/// Reads LEZ blocks `from..=to` from a [`RangeSource`], `span` blocks a call: a refused call is tried again with
/// half the span (down to one block, which must not fail); after [`GROW_AFTER`] clean calls the span doubles, up to
/// its first size. Every block is parsed strictly (LEZ v0.4.0's layout), re-hashed, and linked to the one before.
pub struct RangeReader<S: RangeSource> {
    pub source: S,
    pub span: u64,
    pub max_span: u64,
    clean: u32,
    /// One line per call: from, to, blocks, refused.
    pub log: Vec<Value>,
}

impl<S: RangeSource> RangeReader<S> {
    pub fn new(source: S, span: u64) -> Self {
        let span = span.clamp(1, MAX_RANGE);
        Self { source, span, max_span: span, clean: 0, log: Vec::new() }
    }

    pub fn read(&mut self, from: u64, to: u64) -> Result<BTreeMap<u64, Vec<u8>>> {
        ensure!(from <= to, "an empty range {from}..={to}");
        let mut out = BTreeMap::new();
        let mut prev: Option<(u64, Hash)> = None;
        let mut start = from;
        while start <= to {
            let end = to.min(start + self.span - 1);
            match self.source.range(start, end)? {
                RangeAnswer::Refused(why) => {
                    self.log.push(json!({"from": start, "to": end, "refused": why}));
                    ensure!(self.span > 1, "getBlockRange({start}, {end}) refused at one block: {why}");
                    self.span = (self.span / 2).max(1);
                    self.clean = 0;
                }
                RangeAnswer::Blocks(blocks) => {
                    self.log.push(json!({"from": start, "to": end, "blocks": blocks.len()}));
                    ensure!(!blocks.is_empty(), "getBlockRange({start}, {end}): no blocks (beyond the head?)");
                    for (k, b) in blocks.into_iter().enumerate() {
                        let id = start + k as u64;
                        let b = b.with_context(|| format!("LEZ block {id}: the node holds none"))?;
                        let s = parse_block(&b, &mut NoVisitor).map_err(|e| anyhow!("LEZ block {id}: {e:?}"))?;
                        ensure!(s.header.block_id == id, "LEZ block {id}: served as {}", s.header.block_id);
                        let hash = hash_parsed_block(&b).map_err(|e| anyhow!("LEZ block {id}: {e:?}"))?;
                        ensure!(hash == s.header.hash, "LEZ block {id}: its hash is not its contents'");
                        if let Some((pid, phash)) = prev {
                            ensure!(pid + 1 == id && s.header.prev_block_hash == phash, "LEZ block {id}: does not link");
                        }
                        prev = Some((id, hash));
                        out.insert(id, b);
                    }
                    start = from + out.len() as u64;
                    self.clean += 1;
                    if self.clean >= GROW_AFTER && self.span < self.max_span {
                        self.span = (self.span * 2).min(self.max_span);
                        self.clean = 0;
                    }
                }
            }
        }
        Ok(out)
    }
}

/// Saves blocks as `id hex` lines (the format [`load_blocks`] reads).
pub fn save_blocks(path: &Path, blocks: &BTreeMap<u64, Vec<u8>>) -> Result<()> {
    let mut f = fs::File::create(path)?;
    for (id, b) in blocks {
        writeln!(f, "{id} {}", h(b))?;
    }
    Ok(())
}

pub fn load_blocks(path: &Path) -> Result<BTreeMap<u64, Vec<u8>>> {
    let mut out = BTreeMap::new();
    for (n, line) in fs::read_to_string(path)?.lines().enumerate() {
        let (id, hexs) = line.split_once(' ').with_context(|| format!("{}:{}", path.display(), n + 1))?;
        out.insert(id.parse::<u64>()?, hex::decode(hexs)?);
    }
    Ok(out)
}

// ---- our own Bedrock node --------------------------------------------------------------------------------------

/// What the node says about the network and the channel, now.
pub struct NodeView {
    pub fork_digest: Hash,
    pub info: Value,
    pub time: Value,
    pub channel: Value,
}

impl NodeView {
    /// The channel's accredited keys, in the node's order (the order `State.keys` takes).
    pub fn keys(&self) -> Result<Vec<Hash>> {
        let keys = self.channel["accredited_keys"].as_array().context("channel: accredited_keys")?;
        keys.iter().map(|k| hexa::<32>(k, "accredited key")).collect()
    }
    pub fn config_tip_hash(&self) -> Result<Hash> {
        hexa::<32>(&self.channel["config_tip_hash"], "config_tip_hash")
    }
    pub fn posting_timeframe(&self) -> Result<u32> {
        Ok(u32::try_from(self.channel["posting_timeframe"].as_u64().context("posting_timeframe")?)?)
    }
    pub fn lib_slot(&self) -> Option<u64> {
        self.info["cryptarchia_info"]["lib_slot"].as_u64()
    }
    pub fn json(&self) -> Value {
        json!({
            "forkDigest": h(&self.fork_digest),
            "cryptarchiaInfo": self.info,
            "timeInfo": self.time,
            "channel": self.channel,
        })
    }
}

/// `GET /chain/fork`, `/cryptarchia/info`, `/time/info` and `/channel/<id>`, each saved in `dir`.
pub fn node_view(node: &str, channel_id: &Hash, dir: &Path) -> Result<NodeView> {
    fs::create_dir_all(dir)?;
    let node = node.trim_end_matches('/');
    let read = |path: &str, name: &str| -> Result<Value> {
        let out = dir.join(name);
        get(&format!("{node}{path}"), &out, 30)?;
        read_json(&out)
    };
    let fork = read("/chain/fork", "chain-fork.json")?;
    let info = read("/cryptarchia/info", "cryptarchia-info.json")?;
    let time = read("/time/info", "time-info.json")?;
    let channel = read(&format!("/channel/{}", h(channel_id)), "channel.json")?;
    Ok(NodeView { fork_digest: hexa::<32>(&fork["fork_digest"], "fork_digest")?, info, time, channel })
}

/// The node's blocks with slots `slot_from..=slot_to`, from its block stream (`/cryptarchia/blocks_range`,
/// ascending, not only the immutable ones: a 0.4.4 node serves its whole chain there), `window` slots a call; each
/// answer saved as `<dir>/blocks-<from>-<to>.ndjson`. Each event holds the block and the node's tip and LIB then.
pub fn node_blocks(node: &str, slot_from: u64, slot_to: u64, window: u64, dir: &Path) -> Result<Vec<Value>> {
    fs::create_dir_all(dir)?;
    let node = node.trim_end_matches('/');
    let mut events = Vec::new();
    let mut from = slot_from;
    let mut pace = Pace::new(Duration::from_millis(200));
    while from <= slot_to {
        let to = slot_to.min(from + window.max(1) - 1);
        let out = dir.join(format!("blocks-{from}-{to}.ndjson"));
        if !out.exists() {
            pace.wait();
            let url = format!(
                "{node}/cryptarchia/blocks_range?slot_from={from}&slot_to={to}&immutable_only=false&descending=false\
                 &blocks_limit=100000"
            );
            get(&url, &out, 600)?;
        }
        events.extend(read_ndjson(&out)?);
        from = to + 1;
    }
    Ok(events)
}

pub fn read_ndjson(path: &Path) -> Result<Vec<Value>> {
    let text = fs::read_to_string(path)?;
    text.lines().filter(|l| !l.trim().is_empty()).map(|l| Ok(serde_json::from_str(l)?)).collect()
}

/// Every `*.ndjson` in `dir`, in file-name order.
pub fn load_node_events(dir: &Path) -> Result<Vec<Value>> {
    let mut files: Vec<PathBuf> = fs::read_dir(dir)?
        .map(|e| Ok(e?.path()))
        .collect::<Result<Vec<_>>>()?
        .into_iter()
        .filter(|p| p.extension().is_some_and(|x| x == "ndjson"))
        .collect();
    files.sort_by_key(|p| {
        p.file_name()
            .and_then(|n| n.to_str())
            .and_then(|n| n.split(['-', '.']).nth(1)?.parse::<u64>().ok())
            .unwrap_or(0)
    });
    let mut out = Vec::new();
    for f in files {
        out.extend(read_ndjson(&f)?);
    }
    Ok(out)
}

// ---- the explorer, as a fallback ----------------------------------------------------------------------------------

/// The opcode of an explorer operation type (Logos Blockchain's Mantle opcodes, `checkpoint-core::mantle`).
fn explorer_opcode(kind: &str) -> Result<u8> {
    Ok(match kind {
        "LedgerTransfer" | "Transfer" => 0x00,
        "ChannelConfig" => 0x10,
        "ChannelInscribe" => 0x11,
        "ChannelDeposit" => 0x12,
        "ChannelWithdraw" => 0x13,
        "ChannelTransfer" => 0x14,
        other => bail!("explorer operation {other}: no opcode known here"),
    })
}

/// An explorer transaction (`GET /web/explorer/api/v1/transactions/<hash>`) in the node's layout (`mantle_tx { hash,
/// ops [{opcode, payload}] }`, `ops_proofs`), so that one reader serves both sources. Outputs' `public_key` becomes
/// the node's `pk`; the inscription op's `Ed25519` proof its `Ed25519Sig`.
pub fn explorer_tx_as_node(tx: &Value) -> Result<Value> {
    let ops = tx["operations"].as_array().context("explorer tx: operations")?;
    let mut out_ops = Vec::with_capacity(ops.len());
    let mut proofs = Vec::with_capacity(ops.len());
    for op in ops {
        let c = &op["content"];
        let kind = c["type"].as_str().context("explorer op: type")?;
        let mut payload = c.clone();
        if let Some(m) = payload.as_object_mut() {
            m.remove("type");
            if let Some(Value::Array(outs)) = m.get_mut("outputs") {
                for o in outs {
                    if let Some(o) = o.as_object_mut() {
                        if let Some(pk) = o.remove("public_key") {
                            o.insert("pk".into(), pk);
                        }
                    }
                }
            }
        }
        out_ops.push(json!({"opcode": explorer_opcode(kind)?, "payload": payload}));
        proofs.push(match op["proof"]["type"].as_str() {
            Some("Ed25519") => json!({"Ed25519Sig": op["proof"]["signature"]}),
            Some(other) => {
                let mut m = serde_json::Map::new();
                m.insert(format!("{other}Sig"), op["proof"]["signature"].clone());
                Value::Object(m)
            }
            None => Value::Null,
        });
    }
    Ok(json!({"mantle_tx": {"hash": tx["hash"], "ops": out_ops}, "ops_proofs": proofs}))
}

// ---- inscriptions ------------------------------------------------------------------------------------------------

/// One inscription of a LEZ block on the channel, checked as the guest checks it.
#[derive(Clone, Debug)]
pub struct Ins {
    pub lez_id: u64,
    pub slot: u64,
    pub l1_block: String,
    pub tx_hash: Hash,
    /// The whole transaction: the fork digest, then its operations.
    pub tx: Vec<u8>,
    pub op_index: usize,
    pub sig: [u8; 64],
    pub signer: Hash,
    pub parent: Hash,
}

impl Ins {
    pub fn elided(&self) -> Result<ElidedInscription<'_>> {
        bedrock_0_3_5::mantle::split(&self.tx, self.op_index, &self.sig).map_err(|e| anyhow!("{e:?}"))
    }
    /// The inscribed bytes (the LEZ block as its producer inscribed it).
    pub fn payload(&self) -> Result<&[u8]> {
        let e = self.elided()?;
        Ok(&self.tx[e.prefix.len()..self.tx.len() - e.suffix.len()])
    }
}

/// The transaction `tx` (node layout) framed after `digest`; its inscription op `op_index` checked as the guest checks
/// it (`bedrock_0_3_5::mantle::check`: framing, channel, the hash over the digest and the operations, `verify_strict`
/// by the op's signer). Refused unless the framing reproduces the served hash: then the transaction does not carry
/// this digest. Field elements are tried in both byte orders, as the attestor does; the hash decides.
pub fn inscription_of(tx: &Value, op_index: usize, l1_block: &str, slot: u64, channel: &Hash, digest: &Hash) -> Result<Ins> {
    let ops = tx["mantle_tx"]["ops"].as_array().context("ops")?;
    let served: Hash = hexa(&tx["mantle_tx"]["hash"], "tx hash")?;
    let mut found = None;
    for rev in [false, true] {
        let mut bytes = digest.to_vec();
        bytes.extend(encode_ops(ops, rev)?);
        if tx_hash(&bytes) == served {
            found = Some(bytes);
            break;
        }
    }
    let bytes = found.with_context(|| {
        format!("tx {}: no framing after the fork digest {} reproduces its hash", h(&served), h(digest))
    })?;
    let sig: [u8; 64] = hexa(&tx["ops_proofs"][op_index]["Ed25519Sig"], "inscription signature")?;
    let mut ins = Ins {
        lez_id: 0,
        slot,
        l1_block: l1_block.to_string(),
        tx_hash: served,
        tx: bytes,
        op_index,
        sig,
        signer: [0; 32],
        parent: [0; 32],
    };
    let payload = ins.payload()?.to_vec();
    ensure!(payload.len() >= 8, "tx {}: an inscription shorter than a block id", h(&served));
    let checked = bedrock_0_3_5::mantle::check(&ins.elided()?, &payload, channel, digest)
        .map_err(|e| anyhow!("tx {}: {e:?}", h(&served)))?;
    ensure!(checked.tx_hash == served, "tx {}: checked hash differs", h(&served));
    ins.lez_id = u64::from_le_bytes(payload[..8].try_into()?);
    ins.signer = checked.signer;
    ins.parent = checked.parent;
    Ok(ins)
}

/// A channel configuration op seen in the node's blocks.
#[derive(Clone, Debug)]
pub struct ConfigSeen {
    pub slot: u64,
    pub tx_hash: String,
    pub payload: Value,
}

/// Every inscription op on `channel` in the node's block events (any op of a transaction), by LEZ block id (a block
/// inscribed twice keeps both, in slot order), and the channel's configuration ops.
pub fn channel_inscriptions(
    events: &[Value],
    channel: &Hash,
    digest: &Hash,
) -> Result<(BTreeMap<u64, Vec<Ins>>, Vec<ConfigSeen>)> {
    let (mut ins, mut configs) = (BTreeMap::<u64, Vec<Ins>>::new(), Vec::new());
    let ch = h(channel);
    for ev in events {
        let b = if ev.get("block").is_some() { &ev["block"] } else { ev };
        let slot = b["header"]["slot"].as_u64().context("node block: slot")?;
        let id = b["header"]["id"].as_str().context("node block: id")?;
        for tx in b["transactions"].as_array().context("node block: transactions")? {
            let ops = tx["mantle_tx"]["ops"].as_array().context("ops")?;
            for (i, op) in ops.iter().enumerate() {
                let code = op["opcode"].as_u64();
                let p = &op["payload"];
                if code == Some(u64::from(OP_CHANNEL_INSCRIBE)) && p["channel_id"].as_str() == Some(ch.as_str()) {
                    let one = inscription_of(tx, i, id, slot, channel, digest)?;
                    ins.entry(one.lez_id).or_default().push(one);
                } else if code == Some(u64::from(OP_CHANNEL_CONFIG)) && p["channel"].as_str() == Some(ch.as_str()) {
                    configs.push(ConfigSeen {
                        slot,
                        tx_hash: tx["mantle_tx"]["hash"].as_str().unwrap_or_default().to_string(),
                        payload: p.clone(),
                    });
                }
            }
        }
    }
    for v in ins.values_mut() {
        v.sort_by_key(|i| i.slot);
    }
    Ok((ins, configs))
}

// ---- the input ---------------------------------------------------------------------------------------------------

/// A deployment's configuration from a vault parameter file (`lezConfig`, as `vault/script/params/*.json` and
/// `deploy/testnet041/make-params.py` write it) and its `nMin`, `tMin`.
pub fn config_from_params(params: &Value) -> Result<Config> {
    let c = &params["lezConfig"];
    let h32 = |k: &str| parse_hex::<32>(c[k].as_str().with_context(|| format!("lezConfig.{k}"))?, k);
    let chain = c["evmChainId"].as_u64().context("lezConfig.evmChainId")?;
    let mut evm_chain_id = [0u8; 32];
    evm_chain_id[24..].copy_from_slice(&chain.to_be_bytes());
    Ok(Config {
        bedrock_genesis_id: h32("bedrockGenesisId")?,
        channel_id: h32("channelId")?,
        bridge_header: h32("bridgeHeader")?,
        bridge_image_id: h32("bridgeImageId")?,
        evm_chain_id,
        vault: parse_hex::<20>(c["vault"].as_str().context("lezConfig.vault")?, "vault")?,
        attestation_root_id: h32("attestationRootId")?,
        salt: h32("salt")?,
        n_min: u32::try_from(params["nMin"].as_u64().context("nMin")?)?,
        t_min: u32::try_from(params["tMin"].as_u64().context("tMin")?)?,
    })
}

/// Collects public calls to one program.
struct Calls<'p, 'a> {
    program: &'p Hash,
    calls: Vec<&'a [u8]>,
}

impl<'a> Visitor<'a> for Calls<'_, 'a> {
    fn call(&mut self, _index: u32, origin: Origin, _from: Option<Actor<'a>>, to: Actor<'a>, message: &'a [u8]) {
        if to.program_account_id == self.program && origin.is_public_execution() {
            self.calls.push(message);
        }
    }
}

/// Whether `block` carries a public `Echo{nonce}` call to `bridge` (rule (A)'s `Y`).
pub fn carries_echo(block: &[u8], bridge: &Hash, nonce: &Hash) -> Result<bool> {
    let mut v = Calls { program: bridge, calls: Vec::new() };
    parse_block(block, &mut v).map_err(|e| anyhow!("{e:?}"))?;
    Ok(v.calls.iter().any(|m| matches!(BridgeMessage::decode(m), Ok(Some(BridgeMessage::Echo { nonce: n })) if &n == nonce)))
}

/// What was asked for cannot be built yet, and nothing is wrong: the zone has to go on first.
#[derive(Debug)]
pub struct NotYet(pub String);

impl std::fmt::Display for NotYet {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for NotYet {}

/// What to build.
pub struct Ask {
    pub t0: u64,
    pub tip: u64,
    pub echo_nonce: Hash,
    pub prover: [u8; 20],
    /// Build even if fewer than `t(n)` keys support (a negative probe's input: the rule must refuse it).
    pub allow_short: bool,
    /// At most this many support entries (a negative probe: fewer keys than the threshold).
    pub max_support: Option<usize>,
    /// Channel configuration ops (transaction hashes, hex) acknowledged as seen: one of these inside the span is let
    /// through only if it keeps every key of the parent state and its posting timeframe, and is then recorded in the
    /// metadata as seen and not applied (the guest gets no `config_changes`, so its key set stays the parent's). Any
    /// other op inside the span refuses, as does a named one that drops a key or changes the timeframe.
    pub config_seen: Vec<String>,
}

/// The parent state at `t0` (`T0`): the vault's genesis state when it is the first checkpoint.
pub fn parent_state(t0: u64, t0_block: &[u8], keys: Vec<Hash>, posting_timeframe: u32, config_tip_hash: Hash) -> Result<State> {
    let s = parse_block(t0_block, &mut NoVisitor).map_err(|e| anyhow!("T0 {t0}: {e:?}"))?;
    ensure!(s.header.block_id == t0, "T0: the block given is {}", s.header.block_id);
    Ok(State {
        tip_id: t0,
        tip_hash: hash_parsed_block(t0_block).map_err(|e| anyhow!("T0: {e:?}"))?,
        keys,
        posting_timeframe,
        config_tip_hash,
        burns: Frontier::default(),
        imported_leaf_count: 0,
        sunset: false,
    })
}

/// The parent of a checkpoint after the first: `genesis` (the state at `T0`, [`parent_state`]) carried over the zone's
/// blocks `T0 + 1 ..= tip` by the rule's own extension ([`rule::run_segment`]: each block parsed, re-hashed and linked;
/// its public bridge calls applied, burns appended, `ImportRoot` and `Sunset` applied). The vault's `finalState` is this
/// state's digest when `tip` is the last finalised checkpoint's tip and nothing changed the channel's configuration in
/// between (the finalised checkpoint carried none). `tip == T0` gives `genesis` back.
pub fn replay_parent(config: &Config, genesis: State, blocks: &BTreeMap<u64, Vec<u8>>, tip: u64) -> Result<State> {
    let t0 = genesis.tip_id;
    ensure!(tip >= t0, "the parent's tip {tip} is before T0 = {t0}");
    if tip == t0 {
        return Ok(genesis);
    }
    let list = (t0 + 1..=tip)
        .map(|id| blocks.get(&id).map(Vec::as_slice).with_context(|| format!("LEZ block {id} missing (parent replay)")))
        .collect::<Result<Vec<&[u8]>>>()?;
    let input = SegmentInput { config: config.clone(), parent: genesis, blocks: list };
    let (_, state) = rule::run_segment(&input).map_err(|e| anyhow!("the parent replay {}..={tip}: {e:?}", t0 + 1))?;
    ensure!(state.tip_id == tip, "the parent replay ended at {}, not {tip}", state.tip_id);
    Ok(state)
}

/// The blocks after `after` that carry a public `Echo{nonce}` call to `bridge`, in order (rule (A)'s `Y` is the first).
pub fn find_echo(blocks: &BTreeMap<u64, Vec<u8>>, bridge: &Hash, nonce: &Hash, after: u64) -> Result<Vec<u64>> {
    let mut found = Vec::new();
    for (id, b) in blocks.range(after + 1..) {
        if carries_echo(b, bridge, nonce)? {
            found.push(*id);
        }
    }
    Ok(found)
}

/// The inscription of block `id` whose payload is the block the zone serves (all but the status byte).
fn inscribed<'a>(ins: &'a BTreeMap<u64, Vec<Ins>>, blocks: &BTreeMap<u64, Vec<u8>>, id: u64) -> Result<Option<&'a Ins>> {
    let Some(served) = blocks.get(&id) else { return Ok(None) };
    for i in ins.get(&id).into_iter().flatten() {
        let p = i.payload()?;
        if p.len() == served.len() && p[..p.len() - 1] == served[..served.len() - 1] {
            return Ok(Some(i));
        }
    }
    Ok(None)
}

/// Builds the guest's input (rule (A), post-F-1: the prover appended) and runs the rule natively on it. `blocks`: the
/// zone's blocks from `ask.t0` on; `ins`: the channel's inscriptions by LEZ id; `configs`: configuration ops seen in
/// the L1 window read (any one after `T0`'s inscription and up to the last block used refuses, unless `ask.config_seen`
/// names it and it keeps the parent state's keys and posting timeframe).
pub fn build(
    config: &Config,
    parent: State,
    blocks: &BTreeMap<u64, Vec<u8>>,
    ins: &BTreeMap<u64, Vec<Ins>>,
    configs: &[ConfigSeen],
    ask: &Ask,
) -> Result<(Vec<u8>, Value)> {
    let t0 = parent.tip_id;
    ensure!(ask.tip > t0, "T ({}) must be after T0 ({t0})", ask.tip);
    let keys = parent.keys.clone();
    let n = u32::try_from(keys.len())?;
    let need = threshold(n);
    let t_ins = inscribed(ins, blocks, ask.tip)?
        .with_context(|| format!("T = {}: no inscription of the block the zone serves in the L1 window read", ask.tip))?;
    let producer = t_ins.signer;
    ensure!(keys.contains(&producer), "T's producer {} is not an accredited key", h(&producer));

    // Y: T, or the first block after T with a public Echo{nonce} to the bridge program.
    let echo = ask.echo_nonce != [0u8; 32];
    let last_block = *blocks.keys().last().context("no blocks")?;
    let mut y = if echo { None } else { Some(ask.tip) };
    if echo {
        for id in ask.tip + 1..=last_block {
            if carries_echo(&blocks[&id], &config.bridge_header, &ask.echo_nonce)? {
                y = Some(id);
                break;
            }
        }
    }
    let y = y.ok_or_else(|| {
        anyhow!(NotYet(format!("no block after T up to {last_block} carries Echo{{{}}}", h(&ask.echo_nonce))))
    })?;

    // Support: the first inscription after Y by each other accredited key, in LEZ block order.
    let mut support: Vec<(u64, &Ins)> = Vec::new();
    let mut seen_signers: Vec<String> = Vec::new();
    for id in y + 1..=last_block {
        if support.len() as u32 >= need || ask.max_support.is_some_and(|m| support.len() >= m) {
            break;
        }
        let Some(i) = inscribed(ins, blocks, id)? else { continue };
        seen_signers.push(format!("{id}:{}", &h(&i.signer)[..8]));
        if i.signer != producer && keys.contains(&i.signer) && support.iter().all(|(_, s)| s.signer != i.signer) {
            support.push((id, i));
        }
    }
    let have = support.len() as u32;
    if have < need && !ask.allow_short {
        return Err(anyhow!(NotYet(format!(
            "only {have} of the {need} support keys rule (A) needs after Y = {y} up to block {last_block} \
             (n = {n}; producer {}); inscriptions seen: {}",
            &h(&producer)[..8],
            seen_signers.join(" ")
        ))));
    }
    let end = support.last().map(|(id, _)| *id).unwrap_or(y).max(y);

    // No configuration change between T0's inscription and the last block used, except one named in
    // `ask.config_seen` that keeps every key of the parent state and its posting timeframe: that one is recorded as
    // seen, not applied.
    let t0_slot = ins.get(&t0).and_then(|v| v.first()).map(|i| i.slot);
    let end_slot = support.last().map(|(_, i)| i.slot).unwrap_or(t_ins.slot);
    let mut seen_in_span: Vec<Value> = Vec::new();
    for c in configs.iter().filter(|c| t0_slot.map_or(true, |s| c.slot >= s) && c.slot <= end_slot) {
        let tx = c.tx_hash.trim_start_matches("0x").to_ascii_lowercase();
        if !ask.config_seen.iter().any(|x| x.trim_start_matches("0x").eq_ignore_ascii_case(&tx)) {
            bail!(
                "a channel configuration change at slot {} (tx {}) lies inside the span: not supported",
                c.slot,
                c.tx_hash
            );
        }
        let new_keys = c.payload["keys"]
            .as_array()
            .with_context(|| format!("the configuration change {tx}: no keys"))?
            .iter()
            .map(|k| k.as_str().map(|s| s.trim_start_matches("0x").to_ascii_lowercase()))
            .collect::<Option<Vec<String>>>()
            .with_context(|| format!("the configuration change {tx}: a key is not hex text"))?;
        let dropped: Vec<String> = keys.iter().map(|k| h(k)).filter(|k| !new_keys.contains(k)).collect();
        ensure!(
            dropped.is_empty(),
            "the channel configuration change at slot {} (tx {}) drops the parent state's key(s) {}: refused, named or not",
            c.slot,
            c.tx_hash,
            dropped.join(", ")
        );
        let timeframe = c.payload["posting_timeframe"]
            .as_u64()
            .with_context(|| format!("the configuration change {tx}: no posting_timeframe"))?;
        ensure!(
            timeframe == u64::from(parent.posting_timeframe),
            "the channel configuration change at slot {} (tx {}) sets the posting timeframe {timeframe}, not the parent \
             state's {}: refused, named or not",
            c.slot,
            c.tx_hash,
            parent.posting_timeframe
        );
        seen_in_span.push(json!({
            "slot": c.slot,
            "tx": c.tx_hash,
            "parent": c.payload["parent"],
            "keys": new_keys,
            "postingTimeframe": timeframe,
            "postingTimeout": c.payload["posting_timeout"],
            "configurationThreshold": c.payload["configuration_threshold"],
            "transferThreshold": c.payload["transfer_threshold"],
            "applied": false,
            "note": "named with --config-seen; keeps every key of the parent state and its posting timeframe; not \
                     applied: the input carries no configuration change, so the rule's key set is the parent state's",
        }));
    }

    // The blocks: the zone's, with T's and the support blocks' inscribed bytes.
    let mut owned: Vec<Vec<u8>> = Vec::new();
    for id in t0 + 1..=end {
        let b = blocks.get(&id).with_context(|| format!("LEZ block {id} missing"))?;
        owned.push(b.clone());
    }
    let idx = |id: u64| usize::try_from(id - t0 - 1).unwrap();
    owned[idx(ask.tip)] = t_ins.payload()?.to_vec();
    for (id, i) in &support {
        owned[idx(*id)] = i.payload()?.to_vec();
    }
    let input = CheckpointInput {
        config: config.clone(),
        parent: parent.clone(),
        config_changes: Vec::new(),
        blocks: owned.iter().map(Vec::as_slice).collect(),
        t_index: u32::try_from(idx(ask.tip))?,
        echo_nonce: ask.echo_nonce,
        producer: t_ins.elided()?,
        support: support
            .iter()
            .map(|(id, i)| Ok(Support { block_index: u32::try_from(idx(*id))?, inscription: i.elided()? }))
            .collect::<Result<Vec<_>>>()?,
        segments: Vec::new(),
    };
    let rule_input = input.encode();
    let decoded = CheckpointInput::decode(&rule_input).map_err(|e| anyhow!("{e:?}"))?;
    ensure!(decoded.encode() == rule_input, "the input does not round-trip");
    let bytes = prover::append(&rule_input, &ask.prover).map_err(|e| anyhow!("prover: {e:?}"))?;
    let native = rule::run_checkpoint(&decoded);
    let mut meta = json!({
        "kind": "checkpoint-a",
        "guest": "checkpoint_lez040",
        "inputSha256": hx(&crate::sha256(&bytes)),
        "inputBytes": bytes.len(),
        "prover": hx(&ask.prover),
        "lezConfigId": hx(&config.config_id()),
        "forkDigest": hx(&config.bedrock_genesis_id),
        "keys": keys.iter().map(|k| hx(k)).collect::<Vec<_>>(),
        "keySetHash": hx(&key_set_hash(&keys, parent.posting_timeframe)),
        "postingTimeframe": parent.posting_timeframe,
        "configTipHash": hx(&parent.config_tip_hash),
        "parentTipId": t0,
        "parentTipHash": hx(&parent.tip_hash),
        "parentState": hx(&parent.digest()),
        "parentBurnCount": parent.burns.count,
        "parentImportedLeafCount": parent.imported_leaf_count,
        "t": {"id": ask.tip, "producer": hx(&producer), "slot": t_ins.slot, "l1Block": t_ins.l1_block,
              "tx": hx(&t_ins.tx_hash)},
        "y": y,
        "echoNonce": hx(&ask.echo_nonce),
        "support": support.iter().map(|(id, i)| json!({"id": id, "signer": hx(&i.signer), "slot": i.slot,
              "l1Block": i.l1_block, "tx": hx(&i.tx_hash)})).collect::<Vec<_>>(),
        "blocks": {"from": t0 + 1, "to": end, "count": owned.len(), "bytes": owned.iter().map(Vec::len).sum::<usize>()},
        "n": n,
        "need": need,
        "have": have,
        "configSeen": seen_in_span,
        "configSeenNamed": ask.config_seen,
    });
    match native {
        Ok(out) => {
            let j = &out.journal;
            let bound = prover::journal(j, &ask.prover);
            let m = meta.as_object_mut().unwrap();
            m.insert("journal".into(), json!(hx(&bound)));
            m.insert("journalSha256".into(), json!(hx(&crate::sha256(&bound))));
            m.insert("newState".into(), json!(hx(&j.new_state)));
            m.insert("tipId".into(), json!(j.tip_id));
            m.insert("tipHash".into(), json!(hx(&j.tip_hash)));
            m.insert("burnCount".into(), json!(j.burn_count));
            m.insert("burnRoot".into(), json!(hx(&j.burn_root)));
            m.insert("journalN".into(), json!(j.n));
            m.insert("journalT".into(), json!(j.t));
            m.insert("native".into(), json!("accepted"));
        }
        Err(e) => {
            ensure!(ask.allow_short, "the rule refuses this input: {e:?}");
            meta.as_object_mut().unwrap().insert("native".into(), json!(format!("refused: {e:?}")));
        }
    }
    Ok((bytes, meta))
}

// ---- finality ----------------------------------------------------------------------------------------------------

/// What our node and the zone say about LEZ block `id`'s finality: the zone's status byte, and where its inscription
/// lies against the node's last irreversible block (rule (A) needs `T`'s inscription final on L1; the watchers judge
/// it with their own nodes). `ins`: the channel's inscriptions read from the node.
pub fn finality_view(id: u64, served: Option<&[u8]>, ins: &BTreeMap<u64, Vec<Ins>>, view: &NodeView) -> Value {
    let status = served.and_then(|b| b.last().copied());
    let status_name = match status {
        Some(0) => "Pending",
        Some(1) => "Safe",
        Some(2) => "Finalized",
        Some(_) => "unknown",
        None => "not served",
    };
    let lib_slot = view.lib_slot();
    let tip_slot = view.info["cryptarchia_info"]["slot"].as_u64();
    let entries: Vec<Value> = ins
        .get(&id)
        .into_iter()
        .flatten()
        .map(|i| {
            json!({
                "slot": i.slot,
                "l1Block": i.l1_block,
                "tx": hx(&i.tx_hash),
                "signer": hx(&i.signer),
                "finalOnL1": lib_slot.map(|l| i.slot <= l),
                "slotsBelowTip": tip_slot.map(|t| t.saturating_sub(i.slot)),
            })
        })
        .collect();
    json!({
        "lezBlock": id,
        "lezStatus": status_name,
        "inscriptions": entries,
        "nodeLibSlot": lib_slot,
        "nodeTipSlot": tip_slot,
        "nodeState": view.info["cryptarchia_info"]["state"],
    })
}

// ---- the collector: a vault's zone, read round by round ----------------------------------------------------------

/// Slots of one `blocks_range` call of the collector's: a window whose end is final on the node is read once.
const WINDOW: u64 = 5_000;
/// Slots before a block's own time at which the collector starts to look for its inscription.
const SLOT_MARGIN: u64 = 300;

/// The LEZ state the vault was deployed on: block `t0` and the channel's keys, posting timeframe and configuration tip
/// then. They must give `state`, the vault's `genesisState`.
#[derive(Clone, Debug)]
pub struct Genesis {
    pub t0: u64,
    pub keys: Vec<Hash>,
    pub posting_timeframe: u32,
    pub config_tip: Hash,
    pub state: Hash,
}

/// What the vault needs next.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Want {
    /// A candidate that counts at least `burns` burns. Its tip `T` is the newest block that has its support already.
    Candidate { burns: u64 },
    /// The second proof of the candidate `new_state` (tip `tip`), which echoes the beacon nonce `nonce`.
    Finalization { tip: u64, new_state: Hash, nonce: Hash },
}

/// Rule (A)'s collector for one vault: it keeps the zone's blocks after the vault's final state, and that state, in a
/// folder of its own, reads what is new each round, and builds the input of what the vault needs ([`Want`]). The
/// vault's final state is found on the zone by its digest, so no one has to say at which block it is.
pub struct Collector<S: RangeSource> {
    config: Config,
    node: String,
    reader: RangeReader<S>,
    prover: [u8; 20],
    config_seen: Vec<String>,
    dir: PathBuf,
    genesis: Hash,
    parent: State,
    /// From the parent's tip on.
    blocks: BTreeMap<u64, Vec<u8>>,
}

impl<S: RangeSource> Collector<S> {
    /// Opens the collector's folder `dir`, or starts one from `genesis`. `node`: the operator's Logos Blockchain node;
    /// `prover`: the checkpoint fees' recipient; `config_seen`: as [`Ask::config_seen`].
    pub fn open(
        dir: &Path,
        config: Config,
        node: &str,
        mut reader: RangeReader<S>,
        genesis: &Genesis,
        prover: [u8; 20],
        config_seen: Vec<String>,
    ) -> Result<Self> {
        fs::create_dir_all(dir)?;
        let (saved, file) = (dir.join("parent.json"), dir.join("blocks.txt"));
        let (parent, blocks) = if saved.exists() {
            let v = read_json(&saved)?;
            ensure!(
                v["genesis"] == json!(hx(&genesis.state)) && v["lezConfigId"] == json!(hx(&config.config_id())),
                "{}: another vault's collector used this folder",
                dir.display()
            );
            let parent = state_from_json(&v["state"]).with_context(|| saved.display().to_string())?;
            let mut blocks = linked(load_blocks_until_bad(&file).unwrap_or_default(), &parent);
            if blocks.is_empty() {
                blocks = linked(reader.read(parent.tip_id, parent.tip_id)?, &parent);
            }
            ensure!(!blocks.is_empty(), "LEZ block {} is not the vault's final state's tip any more", parent.tip_id);
            (parent, blocks)
        } else {
            let blocks = reader.read(genesis.t0, genesis.t0)?;
            let parent = parent_state(
                genesis.t0,
                &blocks[&genesis.t0],
                genesis.keys.clone(),
                genesis.posting_timeframe,
                genesis.config_tip,
            )?;
            ensure!(
                parent.digest() == genesis.state,
                "block {} with these keys, posting timeframe and configuration tip is the state {}, not the vault's \
                 genesisState {}",
                genesis.t0,
                hx(&parent.digest()),
                hx(&genesis.state)
            );
            (parent, blocks)
        };
        let c = Self {
            config,
            node: node.trim_end_matches('/').to_string(),
            reader,
            prover,
            config_seen,
            dir: dir.to_path_buf(),
            genesis: genesis.state,
            parent,
            blocks,
        };
        c.save()?;
        Ok(c)
    }

    /// The vault's final state as last seen: its tip and digest.
    pub fn parent(&self) -> (u64, Hash) {
        (self.parent.tip_id, self.parent.digest())
    }

    /// The newest LEZ block read.
    pub fn read_to(&self) -> u64 {
        self.blocks.keys().last().copied().unwrap_or_default()
    }

    /// One round over the vault's final state `final_state`: reads what is new on the zone and on its channel, then
    /// builds the input of `want` and its metadata ([`build`]; the journal is among it). [`NotYet`] when the zone has to
    /// go on first; any other error is the operator's (a node that does not answer, a channel that changed its keys, a
    /// candidate that is not the zone's).
    pub fn round(&mut self, final_state: &Hash, want: &Want) -> Result<(Vec<u8>, Value)> {
        let view = node_view(&self.node, &self.config.channel_id, &self.dir.join("view"))?;
        ensure!(
            view.fork_digest == self.config.bedrock_genesis_id,
            "the node is on the network {}, the vault's zone on {}",
            hx(&view.fork_digest),
            hx(&self.config.bedrock_genesis_id)
        );
        self.read_blocks()?;
        self.advance(final_state)?;
        let events = self.read_l1(&view)?;
        let (ins, configs) = channel_inscriptions(&events, &self.config.channel_id, &self.config.bedrock_genesis_id)?;
        let (tip, echo_nonce) = match want {
            Want::Candidate { .. } => {
                let tip = newest_tip(&self.parent.keys, &self.blocks, &ins)?.filter(|t| *t > self.parent.tip_id);
                let tip = tip.ok_or_else(|| {
                    anyhow!(NotYet(format!(
                        "no LEZ block after {} has blocks of enough other keys after it yet (read up to {})",
                        self.parent.tip_id,
                        self.read_to()
                    )))
                })?;
                (tip, [0u8; 32])
            }
            Want::Finalization { tip, nonce, .. } => {
                let i = inscribed(&ins, &self.blocks, *tip)?
                    .with_context(|| format!("the candidate's tip {tip}: the node has no inscription of the zone's block"))?;
                let lib = view.lib_slot().context("the node's last irreversible slot")?;
                if i.slot > lib {
                    let why = format!("the candidate's tip {tip} is not final on Logos Blockchain yet (slot {}, final to {lib})", i.slot);
                    return Err(anyhow!(NotYet(why)));
                }
                (*tip, *nonce)
            }
        };
        let ask = Ask {
            t0: self.parent.tip_id,
            tip,
            echo_nonce,
            prover: self.prover,
            allow_short: false,
            max_support: None,
            config_seen: self.config_seen.clone(),
        };
        let (bytes, mut meta) = build(&self.config, self.parent.clone(), &self.blocks, &ins, &configs, &ask)?;
        match want {
            Want::Candidate { burns } => {
                let have = meta["burnCount"].as_u64().unwrap_or_default();
                if have < *burns {
                    let why = format!("the newest block that has its support, {tip}, counts {have} of the {burns} burns");
                    return Err(anyhow!(NotYet(why)));
                }
            }
            Want::Finalization { new_state, .. } => ensure!(
                meta["newState"] == json!(hx(new_state)),
                "the candidate {} is not the zone's state at its tip {tip} ({}): nothing is built for it",
                hx(new_state),
                meta["newState"].as_str().unwrap_or_default()
            ),
        }
        let finality = finality_view(tip, self.blocks.get(&tip).map(Vec::as_slice), &ins, &view);
        meta.as_object_mut().expect("an object").insert("finality".into(), finality);
        Ok((bytes, meta))
    }

    /// The zone's blocks after the last one kept. A zone that replaced blocks it had served before they were final is
    /// read again from its last final one.
    fn read_blocks(&mut self) -> Result<()> {
        let head = self.reader.source.head()?;
        loop {
            let (&last, bytes) = self.blocks.last_key_value().context("no blocks")?;
            if head <= last {
                return Ok(());
            }
            let new = self.reader.read(last + 1, head)?;
            let next = parse_block(&new[&(last + 1)], &mut NoVisitor).map_err(|e| anyhow!("{e:?}"))?;
            if next.header.prev_block_hash == bytes[40..72] {
                append_blocks(&self.dir.join("blocks.txt"), &new)?;
                self.blocks.extend(new);
                return Ok(());
            }
            let fixed = self.blocks.iter().rev().find(|(id, b)| **id == self.parent.tip_id || b.last() == Some(&2));
            let fixed = *fixed.context("no blocks")?.0;
            ensure!(fixed < last, "LEZ block {last}, final when it was read, is not the zone's any more");
            self.blocks.split_off(&(fixed + 1));
            self.save()?;
        }
    }

    /// Carries the parent over the blocks read to the vault's final state, and forgets the blocks before it.
    fn advance(&mut self, final_state: &Hash) -> Result<()> {
        if self.parent.digest() == *final_state {
            return Ok(());
        }
        let (mut state, mut found) = (self.parent.clone(), false);
        for (id, b) in self.blocks.range(self.parent.tip_id + 1..) {
            let one = SegmentInput { config: self.config.clone(), parent: state, blocks: vec![b.as_slice()] };
            state = rule::run_segment(&one).map_err(|e| anyhow!("LEZ block {id}: {e:?}"))?.1;
            if state.digest() == *final_state {
                found = true;
                break;
            }
        }
        ensure!(
            found,
            "the vault's final state {} is the zone's at none of the LEZ blocks {}..={}",
            hx(final_state),
            self.parent.tip_id,
            self.read_to()
        );
        self.blocks = self.blocks.split_off(&state.tip_id);
        self.parent = state;
        self.save()
    }

    /// The node's blocks from the parent's tip on: windows that are final on the node are kept, the rest is read anew.
    fn read_l1(&self, view: &NodeView) -> Result<Vec<Value>> {
        let tip = view.info["cryptarchia_info"]["slot"].as_u64().context("the node's tip slot")?;
        let lib = view.lib_slot().context("the node's last irreversible slot")?;
        let time = parse_block(&self.blocks[&self.parent.tip_id], &mut NoVisitor).map_err(|e| anyhow!("{e:?}"))?;
        let from = slot_at(&view.time, time.header.timestamp)?.saturating_sub(SLOT_MARGIN) / WINDOW * WINDOW;
        let (kept, open) = (self.dir.join("l1"), self.dir.join("l1-open"));
        // Windows of before the parent's tip, and what was not final in the round before.
        for f in fs::read_dir(&kept).into_iter().flatten().flatten() {
            let start = f.file_name().to_str().and_then(|n| n.strip_prefix("blocks-")?.split('-').next()?.parse::<u64>().ok());
            if start.is_some_and(|s| s < from) {
                fs::remove_file(f.path())?;
            }
        }
        if open.exists() {
            fs::remove_dir_all(&open)?;
        }
        let first_open = ((lib.min(tip) + 1) / WINDOW * WINDOW).max(from);
        let mut events = Vec::new();
        if first_open > from {
            events.extend(node_blocks(&self.node, from, first_open - 1, WINDOW, &kept)?);
        }
        if first_open <= tip {
            events.extend(node_blocks(&self.node, first_open, tip, WINDOW, &open)?);
        }
        Ok(events)
    }

    /// The parent and the blocks from its tip on, written anew.
    fn save(&self) -> Result<()> {
        let part = |name: &str| self.dir.join(format!("{name}.part"));
        save_blocks(&part("blocks.txt"), &self.blocks)?;
        let v = json!({ "genesis": hx(&self.genesis), "lezConfigId": hx(&self.config.config_id()), "state": state_json(&self.parent) });
        fs::write(part("parent.json"), serde_json::to_string_pretty(&v)? + "\n")?;
        // The parent first: a folder left between the two has blocks from before it too, which [`linked`] leaves out.
        for name in ["parent.json", "blocks.txt"] {
            fs::rename(part(name), self.dir.join(name))?;
        }
        Ok(())
    }
}

/// The newest block that can be a candidate's `T` now: inscribed by an accredited key, with inscriptions of `t(n)`
/// other accredited keys after it.
pub fn newest_tip(keys: &[Hash], blocks: &BTreeMap<u64, Vec<u8>>, ins: &BTreeMap<u64, Vec<Ins>>) -> Result<Option<u64>> {
    let need = threshold(u32::try_from(keys.len())?) as usize;
    let mut after: Vec<Hash> = Vec::new();
    for id in blocks.keys().rev() {
        let Some(i) = inscribed(ins, blocks, *id)? else { continue };
        if !keys.contains(&i.signer) {
            continue;
        }
        if after.iter().filter(|k| **k != i.signer).count() >= need {
            return Ok(Some(*id));
        }
        if !after.contains(&i.signer) {
            after.push(i.signer);
        }
    }
    Ok(None)
}

/// The slot of the time `ms` (Unix milliseconds), from a node's `/time/info`.
fn slot_at(time: &Value, ms: u64) -> Result<u64> {
    let genesis = time["genesis_time"].as_str().and_then(unix_seconds).context("the node's genesis_time")?;
    let eras = time["era_timings"].as_object().context("the node's era_timings")?;
    let lengths: Vec<u64> = eras.values().filter_map(|e| e["slot_duration_ms"].as_u64()).collect();
    let one = *lengths.first().context("the node's slot_duration_ms")?;
    ensure!(one > 0 && lengths.iter().all(|l| *l == one), "the node's slots changed their length: {lengths:?} ms");
    Ok(ms.saturating_sub(genesis * 1000) / one)
}

/// `YYYY-MM-DDThh:mm:ssZ` as Unix seconds.
fn unix_seconds(t: &str) -> Option<u64> {
    let n = |a: usize, b: usize| t.get(a..b)?.parse::<i64>().ok();
    let marks: String = t.chars().filter(|c| !c.is_ascii_digit()).collect();
    if t.len() != 20 || marks != "--T::Z" {
        return None;
    }
    let (y, m, d) = (n(0, 4)?, n(5, 7)?, n(8, 10)?);
    // Days since 1 January 1970 in the Gregorian calendar, years counted from March.
    let (y, m) = if m > 2 { (y, m - 3) } else { (y - 1, m + 9) };
    let days = 365 * y + y / 4 - y / 100 + y / 400 + (153 * m + 2) / 5 + d - 1 - 719_468;
    u64::try_from(days * 86_400 + n(11, 13)? * 3_600 + n(14, 16)? * 60 + n(17, 19)?).ok()
}

fn state_json(s: &State) -> Value {
    json!({
        "digest": hx(&s.digest()), "tipId": s.tip_id, "tipHash": hx(&s.tip_hash),
        "keys": s.keys.iter().map(|k| hx(k)).collect::<Vec<_>>(), "postingTimeframe": s.posting_timeframe,
        "configTipHash": hx(&s.config_tip_hash), "burnCount": s.burns.count,
        "burnFrontier": s.burns.nodes.iter().map(|n| hx(n)).collect::<Vec<_>>(),
        "importedLeafCount": s.imported_leaf_count, "sunset": s.sunset,
    })
}

/// A state as [`state_json`] writes it; one whose digest is not its contents' is refused.
fn state_from_json(v: &Value) -> Result<State> {
    let num = |k: &str| v[k].as_u64().with_context(|| k.to_string());
    let list = |k: &str| -> Result<Vec<Hash>> {
        v[k].as_array().with_context(|| k.to_string())?.iter().map(|x| hexa::<32>(x, k)).collect()
    };
    let mut burns = Frontier { count: num("burnCount")?, ..Frontier::default() };
    let nodes = list("burnFrontier")?;
    ensure!(nodes.len() == burns.nodes.len(), "burnFrontier: {} nodes", nodes.len());
    burns.nodes.copy_from_slice(&nodes);
    let s = State {
        tip_id: num("tipId")?,
        tip_hash: hexa::<32>(&v["tipHash"], "tipHash")?,
        keys: list("keys")?,
        posting_timeframe: u32::try_from(num("postingTimeframe")?)?,
        config_tip_hash: hexa::<32>(&v["configTipHash"], "configTipHash")?,
        burns,
        imported_leaf_count: num("importedLeafCount")?,
        sunset: v["sunset"].as_bool().context("sunset")?,
    };
    ensure!(v["digest"] == json!(hx(&s.digest())), "the state's digest is not its contents'");
    Ok(s)
}

fn append_blocks(path: &Path, blocks: &BTreeMap<u64, Vec<u8>>) -> Result<()> {
    let mut f = fs::File::options().create(true).append(true).open(path)?;
    let text: String = blocks.iter().map(|(id, b)| format!("{id} {}\n", h(b))).collect();
    f.write_all(text.as_bytes())?;
    Ok(())
}

/// [`load_blocks`] up to the first line that does not read: the rest was cut off while it was written, and is read from
/// the zone again.
fn load_blocks_until_bad(path: &Path) -> Result<BTreeMap<u64, Vec<u8>>> {
    let text = fs::read(path).with_context(|| path.display().to_string())?;
    let line = |l: &[u8]| -> Option<(u64, Vec<u8>)> {
        let (id, b) = std::str::from_utf8(l).ok()?.split_once(' ')?;
        Some((id.parse().ok()?, hex::decode(b).ok()?))
    };
    Ok(text.split(|c| *c == b'\n').map_while(line).collect())
}

/// The blocks from the state's tip on, each re-hashed and linked to the one before; the first that is not and what
/// follows it are left out.
fn linked(blocks: BTreeMap<u64, Vec<u8>>, state: &State) -> BTreeMap<u64, Vec<u8>> {
    let mut out = BTreeMap::new();
    let mut prev: Option<(u64, Hash)> = None;
    for (id, b) in blocks.into_iter().skip_while(|(id, _)| *id < state.tip_id) {
        let Ok(s) = parse_block(&b, &mut NoVisitor) else { break };
        let Ok(hash) = hash_parsed_block(&b) else { break };
        let links = match prev {
            None => id == state.tip_id && hash == state.tip_hash,
            Some((p, h)) => id == p + 1 && s.header.prev_block_hash == h,
        };
        if s.header.block_id != id || s.header.hash != hash || !links {
            break;
        }
        prev = Some((id, hash));
        out.insert(id, b);
    }
    out
}

// ---- a stand-in zone: rule (A)'s Echo and finalisation rehearsed locally ----------------------------------------
//
// The public zone cannot carry our Echo before the public run (nothing may be sent to it), and the guest needs one
// inside the finalisation's span. These functions make a stand-in: LEZ v0.4.0-layout blocks built from a real empty
// block of the public zone (its two system transactions, the clock call's block id and time rewritten), one of them
// carrying a public `Echo { nonce }` call to the bridge program in the bytes `ferrata echo` sends, and optionally one
// carrying public `Burn` calls (a burns file of `ferrata-e2e crown-synthetic`, so that a real release can follow),
// linked and hashed as LEZ hashes a block; each inscribed on a stand-in channel by test keys in turn, in a Mantle
// transaction framed after a stand-in fork digest and signed as Logos Blockchain signs one. No LEZ node and no L1 node
// run: the guest's checks (framing, hashes, links, signatures, keys, burns, Y, support) are what is rehearsed, not the
// network.

/// The stand-in channel's keys: Ed25519 keys from public seeds, `SHA-256("ferrata rulea stand-in key " ‖ i)`. They
/// guard nothing (anyone can derive them): a local rehearsal's channel only.
pub fn standin_keys(n: usize) -> Vec<ed25519_dalek::SigningKey> {
    (0..n)
        .map(|i| {
            let seed = crate::sha256(format!("ferrata rulea stand-in key {i}").as_bytes());
            ed25519_dalek::SigningKey::from_bytes(&seed)
        })
        .collect()
}

/// A public transaction calling `program` at `payer`'s own actor with `message`, in LEZ v0.4.0's layout
/// (`PublicTransaction`: one actor (`payer`, `program`) with authority `Signer`, `payer` authorised, no promotions, no
/// private signers, the root call, nonce 1, no fee declaration, no admission evidence; one witness entry). Its witness
/// is a stand-in: the checkpoint guest parses a transaction and reports its calls; LEZ's signature checks are the
/// sequencer's, not the guest's.
pub fn standin_public_tx(payer: &Hash, program: &Hash, message: &[u8]) -> Vec<u8> {
    let u32le = |n: usize| u32::try_from(n).unwrap().to_le_bytes();
    let mut t = vec![0u8]; // LeeTransaction::Public
    t.extend(u32le(1)); // public_context.actors
    t.extend(payer);
    t.extend(program);
    t.push(1); // Authority::Signer
    t.extend(u32le(1)); // authorized_accounts
    t.extend(payer);
    t.extend(u32le(0)); // promotions
    t.extend(u32le(0)); // private_signers
    t.extend(payer); // execution.root.to: the payer's own actor of the program
    t.extend(program);
    t.extend(u32le(message.len()));
    t.extend(message);
    t.extend(u32le(1)); // nonces
    t.extend(payer);
    t.extend(1u128.to_le_bytes());
    t.push(0); // fee: None
    t.extend(u32le(0)); // admission_evidence
    t.extend(u32le(1)); // witness entries: 64 bytes of auth data, next key Schnorr [7; 32]
    t.extend(u32le(64));
    t.extend([0x55u8; 64]);
    t.push(0);
    t.extend([7u8; 32]);
    t
}

/// Records every transaction's bytes and the last call's message (the clock's, in an empty block).
#[derive(Default)]
struct TxBytes<'a> {
    txs: Vec<&'a [u8]>,
    last_message: Option<&'a [u8]>,
}

impl<'a> Visitor<'a> for TxBytes<'a> {
    fn tx(&mut self, _index: u32, _kind: checkpoint_core::lez_0_4_0::TxKind, bytes: &'a [u8]) {
        self.txs.push(bytes);
    }
    fn call(&mut self, _index: u32, _origin: Origin, _from: Option<Actor<'a>>, _to: Actor<'a>, message: &'a [u8]) {
        self.last_message = Some(message);
    }
}

/// Block `id` made from `template`, a real empty block (two system transactions, no receipt): `user` transactions
/// first, then the template's two, the clock call's message (`0 ‖ timestamp ms ‖ block id`) rewritten; one successful
/// receipt per user transaction; linked to `prev`; hashed as LEZ hashes a block; bedrock status `status`.
pub fn standin_block(template: &[u8], id: u64, prev: &Hash, timestamp_ms: u64, user: &[Vec<u8>], status: u8) -> Result<Vec<u8>> {
    let mut v = TxBytes::default();
    let s = parse_block(template, &mut v).map_err(|e| anyhow!("template: {e:?}"))?;
    ensure!(s.tx_count == 2 && s.receipts.is_empty(), "the template must be an empty block (two system transactions)");
    let clock = v.last_message.context("template: no clock call")?;
    ensure!(clock.len() == 17 && clock[0] == 0, "template: the clock call is not `0 ‖ time ‖ id`");
    let mut system: Vec<Vec<u8>> = v.txs.iter().map(|t| t.to_vec()).collect();
    // The clock's message lies inside the last system transaction.
    let last = v.txs[1];
    let at = (clock.as_ptr() as usize).checked_sub(last.as_ptr() as usize).context("clock call outside its tx")?;
    ensure!(at + 17 <= last.len(), "clock call outside its tx");
    system[1][at + 1..at + 9].copy_from_slice(&timestamp_ms.to_le_bytes());
    system[1][at + 9..at + 17].copy_from_slice(&id.to_le_bytes());
    let mut b = Vec::with_capacity(template.len() + user.iter().map(Vec::len).sum::<usize>() + 80);
    b.extend(id.to_le_bytes());
    b.extend(prev);
    b.extend([0u8; 32]); // the hash, written below
    b.extend(timestamp_ms.to_le_bytes());
    b.extend(u32::try_from(user.len() + 2)?.to_le_bytes());
    for t in user.iter().chain(system.iter()) {
        b.extend(t);
    }
    b.extend(u32::try_from(user.len())?.to_le_bytes());
    for _ in user {
        b.push(1); // success
        b.extend([0u8; 8 + 8 + 16 + 16 + 16]); // fee receipt: none charged in a stand-in
    }
    b.push(status);
    let hash = hash_parsed_block(&b).map_err(|e| anyhow!("{e:?}"))?;
    b[40..72].copy_from_slice(&hash);
    let p = parse_block(&b, &mut NoVisitor).map_err(|e| anyhow!("stand-in block {id}: {e:?}"))?;
    ensure!(p.header.block_id == id && p.header.hash == hash && p.tx_count as usize == user.len() + 2, "stand-in block {id}");
    Ok(b)
}

/// The stand-in inscription of `block` by `key` on `channel`, after `parent`: a Mantle transaction of one
/// `ChannelInscribe` op framed after `digest` (`digest ‖ 1 ‖ 0x11 ‖ channel ‖ len ‖ block ‖ parent ‖ signer`), its hash
/// signed by `key`, as one block event in the node's JSON layout (what [`channel_inscriptions`] reads). Returns the event
/// and the transaction hash.
pub fn standin_inscription(
    block: &[u8],
    key: &ed25519_dalek::SigningKey,
    parent: &Hash,
    channel: &Hash,
    digest: &Hash,
    slot: u64,
) -> Result<(Value, Hash)> {
    use ed25519_dalek::Signer as _;
    let signer = key.verifying_key().to_bytes();
    let mut tx = digest.to_vec();
    tx.push(1);
    tx.push(OP_CHANNEL_INSCRIBE);
    tx.extend(channel);
    tx.extend(u32::try_from(block.len())?.to_le_bytes());
    tx.extend(block);
    tx.extend(parent);
    tx.extend(signer);
    let hash = tx_hash(&tx);
    let sig = key.sign(&hash).to_bytes();
    let event = json!({"block": {
        "header": {"id": hex::encode(crate::sha256(&[&hash[..], b"stand-in L1 block"].concat())), "slot": slot},
        "transactions": [{
            "mantle_tx": {"hash": hex::encode(hash), "ops": [{"opcode": OP_CHANNEL_INSCRIBE, "payload": {
                "channel_id": hex::encode(channel), "inscription": hex::encode(block),
                "parent": hex::encode(parent), "signer": hex::encode(signer)}}]},
            "ops_proofs": [{"Ed25519Sig": hex::encode(sig)}]
        }]
    }});
    Ok((event, hash))
}

/// What a stand-in zone is made of.
pub struct StandIn {
    /// A real empty block of the public zone (two system transactions).
    pub template: Vec<u8>,
    pub keys: Vec<ed25519_dalek::SigningKey>,
    pub channel: Hash,
    pub digest: Hash,
    /// The bridge program's id: the configuration's `bridge_header`, which the Echo calls.
    pub bridge: Hash,
    /// The account whose own actor sends the Echo.
    pub payer: Hash,
    /// Block 1's time (ms); each next block 60 s later, as the public zone's median.
    pub start_ms: u64,
    /// Block 1's L1 slot; each next inscription 60 slots later.
    pub slot0: u64,
}

impl StandIn {
    /// Blocks 1..=n, block `id` produced (and inscribed) by key `id mod keys`; `burns`: (block id, `Burn` message) of
    /// public burn calls to the bridge, in order; `echo`: (block id, nonce) of the block that carries `Echo { nonce }`.
    /// The same arguments give the same bytes, so a zone extended with an Echo after the candidate keeps the
    /// candidate's blocks. Returns the blocks and the node events of their inscriptions.
    pub fn zone(
        &self,
        n: u64,
        burns: &[(u64, Vec<u8>)],
        echo: Option<(u64, Hash)>,
    ) -> Result<(BTreeMap<u64, Vec<u8>>, Vec<Value>)> {
        let mut blocks = BTreeMap::new();
        let mut events = Vec::new();
        let (mut prev, mut parent) = ([0u8; 32], [0u8; 32]);
        for id in 1..=n {
            let mut user: Vec<Vec<u8>> = burns
                .iter()
                .filter(|(at, _)| *at == id)
                .map(|(_, msg)| standin_public_tx(&self.payer, &self.bridge, msg))
                .collect();
            if let Some((at, nonce)) = echo {
                if at == id {
                    user.push(standin_public_tx(&self.payer, &self.bridge, &borsh_echo(&nonce)));
                }
            }
            let b = standin_block(&self.template, id, &prev, self.start_ms + (id - 1) * 60_000, &user, 2)?;
            let key = &self.keys[usize::try_from(id)? % self.keys.len()];
            let (ev, h) = standin_inscription(&b, key, &parent, &self.channel, &self.digest, self.slot0 + (id - 1) * 60)?;
            prev = b[40..72].try_into()?;
            parent = h;
            blocks.insert(id, b);
            events.push(ev);
        }
        Ok((blocks, events))
    }

    /// The node view our tools read (`node-view/`): the stand-in fork digest, a channel with the stand-in keys (in
    /// their order), `config_tip_hash` and posting timeframe as given, and every inscription below the last
    /// irreversible block.
    pub fn view(&self, config_tip_hash: &Hash, posting_timeframe: u32) -> NodeView {
        let keys: Vec<String> = self.keys.iter().map(|k| hex::encode(k.verifying_key().to_bytes())).collect();
        NodeView {
            fork_digest: self.digest,
            info: json!({"cryptarchia_info": {"lib_slot": u64::MAX / 2, "slot": u64::MAX / 2, "state": "Online (stand-in)"}}),
            time: json!({"stand_in": true}),
            channel: json!({"accredited_keys": keys, "config_tip_hash": hex::encode(config_tip_hash),
                            "posting_timeframe": posting_timeframe, "configuration_threshold": threshold(u32::try_from(self.keys.len()).unwrap())}),
        }
    }
}

/// The `Burn` messages of a burns file (`ferrata-e2e crown-synthetic`'s `burns.json`: `config_id`, `burn_root`, and per
/// burn `r`, `memo`, `mac`, `token`, `amount`, `c_out`, `leaf`), each `borsh(BridgeMessage::Burn)` as the bridge
/// program publishes it. Every leaf is recomputed by the checkpoint core and must be the file's, and so must the root
/// of the whole list.
pub fn burn_messages(burns: &Value) -> Result<Vec<Vec<u8>>> {
    use checkpoint_core::tree::{burn_leaf, zero_hashes};
    use checkpoint_core::wire::Burn;
    let field = |v: &Value, k: &str| -> Result<String> {
        v[k].as_str().map(str::to_string).with_context(|| format!("burns file: no {k}"))
    };
    let config_id = parse_hex::<32>(&field(burns, "config_id")?, "config_id")?;
    let list = burns["burns"].as_array().context("burns file: no burns")?;
    let mut tree = Frontier::default();
    let mut out = Vec::with_capacity(list.len());
    for (k, b) in list.iter().enumerate() {
        let burn = Burn {
            config_id,
            r: parse_hex::<32>(&field(b, "r")?, "r")?,
            memo: parse_hex::<20>(&field(b, "memo")?, "memo")?,
            mac: parse_hex::<16>(&field(b, "mac")?, "mac")?,
            token: parse_hex::<20>(&field(b, "token")?, "token")?,
            amount: parse_hex::<32>(&field(b, "amount")?, "amount")?,
            c_out: parse_hex::<32>(&field(b, "c_out")?, "c_out")?,
        };
        let leaf = burn_leaf(&config_id, k as u64, &burn.token, &burn.amount, &burn.c_out, &burn.r);
        ensure!(leaf == parse_hex::<32>(&field(b, "leaf")?, "leaf")?, "burn {k}: the checkpoint core's leaf is not the file's");
        tree.append(leaf).map_err(|e| anyhow!("burn tree: {e:?}"))?;
        let msg = BridgeMessage::Burn(burn).encode();
        ensure!(BridgeMessage::decode(&msg).ok() == Some(Some(BridgeMessage::Burn(burn))), "burn {k}: encoding");
        out.push(msg);
    }
    ensure!(
        tree.root(&zero_hashes()) == parse_hex::<32>(&field(burns, "burn_root")?, "burn_root")?,
        "the checkpoint core's burn root is not the file's"
    );
    Ok(out)
}

/// `borsh(BridgeMessage::Echo { nonce })`: variant 3, then the nonce (what `ferrata echo` sends, `cli/src/lez.rs`).
pub fn borsh_echo(nonce: &Hash) -> Vec<u8> {
    let mut m = vec![3u8];
    m.extend(nonce);
    m
}
