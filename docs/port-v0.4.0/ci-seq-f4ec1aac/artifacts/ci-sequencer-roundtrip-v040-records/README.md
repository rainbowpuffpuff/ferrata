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
| Sepolia fork | block 12391813 (2026-12-22T20:04:36Z, 942 s old when forked), hash `0x13211d840da741c3663423569c38ec6e2ecf9ef1247d51ddc4d5698c25c443cd`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xd5d7463465dd4c97ddb9adddde0becf1d87a16e0e35a4c62994613606e0167c5` |
| deposit | 1000000000000000 wei, Ethereum tx `0x70ab04dc7f164cf2662dd6156b2c9a71cf3b549d0ee17391faed4f78e00935e4` |
| claim | LEZ tx `874a263fd64458e0b229e7bdf9bdc88a9d8a35acf0a20f25420310726425901d`; holding 1000000000000000 |
| burn | LEZ tx `63863a8005be42f485b4eb5df559b8ce679998ef4897478fa6a3f93f13cd92ae` to `0x18Bd91299b85d9dfE6fb9C554CBFe766577AF3f4` |
| checkpoint | burn root `0x9c91791cc29daf0d4f5dda57df245aa15c12f9b3916e918c0fd924dfcf30f425`, 1 burn(s), tip 43 |
| release | Ethereum tx `0x990abc978533559564a38597b35f2de571e11b7aa0cead37a1e9c21b29e5dd19`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12391813 (2026-12-22T20:04:36Z, 942 s old), hash 0x13211d840da741c3663423569c38ec6e2ecf9ef1247d51ddc4d5698c25c443cd, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 59 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0xb3bd7fedbc… (bootstrap slot 11845696); zone tip 21 |
| vault deployed on the fork | ok | 18 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xd5d7463465dd4c97ddb9adddde0becf1d87a16e0e35a4c62994613606e0167c5, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x70ab04dc7f164cf2662dd6156b2c9a71cf3b549d0ee17391faed4f78e00935e4; the vault's tree holds 1 leaf |
| operator import | ok | 21 | the stand-in committee finalized the fork's block 12391822; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12391822): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 9 | LEZ tx 874a263fd64458e0b229e7bdf9bdc88a9d8a35acf0a20f25420310726425901d applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 3 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 9 | LEZ tx 63863a8005be42f485b4eb5df559b8ce679998ef4897478fa6a3f93f13cd92ae applied: 0.001 ETH burnt to 0x18Bd91299b85d9dfE6fb9C554CBFe766577AF3f4; the holding is 0 |
| checkpoint journal | ok | 3 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.379663161,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x9c91791cc29daf0d4f5dda57df245aa15c12f9b3916e918c0fd924dfcf30f425 |
| checkpoint accepted | ok | 1 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x3b39e0a4bfb93e612e471dfc8c97a2b1fd8367075c67f32f493b545ebc2f38dd; burn root accepted |
| release journal | ok | 1 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 1 | Ethereum tx 0x990abc978533559564a38597b35f2de571e11b7aa0cead37a1e9c21b29e5dd19: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x9a5f5ebbae9cef973c3fd909f9f448328865fb505942cc9c744dccd8ef4d85e8) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

