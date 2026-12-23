//! The monitor's loop: scan the vault's events, read the node views, decide, act, persist.

use std::path::PathBuf;
use std::time::Duration;

use alloy::primitives::Address;
use anyhow::{bail, Result};
use attestor_core::Deployment;
use serde_json::json;

use crate::alert::{Alerts, Level};
use crate::chain::{Chain, InFlight, Landing, Sent, Start, VaultEvent, REPLACE_AFTER, RESEND_AFTER};
use crate::check::{attested_by, audit_attestations, audit_finalized, evaluate_with, Candidate, Policy, Rule, Verdict};
use crate::node::{KeySet, NodeSource, NodeView, H32};
use crate::store::{CandidateRead, Status, Store, TerminalRead, Tracked, Undelivered};

fn wall_secs() -> u64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or_default()
}

/// The watcher's 12-hour checkpoint pause (the vault's `WATCHER_PAUSE`).
pub const WATCHER_PAUSE: u64 = 12 * 3600;

/// Consecutive pinned passes required before an absent or stale read becomes a terminal status.
pub const CANDIDATE_STATE_PASSES: u8 = 3;

/// Keys of [`Store::inflight`]: a cancellation (`cancel:<newState>`), the pause, a revocation (`revoke:<index>`).
const CANCEL: &str = "cancel:";
const PAUSE: &str = "pause";
const REVOKE: &str = "revoke:";

/// Failed delivery attempts of one alert after which `alert-undelivered` is raised on standard error and in the log.
pub const ESCALATE_AFTER: u32 = 3;

/// Seconds before the next delivery attempt after `attempts` failed ones: 15, 30, 60 ... at most 10 minutes.
pub fn redelivery_pause(attempts: u32) -> u64 {
    (15u64 << attempts.clamp(1, 7).saturating_sub(1)).min(600)
}

#[derive(Clone, Debug)]
pub struct Config {
    pub vault: Address,
    pub nodes: Vec<NodeSource>,
    pub state: PathBuf,
    pub start_block: u64,
    pub poll: Duration,
    /// A node or alert command may not run past this deadline.
    pub command_timeout: Duration,
    /// Stop after this many polls (tests and one-shot runs); `None` runs until a signal.
    pub max_polls: Option<u64>,
    pub b_lag_grace: u64,
    pub delta_g: u64,
    pub margin: u64,
    /// Blocks behind the head the scan stays (0 on a local chain).
    pub confirmations: u64,
    /// Blocks rescanned after a restart.
    pub reorg_margin: u64,
    pub log_chunk: u64,
    /// The pause follows a cancellation of a state cancelled this many times (D11: a persistent attacker).
    pub pause_after_cancels: u32,
    /// Pause (rule (A)) and alert when the nodes' final tier has not advanced for this long (0: off).
    pub stall_pause_after: u64,
    /// Decide and alert, send nothing.
    pub dry_run: bool,
    /// The channel id, for the audit of published attestations (rule (B)); `None` skips it.
    pub channel_id: Option<H32>,
    /// The committee the vault was deployed with, for a vault that keeps it (ADR 0068); `None`: the live one only.
    pub founding: Option<KeySet>,
    pub chain_id: u64,
}

struct Ctx {
    cfg: Config,
    chain: Chain,
    alerts: Alerts,
    store: Store,
    policy: Policy,
    revoke_window: u64,
    is_watcher: bool,
    is_freeze: bool,
    deployment: Option<Deployment>,
    /// The vault's immutables a candidate's journal digest covers ([`Journal`]).
    journal: Journal,
    /// The head block of the poll in hand (a revocation read at the latest block is dated after it).
    head: u64,
}

/// What the digest check binds to: the vault's immutables once read; until then read again at every poll (a review of
/// the M1 fix: one failed read at start turned the check off for the life of the process); `Off` only in unit tests.
#[derive(Clone, Copy, Debug)]
enum Journal {
    #[allow(dead_code)]
    Off,
    Unread,
    Known(crate::chain::JournalBinding),
}

fn key(h: &H32) -> String {
    h.to_string()
}

impl Ctx {
    fn save(&self) -> Result<()> {
        self.store.save(&self.cfg.state)
    }

    fn alert_once(&mut self, dedup: String, level: Level, kind: &str, now: u64, fields: serde_json::Value) {
        if self.store.first_time(dedup.clone()) {
            self.raise(Some(dedup), level, kind, now, fields);
        }
    }

    /// Raises an alert: its line on standard error at once, then the alert log and (from `--alert-level`) the alert
    /// command. What a sink did not take stays in the store's undelivered set and is tried again with a growing pause
    /// ([`Ctx::deliver_due`]), so a fact is never counted as delivered before both sinks took it (a second reviewer's
    /// M-2: a pager that hung once lost the alert for good). `key` is the fact's deduplication key; `None`: an event of
    /// its own (a cancellation, a pause), keyed by its raising order.
    fn raise(&mut self, key: Option<String>, level: Level, kind: &str, now: u64, fields: serde_json::Value) {
        self.store.alert_seq += 1;
        let seq = self.store.alert_seq;
        let key = key.unwrap_or_else(|| format!("{kind}#{seq}"));
        let line = self.alerts.line(level, kind, now, fields);
        eprintln!("{line}");
        // The log at once (a local file). The alert command only after the poll's decisions, within a budget
        // ([`Ctx::deliver_due`]): a hanging pager must not hold up a cancellation (a second reviewer's M-4).
        let log = match self.alerts.write_log(&line) {
            Ok(()) => false,
            Err(e) => {
                eprintln!("monitor: {e:#}");
                true
            }
        };
        let cmd = self.alerts.wants_cmd(level);
        if log || cmd {
            let u = Undelivered { line, level, seq, log, cmd, attempts: 0, next_at: 0, last_error: None };
            self.store.undelivered.insert(key, u);
            // A critical alert (a cancellation, a pause, a revocation, would-cancel) is on disk before the monitor
            // sends anything else: a crash before the poll's save lost it (a second review of the fixes).
            if level == Level::Critical {
                if let Err(e) = self.save() {
                    eprintln!("monitor: saving the state after a critical alert: {e:#}");
                }
            }
        }
    }

    /// Tries the sinks `key` still owes; `true` once it owes none. A failure counts an attempt and sets the next one
    /// [`redelivery_pause`] later; after [`ESCALATE_AFTER`] failed attempts an `alert-undelivered` line says so on
    /// standard error (and in the log, if that sink works).
    fn deliver_one(&mut self, key: &str, wall: u64, timeout: Duration) -> bool {
        let Some(mut u) = self.store.undelivered.get(key).cloned() else { return true };
        let mut errors = Vec::new();
        if u.log {
            match self.alerts.write_log(&u.line) {
                Ok(()) => u.log = false,
                Err(e) => errors.push(format!("{e:#}")),
            }
        }
        if u.cmd {
            match self.alerts.run_cmd(&u.line, timeout) {
                Ok(()) => u.cmd = false,
                Err(e) => errors.push(format!("{e:#}")),
            }
        }
        if !u.log && !u.cmd {
            self.store.undelivered.remove(key);
            return true;
        }
        u.attempts += 1;
        u.next_at = wall.saturating_add(redelivery_pause(u.attempts));
        u.last_error = Some(errors.join("; "));
        eprintln!("monitor: alert {key} not delivered (attempt {}): {}", u.attempts, errors.join("; "));
        if u.attempts == ESCALATE_AFTER {
            let note = self.alerts.line(
                Level::Critical,
                "alert-undelivered",
                0,
                json!({ "key": key, "attempts": u.attempts, "error": u.last_error, "alert": u.line }),
            );
            eprintln!("{note}");
            let _ = self.alerts.write_log(&note);
        }
        self.store.undelivered.insert(key.to_owned(), u);
        false
    }

