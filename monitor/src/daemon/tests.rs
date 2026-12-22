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
    let c = onchain.unwrap_or(OnChain {
        submitted_at: 0,
        delta_at_submit: 0,
        tip_id: 0,
        tip_hash: H32([0; 32]),
        t: 0,
        journal_digest: H32([0; 32]),
        prover: Default::default(),
    });
    let r = IFerrataVault::candidatesReturn {
        journalDigest: B256::from(c.journal_digest.0),
        tipHash: B256::from(c.tip_hash.0),
        tipId: c.tip_id,
        t: c.t,
        submittedAt: Uint::<48, 1>::from(c.submitted_at),
        deltaAtSubmit: c.delta_at_submit as u32,
        epoch: 0,
        prover: c.prover.0,
    };
    json!(format!("0x{}", hex::encode(IFerrataVault::candidatesCall::abi_encode_returns(&r))))
}

fn onchain() -> OnChain {
    OnChain {
        submitted_at: T0,
        delta_at_submit: 3_600,
        tip_id: 10,
        tip_hash: h(3),
        t: 3,
        journal_digest: H32([0; 32]),
        prover: Default::default(),
    }
}

fn fixture(name: &str) -> (Ctx, StandInRpc, std::path::PathBuf) {
    let rpc = StandInRpc::default();
    let client = RpcClient::new(rpc.clone(), true);
    let (ctx, log) = ctx_over(name, ProviderBuilder::new().connect_client(client).erased());
    (ctx, rpc, log)
}

/// The test daemon over `provider`: one pending candidate (h(2) on h(1)), no nodes, a dry run, alerts to a log.
fn ctx_over(name: &str, provider: alloy::providers::DynProvider) -> (Ctx, std::path::PathBuf) {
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
            submitted_log: None,
            first_seen_at: T0,
            cancel_tx: None,
            cancelled_at: None,
            cancelled_block: None,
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
        founding: None,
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
            max_fee_per_gas: crate::chain::DEFAULT_MAX_FEE_PER_GAS,
            wallet: None,
        },
        alerts: Alerts { log: Some(log.clone()), ..Alerts::default() },
        store,
        policy: Policy { rule: Rule::B, turn_seconds: 0, b_lag_grace: 300, delta_g: 7_200, margin: 120 },
        revoke_window: 0,
        is_watcher: false,
        is_freeze: false,
        deployment: None,
        journal: Journal::Off,
        head: 0,
    };
    (ctx, log)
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
    ctx.alerts.cmd =
        Some(format!("echo try >> {}; [ -e {} ] && cat >> {}", tries.display(), ok.display(), got.display()));
    ctx.alerts.cmd_level = Some(Level::Warn);
    ctx.alert_once("would-cancel:x".into(), Level::Critical, "would-cancel", T0, json!({ "newState": "x" }));
    assert_eq!(lines_in(&log), 1, "the log took it at once");
    assert_eq!(lines_in(&tries), 0, "the alert command runs after the poll's decisions");
    const WALL: u64 = 2_000_000_000;
    ctx.deliver_due(WALL, Duration::from_secs(30));
    assert_eq!(lines_in(&tries), 1, "tried once the poll is done");
    assert!(!got.exists());
    let u = ctx.store.undelivered.get("would-cancel:x").expect("kept as undelivered").clone();
    assert!(u.cmd && !u.log && u.attempts == 1 && u.next_at == WALL + 15, "{u:?}");

    ctx.alert_once("would-cancel:x".into(), Level::Critical, "would-cancel", T0, json!({ "newState": "x" }));
    assert_eq!(lines_in(&tries), 1, "the same fact again is not a new alert");
    ctx.deliver_due(u.next_at - 1, Duration::from_secs(30));
    assert_eq!(lines_in(&tries), 1, "not tried again before its pause has passed");

    ctx.save().unwrap();
    let (stored, _) = Store::load_or_new(&ctx.cfg.state, &ctx.store.vault, 0).unwrap();
    assert_eq!(stored.undelivered.get("would-cancel:x"), Some(&u), "a restart keeps it");

    std::fs::write(&ok, "").unwrap();
    ctx.deliver_due(u.next_at, Duration::from_secs(30));
    assert_eq!(lines_in(&tries), 2);
    assert!(std::fs::read_to_string(&got).unwrap().contains("\"kind\":\"would-cancel\""), "delivered on retry");
    assert!(ctx.store.undelivered.is_empty());
    ctx.deliver_due(u.next_at + 100_000, Duration::from_secs(30));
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
    assert!(ctx.store.undelivered.get("blind:x").expect("kept as undelivered").log);
    ctx.deliver_due(2_000_000_000, Duration::from_secs(30));
    let u = ctx.store.undelivered.get("blind:x").expect("still undelivered").clone();
    assert!(u.log && !u.cmd && u.attempts == 1, "{u:?}");
    std::fs::create_dir_all(&missing).unwrap();
    ctx.deliver_due(u.next_at, Duration::from_secs(30));
    assert!(ctx.store.undelivered.is_empty());
    ctx.deliver_due(u.next_at + 100_000, Duration::from_secs(30));
    assert_eq!(lines_in(&late_log), 1);
    let _ = std::fs::remove_dir_all(&missing);
}

#[test]
fn redelivery_pauses_grow_and_stop_at_ten_minutes() {
    assert_eq!((1..=8).map(redelivery_pause).collect::<Vec<_>>(), vec![15, 30, 60, 120, 240, 480, 600, 600]);
}

/// A block as eth_getBlockByNumber answers it (the monitor reads the head's number and time).
fn block(number: u64, timestamp: u64) -> Value {
    let word = |n: u64| format!("0x{n:064x}");
    json!({
        "hash": word(number + 1), "parentHash": word(number), "sha3Uncles": word(0),
        "miner": "0x0000000000000000000000000000000000000000", "stateRoot": word(0), "transactionsRoot": word(0),
        "receiptsRoot": word(0), "logsBloom": format!("0x{}", "00".repeat(256)), "difficulty": "0x0",
        "number": format!("0x{number:x}"), "gasLimit": "0x1c9c380", "gasUsed": "0x0",
        "timestamp": format!("0x{timestamp:x}"), "extraData": "0x", "mixHash": word(0), "nonce": "0x0000000000000000",
        "baseFeePerGas": "0x7", "uncles": [], "transactions": [], "size": "0x200"
    })
}

fn hex_u64(v: &Value) -> u64 {
    u64::from_str_radix(v.as_str().unwrap().trim_start_matches("0x"), 16).unwrap()
}

/// The vault behind a method-keyed stand-in at head `head`: `logs(from, to)` answers eth_getLogs, finalState is h(1)
/// and the candidate at h(2) is pending on it.
fn vault_rpc(head: u64, logs: impl Fn(u64, u64) -> Vec<Value> + Send + Sync + 'static) -> crate::stand_in::StandIn {
    crate::stand_in::StandIn::new(move |method, params| match method {
        "eth_getBlockByNumber" => Ok(block(head, T0 + 10)),
        "eth_getLogs" => Ok(json!(logs(hex_u64(&params[0]["fromBlock"]), hex_u64(&params[0]["toBlock"])))),
        "eth_call" => {
            let input = params[0].get("input").or_else(|| params[0].get("data")).and_then(Value::as_str).unwrap_or("");
            let selector = |s: [u8; 4]| format!("0x{}", hex::encode(s));
            if input.starts_with(&selector(IFerrataVault::finalStateCall::SELECTOR)) {
                Ok(final_state(h(1)))
            } else if input.starts_with(&selector(IFerrataVault::candidatesCall::SELECTOR)) {
                Ok(candidate(Some(onchain())))
            } else {
                Err(format!("the stand-in vault has no answer for {input}"))
            }
        }
        other => Err(format!("the stand-in has no answer for {other}")),
    })
}

/// A second reviewer's M-4: per-command deadlines added up inside a poll (each node read, then each new alert's
/// command, one after the other), so hung adapters and a hung pager could push a cancellation past its deadline.
/// Now the nodes are read at once (the poll waits for the slowest, not their sum), alerts are paged only after the
/// poll's decisions, and paging gets one command deadline in all, the most critical alert first.
#[tokio::test]
async fn a_poll_waits_for_its_slowest_node_and_pages_after_its_decisions_within_one_deadline() {
    let rpc = vault_rpc(100, |_, _| Vec::new());
    let (mut ctx, _log) = ctx_over("poll-deadline", ProviderBuilder::new().connect_client(rpc.client()).erased());
    let timeout = Duration::from_millis(1500);
    ctx.cfg.command_timeout = timeout;
    ctx.cfg.nodes = vec!["cmd:sleep 30".parse().unwrap(), "cmd:sleep 31".parse().unwrap()];
    ctx.alerts.cmd = Some("cat > /dev/null; sleep 30".into());
    ctx.alerts.cmd_level = Some(Level::Warn);
    ctx.alerts.cmd_timeout = timeout;
    ctx.store.next_block = 100;

    let started = std::time::Instant::now();
    ctx.poll().await.unwrap();
    let polled = started.elapsed();
    assert!(polled >= timeout && polled < Duration::from_millis(2600), "the poll took {polled:?}");
    let raised: Vec<&String> = ctx.store.undelivered.keys().collect();
    assert_eq!(raised.len(), 3, "two node-unreadable and the blind candidate, none paged yet: {raised:?}");
    assert!(ctx.store.undelivered.values().all(|u| u.attempts == 0 && u.cmd));

    let started = std::time::Instant::now();
    ctx.deliver_due(2_000_000_000, ctx.alerts.cmd_timeout);
    let paged = started.elapsed();
    assert!(paged < Duration::from_millis(2600), "paging took {paged:?}, more than one command deadline");
    let attempts = |prefix: &str| -> Vec<u32> {
        ctx.store.undelivered.iter().filter(|(k, _)| k.starts_with(prefix)).map(|(_, u)| u.attempts).collect()
    };
    assert_eq!(attempts("blind:"), vec![1], "the critical alert is paged first");
    assert_eq!(attempts("node-unreadable:"), vec![0, 0], "the rest wait for the next poll");
}

