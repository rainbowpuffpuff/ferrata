# The clients' v0.4.0 builds from `64a93fdc` (30 Nov 2026), for the host gate and the live round trip

The builds the host gate (`deploy/testnet/v040-gates.py`, `HOST_RECORDS`), `provision.sh fetch`, the redeploy runbook
(`deploy/testnet/V040-REDEPLOY.md`) and the live round trip (`deploy/testnet/V040-LIVE-ROUNDTRIP.md`) name. They
replace [`v040-box-builds-4`](../v040-box-builds-4/README.md) there, which stays as history: it was built at
`9ee0aabd` (`75d3b6a4` since the history rewrite of 30 November 2026, `docs/history-map.tsv`), before the relayer's
fixes of internal review C-18 to C-22 (`docs/security/internal-review-2026-11-27.md`: a release booked only once its
transaction is `--confirmations` deep, the fee fields the relayer priced sent to the Logos route, a gas drop settled
from its own credit, every Ethereum request bounded, real-node tests that fail without their node) and the attestation
monitor's C-14 to C-16 (its commands bounded, a divergence kept, an unreadable instance reported as unhealthy). Build-4
has C-8, which the gate checks in the record's source; the gate now also requires the tests internal review names for
C-18 to C-22 passing in the record's library session (`relayer_fixes_problem`), which refuses build-4's record. The same seven tools, built from a tree that has them.

