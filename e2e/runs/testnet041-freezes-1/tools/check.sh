#!/usr/bin/env bash
# freezes (wave 5): verify-testnet041.py on the freezes record with the bridge record (reads only, public endpoints),
# then the leak scan, as out/pushprep/bin/check.sh runs them (TAG=freezes; outputs under out/freezes/raw/). The block
# cache is this lane's own, seeded once with a reflink copy of the verify lane's.
set -uo pipefail
W=${W:?W: the workspace}; WT=$V/wt-freezes; O=$W/out/freezes/raw
R0=$V/risc0-home-lez/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu/r0vm
TAG="${TAG:-freezes}"; CACHE=$W/tmp/freezes/cache-pub
[ -d "$CACHE" ] || cp -a --reflink=auto $W/tmp/verify/cache-pub "$CACHE"
RECORDS="$WT/e2e/runs/testnet041-freezes-1 $WT/e2e/runs/testnet041-bridge-1"
cd "$WT"
nice -n 5 python3 -I scripts/verify-testnet041.py $RECORDS --expect-delta 39660 \
  --binaries $W/out/builder/programs --r0vm "$R0" --cache "$CACHE" --l1-max 12 \
  --sepolia-rpc https://ethereum-sepolia-rpc.publicnode.com --sepolia-rpc https://rpc.sepolia.ethpandaops.io \
  --json "$O/verify-$TAG.json" ${VERIFY_ARGS:-} > "$O/verify-$TAG.txt" 2>&1
echo "exit=$? $(date -u +%FT%TZ)" >> "$O/verify-$TAG.txt"
nice -n 5 python3 -I scripts/leakscan-testnet041.py $RECORDS --cache "$CACHE" \
  --vault 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 --out "$O/leakscan-$TAG" \
  --keys $W/keys/rfp022 --keys $W/keys/rfp022-roles --day1 $W/tmp/freezes/bin/ferrata-day1 \
  > "$O/leakscan-$TAG.txt" 2>&1
echo "exit=$? $(date -u +%FT%TZ)" >> "$O/leakscan-$TAG.txt"
