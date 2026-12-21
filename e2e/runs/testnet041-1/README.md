# testnet041-1: RFP-021's deployment on LEZ's public testnet (LEZ v0.4.1), in follow-head mode

Written by `lez/testnet04/run-021.sh` (`record021.py`) at 2026-12-20T09:57:23Z; every figure below is from the files of this directory. **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h): every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result).

| | |
|---|---|
| endpoint | https://testnet.lez.logos.co (LEZ public testnet) |
| zone id | `52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb` |
| channel | `0404040404040404040404040404040404040404040404040404040404040404` |
| payer | `Ho1McxQwpzGqMGeEtZPb2dFBvEMUae7qyvynNNt5VReR` (deposit code `6nfMSY7TvizCPTKPvtCWvjB68tQ1jeC7NYdyk1fWnBk1T1S`) |
| daemon key | `3e45ee68JktqN716usVWEPuLW2pZcTc6UfZd9H6nCK8d` (deposit code `6nfWoptBx6b2fZwv9btX3tFLgyumFu4g2aFdq9wSMjbYtWn`) |
| attestation program | `A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj` |
| Sepolia instance | `5a4db2492f6d5427b5e6687bddb76bb7e4e94a7067e3c142b06b1a957f3aff79`, from checkpoint `7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944` (slot 11824448) |
| newest finalized slot | 11,834,944 (`state/sessions.tsv`, session ended 2026-12-20T09:57:23Z) |
| first and last event | 2026-12-18T20:46:00Z to 2026-12-20T09:57:23Z (`state/run021-events.tsv`) |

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
| deploy-program | 8 | 8 | 8 | 22180, 22182, 22184, 22186, 22187, 22189, 22190, 22192 | 614,549 | 1,119,646 | 614,549 | 13,873,560 | head | 8 of 8 |
| init | 1 | 1 | 1 | 22195 | 1,742 | 117,636 | 1,742 | 955,024 | head | 1 of 1 |
| attest | 1 | 1 | 1 | 22233 | 6,606 | 260,921 | 6,606 | 2,140,216 | head | 1 of 1 |

## The attestation

- Vault `0x19499061cec0bac2a3e1869ba5ae6b403aa82787` on Sepolia (chain id 11155111), under the instance's record of slot 11,824,448: execution block 12,365,129, hash `0xdda7d08da7c5c824494e1a9b0d310598f88145e2e5f8a8de661c4726eaf93738`; storage root `0xf9b7ebbad9adf16366588a80a76ef412c331bfbcb9926abe42d20cdfcfb06a6f` (`state/tx/attest/stage.json`).
- Its slots (FerrataVault: slot 0 the deposit root, slot 1 the leaf count), as `eth_getProof` served them and the program's own function verified them before signing:
  - slot `0x0000000000000000000000000000000000000000000000000000000000000000`: `0x9b3b7293c83bc0a810db542c9b91af758a014a5e3778758d4857a9254bc71e7`
  - slot `0x0000000000000000000000000000000000000000000000000000000000000001`: `0x2`
- Transaction `e467b6b140fc381ee9400a767394f17ee95c7dcd560429bdaf46f3ce3c2409a6`, block 22,233, applied; recheck-final: Finalized.

## The daemon's sessions

19 sessions (`state/sessions.tsv`), 19 of them applied an update; the daemon sent 63 transactions (`state/daemon/state/ledger/run.tsv`), its key debited 1,678,651,208 in all.

