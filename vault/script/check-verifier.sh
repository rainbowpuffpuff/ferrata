#!/usr/bin/env bash
# The Groth16 verifier behind a vault's emergency stop, read from the chain (nothing is sent):
#   SELECTOR() 0x2f34b762  RISC Zero's own deployed verifier 3.2.0: ok only if its code hash is the one of
#                          script/params/verifier-32.json (the code on mainnet and Sepolia at 0x1C41…d7d3, equal to a
#                          build of risc0-ethereum v3.2.0), behind our stop as below. The only release without a known
#                          forgery (GHSA-q269-jqj2-29mg, 15 December 2026; docs/decisions/0070-risc-zero-3-2-verifier.md);
#   SELECTOR() 0xe71e6620  verifier 3.1.0, which accepts forged receipts since that advisory. The answer is "ok" with
#                          that sentence, for the test vaults deployed before it, and only if, too, the verifier's code is RISC Zero's 3.1.0 as
#                          script/DeployVault.s.sol deploys it, the stop's code is RISC Zero's emergency stop (its one
#                          immutable, the wrapped verifier's address, masked), the stop has no owner (nobody can trip
#                          it at will) and it is not tripped: the code hashes of script/params/verifier-31.json, which
#                          test/VerifierCode.t.sol computes from vault/lib.lock's risc0-ethereum v3.1.0 (internal review
#                          of 27 November 2026, S-3: a contract answering SELECTOR() and VERSION() passed before);
#   SELECTOR() 0x73c457ba  verifier 3.0.0, which accepts forged claims (GHSA-mm6c-35cm-g4x2): ok only while the vault's
#                          deposit and release caps both read 0 (the four vaults of November 2026, capped by the owner
#                          on 21 November 2026: docs/security/risc0-groth16-advisory-2026-11-21); else FAIL;
#   anything else          FAIL.
#
#   script/check-verifier.sh VAULT RPC_URL        exit 0 (ok) or 1 (FAIL)
set -euo pipefail
vault="${1:?vault address}"; rpc="${2:?RPC URL}"
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
call() { cast call "$@" --rpc-url "$rpc"; }
stop="$(call "$vault" 'verifier()(address)')"
groth16="$(call "$stop" 'verifier()(address)')"
sel="$(call "$groth16" 'SELECTOR()(bytes4)')"
pin() { python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' \
  "$(dirname "$0")/params/$1" "$2"; }
fail() { echo "FAIL  $*"; exit 1; }
case "$sel" in
  0x2f34b762|0xe71e6620)
    if [ "$sel" = 0x2f34b762 ]; then version=3.2.0; pins=verifier-32.json; else version=3.1.0; pins=verifier-31.json; fi
    # keccak256 of eth_getCode, not `cast codehash` (which asks for eth_getProof, which not every endpoint serves).
    gcode="$(cast code "$groth16" --rpc-url "$rpc")" || fail "Groth16 verifier $groth16: its code could not be read"
    [ "$(cast keccak "$gcode")" = "$(pin "$pins" groth16CodeHash)" ] ||
      fail "Groth16 verifier $groth16: selector $sel but not RISC Zero $version's code"
    code="$(cast code "$stop" --rpc-url "$rpc")" || fail "emergency stop $stop: its code could not be read"
    code="$(printf '%s' "$code" | tr 'A-F' 'a-f')"
    wrapped="$(printf '%s' "${groth16#0x}" | tr 'A-F' 'a-f')"
    case "$code" in *"$wrapped"*) ;; *) fail "emergency stop $stop: its code does not hold the verifier it names" ;; esac
    [ "$(cast keccak "${code//$wrapped/0000000000000000000000000000000000000000}")" = "$(pin verifier-31.json stopMaskedCodeHash)" ] ||
      fail "emergency stop $stop: not RISC Zero's emergency stop code"
    [ "$(call "$stop" 'owner()(address)')" = 0x0000000000000000000000000000000000000000 ] ||
      fail "emergency stop $stop: it has an owner, who can trip it and end releases and refunds for good"
    [ "$(call "$stop" 'paused()(bool)')" = false ] || fail "emergency stop $stop: tripped"
    echo "ok    Groth16 verifier $groth16: RISC Zero $version (selector $sel, code as pinned), behind RISC Zero's emergency stop $stop (owner renounced, not tripped)"
    [ "$version" = 3.2.0 ] || echo "note  verifier 3.1.0 accepts forged receipts (GHSA-q269-jqj2-29mg, 15 December 2026): test tokens only" ;;
  0x73c457ba)
    dcap="$(call "$vault" 'globalCap(uint8)(uint256,uint256,uint256)' 0 | head -n 1 | awk '{print $1}')"
    rcap="$(call "$vault" 'globalCap(uint8)(uint256,uint256,uint256)' 1 | head -n 1 | awk '{print $1}')"
    if [ "$dcap" = 0 ] && [ "$rcap" = 0 ]; then
      echo "ok    Groth16 verifier $groth16: selector 0x73c457ba (RISC Zero 3.0.0), and the vault's deposit and release caps are 0"
    else
      echo "FAIL  Groth16 verifier $groth16: selector 0x73c457ba (RISC Zero 3.0.0, forgeable) with caps not both 0: deposit $dcap, release $rcap"
      exit 1
    fi ;;
  *) echo "FAIL  Groth16 verifier $groth16: selector $sel"; exit 1 ;;
esac
