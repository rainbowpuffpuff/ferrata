#!/usr/bin/env bash
# prove32.sh DIR NAME: as returnrun/bin/prove.sh, under RISC Zero 3.2.0 (r0vm, risc0-zkvm, the Groth16 image of setup
# 2026-12-01.1). The guest binaries and image ids are unchanged. R0VM names another r0vm (the CUDA build). Prove DIR/NAME.input (meta DIR/NAME.json) with checkpoint_lez040 on this PC, then wrap it in Groth16.
# PROGRAM and IMAGE choose another guest (the release guest: rt-programs/release.bin and its image id).
# nice -n 5, THREADS threads (default 14: the coordinator's limit for this wave; podman --cpus THREADS). Writes only under DIR.
# Sends nothing.
# Steps: image id check, exec, STARK (succinct), identity_p254, the Groth16 step (RISC Zero's pinned prover image under
# podman), the Groth16 receipt, its verification, and the vault's calldata (seal, journal digest). One line per step in
# DIR/NAME.steps.txt.
set -uo pipefail
DIR=$(cd "${1:?DIR}" && pwd); N=${2:?NAME}
. /home/q/ferrata-v041/env.sh      # HOME, RISC0_SERVER_PATH (r0vm 3.1.0), PATH; this script's process only
THREADS=${THREADS:-6}
export RISC0_SERVER_PATH=${R0VM:-/home/q/ferrata-testnet041/tmp/risc0-320/r0vm}; "$RISC0_SERVER_PATH" --version | grep -q 3.2.0 || { echo "not r0vm 3.2.0"; exit 1; }
export RAYON_NUM_THREADS=$THREADS CARGO_BUILD_JOBS=$THREADS TMPDIR=/home/q/ferrata-testnet041/tmp/trips
unset RISC0_DEV_MODE
mkdir -p "$TMPDIR"
E=/home/q/ferrata-v041/wt-risc0-32/bridge/target/release/ferrata-e2e
P=/home/q/ferrata-v041/rt-programs
IMG=docker.io/risczero/risc0-groth16-prover@sha256:400f9671d1d89daeb1f6e9c4f5694cb7ac4b89e8d0e13945375dca0083815ac7
CPA=${IMAGE:-0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f}   # checkpoint_lez040, docs/image-ids.md
PROG=${PROGRAM:-$P/checkpoint_lez040.bin}
S="$DIR/$N.steps.txt"; X="$DIR/$N.prove"; mkdir -p "$X/work" "$X/receipts"
step() {
  local n=$1 t0 rc; shift; t0=$(date +%s.%N)
  "$@" > "$X/$n.out" 2> "$X/$n.err"; rc=$?
  printf '%s exit %s %.1f s %s load %s\n' "$n" "$rc" "$(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{print b-a}')" "$(date -u +%T)" \
    "$(cut -d' ' -f1-3 /proc/loadavg)" >> "$S"
  return "$rc"
}
wrap() { nice -n 5 podman run --rm --cpus "$THREADS" -v "$1:/mnt:Z" "$IMG"; }
echo "prove START $(date -u +%FT%TZ) $N $THREADS threads of $(nproc), load $(cut -d' ' -f1-3 /proc/loadavg)" >> "$S"
step id "$E" image-id "$PROG" && grep -q "$CPA" "$X/id.out" || { echo "image id differs" >> "$S"; exit 1; }
step exec "$E" exec --program "$PROG" --input "$DIR/$N.input" --meta "$DIR/$N.json" || exit 1
step prove nice -n 5 "$E" prove --program "$PROG" --input "$DIR/$N.input" --meta "$DIR/$N.json" --out-dir "$X/receipts" || exit 1
step p254 nice -n 5 "$E" p254 --receipt "$X/receipts/receipt-succinct.bin" --image-id "$CPA" --out-dir "$X/work" || exit 1
step wrap wrap "$X/work" || exit 1
step groth16 "$E" groth16 --receipt "$X/receipts/receipt-succinct.bin" --image-id "$CPA" --proof "$X/work/proof.json" --out-dir "$X/receipts" || exit 1
step verify "$E" verify --receipt "$X/receipts/receipt-groth16.bin" --image-id "$CPA" --meta "$DIR/$N.json" || exit 1
echo "prove DONE $(date -u +%FT%TZ)" >> "$S"
