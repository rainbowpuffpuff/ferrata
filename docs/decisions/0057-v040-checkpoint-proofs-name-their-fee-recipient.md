# ADR 0057: LEZ v0.4.0's checkpoint proofs name their fee recipient; a vault of their own pays it; rc3 unchanged

- **Date:** 29 November 2026
- **Status:** accepted; built; a real proof verified by RISC Zero's verifier 3.1.0 in the new vault; not deployed; F-1 open on rc3
- **Requirements:** RFP-022 F.7, F.13

## Context

The internal review of 27 November 2026 (`docs/security/internal-review-2026-11-27.md`, finding F-1) found that
`FerrataVault.submitCandidate` credits a candidate's checkpoint fee to its sender, while the 17-word checkpoint journal
names no recipient. After `cancelCandidate`, `revokeFrom` or a candidate gone stale the seal is public in the earlier
transaction, so anyone could submit the same candidate again and take the checkpoint fee of every release against its
burn root; a watcher could cancel and resubmit in one bundle. Only checkpoint fees move, each at most 1% of a release.
The deployed test network runs LEZ v0.4.0-rc3 with FerrataVault (v5) and the release candidates' checkpoint programs;
LEZ v0.4.0 is a new deployment with new programs and a new vault (`deploy/testnet/V040-REDEPLOY.md`), not yet made.

## Options considered

1. A vault-only stopgap: a write-once first prover per journal digest, set at the first verified submission.
   *Recorded:* docs/security/internal-review-2026-11-27.md (section 3, F-1). FerrataVault is 9 bytes under EIP-170,
   and the first submission itself could still be copied from the mempool.
2. The proof names the sender: the vault hashes `msg.sender` as word 17, so only the prover's own account can submit,
   never a relayer, a router or anyone after a cancellation. *Reconstructed for contrast*
3. Word 17 in every checkpoint program, the release candidates' included, and a 14th field in FerrataVault's
   `Checkpoint`: every image id and the rc3 vault's interface change, and the recorded rc3 proofs stop verifying.
   *Reconstructed for contrast* (a prototype outside this repository took this path)
4. Word 17 in LEZ v0.4.0's checkpoint programs only, and a vault contract for them that takes the prover as an argument
   of the submission, verifies it as part of the journal, stores it, and keeps it with a cancelled candidate's
   checkpoint while the epoch is the same.

## Decision

The fourth. `checkpoint_lez040` and `checkpoint_b_lez040` read their input as the rule's input followed by a 20-byte
prover and commit the rule's 17 words followed by the prover's word (576 bytes); a zero or missing prover is refused
(`checkpoint/crates/checkpoint-core/src/lez_0_4_0/prover.rs`, compiled only with the `lez-0-4-0` feature and declared
at the end of `checkpoint/crates/checkpoint-core/src/lez_0_4_0/mod.rs`, so no line of a file the release candidates'
guests or the v0.4.0 segment guest compile moves). New image ids: `checkpoint_lez040` `0x250c31ce…f34f`,
`checkpoint_b_lez040` `0x839ee9f3…c61b`; `segment_lez040` keeps `0xaced869a…557d`. The vault for them is
`vault/src/FerrataVaultV040.sol`: FerrataVault (v5) with one new function and five overrides. The new
`submitCandidate(Checkpoint c, address prover, bytes seal)` verifies the seal over the 18 words and stores the prover
(nonzero) in the candidate; the inherited two-argument form reverts (`ProverRequired`); `_checkpointDigest` hashes a
re-presented checkpoint with the stored prover, so `finalizeAttested` and rule (A)'s `finalize` take the same 13-field
`Checkpoint` as FerrataVault's; `cancelCandidate` keeps the cancelled candidate's prover and epoch, and while the epoch
is the same only that prover can submit the same checkpoint again; the 18-word digest, that cancellation and the two
checkpoint events run in `FerrataRegistry`. The deploy tool deploys `FerrataVaultV040` exactly for the post-F-1 rule
(B) program and refuses the pre-F-1 pair (`vault/script/deploy_core.py`); the relayer submits an 18-word job with its
prover (`cli/src/relayer.rs`); `realblocks-crown`'s v0.4.0 build takes `--prover`.

## Rationale and trade-offs

The prover is public input, not a signature: whoever holds the witness can prove the same checkpoint for itself, but
nobody can move an existing seal to another recipient, a copied submission pays the same prover, and a router or relayer
that submits is only the gas payer. Keeping a cancelled candidate's prover for its checkpoint stops a watcher that also
proves from cancelling an honest candidate and replacing it with its own proof in the same bundle; once the epoch moves
(another state-changing checkpoint final, or the freeze authority's revocation) a first submission is open to anyone who
proves, as every first submission is, and a watcher keeps the power to delay by cancelling, as before. Confining the
change to v0.4.0's programs and a derived contract leaves FerrataVault's runtime bytecode equal to the earlier build's
apart from the metadata hash (five `virtual` keywords) and every release candidate's image id unchanged, at the cost of
a second vault contract and a copy of its submission body (tested on its own: `vault/test/ProverBinding.t.sol`). F-1
stays open on rc3. `FerrataVaultV040` is 24,539 bytes, 37 under EIP-170; `FerrataRegistry` grows to 16,451 bytes, so a
fresh rc3 deployment would link a library whose dispatcher differs (the gas of calls through it moves by tens of gas,
its behaviour does not). The recorded v0.4.0 runs before this decision prove the pre-F-1 programs and are kept as they
were recorded; the post-F-1 rule (A) program is built and recorded, not proven. The v0.4.0 command-line round trip and
a new zone round trip still build pre-F-1 inputs (`checkpoint/attestor/zone-bridge.sh`, its header).

## Sources

- docs/security/internal-review-2026-11-27.md (F-1; section 2, its fix and tests)
- checkpoint/crates/checkpoint-core/src/lez_0_4_0/prover.rs and checkpoint/crates/checkpoint-core/tests/lez_0_4_0_prover.rs
- docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv (the post-F-1 ids, rebuilt at other paths and on a second machine)
- vault/src/FerrataVaultV040.sol (`submitCandidate`, `cancelCandidate`, `ProverRequired`)
- vault/test/ProverBinding.t.sol and vault/test/real/ZoneBridgeV040F1.t.sol
- e2e/runs/zone-bridge-v040-f1/README.md (the real proof of the post-F-1 rule (B) program)
- vault/script/deploy_core.py (`vault_contract`, `PRE_F1_LEZ040`)
