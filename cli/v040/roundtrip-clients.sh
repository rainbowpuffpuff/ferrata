#!/usr/bin/env bash
# The other clients against the round trip's live LEZ v0.4.0 zone and its anvil fork: run by
# scripts/ci/sequencer-roundtrip-hook.sh before anvil stops (CI_RT_AFTER, which cli/v040/roundtrip.sh sets), whatever the
# round trip's steps did, with its names in the environment (RPC, CHAIN, SEQ, R, W, B, U, VAULT, BRIDGE, ATTEST, SA, FROM,
# RELAYER, DEPLOYER, DEPOSITOR, MOCK, REL_ID). Records in R/clients/ (summary.tsv: client, exit, what it showed):
#   1. ferrata lez-version: this build's LEZ and the network's
#   2. attest-monitor state (monitor/attest, built on LEZ v0.4.0's lee_core): the attestation program's instance that
#      crown-driver initialised, read from the sequencer and decoded
#   3. ferrata-relayer with --sequencer, one round: its LEZ side on v0.4.0 (the version check, the burn watch over the
#      zone's blocks) beside its Ethereum side, as a fresh relayer state and LEZ wallet
#   4. seqnet-chain (the chain service, which stands in for Logos Core's own modules) and the bridge module's calls through
#      it (modules/ferrata_bridge_module's `call wallet` driver): open, info, scan, registry
# Each needs only what the round trip had made when it stopped; a client whose inputs are missing is recorded as skipped.
set -uo pipefail
C="$R/clients"; mkdir -p "$C"; S="$C/summary.tsv"; : > "$S"
CHAIN_PID=""; MODULE_PID=""
# seqnet-chain logs every reply, module.session's bridge seed among them: kept out of the record, whatever its form
# (any value of a bridge_seed field at any depth of a JSON line; on a line that is not JSON, a string or array value).
# scripts/test_verify_lez040_clients.py runs this function on every form (reviews round 2 M5, round 3).
scrub_bridge_seeds() {
  python3 -I -c '
import json, re, sys
def scrub(v):
    if isinstance(v, dict):
        return {k: ("(not recorded)" if k == "bridge_seed" else scrub(x)) for k, x in v.items()}
    return [scrub(x) for x in v] if isinstance(v, list) else v
lines = []
for line in open(sys.argv[1], encoding="utf-8").read().splitlines():
    try:
        lines.append(json.dumps(scrub(json.loads(line)), separators=(",", ":"), ensure_ascii=False))
    except ValueError:
        lines.append(re.sub(r"\"bridge_seed\"\s*:\s*(\"[^\"]*\"|\[[^\]]*\]|[^,}\]]*)", "\"bridge_seed\":\"(not recorded)\"", line))
open(sys.argv[1], "w", encoding="utf-8").write("".join(l + "\n" for l in lines))
' "$1" || sed -i -E 's/"bridge_seed" *: *("[^"]*"|\[[^]]*\])/"bridge_seed":"(not recorded)"/g' "$1"  # a file Python cannot read
}
cleanup() {
  for p in $MODULE_PID $CHAIN_PID; do kill "$p" 2>/dev/null; done
  for p in $MODULE_PID $CHAIN_PID; do
    for _ in $(seq 20); do kill -0 "$p" 2>/dev/null || break; sleep 0.25; done
    kill -9 "$p" 2>/dev/null; wait "$p" 2>/dev/null
  done
  [ -f "$C/chain-calls.jsonl" ] && scrub_bridge_seeds "$C/chain-calls.jsonl"
  return 0
}
trap cleanup EXIT
trap 'exit 130' INT TERM
note() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$S"; echo "[clients $(date -u +%T)] $1: exit $2: $3"; }
have() { [ -x "$B/$1" ] && return 0; note "$1" - "skipped: TOOLS has no $1"; return 1; }
first() { tr '\n' ' ' < "$1" | cut -c1-"${2:-240}"; }

# 1. The version.
"$B/ferrata" --sequencer "$SEQ" lez-version > "$C/lez-version.txt" 2>&1
note "ferrata lez-version" $? "$(first "$C/lez-version.txt")"

# 2. The monitor: the stand-in instance crown-driver initialised (the attestation program's account and the instance id).
if have attest-monitor; then
  if [ -n "$SA" ] && [ -f "$SA" ]; then
    PROG="$(jq -r .attestation.account "$SA")"; INST="$(jq -r .instance.id "$SA")"
    "$B/attest-monitor" state --state "lez:$SEQ" --program "$PROG" --instance "$INST" > "$C/monitor-state.json" 2> "$C/monitor-state.err"
    note "attest-monitor state" $? "program $PROG instance $INST: $(first "$C/monitor-state.json" 200) $(first "$C/monitor-state.err" 200)"
  else
    note "attest-monitor state" - "skipped: no session record (the round trip stopped before crown-a)"
  fi
