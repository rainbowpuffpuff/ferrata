#!/usr/bin/env python3
"""A stand-in Ethereum endpoint in front of the run's anvil fork, for the relayer's root import (run.sh).

anvil's fork mode writes a zero state root into the blocks it mines. So lez/crown/capture-anvil.py rebuilds the captured
block's header with the root of the account proof's trie (keccak of its first node), and the stand-in light client
records that header's hash. The stand-in uses the Gloas layout, so the record binds only the hash, and the relayer reads
the block by that hash to rebuild the header (cli/src/relayer.rs, `ExecutionSummary::BlockHash`). No endpoint serves
that hash: anvil knows the block by its own.

This proxy answers eth_getBlockByHash for that one hash, and eth_getBlockByNumber for that block's number, with anvil's
block as the capture rebuilt it (its stateRoot and hash replaced, nothing else). It also answers eth_getProof at that
block's number with the proof the capture saved (proof_<address>_<n>.json; the storage proofs of the slots asked, in
the order asked) when every slot asked is in it: anvil's fork mode answers eth_getProof from a trie of the accounts it
has loaded so far, so its root moves as later requests load more accounts (run 12: the import's proof no longer led to
the recorded root, and the bridge program refused it with 110, ProofNodeMismatch). It forwards every other request to
anvil, byte for byte, and anvil's answer back. Each request is one JSON line of --log: the method and who answered
(`here` or `anvil`).

  python3 -I chainproxy.py --listen 127.0.0.1:PORT --upstream http://127.0.0.1:ANVIL-PORT --capture DIR --log FILE
"""
import argparse
import http.server
import json
import os
import threading
import time
import urllib.parse
import urllib.request


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--capture", required=True, help="capture-anvil.py's output: block.json and fixture.json")
    ap.add_argument("--log", required=True)
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    up = urllib.parse.urlsplit(a.upstream)
    if up.scheme != "http" or up.hostname not in ("127.0.0.1", "localhost") or "@" in up.netloc:
        raise SystemExit(f"refusing {a.upstream}: a local anvil only")
    fx = json.load(open(os.path.join(a.capture, "fixture.json")))
    block = json.load(open(os.path.join(a.capture, "block.json")))["result"]
    if fx["anvil_block_hash"].lower() != block["hash"].lower():
        raise SystemExit("block.json is not the block fixture.json names")
    served = fx["block_hash"].lower()
    number = int(block["number"], 16)
    # The capture's eth_getProof answers at that block, by address.
    proofs = {}
    for name in sorted(os.listdir(a.capture)):
        if name.startswith("proof_") and name.endswith(f"_{number}.json"):
            r = json.load(open(os.path.join(a.capture, name)))["result"]
            proofs[r["address"].lower()] = r
    lock = threading.Lock()

    def is_captured(method, at):
        # The captured block, by its recorded hash or by its number (the relayer checks that the endpoint's block at
        # that height is the recorded one); a tag such as "latest" is anvil's.
        if method == "eth_getBlockByHash":
            return str(at).lower() == served
        try:
            return int(str(at), 16) == number
        except ValueError:
            return False

    def captured_proof(params):
        # [address, [slots], tag] at the captured block's number, every slot in the capture: the capture's answer.
        if len(params) != 3 or not isinstance(params[1], list):
            return None
        try:
            if int(str(params[2]), 16) != number:
                return None
            r = proofs.get(str(params[0]).lower())
            if r is None:
                return None
            have = {int(e["key"], 16): e for e in r["storageProof"]}
            asked = [int(str(k), 16) for k in params[1]]
        except (ValueError, KeyError, TypeError):
            return None
        if not all(k in have for k in asked):
            return None
        out = dict(r)
        out["storageProof"] = [have[k] for k in asked]
        return out

    def log(method, who):
        with lock, open(a.log, "a") as f:
            f.write(json.dumps({"t": time.strftime("%H:%M:%S", time.gmtime()), "method": method, "by": who}) + "\n")

    def upstream(body):
        req = urllib.request.Request(a.upstream, body, {"content-type": "application/json"})
        return urllib.request.urlopen(req, timeout=120).read()

    def rebuilt(full):
        # The block as the capture rebuilt it: anvil's own fields, with full transactions when asked for.
        b = dict(block)
        if full:
            b = json.loads(upstream(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByHash",
                                                "params": [block["hash"], True]}).encode()))["result"]
        b["stateRoot"], b["hash"] = fx["state_root"], fx["block_hash"]
        return b

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("content-length", 0)))
            try:
                req = json.loads(body)
            except ValueError:
                req = None
            method = req.get("method") if isinstance(req, dict) else None
            params = (req.get("params") or []) if isinstance(req, dict) else []
            proof = captured_proof(params) if method == "eth_getProof" else None
            if method in ("eth_getBlockByHash", "eth_getBlockByNumber") and params and is_captured(method, params[0]):
                full = len(params) > 1 and params[1] is True
                out = json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": rebuilt(full)}).encode()
                log(method, "here")
            elif proof is not None:
                out = json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": proof}).encode()
                log(method, "here")
            else:
                try:
                    out = upstream(body)
                except Exception as e:  # anvil away: an error the client sees as the endpoint's
                    self.send_error(502, str(e)[:200])
                    log(req.get("method") if isinstance(req, dict) else "batch", "error")
                    return
                log(req.get("method") if isinstance(req, dict) else "batch", "anvil")
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = http.server.ThreadingHTTPServer((host, int(port)), H)
    srv.serve_forever()


if __name__ == "__main__":
    main()
