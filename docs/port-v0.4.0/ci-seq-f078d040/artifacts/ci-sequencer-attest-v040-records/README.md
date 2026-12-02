# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11706368 (2026-12-02T11:13:36Z, period 1429, Gloas layout), block root `0x661c55436a04c7fcf44c51887afe0a246540b5d7045af7edf7804f84841f58ea`, the second provider's; Init valid until 2026-12-18T04:04:48Z |
| freshness | checked at 2026-12-02T13:51:18Z: the finalized block 1014 s old, the bootstrap 9462 s old (bounds 7200 and 115200 s) |
| period updates | 1429 (finalized slot 11706368; advanced False, adopted True) |
| finality update | finalizes slot 11707072 (2026-12-02T13:34:24Z), root `0xb21fea5b0aca451ecc9006d0f6acb93c3ef2eb923614dc5a337bc5d757e1f5b9` (the second provider's), signature slot 11707143, 458/512 signers |
| its execution block | 12257001, hash `0x65281f8938d342aad73894e8fcfd973b419e7889b292707641179801e1e52485` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c64d153c1f28` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 1 log 0: token `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238`, from `0x75c0c372da875a4fc78e8a37f58618a6d18904e8` to `0x5459a8780a5fd82e45c3db61b72b901e1ea8222e`, amount 1130000 |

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

