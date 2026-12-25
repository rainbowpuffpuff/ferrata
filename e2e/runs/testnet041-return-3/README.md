# testnet041-return-3: the first way back through the vault on RISC Zero 3.2.0: one burn on LEZ's public testnet, one release on Sepolia

**Status, 2026-12-25: done.** The vault of [`testnet041-bridge-2`](../testnet041-bridge-2/README.md) paid 0.000997 ETH to a fresh address on Sepolia for 0.001 ETH burned privately on LEZ, against one checkpoint under rule (A), with proofs of RISC Zero 3.2.0.

Written by `driver/readme3.py` at 2026-12-25T11:31:53Z from the files of this directory.

| | |
|---|---|
| vault | `0xD29857FbC05f5F928015219C3dD4E2CA1c485d89` (FerrataVaultV040, rule (A), delta 39,660 s, turnSeconds 900 s, nMin 4, tMin 3) |
| verifier | RISC Zero's own deployment of `RiscZeroGroth16Verifier` 3.2.0, behind a stop whose owner was renounced |
| guests | checkpoint_lez040 `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`, release `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`: the first vault's, unchanged |
| LEZ | https://testnet.lez.logos.co (LEZ v0.4.1), channel `04`×32; inscriptions read from our own node (read only) |
| Sepolia | chain id 11155111, through https://ethereum-sepolia-rpc.publicnode.com |
| the burn | 0.001 ETH, private, LEZ transaction `7299cbee42412d71500f11aa998e7b3ccfa7c60f6e223c6f58c8c9043c129bd4`, block 28,899, to `0xBdd386cAf4ce8431eaAb7c45CeAC39682fD24147` |
| T, LAST | T = 28899 (the burn's block or the first after it inscribed by a key of the set), support complete at 28930 |
| the checkpoint | parentState `0x8c8d9bdc002f71150ad75016c4085ca0a12776836b6061e62c676472bedffe5f` (the vault's genesis, LEZ block 28,394) → newState `0x38199ab1aa8b77a81097389eab1db40170daeef85864a688084c330ffa3e1621`; burnRoot `0xf98be5a9a8c35d1d0ae2acc6dc871361a16e60028bec563f89b58bfa9fac271f` over 1 burn |
| Echo | LEZ block Y = 29526; support after it complete at 29564 |

## Every transaction

| network | what | transaction | block | block time (UTC) | gas | status |
|---|---|---|---|---|---|---|
| Sepolia | submit-candidate | `0xdfac5b9f11c6aa085bf88a182672529b8596eee2fb4a67a21142e375f04494e7` | 12,404,566 | 2026-12-24T18:13:24Z | 1,180,409 | 1 (success) |
| Sepolia | record-beacon | `0x95dc7b36b14afd24f5173ba3e1b79824d92900abad88231a932acd88d9c07f41` | 12,407,778 | 2026-12-25T05:44:48Z | 262,068 | 1 (success) |
| Sepolia | finalize | `0x1d633030e0a1a93c87fca90e2c8b44fca2123df20dab974607333e1167e6f44a` | 12,408,406 | 2026-12-25T07:59:12Z | 1,097,366 | 1 (success) |
| Sepolia | release-v32b1 | `0x6de364d59a6822d4ba8cd58bd6fb6a92a9a01e2818a18b889d7b5e9dc33e4279` | 12,408,419 | 2026-12-25T08:01:48Z | 922,494 | 1 (success) |
| LEZ | the Echo (payer-022, nonce `0xf6f790f51781bbb3…`) | `364ed9941af7f19f385e062fb885253f81c129b28fef7d545230129c1f012818` | 29,526 | | | applied |

The four on Sepolia are sent by the relayer `0x727d18759b2F120e228275D00a9690450E896cfD`, to the vault only. None failed.

The recipient's balance, read before and after (`balances.tsv`): 0 → 997,000,000,000,000 wei, so 0.000997 ETH; expected 0.000997 ETH, the burned amount less the checkpoint fee and the relay fee.

## Blocks that LEZ replaced on the way

LEZ first reported the burn in block 28,897, then replaced its newest blocks, as it does before they are final; the burn is in block 28,899. The first candidate, built up to block 28,897, therefore held no burn. The driver stopped there: nothing was proven or sent for it (`proofs/cand-28897-replaced/`). It now asks for each burn's block again before and after it waits (`driver/patch-moved-burns.py`), and was started again for the block the burn is in.

The copy of LEZ's state that signs the `Echo` had the same trouble. It was saved right after block 28,864, and LEZ replaced that block later, so the first try to bring it up to date stopped (`steps/wait-w.log`, 25 December, 04:18Z). With older states beside it, it went back to block 28,851 and followed the chain, but slowly on a busy PC. The driver was then given the up-to-date copy that our light-client updater keeps of the same chain. Nothing was signed or sent from the old copy.

## Proofs: sizes and times (this PC, nice 5)

| proof | input | user cycles | segments (2^20, executor) | STARK on | STARK | p254 | Groth16 wrap (CPU) | seal |
|---|---|---|---|---|---|---|---|---|
| candidate (LEZ 28395–28930) | 36,258,684 B | 166,128,907 | 224 | GPU | 19 min 50 s | 2 s | 38 s | 260 B |
| finalisation (LEZ 28395–29564) | 71,908,714 B | 201,834,290 | 318 | GPU | 1 h 9 min 42 s | 4 s | 1 min 45 s | 260 B |
| release | 1,340 B | 77,736 | 1 | GPU | 2 s | 1 s | 26 s | 260 B |

Prover: RISC Zero 3.2.0 (`driver/prove.sh`, `tools.sha256`). "GPU": the STARK and `identity_p254` steps ran on this PC's graphics card with r0vm 3.2.0 built with CUDA from crates.io; each GPU receipt was verified against its image id and the expected journal on the CPU before it was used. Each guest's journal equals the native rule's output over the same input (`journal_equals_native` in `proofs/*/exec.out`), which anyone can re-run without the proof system.

## Refusals checked on the public vault

Each is an eth_call with the expected answer (`probes.tsv` in order; `steps/probes-raw.log` has the raw answers).

| what | expected | got | verdict |
|---|---|---|---|
| candidate: its burn root replaced, the real seal | VerificationFailed | VerificationFailed | PASS |
| candidate: another prover named, the real seal | VerificationFailed | VerificationFailed | PASS |
| candidate: an Echo nonce in a candidate | EchoNonceNotZero | EchoNonceNotZero | PASS |
| candidate: the real call | accepted | accepted | PASS |
| submit-candidate (eth_call first) | accepted | accepted | PASS |
| candidate: the same candidate again | CandidateAlreadySubmitted | CandidateAlreadySubmitted | PASS |
| release v32b1 while the candidate waits (its burn root not final) | BurnRootNotAccepted | BurnRootNotAccepted | PASS |
| record-beacon (eth_call first) | accepted | accepted | PASS |
| finalize: the candidate's own beacon (recorded at S, before S + W) | BeaconTooEarly | BeaconTooEarly | PASS |
| finalize: its burn root replaced, the real seal | CandidateMismatch | CandidateMismatch | PASS |
| finalize: the real call | accepted | accepted | PASS |
| finalize (eth_call first) | accepted | accepted | PASS |
| release v32b1 inside its release delay (after finalize) | ReleaseDelayNotElapsed | ReleaseDelayNotElapsed | PASS |
| release-v32b1 (eth_call first) | accepted | accepted | PASS |
| release v32b1 again (replay) | NullifierAlreadyUsed | NullifierAlreadyUsed | PASS |

## Trust

- **The committee is the zone's 4 founding channel keys, t = 3**, as for the first vault ([ADR 0068](../../../docs/decisions/0068-public-testnet-rule-a-founding-keys-and-derived-wait.md)): a block counts once 3 of them, other than its producer, have inscribed blocks after it. That is below the proposal's six keys for production. In this run's scan of the channel (1,284 operations) the signers are `09f5c8bf…`, `431e4ff1…`, `491422db…`, `6704e6c2…`, `84691d3d…`, with 0 configuration changes. The testnet's own list has had six keys since 22 December ([`testnet041-return-2`](../testnet041-return-2/README.md)); that change lies before this vault's starting block.
- **No key of ours can release anything.** A release needs a proof over the burn root of a finalised checkpoint, and a checkpoint needs two proofs over the zone's blocks, the second echoing a beacon recorded after the wait. The relayer key only pays gas. The watchers and the freeze authority can delay a release, not make one.
- **Only our side is on 3.2.0.** RISC Zero's advisory of 15 December says that versions up to 3.1.0 accept forged proofs. This vault's verifier has the fix; LEZ v0.4.1 still checks private transactions with 3.1.0. A forged private burn that LEZ accepted would be a burn to this vault too, so it is for test tokens only.
- **Every account is ours**, and nothing here has been audited.

## Check it again

From public endpoints, with no key; nothing is sent:

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-2 e2e/runs/testnet041-return-3 --expect-delta 39660
cast call 0xD29857FbC05f5F928015219C3dD4E2CA1c485d89 'finalState()(bytes32)' --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast call 0xD29857FbC05f5F928015219C3dD4E2CA1c485d89 'burnRootStatus(bytes32)(bool,uint256)' 0xf98be5a9a8c35d1d0ae2acc6dc871361a16e60028bec563f89b58bfa9fac271f --rpc-url https://ethereum-sepolia-rpc.publicnode.com
```

## Files

`burns.tsv` (no wallet files), `transactions.tsv`, `balances.tsv`, `probes.tsv`; `steps/` (the driver's log, each step's log and kept values); `proofs/` (meta, steps, executor output, journals and seals; inputs as sha256 and size only); `reads/` (channel scan, watch log, the Echo's stage and status); `driver/` (what differs from [`testnet041-return-2/driver/`](../testnet041-return-2/driver/), this machine's folders written `$W`, `$V`), `tools.sha256`, `scrub.txt`.
