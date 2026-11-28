# The macOS workflow on `main`, 28 November 2026

GitHub run 46141961708 of [`.github/workflows/macos.yml`](../../../.github/workflows/macos.yml) on `main` at
`4ca8d7c6` (a push, 11:53–12:21 UTC), conclusion success, on GitHub's `macos-15-arm64` runner image. Recorded with
`python3 -I scripts/fetch-ci-run.py 46141961708 modules/results/macos-2026-11-28`: [`run.json`](run.json) (the run and
both jobs with their steps, as GitHub's API lists them), both jobs' logs gzipped byte for byte (`logs/`), and
[`SHA256SUMS`](SHA256SUMS) (of each file, and of each log uncompressed).

| Job | Steps | Conclusion | What its log shows |
|---|---:|---|---|
| `user-side` | 13 | success | the user-side crates' tests (every `test result: ok`) and `cargo clippy --workspace --all-targets --locked -- -D warnings` |
| `modules` | 11 | success | five modules' `.lgx` built and their package structure valid: `ferrata_attest_module` 0.1.0, `ferrata_bridge_module` 0.1.1, `ferrata_attestor_module` 0.1.0, `ferrata_monitor_module` 0.1.0, `ferrata_relayer_module` 0.1.0 |

The same workflow passed on `main` at `fb27c1e2` too (run 46129879689, 09:18–09:50 UTC), recorded the same way in
[`../macos-2026-11-28-a/`](../macos-2026-11-28-a/run.json). No module
was loaded under Logos Core on macOS in either run: the workflow builds and verifies the packages.
