# Ferrata's daemons in one headless Logos Core, LEZ through `lez_core`, Ethereum through `eth_rpc_module` (RFP-022 U.3)

Three acceptance runs on this machine, 23 December 2026, with nothing sent to any public network:

- [`accept-13/`](accept-13/): `ferrata_relayer_module` and `ferrata_monitor_module` (steps A to E), by
  [`run.sh`](run.sh);
- [`accept-14/`](accept-14/): the same steps after the merge of the public branch, with modules built from this tree
  and `run.sh` as committed;
- [`attestor-2/`](attestor-2/): `ferrata_attestor_module` (steps F to K), by [`attestor.sh`](attestor.sh).

Each run starts one headless Logos Core (`logosctl daemon`, the CLI at `modules/scripts/check.sh`'s pin) beside a LEZ
v0.4.1 zone of our own ([`zone.sh`](zone.sh): a Logos Blockchain node and the zone's sequencer `seq0`, from the v0.4.1
bundle, on loopback ports 19640 to 19648). Inside Logos Core, `lez_core` (0.8.1, unmodified) runs the operator's LEZ
node: a follower of the zone's channel (`setup_sequencer`, `start_sequencer`: the zone's node, its channel id, a gossip
peer of `seq0`). Our modules reach LEZ only through `lez_core`'s methods; the relayer and the monitor reach Ethereum
only through `eth_rpc_module` (reads) and Logos's send stack (`tx_sender_module`, `keystore_module`,
`signer_manager_module`: sends). The Logos Blockchain node is read over its HTTP API where a module needs it: no Logos
module serves a channel's inscriptions and their finality for a node it does not run itself (ADR 0075).

The records write this machine's folders as `$W` (its working folder), `$V` (where LEZ v0.4.1's builds are) and
`$LEZCORE` (`lez_core`'s build), and a path inside the repository from its root (`scripts/scrub_records.py`).

Stand-ins, as in CI's round trip (`scripts/ci/sequencer-roundtrip-hook.sh`, whose fork, programs, vault and deposit
steps `run.sh` runs unchanged but for anvil's port and request rate):

- Ethereum is an anvil fork of Sepolia. The light client's committee is the stand-in instance (the hook's), the
  checkpoint and release proofs are executed in r0vm's executor (`RISC0_DEV_MODE`) and accepted by the vault tests'
  mock verifier; the monitor's fixture vault (`vault/script/MonitorFixture.s.sol`) accepts every proof, with a
  committee floor of 1 of 1 (the local channel accredits one key).
- [`chainproxy.py`](chainproxy.py) stands between `eth_rpc_module` and anvil. anvil's fork mode writes a zero state
  root into the blocks it mines and answers `eth_getProof` from a trie of the accounts it has loaded so far, so the
  capture (`lez/crown/capture-anvil.py`) rebuilds the captured block's header with the root of the proof it took. The
  proxy answers, for that block only, `eth_getBlockByHash`/`eth_getBlockByNumber` with the rebuilt header and
  `eth_getProof` with the captured proof; everything else goes to anvil unchanged (`run/eth/chainproxy.jsonl`: 7
  answers of its own in run 13, 1,271 forwarded).

## Run 13: the relayer and the monitor (A to E)

`bash run.sh OUT WORK` with the environment its header names (here through `$W/out/u3/bin/accept.sh 13`), from
01:49:51Z to 02:02:20Z (the zone up at 01:51:44Z). Modules: `lez_core` 0.8.1 (`669efff5…`), Logos's
`eth_rpc_module`, `beacon_api_module`, `verified_proxy_module` and send stack (`$W/out/trips/r6/stack`), and our two
modules built from commit `dea0a4bc` (`ferrata_relayer_module` `01a8f24e…`, `ferrata_monitor_module` `7ed1c551…`);
every hash in [`accept-13/versions.txt`](accept-13/versions.txt). Every step is a line of
[`accept-13/run/steps.tsv`](accept-13/run/steps.tsv); all 26 passed.

