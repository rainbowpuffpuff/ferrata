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
| Sepolia fork | block 12404363 (2026-12-24T17:31:00Z, 1084 s old when forked), hash `0x05ff1132505426bb89668bf40bf79a944be85cabcd2012edcb72c7f55bcc7e7b`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0xDc28aA978E3ef24aEd0358e8a313bd13E6FBa9f1` (rule B), configId `0xb0ccb2dcb5dbe259eccb3eec2f6d7b875d003cc5e0a95e133ace25c8e6f0f97a` |
| deposit | 1000000000000000 wei, Ethereum tx `0x675650be83aae015e9b46d0b8fa65ef0a1d598a823649ba5cdc352294999cc3f` |
| claim | LEZ tx `eb7d515d390e526f3e237c5a5a4afcc92d86fd81794641fdf5bc9597920ee097`; holding 1000000000000000 |
| burn | LEZ tx `18277bf5dc972d23dd3d067a457d230bd125476fcf184d8dd67fa5b58a3e2653` to `0xF230f33Ae801f7D6f9E36cb16BF895e8eb9024B6` |
| checkpoint | burn root `0xe0dc848fd59927b6b3700b1603bf44b6462fa10800288b0a3f3b26e149741f02`, 1 burn(s), tip 41 |
| release | Ethereum tx `0x4d815e11c8613266b5fa29c8fa7cfff9b7d1e6ca347ed7427511b9f49a4edf0b`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12404363 (2026-12-24T17:31:00Z, 1084 s old), hash 0x05ff1132505426bb89668bf40bf79a944be85cabcd2012edcb72c7f55bcc7e7b, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 58 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x8df7bbef95… (bootstrap slot 11862080); zone tip 21 |
| vault deployed on the fork | ok | 17 | vault 0xDc28aA978E3ef24aEd0358e8a313bd13E6FBa9f1 (rule B), configId 0xb0ccb2dcb5dbe259eccb3eec2f6d7b875d003cc5e0a95e133ace25c8e6f0f97a, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3 (code hash 0xececb40f39ccc142a3c462146c65a592be21736aa7730c5da04c0b00ca3d8f25) checked by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 1 | 0.001 ETH to the user's public /0, Ethereum tx 0x675650be83aae015e9b46d0b8fa65ef0a1d598a823649ba5cdc352294999cc3f; the vault's tree holds 1 leaf |
| operator import | ok | 18 | the stand-in committee finalized the fork's block 12404371; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12404371): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 9 | LEZ tx eb7d515d390e526f3e237c5a5a4afcc92d86fd81794641fdf5bc9597920ee097 applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 4 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 8 | LEZ tx 18277bf5dc972d23dd3d067a457d230bd125476fcf184d8dd67fa5b58a3e2653 applied: 0.001 ETH burnt to 0xF230f33Ae801f7D6f9E36cb16BF895e8eb9024B6; the holding is 0 |
| checkpoint journal | ok | 3 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.351776869,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0xe0dc848fd59927b6b3700b1603bf44b6462fa10800288b0a3f3b26e149741f02 |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0xe14cbcc58d5b72f464214f97d0a2e6e77983eb238b5b32aef80c2d92a90c6a58; burn root accepted |
| release journal | ok | 2 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0x4d815e11c8613266b5fa29c8fa7cfff9b7d1e6ca347ed7427511b9f49a4edf0b: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0xd90f3f7fc65f1220135372fad8fcc7d40852578904476b44ea3cab37488df71d) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

