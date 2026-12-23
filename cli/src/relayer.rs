//! The relayer (bridge.md §6, §12.3, §14; proposal B2 and B3), prototype, unaudited.
//!
//! **What a relayer holds.** Its own keys: an Ethereum account that pays gas and is paid relay and
//! checkpoint fees, and a LEZ public account that funds gas drops. Everything else it is handed is
//! public, or becomes public in the transaction it sends:
//! - a **release job** from a user who opts in: the release journal and its Groth16 seal, which the
//!   vault call publishes anyway. Never `sOut`, `r`, the burn index, the seed or a key: the holder
//!   proves; the relayer (or any wrapper) only wraps and submits;
//! - a **checkpoint job** from the checkpoint prover: the checkpoint journal and its seal (17 words for
//!   FerrataVault; 18 for LEZ v0.4.0's checkpoint programs and FerrataVaultV040, the last word the
//!   checkpoint-fee recipient the proof names, internal review F-1). Or the checkpoint's input, which the
//!   relayer proves itself ([`crate::prover`], `--checkpoint-program`);
//! - a **gas-drop request**: a receipt whose journal is `(root, chain, vault, N, oneTimeAddress,
//!   relayer)` ([`ferrata_bridge_core::gasdrop`]). It learns `N` (the claim publishes it), a time and
//!   the one-time address; never which deposit.
//!
//! **Root imports** ([`plan_root_import`]) need nothing handed over: the relayer reads the vault's
//! deposit root and count (slots 0 and 1) with `eth_getProof` at the block of the newest record of the
//! configuration's light-client instance on LEZ, and sends the bridge program's `ImportRoot`, built and
//! dry-run by `ferrata_wallet::import` (the code `ferrata_bridge_module`'s `import_root` runs).
//!
//! **What it refuses before spending gas.** A job for another vault, chain or configuration; a release
//! naming another relayer (only that relayer can be paid for it, and the proof cannot be changed); an
//! unpaid release unless the operator accepts them; a used nullifier; a checkpoint built on a state
//! that is not the vault's final state, or already a candidate; a gas-drop receipt that does not
//! verify, is not a gas-drop journal, names another relayer or configuration, is under a root LEZ has
//! not imported, or whose `N` is claimed or already had its drop. Everything the vault would refuse
//! (fees, delays, caps, freezes, the proof) is caught by an `eth_call` before signing; whatever a
//! relayer sends anyway, the vault refuses (`tests/relayer_fork.sh` sends tampered calls).

use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::path::Path;

use alloy::primitives::{Address, Bytes, B256, U256};
use alloy::providers::{DynProvider, Provider};
use alloy::rpc::types::{BlockId, Filter, TransactionReceipt};
use alloy::sol;
use alloy::sol_types::{SolCall, SolEvent as _};
use anyhow::{anyhow, bail, ensure, Context as _, Result};
use ferrata_bridge_core::encoding::ReleaseJournal;
use ferrata_bridge_core::gasdrop::GasDropJournal;
use ferrata_bridge_core::inbound::{deposit_leaf, VaultDeposit};
use ferrata_bridge_core::tree::IncrementalTree;
use ferrata_bridge_core::{sha256, Hash};
use serde::{Deserialize, Serialize};

use crate::eth::{self, IVault};
use crate::hx;

sol! {
    /// The vault's checkpoint side, as the relayer calls it (vault/src/FerrataVault.sol).
    #[allow(missing_docs, clippy::too_many_arguments)]
    interface IRelayVault {
        #[derive(Debug, PartialEq, Eq)]
        struct Checkpoint {
            uint32 nMin; uint32 tMin; bytes32 parentState; bytes32 newState; bytes32 burnRoot; uint64 burnCount;
            uint64 importedLeafCount; bool sunset; bytes32 echoNonce; uint64 tipId; bytes32 tipHash; uint32 n; uint32 t;
        }
        event CandidateSubmitted(bytes32 indexed newState, bytes32 indexed parentState, bytes32 burnRoot, uint64 burnCount, uint64 importedLeafCount, bool sunset, uint256 deltaAtSubmit, uint64 tipId, bytes32 tipHash, uint32 n, uint32 t);
        function submitCandidate(Checkpoint c, bytes seal) external;
        function finalizeAttested(Checkpoint c) external;
        function finalize(uint256 beaconIndex, Checkpoint c, bytes seal) external;
        function recordBeacon() external returns (uint256 index);
        function beaconCount() external view returns (uint256);
        function beacons(uint256 index) external view returns (uint256 timestamp, bytes32 nonce);
        function turnSeconds() external view returns (uint256);
        function finalState() external view returns (bytes32);
        function candidates(bytes32 newState) external view returns (bytes32 journalDigest, bytes32 tipHash, uint64 tipId, uint32 t, uint48 submittedAt, uint32 deltaAtSubmit, uint64 epoch, address prover);
        function nMin() external view returns (uint32);
        function tMin() external view returns (uint32);
        function mode() external view returns (uint8);
        function owed(address payee, address token) external view returns (uint256);
        function claimOwed(address token) external;
        function releaseImageId() external view returns (bytes32);
        function checkpointImageId() external view returns (bytes32);
    }

    /// FerrataVaultV040 (vault/src/FerrataVaultV040.sol), the vault for LEZ v0.4.0's post-F-1 checkpoint programs: a
    /// candidate names the checkpoint-fee recipient its proof's 18-word journal commits; the rest is IRelayVault's.
    #[allow(missing_docs)]
    interface IRelayVaultV040 {
        function submitCandidate(IRelayVault.Checkpoint c, address prover, bytes seal) external;
    }
}

/// `sha256("ferrata/vault/checkpoint/v3")`: the first word of the vault's 17-word checkpoint journal.
pub fn checkpoint_domain() -> Hash {
    sha256(b"ferrata/vault/checkpoint/v3")
}

fn word_u64(w: &[u8]) -> Result<u64> {
    ensure!(w[..24].iter().all(|b| *b == 0), "a journal word is not a u64");
    Ok(u64::from_be_bytes(w[24..32].try_into().expect("8 bytes")))
}

/// The checkpoint journal the vault verifies a candidate's proof against (17 words,
/// `FerrataVault._checkpointDigest`).
pub fn checkpoint_journal(chain_id: u64, vault: Address, cid: B256, c: &IRelayVault::Checkpoint) -> Vec<u8> {
    let word = |n: u64| {
        let mut w = [0u8; 32];
        w[24..].copy_from_slice(&n.to_be_bytes());
        w
    };
    let mut j = Vec::with_capacity(17 * 32);
    j.extend_from_slice(&checkpoint_domain());
    j.extend_from_slice(&word(chain_id));
    j.extend_from_slice(&[[0u8; 12].as_slice(), vault.as_slice()].concat());
    j.extend_from_slice(cid.as_slice());
    j.extend_from_slice(&word(u64::from(c.nMin)));
    j.extend_from_slice(&word(u64::from(c.tMin)));
    for h in [c.parentState, c.newState, c.burnRoot] {
        j.extend_from_slice(h.as_slice());
    }
    j.extend_from_slice(&word(c.burnCount));
    j.extend_from_slice(&word(c.importedLeafCount));
    j.extend_from_slice(&word(u64::from(c.sunset)));
    j.extend_from_slice(c.echoNonce.as_slice());
    j.extend_from_slice(&word(c.tipId));
    j.extend_from_slice(c.tipHash.as_slice());
    j.extend_from_slice(&word(u64::from(c.n)));
    j.extend_from_slice(&word(u64::from(c.t)));
    j
}

/// Word 17 of a LEZ v0.4.0 checkpoint journal (internal review F-1): 12 zero bytes, then the checkpoint-fee recipient.
fn prover_word(prover: Address) -> [u8; 32] {
    let mut w = [0u8; 32];
    w[12..].copy_from_slice(prover.as_slice());
    w
}

/// The 18-word journal of LEZ v0.4.0's checkpoint programs, which FerrataVaultV040 verifies a candidate's proof
/// against: [`checkpoint_journal`]'s 17 words, then the checkpoint-fee recipient `prover` (checkpoint-core's
/// `lez_0_4_0::prover`).
pub fn checkpoint_journal_v040(
    chain_id: u64,
    vault: Address,
    cid: B256,
    c: &IRelayVault::Checkpoint,
    prover: Address,
) -> Vec<u8> {
    let mut j = checkpoint_journal(chain_id, vault, cid, c);
    j.extend_from_slice(&prover_word(prover));
    j
}

/// A checkpoint journal: its chain, vault, configuration and the checkpoint it carries.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CheckpointJob {
    pub chain_id: u64,
    pub vault: Address,
    pub cid: B256,
    pub checkpoint: IRelayVault::Checkpoint,
    /// The checkpoint-fee recipient an 18-word journal names (LEZ v0.4.0's programs, for FerrataVaultV040); `None`
    /// for a 17-word journal (FerrataVault, which credits the candidate's sender).
    pub prover: Option<Address>,
}

impl CheckpointJob {
    /// The candidate's submission: `submitCandidate(c, seal)` for a 17-word journal, FerrataVaultV040's
    /// `submitCandidate(c, prover, seal)` for an 18-word one.
    pub fn submit_calldata(&self, seal: Bytes) -> Bytes {
        let c = self.checkpoint.clone();
        match self.prover {
            None => IRelayVault::submitCandidateCall { c, seal }.abi_encode().into(),
            Some(prover) => IRelayVaultV040::submitCandidateCall { c, prover, seal }.abi_encode().into(),
        }
    }
}

/// Parses a checkpoint journal (the checkpoint prover's output, `journal.hex`): 17 words, or 18 for LEZ v0.4.0's
/// programs, whose word 17 must be an address (12 zero bytes) and not zero.
pub fn checkpoint_from_journal(j: &[u8]) -> Result<CheckpointJob> {
    parse_checkpoint_journal(j).map_err(|e| anyhow!("not a checkpoint journal: {e:#}"))
}

fn parse_checkpoint_journal(j: &[u8]) -> Result<CheckpointJob> {
    ensure!(
        j.len() == 17 * 32 || j.len() == 18 * 32,
        "a checkpoint journal has 17 words (18 for LEZ v0.4.0's programs), this one {} bytes",
        j.len()
    );
    let w = |i: usize| &j[i * 32..(i + 1) * 32];
    ensure!(w(0) == checkpoint_domain(), "another domain");
    ensure!(w(2)[..12].iter().all(|b| *b == 0), "the vault word is not an address");
    let h = |i: usize| B256::from_slice(w(i));
    let u32w = |i: usize| -> Result<u32> { Ok(u32::try_from(word_u64(w(i))?)?) };
    let sunset = word_u64(w(11))?;
    ensure!(sunset <= 1, "sunset is not a bool");
    let prover = match j.len() / 32 {
        18 => {
            ensure!(w(17)[..12].iter().all(|b| *b == 0), "word 17, the checkpoint-fee recipient, is not an address");
            let p = Address::from_slice(&w(17)[12..]);
            ensure!(p != Address::ZERO, "word 17, the checkpoint-fee recipient, is zero");
            Some(p)
        }
        _ => None,
    };
    Ok(CheckpointJob {
        chain_id: word_u64(w(1))?,
        vault: Address::from_slice(&w(2)[12..]),
        cid: h(3),
        checkpoint: IRelayVault::Checkpoint {
            nMin: u32w(4)?,
            tMin: u32w(5)?,
            parentState: h(6),
            newState: h(7),
            burnRoot: h(8),
            burnCount: word_u64(w(9))?,
            importedLeafCount: word_u64(w(10))?,
            sunset: sunset == 1,
            echoNonce: h(12),
            tipId: word_u64(w(13))?,
            tipHash: h(14),
            n: u32w(15)?,
            t: u32w(16)?,
        },
        prover,
    })
}

/// Blocks per `eth_getLogs` request.
pub const LOG_CHUNK: u64 = 10_000;

/// Vault errors after which a job may succeed later (a root not final yet, a delay, a freeze, a cap), and
/// transport failures: the daemon keeps such a job in its inbox and retries it next round.
pub const TEMPORARY: [&str; 13] = [
    "BurnRootNotAccepted",
    "ReleaseDelayNotElapsed",
    "ReleasesAreFrozen",
    "TokenReleasesAreFrozen",
    "TokenReleaseCapExceeded",
    "GlobalReleaseCapExceeded",
    "CheckpointsAreFrozen",
    "error sending request",
    "timed out",
    "connection",
    // A transaction of the relayer's that may still be mined (relayerd's in-flight record).
    "in flight",
    // A price, not the job: a release that does not pay at today's gas price may at tomorrow's, and a fee estimate
    // above --max-fee-per-gas passes (relayerd's pricing; a second reviewer's M-3).
    "not profitable at the current gas price",
    "above --max-fee-per-gas",
];

/// What makes a failure final for the job: a check of the relayer's or the vault's refusing it (anything else, a
/// rate limit, a 5xx, a closed connection, a node behind, a body that is not JSON, is the endpoint's and is retried).
pub const FINAL: [&str; 9] = [
    "refused",
    "skipped:",
    "reverted",
    "not a relayer job",
    "not a release journal",
    "not a checkpoint journal",
    "not hex",
    "not a receipt",
    "would revert",
];

/// Whether a job that failed with `reason` should be retried rather than refused for good: a temporary vault error
/// ([`TEMPORARY`]), or any failure that is not a refusal ([`FINAL`]). A job kept by mistake is retried until
/// `--max-job-age`; a job refused by mistake would be lost, so the endpoint's failures never refuse one (R.06).
pub fn temporary(reason: &str) -> bool {
    TEMPORARY.iter().any(|t| reason.contains(t)) || !FINAL.iter().any(|t| reason.contains(t))
}

/// The relayer's own identity and its terms.
#[derive(Clone, Debug)]
pub struct Relayer {
    /// The vault it serves.
    pub vault: Address,
    /// Its Ethereum account (sender of every call; payee of the relay and checkpoint fees).
    pub me: Address,
    /// Submits releases whose proof pays no relay fee (off by default: a relayer is paid by the proof).
    pub accept_unpaid: bool,
}

/// What the vault's configuration says about a job, read once per round.
#[derive(Clone, Debug)]
pub struct VaultView {
    pub chain_id: u64,
    pub cid: B256,
    pub final_state: B256,
    pub now: u64,
    /// The block every read of the round is made at (`None`: the node's latest). The daemon pins a round to one
    /// block at or above its own last mined transaction's, so a node that answers from an older state now and
    /// then (a load balancer's lagging backend) cannot make it plan from before its own effects (R.06).
    pub block: Option<u64>,
}

impl Relayer {
    /// Reads the vault's chain, configuration, final state and the latest block's time.
    pub async fn view(&self, p: &DynProvider) -> Result<VaultView> {
        self.view_at(p, None).await
    }

    /// The same at block `at` (`None`: latest); the block must exist on the node.
    pub async fn view_at(&self, p: &DynProvider, at: Option<u64>) -> Result<VaultView> {
        let chain_id = eth::retry_rpc(|| p.get_chain_id()).await?;
        let cid = eth::view(p, self.vault, IVault::lezConfigIdCall {}, at).await?;
        let final_state = eth::view(p, self.vault, IRelayVault::finalStateCall {}, at).await?;
        let id = at.map_or(BlockId::latest(), BlockId::number);
        let now = eth::retry_rpc(|| p.get_block(id))
            .await?
            .map(|b| b.header.timestamp)
            .ok_or_else(|| anyhow!("the node has no block {at:?} yet (it is behind)"))?;
        Ok(VaultView { chain_id, cid, final_state, now, block: at })
    }

    /// Checks a release job (journal and seal from a holder who opts in) and builds the vault call.
    /// Refuses before sending what does not concern or does not pay this relayer; the vault's own
    /// checks run as an `eth_call` in [`Relayer::submit`].
    pub async fn plan_release(
        &self,
        p: &DynProvider,
        v: &VaultView,
        journal: &[u8],
        seal: Bytes,
    ) -> Result<(IVault::ReleaseRequest, Bytes)> {
        let j = ReleaseJournal::decode(journal).ok_or_else(|| anyhow!("not a release journal"))?;
        let vault = Address::from(j.vault);
        ensure!(vault == self.vault, "refused: the proof is for vault {vault}, this relayer serves {}", self.vault);
        ensure!(U256::from_be_bytes(j.chain_id) == U256::from(v.chain_id), "refused: the proof is for another chain");
        ensure!(B256::from(j.lez_config_id) == v.cid, "refused: the proof is for another LEZ configuration");
        let relayer = Address::from(j.relayer);
        let fee = U256::from_be_bytes(j.relay_fee);
        ensure!(
            relayer == self.me || relayer == Address::ZERO,
            "refused: the proof names relayer {relayer}; only it can be paid for this release (this relayer is {})",
            self.me
        );
        ensure!(!fee.is_zero() || self.accept_unpaid, "refused: the proof pays no relay fee");
        let nullifier = B256::from(j.nullifier);
        ensure!(
            !eth::view(p, self.vault, IVault::nullifierUsedCall { nullifier }, v.block).await?,
            "refused: NOut {nullifier} is already released"
        );
        let token = Address::from(j.token);
        let amount = U256::from_be_bytes(j.amount);
        let cfg = eth::view(p, self.vault, IVault::tokenConfigCall { token }, v.block).await?;
        let denom_index = cfg
            .denominations_
            .iter()
            .position(|d| *d == amount)
            .ok_or_else(|| anyhow!("refused: {amount} is not a registered denomination of {token}"))?;
        let request = IVault::ReleaseRequest {
            token,
            denomIndex: u8::try_from(denom_index)?,
            recipient: Address::from(j.recipient),
            relayer,
            relayFee: fee,
            burnRoot: B256::from(j.burn_root),
            nullifier,
        };
        Ok((request.clone(), eth::release_calldata(request, seal)))
    }

    /// Checks a checkpoint job against the vault: same chain, vault and configuration; built on the
    /// vault's final state; not already a candidate. Returns the `submitCandidate` calldata
    /// ([`CheckpointJob::submit_calldata`]: with the prover for an 18-word journal; a vault that is not
    /// FerrataVaultV040 refuses that call at the `eth_call` before sending, and FerrataVaultV040 a 17-word one).
    pub async fn plan_candidate(&self, p: &DynProvider, v: &VaultView, journal: &[u8], seal: Bytes) -> Result<Bytes> {
        let job = self.checkpoint_for(v, journal)?;
        let c = &job.checkpoint;
        let cand = eth::view(p, self.vault, IRelayVault::candidatesCall { newState: c.newState }, v.block).await?;
        ensure!(cand.submittedAt.is_zero(), "skipped: {} is already a candidate", c.newState);
        Ok(job.submit_calldata(seal))
    }

