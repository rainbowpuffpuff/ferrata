//! The chain the updater writes to. A `Ledger` reads an actor's state and settles one public
//! transaction paid by the updater's key, with the gas limit and the maximum fee the
//! configuration allows. `Err` is a transport failure (retried with backoff); a transaction the
//! chain settled, applied or refused, is `Ok`.

use anyhow::Result;
use lee::{Actor, PublicAccountEvidence};

use crate::lez::PayerKey;

/// One public transaction of the job path, before it is signed.
#[derive(Clone, Debug)]
pub struct Tx {
    pub label: String,
    pub root: Actor,
    pub message: Vec<u8>,
    pub actors: Vec<Actor>,
    pub evidence: Vec<PublicAccountEvidence>,
    /// The block time the transaction is meant for (the harness's blocks take it; a sequencer
    /// sets its own).
    pub time_ms: u64,
}

/// What the chain did with a transaction.
#[derive(Clone, Debug, Default)]
pub struct TxOutcome {
    /// The program accepted it.
    pub applied: bool,
    /// The program's exit code when it refused it with one.
    pub exit_code: Option<u32>,
    /// Never included (the sequencer rejected it before execution: no fee).
    pub rejected: bool,
    pub gas_exec: u64,
    pub gas_stor: u64,
    /// What the payer was charged.
    pub fee: u128,
    pub block: u64,
    pub note: String,
}

pub trait Ledger {
    /// The state of `actor` (empty if it has none).
    fn actor_state(&self, actor: Actor) -> Result<Vec<u8>>;
    /// Sign `tx` with `payer` (at its current nonce), declare `gas_limit` and `max_fee`, send it and
    /// wait until it is settled.
    fn submit(&mut self, payer: &PayerKey, tx: &Tx, gas_limit: u64, max_fee: u128) -> Result<TxOutcome>;
    /// Save what the backend keeps between runs (the sequencer backend: its follower of the chain); the daemon calls
    /// it now and then and when it stops.
    fn flush(&mut self) -> Result<()> {
        Ok(())
    }
    /// The time (Unix milliseconds) the chain's next block will carry, as near as the backend knows: the program's
    /// timestamp validity windows (`ferrata_advance::Window`) are checked against it before a step is sent, since LEZ
    /// charges a transaction executed outside its window the whole gas limit. `None` (the default): every transaction
    /// carries its own block time (`Tx::time_ms`: the in-process harness, and a wrapper of it that does not say
    /// otherwise). The daemon gives every other backend [`machine_now_ms`] (`daemon::Daemon::open_with`): a sequencer
    /// on this machine stamps its blocks with the same clock; the one remote sequencer the owner may name
    /// (`daemon::MachineClock`) with its own, within the window margin or held after a refusal.
    fn now_ms(&self) -> Option<u64> {
        None
    }
    /// The height of the newest block the backend's reads reflect (the sequencer backend: the last block its follower
    /// holds, final on Bedrock). Every party reading this chain reads the same heights, and no party can make them come
    /// sooner: the clock the updaters' turns are counted on (`policy.defer_window`, `policy.join_wait_rounds`; RFP-021
    /// R.10), so that an updater reading the chain more often does not reach its turn sooner. `None` (the default): the
    /// backend gives none, and the turns count this updater's own rounds.
    fn height(&self) -> Option<u64> {
        None
    }
    /// The messages of the transactions the chain applied with root actor `root` in blocks after `after`, oldest first,
    /// and the newest block read: how an updater learns the updates of the jobs other parties opened, from their `Open`s
    /// (`policy.join_wait_rounds`; RFP-021 R.9), copies it was never served included. `None` (the default): the backend
    /// does not say.
    fn messages_to(&self, root: Actor, after: u64) -> Result<Option<(Vec<Vec<u8>>, u64)>> {
        let _ = (root, after);
        Ok(None)
    }
    /// The messages of the transactions the chain applied with root actor `root` in blocks newer than the reads reflect:
    /// on the sequencer backend, the blocks published after its follower's last one, not final on Bedrock yet. Read just
    /// before an `Open` is sent (`policy.join_wait_rounds`; RFP-021 R.9): another party's `Open` among them is waited for
    /// until its block is final and [`Ledger::messages_to`] gives it, so that no job is opened beside its. None (the
    /// default): there is none, or the backend does not say.
    fn messages_ahead(&self, root: Actor) -> Result<Vec<Vec<u8>>> {
        let _ = root;
        Ok(Vec::new())
    }
}

