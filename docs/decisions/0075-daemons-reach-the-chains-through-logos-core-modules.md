# ADR 0075: In Logos Core, the daemons reach LEZ through `lez_core` and Ethereum through `eth_rpc_module`

- **Date:** 22–23 December 2026
- **Status:** accepted; built and tested with stand-in module calls; run on 23 December 2026 in a headless Logos Core beside a local LEZ v0.4.1 zone: the relayer and the monitor with an anvil fork of Sepolia (steps A–E: run 13, and run 14 with the modules built after the merge), the attestor with the rule (B) guest in the executor (attestor run 2, steps F–K) (`e2e/runs/logoscore-daemons-v041/`, EVIDENCE row 355)
- **Requirements:** RFP-022 U.3

## Context

RFP-022 U.3 asks that each long-running off-chain component be a Logos module with a Logos Core headless daemon,
"using LEZ module and Ethereum module for the respective chains access". Ferrata's two daemons that need both chains
are the relayer (`ferrata_relayer_module`: root imports, checkpoints, releases) and the watchers' `monitor`
(`ferrata_monitor_module`). The third is rule (B)'s attestor (`ferrata_attestor_module`), which `docs/design/bridge.md`
names as the proposed rule's signer: it reads the Logos Blockchain node and its own LEZ node, and signs only a tip that
LEZ node holds final. It read that LEZ node over the sequencer's JSON-RPC (`getBlock`: the block's Borsh bytes), with
`curl` from the module's process. Until this change both modules read Ethereum over plain JSON-RPC (alloy's HTTP client); only
their sends went through Logos Core's send stack (`--send-via logos`, `tx_sender_module`). The relayer module reached LEZ
only through the mini-app devnet's stand-in. The standalone relayer reached it through LEZ's wallet library and the
sequencer's RPC. `monitor` read its node views from the `ferrata-bridge-nodeview` adapter, a client of a sequencer's RPC.

What the two Logos Core modules offer:
- `eth_rpc_module` (6965f32) has `raw_rpc(chain_id, method, params)`. It passes any JSON-RPC method to the endpoint
  configured for the chain and returns the result or the error's code and message. It drops a revert's data.
- `lez_core` 0.8.1 has the LEZ wallet (`get_account_public`, `send_generic_public_transaction`,
  `poll_transaction_status`) and the queries of a sequencer it runs itself (`setup_sequencer`, `start_sequencer`,
  `getBlocks`, `getBlockById`, `getAccount`). Its `getLastFinalizedBlockId` returns the sequencer's newest block, not a
  block Bedrock has finalised: each block's `bedrock_status` gives that. It has no index of an account's transactions and
  no query for a channel's key set.

## Options considered

1. Keep plain JSON-RPC and LEZ's wallet library inside the modules. *Reconstructed for contrast*. The modules would open
   their own connections to both chains, which U.3 rules out.
2. Rewrite every read as a typed method of the two modules. *Reconstructed for contrast*. `eth_rpc_module`'s typed
   methods do not cover `eth_getProof` or `eth_getLogs` with the relayer's filters, and `lez_core` would need new methods
   upstream (an account's transactions, a channel's key set).
3. Keep each daemon's own logic and change only its transport:
   - an alloy transport that hands each JSON-RPC request to `eth_rpc_module.raw_rpc`;
   - a third LEZ zone for the relayer, `--lez-core`, through `lez_core`'s wallet and the blocks of the operator's own LEZ
     node;
   - a third node source for `monitor`, `--node lez_core:...`, through the same node's blocks;
   - plain JSON-RPC stays the default of the standalone binaries.

## Decision

The third.

**Ethereum.** `--eth-via eth_rpc_module` makes the daemon's alloy provider send every JSON-RPC request to `raw_rpc` with
the vault's chain id (`cli/src/logos_eth.rs`, the same file as `monitor/src/logos_eth.rs`). Sends are unchanged: with
`--send-via logos` they go through `tx_sender_module`. The default, `--eth-via rpc`, keeps the plain path.

