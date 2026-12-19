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
| fork | ok | 1 | Sepolia block 12365548 (2026-12-18T22:19:00Z, 1134 s old), hash 0x0b13398670acde07b34ab1be998603ec5829471817dece72787944bdc9f17426, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 57 | attestation program 0x2a01b42b09… and bridge program 0xb6cafbf73b… deployed through LEZ's loader; stand-in instance 0xe6a83a9c0b… (bootstrap slot 11821120); zone tip 20 |
| vault deployed on the fork | ok | 15 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xde4bd033c644d52b05cc9006d49ec121ee199f17974242d0c438fb6fccadd2b4, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit (private, 0.01 ETH) | ok | 0 | 0.01 ETH to the user's private /0, Ethereum tx 0x9c08de4ac54f8a27f8dc92fdeb324281cb1b282203cc391873e6de9fc822e36a; the vault's tree holds 1 leaf |
| operator import | ok | 18 | the stand-in committee finalized the fork's block 12365557; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12365557): 3 of 3 applied |
| gas-drop relayer (gasdrop.sh) | ok | 145 | relayer 0x75904f039332307b079d9c6fff36fe30a917308e3310b7832076c93907529585 (keys under $W/keys/rehearsal/run022-inbound-paced/gasdrop): public /0 funded, then its private /0 ({"amount":"400000000","dev_mode":false,"fee_paid_in_the_proof":"0","from_public_0":"8uvL2Bg5XYXDD2ggeWh81sxM2KBsMosg5f8YYpFc9B3z","private_balance_after":"400000000","private_balance_before":"0","seen); running (pid 3998198), 50000000 native LEZ per drop; the user passes: --gas-drop-inbox $W/tmp/run022/rt-run022-inbound-paced/work/gasdrop/inbox --relayer 0x75904f039332307b079d9c6fff36fe30a917308e3310b7832076c93907529585 --gas-drop-elf ../stage041/art/gasdrop.bin --gas-drop-wait 3600 |
| claim (private, --no-delay, gas drop) | ok | 680 | LEZ tx bf506d0e843cf30f0cbdabe6d63297531591d63f1cbaaef6880f171e4bbb7e91 applied; the user's private /0 holds 0.01 ETH; its own native LEZ still 0/0: the drop paid |
| claim again refused | ok | 0 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent |
| transfer (private, 0.001 ETH to a public holding) | ok | 259 | LEZ tx 69da39393dc8bacabee404b8fc93888a5086af7cedd22813c754d5384f322e5c applied: the user's private /0 holds 0.009 ETH, the recipient's public /0 (0xe92bd044e51f2dbbce05100b2264b2580d469f8eb34cd1352353dab883414206) 0.001 ETH; fee from the drop |
| burn (private, 0.001 ETH) | ok | 253 | LEZ tx ea02fc4d879f9e5d766cbc2fbf956100658ba5d4711fe4b66d4a39df3d31a5db applied: 0.001 ETH burnt to 0x10801271Ba7d48c05F6c74335ecAFd1585040118; the user's private /0 holds 0.008 ETH; its own native LEZ: 0/0 |
| burn (public, by the recipient) | ok | 7 | LEZ tx ea6406dfb7f58f0b3ab4db5fe38f11bf8af298c6906a78af9f0fbab16272b771 applied: the recipient burnt its 0.001 ETH in public to 0x483e4B18943DC24B35B65931fa73f736B54c8358; its holding is 0 |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

