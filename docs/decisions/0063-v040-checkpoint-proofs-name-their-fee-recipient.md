# ADR 0063: LEZ v0.4.0's checkpoint proofs name their fee recipient; a vault of their own pays it; rc3 unchanged

- **Date:** 29 November 2026
- **Status:** accepted; built; a real proof over the v0.4.0 round trip's checkpoint, verified by RISC Zero's verifier
  3.1.0 in the new vault; not deployed; F-1 stays open on rc3
- **Requirements:** RFP-022 F.7, F.13 (the checkpoint fee); internal review 2026-11-27 F-1 and F-2

## Context

Internal review F-1 ([`docs/security/internal-review-2026-11-27.md`](../security/internal-review-2026-11-27.md)):
`FerrataVault.submitCandidate` credits a candidate's checkpoint fee to its sender, and the 17-word checkpoint journal
names no recipient. After `cancelCandidate`, `revokeFrom` or a candidate gone stale, the seal is public in the earlier
transaction, so anyone can submit the same candidate again and take the checkpoint fee of every release against its
burn root; a watcher can cancel and resubmit in one bundle. Only checkpoint fees move (each at most 1% of a release).

The deployed test network runs LEZ v0.4.0-rc3 with FerrataVault (v5) and the release candidates' checkpoint programs;
LEZ v0.4.0 is a new deployment (new programs, a new vault, `deploy/testnet/V040-REDEPLOY.md`), not yet made. A second
reviewer's prototype (on `9eb6eb95`) put a 20-byte prover at the end of every checkpoint input, as word 17 of every
checkpoint journal, and as a 14th field of `FerrataVault.Checkpoint`. That changes every checkpoint program's image id,
the release candidates' included, and the vault's interface for every deployment, and leaves every recorded rc3 proof
unable to verify against the vault in this tree.

## Options considered

1. A vault-only stopgap: a write-once `firstProver[digest]` set at the first verified submission. *Recorded:* the
   internal review. FerrataVault is 9 bytes under EIP-170, and the first submission itself can still be copied from the
   mempool.
2. The proof names the sender: the vault hashes `msg.sender` as word 17. No new argument, but only the prover's own
   account can ever submit: no relayer, no router, nobody else after a cancellation.
3. The prototype: word 17 in every build and in `FerrataVault.Checkpoint`. Every image id changes, the rc3 vault's
   interface changes, the rc3 fixtures stop verifying.
4. Word 17 in LEZ v0.4.0's checkpoint programs only, and a vault contract for them that takes the prover as an argument
   of the submission, verifies it as part of the journal and stores it.

## Decision

The fourth.

- **Programs.** `checkpoint_lez040` (rule (A)) and `checkpoint_b_lez040` (rule (B)) read their input as the rule's input
  followed by `prover(20)` and commit the rule's 17 words followed by `prover` (12 zero bytes, the 20 bytes): 576 bytes.
  A zero or missing prover is refused. The encoding is `checkpoint_core::lez_0_4_0::prover`, compiled only with the
  `lez-0-4-0` feature and declared at the end of `lez_0_4_0/mod.rs`, so no line of a file the release candidates' guests
  or the v0.4.0 segment guest compile moves. New image ids: `checkpoint_lez040` `0x250c31ce…f34f`, `checkpoint_b_lez040`
  `0x839ee9f3…c61b`; `segment_lez040` keeps `0xaced869a…557d`
  ([`docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/`](../port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/),
  rebuilt at a second and a third path with the same ids and binaries). The pre-F-1 v0.4.0 programs (`0x04a6ba29…6e7f`,
  `0xfb78cb93…8b53`) and their record stay as history; no vault is to pin them, and `vault/script/deploy_core.py`
  refuses them.
