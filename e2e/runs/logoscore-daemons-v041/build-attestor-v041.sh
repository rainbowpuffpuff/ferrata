#!/usr/bin/env bash
# ferrata_attestor_module for LEZ v0.4.x zones: the package (dev .lgx) that attestor.sh loads. As
# modules/scripts/check.sh builds a module (stage.sh, a fresh git copy of the module with its staged crates, nix build
# .#lgx of the module's flake), with one difference: the copy's crate builds the feature `lez-0-4-0` by default (blocks
# read as LEZ v0.4.0's, which v0.4.1 keeps; the builder builds a crate's default features, and the committed default
# reads the release candidates' blocks, as modules/scripts/attestor-e2e.sh needs). Nothing else in the copy changes.
#
#   build-attestor-v041.sh OUT      OUT/lgx-ferrata_attestor_module/*.lgx, OUT/build-ferrata_attestor_module/, OUT/source.txt
#
# Environment: NIX_CORES (default 5), the nix and cargo of the machine (as check.sh).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; repo="$(cd "$here/../../.." && pwd)"
OUT=$(realpath -m "${1:?OUT}"); m=ferrata_attestor_module
mkdir -p "$OUT"
cd "$repo"
echo "commit $(git rev-parse HEAD) $(git status --porcelain --untracked-files=no | wc -l) modified tracked files" > "$OUT/source.txt"
FERRATA_COMMIT=$(git rev-parse HEAD) bash modules/scripts/stage.sh "$m" >> "$OUT/source.txt" 2>&1
b="$OUT/build-$m"; rm -rf "$b"; mkdir -p "$b"
tar -C "$repo/modules/$m" --exclude=./out --exclude=./rust-lib/target --exclude=./logos-rust-sdk-src --exclude='./result*' -cf - . | tar -C "$b" -xf -
# The one change: the default features.
grep -q '^default = \[\]$' "$b/rust-lib/Cargo.toml" || { echo "build-attestor-v041.sh: no 'default = []' in rust-lib/Cargo.toml" >&2; exit 2; }
sed -i 's/^default = \[\]$/default = ["lez-0-4-0"]/' "$b/rust-lib/Cargo.toml"
echo "the copy's rust-lib/Cargo.toml: default = [\"lez-0-4-0\"] (the only change)" >> "$OUT/source.txt"
( cd "$b" && git init -q && git add -A
  for c in rust-lib/attestor rust-lib/crates; do [ -d "$c" ] && git add -f "$c"; done
  git add -f rust-lib/Cargo.lock
  if [ ! -f flake.lock ]; then nix flake lock; git add flake.lock; fi )
t0=$(date +%s)
( cd "$b" && nice -n 15 nix build ".#lgx" -o "$OUT/lgx-$m" -L --cores "${NIX_CORES:-5}" --max-jobs 1 ) > "$OUT/build-$m.log" 2>&1
echo "$m built in $(( $(date +%s) - t0 )) s: $(ls "$OUT/lgx-$m"/*.lgx)" | tee -a "$OUT/source.txt"
sha256sum "$OUT/lgx-$m"/*.lgx >> "$OUT/source.txt"
