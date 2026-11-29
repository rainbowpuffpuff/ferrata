#!/usr/bin/env bash
# fuzz/programs-lez040: fuzz/programs' bridge_handle on LEZ v0.4.0 (the bridge's v0.4.0 source, LEZ v0.4.0's
# ReceiveInput with grants). Run from the repository root, with the LEZ clones beside it (scripts/fetch-upstream.sh):
#   bash fuzz/programs-lez040/run.sh            (FUZZ_SECS, default 900; FUZZ_TMP, default fuzz/programs-lez040/runs/last)
# lez-select.sh v0.4.0 first, restored to v0.4.0-rc1 at the end whatever happens (as the run of results/ did; the wire
# crates no longer need it since they build on v0.4.0 through v040-wire/'s manifests); cargo fuzz build (debug
# assertions, overflow checks); fuzz/programs' regressions replayed; then FUZZ_SECS of libFuzzer's fork mode (one worker
# per CPU, at most 16) seeded with fuzz/programs' corpus. Logs into fuzz/programs-lez040/results/. (The box job of
# results/ ran these steps from a scratch copy of this script.)
set -uo pipefail
W="$PWD"; SP="$(cd "$W/.." && pwd)"; T="${FUZZ_TMP:-$W/fuzz/programs-lez040/runs/last}"; R="$W/fuzz/programs-lez040/results"
SECS="${FUZZ_SECS:-900}"; J="$(nproc)"; [ "$J" -le 16 ] || J=16
mkdir -p "$T" "$R"
export TMPDIR="$T" CARGO_TERM_COLOR=never PATH="$HOME/.cargo/bin:$PATH"
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RISC0_DEV_MODE CARGO_TARGET_DIR
scrub() { sed -e "s#$W/##g" -e "s#$SP/tmp/[a-z0-9/._-]*#<scratch>#g" -e "s#$SP/#../#g" -e "s#$HOME/#~/#g"; }
: > "$R/steps.txt"
step() { local n="$1"; shift; local t0; t0=$(date +%s); ( "$@" ) > "$T/$n.log" 2>&1; local rc=$?
  echo "$n exit $rc $(( $(date +%s) - t0 )) s $(date -u +%T)" | tee -a "$R/steps.txt"
  scrub < "$T/$n.log" | grep -vE '^\s+(Compiling|Downloaded|Downloading|Locking|Adding|Updating|Fetching|Blocking)' | tail -n 400 > "$R/$n.log"; return $rc; }
restore() { (cd "$W" && bash lez/scripts/lez-select.sh v0.4.0-rc1 && bash lez/scripts/lez-select.sh --show) > "$T/restore.log" 2>&1
  echo "restore exit $? $(date -u +%T)" | tee -a "$R/steps.txt"; scrub < "$T/restore.log" > "$R/restore.log"; }
trap restore EXIT
[ -d "$SP/upstream/lez-v0.4.0" ] || (cd "$W" && bash scripts/fetch-upstream.sh) > "$T/upstream.log" 2>&1
step select bash -c 'cd "$0" && bash lez/scripts/lez-select.sh v0.4.0 && bash lez/scripts/lez-select.sh --show' "$W" || exit 1
step cargo-fuzz bash -c 'command -v cargo-fuzz > /dev/null || cargo install cargo-fuzz --locked; cargo fuzz --version' || exit 1
step build bash -c 'cd "$0/fuzz/programs-lez040" && RUSTFLAGS=-Coverflow-checks=on cargo fuzz build --fuzz-dir . -a -s none bridge_handle' "$W" || exit 1
B="$W/fuzz/programs-lez040/target/x86_64-unknown-linux-gnu/release/bridge_handle"
rm -rf "$T/seeds" "$T/work" "$T/artifacts"; mkdir -p "$T/seeds" "$T/work" "$T/artifacts"
cp "$W"/fuzz/programs/corpus/bridge_handle/* "$W"/fuzz/programs/regressions/bridge_handle/* "$T/seeds/"
echo "seeds: $(ls "$T/seeds" | wc -l) (fuzz/programs' corpus/bridge_handle and regressions/bridge_handle)" >> "$R/steps.txt"
step regressions bash -c 'for f in "$1"/fuzz/programs/regressions/bridge_handle/*; do "$0" -runs=1 "$f" 2>&1 | tail -n 2 || exit 1; done' "$B" "$W"
step fuzz "$B" -fork="$J" -ignore_crashes=1 -ignore_ooms=1 -ignore_timeouts=1 -max_total_time="$SECS" -timeout=20 \
  -rss_limit_mb=4096 -max_len=262144 -print_final_stats=1 -artifact_prefix="$T/artifacts/" "$T/work" "$T/seeds"
echo "fork workers $J, $SECS s; corpus $(ls "$T/work" | wc -l) files; artifacts $(ls "$T/artifacts" | wc -l)" >> "$R/steps.txt"
for a in "$T"/artifacts/*; do [ -f "$a" ] || continue; echo "== $(basename "$a")"; "$B" -runs=1 "$a" 2>&1 | tail -n 30; done > "$T/artifacts.log" 2>&1
scrub < "$T/artifacts.log" | tail -n 2000 > "$R/artifacts.log"
mkdir -p "$R/crashes"; for a in "$T"/artifacts/*; do [ -f "$a" ] && cp "$a" "$R/crashes/"; done
grep -E '^#[0-9]+: cov|stat::number_of_executed_units|stat::peak_rss' "$R/fuzz.log" | tail -n 3
