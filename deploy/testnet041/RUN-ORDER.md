# The public run: its Sepolia vault and the inbound leg, in order

RFP-022 on the public LEZ testnet (`https://testnet.lez.logos.co`, LEZ v0.4.1) with a Sepolia vault under rule (A).
Owner decisions behind it, 18 December 2026:
- The Sepolia keys are fresh ones made on this PC (`$W/keys/sepolia`, addresses in `out/sepolia2/addresses.md`).
- The deployment parameters live in one params file (`params-A.json`, made from `inputs.json`).
- The run follows LEZ's head and re-checks finality later.
- **Claims use `--no-delay`.** Timing privacy is not the point of this run. A claim sent at once shows on the zone
  close in time to its deposit's import, so it is linkable by timing. That is accepted here and recorded with each
  claim.

The vault's deployment and the user's steps were rehearsed on an anvil fork of Sepolia and on a local LEZ v0.4.1 zone
(`out/sepolia2/REPORT.md`). Run 022 then ran S0 to B2 on Sepolia and the public testnet, 18 to 19 December 2026: every
transaction, its block and a way to re-check it without an explorer are in `e2e/runs/testnet041-bridge-1/`.

**What that run changed here.**
- **Use `ferrata` from commit `1f59cb56` or later.** The testnet's sequencer stalls and can replace its newest blocks,
  and LEZ's wallet never reads a block twice. A wallet that read a block's first version never sees what the new
  version holds (I10's claim waited on block 22388). From `1f59cb56`, the wallet keeps the hashes of the blocks it
  synced near the head (`ferrata-synced-blocks.json` beside `storage.json`) and goes back to the newest one the zone
  still holds. `FERRATA_WALLET_REWIND_TO=<block>` does the same by hand.
- **Sepolia's RPC for the claims.** `https://rpc.sepolia.ethpandaops.io` answered HTTP 429 to a burst of `eth_chainId`
  (its per-method limits). Run 022 read through `https://ethereum-sepolia-rpc.publicnode.com` from I9 on. Its backends
  can be a block apart ("block range extends beyond current head"); the call simply works when made again. Run 022's
  `claims.sh` repeats a step only when it failed this way before any `gas drop:` or `sent:` line.

Paths: `W=~/ferrata-testnet041`, `WT=~/ferrata-v041/wt-testnet041-sepolia` (this branch),
`K=$W/keys/sepolia`, `BIN=$W/tmp/run022/bin` (this branch's builds: `out/run022/raw/bin.sha256`. They include
testnet-041's block-range reading (without it a history read can fail at the testnet's 10 MiB cap), its
`FERRATA_DAY1_MAX_FEE_CAP`, the paced wallet sync below and the replaced-block rewind above. Build again after any
later merge), `BRIDGE_BIN` = the bridge program's binary `ferrata_bridge.bin`, image id `0xb6cafbf7…6c3c`.
`SEPOLIA_RPC=https://rpc.sepolia.ethpandaops.io`.
Every tool runs with `. ~/ferrata-v041/env.sh`: `ferrata-day1`'s follower executes programs with r0vm 3.1.0
(`RISC0_SERVER_PATH`) as it replays. Without it, it stops at the first transaction ("Failed to execute program: No
such file or directory").

**The shared RPC.** Every block-range read is paced by `FERRATA_RPC_PACE_MS` (default 500 ms, at most two calls a
second) and halved under the 10 MiB cap.
- The history scan, the follower and LEZ's wallet sync all do this. The wallet sync uses one `getBlockRange` call per
  `sync_to_block`; LEZ's own poller has no pause.
- The history scan is `ferrata`'s read of every block from 1 (`status`, `scan`, `claim`, `burn`: `included()` in
  `cli/src/lez.rs`). It is paced only since 22 December 2026 (`read_ranges_paced`, the wallet sync's
  `FERRATA_RPC_PACE_MS`). Before, it read with no pause: `ferrata status` made at least 46 calls in 13.1 s. Paced at
  1,000 ms, it made 135 calls (124 block ranges) in 166 s.
- A fresh wallet's first sync over about 22,300 blocks took about 225 calls, 100 blocks each (7 min). Before this
  change it made about 1,300 calls in 137 s once one dense stretch had halved its span to 6 blocks a call.

## Settings for every `ferrata` command

