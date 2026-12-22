#!/usr/bin/env bash
# volume: every 60 s (no network): progress.json and handoff-draft.md from the done markers; handoff.md once all 18
# burns are done (handoff.py --final refuses before). In tmux t041-volume-watch.
O=$W/out/volume
while :; do
  python3 -I $O/bin/progress.py > /dev/null 2>&1
  python3 -I $O/bin/handoff.py > /dev/null 2>&1
  if [ ! -f $O/handoff.md ] && python3 -I $O/bin/handoff.py --final >> $O/raw/handoff.log 2>&1; then
    echo "$(date -u +%FT%TZ) handoff.md written" >> $O/raw/handoff.log
  fi
  sleep 60
done
