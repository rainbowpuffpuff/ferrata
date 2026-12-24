//! Every call this module makes to something outside itself, counted by target and method (RFP-022 U.1): Logos Core's
//! modules (`lez_core`, `eth_rpc_module`, `tx_sender_module`, `ferrata_relayer_module`, any other module by its name),
//! the module's own LEZ JSON-RPC requests (`LEZ JSON-RPC`: the public reads and the public sends it signs itself), an
//! Ethereum endpoint it reads over plain HTTP(S) (`Ethereum JSON-RPC (direct)`), a Ferrata network's gateway files and
//! faucet, and a chain service (`chain service (seqnet-chain)`). Counted where each call leaves the module (lez.rs
//! `call`, send.rs `module_call` and `call_module`, rpc.rs `Rpc::call`, net.rs `Lez::exchange`, `get`, the faucet,
//! session.rs `Chain::post`), so a call that bypasses the count would have to bypass those functions.
//!
//! `wallet {"method": "calls"}` answers the counts (`report`); `info` carries them too. Nothing secret is counted: a
//! target and a method name, never an argument.

use std::collections::BTreeMap;
use std::sync::Mutex;

use serde_json::{json, Value};

/// LEZ's JSON-RPC, as the module itself requests it (net.rs).
pub(crate) const LEZ_RPC: &str = "LEZ JSON-RPC";
/// A Ferrata test network's gateway (its `/wallet/config.json`) and faucet.
pub(crate) const GATEWAY: &str = "Ferrata network gateway";
/// The chain service (`e2e/seqnet`'s `seqnet-chain`).
pub(crate) const CHAIN_SERVICE: &str = "chain service (seqnet-chain)";

struct Counts {
    since_ms: u128,
    by: BTreeMap<(String, String), u64>,
}

static COUNTS: Mutex<Counts> = Mutex::new(Counts { since_ms: 0, by: BTreeMap::new() });

fn now_ms() -> u128 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0)
}

/// One call of `method` at `target`.
pub(crate) fn count(target: &str, method: &str) {
    let mut c = COUNTS.lock().unwrap_or_else(|p| p.into_inner());
    if c.since_ms == 0 {
        c.since_ms = now_ms();
    }
    *c.by.entry((target.to_string(), method.to_string())).or_insert(0) += 1;
}

/// The counts: `{since_ms, total, targets: {target: {calls, methods: {method: n}}}}`.
pub(crate) fn report() -> Value {
    let c = COUNTS.lock().unwrap_or_else(|p| p.into_inner());
    let mut targets = serde_json::Map::new();
    let mut total = 0u64;
    for ((target, method), n) in &c.by {
        total += n;
        let t = targets.entry(target.clone()).or_insert_with(|| json!({ "calls": 0, "methods": {} }));
        t["calls"] = json!(t["calls"].as_u64().unwrap_or(0) + n);
        t["methods"][method] = json!(n);
    }
    json!({
        "since_ms": c.since_ms,
        "total": total,
        "targets": targets,
        "what": "every call ferrata_bridge_module made outside itself since it was loaded (or since `calls` with reset), by target and method",
    })
}

/// Starts the count again (`wallet {"method": "calls", "params": {"reset": true}}`); the counts before are returned.
pub(crate) fn reset() -> Value {
    let before = report();
    let mut c = COUNTS.lock().unwrap_or_else(|p| p.into_inner());
    c.by.clear();
    c.since_ms = now_ms();
    before
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn calls_are_counted_by_target_and_method() {
        // One count per process, and tests that make calls without taking the lock run beside this one: it looks only at
        // targets no other test names.
        let _s = crate::jobs::tests::serial();
        let (a, b) = ("outcalls test a", "outcalls test b");
        reset();
        count(a, "sync_to_block");
        count(a, "sync_to_block");
        count(a, "getBlock");
        count(b, "getAccount");
        let r = report();
        assert_eq!(r["targets"][a]["methods"], json!({ "sync_to_block": 2, "getBlock": 1 }));
        assert_eq!(r["targets"][a]["calls"], 3);
        assert_eq!(r["targets"][b], json!({ "calls": 1, "methods": { "getAccount": 1 } }));
        let sum: u64 = r["targets"].as_object().unwrap().values().map(|t| t["calls"].as_u64().unwrap()).sum();
        assert_eq!(r["total"], sum);
        let before = reset();
        assert_eq!(before["targets"][a], r["targets"][a]);
        assert!(report()["targets"].get(a).is_none() && report()["targets"].get(b).is_none());
    }
}