/// A second review of the fixes: an entry from a state file written before submissions' positions were kept, which this
/// monitor cancelled, must not take a resubmission of the same seal (D11) for the submission it had: tracked again,
/// with the resubmission alert; a pending entry without a position only gets its position from a read.
#[tokio::test]
async fn a_resubmission_after_an_upgrade_is_tracked_again() {
    let (mut ctx, _rpc, log) = fixture("resubmitted-after-upgrade");
    let k = h(5).to_string();
    ctx.apply_all(vec![submission(h(5), 3, 95, 0)], T0);
    {
        let t = ctx.store.candidates.get_mut(&k).unwrap();
        t.status = Status::CancelledByUs;
        t.cancel_tx = Some(format!("{:#x}", B256::repeat_byte(96)));
        t.submitted_log = None;
    }
    ctx.apply_all(vec![cancellation(h(5), 96, 0), submission(h(5), 3, 120, 0)], T0 + 12);
    let t = &ctx.store.candidates[&k];
    assert_eq!((t.status.clone(), t.submitted_log), (Status::Pending, Some((120, 0))), "the resubmission was ignored");
    let alerts = std::fs::read_to_string(log).unwrap_or_default();
    assert!(alerts.contains("candidate-resubmitted"), "no resubmission alert: {alerts}");

    let k6 = h(6).to_string();
    ctx.apply_all(vec![submission(h(6), 3, 130, 0)], T0 + 24);
    ctx.store.candidates.get_mut(&k6).unwrap().submitted_log = None;
    ctx.store.candidates.get_mut(&k6).unwrap().first_seen_at = T0;
    ctx.apply_all(vec![submission(h(6), 3, 130, 0)], T0 + 36);
    let t = &ctx.store.candidates[&k6];
    assert_eq!((t.submitted_log, t.first_seen_at), (Some((130, 0)), T0), "a pending entry was reset by a read");
}

/// An independent review's M-2: of two tracked candidates the one whose challenge window ends first is read and
/// decided first, whatever the order of their keys.
#[tokio::test]
async fn the_candidate_whose_window_ends_first_is_decided_first() {
    let (mut ctx, rpc, _log) = fixture("deadline-order");
    let late_key = h(2).to_string(); // the fixture's candidate, submitted at T0
    let mut early = ctx.store.candidates[&late_key].clone();
    early.candidate.new_state = h(9);
    early.candidate.submitted_at = T0 - 3_000; // its window ends 3,000 s earlier
    ctx.store.candidates.insert(h(9).to_string(), early);
    rpc.reply(final_state(h(1)));
    rpc.reply(candidate(None));
    rpc.reply(candidate(None));
    ctx.check_pending(&[], T0 + 1, BLOCK).await.unwrap();
    let calls = rpc.calls();
    let first_read = calls[1].params[0]["data"].as_str().or_else(|| calls[1].params[0]["input"].as_str()).unwrap().to_owned();
    assert!(first_read.contains(&hex::encode([9u8; 32])), "the later window was read first: {first_read}");
}

/// A second review of the fixes (its H-1): a candidate this monitor cancelled is read again from its cancellation's
/// block on; when the vault holds it again (a reorganisation took the cancellation away) it is decided again at once,
/// with a critical alert; while the cancellation holds, it stays cancelled.
#[tokio::test]
async fn a_cancellation_taken_away_by_a_reorg_is_seen_and_the_candidate_decided_again() {
    let (mut ctx, rpc, log) = fixture("cancellation-undone");
    let k = h(2).to_string();
    {
        let t = ctx.store.candidates.get_mut(&k).unwrap();
        t.status = Status::CancelledByUs;
        t.cancel_tx = Some("0xc0ffee".into());
        t.cancelled_block = Some(BLOCK);
    }
    ctx.check_pending(&[], T0 + 1, BLOCK - 1).await.unwrap();
    assert!(rpc.calls().is_empty(), "read before its own cancellation's block");
    pass_reply(&rpc, None);
    ctx.check_pending(&[], T0 + 2, BLOCK).await.unwrap();
    assert_eq!(status(&ctx), Status::CancelledByUs, "the cancellation holds");
    pass_reply(&rpc, Some(onchain()));
    ctx.check_pending(&[], T0 + 3, BLOCK + 1).await.unwrap();
    assert_eq!(status(&ctx), Status::Pending, "the candidate is back and must be decided again");
    assert_pinning(&rpc, &[BLOCK, BLOCK + 1]);
    let alerts = std::fs::read_to_string(log).unwrap_or_default();
    assert!(alerts.contains("cancellation-undone"), "{alerts}");
}

/// A second review of the fixes: a critical alert owed to the alert command is in the state file at once, not only at
/// the poll's save (a crash in between lost it); a warning waits for that save.
#[tokio::test]
async fn a_critical_alert_is_saved_at_once() {
    let (mut ctx, _rpc, _log) = fixture("critical-saved");
    ctx.alerts.cmd = Some("true".into());
    ctx.alerts.cmd_level = Some(Level::Info);
    let _ = std::fs::remove_file(&ctx.cfg.state);
    ctx.raise(None, Level::Warn, "node-unreadable", T0, json!({}));
    assert!(!ctx.cfg.state.exists(), "a warning is saved with the poll");
    ctx.raise(None, Level::Critical, "cancelled", T0, json!({ "newState": "x" }));
    let saved = std::fs::read_to_string(&ctx.cfg.state).expect("the critical alert's save");
    assert!(saved.contains("cancelled#") && saved.contains("node-unreadable#"), "{saved}");
}

fn submission(new_state: H32, tip: u8, block: u64, log_index: u64) -> VaultEvent {
    VaultEvent::Submitted {
        candidate: crate::check::Candidate {
            new_state,
            parent_state: h(1),
            burn_root: h(4),
            burn_count: 1,
            imported_leaf_count: 1,
            sunset: false,
            delta_at_submit: 3_600,
            tip_id: 10,
            tip_hash: h(tip),
            n: 4,
            t: 3,
            submitted_at: 0,
        },
        block,
        log_index,
    }
}

fn cancellation(new_state: H32, block: u64, log_index: u64) -> VaultEvent {
    VaultEvent::Cancelled { new_state, block, tx: Some(B256::repeat_byte(block as u8)), log_index }
}

/// The CandidateSubmitted log of `submission(new_state, 3, block, log_index)`, as eth_getLogs answers it.
fn submitted_log(new_state: H32, block: u64, log_index: u64) -> Value {
    use alloy::sol_types::SolEvent as _;
    let e = IFerrataVault::CandidateSubmitted {
        newState: B256::from(new_state.0),
        parentState: B256::from(h(1).0),
        burnRoot: B256::from(h(4).0),
        burnCount: 1,
        importedLeafCount: 1,
        sunset: false,
        deltaAtSubmit: alloy::primitives::U256::from(3_600),
        tipId: 10,
        tipHash: B256::from(h(3).0),
        n: 4,
        t: 3,
    };
    let data = e.encode_log_data();
    json!({
        "address": Address::with_last_byte(1), "topics": data.topics(),
        "data": format!("0x{}", hex::encode(&data.data)), "blockNumber": format!("0x{block:x}"),
        "blockHash": B256::repeat_byte(0xbb), "transactionHash": B256::repeat_byte(0xcc), "transactionIndex": "0x0",
        "logIndex": format!("0x{log_index:x}"), "removed": false
    })
}

