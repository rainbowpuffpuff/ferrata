# The v0.4.0 CI jobs on the build box at the frozen tree (the core piece, 28 November 2026)

The tree was `lez-040r-verify` at `992bdab0e706a39d3b36278d58e6cb55aedd0161`.

ci.yml's jobs `lez-040` (shards harness-1..4 and updater-gate), `lez-040-privacy` (shard updater-privacy) and
`lez-040-guests`, each step as that commit's ci.yml has it (commands, environment, step timeouts), each box one runner
(two jobs on one box run one after the other), from clean worktrees at that commit: box 4: updater-privacy, then the
guests; box 5: harness-3, harness-4; box 6: updater-gate; box 7: harness-1, harness-2 (`commands-<box>.txt`). Per job,
its result as GitHub computes it (a failing continue-on-error step does not fail it): `jobs-<box>.txt`, 7 of 7
exit 0. Per step, its exit code and time: `steps-<box>.txt` (each box's set-up steps first; the day1 step of
updater-gate and the fidelity step of the guests carry continue-on-error and have their own lines); each step's log,
`<step>.log` (the last 4,000 lines, paths scrubbed). GitHub's runner set-up (freeing disk, the caches, `rustup
toolchain install 1.98.1`) is the boxes' own; each box had run these jobs before (warm target directories).
