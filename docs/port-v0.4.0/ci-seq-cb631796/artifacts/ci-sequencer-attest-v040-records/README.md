# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11862016 (2026-12-24T02:03:12Z, period 1448, Gloas layout), block root `0x23978475fc67e5d89d479366fc350dbd4bbb268ba268b35bf3d5a41bd19803d5`, the second provider's; Init valid until 2027-01-08T18:54:24Z |
| freshness | checked at 2026-12-24T19:51:29Z: the finalized block 1121 s old, the bootstrap 64097 s old (bounds 7200 and 115200 s) |
| period updates | 1448 (finalized slot 11862016; advanced False, adopted True) |
| finality update | finalizes slot 11867264 (2026-12-24T19:32:48Z), root `0x5159c547127c23ba7fb4052472510c7e5f0059316207cc61de488c4d472a568e` (the second provider's), signature slot 11867329, 480/512 signers |
| its execution block | 12404936, hash `0x762ab8fc8c3a9e24cb287550a3756f478995ed7f45897547d3485fee02669872` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a8ecbec2b328` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 0 log 0: token `0x1519199eeb1bcc4b09b3ed5ed65a03280d6ceb53`, from `0xaa51cd048dc84eb5db64381f407ad6be0742f046` to `0xd5bee92df4b02c03c30676784724c74a837d1fff`, amount 1102326 |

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