/// A second reviewer's M-1 on C-2: one eth_getLogs answer that left a submission out (a lagging or load-balanced RPC)
/// moved the cursor past it for good, and the forged candidate was never looked at. Each poll now reads the last
/// --reorg-margin blocks again, so the next poll finds it.
#[tokio::test]
async fn a_submission_one_log_answer_left_out_is_found_at_the_next_poll() {
    use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};
    let answers = std::sync::Arc::new(AtomicUsize::new(0));
    let n = answers.clone();
    let rpc = vault_rpc(100, move |from, to| {
        // The first answer leaves out the submission in block 95; later answers have it.
        if n.fetch_add(1, SeqCst) == 0 || !(from..=to).contains(&95) {
            Vec::new()
        } else {
            vec![submitted_log(h(5), 95, 0)]
        }
    });
    let (mut ctx, _log) = ctx_over("log-window", ProviderBuilder::new().connect_client(rpc.client()).erased());
    ctx.store.candidates.clear();
    ctx.store.next_block = 90;
    ctx.cfg.reorg_margin = 10;
    ctx.cfg.log_chunk = 1_000;
    ctx.poll().await.unwrap();
    assert!(ctx.store.candidates.is_empty(), "the first answer had no submission");
    assert_eq!(ctx.store.next_block, 101);
    ctx.poll().await.unwrap();
    let t = ctx.store.candidates.get(&h(5).to_string()).expect("the left-out submission is found at the next poll");
    assert_eq!((t.status.clone(), t.submitted_log), (Status::Pending, Some((95, 0))));
    let ranges: Vec<(u64, u64)> =
        rpc.calls_of("eth_getLogs").iter().map(|p| (hex_u64(&p[0]["fromBlock"]), hex_u64(&p[0]["toBlock"]))).collect();
    assert_eq!(ranges, vec![(80, 100), (91, 100)], "each poll reads the last --reorg-margin blocks again");
}

/// M-1: what the window reads again is applied once. A submission read again does not reset the candidate's state
/// (here: cancelled by this monitor); a cancellation from before a resubmission, read again, does not end the later
/// submission; an earlier submission of the state, read again with it, does not replace the tracked one.
#[tokio::test]
async fn an_event_read_again_does_not_reset_or_end_a_later_submission() {
    let (mut ctx, _rpc, _log) = fixture("events-again");
    let k = h(5).to_string();
    ctx.apply_all(vec![submission(h(5), 3, 95, 0)], T0);
    assert_eq!(ctx.store.candidates[&k].status, Status::Pending);
    {
        let t = ctx.store.candidates.get_mut(&k).unwrap();
        t.status = Status::CancelledByUs;
        t.cancel_tx = Some("0xabc".into());
    }
    // The window reads blocks 90..=100 again: an earlier submission of the state (another tip), its cancellation,
    // and the tracked submission.
    ctx.apply_all(vec![submission(h(5), 7, 90, 0), cancellation(h(5), 91, 0), submission(h(5), 3, 95, 0)], T0 + 12);
    let t = &ctx.store.candidates[&k];
    assert_eq!(
        (t.status.clone(), t.cancel_tx.as_deref()),
        (Status::CancelledByUs, Some("0xabc")),
        "reset by a re-read"
    );
    assert_eq!(t.candidate.tip_hash, h(3), "replaced by the earlier submission read again");

    ctx.store.candidates.get_mut(&k).unwrap().status = Status::Pending;
    ctx.apply_all(vec![cancellation(h(5), 91, 0), cancellation(h(5), 95, 0)], T0 + 24);
    assert_eq!(ctx.store.candidates[&k].status, Status::Pending, "ended by cancellations from before it");
    ctx.apply_all(vec![cancellation(h(5), 96, 2)], T0 + 36);
    assert_eq!(ctx.store.candidates[&k].status, Status::Gone, "a cancellation after it ends it");
    // A later submission of the state (after that cancellation) is a new candidate.
    ctx.apply_all(vec![submission(h(5), 8, 97, 0)], T0 + 48);
    let t = &ctx.store.candidates[&k];
    assert_eq!((t.status.clone(), t.candidate.tip_hash, t.submitted_log), (Status::Pending, h(8), Some((97, 0))));
}

/// A node view whose final block at the fixture's tip id (10) has another hash: every candidate on that tip is wrong.
fn conflicting_view() -> NodeView {
    NodeView {
        node: "own".into(),
        final_height: 20,
        final_blocks: std::iter::once((10, h(0xee))).collect(),
        key_sets: Vec::new(),
        states: Default::default(),
        attestations: Vec::new(),
    }
}

/// What the stand-in chain below holds: every raw transaction broadcast, and whether its blocks are mined.
#[derive(Default)]
struct Mempool {
    /// (hash, nonce, maxFeePerGas, maxPriorityFeePerGas, input) of every eth_sendRawTransaction the node accepted.
    sent: Vec<(B256, u64, u128, u128, String)>,
    /// The node's answer to eth_getTransactionByHash for each accepted transaction.
    known: std::collections::BTreeMap<B256, Value>,
    /// Hashes mined, each in its own block from 50 on, and the account's mined transaction count.
    mined: Vec<B256>,
    /// Transactions of the same key mined elsewhere (they take nonces, none of the monitor's).
    foreign: u64,
    /// The next `fail` sends answer with an error (`fail_with`, else a reset connection); `accept_failed`: the node took
    /// them all the same (a lost answer).
    fail: usize,
    fail_with: Option<String>,
    accept_failed: bool,
    /// Every eth_sendRawTransaction, accepted or not: (hash, nonce).
    attempts: Vec<(B256, u64)>,
    /// eth_getTransactionReceipt answers with an error.
    receipts_fail: bool,
    /// eth_getTransactionByHash answers with an error.
    lookups_fail: bool,
    /// The monitor's account (the signer of every raw transaction here).
    from: Address,
    /// The monitor's state file: at every eth_sendRawTransaction, whether it already holds the transaction's hash.
    state: Option<std::path::PathBuf>,
    kept_before_send: Vec<bool>,
    /// checkpoints(i).revoked, and checkpointsFrozenUntil, as the vault answers them.
    revoked: bool,
    frozen_until: u64,
}

fn receipt_json(hash: B256, block: u64, status: bool) -> Value {
    json!({
        "transactionHash": hash, "transactionIndex": "0x0", "blockHash": B256::repeat_byte(block as u8),
        "blockNumber": format!("0x{block:x}"), "from": Address::with_last_byte(0xaa), "to": Address::with_last_byte(1),
        "cumulativeGasUsed": "0x5208", "gasUsed": "0x5208", "effectiveGasPrice": "0x3b9aca00",
        "contractAddress": null, "logs": [], "logsBloom": format!("0x{}", "00".repeat(256)),
        "status": if status { "0x1" } else { "0x0" }, "type": "0x2"
    })
}

/// A vault and a chain behind a method-keyed stand-in: candidates h(2) and h(9) pending on h(1), every vault call
/// simulates, and raw transactions go into `pool`, mined only when the test says so.
fn sending_rpc(pool: Arc<Mutex<Mempool>>) -> crate::stand_in::StandIn {
    use alloy::consensus::{Transaction as _, TxEnvelope};
    use alloy::eips::eip2718::Decodable2718 as _;
    crate::stand_in::StandIn::new(move |method, params| {
        let mut pool = pool.lock().unwrap();
        match method {
            "eth_chainId" => Ok(json!("0x1")),
            "eth_blockNumber" => Ok(json!("0x64")),
            "eth_getBlockByNumber" => Ok(block(100, T0 + 10)),
            "eth_estimateGas" => Ok(json!("0x186a0")),
            "eth_feeHistory" => Ok(json!({ "oldestBlock": "0x1", "baseFeePerGas": ["0x3b9aca00", "0x3b9aca00"],
                                           "gasUsedRatio": [0.5], "reward": [["0x3b9aca00"]] })),
            "eth_maxPriorityFeePerGas" => Ok(json!("0x3b9aca00")),
            "eth_getTransactionCount" => {
                let mined = pool.mined.len() as u64 + pool.foreign;
                let nonces: std::collections::BTreeSet<u64> = pool.sent.iter().map(|s| s.1).collect();
                let count = if params[1] == json!("pending") { (nonces.len() as u64).max(mined) } else { mined };
                Ok(json!(format!("0x{count:x}")))
            }
            "eth_sendRawTransaction" => {
                let raw = hex::decode(params[0].as_str().unwrap().trim_start_matches("0x")).unwrap();
                let tx = TxEnvelope::decode_2718(&mut raw.as_slice()).unwrap();
                let hash = *tx.tx_hash();
                pool.attempts.push((hash, tx.nonce()));
                if let Some(state) = pool.state.clone() {
                    let kept = std::fs::read_to_string(state).unwrap_or_default().contains(&format!("{hash:#x}"));
                    pool.kept_before_send.push(kept);
                }
                let failing = pool.fail > 0;
                if failing {
                    pool.fail -= 1;
                }
                if !failing || pool.accept_failed {
                    let input = hex::encode(tx.input());
                    let entry =
                        (hash, tx.nonce(), tx.max_fee_per_gas(), tx.max_priority_fee_per_gas().unwrap_or(0), input);
                    pool.sent.push(entry);
                    let rpc_tx = alloy::rpc::types::Transaction {
                        inner: alloy::consensus::transaction::Recovered::new_unchecked(tx, pool.from),
                        block_hash: None,
                        block_number: None,
                        transaction_index: None,
                        effective_gas_price: None,
                    };
                    pool.known.insert(hash, serde_json::to_value(rpc_tx).unwrap());
                }
                if failing {
                    return Err(pool.fail_with.clone().unwrap_or_else(|| "the connection was reset".into()));
                }
                Ok(json!(hash))
            }
            "eth_getLogs" => Ok(json!([])),
            "eth_getTransactionByHash" if pool.lookups_fail => Err("transaction lookups are not served here".into()),
            "eth_getTransactionByHash" => {
                let hash: B256 = params[0].as_str().unwrap().parse().unwrap();
                Ok(pool.known.get(&hash).cloned().unwrap_or(Value::Null))
            }
            "eth_getTransactionReceipt" if pool.receipts_fail => Err("the receipt store is unavailable".into()),
            "eth_getTransactionReceipt" => {
                let hash: B256 = params[0].as_str().unwrap().parse().unwrap();
                Ok(match pool.mined.iter().position(|m| *m == hash) {
                    Some(i) => receipt_json(hash, 50 + i as u64, true),
                    None => Value::Null,
                })
            }
            "eth_call" => {
                let input =
                    params[0].get("input").or_else(|| params[0].get("data")).and_then(Value::as_str).unwrap_or("");
                let selector = |s: [u8; 4]| format!("0x{}", hex::encode(s));
                if input.starts_with(&selector(IFerrataVault::finalStateCall::SELECTOR)) {
                    Ok(final_state(h(1)))
                } else if input.starts_with(&selector(IFerrataVault::candidatesCall::SELECTOR)) {
                    Ok(candidate(Some(onchain())))
                } else if input.starts_with(&selector(IFerrataVault::cancelCandidateCall::SELECTOR))
                    || input.starts_with(&selector(IFerrataVault::pauseCheckpointsCall::SELECTOR))
                {
                    Ok(json!("0x"))
                } else if input.starts_with(&selector(IFerrataVault::checkpointsFrozenUntilCall::SELECTOR)) {
                    Ok(json!(format!("0x{:064x}", pool.frozen_until)))
                } else if input.starts_with(&selector(IFerrataVault::checkpointsCall::SELECTOR)) {
                    Ok(checkpoint_reply(pool.revoked))
                } else {
                    Err(format!("the stand-in vault has no answer for {input}"))
                }
            }
            other => Err(format!("the stand-in has no answer for {other}")),
        }
    })
}

