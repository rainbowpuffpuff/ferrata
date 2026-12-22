#!/usr/bin/env python3
"""volume: every done marker's transaction read again from the testnet (recheck.lez: getTransaction,
getTransactionReceipt, getBlock), paced (one transaction every ~2.5 s, about one request a second). A marker whose
transaction is now in another block (the sequencer replaced its head blocks and included it again) is rewritten with
the block it is in now, keeping where it was first seen (first_block, first_block_hash, first_block_time_ms); every
marker gets rechecked_utc and bedrock. Written whole, then moved into place. A transaction not found or not applied is
reported and its marker left alone (exit 1).

  python3 -I remark.py [NAME...]     (default: every marker in state/done/)
"""
import glob, json, os, sys, time

O = "$W/out/volume"
sys.path.insert(0, os.path.join(O, "bin"))
import recheck  # noqa: E402

URL = "https://testnet.lez.logos.co"
names = sys.argv[1:]
files = sorted(glob.glob(os.path.join(O, "state", "done", "*.json")))
if names:
    files = [f for f in files if os.path.basename(f)[:-5] in names]
bad = 0
for f in files:
    d = json.load(open(f))
    r = recheck.lez(URL, d["tx"])
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if r.get("block") is None or not r.get("success"):
        print(f"{d['name']}: {d['tx'][:16]}… NOT FOUND or not applied now: {r}")
        bad += 1
        time.sleep(2.5)
        continue
    moved = r["block"] != d["block"] or r.get("block_hash") != d.get("block_hash")
    if moved and "first_block" not in d:
        d["first_block"], d["first_block_hash"], d["first_block_time_ms"] = d["block"], d.get("block_hash"), d.get("block_time_ms")
    if moved:
        d["block"], d["block_hash"], d["block_time_ms"] = r["block"], r.get("block_hash"), r.get("block_time_ms")
        if r.get("fee"):
            d["fee"] = r["fee"]
    d["rechecked_utc"], d["bedrock"] = now, r.get("bedrock")
    tmp = f"{f}.tmp{os.getpid()}"
    open(tmp, "w").write(json.dumps(d) + "\n")
    os.replace(tmp, f)
    print(f"{d['name']:10} block {d['block']}" + (f" (moved from {d['first_block']})" if moved else "") + f" {r.get('bedrock')}")
    time.sleep(2.5)
print(f"{len(files)} markers re-read at {time.strftime('%H:%M:%SZ', time.gmtime())}; {bad} not found or not applied")
sys.exit(1 if bad else 0)
