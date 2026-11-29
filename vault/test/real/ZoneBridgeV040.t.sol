// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

// The return leg over a LEZ v0.4.0 zone, end to end with real proofs: four LEZ v0.4.0 sequencers (a255b42c) on one
// Logos Blockchain 0.4.0-rc.2 node, the v0.4.0 builds of the attestation and bridge programs deployed by crown-driver
// (sessions A and B: a public and a private claim, a public and a private burn), one ferrata_attestor beside each
// sequencer, certified by its channel key, three of the four attestations in the rule (B) checkpoint (n = 4, t = 3),
// proven under RISC Zero 3.1 with checkpoint_b_lez040 (checkpoint-core's lez-0-4-0 build) and wrapped to Groth16; both
// burns' releases proven with the unchanged release_31. Records: e2e/runs/zone-bridge-v040/ (the zone piece's run); the
// fixture: ZB_FIXTURE=zone-bridge-v040 checkpoint/attestor/zone-bridge.sh fixture. The vault is v5 in mode (B), floors
// nMin 4 and tMin 3, genesis = the zone's state at T0 over its four keys, behind RISC Zero's Groth16 verifier 3.1.0 and
// its emergency stop, at the address and chain id the journal names. The four-key suite's tests (ZoneBridgeRc3Fixture:
// the journal, the checkpoint final after the hour and both releases paid once, the floors and another key set refused,
// a flipped seal byte or another layout's program refused, a redirected, repriced or replayed release refused, the
// finalised checkpoint not taken again, gas) run here on the v0.4.0 seals, beside the v0.4.0 tests below.

import {VerificationFailed} from "risc0/IRiscZeroVerifier.sol";

import {FerrataVault} from "../../src/FerrataVault.sol";
import {ZoneBridgeRc3Fixture} from "./ZoneBridgeRc3Multi.t.sol";

contract ZoneBridgeV040Test is ZoneBridgeRc3Fixture {
    /// @dev checkpoint/results/lez-0-4-0/README.md: rule (B) for LEZ v0.4.0 zones (RISC Zero 3.1).
    bytes32 internal constant CHECKPOINT_B_LEZ040_IMAGE_ID =
        0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f;

    function _path() internal pure override returns (string memory) {
        return "test/real/fixtures/zone-bridge-v040.json";
    }

    function _n() internal pure override returns (uint32) {
        return 4;
    }

    function _t() internal pure override returns (uint32) {
        return 3;
    }

    function _checkpointImageId() internal pure override returns (bytes32) {
        return CHECKPOINT_B_LEZ040_IMAGE_ID;
    }

    /// @notice The run's own parameters (e2e/runs/zone-bridge-v040/params.json, what its vault was deployed with) name
    ///         this checkpoint's and these releases' programs. The Sepolia template
    ///         (script/params/sepolia-v040.template.json) names the same release program but, since internal review
    ///         F-1, the post-F-1 checkpoint programs (journal word 17, FerrataVaultV040), not this run's pre-F-1 one.
    function test_v040bridge_theRunsProgramsAreTheProvenOnes_theTemplatesArePostF1() public view {
        string memory json = vm.readFile(_path());
        bytes32 release = vm.parseJsonBytes32(json, ".releaseImageId");
        assertEq(release, RELEASE_IMAGE_ID, "release_31, the release candidates' release program");
        string[2] memory files =
            ["../e2e/runs/zone-bridge-v040/params.json", "script/params/sepolia-v040.template.json"];
        for (uint256 i = 0; i < 2; i++) {
            string memory p = vm.readFile(files[i]);
            assertEq(vm.parseJsonBytes32(p, ".releaseImageId"), release, files[i]);
        }
        assertEq(vm.parseJsonBytes32(vm.readFile(files[0]), ".checkpointImageIdB"), imageId, "the run's own program");
        assertTrue(
            vm.parseJsonBytes32(vm.readFile(files[1]), ".checkpointImageIdB") != imageId, "the template: post-F-1"
        );
        string memory run = vm.readFile(files[0]);
        assertEq(vm.parseJsonUint(run, ".nMin"), 4, "the run's vault: the floors this suite deploys");
        assertEq(vm.parseJsonUint(run, ".tMin"), 3);
        assertEq(
            vm.parseJsonBytes32(run, ".genesisState"), _checkpoint().parentState, "the run's genesis is the parent"
        );
        assertEq(
            vm.parseJsonBytes32(run, ".lezConfigId"), vault.lezConfigId(), "the run's configuration is the journal's"
        );
    }

    /// @notice The image pin separates the layouts: a vault pinning rc3's rule (B) program (what a vault for the deployed
    ///         rc3 test network pins) refuses this v0.4.0 checkpoint, and a v0.4.0 vault's releases stay closed until a
    ///         v0.4.0 checkpoint is final.
    function test_v040bridge_aVaultPinningRc3sProgramRefusesIt_andNoReleaseBeforeTheCheckpoint() public {
        (FerrataVault.ReleaseRequest memory r, bytes memory s) = _releaseAt(0);
        vm.expectRevert(FerrataVault.BurnRootNotAccepted.selector);
        vault.release(r, s);
        _deploy(FerrataVault.Mode.B, CHECKPOINT_B_0_3_5_IMAGE_ID, _state(keys), 4, 3);
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate(_checkpoint(), seal);
    }

    /// @notice On another chain the real v0.4.0 checkpoint and release are refused (the chain id is part of both
    ///         statements); on its own chain the release is paid.
    function test_v040bridge_onAnotherChainTheCheckpointAndReleaseAreRefused() public {
        uint256 chain = block.chainid;
        vm.chainId(chain + 1);
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), seal);
        vm.chainId(chain);
        _final();
        vm.warp(block.timestamp + 121);
        (FerrataVault.ReleaseRequest memory r, bytes memory s) = _releaseAt(0);
        vm.chainId(chain + 1);
        vm.expectRevert(VerificationFailed.selector);
        vault.release{gas: TAMPERED_CALL_GAS}(r, s);
        vm.chainId(chain);
        vault.release(r, s);
        assertTrue(vault.nullifierUsed(r.nullifier), "paid on its own chain");
    }

    /// @notice Both burns are under the one burn root this checkpoint makes final, as the journal counts them.
    function test_v040bridge_bothReleasesAreUnderTheCheckpointsBurnRoot() public view {
        FerrataVault.Checkpoint memory c = _checkpoint();
        assertEq(c.burnCount, 2);
        for (uint256 i = 0; i < 2; i++) {
            (FerrataVault.ReleaseRequest memory r,) = _releaseAt(i);
            assertEq(r.burnRoot, c.burnRoot);
            assertEq(r.token, address(0), "ETH");
        }
    }
}