Built on 30 November 2026, 19:15-19:24Z, on a 20-core desktop (Fedora 45, x86_64, glibc 2.44; 8 build jobs, nice 19)
from the tree of `lez-040-next` at `64a93fdc` (`git archive 64a93fdc`, sha256
`5f310602cbd7068bb4990728f4943b1768ddfce33c73b1e68236549a5fce8277` with git 2.56.1; the archive's own header names
`64a93fdc`, `git get-tar-commit-id`, which the script checks); LEZ v0.4.0 (`a255b42c`) beside it; host Rust 1.98.1
(`cli/rust-toolchain.toml`; `monitor/attest` has no toolchain file and built with the same 1.98.1, the toolchain
home's default); bindgen's libclang the machine's clang-libs 23.1.6; Foundry's anvil 1.3.6 (the version CI pins) for
the relayer's real-node tests. Between `75d3b6a4` and `64a93fdc` the manifests and lockfiles of `cli/` and
`cli/wallet/`, the toolchain file and `cli/v040/build.sh` are unchanged; `monitor/attest/`'s manifest and lockfile add
`libc` (its commands' process groups killed at their deadline), and `lez/scripts/lez-select.sh` compares a count
portably; the built sources differ in `cli/src` (`eth.rs`, `logos_send.rs`, `relayer.rs`, `relayerd.rs`) and
`monitor/attest/src` (`alert.rs`, `child.rs`, new, `lib.rs`, `main.rs`, `source.rs`, `watch.rs`), with their tests.
All seven binaries differ from build-4's.

The script is [`build.sh`](build.sh) (sha256 `9cddff0188bbf7522b5b2fc0fa4fd774d33176a2bb15515ad9b143699d6962df`, as
[`logs/info.log`](logs/info.log) records the copy that ran), run as
`TOOLS=<toolchains> bash build.sh <work> 64a93fdcf5b66576643487ddbba1da5568ddacc2 5f310602cbd7068bb4990728f4943b1768ddfce33c73b1e68236549a5fce8277`.
It is build-4's script with the three gaps that record's README named closed as far as a script can: the restarted
script reads its environment exactly as it was started (`/proc/self/environ`, by a `python3 -I` called by its full
path, which no function imported from the environment can replace: bash imports none whose name holds a slash), so a
leaked `CC_<target>` variable, a name holding a newline or an exported function is refused, and any failure of that
check stops the script. These guard against a leaked or forgotten variable, not against a crafted environment: a
`BASH_ENV` file, or an exported function named like a builtin that runs before the check (`[`, `exec`), can defeat both
the restart and the check, whether or not the caller passes `--clean-env` (`bash -p build.sh ...`, which ignores both,
closes that; this run was an ordinary `bash build.sh` call from a shell that sets neither); the caller's
FERRATA_SCRUB_DENY comes through on file descriptor 3, never in the environment, and only the final scrub gets it (info
says whether one was set, not its value, and an empty one as ignored, as the scrubber ignores it); and the script's
sha256 is taken when it starts and must be the same at the info step. The final verdict's read of the step log is
checked too. TOOLS/.foundry/bin comes on the script's PATH right after TOOLS/.cargo/bin and before the caller's, so
Foundry's anvil comes from the toolchain home, read-only, as the Rust toolchain does (the script does not refuse another anvil if that one is missing; for this run the
desktop's PATH had no other), and info records its version. As before: the build starts again under `env -i`
(PATH, TOOLS and LIBCLANG_PATH kept; the restart marked by an argument), refuses a Cargo configuration file in WORK,
above it or in CARGO_HOME, keeps its temporary files in WORK, and every step's exit status is in
[`logs/steps.txt`](logs/steps.txt): all seven 0, then `ALL PASSED`. When a step fails or is skipped the script ends that
file in `FAILED: <steps>` and exits non-zero. The host gate refuses the record unless that file shows each step exiting
0, then `ALL PASSED`; unless `logs/info.log` binds the record's commit to what it built (the archive line's header
commit is the first line's, and this repository's `git archive` of that commit has the recorded sha256); unless the
committed `build.sh` is the one whose sha256 `logs/info.log` records; unless that commit's source has the
release-journal test's rc3-bytes assertion and C-8's statements; and unless the library session shows every test internal
review names for the relayer's C-18 to C-22 passing (its reviews of the fixes' too; a later change inside an existing
test's body is not seen by name). The logs are complete (compile lines kept), with the
paths written `<src>/` (the tree's copy), `<work>/`, `<toolchains>/` and `<home>/` and trailing blank lines dropped;
the script removes its record, and exits 1, if any of those paths is left or the tree's
`scripts/scrub_records.py --check-only` finds a machine path (or a name the caller's deny rule matches).

This is the script's third run at `64a93fdc`. The first (18:07-18:17Z), before Foundry's anvil was on the script's
PATH, ended `FAILED: tests checks`: the relayer's two real-node tests refused to run without their node (as C-22 has
them do, instead of passing as no-ops), and the script stopped there and recorded it, as it should (its logs were
replaced by the next run's). The second (18:18-18:27Z, the script before two reviews made its environment check read
the environment exactly and checked the verdict's read) passed and gave the same seven sha256s; its record is in this
branch's history (31756011b). No deny rule was set (the desktop's host name is too short to be one).

| What | Command (SRC: the tree's copy) | Result |
|---|---|---|
| the archive | `sha256sum`, `git get-tar-commit-id`, unpacked into SRC; no Cargo configuration outside the tree; LEZ v0.4.0's HEAD and `git status` | the given sha256 and commit; none; LEZ `a255b42c`, unchanged ([`logs/archive.log`](logs/archive.log)) |
| the v0.4.0 tools | `cli/v040/build.sh SRC build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain` (the build mode's `ferrata`, `ferrata-relayer`, `ferrata-gasdrop` with them) | built in 196 s ([`logs/tools.log`](logs/tools.log)) |
| monitor/attest on v0.4.0's `lee_core` | `cli/v040/build.sh SRC monitor-test`, then `cargo build --release --locked` in `monitor/attest` | 9 + 35 tests passed; `attest-monitor` built ([`logs/monitor.log`](logs/monitor.log)) |
| the CLI's library and version tests on v0.4.0 | `NO_HARNESS=1 cli/v040/build.sh SRC test --lib --test lez_version --test keys` | lib 114 passed, among them `flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it`, whose source at this commit asserts the rc3 build's bytes written out, and the relayer's real-node tests `relayerd::tests::a_release_is_booked_only_once_deep_and_one_reorganised_away_is_sent_again` (C-18) and `pending_transaction_is_replaced_only_after_its_timeout_and_below_the_cap` against a local anvil; `keys` 2/2; `lez_version` 4/4 ([`logs/tests.log`](logs/tests.log)) |
| the record's checks | `build.sh`'s `checks`: that test by name in the library session as the host gate reads it, and all three sessions passed; its assertion `b"{\n  \"journal\": \"0001abff\",\n  \"kind\": \"release\"\n}"` in the source built; the `ferrata` binary's bytes searched for the line `release_burn` prints after writing `FILE.json` ("its journal written to"); `ferrata --json --seed <Foundry's public test mnemonic> keys --accounts 1` | all passed: the line is there, once; `keys` prints a typed initial key and `"lez": "v0.4.0"` ([`logs/checks.log`](logs/checks.log)) |

Their sha256s: [`SHA256SUMS`](SHA256SUMS) (also in [`logs/stage.log`](logs/stage.log) and
[`logs/info.log`](logs/info.log), with the toolchain's versions). `seqnet-txs` and `seqnet-chain` are built for the
round trip's tools and are not among the host gate's binaries.

The host gate on them: `python3 -I deploy/testnet/v040-gates.py --only host-binaries --art ART`, with ART holding these
seven, `ferrata-day1` and `ferrata-updater` of `lez/results/v0.4.0/host-binaries.sha256` and gasdrop_31's `gasdrop.bin`,
prints `PASS host-binaries` (30 November, at the commit that adds this record).

Not shown here: `ferrata release --input-out` run end to end with this binary (that needs a zone holding a burn and a
vault with an accepted checkpoint; the call is held in place by `scripts/test_verify_lez040_clients.py`'s
`test_62_the_v040_release_writes_its_journal_beside_the_input_as_rc3_does` and the bytes by the unit test above), nor
C-8's chain pin exercised by this binary against a live endpoint: its source is checked by the gate; `eth::send`'s
chain check and signing for the pinned chain by the library tests above (`relayerd::tests::eth_send_*`, against
stand-in endpoints); the `--chain-id` requirement of the CLI's Ethereum commands only by `cli/tests/e2e.rs`, which this
record does not run. The binaries are not committed. A release build records its build paths, so a rebuild on another
machine gives other sha256s: the operator stages these binaries, from the desktop that built them, or records its own
build of this tree the same way and names that record in `HOST_RECORDS`.
