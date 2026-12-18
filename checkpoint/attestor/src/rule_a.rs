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
//! between the parent state and the last block refuses: the parent's key set would not be the one in force.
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
use checkpoint_core::input::{CheckpointInput, Support};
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
/// the L1 window read (any one after `T0`'s inscription and up to the last block used refuses).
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
    let y = y.with_context(|| format!("no block after T up to {last_block} carries Echo{{{}}}", h(&ask.echo_nonce)))?;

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
        bail!(
            "only {have} of the {need} support keys rule (A) needs after Y = {y} up to block {last_block} \
             (n = {n}; producer {}); inscriptions seen: {}",
            &h(&producer)[..8],
            seen_signers.join(" ")
        );
    }
    let end = support.last().map(|(id, _)| *id).unwrap_or(y).max(y);

    // No configuration change between T0's inscription and the last block used.
    let t0_slot = ins.get(&t0).and_then(|v| v.first()).map(|i| i.slot);
    let end_slot = support.last().map(|(_, i)| i.slot).unwrap_or(t_ins.slot);
    if let Some(c) = configs.iter().find(|c| t0_slot.map_or(true, |s| c.slot >= s) && c.slot <= end_slot) {
        bail!("a channel configuration change at slot {} (tx {}) lies inside the span: not supported", c.slot, c.tx_hash);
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
