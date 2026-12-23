#!/usr/bin/env python3
"""view.py PORT NODE_VIEW LEZ_HEAD --node URL --lez URL --bridge HEX --first BLOCK [--pending-from BLOCK] [--log FILE]: the public
testnet as it stood at one moment.

Read only, on 127.0.0.1:PORT. The collector and the relayer of run.sh look at two public chains through it, so that they see
what the first return trip's operator saw (e2e/runs/testnet041-return-1), not what has happened since:

  /node/...   the Logos Blockchain node's HTTP API. /chain/fork, /cryptarchia/info, /time/info and /channel/<id> are the
              answers kept that day (NODE_VIEW, a proofs/*/node-view.json of that run: the node's tip, its last irreversible
              block, the channel's configuration);
              /cryptarchia/blocks_range goes to --node, a synced node of ours, for slots up to that tip.
  /lez        the LEZ zone's JSON-RPC: getLastBlockId is LEZ_HEAD; getBlockRange goes to --lez (LEZ's public RPC), at
              most two requests a second, refused above LEZ_HEAD. No other method is answered. A block's last byte is its
              status, which no hash covers. That day the RPC served the blocks from --pending-from on as pending (0); they
              have become final (2) since, and are served here with the 0 they had.
  /devnet     what `ferrata-relayer --lez-devnet` asks a zone: zone.applied, the bridge program's calls in the blocks
              from --first up to LEZ_HEAD, decoded from the bytes --lez served (scripts/verifylib/lez040.py).
              A send is refused.

Every request is a line of --log: what was asked, where the answer came from.
"""
import base64
import json
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from verifylib import lez040  # noqa: E402

args = sys.argv[1:]
if len(args) < 3:
    sys.exit(__doc__)
opt = {k: args[args.index(k) + 1] for k in ("--node", "--lez", "--bridge", "--log", "--first", "--pending-from") if k in args}
PORT, VIEW, HEAD = int(args[0]), json.loads(Path(args[1]).read_text()), int(args[2])
NODE, LEZ = opt["--node"].rstrip("/"), opt["--lez"]
BRIDGE = bytes.fromhex(opt["--bridge"].removeprefix("0x"))
FIRST = int(opt["--first"])
PENDING = int(opt.get("--pending-from", HEAD + 1))
KEPT = {"/chain/fork": {"fork_digest": VIEW["forkDigest"]}, "/cryptarchia/info": VIEW["cryptarchiaInfo"], "/time/info": VIEW["timeInfo"]}
TIP = VIEW["cryptarchiaInfo"]["cryptarchia_info"]["slot"]
lock, paced, last = threading.Lock(), threading.Lock(), [0.0]
blocks, decoded = {}, []


def note(what):
    line = f"{time.strftime('%H:%M:%SZ', time.gmtime())} {what}"
    with lock:
        with open(opt.get("--log", "/dev/stderr"), "a") as f:
            f.write(line + "\n")


