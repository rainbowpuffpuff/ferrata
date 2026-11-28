# ci-zone-v040-gate: sequencer.yml's job `sequencer-zone-v040` at b343e08d, its commands run on a build box: every step passed

**Run:** 28 November 2026, 17:04–18:05 UTC, on a Modal build box (the bundle's cargo ran with `ZONE_BUNDLE_JOBS=4`, as
the job sets it), not on GitHub Actions (nothing was pushed), from a clean detached worktree of the commit the
integration takes for this job. The tree was `lez-040r-verify` at `b343e08db05ea621befb381c6002c197220f1fcb` (`dcb3c9d1` with R3's round-7 scrub fix,
which `checkpoint/attestor/zone-v040.sh` runs through `scripts/scrub_records.py`). Nothing was sent to any public
network: the sequencers and the node ran on 127.0.0.1.

The job's `run:` steps in the workflow's order, each with the step's own timeout (`timeout-minutes`), working directory
and environment as `.github/workflows/sequencer.yml` has them at that commit; a failed step would have skipped the rest,
as on GitHub ([`ci/steps.txt`](ci/steps.txt), each step's output in `ci/`, the bundle's last 80 lines in
`ci/bundle-tail.out`; the box script [`ci/box-gate-job.sh`](ci/box-gate-job.sh), its paths given as arguments):

| Step (sequencer.yml) | Command | Exit | Time |
|---|---|---|---|
| RISC Zero toolchains (rzup; r0vm 3.1.0 is LEZ v0.4.0's) | `scripts/ci/install-risc0.sh` | 0 | 67 s |
| Fetch the upstream sources | `scripts/fetch-upstream.sh` | 0 | 6 s |
| Build LEZ v0.4.0's sequencer, wallet and node, and r0vm 3.1.0 (150 min) | `ZONE_BUNDLE_JOBS=4 checkpoint/attestor/zone-bundle.sh v0.4.0 ../tmp/zone-v040` | 0 | 2,625 s |
| The standalone sequencer, LEZ's sealed wallet, a public and a private transfer with receipts (75 min) | `cd checkpoint && TMPDIR="$RUNNER_TEMP" attestor/zone-v040.sh standalone ../../tmp/zone-v040/bundle.tar.zst ../e2e/runs/ci-zone-v040/standalone 60` | 0 | 200 s |
| Four sequencers on a node 0.4.0-rc.2, their committee's parameter vote and an unstake under L1 finality (75 min) | `cd checkpoint && TMPDIR="$RUNNER_TEMP" attestor/zone-v040.sh vote ../../tmp/zone-v040/bundle.tar.zst ../e2e/runs/ci-zone-v040/vote` | 0 | 803 s |
| Check (the facts each run recorded) (5 min) | `python3 -I checkpoint/attestor/check_zone_v040.py e2e/runs/ci-zone-v040` | 0 | 0 s |

**What differed from GitHub.** `RUNNER_TEMP` was a scratch directory beside the repository. Not run here, because the
box already has what they install: the checkout, the disk clean-up, the apt packages, the Rust toolchains and the RISC
Zero cache restore (`install-risc0.sh` checked and completed it). `GITHUB_TOKEN` was not set: LEZ's node resolver read
GitHub's releases unauthenticated (one run, within the hourly limit). The job writes its records to
`e2e/runs/ci-zone-v040/`, where the checkout keeps the rehearsal's record (as GitHub's checkout would); this directory
holds the files this run wrote there ([`ci/written.txt`](ci/written.txt)), not the rehearsal's files it left in place
([`ci/stale.txt`](ci/stale.txt)). A first run at this commit ended after about 66 minutes with the build box's call
failing (a Modal `RemoteError`, nothing returned; not a step's result); this is the run after it, on a fresh box.

**What the steps show** (each figure from the run's own `facts.json`, which `check_zone_v040.py` checks):
- [`standalone/`](standalone/): LEZ v0.4.0 `a255b42c` built from its own tree (sha256 of each binary in
  `facts.json`); the standalone sequencer from height 2 to 13; LEZ's sealed wallet
  (`wallet_storage_sealed`) imports the published test account by `--secret`; a public transfer in block
  3 with its receipt (`success`, fee 4,968); a private transfer proven for real (r0vm 3.1.0,
  145 s) and verified by the sequencer, with its receipt (`success`, gas 409,764 + 235,661, fee
  5,163,400); `checkHealth` true.
- [`vote/`](vote/): four sequencers on a Logos Blockchain 0.4.0-rc.2 node (V2 deployment settings, `finality_depth`
  35), staked by a wallet that holds their keys; votes 1 and 2 change nothing (posting timeframe
  60 and 60), vote 3 sets `posting_timeframe` 60 → 90 and the node's
  channel takes it (`bedrock_took_params` true); a key's unstake: removed at node height 128, its
  149 paid at node height 196 (LEZ PR 1026's L1 finality).
- [`ci/`](ci/): each step's exit status and time (`steps.txt`) and output (`*.out`).

**Check it:** `python3 -I checkpoint/attestor/check_zone_v040.py e2e/runs/ci-zone-v040-gate` (each `facts.json`);
`python3 -I scripts/verify.py lez040-ci-gates` reads this record with the job's other runs; files the job reads
changed after b343e08d, so this run does not let the job gate (its run at 61d40bde, `e2e/runs/ci-zone-v040-gate-2/`,
is the one at the integrated tree's inputs).
