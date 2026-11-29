# GitHub's run of the sequencer workflow on the integrated port `82594a81` (run 46193311538, 28 November 2026)

`sequencer.yml` dispatched by the owner on branch `lez-040` at `82594a81`, 21:46Z to 23:36Z: all five jobs passed,
the three v0.4.0 ones among them (`sequencer-zone-v040` and `sequencer-attest-v040` without `continue-on-error`,
gating since the integration on the build box's runs of record at `61d40bde`; `sequencer-roundtrip-v040` with it,
shown). Recorded by `python3 -I scripts/fetch-ci-run.py 46193311538 docs/port-v0.4.0/ci-seq-82594a81
sequencer-zone-v040 sequencer-attest-v040 sequencer-roundtrip-v040` and
`gh run download 46193311538 -n <name> -D docs/port-v0.4.0/ci-seq-82594a81/artifacts/<name>` for the three records the
v0.4.0 jobs' `Records` step uploaded (read-only calls of GitHub's API): `run.json` holds the run and its five jobs with
their steps' conclusions; `logs/` the three v0.4.0 jobs' logs as GitHub served them, gzipped; `artifacts/` their
records as uploaded, except that two kinds of file are kept byte for byte in a tar beside them, at their paths: the
four `.ssz` files of the attestation job's record in `artifacts/ci-sequencer-attest-v040-records/beacon-data.tar` (the
tree gains no `.ssz` file, as for the box record `e2e/runs/ci-sequencer-attest-v040-gate-2/`; the record's own
`fresh/*/SHA256SUMS` hold for them once unpacked), and the zone record's `README.md`, the checkout's own copy of
`e2e/runs/ci-zone-v040/README.md` at `82594a81` whose links are relative to `e2e/runs/`, in
`artifacts/ci-zone-v040-records/README.tar`;
`SHA256SUMS` pins every file. `python3 -I scripts/verify.py lez040-run-ci` re-checks them.

| Job (`sequencer.yml`) | Conclusion | What the record shows, re-checked offline |
|---|---|---|
| `sequencer-zone-v040` | success | its 14 steps as `sequencer.yml` writes them at `82594a81`, each success; CI's Check step printed `standalone/facts.json: ok` and `vote/facts.json: ok`; `check_zone_v040.py` again on the uploaded record: the same two lines (the standalone sequencer's public and private transfers with receipts; four sequencers on a node 0.4.0-rc.2, the committee's vote and an unstake paid under L1 finality) |
| `sequencer-attest-v040` | success | its 17 steps, each success; CI's check stage again on the uploaded record with its clock at the moment GitHub's Check step began (23:36:02Z): 51 conditions hold, 68 applied, 21 refused with an exit code, 2 reverted, none dropped; the fresh private attestation (`AttestPrivately`, real proof) applied; the deployed images are `docs/image-ids.md`'s LEZ v0.4.0 ones |
| `sequencer-roundtrip-v040` | success | its 17 steps, each success; CI's check stage again on the uploaded record, clock 23:23:48Z: 21 conditions hold, the 14 steps of the round trip in order, each ok (deposit to release on LEZ v0.4.0's standalone sequencer, anvil forking Sepolia; the release paid, the same release refused again) |

The records' files the run writes (the zone's two `facts.json`, the attestation's `fresh/check.json` and
`records/run.tsv`, the round trip's `run/facts.json` and `run/steps.tsv`) differ from the checkout's copies of those
paths at `82594a81`: the checks above read this run's records, not the rehearsals' the checkout held. Dev mode for LEZ's
leader proofs, as in every v0.4.0 zone run; the attestation's private transaction proven for real by LEZ's wallet.

GitHub's logs name the runner's own home directory, which
`scripts/scrub_records.py --check-only` reports as home directories; they are GitHub's bytes, kept as served (pinned).
