# The version matrix again, with the relayer's check moved first (28 Nov 2026)

**Run:** `cli/v040/version-matrix-live.sh cli/results/v040-version-matrix-2 V040_BUNDLE RC3_BUNDLE --bin v0.4.0=DIR`
on a laptop, 28 November 2026, 11:30–11:33 UTC ([`logs/matrix-live.log`](logs/matrix-live.log)), as
[`v040-version-matrix-1`](../v040-version-matrix-1/README.md) (the same networks: LEZ v0.4.0's own standalone sequencer,
a LEZ v0.4.0-rc3 zone on its Logos Blockchain node, nine stand-ins; the same clients), with one difference: `ferrata`
and `ferrata-relayer` are the v0.4.0 build of 59403b3e (the relayer reads the network's LEZ before its Ethereum
start-up), a debug build made on the laptop by `cli/v040/build.sh SRC test --test lez_version` (`NO_HARNESS=1`); the
seqnet tools are those of `v040-version-matrix-1`.

**120 pass, 0 fail, 166 skip** ([`matrix.md`](matrix.md), [`matrix.json`](matrix.json)). The relayer's nine stand-in
cells, skipped before, now pass: past the check on v0.4.0's two (it then stops at the closed Ethereum port), the exact
refusal on rc3's and the gateway's, and on the five unknown answers it stops as unknown; in every case
`getSequencerStatus` was the only method the stand-in received. Skipped as before: the release candidates' Rust builds
(no binaries) and every signing command against the real networks.
