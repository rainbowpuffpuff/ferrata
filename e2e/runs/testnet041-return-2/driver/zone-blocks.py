#!/usr/bin/env python3
"""zone-blocks.py FROM TO OUTDIR [--pace-ms 1000] [--no-fetch] [--extra FILE]...

LEZ blocks FROM..=TO of the public testnet as `ferrata_rule_a` reads them (OUTDIR/blocks.txt, `id hex` lines, the
block bytes with the status byte last), taken first from the Finalized caches other lanes keep (read only):
  tmp/verify/cache-pub/lez-blocks/, tmp/rivals/cache-early/lez-blocks/   (NNNNNN/ID.b64, base64 of the served bytes)
then from my own cache of Finalized blocks (tmp/return2/lez-cache/, same layout; only blocks whose status byte is 2,
Finalized, are kept there), and the rest from the testnet's RPC with `ferrata_rule_a lez-blocks` (paced, at least
--pace-ms between calls: the shared RPC gets at most one call a second; halved on the 10 MiB refusal). A block that
is not Finalized is never cached and is read again next time.

--extra FILE: a blocks.txt another run read (read only; any status byte: the hash leaves it out), used where no
Finalized copy is cached; e.g. the first checkpoint's final input blocks (out/returnrun/run/final/lez/blocks.txt).

`ferrata_rule_a build` checks every block: parsed, re-hashed, linked to the one before. This script only gathers them.
Prints one summary line: counts by source, bytes, the RPC calls made. Exit 1 if a block is missing at the end.
"""
import base64, os, subprocess, sys, json

W = "$W"
CACHES = [f"{W}/tmp/verify/cache-pub/lez-blocks", f"{W}/tmp/rivals/cache-early/lez-blocks"]
MINE = f"{W}/tmp/return2/lez-cache"
TOOL = os.environ.get("TOOL", f"{W}/out/return2/tools/ferrata_rule_a")
RPC = os.environ.get("LEZ_RPC", "https://testnet.lez.logos.co")

args = sys.argv[1:]
if len(args) < 3:
    sys.exit(__doc__)
lo, hi, out = int(args[0]), int(args[1]), args[2]
pace = 1000
if "--pace-ms" in args:
    pace = int(args[args.index("--pace-ms") + 1])
fetch = "--no-fetch" not in args
extras = [args[i + 1] for i, a in enumerate(args) if a == "--extra"]
os.makedirs(out, exist_ok=True)


def path(base, i):
    return f"{base}/{i // 1000:06d}/{i}.b64"


blocks, src = {}, {}
# Finalized copies first (their bytes can no longer change); an extra file's block (read by another run, maybe while
# still Pending) only where no Finalized copy is cached.
for i in range(lo, hi + 1):
    for base, name in [(c, "cache") for c in CACHES] + [(MINE, "mine")]:
        p = path(base, i)
        if os.path.exists(p):
            b = base64.b64decode(open(p).read())
            if b and b[-1] == 2:
                blocks[i], src[i] = b, name
                break
for e in extras:
    for line in open(e):
        i, h = line.split()
        i = int(i)
        if lo <= i <= hi and i not in blocks:
            blocks[i], src[i] = bytes.fromhex(h), "extra"

missing = [i for i in range(lo, hi + 1) if i not in blocks]
calls, refused = 0, 0
if missing and fetch:
    # contiguous runs of missing ids, each read with the tool (its own pacing and halving)
    runs, a = [], missing[0]
    for x, y in zip(missing, missing[1:] + [None]):
        if y != x + 1:
            runs.append((a, x))
            a = y
    tmp = f"{out}/.fetch"
    for a, b in runs:
        r = subprocess.run([TOOL, "lez-blocks", "--rpc", RPC, "--from", str(a), "--to", str(b), "--out", tmp,
                            "--pace-ms", str(pace), "--range", "256"], capture_output=True, text=True)
        if r.returncode != 0:
            print(f"lez-blocks {a}..{b} failed: {r.stderr.strip()[-400:]}", file=sys.stderr)
            continue
        line = (r.stdout.strip().splitlines() or [""])[-1]
        try:
            calls += int(line.split(" calls")[0].split(", ")[-1])
        except Exception:
            pass
        for l in open(f"{tmp}/blocks.txt"):
            i, h = l.split()
            i, b2 = int(i), bytes.fromhex(h)
            blocks[i], src[i] = b2, "rpc"
            if b2[-1] == 2:  # Finalized: keep in my cache
                p = path(MINE, i)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                if not os.path.exists(p):
                    with open(p + ".tmp", "w") as f:
                        f.write(base64.b64encode(b2).decode())
                    os.replace(p + ".tmp", p)

missing = [i for i in range(lo, hi + 1) if i not in blocks]
with open(f"{out}/blocks.txt.tmp", "w") as f:
    for i in sorted(blocks):
        f.write(f"{i} {blocks[i].hex()}\n")
os.replace(f"{out}/blocks.txt.tmp", f"{out}/blocks.txt")
by = {}
for i in src.values():
    by[i] = by.get(i, 0) + 1
status = {}
for b in blocks.values():
    status[b[-1]] = status.get(b[-1], 0) + 1
summary = {"from": lo, "to": hi, "blocks": len(blocks), "bytes": sum(len(b) for b in blocks.values()),
           "sources": by, "statusBytes": status, "rpcCalls": calls, "missing": len(missing),
           "firstMissing": missing[:5]}
json.dump(summary, open(f"{out}/zone-blocks.json", "w"))
print(json.dumps(summary))
sys.exit(1 if missing else 0)
