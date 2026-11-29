// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

// A checkpoint over a LEZ v0.4.0 zone, proven for real: the rule (B) program for v0.4.0's block layout
// (checkpoint_b_lez040, checkpoint/results/lez-0-4-0/README.md) over the real blocks 1..=26 of the four-key v0.4.0 zone
// e2e/runs/zone-v040-four-keys-1 (four LEZ v0.4.0 sequencers on a Logos Blockchain 0.4.0-rc.2 node), T = block 24 with
// its producer's real inscription; three stand-in attestors certified by stand-in channel keys (the zone's own keys could
// not certify attestation keys after the run), so n = 4, t = 3; the deployment's floors nMin 3, tMin 2. The input is written and held by checkpoint-core's test
// `the_v040_vault_fixture_is_this_rule_b_checkpoint` (vault/test/real/inputs/zone-v040-four-keys-1/); the proof, the
// identity_p254 step and the Groth16 step are recorded in checkpoint/results/lez-0-4-0/proof-four-keys/. The vault is v5
// in mode (B), nMin 3, tMin 2 (the floors the input's configuration names), genesis = the zone's state before block 1 over the four keys, behind RISC Zero's real
// Groth16 verifier 3.1.0 and its emergency stop, at the address and chain id the journal names. The zone ran no bridge
// program: no burn, no release here (the round trip on a v0.4.0 zone is e2e/runs/zone-bridge-v040/).

import {console2} from "forge-std/Test.sol";
import {VerificationFailed} from "risc0/IRiscZeroVerifier.sol";

import {FerrataVault} from "../../src/FerrataVault.sol";
import {RuleBMultiFixture} from "./RuleBMulti.t.sol";

abstract contract ZoneV040Fixture is RuleBMultiFixture {
    /// @dev checkpoint/results/lez-0-4-0/README.md: rule (B) for LEZ v0.4.0 zones (RISC Zero 3.1).
    bytes32 internal constant CHECKPOINT_B_LEZ040_IMAGE_ID =
        0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f;
    /// @dev The release candidates' rule (B) programs (docs/image-ids.md, RISC Zero 3.1): the 0.3.5-rc.1 layout (LEZ
    ///      v0.4.0-rc3) and the d480efc6 one (LEZ v0.4.0-rc1).
    bytes32 internal constant CHECKPOINT_B_0_3_5_IMAGE_ID =
        0x8917f58e76aa805dedc04fc5e2b70404f5078b66b271ec44aaa0c78d9f5eaf04;
    bytes32 internal constant CHECKPOINT_B_IMAGE_ID =
        0xdafa6ab9a26841681fd071b8e4cdfae514371f82902426dc9fb1e2c80d29cda0;
    /// @dev checkpoint/results/lez-0-4-0/README.md: rule (A) for LEZ v0.4.0 zones, built with checkpoint_b_lez040.
    bytes32 internal constant CHECKPOINT_LEZ040_IMAGE_ID =
        0xfb78cb9317aa041ca732dc5c5c56073d80539bcac1f193cd0bfe05cfd3bc8b53;
    /// @dev Since internal review F-1 (docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/): the v0.4.0
    ///      checkpoint programs commit the checkpoint-fee recipient as journal word 17, for FerrataVaultV040, and the
    ///      deploy tool and the template name these. This suite's seal is the pre-F-1 program's
    ///      (CHECKPOINT_B_LEZ040_IMAGE_ID above).
    bytes32 internal constant CHECKPOINT_B_LEZ040_POST_F1_IMAGE_ID =
        0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b;
    bytes32 internal constant CHECKPOINT_LEZ040_POST_F1_IMAGE_ID =
        0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f;
    /// @dev docs/image-ids.md `release_31`: the release program, the same for every LEZ layout (zone-bridge-rc3.json's).
    bytes32 internal constant RELEASE_31_IMAGE_ID = 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd;

    function _path() internal pure virtual override returns (string memory) {
        return "test/real/fixtures/zone-v040-four-keys.json";
    }

    function _loadV040() internal {
        _load();
        require(imageId == CHECKPOINT_B_LEZ040_IMAGE_ID, "the fixture's checkpoint image is not checkpoint_b_lez040");
    }
}

