#!/usr/bin/env bash
# probes-anvil.sh: rule (A)'s return-leg refusals on MY anvil fork of Sepolia, against a mode-A vault deploy-anvil.sh
# put there (FerrataVaultV040, delta 39,660 s, turnSeconds 900) and a real candidate proven over public LEZ blocks.
# Defaults: anvil 1 (127.0.0.1:8749), genesis S(15702), the 5-key candidate of runs/span-15706 (n 5, t 4).
# The 4-key run: RPC=http://127.0.0.1:8750 X=$HERE/runs/span-12542/input/checkpoint-a.prove/receipts
#   OUT=$HERE/anvil/rulea-anvil-12541/probes ALT=5,4 (genesis S(12541), n 4, t 3).
# Every probe is tried as an eth_call from
# the account named (a read: it shows the refusal and changes nothing); the steps between probes (a watcher's cancel,
# a resubmission, the clock, a beacon) are sent to anvil, impersonated. It starts from an anvil snapshot and reverts
# to it at the end. One line per probe in OUT/results.tsv: name, expected, outcome, verdict.
set -uo pipefail
W=$W; HERE=$W/out/rulea
C=$FW/home/.foundry/bin/cast
RPC=${RPC:-http://127.0.0.1:8749}
VA=${VA:-0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112}
REL=0x727d18759b2F120e228275D00a9690450E896cfD          # the relayer (sepolia2), the journal's prover
W1=0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916          # watcher 1 (sepolia2)
NOBODY=0x00000000000000000000000000000000000B0b00      # not a watcher, not a role
OUT=${OUT:-$HERE/anvil/rulea-anvil-15702/probes}; mkdir -p "$OUT"; : > "$OUT/results.tsv"; : > "$OUT/log.txt"
X=${X:-$HERE/runs/span-15706/input/checkpoint-a.prove/receipts}
ALT=${ALT:-4,3}                                        # another key set (n,t) to claim with the real seal
ABI=$V/wt-testnet041-rulea/vault/out
mapfile -t P < <(python3 -I "$HERE/bin/vaultcall.py" "$X/journal.hex" 2>/dev/null)
CP=${P[0]}; PROVER=${P[1]}; SEAL=$(cat "$X/seal.hex")
NEW=$(echo "$CP" | cut -d, -f4)
T='(uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32)'
SUB="submitCandidate($T,address,bytes)"; FIN="finalize(uint256,$T,bytes)"
REQ='(address,uint8,address,address,uint256,bytes32,bytes32)'
[ "$($C chain-id --rpc-url "$RPC")" = 11155111 ] || { echo "not my Sepolia fork" >&2; exit 1; }
# field K (1-based) of the checkpoint tuple set to V
with() { python3 -I -c 'import sys; f=sys.argv[1][1:-1].split(","); f[int(sys.argv[2])-1]=sys.argv[3]; print("("+",".join(f)+")")' "$CP" "$1" "$2"; }
log() { echo "$*" >> "$OUT/log.txt"; }
probe() {  # NAME EXPECTED FROM SIG ARGS...
  local name=$1 want=$2 from=$3 sig=$4; shift 4
  local out got verdict
  out=$($C call "$VA" "$sig" "$@" --from "$from" --rpc-url "$RPC" 2>&1); log "== $name"; log "$out"
  if echo "$out" | grep -q 'revert\|error'; then got=$(python3 -I "$HERE/bin/errname.py" "$ABI" "$out" | cut -d'(' -f1); else got="accepted"; fi
  [ "$got" = "$want" ] && verdict=PASS || verdict=FAIL
  printf '%s\t%s\t%s\t%s\n' "$name" "$want" "$got" "$verdict" | tee -a "$OUT/results.tsv"
}
send() {  # FROM SIG ARGS...  (to the vault, impersonated)
  local from=$1 sig=$2; shift 2
  $C rpc anvil_setBalance "$from" 0x56BC75E2D63100000 --rpc-url "$RPC" > /dev/null
  local r; r=$($C send "$VA" "$sig" "$@" --from "$from" --unlocked --rpc-url "$RPC" --json 2>&1)
  log "== send $sig from $from"; log "$r"
  echo "$r" | python3 -I -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get("status")=="0x1" else 1)' \
    || { echo "send failed: $sig" >&2; return 1; }
}
at() { $C rpc evm_setNextBlockTimestamp "$1" --rpc-url "$RPC" > /dev/null; }
snap=$($C rpc evm_snapshot --rpc-url "$RPC" | tr -d '"'); log "snapshot $snap"
echo "probes on $RPC, vault $VA, candidate newState $NEW, $(date -u +%FT%TZ)" | tee -a "$OUT/log.txt"

# 1. A watcher cancels a candidate whose tip it does not hold final (or whose key set is not the live one).
probe "cancel by an account that is not a watcher" NotWatcher "$NOBODY" "cancelCandidate(bytes32)" "$NEW"
send "$W1" "cancelCandidate(bytes32)" "$NEW" && log "watcher 1 cancelled $NEW"
probe "finalize a cancelled candidate" UnknownCandidate "$REL" "$FIN" 0 "$CP" "$SEAL"

