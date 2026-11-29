// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

// Rule (A) with a real seal under RISC Zero 3.1: the post-F-1 checkpoint_lez040 (docs/port-v0.4.0/image-ids/
// desktop-checkpoint-e2bf4168/; journal word 17 is the checkpoint-fee recipient) over the four-key LEZ v0.4.0 zone
// e2e/runs/zone-v040-four-keys-1 (four LEZ v0.4.0 sequencers on a Logos Blockchain 0.4.0-rc.2 node): its real blocks
// 1..=71, T = block 24 with its producer's real inscription, and the first real support inscription after T by each of
// the zone's three other keys (blocks 25, 48 and 71), so n = 4 and t = 3 over the zone's own four keys, floors 3 and 2.
// The input and its native journal are written and held by checkpoint-core's test
// `the_v040_rule_a_f1_fixture_is_this_checkpoint` (inputs/zone-v040-four-keys-1/cp-lez040-a-f1.*); the proof (a CPU
// succinct proof, identity_p254 and RISC Zero's Groth16 prover image) is recorded in e2e/runs/zone-v040-rule-a-f1/. The
// vault is FerrataVaultV040 in mode (A) with turnSeconds = the zone's posting timeframe (60 s), behind RISC Zero's
// Groth16 verifier 3.1.0 and its emergency stop, at the address and chain id the journal names.
// What this is not: rule (A) end to end. The seal is a candidate's (echo nonce zero). Finalising it needs a second rule
// (A) proof over the same checkpoint that echoes a beacon recorded after the wait, and no such proof was made. The zone
// ran no bridge program, so there is no burn and no release.

import {Pausable} from "openzeppelin/contracts/utils/Pausable.sol";
import {VerificationFailed} from "risc0/IRiscZeroVerifier.sol";
import {RiscZeroVerifierEmergencyStop} from "risc0/RiscZeroVerifierEmergencyStop.sol";
import {SelectorMismatch} from "risc0/groth16/RiscZeroGroth16Verifier.sol";

import {FerrataVault} from "../../src/FerrataVault.sol";
import {FerrataVaultV040} from "../../src/FerrataVaultV040.sol";
import {RuleBMultiFixture} from "./RuleBMulti.t.sol";

abstract contract ZoneV040RuleAF1Fixture is RuleBMultiFixture {
    /// @dev docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168: checkpoint_lez040 (rule (A)) after F-1.
    bytes32 internal constant CHECKPOINT_LEZ040_F1_IMAGE_ID =
        0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f;
    /// @dev The same rule's program before F-1 (17-word journals; ZoneV040.t.sol's CHECKPOINT_LEZ040_IMAGE_ID).
    bytes32 internal constant CHECKPOINT_LEZ040_PRE_F1_IMAGE_ID =
        0xfb78cb9317aa041ca732dc5c5c56073d80539bcac1f193cd0bfe05cfd3bc8b53;
    /// @dev Rule (B)'s post-F-1 program, built with it (ZoneBridgeV040F1.t.sol).
    bytes32 internal constant CHECKPOINT_B_LEZ040_F1_IMAGE_ID =
        0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b;
    /// @dev FerrataVault's CHECKPOINT_DOMAIN, journal word 0.
    bytes32 internal constant CHECKPOINT_DOMAIN = 0xbdb3b52df781536a6bcce7088d156b3951a00a45ec8bcf2805ba8406fbeb5ec7;
    bytes4 internal constant SELECTOR_3_1_0 = 0xe71e6620;
    bytes4 internal constant SELECTOR_3_0_0 = 0x73c457ba;
    /// @dev The post-F-1 rule (B) proof's fixture: another real seal of the same verifier generation.
    string internal constant RULE_B_F1 = "test/real/fixtures/zone-bridge-v040-f1.json";

    address internal prover;
    address internal relayer = makeAddr("rule (A) relayer");
    bool internal v5;

    function _path() internal pure virtual override returns (string memory) {
        return "test/real/fixtures/zone-v040-rule-a-f1.json";
    }

    /// @dev FerrataVaultV040, or FerrataVault (v5, 17-word journals) while `v5` is set.
    function _vaultCreationCode() internal view override returns (bytes memory) {
        return v5 ? type(FerrataVault).creationCode : type(FerrataVaultV040).creationCode;
    }

    /// @dev Rule (A)'s turn is the channel's posting timeframe (FerrataVault.Deployment.turnSeconds), the zone's 60 s.
    function _turnSeconds(FerrataVault.Mode mode) internal view override returns (uint256) {
        return mode == FerrataVault.Mode.A ? postingTimeframe : 0;
    }

    function _loadRuleA() internal {
        _load();
        require(imageId == CHECKPOINT_LEZ040_F1_IMAGE_ID, "the fixture's image is not the post-F-1 rule (A)");
        prover = vm.parseJsonAddress(vm.readFile(_path()), ".prover");
    }

    function _deployRuleA(bytes32 id) internal {
        _deploy(FerrataVault.Mode.A, id, _state(keys), 3, 2);
    }

    function _v040() internal view returns (FerrataVaultV040) {
        return FerrataVaultV040(payable(address(vault)));
    }

    function _candidate(bytes32 newState) internal view returns (FerrataVault.Candidate memory k) {
        (k.journalDigest, k.tipHash, k.tipId, k.t, k.submittedAt, k.deltaAtSubmit, k.epoch, k.prover) =
            vault.candidates(newState);
    }

    function _word(bytes memory b, uint256 w) internal pure returns (bytes32 x) {
        assembly ("memory-safe") {
            x := mload(add(add(b, 32), mul(w, 32)))
        }
    }
}

