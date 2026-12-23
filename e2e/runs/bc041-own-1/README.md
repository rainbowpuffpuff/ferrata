# bc041-own-1: the mini-app's round trip, the admin's session and the recovery in Logos Basecamp with Logos modules only (RFP-022 U.1, U.2; ADR 0079)

**Result: passed in one go.** The run ended with exit 0 and was not resumed. 23 of 23 steps passed in the first
Basecamp, and 6 of 6 in the recovery's second, empty one.

No Ferrata process ran beside Basecamp for the mini-app. The stand-in service of the earlier runs (`seqnet-chain`) is not
among the run's tools ([`tools.sha256`](tools.sha256)) and was not running
([`run/basecamp/no-chain-service.txt`](run/basecamp/no-chain-service.txt)). `ferrata_bridge_module` counts the calls it
makes outside itself: 1,161 calls over the user's and the admin's sessions, to LEZ's JSON-RPC 435, `eth_rpc_module` 352, `lez_core` 271, `tx_sender_module` 58, `ferrata_relayer_module` 45. Nothing else.

- **When:** 23 December 2026, 13:05:48Z to 14:03:06Z. Basecamp 1 opened at 13:17:45Z, the recovery's Basecamp at 13:58:15Z.
- **Where:** a Linux PC of ours (20 CPUs visible, Intel(R) Core(TM) Ultra 7 265KF, 126 GiB, Linux 7.3.4-300.fc45.x86_64), niced, 5 threads for proofs, beside other work.
- **Tree:** `b19eff3f`.
- **Chains:**
  - anvil forking Sepolia block 12,396,326.
  - LEZ v0.4.1 (`34782113`, unmodified): its standalone sequencer, one block every 3 s, 1,145 blocks by the end.
  - The vault `0x67aC…6516` (rule B), with RISC Zero's Groth16 verifier 3.1.0 deployed and kept: real proofs only.
- **Basecamp:** `logos-basecamp` b642a9a (dev build), test mode, headless, with the Module Inspector.
  - The ten packages are listed in [`run/basecamp/modules-root.txt`](run/basecamp/modules-root.txt). `ferrata_bridge_module`
    is built from this run's tree (lgx `82c25fcb…`), `ferrata_relayer_module` from `a063d608` (`2b4ffb94…`),
    both on LEZ v0.4.1 and RISC Zero 3.1.0. `lez_core` carries our patches.
  - We used `evm_keystore_cli`, not `evm_keystore_ui`.
- **Proofs:** real, with `RISC0_DEV_MODE` unset. `lez_core` proves LEZ's private transactions and `ferrata_bridge_module` the
  release, on the CPU; `ferrata_relayer_module` wraps the release with RISC Zero's prover image; the checkpoint is proven by
  the operator's prover on the GPU.

## What passed

Every user and admin step was a click in the mini-app. 8 Ethereum sends were approved in `evm_signer_ui`, in this order: deposit-private, deposit-public, relayer-submitCandidate, relayer-finalizeAttested, relayer-release, relayer-claimOwed, vault-freeze, vault-lift. There are 77 pictures.

| Step | Result |
|---|---|
| Modules | All ten packages loaded in the one Basecamp (Module Inspector, Apps Inspector), in 35.1 s. The run names no chain service. |
| The user's session | The 12 words were typed into the view's phrase field, beside the LEZ sequencer's bare RPC address. The module found the deployment by the zone's id (`0x2a589f71…0ccc` is its configuration), named by this machine's settings (`FERRATA_DEPLOYMENT`), and opened only after its 6 checks passed: the LEZ version, the zone's id, the Ethereum chain, the vault holding this configuration, the bridge program's image id, and the image id of the program binary the proofs run. |
| Registry | ETH registered on both chains, its caps and utilisation, read before the first deposit and again after the round trip. |
| Deposits | Two of 0.001 ETH, each approved in `evm_signer_ui` and sent by `tx_sender_module`: to the user's private account (transaction `0x6175703e…4e63`, block 12,399,037, position #1) and to the user's public account (`0x94d38ad8…4619`, block 12,399,038, position #2). |
| Import | The operator's step, not the user's: `ImportRoot` for the two deposits, 102 s. |
| Private claim | Held by the deposit's random delay, waited out on the view's clock. Approved in the view, then executed, proven and sent by `lez_core`: job settled after 839,946 ms (proof 833,290 ms), LEZ block 592, private, transaction `794d8762…13f353`. |
| Plaintext claim | Of the second deposit, after its own acknowledgement: built and signed by `ferrata_bridge_module` with the phrase's public key, LEZ block 600, public, transaction `e404ff81…a07de5`. |
| Private burn | To a fresh Ethereum address. Approved in the view, proven and sent by `lez_core`: 613,616 ms (proof 610,548 ms), LEZ block 807, private, transaction `8cfafd7f…b616ce`. |
| Public burn | To another fresh address, after its own acknowledgement: signed by the module, LEZ block 815, public, transaction `9427d10a…c47995`. |
| An admin call without the role | The user's phrase asked for LEZ `SetCap`: refused before anything was signed, because it holds no account that is the configuration's admin. |
| Checkpoint | The operator's prover: 46 transactions in 40 blocks, three burns (the first the operator's), root `0xdc1e3552…8a7d`; the real proof took 268.8 s on the GPU, identity_p254 4.6 s, the Groth16 wrap 33.2 s. `ferrata_relayer_module` sent `submitCandidate` (384,206 gas) and `finalizeAttested` (225,497 gas), each approved in `evm_signer_ui`. |
| The burn tree | The module read the zone's blocks 1 to 1,022 itself, and its own tree of the zone's burns has the checkpoint's root. |
| Release | 184,133 ms in all. Held by its random delay, waited out. `ferrata_bridge_module` proved the release in 54,624 ms (r0vm, succinct) and handed it to `ferrata_relayer_module`, which wrapped it to Groth16 and asked `evm_signer_ui` for the send. Transaction `0xdac83473…1c99` in block 12,399,043, 477,362 gas: the fresh address got 997,000,000,000,000 wei of the Release log's 1,000,000,000,000,000 wei (relay fee 2,000,000,000,000 wei). |
| Replay | The same release again reverts with `NullifierAlreadyUsed()` (`0xcad2ae02`). |
| The admin's session | The user's session was closed. The admin's phrase opened its own session the same way; it holds the accounts of the LEZ configuration's admin and freeze authority. |
| The checkpoint's fee | The release paid the relay fee at once. It also credited the checkpoint's fee, 1,000,000,000,000 wei, to the address the checkpoint names as its prover, here the relayer's. The relayer module withdrew it: "Ferrata relayer: claimOwed", approved in `evm_signer_ui`, transaction `0xc7d5ddae…2412`, 48,235 gas. |
| LEZ `SetCap` | Shown and approved in the view, signed by the module as the admin's account: block 1026, transaction `0094541b…3461e1`; the mint cap read back is 12,000,000,000 LEZ units. |
| LEZ `Freeze`, its lift, `Tick` | As the freeze authority, each approved in the view and timed by the newest attested record: `Freeze` in block 1030 (mints frozen until 1,798,034,566,000 ms), its lift in block 1034 (until 0), `Tick` in block 1038. Whether each was applied is what its block says. |
| LEZ `Pause` | Refused by the module before anything was signed: it is a watcher's call, and the configuration names no watcher. Naming one is a role change that waits 14 days. |
| The vault's freeze and lift | By the vault's freeze authority through `tx_sender_module`, each approved in `evm_signer_ui`; anvil read both states. |
| Recovery, Basecamp 2 (empty) | 6 of 6 steps, 13:58:15Z to 13:59:04Z. A new user directory and home; `lez_core`'s wallet restored from the phrase; the session opened with it. Both deposits were found claimed, both burns found, the private one released, and the registry read as the admin left it. Its 128 calls: LEZ's JSON-RPC 46, `eth_rpc_module` 42, `lez_core` 40. |

