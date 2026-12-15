#!/usr/bin/env bash
# lez_core (logos-execution-zone-module) built with Nix from GitHub, as Ferrata's harness builds it
# (e2e/seqnet/run.sh build-lezcore): the PR commit (the public_pda kind) on LEZ v0.4.1, upstream main as merged,
# and the PR commit's unit tests. Runs on the desktop under ~/ferrata-lezcore041; one line per step in logs/steps.txt.
set -uo pipefail
D="$HOME/ferrata-lezcore041"; L="$D/logs"; mkdir -p "$L" "$D/logos"
NB=(nix build --cores 12 --max-jobs 2 -L)
PR=github:rainbowpuffpuff/logos-execution-zone-module/0da7dbb5c6095ce24914bec49b35d042338461b3
UP=github:logos-blockchain/logos-execution-zone-module/5abb440364b73549b4c1787f6a3affd9f654f629
step() {
  local n=$1 t0 r=ok; shift; t0=$(date +%s)
  "$@" > "$L/$n.log" 2>&1 || r=FAILED
  echo "$n $r $(( $(date +%s) - t0 )) s $(date -u +%FT%TZ)" >> "$L/steps.txt"
}
step lez_core-pr "${NB[@]}" "$PR#lgx" -o "$D/logos/lgx-lez_core-pr"
step lez_core-main "${NB[@]}" "$UP#lgx" -o "$D/logos/lgx-lez_core-main"
step lez_core-pr-tests "${NB[@]}" "$PR#checks.x86_64-linux.unit-tests" -o "$D/logos/lez_core-pr-tests"
echo "build-lezcore DONE $(date -u +%FT%TZ)" >> "$L/steps.txt"
