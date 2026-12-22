#!/usr/bin/env bash
# volume: payer-022's transfers and the ImportRoot, in tmux t041-volume-inbound (from run022's inbound.sh, changed):
#   F1  native LEZ from payer-022 to U's public /0 (never used: named by its typed initial key, --to-pk) -> gate fund-U
#   F2  native LEZ from payer-022 to R's public /0 -> gate fund-R
#       (each wallet then moves it to its private /0, which pays its claims' and burns' LEZ fees: q.sh `shield`)
#   I3  wait for run-021's instance to hold a record whose execution block is at or after the last deposit's (Sepolia
#       block MIN_BLOCK), polling `target` every POLL s from NOT_BEFORE on; then the vault's proofs at that record
#   I6  ImportRoot (bridge-import, n = the vault's leaf count at that block), signed once in its own store and sent
#       (send is retried: it re-sends the same stored bytes) -> gate import
# Restartable: a transfer whose record file exists is looked up (transfer-status), never signed again; a stage
# already signed is only sent again (the same bytes).
set -uo pipefail
. $W/out/volume/bin/lib.sh
cd "$O" || exit 1
MIN_BLOCK="${MIN_BLOCK:-12389311}"
NOT_BEFORE="${NOT_BEFORE:-2026-12-22T11:50:00Z}"
POLL="${POLL:-120}"
OLD_SLOT="${OLD_SLOT:-11849888}"           # the instance's newest record before the deposits (out/trips/raw/status-A.txt)
D=$W/tmp/volume/d1                          # ferrata-day1's state: the follower's ledger and a wallet holding payer-022's key
F=$O/fetch
ID=$P/identity.json; CFG=$P/config.json
STORE=$S/import-20
say() { echo "$(date -u +%FT%TZ) inbound: $*" | tee -a "$O/raw/inbound.log"; }
die() { say "STOP: $*"; exit 1; }
d1() { nice -n 5 "$BIN/ferrata-day1" "$@" --follow-head yes --rpc "$URL"; }
until_ok() { # until_ok TRIES WAIT NAME CMD...
  local n="$1" w="$2" name="$3" i; shift 3
  for i in $(seq 1 "$n"); do
    step "$name-$i" "$@" && return 0
    say "$name attempt $i failed; again in $w s"; sleep "$w"
  done
  return 1
}
gate() { # gate NAME JSON: state/gate/NAME, written whole
  printf '%s\n' "$2" > "$S/gate/$1.tmp" && mv "$S/gate/$1.tmp" "$S/gate/$1"; say "gate $1 open: $2"; }
mkdir -p "$S/gate" "$F"

# ---- the follower's state: freezes2's ledger (public chain data, synced to block ~25,350), never a wallet ----
if [ ! -d "$D/ledger" ]; then
  ( umask 077; mkdir -p "$D" ); chmod 700 "$D"
  cp -a --reflink=auto $W/out/freezes2/run/day1-state/ledger "$D/ledger.tmp" && mv "$D/ledger.tmp" "$D/ledger" || die "copying the ledger"
  mkdir -p "$D/inst"; cp $W/out/run022/state/inst/instance.json "$D/inst/"
  say "follower state: freezes2's ledger copied to $D/ledger; run-021's instance.json to $D/inst"
fi

