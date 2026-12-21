# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11837440 (2026-12-20T16:08:00Z, period 1445, Gloas layout), block root `0x3cb04f02fea95b78d639290adef4cac0e648447d436b0b030286aff6714d864a`, the second provider's; Init valid until 2027-01-05T08:59:12Z |
| freshness | checked at 2026-12-21T02:54:07Z: the finalized block 1135 s old, the bootstrap 38767 s old (bounds 7200 and 115200 s) |
| period updates | 1445 (finalized slot 11837440; advanced False, adopted True) |
| finality update | finalizes slot 11840576 (2026-12-21T02:35:12Z), root `0xd07b161415b4252f00b8b29ee876eab4156c6fedd260349fcd43f87e3a74ab38` (the second provider's), signature slot 11840642, 485/512 signers |
| its execution block | 12380184, hash `0x9d8b37b6572ee179172bad05e6e4c7f305a72f373a9543c533b769dafa5bd713` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a85b563c7277` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 1 log 0: token `0x899d225d779f41fa1ab422ab1b8a9408296dd5c6`, from `0x0000000000000000000000000000000000000000` to `0x4eebc688d4f0e1d6211bf71138cf6bfaec30b4d3`, amount 187919745833632613493 |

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

