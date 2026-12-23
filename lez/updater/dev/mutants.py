"""Run some of the updater's tests with one of its fixes undone, to see them fail without it (red), then restore.

    python3 -I lez/updater/dev/mutants.py NAME [CARGO TEST ARGUMENTS...]
    python3 -I lez/updater/dev/mutants.py --check     # every mutant still applies to the sources (nothing written)

from the repository's root, with the environment the suite needs (`cd lez`-relative paths are handled here;
RISC0_DEV_MODE=1 and RISC0_HOME as for `cargo test -p ferrata-updater --features harness`). NAME is one of the keys
below; without arguments the tests that fix's commit added are run. Each mutant undoes one fix in the sources (the API
kept, so the tests compile), the tests run, and the sources are put back byte for byte, also when the run fails or is
stopped by Ctrl-C, SIGTERM or SIGHUP (cargo and the test processes it started are killed first: cargo runs in a session
of its own; SIGKILL cannot be caught). Exit status: cargo's (non-zero
expected: the tests fail without the fix); 128 + the signal's number when stopped. `dev/test_mutants.py` checks the
restoring.

The fixes (22 November 2026): m1 and m1near (an update signed in the future is
refused, of one finalized header the earliest-signed is taken; m1near also undoes m1roll's fix, which alone would pass
its tests; m1 too, so that it restores the old behaviour whole); m1roll (an update that can be
sent now ranks first, so one re-dated within the margin every round holds back only itself);
m4 (an `Open` waits its turn counted by the instance's state, not by its job, so a source serving a new copy each round
cannot postpone it); m6 (so does a step of a job this updater does not carry, so a source
opening each copy itself cannot either); m4reset and m7, their companions (after a step is sent on a state, the next of
its kind there waits a whole turn: m4reset, no new turn; m7, a fresh one); u2, L-U2 (a round
that cannot fetch the committees counts towards `down`); u3, L-U3 (a refusal whose re-reads fail is judged once the
chain reads again); u5, L-U5 (holds for good outlive HOLD_ROUNDS and restarts); u4f, L-U4f (an IPv6 client counts by
its /64); u6, L-U6 (the bound tests fail for a reader that takes an answer whole and then refuses it).

Join or wait (`policy.join_wait_rounds`, RFP-021 R.9, 27 November 2026): j1 (no step waits for, or joins, another job:
`tests/join_wait.rs`; j1gate the same, the in-process gate with overlapping updates abandoning jobs again); j2 (of two
jobs with as many steps, the newer update's leads); j3 (a job that stops moving holds the updater back for good); j4 (no
cap on a state); j5 (a job this updater opened and left holds it back); j6 (a carrier does not ask its sources, so it
does not find a newer job that leads its own); j7 (a copy of the chosen update open on the store is waited for, not
joined); j8 (only an `Open` waits: a step of a job behind another is sent); after the first review round, j2 makes the
older update's job lead at as many steps (the newer leads since); j9 (a job
whose account fails to read is taken for no job, so the updater sends: it used to fail the round), j10 (updaters
released together all send at once), j11 (a new copy of one update counts as a move), j12 (the copy behind is
joined), j13 (the cap not started again on a new state of the instance); after the second: j14 (each job passed when
first read, of a kind that stopped moving, restarts the turn, so a party opening one each turn holds the `Open` back).

The turns on the chain's height and the jobs of other parties' copies (ADR 0049, RFP-021 R.10 and R.9, 27 November
2026): c1 (the turns count the updater's rounds again, the height given: the reader reading more often reaches its turn
sooner: `tests/turns.rs`; c1gate the same, the in-process gate with honest updaters reading at different rates); c2
(join or wait's bounds count rounds); c3 (the stall alarm counts rounds); c4 (no alarm for a height that stops); c5 (a
turn counted from this reading, not the block after the previous one: a reader reading less often than once a block
loses the blocks between its readings); c6 (that credit not capped at a block: an updater back after a long gap finds
every draw elapsed); l1 (no `Open` learned from the chain: `tests/copies.rs`; l1gate the in-process gate with copies);
l2 (a learned update whose job is open not marked open before it is remembered: a batch of copies pushes the leading
job's update out); e1 (a light-client header written in an SSZ container as a fixed field: the bytes an `Open` gives
back are not the ones a source served).

Whoever paid last goes last (ADR 0078, 23 December 2026; `tests/turns.rs`): t1 (the updater that finished the last job
opens the next as early as the others); t2 (among those that did not, each wait is drawn, not taken from the instance's
count of jobs: two of several updaters open in one block); t3 (a job's opener waits before each later step again); t4 (a
lone updater lets others go first for good); t5 (a restarted one does not know that it finished the last job).
"""
import os
import signal
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
U = "lez/updater/src/updater.rs"
S = "lez/updater/src/serve.rs"
Q = "lez/updater/src/source.rs"
T = "lez/updater/tests/refusals.rs"
FUTURE = ("let Some(now) = now_ms else {", "let Some(now) = now_ms.filter(|_| false) else {")
KEY = ("                std::cmp::Reverse(p.update.signature_slot),\n"
       "                p.update.sync_aggregate.bits.iter().filter(|b| **b).count(),\n",
       "                p.update.sync_aggregate.bits.iter().filter(|b| **b).count(),\n"
       "                std::cmp::Reverse(p.update.signature_slot),\n")
