# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11853824 (2026-12-22T22:44:48Z, period 1447, Gloas layout), block root `0xa4f1dfef312aaa7575eff16ba5995b1811618c6075f6680cf7c7d00a274f5b0f`, the second provider's; Init valid until 2027-01-07T15:36:00Z |
| freshness | checked at 2026-12-24T01:01:10Z: the finalized block 886 s old, the bootstrap 94582 s old (bounds 7200 and 115200 s) |
| period updates | 1447 (finalized slot 11854400; advanced True, adopted True) |
| finality update | finalizes slot 11861632 (2026-12-24T00:46:24Z), root `0x2556754bfaf731b22e736e4cf460aa1d0394a2d9729f032ab680a7e53746201f` (the second provider's), signature slot 11861700, 478/512 signers |
| its execution block | 12399662, hash `0x0ace6272e34327a279bac3f1fd08e53cfd2625cce07d4fe81912f5f58719214e` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a6184689ea57` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 8 log 0: token `0x4eef93356089c7997528b764cbd937416c259d61`, from `0x78bc0f723a25dfc9d35918597784483e7bd56b41` to `0x11935f80d8986cc9deeeb97fa0d4c398a2504c81`, amount 1540000 |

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

