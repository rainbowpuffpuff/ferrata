# The v0.4.0 host binaries `ferrata-day1` and `ferrata-updater`: what built them

[`host-binaries.sha256`](host-binaries.sha256) (`sha256sum` format, by file name) holds the sha256 of the two binaries
of `lez/updater/sequencer` (`[[bin]]` `ferrata-day1`, `ferrata-updater`) built on the build box on 28 November 2026,
about 07:58Z, from lez-040-core `ab7d51c4` after `lez/scripts/lez-select.sh v0.4.0`, with `cargo build --locked
--release` in `lez/updater/sequencer` (LEZ v0.4.0 `a255b42c`). They are the copies staged for the test network's v0.4.0
host: the zone piece's `deploy/testnet/v040-gates.py` (on lez-040r-zone, in this tree after the integration) has a gate
`host-binaries` that pins each staged tool to this record.

Between `ab7d51c4` and lez-040r-core's tip, what these binaries are built from (`lez/updater/sequencer`, its lockfile,
`lez/updater`, the live driver's modules it includes, `lez/wire`, `lez/bridge-wire`, `crates/ferrata-core`) differs only
in `day1.rs`'s test module (`#[cfg(test)]`, not in a release build). They were not rebuilt at the tip: whether a rebuild
gives the same bytes (paths, toolchain) is not shown here. The drivers built in the same job (crown, live) are not
listed: lez-040r-core changed their fake private sessions after `ab7d51c4` (8ac2eba1).
