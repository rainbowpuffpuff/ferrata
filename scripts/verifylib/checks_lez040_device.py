"""LEZ v0.4.0's device proofs at the declared minimum (lez/results/v0.4.0/p4-minimum/), re-read offline.

The record holds what lez/results/p4-minimum/minimum.py wrote in containers held to 8 CPUs and 16 GiB (runs/<tag>/<job>/:
container.json, run-N/run.json, prove.log, settle.log, samples.csv, tampered-*.log and the proven transactions), the
build box's logs of the binaries it proved with (box/), summary.json (summarize.py's tables) and README.md.
`lez040-run-device` checks, from those files alone:

- each container ran the stage's binaries (its own hash check of the stage against the stage's MANIFEST.json), r0vm
  3.1.0 as the prover, real proofs (RISC0_DEV_MODE 0), 8 or 16 CPUs (its CPU count equal to its cgroup's quota) and a
  16 GiB limit, at least one container of each job at 8 CPUs (the declared minimum), and the
  image ids the binaries reported are this tree's v0.4.0 guests' (lez/results/v0.4.0/ids-v0.4.0.tsv: ferrata_consumer
  and ferrata_lez for the attestation, ferrata_bridge for the claim and burn);
- every run exited 0 and settled each of its transactions with the receipt verified (LEZ's settlement, exit 0, its
  "SETTLED FROM ... (receipt verified)" line naming the transaction's receipt and size); in run 1 each transaction with
  one flipped bit was refused (a non-zero exit, LEZ's "Invalid privacy preserving execution circuit proof");
- each proven transaction in the record is the size and sha256 its run.json states and the size its prove.log states;
- summary.json is what the logs give (summarize.py's own computation, re-run here over this tree's files);
- README.md holds summarize.py's tables of that summary, byte for byte;
- lez/harness/tests/device_workload.rs's v0.4.0 pins are the record's: `PROOF` the receipts' size, the padded pairs'
  transaction bytes the proven transactions' sizes, the transitions' (user cycles, segments, cycles with padding) the
  proven sessions'.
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
CPU_QUOTAS, MEMORY_LIMIT = {"8": "800000", "16": "1600000"}, "17179869184"  # CPUs of 100,000 us each; 16 GiB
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
    seen = {job: 0 for job in JOBS}
    minimum = {job: 0 for job in JOBS}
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
        if (CPU_QUOTAS.get(cpus), MEMORY_LIMIT) != (cg.get("cpu/cpu.cfs_quota_us"), cg.get("memory/memory.limit_in_bytes")):
            problems.append(f"{rel}/container.json: not 8 or 16 CPUs held by its quota with a 16 GiB limit ({cpus}, "
                            f"{cg.get('cpu/cpu.cfs_quota_us')}, {cg.get('memory/memory.limit_in_bytes')})")
        elif cpus == "8":
            minimum[job] += 1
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
            if r.get("exit_code") != 0 or r.get("settle_exit") != 0:
                problems.append(f"{where}: prove exit {r.get('exit_code')}, settle exit {r.get('settle_exit')}")
            settle = (rd / "settle.log").read_text(errors="replace")
            prove = (rd / "prove.log").read_text(errors="replace")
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
            if r.get("run") == 1:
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
    fail_if(problems, "the device record's summary and the suite's pins")
    for label, p in summary["proofs"].items():
        lines.append(f"{label}: {len(p['execute_and_prove_s'])} real proofs, median {p['median_s']} s at 8 CPUs "
                     f"(the release candidates' {p['release_candidates_padded_median_s_8cpu']} s), circuit "
                     f"{'/'.join(f'{x:,}' for x in p['circuit_user_cycles'])} cycles, peak {p['peak_rss_gib']} GiB, "
                     f"receipt {p['receipt_bytes'][0]:,} B, transaction {p['tx_bytes'][0]:,} B, "
                     f"{p['settled_with_receipt_verified']} of {p['of']} settled with the receipt verified")
    lines.append(f"{SUITE}'s v0.4.0 pins are the record's (PROOF, the padded transactions, the proven transitions)")
    return lines
