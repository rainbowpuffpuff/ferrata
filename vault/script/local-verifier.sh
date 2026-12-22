# Sourced by the scripts that run the bridge on a local chain: RISC Zero's Groth16 verifier 3.2.0 on that chain, and the
# nonce DeployVault.s.sol's vault gets there.
#
# A new vault uses RISC Zero's own verifier 3.2.0 at its own address (docs/decisions/0070-risc-zero-3-2-verifier.md). A
# fresh anvil has no code there, and neither has a fork of Sepolia from before that verifier's deployment; DeployVault
# then stops, because the verifier it could deploy itself is 3.1.0, which accepts forged proofs and refuses the seals of
# 3.2.0's prover.

_FERRATA_VERIFIER_32="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/test/real/fixtures/risc0-verifier-3.2.0.json"

# risc0_verifier_on_anvil RPC: that verifier on the anvil behind RPC, if it is not there yet: the runtime code read from
# Ethereum (the vault tests' fixture), then the chain's code held to the hash DeployVault pins. The contract keeps
# nothing in storage (its parameters are in its code), so the copy answers as the original does.
risc0_verifier_on_anvil() {
  local at want
  at="$(jq -r .address "$_FERRATA_VERIFIER_32")"; want="$(jq -r .codeHash "$_FERRATA_VERIFIER_32")"
  if [ "$(cast code "$at" --rpc-url "$1")" = 0x ]; then
    cast rpc anvil_setCode "$at" "$(jq -r .runtime "$_FERRATA_VERIFIER_32")" --rpc-url "$1" > /dev/null || return 1
  fi
  [ "$(cast keccak "$(cast code "$at" --rpc-url "$1")")" = "$want" ] \
    || { echo "risc0_verifier_on_anvil: the code at $at is not RISC Zero's Groth16 verifier 3.2.0" >&2; return 1; }
}

# ferrata_vault_nonce RPC DEPLOYER: the nonce DeployVault creates the vault with: the deployer's own + 2 (after the stop
# and the library) where RISC Zero's verifier 3.2.0 is on the chain; + 3 where DeployVault deploys 3.1.0 first
# (FERRATA_VERIFIER=3.1.0, or chain 31337 without 3.2.0). The test token is the creation after the vault.
ferrata_vault_nonce() {
  local n at
  n="$(cast nonce "$2" --rpc-url "$1")" || return 1
  at="$(jq -r .address "$_FERRATA_VERIFIER_32")"
  if [ "${FERRATA_VERIFIER:-3.2.0}" != 3.1.0 ] && [ "$(cast code "$at" --rpc-url "$1")" != 0x ]; then echo $((n + 2)); else echo $((n + 3)); fi
}
