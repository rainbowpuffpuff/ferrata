//! A daemon's Ethereum JSON-RPC through Logos Core's own `eth_rpc_module` (`--eth-via eth_rpc_module`; only inside its
//! module, `ferrata_relayer_module` or `ferrata_monitor_module`, which installs the call: natively there is none and the
//! option is refused). The same file is `monitor/src/logos_eth.rs` and `cli/src/logos_eth.rs`.
//!
//! One alloy transport hands every JSON-RPC request the daemon's provider makes (reads, `eth_estimateGas`, and on the
//! plain send path the signed `eth_sendRawTransaction`) to `eth_rpc_module.raw_rpc(chain_id, method, params_json)`, the
//! module's "escape hatch for any standard JSON-RPC method" (logos-co/logos-eth-rpc-module 6965f32,
//! `rust-lib/src/glue.rs` 75-76 and 573-582). The module answers from the endpoint, proxy policy and verified-proxy mode
//! the operator configured for that chain in Logos Core (`set_chain_config`, `patch_chain_endpoint`,
//! `set_verified_proxy_mode`); the daemon names no URL and opens no connection of its own.
//!
//! What the module keeps of a node's own error is its code and message (`RpcError::Rpc { code, message }`, `rpc.rs`
//! 383 and 405: "rpc error CODE: MESSAGE"); the error's `data` (a revert's bytes) is not passed on. A node error whose
//! message says it reverted is handed to alloy with empty revert data (`0x`), so that the daemon still counts it a
//! refusal and not an endpoint failure; which of the vault's errors it was is not known on this path. Any other failure
//! of the module (no configuration for the chain, the endpoint down, a timeout, the verified proxy blocked) is a
//! transport error, which the daemons retry as they retry an endpoint that does not answer.
//!
//! Every request is counted by JSON-RPC method ([`calls`]); the module calls themselves are counted where every call
//! through Logos Core is (`logos_send::call_counts`).

use std::collections::BTreeMap;
use std::sync::Mutex;
use std::task::{Context, Poll};
use std::time::Duration;

use alloy::network::EthereumWallet;
use alloy::providers::{DynProvider, Provider, ProviderBuilder};
use alloy::rpc::client::RpcClient;
use alloy::signers::local::PrivateKeySigner;
use alloy::transports::{TransportError, TransportErrorKind, TransportFut};
use alloy_json_rpc::{ErrorPayload, RequestPacket, Response, ResponsePacket, ResponsePayload, SerializedRequest};
use serde_json::{json, Value};

use crate::logos_send::ModuleCall;

/// Logos Core's Ethereum JSON-RPC module.
pub const ETH_RPC: &str = "eth_rpc_module";

/// How often alloy's own pollers (a pending transaction's receipt) ask: each poll is one module call.
const POLL: Duration = Duration::from_secs(1);

static CALLS: Mutex<BTreeMap<String, u64>> = Mutex::new(BTreeMap::new());

/// The JSON-RPC requests sent through `eth_rpc_module` since the process started, by method.
pub fn calls() -> BTreeMap<String, u64> {
    CALLS.lock().map(|c| c.clone()).unwrap_or_default()
}

/// The transport: one `eth_rpc_module.raw_rpc` call per JSON-RPC request.
#[derive(Clone)]
pub struct EthRpcModule {
    call: ModuleCall,
    chain_id: u64,
    timeout: Duration,
}

impl EthRpcModule {
    pub fn new(call: ModuleCall, chain_id: u64, timeout: Duration) -> Self {
        Self { call, chain_id, timeout }
    }

    /// One request, answered: the module's result, a node's error as the node's JSON-RPC error, or a transport error.
    fn one(&self, req: &SerializedRequest) -> Result<Response, TransportError> {
        let method = req.method().to_string();
        let params = req.params().map(|p| p.get().to_string()).unwrap_or_else(|| "[]".to_string());
        if let Ok(mut c) = CALLS.lock() {
            *c.entry(method.clone()).or_default() += 1;
        }
        let reply = (self.call)(ETH_RPC, "raw_rpc", &json!([self.chain_id, method, params]), self.timeout)
            .map_err(|e| TransportErrorKind::custom_str(&format!("{ETH_RPC}.raw_rpc({method}): {e}")))?;
        Ok(Response { id: req.id().clone(), payload: payload_of(&method, &reply)? })
    }
}

