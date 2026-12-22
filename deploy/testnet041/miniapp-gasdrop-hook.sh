#!/usr/bin/env bash
# RFP-022 U.5 and Priv.7: the mini-app's private claim and burn, their LEZ fee paid by the network's gas-drop relayer by
# default, on a LEZ v0.4.1 standalone sequencer that verifies every proof. The round trip's hook (FERRATA_CI_RT_HOOK)
# when cli/v040/roundtrip.sh runs it; real proofs throughout (RISC0_DEV_MODE unset; r0vm 3.1.0 from the bundle; no GPU).
# From scripts/ci/sequencer-roundtrip-hook.sh, run unchanged: its helpers, the zone (both programs through LEZ's loader,
# the stand-in light-client instance) and the vault. Not its fork: a plain anvil with Sepolia's chain id on its own port
# (MINIAPP_ANVIL_PORT), so this runs beside another round trip. Then:
#   deposit           0.01 ETH (denomination 1) to the user's private /0, by the `ferrata` tool (the CI hook's user)
#   operator          the vault captured and its block recorded by the stand-in committee; Init, Register ETH and
#                     ImportRoot n=1 (crown-driver crown-b --operator-only)
#   the network       its gas-drop relayer as deploy/testnet041/gasdrop.sh runs it (fresh keys under MINIAPP_KEYS: its
#                     public /0 paid by this zone's faucet, its private /0 by gasdrop.sh fund), and the test network's
#                     gateway (deploy/testnet/host/bin/ferrata-gateway, FERRATA_LEZ_TAG=v0.4.1) in front of the
#                     sequencer: /rpc, and /relayer/gas-drop (the terms, the guest gasdrop_31, the inbox, each job's
#                     receipt checked by `ferrata-gasdrop check-job` before it counts)
#   the mini-app      the bridge module's calls (modules/ferrata_bridge_module, its `call wallet` driver, no view),
#                     through the chain service seqnet-chain whose sequencer is the gateway's /rpc, with no gas-drop
#                     setting: open, scan, gas_drop (the fee payer it would use, in the tool's words), gas_drop with
#                     no_gas_drop (the opt-out's words), the private claim of leaf 0 (a job: the drop's receipt proven
#                     and handed to the relayer through the gateway, its sealed credit awaited, the claim proven with
#                     that one-time account paying), the private burn of 0.001 ETH (paid from what the drop left), scan
#   checks            the user's own native LEZ (public /0, private /0) is 0 before the claim and after the burn (one
#                     call of the driver runs both): the drop paid both; each reply's fee payer line and the one-time
#                     account both name; the relayer's lines; every zone transaction
# Records in CI_RT_OUT: steps.tsv, user/, lez/ (the operator's steps, the relayer's lines, the gateway's log, every
# zone transaction), miniapp/ (the calls, the replies, samples of the chain service, the relayer and the gateway).
set -uo pipefail
: "${FERRATA_HOME:=$(getent passwd "$(id -un)" | cut -d: -f6)}"   # the real home (env.sh points HOME elsewhere)
REPO="$CI_RT_REPO"
stop_early() { echo "miniapp-gasdrop hook: $*" >&2; exit 1; }
GUEST="${MINIAPP_GASDROP_GUEST:?MINIAPP_GASDROP_GUEST: the ELF of gasdrop_31}"
KEYROOT="${MINIAPP_KEYS:?MINIAPP_KEYS: a fresh directory under $FERRATA_HOME/ferrata-testnet041/keys for the keys of the relayer}"
# MINIAPP_BIN also holds ferrata-gasdrop, the gateway's receipt checker: cli/v040/roundtrip.sh copies a fixed list of
# tools into CI_RT_TOOLS, without it (a first run stopped there: the gateway answered 503, its checker not found).
MB="${MINIAPP_BIN:?MINIAPP_BIN: the directory holding seqnet-chain, bridge-module-call and ferrata-gasdrop (LEZ v0.4.1 builds)}"
[ ! -e "$KEYROOT" ] || stop_early "$KEYROOT exists: name a fresh one"
for f in seqnet-chain bridge-module-call ferrata-gasdrop; do [ -x "$MB/$f" ] || stop_early "$MB lacks $f"; done
"$MB/ferrata-gasdrop" check-job --help > /dev/null 2>&1 || stop_early "$MB/ferrata-gasdrop has no check-job"
[ -z "${RISC0_DEV_MODE:-}" ] || stop_early "RISC0_DEV_MODE is set: this run's proofs are real"
DROP="${MINIAPP_DROP_AMOUNT:-50000000}"
R0VM="$(command -v r0vm)"
"$R0VM" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || stop_early "r0vm ($R0VM) is not 3.1.0"
export CUDA_VISIBLE_DEVICES=""   # CPU proofs only
CI_HOOK="$REPO/scripts/ci/sequencer-roundtrip-hook.sh"
for m in "# ---- fork" "# ---- zone: the programs and the stand-in instance" "# ---- the user's deposit"; do
  grep -q "^$m" "$CI_HOOK" || stop_early "$CI_HOOK has no line '$m'"
