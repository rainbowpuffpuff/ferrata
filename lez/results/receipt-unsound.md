# If LEZ accepts a forged receipt: what it does to the bridge on LEZ (`harness/tests/receipt_unsound.rs`)

LEZ v0.4.0-rc1; bridge program image `9d02d54d56b026079e94c8d9b12db69f3a96b7acccd11283f68e5bc343bfa321`.

RISC Zero's development mode stands in for the unsound check: LEZ accepts a receipt that proves nothing. Without
it LEZ refuses every one of the forged transactions by its proof (`a_sound_check_refuses_every_one_of_them`).
Every forged call below is applied while the freeze authority has all mints and burns of the configuration
frozen.

| the forged journal's call | what it does | what the checkpoint collects |
|---|---|---|
| `Mint` in a nullifier's name | 1,000,000 ETH minted to the forger, no deposit spent, mints still frozen and the bucket unmoved | nothing |
| `Burn` record in the token's name | a burn record of 10 ETH that no holder paid for, burns still frozen and the bucket unmoved | Burn of 10 ETH at tag b1b1b1b1 |
| `Transfer` in a holder's name | the honest holder's 10 ETH, held publicly, moved to the forger | nothing |
| `WriteRoot` in the configuration's name | a deposit root of the forger's choosing at `root(cid, 1)` | nothing |
| `Freeze` until 0 in the freeze authority's name | both freezes lifted | nothing |
| `SetCap` in the admin's name | the global mint cap raised a thousandfold | nothing |
| `Sunset` in the freeze authority's name | the configuration's one-way sunset | Sunset |
| the light client's `Record` in the instance's name | a record of an Ethereum block that never was | nothing |
| then `ImportRoot` under that record, a plain call by anyone | the forged root with a count of 8589934592, 2^33 | ImportRoot with count 8589934592 |
| then `Claim` under the root of `WriteRoot`, a plain call by anyone (nothing frozen) | 10 ETH minted for a deposit that never was, within the mint caps | nothing |
