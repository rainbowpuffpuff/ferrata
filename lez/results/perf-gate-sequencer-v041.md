# RFP-021 R.9 and R.10 on LEZ v0.4.1: two and three updater daemons, 106 updates a run, before and after ADR 0078

**Result.** With the turns of ADR 0078 two daemons carry one job each in turn, however fast each polls, and pay about
half each: honest-1's share of the fees is 0.467 to 0.500 in the six runs without an adversary, and the honest daemons'
gas on refused steps 0.0000 to 0.0005 of their gas on applied ones, both within this project's own limits. Before it,
the daemon polling every 2 s against 6 s paid 0.672, past the limit of 0.65. Three daemons polling every 2, 4 and 6 s
pay 0.319, 0.378 and 0.303. Beside A3's adversary, which is not an instance of the updater, the refused gas stays past
the limit, as on LEZ v0.4.0-rc1.

**Measured** on one PC (Intel Core Ultra 7 265KF, 20 threads, shared with other work: load 55 to 112 at the runs'
starts), on LEZ v0.4.1's own sequencer and a Logos Blockchain node 0.4.0, both unmodified; nothing is sent to any public
network. Each run has a zone of its own in a network namespace with a loopback only (`bash bench/perf/gate-v041.sh
NAME`). The honest `ferrata-updater`s follow 106 of the lab's recorded mainnet updates (96 finality updates and 10
sync-committee period updates), one revealed every 60 s; the window is 8 blocks of 10 s, and every daemon polls every 4
s unless the setting says otherwise. The runs of one build went on side by side. The method, the replay and the terms
are those of [`perf-gate-sequencer-r910.md`](perf-gate-sequencer-r910.md), five runs on LEZ v0.4.0-rc1. The clock is set
back 30 days with libfaketime (`FAKETIME=-30d`, monotonic clocks real; the dates in these records are the faked ones,
the runs were made on 22 and 23 December 2026).

Seven settings, each run with two builds of the updater, "before → after" in the table. Before, runs 1 to 7 (commit
`71780ccad`, updater sha256 `803c558a…`): every step's wait drawn from the whole window ([ADR
0049](../../docs/decisions/0049-updater-turns-on-the-chains-height.md)). After, runs 8 to 14 (commit `3401d47f0`,
updater sha256 `c0fd5063…`): the updater that finished the last job lets the others open the next, and a job's opener
goes on with it at once ([ADR 0078](../../docs/decisions/0078-the-updater-that-paid-last-goes-last.md)). The two limits
in the table's head are this project's own (proposal A3), not the RFP's.

| setting | runs | refused / applied gas (at most 0.10) | honest-1's share of the fees (0.35 to 0.65) | latency less the chain's pauses, median / p90 | all gas / completed jobs' | jobs abandoned | jobs finished by the daemon that finished the one before |
|---|---|---|---|---|---|---|---|
| the default | v041-1, v041-8 | 0.0463 → 0.0000 | 0.572 → 0.500 | 255 / 1036 s → 110 / 170 s | 1.059 → 1.000 | 2 → 0 | 13 of 32 → 0 of 72 |
| honest-1 every 2 s, honest-2 every 6 s | v041-2, v041-9 | 0.0344 → 0.0000 | 0.672 → 0.483 | 272 / 451 s → 123 / 180 s | 1.058 → 1.000 | 1 → 0 | 16 of 30 → 0 of 67 |
| honest-1 every 6 s, honest-2 every 2 s | v041-3, v041-10 | 0.0352 → 0.0005 | 0.440 → 0.493 | 281 / 491 s → 132 / 182 s | 1.042 → 1.001 | 0 → 0 | 14 of 31 → 0 of 67 |
| both every 12 s | v041-4, v041-11 | 0.0337 → 0.0000 | 0.473 → 0.467 | 319 / 647 s → 150 / 230 s | 1.062 → 1.000 | 1 → 0 | 7 of 24 → 0 of 55 |
| the payers swapped | v041-5, v041-12 | 0.0403 → 0.0000 | 0.561 → 0.494 | 222 / 489 s → 105 / 161 s | 1.047 → 1.000 | 0 → 0 | 18 of 33 → 0 of 73 |
| honest-2 served copies | v041-6, v041-13 | 0.0012 → 0.0000 | 0.491 → 0.490 | 283 / 473 s → 102 / 161 s | 1.124 → 1.000 | 19 → 0 | 16 of 31 → 0 of 72 |
| with A3's adversary | v041-7, v041-14 | 0.7357 → 0.5342 | 0.412 → 0.558 | 482 / 703 s → 82 / 130 s | 1.168 → 1.119 | 0 → 0 | 9 of 10 → 92 of 93 |

**Who pays (R.10).** Before ADR 0078 every step's wait was drawn from the daemon's own hash, whoever had paid before: 84
of 181 jobs were finished by the daemon that had finished the one before, and the faster daemon paid 0.672 (polls 2 s
against 6 s; swapped, honest-1 paid 0.440). After it: 0 of 406 jobs, and 0.483 and 0.493. The daemons take strict turns;
what is left between the two shares comes from the jobs themselves: a period update's job costs 1.74 times a finality
update's, and in `gate-v041-11`, the run furthest from one half, honest-2 finished 6 of the 8 period updates, and a run
can have an odd number of jobs.

**What is wasted (R.9).** In the six runs without an adversary the honest daemons had 3 steps refused, against 74
before, each sent before the same step of the other daemon was in a block it could read. No step was applied twice in
any run. No job was abandoned, against 23; all gas is 1.000 to 1.001 times the completed jobs', against 1.042 to 1.124.

**Latency.** From an update's appearance in the replay to the first `Finish`, final on Bedrock, that leaves the instance
at least as fresh, less the chain's pauses: 102 to 150 s in the median and 161 to 230 s at p90, against 222 to 319 s and
451 to 1036 s before ADR 0078, since a job's opener now sends its next step without waiting. Not all of the difference
is the turns': the figures before still hold the updates that piled up while the zone stood still. On LEZ v0.4.0-rc1,
whose zones did not pause, the build of ADR 0049 took 145 to 165 s in the median and 255 to 285 s at p90 (G22, G25 and
G26 in [`perf-gate-sequencer-r910.md`](perf-gate-sequencer-r910.md)).

**The chain's pauses.** LEZ's sequencer pays Bedrock for each block and adds a reserve in case the storage price rises
before the block is taken (`priority_fee_percent`). Runs 1 to 7, with the default of 12 %: 33 pauses of more than 60 s,
22 to 122 min a run, the longest 21 min, and 18 times the sequencer took its head back. Runs 8 to 15, with 150 %: no
pause of more than 60 s, and the sequencer never took its head back. In the first group no step of any daemon could
become final during a pause, so the latencies are given without them; `bench/perf/gate_pauses.py` says how a pause is
found and where its cause was read. Runs 4 and 6 of the first group reached their limit of 150 minutes in one of them
(`done=0`): 18 of run 4's 96 finality updates stayed uncovered, and run 6's last `Finish` was applied while its daemons
were being stopped. Runs 8 to 15 ended by themselves, 107 to 109 minutes after their start.

**A3's adversary** (`defer_window = 1`, no join or wait, polling every 2 s: it sends every step the moment it is due and
pays for it) is not an instance of the updater as shipped. Beside it the honest daemons' refused gas over their applied
gas is `gate-v041-7` 0.7357, `gate-v041-14` 0.5342, above this project's limit of 0.10 with both builds. In process,
where the adversary races one due step in three (`lez/updater/results/gate.txt`), it is 0.0663.

**Copies.** The two daemons are served different copies of every update (the signature slot moved by one), so each has a
job of its own for it: in `gate-v041-6` honest-1 read 27 updates from `Open`s on chain, 27 of them honest-2's, and
honest-2 22, 21 of them honest-1's; in `gate-v041-13` honest-1 read 30 updates from `Open`s on chain, 30 of them
honest-2's, and honest-2 29, 29 of them honest-1's.

