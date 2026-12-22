#!/usr/bin/env bash
# volume: payer-022's top-up of U's public /0, in tmux t041-volume-topup, while inbound.sh is stopped (one process at
# a time on the follower state $D and on payer-022's key: inbound.sh's ImportRoot is payer-022's too; inbound.sh is
# restarted after this; it was stopped between two polls while the import waited for the 13:49 updater session):
#   F3  native LEZ from payer-022 to U's public /0 -> gate fund-U2 (q.sh U-shield2 moves it to U's private /0)
# (R needs no top-up after the 12:14Z rebalance: 9 claims and 4 burns, ~82 M of its 100 M.)
# Why: a private claim is charged ~6.40 M and a private burn ~6.02 M, and the payer must also hold the refunded part of
# the reserve (~4.0 M) when it sends; U pays 19 transactions from private /0 (10 burns, 9 claims: ~118 M, plus ~4 M
# for the last reserve) and U-shield moved 106 M: ~16 M short without F3. Same `transfer` as F1/F2 (inbound.sh
# `fund`), restartable the same way.
set -uo pipefail
. $W/out/volume/bin/lib.sh
cd "$O" || exit 1
D=$W/tmp/volume/d1
say() { echo "$(date -u +%FT%TZ) topup: $*" | tee -a "$O/raw/topup.log"; }
die() { say "STOP: $*"; exit 1; }
d1() { nice -n 5 "$BIN/ferrata-day1" "$@" --follow-head yes --rpc "$URL"; }
gate() { printf '%s\n' "$2" > "$S/gate/$1.tmp" && mv "$S/gate/$1.tmp" "$S/gate/$1"; say "gate $1 open: $2"; }

say "waiting until no inbound.sh runs"
while pgrep -f "^bash $W/out/volume/bin/inbound.sh" > /dev/null; do sleep 10; done
say "no inbound.sh process"

fund() { # fund NAME GATE AMOUNT TO: as inbound.sh's
  local name=$1 g=$2 amt=$3 to=$4 rec=$O/raw/$1.json st j i
  [ -f "$S/gate/$g" ] && return 0
  if [ ! -f "$rec" ]; then
    FERRATA_TESTNET_SEND=yes step "$name" d1 transfer --from-key $LK/payer.key --to "$to" --amount "$amt" \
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
fund f3-fund-U2 fund-U2 30000000 2dP6zACNCVnpskbQTTkXDGvxqrhGXPmDaAgTJPBqEejf
say "done"
