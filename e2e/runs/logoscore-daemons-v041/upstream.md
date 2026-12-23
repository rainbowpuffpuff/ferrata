# The upstream code ADR 0075 rests on

Read on 22 and 23 December 2026, for [ADR 0075](../../../docs/decisions/0075-daemons-reach-the-chains-through-logos-core-modules.md)
and the attestor's `lez_core` check. Each item names the repository, the commit (or the tree that was read) and the
lines; the quotes are short and exact.

## LEZ v0.4.1: what a block's hash commits to

`logos-blockchain/logos-execution-zone` at `347821138182b9daf09b5a8472ef003d959f51b2` (tag `v0.4.1`), the source
the zone's bundle was built from.

- [`lez/common/src/block.rs`, lines 149–176](https://github.com/logos-blockchain/logos-execution-zone/blob/347821138182b9daf09b5a8472ef003d959f51b2/lez/common/src/block.rs#L149-L176):
  `HashableBlockData` holds `block_id`, `prev_block_hash`, `timestamp`, `transactions` and `receipts`, and
  `compute_hash` is "`SHA256(PREFIX || borsh(self))`. The single source of truth for both producing and verifying a
  block hash", with `PREFIX` the 32 bytes `b"/LEE/v0.3/Message/Block/\x00\x00\x00\x00\x00\x00\x00\x00"`. Line 124,
  `Block::recompute_hash`, hashes a stored block's fields that way. A block's stored `header.hash` and its
  `bedrock_status` are not among the hashed fields.
- [`lez/chain_state/src/apply.rs`, lines 100–110](https://github.com/logos-blockchain/logos-execution-zone/blob/347821138182b9daf09b5a8472ef003d959f51b2/lez/chain_state/src/apply.rs#L100-L110):
  `validate_against_tip` "Checks that `block` is the valid continuation of `tip`: hash integrity, then block-id
  continuity, then `prev_block_hash` linkage"; its first step returns `BlockIngestError::HashMismatch` when
  `block.recompute_hash()` differs from `block.header.hash`.

## `lez_core`: what `getBlockById` answers

`logos-blockchain/logos-execution-zone-module`, `src/lez_core_module.cpp`, at `0fd84176` (version 0.8.0, lines
1577–1606) and `8f165ae2` (0.8.2, lines 1587–1616, the same code); the package the runs load is 0.8.1, built from
upstream's `5abb4403` (`/home/q/ferrata-lezcore041/logos/lgx-lez_core-main`, `669efff5…`). `LEZCoreModule::getBlockById`
returns an empty string when the sequencer is not started, when the id does not parse, when
`sequencer_ffi_query_block` fails, and when the block is not found ("block with id %s not found" goes to stderr
only); otherwise the block as JSON (`ffiBlockToJson`), with the stored hash and `bedrock_status`. It does not
recompute the hash.

## A Logos module for the Logos Blockchain node's inscriptions and finality

Looked at once, on 23 December 2026 at 01:34Z, through GitHub's public API:

- the public repositories of the `logos-co` organisation: 255, none a module of the Logos Blockchain;
- the 45 of the `logos-blockchain` organisation, two of them Logos Core modules of this chain:
  - `logos-blockchain/logos-blockchain-module`, branch `master` (pushed 17 December 2026, tree `b8bb3f94…`),
    `blockchain_module.lidl`: `start(config_path, deployment)` starts a node inside the module; `get_blocks` (a slot
    range), `get_cryptarchia_info`, `subscribe_to_lib_blocks` and `get_channel_state` serve that node only;
  - `logos-blockchain/lez-indexer-module`, branch `main` (pushed 9 December 2026, tree `55cf6c7f…`),
    `src/lez_indexer_module_impl.h`: runs LEZ's indexer and serves LEZ blocks, not the channel's Mantle transactions.

RFP-022 U.3 names the LEZ module and the Ethereum module only. The attestor and `monitor` keep reading the operator's
Logos Blockchain node over its HTTP API.
