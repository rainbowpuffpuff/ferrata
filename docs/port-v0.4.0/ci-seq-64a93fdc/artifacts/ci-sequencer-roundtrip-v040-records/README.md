# CI: the bridge round trip through a LEZ sequencer in standalone mode and a local fork of Sepolia

RFP-022 Reliability #10 (job `sequencer-roundtrip` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-roundtrip.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its
mock Bedrock actor; no Logos Blockchain node), blocks every 3 s; anvil forking Sepolia at its finalized block of
the moment. Stand-ins, exactly: the light client's committee (anvil has no beacon chain), the vault's verifier
(the vault tests' `MockRiscZeroVerifier`, accepting only the journals the checkpoint and release guests computed
in RISC Zero dev mode, each equal to the native one), the checkpoint's chain (the sequencer's applied
transactions inscribed by `ci_zone`'s test keys), the gas drop (`seqnet-fund`).

| | |
|---|---|
| Sepolia fork | block 12245376 (2026-11-30T19:13:12Z, 930 s old when forked), hash `0xa2d1877c900e23574e03d02039dfd1336b5cf9db54bb1927b033936d1aa216df`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0x9e45259b4c3b3f84c679825bab3182cb80d703e1c60c8163d094e1a00f191616` |
| deposit | 1000000000000000 wei, Ethereum tx `0xc9b51470444fa65aa4e5eb19696e59bce3c3629488339ff76fc58ba3a7285438` |
| claim | LEZ tx `0f179a2f0c7d03c81303d8bf065aeb76ecc2803646a8639f2b18dd9bdb4e2199`; holding 1000000000000000 |
| burn | LEZ tx `c346a739a881b09533105bcc40c0147ea43a82596acf13bfc7c79619172a8b6f` to `0x67B32d9758511ECbb9892d0F3b9e1f5871765a90` |
| checkpoint | burn root `0x15b88f42322630ce1e4b2a2e059e89ba938711d975a4ae1041f6b200d56bf6c7`, 1 burn(s), tip 36 |
| release | Ethereum tx `0x6a9cc2be1bd23ed21be2ab4afdca94637018743ee06b0d4a57801adc1d110b88`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12245376 (2026-11-30T19:13:12Z, 930 s old), hash 0xa2d1877c900e23574e03d02039dfd1336b5cf9db54bb1927b033936d1aa216df, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 56 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x6d63b24dfa… (bootstrap slot 11690048); zone tip 20 |
| vault deployed on the fork | ok | 17 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0x9e45259b4c3b3f84c679825bab3182cb80d703e1c60c8163d094e1a00f191616, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0xc9b51470444fa65aa4e5eb19696e59bce3c3629488339ff76fc58ba3a7285438; the vault's tree holds 1 leaf |
| operator import | ok | 19 | the stand-in committee finalized the fork's block 12245385; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12245385): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 5 | LEZ tx 0f179a2f0c7d03c81303d8bf065aeb76ecc2803646a8639f2b18dd9bdb4e2199 applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 0 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 4 | LEZ tx c346a739a881b09533105bcc40c0147ea43a82596acf13bfc7c79619172a8b6f applied: 0.001 ETH burnt to 0x67B32d9758511ECbb9892d0F3b9e1f5871765a90; the holding is 0 |
| checkpoint journal | ok | 2 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.271596553,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x15b88f42322630ce1e4b2a2e059e89ba938711d975a4ae1041f6b200d56bf6c7 |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x9645a511b38e1d1c08ff5327a14aa42d331da979d783f87e57b2859c4a0b0dc9; burn root accepted |
| release journal | ok | 0 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 1 | Ethereum tx 0x6a9cc2be1bd23ed21be2ab4afdca94637018743ee06b0d4a57801adc1d110b88: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x25aa0f58b2377454913f66802ec209f25b2c2686d1572d639f9aada4f1907812) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

