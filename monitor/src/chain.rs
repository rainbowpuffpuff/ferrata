//! The Ethereum side: the vault's events, the views the monitor reads, and its three transactions
//! (`cancelCandidate`, `pauseCheckpoints`, and `revokeFrom` when its key is the freeze authority), sent with the
//! watcher key over `--rpc` (the plain path) or through Logos Core's `tx_sender_module` (`--send-via logos`,
//! [`crate::logos_send`]).

// The event constructors `sol!` generates take one argument per field.
#![allow(clippy::too_many_arguments)]

use alloy::{
    consensus::Transaction as _,
    eips::BlockId,
    network::{EthereumWallet, TransactionBuilder as _},
    primitives::{Address, Bytes, B256, U256},
    providers::{DynProvider, Provider, ProviderBuilder},
    rpc::types::{Filter, TransactionRequest},
    signers::local::PrivateKeySigner,
    sol,
    sol_types::{SolCall, SolEvent},
};
use anyhow::{anyhow, bail, ensure, Context, Result};

use crate::check::{Candidate, Rule};
use crate::logos_send::{Outcome, Route, Via};
use crate::node::H32;

sol! {
    interface IFerrataVault {
        event CandidateSubmitted(
            bytes32 indexed newState,
            bytes32 indexed parentState,
            bytes32 burnRoot,
            uint64 burnCount,
            uint64 importedLeafCount,
            bool sunset,
            uint256 deltaAtSubmit,
            uint64 tipId,
            bytes32 tipHash,
            uint32 n,
            uint32 t
        );
        event CheckpointFinalized(
            uint256 indexed index,
            bytes32 indexed newState,
            bytes32 parentState,
            bytes32 burnRoot,
            uint64 burnCount,
            uint64 importedLeafCount,
            bool sunset,
            uint64 tipId,
            bytes32 tipHash,
            uint32 n,
            uint32 t
        );
        event CandidateCancelled(bytes32 indexed newState, uint64 tipId, bytes32 tipHash);
        event CheckpointsRevoked(uint256 indexed fromIndex, uint256 toIndex, bytes32 restoredState);

        function mode() external view returns (uint8);
        function turnSeconds() external view returns (uint256);
        function finalState() external view returns (bytes32);
        function freezeAuthority() external view returns (address);
        function watchers(uint256 i) external view returns (address);
        function candidates(bytes32 newState) external view returns (
            bytes32 journalDigest,
            bytes32 tipHash,
            uint64 tipId,
            uint32 t,
            uint48 submittedAt,
            uint32 deltaAtSubmit,
            uint64 epoch,
            address prover
        );
        function checkpoints(uint256 i) external view returns (
            bytes32 parentState,
            bytes32 newState,
            bytes32 burnRoot,
            uint64 burnCount,
            uint64 importedLeafCount,
            bool sunset,
            bool revoked,
            uint64 parentImportedLeafCount,
            bool parentSunset,
            uint64 finalizedAt,
            address prover
        );
        function revokeWindow() external view returns (uint256);
        function checkpointsFrozenUntil() external view returns (uint256);
        function lezConfigId() external view returns (bytes32);
        function genesisState() external view returns (bytes32);
        function nMin() external view returns (uint32);
        function tMin() external view returns (uint32);
        function cancelCandidate(bytes32 newState) external;
        function pauseCheckpoints() external;
        function revokeFrom(uint256 index) external;
    }
}

/// A vault event the monitor follows, in log order. `log_index` with `block` is the log's position: the daemon reads
/// recent blocks again at every poll, and the position tells an event it has applied from a later one.
#[derive(Clone, Debug)]
pub enum VaultEvent {
    /// `submitted_at` is filled from the vault's `candidates` when the monitor first checks it.
    Submitted {
        candidate: Candidate,
        block: u64,
        log_index: u64,
    },
    Finalized {
        index: u64,
        candidate: Candidate,
        block: u64,
        log_index: u64,
    },
    Cancelled {
        new_state: H32,
        block: u64,
        tx: Option<B256>,
        log_index: u64,
    },
    Revoked {
        from_index: u64,
        to_index: u64,
        block: u64,
    },
}

/// A candidate as the vault stores it.
#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OnChain {
    pub submitted_at: u64,
    pub delta_at_submit: u64,
    pub tip_id: u64,
    pub tip_hash: H32,
    pub t: u32,
    /// The sha256 of the checkpoint journal the candidate's proof was verified against: the event's fields are the
    /// stored candidate's only when the event's journal hashes to it ([`journal_digest_matches`]). Zero in a state file
    /// written before it was kept.
    #[serde(default)]
    pub journal_digest: H32,
    /// The checkpoint-fee recipient the vault stored beside it (word 17 of a LEZ v0.4.0 journal).
    #[serde(default)]
    pub prover: H20,
}

/// A 20-byte address in the state file (`0x` + 40 hex digits).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct H20(pub Address);

/// What binds a candidate's event to the journal digest the vault stored: the vault's immutables, read once at start.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct JournalBinding {
    pub chain_id: u64,
    pub vault: Address,
    pub lez_config_id: H32,
    pub n_min: u32,
    pub t_min: u32,
}

/// The vault's 17-word checkpoint journal of candidate `c` (`FerrataVault._checkpointDigest` with `echoNonce` 0, as a
/// candidate is submitted; the words of the relayer's `checkpoint_journal`).
pub fn checkpoint_journal(b: &JournalBinding, c: &Candidate) -> Vec<u8> {
    let word = |n: u64| {
        let mut w = [0u8; 32];
        w[24..].copy_from_slice(&n.to_be_bytes());
        w
    };
    let mut j = Vec::with_capacity(17 * 32);
    j.extend_from_slice(&<sha2::Sha256 as sha2::Digest>::digest(b"ferrata/vault/checkpoint/v3"));
    j.extend_from_slice(&word(b.chain_id));
    j.extend_from_slice(&[[0u8; 12].as_slice(), b.vault.as_slice()].concat());
    j.extend_from_slice(&b.lez_config_id.0);
    j.extend_from_slice(&word(u64::from(b.n_min)));
    j.extend_from_slice(&word(u64::from(b.t_min)));
    for h in [c.parent_state, c.new_state, c.burn_root] {
        j.extend_from_slice(&h.0);
    }
    j.extend_from_slice(&word(c.burn_count));
    j.extend_from_slice(&word(c.imported_leaf_count));
    j.extend_from_slice(&word(u64::from(c.sunset)));
    j.extend_from_slice(&[0u8; 32]);
    j.extend_from_slice(&word(c.tip_id));
    j.extend_from_slice(&c.tip_hash.0);
    j.extend_from_slice(&word(u64::from(c.n)));
    j.extend_from_slice(&word(u64::from(c.t)));
    j
}

