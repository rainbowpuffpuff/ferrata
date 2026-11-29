# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11673600 (2026-11-27T22:00:00Z, period 1425, Gloas layout), block root `0x065d112a62a2b7d5249762cdbce437c2155425a8dc232c9b9b7c289af1ac5bb1`, the second provider's; Init valid until 2026-12-13T14:51:12Z |
| freshness | checked at 2026-11-28T22:46:08Z: the finalized block 860 s old, the bootstrap 89168 s old (bounds 7200 and 115200 s) |
| period updates | 1425 (finalized slot 11673600; advanced False, adopted True) |
| finality update | finalizes slot 11680959 (2026-11-28T22:31:48Z), root `0xff14d8d9f45696ed4809f8c6c1660ef768c08faced6ade399abe24416db783b8` (the second provider's), signature slot 11681025, 474/512 signers |
| its execution block | 12232857, hash `0x1d9184f86889a93e9e4dd28a82606735be392efdccab94338c07cd0f2035fb5d` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c90fb45d3d69` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 13 log 0: token `0xcb8a43c0f37bd468bf06fc9708f7957c8a52362d`, from `0x0a9d310d6f39b9f17fd8337f898c7ff77efa6a62` to `0x2020a21b3cfcbf076516b5499a34734c71f71598`, amount 8226171448 |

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