contract ZoneV040Test is ZoneV040Fixture {
    function setUp() public {
        _loadV040();
        _deploy(FerrataVault.Mode.B, imageId, _state(keys), 3, 2);
    }

    /// The deployment parameters a v0.4.0 zone's vault is created with (script/params/sepolia-v040.template.json, read by
    /// script/deploy_core.py and script/DeployVault.s.sol) pin the post-F-1 programs (journal word 17,
    /// FerrataVaultV040), not the pre-F-1 program this real seal verifies under, beside the release program the release
    /// candidates' real releases verify under.
    function test_v040_theDeployParametersPinThePostF1Programs() public view {
        string memory params = vm.readFile("script/params/sepolia-v040.template.json");
        assertEq(imageId, CHECKPOINT_B_LEZ040_IMAGE_ID, "this suite's seal: the pre-F-1 program");
        assertEq(
            vm.parseJsonBytes32(params, ".checkpointImageIdB"),
            CHECKPOINT_B_LEZ040_POST_F1_IMAGE_ID,
            "rule (B), post-F-1"
        );
        assertEq(
            vm.parseJsonBytes32(params, ".checkpointImageIdA"), CHECKPOINT_LEZ040_POST_F1_IMAGE_ID, "rule (A): its pair"
        );
        assertTrue(vm.parseJsonBytes32(params, ".checkpointImageIdB") != imageId, "not the pre-F-1 program");
        assertTrue(vm.parseJsonBytes32(params, ".checkpointImageIdA") != CHECKPOINT_LEZ040_IMAGE_ID);
        assertEq(vm.parseJsonBytes32(params, ".releaseImageId"), RELEASE_31_IMAGE_ID, "the release program, unchanged");
        string memory rc3 = vm.readFile("script/params/sepolia-31.template.json");
        assertEq(
            vm.parseJsonBytes32(rc3, ".checkpointImageIdB"), CHECKPOINT_B_0_3_5_IMAGE_ID, "rc3's template unchanged"
        );
        assertEq(vm.parseJsonBytes32(rc3, ".releaseImageId"), RELEASE_31_IMAGE_ID);
    }

    function test_v040_theJournalIsThreeOfFourOverTheZone() public view {
        FerrataVault.Checkpoint memory c = _checkpoint();
        assertEq(keys.length, 4);
        assertEq(c.parentState, vault.genesisState());
        assertEq(c.n, 4);
        assertEq(c.t, 3);
        assertEq(c.nMin, 3, "the configuration's floors");
        assertEq(c.tMin, 2);
        assertEq(c.tipId, 24);
        assertEq(c.tipId, tipId);
        assertEq(c.tipHash, tipHash);
        assertEq(c.burnCount, 0, "the zone ran no bridge program");
        assertEq(c.importedLeafCount, 0);
        assertFalse(c.sunset);
        assertEq(c.echoNonce, bytes32(0), "rule (B): no beacon");
    }

    function test_v040_candidateThenFinalAfterTheWait() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        vm.prank(makeAddr("anyone"));
        vault.submitCandidate(c, seal);
        uint256 at = block.timestamp;
        (bytes32 digest,,,,,,,) = vault.candidates(c.newState);
        assertEq(digest, sha256(journal));
        assertEq(vault.finalState(), c.parentState, "nothing final before the wait");
        vm.warp(at + WAIT - 1);
        vm.expectRevert(FerrataVault.WaitNotOver.selector);
        vault.finalizeAttested(c);
        vm.warp(at + WAIT);
        vm.prank(makeAddr("finaliser"));
        vault.finalizeAttested(c);
        assertEq(vault.finalState(), c.newState);
        (bool accepted,) = vault.burnRootStatus(c.burnRoot);
        assertTrue(accepted);
    }

    /// The journal's words are proven: another committee, tip or state under the real seal is refused.
    function test_v040_anotherJournalUnderTheRealSealIsRefused() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        for (uint256 field = 0; field < 5; field++) {
            FerrataVault.Checkpoint memory x = abi.decode(abi.encode(c), (FerrataVault.Checkpoint));
            if (field == 0) x.t = 4;
            if (field == 1) x.n = 5;
            if (field == 2) x.tipHash = keccak256("another tip");
            if (field == 3) x.tipId = c.tipId + 1;
            if (field == 4) x.newState = keccak256("another state");
            vm.expectRevert(VerificationFailed.selector);
            vault.submitCandidate(x, seal);
        }
        vault.submitCandidate(c, seal); // control
    }

    /// @notice The checkpoint journal's 17 words: the real seal verifies, at the verifier the vault pins, for the journal
    ///         as proven and for no journal with one word changed.
    function test_v040_everyCheckpointJournalWordIsBoundByTheRealSeal() public view {
        assertEq(journal.length, 17 * 32, "17 words");
        vault.verifier().verify(seal, imageId, sha256(journal)); // the control: no revert
        for (uint256 w = 0; w < 17; w++) {
            bytes memory x = bytes.concat(journal);
            x[32 * w + 31] = x[32 * w + 31] ^ 0x01;
            try vault.verifier().verify(seal, imageId, sha256(x)) {
                revert(string.concat("checkpoint journal word ", vm.toString(w), " is not bound"));
            } catch (bytes memory reason) {
                // casting to 'bytes4' is safe because a custom error's first four bytes are its selector
                // forge-lint: disable-next-line(unsafe-typecast)
                assertEq(bytes4(reason), VerificationFailed.selector, "refused by the verifier's pairing check");
            }
        }
    }

    /// @notice Each checkpoint field changed alone: refused, by the verifier or by the vault's own check first.
    function test_v040_everyCheckpointFieldChangedAloneIsRefused() public {
        bytes4[14] memory want = [
            VerificationFailed.selector, // 0 newState
            VerificationFailed.selector, // 1 burnRoot
            VerificationFailed.selector, // 2 burnCount
            VerificationFailed.selector, // 3 importedLeafCount
            VerificationFailed.selector, // 4 sunset
            VerificationFailed.selector, // 5 tipId
            VerificationFailed.selector, // 6 tipHash
            VerificationFailed.selector, // 7 n above the floor
            VerificationFailed.selector, // 8 t above the floor
            FerrataVault.ParentNotFinal.selector, // 9 parentState
            FerrataVault.WrongCommitteeFloor.selector, // 10 nMin
            FerrataVault.KeySetBelowFloor.selector, // 11 t below the floor
            FerrataVault.EchoNonceNotZero.selector, // 12 echoNonce under rule (B)
            FerrataVault.WrongCommitteeFloor.selector // 13 tMin
        ];
        for (uint256 k = 0; k < want.length; k++) {
            FerrataVault.Checkpoint memory x = _checkpoint();
            if (k == 0) x.newState = keccak256(abi.encode(x.newState));
            if (k == 1) x.burnRoot = keccak256(abi.encode(x.burnRoot));
            if (k == 2) x.burnCount += 1;
            if (k == 3) x.importedLeafCount += 1;
            if (k == 4) x.sunset = !x.sunset;
            if (k == 5) x.tipId += 1;
            if (k == 6) x.tipHash = keccak256(abi.encode(x.tipHash));
            if (k == 7) x.n += 1;
            if (k == 8) x.t += 1;
            if (k == 9) x.parentState = keccak256(abi.encode(x.parentState));
            if (k == 10) x.nMin += 1;
            if (k == 11) x.t = 1;
            if (k == 12) x.echoNonce = bytes32(uint256(1));
            if (k == 13) x.tMin += 1;
            vm.expectRevert(want[k]);
            vault.submitCandidate{gas: TAMPERED_CALL_GAS}(x, seal);
        }
        vault.submitCandidate(_checkpoint(), seal);
        (,,,, uint48 submittedAt,,,) = vault.candidates(_checkpoint().newState);
        assertEq(submittedAt, block.timestamp, "the unaltered checkpoint is taken");
    }

    /// @notice On another chain the real checkpoint is refused (the chain id is a journal word, read at call time).
    function test_v040_onAnotherChainTheRealCheckpointIsRefused() public {
        uint256 chain = block.chainid;
        vm.chainId(chain + 1);
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), seal);
        vm.chainId(chain);
        vault.submitCandidate(_checkpoint(), seal);
    }

    function test_v040_aFlippedByteInTheSealIsRefused() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        for (uint256 word = 0; word < 8; word++) {
            bytes memory bad = bytes.concat(seal);
            bad[4 + 32 * word + 31] = bad[4 + 32 * word + 31] ^ 0x01;
            vm.expectRevert();
            vault.submitCandidate{gas: TAMPERED_CALL_GAS}(c, bad);
        }
        vault.submitCandidate(c, seal); // control
    }
}

