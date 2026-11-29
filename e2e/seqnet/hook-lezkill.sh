#!/usr/bin/env bash
# e2e/seqnet's hook for RFP-022 R.7 inside Logos Core: the module killed between a private claim's proof and its sending
# (run.sh lezkill NAME). lez/crown/session.sh x runs it while the zone runs; drive.sh has made the vault on anvil.
# ferrata_bridge_module in a headless Logos Core beside lez_core with our patch (run.sh build-lezcore), as hook-lezcore.sh:
#   1. seqnet-chain (the plain path: the zone's history and Ethereum, the reads kept beside lez_core's) and a headless
#      Logos Core with the module and lez_core; lez_core's copy of the user's LEZ wallet names e2e/netfault/holdproxy.py
#      in front of the zone's sequencer (every request forwarded unless the proxy is told otherwise);
#   2. the user's private deposit through the module, the operator's import and the gas drop's stand-in (ops.sh);
#   3. the kill: the proxy told `trap sendTransaction`, the module's private claim made (lez_core's wallet executes and
#      proves it inside Logos Core, then sends it): the proven transaction reaches the proxy, which holds it and never
#      forwards it; then every module host of the session SIGKILLed (ferrata_bridge_module's and lez_core's: the claim's
#      job and its proof were in their memory);
#   4. read from the chains, not through the module (ops.sh chain: the sequencer's own blocks through seqnet-txs): no
#      transaction applied on LEZ since the kill while the zone went on making blocks; the proxy's log: one
#      sendTransaction trapped, none forwarded;
#   5. the modules loaded again in the same Logos Core, the session opened again on the same wallet files (nothing the
#      killed run left was removed): the deposit claimable and no private holding (the module's scan, which reads the
#      deposit's nullifier account on LEZ), the claim made again and applied once (one private transaction, the bridge's
#      Issue visible), then the private burn and the release to a fresh address as hook-lezcore.sh (the entitlement
#      intact to Ethereum).
# Every check in $RUN/lezkill/checks.txt (PASS or FAIL); every module call in calls.jsonl; the proxy's log, the killed
# processes, each chain reading.
set -uo pipefail
. "$SEQNET_ENV"
. "$REPO/e2e/seqnet/common.sh"
M="$RUN/lezkill"; mkdir -p "$M"; : > "$M/checks.txt"
CHAIN_PORT=18700
LOGOSCTL="$T/logos/logosctl"; LGX_DIR="$T/logos/lgx-ferrata_bridge_module"; LEZ_PATCHED="$T/logos/lgx-lez_core-patched"
for x in "$LOGOSCTL" "$LGX_DIR" "$LEZ_PATCHED"; do [ -e "$x" ] || die "run.sh build-lezcore first ($x missing)"; done
fails=0
check() { # NAME EXPECTED ACTUAL
  local line; if [ "$2" = "$3" ]; then line="PASS $1"; else line="FAIL $1: expected [$2], got [$3]"; fails=$((fails + 1)); fi
  echo "$line" >> "$M/checks.txt"; say "R.7: $line"
}