| started | seconds | result | finalized slot before | after | transactions | applied | debit |
|---|---|---|---|---|---|---|---|
| 2026-12-18T21:23:04Z | 1415 | applied | 11,824,448 | 11,824,448 | 5 | 5 | 134,862,368 |
| 2026-12-18T23:49:14Z | 1264 | applied | 11,824,448 | 11,825,280 | 4 | 4 | 103,563,880 |
| 2026-12-19T01:49:14Z | 882 | applied | 11,825,280 | 11,825,280 | 3 | 3 | 79,901,936 |
| 2026-12-19T03:49:14Z | 1114 | applied | 11,825,376 | 11,825,920 | 2 | 2 | 56,240,600 |
| 2026-12-19T05:49:14Z | 1785 | applied | 11,825,920 | 11,827,104 | 3 | 3 | 79,903,344 |
| 2026-12-19T07:49:14Z | 1867 | applied | 11,827,104 | 11,827,104 | 4 | 4 | 103,564,280 |
| 2026-12-19T09:49:15Z | 934 | applied | 11,827,711 | 11,827,808 | 2 | 2 | 56,240,600 |
| 2026-12-19T11:49:14Z | 784 | applied | 11,827,808 | 11,828,896 | 3 | 3 | 79,900,528 |
| 2026-12-19T13:49:14Z | 930 | applied | 11,828,896 | 11,828,896 | 4 | 4 | 102,845,656 |
| 2026-12-19T15:49:15Z | 1410 | applied | 11,829,472 | 11,829,472 | 5 | 5 | 134,259,352 |
| 2026-12-19T17:49:14Z | 1367 | applied | 11,829,472 | 11,830,176 | 2 | 2 | 56,240,600 |
| 2026-12-19T19:49:15Z | 1069 | applied | 11,830,176 | 11,831,328 | 3 | 3 | 79,461,432 |
| 2026-12-19T21:49:14Z | 854 | applied | 11,831,328 | 11,831,904 | 3 | 3 | 79,463,848 |
| 2026-12-19T23:49:15Z | 433 | applied | 11,831,904 | 11,832,480 | 3 | 3 | 79,462,840 |
| 2026-12-20T01:49:14Z | 1805 | applied | 11,832,480 | 11,833,088 | 3 | 3 | 79,462,840 |
| 2026-12-20T03:49:14Z | 1365 | applied | 11,833,088 | 11,833,664 | 3 | 3 | 79,462,840 |
| 2026-12-20T05:49:14Z | 1419 | applied | 11,833,664 | 11,834,304 | 3 | 3 | 79,462,840 |
| 2026-12-20T07:49:14Z | 845 | applied | 11,834,304 | 11,834,880 | 4 | 4 | 102,684,680 |
| 2026-12-20T09:49:14Z | 489 | applied | 11,834,880 | 11,834,944 | 2 | 2 | 56,240,600 |

## Every transaction

73 transactions (also `transactions.tsv`). Seconds: from signing to the block it settled in, for the stages (a stage's transactions are signed together, then sent one after another); from submission to its block, for the daemon's (its log). Fees in LEZ's units, as charged (`fee_base`; the daemon's manifest `fee`).

