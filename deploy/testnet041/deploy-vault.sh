#!/usr/bin/env bash
# The RFP-022 run's Sepolia vault on the public LEZ testnet: FerrataVaultV040 under rule (A), deployed by
# vault/script/deploy.sh (one transaction per forge run) from the run's own deployer key, with the one params file
# deploy/testnet041/make-params.py writes.
#
#   deploy-vault.sh fork    RPC PARAMS OUT    a rehearsal on a local anvil fork of Sepolia started with --chain-id 31337:
#                                             loopback only, never chain 11155111, so no signature it makes is valid on
#                                             Sepolia; the deployer is funded on the fork (anvil_setBalance)
#   deploy-vault.sh sepolia RPC PARAMS OUT    the deployment itself: needs FERRATA_SEPOLIA_SEND=yes; refused while the
#                                             params hold a placeholder, or when the deployer's nonce is not the one the
#                                             vault's address was computed from
#
# The key: keys/sepolia/deployer and keys/sepolia/deployer.pass under FERRATA_KEYS_DIR (default
# ~/ferrata-testnet041/keys), given to forge as ETH_KEYSTORE and ETH_PASSWORD (paths; forge reads them itself).
# Roles from the params' _vault and the run's inputs (deploy/testnet041/inputs.json): freeze authority, two watchers.
# Windows: deploy.sh's testnet defaults (rule (A)'s deltaFloor 3 h 01 min, revoke window 1 day, max freeze 30 days,
# min release delay 0, release delay 120 s); FERRATA_DELTA overrides deltaFloor. Gas: eip8037's rule, margin 125 %.
# FERRATA_INPUTS names other inputs than deploy/testnet041/inputs.json, FERRATA_DEPLOYMENT the record's name (default
# testnet041-A). Inputs with sepolia.groth16Verifier use that deployed verifier (RISC Zero's own 3.2.0): 7 transactions,
# not 8, and the vault is the deployer's third, not its fourth.
# OUT receives deploy.txt (deploy.sh's output), the record, the network journal and summary.json (addresses, gas).
set -euo pipefail
: "${FERRATA_HOME:=$(getent passwd "$(id -un)" | cut -d: -f6)}"   # the real home (env.sh points HOME elsewhere)
here="$(cd "$(dirname "$0")" && pwd)"; root="$(cd "$here/../.." && pwd)"
[ $# = 4 ] || { echo "usage: deploy-vault.sh fork|sepolia RPC PARAMS OUT" >&2; exit 2; }
what=$1; rpc=$2; params="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"; mkdir -p "$4"; out="$(cd "$4" && pwd)"
keys="${FERRATA_KEYS_DIR:-$FERRATA_HOME/ferrata-testnet041/keys}/sepolia"
inputs="${FERRATA_INPUTS:-$here/inputs.json}"; deployment="${FERRATA_DEPLOYMENT:-testnet041-A}"
for t in cast forge jq python3; do command -v "$t" > /dev/null || { echo "no $t on PATH" >&2; exit 1; }; done
[ -f "$keys/deployer" ] && [ -f "$keys/deployer.pass" ] || { echo "no deployer key under $keys" >&2; exit 1; }
deployer="$(jq -r .sepolia.deployer "$inputs")"
vault="$(jq -r ._vault.address "$params")"
n_vault="$(jq -r ._vault.nonce "$params")"
first="$(jq -r '._vault.firstNonce // (._vault.nonce - 3)' "$params")"
g16="$(jq -r '._vault.groth16Verifier // empty' "$params")"; sends=$((n_vault - first + 5))
[ "$(jq -r ._vault.deployer "$params")" = "$deployer" ] || { echo "the params are of another deployer" >&2; exit 1; }
host="$(python3 -I -c 'import sys, urllib.parse; print(urllib.parse.urlsplit(sys.argv[1]).hostname or "")' "$rpc")"
chain="$(cast chain-id --rpc-url "$rpc")"
case "$what" in
  fork)
    case "$host" in 127.0.0.1|localhost|::1) ;; *) echo "fork: $rpc is not a loopback address" >&2; exit 1 ;; esac
    [ "$chain" != 11155111 ] || { echo "fork: chain id 11155111: start anvil with --chain-id 31337, so no signature is valid on Sepolia" >&2; exit 1; }
    cast rpc --rpc-url "$rpc" anvil_setBalance "$deployer" 0xde0b6b3a7640000 > /dev/null   # 1 ETH, on the fork only
    export PUBNET_LAG=0
    name=$deployment-fork ;;
  sepolia)
    [ "${FERRATA_SEPOLIA_SEND:-}" = yes ] || { echo "sepolia: sends $sends transactions to Sepolia; set FERRATA_SEPOLIA_SEND=yes" >&2; exit 1; }
    [ "$chain" = 11155111 ] || { echo "sepolia: $rpc answers chain id $chain" >&2; exit 1; }
    n="$(jq '._placeholders | length' "$params")"
    [ "$n" = 0 ] || { echo "sepolia: the params hold $n placeholder(s): $(jq -c '[._placeholders[].what]' "$params")" >&2; exit 1; }
    name=$deployment ;;
  *) echo "usage: deploy-vault.sh fork|sepolia RPC PARAMS OUT" >&2; exit 2 ;;
