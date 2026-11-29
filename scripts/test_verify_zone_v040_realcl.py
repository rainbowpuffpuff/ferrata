#!/usr/bin/env python3
"""Tests of scripts/verifylib/checks_zone_v040_realcl.py over the devnet probe's light-client data
(e2e/realcl/probe-2026-11-28): the SSZ roots and Merkle branches it recomputes hold on
the real files and fail on a changed byte; the weak-subjectivity period and the configuration's borsh are lez/wire's.

  python3 -I scripts/test_verify_zone_v040_realcl.py
"""
import hashlib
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

    def test_probe_signatures(self):
        # the probe's committee and its three updates' sync aggregate signatures (Gloas at epoch 1 there)
        keys = m.committee_points(m.bootstrap(self.boot)["committee"])
        for raw in [self.upd] + self.fus:
            self.assertTrue(m.sync_signature_ok(m.update(raw), keys, self.chain))
        forged = m.update(flip(self.fus[1], 2 * m.GLOAS_HEADER + 288 + 64 + 5))
        self.assertFalse(m.sync_signature_ok(forged, keys, self.chain))
        other_root = dict(self.chain, genesis_validators_root="0x" + "11" * 32)
        self.assertFalse(m.sync_signature_ok(m.update(self.fus[1]), keys, other_root))

    def test_the_point_at_infinity_is_not_a_key(self):
        # KeyValidate (the second reviewer's Low): a committee key 0xc0 00.. (infinity) is refused, and no key list
        # holding it verifies
        c = bytearray(m.bootstrap(self.boot)["committee"])
        c[0:m.PK] = bytes([0xC0]) + bytes(m.PK - 1)
        with self.assertRaises(ValueError):
            m.committee_points(bytes(c))
        keys = m.committee_points(m.bootstrap(self.boot)["committee"])
        u = m.update(self.fus[1])
        root = m.sync_signing_root(u["attested"]["beacon"], self.chain, u["signature_slot"])
        self.assertTrue(m.bls12381.fast_aggregate_verify(keys, root, u["signature"]))
        self.assertFalse(m.bls12381.fast_aggregate_verify(keys + [None], root, u["signature"]))

    def test_ws_period_and_borsh(self):
        self.assertEqual(m.ws_period(64 * 32 * 10**9), 256)  # MIN_VALIDATOR_WITHDRAWABILITY_DELAY: the churn term is 0
        self.assertEqual(m.ws_period(33_554_432 * 10**9), 256 + 10 * 33_554_432 * 10**9 // (512 * 10**9 * 200))
        b = m.config_borsh(self.chain, 4, 2)
        # chain id u64, committee u32, three u64, nine 4-byte versions, nine u64 epochs, root, two u64, two u8, u64
        self.assertEqual(len(b), 8 + 4 + 3 * 8 + 9 * 4 + 9 * 8 + 32 + 2 * 8 + 2 + 8)
        self.assertEqual(b[:8], (11155111).to_bytes(8, "little"))


RUN = ROOT / m.RUN
# The two suites, unmodified and pinned by SHA256SUMS (their README.md: the release, its archive's digest, the licence).
VECTORS = ROOT / "scripts/verifylib/testdata/bls12-381-tests-v0.1.2"
SUITES = {"hash_to_G2": 4, "fast_aggregate_verify": 12}  # every file of each suite in the release's archive


class OfficialVectors(unittest.TestCase):
    """scripts/verifylib/bls12381.py against ethereum/bls12-381-tests v0.1.2: hash_to_G2, fast_aggregate_verify. They run
    on every run (CI's verify job fetches no vectors): a missing or changed file fails, it never skips."""

    @classmethod
    def setUpClass(cls):
        sums = dict(reversed(ln.split("  ", 1)) for ln in (VECTORS / "SHA256SUMS").read_text().splitlines() if ln)
        files = {str(f.relative_to(VECTORS)) for suite in SUITES for f in (VECTORS / suite).glob("*.yaml")}
        if files != set(sums):
            raise AssertionError(f"the vectors are not SHA256SUMS' files: {sorted(files ^ set(sums))}")
        for suite, n in SUITES.items():
            if sum(1 for f in files if f.startswith(suite + "/")) != n:
                raise AssertionError(f"{suite}: not the release's {n} files")
        for rel, want in sums.items():
            if hashlib.sha256((VECTORS / rel).read_bytes()).hexdigest() != want:
                raise AssertionError(f"{rel} is not the file SHA256SUMS pins")

    def test_hash_to_g2(self):
        import re
        from verifylib import bls12381 as b
        dst = b"QUUX-V01-CS02-with-BLS12381G2_XMD:SHA-256_SSWU_RO_"
        files = sorted((VECTORS / "hash_to_G2").glob("*.yaml"))
        self.assertTrue(files)
        for f in files:
            t = f.read_text()
            msg = re.search(r"msg: ([^}\n]*)\}", t).group(1).strip().strip("'\"")
            xs = re.search(r"x: '([^']*)'", t).group(1).split(",")
            ys = re.search(r"y: '([^']*)'", t).group(1).split(",")
            want = ((int(xs[0], 16), int(xs[1], 16)), (int(ys[0], 16), int(ys[1], 16)))
            self.assertEqual(b.hash_to_g2(msg.encode(), dst), want, f.name)

    def test_fast_aggregate_verify(self):
        import re
        from verifylib import bls12381 as b
        files = sorted((VECTORS / "fast_aggregate_verify").glob("*.yaml"))
        self.assertTrue(files)
        for f in files:
            t = f.read_text()
            want = re.search(r"output: (\w+)", t).group(1) == "true"
            try:
                keys = [b.g1_decompress(bytes.fromhex(k[2:])) for k in re.findall(r"'(0x[0-9a-f]{96})'", t)]
                got = all(k is not None for k in keys) and b.fast_aggregate_verify(
                    keys, bytes.fromhex(re.search(r"message: '0x([0-9a-f]*)'", t).group(1)),
                    bytes.fromhex(re.search(r"signature: '0x([0-9a-f]*)'", t).group(1)))
            except ValueError:
                got = False
            self.assertEqual(got, want, f.name)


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
        # roundtrip's ancestry limit is reworded for this record (lez_applied rebuilds the chain): no line says otherwise
        self.assertFalse(any("not independently rebuilt" in x for x in lines))

    def with_blocks(self, edit):
        """the check over the export's decoded blocks as `edit` changes them (after decoding: their hash_ok stays)."""
        real = m.export_blocks

        def edited(ctx, run):
            blocks = real(ctx, run)
            edit(blocks)
            return blocks
        m.export_blocks = edited
        self.addCleanup(setattr, m, "export_blocks", real)

    def test_an_export_chained_to_another_tip_is_refused(self):
        # the second reviewer's scenario D: the export's block 214 names another hash than the journal's tip
        def edit(blocks):
            blocks[213]["header"]["hash"] = bytes(32)
        self.with_blocks(edit)
        self.fails("LEZ: the export's block 214 is not the proven tip (journal word 14)")

    def test_adoption_parts_out_of_order_are_refused(self):
        # the Init's two adoption parts swapped (blocks 62 and 64): each must name its index in order
        def edit(blocks):
            a, b = blocks[61]["transactions"][0]["root"], blocks[63]["transactions"][0]["root"]
            a["message"], b["message"] = b["message"], a["message"]
        self.with_blocks(edit)
        self.fails("LEZ: the adoption part at block 62 is not part 0")

    def test_a_period_update_signed_at_its_attested_slot_is_refused(self):
        # update_0 signed at slot 128, its attested slot (the same fork, so the same signing root: BLS still holds)
        import hashlib
        p = self.tmp / m.RUN / "eth/lc/update_0.ssz"
        b = bytearray(p.read_bytes())
        b[m.ELECTRA_UPDATE_FIXED - 8:m.ELECTRA_UPDATE_FIXED] = (128).to_bytes(8, "little")
        p.write_bytes(bytes(b))

        def rehash(rows):
            for r in rows:
                if r.get("file") == "update_0.ssz":
                    r["split"]["sha256"] = hashlib.sha256(bytes(b)).hexdigest()
        self.edit_json("eth/lc/SOURCE.json", rehash)
        self.fails("update_0: signed at or before its attested slot")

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
        # refused because fixture.json pins the update's sha256 (before its BLS signature is verified)
        self.edit_bytes("lez/inputs/capture-1/finality_update.ssz", 2 * m.GLOAS_HEADER + 288 + 64 + 10)
        self.fails("records another finality update")

    def rehashed(self, cap, data):
        """capture `cap`'s finality_update.ssz replaced by `data`, its fixture.json's hash made to match."""
        import hashlib
        rel = f"lez/inputs/{cap}/finality_update.ssz"
        (self.tmp / m.RUN / rel).write_bytes(data)

        def rehash(v):
            v["finality_update"]["sha256"] = hashlib.sha256(data).hexdigest()
        self.edit_json(f"lez/inputs/{cap}/fixture.json", rehash)

    def test_a_forged_signature_with_its_hash_is_refused(self):
        # the hash binding passes, the BLS verification does not
        rel = "lez/inputs/capture-1/finality_update.ssz"
        b = (self.tmp / m.RUN / rel).read_bytes()
        self.rehashed("capture-1", flip(b, 2 * m.GLOAS_HEADER + 288 + 64 + 40))
        self.fails("capture-1: the sync committee's BLS signature does not verify")

    def test_another_valid_update_for_the_same_block_is_refused(self):
        # review M3: capture-1's finality update signed one slot later (the same fork, so the same signing root: its
        # BLS signature still verifies, its roots, branches and block binding hold); the Open on LEZ carried the other
        u = bytearray((self.tmp / m.RUN / "lez/inputs/capture-1/finality_update.ssz").read_bytes())
        at = 2 * m.GLOAS_HEADER + 448
        u[at:at + 8] = (m.u64(bytes(u), at) + 1).to_bytes(8, "little")
        self.rehashed("capture-1", bytes(u))
        self.fails("LEZ: the Open at block 134 does not carry capture-1's update byte for byte")

    def export(self):
        import io
        import tarfile
        import subprocess
        raw = (self.tmp / m.RUN / "lez/session-b/driver-export.tar.zst").read_bytes()
        try:
            from compression import zstd
            data = zstd.decompress(raw)
        except ImportError:
            data = subprocess.run(["zstd", "-q", "-d", "-c"], input=raw, capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            return t.extractfile("export/blocks.borsh").read()

    def repack(self, blocks: bytes):
        import io
        import subprocess
        import tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            info = tarfile.TarInfo("export/blocks.borsh")
            info.size = len(blocks)
            t.addfile(info, io.BytesIO(blocks))
        try:
            from compression import zstd
            data = zstd.compress(buf.getvalue())
        except ImportError:
            data = subprocess.run(["zstd", "-q", "-c"], input=buf.getvalue(), capture_output=True, check=True).stdout
        (self.tmp / m.RUN / "lez/session-b/driver-export.tar.zst").write_bytes(data)

    def test_the_export_repacks_unchanged(self):
        self.repack(self.export())
        lines = m.zone_v040_realcl(self.ctx)
        self.assertTrue(any(x.startswith("LEZ: the zone's blocks 60..214") for x in lines))

    def test_an_altered_init_in_the_export_is_refused(self):
        # review M3: one byte of the Init's bootstrap changed in the zone's block 60 (its hash no longer recomputes)
        raw = self.export()
        header = (self.tmp / m.RUN / "eth/lc/bootstrap.ssz").read_bytes()[m.ELECTRA_BOOTSTRAP_FIXED:]
        at = raw.index(header)  # the bootstrap's light-client header, inside the Init's compact bootstrap
        self.repack(flip(raw, at + 100))
        self.fails("LEZ: block 60's hash does not recompute from its bytes")

    def blocks_borsh(self, keep: int) -> bytes:
        """the export's first `keep` blocks (borsh Vec<Block>)."""
        from verifylib import lez040
        from verifylib.lez import Reader
        raw = self.export()
        r = Reader(raw)
        r.u32()
        ends = []
        for _ in range(keep):
            r.take(80)
            r.vec(lez040.read_transaction)
            r.vec(lez040._receipt)
            r.u8()
            ends.append(r.pos)
        return keep.to_bytes(4, "little") + raw[4:ends[-1]]

    def test_a_truncated_export_is_refused(self):
        # the second reviewer's High: an export cut after the last light-client transaction (block 152), its blocks
        # and blocks.tsv's rows below it unchanged, is not the proven chain to the tip 214
        self.repack(self.blocks_borsh(152))
        self.fails("LEZ: the driver export does not hold the proven tip 214")

    def test_a_repeated_blocks_tsv_row_is_refused(self):
        # the same review: a second row for the tip (the first row is the one the journal's check reads)
        p = self.tmp / m.RUN / "checkpoint/blocks.tsv"
        rows = p.read_text().splitlines()
        tip = next(r for r in rows if r.startswith("214\t"))
        p.write_text("\n".join(rows + [tip]) + "\n")
        self.fails("LEZ: checkpoint/blocks.tsv names a block more than once")

    def test_period_update_forged_signature_with_its_source_hash_is_refused(self):
        # review M1: update_0.ssz's aggregate signature changed and SOURCE.json's recorded hash refreshed
        import hashlib
        rel = "eth/lc/update_0.ssz"
        p = self.tmp / m.RUN / rel
        b = flip(p.read_bytes(), m.ELECTRA_UPDATE_FIXED - 104 + 30)
        p.write_bytes(b)

        def rehash(rows):
            for r in rows:
                if r.get("file") == "update_0.ssz":
                    r["sha256"] = hashlib.sha256(b).hexdigest()
                    r.setdefault("split", {})["sha256"] = hashlib.sha256(b).hexdigest()
        self.edit_json("eth/lc/SOURCE.json", rehash)
        self.fails("update_0: the sync committee's BLS signature does not verify")

    def test_an_emptied_deposit_log_is_refused(self):
        # review M2: capture-1's Deposit logs removed
        f = next((self.tmp / m.RUN / "lez/inputs/capture-1").glob("deposits_*.json"))
        f.write_text("[]\n")
        self.fails("capture-1: 0 deposit logs, the proven leaf count is 1")

    def test_an_altered_deposit_amount_is_refused(self):
        # review M2: one Deposit log's amount changed: the logs no longer rebuild the proven deposit root
        f = next((self.tmp / m.RUN / "lez/inputs/capture-2").glob("deposits_*.json"))
        logs = json.loads(f.read_text())
        d = logs[1]["data"]
        word = int(d[2 + 128:2 + 192], 16) + 1
        logs[1]["data"] = d[:2 + 128] + format(word, "064x") + d[2 + 192:]
        f.write_text(json.dumps(logs))
        self.fails("capture-2: the deposit logs do not rebuild the proven deposit root (slot 0)")

    def test_removed_replay_rows_are_refused(self):
        # review M4: the vault leg's replay refusals left out of vault-checks.json
        def drop(v):
            v["replaysRefused"] = []
        self.edit_json("vault-checks.json", drop)
        with self.assertRaises(CheckFailed) as e:
            m.zone_v040_realcl(self.ctx)
        self.assertIn("replays recorded for []", str(e.exception))

    def test_a_dropped_signer_is_refused(self):
        # one participant's bit cleared (511 of 512, above two thirds): the aggregate key no longer matches
        rel = "lez/inputs/capture-2/finality_update.ssz"
        b = bytearray((self.tmp / m.RUN / rel).read_bytes())
        b[2 * m.GLOAS_HEADER + 288] &= 0xFE
        self.rehashed("capture-2", bytes(b))
        self.fails("capture-2: the sync committee's BLS signature does not verify")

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
