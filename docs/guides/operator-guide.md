# Operating Ferrata: the updater, the importer, the checkpoint prover and relayer, watchers

**Operator guide (RFP-021 U.3, S.5, S.7, R.9, R.10, P.6, VS.5; RFP-022 U.3, R.6, R.9, R.13, P.6). Revised for
delivery on 21 November 2026, against the tree at this commit; it replaces the first draft of 11 November; §3.4's deferral
strategy and its measured effect on a sequencer added on 21 November 2026.** For anyone who keeps Ferrata live: advancing an attestation instance,
importing the vault's deposit roots, proving and finalising LEZ checkpoints for the vault, relaying
users' transactions, and watching for wrong candidates. It says what each role needs, what it costs
(cycles, gas on Foundry's rules and on Sepolia, proof times on CPU and GPU), how concurrent operators
interact, how to detect a stall, what fails and how to recover, and how a configuration is retired.
Every statement cites its source; paths are relative to the repository root.

**No party is obliged to operate.** Liveness rests on interested parties choosing to spend the gas:
protocols whose users need fresh records, ecosystem operators, and the author in the post-delivery
year. Every role below is permissionless except the watchers', and none can make the programs or the
vault accept something false while the proofs they rest on are sound ([`docs/trust.md`](../trust.md) §5; [`docs/design/attestation.md`](../design/attestation.md) §9, §11.5;
[`docs/design/bridge.md`](../design/bridge.md) §14).

**Your role is liveness only (VS.5).** The programs accept an update on its signatures alone and a release on its
proof alone, whoever sends them; nothing an operator sends can make them accept a false record, a false root or a
false release, while LEZ's check of private-transaction proofs and the vault's verifier are sound
([`docs/trust.md`](../trust.md) §5), and if an operator stops, anyone else continues. The exceptions on the return leg: under rule (B) each sequencer's attestor, with the LEZ and Logos Blockchain nodes it reads (its operator's own), is one of the `t` the rule counts (§5.4); under rule (A) the watchers also hold a safety role outside the rule's conditions ([`docs/trust.md`](../trust.md) §0, §2.4, §4.2).

**Status.** Four daemons are built as prototypes, each as a binary and as a Logos module run under `logosctl
daemon` with the binary's own code: the **updater** `ferrata-updater` ([`lez/updater/`](../../lez/updater/README.md),
§3.6; `ferrata_updater_module`), the **relayer** `ferrata-relayer` (§4, §6: root imports, rule (B) checkpoints,
releases, wrapping, fee collection, the gas drop's checks; `ferrata_relayer_module`), the watchers' **`monitor`** (§7,
[`monitor/`](../../monitor/README.md); `ferrata_monitor_module`) and rule (B)'s **attestor** (§5.4,
`ferrata_attestor_module`). They log structured lines, stop cleanly on SIGTERM and take their endpoints and depths
from configuration ([`modules/README.md`](../../modules/README.md)). None has run on a LEZ network Logos runs (none
exists for v0.4); each has run on zones we ran, on anvil and on forks of Sepolia, as §0 lists, and the updater, as a
Logos module, on a LEZ v0.4.0-rc3 network we run that is reachable publicly
([`modules/results/live-testnet-2026-11-23/`](../../modules/results/live-testnet-2026-11-23/README.md)).

## 0. The operator's journey: install, configure, run, monitor, stop

Each row is a component an operator runs; the last column is the recorded run or test that exercised those very
commands. Every component builds from this repository with the toolchains of
[`quickstart.md`](quickstart.md) (LEZ v0.4.0-rc1 beside the repository, `lez/RESULTS.md` §8).

| Component | Install | Configure | Run | Monitor | Stop | Exercised by |
|---|---|---|---|---|---|---|
| Updater (RFP-021 U.3) | `cd lez && cargo build -p ferrata-updater --features harness --locked` (the in-process chain), or `cd lez/updater/sequencer && cargo build --release` (a running sequencer); or `ferrata_updater_module` | one TOML file, every field with its default in [`ferrata-updater.example.toml`](../../lez/updater/ferrata-updater.example.toml): beacon sources, the checkpoint, the payer key file, fee limits and budget, the deferral policy (§3.6) | `RISC0_DEV_MODE=1 target/debug/ferrata-updater --config FILE` | `GET /health` (`ok`, `degraded` with reasons, `down` with HTTP 503) and `GET /metrics` (Prometheus) on `daemon.listen` | SIGTERM: the round in hand finishes, exit 0; a restart reads the chain | `lez/updater/dev/demo.sh`, at this commit: [`runs/2026-11-21-lez/`](runs/2026-11-21-lez/README.md); 8 h following Sepolia live on a devnet (`lez/updater/results/live-sepolia/`, EVIDENCE row 99); the module on a crown zone (row 104); as a module on a LEZ v0.4.0-rc3 network we run (row 237) |
| Relayer and root importer (RFP-022 U.3) | `cd cli && cargo build --release --bin ferrata-relayer`, or `ferrata_relayer_module` | options (§6.2): the endpoints, the chain id (`--chain-id`, required), the vault, the keystore and its password file, the state directory, the inbox, `--import-roots` and `--import-every` | `ferrata-relayer … run --inbox DIR` | one JSON line per event on stdout (§6.1); `ferrata-relayer … status` | SIGTERM or SIGINT, after the round in progress | `cli/tests/relayer.sh` on an anvil fork of Sepolia with real proofs (EVIDENCE row 46); `modules/scripts/relayer-e2e.sh`, binary and module (rows 106, 107) |
| Watcher (`monitor`) | `cd monitor && cargo build --release`, or `ferrata_monitor_module` | options: the RPC, the chain id (`--chain-id`, required), the vault, one `--node` view per own node, the key (`--key-env`, `--key-file` or a keystore, never on the command line), the state file, the alert log and pager command | `monitor run …` ([`monitor/README.md`](../../monitor/README.md), "Running it") | alerts as JSON lines, critical ones to the pager | SIGTERM: a `stopped` alert, the state saved | `monitor/tests/anvil-e2e.sh`, 46 checks (EVIDENCE row 43); `monitor/tests/fork-live-vault.sh` (row 45); the module on its devnet (row 96) |
| Checkpoint prover | the relayer itself, with `ferrata_attestor_module`'s collector on a rule (A) vault (§5.5); or `checkpoint/` (the host) and `gpu-prover/` (a GPU); an x86 machine for the Groth16 wrap | the vault, the LEZ node, the rule | §5.4's sequence; `e2e/sepolia-cloud.sh` runs it end to end | the vault's candidates and checkpoints (the admin view, §10.1) | — | the live round trips (EVIDENCE rows 41, 91); `e2e/runs/crown-rehearsal-*` |
| Rule (B) attestor | `checkpoint/attestor/`, or `ferrata_attestor_module` beside the sequencer | its certified attestation key; the node it reads | beside each sequencer | its published final-tier messages (the monitor audits them) | — | a real zone of four sequencers (EVIDENCE rows 65, 66); the module beside each sequencer (row 95) |

**Where each clause is answered.** RFP-021 S.5 and U.3 (the operator journey end to end): §0 and §3; S.7 (the
operator role: cost §3.3, cadence §3.1, starting without permission and what it needs §3.4 and §1, concurrent
operators §3.4, a stalled instance §3.5, nobody obliged above); R.9 and R.10 (re-check before sending, deferral):
§3.4; P.6 (resources): §9. RFP-022 U.3 and R.13 (the operator journeys): §0, §0.1, §4, §6, §7; R.9 (third-party
outages): §10 and [`docs/trust.md`](../trust.md) §4.3; R.6 (recovery after a connectivity failure): §10.

### 0.1 The relayer, the watcher and the attestor in one headless Logos Core (RFP-022 U.3)

Both daemons run as Logos modules in one headless Logos Core (`logosctl`), beside Logos's own modules for the two
chains: `lez_core` (0.8.1) for LEZ, `eth_rpc_module` for reading Ethereum, and the send stack (`tx_sender_module`,
signed by `keystore_module` through `signer_manager_module`) for Ethereum transactions. Run this way, neither daemon
opens a connection of its own to LEZ or Ethereum. The relayer module's process holds no network connection at all. The
monitor module's process holds one, to the operator's Logos Blockchain node's HTTP API, for the channel's key set
([ADR 0075](../decisions/0075-daemons-reach-the-chains-through-logos-core-modules.md)).

