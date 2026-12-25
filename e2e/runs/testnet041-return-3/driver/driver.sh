#!/usr/bin/env bash
# driver.sh CONFIG: return2's return leg under rule (A), unattended: ONE checkpoint over N burns (any mix of ETH and the
# test ERC-20, private and public, from any wallet), then one release per burn, each to its own recipient.
# Generalised from out/returnrun/bin/driver.sh (two burns, b1 and b2).
#
# CONFIG (a shell file) sets the run: ZONE (public | standin), SEND (keystore | impersonate), RPC, VA, REL, RUN, PARAMS,
# T0 (the vault's genesis tip), PARENT_TIP and PARENT_STATE (the last finalised checkpoint: its tip and the vault's
# finalState), BURNS (burns.tsv: one row per burn, bin/handoff2burns.py), and the rest (run/public.conf,
# rehearse/*.conf). Each step writes RUN/state/<step>.done when finished; a restart skips finished steps (and finished
# releases: RUN/state/release-<name>.done). Values later steps need are kept in RUN/vars.sh. Every vault transaction is
# first made as an eth_call that must be accepted, and every expected refusal is checked as an eth_call too
# (RUN/probes.tsv); anything else stops the driver (exit 1) with the reason in RUN/progress.txt.
#
# The parent: the vault's finalState is the state at PARENT_TIP. `ferrata_rule_a` (this lane's build, bin/build-tool.sh)
# rebuilds it from the vault's genesis tip T0 by the rule's own extension over T0+1..PARENT_TIP and checks its digest
# against finalState (`build --parent-tip --parent-state`); the input's blocks start at PARENT_TIP + 1.
#
#   ZONE public    the public LEZ testnet (blocks: the Finalized caches, then the RPC, bin/zone-blocks.py; inscriptions
#                  from our node NODE); the Echo signed by payer-022 with ferrata-day1 (FERRATA_TESTNET_SEND=yes);
#                  releases planned by `ferrata release --burn COUNTER` with each burn's wallet, its history scans read
#                  through bin/lez-proxy.py (LEZ_READ) so that the shared RPC is not asked for the whole chain each time
#   ZONE standin   the stand-in zone (`ferrata_rule_a standin`), its burns synthetic (bin/standin-burns.py), its releases
#                  crown-release's
#   SEND keystore     Sepolia: the relayer's keystore, only with FERRATA_SEPOLIA_SEND=yes, only to the vault VA
#   SEND impersonate  my anvil fork: the relayer impersonated; FAST=1 moves anvil's clock over the waits
#   STOP_BEFORE=STEP  stop (exit 0) before that step: a partial rehearsal
#   CONFIG_SEEN=TX    a channel configuration change inside the span, let through by the builder (`--config-seen`) only
#                     if it keeps the parent state's keys and posting timeframe, and recorded, not applied; the step
#                     owner-gate then waits, before anything is sent, for the owner's yes in the file APPROVAL (or stops
#                     at REFUSAL), and the watch during W counts every other configuration op
#
# Steps: preflight support cand-build cand-prove cand-check owner-gate submit release-prep wait-w beacon echo echo-find support-y
#        final-build final-prove final-check finalize release-wait releases replay done
set -uo pipefail
CONFIG=$(readlink -f "${1:?CONFIG}")
W=$W; HERE=$W/out/vault2/ret
. "$CONFIG"
: "${ZONE:?}" "${SEND:?}" "${RUN:?}" "${RPC:?}" "${VA:?}" "${REL:?}" "${PARAMS:?}" "${T0:?}" "${PARENT_TIP:?}" "${PARENT_STATE:?}" "${BURNS:?}"
STATE=$RUN/state; LOGS=$RUN/logs; mkdir -p "$STATE" "$LOGS" "$RUN/tx"
C=$FW/home/.foundry/bin/cast
TOOL=${TOOL:-$HERE/tools/ferrata_rule_a}
E=$V/wt-rt/bridge/target/release/ferrata-e2e
ABI=$V/wt-testnet041-return2/vault/out
RELEASE_BIN=$V/rt-programs/release.bin
RID=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["releaseImageId"])' "$PARAMS")
BIN=${BIN:-$HERE/tools}           # ferrata and ferrata-day1 as the returnrun lane built them (d75355fc), copied
ETH0=0x0000000000000000000000000000000000000000
TT='(uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32)'
SUB="submitCandidate($TT,address,bytes)"; FIN="finalize(uint256,$TT,bytes)"
REQ='(address,uint8,address,address,uint256,bytes32,bytes32)'; RELSIG="release($REQ,bytes)"
CANDSIG="candidates(bytes32)(bytes32,bytes32,uint64,uint32,uint48,uint32,uint64,address)"
VARS=$RUN/vars.sh; touch "$VARS"; . "$VARS"
export TMPDIR=$W/tmp/return2; mkdir -p "$TMPDIR"
export TOOL LEZ_RPC="${LEZ_RPC:-https://testnet.lez.logos.co}"
CUR=-

# ---- logging and state ----------------------------------------------------------------------------------------
now() { date -u +%FT%TZ; }
say() { echo "$(now) [$CUR] $*" | tee -a "$RUN/driver.log" "$LOGS/$CUR.log" >&2; }
progress() { echo "$(now) step $CUR: $*" > "$RUN/progress.txt.tmp" && mv "$RUN/progress.txt.tmp" "$RUN/progress.txt"; }
die() { say "STOP: $*"; progress "STOPPED: $*"; exit 1; }
setv() { echo "$1=$(printf '%q' "$2")" >> "$VARS"; printf -v "$1" '%s' "$2"; }   # kept across restarts
meta() { python3 -I -c 'import json,sys
v=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): v=v[int(k)] if isinstance(v,list) else v[k]
print(v)' "$1" "$2"; }
lc() { echo "${1,,}"; }

# ---- the burns (BURNS: burns.tsv, a header line, then one row per burn) ------------------------------------------
# columns: name kind token amount denomIndex lezTx lezBlock recipient seed lezWallet lezPass counter
burn_names() { awk -F'\t' 'NR > 1 && $1 != "" {print $1}' "$BURNS"; }
bf() { awk -F'\t' -v n="$1" -v f="$2" 'NR == 1 {for (i = 1; i <= NF; i++) col[$i] = i; next} $1 == n {print $col[f]; exit}' "$BURNS"; }
nburns() { burn_names | wc -l; }

# ---- Ethereum ---------------------------------------------------------------------------------------------------
retry() { # retry CMD...: up to 6 tries, 10 s apart (public providers drop requests or lag a block)
  local i out
  for i in 1 2 3 4 5 6; do out=$("$@" 2>&1) && { echo "$out"; return 0; }; sleep 10; done
  echo "$out" >&2; return 1
}
vcall() { retry "$C" call "$VA" "$@" --rpc-url "$RPC" | awk '{print $1}'; }   # one value a line
tcall() { local t=$1; shift; retry "$C" call "$t" "$@" --rpc-url "$RPC" | awk '{print $1}'; }
chain_now() { retry "$C" block latest --field timestamp --rpc-url "$RPC"; }
errname() { python3 -I "$HERE/bin/errname.py" "$ABI" "$1" | head -n 1 | cut -d'(' -f1; }
bal() { # bal TOKEN ADDR [BLOCK]: ETH in wei, a token in its base units; at BLOCK (a provider that lacks it yet answers with an error: retried)
  if [ "$(lc "$1")" = "$ETH0" ]; then retry "$C" balance "$2" --rpc-url "$RPC" ${3:+--block "$3"}; else tcall "$1" "balanceOf(address)(uint256)" "$2" ${3:+--block "$3"}; fi
}
settled() { # settled BLOCK: until three reads in a row know BLOCK (the public endpoint's servers can lag each other; 2 min at most)
  local i n k=0
  for i in $(seq 1 60); do
    n=$("$C" block-number --rpc-url "$RPC" 2>/dev/null) && [ "${n:-0}" -ge "$1" ] && k=$((k + 1)) || k=0
    [ $k -ge 3 ] && return 0; sleep 2
  done
}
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
funds_ok() { # funds_ok NAME ARGS...: the relayer can pay this call's gas at today's price with a margin of 2; a price over
             # GAS_CEIL_WEI (default 50 gwei) waits (up to 3 h, rechecked every 10 min) rather than overpay
  local name=$1 gas price balance need i; shift
  for i in $(seq 1 18); do
    gas=$(retry "$C" estimate "$VA" "$@" --from "$REL" --rpc-url "$RPC") || return 0   # the eth_call decides; no estimate, no check
    price=$(retry "$C" gas-price --rpc-url "$RPC") || return 0
    balance=$(retry "$C" balance "$REL" --rpc-url "$RPC") || return 0
    need=$(python3 -I -c 'import sys; print(2 * int(sys.argv[1]) * int(sys.argv[2]))' "$gas" "$price")
    if [ "$price" -gt "${GAS_CEIL_WEI:-50000000000}" ]; then
      progress "$name: Sepolia's gas price is $price wei, above ${GAS_CEIL_WEI:-50000000000}: waiting 10 min (try $i of 18)"; sleep 600; continue
    fi
    python3 -I -c 'import sys; sys.exit(0 if int(sys.argv[1]) >= int(sys.argv[2]) else 1)' "$balance" "$need" && return 0
    die "$name: the relayer $REL holds $balance wei; this call needs about $need wei ($gas gas at $price wei, margin 2): NEEDS-OWNER (a top-up of the relayer)"
  done
  die "$name: Sepolia's gas price stayed above ${GAS_CEIL_WEI:-50000000000} wei for 3 h"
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
      funds_ok "$name" "$@"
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
    if [ -n "${3:-}" ] && [ $(( $(date +%s) - last )) -ge 1800 ]; then "$3" "$t"; last=$(date +%s); fi
    if [ "$SEND" = impersonate ] && [ "${FAST:-0}" = 1 ]; then
      retry "$C" rpc evm_setNextBlockTimestamp "$1" --rpc-url "$RPC" > /dev/null; retry "$C" rpc evm_mine --rpc-url "$RPC" > /dev/null
      continue
    fi
    sleep $(( t > 900 ? 300 : (t > 90 ? 30 : 5) ))
  done
}
fee_index() { # fee_index TOKEN: the token's fee schedule in force now (the vault's _feesInForce, the CLI's release_fees):
              # feeState's current, or current + 1 once an announced schedule's time has come
  local cur pend now; read -r cur pend < <(vcall "feeState(address)(uint64,uint64)" "$1" | paste -sd' ')
  now=$(chain_now)
  if [ "${pend:-0}" != 0 ] && [ "$now" -ge "$pend" ]; then echo $((cur + 1)); else echo "${cur:-0}"; fi
}
journal_tuple() { python3 -I "$HERE/bin/vaultcall.py" "$1/checkpoint-a.prove/receipts/journal.hex" 2>/dev/null; }
tuple_with() { python3 -I -c 'import sys; f=sys.argv[1][1:-1].split(","); f[int(sys.argv[2])]=sys.argv[3]; print("("+",".join(f)+")")' "$@"; }

