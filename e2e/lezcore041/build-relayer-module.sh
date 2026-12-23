#!/usr/bin/env bash
# ferrata_relayer_module's package (.lgx) on LEZ v0.4.1 and RISC Zero 3.1.0, built the way modules/scripts/check.sh
# builds it (stage-relayer.sh, a fresh git repository holding the module and its vendor/, `nix build .#lgx` through
# the module's own flake), in a copy of the committed tree switched as the `ferrata-relayer` binary is switched for
# LEZ v0.4.1 (cli/v040/build.sh with LEZ_TAG=v0.4.1): lez/ by lez/scripts/lez-select.sh, cli/ and cli/wallet/ to
# upstream/lez-v0.4.1 and risc0-zkvm =3.1.0, the feature lez-041; stage-relayer.sh stages LEZ v0.4.1 beside them.
#
# Why: the relayer checks the release's succinct receipt and the Groth16 receipt it wraps (cli/src/relayer.rs,
# wrap_release). As committed (risc0-zkvm 3.0.5, recursion circuit 4.0.4) it refuses a receipt of r0vm 3.1.0
# ("receipt was produced for a version of the verifier with parameters digest f57f355f..."), and the seal it would
# make carries verifier 3.0.0's selector, which the vault's verifier 3.1.0 refuses (vault/test/Verifier31.t.sol).
# The RISC Zero circuits are pinned to r0vm 3.1.0's (keccak, recursion, rv32im 4.1.0), as in build-module.sh.
#
#   [TREE=<commit>] [UNTIL=prepare] e2e/lezcore041/build-relayer-module.sh OUT
#
# OUT/src: the copy, beside the repository (its LEZ paths name ../upstream/lez-v0.4.1, which must be there);
# OUT/build: the module's repository for Nix; OUT/lgx-ferrata_relayer_module: the package; OUT/logs: one log a step.
# No native tests here (check.sh runs them first): the run that uses the package is its test, and says so.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$(mkdir -p "${1:?usage: e2e/lezcore041/build-relayer-module.sh OUT}" && cd "$1" && pwd)"
TAG=v0.4.1
BUILDER=github:logos-co/logos-module-builder/5f74cdb3cecacde054c68d72fcc0d2cfe2195900   # check.sh's
L="$OUT/logs"; mkdir -p "$L"
say() { echo "[build-relayer-module $(date -u +%T)] $*"; }
run() { local n=$1 t0; shift; t0=$(date +%s); if "$@" > "$L/$n.log" 2>&1; then say "$n: ok ($(( $(date +%s) - t0 )) s)";
        else say "$n: FAILED ($(( $(date +%s) - t0 )) s)"; tail -n 30 "$L/$n.log"; exit 1; fi; }
