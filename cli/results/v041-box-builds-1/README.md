# The clients' LEZ v0.4.1 builds from `6bd166a3` (2 December 2026), for the v0.4.1 redeploy's host gate

The builds the v0.4.1 host gate (`deploy/testnet/v040-gates.py --tag v0.4.1`, `V041_HOST_RECORDS`) and the v0.4.1
redeploy (`deploy/testnet/V041-REDEPLOY.md`) name. The record holds the seven tools of
[`v040-box-builds-4`](../v040-box-builds-4/README.md), built on LEZ v0.4.1: `ferrata`, `ferrata-relayer`,
`ferrata-gasdrop`, `seqnet-fund`, `seqnet-txs`, `seqnet-chain` and `attest-monitor`. It also holds the updater
crate's two host binaries, `ferrata-day1` and `ferrata-updater`, built in the same run. Their sha256s are in
[`../../../lez/results/v0.4.1/host-binaries.sha256`](../../../lez/results/v0.4.1/host-binaries.sha256), as
`lez/results/v0.4.0/host-binaries.sha256` holds v0.4.0's.

Built on 2 December 2026, 08:54-09:07Z, on the desktop that built `v040-box-builds-4` (20 threads, Fedora 45, x86_64,
glibc 2.44; 8 build jobs, nice 19), by this folder's [`build.sh`](build.sh) (sha256 `dd73ecb9…48965`, the script
[`logs/info.log`](logs/info.log) names):

- The tree was `lez-041` at `6bd166a3`: `git archive 6bd166a3`, sha256
  `d1918245368299373e71ad552c9ff13ec4276cf57a93c0c0b6c720468390a286` with git 2.56.1. The archive's own header names
  the commit (`git get-tar-commit-id`), which the script checks.
- LEZ v0.4.1 (`34782113`), a clean clone, sat beside it.
- Host Rust was 1.98.1 (`cli/rust-toolchain.toml`; `monitor/attest` used the toolchain home's default, the same
  1.98.1), with bindgen's libclang from the machine's clang-libs 23.1.6.
- The build's HOME was `WORK/home` (CARGO_HOME its `.cargo`, as `build.sh` sets them). A copy of the machine's
  cargo registry had been placed in `WORK/home` itself, which is not where CARGO_HOME looks, so the build fetched its
  crates and git dependencies afresh. `WORK/home/.risc0` was LEZ's guest toolchain home: in the `hosts` step,
  LEZ's crates build LEZ's own programs with it.

| Step | What ran | Result |
|---|---|---|
| archive | `src.tar`'s sha256 and commit; unpacked into a copy; no Cargo configuration outside the tree; LEZ v0.4.1 is `34782113` with nothing changed, untracked or ignored | exit 0 ([`logs/archive.log`](logs/archive.log)) |
| tools | `LEZ_TAG=v0.4.1 cli/v040/build.sh SRC build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain` | exit 0, 256 s ([`logs/tools.log`](logs/tools.log)) |
| monitor | `LEZ_TAG=v0.4.1 cli/v040/build.sh SRC monitor-test` (9 + 35 tests passed), then `cargo build --release --locked` in `monitor/attest` | exit 0, 58 s ([`logs/monitor.log`](logs/monitor.log)) |
| hosts | `lez/scripts/lez-select.sh v0.4.1`, then `cargo build --locked --release` in `lez/updater/sequencer` | exit 0, 168 s ([`logs/hosts.log`](logs/hosts.log)) |
| stage | the seven tools into `tools-v041`, their sha256s into [`SHA256SUMS`](SHA256SUMS) | exit 0 ([`logs/stage.log`](logs/stage.log)) |
| tests | `NO_HARNESS=1 LEZ_TAG=v0.4.1 cli/v040/build.sh SRC test --lib --test lez_version --test keys` | exit 0, 317 s: lib 118 passed (`flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it` among them), `keys` 2, `lez_version` 4 ([`logs/tests.log`](logs/tests.log)) |
| info | the commit, the archive, the script, the toolchain, LEZ, libclang, the environment's names, the machine, every sha256 | exit 0 ([`logs/info.log`](logs/info.log)) |
| checks | the release-journal test by name in the library session, all three sessions passed, its rc3-bytes assertion in the source, `ferrata` writing the journal; `ferrata keys` on Foundry's public test mnemonic prints `lez v0.4.1` and a typed initial key (`00…`, 66 hex digits) | exit 0 ([`logs/checks.log`](logs/checks.log)) |

[`logs/steps.txt`](logs/steps.txt) ends in `ALL PASSED`. No v0.4.1 lockfile was committed for the CLI or
`monitor/attest`, so this run resolved them afresh. Its resolutions are committed with this record
(`cli/lockfiles/Cargo.lock.v0.4.1`, `monitor/attest/lockfiles/Cargo.lock.v0.4.1`), and later v0.4.1 builds use them
with `--locked`. The record's checks hold the record to these steps, so a rerun belongs in `v041-box-builds-2` with
its own script.

The host gate on these binaries is `python3 -I deploy/testnet/v040-gates.py --tag v0.4.1 --only host-binaries --art
ART`. ART must hold the gate's seven binaries (`ferrata`, `ferrata-relayer`, `ferrata-gasdrop`, `seqnet-fund`,
`attest-monitor`, `ferrata-day1`, `ferrata-updater`) and gasdrop_31's `gasdrop.bin` (sha256 `b0a7dab9…`, unchanged by the port). Its run with every staged folder is in the commit that
records the v0.4.1 gates run on the build machine.

Not shown here: the binaries rebuilt byte for byte elsewhere (Rust host builds embed their build paths). The host builds
its own `ferrata-day1`, `ferrata-updater` and `attest-monitor` from the bundled source, so those are not compared
with this record on the host.
