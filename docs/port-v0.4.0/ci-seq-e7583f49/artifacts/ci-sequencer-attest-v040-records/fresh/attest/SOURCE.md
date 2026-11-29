# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-29T11:09:06Z and 2026-11-29T11:09:09Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11684737, signature slot 11684738, 490/512 signers (period 1426) |
| finalized beacon block | slot 11684672, root 0x982b48a87b04820bc6f81a40f43abdb1d091dbd65232d8a4fef86121e7ef577b |
| bound execution block (the bid's parent) | 12236340, hash 0x24144459b4fe04d2f8096aa669f0a6ed3c016269876d9d1ec85a78c800884040 |
| its state root / receipts root | 0xbe820598ec1396a16688978ed2c5ccd531f6dda7d33c5d22aea477f163d9b813 / 0x9e8cea7af0897deb3fb30e86e104f556cc5b612f360ac80d52918561f715a2ca |
| execution head when the proofs were fetched | 12236411 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c8e32ad7a4e1, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 0, log 3 of 12 (`logIndex` 3): 0x7b79995e5f793a07bc00c21412e50ecae098e7f9 from 0xa7615e515c9280c9f0e5cec137a7697b2aa4cf93 to 0x98419759d84d2967b4dd8c8343bec694fdbfc420, value 894476527856130 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-29T11:09:06Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-29T11:09:07Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x24144459b4fe04d2f8096aa669f0a6ed3c016269876d9d1ec85a78c800884040", false]` | block.json |  |
| 2026-11-29T11:09:07Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbab634"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12236340.json |  |
| 2026-11-29T11:09:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbab634"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12236340.json |  |
| 2026-11-29T11:09:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-29T11:09:08Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbab634"]` | receipts_12236340.json |  |
| 2026-11-29T11:09:08Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0x24144459b4fe04d2f8096aa669f0a6ed3c016269876d9d1ec85a78c800884040", false]` | block_second.json |  |
| 2026-11-29T11:09:08Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11684672` | beacon_header_11684672_second.json |  |
