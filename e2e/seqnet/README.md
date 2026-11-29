# e2e/seqnet: the user's private round trip on a running LEZ sequencer

**Prototype, local devnet only: nothing is sent to any public network.**

The user's private round trip of RFP-022 (a private deposit, a private claim, a private burn to a fresh
address, the release by a relayer), on a running LEZ v0.4.0-rc1 sequencer and Logos Blockchain node with
the final programs ([`docs/image-ids.md`](../../docs/image-ids.md)) and FerrataVault v5 in mode (B) on a
local anvil, four ways:

1. through the `ferrata` tool's sequencer path (`cli/`: LEZ's wallet library for the private sends and the
   wallet's sync, `lez::visible_calls` for a private burn's note): `run.sh cli NAME`;
2. through the mini-app's view (`modules/ferrata_bridge_ui/qml/Main.qml`) driving `ferrata_bridge_module`
   inside a headless Logos Core, the view driven by Qt Quick Test as in EVIDENCE rows 86 and 87:
   `run.sh miniapp NAME`;
3. through `ferrata_bridge_module` inside a headless Logos Core **beside Logos Core's own LEZ module, `lez_core`**
   (logos-execution-zone-module at its merged v0.4 state, `cc73ebf`, built from its source, as merged and with
   [`modules/patches/lez_core-cc73ebf-authorizes-public-pda.patch`](../../modules/patches/lez_core-cc73ebf-authorizes-public-pda.patch)):
   the module's wallet session routed through `lez_core` (`wallet lez`): every bridge actor state it reads (the
   configuration, the token, the imported root, the deposit's nullifier, the public holders), the wallet's private
   holding, and the private claim and burn (executed and proven by LEZ's wallet inside Logos Core), each beside the
   plain path's (`seqnet-chain`); the module's calls made with `logosctl` in the mini-app's order (no view):
   `run.sh lezcore NAME` (`hook-lezcore.sh`, after `run.sh build-lezcore`); and the same Logos Core **killed between a
   private claim's proof and its sending** (RFP-022 R.7): `lez_core`'s copy of the wallet names
   [`e2e/netfault/holdproxy.py`](../netfault/holdproxy.py) in front of the sequencer, the proxy traps the claim's
   `sendTransaction` (the transaction `lez_core`'s wallet has executed and proven), the hosts of `ferrata_bridge_module`
   and then `lez_core` are SIGKILLed, the chains are read (no private transaction applied; the proxy forwarded nothing),
   the modules are loaded again on the same wallet files and the claim is made again (applied once, sent by
   `lez_core`), then the burn and the release: `run.sh lezkill NAME` (`hook-lezkill.sh`; every check in
   `lezkill/checks.txt`);
4. through the mini-app **inside Logos Basecamp** (`b642a9a`, built from source): Basecamp opens the view, its
   Module Inspector loads `ferrata_bridge_module` and `lez_core` (patched), the view calls the module through the
   `logos` object Basecamp injects, every user step is a click through Basecamp's QML inspector
   (`modules/ferrata_bridge_ui/basecamp/roundtrip.mjs`), the chains are read directly after each step (`ops.sh
   chain`) and Basecamp's window is grabbed at each state: `run.sh basecamp NAME` (`hook-basecamp.sh`, after
   `modules/ferrata_bridge_ui/scripts/basecamp-build.sh OUT ...` and with `BASECAMP_BUILD=OUT`).
5. through the mini-app's view driving `ferrata_bridge_module` with its **Ethereum side through Logos Core's own send
   stack** (`eth_rpc_module`, `fee_module`, `keystore_module`, `signer_manager_module`, `tx_sender_module`, the headless
   approver `evm_signer_cli` and custodian `evm_keystore_cli`) and LEZ through `lez_core` (patched): `run.sh logoseth
   NAME` (`hook-logoseth.sh`, after `run.sh build-logoseth`). `seqnet-chain` stays for LEZ's history and the release's
   stand-in prover; there it holds no Ethereum key (`--user`) and the run's two LEZ role keys only behind an approval
   step (a role message is held until a person approves exactly it: `ops.sh approve-lez`); Logos Core starts with
   `FERRATA_DEPLOYMENTS` naming the run's vault, the one deployment the module may send to.

Results: [`RESULTS.md`](RESULTS.md); each run's records in `e2e/runs/seqnet-NAME/`.

## What runs where

Everything runs in one command on the Modal build box (`spike/modal-build/mrun`), in this order
(`drive.sh`):

| Step | What | Who does it |
|---|---|---|
| zone | LEZ session A (`lez/crown/session.sh a`, `CROWN_CHAIN=stand-in`): a new zone (sequencer + node, LEZ's local configuration, dev-mode leader proofs, `--create-channel`), the attestation and bridge programs deployed, the light-client instance initialised; the zone stopped and saved | the operator (`crown-driver crown-a`, as the crown runs) |
| vault | anvil (chain id 11155111, the stand-in light client's configuration being Sepolia's), the vault tests' `MockRiscZeroVerifier`, FerrataVault v5 in mode (B) with session A's `configId` and `genesisState` (`e2e/crown/sepolia.sh deploy`) | the deployer (an address no one holds a key for, impersonated by anvil) |
| deposit | `ferrata deposit` (cli) or the view's Deposit screen (miniapp) on the defaults: one denomination to private account `/0` | the user |
| import | capture of the vault after the deposit; the zone restarted (`session.sh x`, the hook below runs while it runs); `crown-driver crown-b --operator-only`: the stand-in committee's finality update for the deposit's block, bridge `Init`, `Register` ETH, `ImportRoot` | the operator and the relayer |
| fees | `seqnet-fund`: native LEZ to the user's private account `/0` for its fees (robust mode: for the burn only; each claim's fee comes from the relayer daemon's gas drop, below) | **stand-in** for the gas drop |
| claim | the claim held by its delay, the delay let pass (cli: anvil's blocks; miniapp: the view's clock), the private claim on the defaults, executed and proven by LEZ's wallet, verified and applied by the sequencer | the user |
| burn | a private burn of that holding to a fresh address, proven by LEZ's wallet | the user |
| checkpoint | the node's final blocks, `realblocks-crown` (the attestor's signature and the `checkpoint_b` input over the zone's blocks), `checkpoint_b` executed (`ferrata-e2e exec`: its journal equals the native one), the mock verifier told to accept that journal, the relayer's `submitCandidate`, Δ let pass on anvil's clock, the relayer's `finalizeAttested` | the checkpoint prover and the relayer (**stand-in**: the mock verifier instead of a Groth16 proof) |
| release | the release held until its delay, then the wallet's rule (the newest accepted root whose delay has passed) and the relayer's job; `ferrata-relayer` sends `release` and is paid the relay fee | the user, then the relayer |
| records | every Ethereum transaction (`ethtxs.py`), every LEZ transaction (`seqnet-txs`), what the user ran and saw (`user/`, or the view's screenshots and calls) | |

## Stand-ins, named

- **Ethereum consensus**: a committee the driver holds finalizes anvil's blocks for LEZ's light client
  (`crown-driver`'s stand-in chain, as `crown-rehearsal-5`); the vault's state is anvil's own, proven by
  `eth_getProof` under the header the committee signs.
- **The vault's verifier**: the vault tests' `MockRiscZeroVerifier` behind the emergency stop; a stand-in
  prover tells it to accept the exact journals (the checkpoint's, computed by `checkpoint_b` executed over
  the zone's blocks, and the release's, computed by the wallet's rule). No Groth16 proof is made.
- **The gas drop**: `seqnet-fund` sends native LEZ from a funded genesis account of LEZ's local network to the
  user's public account `/0`, which the user's wallet moves to private account `/0` (this links the two
  accounts for that amount). Robust mode (`run.sh robust`) runs the gas drop itself for the claims: `ferrata claim
  --gas-drop-inbox` makes a one-time private account, hands the relayer daemon the gas-drop receipt with that account's
  public keys, and pays the claim's fee from the daemon's credit, sealed to that account (`hook-robust.sh`, b); the
  burn's fee still comes from `seqnet-fund` (burns with a drop are not built). The drops daemon reaches the sequencer
  through a second `e2e/netfault/holdproxy.py`, which makes its credits fail or arrive late (a credit answered 503 that
  reaches the sequencer after the next one) and the daemon die around them (f: R.06);
  a first claim names a relayer that never answers (g); a burn is killed before it reaches the zone (h).
- **Time**: the claim's and the release's delays are let pass on the devnet's clocks (anvil's blocks and time;
  the view's own clock in the mini-app), never overridden.
- **Logos Core's own modules** (miniapp): `ferrata_bridge_module` runs inside Logos Core and decides everything
  that is the bridge's; the chains' state and the signing and sending come from `seqnet-chain`, standing in for
  `eth_rpc_module`, `keystore_module`/`tx_sender_module` and `lez_core`, which are not available here (in the
  `lezcore` mode `lez_core` is there: the module's LEZ reads and its private claim and burn go through it, and
  `seqnet-chain` is kept beside them, for the zone's history and for Ethereum). The
  view's `logos` object is the test runner's, whose `callModule` is `logosctl call` against the daemon.
- **Bedrock**: the node's leader proofs are in dev mode (LEZ's local configuration, as every crown session).

## Commands

```sh
cd <repo>                                        # a worktree; the inputs beside it in ../tmp/miniapp-sequencer/inputs/
../modal-build/mrun --profile <yours> --put ../tmp/miniapp-sequencer/inputs -- 'bash e2e/seqnet/run.sh build'
../modal-build/mrun --profile <yours> -- 'bash e2e/seqnet/run.sh build-miniapp'        # Nix: the module, logosctl
../modal-build/mrun --profile <yours> --timeout 10800 -- 'bash e2e/seqnet/run.sh cli cli-N'
../modal-build/mrun --profile <yours> --timeout 10800 -- 'SEQNET_PROOFS=real bash e2e/seqnet/run.sh cli cli-N'
../modal-build/mrun --profile <yours> --timeout 10800 -- 'bash e2e/seqnet/run.sh miniapp miniapp-N'
../modal-build/mrun --profile <yours> --timeout 3600 -- 'bash e2e/seqnet/run.sh build-lezcore core'   # lez_core as merged (Nix)
../modal-build/mrun --profile <yours> --timeout 3600 -- 'bash e2e/seqnet/run.sh build-lezcore rest'   # patched; the module
../modal-build/mrun --profile <yours> --timeout 10800 -- 'bash e2e/seqnet/run.sh lezcore lezcore-N'
../modal-build/mrun --profile <yours> --timeout 10800 -- 'bash e2e/seqnet/run.sh lezkill lezkill-N'      # R.7, after build-lezcore
../modal-build/mrun --profile <yours> --timeout 3600 -- 'bash modules/ferrata_bridge_ui/scripts/basecamp-build.sh OUT <module .lgx dir> <lez_core .lgx dir>'
../modal-build/mrun --profile <yours> --timeout 10800 -- 'BASECAMP_BUILD=OUT bash e2e/seqnet/run.sh basecamp basecamp-N'
../modal-build/mrun --profile <yours> --timeout 7200 -- 'bash e2e/seqnet/run.sh build-logoseth'                 # the send stack, logosctl, lez_core, the runner
../modal-build/mrun --profile <yours> --timeout 10800 -- 'bash e2e/seqnet/run.sh logoseth logoseth-N'
```

The inputs: the crown-live-3 LEZ bundle (`bundle-crown-live-3.tar.zst`, sha256 `0013bab1…`: the sequencer, the node, r0vm and the live runs' two LEZ programs: the attestation program of [`docs/image-ids.md`](../../docs/image-ids.md) and the bridge program from before milestone B1, which `lez/crown/build.sh`'s repack replaces with B1's, built from this tree or named by `CROWN_BRIDGE_BIN`) and the final R0BF
programs (`r0bf/checkpoint_b.bin`, `r0bf/release.bin`), which `scripts/reproduce-image-ids.sh build` rebuilds. Neither
is published: built from source as the [deployer guide](../../docs/guides/deployer-guide.md) §11 step 0 shows, they
are named by `SEQNET_BUNDLE` (`lez/crown/build.sh`'s `bundle.tar.zst`) and `SEQNET_R0BF` (the `r0bf/` directory).

| File | What |
|---|---|
| `run.sh` | `build`, `build-miniapp`, `cli NAME`, `miniapp NAME`, `build-lezcore [core\|rest]`, `lezcore NAME`, `lezkill NAME`, `basecamp NAME`, `deployer NAME`, `build-logoseth`, `logoseth NAME`, `robust NAME` |
| `drive.sh` | one run: session A, anvil and the vault, the user's keys, the deposit and capture (cli), the zone with the hook, Ethereum's transactions |
| `hook-cli.sh`, `hook-miniapp.sh`, `hook-lezcore.sh`, `hook-lezkill.sh` | what runs while the zone runs (`lez/crown/session.sh x`) |
| `common.sh` | the steps the hooks share: the operator's import, the gas drop's stand-in, the checkpoint, the relayer, the records |
| `ops.sh` | the same steps for the mini-app's test, run between the user's actions |
| `hook-robust.sh`, `deposit-leg.sh`, `robust-r06.sh`, `standin-prove.sh` | the robust run (`run.sh robust NAME`): the user's commands, the relayer, the attestor, the prover client and its stand-in prover interrupted and their endpoints failed (RFP-022 R.06, R.07; the cases in `hook-robust.sh`'s header) |
| `ethtxs.py` | anvil's transactions, named |
| `cli/src/bin/seqnet_fund.rs`, `seqnet_txs.rs`, `seqnet_chain.rs` | the gas drop's stand-in; the zone's transactions; the chain service of the mini-app's run |
| `modules/ferrata_bridge_ui/qmltest-logos/` | the Qt Quick Test runner with Logos Core behind the view, and the test |
