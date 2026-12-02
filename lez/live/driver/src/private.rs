//! The private path on a sequencer that verifies receipts.
//!
//! 1. The stored real-proof transaction (`lez/results/stage2-private-tx.borsh`), submitted as it
//!    is: what the sequencer answers.
//! 2. The same private update (`VerifyAll` at a private account's actor, the instance applying
//!    the verified job) built for the live instance with LEZ's own wallet
//!    (`WalletCore::send_privacy_preserving_tx_with_pre_check`): once with `RISC0_DEV_MODE=1` in
//!    this process, which makes a fake receipt, and once with a real proof.
//!
//! Every RPC call the wallet makes while it builds the private update is written to a
//! transcript. With the wallet's keys (LEZ's published test account) and the program binary,
//! the transcript is all a prover needs: `private-update --replay` rebuilds the same proving
//! job from it without a sequencer and writes the proven transaction to a file.

use std::{
    borrow::Cow,
    collections::BTreeMap,
    fs,
    future::Future,
    io::Write as _,
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
    time::Instant,
};

use anyhow::{anyhow, bail, ensure, Context, Result};
use common::{block::Block, transaction::LeeTransaction, HashType, PageLimit};
use ferrata_core::{fork::LcFork, witness::CompactUpdate};
use ferrata_lez_wire::Message;
use lee::{
    privacy_preserving_transaction::circuit::ProgramCatalog, program::Program, Account, AccountId, Actor,
    EncryptedNote, ProgramId,
};
use lee_core::{
    account::Nonce, BlockId, Commitment, CommitmentPosition, CommitmentSetDigest, MembershipProof, ProgramImageClaim,
};
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use serde_json::value::RawValue;
use sequencer_service_rpc::{ClientError, FeeStateQuote, SequencerClient};
use wallet::{AccountIdentity, WalletCore, WalletSequencerClient};

use crate::{
    live::{check_loopback, mention, Live, Sent},
    manifest::Row,
    plan::{as_finality_update, plan_job, signer_witness, Fixtures},
    programs::{image_id_hex, GuestBinary},
    scenario::{check_record, check_store, store, world_b_after, World},
};

// ---------------------------------------------------------------------------------------------
// 1. The stored transaction
// ---------------------------------------------------------------------------------------------

fn describe_claims(tx: &LeeTransaction) -> String {
    let LeeTransaction::PrivacyPreserving(tx) = tx else { return "a public transaction".into() };
    let claims: Vec<String> = tx
        .message
        .execution
        .program_image_claims
        .iter()
        .map(|claim| match claim {
            ProgramImageClaim::Disclosed { account_id, image_id } => {
                format!("image {} at account {account_id}", image_id_hex(*image_id))
            }
            ProgramImageClaim::Undisclosed { root } => format!("an undisclosed image under root {}", hex::encode(root)),
        })
        .collect();
    format!(
        "receipt {} bytes; claims {}; {} private action(s); {} boundary step(s)",
        tx.witness_set.proof().clone().into_inner().len(),
        claims.join(", "),
        tx.message.execution.private_actions.len(),
        tx.message.execution.boundary.len()
    )
}

/// Submit a stored transaction (a borsh `LeeTransaction`) as it is.
pub async fn stored(live: &mut Live, path: &Path) -> Result<()> {
    let bytes = fs::read(path).with_context(|| format!("reading {}", path.display()))?;
    let tx: LeeTransaction = borsh::from_slice(&bytes).map_err(|e| anyhow!("{}: {e}", path.display()))?;
    let note = format!("{} ({} bytes): {}", path.file_name().and_then(|n| n.to_str()).unwrap_or("?"), bytes.len(), describe_claims(&tx));
    println!("[private] stored transaction: {note}");
    let outcome = live.send_raw("the stored real-proof transaction, as proven for the harness state", tx, note).await?;
    println!("[private] -> {} {}", outcome.row.status, outcome.row.note);
    live.save()
}

/// Submit a privacy-preserving transaction proven elsewhere (`prove-from-transcript`) for the
/// twin deployment's instance B, and check what it did.
pub async fn submit_proven(live: &mut Live, twin: AccountId, fixtures: &Fixtures, path: &Path) -> Result<()> {
    let bytes = fs::read(path).with_context(|| format!("reading {}", path.display()))?;
    let tx: LeeTransaction = borsh::from_slice(&bytes).map_err(|e| anyhow!("{}: {e}", path.display()))?;
    live.sync().await?;
    let on_chain = store(live, &world_b_after(twin, fixtures, &[])?.inst).await?;
    let PrivateJob { mut world, update, slot, .. } = private_job(twin, fixtures, Some(&on_chain))?;
    let note = format!("{} bytes: {}", bytes.len(), describe_claims(&tx));
    let outcome = live.send_raw("private update for the live instance, real proof made elsewhere", tx, note).await?;
    if outcome.applied() {
        world.native.process(&update).map_err(|e| anyhow!("native: {e:?}"))?;
        check_store(live, &world).await?;
        check_record(live, &world, slot).await?;
        println!("[private] the instance holds the native store after the update, and the record of slot {slot}");
    }
    live.save()
}