Every command below is one that [`e2e/runs/logoscore-daemons-v041/run.sh`](../../e2e/runs/logoscore-daemons-v041/README.md)
ran on 23 December 2026 (runs 13 and 14; run 14 with this tree's modules), on a local LEZ v0.4.1 zone with its own
Logos Blockchain node and an anvil fork of Sepolia (EVIDENCE row 355). The run's `calls.jsonl` records each call with its answer. `logosctl` stands for `logosctl
--config-dir CORE`, where CORE is the Logos Core directory; KEYS is a directory only the operator reads.

**Install.**

- Build the two packages from this tree as `modules/scripts/check.sh` does: `modules/scripts/stage.sh
  ferrata_relayer_module ferrata_monitor_module`, then `nix build .#lgx` in a git copy of each module directory.
  That relayer has RISC Zero 3.0.5 and refuses users' releases for a vault with verifier 3.1.0. For such a vault
  build it with `e2e/lezcore041/build-relayer-module.sh OUT` instead (EVIDENCE row 356; `modules/README.md`).
- Take `lez_core`'s package and the send stack's, which `modules/scripts/send-stack.sh build` makes (the runs used
  one such build, made on this machine before them).
- Then:

```sh
logosctl daemon start --detach
logosctl install lgx-lez_core-main/logos-lez_core-module-lib.lgx -y
for d in STACK/lgx-*/; do logosctl install "$d"/*.lgx -y; done      # eth_rpc_module, keystore_module, tx_sender_module, ...
logosctl install lgx-ferrata_relayer_module/logos-ferrata_relayer_module-module-lib.lgx -y
logosctl install lgx-ferrata_monitor_module/logos-ferrata_monitor_module-module-lib.lgx -y
for m in lez_core tx_sender_module verified_proxy_module ferrata_relayer_module ferrata_monitor_module; do
  logosctl module load "$m"
done
```

**Configure the operator's LEZ node.** `lez_core` serves a zone's blocks only for a sequencer it runs itself. So the
operator runs one inside Logos Core: a follower of the zone's channel, with a channel key of its own that the channel
does not accredit.

- Its configuration is the zone's sequencer configuration (genesis, channel, `bedrock_config`) with its own gossip
  address, the zone's sequencer as its bootstrap peer, and its own metrics address.
- `setup-args.json` is `{"config": FILE, "funding_public_key": HEX}`.
- `start-args.json` is `{"bedrock_node_url", "channel_id", "rpc_listen_address", "metrics_listen_address"}`.

```sh
logosctl call lez_core setup_sequencer FOLLOWER-HOME @setup-args.json
logosctl call lez_core init_logger info
logosctl call lez_core start_sequencer FOLLOWER-HOME @start-args.json
logosctl call lez_core getStatus             # "state": "Online" once it has the zone's blocks
```

**Configure the relayer's LEZ account.** The relayer pays its root imports from its own public LEZ account, held in
`lez_core`'s wallet. The run made the wallet from the relayer's seed with the `ferrata` tools' wallet code
(`seqnet-fund --balances`). Its `wallet_config.json` names the zone's sequencer, and `lez_core` sends through it
(`force_rpc` true). Check that file: when it is missing, `lez_core` writes one that names LEZ's public testnet.

```sh
logosctl call lez_core open KEYS/lezcore-wallet/wallet_config.json KEYS/lezcore-wallet/storage.json @KEYS/relayer-lez.pass.arg true   # 0: open
logosctl call lez_core get_account_public 0xACCOUNT
```

`logosctl` passes an `@FILE` argument as the file's text, exactly as it is. So the password file holds the bare
password with no quotes and no newline. `logosctl` also turns any argument that reads as a number into a number, so
`lez_core`'s methods that take numbers as strings (`getBlocks`, `getBlockById`) cannot be called from it. The daemons
call them with typed arguments, and an operator reads the same blocks from the follower's RPC (`rpc_listen_address`).

**Configure Ethereum.**

```sh
logosctl call eth_rpc_module set_chain_config 11155111 '{"endpoint":"RPC-URL","name":"sepolia-fork","testnet":true}'
logosctl call keystore_module configure '{"approvers":["evm_signer_ui"],"custodians":["evm_keystore_ui","ferrata_monitor_module","ferrata_relayer_module"],"managers":["signer_manager_module"]}'
logosctl call signer_manager_module configure '{"approvers":["evm_signer_ui"],"custodians":["evm_keystore_ui","ferrata_monitor_module","ferrata_relayer_module"],"signers":["keystore_module"]}'
logosctl call ferrata_relayer_module custody '{"key_file":"KEYS/relayer.key","password_file":"KEYS/password","ttl_ms":43200000}'
logosctl call ferrata_monitor_module custody '{"key_file":"KEYS/watcher.key","password_file":"KEYS/password","ttl_ms":43200000}'
```

`custody` imports the key into `keystore_module` and unlocks it for `tx_sender_module`. `keystore_module` enrols an
imported key with the signer manager in a thread of its own and seals its wallet after that, so an unlock can come
before the keystore can name the account. `custody` then asks again, for up to 20 s, while the answer is that the
account is not there yet (`unknown_account`, or no signer offering it); any other refusal is its answer at once.
Modules built before that change (commit be29181a; run 13's were) answered `"verdict":"refused"` at step `unlock` with
`unknown_account` instead, and a second call unlocked the key; run 14's modules unlocked each key at the first call.

**Run.** Each module's `start` takes the binary's arguments.

- `--lez-core` makes the relayer reach LEZ through `lez_core`, and `--node lez_core:...` gives the monitor its node view
  from it.
- `--eth-via eth_rpc_module` sends both daemons' Ethereum reads to `eth_rpc_module`, and `--send-via logos` sends
  their transactions through `tx_sender_module`.
- Finality depth is set per chain:
  - Ethereum: `--confirmations` on both daemons;
  - LEZ, the relayer: `--lez-final-tier` (`pending`, `safe` or `finalized`: the Bedrock tier a block must reach before
    the relayer keeps what it holds);
  - LEZ, the monitor: its view counts a block as final only when its `bedrock_status` is `Finalized`, and
    `--b-lag-grace` is the time a submitted tip may still be missing from that tier.

```sh
logosctl call ferrata_relayer_module start '{"args":["--lez-core","--lez-account","ACCOUNT","--bridge-account","PROGRAM","--import-roots","--eth-via","eth_rpc_module","--chain-id","11155111","--vault","VAULT","--from-block","N","--send-via","logos","--from","RELAYER","--confirmations","1","--state","STATE-DIR","run","--inbox","INBOX-DIR","--poll-secs","3"]}'
logosctl call ferrata_monitor_module start '{"args":["--eth-via","eth_rpc_module","--vault","VAULT","--chain-id","11155111","--node","lez_core:t0=T0:HASH,keys=http://127.0.0.1:NODE-API-PORT,cache=CACHE-FILE,label=own-node","--state","STATE-FILE","--send-via","logos","--from","WATCHER","--alert-log","ALERT-LOG","--alert-level","info","--start-block","N","--poll","5","--confirmations","0"]}'
```

Each `start` replies at once, with `"verdict":"started"` and `"waits":false`. A call from either daemon to another
module is served on the daemon module's main thread. A reply that waited for the daemon to set itself up would hold
that thread and wait for itself. So the setup's outcome comes later, through `status`:

- the relayer's `start` line appears in its `status`;
- the monitor's `started` alert appears in its alert log;
- if setup fails, the daemon ends, and `status` shows `"running":false` and the `error`.

The binaries and the modules on their plain paths still wait for the setup, as before. A module's blocking `run`
refuses all three module paths (`--send-via logos`, `--eth-via eth_rpc_module`, `--lez-core` or a `lez_core` node).

**Monitor.**

- The relayer: `logosctl call ferrata_relayer_module status '{"since":N}'` gives its JSON lines from index N. Its `start`
  line names both paths: `lezVia` (`lez_core`, the tier and the payer) and `ethVia` (`eth_rpc_module` and the chain).
  The other lines are `root-imported`, `checkpoint-needed`, `job-done`, `finalized` and so on (§6.1).
- The monitor: its alert log (`--alert-log`), one JSON line per event. Its `started` alert names `lezVia` and `ethVia`
  too; then come `candidate-passed`, `cancelled` and the rest.

**Stop.**

```sh
logosctl call ferrata_relayer_module stop '{"reason":"SIGTERM","since":0}'   # its stop line: inFlight, moduleCalls
logosctl call ferrata_monitor_module stop                                    # a stopped alert: inFlight, moduleCalls
logosctl call lez_core stop_sequencer
logosctl daemon stop
```

For the same reason, each `stop` replies at once with `"stopping":true`. The daemon then finishes the round or poll in
hand and ends. Poll `status` until it shows `"running":false`. By then the relayer's last line is its `stop` line, and
the monitor's alert log ends with its `stopped` alert. Stop `lez_core`'s sequencer and Logos Core only after both
daemons have ended. A module asked to unload first waits for its daemon on another thread (the SDK's asynchronous
unload).

The stop lines count every call each daemon made, by module and method (`moduleCalls`). A daemon started again with the
same arguments resumes from its state, and the relayer from its LEZ scan record (`lez-core-scan.json`): it repeats no
import, job or cancellation.

**The attestor (rule (B)).** `ferrata_attestor_module` runs beside the sequencer whose channel key certifies it, in
its own headless Logos Core with `lez_core` and the same follower as above. It reads the channel's inscriptions and
their finality from the Logos Blockchain node's HTTP API (no Logos module serves them for a node it does not run), and
the LEZ blocks through `lez_core`. Every command below is one that
[`e2e/runs/logoscore-daemons-v041/attestor.sh`](../../e2e/runs/logoscore-daemons-v041/README.md) ran on 23 December
2026 (its run 2, EVIDENCE row 355). Each request is a JSON file passed as `@FILE`.

```sh
logosctl install lgx-ferrata_attestor_module/logos-ferrata_attestor_module-module-lib.lgx -y
logosctl module load ferrata_attestor_module
logosctl call ferrata_attestor_module version          # "lez_layout": "v0.4.0" reads LEZ v0.4.x blocks
curl -fsS http://127.0.0.1:NODE-API-PORT/chain/fork      # {"fork_digest":"HEX"}: the node's fork digest
logosctl call ferrata_attestor_module tier @tier.json      # {"node":"http://127.0.0.1:NODE-API-PORT","save_dir":"ANSWERS","slot_from":SLOT}
logosctl call ferrata_attestor_module base @base.json      # {"answers_dir":"ANSWERS","fork_digest":"HEX","n_min":1,"t_min":1,"out":"BASE"}
logosctl call ferrata_attestor_module keygen @keygen.json  # {"out":"KEYS/attestation.key"}: a fresh key, mode 600
logosctl call ferrata_attestor_module certify @certify.json   # {"channel_key_file":"SEQ/channel_signing_key","att_pub":"HEX","deployment_file":"DEPLOYMENT"}
logosctl call ferrata_attestor_module start @start.json
logosctl call ferrata_attestor_module status
logosctl call ferrata_attestor_module collect @collect.json   # {"base_file":"BASE","att_files":["PUB/att-TIP.json"],"out":"INPUT","meta_out":"META"}
logosctl call ferrata_attestor_module stop
```

- `base` takes the node's fork digest as the configuration's Bedrock genesis id: a Logos Blockchain node of 0.3.5-rc.1
  or later (the v0.4.1 bundle's is 0.4.0) stamps it into the channel's transactions and serves it at
  `GET /chain/fork`, and the rule refuses any other (`WrongForkDigest`, the attestor run 1's failure). For a
  `d480efc6` node give `"genesis_file"`, its deployment settings, instead.
- `start.json` is `{"deployment_file", "cert_file", "att_key_file", "node": "http://127.0.0.1:NODE-API-PORT", "lez":
  "lez_core", "work_dir", "publish_dir", "state_file", "poll_secs": 10, "keep_rounds": 1000, "slot_from": SLOT}`. With
  `"lez": "lez_core"` each round asks `lez_core` for its node's newest block (`getLastFinalizedBlockId`) and for each
  block it checks (`getBlockById`). A block counts as final only when `lez_core` reports it `Finalized` and its hash
  equals the hash of the block the inscription carries, by LEZ's rule (`HashableBlockData::compute_hash`, as the
  checkpoint guest computes it); another id, another hash, a lower status, an empty or
  refused answer: nothing is signed ([ADR 0075](../decisions/0075-daemons-reach-the-chains-through-logos-core-modules.md)).
- Like the other two, `start` and `stop` reply at once (`"waits":false`, then `"stopping":true`): poll `status` until
  it shows `"running":false`. The one-shot `attest` does not take `lez_core`; only the loop reads through it.
- Finality: the attestor signs only what rule (B) calls final, an inscription below the Logos Blockchain node's last
  irreversible block whose LEZ block `lez_core` reports `Finalized`. It has no depth setting of its own: its signature
  states that finality, and the checkpoint guest counts it as such.
- Monitor: each round is a JSON line of `WORK/attestor.log` with its `outcome` (`attested`, `unchanged`, `refused`),
  the signed `tip_id`, `"lezVia":"lez_core"` and `"bedrockVia":"http"`; `status` counts `moduleCalls` by method; the
  round's `lez/` directory keeps `lez_core`'s answers. The attestations are `PUBLISH/att-TIP.json`.
- The first round reads the node's blocks from slot 0 unless `start` names `slot_from`; later rounds read from the
  signed tip's slot. On the zone of the attestor run 1, whose slots were above 3,100,000, that first read was 6,250
  requests and took about five minutes; run 2 named `slot_from` 2,000 slots before the node's slot when the zone came
  up, and its first round took 2 seconds.

## 1. The roles at a glance

| Role | Does | Needs | Trusted for | Section |
|---|---|---|---|---|
| Updater | submits Ethereum light-client updates to an attestation instance | a beacon (consensus) endpoint, LEZ gas; no standing on Ethereum | nothing: updates stand or fall on their signatures | §3 |
| Root importer | sends `ImportRoot` for a configuration on a fixed cadence | an execution endpoint with `eth_getProof`, LEZ gas | nothing: the attestation proves the vault's slots | §4 |
| Checkpoint prover | proves LEZ blocks since the last final checkpoint; submits and finalises on the vault | a LEZ node's blocks, a RISC Zero prover (GPU advised), an x86 machine for the Groth16 wrap, Ethereum gas | nothing: the vault verifies the proof; a prover cannot leave out a burn | §5 |
| Relayer and wrapper | submits users' claims and releases; wraps succinct release receipts | an x86 machine for the wrap, gas on both chains | nothing: proofs bind destination, recipient and fee | §6 |
| Watcher (`monitor`) | cancels a pending candidate whose tip is not final in its own nodes; pauses checkpoints ≤ 12 h | its own Logos Blockchain, LEZ and Ethereum nodes; a hot key set by the admin | liveness under rule (B); safety under rule (A) outside its conditions | §7 |
| Rule (B) attestor | beside each sequencer, signs the node's final tip with a certified key | the sequencer's node | it is one of the `t` keys rule (B) counts | §5.4 |

Sources: [`attestation.md`](../design/attestation.md) §8–§11; [`bridge.md`](../design/bridge.md) §8–§10, §14.

## 2. The reference deployment: the lab

The lab ([`lez/lab/README.md`](../../lez/lab/README.md)) keeps LEZ v0.4.0-rc1's own
sequencer chain, with its Logos Blockchain node, alive on a cloud container, and two instances of the
light-client program on it, one following Sepolia (through Gloas) and one following mainnet, fed over
the public job path:

| | |
|---|---|
| schedule | every two hours (cron `17 */2 * * *`, UTC), at most one session at a time; each session restores the zone's last good state, starts node and sequencer, fetches the newest light-client data, submits it to both instances, waits until every transaction is final on Bedrock, stops, saves a new state generation, writes the record |
| zone | `sequencer_service` at `v0.4.0-rc1` unmodified, 10-s blocks; one validator, leader proofs in dev mode, as LEZ's container sets it: a local zone, not a network |
| program | deployed once through `program_loader` (7 transactions), immutable |
| driver | LEZ's wallet sends every transaction; the follower applies only blocks `Finalized` on Bedrock and reads each charge with LEZ's own settlement; every job step declares a gas limit of 4,800,000 (largest step measured 3,731,712) |
| reads | public Lodestar beacon APIs for bootstraps and updates (the only public ones found serving light-client data), a second provider to confirm roots; a generic User-Agent, no key |
| keys | LEZ's published test accounts pay; throwaway by design; nothing is signed for Ethereum |
| operate | `LAB_PROFILE=<your Modal profile> lez/lab/lab.sh deploy | run 60 | status | fetch | verify | stop` |
| re-check | `lab.sh verify` replays every block through LEZ's `chain_state::apply_block` from the pre-genesis state, compares every charge, and rebuilds each instance's store natively from the kept bootstrap and updates |

**Measured** (to the session of 11 November 2026, 14:17 UTC): 257 transactions, all applied, none
refused, reverted, dropped or rejected; 258 blocks, all final; 12 sessions, 1 failed to start; Sepolia from
the period-1378 bootstrap through the Gloas fork, 44 updates and 32 committee handoffs (one live, into period
1,410); mainnet from the finalized checkpoint of slot 15,625,920, 14 updates and 1 committee handoff (live,
into period 1,908). A scheduled session restarted the zone after 54 minutes stopped. Program transactions
used 208,951 (`Init`) to 3,733,713 (`Finish`) execution gas, none over the 5M target. **Cost:** the scheduled session of 20:17 UTC billed 0.0064 USD; at twelve such
sessions a day, about 0.08 USD a day (derived). Seven consecutive days end on 17 November, 19:22 UTC
([`lez/lab/README.md`](../../lez/lab/README.md), "Results so far", "The claim that can be made today").

**Not in the lab**: the proven path, the bridge, a multi-validator network.

## 3. The updater (RFP-021 U.3, S.7)

### 3.1 What it does

Follow Ethereum, detect when the instance is behind, submit the outstanding updates, defer to avoid
duplicates, and resume from on-chain state ([`attestation.md`](../design/attestation.md) §8). An instance
needs **at least one update per sync-committee period** (8,192 slots of 12 s, 27.3 h; 321 a year) to
learn each next committee; the recommended cadence adds **one per hour while roots are imported** for
the bridge ([`attestation.md`](../design/attestation.md) §10).

### 3.2 Two paths

| Path | Transactions | Execution gas | Storage gas | Who can use it |
|---|---:|---:|---:|---|
| Public job, finality update (`Open`, `Miller`, `Finish`) | 3 | 9,216,121 (largest 3,719,489) | 4,451 | anyone, no prover |
| Public job, update that rotates and adopts a committee | 5 | 16,076,120 (largest 3,730,145) | 54,491 | anyone |
| Proven (`VerifyAll` privately, then `ApplyVerified`) | 1 | 479,854 | 224,063 | anyone who can prove 9.0M cycles |
| Proven handoff with no new header (dev mode) | 1 | 448,530 | 224,063 | — |

Measured in the in-process harness on mainnet periods 1899–1903 ([`attestation.md`](../design/attestation.md)
§4.2, the figures of image `e7cec90e…`; the current programs charge 9,228,905, 16,092,355, 485,298 and 451,895, which
CI pins: `lez/harness/tests/costs_attestation.rs`). The largest step is 75% of LEZ's 5M base-fee target; at most four proven (private) transactions
fit in a block. **Proof of an update** (9.0M user cycles): 3,240.5 s on a 16-thread laptop CPU, peak
9.18 GiB; 895.6 s on a cloud container's CPU with 32 prover threads, verified and applied by a live
sequencer; 49.5 s on one NVIDIA L4 ([`attestation.md`](../design/attestation.md) §4.2;
[`lez/RESULTS.md`](../../lez/RESULTS.md) §9). Proving one update per hour on the laptop would take
about 54 of every 60 minutes (derived).

### 3.3 Daily and yearly cost (derived)

From [`attestation.md`](../design/attestation.md) §10: once per period on the public path, 16,092,355 execution gas per
period, about 5.17 billion a year; once per hour while roots are imported, 221,493,720 execution and 106,824 storage gas
per day on the public path, or 11,647,152 and 5,377,512 on the proven path. LEZ gas has no market price yet (no public v0.4 network), so these are not converted to money. The
lab's whole zone, sequencer and node included, ran on a cloud container for about 0.08 USD a day at its
two-hour cadence (§2).

### 3.4 Concurrency and deferral (R.9, R.10)

- **Anyone can start one, without permission.** No step checks who sent it; an account with no prior
  relationship to the instance advanced it in the harness ([`attestation.md`](../design/attestation.md) §4.5).
- **What another operator's activity does to you.** A job's id is the hash of the instance, its starting
  store and the update, so a job can finish only on the store it began on. A duplicate first step is
  refused once the job is stored, but only after step 1 has run: **2.2M** cycles of gas wasted. `Open` of
  an already applied update is refused at 207,687; `Finish` after the job applied at 5,731 (6,111 on
  the sequencer, 9 of 9, [`perf-gate-sequencer.md`](../../lez/results/perf-gate-sequencer.md))
  ([`attestation.md`](../design/attestation.md) §4.4, codes as renumbered: 207 `JOB_EXISTS`, 52
  `NotNewer`, 205 `NO_JOB`).
- **The strategy: whoever paid last goes last**
  ([ADR 0078](../decisions/0078-the-updater-that-paid-last-goes-last.md), since 23 December 2026). A daemon sends a step
  only once its turn in a window of `W` blocks (`policy.defer_window`, 8 unless set) has come, and reads the chain again
  just before it sends:

  | Step | Who | Wait at `W` = 8 |
  |---|---|---|
  | `Open` | a daemon that did not finish the last job | 0–4 blocks |
  | `Open` | the daemon that finished the last job | 6 or 7 blocks |
  | a later step of a job | the daemon that sent the job's last step | none |
  | a later step of a job | any other daemon | 6 or 7 blocks |

  So two daemons carry one job each in turn, each paying for the whole of it, and one takes over what the other leaves.
  The instance counts its jobs, and a daemon's wait in the first row comes from how many others have finished since its own
  last one. No two daemons share that number, so no two of them open a job in the same block; one with no job of its own
  among the last five (`W/2 + 1`) draws its wait instead. A daemon that finished the last 8 jobs itself takes itself for
  alone and opens at 0–4 blocks.
- **How to set the window.** A longer one costs latency; one too short for the number of daemons lets two of them open one
  job in the same block, which costs the loser 2.2M gas. By simulation of the rule
  (`python3 -I bench/perf/turn_ties.py`), for `n` daemons that read every block:

  | `W`, blocks | mean wait of the first `Open`, blocks, `n` = 2 / 3 / 5 / 10 | two or more in that block, `n` = 2 | 3 | 5 | 10 |
  |---:|---|---:|---:|---:|---:|
  | 8 | 2.0 / 1.1 / 0.4 / 0.1 | 0 | 0.01 | 0.21 | 0.65 |
  | 12 | 3.0 / 2.0 / 0.8 / 0.2 | 0 | < 0.01 | 0.08 | 0.46 |
  | 20 | 5.0 / 4.0 / 2.1 / 0.5 | 0 | < 0.01 | < 0.01 | 0.21 |
  | 40 | 10.0 / 9.0 / 7.0 / 2.4 | 0 | 0 | < 0.01 | 0.01 |

  Keep the default with up to three daemons; with more, set at least 4 blocks per operator. A block is 10 s on LEZ
  ([`lez/lab/README.md`](../../lez/lab/README.md)).
- **The clock is the LEZ chain's height** ([ADR 0049](../decisions/0049-updater-turns-on-the-chains-height.md)): the
  newest block the daemon's reads reflect (the sequencer backend: its follower's last block, final on Bedrock), the same
  for every operator reading the chain, and one no operator can bring sooner. A turn counts from the block after the
  daemon's previous reading, at most one block before the reading that found the step due (an `Open`, and a step of a job
  the daemon does not carry, from where a step of that kind was first found due on the instance's state). So polling more
  often only notices a turn sooner, within the blocks between two readings, and between two daemons that does not move the
  cost: in process (`lez/updater/results/gate-polls.txt`, CI's `recorded.rs`) honest updaters reading the chain three
  times and once a block pay 0.485 and 0.515 of the honest fees, one reading every 1.5 blocks against one reading twice a block
  0.493, one reading every third block 0.500 (0.329 before ADR 0078). Still poll at least once a block (`poll_secs` at
  most the chain's block interval): a turn noticed late is an update applied late. An operator whose beacon sources serve
  a new update sooner finds its `Open` due sooner, by as many blocks as they lead (not measured: one replay served both
  daemons in every run below). The failure handling counts rounds, not blocks (a step held after a refusal, the breaker, a
  demoted source); it decides nothing between daemons whose steps land.
- **Join or wait** (`policy.join_wait_rounds`; [ADR 0047](../decisions/0047-updater-join-or-wait.md),
  [`lez/updater/README.md`](../../lez/updater/README.md) item 7). Just before sending a step, the updater reads which
  jobs are open on the instance's store, of the updates it was served or read from other parties' `Open`s on chain. A job
  leads another when the chain holds more of its steps (so any open job leads an `Open`), at as many when its update is
  newer. A leading copy of its own update (the same finalized header and adoption) it joins, sending that job's next step;
  another leading job it waits for while the steps of jobs of its kind keep growing within `join_wait_rounds` blocks
  (default `2 × defer_window + 10`), and on one state of the instance at most three times that. So a party that opens jobs
  delays it a bounded time (85 blocks on a state at the defaults, with the turn that restarts when a wait ends). The
  reads are of final blocks; a step in a newer block still stops a send, as it has changed the account the sequencer
  serves, and before an `Open` the updater looks in the newer blocks for another party's
  ([ADR 0077](../decisions/0077-an-open-waits-for-opens-not-final-yet.md)): two daemons collide only when both send into
  one block. In process, with an update every 6 blocks and each step read back three blocks later, two updaters spend
  0.06% of the completed jobs' gas besides with it, 7.5% without it (8 jobs
  abandoned; [`gate-overlap.txt`](../../lez/updater/results/gate-overlap.txt)); with the two served different copies of
  every update, 0.06% with the copies learned from the chain, 31.3% without
  ([`gate-copies.txt`](../../lez/updater/results/gate-copies.txt)).
- **The strategy's effect on gas, cost and latency, measured on a running LEZ v0.4.1 sequencer** (23 December 2026;
  [`perf-gate-sequencer-v041.md`](../../lez/results/perf-gate-sequencer-v041.md), `bash bench/perf/gate-v041.sh`): two
  honest daemons on 106 recorded mainnet updates, one every 60 s, window 8 blocks of 10 s, both polling every 4 s unless
  the row says otherwise; one run a row. Latency: from an update's appearance to the first `Finish`, final on Bedrock,
  that leaves the instance at least as fresh. Gas: all execution gas, abandoned jobs and refused steps included.

  | run | latency median / p90 | execution gas per revealed update | all gas / completed jobs' | refused / applied (A3: at most 0.10) | honest-1's share of the honest fees (A3: 0.35–0.65) |
  |---|---:|---:|---:|---:|---:|
  | the default | 110 / 170 s | 6.9M | 1.000 | 0.0000 | 0.500 |
  | honest-1 every 2 s, honest-2 every 6 s | 123 / 180 s | 6.4M | 1.000 | 0.0000 | 0.483 |
  | honest-1 every 6 s, honest-2 every 2 s | 132 / 182 s | 6.4M | 1.001 | 0.0005 | 0.493 |
  | both every 12 s | 150 / 230 s | 5.4M | 1.000 | 0.0000 | 0.467 |
  | the payers swapped | 105 / 161 s | 6.9M | 1.000 | 0.0000 | 0.494 |
  | honest-2 served copies | 102 / 161 s | 6.9M | 1.000 | 0.0000 | 0.490 |
  | with A3's adversary | 82 / 130 s | 9.7M | 1.119 | 0.5342 | 0.558 |

  The latencies leave out the chain's own pauses (none in these runs; a sequencer whose fee reserve on Bedrock is too
  small stops for up to 20 minutes: the record). Whatever their polls, the two pay about half each, none of the 406 jobs
  in the six runs finished by the one that finished the job before, and the refused gas is 0.0000–0.0005 of the applied
  gas without the adversary; before ADR 0078 the same settings gave the daemon polling every 2 s against 6 s 0.672 of
  the fees, refused gas of up to 0.0463 and latency medians of 222–319 s (145–165 s on LEZ v0.4.0-rc1, whose zones did
  not pause: the table after next). **Three daemons** polling every 2, 4 and 6 s paid 0.319, 0.378 and 0.303, at 0.0255
  refused / applied and a latency median of 112 s. **A3's adversary** sends every step the moment it is due and pays for
  it: the honest daemons then race it for the steps left, and the ratio passes A3's limit.
- **Earlier builds of the updater**, on a LEZ v0.4.0-rc1 sequencer. First each step waited a share of `W` polling rounds
  (21 and 26 November 2026; [`perf-gate-sequencer.md`](../../lez/results/perf-gate-sequencer.md) for G2–G5,
  [`perf-gate-sequencer-100.md`](../../lez/results/perf-gate-sequencer-100.md) for G6 and G7,
  [`perf-gate-sequencer-join.md`](../../lez/results/perf-gate-sequencer-join.md) for G8–G11, with join or wait):

  | run | `W` (rounds; measured s per round) | reveal step | latency median / p90 | updates covered: own job / a later one | execution gas per revealed update | total / completed-job gas | honest waste: refused and abandoned / completed | A3's ratio: refused / applied | honest-1's fee share |
  |---|---|---:|---|---|---:|---:|---:|---:|---:|
  | G4 | 1 (17.6 s) | 60 s | 105 / 106 s | 20 / 1 | 16.0M | 1.721 | 0.721 | 0.149 | 0.493 |
  | G3 | 8 (5.9–6.2 s) | 60 s | 126 / 176 s | 12 / 9 | 8.1M | 1.222 | 0.222 | 0.102 | 0.563 |
  | G5 | 30 (4.6–4.8 s) | 90 s | 306 / 576 s | 5 / 12 | 4.6M | 1.081 | 0.081 | 0.0036 | 0.609 |
  | G6: 106 updates | 8 (6.0–6.4 s) | 60 s | 105 / 175 s | 64 / 32 | 8.9M | 1.289 | 0.289 | 0.0989 | 0.522 |
  | G7: 106 updates | 30 (4.8 s) | 60 s | 275 / 546 s | 23 / 73 | 4.1M | 1.249 | 0.249 | 0.0327 | 0.521 |
  | G2: G3 with a daemon that never defers | 8 (4.8–5.0 s) | 60 s | 35 / 45 s | 26 / 0 | 11.1M | 1.095 | 1.311 | 1.311 | 0.588 |
  | G8: 106 updates, join or wait | 8 (5.8–6.2 s) | 60 s | 106 / 167 s | 65 / 31 | 7.7M | 1.077 | 0.077 | 0.0770 | 0.530 |
  | G9: 106 updates, join or wait | 30 (4.5–4.7 s) | 60 s | 341 / 636 s | 21 / 75 | 3.2M | 1.022 | 0.022 | 0.0222 | 0.617 |
  | G10: 106 updates, join or wait | 8 (5.8–6.1 s) | 60 s | 105 / 157 s | 65 / 31 | 7.7M | 1.088 | 0.088 | 0.0853 | 0.541 |
  | G11: 106 updates, join or wait | 30 (4.6–4.7 s) | 60 s | 326 / 595 s | 21 / 75 | 3.2M | 1.036 | 0.036 | 0.0358 | 0.577 |

  A longer window costs latency and saves gas: fewer races, and intermediate updates skipped (a later update's job
  covers them). G6 and G7 compare windows 8 and 30 at one reveal step over 106 updates each (A3's gate asks 100;
  each run on its own box's build of the same sources): the median latency grows from 105 to 275 s, the execution gas
  per revealed update falls from 8.9M to 4.1M, and both meet A3's two limits without its adversarial daemon (refused /
  applied at most 0.10; each honest daemon's share 0.35–0.65). Caveats: G5's 90-s reveal step against 60 s confounds its
  comparison with G3 and G4, and G2–G5 hold 11 to 42 jobs. Without join or wait most of the waste was abandoned jobs
  (G6: 127.0M abandoned against 85.3M refused; G7: 72.7M against 13.7M): a daemon that lost a race opened a job for the
  next update on the store the winner was about to change (`bench/perf/gate_abandoned.py`). With it one job was abandoned
  in four runs.

  Then each step waited a share of `W` blocks of the chain (ADR 0049; 27 November 2026, commit `860be342`;
  [`perf-gate-sequencer-r910.md`](../../lez/results/perf-gate-sequencer-r910.md)): window 8 blocks of 10 s, 106 updates
  revealed every 60 s, both honest daemons polling every 4 s unless the run says otherwise.

  | run | reveal step | latency median / p90 | updates covered: own job / a later one | execution gas per revealed update | total / completed-job gas | honest waste: refused and abandoned / completed | A3's ratio: refused / applied | honest-1's fee share |
  |---|---:|---|---|---:|---:|---:|---:|---:|
  | G22: honest-1 every 2 s, honest-2 every 6 s | 60 s | 156 / 265 s | 43 / 53 | 5.3M | 1.037 | 0.037 | 0.0331 | 0.575 |
  | G23: honest-2 served copies | 60 s | 161 / 286 s | 42 / 54 | 5.1M | 1.042 | 0.042 | 0.0001 | 0.498 |
  | G24: with A3's adversary | 60 s | 35 / 45 s | 96 / 0 | 10.9M | 1.107 | 0.953 | 0.9529 | 0.497 |
  | G25: the default | 60 s | 165 / 285 s | 41 / 55 | 5.2M | 1.059 | 0.059 | 0.0550 | 0.577 |
  | G26: the default | 60 s | 145 / 255 s | 44 / 52 | 5.4M | 1.048 | 0.048 | 0.0484 | 0.583 |

  The same build on LEZ v0.4.1 (runs 1 to 7 of the record above) left honest-1 with 0.440 to 0.672 of the honest fees,
  the faster poller paying more both ways round: the reason for ADR 0078.
- **The acceptance run (measured in process, dev mode).** Two honest `ferrata-updater`s and one adversarial updater,
  each round a block settled in a shuffled order, `W` = 8. The adversary races a third of the due steps and sends junk
  `Open`s, at its own cost. On the grown record, 246 updates (108 mainnet, 138 Sepolia), every update is applied once;
  the honest updaters' gas on refused steps is **0.0663** of their gas on applied steps (gate ≤ 0.10) and their shares
  of the honest fees **0.4769** and **0.5231** (gate 0.35–0.65 each), in 1,018 rounds (`lez/updater/results/gate.txt`,
  written by CI's `lez/updater/tests/recorded.rs`). In six other draws (three orders of the blocks' transactions,
  three of the daemons' waits) 0.0472–0.0802 and 0.4613–0.5027 for honest-1; without the adversary 0.0000 and 0.4991.
  Before ADR 0078: 0.0752 and 0.4841 / 0.5159 in 1,101 rounds, and on the 58 updates recorded by 12 November (14
  mainnet, 44 Sepolia; not the 100 planned) **0.057–0.087**, with shares of **0.39–0.47** and **0.53–0.61**, in seven
  runs (four orders, three other draws), and 0.0284 and 0.48 / 0.52 without the adversary
  ([`lez/updater/README.md`](../../lez/updater/README.md)).
- **Joining another party's open job** is built in `ferrata-updater` (it reads the job's phase on
  chain and sends its next step), for the job of the update it chose and for a copy of it that leads (join or wait,
  above). **Not built**: clean-up of jobs whose final step fails (they stay, unapplied)
  ([`attestation.md`](../design/attestation.md) §4.5).

### 3.5 Detecting a stalled instance

Compare the instance's finalized slot and root with the chain's: the lab's `lab.sh status` puts both
instances against the chains' clocks, and each session's fetch record holds the root a second provider
reports for the newest finalized slot, which must equal the instance's `finalized_root`
([`lez/lab/README.md`](../../lez/lab/README.md), "Re-check"). On a deployment, run the attestation side's monitor
beside the updater: `attest-monitor` ([`monitor/attest/`](../../monitor/attest/README.md); not the watchers'
`monitor` of §7) reads the instance (`--state lez:URL` with `--program` and `--instance`, or `file:`/`cmd:`, so
anything that reads LEZ can feed it) and compares its finalized header with several beacon providers' own
finality (`--provider NAME=URL`, one flag each) — the design's `monitor` duties of
[`attestation.md`](../design/attestation.md) §3.6, §8. Its stall alarms, and what to do on each:

- **`instance-stalled` (warn).** The instance's finalized header lags the providers' finalized header — their
  median, so with three or more providers one can neither raise nor hide a stall; with two, either can hide it —
  by more than `--stall-after` seconds (default 15,300: 4 h 15 min, two missed sessions of a two-hour cadence
  plus finality). Updates are outstanding, and anyone may submit them; nobody is obliged to. Check the updater
  first (§3.6: its `/health`, and a source serving what the program would refuse — remove or replace that
  source). An instance lags by the cadence plus finality, and it catches up when anyone sends the missing
  updates, as long as its store knows the signing committee: the R.7 test stalled one for 8.2 days and it
  resumed on the outstanding updates alone, no repair
  ([`lez/results/r7-stall.md`](../../lez/results/r7-stall.md)).
- **`ws-half` (critical).** By the chain's clock the finalized header is past half its weak-subjectivity period
  (the alert carries `ws_half_slot`, `ws_end_slot` and `seconds_left`): submit the outstanding updates now.
- **`ws-expired` (critical).** Past the whole period: the program refuses every update. Replace the instance
  with a fresh one (F.10) and migrate the consumers reading it.
- **`recovered` (info).** A poll that can judge an alarm no longer raises it: the instance resumed, nothing to
  do. An outage is not a recovery — a poll that cannot read the instance holds every alarm; one without any
  provider's finalized slot holds the stall alarm (the weak-subjectivity alarms need no provider).

`attest-monitor check` is one assessment (JSON on standard output, its alerts one JSON line each on standard
error; exit 0 healthy, 10 a warning, 20 a critical alert, 1 an error, 2 a usage error); `attest-monitor watch`
is the daemon: an assessment every `--interval` seconds (default
300), each alert emitted when first raised and repeated every `--repeat` seconds while it holds (default 3,600),
to standard error, `--alert-log` and, at or above `--alert-cmd-level` (default `warn`), an `--alert-cmd` (the
JSON on its standard input); SIGTERM stops it. The same daemon raises the divergence and ahead-of-finality
alarms a consumer wires to its freeze authority (`--min-agreeing`, default 2; `--diverge-at`, default 1;
`--ahead-grace`, default 60 s) — every flag, its default and the exact rule are in
[`monitor/attest/README.md`](../../monitor/attest/README.md). The updater raises its own alarm: its `/health` is
`degraded` when the instance has not moved for `6 × defer_window + 10` rounds while its sources serve updates more
than `max_lag_slots` past it, and `down` (HTTP 503) after twice as many, or at once when the instance is past its
weak-subjectivity period (then initialise a new instance).

The alarms are tested where the stall itself is recorded: [`monitor/attest/tests/monitor.rs`](../../monitor/attest/tests/monitor.rs)
(`cargo test --locked`) runs the binary against providers on loopback serving what Sepolia's public providers
served, on the instance states the R.7 test wrote through LEZ's state machine
([`monitor/attest/tests/fixtures/stall.json`](../../monitor/attest/tests/fixtures/stall.json),
[`lez/results/r7-stall.md`](../../lez/results/r7-stall.md)): the stalled instance at the resume's time (lag
702,336 s) raises `instance-stalled` and `ws-half`, exit 20, and the resumed instance none; `ws-expired` past
the period; `watch` emits `recovered` for both when the instance resumes and stops on SIGTERM; and the stall
resists one lying provider among three, while with two a lying one can hide it.

### 3.6 Running `ferrata-updater`

One TOML file ([`lez/updater/ferrata-updater.example.toml`](../../lez/updater/ferrata-updater.example.toml))
sets the daemon (state directory, poll interval, `/health` and `/metrics` address, ledger), the payer
key file, the fee limits (`gas_limit` per step, default 4,800,000; `max_fee_per_tx`; a `budget` at which
it stops sending), the policy (deferral window, lag threshold, how many sources must agree, backoff,
demotion) and, per instance, its preset, checkpoint and beacon sources. Per round it reads the instance
from the chain, checks every candidate from every source with the program's own steps natively before
paying for anything (a source serving what the program would refuse, or an update signed more than 60 s past the
chain's clock, is demoted; one far behind is flagged lagging; one silent is flagged unavailable), and sends the next
step of the best candidate's job (an update whose window has not opened by the chain's clock ranks after every one that can be sent; of updates of one finalized header, the earliest-signed). One lying source can still delay it, by at most 68 rounds on each state of the instance at the default `defer_window` (68 + 85 = 153 with join or wait, item 8 of `lez/updater/README.md`) while the chain's clock agrees with the updater's (a sequencer clock behind it gives refused `Open`s and paused sending instead; keep the two synchronised); a party that also applies older real updates itself starts a new state, and new turns, with each, so it can postpone the adoption of the next committee for as long as it has such updates to apply (internal reviews of 22 and 23 November 2026; `lez/updater/README.md`, item 8 and "Not built, not tested"). If `/health` keeps reporting no progress while the sources serve updates past the instance, or the instance keeps falling behind the newest update, remove or replace a source that serves re-dated copies of real updates (the journal and the per-source metrics show which one served the updates applied). It keeps only the full sync committees (accepted when they hash to the summaries on chain) and a
journal; a restart, in the middle of a job or of a period, reads the chain and sends the job's next
step. SIGTERM finishes the round and exits. `/health` is `ok`, `degraded` (with the reasons) or `down`
(HTTP 503: whenever this updater moves nothing once the instance is active (before that, a step held for good, such as the initialization's `Adopt` out of gas, is `degraded`, naming what to change), that is no light-client source answering, five sends in a row that do not land, five
rounds in a row that end in an error (a round that cannot fetch the committees the store summarises is one), the instance past its weak-subjectivity period, no progress for
`2 × (6 × defer_window + 10)` rounds while the sources are ahead, or the budget reached; and when no round has
refreshed it for ten polls, at least 600 s). A step the chain refuses is not resent every round: it is held, for good when the program
refuses it or it runs out of gas (kept in the state directory, across restarts, until the instance moves), otherwise for
4 to 64 rounds and then sent again, and three refusals in a row of steps that stayed due pause sending for 8 to 512
rounds (a refusal after which the chain could not be read counts once the next round reads the step still due); `/health` and the metrics (`_held_steps`, `_sending_paused`,
`_refusals_total`) show both. The listener serves eight connections at once (four per host other than loopback: an IPv4 address, or an IPv6 /64) and
eight more quick ones; keep `daemon.listen` on loopback; `/metrics` counts transactions by step and result, gas and fees applied and refused,
retries, deferrals, steps done by others, and per source requests, errors, refusals, lag and
availability. Tested in dev mode (RISC0_DEV_MODE, the in-process chain, recorded data): catch-up to the
lab's final roots on both chains, a lying source, a stale and a down source, `min_agreeing = 2`, a
restart mid-job and mid-period with dropped connections, and the acceptance run of §3.4
([`lez/updater/README.md`](../../lez/updater/README.md)). On a running LEZ sequencer: the build of `lez/updater/sequencer/` (`daemon.ledger = "sequencer"`, a
`[sequencer]` section with the RPC address and the program's account) kept the crown run's Sepolia instance
following Sepolia for 8 h on two LEZ v0.4.0-rc1 devnets in turn, from Lodestar's light-client data with
publicnode's headers as the second source (`kind = "headers"`, `min_agreeing = 2`): 74 updates applied (56 on
the chains kept), restarts mid-job and of the whole zone
([`lez/updater/results/live-sepolia/`](../../lez/updater/results/live-sepolia/)). The Logos
module `ferrata_updater_module` ([`modules/`](../../modules/README.md)) drives the same daemon with either backend: the
in-process chain, or a running sequencer through `lez/updater/sequencer/`'s library, with the same configuration
(`daemon.ledger = "sequencer"`, `[sequencer]`); `start`, `status`, `metrics` and `stop` through Logos Core, `/health`
and `/metrics` on `daemon.listen` as the binary's. It ran inside a headless Logos Core on a crown zone following
Sepolia, with a restart mid-job through `stop` and `start` (EVIDENCE row 104,
[`modules/results/updater-sequencer-2026-11-13/`](../../modules/results/updater-sequencer-2026-11-13/README.md)). With
its Ethereum data through Logos Core: `logosctl call beacon_api_module init_defaults`, then the operator's providers,
`logosctl call beacon_api_module add_provider 11155111 '{"endpoint":"https://…","id":"NAME"}'`, and in the updater's
file one source per provider with `via = "beacon_api_module"`, `chain_id = 11155111` and `provider = "NAME"` (an answer
from another provider, after a failover, is not taken). For an execution endpoint: `logosctl call eth_rpc_module
set_chain_config 11155111 '{"endpoint":"https://…","name":"sepolia","testnet":true,"timeoutSecs":60}'` and a source with
`kind = "execution"`, `via = "eth_rpc_module"`, `chain_id = 11155111`; with `min_agreeing` equal to the number of
sources, no update is sent before the endpoint holds its block canonical. For a sequencer not on this machine, start
Logos Core with `FERRATA_SEQUENCER_REMOTE` set to the `[sequencer] rpc` URL exactly and `FERRATA_TESTNET_SEND=yes` in
its environment (the module refuses another address). `start` answers once its set-up is done, which on a new state
directory means following the network from its genesis (about 9 minutes and 1,700 requests on our network on 23
November): give the call a long timeout and keep the state directory. Pass `"quiet": false` to `start` for the daemon's
own job lines in Logos Core's log (record:
[`modules/results/live-testnet-2026-11-23/`](../../modules/results/live-testnet-2026-11-23/README.md), both sessions).
For a network on another LEZ tag (our test network runs v0.4.0-rc3), build the module and `ferrata-updater` from a copy
of the tree with that tag selected (`lez/scripts/lez-select.sh v0.4.0-rc3`, the manifests it leaves on rc1 — the
harness's wire crates and the module's calls crate — pointed at the same tag, and
`modules/ferrata_updater_module/rust-lib/lockfiles/Cargo.lock.v0.4.0-rc3`), as `modules/scripts/live-testnet.sh build`
does; then `logosctl install FILE.lgx -y` and `logosctl module load ferrata_updater_module`
([`modules/README.md`](../../modules/README.md)). The module's host process needs `curl` on its `PATH` (the beacon
sources) and `libpcsclite` (LEZ's wallet links it). Not built: the proven path.

## 4. The root importer (RFP-022 P.2)

`ImportRoot` attests the vault's slots 0 and 1 under one finalized record and writes `root(cid, n)`
once per leaf count. Run it on a fixed cadence (the design ties it to the hourly update), never in
response to a particular deposit ([`bridge.md`](../design/bridge.md) §5.4).

| Measured | Execution gas | Storage gas |
|---|---:|---:|
| `ImportRoot`, 8 leaves, synthetic vault storage (in-process harness, the deployed program) | 236,224 | 2,025 |
| on the v5 vault's own storage, 3 and 6 leaves | 282,103; 282,881 | — |
| under a Gloas record, with the block's RLP header (2 leaves) | 266,879 | 2,612 |
| on a live LEZ sequencer, stand-in beacon chain | 232,278 | 2,460 |
| on a live LEZ sequencer, Sepolia's real state: the live vault, one leaf (the frozen program; [`lez/live/inbound/README.md`](../../lez/live/inbound/README.md)) | 426,479 | 6,646 |

Sources: [`lez/BRIDGE-RESULTS.md`](../../lez/BRIDGE-RESULTS.md) §1, §2a, §8a;
[`lez/live/inbound/README.md`](../../lez/live/inbound/README.md). Under a mainnet state root an account
and a slot proof cost about 275k cycles in the attestation alone (Stage 4), so a real import should cost
roughly that plus one more slot proof (estimated, [`lez/BRIDGE-RESULTS.md`](../../lez/BRIDGE-RESULTS.md) §1).
**Amortised per deposit**: one import serves every deposit under its root, so the cost per deposit is the
import's cost divided by the deposits it newly covers (the measurement at the recommended cadence is a
milestone B4 deliverable). Failure: an import at a count already imported is refused (244, after the
attestation: 233,436 gas wasted); an import after `Sunset` is refused before it (242).

