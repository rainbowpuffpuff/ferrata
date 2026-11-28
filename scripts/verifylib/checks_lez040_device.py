"""LEZ v0.4.0's device proofs at the declared minimum (lez/results/v0.4.0/p4-minimum/), re-read offline.

The record holds what lez/results/p4-minimum/minimum.py wrote in containers held to 8 CPUs and 16 GiB (runs/<tag>/<job>/:
container.json, run-N/run.json, prove.log, settle.log, samples.csv, tampered-*.log and the proven transactions), the
build box's logs of the binaries it proved with (box/), summary.json (summarize.py's tables) and README.md.
`lez040-run-device` checks, from those files alone:

- the record holds exactly the runs it states (EXPECTED_RUNS: three attestations and two claim-and-burn runs at 8 CPUs,
  one of each at 16), no more and no fewer;
- each container ran the build box's stage: its stage manifest (source commit, image ids, every file's size and
  sha256) is one of the two box/stage.log printed, its binary's and r0vm's sha256 are the ones box/stage.log printed,
  and its own hash check of the stage held; r0vm 3.1.0 as the prover, real proofs (RISC0_DEV_MODE 0), 8 or 16 CPUs
  (requested and limited: the declared request, the cgroup's quota over a 100,000 us period, the affinity) and a 16 GiB
  limit (declared and the cgroup's); and the
  image ids the binaries reported are this tree's v0.4.0 guests' (lez/results/v0.4.0/ids-v0.4.0.tsv: ferrata_consumer
  and ferrata_lez for the attestation, ferrata_bridge for the claim and burn);
- every run exited 0 (run.json and GNU time agree; no panic, fatal error or kill in its prove.log or settle.log) and
  settled each of its transactions with the receipt verified (LEZ's settlement, exit 0, its
  "SETTLED FROM ... (receipt verified)" line naming the transaction's receipt and size); in run 1 each transaction with
  one flipped bit was refused (a non-zero exit, LEZ's "Invalid privacy preserving execution circuit proof");
- each proven transaction in the record is the size and sha256 its run.json states and the size its prove.log states;
- each run's memory figures are its raw logs': run.json's GNU time block is the one in prove.log, its sampled maxima the
  maxima of samples.csv;
- summary.json is what the logs give (summarize.py's own computation, re-run here over this tree's files), and its
  medians, receipt and transaction sizes are also recomputed here from the runs' proof lines, apart from summarize.py;
- README.md holds summarize.py's tables of that summary, byte for byte (its prose figures are the summary's; they are
  not compared word by word);
- lez/harness/tests/device_workload.rs's v0.4.0 pins are the record's: `PROOF` the receipts' size, the padded pairs'
  transaction bytes the proven transactions' sizes, the transitions' (user cycles, segments, cycles with padding) the
  proven sessions', the circuit's and whole proof's printed rows the summary's; the attestation's executor counts
  (`ATTEST_TRANSITIONS_NOW`) are the ones prove_attest printed in every attestation run; and pins/, the build box's runs
  of the file on v0.4.0 and on rc1, passed (9 and 3 each) and printed each of the v0.4.0 module's executor counts and
  record rows.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

from .core import CheckFailed, check, fail_if

RECORD = "lez/results/v0.4.0/p4-minimum"
RC = "lez/results/p4-minimum"
IDS = "lez/results/v0.4.0/ids-v0.4.0.tsv"
SUITE = "lez/harness/tests/device_workload.rs"
JOBS = {
    "attest-pad": {"txs": ("tx-attest.borsh",), "ids": {"consumer image": "ferrata_consumer", "program image": "ferrata_lez"}},
    "bridge-pad": {"txs": ("tx-claim.borsh", "tx-burn.borsh"), "ids": {"bridge image": "ferrata_bridge"}},
}
PROOF_OF = {"tx-attest.borsh": "private attestation", "tx-claim.borsh": "private claim", "tx-burn.borsh": "private burn"}
CPU_QUOTAS, CPU_PERIOD, MEMORY_LIMIT = {"8": "800000", "16": "1600000"}, "100000", "17179869184"  # 16 GiB
MEMORY_MIB = 16384
# Every run the record states, by container and job (README.md's tables): no fewer, no more.
EXPECTED_RUNS = {"cpu8-a/attest-pad": [1], "cpu8-b/attest-pad": [1, 2], "cpu8-a/bridge-pad": [1, 2],
                 "cpu16/attest-pad": [1], "cpu16/bridge-pad": [1]}
STAGE_LOG = "box/stage.log"
# What a finished, unharmed run's logs never hold (a tampered transaction's refusal panics in tampered-*.log only).
BAD_MARKS = ("panicked at", "fatal runtime error", "Killed", "SIGKILL", "out of memory")
PINS_LOGS = ("pins/dev-mode-v040.log", "pins/dev-mode-rc1.log")
PROOF_LINE = re.compile(r"(?:(private claim|private burn): )?REAL PROOF: execute_and_prove ([0-9.]+) s .*?receipt \(.*?\) "
                        r"(\d+) bytes; transaction (\d+) bytes")
REFUSAL = "Invalid privacy preserving execution circuit proof"
# device_workload.rs's v040 names, per proof: the padded pair, the transitions.
PINS = {"private attestation": ("ATTEST_PADDED", "ATTEST_TRANSITIONS", "ATTEST"),
        "private claim": ("CLAIM_PADDED", "CLAIM_TRANSITIONS", "CLAIM"),
        "private burn": ("BURN_PADDED", "BURN_TRANSITION", "BURN")}


def _range(xs: list) -> str:
    """device_workload.rs's way of writing a recorded figure: one value, or the lowest and highest with a hyphen."""
    return f"{xs[0]:,}" if len(xs) == 1 else f"{xs[0]:,}-{xs[-1]:,}"


