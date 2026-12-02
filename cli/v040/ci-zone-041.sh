#!/usr/bin/env bash
# ci_zone, as scripts/ci/sequencer-roundtrip-hook.sh calls it, for a round trip on LEZ v0.4.1: cli/v040/roundtrip.sh
# installs this file as TOOLS/ci_zone beside the core piece's ci_zone_041 (checkpoint/fidelity-lez-0-4-1; the rule (B)
# guest it serves is checkpoint_b_lez040, whose parser reads v0.4.1's blocks, which encode as v0.4.0's), so the hook
# runs unchanged. cli/v040/ci-zone-040.sh is the same for v0.4.0 (left as it is: a recorded run pins its sha256).
#   ci_zone genesis --identity FILE                          ci_zone_041 genesis --identity FILE
#   ci_zone checkpoint --identity FILE --txs FILE --out-dir DIR
#       ci_zone_041 checkpoint --identity FILE --blocks CI_RT_WORK/crown/blocks.borsh --out-dir DIR
# ci_zone_041 reads the sequencer's own blocks from its genesis, not the hook's transaction list: the unabridged log
# crown-driver keeps in its run directory (the hook's --run-dir, CI_RT_WORK/crown), brought to the zone's tip first by
# a crown-driver export with the hook's own arguments (from the environment the hook runs in: CI_RT_TOOLS,
# CI_RT_WORK, ZONE_RPC, ZONE_LOG; its elided copy, without the programs' bytecode, goes to CI_RT_WORK/export-041 and
# is not used). Every block of that log carries its own hash: no relinking.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ -x "$here/ci_zone_041" ] || { echo "ci-zone-041: no ci_zone_041 beside this file" >&2; exit 2; }
case "${1:-}" in
  checkpoint)
    shift
    identity="" out="" rest=()
    while [ $# -gt 0 ]; do
      case "$1" in
        --identity) identity="${2:?}"; shift 2 ;;
        --out-dir) out="${2:?}"; shift 2 ;;
        --txs) shift 2 ;;  # the sequencer's own blocks take the transaction list's place
        *) rest+=("$1"); shift ;;
      esac
    done
    [ -n "$identity" ] && [ -n "$out" ] || { echo "ci-zone-041: checkpoint needs --identity and --out-dir" >&2; exit 2; }
    B="${CI_RT_TOOLS:?}" W="${CI_RT_WORK:?}"
    exp="$W/export-041"
    rm -rf "$exp"
    "$B/crown-driver" export --chain stand-in --program-bin "$B/ferrata_lez.bin" --bridge-bin "$B/ferrata_bridge.bin" \
      --rpc "${ZONE_RPC:?}" --run-dir "$W/crown" --wait-final no --sequencer-log "${ZONE_LOG:?}/sequencer.log" \
      --out "$exp" > "$W/export-041.log" 2>&1 || { tail -n 5 "$W/export-041.log" >&2; exit 1; }
    [ -s "$W/crown/blocks.borsh" ] || { echo "ci-zone-041: no crown-driver block log in $W/crown" >&2; exit 1; }
    exec "$here/ci_zone_041" checkpoint --identity "$identity" --blocks "$W/crown/blocks.borsh" --out-dir "$out" \
      ${rest[@]+"${rest[@]}"}
    ;;
  *) exec "$here/ci_zone_041" "$@" ;;
esac
