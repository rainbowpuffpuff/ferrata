#!/usr/bin/env bash
# The bridge's whole round trip on a local LEZ v0.4.1 zone of four sequencers with every RISC Zero host on 3.2.0: LEZ (sequencers, wallet:
# build-lez32.sh), crown-driver, the checkpoint tools, ferrata-e2e, and RISC Zero's own verifier 3.2.0 behind the vault. The programs are the
# ones on the public test network (same binaries, same image ids). rt32.sh STEP...: prep node bundle build zone input prove releases wrap
# wraps vault fixture verify. The zone, vault, fixture and verify stages run in a network namespace of their own: nothing can be sent out.
set -uo pipefail
. "${ENV:-/dev/null}"; V=${V:?the folder with upstream/lez-v0.4.1, rt-bundle, rt-programs and this tree at wt-risc0-32}; T=${T:?a work folder}; D=$T/tmp/trips-lez32; WS=$D/ws; F=$WS/ferrata
RUN=e2e/runs/zone-bridge-v041-risc0-32; L=$T/out/trips/raw/rt32; mkdir -p "$L" "$WS/upstream"
IMG=docker.io/risczero/risc0-groth16-prover@sha256:400f9671d1d89daeb1f6e9c4f5694cb7ac4b89e8d0e13945375dca0083815ac7
export CARGO_BUILD_JOBS=8 RAYON_NUM_THREADS=12 RISC0_SERVER_PATH=$T/tmp/risc0-320/r0vm TMPDIR=$D/tmp; mkdir -p "$TMPDIR"
export ZB_LEZ=$WS/upstream/lez-v0.4.1 ZB_BUNDLE=$D/bundle-programs.tar.zst ZB_PROGRAMS=$V/rt-programs ZB_TMP=$D/zb
export ZB_CHECKPOINT_A=checkpoint_lez040 ZB_CHECKPOINT_B=checkpoint_b_lez040 ZB_RISC0_HOME=$RISC0_HOME
export FERRATA_VAULT_CONTRACT=FerrataVaultV040 ZB_FIXTURE=zone-bridge-v041-risc0-32
unset RISC0_DEV_MODE
prep() {
  cd "$V/wt-risc0-32"; local c; c=$(git rev-parse HEAD); [ -d "$F" ] || git worktree add -q --detach "$F" "$c"
  cd "$F" && git checkout -q -- . && git checkout -q --detach "$c" && git log --oneline -1
  ln -sfn "$V/upstream/lez-v0.4.1" "$WS/upstream/lez-v0.4.1"; bash lez/scripts/lez-select.sh v0.4.1 || return 1   # the selector wants the unmodified tree
  ln -sfn "$D/lez" "$WS/upstream/lez-v0.4.1"; ln -sfn "$RISC0_HOME" "$WS/risc0-home-lez"
  ( cd lez/crown/driver && cp Cargo.lock "$D/driver.lock.before" && cargo update -p risc0-zkvm --precise 3.2.0 && diff "$D/driver.lock.before" Cargo.lock | grep '^[<>]' | grep version )
  [ -d vault/lib ] || cp -a --reflink=auto "$V/wt-risc0-32/vault/lib" vault/lib
  git status --short | grep -v '^ M lez/' ; echo "lez/ files changed by the selector and the lock: $(git status --short lez | wc -l)"
}
node() { cd "$D/lez" && CARGO_TARGET_DIR=$D/target nice -n 10 cargo build --release --locked -p sequencer_service -p wallet --bins 2>&1 | tail -3; }
bundle() {
  local b=$D/bundle-programs; rm -rf "$b"; mkdir -p "$b"; zstd -q -d -c "$V/rt-bundle/bundle-v041-programs.tar.zst" | tar -C "$b" -xf - || return 1
  cp "$D/target/release/sequencer_service" "$D/target/release/wallet" "$b/bin/"; cp "$D/target-standalone/release/sequencer_service" "$b/bin/sequencer_service_standalone"
  cp "$T/tmp/risc0-320/r0vm" "$b/bin/r0vm"; "$b/bin/r0vm" --version
  ( cd "$b" && cp SHA256SUMS "$D/SHA256SUMS.v041" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS; diff "$D/SHA256SUMS.v041" SHA256SUMS | grep '^[<>]' | cut -c1-120 )
  tar -C "$b" --sort=name --owner=0 --group=0 --numeric-owner -cf - . | zstd -q -T4 -3 -o "$ZB_BUNDLE" -f; sha256sum "$ZB_BUNDLE"
}
wrap() { cd "$F"; for d in "$RUN"/work/*/ "$ZB_TMP"/work/"$(basename $RUN)"/*/; do
  [ -s "$d/input.json" ] && [ ! -s "$d/proof.json" ] || continue; echo "wrap $d"; nice -n 5 podman run --rm --cpus 12 -v "$(realpath "$d"):/mnt:Z" "$IMG" || return 1; done; }
stage() { cd "$F" && nice -n 5 bash checkpoint/attestor/zone-bridge.sh "$1" "$RUN"; }
alone() { cd "$F" && unshare -rn bash -c 'ip link set lo up && exec nice -n 5 bash checkpoint/attestor/zone-bridge.sh "$0" "$1"' "$1" "$RUN"; }
prove() { # the checkpoint's proof on this PC's GPU, whose lock every GPU prover here takes
  mkdir -p "$T/tmp/no-mps"; cd "$F" && flock -w 3600 "$T/tmp/gpu.lock" env RISC0_SERVER_PATH=$T/tmp/r0vm-cuda-32/bin/r0vm RISC0_PROVER=ipc FERRATA_SEGMENT_PO2=19 \
    CUDA_MPS_PIPE_DIRECTORY=$T/tmp/no-mps CUDA_MPS_LOG_DIRECTORY=$T/tmp/no-mps nice -n 5 bash checkpoint/attestor/zone-bridge.sh "$1" "$RUN"; }
for s in "$@"; do t0=$(date +%s); case $s in
    prep|node|bundle|wrap) "$s" ;; zone|vault|fixture|verify) alone "$s" ;; prove|releases) prove "$s" ;; *) stage "$s" ;; esac > "$L/$s.log" 2>&1; rc=$?
  echo "$s exit $rc $(( $(date +%s) - t0 )) s $(date -u +%T)" | tee -a "$L/steps.txt"; [ $rc = 0 ] || { tail -25 "$L/$s.log" | cut -c1-300; exit 1; }
done; echo "rt32 DONE $(date -u +%T)" | tee -a "$L/steps.txt"
