#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_gasdrop (offline, standard library only).

The check runs against the real repository, then against a minimal copy holding only its named inputs. Raw record values
of the two runs, the tool run's README, EVIDENCE rows 345 and 359 and the two status rows are altered independently; every
such copy must FAIL. Copies stay under .scratch/, never the system tempdir.

    python3 -I scripts/test_verify_gasdrop.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_gasdrop  # noqa: E402 - registers the check
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-gasdrop-tests"
CID = "gasdrop-v041-real-proofs"
TOOL, APP, USER = checks_gasdrop.TOOL_RUN, checks_gasdrop.APP_RUN, checks_gasdrop.USER
CLAIM = "42f9ba9727a8428b220197b8bb73faf31e314782e6a071860fe38356ebaf8b1d"

# (relative path, unique old text, replacement)
TAMPERS = {
    "a step's result": (f"{TOOL}/run/steps.tsv", "the burn\tok\t", "the burn\tfailed\t"),
    "dev mode in the sequencer": (f"{TOOL}/zone/config/sequencer-process.txt", "RISC0_DEV_MODE absent", "RISC0_DEV_MODE=1"),
    "the relayer's credit, not sealed": (f"{TOOL}/run/lez/gasdrop-relayer.jsonl", '"sealed":true', '"sealed":false'),
    "the claim's command, with a setting": (USER["claim"], " --send --yes\n", " --no-gas-drop --send --yes\n"),
    "the claim's fee payer": (USER["claim"], "fee payer: a fresh one-time private account", "fee payer: your private account"),
    "the claim held by its delay": (USER["held"], "error: held by your claim delay", "sent after your claim delay"),
    "the opt-out, sent": (USER["opt-out"], "error: the wallet did not send", "sent: "),
    "the burn's fee payer": (USER["burn"], "from the 34484428 native LEZ", "from the 34484427 native LEZ"),
    "the burn without a drop": (USER["no drop"], "add --no-gas-drop to confirm that", "going on without one"),
    "the dev-mode receipt's answer": (f"{TOOL}/run/tool/dev-receipt-answer.json", "the receipt does not check", "accepted"),
    "the second posting's answer": (f"{TOOL}/run/tool/repost-answer.json", "was taken already", "is taken"),
    "the checker, an altered job accepted": (f"{TOOL}/run/tool/checker.jsonl",
                                             '"job":"for another relayer","exit":1', '"job":"for another relayer","exit":0'),
    "the user's native LEZ after the burn": (f"{TOOL}/run/tool/user-native-after-burn.json", '"private_0":"0"',
                                             '"private_0":"5"'),
    "the claim's transaction in the zone": (f"{TOOL}/run/lez/transactions.tsv", CLAIM, "00" + CLAIM[2:]),
    "the facts' time of the claim": (f"{TOOL}/run/tool/facts.json", '"claim_s": 124', '"claim_s": 123'),
    "the run's README": (f"{TOOL}/README.md", "44,829,672", "44,829,673"),
    "the mini-app's burn, failed": (f"{APP}/run/miniapp/replies.jsonl", '"elapsed_ms":780669,"error":null',
                                    '"elapsed_ms":780669,"error":"dropped"'),
    "the mini-app's call, opted out": (f"{APP}/run/miniapp/calls.jsonl", '{"leaf_index": 0, "private": true}',
                                       '{"leaf_index": 0, "private": true, "no_gas_drop": true}'),
    "EVIDENCE row 345": ("docs/EVIDENCE.md", "the claim settled 2,098 s after", "the claim settled 2,089 s after"),
    "EVIDENCE row 359": ("docs/EVIDENCE.md", "`be658453…9c4a` 56 s after", "`be658453…9c4a` 55 s after"),
    "RFP-022 U.5": ("docs/requirements-status.md", "three altered jobs refused (row 359)", "three altered jobs refused"),
    "RFP-022 Priv.7": ("docs/requirements-status.md", "with real proofs on a LEZ v0.4.1 sequencer (row 359)",
                       "with real proofs on a LEZ v0.4.1 sequencer"),
}


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"tamper target {path}: expected one {old!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class GasDropVerifyTamperTests(unittest.TestCase):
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
