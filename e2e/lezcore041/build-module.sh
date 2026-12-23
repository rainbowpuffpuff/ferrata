#!/usr/bin/env bash
# ferrata_bridge_module's dev package (.lgx) on LEZ v0.4.1: the calls crate with its feature lez-041, built the way
# modules/scripts/check.sh builds the module's package (stage.py, a fresh git repository holding the module and the
# staged crates, `nix build .#lgx` through logos-module-builder at check.sh's pin), in a copy of the committed tree
# whose manifests are switched to LEZ v0.4.1 as modules/scripts/v040-calls.sh and the desktop's modcheck switch them
# (lez/scripts/lez-select.sh v0.4.1; cli/wallet's and the calls crate's LEZ paths and RISC Zero 3.1.0).
#
#   [TREE=<commit>] [UNTIL=native-tests] e2e/lezcore041/build-module.sh OUT
#
# OUT/src: the copy, beside the repository (its LEZ paths name ../upstream/lez-v0.4.1, which must be there);
# OUT/build: the module's repository for Nix; OUT/lgx-ferrata_bridge_module: the package; OUT/logs: one log a step.
# The calls crate's tests run first, natively, in dev mode (RISC0_DEV_MODE=1, as check.sh's native tests).
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$(mkdir -p "${1:?usage: e2e/lezcore041/build-module.sh OUT}" && cd "$1" && pwd)"
TAG=v0.4.1
BUILDER=github:logos-co/logos-module-builder/5f74cdb3cecacde054c68d72fcc0d2cfe2195900   # check.sh's
L="$OUT/logs"; mkdir -p "$L"
say() { echo "[build-module $(date -u +%T)] $*"; }
run() { local n=$1 t0; shift; t0=$(date +%s); if "$@" > "$L/$n.log" 2>&1; then say "$n: ok ($(( $(date +%s) - t0 )) s)";
        else say "$n: FAILED ($(( $(date +%s) - t0 )) s)"; tail -n 30 "$L/$n.log"; exit 1; fi; }
# The copy sits beside the repository, so that the manifests' ../upstream/ paths resolve as in the repository.
SRC="$(dirname "$REPO")/$(basename "$OUT")-src"
[ -f "$(dirname "$REPO")/upstream/lez-$TAG/Cargo.toml" ] || { echo "LEZ $TAG is not at $(dirname "$REPO")/upstream/lez-$TAG" >&2; exit 1; }
# TREE (default HEAD): another commit of the repository, e.g. `git stash create` for the working tree's tracked files.
COMMIT="$(git -C "$REPO" rev-parse "${TREE:-HEAD}^{commit}")"
rm -rf "$SRC"; mkdir -p "$SRC"
git -C "$REPO" archive "$COMMIT" | tar -x -C "$SRC"
ln -sfn "$SRC" "$OUT/src"
say "the committed tree at $COMMIT copied to $SRC"
M="$SRC/modules/ferrata_bridge_module"
switch() {
  ( cd "$SRC/lez" && bash scripts/lez-select.sh "$TAG" )
  local m
  for m in "$SRC/cli/wallet/Cargo.toml" "$M/rust-lib/calls/Cargo.toml"; do
    sed -i -E "s#upstream/lez-v0\.4\.0-rc1/#upstream/lez-$TAG/#g; s#(risc0-zkvm = \{ version = )\"=3\.0\.5\"#\1\"=3.1.0\"#" "$m"
  done
  # The module links the calls crate with the tag's feature.
  sed -i -E 's#^ferrata-bridge-calls = \{ path = "calls" \}$#ferrata-bridge-calls = { path = "calls", features = ["lez-041"] }#' "$M/rust-lib/Cargo.toml"
  grep -q 'features = \["lez-041"\]' "$M/rust-lib/Cargo.toml"
  grep -n -E 'upstream/lez-|risc0-zkvm' "$SRC/cli/wallet/Cargo.toml" "$M/rust-lib/calls/Cargo.toml" | head -20
}
run switch switch
run stage env FERRATA_LEZ_TAG="$TAG" FERRATA_COMMIT="$COMMIT" python3 -I "$SRC/modules/scripts/stage.py" ferrata_bridge_module
# The SDK the crate links natively (the Nix build stages its own, as check.sh's `sdk` step notes).
run sdk nix build "$BUILDER#rust-sdk-src" -o "$M/logos-rust-sdk-src"
# The lockfile follows the switched manifests (cargo keeps every version it can).
run lockfile bash -c "cd '$M/rust-lib' && cargo metadata --format-version 1 > /dev/null && git -C '$REPO' diff --no-index --stat '$REPO/modules/ferrata_bridge_module/rust-lib/Cargo.lock' Cargo.lock || true"
# ... but not the circuits: left to cargo, risc0-zkvm 3.1.0 takes risc0-circuit-* 4.2.0, whose recursion circuit has another
# allowed control root than r0vm 3.1.0's (its own Cargo.lock: keccak, recursion and rv32im 4.1.0). A succinct receipt from
# r0vm 3.1.0 then fails the module's own check, "receipt was produced for a version of the verifier with parameters digest
# f57f355f... (4.1.0's); expected d6f799c1..." (run bc041-10's release, 23 Dec 2026), and a receipt the module took would be
# neither the relayer's (ferrata-relayer, 4.1.0) nor the vault's Groth16 verifier's (3.1.0). The composite receipts of LEZ's
# private transactions are not checked against that root: they passed either way. Pinned to r0vm 3.1.0's circuits.
pin_circuits() {
  cd "$M/rust-lib"
  local c
  for c in risc0-circuit-keccak risc0-circuit-rv32im risc0-circuit-recursion; do   # keccak 4.2.0 needs recursion 4.2.0: it goes first
    cargo update --offline -p "$c" --precise 4.1.0 || cargo update -p "$c" --precise 4.1.0
  done
  grep -A1 -E '^name = "risc0-(circuit-(recursion|keccak|rv32im)|zkvm)"$' Cargo.lock
  [ "$(grep -A1 -E '^name = "risc0-circuit-(recursion|keccak|rv32im)"$' Cargo.lock | grep -c '^version = "4\.1\.0"$')" = 3 ]
}
run pin-circuits pin_circuits
# -p alone would leave out the feature the root package asks for (resolver 2): named here.
run native-tests bash -c "cd '$M/rust-lib' && RISC0_DEV_MODE=1 cargo test --release --locked -p ferrata-bridge-calls --features lez-041"
if [ "${UNTIL:-}" = native-tests ]; then say "stopped after the native tests (UNTIL=native-tests)"; exit 0; fi
prepare() {
  local B="$OUT/build"
  rm -rf "$B"; mkdir -p "$B"
  tar -C "$M" --exclude=./out --exclude=./rust-lib/target --exclude=./logos-rust-sdk-src --exclude='./result*' -cf - . | tar -C "$B" -xf -
  cd "$B"
  git init -q
  git add -A
  for c in rust-lib/staged rust-lib/upstream; do if [ -d "$c" ]; then git add -f "$c"; fi; done
  git add -f rust-lib/Cargo.lock
  if [ ! -f flake.lock ]; then nix flake lock; git add flake.lock; fi
  git status --short | wc -l
}
run prepare prepare
run lgx bash -c "cd '$OUT/build' && nix build .#lgx -o '$OUT/lgx-ferrata_bridge_module' -L"
( cd "$OUT" && sha256sum lgx-ferrata_bridge_module/*.lgx ) | tee "$OUT/lgx-sha256.txt"
say "done: $OUT/lgx-ferrata_bridge_module (the tree $COMMIT, LEZ $TAG, feature lez-041)"