contract ZoneV040RuleAF1Test is ZoneV040RuleAF1Fixture {
    function setUp() public {
        _loadRuleA();
        _deployRuleA(imageId);
    }

    /// @notice The proven journal: 18 words; the vault's domain, and the chain, vault and configuration the input's
    ///         configuration names (checkpoint-core's `config`: Sepolia's chain id, the vault 0x0505…05; `_deploy` puts
    ///         the vault there); built on the zone's genesis state over its own four keys (n = 4, threshold t = 3,
    ///         floors 3 and 2); tip 24; no burn; a zero echo nonce (a candidate's); word 17 the prover.
    function test_ruleA_theJournalIsTheZonesFourKeysAndItsProver() public view {
        assertEq(imageId, CHECKPOINT_LEZ040_F1_IMAGE_ID);
        assertEq(journal.length, 18 * 32, "18 words");
        assertEq(_word(journal, 0), CHECKPOINT_DOMAIN);
        assertEq(uint256(_word(journal, 1)), 11_155_111, "Sepolia's chain id, as the configuration names it");
        assertEq(
            address(uint160(uint256(_word(journal, 2)))),
            0x0505050505050505050505050505050505050505,
            "the vault the configuration names"
        );
        assertEq(
            _word(journal, 3), vm.parseJsonBytes32(vm.readFile(_path()), ".lezConfigId"), "the fixture's lezConfigId"
        );
        assertEq(uint256(_word(journal, 17)), uint256(uint160(prover)), "word 17: the prover");
        assertTrue(prover != address(0));
        FerrataVault.Checkpoint memory c = _checkpoint();
        assertEq(keys.length, 4, "the zone's four keys");
        assertEq(c.nMin, 3, "the configuration's floors");
        assertEq(c.tMin, 2);
        assertEq(c.n, 4);
        assertEq(c.t, 3);
        assertEq(c.parentState, vault.genesisState(), "built on the zone's state before block 1");
        assertEq(c.tipId, 24);
        assertEq(c.tipId, tipId);
        assertEq(c.tipHash, tipHash);
        assertEq(c.burnCount, 0, "the zone ran no bridge program");
        assertEq(c.importedLeafCount, 0);
        assertFalse(c.sunset);
        assertEq(c.echoNonce, bytes32(0), "a candidate: no beacon echoed");
        assertEq(vault.turnSeconds(), 60, "the zone's posting timeframe");
        assertEq(uint8(vault.mode()), uint8(FerrataVault.Mode.A));
    }

    /// @notice The seal is RISC Zero 3.1.0's (selector 0xe71e6620) and verifies through the vault's verifier (the
    ///         emergency stop over RiscZeroGroth16Verifier 3.1.0) for this program and this journal.
    function test_ruleA_theRealSealVerifiesUnderTheRealVerifier() public view {
        bytes memory s = seal;
        assertEq(s.length, 260);
        assertEq(bytes4(s), SELECTOR_3_1_0);
        vault.verifier().verify(seal, imageId, sha256(journal)); // no revert
    }

    /// @notice Accepted under its prover, sent by anyone: the candidate stores the journal's digest and names the
    ///         prover, its wait W = delta + (t - 1) * turnSeconds starts, and rule (A) records a beacon with it.
    function test_ruleA_acceptedUnderItsProver_aCandidateAndABeacon() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        uint256 beacons = vault.beaconCount();
        vm.prank(relayer);
        uint256 g = gasleft();
        _v040().submitCandidate(c, prover, seal);
        emit log_named_uint("rule (A) submitCandidate(c, prover, seal) gas, real verifier", g - gasleft());
        FerrataVault.Candidate memory k = _candidate(c.newState);
        assertEq(k.journalDigest, sha256(journal), "the 18-word journal as proven");
        assertEq(k.prover, prover, "the proof's prover, not the sender");
        assertEq(k.submittedAt, block.timestamp);
        assertEq(k.t, 3);
        assertEq(k.tipId, 24);
        assertEq(k.tipHash, tipHash);
        assertEq(vault.beaconCount(), beacons + 1, "rule (A): the candidate records a beacon");
        assertEq(vault.finalState(), c.parentState, "nothing final");
    }

    /// @notice The same seal under another prover, the zero prover or the inherited two-argument form is refused.
    function test_ruleA_refusedUnderAnotherProver() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, relayer, seal);
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, address(uint160(prover) ^ 1), seal);
        vm.expectRevert(FerrataVault.ZeroAddress.selector);
        _v040().submitCandidate(c, address(0), seal);
        vm.expectRevert(FerrataVaultV040.ProverRequired.selector);
        vault.submitCandidate(c, seal);
        assertEq(_candidate(c.newState).submittedAt, 0, "nothing submitted");
    }

    /// @notice An altered journal: each of the 18 words with one bit changed is refused by the verifier's pairing check
    ///         under the real seal.
    function test_ruleA_everyJournalWordIsBoundByTheRealSeal() public view {
        vault.verifier().verify(seal, imageId, sha256(journal)); // the control
        for (uint256 w = 0; w < 18; w++) {
            bytes memory x = bytes.concat(journal);
            x[32 * w + 31] = x[32 * w + 31] ^ 0x01;
            try vault.verifier().verify(seal, imageId, sha256(x)) {
                revert(string.concat("rule (A) journal word ", vm.toString(w), " is not bound"));
            } catch (bytes memory reason) {
                // casting to 'bytes4' is safe because a custom error's first four bytes are its selector
                // forge-lint: disable-next-line(unsafe-typecast)
                assertEq(bytes4(reason), VerificationFailed.selector, "refused by the verifier's pairing check");
            }
        }
    }

    /// @notice Each checkpoint field changed alone: refused by the verifier, or by the vault's own check first.
    function test_ruleA_everyCheckpointFieldChangedAloneIsRefused() public {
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
            FerrataVault.EchoNonceNotZero.selector, // 12 echoNonce on a candidate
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
            _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(x, prover, seal);
        }
        _v040().submitCandidate(_checkpoint(), prover, seal);
        assertEq(_candidate(_checkpoint().newState).submittedAt, block.timestamp, "the unaltered checkpoint is taken");
    }

    /// @notice A forged seal: one flipped bit in any of the eight proof words, a proof of other bytes behind the right
    ///         selector, the post-F-1 rule (B) proof's real seal, a 3.0.x selector and an empty seal are all refused.
    function test_ruleA_aForgedSealIsRefused() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        for (uint256 word = 0; word < 8; word++) {
            bytes memory bad = bytes.concat(seal);
            bad[4 + 32 * word + 31] = bad[4 + 32 * word + 31] ^ 0x01;
            vm.expectRevert();
            _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, prover, bad);
        }
        bytes memory forged = bytes.concat(SELECTOR_3_1_0);
        for (uint256 i = 0; i < 8; i++) {
            forged = bytes.concat(forged, keccak256(abi.encode("a forged rule (A) proof", i)));
        }
        vm.expectRevert();
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, prover, forged);
        bytes memory other = vm.parseJsonBytes(vm.readFile(RULE_B_F1), ".seal");
        assertEq(bytes4(other), SELECTOR_3_1_0, "a real seal of the same verifier");
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, prover, other);
        bytes memory old = bytes.concat(seal);
        (old[0], old[1], old[2], old[3]) = (SELECTOR_3_0_0[0], SELECTOR_3_0_0[1], SELECTOR_3_0_0[2], SELECTOR_3_0_0[3]);
        vm.expectRevert(abi.encodeWithSelector(SelectorMismatch.selector, SELECTOR_3_0_0, SELECTOR_3_1_0));
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, prover, old);
        vm.expectRevert();
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, prover, "");
        assertEq(_candidate(c.newState).submittedAt, 0, "nothing submitted");
        _v040().submitCandidate(c, prover, seal); // control
    }

    /// @notice On another chain the real candidate is refused (the chain id is a journal word, read at call time).
    function test_ruleA_onAnotherChainItIsRefused() public {
        uint256 chain = block.chainid;
        vm.chainId(chain + 1);
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), prover, seal);
        vm.chainId(chain);
        _v040().submitCandidate(_checkpoint(), prover, seal);
    }

    /// @notice After the stop's owner trips it, the real seal is refused.
    function test_ruleA_afterTheStopTheRealSealIsRefused() public {
        RiscZeroVerifierEmergencyStop stop = RiscZeroVerifierEmergencyStop(address(vault.verifier()));
        vm.prank(freezer); // the stop's owner in this fixture
        stop.estop();
        vm.expectRevert(Pausable.EnforcedPause.selector);
        _v040().submitCandidate(_checkpoint(), prover, seal);
    }

    /// @notice F-1's exploit with the real rule (A) seal: a watcher cancels the candidate and sends the same calldata
    ///         again; the candidate still names the proof's prover.
    function test_ruleA_aWatcherWhoCancelsAndResubmitsLeavesTheProver() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        bytes memory submission = abi.encodeWithSelector(
            bytes4(
                keccak256(
                    "submitCandidate((uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32),address,bytes)"
                )
            ),
            c,
            prover,
            seal
        );
        vm.prank(relayer);
        (bool ok,) = address(vault).call(submission);
        assertTrue(ok, "the prover's submission");
        vm.prank(watcher);
        vault.cancelCandidate(c.newState);
        assertEq(_candidate(c.newState).submittedAt, 0, "cancelled");
        vm.prank(watcher);
        (ok,) = address(vault).call(submission);
        assertTrue(ok, "the watcher's copy");
        assertEq(_candidate(c.newState).prover, prover);
    }

    /// @notice What this one proof cannot do: finalise. A beacon before the wait W = delta + (t - 1) * 60 s is too
    ///         early; after it, finalising needs a second proof whose journal echoes the beacon's nonce, which the
    ///         candidate's seal is not; rule (B)'s finalisation is the wrong mode. Nothing becomes final.
    function test_ruleA_thisCandidateAloneCannotBeFinalised() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        _v040().submitCandidate(c, prover, seal);
        uint256 at = block.timestamp;
        uint256 w = WAIT + 2 * 60;
        vm.expectRevert(FerrataVault.WrongMode.selector);
        vault.finalizeAttested(c);
        // The beacon the candidate recorded, echoed: too early.
        uint256 first = vault.beaconCount() - 1;
        (, bytes32 nonce0) = vault.beacons(first);
        FerrataVault.Checkpoint memory echo = _checkpoint();
        echo.echoNonce = nonce0;
        vm.expectRevert(FerrataVault.BeaconTooEarly.selector);
        vault.finalize(first, echo, seal);
        // One second before the wait is over: too early; at the wait: the time holds, the proof does not.
        vm.warp(at + w - 1);
        vm.roll(block.number + 1);
        uint256 early = vault.recordBeacon();
        (, bytes32 nonce1) = vault.beacons(early);
        echo.echoNonce = nonce1;
        vm.expectRevert(FerrataVault.BeaconTooEarly.selector);
        vault.finalize(early, echo, seal);
        vm.warp(at + w);
        vm.roll(block.number + 1);
        uint256 late = vault.recordBeacon();
        (, bytes32 nonce2) = vault.beacons(late);
        vm.expectRevert(FerrataVault.EchoNonceMismatch.selector);
        vault.finalize(late, c, seal);
        echo.echoNonce = nonce2;
        vm.expectRevert(VerificationFailed.selector);
        vault.finalize{gas: TAMPERED_CALL_GAS}(late, echo, seal);
        assertEq(vault.finalState(), c.parentState, "nothing final");
        assertEq(vault.checkpointCount(), 0);
    }

    /// @notice What the deploy tool deploys for a v0.4.0 zone pins this program as rule (A)'s (the Sepolia template;
    ///         held to the image-id record by `python3 -I scripts/verify.py lez040-checkpoint-pins`).
    function test_ruleA_theTemplatePinsThisProgram() public view {
        string memory t = vm.readFile("script/params/sepolia-v040.template.json");
        assertEq(vm.parseJsonBytes32(t, ".checkpointImageIdA"), CHECKPOINT_LEZ040_F1_IMAGE_ID);
        assertEq(vm.parseJsonBytes32(t, ".checkpointImageIdB"), CHECKPOINT_B_LEZ040_F1_IMAGE_ID);
    }
}

