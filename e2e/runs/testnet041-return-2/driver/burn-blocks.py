#!/usr/bin/env python3
"""burn-blocks.py BURNS.tsv BLOCKS.txt RPC: for each burn, its LEZ transaction's bytes (getTransaction, through RPC) and
the blocks of BLOCKS.txt (`id hex` lines) whose bytes contain them: the block that carries it in the chain as read.
Read only; one RPC call a second. Prints one line per burn and a summary JSON line; exit 1 if any burn's block differs."""
import base64, csv, json, sys, time, urllib.request

burns = list(csv.DictReader(open(sys.argv[1]), delimiter="\t"))
blocks = {}
for line in open(sys.argv[2]):
    i, h = line.split()
    blocks[int(i)] = bytes.fromhex(h)
rpc, bad, out = sys.argv[3], 0, []
for b in burns:
    req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getTransaction", "params": [b["lezTx"]]}).encode()
    r = json.load(urllib.request.urlopen(urllib.request.Request(rpc, req, {"content-type": "application/json"}), timeout=30))
    res = r.get("result")
    tx = base64.b64decode(res[0] if isinstance(res, list) else res)
    hits = [i for i, blk in sorted(blocks.items()) if tx in blk]
    ok = hits == [int(b["lezBlock"])]
    bad += 0 if ok else 1
    out.append({"name": b["name"], "handoff": int(b["lezBlock"]), "found": hits, "txBytes": len(tx), "ok": ok})
    print(f"{b['name']}\ttx {b['lezTx'][:16]}…\t{len(tx)} B\thandoff block {b['lezBlock']}\tin block(s) {hits}\t{'ok' if ok else 'DIFFERS'}")
    time.sleep(1.0)
print(json.dumps({"burns": len(burns), "differ": bad, "blocksRead": [min(blocks), max(blocks)]}))
sys.exit(1 if bad else 0)
