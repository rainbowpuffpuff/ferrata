# testnet041-return-2: one checkpoint over 18 burns, then 18 releases, under rule (A) on LEZ's public testnet (v0.4.1) and Sepolia

Written by `driver/readme.py` at 2026-12-22T18:26:58Z from the files of this directory. Agent return2 (wave 6).

## Summary

- **What.** The lane volume burned 18 notes on LEZ's public testnet (9 of ETH, 9 of the test ERC-20 TUSD; 17 private, 1 public), each to its own fresh Sepolia address. This run is to release all 18 under rule (A) with **one** checkpoint: a candidate proof, the wait W, a beacon, the Echo on LEZ, the finalisation proof, then one release per burn. 0 of 18 releases are done; 0 vault transactions sent so far.
- **Whose accounts.** Every account in this record is the owner's test account: the relayer `0x727d18759b2F120e228275D00a9690450E896cfD`, payer-022 (the Echo), the two LEZ wallets that burned (run022's user U and recipient R), and the 18 Sepolia recipients (`keys/volume-burn/burn-NN`). No outside user took part.
- **Sends (approved; what was sent is in `transactions.tsv`).** Sepolia: from the relayer only, to the vault only (`FERRATA_SEPOLIA_SEND=yes`): submitCandidate, recordBeacon, finalize and 18 releases. LEZ: the Echo, once, from payer-022 (`FERRATA_TESTNET_SEND=yes`). The owner approved these on 22 Dec ("18 more round trips between Sepolia and the LEZ testnet from our test accounts, some with the test ERC-20"). Nothing went to mainnet; no freeze, admin or role transaction.
- **The parent.** The vault's finalState before this run was the state at LEZ 22448 (`e2e/runs/testnet041-return-1/`). The guest takes that state whole; this checkpoint's blocks start at 22449. The driver rebuilt it from the vault's genesis tip T0 = 21865 by the rule's own extension and checked its digest against finalState before anything else (`ferrata_rule_a parent`, `steps/preflight.log`).
- **How.** One unattended driver (`driver/driver.sh driver/public.conf`, tmux `t041-return2-driver`), started by a poller when volume's handoff appeared. It keeps a file per finished step and restarts from the last one. Every vault transaction was first made as an eth_call that had to be accepted; every expected refusal was checked the same way (`probes.tsv`). Anything else stops it. **This README is a snapshot while it runs: 5 steps done (`steps/steps-done.tsv`); the driver's last step rewrites it.**

