//! Candidate reads against a stand-in JSON-RPC transport (internal review C-2).

use std::collections::VecDeque;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll};

use alloy::primitives::{Address, Uint, B256};
use alloy::providers::{Provider, ProviderBuilder};
use alloy::rpc::client::RpcClient;
use alloy::rpc::json_rpc::{RequestPacket, Response, ResponsePacket, ResponsePayload};
use alloy::sol_types::SolCall;
use alloy::transports::{TransportError, TransportErrorKind, TransportFut};
use serde_json::{json, Value};

use super::*;
use crate::chain::{IFerrataVault, OnChain};

const BLOCK: u64 = 42;
const T0: u64 = 1_000_000;

#[derive(Clone, Debug)]
struct Call {
    method: String,
    params: Value,
}

/// A FIFO stand-in RPC which also records the block tag of every `eth_call`.
#[derive(Clone, Default)]
struct StandInRpc {
    calls: Arc<Mutex<Vec<Call>>>,
    replies: Arc<Mutex<VecDeque<Value>>>,
}

impl StandInRpc {
    fn reply(&self, value: Value) {
        self.replies.lock().unwrap().push_back(value);
    }

    fn calls(&self) -> Vec<Call> {
        self.calls.lock().unwrap().clone()
    }

    fn empty(&self) -> bool {
        self.replies.lock().unwrap().is_empty()
    }
}

impl tower::Service<RequestPacket> for StandInRpc {
    type Response = ResponsePacket;
    type Error = TransportError;
    type Future = TransportFut<'static>;

