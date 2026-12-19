#!/usr/bin/env bash
# driver.sh CONFIG: the return leg under rule (A), unattended, one step after another (out/rulea/RUN-ORDER.md R2-R13).
#
# CONFIG (a shell file) sets the run: ZONE (public | standin), SEND (keystore | impersonate), RPC, VA, REL, RUN and the
# rest (run/public.conf, rehearse/*.conf). Each step writes RUN/state/<step>.done when it has finished; a restart skips
# finished steps and resumes at the first unfinished one. Values that later steps need are kept in RUN/vars.sh. Every
# vault transaction is first made as an eth_call that must be accepted, and every expected refusal is checked as an
# eth_call too (RUN/probes.tsv); anything else stops the driver (exit 1) with the reason in RUN/progress.txt. One log
# per step (RUN/logs/<step>.log), the whole run in RUN/driver.log, every transaction in RUN/transactions.tsv.
#
#   ZONE public    the public LEZ testnet (blocks from LEZ_RPC; inscriptions from our node NODE); the Echo signed by
#                  payer-022 with ferrata-day1 (FERRATA_TESTNET_SEND=yes); releases planned by `ferrata release` with the
#                  run's wallets (U, RC)
#   ZONE standin   the stand-in zone (`ferrata_rule_a standin`), its burns crown-synthetic, its releases crown-release's
#   SEND keystore     Sepolia: the relayer's keystore, only with FERRATA_SEPOLIA_SEND=yes, only to the vault VA
#   SEND impersonate  my anvil fork: the relayer impersonated; FAST=1 moves anvil's clock over the waits
#   STOP_BEFORE=STEP  stop (exit 0) before that step: a partial rehearsal
#
# Steps: preflight support cand-build cand-prove cand-check submit release-prep wait-w beacon echo support-y
#        final-build final-prove final-check finalize release-wait release-b1 release-b2 replay done
set -uo pipefail
CONFIG=$(readlink -f "${1:?CONFIG}")
W=$W; HERE=$W/out/returnrun
. "$CONFIG"
: "${ZONE:?}" "${SEND:?}" "${RUN:?}" "${RPC:?}" "${VA:?}" "${REL:?}" "${PARAMS:?}" "${T0:?}" "${TIP:?}"
STATE=$RUN/state; LOGS=$RUN/logs; mkdir -p "$STATE" "$LOGS" "$RUN/tx"
C=$FW/home/.foundry/bin/cast
TOOL=$V/wt-testnet041-rulea/checkpoint/target/release/ferrata_rule_a
E=$V/wt-rt/bridge/target/release/ferrata-e2e
ABI=$V/wt-testnet041-rulea/vault/out
RELEASE_BIN=$V/rt-programs/release.bin
RID=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["releaseImageId"])' "$PARAMS")
BIN=${BIN:-$W/tmp/returnrun/bin}
ETH0=0x0000000000000000000000000000000000000000
TT='(uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32)'
SUB="submitCandidate($TT,address,bytes)"; FIN="finalize(uint256,$TT,bytes)"
REQ='(address,uint8,address,address,uint256,bytes32,bytes32)'; RELSIG="release($REQ,bytes)"
CANDSIG="candidates(bytes32)(bytes32,bytes32,uint64,uint32,uint48,uint32,uint64,address)"
VARS=$RUN/vars.sh; touch "$VARS"; . "$VARS"
export TMPDIR=$W/tmp/returnrun; mkdir -p "$TMPDIR"
CUR=-

# ---- logging and state ----------------------------------------------------------------------------------------
now() { date -u +%FT%TZ; }
say() { echo "$(now) [$CUR] $*" | tee -a "$RUN/driver.log" "$LOGS/$CUR.log" >&2; }
progress() { echo "$(now) step $CUR: $*" > "$RUN/progress.txt"; }
die() { say "STOP: $*"; progress "STOPPED: $*"; exit 1; }
setv() { echo "$1=$(printf '%q' "$2")" >> "$VARS"; printf -v "$1" '%s' "$2"; }   # kept across restarts
meta() { python3 -I -c 'import json,sys
v=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): v=v[int(k)] if isinstance(v,list) else v[k]
print(v)' "$1" "$2"; }

