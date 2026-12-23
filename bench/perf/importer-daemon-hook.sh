#!/usr/bin/env bash
# rows, item 1 (RFP-022 P.6): the root importer as a daemon, measured. The hook (FERRATA_CI_RT_HOOK) of
# cli/v040/roundtrip.sh on LEZ v0.4.1's standalone sequencer (blocks every 3 s). From scripts/ci/sequencer-roundtrip-hook.sh,
# run unchanged: its helpers, the zone (crown-driver crown-a: both programs through LEZ's loader, the stand-in
# light-client instance) and the vault (DeployVault). Not its fork: a plain anvil with Sepolia's chain id and 12-s blocks,
# because the relayer checks that its Ethereum endpoint's block at the record's number has the recorded hash, and on a
# fork capture-anvil.py's header carries a replaced state root (its hash the stand-in's, not anvil's).
# Then:
#   deposit 1, its capture, crown-b --operator-only yes --import-roots no (the stand-in committee's record of that
#   block, the bridge's Init and Register; no ImportRoot: the daemon imports);
#   the daemon: ferrata-relayer --import-roots --import-every $IMPORT_EVERY (its LEZ fees from its own public account,
#   funded by seqnet-fund --public-only), under GNU time, sampled every 5 s (bench/perf/proc_sample.py), its LEZ RPC
#   and its Ethereum RPC each behind a counting relay (bench/perf/http_relay.py, totals every 60 s);
#   every $IMPORT_EVERY s for $MINUTES min: one more deposit, its capture and the stand-in committee's record of that
#   block (crown-b --operator-only yes --updates-only yes --skip-stages K-1): the daemon imports it in its next period;
#   then SIGTERM to the daemon (its stop line), the relays' totals.
# Records in CI_RT_OUT (run/): importer/ (time, samples, relays, phases, the daemon's lines), lez/, eth/, user/.
set -uo pipefail
REPO="$CI_RT_REPO"
MINUTES="${IMPORTER_MINUTES:-135}"; IMPORT_EVERY="${IMPORTER_EVERY:-900}"
CI_HOOK="$REPO/scripts/ci/sequencer-roundtrip-hook.sh"
for m in "# ---- fork" "# ---- zone: the programs and the stand-in instance" "# ---- the user's deposit"; do
  grep -q "^$m" "$CI_HOOK" || { echo "importer hook: $CI_HOOK has no line '$m'" >&2; exit 1; }
done
# The CI hook's helpers and settings (up to its fork step), then its zone and vault steps (with their records).
eval "$(sed -n '1,/^# ---- fork/p' "$CI_HOOK")"
I="$R/importer"; mkdir -p "$I"
mark() { printf '%s\t%s\n' "$(date +%s)" "$1" >> "$I/phases.tsv"; say "phase: $1"; }

begin "anvil (no fork)"
anvil --port "$PORT" --chain-id "$CHAIN" --block-time 12 --auto-impersonate --gas-limit 100000000 --silent > "$W/anvil.log" 2>&1 & ANVIL=$!
for _ in $(seq 60); do cast chain-id --rpc-url "$RPC" > /dev/null 2>&1 && break; sleep 1; done
[ "$(cast chain-id --rpc-url "$RPC" 2>/dev/null)" = "$CHAIN" ] || { tail -n 20 "$W/anvil.log"; die "anvil did not start (chain id $CHAIN)"; }
for a in "$DEPLOYER" "$RELAYER" "$DEPOSITOR"; do cast rpc anvil_setBalance "$a" 0x56bc75e2d63100000 --rpc-url "$RPC" > /dev/null || die "anvil_setBalance"; done
ok "anvil $(anvil --version | head -n 1 | awk '{print $2}'), chain id $CHAIN, a block every 12 s, no fork"

eval "$(sed -n '/^# ---- zone: the programs and the stand-in instance/,/^# ---- the user.s deposit/p' "$CI_HOOK")"

