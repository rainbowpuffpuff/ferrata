# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-24T01:00:51Z and 2026-12-24T01:01:10Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11861699, signature slot 11861700, 478/512 signers (period 1447) |
| finalized beacon block | slot 11861632, root 0x2556754bfaf731b22e736e4cf460aa1d0394a2d9729f032ab680a7e53746201f |
| bound execution block (the bid's parent) | 12399662, hash 0x0ace6272e34327a279bac3f1fd08e53cfd2625cce07d4fe81912f5f58719214e |
| its state root / receipts root | 0xddc6f8fb8689f102061eb7837f6057af54da2fac24ed2ad7de8e99e38df75098 / 0xb2c7b5e4c72148a8e7c78225722fa8ae20df94979af8f8c478ca4cb741e4c17a |
| execution head when the proofs were fetched | 12399730 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a6184689ea57, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 8, log 0 of 3 (`logIndex` 17): 0x4eef93356089c7997528b764cbd937416c259d61 from 0x78bc0f723a25dfc9d35918597784483e7bd56b41 to 0x11935f80d8986cc9deeeb97fa0d4c398a2504c81, value 1540000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-24T01:00:51Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-24T01:00:52Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x0ace6272e34327a279bac3f1fd08e53cfd2625cce07d4fe81912f5f58719214e", false]` | block.json |  |
| 2026-12-24T01:00:52Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd342e"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12399662.json |  |
| 2026-12-24T01:00:59Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd342e"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12399662.json |  |
| 2026-12-24T01:00:59Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-24T01:00:59Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd342e"]` | receipts_12399662.json |  |
| 2026-12-24T01:00:59Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x0ace6272e34327a279bac3f1fd08e53cfd2625cce07d4fe81912f5f58719214e", false]` | block_second.json |  |
| 2026-12-24T01:01:10Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11861632` | beacon_header_11861632_second.json |  |
