//! Copies of one update (RFP-021 R.9): beacon nodes serve different finality updates for one finalized checkpoint
//! (another attested header, signature slot or set of signers), and a light-client update's `signature_slot` is not
//! covered by the sync committee's signature (only its fork version is), so independent operators' sources need not
//! serve the same bytes for the same update. A job's id hashes the whole update, so before the updater learned other
//! parties' updates from their `Open`s on chain (`Ledger::messages_to`), it could not find a job opened for a copy its
//! sources never served, and opened a second job for the same update. Here: the bytes an `Open` carries give back the
//! bytes a source served (`served_update_of_open`, the SSZ encoders), and on the lab's recorded mainnet chain, two
//! updaters on one in-process LEZ chain whose sources serve different copies of each update.
#![cfg(feature = "harness")]

use std::fs;
use ferrata_updater::lez::PayerKey;

use sha2::Digest as _;

use ferrata_core::{
    witness::{CommitteeSummary, CompactUpdate},
    Root,
};
use ferrata_lez_wire::{Config, Message};
use ferrata_updater::{
    chain::{
        committee_key, decode_finality_update, decode_update, encode_finality_update, encode_update, preset, root,
        served_update_of_open,
    },
    config::{Fees, Policy},
    ledger::{HarnessLedger, Ledger, Tx},
    source::{lab_record, load_entries, Clock, Entry, Recorded, Source},
    updater::{Instance, Plan, Step, Updater, JOIN_WAIT_CAP, MAX_LEARN_PER_ROUND, MAX_PENDING_OPENS},
};

fn key(b: u8) -> PayerKey {
    ferrata_updater::lez::payer_key([b; 32])
}

fn no_sleep(_: u64) {}

/// Every recorded update, finality and period, of both recorded chains: the SSZ encoders give back the bytes the source
/// served (SSZ has one encoding per value), and the compact encoding an `Open` carries gives back the served bytes and
/// the kind of update (a period update only with the full committee its summary names).
#[test]
fn an_open_gives_back_the_bytes_a_source_served() {
    for name in ["mainnet", "sepolia"] {
        let config = preset(name, 2).unwrap();
        let entries = load_entries(&lab_record(name).join("updates"), &config).unwrap();
        let (mut finality, mut period) = (0, 0);
        for e in &entries {
            let decoded =
                if e.period_update { decode_update(&e.bytes, &config) } else { decode_finality_update(&e.bytes, &config) };
            let (u, layout) = decoded.unwrap();
            let again = if e.period_update { encode_update(&u, layout) } else { encode_finality_update(&u, layout) };
            assert_eq!(again, e.bytes, "{name}: entry {}: the encoder gives back the served bytes", e.seq);
            let compact = CompactUpdate::of(&u).encode(layout);
            let next = u.next_sync_committee.clone();
            let committee = |r: &Root| (committee_key(&next) == *r).then(|| next.clone());
            let (is_period, raw, back) = served_update_of_open(&compact, &config, committee).unwrap();
            assert_eq!((is_period, &raw, &back), (e.period_update, &e.bytes, &u), "{name}: entry {}", e.seq);
            if e.period_update {
                assert!(served_update_of_open(&compact, &config, |_| None).is_none(), "a period update needs its committee");
                period += 1;
            } else {
                finality += 1;
            }
        }
        println!("{name}: {finality} finality updates and {period} period updates given back byte for byte");
        assert!(finality > 0 && period > 0);
    }
}

/// A copy of the update `bytes` (a period update when `period`): its `signature_slot` moved by one slot, later unless
/// that leaves its sync-committee period, then earlier; the same finalized header, other bytes, another job id.
fn copy_of(bytes: &[u8], period: bool, config: &Config) -> Vec<u8> {
    let (mut u, layout) = if period { decode_update(bytes, config) } else { decode_finality_update(bytes, config) }.unwrap();
    let spec = config.spec();
    let s = u.signature_slot;
    let same = |t: u64| spec.period_at_slot(t) == spec.period_at_slot(s) && t > u.attested_header.beacon.slot;
    u.signature_slot = if same(s + 1) { s + 1 } else { s - 1 };
    assert!(same(u.signature_slot));
    if period {
        encode_update(&u, layout)
    } else {
        encode_finality_update(&u, layout)
    }
}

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

    /// An updater (window 1: no wait; join or wait at its default) whose one source serves the recorded updates, or
    /// (`copies`) a copy of each.
    fn updater(&self, label: &str, payer: PayerKey, copies: bool) -> Updater {
        let mut source = Recorded::open("a", &self.dir, &self.config, self.clock.clone()).unwrap();
        if copies {
            for e in &mut source.entries {
                e.bytes = copy_of(&e.bytes, e.period_update, &self.config);
            }
        }
        let inst = Instance::new("mainnet", HarnessLedger::program(), self.config.clone(), self.checkpoint);
        let policy = Policy { defer_window: 1, retry_base_ms: 0, ..Policy::default() };
        let sources: Vec<Box<dyn Source>> = vec![Box::new(source)];
        let mut u = Updater::new(label, inst, payer, Fees::default(), policy, sources, None).unwrap();
        u.sleep = no_sleep;
        u
    }

    /// The first clock `c` after which entry `c` (served from clock `c + 1`) is a finality update finalizing a later slot
    /// than every entry before it.
    fn new_finality_update(&self) -> usize {
        let e = &self.entries;
        let head = |upto: usize| e[..upto].iter().map(|x| x.finalized_slot).max().unwrap();
        (3..e.len() - 1).find(|&c| !e[c].period_update && e[c].finalized_slot > head(c)).expect("a new finality update")
    }
}

fn catch_up(fx: &Fx, a: &mut Updater, l: &mut HarnessLedger, c: usize) {
    fx.clock.set(c);
    for _ in 0..400 {
        if matches!(a.tick(l).unwrap(), Plan::UpToDate) {
            return;
        }
    }
    panic!("no catch-up to clock {c}");
}

/// The `Open`s `u` sent, whatever became of them (the metric's key is the step's name, `open`).
fn opens_sent(u: &Updater) -> u64 {
    u.metrics.tx.iter().filter(|((step, _), _)| step == "open").map(|(_, n)| n).sum()
}