begin "deposit 1 and the operator (no ImportRoot)"
U="$W/user"; mkdir -p "$U"
printf '%s\n' "$PHRASE" > "$U/seed.txt"; printf 'ci-user\n' > "$U/lez.pass"; printf 'ci-depositor\n' > "$U/eth.pass"
chmod 600 "$U/seed.txt" "$U/lez.pass" "$U/eth.pass"
cast wallet import depositor --private-key "$(cast wallet private-key --mnemonic "$ANVIL_MNEMONIC" --mnemonic-index 2)" \
  --keystore-dir "$U/keystore" --unsafe-password ci-depositor > /dev/null || die "the depositor's keystore"
FE=("$B/ferrata" --seed "$U/seed.txt" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM")
deposit() { # K: one deposit of 0.001 ETH to the user's public /0 (a plaintext-kind deposit: the measurement is the importer's)
  u "deposit-$1" "${FE[@]}" --sequencer "$SEQ" deposit --denomination 0 --kind public --i-accept-public-account \
    --keystore "$U/keystore/depositor" --password-file "$U/eth.pass" --send --yes
}
capture() { # K: the vault captured at the latest block, then that block's record by the stand-in committee
  local k=$1 s sargs=() caps=() j
  for s in $("$B/crown-driver" capture-slots | jq -r '.slots[].slot'); do sargs+=(--slot "$s"); done
  python3 -I "$REPO/lez/crown/capture-anvil.py" --rpc "$RPC" --vault "$VAULT" --from-block "$FROM" "${sargs[@]}" "$W/capture-$k" \
    > "$W/capture-$k.log" 2>&1 || { tail -n 20 "$W/capture-$k.log"; return 1; }
  for j in $(seq 1 "$k"); do caps+=(--capture "$W/capture-$j"); done
  if [ "$k" = 1 ]; then
    "$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" "${caps[@]}" --private fake --operator-only yes \
      --import-roots no --session-out "$W/session-b-1.json" --notes-out "$W/notes-1.json" > "$R/lez/crown-b-1.log" 2>&1
  else
    "$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" "${caps[@]}" --private fake --operator-only yes \
      --updates-only yes --skip-stages $(( k - 1 )) --session-out "$W/session-b-$k.json" --notes-out "$W/notes-$k.json" \
      > "$R/lez/crown-b-$k.log" 2>&1
  fi || { tail -n 20 "$R/lez/crown-b-$k.log"; return 1; }
  jq -c --arg k "$k" '{capture: ($k | tonumber), block: .block, leafCount: (.leafCount // .leaf_count // null)}' "$W/capture-$k/fixture.json" \
    >> "$I/captures.jsonl" 2>/dev/null || true
  jq -c --arg k "$k" '{capture: ($k | tonumber), steps: [.steps[] | {step, status, block}]}' "$W/session-b-$k.json" >> "$I/operator.jsonl" 2>/dev/null || true
}
deposit 1 || die "deposit 1"
capture 1 || die "capture 1 and the operator"
ok "deposit 1 on anvil; the stand-in committee's record of its block, Init and Register applied ($(jq -r '[.steps[].step] | join(", ")' "$W/session-b-1.json"))"

begin "the importer's LEZ account"
RL="$W/relayer-lez"; mkdir -p "$RL"
printf '%s\n' "${IMPORTER_PHRASE:-legal winner thank year wave sausage worth useful legal winner thank yellow}" > "$RL/seed.txt"
printf 'rows-importer\n' > "$RL/lez.pass"; chmod 600 "$RL/seed.txt" "$RL/lez.pass"
"$B/seqnet-fund" --sequencer "$SEQ" --seed "$RL/seed.txt" --lez-wallet "$RL/wallet" --lez-password-file "$RL/lez.pass" \
  --faucet-home "$W/faucet-relayer" --public-only > "$RL/fund.out" 2> "$RL/fund.err" || { tail -n 20 "$RL/fund.err"; die "seqnet-fund (the importer)"; }
RELAYER_LEZ="$(grep '^{' "$RL/fund.out" | jq -r '.to_public_0_hex' | head -n 1)"
grep '^{' "$RL/fund.out" > "$I/importer-fund.jsonl"
[ -n "$RELAYER_LEZ" ] && [ "$RELAYER_LEZ" != null ] || die "seqnet-fund named no public account"
ok "the importer's public account $RELAYER_LEZ funded ($(jq -r .balance_after "$I/importer-fund.jsonl" | head -n 1) native LEZ) from the zone's genesis faucet"

begin "the importer as a daemon"
P_LEZ=18741; P_ETH=18742
python3 -I "$REPO/bench/perf/http_relay.py" --listen "$P_LEZ" --to "$SEQ" --stats "$I/rpc-lez.json" --series "$I/rpc-lez.series.jsonl" \
  --every 60 > "$W/relay-lez.log" 2>&1 & RLZ=$!
python3 -I "$REPO/bench/perf/http_relay.py" --listen "$P_ETH" --to "$RPC" --stats "$I/rpc-eth.json" --series "$I/rpc-eth.series.jsonl" \
  --every 60 > "$W/relay-eth.log" 2>&1 & RET=$!
sleep 2
{ sha256sum "$B/ferrata-relayer" | cut -d' ' -f1 | sed 's/^/ferrata-relayer /'; nproc --all | sed 's/^/nproc /'; grep MemTotal /proc/meminfo;
  echo "import-every $IMPORT_EVERY"; echo "poll-secs 12"; echo "minutes $MINUTES"; } > "$I/machine.txt"
mark "daemon start"
/usr/bin/time -v -o "$I/time-daemon.txt" "$B/ferrata-relayer" --eth-rpc "http://127.0.0.1:$P_ETH" --vault "$VAULT" --chain-id "$CHAIN" \
  --unlocked "$RELAYER" --from-block "$FROM" --state "$W/relayer" --sequencer "http://127.0.0.1:$P_LEZ" --seed "$RL/seed.txt" \
  --lez-wallet "$RL/wallet" --lez-password-file "$RL/lez.pass" --lez-account "$RELAYER_LEZ" --bridge-account "$BRIDGE" \
  --import-roots --import-every "$IMPORT_EVERY" run --inbox "$W/relayer-inbox" --poll-secs 12 > "$I/daemon.jsonl" 2> "$I/daemon.err" & DT=$!
sleep 3
DP="$(pgrep -P "$DT" | head -n 1)"
[ -n "$DP" ] || die "the daemon did not start: $(tail -n 5 "$I/daemon.err")"
python3 -I "$REPO/bench/perf/proc_sample.py" --pid "importer=$DP" --out "$I/samples.tsv" --every 5 & SMP=$!
stop_all() { kill -TERM "$SMP" "$RLZ" "$RET" 2>/dev/null; wait "$SMP" "$RLZ" "$RET" 2>/dev/null; }
END=$(( $(date +%s) + MINUTES * 60 )); k=1; failures=0
while [ "$(date +%s)" -lt "$END" ]; do
  kill -0 "$DP" 2>/dev/null || { mark "the daemon exited early"; break; }
  next=$(( $(date +%s) + IMPORT_EVERY ))
  [ "$next" -lt "$END" ] || { sleep $(( END - $(date +%s) )); break; }
  sleep $(( next - $(date +%s) ))
  k=$(( k + 1 ))
  if deposit "$k" && capture "$k"; then mark "deposit $k and its record"; else failures=$(( failures + 1 )); mark "deposit $k or its record FAILED"; fi
done
mark "daemon stop (SIGTERM)"
kill -TERM "$DP" 2>/dev/null; wait "$DT" 2>/dev/null
mark "daemon stopped"
stop_all
imported="$(jq -c 'select(.event == "root-imported")' "$I/daemon.jsonl" 2>/dev/null | wc -l)"
"$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet" --bridge-account "$BRIDGE" --attest-account "$ATTEST" > "$R/lez/transactions.tsv" 2>/dev/null || true
[ "$failures" = 0 ] || die "$failures deposits or records failed (importer/phases.tsv)"
[ "$imported" -ge 2 ] || die "the daemon imported $imported roots (importer/daemon.jsonl)"
ok "$(( k - 1 )) more deposits and records in $MINUTES min; the daemon imported $imported roots; stopped by SIGTERM: $(jq -c 'select(.event == "stop")' "$I/daemon.jsonl" | tail -n 1)"