/// This machine's clock, in Unix milliseconds.
pub fn machine_now_ms() -> Option<u64> {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).ok().map(|d| d.as_millis() as u64)
}

#[cfg(feature = "harness")]
pub use harness_ledger::HarnessLedger;

#[cfg(feature = "harness")]
mod harness_ledger {
    use std::collections::BTreeMap;

    use anyhow::{bail, Result};
    use fee_core::BlockFeeSummary;
    use harness::{
        settle::{classify, opening_fee_state, settle_charged_transaction, LeeTransaction},
        trace::trace_public,
    };
    use harness::compat;
    use lee::{
        public_transaction::Message as PublicMessage, Account, AccountId, Actor, FeeDeclaration, PublicTransaction,
        V03State,
    };

    use super::{Ledger, Tx, TxOutcome};
    use crate::lez::PayerKey;

    /// LEZ v0.4.0-rc1's state machine in process, with its fee program and settlement (as
    /// `harness::Chain`), the Ferrata program at genesis, and one funded account per payer key.
    /// Each transaction is settled in a block of its own. `fail_next` makes the next submissions
    /// fail as a dropped connection would (nothing sent). `now` sets the block time of every
    /// transaction (the chain's clock, which the updater reads before sending: `Ledger::now_ms`);
    /// `None` (the default): each transaction's own `time_ms`. `height` is the height the reads reflect
    /// (`Ledger::height`, the updaters' turn clock): a test that makes blocks of several transactions sets it per block;
    /// `None` (the default): none is given, and the updaters count their rounds.
    pub struct HarnessLedger {
        pub state: V03State,
        pub block_id: u64,
        pub fail_next: usize,
        pub now: Option<u64>,
        pub height: Option<u64>,
        /// (payer, label, outcome) of every settled transaction.
        pub log: Vec<(AccountId, String, TxOutcome)>,
        /// (block, root actor, message) of every transaction the chain applied (`Ledger::messages_to`).
        pub applied: Vec<(u64, Actor, Vec<u8>)>,
        /// Whether `Ledger::messages_to` gives them (default); off, it gives none, as a backend that does not say.
        pub serve_messages: bool,
    }

    impl HarnessLedger {
        pub fn new(payers: &[PayerKey]) -> Self {
            let mut accounts = vec![
                (system_accounts::fee_state_account_id(), system_accounts::fee_state_account()),
                (system_accounts::fee_escrow_account_id(), Account::default()),
                (system_accounts::fee_inbox_account_id(), Account::default()),
            ];
            for key in payers {
                accounts.push((crate::lez::payer_account(key), Account::funded(1 << 100)));
            }
            let state = V03State::new().with_public_accounts(accounts);
            let state = compat::named_programs(state, [(programs::fee_account_id(), programs::fee())]);
            let state = compat::genesis_programs(state, [(harness::ferrata_program(), true)]);
            Self {
                state,
                block_id: 2,
                fail_next: 0,
                now: None,
                height: None,
                log: Vec::new(),
                applied: Vec::new(),
                serve_messages: true,
            }
        }

        /// The Ferrata program's account.
        pub fn program() -> AccountId {
            harness::ferrata_account()
        }

        pub fn balance(&self, key: &PayerKey) -> u128 {
            self.state
                .get_account_by_id(crate::lez::payer_account(key))
                .data
                .native_balance()
                .unwrap_or(0)
        }
    }