**Three daemons.** `gate-v041-15`: three honest daemons with the updater of runs 8 to 14, polling every 2, 4 and 6 s:
refused / applied gas **0.0255**, 9 `Open`s refused; shares of the fees **0.319**, **0.378** and **0.303** (a third each
would be 0.333); 77 jobs, 1 abandoned, 0 finished by the daemon that finished the one before, and 53 of the 75 runs of
three jobs in a row finished by three different daemons; latency less the pauses 112 s in the median and 153 s at p90,
96 of 96 updates covered.

**A version not kept.** Four runs with a first version of the new turns were stopped on 23 December after 65 of the 106
updates: a simulation had shown it to be worse than the old rule from three daemons on, and the rule was changed (ADR
0078, option 3). They are not in this record.

**What these runs do not show.** One PC, one instance, one replay, one run a setting. One replay serves every daemon the
same update at the same moment, so an operator whose beacon sources are faster is not measured: its `Open` falls due as
many blocks earlier as its sources lead. The updates come one a minute, against one an hour in the design.

**Check it.** `python3 -I scripts/test_perf_records.py TestGateV041` recomputes every figure above from the runs' files
(`bench/perf/results/gate-v041-1` to `-15`); what follows is the output of `bench/perf/summarize_gate.py`,
`bench/perf/gate_abandoned.py` and `bench/perf/gate_pauses.py` on them, unedited.

## Run `gate-v041-1`

```
date: 2026-11-22T23:14:01Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 55.47 55.46 55.53
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 803c558a83bc272cc6655c509b74cf999c20cca09f6d0db289294748a4be6aa9
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=4,4 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 66 | 5 | 0 | 205,789,965 | 6,626,615 | 358,223 | 12,033 | 1,649,185,504 | 53,109,184 |
| honest-2 | 49 | 11 | 0 | 149,024,183 | 9,803,188 | 197,466 | 90,394 | 1,193,773,192 | 79,148,656 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 16,429,803 / 354,814,148 = **0.0463** (fees: 0.0465; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.572** (honest-2 0.428; the gate: 0.35 to 0.65).

Jobs with an applied step: 35; steps applied: 115; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | open | 207 | 7 | 15,298,348 | 7 of 7 |
| honest daemons | adopt0 | 1 | 2 | 708,700 | 2 of 2 |
| honest daemons | adopt1 | 84 | 1 | 354,622 | 1 of 1 |
| honest daemons | miller | 81 | 2 | 44,009 | 2 of 2 |
| honest daemons | finish | 205 | 4 | 24,124 | 4 of 4 |

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 201,423,004 | 4,366,961 | 6,626,615 | 212,416,580 |
| honest-2 | 149,024,183 | 0 | 9,803,188 | 158,827,371 |
| all daemons | 350,447,187 | 4,366,961 | 16,429,803 | 371,243,951 |

Jobs: 35 with an applied step, 33 completed, **2 abandoned** (2 with Open applied).

All daemons together: the updates cost **1.059** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.046.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 20,796,764 / 350,447,187 = **0.0593** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (25 by their own job, 71 by a later update's): median **271 s**, p90 3100 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 70 s, max 3541 s; finished by honest-1 46, honest-2 50.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (271 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 4 | 867, 9.7 | 8426 | 114.5 | 0.0136 | 35.3 | 26.0 | 1,492 / 33,268,586 | 4,966,182 / 43,895,589 |
| honest-2 | 4 | 880, 9.6 | 8426 | 115.1 | 0.0137 | 35.3 | 24.4 | 1,616 / 35,360,552 | 4,853,333 / 37,393,782 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 19 applied Opens; fees / honest fees = 0.572; updates learned from other parties' Opens: 0.
- honest-2: 15 applied Opens; fees / honest fees = 0.428; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-2`

```
date: 2026-11-22T23:14:01Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 55.47 55.46 55.53
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 803c558a83bc272cc6655c509b74cf999c20cca09f6d0db289294748a4be6aa9
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=2,6 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 73 | 5 | 0 | 229,038,801 | 6,949,330 | 415,912 | 36,425 | 1,835,637,704 | 55,886,040 |
| honest-2 | 37 | 6 | 0 | 110,710,598 | 4,752,387 | 132,049 | 33,195 | 886,741,176 | 38,284,656 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 11,701,717 / 339,749,399 = **0.0344** (fees: 0.0346; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.672** (honest-2 0.328; the gate: 0.35 to 0.65).

Jobs with an applied step: 33; steps applied: 110; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | open | 207 | 5 | 10,942,140 | 5 of 5 |
| honest daemons | adopt1 | 84 | 1 | 354,622 | 1 of 1 |
| honest daemons | adopt0 | 1 | 1 | 350,621 | 1 of 1 |
| honest daemons | miller | 81 | 2 | 42,272 | 2 of 2 |
| honest daemons | finish | 205 | 2 | 12,062 | 2 of 2 |

| execution gas of | in completed jobs | in abandoned or unfinished jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 223,540,319 | 5,498,482 | 6,949,330 | 235,988,131 |
| honest-2 | 108,496,736 | 2,213,862 | 4,752,387 | 115,462,985 |
| all daemons | 332,037,055 | 7,712,344 | 11,701,717 | 351,451,116 |

Jobs: 33 with an applied step, 31 completed, **1 abandoned** (1 with Open applied), **1 unfinished** (no job completed at or after their first applied step).

All daemons together: the updates cost **1.058** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.034.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 19,414,061 / 332,037,055 = **0.0585** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (23 by their own job, 73 by a later update's): median **282 s**, p90 2869 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 91 s, max 3410 s; finished by honest-1 55, honest-2 41.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (282 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 2 | 1591, 4.9 | 7865 | 129.5 | 0.0165 | 35.4 | 24.9 | 2,958 / 68,701,791 | 6,271,955 / 59,595,702 |
| honest-2 | 6 | 701, 11.2 | 7866 | 106.3 | 0.0135 | 35.3 | 25.2 | 1,262 / 30,400,299 | 4,194,140 / 35,293,645 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 20 applied Opens; fees / honest fees = 0.672; updates learned from other parties' Opens: 0.
- honest-2: 12 applied Opens; fees / honest fees = 0.328; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-3`

```
date: 2026-11-22T23:14:01Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 55.47 55.46 55.53
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 803c558a83bc272cc6655c509b74cf999c20cca09f6d0db289294748a4be6aa9
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=6,2 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 47 | 10 | 0 | 147,427,388 | 9,204,653 | 260,386 | 43,101 | 1,181,502,192 | 73,982,032 |
| honest-2 | 64 | 3 | 0 | 196,158,033 | 2,872,598 | 289,886 | 53,235 | 1,571,583,352 | 23,406,664 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 12,077,251 / 343,585,421 = **0.0352** (fees: 0.0354; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.440** (honest-2 0.560; the gate: 0.35 to 0.65).

Jobs with an applied step: 33; steps applied: 111; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | open | 207 | 5 | 10,944,871 | 5 of 5 |
| honest daemons | adopt0 | 1 | 2 | 704,971 | 2 of 2 |
| honest daemons | adopt1 | 84 | 1 | 354,622 | 0 of 1 |
| honest daemons | miller | 81 | 2 | 42,272 | 2 of 2 |
| honest daemons | init | 203 | 1 | 18,453 | 1 of 1 |
| honest daemons | finish | 205 | 2 | 12,062 | 2 of 2 |

| execution gas of | in completed jobs | in abandoned or unfinished jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 145,241,261 | 2,186,127 | 9,204,653 | 156,632,041 |
| honest-2 | 196,158,033 | 0 | 2,872,598 | 199,030,631 |
| all daemons | 341,399,294 | 2,186,127 | 12,077,251 | 355,662,672 |

Jobs: 33 with an applied step, 32 completed, **0 abandoned**, **1 unfinished** (no job completed at or after their first applied step).

All daemons together: the updates cost **1.042** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.035.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 14,263,378 / 341,399,294 = **0.0418** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (24 by their own job, 72 by a later update's): median **281 s**, p90 2473 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 75 s, max 3013 s; finished by honest-1 38, honest-2 58.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (281 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 6 | 680, 12.2 | 8284 | 108.7 | 0.0131 | 35.4 | 24.9 | 1,264 / 26,418,174 | 3,682,975 / 51,670,706 |
| honest-2 | 2 | 1470, 5.6 | 8283 | 127.3 | 0.0154 | 35.5 | 21.8 | 2,688 / 51,856,468 | 6,408,271 / 55,643,876 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 13 applied Opens; fees / honest fees = 0.440; updates learned from other parties' Opens: 0.
- honest-2: 19 applied Opens; fees / honest fees = 0.560; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-4`