# The order's first element, an update that can be sent now, made the same for every candidate.
# After a step sent on a state: a whole turn for the next of its kind there.
SENT = ("                    let turn = Turn { fixed: Some(whole), ..Turn::from(self.clock + 1) };\n"
        "                    self.first_due.insert((state_digest(&action.store_seen), action.step), turn);")
OPEN = ("                now.is_none_or(|t| config.slot_start_ms(p.update.signature_slot) <= t),\n",
        "                now.map(|_| true).unwrap_or(true),\n")
MUTANTS = {
    # No refusal of candidates signed in the future, and the key of 0ddb5168 (the most signers before the earliest
    # signature slot).
    "m1": ([(U, *FUTURE), (U, *KEY), (U, *OPEN)], ["--test", "refusals", "a_re_dated"]),
    # The same, with only the more-signers cases re-dated within FUTURE_MARGIN_MS (two and five slots past the clock).
    "m1near": ([(U, *FUTURE), (U, *KEY), (U, *OPEN),
                (T, "    for (case, to, future, payer) in cases {",
                 "    for (case, to, future, payer) in cases.into_iter().filter(|c| !c.2) {")],
               ["--test", "refusals", "a_re_dated_update_with_more_signers"]),
    # The order of 81bbea61: an update whose window has not opened can rank first (an internal review's M1).
    "m1roll": ([(U, *OPEN)], ["--test", "refusals", "within_the_margin_every_round"]),
    # An `Open`'s turn counted by its job, as before an internal review's M1: a new copy each round is a new job.
    "m4": ([(U, "            Step::Open => state_turn(state),\n", "            Step::Open => chosen.jid,\n")],
           ["--test", "redating", "started_slots_an_adopting"]),
    # A step of a job this updater does not carry counted by the job, as before a later review's M1: a new copy the
    # source opened itself each round restarts the count.
    "m6": ([(U, "            _ => state_turn(state),\n", "            _ => chosen.jid,\n")],
           ["--test", "redating", "opener_"]),
    # No new turn after a step sent on a state: once the first turn has passed, an `Open` each round.
    "m4reset": ([(U, SENT, "                    let _ = (whole, state_digest(&action.store_seen));")],
                ["--test", "redating", "finish_own_jobs_off"]),
    # A fresh turn after a step sent on a state, its wait drawn from each round's job, as before a later review's L2.
    "m7": ([(U, SENT, "                    self.first_due.remove(&(state_digest(&action.store_seen), action.step));\n"
                      "                    let _ = whole;")],
           ["--test", "redating", "newest_only"]),
    "j1": ([(U, "        if wait == 0 {\n            return Ok(None);\n        }\n        if job.is_some() {",
             "        if wait == 0 || wait > 0 {\n            return Ok(None);\n        }\n        if job.is_some() {")],
           ["--test", "join_wait"]),
    "j1gate": ([(U, "        if wait == 0 {\n            return Ok(None);\n        }\n        if job.is_some() {",
                 "        if wait == 0 || wait > 0 {\n            return Ok(None);\n        }\n        if job.is_some() {")],
               ["--test", "recorded", "gate_overlapping_updates_join_or_wait"]),
    "j2": ([(U, "pub fn leads(a: &(u32, Rank, Root), b: &(u32, Rank, Root)) -> bool {\n    a > b",
             "pub fn leads(a: &(u32, Rank, Root), b: &(u32, Rank, Root)) -> bool {\n    (a.0, Reverse(a.1), a.2) > (b.0, Reverse(b.1), b.2)")],
           ["--test", "join_wait"]),
    "j3": ([(U, "            if still >= wait {", "            if still >= u64::MAX {")],
           ["--test", "join_wait", "a_stalled_job"]),
    "j4": ([(U, "        if round.saturating_sub(started.0) >= cap {", "        if round.saturating_sub(started.0) >= u64::MAX {")],
           ["--test", "join_wait", "a_new_job_each_round"]),
    "j5": ([(U, "self.own_moves.get(&k.jid) == Some(&steps) {", "self.own_moves.get(&k.jid) == Some(&u32::MAX) {")],
           ["--test", "recorded", "own_job_is_finished_when_the_source_moves_on"]),
    "j6": ([(U, "        if self.learned == self.round {\n            return;\n        }",
             "        if self.learned == self.round || self.round > 0 {\n            return;\n        }")],
           ["--test", "join_wait", "a_carrier_"]),
    "j7": ([(U, "                && k.lands == own_lands\n", "                && k.lands != own_lands\n")],
           ["--test", "join_wait", "a_copy_of_the_chosen_update"]),
    "j8": ([(U, "        match self.join_or_wait(ledger, &chosen, job.as_ref(), step, state, store)? {",
             "        match if job.is_none() { self.join_or_wait(ledger, &chosen, job.as_ref(), step, state, store)? } else { None } {")],
           ["--test", "join_wait"]),
    "j9": ([(U, "                Err(e) if format!(\"{e:#}\").contains(\"disagree\") => out.push((k, None)),",
             "                Err(e) if format!(\"{e:#}\").contains(\"disagree\") => {}")],
           ["--test", "join_wait", "an_unreadable_job"]),
    "j10": ([(U, "                self.first_due.insert((since, step), Turn::from(self.clock));", "                let _ = since;")],
            ["--test", "join_wait", "updaters_released_together"]),
    "j11": ([(U, "            let e = most.entry(k.lands).or_default();", "            let e = most.entry((false, k.jid)).or_default();"),
             (U, "            let still = round.saturating_sub(self.rivals.1.get(&k.lands).map_or(round, |e| e.1));",
              "            let still = round.saturating_sub(self.rivals.1.get(&(false, k.jid)).map_or(round, |e| e.1));")],
            ["--test", "join_wait", "new_copies_of_one_update"]),
    "j12": ([(U, "                if join.as_ref().is_none_or(|j| leads(&me, &(j.1, j.0.rank, j.0.jid))) {",
              "                if join.as_ref().is_none_or(|j| !leads(&me, &(j.1, j.0.rank, j.0.jid))) {")],
            ["--test", "join_wait", "of_two_copies_open"]),
    "j13": ([(U, "            self.passed.clear();\n            self.wait_start = None;", "            self.passed.clear();")],
            ["--test", "join_wait", "a_new_job_each_round"]),
    "j14": ([(U, "                if self.passed.insert(k.jid) {\n                    self.metrics.stalled_jobs_passed += 1;",
              "                if self.passed.insert(k.jid) {\n                    self.in_wait = true;\n                    self.metrics.stalled_jobs_passed += 1;")],
            ["--test", "join_wait", "new_jobs_of_a_stalled_kind"]),
    "c1": ([(U, "            (Some(h), true) => {\n                if h < self.clock {",
             "            (Some(_h), true) => {\n                let h = self.round;\n                if h < self.clock {")],
           ["--test", "turns", "a_turn_comes_at_a_height"]),
    "c1gate": ([(U, "            (Some(h), true) => {\n                if h < self.clock {",
                 "            (Some(_h), true) => {\n                let h = self.round;\n                if h < self.clock {")],
               ["--test", "recorded", "gate_poll_speeds_share_the_cost"]),
    "c2": ([(U, "        let round = self.clock;\n        let unit = self.clock_unit();",
             "        let round = self.round;\n        let unit = self.clock_unit();")],
           ["--test", "turns", "a_stalled_job_is_passed_after_join_wait_blocks"]),
    "c3": ([(U, "        let still = self.metrics.turn_clock.saturating_sub(self.metrics.progress_clock);",
             "        let still = self.round.saturating_sub(self.metrics.progress_round);")],
           ["--test", "turns", "the_stall_alarm_counts_blocks"]),
    "c4": ([(U, "            if self.metrics.turn_clock_height { self.round.saturating_sub(self.clock_moved_round) } else { 0 };",
             "            if false { self.round.saturating_sub(self.clock_moved_round) } else { 0 };")],
           ["--test", "turns", "the_stall_alarm_counts_blocks"]),
    "c5": ([(U, "        self.prev_clock.map_or(self.clock, |p| p.saturating_add(1).max(self.clock.saturating_sub(1)).min(self.clock))",
             "        self.prev_clock.map_or(self.clock, |_| self.clock)")],
           ["--test", "recorded", "gate_poll_speeds_share_the_cost"]),
    "l1": ([(U, "        self.learn_from_chain(ledger, store);\n        let mut wanted",
             "        let mut wanted")],
           ["--test", "copies"]),
    "l1gate": ([(U, "        self.learn_from_chain(ledger, store);\n        let mut wanted",
                 "        let mut wanted")],
               ["--test", "recorded", "gate_copies_join_or_wait"]),
    "l2": ([(U, "        if !matches!(self.job_on_chain(ledger, &p.jid), Ok(None)) {\n            self.open_digests.insert(digest);",
             "        if false {\n            self.open_digests.insert(digest);")],
           ["--test", "copies", "a_batch_of_copies"]),
    "c6": ([(U, "        self.prev_clock.map_or(self.clock, |p| p.saturating_add(1).max(self.clock.saturating_sub(1)).min(self.clock))",
             "        self.prev_clock.map_or(self.clock, |p| p.saturating_add(1).min(self.clock))")],
           ["--test", "turns", "an_updater_back_after_a_long_gap"]),
    "e1": ([("lez/advance/src/lib.rs", "    matches!(layout, LcFork::Capella | LcFork::Deneb | LcFork::Electra)",
             "    matches!(layout, LcFork::Capella | LcFork::Deneb)")],
           ["--test", "copies", "an_open_gives_back"]),
    "t1": ([(U, "Some((count, row)) if count == applied && row < ALONE_AFTER => Place::Second,",
             "Some((count, row)) if count == applied && row < ALONE_AFTER => Place::First(None),")],
           ["--test", "turns", "two_updaters_carry"]),
    "t2": ([(U, "(None, Place::First(Some(n))) if n < part =>", "(None, Place::First(Some(n))) if n < part && n > part =>")],
           ["--test", "turns", "updaters_that_have_each_finished"]),
    "t3": ([(U, "if self.own_moves.get(jid) == Some(&steps_applied(job)) => Place::Now,",
             "if self.own_moves.get(jid) == Some(&steps_applied(job)) => Place::Any,")],
           ["--test", "turns", "a_job_its_opener_leaves"]),
    "t4": ([(U, "Some((count, row)) if count == applied && row < ALONE_AFTER =>", "Some((count, row)) if count == applied && row < u32::MAX =>")],
           ["--test", "turns", "a_lone_updater"]),
    "t5": ([(U, "        if let Ok(text) = fs::read_to_string(dir.join(\"last-job.txt\")) {",
             "        if let Ok(text) = fs::read_to_string(dir.join(\"no-last-job.txt\")) {")],
           ["--test", "turns", "a_lone_updater"]),
    "u2": ([(U, "self.ensure_committees(&store)?;",
             "if let Err(e) = self.ensure_committees(&store) {\n            return Ok(Plan::Stuck(format!(\"{e:#}\")));\n        }")],
           ["--test", "health", "committees_no_source_serves"]),
    "u3": ([(U, "fn judge_unread(&mut self, ledger: &dyn Ledger) {",
             "fn judge_unread(&mut self, ledger: &dyn Ledger) {\n        if ledger.now_ms() != Some(u64::MAX) {\n            return;\n        }")],
           ["--test", "refusals", "a_refusal_with_the_chain_unreadable"]),
    "u5": ([(U, "self.held.retain(|_, h| h.retry_at.is_none() || h.round + HOLD_ROUNDS > round);",
             "self.held.retain(|_, h| h.round + HOLD_ROUNDS > round);"),
            (U, 'fs::read_to_string(dir.join("held.tsv"))', 'fs::read_to_string(dir.join("held.tsv.none"))')],
           ["--test", "refusals", "a_hold_for_good"]),
    "u4f": ([(S, ".filter(|ip| !ip.is_loopback()).map(host);", ".filter(|ip| !ip.is_loopback());")],
            ["--lib", "ipv6_clients"]),
    # A reader that takes the answer whole and then refuses it: the reader's bound and curl's both removed.
    "u6": ([(Q, ".take(max as u64 + 1).read_to_end(&mut body)", ".read_to_end(&mut body)"),
            (Q, '.args(["--max-time", &timeout_secs.max(1).to_string(), "--max-filesize", &max.to_string()])',
             '.args(["--max-time", &timeout_secs.max(1).to_string()])')],
           ["--test", "bounds", "huge_answers"]),
}


