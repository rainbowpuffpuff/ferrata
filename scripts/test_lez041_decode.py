#!/usr/bin/env python3
"""scripts/verifylib/lez041.py (LEZ v0.4.1: v0.4.0's layouts, the getZoneId read, the version probe) against the
vectors LEZ v0.4.0's own crates made (deploy/testnet/web/wallet/test/fixtures/lez-v040-vectors.json: v0.4.1 keeps
v0.4.0's layouts, so the same bytes must decode identically through the v0.4.1 codec), vectors built here from
upstream's borsh layouts (the getZoneId replies, lez/sequencer/service/protocol/src/lib.rs's ZoneId), its read-only
client, and a loopback stand-in for the probe. Nothing leaves 127.0.0.1.

    python3 -I scripts/test_lez041_decode.py
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import lez, lez040, lez041  # noqa: E402

VECTORS = json.loads((ROOT / "deploy/testnet/web/wallet/test/fixtures/lez-v040-vectors.json").read_text())


def h(s: str) -> bytes:
    return bytes.fromhex(s)


class LayoutsAreV040s(unittest.TestCase):
    """v0.4.1 changes no byte boundary lez-read decodes: the v0.4.1 codec is v0.4.0's decoder, and the same vectors
    (LEZ v0.4.0's own crates made them) decode identically through it."""

    def test_the_codec_reuses_v040s_decoders(self):
        for name in ("decode_block", "decode_transaction", "outcome", "system_program_id"):
            self.assertIs(getattr(lez041, name), getattr(lez040, name), name)
        self.assertEqual(lez041.SYSTEM_PROGRAMS, lez040.SYSTEM_PROGRAMS)

    def test_blocks_and_transactions_decode_as_on_v040(self):
        for b in VECTORS["blocks"]:
            d = lez041.decode_block(h(b["borsh"]))
            self.assertTrue(d["hash_ok"], b["name"])
            self.assertEqual([t["hash"].hex() for t in d["transactions"]], b.get("tx_hashes", []))
        for group in ("public", "private"):
            for v in VECTORS[group]:
                tx = lez041.decode_transaction(h(v["lee_transaction"]))
                self.assertEqual(tx["hash"].hex(), v["tx_hash"], v.get("name", group))
                if "signer_ids" in v:  # the public transactions name their signers; a private one signs nothing
                    self.assertEqual([s.hex() for s in tx["signers"]], v["signer_ids"])


class ZoneId(unittest.TestCase):
    """getZoneId's replies, as lez/sequencer/service/rpc/src/lib.rs serves them: a ZoneId, `[u8; 32]` serialized by
    serde_with's `Hex` as a lowercase hex string without a prefix (lez/sequencer/service/protocol/src/lib.rs,
    `ids_serialize_as_lowercase_hex`)."""

    def test_classify_zone(self):
        zone = "ab" * 32
        self.assertTrue(lez041.classify_zone(200, json.dumps({"jsonrpc": "2.0", "id": 1, "result": zone}).encode()))
        self.assertTrue(lez041.classify_zone(200, json.dumps({"jsonrpc": "2.0", "id": 1, "result": "00" * 32}).encode()))
        # v0.4.0 does not serve the method: -32601, whatever the HTTP status (a gateway may answer 403).
        self.assertFalse(lez041.classify_zone(
            200, json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "Method not found"}}).encode()))
        self.assertFalse(lez041.classify_zone(
            403, json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "not served"}}).encode()))
        # v0.4.1 reports that its sequencer is not online yet.
        self.assertTrue(lez041.classify_zone(
            200, json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -31902, "message": "x"}}).encode()))
        for status, body in ((502, b"<html>"), (200, b'{"jsonrpc":"2.0","id":1,"error":{"code":-32603}}'),
                             (500, b'{"result":1}'), (200, json.dumps({"result": "0x" + "ab" * 32}).encode()),
                             (200, json.dumps({"result": "ab" * 31}).encode()), (200, b'{"result": null}'),
                             (200, json.dumps({"result": "zz" * 32}).encode())):
            with self.assertRaises(lez.RpcError):
                lez041.classify_zone(status, body)

    def test_zone_id_reads_the_hex(self):
        zone = "cd" * 32

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": zone}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            self.assertEqual(lez041.zone_id(f"http://127.0.0.1:{srv.server_address[1]}/rpc"), h(zone))
        finally:
            srv.shutdown()
            srv.server_close()


class Probe(unittest.TestCase):
    """How a network's LEZ is told apart on the wire: both v0.4.0 and v0.4.1 answer getSequencerStatus; only v0.4.1
    answers getZoneId (v0.4.0 answers -32601). The probe asks one, then the other."""

    def setUp(self):
        answers, requests = [], []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(req["method"])
                status, body = answers.pop(0)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.answers = answers
        self.requests = requests
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/rpc"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def status_ok(self):
        return (200, json.dumps({"jsonrpc": "2.0", "id": 1,
                                 "result": {"state": "online", "height": 1, "isOurTurn": True}}).encode())

    def zone_ok(self):
        return (200, json.dumps({"jsonrpc": "2.0", "id": 1, "result": "ef" * 32}).encode())

    def method_not_found(self):
        return (403, json.dumps({"jsonrpc": "2.0", "id": 1,
                                 "error": {"code": -32601, "message": "method getZoneId is not served"}}).encode())

    def test_a_v041_network_answers_both_reads(self):
        self.answers.append(self.status_ok())
        self.answers.append(self.zone_ok())
        self.assertEqual(lez041.probe(self.url), "v0.4.1")
        self.assertEqual(self.requests, ["getSequencerStatus", "getZoneId"])

    def test_a_v040_network_answers_the_status_but_not_the_zone(self):
        self.answers.append(self.status_ok())
        self.answers.append(self.method_not_found())
        self.assertEqual(lez041.probe(self.url), "v0.4.0")
        self.assertEqual(self.requests, ["getSequencerStatus", "getZoneId"])

    def test_an_rc3_network_is_not_asked_for_its_zone(self):
        self.answers.append((403, json.dumps({"jsonrpc": "2.0", "id": 1,
                                              "error": {"code": -32601, "message": "not served"}}).encode()))
        self.assertEqual(lez041.probe(self.url), "before v0.4.0")
        self.assertEqual(self.requests, ["getSequencerStatus"])

    def test_an_unreadable_zone_is_an_error(self):
        self.answers.append(self.status_ok())
        self.answers.append((502, b"<html>bad gateway</html>"))
        with self.assertRaises(lez.RpcError):
            lez041.probe(self.url)


class Client(unittest.TestCase):
    def test_reads_only(self):
        self.assertEqual(lez041.Rpc041.ALLOWED - lez.Rpc.ALLOWED,
                         {"getSequencerStatus", "getTransactionReceipt", "getZoneId"})
        self.assertFalse([m for m in lez041.Rpc041.ALLOWED if m.startswith(("send", "submit", "requeue"))])
        rpc = lez041.Rpc041("http://127.0.0.1:9/rpc")  # nothing listens; refused before any request
        for m in ("sendTransaction", "submitSystemApproval", "requeueCrossZoneDeadLetter"):
            with self.assertRaises(lez.RpcError):
                rpc.call(m, ["00"])
        self.assertEqual(rpc.requests, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
