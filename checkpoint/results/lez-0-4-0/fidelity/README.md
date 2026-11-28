# checkpoint-core's v0.4.0 parser against LEZ v0.4.0's own decoder (build box, 28 November 2026)

`checkpoint/fidelity-lez-0-4-0` (its own workspace; its lockfile is LEZ v0.4.0's, pruned by cargo: all 732 outside
packages at LEZ's versions, the three new entries are this crate, checkpoint-core and attestor-core; Rust 1.98.1, LEZ
v0.4.0's) runs `fuzz/programs`' `lez_block` property as a test, for the parser the v0.4.0 checkpoint guests run
(`checkpoint_core::lez_0_4_0`) against the decoder LEZ v0.4.0's sequencer reads inscriptions with
(`borsh::from_slice::<common::block::Block>`, `lez/common` at a255b42c by path): the parser accepts exactly what LEZ
decodes, less blocks whose receipts do not number their user transactions; when both accept, the same header,
transaction count, receipts and status, each transaction's span LEZ's encoding of it, of the same kind, and
`hash_parsed_block` LEZ's `HashableBlockData::compute_hash`.

[`test.log`](test.log), `cargo test --release --locked` (3 of 3; [`steps.txt`](steps.txt), the last run, on a build
the first run made in 158 s):

- the 276 real v0.4.0 blocks (the four-key zone's 107, checkpoint-core's `tests/data/zone-v040-four-keys-1/`, and the
  169 the sequencer served in the v0.4.0 sequencer-attest run, `e2e/runs/ci-sequencer-attest-v040/records/
  blocks.borsh`, which re-encode to that file byte for byte) read the same by both; one privacy-preserving
  transaction among them (the run's private attestation, a 236 KB block);
- 2,392,401 changed inputs (every byte of each block up to 16 KiB xored with 0x01 and with 0xff, every truncation
  and a byte appended; in the larger block, every byte of its first and last 8 KiB and 2,000 between, and as many
  truncations): 1,540,887 read the same by both, 851,514 refused by both, none read differently or by one only;
- the one documented difference: that private block with a receipt removed or one added is decoded by LEZ and refused
  by the parser.

[`mutations.txt`](mutations.txt): two mutations of the parser, made in a scratch copy of the crates, each failing the
test: a bool byte other than 0 or 1 read as true (199 of the 2,392,401 changed inputs then differ), and the receipts'
count unchecked (the documented-difference test fails).

What it does not cover: kinds of transaction absent from these blocks (one private transaction only; no clear
publication, no declared public payer, no fee fallback replay beyond the attestation's), which the parser's own unit
tests in checkpoint-core build by hand. No CI job runs it (it compiles LEZ v0.4.0's `common`, with zone-sdk and the
Bedrock node: 158 s on the box). Command: `cargo test --release --locked` in `checkpoint/fidelity-lez-0-4-0`.
