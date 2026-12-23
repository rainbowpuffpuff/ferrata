//! The connection to the sequencer: LEZ's wallet (which builds, signs and sends every
//! transaction), the follower that reads the result of each, and the manifest.

use std::{
    fs,
    path::{Path, PathBuf},
    time::Duration,
};

use anyhow::{bail, ensure, Result};
use common::{block::BedrockStatus, transaction::LeeTransaction, HashType};
use lee::{AccountId, Actor, PrivateKey};
use sequencer_service_rpc::SequencerClient;
use wallet::{AccountIdentity, AccountMention, WalletCore};

use crate::{
    blocklog,
    follower::{Follower, Receipt},
    manifest::{self, HarnessTables, Row},
    plan::{exit_name, Pda},
};

/// How many blocks after its submission a transaction may still appear in; one that has not is
/// recorded as dropped by the sequencer.
pub const DROP_AFTER_BLOCKS: u64 = 4;

/// `DROP_AFTER_BLOCKS`, or `FERRATA_DROP_AFTER_BLOCKS` from the environment: on a zone of several sequencers a
/// transaction waits for the turn of a sequencer that holds it (checkpoint/attestor/zone-bridge.sh sets 40).
pub fn drop_after_blocks() -> u64 {
    std::env::var("FERRATA_DROP_AFTER_BLOCKS").ok().and_then(|v| v.parse().ok()).unwrap_or(DROP_AFTER_BLOCKS)
}

/// How long a transaction that was seen in a block may take to be final on Bedrock. The
/// sequencer gives up on an inscription Bedrock does not mine after 300 slots (its
/// `stale_refund_slots`), rewinds its head and includes the transactions again.
pub const SETTLE_TIMEOUT: Duration = Duration::from_secs(3000); // two stalls of rc3's 0.3.5-rc.1 node (1,215 s each) fit

/// Follow-head mode ([`Options::follow_head`]): a transaction not in a block after this many blocks since it was sent
/// (and [`FOLLOW_HEAD_DROP_AFTER`] at least) is sent again, the same bytes. LEZ's public testnet (out/scout/SCOUT.md
/// §1.3): blocks every 60 s (66-72 s on average), two of a committee of 5 or 6 producing in turns, and the node behind
/// the RPC not one of them (`isOurTurn` false), so a transaction waits for a producer's turn: 40 blocks are 40 to 47 min
/// of blocks (`FERRATA_DROP_AFTER_BLOCKS` still overrides it; zone-bridge.sh's several sequencers use 40 too).
pub const FOLLOW_HEAD_DROP_AFTER_BLOCKS: u64 = 40;
/// Follow-head mode: and not before this long after it was sent, whatever the blocks (a gap of up to about 30 min
/// produces none, so it adds nothing to the count; Sallyport waited up to 25 min for an inclusion there).
pub const FOLLOW_HEAD_DROP_AFTER: Duration = Duration::from_secs(45 * 60);
/// Follow-head mode: how long one transaction may be waited for, sent to settled: [`FOLLOW_HEAD_DROP_AFTER_BLOCKS`]
/// blocks of 70 s (47 min) and a gap of 30 min inside them fit, with 13 min to spare.
pub const FOLLOW_HEAD_SETTLE_TIMEOUT: Duration = Duration::from_secs(90 * 60);

/// Follow-head mode: where the follower's past states are kept for a rewind (`<run dir>/rewind/<height>.borsh`), as
/// hard links of earlier `follower.borsh` files (each save writes a new one and renames it into place, so a link keeps
/// the old one whole: no copy). The sequencer replaces blocks at its head when their inscriptions are not mined in time
/// (LEZ's public testnet did at block 22203 on 18 December 2026, half an hour into run-021); a follower that applied
/// them must go back to a state on the new chain. [`Live::rewind`].
const REWIND_DIR: &str = "rewind";
/// A state is kept at least this many blocks above the last one kept (`FERRATA_REWIND_STEP`, default 32: 35 min of
/// the public testnet's blocks).
fn rewind_step() -> u64 {
    std::env::var("FERRATA_REWIND_STEP").ok().and_then(|v| v.parse().ok()).filter(|v| *v > 0).unwrap_or(32)
}
/// The newest this many states are kept (`FERRATA_REWIND_KEEP`, default 8: 4.6 h of the public testnet's blocks at
/// least, more when saves are rarer; about 43 MB each there).
fn rewind_keep() -> usize {
    std::env::var("FERRATA_REWIND_KEEP").ok().and_then(|v| v.parse().ok()).filter(|v| *v > 0).unwrap_or(8)
}
/// The time now, `YYYY-MM-DDTHH:MM:SSZ` (the civil date of the days since 1970: H. Hinnant's algorithm).
fn utc_now() -> String {
    let secs = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs());
    let (days, rem) = ((secs / 86_400) as i64, secs % 86_400);
    let z = days + 719_468;
    let (era, doe) = (z.div_euclid(146_097), z.rem_euclid(146_097));
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + i64::from(m <= 2);
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z", rem / 3600, rem % 3600 / 60, rem % 60)
}

/// The states kept in `dir`, by height.
fn rewind_states(dir: &Path) -> Result<Vec<(u64, PathBuf)>> {
    let mut out = Vec::new();
    if dir.is_dir() {
        for entry in fs::read_dir(dir)? {
            let path = entry?.path();
            let height = path.file_name().and_then(|n| n.to_str()).and_then(|n| n.strip_suffix(".borsh")).and_then(|n| n.parse::<u64>().ok());
            if let Some(height) = height {
                out.push((height, path));
            }
        }
    }
    out.sort();
    Ok(out)
}

