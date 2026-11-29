# endpoints-lezcore-1: scenario Z's first live run, refused at every switch (29 November 2026)

`U9_COMMIT=d35c9c64 U9_LEZCORE=<lez_core with our first patch> e2e/endpoints/run.sh live lezcore-1` on a 20-core
desktop, with the packages of [`modules/results/lez-core-v04-2026-11-29/`](../../../modules/results/lez-core-v04-2026-11-29/README.md)
(attempt 2: `lez_core` `6b898abb…`, the module `11e64b39…`). Kept as the record of what the next runs fixed.

The fresh stand-in checkpoint worked (`Init`, `Register ETH`, `ImportRoot` applied in blocks 27, 28, 29), and scenario
L passed (`test_1_local`). **`test_3_lezcore` failed and scenario Z passed 4 of 13** ([`lezcore/checks.txt`](lezcore/checks.txt)):
every switch was refused, "lez_core's wallet names http://127.0.0.1:19300/ after opening … not http://127.0.0.1:19301
(open answered 99)" ([`qmltest.txt`](qmltest.txt), [`lezcore/calls.jsonl`](lezcore/calls.jsonl)). `lez_core` `cc73ebf`
answers `open` with InternalError (99, "open: wallet is already open") while a wallet is open and has no `close`, so
the module's switch, opening the session's wallet again on a copy of its config naming the new sequencer, could never
take; the module refused and put both connections back each time, as it should (the checks that passed are those).
The native test's stand-in `lez_core` had let a second `open` replace the wallet.

Fixed after this run: [`modules/patches/lez_core-cc73ebf-close.patch`](../../../modules/patches/lez_core-cc73ebf-close.patch)
(`lez_core.close()`), the module saving and closing the wallet before opening the copy, the stand-in refusing as
`lez_core` does. Next: [`endpoints-lezcore-2`](../endpoints-lezcore-2/README.md), [`endpoints-lezcore-5`](../endpoints-lezcore-5/README.md).

The view's screenshots of this run are not kept (those of [`endpoints-lezcore-5`](../endpoints-lezcore-5/README.md) are).
