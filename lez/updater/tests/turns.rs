//! The clock the turns count (RFP-021 R.10: "Submission timing must not systematically concentrate cost on whichever
//! party reacts fastest"): each updater waits `H(key, job, step) mod defer_window` turns of a clock before it sends a
//! step, and join or wait bounds its waits on the same clock. Counted in the updater's own polling rounds (before), an
//! updater polling more often waited fewer seconds and won more turns; counted on the chain's height (`Ledger::height`,
//! the blocks every party reading the chain reads alike), it reaches its turn at the same height however often it
//! reads. The in-process chain (LEZ v0.4.0-rc1's state machine, dev mode) with its height set by the test
//! (`HarnessLedger::height`), on the lab's recorded mainnet data. Where in the window a turn falls (ADR 0078): who
//! finished the last job lets the others open the next, a job's next step is for the party that sent its last, and an
//! updater takes a job over once that party does not go on (the tests from `drive` on).
#![cfg(feature = "harness")]

use std::{
    cell::Cell,
    fs,
    sync::{
        atomic::{AtomicBool, Ordering::SeqCst},
        Arc,
    },
};

use ferrata_core::Root;
use ferrata_lez_wire::Config;
use ferrata_updater::{
    chain::{decode_finality_update, preset, root},
    config::{Fees, Policy},
    ledger::{HarnessLedger, Ledger, Tx, TxOutcome},
    source::{lab_record, load_entries, Clock, Entry, Recorded, Source},
    updater::{first_part, Action, Instance, Plan, Step, Updater, ALONE_AFTER},
};
use lee::Actor;
use ferrata_updater::lez::PayerKey;

fn key(b: u8) -> PayerKey {
    ferrata_updater::lez::payer_key([b; 32])
}

fn no_sleep(_: u64) {}

struct Fx {
    config: Config,
    dir: std::path::PathBuf,
    checkpoint: Root,
    entries: Vec<Entry>,
    clock: Clock,
}

impl Fx {
    fn load() -> Self {
        let config = preset("mainnet", 2).unwrap();
        let dir = lab_record("mainnet");
        let checkpoint = root(&fs::read_to_string(dir.join("checkpoint")).unwrap()).unwrap();
        let entries = load_entries(&dir.join("updates"), &config).unwrap();
        Self { config, dir, checkpoint, entries, clock: Clock::new(1) }
    }

    fn updater(&self, label: &str, payer: PayerKey, policy: Policy) -> Updater {
        self.updater_in(label, payer, policy, None)
    }

    fn updater_in(&self, label: &str, payer: PayerKey, policy: Policy, dir: Option<std::path::PathBuf>) -> Updater {
        let source = Recorded::open("a", &self.dir, &self.config, self.clock.clone()).unwrap();
        let inst = Instance::new("mainnet", HarnessLedger::program(), self.config.clone(), self.checkpoint);
        let sources: Vec<Box<dyn Source>> = vec![Box::new(source)];
        let mut u = Updater::new(label, inst, payer, Fees::default(), policy, sources, dir).unwrap();
        u.sleep = no_sleep;
        u
    }

    fn new_finality_updates(&self) -> usize {
        let e = &self.entries;
        let head = |upto: usize| e[..upto].iter().map(|x| x.finalized_slot).max().unwrap();
        (3..e.len() - 2)
            .find(|&c| {
                !e[c].period_update
                    && !e[c + 1].period_update
                    && e[c].finalized_slot > head(c)
                    && e[c + 1].finalized_slot > e[c].finalized_slot
                    && e[c].attested_period == e[c + 1].attested_period
            })
            .expect("two new finality updates in one period")
    }
}

fn window(w: u64) -> Policy {
    Policy { defer_window: w, retry_base_ms: 0, ..Policy::default() }
}

/// The first round and the height at which an updater named `label` (window 8) sends the instance's `Init`, reading the
/// chain once a round, a block every `rounds_per_block` rounds; `heights`: the ledger gives its height.
fn first_send(fx: &Fx, label: &str, rounds_per_block: u64, heights: bool) -> (u64, u64) {
    let payer = key(0x91);
    let l = HarnessLedger::new(std::slice::from_ref(&payer));
    let mut l = l;
    let mut u = fx.updater(label, payer, window(8));
    for round in 1..=200u64 {
        let height = (round - 1) / rounds_per_block;
        l.height = heights.then_some(height);
        match u.plan(&l).unwrap() {
            Plan::Send(a) => {
                assert_eq!(a.step, Step::Init);
                assert_eq!(u.metrics.turn_clock_height, heights);
                return (round, height);
            }
            Plan::Deferred(Step::Init) => {}
            p => panic!("{p:?}"),
        }
    }
    panic!("no Init sent");
}

