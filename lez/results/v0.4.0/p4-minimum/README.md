# Proving on LEZ v0.4.0 at the declared minimum: 8 CPUs, 16 GiB, real proofs

RFP-021 P.4 and RFP-022 P.4 ask for the proofs a user's device makes to be measured on the declared minimum hardware.
The release candidates' measurement is [`../../p4-minimum/README.md`](../../p4-minimum/README.md) (RISC Zero 3.0.5,
the release candidates' circuit). LEZ v0.4.0 changes what a device proves: its programs are RISC Zero 3.1.0 builds
(LEZ #1124) and its privacy circuit proves a private transaction's fee more cheaply (LEZ #1146). Here the same three
proofs ran for real (`RISC0_DEV_MODE=0`) on LEZ v0.4.0, in the shape the binaries prove by default (padded as LEZ's
wallet pads every private transaction), in cloud containers held to the minimum: 8 CPUs and a hard 16 GiB limit
(request = limit), `r0vm` 3.1.0 as the prover, and once more each at 16 CPUs (what an 8-core x86 laptop's 16 threads
give, the release candidates' second pass). Measured on 28 November 2026; every figure below is in the logs under
[`runs/`](runs/) (the harness executor's counts, compared in the transitions' bullet below, are in
[`pins/dev-mode-v040.log`](pins/dev-mode-v040.log)), and [`summarize.py`](summarize.py) recomputes the tables from them
(`python3 -I lez/results/v0.4.0/p4-minimum/summarize.py --check`; `python3 -I scripts/verify.py lez040-run-device`
re-reads the runs (each container's stage, prover and limits; exits, settlements, tamper refusals; memory against the
raw logs), the build box's stage, summary.json (also recomputed apart from summarize.py) and the tables, and holds
`lez/harness/tests/device_workload.rs`'s v0.4.0 pins and its runs in [`pins/`](pins/) to them; the prose's figures are
the summary's, not compared word by word).

## Result

| proof (padded, LEZ v0.4.0) | 8 CPUs: `execute_and_prove` (s), each run | median | release candidates' median (s) | user cycles proven (segments) | LEZ's circuit: user cycles | its segments (cycles with padding) | peak GiB, r0vm RSS / container | receipt (B) | transaction (B) | settled, receipt verified |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| private attestation | 885.8 / 888.8 / 885.2 | 885.8 | 1236.8 (0.72×) | 2,204,274–2,205,331 (5) | 1,815,728–1,816,785 | 3 (2,228,224) | 9.20 / 9.25 | 223,047 | 238,086 | 3 of 3 |
| private claim | 866.4 / 890.4 | 878.4 | 1146.0 (0.77×) | 1,966,361–1,967,604 (5) | 1,809,006–1,810,249 | 3 (2,228,224) | 9.20 / 9.25 | 223,047 | 238,448 | 2 of 2 |
| private burn | 700.6 / 707.9 | 704.2 | 988.9 (0.71×) | 1,763,210–1,763,667 (3) | 1,733,606–1,734,063 | 2 (2,097,152) | 9.20 / 9.25 | 223,047 | 237,889 | 2 of 2 |

| proof (padded, LEZ v0.4.0) | 16 CPUs: `execute_and_prove` (s), each run | median | release candidates' median (s) | LEZ's circuit: user cycles | peak GiB, r0vm RSS / container | receipt (B) | transaction (B) | settled, receipt verified |
|---|---|---:|---:|---:|---:|---:|---:|---|
| private attestation | 465.8 | 465.8 | 633.3 (0.74×) | 1,816,265 | 9.21 / 9.25 | 223,047 | 238,086 | 1 of 1 |
| private claim | 365.6 | 365.6 | 600.7 (0.61×) | 1,808,993 | 9.21 / 9.24 | 223,047 | 238,448 | 1 of 1 |
| private burn | 295.0 | 295.0 | 525.9 (0.56×) | 1,732,886 | 9.21 / 9.24 | 223,047 | 237,889 | 1 of 1 |

| container (job, run) | CPUs | CPU, cloud region | r0vm | `execute_and_prove` (s) | tamper: settle exit |
|---|---:|---|---|---|---|
| `runs/cpu16/attest-pad` run 1 | 16 | AMD Zen 3, AZURE us-west | risc0-r0vm 3.1.0 | private attestation 465.8 | [101] |
| `runs/cpu8-a/attest-pad` run 1 | 8 | AMD Zen 3, AZURE us-east | risc0-r0vm 3.1.0 | private attestation 885.8 | [101] |
| `runs/cpu8-b/attest-pad` run 1 | 8 | AMD Zen 3, AZURE us-west | risc0-r0vm 3.1.0 | private attestation 888.8 | [101] |
| `runs/cpu8-b/attest-pad` run 2 | 8 | AMD Zen 3, AZURE us-west | risc0-r0vm 3.1.0 | private attestation 885.2 | – |
| `runs/cpu16/bridge-pad` run 1 | 16 | AMD Zen 3, GCP eu-west | risc0-r0vm 3.1.0 | private claim 365.6; private burn 295.0 | [101, 101] |
| `runs/cpu8-a/bridge-pad` run 1 | 8 | AMD Zen 3, AZURE us-east | risc0-r0vm 3.1.0 | private claim 866.4; private burn 700.6 | [101, 101] |
| `runs/cpu8-a/bridge-pad` run 2 | 8 | AMD Zen 3, AZURE us-east | risc0-r0vm 3.1.0 | private claim 890.4; private burn 707.9 | – |

`execute_and_prove` is the binary's own timer around LEZ's `execute_and_prove`, the proving alone. The release
candidates' medians are their padded pass at the same CPU count
([`../../p4-minimum/summary-pad.json`](../../p4-minimum/summary-pad.json)). `device_workload`'s pins are the 8-CPU
runs' (the declared minimum); the 16-CPU runs proved the same transitions, segments and padded cycles.
User cycles are the proven sessions' (r0vm's log of each session it proves: the programs' transitions, then LEZ's
circuit over them). Peak memory: `r0vm`'s resident set (GNU time) and the container's (its cgroup, sampled every 0.5 s).

- **Every receipt verified.** After each run the same binary settled its transaction(s) through LEZ v0.4.0's private
  settlement with the receipt verified ("SETTLED FROM ... (receipt verified)", exit 0, `settle.log`). In run 1 of each
  container one flipped bit in the middle of each transaction made settlement refuse it ("Invalid privacy preserving
  execution circuit proof", exit 101, `tampered-*.log`).
- **The receipts are `PROOF_BYTES`.** Every receipt (a succinct `InnerReceipt`, borsh) is 223,047 bytes, exactly
  `fee_core::market::PROOF_BYTES`, what LEZ v0.4.0 charges a proof at and the most it accepts (LEZ #1044); the
  transactions are 238,086 (attestation), 238,448 (claim) and 237,889 bytes (burn), the sizes
  `device_workload`'s v0.4.0 pins state (`lez/results/v0.4.0/costs/README.md`).
- **16 GiB is enough.** `r0vm` peaked at 9.20 GiB resident and the container at 9.25 GiB in every 8-CPU run (9.21 / 9.24-9.25 at 16 CPUs), as on the
  release candidates (9.23-9.25 / 9.23): the peak is set by segments of 2^20 cycles, r0vm's default segment limit, not
  by the circuit's length.
- **LEZ's circuit is cheaper on v0.4.0.** It proves about 1.1M fewer user cycles than the release candidates' padded
  circuit for each proof (one segment fewer for the attestation and the claim, two for the burn), so each proof takes
  0.71-0.77 times the release candidates' median on the same 8 CPUs. Between runs of one transaction it varies by up to
  1,243 cycles (claim), 1,057 (attestation) and 457 (burn), as the release candidates' padded circuit did (up to 1,227 to
  1,640, `../../p4-minimum/summary-pad.json`); the programs' transitions do not vary between runs.
- **At 16 CPUs** the attestation took 465.8 s, the claim 365.6 s and the burn 295.0 s (one run each; the release
  candidates' 633.3, 600.7 and 525.9 s), with the same 9.21 GiB peak: 0.53 / 0.42 / 0.42 of the 8-CPU medians.
- **The programs' transitions.** The second transition of each proof (the attestation's record reply, the claim's
  second) is the one `device_workload` executes, to the cycle. The first (root) transition of each proof ran 2,633
  (attestation), 2,896 (claim) and 2,913 cycles (burn) more in the proof than in the harness's executor, in the same
  single segment of 131,072 padded cycles: LEZ v0.4.0's circuit writes the root delivery's input itself (its `grants`
  among it, LEZ #1144), which the harness's executor does not reproduce byte for byte. On the release candidates the
  two agreed. `device_workload` asserts the proven segments and padded sizes and the executor's own count, and prints
  both.

## How it ran

1. **The build box** ([`box/`](box/)): this tree at `aa099d8a` (the stage's manifests say so; its three uncommitted
   files were the privacy suite's vault half, committed in `f2c5a7e3`, none under `lez/`), copied and selected on LEZ
   v0.4.0 (`lez/scripts/lez-select.sh v0.4.0`), `cargo build -p harness --locked --bin prove_attest --bin prove_bridge`
   (debug, as the release candidates' runs), their image ids (`ids.log`: the consumer `41a36bde…`, `ferrata_lez`
   `95a93abf…`, the bridge `7e39359d…`, the v0.4.0 rows of `lez/results/v0.4.0/ids-v0.4.0.tsv`), their dev-mode dry runs
   (`dry.log`), `costs_attestation` and `device_workload` on v0.4.0 in dev mode (`costs.log`: 9 and 3 passed), and the
   stage (`stage.log`: `lez/scripts/stage-prove-attest.sh`, `stage-prove-bridge.sh`, and r0vm 3.1.0, sha256
   `990c7e55…`). Lines 4 and 5 of `steps.txt` (`build exit 101`, `STOP at build`) are an earlier start of the same job,
   still building when this start's `copy` step replaced its sources; every other line is the run that staged.
2. **The containers**: the stage in a Modal Volume, then [`../../p4-minimum/minimum.py`](../../p4-minimum/minimum.py)
   unchanged, `P4_CPU=8 P4_MEM_MIB=16384 modal run minimum.py::main --job attest-pad --runs 2` and `--job bridge-pad
   --runs 2` (each run: GNU time around the binary with `RISC0_DEV_MODE=0 RISC0_INFO=1 RUST_LOG=info`, the memory
   sampler, then the settlement with the receipt verified; after run 1 the tampered transactions). The first attestation
   container was preempted by the cloud during its second run (the Modal client printed "Container terminated due to
   preemption. Your Function will be restarted with the same input."; its log is not committed, it names the cloud
   workspace); its finished first run is `runs/cpu8-a/attest-pad/`, and
   the restarted container's runs are `runs/cpu8-b/attest-pad/`. The claim and burn are one run of `prove_bridge`
   (`runs/cpu8-a/bridge-pad/`), so they share its memory figure. The 16-CPU runs (`runs/cpu16/`) are the same stage in a
   second Volume, `P4_CPU=16`, `--runs 1`.

`device_workload.rs` and `costs_attestation.rs` as committed (since 5b360409; their v0.4.0 pins and record rows
unchanged after it) ran on the build box in dev mode on LEZ v0.4.0 and on the release candidates' rc1, 9 and 3 tests
passing each ([`pins/`](pins/)).

Not measured on v0.4.0: the bare shape (the binaries' former default; the release candidates' first pass), the Macs,
the release program's proof (unchanged by LEZ v0.4.0: `release_31`), and a GPU.
