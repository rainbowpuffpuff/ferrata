#!/usr/bin/env bash
# int3: the v0.4.0 clients from the integrated tree (COMMIT), as cli/results/v040-box-builds-1 built them.
set -uo pipefail
REAL_HOME="$(getent passwd "$(id -un)" | cut -d: -f6)"
FW="$REAL_HOME/ferrata-work"; W="$FW/int3"
export HOME="$FW/home" CARGO_HOME="$FW/home/.cargo" RUSTUP_HOME="$FW/home/.rustup"
export PATH="$FW/home/.cargo/bin:$FW/home/.risc0/bin:$PATH"
export CARGO_BUILD_JOBS=8 RAYON_NUM_THREADS=8 CARGO_TERM_COLOR=never CARGO_INCREMENTAL=0
# bindgen (librocksdb-sys) needs libclang: the same clang-libs 23.1.5 as this machine's llvm-libs, beside the build
export LIBCLANG_PATH="$W/clang/lib64" BINDGEN_EXTRA_CLANG_ARGS="-resource-dir=$W/clang/lib/clang/23"
export RISC0_HOME_LEZ="$FW/risc0-home-lez"
unset RISC0_DEV_MODE RISC0_HOME
L="$W/logs"; T="$W/tools-v040"; mkdir -p "$L" "$T"; : > "$L/steps.txt"
step() { local n="$1"; shift; local t0; t0=$(date +%s); ( "$@" ) > "$L/$n.log" 2>&1; local rc=$?
  echo "$n exit $rc $(( $(date +%s) - t0 )) s $(date -u +%T)" >> "$L/steps.txt"; return $rc; }
cd "$W"
tools() { nice -n 10 src/cli/v040/build.sh src build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain; }
stage() { for b in ferrata ferrata-relayer ferrata-gasdrop seqnet-fund seqnet-txs seqnet-chain; do cp "src/cli/target/release/$b" "$T/"; done; }
monitor() { nice -n 10 src/cli/v040/build.sh src monitor-test && cd src/monitor/attest && nice -n 10 cargo build --release --locked && cp target/release/attest-monitor "$T/"; }
tests() { NO_HARNESS=1 nice -n 10 src/cli/v040/build.sh src test --lib --test lez_version --test keys; }
info() {
  echo "commit $(cat "$W/COMMIT")"
  (cd src/cli && cargo -V && rustc -V && rustup show active-toolchain)
  echo "LEZ v0.4.0 $(git -C "$FW/upstream/lez-v0.4.0" rev-parse HEAD 2>/dev/null)"
  uname -srm; ldd --version 2>&1 | head -1; nproc
  (cd "$T" && sha256sum ./*)
}
checks() {
  printf 'ferrata: "its journal written to" occurs %s time(s)\n' "$(strings "$T/ferrata" | grep -c 'its journal written to')"
  printf '%s\n' 'test test test test test test test test test test test junk' > "$W/public-test-seed.txt"
  "$T/ferrata" --json --seed "$W/public-test-seed.txt" keys --accounts 1; echo "keys exit $?"
  rm -f "$W/public-test-seed.txt"
}
step tools tools && step stage stage && step monitor monitor; step tests tests; step info info; step checks checks
echo "ALL DONE" >> "$L/steps.txt"