/// Whether the vault's stored digest is that of candidate `c`'s journal: FerrataVault's 17 words, or
/// FerrataVaultV040's 18 (the 17 then the stored prover, internal review F-1). The preimages differ in length, so
/// neither can stand for the other.
pub fn journal_digest_matches(b: &JournalBinding, c: &Candidate, o: &OnChain) -> bool {
    use sha2::Digest as _;
    let journal = checkpoint_journal(b, c);
    let mut prover = [0u8; 32];
    prover[12..].copy_from_slice(o.prover.0.as_slice());
    let v040 = [journal.as_slice(), &prover].concat();
    sha2::Sha256::digest(&journal).as_slice() == o.journal_digest.0
        || sha2::Sha256::digest(&v040).as_slice() == o.journal_digest.0
}

/// What a transaction attempt came to.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Sent {
    /// Mined and succeeded: transaction hash, block number, block time, and the path it went by.
    Mined { tx: B256, block: u64, time: u64, via: Via },
    /// Not needed any more (the candidate is gone, the checkpoint already revoked).
    Moot,
}

/// A transaction this monitor signed and broadcast on the plain path and has not yet seen mined. An independent
/// review of the integrated monitor (30 November 2026), H1: a send waited for its receipt inside the poll (up to
/// `--tx-timeout`, 180 s), so one cancellation that was underpriced or otherwise stuck held up the decision on every
/// candidate after it, and a later poll's send of the same call took the next nonce and waited behind the stuck one.
/// Now the send returns once broadcast; the daemon keeps this record (in the state file, so a restart drives it on),
/// looks for its receipt at every poll ([`Chain::landing`]) and replaces it at the same nonce with higher fees while it
/// is not mined ([`Chain::replace`]).
#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct InFlight {
    /// The vault function (`cancelCandidate`, `pauseCheckpoints`, `revokeFrom`).
    pub label: String,
    pub input: Bytes,
    pub nonce: u64,
    pub gas: u64,
    pub max_fee_per_gas: u128,
    pub max_priority_fee_per_gas: u128,
    /// Every transaction broadcast at `nonce` for this call, the first one first: any of them mined does it.
    pub hashes: Vec<B256>,
    /// Wall-clock second the latest fee fields were first sent (the first send or a replacement).
    pub sent_at: u64,
    /// Wall-clock second of the last send of the latest transaction (a send again, as it is, counts).
    #[serde(default)]
    pub tried_at: u64,
    /// The last send of the latest transaction failed (no funds, a node that refused it, a lost answer): it is sent
    /// again at the next look, not a slot later, if the node does not know it.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub send_failed: bool,
    /// The poll (the state file's poll count) of the last failed send: sent again at a later poll, not in the same one.
    #[serde(default)]
    pub tried_poll: u64,
    /// The node refused its last send for its price (underpriced, below the base fee): priced again REPLACE_AFTER after
    /// its fees were first sent, though the node does not hold it. A refusal for anything else (no funds) keeps the
    /// fees: raising them at every refusal took them to the ceiling, where nothing was sent again (a fresh review of
    /// these fixes).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub price_refused: bool,
    /// The account that signed it: a record of another key (the monitor restarted on this state file with another
    /// watcher key) holds no nonce of this one's and is dropped, alerted.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub from: Option<Address>,
    /// The alert fields the daemon raises with the outcome (the candidate and the reason, the pause's cause).
    #[serde(default)]
    pub alert: serde_json::Value,
}

/// Where an [`InFlight`] transaction stands at one look.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Landing {
    /// One of its transactions is mined and succeeded ([`Sent::Mined`]).
    Mined(Sent),
    /// One of its transactions is mined and reverted.
    Reverted(B256),
    /// Its nonce was taken by a transaction that is none of its own (the same key used elsewhere): the call was not
    /// made, and the daemon decides again.
    NonceTaken,
    /// None of its transactions is mined yet.
    Pending,
}

/// How a duty began: done already (the Logos route waits for its receipt; nothing was needed), or, on the plain path,
/// signed and made ready: the daemon keeps it, then transmits it ([`Chain::prepare`]).
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Start {
    Done(Sent),
    InFlight(InFlight),
}

/// Seconds a plain transaction may stay unmined before it is replaced at its nonce: two Ethereum slots.
pub const REPLACE_AFTER: u64 = 24;

/// Seconds after its last send that a kept transaction the node does not know (a send that failed or whose answer was
/// lost, a crash before the send, a transaction the node dropped) is sent again as it is: one slot.
pub const RESEND_AFTER: u64 = 12;

/// The default ceiling of `maxFeePerGas`, for a first send and for every replacement (`--max-fee-per-gas`): 1,000 gwei.
pub const DEFAULT_MAX_FEE_PER_GAS: u128 = 1_000_000_000_000;

/// Whether a send's error is a refusal for its price (geth's, anvil's and providers' wordings): the one kind a higher
/// fee answers.
pub fn price_refusal(e: &anyhow::Error) -> bool {
    let m = format!("{e:#}").to_lowercase();
    [
        "underpriced",
        "base fee",
        "basefee",
        "fee cap",
        "feecap",
        "price too low",
        "tip too low",
        "fee too low",
        "fee per gas less than",
        "gasprice is less than",
        "gas price is less than",
    ]
    .iter()
    .any(|w| m.contains(w))
}

/// The block a transaction is in on the node's chain now, if any (its receipt's).
pub async fn receipt_block(p: &DynProvider, hash: B256) -> Result<Option<u64>> {
    Ok(p.get_transaction_receipt(hash).await?.and_then(|r| r.block_number))
}

