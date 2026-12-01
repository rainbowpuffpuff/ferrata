# Porting Ferrata from LEZ v0.4.0 to LEZ v0.4.1

**Status of 1 December 2026. The port is in progress: nothing on this page claims that Ferrata works on v0.4.1 beyond
what the Status column shows, and every status other than "not started" names its evidence.**

LEZ v0.4.1 (tag `v0.4.1`, commit `34782113`, the merge of
[logos-execution-zone#1175](https://github.com/logos-blockchain/logos-execution-zone/pull/1175), released 30 November
2026) is 53 commits and 121 files after v0.4.0 (`a255b42c`; `git diff --stat a255b42c 34782113`: 3,700 insertions,
1,226 deletions). It contains the pre-release `v0.4.0-rc5`'s changes, which [port-v0.4.0.md](port-v0.4.0.md) row C20
did not port (#1157, #1159, #1160, #1161), and #1165, #1168, #1170, #1171 and #1174. Its RISC Zero pins are v0.4.0's
(risc0-zkvm 3.1.0, risc0-build 3.0.7, risc0-binfmt 3.0.6, risc0-zkos-v1compat 2.2.3). This page lists every change in
that range that touches Ferrata, the Ferrata files it touches and its status.

## How the port is done

- **v0.4.0 and rc3 stay as they are.** v0.4.1 is a new selector tag, `lez/scripts/lez-select.sh v0.4.1` (Cargo feature
  `lez-041`, which implies `lez-040`), added as v0.4.0 was: the committed selection stays v0.4.0-rc1, the test
  network's builds stay rc3, v0.4.0 stays selectable and its CI jobs and records are unchanged. Code that differs on
  v0.4.1 is behind `lez-041`; the v0.4.0 code it replaces keeps building as before.
- **Status words**, as in [port-v0.4.0.md](port-v0.4.0.md): *not started*; *building* (work on this branch, named by
  commit); *tested on v0.4.1* (a named test passes against v0.4.1, and a CI job runs it on v0.4.1 on every push without
  `continue-on-error`); *recorded run* (a run on v0.4.1 is recorded in the repository; its path is in the Evidence
  column); *not ported* (a change Ferrata does not follow, argued in LEZ's own words). The v0.4.1 CI jobs are
  `continue-on-error` until a GitHub run of them passes, so no row is *tested on v0.4.1* yet. A row takes the weakest
  status of its parts.

## The changes that touch Ferrata

| # | Change (LEZ pull request) | What it means for Ferrata | Ferrata files | Status | Evidence |
|---|---|---|---|---|---|
| C1 | Signatures bound to the zone ([#1168](https://github.com/logos-blockchain/logos-execution-zone/pull/1168)): every signer signs SHA-256(keyed prefix ‖ zone ‖ message hash ‖ next keys), the prefixes `/LEE/v0.4/KeyedMessage/{Public,Privacy}/`; a state carries its zone (sha256 of the channel id and the genesis hash once genesis applies); RPC `getZoneId`; LEZ's wallet reads it or pins `zone_id`; `WalletSequencerClient::get_zone_id` is a required method | Every Ferrata signer of a LEZ transaction passes the zone; every client reads it from its sequencer before signing; a v0.4.0 build's signature is refused on v0.4.1, so the clients tell the two apart | `lez/harness/src/compat.rs`, `lez/harness/src/private.rs`, `lez/updater/sequencer/src/compat.rs`, `lez/updater/sequencer/src/day1.rs`, `lez/live/driver/src/private.rs`, `cli/src/attest.rs`, `cli/src/lezver.rs`, `modules/ferrata_bridge_module/rust-lib/calls/src/lezkey040.rs`, `net.rs`, `deploy/testnet/web/wallet/` | not started | |
| C2 | The genesis salt ([#1168](https://github.com/logos-blockchain/logos-execution-zone/pull/1168)): `GenesisConfig.salt` required; genesis deposit op ids and the zone depend on it; `InitChannelParams` and `SequencerStakeConfig` carry it; committee approvals (system upgrades, slashes) sign channel id and salt | The zone scripts write a fresh salt into every new chain's config; readers of the stake config decode the salt | `checkpoint/attestor/zone-lib.sh`, `zone-v040.sh`, `deploy/testnet/`, `deploy/testnet/web/explorer/assets/lez040.js`, `scripts/verifylib/lez.py` | not started | |
| C3 | The note keystream keyed by the post-state commitment ([#1165](https://github.com/logos-blockchain/logos-execution-zone/pull/1165)), and with it a new privacy circuit image id | Ferrata's own decryptions take the commitment; the privacy circuit's id follows the build | `lez/harness/tests/lez040.rs`, `lez/harness/tests/privacy_suite.rs`, `scripts/privacy/` | not started | |
| C4 | A deployed program's ELF at most 8 PT_LOAD segments and 4 MiB of loadable memory ([#1165](https://github.com/logos-blockchain/logos-execution-zone/pull/1165)) | Every guest Ferrata deploys must fit; a deploy over the caps fails in LEZ's loader | `lez/guests/*`, `lez/scripts/guest-ids.sh`, the deployers | not started | |
| C5 | Small-order Ed25519 keys refused as stake keys; a staked key the channel refuses left out of the committee ([#1165](https://github.com/logos-blockchain/logos-execution-zone/pull/1165)) | Keys Ferrata stakes or accepts must not be small-order | `checkpoint/attestor/`, `lez/crown/driver/` | not started | |
| C6 | Logos Blockchain 0.4.0 and zone-sdk v0.2.1 ([#1160](https://github.com/logos-blockchain/logos-execution-zone/pull/1160), [#1174](https://github.com/logos-blockchain/logos-execution-zone/pull/1174)) | The drivers' lockfiles, the zone scripts' node and the zone-reading tool follow | `lez/lockfiles/v0.4.1.patch`, `checkpoint/attestor/zone-lib.sh`, `zone-bundle.sh`, `checkpoint/fidelity-lez-0-4-0/` | building | `04852b86` (lockfiles/v0.4.1.patch: the live and crown drivers' and the updater's sequencer backend's lockfiles on Logos Blockchain 0.4.0 and zone-sdk v0.2.1; the workspace's lockfile is v0.4.0's) |
| C7 | The core FFI's sequencer start takes a home and JSON options; `setup` and `start` move into `sequencer_service`'s library ([#1161](https://github.com/logos-blockchain/logos-execution-zone/pull/1161)) | Ferrata calls `sequencer_service` by its command line; the flags and variables it passes must mean the same | `checkpoint/attestor/zone*.sh`, `e2e/seqnet/`, `cli/v040/*.sh` | not started | |
| C8 | A follower joins a channel from its unfinalized genesis ([#1171](https://github.com/logos-blockchain/logos-execution-zone/pull/1171)) | The zone scripts' followers come online sooner | `checkpoint/attestor/zone*.sh` | not started | |
| C9 | Ferrata's guests rebuilt on v0.4.1 (same RISC Zero; `lee_core` changed) | New image ids for v0.4.1, in their own table | `lez/results/v0.4.1/` | not started | |
| C10 | The checkpoint's LEZ block parser on v0.4.1's blocks | If v0.4.1's inscribed blocks parse as v0.4.0's, the v0.4.0 checkpoint programs and `FerrataVaultV040`'s pins carry over | `checkpoint/crates/checkpoint-core/src/lez_0_4_0/` | not started | |

The other pull requests in the range change nothing Ferrata uses: LEZ's Cucumber tests (#1157), its Nix flake (#1159)
and its `logosctl` Docker image (#1170).

## The selector, CI and the checks

| # | Item | Status | Evidence |
|---|---|---|---|
| S1 | `lez-select.sh v0.4.1`: the tag, its commit, feature `lez-041`, `lez/lockfiles/v0.4.1.patch`, v0.4.0's RISC Zero pins and loader path | building | `04852b86` (`python3 -I lez/scripts/test_lez_select.py`, which CI's `links` job runs: every tag and back, v0.4.1 among them; `python3 -I scripts/verify.py lez040-selector` still passes) |
| S2 | CI: `lez-041` (five shards), `lez-041-privacy`, `lez-041-guests` in ci.yml, `continue-on-error` | not started | |
| S3 | `scripts/verify.py lez041-*` | not started | |
