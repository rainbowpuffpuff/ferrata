# GitHub's run of CI on `lez-040-next` at `51a246c2` (run 46222296900, 29 November 2026)

`ci.yml` on the side branch `lez-040-next` at `51a246c2` (the fixes that change the gated v0.4.0 jobs' inputs, stacked on
`lez-040-r3`), pushed by the owner, 03:52Z to 05:17Z, so that GitHub runs those jobs on the changed inputs before
`lez-040` moves: every v0.4.0 job passed on GitHub's runners. Recorded by
`python3 -I scripts/fetch-ci-run.py 46222296900 docs/port-v0.4.0/ci-51a246c2 lez-040` (read-only calls of GitHub's API):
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
| `lez-040 (updater-privacy)` | success | the updater's 115 tests passed; the privacy suite: `summary: 33 of 33 checks hold` |
| `lez-040-guests` | success | the 15 `lez/` guests built on LEZ v0.4.0; the ids it printed equal `lez/results/v0.4.0/ids-v0.4.0.tsv`, and the step that diffs them passed |

The run's conclusion was failure, on `verify` alone, as planned: its 151 checks gave 150 PASS and `lez040-ci-gates`
FAIL, because this tree changes files the gated jobs read and no run of it was recorded yet (this one). Every other job
passed.

What this run qualifies: `lez040-ci-gates` takes it for ci.yml's three v0.4.0 jobs on a tree whose files those jobs
read equal `51a246c2`'s. The tree it is committed in (after F-1's merge) changes such files again (checkpoint-core's
v0.4.0 parser, the vault), so a run of that tree is needed there too.

GitHub's logs name the runner's own home directory: `scripts/scrub_records.py --check-only` reports those lines as home
directories, as it does for `ci-6a539b7f` and `ci-82594a81`; they are GitHub's bytes, kept as served (pinned), and no
path of ours.
