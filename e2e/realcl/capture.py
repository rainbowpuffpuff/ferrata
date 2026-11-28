#!/usr/bin/env python3
"""A capture on the devnet (e2e/realcl/devnet.sh): a block its consensus layer finalized, and the vault's state in it.

  capture.py --beacon http://127.0.0.1:9596 --rpc http://127.0.0.1:8545 --vault ADDR --from-block N
             --min-block M --slot 0x.. [--slot ..] [--wait-s 1800] OUT

Waits until the beacon node's light-client finality update (/eth/v1/beacon/light_client/finality_update, SSZ, Gloas)
finalizes an execution block at height M or later, then writes into OUT (which must not exist) the files
`crown-driver --chain devnet --capture OUT` reads, in the format of lez/scripts/fetch-attest-fixture.py --network
sepolia: finality_update.ssz (the update as served), header.rlp (the block its finalized header binds, by hash:
rebuilt from eth_getBlockByHash and checked against the hash), block.json, proof_<vault>_<n>.json (eth_getProof of the
vault and the slots at that block), deposits_<n>.json (the vault's Deposit logs from N to n) and fixture.json. From
Gloas on a light-client header binds only an execution block's hash (the bid's parent block, EIP-7732), so the block
is found by that hash. Only loopback endpoints are accepted (the devnet's own nodes). Python standard library only.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
# The devnet's own loopback endpoints, never through an HTTP proxy the environment names.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location("fetch_mainnet_e2e", os.path.join(HERE, "..", "..", "scripts", "fetch-mainnet-e2e.py"))
e2e = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e2e)

DEPOSIT_EVENT = "Deposit(address,uint64,uint64,address,uint256,bytes32)"
# A Gloas LightClientHeader: the beacon header (112 bytes), the execution block hash, its 11-node branch.
H = 112 + 32 + 11 * 32
FINALITY_UPDATE_LEN = 2 * H + 9 * 32 + 160 + 8


def local(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "http" or "@" in u.netloc or u.hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit(f"refusing {u.hostname}: the devnet's own nodes only")
    return url


def parse_finality_update(b):
    if len(b) != FINALITY_UPDATE_LEN:
        raise ValueError(f"not a Gloas LightClientFinalityUpdate ({len(b)} bytes)")
    u64 = lambda o: int.from_bytes(b[o:o + 8], "little")
    bits = int.from_bytes(b[2 * H + 288:2 * H + 288 + 64], "little")
    return {"attested_slot": u64(0), "finalized_slot": u64(H), "finalized_block_hash": "0x" + b[H + 112:H + 144].hex(),
            "signature_slot": u64(2 * H + 448), "signers": bin(bits).count("1")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--beacon", required=True)
    ap.add_argument("--rpc", required=True)
    ap.add_argument("--vault", required=True)
    ap.add_argument("--from-block", type=int, required=True)
    ap.add_argument("--min-block", type=int, required=True)
    ap.add_argument("--slot", action="append", required=True)
    ap.add_argument("--wait-s", type=int, default=1800)
    ap.add_argument("out")
    a = ap.parse_args()
    beacon, rpc = local(a.beacon), local(a.rpc)
    if os.path.exists(a.out):
        raise SystemExit(f"{a.out} exists")
    vault = a.vault.lower()
    files = {}

    def call(method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(rpc, body, {"content-type": "application/json"})
        raw = LOCAL.open(req, timeout=60).read()
        got = json.loads(raw)
        if "error" in got:
            raise SystemExit(f"{method}: {got['error']}")
        return raw, got["result"]

    t0 = time.time()
    while True:
        try:
            req = urllib.request.Request(beacon + "/eth/v1/beacon/light_client/finality_update",
                                         headers={"accept": "application/octet-stream"})
            with LOCAL.open(req, timeout=30) as r:
                ssz, version = r.read(), r.headers.get("Eth-Consensus-Version")
            fu = parse_finality_update(ssz)
            _, blk = call("eth_getBlockByHash", [fu["finalized_block_hash"], False])
            if blk is not None and int(blk["number"], 16) >= a.min_block:
                break
        except (urllib.error.URLError, ValueError) as e:
            fu = {"error": str(e)}
        if time.time() - t0 > a.wait_s:
            raise SystemExit(f"no finality update finalizing block {a.min_block} or later after {a.wait_s} s: {fu}")
        time.sleep(6)
    os.makedirs(a.out)
    open(os.path.join(a.out, "finality_update.ssz"), "wb").write(ssz)
    n = int(blk["number"], 16)
    raw, block = call("eth_getBlockByNumber", [hex(n), False])
    if block["hash"] != fu["finalized_block_hash"]:
        raise SystemExit(f"block {n} is {block['hash']}, the finality update binds {fu['finalized_block_hash']}")
    open(os.path.join(a.out, "block.json"), "wb").write(raw)
    rlp = e2e.header_rlp(block)
    if "0x" + e2e.keccak256(rlp).hex() != block["hash"]:
        raise SystemExit(f"the rebuilt header of block {n} does not hash to {block['hash']}")
    open(os.path.join(a.out, "header.rlp"), "wb").write(rlp)
    words = ["0x" + int(s, 16).to_bytes(32, "big").hex() for s in a.slot]
    raw, proof = call("eth_getProof", [vault, words, hex(n)])
    open(os.path.join(a.out, f"proof_{vault}_{n}.json"), "wb").write(raw)
    topic = "0x" + e2e.keccak256(DEPOSIT_EVENT.encode()).hex()
    _, logs = call("eth_getLogs", [{"address": vault, "topics": [topic], "fromBlock": hex(a.from_block), "toBlock": hex(n)}])
    open(os.path.join(a.out, f"deposits_{n}.json"), "w").write(json.dumps(logs, indent=1) + "\n")
    _, chain = call("eth_chainId", [])
    slots = [{"slot": w, "value": "0x" + int(sp["value"], 16).to_bytes(32, "big").hex()} for w, sp in zip(words, proof["storageProof"])]
    manifest = {
        "network": f"devnet: a local Ethereum network (reth and Lodestar, 64 interop validators), chain id {int(chain, 16)};"
                   " the block is finalized by the network's own consensus layer",
        "block": n,
        "block_hash": block["hash"],
        "timestamp": int(block["timestamp"], 16),
        "state_root": block["stateRoot"],
        "finality_update": {**fu, "eth_consensus_version": version, "sha256": hashlib.sha256(ssz).hexdigest()},
        "storage": [{"address": vault, "slots": slots}],
        "deposits": {"vault": vault, "from_block": a.from_block, "event": DEPOSIT_EVENT, "topic": topic, "count": len(logs)},
        "updates": [],
    }
    open(os.path.join(a.out, "fixture.json"), "w").write(json.dumps(manifest, indent=2) + "\n")
    print(f"capture of block {n} {block['hash']}: finalized at slot {fu['finalized_slot']} (attested {fu['attested_slot']},"
          f" signed at {fu['signature_slot']} by {fu['signers']}/512); {len(logs)} deposit(s), {len(words)} slot(s)")


if __name__ == "__main__":
    main()
