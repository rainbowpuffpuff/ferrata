#!/usr/bin/env python3
"""V040-REDEPLOY §3.7: ferrata-bridge-start preserves the checkpoint-fee recipient. An independent review of the monitor
(30 November 2026), L1: bridge.env holds the RPC URL (often with a provider's key) and is root's, mode 600, and the
watcher's unit takes the URL from it as MONITOR_RPC_URL, never on its command line.

Run: python3 -I deploy/testnet/tests/test_bridge_start.py
Scratch stays in .scratch/ (as the other tests here); JSON-RPC is a loopback stand-in and systemctl is a PATH stub. The
RPC URL's stand-in key is a random sentinel that no assertion prints. With a monitor binary (FERRATA_MONITOR_BIN, or
monitor/target/{release,debug}/monitor), the watcher's unit's command line is also run against the stand-in.
"""
import http.server
import json
import os
import pathlib
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRIPT = HERE.parent / "host/bin/ferrata-bridge-start"
UNIT = HERE.parent / "host/systemd/ferrata-bridge-monitor.service"
SCRATCH = ROOT / ".scratch"
VAULT = "0x" + "19" * 20
CONFIG_ID = "0x" + "42" * 32
PROVER = "0x" + "3c" * 20
MONITOR_BIN = os.environ.get("FERRATA_MONITOR_BIN") or next(
    (str(p) for p in (ROOT / "monitor/target/release/monitor", ROOT / "monitor/target/debug/monitor") if p.exists()), None)


def unit_command(env):
    """The watcher's ExecStart as systemd runs it with `env` (EnvironmentFile=): ${VAR} and $VAR replaced."""
    line = next(ln for ln in UNIT.read_text().splitlines() if ln.startswith("ExecStart="))
    expanded = re.sub(r"\$\{(\w+)\}|\$(\w+)", lambda m: env.get(m.group(1) or m.group(2), ""), line.split("=", 1)[1])
    return shlex.split(expanded)


def env_file(path):
    return dict(ln.split("=", 1) for ln in pathlib.Path(path).read_text().splitlines() if "=" in ln and not ln.startswith("#"))


class EnvMigrate(unittest.TestCase):
    """A fresh review of the L1 fix: the watcher's unit no longer passes --rpc and its monitor reads MONITOR_RPC_URL,
    which only ferrata-bridge-start wrote; installed over a bridge.env written before, the new unit's monitor would not
    start (no --rpc, no MONITOR_RPC_URL), again every 30 s. install-bridge.sh now runs ferrata-bridge-env-migrate first."""

    def test_an_old_env_file_gets_the_watchers_url_and_mode_600(self):
        secret = os.urandom(8).hex()
        with tempfile.TemporaryDirectory(dir=SCRATCH if SCRATCH.is_dir() else None) as d:
            path = pathlib.Path(d) / "bridge.env"
            url = f"https://sepolia.example/v2/{secret}"
            path.write_text(f"FERRATA_ETH_RPC={url}\nFERRATA_VAULT=0x{'19' * 20}\nFERRATA_CHAIN_ID=11155111\n"
                            "FERRATA_FROM_BLOCK=5\nFERRATA_ALERT_TOPIC_ARN=arn:aws:sns:us-east-1:123456789012:t\n")
            path.chmod(0o644)
            migrate = [ "bash", str(HERE.parent / "host/bin/ferrata-bridge-env-migrate")]
            for _ in range(2):  # twice: the second run changes nothing
                r = subprocess.run(migrate, env={**os.environ, "FERRATA_BRIDGE_ENV": str(path)}, capture_output=True,
                                   text=True)
                self.assertEqual(r.returncode, 0, r.stderr.replace(secret, "<sentinel>"))
                self.assertNotIn(secret, r.stdout + r.stderr, "the migration printed the URL")
            env = env_file(path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, "bridge.env is readable by others")
            self.assertTrue(env.get("MONITOR_RPC_URL") == url, "the watcher's URL line is missing or wrong")
            self.assertEqual(path.read_text().count("MONITOR_RPC_URL="), 1)
            self.assertTrue(env.get("FERRATA_ALERT_TOPIC_ARN"), "an operator line was lost")
            argv = unit_command(env)
            self.assertNotIn("--rpc", argv)
            self.assertFalse(any(secret in w for w in argv), "the URL is on the unit's command line")
        # A file whose last line has no newline (a review of the migration): the URL line on a line of its own.
        with tempfile.TemporaryDirectory(dir=SCRATCH if SCRATCH.is_dir() else None) as d:
            path = pathlib.Path(d) / "bridge.env"
            url = f"https://sepolia.example/v2/{secret}"
            path.write_text(f"FERRATA_ETH_RPC={url}\nFERRATA_FROM_BLOCK=5")
            r = subprocess.run(["bash", str(HERE.parent / "host/bin/ferrata-bridge-env-migrate")],
                               env={**os.environ, "FERRATA_BRIDGE_ENV": str(path)}, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0)
            env = env_file(path)
            self.assertEqual(env.get("FERRATA_FROM_BLOCK"), "5", "the last line was run into the new one")
            self.assertTrue(env.get("MONITOR_RPC_URL") == url, "the watcher's URL line is missing or wrong")
        install = (HERE.parent / "install-bridge.sh").read_text()
        self.assertLess(install.index("ferrata-bridge-env-migrate"), install.index("host/systemd/ferrata-bridge-*.service"),
                        "install-bridge.sh installs the units before it brings bridge.env to them")


