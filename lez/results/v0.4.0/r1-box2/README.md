# Box job 2 (R1, 28 November 2026 10:17-10:33Z): the harness on LEZ v0.4.0, the pinned-figure tests' printout, the privacy suite

On a copy of the tree selected on v0.4.0 ([`tree.txt`](tree.txt), [`steps.txt`](steps.txt)), dev mode:

- [`build.log`](build.log): `cargo test --locked -p harness --no-run`.
- [`costs.log`](costs.log): `costs_attestation` and `device_workload` with `--nocapture`, before their v0.4.0 pins
  existed: every pinned row printed v0.4.0's number beside the release candidates' record. The source of
  `lez/results/v0.4.0/costs/README.md`'s pins.
- [`privacy.log`](privacy.log) and [`privacy/`](privacy/): the privacy suite end to end as CI's `lez-harness.sh` runs it
  (`scripts/privacy/run.sh`, `check-results.py`, `controls.py`). The LEZ half and the vault's `PrivacySuiteTest` pass;
  **the gate fails 6 of 33 checks** ("privacy exit 1"): two are Privacy #4's differential gate for "claim, private
  (default)" and "burn, private holding" (two users' transactions differ at byte 5 after the cut, a zero byte on a
  different side, with the same length), the other four the published tables, which are the release candidates'
  (another bridge program image; `proof.claim` 33 bytes and unclassified on v0.4.0). GitHub's CI job `lez-040
  (updater-privacy)` at `6a539b7f` also failed in the privacy gate (as R4 relayed it); which of its checks failed is
  not recorded here, so it is not shown to be these six. **This run is not evidence of privacy on v0.4.0**: the gate is open
  work of R5 (privacy), who owns `scripts/privacy/`; the cause (an artefact of the value cut or a real difference) is
  not settled here.