    /// Delivers the undelivered alerts due at wall-clock second `wall`, critical ones first, then the oldest, for at
    /// most `budget` in all: each command gets what is left of it (at most `--command-timeout`), and what the budget
    /// does not reach waits for the next poll, first in line. The daemon calls this after each poll, with one
    /// `--command-timeout` as the budget, so alerting adds at most that to a poll (a second reviewer's M-4).
    fn deliver_due(&mut self, wall: u64, budget: Duration) {
        let mut due: Vec<(std::cmp::Reverse<u8>, u64, String)> = self
            .store
            .undelivered
            .iter()
            .filter(|(_, u)| u.next_at <= wall)
            .map(|(k, u)| (std::cmp::Reverse(u.level.rank()), u.seq, k.clone()))
            .collect();
        due.sort();
        let end = std::time::Instant::now() + budget;
        for (_, _, key) in due {
            let left = end.saturating_duration_since(std::time::Instant::now());
            if left < Duration::from_millis(100) {
                break;
            }
            self.deliver_one(&key, wall, left.min(self.alerts.cmd_timeout));
        }
    }

    fn can_cancel(&self) -> bool {
        !self.cfg.dry_run && (self.is_watcher || self.is_freeze)
    }

    /// Applies `events` (in log order), each once however often it is read: of a state submitted more than once in
    /// them, only its last submission is the candidate (an earlier one, read again, was cancelled or replaced).
    fn apply_all(&mut self, events: Vec<VaultEvent>, now: u64) {
        let mut last: std::collections::BTreeMap<String, (u64, u64)> = std::collections::BTreeMap::new();
        for ev in &events {
            if let VaultEvent::Submitted { candidate, block, log_index } = ev {
                let at = last.entry(key(&candidate.new_state)).or_default();
                *at = (*at).max((*block, *log_index));
            }
        }
        for ev in events {
            if let VaultEvent::Submitted { candidate, block, log_index } = &ev {
                if last.get(&key(&candidate.new_state)) != Some(&(*block, *log_index)) {
                    continue;
                }
            }
            self.apply(ev, now);
        }
    }

    fn apply(&mut self, ev: VaultEvent, now: u64) {
        match ev {
            VaultEvent::Submitted { candidate, block, log_index } => {
                let k = key(&candidate.new_state);
                let at = (block, log_index);
                if let Some(t) = self.store.candidates.get_mut(&k) {
                    // Every journal field, not a hand-picked few (an independent review's M1: a replacement at the
                    // same block and log index that changed only burnCount, importedLeafCount or sunset was taken for
                    // the submission already applied). Only the timing the vault's own read refreshes is left out.
                    let same = Candidate {
                        submitted_at: candidate.submitted_at,
                        delta_at_submit: candidate.delta_at_submit,
                        ..t.candidate.clone()
                    } == candidate;
                    match t.submitted_log {
                        // Read again (the window, a restart): the submission applied already.
                        Some(seen) if seen == at && same => return,
                        // A file from before positions were kept, the candidate still pending: the same submission
                        // gets its position. One this monitor cancelled, or saw gone, cannot tell a read of the
                        // submission it had from a resubmission of the same seal (D11): it is tracked again below and
                        // the pinned reads decide (an empty slot becomes Gone again; a resubmitted wrong one is
                        // cancelled). Taking it for the old one ignored the resubmission (a second review of the fixes).
                        None if same && t.status == Status::Pending => {
                            t.submitted_log = Some(at);
                            return;
                        }
                        // A later submission of the state (after a cancellation), or the one a reorganised chain has
                        // instead: the chain's candidate now (`apply_all` passes only a state's last submission).
                        _ => {}
                    }
                }
                let earlier = self.store.cancels_before(&k, block);
                if earlier > 0 {
                    self.alert_once(
                        format!("resubmitted:{k}:{block}"),
                        Level::Warn,
                        "candidate-resubmitted",
                        now,
                        json!({ "newState": k, "block": block, "cancelledBefore": earlier }),
                    );
                }
                self.store.candidates.insert(
                    k,
                    Tracked {
                        candidate,
                        status: Status::Pending,
                        verdict: None,
                        read: None,
                        submitted_log: Some(at),
                        first_seen_at: now,
                        cancel_tx: None,
                        cancelled_at: None,
                        cancelled_block: None,
                    },
                );
            }
            VaultEvent::Cancelled { new_state, block, tx, log_index } => {
                let k = key(&new_state);
                let id = tx.map_or_else(|| format!("block-{block}"), |t| format!("{t:#x}"));
                self.store.cancel_events.entry(k.clone()).or_default().insert(id.clone(), block);
                // This monitor's own cancellation, mined and read before its receipt was looked at: not another's.
                let ours = tx.is_some_and(|tx| {
                    self.store.inflight.get(&format!("{CANCEL}{k}")).is_some_and(|f| f.hashes.contains(&tx))
                });
                if let Some(t) = self.store.candidates.get_mut(&k) {
                    // Only a cancellation after the tracked submission ends it: one read again from before a
                    // resubmission cancelled the earlier submission.
                    let after = t.submitted_log.is_none_or(|s| (block, log_index) > s);
                    if after && !ours && t.cancel_tx.as_deref() != Some(id.as_str()) && t.status == Status::Pending {
                        t.status = Status::Gone;
                    }
                }
            }
            VaultEvent::Finalized { index, candidate, block, log_index } => {
                let k = key(&candidate.new_state);
                if let Some(t) = self.store.candidates.get_mut(&k) {
                    let after = t.submitted_log.is_none_or(|s| (block, log_index) > s);
                    if after && t.status == Status::Pending {
                        t.status = Status::Gone;
                    }
                }
                // An outcome belongs to the event it was reached for. The same event read again keeps it; another one
                // at the index (a reorganisation replaced the finalisation) is audited afresh: keeping the old `ok` or
                // `revoked` skipped the audit of the checkpoint the vault now holds (an independent review's H3).
                match self.store.finalized_by.get(&index) {
                    Some(seen) if *seen == candidate => {}
                    seen => {
                        if seen.is_some() && self.store.finalized.contains_key(&index) {
                            self.alert_once(
                                format!("finalization-replaced:{index}:{}:{block}", key(&candidate.new_state)),
                                Level::Warn,
                                "finalization-replaced",
                                now,
                                json!({ "index": index, "newState": key(&candidate.new_state), "block": block,
                                        "was": self.store.finalized.get(&index),
                                        "next": "the checkpoint the vault now holds at this index is audited again" }),
                            );
                        }
                        self.store.finalized.remove(&index);
                        self.store.revoked_at.remove(&index);
                        self.store.finalized_by.insert(index, candidate.clone());
                    }
                }
                if !self.store.finalized.contains_key(&index) {
                    self.store.to_audit.insert(index, candidate);
                }
            }
            VaultEvent::Revoked { from_index, to_index, block } => {
                for i in from_index..=to_index {
                    self.store.to_audit.remove(&i);
                    self.store.finalized.insert(i, "revoked".into());
                    // Read again until the revocation is deeper than a reorganisation (H3).
                    self.store.revoked_at.insert(i, block);
                }
                self.alert_once(
                    format!("revoked:{from_index}:{block}"),
                    Level::Info,
                    "checkpoints-revoked",
                    now,
                    json!({ "fromIndex": from_index, "toIndex": to_index, "block": block }),
                );
            }
        }
    }

