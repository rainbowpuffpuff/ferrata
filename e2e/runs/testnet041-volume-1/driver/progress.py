#!/usr/bin/env python3
"""volume: out/volume/progress.json from the queues' done markers (state/done/*.json) and the gates (state/gate/*).
Written whole, then moved into place. Read by the lane return2."""
import datetime, glob, json, os

O = "$W/out/volume"
S = os.path.join(O, "state")
rcp = dict(l.split() for l in open(os.path.join(O, "raw", "burn-recipients.tsv")) if l.strip())
done = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(S, "done", "*.json")))]
burns, claims, other = [], [], []
for d in done:
    if d["kind"] in ("burn", "pburn"):
        tok, amt, who = d["args"][0], d["args"][1], d["args"][2]
        burns.append({"name": d["name"], "wallet": d["wallet"], "private": d["kind"] == "burn", "token": tok,
                      "amount": amt, "recipient_name": who, "recipient": rcp.get(who), "lez_tx": d["tx"],
                      "lez_block": d["block"], "fee": d.get("fee")})
    elif d["kind"] == "claim":
        claims.append({"name": d["name"], "wallet": d["wallet"], "leaf": int(d["args"][0]), "lez_tx": d["tx"],
                       "lez_block": d["block"]})
    else:
        other.append({"name": d["name"], "wallet": d["wallet"], "kind": d["kind"], "lez_tx": d["tx"], "lez_block": d["block"]})
gates = {}
for g in sorted(glob.glob(os.path.join(S, "gate", "*"))):
    try:
        gates[os.path.basename(g)] = json.load(open(g))
    except Exception:
        gates[os.path.basename(g)] = open(g).read().strip()
burns.sort(key=lambda b: b["lez_block"])
out = {
    "updated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "deposits": {"count": 18, "made_by": "the other coordinator session (out/trips)", "source": "out/trips/raw/deposits.log",
                 "sepolia_blocks": "12389292-12389311", "vault_leaves": 20},
    "import": gates.get("import"),
    "claims_done": len(claims), "claims_planned": 18,
    "burns_done": len(burns), "burns_planned": 18,
    "tusd_burns_done": sum(1 for b in burns if b["token"] == "TUSD"),
    "B_so_far": max((b["lez_block"] for b in burns), default=None),
    "last_burn_done": len(burns) == 18,
    "burns": burns, "claims": sorted(claims, key=lambda c: c["lez_block"]), "other": other,
}
tmp = os.path.join(O, "progress.json.tmp")
open(tmp, "w").write(json.dumps(out, indent=1) + "\n")
os.replace(tmp, os.path.join(O, "progress.json"))
print(f"progress: {len(claims)} claims, {len(burns)} burns, B so far {out['B_so_far']}")
