//! Host-only, LEZ v0.4.1: the differential of checkpoint-core's v0.4.0 parser (`checkpoint_core::lez_0_4_0`, which
//! the checkpoint guests of v0.4.0 zones run) against LEZ v0.4.1's own decoder (`borsh::from_slice::<
//! common::block::Block>`, with which LEZ v0.4.1's sequencer reads inscriptions), and `ci_zone` for v0.4.1 zones
//! (`ci_zone_041`).
//!
//! LEZ v0.4.1 (released 30 Nov 2026) changes none of the block or transaction encoding (nothing in its diff touches
//! lez/common's block or transaction types; what it changes is what signatures and encrypted notes are keyed by, LEZ
//! #1168 and #1165, which live in the transactions' contents, not their framing), so the parser a v0.4.1 zone's blocks
//! need is the v0.4.0 one and the source is shared with `checkpoint/fidelity-lez-0-4-0` by path: the differential
//! here is what says so — the same properties, over the same corpora, with v0.4.1's decoder on the other side. The
//! corpora are v0.4.0's (no v0.4.1 zone has run yet): a v0.4.1 sequencer's own blocks, once a zone run produces them,
//! belong in `tests/data/` here and in that test's corpus.
//!
//! Build (the lockfile is generated on the first build):
//! `cargo test --release` in this directory (its builds stay in checkpoint/target).

// The shared source: checkpoint/fidelity-lez-0-4-0/src/lib.rs (its `pub mod ci_zone` and everything it defines),
// compiled here against LEZ v0.4.1's crates by the path dependencies of this crate's Cargo.toml. `#[path]` resolves
// the file's own `mod ci_zone` relative to its directory, so ci_zone.rs is shared too.
#[path = "../../fidelity-lez-0-4-0/src/lib.rs"]
mod shared;

pub use shared::*;
