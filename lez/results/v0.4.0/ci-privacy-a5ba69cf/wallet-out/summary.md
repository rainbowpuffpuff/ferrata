# Privacy suite: generated results

Bridge program image `7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0`; vault `0xa0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0` on chain 1; configuration `0x6f9a64e6c7053c4070b8c15909e647207f8430356b0db81ade6a97a3ef5e3f9c`; 20 users per direction; proofs: **dev** (LEZ's privacy-preserving circuit `1fb2b4f9c3ece52a52f79a0561eca46dcf8e4fa6f62c168764500a27d73a5577`). Written by `scripts/privacy/adversary.py`.

Private claims and burns built as LEZ's wallet builds every private transaction (`FERRATA_PRIVACY_SHAPE=wallet`: dummy actions up to seven, notes padded, the fee refunded to the payer's alias under a recovery note). The dummies, the other actors' aliases and the recovery note's key come from the operating system's randomness, as the wallet draws them: such a run does not repeat byte for byte.

## The differential gate

| records | bytes (LEZ transaction / Ethereum calldata), min-max | identical once nullifiers, fresh randomness, own addresses and time are cut |
|---|---|---|
| deposit (A: private destinations) | 100-100 | yes |
| deposit (B: public destinations) | 100-100 | yes |
| claim, private (default) | 15,435-15,435 | yes |
| claim, naive nullifier N = fid | 15,435-15,435 | yes |
| claim, plaintext | 2,077-2,077 | NO: lez:claim:plaintext:01 vs lez:claim:plaintext:00: part tx differs at byte 70 of 1823/1823 after the cut (4545fbbfbc26e0008ec55adf9a03b1dc9563dc09e9c2c756903b010068d4af05 / 4545fbbfbc26e000acce6ff5ffef879a15640d16217b1a898bc42dc0b305c51c) |
| burn, private holding | 14,876-14,876 | yes |
| release, NOut of the release statement | 324-324 | yes |
| release, naive NOut = burnId | 324-324 | yes |

## The adversary

Chance is 1/20 = 5.0%. Success = mean over the right-hand records of 1/|best candidates| when the true partner is among them. Order-only = pairing the k-th of each side by time (allowed signal; informational).

| game | success | exactly identified | candidate-set sizes (size: records) | without derived identifiers | with order-bearing state | order only |
|---|---:|---:|---|---:|---:|---:|
| inbound, private (default) | 5.0% | 0 of 20 | 20: 20 | 5.0% | 5.0% | 0.0% |
| inbound, naive nullifier N = fid | 100.0% | 20 of 20 | 1: 20 | 5.0% | 100.0% | 0.0% |
| inbound, plaintext claim | 100.0% | 20 of 20 | 1: 20 | 100.0% | 100.0% | 5.0% |
| outbound, private (default) | 5.0% | 0 of 20 | 20: 20 | 5.0% | 5.0% | 5.0% |
| outbound, naive NOut = burnId | 100.0% | 20 of 20 | 1: 20 | 5.0% | 100.0% | 5.0% |
| round trip: deposit to release (informational) | 5.0% | 0 of 20 | 20: 20 | 5.0% | 5.0% | 5.0% |
| on LEZ: claim to burn (informational) | 4.8% | 0 of 20 | 1: 1, 20: 19 | 4.8% | 4.8% | 5.0% |

## Recovery from the seed alone (after 10 claims and 10 releases)

- unclaimed deposits recovered: 10 of 10; claimed ones seen as claimed: 10 of 10
- unreleased burns recovered: 10 of 10; released ones seen as released: 10 of 10
- other users' items wrongly taken as own: 0; recipients decrypted and authenticated: 20 of 20; recovered NOut equal to the vault's: 20 of 20
- the bridge core's `recover_burns` (D12's v2 mac, review I-4) on the same notes: 20 found

Private actions proven against the newest commitment-set root: 320 of 320.

## Receipts

