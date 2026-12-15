> **This run is e2e/lezcore041's**, not CI's round trip: [`e2e/lezcore041/hook.sh`](../../lezcore041/hook.sh) ran as
> `FERRATA_CI_RT_HOOK` on CI's fork, zone and vault steps, then the user's steps through `ferrata_bridge_module` and
> `lez_core` in a headless Logos Core (no checkpoint or release). The header and the records list below are the
> summary stage's, written for CI's hook; the step table is this run's. `secrets` in lez_core's send replies were
> replaced after the run. Summary: [`modules/results/lez-core-v041-2026-12-15`](../../../modules/results/lez-core-v041-2026-12-15/README.md).
>
> **The run stopped at the claim, on the hook's own check, after the sequencer had applied the claim** (block 138, not
> reverted): the check looked for `reverted` in the wrong place in the reply. Fixed in `632646d6`; run 2
> ([`lezcore041-2`](../lezcore041-2/README.md)) went through.

# CI: the bridge round trip through a LEZ sequencer in standalone mode and a local fork of Sepolia

RFP-022 Reliability #10 (job `sequencer-roundtrip` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-roundtrip.sh`): LEZ v0.4.1's `sequencer_service` built with its `standalone` feature (its
mock Bedrock actor; no Logos Blockchain node), blocks every 3 s; anvil forking Sepolia at its finalized block of
the moment. Stand-ins, exactly: the light client's committee (anvil has no beacon chain), the vault's verifier
(the vault tests' `MockRiscZeroVerifier`, accepting only the journals the checkpoint and release guests computed
in RISC Zero dev mode, each equal to the native one), the checkpoint's chain (the sequencer's applied
transactions inscribed by `ci_zone`'s test keys), the gas drop (`seqnet-fund`).

| step | result | seconds | detail |
|---|---|---:|---|
| fork | ok | 2 | Sepolia block 12344182 (2026-12-15T17:18:12Z, 967 s old), hash 0xe90a1cfe61fad5711cb5e22302ab8987fe88d4babdcf7685e8913ecc8d1344a7, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 56 | attestation program 0x2a01b42b09… and bridge program 0xb6cafbf73b… deployed through LEZ's loader; stand-in instance 0x22fd66abfc… (bootstrap slot 11796544); zone tip 20 |
| vault deployed on the fork | ok | 15 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xda5e5d12ae58bb7f41ef4edbb7304b31e2a9f8a33be174a05314a03c6770c4ef, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| Logos Core: ferrata_bridge_module and lez_core | ok | 2 | seqnet-chain up (seqnet-chain: http://127.0.0.1:18700/ (vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516, configId 0xda5e5d12ae58bb7f41ef); logosctl version pre-release-66d098d |
| probe: the bridge program's PDA as public_pda | ok | 7 | as merged: send_generic_private_transaction: accounts_json[0] unknown kind "public_pda"; the pull request's: send_generic_private_transaction_with_accounts: wallet FFI error 1 |
| deposit (private, through the module) | ok | 1 | 0.001 ETH to the user's private /0 through the module; the vault's tree holds 1 leaf |
| operator import | ok | 20 | the stand-in committee finalized the fork's block 12344191; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12344191): 3 of 3 applied |
| fees (private) | ok | 116 | {"step":"faucet public transfer (stand-in for the gas drop)","tx":"a90a294365adb759ade547702ecee256d979fba4ea22ee75c0b83f3563d8e8f6","amount":"3000000000000","fee_paid_in_the_proof":null} {"step":"the user's private transfer public /0 -> private /0 (proven by LEZ's wallet)","tx":"7c4802c8531ec487141 |
| claim (private, through lez_core) | FAILED | 194 | the claim was not proven and sent by lez_core, or not applied: {"applied_per_the_chain_service":{"block":138,"hash":"48ee97bae9cb1b30a9de23430fb8fa4458105f9f76e4503072294c253652f2d3","private":true,"read_by":"seqnet-chain (LEZ's wallet library's sequencer client: getBlockRange until the hash appears)","receipt_bytes":223047,"reverted":false,"tx_bytes":238481,"visible_bridge_calls":["Read","Issue"]},"attempts":[{"accounts":["{\"account_id\":\"0xd0029aa57943164 |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

