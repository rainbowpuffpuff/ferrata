#!/usr/bin/env bash
# What a node does with blocks whose private transactions were proven with the other RISC Zero version. LEZ's own block application
# (chain_state::apply, which every node runs on every block; through our live-driver's `verify`) over the recorded chains of the two local
# round trips: zone-bridge-v041 (private proofs made with 3.1.0) and zone-bridge-v041-risc0-32 (3.2.0), each by LEZ v0.4.1 as released and
# by LEZ v0.4.1 with the 3.2.0 patch. Local files only, no network.   replay32.sh build|run
set -uo pipefail
. "${ENV:-/dev/null}"; V=${V:?the folder with this tree at wt-risc0-32 and the v0.4.1 bundle's build}; T=${T:?a work folder}; D=$T/tmp/trips-lez32; F=$D/ws/ferrata; R=$D/replay; mkdir -p "$R"
unset RISC0_DEV_MODE
case "$1" in
  build) # live-driver with LEZ v0.4.1 as patched for 3.2.0, in the round trip's tree (lez-select.sh v0.4.1 applied there)
    cd "$F/lez/live/driver" && cargo update -p risc0-zkvm --precise 3.2.0 2>&1 | grep -v "^note" && export CARGO_BUILD_JOBS=8 CARGO_TARGET_DIR=$D/zb/target-lez-v0.4.1
    nice -n 5 cargo build --release --locked 2>&1 | tail -3; cp "$CARGO_TARGET_DIR/release/live-driver" "$R/live-driver-3.2.0"; cp "$V/tmp/sequencer-v0.4.1/bin/live-driver" "$R/live-driver-3.1.0" ;;
  run)
    for run in zone-bridge-v041 zone-bridge-v041-risc0-32; do
      rm -rf "$R/$run"; mkdir -p "$R/$run"; base=$V/wt-risc0-32/e2e/runs/$run
      tar --zstd -xf "$base/lez/session-b/driver-export.tar.zst" -C "$R/$run"
      python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["channel"]["id"].removeprefix("0x"))' "$base/lez/session-a/session-a.json" > "$R/$run/export/channel-id.txt"
      for v in 3.1.0 3.2.0; do
        echo "== chain $run, node on RISC Zero $v"; t0=$(date +%s)
        case $v in 3.1.0) r0=$RISC0_HOME/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu/r0vm ;; *) r0=$T/tmp/risc0-320/r0vm ;; esac
        RISC0_SERVER_PATH=$r0 "$R/live-driver-$v" verify --dir "$R/$run/export" --binary "$D/../trips-ci32/tools/ferrata_lez.bin" --binary "$D/../trips-ci32/tools/ferrata_bridge.bin" 2>&1 | tail -4 | cut -c1-700
        echo "exit ${PIPESTATUS[0]} after $(( $(date +%s) - t0 )) s"
      done
    done; sha256sum "$R"/live-driver-* | sed "s|$R/||" ;;
esac
