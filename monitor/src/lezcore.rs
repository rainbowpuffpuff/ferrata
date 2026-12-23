//! `--node lez_core:t0=ID:HASH,keys=URL[,channel=HEX][,cache=PATH][,label=NAME]`: a node view from the operator's own
//! LEZ node inside Logos Core, read through its `lez_core` module (only when the monitor runs as
//! `ferrata_monitor_module`, which installs the module call).
//!
//! The same view, and the same guarantees, as `deploy/testnet/host/bin/ferrata-bridge-nodeview` gives from a
//! sequencer's RPC, with `lez_core`'s queries in place of that RPC:
//! - `getLastFinalizedBlockId` is the node's newest block (its tip: LEZ v0.4.1 `core_ffi` `sequencer_ffi_query_last_block`
//!   returns `get_last_block_id`, whatever the name says), not a final height. The final tier is found on the blocks
//!   themselves (`bedrock_status` `Finalized`, from `getBlocks` and `getBlockById`): the newest final block F is searched
//!   down from the tip ([`SEARCH`] blocks, then by bisection between T0 and those: the final tier is a prefix of the
//!   chain).
//! - The final blocks' hashes are cached as a hash chain bound to T0 (`t0=ID:HASH`, the history the configuration was
//!   made on): block T0 must still have that hash and be final; each block is cached only after its parent's hash is
//!   checked against the one cached below it; the newest cached block is read again at every poll (another hash cuts
//!   the cache, by bisection, at the last block that still matches); blocks above F are dropped. Kept in memory for the
//!   daemon's life and, with `cache=PATH`, in a file across restarts. A rebuild longer than the poll's budget saves
//!   what it read and gives no view yet.
//! - The channel's key set comes from the Logos Blockchain node the operator's LEZ node follows: its HTTP API
//!   (`GET URL/channel/CHANNEL`: `accredited_keys`, `posting_timeframe`), the one connection this source opens itself
//!   (`lez_core` 0.8.1 answers no channel query; `blockchain_module`, which would, runs a node of its own).
//!
//! Anything that cannot be established this way is an error: the monitor counts the node unreadable, and a pending
//! candidate's verdict is Blind (a critical alert), never a guess.

use std::collections::{BTreeMap, HashMap};
use std::io::{Read as _, Write as _};
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::{Duration, Instant};

use anyhow::{anyhow, bail, ensure, Context, Result};
use serde_json::{json, Value};

use crate::node::{KeySet, NodeView, H32};

/// Blocks searched down from the tip for the newest final one before bisecting.
pub const SEARCH: u64 = 300;
/// Blocks one `getBlocks` call asks for.
const CHUNK: u64 = 64;
/// The test network's (and the local zone's) channel, `01` × 32.
const CHANNEL: [u8; 32] = [1; 32];

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LezCoreSource {
    pub t0: u64,
    pub t0_hash: H32,
    /// The Logos Blockchain node's HTTP API (key sets).
    pub keys: String,
    pub channel: H32,
    pub cache: Option<PathBuf>,
    pub label: String,
}

impl std::str::FromStr for LezCoreSource {
    type Err = anyhow::Error;
    fn from_str(s: &str) -> Result<Self> {
        let mut t0 = None;
        let mut keys = None;
        let mut channel = H32(CHANNEL);
        let mut cache = None;
        let mut label = None;
        for part in s.split(',').filter(|p| !p.is_empty()) {
            let (k, v) = part.split_once('=').with_context(|| format!("lez_core: {part:?} is not KEY=VALUE"))?;
            match k {
                "t0" => {
                    let (id, hash) = v.split_once(':').context("lez_core: t0=ID:HASH")?;
                    t0 = Some((id.parse::<u64>().context("lez_core: t0's id")?, hash.parse::<H32>()?));
                }
                "keys" => keys = Some(v.to_string()),
                "channel" => channel = v.parse()?,
                "cache" => cache = Some(PathBuf::from(v)),
                "label" => label = Some(v.to_string()),
                other => bail!("lez_core: unknown key {other:?} (t0, keys, channel, cache, label)"),
            }
        }
        let (t0, t0_hash) = t0.context("lez_core: t0=ID:HASH is required (the configuration's T0)")?;
        let keys = keys.context("lez_core: keys=URL is required (the Logos Blockchain node's HTTP API)")?;
        ensure!(keys.starts_with("http://"), "lez_core: keys=URL must be http:// (the operator's own node)");
        Ok(Self { t0, t0_hash, keys, channel, cache, label: label.unwrap_or_else(|| "lez_core".into()) })
    }
}

