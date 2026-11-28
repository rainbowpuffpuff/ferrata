# The clients' v0.4.0 builds and tests on the build box (28 Nov 2026)

Two calls on the build box (16 cores), 28 November 2026, from branch `lez-040r-clients` (the CLI change of 6bb8cf1e
and the tree of 402af36e's parent); each command ran on a copy of the tree (the v0.4.0 scripts rewrite manifests), with
LEZ v0.4.0 (`a255b42c`) beside it. Logs (compile lines dropped; paths written `<box>/` and `<spike>/`) in [`logs/`](logs/).

| What | Command | Result |
|---|---|---|
| the CLI's library and version tests on v0.4.0, with `ferrata keys`'s initial keys | `NO_HARNESS=1 cli/v040/build.sh SRC test --lib --test lez_version --test keys` | lib 80 passed (among them `seed::tests::public_accounts_have_their_initial_key_on_v040_only`), `keys` 2/2, `lez_version` 3/3 ([`logs/v040-test-keys.log`](logs/v040-test-keys.log)) |
| the v0.4.0 tools for the live runs (release) | `cli/v040/build.sh SRC build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain` (with the build mode's `ferrata`, `ferrata-relayer`, `ferrata-gasdrop`) | built ([`logs/tools.log`](logs/tools.log); their sha256s in [`SHA256SUMS`](SHA256SUMS)); used by `e2e/runs/v040-roundtrip-1`, `cli/results/v040-version-matrix-1` |
| monitor/attest on v0.4.0's `lee_core` | `cli/v040/build.sh SRC monitor-test`, then `cargo build --release --locked` (lockfile `monitor/attest/lockfiles/Cargo.lock.v0.4.0`) | 4 + 28 tests passed; `attest-monitor` built ([`logs/monitor.log`](logs/monitor.log)); it read and decoded a v0.4.0 instance in `e2e/runs/v040-roundtrip-1/run/clients/` |
| the bridge module's calls crate on v0.4.0 | `modules/scripts/v040-calls.sh SRC ferrata_bridge_module` | PASS: 74 + 1 + 1 tests; its `call` example built ([`logs/calls.log`](logs/calls.log)); that example drove the module through the chain service in `e2e/runs/v040-roundtrip-1` |
| CI's tag-independent round-trip tools | `cargo build --release --locked -p methods -p ferrata-e2e` (bridge/), `cargo +1.98.1 build --release --locked --bin ci_zone` (checkpoint/fidelity) | built ([`logs/rt.log`](logs/rt.log)) |
| the CLI's release candidate build (v0.4.0-rc1) with `tests/keys.rs` | `RISC0_SKIP_BUILD=1 cargo test --locked --lib --test keys --test lez_version` | **not run**: the build stopped in `pcsc-sys`'s build script (no libpcsclite on the build box; [`logs/rc1-test.log`](logs/rc1-test.log)). GitHub's cli job installs it and runs `cargo test --locked` there |