| # | account | transaction | tx id | block | bytes | gas limit | exec gas | fee | max fee | seconds | finality |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | payer | deploy program: WriteSegment 7 of 7 (18936 bytes) | `184ce8b590b9e0b71fa9124f9738d261cef4316caf936beab79dfabbb088dd44` | 22,180 | 19,661 | 2,000,000 | 0 | 157,288 | 100,000,000 | 83 | Finalized |
| 2 | payer | deploy program: WriteSegment 6 of 7 (98304 bytes) | `6a759a7eb96678c5d5e0703234187b437b94535cf18b95cf64057892758ea524` | 22,182 | 99,028 | 2,000,000 | 18,942 | 943,760 | 100,000,000 | 322 | Finalized |
| 3 | payer | deploy program: WriteSegment 5 of 7 (98304 bytes) | `80987d7eec7169f2527fcd28caf0918bb530686e8b917af93e2475127786b455` | 22,184 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 480 | Finalized |
| 4 | payer | deploy program: WriteSegment 4 of 7 (98304 bytes) | `0bad49a44e493d51249a64bcb12fe4d0e22bf4fff89967d4ccdd77e92d78db70` | 22,186 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 527 | Finalized |
| 5 | payer | deploy program: WriteSegment 3 of 7 (98304 bytes) | `a9fd8c96436255334d44268be011a9b25da39f4ad3f3104212133013f28a0286` | 22,187 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 629 | Finalized |
| 6 | payer | deploy program: WriteSegment 2 of 7 (98304 bytes) | `dfcb1e8c300c0e383e12daefa3154562c11a4844196ceb226fcbcbb96f500311` | 22,189 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 727 | Finalized |
| 7 | payer | deploy program: WriteSegment 1 of 7 (98304 bytes) | `4e20c577b5d72cebf4428124606da8ff9fef0c341d7669074748899e78f55682` | 22,190 | 99,028 | 2,000,000 | 98,342 | 1,578,960 | 100,000,000 | 854 | Finalized |
| 8 | payer | deploy program: CreateHeader (immutable) at A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj | `58d93e0c05f07d56ca396b25059859699563f77c413884300d33cd0938aa9806` | 22,192 | 720 | 2,000,000 | 608,994 | 4,877,712 | 100,000,000 | 986 | Finalized |
| 9 | payer | Init (Sepolia, Gloas layout) | `b0d3eeecac4973b341b5e0c6833a3d9a608676e6b426afa3a381206b07e8ba24` | 22,195 | 1,742 | 4,800,000 | 117,636 | 955,024 | 100,000,000 | 98 | Finalized |
| 10 | daemon | sepolia init adopt 1/2 | `78608c98ce9b7801514b0ba66f4b51015d321d67dc854ae7daaec417af3588e1` | 22,196 | 25,055 | 4,800,000 | 3,396,726 | 27,374,248 | 100,000,000 | 41.5 | Finalized |
| 11 | daemon | sepolia init adopt 2/2 | `882740e1a6df46240b163562010259a5db8915e9104a15ddf4a9b4dacb3ba2d0` | 22,200 | 25,152 | 4,800,000 | 3,481,335 | 28,051,896 | 100,000,000 | 67.4 | Finalized |
| 12 | daemon | sepolia fin 11821056 Open | `c8624a022acc34b52e6dfbd5e760c8d766660a2753bdab066d0963067435b2bc` | 22,221 | 15,846 | 4,800,000 | 2,962,487 | 23,826,664 | 100,000,000 | 61.6 | Finalized |
| 13 | daemon | sepolia fin 11821056 Miller | `2a551d8b47a7a1f035d183ea0bed72ab04d0f7de33d392a8c90198205aea183f` | 22,225 | 441 | 4,800,000 | 3,309,537 | 26,479,824 | 100,000,000 | 32.1 | Finalized |
| 14 | daemon | sepolia fin 11821056 adopt 1/2 | `80a37bbc2e1e49cccdb3a3097b261097935456e22c74382dfa264101b14069b9` | 22,226 | 25,022 | 4,800,000 | 3,408,091 | 27,464,904 | 100,000,000 | 112.7 | Finalized |
| 15 | daemon | sepolia fin 11821056 adopt 2/2 | `0190fdcf8dcdab15db669aa632b1764f376430575e224a9c8273198d52f87dd8` | 22,228 | 25,022 | 4,800,000 | 3,415,283 | 27,522,440 | 100,000,000 | 56.8 | Finalized |
| 16 | daemon | sepolia fin 11821056 Finish | `7b3ec3747ee9b46e00e3ef88fa6f15a98c2f77b0757882fd4944f8c37072c6d1` | 22,230 | 506 | 4,800,000 | 3,695,561 | 29,568,536 | 100,000,000 | 86.7 | Finalized |
| 17 | payer | Attest: the vault's slots 0 and 1 under header(5a4db249, 11824448) | `e467b6b140fc381ee9400a767394f17ee95c7dcd560429bdaf46f3ce3c2409a6` | 22,233 | 6,606 | 2,000,000 | 260,921 | 2,140,216 | 100,000,000 | 142 | Finalized |
| 18 | daemon | sepolia fin 11825280 Open | `34e065a225081214b7fe68c1187fff9b471a87bd1c47fc3ea43742868ed10722` | 22,336 | 15,766 | 4,800,000 | 2,942,027 | 23,662,344 | 100,000,000 | 132.8 | Finalized |
| 19 | daemon | sepolia fin 11825280 Miller | `3a4fcaa5674bcbee40c908c65988ca759f9f0bbe5c5c16d92df8830585f34497` | 22,344 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 76.9 | Finalized |
| 20 | daemon | sepolia fin 11825280 Finish | `9c551adafb4313671a1e9c01655f2957a5a38e6c26d7d742ef55008050012cef` | 22,350 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 112.4 | Finalized |
| 21 | daemon | sepolia fin 11825376 Open | `c20a551d8a8f6ab709a643fd767a8ae7cd7d636556f3ac58de782a8917965f78` | 22,352 | 15,766 | 4,800,000 | 2,941,851 | 23,660,936 | 100,000,000 | 46.5 | Finalized |
| 22 | daemon | sepolia fin 11825376 Miller | `0c36dcb93d301465619fe963d5e972ef705d16f8d9a59367eaed3b103fa2c7b8` | 22,434 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 127.0 | Finalized |
| 23 | daemon | sepolia fin 11825376 Finish | `b76841877761ca6b0fd86b98e99d0facecfaaa8bc3deea605df4c02305f8848a` | 22,440 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 197.6 | Finalized |
| 24 | daemon | sepolia fin 11825920 Open | `bc9562c86f3db7d7fc1fdbd3275b4ab9b9ddc9e32b557a9b871a640e9fb531f8` | 22,443 | 15,766 | 4,800,000 | 2,941,901 | 23,661,336 | 100,000,000 | 153.1 | Finalized |
| 25 | daemon | sepolia fin 11825920 Miller | `148a5272ec4d3cf3cb2d819eddc54628201a08172fda64c6ff99db8d52cddeeb` | 22,547 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 81.5 | Finalized |
| 26 | daemon | sepolia fin 11825920 Finish | `650a1d9175b19ef986f7d24cc9aa3f457b13f9044a2bf413b47d6f0d87fcd88d` | 22,551 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 51.7 | Finalized |
| 27 | daemon | sepolia fin 11827104 Open | `c6eb3f157e3d98e5f107747e1158e2203b5723b6446db5705fc7be7c87f81d52` | 22,636 | 15,766 | 4,800,000 | 2,942,077 | 23,662,744 | 100,000,000 | 96.8 | Finalized |
| 28 | daemon | sepolia fin 11827104 Miller | `b84e15da9cc7beffe5eca27390f530ed0a11f14f71daef63da466e9b8324e0e8` | 22,644 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 127.3 | Finalized |
| 29 | daemon | sepolia fin 11827104 Finish | `c9741b23519eb35a0ded300d6385d045e9f22dfaafc24f54a09d8a2b4de7e2fa` | 22,649 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 22.7 | Finalized |
| 30 | daemon | sepolia fin 11827711 Open | `eb262ea08bf2ab8cdaa72c3f6bc317b9e5e3876efe53e1c9e265384cc522548e` | 22,733 | 15,766 | 4,800,000 | 2,942,077 | 23,662,744 | 100,000,000 | 106.9 | Finalized |
| 31 | daemon | sepolia fin 11827711 Miller | `48aa36e4366e1c636a682a9296f88b66ad74e9e2885bcfcd53dc313ab94d0efe` | 22,740 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 173.9 | Finalized |
| 32 | daemon | sepolia fin 11827711 Finish | `86c16b2a07dbb7e1bf196ed7d7256abb5cff449ee2ddb5e893258a202cc68153` | 22,744 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 62.1 | Finalized |
| 33 | daemon | sepolia fin 11827808 Open | `8ea3d90bd75223fdf1de3f5f1ec4a7e2e9de93b6b73cc2675213bc3b663a0345` | 22,745 | 15,766 | 4,800,000 | 2,941,851 | 23,660,936 | 100,000,000 | 318.4 | Finalized |
| 34 | daemon | sepolia fin 11827808 Miller | `682c77ebcfd9d29b567f935a8d80173d8d4efa07be3cdfe2dc5bba83af976e94` | 22,825 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 388.0 | Finalized |
| 35 | daemon | sepolia fin 11827808 Finish | `d2d4af26035ac75e26911a76d7a1faf3799c2af674faf3b9cc2445cf67a356fa` | 22,831 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 79.1 | Finalized |
| 36 | daemon | sepolia fin 11828896 Open | `4dfe10928449e4e8117ca11d30e116a5e8272c122d2ab8e735a27ceb8abf4115` | 22,923 | 15,766 | 4,800,000 | 2,941,725 | 23,659,928 | 100,000,000 | 51.5 | Finalized |
| 37 | daemon | sepolia fin 11828896 Miller | `6c2db9b59f06c08fbf096a3d1cfbdc5353de63c05cfdbd3b99f21d31ed3a6235` | 22,925 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 101.7 | Finalized |
| 38 | daemon | sepolia fin 11828896 Finish | `dff4080d37e102475fa432e5c6889a3ca582356743cbf8b07db95157cdffa43d` | 22,929 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 132.5 | Finalized |
| 39 | daemon | sepolia fin 11829472 Open | `98c10499d46bbf28f86ce6fecbb027164a979ac68c54371d734babc2702ab802` | 23,022 | 14,998 | 4,800,000 | 2,887,757 | 23,222,040 | 100,000,000 | 103.8 | Finalized |
| 40 | daemon | sepolia fin 11829472 Miller | `d641058735fc291edaa34a6507058f38ba28a82667ba6a46b7e19c4b801c01af` | 23,030 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 134.5 | Finalized |
| 41 | daemon | sepolia fin 11829472 Finish | `794916a0fb606ea5fa3ee751fd44c152b3e79b8968349ebce9761801f3bd0261` | 23,033 | 571 | 4,800,000 | 3,723,316 | 29,791,096 | 100,000,000 | 63.8 | Finalized |
| 42 | daemon | sepolia fin 11829248 Open | `ea413f618252a91903d9e03e7f0e67bfc8d2e0829b26b1224d71ce563364cccc` | 23,034 | 15,078 | 4,800,000 | 2,908,192 | 23,386,160 | 100,000,000 | 163.4 | Finalized |
| 43 | daemon | sepolia fin 11829248 Miller | `d9950f8b971d923c1cd7854677cc5d9278b3a8976813b3ecae36ef88cead681c` | 23,123 | 441 | 4,800,000 | 3,309,537 | 26,479,824 | 100,000,000 | 97.4 | Finalized |
| 44 | daemon | sepolia fin 11829248 adopt 1/2 | `a7b81623c241e6f92382c313fd0bb96633d0a0a9378814d7a333009de16a9699` | 23,127 | 25,022 | 4,800,000 | 3,408,091 | 27,464,904 | 100,000,000 | 142.3 | Finalized |
| 45 | daemon | sepolia fin 11829248 adopt 2/2 | `24120870a99ce56ed1d4672a27febd80d87479afa97ac8e06f2b40ceeda99ce3` | 23,131 | 25,022 | 4,800,000 | 3,415,283 | 27,522,440 | 100,000,000 | 148.3 | Finalized |
| 46 | daemon | sepolia fin 11829248 Finish | `0ce5ce0dc8fb74a57af41d73c31570e2cd9c6ee0ab7163b8fac513eb8c9046be` | 23,138 | 506 | 4,800,000 | 3,695,561 | 29,568,536 | 100,000,000 | 51.5 | Finalized |
| 47 | daemon | sepolia fin 11830176 Open | `fa0c7cf9b0d1a764af5bb7c6ab4ad5558715bb88c234cda0c76c57f228851f00` | 23,139 | 14,998 | 4,800,000 | 2,887,958 | 23,223,648 | 100,000,000 | 102.7 | Finalized |
| 48 | daemon | sepolia fin 11830176 Miller | `65e83486b34b182ef458ca3ee99d03d957884bc2e0a3eb4ae7347e7ba09412b7` | 23,221 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 197.3 | Finalized |
| 49 | daemon | sepolia fin 11830176 Finish | `b29c0a756f1911db02ac1a31e3e95ae9507e7b352861993633fac1232cc52afc` | 23,229 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 93.4 | Finalized |
| 50 | daemon | sepolia fin 11831328 Open | `190ecd1c2a5a3339445e4b49812cf1ff09dc6a321f3fc3ca62b057fba8077213` | 23,320 | 14,998 | 4,800,000 | 2,887,606 | 23,220,832 | 100,000,000 | 92.2 | Finalized |
| 51 | daemon | sepolia fin 11831328 Miller | `eb49a9d6e401b52f2cf1aa75448f516180011b7b72266a75cca965bbae783bc8` | 23,323 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 61.7 | Finalized |
| 52 | daemon | sepolia fin 11831328 Finish | `05e2b58d25aa8c5b1e97dc55158db7de6d4bfd704c91bf39e925f43c655b8fb5` | 23,326 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 61.6 | Finalized |
| 53 | daemon | sepolia fin 11831904 Open | `e6c81097feb4ff8f552d30bac317852e5a12be42253307056cbad6c69b9b5871` | 23,416 | 14,998 | 4,800,000 | 2,887,908 | 23,223,248 | 100,000,000 | 91.8 | Finalized |
| 54 | daemon | sepolia fin 11831904 Miller | `04682156f988c4c824b426eac3e8f8ae615f44f85902b0cc60fb62b1a9f579ed` | 23,417 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 56.7 | Finalized |
| 55 | daemon | sepolia fin 11831904 Finish | `822a8aac0abc0310c478014e7400f80cbc72779e57a152a4f624b8f68abc6d20` | 23,421 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 174.5 | Finalized |
| 56 | daemon | sepolia fin 11832480 Open | `024d3589d2e8ff911dff822307888ab129b76ae7d6f7b99275a64bf2d528866a` | 23,510 | 14,998 | 4,800,000 | 2,887,782 | 23,222,240 | 100,000,000 | 51.7 | Finalized |
| 57 | daemon | sepolia fin 11832480 Miller | `67dfc57d6c74220343704e735f6b313a37ef93f0f68521fc952f9518d24218cf` | 23,515 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 36.2 | Finalized |
| 58 | daemon | sepolia fin 11832480 Finish | `db3107efd60c28bd6f7688bb990b5d585c9ac3fb3af76ab4e747eff241d2d6aa` | 23,516 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 54.4 | Finalized |
| 59 | daemon | sepolia fin 11833088 Open | `2edf990d56e048b4a372cb315a26901118707713cdbabc72b87f77d6b4a217c7` | 23,608 | 14,998 | 4,800,000 | 2,887,782 | 23,222,240 | 100,000,000 | 82.8 | Pending |
| 60 | daemon | sepolia fin 11833088 Miller | `3d07d74f8a723c2f7de7305d6a399c756c6f61f14f0f75b6ce273acb634c7aa6` | 23,616 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 46.4 | Pending |
| 61 | daemon | sepolia fin 11833088 Finish | `1140c1d4c2f437fb856bf24647176a2b6e903ff7ae51aef172ed2ddd138e0441` | 23,624 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 66.6 | Pending |
| 62 | daemon | sepolia fin 11833664 Open | `48f6d2fa10834f6cc3785c799f4110c92c55713babdf9da28090d518acff1a79` | 23,699 | 14,998 | 4,800,000 | 2,887,782 | 23,222,240 | 100,000,000 | 132.3 | Pending |
| 63 | daemon | sepolia fin 11833664 Miller | `8f23a8bf8c67723b86e248ee58c76b26effa3be7d0a1749aa09a660e8ae54460` | 23,708 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 41.4 | Pending |
| 64 | daemon | sepolia fin 11833664 Finish | `4f1d2a230d3df901251997ff0a70bbfc712e1fee8bfc55d4be86ecd2a88d7590` | 23,713 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 106.9 | Pending |
| 65 | daemon | sepolia fin 11834304 Open | `345721ca1e0bbc9a9d197758f58973c3d9df13f527ee2971763007c263e9afb0` | 23,801 | 14,998 | 4,800,000 | 2,887,782 | 23,222,240 | 100,000,000 | 418.7 | Pending |
| 66 | daemon | sepolia fin 11834304 Miller | `af2adf73830cfcb0f755ce181716cb887b52cafd61f733ca70841bd45a584dfa` | 23,809 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 28.2 | Pending |
| 67 | daemon | sepolia fin 11834304 Finish | `cf71c9917f3ca857bf37252eec29fb85cc239cf83dd5e56f26ed0f23f1cb469a` | 23,813 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 97.4 | Pending |
| 68 | daemon | sepolia fin 11834880 Open | `39bf2f3fb89cbd6436a037f75bc6b3efed90830cf1b7de5855556fd4c65390a8` | 23,886 | 14,998 | 4,800,000 | 2,887,908 | 23,223,248 | 100,000,000 | 177.7 | Pending |
| 69 | daemon | sepolia fin 11834880 Miller | `62321e85c403817dca377a0a2ae97b68627cecd1e84a1257ec23e8d806c074db` | 23,889 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 86.9 | Pending |
| 70 | daemon | sepolia fin 11834880 Finish | `00892e22c58891309d4b792f30ba2497df7eb4926c96cc0ab97634a18b14ac2e` | 23,896 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 123.9 | Pending |
| 71 | daemon | sepolia fin 11834944 Open | `3578effae145ec519566ae8db8528a36029a35a502519cd6d7c910b2bec6a7a3` | 23,898 | 14,998 | 4,800,000 | 2,887,606 | 23,220,832 | 100,000,000 | 67.4 | Pending |
| 72 | daemon | sepolia fin 11834944 Miller | `9929b1625aa63bb5918fedbeddd52519b1ac2c1274ba55501aef953fd05b8dff` | 23,991 | 441 | 4,800,000 | 3,305,354 | 26,446,360 | 100,000,000 | 37.2 | not read yet |
| 73 | daemon | sepolia fin 11834944 Finish | `636b338ae83501ceb32d292a40c9e9185a2a40411c7f1f14719c50e9ceb7c2aa` | 23,994 | 571 | 4,800,000 | 3,723,709 | 29,794,240 | 100,000,000 | 81.8 | not read yet |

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

