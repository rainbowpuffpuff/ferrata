# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11845632 (2026-12-21T19:26:24Z, period 1446, Gloas layout), block root `0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0`, the second provider's; Init valid until 2027-01-06T12:17:36Z |
| freshness | checked at 2026-12-22T19:23:03Z: the finalized block 951 s old, the bootstrap 86199 s old (bounds 7200 and 115200 s) |
| period updates | 1446 (finalized slot 11845632; advanced False, adopted True) |
| finality update | finalizes slot 11852736 (2026-12-22T19:07:12Z), root `0x75a8dd75ea1eebeac00a9cc20e989c2bc432c936d1c6b48b3968364ab7ae90f2` (the second provider's), signature slot 11852802, 478/512 signers |
| its execution block | 12391545, hash `0x72a1c5eac86c995b220e1aec4f3a82addb5b668aa04aaf748453e4144248371e` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a602d6630e78` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 1 log 0: token `0x4eef93356089c7997528b764cbd937416c259d61`, from `0xd17da1c7e11c8bd52e02c58e44688445785c0497` to `0x11935f80d8986cc9deeeb97fa0d4c398a2504c81`, amount 2000000 |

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

