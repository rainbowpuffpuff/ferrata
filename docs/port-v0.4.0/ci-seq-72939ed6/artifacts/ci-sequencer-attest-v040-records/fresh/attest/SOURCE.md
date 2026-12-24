# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-24T17:37:38Z and 2026-12-24T17:37:54Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11866663, signature slot 11866664, 480/512 signers (period 1448) |
| finalized beacon block | slot 11866592, root 0xf525cad8a3696f9999c77aff58b1c3df72044c2bd11101479afd3c6c95c1edba |
| bound execution block (the bid's parent) | 12404302, hash 0x17d8d1e6d72bc6a030d8608c59ed7815747edc997cc990f24cc15ecb30ab3c64 |
| its state root / receipts root | 0xfd662625a419498b5d3a4447ae1f729cbb765231e497e8adb7fa306ce3b501fa / 0x10b0ef5427844a77b8ea199dfca0ac0a824d69ea6fb956cf67ae9462f281daac |
| execution head when the proofs were fetched | 12404395 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a8fcf518b6cb, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 0, log 0 of 1 (`logIndex` 0): 0x1519199eeb1bcc4b09b3ed5ed65a03280d6ceb53 from 0xaa51cd048dc84eb5db64381f407ad6be0742f046 to 0x856b1fb3373406c2fa347a47f5d5fe9b6499a6eb, value 1200000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-24T17:37:38Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-24T17:37:39Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x17d8d1e6d72bc6a030d8608c59ed7815747edc997cc990f24cc15ecb30ab3c64", false]` | block.json |  |
| 2026-12-24T17:37:39Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd464e"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12404302.json |  |
| 2026-12-24T17:37:52Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd464e"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12404302.json |  |
| 2026-12-24T17:37:52Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-24T17:37:53Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd464e"]` | receipts_12404302.json |  |
| 2026-12-24T17:37:53Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x17d8d1e6d72bc6a030d8608c59ed7815747edc997cc990f24cc15ecb30ab3c64", false]` | block_second.json |  |
| 2026-12-24T17:37:54Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11866592` | beacon_header_11866592_second.json |  |