    async fn pause(&mut self, now: u64, why: &str) -> Result<()> {
        if !self.is_watcher || self.cfg.dry_run {
            self.alert_once(
                format!("would-pause:{now}"),
                Level::Critical,
                "would-pause",
                now,
                json!({ "why": why, "note": "only a watcher can pause; the freeze authority can setCheckpointsFrozen" }),
            );
            return Ok(());
        }
        if self.store.inflight.contains_key(PAUSE) {
            return Ok(()); // made ready already, not yet mined: `drive_in_flight` looks after it
        }
        // Wanted until the vault is seen paused: a failed, reverted or displaced pause is sent again at the next poll
        // (a review of the H1 fix: the persistent candidate's pause was asked for once, at its cancellation).
        self.store.pause_wanted = Some(why.to_owned());
        let until = self.chain.checkpoints_frozen_until().await?;
        if until > now + 3600 {
            self.store.pause_wanted = None;
            self.raise(None, Level::Info, "already-paused", now, json!({ "why": why, "frozenUntil": until }));
            return Ok(());
        }
        let failed = match self.chain.start_pause(wall_secs(), self.min_nonce()).await {
            Ok(Start::Done(Sent::Mined { tx, block, time, via })) => {
                self.paused(json!({ "why": why }), tx, block, time, &via, now)?;
                None
            }
            Ok(Start::Done(Sent::Moot)) => None,
            Ok(Start::InFlight(f)) => self.keep_and_send(PAUSE, f, json!({ "why": why }), now).await.err(),
            Err(e) => Some(e),
        };
        if let Some(e) = failed {
            self.alert_once(
                format!("pause-failed:{}", now / 300),
                Level::Critical,
                "pause-failed",
                now,
                json!({ "why": why, "error": format!("{e:#}") }),
            );
        }
        Ok(())
    }

    fn paused(
        &mut self,
        mut f: serde_json::Value,
        tx: alloy::primitives::B256,
        block: u64,
        time: u64,
        via: &crate::logos_send::Via,
        now: u64,
    ) -> Result<()> {
        self.store.paused_at = Some(time);
        // Read again until it is --reorg-margin blocks deep: a reorganisation that takes it away makes it wanted again
        // (a review of the H1 fix).
        self.store.pause_landed = Some((
            block,
            f.get("why").and_then(serde_json::Value::as_str).unwrap_or("").to_owned(),
            format!("{tx:#x}"),
        ));
        self.store.pause_wanted = None;
        self.save()?;
        f["tx"] = json!(format!("{tx:#x}"));
        f["block"] = json!(block);
        f["until"] = json!(time + WATCHER_PAUSE);
        f["via"] = via.to_json();
        f["next"] = json!("the freeze authority decides: setCheckpointsFrozen, or let the pause lapse");
        self.raise(None, Level::Critical, "paused", now, f);
        Ok(())
    }

    /// The nonce a new plain transaction may take at the lowest: above every one this monitor holds in flight (a review
    /// of the H1 fix: one the node dropped, or a stale backend's answer, must not hand its number to another duty).
    fn min_nonce(&self) -> u64 {
        let me = self.chain.me;
        self.store
            .inflight
            .values()
            .filter(|f| f.from.is_none_or(|a| Some(a) == me))
            .map(|f| f.nonce.saturating_add(1))
            .max()
            .unwrap_or(0)
    }

    /// Keeps the plain transaction made ready for `duty` (with the fields its outcome is alerted with) on disk, then
    /// sends it (a review of the H1 fix: kept only after a send that answered, a lost answer or a crash in between left
    /// a nonce that later sends queued behind, unseen). A send that fails leaves it kept: it is sent again, as it is,
    /// at a later poll, never at a new nonce. `Err` is that send's error, for the duty's own `*-failed` alert.
    async fn keep_and_send(&mut self, duty: &str, mut f: InFlight, alert: serde_json::Value, now: u64) -> Result<()> {
        f.alert = alert;
        let fields = json!({ "duty": duty, "call": f.label, "tx": f.hashes.last().map(|h| format!("{h:#x}")),
                             "nonce": f.nonce, "maxFeePerGas": f.max_fee_per_gas.to_string(),
                             "maxPriorityFeePerGas": f.max_priority_fee_per_gas.to_string() });
        self.store.inflight.insert(duty.to_owned(), f.clone());
        self.save()?;
        if let Err(e) = self.chain.transmit(&f).await {
            // Kept, and sent again at the next look (a watcher without gas money cancels at the poll after it is funded).
            let poll = self.store.polls;
            if let Some(kept) = self.store.inflight.get_mut(duty) {
                kept.send_failed = true;
                kept.tried_poll = poll;
                kept.price_refused = crate::chain::price_refusal(&e);
            }
            self.save()?;
            return Err(e);
        }
        self.raise(None, Level::Info, "transaction-sent", now, fields);
        Ok(())
    }

    /// A transaction in flight that could not be looked at, sent again or replaced: critical, at most once per duty and
    /// 5 minutes of chain time (as `cancel-failed`), so a failing drive is paged, not only printed.
    fn drive_failed(&mut self, duty: &str, f: &InFlight, what: &str, e: &anyhow::Error, now: u64) {
        let mut g = f.alert.clone();
        if !g.is_object() {
            g = json!({});
        }
        g["duty"] = json!(duty);
        g["nonce"] = json!(f.nonce);
        g["step"] = json!(what);
        g["error"] = json!(format!("{e:#}"));
        self.alert_once(
            // Once per step too: a look that keeps failing must not hide a send refused for no funds (a review of the
            // last fixes).
            format!("drive-failed:{duty}:{what}:{}", now / 300),
            Level::Critical,
            "transaction-drive-failed",
            now,
            g,
        );
    }