# ---- F1, F2 ----
fund() { # fund NAME GATE AMOUNT TO [TO_PK]
  local name=$1 g=$2 amt=$3 to=$4 pk=${5:-} rec=$O/raw/$1.json st j
  [ -f "$S/gate/$g" ] && return 0
  if [ ! -f "$rec" ]; then
    local extra=(); [ -n "$pk" ] && extra=(--to-pk "$pk")
    FERRATA_TESTNET_SEND=yes step "$name" d1 transfer --from-key $LK/payer.key --to "$to" "${extra[@]}" --amount "$amt" \
      --state "$D" --wait 300 --record "$rec"
    [ -f "$rec" ] || die "$name: no record written (raw/steps/$name.log): nothing was sent"
  fi
  for i in $(seq 1 40); do
    j="$(grep '^{' "$O/raw/steps/$name.log" 2>/dev/null | grep '"state":"applied"' | tail -n 1)"
    [ -n "$j" ] && { gate "$g" "$j"; return 0; }
    st="$(d1 transfer-status --record "$rec" --state "$D" 2>&1 | tee -a "$O/raw/steps/$name-status.log" | tail -n 1)"
    case "$st" in
      *applied*) gate "$g" "$(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps({"hash": d.get("hash"), "state": "applied", "amount": sys.argv[2]}))' "$rec" "$amt")"; return 0 ;;
      *reverted*) die "$name: reverted ($st)" ;;
      *dropped*) say "$name: dropped: the same bytes again"; FERRATA_TESTNET_SEND=yes step "$name-resend" d1 transfer-resend --record "$rec" --state "$D" ;;
    esac
    sleep 30
  done
  die "$name: not applied after 20 min"
}
fund f1-fund-U fund-U 120000000 2dP6zACNCVnpskbQTTkXDGvxqrhGXPmDaAgTJPBqEejf 00784e0528b7fbfc8a551da792998134f85ce2c69eec0b11151ff79bf396413488
fund f2-fund-R fund-R 70000000 5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno

# ---- I3 ----
if [ ! -f "$O/raw/record.json" ]; then
  nb=$(date -u -d "$NOT_BEFORE" +%s)
  while [ "$(date +%s)" -lt "$nb" ]; do sleep 30; done
  say "polling the instance's newest record every $POLL s (needs an execution block >= $MIN_BLOCK)"
  while :; do
    t="$(d1 target --keys $LK --state "$D" --store "$D/inst" 2>>"$O/raw/target.err" | grep '^{' | tail -n 1)"
    slot="$(echo "$t" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["slot"])' 2>/dev/null || echo 0)"
    hash="$(echo "$t" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["block_hash"])' 2>/dev/null || echo "")"
    if [ "${slot:-0}" -gt "$OLD_SLOT" ] && [ -n "$hash" ]; then
      num=""
      for r in "${ETH_RPCS[@]}" https://ethereum-sepolia-rpc.publicnode.com; do
        num="$(cast block "$hash" --field number --rpc-url "$r" 2>/dev/null)" && [ -n "$num" ] && break; sleep 1
      done
      say "record slot $slot, execution block $hash = number ${num:-?}"
      if [ "${num:-0}" -ge "$MIN_BLOCK" ]; then echo "$t" > "$O/raw/record.json"; break; fi
      OLD_SLOT=$slot
    else
      say "newest record: slot ${slot:-?} (waiting for one after $OLD_SLOT)"
    fi
    sleep "$POLL"
  done
fi
slot="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["slot"])' "$O/raw/record.json")"
hash="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["block_hash"])' "$O/raw/record.json")"

# ---- the vault's proofs at that record ----
if [ ! -f "$F/import/proofs/proof.json" ] && [ -z "$(ls "$F/import/proofs" 2>/dev/null)" ]; then
  slots="$($BIN/ferrata-day1 vault-slots --stage bridge-import)" || die "vault-slots"
  until_ok 4 30 i3-fetch-import python3 -I $WT/lez-v03/scripts/fetch.py proof $F/import $slot $hash $VAULT "$slots" \
    || die "the proofs for the import at slot $slot"
fi

# ---- I6 ----
if [ ! -f "$STORE/tx/bridge-import/stage.json" ]; then
  step i6-import-20-sign d1 sign --keys $LK --state "$D" --store "$STORE" --stage bridge-import --identity $ID \
    --bridge-config $CFG --fetch $F/import || die "i6: sign"
fi
FERRATA_TESTNET_SEND=yes until_ok 6 60 i6-import-20-send d1 send --state "$D" --store "$STORE" --stage bridge-import \
  || die "i6: send"
step i6-import-20-status d1 status --state "$D" --store "$STORE" --stage bridge-import
r="$(ls "$STORE"/tx/bridge-import/[0-9][0-9].result.json 2>/dev/null | tail -n 1)"
[ -n "$r" ] || die "i6: no result file after send"
gate import "$(python3 -I -c '
import json, sys
r = json.load(open(sys.argv[1])); rec = json.load(open(sys.argv[2]))
print(json.dumps({"result": r, "record_slot": rec["slot"], "record_block_hash": rec["block_hash"]}))' "$r" "$O/raw/record.json")"
say "done: ImportRoot under record slot $slot (execution block $hash)"