/// A fee field raised for a replacement: 12.5% more, rounded up (nodes refuse a replacement below 10% more on both).
pub fn bumped(fee: u128) -> u128 {
    fee.saturating_add(fee.div_ceil(8))
}

pub struct Chain {
    pub p: DynProvider,
    pub vault: Address,
    /// The configured chain, re-read immediately before every signing or send route.
    pub chain_id: u64,
    /// The monitor's own address, when it holds a key.
    pub me: Option<Address>,
    /// Through Logos Core (`logos`): how long a transaction the module broadcast may stay unmined before the poll gives
    /// up on it (alerted; the next poll looks at the vault again). The plain path never waits for a receipt
    /// ([`InFlight`]).
    pub tx_timeout: std::time::Duration,
    /// `--send-via logos`: the transactions go through Logos Core's `tx_sender_module` from this account.
    pub logos: Option<Route>,
    /// The highest `maxFeePerGas` a plain transaction is signed with, first send or replacement (wei).
    pub max_fee_per_gas: u128,
    /// The watcher key, for the plain path's transactions signed here before they are kept and sent ([`InFlight`]).
    pub wallet: Option<EthereumWallet>,
}

fn h(b: B256) -> H32 {
    H32(b.0)
}

fn decode_pending(r: IFerrataVault::candidatesReturn) -> Option<OnChain> {
    if r.submittedAt.to::<u64>() == 0 {
        return None;
    }
    Some(OnChain {
        submitted_at: r.submittedAt.to::<u64>(),
        delta_at_submit: u64::from(r.deltaAtSubmit),
        tip_id: r.tipId,
        tip_hash: h(r.tipHash),
        t: r.t,
        journal_digest: h(r.journalDigest),
        prover: H20(r.prover),
    })
}

/// The provider the monitor sends with: gas estimation, the chain id and, at every send, the node's pending nonce
/// (internal review of 27 November 2026, C-1). alloy's recommended fillers cache the nonce and count it up at every
/// fill, failed sends included, without asking the node again: after one send that failed once its nonce was filled,
/// every later cancel, pause or revoke went out one number too high and waited behind a gap for good; and a
/// transaction the same key sent elsewhere (the Logos module, an operator) made the next one reuse a number.
pub fn signing_provider(url: &str, signer: PrivateKeySigner) -> Result<DynProvider> {
    Ok(signing_provider_over(http_client(url)?, signer))
}

/// [`signing_provider`]'s fillers over any RPC client (the tests' stand-in transport). The chain-id filler only fills
/// a request that names no chain: [`Chain::send`] names the pinned one, so the id signed is never the RPC's answer.
pub fn signing_provider_over(client: alloy::rpc::client::RpcClient, signer: PrivateKeySigner) -> DynProvider {
    ProviderBuilder::new()
        .disable_recommended_fillers()
        .with_gas_estimation()
        .with_simple_nonce_management()
        .fetch_chain_id()
        .wallet(EthereumWallet::from(signer))
        .connect_client(client)
        .erased()
}

/// The longest any one RPC request may take: a request the endpoint accepts and never answers then fails, as a failed
/// poll (poll-failed, critical after five minutes), instead of holding the loop and its alert retries for good (an
/// independent review's M-1). Long enough for an `eth_getLogs` over a log chunk; a send's receipt wait is bounded on
/// its own (`--tx-timeout`).
pub const RPC_REQUEST_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(60);

/// An HTTP JSON-RPC client whose every request is bounded by `timeout`.
pub fn http_client_with(url: &str, timeout: std::time::Duration) -> Result<alloy::rpc::client::RpcClient> {
    let url: alloy::transports::http::reqwest::Url = url.parse().with_context(|| format!("not a URL: {url}"))?;
    let client = alloy::transports::http::reqwest::Client::builder().timeout(timeout).build()?;
    let http = alloy::transports::http::Http::with_client(client, url);
    let is_local = http.guess_local();
    Ok(alloy::rpc::client::ClientBuilder::default().transport(http, is_local))
}

/// [`http_client_with`] at [`RPC_REQUEST_TIMEOUT`]: the monitor's every provider.
pub fn http_client(url: &str) -> Result<alloy::rpc::client::RpcClient> {
    http_client_with(url, RPC_REQUEST_TIMEOUT)
}

impl Chain {
    pub fn connect(url: &str, vault: Address, chain_id: u64, signer: Option<PrivateKeySigner>) -> Result<Self> {
        Ok(Self::connect_client(http_client(url)?, vault, chain_id, signer))
    }

    /// [`Chain::connect`] over any RPC client: the monitor's own HTTP client, or Logos Core's `eth_rpc_module`
    /// (`crate::logos_eth::client`, `--eth-via eth_rpc_module`).
    pub fn connect_client(
        client: alloy::rpc::client::RpcClient,
        vault: Address,
        chain_id: u64,
        signer: Option<PrivateKeySigner>,
    ) -> Self {
        let me = signer.as_ref().map(PrivateKeySigner::address);
        let wallet = signer.clone().map(EthereumWallet::from);
        let p = match signer {
            Some(s) => signing_provider_over(client, s),
            None => ProviderBuilder::new().connect_client(client).erased(),
        };
        Self {
            p,
            vault,
            chain_id,
            me,
            tx_timeout: std::time::Duration::from_secs(180),
            logos: None,
            max_fee_per_gas: DEFAULT_MAX_FEE_PER_GAS,
            wallet,
        }
    }

    pub async fn require_chain(&self) -> Result<u64> {
        let actual = self.p.get_chain_id().await?;
        anyhow::ensure!(
            actual == self.chain_id,
            "the Ethereum RPC serves chain {actual}, not the configured chain {}: refusing to sign or send",
            self.chain_id
        );
        Ok(actual)
    }

    async fn view_inner<C: SolCall>(&self, call: C, block: BlockId) -> Result<C::Return> {
        let tx = TransactionRequest::default().with_to(self.vault).with_input(call.abi_encode());
        let out = self.p.call(tx).block(block).await.map_err(|e| anyhow!("eth_call {}: {e}", C::SIGNATURE))?;
        C::abi_decode_returns(&out).map_err(|e| anyhow!("{} returned something else: {e}", C::SIGNATURE))
    }