    /// Looks at every plain transaction in flight (an independent review's H1), the most urgent duty first: a mined one
    /// completes its duty; a reverted one, or one whose nonce another transaction took, is dropped and its duty decided
    /// again at the next pass; one not mined for [`REPLACE_AFTER`] seconds is replaced at its nonce with higher fees,
    /// within `--max-fee-per-gas` (critical once the ceiling leaves no room). Nothing here waits for a receipt.
    async fn drive_in_flight(&mut self, now: u64) -> Result<()> {
        let mut duties: Vec<(u64, String)> = self
            .store
            .inflight
            .iter()
            .map(|(duty, f)| {
                (f.alert.get("deadline").and_then(serde_json::Value::as_u64).unwrap_or(u64::MAX), duty.clone())
            })
            .collect();
        duties.sort();
        for (_, duty) in duties {
            let Some(f) = self.store.inflight.get(&duty).cloned() else { continue };
            if f.from.is_some_and(|a| Some(a) != self.chain.me) {
                // Signed by another key than this monitor's (a restart with another watcher key on this state file):
                // it holds none of this key's nonces. Dropped, said; its duty is decided again.
                self.store.inflight.remove(&duty);
                self.save()?;
                self.raise(
                    None,
                    Level::Warn,
                    "transaction-of-another-key",
                    now,
                    json!({ "duty": duty, "nonce": f.nonce, "from": f.from, "me": self.chain.me }),
                );
                continue;
            }
            let landing = match self.chain.landing(&f).await {
                Ok(l) => l,
                Err(e) => {
                    self.drive_failed(&duty, &f, "receipt", &e, now);
                    continue;
                }
            };
            match landing {
                Landing::Mined(Sent::Mined { tx, block, time, via }) => {
                    self.store.inflight.remove(&duty);
                    self.landed(&duty, f.alert, tx, block, time, &via, now).await?;
                }
                Landing::Mined(Sent::Moot) => {
                    self.store.inflight.remove(&duty);
                }
                Landing::Reverted(tx) => {
                    self.store.inflight.remove(&duty);
                    self.save()?;
                    let mut g = f.alert;
                    g["duty"] = json!(duty);
                    g["tx"] = json!(format!("{tx:#x}"));
                    // A cancellation or revocation someone else made first reverts ours: the next pass reads the vault.
                    self.raise(None, Level::Warn, "transaction-reverted", now, g);
                }
                Landing::NonceTaken => {
                    self.store.inflight.remove(&duty);
                    self.save()?;
                    let mut g = f.alert;
                    g["duty"] = json!(duty);
                    g["nonce"] = json!(f.nonce);
                    g["note"] = json!("another transaction of this key took the nonce: decided again at the next poll");
                    self.raise(None, Level::Warn, "transaction-nonce-taken", now, g);
                }
                Landing::Pending => {
                    let wall = wall_secs();
                    // A send time in the future (the clock went back) is due now: nothing must wait on it (a review of
                    // the H1 fix).
                    let due = |t: u64| if t > wall.saturating_add(60) { 0 } else { t };
                    let (sent_at, tried_at) = (due(f.sent_at), due(f.tried_at.max(f.sent_at)));
                    // Some(true) only when the node says it holds one of its transactions: a failed look is no such
                    // evidence (taken for it, a refusal for no funds was priced up to the ceiling and then never sent
                    // again: a review of the fresh review's fix).
                    let known = match self.chain.known(&f).await {
                        Ok(k) => Some(k),
                        Err(e) => {
                            // Paged (once per duty, step and 5 minutes): a look that keeps failing could otherwise
                            // hide a transaction the node holds below the base fee, sent again as it is, never priced
                            // again.
                            self.drive_failed(&duty, &f, "look", &e, now);
                            None
                        }
                    };
                    // Priced again: a transaction the node holds, unmined at its fees for REPLACE_AFTER, or one it
                    // refused for its price (never kept, it would hold its nonce for good as it is). One refused for
                    // anything else (no funds) keeps its fees: raised at every refusal they reached the ceiling, where
                    // nothing was sent again, and a top-up met a raised price (a fresh review of these fixes). So does
                    // a replacement refused so while the node holds an older transaction of its nonce: priced again
                    // from the refused one every REPLACE_AFTER, it climbed to the ceiling and was never sent (a review
                    // of the last fixes, its Medium); it is sent again as it is below.
                    let refused_otherwise = f.send_failed && !f.price_refused;
                    if wall >= sent_at.saturating_add(REPLACE_AFTER)
                        && ((known == Some(true) && !refused_otherwise) || f.price_refused)
                    {
                        match self.chain.replacement(&f, wall).await {
                            Ok(Some(next)) => {
                                // Kept before it is sent, as a first send: a lost answer must not lose the higher fees.
                                let fields = json!({ "duty": duty, "nonce": next.nonce,
                                                     "tx": next.hashes.last().map(|h| format!("{h:#x}")),
                                                     "maxFeePerGas": next.max_fee_per_gas.to_string(),
                                                     "maxPriorityFeePerGas": next.max_priority_fee_per_gas.to_string() });
                                self.store.inflight.insert(duty.clone(), next.clone());
                                self.save()?;
                                match self.chain.transmit(&next).await {
                                    Ok(()) => self.raise(None, Level::Warn, "transaction-replaced", now, fields),
                                    Err(e) => {
                                        self.drive_failed(&duty, &next, "replace", &e, now);
                                        let poll = self.store.polls;
                                        if let Some(kept) = self.store.inflight.get_mut(&duty) {
                                            kept.send_failed = true;
                                            kept.tried_poll = poll;
                                            kept.price_refused = crate::chain::price_refusal(&e);
                                        }
                                        self.save()?;
                                    }
                                }
                                continue;
                            }
                            Ok(None) => {
                                // At the ceiling: paged every hour while it lasts; and still sent as it is below when
                                // the node does not hold it.
                                let mut g = f.alert.clone();
                                g["duty"] = json!(duty);
                                g["nonce"] = json!(f.nonce);
                                g["maxFeePerGas"] = json!(f.max_fee_per_gas.to_string());
                                g["next"] = json!("raise --max-fee-per-gas, or send the call by hand at this nonce");
                                self.alert_once(
                                    format!("fee-ceiling:{duty}:{}:{}", f.nonce, now / 3_600),
                                    Level::Critical,
                                    "transaction-at-fee-ceiling",
                                    now,
                                    g,
                                );
                            }
                            Err(e) => {
                                self.drive_failed(&duty, &f, "replace", &e, now);
                                continue;
                            }
                        }
                    }
                    // Not one of its transactions reached the node, or the node dropped them: the latest is sent again
                    // as it is (same nonce, fees and hash), at the next poll after a failed send (not in the poll that
                    // failed it, which paged that once; by poll, not by second: a monitor started again at once after
                    // a top-up must send at its first poll, the anvil rehearsal's S9), otherwise a slot after its last
                    // try.
                    let resend = (f.send_failed && self.store.polls > f.tried_poll)
                        || wall >= tried_at.saturating_add(RESEND_AFTER);
                    // Sent again also when the look failed, and when its own last send failed though the node holds an
                    // older transaction of its nonce (a replacement refused for no funds): the same signed bytes, which
                    // a node holding them answers "already known".
                    if (known != Some(true) || f.send_failed) && resend {
                        let mut g = f.clone();
                        g.tried_at = wall;
                        self.store.inflight.insert(duty.clone(), g.clone());
                        self.save()?;
                        let sent = self.chain.transmit(&f).await;
                        if let Err(e) = &sent {
                            self.drive_failed(&duty, &f, "send again", e, now);
                            g.price_refused = crate::chain::price_refusal(e);
                            g.tried_poll = self.store.polls;
                        }
                        g.send_failed = sent.is_err();
                        self.store.inflight.insert(duty.clone(), g);
                        self.save()?;
                    }
                }
            }
        }
        Ok(())
    }

    /// A duty's transaction mined: the cancellation, pause or revocation is made.
    #[allow(clippy::too_many_arguments)]
    async fn landed(
        &mut self,
        duty: &str,
        alert: serde_json::Value,
        tx: alloy::primitives::B256,
        block: u64,
        time: u64,
        via: &crate::logos_send::Via,
        now: u64,
    ) -> Result<()> {
        if duty == PAUSE {
            return self.paused(alert, tx, block, time, via, now);
        }
        if let Some(k) = duty.strip_prefix(CANCEL) {
            return self.cancelled(k, alert, tx, block, time, via, now).await;
        }
        if let Some(index) = duty.strip_prefix(REVOKE).and_then(|i| i.parse::<u64>().ok()) {
            return self.revoked(index, alert, tx, block, time, via, now);
        }
        Ok(())
    }

    /// This monitor's cancellation of `k` mined: the candidate is cancelled by it, read again from that block on; a
    /// state cancelled `--pause-after-cancels` times brings the pause.
    #[allow(clippy::too_many_arguments)]
    async fn cancelled(
        &mut self,
        k: &str,
        mut f: serde_json::Value,
        tx: alloy::primitives::B256,
        block: u64,
        time: u64,
        via: &crate::logos_send::Via,
        now: u64,
    ) -> Result<()> {
        // Cancellations by anyone in blocks before this one (this one is in the store's events once read).
        let earlier = self.store.cancels_before(k, block);
        // The tracked entry is the submission this cancellation ended only if that submission came before it: a
        // resubmission read in the same poll is another candidate, decided on its own (marking it cancelled raised a
        // false cancellation-undone: a fresh review of these fixes).
        if let Some(t) = self.store.candidates.get_mut(k).filter(|t| t.submitted_log.is_none_or(|(b, _)| b <= block)) {
            t.status = Status::CancelledByUs;
            t.cancel_tx = Some(format!("{tx:#x}"));
            t.cancelled_at = Some(time);
            t.cancelled_block = Some(block);
        }
        self.save()?;
        let submitted_at = f.get("submittedAt").and_then(serde_json::Value::as_u64).unwrap_or_default();
        let deadline = f.get("deadline").and_then(serde_json::Value::as_u64).unwrap_or_default();
        f["tx"] = json!(format!("{tx:#x}"));
        f["block"] = json!(block);
        f["cancelledAt"] = json!(time);
        f["secondsAfterSubmission"] = json!(time.saturating_sub(submitted_at));
        f["secondsBeforeDeadline"] = json!(i128::from(deadline) - i128::from(time));
        f["via"] = via.to_json();
        self.raise(None, Level::Critical, "cancelled", now, f);
        if u32::try_from(earlier + 1).unwrap_or(u32::MAX) >= self.cfg.pause_after_cancels {
            self.raise(
                None,
                Level::Critical,
                "persistent-candidate",
                now,
                json!({ "newState": k, "cancellations": earlier + 1,
                        "next": "freeze authority: setCheckpointsFrozen(true)" }),
            );
            self.pause(now, "a cancelled state was submitted again").await?;
        }
        Ok(())
    }