/// @notice The image pin and the generations: vaults pinning rule (B)'s post-F-1 program or rule (A)'s pre-F-1 program
///         refuse this seal, as does a v5 vault (17-word journals) pinning this program.
contract ZoneV040RuleAF1WrongProgramTest is ZoneV040RuleAF1Fixture {
    function setUp() public {
        _loadRuleA();
    }

    function test_ruleA_aVaultPinningRuleBsProgramRefusesIt() public {
        _deployRuleA(CHECKPOINT_B_LEZ040_F1_IMAGE_ID);
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), prover, seal);
    }

    function test_ruleA_aVaultPinningThePreF1RuleARefusesIt() public {
        _deployRuleA(CHECKPOINT_LEZ040_PRE_F1_IMAGE_ID);
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), prover, seal);
    }

    function test_ruleA_aV5VaultRefusesIt() public {
        v5 = true;
        _deployRuleA(imageId);
        v5 = false;
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), seal);
    }

    function test_ruleA_aVaultWithOtherFloorsOrKeysRefusesIt() public {
        _deploy(FerrataVault.Mode.A, imageId, _state(keys), 4, 3);
        vm.expectRevert(FerrataVault.WrongCommitteeFloor.selector);
        _v040().submitCandidate(_checkpoint(), prover, seal);
        _deploy(FerrataVault.Mode.A, imageId, _state(_first(3)), 3, 2);
        vm.expectRevert(FerrataVault.ParentNotFinal.selector);
        _v040().submitCandidate(_checkpoint(), prover, seal);
    }
}

/// @notice The same vault at another address than the journal names: the real rule (A) seal is refused.
contract ZoneV040RuleAF1AnotherVaultTest is ZoneV040RuleAF1Fixture {
    function _vaultAddress(address) internal pure override returns (address) {
        return address(uint160(uint256(keccak256("another vault, not the rule (A) journal's"))));
    }

    function setUp() public {
        _loadRuleA();
        _deployRuleA(imageId);
    }

    function test_ruleA_aVaultAtAnotherAddressRefusesIt() public {
        assertTrue(address(vault) != address(uint160(uint256(_word(journal, 2)))), "not where the journal says");
        assertEq(vault.genesisState(), _checkpoint().parentState, "otherwise the same vault");
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(_checkpoint(), prover, seal);
    }
}
