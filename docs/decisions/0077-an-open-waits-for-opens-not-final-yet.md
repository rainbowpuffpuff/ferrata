# ADR 0077: An updater's `Open` waits for another party's `Open` in a block that is not final yet

- **Date:** 23 December 2026
- **Status:** accepted; built and tested, in process and in the runs of EVIDENCE row 361 on a LEZ v0.4.1 sequencer
- **Requirements:** RFP-021 R.9

## Context

RFP-021 R.9: the updater "checks whether an update is still needed immediately before submitting, and does not submit one
another party has already applied". The sequencer backend reads the chain as of the last block final on Bedrock, about a
block behind the newest one on a local zone. For the steps of a job both parties know, that is no gap: each read is also
compared with the account the sequencer serves, and an account a newer block changed fails to read, so nothing is sent.
A job the updater does not know yet is one: beacon nodes serve different copies of an update, another party's job for a
copy is learned from its `Open` once the block is final (ADR 0049), and until then the updater could open a second job
for the same update. In run G23, where the two daemons were served different copies of every update, 4 of 10 abandoned
jobs were opened after the other's `Open` had been published (0.017 of the completed jobs' gas; EVIDENCE row 295).

## Options considered

1. Leave it: the waste is small, and contention within one block costs more. *Ruled out:* RFP-021 R.9 (its first sentence
   has no such exception, and a read of the newest block settles it).
2. Follow the sequencer's newest block instead of the last final one (`follow_head`), as the updater does on LEZ's public
   testnet, where a block is final only after about 7.8 hours: there the reads have no gap, and a block the sequencer
   replaces is undone. Kept for that case; where blocks are final within seconds, following the final ones never has to
   undo any. *Recorded:* docs/decisions/0069-follow-the-public-testnet-head-and-point-reviewers-to-its-run.md
3. Read the blocks after the last final one just before an `Open` is sent, and send nothing while they hold another
   `Open` of this instance.

## Decision

The third (`Ledger::messages_ahead`, `Updater::opens_ahead`). When an `Open`'s turn has come and no open job leads, the
updater reads the blocks published after its last final one. If they hold an applied `Open` of this instance whose update
still moves the store, it sends nothing; once the block is final, ADR 0049 learns the job, and join or wait (ADR 0047)
joins it or waits for it. The wait counts in join or wait's bound on one state of the instance
(`JOIN_WAIT_CAP × join_wait_rounds` blocks), and when it ends with nothing to join, the step's turn starts again, as after
any other wait. `join_wait_rounds = 0` turns it off with the rest.

## Rationale and trade-offs

What is left is contention: an `Open` in the block being built cannot be read by anyone but the sequencer. The check costs
two requests for each `Open` whose turn has come, and none in other rounds. A party that pays for an `Open` in every block
holds an honest updater no longer than its open jobs already could (36 blocks at window 1, 78 at window 8), once on each
state of the instance. If the newer blocks cannot be read, the updater sends on what the final ones show, as before, and
logs it: a gateway without `getBlockRange` must not stop it.

## Sources

- lez/updater/src/updater.rs (`join_or_wait`, `opens_ahead`), lez/updater/src/ledger.rs (`messages_ahead`), lez/updater/sequencer/src/ledger.rs, lez/live/driver/src/live.rs (`blocks_ahead`)
- lez/updater/tests/copies.rs (`an_open_in_a_block_not_final_yet_is_waited_for_and_joined` and the two after it)
- lez/results/perf-gate-sequencer-r910.md (run G23)
