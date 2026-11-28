# GitHub's run of CI on the published port commit `6a539b7f` (run 46129891225, 28 November 2026)

The first run of the LEZ v0.4.0 jobs on GitHub's runners: `ci.yml` on branch `lez-040` at `6a539b7f`, pushed by the
owner, 09:19Z to 10:29Z. Recorded by `python3 -I scripts/fetch-ci-run.py 46129891225 docs/port-v0.4.0/ci-6a539b7f lez-040`
(read-only calls of GitHub's API): `run.json` holds the run and all 28 jobs with their steps' conclusions, as GitHub
listed them; `logs/` holds the logs of the seven v0.4.0 jobs as GitHub served them, gzipped; `SHA256SUMS` pins every
file (each log also uncompressed). `python3 -I scripts/verify.py lez040-run-ci` re-checks them.

| Job (`ci.yml`) | Conclusion | What its log shows |
|---|---|---|
| `lez-040 (harness-1)` | success | LEZ v0.4.0 selected; 45 tests passed, none failed or ignored (dev mode) |
| `lez-040 (harness-2)` | success | 37 passed |
| `lez-040 (harness-3)` | success | 45 passed (`lez040` and `lez040_guards` among them) |
| `lez-040 (harness-4)` | success | 36 passed |
| `lez-040 (updater-gate)` | success | 8 passed, and the updater's daemon demo |
| `lez-040 (updater-privacy)` | failure | the updater's 115 tests passed; the privacy suite (`scripts/privacy/run.sh`, then `check-results.py`) failed 6 of its 33 checks: the differential gate on the private claim and the private burn (two users' transactions differ at byte 5 after the cut), and the four published tables (they are the release candidates' records, not v0.4.0's) |
| `lez-040-guests` | success | the 15 `lez/` guests built on LEZ v0.4.0; the ids it printed equal `lez/results/v0.4.0/ids-v0.4.0.tsv`, and the step that diffs them passed |

These jobs were `continue-on-error` in this run, so their results did not decide the run's conclusion (failure: the
`verify` job, on the catalogue's commit ids from the unpublished branches, fixed in `204f1387`, and the `test` job,
on the rehearsal's Sepolia data not yet replayed through Helios, fixed in `9bb1598e`).
