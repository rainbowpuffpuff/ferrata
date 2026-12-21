#!/usr/bin/env bash
# freezes2: the `ferrata` CLI (the return run's build, bfe9d9fd; copied to tmp/freezes2/bin, sha256 in raw/) as run-022's
# user or recipient, against the public LEZ testnet and Sepolia. Dry runs unless SEND=yes (only T1 sends: the private ->
# public transfer). Wallet files by path only; every run logged unredacted under run/cli/ (redacted copies go in the record).
#   cli.sh WHO NAME ARGS...   WHO: user | recipient
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
BIN=$W/tmp/freezes2/bin
who=${1:?user|recipient}; name=${2:?NAME}; shift 2
case "$who" in user) U=$W/keys/run022-user;; recipient) U=$W/keys/run022-recipient;; *) echo "WHO: user or recipient"; exit 2;; esac
if [ "${SEND:-}" != yes ]; then
  for a in "$@"; do [ "$a" != --send ] && [ "$a" != --yes ] || { echo "cli.sh: --send/--yes only with SEND=yes"; exit 2; }; done
fi
L=$RUN/cli; mkdir -p "$L"
log="$L/$(date -u +%Y%m%dT%H%M%SZ)-$name.log"
{ echo "## $(now) $name ($who)"; printf '$ ferrata --seed $W/keys/run022-%s/seed.txt --lez-wallet $W/keys/run022-%s/lez-wallet --lez-password-file $W/keys/run022-%s/lez.pass' "$who" "$who" "$who"; printf ' %q' "$@"; echo; } > "$log"
( . $V/env.sh   # r0vm (RISC0_SERVER_PATH) for a private transaction's proof; HOME is changed in this subshell only
  export TMPDIR="$W/tmp/freezes2" RAYON_NUM_THREADS=10 CARGO_BUILD_JOBS=10
  unset RISC0_DEV_MODE
  export FERRATA_ETH_RPC=${CLI_ETH_RPC:-$RPC2} FERRATA_CHAIN_ID=11155111 FERRATA_VAULT=$VA FERRATA_FROM_BLOCK=$VAULT_BLOCK \
    FERRATA_SEQUENCER=$LEZ_RPC FERRATA_SEQUENCER_REMOTE=$LEZ_RPC FERRATA_BRIDGE_ACCOUNT=$BRIDGE_HEX FERRATA_ZONE_ID=$ZONE_ID \
    FERRATA_RPC_PACE_MS=600 BRIDGE_BIN=$BRIDGE_BIN
  exec nice -n 5 "$BIN/ferrata" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" "$@" ) >> "$log" 2>&1
rc=$?; echo "## exit $rc at $(now)" >> "$log"; grep -v '^get_block_range' "$log" | tail -n 40; echo "(log: $log)"; exit $rc
