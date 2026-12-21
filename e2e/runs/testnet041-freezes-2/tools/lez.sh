#!/usr/bin/env bash
# freezes2: the LEZ side, through ferrata-day1 (built from branch testnet-041-freezes2: bin/build.sh). Follower state and
# store are this lane's copies of the freezes lane's (run/day1-state, run/store). Key files by path only. Sends only with
# FERRATA_TESTNET_SEND=yes.
#   lez.sh freeze-check NAME ARGS...  the freeze stage's checks and Gate::admit now (--check-only yes), nothing stored or sent
#   lez.sh freeze-sign NAME ARGS...   sign bridge-freeze-NAME: the freeze authority's Freeze / lift, payer-022 co-signs and pays
#   lez.sh burn-check NAME ARGS...    the burn stage's checks and LEZ's wallet's dry run (--check-only yes), nothing stored
#   lez.sh burn-sign NAME ARGS...     sign bridge-burn-frozen-NAME: the recipient's public burn, only while Gate::admit gives 242
#   lez.sh send STAGE                 send the stored bytes and wait for the block (its result: STAGE/00.result.json)
#   lez.sh status STAGE               the stored stage's status on the zone
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
LK=$W/keys/rfp022                                  # payer.key: payer-022 (the freeze's fee payer)
FK=$W/keys/rfp022-roles/lez-freeze-authority.key   # the configuration's freeze authority
RC=$W/keys/run022-recipient                        # the recipient's wallet files (the CLI's --seed, --lez-wallet, --lez-password-file)
IDENT=$W/out/run022/params/identity.json
BCFG=$W/out/run022/params/config.json
DSTATE=$RUN/day1-state; STORE=$RUN/store; FETCH=$RUN/fetch
BIN=$W/tmp/freezes2/bin
LOGS=$RUN/lez-logs; mkdir -p "$LOGS"
d1() { ( . $V/env.sh
  export FERRATA_SEQUENCER_REMOTE="$LEZ_RPC" FERRATA_DAY1_MAX_FEE_CAP=100000000 FERRATA_RPC_PACE_MS=600 TMPDIR="$W/tmp/freezes2" RAYON_NUM_THREADS=10
  exec nice -n 5 "$BIN/ferrata-day1" "$@" --follow-head yes --rpc "$LEZ_RPC" ); }
cmd=${1:?command}; name=${2:?NAME}; shift 2
log="$LOGS/$(date -u +%Y%m%dT%H%M%SZ)-$cmd-$name.log"
{ echo "## $(now) lez.sh $cmd $name $*"; } >> "$log"
FREEZE=(--keys "$LK" --state "$DSTATE" --store "$STORE" --identity "$IDENT" --bridge-config "$BCFG" --role-key "$FK" --fetch "$FETCH")
BURN=(--keys "$LK" --state "$DSTATE" --store "$STORE" --identity "$IDENT" --bridge-config "$BCFG" --fetch "$FETCH"
      --holder "$RPUB0_B58" --holder-seed "$RC/seed.txt" --holder-wallet "$RC/lez-wallet" --holder-password-file "$RC/lez.pass")
case "$cmd" in
  freeze-check) d1 sign "${FREEZE[@]}" --stage "bridge-freeze-$name" --check-only yes "$@" 2>&1 | tee -a "$log" ;;
  freeze-sign)  d1 sign "${FREEZE[@]}" --stage "bridge-freeze-$name" "$@" 2>&1 | tee -a "$log" ;;
  burn-check)   d1 sign "${BURN[@]}" --stage "bridge-burn-frozen-$name" --check-only yes "$@" 2>&1 | tee -a "$log" ;;
  burn-sign)    d1 sign "${BURN[@]}" --stage "bridge-burn-frozen-$name" "$@" 2>&1 | tee -a "$log" ;;
  send)  [ "${FERRATA_TESTNET_SEND:-}" = yes ] || { echo "FERRATA_TESTNET_SEND=yes is required" | tee -a "$log"; exit 2; }
         d1 send --state "$DSTATE" --store "$STORE" --stage "$name" 2>&1 | tee -a "$log" ;;
  status) d1 status --state "$DSTATE" --store "$STORE" --stage "$name" 2>&1 | tee -a "$log" ;;
  *) echo "unknown command $cmd"; exit 2 ;;
esac
rc=${PIPESTATUS[0]}; echo "## exit $rc at $(now)" >> "$log"; exit "$rc"
