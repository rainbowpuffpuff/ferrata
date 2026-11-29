#!/usr/bin/env bash
# The desktop runners' job-started hook: ends, before any step, every job but those the workflows send there.
#
# A pull request runs the workflows as its own branch writes them, so a fork could name the desktop runners in its
# runs-on whatever ci.yml and sequencer.yml say (scripts/ci/desktop.sh's header). The repository's approval of outside
# contributors' runs stops that first; this hook stops it on the desktop whatever was approved: it lets a job start only
# for a push, a scheduled or a manual run of this repository by its owner, the condition the workflows' runs-on holds.
# The runner runs the hook as the job's first step ("Set up runner"); its failure alone fails the job, yet a step the
# workflow marks `if: always()` would still run, so a refusal also ends the job's worker process (Runner.Worker, the
# hook's parent) at once.
#
# Installed by the owner, outside any checkout (a job must not be able to change it), once per runner:
#   install -D -m 755 scripts/ci/desktop-job-started.sh ~/.config/ferrata-ci/job-started.sh
#   echo "ACTIONS_RUNNER_HOOK_JOB_STARTED=$HOME/.config/ferrata-ci/job-started.sh" >> <runner directory>/.env
#   (then restart the runner's service). Check it once with a run it must refuse (see REQUESTS).
# Test: bash scripts/ci/test_desktop_hook.sh
set -euo pipefail
repo=rainbowpuffpuff/ferrata
owner=rainbowpuffpuff
refuse() {
  echo "desktop runners: refused: $*" >&2
  if [ "$(cat "/proc/$PPID/comm" 2> /dev/null)" = Runner.Worker ]; then kill -KILL "$PPID"; fi
  exit 1
}
case "${GITHUB_EVENT_NAME:-}" in
  push | workflow_dispatch | schedule) ;;
  *) refuse "event '${GITHUB_EVENT_NAME:-}' (only push, workflow_dispatch and schedule run here)" ;;
esac
[ "${GITHUB_REPOSITORY:-}" = "$repo" ] || refuse "repository '${GITHUB_REPOSITORY:-}' (only $repo runs here)"
[ "${GITHUB_ACTOR:-}" = "$owner" ] || refuse "actor '${GITHUB_ACTOR:-}' (only $owner's runs run here)"
echo "desktop runners: ${GITHUB_EVENT_NAME} of $repo by $owner, ${GITHUB_REF:-}"
