# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-22T15:11:33Z and 2026-12-22T15:11:35Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11851552, signature slot 11851553, 478/512 signers (period 1446) |
| finalized beacon block | slot 11851488, root 0xab949c766be1edc3aa1efe422502d832eeb7acfaa0ad5038122776244b27ef25 |
| bound execution block (the bid's parent) | 12390376, hash 0x714be91b76d3470a09034d3bf44bbc7587504ee35af8f34d70a27245a8ba7321 |
| its state root / receipts root | 0x7730dcf2553487143567b0fdf7141cc8c8653b5a5b491f458200816762e93dde / 0x02b8f38a06aa6d457b11a993216042e23cfa3d94cc9f735a89487e74febbc93d |
| execution head when the proofs were fetched | 12390444 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a66aae598ed4, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 1, log 0 of 3 (`logIndex` 1): 0xe24cc08712abfcd918746d50e0f377db1c81f966 from 0xb3ce39ef92bbc4b4ffc2789e5fc4f2648c089de4 to 0x11935f80d8986cc9deeeb97fa0d4c398a2504c81, value 10301377879549371324542 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-22T15:11:33Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-22T15:11:34Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x714be91b76d3470a09034d3bf44bbc7587504ee35af8f34d70a27245a8ba7321", false]` | block.json |  |
| 2026-12-22T15:11:34Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd0fe8"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12390376.json |  |
| 2026-12-22T15:11:34Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd0fe8"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12390376.json |  |
| 2026-12-22T15:11:34Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-22T15:11:34Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd0fe8"]` | receipts_12390376.json |  |
| 2026-12-22T15:11:34Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x714be91b76d3470a09034d3bf44bbc7587504ee35af8f34d70a27245a8ba7321", false]` | block_second.json |  |
| 2026-12-22T15:11:34Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11851488` | beacon_header_11851488_second.json |  |