    /// A checkpoint journal of this vault, chain and configuration, built on the vault's final state.
    fn checkpoint_for(&self, v: &VaultView, journal: &[u8]) -> Result<CheckpointJob> {
        let job = checkpoint_from_journal(journal)?;
        ensure!(job.vault == self.vault, "refused: the checkpoint is for vault {}", job.vault);
        ensure!(job.chain_id == v.chain_id, "refused: the checkpoint is for chain {}", job.chain_id);
        ensure!(job.cid == v.cid, "refused: the checkpoint is for another LEZ configuration");
        let c = &job.checkpoint;
        ensure!(c.newState != v.final_state, "skipped: {} is already final", c.newState);
        ensure!(
            c.parentState == v.final_state,
            "refused: built on {}, the vault's final state is {} (stale)",
            c.parentState,
            v.final_state
        );
        Ok(job)
    }

    /// Rule (A)'s second proof, which echoes beacon `index`: checks what the vault's `finalize` checks before its
    /// verifier, so that nothing is proven for a finalisation it would refuse: a live candidate with this very journal
    /// but the nonce, and a beacon with the journal's nonce, recorded at least the candidate's wait after it. Returns the
    /// `finalize` calldata.
    pub async fn plan_finalisation(
        &self,
        p: &DynProvider,
        v: &VaultView,
        journal: &[u8],
        index: u64,
        seal: Bytes,
    ) -> Result<Bytes> {
        let job = self.checkpoint_for(v, journal)?;
        let c = job.checkpoint;
        ensure!(!c.echoNonce.is_zero(), "refused: the journal echoes no beacon (rule (A)'s second proof does)");
        let cand = eth::view(p, self.vault, IRelayVault::candidatesCall { newState: c.newState }, v.block).await?;
        ensure!(!cand.submittedAt.is_zero(), "refused: {} is not a candidate", c.newState);
        let first = IRelayVault::Checkpoint { echoNonce: B256::ZERO, ..c.clone() };
        ensure!(
            candidate_digest_matches(v.chain_id, self.vault, v.cid, &first, cand.prover, cand.journalDigest),
            "refused: the candidate {} on the vault has another journal",
            c.newState
        );
        let count = eth::view(p, self.vault, IRelayVault::beaconCountCall {}, v.block).await?;
        ensure!(U256::from(index) < count, "refused: the vault has {count} beacons, none numbered {index}");
        let b = eth::view(p, self.vault, IRelayVault::beaconsCall { index: U256::from(index) }, v.block).await?;
        ensure!(b.nonce == c.echoNonce, "refused: the journal does not echo beacon {index}");
        let turn = eth::view(p, self.vault, IRelayVault::turnSecondsCall {}, v.block).await?;
        let ready_at = candidate_ready_at(cand.submittedAt.to(), cand.deltaAtSubmit, cand.t, turn.saturating_to());
        ensure!(
            b.timestamp >= U256::from(ready_at),
            "refused: beacon {index} was recorded at {}, before the candidate's wait was over ({ready_at})",
            b.timestamp
        );
        Ok(IRelayVault::finalizeCall { beaconIndex: U256::from(index), c, seal }.abi_encode().into())
    }

    /// The vault's first beacon recorded at or after `ready_at` (its index and nonce), read from the newest one back.
    pub async fn beacon_after(&self, p: &DynProvider, ready_at: u64, at: Option<u64>) -> Result<Option<(u64, B256)>> {
        let count: u64 = eth::view(p, self.vault, IRelayVault::beaconCountCall {}, at).await?.saturating_to();
        let mut found = None;
        for i in (0..count).rev() {
            let b = eth::view(p, self.vault, IRelayVault::beaconsCall { index: U256::from(i) }, at).await?;
            if b.timestamp < U256::from(ready_at) {
                break;
            }
            found = Some((i, b.nonce));
        }
        Ok(found)
    }

    /// Live candidates on the vault (any submitter's), rebuilt from their `CandidateSubmitted` events
    /// and the vault's committee floors, each checked against the journal digest the vault stored.
    pub async fn candidates(&self, p: &DynProvider, from_block: u64) -> Result<Vec<(IRelayVault::Checkpoint, u64)>> {
        self.candidates_at(p, from_block, None).await
    }

    /// The same, read at block `at` (`None`: latest).
    pub async fn candidates_at(
        &self,
        p: &DynProvider,
        from_block: u64,
        at: Option<u64>,
    ) -> Result<Vec<(IRelayVault::Checkpoint, u64)>> {
        // In ranges of LOG_CHUNK blocks: public endpoints limit the range of one eth_getLogs.
        let latest = match at {
            Some(b) => b,
            None => p.get_block_number().await?,
        };
        let mut logs = Vec::new();
        let mut start = from_block;
        while start <= latest {
            let end = (start + LOG_CHUNK - 1).min(latest);
            let filter = Filter::new()
                .address(self.vault)
                .event_signature(IRelayVault::CandidateSubmitted::SIGNATURE_HASH)
                .from_block(start)
                .to_block(end);
            logs.extend(eth::retry_rpc(|| p.get_logs(&filter)).await.with_context(|| format!("eth_getLogs {start}..{end}"))?);
            start = end + 1;
        }
        let n_min = eth::view(p, self.vault, IRelayVault::nMinCall {}, at).await?;
        let t_min = eth::view(p, self.vault, IRelayVault::tMinCall {}, at).await?;
        let turn = eth::view(p, self.vault, IRelayVault::turnSecondsCall {}, at).await?;
        let chain_id = eth::retry_rpc(|| p.get_chain_id()).await?;
        let cid = eth::view(p, self.vault, IVault::lezConfigIdCall {}, at).await?;
        let mut out = Vec::new();
        let mut seen = BTreeSet::new();
        for log in logs.iter().rev() {
            let e = log
                .log_decode::<IRelayVault::CandidateSubmitted>()
                .map_err(|e| anyhow!("a CandidateSubmitted log does not decode: {e}"))?
                .inner
                .data;
            if !seen.insert(e.newState) {
                continue;
            }
            let c = IRelayVault::Checkpoint {
                nMin: n_min,
                tMin: t_min,
                parentState: e.parentState,
                newState: e.newState,
                burnRoot: e.burnRoot,
                burnCount: e.burnCount,
                importedLeafCount: e.importedLeafCount,
                sunset: e.sunset,
                echoNonce: B256::ZERO,
                tipId: e.tipId,
                tipHash: e.tipHash,
                n: e.n,
                t: e.t,
            };
            let cand = eth::view(p, self.vault, IRelayVault::candidatesCall { newState: c.newState }, at).await?;
            if cand.submittedAt.is_zero() {
                continue; // finalised, cancelled or replaced
            }
            if !candidate_digest_matches(chain_id, self.vault, cid, &c, cand.prover, cand.journalDigest) {
                continue; // a stale candidate's event; the live one is another submission
            }
            let ready_at = candidate_ready_at(cand.submittedAt.to(), cand.deltaAtSubmit, cand.t, turn.saturating_to());
            out.push((c, ready_at));
        }
        Ok(out)
    }

    /// Sends `input` to the vault from this relayer, after an `eth_call` (a refusal is reported with
    /// the vault's error, nothing signed).
    pub async fn submit(&self, p: &DynProvider, expected_chain_id: u64, input: Bytes) -> Result<TransactionReceipt> {
        eth::send(p, expected_chain_id, self.me, self.vault, input, U256::ZERO, 1).await
    }
}

/// When a candidate's wait is over, as the vault counts it (`_wait`): submission, the delta in force then, and
/// (t - 1) turns of the committee (`turnSeconds`, 0 under rule (B)).
pub fn candidate_ready_at(submitted_at: u64, delta: u32, t: u32, turn_seconds: u64) -> u64 {
    submitted_at
        .saturating_add(u64::from(delta))
        .saturating_add(u64::from(t.saturating_sub(1)).saturating_mul(turn_seconds))
}

/// Whether `stored`, the journal digest a vault stored for a candidate, is that of the checkpoint `c` rebuilt from its
/// event: FerrataVault stores the digest of the 17 words, FerrataVaultV040 that of the 18 words with the prover it
/// stored beside it (`prover`, internal review F-1). Either matches; the two preimages differ in length, so neither
/// can stand for the other.
pub fn candidate_digest_matches(
    chain_id: u64,
    vault: Address,
    cid: B256,
    c: &IRelayVault::Checkpoint,
    prover: Address,
    stored: B256,
) -> bool {
    let journal = checkpoint_journal(chain_id, vault, cid, c);
    let v040 = [journal.as_slice(), &prover_word(prover)].concat();
    B256::from(sha256(&journal)) == stored || B256::from(sha256(&v040)) == stored
}

/// The burn watch: whether the relayer should ask its checkpoint prover for a checkpoint. It should when
/// LEZ has published more burns (`lez_burns`, from the bridge program's `Burn` calls of this configuration)
/// than the newest accepted burn root covers, and no candidate is live. Returns (burns, accepted count).
pub fn checkpoint_needed(lez_burns: u64, accepted: &[(B256, u64)], live_candidates: usize) -> Option<(u64, u64)> {
    let covered = accepted.iter().map(|(_, n)| *n).max().unwrap_or(0);
    (lez_burns > covered && live_candidates == 0).then_some((lez_burns, covered))
}

/// Wraps a holder's succinct release receipt into the seal the vault's verifier takes ([`wrap_receipt`]).
pub fn wrap_release(
    receipt: &risc0_zkvm::Receipt,
    release_image: [u8; 32],
    wrap_command: &Path,
    work: &Path,
) -> Result<Vec<u8>> {
    wrap_receipt(receipt, release_image, "release", None, wrap_command, work)
}

/// Wraps a succinct receipt of the vault's `what` program ("release", "checkpoint"; `image` its image id) into the seal
/// the vault's verifier takes (bridge.md §12.3: any relayer can wrap, and learns only what the vault call publishes):
/// identity_p254 through r0vm (`r0vm`, or the one RISC Zero's client finds), then RISC Zero's Groth16 prover image
/// through `wrap_command <input.json> <proof.json>` (Docker on x86, or a remote prover), then the Groth16 receipt as
/// risc0's `succinct_to_groth16` builds it, verified against `image` before it is used. Returns `selector ‖ seal`.
pub fn wrap_receipt(
    receipt: &risc0_zkvm::Receipt,
    image: [u8; 32],
    what: &str,
    r0vm: Option<&Path>,
    wrap_command: &Path,
    work: &Path,
) -> Result<Vec<u8>> {
    use risc0_zkvm::sha::{Digest, Digestible as _};
    use risc0_zkvm::{
        ApiClient, Asset, AssetRequest, Groth16Receipt, Groth16ReceiptVerifierParameters, InnerReceipt, ProverOpts,
        Receipt,
    };
    let id = Digest::from_bytes(image);
    receipt.verify(id).map_err(|e| anyhow!("refused: the receipt does not verify against the {what} image: {e}"))?;
    let succinct = receipt.inner.succinct().map_err(|e| anyhow!("refused: not a succinct receipt: {e}"))?;
    let (input, proof) = (work.join("input.json"), work.join("proof.json"));
    let params = Groth16ReceiptVerifierParameters::default().digest();
    let finish = |proof_json: &str| -> Result<Vec<u8>> {
        let pj: risc0_groth16::ProofJson = serde_json::from_str(proof_json)?;
        let seal: risc0_groth16::Seal = pj.try_into().map_err(|e| anyhow!("proof.json: {e:?}"))?;
        let groth16 = Groth16Receipt::new(seal.to_vec(), succinct.claim.clone(), params);
        let wrapped = Receipt::new(InnerReceipt::Groth16(groth16), receipt.journal.bytes.clone());
        wrapped.verify(id).map_err(|e| anyhow!("the wrapped receipt does not verify: {e}"))?;
        Ok([&params.as_bytes()[..4], seal.to_vec().as_slice()].concat())
    };
    // A seal wrapped before a restart (the daemon killed between the wrap and the release) is used again once it
    // verifies: the wrap is not done twice (R.06).
    if let Some(seal) = std::fs::read_to_string(&proof).ok().and_then(|t| finish(&t).ok()) {
        return Ok(seal);
    }
    let asset = Asset::Inline(bincode::serialize(succinct)?.into());
    let client = r0vm.map_or_else(ApiClient::from_env, ApiClient::new_sub_process);
    let p254 = client
        .map_err(|e| anyhow!("r0vm: {e}"))?
        .identity_p254(&ProverOpts::succinct(), asset, AssetRequest::Inline)
        .map_err(|e| anyhow!("identity_p254: {e}"))?;
    let seal_bytes = p254.get_seal_bytes();
    std::fs::create_dir_all(work)?;
    std::fs::write(&input, risc0_groth16::prove::to_json(&seal_bytes).map_err(|e| anyhow!("input.json: {e}"))?)?;
    let status = std::process::Command::new(wrap_command)
        .arg(&input)
        .arg(&proof)
        .status()
        .with_context(|| format!("running {}", wrap_command.display()))?;
    ensure!(status.success(), "the Groth16 prover failed ({status})");
    finish(&std::fs::read_to_string(&proof)?)
}

/// What a `Release` event paid this relayer (the relay fee), if it is the payee.
pub fn relay_fee_paid(receipt: &TransactionReceipt, me: Address) -> Option<(Address, U256)> {
    receipt.inner.logs().iter().find_map(|log| {
        let e = log.log_decode::<IVault::Release>().ok()?.inner.data;
        (e.relayer == me).then_some((e.token, e.relayFee))
    })
}

// ---- the gas drop --------------------------------------------------------------------------------

/// One drop per `N`, kept on disk across restarts (the relayer's own record; the bridge program's
/// nullifier accounts say which `N` are claimed).
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct DropBook {
    /// `N` (hex) -> the drop.
    pub drops: BTreeMap<String, DropRecord>,
}

fn settled_by_default() -> bool {
    true
}

/// A drop: recorded before its credit is sent, settled once LEZ shows the credit applied ([`drop_step`]).
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct DropRecord {
    pub one_time_address: String,
    pub amount: u128,
    pub at: u64,
    /// The credit's last transaction (hex); `pending` while LEZ's wallet has not answered its send, `send failed: …`
    /// when it failed (sent again after `--drop-wait`), `failed: …` in books written before the journal.
    pub tx: String,
    /// The private nonce (decimal) of the relayer's drop account before this drop's first credit. The drop account
    /// spends only for drops, one drop at a time, and every credit of this drop is built on exactly that state
    /// ([`Credit::credit_on`]: after its own sync, a credit finds the account moved and sends nothing): the credit is
    /// applied once the account's nonce has moved, and of two credits built on the same state LEZ applies at most one
    /// (the second spends a nullifier the first spent). `None`: a book written before the journal.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub from_nonce: Option<String>,
    /// Applied on LEZ, or given up (the deposit claimed without it, `--drop-max-sends` credits sent, or past
    /// `--max-job-age`, with nothing applied): nothing more is sent for this `N`. Books written before the journal hold settled drops only.
    #[serde(default = "settled_by_default")]
    pub settled: bool,
    /// Credits sent for this `N` (the first, and each one sent again after `--drop-wait`).
    #[serde(default)]
    pub sends: u32,
    /// When the last credit was sent (Unix seconds).
    #[serde(default)]
    pub sent_at: u64,
    /// Every credit transaction LEZ's wallet answered for this drop on its recorded state, in order: what tells this
    /// drop's credit from another's when the drop account moves ([`drop_step`]).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub txs: Vec<String>,
}

impl DropRecord {
    /// This drop's credit transactions LEZ's wallet answered (a book written before `txs`: its last one, `tx`, when it
    /// names one).
    fn credit_txs(&self) -> Vec<String> {
        if !self.txs.is_empty() {
            return self.txs.clone();
        }
        let last = self.tx.rsplit_once("last: ").map_or(self.tx.as_str(), |(_, t)| t);
        if last.is_empty() || last == "pending" || last.contains(char::is_whitespace) {
            Vec::new()
        } else {
            vec![last.to_string()]
        }
    }

    /// Whether a credit of this drop may be out with its transaction never learnt: a send that did not answer, a kill
    /// inside it, a send that failed after it may have left.
    fn unanswered_sends(&self) -> bool {
        self.sends as usize > self.credit_txs().len()
    }
}

impl DropBook {
    /// Reads the book at `path` (empty if there is none).
    pub fn load(path: &Path) -> Result<Self> {
        match std::fs::read(path) {
            Ok(bytes) => serde_json::from_slice(&bytes).with_context(|| format!("reading {}", path.display())),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Self::default()),
            Err(e) => Err(e.into()),
        }
    }

    /// Writes the book to `path` (via a temporary file beside it).
    pub fn save(&self, path: &Path) -> Result<()> {
        use std::io::Write as _;
        let tmp = path.with_extension("tmp");
        let mut f = std::fs::File::create(&tmp)?;
        f.write_all(&serde_json::to_vec_pretty(self)?)?;
        f.sync_all()?;
        std::fs::rename(&tmp, path)?;
        Ok(())
    }

    /// Whether `n` had its drop.
    pub fn contains(&self, n: &Hash) -> bool {
        self.drops.contains_key(&hx(n))
    }

    /// The drop in flight (recorded, not settled), if any: at most one at a time.
    pub fn in_flight(&self) -> Option<(&String, &DropRecord)> {
        self.drops.iter().find(|(_, r)| !r.settled)
    }

    /// Records the drop for `n`.
    pub fn record(&mut self, n: &Hash, r: DropRecord) {
        self.drops.insert(hx(n), r);
    }
}

/// Why a gas-drop request is refused.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum DropRefusal {
    /// The receipt does not verify against the gas-drop image id (fake receipts verify only in
    /// RISC Zero's dev mode).
    BadReceipt(String),
    /// The journal is not a gas-drop journal.
    NotGasDrop,
    /// The receipt is bound to another relayer: replaying it here is refused.
    OtherRelayer,
    /// The receipt is for another chain or vault.
    OtherConfiguration,
    /// The root is not one LEZ imported for this configuration.
    RootNotImported,
    /// The deposit is claimed: no drop for it.
    AlreadyClaimed,
    /// This relayer already sent the drop for this `N`.
    AlreadyDropped,
    /// The one-time account's public keys do not derive the receipt's one-time address: the sealed
    /// credit would go to another account than the one the receipt binds.
    KeysMismatch,
}

impl std::fmt::Display for DropRefusal {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let text = match self {
            DropRefusal::BadReceipt(e) => return write!(f, "refused: the receipt does not verify ({e})"),
            DropRefusal::NotGasDrop => "refused: not a gas-drop journal",
            DropRefusal::OtherRelayer => "refused: the receipt is bound to another relayer",
            DropRefusal::OtherConfiguration => "refused: the receipt is for another chain or vault",
            DropRefusal::RootNotImported => "refused: the root is not an imported root of this configuration",
            DropRefusal::AlreadyClaimed => "refused: the deposit with this N is already claimed",
            DropRefusal::AlreadyDropped => "refused: this N already had its drop",
            DropRefusal::KeysMismatch => {
                "refused: the one-time account's public keys do not derive the receipt's one-time address"
            }
        };
        f.write_str(text)
    }
}

