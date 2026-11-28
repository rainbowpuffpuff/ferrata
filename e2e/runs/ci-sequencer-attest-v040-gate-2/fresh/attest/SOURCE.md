# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-28T20:30:04Z and 2026-11-28T20:30:36Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11680320, signature slot 11680321, 474/512 signers (period 1425) |
| finalized beacon block | slot 11680256, root 0xbaf5e4b2a570ab3e2a61a34bd4c4bd38d4258e832eb6c56fbfc972fb42c0073c |
| bound execution block (the bid's parent) | 12232196, hash 0xff02d989e5fcf541743293a973d272bc9ad7ab044e989df3fbfbb54778f24c1f |
| its state root / receipts root | 0x92a93c244a10bfee84f3a0af2e5563d7f43e2a9dd9e235619c2a69d6637663df / 0xa60a2af6f2b3485bb2b785a0e43fe901c8b3cd3e43f5c07d3f75c30f5bf4e30b |
| execution head when the proofs were fetched | 12232285 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c90fb9633f1a, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 32, log 0 of 4 (`logIndex` 40): 0x07ea2ff889e6228cded329a09f66e370f12c705e from 0x0000000000000000000000000000000000000000 to 0x108543d1fd24d2000dc35c71fa9b63b9646b23c3, value 306080040167852 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-28T20:30:04Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-28T20:30:04Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xff02d989e5fcf541743293a973d272bc9ad7ab044e989df3fbfbb54778f24c1f", false]` | block.json |  |
| 2026-11-28T20:30:35Z | https://eth-sepolia.api.onfinality.io/public | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbaa604"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12232196.json |  |
| 2026-11-28T20:30:35Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbaa604"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12232196.json |  |
| 2026-11-28T20:30:35Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-28T20:30:35Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbaa604"]` | receipts_12232196.json |  |
| 2026-11-28T20:30:35Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0xff02d989e5fcf541743293a973d272bc9ad7ab044e989df3fbfbb54778f24c1f", false]` | block_second.json |  |
| 2026-11-28T20:30:36Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11680256` | beacon_header_11680256_second.json |  |
