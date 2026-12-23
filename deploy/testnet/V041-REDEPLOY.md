# Moving the public test network from LEZ v0.4.0-rc3 to LEZ v0.4.1

**Not run by this project.** This is the owner’s planned whole-network regenesis, not an in-place upgrade, straight
from rc3 to v0.4.1 (not through v0.4.0). **Do not start this procedure until every gate passes:** `python3 -I
deploy/testnet/v040-gates.py --tag v0.4.1 --programs "$PROGRAMS_DIR" --art "$ART" --bridge-bin "$BRIDGE_BIN"
--programs31 "$P31" --web "$WEB_TGZ"` checks each gate of §2 and §6 against this tree and the staged artifacts (the
same gates script the v0.4.0 redeploy uses, its `--tag v0.4.1` running the same gates on v0.4.1’s records; without
`--tag` it stays the v0.4.0 redeploy’s, so always pass `--tag v0.4.1` here). It reads files, runs this tree's own tests
and record checks, and runs the staged `ferrata`, `ferrata_attestor` and `realblocks-crown` once each for their
read-only key and layout probes; no `aws`, no network; it exits 0 only when all of them pass (§2.0). Send the downtime
announcement through the network’s normal owner channel.

Where a step of the v0.4.0 redeploy is unchanged by v0.4.1, this page says so and sends you to
[`V040-REDEPLOY.md`](V040-REDEPLOY.md) rather than repeating it; where v0.4.1 changes something, the change is written
out here. Everything the two share — the stop-and-archive of rc3, the recovery snapshot, the rollback — is run exactly
as the v0.4.0 redeploy runs it.

## 1. What runs today and what changes

Today’s host runs the units and pinned artifacts in `deploy/testnet/README.md`: one Bedrock validator, one sequencer,
LEZ’s indexer/explorer, the gateway/faucet, attestation updater/monitor, and the Sepolia bridge services. The new
release starts a new Bedrock chain and a new LEZ chain. State is not carried over: no rc3 balance, account, program,
instance, transaction, or explorer link exists on v0.4.1.

| Piece | Today (rc3) | After (v0.4.1) | Why (LEZ PR) |
|---|---|---|---|
| LEZ | `v0.4.0-rc3`, `bafd07be0701398f9bc435f73ab05e9a7936c301` | `v0.4.1`, `347821138182b9daf09b5a8472ef003d959f51b2`; released 30 Nov 2026, 53 commits after v0.4.0 | release pin |
| Bedrock | Logos Blockchain 0.3.5-rc.1, `V1` settings | Logos Blockchain **0.4.0** (was 0.4.0-rc.2 for the v0.4.0 redeploy) through zone-sdk **v0.2.1** (`lez-v0.4.1`’s `Cargo.toml` pins the sdk at tag `v0.2.1`, its `Cargo.lock` the node at tag `0.4.0`, commit `445493b0…`), `V2` settings; fresh node state | 1160, 1174 |
| LEZ genesis/state | `reverted`; `exit_delay`; stake entries with public key/signature | receipts; `finality_depth`; stake entries with ownership id/witness and committee-voted parameters; regenesis — all as the v0.4.0 redeploy’s row (unchanged by v0.4.1) | 1107, 1026, 1089 |
| Genesis salt and zone | none: rc3’s genesis has no salt and its signatures bind no zone | the genesis config requires `salt` (32 bytes, hex; `GenesisConfig` has `deny_unknown_fields` and no default); `sequencer_service setup --create-channel` draws a fresh random salt into the home (v0.4.1’s `lez/sequencer/service/src/setup.rs:93`), the founding stakes sign under the channel id, and committee approvals (system upgrades, slashes) bind channel id **and** salt; the chain’s zone is sha256("/LEZ/v0.4/GenesisZone" ‖ channel_id ‖ genesis block hash) once genesis applies (`lez/chain_state/src/apply.rs:312`, `genesis_zone:322`), the channel id before it; RPC `getZoneId` returns it (`lez/sequencer/service/rpc/src/lib.rs:158`). A redeploy on the same channel gets a new salt, hence a new zone, so nothing signed for rc3 or for an earlier v0.4.1 chain verifies | 1168 |
| Public accounts | ids derived from public keys; 32-byte genesis keys | ids derive from typed initial keys; genesis keys are 33 bytes; make operator/faucet keys again — unchanged from the v0.4.0 redeploy’s row | 1135 |
| Wallet | rc3 import uses `--private-key`; storage sealed by a password, already in rc3 | import uses `--secret`; never import an rc3 key—it derives another, empty account; storage sealed as before. LEZ’s wallet reads the zone from its sequencer (`getZoneId`) or takes `zone_id` from its config (`lez/wallet/src/config.rs:43`); Ferrata’s clients (the web wallet’s `net.js`, `ferrata`’s `lezver.rs`, the bridge module) read `getZoneId` and sign for the zone, refusing to sign without one | 1135, 1168 |
| Proving/programs | risc0 3.0.5 and its image ids/program accounts | risc0 **3.1.0**, unchanged from v0.4.0 — but v0.4.1’s `lee_core` changes every Ferrata image id again: rebuild and redeploy all programs; initialise a new Sepolia instance. The loader refuses at deploy a program whose user ELF has more than 8 `PT_LOAD` segments or more than 4 MiB of summed `p_memsz` (`lee/program_loader/src/lib.rs:27,30`, `MAX_LOAD_SEGMENTS`, `MAX_LOADABLE_MEMORY`) | 1165 (caps), the port’s C9 (ids) |
| Fees/messaging | previous fee and cross-zone configuration | private transactions metered by size; a signing public account may pay a private fee; receipts report payment; cross-zone messaging removed — all as the v0.4.0 redeploy’s row (unchanged by v0.4.1) | 1044, 1080, 1107, 1147 |
| Bridge | Sepolia vault bound to rc3 configuration and rule (A)/(B) | new configuration and new vault, pinning the v0.4.0 checkpoint programs (the box below); initialise pairing again | 1168 plus the vault deployment |

### The bridge’s programs and contract on v0.4.1: kept, new, and the condition

> **Kept, unchanged from the v0.4.0 redeploy:** the rule (B) and rule (A) checkpoint programs
> `checkpoint_b_lez040` (`0x839ee9f3…`, post-F-1) and `checkpoint_lez040` (`0x250c31ce…`), the segment program
> `segment_lez040` (`0xaced869a…`, verified inside both, unchanged by F-1), the release program `release_31`
> (`0xf279af41…`, it reads the burn tree, not LEZ blocks), the attestor and `realblocks-crown` builds (the checkpoint
> crates’ cargo feature `lez-0-4-0`: v0.4.1’s blocks encode as v0.4.0’s, `zl_lez_layout` in
> `checkpoint/attestor/zone-lib.sh`, so the checkpoint crates are not rebuilt for v0.4.1), and the vault contract
> `FerrataVaultV040` (18-word journals with the checkpoint-fee prover at word 17).
>
> **New:** the vault is deployed new, paired with the v0.4.1 bridge program build `0xb6cafbf7…`
> (`lez/results/v0.4.1/ids-v0.4.1.tsv`): `vault/script/deploy_core.py`’s `LEZ041_BRIDGES` joins `LEZ040_BRIDGES` in
> `V040_GENERATION_BRIDGES`, so a LEZ configuration naming v0.4.1’s bridge build pins `checkpoint_b_lez040` and deploys
> `FerrataVaultV040` (its `vault_contract()`); the bridge program itself is the v0.4.1 build, and the attestation
> program’s Sepolia instance is initialised against it.
>
> **The condition:** the kept programs carry over only if a v0.4.1 zone confirms that the block layout the checkpoint
> parser reads is unchanged (ADR 0067, `docs/decisions/0067-lez-v041-is-a-selector-tag-of-v040s-generation.md`;
> `docs/port-v0.4.1.md` row C10). Its evidence is the local round trip over a v0.4.1 zone with real proofs, recorded
> as [`e2e/runs/zone-bridge-v041/`](../../e2e/runs/zone-bridge-v041/README.md): four v0.4.1 sequencers on a Logos Blockchain 0.4.0 node, the v0.4.0 parser accepting every inscribed
> block, the checkpoint proven by `checkpoint_b_lez040` and both releases accepted and paid by `FerrataVaultV040` on
> a local anvil. §2.0’s `roundtrip-v041` gate is that evidence made a hard gate: the record exists and its check
> `python3 -I scripts/verify.py lez041-run-zone-bridge` passes — it does on this tree. The condition holds for a local
> zone; the redeploy's own live round trip (§3.9) is its first test on the public chain.

Internal review F-1 (the checkpoint-fee recipient committed as journal word 17, `FerrataVaultV040` crediting the
prover the proof names, three-argument `submitCandidate(c, prover, seal)`) is unchanged from the v0.4.0 redeploy:
read [`V040-REDEPLOY.md`](V040-REDEPLOY.md) §1’s F-1 paragraphs; the prover choice and the
`FERRATA_CHECKPOINT_PROVER` step of §3.7 below assume them.

