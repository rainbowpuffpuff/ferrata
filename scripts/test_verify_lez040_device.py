#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_lez040_device (offline, standard library only).

`lez040-run-device` passes on the repository and on a copy of just its declared inputs. Each later case alters exactly
one recorded or stated value of that copy and requires FAIL with a diagnostic naming the difference. Copies stay under
.scratch/verify-lez040-device-tests/.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lez040_device  # noqa: E402 - registers the check
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lez040-device-tests"
CID = "lez040-run-device"
RECORD = Path(checks_lez040_device.RECORD)
SUITE = Path(checks_lez040_device.SUITE)


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) < 1:
        raise AssertionError(f"tamper target {path}: no {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _edit_json(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


class Lez040DeviceTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY[CID]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        for rel in sorted(set(self.check.inputs)):
            source, target = ROOT / rel, self.tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        jobs = [d for d in sorted((self.tmp / RECORD).glob("runs/*/*"))
                if json.loads((d / "container.json").read_text()).get("nproc") == "8"]
        self.attest = next(d for d in jobs if d.name == "attest-pad")
        self.bridge = next(d for d in jobs if d.name == "bridge-pad")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_on(self, root: Path):
        return run_check(self.check, Ctx(root=root, git_dir=ROOT, cache=root / ".scratch"))

    def assert_fails(self, fragment: str):
        r = self.run_on(self.tmp)
        detail = "\n".join(r.lines)
        self.assertEqual(r.status, "FAIL", f"expected FAIL naming {fragment!r}, got {r.status}: {detail}")
        self.assertIn(fragment, detail)

    def test_01_passes_on_the_repository(self):
        r = self.run_on(ROOT)
        self.assertEqual(r.status, "PASS", "\n".join(r.lines))

    def test_02_passes_on_a_copy_of_its_inputs(self):
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "PASS", "\n".join(r.lines))

    def test_03_metadata(self):
        self.assertEqual(self.check.mode, "offline")
        self.assertTrue(self.check.id.startswith("lez040-"))
        self.assertIn(str(RECORD), self.check.inputs)

    def test_10_a_dev_mode_container_fails(self):
        _edit_json(self.attest / "container.json", lambda c: c["env_set"].update(RISC0_DEV_MODE="1"))
        self.assert_fails("RISC0_DEV_MODE is not 0")

    def test_11_another_prover_fails(self):
        _edit_json(self.bridge / "container.json", lambda c: c.update(r0vm_version="risc0-r0vm 3.0.5"))
        self.assert_fails("not r0vm 3.1.0")

    def test_12_a_quota_unlike_its_cpu_count_fails(self):
        _edit_json(self.attest / "container.json", lambda c: c["cgroup"].update({"cpu/cpu.cfs_quota_us": "1600000"}))
        self.assert_fails("not 8 or 16 CPUs requested and held")

    def test_12b_another_memory_limit_fails(self):
        _edit_json(self.bridge / "container.json", lambda c: c["cgroup"].update(
            {"memory/memory.limit_in_bytes": str(32 << 30)}))
        self.assert_fails("with a 16 GiB limit")

    def test_13_another_bridge_image_fails(self):
        _edit_json(self.bridge / "container.json",
                   lambda c: c.update(image_ids=c["image_ids"].replace("bridge image 7e", "bridge image 7f")))
        self.assert_fails("ferrata_bridge's")

    def test_13b_no_container_at_the_minimum_fails(self):
        for d in sorted((self.tmp / RECORD).glob("runs/*/attest-pad")):
            if json.loads((d / "container.json").read_text()).get("nproc") == "8":
                shutil.rmtree(d)
        self.assert_fails("no container at the declared minimum (8 CPUs)")

    def test_13c_four_effective_cpus_fail(self):
        _edit_json(self.attest / "container.json", lambda c: c["cgroup"].update({"cpu/cpu.cfs_period_us": "200000"}))
        self.assert_fails("not 8 or 16 CPUs requested and held")

    def test_13d_another_declared_memory_fails(self):
        _edit_json(self.bridge / "container.json", lambda c: c["declared"].update(modal_memory_mib_request_and_limit=32768))
        self.assert_fails("not 8 or 16 CPUs requested and held")

    def test_13e_a_missing_run_fails(self):
        shutil.rmtree(next(d for d in sorted((self.tmp / RECORD).glob("runs/cpu8-b/attest-pad/run-2"))))
        self.assert_fails("the record states")

    def test_13f_a_panic_in_a_finished_run_fails(self):
        f = self.attest / "run-1" / "prove.log"
        f.write_text(f.read_text(errors="replace") + "thread 'main' panicked at harness/src/bin/prove_attest.rs: x\n")
        self.assert_fails("'panicked at' in a run that says it finished")

    def test_13g_gnu_time_disagreeing_fails(self):
        _edit_json(self.bridge / "run-1" / "run.json", lambda r: r["gnu_time"].update(exit_status="1"))
        self.assert_fails("GNU time 1")

    def test_13h_another_r0vm_fails(self):
        _edit_json(self.attest / "container.json", lambda c: c.update(r0vm_sha256="0" * 64))
        self.assert_fails("r0vm sha256")

    def test_13i_a_stage_manifest_not_the_boxs_fails(self):
        _edit_json(self.bridge / "container.json", lambda c: c["manifest"].update(ferrata_commit="0" * 40))
        self.assert_fails("its stage manifest is none of those")

    def test_13j_the_boxs_binary_hash_differing_fails(self):
        f = self.tmp / RECORD / "box" / "stage.log"
        text = f.read_text()
        line = next(l for l in text.splitlines() if l.endswith("  bridge/prove_bridge"))
        f.write_text(text.replace(line, "0" * 64 + "  bridge/prove_bridge"))
        self.assert_fails("bridge/prove_bridge sha256")

    def test_13k_memory_figures_unlike_the_raw_logs_fail(self):
        _edit_json(self.attest / "run-1" / "run.json", lambda r: r["gnu_time"].update(max_rss_kib="4825612"))
        self.assert_fails("is not prove.log's")

    def test_13l_sampled_maxima_unlike_samples_csv_fail(self):
        _edit_json(self.bridge / "run-1" / "run.json",
                   lambda r: r["sampled"]["max"].update(cgroup_current_bytes=r["sampled"]["max"]["cgroup_current_bytes"] // 2))
        self.assert_fails("are not samples.csv's")

    def test_13m_samples_csv_missing_fails(self):
        (self.bridge / "run-2" / "samples.csv").unlink()
        self.assert_fails("are not samples.csv's")

    def test_13n_an_oracle_summarizer_cannot_move_peak_memory_away_from_the_logs(self):
        # Review M5: make the record's own summarizer and all of its products agree on a false figure, while leaving
        # the raw logs alone. Passing its summarizer as the oracle used to accept this; raw recomputation must not.
        f = self.tmp / RECORD / "summarize.py"
        old = '"peak_rss_gib": round(max(int(r["gnu_time"].get("max_rss_kib", 0)) * 1024 for r, _ in got) / GIB, 2),'
        new = old[:-1] + " + 1,"
        self.assertIn(old, f.read_text())
        f.write_text(f.read_text().replace(old, new, 1))
        import subprocess
        for name in ("summarize.py", "summarize_scale.py"):
            source = ROOT / checks_lez040_device.RC / name
            target = self.tmp / checks_lez040_device.RC / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        subprocess.run([sys.executable, "-I", str(f)], check=True, capture_output=True)
        out = subprocess.run([sys.executable, "-I", str(f)], check=True, capture_output=True, text=True).stdout
        readme = self.tmp / RECORD / "README.md"
        text = readme.read_text()
        start = text.index("## Result\n\n") + len("## Result\n\n")
        end = text.index("\n\n`execute_and_prove` is the binary's own timer")
        readme.write_text(text[:start] + out.rstrip("\n") + text[end:])
        self.assert_fails("summary.json is not independently recomputed from the raw runs")

    def test_13o_an_executor_count_unlike_the_pin_fails(self):
        _replace(self.attest / "run-1" / "prove.log", "| 38,835 |", "| 38,836 |")
        self.assert_fails("executor counts")

    def test_13p_a_pins_log_with_a_failure_fails(self):
        _replace(self.tmp / RECORD / "pins" / "dev-mode-rc1.log", "test result: ok. 3 passed; 0 failed",
                 "test result: FAILED. 2 passed; 1 failed")
        self.assert_fails("not the two suites passing")

    def test_13p2_a_failed_run_appended_to_a_pins_log_fails(self):
        f = self.tmp / RECORD / "pins" / "dev-mode-rc1.log"
        f.write_text(f.read_text() + "\ntest result: FAILED. 2 passed; 1 failed; 0 ignored; 0 measured\n")
        self.assert_fails("a failed result beside them")

    def test_13q_a_pins_log_missing_fails(self):
        (self.tmp / RECORD / "pins" / "dev-mode-v040.log").unlink()
        self.assert_fails("not the two suites passing")

    def test_13r_a_record_row_the_pins_log_did_not_print_fails(self):
        _replace(self.tmp / SUITE, 'Some(row("1,733,606-1,734,063", "2", "2,097,152"',
                 'Some(row("1,733,606-1,734,064", "2", "2,097,152"')
        self.assert_fails("BURN_CIRCUIT_PADDED")

    def test_13s_the_attestation_image_ids_fail(self):
        _edit_json(self.attest / "container.json",
                   lambda c: c.update(image_ids=c["image_ids"].replace("program image 95", "program image 96")))
        self.assert_fails("ferrata_lez's")

    def test_13t_the_stage_hash_check_fails(self):
        _edit_json(self.attest / "container.json", lambda c: c.update(input_hashes_equal_manifest=False))
        self.assert_fails("the stage's files are not its manifest's")

    def test_13u_the_refusal_text_missing_fails(self):
        _replace(self.bridge / "run-1" / "tampered-tx-claim.borsh.log", "Invalid privacy preserving execution circuit proof",
                 "something else")
        self.assert_fails("was not refused")

    def test_13v_a_proof_line_unlike_prove_log_fails(self):
        f = next(d for d in sorted((self.tmp / RECORD).glob("runs/cpu8-b/attest-pad/run-2")))
        _edit_json(f / "run.json", lambda r: r.update(proof_lines=[l.replace("execute_and_prove 885.2 s", "execute_and_prove 1.0 s")
                                                                   for l in r["proof_lines"]]))
        self.assert_fails("run.json's proof lines are not prove.log's")

    def test_13w_a_run_number_unlike_its_directory_fails(self):
        f = next(d for d in sorted((self.tmp / RECORD).glob("runs/cpu8-b/attest-pad/run-1")))
        _edit_json(f / "run.json", lambda r: r.update(run=2))
        self.assert_fails("its directory is run 1")

    def test_14_a_failed_settlement_fails(self):
        _edit_json(self.bridge / "run-1" / "run.json", lambda r: r.update(settle_exit=1))
        self.assert_fails("settle exit 1")

    def test_15_an_accepted_tampered_transaction_fails(self):
        _edit_json(self.attest / "run-1" / "run.json", lambda r: r["tamper"][0].update(settle_exit=0))
        self.assert_fails("was not refused")

    def test_16_a_proven_transaction_cut_short_fails(self):
        f = self.bridge / "run-1" / "tx-burn.borsh"
        f.write_bytes(f.read_bytes()[:-1])
        self.assert_fails("tx-burn.borsh")

    def test_17_the_settlement_line_missing_fails(self):
        _replace(self.attest / "run-1" / "settle.log", "(receipt verified)", "(receipt not checked)")
        self.assert_fails("SETTLED FROM tx-attest.borsh (receipt verified)")

    def test_20_a_summary_figure_fails(self):
        _edit_json(self.tmp / RECORD / "summary.json",
                   lambda s: s["proofs"]["private burn"].update(median_s=s["proofs"]["private burn"]["median_s"] + 1))
        self.assert_fails("summary.json is not independently recomputed from the raw runs")

    def test_21_a_readme_table_number_fails(self):
        s = json.loads((ROOT / RECORD / "summary.json").read_text())
        tx = s["proofs"]["private claim"]["tx_bytes"][0]
        _replace(self.tmp / RECORD / "README.md", f"| {tx:,} |", f"| {tx + 1:,} |")
        self.assert_fails("README.md does not hold the independently recomputed summary's tables")

    def test_30_a_padded_pin_fails(self):
        s = json.loads((ROOT / RECORD / "summary.json").read_text())
        tx = s["proofs"]["private attestation"]["tx_bytes"][0]
        old = f"ATTEST_PADDED: (usize, usize) = (PROOF, {tx:_});"
        _replace(self.tmp / SUITE, old, old.replace(f"{tx:_}", f"{tx + 1:_}"))
        self.assert_fails("ATTEST_PADDED")

    def test_31_a_transition_pin_fails(self):
        _replace(self.tmp / SUITE, "pub(super) const BURN_TRANSITION: (u64, usize, u64) = (29_604,",
                 "pub(super) const BURN_TRANSITION: (u64, usize, u64) = (29_605,")
        self.assert_fails("BURN_TRANSITION")

    def test_32_the_proof_size_pin_fails(self):
        _replace(self.tmp / SUITE, "const PROOF: usize = 223_047;", "const PROOF: usize = 223_048;")
        self.assert_fails("v040's PROOF")


if __name__ == "__main__":
    unittest.main(verbosity=2)
