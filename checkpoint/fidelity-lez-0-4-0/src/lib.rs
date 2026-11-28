//! Host-only: checkpoint-core's parser of LEZ v0.4.0 blocks (`checkpoint_core::lez_0_4_0`, which the checkpoint guests
//! of v0.4.0 zones run), differential against LEZ v0.4.0's own decoder (`borsh::from_slice::<common::block::Block>`,
//! with which LEZ's sequencer reads inscriptions), as `fuzz/programs`' `lez_block` target does for v0.4.0-rc1's parser.
//!
//! [`differential`]'s properties, on any bytes:
//! - the parser accepts exactly what LEZ decodes, less the blocks whose receipts do not number their user transactions
//!   (the one check it adds beyond borsh: `checkpoint_core::lez_0_4_0::parse_block`'s documentation);
//! - when both accept: the same header, transaction count, receipts and status; each transaction's reported span is
//!   LEZ's encoding of that transaction, of the same kind; `hash_parsed_block` is LEZ's
//!   `HashableBlockData::compute_hash`; and the parser's visible calls, the input of the checkpoint rules, are those
//!   [`lez_calls`] derives from LEZ's decoded block (transaction index, origin, sender, target, message bytes, in
//!   order).

pub mod ci_zone;

use checkpoint_core::lez_0_4_0::{hash_parsed_block, parse_block, Actor, Origin, TxKind, Visitor};
use common::block::{BedrockStatus, Block, HashableBlockData};
use common::transaction::LeeTransaction;
use lee_core::execution_state::BoundaryStep;
use lee_core::program::Publication;

/// An actor as two account ids (`account_id`, `program_account_id`).
pub type Ids = ([u8; 32], [u8; 32]);
/// A visible call: transaction index, origin, sender (none for a root call), target, message bytes.
pub type Call = (u32, Origin, Option<Ids>, Ids, Vec<u8>);

fn ours(a: Actor<'_>) -> Ids {
    (*a.account_id, *a.program_account_id)
}

/// LEZ's `Actor` as its two account ids, read from LEZ's own encoding of it (borsh: `account_id` then
/// `program_account_id`).
fn theirs(a: &lee_core::account::Actor) -> Ids {
    let b = borsh::to_vec(a).expect("an actor encodes");
    (b[..32].try_into().unwrap(), b[32..64].try_into().unwrap())
}

#[derive(Default)]
struct Spans<'a> {
    txs: Vec<(u32, TxKind, &'a [u8])>,
    calls: Vec<Call>,
}

impl<'a> Visitor<'a> for Spans<'a> {
    fn tx(&mut self, index: u32, kind: TxKind, bytes: &'a [u8]) {
        self.txs.push((index, kind, bytes));
    }
    fn call(&mut self, index: u32, origin: Origin, from: Option<Actor<'a>>, to: Actor<'a>, message: &'a [u8]) {
        self.calls.push((index, origin, from.map(ours), ours(to), message.to_vec()));
    }
}

fn boundary_calls(out: &mut Vec<Call>, index: u32, steps: &[BoundaryStep], fallback: bool) {
    for step in steps {
        let (origin, d) = match step {
            BoundaryStep::PrivateToPublic(d) if fallback => (Origin::FallbackPrivateToPublic, d),
            BoundaryStep::PrivateToPublic(d) => (Origin::PrivateToPublic, d),
            BoundaryStep::PublicToPrivate(d) if fallback => (Origin::FallbackPublicToPrivate, d),
            BoundaryStep::PublicToPrivate(d) => (Origin::PublicToPrivate, d),
            _ => continue,
        };
        out.push((index, origin, Some(theirs(&d.envelope.from)), theirs(&d.envelope.to), d.envelope.message.clone()));
    }
}

/// The visible calls of a block as LEZ's own types hold them: a public transaction's root call; a privacy-preserving
/// transaction's boundary deliveries, clear publications, public root and fee fallback's deliveries, in that order
/// (the order of their fields in `ProvenExecution`).
pub fn lez_calls(block: &Block) -> Vec<Call> {
    let mut out = Vec::new();
    for (i, tx) in block.body.transactions.iter().enumerate() {
        let i = u32::try_from(i).expect("a transaction index");
        match tx {
            LeeTransaction::Public(t) => {
                let root = &t.message().execution.root;
                out.push((i, Origin::PublicRoot, None, theirs(&root.to), root.message.clone()));
            }
            LeeTransaction::PrivacyPreserving(t) => {
                let e = &t.message().execution;
                boundary_calls(&mut out, i, &e.boundary, false);
                for publication in &e.async_messages {
                    if let Publication::Clear(body) = publication {
                        out.push((
                            i,
                            Origin::ClearPublication,
                            Some(theirs(&body.from)),
                            theirs(&body.to),
                            body.message.clone(),
                        ));
                    }
                }
                if let Some(root) = &e.public_root {
                    out.push((i, Origin::PrivacyRoot, None, theirs(&root.to), root.message.clone()));
                }
                if let Some(fallback) = e.proven_fee.as_ref().and_then(|fee| fee.fallback.as_ref()) {
                    boundary_calls(&mut out, i, &fallback.boundary, true);
                }
            }
        }
    }
    out
}

