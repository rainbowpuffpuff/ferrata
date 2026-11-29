# endpoints-lezcore-5: the mini-app's view switches the LEZ sequencer through Logos Core's `lez_core` (RFP-022 U.9), 29 November 2026

`U9_COMMIT=21f9edbd U9_LEZCORE=<lez_core with both patches> e2e/endpoints/run.sh live lezcore-5` (no `U9_PUBLIC`: no
public network), on a 20-core desktop, after the packages of
[`modules/results/lez-core-v04-2026-11-29/`](../../../modules/results/lez-core-v04-2026-11-29/README.md) ("Attempt 4"):
`lez_core` `cc73ebf` with both our patches (sha256 `cd2c8199…`, [`lezcore/lez_core-lgx-sha256.txt`](lezcore/lez_core-lgx-sha256.txt)),
`ferrata_bridge_module` at `21f9edbd` (`2a553f7f…`), Logos's `eth_rpc_module` `6965f32` with our compile patch
(`5431b618…`), logosctl `pre-release-66d098d`, anvil 1.3.6 ([`versions.txt`](versions.txt)). Every artefact the run
used was hashed when it started ([`artefacts-sha256.txt`](artefacts-sha256.txt): the packages, `seqnet-chain`,
`crown-driver`, the view's runner `6dd8cd34…`, the crown-live-3 bundle `0013bab1…`, the bridge program `a17854cc…`). The Qt Quick Test runner was built
with nixpkgs' Qt 6.12.0 (the desktop has Qt 6.11.2 without its development files). Read [`summary.md`](summary.md)
and [`lezcore/checks.txt`](lezcore/checks.txt) first.

**Result: the view's test passed, 4 of 4 run** (`qmltest.txt`: initTestCase, `test_1_local`, `test_3_lezcore`,
cleanupTestCase; `test_2_live` skipped by design without `U9_PUBLIC`), **and scenario Z passed 13 of 13**.

The zone: four LEZ v0.4.0-rc1 sequencers on one Logos Blockchain node, the bridge program of this tree
(`ferrata_bridge_lezfee`, sha256 `a17854cc…`), the stand-in light client bootstrapped at slot 11,681,856 (a recent
one, `CROWN_STAND_IN_SLOT`, [`run.log`](run.log)); the vault on anvil (chain 11155111) and the operator's `Init`,
`Register ETH` and `ImportRoot` applied in LEZ blocks 29, 30 and 31 ([`operator-steps.json`](operator-steps.json));
a fork of that anvil on port 8546.

| What | Where | Result |
|---|---|---|
| Scenario L: the view's "Apply and test" through the chain service | `qmltest.txt` `test_1_local`, [`summary.md`](summary.md) calls 1-6 | both endpoints switched, then the sequencer alone; refused with both kept: a closed sequencer port, a closed Ethereum port, a pair of which one is bad |
| Scenario Z, the view: the session's LEZ through `lez_core` (`wallet lez`), then "Apply and test" to sequencers 1 and 2, a closed port, back to 0 | `qmltest.txt` `test_3_lezcore`, calls 7-10, screenshots 10-13 | the chain service's sequencer and `lez_core`'s wallet switched together each time (the view reads both back: `info`'s `lez_core` field); the closed port refused, both kept on sequencer 2 |
| Scenario Z, the shell: the same calls, each switch followed by the registry read through `lez_core` | [`lezcore/checks.txt`](lezcore/checks.txt), [`lezcore/calls.jsonl`](lezcore/calls.jsonl) | 13 of 13: after each switch `lez_core`'s wallet names the new sequencer and reads a block through it; the registry's LEZ states read again through `lez_core` on each sequencer, all answered and equal to the chain service's |
| `lez_core`'s own record of the switches | [`lezcore/lez-report.json`](lezcore/lez-report.json) | three switches (to 19301, 19302, back to 19300), each `get_sequencer_addr`, `save`, `close`, `open` (the copy naming the new sequencer), `get_sequencer_addr`, `get_current_block_height` (head 32 each); 12 reads, 12 equal, 0 failed through `lez_core` |

## Stand-ins and limits, named

- The view runs in a Qt Quick Test runner over a headless Logos Core, not inside Basecamp (no sandbox, no 20 s cut of
  a call: a slow reopen can read "Not switched" in Basecamp while it completes, known limit #4 of the t-mod report).
- The chain service (`seqnet-chain`) still holds the session's other LEZ connection (the zone's history) and its
  Ethereum RPC on this path; `lez_core`'s wallet is switched with it. The Ethereum RPC through `eth_rpc_module` with
  public Sepolia RPCs is row 234's record (`endpoints-2`'s scenario E needs `U9_PUBLIC=1`, not run here).
- The view's line naming who holds each endpoint still says "the chain service" for the LEZ sequencer
  (screenshots 11-13); the switch itself moved `lez_core`'s wallet too, as `info` and the checks read.
- The packages are of this branch at `21f9edbd`; `lez_core` carries our two patches (neither is merged upstream).

## The runs before this one

- `endpoints-lezcore-4` (at `7e74db76`, the module before `wallet lez` closed an open wallet first): 4 of 4 and 13 of
  13 too; not kept.
- [`endpoints-lezcore-3`](../endpoints-lezcore-3/README.md) (at `e3e1c38e`): 4 of 4 and 13 of 13, but its
  `versions.txt` lost the runner's and the services' hashes (an independent review's finding; fixed in `7e74db76`).

- [`endpoints-lezcore-1`](../endpoints-lezcore-1/README.md): refused at every switch, `lez_core` answering `open` with
  99 over the wallet it had open; led to the `close` patch and the module's save, close and open.
- [`endpoints-lezcore-2`](../endpoints-lezcore-2/README.md): the switches through `lez_core` all took (the view's test
  passed), scenario Z 10 of 13: the registry's reply on this path did not say its LEZ states were read through
  `lez_core` (they were; its `lez_report` showed them), fixed in `e3e1c38e`.
