// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {Test} from "forge-std/Test.sol";
import {IRiscZeroVerifier, VerificationFailed} from "risc0/IRiscZeroVerifier.sol";
import {RiscZeroVerifierEmergencyStop} from "risc0/RiscZeroVerifierEmergencyStop.sol";
import {RiscZeroGroth16Verifier, SelectorMismatch} from "risc0/groth16/RiscZeroGroth16Verifier.sol";

/// @notice The verifier a new vault uses since RISC Zero's advisory of 15 December 2026 (GHSA-q269-jqj2-29mg: every
///         verifier up to 3.1.0 accepts forged receipts; docs/decisions/0070-risc-zero-3-2-verifier.md): RISC Zero's own
///         RiscZeroGroth16Verifier 3.2.0 at 0x1C41…d7d3, the same code on mainnet and Sepolia, behind our stop without an
///         owner. Its runtime code is the fixture `risc0-verifier-3.2.0.json`, read from both chains and equal to a build
///         of risc0-ethereum v3.2.0 with RISC Zero's settings. The proofs are of the public run of 20 December 2026: the
///         two releases of e2e/runs/testnet041-return-1, proven again under RISC Zero 3.2.0 from the same inputs with the
///         same release program.
contract Verifier32Test is Test {
    bytes4 internal constant SELECTOR_3_2_0 = 0x2f34b762;
    bytes4 internal constant SELECTOR_3_1_0 = 0xe71e6620;
    bytes32 internal constant RELEASE_IMAGE_ID = 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd;

    string internal fx;
    RiscZeroGroth16Verifier internal groth16;
    RiscZeroVerifierEmergencyStop internal stop;

    function setUp() public {
        string memory v = vm.readFile("test/real/fixtures/risc0-verifier-3.2.0.json");
        groth16 = RiscZeroGroth16Verifier(vm.parseJsonAddress(v, ".address"));
        vm.etch(address(groth16), vm.parseJsonBytes(v, ".runtime"));
        assertEq(address(groth16).codehash, vm.parseJsonBytes32(v, ".codeHash"));
        stop = new RiscZeroVerifierEmergencyStop(IRiscZeroVerifier(address(groth16)), address(this));
        fx = vm.readFile("test/real/fixtures/testnet041-releases-320.json");
        assertEq(vm.parseJsonBytes32(fx, ".releaseImageId"), RELEASE_IMAGE_ID);
    }

    function _release(uint256 i) internal view returns (bytes memory seal, bytes memory old, bytes32 digest) {
        string memory at = string.concat(".releases[", vm.toString(i), "]");
        seal = vm.parseJsonBytes(fx, string.concat(at, ".seal"));
        old = vm.parseJsonBytes(fx, string.concat(at, ".seal310"));
        digest = sha256(vm.parseJsonBytes(fx, string.concat(at, ".journal")));
    }

    function test_theFixtureIsVerifier3_2_0() public view {
        assertEq(groth16.VERSION(), "3.2.0");
        assertEq(groth16.SELECTOR(), SELECTOR_3_2_0);
        assertEq(address(stop.verifier()), address(groth16));
    }

    /// @notice Both public releases, proven under 3.2.0, verify through the stop for their own journal and program only.
    function test_thePublicReleasesProvenUnder3_2Verify() public {
        bytes32 other = sha256("another journal");
        for (uint256 i = 0; i < 2; i++) {
            (bytes memory seal,, bytes32 digest) = _release(i);
            assertEq(seal.length, 260);
            assertEq(bytes4(seal), SELECTOR_3_2_0);
            groth16.verify(seal, RELEASE_IMAGE_ID, digest);
            stop.verify(seal, RELEASE_IMAGE_ID, digest);
            vm.expectRevert(VerificationFailed.selector);
            stop.verify(seal, RELEASE_IMAGE_ID, other);
            vm.expectRevert(VerificationFailed.selector);
            stop.verify(seal, bytes32(uint256(RELEASE_IMAGE_ID) ^ 1), digest);
        }
    }

    /// @notice The seals the releases were paid with (3.1.0, whose circuits let a prover forge) are refused before any
    ///         pairing, and so is a 3.1.0 proof that carries 3.2.0's selector.
    function test_aSealOfRisc0_3_1_0IsRefused() public {
        for (uint256 i = 0; i < 2; i++) {
            (, bytes memory old, bytes32 digest) = _release(i);
            assertEq(bytes4(old), SELECTOR_3_1_0);
            vm.expectRevert(abi.encodeWithSelector(SelectorMismatch.selector, SELECTOR_3_1_0, SELECTOR_3_2_0));
            stop.verify(old, RELEASE_IMAGE_ID, digest);
            for (uint256 j = 0; j < 4; j++) {
                old[j] = SELECTOR_3_2_0[j];
            }
            vm.expectRevert(VerificationFailed.selector);
            stop.verify(old, RELEASE_IMAGE_ID, digest);
        }
    }

    /// @notice One release's proof under the other's journal is refused.
    function test_aSwappedProofIsRefused() public {
        (bytes memory seal,,) = _release(1);
        (,, bytes32 digest) = _release(0);
        vm.expectRevert(VerificationFailed.selector);
        stop.verify(seal, RELEASE_IMAGE_ID, digest);
    }
}
