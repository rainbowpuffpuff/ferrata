#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_privacy_real040 (offline, standard library only).

`lez040-privacy-real` passes on the repository and on a copy of just its declared inputs. Each later case alters
exactly one recorded or stated value of that copy and requires FAIL with a diagnostic naming the difference. Copies
stay under .scratch/verify-privacy-real040-tests/.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_privacy_real040 as mod  # noqa: E402 - registers the check
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402
from verifylib.history import resolve_spec  # noqa: E402 - the pinned commit as recorded before the history rewrite

SCRATCH = ROOT / ".scratch" / "verify-privacy-real040-tests"
CID = "lez040-privacy-real"
RECORD = Path(mod.RECORD)


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) < 1:
        raise AssertionError(f"tamper target {path}: no {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _edit_json(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def _flip_hex(h: str, at: int) -> str:
    """h with the hex digit at `at` (counted after any 0x) changed."""
    pre = "0x" if h.startswith("0x") else ""
    body = h.removeprefix("0x")
    return pre + body[:at] + ("0" if body[at] != "0" else "1") + body[at + 1:]


class PrivacyReal040TamperTests(unittest.TestCase):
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
        self.rec = self.tmp / RECORD
        proofs = json.loads((self.rec / "proofs.json").read_text(encoding="utf-8"))
        self.sealed = [i for i, r in enumerate(proofs["releases"]) if r.get("seal")]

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
        self.assertTrue(self.sealed, "the record holds no release seal to tamper with")

    def test_10_a_flipped_seal_byte_fails(self):
        i = self.sealed[0]
        _edit_json(self.rec / "proofs.json", lambda p: p["releases"][i].update(seal=_flip_hex(p["releases"][i]["seal"], 100)))
        self.assert_fails("its seal does not verify for release_31 and its journal")

    def test_11_another_journal_fails(self):
        name = f"release-{self.sealed[0]:02d}"

        def change(j):
            j[name]["journal"] = _flip_hex(j[name]["journal"], 10)
        _edit_json(self.rec / "release-journals.json", change)
        self.assert_fails(f"{name}: release-journals.json's journal_sha256 (Groth16 or succinct) is not its journal's")

    def test_12_a_release_verified_once_fails(self):
        i = self.sealed[-1]
        _edit_json(self.rec / "proofs.json", lambda p: p["releases"][i].update(verified=["succinct"]))
        self.assert_fails("not both its Groth16 and succinct receipts")

    def test_13_another_release_program_fails(self):
        _replace(self.tmp / mod.IMAGE_IDS, "`release_31` | `0xf279af41", "`release_31` | `0xf279af42")
        self.assert_fails("not release_31")

    def test_14_a_dev_mode_run_fails(self):
        _edit_json(self.rec / "generated" / "results.json", lambda r: r["proofs"].update(mode="dev"))
        self.assert_fails("generated/results.json proofs.mode 'dev'")

    def test_15_a_failing_gate_fails(self):
        cr = mod._check_results(self.tmp)
        _edit_json(self.rec / "generated" / "results.json", lambda r: r["gate"][cr.GATE_PRIVATE[0]].update({"pass": False}))
        self.assert_fails("generated: check-results 1 gate:")

    def test_16_an_unpruned_claim_fails(self):
        _edit_json(self.rec / "proofs.json", lambda p: p["lez_private_transactions"][3].update(claim_is_pruned=False))
        self.assert_fails("not a succinct proof with its claim pruned")

    def test_17_a_proving_time_unlike_the_summary_fails(self):
        _edit_json(self.rec / "proofs.json",
                   lambda p: p["lez_private_transactions"][0].update(prove_s=p["lez_private_transactions"][0]["prove_s"] + 1))
        self.assert_fails("prove_s is not the proofs' own times")

    def test_18_another_prover_fails(self):
        _edit_json(self.rec / "proofs.json", lambda p: p["gpu_container"].update(r0vm_version="risc0-r0vm 3.0.5"))
        self.assert_fails("not 3.1.0")

    def test_19_a_missing_transaction_fails(self):
        _edit_json(self.rec / "proofs.json", lambda p: p["lez_private_transactions"].pop())
        self.assert_fails("private LEZ transactions, not the 40 claims and burns in order")

    def test_20_a_readme_count_unlike_the_record_fails(self):
        text = (self.rec / "README.md").read_text(encoding="utf-8")
        n = sum(1 for _ in self.sealed)
        _replace(self.rec / "README.md", f"**{n} of 20** releases", f"**{n - 1} of 20** releases")
        self.assertNotEqual(text, (self.rec / "README.md").read_text(encoding="utf-8"))
        self.assert_fails("README.md does not state")

    def test_21_a_duplicated_seal_fails(self):
        if len(self.sealed) < 2:
            self.skipTest("fewer than two seals")
        a, b = self.sealed[0], self.sealed[1]
        _edit_json(self.rec / "proofs.json", lambda p: p["releases"][b].update(seal=p["releases"][a]["seal"]))
        self.assert_fails("two releases carry the same seal")

    def test_22_dev_tables_unlike_the_published_fail(self):
        if not (self.rec / "dev").is_dir():
            self.skipTest("no dev/ in the record")
        _replace(self.rec / "dev" / "summary.md", "|", "!")
        self.assert_fails("dev: check-results 5 published: summary.md")


    # Review B (a fresh reviewer at cc9c326d): each of these passed before the check was strengthened.
    def test_23_a_journal_of_another_run_fails(self):
        import hashlib
        name = f"release-{self.sealed[0]:02d}"

        def change(j):
            jb = bytearray(bytes.fromhex(j[name]["journal"].removeprefix("0x")))
            jb[76] ^= 0x01  # the vault address
            j[name]["journal"] = "0x" + jb.hex()
            j[name]["journal_sha256"] = j[name]["journal_sha256_succinct"] = hashlib.sha256(bytes(jb)).hexdigest()
        _edit_json(self.rec / "release-journals.json", change)
        self.assert_fails(f"{name}: its journal does not name this run's chain")

    def test_24_a_repeated_journal_fails(self):
        a, b = (f"release-{i:02d}" for i in self.sealed[:2])
        _edit_json(self.rec / "release-journals.json", lambda j: j.update({b: dict(j[a])}))
        self.assert_fails(f"{b}: its journal is another release's")

    def test_25_fake_receipts_in_the_tables_fail(self):
        _edit_json(self.rec / "generated" / "results.json",
                   lambda r: r["proofs"]["steps"]["claim, private (default)"].update(kinds=["fake"]))
        self.assert_fails("kinds is ['fake'], not ['succinct']")

    def test_26_a_public_check_not_held_fails(self):
        _edit_json(self.rec / "generated" / "results.json", lambda r: r["proofs"]["steps"]["burn, private holding"]
                   ["public_checks"].update(claim_is_ok_of_journal=[0, 20]))
        self.assert_fails("public_checks: claim_is_ok_of_journal not 20 of 20")

    def test_27_dev_tables_as_the_real_summary_fail(self):
        shutil.copy2(self.rec / "dev" / "summary.md", self.rec / "generated" / "summary.md")
        self.assert_fails("generated/summary.md says proofs: **dev**, not real")

    def test_28_no_dev_run_fails(self):
        shutil.rmtree(self.rec / "dev")
        self.assert_fails("dev/ is missing")

    def test_29_a_proof_line_unlike_proofs_json_fails(self):
        _replace(self.rec / "logs" / "lez-half.log", "lez:burn:private:07: proven in ", "lez:burn:private:07: proven in 1")
        self.assert_fails("logs/lez-half.log: lez:burn:private:07's line")

    def test_30_a_failed_vault_half_fails(self):
        _replace(self.rec / "logs" / "vault-half.log", "[PASS] test_privacySuite_ethereumHalf()", "[FAIL] test_privacySuite_ethereumHalf()")
        self.assert_fails("the vault half with the real verifier did not pass")

    def test_31_a_gpu_run_fails(self):
        _edit_json(self.rec / "proofs.json", lambda p: p["gpu_container"].update(gpu="NVIDIA L4, 23034 MiB", nproc=8))
        self.assert_fails("not the CPU-only")

    def test_32_a_control_receipt_unlike_its_hash_fails(self):
        _edit_json(self.rec / "controls.json", lambda c: c[3].update(sha256="0" * 64))
        self.assert_fails("controls.json: ")

    def test_33_a_readme_release_time_unlike_the_record_fails(self):
        _replace(self.rec / "README.md", "10.6–10.8 s, median 10.7 s", "1.6–1.8 s, median 1.7 s")
        self.assert_fails("README.md does not state")

    def test_34_another_bridge_program_fails(self):
        _edit_json(self.rec / "proofs.json", lambda p: p.update(bridge_image_id="00" * 32))
        self.assert_fails("is not docs/image-ids.md's ferrata_bridge_040")

    def test_35_a_release_not_verified_in_the_finish_log_fails(self):
        _replace(self.rec / "logs" / "finish.txt", "verify-groth16 0", "verify-groth16 1")
        self.assert_fails("logs/releases.txt or finish.txt")
    # Review C (a fresh reviewer at 64026368).
    def test_36_the_mock_verifier_run_as_the_real_one_fails(self):
        shutil.copy2(self.rec / "logs" / "vault-half-mock-verifier.log", self.rec / "logs" / "vault-half.log")
        self.assert_fails("not the run with RiscZeroGroth16Verifier")

    def test_37_a_control_outside_the_tree_fails(self):
        _edit_json(self.rec / "controls.json", lambda c: c[0].update(path="/" + c[0]["path"]))
        self.assert_fails("controls.json: /")

    # Review k11 (High): each seal and journal bound to its own public release. Each of these passed before.
    def _edit_release(self, i: int, change) -> None:
        path = self.rec / mod.PUBLIC_RELEASES
        rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()]
        change(rows[i])
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    @staticmethod
    def _set_word(calldata: str, k: int, word: str) -> str:
        """calldata with the k-th 32-byte word after the selector replaced by `word` (64 hex digits)."""
        at = 2 + 8 + 64 * k
        return calldata[:at] + word + calldata[at + 64:]

    def test_38_two_releases_proof_material_swapped_fails(self):
        # The reviewer's reproduction: release-00's and release-01's seals, receipts and journals exchanged, each seal
        # still with its own journal, the names kept in order.
        def swap(p):
            a, b = p["releases"][0], p["releases"][1]
            p["releases"][0], p["releases"][1] = dict(b, name=a["name"]), dict(a, name=b["name"])
        _edit_json(self.rec / "proofs.json", swap)
        _edit_json(self.rec / "release-journals.json",
                   lambda j: j.update({"release-00": j["release-01"], "release-01": j["release-00"]}))
        self.assert_fails("release-00: its journal's NOut")

    def test_39_a_public_release_unlike_its_journal_fails(self):
        other = "00" * 12 + "11" * 20

        def change(r):
            r["calldata"] = self._set_word(r["calldata"], 2, other)   # ReleaseRequest.recipient
            r["logs"][0]["topics"][3] = "0x" + other                    # Release's indexed recipient
        self._edit_release(0, change)
        self.assert_fails("release-00: its journal's recipient")

    def test_40_a_reused_nout_fails(self):
        rows = [json.loads(ln) for ln in (self.rec / mod.PUBLIC_RELEASES).read_text(encoding="utf-8").splitlines()]
        first = rows[0]["calldata"][2 + 8 + 64 * 6:2 + 8 + 64 * 7]

        def change(r):
            r["calldata"] = self._set_word(r["calldata"], 6, first)    # ReleaseRequest.nullifier: release-00's
            r["logs"][0]["topics"][1] = "0x" + first
        self._edit_release(1, change)
        self.assert_fails("release-01: its journal's NOut")
        self.assert_fails("two public releases carry the same NOut")

    def test_41_a_release_transaction_with_another_seal_fails(self):
        rows = [json.loads(ln) for ln in (self.rec / mod.PUBLIC_RELEASES).read_text(encoding="utf-8").splitlines()]
        seal1 = rows[1]["calldata"][2 + 8 + 64 * 9:]
        self._edit_release(0, lambda r: r.update(calldata=r["calldata"][:2 + 8 + 64 * 9] + seal1))
        self.assert_fails("release-00: the seal its release transaction carries is not proofs.json's")

    def test_42_a_release_event_unlike_the_journal_fails(self):
        def change(r):
            data = r["logs"][0]["data"]
            r["logs"][0]["data"] = data[:2] + f"{1:064x}" + data[2 + 64:]   # Release's amount
        self._edit_release(0, change)
        self.assert_fails("release-00: its Release event's amount")

    def test_43_a_missing_public_release_fails(self):
        path = self.rec / mod.PUBLIC_RELEASES
        path.write_text("".join(path.read_text(encoding="utf-8").splitlines(keepends=True)[:-1]), encoding="utf-8")
        self.assert_fails(f"{mod.PUBLIC_RELEASES}: ")

    def test_44_the_release_abi_constants(self):
        # The selector and event topic the check reads are keccak256 of the vault's signatures
        # (vault/src/FerrataVault.sol: release(ReleaseRequest,bytes), event Release); the domain is bridge-core's.
        import hashlib
        import importlib.util
        spec = importlib.util.spec_from_file_location("fetch_mainnet_e2e", ROOT / "scripts/fetch-mainnet-e2e.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(mod.RELEASE_SELECTOR, m.keccak256(
            b"release((address,uint8,address,address,uint256,bytes32,bytes32),bytes)")[:4].hex())
        self.assertEqual(mod.RELEASE_TOPIC, m.keccak256(
            b"Release(bytes32,address,address,uint256,address,uint256,bytes32)").hex())
        self.assertEqual(mod.RELEASE_DOMAIN, hashlib.sha256(b"ferrata/vault/release/v2").digest())
        core = (ROOT / "bridge/crates/ferrata-bridge-core/src/encoding.rs").read_text(encoding="utf-8")
        self.assertIn(f'pub const RELEASE_DOMAIN: Hash = hex32("{mod.RELEASE_DOMAIN.hex()}");', core)

    def test_45_one_dev_deposit_gas_plus_one_fails(self):
        # Start with the passing pre-F-1 comparison and alter one gas figure, not a pre-existing baseline mismatch.
        _replace(self.rec / "dev" / "results.json", '"deposit A by leaf index": [\n   140664,',
                 '"deposit A by leaf index": [\n   140665,')
        self.assert_fails("dev: check-results 5 published: results.json")

    def test_46_dev_shifted_uniformly_to_post_f1_gas_fails(self):
        # Exact current gas in dev/ used to be hidden by subtracting 44 again. No arithmetic normalization is allowed.
        # The shifts are read from the published tables (each list's figures must move by one constant), so the
        # fixture keeps matching them when a vault-library change moves them again (F-1's -44; R.4's exits -6 on
        # deposits and +26 on releases, ADR 0066).
        dev_path = self.rec / "dev" / "results.json"
        published = json.loads((self.tmp / mod.DEV_PUBLISHED / "results.json").read_text(encoding="utf-8"))["gas"]
        dev_gas = json.loads(dev_path.read_text(encoding="utf-8"))["gas"]
        shifts = {}
        for key in ("deposit A by leaf index", "deposit B by leaf index", "release distinct values",
                    "release naive distinct values"):
            deltas = {p - d for p, d in zip(published[key], dev_gas[key])}
            self.assertEqual((len(deltas), len(published[key])), (1, len(dev_gas[key])), key)
            shifts[key] = deltas.pop()
        self.assertEqual(shifts["deposit A by leaf index"], shifts["deposit B by leaf index"])
        self.assertEqual(shifts["release distinct values"], shifts["release naive distinct values"])
        deposit, release = shifts["deposit A by leaf index"], shifts["release distinct values"]
        self.assertNotEqual(deposit, 0, "the published deposits are the pre-F-1 record's: nothing to hide")

        def shift_by(delta):
            def shift_match(m):
                return m.group(1) + re.sub(r"\d+", lambda d: str(int(d.group()) + delta), m.group(2)) + m.group(3)
            return shift_match

        for name, pattern, delta, expected in (
                ("results.json", r'("deposit [AB] by leaf index": \[)([^\]]*)(\])', deposit, 2),
                ("results.json", r'("release (?:naive )?distinct values": \[)([^\]]*)(\])', release, 2),
                ("summary.md", r"(- Ethereum gas used, deposits by leaf index \(universe A\): \[)([^\]]*)(\])", deposit, 1),
                ("summary.md", r"(- Ethereum gas used, releases: distinct values \[)([^\]]*)(\])", release, 1),
                ("summary.md", r"(\(NOut of the release statement\), \[)([^\]]*)(\] \(naive\))", release, 1)):
            path = self.rec / "dev" / name
            text, count = re.compile(pattern).subn(shift_by(delta), path.read_text(encoding="utf-8"))
            self.assertEqual(count, expected, (name, pattern))
            path.write_text(text, encoding="utf-8")
        cr = mod._check_results(self.tmp)
        for name in cr.FILES:
            dev = (self.rec / "dev" / name).read_text(encoding="utf-8")
            current = (self.tmp / mod.DEV_PUBLISHED / name).read_text(encoding="utf-8")
            self.assertEqual(cr.normalise(dev), cr.normalise(current), f"fixture is not the current {name}")
        self.assert_fails("dev: check-results 5 published: results.json")

    def test_47_changed_pinned_baseline_blob_fails(self):
        # Change only a proving time in a simulated git response: check 5 would ignore it, but the sha256 pin must not.
        target = resolve_spec(ROOT, f"{mod.PRE_F1_DEV_COMMIT}:{mod.DEV_PUBLISHED}/results.json")
        real_run = subprocess.run

        def changed_git(*args, **kwargs):
            result = real_run(*args, **kwargs)
            argv = args[0] if args else kwargs.get("args", ())
            if len(argv) >= 3 and argv[:2] == ["git", "show"] and argv[2] == target:
                body = result.stdout.replace(b'"min": 0.976500172', b'"min": 0.976500173', 1)
                self.assertNotEqual(body, result.stdout)
                return subprocess.CompletedProcess(result.args, result.returncode, body, result.stderr)
            return result

        with mock.patch.object(mod.subprocess, "run", side_effect=changed_git):
            self.assert_fails(f"dev: pre-F-1 baseline {mod.DEV_PUBLISHED}/results.json at "
                              f"{mod.PRE_F1_DEV_COMMIT} has sha256")

if __name__ == "__main__":
    unittest.main(verbosity=2)
