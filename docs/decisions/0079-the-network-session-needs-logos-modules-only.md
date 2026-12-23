# ADR 0079: The mini-app's network session needs Logos modules only: LEZ through lez_core and the module's own RPC reads, Ethereum through eth_rpc_module and tx_sender_module

- **Date:** 23 December 2026
- **Status:** accepted; built and tested natively (109 tests of `ferrata-bridge-calls`, a deliberate fault for each rule
  caught by a named test); the public LEZ testnet opened read-only in Logos Basecamp (`e2e/basecamp041/own/records/
  d-public-open/`); the user's and the admin's run on a LEZ v0.4.1 sequencer in `e2e/basecamp041/own/`
- **Requirements:** RFP-022 Usability #1 and #2
- **Amends:** ADR 0075 and ADR 0076 (what the module asks of `lez_core`, `eth_rpc_module`, `tx_sender_module` and
  `ferrata_relayer_module` in a network session; the chain-service session stays as they describe it)

## Context

A person who runs Logos Basecamp should be able to use the bridge, and its admin to run it, with Logos modules only.
Until now the mini-app's network session needed `seqnet-chain`, a Ferrata process beside Basecamp: it held the
session's seed and LEZ wallet, proved private claims and burns, signed LEZ admin calls at its role gate, and read the
zone's history. A person who installs Basecamp does not have it.

`lez_core` (Logos's LEZ wallet module, LEZ v0.4.1) can hold a LEZ wallet made from a phrase (`create_new`, then
`restore_storage`), execute and prove a private transaction, and send it (`send_generic_private_transaction_with_accounts`).
`eth_rpc_module` reads Ethereum; `tx_sender_module` sends, each send approved by the person in `evm_signer_ui`.
`ferrata_relayer_module` wraps and sends a release (ADR 0076).

## Decision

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
   asks `lez_core` to dry-run, prove and send it; inclusion is read with `getTransaction`, and "applied" means the
   account the call writes exists. There is no fallback. The private account pays the LEZ fee inside the proof; the
   module refuses a gas limit or fee above its ceiling before anything is signed.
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
   HTTP 429 is asked again after 2, 4 and 8 s. The registry is read once a minute at most.

## Options considered

1. Keep `seqnet-chain` beside Basecamp for what `lez_core` cannot do. *Ruled out:* it is what RFP-022 Usability #1 and #2
   ask to remove, and `lez_core` can do each of those things (2 to 4 above).
2. Send the phrase to `lez_core` from the module (`restore_storage` called by the module). *Ruled out:* the phrase would
   cross Logos Core's IPC, where other modules' traffic goes; the person's wallet app is where it belongs.
3. Fall back to the module's own prover when `lez_core` cannot prove. *Ruled out:* two paths to keep honest, and a
   private call proven by whichever answered first; a refusal says what is missing instead.
4. Find a bare RPC's deployment by asking the network for a configuration file. *Ruled out:* a bare LEZ RPC serves none;
   the zone id is what LEZ v0.4.1 binds every signature to, so it names the chain exactly.

## Consequences

- A person needs Logos Basecamp, its modules and the mini-app; an admin, a phrase holding the role's LEZ account.
- The gas drop (a network relayer paying a private call's fee) is not in the network session: the person's private
  account pays. It stays with the chain-service session until a network publishes a relayer the module can reach.
- `lez_core` must hold the phrase's wallet before a private call: a person who has not set it up gets a refusal that
  says so, before anything is signed.
- `FERRATA_DEPLOYMENT` is this machine's word for a private zone; the module says where each deployment came from.