/// @notice The image pin separates the layouts: a vault pinning a release candidate's rule (B) program refuses the v0.4.0
///         proof, and a vault pinning v0.4.0's refuses the rc3 zone's real proof (fixture zone-bridge-rc3.json).
contract ZoneV040WrongProgramTest is ZoneV040Fixture {
    function setUp() public {
        _loadV040();
    }

    function test_v040_aVaultPinningRc3sProgramRefusesIt() public {
        _deploy(FerrataVault.Mode.B, CHECKPOINT_B_0_3_5_IMAGE_ID, _state(keys), 3, 2);
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate(_checkpoint(), seal);
    }

    function test_v040_aVaultPinningRc1sProgramRefusesIt() public {
        _deploy(FerrataVault.Mode.B, CHECKPOINT_B_IMAGE_ID, _state(keys), 3, 2);
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate(_checkpoint(), seal);
    }

    function test_v040_aVaultWithOtherFloorsRefusesIt() public {
        _deploy(FerrataVault.Mode.B, imageId, _state(keys), 4, 3);
        vm.expectRevert(FerrataVault.WrongCommitteeFloor.selector);
        vault.submitCandidate(_checkpoint(), seal);
    }

    function test_v040_aVaultOfThreeKeysRefusesIt() public {
        _deploy(FerrataVault.Mode.B, imageId, _state(_first(3)), 3, 2);
        vm.expectRevert(FerrataVault.ParentNotFinal.selector);
        vault.submitCandidate(_checkpoint(), seal);
    }
}

