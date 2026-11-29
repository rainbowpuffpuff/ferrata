# GitHub's run of CI on `lez-040-next` at `8489a055` (run 46243331664, 29 November 2026)

`ci.yml` on the side branch `lez-040-next` at `8489a055` (F-1 merged, the second reviewers' fixes, and the privacy
tables after F-1), pushed by the owner, 08:35Z to 09:26Z: every v0.4.0 job passed on GitHub's runners. Recorded by
`python3 -I scripts/fetch-ci-run.py 46243331664 docs/port-v0.4.0/ci-8489a055 lez-040` (read-only calls of GitHub's API):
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

The run's conclusion was failure, on three jobs none of which is one of these seven: `verify`, as planned (its
`lez040-ci-gates` check FAILs until this run is recorded: this tree changes files the gated jobs read); `modules-resolve`,
whose `apt-get install` step could not fetch a package from Ubuntu's mirror (no code of ours ran); and `roundtrip`, whose
build of `checkpoint/attestor/tests/lez_0_4_0_more.rs` found no `CARGO_BIN_EXE_attestor-refusals` (a variable with a
hyphen, dropped by the compile-cache wrapper's shell), fixed in the commit after `8489a055` (a test file no gated job
reads). Every other job passed.

What this run qualifies: `lez040-ci-gates` takes it for ci.yml's three v0.4.0 jobs on a tree whose files those jobs
read equal `8489a055`'s.

GitHub's logs name the runner's own home directory: `scripts/scrub_records.py --check-only` reports those lines as home
directories, as it does for `ci-6a539b7f`, `ci-82594a81` and `ci-51a246c2`; they are GitHub's bytes, kept as served
(pinned), and no path of ours.
