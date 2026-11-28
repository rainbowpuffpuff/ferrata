# ci-sequencer-attest-v040-gate-2: sequencer.yml's job `sequencer-attest-v040` at the integrated tree, its commands run on a build box: every step passed

**Run:** 28 November 2026, 19:56–21:15 UTC, on a Modal build box (its processes saw 2 CPUs: `records/environment.md`,
gVisor; the script took its floor of 4 build jobs and 4 prover threads, as on GitHub's 4-core runner), not on GitHub
Actions (nothing was pushed), from a clean detached worktree of the commit the integration takes for the v0.4.0 CI jobs.
The tree was `lez-040r-verify` at `61d40bdeb9956965cb9282c5065b4c4a45858d8b` (R4's frozen tip for the runs of record: every piece's final tip). Nothing was sent to any public network: the sequencer was on 127.0.0.1; the
Sepolia data was read from public endpoints when the run started.

The job's `run:` steps in the workflow's order, each with its timeout, as `.github/workflows/sequencer.yml` has them at
that commit, with the job's `FERRATA_CI_LEZ_TAG=v0.4.0`; a failed step would have skipped the later ones, the summary
step runs always ([`ci/steps.txt`](ci/steps.txt), each step's output in `ci/`, the build's last 80 lines in
`ci/build-tail.out`; the box script [`ci/box-gate-job.sh`](ci/box-gate-job.sh), its paths given as arguments):

| Step (sequencer.yml) | Command | Exit | Time |
|---|---|---|---|
| RISC Zero toolchains (rzup) | `scripts/ci/install-risc0.sh` | 0 | 47 s |
| Fetch the upstream sources | `scripts/fetch-upstream.sh` | 0 | 4 s |
| Sepolia checkpoint (15 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 checkpoint` | 0 | 1 s |
| Build (170 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 build` | 0 | 1,972 s |
| Sepolia finality update and the facts under its block (50 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 data` | 0 | 32 s |
| Run (170 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 run` | 0 | 2,684 s |
| Check (5 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 check` | 0 | 1 s |
| Job summary (always, 5 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 summary` | 0 | 0 s |

**What differed from GitHub.** Not run here, because the box already has what they install: the checkout, the disk
clean-up, the apt packages, the Rust toolchain and the RISC Zero cache restore (`install-risc0.sh` checked and completed
it). `GITHUB_TOKEN` was not set (rzup read GitHub unauthenticated, within the hourly limit). The job writes its records to
`e2e/runs/ci-sequencer-attest-v040/`, where the checkout keeps the rehearsal's record (as GitHub's checkout would; the
stages replace what they produce: `fresh/checkpoint`, `fresh/attest`, `fresh/check.json`, `records/`); this directory holds
the 41 files this run wrote there ([`ci/written.txt`](ci/written.txt)), not the 14 of the rehearsal it left in
place ([`ci/stale.txt`](ci/stale.txt)); `records/environment.md`'s "uncommitted paths: 37" counts those rewritten
record files, not sources. The stages append to their logs, so `build.log` and `sequencer-attest.log` begin with the
rehearsal's whole logs (as a GitHub run's would) and continue with this run's. The 4 `.ssz` files the run
fetched are in [`beacon-data.tar`](beacon-data.tar) at their paths ([`ci/beacon-data.txt`](ci/beacon-data.txt)), so the
tree gains no `.ssz` file (crates/ferrata-spectests' Helios oracle replays or lists every one); `fresh/*/SHA256SUMS` hold
for them once unpacked (`tar -xf beacon-data.tar`).

**The private attestation on v0.4.0** ([`records/run.tsv`](records/run.tsv), phase `fresh-private`): the pending credit
received into the private account's note (block 407: gas 409,764 + 236,527,
fee 5,170,328), then the reference consumer's `AttestPrivately` of the Transfer at that account, proven for real by
LEZ's wallet (execute_and_prove and submission 1304.8 s) and verified by the sequencer (block 868: gas 420,882 +
237,974, fee 5,270,848). The check step counted v0.4.0's two `fresh-private` transactions and
passed.

**Check it:** on a copy (the stage appends to the log of the directory it checks): `cp -r e2e/runs/ci-sequencer-attest-v040-gate-2 .scratch/g
&& FERRATA_CI_NOW=$(date -d 2026-11-28T21:15:20Z +%s) FERRATA_CI_LEZ_TAG=v0.4.0 bash
scripts/ci/sequencer-attest.sh .scratch/g check` (the clock at the run step's end, `ci/steps.txt`); verify.py's
`lez040-ci-gates` reads this record as the job's gating run.

## The script's summary

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11673600 (2026-11-27T22:00:00Z, period 1425, Gloas layout), block root `0x065d112a62a2b7d5249762cdbce437c2155425a8dc232c9b9b7c289af1ac5bb1`, the second provider's; Init valid until 2026-12-13T14:51:12Z |
| freshness | checked at 2026-11-28T20:30:36Z: the finalized block 1164 s old, the bootstrap 81036 s old (bounds 7200 and 115200 s) |
| period updates | 1425 (finalized slot 11673600; advanced False, adopted True) |
| finality update | finalizes slot 11680256 (2026-11-28T20:11:12Z), root `0xbaf5e4b2a570ab3e2a61a34bd4c4bd38d4258e832eb6c56fbfc972fb42c0073c` (the second provider's), signature slot 11680321, 474/512 signers |
| its execution block | 12232196, hash `0xff02d989e5fcf541743293a973d272bc9ad7ab044e989df3fbfbb54778f24c1f` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c90fb9633f1a` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 32 log 0: token `0x07ea2ff889e6228cded329a09f66e370f12c705e`, from `0x0000000000000000000000000000000000000000` to `0x108543d1fd24d2000dc35c71fa9b63b9646b23c3`, amount 306080040167852 |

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
