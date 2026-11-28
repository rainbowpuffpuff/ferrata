//! The zone side of CI's round trip on LEZ v0.4.0 (`ci_zone_040`; `checkpoint/fidelity`'s `ci_zone` is the release
//! candidates'): a rule (B) checkpoint, by checkpoint-core's `lez-0-4-0` build (which the guest `checkpoint_b_lez040`
//! runs), over the sequencer's own v0.4.0 blocks, each as the sequencer served it, with `T` inscribed in Logos
//! Blockchain 0.3.5-rc.1's layout (the deployment's fork digest in front of the operations) by a test sequencer key,
//! and `t` test attestation keys, each certified by a test sequencer key, attesting `T`.
//!
//! STAND-IN: no Bedrock node inscribed the blocks, and the keys are test keys (`sequencer_key`, `attestation_key`).
//! Real: the blocks (the transactions the sequencer applied, its receipts and its hashes), the inscription's layout and
//! signature, the attestations' format, and the checkpoint rule.

use anyhow::{anyhow, ensure, Context as _, Result};
use attestor_core::{sign_certificate, Deployment, FinalTip, SignedAttestation};
use checkpoint_core::hash::{sha256_parts, threshold};
use checkpoint_core::input::CheckpointInputB;
use checkpoint_core::lez_0_4_0::{hash_parsed_block, parse_block, rule, NoVisitor};
use checkpoint_core::mantle::{inscription_msg_id, tx_hash, ElidedInscription, OP_CHANNEL_INSCRIBE};
use checkpoint_core::rule_b::OutcomeB;
use checkpoint_core::state::{key_set_hash, Config, State};
use checkpoint_core::tree::Frontier;
use checkpoint_core::Hash;
use ed25519_dalek::{Signer as _, SigningKey};
use serde_json::Value;

/// The stand-in channel's posting timeframe, in slots (`ci_zone`'s).
pub const POSTING_TIMEFRAME: u32 = 900;
/// The test committee: `N` sequencer keys, `nMin` 3, `tMin` 2 (`ci_zone`'s).
pub const N: u32 = 4;
pub const N_MIN: u32 = 3;
pub const T_MIN: u32 = 2;

/// The eight values of configId's preimage (`identity.json`, the format `ci_zone` reads): `evm_chain_id` (a number),
/// `vault` (0x + 20 bytes) and `bedrock_genesis_id`, `channel_id`, `bridge_header`, `bridge_image_id`,
/// `attestation_root_id`, `salt` (each 0x + 32 bytes). `bedrock_genesis_id` is also the fork digest the inscriptions
/// carry (Logos Blockchain 0.3.5-rc.1 and 0.4.0-rc.2).
pub fn config(identity: &Value) -> Result<Config> {
    fn bytes<const L: usize>(v: &Value, key: &str) -> Result<[u8; L]> {
        let s = v[key].as_str().with_context(|| format!("identity: missing {key}"))?;
        hex::decode(s.trim_start_matches("0x"))
            .with_context(|| format!("identity: {key} is not hex"))?
            .try_into()
            .map_err(|_| anyhow!("identity: {key} is not {L} bytes"))
    }
    let chain_id = identity["evm_chain_id"].as_u64().context("identity: evm_chain_id")?;
    let mut evm_chain_id = [0u8; 32];
    evm_chain_id[24..].copy_from_slice(&chain_id.to_be_bytes());
    Ok(Config {
        bedrock_genesis_id: bytes(identity, "bedrock_genesis_id")?,
        channel_id: bytes(identity, "channel_id")?,
        bridge_header: bytes(identity, "bridge_header")?,
        bridge_image_id: bytes(identity, "bridge_image_id")?,
        evm_chain_id,
        vault: bytes(identity, "vault")?,
        attestation_root_id: bytes(identity, "attestation_root_id")?,
        salt: bytes(identity, "salt")?,
        n_min: N_MIN,
        t_min: T_MIN,
    })
}

