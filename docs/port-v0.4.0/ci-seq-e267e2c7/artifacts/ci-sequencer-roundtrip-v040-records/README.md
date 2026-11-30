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
| Sepolia fork | block 12241615 (2026-11-30T05:40:36Z, 844 s old when forked), hash `0xdbe04abae394aed8596bcc91dbea9485a73a150b5006ac09a2830f91cac8f441`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xe6a2020581dce2fc1a9665b19e5d6270bd62c69eb167420b40e5a42932146a4d` |
| deposit | 1000000000000000 wei, Ethereum tx `0x01f915e327e49c397b56e1d77396bccafd2b938a26d762fe9eff6feb2777f24b` |
| claim | LEZ tx `4f011315df5f9d1a6fc2f29e961139c5f6451c1a19aadd8b65ca335366886edd`; holding 1000000000000000 |
| burn | LEZ tx `4698adf9c52cb432e153b131c120d5ba2d7db2c6b29d4b6eddc82ccfab8de134` to `0x10Eb1Cfc1189CA5B84c5f954D451C3e51d8BBd14` |
| checkpoint | burn root `0x8bfb0a4abbca774a941de431e4a291a620dab3ab1adf84f3b4c883f928f6e746`, 1 burn(s), tip 36 |
| release | Ethereum tx `0x8ebf594822f1aeb659a349bd3e4774f9dce4ba6726cc35d47cb896beb7993cdc`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 1 | Sepolia block 12241615 (2026-11-30T05:40:36Z, 844 s old), hash 0xdbe04abae394aed8596bcc91dbea9485a73a150b5006ac09a2830f91cac8f441, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 57 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x90537adbb2… (bootstrap slot 11681856); zone tip 20 |
| vault deployed on the fork | ok | 16 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xe6a2020581dce2fc1a9665b19e5d6270bd62c69eb167420b40e5a42932146a4d, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x01f915e327e49c397b56e1d77396bccafd2b938a26d762fe9eff6feb2777f24b; the vault's tree holds 1 leaf |
| operator import | ok | 20 | the stand-in committee finalized the fork's block 12241624; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12241624): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 4 | LEZ tx 4f011315df5f9d1a6fc2f29e961139c5f6451c1a19aadd8b65ca335366886edd applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 0 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 4 | LEZ tx 4698adf9c52cb432e153b131c120d5ba2d7db2c6b29d4b6eddc82ccfab8de134 applied: 0.001 ETH burnt to 0x10Eb1Cfc1189CA5B84c5f954D451C3e51d8BBd14; the holding is 0 |
| checkpoint journal | ok | 2 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.286796347,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x8bfb0a4abbca774a941de431e4a291a620dab3ab1adf84f3b4c883f928f6e746 |
| checkpoint accepted | ok | 1 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x327abd66120739284b1977653bfdb5bd8c07a5a0cc922ec1d5e7d3496f264157; burn root accepted |
| release journal | ok | 0 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0x8ebf594822f1aeb659a349bd3e4774f9dce4ba6726cc35d47cb896beb7993cdc: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x12ff8a0ad73205beb560e0a6f70c0547564d320e20018e57253f47f09566ed04) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

