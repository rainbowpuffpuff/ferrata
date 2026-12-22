#!/usr/bin/env python3
"""The public return leg of 19-20 December replayed with RISC Zero 3.2.0, on local forks of Sepolia. Nothing is sent to Sepolia
and no key is used (anvil impersonates the relayer).

For each proof-carrying transaction of e2e/runs/testnet041-return-1: a fork of Sepolia at the block before it; the code of the
vault's Groth16 verifier (3.1.0) replaced by the code of RISC Zero's own deployed verifier 3.2.0; then
  1. the transaction as it was sent (its 3.1.0 seal) must be refused with SelectorMismatch;
  2. the same transaction with only its seal replaced, by the 3.2.0 proof of the same input, must succeed, and leave the same
     logs as the real one;
  3. with one byte of the 3.2.0 seal changed it must be refused.

    replay32.py --plan PLAN.json --out OUT.json [--archive-rpc URL] [NAME ...]

PLAN.json: [{"name", "tx", "old_seal", "new_seal"}], the seals as files of hex."""
import argparse, json, pathlib, socket, subprocess, time, urllib.request

VERIFIER_320 = "0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3"
CODE_HASH_320 = "0xececb40f39ccc142a3c462146c65a592be21736aa7730c5da04c0b00ca3d8f25"
ETH_LOG = "0x" + "f" * 39 + "e"
VAULT = "0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112"


def rpc(url, method, params, ok=True):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for i in range(6):
        try:
            r = urllib.request.Request(url, body, {"content-type": "application/json", "user-agent": "curl/8"})
            a = json.load(urllib.request.urlopen(r, timeout=90))
            break
        except OSError:
            if i == 5:
                raise
            time.sleep(3)
    if ok and "error" in a:
        raise SystemExit(f"{method}: {a['error']}")
    return a["result"] if ok else a


def hexfile(p):
    return pathlib.Path(p).read_text().strip().lower().removeprefix("0x")