# 2. Fewer keys than t, or any journal word changed: refused (the candidate is gone, so the proof is checked).
probe "candidate claiming t = 2 (signed by 2 of the keys)" KeySetBelowFloor "$REL" "$SUB" "$(with 13 2)" "$PROVER" "$SEAL"
probe "candidate claiming the key set n,t = $ALT, real seal" VerificationFailed "$REL" "$SUB" "$(with 12 "${ALT%,*}" | python3 -I -c 'import sys; f=sys.stdin.read().strip()[1:-1].split(","); f[12]=sys.argv[1]; print("("+",".join(f)+")")' "${ALT#*,}")" "$PROVER" "$SEAL"
probe "candidate with a forged burn (burnRoot, burnCount 1)" VerificationFailed "$REL" "$SUB" "$(with 5 0x$(printf 'ab%.0s' {1..32}) | python3 -I -c 'import sys; f=sys.stdin.read().strip()[1:-1].split(","); f[5]="1"; print("("+",".join(f)+")")')" "$PROVER" "$SEAL"
probe "candidate with another tip hash" VerificationFailed "$REL" "$SUB" "$(with 11 0x$(printf 'cd%.0s' {1..32}))" "$PROVER" "$SEAL"
probe "candidate naming another prover (fee theft)" VerificationFailed "$REL" "$SUB" "$CP" "$NOBODY" "$SEAL"
probe "candidate on another parent state" ParentNotFinal "$REL" "$SUB" "$(with 3 0x$(printf 'ef%.0s' {1..32}))" "$PROVER" "$SEAL"
probe "the real candidate again (after the cancel)" accepted "$REL" "$SUB" "$CP" "$PROVER" "$SEAL"
send "$REL" "$SUB" "$CP" "$PROVER" "$SEAL" && log "resubmitted"
probe "the same candidate twice" CandidateAlreadySubmitted "$REL" "$SUB" "$CP" "$PROVER" "$SEAL"

# 3. The wait: W = 39,660 + (t - 1) x 900 s: 42,360 s for t = 4, 41,460 s for t = 3. A beacon before it cannot
#    finalise; at it, only an Echo proof can (the candidate's own seal proves echo nonce 0).
read -r -a CAND < <($C call "$VA" "candidates(bytes32)(bytes32,bytes32,uint64,uint32,uint48,uint32,uint64,address)" "$NEW" --rpc-url "$RPC" | awk '{print $1}' | tr '\n' ' ')
SUBMITTED=${CAND[4]}; WAIT=$(( ${CAND[5]} + (${CAND[3]} - 1) * 900 ))
N=$($C call "$VA" "beaconCount()(uint256)" --rpc-url "$RPC" | awk '{print $1}')
log "submittedAt $SUBMITTED, W $WAIT s, beacons $N"
printf 'wait\tW = %s s\tsubmitted %s\t-\n' "$WAIT" "$SUBMITTED" | tee -a "$OUT/results.tsv"
probe "finalize with the beacon of the submission" BeaconTooEarly "$REL" "$FIN" $((N - 1)) "$CP" "$SEAL"
at $((SUBMITTED + WAIT - 1)); send "$REL" "recordBeacon()"
probe "finalize with a beacon 1 s before W" BeaconTooEarly "$REL" "$FIN" "$N" "$CP" "$SEAL"
at $((SUBMITTED + WAIT)); send "$REL" "recordBeacon()"
NONCE=$($C call "$VA" "beacons(uint256)(uint256,bytes32)" $((N + 1)) --rpc-url "$RPC" | sed -n 2p)
probe "finalize at W without an Echo (nonce 0)" EchoNonceMismatch "$REL" "$FIN" $((N + 1)) "$CP" "$SEAL"
probe "finalize at W, the nonce claimed, the candidate's seal" VerificationFailed "$REL" "$FIN" $((N + 1)) "$(with 9 "$NONCE")" "$SEAL"
probe "release against the candidate's burn root (not final)" BurnRootNotAccepted "$REL" "release($REQ,bytes)" \
  "(0x0000000000000000000000000000000000000000,0,$NOBODY,0x0000000000000000000000000000000000000000,0,$(echo "$CP" | cut -d, -f5),0x$(printf '11%.0s' {1..32}))" "$SEAL"

# 4. A watcher's pause stops candidates for 12 h.
send "$W1" "pauseCheckpoints()" && log "paused"
probe "candidate during a watcher's pause" CheckpointsAreFrozen "$REL" "$SUB" "$CP" "$PROVER" "$SEAL"

$C rpc evm_revert "$snap" --rpc-url "$RPC" > /dev/null && log "reverted to $snap"
echo "done: $(grep -c PASS "$OUT/results.tsv") PASS, $(grep -c FAIL "$OUT/results.tsv") FAIL" | tee -a "$OUT/log.txt"
