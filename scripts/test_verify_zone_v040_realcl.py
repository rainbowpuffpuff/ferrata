#!/usr/bin/env python3
"""Tests of scripts/verifylib/checks_zone_v040_realcl.py over the devnet probe's light-client data
(crates/ferrata-spectests/fixtures/devnet-realcl-2026-11-28): the SSZ roots and Merkle branches it recomputes hold on
the real files and fail on a changed byte; the weak-subjectivity period and the configuration's borsh are lez/wire's.

  python3 -I scripts/test_verify_zone_v040_realcl.py
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from verifylib import checks_zone_v040_realcl as m  # noqa: E402

PROBE = ROOT / "crates/ferrata-spectests/fixtures/devnet-realcl-2026-11-28"


def flip(b: bytes, at: int) -> bytes:
    return b[:at] + bytes([b[at] ^ 1]) + b[at + 1:]


class Probe(unittest.TestCase):
    def setUp(self):
        self.chain = json.loads((PROBE / "chain.json").read_text())
        self.boot = (PROBE / "bootstrap.ssz").read_bytes()
        self.upd = (PROBE / "update_0.ssz").read_bytes()
        self.fus = [(PROBE / f"finality_update_{s}.ssz").read_bytes() for s in (64, 96)]

    def test_bootstrap_root_and_committee(self):
        b = m.bootstrap(self.boot)
        self.assertEqual(b["layout"], "gloas")
        self.assertEqual("0x" + m.beacon_root(b["header"]["beacon"]).hex(), self.chain["checkpoint"]["root"])
        g = m.GINDEX["current_sync_committee"]["gloas"]
        self.assertTrue(m.branch_ok(m.committee_root(b["committee"]), b["branch"], g, b["header"]["state_root"]))
        bad = m.bootstrap(flip(self.boot, m.GLOAS_HEADER + 100))  # a byte of the committee's first key
        self.assertFalse(m.branch_ok(m.committee_root(bad["committee"]), bad["branch"], g, bad["header"]["state_root"]))

    def test_period_update_next_committee(self):
        u = m.update(self.upd)
        self.assertEqual((u["layout"], u["attested"]["slot"], u["signature_slot"], m.signers(u)), ("electra", 1, 2, 512))
        g = m.GINDEX["next_sync_committee"]["electra"]
        self.assertTrue(m.branch_ok(m.committee_root(u["next"]), u["next_branch"], g, u["attested"]["state_root"]))
        bad = m.update(flip(self.upd, 4 + 7))
        self.assertFalse(m.branch_ok(m.committee_root(bad["next"]), bad["next_branch"], g, bad["attested"]["state_root"]))

    def test_finality_updates_branches(self):
        for raw, fin_slot in zip(self.fus, (64, 96)):
            fu = m.update(raw)
            fin, att = fu["finalized"], fu["attested"]
            self.assertEqual((fu["layout"], fu["kind"], fin["slot"], m.signers(fu)), ("gloas", "finality", fin_slot, 512))
            self.assertTrue(m.branch_ok(fin["exec_leaf"], fin["exec_branch"], fin["exec_gindex"], fin["body_root"]))
            self.assertTrue(m.branch_ok(m.beacon_root(fin["beacon"]), fu["finality_branch"], m.GINDEX["finalized_root"]["gloas"],
                                        att["state_root"]))
            # the finalized header's block hash changed: its branch no longer verifies
            bad = m.update(flip(raw, m.GLOAS_HEADER + 112))
            self.assertFalse(m.branch_ok(bad["finalized"]["exec_leaf"], bad["finalized"]["exec_branch"],
                                         bad["finalized"]["exec_gindex"], bad["finalized"]["body_root"]))
        self.assertEqual("0x" + m.update(self.fus[0])["finalized"]["block_hash"].hex(),
                         "0x04b3af03f5b7d0e1c1c560e684a21db71d04aa69a7cf875492b53fb0b791012f")

    def test_ws_period_and_borsh(self):
        self.assertEqual(m.ws_period(64 * 32 * 10**9), 256)  # MIN_VALIDATOR_WITHDRAWABILITY_DELAY: the churn term is 0
        self.assertEqual(m.ws_period(33_554_432 * 10**9), 256 + 10 * 33_554_432 * 10**9 // (512 * 10**9 * 200))
        b = m.config_borsh(self.chain, 4, 2)
        # chain id u64, committee u32, three u64, nine 4-byte versions, nine u64 epochs, root, two u64, two u8, u64
        self.assertEqual(len(b), 8 + 4 + 3 * 8 + 9 * 4 + 9 * 8 + 32 + 2 * 8 + 2 + 8)
        self.assertEqual(b[:8], (11155111).to_bytes(8, "little"))


if __name__ == "__main__":
    unittest.main()