**The relayer imports** (`ferrata-relayer --import-roots`, §6.1 step 0; prototype). In the first round of each
`--import-every` period of Ethereum time (default 3,600 s: one import at most per period, whenever the deposits came)
it reads the configuration's newest record on LEZ (`instance(id)`'s finalized slot, then `header(id, slot)`), checks
that its Ethereum endpoint's block at the record's number has the recorded hash, reads the vault's slots 0 and 1 there
with `eth_getProof`, and, when the count is above the newest imported one, builds `ImportRoot` and dry-runs it with
the attestation and bridge programs' own functions (`ferrata_wallet::import`, the code `ferrata_bridge_module`'s
`import_root` runs) before sending it: an import they would refuse is not sent, so no gas is spent on it; one sent is
confirmed from `root(cid, n)`. A Gloas record (a block hash only) is waited on: the relayer does not fetch the
block's header yet. On the mini-app's devnet (anvil's own `eth_getProof`, the light client's record written by the
devnet) an import of 2 leaves cost 273,511–275,460 execution gas and 2,677–2,709 storage gas (§6.6; not yet run on a
LEZ sequencer).

## 5. The checkpoint prover (the return leg)

### 5.1 What it proves

Starting from the vault's `finalState`, the checkpoint program re-hashes every LEZ block since, collects
every non-reverted burn of the configuration into the burn tree, follows the channel's key-set changes,
and shows that `t` keys stand behind the tip, by rule (B) or (A) ([`bridge.md`](../design/bridge.md) §8).
It cannot leave out a burn: every block's id and link is checked.

