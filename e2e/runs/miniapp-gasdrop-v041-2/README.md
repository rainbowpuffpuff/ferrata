# The mini-app's gas drop on LEZ v0.4.1 with real proofs (RFP-022 U.5, Priv.7)

The mini-app's module (`ferrata_bridge_module`'s Rust core, driven headless by its `call wallet` driver
`bridge-module-call`, no view) claims a private deposit and burns from it with no gas-drop setting, as a person who
leaves the view's defaults would. Its chain service (`seqnet-chain`) reads the network's gas-drop relayer from its
sequencer's origin, as `ferrata claim` and `ferrata burn` do (EVIDENCE row 258). Every proof is real: LEZ v0.4.1's
standalone sequencer verifies each one (RISC0_DEV_MODE unset; r0vm 3.1.0 from the bundle, on the CPU, 6 threads, no GPU).
Run by `cli/v040/roundtrip.sh miniapp-gasdrop-v041-2` with the hook
[`deploy/testnet041/miniapp-gasdrop-hook.sh`](../../../deploy/testnet041/miniapp-gasdrop-hook.sh) on this machine,
2026-12-22 from 16:03:46Z to 17:02:12Z. Nothing was sent to a public chain.

The network, as the test network would run it, on loopback: its gas-drop relayer as
[`deploy/testnet041/gasdrop.sh`](../../../deploy/testnet041/gasdrop.sh) runs it (`ferrata-relayer --gas-drops-only`,
fresh keys), and the test network's gateway
([`deploy/testnet/host/bin/ferrata-gateway`](../../../deploy/testnet/host/bin/ferrata-gateway), `FERRATA_LEZ_TAG=v0.4.1`)
in front of the sequencer. The gateway serves `/rpc` and `/relayer/gas-drop`: the terms, the pinned guest `gasdrop_31`
and the inbox. It checks each job's receipt with `ferrata-gasdrop check-job` before the job counts.

## Steps and results

From `run/steps.tsv` (seconds are wall time).

| step | result | s | detail |
|---|---|---:|---|
| anvil (no fork) | ok | 0 | port 18557, chain id 11155111, a block every 2 s |
| zone: programs and the stand-in instance | ok | 69 | both programs deployed through LEZ's loader; the stand-in light-client instance; zone tip 24 |
| vault deployed | ok | 40 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B) |
| deposit (private, 0.01 ETH) | ok | 3 | to the user's private /0 by the `ferrata` tool, Ethereum tx 0xd36de726…1cd7 (anvil) |
| operator import | ok | 31 | bridge Init, Register ETH, ImportRoot n=1 (block 56): 3 of 3 applied |
| the network's gas-drop relayer and gateway | ok | 355 | relayer 0x8bbbaaf6…cb1a; its private /0 funded in 346 s by a proven transfer of 400,000,000 native LEZ (tx 755abbb5…da37, block 162); the gateway publishes it at http://127.0.0.1:39351/relayer/gas-drop, 50,000,000 native LEZ a drop |
| the chain service | ok | 1 | seqnet-chain on 127.0.0.1:44703; its sequencer is the gateway's `/rpc`; proofs real |
| the mini-app's private claim and burn | ok | 2,991 | both settled with real proofs; fee payer of both: the drop's one-time account 0xa94c201b…06f3; the user's own native LEZ 0/0 before and after |

## What the module answered

From `run/miniapp/replies.jsonl` (one line per call of `run/miniapp/calls.jsonl`).

- Line 3, `gas_drop` with no setting: the relayer read from the gateway, 50,000,000 native LEZ per deposit, for claim
  and burn, guest image 0xce3ad533…8125. The fee payer line is the `ferrata` tool's: "a fresh one-time private account,
  credited (sealed) by the network's gas-drop relayer … the relayer learns a time, that account and the address you post
  from, never which deposit …; --no-gas-drop pays from your own private account instead".
