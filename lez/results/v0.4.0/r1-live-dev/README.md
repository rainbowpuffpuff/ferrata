# A dev-mode private session on a live LEZ v0.4.0 sequencer (build box, 28 November 2026)

The live driver's private update (`lez/live/driver/src/private.rs`, phase `private-fake`) on a running LEZ v0.4.0
sequencer (`sequencer_service_standalone`, LEZ's in-process mock Bedrock), with mainnet light-client fixtures of
sync-committee periods 1918 to 1922 ([`fixtures-mainnet-p1918/`](fixtures-mainnet-p1918/SOURCE.md): fetched today, two
providers' roots, inside the weak-subjectivity period the program bounds `Init` and every update by; the pinned
period-1899 set's has passed). Phases `info deploy replay scenarios private-fake export` through `lez/live/run.sh run`,
the fixtures given to the driver as `--fixtures DIR` (run 1: `FERRATA_LIVE_DRIVER_EXTRA`; run 2: `FERRATA_LIVE_FIXTURES`;
the logs show the set's checksums, `sources*.log`, and the slots it gives, not the command line).

## Run 1 (box job 18, from 17:48Z): [`steps.txt`](steps.txt)

The drivers were the worktree's sources at 17:48Z, uncommitted; they were committed as 36ff5208 at 18:13Z, after the
dev-mode run had ended. The box job recorded no hash of them, so that they equal 36ff5208 is not shown here.

- **Dev-mode sequencer, passed** ([`run-dev-sequencer.log`](run-dev-sequencer.log), [`out-dev/`](out-dev/summary.txt)):
  the sequencer in LEZ's development mode (`FERRATA_LIVE_SEQUENCER_DEV_MODE=1`: `RISC0_DEV_MODE=1` in its environment,
  [`out-dev/config/sequencer-process.txt`](out-dev/config/sequencer-process.txt); it takes fake receipts). The replay
  applied the five updates to instance A, each ending at the finalized slot and root `expected.json` gives; the
  scenarios ran (instance B created). The private session: the private account's genesis credit received into its
  note with a fake receipt, applied (block 96); the private update (update_2 as a finality update, verified by
  `VerifyAll` at the private account's actor of the twin deployment, 7 private actions, 4 boundary steps, 15,214
  bytes) with a fake receipt, applied (block 97); then the instance holds the native store after the update and the
  record of slot 15,728,640, as after a real proof. 96 transactions, 78 applied, 16 refused with the exit code each
  scenario expects, 2 reverted as expected; 0 dropped, 0 rejected.
- **Verifying sequencer, stopped at the first fake receipt** ([`run-verifying-sequencer.log`](run-verifying-sequencer.log),
  [`out-verifying/`](out-verifying/summary.txt)): the same phases with `RISC0_DEV_MODE` absent from the sequencer.
  Deploy, replay and scenarios as above; then the private account's fake-receipt credit was refused at the sequencer's
  RPC, at submission: `Invalid transaction: Invalid privacy preserving execution circuit proof`. That is the refusal a
  verifying sequencer must give, but the driver expected the credit to be taken and dropped after inclusion (the
  release candidates' behaviour) and failed the phase (exit 1). Fixed in 483fafe5 (both drivers: that refusal is
  recorded as a rejected row and ends the fake session; any other send error still fails it).
- [`tests.log`](tests.log): both drivers' unit tests and the crown driver's build.

The gas comparison against the harness tables at the end of each log is not a check here (0 of 62 rows equal; the
harness rows were measured on another fixture set, and at least one with another gas limit).

## Run 2 (box job 18d, the tree at d0223bbd, its drivers and launchers as 483fafe5): [`steps-2.txt`](steps-2.txt)

- **Verifying sequencer, passed** ([`run-verifying-sequencer-2.log`](run-verifying-sequencer-2.log),
  [`out-verifying-2/`](out-verifying-2/summary.txt); [`commit-2.txt`](commit-2.txt); the fixtures given with
  `FERRATA_LIVE_FIXTURES`, the box copy's drivers and launchers equal to the tree's, [`sources-2.log`](sources-2.log)):
  deploy, replay (instance A at each expected finalized slot and root) and scenarios as in run 1; then the private
  account's fake-receipt credit refused at the sequencer's RPC ("Invalid privacy preserving execution circuit proof"),
  recorded as a rejected row (`out-verifying-2/run.tsv`), and the fake session ends there, as against a sequencer that
  verifies receipts it must. 95 transactions: 76 applied, 16 refused with the expected exit codes, 2 reverted as
  expected, 1 rejected at the RPC (that credit), 0 dropped.
- [`tests-2.log`](tests-2.log): both drivers' unit tests (3 and 12) and the crown driver's build, at that tree.

Not run here: a real proof of the private update (phase `private-real`, about an hour of proving; R2's runs).