/// What `eth_rpc_module.raw_rpc` answered, as the payload of a JSON-RPC response.
pub fn payload_of(method: &str, reply: &str) -> Result<ResponsePayload, TransportError> {
    let v: Value = serde_json::from_str(reply).map_err(|e| {
        TransportErrorKind::custom_str(&format!("{ETH_RPC}.raw_rpc({method}): a reply that is not JSON ({e}): {reply}"))
    })?;
    if v["ok"].as_bool() == Some(true) {
        let raw = serde_json::value::to_raw_value(&v["result"]).map_err(TransportError::ser_err)?;
        return Ok(ResponsePayload::Success(raw));
    }
    let error = v["error"].as_str().unwrap_or("no detail").to_string();
    match (v["code"].as_str(), node_error(&error)) {
        (Some("rpc"), Some((code, message))) => {
            let data = message
                .to_lowercase()
                .contains("revert")
                .then(|| serde_json::value::to_raw_value(&json!("0x")))
                .transpose()
                .map_err(TransportError::ser_err)?;
            Ok(ResponsePayload::Failure(ErrorPayload { code, message: message.into(), data }))
        }
        (code, _) => Err(TransportErrorKind::custom_str(&format!(
            "{ETH_RPC}.raw_rpc({method}) refused ({}): {error}",
            code.unwrap_or("no code")
        ))),
    }
}

/// A node's own error as `eth_rpc_module` words it: "rpc error CODE: MESSAGE".
fn node_error(text: &str) -> Option<(i64, String)> {
    let rest = text.strip_prefix("rpc error ")?;
    let (code, message) = rest.split_once(": ").unwrap_or((rest, ""));
    Some((code.trim().parse().ok()?, message.to_string()))
}

impl tower::Service<RequestPacket> for EthRpcModule {
    type Response = ResponsePacket;
    type Error = TransportError;
    type Future = TransportFut<'static>;

    fn poll_ready(&mut self, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn call(&mut self, packet: RequestPacket) -> Self::Future {
        let this = self.clone();
        Box::pin(async move {
            // A module call blocks until the module answers (logos-rust-sdk: a blocking queued connection): off the
            // runtime's own threads.
            tokio::task::spawn_blocking(move || match packet {
                RequestPacket::Single(req) => this.one(&req).map(ResponsePacket::Single),
                RequestPacket::Batch(reqs) => {
                    reqs.iter().map(|r| this.one(r)).collect::<Result<Vec<_>, _>>().map(ResponsePacket::Batch)
                }
            })
            .await
            .map_err(|e| TransportErrorKind::custom_str(&format!("{ETH_RPC}: the call's thread failed: {e}")))?
        })
    }
}

/// An RPC client over the module for `chain_id` (the monitor's own fillers go over it). From then on the daemon's
/// lines name this path ([`via`]).
pub fn client(call: ModuleCall, chain_id: u64, timeout: Duration) -> RpcClient {
    let _ = ACTIVE.set(chain_id);
    RpcClient::new(EthRpcModule::new(call, chain_id, timeout), false).with_poll_interval(POLL)
}

static ACTIVE: std::sync::OnceLock<u64> = std::sync::OnceLock::new();

/// The `ethVia` of the daemon's lines: through `eth_rpc_module` once a client over it was made, the daemon's own
/// JSON-RPC client otherwise.
pub fn via() -> Value {
    match ACTIVE.get() {
        Some(chain_id) => json!({ "path": "logos", "module": ETH_RPC, "method": "raw_rpc", "chainId": chain_id }),
        None => json!({ "path": "rpc" }),
    }
}

/// A read-only provider whose every request goes to `eth_rpc_module` for `chain_id`, each call bounded by `timeout`.
pub fn provider(call: ModuleCall, chain_id: u64, timeout: Duration) -> DynProvider {
    ProviderBuilder::new().connect_client(client(call, chain_id, timeout)).erased()
}

/// The same, signing with `signer` here: the signed transaction goes out as `eth_sendRawTransaction` through the module.
pub fn signing_provider(call: ModuleCall, chain_id: u64, signer: PrivateKeySigner, timeout: Duration) -> DynProvider {
    ProviderBuilder::new().wallet(EthereumWallet::from(signer)).connect_client(client(call, chain_id, timeout)).erased()
}

/// The `--eth-via` names: the daemon's own JSON-RPC client of `--eth-rpc`, or Logos Core's module.
pub const VIA: [&str; 2] = ["rpc", ETH_RPC];

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    /// The requests of the one test that records them (the tests run in parallel).
    static SEEN: Mutex<Vec<Value>> = Mutex::new(Vec::new());
    static N: AtomicUsize = AtomicUsize::new(0);

