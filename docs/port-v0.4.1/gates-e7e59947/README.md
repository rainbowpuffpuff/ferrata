# The v0.4.1 redeploy's gates with every staged folder, on the build machine (2 December 2026): all 13 pass

**What ran:** V041-REDEPLOY.md §2.0's command, in a clean worktree of `lez-041` at `e7e59947` on the build machine,
2 December 2026, 10:46Z:

    python3 -I deploy/testnet/v040-gates.py --tag v0.4.1 --programs PROGRAMS --art ART --bridge-bin BRIDGE_BIN \
      --programs31 P31 --web WEB_TGZ

It exited 0 with `all gates pass`: 13 of 13 PASS ([`gates.txt`](gates.txt), the run's output unchanged). The sha256
of every staged file is in [`staged.sha256`](staged.sha256), by folder. Nothing was sent anywhere: the gates read the
tree and the staged files only.

**The staged folders, and where each file came from (all v0.4.1 builds of this machine, except where named):**

| Folder | Files | Source |
|---|---|---|
| PROGRAMS | the seven site programs and `SHA256SUMS` | the v0.4.1 guest build recorded in [`lez/results/v0.4.1/`](../../../lez/results/v0.4.1/image-ids.md) (`lez/scripts/guest-ids.sh --tag v0.4.1` at `26b26e3e`): each sha256 is `ids-v0.4.1.tsv`'s |
| ART | `ferrata`, `ferrata-relayer`, `ferrata-gasdrop`, `seqnet-fund`, `attest-monitor`, `ferrata-day1`, `ferrata-updater`; `gasdrop.bin` | the second box build [`cli/results/v041-box-builds-2/`](../../../cli/results/v041-box-builds-2/README.md) (the last record, which the gate takes; its tree has the zone pin in LEZ's wallet config) and `lez/results/v0.4.1/host-binaries.sha256`; `gasdrop.bin` is gasdrop_31 (sha256 `b0a7dab9…`, `docs/image-ids.md`), the v0.4.0 redeploy's staged copy, unchanged by the port (this machine's own bridge-guest build did not reproduce the recorded binary) |
| BRIDGE_BIN | `ferrata-relayer`, `monitor`, `crown-driver`, `realblocks-crown`, `ferrata_attestor` | the relayer from the same box build (a v0.4.1 build, as V041-REDEPLOY.md §2.3 asks); `monitor` from `monitor/`'s release build at `6bd166a3` ([`logs/monitor-build.log`](logs/monitor-build.log), cargo's output; its sha256 is `staged.sha256`'s `7c143409…`; no LEZ dependency — V041-REDEPLOY.md §2.3 has the redeploy stage the v0.4.0 redeploy's `monitor`, the gate checks only that it is an ELF file); `crown-driver` the v0.4.1 build the round trip `e2e/runs/zone-bridge-v041/` ran (its `logs/zone-bridge.log` names the sha256 `aee864e1…`); `ferrata_attestor` checkpoint/'s `lez-0-4-0` build from that round trip (no committed record names its sha256: the operator pins it in `FERRATA_BRIDGE_PINS`); `realblocks-crown` the chain build, `FERRATA_LEZ_TAG=v0.4.0 deploy/testnet/checkpoint-chain/build.sh` at `8a3b4d6d` ([`logs/realblocks-chain-build.log`](logs/realblocks-chain-build.log): its `chained` tests, 3 passed; layout v0.4.0) |
| P31 | `checkpoint_b_lez040.bin`, `checkpoint_lez040.bin`, `release.bin` | the recorded post-F-1 builds the v0.4.1 round trip ran (their sha256s are the records') |
| WEB_TGZ | `web.tar.gz` | `python3 -I deploy/testnet/pack-web.py TREE` of the same worktree |

Earlier runs: at `8a3b4d6d` with the first box build's binaries, the first failed one gate, `bridge-binaries`
("realblocks-crown is not the chain build ferrata-bridge-checkpoint needs"), because the round trip's plain build of
the tool had been staged; with the chain build staged, the second passed all 13. With the second box build's binaries,
runs at `6154f1ed`, `1e4b3dfa` and this one at `e7e59947` (whose host gate takes the last box record alone) passed all 13
on the same staged files.

**What this does not show:** the owner's redeploy stages its own artifacts and runs the same command on them (§2.0).
`install-bridge.sh` takes the operator's own pins file for the bridge binaries on v0.4.1 (`FERRATA_BRIDGE_PINS`). No v0.4.1
CI job has run on GitHub yet. The gates read the working tree: this run's tree was the clean worktree of `e7e59947`.

**Do they run on the host?** The host is Ubuntu 24.04 (`deploy/testnet/stack.yaml`: glibc 2.39, GCC 14's libstdc++).
The newest symbol versions the staged binaries need (`objdump -T`) are `GLIBC_2.39` (every binary but
`realblocks-crown`, which needs `GLIBC_2.34`) and `GLIBCXX_3.4.30` (the tools that link C++: ferrata, ferrata-relayer,
ferrata-gasdrop, seqnet-fund, ferrata-day1, ferrata-updater and crown-driver), both within the host's. V041-REDEPLOY.md
§2.2 now prints each staged binary's newest `GLIBC_` symbol.
