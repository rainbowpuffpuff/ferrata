# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-30T02:50:29Z and 2026-11-30T02:50:33Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11689440, signature slot 11689441, 490/512 signers (period 1426) |
| finalized beacon block | slot 11689376, root 0x5b5013e353c1516ebce417f542948c59d6cc7d06758875147184841d87d95373 |
| bound execution block (the bid's parent) | 12240751, hash 0x2910ed2d8e9e46ae460168dafd4a3e0d75b3fb747027c62856ca22af5efb2847 |
| its state root / receipts root | 0x79b4e4b95a6f257d9d666fdfd04da2a30ea6ae5f744c9103f878b6aed9882726 / 0x004cb03711fd5c6cf78a4fe80cafed9874becb8bb50405cd1bd390cfa09526f4 |
| execution head when the proofs were fetched | 12240823 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c8c702b63537, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 4, log 0 of 1 (`logIndex` 5): 0xeffae424350624d990d6390251b60c84c37df1c2 from 0x0000000000000000000000000000000000000000 to 0x935525eaa391f7da11c1c94f90eb4c02d9889818, value 18000000000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-30T02:50:29Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-30T02:50:29Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x2910ed2d8e9e46ae460168dafd4a3e0d75b3fb747027c62856ca22af5efb2847", false]` | block.json |  |
| 2026-11-30T02:50:29Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbac76f"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12240751.json |  |
| 2026-11-30T02:50:29Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbac76f"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12240751.json |  |
| 2026-11-30T02:50:29Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-30T02:50:29Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbac76f"]` | receipts_12240751.json |  |
| 2026-11-30T02:50:33Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x2910ed2d8e9e46ae460168dafd4a3e0d75b3fb747027c62856ca22af5efb2847", false]` | block_second.json |  |
| 2026-11-30T02:50:33Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11689376` | beacon_header_11689376_second.json |  |
