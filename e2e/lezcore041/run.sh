#!/usr/bin/env bash
# The private claim and burn through Logos Core's lez_core on LEZ v0.4.1 with real proofs (e2e/lezcore041/hook.sh,
# README.md there): the round trip's tools and the module's package built from this tree, then the run.
# Needs what cli/v040/ci-roundtrip.sh needs (the upstream sources beside the repository, RISC Zero's homes, Foundry,
# Rust), and Nix with flakes for the module's package.
#
#   e2e/lezcore041/run.sh tools  WORK    cli/v040/ci-roundtrip.sh tools for v0.4.1 into WORK/tools, and WORK/seqnet-chain
#                                        (outside TOOLS: there cli/v040/roundtrip-clients.sh would run its own clients),
#                                        built in the same copy of the tree with LEZ v0.4.1 selected (cli/v040/build.sh)
#   e2e/lezcore041/run.sh module WORK    ferrata_bridge_module's package on v0.4.1 into WORK/lezcore041-module (build-module.sh)
#   e2e/lezcore041/run.sh run NAME WORK BUNDLE LOGOSCTL PR_LGX MAIN_LGX
#                                        cli/v040/ci-roundtrip.sh run with this hook: records in e2e/runs/NAME/. BUNDLE: a
#                                        LEZ v0.4.1 bundle (checkpoint/attestor/zone-bundle.sh v0.4.1); LOGOSCTL: logosctl
#                                        (logos-logoscore-cli at modules/scripts/check.sh's pin); PR_LGX and MAIN_LGX: the
#                                        directories `nix build <lez_core>#lgx` made for the pull request and for main
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
export FERRATA_CI_LEZ_TAG=v0.4.1
say() { echo "[lezcore041 $(date -u +%T)] $*"; }
case "${1:-}" in
  tools)
    W="$(realpath -m "${2:?WORK}")"; mkdir -p "$W"
    CI_ROUNDTRIP_WORK="$W/ci-work" bash "$REPO/cli/v040/ci-roundtrip.sh" tools "$W/tools"
    SRC="$W/ci-work/ferrata"
    LH="${RISC0_HOME_LEZ:?RISC0_HOME_LEZ (the RISC Zero home for LEZ: scripts/ci/install-risc0.sh)}"
    say "seqnet-chain (the chain service) in the same copy, LEZ v0.4.1 selected"
    LEZ_TAG=v0.4.1 RISC0_HOME="$LH" CARGO_TARGET_DIR="$W/ci-work/target-cli" \
      bash "$SRC/cli/v040/build.sh" "$SRC" build --features seqnet --bin seqnet-chain
    install -m 755 "$W/ci-work/target-cli/release/seqnet-chain" "$W/seqnet-chain"
    sha256sum "$W/seqnet-chain"
    ;;
  module)
    W="$(realpath -m "${2:?WORK}")"
    bash "$HERE/build-module.sh" "$W/lezcore041-module"
    ;;
  run)
    NAME="${2:?NAME}"; W="$(realpath -m "${3:?WORK}")"; BUNDLE="${4:?BUNDLE}"
    export LEZCORE_LOGOSCTL="$(realpath -e "${5:?LOGOSCTL}")" LEZCORE_PR_LGX="$(realpath -e "${6:?PR_LGX}")" \
      LEZCORE_MAIN_LGX="$(realpath -e "${7:?MAIN_LGX}")" LEZCORE_MODULE_LGX="$(realpath -e "$W/lezcore041-module/lgx-ferrata_bridge_module")"
    # Logos Core's sockets: a short directory (a Unix socket path holds 107 bytes).
    export LEZCORE_SOCKETS="${LEZCORE_SOCKETS:-$HOME/lz41s}"
    export FERRATA_CI_RT_HOOK="$HERE/hook.sh" LEZCORE_SEQNET_CHAIN="$(realpath -e "$W/seqnet-chain")"
    [ ! -e "$W/tools/seqnet-chain" ] || { echo "lezcore041: WORK/tools holds seqnet-chain (the after-clients would run it)" >&2; exit 1; }
    say "the run $NAME: LEZ v0.4.1's standalone sequencer, the hook e2e/lezcore041/hook.sh"
    bash "$REPO/cli/v040/ci-roundtrip.sh" run "$NAME" "$W/tools" "$BUNDLE"
    ;;
  *) sed -n '2,15p' "$0"; exit 2 ;;
esac
