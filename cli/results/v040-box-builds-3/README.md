# The clients' v0.4.0 builds from `e93fe010` (29 Nov 2026), for the host gate and the live round trip

Superseded by [`v040-box-builds-4`](../v040-box-builds-4/README.md) (built and tested at `9ee0aabd`, which has internal
review C-8), and that by [`v040-box-builds-5`](../v040-box-builds-5/README.md), which the host gate, `provision.sh
fetch` and the runbooks name now; this one stays as history, and the gate takes none of its builds (built at
`e93fe010`, before C-8, the chain pin of `ferrata`; its `attest-monitor`, byte for byte build-4's, is not build-5's).

The builds the host gate (`deploy/testnet/v040-gates.py`, `HOST_RECORDS`), `provision.sh fetch`, the redeploy runbook
(`deploy/testnet/V040-REDEPLOY.md`) and the live round trip (`deploy/testnet/V040-LIVE-ROUNDTRIP.md`) named until then.
They replaced [`v040-box-builds-2`](../v040-box-builds-2/README.md) there, which stays as history: it was built and tested at
`9917e26c`, before `f06af1af` made the release-journal test compare the journal with the rc3 build's bytes written out
(before, it compared it with the same serializer call the code makes), so the host gate refuses its `ferrata` (review
k51 M-1). The same seven tools, built from a tree that has `f06af1af`.

Built on 29 November 2026, 19:26-19:35Z, on a 20-core desktop (Fedora 45, x86_64, glibc 2.44; 8 build jobs, nice 19)
from the tree of `lez-040-next` at `e93fe010` (`git archive e93fe010`, sha256
`e0d000764f3244684486f8a11f59d6dc936fbb6ab68da465ee944483dccc9730` with git 2.56.1; the archive's own header names
`e93fe010`, `git get-tar-commit-id`, which the script checks); LEZ v0.4.0 (`a255b42c`) beside it; host Rust 1.98.1
(`cli/rust-toolchain.toml`; `monitor/attest` has no toolchain file and built with the same 1.98.1, the toolchain
home's default); bindgen's libclang the machine's clang-libs 23.1.6 (build-2: an unpacked 23.1.5). Between `9917e26c`
and `e93fe010` the built sources differ in `cli/src/flow.rs` (`f06af1af`, the test's bytes; `1415b665`, a doc line
and a lint allowance) and `cli/src/relayer.rs` (`66d89a8d`: F-1's 18-word checkpoint jobs go to `FerrataVaultV040`'s
`submitCandidate(c, prover, seal)`, four more unit tests).

The script is [`build.sh`](build.sh) (sha256 `efaad39c2857205e5e3b29b7523b70c0a79475958b7c900755bb41b34eb8b6ed`, as
[`logs/info.log`](logs/info.log) records the copy that ran), run as
`TOOLS=<toolchains> bash build.sh <work> e93fe010498b769e8a34c034115f54ae0114f47a e0d000764f3244684486f8a11f59d6dc936fbb6ab68da465ee944483dccc9730`
with the caller's `RUST*`, `CARGO*` and `BINDGEN*` variables cleared. Every step's exit status is in
[`logs/steps.txt`](logs/steps.txt): all seven 0, then `ALL PASSED`. When a step fails or is skipped the script ends that
file in `FAILED: <steps>` and exits non-zero (review k29 L-2: build-2's script went on past failures, wrote `ALL DONE`
and exited 0, and its `steps.txt` was not committed; a failed write of that file fails the run too). The host gate
refuses the record unless that file shows each step exiting 0, then `ALL PASSED`; unless `logs/info.log` binds the
record's commit to what it built (the archive line's header commit is the first line's, and this repository's
`git archive` of that commit has the recorded sha256); and unless the committed `build.sh` is the one whose sha256
`logs/info.log` records. The logs are complete (compile lines kept), with the paths
written `<src>/` (the tree's copy), `<work>/`, `<toolchains>/` and `<home>/` and trailing blank lines dropped; the
script removes its record, and exits 1, if any of those paths is left or the tree's
`scripts/scrub_records.py --check-only` finds a machine path.

This is the script's fourth run. Three earlier runs (18:12-18:22Z, 18:57-19:07Z, 19:16-19:25Z), each with an earlier
version of the script (two review rounds made `info` and `stage` fail on any missing value or failed command, cleared
the caller's build variables, made the path scrubbing fail closed and the step log's writes checked), gave the same
seven sha256s: each run unpacked the archive afresh and rebuilt everything in the same paths, and every binary came out
byte for byte the same. The records of the first, second and fourth runs are in this branch's history (3e5b0fc2,
09bf4114, 62e2e40e); the third run's sha256s were compared with the first's when it ended, and its logs were then
replaced by the fourth's.

