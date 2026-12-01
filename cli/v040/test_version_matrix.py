#!/usr/bin/env python3
"""Tests for version-matrix.py. Run: python3 -I cli/v040/test_version_matrix.py"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from urllib import error as urlerror, request as urlrequest

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = Path(os.environ.get("VERSION_MATRIX_TEST_OUT", ROOT / ".scratch" / "version-matrix-test"))
SPEC = importlib.util.spec_from_file_location("version_matrix", ROOT / "cli/v040/version-matrix.py")
vm = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = vm
SPEC.loader.exec_module(vm)


def post(url, method="getSequencerStatus", params=None):
    req = urlrequest.Request(url, data=json.dumps({"jsonrpc": "2.0", "id": 17, "method": method,
                                                   "params": [] if params is None else params}).encode(),
                             headers={"Content-Type": "application/json"})
    try:
        with urlrequest.urlopen(req, timeout=5) as response:
            return response.status, response.read()
    except urlerror.HTTPError as e:
        with e:
            return e.code, e.read()


class StandInTests(unittest.TestCase):
    def test_every_stand_in_answer_is_exact_and_other_methods_fail(self):
        expected = {
            "v040": (200, ("result", "state"), "online"),
            "v041": (200, ("result", "state"), "online"),
            "v040-boot": (200, ("error", "code"), -31902),
            "rc3": (200, ("error", "code"), -32601),
            "gateway-rc3": (403, ("error", "code"), -32601),
            "unknown-null": (200, ("result",), None),
            "unknown-error": (200, ("error", "code"), -32000),
            "unknown-state": (200, ("result", "state"), "syncing"),
        }
        # getZoneId as each stand-in's LEZ version answers it (LEZ v0.4.1 serves the method; v0.4.0 and rc3's
        # jsonrpsee router answers method-not-found; the unknown kinds name no version on it either).
        zones = {
            "v041": (200, ("result",), vm.V041_ZONE),
            "v040": (200, ("error", "code"), -32601),
            "v040-boot": (200, ("error", "code"), -32601),
            "rc3": (200, ("error", "code"), -32601),
            "gateway-rc3": (403, ("error", "code"), -32601),
        }
        for kind in vm.STANDIN_KINDS:
            with self.subTest(kind=kind):
                server = vm.StandIn(kind).start()
                try:
                    status, raw = post(server.url)
                    if kind == "unknown-html":
                        self.assertEqual(status, 502)
                        self.assertIn(b"<html>", raw)
                        with self.assertRaises(ValueError):
                            json.loads(raw)
                    elif kind == "unknown-garbage":
                        self.assertEqual(status, 200)
                        with self.assertRaises(ValueError):
                            json.loads(raw)
                    else:
                        body = json.loads(raw)
                        self.assertEqual(body["id"], 17)
                        want_status, path, want = expected[kind]
                        self.assertEqual(status, want_status)
                        value = body
                        for key in path:
                            value = value[key]
                        self.assertEqual(value, want)
                    if kind == "gateway-rc3":
                        self.assertEqual(json.loads(raw)["error"]["message"],
                                         "method getSequencerStatus is not served by this gateway")
                    # The read LEZ v0.4.1 added, answered as the stand-in's version does (v0.4.1: 64 lowercase hex;
                    # v0.4.0 and rc3: method not found; the unknown kinds: the generic no-data error).
                    zone_status, zone_raw = post(server.url, "getZoneId")
                    zone = json.loads(zone_raw)
                    if kind in zones:
                        want_status, path, want = zones[kind]
                        self.assertEqual(zone_status, want_status)
                        value = zone
                        for key in path:
                            value = value[key]
                        self.assertEqual(value, want)
                        if kind == "v041":
                            self.assertEqual(zone["result"], vm.V041_ZONE)
                            self.assertRegex(vm.V041_ZONE, r"^[0-9a-f]{64}$")
                        if kind == "gateway-rc3":
                            self.assertEqual(zone["error"]["message"],
                                             "method getZoneId is not served by this gateway")
                    else:
                        self.assertEqual(zone_status, 200)
                        self.assertIn("error", zone)
                        self.assertEqual(zone["error"]["code"], -32000)
                    other_status, other_raw = post(server.url, "getLastBlockId", [3])
                    other = json.loads(other_raw)
                    self.assertEqual(other_status, 200)
                    self.assertNotIn("result", other)
                    self.assertIn("error", other)
                    self.assertEqual(other["error"]["code"], -31902 if kind == "v040-boot" else -32000)
                    self.assertEqual(server.received_methods(),
                                     ["getSequencerStatus", "getZoneId", "getLastBlockId"])
                    self.assertEqual(server.requests[2], {"method": "getLastBlockId", "params": [3]})
                finally:
                    server.close()


class ExpectationTests(unittest.TestCase):
    def test_expected_verdict_for_every_build_and_network(self):
        for build in vm.BUILDS:
            for name, tag in vm.NETWORK_TAGS.items():
                with self.subTest(build=build, network=name):
                    got = vm.expected_verdict(build, tag)
                    if tag == "unknown":
                        self.assertEqual(got, "unknown")
                    else:
                        self.assertEqual(got, "match" if vm.GENERATIONS[build] == tag else "refuse")

    def test_exact_refusal_examples(self):
        rpc = "http://127.0.0.1:1/rpc"
        self.assertEqual(vm.refusal("v0.4.0-rc3", "v0.4.0", rpc),
                         "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.0-rc3, but the "
                         "sequencer at http://127.0.0.1:1/rpc runs LEZ v0.4.0 (it serves getSequencerStatus); use the "
                         "ferrata cli/v040/build.sh builds")
        self.assertEqual(vm.refusal("v0.4.0", "v0.4.0-rc3", rpc),
                         "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.0, but the "
                         "sequencer at http://127.0.0.1:1/rpc runs a LEZ before v0.4.0 (it does not serve "
                         "getSequencerStatus, which v0.4.0 added); for the test network (LEZ v0.4.0-rc3) use the ferrata "
                         "deploy/testnet/cli-rc3/build.sh builds")
        # The v0.4.1 refusals, as cli/src/lezver.rs::refusal words them (its tests/lez_version.rs quotes the same).
        self.assertEqual(vm.refusal("v0.4.0", "v0.4.1", rpc),
                         "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.0, but the "
                         "sequencer at http://127.0.0.1:1/rpc runs LEZ v0.4.1 (it serves getZoneId, which v0.4.0 does "
                         "not; LEZ #1168 bound every signature to the zone it returns); build this ferrata with "
                         "LEZ_TAG=v0.4.1 cli/v040/build.sh")
        self.assertEqual(vm.refusal("v0.4.1", "v0.4.0", rpc),
                         "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.1, but the "
                         "sequencer at http://127.0.0.1:1/rpc runs LEZ v0.4.0 (it serves getSequencerStatus); use the "
                         "ferrata cli/v040/build.sh builds")
        self.assertEqual(vm.refusal("v0.4.1", "v0.4.0-rc3", rpc),
                         "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.1, but the "
                         "sequencer at http://127.0.0.1:1/rpc runs a LEZ before v0.4.0 (it does not serve "
                         "getSequencerStatus, which v0.4.0 added); for the test network (LEZ v0.4.0-rc3) use the ferrata "
                         "deploy/testnet/cli-rc3/build.sh builds")


class MatrixIntegrationTests(unittest.TestCase):
    def test_whole_matrix_without_rust_binaries_passes(self):
        out = OUT / "test-version-matrix"
        cmd = [sys.executable, "-I", str(ROOT / "cli/v040/version-matrix.py"), "--out", str(out)]
        p = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=300, check=False)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        report = json.loads((out / "matrix.json").read_text())
        self.assertEqual(report["summary"]["fail"], 0, (out / "matrix.md").read_text())
        self.assertEqual(report["audit"], [])
        actual = [c for c in report["results"] if c["client"].startswith(("js:", "py:"))]
        self.assertEqual(len(actual), 60)
        self.assertTrue(all(c["status"] == "pass" for c in actual))
        rust = [c for c in report["results"] if c["client"].startswith("rust:")]
        self.assertTrue(rust)
        self.assertTrue(all(c["status"] == "skip" and "no --bin" in c["reason"] for c in rust))
        self.assertTrue(all(len(c["output"]) <= 400 for c in report["results"]))
        self.assertIn("| Client | Build | Network |", (out / "matrix.md").read_text())

    def test_mutated_rc3_stand_in_answering_v040_fails(self):
        out = OUT / "test-version-matrix-mutated-rc3"
        matrix = vm.Matrix(out, network_names=["rc3"], standin_kinds={"rc3": "v040"}, include_rust=False)
        self.assertFalse(matrix.run(), "the wrong answer must not pass just because the stand-in changed")
        report = json.loads((out / "matrix.json").read_text())
        self.assertGreater(report["summary"]["fail"], 0)
        self.assertTrue(any(c["client"] == "js:ferrata-msg" and c["status"] == "fail" for c in report["results"]))
        self.assertEqual(report["results"][0]["network_expected"], "v0.4.0-rc3")

    def test_faked_signed_result_on_mismatch_fails_audit(self):
        out = OUT / "test-version-matrix-faked-signature"
        matrix = vm.Matrix(out, network_names=["v040"], include_rust=False)
        self.assertTrue(matrix.run())
        report = json.loads((out / "matrix.json").read_text())
        cell = next(c for c in report["results"]
                    if c["client"] == "js:wallet" and c["build"] == "v0.4.0-rc3")
        self.assertEqual(cell["expected"], "refuse before signing")
        cell["observed"]["signingAllowed"] = "signed"
        cell["status"], cell["reason"] = "pass", ""
        issues = vm.audit_entries([cell])
        self.assertTrue(any("signed/signing allowed on a mismatch" in issue for issue in issues), issues)

    def test_missing_rust_binary_is_skip_not_pass(self):
        out = OUT / "test-version-matrix-missing-binary"
        missing = OUT / "definitely-not-a-rust-binary-directory"
        matrix = vm.Matrix(out, bins={"v0.4.0": str(missing)}, builds=["v0.4.0"],
                           network_names=["rc3"], include_js=False, include_python=False)
        self.assertTrue(matrix.run(), "skips do not fail the exit status")
        report = json.loads((out / "matrix.json").read_text())
        self.assertEqual(report["summary"]["pass"], 0)
        self.assertEqual(report["summary"]["fail"], 0)
        self.assertGreater(report["summary"]["skip"], 0)
        self.assertTrue(all(c["status"] == "skip" and "missing executable" in c["reason"]
                            for c in report["results"]))

    def test_lez_read_without_its_version_probe_fails(self):
        # lez-read forced to rc3's decoder (no probe), in a copy: its stand-in cells must fail (review round 1, finding 1:
        # the head's read error alone passed them).
        copy = OUT / "lez-read-no-probe"
        if copy.exists():
            shutil.rmtree(copy)
        shutil.copytree(ROOT / "scripts" / "verifylib", copy / "scripts" / "verifylib")
        source = (ROOT / "scripts" / "lez-read.py").read_text()
        # The branch's probe line (getSequencerStatus, then getZoneId when that names v0.4.0 or newer).
        probe = 'probed = lez041.probe(self.site + "/rpc")'
        self.assertEqual(source.count(probe), 1)
        (copy / "scripts" / "lez-read.py").write_text(source.replace(probe, 'probed = "v0.4.0-rc3"'))
        saved, vm.LEZ_READ = vm.LEZ_READ, copy / "scripts" / "lez-read.py"
        try:
            out = OUT / "test-version-matrix-lez-read-no-probe"
            matrix = vm.Matrix(out, network_names=["v040", "v041", "rc3"], include_js=False, include_rust=False)
            self.assertFalse(matrix.run(), "a lez-read that never probes must not pass")
        finally:
            vm.LEZ_READ = saved
        cells = {c["network"]: c for c in json.loads((out / "matrix.json").read_text())["results"]}
        self.assertEqual(cells["v040"]["status"], "fail")
        self.assertIn("no version probe before the read", cells["v040"]["reason"])
        self.assertIn("lez-read selects v0.4.0-rc3, expected v0.4.0", cells["v040"]["reason"])
        self.assertEqual(cells["v041"]["status"], "fail")
        self.assertIn("lez-read selects v0.4.0-rc3, expected v0.4.1", cells["v041"]["reason"])
        self.assertIn("no version probe before the read", cells["rc3"]["reason"])

    def test_relayer_that_makes_no_lez_request_fails(self):
        # A relayer with the old order (Ethereum first, 59403b3e's parent) on the matrix's closed Ethereum port: no LEZ
        # request, exit 1. It must fail, not skip (review round 1, finding 2).
        bins = OUT / "old-order-relayer"
        bins.mkdir(parents=True, exist_ok=True)
        relayer = bins / "ferrata-relayer"
        relayer.write_text("#!/bin/sh\necho 'Error: the Ethereum endpoint did not answer within 0 s' >&2\nexit 1\n")
        relayer.chmod(0o755)
        out = OUT / "test-version-matrix-old-order-relayer"
        matrix = vm.Matrix(out, bins={"v0.4.0": str(bins)}, builds=["v0.4.0"], network_names=["rc3"],
                           include_js=False, include_python=False)
        self.assertFalse(matrix.run(), "a relayer that never reads the LEZ version must fail the matrix")
        report = json.loads((out / "matrix.json").read_text())
        cell = next(c for c in report["results"] if c["client"] == "rust:ferrata-relayer")
        self.assertEqual(cell["status"], "fail")
        self.assertIn("lezver::require was not reached", cell["reason"])

    def test_relayer_command_names_the_chain_it_pins(self):
        # Since internal review C-8, ferrata-relayer stops at once without --chain-id (or FERRATA_CHAIN_ID), before it
        # reads the LEZ version (cli/tests/lez_version.rs passes the pin for the same reason): the matrix's relayer cell
        # must pass it, or a real relayer never reaches its probe.
        matrix = vm.Matrix(OUT / "test-version-matrix-relayer-pin", bins={}, builds=["v0.4.0"], network_names=["rc3"],
                           include_js=False, include_python=False)
        network = vm.Network("rc3", "http://127.0.0.1:9", "rc3")
        cmd = matrix.signing_command("ferrata-relayer", network, Path("ferrata-relayer"))
        self.assertIn("--chain-id", cmd)
        self.assertRegex(cmd[cmd.index("--chain-id") + 1], r"^[0-9]+$")


if __name__ == "__main__":
    unittest.main(verbosity=2)
