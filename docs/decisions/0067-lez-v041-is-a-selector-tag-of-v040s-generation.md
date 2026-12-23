# ADR 0067: LEZ v0.4.1 is a selector tag of v0.4.0's generation; v0.4.0 and rc3 stay as they are

- **Date:** 1 December 2026
- **Status:** accepted; built, on LEZ's public testnet (v0.4.1) since 18 December 2026, its CI jobs gating since 23 December (docs/port-v0.4.1.md gives each part's status)
- **Requirements:** RFP-021 F.7, S.1; RFP-022 F.7 (the LEZ release the programs run on)

## Context

LEZ v0.4.1 (`34782113`, 30 November 2026) followed v0.4.0 by three days. It binds every signature to the zone a chain
runs in and gives each genesis a salt (LEZ #1168), keys the note keystream to the post-state commitment, caps a
deployed program's loadable segments and memory and refuses small-order stake keys (#1165), and moves to Logos
Blockchain 0.4.0 and zone-sdk v0.2.1 (#1160, #1174). Its RISC Zero pins are v0.4.0's. Ferrata's test network runs
v0.4.0-rc3; the repository commits v0.4.0-rc1; the v0.4.0 port is selectable and gated in CI, with records and proofs
of its own (ADR 0063: the v0.4.0 checkpoint programs and `FerrataVaultV040`). The decision was taken when the port
started, on the day this record was written.

## Options considered

1. Replace the v0.4.0 port by v0.4.1 (one tag, `lez-040` meaning v0.4.1). *Reconstructed for contrast*. The v0.4.0
   records, CI runs of record and image ids would stop describing what the selector builds, and every v0.4.0 row would
   need new evidence at once.
2. Follow v0.4.1 only in the scripts (zone, bundle) and leave the Rust crates on v0.4.0. *Reconstructed for contrast*.
   The drivers and the harness do not compile against v0.4.1 without the zone, so nothing Ferrata signs would run on
   a v0.4.1 zone.
3. A new tag beside v0.4.0, `lez-select.sh v0.4.1` with a feature `lez-041` that implies `lez-040`, so that only the
   calls whose API differs (the zone a signer signs for, `WalletSequencerClient::get_zone_id`, the keystream's key)
   differ under the new feature, and v0.4.0's builds, ids and records stay what they are.

## Decision

The third. v0.4.1 shares v0.4.0's RISC Zero pins, loader path, guest twins (`main_lez040.rs`, `lib_lez040.rs`), moved
messages guests and, in the zone scripts, its generation (`zl_is_v040plus`; `zl_is_v040` stays v0.4.0 alone). Its
lockfile patch moves only what v0.4.1 changed (the drivers' Logos Blockchain and zone-sdk). The checkpoint's LEZ block
parser is the v0.4.0 one: no change to an inscribed layout that it reads is known (LEZ v0.4.1's diff touches none), so
the v0.4.0 checkpoint programs and `FerrataVaultV040`'s pins carry over, as the round trip over a v0.4.1 zone's blocks
shows (e2e/runs/zone-bridge-v041/, docs/port-v0.4.1.md C10). v0.4.1's CI jobs are informational until GitHub runs them
(they gate since 23 December 2026).

## Rationale and trade-offs

A tag beside v0.4.0 keeps every v0.4.0 claim true as it was recorded: the v0.4.0 builds, image ids, CI runs of record
and proofs describe the same inputs, and the checks that hold them (`lez040-image-ids` among them, which accepts the
selector's v0.4.1 edits only as an exact list whose v0.4.0 answers are unchanged) keep passing; `lez040-ci-gates` is the
exception by design (ADR 0065): the port edits files the v0.4.0 jobs read, so their gate waits for GitHub runs of record
of the merged tree. v0.4.1's own figures are recorded apart (`lez/results/v0.4.1/`, and the runs on v0.4.1 under
`e2e/runs/` with `v041` in their names), so neither tag's evidence borrows from the other's.

The cost is a second build of everything that touches LEZ (guests with new image ids, the drivers, the CLI), a second
set of CI jobs, and twins that must stay in step. A v0.4.0 build's signature is refused on a v0.4.1 network and the
other way round; the clients tell the two apart by `getZoneId`, which only v0.4.1 serves. The test network is not
redeployed by this decision; a v0.4.1 redeploy is the owner's, as v0.4.0's is.

## Sources

- Commits `04852b86d` and `b0be228a6`; lez/scripts/lez-select.sh (the tag, its features, the patch's dry run)
- Commit `7a4a2088e`; lez/results/v0.4.1/image-ids.md (the v0.4.1 build's image ids and their check)
- Commit `8f1698418`; docs/port-v0.4.1.md (the catalogue of LEZ v0.4.1's changes and each part's status)
- docs/port-v0.4.1/lez-tags.json (LEZ v0.4.1's tag and commit; pull requests #1160, #1161, #1165, #1168, #1171, #1174)