    /// This monitor's revocation from `index` mined.
    #[allow(clippy::too_many_arguments)]
    fn revoked(
        &mut self,
        index: u64,
        mut g: serde_json::Value,
        tx: alloy::primitives::B256,
        block: u64,
        time: u64,
        via: &crate::logos_send::Via,
        now: u64,
    ) -> Result<()> {
        self.store.to_audit.remove(&index);
        self.store.finalized.insert(index, "revoked".into());
        self.store.revoked_at.insert(index, block);
        self.save()?;
        g["tx"] = json!(format!("{tx:#x}"));
        g["block"] = json!(block);
        g["revokedAt"] = json!(time);
        g["via"] = via.to_json();
        self.raise(None, Level::Critical, "revoked", now, g);
        Ok(())
    }

    async fn poll(&mut self) -> Result<()> {
        let (head, now) = self.chain.head().await?;
        self.head = head;
        if matches!(self.journal, Journal::Unread) {
            match self.chain.journal_binding().await {
                Ok(b) => self.journal = Journal::Known(b),
                // Read again at the next poll; meanwhile candidates are judged on their events' fields, unchecked
                // against the stored digest, and that is paged (a vault without the getters: none of this repository's).
                Err(e) => self.alert_once(
                    format!("journal-digest-unchecked:{}", now / 300),
                    Level::Critical,
                    "journal-digest-unchecked",
                    now,
                    json!({ "error": format!("{e:#}"),
                            "note": "the vault's lezConfigId, nMin or tMin could not be read: candidates are judged on \
                                     their events' fields, unchecked against the stored journal digest, until they are" }),
                ),
            }
        }
        let to = head.saturating_sub(self.cfg.confirmations);
        // Every poll reads the last --reorg-margin blocks before its cursor again, not only the new ones: a log one
        // answer left out (a lagging or load-balanced RPC) or a block a reorganisation replaced is read at a later
        // poll, not skipped for good (a second reviewer's M-1). Events read again are applied once (`apply`).
        let from = self.store.next_block.saturating_sub(self.cfg.reorg_margin).max(self.cfg.start_block);
        if from <= to {
            let events = self.chain.events(from, to, self.cfg.log_chunk).await?;
            self.apply_all(events, now);
            self.store.next_block = self.store.next_block.max(to + 1);
            self.save()?;
        }

        // All node sources at once, each within --command-timeout: a poll waits for the slowest, not for their sum
        // (a second reviewer's M-4).
        let timeout = self.cfg.command_timeout;
        let reads: Vec<(String, Result<NodeView>)> = std::thread::scope(|scope| {
            let readers: Vec<_> = self
                .cfg
                .nodes
                .iter()
                .map(|src| (src.label(), scope.spawn(move || src.read_with_timeout(timeout))))
                .collect();
            readers
                .into_iter()
                .map(|(label, r)| {
                    (label, r.join().unwrap_or_else(|_| Err(anyhow::anyhow!("the node reader panicked"))))
                })
                .collect()
        });
        let mut views: Vec<NodeView> = Vec::new();
        let mut unreadable = Vec::new();
        for (label, read) in reads {
            match read {
                Ok(v) => views.push(v),
                Err(e) => unreadable.push((label, format!("{e:#}"))),
            }
        }
        // One alert per node and hour of chain time; a candidate checked meanwhile uses the other nodes,
        // and with none the verdict is `Blind` (critical).
        for (node, error) in unreadable {
            self.alert_once(
                format!("node-unreadable:{node}:{}", now / 3600),
                Level::Warn,
                "node-unreadable",
                now,
                json!({ "node": node, "error": error }),
            );
        }
        // Transactions sent at earlier polls first (mined, replaced), so the reads below see their outcome; and again at
        // the end, for what this poll sent (a chain that mines at once, a restart).
        self.drive_in_flight(now).await?;
        self.recheck_revocations(to, now).await;
        self.recheck_pause(to, now).await;
        if let Some(why) = self.store.pause_wanted.clone() {
            self.pause(now, &why).await?;
        }
        self.watch_stall(&views, now).await?;
        self.audit_attestations(&views, now);
        self.report_founding_committee(&views, now);
        self.check_pending(&views, now, to).await?;
        self.audit_finalized(&views, now).await?;
        self.drive_in_flight(now).await?;
        Ok(())
    }

    /// With `--founding-committee`: says once per live key set how it differs from the committee the vault keeps. Added
    /// keys are a warning; a dropped key or another posting timeframe is critical (every new candidate that names the
    /// founding committee is then cancelled).
    fn report_founding_committee(&mut self, views: &[NodeView], now: u64) {
        let Some(f) = self.cfg.founding.clone() else { return };
        for v in views {
            let Some(live) = v.key_sets.last() else { continue };
            if live.keys == f.keys && live.posting_timeframe == f.posting_timeframe {
                continue;
            }
            let added: Vec<_> = live.keys.iter().filter(|k| !f.keys.contains(k)).collect();
            let dropped: Vec<_> = f.keys.iter().filter(|k| !live.keys.contains(k)).collect();
            let kept = dropped.is_empty() && live.posting_timeframe == f.posting_timeframe;
            self.alert_once(
                format!("founding-committee:{}:{}", v.node, hex::encode(live.hash())),
                if kept { Level::Warn } else { Level::Critical },
                "founding-committee-not-live",
                now,
                json!({ "node": v.node, "foundingN": f.n(), "foundingT": f.t(), "liveN": live.n(), "liveT": live.t(),
                        "added": added, "dropped": dropped, "foundingTimeframe": f.posting_timeframe,
                        "liveTimeframe": live.posting_timeframe,
                        "note": if kept { "the vault keeps its founding committee; the channel still has all of it" }
                                else { "candidates that name the founding committee are cancelled from here on" } }),
            );
        }
    }

    async fn watch_stall(&mut self, views: &[NodeView], now: u64) -> Result<()> {
        let Some(height) = views.iter().map(|v| v.final_height).min() else { return Ok(()) };
        if height > self.store.final_height || self.store.final_height_since == 0 {
            self.store.final_height = height;
            self.store.final_height_since = now;
            return Ok(());
        }
        let after = self.cfg.stall_pause_after;
        if after == 0 || now < self.store.final_height_since + after {
            return Ok(());
        }
        let since = self.store.final_height_since;
        self.alert_once(
            format!("stall:{height}:{since}"),
            Level::Critical,
            "final-tier-stalled",
            now,
            json!({ "finalHeight": height, "since": since, "seconds": now - since }),
        );
        // A pause a reorganisation took away is sent again by `recheck_pause`; one the freeze authority lifted stays
        // lifted for the rest of the pause's 12 hours.
        let recently = self.store.paused_at.is_some_and(|t| now < t + WATCHER_PAUSE);
        if self.policy.rule == Rule::A && !recently {
            self.pause(now, "final tier stalled").await?;
        }
        Ok(())
    }

    fn audit_attestations(&mut self, views: &[NodeView], now: u64) {
        let Some(d) = self.deployment else { return };
        for v in views {
            for f in audit_attestations(v, &d) {
                if f.is_good() {
                    continue;
                }
                let level = if f.is_misbehaviour() { Level::Critical } else { Level::Warn };
                let dedup = format!("attestation:{}:{}", v.node, serde_json::to_string(&f).unwrap_or_default());
                self.alert_once(dedup, level, "attestation-finding", now, json!({ "node": v.node, "finding": f }));
            }
        }
    }

