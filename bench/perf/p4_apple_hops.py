#!/usr/bin/env python3
"""Measure the two RFP-021 P.4 Apple Silicon hop cases on this Mac.

Usage, after fetching LEZ's pinned sources and installing LEZ's RISC Zero 3.0.5 tools:

  python3 -I bench/perf/p4_apple_hops.py OUT --machine-kind github-hosted
  python3 -I bench/perf/p4_apple_hops.py OUT --machine-kind laptop

The laptop form refuses a machine which does not identify itself as a MacBook. OUT must not exist.
The commands are exactly prove_vault_claim --hops 1 (its default shape is bare), and --hops 2
--shape wallet; --tx-out only retains the proven transaction. Real proofs are settled in the same
binary invocation. The record keeps commands, raw logs, wall times, /usr/bin/time -l peak RSS and a
2-second r0vm/vm_stat sampler. No network, wallet or signing key is used after the build.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "ferrata-p4-apple-hops/v1"
CASES = (("hops-1", 1, None), ("hops-2-wallet", 2, "wallet"))
PROOF = re.compile(r"REAL PROOF, receipt verified at settlement: execute_and_prove ([\d.]+) s")
HEADER = re.compile(r"^consumer image [0-9a-f]{64}; program image [0-9a-f]{64}; mode: real proof \(r0vm\); "
                    r"hops (\d+); shape (bare|wallet)$", re.MULTILINE)
BSD_REAL = re.compile(r"^([\d.]+) real\s+[\d.]+ user\s+[\d.]+ sys$", re.MULTILINE)
BSD_RSS = re.compile(r"^\s*(\d+)\s+maximum resident set size$", re.MULTILINE)


def utc(seconds: float | None = None) -> str:
    return datetime.datetime.fromtimestamp(time.time() if seconds is None else seconds,
                                           datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def execute(argv: list[str], *, cwd: Path = ROOT, log: Path | None = None, env: dict | None = None) -> int:
    """Run synchronously, retaining the complete output rather than depending on terminal capture."""
    if log is None:
        return subprocess.run(argv, cwd=cwd, env=env).returncode
    with log.open("w", encoding="utf-8") as fh:
        return subprocess.run(argv, cwd=cwd, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode


def captured(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout.strip()


def machine_facts(kind: str) -> tuple[dict, str]:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError(f"needs native Apple Silicon macOS, not {platform.system()}/{platform.machine()}")
    values = {}
    labels = (("chip", "machdep.cpu.brand_string"), ("model", "hw.model"), ("cores", "hw.ncpu"),
              ("memory_bytes", "hw.memsize"))
    for key, sysctl in labels:
        values[key] = captured(["sysctl", "-n", sysctl])
    values["cores"] = int(values["cores"])
    values["memory_bytes"] = int(values["memory_bytes"])
    values["macos"] = captured(["sw_vers", "-productVersion"])
    values["kernel"] = captured(["uname", "-srm"])
    values["system"] = "Darwin"
    values["architecture"] = "arm64"
    values["machine_kind"] = kind
    is_laptop = values["model"].lower().startswith("macbook")
    values["is_laptop"] = is_laptop
    if kind == "laptop" and not is_laptop:
        raise RuntimeError(f"--machine-kind laptop needs a MacBook; hw.model is {values['model']}")
    lines = [f"{key}: {values[key]}" for key, _ in labels]
    lines += [f"macos: {values['macos']}", f"kernel: {values['kernel']}", f"machine_kind: {kind}",
              f"is_laptop: {str(is_laptop).lower()}", "== system_profiler SPHardwareDataType",
              subprocess.run(["system_profiler", "SPHardwareDataType"], capture_output=True, text=True).stdout]
    return values, "\n".join(lines) + "\n"


class Sampler(threading.Thread):
    def __init__(self, path: Path):
        super().__init__(daemon=True)
        self.path = path
        self.stop_event = threading.Event()

    def run(self):
        with self.path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(("unix_s", "r0vm_rss_kib", "host_rss_kib", "pages_free", "pages_active",
                             "pages_inactive", "pages_wired", "pages_compressor", "swapouts"))
            while not self.stop_event.is_set():
                ps = subprocess.run(["ps", "-axo", "rss=,comm="], capture_output=True, text=True).stdout
                r0vm = host = 0
                for line in ps.splitlines():
                    fields = line.strip().split(None, 1)
                    if len(fields) != 2:
                        continue
                    if fields[1].endswith("/r0vm"):
                        r0vm += int(fields[0])
                    elif fields[1].endswith("/prove_vault_claim"):
                        host += int(fields[0])
                vm = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
                pages = []
                for label in ("Pages free", "Pages active", "Pages inactive", "Pages wired down",
                              "Pages occupied by compressor", "Swapouts"):
                    match = re.search(rf"^{re.escape(label)}:\s*([\d.]+)", vm, re.MULTILINE)
                    pages.append(int(match.group(1).replace(".", "")) if match else 0)
                writer.writerow((f"{time.time():.3f}", r0vm, host, *pages))
                fh.flush()
                self.stop_event.wait(2)


def parse_run(directory: Path) -> dict:
    """Derive a case's figures only from its saved command, logs and sampler output."""
    command = json.loads((directory / "command.json").read_text())
    log = (directory / "prove.log").read_text(errors="replace")
    result = json.loads((directory / "result.json").read_text())
    header = HEADER.search(log)
    proof = PROOF.search(log)
    real = BSD_REAL.search(log)
    rss = BSD_RSS.search(log)
    if not all((header, proof, real, rss)):
        raise ValueError(f"{directory}: real-proof header/time/RSS lines are missing or malformed")
    with (directory / "memory.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    peaks = [int(row["r0vm_rss_kib"]) for row in rows]
    if not peaks:
        raise ValueError(f"{directory}: the memory sampler wrote no samples")
    return {"command": command, "hops": int(header.group(1)), "shape": header.group(2),
            "execute_and_prove_s": float(proof.group(1)), "wall_s": float(result["wall_s"]),
            "time_real_s": float(real.group(1)), "max_rss_bytes": int(rss.group(1)),
            "r0vm_peak_rss_bytes": max(peaks) * 1024, "exit_code": int(result["exit_code"]),
            "settlement_verified": True, "started_utc": result["started_utc"],
            "ended_utc": result["ended_utc"]}


def proven_command(name: str, hops: int, shape: str | None, tx: Path) -> list[str]:
    argv = ["target/debug/prove_vault_claim", "--hops", str(hops)]
    if shape is not None:
        argv += ["--shape", shape]
    return argv + ["--tx-out", str(tx)]


def measure(out: Path, kind: str) -> None:
    if out.exists():
        raise RuntimeError(f"OUT already exists; refusing to overwrite it: {out}")
    machine, machine_text = machine_facts(kind)
    out.mkdir(parents=True)
    (out / "machine.txt").write_text(machine_text)
    env = dict(os.environ, RISC0_DEV_MODE="0", RISC0_INFO="1", RUST_LOG="info", CARGO_TERM_COLOR="never")
    r0vm_home = Path(env.get("RISC0_HOME", str(Path.home() / ".risc0")))
    candidates = sorted(r0vm_home.glob("extensions/v3.0.5-cargo-risczero-*/r0vm"))
    if not candidates:
        raise RuntimeError(f"RISC Zero 3.0.5 r0vm not found below {r0vm_home}")
    r0vm = candidates[0]
    if not os.access(r0vm, os.X_OK):
        raise RuntimeError(f"r0vm is not executable: {r0vm}")
    env["RISC0_SERVER_PATH"] = str(r0vm)
    commands = []
    build = ["cargo", "build", "-p", "harness", "--locked", "--bin", "prove_vault_claim"]
    commands.append(build)
    print("Building prove_vault_claim; full output: build.log", flush=True)
    rc = execute(build, cwd=ROOT / "lez", log=out / "build.log", env=env)
    if rc:
        raise RuntimeError(f"cargo build failed ({rc}); see {out / 'build.log'}")
    binary = ROOT / "lez/target/debug/prove_vault_claim"
    if not binary.is_file():
        target = env.get("CARGO_TARGET_DIR")
        if target:
            binary = Path(target) / "debug/prove_vault_claim"
    if not binary.is_file():
        raise RuntimeError("cargo succeeded but target/debug/prove_vault_claim was not found")
    ids = captured([str(binary), "--image-ids"])
    (out / "image-ids.txt").write_text(ids + "\n")
    source = {"ferrata_commit": captured(["git", "rev-parse", "HEAD"]),
              "ferrata_uncommitted_changes": len(captured(["git", "status", "--porcelain"]).splitlines()),
              "r0vm_version": captured([str(r0vm), "--version"]),
              "r0vm_sha256": captured(["shasum", "-a", "256", str(r0vm)]).split()[0],
              "binary_sha256": captured(["shasum", "-a", "256", str(binary)]).split()[0]}
    runs = []
    for name, hops, shape in CASES:
        directory = out / "runs" / name
        directory.mkdir(parents=True)
        tx = directory / "tx-claim.borsh"
        command = proven_command(name, hops, shape, tx)
        commands.append(command)
        (directory / "command.json").write_text(json.dumps(command, indent=2) + "\n")
        (directory / "command.txt").write_text(shlex.join(command) + "\n")
        sampler = Sampler(directory / "memory.csv")
        started = time.time()
        monotonic = time.monotonic()
        print(f"{utc(started)} {name}: real proof (no output until it ends; log runs/{name}/prove.log)", flush=True)
        sampler.start()
        timed = ["/usr/bin/time", "-l", str(binary), *command[1:]]
        try:
            rc = execute(timed, cwd=ROOT / "lez", log=directory / "prove.log", env=env)
        finally:
            sampler.stop_event.set()
            sampler.join()
        ended = time.time()
        result = {"exit_code": rc, "wall_s": round(time.monotonic() - monotonic, 3),
                  "started_utc": utc(started), "ended_utc": utc(ended)}
        (directory / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        # Even a failure gets a partial, clearly failed result record; the top-level valid record is only complete.
        if rc:
            raise RuntimeError(f"{name} failed ({rc}); see {directory / 'prove.log'}")
        run = parse_run(directory)
        if (run["hops"], run["shape"]) != (hops, shape or "bare"):
            raise RuntimeError(f"{name}: log reports {run['hops']} hops/{run['shape']}, not the requested case")
        runs.append({"name": name, **run})
    record = {"schema": SCHEMA, "created_utc": utc(), "machine": machine, "source": source,
              "build": {"command": build, "log": "build.log", "image_ids": "image-ids.txt"},
              "runs": runs}
    (out / "commands.json").write_text(json.dumps(commands, indent=2) + "\n")
    (out / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    print(f"Wrote {out / 'record.json'}")
    print(json.dumps({"machine": machine, "runs": [{k: r[k] for k in
                     ("name", "hops", "shape", "execute_and_prove_s", "wall_s", "max_rss_bytes",
                      "r0vm_peak_rss_bytes")} for r in runs]}, indent=2))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--machine-kind", choices=("github-hosted", "laptop", "other-mac"), required=True)
    args = parser.parse_args(argv)
    try:
        measure(args.out.resolve(), args.machine_kind)
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"p4_apple_hops.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