**Keep the blocks you proved.** LEZ signs transactions with fresh randomness, so a prover must keep the
blocks it proved a candidate for: the finalisation (rule (A)) has to prove the same ones
([`bridge.md`](../design/bridge.md) §18.7).

### 5.2 Cycles and proof times

Executor (r0vm 3.0.5; user cycles are deterministic), `n = 4`, `t = 3`, 360 blocks = one hour at 10 s
([`checkpoint/RESULTS.md`](../../checkpoint/RESULTS.md) headline, §3; [`gpu-prover/RESULTS.md`](../../gpu-prover/RESULTS.md)):

| Input (rule (A) candidate) | User cycles | Segments | One NVIDIA L4 | Laptop CPU (16 threads) |
|---|---:|---:|---:|---:|
| one empty `T` + 3 support blocks (fixed part) | 3,705,001 | 4 | 14.0 s | 1,157.5 s quiet; 1,758.9 s loaded (measured) |
| idle hour | 5,992,503 | 7 | 24.1 s | ≈ 2,023 s (extrapolated, 289 s per segment) |
| hour with 5 private transactions | 8,821,992 | 12 | 41.4 s | ≈ 3,473 s (extrapolated) |
| hour with 50 private transactions | 37,865,667 | 60 | 219.3 s | ≈ 4.8 h (extrapolated) |
| `T` and 3 support blocks with 4 private transactions each | 224,848,717 | 232 | — | — |

