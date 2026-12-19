#!/usr/bin/env bash
# run022 I3-I7 (RUN-ORDER I3-I7), in tmux t041-run022-inbound:
#   I3 wait for run-021's instance to hold a record whose execution block is at or after the deposits' (Sepolia block
#      MIN_BLOCK, the TUSD deposit), polling `target` every POLL s from NOT_BEFORE on (its updater's next session);
#   then the vault's proofs at that record for the three stages at once (a provider may stop serving old state);
#   I4 bridge-init (Init + Register ETH), I5 Register TUSD, I6 ImportRoot n = 2, each signed once in its own store
#      and sent (send is retried: it re-sends the same stored bytes), each after the one before applied;
#   I7 the status of every stage.
# Sends to the public LEZ testnet (FERRATA_TESTNET_SEND=yes, the coordinator's authorization); fees capped by
# FERRATA_DAY1_MAX_FEE_CAP (lib.sh).
set -uo pipefail
. $W/out/run022/bin/lib.sh
cd "$O" || exit 1
MIN_BLOCK="${MIN_BLOCK:-12365543}"
NOT_BEFORE="${NOT_BEFORE:-2026-12-18T23:50:00Z}"
POLL="${POLL:-120}"
OLD_SLOT=11824448
F=$O/fetch
ID=$P/identity.json; CFG=$P/config.json
say() { echo "$(date -u +%FT%TZ) inbound: $*" | tee -a "$O/raw/inbound.log"; }
die() { say "STOP: $*"; exit 1; }

until_ok() { # until_ok TRIES WAIT NAME CMD...: a step tried again (same stored bytes) until it exits 0
  local n="$1" w="$2" name="$3" i; shift 3
  for i in $(seq 1 "$n"); do
    step "$name-$i" "$@" && return 0
    say "$name attempt $i failed; again in $w s"; sleep "$w"
  done
  return 1
}

# ---- I3 ----
nb=$(date -u -d "$NOT_BEFORE" +%s)
while [ "$(date +%s)" -lt "$nb" ]; do sleep 30; done
say "polling the instance's newest record every $POLL s (needs an execution block >= $MIN_BLOCK)"
while :; do
  t="$(bin/d1 target --keys $LK --state $S --store $S/inst 2>/dev/null | grep '^{' | tail -n 1)"
  slot="$(echo "$t" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["slot"])' 2>/dev/null || echo 0)"
  hash="$(echo "$t" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["block_hash"])' 2>/dev/null || echo "")"
  if [ "${slot:-0}" -gt "$OLD_SLOT" ] && [ -n "$hash" ]; then
    num="$(cast block "$hash" --field number --rpc-url $SEPOLIA_RPC 2>/dev/null || echo 0)"
    say "record slot $slot, execution block $hash = number $num"
    if [ "${num:-0}" -ge "$MIN_BLOCK" ]; then echo "$t" > "$O/raw/record.json"; break; fi
    OLD_SLOT=$slot
  fi
  sleep "$POLL"
done

# ---- the proofs, all three at once ----
for x in "init|--stage bridge-init" "tusd|--stage bridge-init --token $TUSD" "import|--stage bridge-import"; do
  d="${x%%|*}"; a="${x#*|}"
  slots="$($BIN/ferrata-day1 vault-slots $a)" || die "vault-slots $a"
  until_ok 4 30 i3-fetch-$d python3 -I $WT/lez-v03/scripts/fetch.py proof $F/$d $slot $hash $VAULT "$slots" \
    || die "the proofs for $d at slot $slot"
done

# ---- I4, I5, I6 ----
stage() { # stage NAME STORE STAGE ARGS...
  local name="$1" store="$2" st="$3"; shift 3
  if [ ! -f "$store/tx/$st/stage.json" ]; then
    step $name-sign bin/d1 sign --keys $LK --state $S --store $store --stage $st --identity $ID --bridge-config $CFG "$@" \
      || die "$name: sign"
  fi
  FERRATA_TESTNET_SEND=yes until_ok 6 60 $name-send bin/d1 send --state $S --store $store --stage $st || die "$name: send"
  step $name-status bin/d1 status --state $S --store $store --stage $st
}
stage i4-bridge-init $S/init bridge-init --fetch $F/init
stage i5-register-tusd $S/tusd bridge-init --token $TUSD --fetch $F/tusd
stage i6-import-2 $S/import-2 bridge-import --fetch $F/import

# ---- I7 ----
for x in "init|bridge-init" "tusd|bridge-init" "import-2|bridge-import"; do
  step i7-status-${x%%|*} bin/d1 status --state $S --store $S/${x%%|*} --stage ${x#*|}
done
say "I3-I7 done: record slot $slot (execution block $hash)"
