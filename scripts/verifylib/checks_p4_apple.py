"""Offline verification of RFP-021 P.4 Apple Silicon/laptop hop records.

No raw proof is re-proven here. The two exact cases, real-proof/settlement lines, commands, machine facts,
wall-clock values, BSD time -l peak RSS and sampled r0vm peak are independently re-read from each record.
A checkout without a downloaded record is a SKIP, not evidence of a Mac measurement.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .core import CheckFailed, Skipped, check

RECORDS = "lez/results/p4-apple-hops"
SCHEMA = "ferrata-p4-apple-hops/v1"
CASES = (("hops-1", 1, "bare"), ("hops-2-wallet", 2, "wallet"))
HEADER = re.compile(r"^consumer image ([0-9a-f]{64}); program image ([0-9a-f]{64}); mode: real proof \(r0vm\); "
                    r"hops (\d+); shape (bare|wallet)$", re.MULTILINE)
PROOF = re.compile(r"^REAL PROOF, receipt verified at settlement: execute_and_prove ([\d.]+) s "
                   r"\(prove \+ settle ([\d.]+) s\); receipt ([\d,]+) bytes; transaction ([\d,]+) bytes$",
                   re.MULTILINE)
BSD_REAL = re.compile(r"^([\d.]+) real\s+[\d.]+ user\s+[\d.]+ sys$", re.MULTILINE)
BSD_RSS = re.compile(r"^\s*(\d+)\s+maximum resident set size$", re.MULTILINE)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def expect(problems: list, condition: bool, message: str) -> None:
    if not condition:
        problems.append(message)


def same(problems: list, where: Path, field: str, actual, recorded) -> None:
    if actual != recorded:
        problems.append(f"{where}: {field}: re-derived {actual!r}, record says {recorded!r}")


def check_record(directory: Path) -> tuple[list, list]:
    problems, lines = [], []
    record = read_json(directory / "record.json")
    same(problems, directory / "record.json", "schema", SCHEMA, record.get("schema"))
    machine = record.get("machine") or {}
    machine_text = (directory / "machine.txt").read_text(encoding="utf-8")
    for field in ("chip", "model", "cores", "memory_bytes", "macos"):
        expect(problems, f"{field}: {machine.get(field)}" in machine_text,
               f"{directory / 'machine.txt'}: does not corroborate record machine.{field}={machine.get(field)!r}")
    same(problems, directory / "record.json", "machine.system", "Darwin", machine.get("system"))
    same(problems, directory / "record.json", "machine.architecture", "arm64", machine.get("architecture"))
    expect(problems, isinstance(machine.get("memory_bytes"), int) and machine["memory_bytes"] > 0,
           f"{directory / 'record.json'}: machine.memory_bytes must be positive")
    if machine.get("machine_kind") == "laptop":
        expect(problems, machine.get("is_laptop") is True and str(machine.get("model", "")).lower().startswith("macbook"),
               f"{directory / 'record.json'}: a laptop record needs a MacBook model, not {machine.get('model')!r}")
    runs = record.get("runs")
    expect(problems, isinstance(runs, list) and len(runs) == 2,
           f"{directory / 'record.json'}: exactly two runs are required")
    if not isinstance(runs, list) or len(runs) != 2:
        return problems, lines
    commands = read_json(directory / "commands.json")
    same(problems, directory / "commands.json", "build command", record.get("build", {}).get("command"), commands[0])
    for index, (run, (name, hops, shape)) in enumerate(zip(runs, CASES)):
        raw = directory / "runs" / name
        same(problems, raw, "name", name, run.get("name"))
        log = (raw / "prove.log").read_text(encoding="utf-8", errors="replace")
        command = read_json(raw / "command.json")
        result = read_json(raw / "result.json")
        header = HEADER.search(log)
        proof = PROOF.search(log)
        real = BSD_REAL.search(log)
        rss = BSD_RSS.search(log)
        expect(problems, "DEV MODE: fake receipt" not in log and "DRY RUN, NOT A PROOF" not in log,
               f"{raw / 'prove.log'}: not a real proof")
        expect(problems, header is not None, f"{raw / 'prove.log'}: real-proof header absent or malformed")
        expect(problems, proof is not None, f"{raw / 'prove.log'}: verified settlement/proof timing absent or malformed")
        expect(problems, real is not None and rss is not None, f"{raw / 'prove.log'}: BSD time -l lines absent")
        if header:
            expect(problems, (int(header.group(3)), header.group(4)) == (hops, shape),
                   f"{raw / 'prove.log'}: requested {hops} hops/{shape}, raw header says "
                   f"{header.group(3)} hops/{header.group(4)}")
            same(problems, raw, "hops", int(header.group(3)), run.get("hops"))
            same(problems, raw, "shape", header.group(4), run.get("shape"))
        else:
            same(problems, raw, "hops", hops, run.get("hops"))
            same(problems, raw, "shape", shape, run.get("shape"))
        # The first case intentionally has no --shape argument: bare is the actual binary default. The second names it.
        wanted = ["target/debug/prove_vault_claim", "--hops", str(hops)]
        if shape == "wallet":
            wanted += ["--shape", "wallet"]
        expect(problems, len(command) == len(wanted) + 2 and command[:len(wanted)] == wanted and
               command[-2] == "--tx-out" and command[-1].endswith("/tx-claim.borsh"),
               f"{raw / 'command.json'}: not the requested command plus --tx-out: {command!r}")
        same(problems, raw, "command.json", command, run.get("command"))
        expect(problems, len(commands) > index + 1 and commands[index + 1] == command,
               f"{directory / 'commands.json'}: run {name} differs from its raw command.json")
        same(problems, raw, "prove exit", result.get("exit_code"), run.get("exit_code"))
        same(problems, raw, "prove exit success", 0, result.get("exit_code"))
        same(problems, raw, "settlement verified", True, run.get("settlement_verified"))
        for field in ("started_utc", "ended_utc"):
            same(problems, raw, field, result.get(field), run.get(field))
        same(problems, raw, "wall_s", result.get("wall_s"), run.get("wall_s"))
        if proof:
            same(problems, raw, "execute_and_prove_s", float(proof.group(1)), run.get("execute_and_prove_s"))
        if real:
            same(problems, raw, "time_real_s", float(real.group(1)), run.get("time_real_s"))
        if rss:
            same(problems, raw, "max_rss_bytes", int(rss.group(1)), run.get("max_rss_bytes"))
        with (raw / "memory.csv").open(encoding="utf-8", newline="") as fh:
            samples = list(csv.DictReader(fh))
        expect(problems, bool(samples), f"{raw / 'memory.csv'}: no samples")
        if samples:
            try:
                peak = max(int(row["r0vm_rss_kib"]) for row in samples) * 1024
                same(problems, raw, "r0vm_peak_rss_bytes", peak, run.get("r0vm_peak_rss_bytes"))
                expect(problems, peak > 0, f"{raw / 'memory.csv'}: r0vm RSS peak is zero")
            except (KeyError, TypeError, ValueError) as error:
                problems.append(f"{raw / 'memory.csv'}: invalid RSS sample: {error}")
        lines.append(f"{directory.parent.name}/{directory.name} {name}: {run.get('execute_and_prove_s')} s proof, "
                     f"{run.get('wall_s')} s wall, max RSS {run.get('max_rss_bytes')} B, sampled r0vm "
                     f"{run.get('r0vm_peak_rss_bytes')} B ({shape})")
    lines.insert(0, f"{directory}: {machine.get('chip')}, {machine.get('model')}, {machine.get('cores')} cores, "
                    f"{machine.get('memory_bytes')} B, {machine.get('machine_kind')}; commands and raw figures re-derived")
    return problems, lines


@check(id="p4-apple-hops", family="record", mode="offline", tier="tests", rows=("RFP-021 P.4",), evidence=(319,),
       title="Apple Silicon and MacBook private claims at one and two hops, from downloaded raw records",
       what="the exact hops-1 bare and hops-2 wallet commands, real-proof receipt verification, machine identity, "
            "proof and wall times, BSD maximum RSS and sampled r0vm peak RSS for every collected machine independently",
       against=f"{RECORDS}/*/record.json with its commands, machine.txt, prove.log, result.json and memory.csv",
       inputs=(f"{RECORDS}/README.md", RECORDS, "bench/perf/p4_apple_hops.py"))
def p4_apple_hops(ctx):
    root = ctx.path(RECORDS)
    records = sorted(p.parent for p in root.glob("*/record.json"))
    if not records:
        raise Skipped(f"no collected record under {RECORDS}/*/record.json; dispatch macos.yml p4-hops-apple or run "
                      "bench/perf/p4_apple_hops.py --machine-kind laptop, and install the artifact as its README says")
    all_problems, lines = [], []
    for directory in records:
        try:
            problems, run_lines = check_record(directory)
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
            problems, run_lines = [f"{directory}: record cannot be read: {error}"], []
        all_problems += problems
        lines += run_lines
    if all_problems:
        raise CheckFailed("\n".join(all_problems))
    return lines
