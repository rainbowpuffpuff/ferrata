#!/usr/bin/env bash
# freezes (wave 5): the `ferrata` CLI (the return run's build, out/returnrun/bin/build.sh) as the bridge run's user,
# against the public LEZ testnet and Sepolia: status, and claims and burns WITHOUT --send (dry runs: nothing is signed or
# sent; a frozen gate is refused before anything is built). Wallet files by path only.
#   cli.sh NAME ARGS...   e.g. cli.sh status-before status;  cli.sh claim-frozen claim --leaf 0 --no-delay
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
BIN=$W/tmp/returnrun/bin
U=$W/keys/run022-user
BRIDGE_HEX=0x2de1cc058aaf9c5c4383463284fb0e53d07fd9246803c6406bcb910e44eef531
ZONE_ID=52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb
BRIDGE_BIN=$W/out/builder/programs/ferrata_bridge.bin
L=$RUN/cli; mkdir -p "$L"
name=${1:?NAME}; shift
for a in "$@"; do [ "$a" != --send ] && [ "$a" != --yes ] || { echo "cli.sh: dry runs only (no --send/--yes)"; exit 2; }; done
log="$L/$(date -u +%Y%m%dT%H%M%SZ)-$name.log"
{ echo "## $(now) $name"; printf '$ ferrata --seed $W/keys/run022-user/seed.txt --lez-wallet $W/keys/run022-user/lez-wallet --lez-password-file $W/keys/run022-user/lez.pass'; printf ' %q' "$@"; echo; } > "$log"
( export FERRATA_ETH_RPC=${CLI_ETH_RPC:-$RPC2} FERRATA_CHAIN_ID=11155111 FERRATA_VAULT=$VA FERRATA_FROM_BLOCK=$VAULT_BLOCK \
    FERRATA_SEQUENCER=$LEZ_RPC FERRATA_SEQUENCER_REMOTE=$LEZ_RPC FERRATA_BRIDGE_ACCOUNT=$BRIDGE_HEX FERRATA_ZONE_ID=$ZONE_ID \
    FERRATA_RPC_PACE_MS=600 BRIDGE_BIN=$BRIDGE_BIN
  nice -n 5 "$BIN/ferrata" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" "$@" ) >> "$log" 2>&1
rc=$?; echo "## exit $rc at $(now)" >> "$log"; grep -v '^get_block_range' "$log" | tail -n 40; exit $rc
