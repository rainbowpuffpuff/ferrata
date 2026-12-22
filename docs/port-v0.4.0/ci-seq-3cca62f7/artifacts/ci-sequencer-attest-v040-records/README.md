# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11845632 (2026-12-21T19:26:24Z, period 1446, Gloas layout), block root `0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0`, the second provider's; Init valid until 2027-01-06T12:17:36Z |
| freshness | checked at 2026-12-22T15:11:35Z: the finalized block 839 s old, the bootstrap 71111 s old (bounds 7200 and 115200 s) |
| period updates | 1446 (finalized slot 11845632; advanced False, adopted True) |
| finality update | finalizes slot 11851488 (2026-12-22T14:57:36Z), root `0xab949c766be1edc3aa1efe422502d832eeb7acfaa0ad5038122776244b27ef25` (the second provider's), signature slot 11851553, 478/512 signers |
| its execution block | 12390376, hash `0x714be91b76d3470a09034d3bf44bbc7587504ee35af8f34d70a27245a8ba7321` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a66aae598ed4` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 1 log 0: token `0xe24cc08712abfcd918746d50e0f377db1c81f966`, from `0xb3ce39ef92bbc4b4ffc2789e5fc4f2648c089de4` to `0x11935f80d8986cc9deeeb97fa0d4c398a2504c81`, amount 10301377879549371324542 |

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

