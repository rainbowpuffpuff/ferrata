# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-22T19:23:00Z and 2026-12-22T19:23:03Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11852801, signature slot 11852802, 478/512 signers (period 1446) |
| finalized beacon block | slot 11852736, root 0x75a8dd75ea1eebeac00a9cc20e989c2bc432c936d1c6b48b3968364ab7ae90f2 |
| bound execution block (the bid's parent) | 12391545, hash 0x72a1c5eac86c995b220e1aec4f3a82addb5b668aa04aaf748453e4144248371e |
| its state root / receipts root | 0x80033dff4d292f5afaf587951a8c740c2277339182490cde1d1578109555d605 / 0x7040d61f16b67c82c96cc7882c2963301f7e445ef07c8d21cff87af57859d754 |
| execution head when the proofs were fetched | 12391619 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a602d6630e78, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 1, log 0 of 3 (`logIndex` 5): 0x4eef93356089c7997528b764cbd937416c259d61 from 0xd17da1c7e11c8bd52e02c58e44688445785c0497 to 0x11935f80d8986cc9deeeb97fa0d4c398a2504c81, value 2000000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-22T19:23:00Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-22T19:23:01Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x72a1c5eac86c995b220e1aec4f3a82addb5b668aa04aaf748453e4144248371e", false]` | block.json |  |
| 2026-12-22T19:23:01Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd1479"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12391545.json |  |
| 2026-12-22T19:23:01Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd1479"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12391545.json |  |
| 2026-12-22T19:23:01Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-22T19:23:02Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd1479"]` | receipts_12391545.json |  |
| 2026-12-22T19:23:02Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x72a1c5eac86c995b220e1aec4f3a82addb5b668aa04aaf748453e4144248371e", false]` | block_second.json |  |
| 2026-12-22T19:23:02Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11852736` | beacon_header_11852736_second.json |  |