pub struct Options {
    pub rpc: String,
    pub run_dir: PathBuf,
    pub out_dir: PathBuf,
    pub harness_results: PathBuf,
    pub sequencer_log: Option<PathBuf>,
    /// Gas limit declared for the program's job steps.
    pub gas_limit: u64,
    /// Follow only blocks that are final on Bedrock, and treat a transaction as settled only
    /// then. Without a Bedrock (LEZ's mock) no block ever becomes final: follow the head.
    pub wait_final: bool,
    /// Follow-head mode, an explicit choice and never a default: a zone that has a Bedrock is followed to the
    /// sequencer's head (`wait_final` off), a transaction is settled once it is in a block there, and the record says
    /// so (`settled_on: head`) until `ferrata-day1 recheck-final` has seen each one's block Finalized. The waits are
    /// sized for slow blocks and long gaps ([`FOLLOW_HEAD_DROP_AFTER_BLOCKS`], [`FOLLOW_HEAD_SETTLE_TIMEOUT`]) and a
    /// remote sequencer is polled every 5 s. A remote zone's head is followed only in this mode ([`Live::open`]
    /// refuses `wait_final` off without it): LEZ's public testnet, whose finality lags about 7.8 h (SCOUT.md §1.4).
    pub follow_head: bool,
}

pub struct Live {
    pub wallet: WalletCore<SequencerClient>,
    pub follower: Follower,
    pub rows: Vec<Row>,
    pub harness: HarnessTables,
    pub opts: Options,
    pub phase: String,
}

/// The URL guards' parser (standard library only; the updater's `chain.rs` includes it too): the host a URL names,
/// a userinfo refused.
#[path = "rpcurl.rs"]
pub mod rpcurl;

/// The span of a block-range read: halved on an error, grown back after clean calls (shared with the bridge CLI).
#[path = "span.rs"]
pub mod span;

/// Only a sequencer on this machine: the wallet's own default is LEZ's public testnet. The one exception is the
/// day-one deployment (`lez/testnet04/day1.sh`): another sequencer when `FERRATA_SEQUENCER_REMOTE` names exactly that
/// URL (the script sets it to the URL it was given). Reading it is then allowed; sending to it needs
/// `FERRATA_TESTNET_SEND=yes` too ([`check_send`], at every place a transaction leaves: `send`, `send_mentions`,
/// `send_raw` here, the updater's `SequencerLedger::submit`, `ferrata-day1`'s `send` and `fund`, and at the drivers'
/// `open`). "On this machine" is decided on the URL's host read strictly ([`rpcurl`]: a userinfo is refused, so the
/// host is the one the client connects to); a loopback port forwarded elsewhere is beyond any URL check.
pub fn check_loopback(rpc: &str) -> Result<()> {
    if rpcurl::is_loopback(rpc) || remote_named(rpc) {
        return Ok(());
    }
    match rpcurl::parse(rpc) {
        Err(why) => bail!("refusing {why}"),
        Ok(u) => bail!(
            "refusing to talk to {}: only a local sequencer (another needs FERRATA_SEQUENCER_REMOTE={rpc})",
            u.host
        ),
    }
}

/// `rpc` is the sequencer the day-one deployment was given: `FERRATA_SEQUENCER_REMOTE` is exactly this URL, and the URL
/// reads strictly (no userinfo).
pub fn remote_named(rpc: &str) -> bool {
    std::env::var("FERRATA_SEQUENCER_REMOTE").is_ok_and(|named| !named.is_empty() && named == rpc)
        && rpcurl::parse(rpc).is_ok()
}

/// Before a transaction is sent: a sequencer on this machine, or the named one with `FERRATA_TESTNET_SEND=yes` (the
/// owner's decision; nothing here sets it).
pub fn check_send(rpc: &str) -> Result<()> {
    if rpcurl::is_loopback(rpc) {
        return Ok(());
    }
    ensure!(
        remote_named(rpc) && std::env::var("FERRATA_TESTNET_SEND").as_deref() == Ok("yes"),
        "refusing to send to {rpc}: a sequencer not on this machine needs FERRATA_TESTNET_SEND=yes and FERRATA_SEQUENCER_REMOTE={rpc} (and no userinfo in the URL)"
    );
    Ok(())
}

fn wallet_config_json(rpc: &str, gas_limit: u64) -> String {
    format!(
        "{{\n  \"sequencer\": {{ \"sequencer_addr\": \"{rpc}\" }},\n  \"seq_poll_timeout\": \"1s\",\n  \
         \"seq_tx_poll_max_blocks\": 120,\n  \"seq_poll_max_retries\": 2,\n  \"seq_block_poll_max_amount\": 100,\n  \
         \"gas_limit\": {gas_limit}\n}}\n"
    )
}

/// A wallet home under the run directory, created on first use with the given public keys
/// imported. LEZ's wallet keeps its config and storage there.
pub fn open_wallet(home: &Path, rpc: &str, keys: &[PrivateKey]) -> Result<WalletCore<SequencerClient>> {
    check_loopback(rpc)?;
    fs::create_dir_all(home)?;
    let config_path = home.join("wallet_config.json");
    let storage_path = home.join("storage.json");
    // Always written: LEZ's wallet would otherwise create a default config pointing at its
    // public testnet.
    fs::write(&config_path, wallet_config_json(rpc, wallet::DEFAULT_GAS_LIMIT))?;
    let mut wallet = if storage_path.exists() {
        WalletCore::new_update_chain(config_path, storage_path, None, "")?
    } else {
        let (wallet, _mnemonic) = WalletCore::new_init_storage(config_path, storage_path, None, "")?;
        wallet
    };
    for key in keys {
        wallet.storage_mut().key_chain_mut().add_imported_public_account(wallet_key(key));
    }
    wallet.store_persistent_data()?;
    // From LEZ v0.4.0-rc2 the wallet simulates a public send and does not send one that reverts
    // (#1035); the scenario sends the program's and LEZ's refusals on purpose.
    #[cfg(feature = "lez-rc2")]
    wallet.set_allow_revert(true);
    Ok(wallet)
}

