#!/usr/bin/env bash
# deploy-anvil.sh PORT PARAMS NAME: FerrataVaultV040 in mode A on MY anvil fork of Sepolia (chain id 11155111),
# the deployer impersonated (no key anywhere), one forge run per step as vault/script/deploy.sh does, but WITHOUT its
# network proxy: deploy.sh would route chain 11155111 through Sepolia's public endpoints; here forge talks to the
# loopback anvil only. The wait is the derived one, FERRATA_DELTA=39660 (11 h 01 min).
# Writes the record to vault/deployments/NAME.json (forge's fs_permissions) and copies it and the logs to
# $W/out/returnrun/rehearse/anvil/NAME/. Sends nothing outside 127.0.0.1.
set -euo pipefail
PORT=${1:?PORT}; PARAMS=${2:?PARAMS}; NAME=${3:?NAME}
RPC=http://127.0.0.1:$PORT
WT=$V/wt-testnet041-rulea; OUT=$W/out/returnrun/rehearse/anvil/$NAME
FB=$FW/home/.foundry/bin
mkdir -p "$OUT"; cd "$WT/vault"
. $V/env.sh   # HOME (solc under its .svm), PATH; this script only
export PATH="$FB:$PATH" FOUNDRY_DISABLE_NIGHTLY_WARNING=1 TMPDIR=$W/tmp/returnrun RAYON_NUM_THREADS=4 CARGO_BUILD_JOBS=4
[ "$(cast chain-id --rpc-url "$RPC")" = 11155111 ] || { echo "not my Sepolia fork" >&2; exit 1; }
DEPLOYER=${DEPLOYER:-0xa43F4fcc9B835977fFE2Df88B0c143366b3b46eC}   # default: sepolia2's deployer (impersonated; its key unused)
cp "$PARAMS" "script/params/$NAME.json"
export FERRATA_MODE=A FERRATA_PARAMS="script/params/$NAME.json" FERRATA_VAULT_CONTRACT=FerrataVaultV040 \
  FERRATA_DELTA=39660 FERRATA_EXPECT_VAULT=${EXPECT_VAULT:-0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112} \
  FERRATA_FREEZE_AUTHORITY=0x8751ca0f8CF3168E3e2D56Af3F16a412a4A8Ed23 \
  FERRATA_WATCHERS=0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916,0xD43A5241E754C7D792418895f732e436a929Fc90 \
  FERRATA_FEE_RECIPIENT=0x727d18759b2F120e228275D00a9690450E896cfD FERRATA_GAS_RULE=eip8037 \
  FERRATA_OUT="deployments/$NAME.json" FERRATA_GAS_MARGIN_PCT=125
cast rpc anvil_setBalance "$DEPLOYER" 0x56BC75E2D63100000 --rpc-url "$RPC" > /dev/null   # 100 ETH on the fork
last=""
for run in $(seq 1 12); do
  log="$OUT/deploy-$run.log"
  env -u ETH_FROM nice -n 5 forge script script/DeployVault.s.sol:DeployVault --rpc-url "$RPC" --sender "$DEPLOYER" \
    --unlocked --broadcast --skip-simulation --slow --gas-estimate-multiplier 125 -vv > "$log" 2>&1 || { echo "run $run failed: $log" >&2; tail -n 20 "$log" >&2; exit 1; }
  step="$({ grep -o 'FERRATA_STEP [A-Za-z0-9]*' "$log" || true; } | tail -n 1 | cut -d' ' -f2)"
  grep -h -o -E 'FERRATA_(GAS|CREATED) .*' "$log" || true
  if grep -q FERRATA_COMPLETE "$log"; then cp "deployments/$NAME.json" "$OUT/record.json"; echo "complete: $OUT/record.json"; exit 0; fi
  [ -n "$step" ] && [ "$step" != "$last" ] || { echo "no progress at step '$step' ($log)" >&2; exit 1; }
  last="$step"
done
echo "not complete after 12 runs" >&2; exit 1
