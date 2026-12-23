# ADR 0079: The mini-app's network session needs Logos modules only: LEZ through `lez_core` and the module's own RPC reads, Ethereum through `eth_rpc_module` and `tx_sender_module`

- **Date:** 23 December 2026
- **Status:** accepted; built; the user's, the admin's and the recovery's session run in Logos Basecamp on a LEZ v0.4.1 sequencer with real proofs; LEZ's public testnet opened there read only
- **Requirements:** RFP-022 U.1, U.2

It amends ADR 0075 and ADR 0076: what the module asks of `lez_core`, `eth_rpc_module`, `tx_sender_module` and
`ferrata_relayer_module` in a network session. The chain-service session stays as they describe it.

## Context

A person who runs Logos Basecamp should be able to use the bridge, and its admin to run it, with Logos modules only.
Until now the mini-app's network session needed `seqnet-chain`, a Ferrata process beside Basecamp: it held the
session's seed and LEZ wallet, proved private claims and burns, signed LEZ admin calls at its role gate, and read the
zone's history. A person who installs Basecamp does not have it.

`lez_core` (Logos's LEZ wallet module, LEZ v0.4.1) can hold a LEZ wallet made from a phrase (`create_new`, then
`restore_storage`), execute and prove a private transaction, and send it (`send_generic_private_transaction_with_accounts`).
`eth_rpc_module` reads Ethereum; `tx_sender_module` sends, each send approved by the person in `evm_signer_ui`.
`ferrata_relayer_module` wraps and sends a release (ADR 0076).

## Options considered

1. Keep `seqnet-chain` beside Basecamp for what `lez_core` cannot do.
   *Ruled out:* RFP-022 U.1 (all off-chain software as Logos modules): `lez_core` can do each of those things (2 to 4
   below).
2. Send the phrase to `lez_core` from the module (`restore_storage` called by the module).
   *Ruled out:* RFP-022 Priv.4 (information that connects the two legs never leaves the user's control): the phrase would
   cross Logos Core's IPC, where other modules' traffic goes; the person's wallet app is where it belongs.
3. Fall back to the module's own prover when `lez_core` cannot prove. *Reconstructed for contrast*: two paths to keep
   honest, and a private call proven by whichever answered first; a refusal says what is missing instead.
4. Find a bare RPC's deployment by asking the network for a configuration file.
   *Ruled out:* RFP-022 F.15 (each deployment refers to one zone): a bare LEZ RPC serves no such file, and the zone id is
   what LEZ v0.4.1 binds every signature to, so it names the chain exactly.
5. Find the person's burns by asking the RPC for the record of each tag in turn.
   *Ruled out:* RFP-022 Priv.4 and RFP-022 R.5: it tells the RPC which burns belong together, stops at the first counter
   that is missing, and gives neither a burn's place in the burn tree (a private and a public burn can stand in one block,
   and a burn refused at first can be applied later) nor the other people's burns a release's path needs.
6. Read the histories again at each look.
   *Ruled out:* RFP-022 R.5 (every claimable deposit and unredeemed burn found from the credentials alone): on the public
   testnet that took more than the 15 s a call may take, so nothing was found at all, and it takes longer every day.
7. The session needs Logos modules only, and reads both histories once, in the background.

## Decision

Option 7:

1. **No chain service in a network session.** `open_network` takes either a Ferrata test network's gateway or a bare LEZ
   RPC address (`lez_rpc`). For a bare address the module asks the network for its zone (`getZoneId`, LEZ #1168) and
   finds the deployment that runs in that zone: one compiled into the module (the public testnet's of 18 December
   2026), or the one this machine names in `FERRATA_DEPLOYMENT` (a private zone, a run). It then checks the deployment
   as for a gateway: the bridge program carries the deployment's image id; its configuration is paired with the vault
   and the chain; the vault holds that configuration. No `/wallet/config.json` is read.
2. **The phrase never leaves the view and the module.** The module does not send it over Logos Core's IPC and needs no
   wallet password. The LEZ wallet lives in `lez_core`, made there from the same phrase by the host (Basecamp's set-up;
   the person's wallet app in practice). Before every private call the module checks the wallet `lez_core` holds: a
   client of the session's sequencer (`get_sequencer_addr`), in the session's zone (the zone read again at that
   address: a zone that changed since the open refuses), holding the session's private account /0 (`list_accounts`).
3. **Private claims and burns are proven and sent by `lez_core`.** The module builds the call, checks that the bridge
   program binary this machine names (`host.program_bin`) runs the deployment's image, shows the call for approval, then
   asks `lez_core` to dry-run, prove and send it; inclusion is read with `getTransaction`, and whether the call was
   applied with its block, which names its reverted transactions (public calls alike; only when that block cannot be
   read does the account the call writes decide, and the reply says so). There is no fallback. The private account pays
   the LEZ fee inside the proof; the module refuses a gas limit or fee above its ceiling before anything is signed.
4. **Public calls and admin calls are signed by the module** with the phrase's own key, after the person approves them in
   the view. A LEZ admin call is signed by the phrase's account that the configuration names for the role (admin,
   freeze authority); public /0 pays the fee. A phrase without the role's account is refused before anything is signed,
   and so is `Pause`, which needs a watcher no configuration names yet. `Freeze`, its lift, `Pause` and `Tick` read their
   time from the newest record the attestation program holds for the configuration's instance (for a record in the
   Gloas layout with its execution block's header, read through the session's Ethereum path).
