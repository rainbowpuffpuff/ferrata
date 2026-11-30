# GitHub's run of CI on `lez-040-next` at `64a93fdc` (run 46480308604, 30 November 2026)

`ci.yml` on the side branch `lez-040-next` at `64a93fdc` (the second integration of 30 November, on the rewritten history: the review fixes of the relayer and monitor, R.9, both v0.4.0 runbooks, client build-4, the post-F-1 fork rehearsal, the history map; before it: the relayer and monitor security
fixes C-2..C-8, R.4's exits vault, the rule (A) proof, the lez_core build, the client build record, the privacy tables
after both library changes), pushed by the owner, 18:04Z to 19:08Z: every v0.4.0 job passed on GitHub's runners. Recorded by
`python3 -I scripts/fetch-ci-run.py 46480308604 docs/port-v0.4.0/ci-64a93fdc lez-040` (read-only calls of GitHub's API):
`run.json` holds the run and all its jobs with their steps' conclusions, as GitHub listed them; `logs/` holds the logs
of the seven v0.4.0 jobs as GitHub served them, gzipped; `SHA256SUMS` pins every file (each log also uncompressed).
`python3 -I scripts/verify.py lez040-run-ci` re-checks them (its entry names the branch, `lez-040-next`).

| Job (`ci.yml`) | Conclusion | What its log shows |
|---|---|---|
| `lez-040 (harness-1)` | success | LEZ v0.4.0 selected; 45 tests passed, none failed or ignored (dev mode) |
| `lez-040 (harness-2)` | success | 37 passed |
| `lez-040 (harness-3)` | success | 47 passed |
| `lez-040 (harness-4)` | success | 36 passed |
| `lez-040 (updater-gate)` | success | 13 passed, and the updater's daemon demo |
| `lez-040 (updater-privacy)` | success | the updater's 115 tests passed; the privacy suite against the tables after F-1 |
| `lez-040-guests` | success | the 15 `lez/` guests built on LEZ v0.4.0; the ids it printed equal `lez/results/v0.4.0/ids-v0.4.0.tsv`, and the step that diffs them passed |

The run's conclusion was failure, on `verify` alone, as planned: its `lez040-ci-gates` check FAILs until this run is
recorded. Every other job passed, `roundtrip` included.

What this run qualifies: `lez040-ci-gates` takes it for ci.yml's three v0.4.0 jobs on a tree whose files those jobs
read equal `64a93fdc`'s.

GitHub's logs name the runner's own home directory: `scripts/scrub_records.py --check-only` reports those lines as home
directories, as it does for `ci-6a539b7f`, `ci-82594a81`, `ci-51a246c2`, `ci-8489a055`, `ci-9ee0aabd` and `ci-e267e2c7`; they are GitHub's bytes, kept as served
(pinned), and no path of ours.
