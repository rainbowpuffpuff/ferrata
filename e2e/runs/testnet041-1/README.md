# testnet041-1: RFP-021's deployment on LEZ's public testnet (LEZ v0.4.1), in follow-head mode

Written by `lez/testnet04/run-021.sh` (`record021.py`) at 2026-12-19T00:10:18Z; every figure below is from the files of this directory. **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h): every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result).

| | |
|---|---|
| endpoint | https://testnet.lez.logos.co (LEZ public testnet) |
| zone id | `52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb` |
| channel | `0404040404040404040404040404040404040404040404040404040404040404` |
| payer | `Ho1McxQwpzGqMGeEtZPb2dFBvEMUae7qyvynNNt5VReR` (deposit code `6nfMSY7TvizCPTKPvtCWvjB68tQ1jeC7NYdyk1fWnBk1T1S`) |
| daemon key | `3e45ee68JktqN716usVWEPuLW2pZcTc6UfZd9H6nCK8d` (deposit code `6nfWoptBx6b2fZwv9btX3tFLgyumFu4g2aFdq9wSMjbYtWn`) |
| attestation program | `A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj` |
| Sepolia instance | `5a4db2492f6d5427b5e6687bddb76bb7e4e94a7067e3c142b06b1a957f3aff79`, from checkpoint `7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944` (slot 11824448) |
| newest finalized slot | 11,825,280 (`state/sessions.tsv`, session ended 2026-12-19T00:10:18Z) |
| first and last event | 2026-12-18T20:46:00Z to 2026-12-19T00:10:18Z (`state/run021-events.tsv`) |

## What ran and where

