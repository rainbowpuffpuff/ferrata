# ADR 0061: Treat each v0.4.0 privacy actor as a 65-byte entry and compare its non-account data

- **Date:** 28 November 2026
- **Status:** accepted; built and tested; 33 of 33 privacy checks pass in the recorded build-box run
- **Requirements:** RFP-022 Priv.1, Priv.2, R.11

## Context

This record was written on 28 and 29 November 2026 from the commits, after the fact. Commit `7ad18770` took the
decision; `16f3e308` made the gate compare each cut entry's role, program and authority as a sorted list.

LEZ v0.4.0 changes declared actors from a sorted set of 64-byte account-and-program actors to a sorted map from each
actor to a one-byte authority. The privacy collector initially retained its 64-byte view. Cutting a fresh actor then
left its authority byte at a position determined by that actor's sort order, so GitHub's first v0.4.0 privacy gate
reported a difference at byte 5. All 40 authority bytes were `None`; the failure was the analysis's framing, not an
observed link between users.

## Options considered

1. Keep cutting 64 bytes and exempt the remaining position-dependent byte. *Reconstructed for contrast*. This removes
   the observed false positive but ignores the authority's meaning and can hide a real difference.
2. Remove the actors map wholesale from the differential comparison. *Reconstructed for contrast*. It tolerates fresh
   account ids, but also discards program and authority differences that the privacy gate should catch.
3. Collect all 65 bytes, cut a varying fresh actor's complete entry, and separately compare every cut entry's role,
   program and authority after sorting away its fresh account's position.

## Decision

The third. The v0.4.0 collector serializes account (32 bytes), program (32 bytes) and authority (one byte), asserts
that these are the transaction's bytes, and exposes the authority separately in the field table. When a classified
fresh account is cut, the gate cuts its whole entry. It retains a sorted residual tuple of the account's role and the
remaining program-and-authority bytes and compares those tuples across records. Constant actors remain in the normal
byte comparison.

Synthetic tests put a fresh actor at each of the four positions of a four-entry map and require passage only when
its allowed account data changes. A changed authority, another program, or swapped authorities between two fresh actors must
fail; the old 64-byte collector view must reproduce the original byte-5 failure. The independent v0.4.0 decoder reads
the same 64-byte actor followed by its authority variant.

## Rationale and trade-offs

This distinguishes harmless variation in a fresh, already-public account id from meaningful variation in what the
transaction declares about that account. Whole-entry cutting fixes the false positive without weakening the gate to
program or authority leaks, and sorting the residual tuples handles two fresh actors whose relative order changes.
The negative tests make the retained checks observable rather than assuming them.

The result is scoped to Ferrata's honest builders and their field classes. The fresh actor's position depends on its
own public id, not by itself on a user; an arbitrary client could still choose linking values. The layout check and
repeat-value test catch unexplained bytes and exact reuse, not a changing per-user marker. The authority byte is not
treated as harmless merely because this suite measured `None`: it remains compared.

## Sources

- Commits `7ad18770` and `16f3e308`; docs/privacy/RESULTS.md, "On LEZ v0.4.0 (28 November 2026" (the byte-5 failure,
  the 65-byte correction and the recorded 33-of-33 result)
- lez/harness/tests/privacy_suite.rs, `actor_entries` and `actor_fields` (the collector's complete actor entries and
  authority fields, asserted against the transaction's bytes)
- scripts/privacy/adversary.py, `gate` (whole-entry cutting and the sorted role, program and authority comparison)
- scripts/privacy/test_v040.py, its docstring and `ActorMapGate` (the pass conditions and negative tests)
- scripts/privacy/lez040_layout.py, `_actor` and `_public_context` (the independent actor decoder)
- docs/privacy/v0.4.0-review.md, "What an observer sees that v0.4.0 changed" and its CROPS review's "Privacy" items
  (the measured meaning and residual scope)
