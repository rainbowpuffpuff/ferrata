#!/usr/bin/env python3
"""Tests of the Apple P.4 recorder/parser and independent verifier; no macOS or proving needed.

The raw lines use the formats prove_vault_claim, /usr/bin/time -l and the memory sampler emit.
Every tamper case changes raw evidence independently of record.json and must fail. Scratch stays in
.scratch/verify-p4-apple-tests/. Run: python3 -I scripts/test_verify_p4_apple.py.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "bench/perf"))

import p4_apple_hops as recorder  # noqa: E402
from verifylib import checks_p4_apple as checker  # noqa: E402
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-p4-apple-tests"
RECORDS = Path(checker.RECORDS)


def json_write(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def raw_record(root: Path, name: str, *, laptop=False) -> Path:
    """A complete two-run record. Values are synthetic test vectors, explicitly not performance measurements."""
    directory = root / RECORDS / name
    directory.mkdir(parents=True)
    chip, model, kind = ("Apple M2", "MacBookAir15,3", "laptop") if laptop else ("Apple M1", "Macmini9,1", "github-hosted")
    machine = {"chip": chip, "model": model, "cores": 8, "memory_bytes": 17179869184, "macos": "15.8",
               "kernel": "Darwin 24.6.0 arm64", "system": "Darwin", "architecture": "arm64",
               "machine_kind": kind, "is_laptop": laptop}
    (directory / "machine.txt").write_text("\n".join(
        [f"{key}: {machine[key]}" for key in ("chip", "model", "cores", "memory_bytes", "macos")]) + "\n")
    runs = []
    commands = [["cargo", "build", "-p", "harness", "--locked", "--bin", "prove_vault_claim"]]
    for case, hops, shape, proof_s, wall_s, rss, peak_kib in (
            ("hops-1", 1, "bare", 601.2, 603.125, 9_900_000_000, 8_100_000),
            ("hops-2-wallet", 2, "wallet", 902.3, 904.250, 10_100_000_000, 8_200_000)):
        raw = directory / "runs" / case
        raw.mkdir(parents=True)
        suffix = [] if shape == "bare" else ["--shape", "wallet"]
        command = ["target/debug/prove_vault_claim", "--hops", str(hops), *suffix, "--tx-out", str(raw / "tx-claim.borsh")]
        commands.append(command)
        json_write(raw / "command.json", command)
        (raw / "command.txt").write_text("synthetic command vector\n")
        header = (f"consumer image {'a' * 64}; program image {'b' * 64}; mode: real proof (r0vm); "
                  f"hops {hops}; shape {shape}")
        proof = (f"REAL PROOF, receipt verified at settlement: execute_and_prove {proof_s} s "
                 f"(prove + settle {proof_s + 0.1:.1f} s); receipt 239,551 bytes; transaction 255,976 bytes")
        (raw / "prove.log").write_text(f"{header}\n{proof}\n{wall_s:.3f} real 4000.00 user 100.00 sys\n"
                                       f"       {rss}  maximum resident set size\n")
        json_write(raw / "result.json", {"exit_code": 0, "wall_s": wall_s,
                                        "started_utc": "2026-11-30T00:00:00Z", "ended_utc": "2026-11-30T00:20:00Z"})
        (raw / "memory.csv").write_text("unix_s,r0vm_rss_kib,host_rss_kib,pages_free,pages_active,pages_inactive,"
                                        "pages_wired,pages_compressor,swapouts\n"
                                        f"1.000,{peak_kib - 10},100,1,2,3,4,5,0\n2.000,{peak_kib},101,1,2,3,4,5,0\n")
        # The recorder reads the real raw formats. The verifier below is separate code, not parse_run's echo.
        runs.append({"name": case, **recorder.parse_run(raw)})
    record = {"schema": recorder.SCHEMA, "created_utc": "2026-11-30T00:20:00Z", "machine": machine,
              "source": {"note": "synthetic verifier test; not a performance measurement"},
              "build": {"command": commands[0], "log": "build.log", "image_ids": "image-ids.txt"}, "runs": runs}
    json_write(directory / "commands.json", commands)
    json_write(directory / "record.json", record)
    return directory


class AppleHopRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def fixture(self, *, laptop=False) -> tuple[tempfile.TemporaryDirectory, Path, Path]:
        temporary = tempfile.TemporaryDirectory(dir=SCRATCH)
        root = Path(temporary.name)
        directory = raw_record(root, "laptop" if laptop else "github", laptop=laptop)
        return temporary, root, directory

    def result(self, root: Path):
        return run_check(REGISTRY["p4-apple-hops"], Ctx(root=root, git_dir=ROOT))

    def test_01_no_record_is_a_skip_never_a_mac_measurement(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as temporary:
            root = Path(temporary)
            (root / RECORDS).mkdir(parents=True)
            result = self.result(root)
        self.assertEqual(result.status, "SKIP")
        self.assertIn("no collected record", " ".join(result.lines))
        self.assertEqual(REGISTRY["p4-apple-hops"].tier, "tests", "default --all --strict must not demand an uncollected run")

    def test_02_parser_reads_actual_raw_formats_and_verifier_passes(self):
        temporary, root, _ = self.fixture()
        with temporary:
            result = self.result(root)
        self.assertEqual(result.status, "PASS", result.lines)
        self.assertTrue(any("601.2 s proof" in line for line in result.lines), result.lines)
        self.assertTrue(any("902.3 s proof" in line for line in result.lines), result.lines)

    def test_03_a_laptop_record_is_separate_and_requires_macbook_hardware(self):
        temporary, root, _ = self.fixture(laptop=True)
        with temporary:
            result = self.result(root)
        self.assertEqual(result.status, "PASS", result.lines)
        self.assertTrue(any("Apple M2, MacBookAir15,3" in line and "laptop" in line for line in result.lines))

    def altered(self, edit, contains: str, *, laptop=False):
        temporary, root, directory = self.fixture(laptop=laptop)
        with temporary:
            edit(directory)
            result = self.result(root)
        self.assertEqual(result.status, "FAIL", result.lines)
        self.assertIn(contains.casefold(), "\n".join(result.lines).casefold(), result.lines)

    def test_11_changed_proof_time_fails(self):
        self.altered(lambda d: (d / "runs/hops-1/prove.log").write_text(
            (d / "runs/hops-1/prove.log").read_text().replace("601.2 s", "601.3 s")), "execute_and_prove_s")

    def test_12_changed_bsd_peak_rss_fails(self):
        self.altered(lambda d: (d / "runs/hops-1/prove.log").write_text(
            (d / "runs/hops-1/prove.log").read_text().replace("9900000000", "9900000001")), "max_rss_bytes")

    def test_13_changed_sampled_peak_fails(self):
        self.altered(lambda d: (d / "runs/hops-2-wallet/memory.csv").write_text(
            (d / "runs/hops-2-wallet/memory.csv").read_text().replace("8200000,101", "8200001,101")),
            "r0vm_peak_rss_bytes")

    def test_14_changed_wall_time_fails(self):
        def edit(directory):
            path = directory / "runs/hops-1/result.json"
            value = json.loads(path.read_text())
            value["wall_s"] += 1
            json_write(path, value)
        self.altered(edit, "wall_s")

    def test_15_wallet_shape_downgraded_in_raw_log_fails(self):
        self.altered(lambda d: (d / "runs/hops-2-wallet/prove.log").write_text(
            (d / "runs/hops-2-wallet/prove.log").read_text().replace("hops 2; shape wallet", "hops 2; shape bare")),
            "shape")

    def test_16_exact_wallet_command_is_required(self):
        def edit(directory):
            path = directory / "runs/hops-2-wallet/command.json"
            command = json.loads(path.read_text())
            command.remove("--shape")
            command.remove("wallet")
            json_write(path, command)
        self.altered(edit, "requested command")

        def edit_top_level(directory):
            path = directory / "commands.json"
            commands = json.loads(path.read_text())
            commands[2] = list(commands[1])
            json_write(path, commands)
        self.altered(edit_top_level, "differs from its raw command")

    def test_17_laptop_label_cannot_turn_a_mac_mini_into_a_laptop(self):
        def edit(directory):
            (directory / "machine.txt").write_text((directory / "machine.txt").read_text().replace("MacBookAir15,3", "Macmini9,1"))
            path = directory / "record.json"
            record = json.loads(path.read_text())
            record["machine"]["model"] = "Macmini9,1"
            record["machine"]["is_laptop"] = False
            json_write(path, record)
        self.altered(edit, "MacBook", laptop=True)

    def test_18_runner_refuses_to_overwrite_a_record_before_platform_work(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as temporary:
            with self.assertRaisesRegex(RuntimeError, "refusing to overwrite"):
                recorder.measure(Path(temporary), "github-hosted")


if __name__ == "__main__":
    unittest.main(verbosity=2)