fn show(p: &Plan) -> String {
    match p {
        Plan::Send(x) => format!("send {} of 0x{}", x.step.name(), &hex::encode(x.job_id)[..8]),
        p => format!("{p:?}"),
    }
}

/// `a`, whose source serves the recorded updates, opens U's job. `b`, whose source serves only a copy of U (never the
/// bytes `a` was served), learns U from `a`'s `Open` on chain, finds U's job open on the store, recognizes it as the same
/// update for the store (the same finalized header, no adoption), and joins it: its first step is that job's `Miller`,
/// not an `Open` of its copy. Without the chain's transactions (`serve_messages = false`, the updater before), `b`
/// opens its copy's job beside `a`'s.
#[test]
fn a_job_opened_for_a_copy_never_served_is_found_and_joined() {
    for messages in [true, false] {
        let fx = Fx::load();
        let c = fx.new_finality_update();
        let (ka, kb) = (key(0x81), key(0x82));
        let mut l = HarnessLedger::new(&[ka.clone(), kb.clone()]);
        l.serve_messages = messages;
        let mut a = fx.updater("a", ka, false);
        let mut b = fx.updater("b", kb, true);
        catch_up(&fx, &mut a, &mut l, c);
        fx.clock.set(c + 1);
        let ja = match a.tick(&mut l).unwrap() {
            Plan::Send(x) if x.step == Step::Open => x.job_id,
            p => panic!("a: {}", show(&p)),
        };
        let first = b.tick(&mut l).unwrap();
        println!("messages {messages}: b's first round with U's job open: {}", show(&first));
        if messages {
            assert!(matches!(&first, Plan::Send(x) if x.step == Step::Miller && x.job_id == ja), "{}", show(&first));
            assert_eq!(b.metrics.updates_from_chain, 1, "U learned from a's Open");
            assert_eq!(b.metrics.jobs_joined, 1);
            for _ in 0..40 {
                let pa = a.tick(&mut l).unwrap();
                let pb = b.tick(&mut l).unwrap();
                if matches!((&pa, &pb), (Plan::UpToDate, Plan::UpToDate)) {
                    break;
                }
            }
            assert_eq!(a.inst.store(&l).unwrap().unwrap().finalized.slot, fx.entries[c].finalized_slot, "U applied");
            assert_eq!(b.metrics.count("refused"), 0);
            assert_eq!(opens_sent(&b), 0, "b paid no Open: {:?}", b.metrics.tx);
        } else {
            assert!(matches!(&first, Plan::Send(x) if x.step == Step::Open && x.job_id != ja), "{}", show(&first));
            assert_eq!(b.metrics.updates_from_chain, 0);
        }
    }
}

/// `a` and `b` (served different copies of U) open their copies' jobs in one block: neither could read the other's.
/// Then each learns the other's copy from the chain; the job whose update ranks higher (as many steps; the earlier
/// signature slot) leads, both continue it, and the other is abandoned with its `Open` alone. Without the chain's
/// transactions each carries its own job on, and the one that does not finish is abandoned with more than its `Open`.
#[test]
fn of_two_copies_opened_in_one_block_one_is_finished_and_the_other_left_at_its_open() {
    let mut abandoned_steps = Vec::new();
    for messages in [true, false] {
        let fx = Fx::load();
        let c = fx.new_finality_update();
        let (ka, kb) = (key(0x83), key(0x84));
        let mut l = HarnessLedger::new(&[ka.clone(), kb.clone()]);
        l.serve_messages = messages;
        let mut a = fx.updater("a", ka, false);
        let mut b = fx.updater("b", kb, true);
        catch_up(&fx, &mut a, &mut l, c);
        fx.clock.set(c + 1);
        // Both plan against the same store (one block), then both are settled.
        let (Plan::Send(xa), Plan::Send(xb)) = (a.plan(&l).unwrap(), b.plan(&l).unwrap()) else { panic!("both open") };
        assert!(xa.step == Step::Open && xb.step == Step::Open && xa.job_id != xb.job_id);
        assert!(a.submit(&mut l, &xa, false).unwrap().unwrap().applied);
        assert!(b.submit(&mut l, &xb, false).unwrap().unwrap().applied);
        let mut sent: Vec<(Root, Step, bool)> = vec![(xa.job_id, Step::Open, true), (xb.job_id, Step::Open, true)];
        for _ in 0..60 {
            let mut idle = true;
            for u in [&mut a, &mut b] {
                let n = l.log.len();
                let p = u.tick(&mut l).unwrap();
                if let (Plan::Send(x), true) = (&p, l.log.len() > n) {
                    sent.push((x.job_id, x.step, l.log.last().unwrap().2.applied));
                }
                idle &= matches!(p, Plan::UpToDate);
            }
            if idle {
                break;
            }
        }
        assert_eq!(a.inst.store(&l).unwrap().unwrap().finalized.slot, fx.entries[c].finalized_slot, "U applied");
        let applied = |j: &Root| sent.iter().filter(|s| s.0 == *j && s.2).count();
        let finished = |j: &Root| sent.iter().any(|s| s.0 == *j && s.1 == Step::Finish && s.2);
        assert!(finished(&xa.job_id) != finished(&xb.job_id), "exactly one job finished");
        let other = if finished(&xa.job_id) { xb.job_id } else { xa.job_id };
        println!("messages {messages}: the job not finished has {} applied step(s)", applied(&other));
        if messages {
            // The original's signature slot is the earlier: its job leads at as many steps.
            assert!(finished(&xa.job_id), "a's job (the earlier signature slot) finished");
            assert!(b.metrics.updates_from_chain >= 1 && a.metrics.updates_from_chain >= 1);
        }
        abandoned_steps.push(applied(&other));
    }
    assert_eq!(abandoned_steps[0], 1, "learning each other's copies, the job left has its Open alone");
    assert!(abandoned_steps[1] > 1, "without it, the job left has more: {}", abandoned_steps[1]);
}

