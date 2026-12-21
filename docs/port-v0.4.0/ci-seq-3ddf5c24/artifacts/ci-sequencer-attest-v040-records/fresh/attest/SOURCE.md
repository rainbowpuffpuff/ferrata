# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-21T02:53:57Z and 2026-12-21T02:54:07Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11840641, signature slot 11840642, 485/512 signers (period 1445) |
| finalized beacon block | slot 11840576, root 0xd07b161415b4252f00b8b29ee876eab4156c6fedd260349fcd43f87e3a74ab38 |
| bound execution block (the bid's parent) | 12380184, hash 0x9d8b37b6572ee179172bad05e6e4c7f305a72f373a9543c533b769dafa5bd713 |
| its state root / receipts root | 0xf0e81371cae7f0a40820e8eaf7ea2984cf43137f5d45cfb2e67a6ff41d93201e / 0x2cf030ed3c190e4acc809ddb4114902f8875cb040bc5bd83e1d9d0a635aa6bb0 |
| execution head when the proofs were fetched | 12380272 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a85b563c7277, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 1, log 0 of 11 (`logIndex` 2): 0x899d225d779f41fa1ab422ab1b8a9408296dd5c6 from 0x0000000000000000000000000000000000000000 to 0x4eebc688d4f0e1d6211bf71138cf6bfaec30b4d3, value 187919745833632613493 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-21T02:53:57Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-21T02:53:57Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x9d8b37b6572ee179172bad05e6e4c7f305a72f373a9543c533b769dafa5bd713", false]` | block.json |  |
| 2026-12-21T02:53:57Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbce818"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12380184.json |  |
| 2026-12-21T02:54:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbce818"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12380184.json |  |
| 2026-12-21T02:54:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-21T02:54:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbce818"]` | receipts_12380184.json |  |
| 2026-12-21T02:54:07Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x9d8b37b6572ee179172bad05e6e4c7f305a72f373a9543c533b769dafa5bd713", false]` | block_second.json |  |
| 2026-12-21T02:54:07Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11840576` | beacon_header_11840576_second.json |  |
