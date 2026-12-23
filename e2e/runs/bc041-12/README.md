# bc041-12: the mini-app's round trip clicked in one headless Logos Basecamp, in one go: the release sent by `ferrata_relayer_module`, then the recovery in a second, empty Basecamp (RFP-022 U.1, U.2)

**Result: passed in one go.** The run ended with exit 0 and was not resumed. 20 of 20 steps passed in the round trip's
Basecamp, and 5 of 5 in the recovery's second, empty Basecamp.

Every user step was a click in the mini-app. Every Ethereum send was approved by a click in `evm_signer_ui`, with the
signer's text recorded. The release was proven by `ferrata_bridge_module`, then wrapped to Groth16 and sent by
`ferrata_relayer_module` (ADR 0076).

The runs before it:

- [`bc041-10`](../bc041-10/README.md) failed at the release: the module's RISC Zero circuits were 4.2.0.
- [`bc041-11`](../bc041-11/README.md) passed after three resumes. Its findings are fixed in this run's tree: the relayer
  package's risc0-groth16 version, the driver's hold check, and the relayer's `claimOwed`.

- **When:** 23 December 2026, 07:38:53Z to 08:13:25Z. Basecamp 1 opened at 07:40:34Z, and the recovery's Basecamp at
  08:13:03Z.
- **Where:** a Linux PC of ours (20 CPUs, Intel Core Ultra 7 265KF, 126 GiB), niced, 5 threads for proofs.
- **Tree:** `53e57d22`.
- **Chains:**
  - anvil forking Sepolia block 12,394,867.
  - LEZ v0.4.1 (`34782113`, unmodified): its standalone sequencer, one block every 3 s.
  - The vault `0x67aC…6516` (rule B), with RISC Zero's Groth16 verifier 3.1.0 deployed and kept: real proofs only.
- **Basecamp:** `logos-basecamp` b642a9a (dev build), test mode, with the Module Inspector.
  - The ten packages are listed in [`run/basecamp/modules-root.txt`](run/basecamp/modules-root.txt):
    `ferrata_bridge_module` from `ea854d28` (`u12-module-5`, lgx `68b552fc…`) and `ferrata_relayer_module` from
    `a063d608` (`u12-relayer-2`, lgx `2b4ffb94…`).
  - Both packages are on LEZ v0.4.1 and risc0-zkvm 3.1.0, with circuits 4.1.0. The relayer's risc0-groth16 is 3.0.6.
  - We used `evm_keystore_cli`, not `evm_keystore_ui`.
- **Proofs:** real, with `RISC0_DEV_MODE` unset.
  - The modules prove with r0vm 3.1.0 on the CPU (`BC041_R0VM`).
  - The release receipt was wrapped by `ferrata_relayer_module`'s `wrap.sh`, with the prover image
    `risc0-groth16-prover@sha256:e8c2068f…`.
  - The checkpoint is proven by the operator's prover on the GPU.

## What passed

There were eight Ethereum sends, each approved in `evm_signer_ui` (`s01` to `s08`):

1. the deposit;
2. the vault's freeze;
3. its lift;
4. the relayer's `submitCandidate`;
5. the relayer's `finalizeAttested`;
6. the relayer's release;
7. the relayer's fee withdrawal (`claimOwed`);
8. the revocation.

The private claim and burn are LEZ transactions, proven and sent by `lez_core`. There are 75 pictures.

