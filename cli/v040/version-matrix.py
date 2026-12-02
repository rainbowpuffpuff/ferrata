#!/usr/bin/env python3
"""Cross-client LEZ-version matrix. Python 3 standard library only; safe under -I.

Loopback stand-ins answer getSequencerStatus (and getZoneId, the read LEZ v0.4.1 added, as
their LEZ version's sequencer does) and fail every read that follows. Real endpoints, when
explicitly supplied, are used only by version/read clients; signing commands are never run
against them.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error as urlerror, request as urlrequest

ROOT = Path(__file__).resolve().parent.parent.parent
BUILDS = ("v0.4.0-rc1", "v0.4.0-rc3", "v0.4.0", "v0.4.1")
LEZ_READ = ROOT / "scripts/lez-read.py"
# The decoder lez-read selects for a network, read from its Reader (its probe, no block read): a stand-in serves no
# blocks, so the head's read error alone would not show which generation lez-read chose (review round 1, finding 1).
LEZ_READ_SELECTION = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('lez_read', sys.argv[1])\n"
    "m = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(m)\n"
    "r = m.Reader(sys.argv[2], 512, 'auto')\n"
    "print('selected ' + r.lez_version + ('' if r.sure else ' (provisional)'))\n"
)
STANDIN_KINDS = (
    "v040", "v041", "v040-boot", "rc3", "gateway-rc3", "unknown-null",
    "unknown-error", "unknown-html", "unknown-garbage", "unknown-state",
)
NETWORK_TAGS = {
    "v040": "v0.4.0", "v041": "v0.4.1", "v040-boot": "v0.4.0", "rc3": "v0.4.0-rc3",
    "gateway-rc3": "v0.4.0-rc3", "unknown-null": "unknown",
    "unknown-error": "unknown", "unknown-html": "unknown",
    "unknown-garbage": "unknown", "unknown-state": "unknown",
}
# The LEZ tags a build stands for (cli/src/lezver.rs: check_for's generations): rc1 and rc3 builds both sign for an
# rc3 network, v0.4.0 and v0.4.1 builds only for their own.
GENERATIONS = {"v0.4.0-rc1": "v0.4.0-rc3", "v0.4.0-rc3": "v0.4.0-rc3",
               "v0.4.0": "v0.4.0", "v0.4.1": "v0.4.1"}
# The reads a version probe may make before anything is signed or decoded: v0.4.0's tell (getSequencerStatus) and
# v0.4.1's (getZoneId, LEZ #1168), both read before any block or account.
PROBE_METHODS = ("getSequencerStatus", "getZoneId")
# v0.4.1's getZoneId answer: the zone of the head state, 64 lowercase hex digits with no prefix (LEZ v0.4.1
# lez/sequencer/service/protocol/src/lib.rs:30, ZoneId serialized like ChannelId).
V041_ZONE = "a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8"
# Stand-ins that stand for a LEZ version and so answer getZoneId as that version's sequencer does. The unknown kinds
# answer it as themselves (the generic no-data error): they name no LEZ version, on this method or any other.
ZONE_ANSWERING_KINDS = frozenset({"v040", "v041", "v040-boot", "rc3", "gateway-rc3"})
SUBMITTING = frozenset({
    "sendTransaction", "send_transaction", "submitTransaction", "submit_transaction",
    "sendRawTransaction", "sendRawTransactionSync", "send", "submit",
})
ZERO32 = "00" * 32
ZERO20 = "0x" + "00" * 20


def expected_verdict(build: str, network: str) -> str:
    """match/refuse/unknown for a signing build and a network's expected tag."""
    if build not in BUILDS:
        raise ValueError(f"unknown build {build}")
    if network == "unknown":
        return "unknown"
    if network not in ("v0.4.0", "v0.4.0-rc3", "v0.4.1"):
        raise ValueError(f"unknown network {network}")
    return "match" if GENERATIONS[build] == network else "refuse"


def refusal(build: str, network: str, rpc: str) -> str:
    """The exact cli/src/lezver.rs::refusal text (without anyhow's prefix)."""
    first = f"refused before anything was signed or sent: this ferrata is built for LEZ {build}, but the sequencer at {rpc} "
    if network == "v0.4.0":
        return first + "runs LEZ v0.4.0 (it serves getSequencerStatus); use the ferrata cli/v040/build.sh builds"
    if network == "v0.4.1":
        return first + ("runs LEZ v0.4.1 (it serves getZoneId, which v0.4.0 does not; LEZ #1168 bound every "
                        "signature to the zone it returns); build this ferrata with LEZ_TAG=v0.4.1 cli/v040/build.sh")
    return first + ("runs a LEZ before v0.4.0 (it does not serve getSequencerStatus, which v0.4.0 added); "
                    "for the test network (LEZ v0.4.0-rc3) use the ferrata deploy/testnet/cli-rc3/build.sh builds")


