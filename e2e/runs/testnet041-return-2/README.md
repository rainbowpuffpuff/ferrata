# testnet041-return-2: one checkpoint over 18 burns, then 18 releases, under rule (A) on LEZ's public testnet (v0.4.1) and Sepolia

Written by `driver/readme.py` at 2026-12-24T05:54:47Z from the files of this directory. Agent return2 (wave 6).

## Summary

- **What.** The lane volume burned 18 notes on LEZ's public testnet (9 of ETH, 9 of the test ERC-20 TUSD; 17 private, 1 public), each to its own fresh Sepolia address. This run released all 18 under rule (A) with **one** checkpoint: a candidate proof, the wait W, a beacon, the Echo on LEZ, the finalisation proof, then one release per burn. 18 of 18 releases are done; 21 vault transactions in all.
- **Whose accounts.** Every account in this record is the owner's test account: the relayer `0x727d18759b2F120e228275D00a9690450E896cfD`, payer-022 (the Echo), the two LEZ wallets that burned (run022's user U and recipient R), and the 18 Sepolia recipients (`keys/volume-burn/burn-NN`). No outside user took part.
- **Sends (approved; what was sent is in `transactions.tsv`).** Sepolia: from the relayer only, to the vault only (`FERRATA_SEPOLIA_SEND=yes`): submitCandidate, recordBeacon, finalize and 18 releases. LEZ: the Echo, once, from payer-022 (`FERRATA_TESTNET_SEND=yes`). The owner approved these on 22 Dec ("18 more round trips between Sepolia and the LEZ testnet from our test accounts, some with the test ERC-20"). Nothing went to mainnet; no freeze, admin or role transaction.
- **The parent.** The vault's finalState before this run was the state at LEZ 22448 (`e2e/runs/testnet041-return-1/`). The guest takes that state whole; this checkpoint's blocks start at 22449. The driver rebuilt it from the vault's genesis tip T0 = 21865 by the rule's own extension and checked its digest against finalState before anything else (`ferrata_rule_a parent`, `steps/preflight.log`).
- **How.** One unattended driver (`driver/driver.sh driver/public.conf`, tmux `t041-return2-driver`), started by a poller when volume's handoff appeared. It keeps a file per finished step and restarts from the last one. Every vault transaction was first made as an eth_call that had to be accepted; every expected refusal was checked the same way (`probes.tsv`). Anything else stops it. **The run is finished**; its steps and their times are in `steps/steps-done.tsv`.

