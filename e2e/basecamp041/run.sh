#!/usr/bin/env bash
# RFP-022 Usability #1 and #2 on LEZ v0.4.1 inside ONE headless Logos Basecamp (README.md here; hook.sh says what runs).
#
#   e2e/basecamp041/run.sh root OUT LGX_DIR...   the modules root Basecamp loads from (--modules-dir): each LGX_DIR's
#                                                .lgx installed by Basecamp's own package manager (modules-root.sh)
#   e2e/basecamp041/run.sh run NAME TOOLS BUNDLE cli/v040/ci-roundtrip.sh run with hook.sh: the CI round trip's anvil fork
#                                                of Sepolia, LEZ v0.4.1's standalone sequencer and the vault, then the
#                                                mini-app's round trip in Basecamp; records in e2e/runs/NAME/
# `run` reads (paths outside the repository, none of them recorded):
#   BC041_BASECAMP   logos-basecamp-dev (its #dev package: the launcher with --test)
#   BC041_UI         the mini-app's install root (modules/ferrata_bridge_ui's `nix build .#install`)
#   BC041_ROOT       the modules root (`run.sh root`)
#   BC041_SEQNET_CHAIN  seqnet-chain built for v0.4.1 (e2e/lezcore041/run.sh tools)
#   BC041_KEYS       an empty directory of mode 700 for the run's key files and passwords (removed by the caller)
#   BC041_SOCKETS    a short directory for Basecamp's sockets (a Unix socket path holds 107 bytes)
#   BC041_R0VM       the r0vm the modules prove with (RISC0_SERVER_PATH in Basecamp: 3.1.0)
#   BC041_PROVE      the checkpoint's prover (a bash script): bash PROVE DIR NAME (PROGRAM, IMAGE, THREADS), writing
#                    DIR/NAME.prove/receipts/{receipt-succinct.bin,receipt-groth16.bin,seal.hex}
#   BC041_WRAP       the relayer's Groth16 wrap command (default wrap.sh here)
#   ports: BC041_CHAIN_PORT (13170), BC041_INSPECTOR_PORT (37612), CI_RT_ANVIL_PORT (13145),
#          FERRATA_LIVE_RPC_PORT (13140), FERRATA_LIVE_BEDROCK_PORT (13180)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
say() { echo "[basecamp041 $(date -u +%T)] $*"; }
case "${1:-}" in
  root)
    shift; OUT="$(realpath -m "${1:?OUT}")"; shift
    bash "$HERE/modules-root.sh" "${BC041_BASECAMP:?}" "$OUT" "$@"
    ;;
  run)
    NAME="${2:?NAME}"; TOOLS="$(realpath -e "${3:?TOOLS}")"; BUNDLE="$(realpath -e "${4:?BUNDLE}")"
    export FERRATA_CI_LEZ_TAG=v0.4.1
    export BC041_BASECAMP="$(realpath -e "${BC041_BASECAMP:?}")" BC041_UI="$(realpath -e "${BC041_UI:?}")" \
      BC041_ROOT="$(realpath -e "${BC041_ROOT:?}")" BC041_SEQNET_CHAIN="$(realpath -e "${BC041_SEQNET_CHAIN:?}")" \
      BC041_KEYS="$(realpath -e "${BC041_KEYS:?}")" BC041_SOCKETS="${BC041_SOCKETS:?}" \
      BC041_R0VM="$(realpath -e "${BC041_R0VM:?}")" BC041_PROVE="$(realpath -e "${BC041_PROVE:?}")" \
      BC041_WRAP="$(realpath -e "${BC041_WRAP:-$HERE/wrap.sh}")"
    export BC041_CHAIN_PORT="${BC041_CHAIN_PORT:-13170}" BC041_INSPECTOR_PORT="${BC041_INSPECTOR_PORT:-37612}" \
      CI_RT_ANVIL_PORT="${CI_RT_ANVIL_PORT:-13145}" FERRATA_LIVE_RPC_PORT="${FERRATA_LIVE_RPC_PORT:-13140}" \
      FERRATA_LIVE_BEDROCK_PORT="${FERRATA_LIVE_BEDROCK_PORT:-13180}"
    for p in "$BC041_CHAIN_PORT" "$BC041_INSPECTOR_PORT" "$CI_RT_ANVIL_PORT" "$FERRATA_LIVE_RPC_PORT" "$FERRATA_LIVE_BEDROCK_PORT"; do
      ! ss -ltn | awk '{print $4}' | grep -q -E "[:.]$p\$" || { echo "basecamp041: port $p is in use" >&2; exit 1; }
    done
    [ "$(stat -c %a "$BC041_KEYS")" = 700 ] && [ -z "$(ls -A "$BC041_KEYS")" ] || { echo "basecamp041: BC041_KEYS must be an empty directory of mode 700" >&2; exit 1; }
    mkdir -p "$BC041_SOCKETS"
    [ ! -e "$TOOLS/seqnet-chain" ] || { echo "basecamp041: TOOLS holds seqnet-chain (the after-clients would run it)" >&2; exit 1; }
    export FERRATA_CI_RT_HOOK="$HERE/hook.sh"
    say "the run $NAME: LEZ v0.4.1's standalone sequencer, an anvil fork of Sepolia, Logos Basecamp $(basename "$BC041_BASECAMP")"
    bash "$REPO/cli/v040/ci-roundtrip.sh" run "$NAME" "$TOOLS" "$BUNDLE"
    ;;
  *) sed -n '2,22p' "$0"; exit 2 ;;
esac
