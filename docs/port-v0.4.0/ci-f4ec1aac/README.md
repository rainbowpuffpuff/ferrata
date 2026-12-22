# GitHub's run of CI on `testnet-041` at `f4ec1aac` (run 51138866361, 22 December 2026)

`ci.yml` on the branch `testnet-041` at `f4ec1aac` (the mini-app's gas drop by default, the record of 18 more crossings
on the public LEZ testnet, the script that reads the public run live, the guide for a reviewer's own crossing), pushed by
the owner, 18:40Z to 20:41Z: every v0.4.0 job passed on GitHub's runners. Since [`ci-3cca62f7`](../ci-3cca62f7/README.md)
the tree changed in files these jobs may read, so that run no longer qualifies them; this one does. Recorded by
`python3 -I scripts/fetch-ci-run.py 51138866361 docs/port-v0.4.0/ci-f4ec1aac lez-040` (read-only calls of GitHub's API):
`run.json` holds the run and all its jobs with their steps' conclusions, as GitHub listed them; `logs/` holds the logs
of the seven v0.4.0 jobs as GitHub served them, gzipped; `SHA256SUMS` pins every file (each log also uncompressed).
`python3 -I scripts/verify.py lez040-run-ci` re-checks them (its entry names the branch, `testnet-041`).

| Job (`ci.yml`) | Conclusion | What its log shows |
|---|---|---|
| `lez-040 (harness-1)` | success | LEZ v0.4.0 selected; 45 tests passed, none failed or ignored (dev mode) |
| `lez-040 (harness-2)` | success | 37 passed |
| `lez-040 (harness-3)` | success | 47 passed |
| `lez-040 (harness-4)` | success | 36 passed |
| `lez-040 (updater-gate)` | success | 19 passed, and the updater's daemon demo |
| `lez-040 (updater-privacy)` | success | the updater's tests passed (125 in all); the privacy suite: 33 of 33 checks hold |
| `lez-040-guests` | success | the 15 `lez/` guests built on LEZ v0.4.0; the ids it printed equal `lez/results/v0.4.0/ids-v0.4.0.tsv`, and the step that diffs them passed |

The run's conclusion was failure, on one job outside the v0.4.0 ones: `verify`, 163 of its 164 checks passed and
`lez040-ci-gates` FAILed, as planned, until this run is recorded. The run's 35 other jobs passed, the v0.4.1 ones
(`lez-041`, `lez-041-guests`) among them.

What this run qualifies: `lez040-ci-gates` takes it for ci.yml's three v0.4.0 jobs on a tree whose files those jobs
read equal `f4ec1aac`'s.

GitHub's logs name the runner's own home directory: `scripts/scrub_records.py --check-only` reports those lines as home
directories, as it does for the earlier runs' records; they are GitHub's bytes, kept as served (pinned), and no path of
ours.
