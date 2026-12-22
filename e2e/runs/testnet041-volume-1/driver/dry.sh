#!/usr/bin/env bash
# volume: a dry run (nothing sent) of a wallet's private burn, to read its fee payer line.
#   dry.sh U|R NAME TOKEN AMOUNT RECIPIENT [extra flags...]
set -uo pipefail
. $W/out/volume/bin/lib.sh
read -r -a F <<< "$(wflags "$1")"; name=$2; tok=$3; amt=$4; rcp=$5; shift 5
rstep "$name" fer "${F[@]}" burn --token "$tok" --amount "$amt" --recipient "$rcp" --bridge-program "$BRIDGE_BIN" "$@"
