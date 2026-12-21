#!/usr/bin/env bash
# The public run's inbound leg rehearsed on a LEZ v0.4.1 standalone sequencer that verifies every proof: the round
# trip's hook (FERRATA_CI_RT_HOOK) when deploy/testnet041/rehearse-inbound.sh runs cli/v040/roundtrip.sh. The fork of
# Sepolia, the zone (the programs, the stand-in light-client instance) and the vault are
# scripts/ci/sequencer-roundtrip-hook.sh's own steps (its lines up to the user's deposit, run here unchanged), and so is
# the operator's import. Then the public run's user steps (deploy/testnet041/RUN-ORDER.md), with its own gas-drop
# relayer (deploy/testnet041/gasdrop.sh):
#   deposit            0.01 ETH (denomination 1) to the user's private account /0
#   operator import    the CI hook's: crown-driver crown-b --operator-only (Init, Register ETH, ImportRoot n=1)
#   gas-drop relayer   gasdrop.sh init (fresh keys under REHEARSE_KEYS), its public /0 paid by this local network's
#                      faucet (seqnet-fund --public-only; on the public testnet: ferrata-day1 transfer --to-pk), gasdrop.sh
#                      fund (its private /0, the drop account), gasdrop.sh run in the background
#   claim              private, --no-delay; its LEZ fee from the relayer's sealed credit to a one-time account (the user
#                      holds no native LEZ of its own throughout)
#   claim again        refused, the holding unchanged
#   transfer           ferrata transfer: 0.001 ETH from the private /0 to a recipient's public holding, its fee from what
#                      the drop left
#   burn (private)     0.001 ETH to a fresh Ethereum address, its fee from what the drop left
#   burn (public)      the recipient burns the 0.001 ETH it received, in public, its fee from its own public /0
# Proofs: real throughout (RISC0_DEV_MODE unset; the sequencer verifies; r0vm 3.1.0 on PATH). Records in
# CI_RT_OUT: steps.tsv, user/ and recipient/ (each command and what it printed), lez/ (the operator's steps, the
# relayer's lines, every zone transaction), rehearsal.json.
set -uo pipefail
: "${FERRATA_HOME:=$(getent passwd "$(id -un)" | cut -d: -f6)}"   # the real home (env.sh points HOME elsewhere)
REPO="$CI_RT_REPO"
stop_early() { echo "rehearse-inbound hook: $*" >&2; exit 1; }
GUEST="${REHEARSE_GASDROP_GUEST:?REHEARSE_GASDROP_GUEST: the ELF of gasdrop_31}"
KEYROOT="${REHEARSE_KEYS:?REHEARSE_KEYS: a fresh directory under $FERRATA_HOME/ferrata-testnet041/keys for the keys of the relayer}"
[ ! -e "$KEYROOT" ] || stop_early "$KEYROOT exists: name a fresh one"
DROP="${REHEARSE_DROP_AMOUNT:-50000000}"
R0VM="${RISC0_SERVER_PATH:-$(command -v r0vm)}"
"$R0VM" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || stop_early "r0vm ($R0VM) is not 3.1.0"
CI_HOOK="$REPO/scripts/ci/sequencer-roundtrip-hook.sh"
MARK="# ---- the user's deposit"
grep -q "^$MARK" "$CI_HOOK" || stop_early "$CI_HOOK has no line '$MARK'"
# The CI hook's fork, zone and vault steps (with its helpers, its records and its EXIT trap: anvil stopped after).
eval "$(sed -n "1,/^$MARK/p" "$CI_HOOK")"
GD_PID=""
rehearse_finish() {
  if [ -n "$GD_PID" ]; then kill "$GD_PID" 2>/dev/null; wait "$GD_PID" 2>/dev/null; fi
  grep '^{' "$W/gasdrop/relayer.out" > "$R/lez/gasdrop-relayer.jsonl" 2>/dev/null || true
  tail -n 40 "$W/gasdrop/relayer.err" > "$R/lez/gasdrop-relayer-stderr-tail.txt" 2>/dev/null || true
  "$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-final" --bridge-account "$BRIDGE" --attest-account "$ATTEST" \
    > "$R/lez/transactions.tsv" 2> /dev/null || true
  return 0
}
trap 'rehearse_finish; cleanup' EXIT
TIMES="$R/proof-times.tsv"; : > "$TIMES"
# timed NAME CMD...: u NAME CMD..., its wall time in proof-times.tsv
timed() { local n="$1" t0 rc; t0=$(date +%s); u "$@"; rc=$?; printf '%s\t%s\t%s\n' "$n" "$(( $(date +%s) - t0 ))" "$rc" >> "$TIMES"; return $rc; }

