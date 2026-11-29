// SPDX-License-Identifier: MIT OR Apache-2.0
pragma solidity ^0.8.26;

import {Script} from "forge-std/Script.sol";

import {FerrataVault} from "../src/FerrataVault.sol";
import {FerrataVaultV040} from "../src/FerrataVaultV040.sol";
import {TestToken} from "./TestToken.sol";

/// @notice The Sepolia stages of the crown run (e2e/crown/README.md) after the deployment (script/deploy.sh,
///         FERRATA_MODE=B): one function per stage (an ERC-20 deposit broadcasts mint, approve and deposit), so every
///         transaction's limit is the node's estimate (e2e/crown/sepolia.sh uses --skip-simulation and price margin).
///
///         deposit(j)          deposit j of the run: absent deposits[j].token means ETH and msg.value is the
///                             denomination + mint fee + relay fee of schedule 0. For the test ERC-20, mint that total,
///                             approve it exactly, then deposit(token, ...). Skipped if done; ERC-20 takes three txs.
///         submit()            the release candidates' two-argument submitCandidate for a 17-word journal, or
///                             FerrataVaultV040's three-argument form with the checked prover in journal word 17
///         finalizeAttested()  once the candidate's wait W = deltaAtSubmit is over (rule B: turnSeconds = 0)
///         release(i)          release i, once its burn root is final and the release delay is over; skipped if paid
///
///         Input: FERRATA_CROWN, the run's crown.json (chainId, vault, deposits[], candidate{journal, seal},
///         releases[]). Keys: none here; forge signs with ETH_KEYSTORE/ETH_PASSWORD, or --unlocked on a fork.
contract Crown is Script {
    address internal constant ETH = address(0);

    string internal json;
    FerrataVault internal vault;

    function setUp() public {
        setUpFrom(vm.envString("FERRATA_CROWN"));
    }

    /// @dev An explicit path also lets independent test cases avoid the process-global FERRATA_CROWN variable. Not an
    ///      overload of setUp: forge script runs setUp() only when no other function has that name.
    function setUpFrom(string memory path) public {
        json = vm.readFile(path);
        require(block.chainid == vm.parseJsonUint(json, ".chainId"), "crown.json is for another chain id");
        vault = FerrataVault(payable(vm.parseJsonAddress(json, ".vault")));
        require(address(vault).code.length > 0, "the vault has no code");
        require(vault.mode() == FerrataVault.Mode.B, "the vault is not a rule (B) vault");
    }

    function _at(string memory list, uint256 i, string memory field) internal pure returns (string memory) {
        return string.concat(".", list, "[", vm.toString(i), "].", field);
    }

    /// @notice What deposit j pays: the denomination plus the mint and relay fees of the schedule the deposit will be
    ///         priced under, the one in force or an announced one that is due (the vault puts it in force at the
    ///         deposit: `_feesInForce`), so a run may deposit after a fee change. The vault escrows the whole payment
    ///         and counts the mint fee in `lezFees` for the fee recipient on LEZ (ADR 0048). An absent token is native
    ///         ETH, as in every crown.json written before ERC-20 selection was added.
    function depositValue(uint256 j) public view returns (uint8 denom, uint256 total) {
        address token = _depositToken(j);
        denom = uint8(vm.parseJsonUint(json, _at("deposits", j, "denomIndex")));
        (,,,, uint256[] memory denoms) = vault.tokenConfig(token);
        (uint64 current, uint64 pendingAt) = vault.feeState(token);
        uint256 schedule = pendingAt != 0 && block.timestamp >= pendingAt ? uint256(current) + 1 : current;
        (uint256 mintFee, uint256 relayFee,,) = vault.fees(token, schedule, denom);
        total = denoms[denom] + mintFee + relayFee;
    }

    function _depositToken(uint256 j) internal view returns (address) {
        string memory key = _at("deposits", j, "token");
        return vm.keyExistsJson(json, key) ? vm.parseJsonAddress(json, key) : ETH;
    }

    function deposit(uint256 j) external {
        require(vm.parseJsonUint(json, _at("deposits", j, "j")) == j, "deposits[] is not in j order");
        address sender = msg.sender;
        if (vault.depositCount(sender) > j) return; // already made (an interrupted stage started again)
        require(vault.depositCount(sender) == j, "an earlier deposit of the run is missing");
        address token = _depositToken(j);
        (uint8 denom, uint256 total) = depositValue(j);
        bytes32 commitment = vm.parseJsonBytes32(json, _at("deposits", j, "commitment"));
        uint256 leaf = vault.nextLeafIndex();
        if (token == ETH) {
            vm.broadcast();
            vault.depositETH{value: total}(denom, commitment, uint64(j));
        } else {
            TestToken erc20 = TestToken(token);
            vm.broadcast();
            erc20.mint(sender, total);
            vm.broadcast();
            erc20.approve(address(vault), total);
            vm.broadcast();
            vault.deposit(token, denom, commitment, uint64(j));
        }
        require(vault.nextLeafIndex() == leaf + 1, "no leaf appended");
    }

    function _journal() internal view returns (bytes memory journal) {
        journal = vm.parseJsonBytes(json, ".candidate.journal");
        require(journal.length == 17 * 32 || journal.length == 18 * 32, "checkpoint journal must have 17 or 18 words");
    }

    function _checkpoint() internal view returns (FerrataVault.Checkpoint memory c) {
        bytes memory journal = _journal();
        // The rule's checkpoint is its first 17 words. V040's eighteenth word is read and checked by _prover().
        assembly ("memory-safe") {
            mstore(journal, 544)
        }
        (,,,, c) = abi.decode(journal, (bytes32, uint256, address, bytes32, FerrataVault.Checkpoint));
    }

    /// @notice LEZ v0.4.0's post-F-1 journal word 17: twelve zero bytes then a nonzero checkpoint-fee recipient.
    function _prover(bytes memory journal) internal pure returns (address prover) {
        require(journal.length == 18 * 32, "V040 checkpoint journal must have 18 words");
        bytes32 word;
        assembly ("memory-safe") {
            word := mload(add(journal, 576))
        }
        require(uint256(word) >> 160 == 0, "V040 prover word has nonzero address padding");
        prover = address(uint160(uint256(word)));
        require(prover != address(0), "V040 prover is the zero address");
    }

    /// @notice When the candidate's wait is over (0 if it was not submitted).
    function waitOver() public view returns (uint256) {
        (,,, uint32 t, uint48 submittedAt, uint32 deltaAtSubmit,,) = vault.candidates(_checkpoint().newState);
        if (submittedAt == 0) return 0;
        return uint256(submittedAt) + deltaAtSubmit + (uint256(t) - 1) * vault.turnSeconds();
    }

    function submit() external {
        bytes memory journal = _journal();
        FerrataVault.Checkpoint memory c = _checkpoint();
        bool v040 = journal.length == 18 * 32;
        address prover;
        if (v040) prover = _prover(journal);
        require(c.parentState == vault.finalState(), "the candidate does not build on the vault's final state");
        if (waitOver() != 0) return; // already submitted
        bytes memory seal = vm.parseJsonBytes(json, ".candidate.seal");
        if (v040) {
            vm.broadcast();
            FerrataVaultV040(payable(address(vault))).submitCandidate(c, prover, seal);
        } else {
            // rc3's 17-word journal and two-argument FerrataVault submission stay unchanged.
            vm.broadcast();
            vault.submitCandidate(c, seal);
        }
    }

    function finalizeAttested() external {
        FerrataVault.Checkpoint memory c = _checkpoint();
        if (vault.finalState() == c.newState) return; // already final
        uint256 over = waitOver();
        require(over != 0, "the candidate was not submitted");
        require(block.timestamp >= over, "the candidate's wait is not over");
        vm.broadcast();
        vault.finalizeAttested(c);
    }

    function release(uint256 i) external {
        FerrataVault.ReleaseRequest memory r = FerrataVault.ReleaseRequest({
            token: vm.parseJsonAddress(json, _at("releases", i, "token")),
            denomIndex: uint8(vm.parseJsonUint(json, _at("releases", i, "denomIndex"))),
            recipient: vm.parseJsonAddress(json, _at("releases", i, "recipient")),
            relayer: vm.parseJsonAddress(json, _at("releases", i, "relayer")),
            relayFee: vm.parseJsonUint(json, _at("releases", i, "relayFee")),
            burnRoot: vm.parseJsonBytes32(json, _at("releases", i, "burnRoot")),
            nullifier: vm.parseJsonBytes32(json, _at("releases", i, "nullifier"))
        });
        if (vault.nullifierUsed(r.nullifier)) return; // already paid
        (bool accepted, uint256 finalizedAt) = vault.burnRootStatus(r.burnRoot);
        require(accepted, "the burn root is not final");
        require(
            block.timestamp >= finalizedAt + vault.releaseDelayFor(r.token, vault.checkpointCount() - 1),
            "the release delay is not over"
        );
        vm.broadcast();
        vault.release(r, vm.parseJsonBytes(json, _at("releases", i, "seal")));
    }
}
