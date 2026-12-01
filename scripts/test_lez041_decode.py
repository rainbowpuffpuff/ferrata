#!/usr/bin/env python3
"""scripts/verifylib/lez041.py (LEZ v0.4.1: v0.4.0's layouts, the getZoneId read, the version probe) against the
vectors LEZ v0.4.0's own crates made (deploy/testnet/web/wallet/test/fixtures/lez-v040-vectors.json: v0.4.1 keeps
v0.4.0's layouts, so the same bytes must decode identically through the v0.4.1 codec), LEZ v0.4.1's own vectors
(deploy/testnet/web/wallet/test/fixtures/lez-v041-vectors.json, the generator's `--features lez-041` mode: the same
shapes with every signature bound to the zone [0x41; 32] each vector names in `zone`, LEZ #1168), vectors built here
from upstream's borsh layouts (the getZoneId replies, lez/sequencer/service/protocol/src/lib.rs's ZoneId), its
read-only client, and a loopback stand-in for the probe. Nothing leaves 127.0.0.1.

    python3 -I scripts/test_lez041_decode.py
"""
from __future__ import annotations

import http.server
import json
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import lez, lez040, lez041  # noqa: E402

VECTORS = json.loads((ROOT / "deploy/testnet/web/wallet/test/fixtures/lez-v040-vectors.json").read_text())
# LEZ v0.4.1's own vectors (deploy/testnet/web/lez040-vectors --features lez-041): every value LEZ v0.4.1's crates
# computed, each vector signed for the zone [0x41; 32] it names in `zone` (LEZ #1168).
V041 = json.loads((ROOT / "deploy/testnet/web/wallet/test/fixtures/lez-v041-vectors.json").read_text())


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