/// The finality update `bytes` with its signature slot moved by `k` slots (within its period, after its attested slot).
fn copy_by(bytes: &[u8], config: &Config, k: u64) -> (Vec<u8>, ferrata_core::types::LightClientUpdate) {
    let (mut u, layout) = decode_finality_update(bytes, config).unwrap();
    let spec = config.spec();
    let s = u.signature_slot;
    assert_eq!(spec.period_at_slot(s + k), spec.period_at_slot(s), "copy {k} stays in the period");
    u.signature_slot = s + k;
    (encode_finality_update(&u, layout), u)
}

/// Another party opens the jobs of five copies of U on one store, then sends the `Miller` of one of them: that job
/// leads. An updater whose source serves U itself reads the five `Open`s in one round. Remembered one by one, five
/// copies of one update exceed `KNOWN_PER_KIND` (4) beside its own: before this test's fix a later copy pushed an
/// earlier one out of `known` before its job was read open, and the one pushed out first (the least digest of the first
/// three, all served in one round) is the one this test advances. The updater finds the leading job and joins it: its
/// first step is that job's `Finish`.
#[test]
fn a_batch_of_copies_read_at_once_keeps_the_job_that_leads() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (kb, opener) = (key(0x85), key(0x86));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    let copies: Vec<(Vec<u8>, Tx)> = (1..=5u64)
        .map(|k| {
            let (raw, u) = copy_by(&fx.entries[c].bytes, &fx.config, k);
            let tx = b.open_unchecked(&l, &u).unwrap();
            (raw, tx)
        })
        .collect();
    for (_, tx) in &copies {
        assert!(l.submit(&opener, tx, 4_800_000, 1_000_000_000).unwrap().applied, "the other party's Open");
    }
    // The copy remembered fourth pushed out the least digest of the first three.
    let digest = |raw: &Vec<u8>| -> Root { sha2::Sha256::digest(raw).into() };
    let lead = (0..3).min_by_key(|&i| digest(&copies[i].0)).unwrap();
    let job = copies[lead].1.actors[1];
    let miller = Tx {
        label: "the other party's Miller".into(),
        root: job,
        message: borsh::to_vec(&Message::Miller).unwrap(),
        actors: vec![job],
        evidence: vec![],
        time_ms: copies[lead].1.time_ms,
    };
    assert!(l.submit(&opener, &miller, 4_800_000, 1_000_000_000).unwrap().applied, "the leading job's Miller");
    let first = b.tick(&mut l).unwrap();
    println!("five copies' jobs open, copy {} through its Miller: b {}", lead + 1, show(&first));
    assert_eq!(b.metrics.updates_from_chain, 5, "the five copies learned");
    assert!(
        matches!(&first, Plan::Send(x) if x.step == Step::Finish && x.tx.root == job),
        "b joins the leading job: {}",
        show(&first)
    );
}

/// More Open messages arrive in one reading than the learning bound can judge in a round. The real competing Open
/// follows 64 decoys, so it is still queued when this updater chooses its own Open. Sending now would spend on a job
/// that the queued Open already leads. Instead the updater holds, judges the queued Open next round and joins its job.
#[test]
fn a_send_waits_until_every_unread_open_is_judged() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (kb, opener) = (key(0x88), key(0x89));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    let opened = opens_sent(&b);

    for _ in 0..MAX_LEARN_PER_ROUND {
        let message = Message::Open { update: vec![0xff], signers: vec![] };
        l.applied.push((l.block_id, b.inst.actor(), borsh::to_vec(&message).unwrap()));
    }
    let copy = copy_of(&fx.entries[c].bytes, false, &fx.config);
    let (update, _) = decode_finality_update(&copy, &fx.config).unwrap();
    let open = b.open_unchecked(&l, &update).unwrap();
    let job = open.actors[1];
    assert!(l.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap().applied);

    let before = l.log.len();
    let held = b.tick(&mut l).unwrap();
    assert!(matches!(held, Plan::Deferred(Step::Open)), "the queued competitor was not judged: {}", show(&held));
    assert_eq!(l.log.len(), before, "no transaction paid while an Open is unread");
    let joined = b.tick(&mut l).unwrap();
    assert!(
        matches!(&joined, Plan::Send(x) if x.step == Step::Miller && x.tx.root == job),
        "join the queued competitor: {}",
        show(&joined)
    );
    assert_eq!(b.metrics.updates_from_chain, 1);
    assert_eq!(opens_sent(&b), opened, "the duplicate Open was never sent: {:?}", b.metrics.tx);
}

/// An applied `Open` whose period update moves the store but names a committee this updater has nowhere is examined,
/// then deferred. Here the update is forged (a real one's fields, another update's well-formed signature: the program
/// checks the signature at its later steps, so the `Open` is applied), so its job never moves. It is waited for as any
/// other job open on the store, so passed once it has not moved for `join_wait_rounds` (12 rounds here): `b` sends
/// nothing for those rounds, then its own `Open`, and finishes its job while the committee stays unavailable; the
/// deferred `Open` holds no send for good. Before an independent review's M1 its job was not waited for at all.
#[test]
fn a_deferred_open_holds_sends_only_to_the_wait_bound() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (kb, opener) = (key(0x8a), key(0x8b));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);

    // This structurally valid update is beyond what b's sources have served; its next committee is therefore unknown.
    // A well-formed signature for another update does not prevent Open being applied: BLS verification is Miller's
    // later step. (Flipping an arbitrary signature byte can make the point malformed, which Open itself rejects.)
    let store = b.inst.store(&l).unwrap().unwrap();
    let p = unheld_period_update(&fx, &store, c);
    let (mut forged, _) = decode_update(&fx.entries[p].bytes, &fx.config).unwrap();
    let (other, _) = decode_finality_update(&fx.entries[c].bytes, &fx.config).unwrap();
    forged.sync_aggregate.signature = other.sync_aggregate.signature;
    let open = b.open_unchecked(&l, &forged).unwrap();
    let outcome = l.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap();
    assert!(outcome.applied, "the forged Open was not applied: {}", outcome.note);

    let wait = b.policy.join_wait();
    for round in 0..wait {
        let before = l.log.len();
        let held = b.tick(&mut l).unwrap();
        assert!(matches!(held, Plan::Deferred(Step::Open)), "round {round}: b waits for the job: {}", show(&held));
        assert_eq!(l.log.len(), before, "round {round}: nothing paid");
        assert!(b.metrics.last_plan.contains("its Open deferred"), "{}", b.metrics.last_plan);
    }
    let sent = b.tick(&mut l).unwrap();
    assert!(
        matches!(&sent, Plan::Send(x) if x.step == Step::Open && x.tx.actors[1] != open.actors[1]),
        "at the bound b sends its own Open: {}",
        show(&sent)
    );
    assert!(l.log.last().is_some_and(|(_, _, out)| out.applied), "b's own Open was not applied");
    assert_eq!(b.metrics.stalled_jobs_passed, 1, "the forged job passed once");
    assert_eq!(b.metrics.updates_from_chain, 0, "the forged update was not learned");
    // The unavailable committee stays unavailable while b finishes its own job and reaches UpToDate.
    for _ in 0..20 {
        let before = l.log.len();
        let next = b.tick(&mut l).unwrap();
        if matches!(next, Plan::UpToDate) {
            break;
        }
        assert!(l.log.len() > before, "deferred Open blocked b's next job step: {}", show(&next));
    }
    assert_eq!(b.inst.store(&l).unwrap().unwrap().finalized.slot, fx.entries[c].finalized_slot);
}