- **Vault.** [`vault/src/FerrataVaultV040.sol`](../../vault/src/FerrataVaultV040.sol) is FerrataVault (v5) with one
  new function and five overrides. The new `submitCandidate(Checkpoint c, address prover, bytes seal)` verifies the seal
  over the 18 words and stores `prover` (nonzero) in the candidate (otherwise FerrataVault's submission, copied, so that
  FerrataVault's bytecode does not change). The overrides: the inherited two-argument `submitCandidate` reverts
  (`ProverRequired`); `_checkpointDigest` hashes a re-presented checkpoint with the stored prover, so
  `finalizeAttested(c)` and rule (A)'s `finalize` take the same 13-field `Checkpoint` as before (under rule (A) the
  second proof must name the same prover); `cancelCandidate` deletes the candidate but keeps its prover and epoch, and
  while the epoch is the same only that prover can submit the same checkpoint again (so a watcher that also proves
  cannot cancel an honest candidate and replace it with its own proof); the two checkpoint events are emitted from
  `FerrataRegistry`, which also computes the 18-word digest and does the cancellation (four functions only this vault
  calls), for EIP-170: 24,539 bytes, 37 under the limit. The prover is public input, not a signature: whoever
  holds the witness can prove the same checkpoint for itself, but nobody can move an existing seal to another recipient,
  and a live candidate cannot be replaced by the same checkpoint naming another prover. Submission stays
  permissionless: the sender pays the gas only, so a relayer or a router (F-2) is never the payee.
- **rc3 unchanged.** FerrataVault gains five `virtual` keywords; its runtime bytecode is unchanged apart from the
  metadata hash (24,567 bytes). `FerrataRegistry` grows by the four functions above (16,451 bytes), so a fresh rc3
  deployment would link a library whose dispatcher differs: the gas of calls through it moves by tens of gas (a review
  measured `depositETH` -44, `refundETH` +80), its behaviour does not. The release candidates' programs, their ids and fixtures, and the deployed vault are
  untouched: F-1 stays open on rc3, documented in `docs/trust.md`.
- **Tools.** `DeployVault.s.sol` deploys `FerrataVaultV040` when `FERRATA_VAULT_CONTRACT` names it, and `deploy_core.py`
  sets it exactly for the post-F-1 `checkpoint_b_lez040`; the v0.4.0 template pins the post-F-1 pair. The relayer
  submits an 18-word job with its prover; `realblocks-crown`'s v0.4.0 build takes `--prover`; the testnet host's
  checkpoint job passes `FERRATA_CHECKPOINT_PROVER` on v0.4.0.

## Consequences

- A v0.4.0 deployment chooses its checkpoint-fee recipient per proof (`--prover`, `FERRATA_CHECKPOINT_PROVER`), not as
  a vault setting. A recipient that is a contract must be able to call `claimOwed`.
- Inputs and jobs of the pre-F-1 v0.4.0 programs cannot be used with the new vault, and the other way round: the 17- and
  18-word generations refuse each other (`vault/test/real/ZoneBridgeV040F1.t.sol`).
- The recorded v0.4.0 runs before this record (`e2e/runs/zone-bridge-v040/`, `checkpoint/results/lez-0-4-0/proof-four-keys/`,
  the fork rehearsal) are proofs of the pre-F-1 program, kept as they were recorded. The post-F-1 program's real proof is
  `e2e/runs/zone-bridge-v040-f1/`: the round trip's checkpoint input with a prover appended, proven on a CPU and wrapped
  to Groth16 (RISC Zero 3.1).
- A watcher keeps the power to delay an honest prover by cancelling (one wait), as before, and gains nothing from it:
  the cancelled seal sent again pays the same prover, and the same checkpoint naming another prover is refused while
  the epoch is the same. Once the epoch moves (another state-changing checkpoint final, or the freeze authority's
  revocation), a first submission of that checkpoint is open again to anyone who proves it, as any first submission is.
- The post-F-1 rule (A) program `checkpoint_lez040` is built and recorded, not executed or proven (rule (B) is what a
  v0.4.0 deployment runs).

## Evidence

- `cargo test -p checkpoint-core --features lez-0-4-0 --locked` (in `checkpoint/`), `tests/lez_0_4_0_prover.rs`.
- `forge test --match-path test/ProverBinding.t.sol` and `--match-path test/real/ZoneBridgeV040F1.t.sol` (in `vault/`).
- `bash scripts/verify-lez040-ids.sh docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168`;
  `python3 -I scripts/verify.py lez040-image-ids lez040-checkpoint-pins seals-v3.1`.
