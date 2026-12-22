# Handoff from volume to return2: the 18 burns to release

Written 2026-12-22T16:05:07Z by `out/volume/bin/handoff.py` from the queues' done markers (`out/volume/state/done/`), each written only after `recheck.py wait` read the transaction back from the testnet's JSON-RPC (getTransaction, getTransactionReceipt, getBlock) as applied. Follow-head mode: blocks counted from the sequencer's head.

Every account here is the owner's test account; no outside user took part.

**B** (the last burn's LEZ block) = **26636**.

Burns: 18 (9 TUSD, 9 ETH; 1 public). Each goes to its own fresh Sepolia address (`$W/keys/volume-burn/burn-NN`, keystores; only addresses recorded).

| # | burn | wallet | kind | token | amount | LEZ transaction | LEZ block | Sepolia recipient | burn counter | at release (fees in force at the burn) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | R-p09 | R | public | ETH | 0.001 | `37685cf31b6d10772a26ed89a212a4b5b92d30b96318b0cba98a20ec9d918604` | 26419 | burn-09 `0x2158dFdF841B4FFfb90Cc55B54b3796ad70A39b8` | 2 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 2 | U-b01 | U | private | ETH | 0.001 | `b74934cae5c55288581ae43fb963eaacae57d2d357f433c21bbe1c551c6cbc36` | 26426 | burn-01 `0x3C404f6B869BCdFD7AfBd8a472D9BaC6F10bDB09` | 1 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 3 | U-b02 | U | private | ETH | 0.001 | `c06df9d24b0239f7174bbcf04014c97a733a209ebfaef8d4635cf9ea6e952a5d` | 26442 | burn-02 `0xEF9727D19DA63d0Da409A90c907cC630b18D336d` | 2 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 4 | U-b03 | U | private | ETH | 0.001 | `feb905594bea1269990b9b6e6c6f704dd8e817f64251d2962ec07e43ac99ffa0` | 26461 | burn-03 `0xEDd90960aCd0527a2c43ce46EaB21A5F2F26424d` | 3 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 5 | U-b04 | U | private | ETH | 0.001 | `6f91424177f327fa8f73709387b4dea502cdd8f49c9dc1725987e5996a938c56` | 26470 | burn-04 `0x207481Fbf099EA0aF06043e3Ef0ffBfA49935655` | 4 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 6 | U-b05 | U | private | ETH | 0.001 | `4a52d92ed308d125b3e4c23af173bdf736dd1dc7fa8e78d16703ab2b19f640a6` | 26475 | burn-05 `0xB939375A586209441Bc540752cD5052d043C4219` | 5 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 7 | U-b06 | U | private | ETH | 0.001 | `19b73f2982b419cd24af04d2d0b197e1d80f3e90e50bf25b0476dd211b7b0824` | 26483 | burn-06 `0x30EbA2FCb0490E4c747a4Bba1e0230f11dfaCBe6` | 6 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 8 | U-b08 | U | private | TUSD | 100 | `13bf5a574fc0bb1fda319f2e7fccad2e49943d562e68913b0688fae4ceea2c23` | 26488 | burn-08 `0x4cCE4027aec5AbeDf4f0236A3d0781aAe4699687` | 7 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 9 | U-b13 | U | private | ETH | 0.001 | `7f4206e2941032895950bd8993d08063b8ee6a02539d12ef9956337606f8bf2c` | 26496 | burn-13 `0x2CF047Ee5A07b67b3AFAe1E7e9EdB28bE1440b7f` | 8 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |
| 10 | U-b10 | U | private | TUSD | 100 | `7af5d757bcf776e2ea21d5a68f1685e56bd59f258b9803cb795d90af12f2084e` | 26560 | burn-10 `0x29704871237acDa1C4965b6a4e546fc00D3968e8` | 9 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 11 | R-b14 | R | private | TUSD | 100 | `0586f17ed2908991cf8dec0c208dd903cb8d12847899503630dece5759287ad5` | 26563 | burn-14 `0x104f89395A9ED7aF52139b18025B11315B49ABd9` | 3 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 12 | U-b11 | U | private | TUSD | 100 | `c2090c1f58ba4845e611126c175c60b290dc73521d7b14d94050e5bfd1ca1199` | 26574 | burn-11 `0x1208972fc6a9018e2B82FBB0698fb9C011Dd3947` | 10 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 13 | R-b15 | R | private | TUSD | 100 | `87aaa858cf91b096d45afe09c49bb2c414b2cd9bcf296cc1fd4f41df0fc273f5` | 26576 | burn-15 `0x78f408555595B01CBDd9fa1fa7F58DaF1C700bdF` | 4 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 14 | U-b12 | U | private | TUSD | 100 | `e4c89f31dcde15c88bff74bc2babf58a34cc101e7c477917e30810f1dcdd101b` | 26593 | burn-12 `0x4ef4E16a352594113cd67b869dBb6Aa02b2ce952` | 11 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 15 | R-b16 | R | private | TUSD | 100 | `ba2f656fc71b54b9bc74f34b03080458b17950626944e4437745b4904c2bd549` | 26596 | burn-16 `0xED103F014CE7177246549dA2110Dea5684A3641b` | 5 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 16 | U-b07 | U | private | TUSD | 100 | `edcd4a6e7303e7a6c88a567a8917316875f30c9573f7648fd392f10c93c218a1` | 26614 | burn-07 `0xB1f72e8a3caf581eFfa82Ce9651C7F7e7118a91E` | 12 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 17 | R-b17 | R | private | TUSD | 100 | `2fba36faf0cbdb30d35dcef7c829ee08520730685f55df47306c2391e1271dda` | 26621 | burn-17 `0x0565029A752577546f7b657b42Bc9664F61bBB53` | 6 | via a relayer 99.65 TUSD (99650000 base units, 6 decimals) (relay fee 0.25 TUSD (250000 base units, 6 decimals)); self-sent 99.9 TUSD (99900000 base units, 6 decimals) |
| 18 | U-b18 | U | private | ETH | 0.001 | `e43668b9ec3e15b8aece19d1f27273bd9c8b8d06ed9aad64e78980718409e518` | 26636 | burn-18 `0xbDaAf13940949906d6a78c61ae68a76379dA7Ce5` | 13 | via a relayer 0.000997 ETH (997000000000000 base units, 18 decimals) (relay fee 0.000002 ETH (2000000000000 base units, 18 decimals)); self-sent 0.000999 ETH (999000000000000 base units, 18 decimals) |

## The wallets that release (`ferrata release`)

- **U**, run022's user (lane A), 13 burns: `--seed $W/keys/run022-user/seed.txt --lez-wallet $W/keys/run022-user/lez-wallet --lez-password-file $W/keys/run022-user/lez.pass`
- **R**, run022's recipient (lane B), 5 burns: `--seed $W/keys/run022-recipient/seed.txt --lez-wallet $W/keys/run022-recipient/lez-wallet --lez-password-file $W/keys/run022-recipient/lez.pass`

`ferrata --json recover` with either wallet lists its burns and whether each is released (the burn counters above, note r and COut below). The private burns' holder is the wallet's private /0; R's one public burn is from its public /0 `5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno`.

## Re-included by the sequencer

The testnet's sequencer replaced its newest blocks after these burns were first read in a block; each transaction (same hash) is applied in the block given above, as re-read by `bin/remark.py`:

- U-b04: first read in block 26468, now in block 26470 (hash `0x834b1bea22f27cd60c7a12bdec47760e62cd9a953f37df9e6502a4665c601728`, re-read 2026-12-22T16:04:48Z)
- U-b11: first read in block 26573, now in block 26574 (hash `0x7676dd61c57bde0f127e9c8c5c9eb8fe22cc10e465c58725567886d18ad41ad1`, re-read 2026-12-22T16:04:53Z)

## Machine-readable (the same burns)

```json
{
 "written_utc": "2026-12-22T16:05:07Z",
 "final": true,
 "B": 26636,
 "burns": [
  {
   "name": "R-p09",
   "wallet": "R",
   "private": false,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "37685cf31b6d10772a26ed89a212a4b5b92d30b96318b0cba98a20ec9d918604",
   "lez_block": 26419,
   "block_hash": "0x3358f8c663896a10dba91b220e8078c4369d97f5c4d928dde50f6f2284dea661",
   "fee": {
    "gas_exec": 161004,
    "gas_stor": 950,
    "fee_base": 1295632,
    "tip": 0,
    "refund": 322008
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-09",
   "recipient": "0x2158dFdF841B4FFfb90Cc55B54b3796ad70A39b8",
   "r": "0x17033131a2b2028e22e00eb209dbb2d5e3333e828ac911eb047e94e8fa2fcc4b",
   "c_out": "0x0993953de301d99111071f6fcb6d06b94f9ca2f0621fd19ad5f5097813401d29",
   "burn_counter": 2,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b01",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "b74934cae5c55288581ae43fb963eaacae57d2d357f433c21bbe1c551c6cbc36",
   "lez_block": 26426,
   "block_hash": "0x1762b52c4438c9e54cadb005196eb825bb5c46440f541f9808a80d36dcf35f1c",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764004
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-01",
   "recipient": "0x3C404f6B869BCdFD7AfBd8a472D9BaC6F10bDB09",
   "r": "0x32b0f2667e96281c6e7629ce5e247c4bbcd0f3a2a0f4563325fbaa505621ad56",
   "c_out": "0xd76ab3e961429e970085c1cd5ba1a5de3721239664a5493cd79a9cf53b0e2037",
   "burn_counter": 1,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b02",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "c06df9d24b0239f7174bbcf04014c97a733a209ebfaef8d4635cf9ea6e952a5d",
   "lez_block": 26442,
   "block_hash": "0x248ea359fe92589ab4d88378be33340238e5ebb757d666133819295cd180dd8b",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764030
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-02",
   "recipient": "0xEF9727D19DA63d0Da409A90c907cC630b18D336d",
   "r": "0x905b1acf3ba4955b5aa06799131ac1533b99bbc93f9105999c9d4f0401779037",
   "c_out": "0x211024cabe2b36e9f5dbc10426887a7661cdd8cea6c6a30aeedcff35888c4f26",
   "burn_counter": 2,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b03",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "feb905594bea1269990b9b6e6c6f704dd8e817f64251d2962ec07e43ac99ffa0",
   "lez_block": 26461,
   "block_hash": "0x6e7ef5d6c1575b7a2c3120313bfa2b9c5ded3d8c15d51d77202d83ac35dce846",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764030
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-03",
   "recipient": "0xEDd90960aCd0527a2c43ce46EaB21A5F2F26424d",
   "r": "0x7d66026cea3a617b084ae7a25b90113c5f1113d4056d09a16ffb8e834c1caf4d",
   "c_out": "0x709b5f24eae3fddf2ce8fd0ff08c4e85a387de4f1d8f62ec7326b99f64362608",
   "burn_counter": 3,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b04",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "6f91424177f327fa8f73709387b4dea502cdd8f49c9dc1725987e5996a938c56",
   "lez_block": 26470,
   "block_hash": "0x834b1bea22f27cd60c7a12bdec47760e62cd9a953f37df9e6502a4665c601728",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764030
   },
   "first_seen_block": 26468,
   "rechecked_utc": "2026-12-22T16:04:48Z",
   "recipient_name": "burn-04",
   "recipient": "0x207481Fbf099EA0aF06043e3Ef0ffBfA49935655",
   "r": "0x0cb152a108e67889f0ea92783d9f636e98a329a55c7a30c54156f8e9a42553cd",
   "c_out": "0x30ed8dc50ffbc7b9b959c5909c9f903e6f190049b2873e86cc3469ad82d34d54",
   "burn_counter": 4,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b05",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "4a52d92ed308d125b3e4c23af173bdf736dd1dc7fa8e78d16703ab2b19f640a6",
   "lez_block": 26475,
   "block_hash": "0x4bbee47a16ea217c7ff0ed95be335c773e74640f1b8acc3b04493f1f3c440ada",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764030
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-05",
   "recipient": "0xB939375A586209441Bc540752cD5052d043C4219",
   "r": "0x1393e4a8cc83ad9158148d7f483ba0032eb02e8c57d940dd4d8fc6e353ce425c",
   "c_out": "0xc1b2acff78d33bcad1036820f7b86e215196ac65013f2cb5ba2ac35474975d86",
   "burn_counter": 5,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b06",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "19b73f2982b419cd24af04d2d0b197e1d80f3e90e50bf25b0476dd211b7b0824",
   "lez_block": 26483,
   "block_hash": "0x3b4be40713c5d93a9999147c9267c4d6112f81881cc910e273a097c64e87bfa1",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764030
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-06",
   "recipient": "0x30EbA2FCb0490E4c747a4Bba1e0230f11dfaCBe6",
   "r": "0xef11bf9c15d3bffc5b6c231d5ee3599e34b9a5238aa67bd6ff6c22662c59e578",
   "c_out": "0xb3ca90772aa27dc9937cc98ea6fa5b1d8dc9a6833ff42b43c41b5f027dba9b96",
   "burn_counter": 6,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b08",
   "wallet": "U",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "13bf5a574fc0bb1fda319f2e7fccad2e49943d562e68913b0688fae4ceea2c23",
   "lez_block": 26488,
   "block_hash": "0xf04006e3655166f4729956697baf5067eacb6605f09535f4f323846bd4e470b3",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-08",
   "recipient": "0x4cCE4027aec5AbeDf4f0236A3d0781aAe4699687",
   "r": "0xf660fe9bce5ca7d9255429f413a5b50f4c6e144dc819bd022853570ae168507a",
   "c_out": "0xf581fac8d54b0cd602374df40505f1529538d804cadb4a0ac5b730dcad66bee3",
   "burn_counter": 7,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "U-b13",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "7f4206e2941032895950bd8993d08063b8ee6a02539d12ef9956337606f8bf2c",
   "lez_block": 26496,
   "block_hash": "0x4d4d55beacba2397db57b4b4e2d8e0d9e9b4d31011b65cee1b221aadccfa2c12",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764030
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-13",
   "recipient": "0x2CF047Ee5A07b67b3AFAe1E7e9EdB28bE1440b7f",
   "r": "0xc87f335e85b096c48ae6ac94b5c101584799964b6414c9b2ea3d00682109ea0f",
   "c_out": "0x0714a6d67fc89625f3de7874a30020a18d6a61ac6b391d6cd6822530d62f966d",
   "burn_counter": 8,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  },
  {
   "name": "U-b10",
   "wallet": "U",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "7af5d757bcf776e2ea21d5a68f1685e56bd59f258b9803cb795d90af12f2084e",
   "lez_block": 26560,
   "block_hash": "0x84cc84526e8972524a7270ada1d0a45b1df07e7e7637f19204a54a16e8abfade",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-10",
   "recipient": "0x29704871237acDa1C4965b6a4e546fc00D3968e8",
   "r": "0x64d81779ed092dac6fa24337ac87ec82510d7ab887415ffe76bf5ed841c969e9",
   "c_out": "0xab8949bead1ca410ad47f1a2e93b10d57c1378ef6fd4e0cdff62259963f5a393",
   "burn_counter": 9,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "R-b14",
   "wallet": "R",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "0586f17ed2908991cf8dec0c208dd903cb8d12847899503630dece5759287ad5",
   "lez_block": 26563,
   "block_hash": "0x2460a65c43332adf901779ea815d5a16330789b0a4f0cc2b301c66de6ece810c",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-14",
   "recipient": "0x104f89395A9ED7aF52139b18025B11315B49ABd9",
   "r": "0xf7a7eef2ea1df1f316af7b3c0f7f19f67793ab6928342a033b62884250be2c09",
   "c_out": "0x78c59f43ee0074fe7e00d39bf40eecb6615da5d3378a6df8af7d3c7670542fae",
   "burn_counter": 3,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "U-b11",
   "wallet": "U",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "c2090c1f58ba4845e611126c175c60b290dc73521d7b14d94050e5bfd1ca1199",
   "lez_block": 26574,
   "block_hash": "0x7676dd61c57bde0f127e9c8c5c9eb8fe22cc10e465c58725567886d18ad41ad1",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": 26573,
   "rechecked_utc": "2026-12-22T16:04:53Z",
   "recipient_name": "burn-11",
   "recipient": "0x1208972fc6a9018e2B82FBB0698fb9C011Dd3947",
   "r": "0x2f48d9627317b8bb2ca2d5a074a58ebf08d6ca2256363bbea472674489ae4eca",
   "c_out": "0xa347c2fbdcec6b9c42c1468288256b77384308832262f5bbe151937feeee3320",
   "burn_counter": 10,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "R-b15",
   "wallet": "R",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "87aaa858cf91b096d45afe09c49bb2c414b2cd9bcf296cc1fd4f41df0fc273f5",
   "lez_block": 26576,
   "block_hash": "0x2aeae9e8ce8bc6247e20c12142caabee833978f3c625195559b11ef2d70ce2df",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-15",
   "recipient": "0x78f408555595B01CBDd9fa1fa7F58DaF1C700bdF",
   "r": "0x510984a38438a2e4c2f6ae6115e1bed710fb3924fb73101c5bf93b27a092a6b9",
   "c_out": "0xc5d078c4d878a9af2eba28c76a545c3719c0aab4a87f03f9cbc51cce01749198",
   "burn_counter": 4,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "U-b12",
   "wallet": "U",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "e4c89f31dcde15c88bff74bc2babf58a34cc101e7c477917e30810f1dcdd101b",
   "lez_block": 26593,
   "block_hash": "0x200c0fb086f18b0e7697c58d87963e1e47690c5d315c4051e4215a12056a8dd4",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-12",
   "recipient": "0x4ef4E16a352594113cd67b869dBb6Aa02b2ce952",
   "r": "0xbeffaabdd45bca1c92fcb24195b60a64bfcd4b002ac8e9369998594545a26704",
   "c_out": "0x136f446a69131a35a62e27b1fb513dff267aef27d3e949dcbeb6d91d4e163139",
   "burn_counter": 11,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "R-b16",
   "wallet": "R",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "ba2f656fc71b54b9bc74f34b03080458b17950626944e4437745b4904c2bd549",
   "lez_block": 26596,
   "block_hash": "0xca1f037e54dee33a1bf4291a6f8ee807605002375820c17023fa94210f1a83b8",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-16",
   "recipient": "0xED103F014CE7177246549dA2110Dea5684A3641b",
   "r": "0xf2d49a4e90ce69a7207a1a01412ac7480462955cf5035199e6a2df2b48434ff3",
   "c_out": "0xe00d02ea3fba9e27c012be360588445bdb70282fb15ef696b798eb90ad356e05",
   "burn_counter": 5,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "U-b07",
   "wallet": "U",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "edcd4a6e7303e7a6c88a567a8917316875f30c9573f7648fd392f10c93c218a1",
   "lez_block": 26614,
   "block_hash": "0xae88e92b600fce636b4b27f183c4c0d83cbda0a36f1aa56e4539e3f88a6304ab",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-07",
   "recipient": "0xB1f72e8a3caf581eFfa82Ce9651C7F7e7118a91E",
   "r": "0x992949af1c07b54e262acd02e3831c407412222c0447a2602ca2ab017fc632db",
   "c_out": "0xe75f3d4028213f57a2c1752b8727f790a49d36b3e3351e7df469a1d7183410b4",
   "burn_counter": 12,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "R-b17",
   "wallet": "R",
   "private": true,
   "token": "TUSD",
   "token_address": "0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F",
   "amount": "100",
   "base_units": "100000000",
   "lez_tx": "2fba36faf0cbdb30d35dcef7c829ee08520730685f55df47306c2391e1271dda",
   "lez_block": 26621,
   "block_hash": "0x7986ee7200226165bae33dee54d89f10db4a72afa27ea4b1a5de0f6718ebee83",
   "fee": {
    "gas_exec": 514713,
    "gas_stor": 237954,
    "fee_base": 6021336,
    "tip": 0,
    "refund": 3763335
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-17",
   "recipient": "0x0565029A752577546f7b657b42Bc9664F61bBB53",
   "r": "0xb6e6203a74d106187e53552b2bc66c9112348de327e2a9cecc52f350ba83a54a",
   "c_out": "0xdf7e64c774a52b0244f3abef056350ceb623490941e2f3e214bcb0f7d3049915",
   "burn_counter": 6,
   "release_via_relayer": "99.65 TUSD (99650000 base units, 6 decimals)",
   "relay_fee": "0.25 TUSD (250000 base units, 6 decimals)",
   "release_self": "99.9 TUSD (99900000 base units, 6 decimals)"
  },
  {
   "name": "U-b18",
   "wallet": "U",
   "private": true,
   "token": "ETH",
   "token_address": "0x0000000000000000000000000000000000000000",
   "amount": "0.001",
   "base_units": "1000000000000000",
   "lez_tx": "e43668b9ec3e15b8aece19d1f27273bd9c8b8d06ed9aad64e78980718409e518",
   "lez_block": 26636,
   "block_hash": "0xea0c71d7d78628c8149b1cbd82fd0b5665774dbc0c0b9ce60c6959ddec32c8c1",
   "fee": {
    "gas_exec": 514852,
    "gas_stor": 237954,
    "fee_base": 6022448,
    "tip": 0,
    "refund": 3764030
   },
   "first_seen_block": null,
   "rechecked_utc": null,
   "recipient_name": "burn-18",
   "recipient": "0xbDaAf13940949906d6a78c61ae68a76379dA7Ce5",
   "r": "0x89653a9ccc48bfcf69277abdab77d20a1ea7fd132d752740c3066587ec6e826c",
   "c_out": "0xf9621b0b1b9832aa2801de6a1c71f68de7277e451f5e3dbde54e67e3c7d5f997",
   "burn_counter": 13,
   "release_via_relayer": "0.000997 ETH (997000000000000 base units, 18 decimals)",
   "relay_fee": "0.000002 ETH (2000000000000 base units, 18 decimals)",
   "release_self": "0.000999 ETH (999000000000000 base units, 18 decimals)"
  }
 ]
}
```

Settings for every `ferrata` command and the vault: `out/run022/handoff.md` (unchanged). This lane used `ferrata` at 1f59cb56 (`out/volume/raw/bin.sha256`). Sepolia reads: https://rpc.sepolia.ethpandaops.io and https://eth-sepolia.api.onfinality.io/public (publicnode refused eth_getLogs over the vault's range on 22 Dec: "pruned history unavailable").
