# ci-zone-v040: sequencer.yml's job `sequencer-zone-v040`, its commands run on a build box: every step passed

**Run:** 28 November 2026, 10:24–11:20 UTC, on a Modal build box (its processes saw 2 CPUs; the bundle's cargo ran
with `ZONE_BUNDLE_JOBS=4`, as the job sets it), not on GitHub Actions (nothing was pushed).
The tree was `lez-040r-zone` at `be0ca9ee` (`996510e5` with the attestor's v0.4.0 build added, which this job does not
use). Nothing was sent to any public network: the sequencers and the node ran on 127.0.0.1.

The job's `run:` steps, each with the step's own timeout (`timeout-minutes`) and environment as
`.github/workflows/sequencer.yml` has them; a failed step would have skipped the rest, as on GitHub. One order differs:
the job runs the RISC Zero toolchains before the fetch; here the fetch ran first (neither reads what the other writes):

| Step (sequencer.yml) | Command | Exit | Time |
|---|---|---|---|
| Fetch the upstream sources | `scripts/fetch-upstream.sh` | 0 | 3 s |
| RISC Zero toolchains (rzup) | `scripts/ci/install-risc0.sh` | 0 | 36 s |
| Build LEZ v0.4.0's sequencer, wallet and node, and r0vm 3.1.0 (150 min) | `ZONE_BUNDLE_JOBS=4 checkpoint/attestor/zone-bundle.sh v0.4.0 ../tmp/zone-v040` | 0 | 2,538 s |
| The standalone sequencer, LEZ's sealed wallet, a public and a private transfer with receipts (75 min) | `cd checkpoint && TMPDIR="$RUNNER_TEMP" attestor/zone-v040.sh standalone ../../tmp/zone-v040/bundle.tar.zst ../e2e/runs/ci-zone-v040/standalone 60` | 0 | 188 s |
| Four sequencers on a node 0.4.0-rc.2, their committee's parameter vote and an unstake under L1 finality (75 min) | `cd checkpoint && TMPDIR="$RUNNER_TEMP" attestor/zone-v040.sh vote ../../tmp/zone-v040/bundle.tar.zst ../e2e/runs/ci-zone-v040/vote` | 0 | 590 s |
| Check (the facts each run recorded) (5 min) | `python3 -I checkpoint/attestor/check_zone_v040.py e2e/runs/ci-zone-v040` | 0 | 0 s |

`RUNNER_TEMP` was a scratch directory beside the repository. Not run here, because the box already has what they
install: the checkout, the disk clean-up, the apt packages, the Rust toolchains (1.93.0, 1.98.1) and the RISC Zero
cache restore (`install-risc0.sh` checked and completed it). `GITHUB_TOKEN` was not set: LEZ's node resolver read
GitHub's releases unauthenticated (one run, within the hourly limit). The bundle took 42 min here with
`ZONE_BUNDLE_JOBS=4` (the step allows 150), and the private transfer's proof 133 s (on GitHub's runner class a private
LEZ proof took 2,927 s, `scripts/ci/sequencer-attest.sh`'s header, run 45333224944: within the step's 75 min).

**What the steps show** (each figure from the run's own `facts.json`, which `check_zone_v040.py` checks):
- [`standalone/`](standalone/): LEZ v0.4.0 `a255b42c` built from its own tree (sha256 of each binary in `facts.json`);
  the standalone sequencer from height 2 to 12; LEZ's sealed wallet (`wallet_storage_sealed`) imports the published
  test account by `--secret`; a public transfer in block 3 with its receipt (`success`, fee 4,968); a private transfer
  proven for real (r0vm 3.1.0, 133 s) and verified by the sequencer, with its receipt (`success`, gas 409,764 + 235,661,
  fee 5,163,400); `checkHealth` true.
- [`vote/`](vote/): four sequencers on a Logos Blockchain 0.4.0-rc.2 node (V2 deployment settings, `finality_depth`
  35), staked by a wallet that holds their keys; votes 1 and 2 change nothing (1 and 2 of the 3 keys needed), vote 3
  sets `posting_timeframe` 60 → 90 and the node's channel takes it (`bedrock_took_params`); a key's unstake: removed at
  node height 68, its 149 paid at node height 137, 69 = 2 × 35 − 1 node blocks later (LEZ PR 1026's L1 finality).
- [`ci/`](ci/): each step's exit status and time (`steps.txt`) and output (`*.out`; the bundle's last 80 lines).

Same results as round 1's runs of the same scripts ([`../zone-v040-standalone-1/`](../zone-v040-standalone-1/README.md),
[`../zone-v040-vote-2/`](../zone-v040-vote-2/README.md)), now through the job's own steps and timeouts.
