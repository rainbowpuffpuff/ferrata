#!/usr/bin/env bash
# volume: a compact status line set (files only, no network)
O=$W/out/volume
echo "$(date -u +%H:%M:%SZ) done $(ls $O/state/done | wc -l): $(ls $O/state/done | sed 's/.json//' | tr '\n' ' ')"
for f in q-U q-R inbound; do echo "  $f: $(tail -n 1 $O/raw/$f.log | cut -c1-150)"; done
grep -h "STOP" $O/raw/q-U.log $O/raw/q-R.log $O/raw/inbound.log $O/raw/topup.log 2>/dev/null | tail -n 3
echo "  gates: $(ls $O/state/gate | tr '\n' ' ')  slots: $(tail -n 1 $O/raw/slots.log | cut -c1-60)"
