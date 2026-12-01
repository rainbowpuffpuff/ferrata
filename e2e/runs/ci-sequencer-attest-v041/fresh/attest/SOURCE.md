# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-01T15:24:03Z and 2026-12-01T15:24:06Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11700416, signature slot 11700417, 485/512 signers (period 1428) |
| finalized beacon block | slot 11700352, root 0x6f54bc409e58cb1f613cad36a69d94f3c23f6242f3039366f0ea64051ae1738e |
| bound execution block (the bid's parent) | 12250979, hash 0x8bec995454b19f57caa2b66d5bf5e02d08cdc1dcd9f3f73999b586a9bb2c2081 |
| its state root / receipts root | 0x6910db5a417bdcb00a0efb1d92ca52959299af9e96f10d4c25b19ca113fe64b8 / 0xe22740c97619d911b160385f198ceadb8c1baf7692e5e98f08b32bef8512252f |
| execution head when the proofs were fetched | 12251043 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c8a7a8502601, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 15, log 0 of 4 (`logIndex` 19): 0x94220c1c340336527c719bcf06067ca7769ac185 from 0x0000000000000000000000000000000000000000 to 0xae7ee5969fd2c95f8ecbf8b98028f6fa3eb63734, value 6000000000000000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-01T15:24:03Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-01T15:24:03Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x8bec995454b19f57caa2b66d5bf5e02d08cdc1dcd9f3f73999b586a9bb2c2081", false]` | block.json |  |
| 2026-12-01T15:24:03Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbaef63"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12250979.json |  |
| 2026-12-01T15:24:04Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbaef63"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12250979.json |  |
| 2026-12-01T15:24:04Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-01T15:24:04Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbaef63"]` | receipts_12250979.json |  |
| 2026-12-01T15:24:05Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x8bec995454b19f57caa2b66d5bf5e02d08cdc1dcd9f3f73999b586a9bb2c2081", false]` | block_second.json |  |
| 2026-12-01T15:24:05Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11700352` | beacon_header_11700352_second.json |  |
