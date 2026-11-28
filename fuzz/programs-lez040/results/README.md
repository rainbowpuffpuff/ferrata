# fuzz/programs-lez040: bridge_handle on LEZ v0.4.0 (build box, 28 November 2026)

`fuzz/programs`' `bridge_handle` for LEZ v0.4.0 (`../fuzz_targets/bridge_handle.rs`): the bridge program's own
`handle`, from its v0.4.0 source (`lez/guests/bridge/src/main_lez040.rs`), over up to six deliveries to one actor
under LEZ v0.4.0's `ReceiveInput` (a delivery's grants, LEZ #1144). Properties: no panic (overflow checks and debug
assertions on); refusals inside the program's code block, never 0; a written state decodes and re-encodes to the same
bytes; a sync message to the program's own actors decodes canonically; every grant a sync message attaches is one the
delivery holds (LEZ v0.4.0's rule for a public sender; a private sender may also attach a grant under another address
of a held actor's account, which this host-side target does not model: a review's Low).

This run ([`steps.txt`](steps.txt)) on a build box, by the steps of `../run.sh` (added after the run; the box job ran
them from a scratch copy). Its tree: the job started right after 7042111a was committed (19:12:50Z; `select` at
19:12:55Z); no commit was recorded by the job.

- [`select.log`](select.log): `lez/scripts/lez-select.sh v0.4.0` (the wire crates point at LEZ v0.4.0); restored to
  v0.4.0-rc1 at the end ([`restore.log`](restore.log)).
- [`build.log`](build.log): `run.sh`'s `cargo fuzz build` (overflow checks, debug assertions; cargo-fuzz 0.13.2,
  [`cargo-fuzz.log`](cargo-fuzz.log); the crate's `rust-toolchain.toml` pins Rust 1.98.1); `../Cargo.lock` is the
  lockfile it resolved.
- [`regressions.log`](regressions.log): `fuzz/programs/regressions/bridge_handle/`'s four inputs replayed through this
  target: none fails.
- [`fuzz.log`](fuzz.log): 900 s of libFuzzer's fork mode (2 workers: the box's CPU count, `steps.txt`), seeded with
  `fuzz/programs`' 903-file `corpus/bridge_handle` and the four regressions. The layout is fuzz/programs' with mode
  bit 4 and flags bits 4 and 5 given new meanings: 355 of the 903 seeds set one of them and no longer replay their rc
  scenario (110 get another receiver; in 269 a step's grants or sender change); the four regressions set none:
  104,210,815 executions, coverage from 2,132 to 3,358 edges (6,754 features), 534 new corpus files (kept on the box,
  not committed); 0 crashes, 0 OOMs, 0 timeouts ([`artifacts.log`](artifacts.log) is empty).

Limits (two reviews of this crate): the cosigners' chain is reached at its first hop. The middle hops
(`from == own_actor(signers[at - 1])`) and the configuration's end (`from == own_actor(last)`) need a sender that is a
signer's own actor, which no sender option names (the options are none, the awaited actor, actors 0 to 4, the
receiver, `fees(cid, token)`); they are reached only if the fuzzer makes a signer's 32 bytes equal to the account of
an actor it can name (a PDA), and whether this run did is not measured. So `lend_cosigners` with `at >= 1`, the
cosigned Sunset approval and Freeze (the paths LEZ #1144 changed) are, at best, rarely reached. And the
attached-grants property holds by construction in this program (its only attachment, `lend_cosigners`, filters on
the delivery's grants), so the run adds no evidence for it; what LEZ needs at the next hop (the grant its
`is_authorized()` checks arrives) is not checked. Fix: a sender field that can name a signer's own actor and a choice
of the signer the receiver is, or a harness over several actors that routes sync messages as LEZ attaches grants.
Minutes on 2 CPUs, not days.
