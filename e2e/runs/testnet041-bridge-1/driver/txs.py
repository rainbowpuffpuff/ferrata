#!/usr/bin/env python3
"""run022: every transaction of the run, from its files, re-read now with recheck.py (no explorer) into a TSV.

  python3 -I txs.py OUT_DIR > transactions.tsv

Sepolia (eth_getTransactionReceipt at ethpandaops, publicnode when it refuses): the deployment's 8 (params/sepolia/summary.json), S4's 5, I1's
deposit, I2's mint, approve and deposit. LEZ (getTransaction, getTransactionReceipt, getBlock at the testnet): the
bridge program's 8 (state/tx/deploy-bridge), G1, G2, I4-I6's stages, every transaction the relayer reports, the
claims (each with its credit receipt), T1, B1, B2's funding and B2. Columns: chain, step, what, transaction, block,
status, fee (LEZ: fee_base + tip in native units, as charged; Sepolia: ETH), block hash, Bedrock status (LEZ),
tip and refund (LEZ: the reserve's rest, returned to the payer).
"""
import glob, json, os, re, sys

O = sys.argv[1]
sys.path.insert(0, os.path.join(O, "bin"))
import recheck  # noqa: E402

LEZ = "https://testnet.lez.logos.co"
ETH = "https://rpc.sepolia.ethpandaops.io"
ETH2 = "https://ethereum-sepolia-rpc.publicnode.com"  # when ETH refuses (its per-method rate limits)
S = os.path.join(O, "state")
steps = os.path.join(O, "raw", "steps")
rows = []


def log(name):
    p = os.path.join(steps, name + ".log")
    return open(p).read() if os.path.exists(p) else ""


def sent(name):
    m = re.findall(r"sent: (0x[0-9a-fA-F]{64}|[0-9a-fA-F]{64})", log(name))
    return m[-1] if m else None


def eth(step, what, h):
    if h:
        rows.append(("sepolia", step, what, h))


def lez(step, what, h):
    if h:
        rows.append(("lez", step, what, h.removeprefix("0x")))


summ = json.load(open(os.path.join(O, "params", "sepolia", "summary.json")))
for s in summ["steps"]:
    eth("S3", s["step"], s["hash"])
for r in ["depositor", "relayer", "watcher1", "watcher2", "freeze"]:
    j = [l for l in log(f"s4-fund-{r}").splitlines() if l.startswith("{")]
    if j:
        eth("S4", f"0.0{3 if r == 'depositor' else 2 if r == 'relayer' else 1} ETH to {r}", json.loads(j[-1])["transactionHash"])
eth("I1", "deposit 0.01 ETH (leaf 0)", sent("i1-deposit-eth"))
j = [l for l in log("i2-tusd-mint").splitlines() if l.startswith("{")]
if j:
    eth("I2", "TUSD mint 1000 to the depositor", json.loads(j[-1])["transactionHash"])
m = re.search(r"approved: (0x[0-9a-fA-F]{64})", log("i2-deposit-tusd"))
eth("I2", "TUSD approve", m.group(1) if m else None)
eth("I2", "deposit 100 TUSD (leaf 1)", sent("i2-deposit-tusd"))

for stage, d in [("S1", "tx/deploy-bridge"), ("I4", "init/tx/bridge-init"), ("I5", "tusd/tx/bridge-init"),
                 ("I6", "import-2/tx/bridge-import")]:
    for f in sorted(glob.glob(os.path.join(S, d, "[0-9][0-9].json"))):
        meta = json.load(open(f))
        lez(stage, meta.get("label", os.path.basename(f)), meta.get("hash"))
if os.path.exists(os.path.join(O, "raw", "G1.json")):
    lez("G1", "200,000,000 native LEZ to the relayer's public /0", json.load(open(os.path.join(O, "raw", "G1.json"))).get("hash"))
for l in open("$W/gasdrop/fund.jsonl"):
    if l.startswith("{") and '"tx"' in l:
        lez("G2", "150,000,000 to the relayer's private /0 (drop account)", json.loads(l)["tx"])
rel = os.path.join(O, "raw", "gasdrop", "relayer.out")
if os.path.exists(rel):
    for l in open(rel):
        if not l.startswith("{"):
            continue
        e = json.loads(l)
        res = e.get("result") if isinstance(e.get("result"), dict) else {}
        if e.get("event") == "job-done" and res.get("kind") == "gas-drop" and res.get("tx"):
            lez("G3", f"relayer: gas drop of {int(res.get('amount', 0)):,}, sealed, to a one-time account "
                      f"(claim N {res.get('nullifier', '')[:18]}…)", res["tx"])
            continue
        for k in ("tx", "transaction", "hash"):
            if isinstance(e.get(k), str) and re.fullmatch(r"(0x)?[0-9a-f]{64}", e[k]):
                lez("G3", f"relayer: {e.get('event', '?')}", e[k])
for step, name in [("I9", "i9-claim-eth"), ("I10", "i10-claim-tusd")]:
    m = re.findall(r"receives the relayer's credit \(transaction ([0-9a-f]{64})\)", log(name))
    if m:
        lez(step, "the one-time account receives the drop's credit (private, its fee from the credit)", m[-1])
    lez(step, "claim (private, --no-delay)", sent(name))
lez("T1", "transfer 0.001 ETH, private to the recipient's public /0", sent("t1-transfer"))
lez("B1", "burn 0.001 ETH, private, to burn1", sent("b1-burn"))
if os.path.exists(os.path.join(O, "raw", "B2-fund.json")):
    lez("B2", "50,000,000 native LEZ to the recipient's public /0", json.load(open(os.path.join(O, "raw", "B2-fund.json"))).get("hash"))
lez("B2", "burn 0.001 ETH, public, by the recipient, to burn2", sent("b2-burn"))

print("chain\tstep\twhat\ttransaction\tblock\tstatus\tfee\tblock_hash\tbedrock\ttip\trefund")
seen = set()
for chain, step, what, h in rows:
    if (chain, h) in seen:
        continue
    seen.add((chain, h))
    try:
        if chain == "lez":
            d = recheck.lez(LEZ, h)
            f = d.get("fee") or {}  # charged: fee_base + tip; the reserve's rest (refund) went back to the payer
            fee = int(f["fee_base"]) + int(f.get("tip") or 0) if "fee_base" in f else ""
            st = {True: "applied", False: "failed"}.get(d.get("success"), d.get("state", "?"))
            print(f"lez\t{step}\t{what}\t{h}\t{d.get('block')}\t{st}\t{fee}\t{d.get('block_hash', '')}\t{d.get('bedrock', '')}"
                  f"\t{f.get('tip', '')}\t{f.get('refund', '')}")
        else:
            try:
                d = recheck.eth(ETH, h)
            except Exception:
                d = recheck.eth(ETH2, h)
            st = {1: "success", 0: "reverted"}.get(d.get("status"), d.get("state", "?"))
            print(f"sepolia\t{step}\t{what}\t{h}\t{d.get('block')}\t{st}\t{d.get('cost_eth', '')}\t{d.get('block_hash', '')}\t\t\t")
    except Exception as e:  # recorded, not hidden
        print(f"{chain}\t{step}\t{what}\t{h}\t\tread failed: {e}\t\t\t\t\t")