## What ran outside a Logos module

The mini-app needs none of it, but the network it was used on does:

- **The operator's steps.** Before the user came, the operator's tools set up the configuration, the token and the first
  import, and claimed and burned a deposit of its own (`f37eaac9…ba1828`, `e1268b2d…b8f182`), so that the zone's first burn is
  not the user's. Later they imported the user's deposits, collected the checkpoint's input (with the CI's stand-in
  committee) and proved it. On a public network this is the relayer's and the checkpoint prover's work; importing is a job
  of `ferrata_relayer_module` too, proving a checkpoint is not in a module yet.
- **The light client's committee is a stand-in**, as in every run on a zone of our own.
- **Logos Core's Ethereum endpoint was a small front before anvil** ([`eth-front.py`](../../basecamp041/own/eth-front.py)).
  A fork writes a zero state root into its blocks, so anvil does not know the block the attested record names; the front
  serves that block by its hash, and the module checks that the header hashes to it. Every other request went to anvil.
- **The relayer module read Ethereum with its own client.** Through `eth_rpc_module` it is EVIDENCE row 355.

Not covered: LEZ `Pause` (above), and the LEZ side of a second token. A private call's LEZ fee is paid by the user's own
private account inside the proof: this session has no gas drop (that is [`bc041-gd-2`](../bc041-gd-2/README.md), through
the chain service).

## The runs before it

They found what this tree fixes: a registry that asked the RPC too often, a release judged by the wallet's balance instead
of its own block, a time for `Freeze` read from a block the fork does not have, and a `Tick` that LEZ applied but the module
reported as "not settled", because it changed nothing. The module now reads each call's outcome from its LEZ block.

## Records

- `run/basecamp/events.jsonl`: every click, module call, chain read and check of Basecamp 1; `recover/` holds Basecamp 2.
- `run/basecamp/calls-user-session.json`, `calls-admin-session.json`, `recover/calls.json`: the module's own count of its
  calls, by target and method (the admin's file counts both sessions).
- `run/basecamp/signer/`, `approvals.json`: what `evm_signer_ui` showed for each send, and the outcome.
- `run/basecamp/shots/`, `recover/shots/`: one picture per state.
- `run/basecamp/chain-checks.jsonl`: the vault on anvil, read directly after each step. `run/lez/transactions.tsv`: the
  zone's transactions, read from its blocks at the end.
- `run/basecamp/relayer-events.jsonl`: the relayer module's lines. `run/basecamp/summary.json`: the driver's summary.
- `run/steps.tsv`, `sequencer-roundtrip.log`, `run/checkpoint/`, `run/eth/`, `zone/`: the set-up's steps, the checkpoint,
  and both chains. The hook's last step, its list of Ethereum transactions, started at block 0, which on a fork is the public
  chain's. We stopped it ("Terminated" in the log) and made `run/eth/transactions.tsv` with the same script from the fork's
  first own block, while the chain still ran: 17 transactions. The script takes that start as `--from` now.

`python3 -I scripts/verify.py basecamp041-logos-modules-only` rebuilds the results above from these files. No machine
path, key, phrase or password is in them: the run searched them for each secret's content, and `scripts/scrub_records.py`
replaced the paths.