```
date: 2026-11-22T23:14:01Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 55.47 55.46 55.53
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 803c558a83bc272cc6655c509b74cf999c20cca09f6d0db289294748a4be6aa9
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=12,12 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=0
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 42 | 6 | 0 | 131,735,346 | 7,009,071 | 296,887 | 37,723 | 1,056,257,864 | 56,374,352 |
| honest-2 | 50 | 4 | 0 | 152,416,448 | 2,560,665 | 222,066 | 29,247 | 1,221,108,112 | 20,719,296 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 9,569,736 / 284,151,794 = **0.0337** (fees: 0.0339; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.473** (honest-2 0.527; the gate: 0.35 to 0.65).

Jobs with an applied step: 27; steps applied: 92; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | open | 207 | 4 | 8,820,070 | 4 of 4 |
| honest daemons | adopt0 | 1 | 2 | 708,700 | 2 of 2 |
| honest daemons | miller | 81 | 1 | 22,873 | 1 of 1 |
| honest daemons | finish | 205 | 3 | 18,093 | 3 of 3 |

| execution gas of | in completed jobs | in abandoned or unfinished jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 129,578,925 | 2,156,421 | 7,009,071 | 138,744,417 |
| honest-2 | 146,909,886 | 5,506,562 | 2,560,665 | 154,977,113 |
| all daemons | 276,488,811 | 7,662,983 | 9,569,736 | 293,721,530 |

Jobs: 27 with an applied step, 25 completed, **1 abandoned** (1 with Open applied), **1 unfinished** (no job completed at or after their first applied step).

All daemons together: the updates cost **1.062** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.034.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 17,232,719 / 276,488,811 = **0.0623** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 78 of 96 revealed finality updates covered (17 by their own job, 61 by a later update's): median **325 s**, p90 2730 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 112 s, max 3270 s; finished by honest-1 24, honest-2 54.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (325 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 12 | 509, 17.7 | 9023 | 97.0 | 0.0108 | 35.5 | 24.9 | 976 / 25,119,011 | 2,815,097 / 34,443,504 |
| honest-2 | 12 | 360, 25.1 | 9024 | 93.3 | 0.0103 | 35.4 | 23.9 | 690 / 15,847,718 | 3,891,256 / 60,767,329 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 11 applied Opens; fees / honest fees = 0.473; updates learned from other parties' Opens: 0.
- honest-2: 15 applied Opens; fees / honest fees = 0.527; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-5`

```
date: 2026-11-22T23:14:01Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 55.47 55.46 55.53
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 803c558a83bc272cc6655c509b74cf999c20cca09f6d0db289294748a4be6aa9
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=4,4 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=1
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 64 | 9 | 0 | 199,834,333 | 11,365,103 | 280,372 | 44,189 | 1,600,917,640 | 91,274,336 |
| honest-2 | 53 | 7 | 0 | 161,932,955 | 3,214,247 | 275,653 | 79,594 | 1,297,668,864 | 26,350,728 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 14,579,350 / 361,767,288 = **0.0403** (fees: 0.0406; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.561** (honest-2 0.439; the gate: 0.35 to 0.65).

Jobs with an applied step: 35; steps applied: 117; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | open | 207 | 6 | 13,098,336 | 6 of 6 |
| honest daemons | adopt1 | 84 | 3 | 1,063,866 | 3 of 3 |
| honest daemons | adopt1 | 205 | 1 | 333,910 | 1 of 1 |
| honest daemons | miller | 81 | 3 | 65,145 | 3 of 3 |
| honest daemons | finish | 205 | 3 | 18,093 | 3 of 3 |

| execution gas of | in completed jobs | in abandoned or unfinished jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 197,648,206 | 2,186,127 | 11,365,103 | 211,199,436 |
| honest-2 | 161,932,955 | 0 | 3,214,247 | 165,147,202 |
| all daemons | 359,581,161 | 2,186,127 | 14,579,350 | 376,346,638 |

Jobs: 35 with an applied step, 34 completed, **0 abandoned**, **1 unfinished** (no job completed at or after their first applied step).

All daemons together: the updates cost **1.047** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.040.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 16,765,477 / 359,581,161 = **0.0466** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (26 by their own job, 70 by a later update's): median **269 s**, p90 1384 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 82 s, max 1924 s; finished by honest-1 62, honest-2 34.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (269 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 4 | 744, 9.7 | 7207 | 116.1 | 0.0161 | 35.5 | 26.2 | 1,380 / 25,993,179 | 4,372,128 / 42,578,933 |
| honest-2 | 4 | 816, 8.8 | 7207 | 116.6 | 0.0162 | 35.5 | 26.3 | 1,494 / 26,943,327 | 3,997,869 / 43,525,559 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 16 applied Opens; fees / honest fees = 0.561; updates learned from other parties' Opens: 0.
- honest-2: 18 applied Opens; fees / honest fees = 0.439; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-6`

```
date: 2026-11-22T23:14:02Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 55.47 55.46 55.53
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 803c558a83bc272cc6655c509b74cf999c20cca09f6d0db289294748a4be6aa9
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=4,4 GATE_COPIES=1 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=0
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 62 | 2 | 0 | 188,456,798 | 42,272 | 344,095 | 882 | 1,510,407,144 | 345,232 |
| honest-2 | 67 | 6 | 0 | 194,764,503 | 401,347 | 271,819 | 27,682 | 1,560,290,576 | 3,432,232 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 443,619 / 383,221,301 = **0.0012** (fees: 0.0012; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.491** (honest-2 0.509; the gate: 0.35 to 0.65).

Jobs with an applied step: 51; steps applied: 129; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | adopt0 | 1 | 1 | 354,350 | 1 of 1 |
| honest daemons | miller | 81 | 3 | 65,145 | 3 of 3 |
| honest daemons | finish | 205 | 4 | 24,124 | 4 of 4 |

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 179,680,278 | 8,776,520 | 42,272 | 188,499,070 |
| honest-2 | 161,736,029 | 33,028,474 | 401,347 | 195,165,850 |
| all daemons | 341,416,307 | 41,804,994 | 443,619 | 383,664,920 |

Jobs: 51 with an applied step, 32 completed, **19 abandoned** (19 with Open applied).

All daemons together: the updates cost **1.124** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.001.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 42,248,613 / 341,416,307 = **0.1237** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (24 by their own job, 72 by a later update's): median **283 s**, p90 3952 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 81 s, max 4492 s; finished by honest-1 51, honest-2 45.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (283 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 4 | 1057, 8.5 | 9029 | 120.0 | 0.0133 | 35.4 | 25.6 | 1,890 / 46,534,029 | 5,259,887 / 64,877,207 |
| honest-2 | 4 | 1007, 9.0 | 9102 | 124.1 | 0.0136 | 35.4 | 25.6 | 1,910 / 49,360,088 | 7,865,165 / 62,656,187 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 22 applied Opens; fees / honest fees = 0.491; updates learned from other parties' Opens: 27.
- honest-2: 28 applied Opens; fees / honest fees = 0.509; updates learned from other parties' Opens: 22.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-7`

