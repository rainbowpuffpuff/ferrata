# testnet041-freezes-1: every freeze of Ferrata's public deployment, set, refusing, and lifted, on Sepolia and on LEZ's public testnet (v0.4.1)

Made on 2026-12-21 from 00:47Z to 01:31Z by agent "freezes" (wave 5), from branch `testnet-041-freezes`.

**Public networks:**

- **Sepolia:** 12 transactions to run-022's vault `0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112` (FerrataVaultV040). 11 were signed by its freeze authority `0x8751ca0f8CF3168E3e2D56Af3F16a412a4A8Ed23` and 1 by watcher 1 `0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916`, with `FERRATA_SEPOLIA_SEND=yes`.
- **LEZ's public testnet** (`https://testnet.lez.logos.co`): 4 transactions to the bridge program `4673TYrrsTfpSNBc7itUgcQoNR6eobosAh2tRraEecpg` (run-022's configuration `0x1df9bec0…0585c5`), with `FERRATA_TESTNET_SEND=yes`. Each was signed by the configuration's freeze authority `HP97hJNBYk5psAhEre222jDwejPivX1hwJAW1oTjRjcn`, and payer-022 `ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb` co-signed and paid the fee.
- Nothing went to mainnet.

**Every freeze was lifted. Nothing is frozen or paused on either chain:**

