//! The channel's key changes (`ChannelConfigOp`), as a Logos Blockchain node serves them, in the form the checkpoint
//! programs take them (`CheckpointInput::config_changes`): the program applies each one to the parent state's keys if it
//! names the state's `config_tip_hash` as its parent, keeps the posting timeframe and carries signatures of at least
//! `t(n)` of the keys before it (`checkpoint-core`'s `apply_config_change`). [`follow`] puts them into an input, so that
//! a vault whose state holds an older key set takes a checkpoint signed by the channel's later one.

use anyhow::{anyhow, ensure, Context, Result};
use checkpoint_core::bedrock_0_3_5::mantle::config_op;
use checkpoint_core::input::CheckpointInput;
use checkpoint_core::lez_0_4_0::{prover, rule};
use checkpoint_core::mantle::{tx_hash, ConfigChange, OP_CHANNEL_CONFIG};
use checkpoint_core::state::key_set_hash;
use checkpoint_core::Hash;
use serde_json::{json, Value};

use crate::{encode_ops, hexa, sha256};

/// One key change: the whole transaction (the fork digest, then its operations) and the signatures it was accepted with.
#[derive(Clone, Debug)]
pub struct KeyChange {
    pub tx_hash: Hash,
    pub tx: Vec<u8>,
    pub op_index: u8,
    /// (index into the keys before the change, signature over the transaction's hash), ascending.
    pub signatures: Vec<(u16, [u8; 64])>,
    /// The channel configuration it replaces, and its own id: the next change names it as its parent.
    pub parent: Hash,
    pub id: Hash,
    pub keys: Vec<Hash>,
}

impl KeyChange {
    /// What goes into the program's input.
    pub fn as_input(&self) -> ConfigChange<'_> {
        ConfigChange {
            ops: &self.tx,
            op_index: self.op_index,
            signatures: self.signatures.iter().map(|(i, s)| (*i, s)).collect(),
        }
    }
}

/// The key change in the transaction `tx` (the node's layout), on `channel`, framed after `digest`. Refused unless the
/// framing reproduces the hash the node serves: then the transaction does not carry this digest.
pub fn key_change_of(tx: &Value, channel: &Hash, digest: &Hash) -> Result<KeyChange> {
    let ops = tx["mantle_tx"]["ops"].as_array().context("ops")?;
    let served: Hash = hexa(&tx["mantle_tx"]["hash"], "tx hash")?;
    let index = ops
        .iter()
        .position(|op| op["opcode"].as_u64() == Some(u64::from(OP_CHANNEL_CONFIG)))
        .context("no channel configuration op in the transaction")?;
    let mut framed = None;
    for reversed in [false, true] {
        let mut bytes = digest.to_vec();
        bytes.extend(encode_ops(ops, reversed)?);
        if tx_hash(&bytes) == served {
            framed = Some(bytes);
            break;
        }
    }
    let bytes = framed
        .with_context(|| format!("tx {}: no framing after the fork digest reproduces its hash", hex::encode(served)))?;
    let proof = &tx["ops_proofs"][index]["ChannelMultiSigProof"]["signatures"];
    let mut signatures = proof
        .as_object()
        .context("the configuration op's ChannelMultiSigProof")?
        .iter()
        .map(|(i, s)| Ok((i.parse::<u16>().context("key index")?, hexa::<64>(s, "signature")?)))
        .collect::<Result<Vec<_>>>()?;
    signatures.sort_by_key(|(i, _)| *i);
    let mut change = KeyChange {
        tx_hash: served,
        tx: bytes,
        op_index: u8::try_from(index)?,
        signatures,
        parent: [0; 32],
        id: [0; 32],
        keys: Vec::new(),
    };
    let (parent, id, keys) = {
        let (op, hash) = config_op(&change.as_input(), digest).map_err(|e| anyhow!("{e:?}"))?;
        ensure!(hash == served, "tx {}: the program reads another hash", hex::encode(served));
        ensure!(op.channel == channel, "tx {}: another channel", hex::encode(served));
        (*op.parent, op.id(), op.keys.iter().map(|k| **k).collect())
    };
    (change.parent, change.id, change.keys) = (parent, id, keys);
    Ok(change)
}

/// A rule (A) input that starts from an older key set of the channel. `input` is what `rule_a::build` gives over the
/// keys the channel has after `changes`, `meta` its description; the result starts from `keys` and `config_tip_hash`
/// (those of the state the vault holds) and carries the changes. Refused unless the rule, run natively, accepts it and
/// ends in the state the given input ends in.
pub fn follow(
    input: &[u8],
    meta: &Value,
    keys: Vec<Hash>,
    config_tip_hash: Hash,
    changes: &[KeyChange],
) -> Result<(Vec<u8>, Value)> {
    let hx = |b: &[u8]| format!("0x{}", hex::encode(b));
    let (rule_input, fee_recipient) = prover::split(input).map_err(|e| anyhow!("the input: {e:?}"))?;
    let mut parsed = CheckpointInput::decode(rule_input).map_err(|e| anyhow!("the input: {e:?}"))?;
    ensure!(parsed.config_changes.is_empty(), "the input already carries key changes");
    let before = rule::run_checkpoint(&parsed).map_err(|e| anyhow!("the input is refused as it is: {e:?}"))?;
    (parsed.parent.keys, parsed.parent.config_tip_hash) = (keys, config_tip_hash);
    parsed.config_changes = changes.iter().map(KeyChange::as_input).collect();
    let out = rule::run_checkpoint(&parsed).map_err(|e| anyhow!("the rule refuses the changes: {e:?}"))?;
    ensure!(out.journal.new_state == before.journal.new_state, "the changes lead to another state than the input's");
    let bytes = prover::append(&parsed.encode(), &fee_recipient).map_err(|e| anyhow!("prover: {e:?}"))?;
    let journal = prover::journal(&out.journal, &fee_recipient);
    let mut meta = meta.clone();
    let m = meta.as_object_mut().context("the input's meta: not an object")?;
    for (k, v) in [
        ("inputSha256", json!(hx(&sha256(&bytes)))),
        ("inputBytes", json!(bytes.len())),
        ("keys", json!(parsed.parent.keys.iter().map(|k| hx(k)).collect::<Vec<_>>())),
        ("keySetHash", json!(hx(&key_set_hash(&parsed.parent.keys, parsed.parent.posting_timeframe)))),
        ("configTipHash", json!(hx(&parsed.parent.config_tip_hash))),
        ("parentState", json!(hx(&parsed.parent.digest()))),
        ("journal", json!(hx(&journal))),
        ("journalSha256", json!(hx(&sha256(&journal)))),
        (
            "keyChanges",
            json!(changes
                .iter()
                .map(|c| json!({
                    "tx": hx(&c.tx_hash), "parent": hx(&c.parent), "id": hx(&c.id),
                    "keys": c.keys.iter().map(|k| hx(k)).collect::<Vec<_>>(),
                    "signedBy": c.signatures.iter().map(|(i, _)| *i).collect::<Vec<_>>(),
                }))
                .collect::<Vec<_>>()),
        ),
    ] {
        m.insert(k.into(), v);
    }
    Ok((bytes, meta))
}
