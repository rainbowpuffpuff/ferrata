# e2e/basecamp041: the mini-app in one headless Logos Basecamp, LEZ v0.4.1 (RFP-022 U.1, U.2)

One run on one PC. Nothing is sent to a public network.

- **Ethereum:** anvil forking Sepolia (the CI round trip's fork: `scripts/ci/sequencer-roundtrip-hook.sh`). Only reads
  go to Sepolia's public RPC.
- **LEZ:** LEZ v0.4.1's standalone sequencer and a local Bedrock node (`lez/live/run.sh`, the CI round trip's zone).
- **Logos Basecamp:** `logos-basecamp-dev` (Basecamp b642a9a, its `#dev` package), headless (`QT_QPA_PLATFORM=offscreen`),
  driven through its QML inspector by `logos-qt-mcp`'s test framework.

## What is loaded in the one Basecamp

Each module is loaded by a click on its **Load** button: in Basecamp's Module Inspector for the core modules, in its
Apps Inspector for the approval app.

| Module | What it does in the run |
| --- | --- |
| `ferrata_bridge_ui` | the mini-app: every user step is a click in it |
| `ferrata_bridge_module` | the bridge's wallet: deposit, claim, burn, release, admin, registry, recovery |
| `ferrata_relayer_module` | the relayer: the checkpoint's `submitCandidate` and `finalizeAttested`, and the release (it wraps the module's proof to Groth16 and sends it) |
| `lez_core` | the user's LEZ wallet: it proves and sends the private claim and burn |
| `eth_rpc_module`, `fee_module`, `tx_sender_module`, `signer_manager_module`, `keystore_module` | Logos's Ethereum send stack: every Ethereum read of the module goes through `eth_rpc_module`, every send through `tx_sender_module` |
| `evm_keystore_cli` | Logos's headless custodian: it imports the run's three Ethereum keys into `keystore_module` |
| `evm_signer_ui` | Logos's approval app: the only approver `signer_manager_module` accepts in the run |

## What a run does

`run.sh run NAME TOOLS BUNDLE` starts `cli/v040/ci-roundtrip.sh` with `hook.sh` as its hook.

1. **Fork, zone, vault.** The hook runs the CI hook's own lines up to the verifier's replacement, and not further. So
   the vault keeps RISC Zero's Groth16 verifier 3.1.0 that `DeployVault` deployed: every checkpoint and every release
   the vault accepts is a real proof. The vault's freeze authority is anvil's dev account 4, whose key
   `keystore_module` holds.
2. **The chain service.** `seqnet-chain --user` holds no Ethereum key. It still holds three things the run counts:
   the zone's history (imported roots, published burns), the session's seed, and the LEZ role wallet (behind its
   approval step).
3. **Basecamp 1, the round trip** (`roundtrip.mjs`):
   - The host's setup, through the `logos` object Basecamp gives the view: the signing roles (`evm_signer_ui` the only
     approver), `eth_rpc_module` pointed at anvil, the three keys imported by `evm_keystore_cli` (read from files of
     mode 600, never logged), the module's session, the relayer module started with `--send-via logos` and no key.
   - The user's steps, each a click in the mini-app: connect, registry, deposit, claim, burn, release.
   - Every Ethereum send waits in `evm_signer_ui`. The test opens the Signer app, takes the request from the queue,
     records its three sections, sets the keystore password into its field, and clicks **Approve** once the dwell has
     passed. This holds for the user's deposit, the admin's freeze and its lift, and the relayer's three sends.
   - The operator's steps run between the clicks (`ops.sh`): the root import, the fee for the private account, the
     checkpoint's real proof, and its job for the relayer.
   - After every step both chains are read directly (`ops.sh chain`) and compared with what the view shows. A picture
     of the window is taken at every state.
4. **Basecamp 2, the recovery** (`recover.mjs`): a second Basecamp with a new, empty user directory and HOME. The
   modules are loaded again, the session is opened from the seed, and the person recovers: the deposit claimed, the
   burn released, the registry with its caps and utilisation.

## A run kept after a late step fails (`BC041_KEEP=1`)

If Basecamp 1 fails, the hook does not stop the zone, the fork or the proofs. It writes `KEPT` in the work directory and
waits up to `BC041_KEEP_WAIT_S` (14,400 s) for one of two files there:

