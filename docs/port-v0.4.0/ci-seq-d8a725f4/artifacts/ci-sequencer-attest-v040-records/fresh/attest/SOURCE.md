# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-24T22:31:48Z and 2026-12-24T22:31:49Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11868129, signature slot 11868130, 480/512 signers (period 1448) |
| finalized beacon block | slot 11868064, root 0x8ca4f4ed6d2e87538c3142739f966cef0f2a119c1ebd7c9cd75b5cdb7b7bae8b |
| bound execution block (the bid's parent) | 12405680, hash 0xbe0307a45f8d283c5fbafa1e700c87f0e4a0b8a3ccea5e5e26656e700762cf94 |
| its state root / receipts root | 0xe85497ea9a5fd9b2304ad798ee1a06902ff9da6444189e8bd0ee364cd904f483 / 0x292bd28e2998cc42ce84f08e64da95e0f17fcbb5de94ae80528efb28408b3e19 |
| execution head when the proofs were fetched | 12405768 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a8d4963201e0, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 23, log 0 of 1 (`logIndex` 36): 0x1519199eeb1bcc4b09b3ed5ed65a03280d6ceb53 from 0xaa51cd048dc84eb5db64381f407ad6be0742f046 to 0xd5bee92df4b02c03c30676784724c74a837d1fff, value 1102326 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-24T22:31:48Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-24T22:31:49Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xbe0307a45f8d283c5fbafa1e700c87f0e4a0b8a3ccea5e5e26656e700762cf94", false]` | block.json |  |
| 2026-12-24T22:31:49Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd4bb0"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12405680.json |  |
| 2026-12-24T22:31:49Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd4bb0"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12405680.json |  |
| 2026-12-24T22:31:49Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-24T22:31:49Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd4bb0"]` | receipts_12405680.json |  |
| 2026-12-24T22:31:49Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0xbe0307a45f8d283c5fbafa1e700c87f0e4a0b8a3ccea5e5e26656e700762cf94", false]` | block_second.json |  |
| 2026-12-24T22:31:49Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11868064` | beacon_header_11868064_second.json |  |
