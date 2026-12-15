# Logos Core's `lez_core` with the `public_pda` kind, on LEZ v0.4.1, for `ferrata_bridge_module` (15 December 2026)

**Where:** a 20-thread x86-64 Linux desktop, CPU proving (no GPU), 15 December 2026. **Chains:** LEZ v0.4.1's standalone
sequencer (`sequencer_service_standalone` of the v0.4.1 bundle: its mock Bedrock, blocks every 3 s) and anvil forking
Sepolia, as CI's round trip runs them ([`cli/v040/roundtrip.sh`](../../../cli/v040/roundtrip.sh),
[`scripts/ci/sequencer-roundtrip.sh`](../../../scripts/ci/sequencer-roundtrip.sh)); nothing was sent to any public network.

## 1. `lez_core` from its pull request, built with its own flake (`build/`)

`lez_core` = logos-blockchain/logos-execution-zone-module with the `public_pda` account kind: the pull request's commit
**`0da7dbb`** (rainbowpuffpuff/logos-execution-zone-module, branch `feat/public-pda-account-kind`, one commit on `main` at
`5abb440`), version 0.8.1, with its flake's pins: LEZ v0.4.1 and logos-module-builder `5f74cdb`. Built with Nix from
GitHub ([`build/scripts/build-lezcore.sh`](build/scripts/build-lezcore.sh)):

| step | result | seconds |
|---|---|---:|
| `github:rainbowpuffpuff/logos-execution-zone-module/0da7dbb…#lgx` (LEZ's `core_ffi` from source, then the module) | ok | 685 |
| `github:logos-blockchain/logos-execution-zone-module/5abb440…#lgx` (`main`, for the probe below) | ok | 25 |
| the pull request's `.#checks.x86_64-linux.unit-tests` built, then its `lez_core_module_tests` run | **84 passed** | 11 + 2 |

`.lgx` SHA-256: the pull request's `532b89a8…`, `main`'s `669efff5…` (in full in the run's
[`lezcore/lgx-sha256.txt`](../../../e2e/runs/lezcore041-2/run/lezcore/lgx-sha256.txt)). [`build/steps.txt`](build/steps.txt),
[`build/lez_core-unit-tests-pr.txt`](build/lez_core-unit-tests-pr.txt): the check only builds the tests; they were then run by
hand, `QT_QPA_PLATFORM=offscreen bin/lez_core_module_tests` in the check's output.

## 2. `ferrata_bridge_module` on LEZ v0.4.1 (`build/`)

Branch `lezcore-041` (on `main` at `2fbe0067`):

- `62ec83d4`: [`calls/src/lez.rs`](../../ferrata_bridge_module/rust-lib/calls/src/lez.rs) passes the two arguments
  `send_generic_private_transaction_with_accounts` takes from lez_core 0.7 on (`fee_params_json` "": the wallet's
  defaults, which choose the payer and price the fee; `dry_run` false) in the `lez-040` and `lez-041` builds; and
  [`e2e/lezcore041/`](../../../e2e/lezcore041/) (build-module.sh, hook.sh, run.sh).
- `632646d6`: the hook's check of the claim and the burn reads the job's reply as the module shapes it (run 1 stopped
  on it: below).

[`e2e/lezcore041/build-module.sh`](../../../e2e/lezcore041/build-module.sh): the calls crate with its feature `lez-041`,
its native tests first (88 + 1 + 1 passed: [`build/ferrata_bridge_module-native-tests.txt`](build/ferrata_bridge_module-native-tests.txt)),
then `nix build .#lgx` through logos-module-builder `5f74cdb`, as `modules/scripts/check.sh` builds it: `.lgx` SHA-256
`ba7879ba…`. logosctl `66d098d`. The round trip's tools from the same tree (the v0.4.1 CLI with `seqnet-chain`,
`crown-driver`, `ci_zone_041`); the guest programs built on 1 December, each image id its row's in
`lez/results/v0.4.1/ids-v0.4.1.tsv` and `docs/image-ids.md`; SHA-256s in [`build/tools.sha256`](build/tools.sha256).
The scripts that ran: [`build/scripts/`](build/scripts/), except the unit tests' run (above) and the edits under "Edited after the
runs" (below); they read the toolchains' paths from an `env.sh` of that desktop, which is not published.

## 3. The run ([`e2e/runs/lezcore041-2`](../../../e2e/runs/lezcore041-2)): every step ok, 580 s

`cli/v040/roundtrip.sh` with [`e2e/lezcore041/hook.sh`](../../../e2e/lezcore041/hook.sh) as its hook: CI's fork, zone
and vault steps, then the user's calls of `ferrata_bridge_module` (through logosctl, as the mini-app's view makes them)
with `lez_core` loaded beside it in one headless Logos Core. Every proof real (`RISC0_DEV_MODE` unset, r0vm 3.1.0) and
verified by the sequencer. Each call with its reply: [`run/lezcore/calls.jsonl`](../../../e2e/runs/lezcore041-2/run/lezcore/calls.jsonl).

