# The drivers on LEZ v0.4.0 and their fake (dev-mode) private sessions (build box, 28 November 2026)

**What the drivers do now (8ac2eba1 and after).** A fake private session (`RISC0_DEV_MODE=1` in the driver: live
phase private-fake, `inbound --private fake`, crown `--private fake`) is, as on the release candidates, a check that the
sequencer verifies receipts: its fake transactions must be dropped. On v0.4.0 the first one it sends is the receipt of
the private account's pending genesis credit; it must be dropped, and then the note stays unfunded, the session's own
fake transaction cannot be built, and the session ends there with that said (the live driver's phase ends, crown stops
before its private claim and burns); a fake credit that applies (a sequencer in LEZ's development mode, which takes fake
receipts) fails the check. Before, round 1's step printed that the sequencer drops a fake receipt without checking it
and went on to a transaction that could not be built; an intermediate commit of this branch (9f370247) instead required
the fake credit to apply, which a second reviewer showed contradicts the drop the sessions then require. Not run live:
the unit tests below do not reach this path.

## The runs

On a copy of the tree selected on v0.4.0 (`lez/scripts/lez-select.sh v0.4.0`) with this branch's driver sources
([`sources.log`](sources.log)):

- [`build.log`](build.log): LEZ v0.4.0's standalone sequencer (`run.sh build-standalone`) and the live driver
  (`run.sh build-driver`), release builds.
- [`tests.log`](tests.log): `cargo test --release --bins --locked` of the live driver and of the crown driver, and the
  crown driver's release build: all pass ([`steps.txt`](steps.txt)).
- [`run.log`](run.log): `run.sh run` against that sequencer in LEZ's development mode (mock Bedrock,
  `FERRATA_LIVE_SEQUENCER_DEV_MODE=1`), phases `info deploy replay private-fake export`: deploy applied 20 of 20; the
  replay's `Init` was refused, "Execution outside of the validity window": the mainnet fixtures of 10 November are past
  their weak-subjectivity window on a live sequencer's real clock (the harness runs them at their own times), so the
  phases built on them (replay, scenarios, private-fake, private-real) cannot run live any more, on any tag. So this
  run did not reach the private session; the dev-mode credit path is exercised only where a dev-mode sequencer and a
  live private session meet (crown-b `--private fake`, `inbound --private fake`), not recorded here.

This is a property of the real chain data, not a test to repair by moving a live sequencer's clock. The pinned
period-1899 checkpoint's `Init` window ended on 16 November 2026 at 20:13:11 UTC (weak-subjectivity end slot
15,669,664), before this 28 November run; the `mainnet-attest-2026-11-10` and `mainnet-e2e-2026-11-09` windows ended
on 25 and 24 November respectively. No fresh session can apply `Init` from them now. Offline replay remains
deterministic because it evaluates the recorded slot/block times, not `SystemTime::now`: the native checks
`cargo test -p ferrata-spectests --test mainnet_replay --test mainnet_e2e` and `verify-run.sh` of each recorded chain
are the checks to rerun. A new live session requires newly fetched fixtures (`FERRATA_LIVE_FIXTURES`); changing the
program's window, back-dating generated chain data, or asserting that an expired `Init` applies would fake the test.