class Rpc(http.server.BaseHTTPRequestHandler):
    seen = []  # (path, method) of every request
    hold = threading.Event()  # eth_call (only the monitor's) waits for it: the monitor stays up to be looked at

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method, params = q["method"], q.get("params", [])  # alloy sends none for eth_chainId
        Rpc.seen.append((self.path, method))
        if method == "eth_call":
            Rpc.hold.wait(20)
            self.send_error(500, method)
            return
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
        cls.server.block_on_close = False
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.rpc = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        Rpc.hold.set()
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
            "SYSTEMCTL_LOG": str(self.systemctl_log),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.env.pop("FERRATA_CHECKPOINT_PROVER", None)

    def tearDown(self):
        self.temp.cleanup()

    def start(self, *args, rpc=None):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--vault", VAULT, "--rpc", rpc or self.rpc, *args],
            env=self.env, capture_output=True, text=True, timeout=30,
        )

    def keyed_start(self):
        """ferrata-bridge-start with an RPC URL whose path holds a random sentinel key; (sentinel, URL)."""
        secret = "sentinel-" + os.urandom(12).hex()
        url = f"{self.rpc}/v2/{secret}"
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\n")
        result = self.start(rpc=url)
        self.assertEqual(result.returncode, 0, "ferrata-bridge-start failed (its output is not shown: it may hold the URL)")
        return secret, url

    def test_the_env_file_is_root_only_and_the_url_is_off_the_watchers_command_line(self):
        # L1: bridge.env was written 0644, and the watcher's unit put the URL on its command line. A file left 0644 by
        # an earlier run is repaired, and a temporary file left by one is not reused with its mode.
        self.env_file.write_text(f"FERRATA_CHECKPOINT_PROVER={PROVER}\n")
        self.env_file.chmod(0o644)
        stale = pathlib.Path(str(self.env_file) + ".tmp")
        stale.write_text("stale\n")
        stale.chmod(0o644)
        secret, url = self.keyed_start()
        st = os.stat(self.env_file)
        self.assertEqual(stat.S_IMODE(st.st_mode), 0o600, "bridge.env is readable by others")
        self.assertEqual(st.st_uid, os.geteuid(), "bridge.env is not its writer's (root's on the host)")
        self.assertFalse(stale.exists())
        env = env_file(self.env_file)
        self.assertTrue(env.get("MONITOR_RPC_URL") == url, "the watcher's MONITOR_RPC_URL is not the endpoint")
        self.assertTrue(env.get("FERRATA_ETH_RPC") == url, "FERRATA_ETH_RPC (the relayer, the checkpoint job) changed")
        argv = unit_command(env)
        self.assertEqual(argv[:2], ["/opt/ferrata/bin/monitor", "run"])
        # (assertNotIn would print the words, the sentinel among them)
        self.assertFalse(any(secret in word for word in argv), "the RPC URL is on the watcher's command line")
        self.assertFalse("--rpc" in argv, "the watcher's unit passes --rpc")
        self.assertEqual(argv[argv.index("--vault") + 1], VAULT)

    @unittest.skipUnless(MONITOR_BIN and os.path.isdir("/proc"), "no monitor binary (FERRATA_MONITOR_BIN) or no /proc")
    def test_the_watchers_monitor_takes_the_url_from_its_environment(self):
        # The unit's own command line with bridge.env's values (the key pair left out: the monitor then decides only),
        # run as systemd would: the monitor reaches the endpoint at the keyed URL, from MONITOR_RPC_URL, and its argv in
        # /proc holds no part of it. The stand-in holds its first eth_call, so the process is looked at while running.
        secret, _ = self.keyed_start()
        env = env_file(self.env_file)
        argv, run = unit_command(env), [MONITOR_BIN]
        words = iter(argv[1:])
        for w in words:
            if w in ("--keystore", "--password-file"):
                next(words)
                continue
            run.append(w.replace("/var/lib/ferrata/bridge/watcher/", str(self.d) + "/"))
        Rpc.seen.clear()
        Rpc.hold.clear()
        log = open(self.d / "monitor.log", "w")
        p = subprocess.Popen(run, env={**env, "PATH": "/usr/bin:/bin", "HOME": str(self.d)}, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 60
            while not any(m == "eth_call" for _, m in Rpc.seen) and p.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            if p.poll() is not None:
                log.flush()
                said = (self.d / "monitor.log").read_text(errors="replace").replace(secret, "<sentinel>")[-1500:]
                self.fail(f"the monitor ended before its first eth_call: {said}")
            with open(f"/proc/{p.pid}/cmdline", "rb") as f:
                cmdline = f.read().decode(errors="replace").split("\0")
            self.assertFalse(any(secret in word for word in cmdline), "the RPC URL is in the monitor's /proc cmdline")
            self.assertFalse("--rpc" in cmdline, "the monitor was given --rpc")
            paths = {path for path, _ in Rpc.seen}
            self.assertTrue(paths == {f"/v2/{secret}"}, "the monitor did not use bridge.env's MONITOR_RPC_URL")
            self.assertTrue(("/v2/" + secret, "eth_chainId") in Rpc.seen, "the monitor did not check the chain there")
        finally:
            Rpc.hold.set()
            p.kill()
            p.wait()
            log.close()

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
