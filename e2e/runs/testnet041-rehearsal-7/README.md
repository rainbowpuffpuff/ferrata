# testnet041-rehearsal-7: run-021 rehearsed on a local LEZ v0.4.1 zone (a Logos Blockchain node, one sequencer), its schedule compressed, in follow-head mode

Written by `lez/testnet04/run-021.sh` (`record021.py`) at 2026-12-18T22:55:34Z; every figure below is from the files of this directory. **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h): every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result).

| | |
|---|---|
| endpoint | http://localhost4:19680 (a local zone: a rehearsal) |
| zone id | `4fdab8e7fc611d581fe97e3a5c34bb82a90978ca4b7a10825a6dda12c36b9b6b` |
| channel | `0101010101010101010101010101010101010101010101010101010101010101` |
| payer | `AzieZHWTYnLU5mH4SFQ6uDGJz1UTo6eZno17iQ5fVmSc` (deposit code `6nfQxHANSAwrNdgL6MzhRPm3cYjGJiiEUx2jkEJeGp13kg9`) |
| daemon key | `8iGjLHuZKK3Wbx1nsaoPrCd1ao2mrfcez5NUYncXJEv1` (deposit code `6nfUNgm3WcbaSDwkCPRKLbcHQDzVVieYweeJ7BPkngdFqXZ`) |
| attestation program | `87mASojqNePeGDCQj1ESoGDa113Cdu4159tLzsuXKrAD` |
| Sepolia instance | `6bc629c20d7f81f74d1712fab15fea05dfed03a4ae9982f81d9e0db9b76fe8a8`, from checkpoint `42f4681ffa167ceddbab27bf242a89c785d11f1547018a87634c3c860a34f416` (slot 11824640) |
| newest finalized slot | 11,824,928 (`state/sessions.tsv`, session ended 2026-12-18T22:48:54Z) |
| first and last event | 2026-12-18T21:42:42Z to 2026-12-18T22:55:34Z (`state/run021-events.tsv`) |

## What ran and where