// ---------------------------------------------------------------------------------------------
// The wallet's sequencer client, recorded or replayed
// ---------------------------------------------------------------------------------------------

#[derive(Serialize, Deserialize)]
struct Entry {
    method: String,
    params: Box<RawValue>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    ok: Option<Box<RawValue>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    err: Option<String>,
}

struct Tape {
    path: PathBuf,
    /// Replay: the recorded entries not yet consumed.
    recorded: Vec<Entry>,
    /// Where `sendTransaction` writes the transaction (borsh `LeeTransaction`).
    tx_out: PathBuf,
    /// Recording, but `sendTransaction` only writes the transaction and returns its hash: the
    /// wallet builds and proves it, and the caller sends it later (`TapClient::hold`).
    hold: bool,
    /// The last transaction `sendTransaction` was given (borsh `LeeTransaction`) and the sequencer's refusal of it, if
    /// it refused it (None: taken, held or replayed): what a fake session's check judges (`fake_receipt_refusal`).
    last_send: Option<(Vec<u8>, Option<String>)>,
}

/// LEZ's wallet talks to the sequencer through this: every call goes to the sequencer and is
/// appended to a transcript, or, in replay, is answered from a transcript.
#[derive(Clone)]
pub struct TapClient {
    inner: Option<SequencerClient>,
    tape: Arc<Mutex<Tape>>,
}

fn raw<T: Serialize>(value: &T) -> Box<RawValue> {
    RawValue::from_string(serde_json::to_string(value).expect("RPC types serialize")).expect("valid JSON")
}

impl TapClient {
    pub fn recording(inner: SequencerClient, transcript: &Path, tx_out: &Path) -> Result<Self> {
        fs::write(transcript, b"")?;
        Ok(Self {
            inner: Some(inner),
            tape: Arc::new(Mutex::new(Tape {
                path: transcript.to_path_buf(),
                recorded: Vec::new(),
                tx_out: tx_out.to_path_buf(),
                hold: false,
                last_send: None,
            })),
        })
    }

    pub fn replaying(transcript: &Path, tx_out: &Path) -> Result<Self> {
        let text = fs::read_to_string(transcript).with_context(|| format!("reading {}", transcript.display()))?;
        let recorded = text
            .lines()
            .filter(|l| !l.trim().is_empty())
            .map(|l| serde_json::from_str::<Entry>(l).map_err(|e| anyhow!("transcript: {e}")))
            .collect::<Result<Vec<_>>>()?;
        Ok(Self {
            inner: None,
            tape: Arc::new(Mutex::new(Tape {
                path: transcript.to_path_buf(),
                recorded,
                tx_out: tx_out.to_path_buf(),
                hold: false,
                last_send: None,
            })),
        })
    }

    /// While `on`, a recording client does not send: `sendTransaction` writes the transaction to
    /// the current output file and returns its hash, so that a transaction can be built and proven
    /// against the chain as it is now and sent later (`attest-block`). Every clone shares this.
    #[allow(dead_code)] // used by the attest-block phase (LEZ v0.4.0-rc3); crown-driver includes this file too
    pub fn hold(&self, on: bool) {
        self.tape.lock().expect("tape").hold = on;
    }

    /// Where the next `sendTransaction` writes its transaction. Every clone shares this.
    #[allow(dead_code)]
    pub fn set_tx_out(&self, tx_out: &Path) {
        self.tape.lock().expect("tape").tx_out = tx_out.to_path_buf();
    }

    /// The last transaction `sendTransaction` was given and the sequencer's refusal of it (None: taken), cleared: taken
    /// before a send, so that what it returns after is that send's, not an earlier one's. Every clone shares this.
    #[allow(dead_code)]
    pub fn take_last_send(&self) -> Option<(Vec<u8>, Option<String>)> {
        self.tape.lock().expect("tape").last_send.take()
    }

    fn append(&self, entry: &Entry) {
        let tape = self.tape.lock().expect("tape");
        if let Ok(mut file) = fs::OpenOptions::new().append(true).open(&tape.path) {
            let _ = writeln!(file, "{}", serde_json::to_string(entry).expect("entry"));
        }
    }

