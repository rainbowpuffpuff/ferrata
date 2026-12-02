# The bridge's round trip on the v0.4.1 test network: V040-LIVE-ROUNDTRIP.md's deltas (option 1, for the owner)

**Not run by this project, and not rehearsed on a v0.4.1 network either.** This is not a runbook of its own: it is what
changes in [`V040-LIVE-ROUNDTRIP.md`](V040-LIVE-ROUNDTRIP.md) when the test network's LEZ is v0.4.1 instead of v0.4.0,
section by section (§1 before you start through §4 the rehearsal). Read the two together: every step, command, gate and
STOP of the v0.4.0 runbook keeps holding unless a section below says otherwise, and each section names its change or says
**unchanged**. Nothing here was sent to Sepolia or to any public LEZ network, and the run itself has never been made on
a v0.4.1 network. What it leans on is the local round trip over a v0.4.1 zone with real proofs, [`e2e/runs/zone-bridge-v041/`](../../e2e/runs/zone-bridge-v041/README.md) (§4: a
local anvil stands in for Sepolia there); nothing below is claimed to work on the test network until this run is made.
Every **SENDS** marking, cost and safety rule of the v0.4.0 runbook carries over as marked.

What v0.4.1 changes for this run, in one paragraph: LEZ #1168 binds every signature to the zone its chain runs in
(`message_with_keys(zone, next)`, `hash_with_keys(domain, zone, message_hash, next)`,
lee/state_machine/src/transaction_message.rs:100, 155; a state carries its zone, `V03State::zone()`/`with_zone`,
lee/state_machine/src/state/mod.rs:210; a chain's zone is `sha256("/LEZ/v0.4/GenesisZone" || channel_id || genesis
block hash)` once genesis applies, lez/chain_state/src/apply.rs:322 `genesis_zone`), serves it as `getZoneId`
(lez/sequencer/service/rpc/src/lib.rs:158, the zone of the head state, 64 lowercase hex digits,
lez/sequencer/service/protocol/src/lib.rs:30), and a re-genesis on the channel gets a new zone "so old signatures do
not replay" (lez/chain_state/src/apply.rs:319). LEZ #1165 keys the note keystream to the post-state's commitment instead
of the nullifier (lee/state_machine/core/src/encryption/mod.rs:104-176). Both are inside the `lez-041` builds and the
guests they build: no step of the round trip changes shape, and the pre-flight gains one read (`getZoneId`) and one
comparison (the zone the redeploy recorded).

## 1. Before you start — deltas

- The redeploy: **[V041-REDEPLOY.md](V041-REDEPLOY.md)** takes V040-REDEPLOY.md's place (the network goes from
  v0.4.0-rc3 straight to v0.4.1). Do not start until its §2 gates pass (its `roundtrip-v041` among them) and its §3.7
  is done — the attestation program's Sepolia instance initialised and its updater running, the vault deployed on
  Sepolia with the zone's configuration, the bridge's units active. What the redeploy must additionally leave behind,
  for §2.0 below: **the zone id of the chain it created**, which its §3.5 records (as
  /var/lib/ferrata/status/zone/zone-id.txt, read with `getZoneId`; the zone scripts' v0.4.1 runs record the same
  value as their `zone_id` fact, checkpoint/attestor/zone-v040.sh, through zone-lib.sh `zl_zone_id` — the recorded
  round trip `e2e/runs/zone-bridge-v041/` predates that and keeps neither, its README says). A v0.4.1 genesis needs
  its `salt` (LEZ #1168), which the redeploy's setup draws and its §3.5 records beside the zone id.
- The tools split in two on v0.4.1, and the split matters:
  - **The `lez-041` builds** — everything that signs on LEZ or reads the network's version: the `ferrata` CLI
    (`LEZ_TAG=v0.4.1 cli/v040/build.sh`), the relayer (cli/: the same binary is the host's gas-drop relayer, whose
    unit runs it with `--sequencer`, and with a sequencer it checks the network's LEZ at startup and refuses another
    tag — V041-REDEPLOY.md §2.3; the bridge relayer's own unit passes no sequencer and its sends are Sepolia's), the
    updater and the importer's signer `ferrata-day1` (lez/updater/sequencer), and the programs the zone runs,
    published by the redeploy: the bridge program is the
    v0.4.1 build of lez/guests/bridge, image id
    `0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c`
    ([lez/results/v0.4.1/ids-v0.4.1.tsv](../../lez/results/v0.4.1/ids-v0.4.1.tsv); the wallet's `lez-041` constant,
    cli/wallet/src/deployed.rs). A v0.4.0 or rc3 build refuses a v0.4.1 network before anything is signed
    (cli/src/lezver.rs, `NetworkLez::V041`: "it serves getZoneId, which v0.4.0 does not"); §2.0 checks the build.
    **The `lez-041` CLI's build records:** `cli/results/v041-box-builds-1/` and `-2/` (2 December 2026, ALL
    PASSED, the release-journal test among them), with `lez/results/v0.4.1/host-binaries.sha256` — what the
    redeploy's §2.2 and its `host-binaries` gate name. This run is the first to use its `--input-out` journal writing
    (§2.8) end to end on a v0.4.1 network.
  - **Unchanged, the v0.4.0 builds** (ADR 0067: the v0.4.0 checkpoint programs and `FerrataVaultV040`'s pins carry
    over): the checkpoint side — `ferrata_attestor`, `realblocks-crown` and the chain `ferrata-bridge-checkpoint`
    uses (checkpoint/'s `lez-0-4-0` feature; `deploy/testnet/checkpoint-chain/build.sh` deliberately refuses
    `FERRATA_LEZ_TAG=v0.4.1`), the rule (A)/(B) guests `checkpoint_lez040`/`checkpoint_b_lez040` and the release
    guest `release_31`, and the vault `FerrataVaultV040` on Sepolia. They read the zone's blocks, which v0.4.1 lays
    out as v0.4.0 does (§2.7).
- The gateway: on a v0.4.1 host it must forward `getZoneId` (deploy/testnet/host/bin/ferrata-gateway does, with
  `FERRATA_LEZ_TAG=v0.4.1` in `/etc/ferrata/gateway.env`), or every client reads the network as v0.4.0 and signs
  nothing. It also still forwards `getTransactionReceipt`, which §2.0's `wait_lez` needs.
- The CLI's settings: **unchanged** (the v0.4.0 runbook's list, `FERRATA_SEQUENCER` the test network's LEZ RPC and the
  rest). Nothing new is configured for the zone: the CLI reads it from the sequencer before anything is signed
  (cli/src/attest.rs `Zone::open`, `getZoneId`), and signs nothing on a network that does not serve it.
- Funds, the relayer's gas ceiling (the same release path, guests and vault, so the same bound), the release journal,
  `RISC0_DEV_MODE`, the working directory under `umask 077`: **unchanged**.

## 2. The round trip — deltas

The table (who sends what, and what it costs) is **unchanged**: the LEZ sends are `Open`/`Miller`/`Finish`, `ImportRoot`,
`Claim`/`ClaimPrivately` and `Burn`, the Sepolia sends `depositETH`, `submitCandidate`, `finalizeAttested` and
`release`, each as in the v0.4.0 runbook.

### 2.0 Pre-flight (reads only) — one read and one comparison added

Everything in the v0.4.0 pre-flight is **unchanged** (the vault reads, `"$D" status`, the relayer's ceiling from its
process environment, the deposit dry run, the `RISC0_DEV_MODE` check; work in `~/ferrata-live-v041` this time). Add,
before anything else: the network's zone, read with `getZoneId`, compared with the zone id the redeploy recorded
(`ZONE`, set from the host's record `/var/lib/ferrata/status/zone/zone-id.txt` — the file its §3.5 wrote, read over
`"$D" sh` below; 64 hex digits, with or without `0x`). A chain's zone is what every LEZ send below is
signed for, and a signature made for another chain — the rc3 network before the redeploy, or a re-genesis — is refused
by the sequencer (LEZ #1168, lez/chain_state/src/apply.rs:319), so the run must not start on another chain than the one
the redeploy recorded:

```sh
ZONE="$("$D" sh 'set -eu; cat /var/lib/ferrata/status/zone/zone-id.txt' | head -n 1 | cut -f 2)"   # the redeploy's §3.5 record (`"$D" sh` prints status, stdout and stderr tab-separated: the second field)
printf 'the redeploy recorded zone %s\n' "$ZONE"
zone_check() {   # the zone the network runs (getZoneId), compared with the redeploy's record
  local z; z="$(curl -fsS -m 20 -H 'content-type: application/json' --data '{"jsonrpc":"2.0","id":1,"method":"getZoneId","params":[]}' "$FERRATA_SEQUENCER" | jq -r '.result // empty')"
  [ -n "$z" ] || { echo "STOP: $FERRATA_SEQUENCER answered no zone id (getZoneId: is this a v0.4.1 network, and does the gateway forward getZoneId?)"; return 1; }
  case "$z" in 0x*) z="${z#0x}";; esac
  local r="${ZONE#0x}"
  [ -n "$r" ] || { echo "STOP: ZONE, the zone id the redeploy recorded, is not set"; return 1; }
  printf 'zone: the sequencer answers %s, the redeploy recorded %s\n' "$z" "$r"
  [ "$z" = "$r" ] && echo "zone matches the redeploy's record" || { echo "STOP: the sequencer's zone is not the redeploy's: another chain (a signature made for one is refused on the other, LEZ #1168)"; return 1; }
}
zone_check | tee zone.txt
grep -q '^zone matches the redeploy.s record$' zone.txt || echo "STOP: the zone check did not pass (zone.txt above)"
ferrata --sequencer "$FERRATA_SEQUENCER" lez-version | tee lez-version.txt   # this ferrata: LEZ v0.4.1 / match: this ferrata may sign and send there
grep -q '^this ferrata: LEZ v0\.4\.1$' lez-version.txt && grep -q '^match: this ferrata may sign and send there$' lez-version.txt || echo "STOP: the CLI is not the lez-041 build, or the network is not v0.4.1 (lez-version.txt)"
python3 -I "$(git rev-parse --show-toplevel)/scripts/lez-read.py" --lez "${FERRATA_SEQUENCER%/rpc}" --json head | jq '{lez, zone, hash_ok}' | tee lez-head.txt   # lez v0.4.1, the same zone, a hash that recomputes
```

The last line is a second, independent reader of the same two facts (scripts/lez-read.py probes the network's LEZ the
same way and decodes the head; on v0.4.1 it names the zone too). Keep `zone.txt`, `lez-version.txt` and `lez-head.txt`
(§2.10). `wait_lez` and the rest of §2.0's helpers are **unchanged** (`getTransactionReceipt` is served on v0.4.1 as on
v0.4.0).

Where `FERRATA_ZONE_ID` — the pin a cli/ build compares with `getZoneId` before anything is signed — is set: **nowhere
on the host**. No host script, unit or env file sets it (checked: `deploy/testnet/host/`, its units and the env files
they read). The host's own services that sign on LEZ either do not read it at all — `ferrata-day1` (the faucet's tool,
the bridge's import and init) and `ferrata-updater`, lez/updater/sequencer builds, which sign through the live driver
and LEZ's wallet and take the zone from the chain — or run with it unset: the gas-drop relayer, a cli/ build that does
read it where it checks the version (`host/systemd/ferrata-gasdrop.service` runs it with `--sequencer` and no
`FERRATA_ZONE_ID`), so it checks the network's tag and leaves the zone unpinned; a `FERRATA_ZONE_ID` line in
`/etc/ferrata/gasdrop.env` (its `EnvironmentFile`) would pin it, added after the redeploy’s §3.8 `init`, which writes
that file afresh. This run's own `ferrata` needs no pin either (§1: it
reads the zone from the sequencer before anything is signed); the redeploy's §3.5 names where a pin would go.

### 2.1 Deposit — unchanged

The v0.4.0 runbook's step, as written. The deposit itself is an Ethereum transaction against the same
`FerrataVaultV040`; the CLI reads the network's LEZ (and, on a `lez-041` build, its zone) before anything is built, and
a v0.4.0/rc3 build refuses the network with the exact `lezver` text. The dry run in §2.0 is unchanged.

### 2.2 Sepolia finalizes block `B` — unchanged

### 2.3 The finality update on LEZ — unchanged in shape, signed for the zone

Nothing to run, as in the v0.4.0 runbook. The updater is a `lez-041` build: its `Open`, `Miller` and `Finish` are
signed for the zone of §2.0 (LEZ #1168), and an updater transaction made for the rc3 chain before the redeploy is not
replayable on the new one (lez/chain_state/src/apply.rs:319). The attestation program on the zone is the v0.4.1 build of
lez/guests/lez (`ferrata_lez`, image id `0x2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2`,
lez/results/v0.4.1/ids-v0.4.1.tsv), published by the redeploy; its Sepolia instance is the one the redeploy
initialised, and what it verifies — Sepolia's own finality updates — is unchanged by LEZ's version.

### 2.4 The deposit root on LEZ — unchanged

The importer signs with `ferrata-day1` (lez/updater/sequencer), on this host the `lez-041` build: its `ImportRoot`
(and the fees import) is signed for the zone. The gate, the stores it reads, the timer and the by-hand alternative are
unchanged.

### 2.5 Claim — unchanged commands, the v0.4.1 program binary

The step as written, with one thing to check first: the `--bridge-program bridge.bin` the holder passes must be the
**v0.4.1 build** of the bridge program, image id `0xb6cafbf7…` (lez/results/v0.4.1/ids-v0.4.1.tsv) — the binary the
redeploy published. The CLI refuses a binary whose image id is not the one the zone's program loader names
(cli/src/lez.rs `check_program_binary`), so a v0.4.0-built `bridge.bin` stops the dry run with that refusal rather than
proving for minutes. The private claim's note is keyed by the post-state's commitment instead of the nullifier (LEZ
#1165, lee/state_machine/core/src/encryption/mod.rs:104) — inside the build; the claim's dry run, delay, send and
`recover` are unchanged.

### 2.6 Burn — unchanged

The step as written (`burn_plan_ok` and its checks unchanged); the burn's note carries the same LEZ #1165 change,
inside the build, and the burn is signed for the zone.

### 2.7 The checkpoint — unchanged, with the v0.4.1 zone's blocks to show for it

The step as written, and the same programs: the rule (B) guest `checkpoint_b_lez040`, the chain
`ferrata-bridge-checkpoint` drives and the vault's `FerrataVaultV040` stay exactly as they are (the v0.4.0 builds,
§1) — **provided a v0.4.1 zone confirms that the block layout the checkpoint parser reads is unchanged** (ADR 0067:
"no change to an inscribed layout that it reads is known (LEZ v0.4.1's diff touches none)"). That confirmation is
the local round trip over a v0.4.1 zone's blocks, [`e2e/runs/zone-bridge-v041/`](../../e2e/runs/zone-bridge-v041/README.md): the v0.4.0 parser accepted every inscribed
v0.4.1 block there, and the checkpoint `checkpoint_b_lez040` proved over them was accepted by `FerrataVaultV040`
(`python3 -I scripts/verify.py lez041-run-zone-bridge`, offline). It ran on a local zone and a local anvil, not on the
test network: this run is the first on a public v0.4.1 chain. The checkpoint's
transactions on Sepolia are unchanged.

### 2.8 The release — unchanged

The step as written: the release guest `release_31` and the vault's pins stay as they are (ADR 0067), `release.input`
and `release.json` are written by the `lez-041` CLI, and the hand-over through the bucket, the host's prover, the
relayer (a `lez-041` build; its sends are on Sepolia), the gas ceiling and the requeue are unchanged. The
`--self-send` alternative is unchanged.

### 2.9 Check — unchanged

### 2.10 Keep the record — add the zone

Everything in the v0.4.0 runbook's list, plus: the zone id the redeploy recorded (from its record), and this run's own
`zone.txt`, `lez-version.txt` and `lez-head.txt` (§2.0). The build records of the tools are both sides of §1's split:
the `lez-041` builds' own records (their commits and `SHA256SUMS`: `cli/results/v041-box-builds-*`, §1's split above)
and the v0.4.0 checkpoint-side builds' records the redeploy staged.

## 3. What it costs in Sepolia ETH — unchanged

The same contracts (`FerrataVaultV040`) and the same guests (`checkpoint_b_lez040`, `release_31`) send the same calls
with the same calldata, so the v0.4.0 runbook's table (both columns, Amsterdam's the one to budget with) holds:
nothing in v0.4.1 or in this port was found that changes what the vault or those proofs put in a Sepolia transaction.
The bridge program's new image id (`0xb6cafbf7…`) changes what runs on LEZ, not any Sepolia gas. If the first release's
real estimate on the v0.4.1 network says otherwise, §1's ceiling rule (raise it before the deposit) is the v0.4.0
runbook's, unchanged.

## 4. The rehearsal — the v0.4.1 zone round trip, recorded; the Sepolia side's fork rehearsal, recorded too

The rehearsal of this run is the local round trip over a **v0.4.1 zone** with real proofs, recorded as
`e2e/runs/zone-bridge-v041/`: the same stages as `e2e/runs/zone-bridge-v040/` (deposits, a rule (B)
checkpoint over the zone's real blocks proven by `checkpoint_b_lez040`, both releases paid with real `release_31`
seals), on a zone of v0.4.1 sequencers: recorded, every stage exited 0, and its check
`python3 -I scripts/verify.py lez041-run-zone-bridge` passes (its README holds the numbers: the proving times, the
vault's gas on the local anvil; the run names no genesis salt, its tree predating the salt record). A fork rehearsal of
the Sepolia side with its real proofs, in `vault/script/fork-rehearsal-v040-f1.sh`'s shape with the v0.4.1 zone run as its fixture, is the counterpart
of the v0.4.0 runbook's §4 (its first item, the fork rehearsal of the Sepolia side) — recorded too:
`vault/results/fork-rehearsal-v041-f1/` (1 December 2026, `FORK REHEARSAL 31 OK` in 26 s; its README holds the
numbers, and `deploy/testnet/v040-gates.py --tag v0.4.1 --only post-f1-rehearsal` passes on it). The capture
against Sepolia itself (the v0.4.0 runbook's §4, its second item, reads only) is unchanged by LEZ's version and needs
no v0.4.1 counterpart.