```
export FERRATA_ETH_RPC=$SEPOLIA_RPC FERRATA_CHAIN_ID=11155111 FERRATA_VAULT=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 \
  FERRATA_FROM_BLOCK=<the vault's deployment block> FERRATA_SEQUENCER=https://testnet.lez.logos.co \
  FERRATA_BRIDGE_ACCOUNT=0x<the bridge program's account, 64 hex> FERRATA_BRIDGE_PROGRAM=<BRIDGE_BIN> \
  FERRATA_ZONE_ID=52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb \
  FERRATA_SEED=<user seed file> FERRATA_LEZ_WALLET=<user wallet dir> FERRATA_LEZ_PASSWORD_FILE=<file>
```

`ferrata-day1` reaches the public sequencer only with `FERRATA_SEQUENCER_REMOTE=https://testnet.lez.logos.co`, and
sends to it only with `FERRATA_TESTNET_SEND=yes` as well.

## S. The Sepolia vault (deployer `0xa43F4fcc9B835977fFE2Df88B0c143366b3b46eC`)

| # | Step | Command | Waits for |
|---|---|---|---|
| S0 | Owner: about 0.2 Sepolia ETH to the deployer. Nothing else may leave the deployer before S3: the vault's address is its nonce 3 | — | — |
| S1 | The attestation program, its instance and the updater (tools lane, `run-021`); the bridge program (`ferrata-day1 sign --keys $W/keys/rfp022 --stage deploy-bridge`, `send`) | tools lane's REPORT | payer-021, payer-022 funded |
| S2 | Fill `inputs.json`: `t0` (the newest LEZ block marked Finalized, read just before the bridge program is deployed, out/return/RETURN.md R2), `channel.configTipHash` (node lane), `instance` (the instance id and its bootstrap checkpoint, from run-021's `STORE/instance.json`); re-read `bedrockGenesisId` (`GET /chain/fork`, filled from out/node/fork-digest.md). **One consistent key set:**
the channel's creation configuration (its 4 keys in order, threshold 3, `configTipHash` `6f10f3ff…f235d`: the
`parent` its next `ChannelConfig` names) or the live one (`GET /channel/0404..04`: its `accredited_keys` in order, its
threshold, its `config_tip_hash`), never the 4 keys with the live tip. The run took the creation set
(out/run022/NEEDS-OWNER.md §1): the live set's fifth key has not posted since 17 Dec, so rule (A) refused every tip
under it. (deltaFloor is not an input here: the default 3 h 01 min, or `FERRATA_DELTA=39660` (11 h 01 min) set for S2b and S3 if the owner takes the derived value; configId does not bind it, `vault/script/DeployVault.s.sol:202`) | `python3 -I deploy/testnet041/make-params.py --inputs deploy/testnet041/inputs.json --crown-driver $BIN/crown-driver --out-dir <DIR>` | S1 |
| S2b | Rehearse the final params on a fork (about 20 s; no signature valid on Sepolia: chain id 31337) | `anvil --fork-url $SEPOLIA_RPC --chain-id 31337 --port 18645 --host 127.0.0.1` (tmux), then `( . ~/ferrata-v041/env.sh; deploy/testnet041/deploy-vault.sh fork http://127.0.0.1:18645 <DIR>/params-A.json <DIR>/fork )`; check `<DIR>/fork/summary.json` (8 steps, exit 0, the five addresses below); then move `vault/deployments/testnet041-A-fork*.json` into `<DIR>/fork/` | S2 |
| S3 | Deploy (8 transactions: Groth16 verifier, emergency stop, registry, vault, test token, renounce, register ETH, register TUSD). The script refuses any placeholder, any chain but 11155111 and a deployer nonce other than 0 | `( . ~/ferrata-v041/env.sh; FERRATA_SEPOLIA_SEND=yes deploy/testnet041/deploy-vault.sh sepolia $SEPOLIA_RPC <DIR>/params-A.json <OUT> )` | S0, S2b |
| S4 | Fund the other roles from the deployer: depositor 0.03, relayer 0.02, each watcher 0.01, freeze authority 0.01 | `cast send --keystore $K/deployer --password-file $K/deployer.pass --rpc-url $SEPOLIA_RPC <addr> --value 0.03ether` (one per role) | S3 |

Expected addresses (the fork rehearsal, deployer nonces 0 to 4): verifier `0x119e2a7f1a1be7656ae07D86e6423C74618BaFa3`,
stop `0xb92327A72e1F76cda3016e3eEFFD95CaD0B8528A`, registry `0xe9399bDCdEED73211fcFe799b9506B458fb4dC4C`, vault
`0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112`, test token (TUSD) `0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F`.

