#!/usr/bin/env bash
# The v0.4.0 CLI round trip as one CI job runs it (.github/workflows/sequencer.yml, sequencer-roundtrip-v040): the tools
# cli/v040/roundtrip.sh takes, built from this tree; LEZ v0.4.0's bundle (its standalone sequencer and r0vm 3.1.0);
# then the round trip itself. Nothing here edits scripts/ci/ or the tree's manifests: the v0.4.0 builds run in a copy.
#
#   cli/v040/ci-roundtrip.sh tools  TOOLS        every binary cli/v040/roundtrip.sh needs, into TOOLS (and TOOLS/SHA256SUMS);
#                                                in GitHub's jobs restored from the cache for the same inputs (below)
#   cli/v040/ci-roundtrip.sh bundle DIR          checkpoint/attestor/zone-bundle.sh v0.4.0 DIR (DIR/bundle.tar.zst)
#   cli/v040/ci-roundtrip.sh run    NAME TOOLS BUNDLE   cli/v040/roundtrip.sh NAME TOOLS BUNDLE (records in e2e/runs/NAME/)
#   cli/v040/ci-roundtrip.sh check  NAME         scripts/ci/sequencer-roundtrip.sh's check stage on e2e/runs/NAME (its 14 steps
#                                                in order, each ok, and the facts), with FERRATA_CI_LEZ_TAG=v0.4.0
#
# tools builds, as scripts/ci/sequencer-roundtrip.sh's build stage does for the release candidates:
#   - in this tree (its committed rc1 manifests; these do not depend on the zone's LEZ): the release guest and
#     ferrata-e2e (bridge/), the rule (B) guest (checkpoint/, checkpoint_b_31), ci_zone (checkpoint/fidelity, Rust
#     1.98.1, the checked native archives);
#   - in a copy of the tree beside the same upstream sources, with lez/scripts/lez-select.sh v0.4.0: the LEZ programs
#     (lez/scripts/guest-ids.sh --tag v0.4.0: ferrata_lez_040, ferrata_bridge_040, scripted_040, each held to its
#     docs/image-ids.md row by the hook), crown-driver (lez/crown/driver), and the v0.4.0 `ferrata`, `ferrata-relayer`,
#     `seqnet-fund` and `seqnet-txs` (cli/v040/build.sh SRC build).
#   - when the tree has the core piece's v0.4.0 checkpoint (checkpoint/fidelity-lez-0-4-0, checkpoint/methods-lez-0-4-0):
#     ci_zone_040 and the rule (B) guest checkpoint_b_lez040 (the binary whose image id is its docs/image-ids.md row);
#     cli/v040/roundtrip.sh then runs ci_zone_040 through cli/v040/ci-zone-040.sh and the round trip goes on to the
#     release (e2e/runs/v040-roundtrip-2). Without them it stops at the checkpoint journal (e2e/runs/v040-roundtrip-1).
# CI_ZONE_SRC and CHECKPOINT_B_BIN (optional) take a prebuilt ci_zone_040 and checkpoint_b_lez040 instead.
#
# Needs what sequencer.yml's sequencer-roundtrip job installs (Rust 1.93.0 and 1.98.1, Foundry 1.3.6, RISC Zero's homes
# from scripts/ci/install-risc0.sh, scripts/fetch-upstream.sh's sources beside the repository, libpcsclite, protoc,
# zstd). Exit status: the stage's.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
BESIDE="$(cd "$REPO/.." && pwd)"
say() { echo "[ci-roundtrip $(date -u +%T)] $*"; }
die() { echo "ci-roundtrip: $*" >&2; exit 1; }
lez_home() {
  local h
  for h in "${RISC0_HOME_LEZ:-}" "$BESIDE/risc0-home-lez" "$HOME/risc0-home-lez"; do
    [ -n "$h" ] && [ -d "$h" ] && { echo "$h"; return; }
  done
  die "no RISC Zero home with guest Rust 1.91.1 for LEZ (RISC0_HOME_LEZ; scripts/ci/install-risc0.sh)"
}
stage="${1:?usage: cli/v040/ci-roundtrip.sh tools TOOLS | bundle DIR | run NAME TOOLS BUNDLE | check NAME}"; shift