done
eval "$(sed -n '1,/^# ---- fork/p' "$CI_HOOK")"
PORT="${MINIAPP_ANVIL_PORT:-18557}"; RPC="http://127.0.0.1:$PORT"
M="$R/miniapp"; mkdir -p "$M" "$R/lez"
PIDS=()
miniapp_finish() {
  local p
  for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done
  for p in "${PIDS[@]}"; do wait "$p" 2>/dev/null; done
  grep '^{' "$W/gasdrop/relayer.out" > "$R/lez/gasdrop-relayer.jsonl" 2>/dev/null || true
  tail -n 40 "$W/gasdrop/relayer.err" > "$R/lez/gasdrop-relayer-stderr-tail.txt" 2>/dev/null || true
  cp "$W/gateway.out" "$R/lez/gateway.log" 2>/dev/null || true
  tail -n 60 "$W/seqnet-chain.out" > "$M/seqnet-chain-stdout-tail.txt" 2>/dev/null || true
  [ -z "${BRIDGE:-}" ] || "$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-final" --bridge-account "$BRIDGE" \
    --attest-account "${ATTEST:-}" > "$R/lez/transactions.tsv" 2> /dev/null || true
  return 0
}
trap 'miniapp_finish; cleanup' EXIT
free_port() { python3 -I -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }

begin "anvil (no fork)"
anvil --port "$PORT" --chain-id "$CHAIN" --block-time 2 --auto-impersonate --gas-limit 100000000 --silent > "$W/anvil.log" 2>&1 & ANVIL=$!
for _ in $(seq 60); do cast chain-id --rpc-url "$RPC" > /dev/null 2>&1 && break; sleep 1; done
[ "$(cast chain-id --rpc-url "$RPC" 2>/dev/null)" = "$CHAIN" ] || { tail -n 20 "$W/anvil.log"; die "anvil did not start (chain id $CHAIN)"; }
for a in "$DEPLOYER" "$RELAYER" "$DEPOSITOR"; do cast rpc anvil_setBalance "$a" 0x56bc75e2d63100000 --rpc-url "$RPC" > /dev/null || die "anvil_setBalance"; done
ok "anvil $(anvil --version | head -n 1 | awk '{print $2}') on port $PORT, chain id $CHAIN, a block every 2 s, no fork"

eval "$(sed -n '/^# ---- zone: the programs and the stand-in instance/,/^# ---- the user.s deposit/p' "$CI_HOOK")"

# ---- the user's private deposit ------------------------------------------------------------------------------------
begin "deposit (private, 0.01 ETH)"
U="$W/user"; mkdir -p "$U"
printf '%s\n' "$PHRASE" > "$U/seed.txt"; printf 'ci-user\n' > "$U/lez.pass"; printf 'ci-depositor\n' > "$U/eth.pass"
chmod 600 "$U/seed.txt" "$U/lez.pass" "$U/eth.pass"
cast wallet import depositor --private-key "$(cast wallet private-key --mnemonic "$ANVIL_MNEMONIC" --mnemonic-index 2)" \
  --keystore-dir "$U/keystore" --unsafe-password ci-depositor > /dev/null || die "the depositor's keystore"
