#!/usr/bin/env bash
# CI's bridge round trip (scripts/ci/sequencer-roundtrip.sh, its stages run and summary; the steps in
# scripts/ci/sequencer-roundtrip-hook.sh: the user's deposit, claim, burn and release through the `ferrata` tool, the
# operator's steps through crown-driver) against a LEZ v0.4.x tag's own standalone sequencer (v0.4.0 or v0.4.1, the
# bundle's tag), with this tree's builds of the same tag, and anvil forking Sepolia (nothing is sent to Sepolia: anvil
# keeps every transaction; the sequencer is on loopback).
#
#   cli/v040/roundtrip.sh NAME TOOLS BUNDLE      records in e2e/runs/NAME/
#
# TOOLS, a directory of prebuilt binaries (their sha256s go into the record, tools.sha256):
#   the tag's builds:   ferrata, ferrata-relayer, seqnet-fund, seqnet-txs   cli/v040/build.sh SRC build --features seqnet
#                                                                           --bin seqnet-fund --bin seqnet-txs
#                                                                           (LEZ_TAG=<tag>)
#                       crown-driver                                        lez/crown/driver after lez-select.sh <tag>
#                       ferrata_lez.bin, ferrata_bridge.bin, scripted.bin   lez/scripts/guest-ids.sh --tag <tag>
#                                                                           (v0.4.0: docs/image-ids.md's *_040 rows;
#                                                                           v0.4.1: lez/results/v0.4.1/ids-v0.4.1.tsv)
#   as CI builds them:  ci_zone, ferrata-e2e, release.bin, checkpoint_b.bin (scripts/ci/sequencer-roundtrip.sh build)
#   optional:           attest-monitor, seqnet-chain, bridge-module-call: then, before anvil stops, those clients run
#                       against the same live zone (cli/v040/roundtrip-clients.sh; records in run/clients/)
#   or, for the checkpoint and the release on v0.4.0 or v0.4.1: ci_zone_040 or ci_zone_041 (the core piece's,
#                       checkpoint/fidelity-lez-0-4-0 or -0-4-1) in place of ci_zone, with checkpoint_b.bin the rule
#                       (B) guest checkpoint_b_lez040: then cli/v040/ci-zone-040.sh (v0.4.0) or ci-zone-041.sh (v0.4.1)
#                       is installed as ci_zone (the hook
#                       unchanged) and FERRATA_CI_CHECKPOINT_ROW defaults to checkpoint_b_lez040
# BUNDLE: a LEZ v0.4.0 or v0.4.1 bundle (checkpoint/attestor/zone-bundle.sh <tag>): its sequencer_service_standalone,
# and its r0vm 3.1.0 for LEZ's crates and ferrata-e2e. The vault is built here (forge). FERRATA_CI_CHECKPOINT_ROW names
# the rule (B) guest's docs/image-ids.md row when checkpoint_b.bin is the one built with checkpoint-core's lez-0-4-0
# parser (the default with ci_zone, checkpoint_b_31, reads the release candidates' blocks: with it the round trip stops
# at its checkpoint journal, as ci_zone puts the zone's transactions in v0.4.0-rc1 blocks). The run's LEZ tag is the
# bundle's own (lez-config/lez-tag.txt), passed to scripts/ci/sequencer-roundtrip.sh as FERRATA_CI_LEZ_TAG.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
NAME="${1:?usage: cli/v040/roundtrip.sh NAME TOOLS BUNDLE}"; TOOLS_IN="$(realpath -e "${2:?TOOLS}")"; BUNDLE="$(realpath -e "${3:?BUNDLE}")"
case "$NAME" in *[!A-Za-z0-9._-]*|'') echo "roundtrip: bad NAME" >&2; exit 2 ;; esac
T="${FERRATA_V040_RT_TMP:-$REPO/.scratch/v040-roundtrip}"
say() { echo "[v040-roundtrip $(date -u +%T)] $*"; }
die() { echo "v040-roundtrip: $*" >&2; exit 1; }
mkdir -p "$T/tools" "$T/bin" "$T/bundle"
zone=ci_zone
[ -f "$TOOLS_IN/ci_zone_040" ] && zone=ci_zone_040
[ -f "$TOOLS_IN/ci_zone_041" ] && zone=ci_zone_041
for f in ferrata ferrata-relayer seqnet-fund seqnet-txs crown-driver "$zone" ferrata-e2e release.bin checkpoint_b.bin \
         ferrata_lez.bin ferrata_bridge.bin scripted.bin; do
  [ -f "$TOOLS_IN/$f" ] || die "TOOLS has no $f"
  install -m 755 "$TOOLS_IN/$f" "$T/tools/$f"
