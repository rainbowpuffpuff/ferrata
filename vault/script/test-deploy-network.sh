#!/usr/bin/env bash
# C-5: no public RPC except Sepolia reaches the Sepolia proxy. This test never opens a network connection:
# cast and python3 (the proxy launcher) are stand-ins under the test's own directory.
set -euo pipefail
VAULT="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(cd "$VAULT/.." && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/test-deploy-network.XXXXXX")"
trap 'rm -rf "$W"' EXIT
mkdir -p "$W/bin"
# shellcheck source=../../scripts/pubnet.sh
. "$ROOT/scripts/pubnet.sh"

for pair in \
  '11155111 https://sepolia.example.invalid sepolia' \
  '11155111 http://127.0.0.1:8545 sepolia' \
  '17000 http://127.0.0.1:8545 local' \
  '17000 http://127.0.0.1 local' \
  '560048 http://localhost:8545 local' \
  '560048 http://localhost:8545/x local' \
  '31337 http://[::1]:8545 local'; do
  read -r chain rpc want <<<"$pair"
  got="$(pubnet_deployment_network "$chain" "$rpc")"
  [ "$got" = "$want" ] || { echo "FAIL chain $chain at $rpc: $got, not $want" >&2; exit 1; }
done
for chain in 17000 560048 1234; do
  if pubnet_deployment_network "$chain" 'https://other.example.invalid' >"$W/refusal.out" 2>"$W/refusal.err"; then
    echo "FAIL public chain $chain was not refused" >&2
    exit 1
  fi
  grep -q 'refusing to use Sepolia.*public proxy' "$W/refusal.err"
done

for rpc in \
  'https://evil.example/?a=http://localhost:1' \
  'http://user@127.0.0.1:8545' \
  'ftp://127.0.0.1' \
  'http://127.0.0.1.example.com'; do
  if pubnet_deployment_network 17000 "$rpc" >"$W/refusal.out" 2>"$W/refusal.err"; then
    echo "FAIL non-loopback host $rpc was accepted" >&2
    exit 1
  fi
  grep -q 'refusing to use Sepolia.*public proxy' "$W/refusal.err"
done

cat >"$W/bin/cast" <<'SH'
#!/bin/sh
[ "${1:-}" = chain-id ] || { echo "unexpected cast $*" >&2; exit 99; }
printf '%s\n' "$TEST_CHAIN"
SH
cat >"$W/bin/python3" <<'SH'
#!/bin/sh
printf '%s\n' "$*" >>"$TEST_PROXY_CALLS"
while [ "$#" -gt 0 ]; do
  if [ "$1" = --port-file ]; then shift; printf '1\n' >"$1"; fi
  shift
done
SH
chmod +x "$W/bin/cast" "$W/bin/python3"

run_deploy() {
  local chain="$1" rpc="$2" out="$3"
  TEST_CHAIN="$chain" TEST_PROXY_CALLS="$W/proxy-calls" \
  env -i PATH="$W/bin:/usr/bin:/bin" HOME="$W" TMPDIR="$W" TEST_CHAIN="$chain" TEST_PROXY_CALLS="$W/proxy-calls" \
    FERRATA_MODE=B ETH_FROM=0x0000000000000000000000000000000000000001 FERRATA_RPC_URL="$rpc" \
    FERRATA_OUT="$W/deployment.json" FERRATA_LOG_DIR="$W/logs" \
    bash "$VAULT/script/deploy.sh" >"$out.out" 2>"$out.err" && return 0 || return $?
}

# A stand-in proxy answers startup and the script stops at its deliberately absent keystore. Its recorded arguments
# demonstrate the network that deploy.sh actually selected.
: >"$W/proxy-calls"
if run_deploy 11155111 'https://sepolia.example.invalid' "$W/sepolia"; then
  echo 'FAIL the Sepolia harness unexpectedly completed deployment' >&2
  exit 1
fi
grep -q -- '--network sepolia' "$W/proxy-calls"

# Hoodi must fail before any proxy starts. With the old unconditional routing this recorded a Sepolia proxy instead.
: >"$W/proxy-calls"
if run_deploy 560048 'https://hoodi.example.invalid' "$W/hoodi"; then
  echo 'FAIL Hoodi deployment was not refused' >&2
  exit 1
fi
grep -q 'chain id 560048 is not Sepolia (11155111)' "$W/hoodi.err"
[ ! -s "$W/proxy-calls" ] || { echo 'FAIL Hoodi started a proxy' >&2; cat "$W/proxy-calls" >&2; exit 1; }

# Holesky takes the same guard, not a silently different branch.
: >"$W/proxy-calls"
if run_deploy 17000 'https://holesky.example.invalid' "$W/holesky"; then
  echo 'FAIL Holesky deployment was not refused' >&2
  exit 1
fi
grep -q 'chain id 17000 is not Sepolia (11155111)' "$W/holesky.err"
[ ! -s "$W/proxy-calls" ] || { echo 'FAIL Holesky started a proxy' >&2; exit 1; }

echo 'PASS: Sepolia uses the Sepolia proxy; local chains stay loopback-only; Hoodi, Holesky and unknown public chains are refused before proxy startup'
