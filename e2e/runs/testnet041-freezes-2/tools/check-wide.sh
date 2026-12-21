#!/usr/bin/env bash
# freezes2: two wider runs beside check.sh's (reads only, public endpoints, the same cache):
# - verify-testnet041.py with --margin 6: the scan then starts at block 25279, so T1 (block 25280, a CLI transfer: no
#   stage result names its block) is read too, by recorded-txs and bridge-lez;
# - the leak scan from block 22191 (bridge-1's first LEZ block 22241, less the default margin 50): bridge-1's claims are
#   then in the scanned blocks, so its `links` part has deposit and claim pairs to compare (check.sh's own range,
#   from 25235, holds no pair: the refused burn has no release).
set -uo pipefail
W=${W:?W: the workspace}; WT=$V/wt-freezes2; O=$W/out/freezes2/raw
CACHE=$W/tmp/freezes2/cache-pub
RECORDS="$WT/e2e/runs/testnet041-freezes-2 $WT/e2e/runs/testnet041-bridge-1"
cd "$WT"
nice -n 5 python3 -I scripts/verify-testnet041.py $RECORDS --expect-delta 39660 --margin 6 \
  --only network --only recorded-txs --only bridge-lez --cache "$CACHE" \
  --sepolia-rpc https://ethereum-sepolia-rpc.publicnode.com --sepolia-rpc https://rpc.sepolia.ethpandaops.io \
  --json "$O/verify-freezes2-margin6.json" > "$O/verify-freezes2-margin6.txt" 2>&1
echo "exit=$? $(date -u +%FT%TZ)" >> "$O/verify-freezes2-margin6.txt"
nice -n 5 python3 -I scripts/leakscan-testnet041.py $RECORDS --cache "$CACHE" --from-block 22191 \
  --vault 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 --out "$O/leakscan-freezes2-from22191" \
  --keys $W/keys/rfp022 --keys $W/keys/rfp022-roles --day1 $W/tmp/freezes2/bin/ferrata-day1 \
  > "$O/leakscan-freezes2-from22191.txt" 2>&1
echo "exit=$? $(date -u +%FT%TZ)" >> "$O/leakscan-freezes2-from22191.txt"
