# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11862016 (2026-12-24T02:03:12Z, period 1448, Gloas layout), block root `0x23978475fc67e5d89d479366fc350dbd4bbb268ba268b35bf3d5a41bd19803d5`, the second provider's; Init valid until 2027-01-08T18:54:24Z |
| freshness | checked at 2026-12-24T05:43:06Z: the finalized block 906 s old, the bootstrap 13194 s old (bounds 7200 and 115200 s) |
| period updates | 1448 (finalized slot 11862016; advanced False, adopted True) |
| finality update | finalizes slot 11863040 (2026-12-24T05:28:00Z), root `0xb07d9483b4cb6019ec7950d37ed33ac695939a0d04af97d67a5cd4f822400d36` (the second provider's), signature slot 11863113, 480/512 signers |
| its execution block | 12400995, hash `0x393eeef43dd7b0a3433dcb7caeb1fdbaf86fba1d6c55007eda65b4b2bd8c1b2f` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a9791c4bdb10` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 0 log 0: token `0x4eef93356089c7997528b764cbd937416c259d61`, from `0x7b391fd5d961650a526c4403f1076b98e63446e4` to `0x11935f80d8986cc9deeeb97fa0d4c398a2504c81`, amount 2000000 |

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

