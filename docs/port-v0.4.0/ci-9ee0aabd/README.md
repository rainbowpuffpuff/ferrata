# GitHub's run of CI on `lez-040-next` at `9ee0aabd` (run 46339821575, 30 November 2026)

`ci.yml` on the side branch `lez-040-next` at `9ee0aabd` (the integration of 30 November: the relayer and monitor security
fixes C-2..C-8, R.4's exits vault, the rule (A) proof, the lez_core build, the client build record, the privacy tables
after both library changes), pushed by the owner, 02:16Z to 03:30Z: every v0.4.0 job passed on GitHub's runners. Recorded by
`python3 -I scripts/fetch-ci-run.py 46339821575 docs/port-v0.4.0/ci-9ee0aabd lez-040` (read-only calls of GitHub's API):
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

The run's conclusion was failure, on two jobs neither of which is one of these seven: `verify`, as planned (its
`lez040-ci-gates` check FAILs until this run is recorded), and `roundtrip`, whose CLI end-to-end test still looked for
the pre-C-8 wording of the no-chain refusal (fixed in the next commit). Every other job passed.

What this run qualifies: `lez040-ci-gates` takes it for ci.yml's three v0.4.0 jobs on a tree whose files those jobs
read equal `9ee0aabd`'s. The commit after it changes `cli/tests/e2e.rs`, which those jobs may read, so a run of that
tree is recorded next.

GitHub's logs name the runner's own home directory: `scripts/scrub_records.py --check-only` reports those lines as home
directories, as it does for `ci-6a539b7f`, `ci-82594a81`, `ci-51a246c2` and `ci-8489a055`; they are GitHub's bytes, kept as served
(pinned), and no path of ours.
