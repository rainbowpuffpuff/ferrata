# Security note, 22 December 2026: RISC Zero's advisory of 15 December 2026 and Ferrata

Written on 22 December 2026. Every figure below was read on that day; the commands are given.

## What the advisory says

RISC Zero published three critical advisories on 15 December 2026, at 23:06 UTC:

- [GHSA-2hwm-f3w3-mqh4](https://github.com/risc0/risc0/security/advisories/GHSA-2hwm-f3w3-mqh4), risc0: "Forged
  receipts in RISC Zero zkVM 3.1.0 and earlier through three under-constrained circuits".
- [GHSA-q269-jqj2-29mg](https://github.com/risc0/risc0-ethereum/security/advisories/GHSA-q269-jqj2-29mg),
  risc0-ethereum: "RiscZeroGroth16Verifier 3.1.0 and earlier accept forged receipts".
- [GHSA-ch2h-hq7p-7w22](https://github.com/risc0/zirgen/security/advisories/GHSA-ch2h-hq7p-7w22), zirgen, the source
  of the circuits.

Three defects are fixed together. Each one alone is enough:

1. The rv32im circuit does not tie a paging index to its mode, so a word can be paged out twice.
2. The recursion circuit does not constrain where three operations (`INV`, `IS_ZERO`, `READ_IOP_BODY`) write their
   result.
3. The Groth16 wrapper circuit does not range-check the field elements it reads from the STARK proof.

With any of them, a prover can make a receipt that verifies for a false statement: any image id, journal and exit
code. This holds for every kind of receipt (composite, succinct and Groth16). It also holds for every verifier built
for those circuits, the on-chain `RiscZeroGroth16Verifier` included.

Affected: risc0-zkvm before 3.2.0, risc0-circuit-rv32im and risc0-circuit-recursion before 4.2.0, risc0-groth16
before 3.0.7, and `RiscZeroGroth16Verifier` before 3.2.0. The fix is risc0-zkvm 3.2.0. It comes with new circuits, a
new Groth16 trusted setup (2026-12-01.1) and a new verifier, 3.2.0, with selector `0x2f34b762`. Receipts made by
earlier versions do not verify under 3.2.0. RISC Zero keeps its own deployments of verifier 3.1.0 (`0xe71e6620`)
routed for a grace period and will then stop them. Its words: "Until then it accepts receipts forged through these
defects." There is no workaround.

Read with `curl -s https://api.github.com/repos/risc0/risc0/security-advisories/GHSA-2hwm-f3w3-mqh4` and
`curl -s https://api.github.com/repos/risc0/risc0-ethereum/security-advisories/GHSA-q269-jqj2-29mg`.

## What of ours is affected

**The vault of the public LEZ testnet run**,
[`0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112`](https://sepolia.etherscan.io/address/0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112)
on Sepolia. It checks every checkpoint and release proof with our own deployment of `RiscZeroGroth16Verifier` 3.1.0,
`0x119e2a7f…BaFa3`, behind an emergency stop, `0xb92327A7…528A`. The stop's owner was renounced when it was
deployed (`e2e/runs/testnet041-bridge-1/params/deploy-summary.json`, step `renounceStopOwner`). So RISC Zero's stop
of its own 3.1.0 deployments does not reach this vault. Its image ids, verifier and configuration are immutable. Its
freeze authority can freeze releases and checkpoints for a time; every freeze was shown and lifted on 21 December
2026 ([testnet041-freezes-1](../../../e2e/runs/testnet041-freezes-1/README.md)).

**The vault of our rc3 network**,
[`0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787`](https://sepolia.etherscan.io/address/0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787),
deployed on 23 November 2026 on verifier 3.1.0 ([EVIDENCE](../../EVIDENCE.md) row 232).

**LEZ's check of private transactions.** LEZ v0.4.1 locks risc0-zkvm 3.1.0, risc0-groth16 3.0.6 and
risc0-circuit-recursion 4.1.0 (its `Cargo.lock` at tag v0.4.1, commit `34782113`). No LEZ release has risc0-zkvm 3.2.0:
the newest is v0.4.1, of 30 November 2026 (LEZ's releases, read from GitHub's API on 22 December 2026). If LEZ
accepted a forged receipt of a private transaction, a forger could do what
[lez-receipt-unsound.md](../lez-receipt-unsound.md) §1 lists: mint wrapped tokens without a deposit, write burn notes
and deposit roots, write the light client's records, and send the bridge configuration's role messages (freezes,
caps, `Sunset`). Whether LEZ accepts a receipt forged through these defects has not been tested: we built none, and it
is for Logos to confirm. Our rc3 network runs LEZ v0.4.0-rc3, on risc0-zkvm 3.0.5, which was already in the range of
the advisories of 11 November 2026 ([note of 21 November](../risc0-groth16-advisory-2026-11-21/README.md)).

**The seals recorded so far.** Every 3.1.0 Groth16 seal in this tree carries the selector `0xe71e6620`
([EVIDENCE](../../EVIDENCE.md) row 273 counts them). The four of the public run are among them: the checkpoint
candidate, the finalisation and the two releases ([testnet041-return-1](../../../e2e/runs/testnet041-return-1/README.md)).
Each was made by our prover from its recorded inputs. But a verifier of 3.1.0, on chain or off, would accept a forged
seal too. So its acceptance now shows only that the seal is well-formed for the 3.1.0 circuits. The `seals` check of
`scripts/verify-testnet041.py`, and `seals-v3.1` of `scripts/verify.py`, are checks of form from now on.

## What is not affected

**The light client's public updates use no RISC Zero proof.** Each update is a public LEZ transaction. The
attestation program's own code checks the sync committee's signatures, and the sequencer executes it; no receipt is
made or verified. One limit holds, as the note of 21 November says in its correction of 23 November: LEZ applies a
private transaction's calls to public actors on the strength of its proof alone. So a forged private receipt that LEZ
accepted could still write an instance's records ([trust.md](../../trust.md) §5). The records are as sound as LEZ's
check of private transactions.

**A deposit on Sepolia** carries no proof. **The probes and the freezes** of the public run sent no proof.

## What an attacker could take today

Test tokens only. Nothing of ours is on a main network.

- **From the public run's vault:** 0.01704 Sepolia ETH and 1,002.5 TUSD, our 6-decimal test token
  (`0xd2aa6232a1c5ff2ef7543785f0f363257e11e02f`). Read at Sepolia block 12,389,381 (22 December 2026, 11:26 UTC) with
  `eth_getBalance` and `balanceOf` at `https://ethereum-sepolia-rpc.publicnode.com`. A forged release seal would not
  need a new checkpoint: the vault already holds a finalised checkpoint's burn root.
- **From our rc3 network's vault:** 0.001004 Sepolia ETH, and no TUSD (the same read).
- **On LEZ:** wrapped test tokens minted without a deposit. They are worth nothing unless a release on Sepolia pays
  them out, which is the case above.

## What we do next

- The Ethereum side moves to RISC Zero 3.2.0. The tools are done: risc0-zkvm 3.2.0 provers, and new vaults on RISC Zero's
  own deployed verifier 3.2.0 ([ADR 0070](../../decisions/0070-risc-zero-3-2-verifier.md)). The public run's four proofs, made
  again with 3.2.0, pass that verifier on Ethereum mainnet and Sepolia ([record](../../../e2e/runs/risc0-3.2.0-1/README.md)).
  A second vault, on that verifier, is on Sepolia since 24 December 2026
  ([record](../../../e2e/runs/testnet041-bridge-2/README.md)) and paid its first release on 25 December
  ([record](../../../e2e/runs/testnet041-return-3/README.md)). The two 3.1.0 vaults cannot change their verifier.
- The LEZ side waits for a LEZ release on risc0-zkvm 3.2.0. None exists yet (24 December 2026); a draft pull request there,
  [#1240](https://github.com/logos-blockchain/logos-execution-zone/pull/1240) of 22 December, moves LEZ to it. The change is small: we moved LEZ v0.4.1 to
  it with two version numbers and the lock file. On a local network it refuses a private transaction proven with 3.1.0
  and accepts one proven with 3.2.0 ([record and patch](../../../e2e/runs/zone-v041-standalone-risc0-3.2.0/README.md)). A live
  network also has to decide what its nodes do with old blocks: a node on 3.2.0 stops at the first 3.1.0 private
  transaction it replays.
- Both sides together: the bridge's whole round trip passes on a local network with LEZ, the provers and the vault's verifier
  on 3.2.0, and with the same guest programs ([record](../../../e2e/runs/zone-bridge-v041-risc0-32/README.md)).
- Not done when this note was written: a freeze of the two 3.1.0 vaults' releases and checkpoints until then.
- The status page names this advisory in every row that rests on a proof's soundness
  ([requirements-status.md](../../requirements-status.md): RFP-022 R.8, Sec.2, Sec.3, Sec.6 and Sec.9 among them).
