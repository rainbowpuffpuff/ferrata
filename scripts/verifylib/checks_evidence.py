"""The figures EVIDENCE rows 271-274 and the rows citing them state, held to the values the checks behind them
recompute (offline).

`run-record` holds lez/updater/results/public-network-run/summary.json to the transaction list and chain.json;
`seals-v3.0` and `seals-v3.1` verify every recorded seal; `rc3-roundtrip-record` runs CI's check stage on the rc3
round trip's steps; the registry is verify.py's own. This check closes the last link: what docs/EVIDENCE.md rows
271-274, RFP-021 S.1, RFP-022 S.1, R.10 and R.11 and docs/VERIFY.md say about them, figure by figure.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys

from .core import REGISTRY, check, fail_if

EVIDENCE_DOC = "docs/EVIDENCE.md"
STATUS_DOC = "docs/requirements-status.md"
VERIFY_DOC = "docs/VERIFY.md"
RUN_SUMMARY = "lez/updater/results/public-network-run/summary.json"
RUN_INSTANCE = "3pQmc7V8CuUZNmYeqUYTrnc1NgExoQvHw5VfKzpkaVFH"  # the Sepolia instance the network's updater keeps
RT_STEPS = "e2e/runs/rc3-roundtrip-1/run/steps.tsv"


def _evidence_row(text: str, n: int) -> str | None:
    return next((line for line in text.splitlines() if line.startswith(f"| {n} | ")), None)


def _status_row(text: str, rfp: str, rid: str) -> str | None:
    current = None
    for line in text.splitlines():
        if line.startswith("## RFP-02"):
            current = line[3:10]
        elif current == rfp and line.startswith(f"| {rid} | "):
            return line
    return None


def _duration(seconds: float) -> str:
    """As the documents write a duration under an hour: "6 min 20 s", "20 min 40 s"."""
    s = int(round(seconds))
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def _states(problems: list, where: str, line: str | None, fragments) -> None:
    """Each fragment in the line as a whole figure: no digit, comma or point just before it, nor a digit, a thousands
    group or a decimal part just after it when it ends with a digit (so "672 updates" is not found in "1672 updates",
    "0 over" not in "10 over", "25" not in "25,776", "25,776" not in "25,776.5"; a sentence's full stop is fine)."""
    if line is None:
        problems.append(f"{where}: not found")
        return
    for fragment in fragments:
        pattern = r"(?<![\d,.])" + re.escape(fragment) + (r"(?!\d|[.,]\d)" if fragment[-1:].isdigit() else "")
        if not re.search(pattern, line):
            problems.append(f"{where}: does not state {fragment!r}")


@check(id="evidence-rows-integ", family="docs", mode="offline", evidence=(271, 272, 273, 274),
       title="EVIDENCE rows 271-274 and the rows citing them: every figure as the checks behind them recompute it",
       what="the offline figures of EVIDENCE rows 271 (the unattended run: those summary.json holds; the chain-read "
            "ones, 670 of 670 headers canonical and the counter on chain, are run-record-beacon's and "
            "run-record-counters'), 272 (verify.py's registry and coverage), 273 (the seals verified locally and those "
            "not verifiable here; the online package count is basecamp-packages-online's) and 274 (CI's round trip on "
            "rc3), of RFP-021 S.1, RFP-022 S.1, R.10 and R.11 (with check-row-tests.py's CI counts), and "
            "docs/VERIFY.md's counts of named tests",
       against="the run record's summary.json (which run-record holds to the chain data), the recorded seals the seal "
               "checks verify, the rc3 round trip's steps.tsv (which rc3-roundtrip-record checks with CI's check stage), "
               "and the registry and --coverage of this verify.py",
       inputs=(EVIDENCE_DOC, STATUS_DOC, VERIFY_DOC, RUN_SUMMARY, RT_STEPS, "scripts/verify-mainnet-risc0.py",
               "docs/port-v0.4.0/privacy-real-v0.4.0", "e2e/runs", "vault/test", "bridge/artifacts", "lez/results", "checkpoint/artifacts", "bench/report",
               "checkpoint/realblocks", "checkpoint/attestor/runs", "scripts/ci/row-tests.toml",
               "scripts/ci/check-row-tests.py"))
def evidence_rows_integ(ctx):
    from . import catalog, checks_seals  # imported here: catalog imports this module
    problems, lines = [], []
    evidence = ctx.path(EVIDENCE_DOC).read_text(encoding="utf-8")
    status = ctx.path(STATUS_DOC).read_text(encoding="utf-8")

    # Row 271 and the S.1 rows: the run record's summary
    summary = json.loads(ctx.path(RUN_SUMMARY).read_text(encoding="utf-8"))
    run = summary["instances"][RUN_INSTANCE]
    updates = run["updates_applied"]
    intervals = run["intervals"]
    adoptions = run["committee_adoptions"]
    periods = [a["period"] for a in adoptions]
    days = sorted(run["updates_per_utc_day"].items())
    full_days = {n for _, n in days[1:-1]}  # the first and the last day are partial
    pauses = [_duration(g["seconds"]) for g in summary["chain"]["block_gaps_over_60s"]]
    as_of = summary["as_of"]["block"]
    longest = _duration(intervals["longest"]["seconds"])
    _states(problems, "EVIDENCE row 271", _evidence_row(evidence, 271), (
        f"as of LEZ block {as_of:,}", f"{updates} updates applied, every one by the updater's account",
        f"median interval {_duration(intervals['median_s'])}", f"longest {longest}",
        f"{len(intervals['over_1h'])} over 1 h",
        f"{len(adoptions)} committee adoptions (periods {periods[0]}–{periods[-1]})",
        f"{len(run['period_crossings'])} period crossings", f"{len(run['refused'])} refusals",
        f"participation {run['participants']['min']}–{run['participants']['max']} of 512",
        f"three pauses of block production over 60 s ({', '.join(pauses)})" if len(pauses) == 3 else "pauses: not 3",
        *((f"{full_days.pop()} updates on each full UTC day",) if len(full_days) == 1 else ("full days differ",))))
    first, last = run["first_update"], run["last_update"]
    lag = run["lag_behind_finality_s"]
    open_now = [j for j in run["jobs_opened_not_finished"] if j.get("open_at_as_of")]
    _states(problems, "EVIDENCE row 271", _evidence_row(evidence, 271), (
        f"from block {first['block']:,} (", f"to block {last['block']:,} (",
        f"each update's LEZ block {_duration(lag['min'])} to", f"(median {_duration(lag['median'])})",
        f"{len(open_now)} open at the as-of block",
        f"the instance's counter {updates + 1} = 1 + {updates}"))
    none_over = "none over 1 h" if not intervals["over_1h"] else "over 1 h: some"
    _states(problems, "RFP-021 S.1", _status_row(status, "RFP-021", "S.1"), (
        f"{updates} updates to LEZ block {as_of:,}", f"the longest interval {longest}", none_over,
        f"{len(adoptions)} committee adoptions, {len(run['refused'])} refusals", "(row 271)"))
    _states(problems, "RFP-022 S.1", _status_row(status, "RFP-022", "S.1"), (
        f"{updates} updates to 26 Nov 2026", "none more than 1 h apart" if not intervals["over_1h"] else "-",
        "(row 271)"))
    lines.append(f"row 271, RFP-021 S.1, RFP-022 S.1: {updates} updates, median {_duration(intervals['median_s'])}, "
                 f"longest {longest}, {len(adoptions)} adoptions, {len(run['refused'])} refusals, as of block {as_of:,} "
                 f"({RUN_SUMMARY})")

    # Row 273 and the rows citing it: the recorded seals the seal checks verify
    counts, unverifiable = {}, {}
    for release in ("3.0.0", "3.1.0"):
        # counted as _seal_check counts what it verifies: one entry per (seal, image id, journal), and for 3.1.0 the
        # live round trip's proofs the catalog does not already hold
        entries, nojournal, unmapped = checks_seals.recorded_seals(ctx.root, release)
        if release == "3.1.0":
            live = checks_seals._extra_proofs(ctx.root)
            seen = {e["seal"] for e in entries}
            entries = entries + [e for e in live if e["seal"] not in seen]
            unmapped = {k: v for k, v in unmapped.items() if bytes.fromhex(k) not in {e["seal"] for e in live}}
        counts[release] = len(entries)
        unverifiable[release] = len(nojournal) + len(unmapped)
    _states(problems, "EVIDENCE row 273", _evidence_row(evidence, 273), (
        f"{counts['3.0.0']} of {counts['3.0.0']} seals of 3.0.0 and {counts['3.1.0']} of {counts['3.1.0']} of 3.1.0",
        f"{unverifiable['3.0.0']} more of 3.0.0 and {unverifiable['3.1.0']} of 3.1.0 are recorded without a journal"))
    for rid in ("F.7", "R.10"):
        row = _status_row(status, "RFP-022", rid)
        if row is None or "273" not in row.rsplit(" | ", 1)[-1]:
            problems.append(f"RFP-022 {rid}: its Evidence cell does not cite row 273")
    lines.append(f"row 273: {counts['3.0.0']} seals of 3.0.0 and {counts['3.1.0']} of 3.1.0 recorded with their image "
                 "ids and journals (seals-v3.0 and seals-v3.1 verify each)")

    # Row 274 and R.10: the rc3 round trip's steps
    steps = list(csv.reader(io.StringIO(ctx.path(RT_STEPS).read_text(encoding="utf-8")), delimiter="\t"))
    ok = sum(1 for row in steps if len(row) > 1 and row[1] == "ok")
    _states(problems, "EVIDENCE row 274", _evidence_row(evidence, 274), (f"{ok} of {len(steps)} steps ok",))
    _states(problems, "RFP-022 R.10", _status_row(status, "RFP-022", "R.10"), (f"{ok} of {len(steps)} steps (row 274",))
    lines.append(f"row 274, RFP-022 R.10: {ok} of {len(steps)} steps ok ({RT_STEPS})")

    # Row 272, R.11 and VERIFY.md: the registry and its coverage
    rows = catalog.load(ctx.root)  # every check registered once; the requirement rows of ctx.root
    cov = catalog.coverage(ctx.root, rows)
    checks = list(REGISTRY.values())
    quick = sum(1 for c in checks if c.mode == "offline" and c.tier == "quick")
    online = sum(1 for c in checks if c.mode == "online")
    tests = [c for c in checks if c.family == "test"]
    by_hand = sum(1 for c in tests if c.title.endswith("[by hand]"))
    no_ci = sum(1 for c in tests if "(not in CI:" in c.title)
    hard = [v for v in cov.values() if not v["soft"]]
    with_check = sum(1 for v in hard if v["quick_offline"] or v["online"] or v["tests"])
    shown = {rfp: [v for v in hard if v["rfp"] == rfp and v["status"] == "shown"] for rfp in ("RFP-021", "RFP-022")}
    a, b = shown["RFP-021"], shown["RFP-022"]
    _states(problems, "EVIDENCE row 272", _evidence_row(evidence, 272), (
        f"{len(checks)} checks: {quick} quick offline, {online} online (read-only), {len(tests)} named tests",
        f"({by_hand} of them recipes it lists and never runs", f"{no_ci} run on no CI job",
        f"at least one check ({with_check} of {len(hard)})",
        f"RFP-021 {sum(bool(v['quick_offline']) for v in a)} of {len(a)} have a quick offline check and "
        f"{sum(bool(v['online']) for v in a)} an online one",
        f"RFP-022 {sum(bool(v['quick_offline']) for v in b)} of {len(b)} and {sum(bool(v['online']) for v in b)};"))
    _states(problems, "RFP-022 R.11", _status_row(status, "RFP-022", "R.11"), (
        f"(`--coverage`: {with_check} of {len(hard)})", "(row 272)"))
    # check-row-tests.py reads git and walks the tree; a tamper test's copy (symlinks, no git: ctx.git_dir names the
    # checkout it mirrors) runs it in that checkout. The figures it gives come from the tree, not from the documents
    # those tests alter; verify.py and CI run it on the tree itself.
    where = getattr(ctx, "git_dir", None) or ctx.root
    out = subprocess.run([sys.executable, "-I", "scripts/ci/check-row-tests.py"], cwd=where, capture_output=True,
                         text=True, timeout=300).stdout
    in_ci = {m[0]: (int(m[1]), int(m[2])) for m in re.findall(r"(RFP-02[12]): (\d+) hard rows; (\d+) with a test CI runs",
                                                              out)}
    if set(in_ci) != {"RFP-021", "RFP-022"}:
        problems.append(f"scripts/ci/check-row-tests.py: no count of the rows with a test CI runs ({out[-200:]!r})")
    else:
        (h21, c21), (h22, c22) = in_ci["RFP-021"], in_ci["RFP-022"]
        _states(problems, "RFP-022 R.11", _status_row(status, "RFP-022", "R.11"), (
            f"{c22} of the {h22} run in CI ({c21} of {h21} RFP-021 rows have a test CI runs)",))
    verify_doc = ctx.path(VERIFY_DOC).read_text(encoding="utf-8")
    _states(problems, VERIFY_DOC, verify_doc, (f"{no_ci} run only on a", f"{by_hand} are recipes"))
    lines.append(f"row 272, RFP-022 R.11, {VERIFY_DOC}: {len(checks)} checks ({quick} quick offline, {online} online, "
                 f"{len(tests)} named tests, {by_hand} recipes, {no_ci} not in CI); {with_check} of {len(hard)} hard rows "
                 "with a check")
    fail_if(problems, "EVIDENCE rows 271-274 and the rows citing them")
    return lines


# ---- EVIDENCE rows 275-281: the gate runs at A3's size, F.13 under ADR 0046, F.7's ERC-20 and rotation runs, and the
# tools' B1 layout; with RFP-021 R.9, R.10 and RFP-022 F.7, F.13, which cite them ---------------------------------------

GATE_100 = "lez/results/perf-gate-sequencer-100.md"
GATE_JOIN = "lez/results/perf-gate-sequencer-join.md"
GATE_OVERLAP = "lez/updater/results/before-adr-0078/gate-overlap.txt"
GATE_V041 = "lez/results/perf-gate-sequencer-v041.md"
GATE_OVERLAP_NOW, GATE_COPIES_NOW = "lez/updater/results/gate-overlap.txt", "lez/updater/results/gate-copies.txt"
F13_FEES, F13_FEES_B1 = "e2e/both-halves/results/f13/fees.md", "e2e/both-halves/results/fees.md"
F13_RT_STEPS, F13_PROOFS = "e2e/runs/f13-roundtrip-1/run/steps.tsv", "lez/results/f13/prove-bridge.md"
# The F.13 row states ADR 0048's records (this tree's program); rows 277-278 keep ADR 0046's.
F13L_FEES, F13L_RT_STEPS = "e2e/both-halves/results/f13-lez/fees.md", "e2e/runs/f13-lezfee-1/run/steps.tsv"
F13L_PROOFS = "lez/results/f13/prove-bridge-lezfee.md"
F7_ERC20, F7_ROTATION = "e2e/runs/zone-bridge-rc3-erc20", "e2e/runs/zone-bridge-rc3-rotation"


def _gate_runs(text: str) -> dict:
    """Each run of a gate record (the generator's sections, which test_perf_records.py holds to the raw journals): A3's
    ratio, honest-1's share, the abandoned jobs, all gas over the completed jobs' and the latency median."""
    runs = {}
    for name, body in re.findall(r"^## Run `(gate-g\d+)`\n(.*?)(?=^## Run `|\Z)", text, re.S | re.M):
        grab = lambda pattern: (re.search(pattern, body) or [None, None])[1]
        runs[name] = {"ratio": grab(r"\*\*R\.9:\*\* the honest daemons' execution gas on refused steps / on applied "
                                    r"steps = [\d,]+ / [\d,]+ = \*\*([\d.]+)\*\*"),
                      "share": grab(r"\*\*R\.10:\*\* honest-1's share of the honest daemons' fees = \*\*([\d.]+)\*\*"),
                      "abandoned": grab(r"completed, \*\*(\d+) abandoned\*\*"),
                      "completed": grab(r"Jobs: \d+ with an applied step, (\d+) completed"),
                      "all": grab(r"the updates cost \*\*([\d.]+)\*\* times"),
                      "latency": grab(r"revealed finality updates covered \([^)]*\): median \*\*(\d+) s\*\*"),
                      "covered": grab(r"(\d+ of \d+) revealed finality updates covered")}
    return runs


def _gate_v041(text: str) -> list:
    """The header's table of the LEZ v0.4.1 gate record, a setting a row, each figure before and after ADR 0078
    (test_perf_records.py holds the table to the runs' journals)."""
    rows = []
    for line in text.splitlines():
        c = [x.strip() for x in line.strip("|").split("|")]
        if line.startswith("| ") and len(c) == 8 and re.fullmatch(r"v041-\d+, v041-\d+", c[1]):
            both = lambda x: tuple(x.split(" → "))
            rows.append({"setting": c[0], "r9": both(c[2]), "share": both(c[3]), "latency": tuple(x.split(" / ")[0] for x in both(c[4])),
                         "all": both(c[5]), "abandoned": both(c[6]), "again": both(c[7])})
    return rows


def _overlap(text: str) -> dict:
    """gate-overlap.txt: each gate's honest gas besides the completed jobs' over theirs, by its join-or-wait setting."""
    out = {}
    for block in text.split("\n\n"):
        setting = re.search(r"honest join_wait_rounds\t([^\t\n]+)(?:\t([^\n]+))?", block)
        besides = re.search(r"besides the completed jobs' / the completed jobs'\t([\d.]+)", block)
        if setting and besides:
            key = setting[1] + (f" ({setting[2]})" if setting[2] else "")
            if key in out:
                raise ValueError(f"{GATE_OVERLAP}: two gates named {key}")
            out[key] = float(besides[1])
    return out


def _span(values: list, unit: str = "") -> str:
    lo, hi = min(values), max(values)
    return f"{lo}{unit}" if lo == hi else f"{lo}–{hi}{unit}"


@check(id="evidence-rows-final", family="docs", mode="offline", evidence=(275, 276, 277, 278, 279, 280, 281, 361),
       rows=("RFP-021 R.9", "RFP-021 R.10", "RFP-022 F.7", "RFP-022 F.13"),
       title="EVIDENCE rows 275-281, 361 and RFP-021 R.9, R.10, RFP-022 F.7, F.13: the figures listed below, as the records give them",
       what="the gate runs' A3 ratios, fee shares, abandoned jobs, gas over the completed jobs' and latency medians "
            "(rows 275, 276; on LEZ v0.4.1, before and after ADR 0078, row 361, R.9, R.10), the in-process overlap "
            "and copies gates (row 276, R.9), F.13's anonymity sets, round "
            "trip steps and proving times (rows 277, 278; F.13), F.7's ERC-20 payments, rotation threshold, replays "
            "refused and proving times (rows 279, 280; F.7), and the tests row 281 names. LIMIT (review r2 M-C1): only "
            "these; the rows' other figures (e.g. steps applied and refused per run, abandoned jobs' gas, the F.13 "
            "round trip's gas, bytes and wei, the F.7 runs' blocks, cycles and amounts, row 281's range and binary "
            "sha256) are held by no check of these documents: the f7-*, f13-* and perf-records checks hold the runs' "
            "own records, not these rows",
       against="the gate records' generated sections (test_perf_records.py holds them to the runs' journals), "
               "gate-overlap.txt and gate-copies.txt (CI's recorded.rs), the F.13 both-halves tables and round trip steps, the real-proof "
               "record, the F.7 runs' vault checks and checkpoint attestor records (f7-* re-derive them), and the test "
               "sources",
       inputs=(EVIDENCE_DOC, STATUS_DOC, GATE_100, GATE_JOIN, GATE_OVERLAP, GATE_V041, GATE_OVERLAP_NOW, GATE_COPIES_NOW, F13_FEES, F13_FEES_B1, F13_RT_STEPS,
               F13_PROOFS, F13L_FEES, F13L_RT_STEPS, F13L_PROOFS, f"{F7_ERC20}/vault-checks.json", f"{F7_ROTATION}/checkpoint/attestor.json",
               f"{F7_ROTATION}/vault-checks.json", f"{F7_ERC20}/prover/done", f"{F7_ROTATION}/prover/done",
               "cli/wallet/src/deployed.rs", "cli/src/lez.rs", "e2e/runs/rc3-roundtrip-b1/run/steps.tsv",
               "modules/ferrata_bridge_module/rust-lib/calls/tests/network_session.rs"))
def evidence_rows_final(ctx):
    problems, lines = [], []
    evidence = ctx.path(EVIDENCE_DOC).read_text(encoding="utf-8")
    status = ctx.path(STATUS_DOC).read_text(encoding="utf-8")
    read = lambda rel: ctx.path(rel).read_text(encoding="utf-8")

    # Rows 275, 276; R.9, R.10: the gate runs
    before, after = _gate_runs(read(GATE_100)), _gate_runs(read(GATE_JOIN))
    names_before, names_after = ["gate-g6", "gate-g7"], ["gate-g8", "gate-g9", "gate-g10", "gate-g11"]
    if sorted(before) != names_before or sorted(after, key=lambda n: int(n[6:])) != names_after or any(
            None in r.values() for r in [*before.values(), *after.values()]):
        problems.append(f"the gate records' runs did not parse: {before} {after}")
    else:
        b, a = [before[n] for n in names_before], [after[n] for n in names_after]
        f = lambda runs, key, sep=" / ": sep.join(r[key] for r in runs)
        _states(problems, "EVIDENCE row 275", _evidence_row(evidence, 275), (
            f"A3's ratio honest refused / applied {f(b, 'ratio')}", f"honest-1's fee share {f(b, 'share')}",
            f"latency median {f(b, 'latency')} s", f"all gas {f(b, 'all')} times the completed jobs'",
            *(f"{r['covered']} finality updates covered" for r in b[:1])))
        _states(problems, "EVIDENCE row 275", _evidence_row(evidence, 275),
                (f"jobs completed / abandoned {b[0]['completed']} / {b[0]['abandoned']} and {b[1]['completed']} / "
                 f"{b[1]['abandoned']}",))
        _states(problems, "EVIDENCE row 276", _evidence_row(evidence, 276), (
            f"jobs abandoned {f(a, 'abandoned')}", f"all gas {f(a, 'all')} times the completed jobs'",
            f"A3's ratio {f(a, 'ratio')}", f"honest-1's share {f(a, 'share')}", f"latency median {f(a, 'latency')} s"))
        overlap = _overlap(read(GATE_OVERLAP))
        with_policy, without, alone = overlap.get("None"), overlap.get("Some(0)"), overlap.get("None (honest-1 alone)")
        if with_policy is None or without is None or alone != 0:
            problems.append(f"{GATE_OVERLAP}: no gate with and without join or wait ({overlap})")
        else:
            pct = lambda v: f"{100 * v:.1f}%"
            _states(problems, "EVIDENCE row 276", _evidence_row(evidence, 276),
                    (f"{pct(with_policy)} with the policy, {pct(without)} without",))
        if sum(int(r["abandoned"]) for r in a) != 1:
            problems.append("EVIDENCE row 276: more than one job abandoned in its four runs")
        lines.append(f"rows 275-276: A3's ratio {f(b + a, 'ratio')}, honest-1's share {f(b + a, 'share')}, abandoned "
                     f"{f(b + a, 'abandoned')} ({GATE_100}, {GATE_JOIN}, {GATE_OVERLAP})")

    # Row 361; R.9, R.10: the runs on LEZ v0.4.1, before and after ADR 0078
    runs = _gate_v041(read(GATE_V041))
    if len(runs) != 7 or any(len(r[k]) != 2 for r in runs for k in r if k != "setting") or "adversary" not in runs[6]["setting"]:
        problems.append(f"{GATE_V041}: the header's table did not parse: {runs}")
    else:
        six, was, now = runs[:6], 0, 1
        f = lambda key, i: " / ".join(r[key][i] for r in six)
        span = lambda key, i: _span([r[key][i] for r in six])
        jobs = lambda i: tuple(sum(int(r["again"][i].split(" of ")[j]) for r in six) for j in (0, 1))
        lost = lambda i: sum(int(r["abandoned"][i]) for r in six)
        secs = lambda i: _span([int(r["latency"][i]) for r in six]) + " s"
        again, was_again = "{} of {}".format(*jobs(now)), "{} of {}".format(*jobs(was))
        rc1 = re.search(r"the build of ADR 0049 took (\d+) to (\d+) s in the median", " ".join(read(GATE_V041).split("\n## Run", 1)[0].split()))
        rc1 = f"{rc1.group(1)}–{rc1.group(2)} s" if rc1 else "?"  # LEZ v0.4.0-rc1: no pauses there
        _states(problems, "EVIDENCE row 361", _evidence_row(evidence, 361), (
            f"honest refused / applied gas {f('r9', now)}", f"honest-1's share of the fees {f('share', now)}",
            f"{again} jobs finished by the daemon that finished the one before", f"{lost(now)} jobs abandoned",
            f"all gas {span('all', now)} times the completed jobs'", f"Before it: {f('r9', was)}; {f('share', was)}",
            f"; {was_again}; {lost(was)} abandoned; {span('all', was)}; {secs(was)}", f"without pauses: {rc1})",
            f"latency median less the chain's pauses {secs(now)}.", f"{runs[6]['r9'][was]} before and {runs[6]['r9'][now]} after"))
        word = {0: "no jobs", 1: "one job", 2: "two jobs", 3: "three jobs"}.get(lost(now), f"{lost(now)} jobs")
        _states(problems, "RFP-021 R.9", _status_row(status, "RFP-021", "R.9"), (
            f"honest refused gas / applied gas {span('r9', now)}", f"{word} abandoned, all gas {span('all', now)} times",
            f"the same settings: {span('r9', was)}, {lost(was)} abandoned, {span('all', was)} times", f"to {runs[6]['r9'][now]}, past", "361"))
        # the gates with join or wait and the chain's `Open`s read; not honest-1 alone, nor the one without the learning
        on = [[v for k, v in _overlap(read(rel)).items() if k.startswith("None") and "alone" not in k and "no Opens" not in k]
              for rel in (GATE_OVERLAP_NOW, GATE_COPIES_NOW)]
        if [len(x) for x in on] != [1, 1]:
            problems.append(f"{GATE_OVERLAP_NOW}, {GATE_COPIES_NOW}: not one gate each with join or wait ({on})")
        else:
            _states(problems, "RFP-021 R.9", _status_row(status, "RFP-021", "R.9"), (
                f"{100 * on[0][0]:.2f}% of the completed jobs' gas besides, and {100 * on[1][0]:.2f}% where",))
        fast, slow = six[1]["share"], six[2]["share"]
        _states(problems, "RFP-021 R.10", _status_row(status, "RFP-021", "R.10"), (
            f"honest-1's share of the honest fees {span('share', now)}", f"it paid {fast[now]}, and with the polls swapped {slow[now]}",
            f"(before ADR 0078 {fast[was]} and {slow[was]})", f"{again} jobs finished by the daemon that finished the one before ({was_again} before)",
            f"latency median {secs(now)} at window 8, less the chain's pauses ({secs(was)} before, and {rc1} on",
            "361"))
        if not all(0.35 <= float(r["share"][now]) <= 0.65 and float(r["r9"][now]) <= 0.10 for r in six):
            problems.append("RFP-021 R.9, R.10 are shown on A3's limits; a run of the record is past one")
        lines.append(f"row 361, RFP-021 R.9, R.10: refused / applied {f('r9', now)}, honest-1's share {f('share', now)} ({GATE_V041})")

    # Rows 277, 278; F.13
    def set_before(rel):
        table = read(rel).split("## Claims", 1)[-1].split("## Releases", 1)[0]
        sets = [int(m) for m in re.findall(r"^\| \d+ \| \d+ \|(?: [^|]+ \|)* (\d+) \| \d+ \|$", table, re.M)]
        return sets
    new_sets, old_sets, lez_sets = set_before(F13_FEES), set_before(F13_FEES_B1), set_before(F13L_FEES)
    if len(new_sets) != 6 or len(old_sets) != 6 or len(lez_sets) != 6:
        problems.append(f"the both-halves fee tables did not parse: {new_sets} {old_sets} {lez_sets}")
    else:
        lo = new_sets[:3]
        _states(problems, "RFP-022 F.13", _status_row(status, "RFP-022", "F.13"), (
            f"keep one anonymity set ({lez_sets[0]} and {lez_sets[3]}; {old_sets[0]} and {old_sets[3]} before ADR 0046)",))
        _states(problems, "EVIDENCE row 277", _evidence_row(evidence, 277), (f"the set is {lo[0]} on both sides",))
        for rel, sets in ((F13_FEES, new_sets), (F13L_FEES, lez_sets)):
            if len(set(sets)) != 1:
                problems.append(f"{rel}: the sets before any claim differ across the change: {sets}")

    def run_figures(steps_rel, proofs_rel):
        steps = [r for r in csv.reader(io.StringIO(read(steps_rel)), delimiter="\t") if r]
        ok = sum(1 for r in steps if len(r) > 1 and r[1] == "ok")
        proofs = read(proofs_rel)
        claim = (re.search(r"private claim: REAL PROOF: execute_and_prove ([\d.]+) s", proofs) or [None, "?"])[1]
        burn = (re.search(r"private burn: REAL PROOF: execute_and_prove ([\d.]+) s", proofs) or [None, "?"])[1]
        return ok, len(steps), claim, burn

    ok, n, claim_s, burn_s = run_figures(F13_RT_STEPS, F13_PROOFS)
    _states(problems, "EVIDENCE row 278", _evidence_row(evidence, 278),
            (f"{ok} of {n} steps ok", f"the private claim {claim_s} s", f"the private burn {burn_s} s"))
    ok_l, n_l, claim_l, burn_l = run_figures(F13L_RT_STEPS, F13L_PROOFS)
    _states(problems, "RFP-022 F.13", _status_row(status, "RFP-022", "F.13"),
            (f"({ok_l} of {n_l} steps)", f"{claim_l} s and {burn_l} s", "277, 278, 281"))
    lines.append(f"rows 277-278: sets {new_sets} (before ADR 0046 {old_sets}); {ok} of {n} steps; real proofs {claim_s} s "
                 f"and {burn_s} s; RFP-022 F.13 (ADR 0048): sets {lez_sets}; {ok_l} of {n_l} steps; real proofs {claim_l} s "
                 f"and {burn_l} s")

    # Rows 279, 280; F.7
    checks = json.loads(read(f"{F7_ERC20}/vault-checks.json"))
    paid = sorted({int(r["paidWei"]) for r in checks["releases"]})
    attestor = json.loads(read(f"{F7_ROTATION}/checkpoint/attestor.json"))
    n, t = attestor.get("n"), attestor.get("t")
    words = {4: "four", 5: "five"}
    if len(paid) != 1 or len(checks["releases"]) != 2 or n not in words or t not in words:
        problems.append(f"the F.7 runs' records did not parse: paid {paid}, n {n}, t {t}")
    else:
        _states(problems, "RFP-022 F.7", _status_row(status, "RFP-022", "F.7"), (
            f"each released once for {paid[0]:,} base units", f"{words[t]} of {words[n]} keys", "279, 280"))
        _states(problems, "EVIDENCE row 279", _evidence_row(evidence, 279), (f"{paid[0]:,} base units each",))
        _states(problems, "EVIDENCE row 280", _evidence_row(evidence, 280), (f"(n = {n}, t = {t})",))
        lines.append(f"rows 279-280, RFP-022 F.7: two ERC-20 releases of {paid[0]:,} base units; rotation n = {n}, t = {t}")
    # Both runs: each replay refused as the rows say, and the proving times (the prover's own wall time and the client's
    # wait for each answer, the run's prover/done records) as the rows give them
    for run, row in ((F7_ERC20, 279), (F7_ROTATION, 280)):
        refused = sorted(r["refused"] for r in json.loads(read(f"{run}/vault-checks.json"))["replaysRefused"])
        if refused != ["NullifierAlreadyUsed", "NullifierAlreadyUsed", "ParentNotFinal"]:
            problems.append(f"{run}/vault-checks.json: the replays refused are {refused}, not the two releases' "
                            "NullifierAlreadyUsed and the checkpoint's ParentNotFinal the rows state")
        done = {name: json.loads(read(f"{run}/prover/done/{name}.json"))
                for name in ("0-checkpoint", "1-release-private-1", "1-release-public-0")}
        gpu = {k: f"{v['prover']['wall_s']:.1f}" for k, v in done.items()}
        wait = {k: f"{v['seconds']:.1f}" for k, v in done.items()}
        cp, private, public = "0-checkpoint", "1-release-private-1", "1-release-public-0"
        _states(problems, f"EVIDENCE row {row}", _evidence_row(evidence, row), (
            f"the prover's own wall time {gpu[cp]} s for the checkpoint, {gpu[private]} s and {gpu[public]} s for the releases",
            *((f"the client's wait for each answer {wait[cp]} s (the checkpoint's, from its restart), {wait[private]} s and "
               f"{wait[public]} s",) if row == 279 else (f"the client's waits {wait[cp]} s, {wait[private]} s, {wait[public]} s",))))
        lines.append(f"row {row}: replays refused {refused}; GPU {gpu[cp]}/{gpu[private]}/{gpu[public]} s, client waits "
                     f"{wait[cp]}/{wait[private]}/{wait[public]} s ({run}/prover/done)")
    _states(problems, "EVIDENCE row 279", _evidence_row(evidence, 279),
            ("each replay refused (`NullifierAlreadyUsed`, `ParentNotFinal`)",))

    # Row 281: the tests it names exist where it says
    for rel, name in (("cli/wallet/src/deployed.rs", "fn b1s_frozen_claim_vectors_are_this_trees_claims_with_the_range"),
                      ("cli/wallet/src/deployed.rs", "fn the_loader_header_names_the_image_in_both_lez_layouts"),
                      ("cli/src/lez.rs", "fn the_claim_takes_the_layout_of_the_program_the_zone_runs"),
                      ("cli/src/lez.rs", "fn a_binary_of_another_program_is_refused_before_proving"),
                      ("modules/ferrata_bridge_module/rust-lib/calls/tests/network_session.rs",
                       'claim_approval["program"], "ferrata_bridge_b1"')):
        if name not in read(rel):
            problems.append(f"EVIDENCE row 281: {rel} has no {name}")
    _states(problems, "EVIDENCE row 281", _evidence_row(evidence, 281), ("B1's three frozen claim vectors",))
    b1_steps = [r for r in csv.reader(io.StringIO(read("e2e/runs/rc3-roundtrip-b1/run/steps.tsv")), delimiter="\t") if r]
    b1_ok = sum(1 for r in b1_steps if len(r) > 1 and r[1] == "ok")
    _states(problems, "EVIDENCE row 281", _evidence_row(evidence, 281), (f"{b1_ok} of {len(b1_steps)} steps ok",))
    lines.append("row 281: the B1-layout tests it names are in cli/wallet/src/deployed.rs, cli/src/lez.rs and the "
                 "module's network_session.rs (their toolchain runs are CI's roundtrip and modules-resolve jobs)")
    fail_if(problems, "EVIDENCE rows 275-281 and the rows citing them")
    return lines