    async fn tap<T, P, F, Fut>(&self, method: &str, params: &P, call: F) -> Result<T, ClientError>
    where
        T: Serialize + DeserializeOwned,
        P: Serialize,
        F: FnOnce(SequencerClient) -> Fut,
        Fut: Future<Output = Result<T, ClientError>>,
    {
        match &self.inner {
            Some(inner) => {
                let result = call(inner.clone()).await;
                let entry = match &result {
                    Ok(value) => Entry { method: method.into(), params: raw(params), ok: Some(raw(value)), err: None },
                    Err(error) => Entry { method: method.into(), params: raw(params), ok: None, err: Some(error.to_string()) },
                };
                self.append(&entry);
                result
            }
            None => {
                let entry = {
                    let mut tape = self.tape.lock().expect("tape");
                    let index = tape
                        .recorded
                        .iter()
                        .position(|e| e.method == method)
                        .ok_or_else(|| ClientError::Custom(format!("the transcript has no further {method} call")))?;
                    tape.recorded.remove(index)
                };
                let asked = raw(params);
                if asked.get() != entry.params.get() {
                    return Err(ClientError::Custom(format!(
                        "the wallet asks {method}({}) where the transcript recorded {method}({})",
                        asked.get(),
                        entry.params.get()
                    )));
                }
                match (entry.ok, entry.err) {
                    (Some(ok), _) => serde_json::from_str(ok.get())
                        .map_err(|e| ClientError::Custom(format!("transcript: the result of {method} does not decode: {e}"))),
                    (None, error) => Err(ClientError::Custom(error.unwrap_or_else(|| "recorded failure".into()))),
                }
            }
        }
    }
}

#[derive(Serialize)]
struct SentTransaction {
    hash: String,
    bytes: usize,
    file: String,
}

impl WalletSequencerClient for TapClient {
    type Error = ClientError;

    async fn send_transaction(&self, tx: LeeTransaction) -> Result<HashType, Self::Error> {
        let hash = tx.hash();
        let bytes = borsh::to_vec(&tx).expect("a transaction serializes");
        let (tx_out, file, hold) = {
            let tape = self.tape.lock().expect("tape");
            (tape.tx_out.clone(), tape.tx_out.file_name().and_then(|n| n.to_str()).unwrap_or("").to_string(), tape.hold)
        };
        fs::write(&tx_out, &bytes).map_err(|e| ClientError::Custom(format!("writing {}: {e}", tx_out.display())))?;
        self.tape.lock().expect("tape").last_send = Some((bytes.clone(), None));
        let params = SentTransaction { hash: hash.to_string(), bytes: bytes.len(), file };
        match &self.inner {
            Some(_) if hold => {
                self.append(&Entry {
                    method: "sendTransaction (held: written, not sent)".into(),
                    params: raw(&params),
                    ok: Some(raw(&hash)),
                    err: None,
                });
                Ok(hash)
            }
            Some(inner) => {
                let result = <SequencerClient as WalletSequencerClient>::send_transaction(inner, tx).await;
                let entry = match &result {
                    Ok(value) => Entry { method: "sendTransaction".into(), params: raw(&params), ok: Some(raw(value)), err: None },
                    Err(error) => Entry { method: "sendTransaction".into(), params: raw(&params), ok: None, err: Some(error.to_string()) },
                };
                self.append(&entry);
                if let Err(error) = &result {
                    self.tape.lock().expect("tape").last_send = Some((bytes, Some(error.to_string())));
                }
                result
            }
            // Replay: the transaction is written, not sent.
            None => Ok(hash),
        }
    }

    async fn get_block(&self, block_id: BlockId) -> Result<Option<Block>, Self::Error> {
        self.tap("getBlock", &block_id, |c| async move { <SequencerClient as WalletSequencerClient>::get_block(&c, block_id).await })
            .await
    }

    /// The zone every signature is bound to from v0.4.1 (LEZ #1168): the sequencer's, recorded in the transcript as
    /// every other call. A transcript recorded before v0.4.1 has no `getZoneId` call, so it does not replay on a
    /// v0.4.1 build (the wallet asks for the zone where the recorded run did not).
    #[cfg(feature = "lez-041")]
    async fn get_zone_id(&self) -> Result<[u8; 32], Self::Error> {
        self.tap("getZoneId", &(), |c| async move { <SequencerClient as WalletSequencerClient>::get_zone_id(&c).await })
            .await
    }

    async fn get_block_range(&self, start_block_id: BlockId, end_block_id: BlockId) -> Result<Vec<Block>, Self::Error> {
        self.tap("getBlockRange", &(start_block_id, end_block_id), |c| async move {
            <SequencerClient as WalletSequencerClient>::get_block_range(&c, start_block_id, end_block_id).await
        })
        .await
    }

    async fn get_last_block_id(&self) -> Result<BlockId, Self::Error> {
        self.tap("getLastBlockId", &(), |c| async move { <SequencerClient as WalletSequencerClient>::get_last_block_id(&c).await })
            .await
    }