/// What each source has established, by label: the final blocks' hashes from T0 (a hash chain).
static CACHES: Mutex<BTreeMap<String, BTreeMap<u64, H32>>> = Mutex::new(BTreeMap::new());
/// The key-set reads made of the Logos Blockchain node (the only requests this source sends itself).
static NODE_READS: Mutex<u64> = Mutex::new(0);

pub fn node_reads() -> u64 {
    NODE_READS.lock().map(|n| *n).unwrap_or(0)
}

/// One block as `lez_core` gives it: id, hash, parent's hash, final on Bedrock.
#[derive(Clone, Debug, PartialEq, Eq)]
struct Block {
    id: u64,
    hash: H32,
    prev: H32,
    final_: bool,
}

fn parse_block(v: &Value) -> Result<Block> {
    let id: u64 = v["block_id"].as_str().and_then(|s| s.parse().ok()).context("a block without block_id")?;
    let hex32 = |k: &str| -> Result<H32> { v[k].as_str().with_context(|| format!("block {id}: no {k}"))?.parse() };
    let status = v["bedrock_status"].as_str().with_context(|| format!("block {id}: no bedrock_status"))?;
    ensure!(matches!(status, "Pending" | "Safe" | "Finalized"), "block {id}: bedrock_status {status:?}");
    Ok(Block { id, hash: hex32("hash")?, prev: hex32("prev_block_hash")?, final_: status == "Finalized" })
}

/// The calls a view is made of: `lez_core` through Logos Core, and the key sets from the node.
pub struct Reader<'a> {
    pub lez: &'a mut dyn FnMut(&str, &Value) -> Result<String>,
    pub key_sets: &'a mut dyn FnMut(&LezCoreSource) -> Result<Vec<KeySet>>,
}

impl LezCoreSource {
    /// The view, through Logos Core's installed module call.
    pub fn read(&self, budget: Duration) -> Result<NodeView> {
        let call = crate::logos_send::installed()
            .context("--node lez_core: needs Logos Core: run the monitor as ferrata_monitor_module")?;
        let timeout = budget.max(Duration::from_secs(5));
        let mut lez = |m: &str, a: &Value| call("lez_core", m, a, timeout).map_err(|e| anyhow!("lez_core.{m}: {e}"));
        let mut keys = |s: &LezCoreSource| channel_key_sets(&s.keys, &s.channel, timeout);
        self.read_with(Reader { lez: &mut lez, key_sets: &mut keys }, budget)
    }

    pub fn read_with(&self, r: Reader<'_>, budget: Duration) -> Result<NodeView> {
        let Reader { lez, key_sets } = r;
        let mut cache = CACHES.lock().map_err(|_| anyhow!("lez_core: the cache's lock"))?.get(&self.label).cloned();
        if cache.is_none() {
            cache = self.load_file();
        }
        let mut cache = cache.unwrap_or_default();
        let result = self.final_tier(lez, &mut cache, budget);
        // What was established stays, whatever this poll's outcome.
        if let Ok(mut c) = CACHES.lock() {
            c.insert(self.label.clone(), cache.clone());
        }
        self.save_file(&cache);
        let newest = result.map_err(|e| anyhow!("{}: no view: {e}", self.label))?;
        let view = NodeView {
            node: self.label.clone(),
            final_height: newest,
            final_blocks: cache.range(self.t0..=newest).map(|(k, v)| (*k, *v)).collect(),
            key_sets: key_sets(self)?,
            states: BTreeMap::new(),
            attestations: Vec::new(),
        };
        view.validate()?;
        Ok(view)
    }