/// An independent review of the integrated monitor (30 November 2026), H1: two wrong candidates due at the same
/// deadline; the first cancellation is not mined (underpriced, stuck). The send used to wait for its receipt inside the
/// poll (up to `--tx-timeout`, 180 s here), so the second candidate was decided only after it, past its deadline; and a
/// later poll's send went out at the next nonce, behind the stuck one. Now both are broadcast in the same pass without
/// waiting; the stuck one is replaced at its own nonce with both fees at least 12.5% higher; once mined, both are
/// cancelled by this monitor.
#[tokio::test]
async fn a_stuck_cancellation_does_not_hold_up_the_next_and_is_replaced_at_its_nonce() {
    let pool = Arc::new(Mutex::new(Mempool::default()));
    let rpc = sending_rpc(pool.clone());
    let signer = alloy::signers::local::PrivateKeySigner::random();
    let provider = crate::chain::signing_provider_over(rpc.client(), signer.clone());
    let (mut ctx, log) = ctx_over("stuck-cancellation", provider);
    pool.lock().unwrap().from = signer.address();
    ctx.chain.me = Some(signer.address());
    ctx.chain.wallet = Some(signer.clone().into());
    ctx.chain.tx_timeout = Duration::from_secs(180);
    ctx.cfg.dry_run = false;
    ctx.is_watcher = true;
    let mut second = ctx.store.candidates[&h(2).to_string()].clone();
    second.candidate.new_state = h(9);
    ctx.store.candidates.insert(h(9).to_string(), second);
    let views = [conflicting_view()];

    let started = std::time::Instant::now();
    let decided = tokio::time::timeout(Duration::from_secs(10), async {
        ctx.check_pending(&views, T0 + 1, BLOCK).await.unwrap();
        ctx.drive_in_flight(T0 + 1).await.unwrap();
    })
    .await;
    assert!(decided.is_ok(), "the pass waited for a receipt: {:?}", started.elapsed());
    let sent = pool.lock().unwrap().sent.clone();
    assert_eq!(sent.iter().map(|s| s.1).collect::<Vec<_>>(), vec![0, 1], "both cancellations broadcast at once");
    let duties: Vec<&String> = ctx.store.inflight.keys().collect();
    assert_eq!(duties, vec![&format!("cancel:{}", h(2)), &format!("cancel:{}", h(9))], "both kept in flight");

    // The next pass, nothing mined and less than REPLACE_AFTER gone: nothing new is sent (no second nonce).
    ctx.check_pending(&views, T0 + 13, BLOCK + 1).await.unwrap();
    ctx.drive_in_flight(T0 + 13).await.unwrap();
    assert_eq!(pool.lock().unwrap().sent.len(), 2, "a cancellation in flight was sent again");

    // Unmined for REPLACE_AFTER: each is replaced at its own nonce, both fee fields at least 12.5% higher.
    for f in ctx.store.inflight.values_mut() {
        f.sent_at = 0;
    }
    ctx.drive_in_flight(T0 + 40).await.unwrap();
    let sent = pool.lock().unwrap().sent.clone();
    assert_eq!(sent.len(), 4, "{sent:?}");
    for (old, new) in [(&sent[0], &sent[2]), (&sent[1], &sent[3])] {
        assert_eq!((new.1, &new.4), (old.1, &old.4), "a replacement is the same call at the same nonce");
        assert!(new.2 >= crate::chain::bumped(old.2) && new.3 >= crate::chain::bumped(old.3), "{old:?} -> {new:?}");
    }

    // The replacements are mined: both candidates are cancelled by this monitor, alerted, nothing left in flight.
    {
        let mut p = pool.lock().unwrap();
        let (a, b) = (p.sent[2].0, p.sent[3].0);
        p.mined = vec![a, b];
    }
    ctx.drive_in_flight(T0 + 60).await.unwrap();
    assert!(ctx.store.inflight.is_empty(), "{:?}", ctx.store.inflight.keys());
    for k in [h(2), h(9)] {
        let t = &ctx.store.candidates[&k.to_string()];
        assert_eq!(t.status, Status::CancelledByUs, "{k}");
        assert_eq!(t.cancelled_block, Some(50 + u64::from(k == h(9))), "{k}");
    }
    let alerts = std::fs::read_to_string(log).unwrap_or_default();
    assert_eq!(alerts.matches("\"cancelled\"").count(), 2, "{alerts}");
}

/// A `CheckpointFinalized` candidate at h(7), as `Chain::events` decodes it (no submission timing).
fn finalized_candidate(tip: u8, burn_count: u64) -> crate::check::Candidate {
    crate::check::Candidate {
        new_state: h(7),
        parent_state: h(1),
        burn_root: h(4),
        burn_count,
        imported_leaf_count: 1,
        sunset: false,
        delta_at_submit: 0,
        tip_id: 10,
        tip_hash: h(tip),
        n: 4,
        t: 3,
        submitted_at: 0,
    }
}

/// `checkpoints(i)` as the vault answers it: revoked or not, finalised at `T0`.
fn checkpoint_reply(revoked: bool) -> Value {
    let r = IFerrataVault::checkpointsReturn {
        parentState: B256::from(h(1).0),
        newState: B256::from(h(7).0),
        burnRoot: B256::from(h(4).0),
        burnCount: 1,
        importedLeafCount: 1,
        sunset: false,
        revoked,
        parentImportedLeafCount: 0,
        parentSunset: false,
        finalizedAt: T0,
        prover: Address::ZERO,
    };
    json!(format!("0x{}", hex::encode(IFerrataVault::checkpointsCall::abi_encode_returns(&r))))
}