    async fn get_account_balance(&self, account_id: AccountId) -> Result<u128, Self::Error> {
        self.tap("getAccountBalance", &account_id, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_account_balance(&c, account_id).await
        })
        .await
    }

    async fn get_transaction(&self, tx_hash: HashType) -> Result<Option<(LeeTransaction, BlockId)>, Self::Error> {
        self.tap("getTransaction", &tx_hash, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_transaction(&c, tx_hash).await
        })
        .await
    }

    async fn get_accounts_nonces(&self, account_ids: Vec<AccountId>) -> Result<Vec<Nonce>, Self::Error> {
        let params = account_ids.clone();
        self.tap("getAccountsNonces", &params, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_accounts_nonces(&c, account_ids).await
        })
        .await
    }

    async fn get_account_view(&self, actor_state_selector: Actor) -> Result<Option<Account>, Self::Error> {
        self.tap("getAccountView", &actor_state_selector, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_account_view(&c, actor_state_selector).await
        })
        .await
    }

    async fn get_proofs_and_root(
        &self,
        commitments: Vec<Commitment>,
        message_positions: Vec<CommitmentPosition>,
    ) -> Result<(Vec<Option<MembershipProof>>, Vec<Option<MembershipProof>>, CommitmentSetDigest), Self::Error> {
        let params = (commitments.clone(), message_positions.clone());
        self.tap("getProofsAndRoot", &params, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_proofs_and_root(&c, commitments, message_positions).await
        })
        .await
    }

    async fn get_fee_state(&self) -> Result<FeeStateQuote, Self::Error> {
        self.tap("getFeeState", &(), |c| async move { <SequencerClient as WalletSequencerClient>::get_fee_state(&c).await }).await
    }

    async fn get_account(&self, account_id: AccountId) -> Result<Option<Account>, Self::Error> {
        self.tap("getAccount", &account_id, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_account(&c, account_id).await
        })
        .await
    }

    async fn get_program_ids(&self) -> Result<BTreeMap<String, ProgramId>, Self::Error> {
        self.tap("getProgramIds", &(), |c| async move { <SequencerClient as WalletSequencerClient>::get_program_ids(&c).await })
            .await
    }

    #[cfg(not(feature = "lez-040"))]
    async fn get_publications(
        &self,
        from_position: CommitmentPosition,
        limit: PageLimit,
    ) -> Result<Vec<(CommitmentPosition, lee::Publication)>, Self::Error> {
        self.tap("getPublications", &(from_position, limit), |c| async move {
            <SequencerClient as WalletSequencerClient>::get_publications(&c, from_position, limit).await
        })
        .await
    }

    /// From LEZ v0.4.0 a page of publications also carries their recovery bindings.
    #[cfg(feature = "lez-040")]
    async fn get_publications(
        &self,
        from_position: CommitmentPosition,
        limit: PageLimit,
    ) -> Result<lee::PublicationsPage, Self::Error> {
        self.tap("getPublications", &(from_position, limit), |c| async move {
            <SequencerClient as WalletSequencerClient>::get_publications(&c, from_position, limit).await
        })
        .await
    }

    /// LEZ v0.4.0's receipt of a transaction (LEZ #1107).
    #[cfg(feature = "lez-040")]
    async fn get_transaction_receipt(
        &self,
        tx_hash: HashType,
    ) -> Result<Option<common::block::TransactionReceipt>, Self::Error> {
        self.tap("getTransactionReceipt", &tx_hash, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_transaction_receipt(&c, tx_hash).await
        })
        .await
    }

    async fn get_recovery_binding(&self, address: AccountId) -> Result<Option<EncryptedNote>, Self::Error> {
        self.tap("getRecoveryBinding", &address, |c| async move {
            <SequencerClient as WalletSequencerClient>::get_recovery_binding(&c, address).await
        })
        .await
    }
}

// ---------------------------------------------------------------------------------------------
// 2. The private update for the live instance
// ---------------------------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Proof {
    /// `RISC0_DEV_MODE=1` in this process: a fake receipt.
    Fake,
    /// A real succinct receipt.
    Real,
}

fn dev_mode() -> bool {
    matches!(std::env::var("RISC0_DEV_MODE").as_deref(), Ok("1") | Ok("true"))
}

/// Whether this run's sequencer takes fake receipts: `FERRATA_LIVE_SEQUENCER_DEV_MODE=1`, with which run-live.sh starts it
/// in LEZ's development mode (`RISC0_DEV_MODE=1`). The private update's fake session then runs through, its fake receipts
/// applied and the instance checked as after a real proof; against a verifying sequencer (the default) its first fake
/// receipt must be dropped and the session ends there.
pub(crate) fn sequencer_takes_fakes() -> bool {
    std::env::var("FERRATA_LIVE_SEQUENCER_DEV_MODE").as_deref() == Ok("1")
}

pub struct PrivateJob {
    pub world: World,
    pub update: ferrata_core::types::LightClientUpdate,
    pub message: Vec<u8>,
    pub slot: u64,
}