case "$stage" in
  tools)
    TOOLS="$(realpath -m "${1:?TOOLS}")"; mkdir -p "$TOOLS"
    # The builds in this tree are copied from their own target directories (bridge/target, checkpoint/target: the
    # .cargo/config.toml of checkpoint/fidelity and checkpoint/fidelity-lez-0-4-0), as in CI, where nothing sets this.
    unset CARGO_TARGET_DIR
    if [ -n "${CI_ZONE_SRC:-}${CHECKPOINT_B_BIN:-}" ] && { [ -z "${CI_ZONE_SRC:-}" ] || [ -z "${CHECKPOINT_B_BIN:-}" ]; }; then
      die "CI_ZONE_SRC and CHECKPOINT_B_BIN go together (a ci_zone_040 and its checkpoint_b_lez040)"
    fi
    [ -f "$BESIDE/upstream/lez-v0.4.0/Cargo.toml" ] || die "LEZ v0.4.0 is not beside the repository (scripts/fetch-upstream.sh)"
    [ "$(bash "$REPO/lez/scripts/lez-select.sh" --show)" = v0.4.0-rc1 ] || die "the tree's manifests do not point at LEZ v0.4.0-rc1"
    LH="$(lez_home)"
    # In GitHub's jobs: the tools restored from GitHub's cache when the copy's stamp names this job's key
    # (scripts/ci/artifact_cache.py v040-tools: every file of the trees these builds compile and run, the upstream trees,
    # the toolchains, RISC Zero's homes, the system, the environment) and its SHA-256; otherwise built and stamped.
    ART_KEYS="${FERRATA_ARTIFACT_KEYS:-$BESIDE/tmp/artifact-keys}"; ART=v040-tools
    ART_FILE="$(dirname "$TOOLS")/artifact-$ART.tar"
    if [ -z "${CI_ZONE_SRC:-}" ] && [ -f "$ART_KEYS/$ART.key" ] \
         && python3 -I "$REPO/scripts/ci/artifact_cache.py" restore "$ART" "$ART_FILE"; then
      rm -rf "$TOOLS"; mkdir -p "$TOOLS"; tar -xf "$ART_FILE" -C "$TOOLS"
      ( cd "$TOOLS" && sha256sum -c --quiet SHA256SUMS ) || die "the restored tools fail their SHA256SUMS"
      say "tools in $TOOLS: $(ls "$TOOLS" | grep -vc SHA256SUMS) files, restored, not built (key $(cat "$ART_KEYS/$ART.key")):"
      cat "$TOOLS/SHA256SUMS"
      exit 0
    fi
    W="${CI_ROUNDTRIP_WORK:-${RUNNER_TEMP:-$REPO/.scratch}/v040-ci}"
    mkdir -p "$W"
    say "this tree: the release guest and ferrata-e2e; the rule (B) guest; ci_zone"
    ( cd "$REPO/bridge" && env -u RISC0_HOME cargo build --release --locked -p methods \
        && env -u RISC0_HOME cargo build --release --locked -p ferrata-e2e )
    ( cd "$REPO/checkpoint" && env -u RISC0_HOME cargo build --release --locked -p methods )
    vars="$(python3 -I "$REPO/scripts/fetch_native.py" env)"; eval "$vars"
    ( cd "$REPO/checkpoint/fidelity" && cargo +1.98.1 build --release --locked --bin ci_zone )
    find_one() { find "$1" -path '*riscv32im-risc0-zkvm-elf/release/*' -name "$2" -print -quit 2>/dev/null; }
    cp "$REPO/bridge/target/release/ferrata-e2e" "$REPO/checkpoint/target/release/ci_zone" "$TOOLS/"
    rel="$(find_one "$REPO/bridge/target/riscv-guest" release.bin)"; [ -n "$rel" ] || die "release.bin was not built"
    cp "$rel" "$TOOLS/release.bin"
    cpb="$(find_one "$REPO/checkpoint/target/riscv-guest" checkpoint_b.bin)"; [ -n "$cpb" ] || die "checkpoint_b.bin was not built"
    cp "$cpb" "$TOOLS/checkpoint_b.bin"
    rm -f "$TOOLS/ci_zone_040"
    if [ -n "${CI_ZONE_SRC:-}" ] && [ -n "${CHECKPOINT_B_BIN:-}" ]; then
      install -m 755 "$CI_ZONE_SRC" "$TOOLS/ci_zone_040"; install -m 644 "$CHECKPOINT_B_BIN" "$TOOLS/checkpoint_b.bin"
    elif [ -d "$REPO/checkpoint/fidelity-lez-0-4-0" ] && [ -d "$REPO/checkpoint/methods-lez-0-4-0" ]; then
      say "the core piece's v0.4.0 checkpoint: the rule (B) guest checkpoint_b_lez040 and ci_zone_040"
      ( cd "$REPO/checkpoint" && env -u RISC0_HOME cargo build --release --locked -p methods-lez-0-4-0 )
      want="$(python3 -I -c 'import re, sys; m = re.search(r"`checkpoint_b_lez040` \| `(0x[0-9a-f]{64})`", open(sys.argv[1]).read()); print(m.group(1) if m else "")' "$REPO/docs/image-ids.md")"
      [ -n "$want" ] || die "docs/image-ids.md has no checkpoint_b_lez040 row"
      got=""
      while IFS= read -r cand; do
        id="$("$TOOLS/ferrata-e2e" image-id "$cand" 2>/dev/null | grep -o -E '0x[0-9a-f]{64}' | head -n 1)"
        if [ "$id" = "$want" ]; then got="$cand"; break; fi
      done < <(find "$REPO/checkpoint/target/riscv-guest" -path '*riscv32im-risc0-zkvm-elf/release/*' -name '*.bin')
      [ -n "$got" ] || die "no built guest has checkpoint_b_lez040's image id $want"
      cp "$got" "$TOOLS/checkpoint_b.bin"
      # Its .cargo/config.toml puts its builds in checkpoint/target, as checkpoint/fidelity's (ci_zone above).
      ( cd "$REPO/checkpoint/fidelity-lez-0-4-0" && cargo build --release --locked --bin ci_zone_040 )
      cp "$REPO/checkpoint/target/release/ci_zone_040" "$TOOLS/"
    fi

    say "a copy of the tree with LEZ v0.4.0 selected: the LEZ programs, crown-driver, the v0.4.0 CLI"
    SRC="$W/ferrata"; rm -rf "$SRC"; mkdir -p "$SRC"
    git -C "$REPO" archive --format=tar HEAD | tar -x -C "$SRC"
    ln -sfn "$BESIDE/upstream" "$W/upstream"
    ( cd "$SRC/lez" && scripts/lez-select.sh v0.4.0 > /dev/null )
    RISC0_HOME_LEZ="$LH" bash "$SRC/lez/scripts/guest-ids.sh" --tag v0.4.0 --out "$W/guests"
    for g in ferrata_lez:ferrata_lez.bin ferrata_bridge:ferrata_bridge.bin scripted:scripted.bin; do
      got="$(find "$W/guests/bin" -name "${g%%:*}.bin" -print -quit)"; [ -n "$got" ] || die "${g%%:*}.bin was not built"
      cp "$got" "$TOOLS/${g#*:}"
    done
    ( cd "$SRC/lez" && scripts/lez-select.sh v0.4.0 > /dev/null )  # guest-ids.sh selects the tag it found again
    ( cd "$SRC/lez/crown/driver" && RISC0_HOME="$LH" CARGO_TARGET_DIR="$W/target-lez" cargo build --release --locked )
    cp "$W/target-lez/release/crown-driver" "$TOOLS/"
    RISC0_HOME="$LH" CARGO_TARGET_DIR="$W/target-cli" \
      bash "$SRC/cli/v040/build.sh" "$SRC" build --features seqnet --bin seqnet-fund --bin seqnet-txs
    for f in ferrata ferrata-relayer seqnet-fund seqnet-txs; do cp "$W/target-cli/release/$f" "$TOOLS/"; done
    ( cd "$TOOLS" && rm -f SHA256SUMS SHA256SUMS.tmp && sha256sum ./* > SHA256SUMS.tmp && mv SHA256SUMS.tmp SHA256SUMS )
    say "tools in $TOOLS: $(ls "$TOOLS" | grep -vc SHA256SUMS) files, built:"
    cat "$TOOLS/SHA256SUMS"
    if [ -z "${CI_ZONE_SRC:-}" ] && [ -f "$ART_KEYS/$ART.key" ]; then
      tar -C "$TOOLS" --sort=name --owner=0 --group=0 --numeric-owner -cf "$ART_FILE" .
      python3 -I "$REPO/scripts/ci/artifact_cache.py" stamp "$ART" "$ART_FILE"
    fi
    ;;
  bundle)
    DIR="$(realpath -m "${1:?DIR}")"
    ZONE_BUNDLE_JOBS="${ZONE_BUNDLE_JOBS:-4}" bash "$REPO/checkpoint/attestor/zone-bundle.sh" v0.4.0 "$DIR"
    [ -f "$DIR/bundle.tar.zst" ] || die "no $DIR/bundle.tar.zst"
    ;;
  run)
    NAME="${1:?NAME}"; TOOLS="${2:?TOOLS}"; BUNDLE="${3:?BUNDLE}"
    rc=0; bash "$REPO/cli/v040/roundtrip.sh" "$NAME" "$TOOLS" "$BUNDLE" || rc=$?
    # Which copies the run used, built here or restored (each stamp: the cache key, the file's SHA-256, the run that
    # built it): beside the run's records, when the job's cache made them.
    for stamp in "$(dirname "$(realpath -m "$TOOLS")")/artifact-v040-tools.tar.json" "$(realpath -m "$BUNDLE").json"; do
      if [ -f "$stamp" ] && [ -d "$REPO/e2e/runs/$NAME" ]; then
        mkdir -p "$REPO/e2e/runs/$NAME/cache"; cp "$stamp" "$REPO/e2e/runs/$NAME/cache/$(basename "$stamp")"
      fi
    done
    exit "$rc"
    ;;
  check)
    NAME="${1:?NAME}"
    FERRATA_CI_LEZ_TAG=v0.4.0 exec bash "$REPO/scripts/ci/sequencer-roundtrip.sh" "$REPO/e2e/runs/$NAME" check
    ;;
  *) die "unknown stage $stage (tools, bundle, run, check)" ;;
esac
