# risc0-3.2.0-1: the public return leg's proofs made again with RISC Zero 3.2.0, and replayed on forks of Sepolia

22 December 2026, on one PC. On 15 December RISC Zero announced that zkVM and Ethereum verifier 3.1.0 and earlier accept
forged receipts (GHSA-2hwm-f3w3-mqh4, GHSA-q269-jqj2-29mg; [security note](../../../docs/security/risc0-advisory-2026-12-15/README.md)).
3.2.0 is the first version without that flaw. This record shows that Ferrata's return leg works with it: the
4 proofs of [testnet041-return-1](../testnet041-return-1/README.md), the public run of 19 and 20 December, were made
again with 3.2.0 from the same inputs and the same guest programs, and its Sepolia transactions were replayed with
RISC Zero's verifier 3.2.0 in place of the vault's 3.1.0.

**Nothing was sent to a public network for this record.** No key was used: the forks impersonate the relayer. No vault on
3.2.0 is deployed; the public vault `0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112` keeps its verifier 3.1.0 and cannot be changed.
LEZ v0.4.1 also checks private transactions with 3.1.0, which only a LEZ release can change.

## The proofs

| proof | segments | cycles | STARK | identity_p254 | Groth16 | seal |
|---|---:|---:|---:|---:|---:|---|
| the candidate checkpoint | 73 | 38,010,880 | 131 s (GPU) | 1 s | 28 s | `0x2f34b7621ed9ee82…` |
| the finalisation | 106 | 55,574,528 | 169 s (GPU) | 1 s | 24 s | `0x2f34b7621d4f09e8…` |
| release B1 | 1 | 131,072 | 54 s (CPU) | 72 s | 71 s | `0x2f34b7622f536b12…` |
| release B2 | 1 | 131,072 | 57 s (CPU) | 106 s | 24 s | `0x2f34b76200bb8672…` |

Same image ids as the public run (`checkpoint_lez040` `0x250c31ce…`, `release` `0xf279af41…`), and the same journals, byte
for byte. Every seal is 260 bytes and carries 3.2.0's selector `0x2f34b762`. The PC ran other proofs at the same time.

RISC Zero's own verifier 3.2.0, `0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3`, accepts every one of them, directly, behind RISC
Zero's stop and through its router, on Sepolia ([sepolia-verifiers.txt](sepolia-verifiers.txt)) and on Ethereum mainnet
(`risc0-3.2-live` below; read-only calls). Its verifier 3.1.0 refuses them.

## The replay

For each transaction: a fork of Sepolia at the block before it, the code behind the vault's stop replaced by the code
RISC Zero deployed for 3.2.0 (held to its code hash), and the transaction sent again at its own time.

| call | Sepolia transaction | block | gas on Sepolia | gas on the fork | its 3.1.0 seal | the 3.2.0 seal | one byte changed |
|---|---|---:|---:|---:|---|---|---|
| `submitCandidate` (the candidate checkpoint) | `0x29d0c607189cc3b11d6af49ad8270e9294dcc034661346445efb00f42bb82253` | 12,370,068 | 1,181,217 | 474,073 | refused, `SelectorMismatch` | accepted, 2 events, the same but for the beacon nonce | refused, `VerificationFailed` |
| `finalize` (the finalisation) | `0xcaf9cc285284c71acfdae603e07aa5511f504480c3254057bea4a74bb5bd60c2` | 12,373,794 | 1,098,174 | 470,314 | refused, `SelectorMismatch` | accepted, 1 event, the same | refused, `VerificationFailed` |
| `release` (release B1) | `0x4cd96857475eae8dfc10fd27c0861f8b089d08f19597b555868696e37a724b16` | 12,373,807 | 923,302 | 463,346 | refused, `SelectorMismatch` | paid out, 2 events, the same | refused, `VerificationFailed` |
| `release` (release B2) | `0xd2dc41db0ddc812f4018bfbcd0b95453b4fe4054accf34fc60563962f44dc4cc` | 12,373,808 | 707,450 | 423,534 | refused, `SelectorMismatch` | paid out, 2 events, the same | refused, `VerificationFailed` |

The events are compared field by field. One value differs: `submitCandidate` also records a random beacon, whose nonce the vault makes
from the block's random value (`prevrandao`), and a fork has its own. Sepolia also logs each ETH transfer from `0xff…fe` (EIP-7708), which the fork does
not; those are left out and counted in [replay.json](replay.json). The gas figures differ because the fork does not price
gas as Sepolia does.

## A new vault on the fixed verifier, on a fork

`deploy/testnet041/deploy-vault.sh` with the present parameters deploys a vault on 3.2.0 in 7 transactions and
13,026,455 gas on a fork of Sepolia ([fork-deployment/](fork-deployment/)): RISC Zero's deployed verifier, held to its code hash, behind a stop
of our own whose owner is renounced (ADR [0070](../../../docs/decisions/0070-risc-zero-3-2-verifier.md)).
`vault/script/check-verifier.sh` accepts it.

## Check it

```sh
python3 scripts/verify.py risc0-3.2-record    # offline, about 20 s: image ids, journals, all seals in pure Python, the replay's fields
python3 scripts/verify.py risc0-3.2-live      # read-only: RISC Zero's verifier 3.2.0 on Ethereum mainnet and Sepolia
```

[tools/](tools/) holds the scripts as they ran, that PC's two folders written `$W` and `$V` and the build container's home `$HOME`
(`tools.sha256`: these copies): `prove-gpu.sh` and `prove32.sh` (the proofs),
`replay32.py` (the replay), `seal_check.py` (the Sepolia calls), `build-gpu-prover-32.sh` (r0vm 3.2.0 with CUDA).