# ---- the zone -----------------------------------------------------------------------------------------------------
node_tip() { curl -sf -m 20 "$NODE/cryptarchia/info" | python3 -I -c 'import json,sys; d=json.load(sys.stdin)["cryptarchia_info"]; print(d["slot"], d["lib_slot"])'; }
lez_balance() { # lez_balance ACCOUNT_ID: a public account's native balance (getAccountBalance), or "?"
  curl -sf -m 20 -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getAccountBalance\",\"params\":[\"$1\"]}" "$LEZ_RPC" \
    | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["result"])' 2>/dev/null || echo "?"; }
lez_head() { curl -sf -m 20 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "$LEZ_RPC" | python3 -I -c 'import json,sys; print(int(json.load(sys.stdin)["result"]))'; }
scan() { # the channel's inscriptions from our node up to its tip less 60 slots, into SUP (resumes)
  local tip lib; read -r tip lib < <(node_tip) || return 1
  python3 -I "$HERE/bin/l1scan.py" "$SCAN_FROM" $(( tip - 60 )) "$SUP" >> "$LOGS/$CUR.log" 2>&1 || return 1
  echo "$tip $lib"
}
slot_of() { python3 -I -c 'import json,sys
s=[json.loads(l)["slot"] for l in open(sys.argv[1]) if json.loads(l).get("lez")==int(sys.argv[2])]
print(max(s) if s else "")' "$SUP/ops.jsonl" "$1"; }
max_scanned() { python3 -I -c 'import json,sys
print(max((json.loads(l).get("lez") or 0) for l in open(sys.argv[1]) if json.loads(l).get("opcode")==17))' "$SUP/ops.jsonl"; }
zone_blocks() { # zone_blocks FROM TO DIR: LEZ blocks FROM..=TO into DIR/blocks.txt (caches first; the RPC paced, through
                # the read proxy when it answers, so that all of this lane's reads share one pace)
  local i rd=$LEZ_RPC; mkdir -p "$(dirname "$3")"
  proxy_up 2>/dev/null && [ -n "${LEZ_READ:-}" ] && rd=$LEZ_READ
  for i in 1 2 3 4; do
    LEZ_RPC=$rd python3 -I "$HERE/bin/zone-blocks.py" "$1" "$2" "$3" --pace-ms "${PACE_MS:-1000}" ${EXTRA_BLOCKS:+--extra "$EXTRA_BLOCKS"} \
      > "$3.out" 2>&1 && return 0
    [ $i = 2 ] && rd=$LEZ_RPC   # the proxy failing: the RPC itself
    say "zone-blocks $1..$2, try $i: $(tail -n 2 "$3.out" | tr '\n' ' ' | cut -c1-300)"; sleep 60
  done
  return 1
}
read_zone() { # read_zone DIR TO: LEZ blocks T0..=TO, our node's blocks of their slots, our node's view
  local d=$1 to=$2 s1
  s1=$(slot_of "$to"); [ -n "$s1" ] || die "block $to is not in the scan"
  rm -rf "$d/l1" "$d/view"; mkdir -p "$d"
  zone_blocks "$T0" "$to" "$d/lez" || die "reading LEZ blocks $T0..$to"
  retry "$TOOL" l1 --node "$NODE" --slot-from "$SLOT_FROM" --slot-to $(( s1 + 160 )) --out "$d/l1" > "$d/l1.out" || die "our node's blocks"
  retry "$TOOL" node --node "$NODE" --channel "$CH" --out "$d/view" > "$d/node.out" || die "our node's view"
  say "read: $(tail -n 1 "$d/lez.out" | cut -c1-240); $(cat "$d/l1.out") (slots $SLOT_FROM..$(( s1 + 160 )))"
}
build_input() { # build_input DIR TIP [NONCE]: the guest's input DIR/checkpoint-a.{input,json}, run natively
  local d=$1 tip=$2 nonce=${3:-} extra=() src=()
  [ -n "$nonce" ] && extra=(--echo-nonce "$nonce")
  if [ "$ZONE" = public ]; then
    src=(--lez "$d/lez/blocks.txt" --l1 "$d/l1" --node-view "$d/view" --keys "$CKEYS" --config-tip "$CTIP" --posting-timeframe 900)
  else
    src=(--lez "$SZ/lez/blocks.txt" --l1 "$SZ/l1" --node-view "$SZ/node-view")
  fi
  "$TOOL" build --params "$PARAMS" "${src[@]}" --t0 "$T0" --parent-tip "$PARENT_TIP" --parent-state "$PARENT" --tip "$tip" \
    --prover "$REL" "${extra[@]}" ${CONFIG_SEEN:+--config-seen "$CONFIG_SEEN"} --out "$d" --name checkpoint-a > "$d/build.out" 2>&1
}
prove() { # prove DIR NAME: bin/prove.sh (THREADS, nice 5); adopts a finished proof, or waits for one running
  local d=$1 n=$2
  if [ -s "$d/$n.steps.txt" ] && grep -q '^prove DONE' "$d/$n.steps.txt"; then say "proof $d/$n: finished before; adopted"; return 0; fi
  if pgrep -f "prove.sh $d $n\$" > /dev/null; then
    say "proof $d/$n: running in another process; waiting for it"
    while pgrep -f "prove.sh $d $n\$" > /dev/null; do progress "waiting for the proof $d/$n ($(tail -n 1 "$d/$n.steps.txt"))"; sleep 30; done
  else
    progress "proving $d/$n ($(threads) threads)"
    rm -f "$d/$n.steps.txt"
    THREADS=$(threads) bash "$HERE/bin/prove.sh" "$d" "$n" >> "$LOGS/$CUR.log" 2>&1
  fi
  grep -q '^prove DONE' "$d/$n.steps.txt" || die "the proof $d/$n failed ($(tail -n 1 "$d/$n.steps.txt"))"
  say "proof $d/$n: $(grep -h '^exec exit\|^prove exit\|^p254 exit\|^wrap exit' "$d/$n.steps.txt" | awk '{print $1, $4, $5}' | paste -sd' ')"
}
threads() { # THREADS, but THREADS_EARLY (4) while the volume lane's burns are not all in blocks (its handoff not written)
  if [ -n "${THREADS_EARLY:-}" ] && [ ! -s "$W/out/volume/handoff.md" ]; then echo "$THREADS_EARLY"; else echo "${THREADS:-14}"; fi
}

# ---- LEZ reads for `ferrata release` through the local cache proxy ------------------------------------------------
proxy_up() { # LEZ_READ answers, or the proxy is started in tmux t041-trips-v32-proxy (bin/lez-proxy.py, read only)
  [ -n "${LEZ_READ:-}" ] || return 0
  curl -sf -m 10 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "$LEZ_READ" > /dev/null && return 0
  local port=${LEZ_READ##*:}
  tmux has-session -t t041-trips-v32-proxy 2>/dev/null && tmux kill-session -t t041-trips-v32-proxy
  tmux new-session -d -s t041-trips-v32-proxy "python3 -I $HERE/bin/lez-proxy.py $port --pace-ms ${PACE_MS:-1000} --log $RUN/lez-proxy.log"
  sleep 3
  curl -sf -m 10 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "$LEZ_READ" > /dev/null
}
CLI_TRY=0
ferrata() { # the CLI against Sepolia and the zone; its zone reads through LEZ_READ when set. Its Sepolia reads include
            # eth_getLogs from VAULT_BLOCK (released nullifiers), which publicnode refuses since 22 Dec ("pruned history"):
            # CLI_RPCS (default RPC), the next one on each call
  local zr=${LEZ_READ:-$LEZ_RPC} er; local -a rs=(${CLI_RPCS:-$RPC})
  er=${rs[$(( CLI_TRY % ${#rs[@]} ))]}; CLI_TRY=$((CLI_TRY + 1))
  ( export FERRATA_ETH_RPC=$er FERRATA_CHAIN_ID=11155111 FERRATA_VAULT=$VA FERRATA_FROM_BLOCK=$VAULT_BLOCK \
    FERRATA_SEQUENCER=$zr FERRATA_SEQUENCER_REMOTE=$zr FERRATA_BRIDGE_ACCOUNT=$BRIDGE_HEX FERRATA_ZONE_ID=$ZONE_ID \
    FERRATA_RPC_PACE_MS=${PACE_MS:-1000}; nice -n 5 "$BIN/ferrata" "$@" ); }
wallet_free() { # wallet_free DIR: wait (up to 60 min) while another process uses this LEZ wallet (the volume lane's)
  local i
  for i in $(seq 1 60); do
    pgrep -f -- "--lez-wallet $1( |\$)" > /dev/null || return 0
    progress "waiting for another process to release the wallet $1"; sleep 60
  done
  return 1
}
w_args() { echo --seed "$(bf "$1" seed)" --lez-wallet "$(bf "$1" lezWallet)" --lez-password-file "$(bf "$1" lezPass)"; }
burn_counter() { # burn_counter NAME: the wallet's burn counter of NAME's burn: burns.tsv's, else `ferrata recover`'s
                 # line whose recipient is NAME's (one recover per wallet, kept in RUN/recover/)
  local n=$1 c wal key f
  c=$(bf "$n" counter); [[ "$c" =~ ^[0-9]+$ ]] && { echo "$c"; return 0; }
  wal=$(bf "$n" lezWallet); key=$(echo "$wal" | sha256sum | cut -c1-12); f=$RUN/recover/$key.json; mkdir -p "$RUN/recover"
  if [ ! -s "$f" ]; then
    wallet_free "$wal" || return 1
    proxy_up || say "the LEZ read proxy is not answering; recover reads the RPC itself"
    ferrata $(w_args "$n") --json recover > "$f.tmp" 2> "$RUN/recover/$key.err" || { rm -f "$f.tmp"; return 1; }
    grep '^{' "$f.tmp" | tail -n 1 > "$f"; rm -f "$f.tmp"
  fi
  python3 -I - "$f" "$(bf "$n" recipient)" <<'PY'
import json, re, sys
rep = json.load(open(sys.argv[1]))["report"]
want = sys.argv[2].lower()
hits = [m for m in (re.search(r"^\s*i\s+(\d+)\s+burn\s+(\d+)\s+.*\bto (0x[0-9a-fA-F]{40})\b", l) for l in rep) if m and m.group(3).lower() == want]
if len(hits) != 1:
    sys.exit(f"{len(hits)} burns of this seed go to {want}")
print(hits[0].group(1))
PY
}
rel_cli() { # rel_cli NAME plan|call ARGS...: `ferrata release --burn COUNTER --relayer REL` with NAME's wallet against
            # the candidate's burn root (FERRATA_RELEASE_ROOT); up to 4 tries (Sepolia's RPC lags a block now and then)
  local n=$1 what=$2 i d=$RUN/release ctr wal; shift 2
  ctr=$(burn_counter "$n") || { say "$n: no burn counter (RUN/recover/)"; return 1; }
  wal=$(bf "$n" lezWallet); wallet_free "$wal" || { say "$n: the wallet $wal stays busy"; return 1; }
  proxy_up || say "the LEZ read proxy is not answering; the CLI reads the RPC itself"
  for i in 1 2 3 4; do
    FERRATA_RELEASE_ROOT="$BURNROOT:$BURNCOUNT" ferrata $(w_args "$n") --json release --burn "$ctr" --relayer "$REL" "$@" \
      > "$d/$n.$what.json" 2> "$d/$n.$what.err" && return 0
    say "ferrata release ($n, $what), try $i: $(grep -v '^get_block_range' "$d/$n.$what.err" | tail -n 2 | tr '\n' ' ' | cut -c1-300)"
    [ $i = 2 ] && [ -n "${LEZ_READ:-}" ] && { say "$n: once more straight to the RPC (not through the proxy)"; local LEZ_READ=; }
    sleep 30
  done
  return 1
}
release_files() { # release_files NAME: NAME's guest input, proof and vault calldata in RUN/release
  local n=$1 d=$RUN/release rq; mkdir -p "$d"
  [ -s "$d/$n.calldata" ] && return 0
  if [ "$ZONE" = public ]; then
    if [ ! -s "$d/$n.input" ]; then
      rel_cli "$n" plan --input-out "$d/$n.input" || { rm -f "$d/$n.input"; return 1; }
    fi
  else
    [ -s "$d/releases.json" ] || "$E" crown-release --identity "$IDENTITY" --burns "$SBURNS" --notes "$NOTES" --out-dir "$d" \
      > "$d/crown-release.out" 2>>"$LOGS/$CUR.log" || { say "crown-release failed"; return 1; }
    cp "$d/release-$n.input" "$d/$n.input"; cp "$d/release-$n.json" "$d/$n.json"
  fi
  ( IMAGE=$RID PROGRAM=$RELEASE_BIN prove "$d" "$n" ) || return 1
  if [ "$ZONE" = public ]; then
    rel_cli "$n" call --seal "$d/$n.prove/receipts/seal.hex" || return 1
    python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["result"]["calldata"])' "$d/$n.call.json" > "$d/$n.calldata.tmp" || return 1
    # The same plan both times (the nullifier and the journal): the proof made from the first is the second's.
    [ "$(meta "$d/$n.plan.json" result.nullifier)" = "$(meta "$d/$n.call.json" result.nullifier)" ] || { say "$n: the two plans differ"; return 1; }
  else
    rq=$(python3 -I -c 'import json,sys; r=[x for x in json.load(open(sys.argv[1])) if x["name"]==sys.argv[2]][0]; print("(%s,%d,%s,%s,%d,%s,%s)" % (r["token"], int(r["denomIndex"] or 0), r["recipient"], r["relayer"], int(r["relayFee"],16), r["burnRoot"], r["nullifier"]))' "$d/releases.json" "$n")
    "$C" calldata "$RELSIG" "$rq" "$(cat "$d/$n.prove/receipts/seal.hex")" > "$d/$n.calldata.tmp" || return 1
  fi
  python3 -I "$HERE/bin/relreq.py" "$(cat "$d/$n.calldata.tmp")" > "$d/$n.request.json" || return 1
  # The request is this burn's: the candidate's root, the recipient, token and denomination burns.tsv names.
  [ "$(meta "$d/$n.request.json" burnRoot)" = "$BURNROOT" ] || { say "$n: the release's burn root is not the candidate's"; return 1; }
  [ "$(lc "$(meta "$d/$n.request.json" recipient)")" = "$(lc "$(bf "$n" recipient)")" ] || { say "$n: the release's recipient is not burns.tsv's"; return 1; }
  [ "$(lc "$(meta "$d/$n.request.json" token)")" = "$(lc "$(bf "$n" token)")" ] || { say "$n: the release's token is not burns.tsv's"; return 1; }
  [ "$(meta "$d/$n.request.json" denomIndex)" = "$(bf "$n" denomIndex)" ] || { say "$n: the release's denomination is not burns.tsv's"; return 1; }
  # The proof is of this request: its journal's words are the calldata's, and the vault's verifier accepts the seal
  # for sha256(journal) under the release image (an eth_call to the verifier the vault calls).
  local dig ver
  dig=$(python3 -I "$HERE/bin/relcheck.py" "$d/$n.prove/receipts/journal.hex" "$d/$n.request.json" "$VA" 2>>"$LOGS/$CUR.log") || { say "$n: $dig"; return 1; }
  ver=$(vcall "verifier()(address)")
  retry "$C" call "$ver" "verify(bytes,bytes32,bytes32)" "$(cat "$d/$n.prove/receipts/seal.hex")" "$RID" "$dig" --rpc-url "$RPC" > /dev/null \
    || { say "$n: the vault's verifier $ver refuses the seal for the journal digest $dig"; return 1; }
  mv "$d/$n.calldata.tmp" "$d/$n.calldata"
  say "release $n: $(bf "$n" token | cut -c1-10) denom $(bf "$n" denomIndex), recipient $(meta "$d/$n.request.json" recipient), relay fee $(meta "$d/$n.request.json" relayFee), nullifier $(meta "$d/$n.request.json" nullifier | cut -c1-18)…; the verifier accepts its seal"
}

# ---- the steps ----------------------------------------------------------------------------------------------------
s_preflight() {
  [ "$(retry "$C" chain-id --rpc-url "$RPC")" = 11155111 ] || die "chain id is not 11155111"
  local mode delta gs fs n names
  mode=$(vcall "mode()(uint8)"); delta=$(vcall "delta()(uint256)"); gs=$(vcall "genesisState()(bytes32)"); fs=$(vcall "finalState()(bytes32)")
  say "vault $VA: mode $mode, delta $delta s, turnSeconds $(vcall "turnSeconds()(uint256)") s, genesisState $gs, finalState $fs, checkpoints $(vcall "checkpointCount()(uint256)"), beacons $(vcall "beaconCount()(uint256)")"
  [ "$mode" = 0 ] || die "the vault is not in mode A"
  [ "$gs" = "$(meta "$PARAMS" genesisState)" ] || die "the vault's genesisState is not the params'"
  [ "$fs" = "$PARENT_STATE" ] || die "the vault's finalState $fs is not PARENT_STATE $PARENT_STATE (the config): another checkpoint was finalised?"
  setv PARENT "$fs"
  # The burns: names and recipients distinct; every token registered, every amount its denomination.
  [ -s "$BURNS" ] || die "no burns file $BURNS"
  n=$(nburns); [ "$n" -ge 1 ] || die "no burns in $BURNS"
  names=$(burn_names | sort | uniq -d); [ -z "$names" ] || die "burn names repeat: $names"
  [ -z "$(awk -F'\t' 'NR > 1 {print tolower($8)}' "$BURNS" | sort | uniq -d)" ] || die "two burns go to the same recipient"
  local b tok d amt den
  for b in $(burn_names); do
    tok=$(bf "$b" token); d=$(bf "$b" denomIndex); amt=$(bf "$b" amount)
    den=$(retry "$C" call "$VA" "tokenConfig(address)(bool,bool,uint256,uint256,uint256[])" "$tok" --rpc-url "$RPC" | tail -n 1 | python3 -I -c 'import re,sys; print(" ".join(re.findall(r"\b\d+\b", re.sub(r"\[[0-9.e+]+\]", "", sys.stdin.read()))))')
    [ "$(echo "$den" | awk -v i=$((d + 1)) '{print $i}')" = "$amt" ] || die "$b: $amt is not denomination $d of $tok ($den)"
    if [ "$ZONE" = public ]; then
      for f in seed lezWallet lezPass; do [ -e "$(bf "$b" $f)" ] || die "$b: its wallet's $f $(bf "$b" $f) is missing"; done
    fi
  done
  say "burns: $n in $BURNS ($(awk -F'\t' 'NR > 1 {print ($3 == "'$ETH0'" ? "ETH" : "token") "/" $5}' "$BURNS" | sort | uniq -c | awk '{print $1 "x" $2}' | paste -sd' '))"
  say "relayer $REL: $("$C" balance "$REL" --ether --rpc-url "$RPC") ETH, nonce $("$C" nonce "$REL" --rpc-url "$RPC"); gas price $("$C" gas-price --rpc-url "$RPC") wei; escrowed: ETH $(vcall "escrowed(address)(uint256)" $ETH0) wei$( [ -n "${TOKEN:-}" ] && echo ", token $(vcall "escrowed(address)(uint256)" "$TOKEN")")"
  if [ "$ZONE" = public ]; then
    local tip lib; read -r tip lib < <(node_tip) || die "our node at $NODE"
    say "our node: tip slot $tip, last irreversible slot $lib"
    for f in "$BIN/ferrata" "$BIN/ferrata-day1" "$TOOL"; do [ -x "$f" ] || die "$f is missing"; done
    [ -d "$SUP" ] || { [ -n "${SUP_SEED:-}" ] && cp -a "$SUP_SEED" "$SUP"; }
    # The parent, rebuilt from the vault's genesis tip T0 over T0+1..PARENT_TIP, must be the vault's finalState.
    zone_blocks "$T0" "$PARENT_TIP" "$RUN/parent/lez" || die "reading LEZ blocks $T0..$PARENT_TIP"
    "$TOOL" parent --params "$PARAMS" --lez "$RUN/parent/lez/blocks.txt" --t0 "$T0" --parent-tip "$PARENT_TIP" --parent-state "$PARENT" \
      --keys "$CKEYS" --config-tip "$CTIP" --posting-timeframe 900 > "$RUN/parent/parent.json" 2> "$RUN/parent/parent.err" \
      || die "the parent rebuilt over $T0..$PARENT_TIP is not finalState: $(tail -n 1 "$RUN/parent/parent.err")"
    setv PARENT_BURNS "$(meta "$RUN/parent/parent.json" burnCount)"
    say "parent: the state at $PARENT_TIP rebuilt from T0 = $T0 is the vault's finalState $PARENT ($PARENT_BURNS burns, imported $(meta "$RUN/parent/parent.json" importedLeafCount))"
    proxy_up || say "the LEZ read proxy $LEZ_READ does not answer (the CLI will read the RPC itself)"
  else
    setv PARENT_BURNS "$(meta "$PARAMS" _return2.parent.burnCount)"
    standin_escrow
  fi
}
standin_escrow() { # the stand-in vault holds nothing: deposits of each burn's token and denomination (and fees) by a
                   # stand-in depositor (impersonated on my fork), so that every release has escrow
  local b tok d total k i
  retry "$C" rpc anvil_setBalance "$DEPOSITOR" 0x56BC75E2D63100000 --rpc-url "$RPC" > /dev/null
  retry "$C" rpc anvil_impersonateAccount "$DEPOSITOR" --rpc-url "$RPC" > /dev/null
  for b in $(burn_names); do
    [ -f "$STATE/escrow-$b.done" ] && continue
    tok=$(bf "$b" token); d=$(bf "$b" denomIndex)
    local -a FEES; mapfile -t FEES < <(vcall "fees(address,uint256,uint8)(uint256,uint256,uint256,uint256)" "$tok" "$(fee_index "$tok")" "$d")
    total=$(( $(bf "$b" amount) + FEES[0] + FEES[1] ))
    k=$(vcall "depositCount(address)(uint64)" "$DEPOSITOR")
    if [ "$(lc "$tok")" = "$ETH0" ]; then
      "$C" send "$VA" "depositETH(uint8,bytes32,uint64)" "$d" "$("$C" keccak "return2 stand-in deposit $b")" "$k" --value "$total" \
        --from "$DEPOSITOR" --unlocked --rpc-url "$RPC" > /dev/null || die "the stand-in deposit for $b"
    else
      "$C" send "$tok" "mint(address,uint256)" "$DEPOSITOR" "$total" --from "$DEPOSITOR" --unlocked --rpc-url "$RPC" > /dev/null || die "mint for $b"
      "$C" send "$tok" "approve(address,uint256)" "$VA" "$total" --from "$DEPOSITOR" --unlocked --rpc-url "$RPC" > /dev/null || die "approve for $b"
      "$C" send "$VA" "deposit(address,uint8,bytes32,uint64)" "$tok" "$d" "$("$C" keccak "return2 stand-in deposit $b")" "$k" \
        --from "$DEPOSITOR" --unlocked --rpc-url "$RPC" > /dev/null || die "the stand-in deposit for $b"
    fi
    date -u +%FT%TZ > "$STATE/escrow-$b.done"
  done
  say "stand-in escrow: ETH $(vcall "escrowed(address)(uint256)" $ETH0) wei, token $(vcall "escrowed(address)(uint256)" "$TOKEN")"
}
last_burn_block() { awk -F'\t' 'NR > 1 {print $7}' "$BURNS" | sort -n | tail -n 1; }
locate_burns() { # burns.tsv's lezBlock := the block each burn's transaction is in now; exit 1 if one is in no block or failed
  python3 -I - "$BURNS" "$LEZ_RPC" $W/out/volume/bin/recheck.py <<'PY'
import json, os, subprocess, sys
p, url, tool = sys.argv[1:4]
rows = [l.split("\t") for l in open(p).read().splitlines() if l]
c = {n: i for i, n in enumerate(rows[0])}; moved = 0
for r in rows[1:]:
    out = subprocess.run(["python3", "-I", tool, "lez", url, r[c["lezTx"]]], capture_output=True, text=True, timeout=300).stdout.strip().splitlines()
    d = json.loads(out[-1]) if out else {}
    if not isinstance(d.get("block"), int) or d.get("success") is not True: sys.exit(f"{r[0]}: its burn {r[c['lezTx']]} is in no block now, or failed: {d}")
    if str(d["block"]) != r[c["lezBlock"]]: print(f"{r[0]}: its burn is in block {d['block']} now, not {r[c['lezBlock']]}"); r[c["lezBlock"]] = str(d["block"]); moved = 1
if moved:
    with open(p + ".new", "w") as f: f.write("\n".join("\t".join(r) for r in rows) + "\n")
    os.replace(p + ".new", p)
PY
}
s_support() { # T (the last burn's block B, or the first block after it inscribed by a key of the set) and LAST: the block
              # that completes T's support; waits for it, and for LAST to lie STABLE blocks below the scanned head
  if [ "$ZONE" = public ]; then
    local b t out rc i=0 m
    m=$(locate_burns 2>&1) || die "$m"; [ -z "$m" ] || say "$m"
    b=$(last_burn_block); t=${TIP_OVERRIDE:-$b}
    [ "$t" -ge "$b" ] || die "T = $t is before the last burn's block $b"
    while :; do
      if scan > /dev/null; then
        out=$(python3 -I "$HERE/bin/support.py" "$t" "$t" "$CKEYS8" "$SUP/ops.jsonl" 2>&1); rc=$?
        if [ $rc = 2 ] && echo "$out" | grep -q 'not in the key set'; then
          say "T = $t: $out; trying the next block"; t=$((t + 1)); [ $t -le $((b + 30)) ] || die "no block from $b to $((b + 30)) inscribed by a key of the set"; continue
        fi
        if [ $rc = 0 ]; then
          local last; last=$(echo "$out" | sed -n 's/.*LAST = \([0-9]*\).*/\1/p')
          if [ "$(max_scanned)" -ge $(( last + ${STABLE:-6} )) ]; then
            m=$(locate_burns 2>&1) || die "$m"
            [ "$(last_burn_block)" = "$b" ] && break
            say "$m; the wait starts again from there"; b=$(last_burn_block); t=${TIP_OVERRIDE:-$b}; continue
          fi
          out="support complete at $last; waiting until it is ${STABLE:-6} blocks deep"
        fi
      else out="our node's scan failed"; fi
      i=$((i + 1)); progress "T = $t (B = $b): $(echo "$out" | tail -n 1 | cut -c1-200)"; sleep 120
    done
    echo "$out" >> "$LOGS/$CUR.log"
    setv TIP "$t"; setv LAST "$(echo "$out" | sed -n 's/.*LAST = \([0-9]*\).*/\1/p')"; setv T_SLOT "$(slot_of "$TIP")"
  else
    "$TOOL" standin --template "$TEMPLATE" --template-id "$TEMPLATE_ID" --bridge "$BRIDGE" --blocks 8 --burns "$SBURNS" --burns-at 5 \
      --out "$RUN/zone-candidate" > "$RUN/zone-candidate.json" 2>>"$LOGS/$CUR.log" || die "the stand-in zone"
    setv SZ "$RUN/zone-candidate"; setv TIP 5; setv LAST 8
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
  [ "$(meta "$d/checkpoint-a.json" parentTipId)" = "$PARENT_TIP" ] || die "the input does not start after $PARENT_TIP"
  setv NEW "$(meta "$d/checkpoint-a.json" newState)"; setv BURNROOT "$(meta "$d/checkpoint-a.json" burnRoot)"
  setv BURNCOUNT "$(meta "$d/checkpoint-a.json" burnCount)"; setv CAND_BYTES "$(stat -c %s "$d/checkpoint-a.input")"
  local n; n=$(nburns)
  [ "$BURNCOUNT" -ge $(( PARENT_BURNS + n )) ] || die "the candidate holds $BURNCOUNT burns; the parent's $PARENT_BURNS and the $n of $BURNS need $((PARENT_BURNS + n))"
  [ "$BURNCOUNT" = $(( PARENT_BURNS + n )) ] || say "note: the candidate holds $((BURNCOUNT - PARENT_BURNS - n)) burns besides ours (someone else's in the span)"
  say "candidate: T $TIP, y $(meta "$d/checkpoint-a.json" y), blocks $(meta "$d/checkpoint-a.json" blocks.from)..$(meta "$d/checkpoint-a.json" blocks.to), newState $NEW, burnRoot $BURNROOT ($BURNCOUNT burns: $PARENT_BURNS before, $((BURNCOUNT - PARENT_BURNS)) new), input $CAND_BYTES B"
}
s_cand_prove() { prove "$RUN/cand" checkpoint-a; }
s_cand_check() { # the vault's verdicts on the proven candidate, as eth_calls: the real one accepted, forged ones refused
  local -a P; mapfile -t P < <(journal_tuple "$RUN/cand"); local seal; seal=$(cat "$RUN/cand/checkpoint-a.prove/receipts/seal.hex")
  [ "$(echo "${P[0]}" | cut -d, -f4)" = "$NEW" ] || die "the proven journal's newState is not the build's"
  [ "$(echo "${P[0]}" | cut -d, -f3)" = "$PARENT" ] || die "the proven journal's parentState is not the vault's finalState"
  [ "${P[1],,}" = "${REL,,}" ] || die "the journal's prover ${P[1]} is not the relayer"
  local other=0x$(printf '9e%.0s' {1..32})
  call_as "candidate: its burn root replaced, the real seal" VerificationFailed "$REL" "$SUB" "$(tuple_with "${P[0]}" 4 "$other")" "${P[1]}" "$seal" || die "a forged candidate is not refused as expected"
  call_as "candidate: another prover named, the real seal" VerificationFailed "$REL" "$SUB" "${P[0]}" 0x000000000000000000000000000000000000dEaD "$seal" || die "another prover is not refused as expected"
  call_as "candidate: an Echo nonce in a candidate" EchoNonceNotZero "$REL" "$SUB" "$(tuple_with "${P[0]}" 8 "$other")" "${P[1]}" "$seal" || die "a candidate with an echo nonce is not refused as expected"
  local gs; gs=$(vcall "genesisState()(bytes32)")
  if [ "$gs" != "$PARENT" ]; then   # (the stand-in vault's genesis is its parent: no such probe there)
    call_as "candidate: the genesis state as its parent" "ParentNotFinal|VerificationFailed" "$REL" "$SUB" "$(tuple_with "${P[0]}" 2 "$gs")" "${P[1]}" "$seal" || die "a candidate from the genesis state is not refused as expected"
  fi
  local c; c=$(vcall "$CANDSIG" "$NEW" | sed -n 5p)
  if [ "${c:-0}" = 0 ]; then call_as "candidate: the real call" accepted "$REL" "$SUB" "${P[0]}" "${P[1]}" "$seal" || die "the real candidate is refused"; fi
}
s_owner_gate() { # a channel configuration change inside the span (CONFIG_SEEN) needs the owner's yes before anything is
                 # sent (NEEDS-OWNER.md): waits for APPROVAL, stops at REFUSAL, and watches the channel meanwhile
  [ -n "${CONFIG_SEEN:-}" ] || { say "no configuration change named in CONFIG_SEEN: no gate"; return 0; }
  local last=0 since; since=$(date +%s)
  while :; do
    [ -n "${REFUSAL:-}" ] && [ -s "$REFUSAL" ] && die "the owner refused to let the configuration change ${CONFIG_SEEN:0:16} through ($REFUSAL): nothing sent"
    if [ -n "${APPROVAL:-}" ] && [ -s "$APPROVAL" ]; then
      cp -p "$APPROVAL" "$RUN/owner-approval.txt"
      say "the owner's answer is in $APPROVAL (written $(date -u -r "$APPROVAL" +%FT%TZ); sha256 $(sha256sum < "$APPROVAL" | cut -c1-16); copied to RUN/owner-approval.txt): going on"
      return 0
    fi
    if [ $(( $(date +%s) - last )) -ge 1800 ]; then watch 0; last=$(date +%s); fi
    progress "waiting since $(date -u -d @"$since" +%FT%TZ) for the owner's answer on the configuration change ${CONFIG_SEEN:0:8}… (NEEDS-OWNER.md): ${APPROVAL:-APPROVAL unset} or ${REFUSAL:-REFUSAL unset}"
    sleep 60
  done
}
s_submit() {
  local -a P; mapfile -t P < <(journal_tuple "$RUN/cand")
  local c; c=$(vcall "$CANDSIG" "$NEW" | sed -n 5p)
  if [ "${c:-0}" != 0 ] && [ ! -s "$RUN/tx/submit-candidate.hash" ]; then die "a candidate $NEW is on the vault already, not sent by this run"; fi
  if [ "$ZONE" = public ] && [ ! -s "$RUN/tx/submit-candidate.hash" ]; then tip_unchanged || die "block T = $TIP changed in the canonical chain since the candidate was built: rebuild"; fi
  send_tx submit-candidate "$SUB" "${P[0]}" "${P[1]}" "$(cat "$RUN/cand/checkpoint-a.prove/receipts/seal.hex")"
  local -a CD; mapfile -t CD < <(vcall "$CANDSIG" "$NEW")
  local s=${CD[4]} w=$(( ${CD[5]} + (${CD[3]} - 1) * $(vcall "turnSeconds()(uint256)") ))
  [ "${s:-0}" -gt 0 ] || die "the vault holds no candidate $NEW"
  setv SUBMITTED "$s"; setv WAIT "$w"; setv BEACON_AT $(( s + w )); setv SUB_BEACON $(( $(vcall "beaconCount()(uint256)") - 1 ))
  call_as "candidate: the same candidate again" CandidateAlreadySubmitted "$REL" "$SUB" "${P[0]}" "${P[1]}" "$(cat "$RUN/cand/checkpoint-a.prove/receipts/seal.hex")" || die "a resubmission is not refused as expected"
  say "candidate submitted at $s ($(date -u -d @"$s" +%FT%TZ)); t ${CD[3]}; W $w s; a beacon from $(date -u -d @$((s + w)) +%FT%TZ) on"
}
tip_unchanged() { # block T as the zone serves it now is the candidate's T (all but the status byte)
  local d=$RUN/tipcheck; rm -rf "$d"; mkdir -p "$d"
  "$TOOL" lez-blocks --rpc "$LEZ_RPC" --from "$TIP" --to "$TIP" --out "$d" --pace-ms 1000 > "$d/out" 2>&1 || return 0   # unreadable now: not a change
  python3 -I - "$d/blocks.txt" "$RUN/cand/lez/blocks.txt" "$TIP" <<'PY'
import sys
def get(p, i):
    for l in open(p):
        a, h = l.split()
        if int(a) == i: return h
now, cand = get(sys.argv[1], int(sys.argv[3])), get(sys.argv[2], int(sys.argv[3]))
sys.exit(0 if now and cand and now[:-2] == cand[:-2] else 1)
PY
}
s_release_prep() { # every release planned and proven against the candidate's burn root while it waits; the vault refuses
                   # them until the checkpoint is final. Not fatal: release-wait builds what is missing after finalize.
  local n ok=0 miss=0
  for n in $(burn_names); do
    if release_files "$n"; then
      ok=$((ok + 1))
      [ -f "$STATE/probe-early-$n.done" ] && continue
      call_as "release $n while the candidate waits (its burn root not final)" BurnRootNotAccepted "$REL" "$(cat "$RUN/release/$n.calldata")" \
        || die "release $n before the finalisation is not refused as expected"
      date -u +%FT%TZ > "$STATE/probe-early-$n.done"
    else
      miss=$((miss + 1)); say "release $n could not be prepared now (see the log); release-wait will try again after finalize"
    fi
  done
  say "releases prepared: $ok, not yet: $miss"
}
watch() { # during W: T final on our node, T's block unchanged, no configuration op on the channel since T0 (but the one
          # named in CONFIG_SEEN, which the owner let through: NEEDS-OWNER.md)
  [ "$ZONE" = public ] || return 0
  local tl tip lib cfg left=${1:-0}
  tl=$(scan) || { say "watch: the scan failed (our node); again later"; return 0; }
  read -r tip lib <<< "$tl"
  cfg=$(python3 -I -c 'import json,sys
seen={x.strip().lower().removeprefix("0x") for x in sys.argv[3].split(",") if x.strip()}
n=0
for l in open(sys.argv[1]):
    o=json.loads(l)
    if o.get("opcode")==16 and o["slot"]>=int(sys.argv[2]) and (o.get("tx") or "").lower().removeprefix("0x") not in seen: n+=1
print(n)' "$SUP/ops.jsonl" "$SCAN_FROM" "${CONFIG_SEEN:-}")
  local same=yes; tip_unchanged || same=NO
  echo "$(now) node tip $tip lib $lib; T's slot $T_SLOT final: $([ "$lib" -ge "$T_SLOT" ] && echo yes || echo no); T's block unchanged: $same; configuration ops since slot $SCAN_FROM (before T0)${CONFIG_SEEN:+, besides the one named in CONFIG_SEEN}: $cfg" >> "$RUN/watch.log"
  [ "$cfg" = 0 ] || die "a channel configuration op since T0 (RUN/watch.log): the candidate's key set may be stale; a watcher should cancel it (NEEDS-OWNER)"
  [ "$same" = yes ] || die "block T = $TIP is not the candidate's in the canonical chain any more (RUN/watch.log): the candidate cannot be finalised; a watcher should cancel it (NEEDS-OWNER)"
  # About an hour before the beacon: bring the Echo's follower to the head (read only), so that signing replays little.
  if [ "$left" -gt 0 ] && [ "$left" -le 5400 ] && [ ! -f "$STATE/echo-presync.done" ]; then echo_presync && date -u +%FT%TZ > "$STATE/echo-presync.done"; fi
}
d1() { # ferrata-day1 against the public LEZ testnet in follow-head mode, with env.sh's r0vm (its follower executes
       # programs); sends only where the caller sets FERRATA_TESTNET_SEND=yes
  ( . $V/env.sh
    export FERRATA_SEQUENCER_REMOTE="$LEZ_RPC" FERRATA_DAY1_MAX_FEE_CAP=100000000 FERRATA_RPC_PACE_MS=${PACE_MS:-1000} TMPDIR="$W/tmp/return2"
    exec nice -n 5 "$BIN/ferrata-day1" "$@" --follow-head yes --rpc "$LEZ_RPC" )
}
seed_dstate() {
  if [ ! -f "$DSTATE/ledger/follower.borsh" ] && [ -n "${DSTATE_SEED:-}" ]; then
    # The follower's chain data (public blocks and the state replayed from them; not a wallet), so that ferrata-day1
    # replays only the blocks since then.
    mkdir -p "$DSTATE/ledger"; local f; for f in blocks.borsh follower.borsh channel-id.txt; do cp --reflink=auto "$DSTATE_SEED/$f" "$DSTATE/ledger/"; done
  fi
}
echo_presync() { # read only: `ferrata-day1 inspect` opens the follower, which replays to the head, and saves it
  [ "$ZONE" = public ] || return 0
  seed_dstate
  say "pre-syncing the Echo's follower (read only)"
  d1 inspect --keys "$LK" --state "$DSTATE" > "$LOGS/echo-presync.out" 2>&1 || { say "pre-sync failed (not fatal): $(tail -n 1 "$LOGS/echo-presync.out" | cut -c1-200)"; return 1; }
  say "pre-sync done"
}
s_wait_w() {
  wait_until $(( BEACON_AT + 12 )) "W, the candidate's wait" watch
  if [ "$ZONE" = public ]; then   # T's inscription final on our node (its last irreversible slot at or after T's): waits up to 6 h
    local i; for i in $(seq 1 36); do
      watch 0; tail -n 1 "$RUN/watch.log" | grep -q 'final: yes' && break
      [ $i = 36 ] && die "T's inscription (slot $T_SLOT) is not final on our node 6 h after W (RUN/watch.log)"
      progress "W has passed; waiting for T's inscription (slot $T_SLOT) to be final on our node ($(tail -n 1 "$RUN/watch.log" | cut -c1-120))"; sleep 600
    done
  fi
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
echo_send() { # echo_send STORE: sign Echo{NONCE} with payer-022 into STORE (once), send it, its status into RUN/echo-status.out
  local st=$1 i ok=0
  seed_dstate
  if [ ! -s "$st/tx/bridge-echo/stage.json" ]; then
    progress "signing the Echo (the follower replays the blocks since its saved state)"
    d1 sign --keys "$LK" --state "$DSTATE" --store "$st" --stage bridge-echo --identity "$IDENT" --bridge-config "$BCFG" \
      --nonce "$NONCE" >> "$LOGS/$CUR.log" 2>&1 || die "signing the Echo"
    grep -q "${NONCE#0x}" "$st/tx/bridge-echo/stage.json" || die "the signed stage does not name the nonce $NONCE"
  fi
  for i in 1 2 3 4 5 6; do
    progress "sending the Echo, attempt $i"
    if FERRATA_TESTNET_SEND=yes d1 send --state "$DSTATE" --store "$st" --stage bridge-echo >> "$LOGS/$CUR.log" 2>&1; then ok=1; break; fi
    tail -n 3 "$LOGS/$CUR.log" | grep -q 'dead (a signer' && return 2
    say "the Echo's send, attempt $i, failed; again in 60 s (the same stored bytes)"; sleep 60
  done
  [ $ok = 1 ] || return 1
  d1 status --state "$DSTATE" --store "$st" --stage bridge-echo > "$RUN/echo-status.out" 2>&1 || return 1
}
s_echo() { # Echo{nonce} in a LEZ block Y > T
  if [ "$ZONE" = public ]; then
    [ "$SEND" = keystore ] || die "a rehearsal on the fork stops before the Echo (the Echo goes to the public LEZ testnet)"
    [ -n "${PAYER_ID:-}" ] && say "payer-022 $PAYER_ID before the Echo: $(lez_balance "$PAYER_ID") native LEZ base units"
    echo_send "$RUN/echo-store"; local rc=$?
    [ -n "${PAYER_ID:-}" ] && say "payer-022 $PAYER_ID after the Echo's send: $(lez_balance "$PAYER_ID")"
    [ $rc = 0 ] || die "the Echo is not in a block (echo_send exit $rc; RUN/logs/echo.log)"
    local y; y=$(grep -o 'in-block (block [0-9]*)' "$RUN/echo-status.out" | grep -o '[0-9]*' | head -n 1)
    [ -n "$y" ] && [ "$y" -gt "$TIP" ] || die "the Echo's block ($y) is not after T = $TIP (RUN/echo-status.out)"
    setv Y_REPORTED "$y"; setv Y "$y"; setv ECHO_TX "$(awk '{print $2}' "$RUN/echo-status.out" | head -n 1)"
  else
    "$TOOL" standin --template "$TEMPLATE" --template-id "$TEMPLATE_ID" --bridge "$BRIDGE" --blocks 16 --burns "$SBURNS" --burns-at 5 \
      --echo-at 12 --echo-nonce "$NONCE" --out "$RUN/zone-final" > "$RUN/zone-final.json" 2>>"$LOGS/$CUR.log" || die "the stand-in zone with the Echo"
    head -n 8 "$RUN/zone-candidate/lez/blocks.txt" | cmp -s - <(head -n 8 "$RUN/zone-final/lez/blocks.txt") || die "the zone changed below the Echo"
    setv SZ "$RUN/zone-final"; setv Y_REPORTED 12; setv Y 12; setv ECHO_TX standin
  fi
  say "Echo{$NONCE} reported in LEZ block $Y_REPORTED (tx $ECHO_TX)"
}
s_echo_find() { # Y: the block of the canonical chain that carries the Echo. The testnet can replace its newest blocks
                # after it reported one (on 20 Dec the Echo reported in 23614 sat in 23615): read the chain again, find
                # it, and go on with that block once it lies 6 blocks deep. Not found for 20 min: the same signed
                # bytes are sent again; their nonce used by another transaction: one second Echo is signed and sent.
  if [ "$ZONE" != public ]; then say "stand-in: Y = $Y"; return 0; fi
  local d=$RUN/echo-find t0 lo head out y st resent=${ECHO_RESENT:-0} second=${ECHO_SECOND:-0}
  t0=$(date +%s); mkdir -p "$d"
  while :; do
    lo=$(( Y_REPORTED - 60 > TIP ? Y_REPORTED - 60 : TIP + 1 ))
    if head=$(lez_head) && [ "$head" -ge $(( Y_REPORTED + 1 )) ] && zone_blocks "$lo" "$head" "$d/lez"; then
      out=$("$TOOL" find-echo --lez "$d/lez/blocks.txt" --bridge "$BRIDGE_HEX" --nonce "$NONCE" --after "$TIP" 2>&1)
      y=$(echo "$out" | python3 -I -c 'import json,sys
try: print(json.loads(sys.stdin.read().strip().splitlines()[0])["y"] or "")
except Exception: print("")')
      if [ -n "$y" ]; then
        if [ $(( head - y )) -ge 6 ]; then
          [ "$y" = "$Y_REPORTED" ] || say "the Echo is in block $y of the canonical chain, not in $Y_REPORTED where it was reported: the testnet replaced blocks after it reported one; going on with Y = $y"
          setv Y "$y"; say "Y = $Y (head $head; $(echo "$out" | head -n 1 | cut -c1-160))"; return 0
        fi
        progress "the Echo is in block $y; waiting until it lies 6 blocks deep (head $head)"
      else
        local el=$(( $(date +%s) - t0 ))
        progress "the Echo (reported in $Y_REPORTED) is in no block of $lo..$head of the canonical chain ($el s)"
        if [ $el -ge 1200 ] && [ "$resent" = 0 ]; then
          st=$(d1 status --state "$DSTATE" --store "$RUN/echo-store" --stage bridge-echo 2>&1 | tail -n 1); say "the Echo is missing: its status: $st"
          if echo "$st" | grep -q ' pending'; then
            mv "$RUN/echo-store/tx/bridge-echo/00.result.json" "$RUN/echo-store/tx/bridge-echo/00.result.json.replaced-$(date -u +%Y%m%dT%H%M%SZ)" 2>/dev/null
            say "sending the same signed Echo bytes again"; echo_send "$RUN/echo-store"; setv ECHO_RESENT 1; resent=1
          elif echo "$st" | grep -q ' dead' && [ "$second" = 0 ]; then
            say "the first Echo can never apply (its nonce was used by another transaction): signing and sending a second one"
            echo_send "$RUN/echo-store-2" || die "the second Echo is not in a block"
            setv ECHO_SECOND 1; second=1; setv ECHO_TX "$(awk '{print $2}' "$RUN/echo-status.out" | head -n 1)"; t0=$(date +%s)
          elif echo "$st" | grep -q 'in-block'; then
            say "the sequencer says the Echo is in a block ($st); reading the chain again"; resent=1
          fi
        fi
        [ $el -ge 7200 ] && die "no Echo{$NONCE} in the canonical chain 2 h after it was reported in $Y_REPORTED (RUN/echo-find/)"
      fi
    else progress "reading the chain after the Echo (head ${head:-?})"; fi
    sleep 120
  done
}
s_support_y() { # LAST2: the block that completes the support after Y
  if [ "$ZONE" = public ]; then
    local out
    while :; do
      if scan > /dev/null && out=$(python3 -I "$HERE/bin/support.py" "$TIP" "$Y" "$CKEYS8" "$SUP/ops.jsonl" 2>&1); then break; fi
      progress "waiting for the support after Y = $Y: $(echo "$out" | tail -n 1)"; sleep 120
    done
    echo "$out" >> "$LOGS/$CUR.log"; setv LAST2 "$(echo "$out" | sed -n 's/.*LAST = \([0-9]*\).*/\1/p')"
  else setv LAST2 16; fi
  say "support after Y complete: LAST2 = $LAST2"
}
s_final_build() { # the finalisation's input over T0..LAST2; if the build finds the Echo in another block than Y (the
                  # testnet replaced blocks again), Y and the support after it are taken again and the read repeated
  local d=$RUN/final i by out; mkdir -p "$d"
  for i in 1 2 3 4 5 6 7 8; do
    [ "$ZONE" = public ] && read_zone "$d" "$LAST2"
    if build_input "$d" "$TIP" "$NONCE" && [ "$(meta "$d/checkpoint-a.json" native)" = accepted ]; then
      by=$(meta "$d/checkpoint-a.json" y)
      [ "$by" = "$Y" ] && break
      say "the build finds the Echo in block $by, not $Y: the canonical chain moved it; Y = $by, its support again"
      setv Y "$by"
    else
      say "the finalisation's build, attempt $i: $(tail -n 2 "$d/build.out" | tr '\n' ' ' | cut -c1-400)"
      [ "$ZONE" = public ] || die "the stand-in finalisation's build failed"
      by=$("$TOOL" find-echo --lez "$d/lez/blocks.txt" --bridge "$BRIDGE_HEX" --nonce "$NONCE" --after "$TIP" 2>/dev/null | python3 -I -c 'import json,sys
try: print(json.loads(sys.stdin.read())["y"] or "")
except Exception: print("")')
      [ -n "$by" ] && [ "$by" != "$Y" ] && { say "the Echo is in block $by of the chain read, not $Y: Y = $by"; setv Y "$by"; }
    fi
    sleep 120
    while :; do
      if scan > /dev/null && out=$(python3 -I "$HERE/bin/support.py" "$TIP" "$Y" "$CKEYS8" "$SUP/ops.jsonl" 2>&1); then break; fi
      progress "waiting for the support after Y = $Y: $(echo "$out" | tail -n 1)"; sleep 120
    done
    setv LAST2 "$(echo "$out" | sed -n 's/.*LAST = \([0-9]*\).*/\1/p')"; say "support after Y = $Y: LAST2 = $LAST2"
  done
  [ "$(meta "$d/checkpoint-a.json" native)" = accepted ] || die "the finalisation's input is not accepted natively"
  [ "$(meta "$d/checkpoint-a.json" y)" = "$Y" ] || die "the build's Y $(meta "$d/checkpoint-a.json" y) is not the Echo's block $Y"
  [ "$(meta "$d/checkpoint-a.json" newState)" = "$NEW" ] || die "the finalisation's newState is not the candidate's"
  setv FINAL_BYTES "$(stat -c %s "$d/checkpoint-a.input")"
  say "finalisation: Y $Y, support $(python3 -I -c 'import json,sys; print(" ".join(str(s["id"]) for s in json.load(open(sys.argv[1]))["support"]))' "$d/checkpoint-a.json"), blocks $(meta "$d/checkpoint-a.json" blocks.from)..$(meta "$d/checkpoint-a.json" blocks.to), input $FINAL_BYTES B"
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
  local rev opens=0 n tok delay first="" t o
  rev=$(vcall "revokeWindow()(uint256)")
  for tok in $(awk -F'\t' 'NR > 1 {print tolower($3)}' "$BURNS" | sort -u); do
    delay=$(vcall "releaseDelayFor(address,uint256)(uint256)" "$tok" "$CP_INDEX"); o=$(( FINALIZED_AT + delay )); [ "$delay" = "$rev" ] && o=$((o + 1))
    say "token $tok: release delay $delay s: releases open at $o ($(date -u -d @"$o" +%FT%TZ))"
    [ $o -gt $opens ] && opens=$o
  done
  setv RELEASE_OPENS "$opens"
  for n in $(burn_names); do [ -s "$RUN/release/$n.calldata" ] && { first=$n; break; }; done
  if [ -n "$first" ] && [ "$(chain_now)" -lt "$opens" ]; then
    call_as "release $first inside its release delay (after finalize)" ReleaseDelayNotElapsed "$REL" "$(cat "$RUN/release/$first.calldata")" \
      || { [ "$(chain_now)" -ge "$opens" ] && say "the delay ended during the probe; not counted" || die "a release inside the delay is not refused as expected"; }
  fi
  for n in $(burn_names); do release_files "$n" || die "release $n could not be prepared"; done
  # every release has escrow (the burns' deposits are the vault's; checked once more before the sends)
  for tok in $(awk -F'\t' 'NR > 1 {print tolower($3)}' "$BURNS" | sort -u); do
    t=$(python3 -I -c 'import csv,sys; print(sum(int(r["amount"]) for r in csv.DictReader(open(sys.argv[1]), delimiter="\t") if r["token"].lower() == sys.argv[2]))' "$BURNS" "$tok")
    python3 -I -c 'import sys; sys.exit(0 if int(sys.argv[1]) >= int(sys.argv[2]) else 1)' "$(vcall "escrowed(address)(uint256)" "$tok")" "$t" \
      || die "the vault escrows less of $tok than the releases need ($t)"
  done
  wait_until $(( opens + 2 )) "the release delay"
}
s_release() { # s_release NAME: the release through the relayer; the recipient's balance in its token before and after
  local n=$1 rcpt tok b0 b1x got exp; rcpt=$(meta "$RUN/release/$n.request.json" recipient); tok=$(bf "$n" token)
  b0=$(bal "$tok" "$rcpt") || die "$n: the recipient's balance"
  send_tx "release-$n" "$(cat "$RUN/release/$n.calldata")"
  # both balances at the release's own block and the one before it, so that a lagging server cannot blur them (as it did after finalize)
  local rb; rb=$(python3 -I -c 'import json,sys; print(int(json.load(open(sys.argv[1]))["blockNumber"], 16))' "$RUN/tx/release-$n.json"); settled "$rb"
  b0=$(bal "$tok" "$rcpt" $((rb - 1))) || die "$n: the recipient's balance before"
  b1x=$(bal "$tok" "$rcpt" "$rb") || die "$n: the recipient's balance after"
  local -a FEES; mapfile -t FEES < <(vcall "fees(address,uint256,uint8)(uint256,uint256,uint256,uint256)" "$tok" "$(fee_index "$tok")" "$(bf "$n" denomIndex)")
  got=$(python3 -I -c 'import sys; print(int(sys.argv[2])-int(sys.argv[1]))' "$b0" "$b1x")
  exp=$(python3 -I -c 'import sys; a=[int(x) for x in sys.argv[1:]]; print(a[0]-a[1]-a[2]-a[3])' "$(bf "$n" amount)" "${FEES[2]}" "${FEES[3]}" "$(meta "$RUN/release/$n.request.json" relayFee)")
  say "release $n: recipient $rcpt $b0 -> $b1x of $tok (+$got; expected +$exp: amount less burn fee ${FEES[2]}, checkpoint fee ${FEES[3]} and relay fee)"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$n" "$tok" "$rcpt" "$b0" "$b1x" "$got" "$exp" >> "$RUN/balances.tsv"
  [ "$got" = "$exp" ] || say "WARN: release $n: the recipient received $got, not $exp"
}
s_releases() {
  local n
  for n in $(burn_names); do
    [ -f "$STATE/release-$n.done" ] && continue
    CUR=release-$n; echo "## $(now) $CUR start" >> "$LOGS/$CUR.log"
    s_release "$n"
    date -u +%FT%TZ > "$STATE/release-$n.done"
  done
  CUR=releases
}
s_replay() {
  local n; for n in $(burn_names); do
    [ -f "$STATE/probe-replay-$n.done" ] && continue
    call_as "release $n again (replay)" NullifierAlreadyUsed "$REL" "$(cat "$RUN/release/$n.calldata")" || die "the replay of $n is not refused as expected"
    date -u +%FT%TZ > "$STATE/probe-replay-$n.done"
  done
}
s_done() {
  say "the return leg is done: $(wc -l < "$RUN/transactions.tsv") vault transactions, probes $(grep -c PASS "$RUN/probes.tsv") PASS and $(grep -c FAIL "$RUN/probes.tsv") FAIL"
  if [ "$SEND" = keystore ] && [ -n "${RECORD_WT:-}" ]; then
    # The record: README from the run's files, copied, scrubbed and checked (record.sh exits 1 if a check fails), then
    # committed on the lane's branch (local only).
    python3 -I "$HERE/bin/readme.py" >> "$LOGS/$CUR.log" 2>&1 || die "readme.py failed"
    bash "$HERE/bin/record.sh" >> "$LOGS/$CUR.log" 2>&1 || die "record.sh: a check failed (its log); nothing committed"
    git -C "$RECORD_WT" add e2e/runs/testnet041-return-2 >> "$LOGS/$CUR.log" 2>&1 \
      && git -C "$RECORD_WT" commit -q -m "e2e/runs/testnet041-return-2: one checkpoint over 18 burns and their releases on LEZ's public testnet and Sepolia, finished; written by the driver's last step" >> "$LOGS/$CUR.log" 2>&1 \
      && say "record committed: $(git -C "$RECORD_WT" log --oneline -1)" || say "the record is written but not committed (see the log)"
  fi
}

[ -n "${DRIVER_LIB:-}" ] && return 0   # sourced by a test (bin/test-echo-find.sh): the functions only
STEPS=(preflight support cand-build cand-prove cand-check owner-gate submit release-prep wait-w beacon echo echo-find support-y
       final-build final-prove final-check finalize release-wait releases replay done)
echo "$(now) driver START $CONFIG (pid $$, ZONE $ZONE, SEND $SEND, $(nburns) burns)" >> "$RUN/driver.log"
for CUR in "${STEPS[@]}"; do
  [ -f "$STATE/$CUR.done" ] && continue
  if [ -n "${STOP_BEFORE:-}" ] && [ "$CUR" = "$STOP_BEFORE" ]; then say "stopping before $CUR (STOP_BEFORE)"; progress "paused before $CUR"; exit 0; fi
  progress "running"; echo "## $(now) $CUR start" >> "$LOGS/$CUR.log"
  "s_${CUR//-/_}" || die "$CUR failed"
  date -u +%FT%TZ > "$STATE/$CUR.done"; say "done"
done
progress "the return leg is done"