| step | s | result |
|---|---:|---|
| fork | 2 | Sepolia block 12,393,269 (anvil, port 19643) |
| zone: programs and the stand-in instance | 105 | attestation and bridge programs deployed through LEZ's loader |
| vault, deposit | 67 | vault `0x67aC4473…6516` (rule B); 0.001 ETH deposited (1 leaf) |
| Logos Core | 53 | `lez_core`, `eth_rpc_module`, the send stack and our two modules loaded |
| `lez_core`'s follower | 23 | Online, its tip 54 equal to `seq0`'s |
| operator: Init and Register | 73 | 2 of 2 applied (the root import left to the relayer module) |
| the relayer's LEZ account | 48 | public account `a2a69da2…c41f` of a fresh seed, funded, opened in `lez_core`'s wallet |
| Ethereum in Logos Core | 9 | both daemons' keys in `keystore_module` through the modules' `custody` |
| **A** root import | 13 | the relayer module's ImportRoot (tx `a87f049c…4a6f`, `send_generic_public_transaction` paid by its own account, then `poll_transaction_status`): leaf count 1, root `0x748ef2a8…b6ca` under the record of the fork's block 12,393,278 |
| the user's claim | 62 | by the `ferrata` tool reading the zone over the sequencer's RPC: applied on that root; a second claim refused (250 `ALREADY_CLAIMED`) |
| burn | 13 | 0.001 ETH burnt to a fresh address |
| **B** checkpoint-needed | 0 | `{"burns":1,"event":"checkpoint-needed"}`: the burn read from the follower's blocks through `lez_core` |
| checkpoint journal | 11 | ci_zone's rule (B) guest (image `0x839ee9f3…`) in the executor: 36 applied zone transactions in 30 blocks, 1 burn, journal equal to the native one |
| **B** submit and finalise | 15 | `submitCandidate` (tx `0x46e8d394…`) and `finalizeAttested` (tx `0xdbc44b35…`, new state `0x7528aafb…`), each sent by `tx_sender_module` |
| **B** release | 7 | release guest `0xf279af41…` (journal equal to the native one), Ethereum tx `0x48d4650f…`: 1,000,000,000,000,000 wei released, the fresh address holds 997,000,000,000,000 |
| **C** fixture vault, monitor module | 5 | vault `0x196E0e0E…DF2a`; `--node lez_core:t0=94:…,keys=http://127.0.0.1:19640,…`, `ethVia` `eth_rpc_module`, `sendVia` `tx_sender_module` |
| **C** wrong candidate | 20 | tip 97 with hash `0x1f001d33…` against the zone's final `0x9085915b…`: cancelled at once (`tipConflict`, tx `0x21947e78…`) |
| **C** right candidate | 18 | tip 97 with the zone's hash: `candidate-passed`, finalised once the fork's clock passed Δ (3,600 s) |
| **D** stop | 14 | the relayer: 34 rounds, nothing in flight; the monitor: 8 polls, nothing in flight |
| **D** start again | 48 | both start from their state; in 45 s neither repeats an import, a submission, a finalisation, a release, a cancel or a transaction; the relayer's `lez_core` scan record was at block 106 at the stop and 116 at the end, its last round reading 2 blocks (`rescanned` null: no read from the start) |
| **E** calls and sockets | 4 | below |

**E.** What the daemons asked of Logos Core, from their final stop lines (`run/core/final-*-stop.json`):

| module.method | relayer | monitor |
|---|---:|---:|
| `lez_core.getBlocks` | 89 | 30 |
| `lez_core.getLastFinalizedBlockId` | 49 | 16 |
| `lez_core.getBlockById` | | 31 |
| `lez_core.getStatus`, `get_sequencer_addr` | 2, 2 | |
| `lez_core.get_account_public` | 8 | |
| `lez_core.send_generic_public_transaction`, `poll_transaction_status` | 1, 1 | |
| `eth_rpc_module.raw_rpc` | 1,184 | 75 |
| `tx_sender_module.send`, `send_status`, `history` | 4, 4, 1 | 1, 1, 1 |
| `keystore_module.import_private_key`; `signer_manager_module.accounts`, `unlock` | 1; 1, 1 | 1; 1, 1 |

