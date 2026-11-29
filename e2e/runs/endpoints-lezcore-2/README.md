# endpoints-lezcore-2: scenario Z's second live run, every switch through lez_core taken (29 November 2026)

`U9_COMMIT=fbb92b08 U9_LEZCORE=<lez_core with both patches> e2e/endpoints/run.sh live lezcore-2` on a 20-core desktop:
`lez_core` with both patches (`cd2c8199…`) and the module at `fbb92b08` (`34fde896…`, it saves and closes `lez_core`'s
wallet before opening it on the copy naming the new sequencer). Kept as the record of what the next run fixed.

**The view's test passed, 4 of 4 run** (`test_1_local`, `test_3_lezcore`), and the switches through `lez_core` all took.
**Scenario Z passed 10 of 13** ([`lezcore/checks.txt`](lezcore/checks.txt)): its three registry checks failed, "got
[true none no]": on the chain service's Ethereum path the registry's reply carried no `lez_read_via`, although its LEZ
states had been read again through `lez_core` and compared (the same run's `lez_report`: every read answered, none
differing, [`lezcore/lez-report.json`](lezcore/lez-report.json)). Only the `eth_rpc_module` path's reply said so.

Fixed after this run (`e3e1c38e`): the registry says where its LEZ states were read on both paths. Next:
[`endpoints-lezcore-5`](../endpoints-lezcore-5/README.md) (13 of 13).

The view's screenshots of this run are not kept (those of [`endpoints-lezcore-5`](../endpoints-lezcore-5/README.md) are).
