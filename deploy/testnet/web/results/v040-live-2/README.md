# The web clients against LEZ v0.4.0's own sequencer, again: the explorer's v0.4.0 programs and no dead letters (28 Nov 2026)

**Run:** `cli/v040/live-web.sh BUNDLE deploy/testnet/web/results/v040-live-2` on a laptop, 28 November 2026,
11:50–11:52 UTC ([`logs/live-web.log`](logs/live-web.log), [`summary.json`](summary.json)), as
[`v040-live-1`](../v040-live-1/README.md) (the same sequencer binary, `8dce25a8…`, the same four steps), from branch
`lez-040r-clients` after 2a751627 (the explorer follows LEZ v0.4.0's built-in programs) and 3dcd6b71.

| Step | Result |
|---|---|
| live040.mjs: three transfers by the wallet's codec and network layer | all applied ([`run/facts.json`](run/facts.json), [`run/blocks/`](run/blocks/)) |
| lez-read | head and the three blocks decoded as v0.4.0 |
| the explorer in headless Chromium on the live sequencer | **16 of 16** ([`explorer/record.json`](explorer/record.json)): the 15 checks of v040-live-1 and the registry's built-in programs, which are LEZ v0.4.0's own (native token, program loader, system upgrader, clock, fee, bridge, sequencer stake, signature; none of the cross-zone programs, bridge lock or wrapped token v0.4.0 removed); its RPC log ([`explorer/replay040.log`](explorer/replay040.log)) holds no `getCrossZoneDeadLetters` call (v040-live-1's, before the change, holds two) |
| the wallet page in headless Chromium on the live sequencer | **17 of 17** ([`page/record.json`](page/record.json)), as in v040-live-1 |

Edited after the run (review, round 1): `page/record.json`'s `browser_tmp.path`, the `/proc/PID/fd/N` path Chromium's
sockets went through, without its process id (`/proc/<pid>/fd/<n>`), which the scrub did not then refuse;
v040_page.py no longer records it and `scripts/scrub_records.py` refuses such paths.
