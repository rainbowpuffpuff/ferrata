//! What the monitor keeps across restarts: one JSON file, rewritten atomically (temporary file,
//! fsync, rename) after every poll and before and after every transaction.
//!
//! The vault is the source of truth. A restarted monitor rescans the vault's events from the block
//! after the last one it finished (less a reorganisation margin), or from `--start-block` without a
//! file, and re-reads every pending candidate from the vault before it acts, so a lost or stale file
//! costs a rescan, never a missed cancellation. The file adds what the chain cannot give back: the
//! cancellations per state (a candidate cancelled twice brings the checkpoint pause), the finalised
//! checkpoints already audited, consecutive pinned candidate reads, the alerts already raised, and those not yet
//! delivered.

use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::io::Write as _;
use std::path::Path;

use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};

use crate::alert::Level;
use crate::chain::{InFlight, OnChain};
use crate::check::{Candidate, Verdict};

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum Status {
    /// In the vault, not yet decided or passed.
    Pending,
    /// Cancelled by this monitor.
    CancelledByUs,
    /// Gone from the vault without this monitor's cancellation (finalised, or cancelled by another).
    Gone,
    /// Built on a state that is no longer the vault's final state: it can never be finalised.
    Stale,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum TerminalRead {
    Gone,
    Stale,
}

/// The last pinned read, and how many consecutive passes saw the same terminal condition. Kept in the
/// state file so a restart cannot turn a single old observation into the last required confirmation.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CandidateRead {
    pub block: u64,
    pub onchain: Option<OnChain>,
    pub final_state: crate::node::H32,
    pub terminal: Option<TerminalRead>,
    pub passes: u8,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Tracked {
    pub candidate: Candidate,
    pub status: Status,
    pub verdict: Option<Verdict>,
    #[serde(default)]
    pub read: Option<CandidateRead>,
    /// The submission's log position (block, log index): a submission read again is this one when its position is
    /// the same, an earlier one when it is lower, a new one when it is higher. `None` in a file written before.
    #[serde(default)]
    pub submitted_log: Option<(u64, u64)>,
    /// Chain time the monitor first saw it.
    pub first_seen_at: u64,
    /// The cancellation this monitor sent, once mined.
    pub cancel_tx: Option<String>,
    pub cancelled_at: Option<u64>,
    /// The block that cancellation was mined in: from there on the vault is read again for the candidate, so a
    /// reorganisation that takes the cancellation away is seen. `None` in a file written before.
    #[serde(default)]
    pub cancelled_block: Option<u64>,
}

/// An alert raised but not yet delivered to every sink it needs (a second reviewer's M-2 on the monitor): its line
/// is kept with the sinks still owed, and tried again with a growing pause, so a pager that hung or failed once does
/// not lose the fact for good. Kept in the state file, so a restart does not lose it either.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Undelivered {
    pub line: String,
    pub level: Level,
    /// Raising order: critical alerts go first, then the oldest.
    pub seq: u64,
    /// Still to be appended to the alert log.
    pub log: bool,
    /// Still to be passed to the alert command.
    pub cmd: bool,
    pub attempts: u32,
    /// Wall-clock second of the next attempt.
    pub next_at: u64,
    pub last_error: Option<String>,
}

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Store {
    /// The vault this file belongs to (refused for another one).
    pub vault: String,
    /// The next Ethereum block to scan.
    pub next_block: u64,
    /// Candidates by `newState`, keyed `0x…` (a resubmission after a cancellation replaces the entry).
    pub candidates: BTreeMap<String, Tracked>,
    /// Cancellations seen on the vault (`CandidateCancelled`, by anyone), per `newState`: transaction
    /// -> block, so that a rescan counts each once and a replayed submission counts only earlier ones.
    pub cancel_events: BTreeMap<String, BTreeMap<String, u64>>,
    /// Finalised checkpoints by index, with the `newState` and the audit's outcome.
    pub finalized: BTreeMap<u64, String>,
    /// Finalised checkpoints waiting for their audit: index -> the candidate (journal fields).
    pub to_audit: BTreeMap<u64, Candidate>,
    /// The `CheckpointFinalized` event last read at each index: an outcome in `finalized` is that event's, and an event
    /// read with other fields at the index (a reorganisation replaced it) is audited again (an independent review's H3).
    #[serde(default)]
    pub finalized_by: BTreeMap<u64, Candidate>,
    /// Revoked checkpoints whose revocation is not yet `--reorg-margin` blocks deep: index -> the block it was mined in
    /// (or read in). Read again at every poll; one a reorganisation took away goes back to its audit (H3).
    #[serde(default)]
    pub revoked_at: BTreeMap<u64, u64>,
    /// Keys of alerts already raised (one alert per fact).
    pub alerted: BTreeSet<String>,
    /// Raised alerts not yet delivered to every sink, by key ([`Undelivered`]).
    #[serde(default)]
    pub undelivered: BTreeMap<String, Undelivered>,
    /// The last raised alert's [`Undelivered::seq`].
    #[serde(default)]
    pub alert_seq: u64,
    /// Plain transactions broadcast and not yet seen mined, by duty (`cancel:<newState>`, `pause`,
    /// `revoke:<index>`): looked at every poll, replaced at their nonce while unmined (an independent review's H1).
    #[serde(default)]
    pub inflight: BTreeMap<String, InFlight>,
    /// Why the checkpoint pause is wanted and not yet seen on the vault (a state cancelled `--pause-after-cancels`
    /// times): asked for at every poll until it is mined or the vault is paused already.
    #[serde(default)]
    pub pause_wanted: Option<String>,
    /// This monitor's last pause, mined: its block, why, and its transaction, whose receipt is read again until it is
    /// `--reorg-margin` blocks deep (a pause the freeze authority lifts stays lifted: only a pause a reorganisation
    /// took away is sent again).
    #[serde(default)]
    pub pause_landed: Option<(u64, String, String)>,
    /// The lowest final height across the node views, and the chain time it last rose (stall watch).
    pub final_height: u64,
    pub final_height_since: u64,
    /// Chain time of this monitor's last `pauseCheckpoints`.
    pub paused_at: Option<u64>,
    /// Polls completed, over the file's life.
    pub polls: u64,
}

