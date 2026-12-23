# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-23T02:41:08Z and 2026-12-23T02:41:22Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11854991, signature slot 11854992, 474/512 signers (period 1447) |
| finalized beacon block | slot 11854911, root 0x3177feac7d7f2535dea61f5992b63f8eb70630008943457096693997176785d9 |
| bound execution block (the bid's parent) | 12393467, hash 0xf5f0fe9edb59acf2e3e89e43c7d1a23e0e45c3ea277c759e69fcb5f8f49c8d3d |
| its state root / receipts root | 0x39beae1c8e0277c3983002e5051cdb938be8424118d8c41d140a2d2dc15f18a7 / 0x8df90224b9d1c9a30f38a6a5310dd91efdab1d9678cd691cce195442c525b17c |
| execution head when the proofs were fetched | 12393555 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a6af03e7d3f8, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 7, log 0 of 2 (`logIndex` 4): 0x93083f60f1877a6ba974d5ed88bb74943deb8390 from 0xc7072ba9db20c19f2b5ee3320db0c62f06c0f1fd to 0x0000000000000000000000000000000000000000, value 10000000000000000000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-23T02:41:08Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-23T02:41:09Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xf5f0fe9edb59acf2e3e89e43c7d1a23e0e45c3ea277c759e69fcb5f8f49c8d3d", false]` | block.json |  |
| 2026-12-23T02:41:09Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd1bfb"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12393467.json |  |
| 2026-12-23T02:41:21Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd1bfb"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12393467.json |  |
| 2026-12-23T02:41:21Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-23T02:41:21Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd1bfb"]` | receipts_12393467.json |  |
| 2026-12-23T02:41:21Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0xf5f0fe9edb59acf2e3e89e43c7d1a23e0e45c3ea277c759e69fcb5f8f49c8d3d", false]` | block_second.json |  |
| 2026-12-23T02:41:22Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11854911` | beacon_header_11854911_second.json |  |