def replay(job, archive, log):
    tx = rpc(archive, "eth_getTransactionByHash", [job["tx"]])
    real = rpc(archive, "eth_getTransactionReceipt", [job["tx"]])
    block = rpc(archive, "eth_getBlockByNumber", [tx["blockNumber"], False])
    old, new = hexfile(job["old_seal"]), hexfile(job["new_seal"])
    data = tx["input"].lower()
    assert len(old) == len(new) == 520 and data.count(old) == 1, "the seal is not once in the calldata"
    assert old.startswith("e71e6620") and new.startswith("2f34b762"), "selectors"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    n = int(tx["blockNumber"], 16)
    p = subprocess.Popen(["anvil", "--fork-url", archive, "--fork-block-number", str(n - 1), "--port", str(port), "--host", "127.0.0.1",
                          "--silent", "--no-storage-caching", "--gas-limit", "60000000", "--compute-units-per-second", "60"])
    try:
        u = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                rpc(u, "eth_chainId", []); break
            except OSError:
                time.sleep(1)
        word = lambda to, sel: "0x" + rpc(u, "eth_call", [{"to": to, "data": sel}, "latest"])[-40:]
        stop = word(VAULT, "0x2b7ac3f3")                        # verifier()
        g16 = word(stop, "0x2b7ac3f3")
        code = rpc(u, "eth_getCode", [VERIFIER_320, "latest"])
        got = subprocess.run(["cast", "keccak", code], capture_output=True, text=True, check=True).stdout.strip()
        assert got == CODE_HASH_320, f"verifier 3.2.0's code hash {got}"
        call = {"from": tx["from"], "to": tx["to"], "value": tx["value"], "gas": hex(30_000_000)}
        rpc(u, "evm_setNextBlockTimestamp", [int(block["timestamp"], 16)])
        before = rpc(u, "eth_call", [{**call, "data": data}, "latest"], ok=False)      # sanity: with 3.1.0 still in place
        rpc(u, "anvil_setCode", [g16, code])
        r1 = rpc(u, "eth_call", [{**call, "data": data}, "latest"], ok=False)
        swapped = data.replace(old, new)
        flip = new[:-4] + ("00" if new[-4:-2] != "00" else "01") + new[-2:]
        r3 = rpc(u, "eth_call", [{**call, "data": data.replace(old, flip)}, "latest"], ok=False)
        rpc(u, "anvil_impersonateAccount", [tx["from"]])
        rpc(u, "anvil_setBalance", [tx["from"], hex(10**19)])          # the fork's gas price, on the fork only
        rpc(u, "evm_setNextBlockTimestamp", [int(block["timestamp"], 16)])
        for m in ("anvil_setPrevRandao", "hardhat_setPrevRandao"):  # where the node knows the method: the beacon nonce comes from it
            rpc(u, m, [block["mixHash"]], ok=False)
        sent = rpc(u, "eth_sendTransaction", [{**call, "data": swapped}], ok=False)
        rec = None
        for _ in range(40):
            rec = rpc(u, "eth_getTransactionReceipt", [sent["result"]]) if "result" in sent else None
            if rec or "error" in sent:
                break
            time.sleep(0.5)
        err = lambda a: str(a["error"].get("data") or a["error"].get("message"))[:138] if "error" in a else None
        # Sepolia logs every ETH transfer from the system address 0xff..fe (EIP-7708); anvil's rules here do not.
        # BeaconRecorded (submitCandidate records one): its last word, the nonce, is keccak256(prevrandao, block number, vault)
        nononce = lambda ls: [(a, t, x[:-64] if t[0].startswith("0x9c5b5886865fb958") else x) for a, t, x in ls]
        logs = lambda r: [(x["address"].lower(), x["topics"], x["data"]) for x in r["logs"] if x["address"].lower() != ETH_LOG]
        out = {"name": job["name"], "tx": job["tx"], "sepolia_block": n, "fork_block": n - 1, "stop": stop, "verifier_replaced": g16,
               "sent_seal_with_3_1_0": "accepted" if "result" in before else err(before),
               "sent_seal_with_3_2_0": err(r1) or "accepted", "new_seal_one_byte_changed": err(r3) or "accepted",
               "new_seal_status": rec and rec["status"], "new_seal_error": err(sent), "gas_used": rec and int(rec["gasUsed"], 16),
               "gas_used_on_sepolia": int(real["gasUsed"], 16), "logs": rec and len(logs(rec)),
               "eth_transfer_logs_on_sepolia_left_out": len(real["logs"]) - len(logs(real)),
               "logs_equal_the_real_ones": bool(rec) and logs(rec) == logs(real),
               "logs_equal_but_for_the_beacon_nonce": bool(rec) and nononce(logs(rec)) == nononce(logs(real))}
        out["pass"] = (out["sent_seal_with_3_1_0"] == "accepted" and out["sent_seal_with_3_2_0"].startswith("0xb8b38d4c")
                       and out["new_seal_one_byte_changed"].startswith("0x439cc0cd") and out["new_seal_status"] == "0x1"
                       and out["logs_equal_but_for_the_beacon_nonce"])
        log(out)
        return out
    finally:
        p.terminate(); p.wait()


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    a.add_argument("--plan", required=True); a.add_argument("--out", required=True)
    a.add_argument("--archive-rpc", default="https://rpc.sepolia.ethpandaops.io"); a.add_argument("names", nargs="*")
    a = a.parse_args()
    plan = [j for j in json.load(open(a.plan)) if not a.names or j["name"] in a.names]
    res = [replay(j, a.archive_rpc, lambda o: print(json.dumps(o, indent=1), flush=True)) for j in plan]
    old = json.load(open(a.out)) if pathlib.Path(a.out).exists() else []
    keep = [o for o in old if o["name"] not in {r["name"] for r in res}]
    json.dump(keep + res, open(a.out, "w"), indent=1)
    raise SystemExit(0 if all(r["pass"] for r in res) else 1)


main()
