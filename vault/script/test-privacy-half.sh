#!/usr/bin/env bash
# script/privacy-half.sh and the privacy suite's Ethereum half refuse to pass without the LEZ half's data: no
# FERRATA_PRIVACY_DIR, a directory outside target/privacy (where forge may not read), a directory without scenario.json,
# a scenario forge cannot read, and a forge that exits 0 without writing over a stale eth.jsonl each stop with their own
# reason; PrivacySuiteTest skips only when no directory is named (a checkout where the LEZ half never ran), and fails
# when the named directory holds no scenario (before 28 November 2026 it skipped there too, so a LEZ half that wrote
# nothing passed as a skipped Ethereum half). The suite's passing run needs the LEZ half's scenario (about 4 MB, not
# committed): CI's privacy jobs run it through scripts/privacy/run.sh.
#
#   vault/script/test-privacy-half.sh        needs forge (Foundry 1.3.6, solc 0.8.26), python3; vault/lib as pinned
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
export PATH="$HOME/.foundry/bin:$PATH" FOUNDRY_DISABLE_NIGHTLY_WARNING=1
half="$root/vault/script/privacy-half.sh"
# Scratch under target/ (ignored by git), every directory made here by mktemp, so the cleanup removes only what this
# run created. forge reads only under ../target/privacy (vault/foundry.toml's fs_permissions): the forge cases live in
# a directory of their own inside it, and target/privacy and target are removed at the end if this run created them.
# A privacy run's own data in target/privacy (scripts/privacy/run.sh's default) is never read or written: the one case
# that would (the suite with no directory named reads target/privacy) is left out while a scenario is there.
created_target=0 created_parent=0 case_dir="" outside_dir="" fake_bin="" fake_root=""
cleanup() { # only what this run made: the mktemp directories recorded so far, then the parents it created, if empty
  local d
  for d in "$case_dir" "$outside_dir" "$fake_bin" "$fake_root"; do [ -z "$d" ] || rm -rf "$d"; done
  [ "$created_parent" = 1 ] && rmdir "$root/target/privacy" 2> /dev/null || true
  [ "$created_target" = 1 ] && rmdir "$root/target" 2> /dev/null || true
}
trap cleanup EXIT
[ -d "$root/target" ] || created_target=1
[ -d "$root/target/privacy" ] || { mkdir -p "$root/target/privacy"; created_parent=1; }
case_dir="$(mktemp -d "$root/target/privacy/selftest.XXXXXX")"
outside_dir="$(mktemp -d "$root/target/privacy-half-selftest.XXXXXX")"
fake_bin="$(mktemp -d "$root/target/privacy-half-forge.XXXXXX")"
fake_root="$(mktemp -d "$root/target/privacy-half-root.XXXXXX")"

expect() { # NAME CODE SUBSTRING COMMAND...: the command exits CODE and prints SUBSTRING
  local name="$1" code="$2" want="$3" out got
  shift 3
  if out="$("$@" 2>&1)"; then got=0; else got=$?; fi
  if [ "$got" != "$code" ] || [[ "$out" != *"$want"* ]]; then
    echo "$out" | tail -15
    echo "test-privacy-half: $name: expected exit $code with '$want', got exit $got"
    exit 1
  fi
  echo "  $name: exit $got, '$want'"
}

expect "no directory named" 2 "FERRATA_PRIVACY_DIR is not set" env -u FERRATA_PRIVACY_DIR bash "$half"
expect "a directory that does not exist" 2 "is not a directory" env FERRATA_PRIVACY_DIR="$case_dir/absent" bash "$half"
printf '{}\n' > "$outside_dir/scenario.json"
expect "a directory outside target/privacy" 2 "outside $root/target/privacy" \
  env FERRATA_PRIVACY_DIR="$outside_dir" bash "$half"
# A copy of the script in a root whose target/privacy is a link to a directory elsewhere: refused before forge.
mkdir -p "$fake_root/vault/script" "$fake_root/target" "$fake_root/elsewhere/sub"
cp "$half" "$fake_root/vault/script/" && ln -s "$fake_root/elsewhere" "$fake_root/target/privacy"
printf '{}\n' > "$fake_root/elsewhere/sub/scenario.json"
expect "target/privacy a link elsewhere" 2 "is outside" \
  env FERRATA_PRIVACY_DIR="$fake_root/target/privacy/sub" FORGE=/nonexistent-forge bash "$fake_root/vault/script/privacy-half.sh"
expect "a directory without scenario.json" 2 "no $(cd "$case_dir" && pwd -P)/scenario.json" \
  env FERRATA_PRIVACY_DIR="$case_dir" bash "$half"
cd "$root/vault"
if [ -e "$root/target/privacy/scenario.json" ]; then
  echo "  the suite with no directory named: not run (target/privacy holds a privacy run's scenario, which it would read" \
    "and whose eth.jsonl it would rewrite)"
else
  expect "the suite with no directory named: skipped" 0 "1 skipped" \
    env -u FERRATA_PRIVACY_DIR forge test --match-contract PrivacySuiteTest
fi
expect "the suite with a named directory without its scenario: fails" 1 "FERRATA_PRIVACY_DIR has no scenario.json" \
  env FERRATA_PRIVACY_DIR="$case_dir" forge test --match-contract PrivacySuiteTest
printf '{}\n' > "$case_dir/scenario.json"
expect "a scenario forge cannot read: fails after the libraries' check" 1 "PrivacySuiteTest failed" \
  env FERRATA_PRIVACY_DIR="$case_dir" bash "$half"
[ ! -s "$case_dir/eth.jsonl" ] || { echo "test-privacy-half: a failed run left transactions in eth.jsonl"; exit 1; }
# A forge that exits 0 and writes nothing, over an eth.jsonl an earlier run left: the old output is removed first, so
# the run is refused for writing none (a relative DIR, taken from where the script runs, also reaches it).
printf '#!/bin/sh\nexit 0\n' > "$fake_bin/forge" && chmod 755 "$fake_bin/forge"
printf 'a stale transaction\n' > "$case_dir/eth.jsonl"
cd "$root"
expect "a forge that writes nothing, over a stale eth.jsonl" 1 "the suite wrote no" \
  env FERRATA_PRIVACY_DIR="target/privacy/$(basename "$case_dir")" FORGE="$fake_bin/forge" bash "$half"
[ ! -e "$case_dir/eth.jsonl" ] || { echo "test-privacy-half: the stale eth.jsonl was kept"; exit 1; }
echo "TEST PRIVACY-HALF OK: no directory, a missing one, one outside target/privacy, a linked target/privacy, no scenario," \
  "an unreadable scenario and a forge writing nothing over stale output each refused; the suite skips only when no" \
  "directory is named"
