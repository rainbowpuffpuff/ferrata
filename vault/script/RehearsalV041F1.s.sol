// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {Script} from "forge-std/Script.sol";
import {console2} from "forge-std/console2.sol";
import {VerificationFailed} from "risc0/IRiscZeroVerifier.sol";

import {FerrataVault} from "../src/FerrataVault.sol";
import {FerrataVaultV040} from "../src/FerrataVaultV040.sol";

/// @notice The round trip of script/fork-rehearsal-v041.sh on the FerrataVaultV040 that script/deploy_core.py deployed
///         on an anvil fork of Sepolia (deploy/testnet/V041-REDEPLOY.md §3.7, ADR 0067: LEZ v0.4.1 is a selector tag
///         of v0.4.0's generation, so the vault is v0.4.0's post-F-1 one and its programs are v0.4.0's, kept): the LEZ
///         v0.4.1 round trip of e2e/runs/zone-bridge-v041 (four v0.4.1 sequencers on Logos Blockchain 0.4.0, its
///         deposits, claims and burns on the zone, every signature bound to the chain's zone) with its rule (B)
///         checkpoint proven once, in the run itself, by the post-F-1 checkpoint_b_lez040 over the run's input
///         followed by a checkpoint-fee recipient (test/real/fixtures/zone-bridge-v041.json): an 18-word journal
///         whose word 17 is that prover, the run's own deployer (the fixture has no prover field: the shell script
///         holds word 17 equal to the run's identity). The releases are the round trip's (release_31, kept on
///         v0.4.1). The vault is at the address the zone's configuration names, so the proofs bind it. Each function
///         is one step; the shell script runs them with the right sender (--unlocked) and warps the fork's clock
///         between them. FERRATA_OUT: the deployment record; FERRATA_FIXTURE: the fixture.
contract RehearsalV041F1 is Script {
    /// @dev A call the vault must refuse is given this much gas (a refused seal under the real verifier stays far below).
    uint256 internal constant REFUSED_CALL_GAS = 2_000_000;
    /// @dev ETH's denomination 0, as DeployVault registers it (the deposits below send it plus the relay fee).
    uint256 internal constant DENOMINATION_0 = 0.001 ether;
    /// @dev submitCandidate's two forms (overloaded, so named by signature): the inherited one FerrataVaultV040 refuses
    ///      and the post-F-1 one with the prover (deploy_core.py SUBMIT_WITH_PROVER).
    string internal constant SUBMIT_TWO =
        "submitCandidate((uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32),bytes)";
    string internal constant SUBMIT_WITH_PROVER =
        "submitCandidate((uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32),address,bytes)";

    function _vault() internal view returns (FerrataVaultV040) {
        return FerrataVaultV040(payable(vm.parseJsonAddress(vm.readFile(vm.envString("FERRATA_OUT")), ".vault")));
    }

    function _fixture() internal view returns (string memory) {
        return vm.readFile(vm.envString("FERRATA_FIXTURE"));
    }

    /// @dev The journal: tag, chain id, vault, configuration id, the 13 words of the checkpoint, and word 17, the
    ///      checkpoint-fee recipient (abi.decode refuses a word 17 that is not an address).
    function _journal()
        internal
        view
        returns (uint256 chainId, address vault, bytes32 configId, FerrataVault.Checkpoint memory c, address prover)
    {
        bytes memory journal = vm.parseJsonBytes(_fixture(), ".journal");
        require(journal.length == 18 * 32, "not an 18-word (post-F-1) journal");
        (, chainId, vault, configId, c, prover) =
            abi.decode(journal, (bytes32, uint256, address, bytes32, FerrataVault.Checkpoint, address));
    }

    function _checkpoint() internal view returns (FerrataVault.Checkpoint memory c) {
        (,,, c,) = _journal();
    }

    /// @dev The prover the journal's word 17 names (12 zero bytes, then the address): the round trip's own deployer,
    ///      which proved its checkpoint itself. The v0.4.1 fixture has no prover field, so this is the only place the
    ///      prover comes from (the shell script holds it equal to the run's identity before anything is sent).
    function _prover() internal view returns (address p) {
        (,,,, p) = _journal();
        require(p != address(0), "the journal names no prover");
    }

    function _seal() internal view returns (bytes memory) {
        return vm.parseJsonBytes(_fixture(), ".seal");
    }

    function _candidateProver(bytes32 newState) internal view returns (address p) {
        (,,,,,,, p) = _vault().candidates(newState);
    }

    function _release(uint256 i) internal view returns (FerrataVault.ReleaseRequest memory r, bytes memory seal) {
        string memory json = _fixture();
        string memory at = string.concat(".releases[", vm.toString(i), "]");
        r = FerrataVault.ReleaseRequest({
            token: vm.parseJsonAddress(json, string.concat(at, ".token")),
            denomIndex: uint8(vm.parseJsonUint(json, string.concat(at, ".denomIndex"))),
            recipient: vm.parseJsonAddress(json, string.concat(at, ".recipient")),
            relayer: vm.parseJsonAddress(json, string.concat(at, ".relayer")),
            relayFee: vm.parseJsonUint(json, string.concat(at, ".relayFee")),
            burnRoot: vm.parseJsonBytes32(json, string.concat(at, ".burnRoot")),
            nullifier: vm.parseJsonBytes32(json, string.concat(at, ".nullifier"))
        });
        seal = vm.parseJsonBytes(json, string.concat(at, ".seal"));
    }

    /// @dev What the recipient of release `i` is paid, as the fixture records it (the denomination less the fees).
    function _expectedPaid(uint256 i) internal view returns (uint256) {
        return vm.parseJsonUint(_fixture(), string.concat(".releases[", vm.toString(i), "].paidOnAnvil"));
    }

    function _refusedWith(bool ok, bytes memory ret, bytes4 selector, string memory what) internal pure {
        require(!ok, string.concat(what, ": went through"));
        require(ret.length >= 4 && bytes4(ret) == selector, string.concat(what, ": refused with another error"));
    }

    /// @notice The journal binds this vault, this chain, the vault's configuration and genesis, and names the prover;
    ///         the vault pins the proof's program and is the post-F-1 contract (its two-argument form refuses).
    function checkBinding() external view {
        (uint256 chainId, address vault, bytes32 configId, FerrataVault.Checkpoint memory c, address prover) = _journal();
        FerrataVaultV040 v = _vault();
        require(chainId == block.chainid, "the journal names another chain");
        require(vault == address(v), "the journal names another vault");
        require(configId == v.lezConfigId(), "the journal names another configuration");
        require(c.parentState == v.genesisState(), "the checkpoint does not start at the vault's genesis");
        require(prover != address(0) && prover == _prover(), "the journal names no prover");
        require(v.checkpointImageId() == vm.parseJsonBytes32(_fixture(), ".imageId"), "the vault pins another program");
        console2.log(
            string.concat(
                "FERRATA_OK binding: chain, vault, configuration and genesis are the 18-word journal's; its word 17 names ",
                "the prover ",
                vm.toString(prover)
            )
        );
    }

    /// @notice The run's two deposits (their commitments, as the zone imported them), 0.001 ETH each plus the relay fee.
    function deposits() external {
        string memory json = _fixture();
        FerrataVaultV040 v = _vault();
        for (uint64 j = 0; j < 2; j++) {
            bytes32 commitment = vm.parseJsonBytes32(json, string.concat(".commitments[", vm.toString(j), "]"));
            vm.broadcast();
            v.depositETH{value: 0.001 ether + 2e12}(0, commitment, j);
        }
        require(v.nextLeafIndex() == 2, "two deposits");
        console2.log("FERRATA_OK deposits: 2 leaves");
    }

    /// @notice What the vault refuses before the real submission (calls against the fork's state; nothing is sent):
    ///         the inherited two-argument form (ProverRequired), and the same seal under another prover, here the
    ///         sender's own address (VerificationFailed: the prover is part of what was proven).
    function refusedSubmissions() external {
        FerrataVaultV040 v = _vault();
        FerrataVault.Checkpoint memory c = _checkpoint();
        bytes memory seal = _seal();
        (bool ok, bytes memory ret) = address(v).call(abi.encodeWithSignature(SUBMIT_TWO, c, seal));
        _refusedWith(ok, ret, FerrataVaultV040.ProverRequired.selector, "submitCandidate(c, seal)");
        require(msg.sender != _prover(), "run this step as someone other than the prover");
        (ok, ret) = address(v).call{gas: REFUSED_CALL_GAS}(abi.encodeWithSignature(SUBMIT_WITH_PROVER, c, msg.sender, seal));
        _refusedWith(ok, ret, VerificationFailed.selector, "submitCandidate(c, sender, seal)");
        require(_candidateProver(c.newState) == address(0), "a candidate went in");
        console2.log(
            "FERRATA_OK refused as expected: submitCandidate(c, seal) with ProverRequired; the same seal naming the sender as prover with VerificationFailed"
        );
    }

    /// @notice The checkpoint with its post-F-1 seal, sent by the relayer (not the prover): the candidate names the
    ///         prover the proof commits, whoever sends it.
    function submit() external {
        FerrataVaultV040 v = _vault();
        FerrataVault.Checkpoint memory c = _checkpoint();
        address prover = _prover();
        bytes memory seal = _seal();
        require(bytes4(seal) == bytes4(0xe71e6620), "not a seal of RISC Zero 3.1");
        require(msg.sender != prover, "run this step as someone other than the prover");
        vm.broadcast();
        v.submitCandidate(c, prover, seal);
        require(_candidateProver(c.newState) == prover, "the candidate names another prover");
        console2.log(
            string.concat(
                "FERRATA_OK submitCandidate(c, prover, seal): accepted with its RISC Zero 3.1 seal, sent by ",
                vm.toString(msg.sender),
                ", the candidate names the prover ",
                vm.toString(prover)
            )
        );
    }

    /// @notice Internal review F-1's sequence on the deployed vault: a watcher cancels the live candidate (run as a
    ///         watcher).
    function cancel() external {
        FerrataVaultV040 v = _vault();
        FerrataVault.Checkpoint memory c = _checkpoint();
        require(_candidateProver(c.newState) == _prover(), "no candidate of the prover to cancel");
        vm.broadcast();
        v.cancelCandidate(c.newState);
        (,,,, uint48 submittedAt,,,) = v.candidates(c.newState);
        require(submittedAt == 0, "the candidate is still there");
        console2.log(string.concat("FERRATA_OK cancelCandidate by the watcher ", vm.toString(msg.sender), ": the candidate is gone"));
    }

    /// @notice F-1 continued: the watcher sends the public seal again. Naming itself as the fee recipient is refused by
    ///         the verifier; the only submission that goes in names the proof's prover, so the fees stay the prover's.
    function resubmit() external {
        FerrataVaultV040 v = _vault();
        FerrataVault.Checkpoint memory c = _checkpoint();
        address prover = _prover();
        bytes memory seal = _seal();
        require(msg.sender != prover, "run this step as the watcher");
        (bool ok, bytes memory ret) =
            address(v).call{gas: REFUSED_CALL_GAS}(abi.encodeWithSignature(SUBMIT_WITH_PROVER, c, msg.sender, seal));
        _refusedWith(ok, ret, VerificationFailed.selector, "the watcher naming itself");
        vm.broadcast();
        v.submitCandidate(c, prover, seal);
        require(_candidateProver(c.newState) == prover, "the resubmitted candidate names another prover");
        console2.log(
            string.concat(
                "FERRATA_OK the watcher's resubmission of the same seal: naming itself refused with VerificationFailed; ",
                "accepted only naming the proof's prover ",
                vm.toString(prover)
            )
        );
    }

    function finalize() external {
        FerrataVaultV040 v = _vault();
        FerrataVault.Checkpoint memory c = _checkpoint();
        vm.broadcast();
        v.finalizeAttested(c);
        require(v.finalState() == c.newState, "final state");
        (bool accepted,) = v.burnRootStatus(c.burnRoot);
        require(accepted, "burn root not accepted");
        console2.log("FERRATA_OK finalizeAttested: final; burn root accepted");
    }

    /// @notice A release that must fail with `selector` (`name` for the transcript; a call against the fork's state).
    function refused(uint256 i, bytes4 selector, string calldata name) external {
        (FerrataVault.ReleaseRequest memory r, bytes memory seal) = _release(i);
        (bool ok, bytes memory ret) = address(_vault()).call(abi.encodeCall(FerrataVault.release, (r, seal)));
        _refusedWith(ok, ret, selector, string.concat("release ", vm.toString(i)));
        console2.log(string.concat("FERRATA_OK release ", vm.toString(i), " refused as expected (", name, ")"));
    }

    function setReleasesFrozen(bool frozen) external {
        FerrataVaultV040 v = _vault();
        vm.broadcast();
        v.setReleasesFrozen(frozen);
        require((v.releasesFrozenUntil() > block.timestamp) == frozen, "the release freeze is not as set");
        console2.log(frozen ? "FERRATA_OK releases frozen" : "FERRATA_OK releases unfrozen");
    }

    /// @notice A release with its release_31 seal; the checkpoint fee it charges is owed to the checkpoint's prover.
    function release(uint256 i) external {
        FerrataVaultV040 v = _vault();
        (FerrataVault.ReleaseRequest memory r, bytes memory seal) = _release(i);
        require(bytes4(seal) == bytes4(0xe71e6620), "not a seal of RISC Zero 3.1");
        address prover = _prover();
        uint256 before = r.recipient.balance;
        uint256 owedBefore = v.owed(prover, address(0));
        vm.broadcast();
        v.release(r, seal);
        uint256 paid = r.recipient.balance - before;
        uint256 fee = v.owed(prover, address(0)) - owedBefore;
        require(fee > 0, "no checkpoint fee owed to the prover");
        require(paid > 0 && paid == _expectedPaid(i), "the recipient was not paid the amount the fixture records");
        require(paid + fee + r.relayFee == DENOMINATION_0, "payout, checkpoint fee and relay fee are not the denomination");
        console2.log(
            string.concat(
                "FERRATA_OK release ",
                vm.toString(i),
                " paid (wei) ",
                vm.toString(paid),
                "; its checkpoint fee owed to the prover (wei) ",
                vm.toString(fee)
            )
        );
    }

    /// @notice The prover, and nobody else, is owed the checkpoint fees; it claims them (run as the prover).
    function claimOwed() external {
        FerrataVaultV040 v = _vault();
        address prover = _prover();
        require(msg.sender == prover, "run this step as the prover");
        uint256 owed = v.owed(prover, address(0));
        require(owed > 0, "nothing owed to the prover");
        vm.broadcast();
        v.claimOwed(address(0));
        require(v.owed(prover, address(0)) == 0, "still owed after claimOwed");
        console2.log(
            string.concat("FERRATA_OK claimOwed by the prover ", vm.toString(prover), " paid (wei) ", vm.toString(owed))
        );
    }

    /// @notice One more deposit, of a commitment of the rehearsal's own: escrow for a forged release to try to take.
    function depositOne(bytes32 commitment) external {
        FerrataVaultV040 v = _vault();
        uint64 index = uint64(v.nextLeafIndex());
        vm.broadcast();
        v.depositETH{value: 0.001 ether + 2e12}(0, commitment, index);
        require(v.nextLeafIndex() == index + 1, "no new leaf");
        console2.log("FERRATA_OK one more deposit");
    }

    /// @dev Release 0's request with another nullifier: a burn nobody made, which no proof could bind.
    function _forged(bytes32 nullifier) internal view returns (FerrataVault.ReleaseRequest memory r, bytes memory seal) {
        (r, seal) = _release(0);
        r.nullifier = nullifier;
    }

    function forgedRefused(bytes32 nullifier, bytes4 selector) external {
        (FerrataVault.ReleaseRequest memory r, bytes memory seal) = _forged(nullifier);
        (bool ok, bytes memory ret) = address(_vault()).call(abi.encodeCall(FerrataVault.release, (r, seal)));
        _refusedWith(ok, ret, selector, "the forged release");
        console2.log("FERRATA_OK the forged release refused as expected");
    }

    function forgedRelease(bytes32 nullifier) external {
        (FerrataVault.ReleaseRequest memory r, bytes memory seal) = _forged(nullifier);
        uint256 before = r.recipient.balance;
        vm.broadcast();
        _vault().release(r, seal);
        uint256 paid = r.recipient.balance - before;
        require(paid > 0 && paid == _expectedPaid(0), "the forged release did not pay what release 0 pays");
        console2.log(string.concat("FERRATA_OK the forged release paid (wei) ", vm.toString(paid)));
    }

    /// @notice A forged checkpoint (a new state and burn root nobody attested, on the final state), sent with a prover
    ///         while a watcher's pause holds.
    function forgedCheckpointRefused(bytes4 selector) external {
        FerrataVaultV040 v = _vault();
        FerrataVault.Checkpoint memory c = _checkpoint();
        c.parentState = v.finalState();
        c.newState = keccak256("fork rehearsal v0.4.1 F-1: a state nobody attested");
        c.burnRoot = keccak256("fork rehearsal v0.4.1 F-1: burns nobody made");
        (bool ok, bytes memory ret) = address(v).call(abi.encodeWithSignature(SUBMIT_WITH_PROVER, c, _prover(), hex"00"));
        _refusedWith(ok, ret, selector, "the forged candidate");
        console2.log("FERRATA_OK the forged checkpoint refused as expected");
    }

    function pauseCheckpoints() external {
        FerrataVaultV040 v = _vault();
        vm.broadcast();
        v.pauseCheckpoints();
        require(v.checkpointsFrozenUntil() > block.timestamp, "checkpoints are not paused");
        console2.log("FERRATA_OK checkpoints paused by a watcher");
    }
}