Not covered by this script (found by a later review, for the next rebuild): it clears only the `RUST*`, `CARGO*` and
`BINDGEN*` variables, so C compiler variables set by the caller would reach the build, and it does not refuse a Cargo
configuration file in a folder above WORK, which Cargo reads whatever `CARGO_HOME` says. For this run, info's list
shows none of `CC`, `CXX`, `CFLAGS`, `CXXFLAGS`, `CPPFLAGS`, `LDFLAGS` set (a name with a target suffix, such as
`CC_x86_64-unknown-linux-gnu`, would not show there), and no such Cargo file existed above WORK (checked read-only
after the build). A failing `date` (the step log's times), `paste` (info's list of variables) or `strings` (the journal
line's count) is not counted as a failure either; the host gate refuses a malformed step line and searches `ferrata`'s
bytes for the journal line itself.

| What | Command (SRC: the tree's copy) | Result |
|---|---|---|
| the archive | `sha256sum`, `git get-tar-commit-id`, unpacked into SRC; LEZ v0.4.0's HEAD and `git status` | the given sha256 and commit; LEZ `a255b42c`, unchanged ([`logs/archive.log`](logs/archive.log)) |
| the v0.4.0 tools | `cli/v040/build.sh SRC build --features seqnet --bin seqnet-fund --bin seqnet-txs --bin seqnet-chain` (the build mode's `ferrata`, `ferrata-relayer`, `ferrata-gasdrop` with them) | built in 195 s ([`logs/tools.log`](logs/tools.log)) |
| monitor/attest on v0.4.0's `lee_core` | `cli/v040/build.sh SRC monitor-test`, then `cargo build --release --locked` in `monitor/attest` | 4 + 28 tests passed; `attest-monitor` built ([`logs/monitor.log`](logs/monitor.log)) |
| the CLI's library and version tests on v0.4.0 | `NO_HARNESS=1 cli/v040/build.sh SRC test --lib --test lez_version --test keys` | lib 86 passed, among them `flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it`, whose source at this commit asserts the rc3 build's bytes written out; `keys` 2/2; `lez_version` 4/4 ([`logs/tests.log`](logs/tests.log)) |
| the record's checks | `build.sh`'s `checks`: that test by name in the library session as the host gate reads it, and all three sessions passed; its assertion `b"{\n  \"journal\": \"0001abff\",\n  \"kind\": \"release\"\n}"` in the source built; the `ferrata` binary's bytes searched for the line `release_burn` prints after writing `FILE.json` ("its journal written to"); `ferrata --json --seed <Foundry's public test mnemonic> keys --accounts 1` | all passed: the line is there, once; `keys` prints a typed initial key and `"lez": "v0.4.0"` ([`logs/checks.log`](logs/checks.log)) |

Their sha256s: [`SHA256SUMS`](SHA256SUMS) (also in [`logs/stage.log`](logs/stage.log) and
[`logs/info.log`](logs/info.log), with the toolchain's versions). `seqnet-txs` and `seqnet-chain` are built for the
round trip's tools and are not among the host gate's binaries.

The host gate on them: `python3 -I deploy/testnet/v040-gates.py --only host-binaries --art ART`, with ART holding these
seven, `ferrata-day1` and `ferrata-updater` of `lez/results/v0.4.0/host-binaries.sha256` and gasdrop_31's `gasdrop.bin`,
prints `PASS host-binaries` (29 November, at the commit that adds this record).

Not shown here: `ferrata release --input-out` run end to end with this binary (that needs a zone holding a burn and a
vault with an accepted checkpoint; the call is held in place by `scripts/test_verify_lez040_clients.py`'s
`test_62_the_v040_release_writes_its_journal_beside_the_input_as_rc3_does` and the bytes by the unit test above). The binaries are not committed. A release build records its build paths, so a rebuild
on another machine gives other sha256s: the operator stages these binaries, from the desktop that built them, or records
its own build of this tree the same way and names that record in `HOST_RECORDS`.