/// Test sequencer key `i` (the channel's accredited key `i`).
pub fn sequencer_key(i: u32) -> SigningKey {
    SigningKey::from_bytes(&sha256_parts(&[b"ferrata/ci/v040/sequencer-key/", &i.to_be_bytes()]))
}

/// Test attestation key `i`, certified by sequencer key `i` (`ci_zone`'s derivation).
pub fn attestation_key(i: u32) -> SigningKey {
    SigningKey::from_bytes(&sha256_parts(&[b"ferrata/ci/attestation-key/", &i.to_be_bytes()]))
}

/// The state the vault is deployed with: no block yet (the sequencer's first block, its genesis, has id 1 and parent
/// hash zero), the test committee's keys, no burns.
pub fn genesis_state() -> State {
    State {
        tip_id: 0,
        tip_hash: [0; 32],
        keys: (0..N).map(|i| sequencer_key(i).verifying_key().to_bytes()).collect(),
        posting_timeframe: POSTING_TIMEFRAME,
        config_tip_hash: sha256_parts(&[b"ferrata/ci/v040/config-tip"]),
        burns: Frontier::default(),
        imported_leaf_count: 0,
        sunset: false,
    }
}

/// An inscription of one block: a Mantle transaction of one `ChannelInscribe` operation in 0.3.5-rc.1's layout,
/// `fork_digest ‖ 1 ‖ OP_CHANNEL_INSCRIBE ‖ channel ‖ len ‖ block ‖ parent ‖ signer`, signed over its hash
/// (`BLAKE2b-256("MANTLE_TXHASH_V1" ‖ transaction)`), split around the block as the guest takes it.
pub struct Inscription {
    pub prefix: Vec<u8>,
    pub suffix: Vec<u8>,
    pub signature: [u8; 64],
}

impl Inscription {
    pub fn new(key: &SigningKey, config: &Config, block: &[u8], parent_message: &Hash) -> Result<Self> {
        let mut prefix = config.bedrock_genesis_id.to_vec();
        prefix.extend_from_slice(&[1, OP_CHANNEL_INSCRIBE]);
        prefix.extend_from_slice(&config.channel_id);
        prefix.extend_from_slice(&u32::try_from(block.len()).context("a block over 4 GiB")?.to_le_bytes());
        let mut suffix = parent_message.to_vec();
        suffix.extend_from_slice(key.verifying_key().as_bytes());
        let tx = [prefix.as_slice(), block, suffix.as_slice()].concat();
        let signature = key.sign(&tx_hash(&tx)).to_bytes();
        Ok(Self { prefix, suffix, signature })
    }

    pub fn elided(&self) -> ElidedInscription<'_> {
        ElidedInscription { prefix: &self.prefix, suffix: &self.suffix, signature: &self.signature }
    }
}

/// What [`relink`] changed.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Relinked {
    /// Blocks whose stored hash was not the hash of their own content (before any parent hash was rewritten).
    pub stale_hashes: usize,
    /// Blocks whose parent hash or hash were rewritten.
    pub rewritten: usize,
}

/// Links `blocks` (from `parent_hash`'s block on) by the hashes of their contents: each block's parent hash becomes the
/// previous block's recomputed hash (`parent_hash` for the first), and its hash the hash of its content
/// (`hash_parsed_block`, LEZ's `HashableBlockData::compute_hash`). For blocks whose bytes are the ones the sequencer
/// hashed this changes nothing; LEZ v0.4.0's RPC (`getBlock`, JSON) does not give every transaction back byte for byte,
/// so a chain re-encoded from it carries hashes of other bytes than its own: those blocks, and every later one, get new
/// hashes (a stand-in chain with the sequencer's transactions and receipts as served).
pub fn relink(blocks: &mut [Vec<u8>], parent_hash: Hash) -> Result<Relinked> {
    let mut out = Relinked::default();
    let mut prev = parent_hash;
    for (i, block) in blocks.iter_mut().enumerate() {
        ensure!(block.len() > 81, "block at index {i}: {} bytes", block.len());
        if hash_parsed_block(block).map_err(|e| anyhow!("block at index {i}: {e:?}"))? != block[40..72] {
            out.stale_hashes += 1;
        }
        let before = block[8..72].to_vec();
        block[8..40].copy_from_slice(&prev);
        let hash = hash_parsed_block(block).map_err(|e| anyhow!("block at index {i}: {e:?}"))?;
        block[40..72].copy_from_slice(&hash);
        if block[8..72] != before[..] {
            out.rewritten += 1;
        }
        prev = hash;
    }
    Ok(out)
}

