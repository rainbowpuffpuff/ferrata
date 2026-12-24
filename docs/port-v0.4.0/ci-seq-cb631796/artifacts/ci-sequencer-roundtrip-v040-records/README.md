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
| Sepolia fork | block 12405446 (2026-12-24T21:21:24Z, 846 s old when forked), hash `0xbb2acc9c2e1f363c1b490a9cfdffe0a134bea2dc9a742ac36704bba6154f70f7`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0xDc28aA978E3ef24aEd0358e8a313bd13E6FBa9f1` (rule B), configId `0xb0ccb2dcb5dbe259eccb3eec2f6d7b875d003cc5e0a95e133ace25c8e6f0f97a` |
| deposit | 1000000000000000 wei, Ethereum tx `0x81eaecaf4ad80a376f7365132d5028c855cf90bcd215741068e666a77796bc56` |
| claim | LEZ tx `0dc7ed13e4b97b2d1cb05c0cd1f0f500f5963acc90e4c3d8d5314392b8be999f`; holding 1000000000000000 |
| burn | LEZ tx `d9cdc9d780d254c0e063b26a06413b7d1c86d79f56b11cc7bc83a5741abbf71f` to `0x2D3269F7C9a5460CfB62a1dB7b3d81DbE42bb458` |
| checkpoint | burn root `0x631234ecead4ab1090fd9085eea67b15eb2e44dce0e0c5806affea2d9d0685b2`, 1 burn(s), tip 38 |
| release | Ethereum tx `0x48a906d4e053caca964c3e3df6a94cf327d51efd449e63763c0d4b3fba51593b`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12405446 (2026-12-24T21:21:24Z, 846 s old), hash 0xbb2acc9c2e1f363c1b490a9cfdffe0a134bea2dc9a742ac36704bba6154f70f7, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 56 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x8df7bbef95… (bootstrap slot 11862080); zone tip 20 |
| vault deployed on the fork | ok | 15 | vault 0xDc28aA978E3ef24aEd0358e8a313bd13E6FBa9f1 (rule B), configId 0xb0ccb2dcb5dbe259eccb3eec2f6d7b875d003cc5e0a95e133ace25c8e6f0f97a, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3 (code hash 0xececb40f39ccc142a3c462146c65a592be21736aa7730c5da04c0b00ca3d8f25) checked by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x81eaecaf4ad80a376f7365132d5028c855cf90bcd215741068e666a77796bc56; the vault's tree holds 1 leaf |
| operator import | ok | 18 | the stand-in committee finalized the fork's block 12405454; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12405454): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 8 | LEZ tx 0dc7ed13e4b97b2d1cb05c0cd1f0f500f5963acc90e4c3d8d5314392b8be999f applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 4 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 7 | LEZ tx d9cdc9d780d254c0e063b26a06413b7d1c86d79f56b11cc7bc83a5741abbf71f applied: 0.001 ETH burnt to 0x2D3269F7C9a5460CfB62a1dB7b3d81DbE42bb458; the holding is 0 |
| checkpoint journal | ok | 2 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.272757105,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x631234ecead4ab1090fd9085eea67b15eb2e44dce0e0c5806affea2d9d0685b2 |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x8e45d0ccca0e84f36a5141c8565c8744b40399320593c9ff4e40100a87ff96fe; burn root accepted |
| release journal | ok | 2 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0x48a906d4e053caca964c3e3df6a94cf327d51efd449e63763c0d4b3fba51593b: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0xd90f3f7fc65f1220135372fad8fcc7d40852578904476b44ea3cab37488df71d) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

