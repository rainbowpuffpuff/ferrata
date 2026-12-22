# testnet041-volume-1: 18 more round trips on LEZ's public testnet (v0.4.1) and Sepolia, ETH and TUSD: 18 deposits, 18 private claims, 18 burns

Written by `out/volume/bin/readme.py` at 2026-12-22T16:47:31Z, from the files of this folder. Agent "volume" (wave 6), 22 December 2026. Times are UTC.

**Every account in this record is one of the owner's test accounts. No outside user took part.** The two LEZ wallets are run022's user (U) and recipient (R) (`testnet041-bridge-1`); the Sepolia depositors are `0xF09425813074E8B3d8c8C293eA0C7Bdd94C7317f` (run022's) and `0xE8B2E407C5bD64b3EC41c95b48E6dC6A165025Dd`; the 18 burn recipients are fresh Sepolia addresses made on this PC for this run (`reads/burn-recipients.tsv`; keystores kept off the record).

**The 18 deposits were made by another coordinator session of the owner's, not by this lane** (22 Dec, 11:07:48Z to 11:11:49Z, Sepolia blocks 12389292 to 12389311). Their source is that session's log, `out/trips/raw/deposits.log`, copied with its per-deposit logs to `reads/trips/`. This lane sent nothing on Sepolia.

## Summary

- **In:** 18 deposits (9 of 0.001 ETH, 9 of 100 TUSD), all successful on Sepolia; one ImportRoot on LEZ (`state/tx/bridge-import/`) imported the vault's root over all 20 leaves; then **18 private claims** (`--no-delay`), each proven on this PC by r0vm 3.1.0: on the CPU, except the last 7, proven on this PC's GPU by the CUDA build of r0vm 3.1.0 (through a launcher that uses the GPU when it is free; `tools.sha256`).
- **Out:** **18 burns** (9 of 100 TUSD, 9 of 0.001 ETH; 17 private, 1 public), each to its own fresh Sepolia address. **B**, the last burn's LEZ block, is **26636**. The lane return2 releases them (`reads/handoff.md`).
- **Fees on LEZ:** each wallet paid its private transactions' fees from its own private /0, funded by payer-022 (F1, F2, F3: public transfers to the wallets' public /0) and moved there by 3 proven transfers (`seqnet-fund --private-only`: R-shield 100,000,000, U-shield 106,000,000, U-shield2 30,000,000); 3 of U's burns (U-b01, U-b02, U-b03) paid from what run022's gas drops had left in U's one-time accounts. The gas-drop relayer was not used (below).
- Every transaction below was read back from the chains' JSON-RPC with no explorer (`transactions.tsv`, `recheck.py`).
- `state/tx/` holds every recorded LEZ transaction in the layout ferrata-day1 keeps a stage in: the ImportRoot as ferrata-day1 stored it (`bridge-import/`); payer-022's transfers and each queue transaction written in that layout from this lane's own records (`transfer-F1` to `-F3`, `queue-<task>`; each file names its source), so that `scripts/verify-testnet041.py` reads each one again at its block.
- Checks: `scripts/verify-testnet041.py` on this record with `testnet041-bridge-1`: **10 checks: 7 PASS, 0 FAIL, 3 PENDING, 0 SKIP** (PASS: network, bridge-program, recorded-txs, vault, deposits, bridge-lez, l1-inscription; PENDING: seals, releases, finality; `checks/verify-volume.txt`); the leak scan of both records: **CLEAN (0 findings; not run: nothing)** (`checks/leakscan-volume.txt`). PENDING: seals and releases wait for the return leg (the lane return2); finality waits for Bedrock to finalize the blocks.

## The 18 round trips

Wrapped tokens are fungible, so a row is a pairing, not a trace. 9 burns spent the tokens of the claim they waited for (same row). The others spent balances that were already on LEZ before this lane began (U's private /0 held 0.007 ETH and 100 TUSD, R's public /0 0.001 ETH: `steps/pre-U-recover.log`, `steps/pre-R-recover.log`); they are paired, token by token, with the remaining deposits in leaf order. After the run the wallets hold U 0.004 ETH; R 0.004 ETH and 100 TUSD, all of it in private /0 (the start balances plus the claims minus the burns), as each wallet's read-only `recover` at the end lists it, with no deposit left unclaimed (`reads/recover-end-U.txt`, `reads/recover-end-R.txt`).

