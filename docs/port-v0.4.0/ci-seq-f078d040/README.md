# GitHub's run of the sequencer workflow on `lez-040-next` at `f078d040` (run 46887990993, 2 December 2026)

`sequencer.yml` dispatched by the owner on the side branch `lez-040-next` at `f078d040` (the integration of 2 December:
LEZ v0.4.1 beside v0.4.0, the built-artifact cache, client build-5), 13:06Z to 14:48Z: the run passed. Its eight jobs:
the three v0.4.0 ones passed (`sequencer-zone-v040` and `sequencer-attest-v040` without `continue-on-error`;
`sequencer-roundtrip-v040` with it, shown), as did `sequencer-attest`, `sequencer-roundtrip`, `sequencer-attest-v041`
and `sequencer-roundtrip-v041`; `sequencer-zone-v041` (informational, `continue-on-error`) failed at its vote step: the
channel accredited one key of four within 902 s of the stakes (the local v0.4.1 vote run passed:
`e2e/runs/zone-v041-vote-1/`). Recorded as [`ci-seq-64a93fdc`](../ci-seq-64a93fdc/README.md) was, by
`python3 -I scripts/fetch-ci-run.py 46887990993 docs/port-v0.4.0/ci-seq-f078d040 sequencer-zone-v040
sequencer-attest-v040 sequencer-roundtrip-v040` and
`gh run download 46887990993 -n <name> -D docs/port-v0.4.0/ci-seq-f078d040/artifacts/<name>` for the three records the
v0.4.0 jobs' `Records` step uploaded (read-only calls of GitHub's API): `run.json` holds the run and its eight jobs with
their steps' conclusions; `logs/` the three v0.4.0 jobs' logs as GitHub served them, gzipped; `artifacts/` their
records as uploaded, with the same two kinds of file kept byte for byte in a tar beside them as in `ci-seq-64a93fdc`;
`SHA256SUMS` pins every file. `python3 -I scripts/verify.py lez040-run-ci` re-checks them (its entry names the branch,
`lez-040-next`).

| Job (`sequencer.yml`) | Conclusion | What the record shows, re-checked offline |
|---|---|---|
| `sequencer-zone-v040` | success | its 17 steps as `sequencer.yml` writes them at `f078d040` (the cache's steps among them), each success; `check_zone_v040.py` again on the uploaded record, clock 14:20:32Z: the two conditions hold |
| `sequencer-attest-v040` | success | its 20 steps, each success; CI's check stage again on the uploaded record, clock 14:48:33Z: 51 conditions hold; the fresh private attestation (`AttestPrivately`, real proof) applied |
| `sequencer-roundtrip-v040` | success | its 23 steps, each success but one cache save skipped because an exact entry was present (the gate allows that skip); CI's check stage again on the uploaded record, clock 14:24:38Z: 21 conditions hold |

What this run qualifies: `lez040-ci-gates` takes it for these three jobs on a tree whose files each job reads equal
`f078d040`'s.

The records' files the run writes differ from the checkout's copies of those paths at `f078d040`: the checks above read
this run's records. Dev mode for LEZ's leader proofs, as in every v0.4.0 zone run; the attestation's private
transaction proven for real by LEZ's wallet.

GitHub's logs name the runner's own home directory, which `scripts/scrub_records.py --check-only` reports as home
directories (one line in each log); they are GitHub's bytes, kept as served (pinned), and no path of ours.
