# testnet041-rehearsal-4: run-021 rehearsed on a local LEZ v0.4.1 zone (a Logos Blockchain node, one sequencer), its schedule compressed, in follow-head mode

Written by `lez/testnet04/run-021.sh` (`record021.py`) at 2026-12-18T18:39:01Z; every figure below is from the files of this directory. **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h): every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result).

| | |
|---|---|
| endpoint | http://localhost4:19680 |
| zone id | `194c223b47922655812bdf04f6c6bbd9ac008bc811ada64d471ce95a88ced242` |
| channel | `0101010101010101010101010101010101010101010101010101010101010101` |
| payer | `G4jX2gdimfEUpLaeEzpENPSxvseKmWjzFEKJNd33kt9m` (deposit code `6nfPoKfy2oawzyzgTCVn36ZnHLNbxEk6FWNgo5eqhsQNv5x`) |
| daemon key | `B4oGAZSnBxaF6u3CW9bwwPLkTdyoXagpewJnR8nLGFFe` (deposit code `6nfLCMwaLVtCk5Qi2wTAKaswB5xeNGWTxMytCiyY8HWNK8x`) |
| attestation program | `BRXAFWP733CbhWFpmiWmWsw6a2ZfULujJ2rSHV98FRxJ` |
| Sepolia instance | `a1418561e2f27eb9b630964e033e4343db6f07ce7f84f3522152dfc47016e91b`, from checkpoint `9130e64c79978dc7c7a4deedd99c69deee1a6d3a7e5b4f26dd8e35bd362a2247` (slot 11823296) |
| first and last event | 2026-12-18T17:12:21Z to 2026-12-18T18:39:01Z (`state/run021-events.tsv`) |

## Stages

| stage | signed | settled | applied | blocks | bytes | exec gas | storage gas | fees | settled on | Finalized |
|---|---|---|---|---|---|---|---|---|---|---|
| attest | 1 | 1 | 1 | 43 | 6,456 | 249,594 | 6,456 | 2,048,400 | head | 1 of 1 |
| deploy-program | 8 | 8 | 8 | 5, 6, 7, 8, 9, 10, 11, 12 | 614,549 | 1,119,646 | 614,549 | 13,873,560 | head | 8 of 8 |
| init | 1 | 1 | 1 | 13 | 1,742 | 117,636 | 1,742 | 955,024 | head | 1 of 1 |

## The daemon's sessions

4 sessions (`state/sessions.tsv`), 4 of them applied an update; the daemon sent 16 transactions (`state/daemon/state/ledger/run.tsv`), its key debited 429,995,936 in all.

| started | seconds | result | finalized slot before | after | transactions | applied | debit |
|---|---|---|---|---|---|---|---|
| 2026-12-18T17:16:53Z | 874 | applied | 0 | 11823296 | 7 | 7 | 190288512 |
| 2026-12-18T17:49:55Z | 393 | applied | 11823296 | 11823296 | 3 | 3 | 79902944 |
| 2026-12-18T18:07:55Z | 483 | applied | 11823456 | 11823456 | 3 | 3 | 79902944 |
| 2026-12-18T18:25:55Z | 424 | applied | 11823584 | 11823584 | 3 | 3 | 79901536 |

## Finality, read again later

`recheck-final` at 2026-12-18T18:39:01Z: 26 Finalized of 26 recorded transactions (`state/finality.tsv`).

## Checks

- [ok] program deployed byte for byte (image id, every segment, immutable)
- [ok] deploy-program 00 deploy program: WriteSegment 7 of 7 (18936 bytes)
- [ok] deploy-program 01 deploy program: WriteSegment 6 of 7 (98304 bytes)
- [ok] deploy-program 02 deploy program: WriteSegment 5 of 7 (98304 bytes)
- [ok] deploy-program 03 deploy program: WriteSegment 4 of 7 (98304 bytes)
- [ok] deploy-program 04 deploy program: WriteSegment 3 of 7 (98304 bytes)
- [ok] deploy-program 05 deploy program: WriteSegment 2 of 7 (98304 bytes)
- [ok] deploy-program 06 deploy program: WriteSegment 1 of 7 (98304 bytes)
- [ok] deploy-program 07 deploy program: CreateHeader (immutable) at BRXAFWP733CbhWFpmiWmWsw6a2ZfULujJ2rSHV98FRxJ
- [ok] init 00 Init (Sepolia, Gloas layout)
- [ok] attest 00 Attest: the vault's slots 0 and 1 under header(a1418561, 11823296)
- [ok] instance exists with the recorded id and configuration
- [ok] instance active (committee adopted)
- [ok] instance applied at least 1 jobs (the daemon follows Sepolia)
- [ok] attestation: the verdict computed natively on the record equals eth_getProof's values; the transaction applied with an event (its content not compared)
- [ok] finalized header canonical at publicnode

## Scrubbing

Every file was scrubbed as it was copied (`record021.py`: this machine's paths, URL credentials, keys and tokens); no key file, wallet storage or follower state is copied, nor a deployment's signed bytes (the program's segments: on chain, and rebuilt byte for byte by scripts/reproduce-image-ids.sh; each one's hash, signers, nonces and size are in its `NN.json`). `scrub.txt`: `ferrata-day1 secrets-check` (every key of the run's key directory searched for in every file) and scripts/scrub_records.py --check-only on this directory.

## Re-check

```sh
python3 -I -m json.tool e2e/runs/testnet041-rehearsal-4/run.json
lez/testnet04/run-021.sh recheck-final http://localhost4:19680   # read-only: every recorded block Finalized?
lez/testnet04/day1.sh verify http://localhost4:19680             # read-only: the program, the instance, the attestation
```