[`sockets.py`](sockets.py) sampled every module host process's sockets every 0.2 s (1,502 samples each;
[`accept-13/run/core-sockets-summary.json`](accept-13/run/core-sockets-summary.json)):
`ferrata_relayer_module` and `ferrata_monitor_module` held no TCP or UDP socket; `lez_core` held 127.0.0.1:19640
(the zone's Logos Blockchain node) and 127.0.0.1:19641 (`seq0`, where its wallet sends); `eth_rpc_module` held
127.0.0.1:19644 (the stand-in endpoint). The sampler sees sockets that are open when it looks: the monitor reads the
channel's key sets from the Logos Blockchain node's HTTP API in its own process (`lezVia.keySets` in its `started`
line), short requests it did not catch. That read is the Logos Blockchain side, not LEZ's or Ethereum's.

Finality settings in this run: the relayer's `--confirmations 1` (Ethereum) and `--lez-final-tier pending` (the LEZ
blocks it keeps; `safe` and `finalized` are the others); the monitor's view counts a LEZ block final when `lez_core`
reports it `Finalized`.

## Run 14: A to E again, after the merge

Run 13's modules were built from `dea0a4bc` and its `run.sh` called each daemon's `custody` twice. The merge of the
public branch (`b454f689`) brought `be29181a`, whose `custody` waits for the keystore's enrolment itself, and
`db955dcd`'s founding-committee rule for `monitor`; `run.sh` now calls `custody` once (`e0c67394`). Run 14 is the
same run with both modules built from `aeec2713` (`ferrata_relayer_module` `19af9eb9…`, `ferrata_monitor_module`
`8e8c27b9…`) and the committed `run.sh` (its sha256 `3bf563a0…` in [`accept-14/versions.txt`](accept-14/versions.txt),
the tree `a9166ba1` with no modified tracked file), from 03:03:17Z to 03:13:38Z. All 26 steps of
[`accept-14/run/steps.tsv`](accept-14/run/steps.tsv) passed:

- one `custody` call per daemon: `signer_manager_module.unlock` 1 each;
- **A:** the root import (leaf count 1, root `0x748ef2a8…b6ca` under the record of the fork's block 12,393,594, LEZ tx
  `9ff31f93…c7e5`), a 19 s step;
- **B:** `checkpoint-needed` with 1 burn; the checkpoint (36 zone transactions in 30 blocks, journal equal to the
  native one) submitted and finalised (`finalizeAttested` tx `0xede2e09f…`); the release (tx `0xbc189a9c…`,
  1,000,000,000,000,000 wei; the fresh address holds 997,000,000,000,000 wei);
- **C:** tip 94 with hash `0x5d260e32…` against the zone's `0xea6b2545…` cancelled at once (`tipConflict`, tx
  `0x41306b00…`); tip 95 with the zone's hash passed and was finalised;
- **D:** the relayer stopped after 37 rounds and the monitor after 8 polls, nothing in flight; started again, neither
  repeated any work; the relayer's scan record at the stop was at block 103, and its last round kept blocks to 111
  reading 2 blocks, `rescanned` null;
- **E:** the relayer asked `lez_core` 155 times (`getBlocks` 89, `getLastFinalizedBlockId` 52, `get_account_public` 8,
  `getStatus` 2, `get_sequencer_addr` 2, `send_generic_public_transaction` 1, `poll_transaction_status` 1),
  `eth_rpc_module.raw_rpc` 1,264 times and `tx_sender_module.send` 4 times; the monitor asked `lez_core` 75 times
  (`getBlockById` 31, `getBlocks` 28, `getLastFinalizedBlockId` 16), `raw_rpc` 75 times and `send` once. In 1,286
  samples of each module host ([`accept-14/run/core-sockets-summary.json`](accept-14/run/core-sockets-summary.json)) the
  relayer's and the monitor's held no TCP or UDP socket, `lez_core`'s held 127.0.0.1:19640 and :19641,
  `eth_rpc_module`'s :19644.

