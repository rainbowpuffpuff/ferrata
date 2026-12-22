#!/usr/bin/env bash
# idl/spel-v2/run.sh's two steps against another tree of SPEL's LEZ v0.4 line (logos-co/spel PR #301 at a later head),
# to see whether what run.sh shows at c90ca0b still holds there (RFP-021 U.4, RFP-022 U.4). On the build box, with the
# tree exported beside the repository (git archive of the head into upstream/spel-<rev>):
#   mrun --put ../upstream/spel-<rev> --put ../upstream/lez-v0.4.0-rc3 -- 'bash idl/spel-v2/run-at.sh <rev>'
# A second argument names another LEZ tree beside the repository (upstream/<LEZ>; default lez-v0.4.0-rc3, the tag
# SPEL's head pins) that `lee_core` is patched to, for SPEL on another LEZ release; for LEZ v0.4.0 (a255b42c, a
# `git archive` with the commit in its COMMIT file):
#   mrun --put ../upstream/spel-f739d8a --put ../upstream/lez-a255b42c -- 'bash idl/spel-v2/run-at.sh f739d8a lez-a255b42c'
# Its outputs are named with the tree (at-<rev>-<LEZ>/, spel-v2-<rev>-<LEZ>.txt); the default tree's keep their names.
# 1. SPEL as that head has it: the programs' IDLs generated, compared with the hand-written ones, the vectors decoded,
#    the bridge's generation expected to fail on the tuple in BridgeMessage::Spend.
# 2. That head with patches/spel-c90ca0b-idl-gen-tuples.patch applied (it must apply), the bridge's IDL compared.
# 3. Only for a released SPEL (REV a tag, v0.8.1): SPEL as released, unpatched, on a copy of the bridge's wire crate whose one tuple has a name:
#    `fees: Vec<(Root, u128)>` reads `fees: Vec<FeeShare>`, and `pub struct FeeShare(pub Root, pub u128);` follows the
#    file. Borsh writes a tuple struct's fields in order, as it writes the tuple, so the messages are the same bytes; the
#    IDL is compared with the hand-written one and decodes every committed vector, which `lez/bridge-wire` itself wrote.
#    The program's own source keeps the tuple (naming it there would move the bridge's image id). Written to
#    at-<rev>.../named/ferrata_bridge.idl-v2.json.
# RECORDED=FILE: steps 1 and 3 also decode a file of recorded messages (scripts/idl-messages-testnet041.py's: every
# message a transaction sent to the two programs on the public LEZ testnet).
# The runner (src/main.rs) is the one run.sh builds, copied into a scratch crate whose dependency points at the given
# tree; where that head's GenOptions takes `message: Option<String>` and `states: Vec<String>` (from 79594580), the
# copy's options are written that way, nothing else changed. Its Cargo.lock is resolved afresh (not --locked) and kept
# beside the record as at-<rev>/cargo-lock-resolved.txt. Writes idl/generated/spel-v2-<rev>.txt.
set -euo pipefail
[ -z "${RECORDED:-}" ] || RECORDED="$(realpath "$RECORDED")"
REV="${1:?usage: run-at.sh REV [LEZ] (upstream/spel-REV and upstream/LEZ beside the repository)}"
LEZ="${2:-lez-v0.4.0-rc3}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
UP="$(cd "$REPO/../upstream" && pwd)"
SPEL="$UP/spel-$REV"
[ -d "$SPEL/spel-framework-core" ] || { echo "run-at.sh: no SPEL tree at $SPEL" >&2; exit 1; }
[ -f "$UP/$LEZ/lee/state_machine/core/Cargo.toml" ] || { echo "run-at.sh: no LEZ tree at $UP/$LEZ" >&2; exit 1; }
LEZ_COMMIT="$(cat "$UP/$LEZ/COMMIT" 2>/dev/null || git -C "$UP/$LEZ" rev-parse HEAD 2>/dev/null || echo 'commit not known')"
SUF=""; [ "$LEZ" = lez-v0.4.0-rc3 ] || SUF="-$LEZ"
OUT="$REPO/idl/generated/at-$REV$SUF"
LOG="$REPO/idl/generated/spel-v2-$REV$SUF.txt"
mkdir -p "$OUT"
crate() { # DIR SPEL_TREE: the runner as a crate against SPEL_TREE
  rm -rf "$1"; mkdir -p "$1"
  cp -r "$HERE/src" "$1/"
  sed -e "s#\.\./\.\./\.\./upstream/spel-c90ca0b/#$2/#" -e "s#\.\./\.\./\.\./upstream/lez-v0\.4\.0-rc3/#$UP/$LEZ/#" \
      -e "s#\.\./\.\./\.\./upstream/#$UP/#" "$HERE/Cargo.toml" > "$1/Cargo.toml"
  grep -q "$UP/$LEZ/lee/state_machine/core" "$1/Cargo.toml" || { echo "run-at.sh: lee_core not patched to $LEZ" >&2; exit 1; }
  if grep -q "pub states: Vec<String>" "$2/spel-framework-core/src/idl_gen.rs"; then
    python3 -I - "$1/src/main.rs" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1]); s = p.read_text()
