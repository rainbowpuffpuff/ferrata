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
| Sepolia fork | block 12390255 (2026-12-22T14:31:48Z, 1096 s old when forked), hash `0x7f0f9d3838243b9a2c4164a4178d70985b2225bdc61a73071572a031e65d9584`, read from https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516` (rule B), configId `0xd5d7463465dd4c97ddb9adddde0becf1d87a16e0e35a4c62994613606e0167c5` |
| deposit | 1000000000000000 wei, Ethereum tx `0x80c4992698159c2c994baeb707ecf3042b350cf8a13b33619415138e826297f9` |
| claim | LEZ tx `2ba3e8919d3c804cb6cc364743f429de82eade0394dd4c0cb45b6430d67fba3a`; holding 1000000000000000 |
| burn | LEZ tx `f9d5116220e34cc68f32245b5570b6eea851b0ff2c16e3c543d2f300efb446f4` to `0x8f22b34EdF2d62B3dC9e6E664ae52BfBD465545B` |
| checkpoint | burn root `0x548d44eeefbcd90cb75e883ef0ec4ccf6eb4fd5d963c3f65f631c56500d625ab`, 1 burn(s), tip 39 |
| release | Ethereum tx `0x0fe2761bfa87cae41df244ef2ce1cb2866b04ea886ccade1e015677853c88fac`; the fresh address holds 997000000000000 wei |

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 3 | Sepolia block 12390255 (2026-12-22T14:31:48Z, 1096 s old), hash 0x7f0f9d3838243b9a2c4164a4178d70985b2225bdc61a73071572a031e65d9584, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 58 | attestation program 0x95a93abfe4… and bridge program 0x7e39359d8d… deployed through LEZ's loader; stand-in instance 0xb3bd7fedbc… (bootstrap slot 11845696); zone tip 21 |
| vault deployed on the fork | ok | 17 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xd5d7463465dd4c97ddb9adddde0becf1d87a16e0e35a4c62994613606e0167c5, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit | ok | 1 | 0.001 ETH to the user's public /0, Ethereum tx 0x80c4992698159c2c994baeb707ecf3042b350cf8a13b33619415138e826297f9; the vault's tree holds 1 leaf |
| operator import | ok | 18 | the stand-in committee finalized the fork's block 12390264; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12390264): 3 of 3 applied |
| fees | ok | 2 | native LEZ to the user's public /0 (0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363): 3000000000000 |
| claim (plaintext) | ok | 6 | LEZ tx 2ba3e8919d3c804cb6cc364743f429de82eade0394dd4c0cb45b6430d67fba3a applied; the user's public /0 holds 1000000000000000 (0.001 ETH) |
| claim again refused | ok | 3 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent; the holding unchanged |
| burn | ok | 6 | LEZ tx f9d5116220e34cc68f32245b5570b6eea851b0ff2c16e3c543d2f300efb446f4 applied: 0.001 ETH burnt to 0x8f22b34EdF2d62B3dC9e6E664ae52BfBD465545B; the holding is 0 |
| checkpoint journal | ok | 3 | 35 applied zone transactions in 29 blocks; the guest's journal equals the native one ({"executor_wall_s":0.317626406,"image_id":"0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b","input_by); 1 burn, root 0x548d44eeefbcd90cb75e883ef0ec4ccf6eb4fd5d963c3f65f631c56500d625ab |
| checkpoint accepted | ok | 0 | submitCandidate, Delta let pass, finalizeAttested by ferrata-relayer; finalState 0x769d48804e7ac176d3abad1166314d937f4df12be2cebad50051bd50beaf8bc1; burn root accepted |
| release journal | ok | 0 | release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd: journal equal to the native one (RISC0_DEV_MODE: executed, receipt fake) |
| release paid | ok | 1 | Ethereum tx 0x0fe2761bfa87cae41df244ef2ce1cb2866b04ea886ccade1e015677853c88fac: the Release event pays out the burnt 1000000000000000 wei: 997000000000000 to the fresh address, 2000000000000 relay fee to the relayer, 1000000000000 credited (OwedCredited: the checkpoint fee) |
| release again refused | ok | 0 | eth_call of the same release reverts with NullifierAlreadyUsed (0xcad2ae02); nullifierUsed(0x9a5f5ebbae9cef973c3fd909f9f448328865fb505942cc9c744dccd8ef4d85e8) = true |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

