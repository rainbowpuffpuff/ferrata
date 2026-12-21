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
| Sepolia fork | block 12383272 (2026-12-21T13:40:24Z, 1079 s old when forked), hash `0xd73aefb8b3cf41bbd0ec76e9f3d9b106f810edbde4de9cc563ae09c31f5e073b`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xacc683f79c8111211c13449b00676647684592830264ac662db8435a66615731` |
| deposit | 1000000000000000 wei, Ethereum tx `0x6bfdba41b2e0951bd1ea2695bc6db46bb44813de92d3579a14227688a7e528fd` |
| claim | LEZ tx `e1faea6890b74abf58b15e07f431bea1db043a5d70024628f4bb043c4173d7d3`; holding 1000000000000000 |
| burn | LEZ tx `17c358870b01199c579e695ad3035777e34ad38e014479a83f832c0d69dd1551` to `0x9e7CcC1227D52B069d6b940408dad669dE077Aa6` |
| checkpoint | burn root `0xdff3c29dd6341740c1fcb88425c2270e68921bee8b44cfbf13a0810f7b7e523f`, 1 burn(s), tip 41 |
| release | Ethereum tx `0xf6bcf3fbc09baa13bd95123ac76114ca6bba6c617153110dcbe77a34cafaf5d9`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12383272 (2026-12-21T13:40:24Z, 1079 s old), hash 0xd73aefb8b3cf41bbd0ec76e9f3d9b106f810edbde4de9cc563ae09c31f5e073b, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 59 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0xcf8676c5c1… (bootstrap slot 11837504); zone tip 21 |
| vault deployed on the fork | ok | 18 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xacc683f79c8111211c13449b00676647684592830264ac662db8435a66615731, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x6bfdba41b2e0951bd1ea2695bc6db46bb44813de92d3579a14227688a7e528fd; the vault's tree holds 1 leaf |
| operator import | ok | 21 | the stand-in committee finalized the fork's block 12383281; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12383281): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 6 | LEZ tx e1faea6890b74abf58b15e07f431bea1db043a5d70024628f4bb043c4173d7d3 applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 2 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 6 | LEZ tx 17c358870b01199c579e695ad3035777e34ad38e014479a83f832c0d69dd1551 applied: 0.001 ETH burnt to 0x9e7CcC1227D52B069d6b940408dad669dE077Aa6; the holding is 0 |
| checkpoint journal | ok | 4 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.398182573,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0xdff3c29dd6341740c1fcb88425c2270e68921bee8b44cfbf13a0810f7b7e523f |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0xe44b4d71cff1ad724550e975610b5b4418855fec4fb60fa321527b3058b39dce; burn root accepted |
| release journal | ok | 1 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0xf6bcf3fbc09baa13bd95123ac76114ca6bba6c617153110dcbe77a34cafaf5d9: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x9beeb547cae2971f2726c3c709e6b9a9fcda0348d7f59b66b0d1a60f484a7e34) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