/// What a relayer checks a gas-drop receipt against.
#[derive(Clone, Copy)]
pub struct DropContext<'a> {
    /// The gas-drop guest's image id.
    pub image_id: [u8; 32],
    /// This relayer's LEZ account id (the one the receipt must name).
    pub me: Hash,
    /// The configuration's chain id (32-byte big-endian) and vault.
    pub chain_id: [u8; 32],
    pub vault: [u8; 20],
    /// Roots LEZ imported for this configuration.
    pub imported_roots: &'a HashSet<Hash>,
}

/// The roots of the vault's deposit tree at each imported leaf count (`counts`, from the bridge
/// program's `ImportRoot` calls), from the verified deposit list.
pub fn imported_roots(deposits: &[VaultDeposit], counts: &[u64]) -> Result<HashSet<Hash>> {
    let wanted: BTreeSet<u64> = counts.iter().copied().collect();
    let mut tree = IncrementalTree::new();
    let mut roots = HashSet::new();
    if wanted.contains(&0) {
        roots.insert(tree.root());
    }
    for d in deposits {
        let leaf = deposit_leaf(d.leaf_index, &d.depositor, &d.token, &d.amount, &d.commitment);
        let n = tree.append(leaf).map_err(|_| anyhow!("deposit tree full"))? + 1;
        if wanted.contains(&n) {
            roots.insert(tree.root());
        }
    }
    Ok(roots)
}

/// The receipt's own checks (JSON, as `risc0_zkvm::Receipt` serialises): it verifies against the gas-drop image id,
/// names this relayer and this configuration, under a root LEZ imported. Not the book or the claims ([`check_gas_drop`]).
pub fn check_gas_drop_receipt(
    receipt_json: &[u8],
    ctx: &DropContext<'_>,
) -> std::result::Result<GasDropJournal, DropRefusal> {
    let j = check_gas_drop_receipt_offline(receipt_json, ctx)?;
    if !ctx.imported_roots.contains(&j.root) {
        return Err(DropRefusal::RootNotImported);
    }
    Ok(j)
}

/// [`check_gas_drop_receipt`] without the imported roots (`ctx.imported_roots` is not read): what a network's gateway
/// checks before a job counts against its caps, reading neither Ethereum nor the zone's history. The receipt verifies
/// against the gas-drop image id (a dev-mode receipt only where the verifier itself runs in dev mode) and its journal is
/// a gas-drop journal naming this relayer, chain and vault.
pub fn check_gas_drop_receipt_offline(
    receipt_json: &[u8],
    ctx: &DropContext<'_>,
) -> std::result::Result<GasDropJournal, DropRefusal> {
    let receipt: risc0_zkvm::Receipt =
        serde_json::from_slice(receipt_json).map_err(|e| DropRefusal::BadReceipt(format!("not a receipt: {e}")))?;
    receipt
        .verify(risc0_zkvm::sha::Digest::from_bytes(ctx.image_id))
        .map_err(|e| DropRefusal::BadReceipt(e.to_string()))?;
    let j = GasDropJournal::decode(&receipt.journal.bytes).ok_or(DropRefusal::NotGasDrop)?;
    if j.relayer != ctx.me {
        return Err(DropRefusal::OtherRelayer);
    }
    if j.chain_id != ctx.chain_id || j.vault != ctx.vault {
        return Err(DropRefusal::OtherConfiguration);
    }
    Ok(j)
}

/// A gas-drop job as a gateway is handed it (`{"kind": "gas-drop", "receipt", "oneTimeNpk", "oneTimeVpk"}`, [`Job`]):
/// its receipt checked offline ([`check_gas_drop_receipt_offline`]) and its one-time keys deriving the receipt's one-time
/// address (the relayer seals its credit to them). `ferrata-gasdrop check-job` runs it for the test network's gateway.
pub fn check_drop_job(job_json: &[u8], ctx: &DropContext<'_>) -> std::result::Result<GasDropJournal, DropRefusal> {
    let job: Job = serde_json::from_slice(job_json)
        .map_err(|e| DropRefusal::BadReceipt(format!("not a relayer job: {e}")))?;
    let Job::GasDrop { receipt, one_time_npk, one_time_vpk } = job else {
        return Err(DropRefusal::NotGasDrop);
    };
    let keys = OneTimeKeys::from_hex(&one_time_npk, &one_time_vpk).map_err(|_| DropRefusal::KeysMismatch)?;
    let receipt = serde_json::to_vec(&receipt).map_err(|e| DropRefusal::BadReceipt(e.to_string()))?;
    let j = check_gas_drop_receipt_offline(&receipt, ctx)?;
    if keys.account_id().map_err(|_| DropRefusal::KeysMismatch)? != j.one_time_address {
        return Err(DropRefusal::KeysMismatch);
    }
    Ok(j)
}

/// Checks a gas-drop receipt (JSON, as `risc0_zkvm::Receipt` serialises). Returns its journal if the
/// relayer should send the drop; `claimed` says whether the bridge program recorded `N`.
pub fn check_gas_drop(
    receipt_json: &[u8],
    ctx: &DropContext<'_>,
    claimed: impl Fn(&Hash) -> bool,
    book: &DropBook,
) -> std::result::Result<GasDropJournal, DropRefusal> {
    let j = check_gas_drop_receipt(receipt_json, ctx)?;
    if claimed(&j.nullifier) {
        return Err(DropRefusal::AlreadyClaimed);
    }
    if book.contains(&j.nullifier) {
        return Err(DropRefusal::AlreadyDropped);
    }
    Ok(j)
}

/// The public keys of a gas drop's one-time private account, which the claimant hands over with the
/// receipt: the relayer seals its credit to them, and they must derive the receipt's one-time address.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OneTimeKeys {
    /// The nullifier public key.
    pub npk: Hash,
    /// The viewing public key (its bytes as LEZ serialises it).
    pub vpk: Vec<u8>,
}

impl OneTimeKeys {
    /// From the job's hex fields.
    pub fn from_hex(npk: &str, vpk: &str) -> Result<Self> {
        Ok(Self { npk: crate::h32(npk)?, vpk: unhex(vpk)? })
    }

    /// The private account (LEZ's regular kind) these keys derive. A viewing key that does not decode is the job's
    /// fault: refused, not retried.
    pub fn account_id(&self) -> Result<Hash> {
        let vpk = lee_core::encryption::ViewingPublicKey::from_bytes(self.vpk.clone())
            .map_err(|e| anyhow!("refused: the one-time account's viewing key does not decode: {e:?}"))?;
        let id = lee::AccountId::for_private_account(
            &lee_core::NullifierPublicKey(self.npk),
            &vpk,
            &lee_core::PrivateAccountKind::Regular,
        );
        Ok(*id.value())
    }
}

/// What [`Credit::credit_on`] did.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Built {
    /// Built on the state asked for and sent: the transaction (hex).
    Sent(String),
    /// Nothing built or sent: after the zone's own sync the drop account is no longer at the state asked for (its
    /// nonce now): a credit built on that state was applied meanwhile.
    Moved(u128),
}

/// Sends the native credit of a gas drop.
#[allow(async_fn_in_trait)]
pub trait Credit {
    /// Credits `amount` native LEZ to the one-time account `to` (whose public keys are `keys`, when the
    /// request carries them) from the relayer's account; returns the transaction (hex).
    async fn credit(&mut self, to: Hash, keys: Option<&OneTimeKeys>, amount: u128) -> Result<String>;
    /// The private nonce of the account the credits come from, as the zone holds it now (after a sync): it moves
    /// when a credit of the relayer's is applied ([`DropRecord::from_nonce`]). `None`: no such account here (the
    /// journaled drop, [`drop_step`], is not available).
    async fn drop_nonce(&mut self) -> Result<Option<u128>> {
        Ok(None)
    }
    /// The credit of a journaled drop ([`drop_step`]), built only on the drop account's state `on` (its nonce as the
    /// drop's record holds it): the zone syncs, and a drop account no longer at `on` sends nothing ([`Built::Moved`]);
    /// otherwise the credit is built on exactly that synced state, so every credit of the drop spends the same
    /// nullifier and LEZ applies at most one of them, whenever each lands. Zones without a drop account refuse.
    async fn credit_on(&mut self, to: Hash, keys: &OneTimeKeys, amount: u128, on: u128) -> Result<Built> {
        let _ = (to, keys, amount, on);
        bail!("refused: this zone builds no journaled gas drop (no drop account)")
    }
    /// Where the credit transaction `tx` (as [`Credit::credit_on`] answered it) stands on LEZ: `Some(true)` in a block
    /// and applied, `Some(false)` in a block and reverted, `None` in no block (not yet, or never: a credit built on a
    /// state another credit spent is not taken). What a journaled drop is settled from ([`drop_step`]); a zone that
    /// cannot tell answers an error, and no drop is booked applied on it.
    async fn credit_fate(&mut self, tx: &str) -> Result<Option<bool>> {
        let _ = tx;
        bail!("this zone cannot tell which credit transaction applied")
    }
}

/// A sequencer endpoint through LEZ's wallet: one native transfer from the relayer's private account,
/// sealed to the one-time private account (`seal_destination` with its public keys), left pending for
/// the claim, which sweeps it into its fee payer in the same proof (bridge.md §6; as LEZ v0.4.0-rc3's run,
/// `lez/crown/driver/src/gasdrop.rs`). A public transfer would not do: no private claim can sweep it.
#[cfg(feature = "lez-wallet")]
impl Credit for crate::lez::Sequencer {
    async fn credit(&mut self, to: Hash, keys: Option<&OneTimeKeys>, amount: u128) -> Result<String> {
        match self.sealed_credit(to, keys, amount, None).await? {
            Built::Sent(tx) => Ok(tx),
            Built::Moved(n) => bail!("the sealed credit was not sent: the drop account moved (nonce {n})"),
        }
    }

    async fn drop_nonce(&mut self) -> Result<Option<u128>> {
        let from = self
            .drop_from
            .ok_or_else(|| anyhow!("no private LEZ account of this relayer to send gas drops from"))?;
        // LEZ's wallet changes its private accounts only from what a sync finds applied, never when it sends.
        self.sync_wallet().await.map_err(|e| anyhow!("syncing the relayer's LEZ wallet: {e}"))?;
        self.synced = true;
        let account = self
            .wallet
            .get_account_private(from)
            .ok_or_else(|| anyhow!("LEZ's wallet does not hold the relayer's drop account {from}"))?;
        Ok(Some(account.nonce.0))
    }

    async fn credit_on(&mut self, to: Hash, keys: &OneTimeKeys, amount: u128, on: u128) -> Result<Built> {
        self.sealed_credit(to, Some(keys), amount, Some(on)).await
    }

    async fn credit_fate(&mut self, tx: &str) -> Result<Option<bool>> {
        use wallet::WalletSequencerClient as _;
        let hash: common::HashType = tx.parse().map_err(|e| anyhow!("{tx:?} is no LEZ transaction hash: {e}"))?;
        let client = self.wallet.client();
        let Some((_, block_id)) =
            client.get_transaction(hash).await.map_err(|e| anyhow!("getTransaction {tx}: {e}"))?
        else {
            return Ok(None);
        };
        let block =
            client.get_block(block_id).await.map_err(|e| anyhow!("getBlock {block_id}: {e}"))?.ok_or_else(|| {
                anyhow!("getBlock {block_id}: no such block, though getTransaction places {tx} in it")
            })?;
        let at = block
            .body
            .transactions
            .iter()
            .position(|t| t.hash() == hash)
            .ok_or_else(|| anyhow!("block {block_id} does not hold {tx}, though getTransaction places it there"))?;
        Ok(Some(!block.body.is_reverted(at)))
    }
}

#[cfg(feature = "lez-wallet")]
impl crate::lez::Sequencer {
    /// The sealed credit ([`Credit`] for a sequencer); with `on`, built only on that state of the drop account.
    async fn sealed_credit(
        &mut self,
        to: Hash,
        keys: Option<&OneTimeKeys>,
        amount: u128,
        on: Option<u128>,
    ) -> Result<Built> {
        use lee::privacy_preserving_transaction::circuit::ProgramCatalog;
        use lee_core::native_token::{self, NATIVE_TOKEN_PROGRAM_ID};
        use wallet::AccountIdentity;
        let keys = keys.ok_or_else(|| {
            anyhow!("refused: no public keys of the one-time account (oneTimeNpk, oneTimeVpk): the credit is sealed to that private account")
        })?;
        ensure!(keys.account_id()? == to, "{}", DropRefusal::KeysMismatch);
        let from = self
            .drop_from
            .ok_or_else(|| anyhow!("no private LEZ account of this relayer to send gas drops from"))?;
        let npk = lee_core::NullifierPublicKey(keys.npk);
        let vpk = lee_core::encryption::ViewingPublicKey::from_bytes(keys.vpk.clone())
            .map_err(|e| anyhow!("refused: the one-time account's viewing key does not decode: {e:?}"))?;
        // The relayer's own notes and pending credits, as the zone holds them now. LEZ's wallet builds from its
        // storage as of this sync (`send_tx_with_pre_check` takes `&self`): the credit below is built on exactly the
        // state checked here, whatever lands at the sequencer meanwhile.
        self.sync_wallet().await.map_err(|e| anyhow!("syncing the relayer's LEZ wallet: {e}"))?;
        if let Some(on) = on {
            let now = self
                .wallet
                .get_account_private(from)
                .ok_or_else(|| anyhow!("LEZ's wallet does not hold the relayer's drop account {from}"))?
                .nonce
                .0;
            if now != on {
                self.synced = true;
                return Ok(Built::Moved(now));
            }
        }
        let recipient = AccountIdentity::PrivateForeign { npk, vpk, kind: lee_core::PrivateAccountKind::Regular };
        let (_, mut delivery) = self
            .wallet
            .seal_destination(recipient.select_program_actor_state(NATIVE_TOKEN_PROGRAM_ID))
            .map_err(|e| anyhow!("sealing the credit to the one-time account: {e}"))?;
        // As LEZ's native transfer facade does for a credit left pending (program_facades/mod.rs).
        delivery.promotions.listed_only = true;
        let message = lee::program::Program::serialize_message(native_token::Message::Transfer {
            to: lee::AccountId::new(to),
            amount,
        })
        .map_err(|e| anyhow!("the transfer's message: {e:?}"))?;
        // Without NativeTokenTransfer's pre-check of the note balance: the send claims the relayer's pending
        // credits first (a freshly funded account holds only those).
        let sent = self
            .wallet
            .send_tx_with_pre_check(
                vec![AccountIdentity::PrivateOwned(from).balance()],
                0,
                message,
                &ProgramCatalog::default(),
                None,
                delivery,
                None,
                |_| Ok(()),
            )
            .await;
        self.synced = false;
        let (hash, _) = sent.map_err(|e| anyhow!("the sealed credit was not sent: {e}: {e:?}"))?;
        Ok(Built::Sent(hash.to_string()))
    }
}

/// The relayer's zone: a sequencer sends the credit; the devnet's zone (a stand-in) sends none.
impl Credit for crate::lez::Zone {
    async fn credit(&mut self, to: Hash, keys: Option<&OneTimeKeys>, amount: u128) -> Result<String> {
        match self {
            #[cfg(feature = "lez-wallet")]
            crate::lez::Zone::Sequencer(s) => s.credit(to, keys, amount).await,
            crate::lez::Zone::Devnet(_) | crate::lez::Zone::LezCore(_) => {
                let _ = (to, keys, amount);
                bail!("refused: gas drops need a sequencer and the relayer's LEZ wallet (--sequencer); the {} zone sends no native credit", self.kind())
            }
        }
    }

    async fn drop_nonce(&mut self) -> Result<Option<u128>> {
        match self {
            #[cfg(feature = "lez-wallet")]
            crate::lez::Zone::Sequencer(s) => s.drop_nonce().await,
            crate::lez::Zone::Devnet(_) | crate::lez::Zone::LezCore(_) => Ok(None),
        }
    }

    async fn credit_on(&mut self, to: Hash, keys: &OneTimeKeys, amount: u128, on: u128) -> Result<Built> {
        match self {
            #[cfg(feature = "lez-wallet")]
            crate::lez::Zone::Sequencer(s) => s.credit_on(to, keys, amount, on).await,
            crate::lez::Zone::Devnet(_) | crate::lez::Zone::LezCore(_) => {
                let _ = (to, keys, amount, on);
                bail!("refused: gas drops need a sequencer and the relayer's LEZ wallet (--sequencer); the {} zone sends no native credit", self.kind())
            }
        }
    }

    async fn credit_fate(&mut self, tx: &str) -> Result<Option<bool>> {
        match self {
            #[cfg(feature = "lez-wallet")]
            crate::lez::Zone::Sequencer(s) => s.credit_fate(tx).await,
            crate::lez::Zone::Devnet(_) | crate::lez::Zone::LezCore(_) => {
                let _ = tx;
                bail!("the {} zone sends no native credit (gas drops need a sequencer)", self.kind())
            }
        }
    }
}

/// Checks a gas-drop request and, if it passes, sends the credit and records it (one per `N`). `keys`,
/// the one-time account's public keys, must derive the receipt's one-time address (checked before the
/// drop is recorded).
#[allow(clippy::too_many_arguments)]
pub async fn gas_drop<C: Credit>(
    receipt_json: &[u8],
    keys: Option<&OneTimeKeys>,
    ctx: &DropContext<'_>,
    claimed: impl Fn(&Hash) -> bool,
    book: &mut DropBook,
    book_path: &Path,
    credit: &mut C,
    amount: u128,
    now: u64,
) -> Result<(GasDropJournal, String)> {
    let j = check_gas_drop(receipt_json, ctx, claimed, book).map_err(|r| anyhow!("{r}"))?;
    if let Some(k) = keys {
        if k.account_id()? != j.one_time_address {
            bail!("{}", DropRefusal::KeysMismatch);
        }
    }
    // Recorded before the credit is sent: a crash between the two cannot lead to a second drop for this N
    // after a restart. A credit that fails stays recorded as failed (it may have been sent); the operator
    // removes the entry only knowing it was not. (The relayer daemon resumes such drops instead: [`drop_step`].)
    let record = |tx: String| DropRecord {
        one_time_address: hx(&j.one_time_address),
        amount,
        at: now,
        tx,
        from_nonce: None,
        settled: true,
        sends: 1,
        sent_at: now,
        txs: Vec::new(),
    };
    book.record(&j.nullifier, record("pending".into()));
    book.save(book_path)?;
    match credit.credit(j.one_time_address, keys, amount).await {
        Ok(tx) => {
            book.record(&j.nullifier, record(tx.clone()));
            book.save(book_path)?;
            Ok((j, tx))
        }
        Err(e) => {
            book.record(&j.nullifier, record(format!("failed: {e:#}")));
            book.save(book_path)?;
            Err(e.context("the credit failed; recorded as failed"))
        }
    }
}