    pub async fn view<C: SolCall>(&self, call: C) -> Result<C::Return> {
        self.view_inner(call, BlockId::latest()).await
    }

    /// A vault read as it was at exactly `block`; never let a load balancer substitute its latest block.
    pub async fn view_at<C: SolCall>(&self, call: C, block: u64) -> Result<C::Return> {
        self.view_inner(call, BlockId::number(block)).await
    }

    /// The latest block's number and time (the monitor's clock is the chain's).
    pub async fn head(&self) -> Result<(u64, u64)> {
        let b = self.p.get_block(BlockId::latest()).await?.context("no latest block")?;
        Ok((b.header.number, b.header.timestamp))
    }

    pub async fn rule(&self) -> Result<Rule> {
        match self.view(IFerrataVault::modeCall {}).await? {
            0 => Ok(Rule::A),
            1 => Ok(Rule::B),
            m => bail!("the vault reports mode {m}"),
        }
    }

    pub async fn turn_seconds(&self) -> Result<u64> {
        Ok(self.view(IFerrataVault::turnSecondsCall {}).await?.to::<u64>())
    }

    pub async fn revoke_window(&self) -> Result<u64> {
        Ok(self.view(IFerrataVault::revokeWindowCall {}).await?.to::<u64>())
    }

    pub async fn final_state(&self) -> Result<H32> {
        Ok(h(self.view(IFerrataVault::finalStateCall {}).await?))
    }

    pub async fn final_state_at(&self, block: u64) -> Result<H32> {
        Ok(h(self.view_at(IFerrataVault::finalStateCall {}, block).await?))
    }

    pub async fn lez_config_id(&self) -> Result<H32> {
        Ok(h(self.view(IFerrataVault::lezConfigIdCall {}).await?))
    }

    /// The checkpoint state the vault was deployed with: it binds the channel's keys at T0.
    pub async fn genesis_state(&self) -> Result<H32> {
        Ok(h(self.view(IFerrataVault::genesisStateCall {}).await?))
    }

    /// The vault's immutables a candidate's journal digest covers ([`JournalBinding`]).
    pub async fn journal_binding(&self) -> Result<JournalBinding> {
        Ok(JournalBinding {
            chain_id: self.chain_id,
            vault: self.vault,
            lez_config_id: self.lez_config_id().await?,
            n_min: self.view(IFerrataVault::nMinCall {}).await?,
            t_min: self.view(IFerrataVault::tMinCall {}).await?,
        })
    }

    pub async fn freeze_authority(&self) -> Result<Address> {
        self.view(IFerrataVault::freezeAuthorityCall {}).await
    }

    pub async fn watchers(&self) -> Result<Vec<Address>> {
        let mut out = Vec::new();
        for i in 0..3u64 {
            out.push(self.view(IFerrataVault::watchersCall { i: U256::from(i) }).await?);
        }
        Ok(out)
    }

    pub async fn checkpoints_frozen_until(&self) -> Result<u64> {
        Ok(self.view(IFerrataVault::checkpointsFrozenUntilCall {}).await?.to::<u64>())
    }

    /// [`Self::checkpoints_frozen_until`] as it was at exactly `block`.
    pub async fn checkpoints_frozen_until_at(&self, block: u64) -> Result<u64> {
        Ok(self.view_at(IFerrataVault::checkpointsFrozenUntilCall {}, block).await?.to::<u64>())
    }

    /// The pending candidate at `new_state`, if any.
    pub async fn pending(&self, new_state: H32) -> Result<Option<OnChain>> {
        let r = self.view(IFerrataVault::candidatesCall { newState: B256::from(new_state.0) }).await?;
        Ok(decode_pending(r))
    }

    /// The candidate and [`Self::final_state_at`] in one daemon pass use the same explicit block.
    pub async fn pending_at(&self, new_state: H32, block: u64) -> Result<Option<OnChain>> {
        let r = self.view_at(IFerrataVault::candidatesCall { newState: B256::from(new_state.0) }, block).await?;
        Ok(decode_pending(r))
    }

    /// Whether checkpoint `index` is revoked, and when it was finalised.
    pub async fn checkpoint(&self, index: u64) -> Result<(bool, u64)> {
        let r = self.view(IFerrataVault::checkpointsCall { i: U256::from(index) }).await?;
        Ok((r.revoked, r.finalizedAt))
    }

    /// [`Self::checkpoint`] as it was at exactly `block`.
    pub async fn checkpoint_at(&self, index: u64, block: u64) -> Result<(bool, u64)> {
        let r = self.view_at(IFerrataVault::checkpointsCall { i: U256::from(index) }, block).await?;
        Ok((r.revoked, r.finalizedAt))
    }

