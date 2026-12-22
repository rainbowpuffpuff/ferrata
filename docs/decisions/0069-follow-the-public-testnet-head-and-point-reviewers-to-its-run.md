# ADR 0069: Follow LEZ's public testnet at its head, re-read each transaction once Finalized, and point reviewers to the public run

- **Date:** 18–22 December 2026
- **Status:** accepted; the light client, the bridge run and the return leg followed the head; the README's third link for reviewers is the public run's page since 22 December 2026
- **Requirements:** RFP-021 S.1, F.1; RFP-022 S.1

## Context

On LEZ's public testnet (LEZ v0.4.1), Bedrock marks a block Finalized about 7.8 h after the sequencer makes it. The
sequencer also replaces blocks at its head. The light client's follower recorded 8 head rewinds on 19 and 20 December
2026, each replacing one or two blocks it had applied. The return leg's Echo moved from block 23,614 to block 23,615. A run that waited for Finalized
blocks before each dependent step would wait about 7.8 h each time. A run that trusted the head alone could count a
transaction in a block the sequencer later replaced. Separately, the README's third link for reviewers pointed to the
testers' page of our own rc3 test network. On 22 December 2026 that page was still served, but the network's RPC did
not answer within 25 s.

## Options considered

1. Follow only Finalized blocks, waiting for Bedrock's finality before each dependent step.
   *Reconstructed for contrast*. Each of the run's dependent steps (the deploy, Init, the import, the claims, the
   burns, the Echo) would wait about 7.8 h.
2. Follow the head and trust it: count a transaction once at the head and never read it again.
   *Reconstructed for contrast*. A replaced block could drop or move a transaction the run had counted.
3. Keep the testers' page of our own rc3 test network as the reviewers' third link. *Reconstructed for contrast*. That
   network is ours, it runs LEZ v0.4.0-rc3, and its RPC did not answer on 22 December 2026.
4. Follow the head, go back when it rewinds, read each transaction again once its block is Finalized, and make the
   public run's page the reviewers' third link.

## Decision

The fourth. The run's tools count a transaction as settled once it is in a block at the sequencer's head. The follower
keeps states of its own chain. When the sequencer replaces blocks it has applied, the follower goes back to a kept
state on the new chain and follows that (lez/live/driver/src/live.rs). lez/testnet04/run-021.sh reads each
transaction's block again later. scripts/verify-testnet041.py reports a transaction whose block is not yet Finalized
as PENDING, not PASS. The README's four links for reviewers are the status, docs/VERIFY.md, docs/testnet041.md and
docs/EVIDENCE.md, in that order; scripts/check-guides.py holds them (its check 7).

## Rationale and trade-offs

Following the head lets a run go on at the sequencer's pace, a block about every 60 s, rather than 7.8 h behind it. A
head rewind costs a replay: the follower restores a kept state below the last block both chains share (at most 104
blocks below it in this run). The
later read at Finalized shows whether anything counted was lost. On 22 December 2026 all 190 recorded LEZ transactions
of the six records were in Finalized blocks with their recorded hashes (docs/testnet041.md). The trade-off: until its
block is Finalized, a transaction is counted on the sequencer's word, and a record written then can name a block that
later changes. The return leg's record says so for its Echo. The rc3 network is ours and runs a release candidate. The
public run is on a network Logos runs, and reviewers re-check it from public endpoints without a key. The README keeps
one line on the rc3 network, with its state.

## Sources

- e2e/runs/testnet041-1/README.md:3 (the follow-head mode; Bedrock's finality about 7.8 h behind)
- e2e/runs/testnet041-1/README.md:196-210 (the head rewinds and how the follower followed them)
- e2e/runs/testnet041-return-1/README.md:67 (the Echo moved one block)
- lez/live/driver/src/live.rs (the follower's kept states, `rewind_states`)
- scripts/verify-testnet041.py (PENDING until a block is Finalized)
- docs/testnet041.md (the six records; 190 of 190 recorded LEZ transactions Finalized on 22 December 2026)
- scripts/check-guides.py (check 7: the four links, `REVIEWER_TARGETS`)
- EVIDENCE rows 334, 336