- Ethereum gas used, deposits by leaf index (universe A): [140664, 100986, 81086, 101108, 81086, 81208, 81208, 101230, 81086, 81208, 81208, 81330, 81208, 81330, 81330, 101352, 81086, 81208, 81208, 81330]; the same in universe B (other commitments, public destinations): True
- Ethereum gas used, releases: distinct values [83597, 108597] (NOut of the release statement), [83597, 108597] (naive)
- execution gas by position, minus the first: private claims [0, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576]; plaintext claims [0, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576]; burns [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]; releases (Ethereum) [0, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000]
- LEZ claims: the same gas steps by position in both universes (users in different orders): yes
- LEZ burns: only the first differs: yes
- Ethereum releases: only the first differs, by 25,000 (the relayer's account created): yes
- LEZ, claim, private (default): gas_exec 557286, 561862; cycles 147522, 152098; gas_stor 238448; fee_base 6365872, 6402480; success 1; tip 0; refund 93597520, 93634128
- LEZ, burn, private holding: gas_exec 515033; cycles 105269; gas_stor 237889; fee_base 6023376; success 1; tip 0; refund 93976624
- LEZ, claim, plaintext: gas_exec 267693, 272269; cycles 267693, 272269; gas_stor 2077; fee_base 2158160, 2194768; success 1; tip 0; refund 77821848, 77858456

## Proofs

What the collectors recorded about each proof (not public: proving time, the checks) and how each part of the proof varies across the records of a step (public).

| step | receipt kind | proof bytes | transaction bytes | seal words | proving time, s (min / median / max; sum) | journal = the message's frame | claim = ok(circuit, journal) | seal outputs = claim digest |
|---|---|---|---|---|---|---|---|---|
| claim, private (default) | fake | 34 | 15,435 | - | 1.0 / 1.0 / 1.0; 20 | 20 of 20 | 20 of 20 | - |
| burn, private holding | fake | 34 | 14,876 | - | 0.6 / 0.6 / 0.6; 12 | 20 of 20 | 20 of 20 | - |
| release, NOut of the release statement | - | - | - | - | - | - | - | - |
| release, naive NOut = burnId | - | - | - | - | - | - | - | - |

The three check columns are computed by this script from the public bytes alone (the claim parsed and hashed by RISC Zero's rules, the seal's output words decoded from Montgomery form).

| step | proof field | bytes | distinct across the records | class |
|---|---|---|---:|---|
| claim, private (default) | `proof.claim` | 33 | 20 of 20 | a function of public data |
| claim, private (default) | `proof.kind` | 1 | 1 of 20 | constant |
| claim, private (default) | `proof.length` | 4 | 1 of 20 | constant |
| claim, private (default) | `witness_set.signatures` | 4 | 1 of 20 | constant |
| burn, private holding | `proof.claim` | 33 | 20 of 20 | a function of public data |
| burn, private holding | `proof.kind` | 1 | 1 of 20 | constant |
| burn, private holding | `proof.length` | 4 | 1 of 20 | constant |
| burn, private holding | `witness_set.signatures` | 4 | 1 of 20 | constant |
| release, NOut of the release statement | `calldata.seal.length` | 32 | 1 of 20 | constant |
| release, NOut of the release statement | `calldata.seal.offset` | 32 | 1 of 20 | constant |
| release, NOut of the release statement | `calldata.seal[0]` | 32 | 1 of 20 | constant |
| release, NOut of the release statement | `receipt.calldataGas` | 32 | 2 of 20 | a function of public data |
| release, naive NOut = burnId | `calldata.seal.length` | 32 | 1 of 20 | constant |
| release, naive NOut = burnId | `calldata.seal.offset` | 32 | 1 of 20 | constant |
| release, naive NOut = burnId | `calldata.seal[0]` | 32 | 1 of 20 | constant |
| release, naive NOut = burnId | `receipt.calldataGas` | 32 | 2 of 20 | a function of public data |


