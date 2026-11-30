# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11690016 (2026-11-30T04:43:12Z, period 1427, Gloas layout), block root `0xbf2b46b239424bf09b652fda326723e9a3b82b4677b5e67d37ea1c0717aef38a`, the second provider's; Init valid until 2026-12-15T21:34:24Z |
| freshness | checked at 2026-11-30T18:37:20Z: the finalized block 896 s old, the bootstrap 50048 s old (bounds 7200 and 115200 s) |
| period updates | 1427 (finalized slot 11690016; advanced False, adopted True) |
| finality update | finalizes slot 11694112 (2026-11-30T18:22:24Z), root `0x505099ee7729838f3ea86c1e08a73fb66a9456ffe1739ceb2d61b6f086f9dc39` (the second provider's), signature slot 11694177, 489/512 signers |
| its execution block | 12245141, hash `0xa8263dee5131a7387b777d1a52a97ec1d12f01d023ea2121dd2a4da224657b15` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c8c43376626b` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 4 log 0: token `0xf55b2ab657147e94b228a2575483ea3c73c88275`, from `0x0000000000000000000000000000000000000000` to `0x27a34408bdf29f5a90243a77a1e63b7f5304fdba`, amount 1000000000 |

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

