#!/usr/bin/env python3
"""The bridge watcher's alert path (an independent review of the monitor, 30 November 2026, H2: the deployed watcher's
critical alerts and its death reached no one).

Run: python3 -I deploy/testnet/tests/test_bridge_alerts.py
No real `aws` runs: a stub first on PATH records its arguments. Scratch stays in .scratch/ (as the other tests here).

- ferrata-bridge-pager, run as the monitor runs its --alert-cmd (`sh -c` with the unit's command, the line on standard
  input), publishes each critical line the real monitor passed to its pager in the committed anvil run
  (monitor/results/anvil-e2e/pager.jsonl: cancel-failed from a watcher without gas money, would-cancel, finalized-wrong,
  ...) to the alert topic, within its deadline. A refused, hung or unconfigured publish exits nonzero (the monitor keeps
  the alert and retries it), and a hung one is killed with its process group at the pager's deadline, which is under the
  unit's --command-timeout.
- ferrata-status: a fresh state file gives a small BridgeWatcherHeartbeatAgeSeconds and no alarm; a stopped watcher's
  (its state file 20 minutes old) gives a value past the stack alarm's threshold and a critical alarm; no state file
  sends no value (missing data, which the alarm treats as breaching) and a critical alarm; a critical line of the
  watcher's log from the last 15 minutes is a critical alarm (the second route), an hour-old one is not; and main() sends
  the heartbeat to CloudWatch.
- stack.yaml: the host role may publish to the alert topic, and the heartbeat alarm is on that metric, missing data
  breaching, notifying the topic.
- With a monitor binary (FERRATA_MONITOR_BIN, or monitor/target/{release,debug}/monitor): the watcher's unit's own command
  line (its key pair swapped for a key file, one poll) against a stand-in Sepolia endpoint and vault, with the deployed
  node-view adapter over a stand-in sequencer. A pending candidate whose tip conflicts with the zone's final tier is to
  be cancelled; the watcher has no gas money (the estimate fails, as in the anvil run's S9), so the real monitor raises
  cancel-failed, and the deployed pager publishes it to the topic within the poll and one --command-timeout.
"""
import base64
import hashlib
import http.server
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import shlex
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True  # host/bin's scripts are loaded as modules: no __pycache__ beside them
HERE = pathlib.Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
BIN = TESTNET / "host" / "bin"
UNIT = TESTNET / "host" / "systemd" / "ferrata-bridge-monitor.service"
STACK = TESTNET / "stack.yaml"
RECORDED = ROOT / "monitor" / "results" / "anvil-e2e" / "pager.jsonl"
SCRATCH = ROOT / ".scratch"
TOPIC = "arn:aws:sns:us-east-1:123456789012:ferrata-testnet-alerts"
VAULT = "0x" + "19" * 20
MONITOR_BIN = os.environ.get("FERRATA_MONITOR_BIN") or next(
    (str(p) for p in (ROOT / "monitor/target/release/monitor", ROOT / "monitor/target/debug/monitor") if p.exists()), None)
# The vault as monitor/src/chain.rs reads it: its views' selectors and CandidateSubmitted's topic, computed with
# `cast sig` and `cast keccak` (Python's standard library has no keccak-256).
SELECTORS = {"295a5212": "mode", "b70fe9ab": "turnSeconds", "22f3099c": "finalState", "19394e9b": "freezeAuthority",
             "cabe05f2": "watchers", "1a0478d5": "candidates", "87a99d2c": "revokeWindow", "c22f89e9": "cancelCandidate",
             "1dbf7fe5": "checkpointsFrozenUntil", "42fbcfe9": "lezConfigId", "0985d984": "nMin", "15432475": "tMin"}
