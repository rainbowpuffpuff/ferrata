# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11681792 (2026-11-29T01:18:24Z, period 1426, Gloas layout), block root `0x9b2b8d49af4febeb0934b0810cd0ad364acb7cbe5fa6dcbc4c328eea6f33fade`, the second provider's; Init valid until 2026-12-14T18:09:36Z |
| freshness | checked at 2026-11-29T04:44:22Z: the finalized block 838 s old, the bootstrap 12358 s old (bounds 7200 and 115200 s) |
| period updates | 1426 (finalized slot 11681792; advanced False, adopted True) |
| finality update | finalizes slot 11682752 (2026-11-29T04:30:24Z), root `0x46ed1efa98dfc92656352e0aaa94686039bd6b23b960e8fdf009c426c2ad0090` (the second provider's), signature slot 11682817, 490/512 signers |
| its execution block | 12234544, hash `0x66301b6741073ba2f7b59f78304a202725ce4fc8778fddc7eb76136c2eda5438` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c90e84690178` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 8 log 3: token `0xcbc5ba2476ea0b341eaae67812da539fd333a056`, from `0x1cdd7816dcf4924dc0266e1cc6e48d05088710e7` to `0x0046d32eca4e3035d169fb1a4ec7a42bd6d8abc8`, amount 10540 |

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

