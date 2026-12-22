#!/usr/bin/env bash
# volume: verify-testnet041.py on the volume record with the bridge record (reads only, public endpoints), then the
# leak scan, as out/freezes2/bin/check.sh runs them (outputs under out/volume/raw/). The block cache is this lane's own,
# seeded once with a reflink copy of freezes2's (public chain data).
#   bash check.sh            the default range (from the records' first LEZ block)
#   VERIFY_ARGS=... TAG=...  extra options and another output name
set -uo pipefail
W=$W; WT=$V/wt-testnet041-volume; O=$W/out/volume/raw
R0=$V/risc0-home-lez/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu/r0vm
TAG="${TAG:-volume}"; CACHE=$W/tmp/volume/cache-pub
[ -d "$CACHE" ] || cp -a --reflink=auto $W/tmp/freezes2/cache-pub "$CACHE"
RECORDS="$WT/e2e/runs/testnet041-volume-1 $WT/e2e/runs/testnet041-bridge-1"
cd "$WT" || exit 1
export TMPDIR=$W/tmp/volume
nice -n 5 python3 -I scripts/verify-testnet041.py $RECORDS --expect-delta 39660 \
  --binaries $W/out/builder/programs --r0vm "$R0" --cache "$CACHE" --l1-max 12 \
  --sepolia-rpc https://rpc.sepolia.ethpandaops.io --sepolia-rpc https://ethereum-sepolia-rpc.publicnode.com \
  --sepolia-rpc https://eth-sepolia.api.onfinality.io/public \
  --json "$O/verify-$TAG.json" ${VERIFY_ARGS:-} > "$O/verify-$TAG.txt" 2>&1
echo "exit=$? $(date -u +%FT%TZ)" >> "$O/verify-$TAG.txt"
nice -n 5 python3 -I scripts/leakscan-testnet041.py $RECORDS --cache "$CACHE" \
  --vault 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 --out "$O/leakscan-$TAG" \
  --keys $W/keys/rfp022 --day1 $W/tmp/volume/bin/ferrata-day1 ${LEAK_ARGS:-} \
  > "$O/leakscan-$TAG.txt" 2>&1
echo "exit=$? $(date -u +%FT%TZ)" >> "$O/leakscan-$TAG.txt"
