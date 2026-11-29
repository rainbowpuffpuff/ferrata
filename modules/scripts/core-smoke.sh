#!/usr/bin/env bash
# Load portable Ferrata packages in one headless Logos Core and call each module's read-only version method.
# This is the small load/call part of check.sh's core() and basecamp-install-test.sh, without rebuilding the
# packages or doing state-changing E2E calls. A failed install, load, call or daemon command fails the run.
#
#   MODULES="ferrata_attest_module ..." modules/scripts/core-smoke.sh LOGOSCTL DIST OUT
#
# LOGOSCTL is a portable logosctl (logos-logoscore-cli's #ctl-bundle-dir). DIST contains the packages in
# MODULE-vVERSION/ directories (the layout of release-local.sh and macos.yml's artifact). OUT must be empty;
# command replies go to OUT/log and Logos Core's session to OUT/session. LOGOS_TMPDIR defaults to OUT/s and,
# as in the Linux harness, must be at most 62 bytes so every module's Unix socket fits.
set -euo pipefail
[ $# = 3 ] || { echo "usage: modules/scripts/core-smoke.sh LOGOSCTL DIST OUT" >&2; exit 2; }
logosctl=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
[ -x "$logosctl" ] || { echo "core-smoke.sh: not executable: $logosctl" >&2; exit 2; }
dist=$(cd "$2" && pwd)
mkdir -p "$3"
out=$(cd "$3" && pwd)
[ -z "$(ls -A "$out")" ] || { echo "core-smoke.sh: $out is not empty" >&2; exit 2; }
MODULES=${MODULES:-"ferrata_attest_module ferrata_bridge_module ferrata_attestor_module ferrata_monitor_module ferrata_relayer_module"}
[ -n "$MODULES" ] || { echo "core-smoke.sh: MODULES is empty" >&2; exit 2; }
sock=${LOGOS_TMPDIR:-$out/s}
[ ${#sock} -le 62 ] || { echo "core-smoke.sh: LOGOS_TMPDIR=$sock is longer than 62 bytes" >&2; exit 2; }
session=$out/session
home=$out/home
mkdir -p "$out/log" "$session" "$home" "$sock"
export TMPDIR=$sock LOGOS_TMPDIR=$sock
ctl() { HOME="$home" "$logosctl" --config-dir "$session" "$@"; }
started=0
stop_daemon() {
  if [ "$started" = 1 ]; then ctl daemon stop > /dev/null 2>&1 || true; fi
}
trap stop_daemon EXIT
failures=0
calls=0
total=0
step() {
  local name=$1
  shift
  if "$@" > "$out/log/$name.txt" 2>&1; then
    echo "PASS $name"
    return 0
  else
    local rc=$?
    echo "FAIL $name (exit $rc)" >&2
    tail -n 30 "$out/log/$name.txt" >&2 || true
    return "$rc"
  fi
}
{
  echo "logosctl $("$logosctl" --version 2>&1 | head -n 1)"
  uname -srm
} > "$out/log/versions.txt"
step daemon-start env HOME="$home" "$logosctl" --config-dir "$session" daemon start --detach || exit $?
started=1
for m in $MODULES; do
  total=$((total + 1))
  package=
  duplicate=0
  for candidate in "$dist/$m"-v*/*.lgx; do
    [ -f "$candidate" ] || continue
    [ -z "$package" ] || duplicate=1
    package=$candidate
  done
  if [ -z "$package" ] || [ "$duplicate" = 1 ]; then
    echo "FAIL package-$m: expected exactly one $dist/$m-v*/*.lgx" >&2
    failures=$((failures + 1))
    continue
  fi
  step "install-$m" ctl install "$package" -y || failures=$((failures + 1))
  step "load-$m" ctl module load "$m" || failures=$((failures + 1))
  if step "version-$m" ctl call "$m" version --json --timeout 60000; then
    calls=$((calls + 1))
  else
    failures=$((failures + 1))
  fi
done
step modules-loaded ctl module list --json || failures=$((failures + 1))
if step daemon-stop ctl daemon stop; then started=0; else failures=$((failures + 1)); fi
echo "core-smoke.sh: $calls of $total modules returned version; $failures failed step(s)"
[ "$calls" = "$total" ] && [ "$failures" = 0 ]
