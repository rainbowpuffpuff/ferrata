#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_lez041 (offline, standard library only).

`lez041-selector` passes on the repository and on a copy of just its declared inputs; each later case alters exactly one
value of such a copy and requires FAIL naming what differs. Copies stay under .scratch/verify-lez041-tests/.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lez041 as c41  # noqa: E402 - registers the checks
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lez041-tests"


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise AssertionError(f"tamper target {path}: no {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class SelectorTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-selector"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        for rel in sorted(set(self.check.inputs)):
            target = self.tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_on(self, root: Path):
        return run_check(self.check, Ctx(root=root))

    def assert_fails(self, *needles: str):
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        for n in needles:
            self.assertIn(n, text)

    def test_passes_on_the_tree_and_on_the_copy(self):
        self.assertEqual(self.run_on(ROOT).status, "PASS", self.run_on(ROOT).lines)
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_another_commit_in_the_selector(self):
        _replace(self.tmp / c41.SELECTOR, "v0.4.1) echo 3478211", "v0.4.1) echo 3478212")
        self.assert_fails("v0.4.1: selector commit 3478212")

    def test_another_commit_in_the_record(self):
        _replace(self.tmp / c41.TAG_RECORD, '"commit": "347821138182b9daf09b5a8472ef003d959f51b2"',
                 '"commit": "447821138182b9daf09b5a8472ef003d959f51b2"')
        self.assert_fails("record 447821138182")

    def test_v041_selects_v040s_feature(self):
        _replace(self.tmp / c41.SELECTOR, "v0.4.1) echo '\"lez-041\"' ;;", "v0.4.1) echo '\"lez-040\"' ;;")
        self.assert_fails("v0.4.1 does not select feature lez-041")

    def test_v041_left_out_of_v040s_generation(self):
        _replace(self.tmp / c41.SELECTOR, 'case "$1" in v0.4.0|v0.4.1) return 0', 'case "$1" in v0.4.0) return 0')
        self.assert_fails("is_040: v0.4.1 is not in v0.4.0's generation")

    def test_other_risc0_pins_recorded_for_v041(self):
        record = self.tmp / c41.TAG_RECORD
        text = record.read_text(encoding="utf-8")
        at = text.index('"v0.4.1": {')
        record.write_text(text[:at] + text[at:].replace('"risc0-zkvm": "3.1.0"', '"risc0-zkvm": "3.1.1"', 1),
                          encoding="utf-8")
        self.assert_fails("not all equal")

    def test_a_featured_manifest_without_lez041(self):
        _replace(self.tmp / "lez/harness/Cargo.toml", 'lez-041 = ["lez-040"]\n', 'lez-041 = []\n')
        self.assert_fails('lez/harness/Cargo.toml: no line lez-041 = ["lez-040"]')

    def test_a_driver_lockfile_left_on_rc2(self):
        patch = self.tmp / c41.LOCK_PATCH
        text = patch.read_text(encoding="utf-8")
        at = text.index("+++ b/live/driver/Cargo.lock")
        end = text.index("--- a/", at)
        section = text[at:end].replace("tag=0.4.0#445493b010c45601f4f38fb99e4b124f0668aa1c",
                                       "tag=0.4.0-rc.2#32eda982664b717d786d002bd301ee0dc7282454")
        patch.write_text(text[:at] + section + text[end:], encoding="utf-8")
        self.assert_fails("live/driver/Cargo.lock does not move to Logos Blockchain 0.4.0",
                          "live/driver/Cargo.lock still adds a Logos Blockchain 0.4.0-rc.2 source")

    def test_the_fetch_script_forgets_v041(self):
        _replace(self.tmp / c41.FETCH, "v0.4.1:347821138182b9daf09b5a8472ef003d959f51b2", "v0.4.1:0")
        self.assert_fails("does not fetch v0.4.1")


class ImageIdsTamperTests(SelectorTamperTests):
    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-image-ids"]

    # The selector's cases do not apply to this check's inputs.
    test_another_commit_in_the_selector = test_another_commit_in_the_record = None
    test_v041_selects_v040s_feature = test_v041_left_out_of_v040s_generation = None
    test_other_risc0_pins_recorded_for_v041 = test_a_featured_manifest_without_lez041 = None
    test_a_driver_lockfile_left_on_rc2 = test_the_fetch_script_forgets_v041 = None

    def test_another_id_in_the_table(self):
        _replace(self.tmp / c41.IDS_V041, "0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c",
                 "0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3d")
        self.assert_fails("ferrata_bridge's id, binary sha256 or size differ", "BRIDGE_IMAGE_ID is not")

    def test_a_guest_over_the_loader_cap(self):
        _replace(self.tmp / c41.IDS_RECORD, "| 5 | 445,088 |", "| 9 | 445,088 |")
        self.assert_fails("ferrata_lez is over LEZ v0.4.1's loader caps")

    def test_the_crown_pin_left_on_v040(self):
        _replace(self.tmp / c41.CROWN, '#[cfg(feature = "lez-041")]\npub const BRIDGE_IMAGE_ID: &str = "b6cafbf7',
                 '#[cfg(feature = "lez-041")]\npub const BRIDGE_IMAGE_ID: &str = "7e39359d')
        self.assert_fails("BRIDGE_IMAGE_ID is not")

    def test_the_wallet_pin_left_on_v040(self):
        _replace(self.tmp / c41.WALLET, '#[cfg(feature = "lez-041")]\npub const F13_IMAGE_ID: [u8; 32] = hex32("b6cafbf7',
                 '#[cfg(feature = "lez-041")]\npub const F13_IMAGE_ID: [u8; 32] = hex32("7e39359d')
        self.assert_fails("the lez-041 F13_IMAGE_ID is not")

    def test_a_row_dropped_from_the_record(self):
        path = self.tmp / c41.IDS_RECORD
        path.write_text("\n".join(l for l in path.read_text().splitlines() if not l.startswith("| `scripted` |")) + "\n")
        self.assert_fails("no row for scripted")


if __name__ == "__main__":
    unittest.main()
