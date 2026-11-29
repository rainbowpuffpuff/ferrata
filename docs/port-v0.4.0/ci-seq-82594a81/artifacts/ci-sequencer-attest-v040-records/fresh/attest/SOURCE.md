# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-28T22:46:06Z and 2026-11-28T22:46:08Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11681024, signature slot 11681025, 474/512 signers (period 1425) |
| finalized beacon block | slot 11680959, root 0xff14d8d9f45696ed4809f8c6c1660ef768c08faced6ade399abe24416db783b8 |
| bound execution block (the bid's parent) | 12232857, hash 0x1d9184f86889a93e9e4dd28a82606735be392efdccab94338c07cd0f2035fb5d |
| its state root / receipts root | 0x2a6aa60692909869c2ac3af49e67c787fc63f9584258feaa43fe4944d54c5312 / 0x9e896eb2a9949ada117a8334bb92e657b61943ce470cff28c83c86862acb370c |
| execution head when the proofs were fetched | 12232925 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c90fb45d3d69, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 13, log 0 of 3 (`logIndex` 11): 0xcb8a43c0f37bd468bf06fc9708f7957c8a52362d from 0x0a9d310d6f39b9f17fd8337f898c7ff77efa6a62 to 0x2020a21b3cfcbf076516b5499a34734c71f71598, value 8226171448 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-28T22:46:06Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-28T22:46:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x1d9184f86889a93e9e4dd28a82606735be392efdccab94338c07cd0f2035fb5d", false]` | block.json |  |
| 2026-11-28T22:46:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbaa899"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12232857.json |  |
| 2026-11-28T22:46:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbaa899"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12232857.json |  |
| 2026-11-28T22:46:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-28T22:46:06Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbaa899"]` | receipts_12232857.json |  |
| 2026-11-28T22:46:07Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x1d9184f86889a93e9e4dd28a82606735be392efdccab94338c07cd0f2035fb5d", false]` | block_second.json |  |
| 2026-11-28T22:46:07Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11680959` | beacon_header_11680959_second.json |  |
