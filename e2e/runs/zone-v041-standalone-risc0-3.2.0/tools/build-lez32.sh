#!/usr/bin/env bash
# LEZ v0.4.1 with RISC Zero 3.2.0 in its host crates only: the committed program binaries (artifacts/, image ids) are untouched.
# A copy of the tree and of the v0.4.1 build's objects; nothing of upstream/ or bundle-v041/ is changed. Local, nothing is sent.
set -euo pipefail
. "${ENV:-/dev/null}"; V=${V:?the folder with upstream/lez-v0.4.1, bundle-v041 and this tree at wt-risc0-32}; T=${T:?a work folder}; D=$T/tmp/trips-lez32; L=$D/lez
mkdir -p "$D"; [ -d "$L" ] || cp -a --reflink=auto "$V/upstream/lez-v0.4.1" "$L"
for t in target target-standalone; do [ -d "$D/$t" ] || cp -a --reflink=auto "$V/bundle-v041/$t" "$D/$t"; done
cd "$L"; git checkout -q -- Cargo.toml Cargo.lock; sha256sum $(git ls-files 'artifacts/*.bin') > "$D/artifacts.before"
sed -i 's/^risc0-zkvm = { version = "3.1.0"/risc0-zkvm = { version = "3.2.0"/; s/^risc0-build = "3.0.7"/risc0-build = "3.0.8"/' Cargo.toml
cargo update -p risc0-zkvm --precise 3.2.0 2>&1 | tail -30
git diff --stat; git diff Cargo.toml; git diff Cargo.lock | grep '^[-+]' | grep -v '^[-+]checksum\|^+++\|^---' | head -60
export CARGO_BUILD_JOBS=8 CARGO_INCREMENTAL=0
date -u +START_%T
CARGO_TARGET_DIR=$D/target-standalone nice -n 10 cargo build --release --locked -p sequencer_service --features standalone 2>&1 | tail -4
CARGO_TARGET_DIR=$D/target nice -n 10 cargo build --release --locked -p wallet --bins 2>&1 | tail -4
sha256sum $(git ls-files 'artifacts/*.bin') | diff - "$D/artifacts.before" && echo "program binaries unchanged"
ls -la "$D/target-standalone/release/sequencer_service" "$D/target/release/wallet"; date -u +DONE_%T
