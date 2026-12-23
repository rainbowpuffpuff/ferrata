//! The bridge program's history on a LEZ zone, read through Logos Core's `lez_core` module (0.8.1) from the blocks of
//! a sequencer `lez_core` itself runs: the operator's own LEZ node, a follower of the zone's channel started inside
//! Logos Core (`setup_sequencer` with a channel key the channel does not accredit, then `start_sequencer`). Shared by
//! the relayer (`cli/src/lez.rs`, `Zone::LezCore`) and `ferrata_bridge_module`: the caller hands in the call (a
//! module call through Logos Core, or a stand-in in tests), nothing here opens a connection or links LEZ's wallet.
//!
//! What `lez_core` answers (lez_core 0.8.1, `src/lez_core_module.cpp` and `src/lez_core_ffi_marshalling.cpp`, the
//! same in 0.8.0 and 0.8.2):
//! - `getLastFinalizedBlockId()`: the sequencer's last block, a bare decimal. In spite of its name it is the tip
//!   (core_ffi `sequencer_ffi_query_last_block`, `get_last_block_id`), not a block Bedrock has finalised; each
//!   block's own `bedrock_status` says that.
//! - `getBlocks(before, limit)`, both decimal strings: the blocks `before - limit ..= before - 1`, newest first
//!   (core_ffi `sequencer_ffi_query_block_vec` reads the inclusive range `before - 1 - (limit - 1) ..= before - 1`;
//!   the module reverses it). At most 1024 a call.
//! - A block: `{block_id, hash, prev_block_hash, timestamp, bedrock_status: Pending|Safe|Finalized, transactions}`.
//!   A public transaction gives its root's program (`program_account_id`, Base58), its message in the clear (hex),
//!   its declared actors (`accounts`: Base58 `account_id` and `program_account_id`) and its `receipt.success` (a
//!   refused transaction stays in its block, charged). A privacy-preserving one gives only its public actors and
//!   receipt: its public root and its `PrivateToPublic` deliveries are not in the JSON. A private burn names its
//!   `burn(cid, r)` record among its public actors, and that account's state is the note (`BurnRecord`): read with
//!   `getAccount` on the same sequencer, it gives the note the call delivered. A refused private transaction leaves
//!   no record, so what it published is not seen on this path.
//! - `getAccount(id)`: `{nonce, actor_states: [{program (hex), data (hex)}]}`, "" when the account is not there.
//!
//! The scan is incremental: blocks already read are not read again. [`Scan`] keeps what they held for the program
//! (applied calls, refused ones, the public actors of applied private transactions), the next block to read and the
//! hash of the last one read; its owner persists it ([`Scan::to_json`]). Each round re-reads the last block read and
//! checks its hash: a zone whose chain changed below the scan's point (an orphaned Bedrock inscription) is read again
//! from block 1, and the round says so ([`Round::rescanned`]). Blocks below the chosen tier ([`Tier`]) are read but
//! not kept: the next round reads them again until they reach it.

use std::collections::BTreeSet;

use borsh::BorshDeserialize as _;
use ferrata_lez_bridge_wire::{BridgeMessage, BridgeState};
use serde_json::{json, Value};

/// One call of `lez_core`: method, JSON arguments (an array) -> its reply, or why the call failed.
pub type Call<'a> = dyn FnMut(&str, &Value) -> Result<String, String> + 'a;

/// The blocks one `getBlocks` call asks for (lez_core's limit is 1024).
pub const CHUNK: u64 = 32;

/// How far Bedrock has taken a block (`bedrock_status`).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Tier {
    Pending,
    Safe,
    Finalized,
}

impl Tier {
    pub fn parse(s: &str) -> Result<Self, String> {
        match s.trim().to_ascii_lowercase().as_str() {
            "pending" => Ok(Tier::Pending),
            "safe" => Ok(Tier::Safe),
            "finalized" | "final" => Ok(Tier::Finalized),
            other => Err(format!("unknown bedrock_status {other:?} (Pending, Safe or Finalized)")),
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Tier::Pending => "Pending",
            Tier::Safe => "Safe",
            Tier::Finalized => "Finalized",
        }
    }
}