**The relayer's LEZ side.** `--lez-core` (`cli/src/lez.rs`, `LezCoreZone`) reads actor states with
`get_account_public`. It sends a root import with `send_generic_public_transaction`, paid by the relayer's own LEZ
account (`--lez-account`, in `lez_core`'s open wallet), then waits with `poll_transaction_status`
(`--lez-include-wait`). The exactly-once rules of the plain path still hold: the import's in-flight record is written
before the send and resolved after it, also across a restart. The bridge program's history (roots imported, burns
published) comes from the blocks of the LEZ node that `lez_core` runs for the operator. That node is a follower of the
zone's channel (`setup_sequencer` with a channel key the channel does not accredit, then `start_sequencer`). The scan
(`cli/wallet/src/lezcore.rs`, `Scan`) reads each block once and keeps the next block and the last block's hash in a
scan record in its state directory. Each round it reads that block again: if the hash changed, it reads the history again from
block 1 and says so. `--lez-final-tier` (pending, safe or finalized; default pending, the blocks `--sequencer` reads)
sets the `bedrock_status` a block must reach before the scan keeps it.

**`monitor`'s node view.** `--node lez_core:t0=ID:HASH,keys=URL,...` (`monitor/src/lezcore.rs`) reads the same node's
blocks. A block counts as final only when its `bedrock_status` is `Finalized`. The final blocks are cached as a hash
chain bound to the configuration's T0 and checked block by block, with the nodeview adapter's rules. The channel's key
set comes from the HTTP API of the Logos Blockchain node that the LEZ node follows (`GET URL/channel/CHANNEL`). It is
the one connection the monitor's process opens itself. What cannot be read this way leaves the node unreadable and the
candidate's verdict Blind, never a guess. The view goes through the same rules as the adapter's views, the
founding-committee rule (ADR 0068, `--founding-committee`) included: a candidate that names the vault's founding
committee passes while the channel's live key set still has every founding key and its posting timeframe, and is
cancelled once one is dropped (`monitor/src/lezcore.rs`, `a_lez_core_view_goes_through_the_founding_committee_rule`).

**The attestor's LEZ node.** With `"lez": "lez_core"` (the module's daemon; a one-shot `attest` refuses it, see
below) each round asks the operator's LEZ node inside Logos Core through `lez_core` (`checkpoint/attestor/src/lib.rs`,
`LezCore`): `getLastFinalizedBlockId` once, then `getBlockById` per block it needs. `lez_core` serves a block's id,
hash and `bedrock_status`, not its Borsh bytes. The bytes come from the inscription that the attestor reads from the
Logos Blockchain node anyway. A block is final in LEZ for the attestor when `lez_core` reports it `Finalized` with the
hash that the inscribed block carries and re-hashes to (`LezServed::Header`). Before, the node had to serve the
inscribed block byte for byte, all but the status byte (`LezServed::Bytes`, still the JSON-RPC path).

