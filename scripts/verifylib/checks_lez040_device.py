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
- summary.json is independently recomputed here in full: the proof and session figures from prove.log, the run and
  container metadata from their JSON, and the release candidates' comparison figures from the candidates' summary;
- README.md holds the independently generated tables of that summary, byte for byte (its prose figures are the summary's; they are
  not compared word by word);
- lez/harness/tests/device_workload.rs's v0.4.0 pins are the record's: `PROOF` the receipts' size, the padded pairs'
  transaction bytes the proven transactions' sizes, the transitions' (user cycles, segments, cycles with padding) the
  proven sessions', the circuit's and whole proof's printed rows the summary's; the attestation's executor counts
  (`ATTEST_TRANSITIONS_NOW`) are the ones prove_attest printed in every attestation run; and pins/, the build box's runs
  of the file on v0.4.0 and on rc1, passed (9 and 3 each) and printed each of the v0.4.0 module's executor counts and
  record rows.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import statistics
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
REFUSAL = "Invalid privacy preserving execution circuit proof"
# device_workload.rs's v040 names, per proof: the padded pair, the transitions.
PINS = {"private attestation": ("ATTEST_PADDED", "ATTEST_TRANSITIONS", "ATTEST"),
        "private claim": ("CLAIM_PADDED", "CLAIM_TRANSITIONS", "CLAIM"),
        "private burn": ("BURN_PADDED", "BURN_TRANSITION", "BURN")}


def _range(xs: list) -> str:
    """device_workload.rs's way of writing a recorded figure: one value, or the lowest and highest with a hyphen."""
    return f"{xs[0]:,}" if len(xs) == 1 else f"{xs[0]:,}-{xs[-1]:,}"


GIB = 1 << 30
ANSI = re.compile(r"\x1b\[[0-9;]*m")
TIMESTAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+)Z\s+INFO\s+(\S+):\s+(.*)$")
LOG_PROOF = re.compile(r"^(?:(private claim|private burn): )?REAL PROOF: execute_and_prove ([\d.]+) s"
                       r"(?: \(prove \+ settle ([\d.]+) s\))?; receipt \(succinct InnerReceipt, borsh\) "
                       r"(\d+) bytes; transaction (\d+) bytes")


def _timestamp(value: str) -> float:
    return datetime.datetime.fromisoformat(value).replace(tzinfo=datetime.timezone.utc).timestamp()


def _raw_run(rd: Path) -> dict:
    """One run's JSON plus its proof figures parsed directly from prove.log.

    A session counts as proven when the next timestamped r0vm line is over three seconds later. Sessions are assigned
    to the next REAL PROOF line. This parser is deliberately local to the check: the record's summarize.py and the
    release candidates' parsers are not imported or executed as oracles.
    """
    text = (rd / "prove.log").read_text(errors="replace")
    events, current = [], None
    for raw in text.splitlines():
        line = ANSI.sub("", raw)
        ts = TIMESTAMP.match(line)
        if ts:
            t, module, message = _timestamp(ts.group(1)), ts.group(2), ts.group(3)
            if module.endswith("executor") and message.startswith("execution time"):
                current = {"t": t}
            elif module.endswith("session") and current is not None:
                if message.startswith("number of segments"):
                    current["segments"] = int(message.split(": ")[1])
                elif message.endswith("total cycles"):
                    current["total_cycles"] = int(message.split()[0])
                elif "user cycles" in message:
                    current["user_cycles"] = int(message.split()[0])
                    events.append(("session", current["t"], current))
                    current = None
            if not module.endswith("session"):
                events.append(("ts", t, None))
        else:
            proof = LOG_PROOF.match(line.strip())
            if proof:
                events.append(("proof", None, proof))
    stamps = [t for kind, t, _ in events if kind == "ts"]
    proofs, pending = [], []
    for kind, t, value in events:
        if kind == "session":
            gap = next((later - t for later in stamps if later > t + 1e-9), None)
            session = {k: value[k] for k in ("segments", "total_cycles", "user_cycles")}
            session["gap_s"] = round(gap, 1) if gap is not None else None
            if session["gap_s"] is not None and session["gap_s"] > 3:
                pending.append(session)
        elif kind == "proof":
            m = value
            proofs.append({"label": m.group(1) or PROOF_OF["tx-attest.borsh"],
                           "execute_and_prove_s": float(m.group(2)),
                           "prove_and_settle_s": float(m.group(3)) if m.group(3) else None,
                           "receipt_bytes": int(m.group(4)), "tx_bytes": int(m.group(5)),
                           "proven_sessions": pending})
            pending = []
    # attestation is the only default-label proof; bridge proof lines name both claim and burn explicitly.
    for p in proofs:
        sessions = p["proven_sessions"]
        p.update(user_cycles=sum(s["user_cycles"] for s in sessions),
                 segments=sum(s["segments"] for s in sessions),
                 total_cycles=sum(s["total_cycles"] for s in sessions))
    r = json.loads((rd / "run.json").read_text())
    return {"run": r["run"], "exit_code": r["exit_code"], "wall_s": r["wall_s"], "gnu_time": r["gnu_time"],
            "sampled_max": r["sampled"]["max"], "settle_exit": r["settle_exit"],
            "tamper": [t["settle_exit"] for t in r["tamper"]], "proofs": proofs}


