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
| Sepolia fork | block 12257145 (2026-12-02T14:06:12Z, 986 s old when forked), hash `0xa739e9c8a05bcc109705a8f429a45abd50cde3a2dbc938844385c2d9185e675d`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0x8e74763a885296561fb1d525e2f003399f4dcc8bc641da20779baa5b921c0736` |
| deposit | 1000000000000000 wei, Ethereum tx `0xc9b51470444fa65aa4e5eb19696e59bce3c3629488339ff76fc58ba3a7285438` |
| claim | LEZ tx `820d7f7be12338f1d48eea33fda4ec8c0226e28a1828a26b74d12dc164a964bd`; holding 1000000000000000 |
| burn | LEZ tx `9efdc5f09d198309981efd4dd833110456b3093ceb13714945a6d0ed48371871` to `0x3C927ca323D5Dd78b6f09dbeC8C69B50f26A57B3` |
| checkpoint | burn root `0xa80cca9f8237da73ff9a32079b6dd4e5ea90eb2b6c08d216363c12a6d1385271`, 1 burn(s), tip 39 |
| release | Ethereum tx `0xfa42ef341be49a2503f64a0ec7fbc5d0a70d9990f555994061ab4735e537dc3f`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12257145 (2026-12-02T14:06:12Z, 986 s old), hash 0xa739e9c8a05bcc109705a8f429a45abd50cde3a2dbc938844385c2d9185e675d, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 59 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x58077eb032… (bootstrap slot 11706432); zone tip 21 |
| vault deployed on the fork | ok | 18 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0x8e74763a885296561fb1d525e2f003399f4dcc8bc641da20779baa5b921c0736, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 1 | 0.001 ETH to the user's public /0, Ethereum tx 0xc9b51470444fa65aa4e5eb19696e59bce3c3629488339ff76fc58ba3a7285438; the vault's tree holds 1 leaf |
| operator import | ok | 20 | the stand-in committee finalized the fork's block 12257154; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12257154): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 5 | LEZ tx 820d7f7be12338f1d48eea33fda4ec8c0226e28a1828a26b74d12dc164a964bd applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 0 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 5 | LEZ tx 9efdc5f09d198309981efd4dd833110456b3093ceb13714945a6d0ed48371871 applied: 0.001 ETH burnt to 0x3C927ca323D5Dd78b6f09dbeC8C69B50f26A57B3; the holding is 0 |
| checkpoint journal | ok | 3 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.42064954,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_byt); 1 burn, root 0xa80cca9f8237da73ff9a32079b6dd4e5ea90eb2b6c08d216363c12a6d1385271 |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x67735e35adc8dbc3d05b3c292d3c345b4fddf7c8d1f05c2b7311cb8eec91aeaf; burn root accepted |
| release journal | ok | 1 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0xfa42ef341be49a2503f64a0ec7fbc5d0a70d9990f555994061ab4735e537dc3f: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x54a2abf5954fae73e031f72a55df2ca4a519c14cba63c381cd0d2a7d39cfe4e9) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