Ferrata’s programs on v0.4.1 (all built from this tree with `lez/scripts/lez-select.sh v0.4.1`; ids as RISC Zero 3.1.0
computes them; every id is new, and none is v0.4.0’s or rc3’s):

| Piece | v0.4.1 build | Image id | Record |
|---|---|---|---|
| attestation program | `ferrata_lez.bin` | `0x2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2` | `lez/results/v0.4.1/image-ids.md` |
| bridge program | `ferrata_bridge.bin` (neither rc3’s B1 nor v0.4.0’s) | `0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c` | same |
| holdings, consumer | `ferrata_holdings.bin`, `ferrata_consumer.bin` | `0xe1bd89e788bc6c718f0c8ca7b6aaa2e512165cb916614ea31feb2b25c888449d`, `0x45c10b5f7bf0f25b008e8e29ed93c0507d021c040bb861e86c3b94feded21093` | same |
| names, messages | `ferrata_names.bin`, `ferrata_msg.bin`, `ferrata_msg_v2.bin` | `0x59d30e4a719dc6bc09538f8733e266c6ef98a137f69c5465d17f5f7a20bbd90c`, `0x67f5bad7292059c90693595796fe49343f3036fddee36ce3fabf8536b8f07cb9`, `0x2269a3f38d5e185f81353b86bdf80f0453fc316f1930292d4e2b656b9fdc5319` | same |
| rule (B) checkpoint, after F-1 — unchanged from v0.4.0 | `checkpoint_b_lez040.bin` | `0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b` | `docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/` (ADR 0067) |
| rule (A) checkpoint, after F-1 — unchanged from v0.4.0 | `checkpoint_lez040.bin` | `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f` | same |
| segment (verified inside both; unchanged) | `segment_lez040.bin` | `0xaced869adae255d5595f0f6c4ae20fdb30d2aa9a69a9ca3250bba0df3aa9557d` | same |
| release (unchanged: it reads the burn tree, not LEZ blocks) | `release.bin` (`release_31`) | `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd` | `docs/image-ids.md` |
| attestor, input builder | `ferrata_attestor`: in `checkpoint/`, `cargo build --release --locked --features lez-0-4-0 -p ferrata-attestor` — the same feature and build as the v0.4.0 redeploy’s; `realblocks-crown`: the chain build `ferrata-bridge-checkpoint` needs (`--parent-state`), `FERRATA_LEZ_TAG=v0.4.0 deploy/testnet/checkpoint-chain/build.sh SRC` (`ferrata_attestor layout` and `realblocks-crown --layout` print `v0.4.0`, which is what a v0.4.1 zone’s blocks encode as) | - | `checkpoint/attestor/tests/lez_0_4_0*.rs` |
| vault parameters and contract | `vault/script/params/sepolia-v040.template.json` (unchanged; `deploy_core.py` pairs a v0.4.1 zone’s configuration with `checkpoint_b_lez040` and `release_31` and deploys `FerrataVaultV040`, `LEZ041_BRIDGES` in `V040_GENERATION_BRIDGES`) | - | `scripts/test_deploy_sepolia.py` |

