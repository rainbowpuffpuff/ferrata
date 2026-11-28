#!/usr/bin/env python3
"""Tests of scripts/verifylib/checks_zone_v040_realcl.py over the devnet probe's light-client data
(e2e/realcl/probe-2026-11-28): the SSZ roots and Merkle branches it recomputes hold on
the real files and fail on a changed byte; the weak-subjectivity period and the configuration's borsh are lez/wire's.

  python3 -I scripts/test_verify_zone_v040_realcl.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from verifylib import checks_zone_v040_realcl as m  # noqa: E402
from verifylib.core import CheckFailed, Ctx  # noqa: E402

PROBE = ROOT / "e2e/realcl/probe-2026-11-28"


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


RUN = ROOT / m.RUN


@unittest.skipUnless((RUN / "vault-checks.json").exists(), "the round trip's record is not in this checkout")
class Record(unittest.TestCase):
    """The check over the real record passes; over a copy with one thing changed it fails."""

    def setUp(self):
        # a root whose entries are the repository's (symlinks), but for a copy of the run's record; under target/,
        # which every .ssz walk skips (helios_step_oracle.rs, checks_lc.py), and removed even if setUp fails
        scratch = ROOT / "target" / "test-verify-realcl"
        scratch.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="copy-", dir=scratch))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for e in ROOT.iterdir():
            if e.name not in ("e2e", ".git", ".scratch", "target"):
                os.symlink(e, self.tmp / e.name)
        (self.tmp / "e2e" / "runs").mkdir(parents=True)
        for e in (ROOT / "e2e").iterdir():
            if e.name != "runs":
                os.symlink(e, self.tmp / "e2e" / e.name)
        shutil.copytree(RUN, self.tmp / m.RUN, ignore=shutil.ignore_patterns("work"))
        self.ctx = Ctx(root=self.tmp)

    def edit_json(self, rel, fn):
        p = self.tmp / m.RUN / rel
        v = json.loads(p.read_text())
        fn(v)
        p.write_text(json.dumps(v, indent=1))

    def edit_bytes(self, rel, at):
        p = self.tmp / m.RUN / rel
        b = p.read_bytes()
        p.write_bytes(flip(b, at))

    def fails(self, why=None):
        with self.assertRaises(CheckFailed) as e:
            m.zone_v040_realcl(self.ctx)
        if why:
            self.assertIn(why, str(e.exception) + " " + " ".join(map(str, getattr(e.exception, "problems", []) or [])))

    def test_record_passes(self):
        lines = m.zone_v040_realcl(self.ctx)
        self.assertTrue(any("slots verify under that header's state root" in x for x in lines))

    def test_deeper_account_proof_node(self):
        rel = "lez/inputs/capture-1"
        f = next((self.tmp / m.RUN / rel).glob("proof_*.json")).name

        def bump(v):
            n = v["result"]["accountProof"][1]
            v["result"]["accountProof"][1] = n[:-1] + ("0" if n[-1] != "0" else "1")
        self.edit_json(f"{rel}/{f}", bump)
        self.fails()

    def test_proven_slot_value(self):
        def bump(v):
            s = v["storage"][0]["slots"][1]
            s["value"] = "0x" + format(int(s["value"], 16) + 1, "064x")
        self.edit_json("lez/inputs/capture-2/fixture.json", bump)
        self.fails()

    def test_instance_id(self):
        def bump(v):
            i = v["instance"]["id"]
            v["instance"]["id"] = i[:-1] + ("0" if i[-1] != "0" else "1")
        self.edit_json("lez/session-a/session-a.json", bump)
        self.fails()

    def test_finality_update_signature_byte(self):
        # refused because fixture.json pins the update's sha256: this check does not verify BLS signatures
        self.edit_bytes("lez/inputs/capture-1/finality_update.ssz", 2 * m.GLOAS_HEADER + 288 + 64 + 10)
        self.fails("records another finality update")

    def test_a_forged_signature_with_its_hash_is_this_checks_limit(self):
        # the same byte with fixture.json re-hashed passes here: BLS is the Rust differential's (the check's LIMIT line)
        rel = "lez/inputs/capture-1/finality_update.ssz"
        self.edit_bytes(rel, 2 * m.GLOAS_HEADER + 288 + 64 + 10)
        b = (self.tmp / m.RUN / rel).read_bytes()

        def rehash(v):
            import hashlib
            v["finality_update"]["sha256"] = hashlib.sha256(b).hexdigest()
        self.edit_json("lez/inputs/capture-1/fixture.json", rehash)
        lines = m.zone_v040_realcl(self.ctx)
        self.assertTrue(any(x.startswith("LIMIT: the sync committee's BLS signatures") for x in lines))

    def test_signer_bits_below_two_thirds(self):
        p = self.tmp / m.RUN / "lez/inputs/capture-2/finality_update.ssz"
        b = bytearray(p.read_bytes())
        at = 2 * m.GLOAS_HEADER + 288
        b[at:at + 24] = bytes(24)  # 192 of 512 bits cleared: 320 signers
        p.write_bytes(bytes(b))

        def same_hash(v):  # even with fixture.json made consistent
            import hashlib
            v["finality_update"]["sha256"] = hashlib.sha256(bytes(b)).hexdigest()
        self.edit_json("lez/inputs/capture-2/fixture.json", same_hash)
        self.fails()


if __name__ == "__main__":
    unittest.main()
