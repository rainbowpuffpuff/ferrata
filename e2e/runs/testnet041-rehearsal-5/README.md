# testnet041-rehearsal-5: run-021 rehearsed on a local LEZ v0.4.1 zone (a Logos Blockchain node, one sequencer), its schedule compressed, in follow-head mode

Written by `lez/testnet04/run-021.sh` (`record021.py`) at 2026-12-18T19:53:27Z; every figure below is from the files of this directory. **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h): every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result).

| | |
|---|---|
| endpoint | http://localhost4:19680 |
| zone id | `7b3bd6ba14e5d4883c89a5f7b402c3e1b6d2d235538fb50493691767258c6326` |
| channel | `0101010101010101010101010101010101010101010101010101010101010101` |
| payer | `J8imE9piM8f47jDosKUkhreZ4qBsp4s6CGVGzaTW7YNe` (deposit code `6nfP2LbeYDZg1qDzJPmAxK3HL4BFhYLPjnBLQibV8w5CJcg`) |
| daemon key | `9t7q4RNezWz1oZHTdXW5vM6NFMwjNcBvUkTHZkd9gcnk` (deposit code `6nfGHQPA73f1ckWDacjd5H139p4DfV5M8PZEkJpCBWuuMdT`) |
| attestation program | `AtQJWgGgqbsCT5iGEFXjaUoerEvU1xRAkM69ot8fYjCR` |
| Sepolia instance | `57775b85655937666d7463360656d8304c0b01e8626709e9104319312e38e2f4`, from checkpoint `992c20830ab9f55c468ff959f58aca8020cda883d2ffa148a78dcf5e1a3f7ff1` (slot 11823743) |
| first and last event | 2026-12-18T18:43:32Z to 2026-12-18T19:53:27Z (`state/run021-events.tsv`) |

## Stages

| stage | signed | settled | applied | blocks | bytes | exec gas | storage gas | fees | settled on | Finalized |
|---|---|---|---|---|---|---|---|---|---|---|
| attest | 1 | 1 | 1 | 51 | 6,455 | 251,259 | 6,455 | 2,061,712 | head | 1 of 1 |
| deploy-program | 8 | 8 | 8 | 5, 6, 7, 8, 9, 10, 11, 12 | 614,549 | 1,119,646 | 614,549 | 13,873,560 | head | 8 of 8 |
| init | 1 | 1 | 1 | 13 | 1,742 | 117,636 | 1,742 | 955,024 | head | 1 of 1 |

## The daemon's sessions

3 sessions (`state/sessions.tsv`), 3 of them applied an update; the daemon sent 13 transactions (`state/daemon/state/ledger/run.tsv`), its key debited 350,095,808 in all.

| started | seconds | result | finalized slot before | after | transactions | applied | debit |
|---|---|---|---|---|---|---|---|
| 2026-12-18T18:48:02Z | 1114 | applied | 0 | 11823743 | 7 | 7 | 190288512 |
| 2026-12-18T19:23:04Z | 409 | applied | 11823743 | 11823936 | 3 | 3 | 79902944 |
| 2026-12-18T19:39:04Z | 489 | applied | 11823936 | 11824032 | 3 | 3 | 79904352 |

## Finality, read again later

`recheck-final` at 2026-12-18T19:53:27Z: 23 Finalized of 23 recorded transactions (`state/finality.tsv`).

## Checks

- [ok] program deployed byte for byte (image id, every segment, immutable)
- [ok] deploy-program 00 deploy program: WriteSegment 7 of 7 (18936 bytes)
- [ok] deploy-program 01 deploy program: WriteSegment 6 of 7 (98304 bytes)
- [ok] deploy-program 02 deploy program: WriteSegment 5 of 7 (98304 bytes)
- [ok] deploy-program 03 deploy program: WriteSegment 4 of 7 (98304 bytes)
- [ok] deploy-program 04 deploy program: WriteSegment 3 of 7 (98304 bytes)
- [ok] deploy-program 05 deploy program: WriteSegment 2 of 7 (98304 bytes)
- [ok] deploy-program 06 deploy program: WriteSegment 1 of 7 (98304 bytes)
- [ok] deploy-program 07 deploy program: CreateHeader (immutable) at AtQJWgGgqbsCT5iGEFXjaUoerEvU1xRAkM69ot8fYjCR
- [ok] init 00 Init (Sepolia, Gloas layout)
- [ok] attest 00 Attest: the vault's slots 0 and 1 under header(57775b85, 11823743)
- [ok] instance exists with the recorded id and configuration
- [ok] instance active (committee adopted)
- [ok] instance applied at least 1 jobs (the daemon follows Sepolia)
- [ok] attestation: the verdict computed natively on the record equals eth_getProof's values; the transaction applied with an event (its content not compared)
- [ok] finalized header canonical at publicnode

## Scrubbing

Every file was scrubbed as it was copied (`record021.py`: this machine's paths, URL credentials, keys and tokens); no key file, wallet storage or follower state is copied, nor a deployment's signed bytes (the program's segments: on chain, and rebuilt byte for byte by scripts/reproduce-image-ids.sh; each one's hash, signers, nonces and size are in its `NN.json`). `scrub.txt`: `ferrata-day1 secrets-check` (every key of the run's key directory searched for in every file) and scripts/scrub_records.py --check-only on this directory.

## Re-check

```sh
python3 -I -m json.tool e2e/runs/testnet041-rehearsal-5/run.json
lez/testnet04/run-021.sh recheck-final http://localhost4:19680   # read-only: every recorded block Finalized?
lez/testnet04/day1.sh verify http://localhost4:19680             # read-only: the program, the instance, the attestation
```
