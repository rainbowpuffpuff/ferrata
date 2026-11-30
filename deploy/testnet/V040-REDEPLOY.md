# Moving the public test network from LEZ v0.4.0-rc3 to LEZ v0.4.0

**Not run by this project.** This is the owner’s planned whole-network regenesis, not an in-place upgrade. **Do not start this procedure until every gate passes:** `python3 -I deploy/testnet/v040-gates.py --programs "$PROGRAMS_DIR" --art "$ART" --bridge-bin "$BRIDGE_BIN" --programs31 "$P31" --web "$WEB_TGZ"` checks each gate of §2 and §6 against this tree and the staged artifacts (it reads files, runs this tree's own tests and record checks, and runs the staged `ferrata`, `ferrata_attestor` and `realblocks-crown` once each for their read-only key and layout probes; no `aws`, no network) and exits 0 only when all of them pass (§2.0). Send the downtime announcement through the network’s normal owner channel.

## 1. What runs today and what changes

Today’s host runs the units and pinned artifacts in `deploy/testnet/README.md`: one Bedrock validator, one sequencer, LEZ’s indexer/explorer, the gateway/faucet, attestation updater/monitor, and the Sepolia bridge services. The new release starts a new Bedrock chain and a new LEZ chain. State is not carried over: no rc3 balance, account, program, instance, transaction, or explorer link exists on v0.4.0.

| Piece | Today (rc3) | After (v0.4.0) | Why (LEZ PR) |
|---|---|---|---|
| LEZ | `v0.4.0-rc3`, `bafd07be0701398f9bc435f73ab05e9a7936c301` | `v0.4.0`, `a255b42c0fc80d1cb219454a3a1f5ec3b5d92115`; released 27 Nov 2026 | release pin |
| Bedrock | Logos Blockchain 0.3.5-rc.1, `V1` settings | 0.4.0-rc.2 through zone-sdk v0.2.0, `V2` settings; fresh node state | 1154 |
| LEZ genesis/state | `reverted`; `exit_delay`; stake entries with public key/signature | receipts; `finality_depth`; stake entries with ownership id/witness and committee-voted parameters; regenesis | 1107, 1026, 1089 |
| Public accounts | ids derived from public keys; 32-byte genesis keys | ids derive from typed initial keys; genesis keys are 33 bytes; make operator/faucet keys again | 1135 |
| Wallet | rc3 import uses `--private-key`; storage sealed by a password (`LEE_WALLET_PASSWORD` or the terminal), already in rc3 | import uses `--secret`; never import an rc3 key—it derives another, empty account; storage sealed as before | 1135 (987 is in rc3) |
| Proving/programs | risc0 3.0.5 and its image ids/program accounts | risc0 3.1.0: every image id changes; rebuild and redeploy all programs; initialise a new Sepolia instance | 1124 |
| Fees/messaging | previous fee and cross-zone configuration | private transactions metered by size; a signing public account may pay a private fee; receipts report payment; cross-zone messaging removed | 1044, 1080, 1107, 1147 |
| Bridge | Sepolia vault bound to rc3 configuration and rule (A)/(B) | new configuration and vault; rebuild rule (A)/(B) for 0.4.0-rc.2 blocks; initialise pairing again | 1154 plus bridge deployment |

The rule (B) result on a v0.4.0 zone (28 Nov 2026, [`e2e/runs/zone-bridge-v040/`](../../e2e/runs/zone-bridge-v040/README.md)):
**accepted.** On a zone of four v0.4.0 sequencers on a 0.4.0-rc.2 node, the four attestors (built with `lez-0-4-0`)
signed T1; three of four went into a rule (B) input over the zone's real blocks that `checkpoint_b_lez040` accepted and
proved; the vault pinning `checkpoint_b_lez040` and `release_31` took the checkpoint (`submitCandidate`,
`finalizeAttested`) and paid both burns' releases through RISC Zero's verifier 3.1.0, after the claims (one private) and
burns (one private) on the zone, every private step proven for real. `python3 -I scripts/verify.py
lez040-run-zone-bridge` re-checks the record offline. The Ethereum side was a local anvil, as in every rehearsal here.

**After F-1 (29 Nov 2026, ADR 0063): new checkpoint programs and a new vault contract.** Internal review F-1: a
cancelled, revoked or stale candidate's public seal could be submitted again by anyone, who then took its checkpoint
fees. The v0.4.0 checkpoint programs now read a checkpoint-fee recipient after their input and commit it as journal
word 17, and `FerrataVaultV040` credits that prover, whoever submits. The run above proved the pre-F-1 program
(`0x04a6ba29…`); its checkpoint was proven again with the post-F-1 `checkpoint_b_lez040` and a prover, wrapped to Groth16
and verified by RISC Zero's verifier 3.1.0 in `FerrataVaultV040` ([`e2e/runs/zone-bridge-v040-f1/`](../../e2e/runs/zone-bridge-v040-f1/README.md),
`vault/test/real/ZoneBridgeV040F1.t.sol`). The ids below are the post-F-1 ones; the pre-F-1 pair must not be deployed.
Choose the checkpoint-fee recipient (an address that can call the vault's `claimOwed`, e.g. the operator's) and set it
on the bridge host as `FERRATA_CHECKPOINT_PROVER` in `/etc/ferrata/bridge.env` (`ferrata-bridge-start` does not write
it; §3's command below adds it): the host's checkpoint job (`ferrata-bridge-checkpoint`) passes it to `realblocks-crown
--prover` when that binary is the v0.4.0 build, and builds no v0.4.0 checkpoint without a nonzero address there. The
relayer then submits each 18-word checkpoint job as `submitCandidate(c, prover, seal)`.

The bridge's v0.4.0 programs and tools (all built from this tree; ids as RISC Zero 3.1.0 computes them):

| Piece | v0.4.0 build | Image id | Record |
|---|---|---|---|
| attestation program | `ferrata_lez.bin` | `0x95a93abfe4073a7eaad8f86be311af45e7729f1c3dba7f1b0ce016b7b1b8e2f1` | `lez/results/v0.4.0/image-ids.md` |
| bridge program | `ferrata_bridge.bin` (not rc3's B1) | `0x7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0` | same |
| holdings, consumer | `ferrata_holdings.bin`, `ferrata_consumer.bin` | `0x79a7bab4b979842ed2032f8813fcf60208dea4a7a920c642c1b94be74b64f9fb`, `0x41a36bde4976fb08fafc8df730d0be5dac5520f8eb9081aa42a25c97f01029c2` | same |
| names, messages | `ferrata_names.bin`, `ferrata_msg.bin`, `ferrata_msg_v2.bin` | `0x9339342a2c1251e00321740f8f4cea330a2f3632f99e5c58a555f17d031937a4`, `0xcefe356029b86d4efd67cd57738cc7010afa8842fd0c35ec12caf7f7eacbe553`, `0xe3c2b44875ad8c5d9bdc93629e991ec40b3960e2f0403ea625b3a65e9bbc7313` | same |
| rule (B) checkpoint, after F-1 (journal word 17: the checkpoint-fee recipient) | `checkpoint_b_lez040.bin` | `0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b` | `docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/` (ADR 0063) |
| rule (A) checkpoint, after F-1 (recorded, unused under rule (B)) | `checkpoint_lez040.bin` | `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f` | same |
| segment (verified inside both; unchanged by F-1) | `segment_lez040.bin` | `0xaced869adae255d5595f0f6c4ae20fdb30d2aa9a69a9ca3250bba0df3aa9557d` | same |
| release (unchanged: it reads the burn tree, not LEZ blocks) | `release.bin` (`release_31`) | `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd` | `docs/image-ids.md` |
| attestor, input builder | `ferrata_attestor`: in `checkpoint/`, `cargo build --release --locked --features lez-0-4-0 -p ferrata-attestor`; `realblocks-crown`: the chain build `ferrata-bridge-checkpoint` needs (`--parent-state`), `FERRATA_LEZ_TAG=v0.4.0 deploy/testnet/checkpoint-chain/build.sh SRC` (the patch applies to this tree; the build with `lez-0-4-0` and its `tests/chained.rs` pass on the build box) (`ferrata_attestor layout` and `realblocks-crown --layout` print `v0.4.0`) | - | `checkpoint/attestor/tests/lez_0_4_0*.rs`, `checkpoint/realblocks/tests/zone_bridge_v040.rs` |
| vault parameters and contract | `vault/script/params/sepolia-v040.template.json` (rule (B) `checkpoint_b_lez040` after F-1, `release_31`; `deploy_core.py` refuses a v0.4.0 id beside an rc id, refuses the pre-F-1 v0.4.0 pair `0x04a6ba29…`/`0xfb78cb93…`, and deploys `FerrataVaultV040`, the vault that pays the prover the proof names, for the post-F-1 program) | - | `scripts/test_deploy_sepolia.py`, `vault/test/real/ZoneBridgeV040F1.t.sol` |

An attestor of the release candidates' layout parses no v0.4.0 block (`NotStrictlyOrdered { what: "actors" }`, LEZ PR 1144) and signs nothing: that is how the first v0.4.0 bridge run stopped. `install-bridge.sh` and `zone-bridge.sh` refuse such a build before they start.

Evidence boundary: the supplied upstream snapshots confirm the `V2`, genesis-key, receipt, stake-layout, `finality_depth`, and `--secret` forms. They carry lockfiles (`Cargo.lock`, `flake.lock`) but no git history. In a git clone of LEZ, v0.4.0 (`a255b42c`) and v0.4.0-rc4 (`313d2a72`) have the same git tree (`3049ef3065d54e7473f8d203200e8289fdfb7c75`, `git rev-parse <tag>^{tree}`): the release is rc4's code. PR provenance, size metering/payment details, non-migration code, and the old-key empty-account runtime result are **not confirmed** there. The release and Bedrock/risc0 pins are independently recorded in `checkpoint/attestor/zone-lib.sh`. Both supplied wallet snapshots mention passwords, so a password *introduced between these tags* is not confirmed. These boundaries do not make reuse of old state or keys safe.

## 2. Before you start: hard gates

Work from a reviewed, committed tree containing the external v0.4.0 ports; `deploy.sh bundle` archives `HEAD`, not uncommitted edits. Set artifacts on the build workstation:

```sh
export ART=/path/to/v040-host-binaries PROGRAMS_DIR=/path/to/v040-programs WEB_TGZ=/path/to/v040-web.tar.gz
export BRIDGE_BIN=/path/to/v040-bridge-binaries P31=/path/to/v040-rule-programs   # §2.3: the five bridge binaries; release.bin, checkpoint_b_lez040.bin, checkpoint_lez040.bin
export FERRATA_LEZ_TAG=v0.4.0 D="$(git rev-parse --show-toplevel)/deploy/testnet/deploy.sh" STACK="${STACK:-ferrata-testnet}"
git status --short                         # no uncommitted source/dependency/deployment changes
```

0. **Every gate, checked.** Run the gates script on the reviewed tree and the staged artifacts; it prints one line per
   gate (`PASS`, `FAIL` and why, or `NOT CHECKED` when an option was not given) and exits 0 only when all pass. Do not
   continue past a `FAIL` or a `NOT CHECKED`:

   ```sh
   python3 -I deploy/testnet/v040-gates.py --programs "$PROGRAMS_DIR" --art "$ART" --bridge-bin "$BRIDGE_BIN" --programs31 "$P31" --web "$WEB_TGZ"
   ```

   Its gates: `selector` (v0.4.0 a selector tag with its lockfile patch), `guest-records` (the 15 LEZ program records,
   the v0.4.0 checkpoint guests' and `release_31`'s), `programs` (each staged site program is the recorded v0.4.0 build,
   no B1 bridge), `publisher-pins` (`deploy.sh bundle`, `deploy-programs.sh` and the day-one kit pin v0.4.0's programs),
   `host-binaries` (the host's tools, `seqnet-fund` included, and a `ferrata` that prints v0.4.0's typed initial key),
   `bridge-binaries` (the attestor and `realblocks-crown` read v0.4.0's blocks; the rule programs and `release.bin` are the
   recorded builds), `rule-b-accepted` (the v0.4.0 zone's bridge run mined `submitCandidate`, `finalizeAttested` and both
   releases: a historical, pre-F-1 record, re-checked, not a rehearsal of this deployment), `post-f1-rehearsal` (this
   deployment rehearsed on a Sepolia fork after F-1: a check of the record `vault/results/fork-rehearsal-v040-f1/` with
   `deploy_core.py`'s parameter checks, not a rerun, §3.7; the record of 30 November passes it), `private-attest` (the live driver's private attestation applied on v0.4.0), `gas-drop` (the setup records
   the relayer's initial key) and `web` (the site archive is this tree's site byte for byte: every file it holds is this tree's, none outside `build/`, `explorer/`, `wallet/`, `msg/`, `names/js/`, none of the files `install-web.sh` serves missing; an archive packed from another tree fails where its site differs: an rc3 tree's in 9 served files against the integrated tree, none against this branch alone; plain files and directories only, no setuid, setgid, sticky or world-writable file). Tests: `deploy/testnet/tests/test_v040_pins.py`.
   The items below say how to make each gate pass.

1. **Selector/manifests/lockfiles and all program binaries.** `lez/scripts/lez-select.sh v0.4.0` must succeed. The 15 v0.4.0 guest records exist (`lez/results/v0.4.0/image-ids.md`, §1's table). Rebuild the reviewed tree with v0.4.0 selected and stage the binaries. The publisher pins take v0.4.0's builds on v0.4.0: `deploy.sh bundle` packs `ferrata_lez.bin`, `ferrata_bridge.bin` (this tree's bridge, not B1), `ferrata_holdings.bin` and `ferrata_consumer.bin` with their v0.4.0 sha256s; `deploy-programs.sh` gives the day-one kit that bridge and publishes it as `programs.json`'s `ferrata_bridge`; `lez/testnet04/day1.sh` checks v0.4.0's ids; the site reads that entry and serves `idl/ferrata_bridge.idl.json` (`deploy/testnet/tests/test_v040_pins.py`, `test_install_web.py`). No artifact is approved for deployment until these checks pass. Verify, rather than trusting filenames:

   ```sh
   lez/scripts/lez-select.sh v0.4.0 && test "$(lez/scripts/lez-select.sh --show)" = v0.4.0
   test -d lez/lockfiles && test -n "$(find lez/lockfiles -maxdepth 1 -name '*v0.4.0*' -print -quit)" && grep -F '3.1.0' docs/image-ids.md
   ( cd "$PROGRAMS_DIR" && sha256sum -c SHA256SUMS )
   for f in ferrata_lez ferrata_bridge ferrata_holdings ferrata_consumer; do   # v0.4.0's bridge guest: ferrata_bridge (0x7e39359d…), not B1
     test -s "$PROGRAMS_DIR/$f.bin" && r0vm --elf "$PROGRAMS_DIR/$f.bin" --id
   done
   bash scripts/verify-lez040-ids.sh   # rebuild and compare each v0.4.0 record (lez-040-verify; reproduce-image-ids.sh is pinned to rc1)
   ```

   Record each output beside the updated `docs/image-ids.md`; each id must be its v0.4.0 value. Redeploy every additional site program too (holdings, consumer, names, messages, and any others in the current `/programs.json`).

2. **Ferrata services and users’ clients.** `ferrata-day1`, `ferrata-updater`, and `attest-monitor` must be built and exercised against v0.4.0 elsewhere in this project, with their sha256 recorded. The updater must use the final RISC Zero dependencies; day1 must create typed 33-byte genesis keys. The gateway/faucet, published-account sweep, gas-drop tools, status block reader, and Bedrock funding/top-up helpers must pass the same rehearsal. Ship only v0.4.0 web-wallet and `ferrata` CLI builds plus the gas-drop guest. The `ferrata` build must print each public account's typed initial key (`ferrata keys`: `  /0  <id>  initial key 00<64 hex>`; `ferrata --json keys`: `result.public[0].initialKey`), which §3.8's funding needs, and `seqnet-fund` must be built for v0.4.0 too (§3.8's `fund`).
   The `host-binaries` gate accepts `ferrata` only when its staged sha256 is in `cli/results/v040-box-builds-5/SHA256SUMS`, that same record's committed `logs/tests.log` names `flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it` as passed in a successful library-test session, `git show <logs/info.log commit>:cli/src/flow.rs` shows that test's exact literal rc3-bytes assertion from `f06af1af` (ancestry is only a reported provenance note), that record's `logs/steps.txt` shows each of its build steps exiting 0, then `ALL PASSED` (its `build.sh` writes that only when no step failed or was skipped), its `logs/info.log` records the archive the build unpacked as `git archive` of that commit (the archive's header names the commit, and this repository's archive of it has the recorded sha256), the committed `build.sh` is the one whose sha256 `logs/info.log` records, and that record's library test session shows the tests internal review names for the relayer's C-18 to C-22 passing (`RELAYER_FIX_TESTS`) (the gate reads the record's commit and `f06af1af` from the repository it is in: run it in a full clone, not a shallow one). `v040-box-builds-5` was built and tested at `64a93fdc`, whose source has it; `v040-box-builds-4` (built at `9ee0aabd`, now `75d3b6a4`, before the relayer's C-18 to C-22), `v040-box-builds-3` (built at `e93fe010`) and `v040-box-builds-2` (built at `9917e26c`, before `f06af1af`) stay as history, and the gate no longer takes their builds. The gate also requires internal review C-8 in that commit's source (`ferrata` requires the chain id, checks the endpoint's chain immediately before each send and signs the transaction for it: the exact lines `CHAIN_PIN_SOURCE` names in `cli/src/eth.rs`'s `send` and `cli/src/main.rs`'s `eth_side`). `e93fe010` predates C-8 (merged from `lez-040-sec`), so the gate refuses `v040-box-builds-3`'s `ferrata`; `v040-box-builds-5`, rebuilt at `64a93fdc` with the same steps (its README and `build.sh`), has it and the relayer's C-18 to C-22, and `HOST_RECORDS` names it: the gate accepts build-5's binaries (`v040-gates.py --only host-binaries --art ART` with them printed `PASS host-binaries`, its README says; build-3's `ferrata` in the record's place is refused for C-8, `deploy/testnet/tests/test_v040_pins.py`). Stage build-5's binaries as `$ART`, not build-4's or build-3's. The binary's journal-output string stays an additional guard.

   ```sh
   for f in ferrata-day1 ferrata-updater attest-monitor ferrata ferrata-relayer ferrata-gasdrop seqnet-fund; do test -x "$ART/$f"; done
   sha256sum "$ART/ferrata-day1" "$ART/ferrata-updater" "$ART/attest-monitor" "$ART/ferrata" "$ART/gasdrop.bin" "$WEB_TGZ"
   test -s "$WEB_TGZ" && tar -tzf "$WEB_TGZ" >/dev/null
   ```

3. **Bridge.** Stage v0.4.0 bridge/attestor/relayer/crown-driver binaries, a release guest, and rule (A)/(B) guests proven to read 0.4.0-rc.2 blocks (§1's table: `checkpoint_b_lez040.bin`, `checkpoint_lez040.bin`, `release.bin`, as R0BF programs, `ferrata-e2e program-binary`). `ferrata_attestor` and `realblocks-crown` are the builds with `checkpoint/`'s cargo feature `lez-0-4-0` (`cargo build --release --locked --features lez-0-4-0 -p ferrata-attestor`, and `-p realblocks --bin realblocks-crown`); `install-bridge.sh` runs each once and refuses one that does not print `v0.4.0`. The rule (B) result above must say accepted. On v0.4.0, `install-bridge.sh` takes every artifact's sha256 from the operator's pins file (`FERRATA_BRIDGE_PINS`, in `sha256sum` format, naming the five binaries, `release.bin` and the rule (B) program `FERRATA_BRIDGE_CHECKPOINT_B` once each; rc3's pins are never used on v0.4.0). It also takes the rule (A)/(B) and release image ids (`FERRATA_CHECKPOINT_IMAGE_A`, `FERRATA_CHECKPOINT_IMAGE_B`, `FERRATA_RELEASE_IMAGE_ID`) and checks all of them before installing anything (`deploy/testnet/tests/test_bridge_tag.py`, which also runs §3.7's command). Write those values from the v0.4.0 builds before this step. Stage them on the host as `/opt/ferrata/bridge-v040-bin` and `/opt/ferrata/programs/31-v040` after stopping the network.

4. **Recovery.** Identify the current data volume and confirm an earlier snapshot is readable. The procedure creates a quiesced `$SNAP` and an rc3 archive before changing anything. Do not proceed until `snapshot-completed` finishes and the archive checks pass.

   ```sh
   IID="$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs[?OutputKey==`InstanceId`].OutputValue' --output text)"
   VOL="$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs[?OutputKey==`DataVolumeId`].OutputValue' --output text)"
   aws ec2 describe-volumes --volume-ids "$VOL"
   aws ec2 describe-snapshots --owner-ids self --filters Name=volume-id,Values="$VOL" --query 'Snapshots[-1].[SnapshotId,State]'
   ```

## 3. Procedure

Run from the reviewed tree. `deploy.sh` sources `lez-tag.sh` and injects the selection into `provision`, `run`, and `programs` over SSM (`deploy.sh` lines 80–89). **Export `FERRATA_LEZ_TAG=v0.4.0` in the workstation shell for every invocation, including separate SSM sessions.** `deploy.sh sh` does not forward it: put `FERRATA_LEZ_TAG=v0.4.0` explicitly inside each remote command that invokes a testnet script. In particular, `run install` reaches `provision.sh install`, then `install.sh`, with the variable set.

### 3.1 Announce, record rc3, and stop writes

Announce a full reset: balances and accounts will not migrate, the bridge will close, and the completion time will be announced after verification. Save the rc3 status/output and the old vault address, then stop and disable every writer and public entry point:

```sh
mkdir -p .scratch; STAMP="$(date -u +%Y%m%dT%H%M%SZ)"; "$D" status > ".scratch/rc3-status-$STAMP.txt"
HOST="$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs[?OutputKey==`Hostname`].OutputValue' --output text)"
"$D" sh 'set -eu; systemctl disable --now ferrata-bridge-import.timer ferrata-topup.timer ferrata-status.timer; left=x; for i in $(seq 1 90); do left="$(systemctl list-units --plain --no-legend --state=active,activating,deactivating,reloading ferrata-bridge-import.service ferrata-topup.service ferrata-status.service | awk "{print \$1}")"; [ -z "$left" ] && break; sleep 10; done; [ -z "$left" ] || { echo "still running after 15 minutes: $left" >&2; exit 1; }; echo "the three timers stopped, the runs they had started finished"'
"$D" sh 'set -eu; systemctl disable --now caddy ferrata-gasdrop ferrata-updater ferrata-monitor ferrata-bridge-relayer ferrata-bridge-monitor ferrata-bridge-prover ferrata-bridge-attestor ferrata-gateway ferrata-explorer ferrata-indexer ferrata-sequencer ferrata-node; for u in $(systemctl list-units --plain --no-legend --all "ferrata-sequencer@*" "ferrata-bridge-attestor@*" | awk "{print \$1}"); do systemctl disable --now "$u"; done; left=x; for i in $(seq 1 12); do left="$(systemctl list-units --plain --no-legend --state=active,activating,deactivating,reloading "ferrata-*" caddy.service | awk "{print \$1}" | grep -vx ferrata-node-api-guard.service || true)"; [ -z "$left" ] && break; sleep 10; done; [ -z "$left" ] || { echo "still running: $left" >&2; exit 1; }; echo "no ferrata unit and no caddy runs (ferrata-node-api-guard aside)"'
"$D" sh 'set -eu; listing() { find /var/lib/ferrata -xdev -printf "%P %s %T@\n" | sort | sha256sum; }; a="$(listing)"; sleep 60; b="$(listing)"; [ "$a" = "$b" ] || { echo "/var/lib/ferrata changed within 60 s: something still writes" >&2; exit 1; }; ! curl -s --max-time 5 -o /dev/null http://127.0.0.1:3040 || { echo "the sequencer still answers on 127.0.0.1:3040" >&2; exit 1; }; echo "state stable, sequencer closed"'
! curl -fsS --max-time 15 -o /dev/null "https://$HOST/rpc" || { echo "the public RPC still answers" >&2; false; }
```

Each command stops (exit status not 0) on what it finds; do not go on past one. The first stops the three timers
first and waits, up to 15 minutes, until the runs they had already started are over: an import
(`ferrata-bridge-import.service`, which sends LEZ imports through the sequencer, `TimeoutStartSec=600`), a top-up
(`ferrata-topup.service`, Bedrock funding transfers through the node) or a status run then finishes against a running
sequencer and node rather than failing half way, and the command fails if one is still running (find out why before
stopping it by hand). Only then does the second disable every other writer and public entry point, the node and the
sequencer last in its list, and the zone's templated units (`ferrata-sequencer@*`, `ferrata-bridge-attestor@*`), and
check, for up to 2 minutes, that no `ferrata-*` unit and no `caddy` is active, activating, deactivating or reloading
(`ferrata-node-api-guard`, firewall rules that write no state, stays). The third compares a listing of
`/var/lib/ferrata` (names, sizes, times) taken 60 s apart: the archive and snapshot below must see one write epoch. The
last checks from the workstation that the public RPC no longer answers. Keep `$STAMP` for rollback.

### 3.2 Archive rc3, then snapshot the stopped data volume

Write the archive **before** the snapshot so that a restored volume contains the rc3 root binaries and configuration as well as the old live state:

```sh
"$D" sh "set -eu; A=/var/lib/ferrata/rc3-$STAMP; install -d -m 700 \"\$A\" \"\$A/opt/src\" \"\$A/etc\" \"\$A/srv\" \"\$A/var/log\"; for p in /opt/ferrata/bin /opt/ferrata/programs /opt/ferrata/explorer /opt/ferrata/explorer-site; do cp -a \"\$p\" \"\$A/opt/\"; done; cp -a /opt/ferrata/src/ferrata \"\$A/opt/src/\"; cp -a /etc/ferrata \"\$A/etc/\"; cp -a /srv/ferrata/www \"\$A/srv/\"; cp -a /var/log/ferrata \"\$A/var/log/\"; cp -a /opt/ferrata/provision.sh \"\$A/opt/\"; if [ -f /opt/ferrata/lez-tag.sh ]; then cp -a /opt/ferrata/lez-tag.sh \"\$A/opt/\"; fi"
"$D" sh 'sync'
SNAP="$(aws ec2 create-snapshot --volume-id "$VOL" --description "Ferrata rc3 before v0.4.0 $STAMP" --tag-specifications 'ResourceType=snapshot,Tags=[{Key=Project,Value=ferrata-testnet},{Key=Name,Value=ferrata-rc3-pre-v040}]' --query SnapshotId --output text)"
printf '%s %s %s\n' "$STAMP" "$VOL" "$SNAP"      # record this
"$D" sh "printf 'snapshot=$SNAP\n' > /var/lib/ferrata/rc3-$STAMP/ARCHIVE-INFO"  # metadata only: snapshot itself precedes it
aws ec2 wait snapshot-completed --snapshot-ids "$SNAP"
aws ec2 describe-snapshots --snapshot-ids "$SNAP" --query 'Snapshots[0].[SnapshotId,State,Progress]'
```

Expected state `completed`, progress `100%`. The old volume and snapshot are never deleted by this runbook.

### 3.3 Keep rc3 state aside

```sh
"$D" sh "set -eu; A=/var/lib/ferrata/rc3-$STAMP; for d in node sequencer indexer day1 keys faucet updater monitor status gasdrop bridge web-served; do test ! -e \"/var/lib/ferrata/\$d\" || mv \"/var/lib/ferrata/\$d\" \"\$A/\"; done; test -f \"\$A/keys/operator/payer.key\"; test -f \"\$A/opt/bin/sequencer_service\"; test ! -e /var/lib/ferrata/keys; test -d \"\$A/srv/www\"; test ! -e /srv/ferrata/www || mv /srv/ferrata/www \"\$A/srv/www-live\"; test ! -e /srv/ferrata/www; test ! -e /var/lib/ferrata/web-served; for f in bridge.env gasdrop.env gasdrop-terms.json; do if [ -e \"/etc/ferrata/\$f\" ]; then cmp -s \"/etc/ferrata/\$f\" \"\$A/etc/ferrata/\$f\"; mv \"/etc/ferrata/\$f\" \"\$A/etc/\$f-live\"; fi; test ! -e \"/etc/ferrata/\$f\"; done"
```

Expected: all checks silent/successful; no old key or chain directory remains at its live path, no rc3 web root and
no rc3 bridge or gas-drop settings in `/etc/ferrata`:
- `/srv/ferrata/www` (copied into the archive in §3.2, moved there as `srv/www-live` now) and the copies `install-web.sh`
  served last (`web-served`) hold the rc3 wallet's bridge settings, the rc3 vault and its configId among them, which the
  next `install-web.sh` would otherwise carry into the new site (it keeps a served config's values where the new bundle
  leaves them empty).
- `/etc/ferrata/bridge.env` names the rc3 vault and its deployment block (`ferrata-bridge-start` wrote them), and
  nothing rewrites it before §3.7's `ferrata-bridge-start`, which would also keep its other lines;
  `gasdrop.env` and `gasdrop-terms.json` are the rc3 gas-drop relayer's account and terms (the rc3 vault among them),
  which the gateway would serve at `/relayer/gas-drop` from §3.5 until §3.8 writes new ones (without them it answers
  503 there, and the clients then send no gas-drop job). Each is checked equal to the §3.2 copy, which the rollback (§5)
  restores with the rest of `/etc/ferrata`, then moved into the archive (`etc/bridge.env-live` and so on).

`web-config.py` (run by every `install-web.sh`) takes the wallet's bridge settings on v0.4.0 only from a started bridge:
`bridge.env` naming the vault that `/var/lib/ferrata/bridge/config.json` describes, whose configId is `params.json`'s
`lezConfigId`, all three written in §3.7. A `bridge.env` alone (rc3's, had it stayed) fills nothing; until §3.7 the site
names no vault, and a carried vault or configId stops the install before Caddy is restarted (`deploy/testnet/tests/
test_install_web.py` runs §3.5, §3.6, §3.7 and §3.9 with rc3's `bridge.env` in place until §3.7; `test_web_config.py`).
§3.9 checks the served values field by field. Never delete this archive. The snapshot contains the root-artifact archive
made above and the rc3 live directories before they were moved.

### 3.4 Fetch and build v0.4.0

**Sends:** nothing to any chain (uploads to the artifact bucket, builds on the host).


Upload the v0.4.0 source/programs/site, then provision in stages. `deploy.sh run` performs `fetch` first, so do not repeat `fetch`. With `FERRATA_LEZ_TAG=v0.4.0` it first runs the host's installed `/opt/ferrata/provision.sh fetch` (an rc3 host's copy predates `lez-tag.sh`), puts this tree's `provision.sh` and `lez-tag.sh` in its place, and fetches again with them (`deploy/testnet/tests/test_lez_tag.py` checks the command).

```sh
PROGRAMS_DIR="$PROGRAMS_DIR" ART_DIR="$ART" WEB_TGZ="$WEB_TGZ" FERRATA_LEZ_TAG=v0.4.0 "$D" bundle
FERRATA_LEZ_TAG=v0.4.0 "$D" run toolchain build-zone build-ferrata build-explorer
"$D" sh 'test "$(git -C /opt/ferrata/src/upstream/lez-v0.4.0 rev-parse HEAD)" = a255b42c0fc80d1cb219454a3a1f5ec3b5d92115; /opt/ferrata/bin/r0vm --version; cat /opt/ferrata/bin/bedrock/metadata.json; cat /opt/ferrata/bin/zone.sha256 /opt/ferrata/bin/ferrata.sha256 /opt/ferrata/bin/explorer.sha256; cat /opt/ferrata/bin/host-art.sha256; ls /opt/ferrata/programs'
```

Expected: the exact commit, r0vm **3.1.0**, Bedrock **0.4.0-rc.2**, all stages `done`, and recorded sums. On v0.4.0 the
bundle also carries §3.6's three other programs (`ferrata_names`, `ferrata_msg`, `ferrata_msg_v2`, each checked against
`lez/results/v0.4.0/ids-v0.4.0.tsv`) and the gated host artifacts (`ART_DIR`: `ferrata`, `ferrata-gasdrop`, `seqnet-fund`,
`gasdrop.bin`; `deploy.sh bundle` refuses them unless `v040-gates.py --only host-binaries` passes on them); `fetch`
installs the three binaries to `/opt/ferrata/bin` and the guest to `/opt/ferrata/programs/gasdrop.bin` only after the
tarball's `SHA256SUMS` holds and each binary is one of this tree's committed v0.4.0 builds
(`cli/results/v040-box-builds-5/SHA256SUMS`, `lez/results/v0.4.0/host-binaries.sha256`): `host-art.sha256` lists the
four, and `/opt/ferrata/programs` holds the seven programs and `gasdrop.bin`. The host builds its own
`ferrata-day1`, `ferrata-updater` and `attest-monitor` from the bundled source (`build-ferrata`, sums in
`ferrata.sha256`; a Rust build embeds its paths, so these are not compared with `$ART`'s, which the gate checks as the
reviewed builds), and `ferrata-relayer` comes with the bridge binaries under the pins of §3.7. A selector, dependency, monitor, updater, or recursion-artifact failure stops the migration; restore service from §5 rather than improvising on the live host.

### 3.5 New keys, genesis, node, and sequencer

**Sends:** `run install` starts the node, the sequencer, the indexer, the explorer, the status timer and the topup timer (which tops up on its own), the gateway with its faucet (which sends LEZ to whoever asks) and caddy, which opens ingress; it sends live transactions: Bedrock funding transfers paid from the node's stake key (`install.sh`) and the published test accounts' LEZ swept into the faucet, signed by those accounts (`ferrata-sweep-published`). `install.sh` opens the gateway and caddy only after `ferrata-devmode-check` shows the sequencer verifies receipts; if it refuses, `install.sh` stops both and exits. Of the two commands after it the first stops caddy and the gateway again, before any check, so a failing check leaves ingress closed; the second reads only.


```sh
FERRATA_LEZ_TAG=v0.4.0 "$D" run install
"$D" sh 'systemctl stop caddy ferrata-gateway'
"$D" sh 'set -eu; grep -Fx v0.4.0 /var/lib/ferrata/keys/operator/payer.key.tag /var/lib/ferrata/keys/faucet/payer.key.tag; test "$(for k in operator faucet; do jq -r .payer_public_key "/var/lib/ferrata/keys/$k/accounts.json"; done | grep -Ec "^00[0-9a-f]{64}$")" = 2 || { echo "typed keys: not 2" >&2; exit 1; }; echo "typed keys: 2"; grep "^  0: !V2$" /var/lib/ferrata/node/deployment-settings.yaml; systemctl is-active ferrata-node ferrata-sequencer ferrata-indexer; /opt/ferrata/bin/ferrata-devmode-check; curl -fsS http://127.0.0.1:18080/leader/aged-notes | jq -e ".count > 0"; curl -fsS http://127.0.0.1:3040 -H "content-type: application/json" -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getLastBlockId\",\"params\":[]}" | jq -e ".result >= 2"'
```

Expected: two `v0.4.0` markers, `typed keys: 2` (66 hex characters each; the command stops otherwise), `V2`, three `active` lines, `ferrata-devmode-check`'s line (no `RISC0_DEV_MODE` in the environment of any `sequencer_service` process (not its Python parent) and none set by a sequencer unit (the zone's further sequencers', `ferrata-sequencer@*`, and runtime drop-ins included) (whose `UnsetEnvironment=RISC0_DEV_MODE` is the guard itself) or an env file (LEZ v0.4.0 is not built with RISC Zero's `disable-dev-mode`: a sequencer verifying in dev mode would accept fake receipts, so a private transaction nobody proved), the same check `install.sh` ran before opening ingress), leader aged notes, and height at least 2. `install.sh` creates the keys/genesis, copies `V2` settings, funds the fresh Bedrock key, and starts node/sequencer; no manual import is needed. Keep public ingress closed until programs and site are ready.

### 3.6 Programs: plan, fund, run, publish, handover

**Sends:** `plan`, `publish` and `verify` read only; `fund` sends LEZ transfers from the operator's account; `run` deploys the attestation and bridge programs, initialises the Sepolia instance and sends one attestation (LEZ transactions), and leaves the kit's updater running detached, which from then on sends LEZ transactions on its own; `handover` moves it under systemd, starts attest-monitor and reruns `install-web.sh` (which restarts caddy); `deploy-extra-programs.sh` deploys each program it is given (LEZ transactions paid by the operator).


```sh
FERRATA_LEZ_TAG=v0.4.0 "$D" programs plan
FERRATA_LEZ_TAG=v0.4.0 "$D" programs fund
FERRATA_LEZ_TAG=v0.4.0 "$D" programs run
FERRATA_LEZ_TAG=v0.4.0 "$D" programs publish
FERRATA_LEZ_TAG=v0.4.0 "$D" programs handover
```

Check the plan before funding: fresh payer/daemon ids and v0.4.0's image ids, the attestation program `0x95a93abf…` and the bridge `0x7e39359d…` (§1), not rc3’s `0x816d1fef…`/`0x847a4336…` (`deploy-programs.sh` passes `FERRATA_LEZ_TAG` to the day-one kit, which then checks v0.4.0's sha256s and ids). `run` deploys the attestation and bridge programs and initialises a **new** Sepolia instance. `publish` writes the bridge as `programs.json`'s `ferrata_bridge` (rc3's network has `ferrata_bridge_b1`). `handover` must print `active` for updater and monitor.

Deploy all remaining programs from their updated ids (substitute exact values, replacing the bridge name if the ported kit renamed it), then publish again:

```sh
"$D" sh 'FERRATA_LEZ_TAG=v0.4.0 /opt/ferrata/src/ferrata/deploy/testnet/deploy-extra-programs.sh ferrata_holdings=/opt/ferrata/programs/ferrata_holdings.bin:0x79a7bab4b979842ed2032f8813fcf60208dea4a7a920c642c1b94be74b64f9fb ferrata_consumer=/opt/ferrata/programs/ferrata_consumer.bin:0x41a36bde4976fb08fafc8df730d0be5dac5520f8eb9081aa42a25c97f01029c2 ferrata_names=/opt/ferrata/programs/ferrata_names.bin:0x9339342a2c1251e00321740f8f4cea330a2f3632f99e5c58a555f17d031937a4 ferrata_msg=/opt/ferrata/programs/ferrata_msg.bin:0xcefe356029b86d4efd67cd57738cc7010afa8842fd0c35ec12caf7f7eacbe553 ferrata_msg_v2=/opt/ferrata/programs/ferrata_msg_v2.bin:0xe3c2b44875ad8c5d9bdc93629e991ec40b3960e2f0403ea625b3a65e9bbc7313'
FERRATA_LEZ_TAG=v0.4.0 "$D" programs publish
"$D" sh 'systemctl stop caddy ferrata-gateway'
```

The ids are `lez/results/v0.4.0/image-ids.md`'s; the five binaries are in `/opt/ferrata/programs/` already (the
programs tarball of §3.4 carries the seven, checked by `fetch`). Add a `NAME=/absolute/file.bin:0xIMAGE` argument for
every other program the current `/programs.json` lists (their v0.4.0 ids are in the same record). The script verifies each id with r0vm and records new immutable accounts; it never migrates program state.

### 3.7 New bridge vault and configuration (no reuse)

**Sends:** the vault's deployment sends Sepolia transactions from the deployer's key (after its dry run, which sends nothing); `ferrata-bridge-start` sends nothing itself and starts the relayer, the monitor and the prover, which from then on send LEZ and Sepolia transactions on their own; `ferrata-bridge-lez-init --send` sends the bridge's LEZ initialisation, paid by the operator; the same command then enables the attestor (it signs, sending nothing) and the import timer, which from then on sends LEZ imports on its own.


Only after §2’s bridge gates pass, use the **ported** installer and a newly predicted vault address. `install-bridge.sh` makes fresh host roles/keystores and LEZ configuration; then follow the dry-then-live owner deployment of `F13-REDEPLOY.md` §3 with the host’s `/var/lib/ferrata/bridge/params.json` copied to local `P.json` (the three commands after `ferrata-bridge-configure` below copy it and check it):

The installer refuses to start without these inputs, and `deploy.sh sh` passes on no variable from the workstation, so
each one is written into the remote command itself:
`FERRATA_BRIDGE_PINS` (a sha256sum file listing the five binaries, `release.bin` and the rule (B) file once each),
`FERRATA_BRIDGE_CHECKPOINT_B` (that file's name), `FERRATA_CHECKPOINT_IMAGE_B` (its image id) and
`FERRATA_RELEASE_IMAGE_ID` (the release program's id; it may be left out only when the pinned `release.bin` is rc3's).
The installer writes the rule (B) and release ids into the bridge prover's program table
(`/etc/ferrata/bridge-prover-programs.json`, given to `ferrata-bridge-prover.service` by a drop-in). It ends by running
`ferrata-bridge-configure`, so it also needs `FERRATA_CHECKPOINT_IMAGE_A` (the v0.4.0 rule (A) id), checked with the
others before anything is installed. `ferrata-bridge-configure` writes into the vault's parameters the release id from
that table and a rule (B) id that must equal the table's, so the vault pins the programs the prover proves with. It
refuses to run without the table. install.sh records the host's tag in `/etc/ferrata/lez-tag`. A host command run without
`FERRATA_LEZ_TAG` then uses v0.4.0, and a variable that disagrees with the record is refused.

```sh
DEPLOYER=0x79A95aE9A3f9000eb41F7CBAB6a6F97826895C07   # deploy_sepolia.py's DEPLOYER (it refuses another ETH_FROM); SEPOLIA_RPC_URL: a public endpoint
grep -Fq "DEPLOYER = \"$DEPLOYER\"" vault/script/deploy_sepolia.py || { echo "deploy_sepolia.py names another deployer" >&2; false; }
N="$(cast nonce --block latest "$DEPLOYER" --rpc-url "$SEPOLIA_RPC_URL")"
test "$N" = "$(cast nonce --block pending "$DEPLOYER" --rpc-url "$SEPOLIA_RPC_URL")" || { echo "the deployer has a pending transaction: wait" >&2; false; }
VAULT="$(cast compute-address "$DEPLOYER" --nonce "$((N + 3))" | awk '{print $NF}')"; echo "the vault will be $VAULT (the deployer's nonce $N + 3)"
"$D" sh 'FERRATA_LEZ_TAG=v0.4.0 FERRATA_BRIDGE_PINS=/opt/ferrata/bridge-v040-pins.sha256 FERRATA_BRIDGE_CHECKPOINT_B=checkpoint_b_lez040.bin FERRATA_CHECKPOINT_IMAGE_A=0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f FERRATA_CHECKPOINT_IMAGE_B=0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b FERRATA_RELEASE_IMAGE_ID=0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd /opt/ferrata/src/ferrata/deploy/testnet/install-bridge.sh /opt/ferrata/bridge-v040-bin /opt/ferrata/programs/31-v040 '"$VAULT"
"$D" sh 'FERRATA_LEZ_TAG=v0.4.0 FERRATA_CHECKPOINT_IMAGE_A=0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f FERRATA_CHECKPOINT_IMAGE_B=0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b /opt/ferrata/bin/ferrata-bridge-configure --vault '"$VAULT"
"$D" sh 'base64 -w0 /var/lib/ferrata/bridge/params.json' | head -n 1 | cut -f 2 | base64 -d > P.json
test "$(sha256sum < P.json | cut -d' ' -f1)" = "$("$D" sh 'sha256sum < /var/lib/ferrata/bridge/params.json' | head -n 1 | cut -f 2 | cut -d' ' -f1)" || { echo "P.json is not the host's params.json" >&2; false; }
python3 -I - P.json "$VAULT" <<'EOF'
import json, runpy, sys   # deploy_core.py's own lezConfig checks (those deploy_sepolia.py makes first), offline
core = runpy.run_path("vault/script/deploy_core.py")
p, vault = json.load(open(sys.argv[1])), sys.argv[2].lower()
c = p.get("lezConfig") or sys.exit("P.json: no lezConfig (this tree's ferrata-bridge-configure writes it)")
checks = {"lezConfigId is lezConfig's hash": core["config_id"](c) == str(p["lezConfigId"]).lower(),
          "lezConfig names Sepolia": int(c["evmChainId"]) == int(core["CHAIN"]),
          "lezConfig names the predicted vault": str(c["vault"]).lower() == vault,
          "lezConfig names v0.4.0's bridge build": str(c["bridgeImageId"]).lower() in core["LEZ040_BRIDGES"],
          "the post-F-1 programs and release_31": (p["checkpointImageIdB"], p["checkpointImageIdA"], p["releaseImageId"])
              == (core["IDS_31"]["checkpoint_b_lez040"], core["IDS_31"]["checkpoint_lez040"], core["IDS_31"]["release"])}
bad = [k for k, ok in checks.items() if not ok]
print("P.json: " + ("OK" if not bad else "REFUSED: " + "; ".join(bad)))
sys.exit(1 if bad else 0)
EOF
MODAL_PROFILE=OWNER_PROFILE modal run vault/script/deploy_sepolia.py --params P.json --freeze-authority 0xOWNER --watchers 0xWATCHER --expect-vault "$VAULT" --dry
MODAL_PROFILE=OWNER_PROFILE modal run vault/script/deploy_sepolia.py --params P.json --freeze-authority 0xOWNER --watchers 0xWATCHER --expect-vault "$VAULT"
"$D" sh 'grep -q "^FERRATA_CHECKPOINT_PROVER=" /etc/ferrata/bridge.env || echo "FERRATA_CHECKPOINT_PROVER=0xYOUR_FEE_RECIPIENT" >> /etc/ferrata/bridge.env'
"$D" sh 'cat /var/lib/ferrata/bridge/addresses.json'   # the watcher and the relayer: fund each with 0.05 Sepolia ETH now
"$D" sh "/opt/ferrata/bin/ferrata-bridge-start --vault $VAULT --dry" | tee .scratch/bridge-start-dry.txt | grep -o '{"ok".*}' | tail -n 1 > .scratch/bridge-start-dry.json; [ -s .scratch/bridge-start-dry.json ] || cat .scratch/bridge-start-dry.txt; jq '{ok, stop, warnings, balances_wei, relayer_max_gas}' .scratch/bridge-start-dry.json   # the report, a refusal's reason included
jq -e '.ok == true and .dry == true and (.warnings | length) == 0 and .balances_wei.watcher >= 50000000000000000 and .balances_wei.relayer >= 50000000000000000' .scratch/bridge-start-dry.json > /dev/null || { echo "not ready: see the report above (its stop, a warning, or a balance under 0.05 Sepolia ETH)" >&2; false; }
"$D" sh "/opt/ferrata/bin/ferrata-bridge-start --vault $VAULT && /opt/ferrata/bin/ferrata-bridge-lez-init --send && /opt/ferrata/bin/ferrata-bridge-attestor setup && systemctl enable --now ferrata-bridge-attestor ferrata-bridge-import.timer"
```

The vault's address comes first, from the deployer's nonce, and that one value (`$VAULT`) is given to every command
after it: `deploy_core.py` creates, from the deployer's current nonce N, the verifier (N), the emergency stop (N+1), the
registry library (N+2), the vault (**N+3**) and the test token (N+4), and refuses to deploy unless the vault lands on
`--expect-vault` (`deploy_sepolia.py`'s docstring; its dry run prints the five predicted addresses). Nothing may be
sent from the deployer between the prediction and the deployment. The watcher and the relayer (`install-bridge.sh` made
their keys; `addresses.json`) must hold Sepolia ETH before the start: `ferrata-bridge-start` only warns about an empty
one and starts it anyway, and then neither checkpoints nor the watcher's transactions can be sent. The command before
the start is the gate: its `--dry` run (it reads the vault's code and slot 2 and both balances) must report `ok`, no
warning and at least 0.05 Sepolia ETH each (README's amount), or nothing is started; its report is kept in
`.scratch/bridge-start-dry.json` and shown (`stop`, `warnings`, `balances_wei`, `relayer_max_gas`), so a refusal says why. On v0.4.0 the same run also
refuses a relayer gas ceiling below 1,301,677, the padded node estimate allowed for the vault's first release under
Amsterdam's rules: a `FERRATA_MAX_GAS` line in `bridge.env` (read as systemd reads it) below that or, with none, an
installed relayer unit that sets less or nothing (the relayer's built-in 1,000,000); this tree's unit sets 1,400,000.
Its report names the ceiling as `relayer_max_gas` and its source as `relayer_max_gas_from` (`V040-LIVE-ROUNDTRIP.md` §1).

`ferrata-bridge-configure` writes `params.json` whole for `deploy_sepolia.py`: the ids, `lezConfigId`, and `lezConfig`,
the configuration whose hash is `lezConfigId` (bedrock genesis, channel, bridge header and image, chain, vault,
attestation root, salt), decoded from the 261-byte preimage `crown-driver config-id` wrote into `config.json` beside it;
it stops, leaving no `lezConfig`, unless that preimage hashes to the configId and names `--vault` and Sepolia
(`deploy/testnet/tests/test_v040_pins.py`'s `BridgeParams`: `deploy_core.py`'s own `config_id()` of the result is its
`lezConfigId`; an earlier tree's tool wrote no `lezConfig`, and `deploy_core.py` refuses such a file with `params: no
lezConfig`). `P.json` holds only public values (ids, the configuration, the zone's genesis state and thresholds); the
copy is compared by sha256 with the host's file, and the offline check above runs `deploy_core.py`'s functions on it before
either Modal command. Stop at any refusal.

`/opt/ferrata/bridge-v040-pins.sha256` holds the sha256 each file must have, written on the build workstation from the builds you reviewed (not computed on the host from the staged copies, which would make the installer's check vacuous): `ferrata-relayer`, `monitor`,
`crown-driver`, `realblocks-crown`, `ferrata_attestor` (the last two built with `lez-0-4-0`, `realblocks-crown` by
`checkpoint-chain/build.sh` as §1 says), `release.bin` (sha256
`d0fdcac9…`) and `checkpoint_b_lez040.bin` (after F-1: sha256 `2f388bdef700b28b361e91285c78b6e05604d4ef30567eab36d7e21da9be777c`,
453,500 bytes; the pre-F-1 binary `c6ce9c21…` must not be pinned).
The vault's parameters file follows `vault/script/params/sepolia-v040.template.json` (its rule (B) and release ids are
the ones above); `deploy_core.py` refuses a v0.4.0 id beside a release candidate's. The fork record
`vault/results/fork-rehearsal-v040/` is **pre-F-1**, not a rehearsal of this deployment: it used the old ids
`0xfb78cb93…`/`0x04a6ba29…`, `FerrataVault`, and 17-word two-argument submission. Its recipe
`vault/script/fork-rehearsal-31.sh` now fails at id resolution, and `vault/test/real/ZoneBridgeV040.t.sol` tests the
same old real seals. `vault/test/real/ZoneBridgeV040F1.t.sol` is the post-F-1 real-proof test. The post-F-1 fork rehearsal
with `FerrataVaultV040`, the new pair `0x250c31ce…`/`0x839ee9f3…`, and three-argument
`submitCandidate(c, prover, seal)` was run on 30 November by its own recipe, `vault/script/fork-rehearsal-v040-f1.sh`
(`fork-rehearsal-31.sh` stops at the old ids), and recorded as `vault/results/fork-rehearsal-v040-f1/` (FORK REHEARSAL 31
OK). It is a precondition, not advice: §2.0's `post-f1-rehearsal` gate fails without that record. The gate checks the record's files; it does not rerun the fork or re-verify
any seal or receipt, so the record is evidence only as far as the run that wrote it was the deployment tools' own. It
requires:
- `README.md`;
- `params.json` passing `vault/script/deploy_core.py`'s `programs()`, `config_id()` and `vault_contract()`, run by the
  gate, and the gate's own copies of `Run.check()`'s other parameter checks (they do not follow a later change there)
  (`programs()`:
  `checkpoint_b_lez040` with its own rule (A) program and `release_31`, no pre-F-1 id; `config_id()` of `lezConfig` equal
  to `lezConfigId`; `lezConfig` naming Sepolia and a recorded v0.4.0 bridge build, the only kind `deploy_core.py` pairs
  with `checkpoint_b_lez040`; `genesisState` and `lezConfigId` nonzero; 1 <= `tMin` <= `nMin`), with the ids this tree's
  post-F-1 record holds, for which `deploy_core.py` deploys `FerrataVaultV040`;
- `deployment.json` (forge's record), complete, on Sepolia, its vault at `lezConfig.vault`, and `deploy.txt`, the deploy
  tool's output, whose read-back of the vault's code names its contract (`vault contract  FerrataVaultV040`): that line
  is `deploy_core.py`'s `read_back` (what `deploy_sepolia.py --dry` prints against a fork), which
  `fork-rehearsal-31.sh`'s forge deployment does not print, so the post-F-1 recipe deploys with `deploy_core.py`'s
  checks and its --dry deployment against its own fork (`vault/script/fork_deploy.py`), which prints that read-back; the gate does not tie the read-back's or the
  transcript's fork to `deployment.json`'s (a record pieced together from two forks passes);
- in `transcript.txt`, each in one of the rehearsal's own `FERRATA_OK` messages (a line holding several is split at
  each `FERRATA_OK`, so a refusal beside a payment is not read as one): `submitCandidate(c, prover, seal)` naming its prover
  (`prover 0x…`), `finalizeAttested`, a release paid (`release N paid`), `claimOwed` by that prover paid a positive amount
  (`paid (wei) N`), a replay refused with `NullifierAlreadyUsed`; no `STOP:` line; `FORK REHEARSAL 31 OK` the last line.

(`deploy/testnet/tests/test_v040_pins.py`'s `test_post_f1_rehearsal`: a record with all of this passes; a wrong release
id, a pre-F-1 id, a non-Sepolia or B1-bridge configuration, rc3's programs, a vault elsewhere or of another contract, an
OK line followed by a STOP, and each missing piece of evidence fail.) The rehearsal itself must submit the checkpoint with
the configured `FERRATA_CHECKPOINT_PROVER`, finalise it, pay the releases and refuse a replay, as the pre-F-1 one did
for its vault.

Expected: dry and live vault deployments bind slot 2 to the new config id at `$VAULT`; the funding gate passes (`bridge-start --dry` prints `"ok": true`, no warning, both balances at least 0.05 Sepolia ETH); pairing/attestor setup creates fresh state, and the three bridge units become active. The old vault remains on Sepolia but is not part of this zone.

### 3.8 Gas-drop relayer: new seed, guest, account, and funding

**Sends:** `init` sends nothing; the operator's transfer to the relayer's account and `fund` send LEZ transactions (`fund` a proven private one); `start` starts the relayer, which from then on sends gas drops on its own; `start` also restarts the gateway.


The gas drop is chain-local too. `/opt/ferrata/programs/gasdrop.bin`, `ferrata`, `ferrata-gasdrop` and `seqnet-fund` are on
the host from §3.4 (`host-art.sha256`); substitute the new bridge header exactly as `programs.json` records it (no `Public/` prefix). `init` prints a fresh public account /0 and leaves terms paused. Fund that printed account from the new operator, shield the operating float, then start:

```sh
"$D" sh 'FERRATA_LEZ_TAG=v0.4.0 /opt/ferrata/bin/ferrata-gasdrop-setup init /opt/ferrata/programs/gasdrop.bin 200000000 NEW_BRIDGE_HEADER'
"$D" sh 'set -eu; RL="$(sed -n s/^FERRATA_RELAYER_LEZ_ACCOUNT=//p /etc/ferrata/gasdrop.env)"; RLK="$(sed -n s/^FERRATA_RELAYER_LEZ_INITIAL_KEY=//p /etc/ferrata/gasdrop.env)"; printf %s "$RLK" | grep -Eq "^00[0-9a-f]{64}$" || { echo "no typed initial key in /etc/ferrata/gasdrop.env" >&2; exit 1; }; runuser -u ferrata -- env XDG_CACHE_HOME=/opt/ferrata/cache RISC0_SERVER_PATH=/opt/ferrata/bin/r0vm /opt/ferrata/bin/ferrata-day1 transfer --from-key /var/lib/ferrata/keys/operator/payer.key --to "$RL" --to-pk "$RLK" --amount 20000000000 --rpc http://127.0.0.1:3040 --state /var/lib/ferrata/keys/operator/tool --wait 300; /opt/ferrata/bin/ferrata-gasdrop-setup fund 15000000000; /opt/ferrata/bin/ferrata-gasdrop-setup start; /opt/ferrata/bin/ferrata-gasdrop-setup status'
"$D" sh 'systemctl stop caddy ferrata-gateway'
```

On v0.4.0 a transfer to a never-used public account must name its typed initial key (LEZ PR 1135). `init` reads it from
the relayer's `ferrata keys` (a v0.4.0 build prints `  /0  <id>  initial key 00<64 hex>`) and records it as
`FERRATA_RELAYER_LEZ_INITIAL_KEY` beside `FERRATA_RELAYER_LEZ_ACCOUNT`; it stops if the key is missing or malformed (an rc
build of `ferrata`), and the second command stops before sending if the record has none. The operator's transfer then
names it (`ferrata-day1 transfer --to-pk`, 66 hex on v0.4.0). Tests: `deploy/testnet/tests/test_lez_tag.py`
(`GasdropRelayerKey`). `fund` runs `seqnet-fund`, which must be a v0.4.0 build (§2.2).

Expected: both units active, terms without `paused`, and a funded drop account. The amounts match `README.md`’s existing deployment; adjust them only as an announced policy change. Do not restore the rc3 seed, inbox, terms, or drops.

### 3.9 Site configuration and verification

**Sends:** the bridge's live round trip, run from [`V040-LIVE-ROUNDTRIP.md`](V040-LIVE-ROUNDTRIP.md) before ingress opens, sends what that runbook marks **SENDS** (a Sepolia deposit, LEZ imports, claim and burn, the relayer's checkpoint and release) and the prover's `claimOwed` below (Sepolia, the prover's key); the rest sends nothing itself: it opens ingress (caddy and the gateway, whose faucet then sends LEZ to whoever asks) and reads (`programs verify`, the `curl` checks; the receipt check reads a send you made yourself).


`handover` already reruns `install-web.sh`; repeat it after all ids are final (it restarts Caddy at its end: the same
command stops it again) and check the bridge settings the site now serves against the host's records:

```sh
"$D" sh 'set -e; FERRATA_LEZ_TAG=v0.4.0 /opt/ferrata/src/ferrata/deploy/testnet/install-web.sh /opt/ferrata/web.tar.gz; systemctl stop caddy ferrata-gateway'
"$D" sh "FERRATA_LEZ_TAG=v0.4.0 python3 -I /opt/ferrata/src/ferrata/deploy/testnet/web-config.py --check /srv/ferrata/www /var/lib/ferrata/rc3-$STAMP"
```

If `install-web.sh` stops at its config step ("a value carried from another network or vault"), it names the field,
the value and the host's own; Caddy is not restarted, and the live `wallet/config.json` is then the bundle's (empty
bridge settings). The value comes from the copy served after the last good run,
`/var/lib/ferrata/web-served/wallet-config.json`, which every later run fills back in. Read it beside the host's records,
and when its vault, configId, chain or `fromBlock` is not this network's, move that copy into the archive and run the
first command again (hand edits it held, such as deposits closed with `lezReady` false, are then made again on the
live file):

```sh
"$D" sh 'jq -c .bridge /var/lib/ferrata/web-served/wallet-config.json; grep -E "^FERRATA_(VAULT|FROM_BLOCK|CHAIN_ID)=" /etc/ferrata/bridge.env; jq -c "{vault, configId}" /var/lib/ferrata/bridge/config.json'
"$D" sh "mv /var/lib/ferrata/web-served/wallet-config.json /var/lib/ferrata/rc3-$STAMP/web-served-wallet-config.json.refused"
```

A stop that names the host's records instead ("no started bridge", or records that "contradict each other") means §3.7
is not complete: finish it; do not edit `bridge.env`, `config.json` or `params.json` by hand. (`test_install_web.py`:
a served copy naming rc3's vault is refused on every run until it is moved aside, then the run completes.)

The check (`web-config.py --check`, reads only) prints one line per field and stops unless each holds: the wallet's
`bridge.program` is `programs.json`'s `ferrata_bridge`; its `configId` is `config.json`'s (and `params.json`'s
`lezConfigId`); its `vault` is `bridge.env`'s `FERRATA_VAULT` in lower case (the vault `ferrata-bridge-start` started the
relayer and monitor with); `evmChainId` is 11155111; `fromBlock` is the vault's deployment block (`FERRATA_FROM_BLOCK`);
the explorer's `/config.json` names the same vault; and, given the rc3 archive, the vault and configId are none of the
rc3 network's (its `bridge.env` and its served wallet). Do not start Caddy or the gateway after a `FAIL`. `install-web.sh`
fills those wallet fields from the same records on v0.4.0, writes them in the same form (the vault in lower case) and
refuses a vault, chain, configId or `fromBlock` that differs from them, so a site it installed passes this check
(`deploy/testnet/tests/test_web_config.py`, `test_install_web.py`).

**Before Caddy starts: the bridge's live round trip, mandatory, with public ingress closed.** The checks of this
section cover programs, a client receipt and the faucet, not the bridge: no deposit, claim, checkpoint, release or
prover fee. Run [`V040-LIVE-ROUNDTRIP.md`](V040-LIVE-ROUNDTRIP.md) §2 (2.0 to 2.9) against the new network now, and
do not open ingress or announce completion until it ends with every check passing. Caddy stays stopped; the
workstation reaches the gateway (its `/rpc`, `/faucet` and `/relayer/gas-drop`, as the public site will serve them)
through an SSM port forward to its loopback port, which the security group does not expose (it admits 80 and 443 only,
served by Caddy):

```sh
"$D" sh 'systemctl start ferrata-gateway; systemctl is-active ferrata-gateway; ! systemctl is-active --quiet caddy'
aws ssm start-session --target "$IID" --document-name AWS-StartPortForwardingSession --parameters '{"portNumber":["8090"],"localPortNumber":["18090"]}'   # its own terminal, open throughout
export FERRATA_SEQUENCER=http://127.0.0.1:18090/rpc   # V040-LIVE-ROUNDTRIP.md §1's LEZ RPC; the CLI's gas drop is <its origin>/relayer/gas-drop
```

Two of that runbook's reads go through Caddy and fail while it is stopped: `"$D" status` (§2.0's pre-flight and §2.3's
first way to see the finality update: it fetches `https://$HOST/status/status.json`) and the site's `/programs.json`
(§2.10's record). Read the host's own files instead; do not start Caddy to read them. `ferrata-status` writes
`status.json` there every minute (its timer runs since §3.5), and `deploy-programs.sh publish` writes `programs.json`:

```sh
"$D" sh 'cat /srv/ferrata/www/status/status.json'   # in place of "$D" status
"$D" sh 'cat /srv/ferrata/www/programs.json'         # in place of https://$HOST/programs.json
```

Besides that runbook's §2.9 checks, record these, all on Sepolia (`$VAULT` the new vault, `$PROVER` the
`FERRATA_CHECKPOINT_PROVER` of §1/§3.7, `$SUBMIT_TX` the relayer's `submitCandidate` of the round trip's checkpoint).
The vault credits the checkpoint fee to the root's prover at each release (`FerrataRegistry`'s release payout, an
`OwedCredited` event), not at `finalizeAttested`: between the two `owed` is 0 and `claimOwed` would revert with
`NothingOwed`, so run the last three after §2.8's release:

```sh
cast decode-calldata 'submitCandidate((uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32),address,bytes)' "$(cast tx "$SUBMIT_TX" input --rpc-url "$SEPOLIA_RPC_URL")" | sed -n 2p   # = $PROVER: the three-argument post-F-1 submission
cast receipt "$SUBMIT_TX" status --rpc-url "$SEPOLIA_RPC_URL"                                                        # 1
cast call "$VAULT" 'owed(address,address)(uint256)' "$PROVER" 0x0000000000000000000000000000000000000000 --rpc-url "$SEPOLIA_RPC_URL"   # after the release (§2.8): the checkpoint fee, > 0 (0 before it)
cast send "$VAULT" 'claimOwed(address)' 0x0000000000000000000000000000000000000000 --keystore PROVER_KEYSTORE --password-file PROVER_PASSWORD_FILE --rpc-url "$SEPOLIA_RPC_URL"   # SENDS: the prover's key, ~60,000 gas
cast call "$VAULT" 'owed(address,address)(uint256)' "$PROVER" 0x0000000000000000000000000000000000000000 --rpc-url "$SEPOLIA_RPC_URL"   # 0 after the claim
```

Required before ingress: the checkpoint accepted (`submitCandidate` and `finalizeAttested` with status 1, the vault's
`finalState` the checkpoint's new state) under the post-F-1 program, naming `$PROVER`; the fee credited to `$PROVER` at
the release (`OwedCredited`) and paid out by its `claimOwed` (status 1, an `OwedClaimed` event); the release paid (status 1, `nullifierUsed` true for its
nullifier) and its replay refused with `NullifierAlreadyUsed`. Keep every transaction hash and the round trip's record
as V040-LIVE-ROUNDTRIP.md says. If any step fails, ingress stays closed: fix the network or roll back (§5) before any
user can deposit to the new vault.

Then, the round trip passed, open ingress and check locally and publicly:

```sh
"$D" sh 'systemctl start caddy ferrata-gateway; systemctl is-active caddy ferrata-gateway ferrata-updater ferrata-monitor'
FERRATA_LEZ_TAG=v0.4.0 "$D" programs verify
HOST="$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs[?OutputKey==`Hostname`].OutputValue' --output text)"
curl -fsS "https://$HOST/programs.json" | jq -e '.lez == "v0.4.0" and (.programs | length >= 2)'
curl -fsS "https://$HOST/config.json" > .scratch/v040-config.json && curl -fsS "https://$HOST/programs.json" > .scratch/v040-programs.json
python3 -I - .scratch/v040-config.json .scratch/v040-programs.json <<'EOF'
import json, sys   # the explorer's catalogue: LEZ v0.4.0's builds (lez/results/v0.4.0/ids-v0.4.0.tsv), the deployed accounts
c, p = (json.load(open(f)) for f in sys.argv[1:3])
rec = {r.split("\t")[0]: r.split("\t")[1:4] for r in open("lez/results/v0.4.0/ids-v0.4.0.tsv").read().splitlines()[1:]}
rows = {r["key"]: r for r in c["programs"]}
bad = [] if c.get("lez") == "v0.4.0" else [f"lez is {c.get('lez')}"]
bad += [f"{k}: {r.get('crate')} 0x{r.get('image_id')}" for k, r in rows.items()
        if ["0x" + str(r.get("image_id")), r.get("binary_sha256"), str(r.get("binary_bytes"))] != rec.get(r.get("crate"))]
bad += [f"known image {i}" for i in c.get("known_images", {}) if i not in {r.get("image_id") for r in rows.values()}]
bad += ["rc3's faucet account labelled"] if "ob15kRVNHFC2VxygSRqk55tLDeQ5bwTrvrbSYWkN1Gs" in c.get("accounts", {}) else []
for name, key in (("ferrata_attestation", "attestation"), ("ferrata_bridge", "bridge"), ("ferrata_consumer", "consumer"),
                  ("ferrata_holdings", "holdings"), ("ferrata_msg", "msg")):
    acct = ((p.get("programs") or {}).get(name) or {}).get("program_account")
    if acct and rows.get(key, {}).get("account") != acct:
        bad.append(f"{key}'s account is not programs.json's {name}")
print("config.json: " + ("OK" if not bad else "; ".join(bad)))
sys.exit(1 if bad else 0)
EOF
test "$(curl -fsS "https://$HOST/idl/ferrata_bridge.idl.json" | sha256sum)" = "$(sha256sum < idl/ferrata_bridge.idl.json)" && echo "bridge IDL: this tree's"
curl -fsS "https://$HOST/status/status.json" | jq '{lez,bedrock,attestation,alarms}'
# the two reads the v0.4.0 clients depend on: the version probe before any send, and a send's receipt
curl -fsS "https://$HOST/rpc" -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getSequencerStatus","params":[]}' | jq -e '.result'
curl -fsS "https://$HOST/rpc" -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getTransactionReceipt","params":["<a test send hash>"]}' | jq -e '.result.success'
"$D" sh 'tail -n 80 /var/log/ferrata/deploy-programs.log; tail -n 50 /var/log/ferrata/updater.log; tail -n 50 /var/log/ferrata/monitor.log'
```

Expected: `programs verify` succeeds; published program/instance ids match the new deployment; public `programs.json` says `v0.4.0`; the explorer's `/config.json` says `v0.4.0` and its catalogue names each program's v0.4.0 build (crate, image id, binary sha256 and size of `lez/results/v0.4.0/ids-v0.4.0.tsv`, the bridge `ferrata_bridge`, not B1's `0x847a4336…`), only those images as known, the deployed accounts, and no label on rc3's faucet account (it labels this network's faucet; `install-web.sh`'s `web-config.py` writes them so on v0.4.0 and refuses a `programs.json` image the record does not hold: `deploy/testnet/tests/test_web_config.py`); `/idl/ferrata_bridge.idl.json` is this tree's `idl/ferrata_bridge.idl.json`; all required services are `active`; head advances and there are no critical alarms; updater/monitor follow the new Sepolia instance. Test a newly generated wallet/account and a faucet claim to a never-used v0.4.0 account, with `public_key` in v0.4.0's form (the account's typed initial key: 66 hex, `00` and its public key, as the v0.4.0 web wallet sends it; the gateway refuses rc3's 64-hex form on v0.4.0), before announcing completion. `getSequencerStatus` must identify v0.4.0 (the wallet refuses to sign when it cannot read it), and the test send's receipt must report its success and fee. Keep LEZ’s own explorer on its documented SSM port forward; the public `/explorer/` bundle contains only the new chain.

What this tree has run on LEZ v0.4.0 (local, on a build box; none of it on the test network): the standalone
sequencer with LEZ's wallet, a public and a private transfer with receipts and a program deployed by `program-loader`
([`e2e/runs/zone-v040-standalone-1/`](../../e2e/runs/zone-v040-standalone-1/README.md)); a zone of four sequencers on
a node 0.4.0-rc.2 ([`zone-v040-four-keys-1/`](../../e2e/runs/zone-v040-four-keys-1/README.md)); the committee's
parameter vote and an unstake paid 69 node blocks (2 × `finality_depth` − 1) after its key's removal
([`zone-v040-vote-2/`](../../e2e/runs/zone-v040-vote-2/README.md)). The test network's own `local.json` genesis gives
`finality_depth` 35 too: an operator's full unstake on the redeployed network waits that long. The CI jobs' commands on
the box: `sequencer-zone-v040`, every step passing ([`e2e/runs/ci-zone-v040/`](../../e2e/runs/ci-zone-v040/README.md)),
and `sequencer-attest-v040`, every phase as designed with the live driver's private attestation applied
([`e2e/runs/ci-sequencer-attest-v040/`](../../e2e/runs/ci-sequencer-attest-v040/README.md): the attestation program
deployed, Init, period and finality updates, the scenarios, the consumption, the private account's pending credit
received and `AttestPrivately` proven for real). The bridge's whole round trip on a zone of four with real proofs
([`e2e/runs/zone-bridge-v040/`](../../e2e/runs/zone-bridge-v040/README.md): both claims, both burns, the attestors'
signatures, the rule (B) checkpoint, both releases paid by the vault). Beside this branch, at the integration: the
clients' v0.4.0 runs (`cli/results/v040-*`), the harness on v0.4.0 (`docs/port-v0.4.0/harness-a7a45cb6/`), and the
wallet's and explorer's replays. None of it is a deployment rehearsal.

**After §3.9: the Logos bridge module's v0.4.0 deployment entry.** The bridge module's network session
(`modules/ferrata_bridge_module/rust-lib/calls/src/net.rs`, `KNOWN`) serves only the deployments compiled into it and,
in a LEZ v0.4.0 build (feature `lez-040`), refuses at open any sequencer that does not answer `getSequencerStatus` as
v0.4.0 does; today's only entry is the rc3 network's. Once the new network's `/wallet/config.json` is final, give the
v0.4.0 build its own entry, and keep the rc3 entry for rc builds:

```rust
#[cfg(not(feature = "lez-040"))]
pub(crate) const KNOWN: &[Deployment] = &[/* the rc3 entry, unchanged */];
#[cfg(feature = "lez-040")]
pub(crate) const KNOWN: &[Deployment] = &[Deployment {
    name: "Ferrata's LEZ v0.4.0 test network (vault on Sepolia, RISC Zero 3.1)",
    bridge_program: "<bridge.program: the bridge program's account, base58>",
    // ferrata_bridge_040 (docs/image-ids.md): ferrata_wallet::deployed::F13_IMAGE_ID under lez-040, F13's claim layout
    // (no fee-schedule range); check it equals programs.json's bridge entry and the loader header on the network.
    bridge_image_id: "7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0",
    config_id: "<bridge.configId: 64 hex, no 0x>",
    evm_chain_id: 11_155_111,
    vault: "<bridge.vault: 40 hex, lower case, no 0x>",
    from_block: <bridge.fromBlock: the vault's deployment block>,
}];
```

Every value is read from the network's own `https://$HOST/wallet/config.json` (`.bridge.program`, `.configId`,
`.vault`, `.evmChainId`, `.fromBlock`), which is what the module compares field by field at open, and the image id from
`programs.json` and the program's loader header (`ferrata lez-read programs` or the explorer's registry page). The
module's tests built with `lez-040` use `KNOWN[0]`: with this entry their claim fixtures move from B1's layout (a range)
to F13's (none): `tests/network_session.rs`'s fixture and `net.rs`'s `b1_claim_*` tests take the F13 path under
`lez-040`. Then: `modules/scripts/v040-calls.sh SRC ferrata_bridge_module` (the module's tests on v0.4.0, all passing),
a new module package built with `lez-040`, and one session against the network before announcing it: open (its checks
list "LEZ: the network's sequencer runs LEZ v0.4.0"), the faucet for account /0 (its 66-hex initial key), a claim of a
test deposit and a burn, each applied.

## 4. What changes for users

- Generate wallets and accounts again with the v0.4.0 web wallet and v0.4.0 `ferrata`/LEZ wallet builds. Set a wallet-storage password. Do not import rc3 public keys or reuse rc3 account ids; old-key import derives a different, empty account.
- Public account ids change. Balances, private notes, name/message state, program accounts, and the Sepolia attestation instance are chain-local and start again. Request faucet funds for a new account with its typed initial key (66 hex: `00` and its public key), which the v0.4.0 web wallet sends; rc3's 64-hex form is refused on v0.4.0.
- Old transaction/explorer links are dead. The public explorer and site configuration show the new genesis onward; rc3 history exists only in the owner’s retained archive/snapshot. LEZ’s loopback explorer is available to the operator through SSM, not directly to users.
- Fees now follow v0.4.0 size/public-payer rules and receipts report payment; clients must understand them. Cross-zone messaging is unavailable. The bridge uses only the newly announced Sepolia vault; do not deposit to the rc3 vault.

## 5. Rollback to the complete rc3 network

Use the recorded `$SNAP` and `$STAMP`. First announce rollback and disable v0.4.0 units **before stopping the instance**, so they cannot mutate restored rc3 data at boot. Restore creates a replacement EBS volume (in-place snapshot restoration is not an EBS operation):

**Sends:** the AWS commands (the volume and its tags, which move the daily snapshots to the restored volume) and the restore command send nothing to any chain (the restore starts only the node, the sequencer, the indexer and the explorer); the command after it reads only. The last command starts rc3's writers, which from then on send on their own: the bridge relayer Sepolia transactions for any checkpoint or release job left in its restored queue (`submitCandidate`, `finalizeAttested`, `release`, paid by the relayer key's ETH), the updater LEZ transactions (the Sepolia instance's updates), the import timer LEZ imports, the topup timer Bedrock funding transfers, the gas-drop relayer LEZ drops and the gateway's faucet LEZ transfers to whoever asks; the bridge watcher (`ferrata-bridge-monitor`, the watcher key's ETH) `cancelCandidate` and `pauseCheckpoints`, and `revokeFrom` if its key is the freeze authority, on Sepolia whenever it judges the vault's pending candidate against the restored rc3 zone wrong (one the v0.4.0 relayer submitted among them); the prover client sends proof jobs to the remote prover, and caddy reopens ingress. Start them only after the read-only command shows the restored queues and the relayer's balance are what you expect. If the v0.4.0 relayer may have left a candidate open on the vault, leave `ferrata-bridge-monitor` out of the last command and start it on its own once you have read the vault's open candidates (its `CandidateSubmitted` events since the snapshot, then `candidates(bytes32)` for each new state): it would cancel any it judges wrong.

```sh
FERRATA_LEZ_TAG=v0.4.0 "$D" sh 'systemctl disable caddy ferrata-gasdrop ferrata-updater ferrata-monitor ferrata-bridge-relayer ferrata-bridge-monitor ferrata-bridge-prover ferrata-bridge-attestor ferrata-bridge-import.timer ferrata-topup.timer ferrata-status.timer ferrata-gateway ferrata-explorer ferrata-indexer ferrata-sequencer ferrata-node'
AZ="$(aws ec2 describe-instances --instance-ids "$IID" --query 'Reservations[0].Instances[0].Placement.AvailabilityZone' --output text)"
NEWVOL="$(aws ec2 create-volume --snapshot-id "$SNAP" --availability-zone "$AZ" --volume-type gp3 --encrypted --tag-specifications 'ResourceType=volume,Tags=[{Key=Project,Value=ferrata-testnet},{Key=Name,Value=ferrata-rc3-restored}]' --query VolumeId --output text)"
aws ec2 wait volume-available --volume-ids "$NEWVOL"
aws ec2 stop-instances --instance-ids "$IID" && aws ec2 wait instance-stopped --instance-ids "$IID"
aws ec2 detach-volume --volume-id "$VOL" && aws ec2 wait volume-available --volume-ids "$VOL"
aws ec2 attach-volume --instance-id "$IID" --volume-id "$NEWVOL" --device /dev/sdf && aws ec2 wait volume-in-use --volume-ids "$NEWVOL"
aws ec2 start-instances --instance-ids "$IID" && aws ec2 wait instance-running --instance-ids "$IID"
aws ec2 create-tags --resources "$NEWVOL" --tags Key=Snapshot,Value=ferrata-testnet-daily   # the daily snapshots follow the attached volume
aws ec2 delete-tags --resources "$VOL" --tags Key=Snapshot                                  # the detached one is kept, not snapshotted daily
aws ec2 describe-volumes --volume-ids "$VOL" "$NEWVOL" --query 'Volumes[].[VolumeId,Attachments[0].State,Tags[?Key==`Snapshot`]|[0].Value]' --output text
POLICY="$(aws dlm get-lifecycle-policies --target-tags Snapshot=ferrata-testnet-daily --query 'Policies[0].PolicyId' --output text)"; echo "$POLICY"
```

Expected from the last two: `$NEWVOL` `attached` with `ferrata-testnet-daily`, `$VOL` with none (`None`), and the stack's
policy id. `stack.yaml`'s Data Lifecycle Manager policy snapshots every volume tagged `Snapshot=ferrata-testnet-daily`
(`DailySnapshots`); `NEWVOL` is created without that tag, so without these two commands the daily snapshots would keep
capturing the detached `$VOL` while users write to `$NEWVOL`. After the next run (daily at 03:15 UTC), confirm its source
is the restored volume:
`aws ec2 describe-snapshots --owner-ids self --filters Name=tag:aws:dlm:lifecycle-policy-id,Values="$POLICY" --query 'sort_by(Snapshots,&StartTime)[-1].[SnapshotId,VolumeId,StartTime]' --output text`
must name `$NEWVOL`.

Wait for SSM, restore root-volume artifacts from the archived copy, install rc3 unit files, and start the chain's own services (node, sequencer, indexer, explorer), no writer yet. Restoring `/etc/ferrata` from the archive also drops v0.4.0's host tag record (`/etc/ferrata/lez-tag`), the gateway's `FERRATA_LEZ_TAG` line and the prover's program table. The prover's v0.4.0 drop-in sits outside `/etc/ferrata`, so the command removes it by name; left behind, it would point the rc3 prover at a table that no longer exists. An rc3 host has no `/opt/ferrata/lez-tag.sh` (its `provision.sh` predates it), so the archive copies it only if present:

```sh
"$D" sh "set -eu; A=/var/lib/ferrata/rc3-$STAMP; test -f \"\$A/opt/bin/sequencer_service\"; test -f /var/lib/ferrata/keys/operator/payer.key; rm -rf /opt/ferrata/bin /opt/ferrata/programs /opt/ferrata/explorer /opt/ferrata/explorer-site /opt/ferrata/src/ferrata /etc/ferrata /srv/ferrata/www; for p in bin programs explorer explorer-site; do cp -a \"\$A/opt/\$p\" /opt/ferrata/; done; cp -a \"\$A/opt/src/ferrata\" /opt/ferrata/src/; cp -a \"\$A/etc/ferrata\" /etc/; cp -a \"\$A/srv/www\" /srv/ferrata/; cp -a \"\$A/opt/provision.sh\" /opt/ferrata/; rm -f /opt/ferrata/lez-tag.sh; if [ -f \"\$A/opt/lez-tag.sh\" ]; then cp -a \"\$A/opt/lez-tag.sh\" /opt/ferrata/; fi; rm -f /etc/systemd/system/ferrata-bridge-prover.service.d/lez-v040.conf; install -m 644 /opt/ferrata/src/ferrata/deploy/testnet/host/systemd/* /etc/systemd/system/; systemctl daemon-reload; systemctl enable --now ferrata-node ferrata-sequencer ferrata-indexer ferrata-explorer"
"$D" sh 'systemctl is-active ferrata-node ferrata-sequencer; curl -fsS http://127.0.0.1:3040 -H "content-type: application/json" -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getLastBlockId\",\"params\":[]}"; echo; ls -la /var/lib/ferrata/bridge/relayer/inbox /var/lib/ferrata/bridge/prover/requests /var/lib/ferrata/gasdrop/inbox; . /etc/ferrata/bridge.env; R="$(python3 -I -c "import json; print(json.load(open(\"/var/lib/ferrata/bridge/addresses.json\"))[\"relayer\"])")"; echo "relayer $R: $(/opt/ferrata/bin/cast balance --ether "$R" --rpc-url "$FERRATA_ETH_RPC") Sepolia ETH"'
```

The read-only command lists the jobs the relayer, the prover and the gas-drop relayer would act on as soon as they start (any checkpoint or release job there is sent to Sepolia) and the relayer's balance. Move a job you do not want sent out of its directory first, then start the writers:

```sh
"$D" sh 'systemctl enable --now ferrata-updater ferrata-monitor ferrata-topup.timer ferrata-status.timer ferrata-bridge-attestor ferrata-bridge-import.timer ferrata-bridge-relayer ferrata-bridge-monitor ferrata-bridge-prover ferrata-gasdrop ferrata-gateway caddy; systemctl is-active ferrata-gateway caddy ferrata-bridge-relayer'
```

Expected: old chain height/state resumes and rc3 accounts, faucet, programs, explorer history, bridge, and old Sepolia vault work again. v0.4.0-only accounts and links disappear; users must use rc3 clients/accounts and not cross-import keys. Keep `$VOL` and `$NEWVOL` (the attached restored volume). CloudFormation still records the old `DataVolumeId`, and its `DataVolume` resource (`$VOL`) still carries the `Snapshot` tag in the template: record both drifts (the attachment and output, and the snapshot tag moved to `$NEWVOL` above) and reconcile the stack deliberately before any stack update (an update would put the tag back on `$VOL`) or later snapshot procedure.

## 6. What this tree does not yet provide for v0.4.0

The network **must not be moved** until `deploy/testnet/v040-gates.py` passes every gate (§2.0). On this tree, its
static gates pass (`selector`, `guest-records`, `publisher-pins`, `rule-b-accepted`, `private-attest`, `gas-drop`, and
`post-f1-rehearsal` on the record of 30 November, `vault/results/fork-rehearsal-v040-f1/`, §3.7: a check of its files,
not a rerun); the gates on staged artifacts need the owner's files, and these are still missing:

- **Host binaries and their records.** `ferrata-day1` and `ferrata-updater` have v0.4.0 code (built with v0.4.0
  selected; the updater's recorded-data tests and demo at the integration, `docs/port-v0.4.0/harness-a7a45cb6/`; the
  attestation program's Init, period and finality updates and the live driver's private attestation on v0.4.0,
  `e2e/runs/ci-sequencer-attest-v040/`). Their v0.4.0 builds are recorded in
  `lez/results/v0.4.0/host-binaries.sha256` (`host-binaries.md`: from `lez-040-core` `ab7d51c4`), the clients' tools in
  `cli/results/v040-box-builds-5/SHA256SUMS` (built and tested at `64a93fdc`, after `fce182ac`, so its `ferrata` writes
  the release journal the live round trip needs, after `f06af1af`, so the release-journal test it passed compares the
  rc3 build's bytes, with internal review C-8 and the relayer's C-18 to C-22; the gate takes none of
  `v040-box-builds-4`'s, built before C-18 to C-22, `v040-box-builds-3`'s CLI tools, built before C-8,
  `v040-box-builds-2`'s, built before `f06af1af`, or `v040-box-builds-1`'s, whose `ferrata` writes no journal, §2),
  `seqnet-fund` among them (`cli/v040/build.sh`'s release target leaves it out: build it as that record says). The `host-binaries` gate takes exactly the builds of the records `HOST_RECORDS` names, and of a clients' record only one built from a tree with internal review C-8 (`v040-box-builds-5`'s pass it, `v040-box-builds-3`'s fail it). `v040-box-builds-5` was built at `64a93fdc`, after
  the relayer's fixes of internal review C-18 to C-22 and the attestation monitor's came into this tree (30 November,
  `docs/security/internal-review-2026-11-27.md`); besides C-8 in the record's source, the gate requires the tests
  internal review names for C-18 to C-22 passing in the record's library session, so it refuses `v040-box-builds-4`,
  whose `ferrata-relayer` lacks them, as well as naming build-5 alone in `HOST_RECORDS`. Install the watcher and the
  attestation monitor from the same tree before the redeploy; `attest-monitor`
  has a record there too but no test against a running v0.4.0 host.
- **A rehearsal of the host itself.** The updater and monitor against a v0.4.0 sequencer as the host runs them, the
  published-account sweep, the gas drop (`ferrata-gasdrop-setup` records the relayer's typed initial key and §3.8 funds
  it with `--to-pk`, tested offline, never run), and the explorer's recursion fallback (rc3's only; its artifacts are
  not pinned if the download is refused). `ferrata-status` and `ferrata-bridge-identity` read only fields v0.4.0's
  blocks keep (`deploy/testnet/tests/test_host_blocks.py`); their live RPC behaviour is part of that rehearsal.
- **The staged artifacts:** the four site programs, the five bridge binaries and the three rule programs, the gas-drop
  guest and the site archive (§2.0's `--programs`, `--art`, `--bridge-bin`, `--programs31`, `--web`).
- **CI on GitHub.** `sequencer-zone-v040` and `sequencer-attest-v040` gate (no `continue-on-error`): GitHub ran each as
  `sequencer.yml` writes it at `82594a81`, every step passing (run 46193311538, `docs/port-v0.4.0/ci-seq-82594a81/`), and
  each passed every step on the build box at `61d40bde` (`e2e/runs/ci-zone-v040-gate-2/`,
  `e2e/runs/ci-sequencer-attest-v040-gate-2/`), trees whose files the jobs read equal this one's (`lez040-ci-gates`).
  `sequencer-roundtrip-v040` keeps `continue-on-error`, shown, not gating: GitHub's run passed it too, but files it builds
  from (`cli/`, `modules/`) changed since.
- The runbook itself has never been executed; only §3.7's installer command and the gates are tested
  (`deploy/testnet/tests/test_bridge_tag.py`, `test_v040_pins.py`).
