// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {Test} from "forge-std/Test.sol";
import {IRiscZeroVerifier as IRiscZeroVerifierFull} from "risc0/IRiscZeroVerifier.sol";
import {RiscZeroVerifierEmergencyStop} from "risc0/RiscZeroVerifierEmergencyStop.sol";
import {ControlID} from "risc0/groth16/ControlID.sol";
import {RiscZeroGroth16Verifier} from "risc0/groth16/RiscZeroGroth16Verifier.sol";

import {FakeStop} from "../script/CheckVerifierFixture.s.sol";
import {DeployVault} from "../script/DeployVault.s.sol";

/// @notice Answers RiscZeroGroth16Verifier 3.1.0's VERSION() and SELECTOR() and accepts every seal: what a check of those
///         two values alone would let behind the stop (FERRATA_GROTH16_VERIFIER, or an inherited one).
contract ImpostorGroth16Verifier {
    string public constant VERSION = "3.1.0";
    bytes4 public constant SELECTOR = 0xe71e6620;

    function verify(bytes calldata, bytes32, bytes32) external pure {}
}

/// @notice The same for 3.2.0.
contract ImpostorGroth16Verifier32 {
    string public constant VERSION = "3.2.0";
    bytes4 public constant SELECTOR = 0x2f34b762;

    function verify(bytes calldata, bytes32, bytes32) external pure {}
}

contract DeployVaultHarness is DeployVault {
    function risc0Verifier() external view returns (address) {
        return _risc0Verifier();
    }

    function checkVerifier(address groth16) external {
        _checkVerifier(groth16);
    }

    function checkStop(address stop, address groth16) external {
        _checkStop(stop, groth16);
    }
}

/// @notice script/DeployVault.s.sol puts a Groth16 verifier behind the stop only if it is RISC Zero's own deployed 3.2.0,
///         by its code hash (ADR 0070), or its 3.1.0 built from vault/lib.lock: its version, its selector and its code (an
///         internal review's L9), which it chooses by itself only on a local chain.
contract DeployVaultChecksTest is Test {
    DeployVaultHarness internal h;

    function setUp() public {
        h = new DeployVaultHarness();
    }

    function test_theVerifierOfTheLockedLibraryPasses() public {
        h.checkVerifier(address(new RiscZeroGroth16Verifier(ControlID.CONTROL_ROOT, ControlID.BN254_CONTROL_ID)));
    }

    function _etch320() internal returns (address v) {
        string memory f = vm.readFile("test/real/fixtures/risc0-verifier-3.2.0.json");
        v = vm.parseJsonAddress(f, ".address");
        vm.etch(v, vm.parseJsonBytes(f, ".runtime"));
    }

    /// @notice The default is RISC Zero's own 3.2.0 wherever it is deployed. Without it only a local chain falls back to
    ///         3.1.0 (address 0: the script deploys it), whose verifier accepts forged proofs; Sepolia never does.
    function test_theDefaultIsRiscZerosOwn3_2_0() public {
        assertEq(h.risc0Verifier(), address(0), "a local chain without it");
        vm.chainId(11_155_111);
        vm.expectRevert(
            bytes(
                "DeployVault: RISC Zero's verifier 3.2.0 is not on this chain, and 3.1.0 accepts forged proofs (a local anvil: script/local-verifier.sh)"
            )
        );
        h.risc0Verifier();
        address v = _etch320();
        assertEq(h.risc0Verifier(), v);
        h.checkVerifier(v);
        vm.chainId(31_337);
        assertEq(h.risc0Verifier(), v);
    }

    /// @notice 3.2.0 is held to the deployed code's hash: a contract that answers its getters, or its code with one byte
    ///         changed, is refused.
    function test_anImpostorOf3_2_0IsRefused() public {
        bytes memory refusal = bytes(
            "DeployVault: the Groth16 verifier's code is not RISC Zero's 3.2.0 (risc0-ethereum v3.2.0, contracts/deployment.toml)"
        );
        address impostor = address(new ImpostorGroth16Verifier32());
        vm.expectRevert(refusal);
        h.checkVerifier(impostor);
        address v = _etch320();
        bytes memory code = v.code;
        code[code.length - 1] ^= 0x01;
        vm.etch(v, code);
        vm.expectRevert(refusal);
        h.checkVerifier(v);
    }

    function test_anImpostorAnsweringVersionAndSelectorIsRefused() public {
        address impostor = address(new ImpostorGroth16Verifier());
        assertEq(RiscZeroGroth16Verifier(impostor).SELECTOR(), bytes4(0xe71e6620));
        vm.expectRevert(bytes("DeployVault: the Groth16 verifier's code is not risc0-ethereum v3.1.0's (vault/lib.lock)"));
        h.checkVerifier(impostor);
    }

    function test_aVerifierOfOtherControlIdsIsRefused() public {
        address other = address(new RiscZeroGroth16Verifier(bytes32(uint256(1)), bytes32(uint256(2))));
        vm.expectRevert(bytes("DeployVault: the Groth16 verifier's selector is not 0xe71e6620"));
        h.checkVerifier(other);
    }

    /// @notice Internal review of 27 November 2026, S-3: the stop is held to RISC Zero's emergency-stop code around the
    ///         checked verifier, renounced and not tripped; a contract that answers its getters is refused.
    function test_S3_theStopIsCheckedByItsCode() public {
        address g = address(new RiscZeroGroth16Verifier(ControlID.CONTROL_ROOT, ControlID.BN254_CONTROL_ID));
        RiscZeroVerifierEmergencyStop stop = new RiscZeroVerifierEmergencyStop(IRiscZeroVerifierFull(g), address(this));
        vm.expectRevert(bytes("check: the stop still has an owner"));
        h.checkStop(address(stop), g);
        stop.renounceOwnership();
        h.checkStop(address(stop), g);

        address fake = address(new FakeStop(g));
        vm.expectRevert(bytes("check: the stop's code is not RISC Zero's emergency stop"));
        h.checkStop(fake, g);

        address other = address(new RiscZeroGroth16Verifier(ControlID.CONTROL_ROOT, ControlID.BN254_CONTROL_ID));
        vm.expectRevert(bytes("check: the stop's code is not RISC Zero's emergency stop"));
        h.checkStop(address(stop), other);

        RiscZeroVerifierEmergencyStop tripped =
            new RiscZeroVerifierEmergencyStop(IRiscZeroVerifierFull(g), address(this));
        tripped.estop();
        tripped.renounceOwnership();
        vm.expectRevert(bytes("check: the stop is tripped"));
        h.checkStop(address(tripped), g);
    }
}