/// An independent review of the integrated monitor (30 November 2026), H3: a wrong checkpoint finalised, the freeze
/// authority's monitor revoked it, and a shallow reorganisation took the revocation away. The state file said
/// `revoked`, the checkpoint was out of the audit, and the finalisation read again was skipped: the wrong checkpoint
/// stood with no further alert. Now a revocation is read again at every poll's pinned block until it is
/// `--reorg-margin` blocks deep; one no longer there sends the checkpoint back to its audit with a critical alert.
#[tokio::test]
async fn a_revocation_a_reorganisation_takes_away_sends_the_checkpoint_back_to_its_audit() {
    let (mut ctx, rpc, log) = fixture("revocation-undone");
    ctx.store.candidates.clear();
    ctx.cfg.reorg_margin = 64;
    ctx.store.finalized_by.insert(7, finalized_candidate(3, 1));
    ctx.store.finalized.insert(7, "revoked".into());
    ctx.store.revoked_at.insert(7, 50);
    // The checkpoint's first audit alerted already (its key in `alerted`), before the revocation.
    ctx.store.alerted.insert(format!("finalized-wrong:7:{T0}"));

    ctx.recheck_revocations(49, T0).await;
    assert!(rpc.calls().is_empty(), "read before the revocation's own block");
    rpc.reply(checkpoint_reply(true));
    ctx.recheck_revocations(60, T0 + 12).await;
    assert_eq!(rpc.calls()[0].params[1], json!("0x3c"), "the read is pinned to the poll's block");
    assert_eq!(ctx.store.revoked_at.get(&7), Some(&50), "still within the reorganisation depth: kept");
    assert!(ctx.store.to_audit.is_empty());

    // The reorganisation took the revocation away: the checkpoint is back in its audit, with a critical alert.
    rpc.reply(checkpoint_reply(false));
    ctx.recheck_revocations(61, T0 + 24).await;
    assert_eq!(ctx.store.to_audit.get(&7), Some(&finalized_candidate(3, 1)), "not audited again");
    assert!(!ctx.store.finalized.contains_key(&7) && !ctx.store.revoked_at.contains_key(&7));
    let alerts = std::fs::read_to_string(&log).unwrap_or_default();
    assert!(alerts.contains("\"revocation-undone\""), "{alerts}");
    // ... and its audit alerts again (here a dry run: the multisig acts on it).
    rpc.reply(checkpoint_reply(false));
    ctx.audit_finalized(&[conflicting_view()], T0 + 24).await.unwrap();
    let alerts = std::fs::read_to_string(&log).unwrap_or_default();
    assert_eq!(alerts.matches("\"finalized-wrong\"").count(), 1, "not alerted again: {alerts}");

    // A revocation deeper than the reorganisation margin is let go.
    ctx.store.revoked_at.insert(8, 10);
    rpc.reply(checkpoint_reply(true));
    ctx.recheck_revocations(100, T0 + 36).await;
    assert!(!ctx.store.revoked_at.contains_key(&8), "a deep revocation is still read");
    assert!(rpc.empty());
}

/// `--founding-committee` (ADR 0068): a finalised checkpoint that names the committee its vault keeps passes the audit
/// though the channel has grown, and the difference is said once. Judged by the live set alone it raised a false
/// `finalized-wrong` (22 December 2026, our vault on LEZ's public testnet), which a monitor holding the freeze
/// authority's key answers with `revokeFrom`.
#[tokio::test]
async fn a_checkpoint_under_the_kept_founding_committee_passes_its_audit() {
    let live = |keys: std::ops::RangeInclusive<u8>| {
        [NodeView {
            final_blocks: std::iter::once((10, h(3))).collect(),
            key_sets: vec![KeySet { from_block: 0, keys: keys.map(h).collect(), posting_timeframe: 900 }],
            ..conflicting_view()
        }]
    };
    let (mut ctx, rpc, log) = fixture("founding-committee");
    let levels = |kind: &str| -> Vec<String> {
        let text = std::fs::read_to_string(&log).unwrap_or_default();
        text.lines()
            .map(|l| serde_json::from_str::<serde_json::Value>(l).unwrap())
            .filter(|a| a["kind"] == kind)
            .map(|a| a["level"].as_str().unwrap().to_owned())
            .collect()
    };
    ctx.store.candidates.clear();
    ctx.cfg.founding = live(1..=4)[0].key_sets.pop();
    ctx.store.to_audit.insert(0, finalized_candidate(3, 1));
    for now in [T0, T0 + 12] {
        ctx.report_founding_committee(&live(1..=6), now);
        ctx.audit_finalized(&live(1..=6), now).await.unwrap();
    }
    assert_eq!(ctx.store.finalized.get(&0).map(String::as_str), Some("ok"));
    assert_eq!(levels("founding-committee-not-live"), ["warn"], "said once per live key set");
    assert!(levels("finalized-wrong").is_empty() && rpc.calls().is_empty());

    // The channel drops founding key 1: critical, and a checkpoint that still names the founding committee is wrong.
    ctx.store.to_audit.insert(1, finalized_candidate(3, 1));
    rpc.reply(checkpoint_reply(false));
    ctx.report_founding_committee(&live(2..=6), T0 + 24);
    ctx.audit_finalized(&live(2..=6), T0 + 24).await.unwrap();
    assert_eq!(levels("founding-committee-not-live"), ["warn", "critical"]);
    assert_eq!(levels("finalized-wrong"), ["critical"]);
    assert!(rpc.empty());
}

/// H3, its second case: an `ok` (or `revoked`) outcome belongs to the finalisation it was reached for. A
/// reorganisation that replaced the `CheckpointFinalized` event at the same index by another checkpoint left the old
/// outcome standing, and the new checkpoint was never audited. Now it is audited again, with a warning; the same event
/// read again keeps its outcome; a revocation read in the logs is checked again like this monitor's own.
#[tokio::test]
async fn a_finalization_replaced_at_its_index_is_audited_again() {
    let (mut ctx, _rpc, log) = fixture("finalization-replaced");
    let finalized =
        |c: crate::check::Candidate| VaultEvent::Finalized { index: 7, candidate: c, block: 95, log_index: 0 };
    ctx.apply_all(vec![finalized(finalized_candidate(3, 1))], T0);
    assert_eq!(ctx.store.to_audit.get(&7), Some(&finalized_candidate(3, 1)));
    ctx.store.to_audit.remove(&7);
    ctx.store.finalized.insert(7, "ok".into());

    ctx.apply_all(vec![finalized(finalized_candidate(3, 1))], T0 + 12);
    assert!(ctx.store.to_audit.is_empty(), "the same finalisation read again was audited again");
    ctx.apply_all(vec![finalized(finalized_candidate(3, 2))], T0 + 24);
    assert_eq!(ctx.store.to_audit.get(&7), Some(&finalized_candidate(3, 2)), "the replacement was not audited");
    assert!(!ctx.store.finalized.contains_key(&7), "the old outcome stands for the new checkpoint");
    let alerts = std::fs::read_to_string(&log).unwrap_or_default();
    assert!(alerts.contains("\"finalization-replaced\""), "{alerts}");

    ctx.apply_all(vec![VaultEvent::Revoked { from_index: 7, to_index: 7, block: 96 }], T0 + 36);
    assert_eq!(ctx.store.revoked_at.get(&7), Some(&96), "a revocation in the logs is not read again");
}

/// The daemon of the stuck-cancellation test over `pool`: a watcher with a key, sending, `--tx-timeout` 180 s.
fn sending_ctx(name: &str, pool: &Arc<Mutex<Mempool>>) -> (Ctx, std::path::PathBuf) {
    let rpc = sending_rpc(pool.clone());
    let signer = alloy::signers::local::PrivateKeySigner::random();
    let provider = crate::chain::signing_provider_over(rpc.client(), signer.clone());
    let (mut ctx, log) = ctx_over(name, provider);
    pool.lock().unwrap().from = signer.address();
    ctx.chain.me = Some(signer.address());
    ctx.chain.wallet = Some(signer.into());
    ctx.chain.tx_timeout = Duration::from_secs(180);
    ctx.cfg.dry_run = false;
    ctx.is_watcher = true;
    (ctx, log)
}

