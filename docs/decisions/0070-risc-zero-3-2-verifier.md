# ADR 0070: New vaults verify with RISC Zero's own deployed verifier 3.2.0; the Ethereum side proves with zkVM 3.2.0

- **Date:** 22 December 2026
- **Status:** accepted; built, rehearsed on local forks of Sepolia, and run as a whole round trip on a local network; the first vault on it deployed on Sepolia on 24 December 2026, its first release paid on 25 December
- **Requirements:** RFP-022 R.8, Sec.2, Sec.8, Sec.9

## Context

On 15 December 2026 RISC Zero published GHSA-2hwm-f3w3-mqh4 (risc0-zkvm) and GHSA-q269-jqj2-29mg (the Ethereum
verifiers): three under-constrained circuits, each enough on its own to make a receipt for a false statement. Every
zkVM and every `RiscZeroGroth16Verifier` up to 3.1.0 is affected; 3.2.0 (selector `0x2f34b762`) is the first that is
not. It is the second such advisory in five weeks (ADR 0037 answered the first by moving to 3.1.0).

Ferrata's vaults of 23 November and 18 December pin their own copy of verifier 3.1.0 behind a stop without an owner
(ADR 0038), so nobody can move them to 3.2.0: whoever forges a receipt can take what they hold, within their caps.
They hold test ETH and test tokens only. LEZ v0.4.1 checks private transactions with zkVM 3.1.0 as well; that half is
for LEZ to change.

The guests are not affected as programs. A receipt's soundness comes from the version that proves and the version that
verifies, and an image id depends on neither.

## Options considered

1. Stay on 3.1.0 and rely on caps, the freeze and a watcher. *Reconstructed for contrast*. It costs nothing, but every
   checkpoint and release would rest on a proof system known to accept forgeries.
2. Point new vaults at RISC Zero's verifier router, which adds and stops versions by itself.
   *Reconstructed for contrast*. The next fix would arrive without a new vault, but RISC Zero could then halt or
   replace the verifier of an immutable vault, which ADR 0038 refused for the stop; and the router still accepted
   3.1.0's receipts on 22 December 2026.
3. Deploy our own copy of verifier 3.2.0, as ADR 0038 did for 3.1.0. *Reconstructed for contrast*. It needs a second
   pinned copy of RISC Zero's contracts in the build and one more deployment transaction, for code that is the same
   byte for byte.
4. Use the verifier 3.2.0 that RISC Zero deployed, held to its code hash, behind our own stop without an owner. Keep the
   guests, and so their image ids, on the crates they were built from; move only the hosts that prove.

## Decision

The fourth. `vault/script/DeployVault.s.sol` puts a new vault behind
`0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3`, refuses any other code than the pinned hash there, and no longer deploys
3.1.0 on a public chain unless `FERRATA_VERIFIER=3.1.0` asks for it, which the owner's deploy tool never sends. The
hosts in `bridge/`, `checkpoint/` and `gpu-prover/` lock risc0-zkvm 3.2.0; the guests' workspaces stay on 3.1.0.

## Rationale and trade-offs

The contract at that address has no owner and no setter, so using RISC Zero's copy gives RISC Zero no control over the
vault: their emergency stop is a separate contract in front of it, and ours stays the one the vault calls. Its code is
the same on mainnet and Sepolia and equals a build of the v3.2.0 sources, and the constants our offline checker uses
for 3.2.0 give the same selector when derived from the verifying key.

Keeping the guests means no new image id and no new review of what they compute. The four proofs of the public
run of 19 and 20 December (candidate, finalisation, both releases) were made again under 3.2.0 from the same inputs and
programs, and their transactions replayed on forks of Sepolia at the block before each: with verifier 3.2.0 in place the
new proofs pass with the same events, and the 3.1.0 proofs are refused. RISC Zero's deployed verifier 3.2.0 accepts
all four on Ethereum mainnet and Sepolia (`e2e/runs/risc0-3.2.0-1`, EVIDENCE row 340). With LEZ v0.4.1 moved to 3.2.0
as well, by a patch of ours, the bridge's whole round trip passes on a local network of four sequencers
(`e2e/runs/zone-bridge-v041-risc0-32`, EVIDENCE row 351). The first public vault on 3.2.0 took a deposit to LEZ's public
testnet and released it again (`e2e/runs/testnet041-bridge-2`, `e2e/runs/testnet041-return-3`, EVIDENCE rows 366 and 367).

The costs: every seal made with 3.1.0 is worthless to a new vault, so a burn is proven again if its vault changes. A new
vault means a new address, a new LEZ configuration and a new deposit list; the old vault's holders leave through the old
one. While LEZ stays on 3.1.0 the command-line tool and the Logos module, which link LEZ's wallet, cannot make a release
seal for a 3.2.0 vault themselves and need the separate prover again (ADR 0037's cost). And two advisories in five weeks
make a third plausible: the caps, the freeze and the watcher of ADR 0038 remain what bounds the loss.

## Sources

- e2e/runs/risc0-3.2.0-1 (the four proofs, the replay, a new vault on a fork); scripts/verifylib/checks_risc0_320.py
- docs/design/risc0-3.1-migration.md §4 (decision D1, which this record keeps for the stop)
- vault/script/DeployVault.s.sol (`_risc0Verifier`, `_checkVerifier`); vault/script/check-verifier.sh and
  vault/script/params/verifier-32.json (the pinned code hash)
- vault/test/Verifier32.t.sol (the deployed code against both releases' seals, new and old) and
  vault/test/DeployVaultChecks.t.sol (the default verifier per chain, impostors refused)
- scripts/verifylib/groth16.py and scripts/verifylib/checks_sec.py (3.2.0's constants, its selector derived, the
  lockfiles held to the split)
