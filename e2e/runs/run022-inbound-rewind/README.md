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
| fork | ok | 2 | Sepolia block 12366279 (2026-12-19T00:52:36Z, 1120 s old), hash 0x7e9af7b5160dcf420d90b4d557a74e7d74cfb52ca4c40bf7acf9647a3abccfed, from https://ethereum-sepolia-rpc.publicnode.com; anvil forks it, chain id 11155111 |
| zone: programs and the stand-in instance | ok | 59 | attestation program 0x2a01b42b09… and bridge program 0xb6cafbf73b… deployed through LEZ's loader; stand-in instance 0xe6a83a9c0b… (bootstrap slot 11821120); zone tip 21 |
| vault deployed on the fork | ok | 18 | vault 0x67aC447386F2ea14eF2Fbf55eF33Ce1d8F386516 (rule B), configId 0xde4bd033c644d52b05cc9006d49ec121ee199f17974242d0c438fb6fccadd2b4, genesisState 0xb4f0e4f1144c9a5c3e8043b4c25ac6c906082ec37e2b6032336f9ece292c836f (ci_zone's test committee); RISC Zero's Groth16 verifier 0x25Fa4286d401bdc4AC7657bc7a1ebdE1B737F4b1 (code hash 0x47dfdcd8969f76d298cd5c4bc1f2889a6bc042b8c0f1e428f526cce1316b9970) deployed by DeployVault, its code then replaced on the fork by MockRiscZeroVerifier's; checkpoint guest 0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b, release guest 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd |
| deposit (private, 0.01 ETH) | ok | 0 | 0.01 ETH to the user's private /0, Ethereum tx 0x352ed272603673433ae72b983f05f2144f67e954856b655a7ff8d52eb1b6d795; the vault's tree holds 1 leaf |
| operator import | ok | 21 | the stand-in committee finalized the fork's block 12366288; bridge Init (pairing: configId in the vault's slot 2), bridge Register ETH (registry entry, schedules 0 and 1, leaf count), bridge ImportRoot n=1 (stage 1, block 12366288): 3 of 3 applied |
| gas-drop relayer (gasdrop.sh) | ok | 181 | relayer 0xae2eaa3ba6fa27837a4278b822f1ebac85e923a86d3507b4f31a6832f9703428 (keys under $W/keys/rehearsal/run022-inbound-rewind/gasdrop): public /0 funded, then its private /0 ({"amount":"400000000","dev_mode":false,"fee_paid_in_the_proof":"0","from_public_0":"CiwDBwa83NDEfmuiQXo5EL3CzqmHPo1xQwcnyn1n7wRZ","private_balance_after":"400000000","private_balance_before":"0","seen); running (pid 9429), 50000000 native LEZ per drop; the user passes: --gas-drop-inbox $W/tmp/run022/rt-run022-inbound-rewind/work/gasdrop/inbox --relayer 0xae2eaa3ba6fa27837a4278b822f1ebac85e923a86d3507b4f31a6832f9703428 --gas-drop-elf ../stage041/art/gasdrop.bin --gas-drop-wait 3600 |
| claim (private, --no-delay, gas drop) | ok | 771 | LEZ tx 389c418532be216ffc6dcde49a6d2c11f03f8b99cb5ca7f9f6a23470223b1201 applied; the user's private /0 holds 0.01 ETH; its own native LEZ still 0/0: the drop paid |
| claim again refused | ok | 0 | refused: error: refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent |
| transfer (private, 0.001 ETH to a public holding) | ok | 263 | LEZ tx 9715f3dcece3d0925842d3e00a89d674fb824cd55eb2dac959c8f7b751133715 applied: the user's private /0 holds 0.009 ETH, the recipient's public /0 (0xe92bd044e51f2dbbce05100b2264b2580d469f8eb34cd1352353dab883414206) 0.001 ETH; fee from the drop |
| burn (private, 0.001 ETH) | ok | 262 | LEZ tx 2004b740aea9e164e6ed569904c083a1b91fbbc76fd587e9ddd5677aa44d49c5 applied: 0.001 ETH burnt to 0xDd32683f928095B1D214764D488F628411B7EACd; the user's private /0 holds 0.008 ETH; its own native LEZ: 0/0 |
| burn (public, by the recipient) | ok | 9 | LEZ tx 6fbf3ac166a3a2cd661b1a310464d811adb19f2729069648ac5f8e1d9c877dc0 applied: the recipient burnt its 0.001 ETH in public to 0x88659b61C70fC6f876eDeEb1933A7df42cC2ebd9; its holding is 0 |

- records: `run/` (steps.tsv, facts.json, the vault's identity, params and deploy record, `lez/` the zone's
  transactions, `eth/` the fork's, `user/` what the user ran and saw, `checkpoint/`), `zone/` (the sequencer's
  configuration, logs and environment), `sequencer-roundtrip.log`