/// An updater's turn comes at a height, not after a count of its reads: read once a block it sends its `Init` at height
/// `w` (its draw, at least 2 here), read five times a block it sends at the same height after five times the reads.
/// Counting its own rounds instead (a ledger with no height: the updater before), it sends after the same number of
/// reads whatever the block rate, so reading five times a block it sends at a fifth of the height: a party reading more
/// often reacts sooner, by as much as it reads more often.
#[test]
fn a_turn_comes_at_a_height_not_after_a_count_of_reads() {
    let fx = Fx::load();
    let label = (0..100)
        .map(|i| format!("t{i}"))
        .find(|l| first_send(&fx, l, 1, true).1 >= 2)
        .expect("a label whose Init waits two blocks or more");
    let (r1, h1) = first_send(&fx, &label, 1, true);
    let (r5, h5) = first_send(&fx, &label, 5, true);
    let (q1, _) = first_send(&fx, &label, 1, false);
    let (q5, g5) = first_send(&fx, &label, 5, false);
    println!("{label}: heights: once a block round {r1} height {h1}, five a block round {r5} height {h5}; rounds: {q1}, {q5} (height {g5})");
    assert_eq!(r1, h1 + 1);
    assert_eq!(h5, h1, "the same height");
    assert_eq!(r5, 5 * h1 + 1, "five times the reads");
    assert_eq!((q1, q5), (h1 + 1, h1 + 1), "counted in rounds: the same number of reads");
    assert!(g5 < h1, "counted in rounds, reading five times a block sends at a lower height: {g5} < {h1}");
}

/// Join or wait's bound counts blocks too: a party opens U1's job and never sends another step. While the chain's height
/// does not move, the updater (which saw U1 served) waits however many times it reads (no block has passed: the job has
/// not been shown to stall); once blocks come, it waits exactly `join_wait_rounds` of them after it first read the job,
/// then opens U2's job and finishes it.
#[test]
fn a_stalled_job_is_passed_after_join_wait_blocks_however_often_the_chain_is_read() {
    let fx = Fx::load();
    let c = fx.new_finality_updates();
    let (kb, opener) = (key(0x92), key(0x93));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b = fx.updater("b", kb, window(1));
    let mut height = 0u64;
    fx.clock.set(c);
    for _ in 0..400 {
        height += 1;
        l.height = Some(height);
        if matches!(b.tick(&mut l).unwrap(), Plan::UpToDate) {
            break;
        }
    }
    fx.clock.set(c + 1);
    assert!(matches!(b.plan(&l).unwrap(), Plan::Send(ref x) if x.step == Step::Open));
    let (u1, _) = decode_finality_update(&fx.entries[c].bytes, &fx.config).unwrap();
    let tx = b.open_unchecked(&l, &u1).unwrap();
    assert!(l.submit(&opener, &tx, 4_800_000, 1_000_000_000).unwrap().applied, "the other party's Open of U1");
    fx.clock.set(c + 2);
    let wait = b.policy.join_wait();
    for _ in 0..100 {
        let p = b.tick(&mut l).unwrap();
        assert!(matches!(p, Plan::Deferred(Step::Open)), "the height not moving: still waiting ({p:?})");
    }
    assert_eq!(b.metrics.stalled_jobs_passed, 0);
    let mut blocks = 0;
    loop {
        height += 1;
        blocks += 1;
        l.height = Some(height);
        let p = b.tick(&mut l).unwrap();
        if !matches!(p, Plan::Deferred(Step::Open)) {
            assert!(matches!(p, Plan::Send(ref x) if x.step == Step::Open), "{p:?}");
            break;
        }
        assert!(blocks < 200, "never passed");
    }
    println!("passed after {blocks} blocks (join_wait_rounds {wait}), 100 reads at one height before");
    assert_eq!(blocks, wait, "held back exactly join_wait_rounds blocks");
    assert_eq!(b.metrics.stalled_jobs_passed, 1);
    for _ in 0..40 {
        height += 1;
        l.height = Some(height);
        if matches!(b.tick(&mut l).unwrap(), Plan::UpToDate) {
            break;
        }
    }
    assert_eq!(b.inst.store(&l).unwrap().unwrap().finalized.slot, fx.entries[c + 1].finalized_slot, "U2 applied");
}

