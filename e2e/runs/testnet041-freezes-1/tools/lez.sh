#!/usr/bin/env bash
# freezes (wave 5): the LEZ side. The bridge program's Freeze / lifting, signed by the configuration's freeze authority
# (its key file, by path only) with payer-022 co-signing as the fee payer, through ferrata-day1's bridge-freeze stage
# (built from branch testnet-041-freezes: bin/build.sh); its follower state is this lane's own (seeded once from the
# return run's replayed ledger, never run-021's). Sends only with FERRATA_TESTNET_SEND=yes.
#   lez.sh check NAME ARGS...   the stage's checks on the zone's states, nothing stored or sent (ARGS: --scope config|token
#                               [--token 0x..] --mints yes|no --burns yes|no [--lift yes] [--hours H])
#   lez.sh sign NAME ARGS...    sign the stage bridge-freeze-NAME (stored under run/store/tx/)
#   lez.sh send NAME            send it (the stored bytes) and wait for its block
#   lez.sh status NAME          the stored stage's status on the zone
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
LK=$W/keys/rfp022                                  # payer.key: payer-022 (the fee payer)
FK=$W/keys/rfp022-roles/lez-freeze-authority.key   # the configuration's freeze authority
IDENT=$W/out/run022/params/identity.json
BCFG=$W/out/run022/params/config.json
DSTATE=$RUN/day1-state; STORE=$RUN/store; FETCH=$RUN/fetch
SEED=$W/out/returnrun/run/day1-state/ledger
BIN=$W/tmp/freezes/bin
LOGS=$RUN/lez-logs; mkdir -p "$LOGS" "$STORE" "$FETCH"
d1() { ( . $V/env.sh
  export FERRATA_SEQUENCER_REMOTE="$LEZ_RPC" FERRATA_DAY1_MAX_FEE_CAP=100000000 FERRATA_RPC_PACE_MS=600 TMPDIR="$W/tmp/freezes"
  exec nice -n 5 "$BIN/ferrata-day1" "$@" --follow-head yes --rpc "$LEZ_RPC" ); }
if [ ! -f "$DSTATE/ledger/follower.borsh" ]; then
  mkdir -p "$DSTATE/ledger"
  for f in blocks.borsh follower.borsh channel-id.txt; do cp --reflink=auto "$SEED/$f" "$DSTATE/ledger/"; done
fi
cmd=${1:?check|sign|send|status}; name=${2:?NAME}; shift 2
log="$LOGS/$(date -u +%Y%m%dT%H%M%SZ)-$cmd-$name.log"
COMMON=(--keys "$LK" --state "$DSTATE" --store "$STORE" --identity "$IDENT" --bridge-config "$BCFG" --role-key "$FK" --fetch "$FETCH")
{ echo "## $(now) lez.sh $cmd $name $*"; } >> "$log"
case "$cmd" in
  check) d1 sign "${COMMON[@]}" --stage "bridge-freeze-$name" --check-only yes "$@" 2>&1 | tee -a "$log" ;;
  sign)  d1 sign "${COMMON[@]}" --stage "bridge-freeze-$name" "$@" 2>&1 | tee -a "$log" ;;
  send)  [ "${FERRATA_TESTNET_SEND:-}" = yes ] || { echo "FERRATA_TESTNET_SEND=yes is required" | tee -a "$log"; exit 2; }
         d1 send --state "$DSTATE" --store "$STORE" --stage "bridge-freeze-$name" 2>&1 | tee -a "$log" ;;
  status) d1 status --state "$DSTATE" --store "$STORE" --stage "bridge-freeze-$name" 2>&1 | tee -a "$log" ;;
  *) echo "unknown command $cmd"; exit 2 ;;
esac
rc=${PIPESTATUS[0]}; echo "## exit $rc at $(now)" >> "$log"; exit "$rc"
