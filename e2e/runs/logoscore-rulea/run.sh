#!/usr/bin/env bash
# Rule (A)'s checkpoint made by two Logos modules (RFP-022 U.1): ferrata_attestor_module's collector and
# ferrata_relayer_module's prover in one headless Logos Core (logosctl), on the public testnet's own data. The first return
# trip (e2e/runs/testnet041-return-1, 19 and 20 December 2026) made its two checkpoint proofs with command-line programs.
# Here the modules make both again, from the same public data as it stood then, and the vault's own code takes them.
#
# Nothing is sent to a public chain. Ethereum is two private copies of Sepolia (anvil --fork-block-number):
#   A  before the block that took the first trip's candidate: the relayer finds burns the vault has not counted, the
#      collector builds the checkpoint's input, the relayer proves it (r0vm its child), wraps it and submits the candidate
#   B  before the block that finalised it: the wait is over, a beacon is recorded and its Echo is on LEZ; the collector
#      builds the second input, the relayer proves, wraps and finalises; then the two releases of that day are paid
# LEZ and its Bedrock channel are read as they stood then (view.py: the node's kept answers, the blocks from a synced
# Logos Blockchain node of ours and from LEZ's public RPC). So each input can be compared with the one the public vault's
# own proof was made from (testnet041-return-1/proofs/{cand,final}/checkpoint-a.json): the second must be the same byte for
# byte (inputSha256); the first must hold the same blocks, burns and signers, cut at the newest block they support (that day
# the operator named the tip: the block of the last burn, four blocks earlier).
# The relayer's Ethereum account is the public run's address, impersonated on the copies: its key is not here.
#
#   e2e/runs/logoscore-rulea/run.sh OUT WORK
#
# Environment: LOGOSCTL, RELAYER_LGX and ATTESTOR_LGX (the .lgx directories of the two modules built for LEZ v0.4.1), R0VM
# (r0vm 3.1.0, or a script that runs it), WRAP (the Groth16 prover, e2e/basecamp041/wrap.sh), CHECKPOINT_PROGRAM
# (checkpoint_lez040.bin), NODE (a synced Logos Blockchain node's HTTP API), SEPOLIA (an archive RPC of Sepolia), SOCKETS (a
# short directory), THREADS (4).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../.." && pwd)"
OUT="$(realpath -m "${1:?usage: run.sh OUT WORK}")"; WORK="$(realpath -m "${2:?usage: run.sh OUT WORK}")"
for v in LOGOSCTL RELAYER_LGX ATTESTOR_LGX R0VM WRAP CHECKPOINT_PROGRAM NODE SEPOLIA SOCKETS; do
  [ -n "${!v:-}" ] || { echo "run.sh: $v is not set" >&2; exit 2; }