SUBMITTED = "0x58b1868fbc2fcdacde98160ba462d0bf29441c0a88a2f3c717df5a2dd12b1cee"
# The private key 1, a textbook test vector (nothing holds funds with it), and its address: the vault's watcher here.
WATCHER_KEY, WATCHER = "0x" + "00" * 31 + "01", "0x7e5f4552091a69125d5dfcb7b8c2659029395bdf"
HEAD, FROM_BLOCK, SUBMIT_BLOCK, NOW = 1000, 900, 950, 1796000000
NEW_STATE, PARENT, WRONG_TIP = "0x" + "a1" * 32, "0x" + "b2" * 32, "0x" + "ee" * 32

STUB_AWS = """#!{python} -I
import json, os, sys, time
with open(os.environ["STUB_AWS_LOG"], "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "pid": os.getpid(), "topic_env": os.environ.get("FERRATA_ALERT_TOPIC_ARN")}}) + "\\n")
mode = os.environ.get("STUB_AWS_MODE", "ok")
if mode == "hang":
    time.sleep(60)
sys.exit(3 if mode == "fail" else 0)
"""


def module(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(BIN / name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


def unit_exec():
    line = next(ln for ln in UNIT.read_text().splitlines() if ln.startswith("ExecStart="))
    return shlex.split(line.split("=", 1)[1])


def flag(words, name):
    return words[words.index(name) + 1] if name in words else None


def stack_block(name):
    text = STACK.read_text()
    m = re.search(rf"^  {name}:\n(.*?)(?=^  [A-Za-z]|\Z)", text, re.S | re.M)
    return m.group(1) if m else ""


def recorded_lines():
    return [ln for ln in RECORDED.read_text().splitlines() if ln.strip()]


class Scratch(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="test-bridge-alerts-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)
        (self.d / "bin").mkdir()
        stub = self.d / "bin" / "aws"
        stub.write_text(STUB_AWS.format(python=sys.executable))
        stub.chmod(0o755)
        self.aws_log = self.d / "aws.log"
        self.path = str(self.d / "bin") + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")

    def tearDown(self):
        self.temp.cleanup()

    def aws_calls(self):
        if not self.aws_log.exists():
            return []
        return [json.loads(ln) for ln in self.aws_log.read_text().splitlines()]


class Pager(Scratch):
    def page(self, line, mode="ok", topic=TOPIC, timeout=None):
        """The pager as the monitor runs it: `sh -c` with the unit's --alert-cmd (its install paths made this tree's),
        the line on standard input, the unit's environment without the RPC URL variables the monitor removes."""
        cmd = flag(unit_exec(), "--alert-cmd")
        self.assertIsNotNone(cmd, "the watcher's unit passes no --alert-cmd")
        cmd = cmd.replace("/usr/bin/python3", shlex.quote(sys.executable)).replace("/opt/ferrata/bin/", str(BIN) + "/")
        env = {k: v for k, v in os.environ.items() if k not in ("MONITOR_RPC_URL", "FERRATA_ETH_RPC")}
        env.update(PATH=self.path, STUB_AWS_LOG=str(self.aws_log), STUB_AWS_MODE=mode, FERRATA_VAULT=VAULT,
                   FERRATA_CHAIN_ID="11155111", FERRATA_ALERT_TOPIC_ARN=topic)
        if timeout is not None:
            env["FERRATA_PAGER_TIMEOUT"] = str(timeout)
        started = time.monotonic()
        r = subprocess.run(["sh", "-c", cmd], input=line.encode(), env=env, capture_output=True, timeout=60)
        return r, time.monotonic() - started

    def test_every_recorded_critical_alert_is_published_to_the_topic(self):
        lines = recorded_lines()
        kinds = {json.loads(ln)["kind"] for ln in lines}
        self.assertIn("cancel-failed", kinds, "the recorded run's watcher without gas money")
        for line in lines:
            with self.subTest(kind=json.loads(line)["kind"]):
                before = len(self.aws_calls())
                r, took = self.page(line)
                self.assertEqual(r.returncode, 0, r.stderr.decode())
                self.assertLess(took, 10, "the pager answered within its bound")
                calls = self.aws_calls()[before:]
                self.assertEqual(len(calls), 1, calls)
                argv = calls[0]["argv"]
                self.assertEqual(argv[:2], ["sns", "publish"], argv)
                self.assertEqual(flag(argv, "--topic-arn"), TOPIC)
                self.assertEqual(flag(argv, "--region"), "us-east-1")
                alert = json.loads(line)
                self.assertEqual(flag(argv, "--subject"), f"Ferrata bridge watcher: critical {alert['kind']}")
                message = flag(argv, "--message")
                self.assertIn(line, message, "the monitor's line, whole")
                self.assertIn(VAULT, message)
                self.assertFalse(message.startswith(("file://", "fileb://", "http://", "https://")), "aws would load it")

    def test_a_refused_hung_or_unconfigured_publish_is_not_a_delivery(self):
        line = next(ln for ln in recorded_lines() if '"kind":"cancel-failed"' in ln)
        r, _ = self.page(line, mode="fail")
        self.assertNotEqual(r.returncode, 0, "aws refused: the monitor must retry")
        r, took = self.page(line, mode="hang", timeout=1)
        self.assertNotEqual(r.returncode, 0, "a publish still running at the deadline is not a delivery")
        self.assertLess(took, 6, f"the pager waited {took:.1f} s past its 1 s deadline")
        hung = self.aws_calls()[-1]["pid"]
        with self.assertRaises(ProcessLookupError, msg="the hung aws outlived the pager"):
            os.kill(hung, 0)
        before = len(self.aws_calls())
        for topic in ("", "not-an-arn", "arn:aws:sqs:us-east-1:123456789012:q"):
            r, _ = self.page(line, topic=topic)
            self.assertNotEqual(r.returncode, 0, f"topic {topic!r}")
        self.assertEqual(len(self.aws_calls()), before, "no publish without a topic")

    def test_the_pager_is_bounded_under_the_units_command_timeout(self):
        words = unit_exec()
        self.assertEqual(flag(words, "--alert-level"), "critical")
        pager = module("ferrata-bridge-pager")
        self.assertLess(pager.DEFAULT_TIMEOUT, int(flag(words, "--command-timeout")),
                        "a hung publish is reported by the pager, not killed by the monitor")


class Status(Scratch):
    def setUp(self):
        super().setUp()
        self.status = module("ferrata-status")
        self.status.NOW = time.time()
        self.env_file = self.d / "bridge.env"
        self.env_file.write_text("FERRATA_VAULT=" + VAULT + "\n")
        self.state = self.d / "watcher" / "monitor-state.json"
        self.state.parent.mkdir()
        self.log = self.d / "bridge-monitor.log"
        self.status.BRIDGE_ENV, self.status.BRIDGE_STATE = str(self.env_file), str(self.state)
        self.status.BRIDGE_LOG = str(self.log)

    def watcher(self):
        alarms = []
        return self.status.bridge_watcher(alarms), alarms

    def test_a_running_watchers_heartbeat_is_fresh(self):
        self.state.write_text("{}")
        out, alarms = self.watcher()
        self.assertLessEqual(out["heartbeat_age_s"], 5)
        self.assertEqual(alarms, [])

    def test_a_stopped_watchers_heartbeat_breaches_the_alarm(self):
        threshold = int(re.search(r"Threshold: (\d+)", stack_block("BridgeWatcherHeartbeatAlarm")).group(1))
        self.state.write_text("{}")
        then = self.status.NOW - 1200  # the watcher stopped 20 minutes ago
        os.utime(self.state, (then, then))
        out, alarms = self.watcher()
        self.assertGreater(out["heartbeat_age_s"], threshold)
        self.assertEqual([a["what"] for a in alarms if a["level"] == "critical"], ["bridge-watcher-stale"])
        self.state.unlink()  # never started, or its file lost: no value at all
        out, alarms = self.watcher()
        self.assertIsNone(out["heartbeat_age_s"])
        self.assertEqual([a["what"] for a in alarms if a["level"] == "critical"], ["bridge-watcher-no-heartbeat"])
        self.assertIn("TreatMissingData: breaching", stack_block("BridgeWatcherHeartbeatAlarm"))

    def test_a_recent_critical_line_of_the_watchers_log_is_a_critical_alarm(self):
        self.state.write_text("{}")
        line = json.loads(next(ln for ln in recorded_lines() if '"kind":"cancel-failed"' in ln))
        old = dict(line, kind="blind", ts=int(self.status.NOW) - 3600)
        recent = dict(line, ts=int(self.status.NOW) - 60)
        self.log.write_text("monitor: alert x not delivered (attempt 1): the alert command exited with 3\n"
                            + json.dumps(old) + "\n" + json.dumps(dict(recent, level="warn", kind="node-unreadable"))
                            + "\n" + json.dumps(recent) + "\n")
        out, alarms = self.watcher()
        self.assertEqual([a["what"] for a in alarms], ["bridge-monitor:cancel-failed"])
        self.assertEqual(alarms[0]["level"], "critical")
        self.assertEqual(alarms[0]["detail"]["newState"], line["newState"])
        # rotated (copytruncate): the line is in .1 now
        os.replace(self.log, str(self.log) + ".1")
        self.log.write_text("")
        _, alarms = self.watcher()
        self.assertEqual([a["what"] for a in alarms], ["bridge-monitor:cancel-failed"])

    def test_no_bridge_on_the_host_no_bridge_alarm(self):
        self.env_file.unlink()
        out, alarms = self.watcher()
        self.assertIsNone(out)
        self.assertEqual(alarms, [])

    def test_main_sends_the_heartbeat_to_cloudwatch(self):
        self.state.write_text("{}")
        s = self.status
        closed = "http://127.0.0.1:9"  # refused at once: the other readers fail fast, as on a host whose services are down
        s.RPC, s.NODE, s.UPDATER = closed, closed, closed + "/health"
        for name in ("www", "state"):
            (self.d / name).mkdir()
        s.WWW, s.STATE, s.DATA = str(self.d / "www"), str(self.d / "state"), str(self.d)
        s.MONITOR, s.TOPUP_LOG = str(self.d / "monitor-status.json"), str(self.d / "topup.log")
        s.PHASE, s.ATTEST_DIR = str(self.d / "state" / "phase.json"), str(self.d / "attest")
        saved = dict(os.environ)
        os.environ.update(PATH=self.path, STUB_AWS_LOG=str(self.aws_log))
        try:
            self.assertEqual(s.main(), 0)
        finally:
            os.environ.clear()
            os.environ.update(saved)
        argv = self.aws_calls()[-1]["argv"]
        self.assertEqual(argv[:2], ["cloudwatch", "put-metric-data"])
        sent = [a for a in argv if a.startswith("MetricName=BridgeWatcherHeartbeatAgeSeconds,")]
        self.assertEqual(len(sent), 1, argv)
        self.assertLessEqual(int(re.search(r"Value=(\d+)", sent[0]).group(1)), 5)
        status = json.loads((self.d / "www" / "status.json").read_text())
        self.assertLessEqual(status["bridge_watcher"]["heartbeat_age_s"], 5)


def word(x):
    """One ABI word: an int, or 0x-hex (an address or a bytes32)."""
    return f"{x:064x}" if isinstance(x, int) else x[2:].rjust(64, "0")


# The stand-in vault's immutables (lezConfigId, nMin, tMin) and its candidate's stored journal digest: the sha256 of the
# 17-word checkpoint journal of the CandidateSubmitted event below, which the monitor compares before it decides.
CONFIG_ID, N_MIN, T_MIN = "0x" + "c1" * 32, 1, 1


def journal_digest(tip_id):
    words = [hashlib.sha256(b"ferrata/vault/checkpoint/v3").hexdigest(), word(11155111), word(VAULT), word(CONFIG_ID),
             word(N_MIN), word(T_MIN), word(PARENT), word(NEW_STATE), word("0x" + "c3" * 32), word(0), word(0), word(0),
             word(0), word(tip_id), word(WRONG_TIP), word(1), word(1)]
    return "0x" + hashlib.sha256(bytes.fromhex("".join(words))).hexdigest()


class Sepolia(http.server.BaseHTTPRequestHandler):
    """The watcher's Ethereum endpoint and vault, as far as one poll reads them: chain id 11155111, head HEAD at time
    NOW, one CandidateSubmitted in SUBMIT_BLOCK (tip TIP_ID with WRONG_TIP, n = t = 1), pending in the vault on
    finalState, WATCHER the vault's watcher, and a watcher account with no gas money: a node estimates the call and
    refuses its send (the monitor keeps it; the stand-in failed the estimate before, a path a real node does not take)."""
    tip_id = 50

    def answer(self, method, params):
        if method == "eth_chainId":
            return hex(11155111)
        if method == "eth_blockNumber":
            return hex(HEAD)
        if method == "eth_getBlockByNumber":
            z = "0x" + "00" * 32
            return {"number": hex(HEAD), "hash": "0x" + word(HEAD), "parentHash": "0x" + word(HEAD - 1),
                    "nonce": "0x0000000000000000", "sha3Uncles": z, "logsBloom": "0x" + "00" * 256, "transactionsRoot": z,
                    "stateRoot": z, "receiptsRoot": z, "miner": "0x" + "00" * 20, "difficulty": "0x0", "extraData": "0x",
                    "size": "0x200", "gasLimit": "0x1c9c380", "gasUsed": "0x0", "timestamp": hex(NOW), "transactions": [],
                    "uncles": [], "mixHash": z, "baseFeePerGas": "0x3b9aca00", "totalDifficulty": "0x0"}
        if method == "eth_getLogs":
            f = params[0]
            if not int(f["fromBlock"], 16) <= SUBMIT_BLOCK <= int(f["toBlock"], 16):
                return []
            data = "".join(word(x) for x in ("0x" + "c3" * 32, 0, 0, 0, 3600, self.tip_id, WRONG_TIP, 1, 1))
            return [{"address": VAULT, "topics": [SUBMITTED, NEW_STATE, PARENT], "data": "0x" + data,
                     "blockNumber": hex(SUBMIT_BLOCK), "blockHash": "0x" + word(SUBMIT_BLOCK), "transactionHash": "0x" + "d4" * 32,
                     "transactionIndex": "0x0", "logIndex": "0x0", "removed": False}]
        if method == "eth_call":
            data = params[0].get("input") or params[0].get("data") or "0x"
            name, arg = SELECTORS.get(data[2:10]), data[10:]
            if name == "mode":
                return "0x" + word(1)  # rule (B)
            if name in ("turnSeconds", "revokeWindow", "checkpointsFrozenUntil"):
                return "0x" + word({"turnSeconds": 900, "revokeWindow": 3600}.get(name, 0))
            if name == "freezeAuthority":
                return "0x" + word("0x" + "ff" * 20)
            if name == "watchers":
                return "0x" + word(WATCHER if int(arg, 16) == 0 else "0x" + "00" * 20)
            if name == "finalState":
                return "0x" + word(PARENT)
            if name == "lezConfigId":
                return "0x" + word(CONFIG_ID)
            if name in ("nMin", "tMin"):
                return "0x" + word(N_MIN if name == "nMin" else T_MIN)
            if name == "candidates":
                pending = "0x" + arg == NEW_STATE
                fields = (journal_digest(self.tip_id), WRONG_TIP, self.tip_id, 1, NOW - 60, 3600, 1, "0x" + "00" * 20)
                return "0x" + "".join(word(x) if pending else word(0) for x in fields)
            if name == "cancelCandidate":
                return "0x"  # the simulation passes; the send is what fails
            raise LookupError(f"eth_call {data[:10]}")
        if method == "eth_getTransactionCount":
            return "0x0"
        if method in ("eth_gasPrice", "eth_maxPriorityFeePerGas"):
            return "0x3b9aca00"
        if method == "eth_feeHistory":
            return {"oldestBlock": hex(HEAD - 1), "baseFeePerGas": ["0x3b9aca00", "0x3b9aca00"], "gasUsedRatio": [0.5],
                    "reward": [["0x3b9aca00"]]}
        if method == "eth_estimateGas":
            return hex(60_000)  # a node estimates a call without fee fields, funds or not
        if method in ("eth_getTransactionReceipt", "eth_getTransactionByHash"):
            return None
        if method in ("eth_sendRawTransaction", "eth_sendTransaction"):
            raise PermissionError("Insufficient funds for gas * price + value")  # refused at the send, as a node does
        raise LookupError(method)

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = []
        for r in q if isinstance(q, list) else [q]:
            try:
                out.append({"jsonrpc": "2.0", "id": r["id"], "result": self.answer(r["method"], r.get("params", []))})
            except PermissionError as e:
                out.append({"jsonrpc": "2.0", "id": r["id"], "error": {"code": -32003, "message": str(e)}})
            except LookupError as e:
                out.append({"jsonrpc": "2.0", "id": r["id"], "error": {"code": -32601, "message": f"not here: {e}"}})
        body = json.dumps(out if isinstance(q, list) else out[0]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Zone(http.server.BaseHTTPRequestHandler):
    """The zone as the node-view adapter reads it: LEZ's sequencer (getLastBlockId, getBlock: base64 of id, previous
    hash, hash, timestamp, ..., the Bedrock status last) with blocks 1..120, final up to 100, and the node's /channel."""
    blocks, prev = {}, bytes(32)
    for i in range(1, 121):
        h = hashlib.sha256(b"zone:%d:" % i + prev).digest()
        blocks[i] = struct.pack("<Q", i) + prev + h + struct.pack("<Q", 1796000000000 + i) + bytes(16) + bytes([2 if i <= 100 else 0])
        prev = h

    def reply(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if q["method"] == "getLastBlockId":
            return self.reply({"jsonrpc": "2.0", "id": q["id"], "result": max(self.blocks)})
        b = self.blocks.get(q["params"][0])
        self.reply({"jsonrpc": "2.0", "id": q["id"], "result": base64.b64encode(b).decode()} if b else
                   {"jsonrpc": "2.0", "id": q["id"], "error": {"code": -32000, "message": "no such block"}})

    def do_GET(self):
        self.reply({"accredited_keys": ["ab" * 32], "posting_timeframe": 900})

    def log_message(self, *args):
        pass

    @classmethod
    def hash(cls, i):
        return "0x" + cls.blocks[i][40:72].hex()


@unittest.skipUnless(MONITOR_BIN, "no monitor binary (FERRATA_MONITOR_BIN, or monitor/target/{release,debug}/monitor)")
class RealMonitor(Scratch):
    def serve(self, handler):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.block_on_close = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}"

    def test_a_failed_cancellation_pages_through_the_deployed_pager(self):
        # The zone, final up to 100, the configuration's T0 at 10; the candidate's tip 50 names another hash than the
        # zone's block 50.
        zone = self.serve(Zone)
        identity = self.d / "identity.json"
        identity.write_text(json.dumps({"tip": {"id": 10, "hash": Zone.hash(10)}}))
        self.assertNotEqual(Zone.hash(Sepolia.tip_id), WRONG_TIP)
        rpc = self.serve(Sepolia) + "/v2/stand-in"
        # bridge.env as ferrata-bridge-start writes it, with the owner's topic line
        env = {"FERRATA_ETH_RPC": rpc, "MONITOR_RPC_URL": rpc, "FERRATA_VAULT": VAULT, "FERRATA_CHAIN_ID": "11155111",
               "FERRATA_FROM_BLOCK": str(FROM_BLOCK), "FERRATA_ALERT_TOPIC_ARN": TOPIC}
        line = next(ln for ln in UNIT.read_text().splitlines() if ln.startswith("ExecStart="))
        expanded = re.sub(r"\$\{(\w+)\}|\$(\w+)", lambda m: env.get(m.group(1) or m.group(2), ""), line.split("=", 1)[1])
        words, argv = iter(shlex.split(expanded)), []
        for w in words:
            if w in ("--keystore", "--password-file"):
                next(words)
                continue
            argv.append(w.replace("/opt/ferrata/bin/monitor", MONITOR_BIN).replace("/usr/bin/python3", sys.executable)
                        .replace("/opt/ferrata/bin/", str(BIN) + "/").replace("/var/lib/ferrata/bridge/watcher/", str(self.d) + "/"))
        key = self.d / "watcher-key"
        key.write_text(WATCHER_KEY + "\n")
        key.chmod(0o600)
        argv += ["--key-file", str(key), "--max-polls", "1"]
        run_env = {**env, "HOME": str(self.d), "PATH": self.path, "STUB_AWS_LOG": str(self.aws_log),
                   # the adapter's own endpoints, here the stand-in zone (on the host: its loopback defaults)
                   "FERRATA_RPC": zone, "FERRATA_NODE": zone, "FERRATA_BRIDGE_IDENTITY": str(identity),
                   "FERRATA_NODEVIEW_CACHE": str(self.d / "nodeview-cache.json"), "PYTHONDONTWRITEBYTECODE": "1"}
        started = time.monotonic()
        r = subprocess.run(argv, env=run_env, capture_output=True, text=True, timeout=120)
        took = time.monotonic() - started
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        raised = [json.loads(ln) for ln in r.stderr.splitlines() if ln.startswith("{")]
        failed = [a for a in raised if a.get("kind") == "cancel-failed"]
        self.assertEqual(len(failed), 1, r.stderr[-3000:])
        self.assertEqual(failed[0]["reason"]["kind"], "tipConflict")
        self.assertIn("Insufficient funds", failed[0]["error"])
        published = [c["argv"] for c in self.aws_calls() if c["argv"][:2] == ["sns", "publish"]]
        self.assertEqual([flag(a, "--subject") for a in published], ["Ferrata bridge watcher: critical cancel-failed"],
                         "only the critical alert is paged (started and stopped are info)")
        self.assertEqual(flag(published[0], "--topic-arn"), TOPIC)
        self.assertIn('"kind":"cancel-failed"', flag(published[0], "--message"))
        self.assertLess(took, 60, "one poll and its pager, within one --command-timeout of the decision")
        self.assertFalse((self.d / "monitor-state.json").read_text().count('"cmd": true'),
                         "the monitor still owes the pager an alert")


class Stack(unittest.TestCase):
    def test_the_host_may_publish_to_the_alert_topic_only(self):
        role = stack_block("HostRole")
        m = re.search(r"- PolicyName: alerts-publish\n(.*?)(?=\n        - PolicyName|\Z)", role, re.S)
        self.assertIsNotNone(m, "no alerts-publish policy on the host role")
        self.assertIn("Action: sns:Publish", m.group(1))
        self.assertIn("Resource: !Ref AlertTopic", m.group(1))

    def test_the_heartbeat_alarm(self):
        alarm = stack_block("BridgeWatcherHeartbeatAlarm")
        for want in ("MetricName: BridgeWatcherHeartbeatAgeSeconds", "Namespace: Ferrata/Testnet",
                     "TreatMissingData: breaching", "AlarmActions: [!Ref AlertTopic]",
                     "ComparisonOperator: GreaterThanThreshold"):
            self.assertIn(want, alarm)
        threshold = int(re.search(r"Threshold: (\d+)", alarm).group(1))
        self.assertEqual(threshold, module("ferrata-status").BRIDGE_STALE_S)
        period = int(re.search(r"Period: (\d+)", alarm).group(1))
        self.assertLessEqual(threshold + period, 3600 - 120, "a stopped watcher pages before an hour's window closes")


if __name__ == "__main__":
    unittest.main(verbosity=2)
