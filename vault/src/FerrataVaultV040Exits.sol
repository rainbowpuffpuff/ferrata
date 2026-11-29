// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {FerrataRegistry} from "./FerrataRegistry.sol";
import {FerrataVault} from "./FerrataVault.sol";

/// @title FerrataVaultV040Exits: FerrataVaultV040 plus exits that need no proof once RISC Zero's stop is tripped
/// @notice RFP-022 R.4, option 1A (ADR 0064). FerrataVault and FerrataVaultV040 pay nothing after the stop but `owed`
///         balances. This vault adds two exits, open only while the stop is tripped, for positions whose facts the
///         vault already holds, neither of which needs a RISC Zero proof:
///         - `releaseAfterStop`: a burn under an accepted burn root is released with the release proof's private
///           witness in place of the seal (burnIndex, its Merkle path, sOut, r). Solidity recomputes what the release
///           program computes; every check of `release` applies, and also: no relay fee, and the root's checkpoint can
///           no longer be revoked.
///         - `refundAfterStop`: FerrataVault's `refund` without its stop check, for a deposit above the sunset
///           boundary. After the stop no checkpoint can be finalised (rule (A)'s second proof cannot verify; rule (B)'s
///           finalisation checks the stop), so that boundary was fixed before the stop.
///         Nothing else changes: before the stop both exits revert, and every other function is FerrataVaultV040's.
///         What they do not cover: a burn under no accepted root (burnt after the last finalised checkpoint, or under a
///         revoked one), a wrapped token not burnt, and a never-imported deposit with no sunset checkpoint finalised;
///         those stay in the vault, as they do in FerrataVaultV040. Trust added: after the stop, a root or sunset
///         accepted before it (perhaps while the verifier was already unsound) is paid against by these exits once it
///         can no longer be revoked, within the release caps: a stop no longer halts payments against a forged root
///         nobody revoked in time (ADR 0064). Privacy lost: a direct release publishes its burn's index, tag and
///         secret, linking the release to the burn (the proof keeps them private).
/// @dev FerrataVault (v5) with FerrataVaultV040's surface (the 18-word checkpoint journal that names the prover, ADR
///      0063) and the two exits. It derives from FerrataVault rather than FerrataVaultV040 so that V040's submission
///      body can run in FerrataRegistry (`submitCandidateV040`, the same checks in the same order): FerrataVaultV040 is
///      86 bytes under EIP-170, too few for the exits. FerrataVault and FerrataVaultV040 are unchanged.
contract FerrataVaultV040Exits is FerrataVault {
    /// @notice A candidate for this vault names its checkpoint-fee recipient: `submitCandidate(c, prover, seal)`.
    error ProverRequired();
    /// @notice The exits open only once RISC Zero's emergency stop in front of the verifier has been tripped.
    error VerifierNotStopped();

    constructor(Deployment memory d) FerrataVault(d) {}

    // ------------------------------------------------------------------------------------------------------------
    // FerrataVaultV040's surface (ADR 0063), unchanged in behaviour
    // ------------------------------------------------------------------------------------------------------------

    /// @notice Not accepted here: the proof's journal names a prover the call must give (F-1).
    function submitCandidate(Checkpoint calldata, bytes calldata) external pure override {
        revert ProverRequired();
    }

    /// @notice FerrataVaultV040's `submitCandidate(c, prover, seal)`: a candidate built on `finalState` whose proof
    ///         commits `prover` (nonzero), the checkpoint-fee recipient, as journal word 17. Permissionless.
    /// @dev The checks, the verification and the stored candidate run in FerrataRegistry (`submitCandidateV040`); the
    ///      keyless clock, rule (A)'s beacon and the event follow here in FerrataVaultV040's order.
    function submitCandidate(Checkpoint calldata c, address prover, bytes calldata seal) external {
        FerrataRegistry.submitCandidateV040(candidates, c, prover, seal, _epoch());
        keylessFrom = uint64(block.timestamp);
        if (mode == Mode.A) _recordBeacon();
        _emitCandidateSubmitted(c);
    }

    /// @dev The journal of the candidate `c` names, hashed with the prover it was submitted with (FerrataVaultV040's).
    function _checkpointDigest(Checkpoint calldata c, bytes32 echoNonce) internal view override returns (bytes32) {
        return FerrataRegistry.checkpointDigestV040(
            c, CHECKPOINT_DOMAIN, lezConfigId, echoNonce, candidates[c.newState].prover
        );
    }

    function _emitCandidateSubmitted(Checkpoint calldata c) internal override {
        FerrataRegistry.emitCandidateSubmitted(c, delta);
    }

    function _emitCheckpointFinalized(uint256 index, Checkpoint calldata c) internal override {
        FerrataRegistry.emitCheckpointFinalized(index, c);
    }

    // ------------------------------------------------------------------------------------------------------------
    // Exits after the stop (RFP-022 R.4 option 1A, ADR 0064)
    // ------------------------------------------------------------------------------------------------------------

    /// @notice Releases one denomination of a burn under an accepted burn root without a proof; open only while the
    ///         stop is tripped. `witness` is abi.encode(uint256 burnIndex, bytes32[32] siblings, bytes32 sOut, bytes32
    ///         r): the release proof's private input (the siblings from the leaf level up; the path's direction bits
    ///         are burnIndex, below 2**32). The burn leaf it opens binds the token, the amount (the denomination) and
    ///         COut, which binds the recipient, chain and vault; `r.nullifier` must be NOut =
    ///         sha256("ferrata/nf-out/v2" || sOut), the nullifier the release proof would have published, so a burn is
    ///         paid once either way. Every check of `release` applies (freezes, registration, an accepted root, its
    ///         release delay, the nullifier, escrow, the release caps); in addition `r.relayFee` must be 0 (the witness
    ///         is public once sent: a copy that named a fee would take it from the recipient) and the root's checkpoint
    ///         must be past its revocation window. Permissionless; pays `r.recipient` the denomination less the burn
    ///         and checkpoint fees in force, and credits the checkpoint fee to the root's prover, as `release` does.
    /// @dev Publishes the witness: the release is linked to its burn on LEZ (r is the burn note's tag).
    function releaseAfterStop(ReleaseRequest calldata r, bytes calldata witness) external nonReentrant {
        if (!_stopped()) revert VerifierNotStopped();
        (uint256 amount, address prover) = _checkRelease(r);
        _consumeReleaseCaps(r.token, amount);
        FerrataRegistry.releaseAfterStop(
            nullifierUsed, feeState, feeSchedules, escrowed, owed, totalOwed, r, witness, amount, prover
        );
    }

    /// @notice FerrataVault's `refund` (which documents it) for use while the stop is tripped, when `refund` reverts:
    ///         the same checks (retired, no global release freeze, `leafIndex` at or above the sunset boundary, the
    ///         sunset checkpoint past its revocation window, not refunded, the leaf's Merkle path to `depositRoot`,
    ///         escrow, the release caps) and the same payment to the depositor the leaf names. Open only while the
    ///         stop is tripped.
    function refundAfterStop(
        uint64 leafIndex,
        address depositor,
        address token,
        uint8 denomIndex,
        bytes32 commitment,
        bytes32[TREE_DEPTH] calldata path
    ) external nonReentrant {
        if (!_stopped()) revert VerifierNotStopped();
        uint256 amount = FerrataRegistry.refundAfterStop(
            refunded, escrowed, leafIndex, depositor, token, denomIndex, commitment, path
        );
        _consumeReleaseCaps(token, amount);
        _payOrCredit(token, depositor, amount);
    }
}
