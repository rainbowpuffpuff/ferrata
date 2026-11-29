// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

// Internal review 2026-11-27 F-1 with a real proof: the LEZ v0.4.0 round trip's rule (B) checkpoint
// (e2e/runs/zone-bridge-v040/: four v0.4.0 sequencers on a Logos Blockchain 0.4.0-rc.2 node, blocks 26..=114, three
// of four attestations, n = 4, t = 3) proven again with the post-F-1 checkpoint_b_lez040, its input followed by a
// checkpoint-fee recipient, and wrapped to Groth16 under RISC Zero 3.1 (e2e/runs/zone-bridge-v040-f1/). Its journal is
// the round trip's 17 words followed by word 17, the prover. The vault is FerrataVaultV040 in mode (B), floors nMin 4
// and tMin 3, genesis = the zone's state at T0 over its four keys, behind RISC Zero's Groth16 verifier 3.1.0 and its
// emergency stop, at the address and chain id the journal names; the round trip's two releases (release_31, their
// seals unchanged: the same statements on the same vault address) are paid against the checkpoint's burn root.

import {VerificationFailed} from "risc0/IRiscZeroVerifier.sol";

import {FerrataVault} from "../../src/FerrataVault.sol";
import {FerrataVaultV040} from "../../src/FerrataVaultV040.sol";
import {RuleBMultiFixture} from "./RuleBMulti.t.sol";