    async fn check_pending(&mut self, views: &[NodeView], now: u64, block: u64) -> Result<()> {
        // Gone and stale remain falsifiable until the challenge window ends. With no submittedAt yet,
        // first_seen_at is a conservative lower bound for the submission time: it only extends the checks.
        let tracked: Vec<String> = self
            .store
            .candidates
            .iter()
            .filter(|(_, t)| {
                if t.status == Status::Pending {
                    return true;
                }
                if !matches!(t.status, Status::Gone | Status::Stale | Status::CancelledByUs) {
                    return false;
                }
                // This monitor's own cancellation is falsifiable too (a reorganisation can take it away and bring the
                // candidate back: a second review of these fixes): read again at blocks from its own on (before it,
                // the candidate is still there by right).
                if t.status == Status::CancelledByUs && t.cancelled_block.is_none_or(|b| block < b) {
                    return false;
                }
                let submitted_at =
                    if t.candidate.submitted_at == 0 { t.first_seen_at } else { t.candidate.submitted_at };
                let deadline = submitted_at.saturating_add(t.candidate.delta_at_submit).saturating_add(
                    u64::from(t.candidate.t.saturating_sub(1)).saturating_mul(self.policy.turn_seconds),
                );
                now <= deadline
            })
            .map(|(k, _)| k.clone())
            .collect();
        if tracked.is_empty() {
            return Ok(());
        }
        // The most urgent first: through Logos Core a cancellation waits for its receipt inline (up to the tx timeout;
        // the plain path does not wait), and a candidate
        // decided after another's wait must not be the one whose window was shorter (an independent review's M-2).
        let mut tracked = tracked;
        tracked.sort_by_key(|k| {
            self.store.candidates.get(k).map_or(u64::MAX, |t| {
                let submitted_at =
                    if t.candidate.submitted_at == 0 { t.first_seen_at } else { t.candidate.submitted_at };
                submitted_at
                    .saturating_add(t.candidate.delta_at_submit)
                    .saturating_add(u64::from(t.candidate.t.saturating_sub(1)).saturating_mul(self.policy.turn_seconds))
            })
        });
        let final_state = self.chain.final_state_at(block).await?;
        for k in tracked {
            let Some(mut t) = self.store.candidates.get(&k).cloned() else { continue };
            let onchain = self.chain.pending_at(t.candidate.new_state, block).await?;
            let terminal = match onchain {
                None => Some(TerminalRead::Gone),
                Some(_) if t.candidate.parent_state != final_state => Some(TerminalRead::Stale),
                Some(_) => None,
            };
            let previous = t.read.clone();
            let disagrees = previous
                .as_ref()
                .is_some_and(|p| p.block == block && (p.onchain != onchain || p.final_state != final_state));
            let passes = if !disagrees && previous.as_ref().is_some_and(|p| p.terminal == terminal) {
                previous.as_ref().map_or(1, |p| p.passes.saturating_add(1))
            } else {
                1
            };
            let current = CandidateRead { block, onchain, final_state, terminal, passes };
            if let Some(previous) = previous.filter(|_| disagrees) {
                self.alert_once(
                    format!("rpc-read-disagreement:{k}:{block}"),
                    Level::Warn,
                    "rpc-read-disagreement",
                    now,
                    json!({ "newState": k, "block": block, "previous": previous, "current": current }),
                );
            }
            t.read = Some(current);
            match onchain {
                // Our cancellation holds.
                None if t.status == Status::CancelledByUs => {
                    self.store.candidates.insert(k, t);
                    continue;
                }
                None => {
                    if passes < CANDIDATE_STATE_PASSES {
                        self.store.candidates.insert(k, t);
                        continue;
                    }
                    t.status = Status::Gone;
                    self.store.candidates.insert(k, t);
                    continue;
                }
                Some(onchain) => {
                    t.candidate.submitted_at = onchain.submitted_at;
                    t.candidate.delta_at_submit = onchain.delta_at_submit;
                    if terminal == Some(TerminalRead::Stale) {
                        if passes < CANDIDATE_STATE_PASSES {
                            self.store.candidates.insert(k, t);
                            continue;
                        }
                        t.status = Status::Stale;
                        self.store.candidates.insert(k, t);
                        continue;
                    }
                    if let Journal::Known(b) = self.journal {
                        if !crate::chain::journal_digest_matches(&b, &t.candidate, &onchain) {
                            // The vault's candidate at this state is not the submission whose fields this monitor would
                            // judge (an independent review's M1): a log left out, a replacement, or an inconsistent
                            // read. Never a pass on another candidate's fields: critical, no decision, and the logs from
                            // the submission on read again once per stored digest (rewound at every poll, the scan
                            // grew without bound: a fresh review of these fixes).
                            let fact = format!("journal-mismatch:{k}:{}", hex::encode(onchain.journal_digest.0));
                            if !self.store.alerted.contains(&fact) {
                                if let Some((at, _)) = t.submitted_log {
                                    self.store.next_block = self.store.next_block.min(at);
                                }
                            }
                            self.alert_once(
                                fact,
                                Level::Critical,
                                "journal-mismatch",
                                now,
                                json!({ "newState": k, "block": block, "storedDigest": onchain.journal_digest,
                                        "tipId": onchain.tip_id, "tipHash": onchain.tip_hash,
                                        "eventTipId": t.candidate.tip_id, "eventTipHash": t.candidate.tip_hash,
                                        "next": "the logs are read again from the submission; nothing is passed meanwhile" }),
                            );
                            t.verdict = None;
                            self.store.candidates.insert(k, t);
                            continue;
                        }
                    }
                    if t.status == Status::CancelledByUs {
                        self.alert_once(
                            format!("cancellation-undone:{k}:{}", t.cancel_tx.as_deref().unwrap_or("")),
                            Level::Critical,
                            "cancellation-undone",
                            now,
                            json!({ "newState": k, "cancelTx": t.cancel_tx, "cancelledBlock": t.cancelled_block,
                                    "block": block, "next": "deciding again: cancelling again if it is wrong" }),
                        );
                    }
                    // A terminal observation was wrong: resume deciding immediately, without waiting for
                    // another pass, so a recovered candidate cannot run out its cancellation window.
                    t.status = Status::Pending;
                }
            }
            let c = t.candidate.clone();
            let deadline = c.deadline(self.policy.turn_seconds);
            let verdict = evaluate_with(&self.policy, self.cfg.founding.as_ref(), &c, views, now);
            let base = json!({ "newState": k, "tipId": c.tip_id, "tipHash": c.tip_hash, "n": c.n, "t": c.t,
                               "submittedAt": c.submitted_at, "deadline": deadline });
            match &verdict {
                Verdict::Pass => {
                    let attested: Vec<_> = match self.deployment {
                        Some(d) => views
                            .iter()
                            .map(|v| json!({ "node": v.node, "attestedBy": attested_by(v, &d, c.tip_id, &c.tip_hash) }))
                            .collect(),
                        None => Vec::new(),
                    };
                    let mut f = base.clone();
                    f["attestations"] = json!(attested);
                    self.alert_once(format!("pass:{k}:{}", c.submitted_at), Level::Info, "candidate-passed", now, f);
                }
                Verdict::Wait { until, why } => {
                    let mut f = base.clone();
                    f["until"] = json!(until);
                    f["why"] = json!(why);
                    self.alert_once(format!("wait:{k}:{}", c.submitted_at), Level::Info, "candidate-waiting", now, f);
                }
                Verdict::Blind => {
                    self.alert_once(
                        format!("blind:{k}:{}", c.submitted_at),
                        Level::Critical,
                        "blind",
                        now,
                        base.clone(),
                    );
                }
                Verdict::Cancel { reason } => {
                    let mut f = base.clone();
                    f["reason"] = json!(reason);
                    if now >= deadline {
                        self.alert_once(
                            format!("late:{k}:{}", c.submitted_at),
                            Level::Critical,
                            "late",
                            now,
                            f.clone(),
                        );
                    }
                    if !self.can_cancel() {
                        self.alert_once(
                            format!("would-cancel:{k}:{}", c.submitted_at),
                            Level::Critical,
                            "would-cancel",
                            now,
                            f,
                        );
                    } else if self.store.inflight.contains_key(&format!("{CANCEL}{k}")) {
                        // Sent already and not yet mined: `drive_in_flight` looks for its receipt and replaces it at
                        // its nonce; a second send would only queue behind it.
                    } else {
                        // Broadcast and kept in flight: the next candidate is decided without waiting for this one's
                        // receipt (an independent review's H1). Through Logos Core the module still waits for it.
                        let started = self.chain.start_cancel(c.new_state, wall_secs(), self.min_nonce()).await;
                        let started = match started {
                            Ok(Start::InFlight(ready)) => {
                                t.verdict = Some(verdict.clone());
                                self.store.candidates.insert(k.clone(), t.clone());
                                // Kept even when the send fails: sent again at a later poll at its own nonce.
                                match self.keep_and_send(&format!("{CANCEL}{k}"), ready, f.clone(), now).await {
                                    Ok(()) => continue,
                                    Err(e) => Err(e),
                                }
                            }
                            other => other,
                        };
                        match started {
                            Ok(Start::Done(Sent::Mined { tx, block, time, via })) => {
                                t.verdict = Some(verdict.clone());
                                self.store.candidates.insert(k.clone(), t.clone());
                                self.cancelled(&k, f, tx, block, time, &via, now).await?;
                                continue;
                            }
                            Ok(Start::InFlight(_)) => unreachable!("made ready and kept above"),
                            Ok(Start::Done(Sent::Moot)) => {
                                t.status = Status::Gone;
                            }
                            Err(e) => {
                                // Retried at every poll; paged once per 5 minutes of chain time.
                                f["error"] = json!(format!("{e:#}"));
                                self.alert_once(
                                    format!("cancel-failed:{k}:{}", now / 300),
                                    Level::Critical,
                                    "cancel-failed",
                                    now,
                                    f,
                                );
                            }
                        }
                    }
                }
            }
            t.verdict = Some(verdict);
            self.store.candidates.insert(k, t);
        }
        Ok(())
    }

