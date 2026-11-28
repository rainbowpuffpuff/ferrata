#!/usr/bin/env bash
# script/privacy-half.sh and the privacy suite's Ethereum half refuse to pass without the LEZ half's data: no
# FERRATA_PRIVACY_DIR, a directory without scenario.json, and a scenario forge cannot read each stop with their own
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
# Scratch under target/ (ignored by git). forge reads only under ../target/privacy (vault/foundry.toml's
# fs_permissions), so the forge cases use a directory of their own inside it, removed at the end with target/privacy
# itself if this test created it.
created_parent=0
[ -d "$root/target/privacy" ] || { mkdir -p "$root/target/privacy"; created_parent=1; }
case_dir="$root/target/privacy/selftest-$$"
empty_dir="$root/target/privacy-half-selftest-$$"
cleanup() {
  rm -rf "$case_dir" "$empty_dir"
  [ "$created_parent" = 1 ] && rmdir "$root/target/privacy" 2> /dev/null || true
}
trap cleanup EXIT
mkdir -p "$case_dir" "$empty_dir"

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
expect "a directory without scenario.json" 2 "no $empty_dir/scenario.json" env FERRATA_PRIVACY_DIR="$empty_dir" bash "$half"
cd "$root/vault"
expect "the suite with no directory named: skipped" 0 "1 skipped" \
  env -u FERRATA_PRIVACY_DIR forge test --match-contract PrivacySuiteTest
expect "the suite with a named directory without its scenario: fails" 1 "FERRATA_PRIVACY_DIR has no scenario.json" \
  env FERRATA_PRIVACY_DIR="$case_dir" forge test --match-contract PrivacySuiteTest
printf '{}\n' > "$case_dir/scenario.json"
expect "a scenario forge cannot read: fails after the libraries' check" 1 "PrivacySuiteTest failed" \
  env FERRATA_PRIVACY_DIR="$case_dir" bash "$half"
[ ! -e "$case_dir/eth.jsonl" ] || [ ! -s "$case_dir/eth.jsonl" ] ||
  { echo "test-privacy-half: a failed run left transactions in eth.jsonl"; exit 1; }
echo "TEST PRIVACY-HALF OK: no directory, no scenario and an unreadable scenario each refused; the suite skips only when no directory is named"
