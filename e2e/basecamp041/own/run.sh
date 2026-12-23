#!/usr/bin/env bash
# The network-session run (RFP-022 Usability #1, #2; ADR 0079): cli/v040/ci-roundtrip.sh with own/hook.sh: LEZ v0.4.1's
# standalone sequencer, an anvil fork of Sepolia, the vault, then the mini-app in Logos Basecamp with Logos modules only.
#   e2e/basecamp041/own/run.sh NAME TOOLS BUNDLE     records in e2e/runs/NAME/
# The modules root: e2e/basecamp041/run.sh root OUT LGX_DIR... (unchanged). Reads (paths outside the repository, none of
# them recorded): BC041_BASECAMP, BC041_UI, BC041_ROOT, BC041_KEYS (an empty directory of mode 700), BC041_SOCKETS,
# BC041_R0VM, BC041_PROVE, BC041_WRAP (default ../wrap.sh), BC041_WORDLIST (BIP-39's English word list); ports
# BC041_INSPECTOR_PORT (37713), BC041_FRONT_PORT (13246), CI_RT_ANVIL_PORT (13245), FERRATA_LIVE_RPC_PORT (13240), FERRATA_LIVE_BEDROCK_PORT (13280).
# TOOLS must not hold seqnet-chain: this run has no chain service.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
NAME="${1:?NAME}"; TOOLS="$(realpath -e "${2:?TOOLS}")"; BUNDLE="$(realpath -e "${3:?BUNDLE}")"
export FERRATA_CI_LEZ_TAG=v0.4.1
export BC041_BASECAMP="$(realpath -e "${BC041_BASECAMP:?}")" BC041_UI="$(realpath -e "${BC041_UI:?}")" \
  BC041_ROOT="$(realpath -e "${BC041_ROOT:?}")" BC041_KEYS="$(realpath -e "${BC041_KEYS:?}")" BC041_SOCKETS="${BC041_SOCKETS:?}" \
  BC041_R0VM="$(realpath -e "${BC041_R0VM:?}")" BC041_PROVE="$(realpath -e "${BC041_PROVE:?}")" \
  BC041_WRAP="$(realpath -e "${BC041_WRAP:-$HERE/../wrap.sh}")" BC041_WORDLIST="$(realpath -e "${BC041_WORDLIST:?}")"
export BC041_INSPECTOR_PORT="${BC041_INSPECTOR_PORT:-37713}" BC041_FRONT_PORT="${BC041_FRONT_PORT:-13246}" CI_RT_ANVIL_PORT="${CI_RT_ANVIL_PORT:-13245}" \
  FERRATA_LIVE_RPC_PORT="${FERRATA_LIVE_RPC_PORT:-13240}" FERRATA_LIVE_BEDROCK_PORT="${FERRATA_LIVE_BEDROCK_PORT:-13280}"
for p in "$BC041_INSPECTOR_PORT" "$BC041_FRONT_PORT" "$CI_RT_ANVIL_PORT" "$FERRATA_LIVE_RPC_PORT" "$FERRATA_LIVE_BEDROCK_PORT"; do
  ! ss -ltn | awk '{print $4}' | grep -q -E "[:.]$p\$" || { echo "basecamp041/own: port $p is in use" >&2; exit 1; }
done
[ "$(stat -c %a "$BC041_KEYS")" = 700 ] && [ -z "$(ls -A "$BC041_KEYS")" ] || { echo "basecamp041/own: BC041_KEYS must be an empty directory of mode 700" >&2; exit 1; }
[ ! -e "$TOOLS/seqnet-chain" ] || { echo "basecamp041/own: TOOLS holds seqnet-chain; this run has no chain service" >&2; exit 1; }
mkdir -p "$BC041_SOCKETS"
export FERRATA_CI_RT_HOOK="$HERE/hook.sh"
echo "[basecamp041/own $(date -u +%T)] the run $NAME: LEZ v0.4.1's standalone sequencer, an anvil fork of Sepolia, Logos Basecamp, no chain service"
bash "$REPO/cli/v040/ci-roundtrip.sh" run "$NAME" "$TOOLS" "$BUNDLE"
