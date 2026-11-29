// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {ReentrancyGuardTransient} from "@openzeppelin/contracts/utils/ReentrancyGuardTransient.sol";
import {Pausable} from "openzeppelin/contracts/utils/Pausable.sol";

import {FerrataRegistry} from "../src/FerrataRegistry.sol";
import {FerrataVault} from "../src/FerrataVault.sol";
import {FerrataVaultV040} from "../src/FerrataVaultV040.sol";
import {FerrataVaultV040Exits} from "../src/FerrataVaultV040Exits.sol";
import {IRiscZeroVerifier} from "../src/interfaces/IRiscZeroVerifier.sol";
import {ProverBindingTest} from "./ProverBinding.t.sol";
import {ReentrantRecipient} from "./mocks/MockRecipients.sol";
import {MockRiscZeroVerifier} from "./mocks/MockVerifiers.sol";
import {ReferenceMerkle} from "./utils/ReferenceMerkle.sol";
import {VaultTestBase} from "./utils/VaultTestBase.sol";

/// @notice RFP-022 R.4 option 1A (ADR 0064) on the mock verifier: FerrataVaultV040Exits's two exits after RISC Zero's
///         emergency stop. `releaseAfterStop` pays a burn under an accepted root from the release proof's private
///         witness, recomputed here from the written spec (bridge-core `encoding`), not with the vault's code;
///         `refundAfterStop` is `refund` without its stop check. Each exit path; the refusals (stop not tripped,
///         position not fixed, double exit, wrong owner and every other witness field); and normal operation unchanged
///         (both exits closed before the stop, `release` and `refund` as before, FerrataVaultV040's surface).
contract StopExitsTest is VaultTestBase {
    /// A burn on LEZ as the release program sees it: its leaf index, token, amount, the recipient COut binds, sOut, r.
    struct Burn {
        uint256 index;
        address token;
        uint8 denomIndex;
        address to;
        bytes32 sOut;
        bytes32 tag;
    }

    FerrataVaultV040Exits internal xv;
    address internal prover = makeAddr("checkpoint prover");
    uint256 internal checkpointFee = 1 ether / 500;
    Burn[] internal burns;

    function setUp() public virtual override {
        super.setUp();
        xv = new FerrataVaultV040Exits(_deploymentB(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        _registerDefaultTokens(xv);
        _setCheckpointFee(xv);
        _fund(xv);
        _addBurn(5, ETH, 1, recipient, "burn 5");
        _addBurn(6, ETH, 0, bob, "burn 6");
        _addBurn(7, address(usdc), 1, alice, "burn 7");
    }

    // ------------------------------------------------------------------------------------------------------------
    // Fixture: the burn tree, its witnesses, a V040 checkpoint
    // ------------------------------------------------------------------------------------------------------------

    /// @dev ETH's denomination 1 pays a checkpoint fee (credited to the root's prover), announced and in force.
    function _setCheckpointFee(FerrataVault v) internal {
        uint256[] memory zero = new uint256[](3);
        uint256[] memory fees = new uint256[](3);
        fees[1] = checkpointFee;
        vm.prank(admin);
        v.announceFees(ETH, zero, zero, fees);
        vm.warp(block.timestamp + FEE_NOTICE);
        v.applyFees(ETH);
    }

    /// @dev Escrow to release from: two deposits of each burnt denomination.
    function _fund(FerrataVault v) internal {
        for (uint256 i = 0; i < 2; i++) {
            _depositInto(v, alice, ETH, 1, keccak256(abi.encode("escrow ETH 1", i)));
            _depositInto(v, alice, ETH, 0, keccak256(abi.encode("escrow ETH 0", i)));
            _depositInto(v, alice, address(usdc), 1, keccak256(abi.encode("escrow USDC 1", i)));
        }
    }

    /// @dev Burn leaves at indices 0..: filler leaves below `index`, so each burn sits at its own index.
    function _addBurn(uint256 index, address token, uint8 denomIndex, address to, string memory seed) internal {
        burns.push(
            Burn({
                index: index,
                token: token,
                denomIndex: denomIndex,
                to: to,
                sOut: keccak256(abi.encode("sOut", seed)),
                tag: keccak256(abi.encode("r", seed))
            })
        );
    }

    /// COut = sha256("ferrata/Cout/v1" || sOut || evmChainId:u256 || vault:20 || recipient:20) (bridge-core encoding).
    function _cOut(bytes32 sOut, uint256 chainId, address v, address to) internal pure returns (bytes32) {
        return sha256(bytes.concat(bytes("ferrata/Cout/v1"), sOut, bytes32(chainId), bytes20(v), bytes20(to)));
    }

    /// Burn leaf = sha256(0x02 || sha256("ferrata/burn/leaf/v2") || configId || burnIndex:u64 || token:20 ||
    /// amount:u256 || COut || r), 189 bytes (bridge-core `burn_leaf_preimage`).
    function _burnLeaf(bytes32 configId, uint256 index, address token, uint256 amount, bytes32 cOut, bytes32 tag)
        internal
        pure
        returns (bytes32)
    {
        bytes memory pre = bytes.concat(
            bytes1(0x02),
            sha256(bytes("ferrata/burn/leaf/v2")),
            configId,
            bytes8(uint64(index)),
            bytes20(token),
            bytes32(amount),
            cOut,
            tag
        );
        assertEq(pre.length, 189);
        return sha256(pre);
    }

    /// NOut = sha256("ferrata/nf-out/v2" || sOut) (D13).
    function _nOut(bytes32 sOut) internal pure returns (bytes32) {
        return sha256(bytes.concat(bytes("ferrata/nf-out/v2"), sOut));
    }

    function _leafOf(FerrataVault v, Burn memory b) internal view returns (bytes32) {
        uint256 amount = _denomsOf(v, b.token)[b.denomIndex];
        return _burnLeaf(LEZ_CONFIG_ID, b.index, b.token, amount, _cOut(b.sOut, block.chainid, address(v), b.to), b.tag);
    }

    /// @dev The burn tree of `burns` on vault `v`: leaf i is burn i's leaf, other leaves are fillers.
    function _leaves(FerrataVault v) internal view returns (bytes32[] memory leaves) {
        uint256 n = 0;
        for (uint256 i = 0; i < burns.length; i++) {
            if (burns[i].index + 1 > n) n = burns[i].index + 1;
        }
        leaves = new bytes32[](n);
        for (uint256 i = 0; i < n; i++) {
            leaves[i] = keccak256(abi.encode("another burn leaf", i));
        }
        for (uint256 i = 0; i < burns.length; i++) {
            leaves[burns[i].index] = _leafOf(v, burns[i]);
        }
    }

    function _root(FerrataVault v) internal view returns (bytes32) {
        return ReferenceMerkle.root(_leaves(v));
    }

    /// @dev abi.encode(uint256 burnIndex, bytes32[32] siblings, bytes32 sOut, bytes32 r).
    function _witness(FerrataVault v, uint256 i) internal view returns (bytes memory) {
        Burn memory b = burns[i];
        bytes32[] memory siblings = ReferenceMerkle.path(_leaves(v), b.index);
        bytes32[32] memory path;
        for (uint256 h = 0; h < 32; h++) {
            path[h] = siblings[h];
        }
        return abi.encode(b.index, path, b.sOut, b.tag);
    }

    function _requestFor(FerrataVault v, uint256 i) internal view returns (FerrataVault.ReleaseRequest memory) {
        Burn memory b = burns[i];
        return _request(b.token, b.denomIndex, b.to, _root(v), _nOut(b.sOut));
    }

    /// @dev The 18-word journal of a v0.4.0 checkpoint proof for vault `v`: FerrataVault's 17 words, then the prover.
    function _proveV040(FerrataVault v, FerrataVault.Checkpoint memory c, address p) internal {
        bytes memory words = _checkpointJournalBytes(_checkpointJournal(v, LEZ_CONFIG_ID, c));
        verifier.accept(CHECKPOINT_IMAGE_ID, sha256(bytes.concat(words, bytes32(uint256(uint160(p))))));
    }

    /// @dev Accepts `burnRoot` on `v` through FerrataVaultV040's submission and the deployment's rule; returns the
    ///      index.
    function _acceptOn(FerrataVaultV040Exits v, bytes32 burnRoot, uint64 imported, bool sunset)
        internal
        returns (uint256)
    {
        FerrataVault.Checkpoint memory c = _nextCheckpoint(v, burnRoot, imported, sunset);
        _proveV040(v, c, prover);
        vm.prank(relayer);
        v.submitCandidate(c, prover, SEAL);
        (uint256 at, uint256 wait) = _waitOf(v, c.newState);
        vm.warp(at + wait);
        if (v.mode() == FerrataVault.Mode.B) {
            v.finalizeAttested(c);
        } else {
            vm.roll(block.number + 1);
            uint256 beaconIndex = v.recordBeacon();
            (, bytes32 nonce) = v.beacons(beaconIndex);
            c.echoNonce = nonce;
            _proveV040(v, c, prover);
            v.finalize(beaconIndex, c, SEAL);
        }
        return v.checkpointCount() - 1;
    }

    function _accept(bytes32 burnRoot) internal returns (uint256) {
        return _acceptOn(xv, burnRoot, xv.finalImportedLeafCount(), xv.finalSunset());
    }

    function _stop() internal {
        vm.prank(freezer);
        estop.estop();
        assertTrue(estop.paused());
    }

    /// @dev The first second the root's checkpoint can no longer be revoked.
    function _irrevocableAt(FerrataVault v, bytes32 burnRoot) internal view returns (uint256) {
        (, uint256 finalizedAt) = v.burnRootStatus(burnRoot);
        return finalizedAt + REVOKE_WINDOW + 1;
    }

    function _exitRelease(FerrataVault.ReleaseRequest memory r, bytes memory w) internal {
        vm.prank(relayer);
        xv.releaseAfterStop(r, w);
    }

    function _expectExitRevert(FerrataVault.ReleaseRequest memory r, bytes memory w, bytes4 selector) internal {
        vm.prank(relayer);
        vm.expectRevert(selector);
        xv.releaseAfterStop(r, w);
    }

    // ------------------------------------------------------------------------------------------------------------
    // releaseAfterStop: the exit path
    // ------------------------------------------------------------------------------------------------------------

    /// After the stop, a burn under a root accepted before it is released from its witness: the recipient COut names
    /// is paid the denomination less the checkpoint fee, the root's prover is credited that fee, escrow falls by the
    /// denomination, NOut is used, and `Release` is the event `release` emits. A second exit is refused.
    function test_exits_release_afterTheStopPaysTheRecipientOnce() public {
        bytes32 root = _root(xv);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));

        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        uint256 before = recipient.balance;
        uint256 escrowBefore = xv.escrowed(ETH);
        vm.expectEmit(address(xv));
        emit FerrataVault.Release(r.nullifier, ETH, recipient, 1 ether, relayer, 0, root);
        _exitRelease(r, _witness(xv, 0));
        assertEq(recipient.balance - before, 1 ether - checkpointFee, "denomination less the checkpoint fee");
        assertEq(xv.owed(prover, ETH), checkpointFee, "the root's prover is credited, as by release");
        assertEq(escrowBefore - xv.escrowed(ETH), 1 ether);
        assertTrue(xv.nullifierUsed(r.nullifier));

        _expectExitRevert(r, _witness(xv, 0), FerrataVault.NullifierAlreadyUsed.selector);

        // The other two burns of the same root, an ETH and an ERC-20 one.
        uint256 bobBefore = bob.balance;
        _exitRelease(_requestFor(xv, 1), _witness(xv, 1));
        assertEq(bob.balance - bobBefore, 0.1 ether);
        _exitRelease(_requestFor(xv, 2), _witness(xv, 2));
        assertEq(usdc.balanceOf(alice), 1000e6);
    }

    /// The same exit under rule (A): the root was finalised with the candidate's beacon and a second proof.
    function test_exits_release_ruleA() public {
        FerrataVaultV040Exits va =
            new FerrataVaultV040Exits(_deployment(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        _registerDefaultTokens(va);
        _fund(va);
        bytes32 root = _root(va);
        _acceptOn(va, root, 0, false);
        assertEq(_checkpointRecord(va, 0).prover, prover);
        _stop();
        vm.warp(_irrevocableAt(va, root));
        uint256 before = recipient.balance;
        va.releaseAfterStop(_requestFor(va, 0), _witness(va, 0));
        assertEq(recipient.balance - before, 1 ether);
    }

    /// A burn paid by its proof before the stop is not paid again by its witness after it: both use NOut.
    function test_exits_release_aBurnReleasedByItsProofIsNotPaidAgain() public {
        bytes32 root = _root(xv);
        _accept(root);
        vm.warp(_irrevocableAt(xv, root));
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        ReleaseJournal memory j = _releaseJournal(r);
        j.vault = address(xv);
        j.amount = 1 ether;
        _proveRelease(j);
        vm.prank(relayer);
        xv.release(r, SEAL);
        _stop();
        _expectExitRevert(r, _witness(xv, 0), FerrataVault.NullifierAlreadyUsed.selector);
    }

    /// Anyone may send the exit; a copy of a pending one (the witness is public in the mempool) pays the same recipient
    /// the same amount and its sender nothing. A copy that names a relay fee is refused, so none can be taken.
    function test_exits_release_aCopiedWitnessPaysTheSameRecipientAndNoFee() public {
        bytes32 root = _root(xv);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        bytes memory w = _witness(xv, 0);
        address copier = makeAddr("front-runner");

        FerrataVault.ReleaseRequest memory withFee = _copyRequest(r);
        withFee.relayer = copier;
        withFee.relayFee = _relayFee(ETH, 1);
        vm.prank(copier);
        vm.expectRevert(FerrataVault.InvalidRelayFee.selector);
        xv.releaseAfterStop(withFee, w);

        uint256 before = recipient.balance;
        FerrataVault.ReleaseRequest memory copied = _copyRequest(r);
        copied.relayer = copier;
        vm.prank(copier);
        xv.releaseAfterStop(copied, w);
        assertEq(recipient.balance - before, 1 ether - checkpointFee);
        assertEq(copier.balance, 0);
        assertEq(xv.owed(copier, ETH), 0);
        _expectExitRevert(r, w, FerrataVault.NullifierAlreadyUsed.selector);
    }

    /// Residual (ADR 0064): every later burn root holds every earlier burn and the burn tree is public, so a copy of a
    /// pending exit can name a later accepted, irrevocable root with the leaf's path in it. The recipient is paid the
    /// same amount; the checkpoint fee goes to that root's prover; the original transaction then fails as a replay.
    function test_exits_release_residual_aCopyCanNameALaterRootHoldingTheLeaf() public {
        bytes32 root1 = _root(xv);
        _accept(root1);
        bytes memory underRoot1 = _witness(xv, 0);
        _addBurn(9, ETH, 0, bob, "a later burn");
        bytes32 root2 = _root(xv);
        bytes memory underRoot2 = _witness(xv, 0);
        assertTrue(keccak256(underRoot1) != keccak256(underRoot2), "another path");
        address laterProver = makeAddr("the later root's prover");
        FerrataVault.Checkpoint memory c = _nextCheckpoint(xv, root2, xv.finalImportedLeafCount(), xv.finalSunset());
        _proveV040(xv, c, laterProver);
        xv.submitCandidate(c, laterProver, SEAL);
        (uint256 at, uint256 wait) = _waitOf(xv, c.newState);
        vm.warp(at + wait);
        xv.finalizeAttested(c);
        _stop();
        vm.warp(_irrevocableAt(xv, root2));

        FerrataVault.ReleaseRequest memory mine = _request(ETH, 1, recipient, root1, _nOut(burns[0].sOut));
        FerrataVault.ReleaseRequest memory copy = _copyRequest(mine);
        copy.burnRoot = root2;
        uint256 before = recipient.balance;
        vm.prank(makeAddr("copier"));
        xv.releaseAfterStop(copy, underRoot2);
        assertEq(recipient.balance - before, 1 ether - checkpointFee, "the recipient is paid the same");
        assertEq(xv.owed(laterProver, ETH), checkpointFee, "the fee follows the root named");
        assertEq(xv.owed(prover, ETH), 0);
        _expectExitRevert(mine, underRoot1, FerrataVault.NullifierAlreadyUsed.selector);
    }

    /// The payout goes through the vault's reentrancy guard: a recipient that re-enters an exit while it is paid
    /// is refused (and still receives its own payment).
    function test_exits_release_reentrancyIsRefused() public {
        ReentrantRecipient hook = new ReentrantRecipient();
        burns[0].to = address(hook);
        bytes32 root = _root(xv);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        hook.setHook(address(xv), abi.encodeCall(xv.releaseAfterStop, (_requestFor(xv, 1), _witness(xv, 1))));
        _exitRelease(_requestFor(xv, 0), _witness(xv, 0));
        assertTrue(hook.hookCalled());
        assertFalse(hook.hookSucceeded());
        assertEq(bytes4(hook.hookReturnData()), ReentrancyGuardTransient.ReentrancyGuardReentrantCall.selector);
        assertEq(address(hook).balance, 1 ether - checkpointFee);
        assertFalse(xv.nullifierUsed(_nOut(burns[1].sOut)));
    }

    // ------------------------------------------------------------------------------------------------------------
    // releaseAfterStop: refusals
    // ------------------------------------------------------------------------------------------------------------

    /// Normal operation is unchanged: before the stop the exit is closed and `release` pays against its proof; after
    /// the stop `release` is refused by the stop, as in FerrataVaultV040.
    function test_exits_release_closedBeforeTheStop() public {
        bytes32 root = _root(xv);
        _accept(root);
        vm.warp(_irrevocableAt(xv, root));
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        _expectExitRevert(r, _witness(xv, 0), FerrataVaultV040Exits.VerifierNotStopped.selector);

        FerrataVault.ReleaseRequest memory other = _requestFor(xv, 1);
        ReleaseJournal memory j = _releaseJournal(other);
        j.vault = address(xv);
        j.amount = 0.1 ether;
        _proveRelease(j);
        uint256 before = bob.balance;
        vm.prank(relayer);
        xv.release(other, SEAL);
        assertEq(bob.balance - before, 0.1 ether);

        _stop();
        ReleaseJournal memory k = _releaseJournal(r);
        k.vault = address(xv);
        k.amount = 1 ether;
        _proveRelease(k);
        vm.expectRevert(Pausable.EnforcedPause.selector);
        xv.release(r, SEAL);
    }

    /// A root's checkpoint must be past its revocation window, even where the token's release delay is shorter: at
    /// its last revocable second the exit is refused, a second later it pays. A root revoked after the stop (inside its
    /// window) is no longer accepted, and neither is a root that was never finalised.
    function test_exits_release_onlyAgainstAFixedRoot() public {
        bytes32 root = _root(xv);
        uint256 index = _accept(root);
        _stop();
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        bytes memory w = _witness(xv, 0);
        assertEq(xv.releaseDelayFor(ETH, index), 0, "the token's release delay has passed");
        _expectExitRevert(r, w, FerrataRegistry.RootStillRevocable.selector);
        vm.warp(_irrevocableAt(xv, root) - 1);
        _expectExitRevert(r, w, FerrataRegistry.RootStillRevocable.selector);
        vm.warp(_irrevocableAt(xv, root));
        _exitRelease(r, w);
    }

    /// A root revoked after the stop (inside its window) is no longer accepted, and neither is a root never finalised:
    /// its candidate, submitted before the stop, cannot be finalised after it.
    function test_exits_release_aRevokedOrUnfinalisedRootIsRefused() public {
        bytes32 root = _root(xv);
        uint256 index = _accept(root);
        _stop();
        vm.prank(freezer);
        xv.revokeFrom(index);
        vm.warp(_irrevocableAt(xv, root) + 1);
        _expectExitRevert(_requestFor(xv, 0), _witness(xv, 0), FerrataVault.BurnRootNotAccepted.selector);

        bytes32 other = keccak256("a root submitted before the stop");
        FerrataVault.Checkpoint memory c = _nextCheckpoint(xv, other, 0, false);
        _proveV040(xv, c, prover);
        vm.expectRevert(Pausable.EnforcedPause.selector);
        xv.submitCandidate(c, prover, SEAL); // after the stop nothing is submitted
    }

    function test_exits_release_aCandidateSubmittedBeforeTheStopIsNeverFinalised() public {
        bytes32 root = _root(xv);
        FerrataVault.Checkpoint memory c = _nextCheckpoint(xv, root, 0, false);
        _proveV040(xv, c, prover);
        xv.submitCandidate(c, prover, SEAL);
        _stop();
        (uint256 at, uint256 wait) = _waitOf(xv, c.newState);
        vm.warp(at + wait + REVOKE_WINDOW + 1);
        vm.expectRevert(FerrataVault.VerifierStopped.selector);
        xv.finalizeAttested(c);
        _expectExitRevert(_requestFor(xv, 0), _witness(xv, 0), FerrataVault.BurnRootNotAccepted.selector);
    }

    /// The wrong owner: a recipient other than the one COut binds. And every other field of the request or witness
    /// that the leaf, its path or NOut binds: token, denomination, burn index, r, a sibling, sOut, the nullifier, an
    /// index of 2**32 or more, a witness of another length.
    function test_exits_release_everyBoundFieldIsChecked() public {
        bytes32 root = _root(xv);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        bytes memory w = _witness(xv, 0);
        bytes4 badPath = FerrataVault.InvalidMerklePath.selector;

        FerrataVault.ReleaseRequest memory x = _copyRequest(r);
        x.recipient = bob; // the wrong owner
        _expectExitRevert(x, w, badPath);
        x = _copyRequest(r);
        x.token = address(usdc); // escrowed, so the leaf is what refuses it
        _expectExitRevert(x, w, badPath);
        x = _copyRequest(r);
        x.denomIndex = 0;
        _expectExitRevert(x, w, badPath);

        (uint256 index, bytes32[32] memory siblings, bytes32 sOut, bytes32 tag) =
            abi.decode(w, (uint256, bytes32[32], bytes32, bytes32));
        _expectExitRevert(r, abi.encode(index + 1, siblings, sOut, tag), badPath);
        _expectExitRevert(r, abi.encode(index ^ (1 << 20), siblings, sOut, tag), badPath);
        _expectExitRevert(r, abi.encode(index + (1 << 32), siblings, sOut, tag), badPath);
        // index + 2**64: the same leaf (it takes 64 bits) and the same path bits, refused by the index bound only.
        _expectExitRevert(r, abi.encode(index + (1 << 64), siblings, sOut, tag), badPath);
        _expectExitRevert(r, abi.encode(index, siblings, sOut, bytes32(uint256(tag) ^ 1)), badPath);
        bytes32[32] memory bent = siblings;
        bent[31] = bytes32(uint256(bent[31]) ^ 1);
        _expectExitRevert(r, abi.encode(index, bent, sOut, tag), badPath);

        // Another sOut: its NOut is not the request's; with the request's nullifier changed to match, COut is wrong.
        bytes32 otherS = keccak256("another sOut");
        _expectExitRevert(r, abi.encode(index, siblings, otherS, tag), FerrataRegistry.NullifierMismatch.selector);
        x = _copyRequest(r);
        x.nullifier = _nOut(otherS);
        _expectExitRevert(x, abi.encode(index, siblings, otherS, tag), badPath);
        // The right witness with another nullifier (one that was never used): refused, so a burn cannot be paid twice.
        x = _copyRequest(r);
        x.nullifier = keccak256("a fresh nullifier");
        _expectExitRevert(x, w, FerrataRegistry.NullifierMismatch.selector);

        bytes memory shortW = new bytes(w.length - 1);
        for (uint256 i = 0; i < shortW.length; i++) {
            shortW[i] = w[i];
        }
        _expectExitRevert(r, shortW, badPath);
        _expectExitRevert(r, bytes.concat(w, bytes1(0)), badPath);

        _exitRelease(r, w); // and the unmodified exit still pays
    }

    /// The release program takes 32 direction bits and requires them to equal the leaf's 64-bit index, so a leaf whose
    /// index is 2**32 or more never verifies. Here such a leaf is put in a (forged) accepted root at position 5, whose
    /// path folds with the index's low 32 bits: only the index bound refuses it.
    function test_exits_release_anIndexOf2To32OrMoreIsRefusedEvenUnderARootThatHasIt() public {
        Burn memory b = burns[0];
        uint256 wide = b.index + (1 << 32);
        bytes32[] memory leaves = _leaves(xv);
        leaves[b.index] =
            _burnLeaf(LEZ_CONFIG_ID, wide, ETH, 1 ether, _cOut(b.sOut, block.chainid, address(xv), b.to), b.tag);
        bytes32 root = ReferenceMerkle.root(leaves);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        bytes32[] memory s = ReferenceMerkle.path(leaves, b.index);
        bytes32[32] memory path;
        for (uint256 h = 0; h < 32; h++) {
            path[h] = s[h];
        }
        assertEq(ReferenceMerkle.rootFromPath(leaves[b.index], wide & 0xffffffff, s), root, "the path itself folds");
        FerrataVault.ReleaseRequest memory r = _request(ETH, 1, b.to, root, _nOut(b.sOut));
        _expectExitRevert(r, abi.encode(wide, path, b.sOut, b.tag), FerrataVault.InvalidMerklePath.selector);
    }

    /// COut binds the chain and the vault: a burn made out to another vault (or chain) is not released here.
    function test_exits_release_aBurnForAnotherVaultOrChainIsRefused() public {
        Burn memory b = burns[0];
        bytes32[] memory leaves = _leaves(xv);
        leaves[b.index] =
            _burnLeaf(LEZ_CONFIG_ID, b.index, ETH, 1 ether, _cOut(b.sOut, block.chainid, address(vault), b.to), b.tag);
        leaves[6] = _burnLeaf(LEZ_CONFIG_ID, 6, ETH, 1 ether, _cOut(b.sOut, 1, address(xv), b.to), b.tag);
        bytes32 root = ReferenceMerkle.root(leaves);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        bytes32[32] memory path;
        bytes32[] memory s = ReferenceMerkle.path(leaves, b.index);
        for (uint256 h = 0; h < 32; h++) {
            path[h] = s[h];
        }
        FerrataVault.ReleaseRequest memory r = _request(ETH, 1, b.to, root, _nOut(b.sOut));
        _expectExitRevert(r, abi.encode(b.index, path, b.sOut, b.tag), FerrataVault.InvalidMerklePath.selector);
        s = ReferenceMerkle.path(leaves, 6);
        for (uint256 h = 0; h < 32; h++) {
            path[h] = s[h];
        }
        _expectExitRevert(r, abi.encode(uint256(6), path, b.sOut, b.tag), FerrataVault.InvalidMerklePath.selector);
    }

    /// The freeze authority's freezes and the admin's caps hold the exit as they hold `release`.
    function test_exits_release_freezesAndCapsStillApply() public {
        bytes32 root = _root(xv);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        bytes memory w = _witness(xv, 0);

        vm.prank(freezer);
        xv.setReleasesFrozen(true);
        _expectExitRevert(r, w, FerrataVault.ReleasesAreFrozen.selector);
        vm.prank(freezer);
        xv.setReleasesFrozen(false);
        vm.prank(freezer);
        xv.setTokenReleasesFrozen(ETH, true);
        _expectExitRevert(r, w, FerrataVault.TokenReleasesAreFrozen.selector);
        vm.prank(freezer);
        xv.setTokenReleasesFrozen(ETH, false);

        vm.prank(admin);
        xv.setTokenCap(ETH, FerrataVault.Direction.Release, 0.5 ether, 0);
        _expectExitRevert(r, w, FerrataVault.TokenReleaseCapExceeded.selector);
        vm.prank(admin);
        xv.setTokenCap(ETH, FerrataVault.Direction.Release, UNLIMITED, 0);
        _exitRelease(r, w);
    }

    /// Any burn index below 2**32, every direction bit exercised: a tree whose only burn sits at `index` (the other
    /// leaves empty, so its siblings are the empty subtrees), built with the reference tree, not the vault's code.
    function testFuzz_exits_release_anyIndexOfASparseTree(uint32 index, bytes32 sOut, bytes32 tag, address to) public {
        vm.assume(to != address(0) && to.code.length == 0 && uint160(to) > 0xffff);
        bytes32 leaf = _burnLeaf(LEZ_CONFIG_ID, index, ETH, 0.1 ether, _cOut(sOut, block.chainid, address(xv), to), tag);
        bytes32[] memory zeros = ReferenceMerkle.zeroHashes();
        bytes32[] memory siblings = new bytes32[](32);
        bytes32[32] memory path;
        for (uint256 h = 0; h < 32; h++) {
            siblings[h] = zeros[h];
            path[h] = zeros[h];
        }
        bytes32 root = ReferenceMerkle.rootFromPath(leaf, index, siblings);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        FerrataVault.ReleaseRequest memory r = _request(ETH, 0, to, root, _nOut(sOut));
        // The same leaf claimed at another index (its lowest set direction bit cleared, or bit 0 set) is refused.
        uint256 other = index == 0 ? 1 : uint256(index) & (uint256(index) - 1);
        _expectExitRevert(r, abi.encode(other, path, sOut, tag), FerrataVault.InvalidMerklePath.selector);
        uint256 before = to.balance;
        _exitRelease(r, abi.encode(uint256(index), path, sOut, tag));
        assertEq(to.balance - before, 0.1 ether);
        _expectExitRevert(r, abi.encode(uint256(index), path, sOut, tag), FerrataVault.NullifierAlreadyUsed.selector);
    }

    /// Flipping any bit pattern of any byte of a valid witness makes the exit refuse it.
    function testFuzz_exits_release_anyAlteredWitnessByteIsRefused(uint16 position, uint8 mask) public {
        vm.assume(mask != 0);
        bytes32 root = _root(xv);
        _accept(root);
        _stop();
        vm.warp(_irrevocableAt(xv, root));
        bytes memory w = _witness(xv, 0);
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0); // before the prank: it calls the vault
        uint256 at = uint256(position) % w.length;
        w[at] = w[at] ^ bytes1(mask);
        vm.prank(relayer);
        vm.expectRevert();
        xv.releaseAfterStop(r, w);
        assertFalse(xv.nullifierUsed(_nOut(burns[0].sOut)));
    }

    /// The rest of `release`'s checks hold too, each before the witness is looked at: a release delay equal to the
    /// revocation window (whose last second is never a release second), an unregistered token, escrow short of the
    /// denomination, an out-of-range denomination, a zero recipient, and the global release bucket.
    function test_exits_release_theRestOfReleasesChecks() public {
        vm.prank(admin);
        xv.setReleaseDelay(ETH, REVOKE_WINDOW);
        bytes32 root = _root(xv);
        _accept(root);
        _stop();
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        bytes memory w = _witness(xv, 0);
        vm.warp(_irrevocableAt(xv, root) - 1);
        _expectExitRevert(r, w, FerrataVault.ReleaseDelayNotElapsed.selector);
        vm.warp(_irrevocableAt(xv, root));

        FerrataVault.ReleaseRequest memory x = _copyRequest(r);
        x.token = address(0xBEEF);
        _expectExitRevert(x, w, FerrataVault.TokenNotRegistered.selector);
        x = _copyRequest(r);
        x.denomIndex = 2; // 10 ETH: more than the ETH escrow
        _expectExitRevert(x, w, FerrataVault.InsufficientEscrow.selector);
        x = _copyRequest(r);
        x.denomIndex = 3; // ETH has three denominations
        _expectExitRevert(x, w, FerrataVault.InvalidDenominationIndex.selector);
        x = _copyRequest(r);
        x.recipient = address(0);
        _expectExitRevert(x, w, FerrataVault.ZeroRecipient.selector);

        vm.prank(admin);
        xv.setGlobalCap(FerrataVault.Direction.Release, 1, 0);
        _expectExitRevert(r, w, FerrataVault.GlobalReleaseCapExceeded.selector);
        vm.prank(admin);
        xv.setGlobalCap(FerrataVault.Direction.Release, UNLIMITED, 0);
        _exitRelease(r, w);
    }

    // ------------------------------------------------------------------------------------------------------------
    // refundAfterStop
    // ------------------------------------------------------------------------------------------------------------

    /// @dev Leaves 0..5 are the fixture's escrow deposits (all imported); leaf 6 (bob, 0.1 ETH) never is. Retires and
    ///      finalises a sunset checkpoint with importedLeafCount 6. Returns bob's leaf path.
    function _sunsetWithBobOutside() internal returns (bytes32[32] memory path) {
        bytes32[] memory leaves = new bytes32[](7);
        for (uint256 i = 0; i < 2; i++) {
            leaves[3 * i] = _leafHash(uint64(3 * i), alice, ETH, 1 ether, keccak256(abi.encode("escrow ETH 1", i)));
            leaves[3 * i + 1] =
                _leafHash(uint64(3 * i + 1), alice, ETH, 0.1 ether, keccak256(abi.encode("escrow ETH 0", i)));
            leaves[3 * i + 2] =
                _leafHash(uint64(3 * i + 2), alice, address(usdc), 1000e6, keccak256(abi.encode("escrow USDC 1", i)));
        }
        _depositInto(xv, bob, ETH, 0, keccak256("bob, never imported"));
        leaves[6] = _leafHash(6, bob, ETH, 0.1 ether, keccak256("bob, never imported"));
        assertEq(ReferenceMerkle.root(leaves), xv.depositRoot());
        vm.prank(freezer);
        xv.retire();
        _acceptOn(xv, keccak256("sunset root"), 6, true);
        bytes32[] memory s = ReferenceMerkle.path(leaves, 6);
        for (uint256 h = 0; h < 32; h++) {
            path[h] = s[h];
        }
    }

    function _bobRefundOpensAt() internal view returns (uint256) {
        return xv.sunsetFinalizedAt() + REVOKE_WINDOW + 1;
    }

    /// After the stop, a never-imported deposit is refunded to the depositor its leaf names, once: the boundary was
    /// fixed before the stop. `refund` itself is still refused after the stop.
    function test_exits_refund_afterTheStopPaysTheDepositorOnce() public {
        bytes32[32] memory path = _sunsetWithBobOutside();
        _stop();
        vm.warp(_bobRefundOpensAt());
        vm.expectRevert(FerrataVault.VerifierStopped.selector);
        xv.refund(6, bob, ETH, 0, keccak256("bob, never imported"), path);

        uint256 escrowBefore = xv.escrowed(ETH);
        uint256 before = bob.balance;
        uint256 amount = 0.1 ether + _relayFee(ETH, 0);
        vm.expectEmit(address(xv));
        emit FerrataVault.Refund(6, bob, ETH, amount);
        vm.prank(relayer);
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
        assertEq(bob.balance - before, amount, "the leaf's escrow: denomination and relay fee");
        assertEq(escrowBefore - xv.escrowed(ETH), amount);
        assertTrue(xv.refunded(6));

        vm.expectRevert(FerrataVault.AlreadyRefunded.selector);
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
    }

    /// Normal operation is unchanged: before the stop `refundAfterStop` is closed and `refund` pays.
    function test_exits_refund_closedBeforeTheStop() public {
        bytes32[32] memory path = _sunsetWithBobOutside();
        vm.warp(_bobRefundOpensAt());
        vm.expectRevert(FerrataVaultV040Exits.VerifierNotStopped.selector);
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
        uint256 before = bob.balance;
        xv.refund(6, bob, ETH, 0, keccak256("bob, never imported"), path);
        assertEq(bob.balance - before, 0.1 ether + _relayFee(ETH, 0));
        _stop();
        vm.expectRevert(FerrataVault.AlreadyRefunded.selector);
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
    }

    /// No boundary fixed before the stop, no refund: the sunset candidate submitted before the stop cannot be
    /// finalised after it, and no new one can be submitted.
    function test_exits_refund_noSunsetFixedBeforeTheStop() public {
        _depositInto(xv, bob, ETH, 0, keccak256("bob, never imported"));
        vm.prank(freezer);
        xv.retire();
        FerrataVault.Checkpoint memory c = _nextCheckpoint(xv, keccak256("sunset root"), 6, true);
        _proveV040(xv, c, prover);
        xv.submitCandidate(c, prover, SEAL);
        _stop();
        (uint256 at, uint256 wait) = _waitOf(xv, c.newState);
        vm.warp(at + wait);
        vm.expectRevert(FerrataVault.VerifierStopped.selector);
        xv.finalizeAttested(c);
        FerrataVault.Checkpoint memory fresh = _nextCheckpoint(xv, keccak256("another sunset root"), 6, true);
        _proveV040(xv, fresh, prover);
        vm.expectRevert(Pausable.EnforcedPause.selector);
        xv.submitCandidate(fresh, prover, SEAL);

        vm.warp(block.timestamp + 365 days);
        bytes32[32] memory path;
        vm.expectRevert(FerrataVault.NotRefundable.selector);
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
    }

    /// The rest of `refund`'s refusals hold: before the sunset's revocation window has passed, an imported leaf, a
    /// wrong depositor (the wrong owner), a wrong or out-of-range denomination, an unregistered token, an unknown leaf,
    /// the global release freeze, escrow short of the refund, and both release buckets (the token's and the global
    /// one).
    function test_exits_refund_refusals() public {
        bytes32[32] memory path = _sunsetWithBobOutside();
        _stop();
        bytes32 c6 = keccak256("bob, never imported");
        vm.warp(_bobRefundOpensAt() - 1);
        vm.expectRevert(FerrataVault.RefundNotYetOpen.selector);
        xv.refundAfterStop(6, bob, ETH, 0, c6, path);
        vm.warp(_bobRefundOpensAt());

        vm.expectRevert(FerrataVault.NotRefundable.selector);
        xv.refundAfterStop(5, alice, address(usdc), 1, keccak256(abi.encode("escrow USDC 1", uint256(1))), path);
        vm.expectRevert(FerrataVault.InvalidMerklePath.selector);
        xv.refundAfterStop(6, alice, ETH, 0, c6, path); // the wrong owner
        vm.expectRevert(FerrataVault.InvalidMerklePath.selector);
        xv.refundAfterStop(6, bob, ETH, 1, c6, path);
        vm.expectRevert(FerrataVault.UnknownLeaf.selector);
        xv.refundAfterStop(7, bob, ETH, 0, c6, path);
        vm.expectRevert(FerrataVault.InvalidDenominationIndex.selector);
        xv.refundAfterStop(6, bob, ETH, 3, c6, path);
        vm.expectRevert(FerrataVault.TokenNotRegistered.selector);
        xv.refundAfterStop(6, bob, address(0xBEEF), 0, c6, path);

        vm.prank(freezer);
        xv.setReleasesFrozen(true);
        vm.expectRevert(FerrataVault.ReleasesAreFrozen.selector);
        xv.refundAfterStop(6, bob, ETH, 0, c6, path);
        vm.prank(freezer);
        xv.setReleasesFrozen(false);

        vm.prank(admin);
        xv.setTokenCap(ETH, FerrataVault.Direction.Release, 0.05 ether, 0);
        vm.expectRevert(FerrataVault.TokenReleaseCapExceeded.selector);
        xv.refundAfterStop(6, bob, ETH, 0, c6, path);
        vm.prank(admin);
        xv.setTokenCap(ETH, FerrataVault.Direction.Release, UNLIMITED, 0);
        vm.prank(admin);
        xv.setGlobalCap(FerrataVault.Direction.Release, 1, 0);
        vm.expectRevert(FerrataVault.GlobalReleaseCapExceeded.selector);
        xv.refundAfterStop(6, bob, ETH, 0, c6, path);
        vm.prank(admin);
        xv.setGlobalCap(FerrataVault.Direction.Release, UNLIMITED, 0);

        // Escrow short of the refund, as forged burns released after the stop could leave it: escrowed[ETH] (slot 57).
        bytes32 escrowSlot = keccak256(abi.encode(ETH, uint256(57)));
        uint256 escrow = xv.escrowed(ETH);
        vm.store(address(xv), escrowSlot, bytes32(uint256(0.1 ether)));
        vm.expectRevert(FerrataVault.InsufficientEscrow.selector);
        xv.refundAfterStop(6, bob, ETH, 0, c6, path);
        vm.store(address(xv), escrowSlot, bytes32(escrow));
        xv.refundAfterStop(6, bob, ETH, 0, c6, path);
    }

    /// The refund's payout runs under the vault's reentrancy guard too: a depositor that re-enters `refundAfterStop`
    /// for its second never-imported leaf while its first is paid is refused, and keeps its first refund.
    function test_exits_refund_reentrancyIsRefused() public {
        ReentrantRecipient hook = new ReentrantRecipient();
        bytes32[] memory leaves = new bytes32[](8);
        for (uint256 i = 0; i < 2; i++) {
            leaves[3 * i] = _leafHash(uint64(3 * i), alice, ETH, 1 ether, keccak256(abi.encode("escrow ETH 1", i)));
            leaves[3 * i + 1] =
                _leafHash(uint64(3 * i + 1), alice, ETH, 0.1 ether, keccak256(abi.encode("escrow ETH 0", i)));
            leaves[3 * i + 2] =
                _leafHash(uint64(3 * i + 2), alice, address(usdc), 1000e6, keccak256(abi.encode("escrow USDC 1", i)));
        }
        uint256 total = _depositTotal(xv, ETH, 0);
        vm.deal(address(hook), 2 * total);
        for (uint64 j = 0; j < 2; j++) {
            bytes32 commitment = keccak256(abi.encode("hook, never imported", j));
            vm.prank(address(hook));
            xv.depositETH{value: total}(0, commitment, j);
            leaves[6 + j] = _leafHash(6 + j, address(hook), ETH, 0.1 ether, commitment);
        }
        assertEq(ReferenceMerkle.root(leaves), xv.depositRoot());
        vm.prank(freezer);
        xv.retire();
        _acceptOn(xv, keccak256("sunset root"), 6, true);
        _stop();
        vm.warp(xv.sunsetFinalizedAt() + REVOKE_WINDOW + 1);
        bytes32[32][2] memory paths;
        for (uint256 j = 0; j < 2; j++) {
            bytes32[] memory s = ReferenceMerkle.path(leaves, 6 + j);
            for (uint256 h = 0; h < 32; h++) {
                paths[j][h] = s[h];
            }
        }
        hook.setHook(
            address(xv),
            abi.encodeCall(
                xv.refundAfterStop,
                (7, address(hook), ETH, 0, keccak256(abi.encode("hook, never imported", uint64(1))), paths[1])
            )
        );
        uint256 amount = 0.1 ether + _relayFee(ETH, 0);
        xv.refundAfterStop(6, address(hook), ETH, 0, keccak256(abi.encode("hook, never imported", uint64(0))), paths[0]);
        assertTrue(hook.hookCalled());
        assertFalse(hook.hookSucceeded());
        assertEq(bytes4(hook.hookReturnData()), ReentrancyGuardTransient.ReentrancyGuardReentrantCall.selector);
        assertEq(address(hook).balance, amount);
        assertTrue(xv.refunded(6));
        assertFalse(xv.refunded(7));
    }

    /// A sunset checkpoint the freeze authority revokes after the stop (inside its window) clears the boundary, and
    /// nothing can set it again.
    function test_exits_refund_aSunsetRevokedAfterTheStopIsGone() public {
        bytes32[32] memory path = _sunsetWithBobOutside();
        _stop();
        uint256 sunsetIndex = xv.sunsetSetAt();
        vm.prank(freezer);
        xv.revokeFrom(sunsetIndex);
        assertFalse(xv.sunsetLeafCountSet());
        vm.warp(block.timestamp + 365 days);
        vm.expectRevert(FerrataVault.NotRefundable.selector);
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
    }

    /// Unretired: refused as by `refund` (a sunset finalised without retirement still needs `retire()`, which anyone
    /// may call once the refunds would open).
    function test_exits_refund_needsRetirement() public {
        _depositInto(xv, bob, ETH, 0, keccak256("bob, never imported"));
        _acceptOn(xv, keccak256("sunset root"), 6, true);
        _stop();
        vm.warp(xv.sunsetFinalizedAt() + REVOKE_WINDOW + 1);
        bytes32[32] memory path;
        vm.expectRevert(FerrataVault.NotRetired.selector);
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
        xv.retire(); // keyless now
        assertTrue(xv.retired());
    }

    // ------------------------------------------------------------------------------------------------------------
    // The rest of the vault
    // ------------------------------------------------------------------------------------------------------------

    /// FerrataRegistry reads the vault's private `_tokens` mapping at slot 53 (FerrataVault's layout): pinned here.
    function test_exits_tokensSlotIsFerrataVaults() public view {
        bytes32 slot = keccak256(abi.encode(ETH, uint256(53)));
        // TokenConfig's first word packs `registered` and `depositsEnabled` (both true).
        assertEq(uint256(vm.load(address(xv), slot)) & 0xffff, 0x0101);
        bytes32 unknown = keccak256(abi.encode(address(0xBEEF), uint256(53)));
        assertEq(uint256(vm.load(address(xv), unknown)), 0);
    }

    /// The gas of the two exits and of FerrataVaultV040's submission on both vaults (mock verifier; `--isolate`).
    function test_exits_gas() public {
        FerrataVaultV040 v040 = new FerrataVaultV040(_deploymentB(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        _registerDefaultTokens(v040);
        FerrataVault.Checkpoint memory c = _nextCheckpoint(v040, keccak256("gas root"), 0, false);
        _proveV040(v040, c, prover);
        uint256 g = gasleft();
        v040.submitCandidate(c, prover, SEAL);
        uint256 v040Submit = g - gasleft();
        c = _nextCheckpoint(xv, keccak256("gas root"), 0, false);
        _proveV040(xv, c, prover);
        g = gasleft();
        xv.submitCandidate(c, prover, SEAL);
        uint256 exitsSubmit = g - gasleft();
        emit log_named_uint("submitCandidate(c, prover, seal), FerrataVaultV040", v040Submit);
        emit log_named_uint("submitCandidate(c, prover, seal), FerrataVaultV040Exits", exitsSubmit);

        bytes32 root = _root(xv);
        (uint256 at, uint256 wait) = _waitOf(xv, c.newState);
        vm.warp(at + wait);
        xv.finalizeAttested(c);
        _accept(root);
        bytes32[32] memory path = _sunsetWithBobOutside();
        _stop();
        vm.warp(_irrevocableAt(xv, root) + REVOKE_WINDOW);
        FerrataVault.ReleaseRequest memory r = _requestFor(xv, 0);
        bytes memory w = _witness(xv, 0);
        g = gasleft();
        xv.releaseAfterStop(r, w);
        emit log_named_uint("releaseAfterStop (ETH, checkpoint fee credited)", g - gasleft());
        g = gasleft();
        xv.refundAfterStop(6, bob, ETH, 0, keccak256("bob, never imported"), path);
        emit log_named_uint("refundAfterStop (ETH)", g - gasleft());
    }

    function _copyRequest(FerrataVault.ReleaseRequest memory r)
        internal
        pure
        returns (FerrataVault.ReleaseRequest memory)
    {
        return abi.decode(abi.encode(r), (FerrataVault.ReleaseRequest));
    }
}

/// @notice FerrataVaultV040's F-1 suite (ProverBinding.t.sol) run on FerrataVaultV040Exits, whose submission runs in
///         FerrataRegistry: the same refusals, events, waits and prover binding under both rules.
contract ProverBindingExitsTest is ProverBindingTest {
    function _newV040(FerrataVault.Deployment memory d) internal override returns (FerrataVaultV040) {
        return FerrataVaultV040(payable(address(new FerrataVaultV040Exits(d))));
    }
}