| | |
|---|---|
| LEZ | https://testnet.lez.logos.co (LEZ v0.4.1), channel `04`×32; inscriptions read from our own node (read only) |
| Sepolia | chain id 11155111, through https://ethereum-sepolia-rpc.publicnode.com (the CLI's log reads through rpc.sepolia.ethpandaops.io and eth-sepolia.api.onfinality.io) |
| vault | `0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112` (FerrataVaultV040, mode A, delta 39,660 s, turnSeconds 900 s, nMin 4, tMin 3), run022's |
| guests | checkpoint_lez040 `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`, release `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`; r0vm 3.1.0; Groth16 by RISC Zero's pinned prover image |
| T, LAST | T = 26636 (the last burn's block or the first after it inscribed by a key of the set), support complete at 26664 |
| the checkpoint | parentState `0x1455d4a5abde1384ea4d402d7a4a261be47753f5811e9b9419eb4fd9dfcdd5d7` → newState `0x32988906d5fa23c0ce4a7173945325e2fdc08d8bb88e7c64f4dc007d9a9fb0e2`; burnRoot `0xe00bcfa8b15461846b80ef78ba44ce008c6b6e3e933ab4789330f8d1998d0219` over 20 burns (2 before) |
| Echo | LEZ block Y = 28047; support after it complete at 28069 |

## Trust

- **The committee is the zone's 4 founding channel keys, with threshold t = 3.** A tip T counts only once 3 keys of the set, other than T's producer, have inscribed LEZ blocks after it (after Y, the Echo's block, for the finalisation). With 4 keys, every key but the producer must sign. **That is below the proposal's six keys for production.** It is a testnet with four founding operators.
- **It uses the channel's creation configuration, not the live one.** When the vault was deployed (18 Dec) the live configuration had 5 keys (t = 4) and its fifth key posted nothing, so the owner chose the creation set (ADR 0068; run022). In this run's scan of the channel (6,436 ops from slot 6,045,000) the only signers are `09f5c8bf…`, `491422db…`, `6704e6c2…`, `84691d3d…`, and there is 1 configuration op. The vault's lezConfigId pins the creation set; the builder refuses a span with a configuration change it is not told of, and the driver watched for one during the wait (`reads/watch.log`).
- **A configuration change inside the span, seen and not applied.** At L1 slot 6,398,272 (22 Dec, about 15:48Z; tx `a3c816f5…`) the testnet's operators set 6 keys: the four founding keys and besides them `431e4ff1…` and `64314349…` (the first in the live configuration since 18 Dec, the second new); the posting timeframe (900 s) unchanged. ADR 0068 says a span with a configuration change is refused. The owner let this one through (the driver read their answer at 2026-12-23T11:03:22Z; its time and sha256 are in `steps/owner-gate.log`): the builder names it (`--config-seen`), checks that it keeps every founding key and the posting timeframe, and records it in the inputs' metadata as not applied (`configSeen`). The guest's input carries no configuration change, so the rule's committee stays the four founding keys. Under rule (A) with the channel's new 6-key set a tip would need 4 keys besides its producer; this run's tips have 3, all founding keys. The keys besides the founding ones inscribed 0 times in this run's scan. Any other configuration op stops the driver.
- **No key of ours can release anything.** A release needs a seal of the release guest over a burn root of a finalised checkpoint. A checkpoint is finalised only by two proofs over the zone's blocks under those channel keys: the candidate, then the finalisation, which echoes a beacon recorded at least W after the candidate. The vault's image ids, verifier, lezConfigId and genesis are immutable. The relayer key only pays gas, and is named as the checkpoint-fee recipient. The watchers and the freeze authority can cancel or pause, which delays a release; they cannot make one. None of the four channel keys is ours.
- **But RISC Zero 3.1.0 accepts forged receipts.** RISC Zero's advisory of 15 December 2026 (GHSA-2hwm-f3w3-mqh4) says that in RISC Zero 3.1.0 and earlier a prover can forge receipts of every kind. This vault verifies with RISC Zero's 3.1.0 verifier, so it would also accept a forged checkpoint or release seal. Until the Ethereum side moves to 3.2.0, the vault's escrow is protected by nobody forging, not by the proofs. The proofs of this record were made from the zone's public blocks by the guests, and each guest's journal equals the native rule's output over the same input (`journal_equals_native` in `proofs/*/exec.out`), which anyone can re-run without the proof system.

## The 18 releases

Amounts in the token's units; the recipient's balance read before and after its release, in its own token (`balances.tsv`, base units). Expected: the denomination less the burn fee, the checkpoint fee and the relay fee.

| # | burn | kind | amount | LEZ burn (block) | Sepolia recipient | release transaction (block) | gas | received | expected |
|---|---|---|---|---|---|---|---|---|---|
| 1 | R-p09 | public | 0.001 ETH | `37685cf31b6d1077…` (26,419) | `0x2158dFdF841B4FFfb90Cc55B54b3796ad70A39b8` | `0xfe07585a15097f50799ba2e97f2747a555fdd7d2fbce546360c120d7f870659c` (12,401,091) | 707,462 | 0.000997 ETH | 0.000997 ETH |
| 2 | U-b01 | private | 0.001 ETH | `b74934cae5c55288…` (26,426) | `0x3C404f6B869BCdFD7AfBd8a472D9BaC6F10bDB09` | `0xca0d770d5ac4693d01cb1f23fecde054ec62652dd01847945c4509805692ec8b` (12,401,092) | 707,438 | 0.000997 ETH | 0.000997 ETH |
| 3 | U-b02 | private | 0.001 ETH | `c06df9d24b0239f7…` (26,442) | `0xEF9727D19DA63d0Da409A90c907cC630b18D336d` | `0x8db26d8c9e65bc43c20f374687fb90fbcfce2746f4ba9b7bbfb5a9dac0b55f9e` (12,401,093) | 707,450 | 0.000997 ETH | 0.000997 ETH |
| 4 | U-b03 | private | 0.001 ETH | `feb905594bea1269…` (26,461) | `0xEDd90960aCd0527a2c43ce46EaB21A5F2F26424d` | `0x4765072de0f6e84939704068f7af389afce4202d24350abc6cd61d5173e4b7f2` (12,401,094) | 707,450 | 0.000997 ETH | 0.000997 ETH |
| 5 | U-b04 | private | 0.001 ETH | `6f91424177f327fa…` (26,470) | `0x207481Fbf099EA0aF06043e3Ef0ffBfA49935655` | `0x3f62fc2a7201e7ca4c23b6f884c407ecaac1058f36f42bdc4772d74fd8895104` (12,401,095) | 707,450 | 0.000997 ETH | 0.000997 ETH |
| 6 | U-b05 | private | 0.001 ETH | `4a52d92ed308d125…` (26,475) | `0xB939375A586209441Bc540752cD5052d043C4219` | `0xef73bcb0fafa40f4513f895bf225d93bc18d53a12954cf01cb011cfe5bb365a6` (12,401,096) | 707,438 | 0.000997 ETH | 0.000997 ETH |
| 7 | U-b06 | private | 0.001 ETH | `19b73f2982b419cd…` (26,483) | `0x30EbA2FCb0490E4c747a4Bba1e0230f11dfaCBe6` | `0xa8409bb32dd28c3226002ef3bdedadf5a420c21a18e9e780531deaddd73017b6` (12,401,097) | 707,414 | 0.000997 ETH | 0.000997 ETH |
| 8 | U-b08 | private | 100 TUSD | `13bf5a574fc0bb1f…` (26,488) | `0x4cCE4027aec5AbeDf4f0236A3d0781aAe4699687` | `0x124efe0f28a0628d4d0406c4cbec172e73c63d07a1df90f9c915d05bdece7b35` (12,401,098) | 961,184 | 99.65 TUSD | 99.65 TUSD |
| 9 | U-b13 | private | 0.001 ETH | `7f4206e294103289…` (26,496) | `0x2CF047Ee5A07b67b3AFAe1E7e9EdB28bE1440b7f` | `0x0ba4ebc99a0674e4950ab4070f77b69e325cd5ba793d24cd78d37c7fdfc1773a` (12,401,099) | 717,462 | 0.000997 ETH | 0.000997 ETH |
| 10 | U-b10 | private | 100 TUSD | `7af5d757bcf776e2…` (26,560) | `0x29704871237acDa1C4965b6a4e546fc00D3968e8` | `0x5c7b0b4d071e2e8bc3d7cb2eec4f37b6fab6aa85f746a60a3d12ed08303a9b42` (12,401,100) | 657,400 | 99.65 TUSD | 99.65 TUSD |
| 11 | R-b14 | private | 100 TUSD | `0586f17ed2908991…` (26,563) | `0x104f89395A9ED7aF52139b18025B11315B49ABd9` | `0x088b0bec8da5d4884dd477df339b0af6022dc6c3819d33e0db80e82eed77e697` (12,401,101) | 647,412 | 99.65 TUSD | 99.65 TUSD |
| 12 | U-b11 | private | 100 TUSD | `c2090c1f58ba4845…` (26,574) | `0x1208972fc6a9018e2B82FBB0698fb9C011Dd3947` | `0x40325d5a372ac63636b03157db0fb893fd130c6774d20df9cd0de15cebbc4319` (12,401,102) | 647,400 | 99.65 TUSD | 99.65 TUSD |
| 13 | R-b15 | private | 100 TUSD | `87aaa858cf91b096…` (26,576) | `0x78f408555595B01CBDd9fa1fa7F58DaF1C700bdF` | `0xef8daf22e8d81f699cb591caea34a24e4f84a2b2164ad5d3403cebb3b0dbbd73` (12,401,103) | 647,400 | 99.65 TUSD | 99.65 TUSD |
| 14 | U-b12 | private | 100 TUSD | `e4c89f31dcde15c8…` (26,593) | `0x4ef4E16a352594113cd67b869dBb6Aa02b2ce952` | `0x7aa14997e4b619ac0a8a452abbd3c5cbfafce3a79c01f0eec0d42dab5d725c2f` (12,401,104) | 647,412 | 99.65 TUSD | 99.65 TUSD |
| 15 | R-b16 | private | 100 TUSD | `ba2f656fc71b54b9…` (26,596) | `0xED103F014CE7177246549dA2110Dea5684A3641b` | `0x726b8c9f699268dbf568ec38b66037fcbb14ee2ecd66122373aee591acd6bf05` (12,401,105) | 647,412 | 99.65 TUSD | 99.65 TUSD |
| 16 | U-b07 | private | 100 TUSD | `edcd4a6e7303e7a6…` (26,614) | `0xB1f72e8a3caf581eFfa82Ce9651C7F7e7118a91E` | `0xdc6dc0d716ff5049bfadf938a30c38551a20a15181b228798fc2d74e7243fcd6` (12,401,106) | 647,412 | 99.65 TUSD | 99.65 TUSD |
| 17 | R-b17 | private | 100 TUSD | `2fba36faf0cbdb30…` (26,621) | `0x0565029A752577546f7b657b42Bc9664F61bBB53` | `0x0a851704e0c0af897cecd1afb36b1f8f169ab510465d0fd4234b6dc43af1f05f` (12,401,107) | 647,388 | 99.65 TUSD | 99.65 TUSD |
| 18 | U-b18 | private | 0.001 ETH | `e43668b9ec3e15b8…` (26,636) | `0xbDaAf13940949906d6a78c61ae68a76379dA7Ce5` | `0xfb08f8e86893e202baf65c024618ad7b2b9b913b63ebafd27f2e5f9247f0ffab` (12,401,108) | 717,450 | 0.000997 ETH | 0.000997 ETH |

The other vault transactions:

| what | transaction | block | block time (UTC) | gas | status |
|---|---|---|---|---|---|
| submit-candidate | `0x01f9e9af76d7134acacefb8999c7d1f5f7879b4332c6beb2bfa5bffd3abcf454` | 12,395,855 | 2026-12-23T11:03:36Z | 985,463 | 1 |
| record-beacon | `0x8df08ece2e39a5e8fd77d06d2762b8f08e457d577faef131603b816658bb71e7` | 12,399,051 | 2026-12-23T22:35:00Z | 262,068 | 1 |
| finalize | `0x54fdd69f26400f8c67296fabfeddd9bc592e796b39d760fcfa8212435e9135d3` | 12,401,080 | 2026-12-24T05:46:36Z | 1,000,230 | 1 |
| the Echo on LEZ (payer-022, nonce `0x57ca0cdc66e84a8b…`) | `686f1c36dd427729b7333f556f8658a9938d0176b6c4456aa033b0262449539c` | 28047 (LEZ) | | | in a block |

Failed transactions on the public networks: none (`transactions.tsv`: every status 1).

## Proofs: sizes and times (this PC, nice 5)

| proof | input | user cycles | segments (2^20, executor) | STARK on | STARK | p254 | Groth16 wrap (CPU) | seal |
|---|---|---|---|---|---|---|---|---|
| candidate (LEZ 22449–26664) | 22,184,199 B | 113,787,446 | 149 | GPU | 8 min 41 s | 2 s | 45 s | 260 B |
| finalisation (LEZ 22449–28069) | 25,724,824 B | 102,157,377 | 144 | CPU, 14 threads | 6 h 36 min 5 s | 4 s | 49 s | 260 B |
| 18 releases (one each) | 1,340 B | 77,736 | 1 | GPU | 2 s–9 s | 1 s–2 s | 24 s–41 s | 260 B |

Each checkpoint proof covers every LEZ byte after its parent's tip (here 22448). The releases' proofs were made while the candidate waited, against its burn root (`FERRATA_RELEASE_ROOT`); per-release times are in `proofs/release/*.steps.txt`.

"GPU": the STARK and `identity_p254` steps ran on this PC's GPU (`driver/prove-gpu.sh`: r0vm 3.1.0 built with CUDA from crates.io, 2^19-cycle segments; `tools.sha256`), the Groth16 wrap on the CPU. Each GPU receipt was verified against its image id and the expected journal with this lane's own `ferrata-e2e` before it was used, and the public vault's verifier accepted a GPU seal of each guest before the driver relied on it (`reads/gpu-check.txt`). The prover falls back to the CPU, step by step, when the GPU is busy or a step fails.

## Refusals checked on the public deployment

Each is an eth_call to the public vault with the expected error (`probes.tsv` in order; `steps/probes-raw.log` has the raw answers). Repeated per burn, they are counted here.

| what | expected | got | verdict |
|---|---|---|---|
| candidate: its burn root replaced, the real seal | VerificationFailed | VerificationFailed | PASS |
| candidate: another prover named, the real seal | VerificationFailed | VerificationFailed | PASS |
| candidate: an Echo nonce in a candidate | EchoNonceNotZero | EchoNonceNotZero | PASS |
| candidate: the genesis state as its parent | ParentNotFinal or VerificationFailed | ParentNotFinal | PASS |
| candidate: the real call | accepted | accepted | PASS |
| release <burn> while the candidate waits (its burn root not final) (18 burns) | BurnRootNotAccepted | BurnRootNotAccepted | PASS (18 of 18) |
| submit-candidate (eth_call first) | accepted | accepted | PASS |
| candidate: the same candidate again | CandidateAlreadySubmitted | CandidateAlreadySubmitted | PASS |
| record-beacon (eth_call first) | accepted | accepted | PASS |
| finalize: the candidate's own beacon (recorded at S, before S + W) | BeaconTooEarly | BeaconTooEarly | PASS |
| finalize: its burn root replaced, the real seal | CandidateMismatch | CandidateMismatch | PASS |
| finalize: the real call | accepted | accepted | PASS |
| finalize (eth_call first) | accepted | accepted | PASS |
| release-R-p09 (eth_call first) | accepted | accepted | PASS |
| release-U-b01 (eth_call first) | accepted | accepted | PASS |
| release-U-b02 (eth_call first) | accepted | accepted | PASS |
| release-U-b03 (eth_call first) | accepted | accepted | PASS |
| release-U-b04 (eth_call first) | accepted | accepted | PASS |
| release-U-b05 (eth_call first) | accepted | accepted | PASS |
| release-U-b06 (eth_call first) | accepted | accepted | PASS |
| release-U-b08 (eth_call first) | accepted | accepted | PASS |
| release-U-b13 (eth_call first) | accepted | accepted | PASS |
| release-U-b10 (eth_call first) | accepted | accepted | PASS |
| release-R-b14 (eth_call first) | accepted | accepted | PASS |
| release-U-b11 (eth_call first) | accepted | accepted | PASS |
| release-R-b15 (eth_call first) | accepted | accepted | PASS |
| release-U-b12 (eth_call first) | accepted | accepted | PASS |
| release-R-b16 (eth_call first) | accepted | accepted | PASS |
| release-U-b07 (eth_call first) | accepted | accepted | PASS |
| release-R-b17 (eth_call first) | accepted | accepted | PASS |
| release-U-b18 (eth_call first) | accepted | accepted | PASS |
| release <burn> again (replay) (18 burns) | NullifierAlreadyUsed | NullifierAlreadyUsed | PASS (18 of 18) |

## Rehearsed first

- **End to end on the stand-in zone** (`rehearsals/standin1/`): `ferrata_rule_a standin` blocks inscribed by 4 test keys (t = 3), a parent with 2 burns, then 18 synthetic burns (9 ETH, 9 of a stand-in ERC-20; two denominations each), against a stand-in FerrataVaultV040 (mode A, delta 39,660 s) on my anvil fork of Sepolia, with real proofs (4 threads) and anvil's clock moved over the waits: 21 transactions, all status 1; 66 probes PASS, 0 not.

## What went otherwise than planned

- **The driver's copy of the zone's state was replaced by hand.** The `Echo` is made with a copy of the zone's state that follows LEZ block by
  block. On 23 December at 21:06:59Z it reported that the testnet had replaced the blocks around the one it stood at (23,614), so it could not go on
  (`steps/wait-w.log`; the driver took it as not fatal). At 21:14:30Z, 80 minutes before the beacon, it was replaced by the copy that the light client's
  updater keeps, after a test beside the run. The `Echo` then went out 56 s after the beacon. The vault, the proofs and their inputs do not use that
  copy: the inputs are built from the blocks LEZ's RPC and the channel's inscriptions give.
- **The finalisation's proof ran on the CPU** and took 6 h 36 min; the candidate's took 8 min on the GPU. Other work was using the GPU when it
  started, and the prover then goes to the CPU by itself.
- **The driver stopped once after `finalize` and was started again.** It reads the vault's `finalState` right after the transaction. The public
  endpoint's server that answered was a block behind, so the driver saw the old value and stopped at 05:46:37Z, as it does whenever something
  is not as expected (`steps/driver.log`). The transaction had succeeded. Started again at 05:49:02Z, the driver found it by the hash it
  had kept, sent nothing twice and went on. Its copy now reads each recipient's balance at the release's own block. By then the 120 s release
  delay was over, so this run does not show a release refused inside it; the first return leg does
  ([`testnet041-return-1`](../testnet041-return-1/README.md)).
- **The last step, this record, stopped once at 05:53:29Z.** By then all 18 releases were paid and their replays refused. One of the checks for
  private data had lost its word list (BIP-39's English words): the copy it read had been cleaned off the machine. With the same list put
  back (sha256 `2f5eed53…dbda`) the check passed.

## Re-check, with no explorer

```sh
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'finalState()(bytes32)' --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'burnRootStatus(bytes32)(bool,uint256)' 0xe00bcfa8b15461846b80ef78ba44ce008c6b6e3e933ab4789330f8d1998d0219 --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast receipt <transaction hash> --rpc-url https://ethereum-sepolia-rpc.publicnode.com
curl -s -H 'Content-Type: application/json' https://testnet.lez.logos.co \
  -d '{"jsonrpc":"2.0","id":1,"method":"getTransactionReceipt","params":["<hash, hex, no 0x>"]}'
```

## Files

`burns.tsv` (the burns as volume handed them over; no wallet files), `transactions.tsv`, `balances.tsv`, `probes.tsv`; `steps/` (the driver's log, each step's log, its kept values); `proofs/` (meta, steps, executor output, journals and seals; inputs as sha256 and size only, never a release input, which holds the burn's note); `reads/` (channel scan, watch log, the Echo's stage and status: no key); `rehearsals/`, `driver/` (this machine's folders written `$W`, `$V`, `$FW`), `tools.sha256`, `scrub.txt`.
