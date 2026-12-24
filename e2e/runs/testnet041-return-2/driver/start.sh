#!/usr/bin/env bash
# start.sh CONFIG SESSION: runs driver.sh CONFIG in tmux SESSION (t041-return2-*) from a frozen copy (RUN/driver-<time>.sh),
# so that edits to bin/driver.sh never touch a running driver. Its output is appended to RUN/driver.out. The public run
# needs FERRATA_SEPOLIA_SEND=yes in this environment; it is passed on to the session (and nothing else is).
set -euo pipefail
CONFIG=$(readlink -f "${1:?CONFIG}"); S=${2:?SESSION}
case "$S" in t041-return2-*) ;; *) echo "the session must be named t041-return2-*" >&2; exit 2 ;; esac
RUN=$(bash -c '. "$1"; echo "$RUN"' _ "$CONFIG"); mkdir -p "$RUN"
COPY=$RUN/driver-$(date -u +%Y%m%dT%H%M%SZ).sh; cp $W/out/return2/bin/driver.sh "$COPY"
tmux has-session -t "$S" 2>/dev/null && { echo "tmux session $S exists already" >&2; exit 1; }
tmux new-session -d -s "$S" "env FERRATA_SEPOLIA_SEND=${FERRATA_SEPOLIA_SEND:-} STOP_BEFORE=${STOP_BEFORE:-} bash $COPY $CONFIG >> $RUN/driver.out 2>&1; echo \"driver exit \$? at \$(date -u +%FT%TZ)\" >> $RUN/driver.out"
echo "started $COPY $CONFIG in tmux $S"
