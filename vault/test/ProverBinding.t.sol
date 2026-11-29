// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {FerrataVault} from "../src/FerrataVault.sol";
import {FerrataVaultV040} from "../src/FerrataVaultV040.sol";
import {IRiscZeroVerifier} from "../src/interfaces/IRiscZeroVerifier.sol";
import {MockRiscZeroVerifier} from "./mocks/MockVerifiers.sol";
import {VaultTestBase} from "./utils/VaultTestBase.sol";

/// @notice Internal review 2026-11-27 F-1 on the mock verifier: FerrataVaultV040, the vault for LEZ v0.4.0's checkpoint
///         programs, credits the checkpoint fee to the prover the proof's 18-word journal names, whoever submits it.
///         A watcher that cancels a candidate and sends the same submission again (its calldata copied from the chain),
///         a resubmission after a revocation or of a stale candidate, a front-runner that changes the prover: none is
///         paid. FerrataVault (v5), the release candidates' vault, is unchanged: there the same steps still pay the
///         watcher (F-1 stays open on rc3; the last test pins that).
contract ProverBindingTest is VaultTestBase {
    bytes32 internal constant ROOT = keccak256("F-1 burn root");
    /// FerrataVaultV040's `submitCandidate(Checkpoint, address, bytes)` (overloaded, so named by signature).
    bytes4 internal constant SUBMIT_WITH_PROVER = bytes4(
        keccak256(
            "submitCandidate((uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32),address,bytes)"
        )
    );
    FerrataVaultV040 internal vb;
    uint256 internal fee;
    address internal prover = makeAddr("F-1 prover");
    address internal attacker = makeAddr("F-1 front-runner");

    function setUp() public override {
        super.setUp();
        vb = _newV040(_deploymentB(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        _setUpFees(vb);
    }

    /// @dev The vault under test: FerrataVaultV040, or FerrataVaultV040Exits, which has its surface (StopExits.t.sol).
    function _newV040(FerrataVault.Deployment memory d) internal virtual returns (FerrataVaultV040) {
        return new FerrataVaultV040(d);
    }

    function _setUpFees(FerrataVault v) internal {
        _registerDefaultTokens(v);
        fee = 1 ether / 200;
        uint256[] memory zero = new uint256[](3);
        uint256[] memory checkpointFees = new uint256[](3);
        checkpointFees[1] = fee;
        vm.prank(admin);
        v.announceFees(ETH, zero, zero, checkpointFees);
        vm.warp(block.timestamp + FEE_NOTICE);
        _depositInto(v, alice, ETH, 1, keccak256(abi.encode("F-1 deposit", address(v))));
    }

    /// @dev The 18 words a v0.4.0 checkpoint proof commits: FerrataVault's 17, then the prover.
    function _proveV040(FerrataVault.Checkpoint memory c, address p) internal {
        bytes memory words = _checkpointJournalBytes(_checkpointJournal(vb, LEZ_CONFIG_ID, c));
        verifier.accept(CHECKPOINT_IMAGE_ID, sha256(bytes.concat(words, bytes32(uint256(uint160(p))))));
    }

    /// @dev The calldata of a v0.4.0 submission: what anyone can copy from the chain or the mempool.
    function _submission(FerrataVault.Checkpoint memory c, address p) internal pure returns (bytes memory) {
        return abi.encodeWithSelector(SUBMIT_WITH_PROVER, c, p, SEAL);
    }

    function _send(address from, bytes memory data) internal {
        vm.prank(from);
        (bool ok, bytes memory ret) = address(vb).call(data);
        if (!ok) {
            assembly ("memory-safe") {
                revert(add(ret, 32), mload(ret))
            }
        }
    }

    function _candidateProver(bytes32 newState) internal view returns (address p) {
        (,,,,,,, p) = vb.candidates(newState);
    }

    function _finaliseAfterWait(FerrataVault v, FerrataVault.Checkpoint memory c) internal {
        (uint256 at, uint256 wait) = _waitOf(v, c.newState);
        vm.warp(at + wait);
        vm.prank(relayer); // finalisation is permissionless and pays its sender nothing
        v.finalizeAttested(c);
    }

    function _releaseFrom(FerrataVault v, bytes32 nullifier) internal {
        FerrataVault.ReleaseRequest memory r = _request(ETH, 1, recipient, ROOT, nullifier);
        ReleaseJournal memory j = _releaseJournal(r);
        j.vault = address(v);
        _proveRelease(j);
        vm.warp(block.timestamp + REVOKE_WINDOW + 1);
        vm.prank(relayer);
        v.release(r, SEAL);
    }

    /// The finding's exploit, as a watcher can run it in one bundle: cancel, then send the same submission again.
    function test_F1_aWatcherWhoCancelsAndResubmitsIsNotPaid() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        bytes memory submission = _submission(c, prover);
        _send(relayer, submission); // the prover's relayer pays the gas; the proof names the prover
        assertEq(_candidateProver(c.newState), prover);

        vm.prank(watcher);
        vb.cancelCandidate(c.newState);
        _send(watcher, submission);
        assertEq(_candidateProver(c.newState), prover, "the resubmission keeps the proof's prover");

        _finaliseAfterWait(vb, c);
        assertEq(_checkpointRecord(vb, 0).prover, prover);
        _releaseFrom(vb, keccak256("F-1 nullifier"));
        assertEq(vb.owed(prover, ETH), fee);
        assertEq(vb.owed(watcher, ETH), 0);
        assertEq(vb.owed(relayer, ETH), 0);
    }

    function test_F1_aResubmissionAfterARevocationPaysTheSameProver() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        bytes memory submission = _submission(c, prover);
        _send(prover, submission);
        _finaliseAfterWait(vb, c);
        vm.prank(freezer);
        vb.revokeFrom(0);

        _send(watcher, submission); // finalState is the parent again: the same calldata is valid again
        assertEq(_candidateProver(c.newState), prover);
        _finaliseAfterWait(vb, c);
        assertEq(_checkpointRecord(vb, 1).prover, prover);
        _releaseFrom(vb, keccak256("F-1 nullifier after revocation"));
        assertEq(vb.owed(prover, ETH), fee);
        assertEq(vb.owed(watcher, ETH), 0);
    }

    /// An honest revocation reopens submission, not the original prover's fee assignment. An unrelated witness holder
    /// can make a distinct valid proof naming itself, win the fresh-submission race, and receive later checkpoint fees.
    function test_F1_residual_anUnrelatedProverCanReplaceAfterAnHonestRevocation() public {
        address independent = makeAddr("F-1 unrelated prover after revocation");
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        _send(prover, _submission(c, prover));
        _finaliseAfterWait(vb, c);
        assertEq(_checkpointRecord(vb, 0).prover, prover);

        vm.prank(freezer); // an honest revocation; the freezer and replacement prover do not collude
        vb.revokeFrom(0);
        _proveV040(c, independent); // a different accepted journal models the independent prover's own proof
        _send(independent, _submission(c, independent));
        assertEq(_candidateProver(c.newState), independent);
        _finaliseAfterWait(vb, c);
        assertEq(_checkpointRecord(vb, 1).prover, independent);

        _releaseFrom(vb, keccak256("F-1 nullifier, unrelated prover after revocation"));
        assertEq(vb.owed(independent, ETH), fee);
        assertEq(vb.owed(prover, ETH), 0);
        assertEq(vb.owed(freezer, ETH), 0);
    }

    /// A competing candidate goes stale when another is finalised; after a revocation its parent is final again and
    /// anyone may send it again, but it still pays its own prover.
    function test_F1_aStaleCandidateResubmittedPaysItsOwnProver() public {
        address other = makeAddr("F-1 competing prover");
        FerrataVault.Checkpoint memory c1 = _nextCheckpoint(vb, keccak256("F-1 other root"), 0, false);
        FerrataVault.Checkpoint memory c2 = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c1, other);
        _proveV040(c2, prover);
        _send(other, _submission(c1, other));
        bytes memory second = _submission(c2, prover);
        _send(prover, second);
        _finaliseAfterWait(vb, c1);
        vm.expectRevert(FerrataVault.StaleCandidate.selector);
        vb.finalizeAttested(c2);
        vm.prank(freezer);
        vb.revokeFrom(0);

        _send(watcher, second);
        assertEq(_candidateProver(c2.newState), prover);
        _finaliseAfterWait(vb, c2);
        _releaseFrom(vb, keccak256("F-1 nullifier, stale"));
        assertEq(vb.owed(prover, ETH), fee);
        assertEq(vb.owed(watcher, ETH), 0);
        assertEq(vb.owed(other, ETH), 0);
    }

    /// What remains (internal review F-1, section 2): a watcher that also proves can cancel an honest candidate and
    /// submit its own proof of the same checkpoint (or of a neighbouring tip) naming itself, and take the fees. The
    /// vault cannot tell such a cancellation from an honest one; seal replay alone no longer pays anyone else.
    function test_F1_residual_aWatcherThatProvesCanCancelAndReplace() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        _proveV040(c, watcher); // the watcher's own proof of the same checkpoint
        _send(relayer, _submission(c, prover));
        vm.startPrank(watcher);
        vb.cancelCandidate(c.newState);
        vb.submitCandidate(c, watcher, SEAL);
        vm.stopPrank();
        vm.expectRevert(FerrataVault.CandidateAlreadySubmitted.selector);
        vb.submitCandidate(c, prover, SEAL); // the honest seal, too late
        _finaliseAfterWait(vb, c);
        _releaseFrom(vb, keccak256("F-1 nullifier, residual"));
        assertEq(vb.owed(watcher, ETH), fee);
        assertEq(vb.owed(prover, ETH), 0);
    }

    /// Cancelling and proving need not be the same party: a watcher can cancel an honest candidate, and an independent
    /// prover can backrun that cancellation with its own valid proof naming itself and take the checkpoint fees.
    function test_F1_residual_aWatcherCancelsAndAnIndependentProverBackruns() public {
        address independent = makeAddr("F-1 independent backrunning prover");
        assertNotEq(independent, watcher);
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        _proveV040(c, independent); // only the independent prover, not the watcher, has the replacement proof
        _send(relayer, _submission(c, prover));

        vm.prank(watcher);
        vb.cancelCandidate(c.newState);
        vm.prank(independent);
        vb.submitCandidate(c, independent, SEAL);
        assertEq(_candidateProver(c.newState), independent);
        vm.expectRevert(FerrataVault.CandidateAlreadySubmitted.selector);
        vb.submitCandidate(c, prover, SEAL); // the honest seal, too late

        _finaliseAfterWait(vb, c);
        assertEq(_checkpointRecord(vb, 0).prover, independent);
        _releaseFrom(vb, keccak256("F-1 nullifier, independent backrun"));
        assertEq(vb.owed(independent, ETH), fee);
        assertEq(vb.owed(prover, ETH), 0);
        assertEq(vb.owed(watcher, ETH), 0);
    }

    /// A front-runner that copies the seal and names itself changes word 17: the verifier refuses. The unchanged
    /// submission is permissionless and pays the proof's prover, not its sender.
    function test_F1_anotherProverNeedsAnotherProof() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        vm.prank(attacker);
        vm.expectRevert(MockRiscZeroVerifier.VerificationFailed.selector);
        vb.submitCandidate(c, attacker, SEAL);

        _send(bob, _submission(c, prover));
        _finaliseAfterWait(vb, c);
        _releaseFrom(vb, keccak256("F-1 nullifier, front-run"));
        assertEq(vb.owed(prover, ETH), fee);
        assertEq(vb.owed(bob, ETH), 0);
        assertEq(vb.owed(attacker, ETH), 0);
    }

    function test_F1_aZeroProverIsRefused() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, address(0));
        vm.expectRevert(FerrataVault.ZeroAddress.selector);
        vb.submitCandidate(c, address(0), SEAL);
    }

    /// The inherited two-argument submission is closed, and a release candidate's 17-word journal never verifies here.
    function test_F1_theTwoArgumentFormAndSeventeenWordJournalsAreRefused() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveCheckpoint(_checkpointJournal(vb, LEZ_CONFIG_ID, c)); // the 17 words
        vm.expectRevert(FerrataVaultV040.ProverRequired.selector);
        vb.submitCandidate(c, SEAL);
        vm.expectRevert(MockRiscZeroVerifier.VerificationFailed.selector);
        vb.submitCandidate(c, prover, SEAL);
    }

    /// A live candidate cannot be replaced by the same checkpoint naming another prover, even with a valid proof.
    function test_F1_aLiveCandidateKeepsItsProver() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        _proveV040(c, attacker);
        _send(prover, _submission(c, prover));
        vm.prank(attacker);
        vm.expectRevert(FerrataVault.CandidateAlreadySubmitted.selector);
        vb.submitCandidate(c, attacker, SEAL);
        assertEq(_candidateProver(c.newState), prover);
    }

    /// Finalisation re-presents the 13-field checkpoint; the vault hashes it with the stored prover. Under rule (A)
    /// the second proof must name that prover too.
    function test_F1_ruleAFinalisationNeedsTheSameProver() public {
        FerrataVaultV040 va = _newV040(_deployment(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        FerrataVaultV040 saved = vb;
        vb = va; // _proveV040 builds journals for `vb`
        _registerDefaultTokens(va);
        FerrataVault.Checkpoint memory c = _nextCheckpoint(va, ROOT, 0, false);
        _proveV040(c, prover);
        vm.prank(relayer);
        va.submitCandidate(c, prover, SEAL);
        assertEq(va.beaconCount(), 1, "rule (A): the submission records a beacon");
        (uint256 at, uint256 wait) = _waitOf(va, c.newState);
        assertEq(wait, uint256(DELTA) + (T - 1) * TURN_SECONDS, "rule (A)'s wait from the stored t and delta");
        vm.warp(at + wait);
        vm.roll(block.number + 1);
        uint256 beaconIndex = va.recordBeacon();
        (, bytes32 nonce) = va.beacons(beaconIndex);
        c.echoNonce = nonce;
        _proveV040(c, attacker); // a second proof naming another prover
        vm.expectRevert(MockRiscZeroVerifier.VerificationFailed.selector);
        va.finalize(beaconIndex, c, SEAL);
        _proveV040(c, prover);
        vm.prank(attacker);
        va.finalize(beaconIndex, c, SEAL);
        assertEq(_checkpointRecord(va, 0).prover, prover);
        vb = saved;
    }

    function _copy(FerrataVault.Checkpoint memory c) internal pure returns (FerrataVault.Checkpoint memory) {
        return abi.decode(abi.encode(c), (FerrataVault.Checkpoint));
    }

    /// FerrataVaultV040's submission is FerrataVault's body with the prover: each of FerrataVault's other refusals holds
    /// there too, each with a valid proof of the checkpoint it refuses.
    function test_F1_v040SubmissionKeepsFerrataVaultsRefusals() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        FerrataVault.Checkpoint memory x = _copy(c);
        x.parentState = keccak256("F-1: not the final state");
        _proveV040(x, prover);
        vm.expectRevert(FerrataVault.ParentNotFinal.selector);
        vb.submitCandidate(x, prover, SEAL);
        x = _copy(c);
        x.echoNonce = bytes32(uint256(1));
        _proveV040(x, prover);
        vm.expectRevert(FerrataVault.EchoNonceNotZero.selector);
        vb.submitCandidate(x, prover, SEAL);
        x = _copy(c);
        x.nMin = N_MIN + 1;
        _proveV040(x, prover);
        vm.expectRevert(FerrataVault.WrongCommitteeFloor.selector);
        vb.submitCandidate(x, prover, SEAL);
        x = _copy(c);
        x.n = N_MIN - 1;
        _proveV040(x, prover);
        vm.expectRevert(FerrataVault.KeySetBelowFloor.selector);
        vb.submitCandidate(x, prover, SEAL);
        _proveV040(c, prover);
        vm.prank(watcher);
        vb.pauseCheckpoints();
        vm.expectRevert(FerrataVault.CheckpointsAreFrozen.selector);
        vb.submitCandidate(c, prover, SEAL);
    }

    /// @dev The candidate `c` names, as the getter returns it (one static tuple, decoded as FerrataVault's struct).
    function _assertCandidate(FerrataVault.Checkpoint memory c) internal view {
        (bool ok, bytes memory data) = address(vb).staticcall(abi.encodeCall(vb.candidates, (c.newState)));
        require(ok, "candidates getter");
        FerrataVault.Candidate memory got = abi.decode(data, (FerrataVault.Candidate));
        bytes memory words = _checkpointJournalBytes(_checkpointJournal(vb, LEZ_CONFIG_ID, c));
        assertEq(got.journalDigest, sha256(bytes.concat(words, bytes32(uint256(uint160(prover))))), "18 words' digest");
        assertEq(got.tipHash, c.tipHash);
        assertEq(got.tipId, c.tipId);
        assertEq(got.t, c.t);
        assertEq(got.submittedAt, block.timestamp);
        assertEq(got.deltaAtSubmit, DELTA_B);
        assertEq(got.epoch, 0);
        assertEq(got.prover, prover);
    }

    /// The candidate a V040 submission stores and the events it emits are FerrataVault's: its digest over the 18 words,
    /// tip, t, time, Δ at submission (the wait finalisation enforces), epoch and prover; the keyless clock restarts.
    function test_F1_v040CandidateRecordsItsWaitAndEmitsFerrataVaultsEvents() public {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(vb, ROOT, 0, false);
        _proveV040(c, prover);
        vm.warp(block.timestamp + 17);
        vm.expectEmit(true, true, false, true, address(vb));
        emit FerrataVault.CandidateSubmitted(
            c.newState,
            c.parentState,
            c.burnRoot,
            c.burnCount,
            c.importedLeafCount,
            c.sunset,
            DELTA_B,
            c.tipId,
            c.tipHash,
            c.n,
            c.t
        );
        vm.prank(relayer);
        vb.submitCandidate(c, prover, SEAL);
        _assertCandidate(c);
        assertEq(vb.keylessFrom(), block.timestamp, "the keyless-retirement clock restarts");
        vm.warp(block.timestamp + DELTA_B - 1);
        vm.expectRevert(FerrataVault.WaitNotOver.selector);
        vb.finalizeAttested(c);
        vm.warp(block.timestamp + 1);
        vm.expectEmit(true, true, false, true, address(vb));
        emit FerrataVault.CheckpointFinalized(
            0,
            c.newState,
            c.parentState,
            c.burnRoot,
            c.burnCount,
            c.importedLeafCount,
            c.sunset,
            c.tipId,
            c.tipHash,
            c.n,
            c.t
        );
        vb.finalizeAttested(c);
    }

    /// FerrataVault (v5), the vault of the release candidates' 17-word programs, is unchanged: the same steps pay the
    /// watcher there. F-1 is fixed for LEZ v0.4.0's programs and FerrataVaultV040 only.
    function test_F1_stillOpenOnTheV5Vault() public {
        FerrataVault v5 = new FerrataVault(_deploymentB(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        _setUpFees(v5);
        FerrataVault.Checkpoint memory c = _nextCheckpoint(v5, ROOT, 0, false);
        _proveCheckpoint(_checkpointJournal(v5, LEZ_CONFIG_ID, c));
        vm.prank(prover);
        v5.submitCandidate(c, SEAL);
        vm.startPrank(watcher);
        v5.cancelCandidate(c.newState);
        v5.submitCandidate(c, SEAL);
        vm.stopPrank();
        _finaliseAfterWait(v5, c);
        _releaseFrom(v5, keccak256("F-1 nullifier, v5"));
        assertEq(v5.owed(watcher, ETH), fee);
        assertEq(v5.owed(prover, ETH), 0);
    }
}
