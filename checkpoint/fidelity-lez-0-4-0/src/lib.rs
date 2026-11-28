//! Host-only: checkpoint-core's parser of LEZ v0.4.0 blocks (`checkpoint_core::lez_0_4_0`, which the checkpoint guests
//! of v0.4.0 zones run), differential against LEZ v0.4.0's own decoder (`borsh::from_slice::<common::block::Block>`,
//! with which LEZ's sequencer reads inscriptions), as `fuzz/programs`' `lez_block` target does for v0.4.0-rc1's parser.
//!
//! [`differential`]'s properties, on any bytes:
//! - the parser accepts exactly what LEZ decodes, less the blocks whose receipts do not number their user transactions
//!   (the one check it adds beyond borsh: `checkpoint_core::lez_0_4_0::parse_block`'s documentation);
//! - when both accept: the same header, transaction count, receipts and status; each transaction's reported span is
//!   LEZ's encoding of that transaction, of the same kind; `hash_parsed_block` is LEZ's `HashableBlockData::compute_hash`.

use checkpoint_core::lez_0_4_0::{hash_parsed_block, parse_block, TxKind, Visitor};
use common::block::{BedrockStatus, Block, HashableBlockData};
use common::transaction::LeeTransaction;

#[derive(Default)]
struct Spans<'a> {
    txs: Vec<(u32, TxKind, &'a [u8])>,
}

impl<'a> Visitor<'a> for Spans<'a> {
    fn tx(&mut self, index: u32, kind: TxKind, bytes: &'a [u8]) {
        self.txs.push((index, kind, bytes));
    }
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
            let hash = hash_parsed_block(data).map_err(|e| format!("an accepted block does not hash: {e:?}"))?;
            same("block hash", hash, HashableBlockData::from(block).compute_hash().0)?;
            Ok(Outcome::BothAccept)
        }
        (Err(e), Ok(block)) => {
            let n = block.body.transactions.len();
            if n < 2 || block.body.receipts.len() != n - 2 {
                Ok(Outcome::ReceiptsUnmatched)
            } else {
                Err(format!("the parser refuses a block LEZ decodes: {e:?}"))
            }
        }
        (Ok(summary), Err(e)) => Err(format!("the parser accepts what LEZ refuses ({e}): {summary:?}")),
        (Err(_), Err(_)) => Ok(Outcome::BothRefuse),
    }
}