- Sessions: 19; shortest 7 min 13 s, median 18 min 34 s, longest 31 min 7 s (`state/sessions.tsv`).
- The daemon's transactions, submission to block: 63; median 91.8 s, longest 418.7 s (`state/daemon/daemon.log`).
- The stages' transactions, signing to block: median 503.5 s, longest 986 s.
- The updater ran from 2026-12-18T21:23:04Z to 2026-12-20T09:57:23Z: 36.6 h.

## LEZ fees

- The payer (day one's stages): 16,968,800 in all; deploy-program 13,873,560, init 955,024, attest 2,140,216.
- The daemon key: 1,678,651,208 in all over 63 transactions; Adopt part 6 × (mean 27,566,805), Finish 19 × (mean 29,770,316), Miller 19 × (mean 26,449,882), Open 19 × (mean 23,424,557).
- Base fees seen (execution, storage): 8/8.
- The largest maximum fee any transaction declared: 100,000,000 (the run's cap: 100,000,000).
- Balances: first read 2026-12-18T20:47:08Z: payer 500,000,000, daemon key 1,500,000,000; last read 2026-12-20T09:49:14Z: payer 482,282,552, daemon key 1,877,589,392 (`state/balances.jsonl`).

## Finality, read again later

`recheck-final` at 2026-12-20T08:50:33Z: 58 Finalized, 13 not final yet of 71 recorded transactions (`state/finality.tsv`).

**The follow-head note.** In follow-head mode a transaction counts as settled once a block at the sequencer's head holds it; Bedrock finalizes that block about 7.8 h later on this network. Until then a sequencer could still replace the block. So every figure above that says applied means applied at the head, and the finality column (`recheck-final`) is the second look: Finalized in the same block, not final yet, or moved.

## Head rewinds

The sequencer replaced blocks at its head that a follower had applied; the follower went back to a state it kept on the new chain and followed that (`rewinds.tsv`; lez/live/driver/src/live.rs `Live::rewind`).

| when | follower | it was at | its block's hash | head | last block both chains share | restored at |
|---|---|---|---|---|---|---|
| 2026-12-19T03:56:31Z | the daemon's follower | 22540 | `a708ee9cacfd2c49…` | 22541 | 22539 | 22435 |
| 2026-12-19T05:58:48Z | the daemon's follower | 22636 | `e2309d5686dab12f…` | 22637 | 22635 | 22632 |
| 2026-12-19T06:09:34Z | the daemon's follower | 22640 | `863f69d809ad71e5…` | 22642 | 22638 | 22632 |
| 2026-12-19T07:57:03Z | the daemon's follower | 22727 | `e76c19ccf8b371d0…` | 22728 | 22726 | 22632 |
| 2026-12-19T09:56:55Z | the daemon's follower | 22825 | `a49f65dfcdc2996c…` | 22826 | 22824 | 22730 |
| 2026-12-19T19:59:56Z | the daemon's follower | 23318 | `a35878812ddfa321…` | 23319 | 23317 | 23219 |
| 2026-12-20T02:04:54Z | the daemon's follower | 23614 | `8802051b4d0945a2…` | 23615 | 23612 | 23608 |
| 2026-12-20T06:00:35Z | the daemon's follower | 23801 | `1e35e82d5f53b48f…` | 23802 | 23800 | 23701 |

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