    /// The vault's events in blocks `from..=to`, in log order, in chunks of `chunk` blocks.
    pub async fn events(&self, from: u64, to: u64, chunk: u64) -> Result<Vec<VaultEvent>> {
        let mut out = Vec::new();
        let mut start = from;
        while start <= to {
            let end = (start + chunk.max(1) - 1).min(to);
            let filter = Filter::new()
                .address(self.vault)
                .event_signature(vec![
                    IFerrataVault::CandidateSubmitted::SIGNATURE_HASH,
                    IFerrataVault::CheckpointFinalized::SIGNATURE_HASH,
                    IFerrataVault::CandidateCancelled::SIGNATURE_HASH,
                    IFerrataVault::CheckpointsRevoked::SIGNATURE_HASH,
                ])
                .from_block(start)
                .to_block(end);
            let mut logs = self.p.get_logs(&filter).await.with_context(|| format!("eth_getLogs {start}..{end}"))?;
            logs.sort_by_key(|l| (l.block_number, l.log_index));
            for log in logs {
                let block = log.block_number.unwrap_or(end);
                let log_index = log.log_index.unwrap_or_default();
                let topic = log.topic0().copied().unwrap_or_default();
                if topic == IFerrataVault::CandidateSubmitted::SIGNATURE_HASH {
                    let e = log.log_decode::<IFerrataVault::CandidateSubmitted>()?.inner.data;
                    out.push(VaultEvent::Submitted {
                        candidate: Candidate {
                            new_state: h(e.newState),
                            parent_state: h(e.parentState),
                            burn_root: h(e.burnRoot),
                            burn_count: e.burnCount,
                            imported_leaf_count: e.importedLeafCount,
                            sunset: e.sunset,
                            delta_at_submit: e.deltaAtSubmit.to::<u64>(),
                            tip_id: e.tipId,
                            tip_hash: h(e.tipHash),
                            n: e.n,
                            t: e.t,
                            submitted_at: 0,
                        },
                        block,
                        log_index,
                    });
                } else if topic == IFerrataVault::CheckpointFinalized::SIGNATURE_HASH {
                    let e = log.log_decode::<IFerrataVault::CheckpointFinalized>()?.inner.data;
                    out.push(VaultEvent::Finalized {
                        index: e.index.to::<u64>(),
                        candidate: Candidate {
                            new_state: h(e.newState),
                            parent_state: h(e.parentState),
                            burn_root: h(e.burnRoot),
                            burn_count: e.burnCount,
                            imported_leaf_count: e.importedLeafCount,
                            sunset: e.sunset,
                            delta_at_submit: 0,
                            tip_id: e.tipId,
                            tip_hash: h(e.tipHash),
                            n: e.n,
                            t: e.t,
                            submitted_at: 0,
                        },
                        block,
                        log_index,
                    });
                } else if topic == IFerrataVault::CandidateCancelled::SIGNATURE_HASH {
                    let e = log.log_decode::<IFerrataVault::CandidateCancelled>()?.inner.data;
                    out.push(VaultEvent::Cancelled {
                        new_state: h(e.newState),
                        block,
                        tx: log.transaction_hash,
                        log_index,
                    });
                } else if topic == IFerrataVault::CheckpointsRevoked::SIGNATURE_HASH {
                    let e = log.log_decode::<IFerrataVault::CheckpointsRevoked>()?.inner.data;
                    out.push(VaultEvent::Revoked {
                        from_index: e.fromIndex.to::<u64>(),
                        to_index: e.toIndex.to::<u64>(),
                        block,
                    });
                }
            }
            start = end + 1;
        }
        Ok(out)
    }

    /// Simulates, then sends and waits for one confirmation. A revert in simulation is an error. With `--send-via
    /// logos` the transaction goes through `tx_sender_module`; one it did not broadcast, and one it cannot account for
    /// ([`Outcome::Unknown`]: `stuck`, failed after its leg began to leave, not withdrawn, a request it no longer
    /// holds), goes the plain way when the monitor holds the watcher key too (the fallback), and is an error
    /// otherwise (retried at the next poll). The plain send takes the node's next nonce: when it goes through, that
    /// fills a number the module burnt without broadcasting (its ledger never hands it out again, so its own later
    /// sends would wait behind the gap); if it fails too, that is not handled: the module's later sends come back as
    /// [`Outcome::Broadcast`] and wait behind the number. That gap is filled too: when a transaction the module
    /// broadcast is not mined within `tx_timeout` and its nonce is above the account's pending nonce (the node holds
    /// it queued behind a number nobody sent), the same call goes the plain way at that pending nonce, the burnt
    /// number ([`gap_to_fill`]; [`Via::GapFill`]); the module's held transactions are then mined after it. Against a
    /// transaction of the module's that did leave, at most one extra call: a second `cancelCandidate` or
    /// `revokeFrom` reverts (usually already at the gas estimate, so nothing is sent), and a second
    /// `pauseCheckpoints` moves the pause's end by the seconds between the two blocks.
    async fn send(&self, input: Bytes, label: &'static str) -> Result<Sent> {
        self.require_chain().await?;
        let from = self.me.context("the monitor holds no key")?;
        // The pinned chain id goes into the request itself (a second reviewer's M-1 on C-8): alloy's chain-id filler
        // would otherwise ask the RPC once more after the guard and sign whatever chain answered, and keep that id.
        let mut tx = TransactionRequest::default()
            .with_from(from)
            .with_to(self.vault)
            .with_input(input.clone())
            .with_chain_id(self.chain_id);
        self.p.call(tx.clone()).await.map_err(|e| anyhow!("the vault would revert: {e}"))?;
        let mut via = Via::Plain;
        if let Some(route) = self.logos.clone() {
            self.require_chain().await?;
            let vault = self.vault;
            let outcome = tokio::task::spawn_blocking(move || route.send(vault, &input, label))
                .await
                .map_err(|e| anyhow!("the send through Logos Core did not finish: {e}"))?;
            match outcome {
                Outcome::Broadcast { hash, request_id, polls, millis } => match self.receipt(hash).await {
                    Ok(receipt) => return self.mined(receipt, Via::Logos { request_id, polls, millis }).await,
                    Err(e) => {
                        // Not mined in time. Behind a gap (a number the module burnt, which the plain send after it
                        // did not fill), nothing it broadcasts will be: fill the gap with this same call.
                        let key = self.logos.as_ref().is_some_and(|r| r.fallback);
                        let gap = match self.p.get_transaction_by_hash(hash).await {
                            Ok(Some(t)) => {
                                let pending = self.p.get_transaction_count(from).pending().await?;
                                gap_to_fill(t.nonce(), pending, key)
                            }
                            _ => None,
                        };
                        let Some(nonce) = gap else { return Err(e) };
                        tx = tx.with_nonce(nonce);
                        via = Via::GapFill { nonce, behind: hash };
                    }
                },
                Outcome::NotSent(why) | Outcome::Unknown { reason: why, .. }
                    if self.logos.as_ref().is_some_and(|r| r.fallback) =>
                {
                    via = Via::Fallback { reason: why }
                }
                Outcome::Unknown { reason: why, .. } => bail!("{why}"),
                Outcome::NotSent(why) => bail!("not sent: {why}"),
            }
        }
        self.require_chain().await?;
        let pending = self.p.send_transaction(tx).await.map_err(|e| anyhow!("sending: {e}"))?;
        let hash = *pending.tx_hash();
        let receipt = pending
            .with_timeout(Some(self.tx_timeout))
            .get_receipt()
            .await
            .map_err(|e| anyhow!("{hash:#x} not mined within {:?}: {e}", self.tx_timeout))?;
        self.mined(receipt, via).await
    }