def _summarizer(root: Path):
    """lez/results/v0.4.0/p4-minimum/summarize.py of this tree, loaded under its own name (it reads its directory)."""
    path = root / RECORD / "summarize.py"
    spec = importlib.util.spec_from_file_location("lez040_device_summarize", path)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.modules.pop("summarize", None), sys.modules.pop("summarize_scale", None)
    try:
        spec.loader.exec_module(mod)
    finally:
        for name, m in zip(("summarize", "summarize_scale"), saved):
            if m is not None:
                sys.modules[name] = m
            else:
                sys.modules.pop(name, None)
    return mod


def _ids(root: Path) -> dict:
    out = {}
    for ln in (root / IDS).read_text().splitlines()[1:]:
        c = ln.split("\t")
        if len(c) >= 2:
            out.setdefault(c[0], c[1].lower())
    return out


def _v040_block(text: str) -> str:
    m = re.search(r'#\[cfg\(feature = "lez-040"\)\]\s*mod v040 \{(.*?)\n\}\n', text, re.S)
    if not m:
        raise CheckFailed(f"{SUITE}: no `mod v040` block")
    return m.group(1)


def _int(s: str) -> int:
    return int(s.replace("_", ""))


def _stage(root: Path, problems: list) -> tuple[list, dict]:
    """The stage manifests box/stage.log printed (JSON objects) and the sha256 lines it printed, by file."""
    text = (root / RECORD / STAGE_LOG).read_text(errors="replace")
    objs, depth, start = [], 0, None
    for i, ch in enumerate(text):
        if ch == "{":
            depth, start = depth + 1, (i if depth == 0 else start)
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                try:
                    objs.append(json.loads(text[start:i + 1]))
                except ValueError:
                    pass
    sums = {m.group(2): m.group(1) for m in re.finditer(r"^([0-9a-f]{64})  (\S+)$", text, re.M)}
    if not objs or not sums:
        problems.append(f"{RECORD}/{STAGE_LOG}: no stage manifest or sha256 lines")
    return objs, sums


