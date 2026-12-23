# The in-process gate's records before ADR 0078

What `lez/updater/tests/recorded.rs` wrote with the updater whose every step waited a share of the whole window (ADR 0049), on
LEZ v0.4.0-rc1's state machine, on 27 November 2026: `gate.txt` (commit `39a87ce4`), `gate-overlap.txt` (`e5780de4`),
`gate-polls.txt` (`a4a190bb`) and `gate-copies.txt` (`5c512376`). EVIDENCE rows 200, 276 and 295 and ADRs 0047 and 0049 quote
them. The files of the same names in [`..`](..) are what those tests write now, with the updater that finished the last job
letting the others open the next ([ADR 0078](../../../../docs/decisions/0078-the-updater-that-paid-last-goes-last.md)).

The seven others (`gate-seed-*.txt`, `gate-salt-*.txt`, `gate-no-adversary.txt`) are the gate's runs of 11 and 12 November
2026 over the 58 updates recorded then: other orders of each block's transactions, other draws of the waits, and the two
honest updaters without the adversary. [`../../README.md`](../../README.md) tabulates them.