```
date: 2026-11-22T23:22:39Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 89.57 85.87 71.41
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 803c558a83bc272cc6655c509b74cf999c20cca09f6d0db289294748a4be6aa9
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=1 GATE_POLLS=4,4 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adversary | 45 | 5 | 0 | 141,559,665 | 5,087,642 | 417,814 | 57,268 | 1,136,032,797 | 41,159,280 |
| honest-1 | 3 | 3 | 0 | 7,786,700 | 2,610,947 | 31,805 | 29,542 | 62,548,040 | 21,123,912 |
| honest-2 | 2 | 11 | 0 | 6,723,330 | 8,063,922 | 25,463 | 112,422 | 53,990,344 | 65,410,752 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 10,674,869 / 14,510,030 = **0.7357** (fees: 0.7425; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.412** (honest-2 0.588; the gate: 0.35 to 0.65).

Jobs with an applied step: 12; steps applied: 50; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | open | 207 | 4 | 8,806,517 | 4 of 4 |
| adversary | open | 207 | 2 | 4,355,797 | 2 of 2 |
| honest daemons | adopt1 | 84 | 3 | 1,063,866 | 3 of 3 |
| honest daemons | adopt0 | 1 | 2 | 708,700 | 2 of 2 |
| adversary | adopt1 | 84 | 1 | 354,622 | 1 of 1 |
| adversary | adopt0 | 1 | 1 | 354,350 | 1 of 1 |
| honest daemons | miller | 81 | 4 | 89,755 | 4 of 4 |
| adversary | miller | 81 | 1 | 22,873 | 1 of 1 |
| honest daemons | finish | 205 | 1 | 6,031 | 1 of 1 |

| execution gas of | in completed jobs | in abandoned or unfinished jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| adversary | 136,061,183 | 5,498,482 | 5,087,642 | 146,647,307 |
| honest-1 | 7,786,700 | 0 | 2,610,947 | 10,397,647 |
| honest-2 | 3,312,355 | 3,410,975 | 8,063,922 | 14,787,252 |
| all daemons | 147,160,238 | 8,909,457 | 15,762,511 | 171,832,206 |

Jobs: 12 with an applied step, 11 completed, **0 abandoned**, **1 unfinished** (no job completed at or after their first applied step).

All daemons together: the updates cost **1.168** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.101.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 14,085,844 / 11,099,055 = **1.2691** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (3 by their own job, 93 by a later update's): median **2607 s**, p90 4571 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 1279 s, max 5111 s; finished by adversary 96.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (2607 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adversary | 2 | 49, 177.2 | 8682 | 43.6 | 0.0050 | 35.5 | 23.4 | 30 / 1,158,411 | 8,570,680 / 492,714,359 |
| honest-1 | 4 | 1244, 7.0 | 8667 | 47.3 | 0.0055 | 35.4 | 24.0 | 830 / 38,551,421 | 2,736,303 / 131,294,461 |
| honest-2 | 4 | 1421, 6.1 | 8682 | 51.9 | 0.0060 | 35.5 | 24.2 | 1,192 / 50,551,797 | 2,224,343 / 127,909,218 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- adversary: 9 applied Opens; fees / honest fees = 5.797 (the adversary's numerator is excluded from the honest total); updates learned from other parties' Opens: 0.
- honest-1: 2 applied Opens; fees / honest fees = 0.412; updates learned from other parties' Opens: 0.
- honest-2: 0 applied Opens; fees / honest fees = 0.588; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-8`

```
date: 2026-11-23T03:56:24Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 80.15 61.90 65.02
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=4,4 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0 GATE_THIRD=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 117 | 0 | 0 | 363,063,820 | 0 | 388,715 | 0 | 2,907,620,280 | 0 |
| honest-2 | 118 | 0 | 0 | 363,528,233 | 0 | 392,885 | 0 | 2,911,368,944 | 0 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 0 / 726,592,053 = **0.0000** (fees: 0.0000; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.500** (honest-2 0.500; the gate: 0.35 to 0.65).

Jobs with an applied step: 73; steps applied: 235; applied more than once: 0.

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 363,063,820 | 0 | 0 | 363,063,820 |
| honest-2 | 363,528,233 | 0 | 0 | 363,528,233 |
| all daemons | 726,592,053 | 0 | 0 | 726,592,053 |

Jobs: 73 with an applied step, 73 completed, **0 abandoned**.

All daemons together: the updates cost **1.000** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.000.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 0 / 726,592,053 = **0.0000** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (63 by their own job, 33 by a later update's): median **110 s**, p90 170 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 70 s, max 350 s; finished by honest-1 48, honest-2 48.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (110 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 4 | 965, 6.7 | 6458 | 160.3 | 0.0248 | 35.5 | 22.9 | 1,641 / 27,586,841 | 4,894,078 / 45,164,490 |
| honest-2 | 4 | 934, 6.9 | 6458 | 160.0 | 0.0248 | 35.4 | 23.8 | 1,587 / 26,333,893 | 4,976,820 / 44,523,579 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 36 applied Opens; fees / honest fees = 0.500; updates learned from other parties' Opens: 0.
- honest-2: 36 applied Opens; fees / honest fees = 0.500; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-9`

```
date: 2026-11-23T03:56:24Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 80.15 61.90 65.02
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=2,6 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0 GATE_THIRD=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 106 | 1 | 0 | 328,609,957 | 18,453 | 326,385 | 1,974 | 2,631,490,736 | 163,416 |
| honest-2 | 114 | 0 | 0 | 351,667,472 | 0 | 430,904 | 0 | 2,816,787,008 | 0 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 18,453 / 680,277,429 = **0.0000** (fees: 0.0000; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.483** (honest-2 0.517; the gate: 0.35 to 0.65).

Jobs with an applied step: 68; steps applied: 220; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | init | 203 | 1 | 18,453 | 1 of 1 |

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 328,609,957 | 0 | 18,453 | 328,628,410 |
| honest-2 | 351,667,472 | 0 | 0 | 351,667,472 |
| all daemons | 680,277,429 | 0 | 18,453 | 680,295,882 |

Jobs: 68 with an applied step, 68 completed, **0 abandoned**.

All daemons together: the updates cost **1.000** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.000.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 18,453 / 680,277,429 = **0.0000** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (59 by their own job, 37 by a later update's): median **123 s**, p90 180 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 59 s, max 360 s; finished by honest-1 58, honest-2 38.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (123 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 2 | 1925, 3.4 | 6487 | 173.8 | 0.0268 | 35.5 | 22.9 | 3,259 / 55,964,203 | 6,155,609 / 54,068,848 |
| honest-2 | 6 | 592, 11.0 | 6487 | 149.6 | 0.0231 | 35.5 | 24.0 | 981 / 16,639,494 | 4,902,151 / 48,269,464 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 33 applied Opens; fees / honest fees = 0.483; updates learned from other parties' Opens: 0.
- honest-2: 34 applied Opens; fees / honest fees = 0.517; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-10`

