# CI's harness shards on LEZ v0.4.1, on the build machine (1 December 2026): 171 of 171 tests pass, 0 fail

**What ran:** all six shards of CI's job `lez-041` (`.github/workflows/ci.yml`), each as `scripts/ci/lez-harness.sh
--shard NAME` runs it, in dev mode (`RISC0_DEV_MODE=1`, as CI). Never run on GitHub (the job is `continue-on-error`
until a GitHub run passes).

**Tree:** `lez-041` at `0c87938d`, in a worktree of its own with `lez/scripts/lez-select.sh v0.4.1` applied in place;
LEZ v0.4.1 (`34782113`) beside it; r0vm 3.1.0. 1 December 2026, 13:52–14:32 UTC. The harness and updater crates are
unchanged from `0c87938d` to the commit that adds this record (the commits between touch the updater's sequencer
backend's own test, the module, the host scripts and documents).

**Record:** [`tests.txt`](tests.txt), [`updater-gate.txt`](updater-gate.txt),
[`updater-privacy.txt`](updater-privacy.txt): each shard's commands as `-- ...`, cargo's lines for each suite and each
test's result, the privacy check's lines, and each command's exit (the build's output and RISC Zero's dev-mode
warnings left out; the machine's paths dropped, the run's output folder written `<out>`).
`python3 -I scripts/verify.py lez041-run-harness` holds this README to them.

| Shard | Passed | Failed |
|---|---|---|
| harness-1 | 45 | 0 |
| harness-2 | 37 | 0 |
| harness-3 | 53 | 0 |
| harness-4 | 36 | 0 |
| all four | 171 | 0 |

None ignored. harness-3 carries the v0.4.1 suites (`lez041`, `lez041_notes`: a transfer signed for the state's zone
applies and one signed for zeros or another zone is refused; the keyed hashes are LEZ v0.4.1's known answers; a
note decrypts with its post-state commitment and with nothing else, LEZ #1165).

**updater-gate:** the recorded-data gate tests passed (8 of 8, as CI runs them) and the updater's demo exited 0.

**updater-privacy:** the updater's tests passed (115, then the remaining 9 recorded-data tests; none failed); the
privacy suite ran on v0.4.1 (`scripts/privacy/run.sh`), and its check held 29 of its 33 checks: the four others
compared the tables with a published v0.4.1 copy, which did not exist yet. That copy is this run's tables, now
[`docs/privacy/generated-v0.4.1/`](../../privacy/generated-v0.4.1/), against which the check holds 33 of 33; the
shard's exit 1 is that comparison's.
