#!/usr/bin/env python3
"""The run's Ethereum endpoint for Logos Core: anvil's, and the attested blocks by their hash.

    eth-front.py PORT ANVIL_URL HEADERS_GLOB

A fork writes a zero state root into its blocks, so the stand-in committee attests the block with its real state root (the
capture's header.rlp, lez/crown/capture-anvil.py), whose hash anvil does not know. An Ethereum node serves the block a record
binds; here this front does: `eth_getBlockByHash` of such a hash is answered from its header, every other request goes to anvil
as it came. The module checks that the header it gets hashes to the recorded hash (net.rs `newest_record`), so a wrong answer
here is refused there. Each header served is written to stdout.
"""
import glob
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FIELDS = ("parentHash sha3Uncles miner stateRoot transactionsRoot receiptsRoot logsBloom difficulty number gasLimit gasUsed timestamp "
          "extraData mixHash nonce baseFeePerGas withdrawalsRoot blobGasUsed excessBlobGas parentBeaconBlockRoot requestsHash "
          "blockAccessListHash slotNumber").split()
NUMBERS = {"difficulty", "number", "gasLimit", "gasUsed", "timestamp", "baseFeePerGas", "blobGasUsed", "excessBlobGas", "slotNumber"}


def rlp_list(data):
    """The byte strings of an RLP list of byte strings (a block header)."""
    def length(at, short, long):
        b = data[at]
        if b <= long:
            return at + 1, b - short
        n = b - long
        return at + 1 + n, int.from_bytes(data[at + 1:at + 1 + n], "big")
    at, size = length(0, 0xC0, 0xF7)
    if data[0] < 0xC0 or at + size != len(data):
        raise ValueError("not one RLP list")
    out = []
    while at < len(data):
        if data[at] < 0x80:
            out.append(data[at:at + 1])
            at += 1
            continue
        if data[at] >= 0xC0:
            raise ValueError("a list inside the header")
        at, size = length(at, 0x80, 0xB7)
        out.append(data[at:at + size])
        at += size
    return out


def block_of(header):
    """The header's fields as eth_getBlockByHash names them."""
    items = rlp_list(header)
    if not 15 <= len(items) <= len(FIELDS):
        raise ValueError(f"{len(items)} header fields")
    return {name: (hex(int.from_bytes(v, "big")) if name in NUMBERS else "0x" + v.hex()) for name, v in zip(FIELDS, items)}


class Headers:
    """The attested headers by their hash (Foundry's keccak), read when a hash is asked for that is not known yet."""

    def __init__(self, pattern):
        self.pattern, self.blocks, self.seen, self.lock = pattern, {}, {}, threading.Lock()

    def get(self, wanted):
        with self.lock:
            if wanted not in self.blocks:
                for path in glob.glob(self.pattern):
                    with open(path, "rb") as f:
                        data = f.read()
                    if self.seen.get(path) == data:
                        continue
                    got = subprocess.run(["cast", "keccak", "0x" + data.hex()], capture_output=True, text=True, check=True).stdout.strip()
                    self.blocks[got] = {"hash": got, "transactions": [], "uncles": [], **block_of(data)}
                    self.seen[path] = data
            return self.blocks.get(wanted)


def main(port, anvil, pattern):
    headers = Headers(pattern)

    def attested(call):
        if isinstance(call, dict) and call.get("method") == "eth_getBlockByHash" and call.get("params"):
            block = headers.get(str(call["params"][0]).lower())
            if block:
                print(f"served the attested block {block['hash']} (number {int(block['number'], 16)})", flush=True)
                return {"jsonrpc": "2.0", "id": call.get("id"), "result": block}
        return None

    class Front(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("content-length", 0)))
            status, answer = 200, None
            try:
                answer = attested(json.loads(body))
            except ValueError:
                pass
            if answer is not None:
                answer = json.dumps(answer).encode()
            else:
                try:
                    request = urllib.request.Request(anvil, body, {"content-type": "application/json"})
                    with urllib.request.urlopen(request, timeout=120) as r:
                        answer = r.read()
                except urllib.error.HTTPError as e:
                    status, answer = e.code, e.read()
                except OSError as e:
                    status, answer = 502, str(e).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *_):
            pass

    ThreadingHTTPServer(("127.0.0.1", port), Front).serve_forever()


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2], sys.argv[3])
