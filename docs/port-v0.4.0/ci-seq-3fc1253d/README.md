# GitHub's run of the sequencer workflow on `testnet-041` at `3fc1253d` (run 51419254989, 23 December 2026)

`sequencer.yml` dispatched by the owner on the branch `testnet-041` at `3fc1253d`, 19:29Z to 21:10Z: the run passed,
all eight jobs. Since [`ci-seq-c0be052a`](../ci-seq-c0be052a/README.md) the tree changed in files the sequencer jobs
may read (the relayer, the monitor and the attestor through Logos Core's modules, the mini-app's network session with
Logos modules only, the updater's jobs shared between updaters, checkpoints after the first, the modules' build on
macOS), so that run no longer qualifies them; this one does. Recorded as `ci-seq-c0be052a` was, by
`python3 -I scripts/fetch-ci-run.py 51419254989 docs/port-v0.4.0/ci-seq-3fc1253d sequencer-zone-v040 sequencer-attest-v040 sequencer-roundtrip-v040`
and `gh run download 51419254989 -n <name> -D docs/port-v0.4.0/ci-seq-3fc1253d/artifacts/<name>` for the three records
the v0.4.0 jobs' `Records` step uploaded (read-only calls of GitHub's API): `run.json` holds the run and its eight jobs
with their steps' conclusions; `logs/` the three v0.4.0 jobs' logs as GitHub served them, gzipped; `artifacts/` their
records as uploaded, with the same two kinds of file kept byte for byte in a tar beside them (the attestation record's
`.ssz` files in `beacon-data.tar`, the zone record's `README.md` in `README.tar`); `SHA256SUMS` pins every file.
`python3 -I scripts/verify.py lez040-run-ci` re-checks them (its entry names the branch, `testnet-041`).

| Job (`sequencer.yml`) | Conclusion | What the record shows, re-checked offline |
|---|---|---|
| `sequencer-zone-v040` | success | its 17 steps as `sequencer.yml` writes them at `3fc1253d`, each success but one cache save skipped because an exact entry was present (the gate allows that skip); `check_zone_v040.py` again on the uploaded record, clock 20:00:58Z: the two conditions hold |
| `sequencer-attest-v040` | success | its 20 steps, each success; CI's check stage again on the uploaded record, clock 21:10:33Z: 51 conditions hold; the fresh private attestation (`AttestPrivately`, real proof) applied |
| `sequencer-roundtrip-v040` | success | its 23 steps, each success but one cache save skipped (an exact entry was present); CI's check stage again on the uploaded record, clock 20:27:26Z: 21 conditions hold |

What this run qualifies: `lez040-ci-gates` takes it for these three jobs on a tree whose files each job reads equal
`3fc1253d`'s.

The records' files the run writes differ from the checkout's copies of those paths at `3fc1253d`: the checks above read
this run's records. Dev mode for LEZ's leader proofs, as in every v0.4.0 zone run; the attestation's private
transaction proven for real by LEZ's wallet.

GitHub's logs name the runner's own home directory, which `scripts/scrub_records.py --check-only` reports as home
directories; they are GitHub's bytes, kept as served (pinned), and no path of ours.