    /// The newest final block F, with `cache` holding every final block's hash from T0 to F.
    fn final_tier(
        &self,
        lez: &mut dyn FnMut(&str, &Value) -> Result<String>,
        cache: &mut BTreeMap<u64, H32>,
        budget: Duration,
    ) -> Result<u64> {
        let deadline = Instant::now() + budget;
        let t0 = self.t0;
        // A cache bound to another T0, or not a run of ids from T0 with T0's hash, is no cache.
        let consecutive = cache.keys().copied().eq(t0..t0 + cache.len() as u64);
        if !consecutive || cache.get(&t0).is_some_and(|h| *h != self.t0_hash) {
            cache.clear();
        }
        let tip_text = lez("getLastFinalizedBlockId", &json!([]))?;
        let head: u64 = tip_text
            .trim()
            .parse()
            .map_err(|_| anyhow!("getLastFinalizedBlockId answered {tip_text:?}: lez_core runs no LEZ node"))?;
        ensure!(head >= t0, "the node's tip {head} is below the configuration's T0 {t0}");
        let b0 = block_by_id(lez, t0)?;
        ensure!(
            b0.hash == self.t0_hash,
            "block {t0} (T0) has hash {}, not {}: the zone is on another history",
            b0.hash,
            self.t0_hash
        );
        ensure!(b0.final_, "block {t0} (T0) is not final");
        // F: down from the tip, then by bisection.
        let floor = t0.max(head.saturating_sub(SEARCH - 1));
        let mut newest = None;
        let mut hi = head;
        'search: while hi >= floor {
            let lo = floor.max(hi.saturating_sub(CHUNK - 1));
            let mut got = blocks(lez, lo, hi)?;
            got.reverse();
            for b in got {
                if b.final_ {
                    newest = Some(b.id);
                    break 'search;
                }
            }
            if lo == floor {
                break;
            }
            hi = lo - 1;
        }
        let newest = match newest {
            Some(n) => n,
            None => {
                // None final among the searched: F is in [T0, floor - 1], T0 final.
                let (mut lo, mut hi) = (t0, floor.saturating_sub(1).max(t0));
                while lo < hi {
                    let mid = (lo + hi).div_ceil(2);
                    if block_by_id(lez, mid)?.final_ {
                        lo = mid;
                    } else {
                        hi = mid - 1;
                    }
                }
                lo
            }
        };
        cache.retain(|k, _| *k <= newest);
        if let Some((&top, &top_hash)) = cache.iter().next_back() {
            if block_by_id(lez, top)?.hash != top_hash {
                // Block lo matches (T0, checked above), block hi does not.
                let (mut lo, mut hi) = (t0, top);
                while hi - lo > 1 {
                    let mid = (lo + hi) / 2;
                    if block_by_id(lez, mid)?.hash == cache[&mid] {
                        lo = mid;
                    } else {
                        hi = mid;
                    }
                }
                cache.retain(|k, _| *k <= lo);
            }
        }
        let mut from = cache.keys().next_back().map_or(t0, |k| k + 1);
        while from <= newest {
            let to = newest.min(from + CHUNK - 1);
            for b in blocks(lez, from, to)? {
                ensure!(
                    b.final_,
                    "block {} is not final, block {newest} is: the final tier changed during this poll",
                    b.id
                );
                if b.id > t0 {
                    ensure!(
                        Some(&b.prev) == cache.get(&(b.id - 1)),
                        "block {} does not follow block {}: the chain changed during this poll",
                        b.id,
                        b.id - 1
                    );
                } else {
                    ensure!(b.hash == self.t0_hash, "block {t0} (T0) changed during this poll");
                }
                cache.insert(b.id, b.hash);
            }
            from = to + 1;
            if Instant::now() > deadline && from <= newest {
                bail!(
                    "{} of the {} final blocks from T0 are established so far; the view follows once all are",
                    cache.len(),
                    newest - t0 + 1
                );
            }
        }
        Ok(newest)
    }

    fn load_file(&self) -> Option<BTreeMap<u64, H32>> {
        let p = self.cache.as_ref()?;
        let v: Value = serde_json::from_slice(&std::fs::read(p).ok()?).ok()?;
        if v["t0"] != json!([self.t0, self.t0_hash.to_string()]) {
            return None;
        }
        v["blocks"].as_object()?.iter().map(|(k, h)| Some((k.parse().ok()?, h.as_str()?.parse().ok()?))).collect()
    }

    fn save_file(&self, cache: &BTreeMap<u64, H32>) {
        let Some(p) = &self.cache else { return };
        let v = json!({ "t0": [self.t0, self.t0_hash.to_string()],
                        "blocks": cache.iter().map(|(k, h)| (k.to_string(), json!(h.to_string()))).collect::<serde_json::Map<_, _>>() });
        let tmp = p.with_extension("tmp");
        if std::fs::write(&tmp, v.to_string()).is_ok() {
            let _ = std::fs::rename(&tmp, p);
        }
    }
}

