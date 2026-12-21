# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11837440 (2026-12-20T16:08:00Z, period 1445, Gloas layout), block root `0x3cb04f02fea95b78d639290adef4cac0e648447d436b0b030286aff6714d864a`, the second provider's; Init valid until 2027-01-05T08:59:12Z |
| freshness | checked at 2026-12-21T13:30:09Z: the finalized block 897 s old, the bootstrap 76929 s old (bounds 7200 and 115200 s) |
| period updates | 1445 (finalized slot 11837440; advanced False, adopted True) |
| finality update | finalizes slot 11843776 (2026-12-21T13:15:12Z), root `0x89ff76a47d7254cd2ccc0787cd0bb5b280b2d8fb08932663a0e416e7aaf4e9bd` (the second provider's), signature slot 11843849, 485/512 signers |
| its execution block | 12383153, hash `0x0d4c49c027182dfd1e12e7fa830e1e8ab82711c233b39f26de121a8137e3a8d0` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a7289976725f` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 13 log 0: token `0x6b450d0772914e74d933264a5e5c9059071cf08d`, from `0x3d8136671a695c609bcff404305ba25abf89c47f` to `0x15014bb6042ec986762f9d7edd56e3e13add830a`, amount 26779813 |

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

