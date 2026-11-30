# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11681792 (2026-11-29T01:18:24Z, period 1426, Gloas layout), block root `0x9b2b8d49af4febeb0934b0810cd0ad364acb7cbe5fa6dcbc4c328eea6f33fade`, the second provider's; Init valid until 2026-12-14T18:09:36Z |
| freshness | checked at 2026-11-30T02:50:33Z: the finalized block 921 s old, the bootstrap 91929 s old (bounds 7200 and 115200 s) |
| period updates | 1426 (finalized slot 11681792; advanced False, adopted True) |
| finality update | finalizes slot 11689376 (2026-11-30T02:35:12Z), root `0x5b5013e353c1516ebce417f542948c59d6cc7d06758875147184841d87d95373` (the second provider's), signature slot 11689441, 490/512 signers |
| its execution block | 12240751, hash `0x2910ed2d8e9e46ae460168dafd4a3e0d75b3fb747027c62856ca22af5efb2847` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c8c702b63537` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 4 log 0: token `0xeffae424350624d990d6390251b60c84c37df1c2`, from `0x0000000000000000000000000000000000000000` to `0x935525eaa391f7da11c1c94f90eb4c02d9889818`, amount 18000000000 |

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

