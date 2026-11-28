#!/usr/bin/env bash
# R2 (gating run, the workflow's step order): sequencer.yml's job sequencer-attest-v040, its run steps in order, as GitHub runs them (one box call; a step that
# fails skips the later ones, the summary step runs always). Steps in $S/steps.txt.
set -uo pipefail
WT="${1:?a clean worktree of the commit the README names}"
S="${2:?a directory for the steps' outputs}"
mkdir -p "$S"; rm -f "$S/DONE" "$S/steps.txt"; cd "$WT"
# the checkout keeps the committed record at the job's output path, as GitHub's does; what this run wrote is what
# is newer than this marker (written.txt at the end)
touch "$S/start"; sleep 1
export FERRATA_CI_LEZ_TAG=v0.4.0
st() { local name="$1" t0 rc; shift; t0=$(date +%s); "$@" > "$S/$name.out" 2>&1; rc=$?; echo "$(date -u +%H:%M:%S) $name exit $rc $(( $(date +%s) - t0 )) s" >> "$S/steps.txt"; return $rc; }
R=e2e/runs/ci-sequencer-attest-v040
st risc0 scripts/ci/install-risc0.sh \
  && st fetch scripts/fetch-upstream.sh \
  && st checkpoint timeout 900 scripts/ci/sequencer-attest.sh "$R" checkpoint \
  && st build timeout 10200 scripts/ci/sequencer-attest.sh "$R" build \
  && st data timeout 3000 scripts/ci/sequencer-attest.sh "$R" data \
  && st run timeout 10200 scripts/ci/sequencer-attest.sh "$R" run \
  && st check timeout 300 scripts/ci/sequencer-attest.sh "$R" check
st summary timeout 300 scripts/ci/sequencer-attest.sh "$R" summary
find e2e/runs/ci-sequencer-attest-v040 -type f -newer "$S/start" | sort > "$S/written.txt"
echo done > "$S/DONE"
