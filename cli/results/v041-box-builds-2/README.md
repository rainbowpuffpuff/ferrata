# The clients' LEZ v0.4.1 builds from `c560f548` (2 December 2026): the second v0.4.1 box build

The same recipe as [`v041-box-builds-1`](../v041-box-builds-1/README.md) (this folder's [`build.sh`](build.sh) is
that script byte for byte, sha256 `dd73ecb9…48965`, the one [`logs/info.log`](logs/info.log) names), run on the same
machine in the same way. The tree is a later one: `lez-041` at `c560f548` (`git archive`, sha256
`c303efef9fdaf1f3d9dd6afca5d3db52b0458d6f7e05e55f5d44dd06b37b0920`). It has `79804459`, so a `FERRATA_ZONE_ID` pin is
written into LEZ's wallet config as its `zone_id`, and LEZ's wallet signs for the pinned zone at every signature. The
first build's tree (`6bd166a3`) predates that commit. The host gate takes the last record, so this one is the record a
v0.4.1 redeploy's `ferrata` is held to.

Built on 2 December 2026, 09:33-09:47Z: archive (exit 0), tools (244 s), monitor (58 s), hosts (174 s), stage, tests
(336 s: lib 119, `keys` 2, `lez_version` 4; the library's new `a_pinned_zone_is_written_into_the_wallet_configuration`
among them), info and checks, each exiting 0. [`logs/steps.txt`](logs/steps.txt) ends in `ALL PASSED`. The CLI and
`monitor/attest` built with `--locked`, from the v0.4.1 lockfiles that the first build resolved and that are committed
with it; the run left both files unchanged.

The seven tools' sha256s are in [`SHA256SUMS`](SHA256SUMS). `ferrata-day1`'s and `ferrata-updater`'s are appended to
[`../../../lez/results/v0.4.1/host-binaries.sha256`](../../../lez/results/v0.4.1/host-binaries.sha256), beside the first
build's; the gate and `install_host_art` take only this record's (the last), so `-1`'s binaries are no longer
accepted. The gate's record checks (steps, archive,
build.sh, C-8, the release-journal test) pass on this record:
`deploy/testnet/tests/test_v041_gates.py`'s `test_the_committed_records_pass_the_record_checks` runs them on every
committed v0.4.1 record.