After the run, a `grep -F -f` of the keystore's password file over `accept-14/` and `attestor-2/` found nothing (the
run's own check covers the key files, the seed and the LEZ wallet's password).

## Runs 1 to 12 of `run.sh`

Kept outside the repository (`$W/out/u3/failed-accept-N/`); each failure was fixed in these scripts or the modules:
2 (the zone's head rewound when `seq0` posted the channel's configuration: `zone.sh` waits for it), 3 and 5
(`lez_core`'s wallet: `seqnet-fund --balances` makes it; `logosctl` passes an `@FILE` argument raw and turns
numeric-looking ones into numbers), 4 (aborted: the sampler would have matched another user's module host;
`--path-prefix`), 6 (no inscription after the first epoch: LEZ issue 1109; `priority_fee_percent 900`, as
`deploy/testnet/install.sh` sets), 7 (an unlock before `keystore_module` had enrolled the key; `custody` again), 8
(start and stop blocked the module's Qt main thread, which its own module calls need; trailing system transactions
with a null receipt: fixed in `dea0a4bc`), 9 and 10 (anvil's zero state roots: `chainproxy.py`), 11 (`logosctl
daemon` wrote its token late on this loaded machine: `run.sh` waits for it), 12 (anvil's proof at the captured block
no longer led to the recorded root: the bridge program refused the import with 110 `ProofNodeMismatch`;
`chainproxy.py` now serves the captured proof).

Run 13 wrote a fixed password for the run's own keystore entries (anvil's published account 1 and a random watcher
key, on the fork only) from `run.sh`; `run.sh` makes a random one since (16 bytes of `/dev/urandom`, in KEYS).

## Attestor run 2: the attestor (F to K)

`bash attestor.sh OUT WORK` with the environment its header names (here through `$W/out/u3/bin/accept-attestor.sh
2`), from 02:28:46Z to 02:30:23Z. Modules: `lez_core` 0.8.1 (`669efff5…`) and `ferrata_attestor_module` built from
commit `bce582eb` by [`build-attestor-v041.sh`](build-attestor-v041.sh) (`87f9fdc4…`); the rule (B) checkpoint guest
`checkpoint_b.bin` (`2f388bde…`, image `0x839ee9f3…`, not rebuilt) in r0vm 3.1.0's executor; every hash in
[`attestor-2/run/versions.txt`](attestor-2/run/versions.txt). The working tree held the documentation of this run and
`sockets.py`'s `--children` (the 5 modified tracked files that file names). Every step is a line of
[`attestor-2/run/steps.tsv`](attestor-2/run/steps.tsv); all 8 passed.

| step | s | result |
|---|---:|---|
| Logos Core | 13 | `lez_core` and `ferrata_attestor_module` loaded; the module's `version`: `ferrata_attestor` 0.1.0 from commit `bce582eb`, LEZ layout v0.4.0 |
| `lez_core`'s follower | 10 | Online, its tip 10 equal to `seq0`'s |
| **F** certify | 3 | the module's `base` over the node's final blocks, its Bedrock genesis id the fork digest the node serves (`GET /chain/fork`: `adcd39fb…`): LEZ configuration `bf95c2aa…`; `keygen` made an attestation key `5bf08e42…` (in KEYS), `certify` certified it under `seq0`'s channel key `8a4c2672…`, the one key the channel accredits |
| **G** attest | 26 | the module's loop (`lez` `lez_core`, the node over HTTP): 3 rounds, 3 attested (tips 8, 10, 12), 0 unchanged, 0 refused, 0 errors; module calls `lez_core.getLastFinalizedBlockId` 3, `lez_core.getBlockById` 5 |
| **H** collect | 1 | 1 of 1 over blocks 2..=12 (tip 12): input 9,998 bytes (sha256 `d335613f…`), the rule run natively (journal sha256 `3fb3573c…`); the older tip 10's attestation alone refused (`NotADescendant { tip_id: 10 }`: an attested tip must be the input's tip or after it) |
| **I** rule (B) guest | 1 | `ferrata-e2e exec`: `journal_equals_native` true, 2,797,878 user cycles in 3 segments |
| **J** stop | 1 | `stop` replied in 212 ms (`running` true, `stopping` true); the loop ended after 3 rounds; 3 round records, each `"lezVia":"lez_core"`, `"bedrockVia":"http"` |
| **K** connections | 0 | below |

Each round read the final tier's blocks from the channel's inscriptions on the Logos Blockchain node, as before, and
asked `lez_core` for the tier's tip and, from the second round on, for the tip it had signed before (the last round's
saved answers: `lez_core-getBlockById-12.json`, `-10.json`, `lez_core-getLastFinalizedBlockId.json`, in
[`attestor-2/run/attestor/round-answers/`](attestor-2/run/attestor/round-answers/)). Of `getBlockById`'s answer it
takes the block's id, hash and `bedrock_status`; it signs only if the id is the one asked, the status is `Finalized`
and the hash equals the inscribed block's hash by LEZ v0.4.1's rule (`HashableBlockData::compute_hash`, computed by
`checkpoint-core` as the rule (B) guest computes it; ADR 0075 says what it commits to). The hash `lez_core` reports is
the one LEZ's own code gave the block: the producing sequencer made it and the follower recomputed it before applying
the block. So each signed tip also checked `checkpoint-core`'s hash against LEZ's on that block.

**K.** `sockets.py --children` sampled the module host processes and their children (137 samples;
[`attestor-2/run/core/sockets-summary.json`](attestor-2/run/core/sockets-summary.json)): `ferrata_attestor_module`'s
host held no TCP or UDP socket, and of its children the sampler saw `curl` (the Logos Blockchain node's API, requests
of a few milliseconds) but never with a socket open; `lez_core` held 127.0.0.1:19640 only (its follower reads the
channel from the zone's node). The rounds' saved answers are the other half of the check: all 3 rounds kept
`lez_core`'s answers and none kept a LEZ JSON-RPC answer (`lez/getBlock-<id>.json`, the other path's).

Finality: the attestor signs a tip only when the node's final tier (its LIB) holds it and `lez_core` reports it
`Finalized`; that is rule (B)'s own finality, which its signature states, so the module has no depth setting of its
own.

The committee is the smallest one: the zone runs one sequencer, so its channel accredits one key and t of n is 1 of 1
(`threshold(1)` = 1). The collector, the rule and the guest are the ones of the four-sequencer runs (rows 63 to 68,
100), where 3 of 4 were collected and 2 of 4 refused.

### Attestor run 1

Kept outside the repository (`$W/out/u3/failed-attestor-1/`), with the module from `d241edbd`: F and G passed (3
rounds, tips 64, 134 and 135, `lezVia` `lez_core`); in H the rule refused the collected input with `WrongForkDigest`.
The base input's Bedrock genesis id was the hash of the node's deployment settings, which the `d480efc6` nodes stamp
into their mantle transactions; the v0.4.1 bundle's node (Logos Blockchain 0.4.0) stamps the fork digest it serves at
`GET /chain/fork`. Since `bce582eb` the module's `base` takes `fork_digest` or `genesis_file`, and `attestor.sh` reads
the digest from the node; it also starts the module's Bedrock reads 2,000 slots before the node's slot once the zone
is up (`slot_from`: 3,122,984 in run 2), where run 1 read from slot 0 (G: 6 minutes there, 26 seconds in run 2).