    fn recorded(module: &str, method: &str, args: &Value, t: Duration) -> Result<String, String> {
        SEEN.lock().unwrap().push(args.clone());
        stand_in(module, method, args, t)
    }

    /// A stand-in for Logos Core's call of `eth_rpc_module`, answering as the module does.
    fn stand_in(module: &str, method: &str, args: &Value, _: Duration) -> Result<String, String> {
        assert_eq!((module, method), (ETH_RPC, "raw_rpc"));
        N.fetch_add(1, Ordering::SeqCst);
        let rpc = args[1].as_str().unwrap();
        let params: Value = serde_json::from_str(args[2].as_str().unwrap()).unwrap();
        Ok(match rpc {
            "eth_chainId" => json!({ "ok": true, "result": "0xaa36a7", "route": "direct" }),
            "eth_getBalance" => {
                assert_eq!(params[0], "0x00000000000000000000000000000000000000aa");
                json!({ "ok": true, "result": "0x2a", "route": "direct" })
            }
            "eth_call" => {
                json!({ "ok": false, "code": "rpc", "error": "rpc error 3: execution reverted: custom error 0x1234" })
            }
            "eth_blockNumber" => json!({ "ok": false, "code": "http", "error": "http: connection refused" }),
            _ => json!({ "ok": false, "code": "rpc", "error": "rpc error -32601: the method does not exist" }),
        }
        .to_string())
    }

    #[tokio::test(flavor = "multi_thread")]
    async fn every_request_goes_to_eth_rpc_module_for_the_chain() {
        let p = provider(recorded, 11_155_111, Duration::from_secs(5));
        assert_eq!(p.get_chain_id().await.unwrap(), 11_155_111);
        let who: alloy::primitives::Address = "0x00000000000000000000000000000000000000aa".parse().unwrap();
        assert_eq!(p.get_balance(who).await.unwrap(), alloy::primitives::U256::from(42));
        let seen = SEEN.lock().unwrap().clone();
        assert!(seen.iter().all(|a| a[0] == 11_155_111), "{seen:?}");
        assert!(seen.iter().any(|a| a[1] == "eth_getBalance"), "{seen:?}");
        assert!(calls().get("eth_getBalance").copied().unwrap_or(0) >= 1);
    }

    #[tokio::test(flavor = "multi_thread")]
    async fn a_revert_stays_a_revert_and_a_module_failure_is_a_transport_error() {
        let p = provider(stand_in, 1, Duration::from_secs(5));
        let tx = alloy::rpc::types::TransactionRequest::default();
        let e = p.call(tx).await.unwrap_err();
        let payload = e.as_error_resp().expect("the node's error");
        assert_eq!(payload.code, 3);
        assert!(payload.message.contains("execution reverted"));
        assert_eq!(payload.as_revert_data().map(|b| b.len()), Some(0), "a revert with its data lost");
        let e = p.get_block_number().await.unwrap_err();
        assert!(matches!(e, alloy::transports::RpcError::Transport(_)), "{e:?}");
        let e = p.raw_request::<_, Value>("foo_bar".into(), ()).await.unwrap_err();
        assert_eq!(e.as_error_resp().unwrap().code, -32601);
        assert!(e.as_error_resp().unwrap().as_revert_data().is_none());
    }

    #[test]
    fn the_modules_wording_of_a_node_error_is_read_back() {
        assert_eq!(node_error("rpc error -32000: nonce too low"), Some((-32000, "nonce too low".into())));
        assert_eq!(node_error("rpc error 3: execution reverted: x: y"), Some((3, "execution reverted: x: y".into())));
        assert_eq!(node_error("http: refused"), None);
        assert!(payload_of("m", "not json").is_err());
        assert!(matches!(payload_of("m", r#"{"ok":true,"result":null}"#), Ok(ResponsePayload::Success(_))));
    }
}