old = "            message: p.message.to_string(),\n            state: Some((*state).to_string()),\n"
new = "            message: Some(p.message.to_string()),\n            states: vec![(*state).to_string()],\n"
assert old in s, "the runner's GenOptions changed: adapt run-at.sh"
p.write_text(s.replace(old, new))
PY
  fi
}
T="$HERE/target/at-$REV$SUF"
case "$REV" in v[0-9]*) RELEASED=1; WHICH="$REV (released, commit $(git -C "$SPEL" rev-parse HEAD 2>/dev/null || cat "$SPEL/COMMIT"))";; *) RELEASED=; WHICH="PR #301 at $REV";; esac
{
  echo "# idl/spel-v2/run-at.sh: SPEL $WHICH (LEZ $(grep -o 'tag = "[^"]*"' "$SPEL/spel-cli/Cargo.toml" | head -1)) on Ferrata ${FERRATA_REV:-$(git -C "$REPO" rev-parse --short=8 HEAD 2>/dev/null || echo '(tree not named)')}"
  echo "# lee_core patched to upstream/$LEZ (LEZ commit $LEZ_COMMIT)"
  echo "## 1. SPEL as $REV has it"
} > "$LOG"
crate "$T/as-is" "$SPEL"
( cd "$T/as-is" && CARGO_TARGET_DIR="$HERE/target" FERRATA_REPO="$REPO" cargo run -q -- "$OUT" ${RECORDED:+"$RECORDED"} --expect-generation-failure ferrata_bridge ) 2>&1 | tee -a "$LOG"
echo "## 2. SPEL $REV with patches/spel-c90ca0b-idl-gen-tuples.patch" | tee -a "$LOG"
rm -rf "$SPEL-tuples"; cp -r "$SPEL" "$SPEL-tuples"
patch -s -d "$SPEL-tuples" -p1 < "$HERE/patches/spel-c90ca0b-idl-gen-tuples.patch"
crate "$T/tuples" "$SPEL-tuples"
( cd "$T/tuples" && CARGO_TARGET_DIR="$HERE/target" FERRATA_REPO="$REPO" cargo run -q -- "$OUT" --only ferrata_bridge ) 2>&1 | tee -a "$LOG"
if [ -n "$RELEASED" ]; then
echo "## 3. SPEL $REV as released, on the bridge's wire crate with its tuple named" | tee -a "$LOG"
NAMED="$T/bridge-wire-named"
rm -rf "$NAMED"; mkdir -p "$NAMED"; cp -r "$REPO/lez/bridge-wire/." "$NAMED/"
python3 -I - "$NAMED" "$REPO/lez/bridge-wire" <<'PY' | tee -a "$LOG"
import pathlib, re, sys
new_dir, old_dir = map(pathlib.Path, sys.argv[1:])
manifest = new_dir / "Cargo.toml"  # the copy's path dependencies, from where the original names them
manifest.write_text(re.sub(r'path = "([^"]+)"', lambda m: f'path = "{(old_dir / m[1]).resolve()}"', manifest.read_text()))
p = new_dir / "src/lib.rs"; s = p.read_text()
old, new = "Vec<(Root, u128)>", "Vec<FeeShare>"
assert s.count(old) == 1, f"{s.count(old)} uses of {old}: adapt run-at.sh"
assert "FeeShare" not in s, "the wire crate names FeeShare itself: step 3 is not needed"
struct = ("\n/// A fee's account and its amount.\n"
          "#[derive(borsh::BorshSerialize, borsh::BorshDeserialize, Clone, Debug, PartialEq, Eq)]\n"
          "pub struct FeeShare(pub Root, pub u128);\n")
p.write_text(s.replace(old, new) + struct)
print(f"  the copy differs from lez/bridge-wire in one use ({old} -> {new}) and the struct it names")
PY
mkdir -p "$OUT/named"
( cd "$T/as-is" && CARGO_TARGET_DIR="$HERE/target" FERRATA_REPO="$REPO" cargo run -q -- "$OUT/named" ${RECORDED:+"$RECORDED"} --only ferrata_bridge --crate-dir "$NAMED" ) 2>&1 | tee -a "$LOG"
fi
cp "$T/as-is/Cargo.lock" "$OUT/cargo-lock-resolved.txt" 2>/dev/null || true  # not *Cargo.lock: no manifest beside it
echo "spel-v2 run at $REV: done" | tee -a "$LOG"