/// A review of the H1 fix (its first High): a cancellation was kept only after the node answered its send. A node that
/// took the transaction while its answer was lost (or a crash in between) left nonce 0 stuck and unrecorded: the next
/// sends took 1 and 2 and queued behind it for good, and nothing replaced 0. Now the transaction is signed here and
/// kept before it is sent; a failed send leaves it kept, it is sent again as it is (same hash) when the node does not
/// know it, replaced at its own nonce when it does, survives a restart, and a new duty never takes its nonce.
#[tokio::test]
async fn a_send_whose_answer_is_lost_is_kept_and_its_nonce_driven() {
    let pool = Arc::new(Mutex::new(Mempool { fail: 1, accept_failed: false, ..Mempool::default() }));
    let (mut ctx, log) = sending_ctx("lost-send", &pool);
    let _ = std::fs::remove_file(&ctx.cfg.state);
    pool.lock().unwrap().state = Some(ctx.cfg.state.clone());
    let views = [conflicting_view()];

    // The send fails and the node did not take it: kept at nonce 0, cancel-failed alerted.
    ctx.check_pending(&views, T0 + 1, BLOCK).await.unwrap();
    let kept = ctx.store.inflight.get(&format!("cancel:{}", h(2))).cloned().expect("the cancellation was not kept");
    assert_eq!(kept.nonce, 0);
    assert!(pool.lock().unwrap().sent.is_empty());
    assert!(std::fs::read_to_string(&log).unwrap_or_default().contains("\"cancel-failed\""));

    assert!(kept.send_failed, "a failed send is not marked to be sent again at the next look");
    // A crash after the failed send: the record is in the state file already, written before the send.
    let (store, _) = Store::load_or_new(&ctx.cfg.state, &ctx.store.vault, 0).unwrap();
    assert_eq!(store.inflight.get(&format!("cancel:{}", h(2))), Some(&kept), "not in the state file");

    // A second wrong candidate meanwhile: the node's pending nonce is still 0, the kept one holds it: nonce 1.
    let mut second = ctx.store.candidates[&h(2).to_string()].clone();
    second.candidate.new_state = h(9);
    ctx.store.candidates.insert(h(9).to_string(), second);
    ctx.check_pending(&views, T0 + 13, BLOCK + 1).await.unwrap();
    assert_eq!(ctx.store.inflight[&format!("cancel:{}", h(9))].nonce, 1, "a new duty took a kept nonce");

    // A slot after its send (not yet REPLACE_AFTER), the node not knowing it: sent again as it is, the same transaction
    // at nonce 0.
    {
        let f = ctx.store.inflight.get_mut(&format!("cancel:{}", h(2))).unwrap();
        (f.sent_at, f.tried_at) = (wall_secs() - 13, wall_secs() - 13);
    }
    ctx.drive_in_flight(T0 + 25).await.unwrap();
    let attempts = pool.lock().unwrap().attempts.clone();
    assert_eq!(attempts.first(), Some(&(kept.hashes[0], 0)));
    assert!(attempts[1..].contains(&(kept.hashes[0], 0)), "not sent again as it was: {attempts:?}");

    // Now known and unmined for REPLACE_AFTER: replaced at nonce 0, the replacement kept before it is sent.
    {
        let mut p = pool.lock().unwrap();
        p.fail = 1;
        p.accept_failed = true; // the replacement's answer is lost, the node took it
    }
    ctx.store.inflight.get_mut(&format!("cancel:{}", h(2))).unwrap().sent_at = 0;
    ctx.drive_in_flight(T0 + 50).await.unwrap();
    let replaced = &ctx.store.inflight[&format!("cancel:{}", h(2))];
    assert_eq!((replaced.nonce, replaced.hashes.len()), (0, 2), "the replacement was not kept");
    assert!(replaced.max_fee_per_gas >= crate::chain::bumped(kept.max_fee_per_gas));
    let sent = pool.lock().unwrap().sent.clone();
    assert!(sent.iter().any(|t| t.0 == replaced.hashes[1] && t.1 == 0), "{sent:?}");
    let kept = pool.lock().unwrap().kept_before_send.clone();
    assert!(!kept.is_empty() && kept.iter().all(|k| *k), "a transaction was sent before it was kept: {kept:?}");
}

/// A second review of the H1 fix (its High): a kept transaction the node did not know was only ever sent again as it
/// was, every 12 s. One the node refuses as underpriced (the base fee rose) is never kept by it, so it was never priced
/// again, and every later duty, at the nonces above it, waited behind it. Now, unmined for REPLACE_AFTER at its fees,
/// it is replaced at its nonce whether or not the node knows it.
#[tokio::test]
async fn a_transaction_the_node_never_keeps_is_priced_again() {
    let pool = Arc::new(Mutex::new(Mempool {
        fail: 3,
        fail_with: Some("transaction underpriced".into()),
        accept_failed: false,
        ..Mempool::default()
    }));
    let (mut ctx, _log) = sending_ctx("never-kept", &pool);
    ctx.check_pending(&[conflicting_view()], T0 + 1, BLOCK).await.unwrap();
    let kept = ctx.store.inflight[&format!("cancel:{}", h(2))].clone();
    // A slot later (not yet REPLACE_AFTER): sent again as it is (refused again).
    {
        let f = ctx.store.inflight.get_mut(&format!("cancel:{}", h(2))).unwrap();
        (f.sent_at, f.tried_at) = (wall_secs() - 13, wall_secs() - 13);
    }
    ctx.drive_in_flight(T0 + 13).await.unwrap();
    assert_eq!(pool.lock().unwrap().attempts.iter().filter(|a| a.0 == kept.hashes[0]).count(), 2);
    // REPLACE_AFTER at these fees, still unknown to the node: a new transaction at the same nonce, higher fees.
    {
        let f = ctx.store.inflight.get_mut(&format!("cancel:{}", h(2))).unwrap();
        f.sent_at = 0;
        f.tried_at = 0;
    }
    ctx.drive_in_flight(T0 + 40).await.unwrap();
    let f = &ctx.store.inflight[&format!("cancel:{}", h(2))];
    assert_eq!((f.nonce, f.hashes.len()), (0, 2), "an unknown transaction was not priced again");
    assert!(f.max_fee_per_gas >= crate::chain::bumped(kept.max_fee_per_gas));
    assert_eq!(pool.lock().unwrap().attempts.last().map(|a| a.0), Some(f.hashes[1]));
    // A send time in the future (the clock went back an hour) is due at once.
    {
        let f = ctx.store.inflight.get_mut(&format!("cancel:{}", h(2))).unwrap();
        f.sent_at = wall_secs() + 3_600;
        f.tried_at = f.sent_at;
    }
    ctx.drive_in_flight(T0 + 60).await.unwrap();
    assert_eq!(ctx.store.inflight[&format!("cancel:{}", h(2))].hashes.len(), 3, "a future send time held it");
}

/// The review's Medium 3: the persistent candidate's pause was asked for once, when the cancellation landed: a pause
/// whose send failed, or whose nonce another transaction of the key took, was dropped and never sent again. Now the
/// pause is wanted until it is mined or the vault is seen paused, and asked for at every poll.
#[tokio::test]
async fn a_pause_that_does_not_land_is_asked_for_again() {
    let pool = Arc::new(Mutex::new(Mempool { fail: 1, ..Mempool::default() }));
    let (mut ctx, log) = sending_ctx("pause-wanted", &pool);
    ctx.pause(T0, "a cancelled state was submitted again").await.unwrap();
    assert_eq!(ctx.store.pause_wanted.as_deref(), Some("a cancelled state was submitted again"));
    assert!(std::fs::read_to_string(&log).unwrap_or_default().contains("\"pause-failed\""));
    let first = ctx.store.inflight["pause"].clone();

    // Another transaction of the key takes the pause's nonce: dropped, and the next ask sends a new pause.
    pool.lock().unwrap().foreign = 1;
    ctx.drive_in_flight(T0 + 12).await.unwrap();
    assert!(!ctx.store.inflight.contains_key("pause"), "a displaced pause is still in flight");
    assert!(ctx.store.pause_wanted.is_some(), "the pause is no longer wanted");
    ctx.poll().await.unwrap(); // asked for again by the poll itself
    let second = &ctx.store.inflight["pause"];
    assert_eq!(second.nonce, 1, "the new pause is at the next nonce");
    assert_ne!(second.hashes[0], first.hashes[0]);

    // Mined: no longer wanted, and read again until deep.
    let hash = second.hashes[0];
    pool.lock().unwrap().mined.push(hash);
    ctx.drive_in_flight(T0 + 24).await.unwrap();
    assert_eq!(ctx.store.pause_wanted, None);
    assert!(ctx.store.paused_at.is_some());
    let landed = ctx.store.pause_landed.clone().expect("the landed pause is not kept for its recheck");

    // The freeze authority lifts the pause (the vault no longer frozen), its transaction still in the chain: a lift,
    // not a reorganisation; nothing is sent again (a fresh review of these fixes).
    pool.lock().unwrap().frozen_until = 0;
    ctx.cfg.confirmations = 0;
    // The pause (block 50) is read again while within --reorg-margin of the poll's block (100).
    ctx.cfg.reorg_margin = 64;
    let before = ctx.store.inflight.len();
    ctx.poll().await.unwrap();
    assert!(landed.0 <= 100, "the stand-in's head is block 100");
    assert!(!std::fs::read_to_string(&log).unwrap_or_default().contains("\"pause-undone\""), "a lift was undone");
    assert_eq!(ctx.store.inflight.len(), before, "a lifted pause was sent again");
    // A second review of the H1 fix: a reorganisation took the pause away (its transaction no longer in the chain):
    // wanted again, sent again by the same poll, with a critical pause-undone.
    pool.lock().unwrap().mined.clear();
    ctx.poll().await.unwrap();
    assert!(std::fs::read_to_string(&log).unwrap_or_default().contains("\"pause-undone\""));
    assert_eq!(ctx.store.inflight.len(), before + 1, "the pause was not sent again");
}

/// The review's Medium 5: a receipt or replacement that failed was printed on standard error only, while the duty in
/// flight kept `cancel-failed` quiet. Now it is a critical `transaction-drive-failed`, once per duty and 5 minutes.
#[tokio::test]
async fn a_transaction_that_cannot_be_driven_is_alerted() {
    let pool = Arc::new(Mutex::new(Mempool::default()));
    let (mut ctx, log) = sending_ctx("drive-failed", &pool);
    ctx.check_pending(&[conflicting_view()], T0 + 1, BLOCK).await.unwrap();
    assert_eq!(ctx.store.inflight.len(), 1);
    pool.lock().unwrap().receipts_fail = true;
    ctx.drive_in_flight(T0 + 13).await.unwrap();
    ctx.drive_in_flight(T0 + 25).await.unwrap();
    let alerts = std::fs::read_to_string(&log).unwrap_or_default();
    assert_eq!(alerts.matches("\"transaction-drive-failed\"").count(), 1, "{alerts}");
    assert_eq!(ctx.store.inflight.len(), 1, "a failed look dropped the duty");
}