- Marginal costs: 6,405 cycles per empty block; 2,684 cycles per KB of block data (one ~237 KB private
  transaction outside `T` and the support blocks: 637k cycles).
- One L4 proves an hour of 50 private transactions about 16 times faster than the hour lasts; GPU memory
  peaks at about 10.9 GiB whatever the segment count; host memory 0.76–1.08 GiB, against 9.85 GB for the
  CPU proof ([`gpu-prover/RESULTS.md`](../../gpu-prover/RESULTS.md), "CPU versus GPU").
- **Rule (B)** checks 1.69M cycles per attestor (two Ed25519 `verify_strict`), 5.1M at `t` = 3, 11.8M at
  `t` = 7, whatever the blocks hold; one proof per checkpoint. Idle hour at `n` = 4: 7.51M against rule
  (A)'s 5.98M, but (A) proves twice (derived per checkpoint: 20.1M against 7.5M). One real rule (B) proof:
  the idle hour, 9 segments, 31.9 s on one L4 ([`bridge.md`](../design/bridge.md) §18.5;
  [`checkpoint/RESULTS.md`](../../checkpoint/RESULTS.md) §4).
- **Groth16 wrap** (x86 only): 195.1–215.2 s on the laptop, Groth16 prover 7.3 GiB, seal 260 bytes; in the
  end-to-end run, recursion 18.7 s on 16 cores and the Groth16 prover 14 s
  ([`checkpoint/RESULTS.md`](../../checkpoint/RESULTS.md) headline; [`bridge.md`](../design/bridge.md) §18.7).
- **A backlog** costs the per-hour figure times the hours plus one fixed part, and can be split into
  segments of 180 blocks proven independently and in parallel, then verified by one checkpoint
  (composition, dev mode) ([`checkpoint/RESULTS.md`](../../checkpoint/RESULTS.md) §3, §5). A busy zone
  (every block full) costs about 56M cycles per counted support block under rule (A).

### 5.3 Vault gas per checkpoint

