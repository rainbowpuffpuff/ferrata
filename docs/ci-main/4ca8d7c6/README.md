# GitHub's push runs of `ci.yml` and `sequencer.yml` on `main` at `4ca8d7c6` (28 November 2026)

`4ca8d7c6` was `main`'s head until the history rewrite of 30 November 2026 gave it the id `93b980d7` (the same tree but
for one comment line in `vault/test/invariant/EntitlementInvariants.t.sol`; `docs/history-map.tsv`); the runs of
`93b980d7` are not recorded here. Its push of 28 November 11:53 UTC started the three workflows that
run on a push to `main`, and each passed:

| Workflow | Run | Jobs | Record |
|---|---|---|---|
| `ci.yml` | 46141961725 | 21 runner jobs (16 jobs, `lez-harness` as six shards), every one `success`, none skipped | [`ci/run.json`](ci/run.json) |
| `sequencer.yml` | 46141961734 | `sequencer-attest`, `sequencer-roundtrip`: both `success` | [`sequencer/run.json`](sequencer/run.json) |
| `macos.yml` | 46141961708 | `user-side`, `modules`: both `success` | [`modules/results/macos-2026-11-28/`](../../../modules/results/macos-2026-11-28/README.md) |

Recorded with `python3 -I scripts/fetch-ci-run.py RUN docs/ci-main/4ca8d7c6/WORKFLOW no-log-recorded` (read-only calls
of GitHub's API; the last argument matches no job, so no log is stored): each `run.json` holds the run and every job with
its steps' conclusions as GitHub listed them, pinned by the `SHA256SUMS` beside it. These are runs of `main`, which does
not carry the LEZ v0.4.0 port's integration branch; that branch's runs are the port's
([`docs/port-v0.4.0.md`](../../port-v0.4.0.md)). RFP-021 R.12 cites them.