    fn poll_ready(&mut self, _cx: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn call(&mut self, packet: RequestPacket) -> Self::Future {
        let this = self.clone();
        Box::pin(async move {
            let RequestPacket::Single(request) = packet else { panic!("the monitor does not batch these reads") };
            let params = request.params().map_or(Value::Null, |p| serde_json::from_str(p.get()).unwrap());
            this.calls.lock().unwrap().push(Call { method: request.method().to_owned(), params });
            let reply = this
                .replies
                .lock()
                .unwrap()
                .pop_front()
                .ok_or_else(|| TransportErrorKind::custom_str("no stand-in reply for the monitor's request"))?;
            let raw = serde_json::value::RawValue::from_string(reply.to_string()).unwrap();
            Ok(ResponsePacket::Single(Response { id: request.id().clone(), payload: ResponsePayload::Success(raw) }))
        })
    }
}

fn h(byte: u8) -> H32 {
    H32([byte; 32])
}

fn final_state(state: H32) -> Value {
    json!(format!("0x{}", hex::encode(IFerrataVault::finalStateCall::abi_encode_returns(&B256::from(state.0)))))
}

fn candidate(onchain: Option<OnChain>) -> Value {
    let c = onchain.unwrap_or(OnChain { submitted_at: 0, delta_at_submit: 0, tip_id: 0, tip_hash: H32([0; 32]), t: 0 });
    let r = IFerrataVault::candidatesReturn {
        journalDigest: B256::ZERO,
        tipHash: B256::from(c.tip_hash.0),
        tipId: c.tip_id,
        t: c.t,
        submittedAt: Uint::<48, 1>::from(c.submitted_at),
        deltaAtSubmit: c.delta_at_submit as u32,
        epoch: 0,
        prover: Address::ZERO,
    };
    json!(format!("0x{}", hex::encode(IFerrataVault::candidatesCall::abi_encode_returns(&r))))
}

fn onchain() -> OnChain {
    OnChain { submitted_at: T0, delta_at_submit: 3_600, tip_id: 10, tip_hash: h(3), t: 3 }
}

fn fixture(name: &str) -> (Ctx, StandInRpc, std::path::PathBuf) {
    let rpc = StandInRpc::default();
    let client = RpcClient::new(rpc.clone(), true);
    let provider = ProviderBuilder::new().connect_client(client).erased();
    let parent = h(1);
    let new_state = h(2);
    let c = crate::check::Candidate {
        new_state,
        parent_state: parent,
        burn_root: h(4),
        burn_count: 1,
        imported_leaf_count: 1,
        sunset: false,
        delta_at_submit: 3_600,
        tip_id: 10,
        tip_hash: h(3),
        n: 4,
        t: 3,
        submitted_at: T0,
    };
    let mut store = Store::default();
    store.candidates.insert(
        new_state.to_string(),
        Tracked {
            candidate: c,
            status: Status::Pending,
            verdict: None,
            read: None,
            first_seen_at: T0,
            cancel_tx: None,
            cancelled_at: None,
        },
    );
    let dir = std::env::temp_dir().join(format!("ferrata-monitor-daemon-{}", std::process::id()));
    let log = dir.join(format!("{name}-alerts.jsonl"));
    std::fs::create_dir_all(&dir).unwrap();
    let _ = std::fs::remove_file(&log);
    let cfg = Config {
        vault: Address::with_last_byte(1),
        nodes: Vec::new(),
        state: log.with_extension("state.json"),
        start_block: 0,
        poll: Duration::ZERO,
        command_timeout: Duration::from_secs(30),
        max_polls: None,
        b_lag_grace: 300,
        delta_g: 7_200,
        margin: 120,
        confirmations: 0,
        reorg_margin: 0,
        log_chunk: 1,
        pause_after_cancels: 2,
        stall_pause_after: 0,
        dry_run: true,
        channel_id: None,
        chain_id: 1,
    };
    let ctx = Ctx {
        cfg,
        chain: Chain {
            p: provider,
            vault: Address::with_last_byte(1),
            me: None,
            chain_id: 1,
            tx_timeout: Duration::ZERO,
            logos: None,
        },
        alerts: Alerts { log: Some(log.clone()), ..Alerts::default() },
        store,
        policy: Policy { rule: Rule::B, turn_seconds: 0, b_lag_grace: 300, delta_g: 7_200, margin: 120 },
        revoke_window: 0,
        is_watcher: false,
        is_freeze: false,
        deployment: None,
    };
    (ctx, rpc, log)
}

fn pass_reply(rpc: &StandInRpc, onchain: Option<OnChain>) {
    rpc.reply(final_state(h(1)));
    rpc.reply(candidate(onchain));
}

fn status(ctx: &Ctx) -> Status {
    ctx.store.candidates[&h(2).to_string()].status.clone()
}

fn assert_pinning(rpc: &StandInRpc, blocks: &[u64]) {
    let calls = rpc.calls();
    assert_eq!(calls.len(), blocks.len() * 2, "one finalState and one candidates read per pass");
    for (pair, block) in calls.chunks_exact(2).zip(blocks) {
        assert!(pair.iter().all(|c| c.method == "eth_call"));
        assert_eq!(pair[0].params[1], json!(format!("0x{block:x}")), "finalState must be pinned");
        assert_eq!(pair[1].params[1], json!(format!("0x{block:x}")), "candidates must use finalState's block");
    }
}

#[tokio::test]
async fn a_single_lagging_read_does_not_mark_gone() {
    let (mut ctx, rpc, _) = fixture("single-lag");
    pass_reply(&rpc, None);
    ctx.check_pending(&[], T0 + 1, BLOCK).await.unwrap();
    assert_eq!(status(&ctx), Status::Pending, "one absent answer is not a final state");
    assert_pinning(&rpc, &[BLOCK]);
    assert!(rpc.empty());
}

#[tokio::test]
async fn contradictory_reads_at_the_pinned_block_alert() {
    let (mut ctx, rpc, log) = fixture("disagreement");
    pass_reply(&rpc, None);
    pass_reply(&rpc, Some(onchain()));
    ctx.check_pending(&[], T0 + 1, BLOCK).await.unwrap();
    ctx.check_pending(&[], T0 + 2, BLOCK).await.unwrap();
    assert_eq!(status(&ctx), Status::Pending);
    assert_pinning(&rpc, &[BLOCK, BLOCK]);
    let alerts = std::fs::read_to_string(log).unwrap();
    let finding = alerts.lines().find(|line| line.contains("rpc-read-disagreement")).expect("disagreement alert");
    assert!(finding.contains("\"block\":42") && finding.contains("\"previous\"") && finding.contains("\"current\""));
}

#[tokio::test]
async fn a_truly_gone_candidate_is_confirmed_and_rechecked_until_the_deadline() {
    let (mut ctx, rpc, _) = fixture("confirmed-gone");
    for (i, block) in [BLOCK, BLOCK + 1, BLOCK + 2].into_iter().enumerate() {
        pass_reply(&rpc, None);
        ctx.check_pending(&[], T0 + i as u64, block).await.unwrap();
        assert_eq!(status(&ctx), if i == 2 { Status::Gone } else { Status::Pending }, "pass {}", i + 1);
    }
    assert_pinning(&rpc, &[BLOCK, BLOCK + 1, BLOCK + 2]);

    // Gone is not the end of the checks: an RPC that recovers within the challenge window revives it at once.
    pass_reply(&rpc, Some(onchain()));
    ctx.check_pending(&[], T0 + 3, BLOCK + 2).await.unwrap();
    assert_eq!(status(&ctx), Status::Pending);
    assert_pinning(&rpc, &[BLOCK, BLOCK + 1, BLOCK + 2, BLOCK + 2]);
}

fn lines_in(path: &std::path::Path) -> usize {
    std::fs::read_to_string(path).map_or(0, |s| s.lines().count())
}

/// A second reviewer's M-2: a pager that fails once must not lose the fact for good. The alert stays undelivered (in
/// the state file too), is tried again only once its pause has passed, is delivered once when the pager recovers, and
/// is never sent again after that, also when the same fact is raised again.
#[tokio::test]
async fn a_failed_alert_delivery_is_kept_retried_and_delivered_once() {
    let (mut ctx, _rpc, log) = fixture("undelivered-cmd");
    let dir = log.with_extension("cmd");
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let (tries, ok, got) = (dir.join("tries"), dir.join("ok"), dir.join("got"));
    ctx.alerts.cmd = Some(format!(
        "echo try >> {}; [ -e {} ] && cat >> {}",
        tries.display(),
        ok.display(),
        got.display()
    ));
    ctx.alerts.cmd_level = Some(Level::Warn);
    ctx.alert_once("would-cancel:x".into(), Level::Critical, "would-cancel", T0, json!({ "newState": "x" }));
    assert_eq!(lines_in(&tries), 1, "tried at once");
    assert!(!got.exists());
    let u = ctx.store.undelivered.get("would-cancel:x").expect("kept as undelivered").clone();
    assert!(u.cmd && !u.log && u.attempts == 1, "{u:?}");
    assert_eq!(lines_in(&log), 1, "the log took it at once");

    ctx.alert_once("would-cancel:x".into(), Level::Critical, "would-cancel", T0, json!({ "newState": "x" }));
    assert_eq!(lines_in(&tries), 1, "the same fact again is not a new alert");
    ctx.deliver_due(u.next_at - 1);
    assert_eq!(lines_in(&tries), 1, "not tried again before its pause has passed");

    ctx.save().unwrap();
    let (stored, _) = Store::load_or_new(&ctx.cfg.state, &ctx.store.vault, 0).unwrap();
    assert_eq!(stored.undelivered.get("would-cancel:x"), Some(&u), "a restart keeps it");

    std::fs::write(&ok, "").unwrap();
    ctx.deliver_due(u.next_at);
    assert_eq!(lines_in(&tries), 2);
    assert!(std::fs::read_to_string(&got).unwrap().contains("\"kind\":\"would-cancel\""), "delivered on retry");
    assert!(ctx.store.undelivered.is_empty());
    ctx.deliver_due(u.next_at + 100_000);
    ctx.alert_once("would-cancel:x".into(), Level::Critical, "would-cancel", T0, json!({ "newState": "x" }));
    assert_eq!(lines_in(&tries), 2, "delivered once, never again");
    assert_eq!(lines_in(&log), 1, "and logged once");
}

/// M-2: an alert-log write that fails is retried like a command that fails, and the line is written once.
#[tokio::test]
async fn a_failed_alert_log_write_is_retried() {
    let (mut ctx, _rpc, log) = fixture("undelivered-log");
    let missing = log.with_extension("missing");
    let _ = std::fs::remove_dir_all(&missing);
    let late_log = missing.join("alerts.jsonl");
    ctx.alerts.log = Some(late_log.clone());
    ctx.alert_once("blind:x".into(), Level::Critical, "blind", T0, json!({ "newState": "x" }));
    let u = ctx.store.undelivered.get("blind:x").expect("kept as undelivered").clone();
    assert!(u.log && !u.cmd && u.attempts == 1, "{u:?}");
    std::fs::create_dir_all(&missing).unwrap();
    ctx.deliver_due(u.next_at);
    assert!(ctx.store.undelivered.is_empty());
    ctx.deliver_due(u.next_at + 100_000);
    assert_eq!(lines_in(&late_log), 1);
    let _ = std::fs::remove_dir_all(&missing);
}

#[test]
fn redelivery_pauses_grow_and_stop_at_ten_minutes() {
    assert_eq!((1..=8).map(redelivery_pause).collect::<Vec<_>>(), vec![15, 30, 60, 120, 240, 480, 600, 600]);
}
