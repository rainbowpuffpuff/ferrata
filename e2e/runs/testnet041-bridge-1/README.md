# testnet041-bridge-1: RFP-022's bridge on LEZ's public testnet (v0.4.1) and Sepolia: the vault (rule (A)), the bridge program, our own gas drop, ETH and TUSD in with private claims, a private transfer, private and public burns

Written by `out/run022/bin/readme.py` at 2026-12-19T02:35:32Z; every figure below is from the files of this directory. Agent run022 (wave 3). **Public networks:** LEZ's public testnet and Sepolia, sent to from this run's fresh keys only (the coordinator's authorization: `FERRATA_TESTNET_SEND=yes`, `FERRATA_SEPOLIA_SEND=yes`); nothing to mainnet. **Follow-head mode:** a LEZ transaction counts as settled once a block at the sequencer's head holds it; Bedrock finalizes that block about 8 h later on this network, and the `bedrock` column (`transactions.tsv`) is the block's status when re-read.

| | |
|---|---|
| LEZ endpoint | https://testnet.lez.logos.co (LEZ v0.4.1), zone id `52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb`, channel `0404040404040404040404040404040404040404040404040404040404040404` |
| Sepolia | chain id 11155111, sent through https://rpc.sepolia.ethpandaops.io; the claims' reads (from I9 on) through https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112` (FerrataVaultV040, mode A, deltaFloor 39660 s = 11 h 01 min), deployed at Sepolia block 12365517 |
| bridge program | header account `4673TYrrsTfpSNBc7itUgcQoNR6eobosAh2tRraEecpg` (immutable), image id `b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c` |
| attestation instance | run021's `5a4db2492f6d5427b5e6687bddb76bb7e4e94a7067e3c142b06b1a957f3aff79` (program `A7KT5gkKjUo37xeBXoTntJNEducMDCgYBFsz7U8mcXLj`), bootstrap checkpoint `0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944`; the import used its record of slot 11825280 |
| lezConfigId, genesisState | `0x1df9bec0cae60359bc4d1e6f293a5704d1ccfc6856c0a92271597aa0650585c5`, `0x3fea0750830dc1631de05d25421fe96a53744feef075542ef6fe4f28d4d193d0` |
| payer-022 | `ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb` (the bridge program, G1, the stages, B2's funding) |
| gas-drop relayer (ours) | public /0 `CX7YkKmFptwNn1Ep9Vuo48fYyPgWocQbTkc37C2peWWd`, drop account (its private /0) `FgjRekCAsC5mTiRt7oBAxj2UrFRsFaCfXxtHwLKtAwfc` |
| user; recipient | fresh 24-word seeds made on this PC (`$W/keys/run022-user`, `run022-recipient`; only public ids recorded); the recipient's public /0 `5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno` |
| Sepolia keys | deployer `0xa43F4fcc9B835977fFE2Df88B0c143366b3b46eC`, depositor `0xF09425813074E8B3d8c8C293eA0C7Bdd94C7317f`, relayer `0x727d18759b2F120e228275D00a9690450E896cfD`, watchers `0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916` and `0xD43A5241E754C7D792418895f732e436a929Fc90`, freeze authority `0x8751ca0f8CF3168E3e2D56Af3F16a412a4A8Ed23` |
| first and last step | 2026-12-18T21:55:15Z to 2026-12-19T02:08:24Z (`steps/steps.tsv`) |

## What ran and where

- **Networks:** LEZ's public testnet https://testnet.lez.logos.co (LEZ v0.4.1) and Sepolia. Every request without a personal detail (the User-Agent `curl/8`); the shared LEZ RPC paced to at most about 2 requests a second (`FERRATA_RPC_PACE_MS=600`, below).
- **Tools** (`tools.sha256`): `ferrata`, `ferrata-relayer`, `ferrata-day1`, `crown-driver` built on this PC from branch testnet-041-sepolia: at commit `a863f5af` (S1, G1, G2, the relayer's first start); at `7026e95a` (LEZ's wallet synced one paced `getBlockRange` at a time: the relayer from 22:50Z, I3-I9, I10's first attempt); and `ferrata` at `1f59cb56` (a replaced block read again: I10 resumed, I11, T1, B1, B2; every other tool unchanged, `ferrata-day1` the same bytes throughout). RISC Zero's r0vm 3.1.0 proves the private transactions. The bridge program `ferrata_bridge.bin` (image id `b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c`).
- **Where:** one PC, `nice -n 5`, at most 10 cores (`RAYON_NUM_THREADS=10`); no cloud prover. Long jobs in tmux sessions `t041-run022-<what>`: `build` (the tools), `anvil` (S2b's fork), `gasdrop` (the relayer), `usync` and `rsync` (the user's and the recipient's wallets recovered from their seeds), `inbound` (I3-I7), `claims` (I8-B2), `rehearse` (the local rehearsals); all ended or stopped before this file was written.
- **Commands:** each step's command and everything it printed: `steps/<step>.log`; the index with start, end and exit code: `steps/steps.tsv`; the two unattended chains' own logs: `steps/run-inbound.log`, `steps/run-claims.log`.

## The owner's decisions and the inputs

- **Rule (A)**, deltaFloor the derived 11 h 01 min: `FERRATA_DELTA=39660` at S2b and S3; the vault reads back `deltaFloor` = 39660 (`params/deploy-summary.json`; RUN-ORDER S3's read-back).
- **Our own gas-drop relayer** (`deploy/testnet041/gasdrop.sh`): G1 sent it 200,000,000 native LEZ (with the public /0's initial key, `--to-pk`), G2 moved 150,000,000 to its private /0, G3 runs it; each claim's LEZ fee is paid from a sealed drop to a one-time account (the user holds no native LEZ).
- **Claims with `--no-delay`.** **Tokens:** ETH and TUSD (a test ERC-20, 6 decimals, `0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F`).
- **The channel's key set: its creation configuration** (4 keys, threshold 3, configTipHash `0x6f10f3ffc213e2d8f161142752e0bcabbe380b76b3904ee333f59c3cdf5f235d`), not the live one (5 keys, t = 4): the live set's fifth key has posted nothing since 17 December 23:17:45Z, so under it rule (A) would refuse every tip. A trust decision, recorded for the owner (`out/run022/NEEDS-OWNER.md` §1); `params/inputs.json` `channel._source`, `_keySet_choice`; the configuration operations read from our node: `reads/config-op-*.jsonl`, `reads/channel-ops-6058000-on.jsonl`.
- **The fork digest** `c0ec1cf209079fa3a82ef0c86c0525c75594e14e7910328b8f9f78fb32996bbf`: read from our node (127.0.0.1:8080, read only) twice just before S2, unchanged (`reads/fork-1.json`, `fork-2.json`).
- **T0:** LEZ block 21865, hash `0x7ef20703e7dbe63dbf0e4eef580e6735b9fcddd6533b14493047ffdfa3e25cea`, the newest block the testnet marked Finalized at 2026-12-18T21:56:06Z, read just before the bridge program's deployment (`reads/t0.json`).
- **The instance:** run021's `0x5a4db2492f6d5427b5e6687bddb76bb7e4e94a7067e3c142b06b1a957f3aff79` and its checkpoint `0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944` (out/run021/handoff.md).

## Steps

| step | what | result | time | detail |
|---|---|---|---|---|
| S1 | the bridge program deployed on LEZ (7 segments, then its immutable header) | ok | 16 min 6 s | 8 transactions, blocks 22241, 22242, 22243, 22245, 22246, 22248, 22249, 22252; fees 13,995,192 (`lez/s1-deploy-bridge/`) |
| S2 | the params (rule (A), creation key set) | ok | 0 s | `params/params-A.json`, `identity.json`, `config.json` |
| S2b | the deployment rehearsed on an anvil fork of Sepolia, final params | ok | 25 s | 8 steps, exit 0, the same 5 addresses; gas 14,206,429 (`params/fork-summary.json`) |
| S3 | the vault deployed on Sepolia | ok | 3 min 7 s | 8 transactions, blocks 12365513-12365523, gas 94,442,365, 0.0000223722 ETH; read back: mode A, deltaFloor 39660, finalState = genesisState, lezConfigId, nMin 4, tMin 3 (`params/deploy-summary.json`) |
| S4 | Sepolia ETH to the depositor, relayer, watchers and freeze authority | ok | 1 min 12 s | 0.03, 0.02, 0.01, 0.01, 0.01 ETH |
| I1 | deposit 0.01 ETH to the user's private /0 (leaf 0) | ok | 27 s | `0x415d7697180f41b085c5e82f03bbb72cadac5b9527453fb1e8e4a028b86216c2`, block 12365539 (success) |
| I2 | deposit 100 TUSD to the user's private /0 (leaf 1) | ok | 38 s | `0x7420aabfc1af636ff02e88d7b5552196798f00976abfe820ca64cd64e57e35fc`, block 12365543 (success) |
| G1 | 200,000,000 native LEZ, payer-022 to the relayer's public /0 (with its initial key) | ok | 1 min 30 s | `9289a1ac7e64b23f23697ebfff684c2cdb89077eb4d53d982fdbea02017494b2`, block 22259 (applied) |
| G2 | 150,000,000 to the relayer's private /0 (its drop account; proven on this PC) | ok | 3 min 12 s | `711a2d3adcd3fe0ea69b3b204ac2c965e0044b0bb827405cfddd883ae2d53063`, block 22267 (applied) |
| G3 | the relayer running (tmux `t041-run022-gasdrop`) | ok | | its start event names the vault's configId and finalState (`gasdrop/relayer.jsonl`) |
| I3 | run021's instance holds a record after the deposits; the vault's proofs at it | ok | 31 s | record slot 11825280, execution block `0x8422a9f0b103c41982a8646ab78d228149066d0bde36b5dd379476ab29a1ff68` |
| I4 | bridge Init and Register ETH | ok | 3 min 58 s | bridge Init: config 0x1df9bec0 paired with the vault's slot 2 under header(5a4db249, 11825280): `668f30450637bec5ca894f428894d399c975edab3df14dc18690dbbbc84179c2`, block 22354 (applied), fee 3,012,136; bridge Register ETH: registry entry, schedules 0 and 1, leaf count: `99902f886b1a9a9549a74dc9e9601663e5fd8f6378beabbd900d4ce4e288cc6d`, block 22357 (applied), fee 4,888,640 |
| I5 | bridge Register TUSD | ok | 59 s | bridge Register token 0xd2aa6232a1c5ff2ef7543785f0f363257e11e02f: registry entry, schedules 0 and 1, leaf count: `770086e24484bdeae9cbb7550c1ff3002faf47db35eefff7782c5117f3e3e3d6`, block 22358 (applied), fee 4,841,816 |
| I6 | bridge ImportRoot (n = 2: both deposits) | ok | 1 min 19 s | bridge ImportRoot n=2: deposit root 0x0b1dcfb2 under header(5a4db249, 11825280): `d11a3bd89cff1b9711b7d04eaa1cf7484310cc2cc0283af1a7c0dde61843117f`, block 22359 (applied), fee 3,572,520 |
| I8 | the user's scan | ok | 8 s | `steps/i8-scan.log` |
| I9 | claim leaf 0 (ETH): private, `--no-delay`, proven on this PC, fee from a drop | ok | 14 min 38 s | `2f7790e66234c023be70d8d2dafa5d3e062c8bccd3ae206fd1ba97df7c9d6420`, block 22380 (applied); holdings after: private /0 0.01 ETH |
| I10 | claim leaf 1 (TUSD): the same | ok | 7 min 4 s | `b15c0bdbf8761bd3896e7eca82cbbebc31a9a399260f87623913295b298e3559`, block 22430 (applied); holdings after: private /0 0.01 ETH; private /0 100 TUSD |
| I11 | claim leaf 0 again: must be refused | ok | | refused: LEZ bridge program exit code 250 ALREADY_CLAIMED (checked before sending: the zone's history shows it claimed): the deposit's nullifier is spent: it was claimed already |
| T1 | transfer 0.001 ETH, the user's private /0 to the recipient's public /0 | ok | 6 min 45 s | `8e2455a2251981bd2b18633f7dfca7052bcfdb43fbfd100397cd479a279fbcf9`, block 22436 (applied); the user after: private /0 0.009 ETH; private /0 100 TUSD |
| B1 | private burn of 0.001 ETH to burn1 (`0x2E7C6Bdd9D5F77DDdbA0Ed1263D6c39687B5D301`) | ok | 7 min 51 s | `89457105a78ab91920e9159362354878b6b554d6bdd931dfdf3ab055598597f0`, block 22443 (applied); the user after: private /0 0.008 ETH; private /0 100 TUSD |
| B2 | the recipient's public burn of 0.001 ETH to burn2 (`0xF85F6B96b760c214d09977D0d88DCBd1d8df2e75`) | ok | 1 min 54 s | `60c123a7d3c614505869a0065b728dca1e45d22e55a87341bdefab858cd4ba4c`, block 22448 (applied); funded first: `d9bc3a62de1f1e251d32c6f852e3b62bdbf71fe3a7aaae3c0a38dd803e8854d5`, block 22445 (applied); the recipient after: none |

*time*: the step's wall time in its last run (`steps/steps.tsv`); for a transaction, from its dry run to our poll's first answer with its block (a call every 20 s). The timings below split it.

## Every transaction

41 transactions (24 on LEZ, 17 on Sepolia), each re-read from the networks with `recheck.py` when this file was written (also `transactions.tsv`). LEZ fees in native LEZ units as charged: `fee_base` + `tip` of `getTransactionReceipt` (the payer reserves `fee_base + tip + refund`; LEZ v0.4.1 returns `refund`, to a private payer as a sealed note: `lez/common/src/block.rs`, `chain_state/src/apply.rs`; the `tip` and `refund` columns of `transactions.tsv`; tips here: ['0']); Sepolia costs in ETH (gas used × effective gas price).

| # | chain | step | what | transaction | block | status | fee | Bedrock |
|---|---|---|---|---|---|---|---|---|
| 1 | sepolia | S3 | groth16Verifier | `0x6cc345295bee390ee4522f38f0998640b066908e38c46a8af582f1c9846dcfab` | 12365513 | success | 0.000005026624 |  |
| 2 | sepolia | S3 | emergencyStop | `0x9f6a59f14f36c62a5e6aee343df4e5e1ed6f0c600c37ea8fdff68823a77d9114` | 12365515 | success | 0.000000590732 |  |
| 3 | sepolia | S3 | registry | `0xc2de2b06a36a78cb239c7e8afdd38defa31cfd4b2227cf2be67f8a1a4c227900` | 12365516 | success | 0.000006722773 |  |
| 4 | sepolia | S3 | vault | `0xa3daff3307e099fdc8074341bc46afe3edab99eab7a4fbc4bc6a0c77bbd02b97` | 12365517 | success | 0.000008010631 |  |
| 5 | sepolia | S3 | token | `0xa4c185a7a4262c0970823a95bcffe2117866b1bb49973d8b0b5645baae5d7663` | 12365518 | success | 0.000000663241 |  |
| 6 | sepolia | S3 | renounceStopOwner | `0x376157aa651ca1660c2362ba9a3d78e523662ce8435af419db4d40c9d0b8a833` | 12365519 | success | 0.000000005045 |  |
| 7 | sepolia | S3 | registerETH | `0x5c1ce99f54e6aeecf3d1baa70a0ddaffa3330186edd35310f1d22d0d57630c8f` | 12365521 | success | 0.000000676481 |  |
| 8 | sepolia | S3 | registerToken | `0xdba612cb99a021854809b76cd6b3ea4c91de92f809c31f2224818661c2406ac2` | 12365523 | success | 0.000000676713 |  |
| 9 | sepolia | S4 | 0.03 ETH to depositor | `0xca8c494b2a263a23fbeee2e9fbf1a30db2e7a51b158edf8b07b52f4cf6ab7b0f` | 12365528 | success | 0.000000040929 |  |
| 10 | sepolia | S4 | 0.02 ETH to relayer | `0xab04ed55f86a4acb1be153735597f09e07c16725369e4a4670acfe6d6bf854bf` | 12365529 | success | 0.000000000009 |  |
| 11 | sepolia | S4 | 0.01 ETH to watcher1 | `0x08981845752ffaa445ebbb6c0cc39ef83fcf469d0d24d4e1183add03547bfaaa` | 12365530 | success | 0.000000000009 |  |
| 12 | sepolia | S4 | 0.01 ETH to watcher2 | `0x5dd76029a74607bc8ff3c999654784b3f4d3f6c2b97ec17aa5859320a5286bc0` | 12365531 | success | 0.000000000009 |  |
| 13 | sepolia | S4 | 0.01 ETH to freeze | `0xbc0e610e4924ce03e66d7d84f3a3b7ad52ed0df1c54e5f913d13eb3f812533d1` | 12365533 | success | 0.000000000009 |  |
| 14 | sepolia | I1 | deposit 0.01 ETH (leaf 0) | `0x415d7697180f41b085c5e82f03bbb72cadac5b9527453fb1e8e4a028b86216c2` | 12365539 | success | 0.000000061506 |  |
| 15 | sepolia | I2 | TUSD mint 1000 to the depositor | `0xc8d5312d33b8df382f2d0cb38bed46af7189a7bfefac63b9a97626beb06c96cd` | 12365541 | success | 0.000000023852 |  |
| 16 | sepolia | I2 | TUSD approve | `0x8f01a1a475b8acf54105a8a7704982359cf9440371f86db2125594456bc761e9` | 12365542 | success | 0.000000025657 |  |
| 17 | sepolia | I2 | deposit 100 TUSD (leaf 1) | `0x7420aabfc1af636ff02e88d7b5552196798f00976abfe820ca64cd64e57e35fc` | 12365543 | success | 0.000000109573 |  |
| 18 | lez | S1 | deploy bridge: WriteSegment 7 of 7 (24004 bytes) | `86492f5f905cc90be3e61acd8919c6a6bb980ca6f09ce29774965e2fea5bc214` | 22241 | applied | 197832 | Pending |
| 19 | lez | S1 | deploy bridge: WriteSegment 6 of 7 (98304 bytes) | `5d8ec4b86a2a39c9f9d8e18c57456d1787ff893e4f53e77a7411b83a3617d44a` | 22242 | applied | 984304 | Pending |
| 20 | lez | S1 | deploy bridge: WriteSegment 5 of 7 (98304 bytes) | `7ade692f602c3f9bcb3caa401fd77aab17f70c086c4be6e07ffa295ee88dab37` | 22243 | applied | 1578960 | Pending |
| 21 | lez | S1 | deploy bridge: WriteSegment 4 of 7 (98304 bytes) | `26286590a7b61d8b32084c338c105b9eaa567284ef13c032e5d0e7fecf095e48` | 22245 | applied | 1578960 | Pending |
| 22 | lez | S1 | deploy bridge: WriteSegment 3 of 7 (98304 bytes) | `d0615a747795ce26cb3256c0cbadf0369537c321d2525af026a742e323f7d14f` | 22246 | applied | 1578960 | Pending |
| 23 | lez | S1 | deploy bridge: WriteSegment 2 of 7 (98304 bytes) | `d37eb39587f28843fbf0ad3bc44aadeb1dae01f622aa8e441e4b20348f4422d2` | 22248 | applied | 1578960 | Pending |
| 24 | lez | S1 | deploy bridge: WriteSegment 1 of 7 (98304 bytes) | `bf329626c2d3968c35cee79b8086ce32ec10344afcc4c7c72093470827b5d834` | 22249 | applied | 1578960 | Pending |
| 25 | lez | S1 | deploy bridge: CreateHeader (immutable) at 4673TYrrsTfpSNBc7itUgcQoNR6eobosAh2tRraEecpg | `7f16aa97273cef51d01f6c707144897d355056a217c642a735214cc01d3389cb` | 22252 | applied | 4918256 | Pending |
| 26 | lez | I4 | bridge Init: config 0x1df9bec0 paired with the vault's slot 2 under header(5a4db249, 11825280) | `668f30450637bec5ca894f428894d399c975edab3df14dc18690dbbbc84179c2` | 22354 | applied | 3012136 | Pending |
| 27 | lez | I4 | bridge Register ETH: registry entry, schedules 0 and 1, leaf count | `99902f886b1a9a9549a74dc9e9601663e5fd8f6378beabbd900d4ce4e288cc6d` | 22357 | applied | 4888640 | Pending |
| 28 | lez | I5 | bridge Register token 0xd2aa6232a1c5ff2ef7543785f0f363257e11e02f: registry entry, schedules 0 and 1, leaf count | `770086e24484bdeae9cbb7550c1ff3002faf47db35eefff7782c5117f3e3e3d6` | 22358 | applied | 4841816 | Pending |
| 29 | lez | I6 | bridge ImportRoot n=2: deposit root 0x0b1dcfb2 under header(5a4db249, 11825280) | `d11a3bd89cff1b9711b7d04eaa1cf7484310cc2cc0283af1a7c0dde61843117f` | 22359 | applied | 3572520 | Pending |
| 30 | lez | G1 | 200,000,000 native LEZ to the relayer's public /0 | `9289a1ac7e64b23f23697ebfff684c2cdb89077eb4d53d982fdbea02017494b2` | 22259 | applied | 4704 | Pending |
| 31 | lez | G2 | 150,000,000 to the relayer's private /0 (drop account) | `711a2d3adcd3fe0ea69b3b204ac2c965e0044b0bb827405cfddd883ae2d53063` | 22267 | applied | 5163664 | Pending |
| 32 | lez | G3 | relayer: gas drop of 50,000,000, sealed, to a one-time account (claim N 0xba245688bf593a41…) | `6a6eb2aa28c516019c367cab3fc2936e3aaffa68a13e53f074060f89daa14909` | 22371 | applied | 5189656 | Pending |
| 33 | lez | G3 | relayer: gas drop of 50,000,000, sealed, to a one-time account (claim N 0xc4a55cbd4631cacf…) | `94df85b62c343898110376102d43c96b2264985f5161f13cc40031ffeef820a4` | 22387 | applied | 5189656 | Pending |
| 34 | lez | I9 | the one-time account receives the drop's credit (private, its fee from the credit) | `f4f3e98e773a972fa345e38841953640f12cfe8623d207a06e19fd313213f700` | 22375 | applied | 5170328 | Pending |
| 35 | lez | I9 | claim (private, --no-delay) | `2f7790e66234c023be70d8d2dafa5d3e062c8bccd3ae206fd1ba97df7c9d6420` | 22380 | applied | 6366304 | Pending |
| 36 | lez | I10 | the one-time account receives the drop's credit (private, its fee from the credit) | `f5e5d0a4b2c6f1fb774a69b8ea2e128ec5bee5603112dd9c3f4650ca474527da` | 22388 | applied | 5176528 | Pending |
| 37 | lez | I10 | claim (private, --no-delay) | `b15c0bdbf8761bd3896e7eca82cbbebc31a9a399260f87623913295b298e3559` | 22430 | applied | 6404928 | Pending |
| 38 | lez | T1 | transfer 0.001 ETH, private to the recipient's public /0 | `8e2455a2251981bd2b18633f7dfca7052bcfdb43fbfd100397cd479a279fbcf9` | 22436 | applied | 5615856 | Pending |
| 39 | lez | B1 | burn 0.001 ETH, private, to burn1 | `89457105a78ab91920e9159362354878b6b554d6bdd931dfdf3ab055598597f0` | 22443 | applied | 6022448 | Pending |
| 40 | lez | B2 | 50,000,000 native LEZ to the recipient's public /0 | `d9bc3a62de1f1e251d32c6f852e3b62bdbf71fe3a7aaae3c0a38dd803e8854d5` | 22445 | applied | 4704 | Pending |
| 41 | lez | B2 | burn 0.001 ETH, public, by the recipient, to burn2 | `60c123a7d3c614505869a0065b728dca1e45d22e55a87341bdefab858cd4ba4c` | 22448 | applied | 1295912 | Pending |

Failed or reverted: 0.

## Costs

- **LEZ, payer-022:** 30,319,712 native LEZ in fees over 14 transactions (the bridge program 13,995,192; the stages 16,315,112); plus the 200,000,000 G1 sent the relayer and the 50,000,000 B2's funding sent the recipient.
- **LEZ, our relayer:** 15,542,976 in fees over 3 transactions (G2 and its drops); **the user's private transactions:** 34,756,392 over 6 (each claim's one-time account receiving its drop's credit, the claims, the transfer, the private burn), every one paid from a drop's credit (the user's own native LEZ stayed 0).
- **LEZ, the recipient:** 1,295,912 for its public burn.
- **Sepolia:** 0.0000226338 ETH over 17 transactions (the deployment 0.0000223722).
- The largest fee any LEZ transaction could declare: 100,000,000 (`FERRATA_DAY1_MAX_FEE_CAP`, the brief's stop rule); the largest charged: 6,404,928.

## Timings, and Sallyport's public run beside them

Sallyport's figures are from their evidence file (github.com/protofire/sallyport, `evidence/rfp022-testnet-2026-12-18.md`, issue logos-co/rfp#276), their "prove + send + inclusion" on their operator machine (their Groth16 line names an Apple M2 Max; their notes build RISC Zero's Metal kernels). Ours: this PC's CPU only, at most 10 cores, `nice -n 5`. LEZ's testnet makes a block about every 60 s, and its RPC showed a block up to about 2.5 min after the block's own time (B1's block 22443, own time 02:01:35Z, first returned to our poll at 02:04:05Z; measured again after the run: `reads/head-lag.txt`). So each figure runs from the command's start (its dry run before it not counted) to the block's own time, and the last row again to our poll's first answer with the block. The claims, the transfer and both burns each went in the first block after they were sent.

| | this run | Sallyport |
|---|---|---|
| private claim (prove, send, in a block) | ETH 14 min 17 s (the drop 9 min 13 s: our relayer's proof and block, then the one-time account's receipt, proven and in a block; the claim itself 5 min 4 s); TUSD: its drop and receipt in the first attempt (00:39:40Z to block 22388 at 00:50:35Z, 10 min 55 s, a 6 min stall of the sequencer in it), then held by the replaced block 22388 until the fix below; resumed with that drop, the claim itself 5 min 55 s | 347 to 561 s, the fee from the holder's own LEZ (no drop) |
| private transfer (prove, send, in a block) | 4 min 6 s | 440 s |
| private burn (prove, send, in a block) | 5 min 2 s | 272 to 282 s |
| public burn (sign, send, in a block) | 59 s | (not reported) |
| the same, until our poll (one call every 20 s) had the block from the RPC | claims: ETH 14 min 20 s, TUSD (resumed) 6 min 45 s; transfer 6 min 33 s; private burn 7 min 32 s; public burn 1 min 35 s | |
| wallet recovery from the seed alone (a fresh wallet, from LEZ block 1, and the vault's deposits) | the user 9 min 35 s, the recipient 9 min 31 s, at most about 2 RPC calls a second (`steps/pre-i8-user-recover.log`: both deposits found, the root checked against the vault's) | 793 s |
| program deployment fees | the bridge program 13,995,192 (the attestation program: run021) | 20.5 M (both programs) |
| claim fees paid by | our own gas-drop relayer: sealed drops to one-time accounts; the user holds no native LEZ | the holder's own LEZ (holder A 45.0 M) |
| the shared RPC's 10 MiB cap (-32008 `Response is too big`) | answered 480 times in all this run's steps, each time handled: the span halved and the call made again (LEZ's wallet: one paced `getBlockRange` at a time, commit `7026e95a`; the history scan: spans from 1,024 blocks down); no step failed on it | wallet recovery failed on it; fixed to 10 blocks a call |
| failed transactions on the public networks | 0 | 4 failed attempts before the pass (2 reverted `Update`s charged 7.84 M and 10 M) |
| the return leg's trust | rule (A): a zero-knowledge checkpoint over the zone's blocks under its own channel keys; no key of ours can release (the rulea lane) | a 2-of-2 ECDSA root (custodial), both keys on one machine |

## Rehearsed first

- **S2b:** the deployment with the final params on an anvil fork of Sepolia: exit 0, 25 s, the same five addresses as S3 (`params/fork-summary.json`).
- **The paced wallet sync and the whole inbound leg** (claim, claim again, transfer, private and public burn) on a local LEZ v0.4.1 sequencer and a fork of Sepolia, with the tools of this run: `e2e/runs/run022-inbound-paced/` (every step ok); again with the replaced-block fix: `e2e/runs/run022-inbound-rewind/` (every step ok: claim 771 s, transfer 263 s, burn 262 s).

## Fixed during the run (nothing sent twice, no transaction failed on chain)

- The first signing of the bridge program refused locally: `ferrata-day1`'s follower executes programs while it replays and needs RISC Zero's r0vm (`RISC0_SERVER_PATH`, from `$V/env.sh`). Fixed in the run's environment; the ledger was unchanged.
- G1's `--to` takes the base58 account id (the hex form is refused locally); RUN-ORDER corrected.
- G2 looked stalled; it was r0vm proving. Stopped and run again: the relayer's public /0 was checked unchanged (200,000,000, nonce 0) before the second run, which applied.
- LEZ's wallet polled about 10 requests a second while syncing; above the shared RPC's 2 a second. Fixed (`cli/src/lez.rs` `sync_wallet_paced`, commit `7026e95a`), tested, rehearsed locally, then used for every later step: a fresh wallet's sync measured about 0.5 requests a second.
- The sequencer replaced the blocks above 22248 once: the bridge program's CreateHeader moved from block 22250 to 22252; every transaction stayed applied (`steps/s1-deploy-bridge-status-1.log`).
- **Sepolia's RPC rate limit (I9, 00:18Z).** https://rpc.sepolia.ethpandaops.io refused the ETH claim's first `eth_chainId` (HTTP 429, its rule `method:eth_chainId`) right after the dry run's, before anything was asked or sent. The claims' Sepolia reads moved to https://ethereum-sepolia-rpc.publicnode.com (one of the repository's configured execution providers), the relayer kept ethpandaops; the chain's script makes a step again (30 s apart, up to 5 times) only when it failed on an endpoint's transient refusal before any `gas drop:` or `sent:` line (rehearsed with stand-in commands: retried when nothing was asked, never once a drop was asked or a transaction sent). A user's scan through publicnode checked it first (`steps/i9-fix-scan-publicnode.log`).
- **A load-balanced endpoint (I10's claim at 00:38Z, `i10-recover` at 01:48Z).** publicnode answered `eth_getLogs` with "block range extends beyond current head block: requested 12366210, head 12366209" (its backends one block apart), before anything was asked or sent. The first time it stopped the chain (the refusal was not yet in the rule's list): added, rehearsed with stand-ins, the chain resumed from I10. The second time the rule made the step again 30 s later, and it passed (`steps/run-claims.log`).
- **A replaced block (I10, 00:50Z).** The sequencer stalled after block 22387 (00:44:41Z) and its new block 22388 (00:50:35Z) holds the TUSD claim's receipt (the one-time account receiving its drop). The claim's wallet had read the block's first, empty version: 48 ms to read it (an empty block's time; a block holding a private transaction took about 175 ms, `steps/i10-claim-tusd.log`). LEZ's wallet never reads a block twice, so the claim waited for good. Fix, commit `1f59cb56` (`cli/src/lez.rs`): near the head each synced block's hash is read before and after the wallet reads it and kept beside the wallet; each sync first reads the wallet's last block again, and if its hash changed the wallet's cursor goes back to the newest kept block the zone still holds (LEZ's sync keeps its spent-nullifier cache to the cursor); `FERRATA_WALLET_REWIND_TO` does it by hand. 124 library tests passed (2 new; one replaces kept blocks and checks the wallet goes back to the newest one left), then the whole inbound leg was rehearsed locally with it (`e2e/runs/run022-inbound-rewind/`, every step ok; the local sequencer replaces no block, so this shows the leg unchanged, not the rewind). The stuck claim (only waiting: nothing proven or sent past the receipt) was stopped, the user's wallet moved back to block 22387 by a read-only `recover` (`steps/i10-fix-rewind-recover.log`: 17 blocks read again), and the claim run again: it resumed with its recorded one-time account and applied (block 22430). The automatic check then fired once on the testnet by itself: at `i10-recover` (01:48:56Z) the user's wallet found block 22425 (the first block after a 6 min stall) changed since the resumed claim read it at about 01:41:45Z, and read blocks 22405 to 22430 again in 0.5 s (`steps/i10-recover.log`).
- **The sequencer's stalls.** Over the run's blocks 22230 to 22450 (21:44 to 02:09Z) the sequencer made a block every 60 s but for 22 gaps of 2 to 6 min, before blocks 22237 (21:52Z), 22248 (22:07Z), 22252 (22:12Z), 22261 (22:22Z), 22264 (22:26Z), 22274 (22:41Z), 22288 (22:56Z), 22299 (23:08Z), 22301 (23:11Z), 22316 (23:27Z), 22330 (23:46Z), 22350 (00:07Z), 22388 (00:50Z), 22400 (01:06Z), 22407 (01:15Z), 22418 (01:27Z), 22419 (01:29Z), 22425 (01:40Z), 22427 (01:43Z), 22430 (01:47Z), 22438 (01:56Z), 22445 (02:04Z) (`reads/blocks-22230-22450.tsv`: each block's own time and hash, read after the run). A stall can replace the newest blocks (22248 and 22388 above); every transaction of this run is in the blocks that stayed.

## Re-check, with no explorer

```sh
cd e2e/runs/testnet041-bridge-1
# every LEZ transaction: its block (getTransaction), success and fee (getTransactionReceipt), the block's hash and
# Bedrock status (getBlock); at most two calls a second
python3 -I recheck.py lez https://testnet.lez.logos.co $(awk -F'\t' '$1=="lez"{print $4}' transactions.tsv)
# every Sepolia transaction: block, status, gas, cost
python3 -I recheck.py eth https://rpc.sepolia.ethpandaops.io $(awk -F'\t' '$1=="sepolia"{print $4}' transactions.tsv)
# one LEZ transaction by hand
curl -s -H 'Content-Type: application/json' https://testnet.lez.logos.co \
  -d '{"jsonrpc":"2.0","id":1,"method":"getTransactionReceipt","params":["<tx hash, hex, no 0x>"]}'
# the vault's rule (A) settings
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'deltaFloor()(uint64)' --rpc-url https://rpc.sepolia.ethpandaops.io
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'finalState()(bytes32)' --rpc-url https://rpc.sepolia.ethpandaops.io
```

`getBlock` returns the block's borsh bytes in base64: its hash is bytes 40..72, its timestamp (ms, little-endian) bytes 72..80, its Bedrock status the last byte (0 Pending, 1 Safe, 2 Finalized).

## Scrubbing

Built by `out/run022/bin/record.sh`: copied beside the record first, this machine's paths rewritten (`scripts/scrub_records.py --map`), then checked: no keystore or PEM content and no mail address (`FERRATA_SCRUB_DENY`), none of the run's LEZ key files' bytes (`ferrata-day1 secrets-check`), nothing shaped like a seed phrase (`mnemonic-check.py`); moved in place only when every check passed (`scrub.txt`). No file of `$W/keys`, no wallet storage and no follower state is copied.

## Where the rest is

- The handoff to the return leg (the burns, the vault, the relayer key's role): `out/run022/handoff.md`.
- The report: `out/run022/REPORT.md`; decisions for the owner: `out/run022/NEEDS-OWNER.md`.
- `driver/`: the scripts that drove this run (`out/run022/bin`: `lib.sh` the settings and `step`, `inbound.sh` I3-I7, `claims.sh` I8-B2, `txs.py`, `readme.py`, `handoff.py`, `record.sh`), this machine's folders written `$W`, `$V`, `$FW`.
- `reads/blocks-22230-22450.tsv` (the testnet's blocks during the run: time, hash, gap), `reads/head-lag.txt` (its RPC's newest block against the clock), both read after the run.