# ---- Ethereum ---------------------------------------------------------------------------------------------------
retry() { # retry CMD...: up to 6 tries, 10 s apart (public providers drop requests or lag a block)
  local i out
  for i in 1 2 3 4 5 6; do out=$("$@" 2>&1) && { echo "$out"; return 0; }; sleep 10; done
  echo "$out" >&2; return 1
}
vcall() { retry "$C" call "$VA" "$@" --rpc-url "$RPC" | awk '{print $1}'; }   # one value a line
chain_now() { retry "$C" block latest --field timestamp --rpc-url "$RPC"; }
errname() { python3 -I "$HERE/bin/errname.py" "$ABI" "$1" | head -n 1 | cut -d'(' -f1; }
call_as() { # call_as NAME EXPECTED FROM ARGS...: an eth_call to the vault (ARGS: SIG ARGS... or raw calldata);
            # EXPECTED is "accepted" or an error name, alternatives with |. Returns 0 when it is as expected.
  local name=$1 want=$2 from=$3 out rc got verdict i; shift 3
  for i in 1 2 3 4 5 6; do
    out=$("$C" call "$VA" "$@" --from "$from" --rpc-url "$RPC" 2>&1); rc=$?
    { echo "== $(now) $name"; echo "$out" | cut -c1-2000; } >> "$RUN/probes.log"
    if [ $rc -eq 0 ]; then got=accepted; break; fi
    if echo "$out" | grep -qi 'revert'; then got=$(errname "$out"); break; fi
    got=rpc-error; sleep 10
  done
  case "|$want|" in *"|$got|"*) verdict=PASS ;; *) verdict=FAIL ;; esac
  printf '%s\t%s\t%s\t%s\t%s\n' "$(now)" "$name" "$want" "$got" "$verdict" | tee -a "$RUN/probes.tsv" >&2
  [ $verdict = PASS ]
}
send_tx() { # send_tx NAME ARGS...: to the vault from the relayer (ARGS: SIG ARGS... or raw calldata); its eth_call
            # first; the hash kept in RUN/tx/NAME.hash before the receipt is awaited, so a restart only waits for it
  local name=$1 hash f="$RUN/tx/$1.json" nonce i st gas blk ts; shift
  if [ -s "$RUN/tx/$name.hash" ]; then
    hash=$(cat "$RUN/tx/$name.hash"); say "$name: sent before as $hash; its receipt"
  else
    call_as "$name (eth_call first)" accepted "$REL" "$@" || die "$name: the eth_call is refused (RUN/probes.log); nothing sent"
    if [ "$SEND" = keystore ]; then
      [ "${FERRATA_SEPOLIA_SEND:-}" = yes ] || die "$name: FERRATA_SEPOLIA_SEND=yes is not set; nothing sent"
      [ "$(retry "$C" chain-id --rpc-url "$RPC")" = 11155111 ] || die "$name: $RPC is not Sepolia"
      nonce=$(retry "$C" nonce "$REL" --rpc-url "$RPC") || die "$name: the relayer's nonce"
      local out
      for i in 1 2 3; do   # the same nonce each time: at most one of these can ever be included
        out=$("$C" send "$VA" "$@" --nonce "$nonce" --async --keystore "$K/relayer" --password-file "$K/relayer.pass" \
          --rpc-url "$RPC" 2>&1); echo "$out" | cut -c1-600 >> "$LOGS/$CUR.log"
        hash=$(echo "$out" | grep -o '0x[0-9a-fA-F]\{64\}' | tail -n 1)
        [ -n "$hash" ] && break
        echo "$out" | grep -qi 'nonce too low\|already known\|replacement' && die "$name: a transaction with relayer nonce $nonce exists already (cast: $(echo "$out" | tail -n 1 | cut -c1-200)); find it before a restart"
        sleep 15
      done
      [ -n "$hash" ] || die "$name: no transaction hash from cast send (relayer nonce $nonce): check the relayer's nonce before a restart"
      echo "$hash" > "$RUN/tx/$name.hash"; say "$name: sent $hash (relayer nonce $nonce)"
    else
      retry "$C" rpc anvil_impersonateAccount "$REL" --rpc-url "$RPC" > /dev/null
      hash=$("$C" send "$VA" "$@" --from "$REL" --unlocked --async --rpc-url "$RPC" 2>>"$LOGS/$CUR.log" | grep -o '0x[0-9a-fA-F]\{64\}' | tail -n 1)
      [ -n "$hash" ] || die "$name: no transaction hash from anvil"
      echo "$hash" > "$RUN/tx/$name.hash"; say "$name: sent $hash (impersonated, anvil)"
    fi
  fi
  for i in $(seq 1 120); do
    "$C" receipt "$hash" --json --rpc-url "$RPC" > "$f" 2>/dev/null && [ -s "$f" ] && break
    rm -f "$f"; progress "$name: waiting for the receipt of $hash"; sleep 10
  done
  [ -s "$f" ] || die "$name: no receipt for $hash after 20 min (still pending or dropped: check before a restart)"
  read -r st gas blk < <(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("status"), int(d.get("gasUsed","0x0"),16), int(d.get("blockNumber","0x0"),16))' "$f")
  ts=$(retry "$C" block "$blk" --field timestamp --rpc-url "$RPC")
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(now)" "$name" "$hash" "$blk" "$ts" "$gas" "$st" >> "$RUN/transactions.tsv"
  [ "$st" = 0x1 ] || die "$name: $hash reverted in block $blk"
  say "$name: $hash in block $blk (time $ts), status 1, $gas gas"
}
wait_until() { # wait_until TS WHAT [HOOK]: until Ethereum's newest block is at or after TS; HOOK runs about every 30 min
  local n t last=0
  while :; do
    n=$(chain_now) || { sleep 60; continue; }
    [ "$n" -ge "$1" ] && return 0
    t=$(( $1 - n ))
    progress "waiting for $2: chain time $n, $t s to go (until $(date -u -d @"$1" +%FT%TZ))"
    if [ -n "${3:-}" ] && [ $(( $(date +%s) - last )) -ge 1800 ]; then "$3"; last=$(date +%s); fi
    if [ "$SEND" = impersonate ] && [ "${FAST:-0}" = 1 ]; then
      retry "$C" rpc evm_setNextBlockTimestamp "$1" --rpc-url "$RPC" > /dev/null; retry "$C" rpc evm_mine --rpc-url "$RPC" > /dev/null
      continue
    fi
    sleep $(( t > 900 ? 300 : (t > 90 ? 30 : 5) ))
  done
}
journal_tuple() { python3 -I "$HERE/bin/vaultcall.py" "$1/checkpoint-a.prove/receipts/journal.hex" 2>/dev/null; }
tuple_with() { python3 -I -c 'import sys; f=sys.argv[1][1:-1].split(","); f[int(sys.argv[2])]=sys.argv[3]; print("("+",".join(f)+")")' "$@"; }

