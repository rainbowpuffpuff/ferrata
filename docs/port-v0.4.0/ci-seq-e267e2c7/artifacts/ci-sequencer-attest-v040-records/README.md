# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11681792 (2026-11-29T01:18:24Z, period 1426, Gloas layout), block root `0x9b2b8d49af4febeb0934b0810cd0ad364acb7cbe5fa6dcbc4c328eea6f33fade`, the second provider's; Init valid until 2026-12-14T18:09:36Z |
| freshness | checked at 2026-11-30T05:10:42Z: the finalized block 882 s old, the bootstrap 100338 s old (bounds 7200 and 115200 s) |
| period updates | 1426 (finalized slot 11681792; advanced False, adopted True) |
| finality update | finalizes slot 11690080 (2026-11-30T04:56:00Z), root `0xa2dcd2a35a3c94432210839867bc05ce240a038acebe9b6ff85ae16806bf13be` (the second provider's), signature slot 11690145, 489/512 signers |
| its execution block | 12241404, hash `0xb3c83c4afcdac1e29ac41aebef696da0cfd415941aaf811479383a6fd9af4e28` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c8c6cfd5c700` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 0 log 1: token `0xc8bdca3cfd13bcb2b1e5c4aa3bc35c7196009e2b`, from `0x5263121df28f91ec3c2773814a7c798c0849e148` to `0x8227828483fff2bf35e2eb5d1688ccc252c8cf20`, amount 40029812073453542 |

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