| Step | Result |
|---|---|
| Modules | All ten packages loaded in the one Basecamp (Module Inspector, Apps Inspector), in 29.5 s. `signer_manager_module` lists the relayer `0x7099…79C8`, the depositor `0x3C44…93BC` and the freeze authority `0x15d3…6A65`. |
| Registry before the import | Read in 1.9 s. |
| Deposit | 0.001 ETH to a private account, approved in `evm_signer_ui` (s01). Transaction `0x3b50c5…aadbaa` in block 12,394,876, position #0, sent through `tx_sender_module`. |
| Positions before the import | The deposit was found from the seed as the vault's leaf 0. |
| Import and fee funding | These are the operator's steps, not the user's: `ImportRoot` and the fee for the private account. They took 329,573 ms. The registry then read a LEZ mint cap of 30,000,000,000 of 30,000,000,000 LEZ units, and 0.001002 ETH escrowed. |
| Private claim | Held by the deposit's random delay, which was waited out on the view's clock and not overridden. Job 2 settled after 624,322 ms (proof: 606,631 ms) in LEZ block 366: private, not reverted. |
| Private burn | To a fresh address, with the view's random release delay of 28,800,000 ms (8 h). Job 3 settled after 527,591 ms (proof: 516,040 ms) in LEZ block 547: private, not reverted, its Burn call visible to the checkpoint. |
| Checkpoint input | 36 transactions in 30 blocks, one burn, root `0x0cd614c4…02ba3`. |
| Vault admin | The freeze authority froze ETH deposits and lifted the freeze, each approved in `evm_signer_ui` (s02, s03): transactions `0xa34954…b74032` and `0x03d6b9…ccb482`. anvil read both states. |
| LEZ `SetCap` | From the admin view, approved at the LEZ admin role's wallet: mint cap 12,000,000,000 LEZ units, refill 10,000,000 per second. Transaction `69fe0b68…3544ae` in block 586. |
| LEZ `Freeze` and its lift | Through the module, as the freeze authority. `Freeze` settled in block 591, freezing mints until 1,798,014,320,000 ms, as asked. The lift settled in block 597, and mints read "frozen until 0" after it. |
| LEZ `Pause` | Refused by the module before sending: the configuration's `watcher` is not one key (`[]`). This zone has no watcher, and naming one is a role change that waits 14 days. |
| LEZ `Tick` | Settled in block 603. |
| Checkpoint | The real proof took 69.3 s on the GPU, identity_p254 1.1 s, and the Groth16 wrap 28.9 s. The relayer module sent `submitCandidate` (384,242 gas) and `finalizeAttested` (225,509 gas), each approved in `evm_signer_ui` (s04, s05). The vault's final state is the checkpoint's, `0x881b7e32…dd13`. |
| Release | 168,568 ms in all. The view held the release by its random delay, which was waited out and not overridden; the button read "Release through your relayer". `ferrata_bridge_module` proved the release in 41,279 ms (r0vm, succinct) and handed it to `ferrata_relayer_module` as `release-869aefb4fa974fc4.json`. The relayer wrapped it and asked `evm_signer_ui`. The signer showed "Ferrata relayer: release, call 0x9a77c506 [asked by ferrata_relayer_module]" from the account `0x7099…79C8`; it was approved (s06). The view then read: "Released: 0.000997 ETH paid to 0x1653bbfe…0691 in block 0xbd2183 (transaction 0xeb350e…38ec9d), sent by 0x70997970…79c8 (ferrata_relayer_module) through Logos Core's tx_sender_module, after its approval in the Logos signer." |
| Release on the vault | Transaction `0xeb350e04…ec9d` in block 12,394,883, 477,398 gas. One Release log, to the fresh address, in that transaction, naming the relayer with a relay fee of 2,000,000,000,000 wei. The fresh address holds 997,000,000,000,000 wei of the log's 1,000,000,000,000,000 wei. |
| Replay | The same release again reverts with `NullifierAlreadyUsed()` (`0xcad2ae02`). |
| Relayer's fee withdrawal | "Ferrata relayer: claimOwed, call 0x0bbf5ea1 [asked by ferrata_relayer_module]", approved in `evm_signer_ui` (s07). The relayer's line `fees-collected`: 1,000,000,000,000 wei, transaction `0x1db5f48d…9c88`, 48,235 gas. |
| Positions, registry and privacy | "Found 1 deposits of this wallet (0 not claimed) among 1 in the vault, and 1 burns (0 not released)." The registry read: LEZ mint cap at 12,000,000,000 of 12,000,000,000 LEZ units (0.0 % used), burn cap at 29,997,000,000 of 30,000,000,000; ETH registered, deposits open, 0.000002 ETH escrowed. |
| Revocation | From the admin view, the freeze authority's `revokeFrom` was approved in `evm_signer_ui` (s08): transaction `0x545d38…4a2bba` in block 12,394,885. anvil shows CheckpointsRevoked from checkpoint 0, and `finalState` is back at the state the checkpoint was built on (`0xb4f0e4f1…836f`). The paid release stays paid: there is still one Release log. |
| Recovery, Basecamp 2 (empty) | 5 of 5 steps, 08:13:03Z to 08:13:19Z. The mini-app opened, the modules loaded, and the session was empty. The session was then made from the seed. The deposit was found from the seed and claimed, and the burn was found and released. The registry's caps and utilisation were read again. |

No call of the view was cut by the host in this run.

## What still runs outside a Logos module

The chain service (`seqnet-chain`) is a stand-in, and it answered 150 calls. By method: `inputs` 78, `private` 20,
`role_status` 19, `info` 10, `submit` 4, `role_gate` 4, `gas_drop` 4 (the network relayer's terms read for the view),
`session` 3, `role_pending` 3, `approve_role` 3, `tx` 2.

- The four `submit`s are LEZ sends by its LEZ role wallet: `SetCap`, `Freeze` and its lift (each after `approve_role`),
  and `Tick`.
- It holds the session's seed, from which the recovery made its session.
- The gas-dropped claim and burn of [`bc041-gd-2`](../bc041-gd-2/README.md) were proven and sent by it too. That is not
  in this run.
- TUSD's LEZ state was not compared beside ETH's.

The hook's list of Ethereum transactions (`e2e/seqnet/ethtxs.py`) failed. The fork's upstream, a public Sepolia endpoint,
refused archive reads with HTTP 403. The checks above read the vault on anvil directly.

## Records

- `run/basecamp/events.jsonl`: every click, module call, chain read and check of Basecamp 1. `recover/` holds
  Basecamp 2.
- `run/basecamp/shots/` and `recover/shots/`: one picture per state, and `s01` to `s08` for the approvals. Their
  sections are in `run/basecamp/signer/`.
- `run/basecamp/chain-checks.jsonl`: both chains read directly after each step.
- `run/basecamp/relayer-events.jsonl`: the relayer module's lines. `run/basecamp/lez-admin-tries.json`: the LEZ admin
  messages and their outcomes. `run/basecamp/chain-calls.jsonl`: the chain service's calls.
- `run/basecamp/summary.json`, `approvals.json`, `tx-sender-live-sends.json`, `view-calls.json`: the driver's summary.
- `run/steps.tsv`, `sequencer-roundtrip.log`, `run/checkpoint/`, `run/lez/`, `run/eth/`: the hook's steps, the zone, and
  both chains' transactions.

No machine path, key or password is in the records. The hook searched them for each secret file's content, and
`scripts/scrub_records.py` replaced the paths.
