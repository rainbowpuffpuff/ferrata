# bc041-10: the mini-app's round trip clicked in one headless Logos Basecamp, up to the release (RFP-022 U.1, U.2)

**Result: failed at the release.** Sixteen steps passed in one Basecamp, from the deposit to the checkpoint. The release was
refused by `ferrata_bridge_module` itself, because of a RISC Zero version mismatch in its build. Three resumes on the kept
zone and fork did not get past the release. The recovery in a second Basecamp was not run. The next run is
[`bc041-11`](../bc041-11/README.md).

- **When:** 23 December 2026, 03:04:40Z to 04:52:52Z. Basecamp 1 opened at 03:09:44Z.
- **Where:** a Linux PC of ours (20 CPUs, Intel Core Ultra 7 265KF, 126 GiB), niced, 5 threads for proofs.
- **Tree:** `50032c7e`, with the records-step change committed as `35059aed`. The resumes ran the driver of `21d729d6`.
- **Chains:**
  - anvil forking Sepolia block 12,393,614.
  - LEZ v0.4.1 (`34782113`, unmodified): its standalone sequencer, one block every 3 s.
  - The vault `0x67aC…6516` (rule B), with RISC Zero's Groth16 verifier 3.1.0 deployed and kept: real proofs only.
- **Basecamp:** `logos-basecamp` b642a9a (dev build), test mode, with the Module Inspector.
  - The ten packages are listed in [`run/basecamp/modules-root.txt`](run/basecamp/modules-root.txt).
  - The two that were rebuilt before the resumes are listed in
    [`run/basecamp/modules-root-swapped.txt`](run/basecamp/modules-root-swapped.txt).
  - We used `evm_keystore_cli`, not `evm_keystore_ui`.
- **Proofs:** real, with `RISC0_DEV_MODE` unset.
  - The modules prove through r0vm 3.1.0 on the CPU (`BC041_R0VM`).
  - The checkpoint is proven by the operator's prover on the GPU.

## What passed (Basecamp 1, `run/basecamp/`)

Every user step is a click in the mini-app, and every Ethereum send was approved by a click in `evm_signer_ui`. The text of
each approval is in `run/basecamp/signer/`, with pictures `s01` to `s05`.

| Step | Result |
|---|---|
| Modules | All ten packages loaded in the one Basecamp (Module Inspector, Apps Inspector). |
| Deposit | 0.001 ETH to a private account, approved in `evm_signer_ui` (s01). Transaction `0x213d46…ab5f9f` in block 12,393,623, position #0. The vault holds 1,002,000,000,000,000 wei more. The user paid 1,036,482,119,995,911 wei with gas. |
| Positions before the import | The deposit was found from the seed as leaf 0. |
| Import and fee funding | These are the operator's steps, not the user's: `ImportRoot` and the fee for the private account (`seqnet-fund`, 480 s on the CPU). |
| Private claim | Held by its random delay until the view's clock passed it. Job 2 settled after 766,602 ms (proof: 686,045 ms) in LEZ block 521, private. |
| Private burn | To a fresh address, with the view's random release delay of 25,200,000 ms. Job 3 settled after 554,068 ms (proof: 541,363 ms) in LEZ block 733, private. |
| Checkpoint input | 36 transactions in 30 blocks, one burn, root `0x01b46673…61ccb`. |
| Vault admin | The freeze authority froze ETH deposits and lifted the freeze, each approved in `evm_signer_ui` (s02, s03). On anvil, deposits were frozen until 1,800,588,738, then not frozen. |
| LEZ `SetCap` | From the admin view, approved at the LEZ admin role's wallet: mint cap 12,000,000,000 LEZ units, refill 10,000,000 per second. Transaction `a1526620…3ef123` in block 771. |
| LEZ `Freeze` and its lift | Through the module. `Freeze` settled in block 776, freezing mints until 1,797,998,292,000 ms, as asked. Its lift settled in block 782 and set the gate back to 0. |
| LEZ `Pause` | Refused by the module before sending: the configuration's `watcher` is not one key (`[]`). `Roles::new` gives the zone no watcher, and a role change waits 14 days. |
| LEZ `Tick` | Settled in block 787. It needs no role key, so the chain service's LEZ wallet sent it. |
| Checkpoint | The real proof took 53.6 s on the GPU. The relayer module then sent `submitCandidate` (gas used 384,218) and `finalizeAttested` (225,509), each approved in `evm_signer_ui` (s04, s05). The vault's final state is the checkpoint's. |

## What failed

1. **The release (03:47:19Z).** The view showed this text:
   "Not released: the release proof failed (nothing was handed over): r0vm: receipt was produced for a version of the
   verifier with parameters digest f57f355f…; expected d6f799c1…"
   - The receipt was correct: it is r0vm 3.1.0's, with RISC Zero's recursion circuit 4.1.0, which the vault's verifier
     3.1.0 also uses.
   - The module's build had let cargo take the circuits at 4.2.0. The details are in
     [`run/basecamp/release-refused.txt`](run/basecamp/release-refused.txt).
   - The relayer module as staged (from `f4ec1aac`, risc0 3.0.5) would have refused the receipt too.
   - Both packages were rebuilt with the circuits pinned to 4.1.0 (`40ea0189`, `3d0deb2e`, `208dde36`) and swapped into
     the kept run's modules root at 04:42:31Z.
   - The driver's wait did not stop on "Not released": it retried until its limit. That is fixed in `40ea0189`.
2. **Resume 1 (04:42:48Z), at the session step.** "lez_core did not close its wallet". To stop the stuck test, its node
   process had been killed, which left the first Basecamp running with all its module hosts. The new Basecamp met the old
   `lez_core` there, which still had the wallet open. The old Basecamp was stopped, and nothing else changed.
   - Lesson: a stuck test is stopped by stopping its Basecamp, not its node process.
3. **Resume 2 (04:47Z), at the release.** The view's first read of the burns was cut at Basecamp's 20 s limit while
   `lez_core` synced about 1,400 blocks. The driver now reads them again until the module answers (`21d729d6`).
4. **Resume 3 (04:50Z), at the release.** The check "the release is held by its random delay" failed. The view keeps that
   delay only in memory (`releaseHeldUntil`, drawn at the burn), so a Basecamp opened after the burn holds nothing. The
   driver now records this case, as it already did for the claim (`3a03bbb0`). That was the last of the 3 tries, so the hook
   ended the run.

Not run here: the release and its send, the positions after the round trip, the revocation, the records step and the
recovery in a second Basecamp.

## Records

- `run/basecamp/events.jsonl`: every click, module call, chain read and check of Basecamp 1. `resume-1/` to `resume-3/`
  hold the resumes, each with its `RESUMED.txt`.
- `run/basecamp/shots/`: one picture per state, `b01` to `b34`, and `s01` to `s05` for each approval in `evm_signer_ui`.
- `run/basecamp/chain-checks.jsonl`: both chains read directly after each step.
- `run/basecamp/relayer-events.jsonl`: the relayer module's lines. `run/basecamp/lez-admin-tries.json`: the LEZ admin
  messages and their outcomes.
- `run/steps.tsv`, `sequencer-roundtrip.log`, `run/checkpoint/`, `run/lez/`, `run/eth/`: the hook's steps, the zone, and
  both chains' transactions.

No machine path, key or password is in the records: the hook searched them for each secret file's content.