/// Residual bound: 65 distinct, genuinely applied Opens in one reading exceed the 64 judged in a round. The updater
/// holds its own send for that round; the next examines the last one and proceeds. Every decoy was a charged Open.
#[test]
fn more_than_one_round_of_applied_opens_holds_sends_for_one_round() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (kb, opener) = (key(0x8c), key(0x8d));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b = fx.updater("b", kb.clone(), false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);

    let before = l.log.len();
    let opened = opens_sent(&b);
    let mut paid = 0;
    for k in 1..=(MAX_LEARN_PER_ROUND as u64 + 1) {
        let (_, update) = copy_by(&fx.entries[c].bytes, &fx.config, k);
        let open = b.open_unchecked(&l, &update).unwrap();
        let outcome = l.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap();
        assert!(outcome.applied, "copy {k} was not applied: {}", outcome.note);
        assert!(outcome.fee > 0, "copy {k}'s Open cost no fee");
        paid += outcome.fee;
    }
    assert_eq!(l.log.len(), before + MAX_LEARN_PER_ROUND + 1);
    let held = b.tick(&mut l).unwrap();
    assert!(matches!(held, Plan::Deferred(Step::Open)), "the 65th Open was not left unread: {}", show(&held));
    assert_eq!(l.log.len(), before + MAX_LEARN_PER_ROUND + 1, "no updater send while its queue is nonempty");
    let next = b.tick(&mut l).unwrap();
    assert!(matches!(next, Plan::Send(_)), "the updater did not resume after judging all 65: {}", show(&next));
    assert_eq!(b.metrics.updates_from_chain, (MAX_LEARN_PER_ROUND + 1) as u64);
    println!("65 applied decoy Opens cost their sender {paid}; b sent no duplicate Open");
    assert!(paid > 0);
    assert_eq!(opens_sent(&b), opened, "b paid no Open: {:?}", b.metrics.tx);
}

/// `Open`s of `updates` (compact encodings) the chain is made to show applied to the instance, in a block of their own:
/// `Ledger::messages_to` gives them, but no transaction was settled and no job opened.
fn inject(l: &mut HarnessLedger, b: &Updater, updates: Vec<Vec<u8>>) {
    for update in updates {
        let message = Message::Open { update, signers: vec![] };
        l.applied.push((l.block_id, b.inst.actor(), borsh::to_vec(&message).unwrap()));
    }
    l.block_id += 1;
}

/// The compact encoding of entry `c` (a finality update past the store) made a period update naming a next committee
/// nobody holds (its keys root `tag` repeated): an `Open` of it is judged and deferred, round after round, for that
/// committee.
fn withheld(fx: &Fx, c: usize, tag: u8) -> Vec<u8> {
    let (u, layout) = decode_finality_update(&fx.entries[c].bytes, &fx.config).unwrap();
    let mut compact = CompactUpdate::of(&u);
    compact.next_sync_committee = Some(CommitteeSummary { pubkeys_root: [tag; 32], aggregate_pubkey: [tag; 48] });
    compact.encode(layout)
}

/// An `Open` deferred for its committee is judged at most once a round (an independent review's M3): the counts are
/// taken before the round judges any, so the `Open` deferred in the round it is read is not judged again in it, and in
/// the next round it is judged once, not again and again until the round's 64 judgments are spent.
#[test]
fn a_deferred_open_is_judged_once_a_round() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let kb = key(0x8e);
    let mut l = HarnessLedger::new(std::slice::from_ref(&kb));
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    inject(&mut l, &b, vec![withheld(&fx, c, 0x51)]);
    let judged = b.metrics.opens_judged;
    let first = b.tick(&mut l).unwrap();
    assert!(matches!(&first, Plan::Send(x) if x.step == Step::Open), "b opens its job: {}", show(&first));
    assert_eq!(b.metrics.opens_judged - judged, 1, "the deferred Open judged once in the round it was read");
    let second = b.tick(&mut l).unwrap();
    assert!(matches!(&second, Plan::Send(x) if x.step == Step::Miller), "b's Miller: {}", show(&second));
    assert_eq!(b.metrics.opens_judged - judged, 3, "next round: b's own Open read back, and the deferred one once");
    assert_eq!(b.metrics.updates_from_chain, 0, "nothing learned");
}

