# The v0.4.0 checkpoint guests compose with `segment_lez040` and no other segment program (build box, executor)

Which segment program the v0.4.0 checkpoint guests accept is fixed when they are built (`methods-lez-0-4-0/build.rs`
compiles `segment_lez040`'s id into them). This run shows it in the guests themselves, with RISC Zero's executor (r0vm
3.1.0, no proof): `segment_lez040` runs over the four-key v0.4.0 zone's blocks 1..=12 ([`segment.input`](segment.input);
its journal equals the native one, [`segment.json`](segment.json)), then `checkpoint_b_lez040` over blocks 13..=26 with
that segment's journal handed to it as an assumption, as a prover hands it a segment receipt
([`composed.input`](composed.input); the native journal, [`composed.json`](composed.json), is the direct checkpoint's
over 1..=26, the vault fixture's). `ferrata-e2e compose` ([`runs.txt`](runs.txt)):

| The assumption's claim names | The checkpoint guest |
|---|---|
| `segment_lez040` `0xaced869a…557d` | accepted: its journal equals the native one |
| the default segment guest `segment_31` `0x24076663…3ad9` (the rc layout's) | refused: `no receipt found to resolve assumption`, for the claim digest of `segment_lez040`'s id and that journal |
| `checkpoint_b_lez040` `0x04a6ba29…6e7f` | refused, the same |

The inputs: checkpoint-core's `write_the_v040_composition_inputs` (ignored test, run from `checkpoint/`:
`FERRATA_LEZ040_COMPOSE_OUT=DIR cargo +1.88 test -p checkpoint-core --features lez-0-4-0 --test lez_0_4_0 -- --ignored
write_the_v040_composition_inputs`), from `a_segment_of_v040_blocks_composes_with_rule_b`'s segment.