    /// The receipt of a transaction another party broadcast, waited for on the monitor's own node.
    async fn receipt(&self, hash: B256) -> Result<alloy::rpc::types::TransactionReceipt> {
        let t0 = std::time::Instant::now();
        loop {
            if let Some(r) = self.p.get_transaction_receipt(hash).await? {
                return Ok(r);
            }
            if t0.elapsed() > self.tx_timeout {
                bail!("{hash:#x} not mined within {:?}", self.tx_timeout);
            }
            tokio::time::sleep(std::time::Duration::from_millis(250)).await;
        }
    }

    async fn mined(&self, receipt: alloy::rpc::types::TransactionReceipt, via: Via) -> Result<Sent> {
        if !receipt.status() {
            bail!("the transaction {} reverted", receipt.transaction_hash);
        }
        let block = receipt.block_number.unwrap_or_default();
        let time = self.p.get_block(BlockId::number(block)).await?.map(|b| b.header.timestamp).unwrap_or_default();
        Ok(Sent::Mined { tx: receipt.transaction_hash, block, time, via })
    }

    /// The node's EIP-1559 estimate now, within [`Chain::max_fee_per_gas`]: (`maxFeePerGas`, `maxPriorityFeePerGas`).
    async fn fees_now(&self) -> Result<(u128, u128)> {
        let est = self.p.estimate_eip1559_fees().await.map_err(|e| anyhow!("estimating the fees: {e}"))?;
        let max_fee = est.max_fee_per_gas.min(self.max_fee_per_gas);
        Ok((max_fee, est.max_priority_fee_per_gas.min(max_fee)))
    }

    /// `f`'s call signed here, at its nonce, gas and fee fields, for the pinned chain: its hash and raw bytes. Signing is
    /// deterministic, so the same fields give the same transaction every time.
    async fn sign(&self, f: &InFlight) -> Result<(B256, Bytes)> {
        use alloy::eips::eip2718::Encodable2718 as _;
        let from = self.me.context("the monitor holds no key")?;
        let wallet = self.wallet.as_ref().context("the monitor holds no key")?;
        let tx = TransactionRequest::default()
            .with_from(from)
            .with_to(self.vault)
            .with_input(f.input.clone())
            .with_chain_id(self.chain_id)
            .with_nonce(f.nonce)
            .with_gas_limit(f.gas)
            .with_max_fee_per_gas(f.max_fee_per_gas)
            .with_max_priority_fee_per_gas(f.max_priority_fee_per_gas);
        let envelope = tx.build(wallet).await.map_err(|e| anyhow!("signing: {e}"))?;
        Ok((*envelope.tx_hash(), envelope.encoded_2718().into()))
    }

    /// A plain transaction made ready, not sent ([`InFlight`]): simulates the call (a revert is an error), and signs it
    /// at the account's pending nonce, or at `min_nonce` when that is higher (the nonces this monitor's own transactions
    /// in flight hold: a dropped one keeps its number), with the node's fee estimate within the ceiling. The daemon keeps
    /// the record before [`Chain::transmit`] sends it: a send whose answer is lost, or a crash in between, still leaves
    /// the transaction known and driven, never a nonce that a later send queues behind unseen. `wall` is the
    /// wall-clock second, kept as its send time.
    pub async fn prepare(&self, input: Bytes, label: &str, wall: u64, min_nonce: u64) -> Result<InFlight> {
        self.require_chain().await?;
        let from = self.me.context("the monitor holds no key")?;
        let call = TransactionRequest::default()
            .with_from(from)
            .with_to(self.vault)
            .with_input(input.clone())
            .with_chain_id(self.chain_id);
        self.p.call(call.clone()).await.map_err(|e| anyhow!("the vault would revert: {e}"))?;
        let gas = self.p.estimate_gas(call).await.map_err(|e| anyhow!("estimating the gas: {e}"))?;
        let (max_fee_per_gas, max_priority_fee_per_gas) = self.fees_now().await?;
        let nonce = self.p.get_transaction_count(from).pending().await?.max(min_nonce);
        let mut f = InFlight {
            label: label.to_owned(),
            input,
            nonce,
            gas,
            max_fee_per_gas,
            max_priority_fee_per_gas,
            hashes: Vec::new(),
            sent_at: wall,
            tried_at: wall,
            send_failed: false,
            tried_poll: 0,
            price_refused: false,
            from: Some(from),
            alert: serde_json::Value::Null,
        };
        f.hashes.push(self.sign(&f).await?.0);
        Ok(f)
    }

    /// Sends `f`'s latest signed transaction (its last hash). A node that holds it already answers so: that is a send.
    pub async fn transmit(&self, f: &InFlight) -> Result<()> {
        self.require_chain().await?;
        let (hash, raw) = self.sign(f).await?;
        ensure!(f.hashes.last() == Some(&hash), "the record's last hash is not its fields' transaction");
        match self.p.send_raw_transaction(&raw).await {
            Ok(_) => Ok(()),
            Err(e) if e.to_string().to_lowercase().contains("already known") => Ok(()),
            Err(e) => Err(anyhow!("sending {hash:#x}: {e}")),
        }
    }

    /// Whether the node knows any of `f`'s transactions (pending or mined). `false`: none reached it, or it dropped
    /// them; the daemon sends the latest again as it is.
    pub async fn known(&self, f: &InFlight) -> Result<bool> {
        for hash in &f.hashes {
            if self.p.get_transaction_by_hash(*hash).await?.is_some() {
                return Ok(true);
            }
        }
        Ok(false)
    }

    /// Where `f` stands now: a receipt of any of its transactions, or its nonce taken by another transaction.
    pub async fn landing(&self, f: &InFlight) -> Result<Landing> {
        if let Some(found) = self.receipt_of_any(f).await? {
            return Ok(found);
        }
        let from = self.me.context("the monitor holds no key")?;
        if self.p.get_transaction_count(from).await? > f.nonce {
            // Mined at its nonce between the two reads, or another transaction took the nonce: look once more.
            return Ok(self.receipt_of_any(f).await?.unwrap_or(Landing::NonceTaken));
        }
        Ok(Landing::Pending)
    }

