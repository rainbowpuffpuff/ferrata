#!/usr/bin/env bash
# probes-public.sh STAGE: the return leg's refusals on the PUBLIC deployment (Sepolia), as eth_call only: every probe
# is a read made "from" the account named, which shows the vault's answer and changes nothing. It never sends a
# transaction and needs no key. One line per probe in OUT/STAGE.tsv: name, expected, outcome, verdict.
#
# Stages, each run right after the step of RUN-ORDER.md it names:
#   candidate  after submitCandidate (R4): the refusals of a candidate, and that the watchers could cancel it
#   beacon     after recordBeacon at S + W (R6), before the Echo: no finalisation without an Echo proof
#   finalise   with the finalisation proof, before sending finalize (R9): the real call, dry run
#   release    after finalize (R10), with the release proof: forged requests refused, the real release accepted
#              (ReleaseDelayNotElapsed in the release delay's 120 s)
#   replay     after the release: its replay refused
#
# Variables: RPC (required: a Sepolia endpoint, read only; or my anvil fork for a rehearsal), VA (the vault, default
# 0x1f4e…7112, sepolia2's planned address), X (the candidate's receipts: journal.hex, seal.hex), FX (the finalisation's
# receipts), B (the beacon index for finalize), RQ (the release: a crown-release releases.json) with RNAME and RX (its
# receipts), OUT (default anvil/public-probes). Paced at 2 calls a second at most.
set -uo pipefail
HERE=$W/out/rulea; cd "$HERE"
C=$FW/home/.foundry/bin/cast
RPC=${RPC:?RPC: a Sepolia endpoint}
VA=${VA:-0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112}
REL=0x727d18759b2F120e228275D00a9690450E896cfD          # the relayer and prover (sepolia2)
W1=0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916           # watcher 1 (sepolia2)
NOBODY=0x00000000000000000000000000000000000B0b00
OUT=${OUT:-$HERE/anvil/public-probes}; mkdir -p "$OUT"
ABI=$V/wt-testnet041-rulea/vault/out
T='(uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32)'
SUB="submitCandidate($T,address,bytes)"; FIN="finalize(uint256,$T,bytes)"
REQ='(address,uint8,address,address,uint256,bytes32,bytes32)'; RELSIG="release($REQ,bytes)"
[ "$($C chain-id --rpc-url "$RPC")" = 11155111 ] || { echo "not Sepolia (chain id 11155111)" >&2; exit 1; }
STAGE=${1:?STAGE}; TSV=$OUT/$STAGE.tsv; LOG=$OUT/$STAGE.log; : > "$TSV"; : > "$LOG"
echo "$STAGE probes on $RPC, vault $VA, $(date -u +%FT%TZ)" | tee -a "$LOG"
tuple() { python3 -I bin/vaultcall.py "$1/journal.hex" 2>/dev/null; }
with() {  # TUPLE K V: field K (1-based) of TUPLE set to V
  python3 -I -c 'import sys; f=sys.argv[1][1:-1].split(","); f[int(sys.argv[2])-1]=sys.argv[3]; print("("+",".join(f)+")")' "$1" "$2" "$3"
}
probe() {  # NAME EXPECTED FROM SIG ARGS...
  local name=$1 want=$2 from=$3 sig=$4; shift 4
  local out got verdict
  out=$($C call "$VA" "$sig" "$@" --from "$from" --rpc-url "$RPC" 2>&1); { echo "== $name"; echo "$out"; } >> "$LOG"
  if echo "$out" | grep -q 'revert\|error'; then got=$(python3 -I bin/errname.py "$ABI" "$out" | cut -d'(' -f1); else got="accepted"; fi
  case "$want" in *"|"*) [[ "|$want|" == *"|$got|"* ]] && verdict=PASS || verdict=FAIL ;; *) [ "$got" = "$want" ] && verdict=PASS || verdict=FAIL ;; esac
  printf '%s\t%s\t%s\t%s\n' "$name" "$want" "$got" "$verdict" | tee -a "$TSV"
  sleep 0.5
}
case "$STAGE" in
  candidate)
    mapfile -t P < <(tuple "${X:?X}"); CP=${P[0]}; PROVER=${P[1]}; SEAL=$(cat "$X/seal.hex"); NEW=$(echo "$CP" | cut -d, -f4)
    probe "cancel by an account that is not a watcher" NotWatcher "$NOBODY" "cancelCandidate(bytes32)" "$NEW"
    probe "cancel by watcher 1 (dry run: the watchers can)" accepted "$W1" "cancelCandidate(bytes32)" "$NEW"
    probe "candidate claiming t = 2 (signed by 2 of the keys)" KeySetBelowFloor "$REL" "$SUB" "$(with "$CP" 13 2)" "$PROVER" "$SEAL"
    # While the real candidate is live, a tuple with its newState stops at CandidateAlreadySubmitted; the forged
    # tuples carry a fresh newState as well, so that the proof check is what refuses them.
    FRESH=$(with "$CP" 4 0x$(printf '9e%.0s' {1..32}))
    probe "candidate with a forged burn root" VerificationFailed "$REL" "$SUB" "$(with "$(with "$FRESH" 5 0x$(printf 'ab%.0s' {1..32}))" 6 1)" "$PROVER" "$SEAL"
    probe "candidate with another tip hash" VerificationFailed "$REL" "$SUB" "$(with "$FRESH" 11 0x$(printf 'cd%.0s' {1..32}))" "$PROVER" "$SEAL"
    probe "candidate with another new state" VerificationFailed "$REL" "$SUB" "$FRESH" "$PROVER" "$SEAL"
    probe "candidate naming another prover" "CandidateAlreadySubmitted|VerificationFailed" "$REL" "$SUB" "$CP" "$NOBODY" "$SEAL"
    probe "candidate on another parent state" ParentNotFinal "$REL" "$SUB" "$(with "$CP" 3 0x$(printf 'ef%.0s' {1..32}))" "$PROVER" "$SEAL"
    probe "the same candidate again" CandidateAlreadySubmitted "$REL" "$SUB" "$CP" "$PROVER" "$SEAL"
    N=$($C call "$VA" "beaconCount()(uint256)" --rpc-url "$RPC" | awk '{print $1}')
    probe "finalize with the beacon of the submission" BeaconTooEarly "$REL" "$FIN" $((N - 1)) "$CP" "$SEAL"
    probe "release against the candidate's burn root (not final)" BurnRootNotAccepted "$REL" "$RELSIG" \
      "(0x0000000000000000000000000000000000000000,0,$NOBODY,0x0000000000000000000000000000000000000000,0,$(echo "$CP" | cut -d, -f5),0x$(printf '11%.0s' {1..32}))" "$SEAL"
    ;;
  beacon)
    mapfile -t P < <(tuple "${X:?X}"); CP=${P[0]}; SEAL=$(cat "$X/seal.hex")
    NONCE=$($C call "$VA" "beacons(uint256)(uint256,bytes32)" "${B:?B}" --rpc-url "$RPC" | sed -n 2p)
    probe "finalize at W without an Echo (nonce 0)" EchoNonceMismatch "$REL" "$FIN" "$B" "$CP" "$SEAL"
    probe "finalize at W, the nonce claimed, the candidate's seal" VerificationFailed "$REL" "$FIN" "$B" "$(with "$CP" 9 "$NONCE")" "$SEAL"
    ;;
  finalise)
    mapfile -t P < <(tuple "${FX:?FX}"); FP=${P[0]}; FSEAL=$(cat "$FX/seal.hex")
    probe "finalize with another beacon's index" "EchoNonceMismatch|BeaconTooEarly|UnknownBeacon" "$REL" "$FIN" $((${B:?B} - 1)) "$FP" "$FSEAL"
    probe "the real finalize (dry run)" accepted "$REL" "$FIN" "$B" "$FP" "$FSEAL"
    ;;
  release|replay)
    RNAME=${RNAME:-public}; SEAL=$(cat "${RX:?RX}/seal.hex")
    REQV=$(python3 -I -c 'import json,sys; r=[x for x in json.load(open(sys.argv[1])) if x["name"]==sys.argv[2]][0]; print("(%s,%s,%s,%s,%d,%s,%s)" % (r["token"], r.get("denomIndex") or 0, r["recipient"], r["relayer"], int(r["relayFee"],16), r["burnRoot"], r["nullifier"]))' "${RQ:?RQ}" "$RNAME")
    if [ "$STAGE" = release ]; then
      probe "release to another recipient, the real seal" VerificationFailed "$REL" "$RELSIG" "$(with "$REQV" 3 "$NOBODY")" "$SEAL"
      probe "release of a burn that is not in the root (another nullifier)" VerificationFailed "$REL" "$RELSIG" "$(with "$REQV" 7 0x$(printf '5a%.0s' {1..32}))" "$SEAL"
      probe "release under a burn root no checkpoint finalised" BurnRootNotAccepted "$REL" "$RELSIG" "$(with "$REQV" 6 0x$(printf '77%.0s' {1..32}))" "$SEAL"
      probe "the real release (dry run)" "accepted|ReleaseDelayNotElapsed" "$REL" "$RELSIG" "$REQV" "$SEAL"
    else
      probe "the same release again (replay)" NullifierAlreadyUsed "$REL" "$RELSIG" "$REQV" "$SEAL"
    fi
    ;;
  *) echo "unknown stage $STAGE" >&2; exit 2 ;;
esac
echo "done: $(grep -c PASS "$TSV") PASS, $(grep -c FAIL "$TSV") FAIL" | tee -a "$LOG"