| # | deposit (Sepolia) | leaf | wallet | claim (LEZ) | burn (LEZ) | burn kind | Sepolia recipient |
|---|---|---|---|---|---|---|---|
| 1 | 0.001 ETH `0xd44eeb1f…` block 12389292 | 2 | U | `a66c610003…` block 26628 | 0.001 ETH `e43668b9ec…` block 26636 (U) | private | burn-18 `0xbDaAf13940949906d6a78c61ae68a76379dA7Ce5` |
| 2 | 100 TUSD `0x0ae19a52…` block 12389295 | 3 | R | `9c5a2fccc9…` block 26556 | 100 TUSD `0586f17ed2…` block 26563 (R) | private | burn-14 `0x104f89395A9ED7aF52139b18025B11315B49ABd9` |
| 3 | 0.001 ETH `0x3ec0f6af…` block 12389297 | 4 | R | `af76b59b4c…` block 26649 | 0.001 ETH `37685cf31b…` block 26419 (R) | public | burn-09 `0x2158dFdF841B4FFfb90Cc55B54b3796ad70A39b8` |
| 4 | 100 TUSD `0x8a2ad269…` block 12389300 | 5 | R | `cdcb5a0e70…` block 26569 | 100 TUSD `87aaa858cf…` block 26576 (R) | private | burn-15 `0x78f408555595B01CBDd9fa1fa7F58DaF1C700bdF` |
| 5 | 100 TUSD `0x666afad2…` block 12389300 | 6 | U | `ea5e6b95fe…` block 26554 | 100 TUSD `7af5d757bc…` block 26560 (U) | private | burn-10 `0x29704871237acDa1C4965b6a4e546fc00D3968e8` |
| 6 | 0.001 ETH `0x2859fdfd…` block 12389301 | 7 | U | `51b27b5251…` block 26641 | 0.001 ETH `b74934cae5…` block 26426 (U) | private, fee from a gas drop | burn-01 `0x3C404f6B869BCdFD7AfBd8a472D9BaC6F10bDB09` |
| 7 | 0.001 ETH `0xef152415…` block 12389301 | 8 | R | `c1622f8f58…` block 26651 | 0.001 ETH `c06df9d24b…` block 26442 (U) | private, fee from a gas drop | burn-02 `0xEF9727D19DA63d0Da409A90c907cC630b18D336d` |
| 8 | 100 TUSD `0x1c1d1061…` block 12389304 | 9 | R | `a17b8e4ddd…` block 26589 | 100 TUSD `ba2f656fc7…` block 26596 (R) | private | burn-16 `0xED103F014CE7177246549dA2110Dea5684A3641b` |
| 9 | 100 TUSD `0xe3df7549…` block 12389304 | 10 | U | `2daad87de4…` block 26566 | 100 TUSD `c2090c1f58…` block 26574 (U) | private | burn-11 `0x1208972fc6a9018e2B82FBB0698fb9C011Dd3947` |
| 10 | 0.001 ETH `0xd5ce4ebe…` block 12389305 | 11 | R | `8d8280e12e…` block 26653 | 0.001 ETH `feb905594b…` block 26461 (U) | private, fee from a gas drop | burn-03 `0xEDd90960aCd0527a2c43ce46EaB21A5F2F26424d` |
| 11 | 0.001 ETH `0xc2df36d7…` block 12389305 | 12 | U | `fbb575e43b…` block 26648 | 0.001 ETH `6f91424177…` block 26470 (U) | private | burn-04 `0x207481Fbf099EA0aF06043e3Ef0ffBfA49935655` |
| 12 | 100 TUSD `0xfc7be429…` block 12389307 | 13 | R | `48051fc7d7…` block 26609 | 100 TUSD `2fba36faf0…` block 26621 (R) | private | burn-17 `0x0565029A752577546f7b657b42Bc9664F61bBB53` |
| 13 | 100 TUSD `0xe269824e…` block 12389307 | 14 | U | `509e849094…` block 26580 | 100 TUSD `e4c89f31dc…` block 26593 (U) | private | burn-12 `0x4ef4E16a352594113cd67b869dBb6Aa02b2ce952` |
| 14 | 0.001 ETH `0x19eedf62…` block 12389308 | 15 | U | `699aaf404d…` block 26650 | 0.001 ETH `4a52d92ed3…` block 26475 (U) | private | burn-05 `0xB939375A586209441Bc540752cD5052d043C4219` |
| 15 | 0.001 ETH `0x7e814550…` block 12389308 | 16 | R | `a83cfdcab1…` block 26655 | 0.001 ETH `19b73f2982…` block 26483 (U) | private | burn-06 `0x30EbA2FCb0490E4c747a4Bba1e0230f11dfaCBe6` |
| 16 | 100 TUSD `0xf037de32…` block 12389310 | 17 | U | `442005c23d…` block 26603 | 100 TUSD `edcd4a6e73…` block 26614 (U) | private | burn-07 `0xB1f72e8a3caf581eFfa82Ce9651C7F7e7118a91E` |
| 17 | 100 TUSD `0x2953a33d…` block 12389310 | 18 | R | `45c0a1c7a0…` block 26647 | 100 TUSD `13bf5a574f…` block 26488 (U) | private | burn-08 `0x4cCE4027aec5AbeDf4f0236A3d0781aAe4699687` |
| 18 | 0.001 ETH `0x60a342e4…` block 12389311 | 19 | U | `0266790807…` block 26652 | 0.001 ETH `7f4206e294…` block 26496 (U) | private | burn-13 `0x2CF047Ee5A07b67b3AFAe1E7e9EdB28bE1440b7f` |