def status_body(kind: str, request_id) -> tuple[int, bytes, str]:
    """The one getSequencerStatus reply for a named stand-in kind (v0.4.1 answers it as v0.4.0 does)."""
    base = {"jsonrpc": "2.0", "id": request_id}
    if kind in ("v040", "v041"):
        return 200, json.dumps(base | {"result": {"state": "online", "height": 7, "isOurTurn": True}}).encode(), "application/json"
    if kind == "v040-boot":
        return 200, json.dumps(base | {"error": {"code": -31902, "message": "Sequencer is not online yet"}}).encode(), "application/json"
    if kind == "rc3":
        return 200, json.dumps(base | {"error": {"code": -32601, "message": "Method not found"}}).encode(), "application/json"
    if kind == "gateway-rc3":
        return 403, json.dumps(base | {"error": {"code": -32601, "message": "method getSequencerStatus is not served by this gateway"}}).encode(), "application/json"
    if kind == "unknown-null":
        return 200, json.dumps(base | {"result": None}).encode(), "application/json"
    if kind == "unknown-error":
        return 200, json.dumps(base | {"error": {"code": -32000, "message": "unknown version"}}).encode(), "application/json"
    if kind == "unknown-html":
        return 502, b"<!doctype html><html><body>Bad Gateway</body></html>", "text/html"
    if kind == "unknown-garbage":
        return 200, b"this is not a JSON-RPC reply", "text/plain"
    if kind == "unknown-state":
        return 200, json.dumps(base | {"result": {"state": "syncing"}}).encode(), "application/json"
    raise ValueError(f"no such stand-in: {kind}")


def zone_body(kind: str, request_id) -> tuple[int, bytes, str]:
    """The one getZoneId reply for a stand-in kind that stands for a LEZ version, as that version's sequencer answers
    it. v0.4.1 serves the method (LEZ v0.4.1 lez/sequencer/service/rpc/src/lib.rs:158 `getZoneId`), answering its
    zone as 64 lowercase hex digits. v0.4.0 and rc3 do not have it, so their jsonrpsee router answers method-not-found
    (jsonrpsee-core 0.26.0 src/server/rpc_module.rs:381, ErrorObject from ErrorCode::MethodNotFound: -32601 "Method
    not found"), bootstrapping included: LEZ's -31902 not-online error comes from the methods a version has
    (lez/sequencer/actors/rpc_server/src/actor/service.rs: NotOnline), not from the router, so a booting v0.4.0
    sequencer still says method-not-found. A gateway that does not forward the method says so as it does for
    getSequencerStatus."""
    base = {"jsonrpc": "2.0", "id": request_id}
    if kind == "v041":
        return 200, json.dumps(base | {"result": V041_ZONE}).encode(), "application/json"
    if kind == "gateway-rc3":
        return 403, json.dumps(base | {"error": {"code": -32601, "message": "method getZoneId is not served by this gateway"}}).encode(), "application/json"
    return 200, json.dumps(base | {"error": {"code": -32601, "message": "Method not found"}}).encode(), "application/json"


class StandIn:
    """A threaded loopback HTTP JSON-RPC stand-in with a complete request log."""

    def __init__(self, kind: str, other_answers=None):
        self.kind = kind
        self.other_answers = other_answers or {}
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, _fmt, *_args):
                return

            def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler's name
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(min(length, 4 << 20))
                try:
                    req = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    req = {}
                method = req.get("method") if isinstance(req, dict) else None
                params = req.get("params") if isinstance(req, dict) else None
                with owner._lock:
                    owner.requests.append({"method": method, "params": params})
                if method == "getSequencerStatus":
                    status, body, content_type = status_body(owner.kind, req.get("id"))
                elif method == "getZoneId" and owner.kind in ZONE_ANSWERING_KINDS:
                    status, body, content_type = zone_body(owner.kind, req.get("id"))
                elif method in owner.other_answers:
                    body = json.dumps({"jsonrpc": "2.0", "id": req.get("id"),
                                       "result": owner.other_answers[method]}).encode()
                    status, content_type = 200, "application/json"
                else:
                    # Crucially, even the HTML/garbage version probes have a quick,
                    # plausible JSON-RPC error for the client's first actual read.
                    code = -31902 if owner.kind == "v040-boot" else -32000
                    body = json.dumps({"jsonrpc": "2.0", "id": req.get("id") if isinstance(req, dict) else None,
                                       "error": {"code": code, "message": f"{owner.kind} stand-in: no data for {method}"}}).encode()
                    status, content_type = 200, "application/json"
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, name=f"version-matrix-{kind}", daemon=True)

    def start(self):
        self.thread.start()
        return self

    @property
    def url(self):
        host, port = self.server.server_address
        return f"http://{host}:{port}/rpc"

    def received_methods(self, start=0):
        with self._lock:
            return [r["method"] for r in self.requests[start:]]

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class Network:
    def __init__(self, name: str, url: str, expected: str, standin: StandIn | None = None):
        self.name, self.url, self.expected, self.standin = name, url, expected, standin

    @property
    def real(self):
        return self.standin is None

    @property
    def site(self):
        return self.url[:-4] if self.url.endswith("/rpc") else self.url


