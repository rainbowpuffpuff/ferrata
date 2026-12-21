# testnet041-freezes-2: a LEZ burn refused in a block (exit code 242 FROZEN), then the freeze lifted

Made on 2026-12-21 from 11:44Z to 12:31Z by agent "freezes2", from branch `testnet-041-freezes2`.

`testnet041-freezes-1` showed every freeze refusing, but no refused LEZ action reached a block (its "Not done"). This
record adds one: a public burn that the zone took into a block and refused with exit code 242 `FROZEN`. The owner chose
this (option A of the freezes lane's request) on 2026-12-21 at about 11:40Z.

**Public network:** LEZ's public testnet (`https://testnet.lez.logos.co`, v0.4.1, zone `52a0e231…1bcb`). 4
transactions, testnet funds only. T1 was sent by the `ferrata` CLI (`--send --yes`); F1, B and L by `ferrata-day1 send`
with `FERRATA_TESTNET_SEND=yes`. Nothing was sent on Sepolia (reads only), and nothing on mainnet.

**In short:**

- **T1** moved 0.001 ETH from run-022's user's private account /0 to the recipient's public account /0, as run-022's T1
  did (`e2e/runs/testnet041-bridge-1`).
- **F1** froze burns of the whole bridge configuration for 1 hour of the bridge's clock.
- **B** is the recipient's public burn of that 0.001 ETH, sent anyway. The zone put it in block 25,288 at #0 and
  refused it. Its receipt says failed. The program exited with code 242 (`FROZEN`). The fee, 1,067,160 LEZ units,
  was charged to the recipient. The holding stayed 0.001 ETH.
- **L** lifted the freeze (until 0). After it, the CLI plans the same burn and `Gate::admit` admits it.
- **No burn was sent after the lift.** The 0.001 ETH stays in the recipient's public holding,
  `holder(cid, 0x475363e3…0280)`.
- **Nothing is frozen now.** At 12:10Z the configuration's gate, the ETH gate and the TUSD gate each had no freeze, and
  `Gate::admit` was ok for a mint and a burn (`lez/logs/*-final-*.log`). The configuration's gate and the ETH gate
  were checked again at 12:33Z, the same (`lez/logs/*-end-*.log`).

## The steps

| step | what | transaction | block | outcome |
|---|---|---|---|---|
| T1 | `ferrata transfer --amount 0.001 --to 0x475363e3…0280`: the user's private /0 to the recipient's public /0 (proven on this PC) | `b32466122ee991c8e08c17b7d136825568b689f148e20f57e61a347067391883` | 25,280 #1 | applied. Fee 5,640,944 LEZ units, paid by a gas drop's one-time account |
| F1 | `Freeze`: burns of the whole configuration until 1797856344000 ms (the record's time + 1 h) | `5e99f9c607db3d953017da68d9181d7efbe37d6847fa95c6c19f7788f4027f59` | 25,285 #2 | applied. Fee 1,681,488 LEZ units, paid by payer-022 |
| B | the recipient's public `Burn` of 0.001 ETH (burn counter 1), sent while burns are frozen | `925e666cd11cc40ca94450523238c35902fff1fd7ec5624153646ed3f2237bf1` | 25,288 #0 | **failed: exit code 242 `FROZEN`**. Fee 1,067,160 LEZ units, charged to the recipient. Holding unchanged (0.001 ETH) |
| L | `Freeze` lifted: until 0 | `e1388aeee3f19b8dab0a6a76245184b3c31f3f34d8ff6e8485265e71d2636309` | 25,290 #1 | applied. Fee 1,681,416 LEZ units, paid by payer-022 |

LEZ fees are in native LEZ units. The four blocks were Pending on Bedrock (not yet final) when last read: blocks
25,285 to 25,290 at 12:30Z (`checks/verify-freezes2.txt`, `finality`), block 25,280 at 12:19Z (`reads/where-lez/`).
`transactions.tsv` has each block's hash, the tip (0) and the refund.

## The refused burn

**How it was built.** `ferrata-day1 sign --stage bridge-burn-frozen-f2` is new on this branch
(`lez/updater/sequencer/src/day1.rs`, `burn_frozen`). It builds the burn that `ferrata burn --from public --account 0
--amount 0.001 --recipient 0xF85F…2e75 --payer <the holder>` builds:

- **The same note**, made from the recipient's seed (`BurnNote::create` with `Seed::bridge_keys`). The stage checks
  that its r and COut equal those of the CLI's dry run (`cli/20261221T115151Z-burn-planned-before.log`: burn counter
  1, r `0x4505e19d…8edb`, COut `0x5e466e03…ffe2`).
- **The same call** (`cli/src/lez.rs` `plan_burn_at`): the holder's own actor signs; `holder`, `token`, `config` and
  `burn(r)` follow as PDAs; the message is `BridgeMessage::burn`.
- **The same signing:** LEZ's wallet over the recipient's wallet files, `send_pub_tx_paid_by` with the holder as payer.

Only the CLI's check before sending (`gate_refusal`, `cli/src/lez.rs:448`) is skipped. The wallet's own refusal to
sign a transaction whose simulation reverts is lifted (`set_allow_revert`).

**Who paid the fee:** the recipient's own native LEZ. The holder signs and pays, as the CLI builds a public burn with
`--payer` set to the holder. B2 in `testnet041-bridge-1` was built the same way (`--payer $RPUB0`, its
`driver/claims.sh:99`). payer-022 did not sign B.

**The guard.** The stage signs nothing unless the program's own `Gate::admit` (`lez/bridge-wire/src/lib.rs:490`)
refuses the burn with 242 first. It runs on the gates the zone holds, in the program's order: the token's gate, then
the configuration's. The stage also requires that:

- the holding covers the amount;
- the note is the CLI's;
- the wallet's simulation reverts;
- the maximum fee is within `FERRATA_DAY1_MAX_FEE_CAP` (100,000,000 LEZ units).

What it did:

- **Before the freeze** (11:54:28Z) it refused to sign: `Error: Gate::admit admits this burn now (the token's gate
  and the configuration's): the zone would burn it; nothing signed` (`lez/logs/*-burn-sign-f2-pre.log`).
- **Under the freeze** (12:00:58Z):
  - The configuration's gate gave 242. Burns were frozen until 1797856344000 ms; the gate's clock read 1797852744000
    ms. The ETH gate admitted the burn.
  - The wallet's simulation: `Program exited with non-zero code 242 after 28865 cycles`.
  - It signed at 12:01:21Z: 950 bytes, gas limit 165,557, maximum fee 2,164,591 LEZ units, the recipient's nonce 1
    (`state/tx/bridge-burn-frozen-f2/stage.json`).

**The CLI refused the same burn before sending** (12:00:42Z, `cli/*-burn-frozen-cli.log`):

```
error: refused: LEZ bridge program exit code 242 FROZEN (checked before sending: burns of the whole configuration are frozen until Ethereum time 1797856344 (2026-12-21 12:32:24 UTC as the bridge's attested clock counts it; …
```

**In its block** (block 25,288, hash `c6370b73…11d9`, stamped 12:02:35Z):

- **The receipt:** failed (`reverted`). Exec gas 132,445, storage gas 950, fee 1,067,160 LEZ units, tip 0, refund
  264,896 LEZ units (`reads/where-lez/where.jsonl`). The sequencer's `getTransaction` says `success: false`
  (`reads/recheck-lez-1211Z.jsonl`).
- **The exit code: 242.** A LEZ receipt holds no exit code. `ferrata-day1 send` re-executes the block in its follower,
  which gives `Program exited with non-zero code 242 after 28865 cycles`
  (`state/tx/bridge-burn-frozen-f2/00.result.json`).
  The wallet's simulation before signing predicted the same gas (132,445) and the same fee (1,067,160 LEZ units).
- **The fee was charged.** At 12:10:56Z the recipient held 47,636,928 LEZ units at nonce 2
  (`reads/balances-1210Z.txt`). That is the 50,000,000 that `testnet041-bridge-1` sent it, less B2's fee (1,295,912)
  and B's (1,067,160).
- **The holding is unchanged.** `holder(cid, recipient)` held 1,000,000,000,000,000 base units (0.001 ETH) at 11:52:09Z,
  before B, and at 12:10:24Z, after L (`held`, in `lez/logs/*-burn-check-f2-pre.log` and `*-burn-check-f2-after.log`).

The burn's note values r and COut (counter 1) are in its transaction's bytes, so they are public in block 25,288. The
record keeps them.

## The freeze and its lift

Both used `ferrata-day1 sign --stage bridge-freeze-*`, from `testnet041-freezes-1`. Each was signed by the
configuration's freeze authority `HP97hJNBYk5psAhEre222jDwejPivX1hwJAW1oTjRjcn`. payer-022
`ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb` co-signed and paid.

- **The clock.** The freeze is timed by the attestation instance `5a4db249…`'s record at slot 11,843,264. That record
  binds Sepolia block 12,382,673 (`0xb7f8f250…6670`, time 1797852744 = 2026-12-21 11:32:24Z). The block's RLP header
  and proofs are in `reads/record-11843264/`, read from Sepolia with `fetch.py proof`. The first check, at 11:55:04Z,
  failed because that header was not fetched yet.
- **F1** (`--scope config --mints no --burns yes --hours 1`) froze burns until 1797856344000 ms (12:32:24Z by the
  bridge's clock). It moved the configuration gate's clock from 1797803988000 to 1797852744000 ms. The freeze
  authority used nonce 4, payer-022 nonce 19.
- **L** (`--lift yes --record-slot 11843264`) set until to 0. The freeze authority used nonce 5, payer-022 nonce 20.
- **After L** (12:10Z; the first two lines again at 12:33Z, `lez/logs/*-end-*.log`):
  - the configuration's gate and the ETH gate: mints_until 0, burns_until 0, `Gate::admit` ok for a mint and a burn;
  - the TUSD gate: clock 0, ok;
  - one freeze authority, no watcher, no pending handover; the freeze authority's next nonce is 6.

The gate's clock is the bridge's attested Ethereum time, not wall time. It moves only when a transaction brings a newer
record. So the freeze would have held until a record past 12:32:24Z arrived. L lifted it at once.

## After the lift

- **The CLI's dry run** (12:09:57Z, `cli/*-burn-planned-after.log`) plans the same burn: 0.001 ETH from public /0 to
  the same recipient, the holder paying. It uses **burn counter 2**: the CLI counts refused burns too
  (`next_burn_counter`, `cli/src/lez.rs:372`), so it never reuses note r1, which block 25,288 made public. Its r and
  COut are redacted (see "Files").
- **The stage's check** (12:10:24Z) of the counter-1 burn, with the same message (sha256 `366d16e2…82d8`): both gates
  admit it, and the wallet's simulation does not revert (161,004 cycles).
- **No burn was sent.** The 0.001 ETH stays in the recipient's public holding.

## The sequencer replaced head blocks once

At 12:00:34Z, while F1 waited, the follower found that the sequencer had replaced its blocks above 25,284. The
follower was at block 25,286 (`a2cab7a8…`); the head was 25,285. It restored at 25,282 and followed the new chain
(`lez/rewinds.tsv`).

F1 is in the new chain's block 25,285 at #2 (`88dc8e58…`, stamped 11:59:35Z). The follower settled it there at
12:00:36Z, and every later read found it there (12:11Z, 12:19Z, and the checks from 12:20Z to 12:31Z). Each transaction
is in the block its state file names.

## Costs

- **T1:** 5,640,944 LEZ units (exec gas 467,378, storage gas 237,740). Paid by the gas drop's one-time account
  `0x1046b778…f80d`, from its relayer's credit (30,051,510 LEZ units left before T1).
- **F1 and L:** 1,681,488 + 1,681,416 = 3,362,904 LEZ units, paid by payer-022. payer-022 held 512,064,120 at nonce 19
  after `testnet041-freezes-1`, and 508,701,216 at nonce 21 at 12:10:56Z (`reads/balances-1210Z.txt`). The difference
  is exactly the two fees.
- **B:** 1,067,160 LEZ units, paid by the recipient.
- **In all:** 10,071,008 LEZ units.
- **Maximum fees:** F1, B and L each declared at most 100,000,000 LEZ units (`FERRATA_DAY1_MAX_FEE_CAP`): F1 and L
  exactly that, B 2,164,591. T1's was set by the CLI's wallet. Its receipt charged 5,640,944 and refunded 3,525,590.

## Checks

Run on 2026-12-21 by `tools/check.sh`: `scripts/verify-testnet041.py` on this record with `e2e/runs/testnet041-bridge-1`
(`--expect-delta 39660`, the reproducible program binaries, r0vm 3.1.0), then `scripts/leakscan-testnet041.py` with
`--keys` for run-022's keys and its roles' keys. Full outputs are in `checks/`. The two end checks of the gates
(`lez/logs/*-end-*.log`, 12:33Z) were added to the record after these runs; they name no transaction.

```
verify-testnet041 2026-12-21T12:29:23Z: records e2e/runs/testnet041-freezes-2, e2e/runs/testnet041-bridge-1
PASS    network  1.6 s
PASS    bridge-program  4.1 s
PASS    recorded-txs  1.0 s
PASS    vault  10.2 s
PASS    deposits  16.9 s
PASS    bridge-lez  0.0 s
PENDING seals  0.0 s
PENDING releases  0.0 s
PENDING finality  2.6 s
PASS    l1-inscription  4.7 s
10 checks: 7 PASS, 0 FAIL, 3 PENDING, 0 SKIP
requests by host: ethereum-sepolia-rpc.publicnode.com 55, rpc.sepolia.ethpandaops.io 38, testnet.blockchain.logos.co 10, testnet.lez.logos.co 20
exit=0 2026-12-21T12:30:04Z

# leak scan of e2e/runs/testnet041-freezes-2, e2e/runs/testnet041-bridge-1
LEZ: blocks 25235–25310 read and linked; 8 transactions of the run's 2 accounts and programs (or named by the record) kept, from 5 blocks
Sepolia: 17 transactions named by the record read; 22 logs of the vault 0x1f4ee38caec1e59427137ee36d47540cb8be7112, from eth_getLogs over their blocks
sides: 2 deposits, 0 claims, 3 burns, 0 releases; 7 shared public constants allowed
  links: NOT RUN: the record has no deposit/claim nor burn/release pair
  note: the public signer ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb signs 2 claims/burns (they are linked to each other): burn 5e99f9c607db3d95… LEZ block 25285 #2 (Public, applied); burn e1388aeee3f19b8d… LEZ block 25290 #1 (Public, applied)
  note: the public signer HP97hJNBYk5psAhEre222jDwejPivX1hwJAW1oTjRjcn signs 2 claims/burns (they are linked to each other): burn 5e99f9c607db3d95… LEZ block 25285 #2 (Public, applied); burn e1388aeee3f19b8d… LEZ block 25290 #1 (Public, applied)
0 pairs compared; 0 links
  keys of $W/keys/rfp022: 10 keys, none in 31 public files (ferrata-day1 secrets-check)
  keys of $W/keys/rfp022-roles: 2 keys, none in 31 public files (ferrata-day1 secrets-check)
  the record's files: 0 values under secret-like names, searched in 31 public files
verdict: INCOMPLETE (0 findings; not run: links: no deposit and claim (nor burn and release) in this record)
exit=2 2026-12-21T12:30:24Z
```

- **`recorded-txs` shows the refused burn** as a failed receipt at its block: `bridge-burn-frozen-f2/00:
  925e666cd11cc40c… block 25288 #0 reverted; exec gas 132,445, storage gas 950, fee 1,067,160; exit code 242`.
- **`bridge-lez`** accepts a reverted bridge transaction only when this record's own state file names it refused
  (`scripts/verify-testnet041.py`, `c_bridge_lez`, changed on this branch). Every other bridge transaction must be
  applied.
- **`l1-inscription` passes.** LEZ blocks 25,285, 25,288 (the refused burn's) and 25,290 are inscribed byte for byte
  in channel `04…04` on the Logos Blockchain, at L1 heights 184,443, 184,451 and 184,457.
- **`finality` is PENDING:** the blocks were not yet final on Bedrock. It counts each of the three stage transactions
  twice: once from its state files and once as named by the record. A later run will settle it.
- **`seals` and `releases` are PENDING:** these two records hold no checkpoint or release. Those are in
  `e2e/runs/testnet041-return-1`.
- **The verifier's scan starts at the first block a state file names** (25,285), so T1 (block 25,280, a CLI transfer
  with no state file) is outside it. `tools/check-wide.sh` runs it again with `--margin 6`
  (`checks/verify-freezes2-margin6.txt`):

```
verify-testnet041 2026-12-21T12:30:24Z: records e2e/runs/testnet041-freezes-2, e2e/runs/testnet041-bridge-1
PASS    network  1.6 s
PASS    recorded-txs  1.2 s
PASS    bridge-lez  0.0 s
        4 LEZ transactions named by the records read again, 4 of them to the bridge program (each applied, but 1 the records name as refused, reverted as named); 7 nullifiers of their private actions, each spent exactly once in the scanned blocks 25279–25311
        b32466122ee991c8… block 25280 #1 PrivacyPreserving applied (bridge program): 7 private actions; named in testnet041-freezes-2/README.md: | T1 | `ferrata transfer --amount 0.001 --to 0x4
3 checks: 3 PASS, 0 FAIL, 0 PENDING, 0 SKIP
requests by host: testnet.lez.logos.co 6
exit=0 2026-12-21T12:30:27Z
```

**The leak scan**, in `check.sh`'s range (blocks from 25,235), has no pair to compare: the refused burn has no
release, and bridge-1's claims are in earlier blocks. So its verdict is INCOMPLETE, with 0 findings
(`checks/leakscan-freezes2.txt`). `tools/check-wide.sh` runs it again from block 22,191 (bridge-1's first LEZ block,
22,241, less the default margin of 50), where bridge-1's claims are (`checks/leakscan-freezes2-from22191.txt`):

```
# leak scan of e2e/runs/testnet041-freezes-2, e2e/runs/testnet041-bridge-1
LEZ: blocks 22191–25311 read and linked; 143 transactions of the run's 2 accounts and programs (or named by the record) kept, from 138 blocks
Sepolia: 17 transactions named by the record read; 22 logs of the vault 0x1f4ee38caec1e59427137ee36d47540cb8be7112, from eth_getLogs over their blocks
sides: 2 deposits, 6 claims, 6 burns, 0 releases; 7 shared public constants allowed
  note: the public signer ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb signs 3 claims/burns (they are linked to each other): burn d9bc3a62de1f1e25… LEZ block 22445 #0 (Public, applied); burn 5e99f9c607db3d95… LEZ block 25285 #2 (Public, applied); burn e1388aeee3f19b8d… LEZ block 25290 #1 (Public, applied)
  note: the public signer 5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno signs 2 claims/burns (they are linked to each other): burn 60c123a7d3c61450… LEZ block 22448 #0 (Public, applied); burn 925e666cd11cc40c… LEZ block 25288 #0 (Public, reverted)
  note: the public signer HP97hJNBYk5psAhEre222jDwejPivX1hwJAW1oTjRjcn signs 2 claims/burns (they are linked to each other): burn 5e99f9c607db3d95… LEZ block 25285 #2 (Public, applied); burn e1388aeee3f19b8d… LEZ block 25290 #1 (Public, applied)
24 pairs compared; 0 links
  keys of $W/keys/rfp022: 10 keys, none in 299 public files (ferrata-day1 secrets-check)
  keys of $W/keys/rfp022-roles: 2 keys, none in 299 public files (ferrata-day1 secrets-check)
  the record's files: 0 values under secret-like names, searched in 299 public files
verdict: CLEAN (0 findings; not run: nothing)
exit=0 2026-12-21T12:30:48Z
```

The notes name public signers that sign more than one public transaction the scan keeps:

- The freeze authority and payer-022 sign F1 and L.
- payer-022 also signed `testnet041-bridge-1`'s funding of the recipient (`d9bc3a62…`, block 22,445).
- The recipient's public account signs B2 (`testnet041-bridge-1`) and B.

These are the operator's roles and a public holder. A burn from a public account is public by design: the CLI says so
before it plans one (`!! Burn from a public account: the holder, its balance and the burn are public on LEZ.`).

`scrub.txt` holds two checks:

- `ferrata-day1 secrets-check`: no key of `$W/keys/rfp022` (10 keys) or `$W/keys/rfp022-roles` (2 keys) is in any file
  of this record.
- `scripts/scrub_records.py`: no file names this machine.

## Not checked

- **Finality.** The four blocks were Pending on Bedrock when read.
- **The user's and the recipient's seeds and wallet files** were not searched for in the record by content.
  `secrets-check` reads only `*.key` files, and this lane never reads a seed. The new stage prints no key: only the
  note's r and COut, which the burn makes public.
- **The CLI binary** is the return run's build of `testnet-041-all` at `bfe9d9fd` (`tools/ferrata-cli.sha256`), not a
  build of this branch. Since then the CLI's source changed only in the release path (`cli/src/flow.rs`,
  `pending_root`), which these runs do not take.
- **The signing build is not the committed one.** F1, B and L were checked and signed by the build of 11:51Z, from the
  working tree before the commit. The committed source differs only in one thing: its `stage.json` keeps 3 fields of the
  wallet's config, not the whole file. Both sha256 sums are in `tools/ferrata-day1.sha256`.

## Re-check, with no explorer

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-freezes-2 e2e/runs/testnet041-bridge-1 --expect-delta 39660
# the same, with T1's block in the scan
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-freezes-2 e2e/runs/testnet041-bridge-1 --expect-delta 39660 --margin 6
# the refused burn's block, decoded, with each hash recomputed
python3 -I scripts/lez-read.py --lez https://testnet.lez.logos.co block 25288
```

## Files

- **`transactions.tsv`:** the 4 transactions, with the bridge record's columns and `chain` first.
- **`actions.tsv`:** every refused or passing action: 5 CLI runs, 11 `ferrata-day1` checks and signings, and the
  burn's receipt.
- **`state/tx/*/`:** the three `ferrata-day1` stages (F1, B, L):
  - `00.tx`: the signed LEZ transaction, as sent;
  - `00.json`: its label, signers and nonces, gas limit and maximum fee;
  - `00.result.json`: its block and receipt, and for B the exit code;
  - `stage.json`: for a freeze, the gate before and the gate expected after; for B, the gates, `Gate::admit`'s
    answers, the note, the wallet's dry run, and the fee payer.
- **`lez/logs/`:** `tools/lez.sh` `freeze-check`, `freeze-sign`, `burn-check`, `burn-sign` and `send`, as run.
  **`lez/rewinds.tsv`:** the follower's record of the replacement (only this lane's row; the rows before 11:40Z are
  `testnet041-freezes-1`'s).
- **`cli/`:** each `ferrata` CLI run, as run:
  - the T1 dry run and send;
  - the burn's dry run before the freeze, under it (refused) and after the lift.
  - The CLI scans the zone from its start on every run. It asks for 1,024-block ranges and halves a range that the RPC
    refuses as over its 10 MiB cap.
  - Redacted: the dry run after the lift prints the note it would make public, `r` and `COut`, of the recipient's next
    burn (counter 2). That burn was never sent. Here, those values would tie it in advance to this holder and its
    recipient if it is ever sent. So they are written `<redacted: the next burn's (counter 2), not sent>`.
- **`reads/`:**
  - the record at slot 11,843,264, with its block's header and proofs (`record-11843264/`);
  - the balances and nonces of the recipient, payer-022 and the freeze authority at 12:10:56Z (`balances-1210Z.txt`);
  - the receipts re-read with `getTransaction` (`recheck-lez-1211Z.jsonl`);
  - where the four transactions are, read from blocks 25,279 to 25,298 at 12:19Z (`where-lez/`).
- **`checks/`:** the verifier's and the leak scan's outputs.
- **`tools/`:** this lane's scripts (this machine's folders written `$W`, `$V`, `$FW`), `ferrata-day1.sha256` and
  `ferrata-cli.sha256`.
- **`scrub.txt`:** the key check and the scrub.