| | |
|---|---|
| LEZ | https://testnet.lez.logos.co (LEZ v0.4.1), channel `04`×32; inscriptions read from our own node (read only) |
| Sepolia | chain id 11155111, through https://ethereum-sepolia-rpc.publicnode.com (the CLI's log reads through rpc.sepolia.ethpandaops.io and eth-sepolia.api.onfinality.io) |
| vault | `0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112` (FerrataVaultV040, mode A, delta 39,660 s, turnSeconds 900 s, nMin 4, tMin 3), run022's |
| guests | checkpoint_lez040 `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`, release `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`; r0vm 3.1.0; Groth16 by RISC Zero's pinned prover image |
| T, LAST | T = 26636 (the last burn's block or the first after it inscribed by a key of the set), support complete at 26664 |
| the checkpoint | parentState `0x1455d4a5abde1384ea4d402d7a4a261be47753f5811e9b9419eb4fd9dfcdd5d7` → newState `0x32988906d5fa23c0ce4a7173945325e2fdc08d8bb88e7c64f4dc007d9a9fb0e2`; burnRoot `0xe00bcfa8b15461846b80ef78ba44ce008c6b6e3e933ab4789330f8d1998d0219` over 20 burns (2 before) |

## Trust

- **The committee is the zone's 4 founding channel keys, with threshold t = 3.** A tip T counts only once 3 keys of the set, other than T's producer, have inscribed LEZ blocks after it (after Y, the Echo's block, for the finalisation). With 4 keys, every key but the producer must sign. **That is below the proposal's six keys for production.** It is a testnet with four founding operators.
- **It uses the channel's creation configuration, not the live one.** When the vault was deployed (18 Dec) the live configuration had 5 keys (t = 4) and its fifth key posted nothing, so the owner chose the creation set (ADR 0068; run022). In this run's scan of the channel (5,038 ops from slot 6,045,000) the only signers are `09f5c8bf…`, `491422db…`, `6704e6c2…`, `84691d3d…`, and there is 1 configuration op. The vault's lezConfigId pins the creation set; the builder refuses a span with a configuration change it is not told of, and the driver watched for one during the wait (`reads/watch.log`).
- **A configuration change inside the span, seen and not applied.** At L1 slot 6,398,272 (22 Dec, about 15:48Z; tx `a3c816f5…`) the testnet's operators set 6 keys: the four founding keys and besides them `431e4ff1…` and `64314349…` (the first in the live configuration since 18 Dec, the second new); the posting timeframe (900 s) unchanged. ADR 0068 says a span with a configuration change is refused. **The owner's decision is pending (NEEDS-OWNER): nothing was sent before it.** If it is yes: the builder names it (`--config-seen`), checks that it keeps every founding key and the posting timeframe, and records it in the inputs' metadata as not applied (`configSeen`). The guest's input carries no configuration change, so the rule's committee stays the four founding keys. Under rule (A) with the channel's new 6-key set a tip would need 4 keys besides its producer; this run's tips have 3, all founding keys. The keys besides the founding ones inscribed 0 times in this run's scan. Any other configuration op stops the driver.
- **No key of ours can release anything.** A release needs a seal of the release guest over a burn root of a finalised checkpoint. A checkpoint is finalised only by two proofs over the zone's blocks under those channel keys: the candidate, then the finalisation, which echoes a beacon recorded at least W after the candidate. The vault's image ids, verifier, lezConfigId and genesis are immutable. The relayer key only pays gas, and is named as the checkpoint-fee recipient. The watchers and the freeze authority can cancel or pause, which delays a release; they cannot make one. None of the four channel keys is ours.
- **But RISC Zero 3.1.0 accepts forged receipts.** RISC Zero's advisory of 15 December 2026 (GHSA-2hwm-f3w3-mqh4) says that in RISC Zero 3.1.0 and earlier a prover can forge receipts of every kind. This vault verifies with RISC Zero's 3.1.0 verifier, so it would also accept a forged checkpoint or release seal. Until the Ethereum side moves to 3.2.0, the vault's escrow is protected by nobody forging, not by the proofs. The proofs of this record were made from the zone's public blocks by the guests, and each guest's journal equals the native rule's output over the same input (`journal_equals_native` in `proofs/*/exec.out`), which anyone can re-run without the proof system.

## The 18 releases

Amounts in the token's units; the recipient's balance read before and after its release, in its own token (`balances.tsv`, base units). Expected: the denomination less the burn fee, the checkpoint fee and the relay fee.

| # | burn | kind | amount | LEZ burn (block) | Sepolia recipient | release transaction (block) | gas | received | expected |
|---|---|---|---|---|---|---|---|---|---|
| 1 | R-p09 | public | 0.001 ETH | `37685cf31b6d1077…` (26,419) | `0x2158dFdF841B4FFfb90Cc55B54b3796ad70A39b8` | pending |  |  |  |
| 2 | U-b01 | private | 0.001 ETH | `b74934cae5c55288…` (26,426) | `0x3C404f6B869BCdFD7AfBd8a472D9BaC6F10bDB09` | pending |  |  |  |
| 3 | U-b02 | private | 0.001 ETH | `c06df9d24b0239f7…` (26,442) | `0xEF9727D19DA63d0Da409A90c907cC630b18D336d` | pending |  |  |  |
| 4 | U-b03 | private | 0.001 ETH | `feb905594bea1269…` (26,461) | `0xEDd90960aCd0527a2c43ce46EaB21A5F2F26424d` | pending |  |  |  |
| 5 | U-b04 | private | 0.001 ETH | `6f91424177f327fa…` (26,470) | `0x207481Fbf099EA0aF06043e3Ef0ffBfA49935655` | pending |  |  |  |
| 6 | U-b05 | private | 0.001 ETH | `4a52d92ed308d125…` (26,475) | `0xB939375A586209441Bc540752cD5052d043C4219` | pending |  |  |  |
| 7 | U-b06 | private | 0.001 ETH | `19b73f2982b419cd…` (26,483) | `0x30EbA2FCb0490E4c747a4Bba1e0230f11dfaCBe6` | pending |  |  |  |
| 8 | U-b08 | private | 100 TUSD | `13bf5a574fc0bb1f…` (26,488) | `0x4cCE4027aec5AbeDf4f0236A3d0781aAe4699687` | pending |  |  |  |
| 9 | U-b13 | private | 0.001 ETH | `7f4206e294103289…` (26,496) | `0x2CF047Ee5A07b67b3AFAe1E7e9EdB28bE1440b7f` | pending |  |  |  |
| 10 | U-b10 | private | 100 TUSD | `7af5d757bcf776e2…` (26,560) | `0x29704871237acDa1C4965b6a4e546fc00D3968e8` | pending |  |  |  |
| 11 | R-b14 | private | 100 TUSD | `0586f17ed2908991…` (26,563) | `0x104f89395A9ED7aF52139b18025B11315B49ABd9` | pending |  |  |  |
| 12 | U-b11 | private | 100 TUSD | `c2090c1f58ba4845…` (26,574) | `0x1208972fc6a9018e2B82FBB0698fb9C011Dd3947` | pending |  |  |  |
| 13 | R-b15 | private | 100 TUSD | `87aaa858cf91b096…` (26,576) | `0x78f408555595B01CBDd9fa1fa7F58DaF1C700bdF` | pending |  |  |  |
| 14 | U-b12 | private | 100 TUSD | `e4c89f31dcde15c8…` (26,593) | `0x4ef4E16a352594113cd67b869dBb6Aa02b2ce952` | pending |  |  |  |
| 15 | R-b16 | private | 100 TUSD | `ba2f656fc71b54b9…` (26,596) | `0xED103F014CE7177246549dA2110Dea5684A3641b` | pending |  |  |  |
| 16 | U-b07 | private | 100 TUSD | `edcd4a6e7303e7a6…` (26,614) | `0xB1f72e8a3caf581eFfa82Ce9651C7F7e7118a91E` | pending |  |  |  |
| 17 | R-b17 | private | 100 TUSD | `2fba36faf0cbdb30…` (26,621) | `0x0565029A752577546f7b657b42Bc9664F61bBB53` | pending |  |  |  |
| 18 | U-b18 | private | 0.001 ETH | `e43668b9ec3e15b8…` (26,636) | `0xbDaAf13940949906d6a78c61ae68a76379dA7Ce5` | pending |  |  |  |

The other vault transactions:

| what | transaction | block | block time (UTC) | gas | status |
|---|---|---|---|---|---|
| submit-candidate | pending | | | | |
| record-beacon | pending | | | | |
| finalize | pending | | | | |
| the Echo on LEZ (payer-022) | pending | | | | |

Failed transactions on the public networks: none: no vault transaction sent yet.

## Proofs: sizes and times (this PC, nice 5)

| proof | input | user cycles | segments (2^20, executor) | STARK on | STARK | p254 | Groth16 wrap (CPU) | seal |
|---|---|---|---|---|---|---|---|---|
| candidate (LEZ 22449–26664) | 22,184,199 B | 113,787,446 | 149 | GPU | 8 min 41 s | 2 s | 45 s | 260 B |
| finalisation | pending | | | | | | | |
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

## Rehearsed first

- **End to end on the stand-in zone** (`rehearsals/standin1/`): `ferrata_rule_a standin` blocks inscribed by 4 test keys (t = 3), a parent with 2 burns, then 18 synthetic burns (9 ETH, 9 of a stand-in ERC-20; two denominations each), against a stand-in FerrataVaultV040 (mode A, delta 39,660 s) on my anvil fork of Sepolia, with real proofs (4 threads) and anvil's clock moved over the waits: 21 transactions, all status 1; 66 probes PASS, 0 not.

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