/// Unread `Open`s are judged before deferred ones, and every deferred one once a round in what the unread ones leave of
/// the round's 64 judgments (an independent review's M3): two deferred `Open`s, then 64 unread ones (b's own `Open` read
/// back, 62 that name no update, and last a copy of U to learn): that round judges the 64 unread ones, the copy among
/// them, and neither deferred one; the next judges the two deferred ones once each.
#[test]
fn unread_opens_come_first_and_each_deferred_one_is_judged_once() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let kb = key(0x8f);
    let mut l = HarnessLedger::new(std::slice::from_ref(&kb));
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    inject(&mut l, &b, vec![withheld(&fx, c, 0x52), withheld(&fx, c, 0x53)]);
    let judged = b.metrics.opens_judged;
    let first = b.tick(&mut l).unwrap();
    assert!(matches!(&first, Plan::Send(x) if x.step == Step::Open), "b opens its job: {}", show(&first));
    assert_eq!(b.metrics.opens_judged - judged, 2, "the two read and deferred, each judged once");

    let (raw, _) = copy_by(&fx.entries[c].bytes, &fx.config, 1);
    let (u, layout) = decode_finality_update(&raw, &fx.config).unwrap();
    let mut unread = vec![vec![0xff]; MAX_LEARN_PER_ROUND - 2];
    unread.push(CompactUpdate::of(&u).encode(layout));
    inject(&mut l, &b, unread);
    let judged = b.metrics.opens_judged;
    let second = b.tick(&mut l).unwrap();
    assert!(matches!(&second, Plan::Send(x) if x.step == Step::Miller), "b's Miller: {}", show(&second));
    assert_eq!(b.metrics.opens_judged - judged, MAX_LEARN_PER_ROUND as u64, "the 64 unread ones, no deferred one");
    assert_eq!(b.metrics.updates_from_chain, 1, "the copy, the last unread one, learned before any deferred one");

    let judged = b.metrics.opens_judged;
    let third = b.tick(&mut l).unwrap();
    assert!(matches!(&third, Plan::Send(_)), "b's next step: {}", show(&third));
    assert_eq!(b.metrics.opens_judged - judged, 2, "then each deferred one once");
}

/// The first period update after entry `c` whose next committee is neither of `store`'s and is carried by no period
/// update up to entry `c`: an updater served the record up to entry `c` holds it nowhere.
fn unheld_period_update(fx: &Fx, store: &ferrata_core::witness::CompactStore, c: usize) -> usize {
    let next = |e: &Entry| committee_key(&decode_update(&e.bytes, &fx.config).unwrap().0.next_sync_committee);
    let mut held: Vec<Root> = fx.entries[..=c].iter().filter(|e| e.period_update).map(next).collect();
    held.push(store.current.pubkeys_root);
    held.extend(store.next.map(|n| n.pubkeys_root));
    (c + 1..fx.entries.len())
        .find(|&i| fx.entries[i].period_update && !held.contains(&next(&fx.entries[i])))
        .expect("a later period update whose next committee is not held")
}

impl Fx {
    /// An updater as [`Fx::updater`] whose one source serves `entries`, in that order, on a clock of its own (entry `i`
    /// served from clock `i + 1`), set to serve them all.
    fn updater_serving(&self, label: &str, payer: PayerKey, entries: Vec<Entry>) -> (Updater, Clock) {
        let clock = Clock::new(entries.len());
        let mut source = Recorded::open("a", &self.dir, &self.config, clock.clone()).unwrap();
        source.entries = entries;
        let inst = Instance::new("mainnet", HarnessLedger::program(), self.config.clone(), self.checkpoint);
        let policy = Policy { defer_window: 1, retry_base_ms: 0, ..Policy::default() };
        let sources: Vec<Box<dyn Source>> = vec![Box::new(source)];
        let mut u = Updater::new(label, inst, payer, Fees::default(), policy, sources, None).unwrap();
        u.sleep = no_sleep;
        (u, clock)
    }
}

/// An honest party opens the job of a real period update P that `b`'s sources have not served, so `b` holds P's next
/// committee nowhere: `b` defers P's `Open`. Before an independent review's M1 the deferred `Open` was left out of join
/// or wait, and `b` opened a job of its own finality update beside P's, on the same store, in the same round. Now P's
/// job, read from the `Open`'s compact encoding, is waited for as any other job open on the store: while the honest
/// party moves it to its `Finish`, `b` sends nothing; P applied, `b`'s update is superseded or opened on the new store,
/// and no job of `b`'s was ever open beside P's.
#[test]
fn a_job_whose_open_is_deferred_is_waited_for() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (ka, kb) = (key(0x90), key(0x91));
    let mut l = HarnessLedger::new(&[ka.clone(), kb.clone()]);
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    let paid = b.metrics.tx.clone();
    let store = b.inst.store(&l).unwrap().unwrap();
    let p = unheld_period_update(&fx, &store, c);
    let mut served: Vec<Entry> = fx.entries[..c].to_vec();
    served.push(fx.entries[p].clone());
    let (mut a, _) = fx.updater_serving("a", ka, served);
    let jp = match a.tick(&mut l).unwrap() {
        Plan::Send(x) if x.step == Step::Open && l.log.last().unwrap().2.applied => x.job_id,
        other => panic!("a opens P's job: {}", show(&other)),
    };
    let mut waits = 0;
    for _ in 0..20 {
        if b.inst.store(&l).unwrap().unwrap() != store {
            break;
        }
        let before = l.log.len();
        let plan = b.tick(&mut l).unwrap();
        assert_eq!(l.log.len(), before, "b paid nothing while P's job was open on its store: {}", show(&plan));
        assert!(matches!(plan, Plan::Deferred(Step::Open)), "b waits: {}", show(&plan));
        assert!(b.metrics.last_plan.contains(&hex::encode(jp)[..16]), "for P's job: {}", b.metrics.last_plan);
        assert!(b.metrics.last_plan.contains("its Open deferred"), "{}", b.metrics.last_plan);
        waits += 1;
        a.tick(&mut l).unwrap();
    }
    let after = b.inst.store(&l).unwrap().unwrap();
    assert_ne!(after, store, "P applied by the honest party");
    assert_eq!(after.finalized.slot, fx.entries[p].finalized_slot);
    println!("b waited {waits} round(s) for P's job (its Open deferred), then P was applied");
    assert!(waits >= 2 && b.metrics.updates_from_chain == 0);
    assert_eq!(b.metrics.tx, paid, "b paid no step on P's store");
}

