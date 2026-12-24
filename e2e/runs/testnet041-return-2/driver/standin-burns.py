#!/usr/bin/env python3
"""standin-burns.py OUTDIR CONFIG_ID VAULT TOKEN RELAYER

STAND-IN burns for the return2 rehearsal (no LEZ, no wallet, test values from public seeds): 2 "old" burns of 0.001 ETH
in stand-in block 2 (the parent's, released by an earlier checkpoint), then 18 new burns in block 5, each to its own
recipient: r01..r09 ETH, r10..r18 the stand-in vault's test token TOKEN (6 decimals); denomination 0 except r09
(ETH 0.01) and r18 (token 1000), so that a release with denomIndex 1 is rehearsed too.

Each burn's note is the bridge core's (ferrata-bridge-core/src/outbound.rs): COut = sha256("ferrata/Cout/v1" ‖ sOut ‖
chainId:u256 ‖ vault ‖ recipient), leaf = sha256(0x02 ‖ BURN_TAG ‖ configId ‖ burnIndex:u64 ‖ token ‖ amount:u256 ‖
COut ‖ r), the burn tree of depth 32 (node = sha256(0x01 ‖ l ‖ r), empty leaf 0^32). r and sOut are seeded test values
(sha256 of a label), memo and mac test values (the checkpoint and release guests do not read them).

Writes OUTDIR/burns.json (`ferrata_rule_a standin --burns`, `ferrata-e2e crown-release --burns`: config_id, burn_count,
burn_root, burns with "block") and OUTDIR/notes.json (crown-release's list form: name, r, s_out, recipient, relayer,
relay_fee, token, amount, denomIndex) and OUTDIR/plan.tsv (name, token, denomIndex, amount, recipient, burn index).
`ferrata_rule_a standin` and crown-release recompute every leaf and the root and refuse on any difference.
"""
import hashlib, json, os, sys

if len(sys.argv) != 6:
    sys.exit(__doc__)
out, cid, vault, token, relayer = sys.argv[1:]
H = lambda *p: hashlib.sha256(b"".join(p)).digest()
hx = lambda b: "0x" + b.hex()
CHAIN = (11155111).to_bytes(32, "big")
BURN_TAG = bytes.fromhex("93474c5ad2f57f5fc610ad22e3f6d50e51b98a4c0eb611dde536a7317c0e8cf2")
cid_b, vault_b = bytes.fromhex(cid[2:]), bytes.fromhex(vault[2:])
ETH = "0x" + "00" * 20
ETH_D = [10**15, 10**16, 10**17]           # the vault's ETH denominations (wei)
ETH_FEE = [2 * 10**12, 2 * 10**13, 2 * 10**14]
TOK_D = [10**8, 10**9, 10**10]             # the test token's (6 decimals): 100, 1000, 10000
TOK_FEE = [250000, 2500000, 25000000]


def leaf(k, tok, amount, c_out, r):
    return H(b"\x02", BURN_TAG, cid_b, k.to_bytes(8, "big"), bytes.fromhex(tok[2:]), amount.to_bytes(32, "big"), c_out, r)


def root(leaves):
    z = [b"\x00" * 32]
    for _ in range(32):
        z.append(H(b"\x01", z[-1], z[-1]))
    level = list(leaves)
    for h in range(32):
        if len(level) % 2:
            level.append(z[h])
        level = [H(b"\x01", level[i], level[i + 1]) for i in range(0, len(level), 2)] or [z[h + 1]]
    return level[0]


plan = [("old-1", ETH, 0, 2), ("old-2", ETH, 0, 2)]
plan += [(f"r{i:02d}", ETH, 1 if i == 9 else 0, 5) for i in range(1, 10)]
plan += [(f"r{i:02d}", token, 1 if i == 18 else 0, 5) for i in range(10, 19)]
burns, notes, rows, leaves = [], [], [], []
for k, (name, tok, d, block) in enumerate(plan):
    seed = f"ferrata return2 stand-in {name}".encode()
    r, s_out = H(seed, b" r"), H(seed, b" s_out")
    recipient = H(seed, b" recipient")[12:]
    amount = (ETH_D if tok == ETH else TOK_D)[d]
    c_out = H(b"ferrata/Cout/v1", s_out, CHAIN, vault_b, recipient)
    lf = leaf(k, tok, amount, c_out, r)
    leaves.append(lf)
    burns.append({"burn_index": k, "block": block, "origin": "STAND-IN", "name": name, "r": hx(r),
                  "memo": hx(H(seed, b" memo")[:20]), "mac": hx(H(seed, b" mac")[:16]), "token": tok,
                  "amount": hx(amount.to_bytes(32, "big")), "c_out": hx(c_out), "leaf": hx(lf)})
    if not name.startswith("old"):
        fee = (ETH_FEE if tok == ETH else TOK_FEE)[d]
        notes.append({"name": name, "r": hx(r), "s_out": hx(s_out), "recipient": hx(recipient), "relayer": relayer,
                      "relay_fee": hx(fee.to_bytes(32, "big")), "token": tok, "amount": hx(amount.to_bytes(32, "big")),
                      "denomIndex": d})
        rows.append([name, tok, str(d), str(amount), hx(recipient), str(k)])
label = "STAND-IN: synthetic burns for the return2 rehearsal (seeded test values), not from LEZ blocks"
os.makedirs(out, exist_ok=True)
json.dump({"label": label, "config_id": cid, "burn_count": len(burns), "burn_root": hx(root(leaves)), "burns": burns},
          open(f"{out}/burns.json", "w"), indent=1)
json.dump({"label": label, "burns": notes}, open(f"{out}/notes.json", "w"), indent=1)
with open(f"{out}/plan.tsv", "w") as f:
    f.write("name\ttoken\tdenomIndex\tamount\trecipient\tburnIndex\n")
    for row in rows:
        f.write("\t".join(row) + "\n")
print(f"{len(burns)} stand-in burns ({len(notes)} to release), root {hx(root(leaves))}")