What the hash commits to (LEZ v0.4.1, the `common` crate; the files, lines and commit in
e2e/runs/logoscore-daemons-v041/upstream.md): `HashableBlockData::compute_hash` is SHA-256 of a
32-byte prefix (`/LEE/v0.3/Message/Block/` and eight zero bytes) and the Borsh encoding of the block's id, its parent's
hash, its timestamp, its transactions and its receipts. That is every field of a `Block` except the stored
`header.hash` and `bedrock_status`. The producing sequencer computes it (`into_pending_block`). A LEZ node recomputes
it before it applies a block, and refuses a block whose stored hash differs (the `chain_state` crate's
`validate_against_tip`: hash integrity, then the id, then the parent's hash).

What the check covers, against the byte comparison it replaces:

- The byte comparison compared the id, the parent's hash, the timestamp, the transactions, the receipts and the stored
  hash field. The attestor parses each inscription strictly and keeps it only if its stored hash equals its re-hash
  (it always did). So an equal hash from `lez_core` means the node holds a block with the same id, parent, timestamp,
  transactions and receipts as the inscription. That is what the byte comparison showed, provided SHA-256 has no
  collision and the strict parse admits one encoding per block.
- The status is checked as before: `Finalized`, and only among inscriptions at or below the Logos Blockchain node's
  last irreversible block.
- `lez_core` answers with another id: a fault (the round is an error). The node's newest block tells "not held" from
  "failed": `getBlockById` answers an empty string for both (lez_core 0.8.0 and 0.8.2, `LEZCoreModule::getBlockById`).
  An id above the newest block is not held; an empty answer at or below it is a fault. A refused or unanswered call is
  a fault. Nothing is signed in any of these.

What it does not cover:

- `lez_core` reports the hash its node stored, through core_ffi's block query, and does not recompute it per call.
  The check therefore rests on the node's own apply path, which recomputed the hash. The byte comparison checked the
  bytes the node served at each call. A node whose storage held other contents under a matching stored hash would
  pass the new check and fail the old one. Both checks trust the operator's own node for the status.
- Two inscriptions with equal hashes but different bytes would not be told apart. That needs a SHA-256 collision, or a
  second encoding of one block, which the strict parse refuses.

**The attestor's Logos Blockchain node** (the channel's inscriptions, its key set, the last irreversible block) stays
on the node's HTTP API, read with `curl` from the module's process as before. Looked at once, on 23 December 2026
(public GitHub):

- the 255 public repositories of the logos-co organisation: no module of the Logos Blockchain among them;
- the 45 of the logos-blockchain organisation, two of them Logos Core modules of this chain:
  - `logos-blockchain-module` (`blockchain_module.lidl` on master, pushed 17 December 2026) serves blocks by slot range
    (`get_blocks`), the last irreversible block (`get_cryptarchia_info`, `subscribe_to_lib_blocks`) and a channel's
    state (`get_channel_state`). It serves them only for the node it starts itself (`start(config_path, deployment)`).
    The attestor could read through it only if the operator ran their Logos Blockchain node inside Logos Core. That is
    another deployment of the node, not tried here; its block JSON was not checked against the attestor's transaction
    encoder.
  - `lez-indexer-module` (main, pushed 9 December 2026) runs LEZ's indexer and serves LEZ blocks. It does not serve the
    channel's Mantle transactions, which the inscription checks need.

RFP-022 U.3 names the LEZ module and the Ethereum module only.

**The record.** Each daemon's start line names both paths (`lezVia`, `ethVia`). Its stop line counts the module calls
by module and method (`moduleCalls`). Each attestor round's record names its paths (`lezVia`, `bedrockVia`), its saved
answers keep `lez_core`'s replies (`lez_core-getBlockById-<id>.json` in the round's `lez` folder, which the
attestor's replay reads), and its
status counts the module calls.

