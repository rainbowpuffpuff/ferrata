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
| Sepolia fork | block 12400025 (2026-12-24T02:03:00Z, 1037 s old when forked), hash `0x44b9c5a7e6b5708c1334ad79581e433a4fff715656c601c2fd2d0f02bf533a08`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xea1bb44812b6843575e59bbb84109cfb84873aed93df57cdeaab7741e25c45ba` |
| deposit | 1000000000000000 wei, Ethereum tx `0x65ee773633901c88b748c902a125cf9800a0dd7accf9ffc8995597115536bf1f` |
| claim | LEZ tx `7d416edfc1f7ff50fff6a31729c3dce5313ab611e7f57cd1cba33d5a0a769e93`; holding 1000000000000000 |
| burn | LEZ tx `72bdc9585cf1258c27576c7c7c4b3f17874b493cf3a95e0dd7a8acd4a6aa59e5` to `0x4474BaAa9ECd744FFFd61Bf91b8443384A9Ce4A9` |
| checkpoint | burn root `0x0dcb71bd55e0f19c94f2020d18b5d8306f3a0e89dc0bd7f4ceaedf95d5d2dc18`, 1 burn(s), tip 41 |
| release | Ethereum tx `0xd5a4b5b6f4923e5bc54b6936bab279bb0de201ca9236c24ab7afcaf58a5b24f5`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 1 | Sepolia block 12400025 (2026-12-24T02:03:00Z, 1037 s old), hash 0x44b9c5a7e6b5708c1334ad79581e433a4fff715656c601c2fd2d0f02bf533a08, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 60 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x8931fd2086… (bootstrap slot 11853888); zone tip 21 |
| vault deployed on the fork | ok | 17 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xea1bb44812b6843575e59bbb84109cfb84873aed93df57cdeaab7741e25c45ba, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x65ee773633901c88b748c902a125cf9800a0dd7accf9ffc8995597115536bf1f; the vault's tree holds 1 leaf |
| operator import | ok | 19 | the stand-in committee finalized the fork's block 12400034; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12400034): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 9 | LEZ tx 7d416edfc1f7ff50fff6a31729c3dce5313ab611e7f57cd1cba33d5a0a769e93 applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 3 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 7 | LEZ tx 72bdc9585cf1258c27576c7c7c4b3f17874b493cf3a95e0dd7a8acd4a6aa59e5 applied: 0.001 ETH burnt to 0x4474BaAa9ECd744FFFd61Bf91b8443384A9Ce4A9; the holding is 0 |
| checkpoint journal | ok | 4 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.356897819,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x0dcb71bd55e0f19c94f2020d18b5d8306f3a0e89dc0bd7f4ceaedf95d5d2dc18 |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x086bc4a49ddf2904907545f6ad11306842c5a548d2f0039dd3dd0b738320b5c1; burn root accepted |
| release journal | ok | 1 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 1 | Ethereum tx 0xd5a4b5b6f4923e5bc54b6936bab279bb0de201ca9236c24ab7afcaf58a5b24f5: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0xbbbbfdd33e4cf63002e6869e2ee63c5fe8cf63a53dc497c3c0e751431432162d) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

