# testnet041-bridge-2: a second vault on Sepolia, on RISC Zero's verifier 3.2.0, for the bridge on LEZ's public testnet

**Status, 24 December 2026: the vault is deployed and holds its first deposit. Its first round trip with the LEZ testnet is
running; this record grows with it.**

RISC Zero's advisory of 15 December 2026 says that versions up to 3.1.0 accept forged proofs
([our note](../../../docs/security/risc0-advisory-2026-12-15/README.md)). A vault cannot change its verifier, so the vault of
18 December stays on 3.1.0 and this one takes over its part ([ADR 0070](../../../docs/decisions/0070-risc-zero-3-2-verifier.md)).

| | |
|---|---|
| vault | [`0xD29857FbC05f5F928015219C3dD4E2CA1c485d89`](https://sepolia.etherscan.io/address/0xD29857FbC05f5F928015219C3dD4E2CA1c485d89) (FerrataVaultV040, rule (A), `deltaFloor` 39,660 s), deployed at Sepolia block 12,403,497 |
| verifier | RISC Zero's own deployment of `RiscZeroGroth16Verifier` 3.2.0, `0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3` (selector `0x2f34b762`, held to its code hash), behind an emergency stop of our own, `0xaF471078b0F9A3739d1ce6d96931aDD4Ac351994`, whose owner was renounced |
| programs | the first vault's: `checkpoint_lez040` `0x250c31ce…f34f`, release `0xf279af41…a6fd` ([image ids](../../../docs/image-ids.md)) |
| on LEZ | the same bridge program `4673TYrrsTfpSNBc7itUgcQoNR6eobosAh2tRraEecpg` and light-client instance `5a4db249…3aff79`, under this vault's own `lezConfigId` `0x0dd80303…248f` |
| starting state | LEZ block 28,394, the newest one marked Finalized at 14:25:15Z (`reads/t0.json`), with the zone's 4 founding channel keys and t = 3, as the first vault ([ADR 0068](../../../docs/decisions/0068-public-testnet-rule-a-founding-keys-and-derived-wait.md)) |
| test token | a new TUSD (6 decimals), `0x1Be1Ad1B7bE79abbBDA143307295F36B87376C55` |

## What ran

1. The whole deployment rehearsed on a local fork of Sepolia: 7 transactions, the same addresses (`params/fork-summary.json`).
2. The same 7 transactions on Sepolia, 14:26:00Z to 14:28:00Z, blocks 12,403,494 to 12,403,504, 86,709,573 gas
   (`params/deploy-summary.json`, `transactions.tsv`). RISC Zero's verifier was there already, so it is one transaction fewer
   than the first vault's.
3. The verifier read back from Sepolia by [`check-verifier.sh`](../../../vault/script/check-verifier.sh)
   (`reads/check-verifier.txt`).
4. A deposit of 0.001 ETH from our test depositor (block 12,403,506, leaf 0).

Next: the deposit imported and claimed on LEZ, a private burn, one rule (A) checkpoint and the release on Sepolia, with proofs of
RISC Zero 3.2.0.

## Limits

- **Only our side has moved.** LEZ v0.4.1 checks private transactions with RISC Zero 3.1.0 until Logos releases a LEZ on 3.2.0.
  A forged private transaction that LEZ accepted could still end in a release here, so this vault too is for test tokens only.
- **Every account is ours:** the deployer, the depositor, the watchers and the freeze authority. Not audited.
- A later LEZ release that changes LEZ's own programs may need another checkpoint program, and so another vault.

## Check it again

From public endpoints, with no key; nothing is sent:

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-2 --expect-delta 39660 --only vault,deposits
bash vault/script/check-verifier.sh 0xD29857FbC05f5F928015219C3dD4E2CA1c485d89 https://rpc.sepolia.ethpandaops.io
```

On 24 December 2026 at 15:14Z both checks of the first command passed, and the second printed `ok`.
