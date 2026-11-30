# The clients' v0.4.0 builds from the integrated tree (29 Nov 2026), for the live round trip

Superseded by [`v040-box-builds-3`](../v040-box-builds-3/README.md) (built and tested at `e93fe010`, after `f06af1af`),
and later by builds 4 and 5; the host gate, `provision.sh fetch` and the runbooks name
[`v040-box-builds-5`](../v040-box-builds-5/README.md) now. This one stays as history, and the gate takes none of its
builds (its `ferrata` was built and tested at `9917e26c`, before `f06af1af`).

The builds the live round trip (`deploy/testnet/V040-LIVE-ROUNDTRIP.md`) and the host gate
(`deploy/testnet/v040-gates.py`, `HOST_RECORDS`) named until then. They replaced
[`v040-box-builds-1`](../v040-box-builds-1/README.md) there: that `ferrata` was built from the tree of `402af36e`'s
parent, before `fce182ac` made `ferrata release --input-out FILE.input` write the release's journal `FILE.json` on
LEZ v0.4.0, so the round trip stopped at step 2.8 (`ferrata-bridge-release` needs both files).

Built on 29 November 2026 on a 20-core desktop (Fedora 45, x86_64, glibc 2.44; 8 build jobs) from the tree of
`lez-040-r3` at `9917e26c` (`git archive 9917e26c`, sha256 `e64ba157aa0f23655b8cf7c03a11f6722910ad69f951504a46b3ae481974f222`
with git 2.56.1; the commit in `logs/info.log` is the one the script was given), whose `cli/`, `monitor/`, `lez/`, `crates/`, `bridge/`, manifests and
toolchain file are those of `d86b4eb0` (the published `lez-040`) and whose `cli/src/flow.rs` is `fce182ac`'s; LEZ
v0.4.0 (`a255b42c`) beside it; host Rust 1.98.1 (`cli/rust-toolchain.toml`); bindgen's libclang 23.1.5. The script is
[`build.sh`](build.sh) (its steps and their exits in `logs/`, paths written `<src>/`, `<work>/`, `<home>/`; compile
lines dropped):

| What | Command (SRC: the tree's copy) | Result |
|---|---|---|
| the v0.4.0 tools | `cli/v040/build.sh SRC build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain` (the build mode's `ferrata`, `ferrata-relayer`, `ferrata-gasdrop` with them) | built ([`logs/tools.log`](logs/tools.log)) |
| monitor/attest on v0.4.0's `lee_core` | `cli/v040/build.sh SRC monitor-test`, then `cargo build --release --locked` in `monitor/attest` | 4 + 28 tests passed; `attest-monitor` built ([`logs/monitor.log`](logs/monitor.log)) |
| the CLI's library and version tests on v0.4.0 | `NO_HARNESS=1 cli/v040/build.sh SRC test --lib --test lez_version --test keys` | lib 82 passed, among them `flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it` (the journal file written beside the input and read back; at this commit the test compared it with the same serializer call the code makes: the rc3 build's bytes written out came later); `keys` 2/2; `lez_version` 4/4 ([`logs/tests.log`](logs/tests.log)) |
| the `ferrata` binary of this record itself | its bytes searched for the line `release_burn` prints after writing `FILE.json` ("its journal written to"); `ferrata --json --seed <Foundry's public test mnemonic> keys --accounts 1` | the line is there, once; `keys` prints a typed initial key and `"lez": "v0.4.0"` ([`logs/checks.log`](logs/checks.log)) |

Their sha256s: [`SHA256SUMS`](SHA256SUMS) (also in [`logs/info.log`](logs/info.log), with the toolchain's versions).

Not shown here: `ferrata release --input-out` run end to end with this binary (that needs a zone holding a burn and a
vault with an accepted checkpoint; the call is held in place by `scripts/test_verify_lez040_clients.py` test 62 and the
bytes by the unit test above). A release build records its build paths, so a rebuild on another machine gives other
sha256s: the operator stages these binaries, from the desktop that built them, or records its own build of this tree
the same way and names that record in `HOST_RECORDS`.