/// A transaction as `lez_core` gives it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Tx {
    pub hash: String,
    pub private: bool,
    /// A public transaction's root program.
    pub program: Option<[u8; 32]>,
    /// Declared public actors: (account id, the program its state is selected for).
    pub accounts: Vec<([u8; 32], [u8; 32])>,
    /// A public transaction's root message.
    pub message: Vec<u8>,
    /// Applied (`true`) or refused and kept in its block (`false`).
    pub success: bool,
    /// LEZ's own trailing transaction of the block (its fee or clock transaction): no receipt, always applied.
    pub system: bool,
}

/// A block as `lez_core` gives it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Block {
    pub id: u64,
    pub hash: [u8; 32],
    pub prev: [u8; 32],
    pub tier: Tier,
    pub txs: Vec<Tx>,
}

/// A call to the program: its program, an actor of it the transaction declares (the root's own account is not in
/// `lez_core`'s JSON: the first declared actor of the root's program, zero if none), its message.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Seen {
    pub program: [u8; 32],
    pub account: [u8; 32],
    pub message: Vec<u8>,
}

/// What the scan holds for `program` (persisted by its owner).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Scan {
    pub program: [u8; 32],
    /// The first block not read yet.
    pub next: u64,
    /// The hash of block `next - 1` (none before block 1 is read).
    pub last_hash: Option<[u8; 32]>,
    pub applied: Vec<Seen>,
    pub refused: Vec<Seen>,
    pub touched: BTreeSet<[u8; 32]>,
}

/// One round's account.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Round {
    /// The sequencer's last block (`getLastFinalizedBlockId`).
    pub tip: u64,
    /// The blocks read this round, and the `getBlocks`/`getAccount` calls made.
    pub blocks_read: u64,
    pub calls: u64,
    /// The blocks kept (at the tier) and the newest one kept.
    pub kept_to: u64,
    /// The scan's earlier point was gone (the chain changed below it): read again from block 1.
    pub rescanned: Option<String>,
    /// Applied private transactions whose burn record could not be read (none expected; the round fails instead).
    pub private_txs: u64,
}

impl Scan {
    pub fn new(program: [u8; 32]) -> Self {
        Scan { program, next: 1, last_hash: None, applied: vec![], refused: vec![], touched: BTreeSet::new() }
    }