- Line 4, `gas_drop` with `no_gas_drop`: `opted_out` true, no relayer, and the own-account lines of the tool.
- Line 6, the claim (ClaimPrivately, block 846, tx 12bdf72b1f76fb7b8edf3ce37f0e871ce866d896396f871f07c64a402d95d1b4):
  queued 16:12:32Z, settled 16:47:30Z (2,098 s). Its gas drop took 1,093.6 s: the drop's receipt proven in 43.9 s and
  posted to the gateway; the relayer's sealed credit of 50,000,000 (tx 26899e56…338e, block 378, `run/lez/gasdrop-relayer.jsonl`);
  then the one-time account received it in a private transaction of its own (tx 7d650f05…2276, block 527, the chain
  service's log), which left 44,829,672 in its note. The claim's receipt is 223,047 B, its transaction 238,643 B.
- Line 9, the burn of 0.001 ETH to 0x…0B0B01 (block 1124, tx 5348048d9ffa81624723419de1ddfd572fbedc2b16bb3ea13e6170e77b01537d):
  queued 16:47:38Z, settled 17:00:39Z (781 s). It paid from the 34,484,428 native LEZ the drop left after the claim, with
  the same one-time account; no relayer was asked. Its `prove_ms` is 736,170 ms; receipt 223,047 B, transaction 237,954 B.
- Lines 7 and 10, `scan`: the deposit claimed, the private holding 10,000,000,000,000,000 base units, then
  9,000,000,000,000,000 and burn 0 recorded.
- The user's own native LEZ, public /0 and private /0: 0 and 0 before the claim and after the burn
  (`run/miniapp/user-native-before.json`, `user-native-after.json`). Fees from the drop: 5,170,328 native LEZ for the
  receiving transaction, 10,345,244 for the claim (44,829,672 less 34,484,428), the burn's from the rest.
- The claim's `prove_ms` (2,010,527 ms) counts from before its gas drop: in this run the timer started before the drop's
  steps. It was fixed after the run (`cli/src/bin/seqnet_chain.rs` now starts it after them). The claim's own proving
  and sending took about 917 s.

## Resources

- The driver: 48 min 26 s wall, 0.08 CPU s, peak RSS 5,876 KiB (`run/miniapp/time-module.txt`).
- Own CPU over 2,998 s, not their provers' (`run/miniapp/samples.tsv`, every 5 s): the chain service 6.31 CPU s
  (RSS at most 45,016 KiB), the relayer 1.27 CPU s (32,764 KiB), the gateway 1.60 CPU s (35,548 KiB).
- The provers (`run/miniapp/r0vm-samples.tsv`, every 2 s, from 16:34:52Z only): the claim's proof 2,718.6 CPU s, peak
  9,628,448 KiB (9.18 GiB); the burn's proof 707 s wall, 2,557.9 CPU s, peak 9,626,956 KiB; a 22-s run of 85.7 CPU s
  at 16:47:46Z. Not sampled: the relayer's credit proof (about 16:13 to 16:23Z), the receipt's proof, the receiving
  transaction's proof and the claim proof's start. The machine was shared with other work.

## Stand-ins

- The light client's committee for the operator's import: anvil has no beacon chain, so the stand-in instance and
  `ci_zone`'s test committee record the vault's block.
- The vault's verifier on anvil is the vault tests' `MockRiscZeroVerifier`. No release is made in this run.
- The relayer's public account was paid by the zone's faucet (tx 04b41b49…d5ee, block 50).

## Records

- `run/steps.tsv`; `run/miniapp/`: the calls, the replies, the driver's GNU time, the user's native LEZ before and
  after, the terms the gateway served (`terms-served.json`), the samples above, `facts.json`.
- `run/lez/`: the relayer's lines, the gateway's log, the relayer's funding, the operator's steps, every zone
  transaction (`transactions.tsv`, 2,372 rows).
- `zone/`: the sequencer's configuration, logs and environment; `sequencer-roundtrip.log`.
- Not kept: the chain service's raw call log (it carries the session's seed). Paths under the owner's home are shortened.

## Run 1

Run 1 (`miniapp-gasdrop-v041-1`, not kept in the tree) stopped at the claim. The gateway answered 503: "the receipt
checker did not answer (FileNotFoundError)". `cli/v040/roundtrip.sh` copies a fixed list of tools, without
`ferrata-gasdrop`. The hook now takes it from `MINIAPP_BIN` and checks it before anything starts.

## Not shown here

- The test network we run: its relayer is not deployed. Where none is published, the user's own account pays the fee.
- The view driven through the gas drop: its Qt Quick test's devnet stand-in publishes no relayer. The view's claim hold
  (a random delay, kept by the view) is not part of this run: the module claimed at once.
- The `ferrata` tool's commands on this path with real proofs (row 258 ran in dev mode).
- A gas-dropped claim sent through Logos Core's `lez_core`: with a gas drop the module sends through the chain service.
