# ADR 0078: The updater that finished the last job lets the others open the next, and a job's opener goes on with it at once

- **Date:** 23 December 2026
- **Status:** accepted; built and tested, in process and on a LEZ v0.4.1 sequencer (EVIDENCE row 361)
- **Requirements:** RFP-021 R.9, R.10
- **Amends:** ADR 0011 and ADR 0049 (how long a step waits; what the wait is counted in and from stays theirs)

## Context

RFP-021 R.10: "Submission timing must not systematically concentrate cost on whichever party reacts fastest". Since ADR
0049 every step waited `H(key, job, step) mod W` blocks (`W` = `policy.defer_window`), each party's draw independent of
who had paid before. On a LEZ v0.4.1 sequencer (EVIDENCE row 361, 106 updates a run) a daemon polling every 2 s paid
0.672 of the honest fees against one polling every 6 s, outside this project's own limit of 0.35–0.65, and with the polls
swapped the faster one again paid more, 0.560. Two things add up. A party pays for a whole job once it has opened it, so
a run of 34 jobs is 34 draws, and even fair ones leave the share a standard deviation of about 0.085. And two draws are
equal once in `W` times, where the party that reads the chain first in that block sends first: a lead of up to 1/16 at
`W` = 8.

The same runs show the wait to be needless where it costs most. A job's opener waited its draw again before each later
step (`Miller`, each `Adopt`, `Finish`), 3.5 blocks each on average, though nobody else was going to send it.

## Options considered

1. Leave the draws and widen the window. *Ruled out:* RFP-021 R.10 (its second clause: the effect on latency; a window of
   30 took the median latency from 105 to 275 s, EVIDENCE row 275, and the spread between runs stays).
2. Take turns by the payers' accounts, read from the blocks: the party that paid longest ago goes first.
   *Recorded:* lez/updater/src/ledger.rs, `messages_to`: a backend gives the other parties' messages, not who paid for
   them, so each backend would have to say more. An account costs nothing to make, so a party could hold several places
   in such an order; and what an updater knows of itself is enough between two and close among more.
3. Take turns by what an updater knows of itself, whether the instance's last job was its own, and draw each wait from
   its own hash as before. *Ruled out:* RFP-021 R.9: built first, and dropped the same day. Two updaters alternate, but
   among three the two that did not pay last draw from a shorter range than before and meet in one block once in four
   `Open`s at `W` = 8; and A3's in-process gate, whose adversary often leaves both honest updaters in that place, gave
   refused over applied gas between 0.079 and 0.099 on five draws, close to its limit of 0.10.
4. As 3, but take the wait from the instance's own count of the jobs it has applied.

## Decision

The fourth (`Updater::place`, `Updater::defer`). An instance counts the jobs applied to it (`InstanceState.applied`), and
one party finishes each. So the number of jobs others have finished since an updater's own last one is known to it from
the chain, and no two updaters have the same number. The window's first part, `F` = `W/2 + 1` blocks from where the
`Open` was found due, is for the updaters that did not finish the last job; the rest is for the one that did:

| Step | Who | Wait at `W` = 8 (`F` = 5) |
|---|---|---|
| `Open` | an updater since whose last job others have finished `n`, `0 < n < F` | `(H(state) - n) mod F`: 0–4 blocks, another one for every `n` |
| `Open` | an updater that has finished none, or none in the last `F` jobs | 0–4 blocks, drawn from its own hash |
| `Open` | the updater that finished the last job | 6 or 7 blocks |
| a later step of a job | the updater that sent the job's last step | none |
| a later step of a job | anyone else | 6 or 7 blocks |
| `Init` and its job's steps | anyone | 0–7 blocks, drawn, as before |

`H(state)` is the hash of the instance's state, the same for all, so who goes first changes from job to job. The second
part starts with the reading at which the first is over and adds at least one block, so an `Open` of the first part is in
a published block before one of the second is considered (ADR 0077 reads it), even where one reading brings several
blocks. An updater remembers the count after its last job, and how many of its own came in a row, across restarts
(`state_dir/<chain>/last-job.txt`). After `ALONE_AFTER` = 8 of its own jobs in a row it takes itself for alone and opens
in the first part, until another party's job moves the instance.

## Rationale and trade-offs

- **Cost.** Two updaters at work open one job each in turn, whatever the speed at which each reads the chain, and each
  pays for whole jobs. Among more, nobody pays for two jobs in a row, and as a rule the one that paid longest ago goes
  first.
- **Gas.** Two updaters that have each finished a job do not open one in the same block, while neither has been left out
  for `F` jobs. So with a window of four blocks per operator, two or more send an `Open` into one block at most about once in
  a hundred jobs (`bench/perf/turn_ties.py`), and a test holds three, four and five updaters to it (`turns.rs`). What
  another party sends out of turn (A3's adversary) still costs an honest step now and then: that is the contention left.
- **Latency.** A job no longer waits between its steps. With two updaters the first `Open` waits 2.0 blocks on average at
  `W` = 8, against 2.2 before; a lone one's 2.0 after its first eight jobs, against 3.5.
- **A party that stops** costs the others the first part of a window for the job it left, and for each of its turns until
  the one that steps in takes itself for alone.
- **What a party can still do.** One that never waits (A3's adversary) opens every job it wants to and pays for it. One
  that opens jobs and leaves them has the others finish them, as before, the first part of a window later. Everyone can
  compute the order, and anyone could always send at once, so knowing it gives nobody more. The bounds on how long one
  state of the instance can hold an updater stand: no turn became longer.
- An updater that reads the chain less often than once in `F` blocks still notices its turn late and pays less.

## Sources

- lez/updater/src/updater.rs (`Place`, `Turn`, `first_part`, `place`, `defer`, `finished`, `ALONE_AFTER`)
- lez/updater/tests/turns.rs (the tests from `drive` on), lez/updater/tests/recorded.rs
- lez/results/perf-gate-sequencer-v041.md (EVIDENCE row 361)