class LezsOwnV041Vectors(unittest.TestCase):
    """LEZ v0.4.1's own vectors (not v0.4.0's, whose shapes v0.4.1 keeps): the v0.4.1 decoder must return exactly
    the values LEZ v0.4.1's crates recorded — hashes, raw encodings, the zone-bound witness auth_data, parts and
    receipts — for transactions signed for a non-zero zone."""

    def test_the_fixture_names_its_zone(self):
        self.assertEqual(V041["lez"]["tag"], "v0.4.1")
        self.assertEqual(V041["lez"]["commit"], "347821138")
        self.assertEqual(V041["lez"]["zone"], "41" * 32)
        for group in ("public", "private"):
            for v in V041[group]:
                self.assertEqual(v["zone"], "41" * 32, v.get("name", group))
                self.assertEqual(len(h(v["zone"])), 32)

    def test_public_transactions(self):
        for v in V041["public"]:
            tx = lez041.decode_transaction(h(v["lee_transaction"]))
            self.assertEqual(tx["hash"].hex(), v["tx_hash"], v["name"])
            self.assertEqual(v["tx_hash"], v["wire_hash"], v["name"])
            self.assertEqual(tx["raw"].hex(), v["lee_transaction"], v["name"])  # the tag byte and the transaction
            self.assertEqual(tx["size"], len(h(v["tx"])), v["name"])
            self.assertEqual([s.hex() for s in tx["signers"]], v["signer_ids"], v["name"])
            # The witness: LEZ v0.4.1's own zone-bound auth_data (a nonce-0 entry carries the initial key first).
            self.assertEqual(tx["entries"], [{"auth_data": h(e["auth_data"]), "next": h(e["next"])}
                                            for e in v["witness_entries"]], v["name"])
            for entry, signer in zip(tx["entries"], v["signers"]):
                self.assertEqual(len(entry["auth_data"]), 129 if int(signer["nonce"]) == 0 else 96, v["name"])
            # The parts the generator recorded against the decoded message (lez040 names an authority as Rust does,
            # capitalized; the fixture writes it lowercase).
            parts = v["parts"]
            self.assertEqual([[a["account_id"].hex(), a["authority"]] for a in tx["public_context"]["actors"]],
                             [[a["actor"]["account"], a["authority"].capitalize()] for a in parts["actors"]], v["name"])
            self.assertEqual([[n["account"].hex(), n["nonce"]] for n in tx["nonces"]],
                             [[account, int(nonce)] for account, nonce in parts["nonces"]], v["name"])
            self.assertEqual(tx["fee"], {"payer": h(parts["fee"]["payer"]), "gas_limit": int(parts["fee"]["gas_limit"]),
                                          "tip": int(parts["fee"]["tip"]), "max_fee": int(parts["fee"]["max_fee"])}
                             if parts["fee"] else None, v["name"])
            self.assertEqual(tx["root"]["to"]["account_id"].hex(), parts["to"]["account"], v["name"])
            self.assertEqual(tx["root"]["message"], h(parts["data"]), v["name"])

    def test_the_private_transaction(self):
        for v in V041["private"]:
            tx = lez041.decode_transaction(h(v["lee_transaction"]))
            self.assertEqual(tx["hash"].hex(), v["tx_hash"], v["name"])
            self.assertEqual(v["tx_hash"], v["wire_hash"], v["name"])
            self.assertEqual(tx["raw"].hex(), v["lee_transaction"], v["name"])
            self.assertEqual(len(tx["proof"]), 40, "the placeholder proof")
            # The generator records the private vector's next keys only, not its witness entries.
            self.assertEqual([e["next"].hex() for e in tx["entries"]], v["next_keys"], v["name"])

    def test_blocks(self):
        compared = 0   # the receipts held to LEZ's across the blocks: at least one
        for b in V041["blocks"]:
            d = lez041.decode_block(h(b["borsh"]))
            self.assertTrue(d["hash_ok"], b["name"])
            self.assertEqual(d["header"]["hash"].hex(), b["hash"], b["name"])
            self.assertEqual(d["computed_hash"].hex(), b.get("computed_hash", b["hash"]), b["name"])
            self.assertEqual([t["hash"].hex() for t in d["transactions"]], b.get("tx_hashes", []), b["name"])
            self.assertEqual(d["reverted"], b.get("reverted", []), b["name"])
            self.assertLessEqual(len(d["receipts"]), len(V041["receipts"]), b["name"])   # zip below drops nothing
            compared += len(d["receipts"])
            for receipt, want in zip(d["receipts"], V041["receipts"]):
                w = json.loads(want["json"])
                self.assertEqual(receipt, {"success": w["success"], "gas_exec": w["fee"]["gas_exec"],
                                          "gas_stor": w["fee"]["gas_stor"], "fee_base": w["fee"]["fee_base"],
                                          "tip": w["fee"]["tip"], "refund": w["fee"]["refund"]}, b["name"])
            # Each public transaction in the block is one of the vectors above, witness and all.
            for t in d["transactions"]:
                if t["kind"] != "Public":
                    continue
                v = next((x for x in V041["public"] if x["tx_hash"] == t["hash"].hex()), None)
                self.assertIsNotNone(v, f'{b["name"]}: {t["hash"].hex()} is one of the fixture\'s public vectors')
                self.assertEqual(t["entries"], [{"auth_data": h(e["auth_data"]), "next": h(e["next"])}
                                                for e in v["witness_entries"]], b["name"])
        self.assertGreater(compared, 0, "no block's receipts were compared")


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

    def test_zone_id_of_a_sequencer_not_online_yet(self):
        # -31902: classify_zone counts it as v0.4.1's, but there is no zone yet: zone_id says so (an RpcError, which
        # lez-read reports), not a TypeError from bytes.fromhex(None).
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                body = json.dumps({"jsonrpc": "2.0", "id": 1,
                                   "error": {"code": -31902, "message": "not online yet"}}).encode()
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
            with self.assertRaisesRegex(lez041.RpcError, "not online yet"):
                lez041.zone_id(f"http://127.0.0.1:{srv.server_address[1]}/rpc")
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
                answer = answers.pop(0)
                if answer == "sleep":  # no answer within the client's timeout
                    time.sleep(1.5)
                    return
                if answer == "truncate":  # headers claim more body than the server sends, then it closes
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", "100")
                    self.end_headers()
                    self.wfile.write(b"0123456789")
                    return
                status, body = answer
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

    def test_an_unreadable_zone_leaves_v040s_layouts(self):
        # A getZoneId answer naming no version (here a gateway's error page) keeps v0.4.0, whose layouts v0.4.1 keeps:
        # a v0.4.0 network behind such a gateway is read as before (not downgraded to rc3's decoder).
        self.answers.append(self.status_ok())
        self.answers.append((502, b"<html>bad gateway</html>"))
        self.assertEqual(lez041.probe(self.url), "v0.4.0")
        # classify_zone itself (and so zone_id) still refuses such an answer.
        with self.assertRaises(lez.RpcError):
            lez041.classify_zone(502, b"<html>bad gateway</html>")

    def test_a_zone_read_that_times_out_leaves_v040s_layouts(self):
        # The status names v0.4.0's generation; the second read never answers in time (a socket timeout, an OSError):
        # v0.4.0's layouts stay, not rc3's decoder (lez-read's fallback for a probe that fails outright).
        self.answers.append(self.status_ok())
        self.answers.append("sleep")
        self.assertEqual(lez041.probe(self.url, timeout=0.5), "v0.4.0")
        self.assertEqual(self.requests, ["getSequencerStatus", "getZoneId"])

    def test_a_zone_read_whose_http_framing_breaks_leaves_v040s_layouts(self):
        # A truncated body raises http.client.IncompleteRead, which is neither an OSError nor an RpcError: it
        # escaped the probe before (a traceback in lez-read, not v0.4.0's layouts).
        self.answers.append(self.status_ok())
        self.answers.append("truncate")
        self.assertEqual(lez041.probe(self.url, timeout=5), "v0.4.0")
        self.assertEqual(self.requests, ["getSequencerStatus", "getZoneId"])

    def test_a_status_read_whose_http_framing_breaks_falls_back_to_rc3(self):
        # lez-read's probe fallback (a failed probe decodes as rc3, unsure) must also catch a broken HTTP framing
        # of the first read, not only an OSError: a truncated getSequencerStatus body crashed lez-read before.
        import contextlib, importlib.util, io
        self.answers.append("truncate")
        spec = importlib.util.spec_from_file_location("lez_read_041_probe", ROOT / "scripts/lez-read.py")
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stderr(io.StringIO()):
            spec.loader.exec_module(mod)
            r = mod.Reader(self.url[: -len("/rpc")], 512)  # lez_version "auto": the probe runs
        self.assertEqual(r.lez_version, "v0.4.0-rc3")
        self.assertFalse(r.sure)
        self.assertEqual(self.requests, ["getSequencerStatus"])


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


