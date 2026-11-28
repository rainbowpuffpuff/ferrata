#!/usr/bin/env python3
"""Browser-test the wallet's LEZ v0.4.0 path against the local v040_stub.py sequencer, or a live LEZ v0.4.0 sequencer.

    python3 deploy/testnet/web/wallet/test/v040_page.py --out DIR      (TMPDIR: a short path, or none)
    python3 deploy/testnet/web/wallet/test/v040_page.py --out DIR --sequencer http://127.0.0.1:PORT

Only loopback is contacted.  Chromium imports BIP-39's public all-`abandon` phrase, sends 2.5 configured token units
from account /0 to /1, and Node independently decodes and verifies the wire recorded by the stub.  Checks are written
to OUT/record.json; any failed check (or an interrupted test) gives exit status 1.

With --sequencer (LEZ v0.4.0's own sequencer on loopback, e.g. cli/v040/seq040.sh's): no stub; a recording proxy in
this process passes the page's RPC to that sequencer and logs every sendTransaction wire.  The phrase is BIP-39's
`legal winner` test vector (its accounts are fresh there, whatever earlier runs used the all-`abandon` ones), its
account /0 is first paid 10 LGO from LEZ v0.4.0's published local test account (its Justfile's `--secret`), and after
the page's send the sequencer itself is asked: the transaction's receipt, the block holding it (decoded and its hash
recomputed by lez040.js), and the recipient's balance.
"""
import argparse
import errno
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """The live mode passes requests to one loopback sequencer: a redirect is answered as it came, never followed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"redirect to {newurl} not followed", headers, fp)


# No proxy: build_opener's default ProxyHandler would pass these loopback requests to http_proxy's host (review M1).
LOOPBACK_ONLY = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
# The local servers this script starts (pwa_serve.py forwards /rpc to the loopback recorder or stub) without proxy
# variables, for the same reason.
NO_PROXY_ENV = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
NO_PROXY_ENV["NO_PROXY"] = NO_PROXY_ENV["no_proxy"] = "127.0.0.1,localhost"

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PHRASE = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"
# BIP-39's second published test vector, for the live mode (fresh accounts on a sequencer other runs have used).
LIVE_PHRASE = "legal winner thank year wave sausage worth useful legal winner thank yellow"
# LEZ v0.4.0's published local test account (its Justfile's `account import public --secret`, funded by local genesis).
PUBLISHED_SECRET = "10a26a9aec7d34b82364eeae45c5294dbb0a764b000b94eeb9b58511dc487c4d"
FUNDING = 10_000_000_000  # 10 LGO (9 decimals) for the live payer
PASSPHRASE = "v040 browser test passphrase"


class Record:
    def __init__(self, out):
        self.out, self.checks, self.t0 = out, [], time.time()

    def check(self, name, ok, detail=""):
        self.checks.append({"name": name, "ok": bool(ok), "detail": str(detail), "t": round(time.time() - self.t0, 1)})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)
        return bool(ok)

    def save(self, extra):
        passed = sum(check["ok"] for check in self.checks)
        with open(os.path.join(self.out, "record.json"), "w", encoding="utf-8") as f:
            json.dump({"passed": passed, "total": len(self.checks), "checks": self.checks, **extra}, f, indent=1)
        print(f"{passed} of {len(self.checks)}", flush=True)
        return passed == len(self.checks)


def node(js, *args):
    """Run the wallet codec exactly as pwa_e2e.py's helper does."""
    return subprocess.run(["node", "--input-type=module", "-e", js, *args], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout


def wait_js(page, expression, timeout=15000):
    """Poll without page.wait_for_function: the page CSP forbids its eval."""
    end = time.time() + timeout / 1000
    last = None
    while time.time() < end:
        try:
            if page.evaluate(expression):
                return True
        except Exception as error:  # a navigation can race a poll
            last = error
        time.sleep(0.25)
    raise TimeoutError(f"{expression} (last error: {last})")


def browser_tempdir(out):
    """Chromium keeps Unix sockets under TMPDIR, whose path must stay short (107 bytes for the whole socket path): TMPDIR
    when it is set, short and writable; otherwise OUT itself through a short /proc/PID/fd path (Linux), so that every
    browser write stays in --out and no other temporary folder is made.
    """
    given = os.environ.get("TMPDIR", "")
    if given and len(given) <= 40:
        try:
            probe = tempfile.mkdtemp(prefix="v040-probe-", dir=given)
            os.rmdir(probe)
            return given, given
        except OSError as error:
            if error.errno not in (errno.EROFS, errno.EACCES, errno.EPERM, errno.ENOENT):
                raise
    fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY)
    return f"/proc/{os.getpid()}/fd/{fd}", out


