> **This run is e2e/lezcore041's**, not CI's round trip: [`e2e/lezcore041/hook.sh`](../../lezcore041/hook.sh) ran as
> `FERRATA_CI_RT_HOOK` on CI's fork, zone and vault steps, then the user's steps through `ferrata_bridge_module` and
> `lez_core` in a headless Logos Core (no checkpoint or release). The header and the records list below are the
> summary stage's, written for CI's hook; the step table is this run's. `secrets` in lez_core's send replies were
> replaced by the hook before they were recorded. Summary: [`modules/results/lez-core-v041-2026-12-15`](../../../modules/results/lez-core-v041-2026-12-15/README.md).

# CI: the bridge round trip through a LEZ sequencer in standalone mode and a local fork of Sepolia

RFP-022 Reliability #10 (job `sequencer-roundtrip` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-roundtrip.sh`): LEZ v0.4.1's `sequencer_service` built with its `standalone` feature (its
mock Bedrock actor; no Logos Blockchain node), blocks every 3 s; anvil forking Sepolia at its finalized block of
the moment. Stand-ins, exactly: the light client's committee (anvil has no beacon chain), the vault's verifier
(the vault tests' `MockRiscZeroVerifier`, accepting only the journals the checkpoint and release guests computed
in RISC Zero dev mode, each equal to the native one), the checkpoint's chain (the sequencer's applied
transactions inscribed by `ci_zone`'s test keys), the gas drop (`seqnet-fund`).

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12345082 (2026-12-15T20:23:48Z, 985 s old), hash 0x8bb5b6e84fca71ca0a044c9320e9a1c7d303f40611f42f0ddb97a68c555d68e4, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 56 | attestation program 0x2a01b42b09… and bridge program 0xb6cafbf73b… deployed through LEZ's loader; stand-in instance 0x22fd66abfc… (bootstrap slot 11796544); zone tip 20 |
| vault deployed on the fork | ok | 16 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xda5e5d12ae58bb7f41ef4edbb7304b31e2a9f8a33be174a05314a03c6770c4ef, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| chain service (seqnet-chain), and the packages | ok | 1 | seqnet-chain up (seqnet-chain: http://127.0.0.1:18700/ (vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516, configId 0xda5e5d12ae58bb7f41ef); logosctl version pre-release-66d098d |
| Logos Core with each lez_core, probe: the bridge program's PDA as public_pda | ok | 8 | the module loaded beside each; as merged: send_generic_private_transaction: accounts_json[0] unknown kind "public_pda"; the pull request's: send_generic_private_transaction_with_accounts: wallet FFI error 1 |
| deposit (private, through the module) | ok | 1 | 0.001 ETH to the user's private /0 through the module; the vault's tree holds 1 leaf |
| operator import | ok | 20 | the stand-in committee finalized the fork's block 12345091; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12345091): 3 of 3 applied |
| fees (private) | ok | 118 | {"step":"faucet public transfer (stand-in for the gas drop)","tx":"98873307633867147169d48b46f2c2cdac8bc558fa486c9944f0aff10ca01a02","amount":"3000000000000","fee_paid_in_the_proof":null} {"step":"the user's private transfer public /0 -> private /0 (proven by LEZ's wallet)","tx":"fc03375cfa76f325970 |
| claim (private, through lez_core) | ok | 192 | LEZ tx dbd4762398ec3c0906c65a0edd7340e045a5c19fcff750d7e439a2d8f7087bc3 in block 138, reverted false; executed and proven by lez_core in 186882 ms, verified by the sequencer, the fee paid privately by Ezz73Y9kCtDTQTqBWAzFsRQVm4xvRZ4ZntqedNLFwKRW (reserve 10338094); transaction 238481 bytes, receipt 223047 |
| claim again refused | ok | 0 | refused: refused by the module (checked before sending): ALREADY_CLAIMED checked before sending: the nullifier is spent; the holding unchanged |
| burn (private, through lez_core) | ok | 166 | LEZ tx af3f00c9bb52ba54a090c78ebdf4b87d3ba4ce3fb42b115a14bdcf2f159e2afd in block 193, reverted false; executed and proven by lez_core in 159975 ms, verified by the sequencer, the fee paid privately by Ezz73Y9kCtDTQTqBWAzFsRQVm4xvRZ4ZntqedNLFwKRW (reserve 9786478); transaction 237954 bytes, receipt 223047 |
| lez_core's report | ok | 0 | {"reads":86,"reads_equal":31,"reads_unanswered":55,"reads_failed":0,"private_reads":9,"private_reads_equal":9,"sends":2,"sends_sent":2} |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

