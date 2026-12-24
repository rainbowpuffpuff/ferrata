#!/usr/bin/env bash
# relprep-early.sh: the driver's step release-prep, run while the driver waits at owner-gate. Nothing is sent: each
# release is planned with `ferrata release` (its burn's wallet, against the candidate's burn root), proven, checked by
# the vault's verifier (eth_call), and called as the relayer, where the vault must refuse it (BurnRootNotAccepted).
# The driver adopts what this makes: release_files skips a release whose calldata exists, and the early probes are kept
# in RUN/state. Same functions as the running driver (its frozen copy), same config.
set -uo pipefail
H=$W/out/return2
export DRIVER_LIB=1
. "$H/run/driver-20261222T171525Z.sh" "$H/run/public.conf"
CUR=release-prep
say "run early by bin/relprep-early.sh while the driver waits at owner-gate (nothing is sent)"
s_release_prep
say "the early run finished"