impl Store {
    /// The file at `path`, or a new store scanning from `start_block`.
    pub fn load_or_new(path: &Path, vault: &str, start_block: u64) -> Result<(Self, bool)> {
        if !path.exists() {
            return Ok((Self { vault: vault.to_owned(), next_block: start_block, ..Self::default() }, false));
        }
        let bytes = fs::read(path).with_context(|| format!("reading {}", path.display()))?;
        let s: Self = serde_json::from_slice(&bytes).with_context(|| format!("{} does not parse", path.display()))?;
        ensure!(s.vault.eq_ignore_ascii_case(vault), "{} belongs to vault {}, not {vault}", path.display(), s.vault);
        Ok((s, true))
    }

    /// Atomic rewrite: a crash leaves either the old file or the new one, never a torn one.
    pub fn save(&self, path: &Path) -> Result<()> {
        let tmp = path.with_extension("tmp");
        {
            let mut f = File::create(&tmp).with_context(|| format!("creating {}", tmp.display()))?;
            f.write_all(&serde_json::to_vec_pretty(self)?)?;
            f.sync_all()?;
        }
        fs::rename(&tmp, path).with_context(|| format!("renaming {} to {}", tmp.display(), path.display()))?;
        if let Some(dir) = path.parent().filter(|d| !d.as_os_str().is_empty()) {
            if let Ok(d) = File::open(dir) {
                let _ = d.sync_all();
            }
        }
        Ok(())
    }

    /// Cancellations of `new_state` seen in blocks before `block`.
    pub fn cancels_before(&self, new_state: &str, block: u64) -> usize {
        self.cancel_events.get(new_state).map_or(0, |m| m.values().filter(|&&b| b < block).count())
    }

    /// Records an alert key; true if it is new.
    pub fn first_time(&mut self, key: String) -> bool {
        self.alerted.insert(key)
    }
}
