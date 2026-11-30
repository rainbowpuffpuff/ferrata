# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-30T18:37:17Z and 2026-11-30T18:37:20Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11694176, signature slot 11694177, 489/512 signers (period 1427) |
| finalized beacon block | slot 11694112, root 0x505099ee7729838f3ea86c1e08a73fb66a9456ffe1739ceb2d61b6f086f9dc39 |
| bound execution block (the bid's parent) | 12245141, hash 0xa8263dee5131a7387b777d1a52a97ec1d12f01d023ea2121dd2a4da224657b15 |
| its state root / receipts root | 0xbe0908286864c3bf0f1456f7195218683f62496b3f02e15efdf8d91114da7ee2 / 0xdde11bc491648071e2dd02139e3760c335d450e72f4e6dc1c77c554b870b6baa |
| execution head when the proofs were fetched | 12245210 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c8c43376626b, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 4, log 0 of 2 (`logIndex` 1): 0xf55b2ab657147e94b228a2575483ea3c73c88275 from 0x0000000000000000000000000000000000000000 to 0x27a34408bdf29f5a90243a77a1e63b7f5304fdba, value 1000000000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-30T18:37:17Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-30T18:37:18Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xa8263dee5131a7387b777d1a52a97ec1d12f01d023ea2121dd2a4da224657b15", false]` | block.json |  |
| 2026-11-30T18:37:19Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbad895"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12245141.json |  |
| 2026-11-30T18:37:19Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbad895"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12245141.json |  |
| 2026-11-30T18:37:19Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-30T18:37:19Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbad895"]` | receipts_12245141.json |  |
| 2026-11-30T18:37:20Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0xa8263dee5131a7387b777d1a52a97ec1d12f01d023ea2121dd2a4da224657b15", false]` | block_second.json |  |
| 2026-11-30T18:37:20Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11694112` | beacon_header_11694112_second.json |  |
