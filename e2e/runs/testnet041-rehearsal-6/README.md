# testnet041-rehearsal-6: run-021 rehearsed on a local LEZ v0.4.1 zone (a Logos Blockchain node, one sequencer), its schedule compressed, in follow-head mode

Written by `lez/testnet04/run-021.sh` (`record021.py`) at 2026-12-18T21:27:47Z; every figure below is from the files of this directory. **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h): every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result).

| | |
|---|---|
| endpoint | http://localhost4:19680 (a local zone: a rehearsal) |
| zone id | `32f7e0036a34ae77f468f0cadf319347a8433c0e949ed39cde0d096fe0d87de7` |
| channel | `0101010101010101010101010101010101010101010101010101010101010101` |
| payer | `GM2HBMHSVh7t5q1xBtWnNrukSTVsC1jovb5FounJZohV` (deposit code `6nfK8dHtEg6tsLTQwQ3r8HgXKGvhGibYoXjjHFDfS63bfFw`) |
| daemon key | `7RNwU4LMQzPyERtZC3wv8j3ZdBMye2XGCUNKoRPvWJA8` (deposit code `6nfUoKJigJuLnCr39Bov6Jtyd39kLnMxdor3v4B7upRD3Wk`) |
| attestation program | `GRqXTQCFnqWtrfAQJBNW1qevRK8xiUNuA4X5DDQB1ohx` |
| Sepolia instance | `2a519e6428db19ada87962d9b480ad7fddc6786b30ef1d07b6084f8cb80895b7`, from checkpoint `5130287b0bfb5268f328afd9a4239ba5596b1bc852d8dd65c44a6f5d49ae384d` (slot 11824224) |
| newest finalized slot | 11,824,511 (`state/sessions.tsv`, session ended 2026-12-18T21:21:07Z) |
| first and last event | 2026-12-18T20:18:56Z to 2026-12-18T21:27:47Z (`state/run021-events.tsv`) |

## What ran and where