esac
nonce="$(cast nonce "$deployer" --rpc-url "$rpc")"
[ "$nonce" = "$first" ] || { echo "the deployer's nonce is $nonce: the vault would not land at $vault (nonce $n_vault)" >&2; exit 1; }
[ ! -e "$root/vault/deployments/$name.json" ] || { echo "vault/deployments/$name.json exists: a deployment starts from no record" >&2; exit 1; }
cp "$params" "$root/vault/deployments/$name.params.json"
unset PUBNET_URL PUBNET_SEPOLIA_RPC PUBNET_DIR ETH_KEYSTORE_ACCOUNT
t0=$(date +%s); rc=0
env FERRATA_MODE=A FERRATA_VAULT_CONTRACT=FerrataVaultV040 FERRATA_PARAMS="deployments/$name.params.json" \
    FERRATA_RPC_URL="$rpc" ETH_FROM="$deployer" ETH_KEYSTORE="$keys/deployer" ETH_PASSWORD="$keys/deployer.pass" \
    FERRATA_FREEZE_AUTHORITY="$(jq -r .sepolia.freezeAuthority "$inputs")" \
    FERRATA_WATCHERS="$(jq -r '.sepolia.watchers | join(",")' "$inputs")" \
    ${g16:+FERRATA_GROTH16_VERIFIER="$g16"} \
    FERRATA_EXPECT_VAULT="$vault" FERRATA_GAS_RULE=eip8037 FERRATA_GAS_MARGIN_PCT=125 \
    FERRATA_OUT="deployments/$name.json" FERRATA_LOG_DIR="$out/deploy-logs" \
    bash "$root/vault/script/deploy.sh" > "$out/deploy.txt" 2>&1 || rc=$?
cp "$root/vault/deployments/$name.json" "$out/record.json" 2>/dev/null || true
python3 -I - "$out/deploy.txt" "$out/summary.json" "$what" "$chain" "$(( $(date +%s) - t0 ))" "$rc" <<'EOF'
import json, re, sys
log = open(sys.argv[1]).read()
steps = [{"step": m[0], "hash": m[1], "gasLimit": int(m[2]), "gasUsed": int(m[3])}
         for m in re.findall(r"FERRATA_SENT (\S+) (0x[0-9a-f]{64}) gas limit (\d+), used (\d+)", log)]
created = dict(re.findall(r"FERRATA_CREATED (\S+) (0x[0-9a-fA-F]{40})", log))
json.dump({"target": sys.argv[3], "chainId": int(sys.argv[4]), "seconds": int(sys.argv[5]), "exit": int(sys.argv[6]),
           "steps": steps, "gasUsedTotal": sum(s["gasUsed"] for s in steps),
           "gasLimitTotal": sum(s["gasLimit"] for s in steps), "created": created},
          open(sys.argv[2], "w"), indent=2)
EOF
tail -n 3 "$out/deploy.txt"
exit "$rc"
