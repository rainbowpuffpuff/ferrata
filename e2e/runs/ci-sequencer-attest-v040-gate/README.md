# ci-sequencer-attest-v040-gate: sequencer.yml's job `sequencer-attest-v040` at dcb3c9d1, its commands run on a build box: every step passed

**Run:** 28 November 2026, 15:40–16:56 UTC, on a Modal build box (its processes saw 2 CPUs: `records/environment.md`,
gVisor; the script took its floor of 4 build jobs and 4 prover threads, as on GitHub's 4-core runner), not on GitHub
Actions (nothing was pushed), from a clean detached worktree of the commit the integration then meant to take for the v0.4.0 CI jobs.
The tree was `lez-040r-core` at `dcb3c9d15458031a9ea6ba2d76e58ba78e2ef8b2` (`lez-040r-verify` dcb3c9d1 with every
piece's final tip; ci.yml's v0.4.0 jobs ran at the same commit, `docs/port-v0.4.0/ci-box-dcb3c9d1/` on lez-040r-core
and lez-040r-verify). Nothing was sent
to any public network: the sequencer was on 127.0.0.1; the Sepolia data was read from public endpoints when the run
started.

The job's `run:` steps in the workflow's order, each with its timeout, as `.github/workflows/sequencer.yml` has them at
that commit, with the job's `FERRATA_CI_LEZ_TAG=v0.4.0`; a failed step would have skipped the later ones, the summary
step runs always ([`ci/steps.txt`](ci/steps.txt), each step's output in `ci/`, the build's last 80 lines in
`ci/build-tail.out`; the box script [`ci/box-gate-job.sh`](ci/box-gate-job.sh), its paths given as arguments):

| Step (sequencer.yml) | Command | Exit | Time |
|---|---|---|---|
| RISC Zero toolchains (rzup) | `scripts/ci/install-risc0.sh` | 0 | 43 s |
| Fetch the upstream sources | `scripts/fetch-upstream.sh` | 0 | 5 s |
| Sepolia checkpoint (15 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 checkpoint` | 0 | 2 s |
| Build (170 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 build` | 0 | 1,910 s |
| Sepolia finality update and the facts under its block (50 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 data` | 0 | 4 s |
| Run (170 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 run` | 0 | 2,573 s |
| Check (5 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 check` | 0 | 1 s |
| Job summary (always, 5 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 summary` | 0 | 0 s |

**What differed from GitHub.** Not run here, because the box already has what they install: the checkout, the disk
clean-up, the apt packages, the Rust toolchain and the RISC Zero cache restore (`install-risc0.sh` checked and completed
it). `GITHUB_TOKEN` was not set (rzup read GitHub unauthenticated, within the hourly limit). The job writes its records to
`e2e/runs/ci-sequencer-attest-v040/`, where the checkout keeps the rehearsal's record (as GitHub's checkout would; the
stages replace what they produce: `fresh/checkpoint`, `fresh/attest`, `fresh/check.json`, `records/`); this directory holds
the 41 files this run wrote there ([`ci/written.txt`](ci/written.txt)), not the 14 of the rehearsal it left in place
([`ci/stale.txt`](ci/stale.txt): its `ci/` and its earlier fetch's data); `records/environment.md`'s "uncommitted paths:
37" counts those rewritten record files, not sources. The stages append to their logs, so `build.log` and
`sequencer-attest.log` begin with the rehearsal's whole logs (their first 2,225 and 235 lines, as a GitHub run's
would) and continue with this run's. The four `.ssz` files the run fetched (bootstrap, period update and
the two finality updates) are in [`beacon-data.tar`](beacon-data.tar) at their paths ([`ci/beacon-data.txt`](ci/beacon-data.txt)),
so the tree gains no `.ssz` file (crates/ferrata-spectests' Helios oracle replays or lists every one); `fresh/*/SHA256SUMS`
hold for them once unpacked (`tar -xf beacon-data.tar`).

**The private attestation on v0.4.0** ([`records/run.tsv`](records/run.tsv), phase `fresh-private`): the pending credit
of 20,000,000,000,000 received into the private account's note (block 373: gas 409,764 + 236,527, fee 5,170,328), then the
reference consumer's `AttestPrivately` of the Transfer at that account, proven for real by LEZ's wallet (execute, prove
and submit 1,297.6 s) and verified by the sequencer (block 826: gas 420,882 + 237,974, fee 5,270,848; a 237,974-byte
transaction with a 223,047-byte receipt). The check step counted v0.4.0's two `fresh-private` transactions and passed.

**Check it:** on a copy (the stage appends to the log of the directory it checks): `cp -r
e2e/runs/ci-sequencer-attest-v040-gate .scratch/g && FERRATA_CI_NOW=$(date -d 2026-11-28T16:56:05Z +%s)
FERRATA_CI_LEZ_TAG=v0.4.0 bash scripts/ci/sequencer-attest.sh .scratch/g check` (the clock at the run step's end,
`ci/steps.txt`); verify.py's `lez040-ci-gates` reads this record with the job's other runs; files the job reads changed after
dcb3c9d1, so this run does not let the job gate (its run at 61d40bde, `e2e/runs/ci-sequencer-attest-v040-gate-2/`, is
the one at the integrated tree's inputs).

## The script's summary

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11673600 (2026-11-27T22:00:00Z, period 1425, Gloas layout), block root `0x065d112a62a2b7d5249762cdbce437c2155425a8dc232c9b9b7c289af1ac5bb1`, the second provider's; Init valid until 2026-12-13T14:51:12Z |
| freshness | checked at 2026-11-28T16:13:11Z: the finalized block 1079 s old, the bootstrap 65591 s old (bounds 7200 and 115200 s) |
| period updates | 1425 (finalized slot 11673600; advanced False, adopted True) |
| finality update | finalizes slot 11678976 (2026-11-28T15:55:12Z), root `0xbcbee057d99c22b3d2774b41d5880268ba4f58fedbfc5bfcfafd251e816506c9` (the second provider's), signature slot 11679041, 474/512 signers |
| its execution block | 12230992, hash `0xe7880007391eddf9bdff8f7200a4a2bdcdb30fdb28a907803f4b5cbf5c50c385` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c90ff7a73fcd` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 0 log 1: token `0xb588c1bd8a6cd3f114a52a0ad916778b419ecf48`, from `0x780251633a40b2ac484ad6acc11b9ab8a35bdc5f` to `0xf68a0e1e7fdc47fe3e9dddcf4c52d0c3a31c55d8`, amount 37363645 |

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