/// An independent review of the integrated monitor (30 November 2026), M1, its first part: a submission read again at
/// the same block and log index was "the same" when six hand-picked fields were, so a replacement there (a
/// reorganisation) that changed only burnCount, importedLeafCount or sunset kept the old fields and state. Now every
/// journal field must match; the replacement is tracked as the chain's candidate.
#[tokio::test]
async fn a_replacement_at_the_same_log_position_with_other_journal_fields_is_tracked_anew() {
    let (mut ctx, _rpc, _log) = fixture("same-position-replaced");
    let k = h(5).to_string();
    let variants: [fn(&mut crate::check::Candidate); 3] =
        [|c| c.burn_count += 1, |c| c.imported_leaf_count += 1, |c| c.sunset = !c.sunset];
    for change in variants {
        ctx.store.candidates.remove(&k);
        ctx.apply_all(vec![submission(h(5), 3, 95, 0)], T0);
        ctx.store.candidates.get_mut(&k).unwrap().status = Status::CancelledByUs;
        let VaultEvent::Submitted { mut candidate, block, log_index } = submission(h(5), 3, 95, 0) else {
            unreachable!()
        };
        change(&mut candidate);
        ctx.apply_all(vec![VaultEvent::Submitted { candidate: candidate.clone(), block, log_index }], T0 + 12);
        let t = &ctx.store.candidates[&k];
        assert_eq!(
            (&t.candidate, &t.status),
            (&candidate, &Status::Pending),
            "the replacement was taken for the old one"
        );
    }
}

/// The journal binding of the digest tests: chain 1, the fixture's vault, a LEZ configuration and committee floors.
fn binding() -> crate::chain::JournalBinding {
    crate::chain::JournalBinding {
        chain_id: 1,
        vault: Address::with_last_byte(1),
        lez_config_id: h(0x77),
        n_min: 3,
        t_min: 2,
    }
}

fn digest_of(bytes: &[u8]) -> H32 {
    use sha2::Digest as _;
    H32(sha2::Sha256::digest(bytes).into())
}

/// M1, its second part: the vault's `candidates(newState)` returned the stored journal digest, and the monitor dropped
/// it, judging the event's fields whether or not they were the stored candidate's. Now a candidate is decided only
/// when the event's journal (17 words, or 18 with the stored prover for FerrataVaultV040) hashes to the stored digest;
/// otherwise critical `journal-mismatch`, no verdict, and the logs from the submission are read again.
#[tokio::test]
async fn a_stored_digest_that_is_not_the_events_journal_is_never_passed() {
    let (mut ctx, rpc, log) = fixture("journal-digest");
    ctx.journal = Journal::Known(binding());
    ctx.store.candidates.get_mut(&h(2).to_string()).unwrap().submitted_log = Some((95, 0));
    ctx.store.next_block = 200;
    let tracked = ctx.store.candidates[&h(2).to_string()].candidate.clone();
    let passing = NodeView { final_blocks: std::iter::once((10, h(3))).collect(), ..conflicting_view() };
    let stored = |digest: H32, prover: Address| OnChain {
        journal_digest: digest,
        prover: crate::chain::H20(prover),
        ..onchain()
    };

    // The stored digest is the event's 17-word journal: decided (here it passes).
    let journal = crate::chain::checkpoint_journal(&binding(), &tracked);
    pass_reply(&rpc, Some(stored(digest_of(&journal), Address::ZERO)));
    ctx.check_pending(&[passing.clone()], T0 + 1, BLOCK).await.unwrap();
    assert_eq!(ctx.store.candidates[&h(2).to_string()].verdict, Some(Verdict::Pass));

    // FerrataVaultV040's 18 words, with the prover it stored: decided too.
    let prover = Address::with_last_byte(0x42);
    let mut word = [0u8; 32];
    word[12..].copy_from_slice(prover.as_slice());
    pass_reply(&rpc, Some(stored(digest_of(&[journal.as_slice(), &word].concat()), prover)));
    ctx.check_pending(&[passing.clone()], T0 + 2, BLOCK + 1).await.unwrap();
    assert_eq!(ctx.store.candidates[&h(2).to_string()].verdict, Some(Verdict::Pass));

    // Another journal (one more burn than the event says): never passed, alerted, the logs read again.
    let other = crate::check::Candidate { burn_count: tracked.burn_count + 1, ..tracked.clone() };
    pass_reply(&rpc, Some(stored(digest_of(&crate::chain::checkpoint_journal(&binding(), &other)), Address::ZERO)));
    ctx.check_pending(&[passing], T0 + 3, BLOCK + 2).await.unwrap();
    let t = &ctx.store.candidates[&h(2).to_string()];
    assert_eq!((t.verdict.clone(), t.status.clone()), (None, Status::Pending), "decided on another candidate's fields");
    assert_eq!(ctx.store.next_block, 95, "the logs from the submission are not read again");
    let alerts = std::fs::read_to_string(&log).unwrap_or_default();
    assert!(alerts.contains("\"journal-mismatch\""), "{alerts}");
    // The same mismatch at the next pass: the logs are not rewound again (a fresh review: every poll rewound them).
    ctx.store.next_block = 200;
    pass_reply(&rpc, Some(stored(digest_of(&crate::chain::checkpoint_journal(&binding(), &other)), Address::ZERO)));
    ctx.check_pending(&[conflicting_view()], T0 + 4, BLOCK + 3).await.unwrap();
    assert_eq!(ctx.store.next_block, 200, "the logs were rewound again for the same mismatch");
}

/// A second review of the H3 fix: the revocation recheck runs in every poll (not only when called by a test), and a
/// re-read that fails is paged (it was printed only).
#[tokio::test]
async fn a_poll_reads_a_revocation_again_and_pages_a_failed_read() {
    let pool = Arc::new(Mutex::new(Mempool { revoked: true, ..Mempool::default() }));
    let (mut ctx, log) = sending_ctx("poll-recheck", &pool);
    ctx.cfg.reorg_margin = 64;
    ctx.store.candidates.clear();
    ctx.store.finalized_by.insert(7, finalized_candidate(3, 1));
    ctx.store.finalized.insert(7, "revoked".into());
    ctx.store.revoked_at.insert(7, 50);
    ctx.store.next_block = 90;
    ctx.poll().await.unwrap();
    assert_eq!(ctx.store.revoked_at.get(&7), Some(&50), "kept while within the margin");
    pool.lock().unwrap().revoked = false;
    ctx.poll().await.unwrap();
    assert_eq!(ctx.store.to_audit.get(&7), Some(&finalized_candidate(3, 1)), "the poll did not read it again");
    let alerts = std::fs::read_to_string(&log).unwrap_or_default();
    assert!(alerts.contains("\"revocation-undone\""), "{alerts}");

    // A revocation whose re-read fails: kept, and paged.
    let (mut broken, blog) = ctx_over(
        "poll-recheck-broken",
        ProviderBuilder::new().connect_client(vault_rpc(100, |_, _| Vec::new()).client()).erased(),
    );
    broken.store.candidates.clear();
    broken.store.revoked_at.insert(8, 60);
    broken.store.next_block = 90;
    broken.poll().await.unwrap();
    assert_eq!(broken.store.revoked_at.get(&8), Some(&60), "a failed re-read dropped the revocation");
    let alerts = std::fs::read_to_string(&blog).unwrap_or_default();
    assert!(alerts.contains("\"revocation-recheck-failed\""), "{alerts}");
}

/// The anvil rehearsal's S9 (a watcher without gas money cancels at the poll after it is funded) found that a kept
/// transaction whose send failed was sent again only a slot (12 s) after it was tried: at a poll interval shorter than
/// that, the funded watcher did not cancel at its next poll. A failed send is now sent again at the next look.
#[tokio::test]
async fn a_failed_send_is_sent_again_at_the_next_look() {
    let pool = Arc::new(Mutex::new(Mempool { fail: 1, accept_failed: false, ..Mempool::default() }));
    let (mut ctx, _log) = sending_ctx("failed-send-next-look", &pool);
    ctx.check_pending(&[conflicting_view()], T0 + 1, BLOCK).await.unwrap();
    let kept = ctx.store.inflight[&format!("cancel:{}", h(2))].clone();
    assert!(pool.lock().unwrap().sent.is_empty(), "the failed send was taken");
    // In the poll the send failed (its end): not again, that poll paged it.
    ctx.drive_in_flight(T0 + 1).await.unwrap();
    assert_eq!(pool.lock().unwrap().attempts.len(), 1, "sent again in the poll it failed");
    // At the next poll, at once (well within RESEND_AFTER of the try, as a monitor started again right after a top-up):
    // sent again, the same transaction, taken.
    ctx.store.polls += 1;
    ctx.drive_in_flight(T0 + 1).await.unwrap();
    let sent = pool.lock().unwrap().sent.clone();
    assert_eq!(sent.iter().map(|t| (t.0, t.1)).collect::<Vec<_>>(), vec![(kept.hashes[0], 0)]);
    assert!(!ctx.store.inflight[&format!("cancel:{}", h(2))].send_failed);
    // Taken: not sent again before RESEND_AFTER.
    ctx.drive_in_flight(T0 + 3).await.unwrap();
    assert_eq!(pool.lock().unwrap().attempts.len(), 2);
}