@check(id="lez040-run-device", family="record", mode="offline", needs=("python3",),
       title="LEZ v0.4.0's device proofs at the declared minimum: real proofs, verified, summarized and pinned",
       what=f"{RECORD}/: each container's binaries, prover and limits; each run's exit, settlement and tamper refusal; "
            f"the proven transactions; summary.json and README.md's tables; {SUITE}'s v0.4.0 pins",
       against=f"the containers' own records, the v0.4.0 guests' ids ({IDS}), summarize.py re-run over the logs",
       inputs=(RECORD, f"{RC}/summarize.py", f"{RC}/summarize_scale.py", f"{RC}/summary-pad.json", IDS, SUITE))
def lez040_run_device(ctx):
    root = ctx.root
    problems, lines = [], []
    ids = _ids(root)
    job_dirs = sorted((root / RECORD).glob("runs/*/*"))
    staged, sums = _stage(root, problems)
    found = {}
    for d in job_dirs:
        found[f"{d.parent.name}/{d.name}"] = sorted(int(rd.name.split("-")[1]) for rd in d.glob("run-*"))
    if found != EXPECTED_RUNS:
        problems.append(f"{RECORD}/runs: the runs are {found}, the record states {EXPECTED_RUNS}")
    seen = {job: 0 for job in JOBS}
    minimum = {job: 0 for job in JOBS}
    executor = {}
    for d in job_dirs:
        job = d.name
        if job not in JOBS:
            problems.append(f"{d.relative_to(root)}: not a job of this record ({', '.join(JOBS)})")
            continue
        rel = d.relative_to(root)
        c = json.loads((d / "container.json").read_text())
        if c.get("input_hashes_equal_manifest") is not True:
            problems.append(f"{rel}/container.json: the stage's files are not its manifest's")
        if c.get("r0vm_version") != "risc0-r0vm 3.1.0":
            problems.append(f"{rel}/container.json: prover {c.get('r0vm_version')!r}, not r0vm 3.1.0")
        if (c.get("env_set") or {}).get("RISC0_DEV_MODE") != "0":
            problems.append(f"{rel}/container.json: RISC0_DEV_MODE is not 0 (no real proof)")
        cg = c.get("cgroup") or {}
        cpus = c.get("nproc")
        held = (cg.get("cpu/cpu.cfs_quota_us"), cg.get("cpu/cpu.cfs_period_us"), cg.get("memory/memory.limit_in_bytes"))
        declared = c.get("declared") or {}
        if cpus not in CPU_QUOTAS or held != (CPU_QUOTAS[cpus], CPU_PERIOD, MEMORY_LIMIT) \
                or c.get("sched_getaffinity") != int(cpus) \
                or declared != {"modal_cpu_request_and_limit": float(cpus), "modal_memory_mib_request_and_limit": MEMORY_MIB}:
            problems.append(f"{rel}/container.json: not 8 or 16 CPUs requested and held (quota over a {CPU_PERIOD} us "
                            f"period, affinity) with a 16 GiB limit ({cpus}, {held}, {c.get('sched_getaffinity')}, "
                            f"{declared})")
        elif cpus == "8":
            minimum[job] += 1
        manifest = c.get("manifest")
        if manifest not in staged:
            problems.append(f"{rel}/container.json: its stage manifest is none of those {STAGE_LOG} printed")
        binary = {"attest-pad": "attest/prove_attest", "bridge-pad": "bridge/prove_bridge"}[job]
        mine = ((manifest or {}).get("files") or {}).get(binary.split("/")[1], {}).get("sha256")
        if mine is None or sums.get(binary) != mine:
            problems.append(f"{rel}/container.json: its {binary} sha256 {mine} is not {STAGE_LOG}'s {sums.get(binary)}")
        if c.get("r0vm_sha256") != sums.get("r0vm/r0vm"):
            problems.append(f"{rel}/container.json: r0vm sha256 {c.get('r0vm_sha256')} is not {STAGE_LOG}'s "
                            f"{sums.get('r0vm/r0vm')}")
        reported = str(c.get("image_ids", ""))
        for label, guest in JOBS[job]["ids"].items():
            m = re.search(rf"{label} ([0-9a-f]{{64}})", reported)
            if not m or "0x" + m.group(1) != ids.get(guest):
                problems.append(f"{rel}/container.json: {label} {m.group(1) if m else 'absent'}, not {guest}'s "
                                f"{ids.get(guest)} ({IDS})")
        runs = sorted(d.glob("run-*"), key=lambda p: int(p.name.split("-")[1]))
        if not runs:
            problems.append(f"{rel}: no run")
        for rd in runs:
            seen[job] += 1
            r = json.loads((rd / "run.json").read_text())
            where = rd.relative_to(root)
            number = int(rd.name.split("-")[1])
            if r.get("run") != number:
                problems.append(f"{where}/run.json: run {r.get('run')}, its directory is run {number}")
            if r.get("exit_code") != 0 or r.get("settle_exit") != 0 or (r.get("gnu_time") or {}).get("exit_status") != "0":
                problems.append(f"{where}: prove exit {r.get('exit_code')} (GNU time {(r.get('gnu_time') or {}).get('exit_status')}),"
                                f" settle exit {r.get('settle_exit')}")
            settle = (rd / "settle.log").read_text(errors="replace")
            prove = (rd / "prove.log").read_text(errors="replace")
            logged = [ln.strip() for ln in prove.splitlines() if "REAL PROOF" in ln or "DRY RUN" in ln]
            if logged != [ln.strip() for ln in r.get("proof_lines") or []]:
                problems.append(f"{where}: run.json's proof lines are not prove.log's")
            for name, text in (("prove.log", prove), ("settle.log", settle)):
                bad = [m for m in BAD_MARKS if m in text]
                if bad:
                    problems.append(f"{where}/{name}: {bad[0]!r} in a run that says it finished")
            gnu = {k: m.group(1) for k, pat in (("max_rss_kib", r"Maximum resident set size \(kbytes\): (\d+)"),
                                                 ("exit_status", r"Exit status: (\d+)"))
                   for m in [re.search(pat, prove)] if m}
            if any(gnu.get(k) != (r.get("gnu_time") or {}).get(k) for k in ("max_rss_kib", "exit_status")):
                problems.append(f"{where}: run.json's GNU time {r.get('gnu_time')} is not prove.log's {gnu}")
            samples = (rd / "samples.csv").read_text().splitlines() if (rd / "samples.csv").is_file() else []
            head = samples[0].split(",") if samples else []
            peaks = {}
            for col in ("cgroup_current_bytes", "r0vm_rss_kib"):
                if col in head:
                    i = head.index(col)
                    peaks[col] = max(int(l.split(",")[i]) for l in samples[1:] if l.count(",") == len(head) - 1)
            mx = (r.get("sampled") or {}).get("max") or {}
            if not samples or any(peaks.get(k) != mx.get(k) for k in ("cgroup_current_bytes", "r0vm_rss_kib")):
                problems.append(f"{where}: run.json's sampled maxima {mx} are not samples.csv's {peaks}")
            if job == "attest-pad":
                executor[str(rd.relative_to(root))] = re.findall(r"^\| (?:AttestPrivately \(sends Read\)|the record's "
                                                                  r"reply \(verifies the fact\)) \| [0-9,]+ \| [0-9,]+ \| "
                                                                  r"([0-9,]+) \|", prove, re.M)
            for t in JOBS[job]["txs"]:
                f = rd / t
                if not f.is_file():
                    problems.append(f"{where}/{t}: missing")
                    continue
                data = f.read_bytes()
                stated = (r.get("txs") or {}).get(t) or {}
                if stated.get("bytes") != len(data) or stated.get("sha256") != hashlib.sha256(data).hexdigest():
                    problems.append(f"{where}/{t}: {len(data)} bytes, sha256 not run.json's")
                if not re.search(rf"SETTLED FROM {re.escape(t)} \(receipt verified\): receipt \d+ bytes, transaction "
                                 rf"{len(data)} bytes", settle):
                    problems.append(f"{where}/settle.log: no 'SETTLED FROM {t} (receipt verified)' at {len(data)} bytes")
                if f"transaction {len(data)} bytes" not in prove:
                    problems.append(f"{where}/prove.log: no proof line for a {len(data)}-byte transaction")
            if number == 1:
                tampered = {x.get("tx"): x for x in r.get("tamper") or []}
                for t in JOBS[job]["txs"]:
                    x = tampered.get(t)
                    log = rd / f"tampered-{t}.log"
                    text = log.read_text(errors="replace") if log.is_file() else ""
                    if not x or x.get("settle_exit") in (0, None) or REFUSAL not in text:
                        problems.append(f"{where}: the tampered {t} was not refused ({REFUSAL!r} with a non-zero exit)")
    for job, n in seen.items():
        if n == 0:
            problems.append(f"{RECORD}/runs/*/{job}: no run of the job")
        elif minimum[job] == 0:
            problems.append(f"{RECORD}/runs/*/{job}: no container at the declared minimum (8 CPUs)")
    fail_if(problems, "the device proofs' runs")
    mod = _summarizer(root)
    summary = json.loads(json.dumps(mod.summary()))
    committed = json.loads((root / RECORD / "summary.json").read_text())
    if committed != summary:
        problems.append(f"{RECORD}/summary.json is not what the runs' logs give (summarize.py)")
    # summarize.py's medians and sizes, recomputed from the runs' own proof lines (at 8 CPUs) without summarize.py
    times, sizes = {}, {}
    for d in job_dirs:
        if json.loads((d / "container.json").read_text()).get("nproc") != "8":
            continue
        default = {"attest-pad": "private attestation", "bridge-pad": "private claim"}[d.name]
        for rd in d.glob("run-*"):
            for line in json.loads((rd / "run.json").read_text()).get("proof_lines") or []:
                m = PROOF_LINE.search(line)
                if m:
                    label = m.group(1) or default
                    times.setdefault(label, []).append(float(m.group(2)))
                    sizes.setdefault(label, set()).add((int(m.group(3)), int(m.group(4))))
    for label, p in summary["proofs"].items():
        ts = sorted(times.get(label, []))
        med = round((ts[len(ts) // 2] if len(ts) % 2 else (ts[len(ts) // 2 - 1] + ts[len(ts) // 2]) / 2), 1) if ts else None
        if med != p["median_s"] or sizes.get(label) != {(p["receipt_bytes"][0], p["tx_bytes"][0])}:
            problems.append(f"{RECORD}/summary.json: {label}'s median or sizes ({p['median_s']}, {p['receipt_bytes']}, "
                            f"{p['tx_bytes']}) are not the runs' proof lines' ({med}, {sorted(sizes.get(label, []))})")
    readme = (root / RECORD / "README.md").read_text()
    if mod.table(summary) not in readme:
        problems.append(f"{RECORD}/README.md does not hold summarize.py's tables of summary.json")
    block = _v040_block((root / SUITE).read_text())
    m = re.search(r"const PROOF: usize = ([0-9_]+);", block)
    receipts = {b for p in summary["proofs"].values() for b in p["receipt_bytes"]}
    if not m or {_int(m.group(1))} != receipts:
        problems.append(f"{SUITE}: v040's PROOF {m.group(1) if m else 'absent'} is not the receipts' size {sorted(receipts)}")
    for label, (pair, trans, tag) in PINS.items():
        p = summary["proofs"].get(label)
        if not p:
            problems.append(f"{RECORD}: no {label} in the summary")
            continue
        m = re.search(rf"const {pair}: \(usize, usize\) = \(PROOF, ([0-9_]+)\);", block)
        if not m or [_int(m.group(1))] != p["tx_bytes"]:
            problems.append(f"{SUITE}: v040's {pair} transaction {m.group(1) if m else 'absent'}, the record's {p['tx_bytes']}")
        m = re.search(rf"const {trans}: [^=]+= (.*?);", block)
        got = [tuple(_int(x) for x in t) for t in re.findall(r"\(([0-9_]+), ([0-9_]+), ([0-9_]+)\)", m.group(1))] if m else []
        want = [tuple(t) for t in p["transitions"][0]] if len(p["transitions"]) == 1 else None
        if want is None or got != want:
            problems.append(f"{SUITE}: v040's {trans} {got}, the record's proven transitions {p['transitions']}")
        (c_seg, c_total), = p["circuit_segments_total_cycles"] or [(None, None)]
        rows = {f"{tag}_CIRCUIT_PADDED": (_range(p["circuit_user_cycles"]), str(c_seg), f"{c_total:,}"),
                f"{tag}_WHOLE_PADDED": (_range(p["user_cycles"]), "/".join(map(str, p["segments"])),
                                        _range(p["total_cycles"]))}
        for name, (cycles, segs, padded) in rows.items():
            m = re.search(rf'const {name}: Option<RecordRow> =\s*Some\(row\("([^"]*)", "([^"]*)", "([^"]*)"', block)
            if not m or m.groups() != (cycles, segs, padded):
                problems.append(f"{SUITE}: v040's {name} {m.groups() if m else 'absent'}, the record's "
                                f"{(cycles, segs, padded)}")
    now = re.search(r"const ATTEST_TRANSITIONS_NOW: \[u64; 2\] = \[([0-9_]+), ([0-9_]+)\];", block)
    want_now = [f"{_int(x):,}" for x in now.groups()] if now else None
    for where, counts in executor.items():
        if counts != want_now:
            problems.append(f"{where}/prove.log: prove_attest's executor counts {counts}, device_workload's "
                            f"ATTEST_TRANSITIONS_NOW {want_now}")
    for rel in PINS_LOGS:
        f = root / RECORD / rel
        text = f.read_text(errors="replace") if f.is_file() else ""
        results = re.findall(r"test result: (\S+?)\.? (\d+) passed; (\d+) failed", text)
        if not ("test result: ok. 9 passed; 0 failed" in text and "test result: ok. 3 passed; 0 failed" in text) \
                or any(status != "ok" or failed != "0" for status, _, failed in results):
            problems.append(f"{RECORD}/{rel}: not the two suites passing (9 and 3), or a failed result beside them")
    v040_log = (root / RECORD / PINS_LOGS[0]).read_text(errors="replace") if (root / RECORD / PINS_LOGS[0]).is_file() else ""
    for name in re.findall(r"const (\w+_NOW): [^=]+= ", block):
        vals = re.search(rf"const {name}: [^=]+= (.*?);", block).group(1)
        for v in re.findall(r"[0-9][0-9_]*", vals):
            if "PADDED" in name or "BARE" in name:
                continue
            if f"| {_int(v):,} |" not in v040_log:
                problems.append(f"{RECORD}/{PINS_LOGS[0]}: no row printing {name}'s {_int(v):,}")
    for m in re.finditer(r'const (\w+_(?:CIRCUIT|WHOLE)_PADDED): Option<RecordRow> =\s*Some\(row\("([^"]*)", "([^"]*)", "([^"]*)"',
                         block):
        if f"| {m.group(2)} | {m.group(3)} | {m.group(4)} |" not in v040_log:
            problems.append(f"{RECORD}/{PINS_LOGS[0]}: no row printing {m.group(1)} ({m.group(2)}, {m.group(3)}, {m.group(4)})")
    fail_if(problems, "the device record's summary and the suite's pins")
    for label, p in summary["proofs"].items():
        lines.append(f"{label}: {len(p['execute_and_prove_s'])} real proofs, median {p['median_s']} s at 8 CPUs "
                     f"(the release candidates' {p['release_candidates_padded_median_s_8cpu']} s), circuit "
                     f"{'/'.join(f'{x:,}' for x in p['circuit_user_cycles'])} cycles, peak {p['peak_rss_gib']} GiB, "
                     f"receipt {p['receipt_bytes'][0]:,} B, transaction {p['tx_bytes'][0]:,} B, "
                     f"{p['settled_with_receipt_verified']} of {p['of']} settled with the receipt verified")
    lines.append(f"{SUITE}'s v0.4.0 pins are the record's (PROOF, the padded transactions, the proven transitions)")
    return lines
