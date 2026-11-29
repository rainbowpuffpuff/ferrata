# seqnet logoseth-6: the mini-app's round trip and admin through Logos Core's own modules, the module at `21f9edbd` (RFP-022 U.1), 29 November 2026

`e2e/seqnet/run.sh logoseth logoseth-6` ([`hook-logoseth.sh`](../../seqnet/hook-logoseth.sh)) on a 20-core desktop with
the tree at `21f9edbd` of `lez-040-lezcore`: the bridge program of this tree (`ferrata_bridge_lezfee`, sha256
`a17854cc…`), `ferrata_bridge_module` `2a553f7f…` and `lez_core` with both our patches `cd2c8199…`
([`modules/results/lez-core-v04-2026-11-29/`](../../../modules/results/lez-core-v04-2026-11-29/README.md)), Logos's
Ethereum send stack built from its sources by `modules/scripts/send-stack.sh` (`eth_rpc_module`, `fee_module`,
`keystore_module`, `signer_manager_module`, `tx_sender_module`, the headless approver `evm_signer_cli` and custodian
`evm_keystore_cli`; every package's sha256 in [`miniapp/lgx-sha256.txt`](miniapp/lgx-sha256.txt)), logosctl `66d098d`.
A LEZ v0.4.0-rc1 zone we ran and a local anvil (chain id 11155111, the v5 vault, the vault tests' mock verifier); **dev
mode** for LEZ's private proofs. Nothing was sent to any public network. The runs of the same mode before this one
(`seqnet-logoseth-1` to `-5`) were of stream F's tree `6be33328`, before milestone B1.

**Result: the view's Qt Quick Test passed 13 of 13** ([`miniapp/qmltest.txt`](miniapp/qmltest.txt): connect, the
registry, the deposit private by default, positions before the import, the private claim, the private burn on the
defaults, the checkpoint and the private release, the vault's admin through the send stack, LEZ's admin and every vault
setting, jobs, an unmined deposit refused then offered again), in 258 s. 132 LEZ and 26 Ethereum transactions, one of them the `setTokenCap` that reverts on purpose
([`SUMMARY.md`](SUMMARY.md): every transaction, every view call, every screenshot).

| What | Through | Record |
|---|---|---|
| Three ETH deposits (the second sent while anvil did not mine, refused again until mined, then offered again) | `tx_sender_module`, each approved at `evm_signer_cli` by the person's decision | [`eth/transactions.tsv`](eth/transactions.tsv) blocks 10, 27, 28; [`approver/`](approver/) |
| The private claim and the private burn | `lez_core` (LEZ's wallet inside Logos Core executed and proved them, dev mode) | LEZ blocks 31 (`Read,Issue`) and 32 (`Burn`), [`lez/transactions.tsv`](lez/transactions.tsv); `lez_core` 2 sends, 2 sent ([`miniapp/lez-report.json`](miniapp/lez-report.json)) |
| The release to a fresh address | `tx_sender_module` from the user's release account, approved | Ethereum block 17, `release`, ok |
| The vault's admin | the module, then `tx_sender_module` with each send approved: `acceptAdmin`, `setTokenCap` (and one that reverts, reported in the view), deposits frozen and unfrozen by the freeze authority, delisted and listed (`setDepositsEnabled`), `announceFees`, `setReleaseDelay` | Ethereum blocks 18-26; 12 decision files for the 13 sends: the delisting and the listing were both approved under the name `admin-set-deposits-enabled-1`, the second file replacing the first (both approvals in [`run.log`](run.log), both sends in blocks 23 and 24) |
| LEZ's admin | the module builds the role message; the chain service's role wallet holds it until the person approves it: `SetCap` approved and applied (LEZ block 40); the same `SetCap` from an account that is not the admin, sent anyway, refused by the bridge program (reverted); `Sunset` (irreversible) held and **rejected** | [`approver/lez-setcap.*`](approver/), [`approver/lez-sunset.*`](approver/), [`run.log`](run.log) |
| Every LEZ state the module read | `lez_core`, beside the chain service's | 346 reads: 190 equal, 156 unanswered (accounts the zone does not hold, not counted equal), 0 failed; the private holding 19 of 19 equal |

## What this shows, and what it does not

- Shows, with the module at `21f9edbd`: the user's functions and the vault's admin functions through `ferrata_bridge_module` with
  Ethereum through Logos Core's own send stack (each send approved by a person at the signer) and LEZ through Logos
  Core's own LEZ module (`lez_core`), including the release sent through the module's send path and LEZ's `SetCap`
  through the module and the role wallet's approval step; what the earlier runs showed on the tree before milestone B1.
- Does not show: LEZ `Freeze`, `Pause` or `Tick` (the module builds them but does not send them on this path: their time
  record needs the execution block's header); the checkpoint through the module (the harness's relayer account submitted
  and finalised it, Ethereum blocks 12 and 14, not through the send stack); a revocation that executes (`revoke_from` needs a finalised checkpoint to
  revoke from); Basecamp (a headless Logos Core, the view in a Qt Quick Test runner built with nixpkgs' Qt 6.12.0) or
  Logos's approval app `evm_signer_ui` (its headless counterpart `evm_signer_cli` approves); real proofs. The LEZ role
  wallet and the session's seed still come from the chain service (`seqnet-chain`), a stand-in, not a module.
- `session X`'s chain export failed on the dev-mode receipts, as in every dev-mode seqnet run; not a result of the run.
