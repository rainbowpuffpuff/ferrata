//! A method-keyed stand-in JSON-RPC transport for the unit tests: every request is recorded and answered by the
//! test's own function of (method, params), so each method's answer is independent of the order in which alloy's
//! fillers, the daemon's reads and its guards issue them. An `Err` answer is a JSON-RPC error.

use std::sync::{Arc, Mutex};
use std::task::{Context, Poll};

use alloy::rpc::client::RpcClient;
use alloy::rpc::json_rpc::{
    ErrorPayload, RequestPacket, Response, ResponsePacket, ResponsePayload, SerializedRequest,
};
use alloy::transports::{TransportError, TransportFut};
use serde_json::Value;

/// A test's answer to one request: a result, or a JSON-RPC error message.
pub type Answer = Result<Value, String>;
type Handler = dyn Fn(&str, &Value) -> Answer + Send + Sync;

#[derive(Clone)]
pub struct StandIn {
    handler: Arc<Handler>,
    calls: Arc<Mutex<Vec<(String, Value)>>>,
}

impl StandIn {
    pub fn new(handler: impl Fn(&str, &Value) -> Answer + Send + Sync + 'static) -> Self {
        Self { handler: Arc::new(handler), calls: Arc::default() }
    }

    pub fn client(&self) -> RpcClient {
        RpcClient::new(self.clone(), true)
    }

    /// The params of every request of `method`, in arrival order.
    pub fn calls_of(&self, method: &str) -> Vec<Value> {
        self.calls.lock().unwrap().iter().filter(|(m, _)| m == method).map(|(_, p)| p.clone()).collect()
    }

    fn answer(&self, request: &SerializedRequest) -> Response {
        let params = request.params().map_or(Value::Null, |p| serde_json::from_str(p.get()).unwrap());
        let method = request.method().to_owned();
        self.calls.lock().unwrap().push((method.clone(), params.clone()));
        let payload = match (self.handler)(&method, &params) {
            Ok(v) => ResponsePayload::Success(serde_json::value::RawValue::from_string(v.to_string()).unwrap()),
            Err(message) => {
                ResponsePayload::Failure(ErrorPayload { code: -32000, message: message.into(), data: None })
            }
        };
        Response { id: request.id().clone(), payload }
    }
}

impl tower::Service<RequestPacket> for StandIn {
    type Response = ResponsePacket;
    type Error = TransportError;
    type Future = TransportFut<'static>;

    fn poll_ready(&mut self, _cx: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn call(&mut self, packet: RequestPacket) -> Self::Future {
        let this = self.clone();
        Box::pin(async move {
            Ok(match packet {
                RequestPacket::Single(r) => ResponsePacket::Single(this.answer(&r)),
                RequestPacket::Batch(rs) => ResponsePacket::Batch(rs.iter().map(|r| this.answer(r)).collect()),
            })
        })
    }
}
