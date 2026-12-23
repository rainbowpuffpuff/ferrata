#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_daemons (offline, standard library only).

The check runs against the real repository, then against a minimal copy holding only its named inputs. Raw record
values, one figure of each run's README and one figure as each document states it (EVIDENCE rows 343 and 344, RFP-022
P.6's status row, docs/performance.md's row) are altered independently; every such copy must FAIL. Copies stay under
.scratch/, never the system tempdir.

    python3 -I scripts/test_verify_daemons.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_daemons  # noqa: E402 - registers the check
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-daemons-tests"
CID = "p6-daemons-resources"
MON, IMP = checks_daemons.MON, checks_daemons.IMP

# (relative path, unique old text, replacement)
TAMPERS = {
    "the adapter's cold start, its GNU time report": (f"{MON}/cold/time-warmup.txt", "User time (seconds): 2.58",
                                                      "User time (seconds): 2.68"),
    "the failed adapter call's exit status": (f"{MON}/run/time-adapter.txt", "call 12.14 0.11 0.02 26408 1",
                                              "call 12.14 0.11 0.02 26408 0"),
    "the importer's LEZ totals by minute": (f"{IMP}/run/importer/rpc-lez.series.jsonl", '"down": 1992533608',
                                            '"down": 1992543608'),
    "the importer's GNU time report": (f"{IMP}/run/importer/time-daemon.txt", "User time (seconds): 9.58",
                                       "User time (seconds): 9.68"),
    "the zone's height": (f"{IMP}/zone/logs/sequencer.log", "Block created block_id=2771", "Block created block_id=2781"),
    "the monitor's README": (f"{MON}/README.md", "0.0064 of a core", "0.0065 of a core"),
    "the importer's README": (f"{IMP}/README.md", "1.72 MB plus 1,006 B a block", "1.72 MB plus 1,007 B a block"),
    "EVIDENCE row 343": ("docs/EVIDENCE.md", "the monitor's peak RSS 18.6 MiB", "the monitor's peak RSS 18.7 MiB"),
    "EVIDENCE row 344": ("docs/EVIDENCE.md", "4.48 MB at head 2,743", "4.47 MB at head 2,743"),
    "RFP-022 P.6": ("docs/requirements-status.md", "LEZ 5.8 MiB up and 54.8 MiB down a day (row 343)",
                    "LEZ 5.8 MiB up and 54.9 MiB down a day (row 343)"),
    "docs/performance.md, the monitor's row": ("docs/performance.md",
                                               "50.20 CPU s with its adapter calls (0.0064 of a core)",
                                               "50.20 CPU s with its adapter calls (0.0063 of a core)"),
}


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"tamper target {path}: expected one {old!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class DaemonsVerifyTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY[CID]

    def _copy(self, destination: Path) -> Path:
        for rel in sorted(set(self.check.inputs)):
            target = destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)
        return destination

    def test_01_passes_on_the_unaltered_repository(self):
        result = run_check(self.check, Ctx(root=ROOT))
        self.assertEqual(result.status, "PASS", result.lines)

    def test_02_passes_on_its_named_inputs_alone(self):
        with tempfile.TemporaryDirectory(prefix=CID + "-", dir=SCRATCH) as temporary:
            result = run_check(self.check, Ctx(root=self._copy(Path(temporary))))
        self.assertEqual(result.status, "PASS", result.lines)

    def test_03_every_tamper_fails(self):
        for what, (rel, old, new) in TAMPERS.items():
            with self.subTest(what=what):
                with tempfile.TemporaryDirectory(prefix=CID + "-", dir=SCRATCH) as temporary:
                    root = self._copy(Path(temporary))
                    _replace(root / rel, old, new)
                    result = run_check(self.check, Ctx(root=root))
                self.assertEqual(result.status, "FAIL", f"{what}: not detected: {result.lines}")


if __name__ == "__main__":
    unittest.main()
