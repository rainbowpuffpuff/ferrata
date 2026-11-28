# The drivers on LEZ v0.4.0 after the dev-mode credit fix (build box, 28 November 2026)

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