done
if [ "$zone" != ci_zone ]; then
  # The core piece's ci_zone for the tag, under the interface the hook calls (cli/v040/ci-zone-040.sh for v0.4.0,
  # cli/v040/ci-zone-041.sh for v0.4.1: each runs the binary of its own tag beside it).
  install -m 755 "$REPO/cli/v040/ci-zone-${zone#ci_zone_}.sh" "$T/tools/ci_zone"
  export FERRATA_CI_CHECKPOINT_ROW="${FERRATA_CI_CHECKPOINT_ROW:-checkpoint_b_lez040}"
else
  rm -f "$T/tools/ci_zone_040" "$T/tools/ci_zone_041"
fi
# Optional, for the other clients run against the same live zone (cli/v040/roundtrip-clients.sh): attest-monitor
# (monitor/attest on v0.4.0), seqnet-chain (cli/v040/build.sh ... --bin seqnet-chain), bridge-module-call (the bridge
# module's calls example, modules/scripts/v040-calls.sh's build).
for f in attest-monitor seqnet-chain bridge-module-call; do
  if [ -f "$TOOLS_IN/$f" ]; then install -m 755 "$TOOLS_IN/$f" "$T/tools/$f"; else rm -f "$T/tools/$f"; fi
done
if [ ! -f "$T/bundle/SHA256SUMS" ]; then zstd -q -d -c "$BUNDLE" | tar -C "$T/bundle" -xf -; fi
( cd "$T/bundle" && sha256sum -c --quiet SHA256SUMS ) || die "the bundle's SHA256SUMS do not hold"
case "$(cat "$T/bundle/lez-config/lez-tag.txt" 2>/dev/null)" in
  "v0.4.0 a255b42c"*) TAG=v0.4.0 ;;
  "v0.4.1 34782113"*) TAG=v0.4.1 ;;
  *) die "the bundle is not LEZ v0.4.0 or v0.4.1 ($(cat "$T/bundle/lez-config/lez-tag.txt" 2>/dev/null))" ;;
esac
# The zone-reading tool and the bundle are of one tag.
case "$zone" in ci_zone_040|ci_zone_041) [ "$zone" = "ci_zone_${TAG//[^0-9]/}" ] || die "TOOLS has $zone but the bundle is LEZ $TAG" ;; esac
[ -f "$REPO/../upstream/lez-$TAG/Cargo.toml" ] || die "LEZ $TAG is not beside the repository (scripts/fetch-upstream.sh; the run's configuration reads its local.json)"
install -m 755 "$T/bundle/bin/sequencer_service_standalone" "$T/bin/sequencer_service_standalone"
sha256sum "$T/bin/sequencer_service_standalone" | cut -d' ' -f1 > "$T/bin/sequencer_service_standalone.sha256"
chmod +x "$T/bundle/bin/r0vm"
"$T/bundle/bin/r0vm" --version | grep -q -E '(^| )3\.1\.0$' || die "the bundle's r0vm is not 3.1.0"
( cd "$T/tools" && sha256sum ./*; echo "sequencer_service_standalone $(cat "$T/bin/sequencer_service_standalone.sha256")" ) > "$T/tools.sha256"

say "the vault (forge)"
( cd "$REPO/vault" && { [ -d lib/risc0-ethereum ] || forge install --no-git foundry-rs/forge-std@v1.10.0 \
    OpenZeppelin/openzeppelin-contracts@v5.4.0 risc0/risc0-ethereum@v3.1.0; } && forge build ) > "$T/vault-build.log" 2>&1 \
  || { tail -n 20 "$T/vault-build.log"; die "the vault did not build"; }

say "the round trip: scripts/ci/sequencer-roundtrip.sh run summary, FERRATA_CI_LEZ_TAG=$TAG"
rc=0
PATH="$T/bundle/bin:$PATH" FERRATA_CI_LEZ_TAG="$TAG" FERRATA_CI_ROUNDTRIP_TMP="$T" CI_RT_AFTER="$REPO/cli/v040/roundtrip-clients.sh" \
  bash "$REPO/scripts/ci/sequencer-roundtrip.sh" "$REPO/e2e/runs/$NAME" run || rc=$?
# The summary whatever the run did (the run stage exits at its first failed step).
FERRATA_CI_LEZ_TAG="$TAG" FERRATA_CI_ROUNDTRIP_TMP="$T" bash "$REPO/scripts/ci/sequencer-roundtrip.sh" "$REPO/e2e/runs/$NAME" summary || true
cp "$T/tools.sha256" "$REPO/e2e/runs/$NAME/tools.sha256"
say "records in e2e/runs/$NAME (exit $rc)"
exit "$rc"