# ---- the zone -----------------------------------------------------------------------------------------------------
node_tip() { curl -sf -m 20 "$NODE/cryptarchia/info" | python3 -I -c 'import json,sys; d=json.load(sys.stdin)["cryptarchia_info"]; print(d["slot"], d["lib_slot"])'; }
scan() { # the channel's inscriptions from our node up to its tip less 60 slots, into SUP (resumes)
  local tip lib; read -r tip lib < <(node_tip) || return 1
  python3 -I "$HERE/bin/l1scan.py" "$SCAN_FROM" $(( tip - 60 )) "$SUP" >> "$LOGS/$CUR.log" 2>&1 || return 1
  echo "$tip $lib"
}
slot_of() { python3 -I -c 'import json,sys
s=[json.loads(l)["slot"] for l in open(sys.argv[1]) if json.loads(l).get("lez")==int(sys.argv[2])]
print(max(s) if s else "")' "$SUP/ops.jsonl" "$1"; }
read_zone() { # read_zone DIR TO: LEZ blocks T0..=TO, our node's blocks of their slots, our node's view
  local d=$1 to=$2 s1
  s1=$(slot_of "$to"); [ -n "$s1" ] || die "block $to is not in the scan"
  rm -rf "$d/lez" "$d/l1" "$d/view"
  retry "$TOOL" lez-blocks --rpc "$LEZ_RPC" --from "$T0" --to "$to" --out "$d/lez" --pace-ms 600 > "$d/lez.out" || die "reading LEZ blocks $T0..$to"
  retry "$TOOL" l1 --node "$NODE" --slot-from "$SLOT_FROM" --slot-to $(( s1 + 160 )) --out "$d/l1" > "$d/l1.out" || die "our node's blocks"
  retry "$TOOL" node --node "$NODE" --channel "$CH" --out "$d/view" > "$d/node.out" || die "our node's view"
  say "read: $(cat "$d/lez.out"); $(cat "$d/l1.out") (slots $SLOT_FROM..$(( s1 + 160 )))"
}
build_input() { # build_input DIR TIP [NONCE]: the guest's input DIR/checkpoint-a.{input,json}, run natively
  local d=$1 tip=$2 nonce=${3:-} extra=() src=()
  [ -n "$nonce" ] && extra=(--echo-nonce "$nonce")
  if [ "$ZONE" = public ]; then
    src=(--lez "$d/lez/blocks.txt" --l1 "$d/l1" --node-view "$d/view" --keys "$CKEYS" --config-tip "$CTIP" --posting-timeframe 900)
  else
    src=(--lez "$SZ/lez/blocks.txt" --l1 "$SZ/l1" --node-view "$SZ/node-view")
  fi
  "$TOOL" build --params "$PARAMS" "${src[@]}" --t0 "$T0" --tip "$tip" --prover "$REL" "${extra[@]}" \
    --out "$d" --name checkpoint-a > "$d/build.out" 2>&1
}
prove() { # prove DIR NAME: bin/prove.sh (THREADS, nice 5); adopts a finished proof, or waits for one running
  local d=$1 n=$2
  if [ -s "$d/$n.steps.txt" ] && grep -q '^prove DONE' "$d/$n.steps.txt"; then say "proof $d/$n: finished before; adopted"; return 0; fi
  if pgrep -f "prove.sh $d $n" > /dev/null || pgrep -f "prove.sh ${d#$HERE/} $n" > /dev/null; then
    say "proof $d/$n: running in another process; waiting for it"
    while pgrep -f "prove.sh $d $n" > /dev/null || pgrep -f "prove.sh ${d#$HERE/} $n" > /dev/null; do progress "waiting for the proof $d/$n ($(tail -n 1 "$d/$n.steps.txt"))"; sleep 30; done
  else
    progress "proving $d/$n"
    rm -f "$d/$n.steps.txt"
    THREADS=${THREADS:-14} bash "$HERE/bin/prove.sh" "$d" "$n" >> "$LOGS/$CUR.log" 2>&1
  fi
  grep -q '^prove DONE' "$d/$n.steps.txt" || die "the proof $d/$n failed ($(tail -n 1 "$d/$n.steps.txt"))"
  say "proof $d/$n: $(grep -h '^prove exit\|^p254 exit\|^wrap exit' "$d/$n.steps.txt" | awk '{print $1, $4, $5}' | paste -sd' ')"
}

# ---- the steps ----------------------------------------------------------------------------------------------------
s_preflight() {
  [ "$(retry "$C" chain-id --rpc-url "$RPC")" = 11155111 ] || die "chain id is not 11155111"
  local mode delta gs fs
  mode=$(vcall "mode()(uint8)"); delta=$(vcall "delta()(uint256)"); gs=$(vcall "genesisState()(bytes32)"); fs=$(vcall "finalState()(bytes32)")
  say "vault $VA: mode $mode, delta $delta s, turnSeconds $(vcall "turnSeconds()(uint256)") s, genesisState $gs, finalState $fs, checkpoints $(vcall "checkpointCount()(uint256)"), beacons $(vcall "beaconCount()(uint256)")"
  [ "$mode" = 0 ] || die "the vault is not in mode A"
  [ "$gs" = "$(meta "$PARAMS" genesisState)" ] || die "the vault's genesisState is not the params'"
  setv PARENT "$fs"
  say "relayer $REL: $("$C" balance "$REL" --ether --rpc-url "$RPC") ETH, nonce $("$C" nonce "$REL" --rpc-url "$RPC"); ETH escrowed $(vcall "escrowed(address)(uint256)" $ETH0) wei"
  if [ "$ZONE" = public ]; then
    local tip lib; read -r tip lib < <(node_tip) || die "our node at $NODE"
    say "our node: tip slot $tip, last irreversible slot $lib"
    for f in "$BIN/ferrata" "$BIN/ferrata-day1"; do [ -x "$f" ] || die "$f is missing"; done
    [ -d "$SUP" ] || { [ -n "${SUP_SEED:-}" ] && cp -a "$SUP_SEED" "$SUP"; }
  elif [ "$(vcall "escrowed(address)(uint256)" $ETH0)" = 0 ]; then
    # The stand-in vault holds nothing: two deposits of denomination 0 (0.001 ETH) and their fees, by a stand-in
    # depositor (impersonated on my fork), so that the two releases have escrow (as standin-rehearse.sh's).
    local -a FEES; mapfile -t FEES < <(vcall "fees(address,uint256,uint8)(uint256,uint256,uint256,uint256)" $ETH0 0 0)
    local total=$((1000000000000000 + FEES[0] + FEES[1])) i k
    retry "$C" rpc anvil_setBalance "$DEPOSITOR" 0x56BC75E2D63100000 --rpc-url "$RPC" > /dev/null
    retry "$C" rpc anvil_impersonateAccount "$DEPOSITOR" --rpc-url "$RPC" > /dev/null
    for i in 0 1; do
      k=$(vcall "depositCount(address)(uint64)" "$DEPOSITOR")
      "$C" send "$VA" "depositETH(uint8,bytes32,uint64)" 0 "$("$C" keccak "returnrun stand-in deposit $i")" "$k" --value "$total" \
        --from "$DEPOSITOR" --unlocked --rpc-url "$RPC" > /dev/null || die "the stand-in deposit $i"
    done
    say "stand-in escrow: two deposits of $total wei; ETH escrowed now $(vcall "escrowed(address)(uint256)" $ETH0) wei"
  fi
}
s_support() { # T and LAST: the block that completes T's support (the candidate's span ends there)
  if [ "$ZONE" = public ]; then
    scan > /dev/null || die "l1scan"
    local out; out=$(python3 -I "$HERE/bin/support.py" "$TIP" "$TIP" "$CKEYS8" "$SUP/ops.jsonl") || die "T = $TIP: support incomplete: $out"
    echo "$out" >> "$LOGS/$CUR.log"; setv LAST "$(echo "$out" | sed -n 's/.*LAST = \([0-9]*\).*/\1/p')"
    setv T_SLOT "$(slot_of "$TIP")"
  else
    "$TOOL" standin --template "$TEMPLATE" --template-id "$TEMPLATE_ID" --bridge "$BRIDGE" --blocks 5 --burns "$BURNS" --burns-at 2 \
      --out "$RUN/zone-candidate" > "$RUN/zone-candidate.json" 2>>"$LOGS/$CUR.log" || die "the stand-in zone"
    setv SZ "$RUN/zone-candidate"; setv LAST 5
  fi
  say "T = $TIP, LAST = $LAST"
}
s_cand_build() {
  local d=$RUN/cand; mkdir -p "$d"
  if [ -s "$d/checkpoint-a.json" ] && [ "$(meta "$d/checkpoint-a.json" native)" = accepted ] && [ -s "$d/checkpoint-a.input" ]; then
    say "candidate input built before: adopted ($(sha256sum < "$d/checkpoint-a.input" | cut -c1-16))"
  else
    [ "$ZONE" = public ] && read_zone "$d" "$LAST"
    build_input "$d" "$TIP" || die "the candidate's build: $(tail -n 3 "$d/build.out")"
  fi
  [ "$(meta "$d/checkpoint-a.json" native)" = accepted ] || die "the candidate's input is not accepted natively"
  [ "$(meta "$d/checkpoint-a.json" parentState)" = "$PARENT" ] || die "parentState $(meta "$d/checkpoint-a.json" parentState) is not the vault's finalState $PARENT"
  setv NEW "$(meta "$d/checkpoint-a.json" newState)"; setv BURNROOT "$(meta "$d/checkpoint-a.json" burnRoot)"
  setv BURNCOUNT "$(meta "$d/checkpoint-a.json" burnCount)"; setv CAND_BYTES "$(stat -c %s "$d/checkpoint-a.input")"
  say "candidate: y $(meta "$d/checkpoint-a.json" y), newState $NEW, burnRoot $BURNROOT ($BURNCOUNT burns), input $CAND_BYTES B"
}
s_cand_prove() { prove "$RUN/cand" checkpoint-a; }
s_cand_check() { # the vault's verdicts on the proven candidate, as eth_calls: the real one accepted, forged ones refused
  local -a P; mapfile -t P < <(journal_tuple "$RUN/cand"); local seal; seal=$(cat "$RUN/cand/checkpoint-a.prove/receipts/seal.hex")
  [ "$(echo "${P[0]}" | cut -d, -f4)" = "$NEW" ] || die "the proven journal's newState is not the build's"
  [ "${P[1],,}" = "${REL,,}" ] || die "the journal's prover ${P[1]} is not the relayer"
  local other=0x$(printf '9e%.0s' {1..32})
  call_as "candidate: its burn root replaced, the real seal" VerificationFailed "$REL" "$SUB" "$(tuple_with "${P[0]}" 4 "$other")" "${P[1]}" "$seal" || die "a forged candidate is not refused as expected"
  call_as "candidate: another prover named, the real seal" VerificationFailed "$REL" "$SUB" "${P[0]}" 0x000000000000000000000000000000000000dEaD "$seal" || die "another prover is not refused as expected"
  call_as "candidate: an Echo nonce in a candidate" EchoNonceNotZero "$REL" "$SUB" "$(tuple_with "${P[0]}" 8 "$other")" "${P[1]}" "$seal" || die "a candidate with an echo nonce is not refused as expected"
  local c; c=$(vcall "$CANDSIG" "$NEW" | sed -n 5p)
  if [ "${c:-0}" = 0 ]; then call_as "candidate: the real call" accepted "$REL" "$SUB" "${P[0]}" "${P[1]}" "$seal" || die "the real candidate is refused"; fi
}
s_submit() {
  local -a P; mapfile -t P < <(journal_tuple "$RUN/cand")
  local c; c=$(vcall "$CANDSIG" "$NEW" | sed -n 5p)
  if [ "${c:-0}" != 0 ] && [ ! -s "$RUN/tx/submit-candidate.hash" ]; then die "a candidate $NEW is on the vault already, not sent by this run"; fi
  send_tx submit-candidate "$SUB" "${P[0]}" "${P[1]}" "$(cat "$RUN/cand/checkpoint-a.prove/receipts/seal.hex")"
  local -a CD; mapfile -t CD < <(vcall "$CANDSIG" "$NEW")
  local s=${CD[4]} w=$(( ${CD[5]} + (${CD[3]} - 1) * $(vcall "turnSeconds()(uint256)") ))
  [ "${s:-0}" -gt 0 ] || die "the vault holds no candidate $NEW"
  setv SUBMITTED "$s"; setv WAIT "$w"; setv BEACON_AT $(( s + w )); setv SUB_BEACON $(( $(vcall "beaconCount()(uint256)") - 1 ))
  call_as "candidate: the same candidate again" CandidateAlreadySubmitted "$REL" "$SUB" "${P[0]}" "${P[1]}" "$(cat "$RUN/cand/checkpoint-a.prove/receipts/seal.hex")" || die "a resubmission is not refused as expected"
  say "candidate submitted at $s ($(date -u -d @"$s" +%FT%TZ)); t ${CD[3]}; W $w s; a beacon from $(date -u -d @$((s + w)) +%FT%TZ) on"
}
d1() { # ferrata-day1 against the public LEZ testnet in follow-head mode (as run022's bin/d1), with env.sh's r0vm (its
       # follower executes programs); sends only where the caller sets FERRATA_TESTNET_SEND=yes
  ( . $V/env.sh
    export FERRATA_SEQUENCER_REMOTE="$LEZ_RPC" FERRATA_DAY1_MAX_FEE_CAP=100000000 FERRATA_RPC_PACE_MS=600 TMPDIR="$W/tmp/returnrun"
    exec nice -n 5 "$BIN/ferrata-day1" "$@" --follow-head yes --rpc "$LEZ_RPC" )
}
ferrata() { ( export FERRATA_ETH_RPC=$RPC FERRATA_CHAIN_ID=11155111 FERRATA_VAULT=$VA FERRATA_FROM_BLOCK=$VAULT_BLOCK \
  FERRATA_SEQUENCER=$LEZ_RPC FERRATA_SEQUENCER_REMOTE=$LEZ_RPC FERRATA_BRIDGE_ACCOUNT=$BRIDGE_HEX FERRATA_ZONE_ID=$ZONE_ID \
  FERRATA_RPC_PACE_MS=600; nice -n 5 "$BIN/ferrata" "$@" ); }
rel_cli() { # rel_cli NAME WALLET plan|call ARGS...: `ferrata release` through the relayer against the candidate's burn root
            # (FERRATA_RELEASE_ROOT), the wallet's seed and LEZ wallet; up to 4 tries (Sepolia's RPC lags a block now and then)
  local n=$1 wal=$2 what=$3 i d=$RUN/release; shift 3
  for i in 1 2 3 4; do
    FERRATA_RELEASE_ROOT="$BURNROOT:$BURNCOUNT" ferrata --seed "$wal/seed.txt" --lez-wallet "$wal/lez-wallet" \
      --lez-password-file "$wal/lez.pass" --json release --relayer "$REL" "$@" > "$d/$n.$what.json" 2> "$d/$n.$what.err" && return 0
    say "ferrata release ($n, $what), try $i: $(grep -v '^get_block_range' "$d/$n.$what.err" | tail -n 2 | tr '\n' ' ' | cut -c1-300)"; sleep 30
  done
  return 1
}
release_files() { # release_files NAME: NAME's guest input, proof and vault calldata in RUN/release (b1: U's burn, b2: RC's)
  local n=$1 d=$RUN/release wal cr rq; mkdir -p "$d"; [ "$n" = b1 ] && wal=${U:-} || wal=${RC:-}
  [ -s "$d/$n.calldata" ] && return 0
  if [ "$ZONE" = public ]; then
    if [ ! -s "$d/$n.input" ]; then
      rel_cli "$n" "$wal" plan --input-out "$d/$n.input" || { rm -f "$d/$n.input"; return 1; }
    fi
  else
    [ -s "$d/releases.json" ] || "$E" crown-release --identity "$IDENTITY" --burns "$BURNS" --notes "$NOTES" --out-dir "$d" \
      > "$d/crown-release.out" 2>>"$LOGS/$CUR.log" || { say "crown-release failed"; return 1; }
    [ "$n" = b1 ] && cr=private || cr=public
    cp "$d/release-$cr.input" "$d/$n.input"; cp "$d/release-$cr.json" "$d/$n.json"
  fi
  ( IMAGE=$RID PROGRAM=$RELEASE_BIN prove "$d" "$n" ) || return 1
  if [ "$ZONE" = public ]; then
    rel_cli "$n" "$wal" call --seal "$d/$n.prove/receipts/seal.hex" || return 1
    python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["result"]["calldata"])' "$d/$n.call.json" > "$d/$n.calldata.tmp" || return 1
    # The same plan both times (the nullifier and the journal): the proof made from the first is the second's.
    [ "$(meta "$d/$n.plan.json" result.nullifier)" = "$(meta "$d/$n.call.json" result.nullifier)" ] || { say "$n: the two plans differ"; return 1; }
  else
    [ "$n" = b1 ] && cr=private || cr=public
    rq=$(python3 -I -c 'import json,sys; r=[x for x in json.load(open(sys.argv[1])) if x["name"]==sys.argv[2]][0]; print("(%s,0,%s,%s,%d,%s,%s)" % (r["token"], r["recipient"], r["relayer"], int(r["relayFee"],16), r["burnRoot"], r["nullifier"]))' "$d/releases.json" "$cr")
    "$C" calldata "$RELSIG" "$rq" "$(cat "$d/$n.prove/receipts/seal.hex")" > "$d/$n.calldata.tmp" || return 1
  fi
  python3 -I "$HERE/bin/relreq.py" "$(cat "$d/$n.calldata.tmp")" > "$d/$n.request.json" || return 1
  [ "$(meta "$d/$n.request.json" burnRoot)" = "$BURNROOT" ] || { say "$n: the release's burn root is not the candidate's"; return 1; }
  # The proof is of this request: its journal's words are the calldata's, and the vault's verifier accepts the seal
  # for sha256(journal) under the release image (an eth_call to the verifier the vault calls; nothing else is checked
  # there before the root is final).
  local dig ver
  dig=$(python3 -I "$HERE/bin/relcheck.py" "$d/$n.prove/receipts/journal.hex" "$d/$n.request.json" "$VA" 2>>"$LOGS/$CUR.log") || { say "$n: $dig"; return 1; }
  ver=$(vcall "verifier()(address)")
  retry "$C" call "$ver" "verify(bytes,bytes32,bytes32)" "$(cat "$d/$n.prove/receipts/seal.hex")" "$RID" "$dig" --rpc-url "$RPC" > /dev/null \
    || { say "$n: the vault's verifier $ver refuses the seal for the journal digest $dig"; return 1; }
  say "release $n: the vault's verifier accepts its seal for the journal digest $dig"
  mv "$d/$n.calldata.tmp" "$d/$n.calldata"
  say "release $n: recipient $(meta "$d/$n.request.json" recipient), relayer $(meta "$d/$n.request.json" relayer), relay fee $(meta "$d/$n.request.json" relayFee) wei, nullifier $(meta "$d/$n.request.json" nullifier)"
}
s_release_prep() { # both releases planned and proven against the candidate's burn root while it waits; the vault refuses
                   # them until the checkpoint is final. Not fatal: release-wait builds what is missing after finalize.
  local n
  for n in b1 b2; do
    if release_files "$n"; then
      call_as "release $n while the candidate waits (its burn root not final)" BurnRootNotAccepted "$REL" "$(cat "$RUN/release/$n.calldata")" \
        || die "release $n before the finalisation is not refused as expected"
    else
      say "release $n could not be prepared now (see the log); release-wait will try again after finalize"
    fi
  done
}
watch() { # during W (RUN-ORDER R6): T final on our node, and no configuration op on the channel since T0
  [ "$ZONE" = public ] || return 0
  local tl tip lib cfg
  tl=$(scan) || { say "watch: the scan failed (our node); again later"; return 0; }
  read -r tip lib <<< "$tl"
  cfg=$(python3 -I -c 'import json,sys
n=sum(1 for l in open(sys.argv[1]) if json.loads(l).get("opcode")==16 and json.loads(l)["slot"]>=int(sys.argv[2]))
print(n)' "$SUP/ops.jsonl" "$SLOT_FROM")
  echo "$(now) node tip $tip lib $lib; T's slot $T_SLOT final: $([ "$lib" -ge "$T_SLOT" ] && echo yes || echo no); configuration ops since slot $SLOT_FROM: $cfg" >> "$RUN/watch.log"
  [ "$cfg" = 0 ] || die "a channel configuration op since T0 (RUN/watch.log): the candidate's key set may be stale; a watcher should cancel it (NEEDS-OWNER)"
}
s_wait_w() {
  wait_until $(( BEACON_AT + 12 )) "W, the candidate's wait" watch
  if [ "$ZONE" = public ]; then watch; tail -n 1 "$RUN/watch.log" | grep -q 'final: yes' || die "T's inscription is not final on our node at the end of W"; fi
  say "W has passed: chain time $(chain_now)"
}
s_beacon() {
  local n ts nonce
  n=$(vcall "beaconCount()(uint256)")
  read -r ts nonce < <(vcall "beacons(uint256)(uint256,bytes32)" $((n - 1)) | paste -sd' ')
  if [ "$ts" -lt "$BEACON_AT" ]; then
    send_tx record-beacon "recordBeacon()"
    n=$(vcall "beaconCount()(uint256)")
    read -r ts nonce < <(vcall "beacons(uint256)(uint256,bytes32)" $((n - 1)) | paste -sd' ')
  else say "beacon $((n - 1)) at $ts is after S + W already: used"; fi
  [ "$ts" -ge "$BEACON_AT" ] || die "beacon $((n - 1)) at $ts is before S + W = $BEACON_AT"
  setv BEACON $((n - 1)); setv NONCE "$nonce"; setv BEACON_TS "$ts"
  say "beacon $BEACON at $ts ($(date -u -d @"$ts" +%FT%TZ)), nonce $NONCE"
}
s_echo() { # Echo{nonce} in a LEZ block Y > T
  if [ "$ZONE" = public ]; then
    [ "$SEND" = keystore ] || die "a rehearsal on the fork stops before the Echo (the Echo goes to the public LEZ testnet)"
    local st=$RUN/echo-store i ok=0 y f
    if [ ! -f "$DSTATE/ledger/follower.borsh" ] && [ -n "${DSTATE_SEED:-}" ]; then
      # The follower's chain data (public blocks and the state replayed from them; not its throwaway wallet), so that
      # ferrata-day1 replays only the blocks since then (run022's replay took hours).
      mkdir -p "$DSTATE/ledger"; for f in blocks.borsh follower.borsh channel-id.txt; do cp --reflink=auto "$DSTATE_SEED/$f" "$DSTATE/ledger/"; done
    fi
    if [ ! -s "$st/tx/bridge-echo/stage.json" ]; then
      progress "signing the Echo (the follower replays the blocks since its saved state)"
      d1 sign --keys "$LK" --state "$DSTATE" --store "$st" --stage bridge-echo --identity "$IDENT" --bridge-config "$BCFG" \
        --nonce "$NONCE" >> "$LOGS/$CUR.log" 2>&1 || die "signing the Echo"
      grep -q "${NONCE#0x}" "$st/tx/bridge-echo/stage.json" || die "the signed stage does not name the nonce $NONCE"
    fi
    for i in 1 2 3 4 5 6; do
      progress "sending the Echo, attempt $i"
      if FERRATA_TESTNET_SEND=yes d1 send --state "$DSTATE" --store "$st" --stage bridge-echo >> "$LOGS/$CUR.log" 2>&1; then ok=1; break; fi
      say "the Echo's send, attempt $i, failed; again in 60 s (the same stored bytes)"; sleep 60
    done
    [ $ok = 1 ] || die "the Echo is not in a block after 6 attempts"
    d1 status --state "$DSTATE" --store "$st" --stage bridge-echo > "$RUN/echo-status.out" 2>&1 || die "the Echo's status"
    y=$(grep -o 'in-block (block [0-9]*)' "$RUN/echo-status.out" | grep -o '[0-9]*' | head -n 1)
    [ -n "$y" ] && [ "$y" -gt "$TIP" ] || die "the Echo's block ($y) is not after T = $TIP (RUN/echo-status.out)"
    setv Y "$y"; setv ECHO_TX "$(awk '{print $2}' "$RUN/echo-status.out" | head -n 1)"
  else
    "$TOOL" standin --template "$TEMPLATE" --template-id "$TEMPLATE_ID" --bridge "$BRIDGE" --blocks 12 --burns "$BURNS" --burns-at 2 \
      --echo-at 8 --echo-nonce "$NONCE" --out "$RUN/zone-final" > "$RUN/zone-final.json" 2>>"$LOGS/$CUR.log" || die "the stand-in zone with the Echo"
    head -n 5 "$RUN/zone-candidate/lez/blocks.txt" | cmp -s - <(head -n 5 "$RUN/zone-final/lez/blocks.txt") || die "the zone changed below the Echo"
    setv SZ "$RUN/zone-final"; setv Y 8; setv ECHO_TX standin
  fi
  say "Echo{$NONCE} in LEZ block Y = $Y (tx $ECHO_TX)"
}
s_support_y() { # LAST2: the block that completes the support after Y
  if [ "$ZONE" = public ]; then
    local out
    while :; do
      if scan > /dev/null && out=$(python3 -I "$HERE/bin/support.py" "$TIP" "$Y" "$CKEYS8" "$SUP/ops.jsonl" 2>&1); then break; fi
      progress "waiting for the support after Y = $Y: $(echo "$out" | tail -n 1)"; sleep 120
    done
    echo "$out" >> "$LOGS/$CUR.log"; setv LAST2 "$(echo "$out" | sed -n 's/.*LAST = \([0-9]*\).*/\1/p')"
  else setv LAST2 12; fi
  say "support after Y complete: LAST2 = $LAST2"
}
s_final_build() {
  local d=$RUN/final i; mkdir -p "$d"
  for i in 1 2 3 4 5 6; do
    [ "$ZONE" = public ] && read_zone "$d" "$LAST2"
    build_input "$d" "$TIP" "$NONCE" && [ "$(meta "$d/checkpoint-a.json" native)" = accepted ] && break
    say "the finalisation's build, attempt $i: $(tail -n 2 "$d/build.out" | tr '\n' ' '); again in 5 min with a fresh read"
    [ "$ZONE" = public ] || die "the stand-in finalisation's build failed"
    sleep 300
  done
  [ "$(meta "$d/checkpoint-a.json" native)" = accepted ] || die "the finalisation's input is not accepted natively"
  [ "$(meta "$d/checkpoint-a.json" y)" = "$Y" ] || die "the build's Y $(meta "$d/checkpoint-a.json" y) is not the Echo's block $Y"
  [ "$(meta "$d/checkpoint-a.json" newState)" = "$NEW" ] || die "the finalisation's newState is not the candidate's"
  setv FINAL_BYTES "$(stat -c %s "$d/checkpoint-a.input")"
  say "finalisation: Y $Y, support $(python3 -I -c 'import json,sys; print(" ".join(str(s["id"]) for s in json.load(open(sys.argv[1]))["support"]))' "$d/checkpoint-a.json"), input $FINAL_BYTES B"
}
s_final_prove() { prove "$RUN/final" checkpoint-a; }
s_final_check() {
  local -a P; mapfile -t P < <(journal_tuple "$RUN/final"); local seal; seal=$(cat "$RUN/final/checkpoint-a.prove/receipts/seal.hex")
  [ "$(echo "${P[0]}" | cut -d, -f9)" = "$NONCE" ] || die "the final journal's echo nonce is not the beacon's"
  call_as "finalize: the candidate's own beacon (recorded at S, before S + W)" BeaconTooEarly "$REL" "$FIN" "$SUB_BEACON" "${P[0]}" "$seal" || die "an early beacon is not refused as expected"
  call_as "finalize: its burn root replaced, the real seal" CandidateMismatch "$REL" "$FIN" "$BEACON" "$(tuple_with "${P[0]}" 4 0x$(printf '9e%.0s' {1..32}))" "$seal" || die "a forged finalisation is not refused as expected"
  if [ "$(vcall "finalState()(bytes32)")" != "$NEW" ]; then call_as "finalize: the real call" accepted "$REL" "$FIN" "$BEACON" "${P[0]}" "$seal" || die "the real finalisation is refused"; fi
}
s_finalize() {
  local -a P; mapfile -t P < <(journal_tuple "$RUN/final")
  if [ "$(vcall "finalState()(bytes32)")" = "$NEW" ] && [ ! -s "$RUN/tx/finalize.hash" ]; then die "finalState is the candidate's, not by this run"; fi
  send_tx finalize "$FIN" "$BEACON" "${P[0]}" "$(cat "$RUN/final/checkpoint-a.prove/receipts/seal.hex")"
  [ "$(vcall "finalState()(bytes32)")" = "$NEW" ] || die "finalState is not the candidate's newState"
  local acc fat; read -r acc fat < <(vcall "burnRootStatus(bytes32)(bool,uint256)" "$BURNROOT" | paste -sd' ')
  [ "$acc" = true ] || die "the burn root is not accepted after finalize"
  setv FINALIZED_AT "$fat"; setv CP_INDEX $(( $(vcall "checkpointCount()(uint256)") - 1 ))
  say "finalized: finalState $NEW, checkpoint $CP_INDEX, burn root $BURNROOT accepted at $fat"
}
s_release_wait() {
  local delay rev opens n
  delay=$(vcall "releaseDelayFor(address,uint256)(uint256)" $ETH0 "$CP_INDEX"); rev=$(vcall "revokeWindow()(uint256)")
  opens=$(( FINALIZED_AT + delay )); [ "$delay" = "$rev" ] && opens=$((opens + 1))
  setv RELEASE_OPENS "$opens"
  if [ -s "$RUN/release/b1.calldata" ] && [ "$(chain_now)" -lt "$opens" ]; then
    call_as "release b1 inside its release delay ($delay s after finalize)" ReleaseDelayNotElapsed "$REL" "$(cat "$RUN/release/b1.calldata")" \
      || { [ "$(chain_now)" -ge "$opens" ] && say "the delay ended during the probe; not counted" || die "a release inside the delay is not refused as expected"; }
  fi
  for n in b1 b2; do release_files "$n" || die "release $n could not be prepared"; done
  wait_until $(( opens + 2 )) "the release delay ($delay s from $FINALIZED_AT)"
}
s_release() { # s_release NAME: the release through the relayer; the recipient's balance before and after
  local n=$1 rcpt b0 b1x; rcpt=$(meta "$RUN/release/$n.request.json" recipient)
  b0=$(retry "$C" balance "$rcpt" --rpc-url "$RPC")
  send_tx "release-$n" "$(cat "$RUN/release/$n.calldata")"
  b1x=$(retry "$C" balance "$rcpt" --rpc-url "$RPC")
  say "release $n: recipient $rcpt $b0 -> $b1x wei (+$(python3 -I -c 'import sys; print(int(sys.argv[2])-int(sys.argv[1]))' "$b0" "$b1x"))"
  printf '%s\t%s\t%s\t%s\n' "$n" "$rcpt" "$b0" "$b1x" >> "$RUN/balances.tsv"
}
s_release_b1() { s_release b1; }
s_release_b2() { s_release b2; }
s_replay() {
  local n; for n in b1 b2; do
    call_as "release $n again (replay)" NullifierAlreadyUsed "$REL" "$(cat "$RUN/release/$n.calldata")" || die "the replay of $n is not refused as expected"
  done
}
s_done() {
  say "the return leg is done: $(wc -l < "$RUN/transactions.tsv") vault transactions, probes $(grep -c PASS "$RUN/probes.tsv") PASS and $(grep -c FAIL "$RUN/probes.tsv") FAIL"
  if [ "$SEND" = keystore ]; then
    # The record: README from the run's files, copied, scrubbed and checked (record.sh exits 1 if a check fails), then
    # committed on testnet-041-rulea (local only; the brief's step 4).
    local WT=$V/wt-testnet041-rulea
    python3 -I "$HERE/bin/readme.py" >> "$LOGS/$CUR.log" 2>&1 || die "readme.py failed"
    bash "$HERE/bin/record.sh" >> "$LOGS/$CUR.log" 2>&1 || die "record.sh: a check failed (its log); nothing committed"
    git -C "$WT" add e2e/runs/testnet041-return-1 >> "$LOGS/$CUR.log" 2>&1 \
      && git -C "$WT" commit -q -m "e2e/runs/testnet041-return-1: the return leg on LEZ's public testnet and Sepolia, finished (rule (A): candidate, wait, beacon, Echo, finalisation, two releases); written by the driver's last step" >> "$LOGS/$CUR.log" 2>&1 \
      && say "record committed: $(git -C "$WT" log --oneline -1)" || say "the record is written but not committed (see the log)"
  fi
}

STEPS=(preflight support cand-build cand-prove cand-check submit release-prep wait-w beacon echo support-y final-build
       final-prove final-check finalize release-wait release-b1 release-b2 replay done)
echo "$(now) driver START $CONFIG (pid $$, ZONE $ZONE, SEND $SEND)" >> "$RUN/driver.log"
for CUR in "${STEPS[@]}"; do
  [ -f "$STATE/$CUR.done" ] && continue
  if [ -n "${STOP_BEFORE:-}" ] && [ "$CUR" = "$STOP_BEFORE" ]; then say "stopping before $CUR (STOP_BEFORE)"; progress "paused before $CUR"; exit 0; fi
  progress "running"; echo "## $(now) $CUR start" >> "$LOGS/$CUR.log"
  "s_${CUR//-/_}" || die "$CUR failed"
  date -u +%FT%TZ > "$STATE/$CUR.done"; say "done"
done
progress "the return leg is done"
