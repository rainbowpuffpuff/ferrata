#!/usr/bin/env python3
"""Re-check transactions with no explorer: the LEZ sequencer's JSON-RPC and any Sepolia JSON-RPC.

  python3 -I recheck.py lez URL HASH...        per LEZ transaction: its block (getTransaction), success and fee
                                               (getTransactionReceipt), the block's hash and Bedrock status
                                               (getBlock: hash = header bytes 40..72, status = last byte:
                                               0 Pending, 1 Safe, 2 Finalized)
  python3 -I recheck.py wait URL HASH [SECS]   wait (a call every 20 s, default up to 2400 s) until the LEZ
                                               transaction is in a block, then print it as `lez` does; exit 1 if it
                                               failed or never landed
  python3 -I recheck.py eth URL HASH...        per Ethereum transaction: block, status, gas used, effective gas
                                               price and cost (eth_getTransactionReceipt), the block's hash

One JSON line per transaction. At most two calls a second; the generic User-Agent `curl/8`; standard library only.
"""
import base64, json, struct, sys, time, urllib.error, urllib.request

STATUS = ["Pending", "Safe", "Finalized"]


def call(url, method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for wait in (0.6, 5, 15, 45):  # a shared endpoint's 429 or 5xx: back off, then try again
        time.sleep(wait)
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "curl/8"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                out = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or wait == 45:
                raise
    if "error" in out:
        raise RuntimeError(f"{method}: {out['error']}")
    return out["result"]


def lez(url, h):
    h = h.removeprefix("0x")
    t = call(url, "getTransaction", [h])
    if not t:
        return {"tx": h, "block": None, "state": "unknown (not in a block)"}
    block = t[1]
    r = call(url, "getTransactionReceipt", [h]) or {}
    b = base64.b64decode(call(url, "getBlock", [block]))
    st = STATUS[b[-1]] if b[-1] < 3 else f"tag {b[-1]}"
    return {"tx": h, "block": block, "success": r.get("success"), "fee": r.get("fee"),
            "block_hash": "0x" + b[40:72].hex(), "block_time_ms": struct.unpack("<Q", b[72:80])[0], "bedrock": st}


def eth(url, h):
    r = call(url, "eth_getTransactionReceipt", [h])
    if not r:
        return {"tx": h, "state": "unknown"}
    g, p = int(r["gasUsed"], 16), int(r.get("effectiveGasPrice", "0x0"), 16)
    return {"tx": h, "block": int(r["blockNumber"], 16), "block_hash": r["blockHash"], "status": int(r["status"], 16),
            "gas_used": g, "effective_gas_price_wei": p, "cost_eth": f"{g * p / 1e18:.12f}", "to": r.get("to"),
            "contract": r.get("contractAddress")}


def main():
    kind, url, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
    if kind == "wait":
        h, secs = rest[0], int(rest[1]) if len(rest) > 1 else 2400
        end = time.time() + secs
        while time.time() < end:
            try:
                d = lez(url, h)
            except Exception as e:  # a failed call: try again
                d = {"tx": h, "error": str(e)}
            if d.get("block") is not None:
                print(json.dumps(d))
                return 0 if d.get("success") else 1
            time.sleep(20)
        print(json.dumps({"tx": h, "state": f"not in a block after {secs} s"}))
        return 1
    for h in rest:
        print(json.dumps(lez(url, h) if kind == "lez" else eth(url, h)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
