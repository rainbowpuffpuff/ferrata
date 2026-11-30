//! The daemon: poll, assess, alert on changes, keep a status file and the headers seen, stop cleanly.
//!
//! An alert is emitted when it is first raised, again every `repeat_s` while it holds, again at the next poll while
//! the alert command fails to take it, and a `recovered` alert (info) when a poll that can judge it no longer raises
//! it. An outage is not a recovery: a poll that cannot read the instance judges nothing, one with too few providers
//! for a verdict judges no divergence, and one without any provider's finalized slot judges no stall, so what was
//! raised is held through it.
//!
//! Every finalized header the instance shows is remembered with the providers' verdict (`state_file`), and judged
//! again, whether or not the instance has moved on, until the verdict is settled, which needs every configured
//! provider counted (one behind its slot, down or on another chain leaves it unsettled); at most [`RECHECK_PER_POLL`]
//! a poll, the newly judgeable first, then the least recently judged (more due raise `recheck-backlog`). So a forged
//! header the providers could not judge when the instance showed it (ahead of their finality) is judged once they have
//! finalized its slot. A header found diverged, or ahead (too new, or ahead of every provider), stays raised
//! (`instance-diverged`, `instance-ahead`, one alert per header) whether the instance moves on or the providers drop
//! out, until a settled confirmation: every configured provider has finalized its slot and holds the header. The loop ends after `max_polls`, or on
//! the stop flag (SIGTERM or SIGINT in the binary) after the poll in hand.
//!
//! The record is kept by slot and root ([`Record`]): another header at a slot on record (the program never replaces a
//! finalized header at its slot, so the instance's history changed under the monitor) is kept beside the earlier one,
//! which stays judged and raised on its own, and raises `instance-conflict` (critical) for as long as both are on record.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

use anyhow::{Context as _, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::alert::{Alert, Level, Sink};
use crate::source::{classify, query_providers, read_state, view_at, Bounds, Provider, StateSource, Target, Unreadable, OUT_OF_BUDGET};
use crate::{assess, finalizers, judge, parse_root, Ahead, Assessment, Divergence, Policy, ProviderView};
use ferrata_lez_wire::InstanceState;

/// Earlier headers judged again per poll, at most: the newly judgeable first, then the least recently judged
/// (`due_order`). More due raise `recheck-backlog` (warning).
pub const RECHECK_PER_POLL: usize = 8;

/// The chain's clock: `start_s` at the start, then the wall clock's progress (UNIX seconds).
#[derive(Clone, Copy, Debug)]
pub struct Clock {
    start_s: u64,
    started: Instant,
}

impl Clock {
    pub fn at(start_s: u64) -> Self {
        Self { start_s, started: Instant::now() }
    }

    pub fn system() -> Self {
        Self::at(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or_default())
    }

    pub fn now(&self) -> u64 {
        self.start_s.saturating_add(self.started.elapsed().as_secs())
    }
}

pub struct Watch {
    pub state: StateSource,
    pub target: Option<Target>,
    pub providers: Vec<Provider>,
    pub policy: Policy,
    pub interval_s: u64,
    pub repeat_s: u64,
    pub max_polls: Option<u64>,
    /// Each HTTP request's timeout, within the poll's budget.
    pub timeout_s: u64,
    /// One poll's budget: its reads (a `cmd:` source included) and every provider's answers ([`Bounds`]).
    pub poll_budget_s: u64,
    /// Variables of the monitor's environment a `cmd:` source gets besides [`crate::child::KEPT_ENV`].
    pub pass_env: Vec<String>,
    pub clock: Clock,
    pub sink: Sink,
    pub status_file: Option<PathBuf>,
    pub state_file: Option<PathBuf>,
}

/// A finalized header the instance has shown, with the providers' verdict.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Seen {
    pub root: String,
    pub first_seen_s: u64,
    /// The latest verdict: `unconfirmed` never replaces one, and `diverged` is replaced only by a settled confirmation.
    pub divergence: Divergence,
    /// Confirmed or contested with every configured provider counted (each has finalized the slot, or holds another
    /// block there): not judged again. A verdict reached while a provider was behind, down or on another chain is not
    /// settled: that provider may count against the header once it can (review B3, L1). Absent from a state file
    /// written before this field: read as settled when its verdict is confirmed or contested (an unconfirmed or
    /// diverged header is judged again; a confirmed one, which an older provider may no longer serve, is not).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub settled: Option<bool>,
    /// `too-new` (seen younger than the finality delay) or ahead of every provider: raised until a settled confirmation.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ahead: Option<Ahead>,
    /// The chain's clock at its latest judgement (the order of re-judgement: the least recently judged first).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub last_judged_s: Option<u64>,
    /// The providers on the instance's chain that had finalized its slot at its latest judgement (`finalizers`): one
    /// that has since makes the header newly judgeable.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub finalized_by: Option<Vec<String>>,
}

