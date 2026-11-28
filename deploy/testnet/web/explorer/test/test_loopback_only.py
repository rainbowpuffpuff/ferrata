#!/usr/bin/env python3
"""The live v0.4.0 browser runs pass RPC to a loopback sequencer only, whatever proxy the environment names.

urllib's default opener sends every request, loopback ones too, to the host in http_proxy (unless no_proxy covers it).
The live hops (explorer/test/replay040.py --upstream, wallet/test/v040_page.py's Recorder and the pwa_serve.py it
starts, the two scripts' own loopback reads) must not: with a real proxy variable the page's signed sendTransaction and
every read would go off loopback, and that host's answers would be recorded as the sequencer's. Each test sets
http_proxy to a trap on loopback and requires the stand-in sequencer to answer and the trap to receive nothing.
Standard library only (Playwright, which the scripts import for their browsers, is stubbed out here).

    python3 -I deploy/testnet/web/explorer/test/test_loopback_only.py
"""
from __future__ import annotations

import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import types
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WALLET_TEST = HERE.parents[1] / "wallet" / "test"
ROOT = HERE.parents[4]
SCRATCH = ROOT / ".scratch" / "loopback-only-tests"
PROXY_VARIABLES = ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY", "no_proxy",
                   "NO_PROXY")


def _server(answer: bytes, seen: list):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append(self.requestline)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        do_GET = do_POST

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _post(port: int, path: str = "/rpc") -> dict:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getLastBlockId", "params": []}).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
        return json.load(response)


def _wait(port: int, process: subprocess.Popen) -> None:
    for _ in range(200):
        if process.poll() is not None:
            raise RuntimeError(f"the server exited with status {process.returncode}")
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("the server did not listen")


def _import(path: Path, name: str):
    """Import a test script without Playwright (only its browser runs need it)."""
    if "playwright.sync_api" not in sys.modules:
        playwright = types.ModuleType("playwright")
        playwright.sync_api = types.ModuleType("playwright.sync_api")
        playwright.sync_api.sync_playwright = None
        sys.modules["playwright"], sys.modules["playwright.sync_api"] = playwright, playwright.sync_api
    sys.path.insert(0, str(path.parent))
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(path.parent))


