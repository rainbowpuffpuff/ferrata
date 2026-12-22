#!/usr/bin/env python3
"""volume: every transaction of the 18 round trips, re-read now with recheck.py (no explorer), as a TSV.

  python3 -I txs.py > transactions.tsv

Sepolia (eth_getTransactionReceipt; ethpandaops, onfinality when it refuses): the 18 deposits, their 9 TUSD approvals,
the TUSD mint and the ETH top-up the other coordinator session made between 11:07Z and 11:12Z on 22 Dec (its logs:
out/trips/raw/deposits.log and out/trips/raw/steps/*.log; this lane sent nothing on Sepolia). LEZ (getTransaction,
getTransactionReceipt, getBlock at the testnet): payer-022's two transfers (F1, F2), each wallet's move of native LEZ
to its private /0, the ImportRoot, the 18 claims and the 18 burns (state/done/*.json). Columns as in
testnet041-bridge-1: chain, step, what, transaction, block, status, fee (LEZ: fee_base + tip in native units, as
charged; Sepolia: ETH), block hash, Bedrock status (LEZ), tip and refund (LEZ).
"""
import glob, json, os, re, sys

O = "$W/out/volume"
T = "$W/out/trips/raw/steps"
sys.path.insert(0, os.path.join(O, "bin"))
import recheck  # noqa: E402

LEZ = "https://testnet.lez.logos.co"
ETHS = ["https://rpc.sepolia.ethpandaops.io", "https://eth-sepolia.api.onfinality.io/public"]
rows = []


def eth(step, what, h):
    if h:
        rows.append(("sepolia", step, what, h))


def lez(step, what, h):
    if h:
        rows.append(("lez", step, what, h.removeprefix("0x")))


# ---- Sepolia: the other session's transactions (out/trips) ----
def trips_log(name):
    p = os.path.join(T, name + ".log")
    return open(p).read() if os.path.exists(p) else ""


for name, what in [("b-fund-depositor2", "ETH top-up, deployer to depositor2 0xE8B2…25Dd (other session)"),
                   ("b-mint-tusd", "TUSD mint to depositor2 (other session)")]:
    m = re.findall(r'"transactionHash":"(0x[0-9a-f]{64})"', trips_log(name))
    eth("D0", what, m[-1] if m else None)
for f in sorted(glob.glob(os.path.join(T, "deposit-*.log")), key=lambda p: (p.split("deposit-")[1][0], int(re.search(r"-[AB](\d+)-", p).group(1)))):
    name = os.path.basename(f)[:-4]
    lane, tok = re.search(r"deposit-([AB]\d+)-(eth|tusd)", name).groups()
    text = open(f).read()
    for h in re.findall(r"^approved: (0x[0-9a-f]{64})", text, re.M):
        eth("D" + lane, f"TUSD approve for deposit {lane} (other session)", h)
    sent = re.findall(r"^sent: (0x[0-9a-f]{64})", text, re.M)
    amt = "0.001 ETH" if tok == "eth" else "100 TUSD"
    who = "U (run022's user)" if lane[0] == "A" else "R (run022's recipient)"
    eth("D" + lane, f"deposit {amt} to {who} private /0 (other session)", sent[-1] if sent else None)

# ---- LEZ: this lane ----
for name, what in [("f1-fund-U", "F1: 120,000,000 native LEZ, payer-022 to U's public /0 (with its initial key)"),
                   ("f2-fund-R", "F2: 70,000,000 native LEZ, payer-022 to R's public /0"),
                   ("f3-fund-U2", "F3: 30,000,000 native LEZ, payer-022 to U's public /0 (top-up)"),
                   ("f4-fund-R2", "F4: 20,000,000 native LEZ, payer-022 to R's public /0 (top-up)")]:
    p = os.path.join(O, "raw", name + ".json")
    if os.path.exists(p):
        lez(name[:2].upper(), what, json.load(open(p)).get("hash"))
store = os.path.join(O, "state", "import-20", "tx", "bridge-import")
for f in sorted(glob.glob(os.path.join(store, "[0-9][0-9].json"))):
    meta = json.load(open(f))
    lez("I6", meta.get("label", "ImportRoot"), meta.get("hash"))
done = [json.load(open(f)) for f in glob.glob(os.path.join(O, "state", "done", "*.json"))]
done.sort(key=lambda d: (d["block"], d["name"]))
for d in done:
    a = d["args"]
    if d["kind"] == "shield":
        what = f"{d['wallet']}: {int(a[0]):,} native LEZ, public /0 to private /0 (proven here)"
    elif d["kind"] == "claim":
        what = f"{d['wallet']}: claim leaf {a[0]} (private, --no-delay, fee from private /0)"
    elif d["kind"] == "burn":
        what = f"{d['wallet']}: burn {a[1]} {a[0]}, private, to {a[2]} (fee: {'a gas drop' if a[3] == 'drop' else 'private /0'})"
    else:
        what = f"{d['wallet']}: burn {a[1]} {a[0]}, public, to {a[2]}"
    lez(d["name"], what, d["tx"])

print("chain\tstep\twhat\ttransaction\tblock\tstatus\tfee\tblock_hash\tbedrock\ttip\trefund")
seen = set()
for chain, step, what, h in rows:
    if (chain, h) in seen:
        continue
    seen.add((chain, h))
    try:
        if chain == "lez":
            d = recheck.lez(LEZ, h)
            f = d.get("fee") or {}
            fee = int(f["fee_base"]) + int(f.get("tip") or 0) if "fee_base" in f else ""
            st = {True: "applied", False: "failed"}.get(d.get("success"), d.get("state", "?"))
            print(f"lez\t{step}\t{what}\t{h}\t{d.get('block')}\t{st}\t{fee}\t{d.get('block_hash', '')}\t{d.get('bedrock', '')}"
                  f"\t{f.get('tip', '')}\t{f.get('refund', '')}")
        else:
            d, err = None, None
            for url in ETHS:
                try:
                    d = recheck.eth(url, h)
                    break
                except Exception as e:  # the next endpoint
                    err = e
            if d is None:
                raise err
            st = {1: "success", 0: "reverted"}.get(d.get("status"), d.get("state", "?"))
            print(f"sepolia\t{step}\t{what}\t{h}\t{d.get('block')}\t{st}\t{d.get('cost_eth', '')}\t{d.get('block_hash', '')}\t\t\t")
    except Exception as e:  # recorded, not hidden
        print(f"{chain}\t{step}\t{what}\t{h}\t\tread failed: {e}\t\t\t\t\t")
    sys.stdout.flush()
