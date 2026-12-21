#!/usr/bin/env bash
# freezes2: the record e2e/runs/testnet041-freezes-2 in the worktree wt-freezes2, rebuilt from run/ and raw/ as
# out/freezes/bin/assemble.sh makes testnet041-freezes-1: record.py (the raw outputs, transactions.tsv, actions.tsv),
# tools/ (this lane's scripts; this machine's paths become $W, $V, $FW), the README (kept in record-src/), the
# verifier's and the leak scan's outputs, then the key check (ferrata-day1 secrets-check over run-022's LEZ keys, by
# path) and the scrub, both written to scrub.txt.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
NAME=testnet041-freezes-2; R="$WT/e2e/runs/$NAME"
python3 -I "$HERE/record.py" "$R" "$RUN" "$RAW"
mkdir -p "$R/tools" "$R/checks"
for f in env.sh cli.sh lez.sh build.sh where.sh check.sh check-wide.sh assemble.sh record.py fill_readme.py; do
  cp "$HERE/$f" "$R/tools/$f"
done
for f in ferrata-day1.sha256 ferrata-cli.sha256; do cp "$O/record-src/$f" "$R/tools/$f"; done
VD=${WT%/wt-freezes2}   # the copies name the workspace W and the checkout V by their variables only
sed -i "s|^W=$W;|W=\${W:?W: the workspace};|; s|export V=$VD\$|export V|" "$R"/tools/*.sh
for f in "$RAW"/verify-freezes2*.{txt,json} "$RAW"/leakscan-freezes2*.txt; do
  [ -f "$f" ] && cp "$f" "$R/checks/"
done
python3 -I "$HERE/fill_readme.py" "$O/record-src/README.md" "$RAW" > "$R/README.md"
MAPS=(--map $W/='$W/' --map $V/='$V/' --map $FW/='$FW/')
run() { local rc=0; "$@" 2>&1 || rc=$?; echo "(exit $rc)"; echo; }
seccheck() { ( . $V/env.sh; exec "$W/tmp/freezes2/bin/ferrata-day1" secrets-check --keys "$1" --dir "$R" ); }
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