| | Foundry rules (today's mainnet), v5 vault, real verifier | Sepolia node prices, v3 vault |
|---|---:|---:|
| rule (A): `submitCandidate` (records a beacon) | 438,444 | 1,381,770 |
| rule (A): `recordBeacon`, at least `W` later | 77,937 | 262,063 |
| rule (A): `finalize` (second proof, echoing the beacon) | 457,965 | 1,183,452 |
| **rule (A) checkpoint** | **974,346** | **2,827,285** (derived sum) |
| rule (B): `submitCandidate` (no beacon) | 347,820 | not measured |
| rule (B): `finalizeAttested` after the wait (no proof) | 195,149 | not measured |
| **rule (B) checkpoint** | **542,969** | not measured |

Sources: [`vault/GAS.md`](../../vault/GAS.md), "v5 with the real verifier";
[`e2e/README.md`](../../e2e/README.md), "What the round trip costs on today's Sepolia" (each transaction priced
by Sepolia's node on a fork's state; first candidate and first checkpoint of a fresh v3 vault). One
checkpoint is paid per finalised LEZ state, not per burn. The **checkpoint fee**, a fixed amount per
token and denomination kept from each release, is credited to whoever finalised the root the release
uses (`finalize` or `finalizeAttested`) and withdrawn with `claimOwed`; it is how provers are paid
([`vault/README.md`](../../vault/README.md), "Fees (v5, D13)").

### 5.4 The sequence

Rule (A): submit the candidate; wait `W = Δ + (t − 1) × turnSeconds` (at least 3 h 16 min for three
sequencers with the design's defaults; 40 min with the testnet values 600 s + 2 × 900 s); someone
records a beacon; post its nonce on LEZ (`Echo`); prove the finalisation over blocks containing it; call
`finalize`. Rule (B): submit the candidate with the proof of `t` final-tier attestations; after `Δ`
(1 h by default) anyone calls `finalizeAttested`. A candidate cancelled by a watcher can be submitted
again and waits a full `W` again ([`vault/README.md`](../../vault/README.md), "LEZ checkpoints";
[`bridge.md`](../design/bridge.md) §9). The attestor beside each sequencer (`ferrata_attestor`) is
built as a program (`checkpoint/attestor/`, EVIDENCE rows 63–66: a real zone of four sequencers), with its core
in `checkpoint/crates/attestor-core`, and as a Logos module, `ferrata_attestor_module` (rows 94–95).
The relayer can take all of these steps itself: §5.5.

Rehearsed end to end: `e2e/sepolia-live.sh` and, on `sepolia-cloud`, `e2e/sepolia-cloud.sh` (deployment,
deposits, candidate, the 40-min wait, beacon, the finalisation proven on a GPU during the run, the release
delay, releases); its fork rehearsal reached ALL CHECKS PASSED with 16 transactions. A real run takes
about an hour and three quarters plus the wait for a GPU ([`e2e/README.md`](../../e2e/README.md), "Running it in
the cloud").

### 5.5 The relayer as the prover, with a collector beside it

`ferrata-relayer` (or `ferrata_relayer_module`) proves checkpoints when it is given the vault's checkpoint program and
`r0vm`. What it proves comes from a collector: on a rule (A) vault, `ferrata_attestor_module`'s second loop. The two
talk through the relayer's state directory only, so they may run in one Logos Core or in two on one machine.

1. The relayer finds burns the vault has not counted and writes `<state>/needs-checkpoint.json`.
2. The collector reads what is new: the channel's inscriptions from your own Logos Blockchain node, the zone's blocks
   from LEZ's JSON-RPC, each checked against the hash its inscription names. It builds the checkpoint program's input,
   runs the rule on it natively, and puts a `checkpoint-input` job into the relayer's inbox.
3. The relayer asks the vault first (nothing is proven for a checkpoint it would refuse), proves the input with `r0vm`
   as its child process, wraps the receipt and sends `submitCandidate`.
4. After the wait W it records a beacon if the vault has none from after the wait, sends the beacon's `Echo` on LEZ
   from `--lez-account` unless the zone has it, and writes `<state>/needs-finalization.json`. The collector answers with
   the second input, over blocks that hold the `Echo`; the relayer proves it and sends `finalize`.

Options of the relayer, beside those of §6.2:

- `--checkpoint-program FILE`: the program's RISC Zero binary (`checkpoint_lez040.bin` for a rule (A) vault of a LEZ
  v0.4.x zone). The start is refused if its image id is not the vault's `checkpointImageId`.
- `--r0vm FILE`: `r0vm` of the release the vault's verifier takes. A build with GPU support proves on the GPU.
- `--wrap-command FILE`: the Groth16 prover (§6.5); required.
- `--prove-threads N` and `--prove-nice N` (default 10): what the proof may take from the machine's other programs.
- `--lez-account` and a zone (`--sequencer`, or `--lez-core` for the module): required on a rule (A) vault.

The proof runs beside the relayer's rounds: jobs, releases and fees go on meanwhile. A receipt is kept in
`<state>/prove/` until its transaction is booked, so a restart does not prove again. The collector, in the module:

```sh
logosctl call ferrata_attestor_module collector_start @collector.json
# {"relayer_state":"STATE","work_dir":"WORK","node":"http://127.0.0.1:NODE-API-PORT","lez":"LEZ-RPC-URL",
#  "params_file":"params-A.json","identity_file":"identity.json","prover":"0xRELAYER-ADDRESS"}
logosctl call ferrata_attestor_module collector_status   # its rounds, what the last one did, the last job
logosctl call ferrata_attestor_module collector_stop     # ends after the round in hand
```

`params_file` and `identity_file` are the vault's deployment files (the public testnet's:
[`e2e/runs/testnet041-bridge-1/params/`](../../e2e/runs/testnet041-bridge-1/params/)). The node must be synced from before
the vault's start: the collector reads the channel's whole history from there once, then only what is new. If the
channel's configuration changed since, the collector stops at the change and names it; it goes on only once you accept
that change in `config_seen`, and only if the change keeps the vault's keys. By hand, the same inputs come from
`ferrata_rule_a` (`checkpoint/attestor`). On a rule (B) vault the job is written from `collect`'s output:
`{"kind":"checkpoint-input","input":"0x…","journal":"0x…"}`.

## 6. The relayer and the wrapper

### 6.1 What `ferrata-relayer` does

`ferrata-relayer` (the daemon in `cli/src/relayerd.rs`, the binary `cli/src/bin/relayer.rs`, its checks in
`cli/src/relayer.rs`; prototype, unaudited; the same code runs as the Logos module `ferrata_relayer_module`,
[`modules/README.md`](../../modules/README.md)) runs one round every `--poll-secs` (default 12 s, one Ethereum slot):

0. **Root imports** (with `--import-roots` and the LEZ side): §4. At most one `ImportRoot` per `--import-every`
   period, tried from the period's first round until it is sent or there is nothing to import; the period done is
   kept in `<state>/root-import.json`, so a restart does not import twice in it.
1. **Inbox.** Each `<inbox>/*.json` job is checked, then sent; the file moves to `<state>/done/` or
   `<state>/refused/` and one JSON line on stdout says what happened and why. A job that fails for a
   temporary reason (the root not final yet, the release delay, a freeze, a cap, the endpoint unreachable)
   stays in the inbox and is retried every round (`job-deferred`) until it is older than `--max-job-age`
   (default 7 days). Jobs:
   `{"kind":"release","journal":"0x…","seal":"0x…"}` from a holder who opts in (the release journal
   and its Groth16 seal), `{"kind":"release-succinct","receipt":{…}}` from a holder who cannot wrap (the
   succinct receipt; the relayer wraps it, §6.5), `{"kind":"checkpoint","journal":"0x…","seal":"0x…"}` from a checkpoint
   prover (§5.4), `{"kind":"checkpoint-input","input":"0x…","journal":"0x…"}` from a collector, which the relayer proves
   itself (§5.5), `{"kind":"gas-drop","receipt":{…}}` from a claimant (§6.4).
2. **Candidates.** Every live candidate on the vault, anyone's, is rebuilt from its `CandidateSubmitted`
   event and the vault's `nMin`/`tMin`, checked against the journal digest the vault stored, and finalised
   with `finalizeAttested` once its wait W has passed (rule (B); anyone may finalise, the checkpoint fee
   goes to the candidate's submitter). On a rule (A) vault the finalisation is a second proof: with
   `--checkpoint-program`, a zone and `--lez-account` the relayer makes it (§5.5); without them it leaves it to others.
3. **Fees.** Whatever the vault credited the relayer (`owed`: every checkpoint fee, and a relay fee whose
   push failed) is withdrawn with `claimOwed`, for ETH and every token it released.
4. **Burns** (with `--sequencer`): the configuration's burns on LEZ past the newest accepted burn count; if
   there are any and no live candidate, `<state>/needs-checkpoint.json` asks for a checkpoint. It comes back as a job:
   the input, from a collector (§5.5), or the finished proof, from a separate prover (`relayer::checkpoint_needed`;
   tested against the harness zone: 11 burns and none accepted ask for one, none once they are accepted).

**Protocol fees on LEZ** (RFP-022 F.13, [ADR 0048](../decisions/0048-protocol-fees-minted-on-lez.md); prototype).
`ferrata-relayer … collect-fees [--token ADDR] [--limit N] [--record-slot S]` (one shot, with `--sequencer` or
`--lez-devnet` and `--bridge-account`): under the newest record of the configuration's light-client instance, or the
record at slot `S` (its block checked against the Ethereum endpoint, as for a root import; with an inbound depth
(`SetDepth`) the record must lie that many slots behind the newest one the configuration's clock has read, as for an
import, and the newest never does, so name an earlier one), it reads the vault's `lezFees(token)` with `eth_getProof`, dry-runs the
bridge program's `CollectFees` natively (the attestation program's evaluation, `check_lez_fees`, `FeesState::accrue`
against `fees(cid, token)` as the zone holds it) and sends it from the relayer's LEZ account: the program mints the
part of that total it has not minted yet (at most `--limit`, to stay within the token's mint bucket), in the wrapped
token, to the configuration's fee recipient. Anyone may send it; it mints only to that recipient and names no user's
transaction. It logs `lez-fees-collected` (the record, the block, the vault's total, what was minted before and now, the
transaction, the fee recipient's holding before and after), `lez-fee-collection-waiting` (no record yet, or the total
under the newest record is minted already, or the record is not deep enough, or mints of the token or of the whole
configuration are frozen, or a mint bucket, the token's or the configuration's, is below the amount as the zone holds it
now: nothing sent) or
`lez-fee-collection-unconfirmed`; it refuses before building anything on a zone that runs B1's program (no
`CollectFees`) or for a token the configuration has not registered, and before sending a `--limit` that is not a whole
number of the token's LEZ unit. The count and the vault's total are 256-bit (a token's fees over a deployment's life are
not bounded by 2^128); each collection mints at most 2^128 − 1. Not run end to end: it needs a record whose block an Ethereum endpoint serves (Sepolia's, for example), and the
rehearsal's stand-in chain has none (anvil's fork mode writes a zero state root, which the stand-in replaces, so its
records name blocks no endpoint has); there the operator's `crown-driver collect-fees` sends the same `CollectFees` from a
capture's storage proof (`e2e/f13/hook.sh`, on a local LEZ v0.4.0-rc3 sequencer). Its builder is tested
(`ferrata_wallet::fees`), and its planner's refusals and waits before Ethereum is read and its reading of the fee
total's storage proof (`cargo test --lib relayer`: `a_fee_collection_is_refused_or_waits_before_ethereum_is_read`,
`the_fee_total_proof_is_read_by_its_key`); the planner shares the root import's record and block checks.

Logs are one JSON object per line (`start`, `root-imported`, `root-import-waiting`, `root-import-refused`,
`root-import-failed`, `root-import-closed`, `job-done`, `job-refused`, `candidate-waiting`, `finalized`,
`fees-collected`, `checkpoint-needed`, `checkpoint-proving`, `beacon-recorded`, `echo-sent`, `echo-pending`,
`echo-failed`, `finalization-needed`, `job-deferred`, `gas-drop-given-up`, `round-failed`, `stop`, and the
`inflight-*` lines of a transaction resolved after a restart). The state directory is all it keeps between rounds:
the drop book (`drops.json`), the in-flight records, the done and refused jobs. SIGTERM or SIGINT stops it after the
round in progress (a `stop` line names the signal), so a service manager can restart it at will. A gas drop is
journaled in `drops.json` before its credit is sent (the drop account's private nonce with it): a credit that failed
or was interrupted is sent again by the daemon itself after `--drop-wait`, built only on that recorded state, so LEZ
applies at most one credit per `N`. **Never edit or remove an unsettled entry of `drops.json` by hand**: a credit may
still be on its way, and a drop recorded again can pay twice. The drop account (`--drop-from-private`) must spend for
drops only (the journal reads its nonce): fund it, never send from it. One case the journal cannot tell apart: a credit
of a drop already given up (the deposit claimed without it, or `--drop-max-sends` credits sent) that a sequencer still
holds and applies later moves the drop account as the next drop's own credit would, so that next drop is booked applied
while its own credit is refused (the same state); its `N` then counts as served, and that claimant gets nothing more
from this relayer: the claim must name another relayer or pay its fee itself (`ferrata claim --no-gas-drop`). A give-up
waits `--drop-wait` after the last send to make this unlikely (not one forced by `--max-job-age`). The cost is bounded:
one drop of the relayer's money on a one-time account that may no longer need it, and one claimant without this
relayer's drop; no user's funds.

### 6.2 Starting a relayer

```sh
cd cli && cargo build --release --bin ferrata-relayer      # LEZ's toolchain as for the CLI (cli/README.md)
target/release/ferrata-relayer \
  --eth-rpc "$SEPOLIA_RPC" --vault 0x… --chain-id 11155111 --from-block <the vault's deployment block> \
  --keystore relayer.json --password-file relayer.pass \
  --state /var/lib/ferrata-relayer \
  run --inbox /var/lib/ferrata-relayer/inbox
target/release/ferrata-relayer --eth-rpc … --vault 0x… --chain-id 11155111 --keystore … --password-file … status
```

For gas drops and the burn watch add the LEZ side: `--sequencer <url> --seed <the relayer's own seed file>
--lez-wallet <dir> --lez-password-file <file> --bridge-account <program id> --lez-account <its public
account: pays its root imports' fees, is named in gas-drop receipts and paid the claims' relay fee> --gasdrop-image-id
0x… --drop-amount <native LEZ per drop>` (and, as needed, `--drop-from-private <n>` for the private account the drops'
credits come from, `/0` by default, `--drop-wait <s>` before a credit not applied
is sent again, 120 s, and `--drop-max-sends <n>` before a drop is given up, 5; under RISC Zero's dev mode gas drops run
only with `--accept-dev-mode-receipts` and a sequencer at a loopback address, a local devnet). A drop is booked applied
only from its own credit's transaction on LEZ (`getTransaction`), not from the drop account's nonce alone: a late credit
of a drop given up is booked to that drop and the next drop is sent again on the new state, and a move no transaction
explains is logged `gas-drop-unattributed` and not booked. The Ethereum
account needs gas money only; it is paid relay fees by the releases that name it and checkpoint fees through
`owed`. `--accept-unpaid` also submits releases that pay no relay fee (off by default).

Its spending limits (internal review C-3, C-7, C-8): `--chain-id` is required and read again before every send, and the
transaction is signed for it; `--state` belongs to the chain, vault and account of its first start (`identity.json`); a
new one of any needs a fresh directory, and a directory from before that binding with a transaction in flight is started
once with `--adopt-state`, if this is the chain, vault and account that wrote it. `--max-gas` (1,000,000) refuses a
release whose padded estimate is above it (its recipient is called with the gas left; checkpoint and fee calls are not
bounded). Each plain send is signed with the fee fields the relayer estimated, its `maxFeePerGas` lowered to
`--max-fee-per-gas` (100 gwei) when above it; it waits while the base fee and the priority fee alone are above it. With
`--profit-margin-bps N` (off by default: the deployed relay fees, 0.2% of a denomination, do not cover a release's gas
at ordinary prices) a release must pay at least its gas limit x that `maxFeePerGas`, plus N basis points; one that does
not at the current price waits in the inbox, tried each round until `--max-job-age`, and a release paying its fee in an
ERC-20 is relayed only with that token's value, `--token-wei-per-unit TOKEN=WEI[/UNITS]` (wei per UNITS base units, your
own static rate; repeat per token). A plain-path transaction still pending after `--replace-after` (180 s) is sent again
at its nonce with both fees 12.5% higher, within `--max-fee-per-gas`, even when a release's fee no longer covers it
(logged `atALoss`; refusing it held every later duty). Every request to the endpoint fails after `--rpc-timeout` (30 s)
and is retried as any failure of the endpoint's is; the receipt wait and the start-up are bounded in all by
`--receipt-timeout` and `--startup-wait`, so an endpoint that takes a request and never answers holds no round. A job
is booked (moved to `done/`) once its transaction is `--confirmations` deep (3 blocks, its own counted; 1 on a local
anvil, known by chain id 31337 or its client version): until then its record stays in flight and nothing else is sent,
its job stays in the inbox however old it is, and a transaction a reorganisation removes is sent again at its nonce, or
found done on the vault. Through `--send-via logos` the request names the fee fields priced as above (`maxFeePerGas`
within `--max-fee-per-gas`, the one the profitability check uses), which `tx_sender_module` signs at; a lost release
sent again there, its nonce pinned, names at least 12.5% above the fields last asked for (the module refuses less). `--wrap-command <prover>` makes it wrap succinct receipts (§6.5); jobs must be written
atomically (write `x.json.tmp`, then rename it to `x.json`: the daemon reads only `*.json`). `--unlocked <address>` lets
a local anvil sign (tests and rehearsals only; refused unless the endpoint answers `anvil_nodeInfo`).

Root imports: add `--import-roots` (with the LEZ side above; `--import-every <seconds>`, default 3600, 0 for every
round). `--lez-devnet http://127.0.0.1:<port>/rpc` reaches the mini-app devnet's zone instead of a sequencer (tests
only: the devnet signs and settles). Inside Logos Core the module takes the same arguments:
`logosctl call ferrata_relayer_module start @request.json` with `{"args": [...]}`, then `status` and `stop`
([`modules/README.md`](../../modules/README.md); built without LEZ's wallet, so `--sequencer` is the binary's only).