# Logos Core (sockets in a short TMPDIR: a Unix socket path holds 107 bytes), and what is stopped at the end.
LT="$BESIDE_SHORT"; mkdir -p "$LT"
S="$W/core"; CHAIN_PID=""; HP_PID=""
finish() {
  TMPDIR="$LT" "$LOGOSCTL" --config-dir "$S" daemon stop >> "$M/logos-daemon.txt" 2>&1 || true
  ls "$S"/logs/ > /dev/null 2>&1 && tail -n 200 "$S"/logs/*.log 2>/dev/null | sed "s#$W/#<work>/#g; s#$T/#<tmp>/#g" > "$M/core-logs-tail.txt" || true
  curl -fsS -m 5 -d '{"method":"module.stop","params":{}}' "http://127.0.0.1:$CHAIN_PORT/" > /dev/null 2>&1 || true
  sleep 1; for p in $CHAIN_PID $HP_PID; do kill "$p" 2>/dev/null || true; done
}
trap finish EXIT

# 1. The chain service (the plain path), and the proxy in front of the sequencer for lez_core's wallet.
mkdir -p "$W/relayer-inbox"
"${PROVE[@]}" "$BIN/seqnet-chain" --listen "127.0.0.1:$CHAIN_PORT" --eth-rpc "$RPC" --chain-id 11155111 --vault "$VAULT" --from-block "$FROM" \
  --keystore "$KEYSTORE" --password-file "$U/eth.pass" --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" \
  --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" --bridge-program "$BRIDGE_BIN" --relayer-bin "$BIN/ferrata-relayer" \
  --relayer "$RELAYER" --relayer-state "$W/relayer" --relayer-inbox "$W/relayer-inbox" --mock "$MOCK" --prover "$DEPLOYER" \
  --release-image-id "$RELEASE_ID" --log "$M/chain-calls.jsonl" --proofs "$PROOFS" > "$W/seqnet-chain.log" 2>&1 &
CHAIN_PID=$!
for _ in $(seq 120); do curl -fsS -m 2 -d '{"method":"module.info","params":{}}' "http://127.0.0.1:$CHAIN_PORT/" > /dev/null 2>&1 && break; sleep 1; done
kill -0 $CHAIN_PID 2>/dev/null || { tail -n 20 "$W/seqnet-chain.log"; die "seqnet-chain did not start"; }
HP="$W/holdproxy"; mkdir -p "$HP"; echo pass > "$HP/ctl"
python3 -I "$REPO/e2e/netfault/holdproxy.py" --upstream "$SEQ" --port-file "$HP/port" --ctl "$HP/ctl" --log "$M/holdproxy.jsonl" \
  > "$HP/proxy.log" 2>&1 &
HP_PID=$!
for _ in $(seq 50); do [ -s "$HP/port" ] && break; sleep 0.2; done
[ -s "$HP/port" ] || die "holdproxy did not start"
PROXY="http://127.0.0.1:$(cat "$HP/port")"
say "seqnet-chain on 127.0.0.1:$CHAIN_PORT; holdproxy $PROXY in front of the sequencer $SEQ (lez_core's wallet only)"

dmode=(env RISC0_DEV_MODE=1); [ "$PROOFS" = real ] && dmode=(env -u RISC0_DEV_MODE)
ctl() { TMPDIR="$LT" "$LOGOSCTL" --config-dir "$S" "$@"; }
core_start() {
  mkdir -p "$S.home"
  # lez_core proves private transactions inside its module process: the zone's r0vm on its PATH and as RISC0_SERVER_PATH.
  "${dmode[@]}" RISC0_SERVER_PATH="${RISC0_SERVER_PATH:-}" PATH="${ZONE_BIN:-/nonexistent}:$PATH" TMPDIR="$LT" HOME="$S.home" \
    "$LOGOSCTL" --config-dir "$S" daemon start --detach >> "$M/logos-daemon.txt" 2>&1
}
modules_up() { # load lez_core and the module (installed once)
  ctl module load lez_core >> "$M/logos-daemon.txt" 2>&1 && ctl module load ferrata_bridge_module >> "$M/logos-daemon.txt" 2>&1
}
modules_again() { # after the kill (the daemon still runs): each module reloaded, or loaded if Logos Core dropped it, as
  # modules/scripts/send-stack-kill.sh's reload_hosts does
  local m
  for m in lez_core ferrata_bridge_module; do
    ctl module reload "$m" >> "$M/logos-daemon.txt" 2>&1 || ctl module load "$m" >> "$M/logos-daemon.txt" 2>&1 || return 1
  done
}
# The hosts of these modules in this session (logos_host ... --name MODULE ... S/...), as modules/scripts/
# send-stack-kill.sh finds them; Logos Core's own modules (capability_module and the rest) are left running.
host_pids() { # MODULE...
  local p a m
  for p in $(pgrep -f logos_host 2>/dev/null); do
    a=$(tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null) || continue
    case "$a" in *"$S/"*) ;; *) continue ;; esac
    for m in "$@"; do case "$a" in *"--name $m "*) echo "$p" ;; esac; done
  done
}
kill_hosts() { # MODULE...: each module's host SIGKILLed in the order given and waited for; its command line in kills.log first
  local m p
  for m in "$@"; do
    for p in $(host_pids "$m"); do
      printf '%s\t%s\t%s\n' "$m" "$p" "$(tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | sed "s#$W/#<work>/#g; s#$T/#<tmp>/#g" | cut -c1-300)" >> "$M/kills.log"
      kill -9 "$p" 2>/dev/null
      for _ in $(seq 50); do kill -0 "$p" 2>/dev/null || break; sleep 0.1; done
    done
  done
}
n=0
call() { # METHOD JSON: one call of the module's wallet, as the mini-app's view makes it; the line in calls.jsonl
  local method="$1" params="$2" req out rc t0 ms reply
  n=$((n + 1)); req="$W/req-$n.json"
  jq -c -n --arg m "$method" --argjson p "$params" '{method: $m, params: $p}' > "$req"
  t0=$(date +%s%N)
  out="$(ctl --timeout 3600000 call ferrata_bridge_module wallet "@$req" --json < /dev/null 2> "$W/call-$n.err")"; rc=$?
  ms=$(( ($(date +%s%N) - t0) / 1000000 ))
  # A failed call is logosctl's error envelope ({"status": "error", ...}, no result): kept as the error.
  reply="$(echo "$out" | jq -c 'if type == "object" and .result != null then (.result | if type == "string" then (fromjson? // .) else . end) else empty end' 2>/dev/null)"
  [ -n "$reply" ] || reply="$(jq -c -n --arg o "$out" --arg e "$(head -c 400 "$W/call-$n.err")" '{ok: false, error: ("logosctl: " + $o + " " + $e)}')"
  jq -c -n --arg m "$method" --argjson p "$params" --argjson r "$reply" --argjson ms "$ms" --argjson rc "$rc" --arg t "$(date -u +%FT%TZ)" \
    '{t: $t, method: $m, request: $p, reply: $r, ms: $ms, logosctl_exit: $rc}' | sed "s#$W/#<work>/#g; s#$T/#<tmp>/#g" >> "$M/calls.jsonl"
  echo "$reply" > "$W/reply-$n.json"
  say "wallet $method: $(echo "$reply" | jq -r 'if .ok then (.result | if type == "object" then del(.accounts, .lez, .detail, .calls) else . end | tostring | .[0:220]) else ("ERROR " + (.error | tostring | .[0:300])) end')"
  echo "$reply" | jq -e '.ok == true' > /dev/null
}
rm -rf "$S"; core_start || die "logosctl daemon start"
ctl install "$LGX_DIR"/*.lgx -y >> "$M/logos-daemon.txt" 2>&1 && ctl install "$LEZ_PATCHED"/*.lgx -y >> "$M/logos-daemon.txt" 2>&1 \
  && modules_up || die "Logos Core (install, load)"
( cd "$T/logos" && sha256sum lgx-ferrata_bridge_module/*.lgx lgx-lez_core-patched/*.lgx ) > "$M/lgx-sha256.txt"
say "Logos Core: ferrata_bridge_module and lez_core (patched) installed from their .lgx and loaded"

# The user's LEZ wallet inside lez_core: the storage seqnet-chain made from the seed, its config naming the proxy.
cp -r "$U/lez-wallet" "$W/lezcore-wallet"
jq --arg p "$PROXY" '.sequencer.sequencer_addr = $p' "$W/lezcore-wallet/wallet_config.json" > "$W/wallet_config.json.new" \
  && mv "$W/wallet_config.json.new" "$W/lezcore-wallet/wallet_config.json" && chmod 600 "$W/lezcore-wallet/wallet_config.json"
LEZ_OPEN="$(jq -c -n --arg c "$W/lezcore-wallet/wallet_config.json" --arg s "$W/lezcore-wallet/storage.json" --arg p "$U/lez.pass" \
  --arg b "$BRIDGE_BIN" '{via: "lez_core", wallet: {config: $c, storage: $s, password_file: $p}, program_bin: $b}')"
OPEN="$(jq -c -n --arg c "http://127.0.0.1:$CHAIN_PORT/" '{chain: $c}')"
call open "$OPEN" || die "open"
call lez "$LEZ_OPEN" || die "lez_core did not open the user's wallet"
check "lez_core's wallet names the proxy in front of the sequencer" "$PROXY/" "$(jq -r '.result.wallet.sequencer // "none"' "$W/reply-$n.json")"

# 2. The private deposit, its import, the gas drop's stand-in.
call scan '{}' || die "scan"
call price '{"denomination": 0}' || die "price"
call deposit '{"account": 0, "denomination": 0, "kind": "private"}' || die "deposit"
bash "$REPO/e2e/seqnet/ops.sh" import || die "ops.sh import"
bash "$REPO/e2e/seqnet/ops.sh" fund || die "ops.sh fund"
call scan '{}' || die "scan"
check "before the claim: leaf 0 claimable (the module)" "claimable" "$(jq -r '[.result.deposits[]? | select(.leaf_index == 0) | .state] | first // "none"' "$W/reply-$n.json")"
bash "$REPO/e2e/seqnet/ops.sh" chain > "$M/chain-before.json" || die "ops.sh chain"

# 3. The kill between the proof and its sending.
echo "trap sendTransaction" > "$HP/ctl"; rm -f "$HP/ctl.hit"
say "R.7: the proxy traps lez_core's next sendTransaction; the private claim started through the module"
( call claim '{"leaf_index": 0, "private": true, "wait": true}' ) > "$W/claim-1.out" 2>&1 &
CLAIM_PID=$!; n=$((n + 1))   # the subshell's call used this index
# Up to 45 min: the module gives lez_core's send (its proof first) 40 min (calls/src/lez.rs, SEND_MS).
for _ in $(seq 5400); do [ -s "$HP/ctl.hit" ] && break; kill -0 $CLAIM_PID 2>/dev/null || break; sleep 0.5; done
[ -s "$HP/ctl.hit" ] || { cat "$W/claim-1.out"; die "the claim ended before its sendTransaction reached the proxy"; }
say "R.7: the claim's proven transaction reached the proxy and is held there: $(tail -n 1 "$HP/ctl.hit")"
sleep 2
# The module first: once it is dead nothing can fall back to the chain service's own send (session.rs, submit); then
# lez_core, which holds the proof and waits for the trapped send's answer.
kill_hosts ferrata_bridge_module lez_core
check "the hosts of ferrata_bridge_module, then lez_core, SIGKILLed while the proven claim was held" "ferrata_bridge_module lez_core" \
  "$(cut -f1 "$M/kills.log" | tr '\n' ' ' | sed 's/ $//')"
# The claim's logosctl call ends once Logos Core sees its module gone; if it has not within 120 s it is stopped here.
for _ in $(seq 240); do kill -0 $CLAIM_PID 2>/dev/null || break; sleep 0.5; done
if kill -0 $CLAIM_PID 2>/dev/null; then
  say "R.7: the claim's logosctl call had not returned 120 s after the kill: stopped (TERM, then KILL)"
  for sig in TERM KILL; do
    for p in $(pgrep -f -- "--config-dir $S" 2>/dev/null); do
      tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q 'call ferrata_bridge_module' && kill -s "$sig" "$p" 2>/dev/null
    done
    for _ in $(seq 20); do kill -0 $CLAIM_PID 2>/dev/null || break; sleep 0.5; done
  done
  kill -0 $CLAIM_PID 2>/dev/null && kill -KILL $CLAIM_PID 2>/dev/null
fi
wait $CLAIM_PID 2>/dev/null
check "neither module's host left" "0" "$(host_pids ferrata_bridge_module lez_core | wc -w)"
check "the claim's call did not succeed" "false" "$(sed -n '$p' "$M/calls.jsonl" | jq -r '.reply.ok')"
sleep 3
check "the proxy: one sendTransaction trapped and its client gone, none forwarded" "1 1 0" \
  "$(jq -s -r '[.[] | select(.method == "sendTransaction")] as $s | [([$s[] | select(.action == "trapped (not forwarded)")] | length),
    ([$s[] | select(.action == "trapped request'"'"'s client gone")] | length), ([$s[] | select(.action | startswith("forwarded"))] | length)]
    | map(tostring) | join(" ")' "$M/holdproxy.jsonl")"
check "the proxy is back to pass" "pass" "$(cat "$HP/ctl")"

# 4. From the chains, not through the module.
for _ in 1 2 3; do sleep 10; done   # a few of the zone's blocks
bash "$REPO/e2e/seqnet/ops.sh" chain > "$M/chain-after-kill.json" || die "ops.sh chain"
# Every block carries LEZ's own per-block transactions: the user's are the private ones.
check "LEZ: no private transaction applied since the kill (count before = after)" \
  "$(jq '[.lez.txs[] | select(.kind == "private")] | length' "$M/chain-before.json")" \
  "$(jq '[.lez.txs[] | select(.kind == "private")] | length' "$M/chain-after-kill.json")"
check "LEZ: no bridge Issue anywhere yet (no claim applied)" "0" \
  "$(jq '[.lez.txs[] | select((.visible // "") | test("Issue"))] | length' "$M/chain-after-kill.json")"
check "LEZ: the zone went on making blocks" "yes" \
  "$(jq -n --slurpfile a "$M/chain-before.json" --slurpfile b "$M/chain-after-kill.json" -r 'if $b[0].lez.head > $a[0].lez.head then "yes" else "no" end')"

# 5. The modules loaded again, the session opened again on the same wallet files, the claim made again.
modules_again || die "module reload (after the kill)"
ctl module list --json < /dev/null > "$M/modules-after-kill.json" 2>&1 || true
# A reload may answer before the module's host serves calls: the session is opened again up to five times, 3 s apart.
for k in 1 2 3 4 5; do call open "$OPEN" && break; [ "$k" = 5 ] && die "open (after the kill)"; sleep 3; done
call lez "$LEZ_OPEN" || die "lez_core did not open the user's wallet again"
call scan '{}' || die "scan (after the kill)"
check "after the kill: leaf 0 claimable (the module, its wallet files as the kill left them)" "claimable" \
  "$(jq -r '[.result.deposits[]? | select(.leaf_index == 0) | .state] | first // "none"' "$W/reply-$n.json")"
check "after the kill: no private holding yet" "0" "$(jq -r '[.result.holdings[]? | select(.kind == "private")] | length' "$W/reply-$n.json")"
call claim '{"leaf_index": 0, "private": true, "wait": true}' || die "the private claim, again"
check "the claim made again was sent by lez_core (not the chain service's fallback)" "lez_core" "$(jq -r '.result.lez.via // "none"' "$W/reply-$n.json")"
call scan '{}' || die "scan"
check "the claim made again: leaf 0 claimed" "claimed" "$(jq -r '[.result.deposits[]? | select(.leaf_index == 0) | .state] | first // "none"' "$W/reply-$n.json")"
check "the claim made again: the private holding is the deposit's 0.001 ETH" "1000000000000000" \
  "$(jq -r '[.result.holdings[]? | select(.kind == "private") | .balance] | first // "0"' "$W/reply-$n.json")"
bash "$REPO/e2e/seqnet/ops.sh" chain > "$M/chain-after-claim.json" || die "ops.sh chain"
check "LEZ: exactly one private transaction applied since the kill, not reverted, the bridge's Read and Issue visible" "1 false Read,Issue" \
  "$(jq -n -r --slurpfile a "$M/chain-after-kill.json" --slurpfile b "$M/chain-after-claim.json" '
    ([$a[0].lez.txs[] | select(.kind == "private") | .tx]) as $old
    | [$b[0].lez.txs[] | select(.kind == "private" and ((.tx as $t | $old | index($t)) == null))] as $new
    | [($new | length), (if ($new | length) > 0 then ($new[0].reverted | tostring) else "none" end), ($new[0].visible // "none")]
    | map(tostring) | join(" ")')"
check "the proxy forwarded the second claim's sendTransaction, and only it" "1" \
  "$(jq -s -r '[.[] | select(.method == "sendTransaction" and (.action | startswith("forwarded")))] | length' "$M/holdproxy.jsonl")"

# The rest of the round trip: the burn and the release (the entitlement intact to Ethereum).
FRESH="$(cast wallet new --json | jq -r '.[0].address')"
echo "FRESH=$FRESH" >> "$SEQNET_ENV"
call burn "$(jq -c -n --arg r "$FRESH" '{account: 0, amount: "1000000000000000", private: true, recipient: $r, wait: true}')" || die "the private burn"
call scan '{}' || die "scan"
bash "$REPO/e2e/seqnet/ops.sh" checkpoint || die "ops.sh checkpoint"
if ! call release '{"burn_index": 0}'; then
  bash "$REPO/e2e/seqnet/ops.sh" pass-time 121 "the release delay (120 s after finalizeAttested)" || die "pass-time"
  call release '{"burn_index": 0}' || die "release"
fi
call lez_report '{}'; jq '.result' "$W/reply-$n.json" > "$M/lez-report.json"
bash "$REPO/e2e/seqnet/ops.sh" chain "$FRESH" > "$M/chain-end.json" || die "ops.sh chain"
# The vault's Release events (data words: amount, relayer, relay fee, burn root): one to the fresh address, for the whole
# denomination burned; the fresh address paid 997000000000000 wei, as every seqnet run's release has paid (the relay
# fee and the schedule's fees deducted).
check "Ethereum: one Release to the fresh address, of the 0.001 ETH burned; the fresh address holds 997000000000000 wei" \
  "1 1000000000000000 997000000000000" "$(python3 -I -c '
import json, sys
j = json.load(open(sys.argv[1])); fresh = sys.argv[2].lower()[2:]
logs = [l for l in j["eth"]["logs"].get("Release", []) if l["topics"][2][-40:].lower() == fresh]
amount = int(logs[0]["data"][2:66], 16) if logs else -1
print(len(logs), amount, j["eth"].get("fresh", {}).get("balance_wei", "?"))' "$M/chain-end.json" "$FRESH")"
records
say "R.7: $(grep -c '^PASS' "$M/checks.txt") passed, $fails failed"
[ "$fails" = 0 ] || die "R.7: $fails checks failed ($M/checks.txt)"
say "hook-lezkill: done"
