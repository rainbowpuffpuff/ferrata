# Privacy suite: generated results

Bridge program image `7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0`; vault `0xa0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0` on chain 1; configuration `0x6f9a64e6c7053c4070b8c15909e647207f8430356b0db81ade6a97a3ef5e3f9c`; 20 users per direction; proofs: **dev** (LEZ's privacy-preserving circuit `1fb2b4f9c3ece52a52f79a0561eca46dcf8e4fa6f62c168764500a27d73a5577`). Written by `scripts/privacy/adversary.py`.

## The differential gate

| records | bytes (LEZ transaction / Ethereum calldata), min-max | identical once nullifiers, fresh randomness, own addresses and time are cut |
|---|---|---|
| deposit (A: private destinations) | 100-100 | yes |
| deposit (B: public destinations) | 100-100 | yes |
| claim, private (default) | 3,345-3,345 | NO: lez:claim:private:01 vs lez:claim:private:00: part tx differs at byte 5 of 1425/1425 after the cut (01070000000045003d797a2203edd96039bb27ca3247f34a4620d9b253 / 010700000045003d797a2203edd96039bb27ca3247f34a4620d9b25345) |
| claim, naive nullifier N = fid | 3,345-3,345 | NO: lez:claim:naive:01 vs lez:claim:naive:00: part tx differs at byte 5 of 1425/1425 after the cut (01070000000045003d797a2203edd96039bb27ca3247f34a4620d9b253 / 010700000045003d797a2203edd96039bb27ca3247f34a4620d9b25345) |
| claim, plaintext | 2,077-2,077 | NO: lez:claim:plaintext:01 vs lez:claim:plaintext:00: part tx differs at byte 5 of 1824/1824 after the cut (000700000052b8b1ef29f92565868b1e151fc14e438f781057b60b5b2b / 00070000000052b8b1ef29f92565868b1e151fc14e438f781057b60b5b) |
| burn, private holding | 2,828-2,828 | NO: lez:burn:private:01 vs lez:burn:private:00: part tx differs at byte 5 of 862/862 after the cut (01040000000045003d797a2203edd96039bb27ca3247f34a4620d9b253 / 010400000045003d797a2203edd96039bb27ca3247f34a4620d9b25345) |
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

Private actions proven against the newest commitment-set root: 80 of 80.

## Receipts

- Ethereum gas used, deposits by leaf index (universe A): [140664, 100986, 81086, 101108, 81086, 81208, 81208, 101230, 81086, 81208, 81208, 81330, 81208, 81330, 81330, 101352, 81086, 81208, 81208, 81330]; the same in universe B (other commitments, public destinations): True
- Ethereum gas used, releases: distinct values [83597, 108597] (NOut of the release statement), [83597, 108597] (naive)
- execution gas by position, minus the first: private claims [0, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576]; plaintext claims [0, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576, 4576]; burns [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]; releases (Ethereum) [0, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000, -25000]
- LEZ claims: the same gas steps by position in both universes (users in different orders): yes
- LEZ burns: only the first differs: yes
- Ethereum releases: only the first differs, by 25,000 (the relayer's account created): yes
- LEZ, claim, private (default): gas_exec 557286, 561862; cycles 147522, 152098; gas_stor 226358; fee_base 6269152, 6305760
- LEZ, burn, private holding: gas_exec 515033; cycles 105269; gas_stor 225841; fee_base 5926992
- LEZ, claim, plaintext: gas_exec 267693, 272269; cycles 267693, 272269; gas_stor 2077; fee_base 2158160, 2194768

## Proofs

What the collectors recorded about each proof (not public: proving time, the checks) and how each part of the proof varies across the records of a step (public).

| step | receipt kind | proof bytes | transaction bytes | seal words | proving time, s (min / median / max; sum) | journal = the message's frame | claim = ok(circuit, journal) | seal outputs = claim digest |
|---|---|---|---|---|---|---|---|---|
| claim, private (default) | fake | 34 | 3,345 | - | 1.2 / 1.3 / 1.4; 26 | 0 of 20 | 0 of 20 | - |
| burn, private holding | fake | 34 | 2,828 | - | 0.7 / 0.8 / 0.8; 15 | 0 of 20 | 0 of 20 | - |
| release, NOut of the release statement | - | - | - | - | - | - | - | - |
| release, naive NOut = burnId | - | - | - | - | - | - | - | - |

The three check columns are computed by this script from the public bytes alone (the claim parsed and hashed by RISC Zero's rules, the seal's output words decoded from Montgomery form).

| step | proof field | bytes | distinct across the records | class |
|---|---|---|---:|---|
| claim, private (default) | `proof.claim` | 33 | 20 of 20 | UNCLASSIFIED |
| claim, private (default) | `proof.kind` | 1 | 1 of 20 | constant |
| claim, private (default) | `proof.length` | 4 | 1 of 20 | constant |
| claim, private (default) | `witness_set.signatures` | 4 | 1 of 20 | constant |
| burn, private holding | `proof.claim` | 33 | 20 of 20 | UNCLASSIFIED |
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