fi

# 3. The relayer's LEZ side: one round with --sequencer (a fresh state and LEZ wallet; the user's seed is the relayer's
# LEZ identity here, as nothing it sends on LEZ in this round needs its own account).
if [ -n "$VAULT" ] && [ -n "$BRIDGE" ] && [ -n "$FROM" ]; then
  "$B/ferrata-relayer" --eth-rpc "$RPC" --vault "$VAULT" --chain-id "$CHAIN" --unlocked "$RELAYER" --from-block "$FROM" \
    --state "$W/relayer-lez" --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$W/relayer-lez-wallet" \
    --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" \
    run --inbox "$W/relayer-lez-inbox" --poll-secs 1 --rounds 1 > "$C/relayer-lez.jsonl" 2> "$C/relayer-lez.err"
  note "ferrata-relayer --sequencer" $? "$(first "$C/relayer-lez.jsonl" 300) $(tail -n 3 "$C/relayer-lez.err" | tr '\n' ' ' | cut -c1-200)"
else
  note "ferrata-relayer --sequencer" - "skipped: no vault or bridge program yet"
fi

# 4. The chain service and the bridge module's calls through it.
if have seqnet-chain && [ -n "$VAULT" ] && [ -n "$BRIDGE" ] && [ -n "$MOCK" ] && [ -n "$REL_ID" ]; then
  PORT=18700; mkdir -p "$W/chain-inbox"
  RISC0_DEV_MODE=1 "$B/seqnet-chain" --listen "127.0.0.1:$PORT" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" \
    --from-block "$FROM" --keystore "$U/keystore/depositor" --password-file "$U/eth.pass" --sequencer "$SEQ" \
    --seed "$U/seed.txt" --lez-wallet "$W/chain-lez-wallet" --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" \
    --bridge-program "$B/ferrata_bridge.bin" --relayer-bin "$B/ferrata-relayer" --relayer "$RELAYER" \
    --relayer-state "$W/chain-relayer" --relayer-inbox "$W/chain-inbox" --mock "$MOCK" --prover "$DEPLOYER" \
    --release-image-id "$REL_ID" --log "$C/chain-calls.jsonl" --proofs dev > "$C/seqnet-chain.log" 2>&1 &
  CHAIN_PID=$!
  up=0; for _ in $(seq 60); do
    curl -fsS -m 2 -d '{"method":"module.info","params":{}}' "http://127.0.0.1:$PORT/" > /dev/null 2>&1 && { up=1; break; }
    kill -0 "$CHAIN_PID" 2>/dev/null || break; sleep 1
  done
  if [ "$up" = 1 ]; then
    note "seqnet-chain" 0 "up: $(head -n 1 "$C/seqnet-chain.log" | cut -c1-200)"
    if have bridge-module-call; then
      printf '%s\n' "{\"method\": \"open\", \"params\": {\"chain\": \"http://127.0.0.1:$PORT/\"}}" \
        '{"method": "info", "params": {}}' '{"method": "scan", "params": {}}' '{"method": "registry", "params": {}}' \
        > "$C/module-calls.jsonl"
      RISC0_DEV_MODE=1 "$B/bridge-module-call" wallet "$C/module-calls.jsonl" > "$C/module-replies.jsonl" 2> "$C/module.err" &
      MODULE_PID=$!; wait "$MODULE_PID"; rc=$?; MODULE_PID=""; oks="$(grep -c '"ok":true' "$C/module-replies.jsonl" 2>/dev/null || true)"
      note "bridge module (calls through seqnet-chain)" "$rc" "$oks of 4 replies ok: $(first "$C/module-replies.jsonl" 300)"
    fi
  else
    note "seqnet-chain" 1 "did not come up: $(tail -n 5 "$C/seqnet-chain.log" | tr '\n' ' ' | cut -c1-300)"
  fi
  curl -fsS -m 5 -d '{"method":"module.stop","params":{}}' "http://127.0.0.1:$PORT/" > /dev/null 2>&1 || true
  sleep 1
else
  note "seqnet-chain" - "skipped: TOOLS has no seqnet-chain, or the round trip stopped before the vault and its mock"
fi
exit 0
