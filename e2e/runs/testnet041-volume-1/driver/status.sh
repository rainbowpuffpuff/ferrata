#!/usr/bin/env bash
# volume: where the lane is, from files only (no network): done markers, gates, each queue's last line, the inbound lane.
O=$W/out/volume
echo "now $(date -u +%FT%TZ)"
python3 -I $O/bin/progress.py
echo "gates: $(ls $O/state/gate 2>/dev/null | tr '\n' ' ')"
for w in U R; do echo "q-$w: $(tail -n 1 $O/raw/q-$w.log | cut -c1-160)"; done
echo "inbound: $(tail -n 1 $O/raw/inbound.log | cut -c1-160)"
echo "done: $(ls $O/state/done | sed 's/.json//' | tr '\n' ' ')"
tmux ls 2>/dev/null | grep t041-volume | cut -d: -f1 | tr '\n' ' '; echo
