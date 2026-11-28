# CI's `vault` job, step by step as ci.yml runs it, at 224e5cac (28 November 2026)

`.github/workflows/ci.yml` job `vault` with the workflow's `FOUNDRY_OFFLINE=false`, Foundry 1.3.6, on the build box,
plus the two steps the vault piece asked to add to the job (`test-privacy-half.sh`, `test_deploy_sepolia.py`); each
step's command, exit and time in [`steps.txt`](steps.txt), its log beside it. vault/lib was the tree
`scripts/vault_libs.py check` holds to `vault/lib.lock` (the job's own step), as CI's restored cache is.

| Step | Result |
|---|---|
| the libraries pinned (`vault_libs.py check`) | pass |
| `forge test --no-match-contract PrivacySuite` in `vault/` | 705 passed, 0 failed, 11 skipped (86 suites; the 11 are the RISC Zero 3.0.5 records of `test/real/README.md`) |
| `forge test` in `bridge/evm-verify` | 21 passed |
| `bash vault/script/test-admin.sh` | the box has no Node (its log); run on a laptop with Node 22.23.1 at the same commit (224e5cac): all checks passed ([`test-admin-laptop.log`](test-admin-laptop.log)) |
| `bash vault/script/test-check-verifier-local.sh` | pass |
| `bash e2e/seqnet/test-vault-deploy.sh` | pass |
| `bash vault/script/test-privacy-half.sh` (asked for) | 9 of 9 |
| `python3 -I scripts/test_deploy_sepolia.py` (asked for) | 11 of 11 |
