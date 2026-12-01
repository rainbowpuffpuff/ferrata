# ADR 0067: LEZ v0.4.1 is a selector tag of v0.4.0's generation; v0.4.0 and rc3 stay as they are

- **Date:** 1 December 2026
- **Status:** accepted; building (docs/port-v0.4.1.md gives each part's status)
- **Requirements:** RFP-021 F.7, S.1; RFP-022 F.7 (the LEZ release the programs run on)

## Context

LEZ v0.4.1 (`34782113`, 30 November 2026) followed v0.4.0 by three days. It binds every signature to the zone a chain
runs in and gives each genesis a salt (LEZ #1168), keys the note keystream to the post-state commitment, caps a
deployed program's loadable segments and memory and refuses small-order stake keys (#1165), and moves to Logos
Blockchain 0.4.0 and zone-sdk v0.2.1 (#1160, #1174). Its RISC Zero pins are v0.4.0's. Ferrata's test network runs
v0.4.0-rc3; the repository commits v0.4.0-rc1; the v0.4.0 port is selectable and gated in CI, with records and proofs
of its own (ADR 0063: the v0.4.0 checkpoint programs and `FerrataVaultV040`).

## Options considered

1. Replace the v0.4.0 port by v0.4.1 (one tag, `lez-040` meaning v0.4.1). The v0.4.0 records, CI runs of record and
   image ids would stop describing what the selector builds; every v0.4.0 row would need new evidence at once.
   *Reconstructed for contrast*
2. A new tag beside v0.4.0, `lez-select.sh v0.4.1` with a feature `lez-041` that implies `lez-040`, so that only the
   calls whose API differs (the zone a signer signs for, `WalletSequencerClient::get_zone_id`, the keystream's key)
   branch, and v0.4.0's builds, ids and records stay what they are.
3. Follow v0.4.1 only in the scripts (zone, bundle) and leave the Rust crates on v0.4.0. The drivers and the harness
   do not compile against v0.4.1 without the zone, so nothing Ferrata signs would run on a v0.4.1 zone.
   *Reconstructed for contrast*

## Decision

Option 2. v0.4.1 shares v0.4.0's RISC Zero pins, loader path, guest twins (`*_lez040.rs`), moved messages guests and,
in the zone scripts, its generation (`zl_is_v040`). Its lockfile patch moves only what v0.4.1 changed (the drivers'
Logos Blockchain and zone-sdk). The checkpoint's LEZ block parser is the v0.4.0 one: v0.4.1 changes no inscribed
layout that it reads, so the v0.4.0 checkpoint programs and `FerrataVaultV040`'s pins carry over, to be shown by a
round trip over a v0.4.1 zone's blocks (docs/port-v0.4.1.md C10). v0.4.1's CI jobs are informational until GitHub
runs them.

## Consequences

- A v0.4.0 build's signature is refused on a v0.4.1 network and the other way round; the clients tell the two apart by
  `getZoneId`, which only v0.4.1 serves.
- Recorded figures on v0.4.0 stay v0.4.0's; v0.4.1's are recorded separately (`lez/results/v0.4.1/`, `e2e/runs/*v041*`).
- The test network is not redeployed by this decision; a v0.4.1 redeploy is the owner's, as v0.4.0's is.