/// The daemon's terms for a journaled drop ([`drop_step`]).
#[derive(Clone, Copy, Debug)]
pub struct DropTerms {
    /// Native LEZ per drop.
    pub amount: u128,
    /// Now (Unix seconds).
    pub now: u64,
    /// Seconds a credit sent may stay unapplied before it is sent again (`--drop-wait`).
    pub drop_wait: u64,
    /// Credits sent for one drop at most (`--drop-max-sends`): a drop still not applied `--drop-wait` after the last
    /// of them is given up, so that a drop whose credit keeps failing does not hold every later drop back.
    pub max_sends: u32,
    /// How long the job has waited in the inbox, and how long it may (`--max-job-age`): a drop with nothing applied
    /// by then is given up.
    pub job_age: u64,
    pub max_job_age: u64,
}

/// Where a journaled drop stands after one [`drop_step`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum DropStep {
    /// The credit is applied on LEZ (the drop account's nonce moved past the record): the job is done. `resolved`:
    /// found applied in a later step than the one that sent it (after a lost answer, a restart, a kill, or while a
    /// credit was being sent again).
    Applied { tx: String, sends: u32, resolved: bool },
    /// Recorded and not applied yet (sent and waited for, its send failed, a kill left it unsent, or another drop
    /// is in flight): the job stays in the inbox ("in flight") and the next round takes the next step.
    InFlight { reason: String },
    /// Given up with nothing applied (the deposit claimed without it, `--drop-max-sends` credits sent, or the job
    /// past `--max-job-age`): settled, nothing more is sent for this `N`, and the job is refused.
    GivenUp { why: String, sends: u32 },
    /// The drop account moved off this drop's recorded state and no transaction says whose credit moved it (this
    /// drop's or a late one of a drop given up on the same state): not booked, the job kept (an alert), until a later
    /// step can tell or the job passes `--max-job-age`.
    Unattributed { reason: String },
}

/// One step of a gas drop with its journal (RFP-022 R.06: resumed after a failed or interrupted credit, never sent
/// twice to LEZ's effect). The receipt's checks first ([`check_gas_drop_receipt`]), then [`drop_step`].
#[allow(clippy::too_many_arguments)]
pub async fn gas_drop_step<C: Credit>(
    receipt_json: &[u8],
    keys: &OneTimeKeys,
    ctx: &DropContext<'_>,
    claimed: impl Fn(&Hash) -> bool,
    book: &mut DropBook,
    book_path: &Path,
    credit: &mut C,
    terms: &DropTerms,
) -> Result<(GasDropJournal, DropStep)> {
    let j = check_gas_drop_receipt(receipt_json, ctx).map_err(|r| anyhow!("{r}"))?;
    let step = drop_step(&j, keys, claimed, book, book_path, credit, terms).await?;
    Ok((j, step))
}

/// The state of the drop account a recorded drop's credits are built on ([`DropRecord::from_nonce`]).
fn recorded_state(r: &DropRecord, short: &str) -> Result<u128> {
    r.from_nonce.as_deref().and_then(|n| n.parse().ok()).ok_or_else(|| {
        anyhow!("refused: the gas drop for N {short}… has no recorded state of the drop account (a book written before the journal)")
    })
}

/// A drop settled with nothing applied.
fn give_up_drop(n: &Hash, mut r: DropRecord, why: String, book: &mut DropBook, book_path: &Path) -> Result<DropStep> {
    r.settled = true;
    r.tx = format!("given up, nothing applied ({why}); last: {}", r.tx);
    let sends = r.sends;
    book.record(n, r);
    book.save(book_path)?;
    Ok(DropStep::GivenUp { why, sends })
}

/// Whose credit moved the drop account off the state a drop's credits are built on ([`mover`]).
enum Mover {
    /// One of this drop's credits (its transaction).
    This(String),
    /// A late credit of the drop for `n` (hex), given up on the same state (its transaction).
    Earlier { n: String, tx: String },
    /// No transaction says: why.
    Unknown(String),
}

/// Whose credit moved the drop account off the state `r`'s credits are built on, from the credits' own transactions
/// ([`Credit::credit_fate`]): the nonce alone does not say, as a late credit of a drop given up on that same state moves
/// it just as this drop's own would (an independent review's M3: the next drop was then booked applied, its claimant
/// paid nothing). Only a credit built on that state could have moved the account off it: this drop's, or one of the
/// drops given up on it. When no known transaction applied, the credit that did is one whose transaction was never
/// learnt, told apart only when a single drop can have such a credit out.
async fn mover<C: Credit>(credit: &mut C, book: &DropBook, key: &str, r: &DropRecord) -> Result<Mover> {
    for tx in r.credit_txs() {
        if credit.credit_fate(&tx).await? == Some(true) {
            return Ok(Mover::This(tx));
        }
    }
    let earlier: Vec<(String, DropRecord)> = book
        .drops
        .iter()
        .filter(|(k, e)| k.as_str() != key && e.settled && e.from_nonce.is_some() && e.from_nonce == r.from_nonce)
        .map(|(k, e)| (k.clone(), e.clone()))
        .collect();
    for (n, e) in &earlier {
        for tx in e.credit_txs() {
            if credit.credit_fate(&tx).await? == Some(true) {
                return Ok(Mover::Earlier { n: n.clone(), tx });
            }
        }
    }
    let mut unanswered = earlier.iter().filter(|(_, e)| e.unanswered_sends()).map(|(n, _)| n.clone());
    Ok(match (r.unanswered_sends(), unanswered.next(), unanswered.next()) {
        (true, None, _) => Mover::This(r.tx.clone()),
        (false, Some(n), None) => Mover::Earlier { n, tx: "a credit whose transaction was never learnt".into() },
        _ => Mover::Unknown(
            "no credit of this drop, or of a drop given up on the same state, is known to have applied".into(),
        ),
    })
}

/// The drop account moved off the state `r`'s credits are built on (its nonce now `now`): settled from whose credit
/// moved it ([`mover`]). This drop's: applied. A late one of a drop given up on that state: booked to that drop (its
/// claimant got the gas), and this drop, every credit of which was built on the state that credit spent (none can apply
/// now), recorded again on the new state and sent there. Nobody's known: not booked ([`DropStep::Unattributed`]), and
/// given up only past `--max-job-age`. `resolved`: found in a later step than the one that sent the credit.
#[allow(clippy::too_many_arguments)]
async fn settle_moved<C: Credit>(
    n: &Hash,
    key: &str,
    mut r: DropRecord,
    now: u128,
    book: &mut DropBook,
    book_path: &Path,
    credit: &mut C,
    resolved: bool,
    t: &DropTerms,
) -> Result<DropStep> {
    let short = &key[..18.min(key.len())];
    match mover(credit, book, key, &r).await? {
        Mover::This(tx) => {
            r.settled = true;
            r.tx = tx.clone();
            let sends = r.sends;
            book.record(n, r);
            book.save(book_path)?;
            Ok(DropStep::Applied { tx, sends, resolved })
        }
        Mover::Earlier { n: earlier, tx } => {
            let e_short = earlier[..18.min(earlier.len())].to_string();
            if let Some(e) = book.drops.get_mut(&earlier) {
                e.tx = format!("applied late, after it was given up ({tx}); was: {}", e.tx);
            }
            r.from_nonce = Some(now.to_string());
            (r.sends, r.sent_at, r.txs) = (0, 0, Vec::new());
            r.tx = format!("not applied: the drop account moved on a late credit ({tx}) of the drop for N {e_short}…");
            book.record(n, r);
            book.save(book_path)?;
            Ok(DropStep::InFlight {
                reason: format!(
                    "the gas drop for N {short}… was not applied: the drop account moved on a late credit ({tx}) of the \
                     drop for N {e_short}…, given up earlier and now booked to it; sent on the new state (nonce {now}) \
                     next round"
                ),
            })
        }
        Mover::Unknown(why) if t.job_age >= t.max_job_age => {
            give_up_drop(n, r, format!("not attributable within --max-job-age: {why}"), book, book_path)
        }
        Mover::Unknown(why) => {
            book.record(n, r);
            book.save(book_path)?;
            Ok(DropStep::Unattributed {
                reason: format!(
                    "the gas drop for N {short}… is not booked: the drop account moved (nonce {now}) and {why}"
                ),
            })
        }
    }
}

/// The drop for `j` with its journal (the book, saved before every send):
/// - a new `N`: refused if claimed; waits while another drop is in flight (one at a time: the drop account's nonce
///   then speaks for this drop alone; a drop left in flight longer than `--max-job-age` and `--drop-wait` after its
///   record, its job gone, is settled first: applied if the account moved, else given up); else the drop account's
///   nonce is recorded, then the credit is sent;
/// - a recorded `N` not settled: the drop account's nonce moved since the record → applied (settled, done); not
///   moved → waited for until `--drop-wait` after the last send, then sent again, built only on the recorded state
///   ([`Credit::credit_on`]: a credit that lands while the next is being built is found, and nothing is sent), so of
///   all the credits sent LEZ applies at most one; the deposit claimed without it or `--drop-max-sends` credits sent
///   (each `--drop-wait` after the last send), or the job past `--max-job-age`, with nothing applied → given up;
/// - a settled `N`: refused (`AlreadyDropped`).
///
/// The drop account's nonce says that a credit applied, not whose: a credit of a drop given up that a sequencer still
/// holds and applies after the give-up moves the account as the next drop's own credit would (which LEZ then refuses:
/// the same state). Every move is therefore settled from the credits' own transactions ([`settle_moved`], an
/// independent review's M3): that late credit is booked to the drop given up, and the next drop is recorded again on
/// the new state and sent there; a move no transaction explains is not booked ([`DropStep::Unattributed`]). A give-up
/// still waits `--drop-wait` after the last send (past `--max-job-age`, not), so that a late credit is rarer.
///
/// Errors are refusals (final for the job) or the zone's failures (the job is retried; nothing is lost: the record
/// stays and the next step resolves it).
pub async fn drop_step<C: Credit>(
    j: &GasDropJournal,
    keys: &OneTimeKeys,
    claimed: impl Fn(&Hash) -> bool,
    book: &mut DropBook,
    book_path: &Path,
    credit: &mut C,
    t: &DropTerms,
) -> Result<DropStep> {
    if keys.account_id()? != j.one_time_address {
        bail!("{}", DropRefusal::KeysMismatch);
    }
    let key = hx(&j.nullifier);
    let short = &key[..18.min(key.len())];
    // The drop's last transaction and its number of sends before this step (none for a new N).
    let (mut r, before) = match book.drops.get(&key).cloned() {
        Some(r) if r.settled => bail!("{}", DropRefusal::AlreadyDropped),
        Some(mut r) => {
            let from = recorded_state(&r, short)?;
            let nonce = credit.drop_nonce().await?.ok_or_else(|| anyhow!("refused: this zone sends no gas drops"))?;
            if nonce != from {
                return settle_moved(&j.nullifier, &key, r, nonce, book, book_path, credit, true, t).await;
            }
            let since = t.now.saturating_sub(r.sent_at);
            let give_up = if t.job_age >= t.max_job_age {
                Some(format!("not applied within --max-job-age ({} s)", t.max_job_age))
            } else if since < t.drop_wait {
                None
            } else if claimed(&j.nullifier) {
                Some("the deposit was claimed without it".to_string())
            } else if r.sends >= t.max_sends {
                Some(format!("not applied {} s after the last of --drop-max-sends ({}) credits", t.drop_wait, t.max_sends))
            } else {
                None
            };
            if let Some(why) = give_up {
                return give_up_drop(&j.nullifier, r, why, book, book_path);
            }
            if since < t.drop_wait {
                return Ok(DropStep::InFlight {
                    reason: format!(
                        "the gas drop for N {short}… (send {}, {}) is not applied yet; sent again {} s after its last send unless LEZ shows it applied",
                        r.sends,
                        r.tx,
                        t.drop_wait
                    ),
                });
            }
            let before = (r.tx.clone(), r.sends);
            r.sends += 1;
            r.sent_at = t.now;
            r.tx = "pending".into();
            (r, before)
        }
        None => {
            if let Some((other, rec)) = book.in_flight().map(|(k, r)| (k.clone(), r.clone())) {
                let o = &other[..18.min(other.len())];
                if t.now.saturating_sub(rec.at) < t.max_job_age.saturating_add(t.drop_wait) {
                    return Ok(DropStep::InFlight {
                        reason: format!("the gas drop for N {o}… is in flight: one drop at a time"),
                    });
                }
                // Its job is gone (refused at --max-job-age while the zone failed): it would hold every later drop
                // back. Settled by the rule its own step would have applied.
                let from = recorded_state(&rec, o)?;
                let nonce =
                    credit.drop_nonce().await?.ok_or_else(|| anyhow!("refused: this zone sends no gas drops"))?;
                let mut done = rec;
                done.settled = true;
                if nonce == from {
                    done.tx = format!("given up, nothing applied (in flight past --max-job-age); last: {}", done.tx);
                }
                book.drops.insert(other, done);
                book.save(book_path)?;
            }
            if claimed(&j.nullifier) {
                bail!("{}", DropRefusal::AlreadyClaimed);
            }
            let nonce = credit.drop_nonce().await?.ok_or_else(|| anyhow!("refused: this zone sends no gas drops"))?;
            let r = DropRecord {
                one_time_address: hx(&j.one_time_address),
                amount: t.amount,
                at: t.now,
                tx: "pending".into(),
                from_nonce: Some(nonce.to_string()),
                settled: false,
                sends: 1,
                sent_at: t.now,
                txs: Vec::new(),
            };
            (r, (String::new(), 0))
        }
    };
    let on = recorded_state(&r, short)?;
    book.record(&j.nullifier, r.clone());
    book.save(book_path)?;
    match credit.credit_on(j.one_time_address, keys, t.amount, on).await {
        Ok(Built::Sent(tx)) => {
            r.tx = tx.clone();
            r.txs.push(tx.clone());
            book.record(&j.nullifier, r.clone());
            book.save(book_path)?;
            // Applied already (a block may have come meanwhile)? Settled from the transactions, as in a later step;
            // otherwise the next rounds see it.
            if let Ok(Some(n)) = credit.drop_nonce().await {
                if n != on {
                    return settle_moved(&j.nullifier, &key, r, n, book, book_path, credit, false, t).await;
                }
            }
            Ok(DropStep::InFlight {
                reason: format!("the gas drop for N {short}… sent ({tx}, send {}); waiting for LEZ to apply it", r.sends),
            })
        }
        // The drop account moved while this credit was being built, and nothing was sent now (the second review's M1):
        // by a credit of this drop sent before, or by a late one of a drop given up on the same state (M3).
        Ok(Built::Moved(n)) if before.1 > 0 => {
            (r.tx, r.sends) = (before.0, before.1);
            settle_moved(&j.nullifier, &key, r, n, book, book_path, credit, true, t).await
        }
        // Nothing of this drop was ever sent, and the drop account moved before its first credit: recorded again on
        // the new state, sent in the next round (a late credit of a drop given up on the old state, if that is what
        // moved it, booked to that drop).
        Ok(Built::Moved(n)) => {
            let mut unsent = r.clone();
            unsent.sends = 0;
            if let Ok(Mover::Earlier { n: earlier, tx }) = mover(credit, book, &key, &unsent).await {
                if let Some(e) = book.drops.get_mut(&earlier) {
                    e.tx = format!("applied late, after it was given up ({tx}); was: {}", e.tx);
                }
            }
            r.from_nonce = Some(n.to_string());
            (r.sends, r.sent_at) = (0, 0);
            r.tx = format!("not sent: the drop account moved to nonce {n} before this drop's first credit");
            book.record(&j.nullifier, r.clone());
            book.save(book_path)?;
            Ok(DropStep::InFlight {
                reason: format!(
                    "the gas drop for N {short}… was not sent: the drop account moved before its first credit (now nonce {n}); sent on that state next round"
                ),
            })
        }
        Err(e) => {
            r.tx = format!("send failed: {e:#}");
            book.record(&j.nullifier, r.clone());
            book.save(book_path)?;
            Ok(DropStep::InFlight {
                reason: format!(
                    "the gas drop's credit for N {short}… was not sent ({e:#}); sent again {} s after this attempt unless LEZ shows it applied",
                    t.drop_wait
                ),
            })
        }
    }
}

// ---- root imports --------------------------------------------------------------------------------

/// What the relayer's root import finds in a round ([`plan_root_import`]).
#[derive(Clone, Debug)]
pub enum RootImport {
    /// Every deposit of the vault is under an imported root (`imported`: the newest imported count).
    UpToDate { imported: u64 },
    /// The vault holds deposits LEZ has not imported, and there is no record that covers them yet (the
    /// light client is behind, or the zone has no record or instance to read).
    Waiting { reason: String, vault_count: u64, imported: u64 },
    /// The configuration takes no more imports (sunset is one-way).
    Closed { reason: String },
    /// An import, built and dry-run: ready to send.
    Planned(Box<PlannedImport>),
}

/// An `ImportRoot` call and what it imports.
#[derive(Clone, Debug)]
pub struct PlannedImport {
    pub call: crate::lez::LezCall,
    /// The record it reads: `header(id, record_slot)` of the configuration's instance.
    pub record_slot: u64,
    pub block_number: u64,
    pub block_hash: Hash,
    /// The vault's slots 0 and 1 at that block.
    pub root: Hash,
    pub leaf_count: u64,
    /// The newest count imported before it.
    pub imported: u64,
    /// The `root(cid, n)` state the dry run says the import writes.
    pub writes: ferrata_lez_bridge_wire::RootState,
}

/// One storage entry of an `eth_getProof` answer, by slot: its proof nodes and its value as a word.
fn proof_entry(answer: &serde_json::Value, slot: u64) -> Result<(Vec<Vec<u8>>, Hash)> {
    for e in answer["storageProof"].as_array().ok_or_else(|| anyhow!("eth_getProof: no storageProof"))? {
        if quantity(&e["key"])? == U256::from(slot) {
            return Ok((nodes(&e["proof"])?, quantity(&e["value"])?.to_be_bytes::<32>()));
        }
    }
    bail!("eth_getProof: no proof of slot {slot}")
}

fn quantity(v: &serde_json::Value) -> Result<U256> {
    let text = v.as_str().ok_or_else(|| anyhow!("eth_getProof: not a hex quantity: {v}"))?;
    U256::from_str_radix(text.trim_start_matches("0x"), 16).map_err(|e| anyhow!("eth_getProof: {text}: {e}"))
}

fn nodes(v: &serde_json::Value) -> Result<Vec<Vec<u8>>> {
    v.as_array()
        .ok_or_else(|| anyhow!("eth_getProof: proof nodes are not a list"))?
        .iter()
        .map(|n| unhex(n.as_str().ok_or_else(|| anyhow!("eth_getProof: a proof node is not hex"))?))
        .collect()
}