/// The private update: update_2 of the fixtures as a finality update, for the twin deployment's
/// instance B once it has applied update_0 and update_1 (as the scenarios leave it). `store` is
/// the instance's store as the chain holds it.
pub fn private_job(twin: AccountId, fixtures: &Fixtures, on_chain: Option<&ferrata_core::witness::CompactStore>) -> Result<PrivateJob> {
    let updates = &fixtures.updates;
    let world = world_b_after(twin, fixtures, &[updates[0].clone(), as_finality_update(&updates[1]), updates[1].clone()])?;
    let native_store = ferrata_core::witness::CompactStore::of(world.native.core());
    if let Some(on_chain) = on_chain {
        ensure!(*on_chain == native_store, "instance B is not at update_1 (run the scenarios first)");
    }
    let update = as_finality_update(&updates[2]);
    let inst = &world.inst;
    let fork = LcFork::Electra;
    let compact = CompactUpdate::of(&update);
    let witness = signer_witness(world.native.core(), &update, &world.native.spec);
    let (_, outcome) = plan_job(&native_store, &compact, &witness, &update, &inst.config);
    ensure!(outcome.is_some_and(|o| o.advanced), "the update verifies natively and advances the header");
    let message = borsh::to_vec(&Message::VerifyAll {
        config: inst.config.clone(),
        checkpoint: inst.checkpoint,
        store: native_store.encode(),
        update: compact.encode(fork),
        signers: witness.encode(),
        adoption: vec![],
    })?;
    let slot = update.finalized_header.beacon.slot;
    Ok(PrivateJob { world, update, message, slot })
}

pub(crate) fn private_wallet(home: &Path, rpc: &str, client: TapClient) -> Result<(WalletCore<TapClient>, AccountId)> {
    private_wallet_at(home, rpc, client, 0)
}

#[cfg(any(feature = "lez-040", test))]
#[path = "refusal.rs"]
pub(crate) mod refusal;
#[cfg(feature = "lez-040")]
use refusal::REFUSED_RECEIPT;

/// LEZ v0.4.0: what a fake session's submission shows (`refusal::fake_receipt_refused`), from the transaction the wallet
/// sent last through the session's client and the sequencer's answer (`TapClient::take_last_send`). Ok(the sequencer's
/// refusal) only if it refused, at submission and with `REFUSED_RECEIPT`, a transaction carrying LEZ's canonical fake
/// receipt of exactly that transaction's message: LEZ's own check (`has_valid_proof`) accepts it here, in RISC Zero's
/// development mode, so the refusal is the verification a development-mode verifier skips, not a receipt that does not
/// decode or another message's (LEZ refuses those with the same words). Before accepting it, this obtains the
/// sequencer's program ids with `getProgramIds`; the privacy circuit id must be present and equal to this LEZ build's.
/// Err: why the submission shows no verification, including an unavailable or mismatched circuit id.
#[cfg(feature = "lez-040")]
pub(crate) async fn fake_receipt_refusal(
    wallet: &WalletCore<TapClient>,
    sent: Option<(Vec<u8>, Option<String>)>,
) -> Result<String> {
    let (bytes, error) = sent.ok_or_else(|| anyhow!("the wallet sent no transaction (it stopped before sending)"))?;
    let tx: LeeTransaction = borsh::from_slice(&bytes).map_err(|e| anyhow!("the transaction it sent does not decode: {e}"))?;
    let LeeTransaction::PrivacyPreserving(tx) = &tx else { bail!("the transaction it sent is not a privacy-preserving one") };
    ensure!(dev_mode(), "a fake session runs in RISC Zero's development mode (RISC0_DEV_MODE=1), which this check needs");
    let receipt = tx.witness_set.proof().clone().into_inner();
    let submission = match &error {
        Some(error) => refusal::Submission::Refused(error),
        None => refusal::Submission::Taken,
    };
    let program_ids = wallet.get_program_ids().await.map_err(|e| {
        anyhow!("could not obtain the sequencer's program ids with getProgramIds, so its refusal shows no verification: {e}")
    })?;
    refusal::fake_receipt_refused(
        submission,
        &receipt,
        tx.has_valid_proof(),
        &lee::PRIVACY_PRESERVING_CIRCUIT_ID,
        program_ids.get(refusal::PRIVACY_CIRCUIT_KEY),
    )
    .map_err(|why| anyhow!(why))?;
    Ok(error.unwrap_or_default())
}

