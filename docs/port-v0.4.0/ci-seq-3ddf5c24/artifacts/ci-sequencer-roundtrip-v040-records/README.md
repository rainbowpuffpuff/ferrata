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
| Sepolia fork | block 12380329 (2026-12-21T03:06:48Z, 1148 s old when forked), hash `0x4e5dadc8e04d3fa9071e5a00188745d5bec0b021fbc6f8911934965a0118db9e`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xacc683f79c8111211c13449b00676647684592830264ac662db8435a66615731` |
| deposit | 1000000000000000 wei, Ethereum tx `0x0c52a20cfc2a23acc7e30f58c38c6444c1c6cb7876940bbe094a3698626f636b` |
| claim | LEZ tx `bc2b86d60dcea7436c5d0e001cb8735b0ab186430998ae95ca96e779f408f54a`; holding 1000000000000000 |
| burn | LEZ tx `65331f73a1f95b89dd51679730eaaeb55a65e66c302791c1f6ed89277b457fa3` to `0xd0996909D3A35e0097Fc5D3AAB72D89314a88448` |
| checkpoint | burn root `0x17154e959b066e53fbec2100a64c111fbdbbc6615c4de2eca1b1a13890b555e4`, 1 burn(s), tip 40 |
| release | Ethereum tx `0xbd14cbef550c7ea8fa1961721ac9fc7eb599fd62ea7524cb802d062abc71f552`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 1 | Sepolia block 12380329 (2026-12-21T03:06:48Z, 1148 s old), hash 0x4e5dadc8e04d3fa9071e5a00188745d5bec0b021fbc6f8911934965a0118db9e, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 60 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0xcf8676c5c1… (bootstrap slot 11837504); zone tip 21 |
| vault deployed on the fork | ok | 17 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xacc683f79c8111211c13449b00676647684592830264ac662db8435a66615731, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x0c52a20cfc2a23acc7e30f58c38c6444c1c6cb7876940bbe094a3698626f636b; the vault's tree holds 1 leaf |
| operator import | ok | 22 | the stand-in committee finalized the fork's block 12380338; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12380338): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 6 | LEZ tx bc2b86d60dcea7436c5d0e001cb8735b0ab186430998ae95ca96e779f408f54a applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 2 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 6 | LEZ tx 65331f73a1f95b89dd51679730eaaeb55a65e66c302791c1f6ed89277b457fa3 applied: 0.001 ETH burnt to 0xd0996909D3A35e0097Fc5D3AAB72D89314a88448; the holding is 0 |
| checkpoint journal | ok | 4 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.409244606,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x17154e959b066e53fbec2100a64c111fbdbbc6615c4de2eca1b1a13890b555e4 |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0xacffe4ffd7f98b2b91a785ce31839900699986e17ac64f904fbfd80dd1861ad4; burn root accepted |
| release journal | ok | 0 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 1 | Ethereum tx 0xbd14cbef550c7ea8fa1961721ac9fc7eb599fd62ea7524cb802d062abc71f552: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x9beeb547cae2971f2726c3c709e6b9a9fcda0348d7f59b66b0d1a60f484a7e34) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

