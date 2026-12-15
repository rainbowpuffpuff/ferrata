#!/usr/bin/env bash
# On the desktop: e2e/lezcore041/run.sh run NAME again, on the tools and packages prep-and-run.sh built; the branch
# lezcore-041 fetched again from lezcore-041.bundle (a later commit changes only e2e/lezcore041/hook.sh).
set -uo pipefail
D="$HOME/ferrata-lezcore041"; L="$D/logs"
. "$HOME/ferrata-v041/env.sh"; export V     # from here HOME is $V/home
export PATH="$PATH:/nix/var/nix/profiles/default/bin" TMPDIR="$V/tmp/lezcore041-tmp"; mkdir -p "$TMPDIR"
WT="$V/wt-lezcore041"; WORK="$V/lezcore041"; NAME="${1:?NAME}"
LOGOSCTL=/nix/store/zp28gnqsqzv07jmd0jrqspv9zd7migwi-logos-logoscore-cli-logosctl-0.1.0-dev/bin/logosctl
step() {
  local n=$1 t0 rc; shift; t0=$(date +%s)
  "$@" > "$L/$n.log" 2>&1; rc=$?
  echo "$n $([ "$rc" = 0 ] && echo ok || echo "FAILED (exit $rc)") $(( $(date +%s) - t0 )) s $(date -u +%FT%TZ)" >> "$L/steps.txt"
  return "$rc"
}
update() {
  git -C "$V/ferrata" fetch "$D/lezcore-041.bundle" "+lezcore-041:refs/heads/lezcore-041" && git -C "$WT" checkout -q --detach lezcore-041 \
    && git -C "$WT" log --oneline -2
}
run_rt() {
  cd "$WT" && nice -n 5 bash e2e/lezcore041/run.sh run "$NAME" "$WORK" "$V/bundle-v041/bundle.tar.zst" "$LOGOSCTL" \
    "$D/logos/lgx-lez_core-pr" "$D/logos/lgx-lez_core-main"
}
echo "run-only START $NAME $(date -u +%FT%TZ)" >> "$L/steps.txt"
step "update-$NAME" update || exit 1
step "run-$NAME" run_rt
echo "run-only DONE $NAME $(date -u +%FT%TZ)" >> "$L/steps.txt"
