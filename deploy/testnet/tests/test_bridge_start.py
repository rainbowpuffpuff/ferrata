#!/usr/bin/env python3
"""V040-REDEPLOY §3.7: ferrata-bridge-start preserves the checkpoint-fee recipient, and on a v0.4.0 host refuses a
relayer gas ceiling (bridge.env's FERRATA_MAX_GAS) below the padded gas of the vault's first release (V040-LIVE-ROUNDTRIP
§1).

Run: python3 -I deploy/testnet/tests/test_bridge_start.py
Scratch stays in .scratch/ (as the other tests here); JSON-RPC is a loopback stand-in and systemctl is a PATH stub.
"""
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRIPT = HERE.parent / "host/bin/ferrata-bridge-start"
SCRATCH = ROOT / ".scratch"
VAULT = "0x" + "19" * 20
CONFIG_ID = "0x" + "42" * 32
PROVER = "0x" + "3c" * 20


class Rpc(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method, params = q["method"], q["params"]
        if method == "eth_chainId":
            result = hex(11155111)
        elif method == "eth_blockNumber":
            result = hex(100)
        elif method == "eth_getCode":
            result = "0x6000" if int(params[1], 16) >= 100 else "0x"
        elif method == "eth_getStorageAt":
            result = CONFIG_ID
        elif method == "eth_getBalance":
            result = "0x1"
        else:
            self.send_error(500, method)
            return
        body = json.dumps({"jsonrpc": "2.0", "id": q["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class BridgeStart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(exist_ok=True)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Rpc)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.rpc = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="test-bridge-start-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)
        bridge = self.d / "bridge"
        bridge.mkdir()
        (bridge / "params.json").write_text(json.dumps({"vault": VAULT, "lezConfigId": CONFIG_ID}))
        (bridge / "config.json").write_text(json.dumps({"vault": VAULT}))
        (bridge / "addresses.json").write_text(json.dumps({
            "watcher": "0x" + "11" * 20,
            "relayer": "0x" + "22" * 20,
        }))
        self.env_file = self.d / "bridge.env"
        self.systemctl_log = self.d / "systemctl.log"
        stub = self.d / "bin/systemctl"
        stub.parent.mkdir()
        stub.write_text("""#!/bin/sh
printf '%s\n' "$*" >> "$SYSTEMCTL_LOG"
if [ "$1" = is-active ]; then
  shift
  for unit do echo active; done
fi
""")
        stub.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": str(stub.parent) + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
            "FERRATA_BRIDGE_DIR": str(bridge),
            "FERRATA_BRIDGE_ENV": str(self.env_file),
            "FERRATA_LEZ_TAG": "v0.4.0",
            "FERRATA_LEZ_TAG_FILE": str(self.d / "no-lez-tag"),
            # The relayer's unit as this tree installs it (its Environment= line sets the ceiling).
            "FERRATA_RELAYER_UNIT": str(HERE.parent / "host/systemd/ferrata-bridge-relayer.service"),
            "SYSTEMCTL_LOG": str(self.systemctl_log),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.env.pop("FERRATA_CHECKPOINT_PROVER", None)

    def tearDown(self):
        self.temp.cleanup()

    def start(self, *args):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--vault", VAULT, "--rpc", self.rpc, *args],
            env=self.env, capture_output=True, text=True, timeout=30,
        )

    def test_non_dry_preserves_prover_and_other_operator_lines(self):
        self.env_file.write_text(
            f"FERRATA_CHECKPOINT_PROVER={PROVER}\n"
            "FERRATA_OPERATOR_SETTING=keep me\n"
            "FERRATA_FROM_BLOCK=1\n"
            "# retained operator comment\n"
            "FERRATA_ETH_RPC=http://stale.invalid\n"
        )
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = self.env_file.read_text().splitlines()
        self.assertIn(f"FERRATA_CHECKPOINT_PROVER={PROVER}", lines)
        self.assertIn("FERRATA_OPERATOR_SETTING=keep me", lines)
        self.assertIn("# retained operator comment", lines)
        self.assertIn("FERRATA_FROM_BLOCK=100", lines)
        self.assertNotIn("FERRATA_FROM_BLOCK=1", lines)
        self.assertNotIn("FERRATA_ETH_RPC=http://stale.invalid", lines)
        self.assertEqual(sum(line.startswith("FERRATA_VAULT=") for line in lines), 1)
        self.assertIn("enable --now ferrata-bridge-relayer.service", self.systemctl_log.read_text())
        self.assertEqual(json.loads(result.stdout)["units"], {
            "ferrata-bridge-relayer.service": "active",
            "ferrata-bridge-monitor.service": "active",
            "ferrata-bridge-prover.service": "active",
        })

    def test_a_new_vault_moves_the_old_vaults_relayer_and_watcher_state_aside(self):
        # The relayer refuses a state directory bound to another vault (identity.json) and the monitor a state file of
        # another vault: a redeploy must not leave both units restarting for good. Same vault: nothing moves.
        bridge = self.d / "bridge"
        state = bridge / "relayer/state"
        state.mkdir(parents=True)
        (state / "identity.json").write_text("{}")
        watcher = bridge / "watcher/monitor-state.json"
        watcher.parent.mkdir(parents=True)
        watcher.write_text("{}")
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\nFERRATA_VAULT={VAULT.upper().replace('0X', '0x')}\n")
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["archived"], [])
        self.assertTrue(state.is_dir() and watcher.is_file(), "the same vault's state was moved")
        self.assertNotIn("stop ", self.systemctl_log.read_text())
        old = "0x" + "99" * 20
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\nFERRATA_VAULT={old}\n")
        self.systemctl_log.unlink()
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        archived = json.loads(result.stdout)["archived"]
        self.assertEqual(len(archived), 2, archived)
        self.assertFalse(state.exists() or watcher.exists(), "the old vault's state is still where the units read it")
        for path in archived:
            self.assertIn(f".vault-{old}-", path)
            self.assertTrue(pathlib.Path(path).exists())
        self.assertTrue((pathlib.Path(archived[0]) / "identity.json").exists(), "kept, not deleted")
        log = self.systemctl_log.read_text().splitlines()
        self.assertTrue(log[0].startswith("stop "), log)
        self.assertTrue(any(line.startswith("enable --now") for line in log[1:]), log)

    def test_a_prover_from_the_environment_is_saved_for_the_checkpoint_job(self):
        # Review round 1: the start accepted a prover exported in the operator's shell and wrote none, so the
        # checkpoint job (bridge.env only) found no recipient. The checked recipient is saved, once.
        self.env_file.write_text("FERRATA_OPERATOR_SETTING=keep me\n")
        self.env["FERRATA_CHECKPOINT_PROVER"] = PROVER
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = self.env_file.read_text().splitlines()
        self.assertEqual([ln for ln in lines if ln.startswith("FERRATA_CHECKPOINT_PROVER=")],
                         [f"FERRATA_CHECKPOINT_PROVER={PROVER}"])
        self.assertIn("FERRATA_OPERATOR_SETTING=keep me", lines)

    def test_dry_requires_a_nonzero_v040_prover(self):
        for label, value in (("missing", None), ("zero", "0x" + "00" * 20), ("malformed", "0x1234")):
            with self.subTest(case=label):
                self.env_file.write_text("" if value is None else f"FERRATA_CHECKPOINT_PROVER={value}\n")
                before = self.env_file.read_text()
                result = self.start("--dry")
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                report = json.loads(result.stdout)
                self.assertFalse(report["ok"])
                self.assertIn("FERRATA_CHECKPOINT_PROVER", report["stop"])
                self.assertIn("nonzero", report["stop"])
                self.assertEqual(self.env_file.read_text(), before)
                self.assertFalse(self.systemctl_log.exists())
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\n")
        result = self.start("--dry")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(json.loads(result.stdout)["ok"])
        self.assertEqual(self.env_file.read_text(), f"FERRATA_CHECKPOINT_PROVER={PROVER}\n")
        self.assertFalse(self.systemctl_log.exists())

    def test_a_relayer_gas_ceiling_below_the_first_release_is_refused(self):
        # A second reviewer of V040-LIVE-ROUNDTRIP.md, H1, and round 2's M-2: the relayer pads the node's estimate for a
        # release (x 1.3 + 20,000) and refuses it above FERRATA_MAX_GAS. The estimate allowed for the vault's first live
        # release: 908,958 used on the Amsterdam devnet, + 30,000 for the relay fee's payment, + 5% (the node's estimate
        # over gas used) = 985,906, padded 1,301,677. A bridge.env line below that is refused before anything starts,
        # round 1's floor (1,201,645, the padded gas used) and the old unit's 1,300,000 among them; none means the unit's
        # 1,400,000.
        estimate = -(-(908_958 + 30_000) * 105 // 100)
        need = estimate * 13 // 10 + 20_000
        self.assertEqual((estimate, need), (985_906, 1_301_677))
        for label, value in (("the relayer's own default", "1000000"), ("round 1's floor, the padded gas used", "1201645"),
                             ("the old unit's", "1300000"), ("one gas short", str(need - 1)),
                             ("not a whole number", "1.3e6"), ("empty", "")):
            with self.subTest(case=label):
                self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\nFERRATA_MAX_GAS={value}\n")
                before = self.env_file.read_text()
                result = self.start("--dry")
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                report = json.loads(result.stdout)
                self.assertFalse(report["ok"])
                self.assertIn("FERRATA_MAX_GAS", report["stop"])
                self.assertIn(str(need), report["stop"])
                self.assertEqual(self.env_file.read_text(), before)
                self.assertFalse(self.systemctl_log.exists())
        # The last line counts (systemd reads the file so): a low line followed by an adequate one passes.
        for lines, effective in (("", 1_400_000), (f"FERRATA_MAX_GAS={need}\n", need),
                                 ("FERRATA_MAX_GAS=900000\nFERRATA_MAX_GAS=1500000\n", 1_500_000)):
            with self.subTest(lines=lines):
                self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\n{lines}")
                result = self.start("--dry")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout)["relayer_max_gas"], effective)
        # Started for real, the operator's line stays in bridge.env (it is not one of the lines the start manages).
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\nFERRATA_MAX_GAS=1400000\n")
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("FERRATA_MAX_GAS=1400000", self.env_file.read_text().splitlines())
        self.assertIn("enable --now ferrata-bridge-relayer.service", self.systemctl_log.read_text())

    def test_bridge_env_is_read_as_systemd_reads_it(self):
        # A second reviewer, round 2 L-3: systemd's EnvironmentFile= takes `  FERRATA_MAX_GAS=900000` and
        # `FERRATA_MAX_GAS = 900000` as 900000 and `FERRATA_MAX_GAS="1500000"` as 1500000 (probed with systemd-run); the
        # start had ignored the first two (reporting the unit's ceiling while the relayer would run at 900,000) and refused
        # the third. A line naming the variable some other way is refused rather than guessed at.
        for label, line in (("leading blanks", "  FERRATA_MAX_GAS=900000"), ("blanks around =", "FERRATA_MAX_GAS = 900000"),
                            ("a tab and blanks", "\tFERRATA_MAX_GAS =\t900000  "), ("export", "export FERRATA_MAX_GAS=1500000"),
                            ("an unclosed quote", 'FERRATA_MAX_GAS="1500000'), ("no value", "FERRATA_MAX_GAS")):
            with self.subTest(refused=label):
                self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\n{line}\n")
                result = self.start("--dry")
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("FERRATA_MAX_GAS", json.loads(result.stdout)["stop"])
        for label, line, effective in (("double quotes", 'FERRATA_MAX_GAS="1500000"', 1_500_000),
                                       ("single quotes", "FERRATA_MAX_GAS='1500000'", 1_500_000),
                                       ("blanks around", "  FERRATA_MAX_GAS = 1500000  ", 1_500_000),
                                       ("a comment", "# FERRATA_MAX_GAS=1", 1_400_000),
                                       ("a comment with ;", "; FERRATA_MAX_GAS=1", 1_400_000)):
            with self.subTest(read=label):
                self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\n{line}\n")
                result = self.start("--dry")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout)["relayer_max_gas"], effective)

    def test_without_a_bridge_env_line_the_ceiling_is_the_installed_units(self):
        # A second reviewer, round 2 L-2: with no bridge.env line the start reported 1,300,000 whatever unit was
        # installed; a unit from before this tree's sets none, and the relayer then runs at its built-in 1,000,000.
        unit_src = (HERE.parent / "host/systemd/ferrata-bridge-relayer.service").read_text()
        unit = self.d / "ferrata-bridge-relayer.service"
        self.env["FERRATA_RELAYER_UNIT"] = str(unit)
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\n")
        for label, text, dropin, effective in (
            ("this tree's unit", unit_src, None, 1_400_000),
            ("a drop-in raising it", unit_src, "[Service]\nEnvironment=FERRATA_MAX_GAS=1500000\n", 1_500_000),
            ("a drop-in in another section", unit_src, "[Unit]\nEnvironment=FERRATA_MAX_GAS=1\n", 1_400_000),
            ("an old unit (no line)", unit_src.replace("Environment=FERRATA_MAX_GAS=1400000\n", ""), None, None),
            ("an old unit's 1,000,000", unit_src.replace("FERRATA_MAX_GAS=1400000", "FERRATA_MAX_GAS=1000000"), None, None),
            ("a drop-in clearing Environment=", unit_src, "[Service]\nEnvironment=\n", None),
            ("no unit installed", None, None, None),
        ):
            with self.subTest(case=label):
                self.assertIn("Environment=FERRATA_MAX_GAS=1400000\n", unit_src)
                unit.unlink(missing_ok=True)
                drop = pathlib.Path(str(unit) + ".d")
                if drop.exists():
                    for f in drop.iterdir():
                        f.unlink()
                    drop.rmdir()
                if text is not None:
                    unit.write_text(text)
                if dropin is not None:
                    drop.mkdir()
                    (drop / "override.conf").write_text(dropin)
                result = self.start("--dry")
                report = json.loads(result.stdout)
                if effective is None:
                    self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("FERRATA_MAX_GAS", report["stop"])
                else:
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual((report["relayer_max_gas"], report["relayer_max_gas_from"]), (effective, str(unit)))
        # bridge.env's line wins over the unit (EnvironmentFile= overrides Environment=), even with no unit at all.
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\nFERRATA_MAX_GAS=1350000\n")
        result = self.start("--dry")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report["relayer_max_gas"], report["relayer_max_gas_from"]), (1_350_000, str(self.env_file)))

    def test_an_rc3_host_is_not_held_to_the_v040_ceiling(self):
        # The check is the v0.4.0 vault's: an rc3 host starts as before, whatever bridge.env says.
        self.env["FERRATA_LEZ_TAG"] = "v0.4.0-rc3"
        self.env_file.write_text("FERRATA_MAX_GAS=1000000\n")
        result = self.start("--dry")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("relayer_max_gas", json.loads(result.stdout))


if __name__ == "__main__":
    unittest.main(verbosity=2)