def check() -> int:
    bad = 0
    for name, (edits, _) in MUTANTS.items():
        texts = {}
        for path, old, new in edits:
            p = os.path.join(ROOT, path)
            t = texts.setdefault(p, open(p, encoding="utf-8").read())
            if t.count(old) != 1:
                bad += 1
                print(f"{name}: {old[:60]!r} found {t.count(old)} times in {path}")
            texts[p] = t.replace(old, new, 1)
    print(f"{len(MUTANTS) - bad if not bad else 'not all'} of {len(MUTANTS)} mutants apply")
    return 1 if bad else 0


def cargo_test(args: list) -> list:
    """The command a mutant runs (from `lez/`)."""
    return ["cargo", "test", "-p", "ferrata-updater", "--features", "harness", "--locked", *args, "--", "--nocapture",
            "--test-threads", "4"]


def stopped(signum, _frame):
    """SIGTERM and SIGHUP end the run as Ctrl-C does: by an exception, so that `finally` puts the sources back (their
    default action ends the process at once, the sources left mutated, as an internal review found). Further signals are
    ignored from here, so that none stops the restoring half way."""
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.SIG_IGN)
    raise SystemExit(128 + signum)


def main() -> int:
    if sys.argv[1:] == ["--check"]:
        return check()
    if len(sys.argv) < 2 or sys.argv[1] not in MUTANTS:
        print(__doc__ + "\nNAME: " + ", ".join(MUTANTS), file=sys.stderr)
        return 2
    edits, default = MUTANTS[sys.argv[1]]
    args = sys.argv[2:] or default
    originals = {}
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stopped)
    try:
        for path, old, new in edits:
            p = os.path.join(ROOT, path)
            originals.setdefault(p, open(p, encoding="utf-8").read())
            current = open(p, encoding="utf-8").read()
            if current.count(old) != 1:
                print(f"{sys.argv[1]}: {old[:60]!r} found {current.count(old)} times in {path}", file=sys.stderr)
                return 2
            with open(p, "w", encoding="utf-8") as f:
                f.write(current.replace(old, new))
        cmd = cargo_test(args)
        print(f"mutant {sys.argv[1]}: {' '.join(cmd)}", flush=True)
        # cargo in a session (and process group) of its own: on an exception (Ctrl-C, or a signal above) the group is
        # killed, the test processes cargo started with it, before the sources are put back (killing cargo alone left
        # a test binary running on with the mutated build, as an internal review found).
        proc = subprocess.Popen(cmd, cwd=os.path.join(ROOT, "lez"), start_new_session=True)
        try:
            return proc.wait()
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise
    except KeyboardInterrupt:
        return 128 + signal.SIGINT
    finally:
        # A second signal must not stop the restoring half way.
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)
        for p, text in originals.items():
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)


if __name__ == "__main__":
    sys.exit(main())
