#!/usr/bin/env bash
# Tests of scripts/ci/desktop-job-started.sh (the desktop runners' job-started hook): it lets exactly a push, a manual or
# a scheduled run of rainbowpuffpuff/ferrata by its owner start, and refuses every other event, repository and actor.
set -uo pipefail
hook="$(cd "$(dirname "$0")" && pwd)/desktop-job-started.sh"
fails=0
case_() { # want(0 = start, 1 = refuse) event repository actor
  local got
  env -i PATH="$PATH" GITHUB_EVENT_NAME="$2" GITHUB_REPOSITORY="$3" GITHUB_ACTOR="$4" GITHUB_REF=refs/heads/x \
    bash "$hook" > /dev/null 2>&1
  got=$?
  if [ "$got" = "$1" ]; then echo "ok   $2 $3 $4 -> $got"; else echo "FAIL $2 $3 $4 -> $got, want $1"; fails=$((fails + 1)); fi
}
for ev in push workflow_dispatch schedule; do case_ 0 "$ev" rainbowpuffpuff/ferrata rainbowpuffpuff; done
for ev in pull_request pull_request_target workflow_run repository_dispatch merge_group issue_comment ""; do
  case_ 1 "$ev" rainbowpuffpuff/ferrata rainbowpuffpuff
done
case_ 1 push someone/ferrata rainbowpuffpuff
case_ 1 push rainbowpuffpuff/ferrata-fork rainbowpuffpuff
case_ 1 push rainbowpuffpuff/ferrata "dependabot[bot]"
case_ 1 workflow_dispatch rainbowpuffpuff/ferrata someone
case_ 1 push rainbowpuffpuff/ferrata ""
# nothing set at all
env -i PATH="$PATH" bash "$hook" > /dev/null 2>&1 && { echo "FAIL no environment -> 0, want 1"; fails=$((fails + 1)); } \
  || echo "ok   no environment -> refused"
[ "$fails" = 0 ] && echo "test_desktop_hook.sh: all passed" || { echo "test_desktop_hook.sh: $fails failed"; exit 1; }
