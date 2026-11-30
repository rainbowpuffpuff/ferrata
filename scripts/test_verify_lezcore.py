#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_lezcore (offline, standard library only).

Each of `lezcore-build-1129`, `lezcore-u9-scenario-z` and `lezcore-r7-kill` passes on the repository and on a copy of
just its declared inputs; each later case alters exactly one recorded or stated value of such a copy and requires FAIL
naming what differs. Copies stay under .scratch/verify-lezcore-tests/.
"""
from __future__ import annotations

import gzip
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lezcore as cl  # noqa: E402 - registers the checks
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lezcore-tests"


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise AssertionError(f"tamper target {path}: no {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class _Base(unittest.TestCase):
    maxDiff = 5000
    CID = ""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY[cls.CID]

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


class BuildTamperTests(_Base):
    CID = "lezcore-build-1129"

    def test_passes_on_the_tree_and_on_the_copy(self):
        self.assertEqual(self.run_on(ROOT).status, "PASS")
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_a_failed_attempt_said_to_pass(self):
        _replace(self.tmp / cl.STEPS, "attempt 1 [18:35:13] lez_core-upstream: FAILED", "attempt 1 [18:35:13] lez_core-upstream: ok")
        self.assert_fails("attempt 1 lez_core-upstream")

    def test_the_failure_excerpt_not_the_log(self):
        _replace(self.tmp / cl.FAILURE, "returned error: 403", "returned error: 404")
        self.assert_fails("is not the full log's")

    def test_a_403_dropped_from_the_full_log(self):
        path = self.tmp / cl.LOG_1
        text = gzip.decompress(path.read_bytes()).decode("utf-8", "replace")
        text = text.replace("returned error: 403", "returned error: 200", 1)
        path.write_bytes(gzip.compress(text.encode("utf-8")))
        self.assert_fails("not the four tries")

    def test_a_unit_test_count(self):
        _replace(self.tmp / cl.TESTS_PATCHED, "Results: 64 passed", "Results: 63 passed")
        self.assert_fails(cl.TESTS_PATCHED)

    def test_the_mutation_not_caught(self):
        _replace(self.tmp / cl.TESTS_MUTATED, "65 passed, 1 failed", "66 passed")
        self.assert_fails(cl.TESTS_MUTATED)

    def test_a_package_hash_stated_otherwise(self):
        _replace(self.tmp / f"{cl.BUILD}/README.md", "`726426c2fbe63528", "`726426c2fbe63529")
        self.assert_fails("lgx-lez_core-upstream")

    def test_the_harness_pins_another_zip(self):
        _replace(self.tmp / cl.HARNESS, f"ZKR_SHA256={cl.ZKR_SHA256}", "ZKR_SHA256=" + "0" * 64)
        self.assert_fails("ZKR_SHA256")


class U9TamperTests(_Base):
    CID = "lezcore-u9-scenario-z"

    def test_passes_on_the_tree_and_on_the_copy(self):
        self.assertEqual(self.run_on(ROOT).status, "PASS")
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_a_scenario_check_failed(self):
        _replace(self.tmp / f"{cl.U9}/lezcore/checks.txt", "PASS set_endpoints http://127.0.0.1:19301", "FAIL set_endpoints http://127.0.0.1:19301")
        self.assert_fails("not 13 PASS")

    def test_the_view_test_failed(self):
        _replace(self.tmp / f"{cl.U9}/qmltest.txt", "PASS   : ferrata_miniapp_logos::FerrataEndpointsLogos::test_3_lezcore()",
                 "FAIL!  : ferrata_miniapp_logos::FerrataEndpointsLogos::test_3_lezcore()")
        self.assert_fails("test_3_lezcore did not pass")

    def test_a_switch_without_close(self):
        path = self.tmp / f"{cl.U9}/lezcore/lez-report.json"
        data = json.loads(path.read_text())
        for e in data["result"]["log"]:
            if e.get("kind") == "switch":
                e["read"]["calls"] = [c for c in e["read"]["calls"] if c.get("method") != "close"]
                break
        path.write_text(json.dumps(data))
        self.assert_fails("not an open wallet saved (0), closed (0), opened (0)")

    def test_a_registry_read_not_through_lez_core(self):
        path = self.tmp / f"{cl.U9}/lezcore/calls.jsonl"
        rows = [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]
        reg = next(r for r in rows if r.get("method") == "registry")
        reg["reply"]["result"]["tokens"][0]["lez_read_via"]["via"] = "the chain service (seqnet-chain)"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.assert_fails("registry reads through lez_core")

    def test_a_switch_whose_open_failed(self):
        path = self.tmp / f"{cl.U9}/lezcore/lez-report.json"
        data = json.loads(path.read_text())
        for e in data["result"]["log"]:
            if e.get("kind") == "switch":
                for c in e["read"]["calls"]:
                    if c.get("method") == "open":
                        c["reply"] = "99"
                break
        path.write_text(json.dumps(data))
        self.assert_fails("not an open wallet saved (0), closed (0), opened (0)")

    def test_no_reads_through_lez_core(self):
        path = self.tmp / f"{cl.U9}/lezcore/lez-report.json"
        data = json.loads(path.read_text())
        data["result"]["reads"] = data["result"]["reads_equal"] = 0
        path.write_text(json.dumps(data))
        self.assert_fails("reads 0, equal 0")

    def test_the_readme_reads_otherwise(self):
        path = self.tmp / f"{cl.U9}/README.md"
        text = path.read_text()
        import re as _re
        m = _re.search(r"(\d+) reads, (\d+) equal", text)
        path.write_text(text.replace(m.group(0), f"{int(m.group(1)) + 1} reads, {int(m.group(2)) + 1} equal", 1))
        self.assert_fails("does not state lez_core's")

    def test_an_operator_step_not_import(self):
        _replace(self.tmp / f"{cl.U9}/operator-steps.json", "bridge ImportRoot", "bridge SetCap")
        self.assert_fails("Init, Register ETH and ImportRoot")

    def test_the_runner_unhashed(self):
        path = self.tmp / f"{cl.U9}/artefacts-sha256.txt"
        path.write_text("".join(ln + "\n" for ln in path.read_text().splitlines() if "ferrata_miniapp_logos" not in ln))
        self.assert_fails("no hash of bin/ferrata_miniapp_logos")

    def test_another_bundle(self):
        _replace(self.tmp / f"{cl.U9}/artefacts-sha256.txt", cl.BUNDLE_SHA256, "1" * 64)
        self.assert_fails("not crown-live-3's")

    def test_the_older_module_installed(self):
        # The module of endpoints-lezcore-3 (e3e1c38e), a package the build record also made, in place of 21f9edbd's.
        _replace(self.tmp / f"{cl.U9}/artefacts-sha256.txt", "2a553f7f7f55d8f942de1e86200e16de8956c9dd650f31be39176659dbdaedb5",
                 "33aa7463fe2581c92d471b79e780ce444c717b8a8abf7354ac2fb2eedd19bd50")
        self.assert_fails("the module installed is not the build record's at 21f9edbd")

    def test_another_lez_core_package(self):
        path = self.tmp / f"{cl.U9}/lezcore/lez_core-lgx-sha256.txt"
        path.write_text("0" * 64 + "  ./logos-lez_core-module-lib.lgx\n")
        self.assert_fails("not the build record's with both patches")


class R7TamperTests(_Base):
    CID = "lezcore-r7-kill"

    def test_passes_on_the_tree_and_on_the_copy(self):
        self.assertEqual(self.run_on(ROOT).status, "PASS")
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_the_trapped_send_forwarded(self):
        _replace(self.tmp / f"{cl.R7}/lezkill/holdproxy.jsonl", '"action": "trapped (not forwarded)"', '"action": "forwarded"')
        self.assert_fails("sendTransaction actions")

    def test_lez_core_killed_first(self):
        path = self.tmp / f"{cl.R7}/lezkill/kills.log"
        lines = path.read_text().splitlines()
        path.write_text("\n".join(reversed(lines)) + "\n")
        self.assert_fails("not the module then lez_core")

    def test_a_private_transaction_while_held(self):
        path = self.tmp / f"{cl.R7}/lezkill/chain-after-kill.json"
        data = json.loads(path.read_text())
        data["lez"]["txs"].append({"block": 40, "tx": "f" * 64, "kind": "private", "reverted": False, "program": "x", "variant": "-", "visible": "Read,Issue"})
        path.write_text(json.dumps(data))
        self.assert_fails("between the kill and the claim made again")

    def test_no_burn_after_the_claim(self):
        path = self.tmp / f"{cl.R7}/lezkill/chain-end.json"
        data = json.loads(path.read_text())
        data["lez"]["txs"] = [t for t in data["lez"]["txs"] if t.get("visible") != "Burn"]
        path.write_text(json.dumps(data))
        self.assert_fails("not one private Burn after the claim")

    def test_the_readme_states_another_payment(self):
        _replace(self.tmp / f"{cl.R7}/README.md", "**997000000000000 wei**", "**998000000000000 wei**")
        self.assert_fails("does not state the 997000000000000 wei paid")

    def test_less_paid(self):
        _replace(self.tmp / f"{cl.R7}/lezkill/chain-end.json", '"balance_wei":"997000000000000"', '"balance_wei":"1"')
        self.assert_fails("the fresh address holds 1")


    def test_the_package_list_deleted(self):
        (self.tmp / f"{cl.R7}/lezkill/lgx-sha256.txt").unlink()
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "FAIL", r.lines)

    def test_u9s_two_patch_lez_core_in_its_place(self):
        # a package the build record also made, but the U.9 one (both patches), not the first-patch one R.7 installed
        _replace(self.tmp / f"{cl.R7}/lezkill/lgx-sha256.txt",
                 "6b898abb062eaab1eb425ef7a5f6abbebe36174f222b97c85eb28a89f9c2c751  lgx-lez_core-patched/",
                 "cd2c8199ab1f2be31bb1646ed120e0a173b1f588d6a82ffd2ea4f37fd805b5c8  lgx-lez_core-patched/")
        self.assert_fails("are not the build record's first-patch lez_core and module")

    def test_a_later_module_in_its_place(self):
        _replace(self.tmp / f"{cl.R7}/lezkill/lgx-sha256.txt", "11e64b39a4cf471f1ef4a6bbefbfdcbe1353ca6d25171a0761179f51a3d801e3",
                 "2a553f7f7f55d8f942de1e86200e16de8956c9dd650f31be39176659dbdaedb5")
        self.assert_fails("are not the build record's first-patch lez_core and module")

    def test_the_build_record_states_another_package(self):
        _replace(self.tmp / f"{cl.HASHES}", "6b898abb062eaab1eb425ef7a5f6abbebe36174f222b97c85eb28a89f9c2c751  lgx-lez_core-patched/",
                 "0" * 64 + "  lgx-lez_core-patched/")
        self.assert_fails("are not the build record's first-patch lez_core and module")

    def test_the_readme_names_another_package(self):
        _replace(self.tmp / f"{cl.R7}/README.md", "`6b898abb…`", "`cd2c8199…`")
        self.assert_fails("does not name lgx-lez_core-patched's package 6b898abb")


class U1TamperTests(_Base):
    CID = "lezcore-u1-logoseth"

    def test_passes_on_the_tree_and_on_the_copy(self):
        self.assertEqual(self.run_on(ROOT).status, "PASS")
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_the_release_test_failed(self):
        _replace(self.tmp / f"{cl.U1}/miniapp/qmltest.txt", "PASS   : ferrata_miniapp_logos::FerrataMiniAppLogos::test_07_checkpoint_and_private_release()",
                 "FAIL!  : ferrata_miniapp_logos::FerrataMiniAppLogos::test_07_checkpoint_and_private_release()")
        self.assert_fails("test_07_checkpoint_and_private_release did not pass")

    def test_no_release_on_ethereum(self):
        _replace(self.tmp / f"{cl.U1}/eth/transactions.tsv", "\trelease\t", "\tclaimOwed\t")
        self.assert_fails("release by release ok, not 1")

    def test_the_sunset_approved(self):
        _replace(self.tmp / f"{cl.U1}/approver/lez-sunset.decision.json", '"rejected"', '"approved"')
        self.assert_fails("the Sunset was not rejected")

    def test_lez_core_without_close(self):
        # lez_core with our first patch alone (attempt 2's package, a valid one) in place of both patches'.
        _replace(self.tmp / f"{cl.U1}/miniapp/lgx-sha256.txt", "cd2c8199ab1f2be31bb1646ed120e0a173b1f588d6a82ffd2ea4f37fd805b5c8",
                 "6b898abb062eaab1eb425ef7a5f6abbebe36174f222b97c85eb28a89f9c2c751")
        self.assert_fails("lgx-lez_core-patched is not the build record's package")

    def test_a_send_requested_by_another_module(self):
        _replace(self.tmp / f"{cl.U1}/approver/prompts.jsonl", "Requested by: tx_sender_module", "Requested by: some_other_module")
        self.assert_fails("signing requests from tx_sender_module")

    def test_a_send_not_approved(self):
        _replace(self.tmp / f"{cl.U1}/approver/release.decision.json", '"status":"ok"', '"status":"error"')
        self.assert_fails("release.decision.json: not one approval")

    def test_a_read_answered_with_another_value(self):
        _replace(self.tmp / f"{cl.U1}/miniapp/lez-report.json", '"answered":true,"bytes":580,"equal":true',
                 '"answered":true,"bytes":580,"equal":false')
        self.assert_fails("not every read equal or unanswered", "1 answered and not equal")

    def test_reads_that_do_not_sum(self):
        _replace(self.tmp / f"{cl.U1}/miniapp/lez-report.json", '"reads_unanswered":156', '"reads_unanswered":155')
        self.assert_fails("not every read equal or unanswered", "'reads_unanswered': 155")

    def test_a_read_unanswered_where_the_chain_service_read_a_value(self):
        path = self.tmp / f"{cl.U1}/miniapp/lez-report.json"
        _replace(path, '"answered":true,"bytes":580,"equal":true', '"answered":false,"equal":null')
        _replace(path, '"reads_equal":190', '"reads_equal":189')
        _replace(path, '"reads_unanswered":156', '"reads_unanswered":157')
        _replace(self.tmp / f"{cl.U1}/README.md", "346 reads: 190 equal, 156 unanswered", "346 reads: 189 equal, 157 unanswered")
        self.assert_fails("1 reads unanswered by lez_core where the chain service read a value")

    def test_a_private_read_not_equal(self):
        _replace(self.tmp / f"{cl.U1}/miniapp/lez-report.json", '"bytes":0,"equal":true,"head":21,"kind":"private"',
                 '"bytes":0,"equal":false,"head":21,"kind":"private"')
        self.assert_fails("19 private reads logged, 1 not equal")

    def test_a_send_not_sent(self):
        path = self.tmp / f"{cl.U1}/miniapp/lez-report.json"
        text = path.read_text()
        i = text.index('"kind":"send"')
        j = text.rindex('"success":true', 0, text.index('"what":', i)) if '"success":true' in text[:text.index('"what":', i)] else None
        self.assertIsNotNone(j)
        path.write_text(text[:j] + '"success":false' + text[j + len('"success":true'):])
        self.assert_fails("2 sends logged, not each sent")

    def test_a_send_approved_twice(self):
        _replace(self.tmp / f"{cl.U1}/run.log", "smh_eb6eeb18622ba84edb0a8b9a4bf697c29", "smh_8d22aae685c0ab8010a46859b5d1f1388")
        self.assert_fails("13 approvals (12 requests)")

    def test_the_readme_misstates_the_private_reads(self):
        _replace(self.tmp / f"{cl.U1}/README.md", "the private holding 19 of 19 equal", "the private holding 20 of 20 equal")
        self.assert_fails("does not state lez_core's 346 reads")

    def test_another_module_package(self):
        path = self.tmp / f"{cl.U1}/miniapp/lgx-sha256.txt"
        lines = path.read_text().splitlines()
        path.write_text("".join(("0" * 64 + ln[64:] if "lgx-ferrata_bridge_module" in ln else ln) + "\n" for ln in lines))
        self.assert_fails("lgx-ferrata_bridge_module is not the build record's package")


if __name__ == "__main__":
    unittest.main()
