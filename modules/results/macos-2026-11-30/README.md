# The macOS workflow with six modules and the Logos Core run, 30 November 2026

GitHub run 46339947926 of [`.github/workflows/macos.yml`](../../../.github/workflows/macos.yml), dispatched by the owner
on the side branch `lez-040-macos` at `3dd17af7` (`lez-040-next` at `9652f97c` plus the macOS change this tree carries:
the updater built for darwin-arm64, `modules-runtime` without `continue-on-error`, `lez-select.sh`'s count portable to
BSD `wc`), 02:17–04:15 UTC, conclusion success, on GitHub's `macos-15-arm64` runner image. Recorded with
`python3 -I scripts/fetch-ci-run.py 46339947926 modules/results/macos-2026-11-30` (read-only calls of GitHub's API):
[`run.json`](run.json) (the run and its three jobs with their steps, as GitHub's API lists them) and the three jobs' logs
gzipped byte for byte (`logs/`); and with `gh run download 46339947926 -n logos-core-smoke-macos-arm64` the smoke test's
own logs as `modules-runtime` uploaded them (`artifacts/logos-core-smoke-macos-arm64/`). [`SHA256SUMS`](SHA256SUMS) pins
every file (each log also uncompressed).

| Job | Steps | Conclusion | What its log shows |
|---|---:|---|---|
| `user-side` | 15 | success | the user-side crates' tests (38 `test result: ok`, none failed), fmt, Clippy with `-D warnings`, the `no_std` build for the RISC Zero guest ISA |
| `modules` | 18 | success | the updater's guest ELFs built on the runner (dev mode, no proving), then six modules' `.lgx` built for darwin-arm64 and each package's structure valid (`lgx verify`): `ferrata_attest_module` 0.1.0, `ferrata_bridge_module` 0.1.1, `ferrata_attestor_module` 0.1.0, `ferrata_monitor_module` 0.1.0, `ferrata_updater_module` 0.1.0, `ferrata_relayer_module` 0.1.0 |
| `modules-runtime` | 9 | success | the headless Logos Core CLI built (`logosctl` pre-release-66d098d, Darwin 24.6.0 arm64); `modules/scripts/core-smoke.sh`: the daemon started, then five modules (all but the updater) each installed, loaded and answering their read-only `version` method, all five listed as loaded, the daemon stopped: `5 of 5 modules returned version; 0 failed step(s)` |

The smoke test's logs ([`artifacts/logos-core-smoke-macos-arm64/log/`](artifacts/logos-core-smoke-macos-arm64/log/versions.txt))
hold each step's output; `version-ferrata_bridge_module.txt` names the commit its crates were staged at (`3dd17af7`).

What this run shows and what it does not:

- Shown: all six modules build and package for macOS on arm64; five of them install, load and answer a call in a headless
  Logos Core on macOS. These are the modules of `3dd17af7`: this tree has changed four of them since (the bridge
  module's `lez_core` path, the monitor module's calls, the relayer's code from `cli/` with internal review C-2..C-8
  and C-18..C-22, and the updater's code from `lez/updater` with RFP-021 R.9's fix), so their macOS run at this tree is still to be made.
- Not shown: the updater loaded or called on macOS (it is built and its package verified only); any call but the
  read-only `version` on macOS (no attestation, bridge or daemon flow); the catalog installed on macOS; Groth16
  wrapping on macOS (it needs Linux x86, as RFP-022 S.2's row says). The run is on a side branch, not `main`.

The run before it on the same branch, 46312159068 at `733085cb` (21:26 UTC on 29 November), failed in the `modules`
job: `lez-select.sh` read BSD `wc`'s padded one-line count as several LEZ trees (`the manifests point at several LEZ
trees: v0.4.0-rc1`, in the updater's export) after four modules had been packaged and verified; `modules-runtime`
did not run. `3dd17af7` fixed that comparison.

GitHub's logs name the runner's own home directory (`/Users/runner/...`): `scripts/scrub_records.py --check-only` reports
those lines as home directories, as it does for the earlier macOS records; they are GitHub's bytes, kept as served
(pinned), and no path of ours.
