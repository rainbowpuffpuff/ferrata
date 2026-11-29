// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

// RFP-022 R.4 option 1A (ADR 0064) with real data: FerrataVaultV040Exits under RISC Zero's real Groth16 verifier 3.1.0
// and its emergency stop, at the address and chain id the LEZ v0.4.0 round trip's journals name. The suite of
// ZoneBridgeV040F1.t.sol runs on it (the post-F-1 rule (B) checkpoint's real seal, its prover, both real release seals),
// and then the stop: both burns of the round trip (one public, one private) are released from the release program's
// recorded private inputs (e2e/runs/zone-bridge-v040/releases/release-*.input, the 1340-byte inputs their real proofs
// were made from), with no proof, to the recipient their COut binds, for what the proofs paid on anvil.

import {Pausable} from "openzeppelin/contracts/utils/Pausable.sol";
import {RiscZeroVerifierEmergencyStop} from "risc0/RiscZeroVerifierEmergencyStop.sol";

import {FerrataVault} from "../../src/FerrataVault.sol";
import {FerrataVaultV040Exits} from "../../src/FerrataVaultV040Exits.sol";
import {ZoneBridgeV040F1Test} from "./ZoneBridgeV040F1.t.sol";

contract ZoneBridgeV040ExitsTest is ZoneBridgeV040F1Test {
    string internal constant INPUTS = "../e2e/runs/zone-bridge-v040/releases/release-";
    uint256 internal constant REVOKE_WINDOW = 7 days; // RuleBMultiFixture's deployment

    /// @dev The release program's private input, as bridge-core `ReleaseInput::encode` lays it out (1340 bytes).
    struct ReleaseInput {
        bytes32 burnRoot;
        uint64 burnIndex;
        uint32 directions;
        bytes32[32] siblings;
        bytes32 sOut;
        bytes32 tag;
        uint256 chainId;
        address vault;
        bytes32 configId;
        address token;
        uint256 amount;
        address recipient;
        address relayer;
        uint256 relayFee;
    }

    /// @dev FerrataVaultV040Exits where ZoneBridgeV040F1Test deploys FerrataVaultV040 (v5 stays v5).
    function _vaultCreationCode() internal view override returns (bytes memory) {
        return v5 ? type(FerrataVault).creationCode : type(FerrataVaultV040Exits).creationCode;
    }

    function _word(bytes memory b, uint256 offset) internal pure returns (bytes32 w) {
        assembly ("memory-safe") {
            w := mload(add(add(b, 32), offset))
        }
    }

    function _input(string memory name) internal view returns (ReleaseInput memory x) {
        bytes memory b = vm.readFileBinary(string.concat(INPUTS, name, ".input"));
        assertEq(b.length, 1340, "a release input is 1340 bytes");
        x.burnRoot = _word(b, 0);
        x.burnIndex = uint64(uint256(_word(b, 32)) >> 192);
        x.directions = uint32(uint256(_word(b, 40)) >> 224);
        for (uint256 h = 0; h < 32; h++) {
            x.siblings[h] = _word(b, 44 + 32 * h);
        }
        x.sOut = _word(b, 1068);
        x.tag = _word(b, 1100);
        x.chainId = uint256(_word(b, 1132));
        x.vault = address(bytes20(_word(b, 1164)));
        x.configId = _word(b, 1184);
        x.token = address(bytes20(_word(b, 1216)));
        x.amount = uint256(_word(b, 1236));
        x.recipient = address(bytes20(_word(b, 1268)));
        x.relayer = address(bytes20(_word(b, 1288)));
        x.relayFee = uint256(_word(b, 1308));
    }

    function _accepted() internal returns (FerrataVault.Checkpoint memory c) {
        c = _checkpoint();
        vm.prank(relayer);
        _v040().submitCandidate(c, prover, seal);
        vm.warp(block.timestamp + WAIT);
        vault.finalizeAttested(c);
        assertEq(vault.finalState(), c.newState);
    }

    function _stop() internal {
        RiscZeroVerifierEmergencyStop stop = RiscZeroVerifierEmergencyStop(address(vault.verifier()));
        vm.prank(freezer);
        stop.estop();
        assertTrue(stop.paused());
    }

    /// @notice After the stop, both real burns are paid from their recorded witnesses: each input names this vault,
    ///         this chain, the vault's configuration and the root the real checkpoint accepted, its directions are its
    ///         index, and its sOut gives the nullifier its real proof published. Each recipient receives what the
    ///         proof paid on anvil (the denomination less the checkpoint fee), the prover is credited, and neither burn
    ///         can be paid twice nor through its real seal (the stop refuses every proof).
    function test_exitsReal_bothBurnsPaidFromTheirRecordedWitnessesAfterTheStop() public {
        FerrataVault.Checkpoint memory c = _accepted();
        _stop();
        vm.warp(block.timestamp + REVOKE_WINDOW + 1);
        string[2] memory names = ["public-0", "private-1"];
        string memory json = vm.readFile(_path());
        for (uint256 i = 0; i < 2; i++) {
            (FerrataVault.ReleaseRequest memory r, bytes memory realSeal) = _releaseAt(i);
            ReleaseInput memory x = _input(names[i]);
            assertEq(x.burnRoot, c.burnRoot, "the root the real checkpoint accepted");
            assertEq(r.burnRoot, c.burnRoot);
            assertEq(uint256(x.directions), uint256(x.burnIndex), "the path's direction bits are its index");
            assertEq(x.chainId, block.chainid);
            assertEq(x.vault, address(vault));
            assertEq(x.configId, vault.lezConfigId());
            assertEq(x.recipient, r.recipient);
            assertEq(x.token, r.token);
            assertEq(x.relayFee, 0);
            assertEq(sha256(bytes.concat(bytes("ferrata/nf-out/v2"), x.sOut)), r.nullifier, "NOut of its sOut");

            vm.expectRevert(Pausable.EnforcedPause.selector);
            vault.release(r, realSeal);

            bytes memory witness = abi.encode(uint256(x.burnIndex), x.siblings, x.sOut, x.tag);
            uint256 before = r.recipient.balance;
            vm.prank(makeAddr("anyone"));
            FerrataVaultV040Exits(payable(address(vault))).releaseAfterStop(r, witness);
            uint256 paid = r.recipient.balance - before;
            assertEq(paid, vm.parseJsonUint(json, string.concat(".releases[", vm.toString(i), "].paidOnAnvil")));
            assertEq(paid, x.amount - CHECKPOINT_FEE_0);

            vm.expectRevert(FerrataVault.NullifierAlreadyUsed.selector);
            FerrataVaultV040Exits(payable(address(vault))).releaseAfterStop(r, witness);
        }
        assertEq(vault.owed(prover, address(0)), 2 * CHECKPOINT_FEE_0);
    }

    /// @notice A real burn paid by its real proof before the stop is not paid again from its witness after it.
    function test_exitsReal_aBurnPaidByItsRealProofIsNotPaidAgain() public {
        _accepted();
        vm.warp(block.timestamp + 121);
        (FerrataVault.ReleaseRequest memory r, bytes memory realSeal) = _releaseAt(0);
        vm.prank(relayer);
        vault.release(r, realSeal);
        _stop();
        vm.warp(block.timestamp + REVOKE_WINDOW + 1);
        ReleaseInput memory x = _input("public-0");
        vm.expectRevert(FerrataVault.NullifierAlreadyUsed.selector);
        FerrataVaultV040Exits(payable(address(vault))).releaseAfterStop(
            r, abi.encode(uint256(x.burnIndex), x.siblings, x.sOut, x.tag)
        );
    }

    /// @notice Before the stop the exit is closed, even with a real witness under the real root.
    function test_exitsReal_closedBeforeTheStop() public {
        _accepted();
        vm.warp(block.timestamp + REVOKE_WINDOW + 1);
        (FerrataVault.ReleaseRequest memory r,) = _releaseAt(1);
        ReleaseInput memory x = _input("private-1");
        vm.expectRevert(FerrataVaultV040Exits.VerifierNotStopped.selector);
        FerrataVaultV040Exits(payable(address(vault))).releaseAfterStop(
            r, abi.encode(uint256(x.burnIndex), x.siblings, x.sOut, x.tag)
        );
    }
}
