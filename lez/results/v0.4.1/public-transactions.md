# The public run's private claims and burns under LEZ v0.4.1's proof check

`lez/harness/tests/lez041_public_txs.rs`: `PrivacyPreservingTransaction::has_valid_proof` of LEZ v0.4.1, RISC Zero 3.1.0's verifier, on transactions of our run that LEZ's public testnet applied, each with its real receipt. All 38 are accepted as they were sent.

## One byte changed

| Transaction | bytes | of them under the proof | changed, one at a time | refused by the proof check | no transaction any more | bytes of the seal changed, all refused | bytes of the receipt after the seal changed, all but three refused |
|---|---|---|---|---|---|---|---|
| `claim-22380-2f7790e6` | 238642 | 15383 | 15383 | 15206 | 177 | 13099 | 374 |
| `burn-22443-89457105` | 237953 | 14824 | 14824 | 14671 | 153 | 13099 | 374 |

The three are the high bytes of the index in the receipt's inclusion proof (32 bits for a tree of eight levels): RISC Zero's check never reads them. They say nothing about the transaction: with them changed LEZ sees the same proof of the same message, under another hash.

## One field changed

| Field | transactions, each refused |
|---|---|
| a declared public actor left out | 38 |
| a new note given to another owner (its commitment) | 38 |
| a private action left out | 38 |
| the ciphertext its owner finds it by | 38 |
| the first public call left out | 38 |
| the first public call's message (its last byte) | 38 |
| the first public call's receiver | 38 |
| the first public call's sender | 38 |
| the producer's tip | 38 |
| the program the proof ran | 38 |
| the spent note's nullifier | 38 |
| the state root the spent note is under | 38 |
| what stays of the fee if the public part fails | 38 |
| where the unused fee goes | 38 |
