# GitHub's run of CI on `lez-040-next` at `f078d040` (run 46888000080, 2 December 2026)

`ci.yml` on the side branch `lez-040-next` at `f078d040` (the integration of 2 December: Ferrata on LEZ v0.4.1 beside
v0.4.0 with the v0.4.1 redeploy gates and their records, the built-artifact cache for `sequencer.yml`, client build-5),
pushed by the owner, 13:06Z to 14:28Z: every v0.4.0 job passed on GitHub's runners. Recorded by
`python3 -I scripts/fetch-ci-run.py 46888000080 docs/port-v0.4.0/ci-f078d040 lez-040` (read-only calls of GitHub's API):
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
| `lez-040 (updater-privacy)` | success | the updater's tests passed (125 in all); the privacy suite: 33 of 33 checks hold |
| `lez-040-guests` | success | the 15 `lez/` guests built on LEZ v0.4.0; the ids it printed equal `lez/results/v0.4.0/ids-v0.4.0.tsv`, and the step that diffs them passed |

The run's conclusion was failure, on three jobs outside the v0.4.0 ones: `verify` (its `lez040-ci-gates` check FAILs
until this run is recorded, as planned), `links` (three tests of `deploy/testnet/tests/test_v041_pins.py` read LEZ
v0.4.1's source, which that job does not fetch; fixed in `bcb1d024`) and `roundtrip` (`cli/tests/lez_version.rs`
expected the default rc1 build to refuse an rc3 sequencer; fixed in `830cb79e`). Neither fix touches a file the v0.4.0
jobs read. The v0.4.1 jobs (`lez-041`, `lez-041-privacy`, `lez-041-guests`, informational) ran on GitHub for the first
time and passed.

What this run qualifies: `lez040-ci-gates` takes it for ci.yml's three v0.4.0 jobs on a tree whose files those jobs
read equal `f078d040`'s.

GitHub's logs name the runner's own home directory: `scripts/scrub_records.py --check-only` reports those lines as home
directories, as it does for the earlier runs' records; they are GitHub's bytes, kept as served (pinned), and no path of
ours.