/// A fresh review of these fixes (its High): a send the node refused for anything but its price (no funds) was priced
/// again every 24 s up to the ceiling, where nothing was sent again: the top-up met a raised price, then a nonce no
/// transaction filled. A non-price refusal now keeps the fees and the transaction is sent again as it is; at the
/// ceiling, one the node does not hold is still sent again as it is, and the ceiling is paged every hour.
#[tokio::test]
async fn a_send_refused_for_no_funds_keeps_its_fees_and_is_sent_again_at_the_ceiling() {
    let pool = Arc::new(Mutex::new(Mempool {
        fail: 100,
        fail_with: Some("insufficient funds for gas * price + value".into()),
        ..Mempool::default()
    }));
    let (mut ctx, log) = sending_ctx("no-funds", &pool);
    ctx.check_pending(&[conflicting_view()], T0 + 1, BLOCK).await.unwrap();
    let duty = format!("cancel:{}", h(2));
    let kept = ctx.store.inflight[&duty].clone();
    assert!(kept.send_failed && !kept.price_refused);
    // Long past REPLACE_AFTER, the node never holding it: sent again as it is, the same transaction and fees.
    for step in 0..3 {
        {
            let f = ctx.store.inflight.get_mut(&duty).unwrap();
            (f.sent_at, f.tried_at) = (0, 0);
        }
        ctx.drive_in_flight(T0 + 30 + step).await.unwrap();
        let f = &ctx.store.inflight[&duty];
        assert_eq!(
            (f.hashes.len(), f.max_fee_per_gas),
            (1, kept.max_fee_per_gas),
            "priced again after a no-funds refusal"
        );
    }
    let attempts = pool.lock().unwrap().attempts.clone();
    assert_eq!(attempts.len(), 4);
    assert!(attempts.iter().all(|a| *a == (kept.hashes[0], 0)), "{attempts:?}");
    // A node that cannot be asked about the transaction (its lookups fail) is no evidence that it holds it: not priced
    // again, and still sent again as it is (a review of this fix).
    pool.lock().unwrap().lookups_fail = true;
    {
        let f = ctx.store.inflight.get_mut(&duty).unwrap();
        (f.sent_at, f.tried_at) = (0, 0);
    }
    // In the 5 minutes whose failed sends were paged already: the failed look is paged all the same (once per duty,
    // step and 5 minutes; a review of the last fixes: one key for every step let either hide the other).
    ctx.drive_in_flight(T0 + 35).await.unwrap();
    assert_eq!(ctx.store.inflight[&duty].hashes.len(), 1, "priced again on a failed look");
    assert_eq!(pool.lock().unwrap().attempts.len(), 5, "not sent again on a failed look");
    let alerts = std::fs::read_to_string(&log).unwrap_or_default();
    assert!(alerts.contains("\"step\":\"send again\""), "a failed send was not paged: {alerts}");
    assert!(alerts.contains("\"step\":\"look\""), "a failed look was not paged: {alerts}");
    pool.lock().unwrap().lookups_fail = false;
    // At the ceiling, a transaction the node dropped (here: one refused for its price, so priced again were there
    // room): the ceiling is paged, and it is still sent again as it is.
    ctx.chain.max_fee_per_gas = kept.max_fee_per_gas;
    {
        let f = ctx.store.inflight.get_mut(&duty).unwrap();
        (f.sent_at, f.tried_at, f.price_refused) = (0, 0, true);
    }
    ctx.drive_in_flight(T0 + 40).await.unwrap();
    assert_eq!(pool.lock().unwrap().attempts.len(), 6, "at the ceiling nothing was sent again");
    assert_eq!(ctx.store.inflight[&duty].hashes.len(), 1);
    assert!(std::fs::read_to_string(&log).unwrap_or_default().contains("\"transaction-at-fee-ceiling\""));
}

/// A review of the last fixes (its Medium): a transaction the node holds below the base fee whose replacement was
/// refused for no funds was priced again from the refused one every REPLACE_AFTER, the node still holding the first, up
/// to the ceiling, where nothing was sent again: after a top-up no transaction the account could pay was ever sent. A
/// replacement refused for anything but its price now keeps its fees and is sent again as it is at the next poll.
#[tokio::test]
async fn a_held_transaction_whose_replacement_is_refused_for_no_funds_is_sent_again_not_priced_up() {
    let pool = Arc::new(Mutex::new(Mempool::default()));
    let (mut ctx, _log) = sending_ctx("held-no-funds", &pool);
    ctx.check_pending(&[conflicting_view()], T0 + 1, BLOCK).await.unwrap();
    let duty = format!("cancel:{}", h(2));
    assert!(!ctx.store.inflight[&duty].send_failed);
    // Held unmined for REPLACE_AFTER: priced again, and the replacement is refused for no funds.
    {
        let mut p = pool.lock().unwrap();
        p.fail = 100;
        p.fail_with = Some("insufficient funds for gas * price + value".into());
    }
    ctx.store.inflight.get_mut(&duty).unwrap().sent_at = 0;
    ctx.drive_in_flight(T0 + 30).await.unwrap();
    let refused = ctx.store.inflight[&duty].clone();
    assert_eq!(refused.hashes.len(), 2);
    assert!(refused.send_failed && !refused.price_refused);
    // The next polls, long past REPLACE_AFTER, the node still holding the first: the refused replacement is sent again
    // as it is, never priced again.
    for step in 1..4 {
        ctx.store.polls += 1;
        {
            let f = ctx.store.inflight.get_mut(&duty).unwrap();
            (f.sent_at, f.tried_at) = (0, 0);
        }
        ctx.drive_in_flight(T0 + 30 + step).await.unwrap();
        let f = &ctx.store.inflight[&duty];
        assert_eq!(
            (f.hashes.len(), f.max_fee_per_gas),
            (2, refused.max_fee_per_gas),
            "a replacement refused for no funds was priced again"
        );
    }
    let attempts = pool.lock().unwrap().attempts.clone();
    assert_eq!(attempts.iter().filter(|a| a.0 == refused.hashes[1]).count(), 4, "not sent again: {attempts:?}");
    // Funded: it goes out at the next poll.
    pool.lock().unwrap().fail = 0;
    ctx.store.polls += 1;
    ctx.drive_in_flight(T0 + 40).await.unwrap();
    assert!(!ctx.store.inflight[&duty].send_failed);
    assert!(pool.lock().unwrap().sent.iter().any(|s| s.0 == refused.hashes[1]), "the funded replacement was not sent");
}

/// A fresh review of these fixes: the cancellation's booking, made at the next look, went onto a resubmission of the
/// state read in the same poll after it, so the new candidate was marked cancelled and then raised a false
/// cancellation-undone. Only a submission from before the cancellation's block is marked cancelled by it.
#[tokio::test]
async fn a_cancellation_booked_late_is_not_put_on_a_later_resubmission() {
    let (mut ctx, _rpc, _log) = fixture("late-booking");
    let k = h(2).to_string();
    let via = crate::logos_send::Via::Plain;
    ctx.store.candidates.get_mut(&k).unwrap().submitted_log = Some((106, 0));
    ctx.cancelled(&k, json!({}), B256::repeat_byte(0x55), 105, T0, &via, T0).await.unwrap();
    assert_eq!(ctx.store.candidates[&k].status, Status::Pending, "a resubmission after it was marked cancelled");
    ctx.store.candidates.get_mut(&k).unwrap().submitted_log = Some((95, 0));
    ctx.cancelled(&k, json!({}), B256::repeat_byte(0x55), 105, T0, &via, T0).await.unwrap();
    assert_eq!(ctx.store.candidates[&k].status, Status::CancelledByUs);
}

/// A fresh review of these fixes: a kept transaction of another key (the monitor restarted on this state file with
/// another watcher key) is dropped and said, and holds no nonce of this key's.
#[tokio::test]
async fn a_kept_transaction_of_another_key_is_dropped() {
    let pool = Arc::new(Mutex::new(Mempool::default()));
    let (mut ctx, log) = sending_ctx("another-key", &pool);
    ctx.check_pending(&[conflicting_view()], T0 + 1, BLOCK).await.unwrap();
    let duty = format!("cancel:{}", h(2));
    ctx.store.inflight.get_mut(&duty).unwrap().from = Some(Address::with_last_byte(0x77));
    ctx.store.inflight.get_mut(&duty).unwrap().nonce = 5;
    assert_eq!(ctx.min_nonce(), 0, "another key's record holds this key's nonces");
    ctx.drive_in_flight(T0 + 2).await.unwrap();
    assert!(ctx.store.inflight.is_empty());
    assert!(std::fs::read_to_string(&log).unwrap_or_default().contains("\"transaction-of-another-key\""));
}
