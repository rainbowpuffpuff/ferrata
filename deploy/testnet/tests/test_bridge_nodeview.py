#!/usr/bin/env python3
"""The watcher's node view, ferrata-bridge-nodeview, against a stand-in sequencer whose history can change (an
independent review of the monitor, 30 November 2026, M2: a cached final block was never read again, and with no final
block among the 300 searched the cache's top was taken as final, even above the head, so a forged candidate naming an
orphaned tip could pass).

Run: python3 -I deploy/testnet/tests/test_bridge_nodeview.py
The stand-in answers getLastBlockId and getBlock as LEZ's sequencer does (base64 of a block whose header is id, previous
hash, hash, timestamp, and whose last byte is the Bedrock status) and the node's /channel; each block's hash covers its
id, its previous hash and its history's label, so two histories differ from their fork on. Scratch stays in .scratch/.

- A fresh view is every final block from T0; called again on the same chain it reads a few blocks, not the whole tier.
- Final blocks forked under the cache: the view gives the new history's hashes, not the cached ones.
- A head below cached heights (the sequencer restored onto another history, or onto an older snapshot of its own): the
  view ends at the present final block with the present hashes, never above it.
- A finality outage longer than the 300 blocks searched below the head: the view's final height is the newest final
  block (found by bisection), with an empty cache, an older one, and one cached on an orphaned history above it.
- Block T0 with another hash than identity.json's (another history than the configuration's): no view (exit 1).
- A rebuild longer than the call's budget: the cache is saved as far as it got, no view until it is complete.
- Final blocks 300 to 600 below the head (LEZ's public testnet, 22 December 2026): a call with a current cache reads a
  handful of blocks, not the 300 the search used to read; a final tier that went back under the cache ends the view at
  the present final block; FERRATA_NODEVIEW_CHANNEL names the channel read from the node; FERRATA_NODEVIEW_PACE spaces
  the sequencer's requests.
"""
import base64
import hashlib
import http.server
import json
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRIPT = HERE.parent / "host" / "bin" / "ferrata-bridge-nodeview"
SCRATCH = ROOT / ".scratch"
T0 = 10
KEYS = ["ab" * 32]


