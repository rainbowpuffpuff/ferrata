#!/usr/bin/env python3
"""vault/script/fork_deploy.py's two departures from deploy_core.py's --dry path, each held (vault/script/
fork-rehearsal-v040-f1.sh deploys with it): the one anvil a dry attempt starts is kept running past deploy_core.py's
kill() and wait() (its pid written for the rehearsal to stop it), and the deployer is funded on it; every other process
deploy_core.py starts goes through unchanged; a second fork, a fork on another port and a leftover record are refused,
and a failure after the fork started stops it.

    python3 -I scripts/test_fork_deploy.py      (anvil and cast on PATH; a local anvil, no fork, no network)
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vault" / "script"))
import fork_deploy as fd  # noqa: E402

core = fd.core
PORT = 8549
DEPLOYER = "0x4AfFD9f7800993dc114135B5dd7DCF2b0E1F2EfA"   # the v0.4.0 zone run's (e2e/runs/zone-bridge-v040/identity.json)
FUND = 10**21


def cast(*a: str) -> str:
    return subprocess.run(["cast", *a], capture_output=True, text=True, check=True).stdout.strip()


@unittest.skipUnless(shutil.which("anvil") and shutil.which("cast"), "anvil and cast are needed")
class KeptForkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="fork-deploy-"))
        self.pid_file = self.tmp / "anvil.pid"
        self.shim = fd._Subprocess(PORT, self.pid_file, DEPLOYER, FUND)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def stop(self):
        if self.shim.started is not None and self.shim.started.poll() is None:
            self.shim.started.kill()
            self.shim.started.wait(timeout=10)

    def anvil_args(self, port=PORT):   # deploy_core.py's own form, without --fork-url (a local chain here)
        return ["anvil", "--chain-id", core.CHAIN, "--port", str(port), "--silent"]

    def test_the_fork_outlives_kill_and_wait_and_the_deployer_is_funded(self):
        self.addCleanup(self.stop)
        h = self.shim.Popen(self.anvil_args(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=core.base_env())
        self.assertIsInstance(h, fd._KeptFork)
        self.assertEqual(self.pid_file.read_text().strip(), str(self.shim.started.pid))
        h.kill()
        self.assertIsNone(h.wait())
        time.sleep(0.5)
        self.assertIsNone(self.shim.started.poll(), "the fork stopped at deploy_core.py's kill()")
        url = f"http://127.0.0.1:{PORT}"
        self.assertEqual(cast("chain-id", "--rpc-url", url), core.CHAIN)
        self.assertEqual(int(cast("balance", DEPLOYER, "--rpc-url", url)), FUND)
        with self.assertRaises(core.Stop):   # exactly one fork
            self.shim.Popen(self.anvil_args(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_a_fork_on_another_port_is_refused_before_it_starts(self):
        with self.assertRaises(core.Stop):
            self.shim.Popen(self.anvil_args(PORT + 1), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertIsNone(self.shim.started)
        self.assertFalse(self.pid_file.exists())

    def test_every_other_process_goes_through_unchanged(self):
        p = self.shim.Popen(["sh", "-c", "exit 3"])
        self.assertIsInstance(p, subprocess.Popen)
        self.assertEqual(p.wait(), 3)
        self.assertIs(self.shim.run, subprocess.run)
        self.assertIs(self.shim.DEVNULL, subprocess.DEVNULL)
        self.assertIsNone(self.shim.started)


@unittest.skipUnless(shutil.which("anvil") and shutil.which("cast"), "anvil and cast are needed")
class FailureStopsTheForkTest(unittest.TestCase):
    def test_a_stop_after_the_fork_started_stops_it(self):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="fork-deploy-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(setattr, core, "subprocess", subprocess)   # main() installs its shim in deploy_core
        (tmp / "params.json").write_text("{}")
        pid_file = tmp / "anvil.pid"

        class StoppingRun:   # deploy_core.Run whose attempt starts its fork, then stops as a failed deploy.sh would
            def __init__(self, *a, **k):
                pass

            def check(self):
                pass

            def attempt(self, dry, label):
                core.subprocess.Popen(["anvil", "--chain-id", core.CHAIN, "--port", str(PORT), "--silent"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=core.base_env())
                raise core.Stop("deploy.sh stopped (a stand-in)")

        argv = ["fork_deploy.py", "--params", str(tmp / "params.json"), "--freeze-authority", "0x" + "11" * 20,
                "--watchers", "0x" + "22" * 20, "--expect-vault", "0x" + "33" * 20, "--deployer", DEPLOYER, "--rpc",
                "http://127.0.0.1:1", "--name", f"fork-test-fork-deploy-stop-{os.getpid()}", "--logs", str(tmp),
                "--record", str(tmp / "record.json"), "--pid-file", str(pid_file), "--port", str(PORT),
                "--fund-wei", "1"]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(core, "Run", StoppingRun):
            self.assertEqual(fd.main(), 1)
        self.assertFalse(pid_file.exists(), "the pid file of a stopped fork is left")
        self.assertFalse((tmp / "record.json").exists())
        p = subprocess.run(["cast", "chain-id", "--rpc-url", f"http://127.0.0.1:{PORT}"], capture_output=True)
        self.assertNotEqual(p.returncode, 0, "the fork still answers after the failure")


class LeftoverRecordTest(unittest.TestCase):
    def test_a_record_of_the_name_stops_it_before_anything_runs(self):
        name = f"fork-test-fork-deploy-{os.getpid()}"
        rec = ROOT / "vault" / "deployments" / f"{name}.json"   # vault/.gitignore: deployments/fork-*
        rec.parent.mkdir(exist_ok=True)
        rec.write_text("{}")
        self.addCleanup(rec.unlink)
        argv = ["fork_deploy.py", "--params", "/dev/null", "--freeze-authority", "0x" + "11" * 20, "--watchers",
                "0x" + "22" * 20, "--expect-vault", "0x" + "33" * 20, "--deployer", DEPLOYER, "--rpc",
                "http://127.0.0.1:1", "--name", name, "--logs", "/dev/null", "--record", "/dev/null", "--pid-file",
                "/dev/null", "--port", str(PORT), "--fund-wei", "1"]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(core, "Run") as run:
            self.assertEqual(fd.main(), 1)
        run.assert_not_called()
        self.assertIs(core.subprocess, subprocess, "the shim was installed before the refusal")


if __name__ == "__main__":
    unittest.main(verbosity=2)
