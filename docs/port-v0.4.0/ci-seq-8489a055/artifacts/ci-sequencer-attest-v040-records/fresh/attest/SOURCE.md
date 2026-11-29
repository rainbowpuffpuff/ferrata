# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-29T09:03:49Z and 2026-11-29T09:03:51Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11684096, signature slot 11684097, 490/512 signers (period 1426) |
| finalized beacon block | slot 11684032, root 0x1905f35d5cdec5e5c25a9ae4779ab7874273006da919a2a5d8fd0bf6e13e424f |
| bound execution block (the bid's parent) | 12235738, hash 0xd8fe14c8a6429b08e7ed3cf3efeed3e60580783bae0fad45c4ff09481a8e29de |
| its state root / receipts root | 0x6170de9cf1dd774ac500477c03e60175246cf1f9e9a67f6c301e4d521ba09116 / 0xaeefb92f11be88401a1306d8e3435ed1296486ac4177c771768cbf8d8e998b8a |
| execution head when the proofs were fetched | 12235825 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c8e36c957809, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 7, log 0 of 63 (`logIndex` 8): 0xcb82e72d3689587b9613349ff51bcc8f4bb6b0b2 from 0x46379c2288b3916adb5981e25d490c2de41c79e6 to 0x98e7c6b27f58e20f69bcfb315831297fbab2da55, value 50000000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-29T09:03:49Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-29T09:03:49Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xd8fe14c8a6429b08e7ed3cf3efeed3e60580783bae0fad45c4ff09481a8e29de", false]` | block.json |  |
| 2026-11-29T09:03:50Z | https://rpc.sepolia.ethpandaops.io | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbab3da"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12235738.json |  |
| 2026-11-29T09:03:50Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbab3da"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12235738.json |  |
| 2026-11-29T09:03:50Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-29T09:03:50Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbab3da"]` | receipts_12235738.json |  |
| 2026-11-29T09:03:50Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0xd8fe14c8a6429b08e7ed3cf3efeed3e60580783bae0fad45c4ff09481a8e29de", false]` | block_second.json |  |
| 2026-11-29T09:03:51Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11684032` | beacon_header_11684032_second.json |  |
