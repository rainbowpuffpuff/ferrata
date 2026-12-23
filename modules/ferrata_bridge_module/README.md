# ferrata_bridge_module

The Logos Core module behind the Ferrata Bridge mini-app (`modules/ferrata_bridge_ui`). One method, `wallet(request)`:
`request` is `{"method", "params"}`, the reply always `{"ok": true, "result"}` or `{"ok": false, "error"}`. The Rust
library is `rust-lib/calls` (crate `ferrata-bridge-calls`); the Qt glue only passes the request and the caller through.

## The network session: Logos modules only (ADR 0079)

A person with Logos Basecamp and these modules uses the bridge, and an admin runs it, without any Ferrata process beside
Basecamp (no `seqnet-chain`):

| What | Through |
|---|---|
| LEZ reads (accounts, blocks, the zone id, transactions) | the module's own LEZ JSON-RPC calls to the network's RPC |
| private claim and private burn | `lez_core` (LEZ's wallet: executed, proven, sent), after the person approves in the view |
| plaintext claim, public burn, LEZ admin calls | signed by the module with the phrase's key, after the person approves in the view |
| Ethereum reads | `eth_rpc_module` (or the module's own HTTPS client: then reads only) |
| deposits, vault admin calls | `tx_sender_module`, each send approved in `evm_signer_ui` |
| a release | proven by the module, handed to `ferrata_relayer_module`, its send approved in `evm_signer_ui` |

**Before the person opens a session (the host's set-up, once):**

1. `lez_core`: a LEZ wallet made from the person's phrase (`create_new` with the host's own password, then
   `restore_storage(phrase, depth)`), a client of the network's sequencer. The module never sends the phrase over Logos
   Core's IPC and never needs that password.
2. `wallet {"method": "host", "params": {"program_bin", "relayer", "admin", "freeze_authority"}}`: the bridge program's
   binary `lez_core` proves private calls with (its image is held to the deployment's), the relayer module a release is
   handed to, the vault's role accounts in `keystore_module`.
3. `eth_rpc_module` pointed at the chain; the Ethereum keys in `keystore_module` (`evm_keystore_cli` or its UI).

**Opening:** the view seals the phrase to the module (`seal_key`, then `open_network` with `phrase_sealed`). Either
`network` (a Ferrata test network's gateway) or `lez_rpc` (a bare LEZ RPC address, LEZ v0.4.1): the deployment is then
found by the network's zone id (`getZoneId`) among the ones compiled into the module (the public testnet's of
18 December 2026) and the one `FERRATA_DEPLOYMENT` names on this machine (a JSON file: `name`, `bridge_program` (base58),
`bridge_image_id`, `config_id`, `evm_chain_id`, `vault`, `from_block`, `zone_id`; optional `lez_from_block`, the LEZ block
of the configuration's `Init`, 1 when left out). Every check is listed in the reply:
the sequencer's version, the zone, the bridge program's image, the configuration paired with the vault and the chain,
the vault holding that configuration. `eth_via: "eth_rpc_module"` reads and sends through Logos Core.

**Refused before anything is signed, each with a plain message:** a wallet in `lez_core` for another sequencer or zone,
or without the session's private account /0; a zone id that changed since the open; a bridge program binary whose
image is not the deployment's; a LEZ admin call from a phrase that holds no account of the role (and `Pause`: no
watcher is named); a gas limit or LEZ fee above the module's ceiling.

**The call record:** `wallet {"method": "calls"}` (with no session open), or the view's `info.calls`: every call the
module made outside itself since it was loaded, by target and method.

**The two histories.** A person's burns are found in the zone's own blocks, their deposits and releases in the vault's
events. The module reads both on threads of its own from the moment the session opens: every block since the
configuration's (`lez_from_block`), up to 1,024 a request, and the vault's five events in one request for every 10,000
Ethereum blocks since `from_block`. After that only what is new is read. `wallet {"method": "reading"}` says how far each
is, from memory: `{"zone": {"from", "read_to", "head", "whole", "burns", "refused_burns", "burn_root", "trouble"},
"vault": {"from", "read_to", "head", "whole", "trouble"}}`. `scan` waits for the vault's events and shows the burns found
so far (`zone_read`); `burn`, `release` and the hand-off wait for every block, or say how far the reading is. A block whose
hash is not that of its contents, or that does not follow the one before it, is refused; another chain behind the same
address is read from its start.

**A burn's two numbers:** `i` is the wallet's own tag counter, as `ferrata release --burn` takes it; `burn_index` is its
place in the zone's burn tree, among everyone's burns. A burn the zone refused is in its block but not in the tree.

**Pacing:** at most two requests a second to each RPC host that is not on this machine; HTTP 429 is asked again after
2, 4 and 8 s; the registry is read once a minute at most. What one call needs is read together: the vault's views in one
`eth_call` of Multicall3 (0xcA11bde05977b3631167028862bE2a173976CA11), LEZ's accounts in one JSON-RPC batch. A chain
without Multicall3, or an RPC that answers no batch, is asked one by one.

## Tests and runs

- Native: `cargo test --release -p ferrata-bridge-calls --features lez-041` in `rust-lib` (the network session's tests:
  `net::own`, `zone`, `session::relayer_tests`, `lez`, `jobs`).
- In Logos Basecamp, with Logos modules only (`e2e/basecamp041/own/`, EVIDENCE row 364): the user's round trip, the
  admin's session and the recovery on a LEZ v0.4.1 sequencer, in one go
  ([`e2e/runs/bc041-own-1/`](../../e2e/runs/bc041-own-1/README.md)); LEZ's public testnet opened read only, its registry
  compared with the tokens' LEZ accounts
  ([`records/d-public-open/`](../../e2e/basecamp041/own/records/d-public-open/)).
