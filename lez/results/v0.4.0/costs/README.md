# LEZ v0.4.0's cost record: the pinned figures of `costs_attestation` and `device_workload` on v0.4.0

What `lez/harness/tests/costs_attestation.rs` and `lez/harness/tests/device_workload.rs` measure on LEZ v0.4.0
(`a255b42c`, `lez/scripts/lez-select.sh v0.4.0`, feature `lez-040`), in RISC Zero dev mode, as the release candidates'
pins come from their dev-mode log (`lez/results/v0.4.0-rc3/rc1-rerun/harness-tests-dev-mode.log`). Dev mode executes
every program in the zkVM (the cycle counts, segments and charges are the executor's) without proving; the transaction
sizes take the proof at `fee_core::market::PROOF_BYTES` (223,047), which is what v0.4.0 charges a proof at and the most
it accepts (LEZ #1044), so they are the sizes LEZ charges whatever the real receipt.

| Run | Where | What |
|---|---|---|
| The measurement | the build box, 28 November 2026 10:30Z, this tree's two files before their v0.4.0 pins existed, on a copy of the tree selected on v0.4.0 | [`../r1-box2/costs.log`](../r1-box2/costs.log): every pinned row printed with v0.4.0's number beside the release candidates' record (12 of 12 tests passed then, asserting only the relational checks) |
| The pins | `mod v040` in each file (the same names as the release candidates' `mod rc`) | taken from that printout row by row; the five derived per-period figures (the flat steps' storage gas) checked by the totals they sum to |
| The check | the build box, 10:49Z, the two files with their v0.4.0 pins, on the same copy | [`dev-mode-v040.log`](dev-mode-v040.log): 12 of 12 pass (9 and 3), every figure asserted exactly: the second run gave the same numbers, so they do not vary between runs |
| The release candidates | the build box, the committed selection (rc1), the same two files | [`dev-mode-rc1.log`](dev-mode-rc1.log): the release candidates' pins, unchanged, still pass |
| The files as committed now | the build box, after `device_workload.rs`'s v0.4.0 pins moved to the real-proof record (5b360409) | [`../p4-minimum/pins/`](../p4-minimum/pins/): v0.4.0 9 and 3 pass, rc1 9 and 3 pass; the two logs above ran the earlier `device_workload.rs` (its circuit rows "not measured") |

What moved from the release candidates' figures, and why (the v0.4.0 builds of the programs, RISC Zero 3.1.0, LEZ
#1124, and v0.4.0's settlement):

- **Cycles** of the attestation program's handlers by a few hundred to a few thousand each (`Record` 17,350 → 18,998;
  `JobOpen` 26,464 → 27,414; the Miller loop 3,313,372 → 3,312,355); every flat step is still flat across the five
  updates, and every action still costs the same with a thousand more accounts on the chain (#9).
- **Cycles of the reference consumer's vault pattern** move more: the public `ClaimDeposit` handler 114,234 → 120,847
  (its transaction's execution gas 500,206 → 508,040), and the claimant's own private claim's root call 114,317 → 97,624
  holding 0 pools and 213,887 → 193,596 holding 100 (`HOLDINGS_0`, `HOLDINGS_100`).
- **Storage gas** of a public transaction: 42-44 bytes more for most (the message's optional fee declaration and the
  keyed witness, LEZ #1080, #1135), 76 for `Init` (1,896 → 1,972) and 77 for the vault pattern's `ClaimDeposit`
  (9,105 → 9,182). Of a private transaction: its charged bytes (LEZ #1044) instead of the flat 224,063:
  225,962 (`VerifyAll` privately), 226,042 (`AttestPrivately`), 226,243 (`ClaimDepositPrivately`).
- **The device's private transitions** (dev mode, the programs' sessions the prover proves): the consumer's 38,835 and
  347,078 cycles, the claim's 43,857 and 110,602, the burn's 26,691, each in the same segments and padded sizes as the
  release candidates' (1 segment of 2^17, 2^19, 2^17, 2^18, 2^17). The transactions with the proof at `PROOF_BYTES`:
  226,042 (attestation, bare) / 238,086 (wallet shape), 226,358 / 238,448 (claim), 225,841 / 237,889 (burn); the
  wallet shape's compact fee fallback (LEZ #1146) is 775 bytes (400 bare), its seven private actions 1,704 bytes each
  with 516-byte note ciphertexts over 1,092-byte epks and one 1,258-byte recovery note (the bare attestation: one
  1,485-byte action, a 297-byte ciphertext).
- **Measured since with real proofs** ([`../p4-minimum/README.md`](../p4-minimum/README.md)): LEZ's circuit's own
  session and the proofs' wall clock and memory at the declared minimum; the root transitions there run 2,633 / 2,896 /
  2,913 cycles more than the executor counts above. `device_workload` now prints the padded shape's circuit rows from
  that record; only the bare shape's print as not measured.
