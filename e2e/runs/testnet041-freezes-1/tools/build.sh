#!/usr/bin/env bash
# freezes (wave 5): build ferrata-day1 (with the bridge-freeze stage) from the worktree $V/wt-freezes (branch
# testnet-041-freezes, its working tree: tracked files and new ones not ignored) in a copy beside LEZ's sources
# (lez-select.sh v0.4.1), as out/returnrun/bin/build.sh does. Target seeded once with a reflink copy of returnrun's
# (only speed: cargo checks it). JOBS cores (default 8), nice 5.   build.sh STEP...   steps: src day1 assemble
set -uo pipefail
W=${W:?W: the workspace}; O="$W/out/freezes"; T="$W/tmp/freezes"; WT=$V/wt-freezes
. $V/env.sh; export V
JOBS=${JOBS:-8}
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
  seed "$W/tmp/returnrun/target-lez" "$T/target-lez"
  ( cd "$S/lez/updater/sequencer" && CARGO_TARGET_DIR="$T/target-lez" nice -n 5 cargo build --release --locked --bin ferrata-day1 )
}
assemble() {
  mkdir -p "$T/bin"
  install -m 755 "$T/target-lez/release/ferrata-day1" "$T/bin/"
  ( cd "$T/bin" && sha256sum ./* ) | tee "$O/raw/bin.sha256"
}
echo "build START $* $(date -u +%FT%TZ) HEAD $(git -C "$WT" rev-parse --short=8 HEAD) jobs $JOBS" >> "$O/raw/build-steps.txt"
for s in "$@"; do step "$s" "$s" || { echo "build STOPPED at $s" >> "$O/raw/build-steps.txt"; exit 1; }; done
echo "build DONE $(date -u +%FT%TZ)" >> "$O/raw/build-steps.txt"
