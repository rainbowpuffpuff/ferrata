# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-12-23T20:13:12Z and 2026-12-23T20:13:14Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11860256, signature slot 11860257, 478/512 signers (period 1447) |
| finalized beacon block | slot 11860192, root 0x4e44842926b50223e4ba71a69f7c75d448105f0f37bd39486ee5c5f35a1fca80 |
| bound execution block (the bid's parent) | 12398318, hash 0xb6e7ce73fb030b4522fa1c787cda968755ef8db4e711314e21094624e087e091 |
| its state root / receipts root | 0xaf587382af9facc1a9fd25188ce08988d27e948f0dd6a668534082e06e6f4a69 / 0x5ba0edacba921d41273346da940ca7f5a98ae5065ea3c7a48948505066dccad6 |
| execution head when the proofs were fetched | 12398387 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512a638810bf749, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 0, log 0 of 3 (`logIndex` 0): 0x4eef93356089c7997528b764cbd937416c259d61 from 0xd4426fbc0201a48d6c490792011d65dfa5c1fe96 to 0x11935f80d8986cc9deeeb97fa0d4c398a2504c81, value 1160000 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-12-23T20:13:12Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-12-23T20:13:13Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xb6e7ce73fb030b4522fa1c787cda968755ef8db4e711314e21094624e087e091", false]` | block.json |  |
| 2026-12-23T20:13:13Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbd2eee"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12398318.json |  |
| 2026-12-23T20:13:13Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbd2eee"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12398318.json |  |
| 2026-12-23T20:13:13Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-12-23T20:13:13Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbd2eee"]` | receipts_12398318.json |  |
| 2026-12-23T20:13:13Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0xb6e7ce73fb030b4522fa1c787cda968755ef8db4e711314e21094624e087e091", false]` | block_second.json |  |
| 2026-12-23T20:13:14Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11860192` | beacon_header_11860192_second.json |  |