SRC="$(dirname "$REPO")/$(basename "$OUT")-src"
[ -f "$(dirname "$REPO")/upstream/lez-$TAG/Cargo.toml" ] || { echo "LEZ $TAG is not at $(dirname "$REPO")/upstream/lez-$TAG" >&2; exit 1; }
COMMIT="$(git -C "$REPO" rev-parse "${TREE:-HEAD}^{commit}")"
rm -rf "$SRC"; mkdir -p "$SRC"
git -C "$REPO" archive "$COMMIT" | tar -x -C "$SRC"
ln -sfn "$SRC" "$OUT/src"
say "the committed tree at $COMMIT copied to $SRC"
M="$SRC/modules/ferrata_relayer_module"
switch() {
  ( cd "$SRC/lez" && bash scripts/lez-select.sh "$TAG" )
  local m
  for m in cli/Cargo.toml cli/wallet/Cargo.toml; do
    sed -i -E "s#upstream/lez-v0\.4\.0-rc[0-9]+/#upstream/lez-$TAG/#g; s#(risc0-zkvm = \{ version = )\"=3\.0\.5\"#\1\"=3.1.0\"#" "$SRC/$m"
    if grep -vE '^\s*#' "$SRC/$m" | grep -qE 'upstream/lez-v0\.4\.0-rc[0-9]+/|risc0-zkvm = \{ version = "=3\.0\.5"'; then
      echo "$m still names an rc of LEZ or risc0 3.0.5" >&2; return 1
    fi
  done
  sed -i "s#lez-v0\.4\.0-rc1#lez-$TAG#g" "$SRC/modules/scripts/stage-relayer.sh"
  sed -i -E 's#^ferrata-cli = \{ path = "\.\./vendor/ferrata/cli", default-features = false \}$#ferrata-cli = { path = "../vendor/ferrata/cli", default-features = false, features = ["lez-041"] }#' "$M/rust-lib/calls/Cargo.toml"
  grep -q 'features = \["lez-041"\]' "$M/rust-lib/calls/Cargo.toml" || { echo "the calls crate's ferrata-cli line was not switched" >&2; return 1; }
  grep -n -E 'upstream/lez-|risc0-zkvm|ferrata-cli' "$SRC/cli/Cargo.toml" "$SRC/cli/wallet/Cargo.toml" "$M/rust-lib/calls/Cargo.toml" | head -30
}
run switch switch
run stage env FERRATA_COMMIT="$COMMIT" bash "$SRC/modules/scripts/stage-relayer.sh"
run sdk nix build "$BUILDER#rust-sdk-src" -o "$M/logos-rust-sdk-src"
run lockfile bash -c "cd '$M/rust-lib' && cargo metadata --format-version 1 > /dev/null && git -C '$REPO' diff --no-index --stat '$REPO/modules/ferrata_relayer_module/rust-lib/Cargo.lock' Cargo.lock || true"
pin_circuits() {   # as build-module.sh: keccak first (its 4.2.0 needs recursion 4.2.0)
  cd "$M/rust-lib"
  local c
  for c in risc0-circuit-keccak risc0-circuit-rv32im risc0-circuit-recursion; do
    cargo update --offline -p "$c" --precise 4.1.0 || cargo update -p "$c" --precise 4.1.0
  done
  # risc0-groth16 and risc0-build as in the v0.4.1 lock (cli/lockfiles/Cargo.lock.v0.4.1). cargo metadata takes
  # risc0-groth16 3.0.7, whose Groth16 verifying key is not the one of wrap.sh's prover image and the vault's
  # verifier: the relayer's check of the wrapped receipt then fails ("verification indicates proof is invalid", bc041-11).
  cargo update --offline -p risc0-groth16 --precise 3.0.6 || cargo update -p risc0-groth16 --precise 3.0.6
  cargo update --offline -p risc0-build --precise 3.0.7 || cargo update -p risc0-build --precise 3.0.7
  grep -A1 -E '^name = "risc0-(circuit-(recursion|keccak|rv32im)|zkvm|groth16|build)"$' Cargo.lock
  [ "$(grep -A1 -E '^name = "risc0-circuit-(recursion|keccak|rv32im)"$' Cargo.lock | grep -c '^version = "4\.1\.0"$')" = 3 ] &&
  [ "$(grep -A1 -E '^name = "risc0-zkvm"$' Cargo.lock | grep -c '^version = "3\.1\.0"$')" = 1 ] &&
  diff <(risc0_versions "$REPO/cli/lockfiles/Cargo.lock.v0.4.1") <(risc0_versions Cargo.lock)   # every risc0 crate as in the v0.4.1 lock
}
risc0_versions() { grep -A1 -E '^name = "risc0-[a-z0-9-]+"$' "$1" | grep -v '^--$' | paste - - | sort -u; }
run pin-circuits pin_circuits
prepare() {   # check.sh's prepare_build
  local B="$OUT/build"
  if grep -q ';' "$M/metadata.json"; then echo "metadata.json contains ';'" >&2; return 1; fi
  rm -rf "$B"; mkdir -p "$B"
  tar -C "$M" --exclude=./out --exclude=./rust-lib/target --exclude=./logos-rust-sdk-src --exclude='./result*' -cf - . | tar -C "$B" -xf -
  cd "$B"
  git init -q
  git add -A
  for c in rust-lib/vendor; do if [ -d "$c" ]; then git add -f "$c"; fi; done
  git add -f rust-lib/Cargo.lock
  if [ ! -f flake.lock ]; then nix flake lock; git add flake.lock; fi
  git status --short | wc -l
}
run prepare prepare
if [ "${UNTIL:-}" = prepare ]; then say "stopped after prepare (UNTIL=prepare)"; exit 0; fi
run lgx bash -c "cd '$OUT/build' && nix build .#lgx -o '$OUT/lgx-ferrata_relayer_module' -L"
( cd "$OUT" && sha256sum lgx-ferrata_relayer_module/*.lgx ) | tee "$OUT/lgx-sha256.txt"
say "done: $OUT/lgx-ferrata_relayer_module (the tree $COMMIT, LEZ $TAG, risc0-zkvm 3.1.0, circuits 4.1.0)"