    /// Reads every revocation not yet `--reorg-margin` blocks deep again at `block` (an independent review's H3: a
    /// shallow reorganisation that took the revocation away left the wrong checkpoint finalised, marked `revoked` in
    /// the state file and never audited again). One no longer there sends the checkpoint back to its audit, with a
    /// critical `revocation-undone`: alerted, and revoked again by a freeze authority. One deep enough is let go.
    async fn recheck_revocations(&mut self, block: u64, now: u64) {
        let due: Vec<(u64, u64)> = self.store.revoked_at.iter().map(|(i, b)| (*i, *b)).collect();
        for (index, at) in due {
            if block < at {
                continue; // the pinned block is before the revocation's: nothing to see yet
            }
            let (revoked, finalized_at) = match self.chain.checkpoint_at(index, block).await {
                Ok(r) => r,
                Err(e) => {
                    // Kept, read again at the next poll; paged, as a failed look at a transaction is (a review of the
                    // H3 fix: printed only, the recovery could stay off unseen).
                    self.alert_once(
                        format!("revocation-recheck-failed:{index}:{}", now / 300),
                        Level::Critical,
                        "revocation-recheck-failed",
                        now,
                        json!({ "index": index, "revokedAt": at, "block": block, "error": format!("{e:#}") }),
                    );
                    continue;
                }
            };
            if revoked {
                if block > at.saturating_add(self.cfg.reorg_margin) {
                    self.store.revoked_at.remove(&index);
                }
                continue;
            }
            self.store.revoked_at.remove(&index);
            self.store.finalized.remove(&index);
            let candidate = self.store.finalized_by.get(&index).cloned();
            let next = match candidate.clone() {
                Some(c) => {
                    self.store.to_audit.insert(index, c);
                    // Its audit alerts again (the first `finalized-wrong` of this finalisation is in `alerted`).
                    let earlier = format!("finalized-wrong:{index}:");
                    self.store.alerted.retain(|k| !k.starts_with(&earlier));
                    "audited again: revokeFrom by the freeze authority if it is still wrong"
                }
                // A state file from before the finalisation events were kept (a review of the H3 fix): its journal is
                // not here, so it cannot be audited again by this monitor.
                None => {
                    "its finalisation is not in this monitor's state, so it is not audited again: check it and \
                         revokeFrom by hand (the freeze authority) if it is wrong"
                }
            };
            self.alert_once(
                format!("revocation-undone:{index}:{at}:{block}"),
                Level::Critical,
                "revocation-undone",
                now,
                json!({ "index": index, "revokedAt": at, "block": block, "finalizedAt": finalized_at,
                        "newState": candidate.as_ref().map(|c| key(&c.new_state)), "next": next }),
            );
        }
    }

    /// Reads this monitor's last pause again at `block` until it is `--reorg-margin` blocks deep: one a reorganisation
    /// took away is wanted again ([`Store::pause_wanted`], sent at this poll), with a critical `pause-undone`.
    async fn recheck_pause(&mut self, block: u64, now: u64) {
        let Some((at, why, tx)) = self.store.pause_landed.clone() else { return };
        if block < at {
            return;
        }
        // Its own transaction, not the vault's frozen-until: a freeze authority that lifts the pause sets that too, and
        // a lift is not a reorganisation (a fresh review of these fixes: the lift was undone by a new pause).
        let Ok(hash) = tx.parse::<alloy::primitives::B256>() else { return };
        match crate::chain::receipt_block(&self.chain.p, hash).await {
            Ok(Some(_)) => {
                if block > at.saturating_add(self.cfg.reorg_margin) {
                    self.store.pause_landed = None;
                }
            }
            Ok(None) => {
                self.store.pause_landed = None;
                self.store.pause_wanted = Some(why.clone());
                self.alert_once(
                    format!("pause-undone:{at}:{block}"),
                    Level::Critical,
                    "pause-undone",
                    now,
                    json!({ "pausedAt": at, "block": block, "tx": tx, "why": why,
                            "next": "its transaction is no longer in the chain: the pause is sent again" }),
                );
            }
            Err(e) => self.alert_once(
                format!("pause-recheck-failed:{}", now / 300),
                Level::Critical,
                "pause-recheck-failed",
                now,
                json!({ "pausedAt": at, "block": block, "error": format!("{e:#}") }),
            ),
        }
    }

    async fn audit_finalized(&mut self, views: &[NodeView], now: u64) -> Result<()> {
        if views.is_empty() {
            return Ok(());
        }
        let todo: Vec<u64> = self.store.to_audit.keys().copied().collect();
        for index in todo {
            let Some(c) = self.store.to_audit.get(&index).cloned() else { continue };
            let Some(reason) = audit_finalized(self.cfg.founding.as_ref(), &c, views, now) else {
                self.store.to_audit.remove(&index);
                self.store.finalized.insert(index, "ok".into());
                continue;
            };
            let (revoked, finalized_at) = self.chain.checkpoint(index).await?;
            if revoked {
                self.store.to_audit.remove(&index);
                self.store.finalized.insert(index, "revoked".into());
                // Revoked by someone, read at the latest block: dated two blocks after the poll's head, so the pinned
                // re-read starts where it is certainly in (from the scan cursor, it raised a false revocation-undone).
                self.store.revoked_at.insert(index, self.head.saturating_add(2));
                continue;
            }
            let revoke_by = finalized_at + self.revoke_window;
            let f = json!({ "index": index, "newState": key(&c.new_state), "tipId": c.tip_id, "tipHash": c.tip_hash,
                            "reason": reason, "finalizedAt": finalized_at, "revokeBy": revoke_by,
                            "action": format!("revokeFrom({index}) by the freeze authority before {revoke_by}") });
            self.alert_once(
                format!("finalized-wrong:{index}:{finalized_at}"),
                Level::Critical,
                "finalized-wrong",
                now,
                f.clone(),
            );
            if !self.is_freeze || self.cfg.dry_run {
                continue; // the multisig acts on the alert; audited again next poll until revoked
            }
            let duty = format!("{REVOKE}{index}");
            if self.store.inflight.contains_key(&duty) {
                continue; // sent, not yet mined: `drive_in_flight` looks after it
            }
            let started = match self.chain.start_revoke(index, wall_secs(), self.min_nonce()).await {
                Ok(Start::InFlight(ready)) => match self.keep_and_send(&duty, ready, f.clone(), now).await {
                    Ok(()) => continue,
                    Err(e) => Err(e), // kept: sent again at a later poll
                },
                other => other,
            };
            match started {
                Ok(Start::Done(Sent::Mined { tx, block, time, via })) => {
                    self.revoked(index, f, tx, block, time, &via, now)?;
                }
                Ok(Start::InFlight(_)) => unreachable!("made ready and kept above"),
                Ok(Start::Done(Sent::Moot)) => {
                    self.store.to_audit.remove(&index);
                    self.store.finalized.insert(index, "revoked".into());
                    self.store.revoked_at.insert(index, self.head.saturating_add(2));
                }
                Err(e) => self.alert_once(
                    format!("revoke-failed:{index}:{}", now / 300),
                    Level::Critical,
                    "revoke-failed",
                    now,
                    json!({ "index": index, "error": format!("{e:#}") }),
                ),
            }
        }
        Ok(())
    }
}

