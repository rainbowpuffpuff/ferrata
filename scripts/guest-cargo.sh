# shellcheck shell=bash
# The cargo a recorded guest build used. Sourced by verify-lez040-ids.sh and reproduce-image-ids.sh.
#
# cargo's version is part of a guest's image id: cargo hashes it into the file names of the proc macros a guest's
# crates load, and scripts/guest-rustc takes those names into the crates' metadata, which names the guest's symbols.
# lez/ pins its cargo (lez/rust-toolchain.toml). checkpoint/ and bridge/ do not: their recorded ids are cargo 1.93.0's
# (seen 22 December 2026: cargo 1.98.1 gives segment_lez040 0xc6438d7e…cbd35 instead of 0xaced869a…9557d).
GUEST_CARGO=1.93.0

# guest_cargo VERSION DIR: makes `cargo` in DIR that version, for this shell and what it starts. It is a change of PATH
# because risc0-build starts the guest's cargo by name and removes RUSTUP_TOOLCHAIN from its environment.
guest_cargo() {
  local want="$1" have bin
  : "${GUEST_CARGO_PATH:=$PATH}"
  PATH="$GUEST_CARGO_PATH"
  have="$(cd "$2" && cargo --version 2>/dev/null | cut -d' ' -f2)"
  [ "$have" != "$want" ] || return 0
  if rustup toolchain list 2>/dev/null | grep -q "^$want-" && bin="$(rustup which --toolchain "$want" cargo 2>/dev/null)"; then
    PATH="$(dirname "$bin"):$PATH"
    return 0
  fi
  echo "the recorded ids are cargo $want's and this is cargo ${have:-(none)}, which gives other ids: rustup toolchain install $want --profile minimal" >&2
  return 1
}