/// Where a v0.4.1 run keeps the id of the channel its chain was created on (hex, one line). Here rather than in
/// verify.rs, which reads it too (and re-exports both): the updater's sequencer backend compiles this file without it.
#[cfg(feature = "lez-041")]
pub const CHANNEL_ID_FILE: &str = "channel-id.txt";

/// The channel id a v0.4.1 run recorded ([`CHANNEL_ID_FILE`]).
#[cfg(feature = "lez-041")]
pub fn read_channel_id(path: &std::path::Path) -> Result<[u8; 32]> {
    let text = fs::read_to_string(path)
        .map_err(|e| anyhow::anyhow!("{}: {e} (a LEZ v0.4.1 run records its channel)", path.display()))?;
    let mut id = [0u8; 32];
    hex::decode_to_slice(text.trim().trim_start_matches("0x"), &mut id)
        .map_err(|e| anyhow::anyhow!("{}: not a 32-byte hex channel id: {e}", path.display()))?;
    Ok(id)
}

/// LEZ v0.4.1: the channel the sequencer's chain was created on (RPC `getChannelId`), the zone its genesis is replayed
/// in; kept beside the run (`channel-id.txt`) so that `verify` replays the recorded blocks without the sequencer. A run
/// that already names one (a resumed run) must be on the same channel: another is refused, a missing file written.
#[cfg(feature = "lez-041")]
async fn channel_of(wallet: &WalletCore<SequencerClient>, run_dir: &std::path::Path) -> Result<[u8; 32]> {
    use sequencer_service_rpc::RpcClient as _;
    let id = wallet.client().get_channel_id().await.map_err(|e| anyhow::anyhow!("getChannelId: {e}"))?.0;
    let path = run_dir.join(CHANNEL_ID_FILE);
    if path.exists() {
        let recorded = read_channel_id(&path)?;
        ensure!(
            recorded == id,
            "the run was recorded on channel {} and the sequencer serves channel {}: not resumed",
            hex::encode(recorded),
            hex::encode(id)
        );
    } else {
        fs::write(&path, format!("{}\n", hex::encode(id)))?;
    }
    Ok(id)
}

impl Live {
    pub async fn open(opts: Options, keys: &[PrivateKey]) -> Result<Self> {
        ensure!(!(opts.follow_head && opts.wait_final), "follow-head mode follows the head: wait-final must be off");
        ensure!(
            opts.wait_final || opts.follow_head || rpcurl::is_loopback(&opts.rpc),
            "{}: a remote zone's head is followed only in follow-head mode (an explicit choice: day1.sh \
             FERRATA_DAY1_FOLLOW_HEAD=yes, ferrata-day1 --follow-head yes, the updater's [sequencer] follow_head = true)",
            opts.rpc
        );
        fs::create_dir_all(&opts.run_dir)?;
        let wallet = open_wallet(&opts.run_dir.join("wallet"), &opts.rpc, keys)?;
        let blocks_path = opts.run_dir.join("blocks.borsh");
        let state_path = opts.run_dir.join("follower.borsh");
        let follower = if blocks_path.exists() && state_path.exists() {
            // A resumed v0.4.1 run: the same channel as recorded (or its channel-id.txt written now, for `verify`).
            #[cfg(feature = "lez-041")]
            channel_of(&wallet, &opts.run_dir).await?;
            Follower::restore(&fs::read(&state_path)?, blocklog::load(&blocks_path)?)?
        } else {
            #[cfg(not(feature = "lez-041"))]
            let fresh = Follower::new();
            #[cfg(feature = "lez-041")]
            let fresh = Follower::in_channel(channel_of(&wallet, &opts.run_dir).await?);
            fresh
        };
        let rows_path = opts.run_dir.join("run.tsv");
        let rows = if rows_path.exists() { manifest::read(&rows_path)? } else { Vec::new() };
        let harness = HarnessTables::load(&opts.harness_results)?;
        let mut live = Self { wallet, follower, rows, harness, opts, phase: String::new() };
        if live.opts.follow_head {
            live.keep_rewind_state()?; // the state just loaded: a rewind during the first sync can go back to it
        }
        live.sync().await?;
        Ok(live)
    }

    /// Save the follower, the unabridged blocks and the manifest, to resume in another process. The follower's state
    /// is written to a new file renamed into place (a state kept for a rewind is a link to an earlier one); in
    /// follow-head mode one is kept every [`rewind_step`] blocks.
    pub fn save(&self) -> Result<()> {
        blocklog::save(&self.opts.run_dir.join("blocks.borsh"), &self.follower.blocks)?;
        let part = self.opts.run_dir.join("follower.borsh.part");
        fs::write(&part, self.follower.snapshot()?)?;
        fs::rename(&part, self.opts.run_dir.join("follower.borsh"))?;
        manifest::write(&self.opts.run_dir.join("run.tsv"), &self.rows)?;
        if self.opts.follow_head {
            self.keep_rewind_state()?;
        }
        Ok(())
    }

