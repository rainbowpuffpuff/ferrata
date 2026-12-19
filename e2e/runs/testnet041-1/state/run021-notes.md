# run-021 on LEZ's public testnet: the operator's notes

## 18 December 2026: a head rewind in the first session, and a manual re-seed of the daemon's follower

- 20:46:00Z `run-021.sh start` (kit commit 7d1b455b). Stage (a), the program, in blocks 22180-22192; stage (b), `Init`,
  in block 22195 at 21:05:32Z. The daemon's first session started then; its two adoption parts were applied in blocks
  22196 and 22200 (21:06:15Z, 21:10:28Z).
- From 21:15:43Z the daemon's follower refused every new block: `block 22204: Broken chain link: expected prev
  2106dbe8…, got 00842cd1…` (`state/daemon/daemon.log`, 32 rounds). The sequencer had replaced block 22203, which the
  follower had already applied in follow-head mode: a head rewind. The follower had no way back, and it saved its
  state, orphaned block included, every round, so a restarted session would have refused the same block.
- Both adoption transactions stayed where they were: `getTransaction` at 21:20Z still served them in blocks 22196 and
  22200 (`out/run021/raw/rewind/`). Nothing the run sent was lost.
- 21:22:13Z: `run-021.sh stop` and the start process stopped (the session line of `first-1` was never written).
  The daemon's `follower.borsh` and `blocks.borsh` were moved to `state/daemon/orphaned-22203/` and replaced by copies of
  the tools' follower (`state/ledger`, saved at 21:05Z after `Init` in block 22195, before the rewind): the same seeding
  `day1.sh` `daemon_start` does when a daemon first starts. The daemon's manifest and keys were kept as they were.
- 21:22:33Z `run-021.sh start` again (the same command): stages (a) and (b) are recorded and were not repeated; the
  first session started again at 21:23:04Z, and the daemon followed the new chain from block 22195 to 22213 in 4.6 s.
- The fix in the tools: in follow-head mode a follower now keeps earlier states and, when the sequencer replaces blocks
  it applied, goes back to the newest one on the new chain and follows that (`lez/live/driver/src/live.rs`
  `Live::rewind`, rehearsed on a local zone made to rewind: `lez/testnet04/rehearse-021.sh` `REHEARSAL_REWIND_SLOT`).

## 18 December 2026, 22:57Z: the run moved to the fixed kit, between sessions

- The fix was rehearsed in rehearsal 7 (commit 03cda2cc, tools ferrata-day1 f47f22ca…, ferrata-updater b8bd1185…), on a
  local LEZ v0.4.1 zone made to rewind 23 s into day one's first session: blocks 18 to 20 replaced, the zone put back to
  block 17. The daemon's follower went back to its state at block 3 and followed the new chain (its `rewinds.tsv`), and
  the run went on: 23 transactions, none moved; a stop and resume and a sequencer restart besides; 24 of 24 checks
  (`e2e/runs/testnet041-rehearsal-7`, `out/run021/raw/check-rehearsal-7.txt`).
- 22:57:05Z `out/run021/redeploy-run021.sh 99e029cb…`: `run-021.sh stop` (no session in hand; both tmux jobs ended);
  `STATE/kit` (7d1b455b) set aside as `STATE/kit-7d1b455b-20261218T225735Z`; `run-021.sh start` from a clean clone of
  99e029cb froze the new kit (the same tools as rehearsal 7; 99e029cb differs from 03cda2cc only in `record021.py`,
  which names every kit and these notes' headings). Nothing was repeated; verify 15 of 15; both tmux jobs started again
  at 22:58:20Z on their schedule (slots from 21:49:14Z).
