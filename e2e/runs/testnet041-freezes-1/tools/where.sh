#!/usr/bin/env bash
# freezes (wave 5): where the run's LEZ transactions are now, read from the blocks themselves (not from the sequencer's
# getTransaction index, which lost the ETH lift after the 01:11Z replacement). Reads blocks FROM..head with
# scripts/lez-read.py (read-only; one block a second), then prints one JSON line per transaction of raw/recheck/lez-hashes.txt:
# its block, position, outcome, fee, the block's hash and Bedrock status.
#   where.sh FROM [TAG]      -> raw/where/TAG/block-N.json and raw/where/TAG/where.jsonl
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
FROM=${1:?FROM block}; TAG=${2:-$(date -u +%Y%m%dT%H%M%SZ)}
WT=$V/wt-freezes
D="$O/raw/where/$TAG"; mkdir -p "$D"
head=$(python3 -I "$WT/scripts/lez-read.py" --lez "$LEZ_RPC" --json head | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["block"])')
echo "head $head at $(now)" > "$D/head.txt"
for n in $(seq "$FROM" "$head"); do
  python3 -I "$WT/scripts/lez-read.py" --lez "$LEZ_RPC" --json block "$n" > "$D/block-$n.json"; sleep 1
done
python3 -I - "$D" "$O/raw/recheck/lez-hashes.txt" <<'EOF' | tee "$D/where.jsonl"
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
EOF