    /// Follow-head mode: `follower.borsh` (the state just saved, or just loaded) kept as `rewind/<height>.borsh` when
    /// it is [`rewind_step`] blocks above the last one kept, and only the newest [`rewind_keep`] kept.
    fn keep_rewind_state(&self) -> Result<()> {
        let saved = self.opts.run_dir.join("follower.borsh");
        if !saved.exists() {
            return Ok(());
        }
        let dir = self.opts.run_dir.join(REWIND_DIR);
        fs::create_dir_all(&dir)?;
        let height = self.follower.height();
        let mut kept = rewind_states(&dir)?;
        if kept.iter().all(|(h, _)| height >= h + rewind_step()) {
            let to = dir.join(format!("{height}.borsh"));
            let _ = fs::remove_file(&to);
            fs::hard_link(&saved, &to)?;
            kept.push((height, to));
        }
        while kept.len() > rewind_keep() {
            fs::remove_file(kept.remove(0).1)?;
        }
        Ok(())
    }

    /// Follow-head mode: the sequencer replaced blocks this follower applied (its head rewound). The highest block both
    /// chains share is found, the hashes of the follower's blocks compared with those `getBlockRange` serves (8 blocks
    /// a call, under the 10 MiB answer cap), down to the oldest state kept; the newest state kept at or below it is
    /// restored (its blocks: the follower's own up to it), and the new chain is followed from there. Recorded in
    /// `<run dir>/rewinds.tsv` and on stderr. A rewind below the oldest state kept is an error: nothing is guessed.
    async fn rewind(&mut self, head: u64) -> Result<()> {
        use sequencer_service_rpc::RpcClient as _;
        let dir = self.opts.run_dir.join(REWIND_DIR);
        let kept = rewind_states(&dir)?;
        let from = self.follower.height();
        let ours = |follower: &Follower, id: u64| follower.chain.iter().rev().find(|b| b.block_id == id).map(|b| b.hash.clone());
        let from_hash = ours(&self.follower, from).unwrap_or_default();
        let Some(oldest) = kept.first().map(|(h, _)| *h) else {
            bail!("follow-head: the sequencer replaced blocks up to {from} that the follower applied, and no state is kept to go back to ({})", dir.display());
        };
        let pace = Duration::from_millis(std::env::var("FERRATA_RPC_PACE_MS").ok().and_then(|v| v.parse().ok()).unwrap_or(500));
        let mut hi = from.min(head);
        let mut shared = None;
        'search: while hi >= oldest {
            let lo = hi.saturating_sub(7).max(oldest);
            tokio::time::sleep(pace).await;
            let blocks = self.wallet.client().get_block_range(lo, hi).await.map_err(|e| anyhow::anyhow!("getBlockRange {lo}..={hi}: {e}"))?;
            for b in blocks.iter().rev() {
                if ours(&self.follower, b.header.block_id).as_deref() == Some(b.header.hash.to_string().as_str()) {
                    shared = Some(b.header.block_id);
                    break 'search;
                }
            }
            if lo == oldest {
                break;
            }
            hi = lo - 1;
        }
        let Some(shared) = shared else {
            bail!("follow-head: the sequencer replaced blocks down to below the oldest state kept (block {oldest}; the follower was at {from}): it cannot go back");
        };
        let Some((at, path)) = kept.iter().rev().find(|(h, _)| *h <= shared).cloned() else {
            bail!("follow-head: no state kept at or below block {shared}, the last block both chains share");
        };
        let blocks: Vec<_> = self.follower.blocks.iter().filter(|b| b.header.block_id <= at).cloned().collect();
        let restored = Follower::restore(&fs::read(&path)?, blocks)?;
        ensure!(
            restored.tip.as_ref().map(|t| t.hash.to_string()) == ours(&self.follower, at),
            "follow-head: the state kept at block {at} is not the follower's block {at}"
        );
        self.follower = restored;
        for (h, p) in &kept {
            if *h > at {
                fs::remove_file(p)?; // a state of the replaced blocks
            }
        }
        let log = self.opts.run_dir.join("rewinds.tsv");
        let mut line = if log.exists() { String::new() } else { "utc\tfollower_was_at\tits_hash\thead\tlast_shared_block\trestored_at\n".to_string() };
        line.push_str(&format!("{}\t{from}\t{from_hash}\t{head}\t{shared}\t{at}\n", utc_now()));
        use std::io::Write as _;
        fs::OpenOptions::new().create(true).append(true).open(&log)?.write_all(line.as_bytes())?;
        eprintln!(
            "follow-head: the sequencer replaced its blocks above {shared} (the follower was at {from}, {from_hash}; head {head}): \
             the follower restored at block {at} ({}) follows the new chain",
            path.display()
        );
        Ok(())
    }

    /// Follow-head mode: does `block` (the follower's next) extend the follower's tip?
    fn extends_tip(&self, block: &common::block::Block) -> bool {
        self.follower.tip.as_ref().map_or(true, |tip| block.header.prev_block_hash == tip.hash)
    }

    fn save_rows(&self) -> Result<()> {
        manifest::write(&self.opts.run_dir.join("run.tsv"), &self.rows)
    }

    pub async fn head(&self) -> Result<u64> {
        self.wallet.get_last_block_id().await
    }

    /// Bring the follower up to the sequencer's chain: to its head, or, with a Bedrock, to the
    /// last block that is final there. Blocks of the head that are not final yet can still be
    /// replaced (the sequencer rewinds its head when an inscription is not mined), so the
    /// follower never applies one.
    pub async fn sync(&mut self) -> Result<Vec<Receipt>> {
        let head = self.head().await?;
        if !rpcurl::is_loopback(&self.opts.rpc) && remote_named(&self.opts.rpc) {
            return self.sync_ranges(head).await;
        }
        let mut receipts = Vec::new();
        let mut rewinds = 0;
        while self.follower.height() < head {
            let id = self.follower.height() + 1;
            // None: the head was rewound below `id` after `head` was read (on LEZ v0.4.0-rc3 with Logos
            // Blockchain 0.3.5-rc.1 the sequencer orphans unmined inscriptions and rewinds to the last final
            // block); the follower waits for the chain to come back.
            let Some(block) = self.wallet.get_block(id).await? else { break };
            if self.opts.wait_final && !matches!(block.bedrock_status, BedrockStatus::Finalized) {
                break;
            }
            if self.opts.follow_head && !self.extends_tip(&block) {
                rewinds += 1;
                ensure!(rewinds <= 3, "follow-head: the sequencer's chain changed under the follower 3 times in one read");
                self.rewind(head).await?;
                continue;
            }
            receipts.extend(self.follower.apply(block)?);
        }
        Ok(receipts)
    }

    /// [`Self::sync`] against the named remote sequencer (a public network, `FERRATA_SEQUENCER_REMOTE`): a block per
    /// call would be one request per block since genesis (21,887 on the public v0.4.1 testnet on 18 December 2026).
    /// Blocks are read with `getBlockRange` instead, at most LEZ's `MAX_BLOCK_RANGE_LEN` (1,024) a call; a call that
    /// fails is tried again with half the range (a response over the server's 10 MiB cap), down to a single block.
    /// Calls are paced: `FERRATA_RPC_PACE_MS` between them (default 500, at most two a second); `FERRATA_RPC_RANGE`
    /// sets the first range. The same blocks as `getBlock` serves, applied in order, under the same finality rule.
    async fn sync_ranges(&mut self, head: u64) -> Result<Vec<Receipt>> {
        use sequencer_service_rpc::RpcClient as _;
        let env = |k: &str, d: u64| std::env::var(k).ok().and_then(|v| v.parse::<u64>().ok()).unwrap_or(d);
        let pace = Duration::from_millis(env("FERRATA_RPC_PACE_MS", 500));
        // Halved on an error (the 10 MiB answer cap), grown back after clean calls (span.rs).
        let mut span = span::Span::new(env("FERRATA_RPC_RANGE", span::MAX_SPAN));
        let mut single_failures = 0u32;
        let mut receipts = Vec::new();
        // A replay of a public network's history takes long (every public transaction is executed again): the follower
        // is saved every minute, so that an interrupted first read resumes where it stopped (`Live::open`).
        let mut saved = std::time::Instant::now();
        let mut rewinds = 0;
        // Follow-head mode: a head below the follower's own is replaced blocks if the block at that head is not the
        // follower's (or an answer from behind if it is: then nothing to read yet)
        if self.opts.follow_head && head < self.follower.height() && head > 0 {
            tokio::time::sleep(pace).await;
            let at = self.wallet.client().get_block_range(head, head).await.map_err(|e| anyhow::anyhow!("getBlockRange {head}..={head}: {e}"))?;
            let theirs = at.first().map(|b| b.header.hash.to_string());
            if theirs.is_some() && theirs != self.follower.chain.iter().rev().find(|b| b.block_id == head).map(|b| b.hash.clone()) {
                rewinds += 1;
                self.rewind(head).await?;
            }
        }
        'ranges: while self.follower.height() < head {
            if saved.elapsed() >= Duration::from_secs(60) {
                self.save()?;
                saved = std::time::Instant::now();
                eprintln!("followed to block {} of {head} (saved)", self.follower.height());
            }
            let (start, end) = span.range(self.follower.height() + 1, head);
            tokio::time::sleep(pace).await;
            let blocks = match self.wallet.client().get_block_range(start, end).await {
                Ok(blocks) => {
                    single_failures = 0;
                    if span.answered() {
                        eprintln!("getBlockRange: {} clean calls; {} blocks a call again", span::GROW_AFTER, span.get());
                    }
                    blocks
                }
                Err(e) if span.failed() => {
                    eprintln!("getBlockRange {start}..={end}: {e}; again with {} blocks a call", span.get());
                    continue;
                }
                // One block a call and still an error: a transport failure is tried again (5 times, 10 s apart).
                Err(e) if single_failures < 5 => {
                    single_failures += 1;
                    eprintln!("getBlockRange {start}..={end}: {e}; again in 10 s ({single_failures} of 5)");
                    tokio::time::sleep(Duration::from_secs(10)).await;
                    continue;
                }
                Err(e) => bail!("getBlockRange {start}..={end}: {e}"),
            };
            if blocks.is_empty() {
                break; // the head was rewound below `start` after it was read (as `sync`)
            }
            for (k, block) in blocks.into_iter().enumerate() {
                if block.header.block_id != start + k as u64
                    || (self.opts.wait_final && !matches!(block.bedrock_status, BedrockStatus::Finalized))
                {
                    break 'ranges;
                }
                if self.opts.follow_head && !self.extends_tip(&block) {
                    rewinds += 1;
                    ensure!(rewinds <= 3, "follow-head: the sequencer's chain changed under the follower 3 times in one read");
                    self.rewind(head).await?;
                    continue 'ranges;
                }
                receipts.extend(self.follower.apply(block)?);
            }
        }
        Ok(receipts)
    }

    /// The blocks the sequencer has published after the follower's last one (with `wait_final`, those not final on
    /// Bedrock yet), at most [`span::MAX_SPAN`] of them: read, not checked or applied.
    pub async fn blocks_ahead(&self) -> Result<Vec<common::block::Block>> {
        use sequencer_service_rpc::RpcClient as _;
        let (first, head) = (self.follower.height() + 1, self.head().await?);
        if head < first {
            return Ok(Vec::new());
        }
        let last = head.min(self.follower.height() + span::MAX_SPAN);
        self.wallet
            .client()
            .get_block_range(first, last)
            .await
            .map_err(|e| anyhow::anyhow!("getBlockRange {first}..={last}: {e}"))
    }

    pub fn set_gas_limit(&mut self, gas_limit: u64) {
        let mut config = self.wallet.config().clone();
        config.gas_limit = gas_limit;
        self.wallet.set_config(config);
        // From LEZ v0.4.0-rc2 the wallet declares the gas it measured plus a margin unless the
        // limit is pinned (#1035); the scenario declares its own limits, as on v0.4.0-rc1.
        #[cfg(feature = "lez-rc2")]
        self.wallet.set_fee_params(wallet::FeeParams { gas_limit: Some(gas_limit), ..wallet::FeeParams::default() });
    }

    /// The state of `actor` as the sequencer serves it, checked against the follower's.
    pub async fn actor_state(&self, actor: Actor) -> Result<Vec<u8>> {
        let served = self
            .wallet
            .get_account_view(actor)
            .await?
            .map(|account| account.data.actor_state(actor.program_account_id).to_vec())
            .unwrap_or_default();
        let followed =
            self.follower.state.get_account_by_id(actor.account_id).data.actor_state(actor.program_account_id).to_vec();
        ensure!(
            served == followed,
            "the sequencer and the follower disagree on the state of {}@{}",
            actor.account_id,
            actor.program_account_id
        );
        Ok(served)
    }

    pub async fn balance(&self, account: AccountId) -> Result<u128> {
        self.wallet.get_account_balance(account).await
    }

    /// Lines of the sequencer's log that name `hash`.
    pub fn sequencer_lines(&self, hash: &str) -> Vec<String> {
        let Some(path) = &self.opts.sequencer_log else { return Vec::new() };
        let Ok(text) = fs::read_to_string(path) else { return Vec::new() };
        text.lines().filter(|l| l.contains(hash)).map(str::to_string).collect()
    }

    /// Wait until `hash` is settled: in a block the follower has applied (a block final on
    /// Bedrock, if there is one). `None` if the sequencer produced `drop_after_blocks()` blocks
    /// without ever including it. Also returns the head blocks it was seen in on the way: more
    /// than one means the sequencer rewound its head and included it again.
    pub async fn wait_settled(&mut self, hash: HashType, since_head: u64) -> Result<(Option<u64>, Vec<u64>)> {
        let started = std::time::Instant::now();
        let mut seen: Vec<u64> = Vec::new();
        let (drop_after, drop_floor, timeout) = self.waits();
        // A remote sequencer (the public testnet's shared RPC: at most about 2 calls a second) is asked every 5 s.
        let poll = if rpcurl::is_loopback(&self.opts.rpc) { Duration::from_millis(400) } else { Duration::from_secs(5) };
        loop {
            let found = self.wallet.get_transaction(hash).await?.map(|(_, block_id)| block_id);
            if let Some(block_id) = found {
                if seen.last() != Some(&block_id) {
                    if !seen.is_empty() {
                        println!("[{}] {hash} moved from block {} to block {block_id}: the head was rewound", self.phase, seen[seen.len() - 1]);
                    }
                    seen.push(block_id);
                }
                self.sync().await?;
                if self.follower.receipt(&hash).is_some() {
                    return Ok((Some(block_id), seen));
                }
            } else if seen.is_empty()
                && started.elapsed() >= drop_floor
                && self.head().await? >= since_head + drop_after
            {
                if self.wallet.get_transaction(hash).await?.is_none() {
                    return Ok((None, seen));
                }
            }
            ensure!(
                started.elapsed() < timeout,
                "{hash} was seen in block(s) {seen:?} but is not {} after {} s",
                if self.opts.wait_final { "final" } else { "settled" },
                timeout.as_secs()
            );
            tokio::time::sleep(poll).await;
        }
    }

    /// The waits of one transaction: dropped after (blocks, and not before this long), and the settle timeout. In
    /// follow-head mode the testnet's ([`FOLLOW_HEAD_DROP_AFTER_BLOCKS`]); `FERRATA_DROP_AFTER_BLOCKS` overrides the
    /// blocks in both modes.
    pub fn waits(&self) -> (u64, Duration, Duration) {
        if self.opts.follow_head {
            let blocks = std::env::var("FERRATA_DROP_AFTER_BLOCKS")
                .ok()
                .and_then(|v| v.parse().ok())
                .unwrap_or(FOLLOW_HEAD_DROP_AFTER_BLOCKS);
            (blocks, FOLLOW_HEAD_DROP_AFTER, FOLLOW_HEAD_SETTLE_TIMEOUT)
        } else {
            (drop_after_blocks(), Duration::ZERO, SETTLE_TIMEOUT)
        }
    }

    /// How a settled transaction was settled: `final` (its block final on Bedrock, or a zone without one followed to
    /// its head as before) or `head` (follow-head mode: in a block at the head; `recheck-final` confirms it later).
    pub fn settled_on(&self) -> &'static str {
        if self.opts.follow_head {
            "head"
        } else {
            "final"
        }
    }

    fn harness_columns(&self, row: &mut Row, harness: &Option<(&'static str, String)>) {
        if let Some((table, label)) = harness {
            match self.harness.get(table, label) {
                Some(h) => {
                    row.harness_exec_gas = h.exec_gas.to_string();
                    row.harness_stor_gas = h.stor_gas.to_string();
                    row.harness_result = h.result.clone();
                }
                None => row.harness_result = format!("(no row \"{label}\" in {table}.md)"),
            }
        }
    }

    /// Record a transaction that was sent: wait for it, read its receipt from the follower.
    pub async fn settle(&mut self, sent: Sent) -> Result<Outcome> {
        let Sent { step, hash, since_head, payer, balance_before, harness, note, sent_at } = sent;
        let mut row = Row { phase: self.phase.clone(), step: step.clone(), tx_hash: hash.to_string(), note, ..Row::default() };
        self.harness_columns(&mut row, &harness);
        let (included, seen) = self.wait_settled(hash, since_head).await?;
        if seen.len() > 1 {
            let first = seen[..seen.len() - 1].iter().map(u64::to_string).collect::<Vec<_>>().join(", ");
            row.note = format!("first included in block {first} of a head the sequencer rewound; {}", row.note);
        }
        let receipt = self.follower.receipt(&hash).cloned();
        match (&included, &receipt) {
            (Some(block_id), Some(receipt)) => {
                ensure!(*block_id == receipt.block_id, "{step}: the sequencer and the follower disagree on the block");
                row = row.with_receipt(receipt, exit_name);
                if self.opts.follow_head {
                    // Follow-head mode: `ferrata-day1 recheck-final` later reads this row's block Finalized, or not.
                    row.note = format!("settled on the head, not yet final; {}", row.note);
                }
                if let Some(payer) = payer {
                    let after = self.balance(payer).await?;
                    row.payer_debit = balance_before.saturating_sub(after).to_string();
                }
            }
            (None, None) => {
                row.status = "dropped".to_string();
                let lines = self.sequencer_lines(&hash.to_string());
                let reason = lines.iter().map(|l| log_message(l)).collect::<Vec<_>>().join(" | ");
                row.note = if reason.is_empty() {
                    format!("not included within {} blocks; {}", self.waits().0, row.note)
                } else {
                    format!("sequencer: {reason}; {}", row.note)
                };
            }
            _ => bail!("{step}: the sequencer and the follower disagree on whether {hash} is included"),
        }
        println!(
            "[{}] {:<58} {:<9} {:>4} gas {:>9} block {:>4} +{:>5.1}s {}",
            self.phase,
            row.step,
            row.status,
            row.exit,
            row.exec_gas,
            row.block,
            sent_at.elapsed().as_secs_f64(),
            row.tx_hash
        );
        self.rows.push(row.clone());
        self.save_rows()?;
        Ok(Outcome { row, receipt })
    }

    /// Send one public transaction through LEZ's wallet: `actors` are declared in order, the
    /// message goes to `actors[root]`, `payer` pays (co-signing if it is not an actor).
    pub async fn send(&mut self, tx: Tx) -> Result<Result<Sent, Outcome>> {
        check_send(&self.opts.rpc)?;
        let mentions: Vec<AccountMention> = tx.actors.iter().map(|pda| mention(*pda)).collect();
        self.send_mentions(tx, mentions).await
    }

    /// `tx` with these account mentions instead of its PDAs (for actors that are not PDAs).
    pub async fn send_mentions(&mut self, tx: Tx, mentions: Vec<AccountMention>) -> Result<Result<Sent, Outcome>> {
        check_send(&self.opts.rpc)?;
        self.sync().await?;
        let gas_limit = tx.gas_limit.unwrap_or(self.opts.gas_limit);
        self.set_gas_limit(gas_limit);
        let balance_before = self.balance(tx.payer).await?;
        let since_head = self.head().await?;
        match self.wallet.send_pub_tx_paid_by(mentions, tx.root, tx.message, Some(tx.payer)).await {
            Ok(hash) => Ok(Ok(Sent {
                step: tx.step,
                hash,
                sent_at: std::time::Instant::now(),
                since_head,
                payer: Some(tx.payer),
                balance_before,
                harness: tx.harness,
                note: tx.note,
            })),
            Err(error) => {
                let mut row = Row {
                    phase: self.phase.clone(),
                    step: tx.step,
                    status: "rejected".to_string(),
                    gas_limit: gas_limit.to_string(),
                    note: format!("{error}: {error:?}"),
                    ..Row::default()
                };
                self.harness_columns(&mut row, &tx.harness);
                println!("[{}] {:<58} rejected: {}", self.phase, row.step, row.note);
                self.rows.push(row.clone());
                self.save_rows()?;
                Ok(Err(Outcome { row, receipt: None }))
            }
        }
    }

    /// Send with explicit mentions and wait.
    pub async fn submit_mentions(&mut self, tx: Tx, mentions: Vec<AccountMention>) -> Result<Outcome> {
        match self.send_mentions(tx, mentions).await? {
            Ok(sent) => self.settle(sent).await,
            Err(outcome) => Ok(outcome),
        }
    }

    /// Send and wait.
    pub async fn submit(&mut self, tx: Tx) -> Result<Outcome> {
        match self.send(tx).await? {
            Ok(sent) => self.settle(sent).await,
            Err(outcome) => Ok(outcome),
        }
    }

    /// Send an already built transaction (not through the wallet's builders).
    pub async fn send_raw(&mut self, step: &str, tx: LeeTransaction, note: String) -> Result<Outcome> {
        use wallet::WalletSequencerClient as _;
        check_send(&self.opts.rpc)?;
        self.sync().await?;
        let since_head = self.head().await?;
        let hash = tx.hash();
        match self.wallet.client().send_transaction(tx).await {
            Ok(returned) => {
                ensure!(returned == hash, "the sequencer returned another hash");
                self.settle(Sent {
                    step: step.to_string(),
                    hash,
                    sent_at: std::time::Instant::now(),
                    since_head,
                    payer: None,
                    balance_before: 0,
                    harness: None,
                    note,
                })
                .await
            }
            Err(error) => {
                let row = Row {
                    phase: self.phase.clone(),
                    step: step.to_string(),
                    tx_hash: hash.to_string(),
                    status: "rejected".to_string(),
                    note: format!("sequencer RPC: {error}; {note}"),
                    ..Row::default()
                };
                println!("[{}] {:<58} rejected: {}", self.phase, row.step, row.note);
                self.rows.push(row.clone());
                self.save_rows()?;
                Ok(Outcome { row, receipt: None })
            }
        }
    }
}