/// A storage proof's nodes and the slot's value.
pub type SlotProof = (Vec<Vec<u8>>, Hash);

/// The vault's account proof and the proofs of its slots 0 (the deposit root) and 1 (the leaf count)
/// from an `eth_getProof` answer, with the two values.
pub fn import_proofs(answer: &serde_json::Value) -> Result<(Vec<Vec<u8>>, SlotProof, SlotProof)> {
    let account = nodes(&answer["accountProof"])?;
    Ok((account, proof_entry(answer, 0)?, proof_entry(answer, 1)?))
}

/// The configuration's newest record on the zone (the instance's finalized header, `header(id, slot)`) and its execution
/// block as the relayer's Ethereum endpoint serves it: the block's number and hash (checked against the record; under a
/// Gloas record, which binds the block's hash only, the block's header rebuilt from the endpoint, checked against that
/// hash and kept to travel in front of the account proof), and the block tag for `eth_getProof`. Shared by root
/// imports and fee collections. `Ok(Err(reason))`: nothing to read yet (no instance, record or execution block).
pub struct RecordAt {
    pub slot: u64,
    pub record: ferrata_lez_wire::RecordState,
    pub block_number: u64,
    pub block_hash: Hash,
    pub rlp_header: Option<Vec<u8>>,
    pub tag: String,
}

async fn newest_record<L: crate::lez::Ledger>(
    ledger: &L,
    p: &DynProvider,
    config: &ferrata_lez_bridge_wire::BridgeConfig,
) -> Result<std::result::Result<RecordAt, String>> {
    record_block(ledger, p, config, None).await
}

/// [`newest_record`], or the record at `at` (an earlier finalized slot of the instance, one the zone holds a record
/// of) when given.
async fn record_block<L: crate::lez::Ledger>(
    ledger: &L,
    p: &DynProvider,
    config: &ferrata_lez_bridge_wire::BridgeConfig,
    at: Option<u64>,
) -> Result<std::result::Result<RecordAt, String>> {
    use borsh::BorshDeserialize as _;
    use ferrata_core::witness::ExecutionSummary;
    let waiting = |reason: String| -> Result<std::result::Result<RecordAt, String>> { Ok(Err(reason)) };
    let Some(instance) = crate::lez::instance(ledger, config.attestation, &config.instance_id).await? else {
        return waiting(format!("the zone holds no instance {} of the attestation program", hx(&config.instance_id)));
    };
    if !instance.active {
        return waiting("the configuration's instance is not active yet".into());
    }
    let slot = at.unwrap_or(instance.finalized_slot);
    if slot > instance.finalized_slot {
        bail!("the record slot {slot} is past the instance's finalized slot {}", instance.finalized_slot);
    }
    let bytes =
        ledger.actor_state(ferrata_lez_wire::header_actor(config.attestation, &config.instance_id, slot)).await?;
    if bytes.is_empty() {
        return waiting(format!("no record at header(id, {slot}), the instance's finalized slot"));
    }
    let record = ferrata_lez_wire::RecordState::try_from_slice(&bytes)
        .map_err(|e| anyhow!("header(id, {slot}) holds no record: {e}"))?;
    let header =
        record.header().map_err(|code| anyhow!("header(id, {slot})'s record does not decode (code {code})"))?;
    let (block_number, block_hash, rlp_header) = match header.execution {
        ExecutionSummary::Payload { block_number, block_hash, .. } => (block_number, block_hash, None),
        ExecutionSummary::BlockHash(hash) => {
            // A Gloas record binds the block's hash only: the import carries the block's RLP header in front of the
            // account proof (the programs take the state root from it), rebuilt here from the endpoint's block and
            // checked against the recorded hash.
            let block: serde_json::Value = p
                .raw_request("eth_getBlockByHash".into(), (hx(&hash), false))
                .await
                .with_context(|| format!("eth_getBlockByHash {}", hx(&hash)))?;
            if block.is_null() {
                return waiting(format!(
                    "header(id, {slot}) records block {}, which the Ethereum endpoint does not serve",
                    hx(&hash)
                ));
            }
            let rlp = header_rlp(&block).with_context(|| format!("the header of block {}", hx(&hash)))?;
            let rebuilt = alloy::primitives::keccak256(&rlp);
            if rebuilt.0 != hash {
                bail!(
                    "the Ethereum endpoint's block {} rebuilds to a header hashing to {}: refused",
                    hx(&hash),
                    hx(&rebuilt.0)
                );
            }
            let number = ferrata_lez_bridge_wire::u64_of(&quantity(&block["number"])?.to_be_bytes::<32>())
                .ok_or_else(|| anyhow!("block {}: its number is above 2^64", hx(&hash)))?;
            (number, hash, Some(rlp))
        }
        ExecutionSummary::None => return waiting(format!("header(id, {slot}) is an Altair record: no execution block")),
    };
    // The endpoint's block at that height must be the recorded one (another chain, or a node behind, is refused).
    let tag = format!("0x{block_number:x}");
    let block: serde_json::Value = p
        .raw_request("eth_getBlockByNumber".into(), (tag.clone(), false))
        .await
        .with_context(|| format!("eth_getBlockByNumber {block_number}"))?;
    let served = block["hash"].as_str().map(unhex).transpose()?.unwrap_or_default();
    if served != block_hash {
        bail!(
            "the Ethereum endpoint's block {block_number} is {}, not the recorded {}: refused",
            if served.is_empty() { "unknown".to_string() } else { hx(&served) },
            hx(&block_hash)
        );
    }
    Ok(Ok(RecordAt { slot, record, block_number, block_hash, rlp_header, tag }))
}

/// The relayer's root import (bridge.md §6): the configuration's newest record on the zone (the
/// instance's finalized header, `header(id, slot)`), the vault's slots 0 and 1 at that record's block
/// (`eth_getProof` from the relayer's Ethereum endpoint, the block's hash checked against the record;
/// under a Gloas record, which binds the block's hash only, the block's header rebuilt from the endpoint,
/// checked against that hash and sent in front of the account proof),
/// and, when its count is above the newest imported one, `ImportRoot` built and dry-run with
/// `ferrata_wallet::import` (the attestation program's `evaluate` and the bridge program's
/// `check_import`, natively): an import the programs would refuse is an error here, and nothing is sent.
/// `vault_count` is the vault's `nextLeafIndex` now (what the relayer waits to cover).
pub async fn plan_root_import<L: crate::lez::Ledger>(
    ledger: &L,
    p: &DynProvider,
    ctx: &crate::lez::Context,
    history: &crate::lez::History,
    vault_count: u64,
) -> Result<RootImport> {
    use ferrata_lez_bridge_wire::{config_actor, BridgeState, ConfigState};
    use ferrata_wallet::import;

    let imported = history.roots.iter().copied().max().unwrap_or(0);
    let waiting = |reason: String| -> Result<RootImport> { Ok(RootImport::Waiting { reason, vault_count, imported }) };
    let config = match crate::lez::read(ledger, config_actor(ctx.program, &ctx.cid)).await? {
        Some(BridgeState::Config(ConfigState::Ready { sunset: true, .. })) => {
            return Ok(RootImport::Closed {
                reason: "the configuration is sunset: no root is imported after it".into(),
            })
        }
        Some(BridgeState::Config(ConfigState::Ready { config, .. })) => config,
        Some(BridgeState::Config(ConfigState::Pairing { .. })) => {
            return waiting("the configuration is pairing (Init is outstanding)".into())
        }
        None => return waiting("the zone holds no config(cid): the configuration is not initialised".into()),
        Some(other) => bail!("config(cid) holds another state: {other:?}"),
    };
    if vault_count <= imported {
        return Ok(RootImport::UpToDate { imported });
    }
    let RecordAt { slot, record, block_number, block_hash, rlp_header, tag } = match newest_record(ledger, p, &config).await? {
        Ok(at) => at,
        Err(reason) => return waiting(reason),
    };
    let answer: serde_json::Value = p
        .raw_request("eth_getProof".into(), (hx(&ctx.vault), [hx(&[0u8; 32]), hx(&word_of(1))], tag))
        .await
        .with_context(|| format!("eth_getProof of the vault at block {block_number}"))?;
    let (account, (root_nodes, root), (count_nodes, count_word)) = import_proofs(&answer)?;
    let leaf_count = ferrata_lez_bridge_wire::u64_of(&count_word)
        .ok_or_else(|| anyhow!("slot 1 (the leaf count) at block {block_number} is above 2^64"))?;
    if leaf_count <= imported {
        return waiting(format!(
            "the newest record, header(id, {slot}) of block {block_number}, holds {leaf_count} deposits, {imported} are imported, the vault holds {vault_count}: waiting for a later record"
        ));
    }
    let proof = import::import_proof(account, root_nodes, count_nodes, rlp_header);
    let writes = import::dry_run_import(&ctx.cid, &config, &record, slot, root, leaf_count, &proof).map_err(|code| {
        anyhow!(crate::codes::program_refusal(
            u32::from(code),
            format!(
                "the dry run of ImportRoot n = {leaf_count} under header(id, {slot}) (the attestation and bridge programs' own checks): not sent"
            )
        ))
    })?;
    let c = import::import_call(ctx.program, &ctx.cid, &config, slot, root, leaf_count, proof);
    let call = crate::lez::LezCall {
        what: c.what,
        mentions: c.mentions.into_iter().map(Into::into).collect(),
        root_index: c.root_index,
        message: c.message,
        wire: None,
    };
    Ok(RootImport::Planned(Box::new(PlannedImport {
        call,
        record_slot: slot,
        block_number,
        block_hash,
        root,
        leaf_count,
        imported,
        writes,
    })))
}

// ---- protocol-fee collections (RFP-022 F.13, ADR 0048) ---------------------------------------------------------

/// What a fee collection finds ([`plan_fee_collection`]).
#[derive(Clone, Debug)]
pub enum FeeCollection {
    /// Nothing to send now: no record to read yet, or the vault's total at the newest record is minted already.
    Waiting { reason: String },
    /// A `CollectFees`, built and dry-run: ready to send.
    Planned(Box<PlannedCollection>),
}

/// A `CollectFees` call and what it mints.
#[derive(Clone, Debug)]
pub struct PlannedCollection {
    pub call: crate::lez::LezCall,
    pub token: ferrata_lez_bridge_wire::Address,
    /// The record it reads: `header(id, record_slot)` of the configuration's instance, and its execution block.
    pub record_slot: u64,
    pub block_number: u64,
    pub block_hash: Hash,
    /// The vault's protocol-fee total of the token at that block and what LEZ minted of it before (256-bit words, as the
    /// vault and `fees(cid, token)` hold them), and what this call mints.
    pub total: Hash,
    pub collected: Hash,
    pub amount: u128,
    /// The `fees(cid, token)` state the dry run says the collection writes.
    pub writes: ferrata_lez_bridge_wire::FeesState,
    /// The configuration's fee recipient on LEZ, credited at its `holder(cid, account)`.
    pub fee_recipient: Hash,
}

/// The storage proof of the vault's slot `key` (a SHA-256 slot) in an `eth_getProof` answer: its nodes and value.
fn proof_entry_key(answer: &serde_json::Value, key: &Hash) -> Result<(Vec<Vec<u8>>, Hash)> {
    let want = U256::from_be_bytes(*key);
    for e in answer["storageProof"].as_array().ok_or_else(|| anyhow!("eth_getProof: no storageProof"))? {
        if quantity(&e["key"])? == want {
            return Ok((nodes(&e["proof"])?, quantity(&e["value"])?.to_be_bytes::<32>()));
        }
    }
    bail!("eth_getProof: no proof of slot {}", hx(key))
}

/// A protocol-fee collection of `token` (ADR 0048): the configuration's newest record on the zone and its block (as
/// for a root import, [`newest_record`]), the vault's [`ferrata_lez_bridge_wire::lez_fees_slot`] of the token at that
/// block (`eth_getProof`), and `CollectFees` built and dry-run with `ferrata_wallet::fees` (the attestation program's
/// `evaluate`, the bridge program's `check_lez_fees` and `FeesState::accrue`, natively) against `fees(cid, token)` as
/// the zone holds it. Refused before anything is built on a zone that runs B1's program (it has no `CollectFees`), for a
/// token the configuration has not registered, or when the dry run refuses; `Waiting` when the newest record's total is
/// minted already, or while the token's or the configuration's mint gate would refuse the amount (a freeze, a bucket).
#[allow(clippy::too_many_arguments)]
pub async fn plan_fee_collection<L: crate::lez::Ledger>(
    ledger: &L,
    p: &DynProvider,
    ctx: &crate::lez::Context,
    token: ferrata_lez_bridge_wire::Address,
    limit: u128,
    record_slot: Option<u64>,
) -> Result<FeeCollection> {
    use ferrata_lez_bridge_wire::{code, config_actor, fees_actor, token_actor, BridgeState, ConfigState};
    use ferrata_wallet::deployed::BridgeProgram;
    use ferrata_wallet::fees;

    let waiting = |reason: String| -> Result<FeeCollection> { Ok(FeeCollection::Waiting { reason }) };
    if crate::lez::bridge_program(ledger, ctx).await? == BridgeProgram::B1 {
        bail!(
            "refused before anything was built: the zone runs ferrata_bridge_b1 (the test network's program), which has \
             no CollectFees: its claims mint the mint fee on LEZ one by one (ADR 0048 needs the redeployment of \
             deploy/testnet/F13-REDEPLOY.md)"
        );
    }
    let (config, roles, config_gate) = match crate::lez::read(ledger, config_actor(ctx.program, &ctx.cid)).await? {
        Some(BridgeState::Config(ConfigState::Ready { config, roles, gate, .. })) => (config, roles, gate),
        Some(BridgeState::Config(ConfigState::Pairing { .. })) => {
            return waiting("the configuration is pairing (Init is outstanding)".into())
        }
        None => return waiting("the zone holds no config(cid): the configuration is not initialised".into()),
        Some(other) => bail!("config(cid) holds another state: {other:?}"),
    };
    let t = match crate::lez::read(ledger, token_actor(ctx.program, &ctx.cid, &token)).await? {
        Some(BridgeState::Token(t)) => t,
        None => bail!(
            "refused before anything was built: token {} is not registered under this configuration (code {} on LEZ)",
            hx(&token),
            code::NOT_REGISTERED
        ),
        Some(other) => bail!("token(cid, token) holds another state: {other:?}"),
    };
    let current = match crate::lez::read(ledger, fees_actor(ctx.program, &ctx.cid, &token)).await? {
        None => None,
        // As `AccrueFees` checks: the account is this configuration's and this token's.
        Some(BridgeState::Fees(f)) if f.config_id == ctx.cid && f.token == token => Some(f),
        Some(other) => bail!("fees(cid, token) holds another state: {other:?}"),
    };
    // F.14, as `MintFees` applies it: while mints of the token or of the whole configuration are frozen the program
    // refuses a collection (242), so it waits, before anything is read from Ethereum (review r1).
    for (scope, g) in [("of this token", &t.gate), ("of the whole configuration", &config_gate)] {
        if g.now_ms < g.mints_until {
            return waiting(format!(
                "mints {scope} are frozen until Ethereum time {} (the bridge's attested clock): MintFees would refuse \
                 the collection (code {}); nothing is sent",
                g.mints_until / 1000,
                code::FROZEN
            ));
        }
    }
    let lez_unit = t.entry.lez_unit;
    let RecordAt { slot, record, block_number, block_hash, rlp_header, tag } =
        match record_block(ledger, p, &config, record_slot).await? {
            Ok(at) => at,
            Err(reason) => return waiting(reason),
        };
    // F.12, as the program checks it: the record lies at least the admin's inbound depth behind the newest record the
    // configuration's clock has read. With a depth, the newest record never does: an earlier one is named with
    // `--record-slot`, and the clock moved on with `Tick` if it has not read a record deep enough past it.
    if roles.deep_enough(slot).is_err() {
        return waiting(format!(
            "the configuration's inbound depth is {} slots and its clock's newest record is at slot {}: header(id, {slot}) \
             is not deep enough (name an earlier record with --record-slot, at most slot {}, and let the clock read a \
             newer one with Tick if needed)",
            roles.inbound_depth_slots,
            roles.tip_slot,
            roles.tip_slot.saturating_sub(roles.inbound_depth_slots)
        ));
    }
    let key = ferrata_lez_bridge_wire::lez_fees_slot(&token);
    let answer: serde_json::Value = p
        .raw_request("eth_getProof".into(), (hx(&ctx.vault), [hx(&key)], tag))
        .await
        .with_context(|| format!("eth_getProof of the vault's fee total at block {block_number}"))?;
    let account = nodes(&answer["accountProof"])?;
    let (slot_nodes, _value) = proof_entry_key(&answer, &key)?;
    let proof = fees::fees_proof(account, slot_nodes, rlp_header);
    let collected = current.map_or([0u8; 32], |f| f.collected);
    let (total, amount, writes) =
        match fees::dry_run_collect(&ctx.cid, &config, &record, slot, &token, limit, &proof, current.as_ref()) {
            Ok(x) => x,
            Err(c) if c == code::ALREADY_WRITTEN => {
                return waiting(format!(
                    "nothing to collect: the vault's fee total of {} at block {block_number} (header(id, {slot})) is minted already ({})",
                    hx(&token),
                    U256::from_be_bytes(collected)
                ))
            }
            Err(c) => {
                return Err(anyhow!(crate::codes::program_refusal(
                    u32::from(c),
                    format!(
                        "the dry run of CollectFees under header(id, {slot}) (the attestation and bridge programs' own checks): not sent"
                    )
                )))
            }
        };
    // `MintFees` mints whole LEZ units only (240 otherwise): a limit that cuts a unit is refused here, before sending.
    if amount % lez_unit != 0 {
        return Err(anyhow!(crate::codes::program_refusal(
            u32::from(code::BAD_MESSAGE),
            format!("refused before sending: {amount} base units is not a whole number of the token's LEZ unit {lez_unit} (choose a --limit that is)")
        )));
    }
    // F.11 with the amount: the token's and the configuration's mint buckets, as `MintFees` and `Admit` apply them to the
    // state read now. A bucket below the amount waits for its refill, or for a smaller --limit that fits (review r1).
    let value = t.entry.value(amount).ok_or_else(|| anyhow!("{amount} base units have no value in the token's units"))?;
    for (scope, mut g) in [("the token's", t.gate), ("the configuration's", config_gate)] {
        if let Err(c) = g.admit(true, value) {
            return waiting(format!(
                "{scope} mint gate refuses {amount} base units now (code {c}): nothing is sent; a bucket refills with \
                 attested time, or a smaller --limit fits it (an amount above the bucket's capacity needs one)"
            ));
        }
    }
    let c = fees::collect_call(ctx.program, &ctx.cid, &config, slot, token, limit, proof);
    let call = crate::lez::LezCall {
        what: c.what,
        mentions: c.mentions.into_iter().map(Into::into).collect(),
        root_index: c.root_index,
        message: c.message,
        wire: None,
    };
    Ok(FeeCollection::Planned(Box::new(PlannedCollection {
        call,
        token,
        record_slot: slot,
        block_number,
        block_hash,
        total,
        collected,
        amount,
        writes,
        fee_recipient: config.controls.fee_recipient,
    })))
}

