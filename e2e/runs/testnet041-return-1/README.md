# testnet041-return-1: the return leg under rule (A) on LEZ's public testnet (v0.4.1) and Sepolia: a candidate checkpoint, the wait, a beacon, the Echo, the finalisation, two releases

Written by `driver/readme.py` at 2026-12-20T03:49:38Z from the files of this directory. Agent returnrun (wave 4). **Public networks:** Sepolia, sent to from the relayer key `0x727d18759b2F120e228275D00a9690450E896cfD` only (`FERRATA_SEPOLIA_SEND=yes`); LEZ's public testnet, sent to once: the Echo, from payer-022 (`FERRATA_TESTNET_SEND=yes`). The coordinator authorized both sends. Nothing went to mainnet. **One unattended driver** (`driver/driver.sh run/public.conf`, tmux `t041-returnrun-driver`) runs every step. **This record is a snapshot while it runs: the steps done are those in the table below (19 of 20); the driver's last step rewrites this record when the leg ends.** It keeps a step file and a log per step, and restarts from its last finished step. Every vault transaction was first made as an eth_call that had to be accepted. Every expected refusal was checked the same way (`probes.tsv`). Anything else would have stopped it.

| | |
|---|---|
| LEZ endpoint | https://testnet.lez.logos.co (LEZ v0.4.1), channel `04`×32; inscriptions read from our own node (127.0.0.1:8080, read only) |
| Sepolia | chain id 11155111, through https://ethereum-sepolia-rpc.publicnode.com |
| vault | `0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112` (FerrataVaultV040, mode A, delta 39,660 s, turnSeconds 900 s, nMin 4, tMin 3), run022's (`e2e/runs/testnet041-bridge-1/`) |
| guests | checkpoint_lez040 `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`, release `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`; RISC Zero r0vm 3.1.0; Groth16 by RISC Zero's pinned prover image (podman) |
| key set | the channel's creation configuration: `09f5c8bf…`, `491422db…`, `6704e6c2…`, `84691d3d…` (n = 4, t = 3), configTipHash `0x6f10f3ffc213e2d8f161142752e0bcabbe380b76b3904ee333f59c3cdf5f235d` |
| T0, T | T0 = LEZ 21865 (the vault's genesis, run022's); T = 22448, the block of the last burn (B2), inscribed by `6704e6c2` at slot 6,089,881 (19 Dec 02:08:01Z) |
| the burns | B1 (private, LEZ 22443, to `0x2E7C6Bdd9D5F77DDdbA0Ed1263D6c39687B5D301`, the user's wallet) and B2 (public, LEZ 22448, to `0xF85F6B96b760c214d09977D0d88DCBd1d8df2e75`, the recipient's wallet), 0.001 ETH each (run022's handoff) |
| the checkpoint | parentState `0x3fea0750830dc1631de05d25421fe96a53744feef075542ef6fe4f28d4d193d0` (the genesis) → newState `0x1455d4a5abde1384ea4d402d7a4a261be47753f5811e9b9419eb4fd9dfcdd5d7`; burnRoot `0x5694b8cf100f5bc045bf07479fb92a232ad473808a394dc75c41fa02d5cd2183` over 2 burns |
| prover named in the proofs | the relayer `0x727d18759b2F120e228275D00a9690450E896cfD` (journal word 17: the checkpoint-fee recipient) |

## Trust

- **The committee is the zone's 4 founding channel keys, with threshold t = 3.** A tip T counts only once 3 keys of the set, other than T's producer, have inscribed LEZ blocks after it (after Y, the Echo's block, for the finalisation). With 4 keys, t(4) = max(1, min(⌈2·4/3⌉, 4 − 1)) = 3, so every key but the producer must sign. **That is below the proposal's six keys for production.** It is a testnet with four founding operators.
- **It uses the channel's creation configuration, not the live one.** The live configuration has 5 keys (t = 4). Its fifth key, `431e4ff1…`, inscribed nothing in this run's scan, from LEZ 21826 on. Under the live set, rule (A) would refuse every tip. That was the owner's decision before the vault was deployed (run022, `out/run022/NEEDS-OWNER.md` §1). The vault's genesis state binds this set (corrected on 22 December 2026: this line first named its lezConfigId). The builder refuses any span that contains a configuration change, and the driver watched for one during the wait (`reads/watch.log`).
- **No key of ours can release anything.** A release needs a seal of the release guest over a burn root of a finalised checkpoint. A checkpoint is finalised only by two proofs over the zone's blocks under those channel keys: the candidate, then the finalisation, which echoes a beacon recorded at least W after the candidate. The vault's image ids, verifier, lezConfigId and genesis are immutable. The relayer key only pays gas, and is named as the checkpoint-fee recipient. The watchers and the freeze authority can cancel or pause, which delays a release; they cannot make one. None of the four channel keys is ours.

## Steps

| step | what | result | finished (UTC) |
|---|---|---|---|
| preflight | the vault's mode, delta, genesis and finalState; the relayer's balance; our node | ok | 2026-12-19T14:29:18Z |
| support | T's support: the first block after T of each key other than T's producer (`driver/support.py`) | ok | 2026-12-19T14:29:18Z |
| cand-build | LEZ blocks T0..LAST (paced getBlockRange), our node's blocks of their slots, the guest's input, run natively | ok | 2026-12-19T14:29:18Z |
| cand-prove | the candidate's proof (STARK, p254, Groth16 wrap) on this PC | ok | 2026-12-19T14:29:18Z |
| cand-check | the vault's verdicts on the proof, as eth_calls | ok | 2026-12-19T14:29:19Z |
| submit | `submitCandidate(c, prover, seal)` from the relayer; W read back | ok | 2026-12-19T14:29:26Z |
| release-prep | both releases planned and proven against the candidate's burn root (`FERRATA_RELEASE_ROOT`); refused while it waits | ok | 2026-12-19T14:32:49Z |
| wait-w | the wait W, with the watchers' checks every 30 min | ok | 2026-12-20T02:00:40Z |
| beacon | `recordBeacon()`: a nonce nobody knew before its block | ok | 2026-12-20T02:00:50Z |
| echo | `Echo{nonce}` on LEZ from payer-022 (`ferrata-day1 sign --stage bridge-echo`, `send`, `status`) | ok | 2026-12-20T02:03:47Z |
| support-y | the support after Y (the Echo's block) | ok | 2026-12-20T02:45:49Z |
| final-build | LEZ blocks T0..LAST2, the finalisation's input with the beacon's nonce, run natively | ok | 2026-12-20T02:48:25Z |
| final-prove | the finalisation's proof | ok | 2026-12-20T03:46:11Z |
| final-check | the vault's verdicts on it, as eth_calls | ok | 2026-12-20T03:46:12Z |
| finalize | `finalize(beacon, c, seal)` from the relayer | ok | 2026-12-20T03:46:25Z |
| release-wait | the release delay (120 s), with a release inside it refused | ok | 2026-12-20T03:48:37Z |
| release-b1 | B1's release through the relayer | ok | 2026-12-20T03:49:25Z |
| release-b2 | B2's release through the relayer | ok | 2026-12-20T03:49:38Z |
| replay | both releases again, refused | ok | 2026-12-20T03:49:38Z |

The candidate's input was built at 13:33Z and proven from 13:34:11Z to 14:28:54Z (tmux `t041-returnrun-prove`), before the driver started at 14:29:16Z; the driver adopted both (the input's sha256 `d0feceb7…`, rebuilt the same on the fork).

## Every transaction

| network | what | transaction | block | block time (UTC) | gas | status |
|---|---|---|---|---|---|---|
| Sepolia | submit-candidate | `0x29d0c607189cc3b11d6af49ad8270e9294dcc034661346445efb00f42bb82253` | 12,370,068 | 2026-12-19T14:29:24Z | 1,181,217 | 1 (success) |
| Sepolia | record-beacon | `0x018a1a9bf0a8b1f8b9a526f67140d912a8f3ded0c35905d136e44faf8d739170` | 12,373,304 | 2026-12-20T02:00:48Z | 262,068 | 1 (success) |
| Sepolia | finalize | `0xcaf9cc285284c71acfdae603e07aa5511f504480c3254057bea4a74bb5bd60c2` | 12,373,794 | 2026-12-20T03:46:24Z | 1,098,174 | 1 (success) |
| Sepolia | release-b1 | `0x4cd96857475eae8dfc10fd27c0861f8b089d08f19597b555868696e37a724b16` | 12,373,807 | 2026-12-20T03:49:24Z | 923,302 | 1 (success) |
| Sepolia | release-b2 | `0xd2dc41db0ddc812f4018bfbcd0b95453b4fe4054accf34fc60563962f44dc4cc` | 12,373,808 | 2026-12-20T03:49:36Z | 707,450 | 1 (success) |
| LEZ | the Echo (payer-022, nonce 0xcbdbc6386fc39247…) | `a32dbc84e037838e0a843c0c9fbed2668df3b3f1f6374831b147c5fd7ada2c41` | 23615 (reported in 23614 at 02:03:46Z; see the note below) | settled 2026-12-20T02:03:46Z | exec 10,693, storage 473 | applied |

Re-read any of them without an explorer: `cast receipt <hash> --rpc-url https://ethereum-sepolia-rpc.publicnode.com`; the LEZ one with `getTransactionReceipt` (below).

The recipients' balances around their releases (`balances.tsv`, wei):

- b1: `0x2e7c6bdd9d5f77dddba0ed1263d6c39687b5d301` 0 → 997,000,000,000,000 (+997,000,000,000,000)
- b2: `0xf85f6b96b760c214d09977d0d88dcbd1d8df2e75` 0 → 997,000,000,000,000 (+997,000,000,000,000)

**The Echo moved one block.** At 02:03:46Z the sequencer reported the Echo in block 23614. About a minute later it replaced its head: run021's follower logged the rewind at 02:04:54Z (it was at 23614, the chains shared 23612; `e2e/runs/testnet041-1/README.md`, Head rewinds). The canonical chain holds the Echo in block 23615. The finalisation's build found it there (accepted natively, newState unchanged), and the driver stopped because that differed from the block it had saved, as written. The coordinator set Y = 23615 and restarted the driver from final-build at 02:48:03Z; nothing was sent twice (`steps/driver.log`).

## Proofs: sizes, cycles, times (this PC, 14 threads, nice 5)

| proof | LEZ blocks in the input (after T0), bytes | input | user cycles | segments | STARK | p254 | Groth16 wrap | seal |
|---|---|---|---|---|---|---|---|---|
| candidate | 619 blocks (21866–22484), 6,779,664 B | 6,784,849 B | 22,863,359 | 35 | 53 min 41 s | 42 s | 19 s | 260 B |
| finalisation | 1,782 blocks (21866–23647), 9,630,249 B | 9,640,086 B | 34,452,174 | 50 | 57 min 13 s | 22 s | 9 s | 260 B |
| release b1 | | 1,340 B | 77,736 | 1 | 24 s | 39 s | 18 s | 260 B |
| release b2 | | 1,340 B | 77,736 | 1 | 25 s | 39 s | 17 s | 260 B |

Measured during the wait to plan the finalisation (executed, not proven): T0..22985 (1,121 LEZ blocks read, T0's included, 8,183,447 B) is 27,994,756 user cycles in 42 segments. The blocks after 22484 cost about 3.7 cycles a byte, not the 36 that `cost.py` measured on spans of public transactions.

Each proof covers every LEZ byte from T0. The vault keeps no state between checkpoints but the newState, so each checkpoint proves the whole span from the genesis it names.

## Refusals checked on the public deployment

Each line is an eth_call to the public vault (or its verifier) with the expected error, or the guest in the executor on the real span. `probes.tsv` lists them in order; `steps/probes-raw.log` has the raw answers.

| what | expected | got | verdict |
|---|---|---|---|
| candidate: its burn root replaced, the real seal | VerificationFailed | VerificationFailed | PASS |
| candidate: another prover named, the real seal | VerificationFailed | VerificationFailed | PASS |
| candidate: an Echo nonce in a candidate | EchoNonceNotZero | EchoNonceNotZero | PASS |
| candidate: the real call | accepted | accepted | PASS |
| submit-candidate (eth_call first) | accepted | accepted | PASS |
| candidate: the same candidate again | CandidateAlreadySubmitted | CandidateAlreadySubmitted | PASS |
| release b1 while the candidate waits (its burn root not final) | BurnRootNotAccepted | BurnRootNotAccepted | PASS |
| release b2 while the candidate waits (its burn root not final) | BurnRootNotAccepted | BurnRootNotAccepted | PASS |
| record-beacon (eth_call first) | accepted | accepted | PASS |
| finalize: the candidate's own beacon (recorded at S, before S + W) | BeaconTooEarly | BeaconTooEarly | PASS |
| finalize: its burn root replaced, the real seal | CandidateMismatch | CandidateMismatch | PASS |
| finalize: the real call | accepted | accepted | PASS |
| finalize (eth_call first) | accepted | accepted | PASS |
| release b1 inside its release delay (120 s after finalize) | ReleaseDelayNotElapsed | ReleaseDelayNotElapsed | PASS |
| release-b1 (eth_call first) | accepted | accepted | PASS |
| release-b2 (eth_call first) | accepted | accepted | PASS |
| release b1 again (replay) | NullifierAlreadyUsed | NullifierAlreadyUsed | PASS |
| release b2 again (replay) | NullifierAlreadyUsed | NullifierAlreadyUsed | PASS |
| support from 2 of the 4 keys (T's producer and 1), the real span T0..LAST, in the zkVM executor (`negative/short-1.*`) | the guest refuses | panic: checkpoint refused: Core(InsufficientSupport { have: 1, need: 3 }) | PASS |
| support from 3 of the 4 keys (T's producer and 2), the real span T0..LAST, in the zkVM executor (`negative/short-2.*`) | the guest refuses | panic: checkpoint refused: Core(InsufficientSupport { have: 2, need: 3 }) | PASS |

More refusals, run by hand on the public vault while the driver waited (`driver/probes-public.sh STAGE`, eth_calls only, nothing sent; `negative/public-probes/STAGE.tsv` and `.log`). The watcher's cancel is a dry run: it shows the watchers could cancel.

| stage | what | expected | got | verdict |
|---|---|---|---|---|
| candidate | cancel by an account that is not a watcher | NotWatcher | NotWatcher | PASS |
| candidate | cancel by watcher 1 (dry run: the watchers can) | accepted | accepted | PASS |
| candidate | candidate claiming t = 2 (signed by 2 of the keys) | KeySetBelowFloor | KeySetBelowFloor | PASS |
| candidate | candidate with a forged burn root | VerificationFailed | VerificationFailed | PASS |
| candidate | candidate with another tip hash | VerificationFailed | VerificationFailed | PASS |
| candidate | candidate with another new state | VerificationFailed | VerificationFailed | PASS |
| candidate | candidate naming another prover | CandidateAlreadySubmitted or VerificationFailed | CandidateAlreadySubmitted | PASS |
| candidate | candidate on another parent state | ParentNotFinal | ParentNotFinal | PASS |
| candidate | the same candidate again | CandidateAlreadySubmitted | CandidateAlreadySubmitted | PASS |
| candidate | finalize with the beacon of the submission | BeaconTooEarly | BeaconTooEarly | PASS |
| candidate | release against the candidate's burn root (not final) | BurnRootNotAccepted | BurnRootNotAccepted | PASS |

## Rehearsed first

- **On my anvil fork of Sepolia, with the real vault** (`rehearsals/fork1/`): the same driver with the relayer impersonated and FAST=1 (anvil's clock moved over the wait). It rebuilt the candidate's input from the public zone, byte for byte the one proven (sha256 `d0feceb7…`). It ran cand-check and submitCandidate (status 1, 474,857 gas on anvil), the pending-root refusals, the wait with the watchers' checks, and recordBeacon. It stopped before the Echo, which may only go to the public zone. The public driver started at 14:29:16Z, 14 s after the fork's submitCandidate, and sent its own at 14:29:24Z. The fork rehearsed recordBeacon at 14:33:02Z, and the stand-in run below rehearsed every step end to end by 14:52:26Z; the public driver's later steps can run only after W ends, at 02:00Z on 20 Dec. One step ran on the public run before any rehearsal of it: release-prep (proofs and eth_calls only, nothing sent), at 14:29:26–14:32:49Z; the fork then reused its files (14:33:02Z), and the stand-in run rehearsed it at 14:43:59Z. The Echo's send could not be rehearsed (it may only go to the public zone); its signing was tested on the public zone at 14:04Z (sign only; the signed bytes were deleted, never sent).
- **End to end on the stand-in zone** (`rehearsals/standin1/`): `ferrata_rule_a standin` builds blocks from a real public block, inscribed by 4 test keys (t = 3), with crown-synthetic burns. It ran against a stand-in FerrataVaultV040 (mode A, delta 39,660 s) on a second anvil fork, with real proofs: candidate, submit, the wait (FAST), beacon, Echo, finalisation, finalize, both releases, and the replays.
  - fork: 2 transactions, all status 1: submit-candidate 474,857 gas 0x1, record-beacon 77,828 gas 0x1; 9 probes PASS, 0 not.
  - stand-in: 5 transactions, all status 1: submit-candidate 474,821 gas 0x1, record-beacon 77,828 gas 0x1, finalize 471,062 gas 0x1, release-b1 452,121 gas 0x1, release-b2 412,897 gas 0x1; 18 probes PASS, 0 not.

## Beside Sallyport

- **Trust of the return leg.** Here, a zero-knowledge checkpoint over the zone's own blocks under its channel keys, two proofs and a wait; no key of ours can release. Sallyport's public run releases against a 2-of-2 ECDSA root, custodial, both keys on one machine (as read from their evidence file by run022: `e2e/runs/testnet041-bridge-1/README.md`, its last timing row; not re-checked here).
- **Failed transactions on the public networks:** none in this run (`transactions.tsv`: every status 1).

## Re-check, with no explorer

```sh
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'finalState()(bytes32)' --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'candidates(bytes32)(bytes32,bytes32,uint64,uint32,uint48,uint32,uint64,address)' 0x1455d4a5abde1384ea4d402d7a4a261be47753f5811e9b9419eb4fd9dfcdd5d7 --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast call 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 'burnRootStatus(bytes32)(bool,uint256)' 0x5694b8cf100f5bc045bf07479fb92a232ad473808a394dc75c41fa02d5cd2183 --rpc-url https://ethereum-sepolia-rpc.publicnode.com
cast receipt <transaction hash> --rpc-url https://ethereum-sepolia-rpc.publicnode.com
curl -s -H 'Content-Type: application/json' https://testnet.lez.logos.co \
  -d '{"jsonrpc":"2.0","id":1,"method":"getTransactionReceipt","params":["<the Echo's hash, hex, no 0x>"]}'
```

## Files

- `steps/`: the driver's log (`driver.log`), each step's log, the values it kept (`vars.sh`: public values only), `steps-done.tsv`.
- `proofs/cand`, `proofs/final`: the guest's meta (journal, Y, support, burn root), the prove steps and their times, the executor's output (cycles), the journal and the seal; the inputs as sha256 and size only. `proofs/release`: each release's plan and call (the CLI's JSON), its request, journal and seal; never its input, which holds the burn's note.
- `reads/`: the channel scan, the watch log, the Echo's stage (hash, nonce; no key) and status.
- `negative/`, `rehearsals/`, `driver/` (this machine's folders written `$W`, `$V`, `$FW`), `tools.sha256`, `scrub.txt`.