impl Seen {
    fn new(root: String, now: u64) -> Self {
        Self {
            root,
            first_seen_s: now,
            divergence: Divergence::Unconfirmed,
            settled: Some(false),
            ahead: None,
            last_judged_s: None,
            finalized_by: None,
        }
    }

    pub fn is_settled(&self) -> bool {
        self.settled.unwrap_or(matches!(self.divergence, Divergence::Confirmed | Divergence::Contested))
    }

    /// Confirmed with every configured provider counted: each has finalized the slot and holds the header.
    fn settled_confirmed(&self) -> bool {
        self.divergence == Divergence::Confirmed && self.is_settled()
    }

    /// Records a verdict reached with `uncounted` configured providers not counted. Only a settled confirmation
    /// replaces `diverged` and clears `ahead`: a confirmation by the providers that answered while others could not
    /// count (an outage of the honest ones, say) clears nothing.
    fn record(&mut self, d: Divergence, uncounted: usize) {
        if d == Divergence::Unconfirmed {
            return;
        }
        let settled_confirmation = d == Divergence::Confirmed && uncounted == 0;
        if self.divergence != Divergence::Diverged || settled_confirmation {
            self.divergence = d;
        }
        self.settled = Some(matches!(self.divergence, Divergence::Confirmed | Divergence::Contested) && uncounted == 0);
        if settled_confirmation {
            self.ahead = None;
        }
    }

    /// Stamps a judgement at `now` with the providers that had finalized the slot.
    fn judged(&mut self, now: u64, finalized_by: Vec<String>) {
        self.last_judged_s = Some(now);
        self.finalized_by = Some(finalized_by);
    }

    fn note_ahead(&mut self, a: Option<Ahead>) {
        match a {
            Some(Ahead::TooNew) => self.ahead = Some(Ahead::TooNew),
            Some(Ahead::AheadOfProviders) if self.ahead.is_none() && !self.settled_confirmed() => self.ahead = a,
            _ => {}
        }
    }
}

/// Every finalized header the instance has shown, by slot, each with the providers' verdict: one a slot, unless the
/// instance's history changed under the monitor (a LEZ reorg, a sequencer restored onto another history, a source that
/// shows another instance state, or a forger's doing). Another header at a slot on record is kept beside the earlier
/// one, in the order shown, and each is judged and raised on its own: a healthy later header no longer replaces a
/// diverged earlier one and clears its alarm, which only that header's own settled confirmation does (an independent
/// review of the integrated monitor, 30 November 2026, M4). The state file keeps a slot with one header as it always
/// did, `{"<slot>": {...}}`, and a slot with more as the list of them, `{"<slot>": [{...}, {...}]}`.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Record(pub BTreeMap<u64, Vec<Seen>>);

impl Record {
    /// Every header on record, with its slot.
    pub fn headers(&self) -> impl Iterator<Item = (u64, &Seen)> {
        self.0.iter().flat_map(|(slot, at)| at.iter().map(move |e| (*slot, e)))
    }

    /// The header `root` at `slot`, if on record.
    pub fn get(&self, slot: u64, root: &str) -> Option<&Seen> {
        self.0.get(&slot)?.iter().find(|e| e.root == root)
    }

    fn get_mut(&mut self, slot: u64, root: &str) -> Option<&mut Seen> {
        self.0.get_mut(&slot)?.iter_mut().find(|e| e.root == root)
    }

    /// The header `root` at `slot`, entered at `now` when the instance shows it there for the first time (after any
    /// other header the slot holds).
    fn show(&mut self, slot: u64, root: &str, now: u64) -> &mut Seen {
        let at = self.0.entry(slot).or_default();
        let i = match at.iter().position(|e| e.root == root) {
            Some(i) => i,
            None => {
                at.push(Seen::new(root.to_string(), now));
                at.len() - 1
            }
        };
        &mut at[i]
    }
}