fn block_by_id(lez: &mut dyn FnMut(&str, &Value) -> Result<String>, id: u64) -> Result<Block> {
    let reply = lez("getBlockById", &json!([id.to_string()]))?;
    ensure!(!reply.trim().is_empty(), "getBlockById({id}) answered nothing (no such block, or the node failed)");
    let b = parse_block(&serde_json::from_str(&reply).with_context(|| format!("getBlockById({id}): not JSON"))?)?;
    ensure!(b.id == id, "getBlockById({id}) answered block {}", b.id);
    Ok(b)
}

/// Blocks `from ..= to`, oldest first: exactly those ids, each the parent of the next.
fn blocks(lez: &mut dyn FnMut(&str, &Value) -> Result<String>, from: u64, to: u64) -> Result<Vec<Block>> {
    let n = to - from + 1;
    let reply = lez("getBlocks", &json!([(to + 1).to_string(), n.to_string()]))?;
    let v: Value =
        serde_json::from_str(&reply).with_context(|| format!("getBlocks({}, {n}): not JSON: {reply:.200}", to + 1))?;
    let mut out = v
        .as_array()
        .with_context(|| format!("getBlocks({}, {n}): not a list", to + 1))?
        .iter()
        .map(parse_block)
        .collect::<Result<Vec<_>>>()?;
    out.sort_by_key(|b| b.id);
    ensure!(
        out.iter().map(|b| b.id).eq(from..=to),
        "getBlocks({}, {n}) answered blocks {:?}, not {from}..={to}",
        to + 1,
        out.iter().map(|b| b.id).collect::<Vec<_>>()
    );
    for w in out.windows(2) {
        ensure!(w[1].prev == w[0].hash, "block {} does not name block {} as its parent", w[1].id, w[0].id);
    }
    Ok(out)
}

/// The channel's live key set, from the Logos Blockchain node's HTTP API.
pub fn channel_key_sets(url: &str, channel: &H32, timeout: Duration) -> Result<Vec<KeySet>> {
    if let Ok(mut n) = NODE_READS.lock() {
        *n += 1;
    }
    let path = format!("/channel/{}", hex::encode(channel.0));
    let ch = http_get_json(url, &path, timeout).with_context(|| format!("the channel's key set from {url}{path}"))?;
    let keys = ch["accredited_keys"]
        .as_array()
        .context("no accredited_keys")?
        .iter()
        .map(|k| k.as_str().context("a key that is not a string")?.parse::<H32>())
        .collect::<Result<Vec<_>>>()?;
    let posting_timeframe = ch["posting_timeframe"].as_u64().context("no posting_timeframe")?;
    let posting_timeframe =
        u32::try_from(posting_timeframe).with_context(|| format!("a posting_timeframe of {posting_timeframe}, above 2^32"))?;
    Ok(vec![KeySet { from_block: 0, keys, posting_timeframe }])
}

/// A GET of a JSON document over plain HTTP/1.1 (the operator's own node, `http://HOST:PORT`).
fn http_get_json(url: &str, path: &str, timeout: Duration) -> Result<Value> {
    let rest = url.strip_prefix("http://").context("http:// only")?;
    let (host, base) = rest.split_once('/').map_or((rest, ""), |(h, b)| (h, b));
    let base = base.trim_end_matches('/');
    let addr = std::net::ToSocketAddrs::to_socket_addrs(&if host.contains(':') {
        host.to_string()
    } else {
        format!("{host}:80")
    })?
    .next()
    .context("no address")?;
    let mut s = std::net::TcpStream::connect_timeout(&addr, timeout)?;
    s.set_read_timeout(Some(timeout))?;
    s.set_write_timeout(Some(timeout))?;
    let full = if base.is_empty() { path.to_string() } else { format!("/{base}{path}") };
    write!(s, "GET {full} HTTP/1.1\r\nHost: {host}\r\nAccept: application/json\r\nConnection: close\r\n\r\n")?;
    let mut raw = Vec::new();
    s.take(8 << 20).read_to_end(&mut raw)?;
    let at = raw.windows(4).position(|w| w == b"\r\n\r\n").context("no HTTP header")?;
    let (head, body) = (String::from_utf8_lossy(&raw[..at]), &raw[at + 4..]);
    let status = head.split_whitespace().nth(1).unwrap_or("");
    ensure!(status == "200", "HTTP {status}");
    let chunked = head.lines().any(|l| {
        let l = l.to_ascii_lowercase();
        l.starts_with("transfer-encoding:") && l.contains("chunked")
    });
    let body = if chunked { dechunk(body)? } else { body.to_vec() };
    serde_json::from_slice(&body).context("not JSON")
}

