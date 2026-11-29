# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11681792 (2026-11-29T01:18:24Z, period 1426, Gloas layout), block root `0x9b2b8d49af4febeb0934b0810cd0ad364acb7cbe5fa6dcbc4c328eea6f33fade`, the second provider's; Init valid until 2026-12-14T18:09:36Z |
| freshness | checked at 2026-11-29T09:03:51Z: the finalized block 1047 s old, the bootstrap 27927 s old (bounds 7200 and 115200 s) |
| period updates | 1426 (finalized slot 11681792; advanced False, adopted True) |
| finality update | finalizes slot 11684032 (2026-11-29T08:46:24Z), root `0x1905f35d5cdec5e5c25a9ae4779ab7874273006da919a2a5d8fd0bf6e13e424f` (the second provider's), signature slot 11684097, 490/512 signers |
| its execution block | 12235738, hash `0xd8fe14c8a6429b08e7ed3cf3efeed3e60580783bae0fad45c4ff09481a8e29de` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c8e36c957809` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 7 log 0: token `0xcb82e72d3689587b9613349ff51bcc8f4bb6b0b2`, from `0x46379c2288b3916adb5981e25d490c2de41c79e6` to `0x98e7c6b27f58e20f69bcfb315831297fbab2da55`, amount 50000000 |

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

