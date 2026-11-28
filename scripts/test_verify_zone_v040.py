#!/usr/bin/env python3
"""Offline tests of verifylib.checks_zone_v040.roundtrip on the rc3 stand-in.

Every mutation is made in a fresh copy below .scratch/.  The registered v0.4.0 check itself is not
executed because its record is intentionally not present yet.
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

from verifylib import checks_zone_v040  # noqa: E402
from verifylib.core import CheckFailed, Ctx, REGISTRY  # noqa: E402

RUN = "e2e/runs/zone-bridge-rc3"
SCRATCH = ROOT / ".scratch" / "verify-zone-v040-tests"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _flip_hex(value: str) -> str:
    prefix = "0x" if value.startswith("0x") else ""
    raw = value.removeprefix("0x")
    replacement = "0" if raw[-1] != "0" else "1"
    return prefix + raw[:-1] + replacement


class ZoneV040RoundtripTests(unittest.TestCase):
    maxDiff = 8000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        params = _load(ROOT / RUN / "params.json")
        cls.image_b = params["checkpointImageIdB"]
        cls.release_id = params["releaseImageId"]
        registered = REGISTRY["lez040-run-zone-bridge"]
        if registered.id != "lez040-run-zone-bridge" or registered.evidence != ():
            raise ValueError("the v0.4.0 registration must be standalone and have no invented EVIDENCE row")

    def _roundtrip(self, root: Path):
        return checks_zone_v040.roundtrip(Ctx(root=root), RUN, self.image_b, self.release_id)

    def _copy(self, destination: Path) -> Path:
        target = destination / RUN
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(ROOT / RUN, target)
        return destination

    def _assert_fails(self, label: str, edit, contains: str) -> None:
        with tempfile.TemporaryDirectory(prefix=label + "-", dir=SCRATCH) as temporary:
            root = self._copy(Path(temporary))
            edit(root)
            with self.assertRaises(CheckFailed) as caught:
                self._roundtrip(root)
        message = str(caught.exception)
        self.assertIn(contains, message, f"{label}: expected problem {contains!r} in:\n{message}")

    def test_01_rc3_stand_in_passes(self):
        lines = self._roundtrip(ROOT)
        self.assertTrue(any(line.startswith("burns: recomputed 2 ") for line in lines), lines)
        self.assertTrue(any(line.startswith("LIMIT:") and "checks_f7._record" in line for line in lines), lines)
        self.assertTrue(any("3/3 Groth16" in line for line in lines), lines)

    def test_01b_a_required_release_other_than_the_seals_fails(self):
        # the registered v0.4.0 check requires RISC Zero 3.1.0's seals; rc3's stand-in seals are 3.0.0's
        with self.assertRaises(CheckFailed) as caught:
            checks_zone_v040.roundtrip(Ctx(root=ROOT), RUN, self.image_b, self.release_id, require_release="3.1.0")
        self.assertIn("seal is RISC Zero 3.0.0's, not 3.1.0's", str(caught.exception))
        self.assertTrue(checks_zone_v040.roundtrip(Ctx(root=ROOT), RUN, self.image_b, self.release_id,
                                                   require_release="3.0.0"))

    def test_02_checkpoint_seal_byte_fails(self):
        def edit(root):
            rel = root / RUN / "checkpoint/receipts/seal.hex"
            seal = bytearray(bytes.fromhex(rel.read_text(encoding="ascii").strip().removeprefix("0x")))
            seal[8] ^= 1
            rel.write_text(seal.hex() + "\n", encoding="ascii")
        self._assert_fails("seal", edit, "Groth16 verification of checkpoint")

    def test_03_burn_amount_fails(self):
        def edit(root):
            rel = root / RUN / "checkpoint/burns.json"
            burns = _load(rel)
            amount = int(burns["burns"][0]["amount"], 16) + 1
            burns["burns"][0]["amount"] = "0x" + amount.to_bytes(32, "big").hex()
            _save(rel, burns)
        self._assert_fails("burn-amount", edit, "burn 0 leaf")

    def test_04_final_signature_fails(self):
        def edit(root):
            rel = root / RUN / "zone/attestor-0/final.json"
            final = _load(rel)
            final["signature"] = _flip_hex(final["signature"])
            _save(rel, final)
        self._assert_fails("final-signature", edit, "attestation signature does not verify")

    def test_05_vault_final_state_fails(self):
        def edit(root):
            rel = root / RUN / "vault-checks.json"
            vault = _load(rel)
            vault["finalState"] = _flip_hex(vault["finalState"])
            _save(rel, vault)
        self._assert_fails("vault-state", edit, "finalState equals checkpoint new_state")

    def test_06_manifest_status_fails(self):
        def edit(root):
            rel = root / RUN / "manifest.json"
            manifest = _load(rel)
            manifest["stages"]["submit"][0]["status"] = "0x0"
            _save(rel, manifest)
        self._assert_fails("manifest-status", edit, "submit is not exactly one successful mined transaction")

    def test_07_params_checkpoint_image_fails(self):
        def edit(root):
            rel = root / RUN / "params.json"
            params = _load(rel)
            params["checkpointImageIdB"] = _flip_hex(params["checkpointImageIdB"])
            _save(rel, params)
        self._assert_fails("params-image", edit, "checkpointImageIdB differs from expected image_b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