    impl Ledger for HarnessLedger {
        fn actor_state(&self, actor: Actor) -> Result<Vec<u8>> {
            Ok(self.state.get_account_by_id(actor.account_id).data.actor_state(actor.program_account_id).to_vec())
        }

        fn now_ms(&self) -> Option<u64> {
            self.now
        }

        fn height(&self) -> Option<u64> {
            self.height
        }

        fn messages_to(&self, root: Actor, after: u64) -> Result<Option<(Vec<Vec<u8>>, u64)>> {
            if !self.serve_messages {
                return Ok(None);
            }
            let messages =
                self.applied.iter().filter(|(b, r, _)| *b > after && *r == root).map(|(_, _, m)| m.clone()).collect();
            Ok(Some((messages, self.block_id.saturating_sub(1).max(after))))
        }

        fn submit(&mut self, payer: &PayerKey, tx: &Tx, gas_limit: u64, max_fee: u128) -> Result<TxOutcome> {
            if self.fail_next > 0 {
                self.fail_next -= 1;
                bail!("connection reset (injected)");
            }
            let payer_id = crate::lez::payer_account(payer);
            let nonce = self.state.get_account_by_id(payer_id).nonce;
            let fee = FeeDeclaration::new(payer_id, gas_limit, 0, max_fee);
            let msg = PublicMessage::new(
                tx.root,
                tx.message.clone(),
                compat::declared(tx.actors.clone(), [payer_id]),
                BTreeMap::from([(payer_id, nonce)]),
                Some(fee),
                tx.evidence.clone(),
            );
            // From v0.4.1 (LEZ #1168) every signature is bound to the zone its chain runs in: the state's, which is
            // at hand here (this ledger settles on its own in-process state).
            #[cfg(feature = "lez-041")]
            let witness_set = compat::sign(&msg, &self.state.zone(), &[payer]);
            #[cfg(not(feature = "lez-041"))]
            let witness_set = compat::sign(&msg, &[payer]);
            let ptx = PublicTransaction::new(msg, witness_set);
            let (transitions, _) = trace_public(&ptx, &self.state, gas_limit);
            let lee_tx = LeeTransaction::Public(ptx);
            let view = match classify(&lee_tx) {
                Ok(v) => v,
                Err(e) => {
                    let out = TxOutcome { rejected: true, note: e, ..Default::default() };
                    self.log.push((payer_id, tx.label.clone(), out.clone()));
                    return Ok(out);
                }
            };
            let opening = opening_fee_state(&self.state);
            let mut summary = BlockFeeSummary::default();
            let before = self.state.get_account_by_id(payer_id).data.native_balance().unwrap_or(0);
            let out = match settle_charged_transaction(
                &lee_tx,
                &view,
                &mut self.state,
                &opening,
                self.block_id,
                self.now.unwrap_or(tx.time_ms),
                &mut summary,
            ) {
                Ok((_, charge)) => {
                    let after = self.state.get_account_by_id(payer_id).data.native_balance().unwrap_or(0);
                    let exit_code = transitions.iter().map(|t| t.exit_code).find(|c| *c != 0);
                    let out = TxOutcome {
                        applied: charge.revert.is_none(),
                        exit_code: if charge.revert.is_some() { exit_code } else { None },
                        rejected: false,
                        gas_exec: charge.gas_exec,
                        gas_stor: charge.gas_stor,
                        fee: before.saturating_sub(after),
                        block: self.block_id,
                        note: charge.revert.unwrap_or_default(),
                    };
                    if out.applied {
                        self.applied.push((self.block_id, tx.root, tx.message.clone()));
                    }
                    self.block_id += 1;
                    out
                }
                // Not admitted (a nonce, a fee the payer cannot cover, a max fee too low):
                // nothing is charged, nothing is included.
                Err(e) => TxOutcome { rejected: true, note: e, ..Default::default() },
            };
            self.log.push((payer_id, tx.label.clone(), out.clone()));
            Ok(out)
        }
    }
}
