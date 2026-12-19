# Attack probes on Ferrata's public LEZ v0.4.1 deployment (testnet041-probes-1)

On 2026-12-19 the verify lane sent two attack probes to Ferrata's attestation program on the public LEZ testnet
(`https://testnet.lez.logos.co`). They were paid by run-021's payer, under the coordinator's authorization: at most
100,000,000 LEZ units in fees per probe and 300,000,000 in all. Each probe is an `Attest` that the program must refuse.
**Both were refused, each with the code the program's own function gave before signing.** They cost 748,648 LEZ units
in all.

| probe | transaction | LEZ block | signed → settled (UTC) | refusal | exec gas | storage gas | fee charged |
|---|---|---|---|---|---|---|---|
| `attest-wrong-slot` | `6b49e6630dd7f091b9982165b5fd7a8bf1c01ebe3f4ae01dd5524501bf2c83e2` | 23,029 | 13:55:52 → 13:58:03 | exit code 213 `NO_RECORD` | 29,092 | 6,591 | 285,464 |
| `attest-wrong-block` | `4c38dd67f6495bbf953c6071b3b618df76b30eacd1ef3b03acd0f0940bfbd690` | 23,031 | 13:58:29 → 14:00:27 | exit code 120 `HeaderHashMismatch` | 51,286 | 6,612 | 463,184 |

## What each probe sent

Both probes target the attestation program `A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj` and its instance `5a4db2492f6d…`
(run-021). The vault is run-021's attested vault `0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787` on Sepolia. At signing,
the instance's newest record was slot 11,828,896, which binds Sepolia execution block 12,369,279 (hash
`0xc9de89d7e708bd4b16d5f4e0654acfdd07e49d9aa7ca8ffab9d1737809b694eb`). Source: `reads/target-before-*.json`, which is
`ferrata-day1 target` as read from the zone.

- **`attest-wrong-slot`**: the vault's `eth_getProof` (storage slots 0 and 1) at the record's own block 12,369,279
  (`reads/proofs-record/`), sent to `header(5a4db249, 11,828,895)`, the slot before the record. No record exists at
  that slot. The program refused with exit code 213, `NO_RECORD`: "an attestation asked of an actor that holds no
  record" (`lez/wire/src/lib.rs:376`).
- **`attest-wrong-block`**: the vault's `eth_getProof` and the block header at the parent block 12,369,278 (hash
  `0xdeacc271a6f05a1dc476268b496ec12cfbdee63efb3130272c82ea728805a9b2`, `reads/proofs-parent/`), sent to the newest
  record, slot 11,828,896. That header hashes to the parent block, not to the record's block. The program refused with
  exit code 120, `HeaderHashMismatch` (`crates/ferrata-core/src/error.rs:94`).

Before signing, `ferrata-day1` ran the program's own function (`ferrata_lez_wire::attest::evaluate`) natively on the
record the zone held. That gave the refusal each probe expected (`state/tx/*/stage.json`, `info.expected`): no record
at the slot for the first probe, code 120 for the second. The tool never signs a probe that this function would
accept.

## Costs and the payer

