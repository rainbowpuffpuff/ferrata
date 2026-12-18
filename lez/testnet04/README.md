# Day one on LEZ testnet 0.4

**Prototype, unaudited.** Both RFPs ask for deployment on LEZ testnet 0.4 (RFP-021 S.1, RFP-022 S.1). It does not exist
yet: logos-docs' "Testnet endpoints" page has a "0.4 (actor model)" row of TBDs ([`watch.sh`](watch.sh) checks it and
LEZ's tags). LEZ v0.4.0 was released on 27 November 2026 (RISC Zero 3.1.0: new image ids, transaction and fee
formats); this kit is built for and rehearsed on v0.4.0-rc3, and its port to v0.4.0 has not started, so a testnet 0.4
built from v0.4.0 would refuse it as it stands. This directory is the deployment for the day it opens, once the two accounts are
funded (a deposit is credited about an hour after its block): one command, built and rehearsed on our own LEZ
v0.4.0-rc3 zone ([`results/rehearsal-1/`](results/rehearsal-1/README.md); its `run` took 4,128 s, three 20-minute node
stalls inside). Nothing here has been sent to any public network.

**LEZ's public testnet (December 2026).** Logos runs a public LEZ testnet at `https://testnet.lez.logos.co`: LEZ
v0.4.1, zone `52a0e231…1bcb`, channel `0404…04`, base fees 8 and 8, a block about every 60-70 s from producers that take
turns (gaps of up to about 30 min), Bedrock finality about 7.8 h behind the head. The kit runs there with
`FERRATA_LEZ_TAG=v0.4.1` (this tree's v0.4.1 builds: `lez/results/v0.4.1/ids-v0.4.1.tsv`) in **follow-head mode**
(below), driven by [`run-021.sh`](run-021.sh), which was rehearsed end to end on a local v0.4.1 zone
([`rehearse-021.sh`](rehearse-021.sh)). See "The public testnet: run-021" below.

## The one command

On a machine with the build (below), once the owner has funded the two accounts `plan` names:

```sh
FERRATA_TESTNET_SEND=yes lez/testnet04/day1.sh go URL     # discover, plan, run, verify
```

`URL` is the LEZ RPC of the 0.4 row. Before it, read-only and safe to run any time against any endpoint:

```sh
lez/testnet04/day1.sh discover URL   # what the endpoint is: v0.4 or not, head, fees, channel, programs, the clock
lez/testnet04/day1.sh plan URL       # every transaction, signed for this deployment's fresh keys, priced; the funds needed
```

and afterwards `day1.sh verify URL` (exit 0 if every check matches, 1 if one does not, 3 if one could not be made; what
it re-reads: the programs' segments and headers, every stored transaction applied in its recorded block, the instance's
id, configuration and progress and its finalized header against publicnode's, the attestation applied with an event;
the attestation's facts are compared with `eth_getProof`'s as computed natively when it was signed, not from the
event), `day1.sh status URL`, `day1.sh daemon-status URL`, `day1.sh daemon-stop URL` (the daemon commands need the URL
`run` was given, or refuse and list the daemons running).

## The public testnet: run-021

Once the payer and the daemon key are funded (`day1.sh plan URL` prints both accounts' deposit codes) and the
coordinator has decided to send:

```sh
FERRATA_TESTNET_SEND=yes FERRATA_DAY1_KEYS=<keys> FERRATA_DAY1_STATE=<state> FERRATA_DAY1_BIN=<tools> \
  FERRATA_DAY1_PROGRAMS=<programs> RUN021_R0VM=<r0vm 3.1.0> RUN021_SEED_LEDGER=<a replayed follower> \
  lez/testnet04/run-021.sh start https://testnet.lez.logos.co
```

`start` freezes what it runs into `STATE/kit` (these scripts, the tools, r0vm, the program; `kit.sha256`), refuses if
either account holds less than it needs (nothing sent), then runs day one's stages one at a time: (a) the program,
immutable; (b) `Init` from a checkpoint whose root is the same, and finalized, at three beacon providers; the daemon's
first session (the committee's `Adopt` parts and a first update); (d) the attestation; `verify`. Then it starts the
daemon's sessions in tmux (`t041-run021`): 84 sessions, one every 2 h for 7 days, each stopped once it has applied an
update or after 80 min (`day1.sh daemon-session`); `recheck-final` once a day; the record after every session, in
`e2e/runs/testnet041-1/` (scrubbed as it is copied, then checked for every key of the key directory and by
`scripts/scrub_records.py`; a record that fails a check does not replace the previous one). `run-021.sh status URL`,
`stop URL` (a session in hand stops its daemon first), `recheck-final URL`, `record URL`; `start` again resumes
(signed stages are kept beside the keys, the sessions' schedule in the state).

**Follow-head mode** (`FERRATA_DAY1_FOLLOW_HEAD=yes`; `--follow-head yes` for ferrata-day1, `follow_head = true` with
`wait_final = false` for the updater; an explicit choice and never the default: run-021.sh sets it, the owner's decision
for this run): the tools follow the sequencer's head, not its last block final on Bedrock, and a transaction counts as
settled once it is in a block there (`settled_on: head` in its result). The waits are sized for the testnet: a
transaction is sent again only after 45 min and 40 blocks without it, and given up after 90 min. `day1.sh recheck-final
URL`, run later (read-only), reads every recorded transaction's block again: Finalized, and the same block as recorded?
(written into each result as `final`, and into `STATE/finality.tsv`; exit 0 all Finalized, 2 some not yet, 1 one moved).
A rewind of the head under the follower stops its next read (each block is applied on its parent's hash); a restart
from a fresh state replays and repeats nothing (the signed bytes are kept beside the keys).

## What it deploys and does

| stage | what | on chain |
|---|---|---|
| (a) | the attestation program, **image `0x816d1fef…`**: the file `scripts/reproduce-image-ids.sh build` makes (sha256 `ddfde69b…` and the image id checked against [`docs/image-ids.md`](../../docs/image-ids.md) before anything is signed), through LEZ's `program_loader`, **immutable** | 7 `WriteSegment` + `CreateHeader`, at fresh accounts |
| (b) | `Init` of a Sepolia instance from a fresh finalized checkpoint: Lodestar's bootstrap, its block root the same, and finalized, at three beacon providers (ChainSafe's Lodestar, publicnode, ethpandaops: `lez-v03/scripts/fetch.py`, generic User-Agent; the root and finalized slot each served are kept in `chain.json`'s `sources.root_checks`); the program's own `Init` checks run natively first; refused if the weak-subjectivity period ends within a day | 1 transaction |
| (c) | the updater daemon (`lez/updater`, `ferrata-updater` with its sequencer backend, the public job path) following Sepolia from Lodestar's light-client data with publicnode confirming each finalized header (`min_agreeing = 2`), detached, with its own key | the committee's `Adopt` parts, then `Open`, `Miller`, `Finish` per update |
| (d) | one attestation of the Sepolia vault `0x1949…2787`'s (RISC Zero 3.1, 23 November 2026; `FERRATA_DAY1_VAULT` names another) slots 0 and 1 (deposit root, leaf count) under the instance's newest record: `eth_getProof` at that record's block, the verdict computed first with the program's own function | 1 `Attest` (its event) |
| (e) | with `FERRATA_DAY1_BRIDGE=1`: the bridge program since milestone B1 (**image `0x847a4336…`** since ADR 0032 of 22 November 2026, [`docs/image-ids.md`](../../docs/image-ids.md) `ferrata_bridge_b1`: sha256 `537cbe7a…` and the image id checked before anything is signed, so another build, B1's first `0xac1fb59b…` or the live runs' `0xccde6171…`, is refused), immutable; the owner-side Sepolia step for its vault written down, **not sent** | 6 `WriteSegment` + `CreateHeader` |

Every transaction is signed once and kept **beside the keys** (`KEYS/tx/<stage>/NN.tx`, with its hash, signers, nonces
and limits), with the instance's checkpoint (`KEYS/init/`) and id (`KEYS/instance.json`); `run` sends the stored bytes
and waits for each to be in a block final on Bedrock. After a crash, a restart of the endpoint or a rewind, `run` is
simply run again **with the same key directory**: it reads the chain, skips what is applied and sends the same bytes
again; a stored transaction is never rebuilt with other nonces. What protects each stage: the deployments, the chain
too (their fresh accounts sign at nonce 0, so a second deployment cannot apply); `Init`, the checkpoint kept beside the
keys (a second signing is for the same instance) and a read of the chain (no `Init` when the instance exists); the
attestation, the key directory alone (an `Attest` changes no state to read back). Losing the state directory, or
another spelling of the URL, repeats nothing (`tests/idempotence-hook.sh`, [`results/idempotence-1/`](results/idempotence-1/README.md));
losing the key directory loses the keys. Stages are tried again (40 times, 15 s apart) while the endpoint does not
answer; `FERRATA_DAY1_UNTIL=a|b|c|d` stops after a stage.

## What it needs

- **Funds**, by the owner, before `run` (it refuses an empty payer). `plan` prints the payer's and the daemon key's
  account ids, initial keys, **deposit codes** and amounts. On a v0.4 network native tokens arrive only through the
  zone's bridge: at genesis, or by a Channel Deposit from Logos Blockchain whose metadata is the account's deposit code
  (base58 of `01 00 00` and the initial key's commitment, 47 characters; never the account id, which LEZ refuses: the
  notes stay locked), credited usually within minutes ([`NOTES.md`](NOTES.md) §2). A transfer from a funded account to
  one never used must name its initial key (`ferrata-day1 transfer --to-pk`; `day1.sh fund-daemon URL AMOUNT`).
- **The build**, against the LEZ tag the network runs (`discover` says whether its programs and RPC are rc3's):
  `lez/scripts/lez-select.sh v0.4.1` (the public testnet; `v0.4.0-rc3` for the rc3 rehearsal) in a copy of the tree, then in `lez/updater/sequencer`
  `cargo build --release --locked --bin ferrata-day1 --bin ferrata-updater`; LEZ's tree beside the repository
  (`upstream/lez-<tag>`). The two programs: `scripts/reproduce-image-ids.sh build` (or `cargo build -p methods` in
  `lez/`), from the tree as committed (LEZ v0.4.0-rc1: the deployed images are those builds). Put the binaries where
  `FERRATA_DAY1_BIN` and `FERRATA_DAY1_PROGRAMS` say (default beside the repository, `tmp/testnet04/`).
- `curl`, `python3`; `r0vm` if present (the image ids are then recomputed too).
- Keys: `plan` makes fresh random keys (payer, daemon, every program account) beside the repository, mode 600, never in
  it; `run` refuses to make new ones silently.

## What it does not do

- It does not fund anything, and does not send anything without `FERRATA_TESTNET_SEND=yes` (any URL; the tool also
  refuses to send to a sequencer not on its machine unless `FERRATA_SEQUENCER_REMOTE` names it, which the script
  sets to the URL it was given). "On its machine" is read from the URL's host strictly
  (`lez/live/driver/src/rpcurl.rs`: a URL with a userinfo, `http://127.0.0.1:1@HOST`, is refused, so the host checked
  is the one the client connects to); a loopback port forwarded to another machine is beyond any URL check.
- It does not rebuild or change any program: the images are those of `docs/image-ids.md` (the attestation program
  `ferrata_lez`; for stage (e) the bridge program since milestone B1, `ferrata_bridge_b1`, which this tree builds;
  the bridge program the live runs deployed, `ferrata_bridge`, is `f13faee2`'s). If testnet 0.4 runs a later
  LEZ than rc3 (LEZ's `dev` has a RISC Zero 3.1.0 bump, upgraded system programs and receipts in blocks since rc3:
  [`NOTES.md`](NOTES.md) §6), the tool and the daemon must be rebuilt against that tag first; `verify` then says
  whether the loader recorded our image ids.
- The bridge's configuration needs the vault, which the owner deploys on Sepolia in a separate step: stage (e) stops
  at writing that step down. No private transaction (the private placement, a private claim) is part of day one.
- It keeps the daemon running only as long as its machine runs: on a Modal box, a keepalive must ping it (the
  rehearsal's: `keepalive.sh`, beside the repository, not in it).

## Files

[`day1.sh`](day1.sh) (the command), [`run-021.sh`](run-021.sh) (the public testnet's run: day one's stages, the
daemon's sessions, the record), [`record021.py`](record021.py) (its record, scrubbed and checked),
[`rehearse-021.sh`](rehearse-021.sh) (run-021 rehearsed on a local LEZ v0.4.1 zone), [`NOTES.md`](NOTES.md) (the v0.4
deployment path from LEZ's source, with file and line), [`watch.sh`](watch.sh) (the watcher), [`rehearse.sh`](rehearse.sh)
and [`forward.py`](forward.py) (the rc3 rehearsal), [`recheck.py`](recheck.py) (a rehearsal's figures recomputed from its records), [`tests/`](tests/) (the
daemon commands, locally; the idempotence of `run`, on a zone), [`reference-rc3.json`](reference-rc3.json) (what rc3's RPC serves, for `discover`'s comparison),
`../updater/sequencer/src/day1.rs` (`ferrata-day1`: keys, signing once, sending stored bytes, inspecting, verifying),
[`results/`](results/).