class LezRead(unittest.TestCase):
    """scripts/lez-read.py's own v0.4.1 wiring: the forced version's codec and program table, the probe that names
    v0.4.1, and the zone each block's output names on v0.4.1 (v0.4.0's output keeps no `zone` key, as before)."""

    @classmethod
    def setUpClass(cls):
        import base64
        import importlib.util
        spec = importlib.util.spec_from_file_location("lez_read_041", ROOT / "scripts/lez-read.py")
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)
        cls.zone = "5e" * 32
        cls.block_b64 = base64.b64encode(bytes.fromhex(VECTORS["blocks"][0]["borsh"])).decode()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                # lez-read also reads the network's /programs.json (a page asset, not the RPC); none here.
                body = b'{"programs": {}}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if req["method"] == "getSequencerStatus":
                    body = {"jsonrpc": "2.0", "id": 1,
                            "result": {"state": "online", "height": 1, "isOurTurn": True}}
                elif req["method"] == "getZoneId":
                    body = {"jsonrpc": "2.0", "id": 1, "result": cls.zone}
                else:
                    body = {"jsonrpc": "2.0", "id": 1, "result": cls.block_b64}
                body = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_forced_v041_reads_v040_layouts_and_v040s_program_table(self):
        r = self.mod.Reader("http://127.0.0.1:9", 512, "v0.4.1")  # forced: nothing is asked
        self.assertIs(r.codec, lez041)
        self.assertIs(r.codec.decode_block, lez040.decode_block)
        self.assertEqual(sorted(r.builtins.values()), sorted(["native token", "program loader", "system upgrader",
                                                              "clock", "fee", "bridge", "sequencer stake", "signature"]))
        self.assertTrue(r.decode("decode_block", bytes.fromhex(VECTORS["blocks"][0]["borsh"]))["hash_ok"])

    def test_the_probe_names_v041_and_each_block_names_its_zone(self):
        r = self.mod.Reader(self.url, 512, "auto")
        self.assertEqual((r.lez_version, r.sure), ("v0.4.1", True))
        out = r.block(0)
        self.assertTrue(out["hash_ok"])
        self.assertEqual(out["zone"], self.zone, "a v0.4.1 block's output names the zone getZoneId read")
        # v0.4.0's output keeps exactly its shape (no `zone` key) against the same answers.
        r040 = self.mod.Reader(self.url, 512, "v0.4.0")
        self.assertNotIn("zone", r040.block(0))


if __name__ == "__main__":
    unittest.main(verbosity=1)
