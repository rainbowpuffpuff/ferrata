# sequencer-attest on LEZ v0.4.0: sequencer.yml's job sequencer-attest-v040, its commands run on a build box: every phase as designed, the private attestation included

**Run:** 28 November 2026, 10:23–11:26 UTC, on a Modal build box, not on GitHub Actions (nothing was pushed). The box's
processes saw 2 CPUs (`records/environment.md`: gVisor), so the script took its floor of 4 build jobs and 4 prover
threads, as on GitHub's 4-core runner. The tree was `lez-040r-zone` at `be0ca9ee` (`996510e5`, which has the live driver
of `lez-040-core` `ab7d51c4`: a private account's pending credit is received before its private transactions, and the
wait for its inclusion counts from its submission). `records/environment.md` says the driver was built "at HEAD
(uncommitted paths: 37)": those paths were round 1's record of this directory, deleted before the run so that the run
writes its own; no source file was changed. Nothing was sent to any public network: the sequencer was on 127.0.0.1; the Sepolia data was read
from public endpoints when the run started.

The job's `run:` steps, each with its timeout, as `.github/workflows/sequencer.yml` has them, with
`FERRATA_CI_LEZ_TAG=v0.4.0` ([`ci/steps.txt`](ci/steps.txt), each step's output in `ci/`). One order differs: the job runs
the RISC Zero toolchains before the fetch; here the fetch ran first (neither reads what the other writes):

| Step | Command | Exit | Time |
|---|---|---|---|
| Fetch the upstream sources | `scripts/fetch-upstream.sh` | 0 | 4 s |
| RISC Zero toolchains (rzup) | `scripts/ci/install-risc0.sh` | 0 | 38 s |
| Sepolia checkpoint (15 min) | `scripts/ci/sequencer-attest.sh e2e/runs/ci-sequencer-attest-v040 checkpoint` | 0 | 1 s |
| Build (170 min) | `... build` | 0 | 1,637 s |
| Sepolia finality update and the facts under its block (50 min) | `... data` | 0 | 2 s |
| Run (170 min; 150 when it ran) | `... run` | 0 | 2,097 s |
| Check (5 min) | `... check` | **1**, then 0 | 0 s |
| Job summary (always) | `... summary` | 0 | 0 s |

**The check's one miss, and its fix.** Every phase ran to its end, and every transaction's outcome was as designed but
one count: on v0.4.0 `fresh-private` applies two transactions, not one. A private account's genesis credit is pending
there, so before `AttestPrivately` the driver receives it into the account's note with a transaction of its own, proven
for real (block 314, 668.5 s). The check still counted rc3's one (`MISSING: phase fresh-private, applied: 1 designed,
got 2`, [`ci/check.out`](ci/check.out)). `scripts/ci/sequencer-attest.sh` now counts two on v0.4.0, and requires the
credit's row by name. The fixed check, run on this record with the clock at the run's end (`FERRATA_CI_NOW` =
2026-11-28T11:26:03Z, the time [`ci/steps.txt`](ci/steps.txt) gives the run step's end; `FERRATA_CI_LEZ_TAG=v0.4.0`), passes: `check: every phase as designed`, 68 applied, 21 refused with
the program's exit codes, 2 reverted, 0 dropped. `scripts/ci/test-sequencer-records.sh` runs it on this record and on
copies without the credit's row or with `AttestPrivately` refused (both fail). The summary below was written again
after that check.

**The private attestation on v0.4.0** ([`records/run.tsv`](records/run.tsv), phase `fresh-private`): the pending credit
of 20,000,000,000,000 received into the private account's note (block 314: gas 409,764 + 236,527, fee 5,170,328),
then the reference consumer's `AttestPrivately` of the Transfer at that account, proven for real by LEZ's wallet (1,070 s
here) and verified by the sequencer (block 682: gas 420,882 + 237,974, fee 5,270,848; a 237,974-byte transaction with a
223,047-byte receipt). Round 1's rehearsal stopped before it: the credit's inclusion window had passed while it was
proven ([`../zone-bridge-v040/`](../zone-bridge-v040/README.md) shows the same step on a zone of four).

**On GitHub's 4-core runner** one such proof took 2,927 s (rc3's run 45333224944). `fresh-private` now proves twice on
v0.4.0, so its phase cap is 8,400 s there (5,400 s on the release candidates; `FERRATA_LIVE_PHASE_SECONDS`), and the run
step's limit is 170 minutes (150 when this ran). Here, with the same 4 prover threads, the two proofs took 668.5 s and
1,070 s; rc3's one took 1,222 s with 4 threads here and 2,927 s on GitHub. That estimate, not a GitHub run, is what this record says about the runner.

## The script's summary

RFP-021 Supportability #2 (job `sequencer-attest` of `.github/workflows/sequencer.yml`, script
`scripts/ci/sequencer-attest.sh`): LEZ v0.4.0's `sequencer_service` built with its `standalone` feature (its mock
Bedrock actor; no Logos Blockchain node), blocks every 3 s, `RISC0_DEV_MODE` unset; the Ethereum side is
Sepolia, read from public endpoints when the run started.

| | |
|---|---|
| checkpoint | Sepolia slot 11673600 (2026-11-27T22:00:00Z, period 1425, Gloas layout), block root `0x065d112a62a2b7d5249762cdbce437c2155425a8dc232c9b9b7c289af1ac5bb1`, the second provider's; Init valid until 2026-12-13T14:51:12Z |
| freshness | checked at 2026-11-28T10:51:06Z: the finalized block 954 s old, the bootstrap 46266 s old (bounds 7200 and 115200 s) |
| period updates | 1425 (finalized slot 11673600; advanced False, adopted True) |
| finality update | finalizes slot 11677376 (2026-11-28T10:35:12Z), root `0xdf2510f146fbfabc0093f251f1bd00ae2fa62a23594c20d8288295620ef5d5ca` (the second provider's), signature slot 11677441, 474/512 signers |
| its execution block | 12229516, hash `0x2dee5b87ced563e5576fe653d9f5bd8b7822ec1b01a39a6a8c83ed0893583fe7` |
| storage fact | `0x1c7d4b196cb0c7b01d743fbc6116a902379c7238` slot `0x000000000000000000000000000000000000000000000000000000000000000b` = `0x0000000000000000000000000000000000000000000000009512c99e8714e71f` (Sepolia USDC `totalSupply_`, equal to `totalSupply()` at the block) |
| log fact | ERC-20 Transfer, tx 7 log 0: token `0x77f32fbac87bf25b70b412f5fa8e20ede34ef1cb`, from `0xb83540da4d49cecc55a3fef0f0e2c3354041dbaa` to `0x1427ff8c905fd62d8d6fc9b5bb040c5207303fa7`, amount 1763345500076827852641089 |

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

