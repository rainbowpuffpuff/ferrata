#!/usr/bin/env bash
# run022 (wave 3): build tools from the worktree $V/wt-testnet041-sepolia (branch testnet-041-sepolia, its working
# tree: tracked files and new ones not ignored) in a copy beside LEZ's sources (lez-select.sh v0.4.1), as the builder's build.sh does. Targets seeded once
# with reflink copies of the builder's (only speed: cargo checks them). At most 10 cores, nice 5.
#   build.sh STEP...   steps: src crown day1 day1-test cli cli-test assemble (cli-test edits the copy's cli/Cargo.toml: run src again before cli)
set -uo pipefail
W=$W; O="$W/out/run022"; T="$W/tmp/run022"; WT=$V/wt-testnet041-sepolia
. $V/env.sh; export V=$V
export PATH="$PATH:/nix/var/nix/profiles/default/bin" TMPDIR="$T/tmp"; mkdir -p "$TMPDIR"
export CARGO_BUILD_JOBS=10 RAYON_NUM_THREADS=10 NIX_CONFIG=$'cores = 10\nmax-jobs = 1'
L="$O/raw/build-logs"; mkdir -p "$L"; O_RAW="$O/raw"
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
  # The working tree as it is (tracked files and new ones not ignored), so a change is built before it is committed.
  ( cd "$WT" && git ls-files -z -c -o --exclude-standard | tar --null -T - -c ) | tar -x -C "$S" \
    && ( cd "$S/lez" && bash scripts/lez-select.sh v0.4.1 && bash scripts/lez-select.sh --show )
  git -C "$WT" status --short
}
crown() {
  seed "$W/tmp/builder/target-lez" "$T/target-lez"
  ( cd "$S/lez/crown/driver" && CARGO_TARGET_DIR="$T/target-lez" nice -n 5 cargo build --release --locked )
}
day1() {
  seed "$W/tmp/builder/target-lez" "$T/target-lez"
  ( cd "$S/lez/updater/sequencer" && CARGO_TARGET_DIR="$T/target-lez" nice -n 5 cargo build --release --locked --bin ferrata-day1 )
}
day1-test() {
  seed "$W/tmp/builder/target-lez" "$T/target-lez"
  ( cd "$S/lez/updater/sequencer" && CARGO_TARGET_DIR="$T/target-lez" nice -n 5 cargo test --release --locked --lib ${DAY1_TEST_ARGS:-day1::} )
}
cli() {
  seed "$W/tmp/builder/target-cli" "$T/target-cli"
  LEZ_TAG=v0.4.1 CARGO_TARGET_DIR="$T/target-cli" nice -n 5 bash "$S/cli/v040/build.sh" "$S" build \
    --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain
}
cli-test() {
  seed "$W/tmp/builder/target-cli" "$T/target-cli"
  # Release profile: the dependencies' release builds (seeded) are reused; NO_HARNESS=1 leaves lez/harness out.
  NO_HARNESS=1 LEZ_TAG=v0.4.1 CARGO_TARGET_DIR="$T/target-cli" nice -n 5 bash "$S/cli/v040/build.sh" "$S" test --release ${CLI_TEST_ARGS:-}
}
assemble() {
  local O="$T/bin" f
  mkdir -p "$O"
  for f in ferrata-day1 crown-driver; do [ -f "$T/target-lez/release/$f" ] && install -m 755 "$T/target-lez/release/$f" "$O/"; done
  for f in ferrata ferrata-relayer ferrata-gasdrop seqnet-fund seqnet-txs seqnet-chain; do [ -f "$T/target-cli/release/$f" ] && install -m 755 "$T/target-cli/release/$f" "$O/"; done
  ( cd "$O" && sha256sum ./* ) | tee "$O/../bin.sha256" > "$O_RAW/bin.sha256"
}
echo "build START $* $(date -u +%FT%TZ) HEAD $(git -C "$WT" rev-parse --short=8 HEAD)" >> "$O/raw/build-steps.txt"
for s in "$@"; do step "$s" "$s" || { echo "build STOPPED at $s" >> "$O/raw/build-steps.txt"; exit 1; }; done
echo "build DONE $(date -u +%FT%TZ)" >> "$O/raw/build-steps.txt"