/// The stall alarm counts blocks without progress (room for a job's steps each waiting a full deferral of blocks), and,
/// when the chain's height stops, the rounds it has not moved for: degraded after `stall_rounds`, down after twice as
/// many, whichever comes first. An updater that can send nothing (`min_agreeing = 2`, one source) on a chain making a
/// block every two rounds is degraded only after `stall_rounds` blocks, not rounds; on a chain whose height stops, after
/// `stall_rounds` rounds.
#[test]
fn the_stall_alarm_counts_blocks_and_a_height_that_stops() {
    for frozen in [false, true] {
        let fx = Fx::load();
        let all = Clock::new(fx.entries.len());
        let payer = key(0x94);
        let mut l = HarnessLedger::new(std::slice::from_ref(&payer));
        let source = Recorded::open("a", &fx.dir, &fx.config, all.clone()).unwrap();
        let inst = Instance::new("mainnet", HarnessLedger::program(), fx.config.clone(), fx.checkpoint);
        let policy = Policy { min_agreeing: 2, ..window(1) };
        let mut u = Updater::new("stall", inst, payer, Fees::default(), policy, vec![Box::new(source)], None).unwrap();
        u.sleep = no_sleep;
        l.height = Some(0);
        u.tick(&mut l).unwrap();
        let (stall, down) = (u.stall_rounds(), u.stall_down_rounds());
        let (mut first_degraded, mut first_down) = (None, None);
        for round in 1..=2 * down + 10 {
            if !frozen && round % 2 == 0 {
                l.height = Some(round / 2);
            }
            u.tick(&mut l).unwrap();
            let (status, why) = u.health();
            if first_degraded.is_none() && status != "ok" {
                first_degraded = Some((round, why.clone()));
            }
            if first_down.is_none() && status == "down" {
                first_down = Some((round, why));
            }
        }
        println!("frozen {frozen}: first not ok {first_degraded:?}; first down {first_down:?}");
        let (r, why) = first_degraded.expect("degraded");
        let (rd, why_down) = first_down.expect("down");
        assert!(why.iter().any(|w| w.contains("no progress")), "{why:?}");
        assert!(why_down.iter().any(|w| w.contains("no progress")), "{why_down:?}");
        if frozen {
            assert!(why.iter().any(|w| w.contains("height") && w.contains("not moving")), "{why:?}");
            assert!((stall..stall + 3).contains(&r), "degraded after {stall} rounds of a height that stopped: {r}");
            assert!((down..down + 3).contains(&rd), "down after {down}: {rd}");
        } else {
            assert!(r >= 2 * stall, "not before {stall} blocks (two rounds each): {r}");
            assert!(rd >= 2 * down, "not before {down} blocks: {rd}");
        }
    }
}

/// A source that fails every request while `down` is set.
struct Toggle {
    inner: Recorded,
    down: Arc<AtomicBool>,
}

impl Source for Toggle {
    fn name(&self) -> &str {
        self.inner.name()
    }
    fn bootstrap(&mut self, block_root: &Root) -> anyhow::Result<Vec<u8>> {
        anyhow::ensure!(!self.down.load(SeqCst), "down (injected)");
        self.inner.bootstrap(block_root)
    }
    fn updates(&mut self, start_period: u64, count: u64) -> anyhow::Result<Vec<Vec<u8>>> {
        anyhow::ensure!(!self.down.load(SeqCst), "down (injected)");
        self.inner.updates(start_period, count)
    }
    fn finality_update(&mut self) -> anyhow::Result<Vec<u8>> {
        anyhow::ensure!(!self.down.load(SeqCst), "down (injected)");
        self.inner.finality_update()
    }
}