# ---- the user's private deposit ------------------------------------------------------------------------------------
begin "deposit (private, 0.01 ETH)"
U="$W/user"; mkdir -p "$U"
printf '%s\n' "$PHRASE" > "$U/seed.txt"; printf 'ci-user\n' > "$U/lez.pass"; printf 'ci-depositor\n' > "$U/eth.pass"
chmod 600 "$U/seed.txt" "$U/lez.pass" "$U/eth.pass"
cast wallet import depositor --private-key "$(cast wallet private-key --mnemonic "$ANVIL_MNEMONIC" --mnemonic-index 2)" \
  --keystore-dir "$U/keystore" --unsafe-password ci-depositor > /dev/null || die "the depositor's keystore"
[ "$(cast wallet address --keystore "$U/keystore/depositor" --password ci-depositor)" = "$DEPOSITOR" ] || die "the depositor's keystore is not anvil's account 2"
FE=("$B/ferrata" --seed "$U/seed.txt" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM")
F=("${FE[@]}" --sequencer "$SEQ" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE")
u 01-keys "${FE[@]}" keys --accounts 2 || die "keys"
u 02-deposit-dry-run "${FE[@]}" --sequencer "$SEQ" deposit --denomination 1 --from "$DEPOSITOR" || die "the deposit's dry run"
u 03-deposit "${FE[@]}" --sequencer "$SEQ" deposit --denomination 1 --keystore "$U/keystore/depositor" \
  --password-file "$U/eth.pass" --send --yes || die "the deposit"
DEPOSIT_TX="$(grep -o -E 'sent: 0x[0-9a-fA-F]{64}' "$R/user/03-deposit.txt" | tail -n 1 | awk '{print $2}')"
[ -n "$DEPOSIT_TX" ] || die "the deposit printed no transaction (user/03-deposit.txt)"
[ "$(call 'nextLeafIndex()(uint64)')" = 1 ] || die "the vault holds $(call 'nextLeafIndex()(uint64)') deposits, not 1"
ok "0.01 ETH to the user's private /0, Ethereum tx $DEPOSIT_TX; the vault's tree holds 1 leaf"

# ---- the operator's import: the CI hook's step, unchanged ----------------------------------------------------------
eval "$(sed -n "/^# ---- the operator's import/,/^# ---- fees, then the claim/p" "$CI_HOOK" | sed '$d')"

# ---- the run's own gas-drop relayer --------------------------------------------------------------------------------
begin "gas-drop relayer (gasdrop.sh)"
GD="$W/gasdrop"; mkdir -p "$GD"
export GASDROP_KEYS="$KEYROOT" GASDROP_HOME="$GD" GASDROP_BIN="$B" GASDROP_GUEST="$GUEST" GASDROP_AMOUNT="$DROP" \
  GASDROP_DROP_WAIT=180 GASDROP_POLL=3 FERRATA_SEQUENCER="$SEQ" FERRATA_ETH_RPC="$RPC" FERRATA_VAULT="$VAULT" \
  FERRATA_FROM_BLOCK="$FROM" FERRATA_BRIDGE_ACCOUNT="$BRIDGE"
GDS="$REPO/deploy/testnet041/gasdrop.sh"
bash "$GDS" init > "$R/lez/gasdrop-init.txt" 2>&1 || { cat "$R/lez/gasdrop-init.txt"; die "gasdrop.sh init"; }
RL="$(jq -r .relayer_public_0 "$GD/relayer.json")"
[[ "$RL" =~ ^0x[0-9a-f]{64}$ ]] || die "no relayer account in $GD/relayer.json"
# Its public /0 paid by this network's faucet (LEZ's published local key); on the public testnet, ferrata-day1 transfer.
"$B/seqnet-fund" --public-only --sequencer "$SEQ" --seed "$KEYROOT/seed.txt" --lez-wallet "$GD/lez" \
  --lez-password-file "$KEYROOT/lez.pass" --faucet-home "$W/faucet-relayer" --public-amount 1000000000 \
  > "$GD/fund-public.out" 2> "$GD/fund-public.err" || { tail -n 20 "$GD/fund-public.err"; die "the relayer's public /0 not funded"; }
grep '^{' "$GD/fund-public.out" > "$R/lez/gasdrop-fund-public.jsonl"
t0=$(date +%s)
bash "$GDS" fund 400000000 > "$GD/fund-private.out" 2> "$GD/fund-private.err" || { tail -n 20 "$GD/fund-private.err"; die "gasdrop.sh fund"; }
printf 'relayer fund (private transfer)\t%s\t0\n' "$(( $(date +%s) - t0 ))" >> "$TIMES"
grep '^{' "$GD/fund-private.out" > "$R/lez/gasdrop-fund-private.jsonl"
bash "$GDS" run > "$GD/relayer.out" 2> "$GD/relayer.err" &
GD_PID=$!
sleep 5
kill -0 "$GD_PID" 2>/dev/null || { tail -n 20 "$GD/relayer.err"; die "the relayer stopped"; }
UFS="$(bash "$GDS" user-flags)" || die "gasdrop.sh user-flags"
read -r -a UF <<< "$UFS"
ok "relayer $RL (keys under $KEYROOT): public /0 funded, then its private /0 ($(head -c 200 "$R/lez/gasdrop-fund-private.jsonl" | tr '\n' ' ')); running (pid $GD_PID), $DROP native LEZ per drop; the user passes: $UFS"

# ---- the claim: private, --no-delay, paid by the gas drop -----------------------------------------------------------
begin "claim (private, --no-delay, gas drop)"
balances() {
  "$B/seqnet-fund" --balances --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" \
    2> "$W/balances.err" | grep '^{' | tail -n 1
}
B0="$(balances)"
[ "$(echo "$B0" | jq -r '.public_0 + "/" + .private_0' 2>/dev/null)" = "0/0" ] || die "the user holds native LEZ before its claim: '${B0:-unread}'"
C=(claim --bridge-program "$B/ferrata_bridge.bin" --no-delay "${UF[@]}")
u 04-scan "${F[@]}" scan || die "scan"
u 05-claim-dry-run "${F[@]}" "${C[@]}" || die "the claim's dry run"
grep -q "^fee payer: " "$R/user/05-claim-dry-run.txt" || die "the claim's dry run names no fee payer"
timed 06-claim "${F[@]}" "${C[@]}" --send --yes || { tail -n 20 "$GD/relayer.err"; die "the claim"; }
CLAIM_TX="$(wait_tx "$R/user/06-claim.txt")" || die "the claim was not applied"
HOLD_CLAIM="$(holding private 07-recover)" || die "the holding after the claim could not be read"
[ "$HOLD_CLAIM" = "$(python3 -I -c 'print(10**16)')" ] || die "the user's private /0 holds $HOLD_CLAIM after the claim, not 0.01 ETH"
B1="$(balances)"
[ "$(echo "$B1" | jq -r '.public_0 + "/" + .private_0' 2>/dev/null)" = "0/0" ] || die "the user's own native LEZ after the claim: '${B1:-unread}'"
ok "LEZ tx $CLAIM_TX applied; the user's private /0 holds 0.01 ETH; its own native LEZ still 0/0: the drop paid"

begin "claim again refused"
if u 08-claim-again "${F[@]}" claim --bridge-program "$B/ferrata_bridge.bin" --no-delay --leaf 0 "${UF[@]}" --send --yes; then
  die "a second claim of leaf 0 was not refused"
fi
grep -q -i -E 'claimed|nullifier|spent' "$R/user/08-claim-again.txt" || die "the second claim failed for another reason (user/08-claim-again.txt)"
ok "refused: $(grep -i -m1 -E 'claimed|nullifier|spent' "$R/user/08-claim-again.txt" | cut -c1-160)"

# ---- the private transfer to a recipient's public holding ----------------------------------------------------------
begin "transfer (private, 0.001 ETH to a public holding)"
RC="$W/recipient"; mkdir -p "$RC" "$R/recipient"
printf '%s\n' "legal winner thank year wave sausage worth useful legal winner thank yellow" > "$RC/seed.txt"   # BIP-39 test vector
printf 'ci-recipient\n' > "$RC/lez.pass"; chmod 600 "$RC/seed.txt" "$RC/lez.pass"
FR=("$B/ferrata" --seed "$RC/seed.txt" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM" \
    --sequencer "$SEQ" --lez-wallet "$RC/lez-wallet" --lez-password-file "$RC/lez.pass" --bridge-account "$BRIDGE")
RPUB0="$("$B/ferrata" --seed "$RC/seed.txt" keys --accounts 1 2>/dev/null | awk 'f == 0 && /public accounts/ {getline; print $2; f = 1}')"
[[ "$RPUB0" =~ ^0x[0-9a-f]{64}$ ]] || die "the recipient's public /0 could not be read"
T=(transfer --amount 0.001 --to "$RPUB0" --bridge-program "$B/ferrata_bridge.bin")
u 09-transfer-dry-run "${F[@]}" "${T[@]}" || die "the transfer's dry run"
grep -q "^fee payer: the one-time account" "$R/user/09-transfer-dry-run.txt" || die "the transfer's fee payer is not the drop's one-time account"
timed 10-transfer "${F[@]}" "${T[@]}" --send --yes || die "the transfer"
TRANSFER_TX="$(wait_tx "$R/user/10-transfer.txt")" || die "the transfer was not applied"
HOLD_T="$(holding private 11-recover)" || die "the holding after the transfer could not be read"
[ "$HOLD_T" = "$(python3 -I -c 'print(9 * 10**15)')" ] || die "the user's private /0 holds $HOLD_T after the transfer, not 0.009 ETH"
holding_rc() {
  { echo "\$ recover (recipient)"; "${FR[@]}" --json recover; } > "$R/recipient/$2.txt" 2>&1 || die "the recipient's recover"
  json_of "$R/recipient/$2.txt" | jq -r --arg k "$1" '[.result.holdings[] | select(.kind == $k and .account == 0) | .amount][0] // "0"'
}
HOLD_R="$(holding_rc public 01-recover)" || die "the recipient's holding could not be read"
[ "$HOLD_R" = "$(python3 -I -c 'print(10**15)')" ] || die "the recipient's public /0 holds $HOLD_R, not 0.001 ETH"
ok "LEZ tx $TRANSFER_TX applied: the user's private /0 holds 0.009 ETH, the recipient's public /0 ($RPUB0) 0.001 ETH; fee from the drop"

# ---- the burns -----------------------------------------------------------------------------------------------------
begin "burn (private, 0.001 ETH)"
BR=(burn --amount 0.001 --recipient "$FRESH" --bridge-program "$B/ferrata_bridge.bin")
u 12-burn-dry-run "${F[@]}" "${BR[@]}" || die "the burn's dry run"
grep -q "^fee payer: the one-time account" "$R/user/12-burn-dry-run.txt" || die "the burn's fee payer is not the drop's one-time account"
timed 13-burn "${F[@]}" "${BR[@]}" --send --yes || die "the private burn"
BURN_TX="$(wait_tx "$R/user/13-burn.txt")" || die "the private burn was not applied"
HOLD_B="$(holding private 14-recover)" || die "the holding after the burn could not be read"
[ "$HOLD_B" = "$(python3 -I -c 'print(8 * 10**15)')" ] || die "the user's private /0 holds $HOLD_B after the burn, not 0.008 ETH"
B2="$(balances)"
ok "LEZ tx $BURN_TX applied: 0.001 ETH burnt to $FRESH; the user's private /0 holds 0.008 ETH; its own native LEZ: $(echo "$B2" | jq -r '.public_0 + "/" + .private_0')"

begin "burn (public, by the recipient)"
"$B/seqnet-fund" --public-only --sequencer "$SEQ" --seed "$RC/seed.txt" --lez-wallet "$RC/lez-wallet" \
  --lez-password-file "$RC/lez.pass" --faucet-home "$W/faucet-recipient" --public-amount 100000000 \
  > "$RC/fund.out" 2> "$RC/fund.err" || { tail -n 20 "$RC/fund.err"; die "the recipient's public /0 not funded"; }
FRESH2="$(cast wallet new --json | jq -r '.[0].address')"
BP=(burn --from public --i-accept-public-account --account 0 --amount 0.001 --recipient "$FRESH2" --payer "$RPUB0")
{ echo "\$ burn --from public (recipient)"; "${FR[@]}" "${BP[@]}" --send --yes; } > "$R/recipient/02-burn.txt" 2>&1 || die "the public burn"
PBURN_TX="$(wait_tx "$R/recipient/02-burn.txt")" || die "the public burn was not applied"
HOLD_R2="$(holding_rc public 03-recover)" || die "the recipient's holding after its burn could not be read"
[ "$HOLD_R2" = 0 ] || die "the recipient's public /0 holds $HOLD_R2 after burning all of it"
ok "LEZ tx $PBURN_TX applied: the recipient burnt its 0.001 ETH in public to $FRESH2; its holding is 0"

jq -n --arg dep "$DEPOSIT_TX" --arg claim "$CLAIM_TX" --arg transfer "$TRANSFER_TX" --arg burn "$BURN_TX" --arg pburn "$PBURN_TX" \
  --arg relayer "$RL" --arg drop "$DROP" --arg vault "$VAULT" --arg bridge "$BRIDGE" --arg rcpt "$RPUB0" \
  '{deposit: $dep, claim: $claim, transfer: $transfer, burn_private: $burn, burn_public: $pburn, relayer: $relayer,
    drop_amount: $drop, vault: $vault, bridge: $bridge, recipient_public_0: $rcpt}' > "$R/rehearsal.json"
say "rehearsal: every step ok"
