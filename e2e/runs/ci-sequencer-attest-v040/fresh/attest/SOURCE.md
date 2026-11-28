# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-28T10:51:04Z and 2026-11-28T10:51:06Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11677440, signature slot 11677441, 474/512 signers (period 1425) |
| finalized beacon block | slot 11677376, root 0xdf2510f146fbfabc0093f251f1bd00ae2fa62a23594c20d8288295620ef5d5ca |
| bound execution block (the bid's parent) | 12229516, hash 0x2dee5b87ced563e5576fe653d9f5bd8b7822ec1b01a39a6a8c83ed0893583fe7 |
| its state root / receipts root | 0xa30daa042139b9844958fa488030447c69daf070452c0796119f58a850be1491 / 0x6efb3503b3b4523085aca8a189c754f0ec6ea060965f99b8d79f51c2a407f58a |
| execution head when the proofs were fetched | 12229595 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c99e8714e71f, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 7, log 0 of 3 (`logIndex` 6): 0x77f32fbac87bf25b70b412f5fa8e20ede34ef1cb from 0xb83540da4d49cecc55a3fef0f0e2c3354041dbaa to 0x1427ff8c905fd62d8d6fc9b5bb040c5207303fa7, value 1763345500076827852641089 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-28T10:51:04Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-28T10:51:05Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x2dee5b87ced563e5576fe653d9f5bd8b7822ec1b01a39a6a8c83ed0893583fe7", false]` | block.json |  |
| 2026-11-28T10:51:05Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xba9b8c"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12229516.json |  |
| 2026-11-28T10:51:05Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xba9b8c"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12229516.json |  |
| 2026-11-28T10:51:05Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-28T10:51:05Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xba9b8c"]` | receipts_12229516.json |  |
| 2026-11-28T10:51:05Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x2dee5b87ced563e5576fe653d9f5bd8b7822ec1b01a39a6a8c83ed0893583fe7", false]` | block_second.json |  |
| 2026-11-28T10:51:05Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11677376` | beacon_header_11677376_second.json |  |
