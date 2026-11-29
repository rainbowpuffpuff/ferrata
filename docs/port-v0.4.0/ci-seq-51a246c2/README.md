# GitHub's run of the sequencer workflow on `lez-040-next` at `51a246c2` (run 46222303871, 29 November 2026)

`sequencer.yml` dispatched by the owner on the side branch `lez-040-next` at `51a246c2` (the fixes that change the gated
v0.4.0 jobs' inputs, stacked on `lez-040-r3`), 03:52Z to 06:05Z: all five jobs passed, the three v0.4.0 ones among them
(`sequencer-zone-v040` and `sequencer-attest-v040` without `continue-on-error`; `sequencer-roundtrip-v040` with it,
shown). Recorded as [`ci-seq-82594a81`](../ci-seq-82594a81/README.md) was, by
`python3 -I scripts/fetch-ci-run.py 46222303871 docs/port-v0.4.0/ci-seq-51a246c2 sequencer-zone-v040
sequencer-attest-v040 sequencer-roundtrip-v040` and
`gh run download 46222303871 -n <name> -D docs/port-v0.4.0/ci-seq-51a246c2/artifacts/<name>` for the three records the
v0.4.0 jobs' `Records` step uploaded (read-only calls of GitHub's API): `run.json` holds the run and its five jobs with
their steps' conclusions; `logs/` the three v0.4.0 jobs' logs as GitHub served them, gzipped; `artifacts/` their
records as uploaded, except that two kinds of file are kept byte for byte in a tar beside them, at their paths: the
four `.ssz` files of the attestation job's record in `artifacts/ci-sequencer-attest-v040-records/beacon-data.tar`, and
the zone record's `README.md` (the checkout's own copy of `e2e/runs/ci-zone-v040/README.md`, links relative to
`e2e/runs/`) in `artifacts/ci-zone-v040-records/README.tar`; `SHA256SUMS` pins every file.
`python3 -I scripts/verify.py lez040-run-ci` re-checks them (its entry names the branch, `lez-040-next`).

| Job (`sequencer.yml`) | Conclusion | What the record shows, re-checked offline |
|---|---|---|
| `sequencer-zone-v040` | success | its 15 steps as `sequencer.yml` writes them at `51a246c2`, each success; CI's Check step printed `standalone/facts.json: ok` and `vote/facts.json: ok`; `check_zone_v040.py` again on the uploaded record, clock 05:12:00Z: the same two conditions |
| `sequencer-attest-v040` | success | its 18 steps, each success; CI's check stage again on the uploaded record with its clock at the moment GitHub's Check step began (06:05:29Z): 51 conditions hold, 68 applied, 21 refused with an exit code, 2 reverted, none dropped; the fresh private attestation (`AttestPrivately`, real proof) applied; the deployed images are `docs/image-ids.md`'s LEZ v0.4.0 ones |
| `sequencer-roundtrip-v040` | success | its 18 steps, each success; CI's check stage again on the uploaded record, clock 06:01:06Z: 21 conditions hold, the 14 steps of the round trip in order, each ok (deposit to release on LEZ v0.4.0's standalone sequencer, anvil forking Sepolia; the release paid, the same release refused again) |

What this run qualifies: `lez040-ci-gates` takes it for these three jobs on a tree whose files each job reads equal
`51a246c2`'s. The tree it is committed in (after F-1's merge) changes such files again (checkpoint-core's v0.4.0
parser and guests, the vault, `checkpoint/attestor/zone-bridge.sh`), so a run of that tree is needed there too.

The records' files the run writes differ from the checkout's copies of those paths at `51a246c2`: the checks above read
this run's records. Dev mode for LEZ's leader proofs, as in every v0.4.0 zone run; the attestation's private
transaction proven for real by LEZ's wallet.

GitHub's logs name the runner's own home directory, which `scripts/scrub_records.py --check-only` reports as home
directories (one line in each log); they are GitHub's bytes, kept as served (pinned), and no path of ours.
