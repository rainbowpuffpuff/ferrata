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
| Sepolia fork | block 12398378 (2026-12-23T20:11:00Z, 860 s old when forked), hash `0x4c7228e8c7491e52bbc9040bd79f01a2ea040d6b46412baf7c09e14d918b74a0`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xea1bb44812b6843575e59bbb84109cfb84873aed93df57cdeaab7741e25c45ba` |
| deposit | 1000000000000000 wei, Ethereum tx `0x1a851ddb92e21d4d86cbc629a2bd9085113aa1e490ed0366c98293af4d4617d3` |
| claim | LEZ tx `43e13d74e6c920edf2b340a380ffb44811c97b47f7e7c71bfaeb8dfa178a913b`; holding 1000000000000000 |
| burn | LEZ tx `e3e24cd4c6f62c13ca8e44680fb4e057b5ca9d20903a142b3c2186f5092b5078` to `0xdEf5Fa75aed2A78c526DFf21AF42E42c1703a5e9` |
| checkpoint | burn root `0x8f1bd7ba5ae9deea0b04adfd43a2a89a5e564da043f3fba0562ed48931c1d352`, 1 burn(s), tip 40 |
| release | Ethereum tx `0xc99580f85d89f50a50667f194a7ac576e81076f3cb0787d3a160fae18e1d945c`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12398378 (2026-12-23T20:11:00Z, 860 s old), hash 0x4c7228e8c7491e52bbc9040bd79f01a2ea040d6b46412baf7c09e14d918b74a0, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 57 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x8931fd2086… (bootstrap slot 11853888); zone tip 20 |
| vault deployed on the fork | ok | 16 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xea1bb44812b6843575e59bbb84109cfb84873aed93df57cdeaab7741e25c45ba, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x1a851ddb92e21d4d86cbc629a2bd9085113aa1e490ed0366c98293af4d4617d3; the vault's tree holds 1 leaf |
| operator import | ok | 20 | the stand-in committee finalized the fork's block 12398387; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12398387): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 8 | LEZ tx 43e13d74e6c920edf2b340a380ffb44811c97b47f7e7c71bfaeb8dfa178a913b applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 4 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 7 | LEZ tx e3e24cd4c6f62c13ca8e44680fb4e057b5ca9d20903a142b3c2186f5092b5078 applied: 0.001 ETH burnt to 0xdEf5Fa75aed2A78c526DFf21AF42E42c1703a5e9; the holding is 0 |
| checkpoint journal | ok | 3 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.365498746,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x8f1bd7ba5ae9deea0b04adfd43a2a89a5e564da043f3fba0562ed48931c1d352 |
| checkpoint accepted | ok | 1 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x9d4c29854b8e261600fe9894ceacce8add921489da27a7b00419302354f1e1fa; burn root accepted |
| release journal | ok | 1 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0xc99580f85d89f50a50667f194a7ac576e81076f3cb0787d3a160fae18e1d945c: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0xbbbbfdd33e4cf63002e6869e2ee63c5fe8cf63a53dc497c3c0e751431432162d) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