[ "$(cast wallet address --keystore "$U/keystore/depositor" --password ci-depositor)" = "$DEPOSITOR" ] || die "the depositor's keystore is not anvil's account 2"
FE=("$B/ferrata" --seed "$U/seed.txt" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM")
u 01-deposit "${FE[@]}" --sequencer "$SEQ" deposit --denomination 1 --keystore "$U/keystore/depositor" \
  --password-file "$U/eth.pass" --send --yes || die "the deposit"
DEPOSIT_TX="$(grep -o -E 'sent: 0x[0-9a-fA-F]{64}' "$R/user/01-deposit.txt" | tail -n 1 | awk '{print $2}')"
[ -n "$DEPOSIT_TX" ] || die "the deposit printed no transaction (user/01-deposit.txt)"
[ "$(call 'nextLeafIndex()(uint64)')" = 1 ] || die "the vault holds $(call 'nextLeafIndex()(uint64)') deposits, not 1"
ok "0.01 ETH to the user's private /0, Ethereum tx $DEPOSIT_TX; the vault's tree holds 1 leaf"

# ---- the operator: the stand-in committee's record of the deposit's block, Init, Register, ImportRoot n=1 -----------
begin "operator import"
sargs=(); for s in $("$B/crown-driver" capture-slots | jq -r '.slots[].slot'); do sargs+=(--slot "$s"); done
python3 -I "$REPO/lez/crown/capture-anvil.py" --rpc "$RPC" --vault "$VAULT" --from-block "$FROM" "${sargs[@]}" "$W/capture-1" \
  > "$W/capture-1.log" 2>&1 || { tail -n 20 "$W/capture-1.log"; die "the capture of the vault"; }
"$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" --capture "$W/capture-1" --private fake --operator-only yes \
  --session-out "$W/session-b.json" --notes-out "$W/notes.json" > "$R/lez/crown-b-operator.log" 2>&1 \
  || { tail -n 25 "$R/lez/crown-b-operator.log"; die "crown-driver crown-b --operator-only"; }
jq '{blocks, configId, vault, steps: [.steps[] | {step, status, block, tx_hash: (.tx_hash // .tx)}]}' "$W/session-b.json" > "$R/lez/operator-steps.json" 2>/dev/null \
  || cp "$W/session-b.json" "$R/lez/operator-steps.json"
n_applied="$(jq '[.steps[] | select(.status == "applied")] | length' "$W/session-b.json")"
n_steps="$(jq '.steps | length' "$W/session-b.json")"
[ "$n_steps" -ge 3 ] && [ "$n_applied" = "$n_steps" ] || die "the operator's steps: $n_applied of $n_steps applied"
ok "$(jq -r '[.steps[].step] | join(", ")' "$W/session-b.json"): $n_applied of $n_steps applied"

# ---- the network: its gas-drop relayer and its gateway ---------------------------------------------------------------
begin "the network's gas-drop relayer (gasdrop.sh) and gateway"
GD="$W/gasdrop"; mkdir -p "$GD"
export GASDROP_KEYS="$KEYROOT" GASDROP_HOME="$GD" GASDROP_BIN="$B" GASDROP_GUEST="$GUEST" GASDROP_AMOUNT="$DROP" \
  GASDROP_DROP_WAIT=600 GASDROP_POLL=3 FERRATA_SEQUENCER="$SEQ" FERRATA_ETH_RPC="$RPC" FERRATA_VAULT="$VAULT" \
  FERRATA_FROM_BLOCK="$FROM" FERRATA_BRIDGE_ACCOUNT="$BRIDGE"
GDS="$REPO/deploy/testnet041/gasdrop.sh"
bash "$GDS" init > "$R/lez/gasdrop-init.txt" 2>&1 || { cat "$R/lez/gasdrop-init.txt"; die "gasdrop.sh init"; }
RL="$(jq -r .relayer_public_0 "$GD/relayer.json")"; GUEST_ID="$(jq -r .guest "$GD/relayer.json")"
[[ "$RL" =~ ^0x[0-9a-f]{64}$ ]] || die "no relayer account in $GD/relayer.json"
"$B/seqnet-fund" --public-only --sequencer "$SEQ" --seed "$KEYROOT/seed.txt" --lez-wallet "$GD/lez" \
  --lez-password-file "$KEYROOT/lez.pass" --faucet-home "$W/faucet-relayer" --public-amount 1000000000 \
  > "$GD/fund-public.out" 2> "$GD/fund-public.err" || { tail -n 20 "$GD/fund-public.err"; die "the relayer's public /0 not funded"; }
grep '^{' "$GD/fund-public.out" > "$R/lez/gasdrop-fund-public.jsonl"
t0=$(date +%s)
bash "$GDS" fund 400000000 > "$GD/fund-private.out" 2> "$GD/fund-private.err" || { tail -n 20 "$GD/fund-private.err"; die "gasdrop.sh fund"; }
FUND_S=$(( $(date +%s) - t0 ))
grep '^{' "$GD/fund-private.out" > "$R/lez/gasdrop-fund-private.jsonl"
bash "$GDS" run > "$GD/relayer.out" 2> "$GD/relayer.err" & GD_PID=$!; PIDS+=("$GD_PID")
TERMS="$W/terms.json"
printf '{"relayer": "%s", "imageId": "%s", "amount": "%s", "covers": ["claim", "burn"], "chainId": %s, "vault": "%s"}\n' \
  "$RL" "$GUEST_ID" "$DROP" "$CHAIN" "$VAULT" > "$TERMS"
GWP="$(free_port)"
# The gateway as deployed, its JSON-RPC limits raised for one local client (the wallet library's syncs read ranges).
env -u RISC0_DEV_MODE FERRATA_LEZ_TAG=v0.4.1 FERRATA_LEZ_TAG_FILE="$W/no-tag-record" GATEWAY_LISTEN="127.0.0.1:$GWP" \
  GATEWAY_UPSTREAM="$SEQ" FAUCET_STATE="$W/gw-faucet" GATEWAY_MAX_RANGE=100000 GATEWAY_READ_RATE=100000 GATEWAY_READ_BURST=100000 \
  GATEWAY_SEND_RATE=100 GATEWAY_SEND_BURST=100 GATEWAY_SEND_GLOBAL_RATE=100 GATEWAY_SEND_GLOBAL_BURST=100 \
  GATEWAY_BYTES_RATE=1000000000 GATEWAY_BYTES_BURST=1000000000 GATEWAY_BYTES_GLOBAL_RATE=1000000000 \
  GATEWAY_BYTES_GLOBAL_BURST=1000000000 GATEWAY_BYTES_SHARE=1 GATEWAY_MAX_RESPONSE=100000000 GATEWAY_MAX_LIST=100000 \
  GATEWAY_PER_IP_INFLIGHT=32 GATEWAY_SOCKET_TIMEOUT=300 GASDROP_ADMITTED="$W/gasdrop-admitted.sqlite" \
  GASDROP_INFO="$TERMS" GASDROP_INBOX="$GD/inbox" GASDROP_GUEST="$GUEST" GASDROP_CHECK="$MB/ferrata-gasdrop" GASDROP_CHECK_DEV=0 \
  GASDROP_CHECK_TIMEOUT=600 \
  python3 -I "$REPO/deploy/testnet/host/bin/ferrata-gateway" > "$W/gateway.out" 2>&1 & GW_PID=$!; PIDS+=("$GW_PID")
for _ in $(seq 1 40); do curl -fsS -m 2 -o /dev/null "http://127.0.0.1:$GWP/relayer/gas-drop" 2>/dev/null && break; sleep 0.5; done
sleep 3
kill -0 "$GD_PID" 2>/dev/null || { tail -n 20 "$GD/relayer.err"; die "the relayer stopped"; }
curl -fsS -m 5 "http://127.0.0.1:$GWP/relayer/gas-drop" > "$M/terms-served.json" 2>/dev/null
jq -e --arg r "$RL" '.relayer == $r and .accepting' "$M/terms-served.json" > /dev/null \
  || die "the gateway does not publish the relayer: $(head -c 300 "$M/terms-served.json") $(tail -n 3 "$W/gateway.out")"
GSEQ="http://127.0.0.1:$GWP/rpc"
ok "relayer $RL: public /0 funded, private /0 funded in $FUND_S s ($(head -c 160 "$R/lez/gasdrop-fund-private.jsonl" | tr '\n' ' ')); running; the gateway publishes it at http://127.0.0.1:$GWP/relayer/gas-drop ($DROP native LEZ per drop, guest $GUEST_ID)"

# ---- the mini-app: the bridge module's calls through the chain service, no gas-drop setting ----------------------------
begin "the chain service (seqnet-chain, sequencer: the gateway)"
CP="$(free_port)"; RAW="$W/chain-calls.raw.jsonl"; mkdir -p "$W/chain-inbox"
"$MB/seqnet-chain" --listen "127.0.0.1:$CP" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" \
  --from-block "$FROM" --keystore "$U/keystore/depositor" --password-file "$U/eth.pass" --sequencer "$GSEQ" \
  --seed "$U/seed.txt" --lez-wallet "$W/chain-lez-wallet" --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" \
  --bridge-program "$B/ferrata_bridge.bin" --relayer-bin "$B/ferrata-relayer" --relayer "$RELAYER" \
  --relayer-state "$W/chain-relayer" --relayer-inbox "$W/chain-inbox" --mock "$MOCK" --prover "$DEPLOYER" \
  --release-image-id "$REL_ID" --log "$RAW" --proofs real --gas-drop-wait 3600 > "$W/seqnet-chain.out" 2>&1 & CHAIN_PID=$!; PIDS+=("$CHAIN_PID")
up=0; for _ in $(seq 90); do
  curl -fsS -m 2 -d '{"method":"module.info","params":{}}' "http://127.0.0.1:$CP/" > /dev/null 2>&1 && { up=1; break; }
  kill -0 "$CHAIN_PID" 2>/dev/null || break; sleep 1
done
[ "$up" = 1 ] || die "seqnet-chain did not come up: $(tail -n 5 "$W/seqnet-chain.out" | tr '\n' ' ' | cut -c1-300)"
python3 -I "$REPO/bench/perf/proc_sample.py" --pid "chain=$CHAIN_PID" --pid "relayer=$(pgrep -P "$GD_PID" | head -n 1 || echo "$GD_PID")" \
  --pid "gateway=$GW_PID" --out "$M/samples.tsv" --every 5 & SMP=$!; PIDS+=("$SMP")
ok "seqnet-chain on 127.0.0.1:$CP, its sequencer $GSEQ, proofs real"

balances() { # the user's own native LEZ, read by its own wallet from the zone: {"public_0", "private_0"}
  "$B/seqnet-fund" --balances --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$W/balances-wallet" --lez-password-file "$U/lez.pass" \
    2> "$W/balances.err" | grep '^{' | tail -n 1
}
B0="$(balances)"; echo "${B0:-null}" > "$M/user-native-before.json"
[ "$(echo "$B0" | jq -r '.public_0 + "/" + .private_0' 2>/dev/null)" = "0/0" ] || die "the user holds native LEZ before its claim: '${B0:-unread}'"

begin "the mini-app's private claim (gas drop by default)"
RECIPIENT=0x00000000000000000000000000000000000B0B01
cat > "$M/calls.jsonl" <<EOF
{"method": "open", "params": {"chain": "http://127.0.0.1:$CP/"}}
{"method": "scan", "params": {}}
{"method": "gas_drop", "params": {}}
{"method": "gas_drop", "params": {"no_gas_drop": true}}
{"method": "claim", "params": {"leaf_index": 0, "private": true}, "wait": 7000}
{"method": "job", "params": {"id": "\$previous"}}
{"method": "scan", "params": {}}
{"method": "burn", "params": {"account": 0, "amount": "1000000000000000", "recipient": "$RECIPIENT", "private": true}, "wait": 7000}
{"method": "job", "params": {"id": "\$previous"}}
{"method": "scan", "params": {}}
EOF
t0=$(date +%s)
/usr/bin/time -v -o "$M/time-module.txt" "$MB/bridge-module-call" wallet "$M/calls.jsonl" > "$M/replies.jsonl" 2> "$M/module.err"
rc=$?; MODULE_S=$(( $(date +%s) - t0 ))
[ "$rc" = 0 ] || die "the module's calls exited $rc: $(tail -n 5 "$M/module.err" | tr '\n' ' ' | cut -c1-300)"
B2="$(balances)"; echo "${B2:-null}" > "$M/user-native-after.json"
line() { sed -n "${1}p" "$M/replies.jsonl"; }
for i in 1 2 3 4 6 7 9 10; do line "$i" | jq -e '.ok == true' > /dev/null || die "the module's reply $i is not ok: $(line "$i" | cut -c1-400)"; done
line 3 | jq -e --arg r "$RL" '.result.published.relayer == $r' > /dev/null || die "gas_drop did not name the network's relayer: $(line 3 | cut -c1-300)"
case "$(line 3 | jq -r .result.fee_payer)" in
  "fee payer: a fresh one-time private account, credited (sealed) by the network's gas-drop relayer $RL (published at http://127.0.0.1:$GWP/relayer/gas-drop"*"the relayer learns a time, that account and the address you post from, never which deposit"*) ;;
  *) die "gas_drop's fee payer line is not the tool's: $(line 3 | jq -r .result.fee_payer | cut -c1-300)" ;;
