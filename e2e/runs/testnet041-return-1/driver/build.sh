#!/usr/bin/env bash
# returnrun (wave 4): build the tools from the worktree $V/wt-testnet041-rulea (branch testnet-041-rulea, its working
# tree: tracked files and new ones not ignored) in a copy beside LEZ's sources (lez-select.sh v0.4.1), as run022's
# build.sh does (out/run022/bin/build.sh). Targets seeded once with reflink copies of run022's (only speed: cargo checks
# them). JOBS cores (default 4: the candidate proof holds 14), nice 5.
#   build.sh STEP...   steps: src day1 day1-test cli cli-test assemble
set -uo pipefail
W=$W; O="$W/out/returnrun"; T="$W/tmp/returnrun"; WT=$V/wt-testnet041-rulea
. $V/env.sh; export V=$V
JOBS=${JOBS:-4}
export PATH="$PATH:/nix/var/nix/profiles/default/bin" TMPDIR="$T/tmp"; mkdir -p "$TMPDIR"
export CARGO_BUILD_JOBS=$JOBS RAYON_NUM_THREADS=$JOBS NIX_CONFIG=$'cores = '"$JOBS"$'\nmax-jobs = 1'
L="$O/raw/build-logs"; mkdir -p "$L"
S="$T/src/ferrata"
step() {
  local n=$1 t0 rc; shift; t0=$(date +%s)
  "$@" > "$L/$n.log" 2>&1; rc=$?
  echo "$n $([ "$rc" = 0 ] && echo ok || echo "FAILED (exit $rc)") $(( $(date +%s) - t0 )) s $(date -u +%FT%TZ)" >> "$O/raw/build-steps.txt"
  return "$rc"
}
seed() { if [ ! -e "$2" ] && [ -d "$1" ]; then cp -a --reflink=always "$1" "$2"; fi; }
src() {
  rm -rf "$S"; mkdir -p "$S"; ln -sfn "$V/upstream" "$T/src/upstream"
  git -C "$WT" log --oneline -1
  ( cd "$WT" && git ls-files -z -c -o --exclude-standard | tar --null -T - -c ) | tar -x -C "$S" \
    && ( cd "$S/lez" && bash scripts/lez-select.sh v0.4.1 && bash scripts/lez-select.sh --show )
  git -C "$WT" status --short
}
day1() {
  seed "$W/tmp/run022/target-lez" "$T/target-lez"
  ( cd "$S/lez/updater/sequencer" && CARGO_TARGET_DIR="$T/target-lez" nice -n 5 cargo build --release --locked --bin ferrata-day1 )
}
day1-test() {
  seed "$W/tmp/run022/target-lez" "$T/target-lez"
  ( cd "$S/lez/updater/sequencer" && CARGO_TARGET_DIR="$T/target-lez" nice -n 5 cargo test --release --locked --lib ${DAY1_TEST_ARGS:-day1::} )
}
cli() {
  seed "$W/tmp/run022/target-cli" "$T/target-cli"
  LEZ_TAG=v0.4.1 CARGO_TARGET_DIR="$T/target-cli" nice -n 5 bash "$S/cli/v040/build.sh" "$S" build \
    --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain
}
cli-test() {
  seed "$W/tmp/run022/target-cli" "$T/target-cli"
  NO_HARNESS=1 LEZ_TAG=v0.4.1 CARGO_TARGET_DIR="$T/target-cli" nice -n 5 bash "$S/cli/v040/build.sh" "$S" test --release ${CLI_TEST_ARGS:-}
}
assemble() {
  local B="$T/bin" f
  mkdir -p "$B"
  for f in ferrata-day1; do [ -f "$T/target-lez/release/$f" ] && install -m 755 "$T/target-lez/release/$f" "$B/"; done
  for f in ferrata ferrata-relayer ferrata-gasdrop seqnet-fund seqnet-txs seqnet-chain; do [ -f "$T/target-cli/release/$f" ] && install -m 755 "$T/target-cli/release/$f" "$B/"; done
  ( cd "$B" && sha256sum ./* ) | tee "$O/raw/bin.sha256"
}
echo "build START $* $(date -u +%FT%TZ) HEAD $(git -C "$WT" rev-parse --short=8 HEAD) jobs $JOBS" >> "$O/raw/build-steps.txt"
for s in "$@"; do step "$s" "$s" || { echo "build STOPPED at $s" >> "$O/raw/build-steps.txt"; exit 1; }; done
echo "build DONE $(date -u +%FT%TZ)" >> "$O/raw/build-steps.txt"
