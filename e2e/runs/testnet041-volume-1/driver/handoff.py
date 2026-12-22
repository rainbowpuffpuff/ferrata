#!/usr/bin/env python3
"""volume: out/volume/handoff.md for the lane return2, from the queues' done markers (state/done/*.json), the burns'
step logs (raw/steps/<name>.log: note r, COut, burn counter, the release fees in force) and the recipients
(raw/burn-recipients.tsv). Written whole, then moved into place. Re-runnable.

  python3 -I handoff.py [--final]     --final: refuse unless all 18 burns are done
"""
import datetime, glob, json, os, re, sys

O = "$W/out/volume"
S = os.path.join(O, "state")
W = "$W"
WALLETS = {
    "U": ("run022's user (lane A)", f"{W}/keys/run022-user"),
    "R": ("run022's recipient (lane B)", f"{W}/keys/run022-recipient"),
}
TUSD = "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F"
rcp = dict(l.split() for l in open(os.path.join(O, "raw", "burn-recipients.tsv")) if l.strip())
burns = []
for f in sorted(glob.glob(os.path.join(S, "done", "*.json"))):
    d = json.load(open(f))
    if d["kind"] not in ("burn", "pburn"):
        continue
    log = open(os.path.join(O, "raw", "steps", d["name"] + ".log")).read()
    m = re.findall(r"note r (0x[0-9a-f]{64})\s+COut (0x[0-9a-f]{64})\s+burn counter (\d+)", log)
    cost = re.findall(r"^  cost         (.*)$", log, re.M)
    tok, amt, who = d["args"][0], d["args"][1], d["args"][2]
    receives = re.search(r"the recipient receives (.+?) through a relayer \(relay fee (.+?)\), (.+?) if you send", cost[-1]) if cost else None
    burns.append({
        "name": d["name"], "wallet": d["wallet"], "private": d["kind"] == "burn",
        "token": "ETH" if tok == "ETH" else "TUSD", "token_address": "0x0000000000000000000000000000000000000000" if tok == "ETH" else TUSD,
        "amount": amt, "base_units": str(int(round(float(amt) * (10**18 if tok == "ETH" else 10**6)))),
        "lez_tx": d["tx"], "lez_block": d["block"], "block_hash": d.get("block_hash"), "fee": d.get("fee"),
        "first_seen_block": d.get("first_block"), "rechecked_utc": d.get("rechecked_utc"),
        "recipient_name": who, "recipient": rcp.get(who),
        "r": m[-1][0] if m else None, "c_out": m[-1][1] if m else None, "burn_counter": int(m[-1][2]) if m else None,
        "release_via_relayer": receives.group(1) if receives else None,
        "relay_fee": receives.group(2) if receives else None,
        "release_self": receives.group(3) if receives else None,
    })
burns.sort(key=lambda b: (b["lez_block"], b["name"]))
final = "--final" in sys.argv
if final and len(burns) != 18:
    sys.exit(f"--final: {len(burns)} burns done, not 18")
B = max((b["lez_block"] for b in burns), default=None)
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
L = []
L.append("# Handoff from volume to return2: the 18 burns to release" if final else
         f"# Handoff from volume to return2 (NOT FINAL: {len(burns)} of 18 burns so far)")
L.append("")
L.append(f"Written {now} by `out/volume/bin/handoff.py` from the queues' done markers (`out/volume/state/done/`), each "
         "written only after `recheck.py wait` read the transaction back from the testnet's JSON-RPC (getTransaction, "
         "getTransactionReceipt, getBlock) as applied. Follow-head mode: blocks counted from the sequencer's head.")
L.append("")
L.append("Every account here is the owner's test account; no outside user took part.")
L.append("")
L.append(f"**B** (the last burn's LEZ block) = **{B}**" + ("" if final else " so far") + ".")
L.append("")
L.append(f"Burns: {len(burns)} ({sum(1 for b in burns if b['token'] == 'TUSD')} TUSD, "
         f"{sum(1 for b in burns if b['token'] == 'ETH')} ETH; {sum(1 for b in burns if not b['private'])} public). "
         "Each goes to its own fresh Sepolia address (`$W/keys/volume-burn/burn-NN`, keystores; only addresses recorded).")
L.append("")
L.append("| # | burn | wallet | kind | token | amount | LEZ transaction | LEZ block | Sepolia recipient | burn counter | at release (fees in force at the burn) |")
L.append("|---|---|---|---|---|---|---|---|---|---|---|")
for i, b in enumerate(burns, 1):
    L.append(f"| {i} | {b['name']} | {b['wallet']} | {'private' if b['private'] else 'public'} | {b['token']} | {b['amount']} | "
             f"`{b['lez_tx']}` | {b['lez_block']} | {b['recipient_name']} `{b['recipient']}` | {b['burn_counter']} | "
             f"via a relayer {b['release_via_relayer']} (relay fee {b['relay_fee']}); self-sent {b['release_self']} |")
L.append("")
L.append("## The wallets that release (`ferrata release`)")
L.append("")
for k, (desc, d) in WALLETS.items():
    n = sum(1 for b in burns if b["wallet"] == k)
    L.append(f"- **{k}**, {desc}, {n} burn{"s" if n != 1 else ""}: `--seed {d}/seed.txt --lez-wallet {d}/lez-wallet --lez-password-file {d}/lez.pass`")
L.append("")
L.append("`ferrata --json recover` with either wallet lists its burns and whether each is released (the burn counters "
         "above, note r and COut below). The private burns' holder is the wallet's private /0; R's one public burn is "
         "from its public /0 `5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno`.")
moved = [b for b in burns if b.get("first_seen_block") is not None]
if moved:
    L.append("")
    L.append("## Re-included by the sequencer")
    L.append("")
    L.append("The testnet's sequencer replaced its newest blocks after these burns were first read in a block; each "
             "transaction (same hash) is applied in the block given above, as re-read by `bin/remark.py`:")
    L.append("")
    for b in moved:
        L.append(f"- {b['name']}: first read in block {b['first_seen_block']}, now in block {b['lez_block']} "
                 f"(hash `{b['block_hash']}`, re-read {b['rechecked_utc']})")
L.append("")
L.append("## Machine-readable (the same burns)")
L.append("")
L.append("```json")
L.append(json.dumps({"written_utc": now, "final": final and len(burns) == 18, "B": B, "burns": burns}, indent=1))
L.append("```")
L.append("")
L.append("Settings for every `ferrata` command and the vault: `out/run022/handoff.md` (unchanged). This lane used `ferrata` "
         "at 1f59cb56 (`out/volume/raw/bin.sha256`). Sepolia reads: https://rpc.sepolia.ethpandaops.io and "
         "https://eth-sepolia.api.onfinality.io/public (publicnode refused eth_getLogs over the vault's range on 22 Dec: "
         "\"pruned history unavailable\").")
tmp = os.path.join(O, ("handoff.md" if final else "handoff-draft.md") + f".tmp{os.getpid()}")
open(tmp, "w").write("\n".join(L) + "\n")
os.replace(tmp, os.path.join(O, "handoff.md" if final else "handoff-draft.md"))
print(f"{'handoff.md' if final else 'handoff-draft.md'}: {len(burns)} burns, B {B}")