def _machine(c: dict) -> dict:
    ids = {k: v for k, v in c.get("cpuinfo_ids", []) if k in ("vendor_id", "cpu family", "model", "bogomips")}
    env = c.get("env", {})
    return {"nproc": c.get("nproc"), "cfs_quota_us": c.get("cgroup", {}).get("cpu/cpu.cfs_quota_us"),
            "memory_limit_bytes": c.get("cgroup", {}).get("memory/memory.limit_in_bytes"),
            "vendor": ids.get("vendor_id"), "family": ids.get("cpu family"), "model": ids.get("model"),
            "bogomips": ids.get("bogomips"), "flags": c.get("cpu_flags"),
            "cloud": env.get("MODAL_CLOUD_PROVIDER", "").replace("CLOUD_PROVIDER_", ""), "region": env.get("MODAL_REGION")}


def _independent_summary(root: Path, job_dirs: list) -> dict:
    """Rebuild the complete committed JSON without executing either shipped summarizer."""
    runs = []
    record = root / RECORD
    for job in JOBS:
        for d in sorted(d for d in job_dirs if d.name == job):
            c = json.loads((d / "container.json").read_text())
            for rd in sorted(d.glob("run-*"), key=lambda p: int(p.name.split("-")[1])):
                runs.append({"job": job, "container": str(d.relative_to(record)), "machine": _machine(c),
                             "cpus": int(c.get("nproc")), "r0vm": c.get("r0vm_version"), "image_ids": c.get("image_ids"),
                             "inputs_equal_manifest": c.get("input_hashes_equal_manifest"), **_raw_run(rd)})
    rc = json.loads((root / RC / "summary-pad.json").read_text())["proofs"]
    out = {"runs": runs, "proofs": {}}
    for label in PROOF_OF.values():
        got = [(r, p) for r in runs for p in r["proofs"] if p["label"] == label and r["cpus"] == 8]
        if not got:
            continue
        times = [p["execute_and_prove_s"] for _, p in got]
        circuit = [max(p["proven_sessions"], key=lambda s: s["user_cycles"]) for _, p in got]
        transitions = [sorted((s for s in p["proven_sessions"] if s is not c), key=lambda s: s["user_cycles"])
                       for (_, p), c in zip(got, circuit)]
        med = round(statistics.median(times), 1)
        med_rc = rc[label]["median_s"]["8"]
        out["proofs"][label] = {
            "execute_and_prove_s": times, "median_s": med,
            "user_cycles": sorted({p["user_cycles"] for _, p in got}),
            "segments": sorted({p["segments"] for _, p in got}),
            "total_cycles": sorted({p["total_cycles"] for _, p in got}),
            "circuit_user_cycles": sorted({s["user_cycles"] for s in circuit}),
            "circuit_segments_total_cycles": sorted({(s["segments"], s["total_cycles"]) for s in circuit}),
            "transitions": sorted({tuple((s["user_cycles"], s["segments"], s["total_cycles"]) for s in session)
                                   for session in transitions}),
            "peak_rss_gib": round(max(int(r["gnu_time"].get("max_rss_kib", 0)) * 1024 for r, _ in got) / GIB, 2),
            "peak_container_gib": round(max(r["sampled_max"]["cgroup_current_bytes"] for r, _ in got) / GIB, 2),
            "receipt_bytes": sorted({p["receipt_bytes"] for _, p in got}),
            "tx_bytes": sorted({p["tx_bytes"] for _, p in got}),
            "settled_with_receipt_verified": sum(1 for r, _ in got if r["settle_exit"] == 0), "of": len(got),
            "tamper_settle_exits": [t for r, _ in got for t in r["tamper"]],
            "release_candidates_padded_median_s_8cpu": med_rc,
            "release_candidates_circuit_user_cycles": rc[label]["circuit_user_cycles"],
            "over_release_candidates": round(med / med_rc, 2),
        }
    at16 = {}
    for label in PROOF_OF.values():
        got = [(r, p) for r in runs for p in r["proofs"] if p["label"] == label and r["cpus"] == 16]
        if not got:
            continue
        times = [p["execute_and_prove_s"] for _, p in got]
        med = round(statistics.median(times), 1)
        med_rc = rc[label]["median_s"]["16"]
        at16[label] = {
            "execute_and_prove_s": times, "median_s": med,
            "user_cycles": sorted({p["user_cycles"] for _, p in got}),
            "circuit_user_cycles": sorted({max(p["proven_sessions"], key=lambda s: s["user_cycles"])["user_cycles"]
                                           for _, p in got}),
            "peak_rss_gib": round(max(int(r["gnu_time"].get("max_rss_kib", 0)) * 1024 for r, _ in got) / GIB, 2),
            "peak_container_gib": round(max(r["sampled_max"]["cgroup_current_bytes"] for r, _ in got) / GIB, 2),
            "receipt_bytes": sorted({p["receipt_bytes"] for _, p in got}),
            "tx_bytes": sorted({p["tx_bytes"] for _, p in got}),
            "settled_with_receipt_verified": sum(1 for r, _ in got if r["settle_exit"] == 0), "of": len(got),
            "release_candidates_padded_median_s_16cpu": med_rc, "over_release_candidates": round(med / med_rc, 2),
        }
    if at16:
        out["at_16_cpus"] = at16
    return json.loads(json.dumps(out))


