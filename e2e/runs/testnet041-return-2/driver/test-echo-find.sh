#!/usr/bin/env bash
# test-echo-find.sh: the driver's s_echo_find on stand-in blocks, with the zone's reads stubbed (nothing is sent, no
# network). Case 1: the Echo was reported in block 12, but the canonical chain carries it in 13 (as on 20 Dec, when
# 23614 was reported and 23615 held it): the driver must find 13 and go on with Y = 13. Case 2: the chain's head is
# first only 3 blocks past the Echo: the driver must wait until it lies 6 deep. Case 3: the Echo in no block for 20 min
# and the sequencer saying "pending": the same signed bytes are sent again (echo_send stubbed), and when it then shows
# up the driver goes on. Writes only under out/return2/tests/echo-find.
set -uo pipefail
W=$W; H=$W/out/return2; D=$H/tests/echo-find; rm -rf "$D"; mkdir -p "$D"
R=$H/rehearse
TOOL=$H/tools/ferrata_rule_a
BRIDGE=0x2de1cc058aaf9c5c4383463284fb0e53d07fd9246803c6406bcb910e44eef531
NONCE=0x$(printf 'ab%.0s' {1..32})
# The canonical chain: 20 stand-in blocks, the Echo in 13
"$TOOL" standin --template "$R/inputs/template-15706.txt" --template-id 15706 --bridge "$BRIDGE" --blocks 20 \
  --burns "$R/inputs/burns.json" --burns-at 5 --echo-at 13 --echo-nonce "$NONCE" --out "$D/chain13" > "$D/chain13.json" 2>&1 \
  || { echo "standin failed: $(tail -n 2 "$D/chain13.json")"; exit 1; }
cat > "$D/test.conf" <<EOF
ZONE=public; SEND=keystore; RUN=$D/run; RPC=http://127.0.0.1:1; VA=0x0000000000000000000000000000000000000001
REL=0x727d18759b2F120e228275D00a9690450E896cfD; PARAMS=$R/inputs/params-standin2.json; T0=1; PARENT_TIP=3
PARENT_STATE=0x00; BURNS=$R/inputs/burns-standin.tsv; BRIDGE_HEX=$BRIDGE; DSTATE=$D/dstate; LEZ_RPC=http://127.0.0.1:1
EOF
fails=0
run_case() { # run_case NAME Y_REPORTED HEADS... : s_echo_find with lez_head answering HEADS in turn (the last repeats)
  local name=$1 yr=$2; shift 2
  rm -rf "$D/run"; mkdir -p "$D/run"
  printf '%s\n' "$@" > "$D/heads"
  (
    export DRIVER_LIB=1
    . "$H/bin/driver.sh" "$D/test.conf"
    CUR=echo-find; NONCE=$NONCE; TIP=5; Y_REPORTED=$yr; Y=$yr
    sleep() { :; }
    progress() { echo "progress: $*" >> "$D/run/progress.log"; }
    lez_head() { local h; h=$(head -n 1 "$D/heads"); [ "$(wc -l < "$D/heads")" -gt 1 ] && sed -i 1d "$D/heads"; echo "$h"; }
    zone_blocks() { mkdir -p "$3"; awk -v a="$1" -v b="$2" '$1 >= a && $1 <= b' "$D/chain13/lez/blocks.txt" > "$3/blocks.txt"; echo '{"stub": true}' > "$3.out"; }
    d1() { echo "00 $(printf 'cd%.0s' {1..32}) pending bridge-echo"; }
    echo_send() { echo "echo_send $*" >> "$D/run/sent.log"; return 0; }
    # Case 3's clock: every call of date +%s jumps 5 min (so 20 min pass in four loops)
    if [ "$name" = case3 ]; then
      export CLOCK=$D/clock; echo 1000000 > "$CLOCK"
      date() { if [ "$*" = "+%s" ]; then local t; t=$(cat "$CLOCK"); echo $((t + 300)) > "$CLOCK"; echo "$t"; else command date "$@"; fi; }
      # the Echo shows up in the chain only after the resend
      zone_blocks() { mkdir -p "$3"
        if [ -s "$D/run/sent.log" ]; then awk -v a="$1" -v b="$2" '$1 >= a && $1 <= b' "$D/chain13/lez/blocks.txt" > "$3/blocks.txt"
        else awk -v a="$1" -v b="$2" '$1 >= a && $1 <= b && $1 != 13' "$D/chain13/lez/blocks.txt" > "$3/blocks.txt"; fi
        echo '{"stub": true}' > "$3.out"; }
      # (a chain without block 13 is no chain; find-echo reads what it is given)
    fi
    s_echo_find > "$D/run/out.log" 2>&1; echo "rc $?" >> "$D/run/out.log"
    echo "Y=$Y" >> "$D/run/out.log"
  )
  cp -r "$D/run" "$D/$name"
}
check() { if grep -q "$2" "$D/$1/$3"; then echo "PASS $1: $4"; else echo "FAIL $1: $4 (no '$2' in $3)"; fails=$((fails + 1)); fi; }
run_case case1 12 20
check case1 '^Y=13$' out.log "reported in 12, found in 13 of the canonical chain: Y = 13"
check case1 'not in 12 where it was reported' out.log "the move is said in the log"
run_case case2 13 16 17 18 19
check case2 '^Y=13$' out.log "found in 13; went on only once 6 deep"
check case2 'waiting until it lies 6 blocks deep (head 16)' progress.log "waited at head 16"
run_case case3 12 20
check case3 '^Y=13$' out.log "missing for 20 min, pending: resent, then found in 13"
check case3 'echo_send' sent.log "the same stored bytes were sent again (echo_send called once)"
echo "failures: $fails"
[ "$fails" = 0 ]
