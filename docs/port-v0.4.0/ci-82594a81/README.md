# GitHub's run of CI on the integrated port `82594a81` (run 46193290442, 28 November 2026)

`ci.yml` on branch `lez-040` at `82594a81`, pushed by the owner, 21:46Z to 22:36Z: every v0.4.0 job passed on GitHub's
runners, the first run in which `lez-040` and `lez-040-privacy` had no `continue-on-error` (they gated since the
integration, on the build box's run of record `ci-box-992bdab0`). Recorded by
`python3 -I scripts/fetch-ci-run.py 46193290442 docs/port-v0.4.0/ci-82594a81 lez-040` (read-only calls of GitHub's API):
`run.json` holds the run and all 28 jobs with their steps' conclusions, as GitHub listed them; `logs/` holds the logs
of the seven v0.4.0 jobs as GitHub served them, gzipped; `SHA256SUMS` pins every file (each log also uncompressed).
`python3 -I scripts/verify.py lez040-run-ci` re-checks them.

| Job (`ci.yml`) | Conclusion | What its log shows |
|---|---|---|
| `lez-040 (harness-1)` | success | LEZ v0.4.0 selected; 45 tests passed, none failed or ignored (dev mode) |
| `lez-040 (harness-2)` | success | 37 passed |
| `lez-040 (harness-3)` | success | 47 passed |
| `lez-040 (harness-4)` | success | 36 passed |
| `lez-040 (updater-gate)` | success | 13 passed, and the updater's daemon demo |
| `lez-040 (updater-privacy)` | success | the updater's 115 tests passed; the privacy suite (`scripts/privacy/run.sh`, then `check-results.py`): `summary: 33 of 33 checks hold` |
| `lez-040-guests` | success | the 15 `lez/` guests built on LEZ v0.4.0; the ids it printed equal `lez/results/v0.4.0/ids-v0.4.0.tsv`, and the step that diffs them passed |

The run's conclusion was failure, on three jobs that are not v0.4.0's (fixed on `lez-040-cifix`, published as
`d86b4eb0`): `roundtrip` (`cli/tests/lez_version.rs` did not compile where the relayer binary is not built), `deps`
(`fuzz/programs-lez040`'s lockfile resolved `lee_core` from two LEZ trees), and `verify`'s test step (two tests of
`scripts/test_verify_lez040_ids.py` needed a commit GitHub's clone lacks); its 151 checks passed.

GitHub's logs name the runner's own home directory: `scripts/scrub_records.py --check-only` reports those lines
as home directories, as it does for `ci-6a539b7f`; they are GitHub's bytes, kept as served (pinned), and no path of
ours.