### 6.3 What it holds, and what it refuses

It holds its own keys and nothing of a user's: a release job is what the vault call publishes anyway
(never `sOut`, `r`, the burn index or a seed: the holder proves, any wrapper wraps), a checkpoint job is
public, a gas-drop receipt shows `N`, a root, a one-time address and the relayer. Before spending gas it
refuses a job for another vault, chain or configuration; a release whose proof names another relayer
(only that one can be paid, and the proof cannot be changed); an unpaid release (by default); a used
nullifier; a checkpoint not built on the vault's final state, or already a candidate. Everything else the
vault would refuse (root not accepted, delay, fee, caps, freezes, the proof) is caught by an `eth_call`
before signing and reported with the vault's error. Whatever a relayer sends anyway, the vault refuses:
on the Sepolia fork below, a forged checkpoint root and releases with the relayer, the recipient or the
fee changed were all refused by RISC Zero's verifier (`VerificationFailed`, `0x439cc0cd`), and a replay by
`NullifierAlreadyUsed`.

### 6.4 The gas drop (bridge.md §6; v3 D13)

A first private claim needs native LEZ for its fee. The claimant proves the **gas-drop receipt**
(`bridge/guests/src/bin/gasdrop.rs`, statement `ferrata_bridge_core::gasdrop`): the claim statement over
its deposit under an imported root, with the journal `DROP_DOMAIN ‖ root ‖ evmChainId ‖ vault ‖ N ‖
oneTimeAddress ‖ relayer` (212 bytes), so the receipt cannot be replayed to another relayer or redirected
to another address. The relayer verifies it against the gas-drop image id (fake receipts verify only in
RISC Zero's dev mode), checks that the receipt names it and its configuration, that the root is one LEZ
imported (recomputed from the vault's verified deposit list at each imported leaf count), that `N` is not
claimed on LEZ and has not had a drop from it (`drops.json`, kept across restarts), then sends one native
credit sealed to the one-time private account (the claimant hands over that account's public keys with the receipt;
the claim sweeps the credit into its fee payer in the same proof), journaled as §6.1 says: resent after `--drop-wait`
on the same recorded state if it does not apply, given up after `--drop-max-sends` credits or once the deposit is
claimed without it. The claim names
the relayer and mints it the token's relay fee. It learns a time, the one-time address and `N` (the claim
publishes `N`), never which deposit, its depositor or amount.

Measured (build box, CPU, 16 cores): 76,230 user cycles for every one of 16 random witnesses (one count),
a real succinct proof in 14.6 s and 14.9 s, 584,106 bytes as JSON; image id at this branch's build path
`0xe10554850874c952eae7a7a939cc832be97bcd9f4426214269360d736ce0d207` (path-dependent; rebuild and record it
for a deployment).

The sealed variant, a credit to a fresh one-time private account that the private claim sweeps and pays its fee
from, ran on LEZ v0.4.0-rc3 with real proofs (M0 check 2, EVIDENCE row 124: a claimant with no native LEZ; the
relayer's check made offline with `ferrata-gasdrop relay`). The daemon's own drop, the sealed credit and its sweep
inside the private claim included, ran on LEZ v0.4.0-rc1's own sequencer (`e2e/runs/seqnet-robust-1/` to `-4/`,
dev-mode proofs; the in-process harness does not model LEZ's native token program, so its tests' credit is a
stand-in). The mini-app's private claim and burn ask the network's relayer as the `ferrata` tool does
(`ferrata_bridge_module`'s `gas_drop`, through its chain service): on LEZ v0.4.1's sequencer with real proofs, the
claim's fee paid by the drop's one-time account and the burn's by what it left (EVIDENCE row 345). Not built: the gas
drop for burns, and a handover of the job to a relayer other than through a shared inbox directory.

### 6.5 Wrapping

A release needs a Groth16 seal; RISC Zero's prover image runs only on x86 (Docker, about 7.3 GiB, 77.5–79.9 s
on the laptop for a release; 55–93 s on the build box). Any relayer can wrap a user's succinct receipt and
learns only what the release publishes ([`bridge.md`](../design/bridge.md) §12.3, §18.2). With
`--wrap-command <prover>` the daemon takes `release-succinct` jobs: it checks the release as for a sealed job
(before any work), verifies the receipt against the vault's `releaseImageId`, runs identity_p254 through
r0vm, calls `<prover> <input.json> <proof.json>` (RISC Zero's prover image, e.g. `docker run` of
`risczero/risc0-groth16-prover:v2025-04-03.1` as risc0-groth16 3.0.5 starts it, or a remote prover such as the
build box's `groth16_wrap` function), builds the Groth16 receipt as risc0's `succinct_to_groth16` does,
verifies it, and sends the release. Measured on the build box: 18.6 s from the succinct receipt to the seal
with the prover stood in by the proof it had produced on Modal (15 s there), identity_p254 21.1 s on its own.

### 6.6 Tested, and the numbers

- `cli/tests/relayer.sh` on the build box: (0) the library's unit tests (the recorded crown checkpoint journal
  decoded and re-encoded byte for byte, the burn watch, which failures are retried, imported roots); (1) the
  gas-drop checks on a real receipt (one drop per `N`;
  another relayer, another configuration, an unimported root, a claimed deposit, another image id and a
  changed journal refused, also after a restart); (2) **the daemon on an anvil fork of Sepolia** at the
  block before `crown-live-1`'s `submitCandidate`, with that run's real checkpoint and release proofs:
  candidate 375,281 gas, `finalizeAttested` 218,385 after W = 3,600 s, releases 358,908 and 393,108, the
  checkpoint fees (2 × 10¹² wei) collected with `claimOwed` (the same transactions and gas in every run); a
  new real release proof of the same burn naming a relayer with the registered fee, handed to the daemon as a
  succinct receipt, wrapped by it and sent as that relayer (407,052 gas, 2 × 10¹² wei received), its copy
  naming another relayer refused; `status`, and a
  daemon without a round limit stopped cleanly by SIGTERM;
  the early release deferred and released once the root was final; a second candidate, another relayer's
  daemon, an unpaid release and a replay refused ([`e2e/runs/relayer-fork/`](../../e2e/runs/relayer-fork/results.json));
  (3) **the LEZ harness** (`cli/tests/e2e.rs` with `FERRATA_GASDROP_ELF`): a real gas-drop receipt for a
  vault deposit checked against the zone's imported roots and nullifiers, the claim naming the relayer
  (relay fee 10¹⁶ wei minted to it on LEZ), the receipt refused afterwards as claimed, the burn watch on the
  zone's 11 burns, and a release that pays the relayer 10¹⁴ wei (134,973–134,985 gas with the mock
  verifier), its redirected copy refused ([`e2e/runs/relayer-harness/`](../../e2e/runs/relayer-harness/test.log)).
- `modules/scripts/relayer-e2e.sh` (13 November, build box; [`modules/results/relayer-2026-11-13/`](../../modules/results/relayer-2026-11-13/README.md)),
  with the binary and with `ferrata_relayer_module` in a headless Logos Core (dev and portable builds): (2) above
  through the module, the same transactions and gas; and **root imports on the mini-app's devnet** (the light
  client's record of anvil's own block written by the devnet, the proofs anvil's `eth_getProof`): waiting without a
  light client, n = 2 imported (273,511–275,460 execution gas) and byte for byte `ferrata_bridge_module`'s
  `import_root` for the same record, nothing sent when up to date, a record the proofs do not match refused before
  sending (code 110, the bridge module's for it), n = 3, the hourly cadence (no import within the hour, n = 4 in the
  next), a clean stop on SIGTERM; also through the module installed from the local catalog.
- Release gas on the v5 vault with the real verifier: 373,657 (ETH) and 403,523 (ERC-20 with the relayer's
  fee) on Foundry's rules; 619,477 and 648,447 on Sepolia's node prices, v3 vault
  ([`vault/GAS.md`](../../vault/GAS.md); [`e2e/README.md`](../../e2e/README.md)).

## 7. Watchers (`monitor`)

Up to three hot addresses, set by the admin's proposal and applied 14 days later. Each watcher runs its
own Logos Blockchain, LEZ and Ethereum nodes ([`bridge.md`](../design/bridge.md) §14;
[`vault/README.md`](../../vault/README.md), "Roles"). The program is [`monitor/`](../../monitor/README.md):
one process per watcher key, following one vault. It is **built**, and rehearsed on a local chain and on a fork of
Sepolia at the live v5 vault. It has not run with its transactions on a public network.

What a watcher can do:

- **Cancel** a pending candidate (`cancelCandidate`; 37,438 gas in the vault's Foundry table; 41,477
  in `monitor`'s own transactions on anvil, base cost included). `monitor` does this when:
  - the tip conflicts with its nodes' final tier;
  - `n` or `t` is not the live key set's at the tip (D13);
  - a checkpoint field differs from its node's own computation;
  - under rule (B), the tip is not already final when the candidate is submitted (it allows its own
    node `--b-lag-grace`, 300 s);
  - under rule (A), the tip is not final by `submittedAt + Δ_g`.

  `monitor` always cancels before the deadline minus `--margin`.
- **Pause** checkpoints until 12 h from now (`pauseCheckpoints`, 47,260 gas). `monitor` does this
  when a cancelled state is submitted again (D11), and, under rule (A), when its nodes' final tier has
  not advanced for `--stall-pause-after`, which should be set to `(t − 1) × turnSeconds + S/2` (D4). A
  watcher cannot lift a pause or shorten a freeze; the persistent case is raised to the freeze
  authority, which decides on the checkpoint freeze.
- Nothing else: watchers cannot freeze anything else, revoke, retire or move funds. A wrong checkpoint
  that was finalised while no watcher acted raises `finalized-wrong`, with `revokeFrom(index)` and its
  deadline, for the freeze authority's multisig. A `monitor` holding the freeze authority's key, as on
  a testnet, revokes it itself.
- Gas from [`vault/GAS.md`](../../vault/GAS.md) (v5, mock-verifier table; these calls verify no proof)
  and [`monitor/README.md`](../../monitor/README.md) (receipts on anvil).

Running it:
- **Node view.** `monitor` reads its nodes through a node view, a JSON document per poll: the final
  tier, the channel's key sets, and optionally the checkpoint fields at a tip and the attestors'
  published final-tier messages. A file or a command supplies it; `--node` can be given once per
  node, and all nodes must agree. `monitor node-view` builds the view from a LEZ sequencer's block
  record. A client that reads the sequencer's RPC directly is not built.
- **Key.** The watcher key comes from the environment (`--key-env`) or a keystore, never from the
  command line.
- **Alerts.** Alerts are JSON lines, written to a log and passed to an operator command (a pager).
- **Restarts.** The state file is rewritten atomically, and a restart rescans the vault's events and
  re-reads every pending candidate before acting. A lost state file costs a rescan, never a missed
  cancellation. One process per state file is enforced by an OS lock. A stuck transaction times out,
  and the next poll retries.
- **Rehearsal.** `monitor/tests/anvil-e2e.sh`, on a local anvil chain, makes 46 checks:
  - an honest candidate passes untouched;
  - wrong ones are cancelled in time;
  - a monitor killed mid-window and restarted still cancels, 3,000 s before the deadline;
  - a lost state file is recovered from the chain;
  - a revocation by the freeze authority's monitor, the persistent-candidate pause, the rule (A)
    cases, a corrupted attestor's final-tier message flagged, a failed cancellation (no gas
    money) retried at the next poll, a clean SIGTERM shutdown, and two node views of which one forked.
  `monitor/tests/fork-live-vault.sh` runs on an anvil fork of Sepolia at the live v5 vault (8 checks):
  - the monitor follows the vault's own history and audits the round trip's checkpoint and its real
    attestation as good;
  - on the fork it cancels a forged candidate 3,599 s before its deadline and leaves an honest one.

A watcher that lies can only delay finalisation until the admin replaces it. One that stops lets a bad
candidate through: under rule (B) the release delay and revocation still catch it; under rule (A),
outside its conditions, funds can be lost ([`bridge.md`](../design/bridge.md) §11.8, §14;
[`docs/trust.md`](../trust.md)). Not built:
- a client for the LEZ RPC and the Logos Blockchain node's channel answer;
- the node-side computation of the checkpoint fields;
- fee bumping;
- a run against a public network.

`ferrata_monitor_module` runs the same daemon inside a headless Logos Core (EVIDENCE row 96).

## 8. Keys

| Key | Held by | Can | Kept |
|---|---|---|---|
| LEZ fee payer | updater, importer, relayer | pay LEZ gas | hot; holds only gas money |
| Ethereum sender | checkpoint prover, relayer | pay Ethereum gas; receives checkpoint and relay fees through `owed` | hot |
| Watcher key | each watcher | cancel candidates, pause 12 h | hot by design |
| Attestation key (rule (B)) | each sequencer's attestor, certified once by its channel key | sign the node's final tip for this deployment | beside the sequencer; the channel key never signs bridge data |
| Admin, freeze authority | multisigs | the bounded powers of the deployer guide | cold |
| Deployment key | the deployer | nothing after deployment | throwaway on testnets; never on a command line (Foundry keystore variables) |

