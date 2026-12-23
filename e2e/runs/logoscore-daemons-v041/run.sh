#!/usr/bin/env bash
# RFP-022 Usability #3's acceptance run: ferrata_relayer_module and ferrata_monitor_module in one headless Logos Core
# (logosctl) that also runs lez_core, eth_rpc_module and Logos's send stack, the daemons reaching LEZ only through
# lez_core (the operator's own LEZ v0.4.1 node: a follower of the zone's channel that lez_core starts inside Logos
# Core) and Ethereum only through eth_rpc_module (reads) and tx_sender_module (sends). On this machine only: a local
# LEZ v0.4.1 zone with its own Logos Blockchain node (zone.sh), and an anvil fork of Sepolia
# (scripts/ci/sequencer-roundtrip-hook.sh's fork, zone programs, vault and deposit steps, unchanged but for anvil's
# port and request rate). Nothing is sent to any public network. Ethereum reaches Logos Core through a stand-in endpoint
# in front of the fork (chainproxy.py): it serves the captured block by the hash the stand-in light client recorded
# (anvil's fork mode leaves blocks' state roots zero, so the capture rebuilds the header with the account trie's root)
# and forwards every other request to anvil unchanged.
#   A  root import    the relayer module imports the vault's deposit root through lez_core (send_generic_public_transaction
#                     paid by its own LEZ account, then poll_transaction_status); root(cid, 1) holds it, and the user's
#                     claim, an independent client reading the zone over the sequencer's RPC, is built on it
#   B  checkpoint and release
#                     after the user's burn the relayer module logs checkpoint-needed (the burn read from the follower's
#                     blocks through lez_core); it submits and finalises the checkpoint (ci_zone's journal accepted by the
#                     vault tests' mock verifier: STAND-IN proofs, as in CI's round trip) and sends the release, reading
#                     Ethereum through eth_rpc_module and sending through tx_sender_module
#   C  monitor        ferrata_monitor_module with --node lez_core:... watching a fixture vault (MonitorFixture: an
#                     accept-all verifier; committee floor 1/1, as the local channel accredits one key) cancels a
#                     candidate whose tip conflicts with the zone's final block and passes one whose tip is that block
#   D  stop and start both daemons stop (their stop line: nothing in flight), start again and repeat nothing
#   E  connections    the stop lines' module calls by module and method, and from outside the module host processes'
#                     sockets sampled every 0.2 s (sockets.py)
# Every step is a line of OUT/run/steps.tsv (the CI hook's begin/ok/die); the first failure stops the run.
#
#   e2e/runs/logoscore-daemons-v041/run.sh OUT WORK
#
# OUT must be under e2e/runs/ (forge reads the run's params.json and crown.json there: vault/foundry.toml
# fs_permissions); WORK is anywhere outside the repository.
# Environment: LOGOSCTL (logosctl at modules/scripts/check.sh's pin), LEZ_LGX (lez_core's .lgx directory), STACK (the send
# stack's lgx-* directories: modules/scripts/send-stack.sh build), MODULES (lgx-ferrata_relayer_module/ and
# lgx-ferrata_monitor_module/), TOOLS (the round trip's tools for v0.4.1: ferrata, ferrata-relayer, seqnet-fund,
# seqnet-txs, crown-driver, ci_zone_041, ferrata-e2e and the guests), BUNDLE (a LEZ v0.4.1 bundle), KEYS (a directory
# only this user reads: the keys this run makes), RISC0_HOME_LEZ, SOCKETS (a short directory: Logos Core's sockets).
# Keys: the relayer's LEZ seed is random, made here, kept in KEYS and never printed; its public account is recorded. The
# relayer's Ethereum key is anvil's published dev account 1 (the CI hook's relayer), the watcher's a random key made
# here; both enter keystore_module through the modules' `custody` as file paths.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
OUT="$(realpath -m "${1:?usage: run.sh OUT WORK}")"; WORK="$(realpath -m "${2:?usage: run.sh OUT WORK}")"
for v in LOGOSCTL LEZ_LGX STACK MODULES TOOLS BUNDLE KEYS RISC0_HOME_LEZ SOCKETS; do
  [ -n "${!v:-}" ] || { echo "run.sh: $v is not set" >&2; exit 2; }
done
NODE_API=19640; SEQ_RPC=19641; FOL_RPC=19642; ANVIL_PORT=19643; PROXY_PORT=19644; GOSSIPF=19649; METRICSF=19650; GOSSIP0=19647
CHANNEL=0101010101010101010101010101010101010101010101010101010101010101
FUND=2e03b2eff5a45478e7e79668d2a146cf2c5c7925bce927f2b1c67f2ab4fc0d26   # the zone's funding public key (zone.sh)
case "$OUT/" in "$REPO/e2e/runs/"?*) ;; *) echo "run.sh: OUT must be under $REPO/e2e/runs/ (vault/foundry.toml fs_permissions)" >&2; exit 2;; esac
[ -e "$OUT/run" ] && { echo "run.sh: $OUT/run exists" >&2; exit 2; }
mkdir -p "$OUT/run/core" "$WORK" "$SOCKETS" "$KEYS"; chmod 700 "$KEYS"
L="$OUT/run/core"   # the Logos Core records: calls.jsonl, the daemons' lines, sockets

