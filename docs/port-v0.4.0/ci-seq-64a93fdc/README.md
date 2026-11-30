# GitHub's run of the sequencer workflow on `lez-040-next` at `64a93fdc` (run 46480314903, 30 November 2026)

`sequencer.yml` dispatched by the owner on the side branch `lez-040-next` at `64a93fdc` (the integration of 30 November:
the security fixes C-2..C-8, R.4's exits vault, the rule (A) proof, the lez_core build), 18:04Z to 19:30Z: all five jobs passed, the three v0.4.0 ones among
them (`sequencer-zone-v040` and `sequencer-attest-v040` without `continue-on-error`; `sequencer-roundtrip-v040` with
it, shown, and now on the post-F-1 path: its hook deploys FerrataVaultV040 and names the relayer as prover). Recorded
as [`ci-seq-e267e2c7`](../ci-seq-e267e2c7/README.md) was, by
`python3 -I scripts/fetch-ci-run.py 46480314903 docs/port-v0.4.0/ci-seq-64a93fdc sequencer-zone-v040
sequencer-attest-v040 sequencer-roundtrip-v040` and
`gh run download 46480314903 -n <name> -D docs/port-v0.4.0/ci-seq-64a93fdc/artifacts/<name>` for the three records the
v0.4.0 jobs' `Records` step uploaded (read-only calls of GitHub's API): `run.json` holds the run and its five jobs with
their steps' conclusions; `logs/` the three v0.4.0 jobs' logs as GitHub served them, gzipped; `artifacts/` their
records as uploaded, with the same two kinds of file kept byte for byte in a tar beside them as in `ci-seq-e267e2c7`;
`SHA256SUMS` pins every file. `python3 -I scripts/verify.py lez040-run-ci` re-checks them (its entry names the branch,
`lez-040-next`).

| Job (`sequencer.yml`) | Conclusion | What the record shows, re-checked offline |
|---|---|---|
| `sequencer-zone-v040` | success | its 15 steps as `sequencer.yml` writes them at `64a93fdc`, each success; `check_zone_v040.py` again on the uploaded record, clock 19:11:50Z: the two conditions hold |
| `sequencer-attest-v040` | success | its 18 steps, each success; CI's check stage again on the uploaded record, clock 19:17:12Z: 51 conditions hold; the fresh private attestation (`AttestPrivately`, real proof) applied |
| `sequencer-roundtrip-v040` | success | its 18 steps, each success; CI's check stage again on the uploaded record, clock 19:30:33Z: 21 conditions hold (the round trip from deposit to release on LEZ v0.4.0's standalone sequencer, anvil forking Sepolia, with the post-F-1 checkpoint and FerrataVaultV040) |

What this run qualifies: `lez040-ci-gates` takes it for these three jobs on a tree whose files each job reads equal
`64a93fdc`'s.

The records' files the run writes differ from the checkout's copies of those paths at `64a93fdc`: the checks above read
this run's records. Dev mode for LEZ's leader proofs, as in every v0.4.0 zone run; the attestation's private
transaction proven for real by LEZ's wallet.

GitHub's logs name the runner's own home directory, which `scripts/scrub_records.py --check-only` reports as home
directories (one line in each log); they are GitHub's bytes, kept as served (pinned), and no path of ours.
