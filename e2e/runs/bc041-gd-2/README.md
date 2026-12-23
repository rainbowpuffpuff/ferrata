# bc041-gd-2: the mini-app driven through the gas drop in one headless Logos Basecamp (RFP-022 U.5, Priv.7)

**Result: passed.** The run had 12 steps in Basecamp and every one passed. The user holds no native LEZ and nobody funds it.
The view's gas-drop box stays as it opens, checked. The network's gas-drop relayer pays the private claim's LEZ fee, and
what its drop leaves pays the burn's. The run ends after the burn: no checkpoint, no release.

- **When:** 23 December 2026, 05:11:22Z to 06:15:44Z.
- **Where:** a Linux PC of ours, niced, 5 threads for proofs.
- **Tree:** `ffc19de7`, driver `e2e/basecamp041/roundtrip.mjs` with `BC041_GASDROP=1`.
- **Packages:**
  - `ferrata_bridge_module` u12-module-5, from `ea854d28` (lgx `68b552fc…`).
  - `ferrata_relayer_module` u12-relayer-1 (lgx `bf9b765f…`).
  - Both are on RISC Zero 3.1.0 with circuits 4.1.0.
  - The other packages are as in bc041-10, listed in [`run/basecamp/modules-root.txt`](run/basecamp/modules-root.txt).
  - We used `evm_keystore_cli`, not `evm_keystore_ui`.
- **Chains:**
  - anvil forking Sepolia block 12,394,172.
  - LEZ v0.4.1 (`34782113`, unmodified), standalone sequencer, a block every 3 s.
- **The network's side:** the section "the network: its gas-drop relayer and its gateway" of
  `deploy/testnet041/miniapp-gasdrop-hook.sh`, run by `eval`, the same as the owner's tool run (EVIDENCE row 359).
  - It runs `gasdrop.sh`'s relayer with fresh keys. Its public account was funded from the zone's faucet. Its private
    account was funded in 511 s.
  - It runs the test network's gateway in front of the sequencer (`/rpc`, `/relayer/gas-drop`). The gateway checks a job's
    receipt before it accepts the job (`GASDROP_CHECK_DEV=0`).
  - The module's session gets the gateway's `/rpc` as its sequencer. There it finds the relayer
    `0x067148f6…0979b`, with a drop of 50,000,000 native LEZ for a claim and a burn.
- **Proofs:** real (`RISC0_DEV_MODE` unset), r0vm 3.1.0 on the CPU, verified by the sequencer.

## What it shows

| Step | Result |
|---|---|
| Deposit screen, as it opens | The gas-drop box is checked. The module's `fee payer:` line names the network's relayer `0x067148f6…0979b` (terms published at the gateway's `/relayer/gas-drop`). The indicator says "a gas drop pays the LEZ fee", and the exposure reads "Minimal" (picture `b08-deposit-defaults-gas-drop-on`). |
| Box unchecked once | The view asks for the acknowledgement, which is not given. The indicator says no gas drop pays, and the exposure reads "Elevated: a timing or fee-payer correlation" (`b08a`). |
| Box checked again | No acknowledgement is asked, and a gas drop pays (`b08b`). |
| Deposit | 0.001 ETH to a private account, approved in `evm_signer_ui` (s01). Transaction `0x54ba2a…2547b2` in block 12,394,181. The vault holds 1,002,000,000,000,000 wei more. |
| The user's own native LEZ before the claim | Public /0 is 0 and private /0 is 0 (`seqnet-fund --balances`). No `ops fund` was run. |
| Private claim | The claim screen names the fee payer: a fresh one-time private account, credited and sealed by the network's relayer (picture `b14a`; the review shows the same line). <br>The relayer's credit: 44,829,672 native LEZ in the one-time account `0xa94c201b…06f3`, sealed. The gas-drop receipt was proven in 65.4 s, and the drop took 1,432.7 s from the ask (the relayer deferred the job once). <br>Job 2 settled after 2,259,238 ms in LEZ block 1024, private. |
| Private burn | To a fresh address. The fee was paid from the 34,484,922 native LEZ the drop left in the same one-time account, so the claim's fee was 10,344,750. Job 3 settled after 696,593 ms in LEZ block 1263, private. |
| The user's own native LEZ after the burn | Public /0 is 0 and private /0 is 0. |
| The relayer's lines | 1 drop done, 0 refused, 1 deferred. Amount 50,000,000, applied, sealed, nullifier `0xcd6efdc2…adad`, one-time account `0xa94c201b…06f3`, transaction `09e9270f…cb3b`, 1 send. |

**Who sent the gas-dropped claim and burn: the chain service (`seqnet-chain`), not `lez_core`.** The module's job records
it: "via the chain service: a gas drop's one-time account pays the fee: the module's lez_core send
(`send_generic_private_transaction_with_accounts`) names no other fee payer". The chain service proved both through r0vm
and sent them. In bc041-10 the private claim and burn without a gas drop were proven and sent by `lez_core`.

**Where the relayer is named on screen.** The deposit screen shows the box, its indicator and the static item in the leak
list. The module's line naming the relayer is on the claim screen (`claim.feePayer`) and in the claim's review, and the view
holds it from the moment it connects.

## Records

- `run/basecamp/events.jsonl`: every click, module call, chain read and check.
- `run/basecamp/summary.json`: the claim and burn with their `gas_drop` and `fee_payer`, the balances before and after, and
  the relayer's lines.
- `run/basecamp/shots/`: `b01` to `b21` and `s01`.
- `run/basecamp/terms-served.json`: the terms the gateway served.
- `run/lez/gasdrop-relayer.jsonl`, `run/lez/gateway.log`, `run/lez/gasdrop-fund-*.jsonl`: the network's side.
- `run/steps.tsv`, `sequencer-roundtrip.log`: the hook's steps and the zone. In `run/steps.tsv`, the line labelled with the
  gas drop's step a second time is the step "keys and the chain service" (a label left over from the section run by
  `eval`).

No machine path, key or password is in the records. The hook searched them for each of its 9 secret files' contents, and
`scripts/scrub_records.py` found no machine path.

The run before it, bc041-gd-1 (04:55Z), stopped at its fourth step. `ferrata_relayer_module` refused the
`FERRATA_SEQUENCER` that Basecamp had inherited from the gas drop's section. No step of the user had run. Fixed in
`ffc19de7`. Its records are not kept in the repository.