class LoopbackOnlyTests(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.trapped, self.served = [], []
        self.trap = _server(json.dumps({"jsonrpc": "2.0", "id": 1, "result": "answered by the proxy"}).encode(),
                            self.trapped)
        self.sequencer = _server(json.dumps({"jsonrpc": "2.0", "id": 1, "result": 7}).encode(), self.served)
        self.saved = {k: os.environ.get(k) for k in PROXY_VARIABLES}
        for k in PROXY_VARIABLES:
            os.environ.pop(k, None)
        os.environ["http_proxy"] = os.environ["HTTP_PROXY"] = f"http://127.0.0.1:{self.trap.server_address[1]}"
        self.upstream = f"http://127.0.0.1:{self.sequencer.server_address[1]}"

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for server in (self.trap, self.sequencer):
            server.shutdown()
            server.server_close()

    def assert_sequencer_answered(self, answer):
        self.assertEqual(answer.get("result"), 7, f"not the loopback sequencer's answer: {answer}")
        self.assertEqual(self.trapped, [], "a request went to the proxy named in http_proxy")
        self.assertTrue(self.served, "the loopback sequencer received nothing")

    def test_replay040_upstream_ignores_the_proxy(self):
        port = _free_port()
        with open(SCRATCH / "replay040.log", "w") as log:
            process = subprocess.Popen([sys.executable, "-I", str(HERE / "replay040.py"), "--port", str(port),
                                        "--upstream", self.upstream], cwd=ROOT, env=dict(os.environ), stdout=log,
                                       stderr=subprocess.STDOUT)
        try:
            _wait(port, process)
            self.assert_sequencer_answered(_post(port))
        finally:
            process.terminate()
            process.wait(timeout=10)

    def test_v040_page_recorder_ignores_the_proxy(self):
        page = _import(WALLET_TEST / "v040_page.py", "v040_page_under_test")
        page.Recorder.upstream = self.upstream + "/rpc"
        page.Recorder.wire_log = str(SCRATCH / "wires.jsonl")
        page.Recorder.methods = []
        recorder = http.server.ThreadingHTTPServer(("127.0.0.1", 0), page.Recorder)
        threading.Thread(target=recorder.serve_forever, daemon=True).start()
        try:
            self.assert_sequencer_answered(_post(recorder.server_address[1]))
            # The script's own loopback read (its readiness poll) goes the same way.
            self.served.clear()
            self.assert_sequencer_answered(page.rpc(self.sequencer.server_address[1], "getLastBlockId"))
        finally:
            recorder.shutdown()
            recorder.server_close()

    def test_v040_page_starts_pwa_serve_without_the_proxy(self):
        page = _import(WALLET_TEST / "v040_page.py", "v040_page_under_test")
        self.assertFalse({"http_proxy", "HTTP_PROXY"} & set(page.NO_PROXY_ENV), "a proxy variable is passed on")
        port = _free_port()
        with open(SCRATCH / "pwa_serve.log", "w") as log:
            process = page.launch([sys.executable, "-I", str(WALLET_TEST / "pwa_serve.py"), "--host", "127.0.0.1",
                                   "--port", str(port), "--upstream", self.upstream], log)
        try:
            _wait(port, process)
            self.assert_sequencer_answered(_post(port))
        finally:
            process.terminate()
            process.wait(timeout=10)

    def test_every_hop_in_the_live_scripts_goes_through_the_loopback_opener(self):
        # The tests above drive the openers and launch(); this holds the call sites to them (review round 3: a server
        # started with Popen in main(), or a readiness read through urlopen, passed them).
        for path in (WALLET_TEST / "v040_page.py", HERE / "replay040.py", HERE / "browser040.py"):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("urlopen(", source, path.name)
            self.assertEqual(source.count("build_opener("), 1, path.name)
            self.assertIn("build_opener(urllib.request.ProxyHandler({})", source, path.name)
        page = (WALLET_TEST / "v040_page.py").read_text(encoding="utf-8")
        self.assertEqual(page.count("Popen("), 1, "v040_page.py starts a server outside launch()")
        self.assertRegex(page, r"def launch\(command, stream\):\n.*\n    return subprocess\.Popen\(.*env=NO_PROXY_ENV\)")

    def test_live_web_sh_runs_without_proxy_variables(self):
        # cli/v040/live-web.sh's curl and lez-read follow http_proxy unless the script clears it: run its no-proxy lines
        # with the trap set and read the environment they leave.
        script = (ROOT / "cli" / "v040" / "live-web.sh").read_text(encoding="utf-8")
        block = re.search(r"^# no-proxy \{\n(.*?)^# \} no-proxy\n", script, re.M | re.S).group(1)
        env = subprocess.run(["bash", "-c", block + "env"], env=dict(os.environ), text=True, capture_output=True,
                             check=True).stdout
        names = {line.split("=", 1)[0] for line in env.splitlines() if "=" in line}
        self.assertFalse(names & {"http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"})
        self.assertIn("NO_PROXY=127.0.0.1,localhost", env.splitlines())
        # And the curl line itself, under that environment, reaches the loopback sequencer, not the trap.
        rpc = re.search(r"^rpc\(\) \{ (curl .*); \}$", script, re.M).group(1)
        out = subprocess.run(["bash", "-c", block + "URL=$1\n" + rpc.replace("$1", "getLastBlockId").replace("${2:-[]}", "[]"),
                              "_", self.upstream], env=dict(os.environ), text=True, capture_output=True, check=True).stdout
        self.assertEqual(json.loads(out).get("result"), 7, out)
        self.assertEqual(self.trapped, [])

    def test_roundtrip_clients_sh_runs_without_proxy_variables(self):
        # cli/v040/roundtrip-clients.sh's readiness and stop requests to seqnet-chain on 127.0.0.1 followed http_proxy
        # (review round 4): its no-proxy lines, then its readiness curl line against the stand-in, with the trap set.
        script = (ROOT / "cli" / "v040" / "roundtrip-clients.sh").read_text(encoding="utf-8")
        block = re.search(r"^# no-proxy \{\n(.*?)^# \} no-proxy\n", script, re.M | re.S).group(1)
        ready = re.search(r"^ *(curl -fsS -m 2 -d '\{\"method\":\"module\.info\".*?\"http://127\.0\.0\.1:\$PORT/\")", script, re.M).group(1)
        stop = re.search(r"^ *(curl -fsS -m 5 -d '\{\"method\":\"module\.stop\".*?\"http://127\.0\.0\.1:\$PORT/\")", script, re.M).group(1)
        port = self.sequencer.server_address[1]
        for line in (ready, stop):
            subprocess.run(["bash", "-c", block + f"PORT={port}\n" + line], env=dict(os.environ), check=True,
                           capture_output=True)
        self.assertEqual(self.trapped, [], "a request went to the proxy named in http_proxy")
        self.assertEqual(len(self.served), 2, "the stand-in received the readiness and stop requests")

    def test_browser040_reads_ignore_the_proxy(self):
        explorer = _import(HERE / "browser040.py", "browser040_under_test")
        self.assertEqual(explorer.rpc(self.upstream + "/", "getLastBlockId"), 7)
        self.assertEqual(self.trapped, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