/// Runs the monitor until `max_polls` or a signal (SIGINT, SIGTERM); the state file is current at every exit.
/// Runs until SIGTERM or SIGINT (or `max_polls`): the binary.
pub async fn run(cfg: Config, chain: Chain, alerts: Alerts) -> Result<()> {
    run_with(cfg, chain, alerts, None).await
}

/// [`run`]; with `stop`, the loop ends when `stop` turns true (or its sender is dropped) instead of on
/// a signal, and no signal handler is installed: the Logos module, whose process's signals are the
/// host's.
pub async fn run_with(
    cfg: Config,
    chain: Chain,
    alerts: Alerts,
    mut stop: Option<tokio::sync::watch::Receiver<bool>>,
) -> Result<()> {
    let rule = chain.rule().await?;
    let turn_seconds = chain.turn_seconds().await?;
    let revoke_window = chain.revoke_window().await?;
    let freeze = chain.freeze_authority().await?;
    let watchers = chain.watchers().await?;
    let me = chain.me;
    let is_watcher = me.is_some_and(|m| watchers.contains(&m));
    let is_freeze = me == Some(freeze);
    let deployment = match cfg.channel_id {
        Some(channel) => {
            let mut evm_chain_id = [0u8; 32];
            evm_chain_id[24..].copy_from_slice(&cfg.chain_id.to_be_bytes());
            Some(Deployment {
                evm_chain_id,
                vault: cfg.vault.into_array(),
                lez_config_id: chain.lez_config_id().await?.0,
                channel_id: channel.0,
            })
        }
        None => None,
    };
    let vault_label = format!("{:#x}", cfg.vault);
    // One monitor per state file (and so per key): an OS lock, released when the process ends, even by SIGKILL.
    let lock_path = cfg.state.with_extension("lock");
    let lock = std::fs::OpenOptions::new().create(true).truncate(false).write(true).open(&lock_path)?;
    if let Err(e) = lock.try_lock() {
        bail!("{} is held by another monitor ({e:?})", lock_path.display());
    }
    let (mut store, resumed) = Store::load_or_new(&cfg.state, &vault_label, cfg.start_block)?;
    if resumed {
        store.next_block = store.next_block.saturating_sub(cfg.reorg_margin).max(cfg.start_block);
    }
    let policy = Policy { rule, turn_seconds, b_lag_grace: cfg.b_lag_grace, delta_g: cfg.delta_g, margin: cfg.margin };
    let (_, now) = chain.head().await?;
    alerts.emit(
        Level::Info,
        "started",
        now,
        json!({ "vault": vault_label, "rule": rule, "me": me.map(|m| format!("{m:#x}")), "isWatcher": is_watcher,
                "isFreezeAuthority": is_freeze, "dryRun": cfg.dry_run, "resumed": resumed, "nextBlock": store.next_block,
                "pendingKnown": store.candidates.values().filter(|t| t.status == Status::Pending).count(),
                "policy": policy, "foundingCommittee": cfg.founding, "nodes": cfg.nodes.iter().map(NodeSource::label).collect::<Vec<_>>(),
                "ethVia": crate::logos_eth::via(),
                "lezVia": cfg.nodes.iter().map(|n| match n {
                    NodeSource::LezCore(s) => json!({ "path": "logos", "module": "lez_core", "node": s.label,
                        "reads": "getLastFinalizedBlockId (the node's tip), getBlocks and getBlockById (bedrock_status)",
                        "keySets": format!("{}/channel/{} (the Logos Blockchain node's HTTP API)", s.keys, s.channel) }),
                    other => json!({ "path": other.label() }),
                }).collect::<Vec<_>>(),
                "sendVia": chain.logos.as_ref().map_or_else(
                    || json!("plain"),
                    |r| json!({ "path": "logos", "module": crate::logos_send::TX_SENDER, "from": format!("{:#x}", r.from),
                                "fallback": r.fallback }),
                ) }),
    );
    if !is_watcher && !is_freeze {
        alerts.emit(
            Level::Warn,
            "not-a-watcher",
            now,
            json!({ "me": me.map(|m| format!("{m:#x}")), "note": "decides and alerts only" }),
        );
    }
    let mut ctx = Ctx {
        cfg,
        chain,
        alerts,
        store,
        policy,
        revoke_window,
        is_watcher,
        is_freeze,
        deployment,
        journal: Journal::Unread,
        head: 0,
    };
    ctx.save()?;

    let mut term = match stop {
        None => Some(tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())?),
        Some(_) => None,
    };
    let mut polls = 0u64;
    let mut failing_since: Option<u64> = None;
    loop {
        match ctx.poll().await {
            Ok(()) => failing_since = None,
            Err(e) => {
                // Wall clock here: the chain may be what fails. One alert per 10 minutes; critical once
                // the polls have failed for 5 minutes (the watcher cannot see new candidates).
                let wall = wall_secs();
                let since = *failing_since.get_or_insert(wall);
                let level = if wall - since >= 300 { Level::Critical } else { Level::Warn };
                // The chain may be what does not answer: its head is waited for 10 s at most.
                let (_, now) = tokio::time::timeout(Duration::from_secs(10), ctx.chain.head())
                    .await
                    .ok()
                    .and_then(Result::ok)
                    .unwrap_or((0, 0));
                ctx.alert_once(
                    format!("poll-failed:{}:{level:?}", wall / 600),
                    level,
                    "poll-failed",
                    now,
                    json!({ "error": format!("{e:#}"), "failingForSeconds": wall - since }),
                );
            }
        }
        let budget = ctx.alerts.cmd_timeout;
        ctx.deliver_due(wall_secs(), budget);
        ctx.store.polls += 1;
        ctx.save()?;
        polls += 1;
        if ctx.cfg.max_polls.is_some_and(|m| polls >= m) {
            break;
        }
        match (stop.as_mut(), term.as_mut()) {
            (Some(rx), _) => tokio::select! {
                () = tokio::time::sleep(ctx.cfg.poll) => {}
                _ = rx.wait_for(|stopped| *stopped) => break,
            },
            (None, Some(term)) => tokio::select! {
                () = tokio::time::sleep(ctx.cfg.poll) => {}
                _ = tokio::signal::ctrl_c() => break,
                _ = term.recv() => break,
            },
            (None, None) => unreachable!("a signal handler is installed when there is no stop channel"),
        }
    }
    let (_, now) = ctx.chain.head().await.unwrap_or((0, 0));
    ctx.alerts.emit(
        Level::Info,
        "stopped",
        now,
        json!({ "polls": polls, "nextBlock": ctx.store.next_block,
                // What a later start finds in flight, and what the monitor asked of Logos Core's modules (RFP-022 U.3).
                "inFlight": ctx.store.inflight.keys().collect::<Vec<_>>(),
                "moduleCalls": crate::logos_send::call_counts(), "ethRpcCalls": crate::logos_eth::calls(),
                "nodeKeySetReads": crate::lezcore::node_reads(),
                "lezCoreFinal": crate::lezcore::cached_heights() }),
    );
    let saved = ctx.save();
    drop(lock);
    saved
}

#[cfg(test)]
mod tests;
