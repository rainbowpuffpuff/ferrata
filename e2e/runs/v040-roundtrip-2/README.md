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
| Sepolia fork | block 12231445 (2026-11-28T17:31:00Z, 1010 s old when forked), hash `0xa38a07ff82f449a57643edf4c8847c4a23b9f09c3cb44fed0068aa4f041ded74`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0x9a8bf7bac78ecd66261a4eda84eef3f92545ae86190217c67bcc48eac6f592f7` |
| deposit | 1000000000000000 wei, Ethereum tx `0xa12573fa6fa5d536c6fb46117567bc7bd26c898a36e0c5dde5c88770450fef08` |
| claim | LEZ tx `f62df9e31d8a4559dfecc553129935ea3e0cb5ed9483a5087159a7580ae5879e`; holding 1000000000000000 |
| burn | LEZ tx `1508a02aaf3166f2a4a921b83040c6877f1e3289fbe6208fd61d1ec359f80631` to `0xEA37C314F8B3f3fE31F0e59F2c660b0eE0666A84` |
| checkpoint | burn root `0x44ad08ff90bd8e4b9921d5da9863419fdfaa1a60d18160db43a2c940bb8fa714`, 1 burn(s), tip 36 |
| release | Ethereum tx `0x293d580407e1fc3b11519e64b400ebe3925b2b2da66cad9ebdbc1db9b99579da`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 1 | Sepolia block 12231445 (2026-11-28T17:31:00Z, 1010 s old), hash 0xa38a07ff82f449a57643edf4c8847c4a23b9f09c3cb44fed0068aa4f041ded74, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 57 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0x354976d2d0… (bootstrap slot 11673664); zone tip 20 |
| vault deployed on the fork | ok | 15 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0x9a8bf7bac78ecd66261a4eda84eef3f92545ae86190217c67bcc48eac6f592f7, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0xa12573fa6fa5d536c6fb46117567bc7bd26c898a36e0c5dde5c88770450fef08; the vault's tree holds 1 leaf |
| operator import | ok | 21 | the stand-in committee finalized the fork's block 12231454; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12231454): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 4 | LEZ tx f62df9e31d8a4559dfecc553129935ea3e0cb5ed9483a5087159a7580ae5879e applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 0 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 4 | LEZ tx 1508a02aaf3166f2a4a921b83040c6877f1e3289fbe6208fd61d1ec359f80631 applied: 0.001 ETH burnt to 0xEA37C314F8B3f3fE31F0e59F2c660b0eE0666A84; the holding is 0 |
| checkpoint journal | ok | 2 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.173876936,"image_id":"0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f","input_by); 1 burn, root 0x44ad08ff90bd8e4b9921d5da9863419fdfaa1a60d18160db43a2c940bb8fa714 |
| checkpoint accepted | ok | 1 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0xa3b436348375bcb8dfdba44d0f003c81418a3bcae04c1884ee36366819f6d293; burn root accepted |
| release journal | ok | 0 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0x293d580407e1fc3b11519e64b400ebe3925b2b2da66cad9ebdbc1db9b99579da: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x4a86f11b8066e299b3947e659b724b17ada44e2ee3e6cd9dab793193cfdb7445) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

