#!/usr/bin/env bash
# status.sh [RUN]: where return2's leg is (default: the public run). Read only; no network.
W=$W; RUN=${1:-$W/out/return2/run}
echo "now $(date -u +%FT%TZ)"
for s in t041-return2-wait t041-return2-driver t041-return2-proxy; do tmux has-session -t $s 2>/dev/null && echo "tmux $s: running" || echo "tmux $s: not running"; done
[ -s "$W/out/volume/handoff.md" ] && echo "volume's handoff.md: there ($(stat -c %y "$W/out/volume/handoff.md" | cut -c1-19))" || echo "volume's handoff.md: not yet ($(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print("burns", d.get("burns_done"), "of", d.get("burns_planned"), "claims", d.get("claims_done"), "updated", d.get("updated_utc"))' "$W/out/volume/progress.json" 2>/dev/null))"
tail -n 2 "$RUN/wait.log" 2>/dev/null
echo "-- progress"; cat "$RUN/progress.txt" 2>/dev/null
echo "steps done: $(ls "$RUN/state" 2>/dev/null | grep -v '^release-\|^probe-\|^escrow-' | sed 's/\.done$//' | paste -sd' ')"
echo "releases sent: $(ls "$RUN/state" 2>/dev/null | grep '^release-' | grep -vc '^release-prep\.done$\|^release-wait\.done$')  release proofs done: $(grep -l '^prove DONE' "$RUN"/release/*.steps.txt 2>/dev/null | wc -l)  (GPU: $(grep -l '^made on the GPU' "$RUN"/release/*.steps.txt "$RUN"/cand/*.steps.txt "$RUN"/final/*.steps.txt 2>/dev/null | wc -l) proofs)"
for p in "$RUN"/cand/checkpoint-a.steps.txt "$RUN"/final/checkpoint-a.steps.txt; do [ -s "$p" ] && echo "$(basename "$(dirname "$p")") proof: $(tail -n 1 "$p")"; done
if [ -s "$RUN/vars.sh" ]; then
  ( . "$RUN/vars.sh"
    [ -n "${TIP:-}" ] && echo "T $TIP, LAST ${LAST:-?}, burns ${BURNCOUNT:-?}, input ${CAND_BYTES:-?} B"
    [ -n "${SUBMITTED:-}" ] && echo "submitted $(date -u -d @"$SUBMITTED" +%FT%TZ); beacon allowed from $(date -u -d @"$BEACON_AT" +%FT%TZ) (W $WAIT s)"
    [ -n "${Y:-}" ] && echo "Echo in LEZ block $Y (reported ${Y_REPORTED:-?}); support after it: LAST2 ${LAST2:-?}"
    [ -n "${FINALIZED_AT:-}" ] && echo "finalized $(date -u -d @"$FINALIZED_AT" +%FT%TZ); releases open $(date -u -d @"${RELEASE_OPENS:-0}" +%FT%TZ)" )
fi
echo "-- transactions"; cut -f2-7 "$RUN/transactions.tsv" 2>/dev/null
echo "-- probes: $(grep -c PASS "$RUN/probes.tsv" 2>/dev/null) PASS, $(grep -c FAIL "$RUN/probes.tsv" 2>/dev/null) FAIL"; tail -n 3 "$RUN/probes.tsv" 2>/dev/null | cut -f2-5
echo "-- last log lines"; tail -n 6 "$RUN/driver.log" 2>/dev/null | cut -c1-260