/// An updater back after a long gap waits its draw: it read the chain at height 0 (its source down, nothing found due),
/// then next at height 100, when it first finds the instance's `Init` due. Its turn is counted from one block before
/// that reading (the credit for not reading in between stops at one block), so with a draw of `w` (at least 2 here) it
/// sends at height `99 + w`, not at once as it would if the whole gap counted.
#[test]
fn an_updater_back_after_a_long_gap_waits_its_draw() {
    let fx = Fx::load();
    let label = (0..100)
        .map(|i| format!("t{i}"))
        .find(|l| first_send(&fx, l, 1, true).1 >= 2)
        .expect("a label whose Init waits two blocks or more");
    let (_, w) = first_send(&fx, &label, 1, true);
    let payer = key(0x91);
    let mut l = HarnessLedger::new(std::slice::from_ref(&payer));
    let down = Arc::new(AtomicBool::new(true));
    let source = Toggle { inner: Recorded::open("a", &fx.dir, &fx.config, fx.clock.clone()).unwrap(), down: down.clone() };
    let inst = Instance::new("mainnet", HarnessLedger::program(), fx.config.clone(), fx.checkpoint);
    let mut u = Updater::new(&label, inst, payer, Fees::default(), window(8), vec![Box::new(source)], None).unwrap();
    u.sleep = no_sleep;
    l.height = Some(0);
    assert!(matches!(u.plan(&l).unwrap(), Plan::Stuck(_)), "nothing found due at height 0");
    down.store(false, SeqCst);
    let mut height = 100;
    loop {
        l.height = Some(height);
        match u.plan(&l).unwrap() {
            Plan::Send(a) => {
                assert_eq!(a.step, Step::Init);
                break;
            }
            Plan::Deferred(Step::Init) => {}
            p => panic!("{p:?}"),
        }
        height += 1;
        assert!(height < 120);
    }
    println!("{label}: draw {w}; back at height 100 after reading at 0, sent at {height}");
    assert_eq!(height, 99 + w, "counted from one block before its reading, not from the block after the one before");
}

/// The in-process chain with a scripted height (`None`: none given).
struct Scripted {
    inner: HarnessLedger,
    height: Cell<Option<u64>>,
}

impl Ledger for Scripted {
    fn actor_state(&self, actor: Actor) -> anyhow::Result<Vec<u8>> {
        self.inner.actor_state(actor)
    }
    fn submit(&mut self, payer: &PayerKey, tx: &Tx, gas_limit: u64, max_fee: u128) -> anyhow::Result<TxOutcome> {
        self.inner.submit(payer, tx, gas_limit, max_fee)
    }
    fn height(&self) -> Option<u64> {
        self.height.get()
    }
}

/// The clock keeps the kind of its first reading and never goes back: heights 100, 90 (a follower restored from an older
/// state), none (a backend that stops giving it), 105 read as 100, 100, 100 and 105, all heights; a backend giving none
/// at first and a height later is read as rounds throughout, so turns never mix rounds and blocks.
#[test]
fn the_clock_keeps_its_kind_and_never_goes_back() {
    let fx = Fx::load();
    let payer = key(0x95);
    let mut l = Scripted { inner: HarnessLedger::new(std::slice::from_ref(&payer)), height: Cell::new(None) };
    let mut u = fx.updater("clock", payer.clone(), window(8));
    let mut read = Vec::new();
    for h in [Some(100), Some(90), None, Some(105)] {
        l.height.set(h);
        let _ = u.plan(&l).unwrap();
        read.push((u.metrics.turn_clock, u.metrics.turn_clock_height));
    }
    assert_eq!(read, vec![(100, true), (100, true), (100, true), (105, true)]);
    let mut v = fx.updater("clock2", payer, window(8));
    let mut read = Vec::new();
    for h in [None, Some(50), Some(51)] {
        l.height.set(h);
        let _ = v.plan(&l).unwrap();
        read.push((v.metrics.turn_clock, v.metrics.turn_clock_height));
    }
    assert_eq!(read, vec![(1, false), (2, false), (3, false)], "rounds, as its first reading gave no height");
    let _ = &mut l;
}

/// A transaction of [`Chain::drive`].
#[derive(Debug)]
struct Sent {
    who: usize,
    step: Step,
    job: Root,
    applied: bool,
    fee: u128,
    /// The block it settled in, and the blocks since the newest update was served.
    round: u64,
    since_served: u64,
}

/// One chain several updaters read, a block a round.
struct Chain {
    l: HarnessLedger,
    /// How often each updater reads the chain in a block, evenly (0: it is stopped); in a block the one that sent first
    /// comes first, so a tie goes to the one reading more often.
    reads: Vec<u64>,
    /// How much the height grows a round (more than 1: a chain whose blocks become final in batches).
    batch: u64,
    round: u64,
    served_at: u64,
}

