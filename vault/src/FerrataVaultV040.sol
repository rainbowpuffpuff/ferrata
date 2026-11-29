// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {FerrataRegistry} from "./FerrataRegistry.sol";
import {FerrataVault} from "./FerrataVault.sol";

/// @title FerrataVaultV040: FerrataVault for a LEZ v0.4.0 zone, whose checkpoint proofs name their fee recipient
/// @notice Internal review 2026-11-27 F-1: FerrataVault credits a candidate's checkpoint fee to whoever submits it, so
///         after a cancellation, a revocation or a stale candidate anyone could submit the public seal again and take
///         the fees. LEZ v0.4.0's checkpoint programs (`checkpoint_lez040`, `checkpoint_b_lez040`) commit an 18th
///         journal word, `prover`, the checkpoint-fee recipient fixed when the proof's input was made
///         (checkpoint-core `lez_0_4_0::prover`). This vault verifies candidates against that 18-word journal and
///         credits the prover it names, never the sender: a resubmitted seal pays the same recipient, and a seal cannot
///         be moved to another one (the digest would change and the verifier refuse it).
/// @dev Everything else is FerrataVault (v5) unchanged. A candidate is submitted with its prover,
///      `submitCandidate(c, prover, seal)`; the inherited two-argument form reverts. The prover is stored in the
///      candidate, and the journal a finalisation re-presents (`finalizeAttested(c)`, and rule (A)'s second proof in
///      `finalize`) is hashed with that stored prover, so the finalisation calls take the same `Checkpoint` as
///      FerrataVault's. A cancellation keeps the candidate's prover for its checkpoint until the epoch moves, so only
///      that prover can submit it again meanwhile. The release candidates' checkpoint programs (17-word journals) are
///      for FerrataVault, never for this vault. The 18-word digest, the cancellation and the two checkpoint events run
///      in FerrataRegistry (EIP-170).
contract FerrataVaultV040 is FerrataVault {
    /// @notice A candidate for this vault names its checkpoint-fee recipient: `submitCandidate(c, prover, seal)`.
    error ProverRequired();

    constructor(Deployment memory d) FerrataVault(d) {}

    /// @notice Not accepted here: the proof's journal names a prover the call must give (F-1).
    function submitCandidate(Checkpoint calldata, bytes calldata) external pure override {
        revert ProverRequired();
    }

    /// @notice Submits a candidate checkpoint built on `finalState`, as FerrataVault's `submitCandidate`, with
    ///         `prover`, the checkpoint-fee recipient its proof commits as journal word 17. Permissionless: the
    ///         sender only pays the gas, and `prover` (nonzero) is credited the checkpoint fee if it is finalised.
    /// @dev FerrataVault's body with the prover in the digest and the candidate; kept separate so that FerrataVault's
    ///      own bytecode does not change.
    function submitCandidate(Checkpoint calldata c, address prover, bytes calldata seal) external {
        if (_frozen(checkpointsFrozenUntil)) revert CheckpointsAreFrozen();
        if (prover == address(0)) revert ZeroAddress();
        if (c.parentState != finalState) revert ParentNotFinal();
        if (c.echoNonce != bytes32(0)) revert EchoNonceNotZero();
        _checkCommittee(c);
        uint256 epoch = _epoch();
        // Resubmitting a live candidate must not restart its wait, nor name another prover; a stale one (built on an
        // earlier finalState) is replaced. A candidate cancelled in this epoch keeps its prover (`cancelCandidate`):
        // only that prover can submit the checkpoint again until the epoch moves.
        Candidate storage existing = candidates[c.newState];
        if (
            existing.epoch == epoch
                && (existing.submittedAt != 0 || (existing.prover != address(0) && existing.prover != prover))
        ) revert CandidateAlreadySubmitted();
        bytes32 digest = _digestV040(c, bytes32(0), prover);
        verifier.verify(seal, checkpointImageId, digest);

        candidates[c.newState] = Candidate({
            journalDigest: digest,
            tipHash: c.tipHash,
            tipId: c.tipId,
            t: c.t,
            submittedAt: uint48(block.timestamp),
            deltaAtSubmit: uint32(delta),
            epoch: uint64(epoch),
            prover: prover
        });
        keylessFrom = uint64(block.timestamp);
        if (mode == Mode.A) _recordBeacon();
        _emitCandidateSubmitted(c);
    }

    /// @notice FerrataVault's `cancelCandidate` (any watcher or the freeze authority), except that the cancelled
    ///         candidate's prover stays with its checkpoint while the epoch is the same: a watcher that also proves
    ///         cannot cancel an honest candidate and submit its own proof of the same checkpoint (F-1). The honest
    ///         prover's seal can be submitted again by anyone.
    function cancelCandidate(bytes32 newState) external override {
        if (msg.sender != freezeAuthority && !_isWatcher(msg.sender)) revert NotWatcher();
        FerrataRegistry.cancelCandidateV040(candidates, newState);
    }

    /// @dev The journal of the candidate `c` names, with `echoNonce` in place of c.echoNonce: hashed with the prover the
    ///      candidate was submitted with. Called by `_liveCandidate` (both rules' finalisation) and by rule (A)'s
    ///      `finalize` for its second proof, after the candidate was found.
    function _checkpointDigest(Checkpoint calldata c, bytes32 echoNonce) internal view override returns (bytes32) {
        return _digestV040(c, echoNonce, candidates[c.newState].prover);
    }

    function _digestV040(Checkpoint calldata c, bytes32 echoNonce, address prover) internal view returns (bytes32) {
        return FerrataRegistry.checkpointDigestV040(c, CHECKPOINT_DOMAIN, lezConfigId, echoNonce, prover);
    }

    function _emitCandidateSubmitted(Checkpoint calldata c) internal override {
        FerrataRegistry.emitCandidateSubmitted(c, delta);
    }

    function _emitCheckpointFinalized(uint256 index, Checkpoint calldata c) internal override {
        FerrataRegistry.emitCheckpointFinalized(index, c);
    }
}