contract ZoneBridgeV040F1Test is RuleBMultiFixture {
    /// @dev docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168: checkpoint_b_lez040 after F-1 (journal word 17).
    bytes32 internal constant CHECKPOINT_B_LEZ040_F1_IMAGE_ID =
        0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b;
    /// @dev The same rule's program before F-1 (17 words): the round trip's own proof (zone-bridge-v040.json).
    bytes32 internal constant CHECKPOINT_B_LEZ040_PRE_F1_IMAGE_ID =
        0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f;
    bytes32 internal constant RELEASE_IMAGE_ID = 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd;
    string internal constant PRE_F1 = "test/real/fixtures/zone-bridge-v040.json";
    /// ETH's checkpoint fee for denomination 0 (0.001 ETH), as DeployVault registers it.
    uint256 internal constant CHECKPOINT_FEE_0 = 1e12;

    address internal prover;
    address internal relayer = makeAddr("F-1 relayer");
    bool internal v5;

    function _path() internal pure override returns (string memory) {
        return "test/real/fixtures/zone-bridge-v040-f1.json";
    }

    /// @dev FerrataVaultV040, or FerrataVault (v5) while `v5` is set (`_deployV5`). ZoneBridgeV040Exits.t.sol runs this
    ///      suite on FerrataVaultV040Exits.
    function _vaultCreationCode() internal view virtual override returns (bytes memory) {
        return v5 ? type(FerrataVault).creationCode : type(FerrataVaultV040).creationCode;
    }

    function _releaseImageId() internal pure override returns (bytes32) {
        return RELEASE_IMAGE_ID;
    }

    function setUp() public {
        _load();
        require(imageId == CHECKPOINT_B_LEZ040_F1_IMAGE_ID, "the fixture's checkpoint image is not the post-F-1 one");
        prover = vm.parseJsonAddress(vm.readFile(_path()), ".prover");
        _deploy(FerrataVault.Mode.B, imageId, _state(keys), 4, 3);
        _registerAndDeposit(vault);
    }

    function _v040() internal view returns (FerrataVaultV040) {
        return FerrataVaultV040(payable(address(vault)));
    }

    /// @dev ETH as DeployVault registers it (0.001 / 0.01 / 0.1 ETH; relay fee 0.2 %, checkpoint fee 0.1 %; lezUnit
    ///      1e12; no caps; release delay 120 s) and the run's two deposits (ZoneBridgeRc3Multi.t.sol's registration).
    function _registerAndDeposit(FerrataVault v) internal {
        uint256[] memory d = new uint256[](3);
        (d[0], d[1], d[2]) = (0.001 ether, 0.01 ether, 0.1 ether);
        uint256[] memory relay = new uint256[](3);
        (relay[0], relay[1], relay[2]) = (2e12, 2e13, 2e14);
        uint256[] memory fees = new uint256[](3);
        (fees[0], fees[1], fees[2]) = (CHECKPOINT_FEE_0, 1e13, 1e14);
        FerrataVault.CapParams memory unlimited =
            FerrataVault.CapParams({capacity: type(uint256).max, refillPerSecond: 0});
        vm.prank(admin);
        v.registerToken(
            address(0),
            FerrataVault.TokenParams({
                denominations: d,
                relayFees: relay,
                lezUnit: 1e12,
                unitWeight: 3000,
                depositCap: unlimited,
                releaseCap: unlimited,
                releaseDelay: 120,
                lezDefinition: bytes32(0),
                decimals: 18,
                checkpointFees: fees
            })
        );
        string memory json = vm.readFile(_path());
        address depositor = vm.parseJsonAddress(json, ".depositor");
        vm.deal(depositor, 1 ether);
        for (uint64 j = 0; j < 2; j++) {
            bytes32 commitment = vm.parseJsonBytes32(json, string.concat(".commitments[", vm.toString(j), "]"));
            vm.prank(depositor);
            v.depositETH{value: 0.001 ether + 2e12}(0, commitment, j);
        }
    }

    function _releaseAt(uint256 i) internal view returns (FerrataVault.ReleaseRequest memory r, bytes memory s) {
        string memory json = vm.readFile(_path());
        string memory p = string.concat(".releases[", vm.toString(i), "]");
        r = FerrataVault.ReleaseRequest({
            token: vm.parseJsonAddress(json, string.concat(p, ".token")),
            denomIndex: uint8(vm.parseJsonUint(json, string.concat(p, ".denomIndex"))),
            recipient: vm.parseJsonAddress(json, string.concat(p, ".recipient")),
            relayer: vm.parseJsonAddress(json, string.concat(p, ".relayer")),
            relayFee: vm.parseJsonUint(json, string.concat(p, ".relayFee")),
            burnRoot: vm.parseJsonBytes32(json, string.concat(p, ".burnRoot")),
            nullifier: vm.parseJsonBytes32(json, string.concat(p, ".nullifier"))
        });
        s = vm.parseJsonBytes(json, string.concat(p, ".seal"));
    }

    function _candidateProver(bytes32 newState) internal view returns (address p) {
        (,,,,,,, p) = vault.candidates(newState);
    }

    function _finalThenBothReleases(FerrataVault.Checkpoint memory c) internal {
        vm.warp(block.timestamp + WAIT);
        vm.prank(makeAddr("anyone"));
        vault.finalizeAttested(c);
        vm.warp(block.timestamp + 121);
        for (uint256 i = 0; i < 2; i++) {
            (FerrataVault.ReleaseRequest memory r, bytes memory s) = _releaseAt(i);
            vm.prank(relayer);
            vault.release(r, s);
        }
    }

    /// @notice The proof's journal is the round trip's (proven before F-1) word for word, then the prover's word; the
    ///         input it was proven over is the round trip's followed by the prover (e2e/runs/zone-bridge-v040-f1/).
    function test_f1real_theJournalIsTheRoundTripsThenTheProver() public view {
        bytes memory before = vm.parseJsonBytes(vm.readFile(PRE_F1), ".journal");
        assertEq(before.length, 17 * 32);
        assertEq(journal.length, 18 * 32);
        assertEq(this.slice(journal, 0, 17 * 32), before, "words 0-16: the round trip's journal");
        assertEq(bytes32(this.slice(journal, 17 * 32, 18 * 32)), bytes32(uint256(uint160(prover))), "word 17");
        assertTrue(prover != address(0));
        FerrataVault.Checkpoint memory c = _checkpoint();
        assertEq(c.n, 4);
        assertEq(c.t, 3);
        assertEq(c.parentState, vault.genesisState());
        assertEq(c.burnCount, 2);
        assertEq(c.tipId, tipId);
        assertEq(c.tipHash, tipHash);
    }

    function slice(bytes calldata b, uint256 from, uint256 to) external pure returns (bytes memory) {
        return b[from:to];
    }

    /// @notice Under RISC Zero's real verifier: the seal is accepted with the prover its journal names, sent by
    ///         anyone; the checkpoint is final after the wait; both releases are paid and each credits the checkpoint
    ///         fee to the prover, never to the submitter, the finaliser or the releases' relayer. The prover claims it.
    function test_f1real_acceptedUnderItsProver_finalAndBothReleasesPayTheProver() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        vm.prank(relayer);
        uint256 g = gasleft();
        _v040().submitCandidate(c, prover, seal);
        emit log_named_uint("submitCandidate(c, prover, seal) gas, real verifier", g - gasleft());
        assertEq(_candidateProver(c.newState), prover);
        _finalThenBothReleases(c);
        assertEq(vault.finalState(), c.newState);
        assertEq(vault.owed(prover, address(0)), 2 * CHECKPOINT_FEE_0, "both releases' checkpoint fees");
        assertEq(vault.owed(relayer, address(0)), 0);
        uint256 before = prover.balance;
        vm.prank(prover);
        vault.claimOwed(address(0));
        assertEq(prover.balance, before + 2 * CHECKPOINT_FEE_0);
    }

    /// @notice The same seal under another prover, the zero prover or the inherited two-argument form is refused: the
    ///         prover is part of what was proven.
    function test_f1real_refusedUnderAnotherProver() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, relayer, seal);
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, address(uint160(prover) ^ 1), seal);
        vm.expectRevert(FerrataVault.ZeroAddress.selector);
        _v040().submitCandidate(c, address(0), seal);
        vm.expectRevert(FerrataVaultV040.ProverRequired.selector);
        vault.submitCandidate(c, seal);
        assertEq(_candidateProver(c.newState), address(0), "nothing submitted");
    }

    /// @notice F-1's exploit with the real seal: a watcher cancels the candidate and sends the same calldata again; the
    ///         candidate still names the proof's prover, and the releases pay the prover, not the watcher.
    function test_f1real_aWatcherWhoCancelsAndResubmitsIsNotPaid() public {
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
        vm.prank(watcher);
        (ok,) = address(vault).call(submission);
        assertTrue(ok, "the watcher's copy");
        assertEq(_candidateProver(c.newState), prover);
        _finalThenBothReleases(c);
        assertEq(vault.owed(prover, address(0)), 2 * CHECKPOINT_FEE_0);
        assertEq(vault.owed(watcher, address(0)), 0);
    }

    /// @notice The generations do not mix: a v5 vault (17-word journals) pinning the post-F-1 program refuses this
    ///         seal, and a FerrataVaultV040 pinning the pre-F-1 program refuses the round trip's own 17-word seal.
    function test_f1real_theV5VaultRefusesIt_andV040RefusesThePreF1Seal() public {
        FerrataVault.Checkpoint memory c = _checkpoint();
        bytes memory preSeal = vm.parseJsonBytes(vm.readFile(PRE_F1), ".seal");
        _deployV5(imageId);
        vm.expectRevert(VerificationFailed.selector);
        vault.submitCandidate{gas: TAMPERED_CALL_GAS}(c, seal);
        _deploy(FerrataVault.Mode.B, CHECKPOINT_B_LEZ040_PRE_F1_IMAGE_ID, _state(keys), 4, 3);
        vm.expectRevert(VerificationFailed.selector);
        _v040().submitCandidate{gas: TAMPERED_CALL_GAS}(c, prover, preSeal);
    }

    function _deployV5(bytes32 id) internal {
        v5 = true;
        _deploy(FerrataVault.Mode.B, id, _state(keys), 4, 3);
        v5 = false;
    }

    /// @notice What the deploy tool deploys for a v0.4.0 zone pins this program: the Sepolia template and deploy_core.py
    ///         (held to the image-id record by `python3 -I scripts/verify.py lez040-checkpoint-pins`).
    function test_f1real_theTemplatePinsThisProgram() public view {
        string memory t = vm.readFile("script/params/sepolia-v040.template.json");
        assertEq(vm.parseJsonBytes32(t, ".checkpointImageIdB"), CHECKPOINT_B_LEZ040_F1_IMAGE_ID);
        assertEq(vm.parseJsonBytes32(t, ".releaseImageId"), RELEASE_IMAGE_ID);
    }
}
