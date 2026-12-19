"""run022: T0, the newest LEZ block the public testnet marks Finalized (out/return/RETURN.md R2), read just before the
bridge program is deployed. A binary search with getBlock over the last SPAN blocks, at most two calls a second (a
shared endpoint). A block's hash is its header's bytes 40..72 and its Bedrock status the last byte of its borsh
(lez/testnet04/day1.sh, discover). Prints one JSON object: T0's id, hash, timestamp and status, the next block's
status (not Finalized), the head, and every call made.

  python3 -I t0.py URL [SPAN]
"""
import base64, json, struct, sys, time, urllib.request

url = sys.argv[1]
span = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
STATUS = ["Pending", "Safe", "Finalized"]
calls = []


def call(method, params):
    time.sleep(0.6)
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.loads(r.read())
    calls.append({"method": method, "params": params, "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    if "error" in out:
        raise SystemExit(f"{method} {params}: {out['error']}")
    return out["result"]


def block(i):
    r = call("getBlock", [i])
    b = base64.b64decode(r)
    return {"id": struct.unpack("<Q", b[0:8])[0], "hash": "0x" + b[40:72].hex(),
            "timestamp_ms": struct.unpack("<Q", b[72:80])[0], "status": STATUS[b[-1]] if b[-1] < 3 else f"tag {b[-1]}"}


head = call("getLastBlockId", [])
lo, hi = max(1, head - span), head
blo = block(lo)
if blo["status"] != "Finalized":
    raise SystemExit(f"block {lo} (head - {span}) is {blo['status']}: widen SPAN")
bhi = block(hi)
if bhi["status"] == "Finalized":
    best = bhi
else:
    best = blo
    while hi - lo > 1:  # invariant: lo Finalized, hi not
        mid = (lo + hi) // 2
        bm = block(mid)
        if bm["status"] == "Finalized":
            lo, best = mid, bm
        else:
            hi = mid
nxt = block(best["id"] + 1) if best["id"] < head else None
assert best["id"] == lo or best is bhi
print(json.dumps({"t0": best, "next": nxt, "head": head, "read_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  "url": url, "calls": calls}, indent=1))
