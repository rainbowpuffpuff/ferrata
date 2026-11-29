# ADR 0057: Add LEZ v0.4.0 as a selector tag beside the release candidates

- **Date:** 28 November 2026
- **Status:** accepted; built and run on v0.4.0; rc1 remains the committed default and the test network remains on rc3 until its owner redeploys
- **Requirements:** RFP-021 S.1, S.2; RFP-022 S.1, R.10

## Context

This record was written on 28 and 29 November 2026 from the commits, after the fact. The decision was taken in the
port's development history, which is not public; commit `6a539b7f` published it (ADR 0058).

LEZ v0.4.0 changes account, authority, receipt and fee layouts and moves its guests to RISC Zero 3.1.0. Ferrata's
committed selection was v0.4.0-rc1, its records had run on rc1, rc2 and rc3, and the public test network runs rc3. The
port needed an explicit v0.4.0 build without silently changing those selections or replacing the programs and records
of the release candidates.

## Options considered

1. Replace the release-candidate selections and defaults with v0.4.0. *Reconstructed for contrast*. This gives one
   current target, but changes unqualified builds and abandons the selections used by existing programs and runs.
2. Keep v0.4.0 in a separate copied source tree with no selector entry. *Reconstructed for contrast*. It leaves the
   old tree untouched, but duplicates the shared port and gives CI no reversible way to select one LEZ version.
3. Add v0.4.0 as a fourth selector tag with its own feature and lockfile patch, retain every release-candidate tag,
   and leave committed and deployment defaults unchanged.

## Decision

The third. `lez-select.sh v0.4.0` selects LEZ commit `a255b42c`, feature `lez-040`, the v0.4.0 lockfile patch and
RISC Zero 3.1.0. It joins rc1, rc2 and rc3 rather than replacing them. With no tag given (and no `LEZ_TAG`) the
selection remains rc1; the message guests remain pinned to rc3 on every release-candidate selection and move only on
v0.4.0. The feature implies `lez-rc3`, while generated v0.4.0 source twins leave release-candidate guest sources and
image ids alone.

Selecting a tag rewrites the manifests and reversibly applies the corresponding lockfile patch. v0.4.0 receives its
own build, test and evidence records; selecting it is not a deployment or a migration of the running rc3 network.

## Rationale and trade-offs

An additive selector keeps old runs reproducible and makes the incompatible wire and proving versions an explicit
operator choice. It also lets the same tests switch repeatedly through all four tags and return to the original rc1
files. Separate v0.4.0 evidence prevents new image ids or measurements from being mistaken for rc3's.

The cost is parallel compatibility machinery: generated source twins, four lockfile states and version-specific CI.
The selector edits files in place, and builds against another tag should use their own target directory, or every
switch rebuilds the guests. This decision preserves a path to v0.4.0; it does not claim that every ported row is
complete or that the owner's redeploy has happened.

## Sources

- Commit `6a539b7f`; docs/port-v0.4.0.md, "The port was developed on unpublished" (the port published as one commit)
- docs/port-v0.4.0.md, "Ferrata's test network and its builds run LEZ v0.4.0-rc3" and "How the port is done" (the
  earlier selections and the choice to keep rc3 supported)
- lez/scripts/lez-select.sh, its header and `commit_of`, `features_of`, `pinned_tag_of` and `risc0_of` (the four tags,
  features, source twins, pins and lockfile patches; rc1 when no tag is given)
- lez/scripts/test_lez_select.py, `test_every_tag_and_back` (repeated switching and a byte-for-byte return to rc1)
- docs/port-v0.4.0.md, "The selector, the IDLs and the checks" (row S1: the selector's record and its checks)