    /// One round: reads the blocks after the scan's point up to the tip, keeps those at `tier` or above (a prefix:
    /// Bedrock takes a chain's blocks in order) and returns the kept calls with those of the blocks above it, which the
    /// next round reads again.
    pub fn round(&mut self, call: &mut Call<'_>, tier: Tier) -> Result<(Round, Scan), String> {
        let mut r = Round::default();
        let tip_text = call("getLastFinalizedBlockId", &json!([]))?;
        r.calls += 1;
        r.tip = tip_text.trim().parse().map_err(|_| {
            format!("getLastFinalizedBlockId answered {tip_text:?}: no sequencer of lez_core is running, or it has no block yet")
        })?;
        // The last block read: still the same block?
        if self.next > 1 {
            let at = self.next - 1;
            let same = if r.tip < at {
                Err(format!("the sequencer's tip {} is below block {at}, read before", r.tip))
            } else {
                let b = blocks(call, at, at, &mut r)?;
                if Some(b[0].hash) == self.last_hash {
                    Ok(())
                } else {
                    Err(format!(
                        "block {at} is now {}, read before as {}",
                        hex(&b[0].hash),
                        self.last_hash.map_or("-".into(), |h| hex(&h))
                    ))
                }
            };
            if let Err(why) = same {
                *self = Scan::new(self.program);
                r.rescanned = Some(why);
            }
        }
        let mut view = Scan { applied: vec![], refused: vec![], touched: BTreeSet::new(), ..self.clone() };
        let mut keeping = true;
        let mut from = self.next;
        while from <= r.tip {
            let to = (from + CHUNK - 1).min(r.tip);
            let got = blocks(call, from, to, &mut r)?;
            for b in &got {
                let expected = if b.id == self.next && keeping { self.last_hash } else { view.last_hash };
                if let Some(prev) = expected {
                    if b.prev != prev {
                        return Err(format!(
                            "block {} names {} as its parent, block {} read as {}: the chain changed while it was read",
                            b.id,
                            hex(&b.prev),
                            b.id - 1,
                            hex(&prev)
                        ));
                    }
                }
                let items = self.items(call, b, &mut r)?;
                keeping = keeping && b.tier >= tier;
                let into = if keeping { &mut *self } else { &mut view };
                into.applied.extend(items.applied);
                into.refused.extend(items.refused);
                into.touched.extend(items.touched);
                if keeping {
                    self.next = b.id + 1;
                    self.last_hash = Some(b.hash);
                    r.kept_to = b.id;
                }
                view.next = b.id + 1;
                view.last_hash = Some(b.hash);
            }
            from = to + 1;
        }
        // The kept calls first, then the newer ones, in chain order.
        let mut all =
            Scan { program: self.program, next: view.next, last_hash: view.last_hash, ..Scan::new(self.program) };
        all.applied = self.applied.iter().chain(&view.applied).cloned().collect();
        all.refused = self.refused.iter().chain(&view.refused).cloned().collect();
        all.touched = self.touched.union(&view.touched).copied().collect();
        Ok((r, all))
    }

    /// The program's calls in one block.
    fn items(&self, call: &mut Call<'_>, b: &Block, r: &mut Round) -> Result<Scan, String> {
        let mut out = Scan::new(self.program);
        for tx in &b.txs {
            if !tx.private {
                if tx.program != Some(self.program) {
                    continue;
                }
                if tx.system {
                    return Err(format!("block {}: transaction {} of the program without a receipt", b.id, tx.hash));
                }
                let account = tx.accounts.iter().find(|(_, p)| *p == self.program).map_or([0; 32], |(a, _)| *a);
                let seen = Seen { program: self.program, account, message: tx.message.clone() };
                if tx.success {
                    out.applied.push(seen);
                } else {
                    out.refused.push(seen);
                }
                continue;
            }
            if !tx.success {
                continue;
            }
            r.private_txs += 1;
            out.touched.extend(tx.accounts.iter().map(|(a, _)| *a));
            // A private burn's note, from its record account.
            for (account, program) in tx.accounts.iter().filter(|(_, p)| *p == self.program) {
                let reply = call("getAccount", &json!([hex(account)]))?;
                r.calls += 1;
                let Some(state) = actor_state(&reply, program)? else { continue };
                if let Ok(BridgeState::Burn(record)) = BridgeState::try_from_slice(&state) {
                    out.applied.push(Seen {
                        program: self.program,
                        account: *account,
                        message: borsh::to_vec(&BridgeMessage::burn(record.config_id, &record.note))
                            .map_err(|e| e.to_string())?,
                    });
                }
            }
        }
        Ok(out)
    }

    pub fn to_json(&self) -> Value {
        let seen = |v: &[Seen]| -> Value {
            v.iter().map(|s| json!({"account": hex(&s.account), "message": hex(&s.message)})).collect()
        };
        json!({
            "v": 1,
            "program": hex(&self.program),
            "next": self.next,
            "lastHash": self.last_hash.map(|h| hex(&h)),
            "applied": seen(&self.applied),
            "refused": seen(&self.refused),
            "touched": self.touched.iter().map(|a| hex(a)).collect::<Vec<_>>(),
        })
    }

