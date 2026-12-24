# ADR 0080: The relayer proves the vault's checkpoints itself; the attestor module's second loop collects what they prove

- **Date:** 23 December 2026
- **Status:** accepted; built; both modules made the public testnet's first two rule (A) checkpoints again from its own data, accepted by the vault's code on private copies of Sepolia
- **Requirements:** RFP-022 U.1, U.3, R.6

## Context

A checkpoint tells the vault which burns LEZ has finalised. Until now two things made it, both command-line programs: a
prover (`checkpoint/host`, `gpu-prover/`, or the operator's own script around `r0vm`) and, on a rule (A) vault, the tool
that collects what is proven (`ferrata_rule_a` in `checkpoint/attestor`: the channel's inscriptions, the zone's blocks,
the program's input). The relayer only sent the finished proof. RFP-022 U.1 asks for all off-chain software as Logos
Core modules, and an operator had to run these by hand, twice for each rule (A) checkpoint, with the vault's wait
between them.

Rule (A) needs two proofs: the candidate's, and after the wait one over blocks that hold the `Echo` of a beacon the
vault recorded in between. Both start from the same blocks, so the collector must keep what it read.

## Options considered

1. Leave the prover and the collector as programs beside the modules.
   *Ruled out:* RFP-022 U.1 (all off-chain software as Logos modules).
2. A seventh module that collects, proves and hands the finished proof to the relayer.
   *Reconstructed for contrast*: a third daemon for an operator to configure and watch. The relayer already asks the
   vault whether it takes a checkpoint, wraps receipts and keeps what is in flight across a restart; the new module
   would need all three again.
3. Prove inside the module's own process, with RISC Zero's prover as a library.
   *Ruled out:* RFP-022 R.6 (off-chain components survive a failure without duplicating work): a proof that runs out of
   memory would take Logos Core's module host with it, and a module that is unloaded could not leave a proof that its
   next start finds.
4. The collector inside the relayer module too.
   *Reconstructed for contrast*: the relayer would then read a Logos Blockchain node and decode LEZ's blocks, which
   the attestor's library already does; and a relayer without a node of its own could not run at all.
5. The relayer proves, with `r0vm` as its child process; `ferrata_attestor_module` collects, as a second loop beside
   the attestor's; the two meet in the relayer's state directory.

## Decision

Option 5:

1. **The relayer asks in files** of its state directory (JSON): `needs-checkpoint` when the zone holds burns the vault
   has not counted; `needs-finalization` when a candidate's wait is over, with the beacon's index and nonce. Each is
   removed when it no longer holds.
2. **The collector answers with a job.** `collector_start` runs a loop that looks for those files, reads what is new on
   the channel (from the operator's Logos Blockchain node) and in the zone (LEZ's JSON-RPC), checks each block against
   the hash its inscription names, builds the checkpoint program's input, runs the rule on it natively and writes a
   `checkpoint-input` job into the relayer's inbox. One request gets one job. It holds no key and sends nothing.
3. **The relayer proves it.** Before the proof and in every round of it, the relayer asks the vault whether it would take
   that checkpoint; if not, the job is refused and the proof stopped. `r0vm` runs as a child process at a low priority
   (`--prove-threads`, `--prove-nice`), one proof at a time, while the relayer's rounds go on. The receipt must be of
   the vault's own program and carry the job's journal. It is kept until its transaction is booked, so a relayer that
   was killed proves nothing twice.
4. **Rule (A)'s steps in between are the relayer's:** it records a beacon if the vault has none from after the wait,
   and sends the beacon's `Echo` on LEZ from its own account unless the zone holds it.
5. **The start is refused** when the checkpoint program's image id is not the vault's `checkpointImageId`.

## Rationale and trade-offs

- An operator runs one relayer and one collector, in one Logos Core or in two on one machine. Everything they pass to
  each other is a file that a person can read, or write by hand.
- The proof needs `r0vm` and the Groth16 prover on the operator's machine: programs of RISC Zero's, not modules. We
  know of no Logos Core module that proves a RISC Zero program for another module.
- The relayer module reaches a zone through `lez_core`'s own node (`--lez-core`). On LEZ's public testnet `lez_core`
  cannot run one, because the zone's sequencer configuration is not published: there the program with a LEZ wallet
  (`ferrata-relayer --sequencer`) is the one to use. The collector needs only LEZ's JSON-RPC and a Logos Blockchain
  node, so it runs there as it is.
- On a rule (B) vault the job is made from `collect`'s output by the operator: no loop asks the attestors yet.
- The collector believes its own Logos Blockchain node about what is final, as a watcher does. It does not believe the
  LEZ RPC: a block that is not the one its inscription names is refused.

## Sources

- `cli/src/prover.rs` (`Program::load`, `MAX_FAILURES`), `cli/src/relayerd.rs` (`finalization-needed`,
  `checkpoint-proving`), `cli/src/relayer.rs` (`CheckpointInput`)
- `checkpoint/attestor/src/rule_a.rs` (the collector's reads and checks),
  `modules/ferrata_attestor_module/rust-lib/calls/src/collector.rs` (`collector_start`)
- `checkpoint/attestor/tests/rule_a_collector.rs`, `modules/ferrata_attestor_module/rust-lib/calls/tests/collector.rs`
- `docs/guides/operator-guide.md` §5.5
- `e2e/runs/logoscore-rulea-1/README.md` (the run: EVIDENCE row 365)
- `e2e/runs/testnet041-return-1/README.md` (the same two checkpoints by hand, on the public testnet)
