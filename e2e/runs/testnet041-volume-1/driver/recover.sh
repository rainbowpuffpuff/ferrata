#!/usr/bin/env bash
# volume: a wallet's read-only `ferrata --json recover` (syncs LEZ's wallet; lists deposits, burns, holdings).
#   recover.sh U|R NAME
set -uo pipefail
. $W/out/volume/bin/lib.sh
read -r -a F <<< "$(wflags "$1")"
[ "$1" = R ] && export ETH_FIRST=1
rstep "$2" fer "${F[@]}" --json recover