/// An honest party opens the job of P', a copy of P (another signature slot); `b` holds P''s next committee nowhere, so
/// it defers the `Open` and waits for the job. Then `b`'s source serves P itself, whose next committee is P''s: the
/// deferred `Open` is judged again, learned, and its job recognized as the same update for the store as `b`'s own
/// choice, P: `b` joins it (its `Miller`), and never opens P's job beside it. Before an independent review's M1, `b`
/// opened its finality update's job in the first round.
#[test]
fn a_deferred_open_is_joined_once_its_committee_arrives() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (kb, opener) = (key(0x92), key(0x93));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b0 = fx.updater("b0", kb.clone(), false);
    catch_up(&fx, &mut b0, &mut l, c);
    let store = b0.inst.store(&l).unwrap().unwrap();
    let p = unheld_period_update(&fx, &store, c);
    // b: the record up to entry c, then P (served from its clock c + 2).
    let mut served: Vec<Entry> = fx.entries[..=c].to_vec();
    served.push(fx.entries[p].clone());
    let (mut b, clock) = fx.updater_serving("b", kb, served);
    clock.set(c + 1);
    let copy = copy_of(&fx.entries[p].bytes, true, &fx.config);
    let (update, _) = decode_update(&copy, &fx.config).unwrap();
    let open = b0.open_unchecked(&l, &update).unwrap();
    let job = open.actors[1];
    let outcome = l.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap();
    assert!(outcome.applied, "the honest party's Open of P': {}", outcome.note);
    for round in 0..3 {
        let before = l.log.len();
        let plan = b.tick(&mut l).unwrap();
        assert!(matches!(plan, Plan::Deferred(Step::Open)), "round {round}: b waits: {}", show(&plan));
        assert_eq!(l.log.len(), before, "round {round}: nothing paid");
        assert!(b.metrics.last_plan.contains("its Open deferred"), "{}", b.metrics.last_plan);
    }
    assert_eq!(b.metrics.updates_from_chain, 0, "P' not learned without its committee");
    clock.set(c + 2);
    let joined = b.tick(&mut l).unwrap();
    assert!(
        matches!(&joined, Plan::Send(x) if x.step == Step::Miller && x.tx.root == job),
        "b joins P''s job once P's committee arrives: {}",
        show(&joined)
    );
    assert!(l.log.last().unwrap().2.applied, "b's Miller of P''s job applied");
    assert_eq!(b.metrics.updates_from_chain, 1, "P' learned from its Open");
    assert_eq!(b.metrics.jobs_joined, 1);
    assert_eq!(opens_sent(&b), 0, "b opened no job: {:?}", b.metrics.tx);
}

/// A real competing `Open` (a copy of U, the update `b` chooses), then more `Open`s than the unread queue holds
/// (`MAX_PENDING_OPENS`, 256, that name no update), all read at once. Before an independent review's M2 the queue kept
/// its newest 256 and dropped the oldest, the competitor: once the rest were judged nothing was unread, and `b` opened
/// U's job beside the competitor's. Now a read takes only what the queue has room for and leaves the cursor where it
/// was, so the rest is read again in later rounds: nothing is dropped, the competitor is judged first, and `b`, holding
/// every send until the last of them is judged, joins its job.
#[test]
fn a_competitor_read_before_more_opens_than_the_queue_holds_is_joined() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (kb, opener) = (key(0x94), key(0x95));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    let opened = opens_sent(&b);
    let copy = copy_of(&fx.entries[c].bytes, false, &fx.config);
    let (update, _) = decode_finality_update(&copy, &fx.config).unwrap();
    let open = b.open_unchecked(&l, &update).unwrap();
    let job = open.actors[1];
    assert!(l.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap().applied, "the competitor's Open");
    inject(&mut l, &b, vec![vec![0xff]; MAX_PENDING_OPENS]);
    let mut held = 0;
    let joined = loop {
        let before = l.log.len();
        let plan = b.tick(&mut l).unwrap();
        if l.log.len() > before {
            break plan;
        }
        assert!(matches!(plan, Plan::Deferred(Step::Open)), "b holds: {}", show(&plan));
        held += 1;
        assert!(held < 10, "b never sent");
    };
    println!("{} Opens read at once: b held {held} round(s), then {}", MAX_PENDING_OPENS + 1, show(&joined));
    assert!(
        matches!(&joined, Plan::Send(x) if x.step == Step::Miller && x.tx.root == job),
        "b joins the competitor: {}",
        show(&joined)
    );
    // 257 judged 64 a round: b holds four rounds, and the fifth judges the last one and joins.
    assert_eq!(held + 1, (MAX_PENDING_OPENS + 1).div_ceil(MAX_LEARN_PER_ROUND), "every Open judged before b sends");
    assert_eq!(b.metrics.opens_dropped, 0, "no Open dropped unjudged");
    assert_eq!(b.metrics.updates_from_chain, 1, "the competitor learned");
    assert_eq!(opens_sent(&b), opened, "b opened no job: {:?}", b.metrics.tx);
}

