#!/usr/bin/env python3
"""lez-proxy.py PORT [--pace-ms 1000] [--upstream URL] [--log FILE]

A read-through cache in front of the public LEZ testnet's JSON-RPC, on 127.0.0.1:PORT only, for `ferrata release`
(the CLI scans the zone's whole history from block 1 on every call: about 27,000 blocks, some 300 MB; 18 releases
would ask the shared RPC for that 36 times). Read only: it never signs or sends a transaction, and refuses the methods
that send one (sendTransaction and the like).

getBlockRange [s, e]: the longest prefix s..k whose blocks are Bedrock-Finalized (status byte 2) in a local cache is
served from it; the rest, k+1..e, is asked upstream once and its Finalized blocks are cached. A Finalized block's bytes
never change, so the answer is the one upstream would give. Caches read (never written): tmp/verify/cache-pub,
tmp/rivals/cache-early (other lanes'); written: tmp/return2/lez-cache (mine), NNNNNN/ID.b64. Every other method is
passed upstream unchanged. Upstream calls are serialised and at least --pace-ms apart (the shared RPC's limit for this
lane). One log line per request: method, range, blocks from the cache, blocks from upstream, upstream ms.
"""
import base64, json, os, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

W = "$W"
READ = [f"{W}/tmp/verify/cache-pub/lez-blocks", f"{W}/tmp/rivals/cache-early/lez-blocks"]
MINE = f"{W}/tmp/return2/lez-cache"
args = sys.argv[1:]
if not args:
    sys.exit(__doc__)
PORT = int(args[0])
opt = lambda k, d: args[args.index(k) + 1] if k in args else d
PACE = int(opt("--pace-ms", "1000")) / 1000.0
UP = opt("--upstream", "https://testnet.lez.logos.co")
LOG = opt("--log", f"{W}/out/return2/run/lez-proxy.log")
SENDING = {"sendTransaction", "submitSystemApproval", "requeueCrossZoneDeadLetter", "send_transaction", "sendRawTransaction", "submitTransaction"}
lock, last = threading.Lock(), [0.0]
logl = threading.Lock()


def log(msg):
    with logl, open(LOG, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n")


def cached(i):
    for base in READ + [MINE]:
        p = f"{base}/{i // 1000:06d}/{i}.b64"
        try:
            s = open(p).read().strip()
        except OSError:
            continue
        try:
            if base64.b64decode(s)[-1] == 2:
                return s
        except Exception:
            continue
    return None


def keep(i, s):
    try:
        if not s or base64.b64decode(s)[-1] != 2:
            return
    except Exception:
        return
    p = f"{MINE}/{i // 1000:06d}/{i}.b64"
    if os.path.exists(p):
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + f".{os.getpid()}.tmp", "w") as f:
        f.write(s)
    os.replace(p + f".{os.getpid()}.tmp", p)


def upstream(body: bytes):
    with lock:
        wait = last[0] + PACE - time.time()
        if wait > 0:
            time.sleep(wait)
        t0 = time.time()
        try:
            req = urllib.request.Request(UP, data=body, headers={"content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                out = r.read()
        finally:
            last[0] = time.time()
        return out, int((time.time() - t0) * 1000)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, data: bytes, code=200):
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length", "0")))
        try:
            req = json.loads(body)
        except Exception:
            return self.reply(b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"parse error"}}', 400)
        if isinstance(req, list):  # a batch: passed upstream as is (none expected)
            out, ms = upstream(body)
            log(f"batch of {len(req)} upstream {ms} ms")
            return self.reply(out)
        method, rid = req.get("method"), req.get("id")
        if method in SENDING:
            log(f"{method} REFUSED (read-only proxy)")
            return self.reply(json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601,
                              "message": "lez-proxy is read only: send transactions to the RPC itself"}}).encode())
        if method == "getBlockRange":
            p = req.get("params")
            try:
                s, e = (int(p[0]), int(p[1])) if isinstance(p, list) else (int(p["start"]), int(p["end"]))
            except Exception:
                s = e = None
            if s is not None and e >= s:
                pre = []
                k = s
                while k <= e:
                    c = cached(k)
                    if c is None:
                        break
                    pre.append(c)
                    k += 1
                if k > e:
                    log(f"getBlockRange {s}..{e}: {len(pre)} cached, 0 upstream")
                    return self.reply(json.dumps({"jsonrpc": "2.0", "id": rid, "result": pre}).encode())
                sub = json.dumps({"jsonrpc": "2.0", "id": rid, "method": "getBlockRange", "params": [k, e]}).encode()
                try:
                    out, ms = upstream(sub)
                    v = json.loads(out)
                except Exception as ex:
                    log(f"getBlockRange {s}..{e}: upstream {k}..{e} failed: {ex}")
                    return self.reply(json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000,
                                      "message": f"lez-proxy upstream: {ex}"}}).encode())
                if "result" not in v or not isinstance(v["result"], list):
                    log(f"getBlockRange {s}..{e}: {len(pre)} cached, upstream {k}..{e} refused ({str(v.get('error'))[:120]}) {ms} ms")
                    v["id"] = rid
                    return self.reply(json.dumps(v).encode())
                for j, b in enumerate(v["result"]):
                    if isinstance(b, str):
                        keep(k + j, b)
                log(f"getBlockRange {s}..{e}: {len(pre)} cached, {len(v['result'])} upstream ({k}..{e}) {ms} ms")
                return self.reply(json.dumps({"jsonrpc": "2.0", "id": rid, "result": pre + v["result"]}).encode())
        out, ms = upstream(body)
        log(f"{method} upstream {ms} ms")
        return self.reply(out)


if __name__ == "__main__":
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    log(f"start on 127.0.0.1:{PORT}, upstream {UP}, pace {PACE} s")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
