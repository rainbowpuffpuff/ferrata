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
    updater::{Instance, Plan, Step, Updater, MAX_LEARN_PER_ROUND},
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
            assert!(b.metrics.tx.keys().all(|(step, _)| step != "Open"), "b paid no Open: {:?}", b.metrics.tx);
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
    assert!(
        b.metrics.tx.keys().all(|(step, _)| step != "Open"),
        "the duplicate Open was never sent: {:?}",
        b.metrics.tx
    );
}

/// An applied Open whose period update moves the store but names a committee this updater has nowhere is examined,
/// then deferred. It must not become a permanent send lock: this updater still sends its own, unrelated finality
/// update in that same round and in later rounds while the committee remains unavailable.
#[test]
fn a_deferred_open_does_not_hold_sends() {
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
    let p = (c + 1..fx.entries.len()).find(|&i| fx.entries[i].period_update).expect("a later period update");
    let (mut forged, _) = decode_update(&fx.entries[p].bytes, &fx.config).unwrap();
    let (other, _) = decode_finality_update(&fx.entries[c].bytes, &fx.config).unwrap();
    forged.sync_aggregate.signature = other.sync_aggregate.signature;
    let open = b.open_unchecked(&l, &forged).unwrap();
    let outcome = l.submit(&opener, &open, 4_800_000, 1_000_000_000).unwrap();
    assert!(outcome.applied, "the forged Open was not applied: {}", outcome.note);

    let sent = b.tick(&mut l).unwrap();
    assert!(
        matches!(&sent, Plan::Send(x) if x.step == Step::Open && x.tx.actors[1] != open.actors[1]),
        "an examined, deferred Open held b's own send: {}",
        show(&sent)
    );
    assert!(l.log.last().is_some_and(|(_, _, out)| out.applied), "b's own Open was not applied");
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
    assert!(b.metrics.tx.keys().all(|(step, _)| step != "Open"), "b paid no Open: {:?}", b.metrics.tx);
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
