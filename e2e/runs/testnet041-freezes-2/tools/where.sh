#!/usr/bin/env bash
# freezes2: where this lane's LEZ transactions are, read from the blocks themselves (scripts/lez-read.py, read-only, one
# block a second), as out/freezes/bin/where.sh does: blocks FROM..head, then one JSON line per hash of raw/reads/lez-hashes.txt.
#   where.sh FROM [TAG]   -> raw/where/TAG/block-N.json and raw/where/TAG/where.jsonl
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
FROM=${1:?FROM block}; TAG=${2:-$(date -u +%Y%m%dT%H%M%SZ)}
D="$O/raw/where/$TAG"; mkdir -p "$D"
head=$(python3 -I "$WT/scripts/lez-read.py" --lez "$LEZ_RPC" --json head | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["block"])')
echo "head $head at $(now)" > "$D/head.txt"
for n in $(seq "$FROM" "$head"); do
  python3 -I "$WT/scripts/lez-read.py" --lez "$LEZ_RPC" --json block "$n" > "$D/block-$n.json"; sleep 1
done
python3 -I - "$D" "$O/raw/reads/lez-hashes.txt" <<'PY' | tee "$D/where.jsonl"
import json, sys
from pathlib import Path
d, hashes = Path(sys.argv[1]), Path(sys.argv[2]).read_text().split()
blocks = sorted((json.loads(f.read_text()) for f in d.glob("block-*.json")), key=lambda b: b["block"])
for h in hashes:
    hit = [(b, i, t) for b in blocks for i, t in enumerate(b["transactions"]) if t["hash"] == h]
    if not hit:
        print(json.dumps({"tx": h, "block": None, "state": f"in none of blocks {blocks[0]['block']}-{blocks[-1]['block']}"}))
        continue
    for b, i, t in hit:
        print(json.dumps({"tx": h, "block": b["block"], "pos": i, "outcome": t["outcome"], "fee": t["fee"],
                          "signers": t["signers"], "nonces": t["nonces"], "block_hash": "0x" + b["hash"],
                          "hash_ok": b["hash_ok"], "block_time_utc": b["time_utc"], "bedrock": b["bedrock_status"]}))
PY