#[derive(Serialize)]
#[serde(untagged)]
enum AtSlotRef<'a> {
    One(&'a Seen),
    Many(&'a [Seen]),
}

#[derive(Deserialize)]
#[serde(untagged)]
enum AtSlot {
    One(Seen),
    Many(Vec<Seen>),
}

impl Serialize for Record {
    fn serialize<S: serde::Serializer>(&self, s: S) -> std::result::Result<S::Ok, S::Error> {
        use serde::ser::SerializeMap as _;
        let mut m = s.serialize_map(Some(self.0.len()))?;
        for (slot, at) in &self.0 {
            match at.as_slice() {
                [one] => m.serialize_entry(slot, &AtSlotRef::One(one))?,
                many => m.serialize_entry(slot, &AtSlotRef::Many(many))?,
            }
        }
        m.end()
    }
}

impl<'de> Deserialize<'de> for Record {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> std::result::Result<Self, D::Error> {
        let slots = BTreeMap::<u64, AtSlot>::deserialize(d)?;
        Ok(Self(
            slots
                .into_iter()
                .map(|(slot, at)| (slot, match at {
                    AtSlot::One(e) => vec![e],
                    AtSlot::Many(v) => v,
                }))
                .filter(|(_, at)| !at.is_empty())
                .collect(),
        ))
    }
}

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct Summary {
    pub polls: u64,
    pub emitted: Vec<Alert>,
    pub seen: Record,
    pub last: Option<Assessment>,
}

/// One poll: the instance's state, the chain's clock read once the state is in (a slow read must not make the header
/// look younger than it is: review B3, L3), then the providers at the instance's finalized slot (at once, within `b`),
/// then the decision.
pub fn poll(state: &StateSource, target: Option<&Target>, providers: &[Provider], policy: &Policy, clock: &Clock, b: &Bounds) -> Result<Assessment> {
    poll_views(state, target, providers, policy, clock, b).map(|(_, _, _, a)| a)
}

/// `poll`, with the clock's reading, the state and the providers' views.
fn poll_views(
    state: &StateSource,
    target: Option<&Target>,
    providers: &[Provider],
    policy: &Policy,
    clock: &Clock,
    b: &Bounds,
) -> Result<(u64, InstanceState, Vec<ProviderView>, Assessment)> {
    let s = read_state(state, target, b)?;
    let now_s = clock.now();
    let slot = ferrata_core::witness::CompactStore::decode(&s.store)
        .map_err(|e| anyhow::anyhow!("the instance's store does not decode: {e:?}"))
        .context(Unreadable::Decode)?
        .finalized
        .slot;
    // The current header's answers within half of what is left: a provider that does not answer (with a --timeout as
    // long as the budget) cannot take the whole budget from the earlier headers judged again after them.
    let views = query_providers(providers, slot, &b.half());
    let a = assess(&s, &views, now_s, policy).context(Unreadable::Decode)?;
    Ok((now_s, s, views, a))
}

/// The earlier headers to judge again this poll, at most `per_poll`: the due ones (not settled, not the `current` slot
/// and root, at a slot some provider has finalized: `highest`), first the newly judgeable (a provider on the instance's
/// chain has finalized the slot since the header was last judged, so it may count now: `final_now(slot)` against the
/// header's `finalized_by`), then the least recently judged, then the oldest. So a header that becomes judgeable is
/// judged at the next poll unless more than `per_poll` do at once, and every due header within ⌈due / per_poll⌉ polls:
/// undecidable headers cannot hold the budget (review B3, L2). An earlier header at the current slot (another root) is
/// due like any other. Returns their slots and roots, the number due and the number newly judgeable.
fn due_order(
    seen: &Record,
    current: (u64, &str),
    highest: u64,
    final_now: &dyn Fn(u64) -> Vec<String>,
    per_poll: usize,
) -> (Vec<(u64, String)>, usize, usize) {
    let mut due: Vec<(bool, u64, u64, &str)> = seen
        .headers()
        .filter(|(slot, e)| (*slot, e.root.as_str()) != current && *slot <= highest && !e.is_settled())
        .map(|(slot, e)| {
            let then = e.finalized_by.as_deref().unwrap_or(&[]);
            let newly = final_now(slot).iter().any(|n| !then.contains(n));
            (!newly, e.last_judged_s.unwrap_or(0), slot, e.root.as_str())
        })
        .collect();
    let (n, newly) = (due.len(), due.iter().filter(|d| !d.0).count());
    due.sort_unstable();
    (due.into_iter().take(per_poll).map(|d| (d.2, d.3.to_string())).collect(), n, newly)
}

/// Judges again the earlier headers `due_order` picks: each provider is asked for their slots in turn, the providers
/// at once, within the poll's budget `b` (a slow provider holds up only its own answers). A header whose judgement the
/// budget cut short (a provider not heard from for it) counts its verdict, which cannot settle or clear anything with
/// a provider uncounted, but is not stamped as judged: it keeps its place in the order. Returns the number due and
/// newly judgeable, or `None` when no provider gave a finalized slot (nothing can be judged).
#[allow(clippy::too_many_arguments)]
fn recheck(
    seen: &mut Record,
    current: (u64, &str),
    s: &InstanceState,
    providers: &[Provider],
    views: &[ProviderView],
    w: &Watch,
    b: &Bounds,
    now: u64,
) -> Option<(usize, usize)> {
    let highest = views.iter().filter(|v| v.error.is_none()).filter_map(|v| v.finalized_slot).max()?;
    let final_now = |slot: u64| finalizers(&s.config, slot, views);
    let (headers, due, newly) = due_order(seen, current, highest, &final_now, RECHECK_PER_POLL);
    let slots: Vec<u64> = headers.iter().map(|h| h.0).collect();
    let answers: Vec<Vec<ProviderView>> = std::thread::scope(|sc| {
        let asked: Vec<_> = providers
            .iter()
            .zip(views)
            .map(|(p, v)| {
                let slots = &slots;
                sc.spawn(move || slots.iter().map(|slot| view_at(p, v, *slot, b)).collect::<Vec<_>>())
            })
            .collect();
        asked
            .into_iter()
            .zip(views)
            .map(|(h, v)| h.join().unwrap_or_else(|_| slots.iter().map(|_| ProviderView { error: Some("the query panicked".into()), ..v.clone() }).collect()))
            .collect()
    });
    for (i, (slot, root)) in headers.into_iter().enumerate() {
        let at: Vec<ProviderView> = answers.iter().map(|a| a[i].clone()).collect();
        // Cut short: a provider usable this poll that the budget stopped before it answered for this header (one that
        // failed for the current header is not asked, and does not count, as before).
        let cut = at.iter().zip(views).any(|(v, cur)| cur.error.is_none() && v.error.as_deref().is_some_and(|e| e.contains(OUT_OF_BUDGET)));
        let j = parse_root(&root).ok().map(|r| judge(&s.config, slot, &r, &at, &w.policy));
        if let Some(e) = seen.get_mut(slot, &root) {
            if let Some(j) = j {
                e.record(j.divergence, j.uncounted);
            }
            if !cut {
                e.judged(now, final_now(slot));
            }
        }
    }
    Some((due, newly))
}

/// The alerts every header on record keeps raised: diverged (until a settled confirmation), too new, ahead of every
/// provider; and, for a header the instance showed at a slot where it had shown another, `instance-conflict`, for as
/// long as both are on record (the program never replaces a finalized header at its slot: at most one of them is the
/// canonical block there, and what consumed the earlier one may have acted on it).
fn on_record(seen: &Record, instance: &str, current: (u64, &str)) -> Vec<Alert> {
    let mut out = Vec::new();
    for (slot, at) in &seen.0 {
        for (i, e) in at.iter().enumerate() {
            let is_current = (*slot, e.root.as_str()) == current;
            if e.divergence == Divergence::Diverged {
                out.push(
                    Alert::new(Level::Critical, "instance-diverged", "a finalized header the instance showed is not the canonical block at its slot: freeze what consumes this instance")
                        .with("instance", instance)
                        .with("slot", *slot)
                        .with("instance_root", &e.root)
                        .with("current", is_current)
                        .with("first_seen_s", e.first_seen_s),
                );
            }
            if let Some(why) = e.ahead {
                out.push(
                    Alert::new(Level::Critical, "instance-ahead", "a finalized header the instance showed is ahead of the chain's finality: freeze what consumes this instance")
                        .with("instance", instance)
                        .with("why", why)
                        .with("slot", *slot)
                        .with("instance_root", &e.root)
                        .with("current", is_current)
                        .with("first_seen_s", e.first_seen_s),
                );
            }
            if i > 0 {
                out.push(
                    Alert::new(Level::Critical, "instance-conflict", "the instance showed another finalized header at a slot where it had shown one: its history changed, at most one of them is the canonical block, and what consumed the earlier one may have acted on it: freeze what consumes this instance")
                        .with("instance", instance)
                        .with("slot", *slot)
                        .with("instance_root", &e.root)
                        .with("earlier_roots", at[..i].iter().map(|x| x.root.as_str()).collect::<Vec<_>>())
                        .with("current", is_current)
                        .with("first_seen_s", e.first_seen_s),
                );
            }
        }
    }
    out
}

/// An alert raised and not cleared: the latest of it, when it was last emitted, and whether the alert command took it.
struct Raised {
    alert: Alert,
    last: u64,
    delivered: bool,
}

/// The alert kinds a poll could not judge, whose raised alerts it holds.
enum Unjudged {
    All,
    Kinds(Vec<&'static str>),
}

impl Unjudged {
    fn holds(&self, kind: &str) -> bool {
        match self {
            Unjudged::All => true,
            Unjudged::Kinds(k) => k.contains(&kind),
        }
    }
}

/// An alert's identity: its kind and provider; a header's alarms, its kind, slot and root (one alert per header).
fn key(a: &Alert) -> String {
    match a.kind.as_str() {
        "instance-diverged" | "instance-ahead" | "instance-conflict" => format!(
            "{}@{}:{}",
            a.kind,
            a.fields.get("slot").and_then(|v| v.as_u64()).unwrap_or_default(),
            a.fields.get("instance_root").and_then(|v| v.as_str()).unwrap_or("")
        ),
        _ => format!("{}:{}", a.kind, a.fields.get("provider").and_then(|v| v.as_str()).unwrap_or("")),
    }
}

fn write_atomic(path: &PathBuf, text: &str) {
    let tmp = path.with_extension("tmp");
    if let Err(e) = std::fs::write(&tmp, text).and_then(|()| std::fs::rename(&tmp, path)) {
        eprintln!("attest-monitor: {}: {e}", path.display());
    }
}

/// The wall clock, UNIX seconds (the status file's times: what reads the file compares them with its own clock).
fn wall_s() -> u64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or_default()
}

/// The status file's document after a poll. It was written only after a poll that read the instance, so an instance
/// that could not be read (its account gone, its state no longer decoding) left the last healthy assessment, and its
/// low lag, as what the host's status and alarms read (an independent review of the integrated monitor, 30 November
/// 2026, M5). Now: after a poll that read the instance, its assessment with `status: ok`; after one that could not,
/// `status: unreadable`, why (`error_class`: source, absent or decode; `error`) and no assessment of its own (the last
/// one's lag and verdict would read as current). Either way `alerts` is every alert raised or held after the poll (a
/// fraud record stays listed while the instance cannot be read), `written_s` the wall clock at the write,
/// `last_success_s` that of the last poll that read the instance (kept across restarts, null when none is known) and
/// `status_age_s` the difference.
fn status_document(
    poll: std::result::Result<&Assessment, &(Unreadable, String)>,
    instance: Option<String>,
    alerts: &BTreeMap<String, Alert>,
    last_success_s: Option<u64>,
    written_s: u64,
) -> Value {
    let (mut doc, status) = match poll {
        Ok(a) => (serde_json::to_value(a).unwrap_or_else(|_| json!({})), "ok"),
        Err((class, error)) => (json!({ "instance_id": instance, "error_class": class, "error": error }), "unreadable"),
    };
    if let Some(o) = doc.as_object_mut() {
        o.insert("status".into(), json!(status));
        o.insert("alerts".into(), json!(alerts.values().collect::<Vec<_>>()));
        o.insert("written_s".into(), json!(written_s));
        o.insert("last_success_s".into(), json!(last_success_s));
        o.insert("status_age_s".into(), json!(last_success_s.map(|l| written_s.saturating_sub(l))));
    }
    doc
}

pub fn run(w: &Watch, stop: Arc<AtomicBool>) -> Summary {
    let mut summary = Summary::default();
    // A state file that does not parse (written by a later version, edited by hand, a rollback to a binary that
    // predates the record by slot and root) was read as empty and rewritten at the first poll: its fraud records were
    // gone, said nowhere (a fresh review of these fixes). It is moved aside, kept for the operator, and said, critical.
    let mut unreadable_state: Option<String> = None;
    if let Some(p) = &w.state_file {
        // Bytes, not text: a file that is not UTF-8 failed the text read and was skipped as if absent (a review of
        // this fix). Only a missing file is no record.
        let read = match std::fs::read(p) {
            Ok(bytes) => Some(serde_json::from_slice::<Record>(&bytes).map_err(|e| e.to_string())),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => None,
            Err(e) => Some(Err(e.to_string())),
        };
        match read {
            None => {}
            Some(Ok(seen)) => summary.seen = seen,
            Some(Err(e)) => {
                let aside = p.with_extension(format!("unreadable-{}", wall_s()));
                let moved = std::fs::rename(p, &aside).map_or_else(|m| format!("not moved: {m}"), |()| {
                    format!("moved to {}", aside.display())
                });
                unreadable_state = Some(format!("{}: {e}; {moved}", p.display()));
            }
        }
    }
    // The last poll that read the instance (wall clock): from the status file an earlier run wrote, so that a restart
    // into an outage does not make it look new; none known, null.
    let mut last_success_s: Option<u64> = w
        .status_file
        .as_ref()
        .and_then(|p| std::fs::read_to_string(p).ok())
        .and_then(|t| serde_json::from_str::<Value>(&t).ok())
        .and_then(|v| v.get("last_success_s").and_then(Value::as_u64));
    let mut active: BTreeMap<String, Raised> = BTreeMap::new();
    let start = Alert::new(Level::Info, "started", "the attestation monitor started")
        .with("providers", w.providers.iter().map(|p| p.name.clone()).collect::<Vec<_>>())
        .with("interval_s", w.interval_s);
    w.sink.emit(&start);
    summary.emitted.push(start);
    // Raised with every poll's alerts (so in the status file, which the host's alarms read, and delivered as any other
    // alert is), not once at start, and at every start while a state file moved aside is there: a healthy first poll,
    // or a restart, cleared it from view (reviews of this fix). The operator clears it by removing those files.
    let aside: Vec<String> = w
        .state_file
        .as_ref()
        .and_then(|p| {
            let stem = p.file_stem()?.to_str()?.to_owned();
            let dir = p.parent().filter(|d| !d.as_os_str().is_empty()).unwrap_or(std::path::Path::new("."));
            let names = std::fs::read_dir(dir).ok()?.filter_map(|e| e.ok()?.file_name().into_string().ok());
            Some(names.filter(|n| n.starts_with(&format!("{stem}.unreadable-"))).collect())
        })
        .unwrap_or_default();
    let unreadable_alert = (unreadable_state.is_some() || !aside.is_empty()).then(|| {
        Alert::new(Level::Critical, "state-unreadable", "the record of the headers the instance showed did not parse: its fraud records are in the file moved aside, not in this run; check it before trusting this run's view, then remove it")
            .with("detail", unreadable_state.clone().unwrap_or_default())
            .with("moved_aside", aside.clone())
    });
    loop {
        // The poll's bounds: its reads and the providers' answers within --poll-budget from now (M3).
        let b = Bounds::new(w.poll_budget_s, w.timeout_s, w.pass_env.clone());
        let (now, alerts, unjudged, failure) = match poll_views(&w.state, w.target.as_ref(), &w.providers, &w.policy, &w.clock, &b) {
            Ok((now, s, views, a)) => {
                // Another header at a slot on record (the program never replaces a finalized header at its slot: the
                // source now shows another history) is entered beside the earlier one, which keeps its verdict.
                let current = (a.finalized_slot, a.finalized_root.as_str());
                let entry = summary.seen.show(a.finalized_slot, &a.finalized_root, now);
                entry.record(a.divergence, crate::uncounted(&a.providers));
                entry.note_ahead(a.ahead);
                entry.judged(now, finalizers(&s.config, a.finalized_slot, &views));
                let backlog = recheck(&mut summary.seen, current, &s, &w.providers, &views, w, &b, now);
                let mut alerts = a.alerts.clone();
                if let Some((due, newly)) = backlog.filter(|(due, _)| *due > RECHECK_PER_POLL) {
                    alerts.push(
                        Alert::new(Level::Warn, "recheck-backlog", "more earlier headers are due for judgement than one poll judges: the newly judgeable go first, then the least recently judged")
                            .with("due", due)
                            .with("newly_judgeable", newly)
                            .with("per_poll", RECHECK_PER_POLL)
                            .with("polls", due.div_ceil(RECHECK_PER_POLL)),
                    );
                }
                let raised: Vec<String> = alerts.iter().map(key).collect();
                alerts.extend(on_record(&summary.seen, &a.instance_id, current).into_iter().filter(|r| !raised.contains(&key(r))));
                let mut unjudged = Vec::new();
                if a.divergence == Divergence::Unconfirmed {
                    unjudged.push("providers-disagree");
                }
                if a.lag_s.is_none() {
                    unjudged.push("instance-stalled");
                }
                if backlog.is_none() {
                    unjudged.push("recheck-backlog");
                }
                last_success_s = Some(wall_s());
                summary.last = Some(a);
                (now, alerts, Unjudged::Kinds(unjudged), None)
            }
            Err(e) => {
                let (class, error) = (classify(&e), format!("{e:#}"));
                let alerts = vec![Alert::new(Level::Warn, "instance-unreadable", "the instance's state could not be read")
                    .with("error", &error)
                    .with("error_class", class)
                    .with("last_success_s", last_success_s)];
                (w.clock.now(), alerts, Unjudged::All, Some((class, error)))
            }
        };
        // While the instance cannot be read, the headers on record keep their alarms raised, also at the first poll of
        // a run (a restart into the outage), when nothing raised in this run is there to hold.
        let mut alerts = alerts;
        let last = summary.last.as_ref();
        let instance = w.target.map(|t| crate::hex0x(&t.instance_id)).or_else(|| last.map(|a| a.instance_id.clone()));
        if failure.is_some() {
            let at = last.map_or((0, ""), |a| (a.finalized_slot, a.finalized_root.as_str()));
            alerts.extend(on_record(&summary.seen, instance.as_deref().unwrap_or_default(), at));
        }
        alerts.extend(unreadable_alert.clone());
        let mut current: BTreeMap<String, Alert> = alerts.into_iter().map(|a| (key(&a), a)).collect();
        // Held: raised before, and not judged by this poll.
        for (k, r) in &active {
            if !current.contains_key(k) && unjudged.holds(&r.alert.kind) {
                current.insert(k.clone(), r.alert.clone());
            }
        }
        // The record and the status file, before any alert command runs: a critical finding is on disk before its hook
        // (which may hang until its deadline) runs (an independent review of the integrated monitor, 30 November 2026,
        // M3). A poll that read the instance always leaves its assessment in `summary.last`.
        if let Some(p) = &w.state_file {
            write_atomic(p, &serde_json::to_string_pretty(&summary.seen).unwrap_or_default());
        }
        let poll = match &failure {
            Some(f) => Some(Err(f)),
            None => summary.last.as_ref().map(Ok),
        };
        if let (Some(p), Some(poll)) = (&w.status_file, poll) {
            let doc = status_document(poll, instance, &current, last_success_s, wall_s());
            write_atomic(p, &serde_json::to_string_pretty(&doc).unwrap_or_default());
        }
        for (k, a) in &current {
            let due = match active.get(k) {
                None => true,
                Some(r) => !r.delivered || now.saturating_sub(r.last) >= w.repeat_s,
            };
            if due {
                let delivered = w.sink.emit(a);
                summary.emitted.push(a.clone());
                active.insert(k.clone(), Raised { alert: a.clone(), last: now, delivered });
            } else if let Some(r) = active.get_mut(k) {
                r.alert = a.clone();
            }
        }
        let cleared: Vec<String> = active.keys().filter(|k| !current.contains_key(*k)).cloned().collect();
        for k in cleared {
            let was = active.remove(&k).unwrap().alert;
            let a = Alert::new(Level::Info, "recovered", "an alert cleared").with("cleared", &was.kind).with("was", &was);
            w.sink.emit(&a);
            summary.emitted.push(a);
        }
        summary.polls += 1;
        if w.max_polls.is_some_and(|m| summary.polls >= m) || stop.load(Ordering::SeqCst) {
            break;
        }
        // An --interval too large for the clock waits for the stop flag (review B3 L7).
        let until = Instant::now().checked_add(Duration::from_secs(w.interval_s));
        while until.is_none_or(|u| Instant::now() < u) && !stop.load(Ordering::SeqCst) {
            std::thread::sleep(Duration::from_millis(100));
        }
        if stop.load(Ordering::SeqCst) {
            break;
        }
    }
    let end = Alert::new(Level::Info, "stopped", "the attestation monitor stopped").with("polls", summary.polls);
    w.sink.emit(&end);
    summary.emitted.push(end);
    summary
}

#[cfg(test)]
mod tests {
    use super::*;

    fn names(n: &[&str]) -> Vec<String> {
        n.iter().map(|s| s.to_string()).collect()
    }

    const CD: &str = "0xcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd";

    fn entry(last: Option<u64>, by: Option<&[&str]>) -> Seen {
        Seen { last_judged_s: last, finalized_by: by.map(names), ..Seen::new(CD.to_string(), 1) }
    }

    fn slots(due: &[(u64, String)]) -> Vec<u64> {
        due.iter().map(|d| d.0).collect()
    }

    /// Review B3's R5 at the level of the order: twenty older undecidable headers, judged at the last poll with every
    /// provider final at their slots (they error there), and the forged S1, judged while no provider had finalized it.
    /// The providers now have: S1 goes first (before: the oldest undecided first, so eight of them held the budget).
    #[test]
    fn a_newly_judgeable_header_goes_before_older_undecidable_ones() {
        let mut seen = Record::default();
        for k in 1..=20 {
            seen.0.insert(1000 - k, vec![entry(Some(50), Some(&["a", "b", "c"]))]);
        }
        seen.0.insert(1000, vec![entry(Some(40), Some(&[]))]);
        let all = |_: u64| names(&["a", "b", "c"]);
        let (due_now, due, newly) = due_order(&seen, (1001, CD), 1000, &all, RECHECK_PER_POLL);
        assert_eq!((due_now[0].0, due_now.len(), due, newly), (1000, 8, 21, 1));
    }

    /// A provider back from an outage (absent from `finalized_by` when the header was judged) makes the header newly
    /// judgeable (L1's case); the current header, a settled one and one past every provider's finality are not due.
    #[test]
    fn a_provider_back_makes_its_headers_newly_judgeable_and_settled_ones_are_not_due() {
        let mut seen = Record::default();
        seen.0.insert(10, vec![entry(Some(5), Some(&["c1", "c2"]))]);
        seen.0.insert(11, vec![entry(Some(1), Some(&["c1", "c2", "h"]))]);
        let mut settled = entry(Some(0), Some(&[]));
        (settled.divergence, settled.settled) = (Divergence::Confirmed, Some(true));
        seen.0.insert(12, vec![settled]);
        seen.0.insert(13, vec![entry(Some(0), None)]);
        seen.0.insert(20, vec![entry(Some(0), None)]);
        let back = |_: u64| names(&["c1", "c2", "h"]);
        let (due_now, due, newly) = due_order(&seen, (13, CD), 15, &back, RECHECK_PER_POLL);
        assert_eq!((slots(&due_now), due, newly), (vec![10, 11], 2, 1));
    }

    /// The record's rules (`Seen::record`): `unconfirmed` never replaces a verdict; a verdict reached with a provider
    /// uncounted is not settled; `diverged` is replaced only by a settled confirmation, which alone clears `ahead`.
    #[test]
    fn only_a_settled_confirmation_replaces_diverged_or_clears_ahead() {
        let mut e = entry(None, None);
        e.record(Divergence::Confirmed, 0);
        assert_eq!((e.divergence, e.settled), (Divergence::Confirmed, Some(true)));
        e.record(Divergence::Unconfirmed, 3);
        assert_eq!((e.divergence, e.settled), (Divergence::Confirmed, Some(true)), "an outage changes nothing");
        e.record(Divergence::Confirmed, 1);
        assert_eq!(e.settled, Some(false), "a provider uncounted");
        e.record(Divergence::Diverged, 0);
        for (d, uncounted) in [(Divergence::Contested, 0), (Divergence::Confirmed, 1), (Divergence::Unconfirmed, 0)] {
            e.record(d, uncounted);
            assert_eq!((e.divergence, e.settled), (Divergence::Diverged, Some(false)), "{d:?} with {uncounted} uncounted");
        }
        for why in [Ahead::TooNew, Ahead::AheadOfProviders] {
            e.ahead = Some(why);
            e.record(Divergence::Confirmed, 1);
            assert_eq!((e.divergence, e.ahead), (Divergence::Diverged, Some(why)), "a confirmation with a provider uncounted");
        }
        e.record(Divergence::Confirmed, 0);
        assert_eq!((e.divergence, e.settled, e.ahead), (Divergence::Confirmed, Some(true), None));
    }

    /// More due than a poll judges, none newly judgeable: each is judged within ⌈due / 8⌉ polls (before: the same
    /// eight, the oldest undecided, at every poll).
    #[test]
    fn every_due_header_is_judged_within_due_over_per_poll_polls() {
        let mut seen = Record::default();
        for slot in 0..21u64 {
            seen.0.insert(slot, vec![entry(Some(100 - slot), Some(&["a"]))]);
        }
        let a = |_: u64| names(&["a"]);
        let mut judged = std::collections::BTreeSet::new();
        for poll in 0..21u64.div_ceil(RECHECK_PER_POLL as u64) {
            let (due_now, due, newly) = due_order(&seen, (99, CD), 50, &a, RECHECK_PER_POLL);
            assert_eq!((due, newly), (21, 0));
            for (s, root) in due_now {
                judged.insert(s);
                seen.get_mut(s, &root).unwrap().judged(1000 + poll, names(&["a"]));
            }
        }
        assert_eq!(judged.len(), 21);
    }

    /// M4 of an independent review of the integrated monitor (30 November 2026), at the level of the record: header A
    /// diverged at slot S, then the instance shows header B at S. A is kept beside B with its verdict (before: B's entry
    /// replaced A's), is due for judgement although S is the current slot, and stays raised (`current` false); B, shown
    /// at a slot where A was, raises `instance-conflict` naming A.
    #[test]
    fn another_header_at_a_slot_on_record_is_kept_beside_it_and_raises_a_conflict() {
        let (a, b) = (CD.to_string(), format!("0x{}", "ab".repeat(32)));
        let mut seen = Record::default();
        seen.show(7, &a, 1).record(Divergence::Diverged, 0);
        let shown = seen.show(7, &b, 2);
        shown.record(Divergence::Confirmed, 0);
        assert_eq!((shown.root.as_str(), shown.first_seen_s), (b.as_str(), 2));
        assert_eq!(seen.0[&7].iter().map(|e| (e.root.as_str(), e.divergence)).collect::<Vec<_>>(), vec![(a.as_str(), Divergence::Diverged), (b.as_str(), Divergence::Confirmed)]);
        assert_eq!(seen.show(7, &a, 3).first_seen_s, 1, "shown again: the same entry");
        let all = |_: u64| names(&["p"]);
        let (due_now, due, _) = due_order(&seen, (7, b.as_str()), 9, &all, RECHECK_PER_POLL);
        assert_eq!((due_now, due), (vec![(7, a.clone())], 1), "A is judged again; B, current, is not");
        let alerts = on_record(&seen, "0x01", (7, b.as_str()));
        let got: Vec<(&str, &str, bool)> = alerts
            .iter()
            .map(|x| (x.kind.as_str(), x.fields["instance_root"].as_str().unwrap(), x.fields["current"].as_bool().unwrap()))
            .collect();
        assert_eq!(got, vec![("instance-diverged", a.as_str(), false), ("instance-conflict", b.as_str(), true)]);
        assert_eq!((alerts[1].level, alerts[1].fields["earlier_roots"].clone()), (Level::Critical, serde_json::json!([a])));
        let mut at_b = alerts[0].clone();
        at_b.fields.insert("instance_root".into(), serde_json::json!(b));
        assert_ne!(key(&alerts[0]), key(&at_b), "one alert per header: its slot and root");
    }

    /// The state file: a slot with one header is written as before (an object) and a state file of before reads as it
    /// did; a slot with two is written as the list of both, in the order shown, and reads back the same.
    #[test]
    fn a_slot_with_two_headers_is_written_as_a_list_and_reads_back() {
        let old = serde_json::json!({ "5": {"root": CD, "first_seen_s": 1, "divergence": "diverged"} }).to_string();
        let mut seen: Record = serde_json::from_str(&old).unwrap();
        assert_eq!((seen.0[&5].len(), seen.0[&5][0].divergence), (1, Divergence::Diverged));
        assert!(serde_json::to_value(&seen).unwrap()["5"].is_object());
        seen.show(5, &format!("0x{}", "ab".repeat(32)), 2);
        let text = serde_json::to_string(&seen).unwrap();
        let v: serde_json::Value = serde_json::from_str(&text).unwrap();
        assert_eq!((v["5"][0]["root"].as_str(), v["5"][0]["divergence"].as_str(), v["5"][1]["divergence"].as_str()), (Some(CD), Some("diverged"), Some("unconfirmed")));
        assert_eq!(serde_json::from_str::<Record>(&text).unwrap(), seen);
    }
}