fn word_of(n: u64) -> Hash {
    U256::from(n).to_be_bytes::<32>()
}

/// The header fields of an `eth_getBlockBy*` answer in the header's order (`true`: an integer); a block
/// carries a prefix of them (each fork appends), as `scripts/fetch-mainnet-e2e.py` rebuilds headers.
const HEADER_FIELDS: [(&str, bool); 23] = [
    ("parentHash", false),
    ("sha3Uncles", false),
    ("miner", false),
    ("stateRoot", false),
    ("transactionsRoot", false),
    ("receiptsRoot", false),
    ("logsBloom", false),
    ("difficulty", true),
    ("number", true),
    ("gasLimit", true),
    ("gasUsed", true),
    ("timestamp", true),
    ("extraData", false),
    ("mixHash", false),
    ("nonce", false),
    ("baseFeePerGas", true),
    ("withdrawalsRoot", false),
    ("blobGasUsed", true),
    ("excessBlobGas", true),
    ("parentBeaconBlockRoot", false),
    ("requestsHash", false),
    ("blockAccessListHash", false),
    ("slotNumber", true),
];

/// A block's RLP header, rebuilt from an `eth_getBlockByHash` (or `ByNumber`) answer; the caller
/// checks its keccak against the hash it expects. Refuses fields that are not a prefix of the known order.
pub fn header_rlp(block: &serde_json::Value) -> Result<Vec<u8>> {
    fn prefix(len: usize, offset: u8) -> Vec<u8> {
        if len < 56 {
            return vec![offset + len as u8];
        }
        let be: Vec<u8> = (len as u64).to_be_bytes().into_iter().skip_while(|b| *b == 0).collect();
        let mut out = vec![offset + 55 + be.len() as u8];
        out.extend(be);
        out
    }
    fn item(b: &[u8]) -> Vec<u8> {
        if b.len() == 1 && b[0] < 0x80 {
            return b.to_vec();
        }
        let mut out = prefix(b.len(), 0x80);
        out.extend_from_slice(b);
        out
    }
    let present = HEADER_FIELDS.iter().take_while(|(name, _)| !block[*name].is_null()).count();
    if let Some((late, _)) = HEADER_FIELDS[present..].iter().find(|(name, _)| !block[*name].is_null()) {
        bail!("the block's header fields are not a prefix of the known order ({late} without the fields before it)");
    }
    ensure!(present >= 15, "the block has {present} of a header's 15 fields at least");
    let mut payload = Vec::new();
    for (name, int) in &HEADER_FIELDS[..present] {
        let bytes = if *int {
            quantity(&block[*name])?.to_be_bytes::<32>().into_iter().skip_while(|b| *b == 0).collect()
        } else {
            unhex(block[*name].as_str().ok_or_else(|| anyhow!("the block's {name} is not hex"))?)?
        };
        payload.extend(item(&bytes));
    }
    let mut out = prefix(payload.len(), 0xc0);
    out.extend(payload);
    Ok(out)
}

/// A job file in the relayer's inbox (`<inbox>/*.json`), handed over by a user who opts in or by
/// the checkpoint prover. Nothing in it is secret.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "kebab-case")]
pub enum Job {
    /// A release: the release journal and the Groth16 seal (hex).
    Release { journal: String, seal: String },
    /// A release as the holder's succinct receipt (JSON): the relayer wraps it (`--wrap-command`).
    ReleaseSuccinct { receipt: serde_json::Value },
    /// A rule (B) checkpoint: the checkpoint journal and the Groth16 seal (hex).
    Checkpoint { journal: String, seal: String },
    /// A checkpoint as its collector wrote it: the checkpoint program's input and the journal the rule gives for it
    /// natively (hex). The relayer proves it (`--checkpoint-program`), wraps it (`--wrap-command`) and submits it; with
    /// `beaconIndex` it is rule (A)'s second proof, which echoes that beacon of the vault's, and finalises the candidate.
    CheckpointInput {
        input: String,
        journal: String,
        #[serde(rename = "beaconIndex", default, skip_serializing_if = "Option::is_none")]
        beacon_index: Option<u64>,
    },
    /// A gas drop: the receipt (JSON) and the one-time private account's public keys (hex), which derive
    /// the receipt's one-time address and which the relayer seals its credit to.
    GasDrop {
        receipt: serde_json::Value,
        #[serde(rename = "oneTimeNpk")]
        one_time_npk: String,
        #[serde(rename = "oneTimeVpk")]
        one_time_vpk: String,
    },
}

/// Bytes from hex (with or without `0x`).
pub fn unhex(text: &str) -> Result<Vec<u8>> {
    hex::decode(text.trim().trim_start_matches("0x")).map_err(|e| anyhow!("not hex: {e}"))
}

