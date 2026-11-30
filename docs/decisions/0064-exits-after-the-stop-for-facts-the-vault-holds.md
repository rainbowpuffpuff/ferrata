# ADR 0064: After RISC Zero's emergency stop, exits that need no proof for the positions whose facts the vault already holds; a vault of their own

- **Date:** 29 November 2026
- **Status:** accepted; built and tested (mock verifier, and the LEZ v0.4.0 round trip's real checkpoint and recorded burn witnesses); not deployed; R.4 stays in part
- **Requirements:** RFP-022 R.4, Sec.9

## Context

RFP-022 R.4 asks that "A valid claim remains valid indefinitely; later chain activity must never invalidate a user's
outstanding entitlement." Its row (`docs/requirements-status.md`) names three exceptions; this record is about the
first. The vault verifies through RISC Zero's unmodified `RiscZeroVerifierEmergencyStop`, whose owner is renounced, so
only a proof of exploit of the verifier trips it (ADR 0016). Once it is tripped every call that needs a proof reverts,
and since D13 rule (B) finalisations and refunds do too: "After a stop nothing more is released or refunded" (ADR 0016,
which also records that D8 had kept refunds open for a sunset checkpoint finalised first). Only `owed` balances stay
payable. A burn already under an accepted burn root, and a deposit that LEZ never imported, above a sunset boundary
finalised before the stop, stay in escrow for good, although the vault holds every fact that decides them: the root, the
boundary, the deposit tree. Nothing about them needs a new proof: what decides them was proven before the stop.

## Options considered

1. Keep D13: nothing is released or refunded after the stop. *Recorded:* docs/decisions/0016-stop-only-failsafe.md
   (its stranded escrow is the accepted cost).
2. Two proof systems committed at deployment, each with its own image ids and stop, so that a stop of one leaves the
   other proving new checkpoints, burns and sunsets. *Reconstructed for contrast* (it removes the exception only if the
   second system is independent and sound; RISC Zero at another version is not independent; this repository has
   neither a second proof system nor real proofs from one)
3. An administrator's rescue after the stop: an allow-list of payees, or a successor vault that takes the escrow.
   *Ruled out:* RFP-022 Sec.9 (recovery "must still be claimed by the depositor or burner proving their own
   entitlement", "not by an admin authority or any other party identifying who owns what"; ADR 0033).
4. Two exits that need no proof, open only while the stop is tripped, for the positions whose facts the vault already
   holds: a burn under an accepted burn root, released from the release proof's private witness, and a never-imported
   deposit above a sunset boundary, refunded as before.

## Decision

The fourth, in a new contract, `vault/src/FerrataVaultV040Exits.sol`: FerrataVaultV040's surface (ADR 0063's 18-word
checkpoint journal that names the prover) and two functions. `FerrataVault.sol` and `FerrataVaultV040.sol` are not
changed.

- `releaseAfterStop(ReleaseRequest r, bytes witness)`: the witness is the release proof's private input
  (burnIndex, the 32 siblings, sOut, r). FerrataRegistry recomputes the release program's statement
  (`bridge/crates/ferrata-bridge-core/src/outbound.rs`, `verify_release`): COut from sOut, the chain, the vault and
  `r.recipient`; the burn leaf from the vault's `lezConfigId`, burnIndex, token, the denomination, COut and r; its
  depth-32 path, with burnIndex (below 2**32) as the direction bits, to `r.burnRoot`; and `r.nullifier` equal to NOut,
  `sha256("ferrata/nf-out/v2" || sOut)`, the nullifier the proof would have published, so a burn is paid once by
  either path. Every check of `release` runs first (`_checkRelease`: freezes, registration, an accepted, unrevoked
  root, its release delay, the nullifier, escrow), then the release caps, and two more: `r.relayFee` must be 0, and the
  root's checkpoint must be past its revocation window (`RootStillRevocable` until then). The payout is `release`'s
  (FerrataRegistry `releaseFeesAndPayouts`'s body): the recipient gets the denomination less the burn and checkpoint
  fees in force, and the root's prover is credited the checkpoint fee.
- `refundAfterStop(...)`: `refund`'s checks and payment without its stop check (retired, no global release freeze, the
  leaf at or above `sunsetLeafCount`, the sunset checkpoint past its revocation window, not refunded, the leaf's path
  to `depositRoot`, escrow, the release caps; paid to the depositor the leaf names).
- Both revert with `VerifierNotStopped` before the stop. Neither submits, finalises or changes a checkpoint.

The vault derives from FerrataVault, not from FerrataVaultV040, so that V040's submission body can run in the library
(`submitCandidateV040`, the same checks in the same order; the vault keeps the keyless clock, rule (A)'s beacon and the
event, in V040's order): FerrataVaultV040 is 86 bytes under EIP-170, too few for the exits. Sizes (`forge build
--sizes`, solc 0.8.26, 200 runs): FerrataVaultV040Exits 24,133 bytes, 443 under EIP-170; FerrataRegistry 21,597 bytes
(16,120 before); FerrataVault 24,567 and FerrataVaultV040 24,490, as before. The deploy tool still deploys
FerrataVaultV040 (`vault/script/deploy_core.py`); this vault is deployed nowhere.

## Rationale and trade-offs

After the stop no checkpoint can be finalised: rule (A)'s `finalize` verifies a second proof, which the stop refuses,
and rule (B)'s `finalizeAttested` checks the stop itself. So every root and the sunset boundary the vault holds after
the stop were finalised before it, and revocation, the one thing that still changes them, only takes facts away. The
exits continue those positions and keep the stop's containment of anything new: no new root, no new boundary.

The trust this adds: a root or sunset accepted before the stop, perhaps while the verifier was already unsound (the stop
is tripped once an exploit is known, not when it begins), is now paid against once it can no longer be revoked, within
the release caps and freezes; under D13 the stop froze it with the honest ones. The exits wait for irrevocability for
that reason: they never pay against a root its checkpoint's revocation window still covers, even where a token's release
delay is shorter, so whatever remains of that window after the stop is the freeze authority's to revoke a root it
doubts; refunds already waited for it (D5). That wait only delays a payment, never refuses one for good. No new party or
root source is added, and no role chooses a payee: the burner proves its burn by its own secret and the recipient COut
binds, the depositor by the leaf that names it.

What a stop does to a forged root changes too. A root forged before the stop and not revoked within its window is
payable in either vault before any stop: the release program proves a burn under whatever accepted root it is given, so
genuine release proofs of the forger's own leaves pay through `release` once the root's release delay has passed.
FerrataVaultV040 halts those payments at the stop; this vault does not, since `releaseAfterStop` keeps paying against
any irrevocable root, at the release caps' rate, and honest exits race it for the same escrow. Revocation cannot reach
such a root any more. What still holds it is what ADR 0033's runbook uses: the freeze authority's global release freeze
(which holds both exits; a token's release freeze holds `releaseAfterStop` but not `refundAfterStop`) and the admin's
release caps, down to the deployment's floor; each holds the honest exits as well. A remedy would be a post-stop
revocation window (a permissionless call records when the stop was first seen, and for one window after it the freeze
authority may revoke any checkpoint for the exits): a new reject-only power of that key, which could also strand honest
burns, so not built and left for the owner to decide.

The witness is public once sent, so the exit takes no relay fee: a copy of a pending exit pays the same recipient the
same amount and its sender nothing, while a copy naming a fee would have taken it from the recipient. The recipient pays
its own gas or finds someone who does it for free (a fee the recipient signs over would allow paid relaying; not built).
A copy can also name another accepted, irrevocable root that holds the same leaf, with the leaf's path in that root
(every later burn root holds every earlier burn, and the burn tree is public): it pays the same recipient the same
amount, but credits the checkpoint fee to that root's prover, and the original transaction then fails as a replay
(`test_exits_release_residual_aCopyCanNameALaterRootHoldingTheLeaf`); the proof binds its root in the journal, the
witness does not. The release is no longer private: burnIndex, the path and r (the burn note's tag, published on LEZ)
link it to its burn, which the proof keeps hidden; sOut reveals nothing about the wallet's key. The exits are a fallback
for after a stop, not a second way to release.

What it does not cover, which stays in escrow after a stop as in FerrataVaultV040: a burn under no accepted root (burnt
after the last checkpoint finalised before the stop, in a pending candidate, or under a root revoked after it); a
wrapped token not burnt; a never-imported deposit with no sunset checkpoint finalised before the stop. Exceptions two
and three of the R.4 row (an unsound verifier with no proof of exploit, ADR 0033; a LEZ change the checkpoint program
cannot follow) are untouched; option 4's direct release could serve the second only with a trigger other than the stop,
not built. So R.4 stays in part: removing the first exception needs option 2. As in FerrataVaultV040, the freeze
authority should retire the vault at the stop: without a sunset finalised before it, deposits stay open, and a deposit
made after the stop can never come back out: no root can carry its burn, and no boundary its refund.

Costs: V040's submission body now exists twice, inline in FerrataVaultV040 and in FerrataRegistry for this vault; the
F-1 suite runs on both (`ProverBindingExitsTest`, `ZoneBridgeV040ExitsTest`). The library reads the vault's state
through its own getters, which costs gas: `submitCandidate` takes 416,943 gas with RISC Zero's real verifier against
FerrataVaultV040's 411,355 on the same real seal (`forge test --isolate --match-test
test_f1real_acceptedUnderItsProver_finalAndBothReleasesPayTheProver -vv`). The exits are the one exception to reading
through getters: they read FerrataVault's private `_tokens` mapping at its fixed slot 53, pinned by a test.
`releaseAfterStop` takes 266,677 gas (an ETH release that credits a checkpoint fee) and `refundAfterStop` 159,869
(`forge test --isolate --match-test test_exits_gas -vv`; neither calls the verifier, only the stop's `paused`). A fresh
deployment of FerrataVault or FerrataVaultV040 would link a library with a larger dispatcher; their runtime bytecode is
unchanged apart from the metadata hash, but the gas of their calls through the library moves: the privacy suite's
deposits cost 6 gas less and its releases 26 more, so both published privacy tables were regenerated (`b6c43b08`,
ADR 0066).

## Sources

- vault/src/FerrataVaultV040Exits.sol (`releaseAfterStop`, `refundAfterStop`, `VerifierNotStopped`)
- vault/src/FerrataRegistry.sol (`submitCandidateV040`, `releaseAfterStop`, `refundAfterStop`, `_checkBurnWitness`, `RootStillRevocable`, `NullifierMismatch`, `TOKENS_SLOT`)
- vault/src/FerrataVault.sol (`finalize`, `finalizeAttested`, `refund`, `_checkRelease`)
- vault/test/StopExits.t.sol (each exit, the refusals, normal operation, the F-1 suite on this vault)
- vault/test/real/ZoneBridgeV040Exits.t.sol (the real checkpoint; both real burns exited from e2e/runs/zone-bridge-v040/releases/release-public-0.input and release-private-1.input)
- bridge/crates/ferrata-bridge-core/src/outbound.rs and bridge/crates/ferrata-bridge-core/src/encoding.rs (`burn_leaf_preimage`, `burn_commitment_preimage`, `burn_nullifier_preimage`)
- docs/decisions/0016-stop-only-failsafe.md, docs/decisions/0033-broken-verifier-without-proof-of-exploit.md, docs/decisions/0063-v040-checkpoint-proofs-name-their-fee-recipient.md
- docs/design/spec/bridge-spec-v3-changes.md D5, D8, D13