/// LEZ v0.4.0: genesis credits LEZ's private test accounts by publications (`supply_private_account`), not in their
/// notes, and LEZ's wallet pays a private transaction whose public part can fail from the note alone (that keeps its
/// fee fallback payable): a private session's first transaction refuses to build ("Fee payer ... holds 0"). So the
/// session first receives the account's pending native credits into its note, one transaction each (a receipt pays its
/// fee out of what it credits), each settled before the next, the wallet synced after each.
///
/// With a fake receipt (`RISC0_DEV_MODE=1` here: phase private-fake, inbound `--private fake`) the session is what it
/// is on the release candidates, a check that the sequencer verifies receipts, and on v0.4.0 the credit is the first
/// fake receipt it sends: the credit must be refused at the RPC (`REFUSED_RECEIPT`), and its transaction must carry LEZ's
/// canonical fake receipt of its message (`fake_receipt_refusal`: LEZ refuses a malformed receipt with the same words);
/// one the sequencer takes fails the check, whatever happens to it later (a verifying v0.4.0 sequencer refuses a fake
/// receipt at admission; a drop after taking it may be an eviction or a timeout). Then the note stays unfunded, the
/// session's own fake transaction cannot be built, and the session ends there (`Ok(false)`). A fake credit that applies
/// (a sequencer in LEZ's development mode, which takes fake receipts) fails the check, unless `sequencer_takes_fakes`
/// (the private update's session with FERRATA_LIVE_SEQUENCER_DEV_MODE=1): then each fake credit must apply and the
/// session goes on. `Ok(true)`: the note holds the credits (or none was
/// pending), the session goes on. `stage` prefixes the printed lines. (The crown driver keeps its own copy.)
#[cfg(feature = "lez-040")]
#[allow(dead_code)]
pub(crate) async fn receive_native_credits(
    stage: &str,
    live: &mut Live,
    wallet: &mut WalletCore<TapClient>,
    me: AccountId,
    sequencer_takes_fakes: bool,
) -> Result<bool> {
    let fake = dev_mode();
    for round in 0..4 {
        let pending = wallet.owned_pending_messages().await?;
        let Some(credit) = pending.into_iter().find(|p| p.recipient.account_id() == me && p.native_credit().is_some())
        else {
            return Ok(true);
        };
        let amount = credit.native_credit().unwrap_or(0);
        let step = format!("receive a pending credit of {amount} into the private account {me} (#{round})");
        let started = Instant::now();
        let _ = wallet.client().take_last_send(); // what this round sends, not an earlier round's
        let (hash, _) = match wallet.receive_pending_message(credit).await {
            Ok(sent) => sent,
            // LEZ v0.4.0's sequencer checks a privacy-preserving transaction's receipt when it is submitted: a verifying
            // one refuses a fake receipt at its RPC. The refusal counts only for LEZ's canonical fake receipt of this
            // transaction's message (`fake_receipt_refusal`): LEZ refuses a malformed receipt with the same words.
            Err(e) if fake && !sequencer_takes_fakes => {
                let refusal = fake_receipt_refusal(wallet, wallet.client().take_last_send())
                    .await
                    .with_context(|| format!("{step}: not sent ({e:?}), and that shows no verification of receipts"))?;
                live.rows.push(Row {
                    phase: live.phase.clone(),
                    step: step.clone(),
                    status: "rejected".into(),
                    note: format!(
                        "refused at the sequencer's RPC, as a sequencer that verifies receipts must, with LEZ's canonical \
                         fake receipt of this transaction's message (LEZ's own check accepts it in development mode): \
                         {refusal}"
                    ),
                    ..Row::default()
                });
                println!(
                    "{stage} {step}: refused at the sequencer's RPC ({REFUSED_RECEIPT}), as a sequencer that verifies \
                     receipts must; the note stays unfunded, so on v0.4.0 the session's fake private transaction cannot \
                     be built: the fake session ends here"
                );
                return Ok(false);
            }
            Err(e) => bail!("{step}: not sent: {e:?}"),
        };
        // A real proof takes minutes of blocks: the wait for inclusion counts from the submission.
        let since_head = live.head().await?;
        println!("{stage} {step}: executed, proven and sent in {:.1} s", started.elapsed().as_secs_f64());
        let outcome = live
            .settle(Sent {
                step: step.clone(),
                hash,
                sent_at: Instant::now(),
                since_head,
                payer: None,
                balance_before: 0,
                harness: None,
                note: "LEZ v0.4.0: a genesis credit received into the note before the session's transactions".into(),
            })
            .await?;
        if fake && !sequencer_takes_fakes {
            // Taken at the RPC: LEZ v0.4.0's admission did not refuse the fake receipt, so it was not verified there; a
            // later drop (an eviction, no producer, a timeout) is no refusal of it (a sequencer in LEZ's development mode
            // takes fake receipts: the fake sessions check a verifying sequencer).
            let why = refusal::fake_receipt_refused(
                refusal::Submission::Taken,
                &[],
                true,
                &lee::PRIVACY_PRESERVING_CIRCUIT_ID,
                Some(&lee::PRIVACY_PRESERVING_CIRCUIT_ID),
            )
            .err()
            .unwrap_or_default();
            bail!("{step}: {why} (it was then {} by the sequencer)", outcome.row.status);
        }
        ensure!(outcome.applied(), "{step}: {} {} {}", outcome.row.status, outcome.row.exit, outcome.row.note);
        if fake {
            println!("{stage} {step}: applied, as a sequencer in LEZ's development mode applies a fake receipt");
        }
        live.sync().await?;
        let height = live.follower.height();
        wallet.sync_to_block(height).await?;
    }
    Ok(true)
}

