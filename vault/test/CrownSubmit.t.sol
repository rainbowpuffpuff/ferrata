// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {Crown} from "../script/Crown.s.sol";
import {FerrataVault} from "../src/FerrataVault.sol";
import {FerrataVaultV040} from "../src/FerrataVaultV040.sol";
import {IRiscZeroVerifier} from "../src/interfaces/IRiscZeroVerifier.sol";
import {VaultTestBase} from "./utils/VaultTestBase.sol";

/// @dev As in CrownDeposit.t.sol, call Crown through the default broadcaster so vm.broadcast() and the caller agree.
contract CrownSubmitCaller {
    function submit(Crown crown) external {
        crown.submit();
    }
}

/// @notice Crown's release-candidate path remains two-argument; post-F-1 V040 takes the checked eighteenth word.
contract CrownSubmitTest is VaultTestBase {
    bytes32 internal constant ROOT = keccak256("Crown submit root");
    address internal prover = makeAddr("Crown prover");
    address internal caller = 0x1804c8AB1F12E6bbf3894d4083f33e07309d1f38;

    function setUp() public override {
        super.setUp();
        CrownSubmitCaller c = new CrownSubmitCaller();
        vm.etch(caller, address(c).code);
    }

    function _crown(FerrataVault v, bytes memory journal, string memory name) internal returns (Crown crown) {
        // Cases run in parallel: never let two branches rewrite or remove the same fixture.
        string memory path = string.concat("deployments/crown-submit-test-", name, ".json");
        vm.writeJson(
            string.concat(
                '{"chainId":',
                vm.toString(block.chainid),
                ',"vault":"',
                vm.toString(address(v)),
                '","candidate":{"journal":"',
                vm.toString(journal),
                '","seal":"',
                vm.toString(SEAL),
                '"}}'
            ),
            path
        );
        crown = new Crown();
        crown.setUpFrom(path);
        vm.removeFile(path);
    }

    function _submit(Crown crown) internal {
        CrownSubmitCaller(caller).submit(crown);
    }

    function test_crownV040SubmitsJournalWord17AsTheProver() public {
        FerrataVaultV040 v = new FerrataVaultV040(_deploymentB(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        FerrataVault.Checkpoint memory c = _nextCheckpoint(v, ROOT, 0, false);
        bytes memory journal = bytes.concat(
            _checkpointJournalBytes(_checkpointJournal(v, LEZ_CONFIG_ID, c)), bytes32(uint256(uint160(prover)))
        );
        verifier.accept(CHECKPOINT_IMAGE_ID, sha256(journal));
        _submit(_crown(v, journal, "v040-valid"));
        (,,,,,,, address stored) = v.candidates(c.newState);
        assertEq(stored, prover, "Crown must pass journal word 17 to FerrataVaultV040");
        bytes memory zero = bytes.concat(_checkpointJournalBytes(_checkpointJournal(v, LEZ_CONFIG_ID, c)), bytes32(0));
        Crown zeroCrown = _crown(v, zero, "v040-validated-after-submit");
        vm.expectRevert("V040 prover is the zero address");
        _submit(zeroCrown); // validate even when the already-submitted branch would otherwise return
    }

    function test_crownRc3StillUsesTheTwoArgumentSubmission() public {
        FerrataVault v = new FerrataVault(_deploymentB(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        FerrataVault.Checkpoint memory c = _nextCheckpoint(v, ROOT, 0, false);
        bytes memory journal = _checkpointJournalBytes(_checkpointJournal(v, LEZ_CONFIG_ID, c));
        _proveCheckpoint(_checkpointJournal(v, LEZ_CONFIG_ID, c));
        _submit(_crown(v, journal, "rc3-valid"));
        (bytes32 digest,,,,,,,) = v.candidates(c.newState);
        assertEq(digest, sha256(journal), "the rc3 candidate was submitted by Crown's legacy path");
    }

    function test_crownV040RefusesZeroAndDirtyProverWords() public {
        FerrataVaultV040 v = new FerrataVaultV040(_deploymentB(IRiscZeroVerifier(address(estop)), LEZ_CONFIG_ID));
        FerrataVault.Checkpoint memory c = _nextCheckpoint(v, ROOT, 0, false);
        bytes memory rule = _checkpointJournalBytes(_checkpointJournal(v, LEZ_CONFIG_ID, c));

        Crown zeroCrown = _crown(v, bytes.concat(rule, bytes32(0)), "refuse-zero");
        vm.expectRevert("V040 prover is the zero address");
        _submit(zeroCrown);

        bytes32 dirty = bytes32(uint256(uint160(prover))) | bytes32(uint256(1) << 248);
        Crown dirtyCrown = _crown(v, bytes.concat(rule, dirty), "refuse-dirty");
        vm.expectRevert("V040 prover word has nonzero address padding");
        _submit(dirtyCrown);

        _proveCheckpoint(_checkpointJournal(v, LEZ_CONFIG_ID, c));
        Crown rc3Crown = _crown(v, rule, "refuse-bare-rule");
        vm.expectRevert(FerrataVaultV040.ProverRequired.selector);
        _submit(rc3Crown);
    }
}
