# bc041-11: the mini-app's round trip clicked in one headless Logos Basecamp, the release sent by `ferrata_relayer_module`, then the recovery in a second, empty Basecamp (RFP-022 U.1, U.2)

**Result: passed, but not in one go.** The run ended with exit 0, but the round trip needed three resumes on the kept
zone and fork:

- **The first attempt** passed every step from the deposit to the checkpoint. At the release, `ferrata_relayer_module`
  could not verify its own Groth16 wrap, so nothing reached the signer. The cause was the relayer package's
  risc0-groth16 version.
- **Resume 2,** with the relayer package rebuilt, sent the release. It was approved in `evm_signer_ui`.
- **Resume 3** did the steps after the release.
- **The second, empty Basecamp** then recovered everything from the seed.

The run in one go is [`bc041-12`](../bc041-12/README.md). The run before this one,
[`bc041-10`](../bc041-10/README.md), failed at the release.

- **When:** 23 December 2026, 06:16:01Z to 07:38:31Z. Basecamp 1 opened at 06:17:33Z, and the recovery's Basecamp at
  07:38:00Z.
- **Where:** a Linux PC of ours (20 CPUs, Intel Core Ultra 7 265KF, 126 GiB), niced, 5 threads for proofs.
- **Tree:** `ffc19de7`. The resumes ran later drivers: resume 1 ran `a063d608` (the same driver), resume 2 ran
  `dda85b03`, and resume 3 ran `53e57d22`.
- **Chains:**
  - anvil forking Sepolia block 12,394,474.
  - LEZ v0.4.1 (`34782113`, unmodified): its standalone sequencer, one block every 3 s.
  - The vault `0x67aC…6516` (rule B), with RISC Zero's Groth16 verifier 3.1.0 deployed and kept: real proofs only.
- **Basecamp:** `logos-basecamp` b642a9a (dev build), test mode, with the Module Inspector.
  - The ten packages are listed in [`run/basecamp/modules-root.txt`](run/basecamp/modules-root.txt):
    `ferrata_bridge_module` from `ea854d28` (`u12-module-5`) and `ferrata_relayer_module` from `208dde36`
    (`u12-relayer-1`).
  - Before resume 1 the relayer package was swapped for `u12-relayer-2` (from `a063d608`). See
    [`run/basecamp/modules-root-swapped.txt`](run/basecamp/modules-root-swapped.txt); no other package changed.
  - We used `evm_keystore_cli`, not `evm_keystore_ui`.
- **Proofs:** real, with `RISC0_DEV_MODE` unset.
  - The modules prove with r0vm 3.1.0 on the CPU (`BC041_R0VM`).
  - The release receipt was proven by `ferrata_bridge_module` and wrapped to Groth16 by `ferrata_relayer_module`
    (its `wrap.sh`, the prover image `risc0-groth16-prover@sha256:e8c2068f…`).
  - The checkpoint is proven by the operator's prover on the GPU.

## What passed

Each Ethereum send was approved by a click in `evm_signer_ui`, eight in all. The pictures are named `s01` to `s07`,
because resume 3 restarted the count and took `s06` again:

- the deposit;
- the vault's freeze and its lift;
- the relayer's `submitCandidate` and `finalizeAttested`;
- the relayer's release;
- the relayer's fee withdrawal (`claimOwed`);
- the revocation.

The claim and the burn are LEZ transactions; no Ethereum send was involved. There are 95 pictures.

