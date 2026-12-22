#!/usr/bin/env bash
# prove.sh DIR NAME, with the STARK proof and the identity_p254 step on this PC's GPU: the same interface, files and step
# lines as out/return2/bin/prove.sh (PROGRAM and IMAGE choose another guest, THREADS the CPU threads). If a GPU step fails,
# or less than GPU_FREE_MIN MiB of its memory is free, that step is made on the CPU exactly as before. The Groth16 wrap and
# the final verification are unchanged. Writes only under DIR. Sends nothing.
#   GPU_FREE_MIN  default 7600: the prover took 7,100 MiB at 2^19-cycle segments
#   GPU_WAIT      default 1200: seconds to wait for tmp/gpu.lock, which every GPU prover on this PC takes (r0vm-auto too)
#   CPU_ONLY=yes  never use the GPU
#   RISC0         3.1.0 (default: the public vault's) or 3.2.0 (a vault on RISC Zero's fixed verifier, ADR 0070)
# The CUDA prover does not join the MPS server of the user's simulations (CUDA_MPS_PIPE_DIRECTORY is an empty folder).
set -uo pipefail
DIR=$(cd "${1:?DIR}" && pwd); N=${2:?NAME}
. /home/q/ferrata-v041/env.sh      # HOME, RISC0_SERVER_PATH (r0vm 3.1.0), PATH; this script's process only
THREADS=${THREADS:-14}; T=/home/q/ferrata-testnet041
export RAYON_NUM_THREADS=$THREADS CARGO_BUILD_JOBS=$THREADS TMPDIR=${PROVE_TMP:-$T/tmp/return2}
unset RISC0_DEV_MODE
mkdir -p "$TMPDIR" "$T/tmp/no-mps"
case ${RISC0:=3.1.0} in
  3.1.0) E=/home/q/ferrata-v041/wt-rt/bridge/target/release/ferrata-e2e
         GE=$T/tmp/trips-gpu/wt/bridge/target/release/ferrata-e2e      # the same tool, reading FERRATA_SEGMENT_PO2
         GR0VM=$T/tmp/r0vm-cuda/bin/r0vm                                # out/trips/bin/build-gpu-prover.sh
         IMG=docker.io/risczero/risc0-groth16-prover@sha256:e8c2068fb34bbc41447255aa980a89cbb7d6e5a80c0d66041264431f2a955e47 ;;
  3.2.0) E=/home/q/ferrata-v041/wt-risc0-32/bridge/target/release/ferrata-e2e; GE=$E
         GR0VM=$T/tmp/r0vm-cuda-32/bin/r0vm                             # out/trips/bin/build-gpu-prover-32.sh
         export RISC0_SERVER_PATH=$T/tmp/risc0-320/r0vm
         IMG=docker.io/risczero/risc0-groth16-prover@sha256:400f9671d1d89daeb1f6e9c4f5694cb7ac4b89e8d0e13945375dca0083815ac7 ;;
  *) echo "RISC0=$RISC0: 3.1.0 or 3.2.0"; exit 1 ;;
esac
[[ "$("$RISC0_SERVER_PATH" --version)" == *"$RISC0"* ]] || { echo "$RISC0_SERVER_PATH is not r0vm $RISC0"; exit 1; }
P=/home/q/ferrata-v041/rt-programs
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
on_gpu() { flock -w "${GPU_WAIT:-1200}" "$T/tmp/gpu.lock" env RISC0_SERVER_PATH="$GR0VM" FERRATA_SEGMENT_PO2=19 CUDA_MPS_PIPE_DIRECTORY="$T/tmp/no-mps" CUDA_MPS_LOG_DIRECTORY="$T/tmp/no-mps" nice -n 5 "$GE" "$@"; }
gpu() { # the STARK on the GPU; its receipt is checked against the image id and the journal before it counts
  on_gpu prove --program "$PROG" --input "$DIR/$N.input" --meta "$DIR/$N.json" --out-dir "$X/receipts" &&
  "$E" verify --receipt "$X/receipts/receipt-succinct.bin" --image-id "$CPA" --meta "$DIR/$N.json"
}
gpu_free() {
  [ "${CPU_ONLY:-}" != yes ] && [ -x "$GR0VM" ] && [ -x "$GE" ] || return 1
  [[ "$("$GR0VM" --version)" == *"$RISC0"* ]] || return 1
  flock -w "${GPU_WAIT:-1200}" "$T/tmp/gpu.lock" true || { echo "gpu skipped: taken for ${GPU_WAIT:-1200} s" >> "$S"; return 1; }
  local m; m=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -1)
  [ "${m:-0}" -ge "${GPU_FREE_MIN:-7600}" ] || { echo "gpu skipped: ${m:-0} MiB free" >> "$S"; return 1; }
}
echo "prove START $(date -u +%FT%TZ) $N $THREADS threads of $(nproc), load $(cut -d' ' -f1-3 /proc/loadavg)" >> "$S"
step id "$E" image-id "$PROG" && grep -q "$CPA" "$X/id.out" || { echo "image id differs" >> "$S"; exit 1; }
step exec "$E" exec --program "$PROG" --input "$DIR/$N.input" --meta "$DIR/$N.json" || exit 1
if gpu_free && step prove gpu; then echo "made on the GPU ($("$GR0VM" --version), 2^19-cycle segments)" >> "$S"
else
  [ -f "$X/prove.err" ] && mv "$X/prove.err" "$X/prove-gpu.err"; rm -f "$X/receipts/receipt-succinct.bin"
  step prove nice -n 5 "$E" prove --program "$PROG" --input "$DIR/$N.input" --meta "$DIR/$N.json" --out-dir "$X/receipts" || exit 1
fi
P254=(p254 --receipt "$X/receipts/receipt-succinct.bin" --image-id "$CPA" --out-dir "$X/work")
{ gpu_free && step p254 on_gpu "${P254[@]}"; } || step p254 nice -n 5 "$E" "${P254[@]}" || exit 1
step wrap wrap "$X/work" || exit 1
step groth16 "$E" groth16 --receipt "$X/receipts/receipt-succinct.bin" --image-id "$CPA" --proof "$X/work/proof.json" --out-dir "$X/receipts" || exit 1
step verify "$E" verify --receipt "$X/receipts/receipt-groth16.bin" --image-id "$CPA" --meta "$DIR/$N.json" || exit 1
echo "prove DONE $(date -u +%FT%TZ)" >> "$S"
