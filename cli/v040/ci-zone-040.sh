#!/usr/bin/env bash
# ci_zone, as scripts/ci/sequencer-roundtrip-hook.sh calls it, for a round trip on LEZ v0.4.0: cli/v040/roundtrip.sh
# installs this file as TOOLS/ci_zone beside the core piece's ci_zone_040 (checkpoint/fidelity-lez-0-4-0; the rule (B)
# guest it serves is checkpoint_b_lez040), so the hook runs unchanged.
#   ci_zone genesis --identity FILE                          ci_zone_040 genesis --identity FILE
#   ci_zone checkpoint --identity FILE --txs FILE --out-dir DIR
#       ci_zone_040 checkpoint --identity FILE --blocks EXPORT/blocks.borsh --out-dir DIR --relink yes
# ci_zone_040 reads the sequencer's own blocks from its genesis, not the hook's transaction list: they are exported
# here first (crown-driver export, with the hook's own arguments, from the environment the hook runs in: CI_RT_TOOLS,
# CI_RT_WORK, ZONE_RPC, ZONE_LOG), into CI_RT_WORK/export-040 (work, not the record). --relink yes: a chain read back
# through LEZ v0.4.0's getBlock does not carry its own hashes in every block (checkpoint/results/lez-0-4-0/ci-zone/).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ -x "$here/ci_zone_040" ] || { echo "ci-zone-040: no ci_zone_040 beside this file" >&2; exit 2; }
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
    [ -n "$identity" ] && [ -n "$out" ] || { echo "ci-zone-040: checkpoint needs --identity and --out-dir" >&2; exit 2; }
    B="${CI_RT_TOOLS:?}" W="${CI_RT_WORK:?}"
    exp="$W/export-040"
    rm -rf "$exp"
    "$B/crown-driver" export --chain stand-in --program-bin "$B/ferrata_lez.bin" --bridge-bin "$B/ferrata_bridge.bin" \
      --rpc "${ZONE_RPC:?}" --run-dir "$W/crown" --wait-final no --sequencer-log "${ZONE_LOG:?}/sequencer.log" \
      --out "$exp" > "$W/export-040.log" 2>&1 || { tail -n 5 "$W/export-040.log" >&2; exit 1; }
    [ -s "$exp/blocks.borsh" ] || { echo "ci-zone-040: crown-driver export wrote no blocks.borsh" >&2; exit 1; }
    exec "$here/ci_zone_040" checkpoint --identity "$identity" --blocks "$exp/blocks.borsh" --out-dir "$out" \
      --relink yes ${rest[@]+"${rest[@]}"}
    ;;
  *) exec "$here/ci_zone_040" "$@" ;;
esac
