# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11837440 (2026-12-20T16:08:00Z, period 1445, Gloas layout), block root `0x3cb04f02fea95b78d639290adef4cac0e648447d436b0b030286aff6714d864a`, the second provider's; Init valid until 2027-01-05T08:59:12Z |
| freshness | checked at 2026-12-21T04:54:05Z: the finalized block 1037 s old, the bootstrap 45965 s old (bounds 7200 and 115200 s) |
| period updates | 1445 (finalized slot 11837440; advanced False, adopted True) |
| finality update | finalizes slot 11841184 (2026-12-21T04:36:48Z), root `0xc69c7a7605e416025fb764dd01bb4ab20ef27eabe4d456ee4fba5a0996668c88` (the second provider's), signature slot 11841249, 485/512 signers |
| its execution block | 12380747, hash `0x31b6f91d5e859d53f1f98d4bfcaaa811ad0c1f3b8ebc0d7865d4965f4500307b` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a850052fc970` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 3 log 3: token `0xecd2d0a3745d7a3fd2d34d9793ea87bee37f941f`, from `0x11935f80d8986cc9deeeb97fa0d4c398a2504c81` to `0x0000000000000000000000000000000000000000`, amount 86098666345545955384292 |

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

