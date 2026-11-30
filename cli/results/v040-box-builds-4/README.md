# The clients' v0.4.0 builds from `9ee0aabd` (30 Nov 2026), for the host gate and the live round trip

Superseded by [`v040-box-builds-5`](../v040-box-builds-5/README.md) (built and tested at `64a93fdc`, with the relayer's
fixes of internal review C-18 to C-22 and the attestation monitor's): the host gate, `provision.sh fetch` and the
runbooks name that record now; this one stays as history (`9ee0aabd` is `75d3b6a4` since the history rewrite of 30
November 2026, `docs/history-map.tsv`).

The builds the host gate (`deploy/testnet/v040-gates.py`, `HOST_RECORDS`), `provision.sh fetch`, the redeploy runbook
(`deploy/testnet/V040-REDEPLOY.md`) and the live round trip (`deploy/testnet/V040-LIVE-ROUNDTRIP.md`) named until then.
They replaced [`v040-box-builds-3`](../v040-box-builds-3/README.md) there, which stays as history: it was built at
`e93fe010`, before the relayer's and `ferrata`'s fixes of internal review C-3, C-7 and C-8 (merged from
`lez-040-sec`), among them C-8, `ferrata`'s chain pin (the chain id required, checked before each send and signed into
it), so the host gate refuses its `ferrata` (`chain_pin_problem`). The same seven tools, built from a tree that has
those fixes.