**Start and stop reply at once.** A module's call to another module from a worker thread is served on the calling
module's Qt main thread (logos-rust-sdk's plugin source, lines 212–222: a `Qt::BlockingQueuedConnection`; EVIDENCE row 121 found
this for sends). Each reply of the module holds that thread until it is given. Before this change, `start` waited for
the daemon's start line and `stop` joined the daemon's thread. A daemon that sets itself up through `eth_rpc_module` and
`lez_core` then waits for the very thread that waits for it. In the acceptance run's eighth attempt, `start` returned
only when its 300 s ran out, and `stop` never returned. So when a daemon calls other modules (`--send-via logos`,
`--eth-via eth_rpc_module`, `--lez-core`, a `lez_core` node, the attestor's `"lez": "lez_core"`):

- `start` and `stop` reply at once (`"waits":false`, `"stopping":true`), and the caller reads `status`;
- a module being unloaded waits for its daemon on another thread, then reports `unload_finished` (the SDK's
  `Shutdown::Asynchronous`, bounded by the host's grace period);
- the blocking `run` refuses all of these paths, where it used to refuse only `--send-via logos`; the attestor's
  one-shot `attest` refuses `lez_core`.

The plain paths keep the waiting replies. Each calls crate tests this with a stand-in module call held as the main
thread would hold it (`modules/ferrata_relayer_module/rust-lib/calls/tests/replies_at_once.rs`,
`modules/ferrata_monitor_module/rust-lib/calls/tests/replies_at_once.rs`,
`modules/ferrata_attestor_module/rust-lib/calls/tests/lez_core_daemon.rs`).

## Rationale and trade-offs

The transport keeps the daemons' Ethereum code as it was: providers, confirmations, receipts, the exactly-once rules
and their tests. Only the path of each request changes, and `raw_rpc` passes every method the daemons use. The cost is
that a dry run's revert reason reaches the daemon as the endpoint's message only, without the revert data.

`lez_core` serves blocks only for a sequencer it runs itself. So the operator runs a follower of the zone's channel
inside Logos Core, and both daemons read that node and nothing else on LEZ. The trade-offs:

- The relayer's first scan reads the zone's whole history from block 1. Later scans read only new blocks.
- A change below the scan's point costs a full rescan.
- The follower must have the zone's blocks before the relayer trusts them. With the default tier the relayer keeps
  what the follower has (as `--sequencer` reads the producing sequencer). With `finalized` it waits for Bedrock
  (about 7.8 h behind the head on the public testnet: ADR 0069).

The key set comes from the Logos Blockchain node's HTTP API because `lez_core` 0.8.1 answers no channel query and
`blockchain_module`, which would, runs a node of its own. It is the operator's own node, so no other party is asked,
but it is a connection outside Logos Core. The acceptance run checks that it is the monitor process's only one.

The standalone binaries keep their plain paths. An operator who runs them outside Logos Core still can, and CI's
existing runs stay as they were.

Replying at once moves the setup's errors from the `start` reply to `status`. A caller that took `"verdict":"started"`
as a finished setup now has to read `status` for the start line or the error. The modules' other option was to keep
waiting while spinning the Qt event loop from Rust; the SDK offers no call for that.

## Sources

- `cli/src/logos_eth.rs`, `monitor/src/logos_eth.rs` (the transport over `raw_rpc`; their tests: a stand-in module
  call)
- `cli/src/lez.rs` (`LezCoreZone`, its tests `lez_core_zone`), `cli/wallet/src/lezcore.rs` (the scan; its tests run with
  `--features lezcore` in CI)
- `cli/src/relayerd.rs` (`--lez-core`, `--lez-final-tier`, `--lez-include-wait`, `--eth-via`; the start and stop lines)
- `monitor/src/lezcore.rs` (the node view), `monitor/src/cli.rs` (`--eth-via`)
- `checkpoint/attestor/src/lib.rs` (`LezServed`, `LezCore`, `round_with`), `checkpoint/attestor/tests/lez_core.rs` (the
  same tips as through the bytes; another hash, another id, a status below final, `lez_core` refusing or silent:
  nothing signed), `modules/ferrata_attestor_module/rust-lib/calls/tests/lez_core_daemon.rs` (the module's loop on a
  stand-in `lez_core`)
- e2e/runs/logoscore-daemons-v041/upstream.md (the upstream code read, with commits, lines and links: LEZ v0.4.1's
  `HashableBlockData::compute_hash`, `Block::recompute_hash` and `validate_against_tip`; `lez_core` 0.8.0 and
  0.8.2's `LEZCoreModule::getBlockById`; the Logos Blockchain's two Logos Core modules, read on 23 December 2026)
- `modules/ferrata_relayer_module/rust-lib/calls/src/lib.rs`, `modules/ferrata_monitor_module/rust-lib/calls/src/lib.rs`
  and `modules/ferrata_attestor_module/rust-lib/calls/src/lib.rs` (`start`, `stop`, `stop_for_unload`); each module's
  `src/lib.rs` (`about_to_unload`)
- `e2e/runs/logoscore-daemons-v041/README.md` (the acceptance runs: A–E, and the attestor's F–K)
- `docs/guides/operator-guide.md` (install, configure, run, monitor)
- EVIDENCE row 355
