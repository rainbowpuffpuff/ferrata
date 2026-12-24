# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-24T05:42:54Z and 2026-12-24T05:43:06Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11863110, signature slot 11863113, 480/512 signers (period 1448) |
| finalized beacon block | slot 11863040, root 0xb07d9483b4cb6019ec7950d37ed33ac695939a0d04af97d67a5cd4f822400d36 |
| bound execution block (the bid's parent) | 12400995, hash 0x393eeef43dd7b0a3433dcb7caeb1fdbaf86fba1d6c55007eda65b4b2bd8c1b2f |
| its state root / receipts root | 0x38c110145c0133cfb5cfad9b95d84ecc42b9fb1ea24cd3d5598b8c3c3bc5c430 / 0x5a4aa2d685ecf45b340511325378a25d335383c17a8bdb6fe71e5516d7baf527 |
| execution head when the proofs were fetched | 12401063 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a9791c4bdb10, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 0, log 0 of 3 (`logIndex` 0): 0x4eef93356089c7997528b764cbd937416c259d61 from 0x7b391fd5d961650a526c4403f1076b98e63446e4 to 0x11935f80d8986cc9deeeb97fa0d4c398a2504c81, value 2000000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-24T05:42:54Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-24T05:42:55Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x393eeef43dd7b0a3433dcb7caeb1fdbaf86fba1d6c55007eda65b4b2bd8c1b2f", false]` | block.json |  |
| 2026-12-24T05:42:55Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd3963"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12400995.json |  |
| 2026-12-24T05:43:05Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd3963"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12400995.json |  |
| 2026-12-24T05:43:05Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-24T05:43:05Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd3963"]` | receipts_12400995.json |  |
| 2026-12-24T05:43:05Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x393eeef43dd7b0a3433dcb7caeb1fdbaf86fba1d6c55007eda65b4b2bd8c1b2f", false]` | block_second.json |  |
| 2026-12-24T05:43:06Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11863040` | beacon_header_11863040_second.json |  |
