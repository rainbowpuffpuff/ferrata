#!/usr/bin/env bash
# run022 (wave 3), a copy of sepolia2's rehearse-inbound.sh pointed at run022's build: the public run's inbound leg rehearsed on this PC: LEZ v0.4.1's standalone sequencer
# (real proofs, verified), anvil forking Sepolia, through cli/v040/roundtrip.sh with the hook
# deploy/testnet041/rehearse-inbound-hook.sh of the worktree. Tools: the v0.4.1 round trip's guests and zone tool
# ($V/lezcore041/tools) with this branch's builds of ferrata, ferrata-relayer, seqnet-fund, seqnet-txs and crown-driver
# in their place. Records in the worktree's e2e/runs/NAME/. At most 10 cores, nice 5.
#   rehearse-inbound.sh NAME
set -uo pipefail
NAME="${1:?NAME}"
W=$W; V=$V; WT=$V/wt-testnet041-sepolia
O="$W/out/run022"; T="$W/tmp/run022"
. "$V/env.sh"; export V
export TMPDIR="$T/tmp"; mkdir -p "$TMPDIR"
export CARGO_BUILD_JOBS=10 RAYON_NUM_THREADS=10 NIX_CONFIG=$'cores = 10\nmax-jobs = 1'
TOOLS="$T/rt-tools-$NAME"; rm -rf "$TOOLS"; mkdir -p "$TOOLS"
for f in ci_zone_041 ferrata-e2e release.bin checkpoint_b.bin ferrata_lez.bin ferrata_bridge.bin scripted.bin; do
  install -m 755 "$V/lezcore041/tools/$f" "$TOOLS/$f"
done
for f in ferrata ferrata-relayer seqnet-fund seqnet-txs crown-driver; do install -m 755 "$T/bin/$f" "$TOOLS/$f"; done
( cd "$TOOLS" && sha256sum ./* ) > "$O/raw/rehearse-$NAME-tools.sha256"
export FERRATA_CI_RT_HOOK="$WT/deploy/testnet041/rehearse-inbound-hook.sh"
export REHEARSE_GASDROP_GUEST="$V/stage041/art/gasdrop.bin"
export REHEARSE_KEYS="$W/keys/rehearsal/$NAME/gasdrop"
export FERRATA_V040_RT_TMP="$T/rt-$NAME"
# Ports of their own (another lane may run a local zone on LEZ's defaults, 3040 and 18080).
export FERRATA_LIVE_RPC_PORT=3141 FERRATA_LIVE_BEDROCK_PORT=18141 FERRATA_LIVE_PROOF_THREADS=10
( umask 077; mkdir -p "$W/keys/rehearsal/$NAME" )
echo "rehearse $NAME START $(date -u +%FT%TZ) HEAD $(git -C "$WT" rev-parse --short=8 HEAD)" >> "$O/raw/rehearse-steps.txt"
cd "$WT" && nice -n 5 bash cli/v040/roundtrip.sh "$NAME" "$TOOLS" "$V/bundle-v041/bundle.tar.zst"
rc=$?
echo "rehearse $NAME DONE exit $rc $(date -u +%FT%TZ)" >> "$O/raw/rehearse-steps.txt"
exit $rc
