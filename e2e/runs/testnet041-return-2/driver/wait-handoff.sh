#!/usr/bin/env bash
# wait-handoff.sh: the one poller of out/volume/handoff.md (tmux t041-return2-wait). Every 5 min it looks for the file;
# once it is there and final (volume's handoff.py writes handoff.md only with all 18 burns done), it is converted into
# run/burns.tsv (bin/handoff2burns.py: read-only tokenConfig calls on Sepolia) and the driver is started in tmux
# t041-return2-driver with FERRATA_SEPOLIA_SEND=yes (bin/start.sh run/public.conf). One line in run/wait.log per change.
set -uo pipefail
W=$W; H=$W/out/return2; HO=$W/out/volume/handoff.md; LOG=$H/run/wait.log
RPC=https://ethereum-sepolia-rpc.publicnode.com; VA=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112
last=""
note() { [ "$1" = "$last" ] || echo "$(date -u +%FT%TZ) $1" >> "$LOG"; last=$1; }
note "poller start (pid $$)"
while :; do
  if [ -s "$HO" ]; then
    if out=$(python3 -I "$H/bin/handoff2burns.py" "$HO" "$H/run/burns.tsv" --rpc "$RPC" --vault "$VA" 2>&1); then
      note "handoff.md converted: $out"; break
    fi
    note "handoff.md is there but not converted: $(echo "$out" | tail -n 1 | cut -c1-300)"
  else
    note "no handoff.md yet"
  fi
  sleep 300
done
if tmux has-session -t t041-return2-driver 2>/dev/null; then note "a driver session runs already: not started again"; exit 0; fi
# The public proofs take up to 14 cores: my stand-in rehearsal (4 threads) stops first if it still runs, and its anvil.
for s in t041-return2-rehearse t041-return2-anvil; do
  tmux has-session -t "$s" 2>/dev/null && { tmux kill-session -t "$s"; note "stopped my tmux $s (the public run's CPU limit)"; }
done
FERRATA_SEPOLIA_SEND=yes bash "$H/bin/start.sh" "$H/run/public.conf" t041-return2-driver >> "$LOG" 2>&1
note "driver started (start.sh exit $?)"
