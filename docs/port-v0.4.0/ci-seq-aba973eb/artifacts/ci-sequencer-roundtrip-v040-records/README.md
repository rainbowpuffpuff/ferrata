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
| Sepolia fork | block 12380747 (2026-12-21T04:36:36Z, 1080 s old when forked), hash `0x31b6f91d5e859d53f1f98d4bfcaaa811ad0c1f3b8ebc0d7865d4965f4500307b`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xacc683f79c8111211c13449b00676647684592830264ac662db8435a66615731` |
| deposit | 1000000000000000 wei, Ethereum tx `0x08dd8385e76b760d441e890fe35c6c0cd98d5111874b261b24aa523c7190c302` |
| claim | LEZ tx `c60e1feca38d9ccbe2a903470378cafc75bf18ff80bc6ab95702789550e1ba85`; holding 1000000000000000 |
| burn | LEZ tx `300c3498ccbd55d2385ca950f5dfb940c0cb6b3280701c27bebd75c45488f8bb` to `0xa4EF662fb6d6C277c3E351878DE0ac536BD97523` |
| checkpoint | burn root `0xbf1fd9ef8916d892237da920e95ea4655df64e3c10b369e45231b1c6694cd8ba`, 1 burn(s), tip 39 |
| release | Ethereum tx `0x478514bf0012aeb8cfe41868428b35b8cb74f1fae260e613fed63d7f89a5481d`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12380747 (2026-12-21T04:36:36Z, 1080 s old), hash 0x31b6f91d5e859d53f1f98d4bfcaaa811ad0c1f3b8ebc0d7865d4965f4500307b, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 56 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0xcf8676c5c1… (bootstrap slot 11837504); zone tip 20 |
| vault deployed on the fork | ok | 17 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xacc683f79c8111211c13449b00676647684592830264ac662db8435a66615731, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 0 | 0.001 ETH to the user's public /0, Ethereum tx 0x08dd8385e76b760d441e890fe35c6c0cd98d5111874b261b24aa523c7190c302; the vault's tree holds 1 leaf |
| operator import | ok | 19 | the stand-in committee finalized the fork's block 12380756; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12380756): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 6 | LEZ tx c60e1feca38d9ccbe2a903470378cafc75bf18ff80bc6ab95702789550e1ba85 applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 3 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 6 | LEZ tx 300c3498ccbd55d2385ca950f5dfb940c0cb6b3280701c27bebd75c45488f8bb applied: 0.001 ETH burnt to 0xa4EF662fb6d6C277c3E351878DE0ac536BD97523; the holding is 0 |
| checkpoint journal | ok | 3 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.384047959,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0xbf1fd9ef8916d892237da920e95ea4655df64e3c10b369e45231b1c6694cd8ba |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x9817242b99259a1637b383c2eecf2cc2cfdb831324dfed4824cc38461ece665a; burn root accepted |
| release journal | ok | 1 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 0 | Ethereum tx 0x478514bf0012aeb8cfe41868428b35b8cb74f1fae260e613fed63d7f89a5481d: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x9beeb547cae2971f2726c3c709e6b9a9fcda0348d7f59b66b0d1a60f484a7e34) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