The loader’s caps (LEZ #1165): on v0.4.1 `deploy-programs.sh` and `deploy-extra-programs.sh` refuse a program whose
user ELF is over either cap before anything is planned or paid (`lez/scripts/load-limits.py`, which reads the ELF as
the loader does), so §3.6’s step cannot pay for a deploy LEZ would refuse. Every Ferrata guest is under both: at most
5 `PT_LOAD` segments of 8 and 0.48 MiB of 4 MiB (`lez/results/v0.4.1/image-ids.md`, each guest measured).

LEZ’s own built-in programs and its privacy circuit change on v0.4.1 too: the binaries in its tree
(`artifacts/lee/privacy_preserving_circuit/privacy_preserving_circuit.bin` and
`artifacts/lez/programs/{bridge,clock,fee,sequencer_stake,system_upgrader}.bin`) all differ from v0.4.0’s (their
sha256s on the v0.4.1 tree: circuit `7c6fdebb140a4af30fdcab9c2234886360e088d93a840747cceb54bd8dcbdcae`, bridge
`255007edbff1b80ae4a11a2f2265a0dadc0be729e4580681ff456ee784c7c926`, clock
`15bd3eb0eef66a2960f06cba62ad5ede544a632d2383abcdb00feb2460830375`, fee
`ce96fdaacdf8b5ca529be48a83309151096806b4746d33ddab9d55e566ac3c98`, sequencer_stake
`e70385029f253e10ef2b63333d2725fc56c6e7b6362b032d232f4feb697ae631`, system_upgrader
`491569eb60e25854df1b879046d84bf9e93d86f58d81f6dbe7d08bde916fff34`). **This tree pins none of their image ids
anywhere**: the explorer’s registry page and the wallet read them from the chain (`getProgramIds`;
`deploy/testnet/web/explorer/assets/registry_builtins.js`, `rpc.js`), the wallet names rc3’s circuit id only as rc3’s
tell (`settings.js`), and `scripts/verifylib` holds no id of them. So the redeploy writes no pin for them: record what
the chain serves after genesis (§3.5), and where a value must be pinned, measure it from LEZ v0.4.1’s own artifacts —
`r0vm --elf upstream/lez-v0.4.1/artifacts/lee/privacy_preserving_circuit/privacy_preserving_circuit.bin --id` — never
carry v0.4.0’s over. The note keystream is keyed by the post-state’s commitment on v0.4.1 (LEZ #1165,
`docs/port-v0.4.1.md` C3): a note a v0.4.0 client encrypts is not what a v0.4.1 client decrypts.

Evidence boundary: the supplied upstream snapshots confirm the `V2` settings, the genesis-key, receipt, stake-layout,
`finality_depth` and `--secret` forms (as the v0.4.0 redeploy’s §1 says) and v0.4.1’s salt, zone, `getZoneId` and
loader-cap forms (`lez-v0.4.1`’s `setup.rs`, `apply.rs`, `rpc/src/lib.rs`, `program_loader/src/lib.rs`, read for this
page) and the round trip over a v0.4.1 zone that confirms the kept checkpoint programs (the box above). The clients’
v0.4.1 build records exist (`cli/results/v041-box-builds-1` and `-2`, 2 December 2026), and §2.0's gates, run on the
build machine with every folder staged, pass (`docs/port-v0.4.1/gates-e7e59947/`). These boundaries do not make reuse of
old state or keys safe.

## 2. Before you start: hard gates

Work from a reviewed, committed tree containing the v0.4.1 ports; `deploy.sh bundle` archives `HEAD`, not uncommitted
edits. Set artifacts on the build workstation:

```sh
export ART=/path/to/v041-host-binaries PROGRAMS_DIR=/path/to/v041-programs WEB_TGZ=/path/to/v041-web.tar.gz
export BRIDGE_BIN=/path/to/v041-bridge-binaries P31=/path/to/v040-rule-programs   # §2.3: the five bridge binaries; release.bin, checkpoint_b_lez040.bin, checkpoint_lez040.bin — v0.4.0's, kept
export FERRATA_LEZ_TAG=v0.4.1 D="$(git rev-parse --show-toplevel)/deploy/testnet/deploy.sh" STACK="${STACK:-ferrata-testnet}"
git status --short                         # no uncommitted source/dependency/deployment changes
```

0. **Every gate, checked.** Run the gates script with `--tag v0.4.1` on the reviewed tree and the staged artifacts; it
   prints one line per gate (`PASS`, `FAIL` and why, or `NOT CHECKED` when an option was not given) and exits 0 only
   when all pass. Do not continue past a `FAIL` or a `NOT CHECKED`:

   ```sh
   python3 -I deploy/testnet/v040-gates.py --tag v0.4.1 --programs "$PROGRAMS_DIR" --art "$ART" --bridge-bin "$BRIDGE_BIN" --programs31 "$P31" --web "$WEB_TGZ"
   ```

   Its gates are the v0.4.0 redeploy’s on v0.4.1’s records: `selector` (v0.4.1 a selector tag with its lockfile patch,
   `lez/lockfiles/v0.4.1.patch`), `guest-records` (the 15 LEZ program records of
   `lez/results/v0.4.1/ids-v0.4.1.tsv`, the v0.4.0 checkpoint guests’ and `release_31`’s — unchanged, §1’s table),
   `programs` (each staged site program is the recorded v0.4.1 build, no B1 bridge, no v0.4.0 build), `publisher-pins`
   (`deploy.sh bundle`, `deploy-programs.sh` and the day-one kit pin v0.4.1’s programs on v0.4.1, and the deploy
   scripts refuse a program over LEZ v0.4.1’s loader caps before anything is planned or paid, LEZ #1165),
   `host-binaries` (the host’s tools, `seqnet-fund` included, each a build a committed v0.4.1 record names
   — `cli/results/v041-box-builds-*/SHA256SUMS` or `lez/results/v0.4.1/host-binaries.sha256`, the record’s own checks
   with it — and a `ferrata` that prints v0.4.0’s typed initial key, the key form unchanged on v0.4.1), `bridge-binaries`
   (the attestor and `realblocks-crown` read v0.4.0’s blocks — the layout a v0.4.1 zone’s blocks encode as; the rule
   programs and `release.bin` are the recorded v0.4.0 builds), **`roundtrip-v041`** (the record
   `e2e/runs/zone-bridge-v041/` of the round trip over a v0.4.1 zone with real proofs exists and its check
   `python3 -I scripts/verify.py lez041-run-zone-bridge` passes: the evidence of the kept checkpoint programs, §1’s
   box; it passes on this tree), `rule-b-accepted` (the
   v0.4.0 zone’s historical pre-F-1 record, unchanged), `post-f1-rehearsal` (`deploy_core.py`’s v0.4.1 pairing —
   `LEZ041_BRIDGES` holding v0.4.1’s bridge build, `LEZ040_BRIDGES` not widened — and this redeploy’s vault and
   programs rehearsed on a Sepolia fork with the v0.4.1 zone round trip as its fixture, in
   `vault/script/fork-rehearsal-v040-f1.sh`’s shape: the record `vault/results/fork-rehearsal-v041-f1/`, made by
   `vault/script/fork-rehearsal-v041.sh` on 1 December 2026 — **recorded, so this gate passes today** (its README
   holds what it shows: the vault the v0.4.1 zone’s configuration names, the fork rehearsal ending `FORK REHEARSAL 31
   OK` in 26 s; the v0.4.0 record `vault/results/fork-rehearsal-v040-f1/` is that redeploy’s, not this one’s),
   `private-attest` (the live driver’s private attestation applied on the tag’s zone: the
   record `e2e/runs/ci-sequencer-attest-v041/`, as the v0.4.0 redeploy’s gate reads
   `e2e/runs/ci-sequencer-attest-v040/`: CI’s `sequencer-attest-v041` job, its commands run on the build machine on
   1 December 2026, every phase as designed, so this gate passes today), `gas-drop` and `web` (as the v0.4.0 redeploy’s, on
   this tree’s site), and `zone-pins` (the site’s configuration pins this chain’s zone id, LEZ #1168:
   `web-config.py`, run with stand-ins on v0.4.1, writes the wallet config’s `zoneId` from the host record
   `/var/lib/ferrata/status/zone/zone-id.txt` — §3.5, recorded after genesis, and the zone id, not the genesis salt
   beside it — refusing to write a config without it, and the wallet’s bundled client (`net.js`, `app.js`) reads that
   key and pins it, refusing a network answering another zone before anything is signed; the gate names which half
   is missing). Tests: `deploy/testnet/tests/test_v041_pins.py` and `deploy/testnet/tests/test_v041_gates.py`. The
   items below say how to make each gate pass.

1. **Selector/manifests/lockfiles and all program binaries.** `lez/scripts/lez-select.sh v0.4.1` must succeed. The 15
   v0.4.1 guest records exist (`lez/results/v0.4.1/image-ids.md`, §1’s table). Rebuild the reviewed tree with v0.4.1
   selected and stage the binaries. The publisher pins must take v0.4.1’s builds on v0.4.1: `deploy.sh bundle` packs
   `ferrata_lez.bin`, `ferrata_bridge.bin` (this tree’s v0.4.1 bridge, neither B1 nor v0.4.0’s),
   `ferrata_holdings.bin` and `ferrata_consumer.bin` with their v0.4.1 sha256s; `deploy-programs.sh` gives the day-one
   kit that bridge and publishes it as `programs.json`’s `ferrata_bridge`; `lez/testnet04/day1.sh` checks v0.4.1’s ids;
   the site reads that entry and serves `idl/ferrata_bridge.idl.json` (`deploy/testnet/tests/test_v041_pins.py`,
   `test_v041_install_paths.py`’s `InstallWebIdl`). On this tree those pins are written and §2.0’s `publisher-pins` gate passes; no artifact is
   approved for deployment before the `programs` gate passes on the staged binaries. Verify, rather than trusting
   filenames:

   ```sh
   lez/scripts/lez-select.sh v0.4.1 && test "$(lez/scripts/lez-select.sh --show)" = v0.4.1
   test -d lez/lockfiles && test -n "$(find lez/lockfiles -maxdepth 1 -name '*v0.4.1*' -print -quit)" && grep -F '3.1.0' docs/image-ids.md
   ( cd "$PROGRAMS_DIR" && sha256sum -c SHA256SUMS )
   for f in ferrata_lez ferrata_bridge ferrata_holdings ferrata_consumer; do   # v0.4.1's bridge guest: ferrata_bridge (0xb6cafbf7…)
     test -s "$PROGRAMS_DIR/$f.bin" && r0vm --elf "$PROGRAMS_DIR/$f.bin" --id
   done
   python3 -I lez/scripts/load-limits.py "$PROGRAMS_DIR"/*.bin   # v0.4.1's loader caps: exits 1 on a guest over one (the guests only: the dir also holds SHA256SUMS)
   python3 -I scripts/verify.py lez041-image-ids           # the table, its record and the drivers' pins agree
   ```

   Record each output beside `lez/results/v0.4.1/image-ids.md`; each id must be its v0.4.1 value. Redeploy every
   additional site program too (holdings, consumer, names, messages, and any others in the current `/programs.json`).

2. **Ferrata services and users’ clients.** As the v0.4.0 redeploy’s §2.2 — read
   [`V040-REDEPLOY.md`](V040-REDEPLOY.md) §2.2; everything there holds for v0.4.1 (typed 33-byte genesis keys, the
   final RISC Zero dependencies, the gated host artifacts and their records, `seqnet-fund`, internal review C-8) —
   with two v0.4.1 additions: the clients (`ferrata`, the web wallet, the bridge module) must be **v0.4.1 builds**
   (cargo feature `lez-041`, which implies `lez-040`) whose version probe reads `getZoneId` after
   `getSequencerStatus` and refuses a network of another tag before anything is signed (`cli/src/lezver.rs`, the web
   wallet’s `net.js`); and their build records are v0.4.1’s: `cli/results/v041-box-builds-1/` and `-2/`
   (`v040-box-builds-4`’s form, without build-5’s own guards; the gate takes the last for its record checks, the relayer’s C-18 to C-22 tests among them) with
   `lez/results/v0.4.1/host-binaries.sha256` — what the `host-binaries` gate reads. Stage `$ART` from the last
   record's build (or make a new numbered record with its own `build.sh`, best `v040-box-builds-5`’s, which has those
   guards).
   The `ferrata` build must print each public account’s typed initial key (`ferrata keys`:
   `  /0  <id>  initial key 00<64 hex>`; the form is unchanged from v0.4.0), which §3.8’s funding needs.

   ```sh
   miss=0; for f in ferrata-day1 ferrata-updater attest-monitor ferrata ferrata-relayer ferrata-gasdrop seqnet-fund; do if [ -x "$ART/$f" ]; then echo "staged: $ART/$f"; else echo "STOP: not an executable: $ART/$f" >&2; miss=1; fi; done; [ "$miss" = 0 ]   # each one printed, and the block fails if any is missing
   for f in "$ART"/* "$BRIDGE_BIN"/*; do printf '%s %s\n' "$f" "$(objdump -T "$f" 2>/dev/null | grep -o 'GLIBC_[0-9.]*' | sort -V | tail -n 1)"; done   # the host is Ubuntu 24.04: no symbol newer than GLIBC_2.39 (the box builds need 2.39 at most)
   sha256sum "$ART/ferrata-day1" "$ART/ferrata-updater" "$ART/attest-monitor" "$ART/ferrata" "$ART/gasdrop.bin" "$WEB_TGZ"
   test -s "$WEB_TGZ" && tar -tzf "$WEB_TGZ" >/dev/null
   ```

3. **Bridge.** Stage the same three rule programs as the v0.4.0 redeploy (§1’s table: `checkpoint_b_lez040.bin`,
   `checkpoint_lez040.bin`, `release.bin`, as R0BF programs — all unchanged from v0.4.0) and the installer’s five
   binaries, of which three are v0.4.0’s unchanged and two are **v0.4.1 builds**. Unchanged: `ferrata_attestor` and
   `realblocks-crown`, the builds with `checkpoint/`’s cargo feature `lez-0-4-0` (`cargo build --release --locked
   --features lez-0-4-0 -p ferrata-attestor`, and `-p realblocks --bin realblocks-crown`) — `install-bridge.sh` runs
   each once and refuses one that does not print `v0.4.0`, which is what a v0.4.1 zone’s blocks encode as, so the
   refusal is right on v0.4.1 too — and `monitor`, which reads the zone only through the node view it is given
   (`ferrata-bridge-nodeview`’s JSON document, itself a python script: no LEZ dependency, no tag feature — the
   monitor’s build does not change with the tag), so the v0.4.0 redeploy’s binary is the right one. The v0.4.1 builds:
   `crown-driver` (feature `lez-041`: under it the driver speaks the v0.4.1 bridge program `0xb6cafbf7…` and refuses
   any other, `lez/crown/driver/src/crown.rs:222` `BRIDGE_IMAGE_ID`, `check_bridge_image` at `:232` — the check
   `ferrata-bridge-configure`’s `crown-driver config-id` makes, so a v0.4.0 crown-driver stops §3.7 there) and
   `ferrata-relayer` (the same binary is the gas-drop relayer, whose unit runs it with `--sequencer`
   (`host/systemd/ferrata-gasdrop.service`), and with a sequencer the relayer checks the network’s LEZ at startup and
   refuses another tag before anything is sent, `cli/src/relayerd.rs:1995`, `cli/src/lezver.rs:134` `check_for`: a
   v0.4.0 build would stop §3.8’s gas drop; the bridge relayer’s own unit passes no sequencer and its sends are
   Sepolia’s). **No gate checks the two today**: the `bridge-binaries` gate checks that the five are ELF files, that
   the attestor and `realblocks-crown` read v0.4.0’s layout (and the chain build), and that the rule programs and
   `release.bin` are the recorded builds — never which build `crown-driver` or `ferrata-relayer` is — and the
   `host-binaries` gate checks `$ART`’s relayer against the v0.4.1 records, not `$BRIDGE_BIN`’s: the staged sha256s
   are the operator’s pins (`FERRATA_BRIDGE_PINS`), which `install-bridge.sh` itself verifies before installing
   anything. The `roundtrip-v041` gate (§2.0)
   must pass: the round trip over a v0.4.1 zone with real proofs, recorded as `e2e/runs/zone-bridge-v041/`, its check
   `python3 -I scripts/verify.py lez041-run-zone-bridge` passing — the condition of §1’s box, which this tree meets. On
   v0.4.1, `install-bridge.sh` takes every artifact’s sha256 from the operator’s pins file (`FERRATA_BRIDGE_PINS`,
   in `sha256sum` format, naming the five binaries, `release.bin` and the rule (B) program
   `FERRATA_BRIDGE_CHECKPOINT_B` once each; rc3’s pins are never used), the rule (A)/(B) and release image ids
   (`FERRATA_CHECKPOINT_IMAGE_A`, `FERRATA_CHECKPOINT_IMAGE_B`, `FERRATA_RELEASE_IMAGE_ID` — v0.4.0’s values,
   unchanged) and checks all of them before installing anything (`deploy/testnet/tests/test_bridge_tag.py`, its
   `test_v041_takes_the_operator_s_pins_before_installing` running the installer under the v0.4.1 tag). Write
   those values from the v0.4.0 records before this step. Stage them on the host as `/opt/ferrata/bridge-v041-bin` and
   `/opt/ferrata/programs/31-v040` after stopping the network.

4. **Recovery.** Unchanged from the v0.4.0 redeploy’s §2.4: read [`V040-REDEPLOY.md`](V040-REDEPLOY.md) §2.4 and run
   its commands as written (the AWS stack, volumes and snapshots are the same).

## 3. Procedure

Run from the reviewed tree. `deploy.sh` sources `lez-tag.sh` (which knows v0.4.1: commit `34782113…`, r0vm 3.1.0,
Bedrock 0.4.0, wallet import `--secret`) and injects the selection into `provision`, `run`, and `programs` over SSM.
**Export `FERRATA_LEZ_TAG=v0.4.1` in the workstation shell for every invocation, including separate SSM sessions.**
`deploy.sh sh` does not forward it: put `FERRATA_LEZ_TAG=v0.4.1` explicitly inside each remote command that invokes a
testnet script. In particular, `run install` reaches `provision.sh install`, then `install.sh`, with the variable set.

### 3.1 Announce, record rc3, and stop writes

Unchanged from the v0.4.0 redeploy: run [`V040-REDEPLOY.md`](V040-REDEPLOY.md) §3.1 as written (the timers, the writers,
the quiesce check and the public-RPC check are the same; keep `$STAMP` for rollback).

### 3.2 Archive rc3, then snapshot the stopped data volume

Unchanged from the v0.4.0 redeploy’s §3.2 (read it; the archive command and its checks are the same), with the
snapshot’s description and tag naming v0.4.1:

```sh
SNAP="$(aws ec2 create-snapshot --volume-id "$VOL" --description "Ferrata rc3 before v0.4.1 $STAMP" --tag-specifications 'ResourceType=snapshot,Tags=[{Key=Project,Value=ferrata-testnet},{Key=Name,Value=ferrata-rc3-pre-v041}]' --query SnapshotId --output text)"
```

Everything else — the archive before the snapshot, `sync`, `ARCHIVE-INFO`, `snapshot-completed`, the 100% progress —
is as the v0.4.0 redeploy runs it. The old volume and snapshot are never deleted by this runbook. The salt and the
zone id of the new chain are made after this archive (§3.5) and are not in it; record them separately there.

### 3.3 Keep rc3 state aside

Unchanged from the v0.4.0 redeploy: run [`V040-REDEPLOY.md`](V040-REDEPLOY.md) §3.3 as written (the moved directories,
the `/etc/ferrata` files, the served-config caution and `test_install_web.py` all hold for v0.4.1: a carried rc3 vault
or configId stops the site install the same way).

### 3.4 Fetch and build v0.4.1

**Sends:** nothing to any chain (uploads to the artifact bucket, builds on the host).

Upload the v0.4.1 source/programs/site, then provision in stages, as the v0.4.0 redeploy’s §3.4 does (read it; the
`bundle`/`run` sequence and the host-artifact gating are the same). **On this tree the step stops at the first
command** unless `$ART` holds recorded v0.4.1 builds: `deploy.sh bundle` checks the seven programs against
`lez/results/v0.4.1/ids-v0.4.1.tsv`, then runs the `host-binaries` gate with `--tag v0.4.1` on `ART_DIR` and packs
and uploads the host artifacts only if it passes. `deploy.sh run` does
on v0.4.1 what it does on v0.4.0 (`deploy.sh`’s `run` case): the host’s installed rc3-era `provision.sh` fetches this
tree, whose `provision.sh` and `lez-tag.sh` then replace it before the fetch runs again, and `pipefail` makes a failed
stage stop the run; `provision.sh fetch` installs the host artifacts only after checking each against v0.4.1's own
build records (`install_host_art`).

```sh
PROGRAMS_DIR="$PROGRAMS_DIR" ART_DIR="$ART" WEB_TGZ="$WEB_TGZ" FERRATA_LEZ_TAG=v0.4.1 "$D" bundle
FERRATA_LEZ_TAG=v0.4.1 "$D" run toolchain build-zone build-ferrata build-explorer
"$D" sh 'set -eu; h="$(git -C /opt/ferrata/src/upstream/lez-v0.4.1 rev-parse HEAD)"; [ "$h" = 347821138182b9daf09b5a8472ef003d959f51b2 ] || { echo "STOP: the v0.4.1 source is at $h, not 347821138182b9daf09b5a8472ef003d959f51b2" >&2; exit 1; }; echo "the v0.4.1 source is at $h"; /opt/ferrata/bin/r0vm --version; cat /opt/ferrata/bin/bedrock/metadata.json; cat /opt/ferrata/bin/zone.sha256 /opt/ferrata/bin/ferrata.sha256 /opt/ferrata/bin/explorer.sha256; cat /opt/ferrata/bin/host-art.sha256; ls /opt/ferrata/programs'
```

Expected: the exact commit, r0vm **3.1.0** (unchanged from v0.4.0), Bedrock **0.4.0** (not 0.4.0-rc.2: v0.4.1’s node is
the release, through zone-sdk v0.2.1), all stages `done`, and recorded sums. On v0.4.1 the bundle carries §3.6’s three
other programs (`ferrata_names`, `ferrata_msg`, `ferrata_msg_v2`, each checked against
`lez/results/v0.4.1/ids-v0.4.1.tsv`) and the gated host artifacts (`ART_DIR`: `ferrata`, `ferrata-gasdrop`,
`seqnet-fund`, `gasdrop.bin`) — `deploy.sh bundle` checks the seven programs against `lez/results/v0.4.1/ids-v0.4.1.tsv`,
and its host-artifact branch runs the `host-binaries` gate (`--tag v0.4.1`) on them before anything is packed or
uploaded; `provision.sh fetch` checks them against the v0.4.1 build records before installing. The host builds its
own `ferrata-day1`,
`ferrata-updater` and `attest-monitor` from the bundled source (`build-ferrata`, with `lez-select.sh v0.4.1` applied
by `provision.sh fetch`), and `ferrata-relayer` comes with the bridge binaries under the pins of §3.7. A selector,
dependency, monitor, updater, or recursion-artifact failure stops the migration; restore service from §5 rather than
improvising on the live host.

### 3.5 New keys, genesis, node, and sequencer — and the chain’s salt and zone

**Sends:** as the v0.4.0 redeploy’s §3.5 (read it): `run install` starts the node, the sequencer, the indexer, the
explorer, the status timer and the topup timer, the gateway with its faucet and caddy; it sends live Bedrock funding
transfers and the published test accounts’ LEZ sweep. `install.sh` opens the gateway and caddy only after
`ferrata-devmode-check` shows the sequencer verifies receipts; the commands after it stop caddy and the gateway again
before any check.

```sh
FERRATA_LEZ_TAG=v0.4.1 "$D" run install
"$D" sh 'systemctl stop caddy ferrata-gateway'
"$D" sh 'set -eu; grep -Fx v0.4.1 /var/lib/ferrata/keys/operator/payer.key.tag /var/lib/ferrata/keys/faucet/payer.key.tag; test "$(for k in operator faucet; do jq -r .payer_public_key "/var/lib/ferrata/keys/$k/accounts.json"; done | grep -Ec "^00[0-9a-f]{64}$")" = 2 || { echo "typed keys: not 2" >&2; exit 1; }; echo "typed keys: 2"; grep "^  0: !V2$" /var/lib/ferrata/node/deployment-settings.yaml; systemctl is-active ferrata-node ferrata-sequencer ferrata-indexer; /opt/ferrata/bin/ferrata-devmode-check; curl -fsS http://127.0.0.1:18080/leader/aged-notes | jq -e ".count > 0"; curl -fsS http://127.0.0.1:3040 -H "content-type: application/json" -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getLastBlockId\",\"params\":[]}" | jq -e ".result >= 2"'
```

Expected: two `v0.4.1` markers, `typed keys: 2` (66 hex each — the form is v0.4.0’s, unchanged), `V2`, three `active`
lines, the dev-mode check’s line, leader aged notes, height at least 2. `install.sh` creates the keys/genesis (the
genesis config now needs its `salt`: `sequencer_service setup --create-channel` draws a fresh random one into the
home, `setup.rs:93`), copies the `V2` settings, funds the fresh Bedrock key and starts node/sequencer; no manual
import is needed. Keep public ingress closed until programs and site are ready. The `payer.key.tag` markers must say
`v0.4.1`: `install.sh` writes them on v0.4.1 (`deploy/testnet/tests/test_v041_install_paths.py`), so the check
above holds as written; do not paper over a different value by hand.

**The genesis salt and the zone id.** Record both now, once, and keep them with the network’s records; nothing on the
host writes them for you (this tree’s zone scripts record them for their own runs — `zone/genesis-salt.txt`
(`checkpoint/attestor/zone-bridge.sh:487`, `zone.sh:89`) and the zone-id fact (`zone-v040.sh:133`) — but no host
script does):

```sh
"$D" sh 'set -eu; S="$(python3 -I -c "import json; print(json.load(open(\"/var/lib/ferrata/sequencer/sequencer_config.json\"))[\"genesis\"][\"salt\"])")"; printf %s "$S" | grep -Eq "^[0-9a-f]{64}$" || { echo "no v0.4.1 genesis salt in the sequencer home" >&2; exit 1; }; install -d -o ferrata -g ferrata -m 755 /var/lib/ferrata/status/zone; printf "%s\n" "$S" > /var/lib/ferrata/status/zone/genesis-salt.txt; Z="$(curl -fsS -m 10 -H "content-type: application/json" -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getZoneId\",\"params\":[]}" http://127.0.0.1:3040 | python3 -I -c "import json,sys; print(json.load(sys.stdin)[\"result\"])")"; printf %s "$Z" | grep -Eq "^[0-9a-f]{64}$" || { echo "no zone id from the sequencer (getZoneId)" >&2; exit 1; }; printf "%s\n" "$Z" > /var/lib/ferrata/status/zone/zone-id.txt; chown ferrata:ferrata /var/lib/ferrata/status/zone/genesis-salt.txt /var/lib/ferrata/status/zone/zone-id.txt; echo "the chain was created with genesis salt $S; its zone is $Z"'
```

The salt is the one `setup --create-channel` drew into the home (`/var/lib/ferrata/sequencer`): only the channel’s
creator’s config records it. The zone id is what `getZoneId` answers (64 lower-case hex digits, no `0x`): the zone
every signature of the chain is bound to, sha256("/LEZ/v0.4/GenesisZone" ‖ channel id ‖ genesis block hash). A
committee approval binds the channel id and this salt; the founding stakes signed under the channel id (the zone
before genesis). **A redeploy on the same channel draws a new salt, hence a new zone: nothing signed for the rc3
network or for an earlier v0.4.1 chain verifies on this one** — transactions, approvals and in-flight signatures from
before the redeploy are dead, in both directions.

Which clients read `getZoneId` and which take the zone from configuration: LEZ’s own wallet reads it from its
sequencer, or takes `zone_id` from its config (`lez/wallet/src/config.rs:43`); the web wallet reads it with the version
and signs nothing without it (`deploy/testnet/web/wallet/lez041.js`, `net.js`); the explorer reads and shows it
(`assets/rpc.js`); `ferrata` probes it after `getSequencerStatus` and refuses another tag before anything is signed
(`cli/src/lezver.rs`); the bridge module does the same
(`modules/ferrata_bridge_module/rust-lib/calls/src/net.rs`); the live driver reads the channel id (kept beside its run
as `records/channel-id.txt`, for `verify` to replay without the sequencer) and signs through LEZ’s wallet, which reads
the zone, its follower replaying genesis in the channel’s zone (`lez/live/driver/src/live.rs:140`,
`follower.rs:130`); the gateway forwards `getZoneId` on v0.4.1
(`deploy/testnet/host/bin/ferrata-gateway`, without which every client would read the network as v0.4.0 and sign for
no zone). The site’s configuration (`deploy/testnet/web-config.py`, which `install-web.sh` runs) writes the explorer’s
`/config.json` (the node release, the programs catalogue, the vault) and the wallet’s `wallet/config.json` (the
network label, the programs, the bridge settings).

**Pinning the zone id.** Without a pin every client signs for whatever zone the network answers; with one, a client
refuses a network that answers another zone (a re-genesis, a wrong endpoint) before anything is signed. Pin the zone
just recorded (`/var/lib/ferrata/status/zone/zone-id.txt`) in each, once genesis is final:

- the web wallet: `"zoneId": "<the zone id>"` in the served `wallet/config.json` (the page passes it to `net.js`
  `connect`, which turns the page read-only for good, naming both zones, if the network answers another; a malformed
  value stops the page at its settings). `web-config.py` writes it from this record on v0.4.1 (`install-web.sh` runs
  it), refuses to write any file without the record or with one that is not 64 lower-case hex digits, and
  `web-config.py --check` compares the served value with the record. `run install` above therefore serves only the
  placeholder page on v0.4.1 (`install.sh` installs the staged site once the record exists), and §3.6’s `handover`,
  which reruns `install-web.sh`, installs the site with the pin: record the zone id before §3.6, and check the page
  refuses another zone;
- `ferrata` and the host tools built from cli/ (the relayer, `seqnet-fund`): `FERRATA_ZONE_ID=<the zone id>` in their
  environment (`cli/src/lezver.rs`: checked where the version is, at every signing path, and by `ferrata lez-version`,
  which an operator runs to see the pin hold before anything is sent). No host script, unit or env file sets it today
  — the host’s services that sign on LEZ either do not read it (`ferrata-day1`, `ferrata-updater`, lez/updater/
  sequencer builds, which take the zone from the chain) or run with it unset (the gas-drop relayer, a cli/ build: a
  `FERRATA_ZONE_ID` line in `/etc/ferrata/gasdrop.env`, its unit’s `EnvironmentFile`, pins it), so the line is the
  operator’s to add — after §3.8’s `ferrata-gasdrop-setup init`, which writes that file afresh (a line added
  earlier is gone), then `systemctl restart ferrata-gasdrop`;
- the Logos bridge module: the v0.4.1 deployment entry's `zone_id` (after §3.9);
- LEZ’s own wallet (`lez/wallet/src/config.rs:43`): its config’s `zone_id`.

What this tree does not yet pin is in §6.

### 3.6 Programs: plan, fund, run, publish, handover

**Sends:** as the v0.4.0 redeploy’s §3.6 (read it): `plan`, `publish` and `verify` read only; `fund` sends LEZ
transfers; `run` deploys the attestation and bridge programs, initialises the Sepolia instance and sends one
attestation; `handover` moves the updater under systemd and reruns `install-web.sh`; `deploy-extra-programs.sh`
deploys each program it is given.

```sh
FERRATA_LEZ_TAG=v0.4.1 "$D" programs plan
FERRATA_LEZ_TAG=v0.4.1 "$D" programs fund
FERRATA_LEZ_TAG=v0.4.1 "$D" programs run
FERRATA_LEZ_TAG=v0.4.1 "$D" programs publish
FERRATA_LEZ_TAG=v0.4.1 "$D" programs handover
```

Check the plan before funding: fresh payer/daemon ids and v0.4.1’s image ids, the attestation program
`0x2a01b42b…` and the bridge `0xb6cafbf7…` (§1), not rc3’s `0x816d1fef…`/`0x847a4336…` and not v0.4.0’s
`0x95a93abf…`/`0x7e39359d…`. The day-one kit’s checks and `deploy-programs.sh`’s pins are v0.4.1’s, not rc3’s B1
(`lez/testnet04/day1.sh`, `deploy-programs.sh`, `deploy/testnet/tests/test_v041_pins.py`).
**The loader’s caps (LEZ #1165): on v0.4.1 `deploy-programs.sh` and `deploy-extra-programs.sh` refuse a program
whose user ELF has more than 8 `PT_LOAD` segments or more than 4 MiB of summed `p_memsz` before anything is planned
or paid** (`lez/scripts/load-limits.py`; `deploy/testnet/tests/test_load_limits_guard.py`). Every Ferrata guest is under
both (§1). `publish` writes the bridge as `programs.json`’s `ferrata_bridge`. `handover` must print `active` for
updater and monitor.

Deploy all remaining programs from their updated ids, then publish again:

```sh
"$D" sh 'FERRATA_LEZ_TAG=v0.4.1 /opt/ferrata/src/ferrata/deploy/testnet/deploy-extra-programs.sh ferrata_holdings=/opt/ferrata/programs/ferrata_holdings.bin:0xe1bd89e788bc6c718f0c8ca7b6aaa2e512165cb916614ea31feb2b25c888449d ferrata_consumer=/opt/ferrata/programs/ferrata_consumer.bin:0x45c10b5f7bf0f25b008e8e29ed93c0507d021c040bb861e86c3b94feded21093 ferrata_names=/opt/ferrata/programs/ferrata_names.bin:0x59d30e4a719dc6bc09538f8733e266c6ef98a137f69c5465d17f5f7a20bbd90c ferrata_msg=/opt/ferrata/programs/ferrata_msg.bin:0x67f5bad7292059c90693595796fe49343f3036fddee36ce3fabf8536b8f07cb9 ferrata_msg_v2=/opt/ferrata/programs/ferrata_msg_v2.bin:0x2269a3f38d5e185f81353b86bdf80f0453fc316f1930292d4e2b656b9fdc5319'
FERRATA_LEZ_TAG=v0.4.1 "$D" programs publish
"$D" sh 'systemctl stop caddy ferrata-gateway'
```

The ids are `lez/results/v0.4.1/ids-v0.4.1.tsv`’s; the five binaries are in `/opt/ferrata/programs/` already. Add a
`NAME=/absolute/file.bin:0xIMAGE` argument for every other program the current `/programs.json` lists (their v0.4.1
ids are in the same record). The script verifies each id with r0vm, refuses a guest over the loader’s caps on v0.4.1,
and records new immutable accounts; it never migrates program state.

### 3.7 New bridge vault and configuration (no reuse)

**Sends:** as the v0.4.0 redeploy’s §3.7 (read it): the vault’s deployment sends Sepolia transactions from the
deployer’s key (after its dry run, which sends nothing); `ferrata-bridge-start` starts the relayer, the monitor and
the prover, which send on their own; `ferrata-bridge-lez-init --send` sends the bridge’s LEZ initialisation; the
attestor signs, sending nothing.

Only after §2’s bridge gates pass — **including `roundtrip-v041`** — use the installer and a newly predicted vault
address, following the v0.4.0 redeploy’s §3.7 throughout (the deployer check, the nonce prediction, the
`--dry`-then-live Modal deployment, `FERRATA_CHECKPOINT_PROVER`, the watcher and relayer funding, the
`ferrata-bridge-start --dry` gate with its `relayer_max_gas` report). `install-bridge.sh`, `ferrata-bridge-configure`
and the other tag-gated host tools take v0.4.1 (`deploy/testnet/tests/test_v041_install_paths.py` holds each with
stand-ins); what differs on v0.4.1 is only the ids the configuration carries and the directory names:

```sh
DEPLOYER=0x79A95aE9A3f9000eb41F7CBAB6a6F97826895C07   # deploy_sepolia.py's DEPLOYER (it refuses another ETH_FROM); SEPOLIA_RPC_URL: a public endpoint
grep -Fq "DEPLOYER = \"$DEPLOYER\"" vault/script/deploy_sepolia.py || { echo "deploy_sepolia.py names another deployer" >&2; false; }
N="$(cast nonce --block latest "$DEPLOYER" --rpc-url "$SEPOLIA_RPC_URL")"
test "$N" = "$(cast nonce --block pending "$DEPLOYER" --rpc-url "$SEPOLIA_RPC_URL")" || { echo "the deployer has a pending transaction: wait" >&2; false; }
VAULT="$(cast compute-address "$DEPLOYER" --nonce "$((N + 3))" | awk '{print $NF}')"; echo "the vault will be $VAULT (the deployer's nonce $N + 3)"
"$D" sh 'FERRATA_LEZ_TAG=v0.4.1 FERRATA_BRIDGE_PINS=/opt/ferrata/bridge-v041-pins.sha256 FERRATA_BRIDGE_CHECKPOINT_B=checkpoint_b_lez040.bin FERRATA_CHECKPOINT_IMAGE_A=0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f FERRATA_CHECKPOINT_IMAGE_B=0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b FERRATA_RELEASE_IMAGE_ID=0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd /opt/ferrata/src/ferrata/deploy/testnet/install-bridge.sh /opt/ferrata/bridge-v041-bin /opt/ferrata/programs/31-v040 '"$VAULT"
"$D" sh 'FERRATA_LEZ_TAG=v0.4.1 FERRATA_CHECKPOINT_IMAGE_A=0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f FERRATA_CHECKPOINT_IMAGE_B=0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b /opt/ferrata/bin/ferrata-bridge-configure --vault '"$VAULT"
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
          "lezConfig names v0.4.1's bridge build": str(c["bridgeImageId"]).lower() in core["LEZ041_BRIDGES"],
          "the post-F-1 programs and release_31 (v0.4.0's, kept)": (p["checkpointImageIdB"], p["checkpointImageIdA"], p["releaseImageId"])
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

The differences from the v0.4.0 redeploy’s §3.7:

- The checkpoint and release ids are v0.4.0’s, **kept** (§1’s box): `FERRATA_CHECKPOINT_IMAGE_A`
  `0x250c31ce…`, `FERRATA_CHECKPOINT_IMAGE_B` `0x839ee9f3…`, `FERRATA_RELEASE_IMAGE_ID` `0xf279af41…`; the staged rule
  programs are the same binaries (`/opt/ferrata/programs/31-v040`), and the attestor and `realblocks-crown` are the
  same `lez-0-4-0` builds (their `layout` prints `v0.4.0`, which a v0.4.1 zone’s blocks encode as).
- `lezConfig` names **v0.4.1’s** bridge build `0xb6cafbf7…` (the bridge program this zone runs), and
  `deploy_core.py`’s `V040_GENERATION_BRIDGES` pairing rule (`LEZ041_BRIDGES`) pins `checkpoint_b_lez040` and deploys
  `FerrataVaultV040` for it — the offline P.json check above uses `LEZ041_BRIDGES`, so a v0.4.0 bridge build in the
  configuration is refused here. The vault’s parameters file is still
  `vault/script/params/sepolia-v040.template.json` (unchanged).
- The pins file is `/opt/ferrata/bridge-v041-pins.sha256`, holding the sha256 each file must have, written on the
  build workstation from the builds you reviewed (not computed on the host from the staged copies, which would make
  the installer’s check vacuous): `ferrata-relayer` and `crown-driver` the **v0.4.1 builds** of §2.3, `monitor` the
  v0.4.0 redeploy’s (unchanged), and `realblocks-crown`, `ferrata_attestor` built with `lez-0-4-0`
  (`realblocks-crown` by `checkpoint-chain/build.sh` as §1 says), `release.bin`
  (sha256 `d0fdcac9…`) and `checkpoint_b_lez040.bin` (after F-1: sha256
  `2f388bdef700b28b361e91285c78b6e05604d4ef30567eab36d7e21da9be777c`, 453,500 bytes; the pre-F-1 binary `c6ce9c21…`
  must not be pinned).
- `crown-driver` and `ferrata-relayer` are the v0.4.1 builds, as §2.3 says (under `lez-041` the driver speaks the
  bridge’s v0.4.1 build and refuses the v0.4.0 one, `lez/crown/driver/src/crown.rs`; the relayer checks the network’s
  LEZ where a sequencer is passed, `cli/src/lezver.rs`); the relayer gas ceiling and everything else in the v0.4.0
  redeploy’s §3.7 are unchanged. The fork-rehearsal record is v0.4.1’s own, not the v0.4.0 redeploy’s: `vault/results/fork-rehearsal-v041-f1/`,
  the same recipe (`vault/script/fork-rehearsal-v040-f1.sh`’s shape) with the v0.4.1 zone round trip as its fixture —
  recorded (1 December 2026, `FORK REHEARSAL 31 OK`), and §2.0’s `post-f1-rehearsal` gate passes on it.

Expected: dry and live vault deployments bind slot 2 to the new config id at `$VAULT`, the vault’s read-back names
`FerrataVaultV040`; the funding gate passes; pairing/attestor setup creates fresh state, and the three bridge units
become active. The old vault remains on Sepolia but is not part of this zone.

### 3.8 Gas-drop relayer: new seed, guest, account, and funding

Unchanged from the v0.4.0 redeploy: run [`V040-REDEPLOY.md`](V040-REDEPLOY.md) §3.8 as written, with
`FERRATA_LEZ_TAG=v0.4.1` in each remote command. v0.4.1 keeps v0.4.0’s key form (the typed initial key, 66 hex;
LEZ’s `signing_keys.rs` is byte-identical between the tags), so the relayer’s
`FERRATA_RELAYER_LEZ_INITIAL_KEY` recording and the `--to-pk` funding work the same; `seqnet-fund` must be a v0.4.1
build (§2.2). `ferrata-gasdrop-setup` takes v0.4.1
(`deploy/testnet/tests/test_v041_install_paths.py`).

### 3.9 Site configuration and verification

**Sends:** the bridge’s live round trip, run from [`V041-LIVE-ROUNDTRIP.md`](V041-LIVE-ROUNDTRIP.md) before ingress
opens (its v0.4.1 deltas of [`V040-LIVE-ROUNDTRIP.md`](V040-LIVE-ROUNDTRIP.md) §2: the same deposits, imports, claim
and burn, checkpoint and release, signed for this chain’s zone), sends what that runbook marks **SENDS**; the
prover’s `claimOwed` (Sepolia, the prover’s key); the rest sends nothing itself: it opens ingress (caddy and the
gateway, whose faucet then sends LEZ to whoever asks) and reads.

`install-web.sh` and `web-config.py` take v0.4.1 (`web-config.py`’s `BRIDGE_KEY` names `ferrata_bridge`, its
catalogue record is `lez/results/v0.4.1/ids-v0.4.1.tsv`, its node release `0.4.0`, its network label `v0.4.1` and
its `--check` reads a v0.4.1 host’s tag record — `deploy/testnet/tests/test_v041_install_paths.py` holds each with
stand-ins). They write what the v0.4.0 redeploy’s §3.9 writes (`wallet/config.json`’s and the explorer’s
`config.json`’s bridge settings from the host’s own records, the catalogue from
`lez/results/v0.4.1/ids-v0.4.1.tsv`, the node release `0.4.0`, and a `--check` that refuses any value that is not
this network’s), and on v0.4.1 the wallet’s `zoneId` from §3.5’s record (refusing to write without it). The run is
the v0.4.0 redeploy’s §3.9 with these differences:

```sh
"$D" sh 'set -e; FERRATA_LEZ_TAG=v0.4.1 /opt/ferrata/src/ferrata/deploy/testnet/install-web.sh /opt/ferrata/web.tar.gz; systemctl stop caddy ferrata-gateway'
"$D" sh "FERRATA_LEZ_TAG=v0.4.1 python3 -I /opt/ferrata/src/ferrata/deploy/testnet/web-config.py --check /srv/ferrata/www /var/lib/ferrata/rc3-$STAMP"
```

- The wallet’s `bridge.program` is `programs.json`’s `ferrata_bridge` (the v0.4.1 build’s account); the explorer’s
  `/config.json` says `v0.4.1` and its catalogue names each program’s v0.4.1 build (crate, image id, binary sha256 and
  size of `lez/results/v0.4.1/ids-v0.4.1.tsv`, the bridge `ferrata_bridge` at `0xb6cafbf7…`), only those images as
  known, the deployed accounts, and no label on rc3’s faucet account.
- The rest of §3.9’s checks (`programs verify`, `programs.json`’s tag, the IDL, the receipt check, the logs) are the
  v0.4.0 redeploy’s, with `v0.4.1` in place of `v0.4.0` and the catalogue read from
  `lez/results/v0.4.1/ids-v0.4.1.tsv`; its python block compares the explorer’s `/config.json` against that table.

**Before Caddy starts: the bridge’s live round trip, mandatory, with public ingress closed.** Run
[`V041-LIVE-ROUNDTRIP.md`](V041-LIVE-ROUNDTRIP.md) §2 (2.0 to 2.9) against the new network now — the v0.4.1 deltas of
[`V040-LIVE-ROUNDTRIP.md`](V040-LIVE-ROUNDTRIP.md): the same steps, its LEZ-side transactions signed for this chain’s
zone — and do not open ingress or announce completion until it ends with every check passing. Caddy stays stopped; the
workstation reaches the gateway through an SSM port forward to its loopback port, as the v0.4.0 redeploy’s §3.9 does
(read it; the port-forward command, the `FERRATA_SEQUENCER` export, the two reads that go through Caddy and their
file reads instead, and the Sepolia-side prover-fee records are unchanged). Required before ingress: the checkpoint
accepted under the post-F-1 program, naming the prover; the fee credited at the release and paid out by `claimOwed`;
the release paid and its replay refused. If any step fails, ingress stays closed: fix the network or roll back (§5)
before any user can deposit to the new vault.

Then, the round trip passed, open ingress and check locally and publicly, as the v0.4.0 redeploy’s §3.9 does, with the
catalogue from `lez/results/v0.4.1/ids-v0.4.1.tsv` and the version probes the v0.4.1 clients depend on —
`getSequencerStatus` must answer (it tells v0.4.0-family from rc3) and `getZoneId` must answer (it tells v0.4.1 from
v0.4.0; the wallet refuses to sign when it cannot read the zone, so check it through the gateway, which forwards it on
v0.4.1); record what `getProgramIds` answers (§1). Test a newly generated wallet/account and a faucet claim to a
never-used v0.4.1 account, with `public_key` in the typed initial key form (66 hex, unchanged from v0.4.0; the gateway
refuses rc3’s 64-hex form on v0.4.1), before announcing completion:

```sh
HOST="$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs[?OutputKey==`Hostname`].OutputValue' --output text)"   # as the v0.4.0 redeploy’s §3.9
curl -fsS "https://$HOST/rpc" -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getSequencerStatus","params":[]}' | jq -e '.result'
curl -fsS "https://$HOST/rpc" -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getZoneId","params":[]}' | jq -e '.result | test("^[0-9a-f]{64}$")'
curl -fsS "https://$HOST/rpc" -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getProgramIds","params":[]}' | jq -e '.result'   # record what it answers (§1)
```

**After §3.9: the Logos bridge module’s v0.4.1 deployment entry.** The bridge module’s network session
(`modules/ferrata_bridge_module/rust-lib/calls/src/net.rs`, `KNOWN`) serves only the deployments compiled into it and,
in a LEZ v0.4.1 build (feature `lez-041`), refuses at open any sequencer that does not answer `getSequencerStatus`
and `getZoneId` as v0.4.1 does. Once the new network’s `/wallet/config.json` is final, give the v0.4.1 build its own
entry, and keep the rc3 entry for rc builds:

```rust
#[cfg(not(feature = "lez-040"))]
pub(crate) const KNOWN: &[Deployment] = &[/* the rc3 entry, unchanged */];
#[cfg(all(feature = "lez-040", not(feature = "lez-041")))]
pub(crate) const KNOWN: &[Deployment] = &[/* the v0.4.0 entry, as the v0.4.0 redeploy wrote it */];
#[cfg(feature = "lez-041")]
pub(crate) const KNOWN: &[Deployment] = &[Deployment {
    name: "Ferrata's LEZ v0.4.1 test network (vault on Sepolia, RISC Zero 3.1)",
    bridge_program: "<bridge.program: the bridge program's account, base58>",
    // ferrata_bridge (lez/results/v0.4.1/ids-v0.4.1.tsv): the v0.4.1 build's image id; check it equals
    // programs.json's bridge entry and the loader header on the network.
    bridge_image_id: "b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c",
    config_id: "<bridge.configId: 64 hex, no 0x>",
    evm_chain_id: 11_155_111,
    vault: "<bridge.vault: 40 hex, lower case, no 0x>",
    from_block: <bridge.fromBlock: the vault's deployment block>,
    // the chain's zone (§3.5's /var/lib/ferrata/status/zone/zone-id.txt): checked at open against getZoneId
    zone_id: Some("<the zone id: 64 hex, no 0x>"),
}];
```

Every value is read from the network’s own `https://$HOST/wallet/config.json` (`.bridge.program`, `.configId`,
`.vault`, `.evmChainId`, `.fromBlock`) and the image id from `programs.json` and the program’s loader header
(`python3 -I scripts/lez-read.py --lez https://$HOST programs`, the tree’s own reader, or the explorer’s registry
page). Then: the module’s tests built with `lez-041`, a new
module package built with `lez-041`, and one session against the network before announcing it: open (its checks list
the network’s LEZ as v0.4.1 and its zone read), the faucet for account /0, a claim of a test deposit and a burn, each
applied.

## 4. What changes for users

- Generate wallets and accounts again with the v0.4.1 web wallet and v0.4.1 `ferrata`/LEZ wallet builds. Set a
  wallet-storage password. Do not import rc3 public keys or reuse rc3 account ids; old-key import derives a
  different, empty account.
- Public account ids change. Balances, private notes, name/message state, program accounts, and the Sepolia
  attestation instance are chain-local and start again. Request faucet funds for a new account with its typed
  initial key (66 hex: `00` and its public key), which the v0.4.1 web wallet sends; rc3’s 64-hex form is refused.
- **Every signature is bound to the network’s zone.** Nothing signed for the rc3 network or for an earlier v0.4.1
  chain verifies on this one (a redeploy on the same channel draws a new salt, hence a new zone), so exported
  transactions, committee approvals and in-flight signatures from before the redeploy are dead, in both directions.
  Clients must be v0.4.1 builds: they read the zone (`getZoneId`) before signing and refuse to sign without it.
- Private notes’ keystream is keyed by the post-state’s commitment on v0.4.1 (LEZ #1165): a note encrypted by a
  v0.4.0 or rc3 client does not decrypt on v0.4.1, and the other way round.
- Old transaction/explorer links are dead. The public explorer and site configuration show the new genesis onward;
  rc3 history exists only in the owner’s retained archive/snapshot. LEZ’s loopback explorer is available to the
  operator through SSM, not directly to users.
- Fees follow v0.4.0’s size/public-payer rules (unchanged by v0.4.1) and receipts report payment; clients must
  understand them. Cross-zone messaging is unavailable. The bridge uses only the newly announced Sepolia vault; do
  not deposit to the rc3 vault.

## 5. Rollback to the complete rc3 network

Unchanged from the v0.4.0 redeploy: run [`V040-REDEPLOY.md`](V040-REDEPLOY.md) §5 as written — the announcement, the
disable-before-stop, the replacement EBS volume from `$SNAP`, the DLM tag moves, the root-artifact restore, the
read-only queue and relayer-balance check, then the writers — with `FERRATA_LEZ_TAG=v0.4.1` in its first command (the
host’s `/etc/ferrata/lez-tag` records v0.4.1 — `install.sh` writes it — and `lez-tag.sh` refuses a variable that
disagrees with the record, so a shell without the variable also works there). The v0.4.1 relayer’s open candidate
gets the same caution the v0.4.0 redeploy gives its relayer: read the vault’s open candidates before starting
`ferrata-bridge-monitor`. The restored rc3 host has no `/opt/ferrata/lez-tag.sh` (its `provision.sh` predates it),
which the v0.4.0 runbook already handles; restoring `/etc/ferrata` from the archive also drops the v0.4.1 tag record,
the gateway’s `FERRATA_LEZ_TAG` line and the prover’s program table, and the v0.4.1 prover drop-in is removed by the
same name (`lez-v040.conf`).

Expected: as the v0.4.0 redeploy’s §5. v0.4.1-only accounts and links disappear; users must use rc3 clients/accounts
and not cross-import keys. Keep `$VOL` and `$NEWVOL`, and record the stack drift as the v0.4.0 redeploy says.

## 6. What this tree does not yet provide for v0.4.1

The network **must not be moved** until `python3 -I deploy/testnet/v040-gates.py --tag v0.4.1` passes every gate (§2.0).
On this tree every gate passes with every folder staged (§2.0, `docs/port-v0.4.1/gates-e7e59947/`); what is in the
tree, and what is still the operator’s:

- **The gates script’s `--tag v0.4.1` mode and the records it needs.** The mode is in the tree (held by
  `deploy/testnet/tests/test_v041_gates.py`; without `--tag` the script stays the v0.4.0 redeploy’s, so a run without
  it clears nothing here — always pass `--tag v0.4.1`). It requires records of its own: the round trip
  `e2e/runs/zone-bridge-v041/`, the vault’s v0.4.1 fork rehearsal `vault/results/fork-rehearsal-v041-f1/` and the
  attest run `e2e/runs/ci-sequencer-attest-v041/`, and the clients’ v0.4.1 build records
  (`cli/results/v041-box-builds-1/` and `-2/` with `lez/results/v0.4.1/host-binaries.sha256`) — all in this tree. Run
  on the build machine with every folder staged, every gate passes (`docs/port-v0.4.1/gates-e7e59947/`: the output,
  each staged file's sha256 and source); the owner's run on the owner's own staged artifacts is still the gate.
  One check the mode does not make either way: its
  `bridge-binaries` gate does not check that the staged `crown-driver` and `ferrata-relayer` are the v0.4.1 builds
  (§2.3 names the two and what would check them; only the operator’s pins do today).
- **The v0.4.1 attest run and fork rehearsal are recorded.**
  `e2e/runs/ci-sequencer-attest-v041/` is CI’s `sequencer-attest-v041` job, its commands run on the build machine
  (1 December 2026; §2.0’s `private-attest` gate passes on it), and `vault/results/fork-rehearsal-v041-f1/` is the
  v0.4.0 redeploy’s recipe with the v0.4.1 zone round trip as its fixture (§2.0’s `post-f1-rehearsal` gate passes on
  it). GitHub runs the CI jobs too (below).
- **The host’s install path and its tag-gated tools take v0.4.1.** `install.sh` (the host’s tag record, the
  gateway’s `FERRATA_LEZ_TAG` line, the `payer.key.tag` markers), `deploy.sh bundle`, `deploy-programs.sh` (this
  tree’s v0.4.1 bridge, not rc3’s B1, and the loader caps checked before anything is paid), `install-bridge.sh`,
  `install-web.sh`, `provision.sh`, `lez/testnet04/day1.sh`, the tag-gated tools (`ferrata-bridge-configure`,
  `-start`, `-identity`, `ferrata-gasdrop-setup`, `ferrata-sweep-published`) and `web-config.py`’s catalogue, node
  release, network label and `--check` take the tag; `deploy/testnet/tests/test_v041_install_paths.py` holds each with
  stand-ins, and §2.0’s `publisher-pins`, `gas-drop` and `zone-pins` gates pass on this tree (`web-config.py` writes
  the wallet config’s `zoneId` from §3.5’s record). `deploy.sh bundle` runs the `host-binaries` gate on v0.4.1’s own
  records before packing the host artifacts, and `provision.sh`’s fetch and `install_host_art` check them against
  those records before installing; without a v0.4.1 record each refuses, naming it, never falling back to v0.4.0’s.
- **Host binaries and their records: recorded.** `cli/results/v041-box-builds-1/` (at `6bd166a3`) and `-2/` (at
  `c560f548`, which has the zone pin in LEZ’s wallet config) are the clients’ v0.4.1 box builds, each ALL PASSED
  on the build machine on 2 December 2026, with `lez/results/v0.4.1/host-binaries.sha256` for `ferrata-day1` and
  `ferrata-updater`; the `host-binaries` gate takes the last. Stage `$ART` from that build.
- **The genesis salt and the zone id are recorded by no host script** (§3.5’s two files are the operator’s own; this
  tree’s zone scripts record them for their own runs). From the zone-id record `web-config.py` writes the web
  wallet’s `"zoneId"` (§2.0’s `zone-pins` gate passes); the other clients’ pins (`FERRATA_ZONE_ID`, the module’s
  `zone_id`, LEZ’s wallet’s `zone_id`, §3.5) are set by hand.
  LEZ’s own built-in program ids and the privacy circuit id are pinned nowhere either (§1): record `getProgramIds`
  after genesis, and measure from LEZ v0.4.1’s artifacts where a pin is wanted.
- **A rehearsal of the host itself** (as the v0.4.0 redeploy’s §6 names for v0.4.0): the updater and monitor against
  a v0.4.1 sequencer as the host runs them, the published-account sweep, the gas drop, the explorer’s recursion
  fallback, and `ferrata-status`/`ferrata-bridge-identity` against v0.4.1’s blocks.
- **CI on GitHub.** The v0.4.1 jobs (ci.yml's `lez-041`, `lez-041-privacy`, `lez-041-guests`; sequencer.yml's
  `sequencer-zone-v041`, `sequencer-attest-v041`, `sequencer-roundtrip-v041`) gate since 23 December 2026: GitHub
  passed ci.yml's in every recorded run since 2 December and sequencer.yml's in every one since 21 December
  (`docs/port-v0.4.0/ci-*/run.json`); `scripts/verify.py lez041-image-ids`, `lez041-selector` and `lez041-catalogue`
  pass offline on this tree.
- [`V041-LIVE-ROUNDTRIP.md`](V041-LIVE-ROUNDTRIP.md) (`V040-LIVE-ROUNDTRIP.md`’s v0.4.1 deltas) is in the tree, its
  shell tested (`deploy/testnet/tests/test_live_roundtrip_v041.py`); it has never been run on a v0.4.1 network.
- The runbook itself has never been executed; only its pins are tested
  (`deploy/testnet/tests/test_v041_pins.py`).
