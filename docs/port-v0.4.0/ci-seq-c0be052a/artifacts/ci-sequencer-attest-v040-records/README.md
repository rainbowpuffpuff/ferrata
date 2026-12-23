# CI: attestation against a LEZ sequencer in standalone mode, on fresh Sepolia data

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11853824 (2026-12-22T22:44:48Z, period 1447, Gloas layout), block root `0xa4f1dfef312aaa7575eff16ba5995b1811618c6075f6680cf7c7d00a274f5b0f`, the second provider's; Init valid until 2027-01-07T15:36:00Z |
| freshness | checked at 2026-12-23T02:41:22Z: the finalized block 1150 s old, the bootstrap 14194 s old (bounds 7200 and 115200 s) |
| period updates | 1447 (finalized slot 11854400; advanced True, adopted True) |
| finality update | finalizes slot 11854911 (2026-12-23T02:22:12Z), root `0x3177feac7d7f2535dea61f5992b63f8eb70630008943457096693997176785d9` (the second provider's), signature slot 11854992, 474/512 signers |
| its execution block | 12393467, hash `0xf5f0fe9edb59acf2e3e89e43c7d1a23e0e45c3ea277c759e69fcb5f8f49c8d3d` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512a6af03e7d3f8` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 7 log 0: token `0x93083f60f1877a6ba974d5ed88bb74943deb8390`, from `0xc7072ba9db20c19f2b5ee3320db0c62f06c0f1fd` to `0x0000000000000000000000000000000000000000`, amount 10000000000000000000 |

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

