# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-02T13:50:40Z and 2026-12-02T13:51:18Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11707142, signature slot 11707143, 458/512 signers (period 1429) |
| finalized beacon block | slot 11707072, root 0xb21fea5b0aca451ecc9006d0f6acb93c3ef2eb923614dc5a337bc5d757e1f5b9 |
| bound execution block (the bid's parent) | 12257001, hash 0x65281f8938d342aad73894e8fcfd973b419e7889b292707641179801e1e52485 |
| its state root / receipts root | 0xa84751f6dfb0b8455ded9ac5d558872b624f9faa17d2280f79d9f0de59d4c83d / 0x63ea661d115a43372c63b8fbdcd2530f495632969a13d01451fe1de5a4d107fc |
| execution head when the proofs were fetched | 12257078 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c64d153c1f28, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 1, log 0 of 1 (`logIndex` 1): 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 from 0x75c0c372da875a4fc78e8a37f58618a6d18904e8 to 0x5459a8780a5fd82e45c3db61b72b901e1ea8222e, value 1130000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-02T13:50:40Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-02T13:50:40Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0x65281f8938d342aad73894e8fcfd973b419e7889b292707641179801e1e52485", false]` | block.json |  |
| 2026-12-02T13:50:45Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbb06e9"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12257001.json |  |
| 2026-12-02T13:50:45Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbb06e9"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12257001.json |  |
| 2026-12-02T13:50:46Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-02T13:50:46Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbb06e9"]` | receipts_12257001.json |  |
| 2026-12-02T13:51:18Z | https://rpc.sepolia.ethpandaops.io | `eth_getBlockByHash ["0x65281f8938d342aad73894e8fcfd973b419e7889b292707641179801e1e52485", false]` | block_second.json |  |
| 2026-12-02T13:51:18Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11707072` | beacon_header_11707072_second.json |  |
