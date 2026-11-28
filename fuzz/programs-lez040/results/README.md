# fuzz/programs-lez040: bridge_handle on LEZ v0.4.0 (build box, 28 November 2026)

`fuzz/programs`' `bridge_handle` for LEZ v0.4.0 (`../fuzz_targets/bridge_handle.rs`): the bridge program's own
`handle`, from its v0.4.0 source (`lez/guests/bridge/src/main_lez040.rs`), over up to six deliveries to one actor
under LEZ v0.4.0's `ReceiveInput` (a delivery's grants, LEZ #1144). Properties: no panic (overflow checks and debug
assertions on); refusals inside the program's code block, never 0; a written state decodes and re-encodes to the same
bytes; a sync message to the program's own actors decodes canonically; every grant a sync message attaches is one the
delivery holds (LEZ v0.4.0 refuses the call otherwise).

This run ([`steps.txt`](steps.txt)), of the tree at 7042111a, on a build box (2 CPUs visible):

- [`select.log`](select.log): `lez/scripts/lez-select.sh v0.4.0` (the wire crates point at LEZ v0.4.0); restored to
  v0.4.0-rc1 at the end ([`restore.log`](restore.log)).
- [`build.log`](build.log): `RUSTFLAGS=-Coverflow-checks=on cargo fuzz build --fuzz-dir . -a -s none bridge_handle`
  (cargo-fuzz 0.13.2, Rust 1.98.1); `../Cargo.lock` is the lockfile it resolved.
- [`regressions.log`](regressions.log): `fuzz/programs/regressions/bridge_handle/`'s four inputs replayed through this
  target: none fails.
- [`fuzz.log`](fuzz.log): 900 s of libFuzzer's fork mode (2 workers), seeded with `fuzz/programs`' 903-file
  `corpus/bridge_handle` and the four regressions (the same input layout; flags bits 4 and 5 and mode bit 4 are new):
  104,210,815 executions, coverage from 2,132 to 3,358 edges (6,754 features), 534 new corpus files (kept on the box,
  not committed); 0 crashes, 0 OOMs, 0 timeouts ([`artifacts.log`](artifacts.log) is empty).

Not measured: whether the run reached the cosigners' chain with lent grants (the only place the program attaches
grants); a coverage report would say. Minutes on 2 CPUs, not days.
