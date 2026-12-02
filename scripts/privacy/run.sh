#!/usr/bin/env bash
# The privacy suite end to end (proposal B3): the LEZ half (RISC Zero dev mode), the Ethereum half
# (Foundry, mock verifier), then the gate, the adversary, the field table and the recovery check.
# With real proofs (a GPU, RISC Zero's Groth16 verifier): scripts/privacy/real.sh, docs/privacy/real/.
#
#   scripts/privacy/run.sh [OUT_DIR]        # from anywhere; OUT_DIR defaults to the published copy of the LEZ tag
#                                           # lez/ is selected on: docs/privacy/generated-v0.4.0 on v0.4.0,
#                                           # docs/privacy/generated-v0.4.1 on v0.4.1 (lez/scripts/lez-select.sh;
#                                           # the first v0.4.1 run creates it), docs/privacy/generated on the
#                                           # release candidates
#
# Needs what lez/ and vault/ need (RISC0_HOME for lez/, Foundry; vault/script/privacy-half.sh installs vault/lib where
# it is absent). The raw
# data (about 4 MB) goes to target/privacy/ (FERRATA_PRIVACY_DIR overrides) and is not committed.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
export FERRATA_PRIVACY_DIR="${FERRATA_PRIVACY_DIR:-$root/target/privacy}"
if [ -n "${FERRATA_PRIVACY_SHAPE:-}" ] && [ "$FERRATA_PRIVACY_SHAPE" != bare ] && [ -z "${1:-}" ]; then
  # A run in LEZ's wallet shape does not repeat byte for byte: it must not land on a published copy.
  echo "run.sh: FERRATA_PRIVACY_SHAPE=$FERRATA_PRIVACY_SHAPE needs an OUT_DIR (the published tables are the bare shape's)" >&2
  exit 2
fi
tables="$root/docs/privacy/generated"
case "$("$root/lez/scripts/lez-select.sh" --show)" in
  v0.4.0) tables="$root/docs/privacy/generated-v0.4.0" ;;
  # v0.4.1 changes no transaction layout (LEZ #1165 keys the note keystream by the commitment, #1168 binds
  # signatures to the zone: values, not shapes), so the suite runs unchanged; its tables differ from v0.4.0's
  # (every ciphertext and signature), so it publishes to a copy of its own, which the first run creates.
  v0.4.1) tables="$root/docs/privacy/generated-v0.4.1" ;;
esac
out="${1:-$tables}"
rm -f "$FERRATA_PRIVACY_DIR"/{lez.json,scenario.json,truth.json,eth.jsonl}
(cd "$root/lez" && RISC0_DEV_MODE=1 cargo test -p harness --locked --test privacy_suite -- --nocapture)
bash "$root/vault/script/privacy-half.sh"  # the vault's half: its libraries as vault/lib.lock pins them, eth.jsonl required
python3 -I "$root/scripts/privacy/adversary.py" "$FERRATA_PRIVACY_DIR" "$out"