/// The deferred queue full (`MAX_PENDING_OPENS`): the `Open` of a real period update P whose next committee `b` holds
/// nowhere (its job open on `b`'s store) and 255 that name committees nobody holds, all judged and deferred; then 256
/// unread `Open`s that name no update. Before an independent review's M2 one bound covered both queues and dropped
/// deferred entries first, so the unread ones pushed P's out, and once they were judged `b` opened its own job beside
/// P's. Now the unread queue has a bound of its own: P's `Open` stays deferred and its job is still waited for.
#[test]
fn unread_opens_do_not_push_deferred_ones_out() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (kb, opener) = (key(0x96), key(0x97));
    let mut l = HarnessLedger::new(&[kb.clone(), opener.clone()]);
    let mut b = fx.updater("b", kb, false);
    catch_up(&fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    let paid = b.metrics.tx.clone();
    let store = b.inst.store(&l).unwrap().unwrap();
    let p = unheld_period_update(&fx, &store, c);
    let (update, _) = decode_update(&fx.entries[p].bytes, &fx.config).unwrap();
    let open = b.open_unchecked(&l, &update).unwrap();
    assert!(l.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap().applied, "P's Open");
    inject(&mut l, &b, (0..(MAX_PENDING_OPENS - 1) as u8).map(|t| withheld(&fx, c, t)).collect());
    let mut rounds = 0;
    let waits_for_p = |b: &Updater| b.metrics.last_plan.contains("its Open deferred");
    // The 256 judged (64 a round) and deferred: b then waits for P's job.
    while !waits_for_p(&b) {
        let before = l.log.len();
        let plan = b.tick(&mut l).unwrap();
        assert_eq!(l.log.len(), before, "b paid nothing: {}", show(&plan));
        rounds += 1;
        assert!(rounds <= 5, "b never waited for P's job: {}", b.metrics.last_plan);
    }
    inject(&mut l, &b, vec![vec![0xff]; MAX_PENDING_OPENS]);
    let judged = b.metrics.opens_judged;
    while b.metrics.opens_judged - judged < MAX_PENDING_OPENS as u64 || !waits_for_p(&b) {
        let before = l.log.len();
        let plan = b.tick(&mut l).unwrap();
        assert_eq!(l.log.len(), before, "b paid nothing beside P's job: {}", show(&plan));
        rounds += 1;
        assert!(rounds < b.policy.join_wait(), "within P's wait: {}", b.metrics.last_plan);
    }
    println!("after {rounds} rounds b still waits for P's job: {}", b.metrics.last_plan);
    assert_eq!(b.metrics.opens_dropped, 0, "nothing dropped");
    assert_eq!(b.metrics.tx, paid, "b paid nothing");
}

/// `Open`s whose updates no longer move the store (the history of earlier stores; all of it is read after a start) are
/// not queued, so they hold no send now that every unread `Open` does: a fresh updater whose first read finds 100 of
/// them (and the catch-up's own) opens its job in its first round and judges none of them. Before, each was queued and
/// judged, 64 a round, and with every unread `Open` holding the sends, the first round sent nothing.
#[test]
fn opens_of_earlier_stores_hold_no_send() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let kb = key(0x98);
    let mut l = HarnessLedger::new(std::slice::from_ref(&kb));
    let mut b0 = fx.updater("b0", kb.clone(), false);
    catch_up(&fx, &mut b0, &mut l, c);
    fx.clock.set(c + 1);
    let (u, layout) = decode_finality_update(&fx.entries[1].bytes, &fx.config).unwrap();
    assert!(fx.entries[1].finalized_slot < b0.inst.store(&l).unwrap().unwrap().finalized.slot, "an earlier update");
    inject(&mut l, &b0, vec![CompactUpdate::of(&u).encode(layout); 100]);
    let mut b = fx.updater("b", kb, false);
    let first = b.tick(&mut l).unwrap();
    assert!(matches!(&first, Plan::Send(x) if x.step == Step::Open), "b opens its job at once: {}", show(&first));
    assert_eq!(b.metrics.opens_judged, 0, "none of them queued");
}

/// The in-process chain whose transactions cannot be read (`Ledger::messages_to` fails, as a backend whose block history
/// is unreachable while its account reads still work).
struct NoHistory {
    inner: HarnessLedger,
}

impl Ledger for NoHistory {
    fn actor_state(&self, actor: lee::Actor) -> anyhow::Result<Vec<u8>> {
        self.inner.actor_state(actor)
    }
    fn submit(
        &mut self,
        payer: &PayerKey,
        tx: &Tx,
        gas_limit: u64,
        max_fee: u128,
    ) -> anyhow::Result<ferrata_updater::ledger::TxOutcome> {
        self.inner.submit(payer, tx, gas_limit, max_fee)
    }
    fn messages_to(&self, _root: lee::Actor, _after: u64) -> anyhow::Result<Option<(Vec<Vec<u8>>, u64)>> {
        anyhow::bail!("the block history is unreachable (injected)")
    }
}

/// Five rounds in a row in which the instance's transactions cannot be read turn `/health` `degraded`, saying so (the
/// jobs other parties open for copies its sources do not serve are not seen meanwhile); the updater still works from
/// what its sources serve.
#[test]
fn unread_transactions_are_reported_by_health() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let ka = key(0x87);
    let mut l = NoHistory { inner: HarnessLedger::new(std::slice::from_ref(&ka)) };
    let mut a = fx.updater("a", ka, false);
    fx.clock.set(c);
    let mut rounds = 0;
    while a.metrics.learn_failures < 5 {
        a.tick(&mut l).unwrap();
        rounds += 1;
        assert!(rounds < 400, "the transactions were never asked for");
    }
    let (status, why) = a.health();
    println!("after {rounds} rounds: {status} {why:?}");
    assert!(why.iter().any(|w| w.contains("transactions could not be read")), "{why:?}");
    assert_ne!(status, "ok");
    assert!(a.render_metrics().contains("ferrata_updater_transactions_unread_rounds{daemon=\"a\",chain=\"mainnet\"} "));
}

/// The in-process chain as the sequencer backend shows one whose newest blocks are not final yet: heights and
/// `messages_to` end at the last final block, an account that a later block changed cannot be read (the sequencer and the
/// follower of the final blocks disagree on it), and `messages_ahead` gives the later blocks' messages (`says` off: not,
/// as before this check). A transaction this updater sends is final when `submit` returns, and so is all before it.
struct Unfinal {
    inner: HarnessLedger,
    last_final: u64,
    final_state: lee::V03State,
    says: bool,
}

impl Unfinal {
    fn new(inner: HarnessLedger) -> Self {
        let (last_final, final_state) = (inner.block_id - 1, inner.state.clone());
        Self { inner, last_final, final_state, says: true }
    }

    fn finalise(&mut self) {
        (self.last_final, self.final_state) = (self.inner.block_id - 1, self.inner.state.clone());
    }
}