/// A checkpoint: the guest's input (`CheckpointInputB::encode`) and what the rule gives natively on it.
pub struct Checkpoint {
    pub input: Vec<u8>,
    pub outcome: OutcomeB,
    /// The sequencer key that inscribed `T` (`T`'s block id mod `N`).
    pub producer_key: u32,
}

/// Rule (B) over `blocks` (the chain from `parent`'s tip on, each block's bytes as the sequencer served it) with `T`
/// at `t_index`: `T` inscribed by sequencer key `id(T) mod N`, and `t = threshold(n)` attestations of `T` by
/// attestation keys `0..t`, each certified by the sequencer key of its index.
pub fn checkpoint(config: &Config, parent: &State, blocks: &[Vec<u8>], t_index: usize) -> Result<Checkpoint> {
    ensure!(t_index < blocks.len(), "T at index {t_index} of {} blocks", blocks.len());
    let t_block = blocks[t_index].as_slice();
    let header = parse_block(t_block, &mut NoVisitor).map_err(|e| anyhow!("block at index {t_index}: {e:?}"))?.header;
    let producer_key = u32::try_from(header.block_id % u64::from(N))?;
    let producer = sequencer_key(producer_key);
    let signer = producer.verifying_key().to_bytes();
    let parent_message = sha256_parts(&[b"ferrata/ci/v040/parent-message/", &header.block_id.to_le_bytes()]);
    let inscription = Inscription::new(&producer, config, t_block, &parent_message)?;

    let deployment = Deployment {
        evm_chain_id: config.evm_chain_id,
        vault: config.vault,
        lez_config_id: config.config_id(),
        channel_id: config.channel_id,
    };
    let key_set = key_set_hash(&parent.keys, parent.posting_timeframe);
    let tip = FinalTip {
        tip_id: header.block_id,
        tip_hash: header.hash,
        final_msg_id: inscription_msg_id(&config.channel_id, t_block, &parent_message, &signer),
    };
    let attestations = (0..threshold(u32::try_from(parent.keys.len())?))
        .map(|i| {
            let (channel, attestor) = (sequencer_key(i), attestation_key(i));
            let certificate = sign_certificate(&channel, &deployment, &attestor.verifying_key().to_bytes());
            SignedAttestation::new(
                &attestor,
                channel.verifying_key().to_bytes(),
                certificate,
                &deployment,
                &key_set,
                tip,
            )
        })
        .collect();
    let input = CheckpointInputB {
        config: config.clone(),
        parent: parent.clone(),
        config_changes: Vec::new(),
        blocks: blocks.iter().map(Vec::as_slice).collect(),
        t_index: u32::try_from(t_index)?,
        producer: inscription.elided(),
        attestations,
        segments: Vec::new(),
    };
    let bytes = input.encode();
    let decoded = CheckpointInputB::decode(&bytes).map_err(|e| anyhow!("the input does not decode: {e:?}"))?;
    let outcome = rule::run_checkpoint_b(&decoded).map_err(|e| anyhow!("rule (B): {e:?}"))?;
    Ok(Checkpoint { input: bytes, outcome, producer_key })
}