class Chain:
    """Blocks 1..head of one history at a time: id -> (hash, previous hash, status)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.blocks, self.head, self.calls = {}, 0, 0
        self.times, self.paths = [], []  # when each RPC request came; the node's GET paths

    def grow(self, label, start, end, final_to, base=None):
        """Blocks start..end of history `label` on top of `base` (another Chain's blocks, or these), final up to
        `final_to`; the head becomes `end`."""
        with self.lock:
            src = dict(base.blocks if base is not None else self.blocks)
            prev = src[start - 1][0] if start > 1 else bytes(32)
            blocks = {k: v for k, v in src.items() if k < start}
            for i in range(start, end + 1):
                h = hashlib.sha256(f"{label}:{i}:".encode() + prev).digest()
                blocks[i] = (h, prev, 2 if i <= final_to else 0)
                prev = h
            self.blocks, self.head = blocks, end

    def set_final(self, final_to):
        with self.lock:
            self.blocks = {i: (h, p, 2 if i <= final_to else 0) for i, (h, p, _) in self.blocks.items()}

    def truncate(self, head, final_to):
        with self.lock:
            self.blocks = {i: (h, p, 2 if i <= final_to else 0) for i, (h, p, _) in self.blocks.items() if i <= head}
            self.head = head

    def hash(self, i):
        return "0x" + self.blocks[i][0].hex()

    def encoded(self, i):
        h, p, st = self.blocks[i]
        return base64.b64encode(struct.pack("<Q", i) + p + h + struct.pack("<Q", 1796000000000 + i) + bytes(16)
                                + bytes([st])).decode()


def handler(chain):
    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self, obj):
            body = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            with chain.lock:
                chain.times.append(time.monotonic())
                if q["method"] == "getLastBlockId":
                    return self.reply({"jsonrpc": "2.0", "id": q["id"], "result": chain.head})
                i = q["params"][0]
                chain.calls += 1
                if q["method"] == "getBlock" and 1 <= i <= chain.head:
                    return self.reply({"jsonrpc": "2.0", "id": q["id"], "result": chain.encoded(i)})
            self.reply({"jsonrpc": "2.0", "id": q["id"], "error": {"code": -32000, "message": f"no block {i}"}})

        def do_GET(self):
            with chain.lock:
                chain.paths.append(self.path)
            self.reply({"accredited_keys": KEYS, "posting_timeframe": 900})

        def log_message(self, *args):
            pass

    return Handler


class NodeView(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="test-bridge-nodeview-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)
        self.chain = Chain()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(self.chain))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.identity = self.d / "identity.json"
        self.env = {**os.environ, "FERRATA_RPC": url, "FERRATA_NODE": url, "FERRATA_BRIDGE_IDENTITY": str(self.identity),
                    "FERRATA_NODEVIEW_CACHE": str(self.d / "nodeview-cache.json"), "PYTHONDONTWRITEBYTECODE": "1"}
        self.env.pop("FERRATA_NODEVIEW_BUDGET", None)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def configure(self):
        """identity.json for the present chain's T0, as ferrata-bridge-identity writes it."""
        self.identity.write_text(json.dumps({"tip": {"id": T0, "hash": self.chain.hash(T0)}}))

    def run_view(self, **env):
        r = subprocess.run([sys.executable, "-I", str(SCRIPT)], env={**self.env, **env}, capture_output=True, text=True,
                           timeout=60)
        return r

    def view(self, **env):
        r = self.run_view(**env)
        self.assertEqual(r.returncode, 0, r.stderr)
        v = json.loads(r.stdout)
        self.assertTrue(all(int(k) <= v["finalHeight"] for k in v["finalBlocks"]), "a block above finalHeight")
        return v

    def assert_current(self, v, final_to):
        """The view is the chain's present final tier: T0..final_to, each with the present hash."""
        self.assertEqual(v["finalHeight"], final_to)
        self.assertEqual(v["finalBlocks"], {str(i): self.chain.hash(i) for i in range(T0, final_to + 1)})

    def test_a_fresh_view_and_a_cheap_second_call(self):
        self.chain.grow("a", 1, 120, final_to=100)
        self.configure()
        v = self.view()
        self.assert_current(v, 100)
        self.assertEqual(v["keySets"], [{"fromBlock": 0, "keys": ["0x" + KEYS[0]], "postingTimeframe": 900}])
        self.chain.calls = 0
        self.assert_current(self.view(), 100)
        self.assertLessEqual(self.chain.calls, (120 - 100 + 1) + 2, "a second call reads the search and two blocks")

    def test_forked_final_hashes_are_not_served_from_the_cache(self):
        self.chain.grow("a", 1, 120, final_to=100)
        self.configure()
        self.assert_current(self.view(), 100)
        orphaned = self.chain.hash(80)
        self.chain.grow("b", 61, 130, final_to=110)  # the final tier reorganised from block 61 on
        v = self.view()
        self.assert_current(v, 110)
        self.assertNotEqual(v["finalBlocks"]["80"], orphaned, "a forged candidate naming the orphaned tip would pass")

    def test_a_head_below_cached_heights(self):
        self.chain.grow("a", 1, 120, final_to=100)
        self.configure()
        self.assert_current(self.view(), 100)
        self.chain.grow("c", 51, 70, final_to=60)  # restored onto another history, its head below the cached tier
        self.assert_current(self.view(), 60)
        self.chain.grow("a", 1, 120, final_to=100)
        self.assert_current(self.view(), 100)
        self.chain.truncate(head=70, final_to=60)  # an older snapshot of the same history
        self.assert_current(self.view(), 60)

    def test_a_finality_outage_longer_than_the_search(self):
        # an empty cache
        self.chain.grow("a", 1, 450, final_to=100)  # 350 blocks made since the last final one
        self.configure()
        self.assert_current(self.view(), 100)
        # a cache from before the outage, older than the present final block
        (self.d / "nodeview-cache.json").unlink()
        self.chain.set_final(90)
        self.assert_current(self.view(), 90)
        self.chain.set_final(100)
        self.assert_current(self.view(), 100)
        # a cache made on another history, above the present final block
        self.chain.grow("x", 96, 150, final_to=130)
        self.assert_current(self.view(), 130)
        self.chain.grow("y", 96, 450, final_to=100)
        self.assert_current(self.view(), 100)

    def test_another_history_at_t0_is_no_view(self):
        self.chain.grow("a", 1, 120, final_to=100)
        self.configure()
        self.assert_current(self.view(), 100)
        self.chain.grow("z", 5, 120, final_to=100)  # T0 itself replaced: not the configuration's chain
        r = self.run_view()
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertEqual(r.stdout, "")
        self.assertIn("another history", r.stderr)

    def test_a_rebuild_past_the_budget_saves_its_progress(self):
        self.chain.grow("a", 1, 30, final_to=20)
        self.configure()
        refused = 0
        for _ in range(20 - T0 + 1):
            r = self.run_view(FERRATA_NODEVIEW_BUDGET="0")  # one block per call
            if r.returncode == 0:
                break
            self.assertIn("cached so far", r.stderr)
            self.assertEqual(r.stdout, "")
            refused += 1
        self.assertEqual(refused, 20 - T0, "one block per call, no view until the tier is cached")
        self.assert_current(json.loads(r.stdout), 20)

    def test_a_long_finality_lag_reads_a_handful_of_blocks(self):
        self.chain.grow("a", 1, 1000, final_to=500)  # final blocks 500 below the head, as on LEZ's public testnet
        self.configure()
        self.chain.calls = 0
        self.assert_current(self.view(), 500)
        first = self.chain.calls
        self.assertLessEqual(first, (500 - T0 + 1) + 2 * 10 + 2, "a fresh view: the tier, a search of about 2 log2(1000)")
        self.chain.calls = 0
        self.assert_current(self.view(), 500)
        self.assertLessEqual(self.chain.calls, 4, "nothing new: T0, the cached top and the block above it")
        self.chain.grow("a", 1, 1003, final_to=503)  # three more final blocks, three more made
        self.chain.calls = 0
        self.assert_current(self.view(), 503)
        self.assertLessEqual(self.chain.calls, 2 + 3 + 2 * 3, "T0, the cached top, the three new blocks and a short search")

    def test_a_final_tier_that_went_back_under_the_cache(self):
        self.chain.grow("a", 1, 120, final_to=100)
        self.configure()
        self.assert_current(self.view(), 100)
        self.chain.set_final(90)  # the cached top 100 is no longer final, the head still above it
        self.assert_current(self.view(), 90)
        self.chain.set_final(100)
        self.assert_current(self.view(), 100)

    def test_the_channel_and_the_pace(self):
        self.chain.grow("a", 1, 40, final_to=30)
        self.configure()
        self.view()
        self.assertEqual(self.chain.paths[-1], "/channel/" + "01" * 32, "this zone's channel by default")
        self.chain.times = []
        self.view(FERRATA_NODEVIEW_CHANNEL="0x" + "04" * 32, FERRATA_NODEVIEW_PACE="0.2")
        self.assertEqual(self.chain.paths[-1], "/channel/" + "04" * 32)
        gaps = [b - a for a, b in zip(self.chain.times, self.chain.times[1:])]
        self.assertGreaterEqual(len(gaps), 2)
        self.assertGreaterEqual(min(gaps), 0.19, f"requests closer than the pace: {gaps}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