def launch(command, stream):
    """A local server of this run (pwa_serve.py, the stub), without the environment's proxy variables."""
    return subprocess.Popen(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, env=NO_PROXY_ENV)


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def rpc(port, method, params=None):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}/rpc", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
    with LOOPBACK_ONLY.open(request, timeout=2) as response:
        return json.load(response)


def await_servers(rpc_port, web_port, processes):
    deadline = time.time() + 20
    while time.time() < deadline:
        for process in processes:
            if process.poll() is not None:
                raise RuntimeError(f"local server exited early with status {process.returncode}")
        try:
            if rpc(rpc_port, "getSequencerStatus").get("result", {}).get("state") != "online":
                continue
            with LOOPBACK_ONLY.open(f"http://127.0.0.1:{web_port}/wallet/config.json", timeout=2) as response:
                if json.load(response).get("token", {}).get("decimals") is not None:
                    return
        except (OSError, ValueError, urllib.error.URLError):
            time.sleep(0.1)
    raise TimeoutError("the loopback sequencer or web server did not start")


class Recorder(http.server.BaseHTTPRequestHandler):
    """The live mode's RPC hop: each POST goes to the sequencer as it came; each sendTransaction's wire and the
    sequencer's answer (its hash, or its error) are logged as v040_stub.py logs them, every method to `methods`."""
    upstream, wire_log, methods, lock = None, None, [], threading.Lock()

    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        forward = urllib.request.Request(self.upstream, data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
        try:
            with LOOPBACK_ONLY.open(forward, timeout=60) as response:
                status, data = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, data = error.code, error.read()
        except OSError as error:
            status, data = 502, json.dumps({"jsonrpc": "2.0", "id": None,
                                            "error": {"code": -32000, "message": f"upstream: {error}"}}).encode()
        try:
            request = json.loads(body)
        except ValueError:
            request = None
        with self.lock:
            for one in request if isinstance(request, list) else [request]:
                if not isinstance(one, dict):
                    continue
                self.methods.append(one.get("method"))
                if one.get("method") == "sendTransaction":
                    try:
                        answer = json.loads(data)
                    except ValueError:
                        answer = {"error": data[:200].decode(errors="replace")}
                    item = {"wire": (one.get("params") or [None])[0]}
                    if isinstance(answer, dict) and "result" in answer:
                        item["hash"] = str(answer["result"]).lower().removeprefix("0x")
                    else:
                        item["error"] = answer.get("error") if isinstance(answer, dict) else str(answer)
                    with open(self.wire_log, "a", encoding="utf-8") as f:
                        f.write(json.dumps(item, separators=(",", ":")) + "\n")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def loopback_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit(f"--sequencer must be a loopback http:// URL, not {url}")
    return url.rstrip("/")


FUND_JS = r"""
import * as lez from './lez040.js';
import { seedOf } from './lez.js';
import { webcrypto } from 'node:crypto';
if (!globalThis.crypto) globalThis.crypto = webcrypto;
const [url, phrase, secretHex, amount] = process.argv.slice(1);
const seq = new lez.Sequencer(url), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const secret = lez.unhex(secretHex), from = { secret, accountId: lez.publicAccountId(secret) };
const to = lez.deriveNode(seedOf(phrase), [0]);
const fee = await seq.feeState(), bs = BigInt(fee.base_fee_stor), maxFee = 900n * (bs * 8n > 64n ? bs * 8n : 64n);
const nonce = BigInt((await seq.nonces([from.accountId]))[0]);
const before = BigInt((await seq.balance(to.accountId)) ?? 0);
const tx = lez.buildTransfer({ from, to: to.accountId, toKey: before === 0n ? lez.initialKey(to.secret) : null,
  amount: BigInt(amount), nonce, gasLimit: 0n, tip: 0n, maxFee });
await seq.send(tx.wire);
let receipt = null;
for (let i = 0; i < 90 && !receipt; i++) { receipt = await seq.receipt(tx.hash); if (!receipt) await sleep(1000); }
const after = BigInt((await seq.balance(to.accountId)) ?? 0);
console.log(JSON.stringify({ hash: tx.hash, nonce: String(nonce), success: !!(receipt && receipt.success),
  payee: lez.idToString(to.accountId), before: String(before), after: String(after) }));
"""


AFTER_JS = r"""
import * as lez from './lez040.js';
import { seedOf } from './lez.js';
const [url, phrase, hash] = process.argv.slice(1);
const seq = new lez.Sequencer(url), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const recipient = lez.deriveNode(seedOf(phrase), [1]);
let receipt = null;
for (let i = 0; i < 60 && !receipt; i++) { receipt = await seq.receipt(hash); if (!receipt) await sleep(1000); }
const t = await seq.transaction(hash);
const n = t ? Number(t[1]) : null;
const block = n === null ? null : lez.decodeBlock(await seq.block(n));
console.log(JSON.stringify({
  receipt: receipt && JSON.parse(JSON.stringify(receipt, (_, v) => typeof v === 'bigint' ? v.toString() : v)),
  block: n, hashOk: !!(block && block.hashOk), inBlock: !!(block && block.transactions.some((d) => d.hash === hash)),
  outcome: block ? lez.outcomeIn(block, hash) : null,
  recipientBalance: String((await seq.balance(recipient.accountId)) ?? 0),
}));
"""


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


EXPECTED_JS = r"""
import * as lez from './lez040.js';
import { seedOf } from './lez.js';
import { readFileSync } from 'node:fs';
const phrase = process.argv[1], decimals = JSON.parse(readFileSync('./config.json', 'utf8')).token.decimals;
const payer = lez.deriveNode(seedOf(phrase), [0]), recipient = lez.deriveNode(seedOf(phrase), [1]);
const payerKey = lez.hex(lez.initialKey(payer.secret)), recipientKey = lez.hex(lez.initialKey(recipient.secret));
console.log(JSON.stringify({
  payer: lez.idToString(payer.accountId), payerKey,
  recipient: lez.idToString(recipient.accountId), recipientKey,
  payerCode: `lez:${lez.idToString(payer.accountId)}?pk=${payerKey}`,
  recipientCode: `lez:${lez.idToString(recipient.accountId)}?pk=${recipientKey}`,
  amount: lez.parseUnits('2.5', decimals).toString(), decimals,
}));
"""


VERIFY_JS = r"""
import * as lez from './lez040.js';
import { seedOf } from './lez.js';
const [phrase, wire, loggedHash, expectedAmount] = process.argv.slice(1);
const out = { public: false, hash: false, nonce: false, authorities: false, initial: false, signature: false, admission: false, amount: false };
try {
  const payer = lez.deriveNode(seedOf(phrase), [0]), recipient = lez.deriveNode(seedOf(phrase), [1]);
  const decoded = lez.decodeWire(wire), tx = decoded.tx, transfer = lez.nativeTransferOf(tx);
  out.hash = decoded.hash === loggedHash;
  out.public = decoded.kind === 'public' && transfer !== null && tx.entries.length === 1 && out.hash;
  out.decodedHash = decoded.hash;
  out.nonce = tx.nonces.length === 1 && tx.nonces[0][1] === 0n && lez.equalBytes(tx.nonces[0][0], payer.accountId);
  // LEZ's native transfer: exactly the payer's and the recipient's native-token actors, the payer's a signer and the
  // recipient's not, and one witness (the payer's).
  const same = (a, b) => lez.equalBytes(a.account, b.account) && lez.equalBytes(a.program, b.program);
  const declared = (id, authority) => tx.actors.some((a) => same(a.actor, lez.nativeActor(id)) && a.authority === authority);
  out.authorities = tx.actors.length === 2 && declared(payer.accountId, 'signer') && declared(recipient.accountId, 'none')
    && tx.entries.length === 1;
  const auth = tx.entries[0].auth_data, signing = lez.signingKey(payer.secret, 0n);
  out.initial = auth.length === 129 && lez.equalBytes(auth.subarray(0, 33), lez.initialKey(payer.secret))
    && lez.equalBytes(tx.entries[0].next, lez.keyState(payer.secret, 1n));
  const keyed = lez.messageWithKeys(tx.messageBytes, tx.entries.map((entry) => entry.next), 'public');
  out.signature = auth.length === 129 && lez.equalBytes(auth.subarray(97), signing.pk)
    && lez.verify(auth.subarray(33, 97), keyed, signing.pk);
  out.admission = tx.evidence.length === 1 && !!tx.evidence[0].key
    && lez.equalBytes(tx.evidence[0].key, lez.initialKey(recipient.secret))
    && lez.equalBytes(lez.accountIdForInitialKey(tx.evidence[0].key), recipient.accountId);
  out.amount = transfer !== null && transfer.amount === BigInt(expectedAmount)
    && lez.equalBytes(transfer.from, payer.accountId) && lez.equalBytes(transfer.to, recipient.accountId);
} catch (error) {
  out.error = String(error && error.message || error);
}
console.log(JSON.stringify(out));
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--sequencer", help="a live LEZ v0.4.0 sequencer on loopback instead of the stub")
    args = parser.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    rec = Record(out)
    live = loopback_url(args.sequencer) if args.sequencer else None
    phrase = LIVE_PHRASE if live else PHRASE
    extra = {"phrase": ("BIP-39 `legal winner` public test vector" if live else "BIP-39 all-abandon public test vector"),
             "amount": "2.5", "mode": "live sequencer" if live else "stub"}
    processes, streams, context, profile, recorder = [], [], None, None, None
    interrupted = None
    try:
        rpc_port, web_port = free_port(), free_port()
        while web_port == rpc_port:
            web_port = free_port()
        wire_log = os.path.join(out, "wires.jsonl")
        open(wire_log, "w", encoding="utf-8").close()
        servers = [("web", [sys.executable, "-I", os.path.join(HERE, "pwa_serve.py"), "--host", "127.0.0.1",
                            "--port", str(web_port), "--upstream", f"http://127.0.0.1:{rpc_port}"])]
        if live:
            Recorder.upstream, Recorder.wire_log, Recorder.methods = live, wire_log, []
            recorder = http.server.ThreadingHTTPServer(("127.0.0.1", rpc_port), Recorder)
            threading.Thread(target=recorder.serve_forever, daemon=True).start()
        else:
            servers.insert(0, ("stub", [sys.executable, "-I", os.path.join(HERE, "v040_stub.py"),
                                        "--port", str(rpc_port), "--log", wire_log]))
        for name, command in servers:
            stream = open(os.path.join(out, name + ".log"), "w", encoding="utf-8")
            streams.append(stream)
            processes.append(launch(command, stream))
        await_servers(rpc_port, web_port, processes)
        base = f"http://127.0.0.1:{web_port}"
        extra.update({"base": base, "rpc": f"http://127.0.0.1:{rpc_port}/rpc", "wire_log": wire_log})
        if live:
            extra["sequencer"] = live
            funded = json.loads(node(FUND_JS, live, phrase, PUBLISHED_SECRET, str(FUNDING)))
            extra["funding"] = funded
            rec.check("live: the payer /0 is paid 10 LGO by LEZ's published local test account (receipt success)",
                      funded["success"] and int(funded["after"]) - int(funded["before"]) == FUNDING,
                      f"{funded['hash'][:16]}…, {funded['before']} -> {funded['after']}")
        expected = json.loads(node(EXPECTED_JS, phrase))
        extra["expected"] = expected

        errors, foreign = [], []
        browser_tmp, physical_tmp = browser_tempdir(out)
        os.environ["TMPDIR"] = browser_tmp  # inherited by Playwright's driver and all Chromium processes
        tempfile.tempdir = None
        # Not the /proc/PID/fd path itself: a process id of the machine that ran it (review, round 1).
        extra["browser_tmp"] = {"path": "TMPDIR" if browser_tmp == physical_tmp else "/proc/<pid>/fd/<n>",
                                "physical": physical_tmp}
        profile = tempfile.mkdtemp(prefix="v040-", dir=browser_tmp)
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                profile, headless=True, base_url=base,
                viewport={"width": 412, "height": 915}, device_scale_factor=2.625,
                is_mobile=True, has_touch=True, env={**os.environ, "HOME": browser_tmp})
            page = context.pages[0] if context.pages else context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: foreign.append(request.url)
                    if not (request.url == base or request.url.startswith(base + "/") or request.url.startswith("data:")) else None)
            page.goto("/wallet/")
            page.wait_for_selector("#v-welcome", state="visible", timeout=30000)
            page.click("#go-import")
            page.fill("#import-phrase", phrase)
            page.fill("#import-pass", PASSPHRASE)
            page.click("#import-go")
            page.wait_for_selector("#v-main", state="visible", timeout=30000)
            wait_js(page, "document.getElementById('home-nonce').textContent === '0'", 30000)

            page.goto("/wallet/#settings")
            wait_js(page, """(() => { const rows = [...document.querySelectorAll('#net-info dt')];
              return rows.some((dt) => dt.textContent === 'LEZ version' && dt.nextElementSibling.textContent.includes('v0.4.0')); })()""", 30000)
            version = page.evaluate("""(() => { const dt = [...document.querySelectorAll('#net-info dt')]
              .find((row) => row.textContent === 'LEZ version'); return dt ? dt.nextElementSibling.textContent : ''; })()""")
            rec.check("Settings reports LEZ v0.4.0", version == "v0.4.0", version)

            page.goto("/wallet/#receive")
            page.wait_for_selector("#recv-qr svg", state="visible", timeout=15000)
            admission = page.text_content("#recv-pk")
            own_code = page.text_content("#recv-code")
            rec.check("receive admission key is 66 hex digits starting 00", bool(re.fullmatch(r"00[0-9a-f]{64}", admission)), admission)
            rec.check("receive code equals Node's lez040.js account /0 derivation", own_code == expected["payerCode"], own_code)

            page.goto("/wallet/#send")
            page.fill("#send-to", expected["recipientCode"])
            page.fill("#send-amount", "2.5")
            page.click("#send-review")
            page.wait_for_selector("#send-confirm", state="visible", timeout=30000)
            page.click("#send-go")
            wait_js(page, "document.getElementById('send-result').textContent.includes('applied')", 60000)
            outcome = page.text_content("#send-result")
            extra["outcome"] = outcome

            with open(wire_log, encoding="utf-8") as f:
                wires = [json.loads(line) for line in f if line.strip()]
            if len(wires) != 1:
                raise AssertionError(f"the stub recorded {len(wires)} wires, expected one")
            logged = wires[0]
            extra["transaction_hash"] = logged.get("hash")
            verified = json.loads(node(VERIFY_JS, phrase, logged["wire"], logged.get("hash", ""), expected["amount"]))
            extra["wire_verification"] = verified
            rec.check("recorded wire decodes as the named v0.4.0 public native transfer", verified["public"], verified.get("error", verified.get("decodedHash", "")))
            rec.check("wire payer nonce is 0", verified["nonce"])
            rec.check("actors: the payer's and recipient's native-token actors, the payer alone signing, one witness", verified["authorities"])
            rec.check("nonce-0 witness carries the payer initial key and rotates its key", verified["initial"])
            rec.check("witness signature verifies over messageWithKeys with the nonce-0 key", verified["signature"])
            rec.check("recipient initial key state is the admission evidence", verified["admission"])
            rec.check("wire amount is 2.5 times 10^config.token.decimals", verified["amount"], expected["amount"] + " atomic units")
            rec.check("page reports the transaction outcome as applied", "applied" in outcome and "msg ok" in page.get_attribute("#send-result", "class"), outcome)
            if live:
                after = json.loads(node(AFTER_JS, live, phrase, logged.get("hash", "")))
                extra["sequencer_after"] = after
                receipt = after.get("receipt") or {}
                rec.check("live: the sequencer's receipt for the page's transaction says success", receipt.get("success") is True,
                          json.dumps(receipt.get("fee")))
                rec.check("live: the sequencer's block holding it decodes, its hash recomputed, the transfer applied",
                          after["hashOk"] and after["inBlock"] and after["outcome"] == "applied", f"block {after['block']}")
                rec.check("live: the recipient /1 holds the 2.5 LGO the page sent", after["recipientBalance"] == expected["amount"],
                          after["recipientBalance"])

            page.click("#lock")
            page.wait_for_selector("#v-unlock", state="visible", timeout=15000)
            page.fill("#unlock-pass", PASSPHRASE)
            page.click("#unlock-go")
            page.wait_for_selector("#v-main", state="visible", timeout=30000)
            page.goto("/wallet/#receive")
            page.wait_for_selector("#recv-qr svg", state="visible", timeout=15000)
            unlocked_code = page.text_content("#recv-code")
            rec.check("lock and passphrase unlock preserve the receive code", unlocked_code == own_code, unlocked_code)
            rec.check("no page script errors or non-origin requests", not errors and not foreign,
                      " | ".join(errors + foreign))
            context.close()
            context = None
    except Exception as error:  # save all checks already made before an interrupted/failed UI step
        interrupted = error
        extra["interrupted"] = f"{type(error).__name__}: {error}"
        rec.check("browser test ran to completion", False, extra["interrupted"])
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        for process in reversed(processes):
            stop(process)
        if recorder is not None:
            recorder.shutdown()
            extra["rpc_methods"] = sorted(set(m for m in Recorder.methods if m))
        for stream in streams:
            stream.close()
        if profile:
            shutil.rmtree(profile, ignore_errors=True)
    ok = rec.save(extra)
    sys.exit(0 if ok and interrupted is None else 1)


if __name__ == "__main__":
    main()
