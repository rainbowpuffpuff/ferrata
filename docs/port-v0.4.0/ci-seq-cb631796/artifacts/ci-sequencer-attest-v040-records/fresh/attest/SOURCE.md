# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-24T19:51:11Z and 2026-12-24T19:51:29Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11867328, signature slot 11867329, 480/512 signers (period 1448) |
| finalized beacon block | slot 11867264, root 0x5159c547127c23ba7fb4052472510c7e5f0059316207cc61de488c4d472a568e |
| bound execution block (the bid's parent) | 12404936, hash 0x762ab8fc8c3a9e24cb287550a3756f478995ed7f45897547d3485fee02669872 |
| its state root / receipts root | 0x25942efa1c7d246f4343cf3b37fa1fe0e03ae521c676a637f407d04d55d00d61 / 0x5b1b755e4fd4e542ecbfe3d4501cab981ca8f9a70a277a5102648894e914ebe4 |
| execution head when the proofs were fetched | 12405025 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a8ecbec2b328, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 0, log 0 of 1 (`logIndex` 0): 0x1519199eeb1bcc4b09b3ed5ed65a03280d6ceb53 from 0xaa51cd048dc84eb5db64381f407ad6be0742f046 to 0xd5bee92df4b02c03c30676784724c74a837d1fff, value 1102326 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-24T19:51:11Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-24T19:51:12Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x762ab8fc8c3a9e24cb287550a3756f478995ed7f45897547d3485fee02669872", false]` | block.json |  |
| 2026-12-24T19:51:12Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd48c8"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12404936.json |  |
| 2026-12-24T19:51:28Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd48c8"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12404936.json |  |
| 2026-12-24T19:51:28Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-24T19:51:28Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd48c8"]` | receipts_12404936.json |  |
| 2026-12-24T19:51:29Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x762ab8fc8c3a9e24cb287550a3756f478995ed7f45897547d3485fee02669872", false]` | block_second.json |  |
| 2026-12-24T19:51:29Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11867264` | beacon_header_11867264_second.json |  |
