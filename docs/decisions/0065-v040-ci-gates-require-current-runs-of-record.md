# ADR 0065: Gate a v0.4.0 CI job only on a passing run of record matching its current steps and inputs

- **Date:** 28–29 November 2026
- **Status:** accepted; built and checked in CI; at `9652f97c` the five job groups passed it on GitHub runs of record (of `8489a055` and `e7583f49`); a tree whose job inputs changed since needs new ones; since 23 December 2026 the round-trip job and the two steps gate too
- **Requirements:** RFP-021 R.12; RFP-022 R.11

## Context

This record was written on 29 November 2026 from the commits and run records, after the decisions had been taken.
Commit `d7da864c` made the qualification rule mechanical, `f9e7dc62` and `82594a81` promoted the initial jobs after
recorded build-box runs, and the recorded GitHub passes at `82594a81`, `51a246c2`, `8489a055` and `e7583f49` supplied
later runs of record. The new v0.4.0 jobs initially ran beside the release-candidate jobs with `continue-on-error`.
Early passes did not always run the exact workflow steps or used a tree whose job inputs had since changed. Treating
such passes as gates would have reported reproducible coverage that the current tree did not possess.

## Options considered

1. Let every newly added v0.4.0 job fail CI immediately. *Reconstructed for contrast*. This avoids evidence plumbing
   but makes unfinished port work indistinguishable from a regression in established release-candidate coverage.
2. Remove `continue-on-error` after any successful run, even when its commands or source inputs differ from the tree
   carrying the promotion. *Recorded:* docs/port-v0.4.0/ci-6a539b7f/README.md shows such a historical pass alone was
   not sufficient; the port's later status text distinguishes it from a qualifying current-tree run.
3. Keep a job informational until a complete recorded run passes with the same workflow steps and every file the job
   can read unchanged; mechanically recheck that relationship before allowing the job to gate.

## Decision

The third. Each v0.4.0 job of `.github/workflows/ci.yml` and `.github/workflows/sequencer.yml` may lose job-level
`continue-on-error` only when `lez040-ci-gates` finds a passing record for every matrix shard, the job definition at
the recorded commit is identical to the current one, and no relevant input changed afterwards. GitHub records contain
its served run JSON and logs, with uploaded sequencer records where applicable, all pinned by SHA-256 and rechecked by
`lez040-run-ci`. Properly recorded build-box runs were also accepted for the initial promotions, with their commands,
step order and environment documented. The checker itself and its fixtures are inputs to this evidence chain.

Commits `f9e7dc62` and `82594a81` applied that rule to the three CI job groups and the zone and attestation sequencer
jobs. Later GitHub runs became runs of record only when committed and rechecked: at `82594a81`, then `51a246c2`,
finally `8489a055` for the CI jobs and `e7583f49` for the sequencer jobs after F-1. Subsequent input changes revoke
qualification rather than silently inheriting an older green run. `sequencer-roundtrip-v040`, the updater's day1 step
and the guests' fidelity step remain non-gating even where a successful informational run exists.

Added on 23 December 2026: these three gate as well. GitHub passed each of them in every recorded run since
21 December, in the job and step they gate in now. LEZ v0.4.1's jobs (ADR 0067) gate from the same day on the same
ground, without the mechanical recheck: `lez040-ci-gates` covers v0.4.0's jobs only.

## Rationale and trade-offs

This policy separates gradual port integration from unverifiable claims of continuous integration. A precise run of
record is reproducible evidence, not merely a green badge: its logs, job definitions, source ancestry and uploaded
artifacts can be inspected offline. Requiring current inputs is particularly important here because F-1 changed the
guests, vault and tools exercised by several jobs; their earlier passes remain valid historical records but could not
establish the post-F-1 tree's gates.

The cost is a substantial parser and input model, new runs whenever relevant files change, and temporary CI failures
between recording a required run and committing it. The model must also avoid both under-counting dependencies and
voiding gates for unrelated documentation. It does not establish a public-network deployment, real proving everywhere,
or coverage in the non-gating steps. At `9652f97c`, `lez040-ci-gates` selected `ci-8489a055` for the three CI job
groups and `ci-seq-e7583f49` for the two gated sequencer jobs, and the informational round trip passed without
gating; a later tree that changes those jobs' inputs fails the check until new runs of record are committed.

## Sources

- Commits `03008d05`, `bf77e8f6` and `d7da864c`; docs/port-v0.4.0.md, "How the port is done" (qualification rule 4)
  and "Current-tree gate check, 29 November 2026" (runs invalidated by later inputs)
- scripts/verifylib/checks_lez040_runs.py (`ci_gates`, `CI_RUNS`) and scripts/test_verify_lez040_runs.py
  (`Lez040CiGatesTamperTests`)
- Commits `f9e7dc62` and `82594a81`; docs/port-v0.4.0/ci-box-992bdab0/README.md,
  e2e/runs/ci-zone-v040-gate-2/README.md and e2e/runs/ci-sequencer-attest-v040-gate-2/README.md (initial runs of record)
- Commits `88b1f6fb`, `55ae5059`, `9128e3a6`, `3aa88715` and `e93fe010`; docs/port-v0.4.0/ci-82594a81/README.md,
  docs/port-v0.4.0/ci-8489a055/README.md and docs/port-v0.4.0/ci-seq-e7583f49/README.md (GitHub runs of record)
- .github/workflows/ci.yml and .github/workflows/sequencer.yml (the three gated CI groups, two gated sequencer jobs,
  and, until 23 December 2026, retained job- and step-level `continue-on-error` flags)
