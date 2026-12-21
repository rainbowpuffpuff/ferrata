# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-21T04:53:54Z and 2026-12-21T04:54:05Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11841248, signature slot 11841249, 485/512 signers (period 1445) |
| finalized beacon block | slot 11841184, root 0xc69c7a7605e416025fb764dd01bb4ab20ef27eabe4d456ee4fba5a0996668c88 |
| bound execution block (the bid's parent) | 12380747, hash 0x31b6f91d5e859d53f1f98d4bfcaaa811ad0c1f3b8ebc0d7865d4965f4500307b |
| its state root / receipts root | 0x2f93fa17b3d1b8e24f57ca65a4c9d7425dc3639d39ed1ef4c1623c712ede0248 / 0xc158446321bb55f5fb7a9a477c713ebd19381ab75b88cdb4dfe62cf6d45097e5 |
| execution head when the proofs were fetched | 12380829 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a850052fc970, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 3, log 3 of 6 (`logIndex` 6): 0xecd2d0a3745d7a3fd2d34d9793ea87bee37f941f from 0x11935f80d8986cc9deeeb97fa0d4c398a2504c81 to 0x0000000000000000000000000000000000000000, value 86098666345545955384292 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-21T04:53:54Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-21T04:53:54Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x31b6f91d5e859d53f1f98d4bfcaaa811ad0c1f3b8ebc0d7865d4965f4500307b", false]` | block.json |  |
| 2026-12-21T04:53:55Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbcea4b"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12380747.json |  |
| 2026-12-21T04:54:04Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbcea4b"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12380747.json |  |
| 2026-12-21T04:54:04Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-21T04:54:04Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbcea4b"]` | receipts_12380747.json |  |
| 2026-12-21T04:54:04Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x31b6f91d5e859d53f1f98d4bfcaaa811ad0c1f3b8ebc0d7865d4965f4500307b", false]` | block_second.json |  |
| 2026-12-21T04:54:05Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11841184` | beacon_header_11841184_second.json |  |