    async fn receipt_of_any(&self, f: &InFlight) -> Result<Option<Landing>> {
        for hash in f.hashes.iter().rev() {
            if let Some(r) = self.p.get_transaction_receipt(*hash).await? {
                if !r.status() {
                    return Ok(Some(Landing::Reverted(*hash)));
                }
                return Ok(Some(Landing::Mined(self.mined(r, Via::Plain).await?)));
            }
        }
        Ok(None)
    }

    /// `f`'s replacement made ready, not sent: the same call, nonce and gas, each fee field 12.5% higher (rounded up), or
    /// the node's estimate now when that is higher, within the ceiling; its hash appended, its send time `wall`. `None`:
    /// the ceiling leaves no room for a replacement a node accepts. The daemon keeps it, then transmits it.
    pub async fn replacement(&self, f: &InFlight, wall: u64) -> Result<Option<InFlight>> {
        let (est_fee, est_tip) = self.fees_now().await?;
        let max_fee = bumped(f.max_fee_per_gas).max(est_fee).min(self.max_fee_per_gas);
        let tip = bumped(f.max_priority_fee_per_gas).max(est_tip).min(max_fee);
        if max_fee < bumped(f.max_fee_per_gas) || tip < bumped(f.max_priority_fee_per_gas) {
            return Ok(None);
        }
        let mut next = f.clone();
        next.max_fee_per_gas = max_fee;
        next.max_priority_fee_per_gas = tip;
        next.hashes.push(self.sign(&next).await?.0);
        next.sent_at = wall;
        next.tried_at = wall;
        next.send_failed = false;
        next.price_refused = false;
        Ok(Some(next))
    }

    /// `cancelCandidate(newState)` begun ([`Start`]): `Moot` if nothing is pending there any more; through Logos Core
    /// sent and waited for as [`Chain::cancel`]; on the plain path made ready ([`Chain::prepare`]).
    pub async fn start_cancel(&self, new_state: H32, wall: u64, min_nonce: u64) -> Result<Start> {
        if self.logos.is_some() {
            return self.cancel(new_state).await.map(Start::Done);
        }
        if self.pending(new_state).await?.is_none() {
            return Ok(Start::Done(Sent::Moot));
        }
        let input = IFerrataVault::cancelCandidateCall { newState: B256::from(new_state.0) }.abi_encode().into();
        match self.prepare(input, "cancelCandidate", wall, min_nonce).await {
            Ok(f) => Ok(Start::InFlight(f)),
            // Finalised or cancelled by someone else between the check and the simulation.
            Err(_) if self.pending(new_state).await?.is_none() => Ok(Start::Done(Sent::Moot)),
            Err(e) => Err(e),
        }
    }

    /// `pauseCheckpoints()` begun ([`Start`]).
    pub async fn start_pause(&self, wall: u64, min_nonce: u64) -> Result<Start> {
        if self.logos.is_some() {
            return self.pause().await.map(Start::Done);
        }
        let input = IFerrataVault::pauseCheckpointsCall {}.abi_encode().into();
        self.prepare(input, "pauseCheckpoints", wall, min_nonce).await.map(Start::InFlight)
    }

    /// `revokeFrom(index)` begun ([`Start`]): `Moot` if already revoked.
    pub async fn start_revoke(&self, index: u64, wall: u64, min_nonce: u64) -> Result<Start> {
        if self.logos.is_some() {
            return self.revoke_from(index).await.map(Start::Done);
        }
        if self.checkpoint(index).await?.0 {
            return Ok(Start::Done(Sent::Moot));
        }
        let input = IFerrataVault::revokeFromCall { index: U256::from(index) }.abi_encode().into();
        self.prepare(input, "revokeFrom", wall, min_nonce).await.map(Start::InFlight)
    }

    /// `cancelCandidate(newState)`; `Moot` if nothing is pending there any more.
    pub async fn cancel(&self, new_state: H32) -> Result<Sent> {
        if self.pending(new_state).await?.is_none() {
            return Ok(Sent::Moot);
        }
        let input = IFerrataVault::cancelCandidateCall { newState: B256::from(new_state.0) }.abi_encode().into();
        match self.send(input, "cancelCandidate").await {
            Ok(s) => Ok(s),
            // Finalised or cancelled by someone else between the check and the transaction.
            Err(_) if self.pending(new_state).await?.is_none() => Ok(Sent::Moot),
            Err(e) => Err(e),
        }
    }

    pub async fn pause(&self) -> Result<Sent> {
        self.send(IFerrataVault::pauseCheckpointsCall {}.abi_encode().into(), "pauseCheckpoints").await
    }

    /// `revokeFrom(index)` (the freeze authority's power); `Moot` if already revoked.
    pub async fn revoke_from(&self, index: u64) -> Result<Sent> {
        if self.checkpoint(index).await?.0 {
            return Ok(Sent::Moot);
        }
        self.send(IFerrataVault::revokeFromCall { index: U256::from(index) }.abi_encode().into(), "revokeFrom").await
    }
}

/// What to do with a transaction the module broadcast that was not mined in time: `Some(n)` when the account's pending
/// nonce `pending` is below the transaction's own `tx_nonce` (the node holds it queued behind a gap: a number that was
/// burnt and never sent) and the monitor holds the key, `n` being the number to fill (the pending nonce); `None`
/// otherwise (merely slow, or no key: the error stands and the next poll looks at the vault again).
pub fn gap_to_fill(tx_nonce: u64, pending: u64, key_held: bool) -> Option<u64> {
    (key_held && tx_nonce > pending).then_some(pending)
}

#[cfg(test)]
mod tests {
    use super::gap_to_fill;

