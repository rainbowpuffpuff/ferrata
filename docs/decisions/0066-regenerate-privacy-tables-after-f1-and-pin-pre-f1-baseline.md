# ADR 0066: Regenerate both privacy tables after F-1 and pin the pre-F-1 baseline for the historical real-proof record

- **Date:** 29 November 2026
- **Status:** accepted; the tables regenerated after F-1 (checked in GitHub CI at `8489a055`) and again after ADR 0064's library change (`b6c43b08`, not yet checked on GitHub at its inputs); the historical dev-mode record matches four hash-pinned pre-F-1 blobs
- **Requirements:** RFP-022 Priv.1, Priv.2, R.11

## Context

This record was written on 29 November 2026 from the commits, after the decisions were taken. F-1, recorded in ADR
0063, altered the shared `FerrataRegistry` library linked into both vault variants. Although its purpose was to bind
checkpoint fees to a prover only on v0.4.0, the library change reduced every privacy-suite deposit by 44 gas. Commit
`d7d8cdec` therefore regenerated both published dev-mode tables. The pre-F-1 real-proof record also contains a
dev-mode run. Commit `8489a055` first compared that old run after shifting its deposits by 44; a review found that
this could hide any other uniform 44-gas change, and commit `c91a1d3f` replaced the adjustment with a pinned
historical comparison.

## Options considered

1. Leave the published pre-F-1 deposit figures in place and describe the 44-gas difference only in prose.
   *Reconstructed for contrast*. New CI runs would disagree with their publication, making a routine gas comparison
   fail and leaving the current evidence tables stale.
2. Continue comparing the historical dev-mode run with current tables after subtracting exactly 44 gas from its
   deposits. *Recorded:* commit `8489a055`; commit `c91a1d3f` and scripts/verifylib/checks_privacy_real040.py explain
   why this adjustment was removed in favour of the original baseline.
3. Regenerate both current table sets after F-1, while comparing the historical dev-mode run byte for byte (apart
   from normalized proving times) with the exact pre-F-1 publication identified by commit and four content hashes.

## Decision

The third. At `37769a33`, `scripts/privacy/run.sh` regenerated `docs/privacy/generated/` for the release candidates
and `docs/privacy/generated-v0.4.0/` for v0.4.0 on the same desktop setup; `d7d8cdec` published the resulting 40
deposit figures in the two `results.json` files and the corresponding universe-A list in both summaries, each 44 gas
lower. Regeneration did not intentionally change `b6.md`, `fields.md`, or anything else except proving-time fields
that comparison check 5 normalizes. Both regenerated passes reported 33 of 33 checks, and GitHub's later privacy job
checked that v0.4.0 publication. ADR 0064's exits changed the same library again (three more external functions, three
bodies split into an external wrapper and a private part): every deposit 6 gas lower, every release 26 higher. Both
tables were regenerated the same way at `1c8408d2` and published by `b6c43b08` (exactly 44 integers changed in each
`results.json`, the rest proving times).

The pre-F-1 dev-mode record is not rewritten to look current. `lez040-privacy-real` reads its original four published
files from commit `37769a33` through git, requires their SHA-256 values to equal constants in the checker, and compares
the historical record with those bytes using check 5's established proving-time normalization. The post-F-1
publication of `d7d8cdec` was checked by GitHub's `ci-8489a055` privacy run; the one after ADR 0064 awaits a GitHub
run at its inputs (ADR 0065). Mutation tests cover a one-unit deposit
change, an old record shifted uniformly to the current tables' gas, and a changed pinned baseline.

## Rationale and trade-offs

Regeneration keeps the published baseline aligned with what current CI actually measures instead of leaving a known
systematic discrepancy for every reviewer to interpret. Keeping a distinct historical baseline preserves the meaning
of the old real-proof record. Most importantly, exact blobs do not assume that F-1's 44-gas delta is the only possible
change: the rejected offset method could conceal a second change of the same size in the opposite direction.

The costs are two regenerated evidence sets, hashes that must move only by a reviewed decision, and reliance on the
named historical commit remaining available to the checker. Proving-time normalization still applies, and this is a
comparison of published analysis artifacts, not a fresh real-proof run after F-1 or independent proof of every raw
private transaction. The current tables and historical record answer different questions and are deliberately not
merged into one mutable baseline.

## Sources

- Commit `d7d8cdec`; docs/privacy/generated/results.json, docs/privacy/generated/summary.md,
  docs/privacy/generated-v0.4.0/results.json and docs/privacy/generated-v0.4.0/summary.md (current post-F-1 tables)
- Commits `8489a055` and `c91a1d3f`; scripts/verifylib/checks_privacy_real040.py
  (`PRE_F1_DEV_COMMIT`, `PRE_F1_DEV_SHA256`, `_pre_f1_dev_files`, the final comparison policy)
- scripts/test_verify_privacy_real040.py (mutations of the old dev-mode record and pinned pre-F-1 baseline)
- docs/port-v0.4.0/privacy-real-v0.4.0/README.md (the real-proof record's scope, limits and dev-mode companion)
- docs/port-v0.4.0/ci-8489a055/README.md (GitHub's passing privacy job against the post-F-1 current tables)
