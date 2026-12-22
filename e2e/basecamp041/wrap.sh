#!/usr/bin/env bash
# The relayer's Groth16 prover for `release-succinct` jobs (ferrata-relayer --wrap-command, cli/src/relayer.rs
# wrap_release): called as `wrap.sh <dir>/input.json <dir>/proof.json`. It runs RISC Zero's Groth16 prover image for
# risc0-groth16 3.x (the digest out/trips' prove-gpu.sh and the testnet runs use) with <dir> as /mnt: the image reads
# input.json and writes proof.json there. Podman, niced, WRAP_CPUS CPUs (default 5); never pulled (--pull=never: the image
# must be in the user's storage already), no network in the container.
set -euo pipefail
IN="${1:?wrap.sh <dir>/input.json <dir>/proof.json}"; OUT="${2:?wrap.sh <dir>/input.json <dir>/proof.json}"
D="$(cd "$(dirname "$IN")" && pwd)"
[ "$(basename "$IN")" = input.json ] && [ "$(basename "$OUT")" = proof.json ] && [ "$(cd "$(dirname "$OUT")" && pwd)" = "$D" ] \
  || { echo "wrap.sh: <dir>/input.json <dir>/proof.json" >&2; exit 2; }
IMG="${WRAP_IMAGE:-docker.io/risczero/risc0-groth16-prover@sha256:e8c2068fb34bbc41447255aa980a89cbb7d6e5a80c0d66041264431f2a955e47}"
# Podman's storage is the user's: a host that runs its modules with another HOME (Basecamp's test runs) must not make it
# look for the image elsewhere.
export HOME="$(getent passwd "$(id -u)" | cut -d: -f6)"
t0=$(date +%s)
nice -n 15 podman run --rm --pull=never --network none --cpus "${WRAP_CPUS:-5}" -v "$D:/mnt:Z" "$IMG" >&2
echo "wrap.sh: proof.json in $(( $(date +%s) - t0 )) s ($IMG)" >&2
[ -s "$OUT" ]
