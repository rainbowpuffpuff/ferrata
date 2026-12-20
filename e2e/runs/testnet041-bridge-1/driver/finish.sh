#!/usr/bin/env bash
# run022: after B2 (or at any point, re-runnable): the balances for the handoff, every transaction re-read
# (txs.py), handoff.md and the record's README (handoff.py, readme.py), then the record (record.sh).
# Read-only on every network: balances (getAccountBalance, eth_getBalance), the transactions' re-reads.
set -uo pipefail
. $W/out/run022/bin/lib.sh
cd "$O" || exit 1
# balances: the Sepolia relayer, the recipient's public /0 (the Echo payer), payer-022, the gas-drop relayer's public /0
rel_eth="$(cast balance 0x727d18759b2F120e228275D00a9690450E896cfD --ether --rpc-url $SEPOLIA_RPC 2>/dev/null)"; sleep 1
[ -n "$rel_eth" ] || rel_eth="$(cast balance 0x727d18759b2F120e228275D00a9690450E896cfD --ether \
  --rpc-url https://ethereum-sepolia-rpc.publicnode.com 2>/dev/null)"   # when ethpandaops refuses (429)
lezbal() { curl -s -A curl/8 -H 'Content-Type: application/json' "$URL" \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getAccountBalance\",\"params\":[\"$1\"]}" \
  | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("result",""))' 2>/dev/null; sleep 0.6; }
rpub="$(lezbal 5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno)"
payer="$(lezbal ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb)"
gpub="$(lezbal CX7YkKmFptwNn1Ep9Vuo48fYyPgWocQbTkc37C2peWWd)"
python3 -I - "$rel_eth" "$rpub" "$payer" "$gpub" > raw/balances-handoff.json <<'EOF'
import json, sys, datetime
a = sys.argv[1:]
print(json.dumps({"read_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "sepolia_relayer_eth": a[0], "recipient_public0_lez": a[1], "payer_lez": a[2],
                  "gasdrop_public0_lez": a[3]}))
EOF
cat raw/balances-handoff.json
python3 -I bin/txs.py "$O" > raw/transactions.tsv.new && mv raw/transactions.tsv.new raw/transactions.tsv \
  || echo "txs.py failed: raw/transactions.tsv left as it was"
python3 -I bin/handoff.py "$O" "$WT" > handoff.md
python3 -I bin/readme.py "$O" "$WT" > raw/README.md
echo "transactions: $(($(wc -l < raw/transactions.tsv) - 1)); not applied/success: $(awk -F'\t' 'NR>1 && $6!="applied" && $6!="success"' raw/transactions.tsv | wc -l)"
bash bin/record.sh