impl Ledger for Unfinal {
    fn actor_state(&self, actor: lee::Actor) -> anyhow::Result<Vec<u8>> {
        let read = |state: &lee::V03State| {
            state.get_account_by_id(actor.account_id).data.actor_state(actor.program_account_id).to_vec()
        };
        let followed = read(&self.final_state);
        anyhow::ensure!(read(&self.inner.state) == followed, "the sequencer and the follower disagree");
        Ok(followed)
    }
    fn submit(
        &mut self,
        payer: &PayerKey,
        tx: &Tx,
        gas_limit: u64,
        max_fee: u128,
    ) -> anyhow::Result<ferrata_updater::ledger::TxOutcome> {
        let out = self.inner.submit(payer, tx, gas_limit, max_fee)?;
        self.finalise();
        Ok(out)
    }
    fn height(&self) -> Option<u64> {
        Some(self.last_final)
    }
    fn messages_to(&self, root: lee::Actor, after: u64) -> anyhow::Result<Option<(Vec<Vec<u8>>, u64)>> {
        let seen = |(b, r, _): &&(u64, lee::Actor, Vec<u8>)| *b > after && *b <= self.last_final && *r == root;
        let messages = self.inner.applied.iter().filter(seen).map(|(_, _, m)| m.clone()).collect();
        Ok(Some((messages, self.last_final.max(after))))
    }
    fn messages_ahead(&self, root: lee::Actor) -> anyhow::Result<Vec<Vec<u8>>> {
        let ahead = |(b, r, _): &&(u64, lee::Actor, Vec<u8>)| self.says && *b > self.last_final && *r == root;
        Ok(self.inner.applied.iter().filter(ahead).map(|(_, _, m)| m.clone()).collect())
    }
}

/// `b` caught up to clock `c` on a chain of its own, the clock moved to the next finality update.
fn waiting_to_open(fx: &Fx, c: usize, keys: &[PayerKey]) -> (Updater, Unfinal) {
    let mut l = HarnessLedger::new(keys);
    let mut b = fx.updater("b", keys[0].clone(), false);
    catch_up(fx, &mut b, &mut l, c);
    fx.clock.set(c + 1);
    (b, Unfinal::new(l))
}

/// Another party's `Open` of a copy of U is in a block published but not final yet when `b`'s turn to open U's job comes
/// (RFP-021 R.9: checked immediately before submitting). `b` sends nothing until the block is final, then joins that
/// job. Where the backend does not say what the newer blocks hold (the updater before), `b` opens a second job.
#[test]
fn an_open_in_a_block_not_final_yet_is_waited_for_and_joined() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    for says in [true, false] {
        let (kb, opener) = (key(0xa1), key(0xa2));
        let (mut b, mut l) = waiting_to_open(&fx, c, &[kb, opener.clone()]);
        l.says = says;
        let opened = opens_sent(&b);
        let (update, _) = decode_finality_update(&copy_of(&fx.entries[c].bytes, false, &fx.config), &fx.config).unwrap();
        let open = b.open_unchecked(&l, &update).unwrap();
        assert!(l.inner.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap().applied, "the other party's Open");
        let sent = l.inner.log.len();
        let first = b.tick(&mut l).unwrap();
        if !says {
            assert!(matches!(&first, Plan::Send(x) if x.step == Step::Open), "a second job: {}", show(&first));
            continue;
        }
        for _ in 0..3 {
            let plan = b.tick(&mut l).unwrap();
            assert!(matches!(plan, Plan::Deferred(Step::Open)), "b waits: {}", show(&plan));
            assert!(b.metrics.last_plan.contains("not final yet"), "{}", b.metrics.last_plan);
        }
        assert_eq!((l.inner.log.len(), b.metrics.waits_for_opens_ahead), (sent, 4), "nothing paid");
        l.finalise();
        let joined = b.tick(&mut l).unwrap();
        assert!(
            matches!(&joined, Plan::Send(x) if x.step == Step::Miller && x.tx.root == open.actors[1]),
            "b joins the job: {}",
            show(&joined)
        );
        assert_eq!((opens_sent(&b), b.metrics.jobs_joined), (opened, 1), "b opened none: {:?}", b.metrics.tx);
        assert!(b.render_metrics().contains("ferrata_updater_waits_for_opens_ahead_total{daemon=\"b\",chain=\"mainnet\"} 4"));
    }
}

/// A party whose `Open`s (of updates that would move the store, their jobs open nowhere) fill every new block holds
/// `b`'s own `Open` for [`JOIN_WAIT_CAP`] times `join_wait_rounds` blocks on one state of the instance, no longer.
#[test]
fn opens_in_every_new_block_hold_an_open_no_longer_than_the_cap() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (mut b, mut l) = waiting_to_open(&fx, c, &[key(0xa3)]);
    let cap = JOIN_WAIT_CAP * b.policy.join_wait();
    let start = l.last_final;
    loop {
        l.finalise();
        inject(&mut l.inner, &b, vec![withheld(&fx, c, l.last_final as u8)]);
        let held = l.last_final - start;
        let plan = b.tick(&mut l).unwrap();
        if matches!(&plan, Plan::Send(x) if x.step == Step::Open) {
            println!("sent after {held} blocks");
            assert_eq!(held, cap, "the cap");
            break;
        }
        assert!(matches!(plan, Plan::Deferred(Step::Open)), "{}", show(&plan));
        assert!(held < cap, "held past the cap");
    }
    assert_eq!(b.metrics.wait_caps, 1);
}

/// `Open`s in the newer blocks whose updates no longer move the store hold nothing.
#[test]
fn an_open_ahead_of_an_earlier_store_holds_no_send() {
    let fx = Fx::load();
    let c = fx.new_finality_update();
    let (mut b, mut l) = waiting_to_open(&fx, c, &[key(0xa4)]);
    let (u, layout) = decode_finality_update(&fx.entries[1].bytes, &fx.config).unwrap();
    inject(&mut l.inner, &b, vec![CompactUpdate::of(&u).encode(layout)]);
    let plan = b.tick(&mut l).unwrap();
    assert!(matches!(&plan, Plan::Send(x) if x.step == Step::Open), "{}", show(&plan));
    assert_eq!(b.metrics.waits_for_opens_ahead, 0);
}
