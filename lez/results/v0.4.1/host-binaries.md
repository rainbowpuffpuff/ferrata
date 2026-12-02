# The v0.4.1 host binaries `ferrata-day1` and `ferrata-updater`: what built them

[`host-binaries.sha256`](host-binaries.sha256) (`sha256sum` format, by file name) holds the sha256 of the two binaries
of `lez/updater/sequencer` (`[[bin]]` `ferrata-day1`, `ferrata-updater`). They were built on 2 December 2026, 08:59-09:02Z,
on the build machine, by the `hosts` step of
[`cli/results/v041-box-builds-1/build.sh`](../../../cli/results/v041-box-builds-1/build.sh): `lez/scripts/lez-select.sh
v0.4.1` in the unpacked tree of `lez-041` at `6bd166a3`, then `cargo build --locked --release` in
`lez/updater/sequencer`, with LEZ v0.4.1 (`34782113`) beside it. The same run built the clients' tools; its record,
[`cli/results/v041-box-builds-1/`](../../../cli/results/v041-box-builds-1/README.md), holds the step's log
(`logs/hosts.log`) and the sha256s again (`logs/info.log`). This file and that record's `SHA256SUMS` are the two
records the v0.4.1 host gate (`deploy/testnet/v040-gates.py --tag v0.4.1`, `V041_HOST_RECORDS`) reads.

The file holds two builds' sha256s: the first two lines are `v041-box-builds-1`'s (at `6bd166a3`); the last two are
[`v041-box-builds-2`](../../../cli/results/v041-box-builds-2/README.md)'s (at `c560f548`, 2 December 2026,
09:38-09:41Z), whose tree has the zone pin written into LEZ's wallet config. The v0.4.1 host gate and
`provision.sh`'s `install_host_art` take the last clients' record alone (a later build supersedes an earlier one, as
v0.4.0's path takes `v040-box-builds-5`), and from this file only the lines that record's `logs/info.log` names:
today `-2`'s. `-1`'s stay as history.