| step | s | what it showed |
|---|---:|---|
| fork, zone, vault | 1, 57, 15 | CI's steps: Sepolia block 12344213; the attestation and bridge programs deployed through LEZ's loader; the vault under rule (B) |
| "Logos Core" | 1 | the chain service (`seqnet-chain`) started and the packages hashed; despite the step's name, Logos Core itself starts in the next step |
| probe | 8 | `ferrata_bridge_module` and `lez_core` installed from their `.lgx` and loaded, first with `main`'s `lez_core`, then with the pull request's. One entry sent alone, the bridge program's configuration PDA as `public_pda`: `main`'s `lez_core` answers `accounts_json[0] unknown kind "public_pda"`; the pull request's gets past the accounts (`wallet FFI error 1`: no wallet is open yet) |
| deposit (private) | 1 | 0.001 ETH to the user's private account /0 through the module; the vault's tree holds leaf 0 |
| operator import | 20 | Init, Register ETH, ImportRoot n=1: 3 of 3 applied |
| fees (private) | 116 | `seqnet-fund`: the faucet to the user's public /0, then public /0 → private /0 (2·10¹² base units, proven by LEZ's wallet in 109 s) |
| **claim (private, through `lez_core`)** | 191 | LEZ tx `50d974d3…` in block 137, not reverted. Accounts: 1× `private_owned`, 5× `public_pda`. Executed and proven by `lez_core` in 187 s; its fee private, paid by the user's private /0 (reserve 10,338,094); transaction 238,481 bytes, receipt 223,047 |
| claim again refused | 0 | the module refuses it before sending: `ALREADY_CLAIMED` (the nullifier is spent) |
| **burn (private, through `lez_core`)** | 165 | LEZ tx `5bd9b142…` in block 192, not reverted. Accounts: 1× `private_owned`, 3× `public_pda`. Proven in 160 s; its fee private (reserve 9,786,478); transaction 237,954 bytes |
| `lez_core`'s report | 1 | 75 reads of bridge accounts through `get_account_public` beside the chain service's: 28 equal, 47 of accounts that did not exist yet on either side (not compared), none different; 8 private reads, all equal; 2 sends, both sent |

[`run/steps.tsv`](../../../e2e/runs/lezcore041-2/run/steps.tsv); the claim's and the burn's replies:
[`claim.json`](../../../e2e/runs/lezcore041-2/run/lezcore/claim.json), [`burn.json`](../../../e2e/runs/lezcore041-2/run/lezcore/burn.json);
the probe: [`lez-probe-main.json`](../../../e2e/runs/lezcore041-2/run/lezcore/lez-probe-main.json),
[`lez-probe-pr.json`](../../../e2e/runs/lezcore041-2/run/lezcore/lez-probe-pr.json); the report:
[`lez-report.json`](../../../e2e/runs/lezcore041-2/run/lezcore/lez-report.json); the sequencer's log:
[`zone/logs/sequencer.log`](../../../e2e/runs/lezcore041-2/zone/logs/sequencer.log).

Run 1 ([`e2e/runs/lezcore041-1`](../../../e2e/runs/lezcore041-1)), with the first commit's hook: the same steps up to
the claim, which was applied as well (LEZ tx `48ee97ba…`, block 138, proven in 190 s); the hook then stopped on its own
check, which looked for `reverted` at the reply's top level (the module puts the chain service's reading of the block
under `lez.applied_per_the_chain_service`). Fixed in `632646d6`.

Run 3 ([`e2e/runs/lezcore041-3`](../../../e2e/runs/lezcore041-3)): the same packages again, after a review of the hook found
steps that could report ok without what they name. In run 3's hook, the probe fails unless `main`'s `lez_core` refuses the
kind and the pull request's takes the entry; the second claim must be refused as `ALREADY_CLAIMED`, with the holding
unchanged; the report fails if a read differs; and the hook replaces the `secrets` itself. Every step ok, 584 s:

| step | s | what it showed |
|---|---:|---|
| **claim (private, through `lez_core`)** | 192 | LEZ tx `dbd47623…` in block 138, not reverted. Accounts: 1× `private_owned`, 5× `public_pda`. Proven in 187 s |
| claim again refused | 0 | `ALREADY_CLAIMED`; the holding unchanged |
| **burn (private, through `lez_core`)** | 166 | LEZ tx `af3f00c9…` in block 193, not reverted. Accounts: 1× `private_owned`, 3× `public_pda`. Proven in 160 s |
| `lez_core`'s report | 0 | 86 reads: 31 equal, 55 of accounts that did not exist yet on either side, none different; 9 private reads, all equal; 2 sends, both sent |

[`run/steps.tsv`](../../../e2e/runs/lezcore041-3/run/steps.tsv), [`claim.json`](../../../e2e/runs/lezcore041-3/run/lezcore/claim.json),
[`burn.json`](../../../e2e/runs/lezcore041-3/run/lezcore/burn.json).

## What this does not show

- The sequencer runs standalone (its mock Bedrock); the light client's committee and the vault's verifier are CI's
  stand-ins (anvil has no beacon chain). The deposit goes through the chain service (`seqnet-chain`), not through Logos
  Core's `eth_rpc_module` and `tx_sender_module`.
- No checkpoint and no release: the burn is applied on the zone; the release side is CI's round trip's.

## Edited after the runs

By hand, nothing else changed:

- In runs 1 and 2, the values of `secrets` in `lez_core`'s send replies (each transaction's shared secrets; the
  accounts are the public BIP-39 test phrase's, on a throwaway zone) are replaced with a placeholder.
- In `build/ferrata_bridge_module-native-tests.txt` and `build/tools.sha256`, the desktop's home directory is `<desktop>`.
- A note was added at the top of each run's `README.md`.