/// The message part of a log line (after the logger's `[time level target]` prefix).
pub fn log_message(line: &str) -> String {
    match line.find("] ") {
        Some(i) => line[i + 2..].trim().to_string(),
        None => line.trim().to_string(),
    }
}

pub fn mention(pda: Pda) -> AccountMention {
    AccountIdentity::PublicPda { program: pda.program, seed: pda.seed }.select_program_actor_state(pda.program)
}

/// A public transaction to send.
pub struct Tx {
    pub step: String,
    /// (harness table, row label) of the same step in `lez/results/`.
    pub harness: Option<(&'static str, String)>,
    pub actors: Vec<Pda>,
    pub root: usize,
    pub message: Vec<u8>,
    pub payer: AccountId,
    /// `None`: the run's gas limit for job steps.
    pub gas_limit: Option<u64>,
    pub note: String,
}

/// A transaction the sequencer's RPC accepted.
pub struct Sent {
    pub step: String,
    pub hash: HashType,
    /// When the sequencer's RPC accepted it (the row's `+s` is the time to its inclusion and
    /// to the follower's reading of it).
    pub sent_at: std::time::Instant,
    pub since_head: u64,
    pub payer: Option<AccountId>,
    pub balance_before: u128,
    pub harness: Option<(&'static str, String)>,
    pub note: String,
}

pub struct Outcome {
    pub row: Row,
    pub receipt: Option<Receipt>,
}

impl Outcome {
    pub fn applied(&self) -> bool {
        self.row.status == "applied"
    }

