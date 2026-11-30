# Sepolia fixture of the attestation tests under a Gloas record

Fetched by `lez/scripts/fetch-attest-fixture.py --network sepolia` between 2026-11-30T05:10:39Z and 2026-11-30T05:10:42Z
(UTC). Every request went to a public endpoint without an API key, with User-Agent `curl/8`.
Responses are stored byte for byte; `header.rlp` is rebuilt from `block.json` by the script, which
checked that it hashes to the bound block hash; `fixture.json` records the script's choices.
`SHA256SUMS` pins every file.

| | |
|---|---|
| chain | sepolia, chain id 11155111 |
| finality update (Gloas) | attested slot 11690144, signature slot 11690145, 489/512 signers (period 1427) |
| finalized beacon block | slot 11690080, root 0xa2dcd2a35a3c94432210839867bc05ce240a038acebe9b6ff85ae16806bf13be |
| bound execution block (the bid's parent) | 12241404, hash 0xb3c83c4afcdac1e29ac41aebef696da0cfd415941aaf811479383a6fd9af4e28 |
| its state root / receipts root | 0xffad132b96b65f7247447e4b8ab92fb0c82c355e539077ceadc8ab9d143fcdab / 0x992acb0d0909bb0c491e7815937b3e0de95fa485549c75b533ff071a13321d02 |
| execution head when the proofs were fetched | 12241475 |
| storage | 0x1c7d4b196cb0c7b01d743fbc6116a902379c7238 slot 0x000000000000000000000000000000000000000000000000000000000000000b = 0x0000000000000000000000000000000000000000000000009512c8c6cfd5c700, equal to `totalSupply()` at the block |
| ERC-20 `Transfer` | tx 0, log 1 of 2 (`logIndex` 1): 0xc8bdca3cfd13bcb2b1e5c4aa3bc35c7196009e2b from 0x5263121df28f91ec3c2773814a7c798c0849e148 to 0x8227828483fff2bf35e2eb5d1688ccc252c8cf20, value 40029812073453542 |

## Requests

| UTC | endpoint | request | file | note |
|---|---|---|---|---|
| 2026-11-30T05:10:39Z | https://lodestar-sepolia.chainsafe.io | `GET /eth/v1/beacon/light_client/finality_update` | finality_update.ssz | gloas |
| 2026-11-30T05:10:40Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockByHash ["0xb3c83c4afcdac1e29ac41aebef696da0cfd415941aaf811479383a6fd9af4e28", false]` | block.json |  |
| 2026-11-30T05:10:40Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getProof ["0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", ["0x000000000000000000000000000000000000000000000000000000000000000b"], "0xbac9fc"]` | proof_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_12241404.json |  |
| 2026-11-30T05:10:40Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_call [{"to": "0x1c7d4b196cb0c7b01d743fbc6116a902379c7238", "data": "0x18160ddd"}, "0xbac9fc"]` | call_0x1c7d4b196cb0c7b01d743fbc6116a902379c7238_totalSupply_12241404.json |  |
| 2026-11-30T05:10:40Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_blockNumber []` |  |  |
| 2026-11-30T05:10:40Z | https://ethereum-sepolia-rpc.publicnode.com | `eth_getBlockReceipts ["0xbac9fc"]` | receipts_12241404.json |  |
| 2026-11-30T05:10:40Z | https://1rpc.io/sepolia | `eth_getBlockByHash ["0xb3c83c4afcdac1e29ac41aebef696da0cfd415941aaf811479383a6fd9af4e28", false]` | block_second.json |  |
| 2026-11-30T05:10:41Z | https://ethereum-sepolia-beacon-api.publicnode.com | `GET /eth/v1/beacon/headers/11690080` | beacon_header_11690080_second.json |  |