- **Network:** http://localhost4:19680, a local zone on this machine (a Logos Blockchain node 0.4.0 and LEZ's sequencer v0.4.1 on loopback ports): a rehearsal.
- **Tools:** frozen into the run's kit at 2026-12-18T20:18:56Z from commit `7d1b455ba2bef235f3b87b05e3a17fc938074fe7` (0 uncommitted paths): ferrata-day1 sha256 `0b922452795b13d285621dff051267e6519f5e51d1dc1f457140046f9c99a915`, ferrata-updater sha256 `70d071c5bf53d22d7829ec172f1e2f795d2905633b7807120d10af21dbc3636d`, RISC Zero's risc0-r0vm 3.1.0 (`tools.sha256`, `kit/SOURCE`). Built against LEZ v0.4.1.
- **Command:** `lez/testnet04/run-021.sh start http://localhost4:19680`, first at 2026-12-18T20:18:56Z (`state/run021-events.tsv`; the run's settings: `kit/run021.env`).
- **Where:** one PC, one updater daemon, one daemon key. The daemon ran in sessions (`run-021.sh sessions`, tmux session `t041-run021-rh-updater`): 2 sessions, one every 16 min, each at most 14 min. Beside it, `run-021.sh recheck-loop` (tmux session `t041-run021-rh-recheck`) ran recheck-final every 6 min (`kit/run021.env`).
- **Sources:** Sepolia's beacon chain through Lodestar's light-client API (ChainSafe), publicnode confirming each finalized header (`min_agreeing = 2`); Sepolia's execution state through public `eth_getProof` APIs (`state/fetch/requests.tsv`). Every request without a personal detail (a generic User-Agent).

## The program and its image id

- Header account `GRqXTQCFnqWtrfAQJBNW1qevRK8xiUNuA4X5DDQB1ohx`, immutable: yes (`state/verify.json`).
- Image id `2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2` on chain; the binary's `2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2`, sha256 `40a53a3cbcb10af6e5e24bfc3419eecdb17d91bb47e2742ae2449b8be241b7b4`, 7 segments; on chain byte for byte the same: yes. The build: lez/results/v0.4.1/ids-v0.4.1.tsv (scripts/reproduce-image-ids.sh with LEZ v0.4.1).
- The network's built-in programs the same as LEZ v0.4.1's: yes (`state/discover.json`, `builtins_vs_reference`).

## The instance and its checkpoint

- Instance id `2a519e6428db19ada87962d9b480ad7fddc6786b30ef1d07b6084f8cb80895b7`, account `9PLo69Gdxm7hYUzTS2nFmNT498D97vu5h2nNakimwrLe`; chain id 11155111 (Sepolia), preset sepolia, layout gloas, 2 adoption parts (`state/instance.json`).
- Bootstrap checkpoint: block root `0x5130287b0bfb5268f328afd9a4239ba5596b1bc852d8dd65c44a6f5d49ae384d`, slot 11,824,224, sync-committee period 1443; fetched 2026-12-18T20:23:06Z from https://lodestar-sepolia.chainsafe.io (`state/init/chain.json`, `bootstrap.ssz`).
- The root, and that it was finalized, at three beacon providers before Init was signed:
  - https://lodestar-sepolia.chainsafe.io: root `0x5130287b0bfb5268f328afd9a4239ba5596b1bc852d8dd65c44a6f5d49ae384d`, finalized slot 11,824,224
  - https://ethereum-sepolia-beacon-api.publicnode.com: root `0x5130287b0bfb5268f328afd9a4239ba5596b1bc852d8dd65c44a6f5d49ae384d`, finalized slot 11,824,224
  - https://beacon.sepolia.ethpandaops.io: root `0x5130287b0bfb5268f328afd9a4239ba5596b1bc852d8dd65c44a6f5d49ae384d`, finalized slot 11,824,224
- Weak-subjectivity bound: the checkpoint is usable until 2027-01-03T12:56:00Z (3532 epochs).
- At the last verify (2026-12-18T21:21:35Z): active yes, 4 updates applied, finalized slot 11,824,511.

## Stages

| stage | signed | settled | applied | blocks | bytes | exec gas | storage gas | fees | settled on | Finalized |
|---|---|---|---|---|---|---|---|---|---|---|
| deploy-program | 8 | 8 | 8 | 5, 6, 7, 8, 9, 10, 11, 12 | 614,549 | 1,119,646 | 614,549 | 13,873,560 | head | 8 of 8 |
| init | 1 | 1 | 1 | 13 | 1,742 | 117,636 | 1,742 | 955,024 | head | 1 of 1 |
| attest | 1 | 1 | 1 | 48 | 6,605 | 258,054 | 6,605 | 2,117,272 | head | 1 of 1 |

## The attestation

- Vault `0x19499061cec0bac2a3e1869ba5ae6b403aa82787` on Sepolia (chain id 11155111), under the instance's record of slot 11,824,224: execution block 12,364,922, hash `0x4058970bdae00949af0a52ce615368d4d4695f2a7781368b41db7223156c1ed3`; storage root `0xf9b7ebbad9adf16366588a80a76ef412c331bfbcb9926abe42d20cdfcfb06a6f` (`state/tx/attest/stage.json`).
- Its slots (FerrataVault: slot 0 the deposit root, slot 1 the leaf count), as `eth_getProof` served them and the program's own function verified them before signing:
  - slot `0x0000000000000000000000000000000000000000000000000000000000000000`: `0x9b3b7293c83bc0a810db542c9b91af758a014a5e3778758d4857a9254bc71e7`
  - slot `0x0000000000000000000000000000000000000000000000000000000000000001`: `0x2`
- Transaction `0f005b89a80d1333e191da5dfcbdf2d538b56d9551ae604ae074ac3234051436`, block 48, applied; recheck-final: Finalized.

## The daemon's sessions

3 sessions (`state/sessions.tsv`), 3 of them applied an update; the daemon sent 13 transactions (`state/daemon/state/ledger/run.tsv`), its key debited 353,605,792 in all.

| started | seconds | result | finalized slot before | after | transactions | applied | debit |
|---|---|---|---|---|---|---|---|
| 2026-12-18T20:23:26Z | 1025 | applied | 0 | 11,824,224 | 7 | 7 | 190,288,512 |
| 2026-12-18T20:56:58Z | 319 | applied | 11,824,224 | 11,824,416 | 3 | 3 | 81,218,024 |
| 2026-12-18T21:12:58Z | 489 | applied | 11,824,416 | 11,824,511 | 3 | 3 | 82,099,256 |

## Every transaction

23 transactions (also `transactions.tsv`). Seconds: from signing to the block it settled in, for the stages (a stage's transactions are signed together, then sent one after another); from submission to its block, for the daemon's (its log). Fees in LEZ's units, as charged (`fee_base`; the daemon's manifest `fee`).

| # | account | transaction | tx id | block | bytes | gas limit | exec gas | fee | max fee | seconds | finality |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | payer | deploy program: WriteSegment 7 of 7 (18936 bytes) | `de97ff447ce9497efd760f7bb3fdd458e443038d6cbf2592eb96cf6d7e38a087` | 5 | 19,661 | 2,000,000 | 0 | 157,288 | 100,000,000 | 20 | Finalized |
| 2 | payer | deploy program: WriteSegment 6 of 7 (98304 bytes) | `ad5671beda6eac396c8096f75d76b31b042efdc5760348423950d20de43df9b3` | 6 | 99,028 | 2,000,000 | 18,942 | 943,760 | 100,000,000 | 51 | Finalized |
| 3 | payer | deploy program: WriteSegment 5 of 7 (98304 bytes) | `a8382b0b03c3fd61ffb9e387a5e59dd43cbb9c3f8bc9a855050808cd4dc58af7` | 7 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 82 | Finalized |
| 4 | payer | deploy program: WriteSegment 4 of 7 (98304 bytes) | `fb026a9efceedeae11f9e7423f1d5b93c1840798230e6c2c77b3e537d48ce5cc` | 8 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 112 | Finalized |
| 5 | payer | deploy program: WriteSegment 3 of 7 (98304 bytes) | `aafece7394934d012687f7cc772b37b2518b86a7cd684b1535c8bd0b0a085e03` | 9 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 138 | Finalized |
| 6 | payer | deploy program: WriteSegment 2 of 7 (98304 bytes) | `d1fedf426eb61e678ee425d590ee9b44bca17f649221dfe9ba22a3a8decac4ce` | 10 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 168 | Finalized |
| 7 | payer | deploy program: WriteSegment 1 of 7 (98304 bytes) | `456304d8f3697d834beb31549e63d828f20c9d66f5b2bac3258b7ffa599ed488` | 11 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 199 | Finalized |
| 8 | payer | deploy program: CreateHeader (immutable) at GRqXTQCFnqWtrfAQJBNW1qevRK8xiUNuA4X5DDQB1ohx | `87af7a36a42cdd4c0dc19b63246446ac9723e2f0c4664f712cf786b4155e78d2` | 12 | 720 | 2,000,000 | 608,994 | 4,877,712 | 100,000,000 | 230 | Finalized |
| 9 | payer | Init (Sepolia, Gloas layout) | `7c71ff9e6c462eb2fcbc80ba907ea5be8f0bd5cc8bf23a5fdde0bcda85c7094d` | 13 | 1,742 | 4,800,000 | 117,636 | 955,024 | 100,000,000 | 20 | Finalized |
| 10 | daemon | sepolia init adopt 1/2 | `0f1513b32ef7b8f9ace59d37c544b6bca0f7960213ef81c840bb26c68067ac25` | 18 | 25,055 | 4,800,000 | 3,396,726 | 27,374,248 | 100,000,000 | 30.8 | Finalized |
| 11 | daemon | sepolia init adopt 2/2 | `094bad383bb0cb13ffb6b7789d65c4555cf85d89efa5cb6ee09ce986f3e948bd` | 23 | 25,152 | 4,800,000 | 3,481,335 | 28,051,896 | 100,000,000 | 26.1 | Finalized |
| 12 | daemon | sepolia fin 11821056 Open | `112abacd7080c9f8ca03de1f8cacd6bab05d00ee1f1fb10a14e0e5e4d772f70d` | 25 | 15,846 | 4,800,000 | 2,962,487 | 23,826,664 | 100,000,000 | 20.9 | Finalized |
| 13 | daemon | sepolia fin 11821056 Miller | `0d187a423bf89983a0d73122417989c1c3c54072824ad6ac23b3ee3683b217c3` | 27 | 441 | 4,800,000 | 3,309,537 | 26,479,824 | 100,000,000 | 20.8 | Finalized |
| 14 | daemon | sepolia fin 11821056 adopt 1/2 | `2adf9857efe03ea92a73e4150dc747ad6ee7a1e0c6282f0acb05bf7a547af9a6` | 33 | 25,022 | 4,800,000 | 3,408,091 | 27,464,904 | 100,000,000 | 30.8 | Finalized |
| 15 | daemon | sepolia fin 11821056 adopt 2/2 | `ee3532da36e6ca0dec54d9114c8eb79982e0acc0f2ff3338c8ad9f58c36bdb65` | 40 | 25,022 | 4,800,000 | 3,415,283 | 27,522,440 | 100,000,000 | 30.8 | Finalized |
| 16 | daemon | sepolia fin 11821056 Finish | `9431efb5906dfc2815a80008a64c840ed2bdbdd56f1dd6c97a184ff8e3fab7bd` | 46 | 506 | 4,800,000 | 3,695,561 | 29,568,536 | 100,000,000 | 31.0 | Finalized |
| 17 | payer | Attest: the vault's slots 0 and 1 under header(2a519e64, 11824224) | `0f005b89a80d1333e191da5dfcbdf2d538b56d9551ae604ae074ac3234051436` | 48 | 6,605 | 2,000,000 | 258,054 | 2,117,272 | 100,000,000 | 16 | Finalized |
| 18 | daemon | sepolia fin 11824416 Open | `14f25188b31e6bc3bed24c357dcaa9a8b18249ab57bd79d01db5dd26b7b710a6` | 83 | 18,070 | 4,800,000 | 3,104,108 | 24,977,424 | 100,000,000 | 21.6 | Finalized |
| 19 | daemon | sepolia fin 11824416 Miller | `0336efee6178cd68c652b814134a431461bfdd06718f14dee3c93f4ed4b6239d` | 86 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 26.9 | Finalized |
| 20 | daemon | sepolia fin 11824416 Finish | `f92177de548bda7e9a5e084aca836f397c430960addcc7a48fcafb87b9551b4f` | 90 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 21.2 | Finalized |
| 21 | daemon | sepolia fin 11824511 Open | `0aa356d2416a3427edd6793352298f5f3c76a15e55caae213634a7b2a59c6aa8` | 116 | 19,606 | 4,800,000 | 3,212,726 | 25,858,656 | 100,000,000 | 16.2 | Finalized |
| 22 | daemon | sepolia fin 11824511 Miller | `82a32b3c753fe78d50f829e9b9c733b5be3cda5a49675f59edcb91dcfe18ce2f` | 124 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 26.0 | Finalized |
| 23 | daemon | sepolia fin 11824511 Finish | `fad40ce85bfdca0d86b49c04748fcbfd056b4995370cb8038feb736eb1db6251` | 126 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 21.6 | Finalized |

## Timings

| step | at | after the start |
|---|---|---|
| start | 2026-12-18T20:18:56Z | 0 s |
| (a) the program deployed | 2026-12-18T20:22:58Z | 4 min 2 s |
| (b) Init applied | 2026-12-18T20:23:26Z | 4 min 30 s |
| the first update applied (its Finish) | 2026-12-18T20:40:00Z | 21 min 4 s |
| the first session ended | 2026-12-18T20:40:31Z | 21 min 35 s |
| (d) the attestation applied | 2026-12-18T20:40:58Z | 22 min 2 s |
| verify | 2026-12-18T20:40:58Z | 22 min 2 s |

- Sessions: 3; shortest 5 min 19 s, median 8 min 9 s, longest 17 min 5 s (`state/sessions.tsv`).
- The daemon's transactions, submission to block: 13; median 26.0 s, longest 31.0 s (`state/daemon/daemon.log`).
- The stages' transactions, signing to block: median 97.0 s, longest 230 s.
- The updater ran from 2026-12-18T20:23:26Z to 2026-12-18T21:21:07Z: 57 min 41 s.

## LEZ fees

- The payer (day one's stages): 16,945,856 in all; deploy-program 13,873,560, init 955,024, attest 2,117,272.
- The daemon key: 353,605,792 in all over 13 transactions; Adopt part 4 × (mean 27,603,372), Finish 3 × (mean 29,719,005), Miller 3 × (mean 26,457,514), Open 3 × (mean 24,887,581).
- Base fees seen (execution, storage): 8/8.
- The largest maximum fee any transaction declared: 100,000,000 (the run's cap: 100,000,000).
- Balances: first read 2026-12-18T20:19:02Z: payer 20,000,000,000, daemon key 20,000,000,000; last read 2026-12-18T21:12:58Z: payer 19,983,054,144, daemon key 19,728,493,464 (`state/balances.jsonl`).

## Finality, read again later

`recheck-final` at 2026-12-18T21:27:47Z: 23 Finalized of 23 recorded transactions (`state/finality.tsv`).

**The follow-head note.** In follow-head mode a transaction counts as settled once a block at the sequencer's head holds it; Bedrock finalizes that block about 7.8 h later on this network. Until then a sequencer could still replace the block. So every figure above that says applied means applied at the head, and the finality column (`recheck-final`) is the second look: Finalized in the same block, not final yet, or moved.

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
- [ok] deploy-program 07 deploy program: CreateHeader (immutable) at GRqXTQCFnqWtrfAQJBNW1qevRK8xiUNuA4X5DDQB1ohx
- [ok] init 00 Init (Sepolia, Gloas layout)
- [ok] attest 00 Attest: the vault's slots 0 and 1 under header(2a519e64, 11824224)
- [ok] instance exists with the recorded id and configuration
- [ok] instance active (committee adopted)
- [ok] instance applied at least 1 jobs (the daemon follows Sepolia)
- [ok] attestation: the verdict computed natively on the record equals eth_getProof's values; the transaction applied with an event (its content not compared)
- [ok] finalized header canonical at publicnode

## Scrubbing

Every file was scrubbed as it was copied (`record021.py`: this machine's paths, URL credentials, keys and tokens); no key file, wallet storage or follower state is copied, nor a deployment's signed bytes (the program's segments: on chain, and rebuilt byte for byte by scripts/reproduce-image-ids.sh; each one's hash, signers, nonces and size are in its `NN.json`). `scrub.txt`: `ferrata-day1 secrets-check` (every key of the run's key directory searched for in every file) and scripts/scrub_records.py --check-only on this directory.

## Re-check

```sh
python3 -I -m json.tool e2e/runs/testnet041-rehearsal-6/run.json
lez/testnet04/run-021.sh recheck-final http://localhost4:19680   # read-only: every recorded block Finalized?
lez/testnet04/day1.sh verify http://localhost4:19680             # read-only: the program, the instance, the attestation
```