- Payer: `Ho1McxQwpzGqMGeEtZPb2dFBvEMUae7qyvynNNt5VReR` (run-021's payer). The probes used its nonces 10 and 11.
  Before, at 13:54:50Z, it held 483,031,200 LEZ units at nonce 10. After, at 14:01:50Z, it held 482,282,552 at nonce
  12. The difference is exactly the two fees, 285,464 + 463,184 = 748,648 (`logs/*-inspect.log`).
- Each transaction declared a maximum fee of 100,000,000 (`FERRATA_DAY1_MAX_FEE_CAP`). At the base fees of the time
  (8 for execution gas, 8 for storage gas), each reserved 2,000,000 × 8 plus its bytes × 8: 16,052,728 and 16,052,896.
  The chain charged the gas actually used and refunded the rest: 15,767,264 and 15,589,712, as the public receipts
  show (`reads/receipt-*.json`).
- The run-021 updater's jobs sign with the daemon key, not with this payer. The probes used no nonce those jobs need.

## What the chain shows, and where the exit code comes from

A LEZ v0.4.1 receipt (`getTransactionReceipt`) holds `success: false`, the gas and the fee, but no exit code. The exit
code and its reason ("Program exited with non-zero code 213 after 29092 cycles") come from `ferrata-day1`'s follower,
which re-executes each block with LEZ v0.4.1's executor and the deployed program. The cycles it reports equal the
receipt's execution gas.

Re-check from public data only:

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-probes-1
```

Its `recorded-txs` check reads each probe again from its block. It confirms the failed receipt, the payer's
signature, and the gas and fee recorded here. `docs/testnet041.md` gives the command that checks all three records
together.

## The probes not sent here

- **A replayed claim.** The `ferrata` CLI refused it before sending: exit code 250, `ALREADY_CLAIMED` ("the
  deposit's nullifier is spent: it was claimed already"), checked against the zone's history. This is run-022's step
  I11, 2026-12-19T01:49:09–17Z (`e2e/runs/testnet041-bridge-1/steps/i11-claim-again.log`).
- **A burn beyond holdings.** Not run. Only run-022's user and recipient wallets hold bridged funds, and the return
  leg uses them now. A fresh wallet would hold nothing, so the probe would only show the trivial case. The CLI has
  no command that makes a new seed. The executor rehearsal below covers the refusal (`INSUFFICIENT_BALANCE`, 254).
- **The RFP-021 central adversarial test on the public instance**: an `Open` of a forged update (forged committee,
  participation or finality). Not sent. No tool signs one for a public instance. It would need the updater's
  `open_unchecked` inside `ferrata-day1`, plus live beacon sources, the sync committees, and a native check of the
  program's `Open` before signing. That is more than the hour this lane may spend on it. The executor rehearsal below
  covers it.
- **Executor rehearsal** (`scripts/probes-testnet041.sh rehearse`, LEZ v0.4.1's executor with the deployed programs'
  images, on this PC, nothing sent): 34 of 34 attacks refused. That is `redteam_lc` 11 (the central adversarial
  test), `redteam_attest` 11, `captured_committee_exposure` 1, `bridge_refusals` 1 (a replayed claim:
  `ALREADY_CLAIMED`), `bridge_burn` 1 (a burn of 10 ETH with 9 held: `INSUFFICIENT_BALANCE`) and `redteam_bridge` 9.

## Files

- `transactions.tsv`: one row per probe. It gives the label, hash, block, bytes, gas limit, maximum fee, gas, fee,
  status, exit code and reason, times, and the receipt's success and refund.
- `state/tx/<probe>/`: `00.tx` (the signed transaction, as sent), `00.json` (its label, signer and nonce, gas limit,
  maximum fee), `00.result.json` (its block and receipt, as `ferrata-day1 send` settled it), `stage.json` (the record
  and proofs it was built from, and the refusal expected).
- `reads/`: what the probes were built from. That is the instance (`instance.json`), the newest record before
  each probe (`target-before-*.json`), the record block's proofs (`proofs-record/`), the parent block's proofs
  (`proofs-parent/`), and each probe's public receipt.
- `logs/`: `scripts/probes-testnet041.sh` `inspect`, `sign` and `send`, as run. The lines "thread 'main' (1)
  panicked … no commitment to reveal" come from guest programs that the follower re-executed while replaying other
  users' refused transactions. They are not from the probes.
- `scrub.txt`: no key of run-021 is in any file of this record (`ferrata-day1 secrets-check`), and no file names this
  machine (`scripts/scrub_records.py`).

Made with `scripts/probes-testnet041.sh` on branch testnet-041-verify, with the probe stages of
`lez/updater/sequencer/src/day1.rs` (`probe-attest-wrong-slot`, `probe-attest-wrong-block`). The probes had their own
follower state, seeded from a replayed ledger of the same zone, and never used run-021's state.
