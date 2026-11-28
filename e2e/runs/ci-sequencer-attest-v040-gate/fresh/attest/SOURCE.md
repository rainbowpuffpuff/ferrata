# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-28T16:13:08Z and 2026-11-28T16:13:11Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11679040, signature slot 11679041, 474/512 signers (period 1425) |
| finalized beacon block | slot 11678976, root 0xbcbee057d99c22b3d2774b41d5880268ba4f58fedbfc5bfcfafd251e816506c9 |
| bound execution block (the bid's parent) | 12230992, hash 0xe7880007391eddf9bdff8f7200a4a2bdcdb30fdb28a907803f4b5cbf5c50c385 |
| its state root / receipts root | 0x256def3e4832951f690e39c033057dc6a4dcebf23f35183cf0f91c0de4444c98 / 0x9a381b263e5aaccf9673493fde9d86867bc0cd20e5130198f091c7ebb9d4eb6c |
| execution head when the proofs were fetched | 12231077 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c90ff7a73fcd, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 0, log 1 of 2 (`logIndex` 1): 0xb588c1bd8a6cd3f114a52a0ad916778b419ecf48 from 0x780251633a40b2ac484ad6acc11b9ab8a35bdc5f to 0xf68a0e1e7fdc47fe3e9dddcf4c52d0c3a31c55d8, value 37363645 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-28T16:13:08Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-28T16:13:09Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xe7880007391eddf9bdff8f7200a4a2bdcdb30fdb28a907803f4b5cbf5c50c385", false]` | block.json |  |
| 2026-11-28T16:13:10Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbaa150"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12230992.json |  |
| 2026-11-28T16:13:10Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbaa150"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12230992.json |  |
| 2026-11-28T16:13:10Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-28T16:13:10Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbaa150"]` | receipts_12230992.json |  |
| 2026-11-28T16:13:10Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0xe7880007391eddf9bdff8f7200a4a2bdcdb30fdb28a907803f4b5cbf5c50c385", false]` | block_second.json |  |
| 2026-11-28T16:13:11Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11678976` | beacon_header_11678976_second.json |  |