Built on 30 November 2026, 03:24-03:34Z, on a 20-core desktop (Fedora 45, x86_64, glibc 2.44; 8 build jobs, nice 19)
from the tree of `lez-040-next` at `9ee0aabd` (`git archive 9ee0aabd`, sha256
`9dafb1a416ecfa698af616a9b97cee5f0400b0086b719372a0ba762dc3d079cc` with git 2.56.1; the archive's own header names
`9ee0aabd`, `git get-tar-commit-id`, which the script checks); LEZ v0.4.0 (`a255b42c`) beside it; host Rust 1.98.1
(`cli/rust-toolchain.toml`; `monitor/attest` has no toolchain file and built with the same 1.98.1, the toolchain
home's default); bindgen's libclang the machine's clang-libs 23.1.6. Between `e93fe010` and `9ee0aabd` the manifests
and lockfiles these builds use (`cli/`, `cli/wallet/`, `monitor/attest/` and their `lockfiles/`), the toolchain file and
`cli/v040/build.sh` are unchanged (`monitor/`'s and a Logos module's are not, but no build here uses them); the built
sources differ in `cli/src` (`eth.rs`,
`main.rs`, `flow.rs`, `lez.rs`, `logos_send.rs`, `relayer.rs`, `relayerd.rs`, `bin/seqnet_chain.rs`: C-3, C-7 and
C-8, the relayer's fee and gas bounds, replacement of stuck transactions and its state directory bound to one chain,
vault and account, and the chain pin of every signed send) and `cli/tests` (`lez_version.rs`, which the tests step runs;
`e2e.rs` and `relayer_crash.rs`, which no step here builds); `monitor/attest` is unchanged, and its `attest-monitor`
came out byte for byte build-3's.

The script is [`build.sh`](build.sh) (sha256 `ebfcbb76176d478d0600e65cc1084eaebae61f936e167c88ea9df03ac780f70a`, as
[`logs/info.log`](logs/info.log) records the copy that ran), run as
`TOOLS=<toolchains> bash build.sh <work> 9ee0aabdb84dcf615507a2d927fdd97ae9e74d67 9dafb1a416ecfa698af616a9b97cee5f0400b0086b719372a0ba762dc3d079cc`.
It is build-3's script with fixes for the gaps that record's README listed and for more found by this rebuild's
reviews: the build starts again under `env -i`, keeping only PATH, TOOLS, LIBCLANG_PATH and FERRATA_SCRUB_DENY (the
last for the final scrub only), so no caller variable (RUSTFLAGS, RUSTC_WRAPPER, CC_<target>,
CFLAGS, ...) reaches it (the restart is marked by an argument, and the restarted script refuses any other variable it
sees; info lists the environment's names); it refuses a Cargo configuration file in WORK, any folder
above it, or CARGO_HOME; its temporary files stay in WORK; it checks that src.tar is there before it cleans anything;
and a failing `date`, `paste`, `strings`, seed write or removal, or log write in `info` or `checks` fails the run. Every step's exit status is in
[`logs/steps.txt`](logs/steps.txt): all seven 0, then `ALL PASSED`. When a step fails or is skipped the script ends that
file in `FAILED: <steps>` and exits non-zero (a failed write of that file fails the run too). The host gate refuses the
record unless that file shows each step exiting 0, then `ALL PASSED`; unless `logs/info.log` binds the record's commit
to what it built (the archive line's header commit is the first line's, and this repository's `git archive` of that
commit has the recorded sha256); unless the committed `build.sh` is the one whose sha256 `logs/info.log` records; and
unless that commit's source has the release-journal test's rc3-bytes assertion and C-8's statements. The logs are
complete (compile lines kept), with the paths written `<src>/` (the tree's copy), `<work>/`, `<toolchains>/` and
`<home>/` and trailing blank lines dropped; the script removes its record, and exits 1, if any of those paths is left
or the tree's `scripts/scrub_records.py --check-only` finds a machine path (or a name the caller's deny rule matches).

This is the script's third run. Two earlier runs (02:18-02:28Z and 02:55-03:04Z), each with an earlier version of the
script (two reviews made its `env -i` restart independent of the caller's variables, kept the caller's scrub deny rule
for the final scrub and checked the log writes of `info` and `checks`), gave the same seven sha256s: each run unpacked the archive afresh and
rebuilt everything in the same paths, and every binary came out byte for byte the same. Their records are in this
branch's history (08d1c041, ead327bd). No deny rule was set for this run: the desktop's host name is too short to be
one (the built-in checks for home directories and process paths applied).

Not covered by this script (found by the last review, for the next rebuild; none of it applies to this run): a caller
who deliberately runs it as `bash build.sh --clean-env ...` under an `env -i` of their own skips the restart, and the
restarted script's check of its environment sees only variables with shell names (`compgen -e`), so a `CC_<target>`
variable or an exported function would get through (an ordinary call, as this one, always restarts under `env -i`,
which drops both), and the check's `|| true` would also hide a failing `grep`; the script's sha256 is taken at the info
step, not at the start, so an edit during a run would be recorded as the script that ran (this one was not edited);
and the deny rule's value, while not in the steps' environment, stays readable in the restarted shell's `/proc`
environment to processes of the same user.

| What | Command (SRC: the tree's copy) | Result |
|---|---|---|
| the archive | `sha256sum`, `git get-tar-commit-id`, unpacked into SRC; no Cargo configuration outside the tree; LEZ v0.4.0's HEAD and `git status` | the given sha256 and commit; none; LEZ `a255b42c`, unchanged ([`logs/archive.log`](logs/archive.log)) |
| the v0.4.0 tools | `cli/v040/build.sh SRC build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain` (the build mode's `ferrata`, `ferrata-relayer`, `ferrata-gasdrop` with them) | built in 194 s ([`logs/tools.log`](logs/tools.log)) |
| monitor/attest on v0.4.0's `lee_core` | `cli/v040/build.sh SRC monitor-test`, then `cargo build --release --locked` in `monitor/attest` | 4 + 28 tests passed; `attest-monitor` built ([`logs/monitor.log`](logs/monitor.log)) |
| the CLI's library and version tests on v0.4.0 | `NO_HARNESS=1 cli/v040/build.sh SRC test --lib --test lez_version --test keys` | lib 104 passed, among them `flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it`, whose source at this commit asserts the rc3 build's bytes written out, and the 18 relayer tests added since build-3 (C-3, C-7, C-8), such as `relayerd::tests::eth_send_signs_with_the_pinned_chain_id` and `eth_send_refuses_an_endpoint_that_moved_to_another_chain`; `keys` 2/2; `lez_version` 4/4 ([`logs/tests.log`](logs/tests.log)) |
| the record's checks | `build.sh`'s `checks`: that test by name in the library session as the host gate reads it, and all three sessions passed; its assertion `b"{\n  \"journal\": \"0001abff\",\n  \"kind\": \"release\"\n}"` in the source built; the `ferrata` binary's bytes searched for the line `release_burn` prints after writing `FILE.json` ("its journal written to"); `ferrata --json --seed <Foundry's public test mnemonic> keys --accounts 1` | all passed: the line is there, once; `keys` prints a typed initial key and `"lez": "v0.4.0"` ([`logs/checks.log`](logs/checks.log)) |

Their sha256s: [`SHA256SUMS`](SHA256SUMS) (also in [`logs/stage.log`](logs/stage.log) and
[`logs/info.log`](logs/info.log), with the toolchain's versions). `seqnet-txs` and `seqnet-chain` are built for the
round trip's tools and are not among the host gate's binaries.

The host gate on them: `python3 -I deploy/testnet/v040-gates.py --only host-binaries --art ART`, with ART holding these
seven, `ferrata-day1` and `ferrata-updater` of `lez/results/v0.4.0/host-binaries.sha256` and gasdrop_31's `gasdrop.bin`,
prints `PASS host-binaries` (30 November, at the commit that adds this record).

The record's own metadata without the binaries, through the gate's same predicates (steps, archive digest, script,
C-8, the release-journal test; the three lists of sha256s equal): `python3 -I scripts/verify.py
v040-client-build-record` (in `verify.py --all`, CI's `verify` job; its tamper tests in `scripts/test_verify.py`), until
build-5 replaced this record there; the check now reads build-5's, and the gate's C-18 to C-22 check refuses this one.

Not shown here: `ferrata release --input-out` run end to end with this binary (that needs a zone holding a burn and a
vault with an accepted checkpoint; the call is held in place by `scripts/test_verify_lez040_clients.py`'s
`test_62_the_v040_release_writes_its_journal_beside_the_input_as_rc3_does` and the bytes by the unit test above), nor
C-8's chain pin exercised by this binary against a live endpoint: its source is checked by the gate; `eth::send`'s
chain check and signing for the pinned chain by the library tests above (`relayerd::tests::eth_send_*`, against
stand-in endpoints); the `--chain-id` requirement of the CLI's Ethereum commands only by `cli/tests/e2e.rs`, which this
record does not run. The binaries are not committed. A release build records its
build paths, so a rebuild on another machine gives other sha256s: the operator stages these binaries, from the desktop
that built them, or records its own build of this tree the same way and names that record in `HOST_RECORDS`.