| Step | Result |
|---|---|
| Modules | All ten packages loaded in the one Basecamp (Module Inspector, Apps Inspector), in 30.2 s. |
| Deposit | 0.001 ETH to a private account, approved in `evm_signer_ui` (s01). Transaction `0x881293…7f5100` in block 12,394,483, position #0; the Deposit log names the user's account. |
| Positions before the import | The deposit was found from the seed as the vault's leaf 0. |
| Import and fee funding | These are the operator's steps, not the user's: `ImportRoot` and the fee for the private account. They took 324,706 ms. |
| Private claim | Held by its random delay until the view's clock passed it. Job 2 settled after 582,796 ms (proof: 569,189 ms) in LEZ block 353: private, not reverted. |
| Private burn | To a fresh address, with the view's random release delay of 36,000,000 ms (10 h). Job 3 settled after 519,267 ms (proof: 506,763 ms) in LEZ block 529. |
| Checkpoint input | 36 transactions in 30 blocks, one burn, root `0x6ccd10cc…5c9cc`. |
| Vault admin | The freeze authority `0x15d3…6A65` froze ETH deposits and lifted the freeze, each approved in `evm_signer_ui` (s02, s03): transactions `0xb93939…782158` and `0x8e58f0…c0fd85`. anvil read both states. |
| LEZ `SetCap` | From the admin view, approved at the LEZ admin role's wallet: mint cap 12,000,000,000 LEZ units, refill 10,000,000 per second. Transaction `9164103d…24f853` in block 575. |
| LEZ `Freeze` and its lift | Through the module, as the freeze authority. `Freeze` settled in block 580, freezing mints until 1,798,009,315,000 ms, as asked. The lift settled in block 586, and mints read "frozen until 0" after it. |
| LEZ `Pause` | Refused by the module before sending: the configuration's `watcher` is not one key (`[]`). This zone has no watcher, and naming one is a role change that waits 14 days. |
| LEZ `Tick` | Settled in block 592. |
| Checkpoint | The real proof took 335.8 s on the GPU (the machine's load average was 60 to 71), identity_p254 1.2 s, and the Groth16 wrap 29.9 s. The relayer module then sent `submitCandidate` and `finalizeAttested`, each approved in `evm_signer_ui` (s04, s05). The vault's final state is the checkpoint's, `0xd43960f0…2149`. |
| Release, first attempt | The view held the release by its random delay; the driver waited it out on the view's clock, without overriding it. The button read "Release through your relayer" and the review was for "Release". `ferrata_bridge_module` proved the release and handed it to `ferrata_relayer_module` as job `release-869aefb4fa974fc4.json`. The relayer's check of its own Groth16 wrap then failed 12 times; see "Why it was resumed". |
| Release, resume 2 | The relayer, now `u12-relayer-2`, reused the seal it had wrapped in the first attempt, verified it, and asked `evm_signer_ui`. The signer showed "Ferrata relayer: release, call 0x9e660a08 [asked by ferrata_relayer_module]": a transaction from `0x7099…79C8` to the vault, nonce 36,674, gas limit 628,012. It was approved at 07:21:35Z (s06). |
| Release on the vault | Transaction `0xfff4af8e…b3c4` in block 12,394,491: status 1, 464,142 gas, from the relayer `0x7099…79C8`. One Release log: nullifier `0x869aefb4…044f`, to the fresh address `0x3410…8917`, amount 1,000,000,000,000,000 wei, relay fee 2,000,000,000,000 wei. The fresh address holds 997,000,000,000,000 wei. The vault also credited the relayer 1,000,000,000,000 wei as owed (one OwedCredited log). |
| Replay | The same input from the same sender (`eth_call` on anvil) reverts with `NullifierAlreadyUsed()` (`0xcad2ae02`). In resume 3 the relayer also refused the module's second hand-over of the job: "NOut 0x869aefb4… is already released". |
| Positions, registry and privacy (resume 3) | "Found 1 deposits of this wallet (0 not claimed) among 1 in the vault, and 1 burns (0 not released)." The registry read: LEZ mint cap at 12,000,000,000 of 12,000,000,000 LEZ units (0.0 % used), burn cap at 29,997,000,000 of 30,000,000,000; ETH registered, deposits open, 0.000002 ETH escrowed; vault: 1 deposit, 1 checkpoint. |
| Relayer's fee withdrawal (resume 3) | "Ferrata relayer: claimOwed, call 0x0bbf5ea1 [asked by ferrata_relayer_module]", approved in `evm_signer_ui` (s06 of resume 3). The relayer's line `fees-collected`: 1,000,000,000,000 wei, transaction `0x3e2c0454…3c31`, 35,664 gas. |
| Revocation (resume 3) | The admin view offers `revoke_from` among 19 vault actions. The freeze authority's `revokeFrom` was approved in `evm_signer_ui` (s07): transaction `0xc9badd…e72055` in block 12,394,493. anvil shows CheckpointsRevoked from checkpoint 0, and `finalState` is back at the state the checkpoint was built on (`0xb4f0e4f1…836f`). The paid release stays paid: there is still one Release log. |
| Recovery, Basecamp 2 (empty) | 5 of 5 steps in 22 s. No job was carried over (a new process). The wallet was opened from the seed, which the chain service holds. The deposit was found from the seed and claimed, and the burn was found and released: "nothing left to claim or release". anvil shows one Deposit and one Release on the vault. The LEZ mint cap the admin set was read back, and the registry was read again. |

## Why it was resumed

1. **The relayer's Groth16 check (first attempt).**
   - The package `u12-relayer-1` was built on risc0-zkvm 3.1.0, and cargo took risc0-groth16 3.0.7 for it.
   - Groth16 verifying keys differ between risc0-groth16 versions (the first 16 hex digits of IC0.x: 3.0.6
     `4f46216497ab78ee`, 3.0.7 `8550783fe0ae449a`). The prover image `wrap.sh` runs, the checkpoint tool and
     `cli/lockfiles/Cargo.lock.v0.4.1` go with 3.0.6.
   - So the relayer refused its own wrapped seal 12 times, between 564 s and 1,334 s after the hand-over: "the wrapped
     receipt does not verify: verification indicates proof is invalid". The lines are in
     `run/basecamp/relayer-events.jsonl`.
   - The driver waits up to 3 h for a send in the signer. Its Basecamp was stopped at 07:14:50Z and its node process at
     07:17:11Z; the hook then kept the run.
   - Fix: `a063d608` pins risc0-groth16 3.0.6 and risc0-build 3.0.7 in `e2e/lezcore041/build-relayer-module.sh`, and
     checks every risc0 crate against the v0.4.1 lock. The rebuilt package is `u12-relayer-2` (lgx `2b4ffb94…`).
2. **Resume 1 (07:17:41Z, from "the release").** It failed at once on the check "the release is held by its random
   delay".
   - A Basecamp opened after the burn holds no delay for it: `Main.qml` keeps `releaseHeldUntil` only in memory.
   - The driver's reader gives an unset entry as `null`, but the handling for this case (`3a03bbb0`) compared it with
     `undefined`. The same mistake ended `bc041-10`'s resume 3.
   - `dda85b03` let a resumed view through. `53e57d22` then fixed the comparison.
3. **Resume 2 (07:20:35Z, from "the release").** The release was sent, but the view's step never ended.
   - The view held no delay; its log line wrongly says it "took the burn's hold again as until null ms" (fixed in
     `53e57d22`).
   - The view's release was proven again and handed over under the same job name at 07:22:08Z.
   - Before that, the restarted relayer had taken the job left from the first attempt. It verified that job's seal and
     asked the signer; the driver approved it (s06), and the relayer sent it and moved the job to `done/`.
   - The relayer then asked the signer to approve its fee withdrawal (`claimOwed`). The driver did not expect that
     request (see `resume-2/signer-queue-before-stop.txt`). While a send of the relayer waits, its inbox waits too, so
     the module's second hand-over got no answer and the view never showed "Released:".
   - Resume 2 was stopped at 07:35:39Z. The release, the fresh address's balance and the replay were then read by hand
     on the kept fork: [`run/basecamp/release-checked-by-hand.txt`](run/basecamp/release-checked-by-hand.txt).
   - `53e57d22` approves the relayer's `claimOwed` as its own send right after the release, and again before the
     revocation if one is waiting.
4. **Resume 3 (07:36:29Z, from "positions, registry and privacy after the round trip").** It passed. Basecamp 2 then
   ran.

Not in the records:

- **The relayer's lines of resume 2.** The resumed driver asked the new relayer process for its lines from the count the
  first process had reached.
- **The hook's list of Ethereum transactions** (`e2e/seqnet/ethtxs.py`). The fork's upstream, a public Sepolia
  endpoint, refused its archive reads with HTTP 403. The checks above read the vault on anvil directly.

## What still runs outside a Logos module

The chain service (`seqnet-chain`) is a stand-in. It holds the session's seed, from which the recovery opened the
wallet, and the LEZ role wallet, which signed `SetCap`, `Freeze` and its lift. It also sent `Tick`. Its calls are
counted by method in `out/u12/raw/chain-calls-bc041-11.txt`. TUSD's LEZ state was not compared beside ETH's.

## Records

- `run/basecamp/events.jsonl`: every click, module call, chain read and check of Basecamp 1. `resume-1/` to `resume-3/`
  hold the resumes, each with its `RESUMED.txt`. `recover/` holds Basecamp 2.
- `run/basecamp/shots/` and each resume's `shots/`: one picture per state, and `s01` to `s07` for the approvals in
  `evm_signer_ui`. The signer's sections for each approval are in each `signer/` folder.
- `run/basecamp/chain-checks.jsonl` and each resume's: both chains read directly after each step.
- `run/basecamp/relayer-events.jsonl` and `resume-3/relayer-events.jsonl`: the relayer module's lines.
  `run/basecamp/lez-admin-tries.json`: the LEZ admin messages and their outcomes.
- `resume-3/summary.json`, `approvals.json`, `tx-sender-live-sends.json`, `view-calls.json`: the driver's summary.
- `run/steps.tsv`, `sequencer-roundtrip.log`, `run/checkpoint/`, `run/lez/`, `run/eth/`: the hook's steps, the zone, and
  both chains' transactions.

No machine path, key or password is in the records. The hook searched them for each secret file's content, and
`scripts/scrub_records.py` replaced the paths.
