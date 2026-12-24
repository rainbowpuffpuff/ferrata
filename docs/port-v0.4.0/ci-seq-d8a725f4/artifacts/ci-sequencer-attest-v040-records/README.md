# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11862016 (2026-12-24T02:03:12Z, period 1448, Gloas layout), block root `0x23978475fc67e5d89d479366fc350dbd4bbb268ba268b35bf3d5a41bd19803d5`, the second provider's; Init valid until 2027-01-08T18:54:24Z |
| freshness | checked at 2026-12-24T22:31:49Z: the finalized block 1141 s old, the bootstrap 73717 s old (bounds 7200 and 115200 s) |
| period updates | 1448 (finalized slot 11862016; advanced False, adopted True) |
| finality update | finalizes slot 11868064 (2026-12-24T22:12:48Z), root `0x8ca4f4ed6d2e87538c3142739f966cef0f2a119c1ebd7c9cd75b5cdb7b7bae8b` (the second provider's), signature slot 11868130, 480/512 signers |
| its execution block | 12405680, hash `0xbe0307a45f8d283c5fbafa1e700c87f0e4a0b8a3ccea5e5e26656e700762cf94` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a8d4963201e0` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 23 log 0: token `0x1519199eeb1bcc4b09b3ed5ed65a03280d6ceb53`, from `0xaa51cd048dc84eb5db64381f407ad6be0742f046` to `0xd5bee92df4b02c03c30676784724c74a837d1fff`, amount 1102326 |

| phase | sent | applied | refused (exit code) | reverted | other |
|---|---:|---:|---:|---:|---:|
| deploy | 20 | 20 | 0 | 0 | 0 |
| fresh-follow | 11 | 11 | 0 | 0 | 0 |
| fresh-scenarios | 41 | 23 | 16 | 2 | 0 |
| fresh-consume | 17 | 12 | 5 | 0 | 0 |
| fresh-private | 2 | 2 | 0 | 0 | 0 |

- phases: `info deploy fresh-follow fresh-scenarios fresh-consume fresh-private export`
- outcome: every phase ran to its end (the check step asserts each outcome)
- records: `records/` (run.tsv the manifest, summary.txt, chain.tsv, blocks.borsh, programs.tsv, instances.tsv,
  environment.md, logs/, private/), `fresh/` (the fetched data, each directory pinned by its SHA256SUMS; check.json,
  fetch.log), `sequencer-attest.log`