    pub fn from_json(v: &Value) -> Result<Self, String> {
        if v["v"] != 1 {
            return Err(format!("not a lez_core scan of version 1: {}", v["v"]));
        }
        let program = id32(v["program"].as_str().ok_or("no program")?)?;
        let seen = |k: &str| -> Result<Vec<Seen>, String> {
            v[k].as_array()
                .ok_or(format!("no {k}"))?
                .iter()
                .map(|s| {
                    Ok(Seen {
                        program,
                        account: id32(s["account"].as_str().ok_or("no account")?)?,
                        message: unhex(s["message"].as_str().ok_or("no message")?)?,
                    })
                })
                .collect()
        };
        Ok(Scan {
            program,
            next: v["next"].as_u64().ok_or("no next")?,
            last_hash: match v["lastHash"].as_str() {
                Some(h) => Some(id32(h)?),
                None => None,
            },
            applied: seen("applied")?,
            refused: seen("refused")?,
            touched: v["touched"]
                .as_array()
                .ok_or("no touched")?
                .iter()
                .map(|a| id32(a.as_str().unwrap_or_default()))
                .collect::<Result<_, _>>()?,
        })
    }
}

/// Blocks `from ..= to` (`to - from < 1024`), oldest first, checked: exactly those ids, each the parent of the next.
pub fn blocks(call: &mut Call<'_>, from: u64, to: u64, r: &mut Round) -> Result<Vec<Block>, String> {
    let n = to - from + 1;
    let reply = call("getBlocks", &json!([(to + 1).to_string(), n.to_string()]))?;
    r.calls += 1;
    let v: Value = serde_json::from_str(&reply)
        .map_err(|e| format!("getBlocks({}, {n}): not JSON ({e}): {}", to + 1, cut(&reply)))?;
    let arr = v.as_array().ok_or_else(|| format!("getBlocks({}, {n}): not a list: {}", to + 1, cut(&reply)))?;
    let mut out = arr.iter().map(parse_block).collect::<Result<Vec<_>, _>>()?;
    out.sort_by_key(|b| b.id);
    let ids: Vec<u64> = out.iter().map(|b| b.id).collect();
    if ids != (from..=to).collect::<Vec<_>>() {
        return Err(format!("getBlocks({}, {n}) answered blocks {ids:?}, not {from}..={to}", to + 1));
    }
    for w in out.windows(2) {
        if w[1].prev != w[0].hash {
            return Err(format!(
                "block {} does not name block {} ({}) as its parent",
                w[1].id,
                w[0].id,
                hex(&w[0].hash)
            ));
        }
    }
    r.blocks_read += n;
    Ok(out)
}

/// One block of `lez_core`'s JSON.
pub fn parse_block(v: &Value) -> Result<Block, String> {
    let id = v["block_id"]
        .as_str()
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| format!("a block without block_id: {}", cut(&v.to_string())))?;
    let txs = v["transactions"].as_array().ok_or_else(|| format!("block {id}: no transactions"))?;
    Ok(Block {
        id,
        hash: id32(v["hash"].as_str().ok_or_else(|| format!("block {id}: no hash"))?)?,
        prev: id32(v["prev_block_hash"].as_str().ok_or_else(|| format!("block {id}: no prev_block_hash"))?)?,
        tier: Tier::parse(v["bedrock_status"].as_str().ok_or_else(|| format!("block {id}: no bedrock_status"))?)?,
        txs: txs.iter().map(|t| parse_tx(id, t)).collect::<Result<_, _>>()?,
    })
}

