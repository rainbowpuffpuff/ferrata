#!/usr/bin/env bash
# standin-rehearse.sh PHASE: rule (A)'s Echo and finalisation rehearsed end to end on a stand-in zone
# (`ferrata_rule_a standin`, 4 test keys, t = 3) against the mode-A vault deploy-anvil.sh put on MY anvil fork of Sepolia
# for it (0xbC86…38BA, delta 39,660 s, turnSeconds 900). Real proofs (checkpoint_lez040, release, Groth16), the real
# verifier contract.
#   zone           the stand-in zone's blocks 1..5 (with BURNS: their burns in block BURNS_AT) and the candidate's
#                  input (T0 = 1, T = 2, echo nonce 0), run natively
#   candidate      prove the candidate and submit it
#   beacon         move anvil's clock to the candidate's submission + W, record a beacon, read its nonce
#   finalise       the zone again with Echo{nonce} in block 8 (after T = 2; blocks 1..5 must be the candidate's bytes),
#                  the finalisation input (Y = 8, support after it), its proof, and finalize()
#   release-prove  (BURNS) the release statements of the wallet's own burns (`ferrata-e2e crown-release`), and the
#                  release proof of RELEASE (default: public) with the release guest, wrapped in Groth16
#   release        (BURNS) the return leg's release refusals around one real release: before the root is final, before
#                  the release delay, forged requests, the real release, its replay
# Variables: RUN (runs/standin), O (anvil/rulea-anvil-standin), BURNS (a crown-synthetic burns.json), BURNS_AT (2).
# Sends nothing outside 127.0.0.1. Writes under RUN and O.
set -euo pipefail
W=$W; HERE=$W/out/rulea; cd "$HERE"
C=$FW/home/.foundry/bin/cast; RPC=http://127.0.0.1:8749
TOOL=$V/wt-testnet041-rulea/checkpoint/target/release/ferrata_rule_a
E=$V/wt-rt/bridge/target/release/ferrata-e2e
VA=0xbC869F1Ff1079543525eab00D47206faa63C38BA
REL=0x727d18759b2F120e228275D00a9690450E896cfD
DEPOSITOR=0x00000000000000000000000000000000000De905   # a stand-in depositor (impersonated on anvil)
NOBODY=0x00000000000000000000000000000000000B0b00
RUN=${RUN:-runs/standin}; O=${O:-anvil/rulea-anvil-standin}; mkdir -p "$O"
BURNS=${BURNS:-}; BURNS_AT=${BURNS_AT:-2}; RELEASE=${RELEASE:-public}
BURNOPT=(); [ -n "$BURNS" ] && BURNOPT=(--burns "$BURNS" --burns-at "$BURNS_AT")
PARAMS=params/params-A.rulea-standin.json
BRIDGE=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["lezConfig"]["bridgeHeader"])' "$PARAMS")
RID=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["releaseImageId"])' "$PARAMS")
ABI=$V/wt-testnet041-rulea/vault/out
T='(uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32)'
SUB="submitCandidate($T,address,bytes)"; FIN="finalize(uint256,$T,bytes)"
REQ='(address,uint8,address,address,uint256,bytes32,bytes32)'; RELSIG="release($REQ,bytes)"
[ "$($C chain-id --rpc-url "$RPC")" = 11155111 ] || { echo "not my Sepolia fork" >&2; exit 1; }
send() {  # NAME FROM SIG ARGS...  (to the vault, impersonated; --value through VALUE)
  local name=$1 from=$2 sig=$3; shift 3
  $C rpc anvil_setBalance "$from" 0x56BC75E2D63100000 --rpc-url "$RPC" > /dev/null
  $C send "$VA" "$sig" "$@" ${VALUE:+--value "$VALUE"} --from "$from" --unlocked --rpc-url "$RPC" --json > "$O/$name.json" 2>&1 || true
  python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(sys.argv[2], "status", d.get("status"), "gas", int(d.get("gasUsed","0x0"),16), "tx", d.get("transactionHash")); sys.exit(0 if d.get("status")=="0x1" else 1)' "$O/$name.json" "$name"
}
probe() {  # NAME EXPECTED FROM SIG ARGS...  (an eth_call: shows the refusal, changes nothing)
  local name=$1 want=$2 from=$3 sig=$4; shift 4
  local out got verdict
  out=$($C call "$VA" "$sig" "$@" --from "$from" --rpc-url "$RPC" 2>&1) || true; { echo "== $name"; echo "$out"; } >> "$O/probes.log"
  if echo "$out" | grep -q 'revert\|error'; then got=$(python3 -I bin/errname.py "$ABI" "$out" | cut -d'(' -f1); else got="accepted"; fi
  [ "$got" = "$want" ] && verdict=PASS || verdict=FAIL
  printf '%s\t%s\t%s\t%s\n' "$name" "$want" "$got" "$verdict" | tee -a "$O/probes.tsv"
}
candidate_tuple() { python3 -I bin/vaultcall.py "$RUN/candidate/checkpoint-a.prove/receipts/journal.hex" 2>/dev/null; }
case "${1:?PHASE}" in
  zone)
    "$TOOL" standin --template runs/span-15706/lez/blocks.txt --template-id 15706 --bridge "$BRIDGE" --blocks 5 \
      "${BURNOPT[@]}" --out "$RUN/zone-candidate" > "$RUN/zone-candidate.json"
    mkdir -p "$RUN/candidate"
    "$TOOL" build --params "$PARAMS" --lez "$RUN/zone-candidate/lez/blocks.txt" --l1 "$RUN/zone-candidate/l1" \
      --node-view "$RUN/zone-candidate/node-view" --t0 1 --tip 2 --prover "$REL" \
      --out "$RUN/candidate" --name checkpoint-a > "$RUN/candidate/build.out" 2>&1 || { cat "$RUN/candidate/build.out"; exit 1; }
    python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print("candidate input:", d["native"], "Y", d["y"], "support", [s["id"] for s in d["support"]], "burnCount", d["burnCount"], "burnRoot", d["burnRoot"], "newState", d["newState"])' "$RUN/candidate/checkpoint-a.json"
    [ -z "$BURNS" ] || python3 -I -c 'import json,sys; b=json.load(open(sys.argv[1])); d=json.load(open(sys.argv[2])); ok=b["burn_root"]==d["burnRoot"] and b["burn_count"]==d["burnCount"]; print("burn root and count: the burns file'"'"'s" if ok else "burn root DIFFERS from the burns file"); sys.exit(0 if ok else 1)' "$BURNS" "$RUN/candidate/checkpoint-a.json"
    ;;
  candidate)
    bash bin/prove.sh "$RUN/candidate" checkpoint-a
    tail -n 1 "$RUN/candidate/checkpoint-a.steps.txt" | grep -q DONE || { echo "candidate proof failed" >&2; exit 1; }
    X=$RUN/candidate/checkpoint-a.prove/receipts; mapfile -t P < <(candidate_tuple)
    send submit-candidate "$REL" "$SUB" "${P[0]}" "${P[1]}" "$(cat "$X/seal.hex")"
    ;;
  beacon)
    mapfile -t P < <(candidate_tuple); NEW=$(echo "${P[0]}" | cut -d, -f4)
    read -r -a CAND < <($C call "$VA" "candidates(bytes32)(bytes32,bytes32,uint64,uint32,uint48,uint32,uint64,address)" "$NEW" --rpc-url "$RPC" | awk '{print $1}' | tr '\n' ' '; echo)
    SUBMITTED=${CAND[4]}; WAIT=$(( ${CAND[5]} + (${CAND[3]} - 1) * 900 ))
    echo "candidate submitted at $SUBMITTED, t ${CAND[3]}, W $WAIT s: beacon at $((SUBMITTED + WAIT))"
    $C rpc evm_setNextBlockTimestamp $((SUBMITTED + WAIT)) --rpc-url "$RPC" > /dev/null
    send record-beacon "$REL" "recordBeacon()"
    N=$($C call "$VA" "beaconCount()(uint256)" --rpc-url "$RPC" | awk '{print $1}')
    B=$((N - 1)); read -r -a BEA < <($C call "$VA" "beacons(uint256)(uint256,bytes32)" "$B" --rpc-url "$RPC" | awk '{print $1}' | tr '\n' ' '; echo)
    printf '{"index": %s, "timestamp": %s, "nonce": "%s", "submittedAt": %s, "wait": %s}\n' "$B" "${BEA[0]}" "${BEA[1]}" "$SUBMITTED" "$WAIT" | tee "$O/beacon.json"
    ;;
  finalise)
    read -r B NONCE < <(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["index"], d["nonce"])' "$O/beacon.json")
    "$TOOL" standin --template runs/span-15706/lez/blocks.txt --template-id 15706 --bridge "$BRIDGE" --blocks 12 \
      "${BURNOPT[@]}" --echo-at 8 --echo-nonce "$NONCE" --out "$RUN/zone-final" > "$RUN/zone-final.json"
    # The candidate's blocks are a prefix of the extended zone, byte for byte.
    head -n 5 "$RUN/zone-candidate/lez/blocks.txt" | cmp - <(head -n 5 "$RUN/zone-final/lez/blocks.txt") \
      && echo "blocks 1..5: the candidate's bytes"
    mkdir -p "$RUN/final"
    "$TOOL" build --params "$PARAMS" --lez "$RUN/zone-final/lez/blocks.txt" --l1 "$RUN/zone-final/l1" \
      --node-view "$RUN/zone-final/node-view" --t0 1 --tip 2 --echo-nonce "$NONCE" --prover "$REL" \
      --out "$RUN/final" --name checkpoint-a > "$RUN/final/build.out" 2>&1 || { cat "$RUN/final/build.out"; exit 1; }
    python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print("finalisation input:", d["native"], "Y", d["y"], "support", [s["id"] for s in d["support"]], "echo", d["echoNonce"][:12])' "$RUN/final/checkpoint-a.json"
    bash bin/prove.sh "$RUN/final" checkpoint-a
    tail -n 1 "$RUN/final/checkpoint-a.steps.txt" | grep -q DONE || { echo "finalisation proof failed" >&2; exit 1; }
    X=$RUN/final/checkpoint-a.prove/receipts; mapfile -t P < <(python3 -I bin/vaultcall.py "$X/journal.hex" 2>/dev/null)
    send finalize "$REL" "$FIN" "$B" "${P[0]}" "$(cat "$X/seal.hex")"
    for f in "finalState()(bytes32)" "checkpointCount()(uint256)"; do printf '%s = ' "$f"; $C call "$VA" "$f" --rpc-url "$RPC" | head -n 1; done
    ;;
  release-prove)
    [ -n "$BURNS" ] || { echo "release-prove needs BURNS" >&2; exit 2; }
    D=$(dirname "$BURNS"); mkdir -p "$RUN/release"
    "$E" crown-release --identity "$(dirname "$D")/identity.json" --burns "$BURNS" --notes "$D/notes.json" \
      --out-dir "$RUN/release" | tee "$RUN/release/crown-release.out"
    IMAGE=$RID PROGRAM=$V/rt-programs/release.bin bash bin/prove.sh "$RUN/release" "release-$RELEASE"
    tail -n 1 "$RUN/release/release-$RELEASE.steps.txt" | grep -q DONE || { echo "release proof failed" >&2; exit 1; }
    ;;
  release)
    [ -n "$BURNS" ] || { echo "release needs BURNS" >&2; exit 2; }
    X=$RUN/release/release-$RELEASE.prove/receipts; SEAL=$(cat "$X/seal.hex")
    # The vault's request from crown-release's fragment (relayer = recipient, relay fee 0, as the statement proves).
    REQV=$(python3 -I -c 'import json,sys; r=[x for x in json.load(open(sys.argv[1])) if x["name"]==sys.argv[2]][0]; print("(%s,0,%s,%s,%d,%s,%s)" % (r["token"], r["recipient"], r["relayer"], int(r["relayFee"],16), r["burnRoot"], r["nullifier"]))' "$RUN/release/releases.json" "$RELEASE")
    with() { python3 -I -c 'import sys; f=sys.argv[1][1:-1].split(","); f[int(sys.argv[2])-1]=sys.argv[3]; print("("+",".join(f)+")")' "$REQV" "$1" "$2"; }
    ROOT=$(echo "$REQV" | cut -d, -f6); RCPT=$(echo "$REQV" | cut -d, -f3)
    : > "$O/probes.tsv"; : > "$O/probes.log"
    read -r ACC FAT < <($C call "$VA" "burnRootStatus(bytes32)(bool,uint256)" "$ROOT" --rpc-url "$RPC" | awk '{print $1}' | tr '\n' ' '; echo)
    echo "burn root $ROOT: accepted $ACC, finalised at $FAT"
    if [ "$ACC" != true ]; then
      probe "release before the burn root is final (the candidate's wait)" BurnRootNotAccepted "$REL" "$RELSIG" "$REQV" "$SEAL"
      exit 0
    fi
    DELAY=$($C call "$VA" "releaseDelayFor(address,uint256)(uint256)" 0x0000000000000000000000000000000000000000 0 --rpc-url "$RPC" | awk '{print $1}')
    REVOKE=$($C call "$VA" "revokeWindow()(uint256)" --rpc-url "$RPC" | awk '{print $1}')
    OPENS=$((FAT + DELAY)); [ "$DELAY" = "$REVOKE" ] && OPENS=$((OPENS + 1))
    NOW=$($C block latest --field timestamp --rpc-url "$RPC")
    printf 'release delay\t%s s\tfinalised %s, opens %s, now %s\t-\n' "$DELAY" "$FAT" "$OPENS" "$NOW" | tee -a "$O/probes.tsv"
    # Escrow for the release: two deposits of denomination 0 (0.001 ETH) and its fees, by a stand-in depositor.
    read -r -a FEES < <($C call "$VA" "fees(address,uint256,uint8)(uint256,uint256,uint256,uint256)" 0x0000000000000000000000000000000000000000 0 0 --rpc-url "$RPC" | awk '{print $1}' | tr '\n' ' '; echo)
    TOTAL=$((1000000000000000 + FEES[0] + FEES[1]))
    for i in 0 1; do
      K=$($C call "$VA" "depositCount(address)(uint64)" "$DEPOSITOR" --rpc-url "$RPC" | awk '{print $1}')
      VALUE=$TOTAL send "deposit-$i" "$DEPOSITOR" "depositETH(uint8,bytes32,uint64)" 0 "$($C keccak "rulea stand-in deposit $i")" "$K"
    done
    if [ "$NOW" -lt "$OPENS" ]; then
      probe "release before the release delay" ReleaseDelayNotElapsed "$REL" "$RELSIG" "$REQV" "$SEAL"
    fi
    $C rpc evm_setNextBlockTimestamp "$OPENS" --rpc-url "$RPC" > /dev/null; $C rpc evm_mine --rpc-url "$RPC" > /dev/null
    probe "release to another recipient, the real seal" VerificationFailed "$REL" "$RELSIG" "$(with 3 "$NOBODY")" "$SEAL"
    probe "release of a burn that is not in the root (another nullifier)" VerificationFailed "$REL" "$RELSIG" "$(with 7 0x$(printf '5a%.0s' {1..32}))" "$SEAL"
    probe "release claiming a relay fee the proof does not name" InvalidRelayFee "$REL" "$RELSIG" "$(with 5 12345)" "$SEAL"
    probe "release under a burn root no checkpoint finalised" BurnRootNotAccepted "$REL" "$RELSIG" "$(with 6 0x$(printf '77%.0s' {1..32}))" "$SEAL"
    probe "the real release (eth_call)" accepted "$NOBODY" "$RELSIG" "$REQV" "$SEAL"
    B0=$($C balance "$RCPT" --rpc-url "$RPC")
    send release "$NOBODY" "$RELSIG" "$REQV" "$SEAL"
    B1=$($C balance "$RCPT" --rpc-url "$RPC")
    printf 'recipient %s\tbalance %s -> %s wei\t+%s wei\t-\n' "$RCPT" "$B0" "$B1" "$(python3 -I -c 'import sys; print(int(sys.argv[2])-int(sys.argv[1]))' "$B0" "$B1")" | tee -a "$O/probes.tsv"
    probe "the same release again (replay)" NullifierAlreadyUsed "$REL" "$RELSIG" "$REQV" "$SEAL"
    probe "the replay through another relayer field" NullifierAlreadyUsed "$REL" "$RELSIG" "$(with 4 "$REL")" "$SEAL"
    echo "done: $(grep -c PASS "$O/probes.tsv") PASS, $(grep -c FAIL "$O/probes.tsv") FAIL"
    ;;
  *) echo "unknown phase $1" >&2; exit 2 ;;
esac
