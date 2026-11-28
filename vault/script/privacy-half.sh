#!/usr/bin/env bash
# The privacy suite's Ethereum half (test/PrivacySuite.t.sol) as CI runs it, wherever it runs: GitHub's runner, a
# build box or a laptop replaying CI's job. scripts/privacy/run.sh calls it after the LEZ half
# (lez/harness/tests/privacy_suite.rs) has written its scenario.
#
#   FERRATA_PRIVACY_DIR=DIR vault/script/privacy-half.sh
#
# 1. DIR must be named and hold the LEZ half's scenario.json: the suite then fails, never skips, when it cannot read it
#    (PrivacySuite.t.sol refuses a named directory without the scenario).
# 2. The vault's libraries: installed where they are absent (`forge install --no-git` of the tags vault/lib.lock
#    names, the same command as CI's own step) and every tree held to vault/lib.lock's hash, also when CI's cache
#    restored them (scripts/vault_libs.py install).
# 3. forge test --match-contract PrivacySuiteTest, then DIR/eth.jsonl must exist and hold one line per transaction.
#
# Exit 0: the suite passed and wrote DIR/eth.jsonl; 1: forge, the libraries or the output failed; 2: usage (no DIR, no
# scenario, no forge). Foundry 1.3.6 with solc 0.8.26: vault/foundry.toml keeps forge offline, so on a machine without
# that solc run once with FOUNDRY_OFFLINE=false (CI's jobs set it).
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
export PATH="$HOME/.foundry/bin:$PATH" FOUNDRY_DISABLE_NIGHTLY_WARNING=1
dir="${FERRATA_PRIVACY_DIR:-}"
[ -n "$dir" ] || { echo "privacy-half: FERRATA_PRIVACY_DIR is not set (scripts/privacy/run.sh exports it)" >&2; exit 2; }
[ -s "$dir/scenario.json" ] || {
  echo "privacy-half: no $dir/scenario.json: the LEZ half writes it (scripts/privacy/run.sh runs it first)" >&2; exit 2; }
command -v forge > /dev/null || { echo "privacy-half: forge is not on PATH (Foundry 1.3.6)" >&2; exit 2; }
python3 -I "$root/scripts/vault_libs.py" install || {
  echo "privacy-half: the vault's libraries are not the trees vault/lib.lock pins" >&2; exit 1; }
rm -f "$dir/eth.jsonl"
(cd "$root/vault" && forge test --match-contract PrivacySuiteTest -vv) || {
  echo "privacy-half: forge test --match-contract PrivacySuiteTest failed (a missing solc 0.8.26: FOUNDRY_OFFLINE=false)" >&2
  exit 1; }
[ -s "$dir/eth.jsonl" ] || { echo "privacy-half: the suite wrote no $dir/eth.jsonl" >&2; exit 1; }
echo "privacy-half: $(wc -l < "$dir/eth.jsonl") transactions in $dir/eth.jsonl"