## I. The inbound leg, the transfer and the burns

The deposits go in right after S3 and before LEZ's `Register`. `Register` sets a token's known leaves to the vault's
count at its record, so the deposits under that record need no `bridge-fees`. A deposit made after `Register` needs
`ferrata-day1 sign --stage bridge-fees [--token TUSD]` first.

| # | Step | Command | Waits for |
|---|---|---|---|
| I1 | Deposit 0.01 ETH to the user's private /0 | `ferrata deposit --denomination 1 --keystore $K/depositor --password-file $K/depositor.pass --send --yes` | S4 |
| I2 | Mint and deposit 100 TUSD (the test token mints to anyone) | `cast send --keystore $K/depositor --password-file $K/depositor.pass --rpc-url $SEPOLIA_RPC 0xd2aa…e02F 'mint(address,uint256)' 0xF09425813074E8B3d8c8C293eA0C7Bdd94C7317f 1000000000`; then `ferrata deposit --token 0xd2aa…e02F --denomination 0 --approve --keystore … --send --yes` | S4 |
| I3 | The deposits' block final on Sepolia (13–19 min), then the updater's next record after it | run-021's updater | I1, I2 |
| I4 | Bridge `Init` and `Register ETH`, under the instance's newest record: its slot and block, the vault's proofs there, then sign and send (as deploy/testnet's ferrata-bridge-lez-init does; `D1=ferrata-day1`, `L=--rpc https://testnet.lez.logos.co`) | `$D1 target $L --keys $W/keys/rfp022 --state S --store S/inst` (prints `slot`, `block_hash`; `S/inst/instance.json` is a copy of run-021's public `KEYS/instance.json`, and `$W/keys/rfp022/program/account` names the attestation program. Never `--state` run-021's: `target` writes its state); `python3 -I lez-v03/scripts/fetch.py proof F/init SLOT HASH 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 "$($D1 vault-slots --stage bridge-init)"`; `$D1 sign $L --keys $W/keys/rfp022 --state S --store S/init --stage bridge-init --identity identity.json --bridge-config config.json --fetch F/init`; `$D1 send $L --state S --store S/init --stage bridge-init` | I3 |
| I5 | `Register TUSD` (its own fetch and a fresh `--store`: a stage is signed once in a store) | the same with `"$($D1 vault-slots --stage bridge-init --token 0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F)"`, `F/tusd`, `--store S/tusd --token 0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F` | I4 applied |
| I6 | Import the deposit root (n = 2: both deposits) | the same with `"$($D1 vault-slots --stage bridge-import)"`, `F/import`, `--store S/import-2 --stage bridge-import` | I4 applied |
| I7 | Check: `token(cid, ETH)`, `token(cid, TUSD)` and `root(cid, 2)` on the zone | `$D1 status $L --state S --store S/<each> --stage <each>` (each: applied) | I4–I6 |
| I8 | The gas drop: our own relayer (`deploy/testnet041/gasdrop.sh`), or none | §G below; or `--no-gas-drop` after funding the user's private /0 (wave 1's I5) | — |
| I9 | Claim 0.01 ETH, private, at once | `env -u RISC0_DEV_MODE ferrata claim --leaf 0 --no-delay $(gasdrop.sh user-flags) --send --yes` (or `--no-gas-drop`) | I7, I8 |
| I10 | Claim the TUSD deposit too (optional) | the same with `--leaf 1` | I7, I8 |
| I11 | Probe: claim leaf 0 again (refused before sending) | the same command as I9 | I9 |
| T1 | Private transfer of 0.001 ETH to a recipient's public holding | `ferrata transfer --amount 0.001 --to <recipient public /0> --send --yes` (its fee from the drop's remainder; `--no-gas-drop`: from the user's private /0) | I9 |
| B1 | Private burn of 0.001 ETH to a fresh Sepolia address | `ferrata burn --amount 0.001 --recipient 0x… --send --yes` | I9 |
| B2 | Public burn by the recipient | fund its public /0 (`ferrata-day1 transfer --rpc https://testnet.lez.logos.co --from-key $W/keys/rfp022/payer.key --to <its /0> --to-pk <its initial key> --amount 50000000 --state S --record F`); then, with its seed and wallet, `ferrata burn --from public --i-accept-public-account --amount 0.001 --recipient 0x… --payer <its public /0> --send --yes` | T1 |
| O | Checkpoint, `submitCandidate`, `finalizeAttested`, releases | return lane (out/return/RETURN.md) | B1, B2 |