/// What the two decoders made of some bytes, when they agree as the properties require.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    /// Both accept, with the same reading.
    BothAccept,
    /// Both refuse.
    BothRefuse,
    /// LEZ decodes a block whose receipts do not number its user transactions; the parser refuses it (documented).
    ReceiptsUnmatched,
}

fn same<T: PartialEq + std::fmt::Debug>(what: &str, ours: T, theirs: T) -> Result<(), String> {
    if ours == theirs {
        Ok(())
    } else {
        Err(format!("{what}: the parser reads {ours:?}, LEZ {theirs:?}"))
    }
}

/// Both decoders on `data`; `Err` names the property broken.
pub fn differential(data: &[u8]) -> Result<Outcome, String> {
    let mut spans = Spans::default();
    let ours = parse_block(data, &mut spans);
    let theirs = borsh::from_slice::<Block>(data);
    match (ours, theirs) {
        (Ok(summary), Ok(block)) => {
            let h = &block.header;
            same("block id", summary.header.block_id, h.block_id)?;
            same("parent hash", summary.header.prev_block_hash, h.prev_block_hash.0)?;
            same("hash", summary.header.hash, h.hash.0)?;
            same("timestamp", summary.header.timestamp, h.timestamp)?;
            same("transactions", summary.tx_count as usize, block.body.transactions.len())?;
            same("receipts", summary.receipts.len(), block.body.receipts.len())?;
            for (i, (a, b)) in summary.receipts.iter().zip(&block.body.receipts).enumerate() {
                let f = &b.fee;
                same(
                    &format!("receipt {i}"),
                    (a.success, a.fee.gas_exec, a.fee.gas_stor, a.fee.fee_base, a.fee.tip, a.fee.refund),
                    (b.success, f.gas_exec, f.gas_stor, f.fee_base, f.tip, f.refund),
                )?;
            }
            let status = match block.bedrock_status {
                BedrockStatus::Pending => 0,
                BedrockStatus::Safe => 1,
                BedrockStatus::Finalized => 2,
            };
            same("status", summary.status, status)?;
            same("spans", spans.txs.len(), block.body.transactions.len())?;
            for ((index, kind, bytes), (i, tx)) in spans.txs.iter().zip(block.body.transactions.iter().enumerate()) {
                same("span index", *index as usize, i)?;
                let lez_kind = match tx {
                    LeeTransaction::Public(_) => TxKind::Public,
                    LeeTransaction::PrivacyPreserving(_) => TxKind::PrivacyPreserving,
                };
                same(&format!("transaction {i}'s kind"), *kind, lez_kind)?;
                let encoded = borsh::to_vec(tx).map_err(|e| format!("transaction {i}: LEZ re-encodes it: {e}"))?;
                if *bytes != &encoded[..] {
                    return Err(format!("transaction {i}: the span is not LEZ's encoding of it"));
                }
            }
            let calls = lez_calls(&block);
            same("visible calls", spans.calls.len(), calls.len())?;
            if let Some(k) = (0..calls.len()).find(|&k| spans.calls[k] != calls[k]) {
                return Err(format!(
                    "visible call {k}: the parser reports {:?}, LEZ holds {:?}",
                    spans.calls[k], calls[k]
                ));
            }
            let hash = hash_parsed_block(data).map_err(|e| format!("an accepted block does not hash: {e:?}"))?;
            same("block hash", hash, HashableBlockData::from(block).compute_hash().0)?;
            Ok(Outcome::BothAccept)
        }
        (Err(e), Ok(block)) => {
            // Excused only for the parser's one check beyond borsh, and only when the counts are what it refused (an
            // independent review: any refusal was excused whenever the counts did not match, hiding other errors).
            let n = block.body.transactions.len();
            let unmatched = n < 2 || block.body.receipts.len() != n - 2;
            if unmatched && matches!(e, checkpoint_core::Error::BadRevertedList { .. }) {
                Ok(Outcome::ReceiptsUnmatched)
            } else {
                Err(format!("the parser refuses a block LEZ decodes: {e:?}"))
            }
        }
        (Ok(summary), Err(e)) => Err(format!("the parser accepts what LEZ refuses ({e}): {summary:?}")),
        (Err(_), Err(_)) => Ok(Outcome::BothRefuse),
    }
}