```
date: 2026-11-23T03:56:24Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 80.15 61.90 65.02
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=6,2 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0 GATE_THIRD=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 108 | 0 | 0 | 335,677,870 | 0 | 379,654 | 0 | 2,688,460,192 | 0 |
| honest-2 | 112 | 1 | 0 | 344,929,339 | 350,621 | 382,023 | 25,022 | 2,762,490,896 | 3,005,144 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 350,621 / 680,607,209 = **0.0005** (fees: 0.0006; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.493** (honest-2 0.507; the gate: 0.35 to 0.65).

Jobs with an applied step: 68; steps applied: 220; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | adopt0 | 1 | 1 | 350,621 | 1 of 1 |

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 335,677,870 | 0 | 0 | 335,677,870 |
| honest-2 | 344,929,339 | 0 | 350,621 | 345,279,960 |
| all daemons | 680,607,209 | 0 | 350,621 | 680,957,830 |

Jobs: 68 with an applied step, 68 completed, **0 abandoned**.

All daemons together: the updates cost **1.001** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.001.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 350,621 / 680,607,209 = **0.0005** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (58 by their own job, 38 by a later update's): median **132 s**, p90 182 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 62 s, max 322 s; finished by honest-1 38, honest-2 58.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (132 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 6 | 609, 10.7 | 6518 | 149.5 | 0.0229 | 35.5 | 24.2 | 1,001 / 17,042,184 | 4,696,022 / 45,015,040 |
| honest-2 | 2 | 1867, 3.5 | 6518 | 172.2 | 0.0264 | 35.5 | 23.7 | 3,163 / 53,121,325 | 6,437,639 / 61,064,952 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 33 applied Opens; fees / honest fees = 0.493; updates learned from other parties' Opens: 0.
- honest-2: 34 applied Opens; fees / honest fees = 0.507; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-11`

```
date: 2026-11-23T03:56:24Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 80.15 61.90 65.02
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=12 GATE_ADVERSARY=0 GATE_POLLS=12,12 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0 GATE_THIRD=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 86 | 1 | 0 | 266,330,227 | 18,453 | 248,313 | 1,974 | 2,132,628,320 | 163,416 |
| honest-2 | 98 | 0 | 0 | 303,397,245 | 0 | 456,981 | 0 | 2,430,833,808 | 0 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 18,453 / 569,727,472 = **0.0000** (fees: 0.0000; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.467** (honest-2 0.533; the gate: 0.35 to 0.65).

Jobs with an applied step: 56; steps applied: 184; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | init | 203 | 1 | 18,453 | 1 of 1 |

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 266,330,227 | 0 | 18,453 | 266,348,680 |
| honest-2 | 303,397,245 | 0 | 0 | 303,397,245 |
| all daemons | 569,727,472 | 0 | 18,453 | 569,745,925 |

Jobs: 56 with an applied step, 56 completed, **0 abandoned**.

All daemons together: the updates cost **1.000** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.000.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 18,453 / 569,727,472 = **0.0000** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (47 by their own job, 49 by a later update's): median **150 s**, p90 230 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 82 s, max 402 s; finished by honest-1 55, honest-2 41.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (150 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 12 | 384, 17.1 | 6550 | 132.3 | 0.0202 | 35.4 | 22.7 | 687 / 12,234,593 | 3,326,183 / 30,618,301 |
| honest-2 | 12 | 360, 18.2 | 6550 | 133.9 | 0.0204 | 35.5 | 23.6 | 645 / 11,347,936 | 3,974,824 / 45,628,691 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 27 applied Opens; fees / honest fees = 0.467; updates learned from other parties' Opens: 0.
- honest-2: 28 applied Opens; fees / honest fees = 0.533; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-12`

```
date: 2026-11-23T03:56:24Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 80.15 61.90 65.02
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=4,4 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=1 GATE_THIRD=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 118 | 0 | 0 | 363,576,021 | 0 | 393,566 | 0 | 2,911,756,696 | 0 |
| honest-2 | 120 | 0 | 0 | 372,287,098 | 0 | 393,678 | 0 | 2,981,446,208 | 0 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 0 / 735,863,119 = **0.0000** (fees: 0.0000; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.494** (honest-2 0.506; the gate: 0.35 to 0.65).

Jobs with an applied step: 74; steps applied: 238; applied more than once: 0.

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 363,576,021 | 0 | 0 | 363,576,021 |
| honest-2 | 372,287,098 | 0 | 0 | 372,287,098 |
| all daemons | 735,863,119 | 0 | 0 | 735,863,119 |

Jobs: 74 with an applied step, 74 completed, **0 abandoned**.

All daemons together: the updates cost **1.000** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.000.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 0 / 735,863,119 = **0.0000** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (64 by their own job, 32 by a later update's): median **105 s**, p90 161 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 60 s, max 279 s; finished by honest-1 50, honest-2 46.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (105 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 4 | 954, 6.8 | 6488 | 161.8 | 0.0249 | 35.4 | 22.8 | 1,631 / 27,062,364 | 4,937,131 / 44,620,408 |
| honest-2 | 4 | 933, 7.0 | 6488 | 161.7 | 0.0249 | 35.5 | 22.7 | 1,601 / 27,160,008 | 4,993,462 / 45,557,633 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 36 applied Opens; fees / honest fees = 0.494; updates learned from other parties' Opens: 0.
- honest-2: 37 applied Opens; fees / honest fees = 0.506; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-13`

```
date: 2026-11-23T03:56:24Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 80.15 61.90 65.02
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=4,4 GATE_COPIES=1 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0 GATE_THIRD=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 115 | 0 | 0 | 356,334,737 | 0 | 340,244 | 0 | 2,853,399,848 | 0 |
| honest-2 | 120 | 0 | 0 | 370,269,422 | 0 | 442,028 | 0 | 2,965,691,600 | 0 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 0 / 726,604,159 = **0.0000** (fees: 0.0000; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.490** (honest-2 0.510; the gate: 0.35 to 0.65).

Jobs with an applied step: 73; steps applied: 235; applied more than once: 0.

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 356,334,737 | 0 | 0 | 356,334,737 |
| honest-2 | 370,269,422 | 0 | 0 | 370,269,422 |
| all daemons | 726,604,159 | 0 | 0 | 726,604,159 |

Jobs: 73 with an applied step, 73 completed, **0 abandoned**.

All daemons together: the updates cost **1.000** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.000.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 0 / 726,604,159 = **0.0000** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (63 by their own job, 33 by a later update's): median **102 s**, p90 161 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 60 s, max 360 s; finished by honest-1 49, honest-2 47.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (102 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 4 | 942, 6.9 | 6457 | 161.8 | 0.0251 | 35.5 | 22.7 | 1,589 / 26,848,070 | 5,058,937 / 43,723,914 |
| honest-2 | 4 | 958, 6.7 | 6457 | 162.0 | 0.0251 | 35.5 | 22.8 | 1,629 / 27,518,732 | 5,213,228 / 48,822,199 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 36 applied Opens; fees / honest fees = 0.490; updates learned from other parties' Opens: 30.
- honest-2: 36 applied Opens; fees / honest fees = 0.510; updates learned from other parties' Opens: 29.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-14`