fn parse_tx(block: u64, t: &Value) -> Result<Tx, String> {
    let hash = t["hash"].as_str().unwrap_or_default().to_string();
    let private = match t["type"].as_str() {
        Some("Public") => false,
        Some("PrivacyPreserving") => true,
        other => return Err(format!("block {block}: transaction {hash} of unknown type {other:?}")),
    };
    // A user transaction's receipt says whether it applied. The block's trailing fee and clock transactions, which
    // LEZ adds itself, have none (lez/common/src/block.rs, `BlockBody::receipts`: "the trailing fee and clock
    // transactions have none"; lez_core gives them `"receipt": null`) and always apply.
    let system = t["receipt"].is_null() && !private;
    let success = if system {
        true
    } else {
        t["receipt"]["success"]
            .as_bool()
            .ok_or_else(|| format!("block {block}: transaction {hash} without receipt.success"))?
    };
    let accounts = t["accounts"]
        .as_array()
        .ok_or_else(|| format!("block {block}: transaction {hash} without accounts"))?
        .iter()
        .map(|a| {
            Ok((
                id32(a["account_id"].as_str().ok_or("an account without account_id")?)?,
                id32(a["program_account_id"].as_str().ok_or("an account without program_account_id")?)?,
            ))
        })
        .collect::<Result<Vec<_>, String>>()?;
    let (program, message) = if private {
        (None, vec![])
    } else {
        (
            Some(id32(
                t["program_account_id"]
                    .as_str()
                    .ok_or_else(|| format!("block {block}: {hash} without program_account_id"))?,
            )?),
            unhex(t["message"].as_str().ok_or_else(|| format!("block {block}: {hash} without message"))?)?,
        )
    };
    Ok(Tx { hash, private, program, accounts, message, success, system })
}

/// `getAccount`/`get_account_public`'s reply: the state of `program`'s actor there, `None` when the account is not
/// there ("") or holds no state of that program.
pub fn actor_state(reply: &str, program: &[u8; 32]) -> Result<Option<Vec<u8>>, String> {
    if reply.trim().is_empty() {
        return Ok(None);
    }
    let v: Value = serde_json::from_str(reply).map_err(|e| format!("an account: not JSON ({e}): {}", cut(reply)))?;
    let states =
        v["actor_states"].as_array().ok_or_else(|| format!("an account without actor_states: {}", cut(reply)))?;
    for s in states {
        if id32(s["program"].as_str().unwrap_or_default()).ok() == Some(*program) {
            return Ok(Some(unhex(s["data"].as_str().unwrap_or_default())?));
        }
    }
    Ok(None)
}

/// A 32-byte id from hex (with or without `0x`) or Base58 (lez_core's account ids).
pub fn id32(s: &str) -> Result<[u8; 32], String> {
    let t = s.trim();
    let h = t.strip_prefix("0x").unwrap_or(t);
    if h.len() == 64 && h.bytes().all(|c| c.is_ascii_hexdigit()) {
        let b = unhex(h)?;
        return Ok(b.try_into().expect("32 bytes"));
    }
    let b = base58(t).ok_or_else(|| format!("not a 32-byte id (hex or Base58): {t:?}"))?;
    b.try_into().map_err(|b: Vec<u8>| format!("not a 32-byte id: {t:?} is {} bytes", b.len()))
}

/// Bitcoin's Base58 alphabet (lez_core's `bytes32ToBase58`).
pub fn base58(s: &str) -> Option<Vec<u8>> {
    const A: &[u8] = b"123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
    let mut out: Vec<u8> = vec![];
    for c in s.bytes() {
        let mut carry = A.iter().position(|&x| x == c)? as u32;
        for b in out.iter_mut().rev() {
            carry += u32::from(*b) * 58;
            *b = (carry & 0xff) as u8;
            carry >>= 8;
        }
        while carry > 0 {
            out.insert(0, (carry & 0xff) as u8);
            carry >>= 8;
        }
    }
    let zeros = s.bytes().take_while(|&c| c == b'1').count();
    let mut v = vec![0; zeros];
    v.extend(out.into_iter().skip_while(|&b| b == 0));
    Some(v)
}

pub fn hex(b: &[u8]) -> String {
    let mut s = String::with_capacity(2 + 2 * b.len());
    s.push_str("0x");
    for x in b {
        s.push_str(&format!("{x:02x}"));
    }
    s
}

pub fn unhex(s: &str) -> Result<Vec<u8>, String> {
    let h = s.trim().trim_start_matches("0x");
    if h.len() % 2 != 0 {
        return Err(format!("odd hex: {}", cut(s)));
    }
    (0..h.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&h[i..i + 2], 16).map_err(|_| format!("not hex: {}", cut(s))))
        .collect()
}

