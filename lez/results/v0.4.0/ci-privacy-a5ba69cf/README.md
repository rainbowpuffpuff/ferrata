# Box run 2 of CI's updater-privacy shard (the privacy piece), commit a5ba69cf (lez-040r-privacy, with lez-040r-vault merged)

All steps exit 0 (steps.txt). v0.4.0: `FERRATA_LEZ_TAG=v0.4.0 scripts/ci/lez-harness.sh --shard updater-privacy build`,
then without `build`, on a copy of the tree (lez-harness.sh selects v0.4.0 in it): every planned step passed, the
updater's tests, the privacy suite's LEZ half and vault half, check-results.py 33 of 33 against
docs/privacy/generated-v0.4.0 (committed in 16f3e308 from box run 1), controls.py 272 of 272 planted leaks and 16 of 16
weakened detectors caught (v040_run.log, v040-ci-privacy/, v040-ci-privacy-controls/). The release candidates'
privacy commands on the committed v0.4.0-rc1: 33 of 33 against docs/privacy/generated (rc_run.log). LEZ's wallet
shape: 29 of 29 with --no-published (wallet.log, wallet-out/). Machine paths replaced by <worktree>, <spike>, ~.
Role labels replaced by the piece's name, and the record copied unchanged otherwise, by the verify piece.
