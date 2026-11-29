# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-29T04:44:19Z and 2026-11-29T04:44:22Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11682816, signature slot 11682817, 490/512 signers (period 1426) |
| finalized beacon block | slot 11682752, root 0x46ed1efa98dfc92656352e0aaa94686039bd6b23b960e8fdf009c426c2ad0090 |
| bound execution block (the bid's parent) | 12234544, hash 0x66301b6741073ba2f7b59f78304a202725ce4fc8778fddc7eb76136c2eda5438 |
| its state root / receipts root | 0xe5ccf03ee4702e2e55d952e5ab472f4e855af083a0c495cac398d5ac0effafa6 / 0x6c0f2e9c23303617095e7b771a59b425b97040ded12b5e176a4cf27984a1fe95 |
| execution head when the proofs were fetched | 12234611 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c90e84690178, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 8, log 3 of 37 (`logIndex` 3): 0xcbc5ba2476ea0b341eaae67812da539fd333a056 from 0x1cdd7816dcf4924dc0266e1cc6e48d05088710e7 to 0x0046d32eca4e3035d169fb1a4ec7a42bd6d8abc8, value 10540 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-29T04:44:19Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-29T04:44:20Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x66301b6741073ba2f7b59f78304a202725ce4fc8778fddc7eb76136c2eda5438", false]` | block.json |  |
| 2026-11-29T04:44:20Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbaaf30"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12234544.json |  |
| 2026-11-29T04:44:21Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbaaf30"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12234544.json |  |
| 2026-11-29T04:44:21Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-29T04:44:21Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbaaf30"]` | receipts_12234544.json |  |
| 2026-11-29T04:44:21Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x66301b6741073ba2f7b59f78304a202725ce4fc8778fddc7eb76136c2eda5438", false]` | block_second.json |  |
| 2026-11-29T04:44:21Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11682752` | beacon_header_11682752_second.json |  |
