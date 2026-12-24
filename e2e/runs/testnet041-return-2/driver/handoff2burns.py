#!/usr/bin/env python3
"""handoff2burns.py HANDOFF OUT.tsv --rpc URL --vault VA [--draft]

Turns the volume lane's handoff (out/volume/handoff.md: a Markdown file with a ```json block under "Machine-readable")
into the driver's burns.tsv, one row per burn:

  name kind token amount denomIndex lezTx lezBlock recipient seed lezWallet lezPass counter

- token: the token's address (ETH = the zero address); amount: base units; denomIndex: the index of the amount in the
  vault's denominations of that token (tokenConfig, read with cast from Sepolia: read only);
- seed, lezWallet, lezPass: the releasing wallet's files, from the handoff's "The wallets that release" list (paths only;
  the files are never opened here);
- counter: the wallet's burn counter (`ferrata release --burn COUNTER`).

Refuses (exit 1) a handoff that is not final (unless --draft), a burn whose amount is no denomination, two burns to the
same recipient, two burns with the same name, or a wallet the list does not name. Prints a summary line.
"""
import json
import re
import subprocess
import sys

CAST = "$FW/home/.foundry/bin/cast"
ETH0 = "0x0000000000000000000000000000000000000000"


def opt(name, default=None):
    a = sys.argv
    return a[a.index(name) + 1] if name in a else default


def denominations(rpc, vault, token):
    out = subprocess.run([CAST, "call", vault, "tokenConfig(address)(bool,bool,uint256,uint256,uint256[])", token,
                          "--rpc-url", rpc], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        sys.exit(f"tokenConfig({token}): {out.stderr.strip()[:300]}")
    lines = out.stdout.strip().splitlines()
    if lines[0].strip() != "true":
        sys.exit(f"{token} is not registered in the vault")
    last = re.sub(r"\[[0-9.e+]+\]", "", lines[-1])
    return [int(x) for x in re.findall(r"\b\d+\b", last)]


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    rpc, vault = opt("--rpc"), opt("--vault")
    if not rpc or not vault:
        sys.exit("--rpc and --vault are needed")
    text = open(src).read()
    m = re.search(r"```json\s*\n(.*?)\n```", text, re.S)
    if not m:
        sys.exit("no ```json block in the handoff")
    doc = json.loads(m.group(1))
    if doc.get("final") is not True and "--draft" not in sys.argv:
        sys.exit("the handoff says final: %r (not final); --draft to convert it anyway" % doc.get("final"))
    wallets = {}
    for w in re.finditer(r"^- \*\*(\w+)\*\*[^\n`]*`--seed (\S+) --lez-wallet (\S+) --lez-password-file (\S+?)`", text, re.M):
        wallets[w.group(1)] = (w.group(2), w.group(3), w.group(4))
    burns = doc["burns"]
    dens = {}
    rows, names, rcpts = [], set(), set()
    for b in burns:
        name = b["name"]
        if name in names:
            sys.exit(f"burn name {name} repeats")
        names.add(name)
        rc = b["recipient"].lower()
        if rc in rcpts:
            sys.exit(f"recipient {b['recipient']} repeats ({name})")
        rcpts.add(rc)
        tok = b["token_address"]
        if tok.lower() not in dens:
            dens[tok.lower()] = denominations(rpc, vault, tok)
        amt = int(b["base_units"])
        if amt not in dens[tok.lower()]:
            sys.exit(f"{name}: {amt} is no denomination of {tok} {dens[tok.lower()]}")
        if b["wallet"] not in wallets:
            sys.exit(f"{name}: wallet {b['wallet']} is not in the handoff's list of wallets ({sorted(wallets)})")
        seed, wal, pw = wallets[b["wallet"]]
        ctr = b.get("burn_counter")
        rows.append([name, "private" if b["private"] else "public", tok, str(amt), str(dens[tok.lower()].index(amt)),
                     b["lez_tx"], str(int(b["lez_block"])), b["recipient"], seed, wal, pw,
                     "" if ctr is None else str(int(ctr))])
    cols = "name kind token amount denomIndex lezTx lezBlock recipient seed lezWallet lezPass counter".split()
    with open(dst + ".tmp", "w") as f:
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join(r) + "\n")
    import os
    os.replace(dst + ".tmp", dst)
    kinds = {}
    for r in rows:
        k = ("ETH" if r[2].lower() == ETH0 else "token") + "/" + r[1] + "/d" + r[4]
        kinds[k] = kinds.get(k, 0) + 1
    print(json.dumps({"burns": len(rows), "final": doc.get("final"), "B": doc.get("B"),
                      "maxLezBlock": max(int(r[6]) for r in rows) if rows else None,
                      "kinds": kinds, "wallets": sorted({r[9] for r in rows}), "out": dst}))


if __name__ == "__main__":
    main()