fn cut(s: &str) -> String {
    s.chars().take(300).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;

    fn b58(b: &[u8; 32]) -> String {
        const A: &[u8] = b"123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
        let mut digits: Vec<u8> = vec![];
        for &x in b {
            let mut carry = u32::from(x);
            for d in digits.iter_mut() {
                carry += u32::from(*d) * 256;
                *d = (carry % 58) as u8;
                carry /= 58;
            }
            while carry > 0 {
                digits.push((carry % 58) as u8);
                carry /= 58;
            }
        }
        let zeros = b.iter().take_while(|&&x| x == 0).count();
        let mut s = "1".repeat(zeros);
        s.extend(digits.iter().rev().map(|&d| A[d as usize] as char));
        s
    }

    const P: [u8; 32] = [7; 32];
    const OTHER: [u8; 32] = [9; 32];

    /// A stand-in `lez_core` sequencer: blocks by id, accounts by hex id, every call recorded.
    struct Zone {
        blocks: BTreeMap<u64, Value>,
        accounts: BTreeMap<String, Value>,
        log: Vec<(String, Value)>,
    }

    fn h(id: u64, salt: u8) -> [u8; 32] {
        let mut x = [salt; 32];
        x[..8].copy_from_slice(&id.to_be_bytes());
        x
    }

    impl Zone {
        fn new() -> Self {
            Zone { blocks: BTreeMap::new(), accounts: BTreeMap::new(), log: vec![] }
        }
        fn push(&mut self, txs: Vec<Value>, tier: &str) {
            self.push_salted(txs, tier, 0)
        }
        fn push_salted(&mut self, txs: Vec<Value>, tier: &str, salt: u8) {
            let id = self.blocks.len() as u64 + 1;
            let prev = if id == 1 { [0; 32] } else { id32(self.blocks[&(id - 1)]["hash"].as_str().unwrap()).unwrap() };
            self.blocks.insert(
                id,
                json!({"block_id": id.to_string(), "hash": hex(&h(id, salt)), "prev_block_hash": hex(&prev),
                "timestamp": "0", "bedrock_status": tier, "transactions": txs}),
            );
        }
        fn call(&mut self, method: &str, args: &Value) -> Result<String, String> {
            self.log.push((method.to_string(), args.clone()));
            match method {
                "getLastFinalizedBlockId" => Ok(self.blocks.len().to_string()),
                "getBlocks" => {
                    let before: u64 = args[0].as_str().ok_or("expected string at arg0")?.parse().unwrap();
                    let limit: u64 = args[1].as_str().ok_or("expected string at arg1")?.parse().unwrap();
                    let lo = (before - 1).saturating_sub(limit - 1).max(1);
                    Ok(Value::Array((lo..before).rev().filter_map(|i| self.blocks.get(&i).cloned()).collect())
                        .to_string())
                }
                "getAccount" => {
                    Ok(self.accounts.get(args[0].as_str().unwrap()).map_or(String::new(), |v| v.to_string()))
                }
                m => Err(format!("unexpected {m}")),
            }
        }
    }

    fn public(program: &[u8; 32], message: &[u8], ok: bool) -> Value {
        json!({"type": "Public", "hash": "0xaa", "program_account_id": b58(program),
               "accounts": [{"account_id": b58(&[3; 32]), "program_account_id": b58(program), "signer": true, "nonce": "1"}],
               "message": hex(message), "receipt": {"success": ok}})
    }

    fn round(z: &mut Zone, s: &mut Scan, tier: Tier) -> (Round, Scan) {
        let mut c = |m: &str, a: &Value| z.call(m, a);
        s.round(&mut c, tier).unwrap()
    }

    #[test]
    fn base58_reads_lez_cores_ids() {
        for b in [[0u8; 32], [1; 32], [255; 32], h(5, 3)] {
            assert_eq!(id32(&b58(&b)).unwrap(), b);
        }
        assert_eq!(id32(&hex(&[4; 32])).unwrap(), [4; 32]);
        assert!(id32("0l").is_err());
    }

    #[test]
    fn the_blocks_own_trailing_transactions_without_a_receipt_are_read_and_passed_over() {
        // LEZ's fee and clock transactions close each block with no receipt (lez_core: "receipt": null).
        let system = |program: &[u8; 32]| {
            let mut t = public(program, &[0], true);
            t["receipt"] = Value::Null;
            t
        };
        let mut z = Zone::new();
        z.push(vec![public(&P, &[1], true), system(&OTHER)], "Finalized");
        let mut s = Scan::new(P);
        let (_, all) = round(&mut z, &mut s, Tier::Pending);
        assert_eq!(all.applied.len(), 1);
        assert!(all.refused.is_empty());
        // One of the program's own without a receipt is not a call the scan can place: an error, nothing kept.
        z.push(vec![system(&P)], "Finalized");
        let mut c = |m: &str, a: &Value| z.call(m, a);
        let e = s.round(&mut c, Tier::Pending).unwrap_err();
        assert!(e.contains("of the program without a receipt"), "{e}");
        // A privacy-preserving one without a receipt is malformed.
        let mut private = json!({"type": "PrivacyPreserving", "hash": "0xbb", "accounts": [], "receipt": null});
        assert!(parse_tx(1, &private).unwrap_err().contains("without receipt.success"));
        private["receipt"] = json!({"success": true});
        assert!(parse_tx(1, &private).unwrap().success);
    }

    #[test]
    fn calls_to_the_program_in_order_applied_and_refused_and_each_block_read_once() {
        let mut z = Zone::new();
        z.push(vec![public(&P, b"a", true), public(&OTHER, b"x", true)], "Finalized");
        z.push(vec![public(&P, b"b", false)], "Finalized");
        let mut s = Scan::new(P);
        let (r, all) = round(&mut z, &mut s, Tier::Pending);
        assert_eq!((r.tip, r.blocks_read, r.kept_to), (2, 2, 2));
        assert_eq!(all.applied.iter().map(|c| c.message.clone()).collect::<Vec<_>>(), vec![b"a".to_vec()]);
        assert_eq!(all.applied[0].account, [3; 32]);
        assert_eq!(all.refused.len(), 1);
        // Strings for getBlocks' arguments (lez_core refuses numbers).
        assert!(z.log.iter().filter(|(m, _)| m == "getBlocks").all(|(_, a)| a[0].is_string() && a[1].is_string()));
        z.push(vec![public(&P, b"c", true)], "Pending");
        z.log.clear();
        let (r, all) = round(&mut z, &mut s, Tier::Pending);
        // The last block read is checked again (one block), then only the new one.
        assert_eq!(r.blocks_read, 2);
        assert_eq!(all.applied.len(), 2);
        let asked: Vec<Value> = z.log.iter().filter(|(m, _)| m == "getBlocks").map(|(_, a)| a.clone()).collect();
        assert_eq!(asked, vec![json!(["3", "1"]), json!(["4", "1"])]);
        // Persisted and read back, nothing is read again but the check.
        let back = Scan::from_json(&s.to_json()).unwrap();
        assert_eq!(back, s);
    }

    #[test]
    fn blocks_below_the_tier_are_read_again_until_they_reach_it() {
        let mut z = Zone::new();
        z.push(vec![public(&P, b"a", true)], "Finalized");
        z.push(vec![public(&P, b"b", true)], "Safe");
        let mut s = Scan::new(P);
        let (r, all) = round(&mut z, &mut s, Tier::Finalized);
        assert_eq!((r.kept_to, s.next, all.applied.len(), s.applied.len()), (1, 2, 2, 1));
        z.blocks.get_mut(&2).unwrap()["bedrock_status"] = json!("Finalized");
        let (r, all) = round(&mut z, &mut s, Tier::Finalized);
        assert_eq!((r.kept_to, s.next, all.applied.len(), s.applied.len()), (2, 3, 2, 2));
    }

    #[test]
    fn a_changed_chain_is_read_again_from_block_one() {
        let mut z = Zone::new();
        z.push(vec![public(&P, b"a", true)], "Pending");
        z.push(vec![public(&P, b"b", true)], "Pending");
        let mut s = Scan::new(P);
        round(&mut z, &mut s, Tier::Pending);
        // Block 2 orphaned and replaced.
        z.blocks.remove(&2);
        z.push_salted(vec![public(&P, b"B", true)], "Pending", 1);
        let (r, all) = round(&mut z, &mut s, Tier::Pending);
        assert!(r.rescanned.as_deref().unwrap().contains("block 2 is now"));
        assert_eq!(
            all.applied.iter().map(|c| c.message.clone()).collect::<Vec<_>>(),
            vec![b"a".to_vec(), b"B".to_vec()]
        );
    }

    #[test]
    fn a_private_burn_is_read_from_its_record_and_its_actors_are_touched() {
        use ferrata_lez_bridge_wire::{BurnRecord, Note};
        let note = Note { r: [1; 32], memo: [2; 20], mac: [3; 16], token: [4; 20], amount: [5; 32], c_out: [6; 32] };
        let record = BridgeState::Burn(BurnRecord { config_id: [8; 32], note });
        let burn_acct = [0x42; 32];
        let mut z = Zone::new();
        z.accounts.insert(hex(&burn_acct), json!({"nonce": "0", "actor_states": [{"program": hex(&P), "data": hex(&borsh::to_vec(&record).unwrap())}]}));
        z.push(
            vec![
                json!({"type": "PrivacyPreserving", "hash": "0xbb", "receipt": {"success": true},
                       "accounts": [{"account_id": b58(&burn_acct), "program_account_id": b58(&P)},
                                    {"account_id": b58(&[0x43; 32]), "program_account_id": b58(&OTHER)}]}),
                json!({"type": "PrivacyPreserving", "hash": "0xcc", "receipt": {"success": false},
                       "accounts": [{"account_id": b58(&[0x44; 32]), "program_account_id": b58(&P)}]}),
            ],
            "Finalized",
        );
        let mut s = Scan::new(P);
        let (r, all) = round(&mut z, &mut s, Tier::Pending);
        assert_eq!(r.private_txs, 1);
        assert_eq!(all.applied.len(), 1);
        assert_eq!(all.applied[0].message, borsh::to_vec(&BridgeMessage::burn([8; 32], &note)).unwrap());
        assert!(
            all.touched.contains(&burn_acct) && all.touched.contains(&[0x43; 32]) && !all.touched.contains(&[0x44; 32])
        );
    }

    #[test]
    fn a_missing_block_or_a_broken_chain_fails_the_round() {
        let mut z = Zone::new();
        z.push(vec![], "Pending");
        z.push(vec![], "Pending");
        z.blocks.get_mut(&2).unwrap()["prev_block_hash"] = json!(hex(&[1; 32]));
        let mut s = Scan::new(P);
        let mut c = |m: &str, a: &Value| z.call(m, a);
        assert!(s.round(&mut c, Tier::Pending).unwrap_err().contains("does not name block 1"));
        let mut z = Zone::new();
        let mut c = |m: &str, a: &Value| z.call(m, a);
        // No block at all: the sequencer answered 0, nothing to read.
        let (r, _) = Scan::new(P).round(&mut c, Tier::Pending).unwrap();
        assert_eq!(r.tip, 0);
        let mut c =
            |m: &str, _: &Value| if m == "getLastFinalizedBlockId" { Ok(String::new()) } else { Err("x".into()) };
        assert!(Scan::new(P).round(&mut c, Tier::Pending).unwrap_err().contains("no sequencer"));
    }
}
