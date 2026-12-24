#!/usr/bin/env python3
"""l1scan.py SLOT_FROM SLOT_TO OUTDIR [WINDOW] [GAP_S]

Index every operation on LEZ channel 0404..04 in the Logos Blockchain blocks our own node holds, from SLOT_FROM to
SLOT_TO, read with the node's block stream (GET /cryptarchia/blocks_range, immutable_only=false, ascending), WINDOW
slots a request (default 5000), at least GAP_S seconds between requests (default 0.5). The node is ours
(127.0.0.1:8080, NODE_URL to change); read only.

Writes, resuming after the last window done:
  OUTDIR/ops.jsonl      one line per channel op: slot, l1 block id, tx hash, op index, opcode, signer, LEZ block id
                        (the inscription's first 8 bytes), inscription length, parent; ChannelConfig ops in full
  OUTDIR/windows.jsonl  one line per request: window, blocks, bytes, seconds, tip, lib_slot
  OUTDIR/config-txs/    the whole node JSON of each transaction that carries a ChannelConfig op on the channel
"""
import json, os, sys, time, urllib.request

NODE = os.environ.get("NODE_URL", "http://127.0.0.1:8080")
CH = "04" * 32
OP_NAMES = {0: "Transfer", 16: "ChannelConfig", 17: "ChannelInscribe", 18: "ChannelDeposit", 19: "ChannelWithdraw",
            20: "ChannelTransfer"}

slot_from, slot_to, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
window = int(sys.argv[4]) if len(sys.argv) > 4 else 5000
gap = float(sys.argv[5]) if len(sys.argv) > 5 else 0.5
os.makedirs(os.path.join(out, "config-txs"), exist_ok=True)
ops_path, win_path = os.path.join(out, "ops.jsonl"), os.path.join(out, "windows.jsonl")

start = slot_from
if os.path.exists(win_path):
    for line in open(win_path):
        w = json.loads(line)
        start = max(start, w["to"] + 1)


def on_channel(p):
    return isinstance(p, dict) and (p.get("channel_id") == CH or p.get("channel") == CH)


last = 0.0
while start <= slot_to:
    end = min(start + window - 1, slot_to)
    wait = last + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    url = (f"{NODE}/cryptarchia/blocks_range?slot_from={start}&slot_to={end}&immutable_only=false"
           f"&descending=false&blocks_limit=100000")
    t0 = time.time()
    with urllib.request.urlopen(url, timeout=600) as r:
        raw = r.read()
    last = time.time()
    blocks, tip, lib_slot, found = 0, None, None, []
    for line in raw.splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        b = ev["block"]
        blocks += 1
        tip, lib_slot = ev.get("tip"), ev.get("lib_slot")
        h = b["header"]
        for tx in b["transactions"]:
            m = tx["mantle_tx"]
            for i, op in enumerate(m["ops"]):
                p = op["payload"]
                if not on_channel(p):
                    continue
                rec = {"slot": h["slot"], "l1": h["id"], "tx": m["hash"], "op": i, "opcode": op["opcode"],
                       "type": OP_NAMES.get(op["opcode"], str(op["opcode"])), "nops": len(m["ops"])}
                if op["opcode"] == 17:
                    ins = p["inscription"]
                    rec.update(signer=p["signer"], parent=p["parent"], len=len(ins) // 2,
                               lez=int.from_bytes(bytes.fromhex(ins[:16]), "little") if len(ins) >= 16 else None)
                elif op["opcode"] == 16:
                    rec["config"] = p
                    with open(os.path.join(out, "config-txs", f"{h['slot']}-{m['hash'][:16]}.json"), "w") as f:
                        json.dump(tx, f)
                found.append(rec)
    with open(ops_path, "a") as f:
        for rec in found:
            f.write(json.dumps(rec) + "\n")
    with open(win_path, "a") as f:
        f.write(json.dumps({"from": start, "to": end, "blocks": blocks, "bytes": len(raw), "ops": len(found),
                            "seconds": round(last - t0, 2), "tip": tip, "lib_slot": lib_slot}) + "\n")
    start = end + 1
print("done", slot_from, slot_to)
