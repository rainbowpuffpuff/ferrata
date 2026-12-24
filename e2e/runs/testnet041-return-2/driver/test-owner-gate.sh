#!/usr/bin/env bash
# test-owner-gate.sh: the driver's s_owner_gate offline (watch and sleep stubbed; nothing is sent, no network). Case 1:
# no CONFIG_SEEN, no gate. Case 2: the approval file already there: the gate passes and keeps a copy. Case 3: the refusal
# file there: the gate stops (exit 1). Case 4: neither at first, the approval written while it waits: it passes after
# the next poll. Writes only under out/return2/tests/owner-gate.
set -uo pipefail
W=$W; H=$W/out/return2; D=$H/tests/owner-gate; rm -rf "$D"; mkdir -p "$D"
cat > "$D/test.conf" <<EOF2
ZONE=public; SEND=keystore; RUN=$D/run; RPC=http://127.0.0.1:1; VA=0x0000000000000000000000000000000000000001
REL=0x727d18759b2F120e228275D00a9690450E896cfD; PARAMS=/dev/null; T0=1; PARENT_TIP=3; PARENT_STATE=0x00
BURNS=/dev/null; LEZ_RPC=http://127.0.0.1:1
EOF2
fails=0
run_case() { # run_case NAME CONFIG_SEEN FILE_AT_START(approve|refuse|none) EXPECT(0|1)
  local name=$1 seen=$2 at=$3 want=$4 rc
  rm -rf "$D/run" "$D/APPROVED" "$D/REFUSED"; mkdir -p "$D/run"
  [ "$at" = approve ] && echo "yes (test)" > "$D/APPROVED"
  [ "$at" = refuse ] && echo "no (test)" > "$D/REFUSED"
  (
    export DRIVER_LIB=1
    . "$H/bin/driver.sh" "$D/test.conf"
    CUR=owner-gate; CONFIG_SEEN=$seen; APPROVAL=$D/APPROVED; REFUSAL=$D/REFUSED
    watch() { echo "watch $*" >> "$D/run/watch-calls.log"; }
    progress() { echo "progress: $*" >> "$D/run/progress.log"; }
    n=0; sleep() { n=$((n + 1)); [ "$name" = case4 ] && [ $n = 2 ] && echo "yes (written while waiting)" > "$D/APPROVED"; [ $n -gt 5 ] && exit 9; :; }
    s_owner_gate
  ) > "$D/$name.out" 2>&1; rc=$?
  if [ "$rc" = "$want" ]; then echo "PASS $name (exit $rc)"; else echo "FAIL $name: exit $rc, wanted $want"; fails=$((fails + 1)); fi
  sed 's/^/    /' "$D/$name.out" | tail -n 3
}
run_case case1 "" none 0
run_case case2 a3c816f5 approve 0
[ -s "$D/run/owner-approval.txt" ] && echo "PASS case2: the answer is kept in RUN/owner-approval.txt" || { echo "FAIL case2: no copy"; fails=$((fails + 1)); }
run_case case3 a3c816f5 refuse 1
run_case case4 a3c816f5 none 0
grep -c "^progress: waiting" "$D/run/progress.log" | sed 's/^/case4 polls before the answer: /'
[ -s "$D/run/watch-calls.log" ] && echo "case4: the channel was watched while waiting ($(wc -l < "$D/run/watch-calls.log") call)" || { echo "FAIL case4: no watch while waiting"; fails=$((fails + 1)); }
echo "failures: $fails"; exit $fails
