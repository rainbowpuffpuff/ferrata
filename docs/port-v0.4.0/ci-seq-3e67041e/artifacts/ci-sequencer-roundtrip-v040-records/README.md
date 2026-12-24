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
| Sepolia fork | block 12401610 (2026-12-24T07:42:12Z, 951 s old when forked), hash `0xc559dc672a779dfd5e8e0ffaa90c0aded5f424b32058cb01103fa13946c6c45a`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0x73b9c07cda5e7ffb74c7b07807d8e6615cab0c37e80d1ed45b2f68f569b29e44` |
| deposit | 1000000000000000 wei, Ethereum tx `0x3f6ae9af7ffa271c0e6ff9d1c3787d889781ed15657da106af8e3ff45458e860` |
| claim | LEZ tx `5c2ff90a8daba375649881961a510d9756d6af6b77ec3ae75bf8f3f65259ff0e`; holding 1000000000000000 |
| burn | LEZ tx `12ea34ffe552ee97e3f9aee05f93f0e172186c3999bd57a7a6a5e3894d465c14` to `0x8F7C7893e701d2Eb249b1330239511c2480ae9fA` |
| checkpoint | burn root `0xd191c44745a6400289583894abfa4ff4a47b369079dd00dc1aea51bf68dfbfbb`, 1 burn(s), tip 43 |
| release | Ethereum tx `0x95d443f720b425807647a9fd2dd187a15eb7a9c189cc64dc48400afb2c6d0107`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12401610 (2026-12-24T07:42:12Z, 951 s old), hash 0xc559dc672a779dfd5e8e0ffaa90c0aded5f424b32058cb01103fa13946c6c45a, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 59 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x8df7bbef95… (bootstrap slot 11862080); zone tip 21 |
| vault deployed on the fork | ok | 17 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0x73b9c07cda5e7ffb74c7b07807d8e6615cab0c37e80d1ed45b2f68f569b29e44, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 1 | 0.001 ETH to the user's public /0, Ethereum tx 0x3f6ae9af7ffa271c0e6ff9d1c3787d889781ed15657da106af8e3ff45458e860; the vault's tree holds 1 leaf |
| operator import | ok | 21 | the stand-in committee finalized the fork's block 12401619; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12401619): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 9 | LEZ tx 5c2ff90a8daba375649881961a510d9756d6af6b77ec3ae75bf8f3f65259ff0e applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 3 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 9 | LEZ tx 12ea34ffe552ee97e3f9aee05f93f0e172186c3999bd57a7a6a5e3894d465c14 applied: 0.001 ETH burnt to 0x8F7C7893e701d2Eb249b1330239511c2480ae9fA; the holding is 0 |
| checkpoint journal | ok | 3 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.38700478,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_byt); 1 burn, root 0xd191c44745a6400289583894abfa4ff4a47b369079dd00dc1aea51bf68dfbfbb |
| checkpoint accepted | ok | 1 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x5abeac9b8a77c8f53cd5c8ae9ebeb48f66a709fb7ffa431c82bfa5d5b5a3f09e; burn root accepted |
| release journal | ok | 1 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 1 | Ethereum tx 0x95d443f720b425807647a9fd2dd187a15eb7a9c189cc64dc48400afb2c6d0107: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x9bbd432e73d747b03f5ce3e18430e178cece16ccaabc94678ba4c5ed3806f6c5) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