## G. The gas drop: our own relayer

The public testnet publishes no gas-drop relayer: its `/relayer/gas-drop` answers 405. Without a relayer, the
`ferrata` tool stops a private claim until it gets `--no-gas-drop` or a relayer of its own.
`deploy/testnet041/gasdrop.sh` runs `ferrata-relayer --gas-drops-only` on this PC. The claim hands it the job through
a directory, so no gateway is needed. The relayer has no Ethereum key. On LEZ it sends one private transfer per
deposit: a sealed credit to the claim's one-time account.

On LEZ v0.4.x the claim then **receives** that credit in a private transaction of its own, before the claim itself.
The receipt's fee comes out of the credit. The reason: when a transaction's public part can fail (a claim, a burn),
LEZ v0.4.x takes its fee only from the payer's own note, never from a credit pending to it
(`lez/wallet/src/lib.rs:2193-2290` at v0.4.1). The claim does this by itself (commit `d6007e0a`). It adds one
private proof and about 2.5 min.

Its keys already exist (`$W/keys/gasdrop`, made by `gasdrop.sh init`):
- public account /0 `0xab276232c4f9f36ec68f7a272f79a6d42510cffd6f970844fed918b0621916e2`
- typed initial key `008987f7954ad8496404ee6f308674605d4669beed79ec7e88167f730371ae9b21`

| # | Step | Command |
|---|---|---|
| G1 | Native LEZ to its public /0 (a first transfer names the initial key) | `FERRATA_SEQUENCER_REMOTE=https://testnet.lez.logos.co FERRATA_TESTNET_SEND=yes ferrata-day1 transfer --rpc https://testnet.lez.logos.co --from-key $W/keys/rfp022/payer.key --to CX7YkKmFptwNn1Ep9Vuo48fYyPgWocQbTkc37C2peWWd --to-pk 008987f7…9b21 --amount 200000000 --state S --record G1.json` (`--to` takes the base58 id of `0xab27…16e2`; the hex form is refused) |
| G2 | 150,000,000 of it to its drop account (private /0, proven here, about 2 min) | `GASDROP_BIN=$BIN GASDROP_HOME=<dir> FERRATA_TESTNET_SEND=yes deploy/testnet041/gasdrop.sh fund 150000000` (a home made elsewhere than by `init`: `mkdir -m 700 <dir> <dir>/inbox <dir>/state <dir>/lez` and its `relayer.json`, as `init` writes it, with the seed left alone. While it proves, `seqnet-fund` sleeps and its r0vm child works: look for r0vm before calling it stuck) |
| G3 | Run it (tmux) | `GASDROP_BIN=$BIN GASDROP_HOME=<dir> FERRATA_ETH_RPC=… FERRATA_VAULT=… FERRATA_FROM_BLOCK=… FERRATA_BRIDGE_ACCOUNT=… deploy/testnet041/gasdrop.sh run` |
| G4 | The user's claim names it | `gasdrop.sh user-flags`: `--gas-drop-inbox <dir>/inbox --relayer 0xab27…16e2 --gas-drop-elf …/gasdrop.bin --gas-drop-wait 3600` |

Sizing:
- What one drop paid in the rehearsal (`e2e/runs/sepolia2-inbound-3`, local LEZ v0.4.1 zone, all in native LEZ):
  - The relayer sent 50,000,000. The one-time account saw 44,829,672 pending, so the credit's own fee was 5,170,328.
  - The receipt and the claim took 10,345,244 together.
  - The transfer took 5,146,826.
  - 29,337,602 were left for the burn, which went through.
- So 50,000,000 per drop pays the credit, the receipt, a claim, a transfer and a burn. The testnet's fee reserve of up
  to 10.4 M per transaction still leaves room.
- Two drops (the ETH and the TUSD claims) need about 100 M to 121 M in the drop account. G2 puts 150 M there.
- `--drop-wait 2400` keeps the relayer from proving a second credit while the testnet sits in a block gap of up to
  about 30 min.
- `--poll-secs 60`: each round that has a job reads the zone's whole history from block 1. It asks up to 1,024
  blocks a call, halved where an answer passes the testnet's 10 MiB cap (span.rs, merged from testnet-041): about 25
  calls at today's height of about 22,000 blocks, more in dense stretches. So the relayer polls slowly, to spare the
  shared RPC.
