# GitHub's run of the sequencer workflow on `testnet-041` at `3ddf5c24` (run 50713465336, 21 December 2026)

`sequencer.yml` dispatched by the owner on the branch `testnet-041` at `3ddf5c24` (the public LEZ v0.4.1 testnet run's
records, and `scripts/ci/sequencer-attest.sh` creating its restore directory before the tar, which the scheduled runs
on `main` of 17 to 20 December lacked), 02:19Z to 03:45Z: the run passed, all eight jobs: the three v0.4.0 ones
(`sequencer-zone-v040` and `sequencer-attest-v040` without `continue-on-error`; `sequencer-roundtrip-v040` with it,
shown), `sequencer-attest`, `sequencer-roundtrip`, `sequencer-attest-v041`, `sequencer-roundtrip-v041` and
`sequencer-zone-v041`. Recorded as [`ci-seq-f078d040`](../ci-seq-f078d040/README.md) was, by
`python3 -I scripts/fetch-ci-run.py 50713465336 docs/port-v0.4.0/ci-seq-3ddf5c24 sequencer-zone-v040
sequencer-attest-v040 sequencer-roundtrip-v040` and
`gh run download 50713465336 -n <name> -D docs/port-v0.4.0/ci-seq-3ddf5c24/artifacts/<name>` for the three records the
v0.4.0 jobs' `Records` step uploaded (read-only calls of GitHub's API): `run.json` holds the run and its eight jobs with
their steps' conclusions; `logs/` the three v0.4.0 jobs' logs as GitHub served them, gzipped; `artifacts/` their
records as uploaded, with the same two kinds of file kept byte for byte in a tar beside them as in `ci-seq-f078d040`
(the attestation record's four `.ssz` files in `beacon-data.tar`, the zone record's `README.md` in `README.tar`);
`SHA256SUMS` pins every file. `python3 -I scripts/verify.py lez040-run-ci` re-checks them (its entry names the branch,
`testnet-041`).

| Job (`sequencer.yml`) | Conclusion | What the record shows, re-checked offline |
|---|---|---|
| `sequencer-zone-v040` | success | its 17 steps as `sequencer.yml` writes them at `3ddf5c24`, each success but one cache save skipped because an exact entry was present (the gate allows that skip); `check_zone_v040.py` again on the uploaded record, clock 02:52:58Z: the two conditions hold |
| `sequencer-attest-v040` | success | its 20 steps, each success; CI's check stage again on the uploaded record, clock 03:44:42Z: 51 conditions hold; the fresh private attestation (`AttestPrivately`, real proof) applied |
| `sequencer-roundtrip-v040` | success | its 23 steps, each success but one cache save skipped as above; CI's check stage again on the uploaded record, clock 03:27:59Z: 21 conditions hold |

What this run qualifies: `lez040-ci-gates` takes it for these three jobs on a tree whose files each job reads equal
`3ddf5c24`'s.

The records' files the run writes differ from the checkout's copies of those paths at `3ddf5c24`: the checks above read
this run's records. Dev mode for LEZ's leader proofs, as in every v0.4.0 zone run; the attestation's private
transaction proven for real by LEZ's wallet.

GitHub's logs name the runner's own home directory, which `scripts/scrub_records.py --check-only` reports as home
directories; they are GitHub's bytes, kept as served (pinned), and no path of ours.