done
[ ! -e "$OUT/steps.tsv" ] && [ ! -e "$WORK/core" ] || { echo "run.sh: $OUT or $WORK holds a run" >&2; exit 2; }
THREADS="${THREADS:-4}"; LEZ="${LEZ:-https://testnet.lez.logos.co}"
FIRST="$REPO/e2e/runs/testnet041-return-1/proofs"; BR="$REPO/e2e/runs/testnet041-bridge-1/params"
VAULT=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112; FROM=12365517; CHAIN=11155111
RELAYER=0x727d18759b2F120e228275D00a9690450E896cfD
BLOCK_A=12370067; BLOCK_B=12373793      # one before the public candidate's block, one before the public finalisation's
PENDING_B=23245                         # the first block LEZ's RPC still served as pending at the public finalisation (view.py)
P_VIEW_A=19801; P_VIEW_B=19802; P_A=19811; P_B=19812
NEW=$(jq -r .newState "$FIRST/cand/checkpoint-a.json"); GENESIS=$(jq -r .genesisState "$BR/params-A.json")
BRIDGE=$(jq -r .bridge.header "$BR/identity.json"); T0=$(jq -r .tip.id "$BR/identity.json")
mkdir -p "$OUT" "$WORK" "$SOCKETS"
STEPS="$OUT/steps.tsv"; : > "$STEPS"
say() { echo "[rulea $(date -u +%T)] $*"; }
begin() { CURRENT="$1"; STEP_T0=$(date +%s); say "== $1"; }
ok() { printf '%s\tok\t%s\t%s\n' "$CURRENT" "$(( $(date +%s) - STEP_T0 ))" "${1:-}" >> "$STEPS"; say "ok: $CURRENT${1:+: $1}"; }
die() { printf '%s\tFAILED\t%s\t%s\n' "$CURRENT" "$(( $(date +%s) - STEP_T0 ))" "$*" >> "$STEPS"; say "STOP in \"$CURRENT\": $*" >&2; exit 1; }
S="$WORK/core"
ctl() { TMPDIR="$SOCKETS" "$LOGOSCTL" --config-dir "$S" "$@"; }
# call MODULE METHOD [REQUEST]: one call through Logos Core, recorded in calls.jsonl; LAST holds its reply.
call() {
  local m="$1" f="$2" a=() out rc
  [ $# -lt 3 ] || { printf '%s' "$3" > "$WORK/request.json"; a=("@$WORK/request.json"); }
  out="$(ctl --timeout 600000 call "$m" "$f" ${a[@]+"${a[@]}"} --json < /dev/null 2>&1)"; rc=$?
  LAST="$(jq -c 'if (.result | type) == "string" then (.result | fromjson? // .result) else (.result // .) end' <<< "$out" 2>/dev/null || printf '%s' "$out")"
  [ "${QUIET:-}" = 1 ] || jq -c -n --arg m "$m" --arg f "$f" --arg r "${3:-}" --arg l "$LAST" --argjson rc "$rc" --arg t "$(date -u +%T)" \
    '{t: $t, module: $m, method: $f, request: ($r | fromjson? // $r), exit: $rc, reply: ($l | fromjson? // $l)}' >> "$OUT/calls.jsonl"
  return $rc
}
# lines N: the relayer's new lines into relayer-N.jsonl; REL_RUNNING says whether the daemon runs.
lines() {
  QUIET=1 call ferrata_relayer_module status "{\"since\":$SEEN}" || return 1
  jq -c '.events[]? | if type == "string" then (fromjson? // .) else . end' <<< "$LAST" >> "$OUT/relayer-$1.jsonl"
  SEEN="$(jq -r '.events_total // empty' <<< "$LAST")"; REL_RUNNING="$(jq -r .running <<< "$LAST")"
}
# await N SECONDS FILTER WHAT: until a line of the relayer meets the jq FILTER (HIT), or the time is up.
await() {
  local end=$(( $(date +%s) + $2 ))
  while :; do
    lines "$1"
    HIT="$(jq -c "select($3)" "$OUT/relayer-$1.jsonl" 2>/dev/null | head -n 1)"
    [ -z "$HIT" ] || return 0
    [ "${REL_RUNNING:-true}" = true ] || die "the relayer stopped while waited for $4: $(tail -n 2 "$OUT/relayer-$1.jsonl" | cut -c1-400)"
    local bad; bad="$(jq -c 'select(.event == "job-refused" or .event == "candidate-not-finalized")' "$OUT/relayer-$1.jsonl" | head -n 1)"
    [ -z "$bad" ] || die "$bad"
    [ "$(date +%s)" -lt "$end" ] || die "no $4 in $2 s: $(tail -n 2 "$OUT/relayer-$1.jsonl" | cut -c1-400)"
    sleep 5
  done
}
PIDS=()
finish() {
  local rc=$?; set +e
  if [ -d "$S" ]; then
    call ferrata_attestor_module collector_stop; QUIET=1 call ferrata_relayer_module stop '{"reason":"run.sh exit","since":0}'
    ctl daemon stop >> "$OUT/daemon.txt" 2>&1
    tail -n 400 "$S"/logs/*.log > "$WORK/core-logs-tail.txt" 2>/dev/null
  fi
  for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done
  exit $rc
}
trap finish EXIT
fork() {   # fork NAME PORT BLOCK: a private copy of Sepolia at BLOCK, the relayer's address impersonated
  anvil --port "$2" --fork-url "$SEPOLIA" --fork-block-number "$3" --chain-id $CHAIN --no-rate-limit --retries 10 --timeout 90000 > "$WORK/anvil-$1.log" 2>&1 &
  PIDS+=($!)
  for _ in $(seq 60); do [ "$(cast block-number --rpc-url "http://127.0.0.1:$2" 2>/dev/null)" = "$3" ] && break; sleep 1; done
  [ "$(cast block-number --rpc-url "http://127.0.0.1:$2")" = "$3" ] || die "anvil $1: $(tail -n 3 "$WORK/anvil-$1.log")"
  cast rpc anvil_impersonateAccount "$RELAYER" --rpc-url "http://127.0.0.1:$2" > /dev/null || die "anvil_impersonateAccount"
}
view() {   # view NAME PORT NODE_VIEW HEAD [PENDING_FROM]
  python3 -I "$HERE/view.py" "$2" "$3" "$4" --node "$NODE" --lez "$LEZ" --bridge "$BRIDGE" --first $(( T0 + 1 )) ${5:+--pending-from "$5"} --log "$OUT/view-$1.log" 2> "$WORK/view-$1.err" &
  PIDS+=($!)
  for _ in $(seq 50); do curl -fsS -m 2 -o /dev/null "http://127.0.0.1:$2/node/chain/fork" 2>/dev/null && return; sleep 0.2; done
  die "view.py $1: $(tail -n 3 "$WORK/view-$1.err")"
}
relayer() {   # relayer NAME ETH_PORT VIEW_PORT (--prove-nice 0: Logos Core and its children run at nice 10 already)
  SEEN=0; : > "$OUT/relayer-$1.jsonl"; mkdir -p "$WORK/relayer-$1/inbox"
  local args=(--eth-rpc "http://127.0.0.1:$2" --chain-id $CHAIN --vault $VAULT --from-block $FROM --state "$WORK/relayer-$1"
    --unlocked $RELAYER --lez-devnet "http://127.0.0.1:$3/devnet" --bridge-account "$BRIDGE" --lez-account "0x$(printf '%064d' 1)"
    --checkpoint-program "$CHECKPOINT_PROGRAM" --r0vm "$R0VM" --prove-threads "$THREADS" --prove-nice 0 --wrap-command "$WRAP"
    run --inbox "$WORK/relayer-$1/inbox" --poll-secs 5)
  call ferrata_relayer_module start "$(jq -c -n --args '{args: $ARGS.positional}' -- "${args[@]}")" || die "the relayer's start: $LAST"
  [ "$(jq -r .verdict <<< "$LAST")" = started ] || die "the relayer's start: $LAST"
}
collector() {   # collector NAME VIEW_PORT
  call ferrata_attestor_module collector_start "$(jq -c -n --arg s "$WORK/relayer-$1" --arg w "$WORK/collector" --arg v "http://127.0.0.1:$2" \
    --arg p "$BR/params-A.json" --arg i "$BR/identity.json" --arg r "$RELAYER" \
    '{relayer_state: $s, work_dir: $w, node: ($v + "/node"), lez: ($v + "/lez"), params_file: $p, identity_file: $i, prover: $r, poll_secs: 5}')" \
    || die "collector_start: $LAST"
  [ "$(jq -r .verdict <<< "$LAST")" = started ] || die "collector_start: $LAST"
}
# built NAME RECORDED OUTPUT: waits for the collector's job, keeps its description and compares it with the public run's.
built() {
  local end=$(( $(date +%s) + 1800 ))
  while :; do
    QUIET=1 call ferrata_attestor_module collector_status; ST="$LAST"
    [ "$(jq -r .built <<< "$ST")" -ge 1 ] 2>/dev/null && break
    [ "$(jq -r .errors <<< "$ST")" = 0 ] || die "the collector: $(jq -c .last_round <<< "$ST")"
    [ "$(date +%s)" -lt "$end" ] || die "no input in 1800 s: $(jq -c .last_round <<< "$ST")"
    sleep 5
  done
  jq . <<< "$ST" > "$OUT/collector-$1.json"
  JOB="$(jq -c .last_job <<< "$ST")"
  cp "$WORK/collector/$(jq -r .job <<< "$JOB").meta" "$OUT/$3" || die "no description of the input"
  [ "$(jq -S "$SAME" "$OUT/$3")" = "$(jq -S "$SAME" "$2")" ] || die "not the public run's blocks, burns or signers: $JOB"
}
# What both inputs share with the public run's, whatever their tip.
SAME='{blocks, burnCount, burnRoot, configTipHash, forkDigest, journalN, journalT, keySetHash, lezConfigId, parentState, prover, support, inputBytes, native}'
v() { local port="$1"; shift; cast call $VAULT "$@" --rpc-url "http://127.0.0.1:$port"; }
stop_daemons() {   # stop_daemons NAME
  call ferrata_attestor_module collector_stop || die "collector_stop: $LAST"
  for _ in $(seq 60); do QUIET=1 call ferrata_attestor_module collector_status; [ "$(jq -r .running <<< "$LAST")" = false ] && break; sleep 1; done
  [ "$(jq -r .running <<< "$LAST")" = false ] || die "the collector did not stop"
  call ferrata_relayer_module stop "{\"reason\":\"SIGTERM\",\"since\":$SEEN}" || die "the relayer's stop: $LAST"
  jq -c '.events[]? | if type == "string" then (fromjson? // .) else . end' <<< "$LAST" >> "$OUT/relayer-$1.jsonl"
  jq -e -s 'any(.event == "stop")' "$OUT/relayer-$1.jsonl" > /dev/null || die "the relayer's stop line is missing"
}

# ---- Logos Core -------------------------------------------------------------------------------------------------------
begin "Logos Core: ferrata_attestor_module and ferrata_relayer_module"
mkdir -p "$S.home"
env -u RISC0_DEV_MODE -u RISC0_SERVER_PATH TMPDIR="$SOCKETS" HOME="$S.home" nice -n 10 "$LOGOSCTL" --config-dir "$S" daemon start --detach > "$OUT/daemon.txt" 2>&1 || die "daemon start"
for _ in $(seq 180); do [ -s "$S/client/auto.json" ] && break; sleep 1; done
[ -s "$S/client/auto.json" ] || die "the daemon wrote no client token in 180 s"
for d in "$ATTESTOR_LGX" "$RELAYER_LGX"; do ctl install "$d"/*.lgx -y >> "$WORK/install.txt" 2>&1 || die "install $d"; done
for m in ferrata_attestor_module ferrata_relayer_module; do ctl module load "$m" >> "$WORK/install.txt" 2>&1 || die "module load $m"; done
ctl module list --json > "$WORK/modules.json" 2>&1
call ferrata_attestor_module version || die "version"; AV="$LAST"
call ferrata_relayer_module version || die "version"; RV="$LAST"
{ "$LOGOSCTL" --version 2>&1 | head -n 1; "$R0VM" --version; anvil --version | head -n 1
  for f in "$ATTESTOR_LGX"/*.lgx "$RELAYER_LGX"/*.lgx "$CHECKPOINT_PROGRAM" "$WRAP" "$HERE/run.sh" "$HERE/view.py"; do printf '%s  %s\n' "$(sha256sum < "$f" | cut -c1-64)" "$(basename "$f")"; done
  echo "ferrata_attestor_module: $AV"; echo "ferrata_relayer_module: $RV"
  echo "repository: $(git -C "$REPO" rev-parse HEAD)"; } > "$OUT/versions.txt"
ok "$(jq -c '[.[]? | .name? // empty]' "$WORK/modules.json" 2>/dev/null | cut -c1-200)"

# ---- A: the candidate ----------------------------------------------------------------------------------------------------
begin "A: a private copy of Sepolia at block $BLOCK_A; the two daemons"
fork A $P_A $BLOCK_A; view A $P_VIEW_A "$FIRST/cand/node-view.json" "$(jq -r .blocks.to "$FIRST/cand/checkpoint-a.json")"
[ "$(v $P_A 'finalState()(bytes32)')" = "$GENESIS" ] || die "the vault's final state is not its genesis state"
relayer A $P_A $P_VIEW_A; collector A $P_VIEW_A
await A 900 '.event == "checkpoint-needed"' "checkpoint-needed"
ok "the vault's final state is its genesis state; the relayer: $(jq -c '{burns, accepted}' <<< "$HIT") (needs-checkpoint.json)"
begin "A: the collector builds the checkpoint's input"
built A "$FIRST/cand/checkpoint-a.json" candidate-input.json
CAND="$(jq -r .newState "$OUT/candidate-input.json")"
[ "$(jq -r .tipId "$OUT/candidate-input.json")" -ge "$(jq -r .tipId "$FIRST/cand/checkpoint-a.json")" ] || die "an older tip than the public run's: $JOB"
ok "$(jq -r '"\(.job): \(.blocks.count) blocks, \(.burnCount) burns, \(.inputBytes) bytes, sha256 \(.inputSha256)"' <<< "$JOB"): the public run's blocks, burns and signers; tip $(jq -r .tipId <<< "$JOB"), the public run's $(jq -r .tipId "$FIRST/cand/checkpoint-a.json")"
begin "A: the relayer proves it, wraps it and submits the candidate"
await A 14400 '.event == "job-done" and .result.kind == "candidate"' "candidate"
[ "$(jq -r .result.newState <<< "$HIT")" = "$CAND" ] || die "another state: $HIT"
[ "$(v $P_A 'candidates(bytes32)(bytes32)' "$CAND")" != "0x$(printf '%064d' 0)" ] || die "the vault has no such candidate"
TXA="$(jq -r .result.tx <<< "$HIT")"
cast receipt "$TXA" --json --rpc-url "http://127.0.0.1:$P_A" | jq -c '{transactionHash, blockNumber, status, from, to, gasUsed}' > "$OUT/candidate-receipt.json"
cast tx "$TXA" input --rpc-url "http://127.0.0.1:$P_A" > "$OUT/candidate-calldata.hex"
[ "$(jq -r .status "$OUT/candidate-receipt.json")" = 0x1 ] || die "the transaction: $(cat "$OUT/candidate-receipt.json")"
A_DONE="$HIT"
ok "$(jq -r '.result | "proof \(.proveSecs | floor) s, wrap \(.wrapSecs | floor) s, gas \(.gasUsed)"' <<< "$HIT"); the vault holds the candidate $CAND"
stop_daemons A

# ---- B: the finalisation and the two releases ------------------------------------------------------------------------
begin "B: a private copy of Sepolia at block $BLOCK_B; the two daemons again"
fork B $P_B $BLOCK_B; view B $P_VIEW_B "$FIRST/final/node-view.json" "$(jq -r .blocks.to "$FIRST/final/checkpoint-a.json")" $PENDING_B
[ "$(v $P_B 'finalState()(bytes32)')" = "$GENESIS" ] || die "the vault's final state is not its genesis state"
relayer B $P_B $P_VIEW_B; collector B $P_VIEW_B
await B 900 '.event == "finalization-needed"' "finalization-needed"
[ "$(jq -r .nonce <<< "$HIT")" = "$(jq -r .echoNonce "$FIRST/final/checkpoint-a.json")" ] || die "another beacon: $HIT"
ok "the public candidate's wait is over, beacon $(jq -r .beaconIndex <<< "$HIT") recorded, its Echo on LEZ (needs-finalization.json)"
begin "B: the collector builds the second input"
built B "$FIRST/final/checkpoint-a.json" finalize-input.json
[ "$(jq -r .inputSha256 <<< "$JOB")" = "$(jq -r .inputSha256 "$FIRST/final/checkpoint-a.json")" ] || die "the input is not the public run's: $JOB"
ok "$(jq -r '"\(.job): \(.inputBytes) bytes, sha256 \(.inputSha256)"' <<< "$JOB"): the public run's input, byte for byte"
begin "B: the relayer proves it, wraps it and finalises"
await B 14400 '.event == "job-done" and .result.kind == "finalized"' "finalisation"
TXB="$(jq -r .result.tx <<< "$HIT")"; B_DONE="$HIT"
cast receipt "$TXB" --json --rpc-url "http://127.0.0.1:$P_B" | jq -c '{transactionHash, blockNumber, status, from, to, gasUsed}' > "$OUT/finalize-receipt.json"
cast tx "$TXB" input --rpc-url "http://127.0.0.1:$P_B" > "$OUT/finalize-calldata.hex"
[ "$(jq -r .status "$OUT/finalize-receipt.json")" = 0x1 ] || die "the transaction: $(cat "$OUT/finalize-receipt.json")"
[ "$(v $P_B 'finalState()(bytes32)')" = "$NEW" ] || die "the vault's final state is not $NEW"
ok "$(jq -r '.result | "proof \(.proveSecs | floor) s, wrap \(.wrapSecs | floor) s, gas \(.gasUsed)"' <<< "$HIT"); the vault's final state is $NEW"
begin "B: that day's two releases, paid by the vault under this checkpoint"
cast rpc evm_increaseTime 86400 --rpc-url "http://127.0.0.1:$P_B" > /dev/null; cast rpc evm_mine --rpc-url "http://127.0.0.1:$P_B" > /dev/null
R=(); before=()
for b in b1 b2; do
  R+=("$(jq -r .recipient "$FIRST/release/$b.request.json")"); before+=("$(cast balance "${R[-1]}" --rpc-url "http://127.0.0.1:$P_B")")
  jq --arg s "$(tr -d ' \n' < "$FIRST/release/$b.seal.hex")" '. + {seal: $s}' "$FIRST/release/$b.json" > "$WORK/relayer-B/$b.job" && mv "$WORK/relayer-B/$b.job" "$WORK/relayer-B/inbox/$b.json"
done
PAID=()
for k in 0 1; do
  await B 900 ".event == \"job-done\" and .result.kind == \"release\" and (.result.recipient | ascii_downcase) == \"${R[$k],,}\"" "release to ${R[$k]}"
  after="$(cast balance "${R[$k]}" --rpc-url "http://127.0.0.1:$P_B")"
  PAID+=("$(python3 -I -c 'import sys; print(int(sys.argv[1]) - int(sys.argv[2]))' "$after" "${before[$k]}")")
  [ "${PAID[$k]}" -gt 0 ] || die "nothing paid to ${R[$k]}"
done
ok "${PAID[0]} wei to ${R[0]}, ${PAID[1]} wei to ${R[1]}"
stop_daemons B
begin "nothing was sent to a public chain"
! grep -qi "sendTransaction\|: refused$" "$OUT"/view-A.log "$OUT"/view-B.log || die "view.py refused a request: $(grep -h -i 'sendTransaction\|: refused$' "$OUT"/view-?.log | head -n 2)"
jq -n --argjson a "$A_DONE" --argjson b "$B_DONE" --slurpfile ca "$OUT/collector-A.json" --slurpfile cb "$OUT/collector-B.json" --arg p1 "${PAID[0]}" --arg p2 "${PAID[1]}" \
  --arg r1 "${R[0]}" --arg r2 "${R[1]}" --argjson ba $BLOCK_A --argjson bb $BLOCK_B --arg v $VAULT --arg g "$GENESIS" \
  '{vault: $v, genesisState: $g, candidate: ({forkBlock: $ba, input: ($ca[0].last_job | {job, tipId, inputBytes, inputSha256})} + ($a.result | {newState, burnRoot, burnCount, proveSecs, wrapSecs, gasUsed, tx})),
    finalisation: ({forkBlock: $bb, input: ($cb[0].last_job | {job, tipId, beaconIndex, inputBytes, inputSha256})} + ($b.result | {newState, beaconIndex, proveSecs, wrapSecs, gasUsed, tx})),
    releases: [{recipient: $r1, wei: $p1}, {recipient: $r2, wei: $p2}]}' > "$OUT/facts.json" || die "facts.json"
ok "$(cat "$OUT"/view-?.log | wc -l) requests through view.py, all reads"
say "done"
