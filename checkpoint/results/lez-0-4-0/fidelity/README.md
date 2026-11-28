# checkpoint-core's v0.4.0 parser against LEZ v0.4.0's own decoder (build box, 28 November 2026)

`checkpoint/fidelity-lez-0-4-0` (its own workspace; its lockfile is LEZ v0.4.0's, pruned by cargo: every outside
package at LEZ's version, the new entries being this crate, checkpoint-core and attestor-core; Rust 1.98.1, LEZ
v0.4.0's) runs `fuzz/programs`' `lez_block` property as a test, widened to the parser's visible calls, for the parser
the v0.4.0 checkpoint guests run (`checkpoint_core::lez_0_4_0`) against the decoder LEZ v0.4.0's sequencer reads
inscriptions with (`borsh::from_slice::<common::block::Block>`, `lez/common` at a255b42c by path). The parser accepts
exactly what LEZ decodes, less blocks whose receipts do not number their user transactions; when both accept: the same
header, transaction count, receipts and status, each transaction's span LEZ's encoding of it, of the same kind,
`hash_parsed_block` LEZ's `HashableBlockData::compute_hash`, and the same visible calls, the rules' input (transaction
index, origin, sender, target and message bytes, in order), derived independently from LEZ's decoded block
(`lez_calls`: a public root; a private transaction's boundary deliveries, clear publications, public root and fee
fallback deliveries).

[`test.log`](test.log), `cargo test --release --locked` (4 of 4; [`steps.txt`](steps.txt), the last run):

- the 276 real v0.4.0 blocks (the four-key zone's 107, checkpoint-core's `tests/data/zone-v040-four-keys-1/`, and the
  169 a v0.4.0 sequencer served in a sequencer-attest run, kept in the crate's `tests/data/sequencer-attest-v040-1/`:
  `e2e/runs/ci-sequencer-attest-v040/records/blocks.borsh` of 6a539b7f, since replaced there by a later run; they
  re-encode to that file byte for byte) read the same by both. One privacy-preserving transaction among them: the
  run's private attestation as it was sent (`attest-transaction.borsh` beside it), whose in-proof fee carries no
  fallback (its public part is its fee's delivery alone: 2 boundary steps, no public root);
- 2,392,401 changed inputs of those blocks (every byte of each block up to 16 KiB xored with 0x01 and with 0xff,
  every truncation and a byte appended; in the larger block, every byte of its first and last 8 KiB and 2,000
  between, and as many truncations): 1,540,887 read the same by both, 851,514 refused by both, none read differently
  or by one only;
- nine shapes of a private transaction the real blocks lack, made from that attestation with LEZ's own types and
  encoded by LEZ (neither decoder checks proofs or signatures): a clear publication, a declared public payer in place
  of the in-proof fee, public promotions and private signers, an actor without authority and an authorized account, a
  grant and a PDA seed on a delivery, a public root, admission evidence, a refund address and a tip, a fee fallback
  (made by LEZ's decoder from its layout). Each reads the same by both, and its 496,377 changed inputs in all: 327,832
  read the same, 168,545 refused by both, none differ;
- the one documented difference: that private block with a receipt removed or one added is decoded by LEZ and refused
  by the parser.

[`mutations.txt`](mutations.txt), [`mutation-details.txt`](mutation-details.txt): five mutations of the parser, made
in a scratch copy of the crates, each failing the test: a bool byte other than 0 or 1 read as true (199 real and 10
synthetic changed inputs then differ); the receipts' count unchecked (the documented-difference test fails); a public
root call not reported (every real block: 0 calls against LEZ's 15 in the first); a delivery reported in the other
direction (the attestation's fee delivery, and 36,428 changed inputs); a clear publication reported without its sender
(the clear-publication shape only).

What it does not cover: a sealed publication's and a recovery binding's inner layout beyond their framing, a second
real private transaction (only shapes made from one), and what the rules do with the calls (checkpoint-core's own
tests). No GitHub run of it yet: CI's `lez-040-guests` job runs it as a step not gating yet, since `ae4fed66` (it compiles LEZ v0.4.0's `common`, with zone-sdk and the Bedrock node: 158 s on the box).
Command: `cargo test --release --locked` in `checkpoint/fidelity-lez-0-4-0`.