Sources: [`bridge.md`](../design/bridge.md) §8.3, §14; [`vault/README.md`](../../vault/README.md),
"Roles", "Deployment (v5)". An updater needs no Ethereum key and no standing on Ethereum
([`attestation.md`](../design/attestation.md) §9).

## 9. Off-chain resources (P.6)

| Component | CPU | Memory | Time | Source |
|---|---|---|---|---|
| Updater daemon (`ferrata-updater`, sequencer backend), public path, gates G2–G5 on a LEZ v0.4.0-rc1 zone | 0.043–0.092 of one core per daemon | 57.3–57.8 MiB peak, 33–38 MiB median resident | beacon API 10.3–10.4 MB per honest daemon (G2); sequencer RPC 0.57–2.07 MB up, 7.4–19.6 MB down per daemon; updates replayed 81 to 122 times faster than the lab recorded them, so no per-day figure | [`perf-gate-sequencer.md`](../../lez/results/perf-gate-sequencer.md); [`performance.md`](../performance.md) P.6 |
| Updater, proven path (one private transaction per update, this tree's program) | 16 CPUs for 1,673.6 s per update (9,049,362 user cycles) | 9.21 GiB peak | 49.5 s on one L4, 54 min on a laptop CPU (both the earlier image) | [`perf-proofs.md`](../../lez/results/perf-proofs.md); [`lez/RESULTS.md`](../../lez/RESULTS.md) §9 |
| Checkpoint prover | GPU advised | ~10.9 GiB GPU, ≤ 1.08 GiB host | 24.1 s per idle hour, 219.3 s per busy hour on one L4 | [`gpu-prover/RESULTS.md`](../../gpu-prover/RESULTS.md) |
| Groth16 wrap | x86 | ~7.3 GiB | 195–215 s per checkpoint seal, 78–80 s per release seal (laptop) | [`checkpoint/RESULTS.md`](../../checkpoint/RESULTS.md); [`bridge.md`](../design/bridge.md) §18.2 |
| The whole lab zone (sequencer, node, driver) | 2 physical cores requested | state 20–31 MB compressed per generation, growing with write-ahead logs | a session 83–142 s over 85 sessions; 0.08 USD a day at a two-hour cadence | [`lez/lab/README.md`](../../lez/lab/README.md) |
| **the updater as a Logos module** (`ferrata_updater_module` in a headless Logos Core, sequencer backend, its light-client sources through `beacon_api_module`), on a LEZ v0.4.0-rc3 network we run, 90 min | **0.040 of one core** after its start (216.7 CPU s in 5,391.5 s, 15 jobs); its start, the follower from the network's genesis: 492.9 CPU s in 531.4 s | **148.1 MiB median, 270.9 MiB peak** (its host process with the executor it starts) | the network's RPC 22.1 MB an hour down, 1.5 up (it applies every block of the network), 5.2 MB an hour from each of the two light-client providers (uncompressed, TLS not counted); each transaction final 15.1–26.8 s after sent | measured (`modules/results/live-testnet-2026-11-23/`, session 1) |
| the same with an execution source through `eth_rpc_module`, reaching the network directly, 46 min | 0.031 of one core after its start (84.1 CPU s in 2,734.9 s, 8 jobs); its start from session 1's state 345.6 CPU s in 525.9 s; 165.1 MiB median, 296.3 MiB peak | | the execution checks through `eth_rpc_module`: 16 requests, 3,512 B up, 225,915 B down | measured (same record, session 2) |
| `ferrata attest` (cli/, release), on the network | `status` from a new state (following the network from genesis, about 4,190 blocks) 1,259.6 s wall, 827.6 CPU s, 137.1 MiB peak; with its state kept 44.1 s; `config` 1.3 s; an attestation 28.5 s as a dry run, 23.2 s sent (until final); a finality update 1.6 s as a dry run, 70.0 s sent (three steps) | | | measured (same record, session 2) |
| `ferrata_attest_module` | 0.0002 of a core (its calls 0.07–5.31 s: `verify_checkpoint` 5.31 s, `fetch_log_proof` through `eth_rpc_module` 1.16 s) | its host process 58.7 MiB resident (shared pages counted) | | measured (session 1) |
| attest-monitor (the §8 `monitor`), polling every 60 s; Logos Core itself | attest-monitor 0.0033 of a core (18.0 CPU s in 5,391.5 s); Logos Core's daemon 0.0001 | attest-monitor 22.2 MiB peak, 4.2 MiB median; Logos Core's daemon 58.2 MiB; each module host process 57–60 MiB resident, shared pages counted in each | attest-monitor 0.15 MB an hour from the network, 0.14 and 0.17 MB from its two providers | measured (session 1) |
| `monitor` and the relayer as Logos modules (`ferrata_monitor_module`, `ferrata_relayer_module` in one headless Logos Core), the same anvil run | monitor 0.33 CPU s in 1,278.5 s (0.0003 of a core); relayer 0.70 (0.0005) | 66.4 and 73.9 MiB resident (each host process, shared pages counted; about 57 MiB of it a host process's own) | JSON-RPC 86,279 / 254,039 B and 411,356 / 983,811 B, the binaries' to within 1% | measured (`modules/results/live-testnet-2026-11-23/`, `bench/perf/daemons-anvil-modules.sh`) |

Measured as binaries: the updater (above), and the bridge's `monitor` and relayer
([`perf-daemons.md`](../../lez/results/perf-daemons.md)); earlier, the watchers' daemon at 34,216 kB resident at its kill and a
two-poll run with a full rescan in 1.04 s ([`monitor/README.md`](../../monitor/README.md)). As Logos modules, and
`ferrata attest` with its module and attest-monitor on a network: the rows above ([`performance.md`](../performance.md)
P.6).

## 10. Failure modes and recovery

| Failure | Effect | What to do | Source |
|---|---|---|---|
| Beacon or execution RPC unreachable | nothing sent | the next session fetches again and continues from what the chain holds; a session that cannot finish changes nothing it cannot redo | [`lez/lab/README.md`](../../lez/lab/README.md), "The two instances" |
| Sequencer or node restart | — | the zone survives being stopped (the lab restarted it after 54 min); start the sequencer so that its blocks fall 1–6 s after a Bedrock epoch second | [`lez/lab/README.md`](../../lez/lab/README.md), "Survival" |
| Transaction outside its LEZ validity window | charged the **whole declared gas limit** | declare tight limits (the lab: 4.8M per job step) | [`attestation.md`](../design/attestation.md) §4.4 |
| Duplicate update step | 2.2M wasted (first step) | deferral (§3.4) | [`attestation.md`](../design/attestation.md) §4.4 |
| Ethereum finalizes nothing for a whole period | the instance stops safely and must be replaced from a fresh checkpoint (a new trust decision) | consumers move under the replacement recipe | [`attestation.md`](../design/attestation.md) §4.1; [`consumer-guide.md`](consumer-guide.md) §9 |
| Instance past its weak-subjectivity bound | the store refuses every update (53); the instance is replaced from a fresh checkpoint under a new root id (the bound: EVIDENCE rows 69, 70) | — | [`attestation.md`](../design/attestation.md) §4.6 |
| A job whose final step fails | stays unapplied; clean-up **not built** | start a new job | [`attestation.md`](../design/attestation.md) §4.5 |
| Prover backlog | larger proofs | split into 180-block segments proven in parallel | [`checkpoint/RESULTS.md`](../../checkpoint/RESULTS.md) §3 |
| Candidate cancelled | one more wait | submit again; it waits a full `W` | [`vault/README.md`](../../vault/README.md) |
| Silent sequencers | rule (B) needs `t` live keys; rule (A) `t + 1`, so one silent key stalls (A) for `n ≤ 5` | — | [`bridge.md`](../design/bridge.md) §9, §20 |
| A wrong checkpoint not revoked within the revocation window (`revokeWindow`, 7 days by the design's default) | the vault halts for good: no honest checkpoint can follow it | revoke within the window (freeze authority) | [`bridge.md`](../design/bridge.md) §20 |
| Verifier stop tripped (RISC Zero's proof of unsoundness) | no more releases or refunds | — | [`vault/README.md`](../../vault/README.md), "Verifier and stop" |
| A RISC Zero advisory against the pinned verifier with no proof of exploit (as on 11 November 2026) | the stop does not trip; forged checkpoints and releases can be accepted | the freeze authority freezes releases and checkpoints at once; the admin sets the deposit cap to zero and the release cap to its floor (zero only where `releaseCapFloor` is zero, as on the Sepolia testnet vaults); then retire the vault and deploy a new one | [security note](../security/risc0-groth16-advisory-2026-11-21/README.md) |
| Ethereum gas mispriced (Glamsterdam state gas) | out-of-gas | take every limit from the node's estimate × 1.25 | [`deployer-guide.md`](deployer-guide.md) §4.1 |

**The bridge's third-party components (RFP-022 R.9).** For each component a third party is expected to run on the
bridge's side (the updater, the root importer, the relayer inbound and outbound, the wrapper, the checkpoint
prover, the watchers, the rule (B) attestors, the nodes, the multisigs), what its outage and its malfunction do, the
mitigation that is built and the test that shows it: [`docs/trust.md`](../trust.md) §4.3. What an operator does when
its own daemon fails:

| Daemon | After a crash or a restart | After its endpoint fails |
|---|---|---|
| Updater | start it again: it keeps no store, reads the instance from the chain and sends the open job's next step, never a second `Open` (EVIDENCE rows 79, 99) | retried with backoff; a source that fails is flagged unavailable and the others are used (`/health` says which) |
| Relayer | start it again with the same `--state`: done and refused jobs, the gas-drop book (`drops.json`: a drop is recorded before its credit is sent, so no second drop for one `N`) and the root-import period are kept; the directory's `identity.json` (chain id, vault, relayer account, written at its first start) must match, so a new vault, chain or key needs a fresh `--state` | a job whose failure is temporary stays in the inbox and is retried each round until `--max-job-age` (§6.1) |
| `monitor` | start it again on the same `--state`: it rescans the vault's events and re-reads every pending candidate before acting; a lost state file costs a rescan from `--start-block`, never a missed cancellation; one process per state file (an OS lock) | `poll-failed` alerts, critical after 5 minutes; a stuck transaction times out and the next poll retries (§7) |

### 10.1 Reading a deployed vault: the admin view

[`admin/index.html`](../../admin/index.html) is one static page (no build step, its JavaScript
inline) that reads any Ethereum JSON-RPC endpoint you type, with read-only methods only, and shows a
deployed vault: its configuration and roles, the watchers, the verifier's emergency stop, freezes,
tokens with their caps and fee schedules, fees owed, deposits (the root rebuilt from the events and
compared with the vault's), checkpoints and pending candidates with their windows, releases and
refunds, and retirement. Whatever the contract does not expose is said on the page. `node
admin/dump.mjs <rpc> <vault>` runs the same code without a browser and prints it as text;
[`admin/results/`](../../admin/results/) holds a read of the live Sepolia vault (block 12,113,610:
mode B, 2 deposits, checkpoint #0 final, 2 releases, the vault's ETH balance equal to escrow plus
fees owed). See [`admin/README.md`](../../admin/README.md) for each value's getter or event.

## 11. Retirement and `Sunset`

The vault and the checkpoint program parse LEZ v0.4 blocks; a LEZ change they cannot follow (including a
change of turn or slot length) needs a retirement first. The freeze authority, or **anyone 30 days
plus one candidate wait after the last checkpoint progress** (the deployment, the last candidate submitted or
checkpoint finalised, or the end of the last checkpoint freeze or watchers' pause, whichever is latest:
`retireOpensAt()`), calls `retire()` on the vault; on LEZ the freeze authority sends `Sunset`,
or anyone does once the vault's `retired` flag is attested there (the keyless `Sunset`, EVIDENCE row 74). After that: no deposits, no root imports;
claims against imported roots, burns, checkpoints and releases continue. The first non-revoked final
checkpoint carrying the sunset sets the refund boundary at its imported leaf count; once its revocation
window has passed, anyone can refund each unimported deposit to its depositor. Operators keep proving
checkpoints after a sunset until holders have released ([`bridge.md`](../design/bridge.md) §16;
[`vault/README.md`](../../vault/README.md), "Refunds"; [`lez/BRIDGE-RESULTS.md`](../../lez/BRIDGE-RESULTS.md)
§8: the checkpoint collects exactly the one `Sunset` that executed).

## 12. What is not built

The relayer module's root imports on a running LEZ sequencer (the standalone daemon ran them on rc1's sequencer,
`e2e/runs/seqnet-robust-1/`; the module's ran on the mini-app's devnet, §6.6); the gas drop for burns (the daemon's
sealed credit ran on rc1's sequencer, §6.4, EVIDENCE row 205; the mini-app's claim and burn ask the network's relayer,
row 345); `verify_checkpoint` as an API of Logos Core's Ethereum module (its execution check runs through `verified_proxy_module`); the attestation side's `monitor`; job clean-up; the acceptance run with its adversarial daemon at 100 updates on a sequencer (in process it runs with it on 246 recorded updates, CI's `lez/updater/tests/recorded.rs`; on a sequencer two honest daemons alone ran 106, §3.4);
the amortised costs at the recommended cadence with real proving (milestones A4, B4); a deployment on a LEZ network
Logos runs. Sources: [`attestation.md`](../design/attestation.md) §15; [`bridge.md`](../design/bridge.md) §1, §18.6,
§19; [`lez/BRIDGE-RESULTS.md`](../../lez/BRIDGE-RESULTS.md) §9.