# ---- the tools: the staged ones, and ci_zone as the round trip installs it (cli/v040/ci-zone-041.sh) ----------------
T="$WORK/tools"; rm -rf "$T"; mkdir -p "$T"
for f in "$TOOLS"/*; do ln -s "$f" "$T/$(basename "$f")"; done
install -m 755 "$REPO/cli/v040/ci-zone-041.sh" "$T/ci_zone"
mkdir -p "$WORK/zone-log"; ln -sfn "$WORK/zone/logs/seq0.log" "$WORK/zone-log/sequencer.log"

# ---- Logos Core: helpers (as modules/scripts/send-stack.sh) -------------------------------------------------------
S="$WORK/core"
ctl() { TMPDIR="$SOCKETS" "$LOGOSCTL" --config-dir "$S" "$@"; }
# c MODULE METHOD ARGS...: one call through Logos Core, recorded in calls.jsonl; LAST holds its result. Keys and
# passwords travel only as file paths (@FILE: an argument read from FILE).
c() {
  local m="$1" f="$2" out rc; shift 2
  out="$(ctl --timeout 900000 call "$m" "$f" "$@" --json < /dev/null 2>&1)"; rc=$?
  jq -c -n --args '$ARGS.positional' -- "$@" > "$WORK/.args" 2>/dev/null || echo '[]' > "$WORK/.args"
  jq -c -n --arg m "$m" --arg f "$f" --slurpfile a "$WORK/.args" --arg o "$out" --argjson rc "$rc" --arg t "$(date -u +%T)" \
    '{t: $t, module: $m, method: $f, args: $a[0], exit: $rc,
      reply: ($o | fromjson? // $o | if type == "object" and (.result | type) == "string" then .result |= (fromjson? // .) else . end)}' \
    >> "$L/calls.jsonl"
  LAST=$(jq -c 'if (.result | type) == "string" then (.result | fromjson? // .result) else (.result // .) end' <<< "$out" 2>/dev/null || echo "$out")
  echo "[core $(date -u +%T)] $m.$f -> exit $rc: ${LAST:0:300}"
  return $rc
}
# The relayer module's lines (its `status` from the last index read), appended to core/relayer.jsonl.
REL_LOG="$L/relayer.jsonl"; REL_SEEN=0; REL_RUNNING=false
rel_lines() {
  local st
  st="$(ctl --timeout 60000 call ferrata_relayer_module status "{\"since\":$REL_SEEN}" --json < /dev/null 2>/dev/null \
    | jq -c 'if (.result | type) == "string" then (.result | fromjson? // .result) else .result end' 2>/dev/null)"
  [ -n "$st" ] && [ "$st" != null ] || return 1
  jq -c '.events[]? | if type == "string" then (fromjson? // .) else . end' <<< "$st" >> "$REL_LOG"
  REL_SEEN="$(jq -r '.events_total // 0' <<< "$st")"; REL_RUNNING="$(jq -r .running <<< "$st")"
  printf '%s\n' "$st" | jq -c 'del(.events)' > "$L/relayer-status.json"
}
# wait_rel EVENT JQ-CONDITION SECONDS: a relayer line EVENT (holding the condition) from line index FROM_IDX on; LINE
wait_rel() {
  local ev="$1" cond="${2:-true}" n="${3:-300}" i
  for i in $(seq "$n"); do
    rel_lines
    LINE="$(tail -n +"$(( ${FROM_IDX:-0} + 1 ))" "$REL_LOG" | jq -c --arg e "$ev" "select(.event == \$e) | select($cond)" 2>/dev/null | head -n 1)"
    [ -n "$LINE" ] && return 0
    [ "$REL_RUNNING" = true ] || { say "the relayer module is not running: $(jq -c . "$L/relayer-status.json" | cut -c1-400)"; return 1; }
    sleep 1
  done
  return 1
}
MON_LOG="$L/monitor.jsonl"
# wait_mon KIND JQ-CONDITION SECONDS: a monitor line KIND (holding the condition) after line MON_FROM; LINE
wait_mon() {
  local kind="$1" cond="${2:-true}" n="${3:-300}" i
  for i in $(seq "$n"); do
    LINE="$(tail -n +"$(( ${MON_FROM:-0} + 1 ))" "$MON_LOG" 2>/dev/null | jq -c --arg k "$kind" "select(.kind == \$k) | select($cond)" 2>/dev/null | head -n 1)"
    [ -n "$LINE" ] && return 0
    sleep 1
  done
  return 1
}
# A daemon that calls other modules is asked to stop and replies at once (`stopping`): each call it makes is served on
# its module's main thread, which a waiting reply would hold. Its end follows the round or poll in hand.
# rel_ended SECONDS: the relayer's daemon has ended (its status: running false), its lines read.
rel_ended() {
  local i
  for i in $(seq "${1:-120}"); do rel_lines || return 1; [ "$REL_RUNNING" = false ] && return 0; sleep 1; done
  return 1
}
# mon_ended SECONDS: the monitor's daemon has ended (its status: running false); MON_STATUS holds its status.
mon_ended() {
  local i
  for i in $(seq "${1:-120}"); do
    MON_STATUS="$(ctl --timeout 60000 call ferrata_monitor_module status --json < /dev/null 2>/dev/null \
      | jq -c 'if (.result | type) == "string" then (.result | fromjson? // .result) else .result end' 2>/dev/null)"
    [ -n "$MON_STATUS" ] && [ "$MON_STATUS" != null ] || return 1
    [ "$(jq -r .running <<< "$MON_STATUS")" = false ] && return 0
    sleep 1
  done
  return 1
}
lez() { ctl --timeout 60000 call lez_core "$@" --json < /dev/null 2>/dev/null | jq -r 'if (.result | type) == "string" then .result else (.result | tostring) end'; }
srpc() { curl -fsS -m 10 -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" "http://127.0.0.1:$SEQ_RPC"; }

SOCK_PID=""; PROXY_PID=""
finish() {
  local rc=$?
  set +e
  if [ -d "$S" ]; then
    ctl --timeout 120000 call ferrata_relayer_module stop '{"reason":"run.sh exit","since":0}' --json < /dev/null > "$L/final-relayer-stop.json" 2>&1
    ctl --timeout 120000 call ferrata_monitor_module stop --json < /dev/null > "$L/final-monitor-stop.json" 2>&1
    rel_ended 180; mon_ended 120
    { echo "relayer: $(jq -c . "$L/relayer-status.json" 2>/dev/null)"; echo "monitor: $(jq -c 'del(.state)' <<< "$MON_STATUS" 2>/dev/null)"; } > "$L/final-status.txt"
    ctl --timeout 120000 call lez_core stop_sequencer --json < /dev/null > "$L/final-stop_sequencer.json" 2>&1
    ctl daemon stop >> "$L/daemon.txt" 2>&1
    ls "$S"/logs/*.log > /dev/null 2>&1 && tail -n 2000 "$S"/logs/*.log > "$L/core-logs-tail.txt" 2>/dev/null
  fi
  [ -n "$SOCK_PID" ] && { kill -TERM "$SOCK_PID" 2>/dev/null; wait "$SOCK_PID" 2>/dev/null; }
  [ -n "$PROXY_PID" ] && { kill -TERM "$PROXY_PID" 2>/dev/null; wait "$PROXY_PID" 2>/dev/null; }
  mkdir -p "$L/state"
  cp -r "$WORK/relayer-state" "$L/state/relayer" 2>/dev/null
  cp "$WORK/monitor-state.json" "$WORK/monitor-lezcore-cache.json" "$L/state/" 2>/dev/null
  bash "$HERE/zone.sh" stop "$WORK/zone" >> "$OUT/run/zone.txt" 2>&1
  cleanup 2>/dev/null   # the CI hook's: anvil stopped
  # Nothing secret in the records: no key file's content, no seed, no password (checked).
  for f in "$KEYS"/*.key "$KEYS"/relayer-seed.txt "$KEYS"/relayer-lez.pass; do
    [ -s "$f" ] || continue
    if grep -r -F -q -f <(head -n 1 "$f" | sed 's/^0x//' | grep -E '.{20,}') "$OUT" 2>/dev/null; then echo "run.sh: a key of $f is in the records" >&2; rc=1; fi
  done
  exit $rc
}

# ---- the CI hook's fork, zone programs, vault and deposit (its helpers and records), on this run's ports ----------
export CI_RT_REPO="$REPO" CI_RT_OUT="$OUT/run" CI_RT_WORK="$WORK/hook" CI_RT_TOOLS="$T" ZONE_RPC="http://127.0.0.1:$SEQ_RPC"
export CI_RT_LEZ_HOME="$RISC0_HOME_LEZ" CI_RT_R0VM31="$BUNDLE/bin/r0vm" LEZ_TAG=v0.4.1 ZONE_LOG="$WORK/zone-log"
export CI_RT_SEPOLIA_RPCS="${CI_RT_SEPOLIA_RPCS:-https://ethereum-sepolia-rpc.publicnode.com https://rpc.sepolia.ethpandaops.io}"
export RISC0_HOME="$RISC0_HOME_LEZ" RISC0_SERVER_PATH="$BUNDLE/bin/r0vm"
# anvil reads the forked state from the public RPC lazily: at most about 2 requests a second (40 compute units).
anvil() { command anvil --compute-units-per-second 40 "$@"; }
CI_HOOK="$REPO/scripts/ci/sequencer-roundtrip-hook.sh"; MARK="# ---- the operator's import"
grep -q "^$MARK" "$CI_HOOK" && grep -q '^PORT=18547$' "$CI_HOOK" || { echo "run.sh: $CI_HOOK changed (no '$MARK' or PORT line)" >&2; exit 2; }
HOOK_TEXT="$(sed -n "1,/^$MARK/p" "$CI_HOOK" | sed -e "s/^PORT=18547\$/PORT=$ANVIL_PORT/" -e '/^trap cleanup EXIT$/d')"

# The zone first (the hook's steps need its sequencer), then the hook's fork, programs, vault and deposit.
BUNDLE="$BUNDLE" bash "$HERE/zone.sh" start "$WORK/zone" > "$OUT/run/zone.txt" 2>&1 || { tail -n 20 "$OUT/run/zone.txt"; bash "$HERE/zone.sh" stop "$WORK/zone"; exit 1; }
trap finish EXIT
eval "$HOOK_TEXT"
say "the zone: $(tail -n 1 "$OUT/run/zone.txt" | cut -c1-300)"

# ---- Logos Core with lez_core, eth_rpc_module, the send stack and the two daemon modules --------------------------
begin "Logos Core: lez_core, eth_rpc_module, the send stack, ferrata_relayer_module, ferrata_monitor_module"
rm -rf "$S" "$S.home"; mkdir -p "$S.home"
env -u RISC0_DEV_MODE RISC0_SERVER_PATH="$BUNDLE/bin/r0vm" TMPDIR="$SOCKETS" HOME="$S.home" nice -n 15 "$LOGOSCTL" --config-dir "$S" \
  daemon start --detach > "$L/daemon.txt" 2>&1 || die "logosctl daemon start"
# The detached daemon writes its client token once it is up; on a loaded machine that comes seconds after `start`
# returns (23 December 2026: `install` then answered NO_DAEMON).
for _ in $(seq 1 180); do [ -s "$S/client/auto.json" ] && break; sleep 1; done
[ -s "$S/client/auto.json" ] || die "the daemon wrote no client token in 180 s"
for d in "$LEZ_LGX" "$STACK"/lgx-*/ "$MODULES/lgx-ferrata_relayer_module" "$MODULES/lgx-ferrata_monitor_module"; do
  ctl install "$d"/*.lgx -y >> "$L/install.txt" 2>&1 || die "install $d"
done
for m in lez_core tx_sender_module verified_proxy_module ferrata_relayer_module ferrata_monitor_module; do
  ctl module load "$m" >> "$L/install.txt" 2>&1 || die "module load $m"
done
ctl module list --json > "$L/modules-loaded.json" 2>&1
python3 -I "$HERE/sockets.py" --out "$L/sockets.jsonl" --path-prefix "$WORK/" relayer=ferrata_relayer_module monitor=ferrata_monitor_module \
  lez_core=lez_core eth_rpc=eth_rpc_module tx_sender=tx_sender_module & SOCK_PID=$!
{ "$LOGOSCTL" --version 2>&1 | head -n 1
  for d in "$LEZ_LGX" "$STACK"/lgx-*/ "$MODULES/lgx-ferrata_relayer_module" "$MODULES/lgx-ferrata_monitor_module"; do
    for f in "$d"/*.lgx; do printf '%s  %s\n' "$(sha256sum < "$f" | cut -c1-64)" "$(basename "$f")"; done
  done
  for f in "$TOOLS"/*; do printf '%s  tools/%s\n' "$(sha256sum < "$f" | cut -c1-64)" "$(basename "$f")"; done
  for f in "$REPO/cli/v040/ci-zone-041.sh" "$HERE/run.sh" "$HERE/zone.sh" "$HERE/sockets.py" "$HERE/chainproxy.py" "$CI_HOOK"; do
    printf '%s  %s\n' "$(sha256sum < "$f" | cut -c1-64)" "${f#"$REPO"/}"
  done
  echo "bundle: $(cat "$BUNDLE/lez-config/lez-tag.txt" 2>/dev/null) $(sha256sum < "$BUNDLE/SHA256SUMS" | cut -c1-64) SHA256SUMS"
  anvil --version | head -n 1; forge --version | head -n 1; "$BUNDLE/bin/r0vm" --version
  echo "ferrata $(git -C "$REPO" rev-parse HEAD) ($(git -C "$REPO" status --porcelain --untracked-files=no | wc -l) modified tracked files)"
} > "$OUT/versions.txt" 2>&1
ok "$(jq -r '[.[] | .name] | join(", ")' "$L/modules-loaded.json" 2>/dev/null | cut -c1-300)"

# ---- lez_core: the operator's LEZ node, a follower of the zone's channel ------------------------------------------
begin "lez_core: the operator's LEZ node (a follower of the channel)"
python3 -I - "$WORK/zone/seq0.json" "$WORK/fol.json" "$GOSSIPF" "$METRICSF" "$GOSSIP0" <<'PY'
import json, sys
src, dst, gossip, metrics, peer = sys.argv[1:6]
c = json.load(open(src))
c["gossip"] = {"listen_addr": f"/ip4/127.0.0.1/udp/{gossip}/quic-v1", "bootstrap_peers": [f"/ip4/127.0.0.1/udp/{peer}/quic-v1"]}
c["metrics_listen_address"] = f"127.0.0.1:{metrics}"
json.dump(c, open(dst, "w"), indent=2)
PY
rm -rf "$WORK/fol"
jq -c -n --arg c "$WORK/fol.json" --arg f "$FUND" '{config: $c, funding_public_key: $f}' > "$WORK/setup-args.json"
c lez_core setup_sequencer "$WORK/fol" "@$WORK/setup-args.json" || die "setup_sequencer"
jq -c -n --arg u "http://127.0.0.1:$NODE_API" --arg ch "$CHANNEL" --arg r "127.0.0.1:$FOL_RPC" --arg m "127.0.0.1:$METRICSF" \
  '{bedrock_node_url: $u, channel_id: $ch, rpc_listen_address: $r, metrics_listen_address: $m}' > "$WORK/start-args.json"
c lez_core init_logger info
c lez_core start_sequencer "$WORK/fol" "@$WORK/start-args.json" || die "start_sequencer"
for i in $(seq 1 120); do
  st="$(lez getStatus)"; tip="$(lez getLastFinalizedBlockId)"
  h0="$(srpc getLastBlockId | jq -r .result)"
  [ "$(jq -r .state <<< "$st" 2>/dev/null)" = Online ] && [[ "$tip" =~ ^[0-9]+$ ]] && [[ "$h0" =~ ^[0-9]+$ ]] && [ $(( h0 - tip )) -le 2 ] && break
  sleep 5
done
[[ "$tip" =~ ^[0-9]+$ ]] && [[ "$h0" =~ ^[0-9]+$ ]] && [ $(( h0 - tip )) -le 2 ] || die "the follower did not catch up: getStatus $st, its tip $tip, the zone's $h0"
ok "getStatus $(jq -c . <<< "$st" | cut -c1-200); its tip $tip, the producing sequencer's $h0"

# ---- the operator's Init and Register, no root import: the relayer module's (A) -------------------------------------
begin "operator: Init and Register (the root import left to the relayer module)"
slots="$("$B/crown-driver" capture-slots | jq -r '.slots[].slot')"
sargs=(); for s in $slots; do sargs+=(--slot "$s"); done
python3 -I "$REPO/lez/crown/capture-anvil.py" --rpc "$RPC" --vault "$VAULT" --from-block "$FROM" "${sargs[@]}" "$W/capture-1" \
  > "$W/capture-1.log" 2>&1 || { tail -n 20 "$W/capture-1.log"; die "the capture of the vault"; }
"$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" --capture "$W/capture-1" --private fake --operator-only yes \
  --import-roots no --session-out "$W/session-b.json" --notes-out "$W/notes.json" > "$R/lez/crown-b-operator.log" 2>&1 \
  || { tail -n 25 "$R/lez/crown-b-operator.log"; die "crown-driver crown-b --operator-only yes --import-roots no"; }
jq '{blocks, configId, vault, steps: [.steps[] | {step, status, block, tx_hash: (.tx_hash // .tx)}]}' "$W/session-b.json" > "$R/lez/operator-steps.json" 2>/dev/null \
  || cp "$W/session-b.json" "$R/lez/operator-steps.json"
n_applied="$(jq '[.steps[] | select(.status == "applied")] | length' "$W/session-b.json")"
n_steps="$(jq '.steps | length' "$W/session-b.json")"
[ "$n_applied" = "$n_steps" ] && [ "$n_steps" -ge 2 ] || die "the operator's steps: $n_applied of $n_steps applied"
jq -e '[.steps[].step | ascii_downcase | select(test("import"))] | length == 0' "$W/session-b.json" > /dev/null || die "the operator's session imported a root"
ok "the stand-in committee finalized the fork's block $(jq -r .block "$W/capture-1/fixture.json"); $(jq -r '[.steps[].step] | join(", ")' "$W/session-b.json"): $n_applied of $n_steps applied"

# ---- the relayer's LEZ account, inside lez_core's wallet --------------------------------------------------------------
begin "the relayer's LEZ account: a fresh seed, funded, its wallet opened in lez_core"
( umask 077
  cast wallet new-mnemonic --words 12 > "$KEYS/mnemonic.out" 2>&1
  awk '/^Phrase:/ { getline; print; exit }' "$KEYS/mnemonic.out" > "$KEYS/relayer-seed.txt"; rm -f "$KEYS/mnemonic.out"
  printf 'p%s\n' "$(head -c 18 /dev/urandom | base64 | tr -d '/+=\n')" > "$KEYS/relayer-lez.pass"
  tr -d '\n' < "$KEYS/relayer-lez.pass" > "$KEYS/relayer-lez.pass.arg" )
[ "$(wc -w < "$KEYS/relayer-seed.txt")" = 12 ] || die "no fresh seed"
rm -rf "$KEYS/relayer-lez-wallet" "$KEYS/lezcore-wallet"
"$B/seqnet-fund" --sequencer "$SEQ" --seed "$KEYS/relayer-seed.txt" --lez-wallet "$KEYS/relayer-lez-wallet" \
  --lez-password-file "$KEYS/relayer-lez.pass" --faucet-home "$W/faucet" --public-only > "$WORK/relayer-fund.out" 2> "$WORK/relayer-fund.err" \
  || { tail -n 20 "$WORK/relayer-fund.err"; die "seqnet-fund (the relayer's account)"; }
REL_LEZ="$(grep '^{' "$WORK/relayer-fund.out" | jq -r .to_public_0_hex | head -n 1)"
[[ "$REL_LEZ" =~ ^(0x)?[0-9a-f]{64}$ ]] || die "seqnet-fund named no public account for the relayer"
REL_LEZ="${REL_LEZ#0x}"
grep '^{' "$WORK/relayer-fund.out" | jq -c '{to_public_0_hex, balance_after}' > "$R/lez/relayer-fund.jsonl"
# The relayer's LEZ wallet, made from the seed by the tool's own wallet code: seqnet-fund --balances opens the wallet at
# --lez-wallet and makes it from the seed when it is not there (its configuration names the zone's sequencer, its
# storage is encrypted under the password), then reads public /0. lez_core opens a copy. lez_core's own default
# configuration names LEZ's public testnet, so a configuration naming any other sequencer is refused here.
"$B/seqnet-fund" --sequencer "$SEQ" --seed "$KEYS/relayer-seed.txt" --lez-wallet "$KEYS/relayer-lez-wallet" \
  --lez-password-file "$KEYS/relayer-lez.pass" --faucet-home "$W/faucet" --balances > "$WORK/relayer-balances.out" 2> "$WORK/relayer-balances.err" \
  || { tail -n 20 "$WORK/relayer-balances.err"; die "seqnet-fund --balances (the relayer's wallet made from its seed)"; }
[ -s "$KEYS/relayer-lez-wallet/storage.json" ] || die "no wallet storage made from the relayer's seed"
grep '^{' "$WORK/relayer-balances.out" | jq -c '{public_0, public_0_id}' > "$R/lez/relayer-balances.jsonl"
cp -r "$KEYS/relayer-lez-wallet" "$KEYS/lezcore-wallet" || die "the wallet's copy for lez_core"
waddr="$(jq -r .sequencer.sequencer_addr "$KEYS/lezcore-wallet/wallet_config.json")"
[ "${waddr%/}" = "${SEQ%/}" ] || die "the relayer's wallet names the sequencer $waddr, not the zone's $SEQ"
# logosctl passes an @FILE argument as the file's text, as it is (quotes too), so the password file holds the bare
# password, no newline.
c lez_core open "$KEYS/lezcore-wallet/wallet_config.json" "$KEYS/lezcore-wallet/storage.json" "@$KEYS/relayer-lez.pass.arg" true \
  || die "lez_core open"
[ "$LAST" = 0 ] || die "lez_core open answered $LAST"
c lez_core get_sequencer_addr
c lez_core get_account_public "0x$REL_LEZ"
[ -n "$LAST" ] && [ "$LAST" != '""' ] || die "lez_core's wallet does not read the relayer's account"
ok "the relayer's LEZ account $REL_LEZ (public /0 of a fresh seed; $(jq -r .balance_after "$R/lez/relayer-fund.jsonl")), in lez_core's open wallet"

# ---- Ethereum in Logos Core: eth_rpc_module on the fork, the two keys in keystore_module ---------------------------
begin "Ethereum in Logos Core: eth_rpc_module, keystore and signer roles, the daemons' keys"
( umask 077
  cast wallet private-key --mnemonic "$ANVIL_MNEMONIC" --mnemonic-index 1 > "$KEYS/relayer.key"
  cast wallet new | awk '/Private key/ {print $3}' > "$KEYS/watcher.key"
  printf 'ferrata local run only\n' > "$KEYS/password" )
[ "$(cast wallet address --private-key "$(cat "$KEYS/relayer.key")")" = "$RELAYER" ] || die "the relayer key is not anvil's account 1"
WATCHER="$(cast wallet address --private-key "$(cat "$KEYS/watcher.key")")"
cast rpc anvil_setBalance "$WATCHER" 0x56bc75e2d63100000 --rpc-url "$RPC" > /dev/null || die "anvil_setBalance (watcher)"
# The stand-in endpoint in front of the fork (chainproxy.py): the captured block by its recorded hash, anvil for the rest.
mkdir -p "$R/eth"
python3 -I "$HERE/chainproxy.py" --listen "127.0.0.1:$PROXY_PORT" --upstream "$RPC" --capture "$W/capture-1" \
  --log "$R/eth/chainproxy.jsonl" & PROXY_PID=$!
ETH_EP="http://127.0.0.1:$PROXY_PORT"
for i in $(seq 20); do
  curl -fsS -m 2 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' "$ETH_EP" > /dev/null 2>&1 && break
  sleep 0.5
done
c eth_rpc_module set_chain_config "$CHAIN" "{\"endpoint\":\"$ETH_EP\",\"name\":\"sepolia-fork\",\"testnet\":true}" || die "set_chain_config"
c eth_rpc_module block_number "$CHAIN" || die "eth_rpc_module block_number"
c keystore_module configure '{"approvers":["evm_signer_ui"],"custodians":["evm_keystore_ui","ferrata_monitor_module","ferrata_relayer_module"],"managers":["signer_manager_module"]}' || die "keystore_module configure"
c signer_manager_module configure '{"approvers":["evm_signer_ui"],"custodians":["evm_keystore_ui","ferrata_monitor_module","ferrata_relayer_module"],"signers":["keystore_module"]}' || die "signer_manager_module configure"
# custody MODULE KEY-FILE: the module's custody, called again (at most 5 times, 2 s apart) only while its unlock answers
# unknown_account: keystore_module enrols a key it imported with the signer manager in a thread of its own, and an
# unlock that comes first finds no account (seen on 22 December 2026 in a fresh Logos Core, once in three). A second
# call finds the key held already and unlocks it.
custody() {
  local i
  for i in 1 2 3 4 5; do
    c "$1" custody "{\"key_file\":\"$2\",\"password_file\":\"$KEYS/password\",\"ttl_ms\":43200000}"
    [ "$(jq -r .verdict <<< "$LAST")" = ok ] && return 0
    [ "$(jq -r '.step + " " + (.reply.code // "")' <<< "$LAST")" = "unlock unknown_account" ] || return 1
    say "custody of $1: the unlock found no account yet (call $i); again in 2 s"; sleep 2
  done
  return 1
}
custody ferrata_relayer_module "$KEYS/relayer.key" || die "the relayer's custody: $LAST"
custody ferrata_monitor_module "$KEYS/watcher.key" || die "the watcher's custody: $LAST"
ok "eth_rpc_module: chain $CHAIN at the fork; the relayer $RELAYER and the watcher $WATCHER held by keystore_module, unlocked for tx_sender_module"

# ---- the relayer module: --lez-core, --eth-via eth_rpc_module, --send-via logos -------------------------------------
REL_ARGS=(--lez-core --lez-account "$REL_LEZ" --bridge-account "$BRIDGE" --import-roots --eth-via eth_rpc_module
  --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM" --send-via logos --from "$RELAYER" --confirmations 1
  --state "$WORK/relayer-state" run --inbox "$WORK/relayer-inbox" --poll-secs 3)
mkdir -p "$WORK/relayer-inbox"
rel_start() {
  c ferrata_relayer_module start "$(jq -c -n --args '{args: $ARGS.positional}' -- "${REL_ARGS[@]}")" || return 1
  # Through lez_core and eth_rpc_module: the reply comes at once (waits false); the start line is read from status.
  [ "$(jq -r '.verdict + " " + (.waits | tostring)' <<< "$LAST")" = "started false" ]
}

begin "A: the relayer module imports the deposit root through lez_core"
FROM_IDX=0
rel_start || die "the relayer module's start: $LAST"
wait_rel start true 120 || die "no start line"
jq -e '.lezVia.module == "lez_core" and .ethVia.module == "eth_rpc_module"' <<< "$LINE" > /dev/null || die "the start line names other paths: $LINE"
cp <(jq . <<< "$LINE") "$R/core-relayer-start-line.json"
wait_rel root-imported '.applied == true' 600 || die "no root import applied: $(grep -E 'root-import' "$REL_LOG" | tail -n 3 | cut -c1-600)"
IMPORT_LINE="$LINE"
ok "$(jq -c '{leafCount, root, recordSlot, block, tx}' <<< "$LINE")"

# ---- the user: fees, the claim on the imported root, the burn (the CI hook's steps) --------------------------------
begin "fees"
"$B/seqnet-fund" --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" \
  --faucet-home "$W/faucet" --public-only > "$W/fund.out" 2> "$W/fund.err" || { tail -n 20 "$W/fund.err"; die "seqnet-fund"; }
grep '^{' "$W/fund.out" > "$R/lez/fund.jsonl"
PUB0="$(jq -r .to_public_0_hex "$R/lez/fund.jsonl" | head -n 1)"
[ -n "$PUB0" ] && [ "$PUB0" != null ] || die "seqnet-fund named no public account"
ok "native LEZ to the user's public /0 ($PUB0): $(jq -r .balance_after "$R/lez/fund.jsonl" | head -n 1)"
HOOK_REST="$(sed -n '/^begin "claim (plaintext)"/,/^# ---- the checkpoint/p' "$CI_HOOK" | sed '$d')"
[ -n "$HOOK_REST" ] || die "the CI hook has no claim and burn steps"
eval "$HOOK_REST"

begin "B: the relayer module sees the burn through lez_core (checkpoint-needed)"
wait_rel checkpoint-needed '.burns >= 1' 600 || die "no checkpoint-needed line after the burn"
ok "$(jq -c . <<< "$LINE")"

# The checkpoint journal: the CI hook's (seqnet-txs, ci_zone over the zone's own blocks, the rule (B) guest executed).
HOOK_CP="$(sed -n '/^begin "checkpoint journal"/,/^begin "checkpoint accepted"/p' "$CI_HOOK" | sed '$d')"
eval "$HOOK_CP"

begin "B: the relayer module submits and finalises the checkpoint (Ethereum through eth_rpc_module, sends through tx_sender_module)"
journal="$(jq -r .journal "$CP")"; journal="0x${journal#0x}"
dig="0x$(python3 -I -c 'import hashlib, sys; print(hashlib.sha256(bytes.fromhex(sys.argv[1])).hexdigest())' "${journal#0x}")"
cast send "$MOCK" "accept(bytes32,bytes32)" "$CPB_ID" "$dig" --rpc-url "$RPC" --unlocked --from "$DEPLOYER" > "$W/accept-cp.txt" 2>&1 \
  || { cat "$W/accept-cp.txt"; die "the mock verifier's accept (checkpoint)"; }
FROM_IDX="$REL_SEEN"
jq -n --arg j "$journal" --arg s "$SEAL" '{kind: "checkpoint", journal: $j, seal: $s}' > "$WORK/relayer-inbox/checkpoint.json"
wait_rel job-done '.job == "checkpoint.json"' 300 || die "the checkpoint job was not done: $(grep -E 'job-' "$REL_LOG" | tail -n 2 | cut -c1-600)"
CP_JOB="$LINE"
[ "$(call 'finalState()(bytes32)' | lower)" = "$(echo "$GS" | lower)" ] || die "the candidate was finalized before its wait"
pass_time 3601 "the candidate's wait (Delta 3600 s)"
wait_rel finalized true 300 || die "the relayer did not finalise the candidate"
FIN_LINE="$LINE"
FINAL="$(call 'finalState()(bytes32)')"
[ "$(echo "$FINAL" | lower)" = "$(jq -r .newState "$CP" | lower)" ] || die "the vault's final state $FINAL is not the checkpoint's"
ACCEPTED="$(call 'burnRootStatus(bytes32)(bool,uint256)' "$(jq -r .burnRoot "$CP")" | head -n 1)"
[ "$ACCEPTED" = true ] || die "the vault has not accepted the checkpoint's burn root"
ok "submitCandidate ($(jq -c '.result.via // .result.tx // .result' <<< "$CP_JOB" | cut -c1-200)), finalizeAttested ($(jq -c '{tx, via}' <<< "$FIN_LINE" | cut -c1-200)); finalState $FINAL; burn root accepted"

# The release: the CI hook's journal step, then the job through the relayer module.
HOOK_REL="$(sed -n '/^begin "release journal"/,/^begin "release paid"/p' "$CI_HOOK" | sed '$d')"
eval "$HOOK_REL"
begin "B: the relayer module sends the release"
rj="$(jq -r .journal "$W/release-job.json")"; rj="0x${rj#0x}"
rdig="0x$(python3 -I -c 'import hashlib, sys; print(hashlib.sha256(bytes.fromhex(sys.argv[1])).hexdigest())' "${rj#0x}")"
cast send "$MOCK" "accept(bytes32,bytes32)" "$REL_ID" "$rdig" --rpc-url "$RPC" --unlocked --from "$DEPLOYER" > "$W/accept-release.txt" 2>&1 \
  || { cat "$W/accept-release.txt"; die "the mock verifier's accept (release)"; }
FROM_IDX="$REL_SEEN"
cp "$W/release-job.json" "$WORK/relayer-inbox/release.json"
wait_rel job-done '.job == "release.json"' 300 || die "the release job was not done: $(grep -E 'job-' "$REL_LOG" | tail -n 2 | cut -c1-600)"
REL_JOB="$LINE"
jq -e '.result.via.path == "logos" or (.result.via | tostring | test("tx_sender"))' <<< "$REL_JOB" > /dev/null || say "the release's line names no tx_sender_module path: $REL_JOB"
topic="$(cast keccak 'Release(bytes32,address,address,uint256,address,uint256,bytes32)')"
ev="$(cast logs --rpc-url "$RPC" --address "$VAULT" --from-block "$FROM" "$topic" --json)"
[ "$(echo "$ev" | jq length)" = 1 ] || die "the vault emitted $(echo "$ev" | jq length) Release events, not 1"
RELEASE_TX="$(echo "$ev" | jq -r '.[0].transactionHash')"
words="$(echo "$ev" | jq -r '.[0].data' | sed 's/^0x//')"
AMOUNT="$(python3 -I -c 'import sys; d = sys.argv[1]; print(int(d[0:64], 16))' "$words")"
FRESH_BAL="$(cast balance "$FRESH" --rpc-url "$RPC")"
[ "$AMOUNT" = "$DENOM" ] && [ "$FRESH_BAL" -gt 0 ] || die "the Release event's amount $AMOUNT (the burn's $DENOM), the fresh address holds $FRESH_BAL"
ok "Ethereum tx $RELEASE_TX: Release of $AMOUNT wei; the fresh address holds $FRESH_BAL wei; $(jq -c '.result.via // {}' <<< "$REL_JOB" | cut -c1-200)"

# ---- C: the monitor module on a fixture vault, its node view from lez_core -----------------------------------------
begin "C: the fixture vault (committee floor 1/1: the local channel's one key)"
CH="$(curl -fsS -m 10 "http://127.0.0.1:$NODE_API/channel/$CHANNEL")" || die "the node's /channel"
echo "$CH" > "$R/lez/channel.json"
NKEYS="$(jq '.accredited_keys | length' <<< "$CH")"
[ "$NKEYS" -ge 1 ] || die "the channel accredits no key"
TK=$(( (2 * NKEYS + 2) / 3 )); [ "$TK" -gt $(( NKEYS - 1 )) ] && TK=$(( NKEYS - 1 )); [ "$TK" -lt 1 ] && TK=1
FIX_DEPLOYER=0x000000000000000000000000000000005E9DE903; FIX_ADMIN=0x000000000000000000000000000000005E9DE904
FIX_FREEZER=0x000000000000000000000000000000005E9DE905; FIX_FEES=0x000000000000000000000000000000005E9DE906
FIX_PROVER=0x000000000000000000000000000000005E9DE907
for a in "$FIX_DEPLOYER" "$FIX_ADMIN" "$FIX_PROVER"; do cast rpc anvil_setBalance "$a" 0x56bc75e2d63100000 --rpc-url "$RPC" > /dev/null; done
label() { cast keccak "ferrata/logoscore-daemons/$1"; }
FIX_GENESIS="$(label genesis)"
( cd "$REPO/vault" && FIXTURE_MODE_A=false FIXTURE_GENESIS="$FIX_GENESIS" FIXTURE_ADMIN="$FIX_ADMIN" FIXTURE_FREEZER="$FIX_FREEZER" \
  FIXTURE_WATCHER="$WATCHER" FIXTURE_FEES="$FIX_FEES" FIXTURE_N_MIN="$NKEYS" FIXTURE_T_MIN="$TK" \
  forge script script/MonitorFixture.s.sol:MonitorFixture --rpc-url "$RPC" --slow --broadcast --unlocked --sender "$FIX_DEPLOYER" ) \
  > "$W/fixture-forge.log" 2>&1 || { tail -n 30 "$W/fixture-forge.log"; die "MonitorFixture"; }
FIXTURE="$(jq -r '.transactions[] | select(.contractName=="FerrataVault") | .contractAddress' \
  "$REPO/vault/broadcast/MonitorFixture.s.sol/$CHAIN/run-latest.json" | tail -n 1)"
FIXTURE="$(cast to-check-sum-address "$FIXTURE")"; FIX_BLOCK="$(cast block-number --rpc-url "$RPC")"
rm -rf "$REPO/vault/broadcast/MonitorFixture.s.sol/$CHAIN"
[ "$(cast call "$FIXTURE" 'nMin()(uint32)' --rpc-url "$RPC")" = "$NKEYS" ] || die "the fixture's nMin is not $NKEYS"
ok "fixture vault $FIXTURE at block $FIX_BLOCK: rule (B), nMin $NKEYS, tMin $TK (the channel accredits $NKEYS key(s)), watcher $WATCHER"

begin "C: the monitor module with its node view from lez_core"
# T0: a final block of the zone now (the configuration's history starts there). The script reads blocks from the
# follower lez_core runs (its own RPC, rpc_listen_address) and from the producing sequencer, each a sequencer's getBlock:
# borsh, the hash at bytes 40..72 after the id and the parent's hash, bedrock_status the last byte (Pending 0, Safe 1,
# Finalized 2). Not through logosctl: lez_core's getBlocks and getBlockById take their numbers as strings, and logosctl
# turns any argument that reads as a number into one (" 64", "+64" and an @FILE holding 64 too).
frpc() { curl -fsS -m 10 -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" "http://127.0.0.1:$FOL_RPC"; }
blk_of() { # RPC ID: "HASH STATUS"
  "$1" getBlock "[$2]" | jq -r '.result // empty' | python3 -I -c 'import base64, sys
b = base64.b64decode(sys.stdin.read())
print("0x" + b[40:72].hex(), ["Pending", "Safe", "Finalized"][b[-1]])' 2>/dev/null
}
fin_now() { # the follower's newest Finalized block, among its newest 64
  local tip i; tip="$(frpc getLastBlockId | jq -r .result)"; [[ "$tip" =~ ^[0-9]+$ ]] || return 0
  for i in $(seq "$tip" -1 $(( tip > 64 ? tip - 63 : 1 ))); do
    [ "$(blk_of frpc "$i" | cut -d' ' -f2)" = Finalized ] && { echo "$i"; return 0; }
  done
}
hash_of() { # ID: the block's hash in the follower, equal to the producing sequencer's
  local h s; h="$(blk_of frpc "$1" | cut -d' ' -f1)"; s="$(blk_of srpc "$1" | cut -d' ' -f1)"
  [ -n "$h" ] && [ "$h" = "$s" ] || { say "block $1: the follower has $h, the producing sequencer $s"; return 1; }
  echo "$h"
}
T0="$(fin_now)"; [ -n "$T0" ] || die "no Finalized block among the follower's newest 64 (its tip: $(frpc getLastBlockId | cut -c1-200))"
T0_HASH="$(hash_of "$T0")" || die "the follower's block $T0 is not the zone's"
NODE="lez_core:t0=$T0:$T0_HASH,keys=http://127.0.0.1:$NODE_API,cache=$WORK/monitor-lezcore-cache.json,label=own-node"
MON_ARGS=(--eth-via eth_rpc_module --vault "$FIXTURE" --chain-id "$CHAIN" --node "$NODE" --state "$WORK/monitor-state.json"
  --send-via logos --from "$WATCHER" --alert-log "$MON_LOG" --alert-level info --start-block "$FIX_BLOCK" --poll 5
  --confirmations 0)
mon_start() {
  c ferrata_monitor_module start "$(jq -c -n --args '{args: $ARGS.positional}' -- "${MON_ARGS[@]}")" || return 1
  # Through lez_core and eth_rpc_module: the reply comes at once (waits false); the start is read from the alert log.
  [ "$(jq -r '.verdict + " " + (.waits | tostring)' <<< "$LAST")" = "started false" ]
}
MON_FROM=0
mon_start || die "the monitor module's start: $LAST"
wait_mon started true 120 || die "no started line"
jq -e '.ethVia.module == "eth_rpc_module" and (.lezVia[0].module == "lez_core")' <<< "$LINE" > /dev/null || die "the started line names other paths: $LINE"
cp <(jq . <<< "$LINE") "$R/core-monitor-start-line.json"
ok "$(jq -c '{nodes, ethVia, sendVia, resumed}' <<< "$LINE" | cut -c1-400)"

# Candidates: their tip a final block of the zone F (id and hash from the producing sequencer), n = t = the channel's.
cp_sig="(uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32)"
zero=0x0000000000000000000000000000000000000000000000000000000000000000
begin "C: a wrong candidate (its tip conflicts with the zone's final block) is cancelled"
sleep 15
TIP_W="$(fin_now)"; [ -n "$TIP_W" ] || die "no final block"
HASH_W="$(hash_of "$TIP_W")" || die "the follower's block $TIP_W is not the zone's"
WRONG_HASH="$(label "forged/$TIP_W")"
cw="($NKEYS,$TK,$FIX_GENESIS,$(label state/wrong),$(label burn-root/wrong),0,0,false,$zero,$TIP_W,$WRONG_HASH,$NKEYS,$TK)"
MON_FROM="$(wc -l < "$MON_LOG")"
cast send --unlocked --from "$FIX_PROVER" --rpc-url "$RPC" "$FIXTURE" "submitCandidate($cp_sig,bytes)" "$cw" 0x > "$W/submit-wrong.txt" 2>&1 \
  || { cat "$W/submit-wrong.txt"; die "submitCandidate (wrong)"; }
wait_mon cancelled true 300 || die "the monitor did not cancel the wrong candidate: $(tail -n 5 "$MON_LOG" | cut -c1-400)"
CANCEL_LINE="$LINE"
jq -e '(.reason | tostring | test("TipConflict|tipConflict|Conflict"))' <<< "$CANCEL_LINE" > /dev/null || say "the cancel's reason: $(jq -c .reason <<< "$CANCEL_LINE")"
ok "tip $TIP_W with hash $WRONG_HASH (the zone's: $HASH_W): $(jq -c '{reason, tx, via}' <<< "$CANCEL_LINE" | cut -c1-400)"

begin "C: a right candidate (its tip the zone's final block) passes and is finalised"
TIP_R="$(fin_now)"; [ -n "$TIP_R" ] || die "no final block"
HASH_R="$(hash_of "$TIP_R")" || die "the follower's block $TIP_R is not the zone's"
RIGHT_STATE="$(label state/right)"
cr="($NKEYS,$TK,$FIX_GENESIS,$RIGHT_STATE,$(label burn-root/right),0,0,false,$zero,$TIP_R,$HASH_R,$NKEYS,$TK)"
MON_FROM="$(wc -l < "$MON_LOG")"
cast send --unlocked --from "$FIX_PROVER" --rpc-url "$RPC" "$FIXTURE" "submitCandidate($cp_sig,bytes)" "$cr" 0x > "$W/submit-right.txt" 2>&1 \
  || { cat "$W/submit-right.txt"; die "submitCandidate (right)"; }
wait_mon candidate-passed true 300 || die "the monitor did not pass the right candidate: $(tail -n 5 "$MON_LOG" | cut -c1-400)"
PASS_LINE="$LINE"
sleep 12
! tail -n +"$(( MON_FROM + 1 ))" "$MON_LOG" | jq -e 'select(.kind == "cancelled")' > /dev/null 2>&1 || die "the monitor cancelled the right candidate"
pass_time 3601 "the fixture candidate's wait (Delta 3600 s)"
cast send --unlocked --from "$FIX_PROVER" --rpc-url "$RPC" "$FIXTURE" "finalizeAttested($cp_sig)" "$cr" > "$W/finalize-right.txt" 2>&1 \
  || { cat "$W/finalize-right.txt"; die "finalizeAttested (right)"; }
[ "$(cast call "$FIXTURE" 'finalState()(bytes32)' --rpc-url "$RPC" | lower)" = "$(echo "$RIGHT_STATE" | lower)" ] || die "the right candidate is not final"
ok "tip $TIP_R with the zone's hash $HASH_R: $(jq -c . <<< "$PASS_LINE" | cut -c1-300); finalised after Delta"

# ---- D: both stop cleanly and start again without repeating work ----------------------------------------------------
begin "D: both daemons stop (nothing in flight)"
sleep 10
c ferrata_relayer_module stop '{"reason":"SIGTERM","since":0}' > /dev/null
jq -c '{verdict, running, stopping, waits}' <<< "$LAST" > "$R/core-relayer-stop-reply-1.json"
rel_ended 180 || die "the relayer did not end after its stop: $(jq -c . "$L/relayer-status.json" | cut -c1-400)"
REL_STOP="$(jq -c 'select(.event == "stop")' "$REL_LOG" | tail -n 1)"
[ -n "$REL_STOP" ] || die "no relayer stop line"
jq -e '.inFlight.ethereum == false and .inFlight.rootImport == false' <<< "$REL_STOP" > /dev/null || die "the relayer stopped with work in flight: $REL_STOP"
c ferrata_monitor_module stop > /dev/null
jq -c '{verdict, running, stopping, waits}' <<< "$LAST" > "$R/core-monitor-stop-reply-1.json"
wait_mon stopped true 120 || die "no monitor stopped line"
MON_STOP="$LINE"
mon_ended 120 || die "the monitor did not end after its stop: $(cut -c1-400 <<< "$MON_STATUS")"
jq -e '.inFlight == []' <<< "$MON_STOP" > /dev/null || die "the monitor stopped with work in flight: $MON_STOP"
jq . <<< "$REL_STOP" > "$R/core-relayer-stop-1.json"; jq . <<< "$MON_STOP" > "$R/core-monitor-stop-1.json"
ok "relayer: $(jq -c '{reason, rounds, inFlight}' <<< "$REL_STOP"); monitor: $(jq -c '{polls, inFlight}' <<< "$MON_STOP")"

begin "D: both start again and repeat nothing"
REL_N1="$(wc -l < "$REL_LOG")"; MON_N1="$(wc -l < "$MON_LOG")"
SCAN1="$(jq -c '{next, lastHash}' "$WORK/relayer-state/lez-core-scan.json" 2>/dev/null)"
# A new daemon numbers its lines from 0 again; FROM_IDX is a line of core/relayer.jsonl.
REL_SEEN=0; FROM_IDX="$REL_N1"; rel_start || die "the relayer module's second start: $LAST"
wait_rel start true 120 || die "no second start line"
MON_FROM="$MON_N1"; mon_start || die "the monitor module's second start: $LAST"
wait_mon started true 120 || die "no second started line"
jq -e '.resumed == true' <<< "$LINE" > /dev/null || say "the monitor's second start: resumed is $(jq -c .resumed <<< "$LINE")"
sleep 45
rel_lines
NEW_REL="$(tail -n +"$(( REL_N1 + 1 ))" "$REL_LOG")"
NEW_MON="$(tail -n +"$(( MON_N1 + 1 ))" "$MON_LOG")"
for e in root-imported root-import-failed job-done finalized submitted release-sent; do
  ! jq -e --arg e "$e" 'select(.event == $e)' <<< "$NEW_REL" > /dev/null 2>&1 || die "the restarted relayer did $e again"
done
for k in cancelled transaction-sent; do
  ! jq -e --arg k "$k" 'select(.kind == $k)' <<< "$NEW_MON" > /dev/null 2>&1 || die "the restarted monitor did $k again"
done
printf '%s\n' "$NEW_REL" > "$R/core-relayer-after-restart.jsonl"; printf '%s\n' "$NEW_MON" > "$R/core-monitor-after-restart.jsonl"
ok "relayer: $(jq -c -s '[.[].event] | group_by(.) | map({(.[0]): length}) | add' <<< "$NEW_REL"); its lez_core scan record at the stop $SCAN1, its first rounds after: $(jq -c -s '[.[] | select(.event == "start")][0].lezVia.lastRound' <<< "$NEW_REL"); monitor: $(jq -c -s '[.[].kind] | group_by(.) | map({(.[0]): length}) | add' <<< "$NEW_MON")"

# ---- E: what each daemon asked of Logos Core's modules, and their processes' sockets -------------------------------
begin "E: module calls by module and method; the daemon processes' sockets"
c ferrata_relayer_module stop '{"reason":"SIGTERM","since":0}' > /dev/null
rel_ended 180 || die "the relayer did not end after its second stop: $(jq -c . "$L/relayer-status.json" | cut -c1-400)"
REL_STOP2="$(jq -c 'select(.event == "stop")' "$REL_LOG" | tail -n 1)"
MON_FROM="$(wc -l < "$MON_LOG")"
c ferrata_monitor_module stop > /dev/null
wait_mon stopped true 120 || die "no monitor stopped line"
MON_STOP2="$LINE"
mon_ended 120 || die "the monitor did not end after its second stop: $(cut -c1-400 <<< "$MON_STATUS")"
jq . <<< "$REL_STOP2" > "$R/core-relayer-stop-2.json"; jq . <<< "$MON_STOP2" > "$R/core-monitor-stop-2.json"
kill -TERM "$SOCK_PID" 2>/dev/null; wait "$SOCK_PID" 2>/dev/null; SOCK_PID=""
SUM="$(jq -c 'select(.summary == true)' "$L/sockets.jsonl" | tail -n 1)"
[ -n "$SUM" ] || die "no socket summary"
jq . <<< "$SUM" > "$R/core-sockets-summary.json"
# The relayer's process: no TCP or UDP peer at all (Logos Core's calls are Unix sockets). The monitor's: the Logos
# Blockchain node's HTTP API only (its key-set read, the one request it makes itself).
own="$(jq -r '(.names.relayer.remotes | map("relayer " + .)) + (.names.monitor.remotes | map(select(. != "tcp 127.0.0.1:'"$NODE_API"'")) | map("monitor " + .)) | join(", ")' <<< "$SUM")"
[ -z "$own" ] || die "a daemon's process held a connection of its own: $own"
[ "$(jq '.names.relayer.samples > 0 and .names.monitor.samples > 0' <<< "$SUM")" = true ] || die "the daemons' processes were not sampled"
jq -e --arg p ":$PROXY_PORT\$" '.names.eth_rpc.remotes | map(select(test($p))) | length > 0' <<< "$SUM" > /dev/null || say "eth_rpc_module's process was not seen connected to the run's Ethereum endpoint (the sampler's control)"
for f in "$REL_STOP2" "$MON_STOP2"; do jq -e '.moduleCalls | type == "object"' <<< "$f" > /dev/null || die "a stop line has no moduleCalls: $f"; done
ok "relayer: moduleCalls $(jq -c .moduleCalls <<< "$REL_STOP2" | cut -c1-400), lez_core's last round $(jq -c .lezVia.lastRound <<< "$REL_STOP2"); monitor: moduleCalls $(jq -c .moduleCalls <<< "$MON_STOP2" | cut -c1-400); sockets: relayer $(jq -c .names.relayer.remotes <<< "$SUM"), monitor $(jq -c .names.monitor.remotes <<< "$SUM")"

jq -n --arg v "$VAULT" --arg c "$CID" --arg fx "$FIXTURE" --arg rl "$REL_LEZ" --arg r "$RELAYER" --arg w "$WATCHER" \
  --argjson imp "$IMPORT_LINE" --arg rt "$RELEASE_TX" --arg t0 "$T0" --arg f "$TIP_W" --arg f2 "$TIP_R" \
  '{vault: $v, configId: $c, fixtureVault: $fx, relayerLezAccount: $rl, relayer: $r, watcher: $w, rootImport: $imp,
    releaseTx: $rt, monitorT0: ($t0 | tonumber), wrongTip: ($f | tonumber), rightTip: ($f2 | tonumber)}' > "$R/facts.json"
say "the run: every step ok ($(wc -l < "$STEPS") steps)"