/// @notice The same vault, the same programs and genesis, at another address than the journal names: the real v0.4.0
///         seal is refused (the vault's own address is part of the statement it verifies).
contract ZoneV040AnotherVaultTest is ZoneV040Fixture {
    function _vaultAddress(address) internal pure override returns (address) {
        return address(uint160(uint256(keccak256("another vault, not the journal's"))));
    }

    function setUp() public {
        _loadV040();
        _deploy(FerrataVault.Mode.B, imageId, _state(keys), 3, 2);
    }

    function test_v040_aVaultAtAnotherAddressRefusesIt() public {
        (,, address named,,) = abi.decode(journal, (bytes32, uint256, address, bytes32, FerrataVault.Checkpoint));
        assertTrue(address(vault) != named, "the vault is not where the journal says");
        assertEq(vault.genesisState(), _checkpoint().parentState, "otherwise the same vault");
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), seal);
    }
}

/// @notice The rc3 zone's real checkpoint (checkpoint_b_0_3_5) on a vault that pins v0.4.0's program: refused.
contract ZoneV040RefusesRc3Test is ZoneV040Fixture {
    function _path() internal pure override returns (string memory) {
        return "test/real/fixtures/zone-bridge-rc3.json";
    }

    function setUp() public {
        _load();
        require(imageId == CHECKPOINT_B_0_3_5_IMAGE_ID, "the rc3 fixture's program");
        _deploy(FerrataVault.Mode.B, CHECKPOINT_B_LEZ040_IMAGE_ID, _state(keys), 1, 1);
    }

    function test_v040_aVaultPinningV040RefusesTheRc3Proof() public {
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate(_checkpoint(), seal);
    }
}

contract ZoneV040Gas is ZoneV040Fixture {
    function setUp() public {
        _loadV040();
        _deploy(FerrataVault.Mode.B, imageId, _state(keys), 3, 2);
    }

    function test_gas_v040() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        vault.submitCandidate(c, seal);
        console2.log(
            "LEZ v0.4.0 rule (B) n=4 t=3: submitCandidate, real checkpoint_b_lez040 seal", vm.lastCallGas().gasTotalUsed
        );
        vm.warp(block.timestamp + WAIT);
        vault.finalizeAttested(c);
        console2.log("LEZ v0.4.0 rule (B) n=4 t=3: finalizeAttested after the wait", vm.lastCallGas().gasTotalUsed);
    }
}
