# ADR 0058: Publish the port as one squashed commit and list its unpublished commit ids

- **Date:** 28 November 2026
- **Status:** accepted; published as commit `6a539b7f`; the catalogue check accepts a listed id only with that commit present
- **Requirements:** RFP-021 R.1; RFP-022 R.11

## Context

This record was written on 28 and 29 November 2026 from the commits, after the fact. Commit `6a539b7f` published the
port; `204f1387` then replaced the development ids in its records with that commit, and its review, `204b1361`,
restored them, listed them in docs/port-v0.4.0/unpublished-commits.txt and made the catalogue check accept a listed id.

The port was developed as four pieces in a development history that is not public, then integrated. Its catalogue and
run records named the exact development commit that built a change or supplied a run's tree. Publishing only the
integrated tree would leave those references without public git objects; publishing each development commit would put
that working history itself into the public one.

## Options considered

1. Publish every development commit and its integration sequence. *Reconstructed for contrast*. This keeps each
   intermediate git object, but the project lands a large piece of work as one squashed commit (as it did the test
   network's infrastructure, `0208be1a`), not as its working history.
2. Publish one squashed commit and replace each development id in the records with it. *Recorded:*
   docs/port-v0.4.0/ci-6a539b7f/README.md names `204f1387`, which did so to clear the verify job; its review,
   `204b1361`, undid it, because the records then said that runs had run at a commit none of them ran at.
3. Publish one squashed commit, retain the development ids in the records, list them as unpublished, and make the
   catalogue check require the published port commit when resolving one.

## Decision

The third. The integrated port landed as `6a539b7f` on `fb27c1e2`. `docs/port-v0.4.0/unpublished-commits.txt` lists
the development ids and states that their content is in that commit but their ids are not in public history. The
catalogue's building rows may name one of those listed ids only when `6a539b7f` itself exists in the clone; an
unlisted or otherwise absent id still fails.

An id in that file is provenance for a recorded build or run, not a promise that the corresponding historical object
can be fetched or inspected from the public repository.

## Rationale and trade-offs

The single commit gives reviewers one integrated tree, while the explicit list preserves which development state
produced each record. Encoding the exception in the checker avoids both falsifying the commit references, as the
replacement did, and silently accepting every missing hash. The CI record shows why this distinction matters:
unpublished ids initially broke its verify job.

Squashing sacrifices public access to the intermediate diffs and their ordering. The list preserves ids, not those git
objects, so it cannot support a checkout of a precursor or independently prove each step's ancestry. Later review and
fixes still need their own public commits; the list is not a substitute for current source review.

## Sources

- Commits `6a539b7f`, `204f1387` and `204b1361`; docs/port-v0.4.0.md, "The port was developed on unpublished" and
  "Four pieces" (the squashed publication, its base and the four pieces)
- docs/port-v0.4.0/unpublished-commits.txt (what the list means and why the ids do not resolve publicly)
- scripts/verifylib/checks_lez040.py, `PUBLISHED_PORT`, `_unpublished_ids` and `lez040_catalogue` (the published
  commit pin and the catalogue's restricted fallback)
- docs/port-v0.4.0/ci-6a539b7f/README.md (the verify failure caused by unresolved development ids, fixed in `204f1387`)
