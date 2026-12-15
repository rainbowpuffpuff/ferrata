#!/usr/bin/env bash
# On the desktop, after build-lezcore.sh: the Ferrata side of lez_core's v0.4.1 run, then the run.
#   checkout   the branch lezcore-041 (lezcore-041.bundle beside this script) in a worktree beside ~/ferrata-v041/upstream
#   lane A     the round trip's tools from that tree as cli/v040/ci-roundtrip.sh builds them (the v0.4.1 CLI with
#              seqnet-chain and crown-driver from a copy with LEZ v0.4.1 selected; ci_zone_041 from the tree); the guest
#              programs built on 1 Dec, each image id checked against the tree's rows; ferrata-e2e (image ids only)
#   lane B     ferrata_bridge_module's package on v0.4.1 (e2e/lezcore041/build-module.sh)
#   run        e2e/lezcore041/run.sh run NAME: the round trip with e2e/lezcore041/hook.sh, real proofs
# Cargo targets are seeded with reflink copies of the earlier v0.4.1 builds' (only speed: cargo checks them).
# One line per step in ~/ferrata-lezcore041/logs/steps.txt.
set -uo pipefail
D="$HOME/ferrata-lezcore041"; L="$D/logs"; mkdir -p "$L"
. "$HOME/ferrata-v041/env.sh"; export V     # from here HOME is $V/home
# env.sh sets PATH without Nix (Determinate Nix: the default profile); temporary files off /tmp (tmpfs).
export PATH="$PATH:/nix/var/nix/profiles/default/bin" TMPDIR="$V/tmp/lezcore041-tmp"; mkdir -p "$TMPDIR"
WT="$V/wt-lezcore041"; WORK="$V/lezcore041"; TSRC="$V/lezcore041-tools-src"
NAME="${1:-lezcore041-1}"
LOGOSCTL=/nix/store/zp28gnqsqzv07jmd0jrqspv9zd7migwi-logos-logoscore-cli-logosctl-0.1.0-dev/bin/logosctl
export NIX_CONFIG=$'cores = 10\nmax-jobs = 2' CARGO_BUILD_JOBS=10
mkdir -p "$WORK"
step() {
  local n=$1 t0 rc; shift; t0=$(date +%s)
  "$@" > "$L/$n.log" 2>&1; rc=$?
  echo "$n $([ "$rc" = 0 ] && echo ok || echo "FAILED (exit $rc)") $(( $(date +%s) - t0 )) s $(date -u +%FT%TZ)" >> "$L/steps.txt"
  return "$rc"
}
seed() { if [ ! -e "$2" ] && [ -d "$1" ]; then cp -a --reflink=auto "$1" "$2"; fi; }
checkout() {
  git -C "$V/ferrata" fetch "$D/lezcore-041.bundle" "+lezcore-041:refs/heads/lezcore-041" || return 1
  if [ -d "$WT" ]; then git -C "$WT" checkout -q --detach lezcore-041; else git -C "$V/ferrata" worktree add -q --detach "$WT" lezcore-041; fi || return 1
  git -C "$WT" log --oneline -2
  if [ ! -d "$WT/vault/lib/risc0-ethereum" ]; then cp -a --reflink=auto "$FW/ferrata/vault/lib" "$WT/vault/lib" || return 1; fi
  git -C "$WT" status --short | head
}
tools_src() {
  rm -rf "$TSRC"; mkdir -p "$TSRC"
  git -C "$WT" archive HEAD | tar -x -C "$TSRC" && ( cd "$TSRC/lez" && bash scripts/lez-select.sh v0.4.1 )
}
cli() {
  seed "$V/box041-2/src/cli/target" "$WORK/target-cli"
  LEZ_TAG=v0.4.1 CARGO_TARGET_DIR="$WORK/target-cli" bash "$TSRC/cli/v040/build.sh" "$TSRC" build --features seqnet \
    --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain
}
driver() {
  seed "$V/tmp/zone-bridge/target-lez-v0.4.1" "$WORK/target-lez"
  ( cd "$TSRC/lez/crown/driver" && CARGO_TARGET_DIR="$WORK/target-lez" cargo build --release --locked )
}
zone_reader() {
  seed "$V/target-fid041" "$WORK/target-fid"
  ( cd "$WT/checkpoint/fidelity-lez-0-4-1" && CARGO_TARGET_DIR="$WORK/target-fid" cargo build --release --locked --bin ci_zone_041 )
}
assemble() {
  local T="$WORK/tools" f id p
  rm -rf "$T"; mkdir -p "$T"
  for f in ferrata ferrata-relayer seqnet-fund seqnet-txs; do install -m 755 "$WORK/target-cli/release/$f" "$T/" || return 1; done
  install -m 755 "$WORK/target-lez/release/crown-driver" "$T/" && install -m 755 "$WORK/target-fid/release/ci_zone_041" "$T/" \
    && install -m 755 "$V/wt-rt/bridge/target/release/ferrata-e2e" "$T/" \
    && install -m 644 "$V/rt-programs/release.bin" "$T/release.bin" \
    && install -m 644 "$V/rt-programs/checkpoint_b_lez040.bin" "$T/checkpoint_b.bin" || return 1
  for f in ferrata_lez ferrata_bridge scripted; do install -m 644 "$V/out/ids-v041-26b26e3e/bin/$f.bin" "$T/$f.bin" || return 1; done
  install -m 755 "$WORK/target-cli/release/seqnet-chain" "$WORK/seqnet-chain" || return 1
  # The programs are this tree's: each image id is its row's.
  for f in ferrata_lez ferrata_bridge scripted; do
    id="$("$T/ferrata-e2e" image-id "$T/$f.bin" | grep -o -E '0x[0-9a-f]{64}' | head -n 1)"
    awk -F'\t' -v g="$f" -v id="$id" '$1 == g && $2 == id { found = 1 } END { exit !found }' "$WT/lez/results/v0.4.1/ids-v0.4.1.tsv" \
      || { echo "$f: $id is not lez/results/v0.4.1/ids-v0.4.1.tsv's row"; return 1; }
    echo "$f $id"
  done
  for p in release.bin:release_31 checkpoint_b.bin:checkpoint_b_lez040; do
    id="$("$T/ferrata-e2e" image-id "$T/${p%%:*}" | grep -o -E '0x[0-9a-f]{64}' | head -n 1)"
    grep -q -F "\`${p#*:}\` | \`$id\`" "$WT/docs/image-ids.md" || { echo "${p%%:*}: $id is not docs/image-ids.md's ${p#*:}"; return 1; }
    echo "${p%%:*} $id"
  done
  ( cd "$T" && sha256sum ./* ) > "$WORK/tools.sha256" && sha256sum "$WORK/seqnet-chain" >> "$WORK/tools.sha256"
  cat "$WORK/tools.sha256"
}
module() {
  seed "$V/target-mod-v0.4.1" "$WORK/target-mod"
  CARGO_TARGET_DIR="$WORK/target-mod" bash "$WT/e2e/lezcore041/build-module.sh" "$WORK/lezcore041-module"
}
run_rt() {
  cd "$WT" && nice -n 5 bash e2e/lezcore041/run.sh run "$NAME" "$WORK" "$V/bundle-v041/bundle.tar.zst" "$LOGOSCTL" \
    "$D/logos/lgx-lez_core-pr" "$D/logos/lgx-lez_core-main"
}

echo "prep-and-run START $NAME $(date -u +%FT%TZ)" >> "$L/steps.txt"
step checkout checkout || exit 1
( step tools-src tools_src && step cli cli && step crown-driver driver && step ci_zone_041 zone_reader && step tools assemble ) & A=$!
( step module module ) & B=$!
wait "$A"; ra=$?; wait "$B"; rb=$?
if [ "$ra" != 0 ] || [ "$rb" != 0 ]; then echo "prep FAILED (tools lane $ra, module lane $rb)" >> "$L/steps.txt"; exit 1; fi
step "run-$NAME" run_rt
echo "prep-and-run DONE $NAME $(date -u +%FT%TZ)" >> "$L/steps.txt"