impl Chain {
    fn new(payers: &[PayerKey], reads: &[u64], batch: u64) -> Self {
        let mut l = HarnessLedger::new(payers);
        l.height = Some(0);
        Self { l, reads: reads.to_vec(), batch, round: 0, served_at: 0 }
    }

    /// A block: each updater reads and plans `reads` times against what the last one left, unless a transaction of its
    /// own waits for the block; then the block's transactions settle.
    fn block(&mut self, ups: &mut [Updater]) -> (Vec<Sent>, bool) {
        let most = self.reads.iter().copied().max().unwrap().max(1);
        let mut pending: Vec<(usize, Action)> = Vec::new();
        let mut idle = true;
        for s in 1..=most {
            for (i, u) in ups.iter_mut().enumerate() {
                let reads = self.reads[i];
                if reads == 0 || s % (most / reads) != 0 || pending.iter().any(|(j, _)| *j == i) {
                    continue;
                }
                match u.plan(&self.l).unwrap() {
                    Plan::Send(a) => pending.push((i, a)),
                    Plan::UpToDate => continue,
                    _ => {}
                }
                idle = false;
            }
        }
        self.round += 1;
        let mut out = Vec::new();
        for (i, a) in pending {
            let o = ups[i].submit(&mut self.l, &a, false).unwrap().expect("sent");
            out.push(Sent {
                who: i,
                step: a.step,
                job: a.job_id,
                applied: o.applied,
                fee: o.fee,
                round: self.round,
                since_served: self.round - self.served_at,
            });
        }
        self.l.height = Some(self.l.height.unwrap() + self.batch);
        (out, idle)
    }

    /// Blocks until the updaters have nothing left to do, the recorded updates up to the `upto`-th served one at a time,
    /// each once they are idle.
    fn drive(&mut self, fx: &Fx, ups: &mut [Updater], upto: usize) -> Vec<Sent> {
        let mut sent = Vec::new();
        for _ in 0..5_000 {
            let (out, idle) = self.block(ups);
            sent.extend(out);
            if idle {
                if fx.clock.now() >= upto {
                    return sent;
                }
                fx.clock.set(fx.clock.now() + 1);
                self.served_at = self.round;
            }
        }
        panic!("not caught up after 5,000 blocks");
    }
}

/// The jobs finished, in order: (who opened it, who finished it, everyone who sent a step of it, the blocks from the
/// update's coming to its `Open`), without the initialization's.
fn jobs(sent: &[Sent]) -> Vec<(usize, usize, Vec<usize>, u64)> {
    let mut out = Vec::new();
    for f in sent.iter().filter(|s| s.applied && s.step == Step::Finish) {
        let of: Vec<&Sent> = sent.iter().filter(|s| s.applied && s.job == f.job).collect();
        let open = of.iter().find(|s| s.step == Step::Open).expect("its Open");
        let mut who: Vec<usize> = of.iter().map(|s| s.who).collect();
        who.sort_unstable();
        who.dedup();
        out.push((open.who, f.who, who, open.since_served));
    }
    out
}

/// The steps refused once a job has been finished (before that nobody paid last, and every updater takes the first part).
fn refused(sent: &[Sent]) -> usize {
    let first = sent.iter().position(|s| s.applied && s.step == Step::Finish).unwrap_or(0);
    sent[first..].iter().filter(|s| !s.applied).count()
}

/// RFP-021 R.10, "cost must not fall systematically on whichever party reacts fastest", and R.9 between two updaters: one
/// reads the chain five times a block, the other once, every tie going to the first. They open one job each in turn,
/// whoever opened a job pays for all of it, and no step is sent twice; so too on a chain whose blocks become final five
/// at a time, where one reading brings as many blocks as the window's first part.
#[test]
fn two_updaters_carry_the_jobs_in_turn_however_often_each_reads() {
    for (reads, batch) in [([5, 1], 1), ([1, 5], 1), ([5, 1], 5)] {
        let fx = Fx::load();
        let keys = [key(0xa1), key(0xa2)];
        let mut chain = Chain::new(&keys, &reads, batch);
        let mut ups = [fx.updater("one", keys[0].clone(), window(8)), fx.updater("two", keys[1].clone(), window(8))];
        let sent = chain.drive(&fx, &mut ups, 12);
        let jobs = jobs(&sent);
        println!("reads {reads:?}, {batch} block(s) a reading: {jobs:?}");
        assert!(jobs.len() >= 8, "{} jobs", jobs.len());
        for (open, finish, who, _) in &jobs {
            assert_eq!((*open, who.as_slice()), (*finish, &[*open][..]), "whoever opens a job carries it");
        }
        for pair in jobs.windows(2) {
            assert_ne!(pair[0].0, pair[1].0, "the jobs in turn: {jobs:?}");
        }
        assert_eq!(refused(&sent), 0, "no step sent twice");
        let fees = |i: usize| sent.iter().filter(|s| s.who == i).map(|s| s.fee).sum::<u128>() as f64;
        let share = fees(0) / (fees(0) + fees(1));
        assert!((0.40..=0.60).contains(&share), "the first pays {share:.3}");
        assert!(ups.iter().all(|u| u.metrics.opens_yielded > 0));
    }
}

