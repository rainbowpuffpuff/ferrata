# What the LEZ v0.4 and Logos Blockchain sources say about bridging to Ethereum

## 1. Scope, sources and labels

This note records what the published code says about one question: can an Ethereum contract verify that a token was burned on the Logos Execution Zone (LEZ), and what must it trust? It also collects the surrounding facts a LEZ↔Ethereum bridge depends on.

**Sources, read on 9 November 2026.**
- LEZ, tag [`v0.4.0-rc1`](https://github.com/logos-blockchain/logos-execution-zone/tree/v0.4.0-rc1) (`1806e87`, released 2026-10-29; not marked Latest, v0.3.2 is).
- Logos Blockchain (Bedrock) at [`ee5e344`](https://github.com/logos-blockchain/logos-blockchain/tree/ee5e344) (HEAD on 2026-11-09). LEZ pins an older rev, `d480efc6`.
- [lez-programs@6674d78](https://github.com/logos-blockchain/lez-programs/tree/6674d78), [spel@c6f73ce](https://github.com/logos-co/spel/tree/c6f73ce), [risc0 v3.0.5](https://github.com/risc0/risc0/tree/v3.0.5), [risc0-ethereum v3.0.1](https://github.com/risc0/risc0-ethereum/tree/v3.0.1) and `main`, and the Logos module repositories at the commits linked in §8.

**LEZ v0.4.0 (27 November 2026) has no cross-zone messaging**: [logos-execution-zone#1147](https://github.com/logos-blockchain/logos-execution-zone/pull/1147) removed it, after [#1092](https://github.com/logos-blockchain/logos-execution-zone/pull/1092) had let any program send and receive cross-zone messages. v0.4.0 has no `cross_zone_*`, `ping_*`, `bridge_lock` or `wrapped_token` program and no dead-letter RPC, so the passages below on cross-zone messaging, `bridge_lock` and `wrapped_token` describe the release candidates (these sources are rc1's) only. What else v0.4.0 changes for Ferrata is in [`port-v0.4.0.md`](../port-v0.4.0.md).

Line links point at the tag or commit above. For other repositories, the link goes to the repository, commit or issue, and the path and lines are given in text.

**Labels.** Unlabelled statements describe what the tagged code does. **Planned** marks something that exists only as a comment, TODO, issue or roadmap entry. **[M]** is a measured or published number. **[E]** is an estimate, with its basis; it has not been measured. **[U]** or UNCONFIRMED means inferred but not tested, or not checked.

## 2. Summary: ten findings

1. A LEZ block has no state root, transactions root, proposer or signature; the only Merkle root in state is the private commitment set's ([`block.rs:51-91`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/common/src/block.rs#L51-L91), [`state/mod.rs:156-175`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L156-L175)).
2. The block hash covers transactions and the `reverted` list, so transaction messages are committed; events and state writes are not ([`block.rs:131-149`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/common/src/block.rs#L131-L149)).
3. `bedrock_status` sits outside the hash and can show `Finalized` early ([#1053](https://github.com/logos-blockchain/logos-execution-zone/issues/1053), open); `Safe` is never assigned.
4. Finality is Bedrock's k-deep LIB as seen by the connected node, with no certificate; about 1 h on the repo's testnet template **[E]**.
5. Validity comes only from re-execution; consensus depends on r0vm cycle counts that a RISC Zero receipt does not contain ([`apply.rs:628-648`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L628-L648)).
6. Bedrock has no light client, and leader proofs use UTXO roots that headers do not commit to ([`header/mod.rs:64-72`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/header/mod.rs#L64-L72)).
7. The only source-proof hook, `l1_inclusion_witness`, "MUST be `None` in v1"; the roadmap's "Native Zone" is post-mainnet ([`cross_zone_inbox/core/src/lib.rs:123-124`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_inbox/core/src/lib.rs#L123-L124)).
8. LEZ's own exits trust sequencer committees; native `Withdraw` is disabled ([`bridge/src/main.rs:24`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/bridge/src/main.rs#L24)).
9. At most 4 privacy-preserving (PP) transactions fit in a block, each paid from the sender's own private account ([`market.rs:44-59`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/market.rs#L44-L59)).
10. Signed messages carry no chain id ([`public_transaction/message.rs:16`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/public_transaction/message.rs#L16)), and no token program, authority library, SPEL or wallet SDK is released for v0.4 (§8).

## 3. Blocks, finality and state commitments

**Blocks.**
- `Block{header{block_id, prev_block_hash, hash, timestamp}, body{transactions, reverted}, bedrock_status}` ([`block.rs:51-91`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/common/src/block.rs#L51-L91)).
- `hash = SHA256("/LEE/v0.3/Message/Block/" ‖ borsh(id, prev, timestamp, txs, reverted))`; `bedrock_status` is not hashed ([`block.rs:131-149`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/common/src/block.rs#L131-L149)).
- Each block ends with a forced fee transaction, then the clock tick ([`apply.rs:149-168`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L149-L168)).
- The timestamp is the producer's wall clock ([`sequencer/core/src/lib.rs:2029`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/core/src/lib.rs#L2029)); apply checks only the hash, `id = tip+1` and `prev_block_hash` ([`apply.rs:97-138`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L97-L138)).

**Publication.** A block is borsh-encoded as a channel inscription ([`bedrock/src/actor.rs:1041-1045`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/actors/bedrock/src/actor.rs#L1041-L1045)) in a Mantle transaction signed with the sequencer's Ed25519 channel key ([`:366-379`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/actors/bedrock/src/actor.rs#L366-L379)); that is the only signature on a block. `InscriptionOp{channel_id, inscription, parent: MsgId, signer}` forms a lineage per channel ([`:352-364`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/actors/bedrock/src/actor.rs#L352-L364)); `MsgId = Blake2b-256(encode(op))` ([`inscribe.rs:104-109`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/mantle/ops/channel/inscribe.rs#L104-L109)). Bedrock accepts an inscription only if `parent == tip_message` and `signer == accredited_keys[round_robin(slot)]` ([`inscribe.rs:175-216`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/mantle/ops/channel/inscribe.rs#L175-L216); [`DECENTRALIZED_SEQUENCING.md:8`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/zone-sdk/DECENTRALIZED_SEQUENCING.md#L8)). Accreditation follows stake ([`sequencer_stake/core/src/lib.rs:196-209`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/sequencer_stake/core/src/lib.rs#L196-L209)).

**Finality.**
- `BedrockStatus` ([`block.rs:79-84`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/common/src/block.rs#L79-L84)): `Pending` at creation; `Finalized` once the inscription is at or below the Bedrock LIB ([`storage/src/actor.rs:247-262`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/actors/storage/src/actor.rs#L247-L262)). The indexer streams only up to the connected node's `lib_slot` ([`zone_indexer.rs:44-60`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/zone_indexer.rs#L44-L60)) and stamps what it accepts `Finalized` ([`block_store.rs:342-343`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/indexer/core/src/block_store.rs#L342-L343)). So `Finalized` means "at least k deep, according to the node LEZ is connected to".
- Followers store an adopted block's inscribed status verbatim, so a block can show `Finalized` early ([#1053](https://github.com/logos-blockchain/logos-execution-zone/issues/1053), open). Treat the field as local metadata.
- `Safe` is set only in a mock ([`mock_service.rs:140-141`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/indexer/service/src/mock_service.rs#L140-L141)).
- Bedrock's LIB is the deepest block within k of the tip; fork choice never switches deeper than k ([`cryptarchia-engine/src/lib.rs:64-86`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/consensus/cryptarchia-engine/src/lib.rs#L64-L86), [`:132-156`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/consensus/cryptarchia-engine/src/lib.rs#L132-L156)); bootstrapping nodes use a density rule ([`:93-128`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/consensus/cryptarchia-engine/src/lib.rs#L93-L128)). There is no finality certificate.
- The repo's testnet template sets k=120, f=1/30, 1 s slots ([`deployment-template.yaml:21-36`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/deployment/ceremony/genesis/testnet/deployment-template.yaml#L21-L36)); live values are UNCONFIRMED. That gives k/f = 3,600 slots, about 1 h plus inclusion **[E]**; LEZ's local docker Bedrock (k=5, f=1/2, [`deployment-settings.yaml:20-30`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/bedrock/deployment-settings.yaml#L20-L30)) about 10 s **[E]**.

**Two tiers and validity.** LEZ keeps a `final` tier from finalized inscriptions and a `head` tier folded over the unfinalized lineage ([`chain.rs:1-3`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/chain.rs#L1-L3), [`:57-79`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/chain.rs#L57-L79)). Sequencer and indexer re-execute every block through one `apply_block` ([`apply.rs:88-95`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L88-L95)); "any `Err` invalidates the block" ([`apply.rs:338-343`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L338-L343)). An invalid finalized block is "Parked": the final tip stays while `final_msg` moves past it ([`chain.rs:476-505`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/chain.rs#L476-L505)). Invalid finalized inscriptions are slashable faults ([`slasher/src/protocol.rs:24-32`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/actors/slasher/src/protocol.rs#L24-L32)).

**State.** `V03State = {public_state, (CommitmentSet, NullifierSet), publications, recovery_bindings}` ([`state/mod.rs:156-175`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L156-L175)). The only Merkle root is the commitment set's ([`:206-209`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L206-L209)), with a `root_history` entry per applied transaction ([`:84`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L84)), served by sequencer RPC `getProofsAndRoot` ([`rpc/src/lib.rs:119-133`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/service/rpc/src/lib.rs#L119-L133)) and visible on chain only inside private transactions. Nullifiers, publications and bindings are plain sets and maps ([`state/mod.rs:111-129`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L111-L129)). No state commitment appears in blocks or inscriptions.

## 4. What an outside verifier would have to establish

A contract releasing funds against a LEZ burn needs three facts: inclusion (O3), validity of the block and its ancestors (O2), and finality of the inscription on Bedrock (O1).

### O3: the burn is in a given LEZ block

**Exists.** The block hash commits to the transactions and `reverted` (§3), so a RISC Zero guest can recompute hashes, check `prev_block_hash` continuity, find a burn and check it is not reverted. A burn is committed if it appears in the transaction's public message: a public root call, or a private transaction's boundary message to the bridge program. It is **not** committed as an event (events are computed during apply, [`apply.rs:145-262`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L145-L262)) or as a state write (no state root).

**Limits.** A burn reached only through a nested call does not appear in the message. The burning program must be immutable, or its owner can redefine a burn (`immutable` flag, [`state/mod.rs:335-339`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L335-L339)). O3 alone says nothing about validity or finality: anyone can compute a LEZ block hash.

**Cost [E].** One hour of blocks (about 0.4 MB empty, plus about 223 KB per private transaction) is roughly 5–20M guest cycles including signature checks, about 6–25 min of CPU at the measured M2 Pro rate, plus recursion and an x86 Groth16 wrap.

### O2: the block and its ancestors are valid

**Exists.** No proof of any kind. The only hook, `l1_inclusion_witness`, is "Reserved for a future source-state proof; MUST be `None` in v1" ([`cross_zone_inbox/core/src/lib.rs:123-124`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_inbox/core/src/lib.rs#L123-L124)) and asserted `None` ([`cross_zone_inbox/src/main.rs:40-43`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_inbox/src/main.rs#L40-L43)). Earlier explorations were closed: [#512](https://github.com/logos-blockchain/logos-execution-zone/issues/512), [#645](https://github.com/logos-blockchain/logos-execution-zone/issues/645), [#68](https://github.com/logos-blockchain/logos-execution-zone/issues/68) (frozen, private-state provability), [#57](https://github.com/logos-blockchain/logos-execution-zone/issues/57) (pre-rewrite; no code survives).

**Blocks a proof today.**
- *Metering.* Cycle counts from the host-side executor ([`program/mod.rs:104-162`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/program/mod.rs#L104-L162)) decide fees ([`apply.rs:628-648`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L628-L648)), refunds ([`:666-698`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L666-L698)), the 10M block gas cap ([`market.rs:10-15`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/market.rs#L10-L15)) and out-of-gas reverts ([`program/mod.rs:139-154`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/program/mod.rs#L139-L154)). The forced fee transaction is byte-compared against the recomputed summary ([`apply.rs:221-234`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L221-L234)). A RISC Zero `ReceiptClaim` is `{pre, post, exit_code, input, output}`, with no cycle count (risc0 v3.0.5, `risc0/zkvm/src/claim/receipt.rs:57-72`), and out-of-gas is an executor error, not a provable exit. A guest must replicate r0vm's user-cycle accounting exactly, or LEZ must change its rule; any mismatch accepts blocks nodes reject, or the reverse.
- *No state root.* A guest would keep its own commitments over accounts, the commitment-tree frontier, root history and nullifiers. This needs no header change.
- *Composition.* The native token and loader run as in-host Rust ([`public_backend.rs:58-93`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/validated_state_diff/public_backend.rs#L58-L93)); `env::verify` resolves only `Halted(0)` claims ([`program/mod.rs:189-191`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/program/mod.rs#L189-L191)). Private receipts compose, but nodes also check root history and nullifier freshness ([`state/mod.rs:606-626`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L606-L626)) and `Disclosed` claims against live state ([`validated_state_diff/mod.rs:618-651`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/validated_state_diff/mod.rs#L618-L651)), outside the receipt.
- *No sound slice.* One failing transaction voids the block; nonces advance on any signed transaction ([`state/mod.rs:396-400`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L396-L400)); fees move native balances ([`apply.rs:597-689`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L597-L689)).
- *Inherited gap.* A deposit or dispatch "forged in the injection shape still passes" ([`apply.rs:378-379`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L378-L379), [#809](https://github.com/logos-blockchain/logos-execution-zone/issues/809)); this does not affect a token only one program can mint.
- *Churn.* Loader panics become chargeable errors via `catch_unwind` ([`validated_state_diff/mod.rs:507-520`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/validated_state_diff/mod.rs#L507-L520)); the final-tier rule has an open TODO ([`chain.rs:369-391`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/chain.rs#L369-L391)); see also [#935](https://github.com/logos-blockchain/logos-execution-zone/issues/935), [#1023](https://github.com/logos-blockchain/logos-execution-zone/issues/1023), [#1040](https://github.com/logos-blockchain/logos-execution-zone/issues/1040).

**Cost [E].** About 10k non-test lines on the apply path; 4–9 engineer-months for a guest replica, provided metering is settled **[E]**. An empty block holds about 5 fee and clock calls, each proving in 4.4–9.0 s on CPU **[M]** ([`cycle_bench.md:66-81`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/docs/benchmarks/cycle_bench.md#L66-L81)), so about 2–5 min per block on an M2 Pro **[E]**, against a 10 s interval (docker config [`sequencer_config.json:5`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/configs/docker-all-in-one/sequencer_config.json#L5); testnet [U]).

### O1: the inscription is final on Bedrock

**Exists.** Since Bedrock requires `parent == channel.tip_message` ([`inscribe.rs:186-193`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/mantle/ops/channel/inscribe.rs#L186-L193)), O1 reduces to "the channel's tip message at LIB is M". Inclusion in a Bedrock block is a Blake2b Merkle path to `body_root` ([`transactions/mod.rs:28`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/mantle/transactions/mod.rs#L28); [`utils/merkle.rs:14-31`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/utils/merkle.rs#L14-L31); [`block/mod.rs:523-534`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/block/mod.rs#L523-L534)), meaningful only in a valid, final block.

**A light client would verify** header linkage (`slot, parent_block, body_root, proof_of_leadership`, [`header/mod.rs:64-72`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/header/mod.rs#L64-L72)); the Ed25519 header signature ([`block/mod.rs:513-521`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/block/mod.rs#L513-L521)); the leader proof, Groth16 over BN254 verified with arkworks ([`pol/src/lib.rs:76-130`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/zk/proofs/pol/src/lib.rs#L76-L130)), with 9 public inputs including `aged_root` and `latest_root` ([`pol/src/inputs.rs:85-142`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/zk/proofs/pol/src/inputs.rs#L85-L142)); and the k-deep rule from a trusted checkpoint.

**Blocks it.**
- Nodes take `aged_root` (epoch snapshot) and `latest_root` (live UTXO tree) from ledger state ([`cryptarchia/mod.rs:511-534`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/ledger/src/cryptarchia/mod.rs#L511-L534)). Headers commit to neither, so a verifier must replay the Mantle ledger, including a Groth16 `ZkSign` check per transaction ([`zksign/src/lib.rs:11-21`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/zk/proofs/zksign/src/lib.rs#L11-L21)).
- Total stake is inferred from block density ([`cryptarchia/mod.rs:295-303`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/ledger/src/cryptarchia/mod.rs#L295-L303)), so honest majority is assumed. Long-range forks need a weak-subjectivity checkpoint, and a contract cannot run the density comparison on chains it never sees.
- No light-client code or specification exists in either repository; the nearest item is "Checkpoint for Chain Bootstrapping", [logos-blockchain#1454](https://github.com/logos-blockchain/logos-blockchain/issues/1454) (open since 2025-07-16).

**Cost [E].** RISC Zero accelerates `substrate-bn`, `k256`, `curve25519-dalek`, `sha2` and BLS12-381, but not Blake2, Poseidon or `ark-bn254` ([precompiles](https://dev.risczero.com/api/zkvm/precompiles)). Per header: PoL Groth16 ~10–30M cycles accelerated (probably 10× more on arkworks [U]); Ed25519 0.2–1M; ledger replay ~30–100M at the template's 2 tx/block ([`deployment-template.yaml:49`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/deployment/ceremony/genesis/testnet/deployment-template.yaml#L49)). With k+1 = 121 headers per window that is 3.6–12B cycles per finality proof and 86–288B per day. At 73 µs per padded cycle on an M2 Pro CPU **[M]** ([`cycle_bench.md:62-86`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/docs/benchmarks/cycle_bench.md#L62-L86)), keeping up takes 70–240 CPU-days per day **[E]**.

**Bottom line.** O3 is feasible now. O1 and O2 are not provable on v0.4: each needs a multi-month component (a zk Bedrock full node; an exact metering replica) plus continuous proving of both chains **[E]**.

## 5. How LEZ's own bridges handle the same question

**Native `bridge`.** `Deposit{l1_deposit_op_id, recipient_id, amount}` is top-level only, replay-guarded by a receipt PDA, pays from custody, public recipients only ([`bridge/src/main.rs:12-56`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/bridge/src/main.rs#L12-L56)). The sequencer builds it from an observed Bedrock deposit and "pins" it with a channel transfer so it "is valid only on a branch holding all of them" ([`bedrock/src/actor.rs:390-417`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/actors/bedrock/src/actor.rs#L390-L417)); the pin needs `transfer_threshold` = `max(1, min(⌈2n/3⌉, n−1))` committee signatures ([`committee_discovery.rs:25-35`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/core/src/committee_discovery.rs#L25-L35)). Apply does not check deposits against L1 ([#809](https://github.com/logos-blockchain/logos-execution-zone/issues/809); [#1032](https://github.com/logos-blockchain/logos-execution-zone/issues/1032), "Followers accept forged-shape bridge Deposits with no L1 check", open, high). `Withdraw` panics: "Withdraws are disabled in the current version of LEZ" ([`bridge/src/main.rs:24`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/bridge/src/main.rs#L24)).

**Withdrawals.** Bedrock-side channel withdrawals need `transfer_threshold` committee signatures ([`BRIDGING.md:13`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/zone-sdk/BRIDGING.md#L13)). The roadmap says "withdrawals from the channel are authorized by a quorum of the zone's sequencers"; the fix, "Sequencer Collusion Resistance" (v0.5), is "TBD" (planned; `sequencer_collusion_resistance.md` in [logos-co/roadmap](https://github.com/logos-co/roadmap)).

**Cross-zone messaging.** On zone B, `bridge_lock::Lock` escrows and emits to an outbox ([`bridge_lock/src/main.rs:16-100`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/bridge_lock/src/main.rs#L16-L100)). Zone A's watcher reads B's finalized blocks ([`cross_zone_watcher.rs:197-203`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/core/src/cross_zone_watcher.rs#L197-L203)), recomputes hashes ([`acceptance.rs:345-355`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/cross_zone/src/acceptance.rs#L345-L355)), checks the link to the stored peer tip, and decodes root calls ([`cross_zone/src/lib.rs:65-117`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/cross_zone/src/lib.rs#L65-L117)). The inbox refuses replays and equivocation per `(zone, block)` ([`cross_zone_inbox/src/main.rs:39-95`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_inbox/src/main.rs#L39-L95)); `wrapped_token` accepts only the inbox and listed sources, with a lifetime cap ([`wrapped_token/src/main.rs:235-272`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/wrapped_token/src/main.rs#L235-L272)).

Not verified: B's execution, B's revert list, any proof. The message is "valid only because the peer runs identical LEZ code" ([`cross_zone/src/lib.rs:6-9`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/cross_zone/src/lib.rs#L6-L9)); the inbox "authenticates transport and nothing else" ([`cross_zone_inbox/src/main.rs:30-38`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_inbox/src/main.rs#L30-L38)); block authorship "is Bedrock's check" ([`acceptance.rs:91-95`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/cross_zone/src/acceptance.rs#L91-L95)); LIB comes from the local node over HTTP ([`zone_indexer.rs:60`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/zone_indexer.rs#L60)). It is one-way: "Nothing releases an escrow" ([`bridge_lock/src/main.rs:102`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/bridge_lock/src/main.rs#L102)). An Ethereum verifier could copy the hash-link and decoding (O3), not the finality.

**Slashing.** `Slash` "reason for the offence is not checked" ([`sequencer_stake/core/src/lib.rs:103-112`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/sequencer_stake/core/src/lib.rs#L103-L112)); it carries no proof and needs 2/3 of approvals.

## 6. Privacy-preserving transactions

**Public contents** ([`message.rs:111-148`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/privacy_preserving_transaction/message.rs#L111-L148)): public actors and signers, every private↔public boundary message, sealed async messages, recovery bindings, `private_actions{nullifier, root, commitment, encrypted_post_state}`, validity windows, program image claims, fee fields, and one succinct receipt ([`circuit/mod.rs:655-660`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/privacy_preserving_transaction/circuit/mod.rs#L655-L660)) of about 223 KB **[M]** ([`market.rs:50-51`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/market.rs#L50-L51)).
- Any historical commitment root is accepted ([`state/mod.rs:606-626`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/state/mod.rs#L606-L626)). A PP receipt proves execution under some root; it does not prove inclusion, finality or unspent nullifiers.
- `Undisclosed{root}` claims can hide which immutable program ran ([`circuit_io.rs:30-100`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/circuit_io.rs#L30-L100)); the default catalog is `Disclosed` ([`circuit/mod.rs:97-113`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/privacy_preserving_transaction/circuit/mod.rs#L97-L113)).

**Private → public.** Every private call into a public actor is a plaintext `PrivateToPublic` step and every reply a `PublicToPrivate` step ([`execution_state.rs:770-812`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/execution_state.rs#L770-L812)): target, bytes and program are public. The sender appears as `Actor(alias, program_account_id)`; the alias may be fresh per message ([`account_manager.rs:729-748`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/wallet/src/account_manager.rs#L729-L748)), but the program id is never blinded. `from` is runtime-set ([`cross_zone_outbox/src/main.rs:7-9`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_outbox/src/main.rs#L7-L9)). A public execution can credit a private address only if its recovery binding is already on chain ([`validated_state_diff/mod.rs:522-532`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/validated_state_diff/mod.rs#L522-L532)). Events from private execution are dropped ([`execution_state.rs:753`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/execution_state.rs#L753)).

**Fees.**
- Each PP transaction carries exactly one native `Credit(reserve)` to the fee inbox ([`classify.rs:62-90`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/classify.rs#L62-L90)), from a witnessed regular private account holding its authorization key ([`execution_state.rs:1066-1080`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/execution_state.rs#L1066-L1080)). Public accounts, private PDAs and third parties cannot pay.
- Fee = `(409,764 + public cycles)·base_exec + 224,063·base_stor` ([`assess.rs:93-103`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/assess.rs#L93-L103)). The payer appears as a fresh per-transaction alias with a refund binding ([`apply.rs:510-545`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/chain_state/src/apply.rs#L510-L545)); the reserve is plaintext and the wallet's rule can reveal a small balance ([`wallet/src/lib.rs:1708`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/wallet/src/lib.rs#L1708)).
- Anyone can submit a PP transaction with no public signer ([`transaction.rs:43-58`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/privacy_preserving_transaction/transaction.rs#L43-L58)); there is no paymaster. [PR #985](https://github.com/logos-blockchain/logos-execution-zone/pull/985) (merged 2026-10-29, HEAD of the tag) lets a proof sweep received native credits into the payer; a sponsored payer was "not pursued" ([#941](https://github.com/logos-blockchain/logos-execution-zone/issues/941); earlier [#706](https://github.com/logos-blockchain/logos-execution-zone/issues/706)).

**Limits.** Gas is RISC Zero user cycles ([`assess.rs:84-91`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/assess.rs#L84-L91)): ≤10M per transaction and per block, ≤1M storage per block ([`market.rs:25-27`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/market.rs#L25-L27)). Hence at most 4 PP transactions per block, each with at most 8 private actions ([`market.rs:44-59`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/market.rs#L44-L59)); several of these constants are "FIXME: Provisional" ([`market.rs:39-56`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/fee/core/src/market.rs#L39-L56)). Testnet config: 10 s blocks, 20 user transactions, 1 MiB ([`config.rs:97-103`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/sequencer/core/src/config.rs#L97-L103)), so about 0.4 PP tx/s (derived). A PP transfer proves in 18.0 s unpadded, 25–26 s padded, and verifies in about 11.5 ms **[M]** ([`cycle_bench.md:94-98`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/docs/benchmarks/cycle_bench.md#L94-L98)); that document likely predates the code, and its verify time disagrees with the `PRIVATE_VERIFY_GAS` comment (12.2 ms).

## 7. Time, events, identity, immutability

**Time.** The last transaction of each block ticks clock accounts every 1, 10 and 50 blocks, so during block N `CLOCK_01` holds N−1 ([`clock/core/src/lib.rs:6-46`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/clock/core/src/lib.rs#L6-L46)). Programs cannot read it; they can `AssertTimestamp{at_least, at_most}` ([`clock/src/main.rs:67-74`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/clock/src/main.rs#L67-L74)) or return validity windows ([`core/src/program/mod.rs:476-500`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L476-L500)). Timestamps are producer-chosen. So on rc1 and rc2; on v0.4.0-rc3 (LEZ #988) one clock account replaces the three, `AssertTimestamp` is gone, and an actor can read the clock: `ReadTimestamp{granularity}` answers the previous block's timestamp rounded down, and a private transaction that reads it is valid only while that value holds ([`lez/results/v0.4.0-rc3/README.md`](../../lez/results/v0.4.0-rc3/README.md): Ferrata's weak-subjectivity bound stays a validity window).

**Events.** `Response::event(ProgramEvent{selector, data})`, selector = first 8 bytes of `sha256("<program>::<Event>")` ([`core/src/program/mod.rs:701-720`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L701-L720)), stamped with the emitter ([`validated_state_diff/mod.rs:560-566`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/validated_state_diff/mod.rs#L560-L566)), queried off-chain via `getEvents` / `subscribeToEvents` ([`indexer/service/rpc/src/lib.rs:47-48`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/indexer/service/rpc/src/lib.rs#L47-L48)). Events are not committed by the block hash. They come from LEZ's own work merged 2026-08-27; the sources differ on scope ([PR #705](https://github.com/logos-blockchain/logos-execution-zone/pull/705) alone, or "PRs #705–#802"). The LP-0012 prize solution ([lambda-prize#14](https://github.com/logos-co/lambda-prize/pull/14), `emit_event`, `getTransactionReceipt`) was never upstreamed.

**Identity.**
- Zone id = the 32-byte Bedrock channel id ([`cross_zone_inbox/core/src/lib.rs:20-21`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_inbox/core/src/lib.rs#L20-L21)); testnet config uses `0101…01`, the same as local (`lez/sequencer/service/networks/*.json`).
- No chain id; transaction hashes use fixed prefixes ([`public_transaction/message.rs:16`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/public_transaction/message.rs#L16)). Builtin program addresses are equal on every zone ([`core/src/program/mod.rs:48-63`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L48-L63)). Bedrock's `ForkDigest` ([`era.rs:70-95`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/core/src/era.rs#L70-L95)) is unused by LEZ.
- Public signatures are BIP-340 Schnorr on secp256k1 ([`signature/mod.rs:46-80`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/signature/mod.rs#L46-L80)).
- `ProgramId` is the RISC Zero image id ([`core/src/program/mod.rs:34`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L34)), but dispatch, PDAs and ownership use a deployer-chosen header account; "the same bytecode may be deployed more than once at different addresses" ([`:510-524`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L510-L524)). A bridge must bind channel id, header id and image id itself.

**Immutability.** `UpdateHeader` is refused if the header is `immutable` ([`program_loader/core/src/lib.rs:92-95`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/program_loader/core/src/lib.rs#L92-L95)). The wallet CLI help says `--immutable` is "not protocol-enforced" ([`cli/programs/program_loader.rs:51`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/wallet/src/cli/programs/program_loader.rs#L51)); the loader code contradicts it. Async messages "run on whatever program is deployed at its destination when it is received" ([`core/src/program/mod.rs:324-327`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L324-L327)).

**Composition.** Programs run with no assumptions ([`lee/state_machine/src/program/mod.rs:104-114`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/program/mod.rs#L104-L114)) under the `risc0-zkos-v1compat` kernel ([`:205`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/src/program/mod.rs#L205)), so `env::verify` inside a LEZ program should fail (UNCONFIRMED). `from = None` marks every top-level call and is not proof of the sequencer ([`core/src/program/mod.rs:371-394`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L371-L394)).

## 8. Tokens, authority libraries, SPEL, modules, wallet SDK

**Token program: none released for v0.4.** lez-programs `main` pins LEZ v0.2.5-rc2 (`Cargo.toml:43-44`) and is deployed only on "Testnet legacy (v0.2.4)" (`DEPLOYMENTS.md:5-30`). Branch `refactor/lez-v0.4.x` @ `2801ea1` (2026-11-06, no PR) is a fungible-only port without ATA, AMM or mint authority, pinning LEZ rev `616256b9`; the tag is 149 commits ahead of that rev and 14 behind it. On `main` (`programs/token/core/src/lib.rs:24-123`) there is no `decimals`, symbol or cap, and the only authority is a mint authority (LP-0013, [lez-programs#213](https://github.com/logos-blockchain/lez-programs/pull/213), merged 2026-07-02); a program PDA can hold it. v0.4 replaces `ChainedCall` with sync and async messages ([`core/src/program/mod.rs:300-341`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/program/mod.rs#L300-L341)), and a private account holds one actor state per program ([`account.rs:126-177`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/state_machine/core/src/account.rs#L126-L177)).

**`wrapped_token`**: "Only the cross-zone inbox may mint" ([`wrapped_token/core/src/lib.rs:1-4`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/wrapped_token/core/src/lib.rs#L1-L4)); no Transfer or Burn ([`:32-86`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/wrapped_token/core/src/lib.rs#L32-L86)); renounce-only authority.

**Authority libraries** (from RFP-001/RFP-002, [logos-co/rfp#46](https://github.com/logos-co/rfp/issues/46), [#47](https://github.com/logos-co/rfp/issues/47); the sources give package names and commits, not URLs).
- The delivered SPEL line is v0.2.4-era: `spel-admin-authority` @ `027197f` pins spel v0.7.0 and LEZ v0.2.4. `spel-freeze-authority` @ `959c0cf` has a program-wide flag and a per-account flag checked on the caller; there is no per-token freeze.
- v0.4 ports `lez-authority` @ `0f956f9` and `lez-admin-authority` @ `bb6cc4f` are alpha, without SPEL, pinned to LEZ dev rev `7e3f7f76` (an ancestor of the tag, lacking PR #985). Admin hand-over is nominate→accept; "Public admins only". No v0.4 freeze library is released.
- Disagreement: one source describes `lez-authority` as this v0.4 port; another lists `lez-authority`, `Authority` and `Ownable` as names from the unmerged lez-programs PR #125. Unresolved.

**SPEL**'s main branch pins LEZ v0.2.5-rc2 (`spel-framework-core/Cargo.toml:17,25`); its stable release line, as the authority libraries use it (spel v0.7.0 with LEZ v0.2.4, above), targets v0.2.4. Both emit APIs removed in v0.4. A v0.3 port exists only on a fork branch ([spel#291](https://github.com/logos-co/spel/issues/291)); no v0.4 work was found (UNCONFIRMED by absence).

**Ethereum access**, three modules at 0.2.0:
- [`eth_rpc_module`](https://github.com/logos-co/logos-evm-eth-rpc-module/tree/6965f32): no typed `eth_getLogs` or `eth_getProof` (use `raw_rpc`); verified mode routes all calls through the proxy and is off by default.
- [`verified_proxy_module`](https://github.com/logos-co/logos-verified-proxy-module/tree/fa98479), wrapping [nimbus-eth1 v0.4.4](https://github.com/status-im/nimbus-eth1/tree/v0.4.4): checks blocks against light-client headers and receipts against `receiptsRoot`; `eth_getLogs` does not detect omitted logs; **no `eth_getProof`**.
- [`beacon_api_module`](https://github.com/logos-co/logos-evm-beacon-api-module/tree/aca138e): returns light-client data unverified. None of the 0.2.0 versions is in the official catalog of 2026-11-09. Verified light-client APIs are promised on the forum (planned).

**LEZ access.** [`lez_core`](https://github.com/logos-blockchain/logos-execution-zone-module/tree/fdd6a75) 0.5.1 pins LEZ **v0.3.1**; no dry-run or event access. Open PRs [#72](https://github.com/logos-blockchain/logos-execution-zone-module/pull/72) and [#74](https://github.com/logos-blockchain/logos-execution-zone-module/pull/74) move it to v0.4.0-rc1.

**Wallet SDK.** Not built: LP-0021 is open ([lambda-prize@a6f2234](https://github.com/logos-co/lambda-prize/tree/a6f2234), `prizes/LP-0021.md`). LEZ seed derivation is not BIP-32/44 ([`keys_public.rs:22-23`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lee/key_protocol/src/key_management/key_tree/keys_public.rs#L22-L23)); `keystore_module` uses BIP-44. No code links the two.

## 9. RISC Zero on Ethereum

- **Verifier** ([risc0-ethereum v3.0.1](https://github.com/risc0/risc0-ethereum/tree/v3.0.1)): `verify(seal, imageId, journalDigest)` checks a 4-byte selector and a Groth16 proof with 5 public inputs (`contracts/src/groth16/RiscZeroGroth16Verifier.sol:145-183`). Base verifiers are stateless and immutable. `RiscZeroVerifierEmergencyStop` can be stopped by its guardian; `RiscZeroVerifierRouter`'s admin adds and removes verifiers.
- **Version.** (21 November 2026: verifier 3.0.0 accepts forged claims and RISC Zero has emergency-stopped it, [GHSA-mm6c-35cm-g4x2](https://github.com/risc0/risc0-ethereum/security/advisories/GHSA-mm6c-35cm-g4x2); the fixed verifier is 3.1.0, selector `0xe71e6620`; [security note](../security/risc0-groth16-advisory-2026-11-21/README.md).) Groth16 verifier 3.0.0, selector `0x73c457ba`, at `0x2a098988600d87650Fb061FfAff08B97149Fa84D` on mainnet, Sepolia, Hoodi and Arbitrum (`contracts/deployment.toml` on [`main`](https://github.com/risc0/risc0-ethereum)). Its control root and BN254 control id match [risc0 v3.0.5](https://github.com/risc0/risc0/tree/v3.0.5) (`risc0/circuit/recursion/src/control_id.rs:53-59`). That a 3.0.5 receipt carries this selector is [U].
- **What to pin.** The base verifier, or a deployer-owned emergency-stop proxy (stop only, no swap). The router lets RISC Zero's admin add verifiers (timelock 259,200 s on mainnet, **1 s** on Sepolia and Hoodi); RISC Zero's own emergency-stop proxy lets its guardian halt releases.
- **Gas [E]:** about 0.22–0.26M per verification (211,750 gas of EIP-1108 precompiles); unmeasured. `RiscZeroSetVerifier` amortizes to about 5–15k per later claim **[E]**.
- **Platform.** "The Groth16 prover currently only works on x86 architecture… Apple Silicon is currently unsupported (even via Docker)" ([local proving](https://dev.risczero.com/api/generating-proofs/local-proving)). LEZ pins `risc0-zkvm 3.0.5`, Rust 1.98.1 ([`Cargo.toml:149-152`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/Cargo.toml#L149-L152)); reproducible builds use `r0.1.91.1` ([`Justfile:16-40`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/Justfile#L16-L40)). LEZ's `sha2` 0.10.9 is newer than RISC Zero's patch list (0.10.8).

## 10. What would make a trustless outbound leg possible

**Without protocol changes,** the most the code permits is: a RISC Zero guest proves O3 (hash-chain continuity from the last accepted tip, extraction of non-reverted burns aimed at a pinned immutable program), and O1/O2 come from a t-of-n signature by the channel's accredited sequencers over the final tip. Safety then holds unless t of n sequencers sign a tip outside LEZ's canonical final tier: the same committee trust LEZ's withdrawals use ([`BRIDGING.md:13`](https://github.com/logos-blockchain/logos-blockchain/blob/ee5e344/zone-sdk/BRIDGING.md#L13)). It does not remove trust in validators, and v0.4 cannot slash a false attestation, since `Slash` carries no proof ([`sequencer_stake/core/src/lib.rs:312-321`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/sequencer_stake/core/src/lib.rs#L312-L321)).

**Protocol changes that would remove that trust:**
1. **Provable metering**: fees and limits that do not depend on unattested r0vm cycle counts, or a specified cycle accounting a proof may emulate.
2. **A state commitment in the block hash** (state root, nullifier commitment or receipts root). [#1023](https://github.com/logos-blockchain/logos-execution-zone/issues/1023) proposes receipts replacing `reverted`, without a root.
3. **A Bedrock light client**: headers committing to ledger state, and a specification beyond [#1454](https://github.com/logos-blockchain/logos-blockchain/issues/1454).
4. **A defined `l1_inclusion_witness`** and zone validity proofs. The roadmap's "Native Zone" ("ZK proven zones where the state transition function (STF) is enforced by the base-layer") is post-mainnet, spec and implementation unchecked (planned; `native_zone.md` in [logos-co/roadmap](https://github.com/logos-co/roadmap)).
5. **Smaller fixes**: drop `bedrock_status` from inscriptions; define or remove `Safe`; domain-separate transaction hashes; proof-carrying slashing.

**Open questions for Logos.**
1. Is a LEZ state or receipts root planned, and would #1023 put receipts under a root in the block hash?
2. What will `l1_inclusion_witness` contain? Is a zone validity or settlement proof planned?
3. Is there a Bedrock light-client specification beyond #1454? Will headers commit to ledger state?
4. Is provable metering planned, or would emulating r0vm's cycle accounting be accepted?
5. Is a t-of-n attestation by accredited sequencers acceptable as "the security of the LEZ network" on testnet 0.4, and with what n and t?
6. What are the live testnet-0.4 values of k, f, slot length, block interval and committee size?
7. Will `bedrock_status` leave inscriptions, and what is `Safe` for?
8. When will a token program, a freeze library and SPEL support v0.4, and when do `lez_core` #72/#74 land?
9. Which module will carry verified light-client APIs, and will `eth_getProof` be available through the verified path?

## 11. Observed since: real blocks, and v0.4.0-rc2

Added 11 November 2026. Unlike §§1–10, these come from running the code, not from reading it.

**On real blocks.** The lab's chain (`lez/lab/`: LEZ v0.4.0-rc1's sequencer with one Logos Blockchain
node at `d480efc6`, one validator, leader proofs in dev mode; one sequencer, not a network) was read back
from its record and from a copy of the node's state, 202 LEZ blocks and their 202 inscriptions
([`checkpoint/RESULTS.md`](../../checkpoint/RESULTS.md), "Real LEZ blocks"; outputs in
`checkpoint/realblocks/out/`, record in `lez/lab/results/record/`):

- **Blocks are inscribed `Pending` and served `Finalized` [M].** All 202 blocks carry
  `bedrock_status = Pending` (0) in the bytes inscribed on Bedrock, and the sequencer's RPC serves them
  with `Finalized` (2). The block hash leaves the byte out (finding 3), so hashes agree; but an
  inscription signs the inscribed bytes, so a prover that checks the inscription's signature must take
  the block's bytes from the inscription, not from the RPC.
- **The channel's posting timeframe is 0 on Bedrock, against LEZ's configured 300 [M].** The node
  reports channel `0x01…01` with `posting_timeframe` 0, `posting_timeout` 0 and `config_tip_hash` 0:
  `sequencer_service setup --create-channel` created it without a configuration op, although the
  sequencer's configuration says 300. Under SPEC-v3 D3 (a rotation's timeframe must equal the bound one
  and must not be 0) no key rotation of such a channel could be accepted, and a rule (A) vault needs a
  non-zero turn: a bridge's channel must be created with a configuration op.
- **Every inscription is `[ChannelInscribe, Transfer]` of the sequencer's own block [M]**, as read from
  the code (§4, O1); observed on this one-sequencer devnet only.

**v0.4.0-rc2** (`e3edf474`, tagged 9 November 2026, 59 commits after rc1;
[`lez-rc2-changes.md`](lez-rc2-changes.md), measured in [`lez/RESULTS.md`](../../lez/RESULTS.md) §10,
`lez/results/v0.4.0-rc2/`, `lez/live/results/v0.4.0-rc2/`):

- Program loader (#943): loader state is a tagged `LoaderEntry` (`ProgramHeader::from_bytes` became
  `from_loader_actor_state`); `WriteSegment` needs an authorised target; the loader is charged one cycle
  per byte of loader state it reads, so deployment, free of execution gas on rc1, now pays it [M]: 373,910
  for LEZ's `scripted` (4 transactions), 1,022,658 for the program (7 transactions); genesis checks a
  builtin's image id.
- The privacy circuit refuses two program-image witnesses for one account, and its image changed: no rc1
  receipt verifies on rc2.
- Wallet (#1035 and others): every public send is simulated; the declared gas limit becomes the
  measurement plus 25 % unless pinned; a send whose simulation reverts is refused unless
  `set_allow_revert(true)`; `DryRun` carries a report; `private_fee_headroom_blocks` was renamed.
- Bedrock test chain (#1063): 4 s slots (was 1 s) and depth 3 (was 5), epochs of 240 s; blocks were final
  14–25 s after publication on the rc2 sequencer, 5–6 s on rc1 [M].
- Unchanged: `lee_core`'s program-facing API, `chain_state`'s block application, the RPC, risc0 3.0.5,
  the Bedrock pin `d480efc6`. Ferrata's guests built against rc2 unchanged, and every harness table row
  (438) equals rc1's [M]; no real proof has been made on rc2.

**`lez_core` #72 and #74** were merged on 13 November (`cc73ebf`, LEZ v0.4.0-rc1); [EVIDENCE](../EVIDENCE.md) rows 113–115.

## 12. LEZ v0.4.1: signatures bound to a zone, and three hardenings

Added 1 December 2026, from reading the tag (`3478211`, released 30 November 2026, 53 commits after v0.4.0; the
diff v0.4.0 → v0.4.1 and the PR numbers below). What a bridge depends on of §§3–7, restated for the tag:

- **Signed messages carry a zone** ([#1168](https://github.com/logos-blockchain/logos-execution-zone/pull/1168)), which
  supersedes finding 10's "signed messages carry no chain id" for the keyed form: each signer signs
  SHA-256(KEYED_PREFIX ‖ zone ‖ message hash ‖ next keys), the keyed domain moving from `/LEE/v0.3/KeyedMessage/…` to
  `/LEE/v0.4/…` ([`transaction_message.rs:100`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/src/transaction_message.rs#L100),
  [`hash_with_keys:155`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/src/transaction_message.rs#L155);
  [`public_transaction/message.rs:17`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/src/public_transaction/message.rs#L17),
  [`privacy_preserving_transaction/message.rs:9`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/src/privacy_preserving_transaction/message.rs#L9)).
  A state carries its zone
  ([`state/mod.rs:210`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/src/state/mod.rs#L210),
  `with_zone`), the channel id until genesis applies and
  SHA-256("/LEZ/v0.4/GenesisZone" ‖ channel id ‖ genesis block hash) after it
  ([`apply.rs:312`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/chain_state/src/apply.rs#L312),
  [`genesis_zone:322`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/chain_state/src/apply.rs#L322)):
  a re-genesis on the channel gets a new zone, so signatures of the old chain do not replay. A genesis therefore needs
  a `salt` (32 bytes, required, `deny_unknown_fields`;
  [`config.rs:134`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/sequencer/core/src/config.rs#L134)),
  and its deposit op ids are SHA-256("/LEZ/v0.4/GenesisDeposit" ‖ salt ‖ index)
  ([`genesis/src/lib.rs:495`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/sequencer/genesis/src/lib.rs#L495)).
  Committee approvals — a system program's replacement, a slash — bind the channel id and that salt next to the
  proposal ([`system_upgrader/core/src/lib.rs:279`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/programs/system_upgrader/core/src/lib.rs#L279),
  [`sequencer_stake/core/src/lib.rs:412`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/programs/sequencer_stake/core/src/lib.rs#L412)).
  The zone is served by RPC `getZoneId`
  ([`rpc/src/lib.rs:158`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/sequencer/service/rpc/src/lib.rs#L158)),
  which the wallet reads when it signs or takes from its configuration
  ([`wallet/src/lib.rs:1276`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/wallet/src/lib.rs#L1276)).
- **The note keystream is keyed by the post-state's commitment, not the nullifier** ([#1165](https://github.com/logos-blockchain/logos-execution-zone/pull/1165);
  [`encryption/mod.rs:104`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/core/src/encryption/mod.rs#L104),
  [`decrypt:160`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/core/src/encryption/mod.rs#L160),
  the fee fallback alike), so two spends of one note into different states never share a keystream even with a
  repeated random seed (the test `spends_of_one_note_into_different_states_do_not_share_a_keystream`,
  [`encryption/mod.rs:438`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/state_machine/core/src/encryption/mod.rs#L438);
  `EphemeralSecretKey::new`'s doc says a repeated `random_seed` gives two spends of one note the same `esk`). §6's
  public contents are otherwise unchanged.
- **A small-order Ed25519 key is refused as a staked sequencer key** (the same PR;
  [`sequencer_stake/core/src/lib.rs:41`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lez/programs/sequencer_stake/core/src/lib.rs#L41),
  `is_weak`), so the accreditation of §3 cannot hold a key whose signatures anyone can forge.
- **A deployed program's ELF may carry at most 8 `PT_LOAD` segments and 4 MiB of summed `p_memsz`**, enforced when its
  image id is computed at deploy ([`program_loader/src/lib.rs:27`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/program_loader/src/lib.rs#L27),
  [`:30`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/program_loader/src/lib.rs#L30),
  [`loadable_memory:147`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/program_loader/src/lib.rs#L147),
  the checks [`:381`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.1/lee/program_loader/src/lib.rs#L381)):
  a bound on what a deployed program can be that §7's immutability did not have.
- Otherwise unchanged for a bridge: the block and transaction encodings (nothing in the diff touches `lez/common`'s
  block), `finality_depth` as the channel parameter (LEZ #1026's rule), risc0-zkvm 3.1.0 as v0.4.0's, the Bedrock
  configuration byte-identical to v0.4.0's on Logos Blockchain 0.4.0 (was 0.4.0-rc.2) and zone-sdk v0.2.1 ([#1160](https://github.com/logos-blockchain/logos-execution-zone/pull/1160),
  [#1174](https://github.com/logos-blockchain/logos-execution-zone/pull/1174)). Informational: the core FFI's
  sequencer start takes a home and JSON options ([#1161](https://github.com/logos-blockchain/logos-execution-zone/pull/1161)),
  and a follower may join a channel from its unfinalized genesis, a staked key the channel refuses being left out of
  the committee ([#1171](https://github.com/logos-blockchain/logos-execution-zone/pull/1171)).

## Unconfirmed

- Live testnet-0.4 parameters, endpoints and ids. No LEZ testnet 0.4 exists yet: rc1 is not Latest, roadmap v0.4 milestones are unchecked, and [spel#291](https://github.com/logos-co/spel/issues/291) says "Testnet 0.3 has been live since 1 Oct".
- Cross-zone replay of signed public transactions.
- No nested receipt verification inside LEZ programs.
- A malicious producer misdirecting a native `Deposit`.
- The comment that the inscription signature "does not cover" `header.hash` ([`cross_zone_inbox/core/src/lib.rs:114`](https://github.com/logos-blockchain/logos-execution-zone/blob/v0.4.0-rc1/lez/programs/cross_zone_inbox/core/src/lib.rs#L114)).
- Absence of timestamp bounds or monotonicity checks.
- In-guest PoL Groth16 and BLS12-381 cost; accelerators under v1compat; RISC Zero 3.0 GPU speed.
- All Ethereum gas figures, and the selector of a 3.0.5 receipt.
- Whether the v0.4.x token branch builds against the tag.
- That Logos Blockchain `ee5e344` matches `d480efc6`, the rev LEZ pins.
