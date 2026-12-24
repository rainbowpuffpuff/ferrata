#!/usr/bin/env bash
# test-tool.sh: the attestor's rule (A) tests (tests/rule_a.rs, tests/rule_a_standin.rs) from the return2 worktree, nice 5,
# at most JOBS cores (default 4), in the same target dir as bin/build-tool.sh.
set -euo pipefail
W=$W; WT=$V/wt-testnet041-return2
JOBS=${JOBS:-4}
export CARGO_TARGET_DIR=$W/tmp/return2/target-cp TMPDIR=$W/tmp/return2
( . $V/env.sh
  export CARGO_BUILD_JOBS=$JOBS RAYON_NUM_THREADS=$JOBS
  cd "$WT/checkpoint"
  nice -n 5 cargo test --release -p ferrata-attestor --features lez-0-4-0 --test rule_a --test rule_a_standin -j "$JOBS" )
