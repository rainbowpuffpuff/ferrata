#!/usr/bin/env bash
# Fetch the two upstream source trees that `lez/` and `checkpoint/fidelity/` build against,
# into `upstream/` beside this repository (the path their Cargo manifests use):
#   upstream/lez-v0.4.0-rc1               logos-execution-zone at tag v0.4.0-rc1 (commit 1806e87)
#   upstream/lez-v0.4.0-rc2               logos-execution-zone at tag v0.4.0-rc2 (commit e3edf47;
#                                         lez/scripts/lez-select.sh points lez/ at it)
#   upstream/lez-v0.4.0-rc3               logos-execution-zone at tag v0.4.0-rc3 (commit bafd07b; the same)
#   upstream/lez-v0.4.0                   logos-execution-zone at tag v0.4.0 (commit a255b42; the same; LEZ's release
#                                         of 27 November 2026, on RISC Zero 3.1.0)
#   upstream/lez-v0.4.1                   logos-execution-zone at tag v0.4.1 (commit 3478211; the same; LEZ's release
#                                         of 30 November 2026: zone-bound signatures, the note keystream, LEZ #1175)
#   upstream/logos-blockchain-d480efc6    logos-blockchain at d480efc6bbb48fb493c10fe9afefd84c18a04f02, the revision LEZ pins
# Read-only clones; nothing is sent anywhere.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
up="$(dirname "$here")/upstream"
mkdir -p "$up"

for spec in v0.4.0-rc1:1806e873ea2ac0e1b608aa7cf2f9b6e1fb12db21 v0.4.0-rc2:e3edf47402a82557103ca719b30d0bd2684338d1 \
            v0.4.0-rc3:bafd07be0701398f9bc435f73ab05e9a7936c301 v0.4.0:a255b42c0fc80d1cb219454a3a1f5ec3b5d92115 \
            v0.4.1:347821138182b9daf09b5a8472ef003d959f51b2; do
  tag="${spec%%:*}" commit="${spec#*:}"
  lez="$up/lez-$tag"
  if [ ! -d "$lez/.git" ]; then
    git clone --depth 1 --branch "$tag" https://github.com/logos-blockchain/logos-execution-zone.git "$lez"
  fi
  test "$(git -C "$lez" rev-parse HEAD)" = "$commit" || { echo "unexpected LEZ commit for $tag" >&2; exit 1; }
done

# The full commit LEZ pins (scripts/reproduce/Dockerfile uses the same): an 8-hex prefix is not a pin.
lb_commit=d480efc6bbb48fb493c10fe9afefd84c18a04f02
lb="$up/logos-blockchain-d480efc6"
if [ ! -d "$lb/.git" ]; then
  git init -q "$lb"
  git -C "$lb" remote add origin https://github.com/logos-blockchain/logos-blockchain.git
  git -C "$lb" fetch -q --depth 1 origin "$lb_commit" 2>/dev/null \
    || git -C "$lb" fetch -q origin   # servers that refuse a commit id: fetch all, then check out
  git -C "$lb" checkout -q "$lb_commit"
fi
test "$(git -C "$lb" rev-parse HEAD)" = "$lb_commit" || { echo "unexpected Logos Blockchain commit (want $lb_commit)" >&2; exit 1; }
echo "upstream sources ready in $up"
