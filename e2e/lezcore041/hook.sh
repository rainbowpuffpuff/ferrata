#!/usr/bin/env bash
# The private claim and burn through Logos Core's own LEZ module, lez_core, on a LEZ v0.4.1 standalone sequencer that
# verifies every proof: the round trip's hook (FERRATA_CI_RT_HOOK) when e2e/lezcore041/run.sh runs
# cli/v040/roundtrip.sh. The fork of Sepolia, the zone (the programs and the stand-in instance) and the vault are
# scripts/ci/sequencer-roundtrip-hook.sh's own steps: its lines up to the user's deposit run here unchanged. Then the
# user's steps in e2e/seqnet/hook-lezcore.sh's order, through ferrata_bridge_module (LEZ v0.4.1, feature lez-041) and
# lez_core loaded in one headless Logos Core (logosctl), every call of the module recorded (lezcore/calls.jsonl):
#   chain service     seqnet-chain (Ethereum, the zone's history, the plain path kept beside), and the packages' SHA-256
#   Logos Core, probe a Logos Core with the module and lez_core at upstream main (as merged), then the run's Logos Core
#                     with the module and lez_core at the pull request's commit: main's must refuse the bridge program's
#                     configuration PDA as an unknown kind `public_pda`, the pull request's must take the entry and stop
#                     at the wallet, which is not open yet
#   deposit           the module's deposit of 0.001 ETH to the user's private account /0 (through the chain service)
#   operator import   the CI hook's: crown-driver crown-b --operator-only (Init, Register ETH, ImportRoot n=1)
#   fees              seqnet-fund: native LEZ for the user's private account /0 (e2e/seqnet/ops.sh fund's stand-in for
#                     the gas drop), from which LEZ's wallet pays the private sends' fees inside their proofs
#   claim             the module's private claim of leaf 0: lez_core's send_generic_private_transaction_with_accounts
#                     with the private account (`private_owned`) and the bridge program's PDAs (`public_pda`), executed
#                     and proven by LEZ's wallet inside Logos Core, verified and applied by the sequencer
#   claim again       the same claim: refused because the deposit is claimed, the holding unchanged
#   burn              the module's private burn of the holding to a fresh Ethereum address, the same way
#   report            lez_core's report: every read beside the chain service's (none may differ), every send
# The `secrets` in lez_core's send replies (the transactions' shared secrets) are replaced before a reply is recorded;
# the last step fails if one is found anywhere in the records.
# Proofs: real throughout (RISC0_DEV_MODE unset; the sequencer verifies; r0vm 3.1.0, the bundle's, on PATH).
# Inputs, from run.sh: LEZCORE_LOGOSCTL (logosctl), LEZCORE_MODULE_LGX, LEZCORE_PR_LGX, LEZCORE_MAIN_LGX (directories
# holding the module's, the pull request's and upstream main's .lgx), LEZCORE_SOCKETS (a short directory: Logos Core's
# sockets; a Unix socket path holds 107 bytes), LEZCORE_PROVER_THREADS (default 12).
set -uo pipefail
REPO="$CI_RT_REPO"
stop_early() { echo "lezcore041 hook: $*" >&2; exit 1; }
# The inputs, checked before the CI hook's steps (minutes of them) run.
LOGOSCTL="${LEZCORE_LOGOSCTL:?}"; MOD_LGX="${LEZCORE_MODULE_LGX:?}"; PR_LGX="${LEZCORE_PR_LGX:?}"; MAIN_LGX="${LEZCORE_MAIN_LGX:?}"
LT="${LEZCORE_SOCKETS:?}"; mkdir -p "$LT"
for x in "$MOD_LGX" "$PR_LGX" "$MAIN_LGX"; do ls "$x"/*.lgx > /dev/null 2>&1 || stop_early "no .lgx in $x"; done
[ -x "$LOGOSCTL" ] || stop_early "no logosctl ($LOGOSCTL)"
# seqnet-chain from outside TOOLS: in TOOLS, cli/v040/roundtrip-clients.sh (CI_RT_AFTER) would run its own clients.
SEQNET_CHAIN="${LEZCORE_SEQNET_CHAIN:-$CI_RT_TOOLS/seqnet-chain}"; [ -x "$SEQNET_CHAIN" ] || stop_early "no seqnet-chain ($SEQNET_CHAIN)"
# r0vm 3.1.0: the one scripts/ci/sequencer-roundtrip.sh exported for LEZ v0.4.x (RISC0_SERVER_PATH, also on PATH).
R0VM="${RISC0_SERVER_PATH:-$(command -v r0vm)}"
"$R0VM" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || stop_early "r0vm ($R0VM) is not 3.1.0"
CI_HOOK="$REPO/scripts/ci/sequencer-roundtrip-hook.sh"
MARK="# ---- the user's deposit"
grep -q "^$MARK" "$CI_HOOK" || stop_early "$CI_HOOK has no line '$MARK'"
# The CI hook's fork, zone and vault steps (and its helpers, its records and its EXIT trap: after, anvil stopped).
eval "$(sed -n "1,/^$MARK/p" "$CI_HOOK")"

M="$R/lezcore"; mkdir -p "$M"
CHAIN_PORT=18700; CHAIN_URL="http://127.0.0.1:$CHAIN_PORT/"; CHAIN_PID=""
DENOM="$(python3 -I -c 'print(10**15)')"
lezcore_finish() {
  local d
  for d in "$W/core-probe" "$W/core"; do
    [ -d "$d" ] || continue
    TMPDIR="$LT" "$LOGOSCTL" --config-dir "$d" daemon stop >> "$M/logos-daemon.txt" 2>&1 || true
    ls "$d"/logs/ > /dev/null 2>&1 && tail -n 300 "$d"/logs/*.log > "$M/$(basename "$d")-logs-tail.txt" 2>/dev/null || true
  done
  curl -fsS -m 5 -d '{"method":"module.stop","params":{}}' "$CHAIN_URL" > /dev/null 2>&1 || true
  if [ -n "$CHAIN_PID" ]; then sleep 1; kill "$CHAIN_PID" 2>/dev/null; wait "$CHAIN_PID" 2>/dev/null; fi
  return 0
}
# Logos Core and the chain service stop first: the after-clients take the chain service's port.
trap 'lezcore_finish; cleanup' EXIT

# ---- the chain service ---------------------------------------------------------------------------------------------
begin "chain service (seqnet-chain), and the packages"
U="$W/user"; mkdir -p "$U"
printf '%s\n' "$PHRASE" > "$U/seed.txt"; printf 'ci-user\n' > "$U/lez.pass"; printf 'ci-depositor\n' > "$U/eth.pass"
chmod 600 "$U/seed.txt" "$U/lez.pass" "$U/eth.pass"
cast wallet import depositor --private-key "$(cast wallet private-key --mnemonic "$ANVIL_MNEMONIC" --mnemonic-index 2)" \
  --keystore-dir "$U/keystore" --unsafe-password ci-depositor > /dev/null || die "the depositor's keystore"
[ "$(cast wallet address --keystore "$U/keystore/depositor" --password ci-depositor)" = "$DEPOSITOR" ] || die "the depositor's keystore is not anvil's account 2"
# The chain service (the plain path): the zone's history, Ethereum, and every LEZ read and send kept beside lez_core's.
# Its log holds the user's keys: it stays in the work directory.
mkdir -p "$W/chain-inbox"
"$SEQNET_CHAIN" --listen "127.0.0.1:$CHAIN_PORT" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM" \
  --keystore "$U/keystore/depositor" --password-file "$U/eth.pass" --sequencer "$SEQ" --seed "$U/seed.txt" \
  --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" \
  --bridge-program "$B/ferrata_bridge.bin" --relayer-bin "$B/ferrata-relayer" --relayer "$RELAYER" \
  --relayer-state "$W/chain-relayer" --relayer-inbox "$W/chain-inbox" --mock "$MOCK" --prover "$DEPLOYER" \
  --release-image-id "$REL_ID" --log "$W/chain-calls.raw.jsonl" --proofs real > "$W/seqnet-chain.log" 2>&1 &
CHAIN_PID=$!
chain_up=""
for _ in $(seq 120); do
  curl -fsS -m 2 -d '{"method":"module.info","params":{}}' "$CHAIN_URL" > /dev/null 2>&1 && { chain_up=1; break; }
  kill -0 "$CHAIN_PID" 2>/dev/null || break; sleep 1
done
[ -n "$chain_up" ] || { tail -n 20 "$W/seqnet-chain.log"; die "seqnet-chain did not answer module.info"; }
core_start() { # DIR: a daemon with its own configuration directory; lez_core proves in its module process
  mkdir -p "$1.home"
  env -u RISC0_DEV_MODE RISC0_SERVER_PATH="$R0VM" PATH="$(dirname "$R0VM"):$PATH" \
    RAYON_NUM_THREADS="${LEZCORE_PROVER_THREADS:-12}" TMPDIR="$LT" HOME="$1.home" \
    "$LOGOSCTL" --config-dir "$1" daemon start --detach >> "$M/logos-daemon.txt" 2>&1
}
S=""
ctl() { TMPDIR="$LT" "$LOGOSCTL" --config-dir "$S" "$@"; }
# scrub: a reply with the values of every `secrets` replaced; the values themselves go to a file in the work directory,
# which the last step looks for in the records.
SCRUBBED="<scrubbed: a lez_core send secret (the public BIP-39 test phrase, a throwaway zone)>"
: > "$W/secrets.txt"
scrub() {
  local in; in="$(cat)"
  echo "$in" | jq -r '.. | objects | .secrets? // empty | .. | strings' >> "$W/secrets.txt"
  echo "$in" | jq -c --arg s "$SCRUBBED" 'walk(if type == "object" and .secrets != null then .secrets |= (if type == "array" then map($s) else $s end) else . end)'
}
# mcall METHOD JSON: one call of the module's wallet, as the mini-app's view makes it; its line in lezcore/calls.jsonl.
n=0
mcall() {
  local method="$1" params="$2" req out rc t0 ms reply
  n=$((n + 1)); req="$W/req-$n.json"
  jq -c -n --arg m "$method" --argjson p "$params" '{method: $m, params: $p}' > "$req"
  t0=$(date +%s%N)
  out="$(ctl --timeout 3600000 call ferrata_bridge_module wallet "@$req" --json < /dev/null 2> "$W/call-$n.err")"; rc=$?
  ms=$(( ($(date +%s%N) - t0) / 1000000 ))
  reply="$(echo "$out" | jq -c '.result | if type == "string" then (fromjson? // .) else . end' 2>/dev/null)"
  [ -n "$reply" ] || reply="$(jq -c -n --arg o "$out" --arg e "$(head -c 400 "$W/call-$n.err")" '{ok: false, error: ("logosctl: " + $o + " " + $e)}')"
  reply="$(echo "$reply" | scrub)"; [ -n "$reply" ] || die "the reply of $method could not be scrubbed"
  jq -c -n --arg m "$method" --argjson p "$params" --argjson r "$reply" --argjson ms "$ms" --argjson rc "$rc" --arg t "$(date -u +%FT%TZ)" \
    '{t: $t, method: $m, request: $p, reply: $r, ms: $ms, logosctl_exit: $rc}' >> "$M/calls.jsonl"
  echo "$reply" > "$W/reply-$n.json"
  say "wallet $method ($ms ms): $(echo "$reply" | jq -r 'if .ok then (.result | if type == "object" then del(.accounts, .lez, .detail, .calls) else . end | tostring | .[0:240]) else ("ERROR " + (.error | tostring | .[0:400])) end')"
  echo "$reply" | jq -e '.ok == true' > /dev/null
}
load_core() { # DIR LEZ_LGX_DIR: a fresh daemon with the module and that lez_core installed and loaded
  S="$1"; rm -rf "$S" "$S.home"; core_start "$S" || die "logosctl daemon start ($S)"
  ctl install "$MOD_LGX"/*.lgx -y >> "$M/logos-daemon.txt" 2>&1 && ctl install "$2"/*.lgx -y >> "$M/logos-daemon.txt" 2>&1 \
    && ctl module load lez_core >> "$M/logos-daemon.txt" 2>&1 && ctl module load ferrata_bridge_module >> "$M/logos-daemon.txt" 2>&1 \
    || die "Logos Core ($S): install and load"
}
( cd "$MOD_LGX" && sha256sum ./*.lgx | sed 's#\./#ferrata_bridge_module/#'; cd "$PR_LGX" && sha256sum ./*.lgx | sed 's#\./#lez_core-pr/#';
  cd "$MAIN_LGX" && sha256sum ./*.lgx | sed 's#\./#lez_core-main/#'; "$LOGOSCTL" --version 2>&1 | head -1 ) > "$M/lgx-sha256.txt"
ok "seqnet-chain up ($(head -n 1 "$W/seqnet-chain.log" | cut -c1-120)); $(tail -n 1 "$M/lgx-sha256.txt")"

# ---- Logos Core and the probe: lez_core as merged, then the pull request's ------------------------------------------
begin "Logos Core with each lez_core, probe: the bridge program's PDA as public_pda"
probe_error() { jq -r '.result.reply.error // .error // (. | tostring)' "$1"; }
load_core "$W/core-probe" "$MAIN_LGX"
ctl module show lez_core --json < /dev/null > "$M/lez_core-main-show.json" 2>&1 || true
mcall open "$(jq -c -n --arg c "$CHAIN_URL" '{chain: $c}')" || die "open (probe)"
mcall lez_probe '{}' || die "lez_probe, lez_core as merged"
cp "$W/reply-$n.json" "$M/lez-probe-main.json"
probe_error "$M/lez-probe-main.json" | grep -q 'accounts_json\[0\] unknown kind "public_pda"$' \
  || die "lez_core as merged did not refuse the kind public_pda: $(probe_error "$M/lez-probe-main.json" | cut -c1-300)"
TMPDIR="$LT" "$LOGOSCTL" --config-dir "$S" daemon stop >> "$M/logos-daemon.txt" 2>&1 || true
load_core "$W/core" "$PR_LGX"
ctl module show lez_core --json < /dev/null > "$M/lez_core-pr-show.json" 2>&1 || true
ctl module list --json < /dev/null > "$M/modules-loaded.json" 2>&1 || true
mcall open "$(jq -c -n --arg c "$CHAIN_URL" '{chain: $c}')" || die "open"
mcall lez_probe '{}' || die "lez_probe, the pull request's lez_core"
cp "$W/reply-$n.json" "$M/lez-probe-pr.json"
# 1 is the wallet FFI's NullPointer: the entry was taken, and no wallet is open yet.
probe_error "$M/lez-probe-pr.json" | grep -q '_with_accounts: wallet FFI error 1$' \
  || die "the pull request's lez_core did not take the entry: $(probe_error "$M/lez-probe-pr.json" | cut -c1-300)"
ok "the module loaded beside each; as merged: $(probe_error "$M/lez-probe-main.json" | cut -c1-200); the pull request's: $(probe_error "$M/lez-probe-pr.json" | cut -c1-200)"

# ---- the user's wallet inside lez_core, and the deposit -------------------------------------------------------------
begin "deposit (private, through the module)"
# The user's LEZ wallet inside lez_core: a copy of the storage the chain service made from the seed (its configuration
# names this zone's sequencer).
cp -r "$U/lez-wallet" "$W/lezcore-wallet"
mcall lez "$(jq -c -n --arg c "$W/lezcore-wallet/wallet_config.json" --arg s "$W/lezcore-wallet/storage.json" --arg p "$U/lez.pass" \
  --arg b "$B/ferrata_bridge.bin" '{via: "lez_core", wallet: {config: $c, storage: $s, password_file: $p}, program_bin: $b, probe_unauthorized: false}')" \
  || die "lez_core did not open the user's wallet"
cp "$W/reply-$n.json" "$M/lez-open.json"
mcall info '{}' || die "info"
mcall scan '{}' || die "scan"
mcall registry '{}' || die "registry"
mcall price '{"denomination": 0}' || die "price"
mcall deposit '{"account": 0, "denomination": 0, "kind": "private"}' || die "the module's deposit"
[ "$(call 'nextLeafIndex()(uint64)')" = 1 ] || die "the vault holds $(call 'nextLeafIndex()(uint64)') deposits, not 1"
mcall scan '{}' || die "scan"
ok "0.001 ETH to the user's private /0 through the module; the vault's tree holds 1 leaf"

# ---- the operator's import (the CI hook's step) ---------------------------------------------------------------------
begin "operator import"
slots="$("$B/crown-driver" capture-slots | jq -r '.slots[].slot')"
sargs=(); for s in $slots; do sargs+=(--slot "$s"); done
python3 -I "$REPO/lez/crown/capture-anvil.py" --rpc "$RPC" --vault "$VAULT" --from-block "$FROM" "${sargs[@]}" "$W/capture-1" \
  > "$W/capture-1.log" 2>&1 || { tail -n 20 "$W/capture-1.log"; die "the capture of the vault"; }
"$B/crown-driver" check --chain stand-in --program-bin "$B/ferrata_lez.bin" --bridge-bin "$B/ferrata_bridge.bin" \
  --capture "$W/capture-1" --identity "$SA" --operator-only yes > "$W/check.log" 2>&1 || { tail -n 20 "$W/check.log"; die "crown-driver check"; }
"$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" --capture "$W/capture-1" --private fake --operator-only yes \
  --session-out "$W/session-b.json" --notes-out "$W/notes.json" > "$R/lez/crown-b-operator.log" 2>&1 \
  || { tail -n 25 "$R/lez/crown-b-operator.log"; die "crown-driver crown-b --operator-only"; }
jq '{blocks, configId, vault, steps: [.steps[] | {step, status, block, tx_hash: (.tx_hash // .tx)}]}' "$W/session-b.json" > "$R/lez/operator-steps.json" 2>/dev/null \
  || cp "$W/session-b.json" "$R/lez/operator-steps.json"
n_applied="$(jq '[.steps[] | select(.status == "applied")] | length' "$W/session-b.json")"
n_steps="$(jq '.steps | length' "$W/session-b.json")"
[ "$n_steps" -ge 3 ] && [ "$n_applied" = "$n_steps" ] || die "the operator's steps: $n_applied of $n_steps applied"
mcall registry '{}' || die "registry"
ok "the stand-in committee finalized the fork's block $(jq -r .block "$W/capture-1/fixture.json"); $(jq -r '[.steps[].step] | join(", ")' "$W/session-b.json"): $n_applied of $n_steps applied"

# ---- fees for the private account (the gas drop's stand-in) ---------------------------------------------------------
begin "fees (private)"
"$B/seqnet-fund" --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" \
  --faucet-home "$W/faucet" > "$W/fund.out" 2> "$W/fund.err" || { tail -n 20 "$W/fund.err"; die "seqnet-fund"; }
grep '^{' "$W/fund.out" > "$R/lez/fund.jsonl"
mcall scan '{}' || die "scan"
ok "$(jq -c '{step, tx, amount, fee_paid_in_the_proof}' "$R/lez/fund.jsonl" 2>/dev/null | tr '\n' ' ' | cut -c1-300)"

# ---- the private claim and burn through lez_core --------------------------------------------------------------------
# The job's reply (the module's claim and burn): its object with `lez` and `settled`; `reverted` is the chain service's
# reading of the block (lez.applied_per_the_chain_service) where the reply has none of its own.
SENT='[.. | objects | select(has("lez") and (.lez | type == "object") and has("settled"))] | first
      | . + {reverted_: (if has("reverted") then .reverted else .lez.applied_per_the_chain_service.reverted end),
             sent_: [.lez.attempts[]? | select(.reply.success == true)] | last}'
# sent_by_lez_core FILE: lez_core executed, proved and sent it (an attempt's reply: success, with the transaction's
# hash), and the sequencer applied it, not reverted.
sent_by_lez_core() {
  jq -e "$SENT"' | (.lez.via == "lez_core") and (.settled == true) and (.reverted_ == false)
         and (.sent_.reply.tx_hash == .tx_hash)' "$1" > /dev/null
}
summary_of() {
  jq -r "$SENT"' | "LEZ tx \(.tx_hash) in block \(.block), reverted \(.reverted_); executed and proven by lez_core in \(.proof.prove_ms) ms, verified by the sequencer, the fee paid privately by \(.sent_.reply.fee.payer) (reserve \(.sent_.reply.fee.reserve)); transaction \(.proof.tx_bytes) bytes, receipt \(.proof.receipt_bytes)"' "$1"
}
begin "claim (private, through lez_core)"
mcall claim '{"leaf_index": 0, "private": true, "wait": true}' || die "the private claim"
cp "$W/reply-$n.json" "$M/claim.json"
sent_by_lez_core "$M/claim.json" || die "the claim was not proven and sent by lez_core, or not applied: $(jq -c "$SENT"' | {via: .lez.via, settled, reverted_, sent: .sent_.reply.success, error: .sent_.reply.error}' "$M/claim.json" | cut -c1-400)"
mcall scan '{}' || die "scan"
ok "$(summary_of "$M/claim.json")"

begin "claim again refused"
if mcall claim '{"leaf_index": 0, "private": true, "wait": true}'; then
  die "a second claim of leaf 0 was not refused: $(jq -c . "$W/reply-$n.json" | cut -c1-400)"
fi
cp "$W/reply-$n.json" "$M/claim-again.json"
# Refused for this reason only: any other error (logosctl, the chain service, a wait that ran out) fails the step.
refused_as_claimed() { jq -e '.ok == false and (.error | tostring | test("ALREADY_CLAIMED"))' "$1" > /dev/null; }
refused_as_claimed "$M/claim-again.json" || die "the second claim failed for another reason: $(jq -c . "$M/claim-again.json" | cut -c1-400)"
mcall scan '{}' || die "scan"
holds_denom() { jq -e --arg d "$DENOM" '[.result.holdings[] | {account, kind, balance}] == [{account: 0, kind: "private", balance: $d}]' "$1" > /dev/null; }
holds_denom "$W/reply-$n.json" || die "the holding changed after the refused claim: $(jq -c '.result.holdings' "$W/reply-$n.json" | cut -c1-300)"
ok "refused: $(jq -r '.error | tostring' "$M/claim-again.json" | cut -c1-240); the holding unchanged"

begin "burn (private, through lez_core)"
mcall burn "$(jq -c -n --arg r "$FRESH" --arg a "$DENOM" '{account: 0, amount: $a, private: true, recipient: $r, wait: true}')" || die "the private burn"
cp "$W/reply-$n.json" "$M/burn.json"
sent_by_lez_core "$M/burn.json" || die "the burn was not proven and sent by lez_core, or not applied: $(jq -c "$SENT"' | {via: .lez.via, settled, reverted_, sent: .sent_.reply.success, error: .sent_.reply.error}' "$M/burn.json" | cut -c1-400)"
mcall scan '{}' || die "scan"
ok "$(summary_of "$M/burn.json")"

begin "lez_core's report"
mcall lez_report '{}' || die "lez_report"
jq '.result' "$W/reply-$n.json" > "$M/lez-report.json"
REPORT='{reads, reads_equal, reads_unanswered, reads_failed, private_reads, private_reads_equal, sends, sends_sent}'
# A read that differs is in none of reads_equal, reads_unanswered (no account yet) and reads_failed.
report_agrees() {
  jq -e '.reads > 0 and .reads_failed == 0 and .reads_equal + .reads_unanswered == .reads
         and .private_reads_equal == .private_reads and .sends == 2 and .sends_sent == .sends' "$1" > /dev/null
}
report_agrees "$M/lez-report.json" || die "lez_core and the chain service do not agree: $(jq -c "$REPORT" "$M/lez-report.json" | cut -c1-300)"
leaked="$(grep -v '^$' "$W/secrets.txt" | sort -u > "$W/secrets.sorted"; [ -s "$W/secrets.sorted" ] && grep -rlFf "$W/secrets.sorted" "$R")"
[ -z "$leaked" ] || die "a lez_core send secret is in the records: $leaked"
ok "$(jq -c "$REPORT" "$M/lez-report.json" | cut -c1-300)"
# The zone's transactions, as the CI hook lists them (seqnet-txs).
"$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet" --bridge-account "$BRIDGE" --attest-account "$ATTEST" > "$R/lez/transactions.tsv" 2> "$W/txs.err" || true
say "hook done"