/// A chunked body's bytes. The sizes count bytes, so the body is cut as bytes: a chunk may end inside a character.
fn dechunk(mut s: &[u8]) -> Result<Vec<u8>> {
    let mut out = Vec::new();
    loop {
        let at = s.windows(2).position(|w| w == b"\r\n").context("a short chunk")?;
        let size = std::str::from_utf8(&s[..at]).context("a chunk size")?;
        let n = usize::from_str_radix(size.split(';').next().unwrap_or("").trim(), 16).context("a chunk size")?;
        if n == 0 {
            return Ok(out);
        }
        let rest = &s[at + 2..];
        ensure!(rest.len() >= n, "a short chunk");
        out.extend_from_slice(&rest[..n]);
        s = rest[n..].strip_prefix(b"\r\n").unwrap_or(&rest[n..]);
    }
}

/// The views' sources by label, for the daemon's stop line.
pub fn cached_heights() -> HashMap<String, u64> {
    CACHES
        .lock()
        .map(|c| c.iter().filter_map(|(k, v)| Some((k.clone(), *v.keys().next_back()?))).collect())
        .unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn h(id: u64, salt: u8) -> H32 {
        let mut x = [salt; 32];
        x[..8].copy_from_slice(&id.to_be_bytes());
        H32(x)
    }

    /// A stand-in LEZ node as `lez_core` answers for it: blocks 1..=n, the first `fin` final.
    struct Node {
        blocks: Vec<Value>,
        calls: Vec<String>,
    }

    impl Node {
        fn new(n: u64, fin: u64, salt: u8) -> Self {
            let mut blocks = vec![];
            for id in 1..=n {
                let prev = if id == 1 { H32::default() } else { h(id - 1, salt) };
                blocks.push(json!({"block_id": id.to_string(), "hash": h(id, salt).to_string(), "prev_block_hash": prev.to_string(),
                    "bedrock_status": if id <= fin { "Finalized" } else if id <= fin + 2 { "Safe" } else { "Pending" }, "transactions": []}));
            }
            Node { blocks, calls: vec![] }
        }
        fn call(&mut self, m: &str, a: &Value) -> Result<String> {
            self.calls.push(m.to_string());
            match m {
                "getLastFinalizedBlockId" => Ok(self.blocks.len().to_string()),
                "getBlockById" => {
                    let id: usize = a[0].as_str().context("expected string at arg0, got number")?.parse()?;
                    Ok(self.blocks.get(id - 1).map_or(String::new(), |b| b.to_string()))
                }
                "getBlocks" => {
                    let before: usize = a[0].as_str().context("expected string at arg0")?.parse()?;
                    let limit: usize = a[1].as_str().context("expected string at arg1")?.parse()?;
                    let lo = (before - 1).saturating_sub(limit - 1).max(1);
                    Ok(Value::Array((lo..before).rev().map(|i| self.blocks[i - 1].clone()).collect()).to_string())
                }
                _ => bail!("unexpected {m}"),
            }
        }
    }

    fn source(label: &str, t0: u64, salt: u8) -> LezCoreSource {
        format!("t0={t0}:{},keys=http://127.0.0.1:1,label={label}", h(t0, salt)).parse().unwrap()
    }

    fn view(src: &LezCoreSource, node: &mut Node) -> Result<NodeView> {
        let mut lez = |m: &str, a: &Value| node.call(m, a);
        let mut keys =
            |_: &LezCoreSource| Ok(vec![KeySet { from_block: 0, keys: vec![H32([5; 32])], posting_timeframe: 300 }]);
        src.read_with(Reader { lez: &mut lez, key_sets: &mut keys }, Duration::from_secs(30))
    }

    #[test]
    fn the_final_tier_from_the_blocks_status_not_from_the_tip() {
        let src = source("a", 3, 0);
        let mut node = Node::new(40, 30, 0);
        let v = view(&src, &mut node).unwrap();
        // The tip is 40; the newest Finalized block is 30.
        assert_eq!(v.final_height, 30);
        assert_eq!(v.final_blocks.len(), 28);
        assert_eq!(v.final_blocks[&30], h(30, 0));
        assert_eq!(v.tip_status(35, &h(35, 0)), crate::node::TipStatus::NotFinal);
        assert_eq!(v.tip_status(20, &h(20, 1)), crate::node::TipStatus::Conflict(h(20, 0)));
        // A second poll reads the cached top again, not the cached blocks below it.
        node.calls.clear();
        node.blocks[30]["bedrock_status"] = json!("Finalized");
        let v = view(&src, &mut node).unwrap();
        assert_eq!(v.final_height, 31);
        assert!(node.calls.iter().filter(|m| *m == "getBlocks").count() <= 3, "{:?}", node.calls);
    }

    #[test]
    fn another_history_or_an_unreadable_node_gives_no_view() {
        // T0's hash is another's: Blind, never a guess.
        let src = source("b", 3, 9);
        let mut node = Node::new(10, 8, 0);
        assert!(view(&src, &mut node).unwrap_err().to_string().contains("another history"));
        // No LEZ node in lez_core.
        let src = source("c", 3, 0);
        let mut lez = |_: &str, _: &Value| Ok(String::new());
        let mut keys = |_: &LezCoreSource| Ok(vec![]);
        let e = src.read_with(Reader { lez: &mut lez, key_sets: &mut keys }, Duration::from_secs(1)).unwrap_err();
        assert!(e.to_string().contains("runs no LEZ node"), "{e}");
        // T0 not final yet.
        let src = source("d", 3, 0);
        let mut node = Node::new(10, 2, 0);
        assert!(view(&src, &mut node).unwrap_err().to_string().contains("not final"));
    }

    #[test]
    fn a_changed_chain_cuts_the_cache_and_a_finality_outage_is_bisected() {
        let src = source("e", 1, 0);
        let mut node = Node::new(20, 15, 0);
        assert_eq!(view(&src, &mut node).unwrap().final_height, 15);
        // Blocks 11.. replaced (a different history above 10), final up to 18 now.
        let mut other = Node::new(20, 18, 7);
        for i in 0..10 {
            other.blocks[i] = node.blocks[i].clone();
        }
        other.blocks[10]["prev_block_hash"] = json!(h(10, 0).to_string());
        let v = view(&src, &mut other).unwrap();
        assert_eq!(v.final_height, 18);
        assert_eq!(v.final_blocks[&10], h(10, 0));
        assert_eq!(v.final_blocks[&11], h(11, 7));
        // More than SEARCH blocks above the final tier: found by bisection.
        let src = source("f", 1, 0);
        let mut node = Node::new(SEARCH + 50, 40, 0);
        assert_eq!(view(&src, &mut node).unwrap().final_height, 40);
    }

    /// The view `lez_core` gives goes through the founding-committee rule as any node's view does (ADR 0068,
    /// `--founding-committee`): its key set is the channel's live one, read beside `lez_core`. A candidate that names the
    /// vault's founding committee passes while the channel has every key of it and its posting timeframe; one key dropped,
    /// or another timeframe, cancels it; the live committee stays acceptable and a third does not.
    #[test]
    fn a_lez_core_view_goes_through_the_founding_committee_rule() {
        use crate::check::{audit_finalized, evaluate, evaluate_with, Candidate, Policy, Reason, Rule, Verdict};
        let k = |i: u8| H32([i + 1; 32]);
        let founding = KeySet { from_block: 0, keys: (0..4).map(k).collect(), posting_timeframe: 300 };
        let src = source("founding", 3, 0);
        let view_with = |keys: Vec<H32>, posting_timeframe: u32| {
            let mut node = Node::new(40, 30, 0);
            let mut lez = |m: &str, a: &Value| node.call(m, a);
            let mut key_sets =
                |_: &LezCoreSource| Ok(vec![KeySet { from_block: 0, keys: keys.clone(), posting_timeframe }]);
            src.read_with(Reader { lez: &mut lez, key_sets: &mut key_sets }, Duration::from_secs(30)).unwrap()
        };
        let b = Policy { rule: Rule::B, turn_seconds: 0, b_lag_grace: 300, delta_g: 7200, margin: 120 };
        let now = 1_000_000;
        let cand = |n: u32, t: u32, tip_hash: H32| Candidate {
            new_state: H32([0xaa; 32]),
            parent_state: H32::default(),
            burn_root: H32::default(),
            burn_count: 0,
            imported_leaf_count: 0,
            sunset: false,
            delta_at_submit: 3600,
            tip_id: 25,
            tip_hash,
            n,
            t,
            submitted_at: now,
        };
        let one = |v: &NodeView| vec![v.clone()];
        let grown = view_with((0..6).map(k).collect(), 300);
        assert_eq!(grown.live_key_set(25).map(|s| (s.n(), s.t())), Some((6, 4)));
        let c = cand(4, 3, h(25, 0));
        // By the live set alone the founding committee's candidate is cancelled; with the rule it passes.
        assert!(matches!(
            evaluate(&b, &c, &one(&grown), now),
            Verdict::Cancel { reason: Reason::KeySetNotLive { live_n: 6, candidate_n: 4, .. } }
        ));
        assert_eq!(evaluate_with(&b, Some(&founding), &c, &one(&grown), now), Verdict::Pass);
        assert_eq!(audit_finalized(Some(&founding), &c, &one(&grown), now), None);
        assert!(audit_finalized(None, &c, &one(&grown), now).is_some());
        assert_eq!(evaluate_with(&b, Some(&founding), &cand(6, 4, h(25, 0)), &one(&grown), now), Verdict::Pass);
        assert!(matches!(
            evaluate_with(&b, Some(&founding), &cand(5, 4, h(25, 0)), &one(&grown), now),
            Verdict::Cancel { reason: Reason::KeySetNotLive { .. } }
        ));
        // Another block at the tip is a conflict, under the founding committee too.
        assert!(matches!(
            evaluate_with(&b, Some(&founding), &cand(4, 3, h(25, 9)), &one(&grown), now),
            Verdict::Cancel { reason: Reason::TipConflict { .. } }
        ));
        // A founding key the channel dropped, or another posting timeframe, ends it.
        let dropped = view_with(vec![k(0), k(1), k(3), k(4), k(5)], 300);
        assert!(matches!(
            evaluate_with(&b, Some(&founding), &c, &one(&dropped), now),
            Verdict::Cancel { reason: Reason::FoundingKeyNotLive { key, .. } } if key == k(2)
        ));
        assert!(audit_finalized(Some(&founding), &c, &one(&dropped), now).is_some());
        let retimed = view_with((0..6).map(k).collect(), 900);
        assert!(matches!(
            evaluate_with(&b, Some(&founding), &c, &one(&retimed), now),
            Verdict::Cancel { reason: Reason::FoundingTimeframeNotLive { live: 900, founding: 300, .. } }
        ));
    }

    #[test]
    fn the_source_string() {
        let s: LezCoreSource = "t0=5:0x0505050505050505050505050505050505050505050505050505050505050505,keys=http://127.0.0.1:19640,cache=/x/c.json,label=own"
            .parse()
            .unwrap();
        assert_eq!((s.t0, s.label.as_str(), s.channel), (5, "own", H32([1; 32])));
        assert!("keys=http://x".parse::<LezCoreSource>().is_err());
        assert!("t0=1:0x00,keys=https://x".parse::<LezCoreSource>().is_err());
    }

    #[test]
    fn dechunk_reads_a_chunked_body() {
        assert_eq!(dechunk(b"4\r\n{\"a\"\r\n3\r\n:1}\r\n0\r\n\r\n").unwrap(), b"{\"a\":1}");
        // Chunks that end inside a character are put together; a size that is none, or larger than what came, is refused.
        let e = "\u{e9}".as_bytes();
        let split = [&b"1\r\n"[..], &e[..1], b"\r\n1\r\n", &e[1..], b"\r\n0\r\n\r\n"].concat();
        assert_eq!(dechunk(&split).unwrap(), e);
        for bad in [&b"zz\r\nab\r\n0\r\n\r\n"[..], b"9\r\nab\r\n0\r\n\r\n", b"4", b"\xff\r\nab"] {
            assert!(dechunk(bad).is_err(), "{bad:?}");
        }
    }
}