```
date: 2026-11-23T03:56:24Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 80.15 61.90 65.02
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=1 GATE_POLLS=4,4 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0 GATE_THIRD=0
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adversary | 264 | 32 | 0 | 845,970,976 | 69,937,609 | 758,517 | 111,707 | 6,773,835,944 | 560,394,528 |
| honest-1 | 18 | 18 | 0 | 39,493,815 | 24,342,234 | 63,425 | 43,453 | 316,457,920 | 195,085,496 |
| honest-2 | 16 | 14 | 0 | 35,126,359 | 15,522,661 | 56,619 | 28,574 | 281,463,824 | 124,409,880 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 39,864,895 / 74,620,174 = **0.5342** (fees: 0.5343; the gate: at most 0.10).
**R.10:** honest-1's share of the honest daemons' fees = **0.558** (honest-2 0.442; the gate: 0.35 to 0.65).

Jobs with an applied step: 94; steps applied: 298; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| adversary | open | 207 | 32 | 69,937,609 | 32 of 32 |
| honest daemons | open | 207 | 18 | 39,566,852 | 18 of 18 |
| honest daemons | miller | 81 | 14 | 298,043 | 14 of 14 |

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| adversary | 845,970,976 | 0 | 69,937,609 | 915,908,585 |
| honest-1 | 39,493,815 | 0 | 24,342,234 | 63,836,049 |
| honest-2 | 35,126,359 | 0 | 15,522,661 | 50,649,020 |
| all daemons | 920,591,150 | 0 | 109,802,504 | 1,030,393,654 |

Jobs: 94 with an applied step, 94 completed, **0 abandoned**.

All daemons together: the updates cost **1.119** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.119.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 39,864,895 / 74,620,174 = **0.5342** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (83 by their own job, 13 by a later update's): median **82 s**, p90 130 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 62 s, max 190 s; finished by adversary 96.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (82 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adversary | 2 | 332, 19.4 | 6435 | 202.1 | 0.0314 | 35.3 | 24.5 | 267 / 4,415,088 | 9,266,414 / 95,067,045 |
| honest-1 | 4 | 1202, 5.4 | 6435 | 206.4 | 0.0321 | 35.5 | 24.7 | 1,781 / 30,184,209 | 2,729,731 / 32,458,204 |
| honest-2 | 4 | 1232, 5.2 | 6435 | 207.2 | 0.0322 | 35.4 | 25.0 | 1,821 / 30,961,693 | 2,624,602 / 30,825,081 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- adversary: 59 applied Opens; fees / honest fees = 7.994 (the adversary's numerator is excluded from the honest total); updates learned from other parties' Opens: 0.
- honest-1: 18 applied Opens; fees / honest fees = 0.558; updates learned from other parties' Opens: 0.
- honest-2: 16 applied Opens; fees / honest fees = 0.442; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## Run `gate-v041-15`

```
date: 2026-11-23T04:26:44Z
nproc --all: 20
model name	: Intel(R) Core(TM) Ultra 7 265KF
MemTotal:       131598596 kB
load at the start: 111.61 111.91 104.74
zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every 10 s; the sequencer's fee reserve on Bedrock 150 %
bundle sha256 703ebe435f2c81ac37e4a641f6c816bb20ed4b84fffecc049ea89392c36d466d
ferrata-updater sha256 c0fd5063c6bf6177ad07b1db59cb635706f73cc06cc356df2c946936a9639ee5
GATE_ENTRIES=106 GATE_STEP=60 GATE_WINDOW=8 GATE_POLL=4 GATE_ADVERSARY=0 GATE_POLLS=2,4 GATE_COPIES=0 GATE_ADV_POLL=2 GATE_SWAP_KEYS=0 GATE_THIRD=6
FAKETIME=-30d LD_PRELOAD=libfaketime.so.1 (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=1)
done=1
```

| daemon | steps applied | refused | rejected at the RPC | exec gas applied | exec gas refused | storage gas applied | storage gas refused | fees applied | fees refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 81 | 2 | 0 | 249,438,758 | 4,379,049 | 125,515 | 7,140 | 1,996,514,184 | 35,089,512 |
| honest-2 | 94 | 3 | 0 | 293,495,533 | 6,559,023 | 496,060 | 10,418 | 2,351,932,744 | 52,555,528 |
| honest-3 | 76 | 4 | 0 | 231,988,958 | 8,832,119 | 185,842 | 14,925 | 1,857,398,400 | 70,776,352 |

**R.9:** the honest daemons' execution gas on refused steps / on applied steps = 19,770,191 / 774,923,249 = **0.0255** (fees: 0.0255; the gate: at most 0.10).

Jobs with an applied step: 79; steps applied: 251; applied more than once: 0.

| refused steps of | step | exit code | count | exec gas (total) | in the same block as the applied step |
|---|---|---:|---:|---:|---:|
| honest daemons | open | 207 | 9 | 19,770,191 | 9 of 9 |

| execution gas of | in completed jobs | in abandoned jobs (their applied steps) | on refused steps | total |
|---|---:|---:|---:|---:|
| honest-1 | 249,438,758 | 0 | 4,379,049 | 253,817,807 |
| honest-2 | 291,272,190 | 2,223,343 | 6,559,023 | 300,054,556 |
| honest-3 | 231,988,958 | 0 | 8,832,119 | 240,821,077 |
| all daemons | 772,699,906 | 2,223,343 | 19,770,191 | 794,693,440 |

Jobs: 79 with an applied step, 78 completed, **1 abandoned** (1 with Open applied).

All daemons together: the updates cost **1.028** times the execution gas of the completed jobs (total / completed; one submitter that never raced would pay the completed jobs alone); counting only refused steps as waste, (applied + refused) / applied = 1.026.
**Honest waste:** the honest daemons' gas on refused steps and abandoned jobs / on completed jobs = 21,993,534 / 772,699,906 = **0.0285** (A3's ratio above counts refused steps only).

**Latency** (a recorded finality update appearing at the beacon API to the first `Finish`, applied in a block final on Bedrock, that leaves the instance at least as fresh: the update's own job or a later update's), 96 of 96 revealed finality updates covered (67 by their own job, 29 by a later update's): median **112 s**, p90 153 s (the value at index round(0.9 (n − 1)) of the sorted latencies), min 59 s, max 261 s; finished by honest-1 40, honest-2 28, honest-3 28.

**Replay rate:** 106 recorded updates revealed one every 60 s (median); the lab recorded them 121.6 min apart (median of the finalized headers' spacing; 19.2 to 768.0 min; its session schedule, not mainnet's update rate), so the replay runs about 121 times faster than the lab recorded them and 60 times the design's hourly cadence; the reveal step is shorter than this run's median latency (112 s), so jobs overlap by construction.

| daemon | poll s (configured) | rounds run, s per round | wall s | CPU s (user + sys) | CPU share of one core | peak RSS MiB | median RSS MiB | beacon API: requests / bytes served | sequencer RPC: bytes up / down |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| honest-1 | 2 | 2132, 3.0 | 6436 | 190.3 | 0.0296 | 35.5 | 22.5 | 3,473 / 59,729,391 | 5,461,290 / 44,121,434 |
| honest-2 | 4 | 1036, 6.2 | 6436 | 170.7 | 0.0265 | 35.5 | 24.0 | 1,681 / 27,177,985 | 4,836,343 / 53,777,699 |
| honest-3 | 6 | 708, 9.1 | 6436 | 165.8 | 0.0258 | 35.4 | 23.3 | 1,137 / 19,554,601 | 3,674,950 / 30,947,637 |

Per-daemon applied Opens, fee share, and updates learned on chain:
- honest-1: 27 applied Opens; fees / honest fees = 0.319; updates learned from other parties' Opens: 0.
- honest-2: 27 applied Opens; fees / honest fees = 0.378; updates learned from other parties' Opens: 0.
- honest-3: 24 applied Opens; fees / honest fees = 0.303; updates learned from other parties' Opens: 0.

Beacon bytes are the replay's own count (each response's body plus 200 bytes), per port; sequencer RPC bytes are counted by a proxy in front of each daemon.

## The runs side by side

| run | honest daemons' deferral window: rounds of a nominal s (measured s per round, all daemons) | adversary | reveal step s | jobs: completed / abandoned | steps applied twice | finality updates covered: own job / a later one | latency median / p90 (s) | execution gas, all daemons, per recorded update revealed | gas multiple: total / completed jobs ((applied + refused) / applied) | honest waste: refused and abandoned / completed | A3's ratio: honest refused / applied (gate at most 0.10) | honest-1's share of the honest fees (gate 0.35–0.65) |
|---|---|---|---:|---|---:|---|---|---:|---|---:|---:|---:|
| gate-v041-1 | 8 of 4 (9.6–9.7) | no | 60 | 33 / 2 | 0 | 25 / 71 | 271 / 3100 | 3,502,301 | **1.059** (1.046) | 0.0593 | 0.0463 | 0.572 |
| gate-v041-2 | 8 of 4 (4.9–11.2) | no | 60 | 31 / 1 | 0 | 23 / 73 | 282 / 2869 | 3,315,577 | **1.058** (1.034) | 0.0585 | 0.0344 | 0.672 |
| gate-v041-3 | 8 of 4 (5.6–12.2) | no | 60 | 32 / 0 | 0 | 24 / 72 | 281 / 2473 | 3,355,308 | **1.042** (1.035) | 0.0418 | 0.0352 | 0.440 |
| gate-v041-4 | 8 of 4 (17.7–25.1) | no | 60 | 25 / 1 | 0 | 17 / 61 | 325 / 2730 | 2,770,958 | **1.062** (1.034) | 0.0623 | 0.0337 | 0.473 |
| gate-v041-5 | 8 of 4 (8.8–9.7) | no | 60 | 34 / 0 | 0 | 26 / 70 | 269 / 1384 | 3,550,440 | **1.047** (1.040) | 0.0466 | 0.0403 | 0.561 |
| gate-v041-6 | 8 of 4 (8.5–9.0) | no | 60 | 32 / 19 | 0 | 24 / 72 | 283 / 3952 | 3,619,480 | **1.124** (1.001) | 0.1237 | 0.0012 | 0.491 |
| gate-v041-7 | 8 of 4 (6.1–177.2) | yes | 60 | 11 / 0 | 0 | 3 / 93 | 2607 / 4571 | 1,621,059 | **1.168** (1.101) | 1.2691 | 0.7357 | 0.412 |
| gate-v041-8 | 8 of 4 (6.7–6.9) | no | 60 | 73 / 0 | 0 | 63 / 33 | 110 / 170 | 6,854,642 | **1.000** (1.000) | 0.0000 | 0.0000 | 0.500 |
| gate-v041-9 | 8 of 4 (3.4–11.0) | no | 60 | 68 / 0 | 0 | 59 / 37 | 123 / 180 | 6,417,886 | **1.000** (1.000) | 0.0000 | 0.0000 | 0.483 |
| gate-v041-10 | 8 of 4 (3.5–10.7) | no | 60 | 68 / 0 | 0 | 58 / 38 | 132 / 182 | 6,424,130 | **1.001** (1.001) | 0.0005 | 0.0005 | 0.493 |
| gate-v041-11 | 8 of 12 (17.1–18.2) | no | 60 | 56 / 0 | 0 | 47 / 49 | 150 / 230 | 5,374,962 | **1.000** (1.000) | 0.0000 | 0.0000 | 0.467 |
| gate-v041-12 | 8 of 4 (6.8–7.0) | no | 60 | 74 / 0 | 0 | 64 / 32 | 105 / 161 | 6,942,105 | **1.000** (1.000) | 0.0000 | 0.0000 | 0.494 |
| gate-v041-13 | 8 of 4 (6.7–6.9) | no | 60 | 73 / 0 | 0 | 63 / 33 | 102 / 161 | 6,854,756 | **1.000** (1.000) | 0.0000 | 0.0000 | 0.490 |
| gate-v041-14 | 8 of 4 (5.2–19.4) | yes | 60 | 94 / 0 | 0 | 83 / 13 | 82 / 130 | 9,720,695 | **1.119** (1.119) | 0.5342 | 0.5342 | 0.558 |
| gate-v041-15 | 8 of 4 (3.0–9.1) | no | 60 | 78 / 1 | 0 | 67 / 29 | 112 / 153 | 7,497,108 | **1.028** (1.026) | 0.0285 | 0.0255 | — |
### Abandoned jobs of `gate-v041-1`

| abandoned job (finalized slot) | opened by, in block | steps applied (execution gas); refused | overtaken by (finalized slot) | its `Open` by, in block | the later `Open` sent | the first block of a job open on the store, published / final | the later `Open` | later steps sent once the overtaking job was published and led |
|---|---|---|---|---|---:|---:|---|---:|
| 0xf512a1c4 (15628800) | honest-1, 64 | Open (2,197,147) | 0x7b825a11 (15629408) | honest-2, 64 | 23:24:59 | 23:25:03 / 23:25:16 | same block | 0 |
| 0x0c92cee3 (15648608) | honest-1, 286 | Open (2,169,814) | 0xebad30b2 (15649216) | honest-2, 286 | 00:01:55 | 00:02:02 / 00:02:16 | same block | 0 |

`gate-v041-1`: 2 abandoned jobs, 4,366,961 execution gas (applied and refused steps): same block 2 (4,366,961), in flight 0 (0), served 0 (0), final 0 (0); **0 with the later `Open` sent once a job open on the store was published** (0); of the 2 whose `Open`s no read could have avoided, 0 with later steps sent once the overtaking job was published and led them (0 steps, 0).

### Abandoned jobs of `gate-v041-2`

| abandoned job (finalized slot) | opened by, in block | steps applied (execution gas); refused | overtaken by (finalized slot) | its `Open` by, in block | the later `Open` sent | the first block of a job open on the store, published / final | the later `Open` | later steps sent once the overtaking job was published and led |
|---|---|---|---|---|---:|---:|---|---:|
| 0x137ecc73 (15671296) | honest-2, 487 | Open (2,213,862) | 0x9fc59197 (15672512) | honest-1, 487 | 00:58:21 | 00:58:46 / 00:59:35 | same block | 0 |

`gate-v041-2`: 1 abandoned jobs, 2,213,862 execution gas (applied and refused steps): same block 1 (2,213,862), in flight 0 (0), served 0 (0), final 0 (0); **0 with the later `Open` sent once a job open on the store was published** (0); of the 1 whose `Open`s no read could have avoided, 0 with later steps sent once the overtaking job was published and led them (0 steps, 0).

### Abandoned jobs of `gate-v041-3`

None.

### Abandoned jobs of `gate-v041-4`

| abandoned job (finalized slot) | opened by, in block | steps applied (execution gas); refused | overtaken by (finalized slot) | its `Open` by, in block | the later `Open` sent | the first block of a job open on the store, published / final | the later `Open` | later steps sent once the overtaking job was published and led |
|---|---|---|---|---|---:|---:|---|---:|
| 0xb991f3d1 (15646720) | honest-1, 262 | Open (2,156,421) | 0x4da21986 (15646816) | honest-2, 262 | 23:57:59 | 23:58:03 / 23:58:16 | same block | 0 |

`gate-v041-4`: 1 abandoned jobs, 2,156,421 execution gas (applied and refused steps): same block 1 (2,156,421), in flight 0 (0), served 0 (0), final 0 (0); **0 with the later `Open` sent once a job open on the store was published** (0); of the 1 whose `Open`s no read could have avoided, 0 with later steps sent once the overtaking job was published and led them (0 steps, 0).

### Abandoned jobs of `gate-v041-5`

None.

### Abandoned jobs of `gate-v041-6`

| abandoned job (finalized slot) | opened by, in block | steps applied (execution gas); refused | overtaken by (finalized slot) | its `Open` by, in block | the later `Open` sent | the first block of a job open on the store, published / final | the later `Open` | later steps sent once the overtaking job was published and led |
|---|---|---|---|---|---:|---:|---|---:|
| 0xf512a1c4 (15628800) | honest-1, 64 | Open (2,197,147) | 0xf23439f8 (15629408) | honest-2, 64 | 23:24:45 | 23:24:53 / 23:25:05 | same block | 0 |
| 0x1783a0ce (15630592) | honest-2, 82 | Open (2,198,531) | 0x9d1b0f11 (15630592) | honest-1, 82 | 23:27:46 | 23:27:54 / 23:28:08 | same block | 0 |
| 0x18dcb825 (15630720) | honest-2, 93 | Open (2,184,690) | 0x8cdca538 (15630720) | honest-1, 93 | 23:29:37 | 23:29:44 / 23:30:00 | same block | 0 |
| 0xb3ca9c26 (15632416) | honest-2, 109 | Open (2,168,339) | 0x8e49ea97 (15632416) | honest-1, 110 | 23:32:38 | 23:32:34 / 23:32:48 | served | 0 |
| 0xc4b9f3c9 (15634208) | honest-1, 125 | Open (2,170,085) | 0x3d5fe869 (15634208) | honest-2, 124 | 23:35:04 | 23:35:01 / 23:35:16 | served | 0 |
| 0xef981850 (15635392) | honest-2, 135 | Open (2,141,533) | 0x07ae8d25 (15635392) | honest-1, 135 | 23:36:45 | 23:36:53 / 23:37:08 | same block | 0 |
| 0xb7b9c1d2 (15638592) | honest-1, 172 | Open (2,240,919) | 0x0c299e3d (15638592) | honest-2, 171 | 23:42:57 | 23:42:53 / 23:43:04 | served | 0 |
| 0x65e463d6 (15639616) | honest-2, 189 | Open (2,249,451) | 0x91b247db (15640192) | honest-1, 189 | 23:45:46 | 23:45:54 / 23:46:08 | same block | 0 |
| 0xbab2074d (15640800) | honest-2, 200 | Open (2,305,710) | 0xa092ff0a (15640800) | honest-1, 199 | 23:47:37 | 23:47:32 / 23:47:44 | served | 0 |
| 0x6800bdb6 (15651616) | honest-2, 309 | Open (2,170,376) | 0xfeccdf1d (15651616) | honest-1, 309 | 00:05:46 | 00:05:53 / 00:06:08 | same block | 0 |
| 0xf89dc14b (15652800) | honest-2, 322 | Open (2,170,022) | 0x213c9c19 (15652800) | honest-1, 322 | 00:07:54 | 00:08:03 / 00:08:16 | same block | 0 |
| 0x3aa9588f (15653408) | honest-2, 332 | Open (2,170,022) | 0x1d5d33c9 (15653408) | honest-1, 332 | 00:09:36 | 00:09:43 / 00:09:56 | same block | 0 |
| 0xe3f5a2fa (15654592) | honest-2, 344 | Open (2,196,537) | 0x57656943 (15654592) | honest-1, 345 | 00:11:42 | 00:11:42 / 00:11:56 | ambiguous | 0 |
| 0x5e21e175 (15654944) | honest-2, 371 | Open (2,237,213) | 0x2c2bc915 (15654944) | honest-1, 372 | 00:16:17 | 00:16:13 / 00:16:24 | served | 0 |
| 0x80465760 (15659392) | honest-2, 395 | Open (2,225,486) | 0x771193b5 (15659392) | honest-1, 396 | 00:20:18 | 00:20:14 / 00:20:29 | served | 0 |
| 0x9e5b1bab (15662400) | honest-2, 422 | Open (2,224,180) | 0x98b35a43 (15662400) | honest-1, 423 | 00:24:57 | 00:24:57 / 00:25:22 | ambiguous | 0 |
| 0x70ed4066 (15664192) | honest-1, 443 | Open (2,168,369) | 0xae9b2bc5 (15663616) | honest-2, 439 | 00:29:12 | 00:28:51 / 00:29:13 | final | 0 |
| 0x296b3c5a (15672512) | honest-2, 495 | Open (2,187,850) | 0x9fc59197 (15672512) | honest-1, 495 | 01:03:41 | 01:19:48 / 01:20:03 | same block | 0 |
| 0x4ca14d7c (15682816) | honest-2, 518 | Open (2,198,534) | 0x4720b671 (15682816) | honest-1, 518 | 01:43:41 | 01:43:46 / 01:44:00 | same block | 0 |

`gate-v041-6`: 19 abandoned jobs, 41,804,994 execution gas (applied and refused steps): same block 10 (21,868,156), in flight 0 (0), ambiguous 2 (4,420,717), served 6 (13,347,752), final 1 (2,168,369); **7 with the later `Open` sent once a job open on the store was published** (15,516,121); of the 10 whose `Open`s no read could have avoided, 0 with later steps sent once the overtaking job was published and led them (0 steps, 0).

### Abandoned jobs of `gate-v041-7`

None.

### Abandoned jobs of `gate-v041-8`

None.

### Abandoned jobs of `gate-v041-9`

None.

### Abandoned jobs of `gate-v041-10`

None.

### Abandoned jobs of `gate-v041-11`

None.

### Abandoned jobs of `gate-v041-12`

None.

### Abandoned jobs of `gate-v041-13`

None.

### Abandoned jobs of `gate-v041-14`

None.

### Abandoned jobs of `gate-v041-15`

| abandoned job (finalized slot) | opened by, in block | steps applied (execution gas); refused | overtaken by (finalized slot) | its `Open` by, in block | the later `Open` sent | the first block of a job open on the store, published / final | the later `Open` | later steps sent once the overtaking job was published and led |
|---|---|---|---|---|---:|---:|---|---:|
| 0xfdd7a06f (15660000) | honest-2, 406 | Open (2,223,343) | 0xadc7962b (15660608) | honest-1, 406 | 05:34:29 | 05:34:37 / 05:34:48 | same block | 0 |

`gate-v041-15`: 1 abandoned jobs, 2,223,343 execution gas (applied and refused steps): same block 1 (2,223,343), in flight 0 (0), served 0 (0), final 0 (0); **0 with the later `Open` sent once a job open on the store was published** (0); of the 1 whose `Open`s no read could have avoided, 0 with later steps sent once the overtaking job was published and led them (0 steps, 0).

### The chain's pauses and the latency without them

| run | from the first update to the last one covered | pauses of the final height over 60 s | together | longest | latency median / p90 | less the pauses, median / p90 |
|---|---:|---:|---:|---:|---:|---:|
| `gate-v041-1` | 2.31 h | 5 | 47 min | 21 min | 271 / 3100 s | 255 / 1036 s |
| `gate-v041-2` | 2.14 h | 5 | 43 min | 18 min | 282 / 2869 s | 272 / 451 s |
| `gate-v041-3` | 2.27 h | 3 | 41 min | 20 min | 281 / 2473 s | 281 / 491 s |
| `gate-v041-4` | 2.16 h | 3 | 41 min | 21 min | 325 / 2730 s | 319 / 647 s |
| `gate-v041-5` | 1.97 h | 3 | 22 min | 17 min | 269 / 1384 s | 222 / 489 s |
| `gate-v041-6` | 2.51 h | 7 | 66 min | 20 min | 283 / 3952 s | 283 / 473 s |
| `gate-v041-7` | 2.38 h | 7 | 122 min | 21 min | 2607 / 4571 s | 482 / 703 s |
| `gate-v041-8` | 1.76 h | 0 | 0 min | 0 min | 110 / 170 s | 110 / 170 s |
| `gate-v041-9` | 1.77 h | 0 | 0 min | 0 min | 123 / 180 s | 123 / 180 s |
| `gate-v041-10` | 1.78 h | 0 | 0 min | 0 min | 132 / 182 s | 132 / 182 s |
| `gate-v041-11` | 1.78 h | 0 | 0 min | 0 min | 150 / 230 s | 150 / 230 s |
| `gate-v041-12` | 1.77 h | 0 | 0 min | 0 min | 105 / 161 s | 105 / 161 s |
| `gate-v041-13` | 1.77 h | 0 | 0 min | 0 min | 102 / 161 s | 102 / 161 s |
| `gate-v041-14` | 1.76 h | 0 | 0 min | 0 min | 82 / 130 s | 82 / 130 s |
| `gate-v041-15` | 1.76 h | 0 | 0 min | 0 min | 112 / 153 s | 112 / 153 s |