/// Three updaters, one of them reading five times a block: none finishes two jobs in a row, so none pays for more than
/// half of them, the fastest included, and the instance keeps up.
#[test]
fn of_three_updaters_none_carries_two_jobs_in_a_row() {
    let fx = Fx::load();
    let keys = [key(0xa3), key(0xa4), key(0xa5)];
    let mut chain = Chain::new(&keys, &[5, 1, 1], 1);
    let mut ups = [("one", 0), ("two", 1), ("three", 2)].map(|(l, i)| fx.updater(l, keys[i].clone(), window(8)));
    let sent = chain.drive(&fx, &mut ups, 16);
    let jobs = jobs(&sent);
    println!("{jobs:?}; refused {}", refused(&sent));
    for pair in jobs.windows(2) {
        assert_ne!(pair[0].1, pair[1].1, "nobody finishes two in a row: {jobs:?}");
    }
    assert!((0..3).all(|i| jobs.iter().any(|j| j.1 == i)), "each of them carries some: {jobs:?}");
}

/// The window's first part is one turn more than half of it, and leaves two turns where the window has three or more.
#[test]
fn the_first_part_leaves_room_for_the_second() {
    let parts: Vec<u64> = (1..=12).map(first_part).collect();
    assert_eq!(parts, [0, 1, 1, 2, 3, 4, 4, 5, 5, 6, 6, 7]);
    assert!((3..=300).all(|w| first_part(w) >= 1 && first_part(w) + 2 <= w));
}

/// RFP-021 R.9 among several updaters: once each has finished a job, no two of them open one in the same block, unless one
/// of the two was left out for as many jobs as the window's first part has turns (its wait is drawn then). The number of
/// jobs others finished since an updater's own last one is counted here again, from the finished jobs in their order. And
/// the cost spreads (R.10): nobody pays for more than `most` times an even share of the jobs.
#[test]
fn updaters_that_have_each_finished_a_job_open_in_blocks_of_their_own() {
    for (n, w, most) in [(3usize, 8u64, 1.4), (4, 8, 1.7), (5, 20, 1.8)] {
        let fx = Fx::load();
        let keys: Vec<PayerKey> = (0..n).map(|i| key(0xb0 + i as u8)).collect();
        let mut chain = Chain::new(&keys, &vec![1; n], 1);
        let mut ups: Vec<Updater> =
            keys.iter().enumerate().map(|(i, k)| fx.updater(&format!("slot{i}"), k.clone(), window(w))).collect();
        let sent = chain.drive(&fx, &mut ups, 40);
        let mut since: Vec<Option<u64>> = vec![None; n];
        let (mut alone, mut met, mut far) = (0, 0, 0);
        let mut i = 0;
        while i < sent.len() {
            let round = sent[i].round;
            let block: Vec<&Sent> = sent[i..].iter().take_while(|s| s.round == round).collect();
            i += block.len();
            let opens: Vec<usize> = block.iter().filter(|s| s.step == Step::Open).map(|s| s.who).collect();
            let known = |u: usize| since[u].is_some_and(|x| x < first_part(w));
            if since.iter().all(Option::is_some) && !opens.is_empty() {
                match opens.len() {
                    1 => alone += 1,
                    _ if opens.iter().filter(|&&u| known(u)).count() > 1 => met += 1,
                    _ => far += 1,
                }
            }
            for f in block.iter().filter(|s| s.applied && s.step == Step::Finish) {
                since.iter_mut().flatten().for_each(|x| *x += 1);
                since[f.who] = Some(0);
            }
        }
        let jobs = jobs(&sent);
        let by_one = (0..n).map(|u| jobs.iter().filter(|j| j.1 == u).count()).max().unwrap();
        println!(
            "{n} updaters, window {w}: {} jobs, at most {by_one} by one; blocks with one Open {alone}, with two of parties whose \
             waits differ {met}, with one left out for {} jobs or more {far}; refused {}",
            jobs.len(),
            first_part(w),
            refused(&sent)
        );
        assert_eq!(met, 0, "two Opens in one block");
        assert!(alone >= 20, "{alone} jobs opened once each had finished one");
        assert!(by_one as f64 <= most * jobs.len() as f64 / n as f64, "{by_one} of {} jobs", jobs.len());
    }
}