def _short_machine(m: dict) -> str:
    cpu = {("AuthenticAMD", "25", "1"): "AMD Zen 3", ("AuthenticAMD", "25", "17"): "AMD Zen 4",
           ("GenuineIntel", "6", "85"): "Intel Xeon (Skylake/Cascade Lake)",
           ("GenuineIntel", "6", "106"): "Intel Xeon (Ice Lake)",
           ("GenuineIntel", "6", "143"): "Intel Xeon (Sapphire Rapids)"}.get(
               (m["vendor"], m["family"], m["model"]), f"{m['vendor']} family {m['family']} model {m['model']}")
    return f"{cpu}, {m['cloud']} {m['region']}"


def _independent_table(s: dict) -> str:
    def rng(xs):
        return f"{xs[0]:,}" if len(xs) == 1 else f"{xs[0]:,}–{xs[-1]:,}"

    def cell(xs):
        return " / ".join(f"{x:.1f}" for x in xs)

    rows = ["| proof (padded, LEZ v0.4.0) | 8 CPUs: `execute_and_prove` (s), each run | median | release candidates' "
            "median (s) | user cycles proven (segments) | LEZ's circuit: user cycles | its segments (cycles with padding) "
            "| peak GiB, r0vm RSS / container | receipt (B) | transaction (B) | settled, receipt verified |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for label, p in s["proofs"].items():
        rows.append(
            f"| {label} | {cell(p['execute_and_prove_s'])} | {p['median_s']} | "
            f"{p['release_candidates_padded_median_s_8cpu']} ({p['over_release_candidates']}×) | "
            f"{rng(p['user_cycles'])} ({'/'.join(map(str, p['segments']))}) | {rng(p['circuit_user_cycles'])} | "
            f"{', '.join(f'{a} ({b:,})' for a, b in p['circuit_segments_total_cycles'])} | "
            f"{p['peak_rss_gib']:.2f} / {p['peak_container_gib']:.2f} | {rng(p['receipt_bytes'])} | "
            f"{rng(p['tx_bytes'])} | {p['settled_with_receipt_verified']} of {p['of']} |")
    if s.get("at_16_cpus"):
        rows += ["", "| proof (padded, LEZ v0.4.0) | 16 CPUs: `execute_and_prove` (s), each run | median | release "
                 "candidates' median (s) | LEZ's circuit: user cycles | peak GiB, r0vm RSS / container | receipt (B) | "
                 "transaction (B) | settled, receipt verified |",
                 "|---|---|---:|---:|---:|---:|---:|---:|---|"]
        for label, p in s["at_16_cpus"].items():
            rows.append(
                f"| {label} | {cell(p['execute_and_prove_s'])} | {p['median_s']} | "
                f"{p['release_candidates_padded_median_s_16cpu']} ({p['over_release_candidates']}×) | "
                f"{rng(p['circuit_user_cycles'])} | "
                f"{p['peak_rss_gib']:.2f} / {p['peak_container_gib']:.2f} | {rng(p['receipt_bytes'])} | "
                f"{rng(p['tx_bytes'])} | {p['settled_with_receipt_verified']} of {p['of']} |")
    rows += ["", "| container (job, run) | CPUs | CPU, cloud region | r0vm | `execute_and_prove` (s) | tamper: settle exit |",
             "|---|---:|---|---|---|---|"]
    for r in s["runs"]:
        times = "; ".join(f"{p['label']} {p['execute_and_prove_s']:.1f}" for p in r["proofs"])
        rows.append(f"| `{r['container']}` run {r['run']} | {r['machine']['nproc']} | {_short_machine(r['machine'])} | "
                    f"{r['r0vm']} | {times} | {r['tamper'] or '–'} |")
    return "\n".join(rows)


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


@check(id="lez040-run-device", family="record", mode="offline", needs=("python3",), evidence=(312,),
       title="LEZ v0.4.0's device proofs at the declared minimum: real proofs, verified, summarized and pinned",
       what=f"{RECORD}/: each container's binaries, prover and limits; each run's exit, settlement and tamper refusal; "
            f"the proven transactions; summary.json and README.md's tables; {SUITE}'s v0.4.0 pins",
       against=f"the containers' own records, raw proof/session logs, the v0.4.0 guests' ids ({IDS}), and the release "
               "candidates' independently recorded figures",
       inputs=(RECORD, f"{RC}/summary-pad.json", IDS, SUITE))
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
    summary = _independent_summary(root, job_dirs)
    committed = json.loads((root / RECORD / "summary.json").read_text())
    if committed != summary:
        problems.append(f"{RECORD}/summary.json is not independently recomputed from the raw runs")
    readme = (root / RECORD / "README.md").read_text()
    if _independent_table(summary) not in readme:
        problems.append(f"{RECORD}/README.md does not hold the independently recomputed summary's tables")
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