- `resume.request`: its first line is the start of a step's title. Basecamp 1 runs again on the same zone and fork,
  into `run/basecamp/resume-N/`. Every step before the named one is skipped, and the values those steps found are read
  from the last try's `state.json`. Each resume writes `RESUMED.txt`: the failed step, the step it resumed from, the
  tree, and the SHA-256 of `roundtrip.mjs`, `ops.sh` and `hook.sh` as run.
- `stop.request`: the hook stops and records the failure.

At most `BC041_KEEP_TRIES` (3) resumes are tried. A record with a `resume-N/` directory says plainly that its last
steps ran on a kept run.

## The gas drop's run (`BC041_GASDROP=1`, rows U.5 and Priv.7)

The same driver, ending after the burn: no checkpoint, no release, no admin steps and no recovery.

- **The network.** The hook runs, unchanged and by `eval`, the section "the network: its gas-drop relayer and its
  gateway" of `deploy/testnet041/miniapp-gasdrop-hook.sh`. That section starts `gasdrop.sh`'s relayer, with fresh keys
  under the run's key directory. Its public /0 is paid by the zone's faucet and its private /0 by `gasdrop.sh fund`.
  The section also starts the test network's gateway in front of the sequencer, serving `/rpc` and
  `/relayer/gas-drop`. The chain service and `lez_core` read the zone through the gateway's `/rpc`, so the module finds
  the relayer there.
- **The user.** Nobody funds the user: there is no `ops.sh fund`. The view's gas-drop box stays as it opens, checked.
  The test reads the module's `fee payer:` line, which names the network's relayer on the deposit and claim screens,
  and the view's indicator. It unchecks the box once: the view must then ask for the acknowledgement. Then it checks
  the box again.
- **The checks.** The private claim settles, paid by the drop's one-time account. The burn settles, paid by what the
  drop left. The user's own native LEZ is 0 before the claim and after the burn (`ops.sh balances`, which runs
  `seqnet-fund --balances`). The relayer's own lines are recorded (`ops.sh gasdrop-lines`).
- **Who sends.** A gas-dropped claim or burn is proven and sent by the chain service (`seqnet-chain`), not by
  `lez_core`. The reason: `lez_core`'s private send names no fee payer other than the account that proves. The
  module's reply says so (`lez.via`).
- **Inputs.** `BC041_GASDROP_GUEST` (the ELF of `gasdrop_31`), `BC041_GASDROP_BIN` (a directory holding
  `ferrata-gasdrop`, the gateway's receipt checker), and optionally `BC041_DROP_AMOUNT` (default 50,000,000 native
  LEZ).

## How the release goes through the relayer

1. The module proves the release itself (the `release_31` guest, real proof, through `RISC0_SERVER_PATH`).
2. It writes the succinct receipt as a `release-succinct` job into the relayer's inbox.
3. The relayer checks the receipt against the vault's `releaseImageId` and runs `identity_p254`.
4. It wraps the proof to Groth16 with `wrap.sh`: RISC Zero's prover image under podman, `--network none`, no pull.
5. It sends the release through `tx_sender_module`. The send waits for the relayer's approval in `evm_signer_ui`.
6. The module follows the relayer's lines until it books the job. It then reads the vault: the nullifier is used, and
   the recipient is paid.

## What is a stand-in in this run

- **The checkpoint committee and the light client:** `ci_zone`'s test committee, as in the CI round trip.
- **The chain service** (`seqnet-chain`): it holds the zone's history, the seed and the LEZ role wallet.
- **anvil:** it stands in for Sepolia, and the zone stands in for LEZ's public testnet.
- **The keys:** anvil's published dev accounts 1, 2 and 4, imported with a random keystore password made for the run.

## Records

`e2e/runs/NAME/`:

- `run/basecamp/`: the round trip's `events.jsonl` (every click, module call, chain read and check), `shots/` (a
  picture per state), `signer/` (each request as `evm_signer_ui` showed it), `chain-checks.jsonl`,
  `relayer-events.jsonl`, `view-calls.json`, `jobs.json`, `lez-report.json`, `eth-report.json`,
  `tx-sender-live-sends.json`, `summary.json`.
- `run/basecamp/recover/`: the second Basecamp.
- `run/steps.tsv`: the hook's steps.
- `run/checkpoint/`: the checkpoint and its proof's steps.
- `run/eth/`, `run/lez/`: both chains' transactions.

No machine path, key or password is in the records: the hook searches them for each secret file's content.