    pub fn exit_code(&self) -> Option<u32> {
        self.receipt.as_ref().and_then(|r| r.exit_code)
    }

    pub fn expect_applied(self) -> Result<Self> {
        ensure!(self.applied(), "{}: expected to apply, got {} {} {}", self.row.step, self.row.status, self.row.exit, self.row.note);
        Ok(self)
    }

    pub fn expect_exit(self, code: u8) -> Result<Self> {
        ensure!(
            self.exit_code() == Some(u32::from(code)),
            "{}: expected exit {code}, got {} {} {}",
            self.row.step,
            self.row.status,
            self.row.exit,
            self.row.note
        );
        Ok(self)
    }
}

/// A key as LEZ's wallet imports it: the private key on the release candidates.
#[cfg(not(feature = "lez-040"))]
pub fn wallet_key(key: &lee::PrivateKey) -> lee::PrivateKey {
    key.clone()
}

/// A key as LEZ's wallet imports it: from v0.4.0 a public account is its secret, from which the key at each nonce
/// derives (LEZ #1135); the driver's 32 key bytes are that secret.
#[cfg(feature = "lez-040")]
pub fn wallet_key(key: &lee::PrivateKey) -> lee::signature::PublicAccountSecret {
    lee::signature::PublicAccountSecret::new(*key.value())
}

/// The out-of-gas detour's gas limit (scenario.rs, fresh.rs): LEZ's wallet default on the release candidates
/// (2,000,000), which the step exceeds.
#[cfg(not(feature = "lez-040"))]
pub const DETOUR_GAS: u64 = wallet::DEFAULT_GAS_LIMIT;
#[cfg(not(feature = "lez-040"))]
pub const DETOUR_GAS_STEP: &str = "with the wallet's default gas limit";
/// On LEZ v0.4.0 the wallet's default is `fee_core::market::MAX_GAS_EXEC` (lez/wallet/src/lib.rs), which covers the
/// step: the detour declares the release candidates' 2,000,000 itself, to keep showing an out-of-gas revert charged
/// its whole limit.
#[cfg(feature = "lez-040")]
pub const DETOUR_GAS: u64 = 2_000_000;
#[cfg(feature = "lez-040")]
pub const DETOUR_GAS_STEP: &str = "with a 2,000,000 gas limit (the release candidates' wallet default)";
/// The detour row's note: why 2,000,000.
#[cfg(not(feature = "lez-040"))]
pub const DETOUR_GAS_NOTE: &str = "LEZ's wallet declares 2,000,000 by default";
#[cfg(feature = "lez-040")]
pub const DETOUR_GAS_NOTE: &str = "the release candidates' wallet declared 2,000,000 by default (v0.4.0's: MAX_GAS_EXEC)";