/// A lone updater lets nobody go first for long: having finished the last job it opens the next in the second part of its
/// turn (6 or 7 blocks after the update comes, with a window of 8), and after [`ALONE_AFTER`] jobs of its own in a row in
/// the first (0 to 4 blocks). A restarted one still knows that it finished the last job (`state_dir/<chain>/last-job.txt`).
#[test]
fn a_lone_updater_lets_others_go_first_only_for_a_while() {
    let fx = Fx::load();
    let payer = key(0xa6);
    let dir = std::path::PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("turns-lone");
    let _ = fs::remove_dir_all(&dir);
    let mut chain = Chain::new(std::slice::from_ref(&payer), &[1], 1);
    let mut ups = [fx.updater_in("lone", payer.clone(), window(8), Some(dir.clone()))];
    let mut sent = chain.drive(&fx, &mut ups, 6);
    let before = jobs(&sent).len();
    assert!((2..ALONE_AFTER as usize).contains(&before), "{before} jobs before the restart");
    let kept = fs::read_to_string(dir.join("mainnet/last-job.txt")).unwrap();
    // The instance, its count of jobs (the activation is the first) and how many of the last were this updater's.
    assert_eq!(kept, format!("{} {} {before}\n", hex::encode(ups[0].inst.id), before + 1));
    ups = [fx.updater_in("lone", payer, window(8), Some(dir))];
    sent.extend(chain.drive(&fx, &mut ups, 20));
    let jobs = jobs(&sent);
    let waits: Vec<u64> = jobs.iter().map(|j| j.3).collect();
    println!("blocks from the update to its Open: {waits:?} (restarted after {before})");
    let alone = ALONE_AFTER as usize;
    assert!(waits.len() > alone + 1, "{} jobs", waits.len());
    // A transaction settles in the block after the reading that sends it (the first wait holds the initialization).
    assert!(waits[1..alone].iter().all(|w| (7..=8).contains(w)), "the second part of the turn: {waits:?}");
    assert!(waits[alone..].iter().all(|w| *w <= 5), "alone, the first part: {waits:?}");
    assert_eq!(refused(&sent), 0);
}

/// A job whose opener stops is taken over: the other updater sends its next step in the second part of its turn (6 or 7
/// blocks after it first reads the job, with a window of 8), and the steps after that one without waiting, as the party
/// that sent the last one.
#[test]
fn a_job_its_opener_leaves_is_taken_over_in_the_second_part() {
    let fx = Fx::load();
    let keys = [key(0xa7), key(0xa8)];
    let mut chain = Chain::new(&keys, &[1, 0], 1);
    let mut ups = [fx.updater("gone", keys[0].clone(), window(8)), fx.updater("stays", keys[1].clone(), window(8))];
    chain.drive(&fx, &mut ups, 4);
    let next = (fx.clock.now()..fx.entries.len()).find(|&i| !fx.entries[i].period_update).expect("a finality update");
    fx.clock.set(next + 1);
    let opened = (0..20).find_map(|_| chain.block(&mut ups).0.pop()).expect("its Open");
    assert_eq!((opened.who, opened.step, opened.applied), (0, Step::Open, true));
    chain.reads = vec![0, 1];
    let rest = chain.drive(&fx, &mut ups, next + 1);
    println!("opened in block {}; then {rest:?}", opened.round);
    let steps: Vec<(usize, Step, bool)> = rest.iter().map(|s| (s.who, s.step, s.applied)).collect();
    assert_eq!(steps, vec![(1, Step::Miller, true), (1, Step::Finish, true)]);
    assert!((7..=8).contains(&(rest[0].round - opened.round)), "taken over once the first part of a turn is over");
    assert_eq!(rest[1].round, rest[0].round + 1, "then at once");
}