- **Network:** http://localhost4:19680, a local zone on this machine (a Logos Blockchain node 0.4.0 and LEZ's sequencer v0.4.1 on loopback ports): a rehearsal.
- **Tools:** frozen into the run's kit at 2026-12-18T21:42:42Z from commit `03cda2ccb51d08fcc8715abb7fe735be6c90192d` (0 uncommitted paths): ferrata-day1 sha256 `f47f22caee46f1aa3c1ca61198a98eded1c61ed059541a6b1ab853c7af9b0c99`, ferrata-updater sha256 `b8bd1185b2a415c3c029c43f12c3b7bc1bc1fa6e5d1ecc745de53149b2452fb3`, RISC Zero's risc0-r0vm 3.1.0 (`tools.sha256`, `kit/SOURCE`). Built against LEZ v0.4.1.
- **Command:** `lez/testnet04/run-021.sh start http://localhost4:19680`, first at 2026-12-18T21:42:42Z (`state/run021-events.tsv`; the run's settings: `kit/run021.env`).
- **Where:** one PC, one updater daemon, one daemon key. The daemon ran in sessions (`run-021.sh sessions`, tmux session `t041-run021-rh-updater`): 2 sessions, one every 16 min, each at most 14 min. Beside it, `run-021.sh recheck-loop` (tmux session `t041-run021-rh-recheck`) ran recheck-final every 6 min (`kit/run021.env`).
- **Sources:** Sepolia's beacon chain through Lodestar's light-client API (ChainSafe), publicnode confirming each finalized header (`min_agreeing = 2`); Sepolia's execution state through public `eth_getProof` APIs (`state/fetch/requests.tsv`). Every request without a personal detail (a generic User-Agent).

## The program and its image id

- Header account `87mASojqNePeGDCQj1ESoGDa113Cdu4159tLzsuXKrAD`, immutable: yes (`state/verify.json`).
- Image id `2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2` on chain; the binary's `2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2`, sha256 `40a53a3cbcb10af6e5e24bfc3419eecdb17d91bb47e2742ae2449b8be241b7b4`, 7 segments; on chain byte for byte the same: yes. The build: lez/results/v0.4.1/ids-v0.4.1.tsv (scripts/reproduce-image-ids.sh with LEZ v0.4.1).
- The network's built-in programs the same as LEZ v0.4.1's: yes (`state/discover.json`, `builtins_vs_reference`).

## The instance and its checkpoint

- Instance id `6bc629c20d7f81f74d1712fab15fea05dfed03a4ae9982f81d9e0db9b76fe8a8`, account `An2oepeeZdhcxw2owHwWuW2m2nxxYtcpM66bcJjByrGY`; chain id 11155111 (Sepolia), preset sepolia, layout gloas, 2 adoption parts (`state/instance.json`).
- Bootstrap checkpoint: block root `0x42f4681ffa167ceddbab27bf242a89c785d11f1547018a87634c3c860a34f416`, slot 11,824,640, sync-committee period 1443; fetched 2026-12-18T21:48:12Z from https://lodestar-sepolia.chainsafe.io (`state/init/chain.json`, `bootstrap.ssz`).
- The root, and that it was finalized, at three beacon providers before Init was signed:
  - https://lodestar-sepolia.chainsafe.io: root `0x42f4681ffa167ceddbab27bf242a89c785d11f1547018a87634c3c860a34f416`, finalized slot 11,824,640
  - https://ethereum-sepolia-beacon-api.publicnode.com: root `0x42f4681ffa167ceddbab27bf242a89c785d11f1547018a87634c3c860a34f416`, finalized slot 11,824,640
  - https://beacon.sepolia.ethpandaops.io: root `0x42f4681ffa167ceddbab27bf242a89c785d11f1547018a87634c3c860a34f416`, finalized slot 11,824,672
- Weak-subjectivity bound: the checkpoint is usable until 2027-01-03T14:19:12Z (3532 epochs).
- At the last verify (2026-12-18T22:49:22Z): active yes, 4 updates applied, finalized slot 11,824,928.

## Stages

| stage | signed | settled | applied | blocks | bytes | exec gas | storage gas | fees | settled on | Finalized |
|---|---|---|---|---|---|---|---|---|---|---|
| deploy-program | 8 | 8 | 8 | 6, 7, 8, 9, 10, 11, 12, 13 | 614,549 | 1,119,646 | 614,549 | 13,873,560 | head | 8 of 8 |
| init | 1 | 1 | 1 | 17 | 1,742 | 117,636 | 1,742 | 955,024 | head | 1 of 1 |
| attest | 1 | 1 | 1 | 52 | 6,591 | 259,673 | 6,591 | 2,130,112 | head | 1 of 1 |

## The attestation

- Vault `0x19499061cec0bac2a3e1869ba5ae6b403aa82787` on Sepolia (chain id 11155111), under the instance's record of slot 11,824,640: execution block 12,365,308, hash `0xda3293b638b6b44ccc84e378c04b065d3c1d0aaca8c212f35a9cdb749e96b6cc`; storage root `0xf9b7ebbad9adf16366588a80a76ef412c331bfbcb9926abe42d20cdfcfb06a6f` (`state/tx/attest/stage.json`).
- Its slots (FerrataVault: slot 0 the deposit root, slot 1 the leaf count), as `eth_getProof` served them and the program's own function verified them before signing:
  - slot `0x0000000000000000000000000000000000000000000000000000000000000000`: `0x9b3b7293c83bc0a810db542c9b91af758a014a5e3778758d4857a9254bc71e7`
  - slot `0x0000000000000000000000000000000000000000000000000000000000000001`: `0x2`
- Transaction `d6310ca6e361244bfa31c9bbdea88e67cbad09049114dd6896f230ad58a4aecd`, block 52, applied; recheck-final: Finalized.

## The daemon's sessions

3 sessions (`state/sessions.tsv`), 3 of them applied an update; the daemon sent 13 transactions (`state/daemon/state/ledger/run.tsv`), its key debited 350,753,552 in all.

| started | seconds | result | finalized slot before | after | transactions | applied | debit |
|---|---|---|---|---|---|---|---|
| 2026-12-18T21:48:44Z | 1144 | applied | 0 | 11,824,640 | 7 | 7 | 190,288,512 |
| 2026-12-18T22:24:16Z | 373 | applied | 11,824,640 | 11,824,832 | 3 | 3 | 80,561,696 |
| 2026-12-18T22:40:15Z | 519 | applied | 11,824,832 | 11,824,928 | 3 | 3 | 79,903,344 |

## Every transaction

23 transactions (also `transactions.tsv`). Seconds: from signing to the block it settled in, for the stages (a stage's transactions are signed together, then sent one after another); from submission to its block, for the daemon's (its log). Fees in LEZ's units, as charged (`fee_base`; the daemon's manifest `fee`).

| # | account | transaction | tx id | block | bytes | gas limit | exec gas | fee | max fee | seconds | finality |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | payer | deploy program: WriteSegment 7 of 7 (18936 bytes) | `d8b83bb168f635234af8e617983ba19b179b14410feb46b45ae26d03dadfa367` | 6 | 19,661 | 2,000,000 | 0 | 157,288 | 100,000,000 | 21 | Finalized |
| 2 | payer | deploy program: WriteSegment 6 of 7 (98304 bytes) | `7cd53da82eb770e562a4dcf007be9d0bddf9b774dab0d7388d7b0e1a691fa318` | 7 | 99,028 | 2,000,000 | 18,942 | 943,760 | 100,000,000 | 52 | Finalized |
| 3 | payer | deploy program: WriteSegment 5 of 7 (98304 bytes) | `2261e07829a95ab94cd1dabde8e81f313869b113cdfeac6ced2a473d9429766a` | 8 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 82 | Finalized |
| 4 | payer | deploy program: WriteSegment 4 of 7 (98304 bytes) | `9ee2f4c6ac151de413d856ec97cc969425d4d4775b0716f0e677cbae481b9876` | 9 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 113 | Finalized |
| 5 | payer | deploy program: WriteSegment 3 of 7 (98304 bytes) | `f2dfa4ac07f574e17da848086e68c882c033257392e728c947992408c6eca421` | 10 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 139 | Finalized |
| 6 | payer | deploy program: WriteSegment 2 of 7 (98304 bytes) | `0335c9790e034e0b3defd55f3130a2119d8b3b789559cc211792e405dc46f412` | 11 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 169 | Finalized |
| 7 | payer | deploy program: WriteSegment 1 of 7 (98304 bytes) | `71cffe64a6acc52fd2604477edd0a65c16060656db6157e2979b80fd1f40801b` | 12 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 200 | Finalized |
| 8 | payer | deploy program: CreateHeader (immutable) at 87mASojqNePeGDCQj1ESoGDa113Cdu4159tLzsuXKrAD | `81216bf66df2c30db1326083d5d37812d40cad45865de55f8e96046b5eefa547` | 13 | 720 | 2,000,000 | 608,994 | 4,877,712 | 100,000,000 | 231 | Finalized |
| 9 | payer | Init (Sepolia, Gloas layout) | `61ab6aad88d85c453598570f54375cd1d61da049ab5663ca2640b1479e44288b` | 17 | 1,742 | 4,800,000 | 117,636 | 955,024 | 100,000,000 | 31 | Finalized |
| 10 | daemon | sepolia init adopt 1/2 | `6ecc0653f03789101644ae4917758d71796c032a6a583b6f694dd292cc5de529` | 22 | 25,055 | 4,800,000 | 3,396,726 | 27,374,248 | 100,000,000 | 20.8 | Finalized |
| 11 | daemon | sepolia init adopt 2/2 | `453b046dbae0de6bd65a2714fc1e16fc9492360f7fe78e5178a639fc9776dcfe` | 29 | 25,152 | 4,800,000 | 3,481,335 | 28,051,896 | 100,000,000 | 26.0 | Finalized |
| 12 | daemon | sepolia fin 11821056 Open | `0245b712fe6d937c329915de62904d55ede44c4490080613176484b0aecacebf` | 30 | 15,846 | 4,800,000 | 2,962,487 | 23,826,664 | 100,000,000 | 20.9 | Finalized |
| 13 | daemon | sepolia fin 11821056 Miller | `26ab9e963339ee7a60a4547805f63fb605cacdd981a131d741b9c511b47c146f` | 38 | 441 | 4,800,000 | 3,309,537 | 26,479,824 | 100,000,000 | 20.9 | Finalized |
| 14 | daemon | sepolia fin 11821056 adopt 1/2 | `87ad431af27b647876d764ff6c6780a8537a098ba1af0f3b2fd05660819355b6` | 46 | 25,022 | 4,800,000 | 3,408,091 | 27,464,904 | 100,000,000 | 25.8 | Finalized |
| 15 | daemon | sepolia fin 11821056 adopt 2/2 | `f7dfb7784b52d46e57b6d0785dbe061f9c24df8e64d4ef63206861e7df879b14` | 50 | 25,022 | 4,800,000 | 3,415,283 | 27,522,440 | 100,000,000 | 20.9 | Finalized |
| 16 | daemon | sepolia fin 11821056 Finish | `f170179af192fc1e295ec5b3590f185084764736205b470350bdf249ff3008e3` | 51 | 506 | 4,800,000 | 3,695,561 | 29,568,536 | 100,000,000 | 16.1 | Finalized |
| 17 | payer | Attest: the vault's slots 0 and 1 under header(6bc629c2, 11824640) | `d6310ca6e361244bfa31c9bbdea88e67cbad09049114dd6896f230ad58a4aecd` | 52 | 6,591 | 2,000,000 | 259,673 | 2,130,112 | 100,000,000 | 16 | Finalized |
| 18 | daemon | sepolia fin 11824832 Open | `9f910706d38723b5254edbf7d8f05b60e36b4591560e8e722c542a3f4f2e4274` | 88 | 16,918 | 4,800,000 | 3,023,219 | 24,321,096 | 100,000,000 | 26.0 | Finalized |
| 19 | daemon | sepolia fin 11824832 Miller | `23c743fb907da4f9e4df8a6f626a3565e3fdfde59a56bf4e2a4411a93e1c4358` | 90 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 21.0 | Finalized |
| 20 | daemon | sepolia fin 11824832 Finish | `5a761f9f5d41c37df6666c61e6bcb9f4fafb7e06ccbca44fffc06449dec67544` | 96 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 31.0 | Finalized |
| 21 | daemon | sepolia fin 11824928 Open | `d9aecce070ceb6c404af513ce1295783c16820b45747e162e4ac741118e3ba1b` | 122 | 15,766 | 4,800,000 | 2,942,077 | 23,662,744 | 100,000,000 | 31.0 | Finalized |
| 22 | daemon | sepolia fin 11824928 Miller | `17d5c657372340a7306e7b9ab5c8f63655cf3f9a94650b61a1e9992f1059a582` | 129 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 30.9 | Pending |
| 23 | daemon | sepolia fin 11824928 Finish | `ff8e178cc466d57b48245e7fb6b1d138b0f7860293913be1ed29b7e5b5ab0274` | 131 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 21.8 | Pending |

## Timings

| step | at | after the start |
|---|---|---|
| start | 2026-12-18T21:42:42Z | 0 s |
| (a) the program deployed | 2026-12-18T21:46:44Z | 4 min 2 s |
| (b) Init applied | 2026-12-18T21:48:44Z | 6 min 2 s |
| the first update applied (its Finish) | 2026-12-18T22:07:42Z | 25 min 0 s |
| the first session ended | 2026-12-18T22:07:48Z | 25 min 6 s |
| (d) the attestation applied | 2026-12-18T22:08:15Z | 25 min 33 s |
| verify | 2026-12-18T22:08:15Z | 25 min 33 s |

- Sessions: 3; shortest 6 min 13 s, median 8 min 39 s, longest 19 min 4 s (`state/sessions.tsv`).
- The daemon's transactions, submission to block: 13; median 21.8 s, longest 31.0 s (`state/daemon/daemon.log`).
- The stages' transactions, signing to block: median 97.5 s, longest 231 s.
- The updater ran from 2026-12-18T21:48:44Z to 2026-12-18T22:48:54Z: 60 min 10 s.

## LEZ fees

- The payer (day one's stages): 16,958,696 in all; deploy-program 13,873,560, init 955,024, attest 2,130,112.
- The daemon key: 350,753,552 in all over 13 transactions; Adopt part 4 × (mean 27,603,372), Finish 3 × (mean 29,719,005), Miller 3 × (mean 26,457,514), Open 3 × (mean 23,936,834).
- Base fees seen (execution, storage): 8/8.
- The largest maximum fee any transaction declared: 100,000,000 (the run's cap: 100,000,000).
- Balances: first read 2026-12-18T21:42:48Z: payer 20,000,000,000, daemon key 20,000,000,000; last read 2026-12-18T22:40:15Z: payer 19,983,041,304, daemon key 19,729,149,792 (`state/balances.jsonl`).

## Finality, read again later

`recheck-final` at 2026-12-18T22:55:34Z: 21 Finalized, 2 not final yet of 23 recorded transactions (`state/finality.tsv`).

**The follow-head note.** In follow-head mode a transaction counts as settled once a block at the sequencer's head holds it; Bedrock finalizes that block about 7.8 h later on this network. Until then a sequencer could still replace the block. So every figure above that says applied means applied at the head, and the finality column (`recheck-final`) is the second look: Finalized in the same block, not final yet, or moved.

## Head rewinds

The sequencer replaced blocks at its head that a follower had applied; the follower went back to a state it kept on the new chain and followed that (`rewinds.tsv`; lez/live/driver/src/live.rs `Live::rewind`).

| when | follower | it was at | its block's hash | head | last block both chains share | restored at |
|---|---|---|---|---|---|---|
| 2026-12-18T21:51:12Z | the daemon's follower | 19 | `251446d0673c91d1…` | 18 | 17 | 3 |

## What is real and what is a stand-in

A rehearsal: everything as the public run does it, but on a local zone (a Logos Blockchain node 0.4.0 and LEZ's sequencer v0.4.1 on this machine's loopback ports, blocks every 30 s), funded from LEZ's local test accounts. Sepolia's data (the beacon chain, the vault's storage proof) is real, read from the same public providers.

## Checks

- [ok] program deployed byte for byte (image id, every segment, immutable)
- [ok] deploy-program 00 deploy program: WriteSegment 7 of 7 (18936 bytes)
- [ok] deploy-program 01 deploy program: WriteSegment 6 of 7 (98304 bytes)
- [ok] deploy-program 02 deploy program: WriteSegment 5 of 7 (98304 bytes)
- [ok] deploy-program 03 deploy program: WriteSegment 4 of 7 (98304 bytes)
- [ok] deploy-program 04 deploy program: WriteSegment 3 of 7 (98304 bytes)
- [ok] deploy-program 05 deploy program: WriteSegment 2 of 7 (98304 bytes)
- [ok] deploy-program 06 deploy program: WriteSegment 1 of 7 (98304 bytes)
- [ok] deploy-program 07 deploy program: CreateHeader (immutable) at 87mASojqNePeGDCQj1ESoGDa113Cdu4159tLzsuXKrAD
- [ok] init 00 Init (Sepolia, Gloas layout)
- [ok] attest 00 Attest: the vault's slots 0 and 1 under header(6bc629c2, 11824640)
- [ok] instance exists with the recorded id and configuration
- [ok] instance active (committee adopted)
- [ok] instance applied at least 1 jobs (the daemon follows Sepolia)
- [ok] attestation: the verdict computed natively on the record equals eth_getProof's values; the transaction applied with an event (its content not compared)
- [ok] finalized header canonical at publicnode

## Scrubbing

Every file was scrubbed as it was copied (`record021.py`: this machine's paths, URL credentials, keys and tokens); no key file, wallet storage or follower state is copied, nor a deployment's signed bytes (the program's segments: on chain, and rebuilt byte for byte by scripts/reproduce-image-ids.sh; each one's hash, signers, nonces and size are in its `NN.json`). `scrub.txt`: `ferrata-day1 secrets-check` (every key of the run's key directory searched for in every file) and scripts/scrub_records.py --check-only on this directory.

## Re-check

```sh
python3 -I -m json.tool e2e/runs/testnet041-rehearsal-7/run.json
lez/testnet04/run-021.sh recheck-final http://localhost4:19680   # read-only: every recorded block Finalized?
lez/testnet04/day1.sh verify http://localhost4:19680             # read-only: the program, the instance, the attestation
```