/// As `private_wallet`, with LEZ's test private account `index` (0 or 1 on LEZ's local network).
pub(crate) fn private_wallet_at(home: &Path, rpc: &str, client: TapClient, index: usize) -> Result<(WalletCore<TapClient>, AccountId)> {
    let mut wallet = empty_wallet(home, rpc, client)?;
    // LEZ's test private account `index` (the first by default): the genesis of its local
    // network credits it, and its keys are in LEZ's source (`testnet_initial_state`).
    let account = testnet_initial_state::initial_priv_accounts_private_keys()
        .into_iter()
        .nth(index)
        .ok_or_else(|| anyhow!("LEZ's initial state has no private account {index}"))?;
    let id = account.account_id();
    wallet.storage_mut().key_chain_mut().add_imported_private_account(account.key_chain, account.chain_index, account.account);
    Ok((wallet, id))
}

/// A new wallet at `home` (its storage made anew, a fresh seed) talking to the sequencer at `rpc`
/// through `client`, holding no account yet.
pub(crate) fn empty_wallet(home: &Path, rpc: &str, client: TapClient) -> Result<WalletCore<TapClient>> {
    check_loopback(rpc)?;
    fs::create_dir_all(home)?;
    let config_path = home.join("wallet_config.json");
    let storage_path = home.join("storage.json");
    let _ = fs::remove_file(&storage_path);
    fs::write(
        &config_path,
        format!(
            "{{\n  \"sequencer\": {{ \"sequencer_addr\": \"{rpc}\" }},\n  \"seq_poll_timeout\": \"1s\",\n  \
             \"seq_tx_poll_max_blocks\": 120,\n  \"seq_poll_max_retries\": 2,\n  \"seq_block_poll_max_amount\": 100\n}}\n"
        ),
    )?;
    let (wallet, _mnemonic) = WalletCore::new_init_storage_with_client(config_path, storage_path, None, "", client)?;
    Ok(wallet)
}

pub(crate) fn describe_private(tx_out: &Path) -> Result<String> {
    let bytes = fs::read(tx_out)?;
    let tx: LeeTransaction = borsh::from_slice(&bytes)?;
    Ok(format!("transaction {} bytes: {}", bytes.len(), describe_claims(&tx)))
}

/// Build the private update with LEZ's wallet, prove it (really or not), submit it, and record
/// what the sequencer does with it.
pub async fn private_update(
    live: &mut Live,
    twin: AccountId,
    fixtures: &Fixtures,
    program: &GuestBinary,
    proof: Proof,
    name: &str,
) -> Result<()> {
    ensure!(
        dev_mode() == (proof == Proof::Fake),
        "RISC0_DEV_MODE must be 1 for the fake receipt and unset for the real proof"
    );
    let takes_fakes = proof == Proof::Fake && sequencer_takes_fakes();
    live.sync().await?;
    let on_chain = store(live, &world_b_after(twin, fixtures, &[])?.inst).await?;
    let PrivateJob { mut world, update, message, slot } = private_job(twin, fixtures, Some(&on_chain))?;
    let inst = world.inst.clone();

    let dir = live.opts.run_dir.join(format!("private-{name}"));
    fs::create_dir_all(&dir)?;
    let transcript = dir.join("rpc-transcript.jsonl");
    let tx_out = dir.join("transaction.borsh");
    let _ = fs::remove_file(&tx_out);
    let client = TapClient::recording(live.wallet.client_owned(), &transcript, &tx_out)?;
    let (mut wallet, payer) = private_wallet(&dir.join("wallet"), &live.opts.rpc, client)?;
    let tip = wallet.start_at_chain_tip().await?;
    #[cfg(feature = "lez-040")]
    if !crate::private::receive_native_credits("[private]", live, &mut wallet, payer, takes_fakes).await? {
        return live.save();
    }
    let catalog = ProgramCatalog::from([(twin, Program::new(Cow::Owned(program.bytes.clone()))?)]);
    let mentions = || {
        vec![
            AccountIdentity::PrivateOwned(payer).select_program_actor_state(twin),
            mention(inst.pda()),
            mention(inst.header(slot)),
        ]
    };
    println!(
        "[private] update_2 as a finality update, verified by VerifyAll at the private account {payer}'s actor of {twin}; wallet synced at block {tip}; {}",
        if proof == Proof::Fake { "RISC0_DEV_MODE=1: a fake receipt" } else { "a real proof" }
    );

    // LEZ's own dry run: the simulated public part and the fee it would reserve.
    wallet.set_dry_run(true);
    match wallet.send_privacy_preserving_tx_with_pre_check(mentions(), 0, message.clone(), &catalog, None, |_| Ok(())).await {
        #[cfg(feature = "lez-rc2")]
        Err(wallet::ExecutionFailureKind::DryRun(_)) => {}
        #[cfg(not(feature = "lez-rc2"))]
        Err(wallet::ExecutionFailureKind::DryRun) => {}
        Err(error) => bail!("the wallet's dry run failed: {error}: {error:?}"),
        Ok(_) => bail!("a dry run sent a transaction"),
    }
    wallet.set_dry_run(false);

    let step = match proof {
        Proof::Fake => "private update for the live instance, fake receipt (RISC0_DEV_MODE=1 in the wallet)",
        Proof::Real => "private update for the live instance, real proof",
    };
    // A row before the proof starts, in case it is stopped.
    let pending = Row {
        phase: live.phase.clone(),
        step: step.to_string(),
        status: "unfinished".into(),
        note: "the proof was started and had not finished when the run was recorded".into(),
        ..Row::default()
    };
    live.rows.push(pending);
    live.save()?;
    let pending_index = live.rows.len() - 1;

    let started = Instant::now();
    let sent = wallet.send_privacy_preserving_tx_with_pre_check(mentions(), 0, message, &catalog, None, |_| Ok(())).await;
    let seconds = started.elapsed().as_secs_f64();
    // The proof can take an hour of blocks: the wait for inclusion counts from the submission.
    let since_head = live.head().await?;
    live.rows.remove(pending_index);
    let hash = match sent {
        Ok((hash, _)) => hash,
        Err(error) => {
            let row = Row {
                phase: live.phase.clone(),
                step: step.to_string(),
                status: "rejected".into(),
                note: format!("after {seconds:.1} s: {error}: {error:?}"),
                ..Row::default()
            };
            println!("[private] {step}: rejected: {}", row.note);
            live.rows.push(row);
            return live.save();
        }
    };
    let described = describe_private(&tx_out)?;
    println!("[private] proved and sent in {seconds:.1} s: {described}");
    let outcome = live
        .settle(Sent {
            step: step.to_string(),
            hash,
            sent_at: Instant::now(),
            since_head,
            payer: None,
            balance_before: 0,
            harness: None,
            note: format!("execute_and_prove and submission {seconds:.1} s; {described}"),
        })
        .await?;
    match proof {
        Proof::Fake if !takes_fakes => ensure!(
            outcome.row.status == "dropped",
            "a sequencer that verifies receipts must not include a fake one; it {} it",
            outcome.row.status
        ),
        Proof::Fake => ensure!(
            outcome.applied(),
            "a sequencer in LEZ's development mode (FERRATA_LIVE_SEQUENCER_DEV_MODE=1) applies a fake receipt; it {} it",
            outcome.row.status
        ),
        Proof::Real => {}
    }
    if outcome.applied() {
        world.native.process(&update).map_err(|e| anyhow!("native: {e:?}"))?;
        check_store(live, &world).await?;
        check_record(live, &world, slot).await?;
        println!("[private] the instance holds the native store after the update, and the record of slot {slot}");
    }
    live.save()
}

