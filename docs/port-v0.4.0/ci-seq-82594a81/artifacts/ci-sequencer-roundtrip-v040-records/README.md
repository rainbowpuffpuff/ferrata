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
| Sepolia fork | block 12233012 (2026-11-28T23:03:48Z, 1090 s old when forked), hash `0xda3712bfb084dd6ee0b772f24043cc08d9e62b972da26d200791d57aaeaf1706`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0x9a8bf7bac78ecd66261a4eda84eef3f92545ae86190217c67bcc48eac6f592f7` |
| deposit | 1000000000000000 wei, Ethereum tx `0x564a524a070ac5854a9671d8cf2ac25ba68968a5db2a13ccf096a84fd9588467` |
| claim | LEZ tx `33d4bfc3e9bf6931a6259e9159c8564b39f9ae2d811ae7d407aba024774e86f3`; holding 1000000000000000 |
| burn | LEZ tx `a032be8764dc69923ff69a307046e24760a30521dd477ebb60a3bb7c2c9d31fd` to `0xDFa312A2Cf2fFEB9cBDA0F0414538a33F8b5109e` |
| checkpoint | burn root `0x13b473cd66a546c2bf0cc58aa4642eb41b7309e64f052b9a9d26764408eed428`, 1 burn(s), tip 36 |
| release | Ethereum tx `0xa22e6a7a1a8d8a99dd2b3b7e0e6fc37dbf8098f0590e660ce5e654db4b5eeff9`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12233012 (2026-11-28T23:03:48Z, 1090 s old), hash 0xda3712bfb084dd6ee0b772f24043cc08d9e62b972da26d200791d57aaeaf1706, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 56 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x354976d2d0… (bootstrap slot 11673664); zone tip 20 |
| vault deployed on the fork | ok | 17 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0x9a8bf7bac78ecd66261a4eda84eef3f92545ae86190217c67bcc48eac6f592f7, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 1 | 0.001 ETH to the user's public /0, Ethereum tx 0x564a524a070ac5854a9671d8cf2ac25ba68968a5db2a13ccf096a84fd9588467; the vault's tree holds 1 leaf |
| operator import | ok | 18 | the stand-in committee finalized the fork's block 12233021; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12233021): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 5 | LEZ tx 33d4bfc3e9bf6931a6259e9159c8564b39f9ae2d811ae7d407aba024774e86f3 applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 0 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 4 | LEZ tx a032be8764dc69923ff69a307046e24760a30521dd477ebb60a3bb7c2c9d31fd applied: 0.001 ETH burnt to 0xDFa312A2Cf2fFEB9cBDA0F0414538a33F8b5109e; the holding is 0 |
| checkpoint journal | ok | 2 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.31581978,"image_id":"0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f","input_byt); 1 burn, root 0x13b473cd66a546c2bf0cc58aa4642eb41b7309e64f052b9a9d26764408eed428 |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x3c10210564f11061587aac9f0ddea66a44ec017e1344bc3c19c431d2f06b293f; burn root accepted |
| release journal | ok | 0 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 1 | Ethereum tx 0xa22e6a7a1a8d8a99dd2b3b7e0e6fc37dbf8098f0590e660ce5e654db4b5eeff9: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x4a86f11b8066e299b3947e659b724b17ada44e2ee3e6cd9dab793193cfdb7445) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

