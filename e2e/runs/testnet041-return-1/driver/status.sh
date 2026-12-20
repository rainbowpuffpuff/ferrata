#!/usr/bin/env bash
# status.sh [RUN]: where the return leg is (default: the public run). Read only.
RUN=${1:-$W/out/returnrun/run}
echo "now $(date -u +%FT%TZ)"; cat "$RUN/progress.txt" 2>/dev/null
echo "steps done: $(ls "$RUN/state" 2>/dev/null | sed 's/\.done$//' | paste -sd' ')"
tmux has-session -t t041-returnrun-driver 2>/dev/null && echo "driver session: running" || echo "driver session: not running"
echo "-- transactions"; cat "$RUN/transactions.tsv" 2>/dev/null
echo "-- probes"; cut -f2-5 "$RUN/probes.tsv" 2>/dev/null
echo "-- last log lines"; tail -n 6 "$RUN/driver.log" 2>/dev/null | cut -c1-240
