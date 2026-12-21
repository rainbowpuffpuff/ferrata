#!/usr/bin/env bash
# freezes (wave 5): the record e2e/runs/testnet041-freezes-1 in the worktree wt-freezes, rebuilt from run/ and raw/:
# record.py (the raw outputs, transactions.tsv, actions.tsv), tools/ (this lane's scripts; this machine's paths become
# $W, $V, $FW), the README (kept in record-src/), the verifier's and the leak scan's outputs, then the key check
# (ferrata-day1 secrets-check over run-022's LEZ keys, by path) and the scrub, both written to scrub.txt.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
WT=$V/wt-freezes; NAME=testnet041-freezes-1; R="$WT/e2e/runs/$NAME"
python3 -I "$HERE/record.py" "$R" "$RUN" "$RAW"
mkdir -p "$R/tools" "$R/checks"
for f in env.sh sepolia.sh lez.sh cli.sh build.sh where.sh check.sh assemble.sh record.py summaries.py b58.py errname.py; do
  cp "$HERE/$f" "$R/tools/$f"
done
cp "$O/record-src/ferrata-day1.sha256" "$R/tools/ferrata-day1.sha256"   # the signing build and the committed one
VD=${WT%/wt-freezes}   # the copies name the workspace W and the checkout V by their variables only
sed -i "s|^W=$W;|W=\${W:?W: the workspace};|; s|export V=$VD\$|export V|" "$R"/tools/*.sh
for f in "$RAW"/verify-freezes{,-0111Z}.{txt,json} "$RAW"/leakscan-freezes{,-0111Z}.txt; do
  [ -f "$f" ] && cp "$f" "$R/checks/"
done
[ -f "$O/record-src/README.md" ] && cp "$O/record-src/README.md" "$R/README.md"
MAPS=(--map $W/='$W/' --map $V/='$V/' --map $FW/='$FW/')
run() { local rc=0; "$@" 2>&1 || rc=$?; echo "(exit $rc)"; echo; }
seccheck() { ( . $V/env.sh; exec "$W/tmp/freezes/bin/ferrata-day1" secrets-check --keys "$1" --dir "$R" ); }
scrub() { ( cd "$WT" && exec python3 -I scripts/scrub_records.py "$@" "e2e/runs/$NAME" "${MAPS[@]}" ); }
{
  for k in rfp022 rfp022-roles; do
    echo "\$ ferrata-day1 secrets-check --keys \$W/keys/$k --dir RECORD"; run seccheck "$W/keys/$k"
  done
  echo "\$ python3 -I scripts/scrub_records.py RECORD --map …=\$W/ --map …=\$V/ --map …=\$FW/"; run scrub
  echo "\$ python3 -I scripts/scrub_records.py --check-only RECORD --map …=\$W/ --map …=\$V/ --map …=\$FW/"; run scrub --check-only
} > "$O/raw/scrub.txt"
cp "$O/raw/scrub.txt" "$R/scrub.txt"
scrub --check-only
cat "$R/scrub.txt"
