# The `ferrata` tool's gas drop on LEZ v0.4.1 with real proofs (RFP-022 U.5, Priv.7)

`ferrata claim` and `ferrata burn`, given no gas-drop setting, claim a private deposit and burn from it with the network's
gas-drop relayer paying the LEZ fees. The user never holds native LEZ. Every proof is real: LEZ v0.4.1's standalone
sequencer verifies each one (`RISC0_DEV_MODE` unset). The provers are r0vm 3.1.0 on one GPU (GeForce RTX 5070 Ti).
Run by `cli/v040/roundtrip.sh tool-gasdrop-v041-1` with the hook
[`deploy/testnet041/tool-gasdrop-hook.sh`](../../../deploy/testnet041/tool-gasdrop-hook.sh), 2026-12-22 from 22:58:26Z to
23:05:58Z, tools built from commit 71780ccad (`tools.sha256`). Nothing was sent to a public chain.

The network is the one of [`miniapp-gasdrop-v041-2`](../miniapp-gasdrop-v041-2/README.md), on loopback: its gas-drop
relayer as [`deploy/testnet041/gasdrop.sh`](../../../deploy/testnet041/gasdrop.sh) runs it (`ferrata-relayer
--gas-drops-only`, fresh keys), and the test network's gateway
([`deploy/testnet/host/bin/ferrata-gateway`](../../../deploy/testnet/host/bin/ferrata-gateway), `FERRATA_LEZ_TAG=v0.4.1`)
in front of the sequencer. The user's `--sequencer` is the gateway's `/rpc`; the tool finds the relayer beside it, at
`/relayer/gas-drop`.

## Steps and results

From `run/steps.tsv` (seconds are wall time). What the user typed and saw is in `run/user/`.

| step | result | s | detail |
|---|---|---:|---|
| anvil (no fork) | ok | 1 | port 18567, chain id 11155111, a block every 2 s |
| zone: programs and the stand-in instance | ok | 91 | both programs deployed through LEZ's loader; the stand-in light-client instance; zone tip 31 |
| vault deployed | ok | 27 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B) |
| deposit (private, 0.01 ETH) | ok | 1 | to the user's private /0, Ethereum tx 0x26f01940…baf6 (anvil) |
| operator import | ok | 49 | bridge Init, Register ETH, ImportRoot n=1 (block 60): 3 of 3 applied |
| the network's gas-drop relayer and gateway | ok | 33 | relayer 0xb6a1c56c…90ee; its private /0 funded in 25 s by a proven transfer of 400,000,000 native LEZ; 50,000,000 a drop |
| no native LEZ | ok | 5 | the user's public /0 and private /0 hold 0 |
| claim: the dry run | ok | 4 | the fee payer line names a one-time account credited by the relayer the gateway publishes; the claim is held by its delay (10 h after the deposit), then anvil mines past it |
| the opt-out, sent | ok | 9 | `--no-gas-drop --send --yes`: the fee payer line names the user's own account, which holds nothing, and the tool stops (short of the fee of 6,356,008). Nothing sent, no relayer asked |
| a dev-mode receipt | ok | 6 | the same claim's job made under `RISC0_DEV_MODE=1` and posted: the gateway answers 400, "the receipt does not check"; its inbox stays empty |
| the claim | ok | 130 | LEZ tx 42f9ba97…8b1d, applied 124 s after the command |
| the job again | ok | 9 | posted again: 409, "this deposit's job was taken already". `ferrata-gasdrop check-job` accepts the job as made and refuses it with another account's key, with one journal byte changed, and for another relayer |
| burn: the dry runs | ok | 11 | with no setting the drop's account pays from what the claim left; `--no-gas-drop` names the user's own account; from a wallet with no drop left the burn stops until `--no-gas-drop` confirms it |
| the burn | ok | 66 | 0.001 ETH to 0x…0B0B02, LEZ tx be658453…9c4a, applied 56 s after the command |

## The claim and the burn

- **The claim** (`run/user/06-claim.txt`): `ferrata … claim --send --yes`, no other setting. The drop's receipt was proven
  in 2.5 s and posted to the gateway, which checked it and handed it over. The relayer's sealed credit of 50,000,000 (tx
  8df1df44…e226, `run/lez/gasdrop-relayer.jsonl`) reached the one-time account 0xa94c201b…06f3, which received it in a
  private transaction of its own (tx a07c459a…11f7), pending 68 s after the job was made, 44,829,672 left. That account
  then paid the claim in the claim's own proof.
- **The burn** (`run/user/11-burn.txt`): `ferrata … burn --amount 0.001 … --send --yes`. The same account paid, from the
  34,484,428 native LEZ the claim left; 28,676,890 remained. No relayer was asked.
- **The user** holds 0.01 ETH after the claim and 0.009 ETH after the burn, both private, and 0 native LEZ, public and
  private, before the claim, after it and after the burn (`run/tool/user-native-*.json`).
- **Fees from the drop:** 5,170,328 native LEZ for receiving the credit, 10,345,244 for the claim, 5,807,538 for the burn.
- **Time and memory** (`run/tool/time-*.txt`): the claim 2 min 0 s wall, 99 CPU s, peak RSS 882,672 KiB; the burn 52 s
  wall, 76 CPU s, 882,712 KiB. The provers' own CPU and the GPU's memory were not sampled. The machine was shared with
  other work. On a CPU alone the mini-app's claim and burn proofs took about 15 and 12 minutes
  ([`miniapp-gasdrop-v041-2`](../miniapp-gasdrop-v041-2/README.md), 6 threads).

## Stand-ins

- The light client's committee for the operator's import: anvil has no beacon chain, so the stand-in instance and
  `ci_zone`'s test committee record the vault's block.
- The vault's verifier on anvil is the vault tests' `MockRiscZeroVerifier`. No release is made in this run.
- The relayer's public account was paid by the zone's faucet.
- The claim's delay: anvil mined 2,958 empty blocks at once.

## Records

- `run/steps.tsv`; `run/user/`: every command and its output, `INDEX` their order; `run/tool/`: the terms the gateway
  served before and after the refused job, its two refusals, the checker's four answers (`checker.jsonl`), the user's
  native LEZ, GNU time, `facts.json`.
- `run/lez/`: the relayer's lines, the gateway's log, the relayer's funding, the operator's steps, every zone transaction
  (`transactions.tsv`).
- `zone/`: the sequencer's configuration, logs and environment; `sequencer-roundtrip.log`. Machine paths are shortened.
- A first start at 22:52:57Z was stopped by hand after 5 minutes, before the claim: its proofs ran on the CPU, because the
  round trip's script sets its own r0vm. The hook now takes another r0vm 3.1.0 from `TOOLRUN_R0VM`. Not kept.

## Not shown here

- A public network with a relayer: LEZ's public testnet publishes none, so there the user's own account pays unless a
  relayer is named by hand (`--relayer`, `--gas-drop-inbox`), as in
  [`testnet041-bridge-1`](../testnet041-bridge-1/README.md).
- The mini-app's view driven through the gas drop.