    /// The refusals a higher fee answers, in the wordings of the common clients, and not the ones it does not.
    #[test]
    fn a_price_refusal_is_told_from_a_refusal_for_no_funds() {
        for price in [
            "transaction underpriced",
            "replacement transaction underpriced",
            "max fee per gas less than block base fee: address 0x.., maxFeePerGas: 1, baseFee: 7",
            "fee cap less than block base fee",
            "gasPrice is less than the current BaseFee",
            "transaction gas price is less than the minimum",
        ] {
            assert!(super::price_refusal(&anyhow::anyhow!("{price}")), "{price}");
        }
        for other in ["insufficient funds for gas * price + value", "nonce too low", "the connection was reset"] {
            assert!(!super::price_refusal(&anyhow::anyhow!("{other}")), "{other}");
        }
    }

    /// An independent review's M-1: an endpoint that accepts a request and never answers fails it at the request
    /// timeout instead of holding the poll (and the loop's alerts) for good.
    #[tokio::test]
    async fn a_request_the_endpoint_never_answers_fails_at_its_timeout() {
        use alloy::providers::{Provider as _, ProviderBuilder};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        // Accepts every connection and reads nothing back: the request hangs unless the client gives up.
        let _keep = std::thread::spawn(move || {
            let mut held = Vec::new();
            for s in listener.incoming().flatten() {
                held.push(s);
            }
        });
        let p = ProviderBuilder::new()
            .connect_client(super::http_client_with(&url, std::time::Duration::from_millis(300)).unwrap())
            .erased();
        let started = std::time::Instant::now();
        let outcome = tokio::time::timeout(std::time::Duration::from_secs(10), p.get_block_number()).await;
        assert!(matches!(outcome, Ok(Err(_))), "the request did not fail at its timeout: {outcome:?}");
        assert!(started.elapsed() < std::time::Duration::from_secs(3), "{:?}", started.elapsed());
        assert!(super::RPC_REQUEST_TIMEOUT <= std::time::Duration::from_secs(120));
    }

    /// A second reviewer's M-1 on C-8: the guard reads the pinned chain, then the RPC answers another one (a
    /// load-balanced or reconfigured endpoint). Every transaction the monitor signs must still carry the pinned id,
    /// also later, when the RPC is back on the pinned chain (alloy's filler would have cached the other id).
    #[tokio::test]
    async fn every_signed_transaction_carries_the_pinned_chain_id() {
        use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};
        use std::sync::Arc;

        use alloy::consensus::{Transaction as _, TxEnvelope};
        use alloy::eips::eip2718::Decodable2718 as _;
        use alloy::primitives::Address;
        use alloy::signers::local::PrivateKeySigner;
        use serde_json::json;

        use super::{signing_provider_over, Chain};
        use crate::stand_in::StandIn;

        const PINNED: u64 = 31_337;
        const OTHER: u64 = 1;
        // send() reads eth_chainId twice before it hands the request to the fillers (the guard at its start and the
        // guard just before the send): answers after those two are the other chain's.
        let reads = Arc::new(AtomicUsize::new(0));
        let pinned_reads = Arc::new(AtomicUsize::new(2));
        let (r, p) = (reads.clone(), pinned_reads.clone());
        let rpc = StandIn::new(move |method, _params| match method {
            "eth_chainId" => {
                let id = if r.fetch_add(1, SeqCst) < p.load(SeqCst) { PINNED } else { OTHER };
                Ok(json!(format!("0x{id:x}")))
            }
            "eth_call" => Ok(json!("0x")),
            "eth_estimateGas" => Ok(json!("0x5208")),
            "eth_feeHistory" => Ok(json!({ "oldestBlock": "0x1", "baseFeePerGas": ["0x3b9aca00", "0x3b9aca00"],
                                          "gasUsedRatio": [0.5], "reward": [["0x3b9aca00"]] })),
            "eth_getTransactionCount" => Ok(json!("0x0")),
            "eth_sendRawTransaction" => Err("the stand-in broadcasts nothing".into()),
            other => Err(format!("the stand-in has no answer for {other}")),
        });
        let signer = PrivateKeySigner::random();
        let chain = Chain {
            p: signing_provider_over(rpc.client(), signer.clone()),
            vault: Address::with_last_byte(9),
            chain_id: PINNED,
            me: Some(signer.address()),
            tx_timeout: std::time::Duration::from_secs(1),
            logos: None,
            max_fee_per_gas: super::DEFAULT_MAX_FEE_PER_GAS,
            wallet: Some(signer.clone().into()),
        };
        let signed_chain_ids = || -> Vec<Option<u64>> {
            rpc.calls_of("eth_sendRawTransaction")
                .iter()
                .map(|params| {
                    let raw = hex::decode(params[0].as_str().unwrap().trim_start_matches("0x")).unwrap();
                    TxEnvelope::decode_2718(&mut raw.as_slice()).unwrap().chain_id()
                })
                .collect()
        };
        let e = chain.pause().await.expect_err("the stand-in refuses every broadcast");
        assert!(format!("{e:#}").contains("broadcasts nothing"), "the send reached the broadcast: {e:#}");
        assert_eq!(signed_chain_ids(), vec![Some(PINNED)], "signed for the chain the RPC answered after the guard");
        // The RPC is back on the pinned chain for every read: the next transaction still carries the pinned id.
        pinned_reads.store(usize::MAX, SeqCst);
        chain.pause().await.expect_err("the stand-in refuses every broadcast");
        assert_eq!(signed_chain_ids(), vec![Some(PINNED), Some(PINNED)], "a cached answer of the RPC was signed");
    }

    #[test]
    fn a_queued_transaction_above_the_pending_nonce_is_behind_a_gap() {
        // the module burnt 4 (nothing sent), the plain send at 4 failed, its next request took 5: queued behind 4
        assert_eq!(gap_to_fill(5, 4, true), Some(4));
        assert_eq!(gap_to_fill(9, 4, true), Some(4), "however far behind, the first missing number is filled");
    }

    #[test]
    fn a_slow_transaction_at_or_below_the_pending_nonce_is_not() {
        // pending counts it (or one before it): it can be mined as it is; filling would replace a real transaction
        assert_eq!(gap_to_fill(4, 4, true), None);
        assert_eq!(gap_to_fill(4, 5, true), None);
        assert_eq!(gap_to_fill(0, 0, true), None);
    }

    #[test]
    fn without_the_key_nothing_is_filled() {
        assert_eq!(gap_to_fill(5, 4, false), None);
    }
}