/// Without a sequencer: rebuild the proving job from a transcript and write the proven
/// transaction. `RISC0_DEV_MODE` decides whether the receipt is real.
pub async fn prove_from_transcript(
    twin: AccountId,
    fixtures: &Fixtures,
    program: &GuestBinary,
    transcript: &Path,
    tx_out: &Path,
    scratch: &Path,
) -> Result<()> {
    let PrivateJob { world, message, slot, .. } = private_job(twin, fixtures, None)?;
    let inst = world.inst.clone();
    let client = TapClient::replaying(transcript, tx_out)?;
    let (mut wallet, payer) = private_wallet(&scratch.join("wallet"), "http://127.0.0.1:0", client)?;
    wallet.start_at_chain_tip().await?;
    let catalog = ProgramCatalog::from([(twin, Program::new(Cow::Owned(program.bytes.clone()))?)]);
    let mentions = || {
        vec![
            AccountIdentity::PrivateOwned(payer).select_program_actor_state(twin),
            mention(inst.pda()),
            mention(inst.header(slot)),
        ]
    };
    // The recording made the wallet's dry run first; replay it so that the calls line up.
    wallet.set_dry_run(true);
    match wallet.send_privacy_preserving_tx_with_pre_check(mentions(), 0, message.clone(), &catalog, None, |_| Ok(())).await {
        #[cfg(feature = "lez-rc2")]
        Err(wallet::ExecutionFailureKind::DryRun(_)) => {}
        #[cfg(not(feature = "lez-rc2"))]
        Err(wallet::ExecutionFailureKind::DryRun) => {}
        Err(error) => bail!("the wallet's dry run failed: {error}: {error:?}"),
        Ok(_) => bail!("a dry run sent a transaction"),
    }
    wallet.set_dry_run(false);
    let started = Instant::now();
    let (hash, _) = wallet
        .send_privacy_preserving_tx_with_pre_check(mentions(), 0, message, &catalog, None, |_| Ok(()))
        .await
        .map_err(|e| anyhow!("proving: {e}: {e:?}"))?;
    println!(
        "proved in {:.1} s ({}); transaction {hash} written to {}: {}",
        started.elapsed().as_secs_f64(),
        if dev_mode() { "RISC0_DEV_MODE=1: NOT a proof" } else { "a real proof" },
        tx_out.display(),
        describe_private(tx_out)?
    );
    Ok(())
}