Full hashes: `transactions.tsv` (every row re-read: block, status, fee, block hash, Bedrock status). The deposits' commitments and depositors: `reads/trips/deposit-*.log`.

## Costs

- **LEZ fees: 238,017,256 native LEZ units over 43 transactions** (`fee_base + tip` from each receipt; every tip 0; the rest of each reserve is refunded to the payer).
  - payer-022 (its transfers F1-F3 and the ImportRoot): 3,581,960 over 4 (4,432 to 3,568,392 each)
  - burns: 103,667,240 over 18 (1,295,632 to 6,022,448 each)
  - moves to private /0: 15,525,712 over 3 (5,163,400 to 5,181,288 each)
  - claims: 115,242,344 over 18 (6,360,576 to 6,411,752 each)
- **Sepolia: 0.000002633796 ETH in gas for 29 transactions** of the other session (deposits, approvals, the TUSD mint, the ETH top-up). Moved: 9 x 0.001002 ETH and 9 x 100.25 TUSD into the vault (denomination plus relay fee).
- **The stop rules were never near:** the largest LEZ fee charged was 6,411,752 (limit 100,000,000; every LEZ transaction also capped by `FERRATA_DAY1_MAX_FEE_CAP=100000000` where ferrata-day1 signs). This lane sent nothing on Sepolia.

## Times

From the start of the command that sent the transaction to its block's own time (proving included). Until 16:06Z every proof ran on this PC's CPU, within the lane's 12 cores at `nice -n 5`: until 12:02Z each proof had 6 threads; from then a proof took 12 threads when the other wallet had none running and 6 when both proved (`reads/slots.log`). The owner's other jobs kept the machine busy (load average 55 to 65 on 20 cores), so r0vm got about 3.5 cores with 6 threads and 5.5 with 12. From 16:06Z (U) and 16:08Z (R) `RISC0_SERVER_PATH` was the GPU launcher; every proof after that ran on the GPU (`reads/gpu-log-volume.txt`). By then all 18 burns were in blocks.

- private claim, CPU: 11, median 7 min 9 s, from 3 min 33 s to 9 min 49 s
- private claim, GPU: 7, median 1 min 12 s, from 0 min 59 s to 4 min 44 s
- private burn (CPU): 17, median 7 min 46 s, from 3 min 7 s to 14 min 57 s
- public burn: 1, median 1 min 13 s, from 1 min 13 s to 1 min 13 s
- move to private /0: 3, median 5 min 47 s, from 5 min 28 s to 7 min 58 s
- first step 11:16:43Z; last burn in block 26636 at 15:52:41Z; last claim at 16:21:35Z

## What went wrong, and what changed during the run

- **The agent's own session stopped from 13:30Z to 16:02Z** (its account's usage limit, not the work). The tmux scripts
  kept running unattended: the import poller took the 13:49Z session's record (slot 11851072, execution block
  12389984) at 14:11:14Z and the ImportRoot was applied at 14:14:07Z (block 26549); the queues made the nine
  claim-then-burn pairs; `watch.sh` wrote the final handoff at 15:53:30Z, 49 s after B's block (15:52:41Z).