- The vault from Sepolia block 12,379,710 on: `sepolia/state.jsonl`, rows `P3-after-lift`, `final` and `final-recheck` (block 12,379,885, 01:30:24Z).
- The LEZ gates from L4 on (block 24,746 #3): `lez/logs/*-check-final-check*.log`, `lez/logs/*-check-roles-check.log` (01:28Z) and `cli/*-status-final.log`.

**How each refused action was shown:**

- **Sepolia:** every refused action is an `eth_call` (free), at the latest block just after the freeze's block. Every send was first made as an `eth_call` that had to be accepted (`sepolia/probes.tsv`).
- **LEZ:** a refused action is shown two ways. One is the `ferrata` CLI's refusal "checked before sending" (a dry run: nothing signed or sent). The other is the bridge program's own `Gate::admit`, run natively on the gates the zone holds.
- **No refused LEZ action reached a block.** "Not done" below says why.

## The freezes

Sepolia transactions are in blocks of the Sepolia chain (chain id 11155111); LEZ transactions are in blocks of the LEZ testnet. The two LEZ rows marked "one Freeze" share the same transaction: a single `Freeze` set the mints flag and the burns flag of the whole configuration together.

| freeze | who set it | transaction | block | the refused action | its exact error, and where it was refused | lifted by | the action then |
|---|---|---|---|---|---|---|---|
| **vault: deposits** (whole vault) | the freeze authority | `0xf499616df749e1074ca0a4f03df8c19968ab345115544979e28fc4962d92dabf` `setDepositsFrozen(true)` | 12,379,694 | D2: a deposit of 0.001 ETH (`depositETH(0, c, 2)` with 0.001002 ETH: the denomination and its 0.000002 ETH relay fee), from run-022's depositor `0xF094…317f` | `DepositsAreFrozen()` (`0x36d5cac2`). The vault's `_checkDeposit`, its first check after retirement (`vault/src/FerrataVault.sol:1221`). eth_call at block 12,379,694 | `0x419da2f5912e97f3b0cb274ff445a45a1bb821adbd9c908f56576665d9850027` `setDepositsFrozen(false)`, block 12,379,695 | D4: the same deposit accepted (eth_call at 12,379,695) |
| **vault: releases** | the freeze authority | `0xdb0cb424cf88ff94ac39f95fedd7d2e7cbf90ab9780ba44f8bcc041b68fb3176` `setReleasesFrozen(true)` | 12,379,697 | R2: the return leg's release of burn B1 again, from its relayer `0x727d…6cfD`. R2b: the same from another sender | `ReleasesAreFrozen()` (`0x6a62cb6b`). `_checkRelease`'s first check (`FerrataVault.sol:1392`), before the nullifier. eth_call at 12,379,697 | `0x1057aee719a44ec973fcf3f8f2eba91389fbde0805b9217c86e9d0d320d726c2`, block 12,379,698 | R4: past the freeze, refused by a later check, `NullifierAlreadyUsed()` (`FerrataVault.sol:1408`): B1 was released on 20 Dec (`e2e/runs/testnet041-return-1`) |
| **LEZ bridge: mints of the whole configuration** (one Freeze) | the configuration's freeze authority (payer-022 co-signs and pays) | `dfd71017644ee66fa93db3e44343fbc29160c92feaedf510d5c3cf1f5050f60a` `Freeze{mints, burns, until 1797825588000 ms}` | 24,739 | a mint: the claim's gate at `config(cid)` | exit code 242 `FROZEN`. The program's `Gate::admit(mint)` (`lez/bridge-wire/src/lib.rs:494`; the claim's call at `lez/guests/bridge/src/main.rs:710`), run natively on the configuration gate the zone holds (`ferrata-day1 … --check-only`, `admit_now`). The CLI's claim of deposit leaf 0 stops earlier, with 250 `ALREADY_CLAIMED` (`cli/src/flow.rs:635`: it was claimed on 19 Dec) | `4b949d545d4f9c5d2bbe5a320fb35b816edfc9bd2f9d1dccd934d98760b7837c` `Freeze{until 0}`, block 24,745 (first seen in 24,744; see below) | `Gate::admit(mint)`: ok |
| **LEZ bridge: burns of the whole configuration** (one Freeze) | (as above) | (as above) | 24,739 | a burn of 0.001 ETH from run-022's user's private account /0 (`ferrata burn`, a dry run) | `refused: LEZ bridge program exit code 242 FROZEN (checked before sending: burns of the whole configuration are frozen until Ethereum time 1797825588 (2026-12-21 03:59:48 UTC as the bridge's attested clock counts it; a freeze authority may lift it sooner); …`. The `ferrata` CLI, before signing (`cli/src/lez.rs:732`). `Gate::admit(burn)` on the zone's gate: 242 | (as above) | the burn dry run is planned (nothing sent); `Gate::admit(burn)`: ok |
| **vault: checkpoints** | the freeze authority | `0xe256e722e8f52634265e0162c5a7c37756fa79947b514ef9a73ef2948c776e46` `setCheckpointsFrozen(true)` | 12,379,701 | K2: the return leg's `submitCandidate` again. K2b: its `finalize` again | `CheckpointsAreFrozen()` (`0x79392e50`). The first check of `submitCandidate` (`vault/src/FerrataVaultV040.sol:38`) and of `finalize` (`_liveCandidate`, `FerrataVault.sol:1365`). eth_call at 12,379,701 | `0xd278457fdc7bce068c1921f3b799edd27482976aa044fcc13e7b6ab9f03a813b`, block 12,379,702 | past the freeze. K4: `ParentNotFinal()` (`FerrataVaultV040.sol:40`). K4b: `UnknownCandidate()` (`FerrataVault.sol:1367`) |
| **vault: ETH deposits** (per token) | the freeze authority | `0x96ac984c2280905d60627923204998009f0141ed94ed1b7fbb1cda95f8d1fd6d` `setTokenDepositsFrozen(ETH, true)` | 12,379,704 | TD2: the deposit of 0.001 ETH | `TokenDepositsAreFrozen()` (`0xb6c684dd`). `_checkDeposit` (`FerrataVault.sol:1224`). eth_call at 12,379,704 | `0xbff772e4b05b51a6bc25148a5f546d3822cc0c30f446ccd4414049b2ec432948`, block 12,379,705 | TD4: accepted |
| **vault: ETH releases** (per token) | the freeze authority | `0xd0a81f6535a06ad32cb35a4deb9fb326cf3d92412cdd88fdf455f448bb88fa33` `setTokenReleasesFrozen(ETH, true)` | 12,379,706 | TR2: B1's release again | `TokenReleasesAreFrozen()` (`0xdad32ed3`). `_checkRelease` (`FerrataVault.sol:1395`). eth_call at 12,379,706 | `0xd443abcd5c5c81253654d4f1e94b798d9ce2dd5a2f8a488dd23b86dbe9d26edc`, block 12,379,707 | TR4: past the freeze, `NullifierAlreadyUsed()` |
| **LEZ bridge: ETH mints and burns** (per token) | the configuration's freeze authority (payer-022 co-signs and pays) | `fcb318c7addf1d68526b3a742d85708728db8f32d421805dbf16dddf20886bcd` `Freeze{token ETH, mints, burns, until 1797825588000 ms}` | 24,746 (#1; first seen at 24,746 #0, before the block was made again) | the same burn of 0.001 ETH (CLI dry run); `Gate::admit` on the ETH gate | `refused: LEZ bridge program exit code 242 FROZEN (checked before sending: burns of this token are frozen until Ethereum time 1797825588 (2026-12-21 03:59:48 UTC …); …`. The CLI, before signing. `Gate::admit` on the ETH gate `token(cid, ETH)` (`main.rs:666` for a mint, `main.rs:893` for a burn): mint 242, burn 242. The configuration's gate: ok | `bd52c22651b309d173ae23079e2dc57fac6a94096dcc62b324d900fd25038f1e` `Freeze{token ETH, until 0}`, block 24,746 (#3; first seen in 24,747) | the ETH burn dry run is planned; `Gate::admit`: ok. Under the ETH freeze, a burn of 100 TUSD (another token) from the same private account was planned |
| **vault: a watcher's pause of checkpoints** (12 h) | watcher 1 | `0x17918bded14afff6e2722dbed24dfa9d89f0f5a2b86a2dc4d4ad8396e6c905f5` `pauseCheckpoints()` | 12,379,709 | P2: `submitCandidate` again. P2b: the watcher lifts its own pause (`setCheckpointsFrozen(false)` from watcher 1) | P2: `CheckpointsAreFrozen()`. P2b: `NotFreezeAuthority()` (`0x6701dea0`): only the freeze authority may lift a pause | `0x21b7b05cf012aa907b046c12a5681ceda4db6939c4cc09fec21ac9cf8ca4b634` `setCheckpointsFrozen(false)` by the freeze authority, block 12,379,710 | P4: past the pause, `ParentNotFinal()` |

**Two role checks, also eth_calls:**

- Watcher 1 setting a deposit freeze: `NotFreezeAuthority()`.
- Run-022's depositor pausing checkpoints: `NotWatcher()` (`0x8d23bcde`, `FerrataVault.sol:1046`).

**The baselines before any freeze** (eth_calls at block 12,379,692):

- The deposit: accepted.
- B1's release: `NullifierAlreadyUsed()`.
- `submitCandidate`: `ParentNotFinal()`.
- `finalize`: `UnknownCandidate()`.

Every refusal and pass, with its block, sender and calldata, is in `actions.tsv`, `sepolia/probes.tsv` and `sepolia/calls/`. The selectors were recomputed with `cast sig`.

### Why the refused actions fail on the freeze, and how "the action then passing" reads

The order of checks was read in the source first.

**Sepolia:**

- **Deposits:** `_checkDeposit` checks retirement (`_checkOpen`), then the vault's deposit freeze, then registration, then the token's deposit freeze, then denomination and index. The deposit probed is valid in every other way: it was accepted before and after.
- **Releases:** `_checkRelease` checks the vault's release freeze first. It checks the token's freeze after the token is registered, and the spent nullifier later.
  - No release can pass on this vault now: both of its burns were released on 20 Dec.
  - So "the action then passing" is the same release getting past the freeze and stopping at a later check, `NullifierAlreadyUsed()`. It is not a new release.
- **Checkpoints:** `CheckpointsAreFrozen` is the first check of `submitCandidate` and of `finalize`. Once lifted, the replayed calls stop at their own later checks, `ParentNotFinal` and `UnknownCandidate`.

**LEZ:**

- The bridge program's claim admits at the token's gate (`main.rs:666`), then at the configuration's (`main.rs:710`).
- A burn debits the holding first (`INSUFFICIENT_BALANCE`, 254), then admits at the token's gate (`main.rs:893`), then at the configuration's.
- The CLI's dry run checks, before signing:
  - for a burn: the holding (254), then the gates (`gate_refusal`, `cli/src/lez.rs:732`);
  - for a claim: the deposit's state (250, `cli/src/flow.rs:635`) before the gates (`cli/src/lez.rs:581`).
- The only deposits on this vault are both claimed. So no claim reaches the gate check in the CLI, and the mint freeze is shown with the program's `Gate::admit` on the zone's gate.

### How the LEZ freezes were set

`ferrata-day1 sign --stage bridge-freeze-*` is new on this branch (`lez/updater/sequencer/src/day1.rs`). It builds the bridge program's `Freeze` message as the bridge module's `lez_action` builds it. Before signing, it:

- reads the configuration from the zone, and checks that the role key is its freeze authority;
- runs the program's own `Gate::freeze` on the gate the zone holds;
- signs with the role key (by path), with payer-022 co-signing as the fee payer.

The freezes' clock is the attestation instance `5a4db249…`'s record at slot 11,839,200. That record binds Sepolia block 12,378,884 (`0xed1e72ed9cfd6265dbbb8fe929f64fb8d83eab92865737c7ada26677618e6e33`, time 1797803988 = 2026-12-20 21:59:48Z). It is a Gloas record, so the message carries that block's RLP header (`reads/record-11839200/`). Each freeze ran for 6 hours of that clock, until 1797825588000 ms (2026-12-21 03:59:48Z). A lift is the same message with `until 0`.

**Before L1:**

- Both gates had clock 0 and no freeze (`cli/*-status-before.log`; `lez/logs/*-check-config-mb.log`, `gate_before`).
- The freeze authority's nonce was 0.

**After L4:**

- Both gates have clock 1797803988000 ms and no freeze (`cli/*-status-final.log`; `lez/logs/*-check-final-check-2.log` at head 24,748; `lez/logs/*-check-roles-check.log` at 01:28Z).
- The freeze authority's nonce is 4.

## Not done

- **A refused LEZ action in a block (exit code 242 from the zone).**
  - A private action is refused inside the user's own proof, so it can never reach a block. Run-022's user still holds ETH in its private account /0, so its burns can only be refused that way.
  - The CLI has no option to send what it refused before sending.
  - The smallest public action the gate refuses needs a public holding of at least one denomination (0.001 ETH) for a burn, or a public-kind deposit for a claim. The run left neither. The recipient's only public 0.001 ETH was burned in B2 (`e2e/runs/testnet041-bridge-1`), and both deposits on the vault are private-kind.
  - Making one needs a transfer from private to public, or a new deposit. Neither is among the sends this lane may make.
  - The bridge program's `Gate::admit` was run natively on the zone's gates instead (242 under each freeze, ok after each lift).
- **A watcher's pause on LEZ.** The bridge configuration has no watchers, so only the freeze authority can freeze there. At 01:28Z the zone held one freeze authority, `f366f1dc…` (that is `HP97…`), no watcher, and no pending handover (`lez/logs/*-check-roles-check.log`, `roles_now`).
- **Separate LEZ freezes of mints only and of burns only.** One `Freeze` set both flags, and each action was refused under it. The program reads the two flags separately (`Gate::admit`: `mints_until` for a mint, `burns_until` for a burn).

## The sequencer replaced head blocks twice

The LEZ blocks of this run are Pending: Bedrock has not finalised them yet. Twice during the run, the testnet's sequencer replaced its newest blocks. Each time, the same transaction (same hash and signatures) was applied again in a new block, with the same gas and fee.

| transaction | first seen | now (re-read from the blocks at 01:17Z, `reads/where-lez/`) | when the follower noticed (`lez/rewinds.tsv`) |
|---|---|---|---|
| L2, the configuration's lift `4b949d54…` | block 24,744 `7b953ec4…` (01:04:46Z) | block 24,745 #1, `419a4e9b…` (stamped 01:05:41Z) | 01:05:48Z: blocks above 24,743 replaced |
| L3, the ETH freeze `fcb318c7…` | block 24,746 #0, `34c831f5…` (01:06:44Z) | block 24,746 #1, `1cf0445a…` (stamped 01:11:35Z) | 01:15:37Z: blocks above 24,745 replaced |
| L4, the ETH lift `bd52c226…` | block 24,747 #0, `772d9ff5…` (01:07:44Z) | block 24,746 #3, `1cf0445a…` | (as above) |

**What the second replacement showed:**

- The verifier run at 01:11:48Z read the old blocks 24,746 and 24,747. Its `l1-inscription` check found that the Logos Blockchain had inscribed a different block 24,746 (L1 height 183,081). That was the new one, which the RPC served by 01:13Z, when the leak scan read it (`checks/leakscan-freezes-0111Z.txt`).
- Its `finality` check crashed reading block 24,747, which had gone for a while (`checks/verify-freezes-0111Z.txt`).
- In reads at 01:14:59Z, 01:15:50Z and 01:33:24Z, the sequencer's `getTransaction` returned no block for L4 (`reads/recheck-lez-011459Z.jsonl`, `-011550Z.jsonl`, `-013324Z.jsonl`). Meanwhile block 24,746 held L4 at #3, applied (`reads/where-lez/where.jsonl`; again at 01:33:38Z), and the follower counted the freeze authority's nonce at 4. A tool that looks L4 up by hash will not find it; one that reads the blocks will.
- The verifier, run again on this record, finds every transaction at its recorded block. Every block of the run is inscribed byte for byte on the Logos Blockchain (below).

**Each state file:**

- `state/tx/*/00.result.json` names the block a transaction is in now.
- `00.result.first-seen.json` beside it keeps what `ferrata-day1 send` first saw.
- The gates were open after both replacements: `lez/logs/*-check-final-check-2.log`, at head 24,748.

## Side effects that stay

- **The vault's keyless retirement clock moved by 76,032 s (21 h 7 min 12 s).**
  - `retireOpensAt()` counts from the later of the last checkpoint progress (`keylessFrom`, 1797738384 = 2026-12-20 03:46:24Z, the return leg's `finalize`) and the end of the last checkpoint freeze or pause. No freeze time counts (`FerrataVault.sol:1013-1026`).
  - `setCheckpointsFrozen(false)` keeps the lift's time in `checkpointsFrozenUntil`: 1797814416, P3's block, 2026-12-21 00:53:36Z.
  - So `retireOpensAt` went from 1800371844 (2027-01-19 15:17:24Z) to 1800447876 (2027-01-20 12:24:36Z).
  - This is the design: no freeze or pause time counts toward the keyless retirement, which opens 30 days after the first moment a checkpoint could be finalised. The freeze authority may retire the vault at any time.
- **The LEZ gates' clocks moved from 0 to the record's time**, 1797803988000 ms. A `Freeze` advances the gate's clock to the record it names, as a `Tick` does.
- **The rate buckets** (`level`, `last_ms`) are unchanged (`cli/*-status-*.log`).

## Costs

- **Sepolia:** 12 transactions, all status 1.
  - 851,469 gas, at about 200,000 wei a gas.
  - 0.000000170313 ETH in all (`reads/recheck-sepolia.jsonl`).
  - The freeze authority used nonces 0 to 10; watcher 1 used nonce 0.
- **LEZ:** 4 transactions, all applied, tip 0.
  - Fees: 1,676,616 + 1,676,272 + 2,087,024 + 2,086,928 = 7,526,840 LEZ units.
  - Each declared a maximum fee of 100,000,000 (`FERRATA_DAY1_MAX_FEE_CAP`). At the base fees of the time (8 per execution gas, 8 per storage gas), each reserved its gas limit, 3,000,000 × 8, plus its bytes × 8: 24,013,416 for L1. The chain charged the gas used and refunded the rest (`transactions.tsv`, column `refund`).
  - payer-022 held 519,590,960 at nonce 15 before L1 (read at 00:42:18Z, `reads/payer-022-before.txt`) and 512,064,120 at nonce 19 after L4 (read at 01:35:40Z, `reads/payer-022-after.json`). The difference is exactly the four fees, so payer-022 sent nothing else in between.
  - The freeze authority used nonces 0 to 3.

## Every transaction

`transactions.tsv` has the full table: chain, step, what, transaction, block, status, fee, block hash, Bedrock status, tip, refund. The rows are:

| chain | step | what | transaction | block | fee |
|---|---|---|---|---|---|
| Sepolia | D1 | `setDepositsFrozen(true)` | `0xf499616df749e1074ca0a4f03df8c19968ab345115544979e28fc4962d92dabf` | 12,379,694 | 0.000000025867 ETH (129,322 gas) |
| Sepolia | D3 | `setDepositsFrozen(false)` | `0x419da2f5912e97f3b0cb274ff445a45a1bb821adbd9c908f56576665d9850027` | 12,379,695 | 0.000000005013 ETH (25,064 gas) |
| Sepolia | R1 | `setReleasesFrozen(true)` | `0xdb0cb424cf88ff94ac39f95fedd7d2e7cbf90ab9780ba44f8bcc041b68fb3176` | 12,379,697 | 0.000000025856 ETH (129,267 gas) |
| Sepolia | R3 | `setReleasesFrozen(false)` | `0x1057aee719a44ec973fcf3f8f2eba91389fbde0805b9217c86e9d0d320d726c2` | 12,379,698 | 0.000000005005 ETH (25,020 gas) |
| Sepolia | K1 | `setCheckpointsFrozen(true)` | `0xe256e722e8f52634265e0162c5a7c37756fa79947b514ef9a73ef2948c776e46` | 12,379,701 | 0.000000025887 ETH (129,423 gas) |
| Sepolia | K3 | `setCheckpointsFrozen(false)` | `0xd278457fdc7bce068c1921f3b799edd27482976aa044fcc13e7b6ab9f03a813b` | 12,379,702 | 0.000000006288 ETH (31,435 gas) |
| Sepolia | TD1 | `setTokenDepositsFrozen(ETH, true)` | `0x96ac984c2280905d60627923204998009f0141ed94ed1b7fbb1cda95f8d1fd6d` | 12,379,704 | 0.000000026450 ETH (132,236 gas) |
| Sepolia | TD3 | `setTokenDepositsFrozen(ETH, false)` | `0xbff772e4b05b51a6bc25148a5f546d3822cc0c30f446ccd4414049b2ec432948` | 12,379,705 | 0.000000005480 ETH (27,395 gas) |
| Sepolia | TR1 | `setTokenReleasesFrozen(ETH, true)` | `0xd0a81f6535a06ad32cb35a4deb9fb326cf3d92412cdd88fdf455f448bb88fa33` | 12,379,706 | 0.000000026437 ETH (132,170 gas) |
| Sepolia | TR3 | `setTokenReleasesFrozen(ETH, false)` | `0xd443abcd5c5c81253654d4f1e94b798d9ce2dd5a2f8a488dd23b86dbe9d26edc` | 12,379,707 | 0.000000005469 ETH (27,342 gas) |
| Sepolia | P1 | `pauseCheckpoints()` (watcher 1) | `0x17918bded14afff6e2722dbed24dfa9d89f0f5a2b86a2dc4d4ad8396e6c905f5` | 12,379,709 | 0.000000006273 ETH (31,360 gas) |
| Sepolia | P3 | `setCheckpointsFrozen(false)` | `0x21b7b05cf012aa907b046c12a5681ceda4db6939c4cc09fec21ac9cf8ca4b634` | 12,379,710 | 0.000000006288 ETH (31,435 gas) |
| LEZ | L1 | Freeze: mints and burns of the configuration | `dfd71017644ee66fa93db3e44343fbc29160c92feaedf510d5c3cf1f5050f60a` | 24,739 #0 | 1,676,616 (exec gas 207,900, storage gas 1,677) |
| LEZ | L2 | its lift | `4b949d545d4f9c5d2bbe5a320fb35b816edfc9bd2f9d1dccd934d98760b7837c` | 24,745 #1 | 1,676,272 (207,890; 1,644) |
| LEZ | L3 | Freeze: mints and burns of ETH | `fcb318c7addf1d68526b3a742d85708728db8f32d421805dbf16dddf20886bcd` | 24,746 #1 | 2,087,024 (259,084; 1,794) |
| LEZ | L4 | its lift | `bd52c22651b309d173ae23079e2dc57fac6a94096dcc62b324d900fd25038f1e` | 24,746 #3 | 2,086,928 (259,072; 1,794) |

## Checks

Run on 2026-12-21 by `tools/check.sh`: `scripts/verify-testnet041.py` on this record with `e2e/runs/testnet041-bridge-1` (`--expect-delta 39660`, the reproducible program binaries, r0vm 3.1.0), then `scripts/leakscan-testnet041.py`. Full outputs are in `checks/`.

```
verify-testnet041 2026-12-21T01:36:46Z: records e2e/runs/testnet041-freezes-1, e2e/runs/testnet041-bridge-1
PASS    network  1.6 s
PASS    bridge-program  4.1 s
PASS    recorded-txs  1.0 s
PASS    vault  15.9 s
PASS    deposits  28.6 s
PASS    bridge-lez  0.0 s
PENDING seals  0.0 s
PENDING releases  0.0 s
PENDING finality  3.6 s
PASS    l1-inscription  4.3 s
10 checks: 7 PASS, 0 FAIL, 3 PENDING, 0 SKIP
requests by host: ethereum-sepolia-rpc.publicnode.com 79, rpc.sepolia.ethpandaops.io 38, testnet.blockchain.logos.co 9, testnet.lez.logos.co 22
exit=0 2026-12-21T01:37:45Z
```

- **`finality` is PENDING.** It counts 8 transactions: the four LEZ transactions, each once from its state files and once as named by the record. Their blocks were Pending (not yet final on Bedrock) when read, so a later run will settle it.
- **`seals` and `releases` are PENDING.** These two records hold no checkpoint or release: those are in `e2e/runs/testnet041-return-1`.
- **`l1-inscription` passes.** LEZ blocks 24,739, 24,745 and 24,746 are inscribed byte for byte in channel `04…04`, at L1 heights 183,058, 183,073 and 183,081.
- **The first run, at 01:11:48Z, was during the second replacement.** It gave 6 PASS, 2 FAIL and 2 PENDING (`checks/verify-freezes-0111Z.txt`):
  - `finality`: `TypeError: object of type 'NoneType' has no len()`, on a block the RPC no longer served.
  - `l1-inscription`: the inscribed block 24,746 was not the one the RPC then served.

```
# leak scan of e2e/runs/testnet041-freezes-1, e2e/runs/testnet041-bridge-1
LEZ: blocks 24689–24767 read and linked; 5 transactions of the run's 2 accounts and programs (or named by the record) kept, from 4 blocks
Sepolia: 29 transactions named by the record read; 42 logs of the vault 0x1f4ee38caec1e59427137ee36d47540cb8be7112, from eth_getLogs over their blocks
sides: 2 deposits, 0 claims, 4 burns, 2 releases; 7 shared public constants allowed
16 pairs compared; 0 links
keys of $W/keys/rfp022: 10 keys, none in 239 public files (ferrata-day1 secrets-check)
keys of $W/keys/rfp022-roles: 2 keys, none in 239 public files (ferrata-day1 secrets-check)
the record's files: 4 values under secret-like names, searched in 239 public files
verdict: CLEAN (0 findings; not run: nothing)
exit=0 2026-12-21T01:38:19Z
```

The leak scan calls every public transaction of a signer to the bridge program a "claim/burn" in its notes. The four here are the `Freeze` transactions above.

`scrub.txt` holds two checks:

- `ferrata-day1 secrets-check`: no key of `$W/keys/rfp022` (10 keys) or `$W/keys/rfp022-roles` (2 keys) is in any file of this record.
- `scripts/scrub_records.py`: no file names this machine.

The Sepolia keystores and their password files were passed to `cast` by path only, never read. So they were not scanned by content.

## Re-check, with no explorer

```sh
python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-freezes-1 e2e/runs/testnet041-bridge-1 --expect-delta 39660
# the vault's freeze words now (0 = never frozen; a time in the past = not frozen)
for f in depositsFrozenUntil releasesFrozenUntil checkpointsFrozenUntil retireOpensAt; do
  cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 "$f()(uint256)" --rpc-url https://ethereum-sepolia-rpc.publicnode.com; done
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'tokenDepositsFrozenUntil(address)(uint256)' 0x0000000000000000000000000000000000000000 --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'tokenReleasesFrozenUntil(address)(uint256)' 0x0000000000000000000000000000000000000000 --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast receipt <transaction hash> --rpc-url https://ethereum-sepolia-rpc.publicnode.com
# a LEZ block, decoded, with each hash recomputed (the ETH freeze and its lift: block 24746)
python3 -I scripts/lez-read.py --lez https://testnet.lez.logos.co block 24746
```

`ferrata status` prints the bridge's freezes of the configuration and of each token (`cli/*-status-*.log`).

## Files

- **`transactions.tsv`:** the 16 transactions, with the bridge record's columns and `chain` first. **`actions.tsv`:** every refused or passing action on both chains: 34 eth_calls, 20 CLI runs, 6 `Gate::admit` reads.
- **`sepolia/`:**
  - `probes.tsv`: each eth_call, its sender, block and result.
  - `calls/`: each call's calldata and the RPC's answer, with the revert data.
  - `tx/`: the hash of each send.
  - `sends.tsv`: each send's block, gas and status.
  - `state.jsonl`: the vault's freeze words before, after each step, and at the end.
  - `sepolia.log`: the driver's log.
- **`state/tx/bridge-freeze-*/`:**
  - `00.tx`: the signed LEZ transaction, as sent.
  - `00.json`: its label, signers and nonces, gas limit and maximum fee.
  - `00.result.json`: its block and receipt now, and the first sighting where it moved.
  - `stage.json`: the gate before, the gate expected after, and the record used.
- **`lez/logs/`:** `tools/lez.sh` `check`, `sign`, `send` and `status`, as run. The check logs hold `admit_now`. **`lez/rewinds.tsv`:** the follower's record of the two replacements.
- **`cli/`:** each `ferrata` CLI run (status, burn and claim dry runs), as run, with the RPC errors met.
  - The CLI scans the zone from its start on every run. It asks for 1,024-block ranges and halves a range that the RPC refuses as over its 10 MiB cap.
  - The 429 answers came from Sepolia RPCs; the `clientIp` in them is the provider's internal address.
  - Redacted: a burn's dry run prints the note it would make public, `r` and `COut`, of the wallet's next burn (counter 1). That burn was never sent. Here, those values would tie it in advance to this wallet and its recipient if it is ever sent, so they are written `<redacted: the next burn's, not sent>`.
- **`reads/`:**
  - the return leg's four transactions, whose calldata was replayed (`return-*.tx.json`);
  - the record at slot 11,839,200 and its block's header and proofs (`record-11839200/`);
  - the receipts re-read (`recheck-*.jsonl`);
  - payer-022's balance and nonce before L1 and after L4 (`payer-022-before.txt`, `payer-022-after.json`);
  - where the LEZ transactions are now (`where-lez/`).
- **`checks/`:** the verifier's and the leak scan's outputs.
- **`tools/`:** this lane's scripts (this machine's folders written `$W`, `$V`, `$FW`), and `ferrata-day1.sha256`: the sha256 of the build that signed L2 to L4 (01:03Z), and of the committed source's build (01:27Z).
  - L1 was signed at 00:57Z by the build of 00:54Z, from the same stage code.
  - The 01:03Z build added only the check-only report `admit_now`, and the 01:27Z build only `roles_now`.
- **`scrub.txt`:** the key check and the scrub.