def clean_env():
    env = os.environ.copy()
    # No inherited sequencer/key/wallet selection may affect a probe. No helper
    # reads a secret from its environment or emits these variables.
    for key in list(env):
        if key.startswith("FERRATA_") or key.upper() in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env.pop("RISC0_DEV_MODE", None)
    return env


def shown_command(command: list[str]) -> str:
    """A command as a record shows it: interpreters by name, paths inside the repository relative to it (no machine
    path in a record)."""
    out = []
    for i, part in enumerate(command):
        if i == 0 and part == sys.executable:
            part = "python3"
        elif i == 0 and os.path.basename(part) == "node":
            part = "node"
        elif part.startswith(str(ROOT) + os.sep):
            part = os.path.relpath(part, ROOT)
        out.append(part)
    return shlex.join(out)


def run_command(command: list[str], timeout: float):
    shown = shown_command(command)
    try:
        p = subprocess.run(command, cwd=ROOT, env=clean_env(), text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
        code, output = p.returncode, p.stderr + p.stdout
    except subprocess.TimeoutExpired as e:
        code = 124
        output = f"TIMEOUT after {timeout}s\n{(e.stderr or b'').decode(errors='replace') if isinstance(e.stderr, bytes) else (e.stderr or '')}{(e.stdout or b'').decode(errors='replace') if isinstance(e.stdout, bytes) else (e.stdout or '')}"
    except OSError as e:
        code, output = 127, str(e)
    return code, output, shown


def submitting(methods):
    return [m for m in methods if m in SUBMITTING or (isinstance(m, str) and re.search(r"(send|submit).*transaction", m, re.I))]


def clip(output: str) -> str:
    """What a cell records of a command's output: its first 400 characters (verdicts read the whole output)."""
    return output[:400]


def base_cell(client: str, network: Network, build: str, expected: str):
    return {
        "client": client, "network": network.name, "build": build,
        "network_expected": network.expected, "expected": expected, "observed": {},
        "status": "fail", "command": None, "exit_code": None, "output": "",
        "received_methods": [], "reason": "",
    }


def finish(cell, ok: bool, observed_version=None, reason=""):
    cell["observed"]["version"] = observed_version
    cell["status"] = "pass" if ok else "fail"
    if not ok:
        cell["reason"] = reason or "observed verdict differs from expected"
    return cell


def skipped(client, network, build, expected, reason, command=None):
    c = base_cell(client, network, build, expected)
    c.update(status="skip", reason=reason, command=command, observed={"version": "not run"})
    return c


def node_version():
    node = shutil.which("node")
    if not node:
        return None, None
    p = subprocess.run([node, "--version"], text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    try:
        return node, int(p.stdout.strip().lstrip("v").split(".")[0])
    except ValueError:
        return node, None


class Matrix:
    def __init__(self, out: Path, real_rc3=None, real_v040=None, bins=None, *,
                 network_names=None, standin_kinds=None, builds=None,
                 include_js=True, include_python=True, include_rust=True, timeout=45.0):
        self.out = Path(out)
        self.real_rc3, self.real_v040 = real_rc3, real_v040
        self.bins = bins if bins is not None else {}
        self.network_names = list(network_names) if network_names is not None else list(STANDIN_KINDS)
        self.standin_kinds = standin_kinds or {}
        self.builds = list(builds) if builds is not None else list(BUILDS)
        self.include_js, self.include_python, self.include_rust = include_js, include_python, include_rust
        self.timeout = max(timeout, 45.0)
        self.scratch = self.out / "scratch"
        self.networks: list[Network] = []
        self.servers: list[StandIn] = []
        self.eth_chain_url = "http://127.0.0.1:9"
        self.results: list[dict] = []
        self.node, self.node_major = node_version()

    def setup(self):
        self.out.mkdir(parents=True, exist_ok=True)
        self.scratch.mkdir(parents=True, exist_ok=True)
        # seqnet-chain asks eth_chainId before lezver::require (but needs no
        # other Ethereum answer to reach it). This is a separate server: every
        # non-status method on a LEZ stand-in still returns an error as required.
        eth = StandIn("v040", {"eth_chainId": "0x1"}).start()
        self.servers.append(eth)
        self.eth_chain_url = eth.url
        for name in self.network_names:
            kind = self.standin_kinds.get(name, name)
            server = StandIn(kind).start()
            self.servers.append(server)
            self.networks.append(Network(name, server.url, NETWORK_TAGS[name], server))
        # Mutation testing can replace a stand-in while keeping its expected tag.
        for name in self.standin_kinds:
            if name not in self.network_names and name in NETWORK_TAGS:
                server = StandIn(self.standin_kinds[name]).start()
                self.servers.append(server)
                self.networks.append(Network(name, server.url, NETWORK_TAGS[name], server))
        if "real-rc3" in self.network_names and self.real_rc3:
            self.networks.append(Network("real-rc3", self.real_rc3, "v0.4.0-rc3"))
        elif self.real_rc3 and self.network_names == list(STANDIN_KINDS):
            self.networks.append(Network("real-rc3", self.real_rc3, "v0.4.0-rc3"))
        if "real-v040" in self.network_names and self.real_v040:
            self.networks.append(Network("real-v040", self.real_v040, "v0.4.0"))
        elif self.real_v040 and self.network_names == list(STANDIN_KINDS):
            self.networks.append(Network("real-v040", self.real_v040, "v0.4.0"))

    def close(self):
        for server in reversed(self.servers):
            server.close()

    def run(self):
        try:
            self.setup()
            self.prepare_scratch()
            for network in self.networks:
                if self.include_js:
                    self.run_javascript(network)
                if self.include_python:
                    self.run_lez_read(network)
                if self.include_rust:
                    for build in self.builds:
                        self.run_rust(network, build)
            self.write()
            return audit_entries(self.results) == [] and all(c["status"] != "fail" for c in self.results)
        finally:
            self.close()

    def prepare_scratch(self):
        # Public test-only material. No output includes its contents.
        (self.scratch / "seed.txt").write_text("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about\n")
        (self.scratch / "password.txt").write_text("version-matrix-only\n")
        (self.scratch / "key.hex").write_text("01" * 32 + "\n")
        for name in ("seed.txt", "password.txt", "key.hex"):
            os.chmod(self.scratch / name, 0o600)
        (self.scratch / "empty.bootstrap").write_bytes(b"")

    def js_command(self, network, *extra):
        return [self.node, str(ROOT / "cli/v040/version-matrix.mjs"), network.url, *extra]

    def js_skip(self, network, reason):
        self.results.extend([
            skipped("js:wallet", network, build, "version gate",
                    reason) for build in ("v0.4.0-rc3", "v0.4.0", "v0.4.1")
        ])
        self.results.append(skipped("js:ferrata-msg", network, "auto", "print detected version", reason))
        self.results.append(skipped("js:explorer", network, "auto", "select decoder", reason))

    def run_javascript(self, network):
        if not self.node:
            self.js_skip(network, "node is absent (Node 18 or later is required)")
            return
        if self.node_major is None:
            self.js_skip(network, "could not determine node's major version")
            return
        message_reason = None if self.node_major >= 20 else f"ferrata-msg requires Node 20+ (found {self.node_major})"
        command = self.js_command(network, *(["--no-msg"] if message_reason else []))
        before = len(network.standin.requests) if network.standin else 0
        code, observed, output, shown = self.run_json_helper(command)
        methods = network.standin.received_methods(before) if network.standin else []
        if observed is None:
            for build in ("v0.4.0-rc3", "v0.4.0", "v0.4.1"):
                self.results.append(self.failed_helper(
                    "js:wallet", network, build, "version gate", shown, code, output, methods,
                    "node helper did not return one JSON object"))
            self.results.extend([
                self.failed_helper("js:ferrata-msg", network, "auto", "print detected version", shown, code, output, methods, "node helper did not return one JSON object"),
                self.failed_helper("js:explorer", network, "auto", "select decoder", shown, code, output, methods, "node helper did not return one JSON object"),
            ])
            return
        if message_reason:
            self.results.append(skipped("js:ferrata-msg", network, "auto", "print detected version", message_reason, shown))
        else:
            self.results.append(self.evaluate_message(network, observed.get("message"), shown, code, output, methods))
        self.results.append(self.evaluate_explorer(network, observed.get("explorer"), shown, code, output, methods))
        for build in ("v0.4.0-rc3", "v0.4.0", "v0.4.1"):
            self.run_forced_wallet(network, build)

    def failed_helper(self, client, network, build, expected, command, code, output, methods, reason):
        c = base_cell(client, network, build, expected)
        c.update(command=command, exit_code=code, output=output, received_methods=methods)
        return finish(c, False, "unavailable", reason)

    def run_json_helper(self, command):
        shown = shown_command(command)
        try:
            p = subprocess.run(command, cwd=ROOT, env=clean_env(), text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=self.timeout, check=False)
            code, output = p.returncode, (p.stderr + p.stdout)[:400]
            raw = p.stdout.strip().splitlines()
            try:
                data = json.loads(raw[-1]) if raw else None
            except ValueError:
                data = None
            return code, data, output, shown
        except subprocess.TimeoutExpired:
            return 124, None, f"TIMEOUT after {self.timeout}s", shown
        except OSError as e:
            return 127, None, str(e)[:400], shown

    def run_forced_wallet(self, network, build):
        command = self.js_command(network, "--assume", build, "--wallet-only")
        before = len(network.standin.requests) if network.standin else 0
        code, data, output, shown = self.run_json_helper(command)
        methods = network.standin.received_methods(before) if network.standin else []
        c = base_cell("js:wallet", network, build, "match" if expected_verdict(build, network.expected) == "match" else "refuse before signing")
        c.update(command=shown, exit_code=code, output=output, received_methods=methods)
        if data is None or code != 0 or not isinstance(data.get("wallet"), dict):
            self.results.append(finish(c, False, "unavailable", "wallet helper failed or returned no wallet result"))
            return
        w = data["wallet"]
        found = w.get("detected", {}).get("version", "unknown")
        after = w.get("afterRecheck", {})
        verdict = expected_verdict(build, network.expected)
        bad = []
        if found != network.expected:
            bad.append(f"detected {found}, expected {network.expected}")
        if w.get("connect", {}).get("assumed") != build:
            bad.append("the account generation was not the requested one")
        if verdict == "match":
            if after.get("recheck") is not True or after.get("signingAllowed") is not True or after.get("readOnly") is not False:
                bad.append("matching network did not reopen signing")
        else:
            if after.get("recheck") is not False or after.get("signingAllowed") is not False:
                bad.append("mismatch/unknown answer allowed the pre-signature gate")
        if verdict == "refuse":
            if after.get("mismatch") is not True or after.get("readOnly") is not True or after.get("version") != "unknown":
                bad.append("a known generation mismatch did not become final/read-only")
            error = after.get("error") or ""
            if network.expected not in error or build not in error or "before anything was signed or sent" not in error:
                bad.append("mismatch refusal text does not name both generations")
        if submitting(methods) or any(m not in PROBE_METHODS for m in methods):
            bad.append(f"unexpected non-probe RPCs: {methods}")
        done = finish(c, not bad, "unknown" if verdict != "match" and verdict != "unknown" else found,
                      "; ".join(bad))
        done["observed"].update({
            "detected": found, "connectVersion": w.get("connect", {}).get("connectVersion"),
            "afterRecheckVersion": after.get("version"), "recheck": after.get("recheck"),
            "signingAllowed": after.get("signingAllowed"), "readOnly": after.get("readOnly"),
            "mismatch": after.get("mismatch"), "error": after.get("error"),
        })
        self.results.append(done)

    def evaluate_message(self, network, data, command, code, output, methods):
        c = base_cell("js:ferrata-msg", network, "auto", f"print {network.expected}")
        c.update(command=command, exit_code=code, output=output, received_methods=methods)
        bad = []
        if not isinstance(data, dict) or code != 0 or data.get("exitCode") != 0:
            bad.append("ferrata-msg --lez-version did not exit 0")
            version = "unavailable"
        else:
            version = str(data.get("version", "")).strip()
            if version != network.expected:
                bad.append(f"printed {version!r}, expected {network.expected!r}")
        if submitting(methods) or any(m not in PROBE_METHODS for m in methods):
            bad.append(f"unexpected non-probe RPCs: {methods}")
        return finish(c, not bad, version, "; ".join(bad))

    def evaluate_explorer(self, network, data, command, code, output, methods):
        c = base_cell("js:explorer", network, "auto", "selected decoder (rc3 provisional on unknown)")
        c.update(command=command, exit_code=code, output=output, received_methods=methods)
        bad = []
        if not isinstance(data, dict) or code != 0:
            bad.append("explorer helper failed")
            version = "unavailable"
        else:
            version = data.get("version")
            if network.expected == "unknown":
                if version != "v0.4.0-rc3" or data.get("versionKnown") is not False or data.get("decoder") != "lez-rc3":
                    bad.append("unknown did not select a provisional rc3 decoder")
            else:
                want_decoder = {"v0.4.0": "lez040", "v0.4.1": "lez041"}.get(network.expected, "lez-rc3")
                if version != network.expected or data.get("versionKnown") is not True or data.get("decoder") != want_decoder:
                    bad.append(f"selected {version}/{data.get('decoder')}, known={data.get('versionKnown')}")
        if submitting(methods):
            bad.append(f"submitting RPC received: {submitting(methods)}")
        done = finish(c, not bad, version, "; ".join(bad))
        if isinstance(data, dict):
            done["observed"].update(decoder=data.get("decoder"), versionKnown=data.get("versionKnown"))
        return done

    def run_lez_read(self, network):
        command = [sys.executable, "-I", str(LEZ_READ), "--lez", network.site,
                   "--lez-version", "auto", "--json", "head"]
        before = len(network.standin.requests) if network.standin else 0
        # A real head may be large and its reader has a 120 second budget.
        code, output, shown = run_command(command, max(self.timeout, 150) if network.real else self.timeout)
        methods = network.standin.received_methods(before) if network.standin else []
        c = base_cell("py:lez-read", network, "auto", "auto-probe, read head only; otherwise report the read error")
        c.update(command=shown, exit_code=code, output=clip(output), received_methods=methods)
        version = None
        full_output = output
        m = re.search(r'"lez"\s*:\s*"(v0\.4\.1|v0\.4\.0(?:-rc3)?)"', full_output)
        if m:
            version = m.group(1)
        else:
            m = re.search(r"decoding as (v0\.4\.1|v0\.4\.0(?:-rc3)?)", full_output)
            version = m.group(1) if m else "error"
        bad = []
        if submitting(methods):
            bad.append(f"submitting RPC received: {submitting(methods)}")
        if code not in (0, 1, 2) or code == 124:
            bad.append(f"unexpected lez-read exit {code}")
        observed_version = "v0.4.0-rc3 (provisional)" if network.expected == "unknown" and version == "v0.4.0-rc3" else version
        if network.expected != "unknown" and version not in (None, "error") and version != network.expected:
            bad.append(f"decoded as {version}, expected {network.expected}")
        if code == 0 and version != network.expected:
            bad.append(f"successful head names {version}, expected {network.expected}")
        if network.standin and methods[:1] != ["getSequencerStatus"]:
            bad.append(f"no version probe before the read: {methods[:3]}")
        # Which decoder lez-read selects, observed directly: the network's own on a known one, rc3 provisionally on an
        # unknown answer.
        scode, soutput, _ = run_command([sys.executable, "-I", "-c", LEZ_READ_SELECTION, str(LEZ_READ), network.site],
                                        self.timeout)
        m = re.search(r"^selected (\S+(?: \(provisional\))?)$", soutput, re.M)
        selected = m.group(1) if scode == 0 and m else f"error (exit {scode})"
        c["observed"]["selected"] = selected
        want = "v0.4.0-rc3 (provisional)" if network.expected == "unknown" else network.expected
        if selected != want:
            bad.append(f"lez-read selects {selected}, expected {want}")
        # A failing head is expected from a stand-in (its reads all fail). It is
        # still a valid observation: output records the error and methods above
        # prove auto-probing/read-only behavior. Real writes are impossible: this
        # fixed command is the only real-network invocation.
        self.results.append(finish(c, not bad, observed_version, "; ".join(bad)))

    def bin_path(self, build, executable):
        directory = self.bins.get(build)
        return (self.out / "__missing__" / build) if directory is None else self.resolve_bin_dir(directory) / executable

    @staticmethod
    def resolve_bin_dir(path):
        p = Path(path)
        return (ROOT / p).resolve() if not p.is_absolute() else p.resolve()

    def executable(self, build, executable):
        if build not in self.bins:
            return None, f"no --bin {build}=PATH was supplied for {executable}"
        p = self.resolve_bin_dir(self.bins[build]) / executable
        if not p.is_file() or not os.access(p, os.X_OK):
            return None, f"missing executable: {p}"
        return p, None

    def run_rust(self, network, build):
        ferrata, why = self.executable(build, "ferrata")
        command = [str(ferrata or self.bin_path(build, "ferrata")), "--sequencer", network.url, "lez-version"]
        if why:
            self.results.append(skipped("rust:ferrata:lez-version", network, build, "match or exact refusal", why, shown_command(command)))
        else:
            self.results.append(self.rust_version(network, build, ferrata))
        for client, executable in (("rust:ferrata:deposit", "ferrata"), ("rust:ferrata:attest-init", "ferrata"),
                                   ("rust:ferrata-relayer", "ferrata-relayer"), ("rust:seqnet-fund", "seqnet-fund"),
                                   ("rust:seqnet-txs", "seqnet-txs"), ("rust:seqnet-chain", "seqnet-chain")):
            if network.real:
                self.results.append(skipped(client, network, build, "no signing against a real network",
                                            "real endpoints receive version/read probes only"))
                continue
            path, why = self.executable(build, executable)
            command = self.signing_command(executable, network, path or self.bin_path(build, executable))
            if why:
                self.results.append(skipped(client, network, build, "stop at lezver::require", why, shown_command(command)))
            else:
                self.results.append(self.rust_signing(client, executable, network, build, path))

    def rust_version(self, network, build, path):
        before = len(network.standin.requests) if network.standin else 0
        command = [str(path), "--sequencer", network.url, "lez-version"]
        code, output, shown = run_command(command, self.timeout)
        methods = network.standin.received_methods(before) if network.standin else []
        verdict = expected_verdict(build, network.expected)
        c = base_cell("rust:ferrata:lez-version", network, build, verdict)
        c.update(command=shown, exit_code=code, output=clip(output), received_methods=methods)
        bad = []
        # The build's tag is printed once the network's answer is read; an unknown answer stops before that line.
        if verdict != "unknown" and f"this ferrata: LEZ {build}" not in output:
            bad.append("the binary did not print the requested build tag")
        if verdict == "match":
            if code != 0 or "match: this ferrata may sign and send there" not in output:
                bad.append("matching generation was not accepted")
            observed = network.expected if code == 0 else "refused"
        elif verdict == "refuse":
            if code != 1 or refusal(build, network.expected, network.url) not in output:
                bad.append("exit 1 with the exact lezver::refusal text was not observed")
            observed = "refused" if code == 1 else "accepted"
        else:
            if code != 1 or not ("its LEZ version is unknown" in output or "no JSON-RPC reply" in output):
                bad.append("unknown answer was not stopped as unknown/no JSON-RPC")
            observed = "unknown" if code == 1 else "accepted"
        if submitting(methods) or any(m not in PROBE_METHODS for m in methods):
            bad.append(f"unexpected non-probe RPCs: {methods}")
        return finish(c, not bad, observed, "; ".join(bad))

    def signing_command(self, executable, network, path):
        s = self.scratch
        unique = re.sub(r"[^a-zA-Z0-9_.-]", "_", f"{network.name}-{executable}")
        wallet, state = s / f"wallet-{unique}", s / f"state-{unique}"
        common_seed = ["--seed", str(s / "seed.txt"), "--lez-wallet", str(wallet),
                       "--lez-password-file", str(s / "password.txt")]
        if executable == "ferrata":
            return [str(path), "--sequencer", network.url, "--eth-rpc", "http://127.0.0.1:9",
                    "deposit", "--denomination", "1", "--kind", "public", "--i-accept-public-account", "--send", "--yes"]
        if executable == "ferrata-relayer":
            # ferrata-relayer refuses to start without the chain it pins (internal review C-8), before it reads the LEZ
            # version: without --chain-id this cell would stop before its probe.
            return [str(path), "--eth-rpc", "http://127.0.0.1:9", "--vault", ZERO20, "--chain-id", "1",
                    "--unlocked", ZERO20, "--startup-wait", "0", "--state", str(state),
                    "--sequencer", network.url, *common_seed, "--bridge-account", ZERO32, "status"]
        if executable == "seqnet-fund":
            return [str(path), "--sequencer", network.url, *common_seed,
                    "--faucet-home", str(s / f"faucet-{unique}"), "--public-only"]
        if executable == "seqnet-txs":
            return [str(path), "--sequencer", network.url, "--home", str(wallet), "--bridge-account", ZERO32]
        if executable == "seqnet-chain":
            return [str(path), "--listen", "127.0.0.1:0", "--eth-rpc", self.eth_chain_url,
                    "--chain-id", "1", "--vault", ZERO20, "--user", ZERO20,
                    "--sequencer", network.url, *common_seed, "--bridge-account", ZERO32,
                    "--bridge-program", str(s / "empty.bootstrap"), "--relayer-bin", str(s / "no-relayer"),
                    "--relayer", ZERO20, "--relayer-state", str(state), "--relayer-inbox", str(s / f"inbox-{unique}"),
                    "--mock", ZERO20, "--prover", ZERO20, "--release-image-id", ZERO32,
                    "--log", str(s / f"chain-{unique}.jsonl")]
        raise ValueError(executable)

    def attest_command(self, network, path):
        s = self.scratch
        unique = re.sub(r"[^a-zA-Z0-9_.-]", "_", network.name)
        return [str(path), "--sequencer", network.url, "attest", "--program", ZERO32,
                "--key", str(s / "key.hex"), "--state-dir", str(s / f"attest-{unique}"),
                "--send", "--yes", "init", "--preset", "sepolia", "--bootstrap", str(s / "empty.bootstrap"),
                "--checkpoint", ZERO32]

    def rust_signing(self, client, executable, network, build, path):
        command = self.attest_command(network, path) if client == "rust:ferrata:attest-init" else self.signing_command(executable, network, path)
        before = len(network.standin.requests)
        code, output, shown = run_command(command, self.timeout)
        methods = network.standin.received_methods(before)
        verdict = expected_verdict(build, network.expected)
        c = base_cell(client, network, build, verdict)
        c.update(command=shown, exit_code=code, output=clip(output), received_methods=methods)
        # The relayer reads the LEZ version before its Ethereum start-up (59403b3e), so it is held like every other
        # client: a relayer that makes no LEZ request fails below (review round 1, finding 2; matrix-1 was recorded with
        # a skip here, before that fix).
        bad = []
        if "getSequencerStatus" not in methods:
            bad.append("lezver::require was not reached")
        if verdict == "match":
            if "refused before anything was signed or sent" in output or "its LEZ version is unknown" in output or "no JSON-RPC reply" in output:
                bad.append("matching network did not get past the version check")
            observed = "past version check" if not bad else "version refusal"
        elif verdict == "refuse":
            if code != 1 or refusal(build, network.expected, network.url) not in output:
                bad.append("exit 1 with the exact generation refusal was not observed")
            observed = "refused" if code == 1 else "accepted"
        else:
            if code != 1 or not ("its LEZ version is unknown" in output or "no JSON-RPC reply" in output):
                bad.append("unknown answer was not stopped")
            observed = "unknown" if code == 1 else "accepted"
        if verdict != "match" and any(m not in PROBE_METHODS for m in methods):
            bad.append(f"methods after mismatch/unknown: {methods}")
        return finish(c, not bad, observed, "; ".join(bad))

    def write(self):
        passed = sum(c["status"] == "pass" for c in self.results)
        failed = sum(c["status"] == "fail" for c in self.results)
        skips = sum(c["status"] == "skip" for c in self.results)
        report = {"format": 1, "summary": {"pass": passed, "fail": failed, "skip": skips},
                  "results": self.results, "audit": audit_entries(self.results)}
        (self.out / "matrix.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        lines = ["# LEZ version client matrix", "",
                 f"**{passed} pass, {failed} fail, {skips} skip.** A skip is never counted as a pass.", "",
                 "| Client | Build | Network | Expected | Observed | Status | Exit | RPC methods | Output (first 400 chars) |",
                 "|---|---|---|---|---|---|---:|---|---|"]
        for c in self.results:
            observed = c["observed"].get("version") if isinstance(c["observed"], dict) else str(c["observed"])
            vals = [c["client"], c["build"], c["network"], c["expected"], observed, c["status"],
                    "" if c["exit_code"] is None else c["exit_code"], ", ".join(map(str, c["received_methods"])),
                    c["reason"] + ("; " if c["reason"] and c["output"] else "") + c["output"]]
            vals = [str(v).replace("|", "\\|").replace("\r", " ").replace("\n", "<br>") for v in vals]
            lines.append("| " + " | ".join(vals) + " |")
        if report["audit"]:
            lines.extend(["", "## Internal audit failures", "", *[f"- {x}" for x in report["audit"]]])
        (self.out / "matrix.md").write_text("\n".join(lines) + "\n")


def audit_entries(entries):
    """Independent consistency checks; a caller cannot turn a bad cell into a pass by editing status."""
    issues = []
    for i, c in enumerate(entries):
        label = f"{c.get('client')} {c.get('build')} {c.get('network')}"
        if c.get("status") not in ("pass", "fail", "skip"):
            issues.append(f"{label}: invalid status {c.get('status')}")
        methods = c.get("received_methods") or []
        if c.get("status") == "pass" and submitting(methods) and c.get("expected") != "match":
            issues.append(f"{label}: passed despite submitting RPCs on a refusal/unknown/read cell")
        observed = c.get("observed") or {}
        signing = observed.get("signingAllowed") if isinstance(observed, dict) else None
        if signing in (True, "signed") and str(c.get("expected", "")).startswith("refuse"):
            issues.append(f"{label}: client claims signed/signing allowed on a mismatch")
        if c.get("status") == "pass" and not c.get("reason", "") == "":
            # Failures always carry a reason. Treat an edited status+reason as suspect rather than hiding it.
            issues.append(f"{label}: pass carries a failure reason")
    return issues


def parse_bins(values):
    out = {}
    for value in values:
        if "=" not in value:
            raise argparse.ArgumentTypeError(f"--bin needs TAG=PATH: {value}")
        tag, path = value.split("=", 1)
        if tag not in BUILDS or not path:
            raise argparse.ArgumentTypeError(f"--bin tag must be one of {', '.join(BUILDS)}: {value}")
        out[tag] = path
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path, help="output directory for matrix.json, matrix.md and scratch state")
    ap.add_argument("--bin", action="append", default=[], metavar="TAG=PATH", help="Rust binary directory; repeatable")
    ap.add_argument("--rc3-url", help="a real LEZ v0.4.0-rc3 sequencer (version/read probes only)")
    ap.add_argument("--v040-url", help="a real LEZ v0.4.0 sequencer (version/read probes only)")
    ap.add_argument("--timeout", type=float, default=45.0, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    matrix = Matrix(args.out, args.rc3_url, args.v040_url, parse_bins(args.bin), timeout=args.timeout)
    ok = matrix.run()
    result = json.loads((args.out / "matrix.json").read_text())["summary"]
    print(f"{args.out / 'matrix.md'}: {result['pass']} pass, {result['fail']} fail, {result['skip']} skip")
    return 0 if ok and result["fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