esac
line 4 | jq -e '.result.opted_out == true and (.result.fee_payer | startswith("fee payer: your private account that proves"))' > /dev/null \
  || die "gas_drop with no_gas_drop is not the own-account line: $(line 4 | cut -c1-300)"
CLAIM="$(line 6)"; BURN="$(line 9)"
echo "$CLAIM" | jq -e --arg r "$RL" '.result.running == false and .result.result.settled == true and .result.result.private == true
  and .result.result.relayer == $r and (.result.result.gas_drop.one_time | test("^0x[0-9a-f]{64}$"))
  and (.result.result.fee_payer | startswith("fee payer: a fresh one-time private account, credited (sealed) by the network'"'"'s gas-drop relayer " + $r))' > /dev/null \
  || die "the claim did not settle paid by the network's relayer: $(echo "$CLAIM" | cut -c1-600)"
echo "$BURN" | jq -e '.result.running == false and .result.result.settled == true and (.result.result.fee_payer | startswith("fee payer: the one-time account "))
  and (.result.result.gas_drop.one_time | test("^0x[0-9a-f]{64}$"))' > /dev/null \
  || die "the burn did not settle paid from the drop's remainder: $(echo "$BURN" | cut -c1-600)"
[ "$(echo "$CLAIM" | jq -r .result.result.gas_drop.one_time)" = "$(echo "$BURN" | jq -r .result.result.gas_drop.one_time)" ] \
  || die "the burn's one-time account is not the claim's drop"
[ "$(echo "$B2" | jq -r '.public_0 + "/" + .private_0' 2>/dev/null)" = "0/0" ] || die "the user's own native LEZ after the claim and burn: '${B2:-unread}'"
grep -q '"event":"gas-drop-sent"\|"event": "gas-drop-sent"\|gas-drop' "$W/gasdrop/relayer.out" || die "the relayer's lines name no gas drop"
ok "claim $(echo "$CLAIM" | jq -r .result.result.tx_hash) and burn $(echo "$BURN" | jq -r .result.result.tx_hash) settled with real proofs in $MODULE_S s; fee payers: the drop's one-time account $(echo "$CLAIM" | jq -r .result.result.gas_drop.one_time); the user's own native LEZ 0/0 before and after"
printf '{"deposit_tx": "%s", "relayer": "%s", "gateway": "http://127.0.0.1:%s", "drop_amount": "%s", "guest": "%s", "fund_private_s": %s, "module_s": %s}\n' \
  "$DEPOSIT_TX" "$RL" "$GWP" "$DROP" "$GUEST_ID" "$FUND_S" "$MODULE_S" > "$M/facts.json"
