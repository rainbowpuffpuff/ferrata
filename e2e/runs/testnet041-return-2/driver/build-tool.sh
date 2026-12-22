#!/usr/bin/env bash
# build-tool.sh: ferrata_rule_a (rule (A)'s input builder, feature lez-0-4-0) from the return2 worktree, nice 5, at most
# JOBS cores (default 4). Target dir under $W/tmp/return2; the binary is copied to $W/out/return2/tools/ with its sha256.
set -euo pipefail
W=$W; WT=$V/wt-testnet041-return2
JOBS=${JOBS:-4}
export CARGO_TARGET_DIR=$W/tmp/return2/target-cp TMPDIR=$W/tmp/return2
( . $V/env.sh
  export CARGO_BUILD_JOBS=$JOBS RAYON_NUM_THREADS=$JOBS
  cd "$WT/checkpoint"
  nice -n 5 cargo build --release -p ferrata-attestor --features lez-0-4-0 --bin ferrata_rule_a -j "$JOBS" )
mkdir -p $W/out/return2/tools
# copied beside it, then renamed: a driver that runs the tool meanwhile sees the old file or the new one, never half
cp "$CARGO_TARGET_DIR/release/ferrata_rule_a" $W/out/return2/tools/.ferrata_rule_a.new
mv -f $W/out/return2/tools/.ferrata_rule_a.new $W/out/return2/tools/ferrata_rule_a
( cd $W/out/return2/tools && sha256sum ferrata_rule_a > ferrata_rule_a.sha256 && cat ferrata_rule_a.sha256 )
echo "built from $(git -C "$WT" rev-parse --short HEAD) + working tree: $(git -C "$WT" status --short checkpoint | tr '\n' ' ')"