- **Network:** https://testnet.lez.logos.co, LEZ's public testnet (LEZ v0.4.1).
- **Tools:** frozen into the run's kit at 2026-12-18T22:57:37Z from commit `99e029cb8306aa3d28763560836b017455e37e29` (0 uncommitted paths): ferrata-day1 sha256 `f47f22caee46f1aa3c1ca61198a98eded1c61ed059541a6b1ab853c7af9b0c99`, ferrata-updater sha256 `b8bd1185b2a415c3c029c43f12c3b7bc1bc1fa6e5d1ecc745de53149b2452fb3`, RISC Zero's risc0-r0vm 3.1.0 (`tools.sha256`, `kit/SOURCE`). Built against LEZ v0.4.1.
- **Kits:** the kit was frozen 2 times (`state/run021-events.tsv`, events `kit`): at 2026-12-18T20:46:00Z from commit `7d1b455b` (ferrata-day1 `0b922452795b13d2…`, ferrata-updater `70d071c5bf53d22d…`; set aside as `STATE/kit-7d1b455b-20261218T225735Z`); at 2026-12-18T22:57:37Z from commit `99e029cb`. Each transaction was made with the kit frozen last before it (the kit's tools and scripts are stopped and replaced only between sessions).
- **Command:** `lez/testnet04/run-021.sh start https://testnet.lez.logos.co`, first at 2026-12-18T20:46:00Z (`state/run021-events.tsv`; the run's settings: `kit/run021.env`).
- **Where:** one PC, one updater daemon, one daemon key. The daemon ran in sessions (`run-021.sh sessions`, tmux session `t041-run021-updater`): 84 sessions, one every 120 min, each at most 80 min. Beside it, `run-021.sh recheck-loop` (tmux session `t041-run021-recheck`) ran recheck-final every 120 min (`kit/run021.env`).
- **Sources:** Sepolia's beacon chain through Lodestar's light-client API (ChainSafe), publicnode confirming each finalized header (`min_agreeing = 2`); Sepolia's execution state through public `eth_getProof` APIs (`state/fetch/requests.tsv`). Every request without a personal detail (a generic User-Agent).

## The program and its image id

- Header account `A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj`, immutable: yes (`state/verify.json`).
- Image id `2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2` on chain; the binary's `2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2`, sha256 `40a53a3cbcb10af6e5e24bfc3419eecdb17d91bb47e2742ae2449b8be241b7b4`, 7 segments; on chain byte for byte the same: yes. The build: lez/results/v0.4.1/ids-v0.4.1.tsv (scripts/reproduce-image-ids.sh with LEZ v0.4.1).
- The network's built-in programs the same as LEZ v0.4.1's: yes (`state/discover.json`, `builtins_vs_reference`).

## The instance and its checkpoint

- Instance id `5a4db2492f6d5427b5e6687bddb76bb7e4e94a7067e3c142b06b1a957f3aff79`, account `5DWMPoEQZWvjJLRgyEmyppNsoemsEdL6wghJhJ3sZZYw`; chain id 11155111 (Sepolia), preset sepolia, layout gloas, 2 adoption parts (`state/instance.json`).
- Bootstrap checkpoint: block root `0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944`, slot 11,824,448, sync-committee period 1443; fetched 2026-12-18T21:03:54Z from https://lodestar-sepolia.chainsafe.io (`state/init/chain.json`, `bootstrap.ssz`).
- The root, and that it was finalized, at three beacon providers before Init was signed:
  - https://lodestar-sepolia.chainsafe.io: root `0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944`, finalized slot 11,824,448
  - https://ethereum-sepolia-beacon-api.publicnode.com: root `0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944`, finalized slot 11,824,448
  - https://beacon.sepolia.ethpandaops.io: root `0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944`, finalized slot 11,824,448
- Weak-subjectivity bound: the checkpoint is usable until 2027-01-03T13:40:48Z (3532 epochs).
- At the last verify (2026-12-18T22:58:20Z): active yes, 2 updates applied, finalized slot 11,824,448.

## Stages

| stage | signed | settled | applied | blocks | bytes | exec gas | storage gas | fees | settled on | Finalized |
|---|---|---|---|---|---|---|---|---|---|---|
| deploy-program | 8 | 8 | 8 | 22180, 22182, 22184, 22186, 22187, 22189, 22190, 22192 | 614,549 | 1,119,646 | 614,549 | 13,873,560 | head | 0 of 8 |
| init | 1 | 1 | 1 | 22195 | 1,742 | 117,636 | 1,742 | 955,024 | head | 0 of 1 |
| attest | 1 | 1 | 1 | 22233 | 6,606 | 260,921 | 6,606 | 2,140,216 | head | 0 of 1 |

## The attestation

- Vault `0x19499061cec0bac2a3e1869ba5ae6b403aa82787` on Sepolia (chain id 11155111), under the instance's record of slot 11,824,448: execution block 12,365,129, hash `0xdda7d08da7c5c824494e1a9b0d310598f88145e2e5f8a8de661c4726eaf93738`; storage root `0xf9b7ebbad9adf16366588a80a76ef412c331bfbcb9926abe42d20cdfcfb06a6f` (`state/tx/attest/stage.json`).
- Its slots (FerrataVault: slot 0 the deposit root, slot 1 the leaf count), as `eth_getProof` served them and the program's own function verified them before signing:
  - slot `0x0000000000000000000000000000000000000000000000000000000000000000`: `0x9b3b7293c83bc0a810db542c9b91af758a014a5e3778758d4857a9254bc71e7`
  - slot `0x0000000000000000000000000000000000000000000000000000000000000001`: `0x2`
- Transaction `e467b6b140fc381ee9400a767394f17ee95c7dcd560429bdaf46f3ce3c2409a6`, block 22,233, applied; recheck-final: Pending.

## The daemon's sessions

2 sessions (`state/sessions.tsv`), 2 of them applied an update; the daemon sent 11 transactions (`state/daemon/state/ledger/run.tsv`), its key debited 293,852,392 in all.

| started | seconds | result | finalized slot before | after | transactions | applied | debit |
|---|---|---|---|---|---|---|---|
| 2026-12-18T21:23:04Z | 1415 | applied | 11,824,448 | 11,824,448 | 5 | 5 | 134,862,368 |
| 2026-12-18T23:49:14Z | 1264 | applied | 11,824,448 | 11,825,280 | 4 | 4 | 103,563,880 |

## Every transaction

21 transactions (also `transactions.tsv`). Seconds: from signing to the block it settled in, for the stages (a stage's transactions are signed together, then sent one after another); from submission to its block, for the daemon's (its log). Fees in LEZ's units, as charged (`fee_base`; the daemon's manifest `fee`).

| # | account | transaction | tx id | block | bytes | gas limit | exec gas | fee | max fee | seconds | finality |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | payer | deploy program: WriteSegment 7 of 7 (18936 bytes) | `184ce8b590b9e0b71fa9124f9738d261cef4316caf936beab79dfabbb088dd44` | 22,180 | 19,661 | 2,000,000 | 0 | 157,288 | 100,000,000 | 83 | Pending |
| 2 | payer | deploy program: WriteSegment 6 of 7 (98304 bytes) | `6a759a7eb96678c5d5e0703234187b437b94535cf18b95cf64057892758ea524` | 22,182 | 99,028 | 2,000,000 | 18,942 | 943,760 | 100,000,000 | 322 | Pending |
| 3 | payer | deploy program: WriteSegment 5 of 7 (98304 bytes) | `80987d7eec7169f2527fcd28caf0918bb530686e8b917af93e2475127786b455` | 22,184 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 480 | Pending |
| 4 | payer | deploy program: WriteSegment 4 of 7 (98304 bytes) | `0bad49a44e493d51249a64bcb12fe4d0e22bf4fff89967d4ccdd77e92d78db70` | 22,186 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 527 | Pending |
| 5 | payer | deploy program: WriteSegment 3 of 7 (98304 bytes) | `a9fd8c96436255334d44268be011a9b25da39f4ad3f3104212133013f28a0286` | 22,187 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 629 | Pending |
| 6 | payer | deploy program: WriteSegment 2 of 7 (98304 bytes) | `dfcb1e8c300c0e383e12daefa3154562c11a4844196ceb226fcbcbb96f500311` | 22,189 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 727 | Pending |
| 7 | payer | deploy program: WriteSegment 1 of 7 (98304 bytes) | `4e20c577b5d72cebf4428124606da8ff9fef0c341d7669074748899e78f55682` | 22,190 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 854 | Pending |
| 8 | payer | deploy program: CreateHeader (immutable) at A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj | `58d93e0c05f07d56ca396b25059859699563f77c413884300d33cd0938aa9806` | 22,192 | 720 | 2,000,000 | 608,994 | 4,877,712 | 100,000,000 | 986 | Pending |
| 9 | payer | Init (Sepolia, Gloas layout) | `b0d3eeecac4973b341b5e0c6833a3d9a608676e6b426afa3a381206b07e8ba24` | 22,195 | 1,742 | 4,800,000 | 117,636 | 955,024 | 100,000,000 | 98 | Pending |
| 10 | daemon | sepolia init adopt 1/2 | `78608c98ce9b7801514b0ba66f4b51015d321d67dc854ae7daaec417af3588e1` | 22,196 | 25,055 | 4,800,000 | 3,396,726 | 27,374,248 | 100,000,000 | 41.5 | Pending |
| 11 | daemon | sepolia init adopt 2/2 | `882740e1a6df46240b163562010259a5db8915e9104a15ddf4a9b4dacb3ba2d0` | 22,200 | 25,152 | 4,800,000 | 3,481,335 | 28,051,896 | 100,000,000 | 67.4 | Pending |
| 12 | daemon | sepolia fin 11821056 Open | `c8624a022acc34b52e6dfbd5e760c8d766660a2753bdab066d0963067435b2bc` | 22,221 | 15,846 | 4,800,000 | 2,962,487 | 23,826,664 | 100,000,000 | 61.6 | Pending |
| 13 | daemon | sepolia fin 11821056 Miller | `2a551d8b47a7a1f035d183ea0bed72ab04d0f7de33d392a8c90198205aea183f` | 22,225 | 441 | 4,800,000 | 3,309,537 | 26,479,824 | 100,000,000 | 32.1 | Pending |
| 14 | daemon | sepolia fin 11821056 adopt 1/2 | `80a37bbc2e1e49cccdb3a3097b261097935456e22c74382dfa264101b14069b9` | 22,226 | 25,022 | 4,800,000 | 3,408,091 | 27,464,904 | 100,000,000 | 112.7 | Pending |
| 15 | daemon | sepolia fin 11821056 adopt 2/2 | `0190fdcf8dcdab15db669aa632b1764f376430575e224a9c8273198d52f87dd8` | 22,228 | 25,022 | 4,800,000 | 3,415,283 | 27,522,440 | 100,000,000 | 56.8 | Pending |
| 16 | daemon | sepolia fin 11821056 Finish | `7b3ec3747ee9b46e00e3ef88fa6f15a98c2f77b0757882fd4944f8c37072c6d1` | 22,230 | 506 | 4,800,000 | 3,695,561 | 29,568,536 | 100,000,000 | 86.7 | Pending |
| 17 | payer | Attest: the vault's slots 0 and 1 under header(5a4db249, 11824448) | `e467b6b140fc381ee9400a767394f17ee95c7dcd560429bdaf46f3ce3c2409a6` | 22,233 | 6,606 | 2,000,000 | 260,921 | 2,140,216 | 100,000,000 | 142 | Pending |
| 18 | daemon | sepolia fin 11825280 Open | `34e065a225081214b7fe68c1187fff9b471a87bd1c47fc3ea43742868ed10722` | 22,336 | 15,766 | 4,800,000 | 2,942,027 | 23,662,344 | 100,000,000 | 132.8 | not read yet |
| 19 | daemon | sepolia fin 11825280 Miller | `3a4fcaa5674bcbee40c908c65988ca759f9f0bbe5c5c16d92df8830585f34497` | 22,344 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 76.9 | not read yet |
| 20 | daemon | sepolia fin 11825280 Finish | `9c551adafb4313671a1e9c01655f2957a5a38e6c26d7d742ef55008050012cef` | 22,350 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 112.4 | not read yet |
| 21 | daemon | sepolia fin 11825376 Open | `c20a551d8a8f6ab709a643fd767a8ae7cd7d636556f3ac58de782a8917965f78` | 22,352 | 15,766 | 4,800,000 | 2,941,851 | 23,660,936 | 100,000,000 | 46.5 | not read yet |

## Timings

| step | at | after the start |
|---|---|---|
| start | 2026-12-18T20:46:00Z | 0 s |
| (a) the program deployed | 2026-12-18T21:03:43Z | 17 min 43 s |
| (b) Init applied | 2026-12-18T21:05:32Z | 19 min 32 s |
| the first update applied (its Finish) | 2026-12-18T21:45:18Z | 59 min 18 s |
| the first session ended | 2026-12-18T21:46:39Z | 60 min 39 s |
| (d) the attestation applied | 2026-12-18T21:49:13Z | 63 min 13 s |
| verify | 2026-12-18T21:49:14Z | 63 min 14 s |

- Sessions: 2; shortest 21 min 4 s, median 22 min 19 s, longest 23 min 35 s (`state/sessions.tsv`).
- The daemon's transactions, submission to block: 11; median 67.4 s, longest 132.8 s (`state/daemon/daemon.log`).
- The stages' transactions, signing to block: median 503.5 s, longest 986 s.
- The updater ran from 2026-12-18T21:23:04Z to 2026-12-19T00:10:18Z: 2.8 h.

## LEZ fees

- The payer (day one's stages): 16,968,800 in all; deploy-program 13,873,560, init 955,024, attest 2,140,216.
- The daemon key: 293,852,392 in all over 11 transactions; Adopt part 4 × (mean 27,603,372), Finish 2 × (mean 29,681,388), Miller 2 × (mean 26,463,092), Open 3 × (mean 23,716,648).
- Base fees seen (execution, storage): 8/8.
- The largest maximum fee any transaction declared: 100,000,000 (the run's cap: 100,000,000).
- Balances: first read 2026-12-18T20:47:08Z: payer 500,000,000, daemon key 1,500,000,000; last read 2026-12-18T23:49:14Z: payer 483,031,200, daemon key 1,309,711,488 (`state/balances.jsonl`).

## Finality, read again later

`recheck-final` at 2026-12-18T22:49:33Z: 17 not final yet of 17 recorded transactions (`state/finality.tsv`).

**The follow-head note.** In follow-head mode a transaction counts as settled once a block at the sequencer's head holds it; Bedrock finalizes that block about 7.8 h later on this network. Until then a sequencer could still replace the block. So every figure above that says applied means applied at the head, and the finality column (`recheck-final`) is the second look: Finalized in the same block, not final yet, or moved.

## Head rewinds

None recorded by the followers (`rewinds.tsv`).

The operator's notes on this run (`state/run021-notes.md`):
- 18 December 2026: a head rewind in the first session, and a manual re-seed of the daemon's follower
- 18 December 2026, 22:57Z: the run moved to the fixed kit, between sessions

## What is real and what is a stand-in

Real: LEZ's public testnet (its sequencer, its zone, its fee rules); Sepolia's beacon chain (its sync committee's signatures, verified by the program on chain) and execution state (the vault's storage proof); the attestation program, deployed immutable; every transaction listed above.

Stand-ins:
- **Follow-head mode** in place of waiting for Bedrock finality (the note above): finality is read afterwards.
- **The checkpoint's trust:** Init starts from a finalized Sepolia block root that three public beacon APIs served alike; nothing more anchors it.
- **One updater, one PC:** one daemon key on one machine, in two-hourly sessions rather than continuously, so the instance lags Sepolia's finality by up to about two hours between sessions.
- **Test funds:** the payer and the daemon key hold LEZ testnet units, deposited from a Logos Blockchain test wallet by an automatic depositor; nobody's money.
- **The vault** is a test deployment on Sepolia with test deposits.

## Checks

- [ok] program deployed byte for byte (image id, every segment, immutable)
- [ok] deploy-program 00 deploy program: WriteSegment 7 of 7 (18936 bytes)
- [ok] deploy-program 01 deploy program: WriteSegment 6 of 7 (98304 bytes)
- [ok] deploy-program 02 deploy program: WriteSegment 5 of 7 (98304 bytes)
- [ok] deploy-program 03 deploy program: WriteSegment 4 of 7 (98304 bytes)
- [ok] deploy-program 04 deploy program: WriteSegment 3 of 7 (98304 bytes)
- [ok] deploy-program 05 deploy program: WriteSegment 2 of 7 (98304 bytes)
- [ok] deploy-program 06 deploy program: WriteSegment 1 of 7 (98304 bytes)
- [ok] deploy-program 07 deploy program: CreateHeader (immutable) at A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj
- [ok] init 00 Init (Sepolia, Gloas layout)
- [ok] attest 00 Attest: the vault's slots 0 and 1 under header(5a4db249, 11824448)
- [ok] instance exists with the recorded id and configuration
- [ok] instance active (committee adopted)
- [ok] instance applied at least 1 jobs (the daemon follows Sepolia)
- [ok] attestation: the verdict computed natively on the record equals eth_getProof's values; the transaction applied with an event (its content not compared)
- [ok] finalized header canonical at publicnode

## Scrubbing

Every file was scrubbed as it was copied (`record021.py`: this machine's paths, URL credentials, keys and tokens); no key file, wallet storage or follower state is copied, nor a deployment's signed bytes (the program's segments: on chain, and rebuilt byte for byte by scripts/reproduce-image-ids.sh; each one's hash, signers, nonces and size are in its `NN.json`). `scrub.txt`: `ferrata-day1 secrets-check` (every key of the run's key directory searched for in every file) and scripts/scrub_records.py --check-only on this directory.

## Re-check

```sh
python3 -I -m json.tool e2e/runs/testnet041-1/run.json
lez/testnet04/run-021.sh recheck-final https://testnet.lez.logos.co   # read-only: every recorded block Finalized?
lez/testnet04/day1.sh verify https://testnet.lez.logos.co             # read-only: the program, the instance, the attestation
```