/// Refuses to run on a chain other than the one named (the fork test runs on Sepolia's id).
pub fn require_chain(view: &VaultView, chain_id: Option<u64>) -> Result<()> {
    if let Some(c) = chain_id {
        if view.chain_id != c {
            bail!("the endpoint serves chain {}, not {c}", view.chain_id);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The rc3 gas-drop session's real receipt (gasdrop guest 0x89580416…, proven for real) and its one-time keys
    /// (lez/results/v0.4.0-rc3/gas-drop/session/hook/), as the job a gateway is posted, with a context matching it.
    fn recorded_job() -> (serde_json::Value, DropContext<'static>, GasDropJournal) {
        let dir = concat!(env!("CARGO_MANIFEST_DIR"), "/../lez/results/v0.4.0-rc3/gas-drop/session/hook/");
        let read = |f: &str| -> serde_json::Value {
            serde_json::from_str(&std::fs::read_to_string(format!("{dir}{f}")).unwrap()).unwrap()
        };
        let (receipt, keys) = (read("gasdrop-receipt.json"), read("keys.json"));
        let bytes: Vec<u8> =
            receipt["journal"]["bytes"].as_array().unwrap().iter().map(|b| b.as_u64().unwrap() as u8).collect();
        let j = GasDropJournal::decode(&bytes).unwrap();
        let job = serde_json::json!({ "kind": "gas-drop", "receipt": receipt,
            "oneTimeNpk": keys["oneTimeNpk"], "oneTimeVpk": keys["oneTimeVpk"] });
        let roots: &'static HashSet<Hash> = Box::leak(Box::default());
        let image_id = crate::h32("0x895804161df14b00e1cb02e5d27fe136efb82b178db511c7697c030676fc9eb4").unwrap();
        (job, DropContext { image_id, me: j.relayer, chain_id: j.chain_id, vault: j.vault, imported_roots: roots }, j)
    }

    /// A checkpoint's input as its collector hands it over: `checkpoint-input`, with `beaconIndex` only for rule (A)'s
    /// second proof; and the wait of a candidate as the vault counts it (rule (B): no turns).
    #[test]
    fn a_checkpoint_input_job_and_a_candidates_wait() {
        let read = |t: &str| match serde_json::from_str::<Job>(t).unwrap() {
            Job::CheckpointInput { input, journal, beacon_index } => (input, journal, beacon_index),
            other => panic!("{other:?}"),
        };
        let first = r#"{"kind":"checkpoint-input","input":"0x0102","journal":"0x03"}"#;
        assert_eq!(read(first), ("0x0102".into(), "0x03".into(), None));
        let second = r#"{"kind":"checkpoint-input","input":"01","journal":"02","beaconIndex":7}"#;
        assert_eq!(read(second).2, Some(7));
        let job = Job::CheckpointInput { input: "0x0102".into(), journal: "0x03".into(), beacon_index: None };
        assert_eq!(serde_json::to_string(&job).unwrap(), first);
        assert_eq!(candidate_ready_at(1_000, 39_660, 3, 900), 1_000 + 39_660 + 2 * 900);
        assert_eq!(candidate_ready_at(1_000, 39_660, 4, 0), 40_660);
        assert_eq!(candidate_ready_at(u64::MAX, 1, 0, u64::MAX), u64::MAX);
    }

    /// LEZ v0.4.0 moved to RISC Zero 3.1.0 (LEZ #1124), whose verifier refuses the recorded receipt, proven with 3.0.5:
    /// on a v0.4.0 network the claimant's gas-drop receipt must come from a 3.1.0 prover.
    #[cfg(feature = "lez-040")]
    #[test]
    fn a_receipt_of_risc0_3_0_is_refused_by_the_3_1_verifier() {
        let (job, ctx, _) = recorded_job();
        let bytes = serde_json::to_vec(&job).unwrap();
        match check_drop_job(&bytes, &ctx) {
            Err(DropRefusal::BadReceipt(m)) => assert!(m.contains("parameters digest"), "{m}"),
            other => panic!("expected the verifier's version refusal, got {other:?}"),
        }
    }

    // The recorded job's receipt was proven with RISC Zero 3.0.5: verified by the rc builds (risc0 3.0.5), refused by
    // the v0.4.0 build's 3.1.0 verifier (the test above).
    #[cfg(not(feature = "lez-040"))]
    #[test]
    fn a_gateway_admits_only_a_verified_job_of_this_relayer() {
        let (job, ctx, j) = recorded_job();
        let bytes = serde_json::to_vec(&job).unwrap();
        assert_eq!(check_drop_job(&bytes, &ctx).unwrap(), j, "the recorded real job verifies offline");
        // Without the imported roots the relayer's own check refuses it: the gateway's is the offline part only.
        assert!(matches!(check_gas_drop_receipt(&serde_json::to_vec(&job["receipt"]).unwrap(), &ctx), Err(DropRefusal::RootNotImported)));
        let other = |f: &dyn Fn(&mut DropContext<'static>)| { let mut c = ctx.clone(); f(&mut c); check_drop_job(&bytes, &c) };
        assert!(matches!(other(&|c| c.me = [9; 32]), Err(DropRefusal::OtherRelayer)));
        assert!(matches!(other(&|c| c.vault = [9; 20]), Err(DropRefusal::OtherConfiguration)));
        assert!(matches!(other(&|c| c.chain_id[31] ^= 1), Err(DropRefusal::OtherConfiguration)));
        assert!(matches!(other(&|c| c.image_id = [9; 32]), Err(DropRefusal::BadReceipt(_))));
        // A journal byte changed (N): the receipt no longer verifies.
        let mut tampered = job.clone();
        let n = tampered["receipt"]["journal"]["bytes"][130].as_u64().unwrap();
        tampered["receipt"]["journal"]["bytes"][130] = serde_json::json!((n + 1) % 256);
        assert!(matches!(check_drop_job(&serde_json::to_vec(&tampered).unwrap(), &ctx), Err(DropRefusal::BadReceipt(_))));
        // Keys of another account: the credit would go elsewhere than the receipt binds.
        let mut keys = job.clone();
        keys["oneTimeNpk"] = serde_json::json!(format!("0x{}", "11".repeat(32)));
        assert!(matches!(check_drop_job(&serde_json::to_vec(&keys).unwrap(), &ctx), Err(DropRefusal::KeysMismatch)));
        // Not a receipt at all; another kind of job.
        let mut junk = job.clone();
        junk["receipt"]["inner"] = serde_json::json!({ "Garbage": {} });
        assert!(matches!(check_drop_job(&serde_json::to_vec(&junk).unwrap(), &ctx), Err(DropRefusal::BadReceipt(_))));
        let release = serde_json::json!({ "kind": "release", "journal": "00", "seal": "00" });
        assert!(matches!(check_drop_job(&serde_json::to_vec(&release).unwrap(), &ctx), Err(DropRefusal::NotGasDrop)));
    }

    #[test]
    fn a_fake_receipt_passes_only_a_dev_mode_verifier() {
        let (job, ctx, _) = recorded_job();
        let bytes: Vec<u8> =
            job["receipt"]["journal"]["bytes"].as_array().unwrap().iter().map(|b| b.as_u64().unwrap() as u8).collect();
        let claim = risc0_zkvm::ReceiptClaim::ok(risc0_zkvm::sha::Digest::from_bytes(ctx.image_id), bytes.clone());
        let fake = risc0_zkvm::Receipt::new(risc0_zkvm::InnerReceipt::Fake(risc0_zkvm::FakeReceipt::new(claim)), bytes);
        let mut forged = job.clone();
        forged["receipt"] = serde_json::to_value(&fake).unwrap();
        let outcome = check_drop_job(&serde_json::to_vec(&forged).unwrap(), &ctx);
        if risc0_zkvm::VerifierContext::default().dev_mode() {
            assert!(outcome.is_ok(), "dev mode verifies fake receipts (why the gateway refuses to run under it)");
        } else {
            assert!(matches!(outcome, Err(DropRefusal::BadReceipt(_))), "{outcome:?}");
        }
    }

    #[test]
    fn header_rlp_rebuilds_the_block_hash() {
        // A mainnet block of 9 Nov 2026 (Prague fields up to requestsHash), as eth_getBlockByNumber served it.
        let fixture: serde_json::Value = serde_json::from_str(include_str!(
            "../../crates/ferrata-spectests/fixtures/mainnet-e2e-2026-11-09/block_26371634.json"
        ))
        .unwrap();
        let block = &fixture["result"];
        let rlp = header_rlp(block).unwrap();
        assert_eq!(hx(&alloy::primitives::keccak256(&rlp).0), block["hash"].as_str().unwrap());
        // A field after a missing one is refused; a changed field changes the hash (the caller refuses it).
        let mut gap = block.clone();
        gap.as_object_mut().unwrap().remove("withdrawalsRoot");
        assert!(header_rlp(&gap).unwrap_err().to_string().contains("not a prefix"));
        let mut other = block.clone();
        other["gasUsed"] = serde_json::json!("0x1");
        assert_ne!(alloy::primitives::keccak256(header_rlp(&other).unwrap()), alloy::primitives::keccak256(&rlp));
    }

    /// ADR 0048: the fee total's storage proof is found by its own key, written in full or as a quantity; an answer
    /// without it is refused (review r1).
    #[test]
    fn the_fee_total_proof_is_read_by_its_key() {
        let key = ferrata_lez_bridge_wire::lez_fees_slot(&[0; 20]);
        let other = ferrata_lez_bridge_wire::lez_fees_slot(&[1; 20]);
        let answer = serde_json::json!({
            "accountProof": ["0xf8"],
            "storageProof": [
                { "key": hx(&other), "value": "0x9", "proof": ["0xaa"] },
                { "key": hx(&key), "value": "0x1234", "proof": ["0xbb", "0xcc"] },
            ],
        });
        let (nodes, value) = proof_entry_key(&answer, &key).unwrap();
        assert_eq!(nodes, vec![vec![0xbb], vec![0xcc]]);
        assert_eq!(value, word_of(0x1234));
        let mut short = [0u8; 32];
        short[31] = 7;
        let answer = serde_json::json!({ "storageProof": [{ "key": "0x7", "value": "0x0", "proof": [] }] });
        assert_eq!(proof_entry_key(&answer, &short).unwrap(), (Vec::<Vec<u8>>::new(), [0u8; 32]));
        assert!(proof_entry_key(&serde_json::json!({ "storageProof": [] }), &key).is_err());
        assert!(proof_entry_key(&serde_json::json!({}), &key).is_err());
    }

    /// A zone for planning: the bridge states it holds and the image its loader names; it sends nothing.
    struct Held {
        states: std::collections::HashMap<lee::AccountId, Vec<u8>>,
        image: Option<[u8; 32]>,
    }

    impl crate::lez::Ledger for Held {
        async fn applied(&self, _: lee::AccountId) -> Result<Vec<crate::lez::Applied>> {
            Ok(Vec::new())
        }
        async fn actor_state(&self, actor: lee_core::account::Actor) -> Result<Vec<u8>> {
            Ok(self.states.get(&actor.account_id).cloned().unwrap_or_default())
        }
        async fn bridge_image(&self, _: lee::AccountId) -> Result<Option<[u8; 32]>> {
            Ok(self.image)
        }
        async fn submit(&mut self, _: &crate::lez::LezCall) -> Result<String> {
            unreachable!("planning sends nothing")
        }
    }

    async fn plan_on(zone: &Held, ctx: &crate::lez::Context) -> Result<FeeCollection> {
        // No endpoint answers at this address: every case of the test returns before Ethereum is asked.
        let p = crate::eth::provider("http://127.0.0.1:9")?;
        plan_fee_collection(zone, &p, ctx, [0; 20], u128::MAX, None).await
    }

    /// ADR 0048's collection is refused, or waits, before anything is read from Ethereum or built: on B1's zone (it has
    /// no `CollectFees`) and on a program this tool does not know, refused; a configuration not initialised, waiting; a
    /// token not registered, refused; mints frozen, the token's or the whole configuration's, waiting (review r1).
    #[tokio::test]
    async fn a_fee_collection_is_refused_or_waits_before_ethereum_is_read() {
        use ferrata_lez_bridge_wire as bw;
        use ferrata_wallet::deployed;
        let program = lee::AccountId::new([0x10; 32]);
        let ctx = crate::lez::Context { program, cid: [0x20; 32], chain_id: 11_155_111, vault: [0x30; 20] };
        let unlimited = bw::CapParams { capacity: u128::MAX, refill_per_second: u128::MAX };
        let controls = bw::Controls {
            admin: [1; 32],
            freeze_authority: [2; 32],
            fee_recipient: [3; 32],
            floor: bw::CapParams { capacity: 1, refill_per_second: 1 },
            token_cap: unlimited,
            global_cap: unlimited,
        };
        let config = bw::BridgeConfig {
            bedrock_genesis_id: [1; 32],
            channel_id: [5; 32],
            bridge_image_id: [2; 32],
            attestation: lee::AccountId::new([4; 32]),
            instance_id: [5; 32],
            evm_chain_id: ctx.chain_id,
            vault: ctx.vault,
            controls,
        };
        let open = bw::Gate::new(unlimited, 1_000);
        let frozen = bw::Gate { mints_until: 2_000, ..open };
        let ready = |gate: bw::Gate| {
            bw::BridgeState::Config(bw::ConfigState::Ready {
                config: config.clone(),
                pending: None,
                gate,
                sunset: false,
                roles: bw::Roles::new(&controls),
            })
        };
        let token = |gate: bw::Gate| {
            bw::BridgeState::Token(bw::TokenState {
                config_id: ctx.cid,
                evm_chain_id: ctx.chain_id,
                vault: ctx.vault,
                attestation: config.attestation,
                instance_id: config.instance_id,
                entry: bw::TokenEntry {
                    token: [0; 20],
                    lez_definition: [6; 32],
                    decimals: 18,
                    lez_unit: 1,
                    unit_weight: 1,
                    denominations: vec![1_000],
                    relay_fees: vec![7],
                },
                schedules: Vec::new(),
                known_until: 0,
                controls,
                gate,
                pending: None,
                delisted: false,
                listing_slot: 0,
            })
        };
        let zone = |image: Option<[u8; 32]>, config: Option<bw::BridgeState>, token: Option<bw::BridgeState>| {
            let mut states = std::collections::HashMap::new();
            if let Some(c) = config {
                states.insert(bw::config_actor(program, &ctx.cid).account_id, borsh::to_vec(&c).unwrap());
            }
            if let Some(t) = token {
                states.insert(bw::token_actor(program, &ctx.cid, &[0; 20]).account_id, borsh::to_vec(&t).unwrap());
            }
            Held { states, image }
        };
        let refused = |r: Result<FeeCollection>| match r {
            Err(e) => format!("{e:#}"),
            Ok(other) => panic!("not refused: {other:?}"),
        };
        let waits = |r: Result<FeeCollection>| match r {
            Ok(FeeCollection::Waiting { reason }) => reason,
            Ok(other) => panic!("not waiting: {other:?}"),
            Err(e) => panic!("refused, not waiting: {e:#}"),
        };

        let b1 = zone(Some(deployed::B1_IMAGE_ID), Some(ready(open)), Some(token(open)));
        let e = refused(plan_on(&b1, &ctx).await);
        assert!(e.contains("refused before anything was built") && e.contains("ferrata_bridge_b1"), "{e}");
        let unknown = zone(Some([0x99; 32]), Some(ready(open)), Some(token(open)));
        refused(plan_on(&unknown, &ctx).await);

        let empty = zone(Some(deployed::F13_IMAGE_ID), None, None);
        assert!(waits(plan_on(&empty, &ctx).await).contains("not initialised"));
        let unregistered = zone(None, Some(ready(open)), None);
        let e = refused(plan_on(&unregistered, &ctx).await);
        assert!(e.contains("not registered"), "{e}");

        for (config_gate, token_gate, scope) in [(open, frozen, "of this token"), (frozen, open, "of the whole configuration")] {
            let z = zone(Some(deployed::F13_IMAGE_ID), Some(ready(config_gate)), Some(token(token_gate)));
            let reason = waits(plan_on(&z, &ctx).await);
            assert!(reason.contains(&format!("mints {scope} are frozen")) && reason.contains("nothing is sent"), "{reason}");
        }
    }

    #[test]
    fn import_proofs_read_an_eth_get_proof_answer() {
        let answer = serde_json::json!({
            "accountProof": ["0xf8", "0x01"],
            "storageProof": [
                { "key": "0x0000000000000000000000000000000000000000000000000000000000000001", "value": "0x2", "proof": ["0xaa"] },
                { "key": "0x0", "value": "0x1234", "proof": ["0xbb", "0xcc"] },
            ],
        });
        let (account, (root_nodes, root), (count_nodes, count)) = import_proofs(&answer).unwrap();
        assert_eq!(account, vec![vec![0xf8], vec![0x01]]);
        assert_eq!(root_nodes, vec![vec![0xbb], vec![0xcc]]);
        assert_eq!(root[30..], [0x12, 0x34]);
        assert!(root[..30].iter().all(|b| *b == 0));
        assert_eq!(count_nodes, vec![vec![0xaa]]);
        assert_eq!(count, word_of(2));
        assert!(import_proofs(&serde_json::json!({ "accountProof": [], "storageProof": [] })).is_err());
        assert!(import_proofs(&serde_json::json!({ "storageProof": [] })).is_err());
    }

    fn checkpoint() -> IRelayVault::Checkpoint {
        IRelayVault::Checkpoint {
            nMin: 1,
            tMin: 1,
            parentState: B256::repeat_byte(1),
            newState: B256::repeat_byte(2),
            burnRoot: B256::repeat_byte(3),
            burnCount: 2,
            importedLeafCount: 2,
            sunset: false,
            echoNonce: B256::ZERO,
            tipId: 252,
            tipHash: B256::repeat_byte(4),
            n: 1,
            t: 1,
        }
    }

    #[test]
    fn checkpoint_journal_round_trips_and_refuses_others() {
        let (vault, cid) = (Address::repeat_byte(9), B256::repeat_byte(7));
        let j = checkpoint_journal(11155111, vault, cid, &checkpoint());
        assert_eq!(j.len(), 17 * 32);
        let job = checkpoint_from_journal(&j).unwrap();
        assert_eq!((job.chain_id, job.vault, job.cid, job.checkpoint), (11155111, vault, cid, checkpoint()));
        assert!(checkpoint_from_journal(&j[..16 * 32]).is_err(), "a short journal");
        let mut other = j.clone();
        other[0] ^= 1;
        assert!(checkpoint_from_journal(&other).is_err(), "another domain");
        let mut not_bool = j.clone();
        not_bool[11 * 32 + 31] = 2;
        assert!(checkpoint_from_journal(&not_bool).is_err(), "sunset is not a bool");
    }

    #[test]
    fn the_recorded_crown_checkpoint_decodes() {
        let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../e2e/runs/crown-live-1/checkpoint/receipt/journal.hex");
        let j = unhex(&std::fs::read_to_string(path).unwrap()).unwrap();
        let job = checkpoint_from_journal(&j).unwrap();
        assert_eq!(job.chain_id, 11155111);
        assert_eq!((job.checkpoint.burnCount, job.checkpoint.tipId, job.checkpoint.t), (2, 252, 1));
        assert_eq!(
            checkpoint_journal(job.chain_id, job.vault, job.cid, &job.checkpoint),
            j,
            "re-encodes byte for byte"
        );
    }

    /// FerrataVault's `submitCandidate(Checkpoint, bytes)` and FerrataVaultV040's `submitCandidate(Checkpoint, address,
    /// bytes)`, by their signatures.
    const CHECKPOINT_TUPLE: &str =
        "(uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,uint32,uint32)";

    #[test]
    fn an_eighteen_word_journal_names_its_prover_and_is_submitted_with_it() {
        use alloy::sol_types::SolCall as _;
        let (vault, cid, prover) = (Address::repeat_byte(9), B256::repeat_byte(7), Address::repeat_byte(0x5a));
        let j17 = checkpoint_journal(11155111, vault, cid, &checkpoint());
        let j = checkpoint_journal_v040(11155111, vault, cid, &checkpoint(), prover);
        assert_eq!(j.len(), 18 * 32);
        assert_eq!(&j[..17 * 32], j17.as_slice(), "the 17 words, then the prover's");
        assert_eq!(&j[17 * 32..17 * 32 + 12], &[0u8; 12]);
        assert_eq!(&j[17 * 32 + 12..], prover.as_slice());
        let job = checkpoint_from_journal(&j).unwrap();
        assert_eq!(
            (job.chain_id, job.vault, job.cid, job.checkpoint.clone(), job.prover),
            (11155111, vault, cid, checkpoint(), Some(prover))
        );
        let job17 = checkpoint_from_journal(&j17).unwrap();
        assert_eq!(job17.prover, None);

        let seal = Bytes::from(vec![0x5e, 0xa1, 0x5e, 0xa1]);
        let v040 = job.submit_calldata(seal.clone());
        let sel = |sig: String| alloy::primitives::keccak256(sig.as_bytes())[..4].to_vec();
        assert_eq!(v040[..4], sel(format!("submitCandidate({CHECKPOINT_TUPLE},address,bytes)")));
        let call = IRelayVaultV040::submitCandidateCall::abi_decode(&v040).unwrap();
        assert_eq!((call.c, call.prover, call.seal), (checkpoint(), prover, seal.clone()));
        // A 17-word journal keeps today's call, byte for byte.
        let v5 = job17.submit_calldata(seal.clone());
        assert_eq!(v5[..4], sel(format!("submitCandidate({CHECKPOINT_TUPLE},bytes)")));
        assert_eq!(v5, Bytes::from(IRelayVault::submitCandidateCall { c: checkpoint(), seal }.abi_encode()));
    }

    #[test]
    fn an_eighteen_word_journal_without_a_clean_prover_is_refused() {
        let (vault, prover) = (Address::repeat_byte(9), Address::repeat_byte(0x5a));
        let j = checkpoint_journal_v040(1, vault, B256::ZERO, &checkpoint(), prover);
        let mut dirty = j.clone();
        dirty[17 * 32] = 1;
        let e = format!("{:#}", checkpoint_from_journal(&dirty).unwrap_err());
        assert!(e.contains("not an address") && !temporary(&e), "{e}");
        let zero = checkpoint_journal_v040(1, vault, B256::ZERO, &checkpoint(), Address::ZERO);
        let e = format!("{:#}", checkpoint_from_journal(&zero).unwrap_err());
        assert!(e.contains("is zero") && !temporary(&e), "{e}");
        assert!(checkpoint_from_journal(&[j.as_slice(), &[0u8; 32]].concat()).is_err(), "19 words");
        assert!(checkpoint_from_journal(&j[..17 * 32 + 20]).is_err(), "a partial word");
    }

    #[test]
    fn a_candidates_stored_digest_is_matched_over_its_17_or_18_words() {
        let (vault, cid, prover) = (Address::repeat_byte(9), B256::repeat_byte(7), Address::repeat_byte(0x5a));
        let c = checkpoint();
        let v5 = B256::from(sha256(&checkpoint_journal(1, vault, cid, &c)));
        let v040 = B256::from(sha256(&checkpoint_journal_v040(1, vault, cid, &c, prover)));
        assert!(candidate_digest_matches(1, vault, cid, &c, prover, v5), "FerrataVault: the 17 words");
        assert!(candidate_digest_matches(1, vault, cid, &c, prover, v040), "FerrataVaultV040: the 18 words");
        assert!(!candidate_digest_matches(1, vault, cid, &c, Address::repeat_byte(0xa5), v040), "another prover");
        let mut other = c.clone();
        other.burnCount += 1;
        assert!(!candidate_digest_matches(1, vault, cid, &other, prover, v5));
        assert!(!candidate_digest_matches(1, vault, cid, &other, prover, v040));
    }

    /// The v0.4.0 round trip's recorded checkpoint journal (`checkpoint_b_lez040` before F-1, 17 words) with a prover's
    /// word appended is what the post-F-1 program commits over the same input: it decodes, names the prover, and
    /// re-encodes byte for byte.
    #[test]
    fn the_v040_round_trips_journal_with_a_prover_decodes() {
        let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../e2e/runs/zone-bridge-v040/checkpoint/receipts/journal.hex");
        let j17 = unhex(&std::fs::read_to_string(path).unwrap()).unwrap();
        let prover = Address::repeat_byte(0x3c);
        let j = [j17.as_slice(), &prover_word(prover)].concat();
        let job = checkpoint_from_journal(&j).unwrap();
        assert_eq!((job.chain_id, job.checkpoint.tipId, job.checkpoint.n, job.checkpoint.t), (11155111, 114, 4, 3));
        assert_eq!(job.prover, Some(prover));
        assert_eq!(checkpoint_journal_v040(job.chain_id, job.vault, job.cid, &job.checkpoint, prover), j);
        assert_eq!(checkpoint_from_journal(&j17).unwrap().checkpoint, job.checkpoint);
    }

    #[test]
    fn temporary_failures_are_retried_and_refusals_are_not() {
        assert!(temporary("refused: vault error BurnRootNotAccepted() (eth_call before sending): …"));
        assert!(temporary("refused: vault error ReleaseDelayNotElapsed() …"));
        assert!(temporary("eth_call: error sending request for url (http://…)"));
        assert!(temporary(
            "eth_call tokenConfig(address): HTTP error 429 with body: {\"error\": {\"code\": -32005, \"message\": \"Too Many Requests\"}}"
        ));
        assert!(temporary("the endpoint failed (eth_call before sending): HTTP error 503 with body: service unavailable"));
        assert!(temporary("server returned an error response: error code -32000: header not found"));
        assert!(temporary("0xab… not mined within 180 s: kept in flight, resolved next round"));
        assert!(!temporary("not a relayer job"));
        assert!(!temporary("the transaction 0x… reverted"));
        assert!(!temporary("refused: the proof names relayer 0x…; only it can be paid for this release"));
        assert!(!temporary("refused: NOut 0x… is already released"));
        assert!(!temporary("refused: vault error VerificationFailed() …"));
        // A malformed job is refused, not retried until --max-job-age.
        let short = checkpoint_from_journal(&[0u8; 3]).unwrap_err();
        assert!(!temporary(&format!("{short:#}")), "{short:#}");
        let mut other = checkpoint_journal(1, Address::ZERO, B256::ZERO, &checkpoint());
        other[0] ^= 1;
        assert!(!temporary(&format!("{:#}", checkpoint_from_journal(&other).unwrap_err())));
        assert!(!temporary(&format!("{:#}", unhex("0xzz").unwrap_err())));
        assert!(!temporary("refused: the job's one-time account keys (oneTimeNpk, oneTimeVpk) do not decode: …"));
        assert!(temporary("in flight: the gas drop for N 0x… sent (0x…, send 1); waiting for LEZ to apply it"));
    }

    #[test]
    fn the_burn_watch_asks_for_a_checkpoint_only_when_needed() {
        let r = B256::repeat_byte(5);
        assert_eq!(checkpoint_needed(11, &[], 0), Some((11, 0)));
        assert_eq!(checkpoint_needed(11, &[(r, 11)], 0), None);
        assert_eq!(checkpoint_needed(12, &[(r, 11)], 1), None, "a live candidate: wait for it");
        assert_eq!(checkpoint_needed(12, &[(r, 4), (r, 11)], 0), Some((12, 11)));
        assert_eq!(checkpoint_needed(0, &[], 0), None);
    }

    #[test]
    fn imported_roots_are_the_tree_roots_at_the_imported_counts() {
        let deposits: Vec<VaultDeposit> = (0..3u64)
            .map(|i| VaultDeposit {
                depositor: [i as u8 + 1; 20],
                j: 0,
                leaf_index: i,
                token: [0; 20],
                amount: [0x11; 32],
                commitment: [i as u8 + 0x40; 32],
            })
            .collect();
        let mut tree = IncrementalTree::new();
        let mut at = Vec::new();
        for d in &deposits {
            tree.append(deposit_leaf(d.leaf_index, &d.depositor, &d.token, &d.amount, &d.commitment)).unwrap();
            at.push(tree.root());
        }
        let roots = imported_roots(&deposits, &[1, 3]).unwrap();
        assert_eq!(roots, [at[0], at[2]].into_iter().collect());
        assert!(!roots.contains(&at[1]), "a count LEZ did not import gives no root");
        assert!(imported_roots(&deposits, &[0]).unwrap().contains(&IncrementalTree::new().root()));
    }

    /// A zone for the journaled drop: the drop account's private nonce, and the credits sent, each built on the
    /// account's state at its send; applying one spends that state (a second credit built on it is refused, as LEZ
    /// refuses a nullifier already seen).
    #[derive(Default)]
    struct DropZone {
        nonce: u128,
        built_on: Vec<(u128, Hash)>,
        applied: Vec<Hash>,
        /// Which credits applied (their index in `built_on`; credit `i` is transaction `tx{i + 1}`).
        applied_credits: Vec<usize>,
        fail_sends: u32,
        down: bool,
    }

    impl DropZone {
        fn apply(&mut self, i: usize) -> bool {
            let (state, to) = self.built_on[i];
            if state != self.nonce {
                return false;
            }
            self.nonce = state.wrapping_mul(31).wrapping_add(7);
            self.applied.push(to);
            self.applied_credits.push(i);
            true
        }
    }

    impl Credit for DropZone {
        async fn credit(&mut self, to: Hash, keys: Option<&OneTimeKeys>, _amount: u128) -> Result<String> {
            assert!(keys.is_some(), "the credit is sealed to the one-time account's keys");
            if self.down || self.fail_sends > 0 {
                self.fail_sends = self.fail_sends.saturating_sub(1);
                bail!("the sealed credit was not sent: error sending request: connection closed");
            }
            self.built_on.push((self.nonce, to));
            Ok(format!("tx{}", self.built_on.len()))
        }
        async fn drop_nonce(&mut self) -> Result<Option<u128>> {
            ensure!(!self.down, "syncing the relayer's LEZ wallet: connection refused");
            Ok(Some(self.nonce))
        }
        /// As `lez::Sequencer`'s: the zone's state now (its sync), checked against `on`, the credit built on it.
        async fn credit_on(&mut self, to: Hash, keys: &OneTimeKeys, amount: u128, on: u128) -> Result<Built> {
            ensure!(!self.down, "syncing the relayer's LEZ wallet: connection refused");
            if self.nonce != on {
                return Ok(Built::Moved(self.nonce));
            }
            self.credit(to, Some(keys), amount).await.map(Built::Sent)
        }
        /// Applied or in no block: a credit refused (built on a spent state) is never in one.
        async fn credit_fate(&mut self, tx: &str) -> Result<Option<bool>> {
            ensure!(!self.down, "getTransaction: connection refused");
            let i: usize = tx
                .strip_prefix("tx")
                .and_then(|i| i.parse().ok())
                .ok_or_else(|| anyhow!("{tx}: no credit of this zone"))?;
            Ok(self.applied_credits.contains(&(i - 1)).then_some(true))
        }
    }

    /// A zone in which a credit sent before lands at the start of the next `credit_on`, while its sync runs: the
    /// block that comes between the step's own check of the drop account and the credit's build (the second
    /// review's M1).
    #[derive(Default)]
    struct RacyZone {
        z: DropZone,
        apply_at_next_credit: Option<usize>,
    }

    impl Credit for RacyZone {
        async fn credit(&mut self, to: Hash, keys: Option<&OneTimeKeys>, amount: u128) -> Result<String> {
            self.z.credit(to, keys, amount).await
        }
        async fn drop_nonce(&mut self) -> Result<Option<u128>> {
            self.z.drop_nonce().await
        }
        async fn credit_on(&mut self, to: Hash, keys: &OneTimeKeys, amount: u128, on: u128) -> Result<Built> {
            if let Some(i) = self.apply_at_next_credit.take() {
                assert!(self.z.apply(i), "the earlier credit applies");
            }
            self.z.credit_on(to, keys, amount, on).await
        }
        async fn credit_fate(&mut self, tx: &str) -> Result<Option<bool>> {
            self.z.credit_fate(tx).await
        }
    }

    fn one_time(seed: u8) -> (OneTimeKeys, GasDropJournal) {
        let vpk = lee_core::encryption::ViewingPublicKey::from_seed(&[seed; 32], &[seed ^ 0x5a; 32]);
        let keys = OneTimeKeys { npk: [seed; 32], vpk: vpk.to_bytes().to_vec() };
        let j = GasDropJournal {
            root: [1; 32],
            chain_id: [2; 32],
            vault: [3; 20],
            nullifier: sha256(&[seed]),
            one_time_address: keys.account_id().unwrap(),
            relayer: [4; 32],
        };
        (keys, j)
    }

    fn terms(now: u64) -> DropTerms {
        DropTerms { amount: 50_000_000, now, drop_wait: 60, max_sends: 5, job_age: now - 100, max_job_age: 3_600 }
    }

    fn book_path(name: &str) -> std::path::PathBuf {
        // Inside cli/target/ (ignored by git); unit tests have no CARGO_TARGET_TMPDIR.
        let dir = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("target/unit-tmp/drop-journal").join(name);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir.join("drops.json")
    }

    fn in_flight(s: &DropStep) -> bool {
        matches!(s, DropStep::InFlight { reason } if temporary(&format!("in flight: {reason}")))
    }

    #[tokio::test]
    async fn a_failed_credit_is_sent_again_on_the_same_state_and_applied_once() {
        let (keys, j) = one_time(7);
        let path = book_path("failed");
        let (mut book, mut zone) = (DropBook::default(), DropZone { fail_sends: 1, ..DropZone::default() });
        let none = |_: &Hash| false;
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap();
        assert!(in_flight(&s), "{s:?}");
        let r = &DropBook::load(&path).unwrap().drops[&hx(&j.nullifier)];
        assert!(!r.settled && r.tx.starts_with("send failed") && r.sends == 1 && r.from_nonce == Some("0".into()));
        // Within --drop-wait nothing is sent; then it is sent again.
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(130)).await.unwrap();
        assert!(in_flight(&s) && zone.built_on.is_empty(), "{s:?}");
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(161)).await.unwrap();
        assert!(in_flight(&s) && zone.built_on.len() == 1, "{s:?}");
        assert!(zone.apply(0));
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(170)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx1".into(), sends: 2, resolved: true });
        assert_eq!(zone.applied, vec![j.one_time_address]);
        let again = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(400)).await;
        assert!(again.unwrap_err().to_string().contains("already had its drop"));
        assert_eq!(zone.built_on.len(), 1, "one credit sent after the failure, none after it applied");
    }

    #[tokio::test]
    async fn a_kill_between_the_record_and_the_send_resends_after_the_wait_and_applies_once() {
        let (keys, j) = one_time(8);
        let path = book_path("killed-unsent");
        let mut zone = DropZone { nonce: 41, ..DropZone::default() };
        // What a daemon killed inside the credit's send leaves: the record, nothing sent.
        let mut left = DropBook::default();
        left.record(
            &j.nullifier,
            DropRecord {
                one_time_address: hx(&j.one_time_address),
                amount: 50_000_000,
                at: 100,
                tx: "pending".into(),
                from_nonce: Some("41".into()),
                settled: false,
                sends: 1,
                sent_at: 100,
                txs: Vec::new(),
            },
        );
        left.save(&path).unwrap();
        let mut book = DropBook::load(&path).unwrap();
        let none = |_: &Hash| false;
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(120)).await.unwrap();
        assert!(in_flight(&s) && zone.built_on.is_empty(), "{s:?}");
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(161)).await.unwrap();
        assert!(in_flight(&s) && zone.built_on == vec![(41, j.one_time_address)], "{s:?}");
        assert!(zone.apply(0));
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(162)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx1".into(), sends: 2, resolved: true });
        assert_eq!(zone.applied.len(), 1);
    }

    #[tokio::test]
    async fn a_kill_after_the_send_books_the_credit_and_two_sends_apply_once() {
        let (keys, j) = one_time(9);
        let path = book_path("killed-sent");
        let mut zone = DropZone::default();
        let none = |_: &Hash| false;
        let mut book = DropBook::default();
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap();
        assert!(in_flight(&s) && zone.built_on.len() == 1, "{s:?}");
        // Killed; the credit applied meanwhile; restarted from the book on disk: booked, nothing sent again.
        assert!(zone.apply(0));
        let mut book = DropBook::load(&path).unwrap();
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(500)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx1".into(), sends: 1, resolved: true });
        assert_eq!(zone.built_on.len(), 1);
        // A credit sent, not applied in time, sent again: both built on the same state, LEZ applies one.
        let (keys2, j2) = one_time(10);
        let s = drop_step(&j2, &keys2, none, &mut book, &path, &mut zone, &terms(600)).await.unwrap();
        assert!(in_flight(&s));
        let s = drop_step(&j2, &keys2, none, &mut book, &path, &mut zone, &terms(661)).await.unwrap();
        assert!(in_flight(&s) && zone.built_on.len() == 3);
        assert_eq!(zone.built_on[1].0, zone.built_on[2].0, "the second send is built on the first one's state");
        assert!(zone.apply(1));
        assert!(!zone.apply(2), "the second credit spends a state the first spent: refused");
        let s = drop_step(&j2, &keys2, none, &mut book, &path, &mut zone, &terms(662)).await.unwrap();
        // The line names the credit that applied (the first of the two), as LEZ has it.
        assert_eq!(s, DropStep::Applied { tx: "tx2".into(), sends: 2, resolved: true });
        assert_eq!(zone.applied, vec![j.one_time_address, j2.one_time_address], "one credit per N");
    }

    /// The second review's race (its model test, turned into the regression): the first credit lands
    /// while the credit sent again syncs, after the step's own check found the drop account unmoved. Before the fix
    /// the second credit was built on the state the first had made, and both applied.
    #[tokio::test]
    async fn a_credit_landing_while_it_is_sent_again_is_found_and_nothing_more_is_built() {
        let (keys, j) = one_time(21);
        let path = book_path("race");
        let (mut book, mut zone) = (DropBook::default(), RacyZone::default());
        let none = |_: &Hash| false;
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap();
        assert!(in_flight(&s), "{s:?}");
        // --drop-wait has passed with the first credit not applied; it lands while the resend's credit syncs.
        zone.apply_at_next_credit = Some(0);
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(161)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx1".into(), sends: 1, resolved: true });
        let states: Vec<u128> = zone.z.built_on.iter().map(|(n, _)| *n).collect();
        assert_eq!(states, vec![0], "one credit built, on the recorded state; none on the state the first made");
        assert_eq!(zone.z.applied, vec![j.one_time_address], "one credit applied for this N");
        let r = &DropBook::load(&path).unwrap().drops[&hx(&j.nullifier)];
        assert!(r.settled && r.sends == 1 && r.tx == "tx1", "{r:?}");
    }

    /// Before its first credit the drop account moved (a credit a sequencer held for a drop given up earlier lands):
    /// nothing is built on the old state; the drop is recorded on the new one and sent next round.
    #[tokio::test]
    async fn a_drop_account_moved_before_the_first_credit_is_recorded_again_and_sent_on_the_new_state() {
        let (k1, j1) = one_time(22);
        let (k2, j2) = one_time(23);
        let path = book_path("moved-first");
        let (mut book, mut zone) = (DropBook::default(), RacyZone::default());
        let none = |_: &Hash| false;
        // A drop for N1 sent, then given up (its deposit claimed without it) with its credit still held somewhere.
        assert!(in_flight(&drop_step(&j1, &k1, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap()));
        let n1 = j1.nullifier;
        let claimed = move |n: &Hash| *n == n1;
        let s = drop_step(&j1, &k1, claimed, &mut book, &path, &mut zone, &terms(161)).await.unwrap();
        assert!(matches!(&s, DropStep::GivenUp { why, sends: 1 } if why.contains("claimed without it")), "{s:?}");
        // N2's first credit: the held credit of N1 lands during its sync.
        zone.apply_at_next_credit = Some(0);
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(200)).await.unwrap();
        assert!(matches!(&s, DropStep::InFlight { reason } if reason.contains("moved before its first credit")), "{s:?}");
        assert_eq!(zone.z.built_on.len(), 1, "nothing built for N2 on the state N1's credit spent");
        let r = DropBook::load(&path).unwrap().drops[&hx(&j2.nullifier)].clone();
        assert!(!r.settled && r.sends == 0 && r.from_nonce == Some(zone.z.nonce.to_string()), "{r:?}");
        // Next round: built on the new state, applied once.
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(201)).await.unwrap();
        assert!(in_flight(&s) && zone.z.built_on.len() == 2 && zone.z.built_on[1].0 == zone.z.nonce, "{s:?}");
        assert!(zone.z.apply(1));
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(202)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx2".into(), sends: 1, resolved: true });
        assert_eq!(zone.z.applied, vec![j1.one_time_address, j2.one_time_address]);
    }

    #[tokio::test]
    async fn one_drop_in_flight_at_a_time_and_a_drop_not_needed_is_given_up() {
        let (k1, j1) = one_time(11);
        let (k2, j2) = one_time(12);
        let path = book_path("one-at-a-time");
        let (mut book, mut zone) = (DropBook::default(), DropZone::default());
        let none = |_: &Hash| false;
        assert!(in_flight(&drop_step(&j1, &k1, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap()));
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(101)).await.unwrap();
        assert!(matches!(&s, DropStep::InFlight { reason } if reason.contains("one drop at a time")), "{s:?}");
        assert_eq!(zone.built_on.len(), 1, "nothing sent for the second N while the first is in flight");
        // N1 claimed without this relayer's credit (which never applied): given up once --drop-wait has passed.
        let n1 = j1.nullifier;
        let claimed = move |n: &Hash| *n == n1;
        assert!(in_flight(&drop_step(&j1, &k1, claimed, &mut book, &path, &mut zone, &terms(130)).await.unwrap()));
        let s = drop_step(&j1, &k1, claimed, &mut book, &path, &mut zone, &terms(161)).await.unwrap();
        assert!(matches!(&s, DropStep::GivenUp { why, sends: 1 } if why.contains("claimed without it")), "{s:?}");
        assert!(book.in_flight().is_none());
        // N2 now goes; past --max-job-age with nothing applied it is given up too.
        assert!(in_flight(&drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(170)).await.unwrap()));
        let late = DropTerms { job_age: 3_600, ..terms(240) };
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &late).await.unwrap();
        assert!(matches!(&s, DropStep::GivenUp { why, .. } if why.contains("--max-job-age")), "{s:?}");
        assert!(zone.applied.is_empty() && book.in_flight().is_none());
        let again = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(300)).await;
        assert!(again.unwrap_err().to_string().contains("already had its drop"));
    }

    /// The second review's L4: a drop whose credit keeps failing is given up `--drop-wait` after its last allowed
    /// send, and the next drop goes.
    #[tokio::test]
    async fn a_drop_failing_every_send_is_given_up_after_its_last_send_and_the_next_drop_goes() {
        let (k1, j1) = one_time(24);
        let (k2, j2) = one_time(25);
        let path = book_path("cap");
        let (mut book, mut zone) = (DropBook::default(), DropZone { fail_sends: 100, ..DropZone::default() });
        let none = |_: &Hash| false;
        let mut now = 100;
        for _ in 0..5 {
            assert!(in_flight(&drop_step(&j1, &k1, none, &mut book, &path, &mut zone, &terms(now)).await.unwrap()));
            now += 61;
        }
        assert_eq!(zone.fail_sends, 95, "five sends of N1");
        let s = drop_step(&j1, &k1, none, &mut book, &path, &mut zone, &terms(now)).await.unwrap();
        assert!(matches!(&s, DropStep::GivenUp { why, sends: 5 } if why.contains("--drop-max-sends")), "{s:?}");
        zone.fail_sends = 0;
        assert!(in_flight(&drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(now)).await.unwrap()));
        assert!(zone.apply(0));
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(now + 1)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx1".into(), sends: 1, resolved: true });
        assert_eq!(zone.applied, vec![j2.one_time_address]);
    }

    /// A drop left in flight with its job gone (refused at --max-job-age while the zone failed) is settled by the next
    /// drop once it is older than --max-job-age and --drop-wait, instead of holding every later drop back.
    #[tokio::test]
    async fn a_drop_left_in_flight_past_the_job_age_does_not_hold_later_drops_back() {
        let (k1, j1) = one_time(26);
        let (k2, j2) = one_time(27);
        let path = book_path("orphan");
        let (mut book, mut zone) = (DropBook::default(), DropZone { fail_sends: 1, ..DropZone::default() });
        let none = |_: &Hash| false;
        assert!(in_flight(&drop_step(&j1, &k1, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap()));
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(3_000)).await.unwrap();
        assert!(matches!(&s, DropStep::InFlight { reason } if reason.contains("one drop at a time")), "{s:?}");
        assert!(in_flight(&drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(3_761)).await.unwrap()));
        let r1 = &book.drops[&hx(&j1.nullifier)];
        assert!(r1.settled && r1.tx.starts_with("given up, nothing applied (in flight past"), "{r1:?}");
        assert_eq!(zone.built_on, vec![(0, j2.one_time_address)]);
    }

    #[tokio::test]
    async fn a_zone_that_fails_while_a_drop_is_resolved_loses_nothing() {
        let (keys, j) = one_time(13);
        let path = book_path("zone-down");
        let (mut book, mut zone) = (DropBook::default(), DropZone::default());
        let none = |_: &Hash| false;
        assert!(in_flight(&drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap()));
        zone.down = true;
        let e = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(200)).await.unwrap_err();
        assert!(temporary(&format!("{e:#}")), "the zone's failure is retried: {e:#}");
        assert_eq!(DropBook::load(&path).unwrap().drops[&hx(&j.nullifier)].sends, 1, "the record unchanged");
        zone.down = false;
        assert!(zone.apply(0));
        let s = drop_step(&j, &keys, none, &mut book, &path, &mut zone, &terms(201)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx1".into(), sends: 1, resolved: true });
        // A book written before the journal: its drops are settled (one per N, as before).
        let old: DropBook = serde_json::from_str(
            r#"{"drops":{"0xaa":{"one_time_address":"0xbb","amount":5,"at":1,"tx":"failed: x"}}}"#,
        )
        .unwrap();
        assert!(old.drops["0xaa"].settled && old.in_flight().is_none());
    }

    /// An independent review's M3: a credit of a drop given up, landing after the next drop's credit was sent on the same
    /// state, moved the drop account as that drop's own credit would, and the next drop was booked applied (its job in
    /// done/) though its own credit, on the state the late one spent, could never apply. The move is now settled from the
    /// credits' transactions: the late credit is booked to the drop given up; the next drop stays in flight, is recorded
    /// again on the new state and sent there, and is booked applied only from its own credit. With no transaction to
    /// tell whose credit applied, nothing is booked.
    #[tokio::test]
    async fn a_late_credit_of_a_drop_given_up_is_not_booked_to_the_next_drop() {
        let (k1, j1) = one_time(29);
        let (k2, j2) = one_time(30);
        let path = book_path("late-credit");
        let (mut book, mut zone) = (DropBook::default(), DropZone::default());
        let none = |_: &Hash| false;
        // A's credit sent and not applied; A given up (its deposit claimed without it), its credit still held.
        assert!(in_flight(&drop_step(&j1, &k1, none, &mut book, &path, &mut zone, &terms(100)).await.unwrap()));
        let n1 = j1.nullifier;
        let claimed = move |n: &Hash| *n == n1;
        let s = drop_step(&j1, &k1, claimed, &mut book, &path, &mut zone, &terms(161)).await.unwrap();
        assert!(matches!(&s, DropStep::GivenUp { .. }), "{s:?}");
        // B's credit, built on the same state as A's (nothing has applied since).
        assert!(in_flight(&drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(200)).await.unwrap()));
        assert_eq!(zone.built_on.len(), 2);
        assert_eq!(zone.built_on[0].0, zone.built_on[1].0, "both credits on one state");
        // A's held credit lands; B's, on the state A's spent, never can.
        assert!(zone.apply(0));
        assert!(!zone.apply(1));
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(201)).await.unwrap();
        assert!(!matches!(s, DropStep::Applied { .. }), "B was booked applied on A's late credit: {s:?}");
        assert!(in_flight(&s), "B stays in flight: {s:?}");
        let b = DropBook::load(&path).unwrap().drops[&hx(&j2.nullifier)].clone();
        assert!(!b.settled && b.sends == 0 && b.from_nonce == Some(zone.nonce.to_string()), "{b:?}");
        let a = DropBook::load(&path).unwrap().drops[&hx(&j1.nullifier)].clone();
        assert!(a.settled && a.tx.starts_with("applied late") && a.tx.contains("tx1"), "A's late credit is A's: {a:?}");
        // B is sent on the new state and booked from its own credit: one credit applied per N.
        assert!(in_flight(&drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(202)).await.unwrap()));
        assert_eq!(zone.built_on.len(), 3);
        assert_eq!(zone.built_on[2].0, zone.nonce);
        assert!(zone.apply(2));
        let s = drop_step(&j2, &k2, none, &mut book, &path, &mut zone, &terms(203)).await.unwrap();
        assert_eq!(s, DropStep::Applied { tx: "tx3".into(), sends: 1, resolved: true });
        assert_eq!(zone.applied, vec![j1.one_time_address, j2.one_time_address]);
        // C, whose send's answer was lost, and D, given up on the same state with a send that failed: the account moves
        // and no known transaction applied. Either may have moved it: neither is booked.
        let (k3, j3) = one_time(31);
        let (k4, j4) = one_time(32);
        let state = zone.nonce.to_string();
        let lost = |sends, settled, tx: &str| DropRecord {
            one_time_address: String::new(),
            amount: 50_000_000,
            at: 300,
            tx: tx.into(),
            from_nonce: Some(state.clone()),
            settled,
            sends,
            sent_at: 300,
            txs: Vec::new(),
        };
        book.record(
            &j4.nullifier,
            lost(1, true, "given up, nothing applied (x); last: send failed: connection closed"),
        );
        book.record(
            &j3.nullifier,
            DropRecord { one_time_address: hx(&j3.one_time_address), ..lost(1, false, "pending") },
        );
        book.save(&path).unwrap();
        zone.nonce += 1;
        let s = drop_step(&j3, &k3, none, &mut book, &path, &mut zone, &terms(310)).await.unwrap();
        assert!(matches!(&s, DropStep::Unattributed { reason } if reason.contains("not booked")), "{s:?}");
        assert!(!DropBook::load(&path).unwrap().drops[&hx(&j3.nullifier)].settled, "nothing booked");
        let _ = k4;
    }

    /// The second review's L6: a viewing key in hex that is not a key is the job's fault: refused, not retried.
    #[tokio::test]
    async fn a_viewing_key_that_does_not_decode_is_refused() {
        let (mut keys, j) = one_time(28);
        keys.vpk = vec![0xff; 7];
        let path = book_path("bad-vpk");
        let (mut book, mut zone) = (DropBook::default(), DropZone::default());
        let e = drop_step(&j, &keys, |_: &Hash| false, &mut book, &path, &mut zone, &terms(100)).await.unwrap_err();
        assert!(!temporary(&format!("{e:#}")) && format!("{e:#}").contains("viewing key"), "{e:#}");
        assert!(book.drops.is_empty() && zone.built_on.is_empty());
    }
}
