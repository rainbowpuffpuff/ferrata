#!/usr/bin/env bash
# R2 (gating run, the workflow's step order): sequencer.yml's job sequencer-zone-v040, its run steps in order, as GitHub runs them (one box call; a step that
# fails skips the later ones). Steps in $S/steps.txt.
set -uo pipefail
WT="${1:?a clean worktree of the commit the README names}"
S="${2:?a directory for the steps' outputs}"
RT="${3:?a scratch directory for RUNNER_TEMP}"
mkdir -p "$S" "$RT"; rm -f "$S/DONE" "$S/steps.txt"; cd "$WT"
# the checkout keeps the committed record at the job's output path, as GitHub's does; what this run wrote is what
# is newer than this marker (written.txt at the end)
touch "$S/start"; sleep 1
st() { local name="$1" t0 rc; shift; t0=$(date +%s); "$@" > "$S/$name.out" 2>&1; rc=$?; echo "$(date -u +%H:%M:%S) $name exit $rc $(( $(date +%s) - t0 )) s" >> "$S/steps.txt"; return $rc; }
st risc0 scripts/ci/install-risc0.sh \
  && st fetch scripts/fetch-upstream.sh \
  && st bundle timeout 9000 env ZONE_BUNDLE_JOBS=4 checkpoint/attestor/zone-bundle.sh v0.4.0 ../tmp/zone-v040 \
  && st standalone timeout 4500 bash -c 'cd checkpoint && TMPDIR="$1" attestor/zone-v040.sh standalone ../../tmp/zone-v040/bundle.tar.zst ../e2e/runs/ci-zone-v040/standalone 60' _ "$RT" \
  && st vote timeout 4500 bash -c 'cd checkpoint && TMPDIR="$1" attestor/zone-v040.sh vote ../../tmp/zone-v040/bundle.tar.zst ../e2e/runs/ci-zone-v040/vote' _ "$RT" \
  && st check timeout 300 python3 -I checkpoint/attestor/check_zone_v040.py e2e/runs/ci-zone-v040
find e2e/runs/ci-zone-v040 -type f -newer "$S/start" | sort > "$S/written.txt"
echo done > "$S/DONE"
