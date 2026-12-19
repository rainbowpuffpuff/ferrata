#!/usr/bin/env bash
# finality-live.sh: rule (A)'s finality view against our own node, live. Reads our node (127.0.0.1:8080: /chain/fork,
# /cryptarchia/info, /time/info, /channel/04..04, its block stream) and three LEZ blocks from the public testnet RPC
# (three paced getBlockRange calls of one block each). Picks, from the channel ops indexed by l1scan.py
# (raw/l1scan-c, raw/l1scan-d), the last LEZ block inscribed at or before the node's last irreversible slot, the
# first one after it, and the newest; prints each block's finality view. Sends nothing. Writes runs/finality-live/.
set -euo pipefail
cd $W/out/rulea
TOOL=$V/wt-testnet041-rulea/checkpoint/target/release/ferrata_rule_a
NODE=http://127.0.0.1:8080; RPC=https://testnet.lez.logos.co; CH=$(printf '04%.0s' {1..32})
D=runs/finality-live; rm -rf "$D"; mkdir -p "$D"
"$TOOL" node --node "$NODE" --channel "$CH" --out "$D/node-view" > "$D/node.out"
LIB=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["cryptarchia_info"]["lib_slot"])' "$D/node-view/cryptarchia-info.json")
read -r F SF N SN Z SZ < <(python3 -I - "$LIB" raw/l1scan-c/ops.jsonl raw/l1scan-d/ops.jsonl <<'PY'
import json, sys
lib = int(sys.argv[1]); ins = []
for f in sys.argv[2:]:
    ins += [o for o in map(json.loads, open(f)) if o.get("opcode") == 17]
b = max((o for o in ins if o["slot"] <= lib), key=lambda o: o["slot"])
a = min((o for o in ins if o["slot"] > lib), key=lambda o: o["slot"])
z = max(ins, key=lambda o: o["slot"])
print(b["lez"], b["slot"], a["lez"], a["slot"], z["lez"], z["slot"])
PY
)
echo "node lib_slot $LIB: last final LEZ $F (slot $SF), first not final LEZ $N (slot $SN), newest indexed LEZ $Z (slot $SZ)" | tee "$D/summary.txt"
for p in "$F:$SF" "$N:$SN" "$Z:$SZ"; do
  id=${p%%:*}; s=${p##*:}
  "$TOOL" l1 --node "$NODE" --slot-from $((s - 1)) --slot-to $((s + 1)) --out "$D/l1" > /dev/null
  "$TOOL" lez-blocks --rpc "$RPC" --from "$id" --to "$id" --out "$D/lez-$id" > /dev/null
  "$TOOL" finality --lez "$D/lez-$id/blocks.txt" --l1 "$D/l1" --node-view "$D/node-view" --block "$id" > "$D/finality-$id.json"
  python3 -I -c 'import json,sys; v=json.load(open(sys.argv[1])); print(sys.argv[2], json.dumps({k: v[k] for k in v if k != "inscriptions"}), "inscriptions", [(i.get("slot"), str(i.get("signer"))[:10]) for i in v["inscriptions"]])' "$D/finality-$id.json" "LEZ $id:" | tee -a "$D/summary.txt"
  sleep 1
done