- **The sequencer re-included two burns in later blocks.** U-b04 was first read in block 26468 and is now in 26470;
  U-b11 was first read in 26573 and is now in 26574 (same transactions, applied; `reads/burns-recheck-1603Z.txt`). The
  first handoff (15:53:30Z) gave their first blocks; it was written again at 16:05:07Z with the blocks they are in and
  a note. B (26636) did not change. Every done marker was read again at the end (`reads/remark-final.txt`).
- **Sepolia's public RPCs refused bursts (HTTP 429).** Twelve times a command was refused before it sent anything
  (U-b11 4, R-c09 4, U-b12 2, R-p09 1, a recover 1) and was run again 30 s later (`steps/run-retries.log`); nothing was
  sent twice. A retried command's LEZ reads were outside the 75 s RPC lock, so for those minutes the lane may have
  read the testnet a little above 2 requests a second.
- **The last 7 claims were proven on the GPU** (U-c12, U-c15, U-c19, R-c04, R-c08, R-c11, R-c16), through the launcher
  `tmp/r0vm-auto/r0vm` (CUDA r0vm 3.1.0 when the GPU is free, else the CPU r0vm), after its note said it was tested
  on a private LEZ transfer. Each was proven and sent within a minute of starting; all were applied. The burns were
  all proven on the CPU.
- **The import waited for the light client.** The last deposit is in Sepolia block 12389311 (11:11:49Z). run-021's
  updater posts one light-client record per two-hour session. The 11:49Z session only finished the job the 09:49Z
  session had opened: its record, slot 11849984, has execution block 12388953, before the last deposit
  (`steps/run-inbound.log`, 12:10:03Z). The ImportRoot had to wait for the 13:49Z session's record. Everything that
  needed no import ran first: U's burns from its own balance and both wallets' moves of native LEZ to private /0.
- **The plan was changed three times to fit that wait** (`reads/changes.log`, `driver/tasks-history/`): U-b13 burns
  0.001 ETH from U's balance instead of 100 TUSD after a claim (9 ETH and 9 TUSD burns); after the import U does five
  claim-then-burn pairs and R four, and every other claim waits until after B; the claims after B wait for both
  wallets' last burns, so the wallet that finishes first leaves all 12 threads to the other.
- **Proofs were slower than planned.** The owner's other jobs kept the load average at 55 to 65 on this PC's 20 cores.
  U-b01 took 9 min 24 s with 12 threads; U-b02 about 14 min with 6. From 12:02Z a proof took 12 threads when the other
  wallet had none running and 6 when both proved (`reads/slots.log`).
- **The sequencer paused and replaced a block.** No block came from 11:53:41Z until about 12:02Z. Block 26442 was
  then replaced: it had been 1,401 bytes stamped 11:53:41Z and became 240,097 bytes stamped 11:57:35Z, holding U-b02
  (sent at 11:56:36Z). The done marker holds the new block's hash; every transaction was read again at the end
  (`transactions.tsv`).
- **One Sepolia RPC refused old logs.** At 11:16Z publicnode answered `eth_getLogs` over the vault's history with
  "error code 4444: pruned history unavailable". The wallets' reads went to ethpandaops, with onfinality as the
  second; onfinality answered bursts with HTTP 429 (`steps/run-retries.log`).
- **Another party's transactions make LEZ's own bridge program panic in the follower's replay** ("Withdraws are
  disabled in the current version of LEZ", `lez/programs/bridge/src/main.rs:24` of LEZ). These are someone else's
  native-bridge Withdraw calls on the testnet; the replay carried on.
- **Top-up.** A private claim is charged about 6.40 M native LEZ and a private burn 6.02 M; the payer must also hold
  the refunded part of the reserve (about 4 M) when it sends. U pays 19 such transactions, so payer-022 sent it 30 M
  more (F3, 12:18Z) and U moved that to its private /0 too (U-shield2).
- **Not used: the gas-drop relayer.** The claims pay their LEZ fee from the wallet's own private /0
  (`--no-gas-drop`). A gas drop would cost one more proof on this PC per claim; the relayer was not funded.
- **No ImportFees was needed.** The deployed bridge program (image `b6cafbf7…`) does not check a token's
  `known_until` when it takes a claim (only the older B1 program did), so leaves 2 to 19 were claimable after the
  ImportRoot alone.