def public(url, body=None, timeout=180):
    """One request to a public service or our node: no detail of ours in it (urllib's own User-Agent replaced)."""
    req = urllib.request.Request(url, data=body, headers={"content-type": "application/json", "user-agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def lez_range(a, b):
    """Blocks a..=b as base64, from memory or from the public RPC."""
    if any(i not in blocks for i in range(a, b + 1)):
        with paced:
            time.sleep(max(0.0, last[0] + 0.5 - time.time()))
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getBlockRange", "params": [a, b]}).encode()
            try:
                reply = json.loads(public(LEZ, body))
            finally:
                last[0] = time.time()
        if not isinstance(reply.get("result"), list):
            note(f"lez getBlockRange {a}..{b}: refused by the public RPC: {str(reply.get('error'))[:160]}")
            return reply
        for k, x in enumerate(reply["result"]):
            raw = base64.b64decode(x)
            blocks[a + k] = base64.b64encode(raw[:-1] + b"\0").decode() if a + k >= PENDING else x
        note(f"lez getBlockRange {a}..{b}: {len(reply['result'])} blocks from the public RPC")
    else:
        note(f"lez getBlockRange {a}..{b}: from memory")
    return {"jsonrpc": "2.0", "id": 1, "result": [blocks.get(i) for i in range(a, b + 1)]}


def applied():
    """The bridge program's calls in blocks FIRST..=HEAD: public ones, and what private transactions deliver in the clear."""
    step, a = 64, FIRST
    while a <= HEAD:
        b = min(a + step - 1, HEAD)
        got = lez_range(a, b)
        if "result" not in got:
            if step == 1:
                raise RuntimeError(f"block {a}: {got.get('error')}")
            step //= 2
            continue
        a = b + 1
    done, refused, touched = [], [], set()
    hx = lambda x: "0x" + x.hex()
    prev = None
    for i in range(FIRST, HEAD + 1):
        b = lez040.decode_block(base64.b64decode(blocks[i]))
        h = b["header"]
        if h["block_id"] != i or not b["hash_ok"] or (prev is not None and h["prev_block_hash"] != prev):
            raise RuntimeError(f"block {i}: not what its hash or its parent says")
        prev = h["hash"]
        for n, tx in enumerate(b["transactions"]):
            ok = lez040.outcome(b, n) != "reverted"
            calls = [tx["root"]] if tx["root"] else []
            if tx["kind"] == "PrivacyPreserving":
                calls += [s["delivery"]["envelope"] for s in tx["execution"]["boundary"] if s["kind"] == "PrivateToPublic"]
                if ok:
                    touched |= {x["account_id"] for x in tx["public_context"]["actors"]}
            for c in calls:
                if c["to"]["program_account_id"] == BRIDGE:
                    (done if ok else refused).append(
                        {"account": hx(c["to"]["account_id"]), "program": hx(BRIDGE), "message": hx(c["message"]), "block": i})
    return {"applied": done, "refused": refused, "touched": sorted(hx(t) for t in touched)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, code=200):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.removeprefix("/node")
        if path in KEPT:
            note(f"node {path}: kept that day")
            return self.reply(KEPT[path])
        if path.startswith("/channel/"):
            note(f"node {path[:20]}: kept that day")
            return self.reply(VIEW["channel"])
        if path.startswith("/cryptarchia/blocks_range?"):
            q = dict(p.split("=", 1) for p in path.split("?", 1)[1].split("&"))
            if int(q["slot_to"]) > TIP:
                note(f"node blocks_range {q['slot_from']}..{q['slot_to']}: refused, above that day's tip {TIP}")
                return self.reply({"error": f"above the tip {TIP}"}, 400)
            try:
                body = public(NODE + path, timeout=600)
            except OSError as e:
                note(f"node blocks_range {q['slot_from']}..{q['slot_to']}: our node: {e}")
                return self.reply({"error": str(e)}, 502)
            note(f"node blocks_range {q['slot_from']}..{q['slot_to']}: {len(body)} bytes from our node")
            return self.reply(body)
        return self.reply({"error": "not served"}, 404)

    def do_POST(self):
        r = json.loads(self.rfile.read(int(self.headers.get("content-length", "0"))))
        m, p = r.get("method"), r.get("params")
        try:
            if self.path == "/lez":
                if m == "getLastBlockId":
                    note(f"lez getLastBlockId: {HEAD}")
                    return self.reply({"jsonrpc": "2.0", "id": r.get("id"), "result": HEAD})
                if m == "getBlockRange" and p[1] <= HEAD:
                    return self.reply({**lez_range(int(p[0]), int(p[1])), "id": r.get("id")})
            if self.path == "/devnet" and m == "zone.applied" and bytes.fromhex(p["program"].removeprefix("0x")) == BRIDGE:
                if not decoded:
                    decoded.append(applied())
                got = decoded[0]
                note(f"devnet zone.applied: {len(got['applied'])} calls of the bridge, {len(got['refused'])} refused, blocks {FIRST}..{HEAD}")
                return self.reply({"ok": True, "result": got})
        except Exception as e:  # the caller reads why
            note(f"{self.path} {m}: {e}")
            return self.reply({"ok": False, "error": str(e), "jsonrpc": "2.0", "id": r.get("id")})
        note(f"{self.path} {m} {json.dumps(p)[:120]}: refused")
        return self.reply({"ok": False, "error": f"{m}: not answered here (read only)"} if self.path == "/devnet"
                          else {"jsonrpc": "2.0", "id": r.get("id"), "error": {"code": -32601, "message": "read only"}})


if __name__ == "__main__":
    note(f"start 127.0.0.1:{PORT}: node tip slot {TIP}, LEZ blocks {FIRST}..{HEAD}, pending from {PENDING}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
