# sequencer-attest on LEZ v0.4.1: sequencer.yml's job sequencer-attest-v041, its commands run on the build machine: every phase as designed, the private attestation included

**Run:** 1 December 2026, 15:21–15:36 UTC, on the build machine (20 CPUs, `records/environment.md`), not on GitHub
Actions (nothing was pushed). The script was given 12 build jobs and 8 prover threads (`FERRATA_LIVE_JOBS`,
`FERRATA_LIVE_PROOF_THREADS`). The tree was `lez-041` at `2e2cb021`, in a worktree of its own beside LEZ v0.4.1
(`34782113`, unmodified) and LEZ v0.4.0-rc1 for the guests' manifests. `records/environment.md` says the driver was built
"at 2e2cb021… (uncommitted paths: 1)": that path is this directory, which the run writes; no source file was changed.
Nothing was sent to any public network: the sequencer was on 127.0.0.1; the Sepolia data was read from public endpoints
when the run started.

The job's `run:` steps, as `.github/workflows/sequencer.yml` has them, with `FERRATA_CI_LEZ_TAG=v0.4.1`
([`ci/steps.txt`](ci/steps.txt), each step's output in `ci/`). The fetch and rzup steps were not run: the upstream
sources and the RISC Zero toolchains were already in place ([`ci/fetch.out`](ci/fetch.out),
[`ci/risc0.out`](ci/risc0.out)).

| Step | Command | Exit | Time |
|---|---|---|---|
| Sepolia checkpoint (15 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v041 checkpoint` | 0 | 1 s |
| Build (170 min) | `... build` | 0 | 162 s |
| Sepolia finality update and the facts under its block (50 min) | `... data` | 0 | 4 s |
| Run (170 min) | `... run` | 0 | 699 s |
| Check (5 min) | `... check` | 0 | 0 s |
| Job summary (always) | `... summary` | 0 | 0 s |

**The first run, and what it found.** An earlier run of the same steps at `3bcea32d` (14:57–15:19 UTC) ran every phase
to its end with the same outcomes, and its check refused it on one point: `MISSING: the channel id of the chain the driver
followed (records/channel-id.txt, 32 bytes in hex)` ([`ci/first-run/check.out`](ci/first-run/check.out),
[`ci/first-run/steps.txt`](ci/first-run/steps.txt)). The live driver keeps a v0.4.1 run's channel id in its own run
directory, and its `export` did not copy it into the records it writes, which are also where its `verify` reads it.
`2e2cb021` makes `export` copy it on `lez-041`. This record is the second run, from the checkpoint stage on (fresh data,
a new build), at that commit; its check passes as run (`check: every phase as designed`: 68 applied, 21 refused with the
program's exit codes, 2 reverted, 0 dropped).

**The zone (LEZ #1168).** `records/environment.md` names LEZ v0.4.1 at its tag's commit. The driver followed the chain of
channel `0101…01` ([`records/channel-id.txt`](records/channel-id.txt): LEZ's `local.json` channel, as standalone mode
creates it), replaying its genesis in that channel's zone. The private attestation's wallet asked the sequencer for the
zone before signing: `getZoneId` answered
`e9df68926ff348d752519091930da76804c1f5f890b23dda9a8f1da71858e104`
([`records/private/attest/rpc-transcript.jsonl`](records/private/attest/rpc-transcript.jsonl)), and every transaction of
the run was signed for that zone (a transaction signed for another zone is refused on v0.4.1: the harness's `lez041`
suite, `docs/port-v0.4.1/harness-0c87938d/`). The check holds a v0.4.1 record to all three (the tag, the channel id, the
`getZoneId` request).

**The private attestation on v0.4.1** ([`records/run.tsv`](records/run.tsv), phase `fresh-private`): as on v0.4.0, the
private account's genesis credit is pending, so the driver first receives the credit of 20,000,000,000,000 into the
account's note (proven for real and sent in 157.9 s; block 143: gas 409,764 + 236,527, fee 5,170,328). Then comes the
reference consumer's `AttestPrivately` of the Transfer at that account, proven for real by LEZ's wallet (255.9 s with 8
prover threads, [`records/logs/driver.log`](records/logs/driver.log)) and verified by the sequencer (block 231: gas
420,882 + 237,974, fee 5,270,848; a 237,974-byte transaction with a 223,047-byte receipt). The run matches the v0.4.0
record (`../ci-sequencer-attest-v040/`) row by row: the same 91 transactions with the same outcomes and exit codes (the
gas differs only where the Sepolia data does), and the same gas and fees on both private transactions.

`deploy`'s 20 transactions all applied: LEZ v0.4.1's loader took every program the run deploys (LEZ #1165's caps: 8
PT_LOAD segments, 4 MiB).

## The script's summary

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.1's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11698208 (2026-12-01T08:01:36Z, period 1428, Gloas layout), block root `0xc6ddb75d66280d88bf147a3558a2118fd438c728df52692175ba572262bc804f`, the second provider's; Init valid until 2026-12-17T00:52:48Z |
| freshness | checked at 2026-12-01T15:24:06Z: the finalized block 822 s old, the bootstrap 26550 s old (bounds 7200 and 115200 s) |
| period updates | 1428 (finalized slot 11698208; advanced False, adopted True) |
| finality update | finalizes slot 11700352 (2026-12-01T15:10:24Z), root `0x6f54bc409e58cb1f613cad36a69d94f3c23f6242f3039366f0ea64051ae1738e` (the second provider's), signature slot 11700417, 485/512 signers |
| its execution block | 12250979, hash `0x8bec995454b19f57caa2b66d5bf5e02d08cdc1dcd9f3f73999b586a9bb2c2081` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c8a7a8502601` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 15 log 0: token `0x94220c1c340336527c719bcf06067ca7769ac185`, from `0x0000000000000000000000000000000000000000` to `0xae7ee5969fd2c95f8ecbf8b98028f6fa3eb63734`, amount 6000000000000000 |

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