5. **Ethereum through Logos Core when the host has its modules:** reads through `eth_rpc_module`, deposits and vault
   admin calls through `tx_sender_module` (approved in `evm_signer_ui`), a release handed to `ferrata_relayer_module`.
   Without them the module reads over plain HTTPS and sends nothing; the view says where a deposit can be made instead.
6. **The record.** The module counts every call it makes outside itself, by target and method (`wallet calls`; the
   view's `info.calls`): `lez_core`, `eth_rpc_module`, `tx_sender_module`, `ferrata_relayer_module`, and its own LEZ
   JSON-RPC and (plain HTTPS sessions only) Ethereum JSON-RPC calls.
7. **Public endpoints are paced:** at most two requests a second to each RPC host that is not on this machine, and an
   HTTP 429 is asked again after 2, 4 and 8 s. The registry is read once a minute at most, and what a call needs is read
   together (Multicall3 on Ethereum, a JSON-RPC batch on LEZ): read one by one, the registry of two tokens took about 41
   requests, more than the 15 s a call may take (found on the public testnet, 23 December).
8. **The zone's history and the vault's are read once, in the background, whole.** From the session's opening the module
   reads every LEZ block since the configuration's `Init` (`getBlockRange`, up to 1,024 blocks a request) and the vault's
   events since its deployment (one `eth_getLogs` for all five, 10,000 blocks a request), then only what is new. The
   person's burns are found by their tags in the burns the zone applied, in the order the zone applied them, which is the
   order of the burn tree a release is proven against: no question to anyone is about one burn, one tag or one account of
   the person's burns. Each block is held to its own hash and to the one before it. A step that needs all of it (a new
   burn's counter, a release) waits for it, or says how far the reading is; the view shows the same (`reading`). Read on
   the public testnet on 23 December 2026: 5,078 LEZ blocks in 5 requests, 29,786 Ethereum blocks in 3; the burn tree's
   root at 2 burns is the one the vault had accepted, and at 20 burns the one of the checkpoint `ferrata-attestor`
   prepared.

## Rationale and trade-offs

- A person needs Logos Basecamp, its modules and the mini-app; an admin, a phrase holding the role's LEZ account.
- The gas drop (a network relayer paying a private call's fee) is not in the network session: the person's private
  account pays. It stays with the chain-service session until a network publishes a relayer the module can reach.
- `lez_core` must hold the phrase's wallet before a private call: a person who has not set it up gets a refusal that
  says so, before anything is signed.
- `FERRATA_DEPLOYMENT` is this machine's word for a private zone; the module says where each deployment came from.
- A session's first look at the positions waits until the vault's events are read (seconds today, 3 requests), and shows
  the burns found so far while the zone's blocks are still being read. The public testnet makes about 5,000 blocks a day:
  5 requests more for each day since the configuration, every time a session opens. Keeping what was read on disk, or an
  indexer module, would shorten that; neither is built.
- An RPC that serves an old or a wrong chain can hide a burn, but not make a wrong release: the release's proof is made
  against the burn root the vault accepted, and the module refuses when its own tree gives another.

## Sources

- `modules/ferrata_bridge_module/rust-lib/calls/src/net.rs` (`open_network`, the two histories, the pacing),
  `modules/ferrata_bridge_module/rust-lib/calls/src/zone.rs` (the zone's blocks and burns),
  `modules/ferrata_bridge_module/rust-lib/calls/src/lez.rs` (the checks of `lez_core`'s wallet)
- `modules/ferrata_bridge_module/rust-lib/calls/tests/network_session.rs` (the session against stand-ins of both chains)
- `modules/ferrata_bridge_ui/qml/Main.qml`, `modules/ferrata_bridge_ui/qmltest/tst_network.qml` (the view and its test)
- `modules/ferrata_bridge_module/README.md`, `e2e/basecamp041/own/README.md`
- `e2e/runs/bc041-own-1/README.md` (the run in one go: EVIDENCE row 364)
- `e2e/basecamp041/own/records/d-public-open/public-open.json` (the public LEZ testnet opened in Basecamp, read only)
