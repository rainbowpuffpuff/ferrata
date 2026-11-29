# The vault for LEZ v0.4.0: parameters and real-proof tests (build box, 28 November 2026)

**Superseded on 29 November 2026 (internal review F-1, ADR 0057):** this record is of the pre-F-1 v0.4.0 checkpoint
programs (17-word journals) and FerrataVault. A v0.4.0 zone's vault is now `FerrataVaultV040` with the post-F-1
programs (journal word 17, the checkpoint-fee recipient); the template and `deploy_core.py` pin those, and
`vault/test/real/ZoneBridgeV040F1.t.sol` verifies their real proof (`e2e/runs/zone-bridge-v040-f1/`).

The vault's code is unchanged (FerrataVault v5, RISC Zero's Groth16 verifier 3.1.0 and emergency stop of
`vault/lib.lock`): a vault for a LEZ v0.4.0 zone is the same contract deployed with LEZ v0.4.0's checkpoint programs
(`checkpoint/results/lez-0-4-0/README.md`).

- **Parameters**: `vault/script/params/sepolia-v040.template.json` (rule (B) `checkpoint_b_lez040` `0x04a6ba29…6e7f`,
  rule (A) `checkpoint_lez040` `0xfb78cb93…8b53`, `release_31` unchanged); the release candidates' template is
  unchanged. `vault/script/deploy_core.py` takes the pair and refuses either beside a release candidate's program.
  `python3 -I scripts/test_deploy_sepolia.py` on a local anvil: 8 of 8 at the time (11 now), the v0.4.0 template's `--dry` deployment
  reading `checkpointImageId` back among them, and both mixed pairs refused ([`deploytool.log`](deploytool.log)).
- **A real v0.4.0 proof against RISC Zero's real verifier**: `forge test --match-path test/real/ZoneV040.t.sol`, 13 of
  13 at the time of this run (15 now, `vault/README.md`) ([`zone040.log`](zone040.log)): the journal (n = 4, t = 3, tip 24: of the four keys only the zone's producer seq-0 and its real inscription of block 24 are the zone's; three stand-in channel keys certified the three stand-in attestation keys that attest); candidate, the wait, final; all 17
  journal words bound at the verifier the vault pins; every checkpoint field changed alone refused (by the verifier or
  the vault's own check first); another chain refused; a flipped seal byte refused; vaults pinning rc3's or rc1's rule (B) program,
  other floors or three keys refuse it; a vault pinning v0.4.0's program refuses the rc3 zone's real proof. Gas
  (`test_gas_v040`): in the log, without `--isolate` (GAS.md gives the `--isolate` figures). The whole `test/real/` directory still passes (its skips as documented in
  `vault/test/real/README.md`): [`real.log`](real.log).
- **EIP-170** ([`sizes.log`](sizes.log), `forge build --sizes --skip test --skip script` into an output directory of its
  own, as `scripts/release.sh` builds the release): FerrataVault 24,567 B runtime (margin 9 B), FerrataRegistry 14,666 B,
  as before (the code did not change). forge exits 1 there on two test handlers it still compiles (`VaultHandler`,
  `EntitlementHandler`, invariant-test contracts under `test/` that are never deployed).
