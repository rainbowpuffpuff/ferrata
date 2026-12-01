#!/usr/bin/env python3
"""Offline tests of verifylib.checks_zone_v040.roundtrip: on the v0.4.0 record (e2e/runs/zone-bridge-v040), which the
registered check lez040-run-zone-bridge reads, and on the rc3 record of the same layout (zone-bridge-rc3).

Every mutation is made in a fresh copy below .scratch/.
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


RUN40 = "e2e/runs/zone-bridge-v040"


def _lose_files(root: Path) -> None:
    """Three files of the committed record gone (a lost or partial archive): a failure, not a LIMIT line."""
    for rel in ("checkpoint/exec-all.json", "checkpoint/refusals/native.txt", "logs/zone-bridge.log"):
        (root / RUN40 / rel).unlink()


class V040RecordTests(unittest.TestCase):
    """The registered check on the v0.4.0 record, and edits of it that only the proven journal's words catch (review
    rounds 2 and 3: a record whose files agree with each other but not with the proof; each field the journal holds
    against the checkpoint record, params.json, burns.json and blocks.tsv), and the vault's paid amounts."""

    def roundtrip(self, root: Path):
        return checks_zone_v040.roundtrip(Ctx(root=root), RUN40, checks_zone_v040.IMAGE_B, checks_zone_v040.RELEASE_ID,
                                          require_release="3.1.0")

    def test_the_v040_record_passes(self):
        lines = self.roundtrip(ROOT)
        self.assertTrue(any(line.startswith("attestations: 4/4 ") for line in lines), lines)
        self.assertTrue(any(line.startswith("journal: ") for line in lines), lines)

    def test_coherent_edits_fail_on_the_journal(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        meta = f"{RUN40}/checkpoint/zone-25-114.json"

        def new_state(root):   # the checkpoint record and the vault's checks moved together
            other = "0x" + "11" * 32
            m = _load(root / meta); m["new_state"] = other; _save(root / meta, m)
            v = _load(root / RUN40 / "vault-checks.json"); v["finalState"] = other; _save(root / RUN40 / "vault-checks.json", v)

        def field(rel, key, value):   # one field of one record (each caught only by the journal's words)
            def edit(root):
                d = _load(root / rel); d[key] = value; _save(root / rel, d)
            return edit

        def last_import(root):
            b = _load(root / RUN40 / "checkpoint/burns.json"); b["imports"][-1]["leaf_count"] += 1
            _save(root / RUN40 / "checkpoint/burns.json", b)

        def tip_row_hash(root):
            f = root / RUN40 / "checkpoint/blocks.tsv"
            rows = [r.split("\t") for r in f.read_text().splitlines()]
            for r in rows[1:]:
                if r[0] == "114":
                    r[1] = "22" * 32
            f.write_text("\n".join("\t".join(r) for r in rows) + "\n")

        def paid(wei):   # the vault's paid row for release 0 (review round 3: any positive value passed)
            def edit(root):
                v = _load(root / RUN40 / "vault-checks.json"); v["releases"][0]["paidWei"] = wei
                _save(root / RUN40 / "vault-checks.json", v)
            return edit

        for label, edit, said in (("new-state", new_state, "word 7, the new state"),
                                  ("params-tMin", field(f"{RUN40}/params.json", "tMin", 2), "words 4-5, the floors (the run's)"),
                                  ("record-n-min", field(meta, "n_min", 5), "words 4-5, the floors (the checkpoint record's)"),
                                  ("record-t", field(meta, "t", 2), "words 15-16, n and t (the checkpoint record's)"),
                                  ("record-n", field(meta, "n", 5), "words 15-16, n and t (the checkpoint record's)"),
                                  ("record-imported", field(meta, "imported_leaf_count", 3), "words 9-10, burns and imported leaves"),
                                  ("record-sunset", field(meta, "sunset", True), "word 11, sunset"),
                                  ("burns-last-import", last_import, "word 10, imported leaves (burns.json's last import)"),
                                  ("lost-files", _lose_files, "files of the committed record are missing"),
                                  ("blocks-tip-row", tip_row_hash, "word 14, the tip's hash (blocks.tsv's row of the tip)"),
                                  ("paid-one-wei", paid("1"), "paid wei (its amount less the relay fee"),
                                  ("paid-without-fee", paid("1000000000000000"), "paid wei (its amount less the relay fee")):
            with self.subTest(case=label), tempfile.TemporaryDirectory(prefix=label + "-", dir=SCRATCH) as tmp:
                root = Path(tmp)
                shutil.copytree(ROOT / RUN40, root / RUN40, ignore=shutil.ignore_patterns("work"))
                edit(root)
                with self.assertRaises(CheckFailed) as caught:
                    self.roundtrip(root)
                self.assertIn(said, str(caught.exception), label)


class ZoneV040RoundtripTests(unittest.TestCase):
    maxDiff = 8000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        params = _load(ROOT / RUN / "params.json")
        cls.image_b = params["checkpointImageIdB"]
        cls.release_id = params["releaseImageId"]
        registered = REGISTRY["lez040-run-zone-bridge"]
        if registered.id != "lez040-run-zone-bridge" or registered.evidence != (310,):
            raise ValueError("the v0.4.0 registration must name EVIDENCE row 310, whose re-check names it, and no other")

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


class PostF1JournalTests(unittest.TestCase):
    """`roundtrip(..., prover=...)`: a post-F-1 record — a LEZ v0.4.1 zone's, whose checkpoint guests are v0.4.0's
    built after internal review F-1 — has an 18-word journal whose word 17 is the checkpoint-fee recipient, held to
    the given prover and to the record's own `prover` field. Exercised over the committed post-F-1 proof of the v0.4.0
    run's own checkpoint (e2e/runs/zone-bridge-v040-f1: its meta is that run's checkpoint with the prover appended,
    journal 576 bytes); without the parameter the journal stays 17 words, the pre-F-1 v0.4.0 record's."""

    PROVER = "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC"
    F1 = "e2e/runs/zone-bridge-v040-f1/checkpoint/zone-25-114-f1.json"

    def words(self, prover, meta=None):
        ctx = Ctx(root=ROOT)
        meta = meta or dict(_load(ROOT / self.F1), _rel=f"{RUN40}/checkpoint/zone-25-114-f1.json")
        burns = _load(ROOT / RUN40 / "checkpoint/burns.json")
        problems = []
        checks_zone_v040._journal_words(ctx, RUN40, meta, burns, problems, prover)
        return problems

    def test_08_the_post_f1_journal_with_its_prover_passes(self):
        self.assertEqual(self.words(self.PROVER), [])

    def test_09_another_prover_fails(self):
        problems = self.words("0x" + "22" * 20)
        self.assertTrue(any("word 17, the checkpoint-fee recipient" in p for p in problems), problems)
        self.assertTrue(any("prover field" in p for p in problems), problems)

    def test_10_the_pre_f1_journal_with_a_prover_fails(self):
        meta = dict(_load(ROOT / RUN40 / "checkpoint/zone-25-114.json"),
                    _rel=f"{RUN40}/checkpoint/zone-25-114.json")
        problems = self.words(self.PROVER, meta)
        self.assertTrue(any("the journal is not 18 words" in p for p in problems), problems)

    def test_11_the_post_f1_journal_without_a_prover_fails_and_roundtrip_passes_it_through(self):
        # a correct v0.4.1 record must be checked with its prover: without the parameter its 18-word journal is
        # refused (roundtrip would wrongly fail on it), so the future lez041-run-zone-bridge passes the prover
        problems = self.words(None)
        self.assertTrue(any("the journal is not 17 words" in p for p in problems), problems)
        with self.assertRaises(CheckFailed) as caught:
            checks_zone_v040.roundtrip(Ctx(root=ROOT), RUN40, checks_zone_v040.IMAGE_B,
                                       checks_zone_v040.RELEASE_ID, require_release="3.1.0", prover=self.PROVER)
        self.assertIn("the journal is not 18 words", str(caught.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
