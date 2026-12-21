# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-21T13:30:08Z and 2026-12-21T13:30:09Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11843848, signature slot 11843849, 485/512 signers (period 1445) |
| finalized beacon block | slot 11843776, root 0x89ff76a47d7254cd2ccc0787cd0bb5b280b2d8fb08932663a0e416e7aaf4e9bd |
| bound execution block (the bid's parent) | 12383153, hash 0x0d4c49c027182dfd1e12e7fa830e1e8ab82711c233b39f26de121a8137e3a8d0 |
| its state root / receipts root | 0x7603d4dbe94a09903cff1290e8c371f1fa3171cfff6d3a353b983618a4307eb9 / 0x8f7bde6c2e366707de26cbacc98bfbf0e30f63faaf0905bf4dec1b5d21d92bfb |
| execution head when the proofs were fetched | 12383221 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a7289976725f, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 13, log 0 of 1 (`logIndex` 12): 0x6b450d0772914e74d933264a5e5c9059071cf08d from 0x3d8136671a695c609bcff404305ba25abf89c47f to 0x15014bb6042ec986762f9d7edd56e3e13add830a, value 26779813 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-21T13:30:08Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-21T13:30:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x0d4c49c027182dfd1e12e7fa830e1e8ab82711c233b39f26de121a8137e3a8d0", false]` | block.json |  |
| 2026-12-21T13:30:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbcf3b1"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12383153.json |  |
| 2026-12-21T13:30:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbcf3b1"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12383153.json |  |
| 2026-12-21T13:30:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-21T13:30:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbcf3b1"]` | receipts_12383153.json |  |
| 2026-12-21T13:30:08Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x0d4c49c027182dfd1e12e7fa830e1e8ab82711c233b39f26de121a8137e3a8d0", false]` | block_second.json |  |
| 2026-12-21T13:30:09Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11843776` | beacon_header_11843776_second.json |  |
