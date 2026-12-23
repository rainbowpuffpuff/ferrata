//! `ferrata-relayer`: the relayer daemon for the Ferrata bridge (prototype, unaudited). The binary
//! (`src/bin/relayer.rs`) and `ferrata_relayer_module` run this code: the same arguments, rounds and
//! JSON lines; the binary prints the lines and stops on SIGTERM or SIGINT, the module keeps them and
//! stops when it is asked to.
//!
//! One loop, every `--poll-secs`:
//! 0. **Root imports** (with `--import-roots` and a zone), on a fixed cadence (bridge.md §5.4): in the first
//!    round of each `--import-every` period of Ethereum time, the newest record of the configuration's
//!    light-client instance on LEZ, the vault's slots 0 and 1 at its block (`eth_getProof`), and, when it
//!    covers deposits LEZ has not imported, `ImportRoot`, built and dry-run with `ferrata_wallet::import`
//!    ([`relayer::plan_root_import`]) and sent; the import is confirmed from `root(cid, n)`. A period whose
//!    attempt waits (no newer record yet) or fails is tried again in its next rounds; at most one import is
//!    sent per period, whenever the deposits came (the period done is kept in `<state>/root-import.json`).
//! 1. **Inbox.** Each `<inbox>/*.json` job ([`relayer::Job`]) handed over by a user who opts in, or by
//!    the checkpoint's collector or prover: a release (journal and seal), a rule (B) checkpoint (journal and
//!    seal, or its input, which the daemon proves itself: `--checkpoint-program`, [`crate::prover`]) or
//!    a gas drop (receipt). Checked ([`relayer`]), then sent; the file moves to `<state>/done/` or
//!    `<state>/refused/`, and one JSON line says what happened and why.
//! 2. **Candidates on the vault.** Every live candidate (anyone's, rebuilt from its event and checked
//!    against the digest the vault stored) whose wait is over is finalised with `finalizeAttested`. On a rule (A)
//!    vault a finalisation is a second proof that echoes a beacon: with `--checkpoint-program`, a zone and
//!    `--lez-account`, the daemon records the beacon if the vault has none from after the wait, sends its `Echo` on
//!    LEZ, and writes `<state>/needs-finalization.json` for the collector, whose `checkpoint-input` job with that
//!    `beaconIndex` it then proves and sends as `finalize`.
//! 3. **Fees.** Whatever the vault credited this relayer (checkpoint fees; relay fees whose push
//!    failed) is withdrawn with `claimOwed`.
//! 4. **Burns on LEZ** (with a zone): the configuration's burns past the newest accepted burn
//!    count; if there are any and no live candidate, `<state>/needs-checkpoint.json` tells the
//!    checkpoint's collector (`ferrata_attestor_module`, or `e2e/crown`, stage 7) to cut one.
//!
//! **Exactly once across kills and lost connections** (RFP-022 R.06). The daemon sends one Ethereum transaction
//! at a time. Before it is sent, `<state>/inflight.json` names it (what it does, the inbox job it books, its
//! calldata and the nonce it takes), and its hash once the node has it; the record goes only once the effect is
//! booked (the job moved to `done/`, the line written), and an effect is booked only once its transaction is
//! `--confirmations` deep on the node's chain (a receipt a reorganisation removes meanwhile is not booked: the record
//! stays and is resolved as below). Every round first resolves a record left by a killed or
//! cut-off daemon: mined and deep enough, it books what the transaction did (`"recovered": true`); mined and not yet
//! deep enough, or still pending, the round waits;
//! lost (not mined and unknown to the node, its nonce unspent), the same call is sent again **with the same
//! nonce**, so at most one of the two can ever be mined. Through `tx_sender_module` (`--send-via logos`) the record
//! carries the request's id; a killed daemon drives its open request to its end, and what the module cannot account
//! for (a request it no longer holds after a restart, `stuck`, a leg that failed after it began to leave) is settled
//! on the chain the same way, at the request's nonce (the module's own, from `send_status` or its durable history);
//! lost, it is sent again through the module with that nonce pinned. One daemon per state directory (`<state>/lock`). A root
//! import sent to LEZ is kept the same way (`<state>/root-import-inflight.json`) until `root(cid, n)` holds it. A gas
//! drop is journaled in `<state>/drops.json` ([`relayer::drop_step`]): recorded with the private nonce of the account
//! the credits come from before its credit is sent, one drop at a time; its job stays in the inbox until LEZ shows
//! that nonce moved (the credit applied); a credit not applied within `--drop-wait` (its send failed, a kill left it
//! unsent, LEZ dropped it) is sent again, built only on the recorded state of that account (a credit that lands while
//! the next is built is found, and nothing is sent), so LEZ applies at most one of them; after `--drop-max-sends`
//! credits, or once the deposit is claimed without it, the drop is given up (`gas-drop-given-up`).
//!
//! Keys: an Ethereum keystore file (`--keystore`, `--password-file`), or, on a local anvil only,
//! `--unlocked` (the node signs). The LEZ side: a sequencer through LEZ's wallet with the relayer's own
//! seed (`--sequencer`, feature `lez-wallet`), or the mini-app devnet's zone (`--lez-devnet`, a stand-in
//! for tests: the devnet signs and settles). The relayer holds no user secret: see `cli/src/relayer.rs`.

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use alloy::network::TransactionBuilder as _;
use alloy::primitives::{Address, Bytes, B256, U256};
use alloy::providers::{DynProvider, Provider};
use alloy::rpc::types::{TransactionReceipt, TransactionRequest};
use alloy::sol_types::SolCall;
use anyhow::{anyhow, bail, ensure, Context as _, Result};
use clap::{Parser, Subcommand};
use ferrata_lez_bridge_wire::BridgeState;
use serde_json::{json, Value};
use sha2::Digest as _;

use crate::eth::{self, IVault};
use crate::lez::{self, Context, Ledger as _, Zone};
use crate::prover::{Program, Prover, Step};
use crate::relayer::{self, DropBook, DropContext, DropStep, DropTerms, IRelayVault, Job, Relayer, RootImport};
use crate::{account, h32, hx};

#[derive(Parser, Clone, Debug)]
#[command(name = "ferrata-relayer", version, about = "The Ferrata relayer daemon (prototype, unaudited)")]
pub struct Cli {
    /// Any Ethereum JSON-RPC endpoint.
    #[arg(long, env = "FERRATA_ETH_RPC", global = true)]
    pub eth_rpc: Option<String>,
    /// The vault's address.
    #[arg(long, env = "FERRATA_VAULT", global = true)]
    pub vault: Option<Address>,
    /// Refuse to start or send unless the endpoint serves this chain id.
    #[arg(long, env = "FERRATA_CHAIN_ID", global = true)]
    pub chain_id: Option<u64>,
    /// The relayer's state directory (drop book, candidates, done and refused jobs).
    #[arg(long, env = "FERRATA_RELAYER_STATE", default_value = "relayer-state", global = true)]
    pub state: PathBuf,
    /// An Ethereum keystore file (Web3 Secret Storage) for the relayer's account.
    #[arg(long, env = "FERRATA_KEYSTORE", global = true)]
    pub keystore: Option<PathBuf>,
    /// A file holding the keystore's password.
    #[arg(long, env = "FERRATA_PASSWORD_FILE", global = true)]
    pub password_file: Option<PathBuf>,
    /// Local anvil only: send from this address and let the node sign (no key here).
    #[arg(long, global = true)]
    pub unlocked: Option<Address>,
    /// Submit releases whose proof pays no relay fee (an explicit exemption from the profitability check).
    #[arg(long, global = true)]
    pub accept_unpaid: bool,
    /// Bind a state directory from before state directories were bound (no identity.json) that holds an in-flight
    /// transaction to this chain, vault and account: only if they are the ones that wrote it (its record would be
    /// resolved, and perhaps resent, here). Without it such a directory is refused.
    #[arg(long, global = true)]
    pub adopt_state: bool,
    /// Highest gas limit a release may be sent with; its padded estimate (x 1.3 + 20,000) is refused above this. A
    /// release's recipient (bound in the proof) is called with all the gas left, so this bounds what a recipient that
    /// burns it can cost; checkpoint and fee calls run only the vault's own code and are not bounded. The default is
    /// the largest release on Sepolia, 661,632 gas (vault/GAS.md row 34, the vault's first release and its fee
    /// credits), padded to 880,122, rounded up to 1,000,000.
    #[arg(long, env = "FERRATA_MAX_GAS", default_value_t = 1_000_000, global = true)]
    pub max_gas: u64,
    /// Relay a paid release only when its fee covers its worst-case gas cost (gas limit x maxFeePerGas) plus this margin,
    /// in basis points (1,000: cost x 1.10 must fit the fee); a release that does not wait in the inbox. Off when
    /// absent: the deployed fee schedule's relay fees (0.2% of a 0.001, 0.01 or 0.1 ETH denomination) do not cover a
    /// release's gas at ordinary prices, so a relayer that must relay them leaves it off. `--max-gas` bounds every
    /// send either way.
    #[arg(long, env = "FERRATA_PROFIT_MARGIN_BPS", global = true)]
    pub profit_margin_bps: Option<u64>,
    /// What one base unit of an ERC-20 is worth in wei, as TOKEN=WEI or TOKEN=WEI/UNITS (WEI per UNITS base units);
    /// repeat per token. A release paying its relay fee in a token without a rate is refused: its fee, in the token's
    /// base units, says nothing about the ETH its gas costs. The rate is the operator's own, static policy.
    #[arg(long = "token-wei-per-unit", value_parser = parse_token_rate, global = true)]
    pub token_wei_per_unit: Vec<(Address, u128, u128)>,
    /// First block of the vault's events (its deployment block).
    #[arg(long, env = "FERRATA_FROM_BLOCK", default_value_t = 0, global = true)]
    pub from_block: u64,
    /// The LEZ sequencer's RPC endpoint (root imports, gas drops and the burn watch).
    #[arg(long, env = "FERRATA_SEQUENCER", global = true)]
    pub sequencer: Option<String>,
    /// The mini-app devnet's zone (`cli/examples/miniapp_devnet.rs`, `http://127.0.0.1:PORT/rpc`) in place of a
    /// sequencer: a stand-in for tests (reads and calls over the devnet's HTTP methods; the devnet signs and
    /// settles them in its LEZ harness). Loopback addresses only.
    #[arg(long, env = "FERRATA_LEZ_DEVNET", global = true)]
    pub lez_devnet: Option<String>,
    /// The zone through Logos Core's `lez_core` module, in place of --sequencer (only when the relayer runs as
    /// `ferrata_relayer_module`): the history (imported roots, published burns) read incrementally from the blocks of
    /// the LEZ node `lez_core` runs for the operator (its `start_sequencer`, a follower of the zone's channel), actor
    /// states with `get_account_public` and root imports sent with `send_generic_public_transaction` by `lez_core`'s
    /// open wallet, paid by --lez-account, then `poll_transaction_status`. The operator sets `lez_core` up first
    /// (docs/guides/operator-guide.md); the relayer opens no LEZ connection of its own.
    #[arg(long, global = true)]
    pub lez_core: bool,
    /// With --lez-core: the Bedrock tier (`bedrock_status`) a LEZ block must reach before the relayer keeps what it
    /// holds: `pending` (every block the node has, as --sequencer reads them; the default), `safe` or `finalized`.
    /// Blocks below it are read again each round until they reach it.
    #[arg(long, default_value = "pending", value_parser = ["pending", "safe", "finalized"], global = true)]
    pub lez_final_tier: String,
    /// With --lez-core: how long a root import may take to be included (`poll_transaction_status`), in seconds.
    #[arg(long, default_value_t = 120, global = true)]
    pub lez_include_wait: u64,
    /// The relayer's own seed file (its LEZ wallet's mnemonic).
    #[arg(long, env = "FERRATA_SEED", global = true)]
    pub seed: Option<PathBuf>,
    /// The LEZ wallet's home.
    #[arg(long, env = "FERRATA_LEZ_WALLET", global = true)]
    pub lez_wallet: Option<PathBuf>,
    /// A file holding the LEZ wallet's password.
    #[arg(long, env = "FERRATA_LEZ_PASSWORD_FILE", global = true)]
    pub lez_password_file: Option<PathBuf>,
    /// The bridge program's account id on LEZ (32-byte hex).
    #[arg(long, env = "FERRATA_BRIDGE_ACCOUNT", global = true)]
    pub bridge_account: Option<String>,
    /// The relayer's LEZ public account (32-byte hex): pays the fees of its public transactions (root
    /// imports), named in gas-drop receipts and paid the relay fee by the claims.
    #[arg(long, env = "FERRATA_RELAYER_LEZ_ACCOUNT", global = true)]
    pub lez_account: Option<String>,
    /// The private account of the relayer's seed that gas drops are sent from, sealed to each claimant's
    /// one-time account (default: private account /0).
    #[arg(long, default_value_t = 0, global = true)]
    pub drop_from_private: u32,
    /// The gas-drop guest's image id (32-byte hex).
    #[arg(long, env = "FERRATA_GASDROP_IMAGE_ID", global = true)]
    pub gasdrop_image_id: Option<String>,
    /// Native LEZ sent per gas drop.
    #[arg(long, default_value_t = 0, global = true)]
    pub drop_amount: u128,
    /// Seconds a gas drop's credit sent to LEZ may stay unapplied before it is sent again. It is sent again only on the
    /// state of the drop account the relayer's book recorded before the first send (a credit that lands meanwhile is
    /// found after the sync, and nothing is sent), so LEZ applies at most one of the credits of a drop.
    #[arg(long, default_value_t = 120, global = true)]
    pub drop_wait: u64,
    /// Credits sent for one gas drop at most: still not applied `--drop-wait` after the last of them, the drop is given
    /// up (`gas-drop-given-up`) and the next drops go (one drop at a time).
    #[arg(long, default_value_t = 5, global = true)]
    pub drop_max_sends: u32,
    /// Accept RISC Zero dev-mode (fake) gas-drop receipts: a local devnet whose proofs are fake too. Without it, a
    /// daemon started with RISC0_DEV_MODE set refuses to run gas drops (a fake receipt would be paid a real drop).
    #[arg(long, global = true)]
    pub accept_dev_mode_receipts: bool,
    /// Gas drops only (a network's published gas-drop relayer, `deploy/testnet/host/systemd/ferrata-gasdrop.service`):
    /// no Ethereum key and nothing sent to Ethereum (the vault is only read: its deposits, for the imported roots a
    /// receipt is checked against); every other job is refused; no root imports, finalisations or fee collection.
    /// Needs --sequencer, --gasdrop-image-id and --lez-account.
    #[arg(long, global = true)]
    pub gas_drops_only: bool,
    /// Import the vault's deposit roots on LEZ: each round, the bridge program's `ImportRoot` under the newest
    /// record of the configuration's light-client instance, when that record covers deposits LEZ has not
    /// imported (built and dry-run with ferrata-wallet's `import`, the code ferrata_bridge_module's
    /// `import_root` runs). Needs a zone (--sequencer, --lez-core or --lez-devnet) and --bridge-account.
    #[arg(long, global = true)]
    pub import_roots: bool,
    /// The root imports' period in seconds of Ethereum time: at most one import per period, tried from the first
    /// round of each (a fixed cadence, never in response to a deposit). 0: every round (tests).
    #[arg(long, default_value_t = 3600, global = true)]
    pub import_every: u64,
    /// The Groth16 prover, run as `<command> <input.json> <proof.json>` (RISC Zero's prover image: Docker on
    /// x86, or a remote prover); with it the relayer wraps holders' succinct release receipts.
    #[arg(long, env = "FERRATA_WRAP_COMMAND", global = true)]
    pub wrap_command: Option<PathBuf>,
    /// The vault's checkpoint program (its RISC Zero binary: `checkpoint_b.bin`, `checkpoint_b_lez040.bin`): with it and
    /// --wrap-command the relayer proves the checkpoints whose input its inbox is given (`checkpoint-input` jobs), one at
    /// a time, r0vm its child process. Its image id must be the vault's `checkpointImageId`; the start is refused otherwise.
    #[arg(long, env = "FERRATA_CHECKPOINT_PROGRAM", global = true)]
    pub checkpoint_program: Option<PathBuf>,
    /// RISC Zero's `r0vm`, of the release the vault's verifier takes: it proves the checkpoints (a build with GPU support
    /// proves on the GPU) and runs identity_p254 before every wrap. Default: the one RISC Zero's client finds for
    /// identity_p254; `r0vm` on the PATH for checkpoints.
    #[arg(long, env = "RISC0_SERVER_PATH", global = true)]
    pub r0vm: Option<PathBuf>,
    /// Threads of a checkpoint's proof (`RAYON_NUM_THREADS`; default: r0vm's own choice, every core).
    #[arg(long, value_parser = clap::value_parser!(u16).range(1..), global = true)]
    pub prove_threads: Option<u16>,
    /// The nice value of a checkpoint's proof (0 to 19): it leaves the CPU to the machine's other programs.
    #[arg(long, default_value_t = 10, value_parser = clap::value_parser!(u8).range(0..=19), global = true)]
    pub prove_nice: u8,
    /// Seconds a job may wait in the inbox for a temporary condition (root not final, delay, freeze, cap).
    #[arg(long, default_value_t = 7 * 24 * 3600, global = true)]
    pub max_job_age: u64,
    /// Seconds to wait for a sent transaction's receipt within a round. Past it the transaction stays in flight
    /// (`<state>/inflight.json`): the next rounds wait for it, or send the same call again with the same nonce
    /// once the node has lost it.
    #[arg(long, default_value_t = 180, global = true)]
    pub receipt_timeout: u64,
    /// Blocks a transaction must be deep on the node's chain, its own block counted, before what it did is booked (its
    /// job moved to done/, its record cleared, its line written); 1 books at the first receipt. Until then the record
    /// stays in flight and nothing else is sent; a receipt a reorganisation removed or moved is not booked, and the record
    /// is resolved as any other (still pending, lost and sent again with its nonce, or its effect found on the vault),
    /// its job still in the inbox (an independent review's M1: a release booked at its first receipt and then reorganised
    /// away stayed unpaid with its job in done/). Default: 3; 1 on a local anvil (an endpoint whose client version is
    /// anvil's), whose automine makes no block without a transaction, so a deeper wait there never ends. A reorganisation
    /// deeper than this is not covered.
    #[arg(long, env = "FERRATA_CONFIRMATIONS", value_parser = clap::value_parser!(u64).range(1..), global = true)]
    pub confirmations: Option<u64>,
    /// Seconds a plain-path transaction may stay pending before it is replaced at the same nonce with fees
    /// raised by 12.5%. Logos Core owns replacement on --send-via logos.
    #[arg(long, default_value_t = 180, global = true)]
    pub replace_after: u64,
    /// Highest maxFeePerGas, in wei, a send or a replacement is signed with (default 100 gwei): a higher estimate is
    /// lowered to it, and a send waits while the base fee and the priority fee alone are above it. On --send-via logos
    /// the request to tx_sender_module names the fee fields, which it signs at.
    #[arg(long, default_value_t = 100_000_000_000, global = true)]
    pub max_fee_per_gas: u128,
    /// Seconds a root import sent to LEZ may stay unapplied before it is planned again.
    #[arg(long, default_value_t = 600, global = true)]
    pub import_wait: u64,
    /// Seconds the daemon waits at start for its Ethereum endpoint to answer (an endpoint down at start is
    /// waited for, not a reason to stop). The whole start-up is bounded by it, a request that never comes back included
    /// (at least one --rpc-timeout: with 0, one attempt).
    #[arg(long, default_value_t = 600, global = true)]
    pub startup_wait: u64,
    /// Seconds one request to the Ethereum endpoint may take before it fails as the endpoint's (and is retried as any
    /// such failure is): an endpoint that accepts a request and never answers it holds no round, receipt wait or start-up
    /// for good (an independent review's M4). --receipt-timeout and --startup-wait bound their whole waits besides.
    #[arg(long, env = "FERRATA_RPC_TIMEOUT", default_value_t = 30, value_parser = clap::value_parser!(u64).range(1..), global = true)]
    pub rpc_timeout: u64,
    /// Where the relayer's Ethereum transactions go: `plain` (signed here, or by a local anvil with --unlocked, and
    /// sent over --eth-rpc; the default) or `logos` (Logos Core's `tx_sender_module`, signed by `keystore_module`
    /// through `signer_manager_module`; only when the relayer runs as `ferrata_relayer_module`). With `logos` and a
    /// key of its own as well, a transaction `tx_sender_module` did not broadcast goes the plain way (the fallback).
    #[arg(long, default_value = "plain", value_parser = ["plain", "logos"], global = true)]
    pub send_via: String,
    /// Where the relayer's Ethereum reads (and, with --send-via plain, its signed transactions) go: `rpc` (--eth-rpc;
    /// the default) or `eth_rpc_module` (Logos Core's Ethereum JSON-RPC module, `raw_rpc` for the chain --chain-id
    /// names, with the endpoint the operator configured there; only when the relayer runs as
    /// `ferrata_relayer_module`; --eth-rpc is then not used).
    #[arg(long, default_value = "rpc", value_parser = ["rpc", "eth_rpc_module"], global = true)]
    pub eth_via: String,
    /// With --send-via logos: the keystore account that sends (the relayer's address; its key's address when it
    /// has one here, which must then be the same).
    #[arg(long, global = true)]
    pub from: Option<Address>,
    /// With --send-via logos: seconds a transaction may wait for its approval before it is withdrawn.
    #[arg(long, default_value_t = 30, global = true)]
    pub approval_timeout: u64,
    #[command(subcommand)]
    pub command: Command,
}

#[derive(Subcommand, Clone, Debug)]
pub enum Command {
    /// The daemon.
    Run {
        /// The job inbox.
        #[arg(long, default_value = "relayer-inbox")]
        inbox: PathBuf,
        /// Seconds between rounds.
        #[arg(long, default_value_t = 12)]
        poll_secs: u64,
        /// Stop after this many rounds (0: run until stopped).
        #[arg(long, default_value_t = 0)]
        rounds: u64,
    },
    /// The vault's final state, live candidates, this relayer's balance and the drop book.
    Status,
    /// One protocol-fee collection (RFP-022 F.13, ADR 0048): the bridge program's `CollectFees` of `--token` under the
    /// newest record of the configuration's instance, built and dry-run as the root imports are, then sent from the
    /// relayer's LEZ account (anyone may send it: it mints only to the configuration's fee recipient, what the vault
    /// escrowed for it and LEZ has not minted yet). Needs a zone (--sequencer, --lez-core or --lez-devnet) and
    /// --bridge-account; refused on a zone that runs B1's program, which has no `CollectFees`.
    CollectFees {
        /// The token (ETH: the zero address).
        #[arg(long, default_value = "0x0000000000000000000000000000000000000000")]
        token: Address,
        /// Mint at most this many base units (default: all that is due), e.g. to stay within the token's mint bucket; a
        /// whole number of the token's LEZ unit.
        #[arg(long)]
        limit: Option<u128>,
        /// The record to read the vault under (default: the instance's newest): with an inbound depth, a record at
        /// least that many slots behind the newest one the configuration's clock has read.
        #[arg(long)]
        record_slot: Option<u64>,
    },
}

/// Where the daemon's JSON lines go: the binary prints each on standard output, the module keeps them.
pub type Sink = Arc<dyn Fn(Value) + Send + Sync>;

/// One JSON line: the time, the event, its fields.
pub fn line(event: &str, fields: Value) -> Value {
    let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    let mut line = json!({ "t": t, "event": event });
    if let (Some(obj), Some(extra)) = (line.as_object_mut(), fields.as_object()) {
        obj.extend(extra.clone());
    }
    line
}

fn log(sink: &Sink, event: &str, fields: Value) {
    sink(line(event, fields));
}

fn unix_now() -> u64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

/// Seconds since `file` was written (an inbox job's age).
fn file_age(file: &Path) -> u64 {
    std::fs::metadata(file).and_then(|m| m.modified()).ok().and_then(|t| t.elapsed().ok()).map_or(0, |d| d.as_secs())
}

/// Writes `bytes` to `path` through a temporary file beside it, synced before the rename: after a crash the
/// path holds the old or the new content, never a part.
fn write_atomic(path: &Path, bytes: &[u8]) -> Result<()> {
    use std::io::Write as _;
    let tmp = path.with_extension("tmp");
    let mut f = std::fs::File::create(&tmp)?;
    f.write_all(bytes)?;
    f.sync_all()?;
    std::fs::rename(&tmp, path)?;
    if let Some(dir) = path.parent() {
        if let Ok(d) = std::fs::File::open(dir) {
            let _ = d.sync_all();
        }
    }
    Ok(())
}

/// `TOKEN=WEI` or `TOKEN=WEI/UNITS` of `--token-wei-per-unit`.
fn parse_token_rate(text: &str) -> std::result::Result<(Address, u128, u128), String> {
    let (token, rate) = text.split_once('=').ok_or_else(|| format!("{text:?}: give TOKEN=WEI or TOKEN=WEI/UNITS"))?;
    let token: Address = token.trim().parse().map_err(|e| format!("{token:?} is not an address: {e}"))?;
    if token == Address::ZERO {
        return Err("ETH (address zero) pays its fee in wei and takes no rate".into());
    }
    let (wei, units) = rate.split_once('/').unwrap_or((rate, "1"));
    let wei: u128 = wei.trim().parse().map_err(|e| format!("{wei:?} is not a whole number of wei: {e}"))?;
    if wei == 0 {
        // A zero rate would value every paid fee at nothing, which --accept-unpaid then relays unpriced (an independent
        // review's L-1): a token worth nothing to this relayer is one it gives no rate.
        return Err("WEI must be at least 1 (leave the token out to refuse its paid releases)".into());
    }
    let units: u128 = units.trim().parse().map_err(|e| format!("{units:?} is not a whole number of units: {e}"))?;
    if units == 0 {
        return Err("UNITS must be at least 1".into());
    }
    Ok((token, wei, units))
}

/// The chain, vault and relayer account a state directory belongs to (`<state>/identity.json`): written at its first
/// start, compared at every later one before any record in it is read. Its in-flight transaction, nonce fence and job
/// records are that chain's; resent under another pin they could spend a nonce or repeat a chain-independent call
/// (`claimOwed`) on another deployment (a second reviewer's L-2).
#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
struct StateIdentity {
    chain_id: u64,
    vault: Address,
    relayer: Address,
}

/// Refuses a state directory that [`record_state`] bound to another identity; a directory not bound yet passes.
fn check_state(state: &Path, id: &StateIdentity) -> Result<()> {
    let path = state.join("identity.json");
    match std::fs::read(&path) {
        Ok(bytes) => {
            let was: StateIdentity =
                serde_json::from_slice(&bytes).with_context(|| format!("{} does not parse", path.display()))?;
            ensure!(
                was == *id,
                "the state directory {} belongs to chain {}, vault {:#x}, relayer {:#x}; this run is chain {}, vault \
                 {:#x}, relayer {:#x}: refusing to resend or book its records elsewhere (give this deployment a fresh \
                 --state directory)",
                state.display(),
                was.chain_id,
                was.vault,
                was.relayer,
                id.chain_id,
                id.vault,
                id.relayer
            );
            Ok(())
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(anyhow!("reading {}: {e}", path.display())),
    }
}

/// Binds a state directory to `id`, once: called by the daemon only after its start-up checks have read the pinned chain
/// and the vault from the endpoint and it holds the directory's lock, so a first start with a mistyped pin or vault, which
/// fails those checks, binds nothing (a second review of the fixes).
fn record_state(state: &Path, id: &StateIdentity) -> Result<()> {
    check_state(state, id)?;
    let path = state.join("identity.json");
    if path.exists() {
        return Ok(());
    }
    write_atomic(&path, &serde_json::to_vec_pretty(id)?)
}

/// The Ethereum transaction in flight (one at most): written before it is sent, removed once its effect is
/// booked (module documentation).
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct Inflight {
    /// What it does: `submitCandidate:<newState>`, `finalizeAttested:<newState>`, `finalize:<newState>` and
    /// `recordBeacon:<newState>` (rule (A)), `release:<NOut>`,
    /// `claimOwed:<token>`.
    pub key: String,
    pub label: String,
    /// The inbox job it books (its file name), if it came from the inbox.
    pub job: Option<String>,
    /// Its calldata to the vault.
    pub input: Bytes,
    /// The bounded gas limit, so a resend cannot acquire a different, unbounded limit. Old records have none and are
    /// priced again under the current ceiling before they are sent.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gas: Option<u64>,
    /// The nonce it takes; a lost transaction is sent again with it. Through `tx_sender_module`: the number its request
    /// took, once the module said it (`send_status`'s leg, or its history row); before that, the account's next.
    pub nonce: u64,
    /// Its hash, once the node has answered the send.
    pub hash: Option<B256>,
    /// When the record was written (Unix seconds).
    pub at: u64,
    /// The node's head when it was written: the transaction is in a later block.
    #[serde(default)]
    pub from_block: u64,
    /// `logos`: sent through `tx_sender_module` (`--send-via logos`); absent: the plain path.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub via: Option<String>,
    /// `tx_sender_module`'s request id, once its `send` answered.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub request: Option<String>,
    /// EIP-1559 fees of the last broadcast, needed for a node-acceptable same-nonce replacement.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_fee_per_gas: Option<u128>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_priority_fee_per_gas: Option<u128>,
    /// A release's relay fee in wei, so a resend or a replacement is priced against it again.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fee_wei: Option<U256>,
}

/// [`Inflight::via`] for the route through `tx_sender_module`.
const VIA_LOGOS: &str = "logos";

/// `--confirmations` on a live network when it is not given.
const DEFAULT_CONFIRMATIONS: u64 = 3;

/// What rule (A)'s collector is asked for, in the state directory: the candidate whose wait is over, the beacon recorded
/// after it and that beacon's nonce, now in a block of LEZ.
pub const NEEDS_FINALIZATION: &str = "needs-finalization.json";

/// `--confirmations` when it is not given: 1 on a local anvil (its default chain id, 31337, or a client version that
/// says so, read with retries), [`DEFAULT_CONFIRMATIONS`] otherwise.
async fn default_confirmations(p: &DynProvider, chain_id: u64) -> u64 {
    // A client that says it is not anvil gets the live default whatever its chain id (31337 is no proof of anvil: a
    // review of this default); chain id 31337 decides only when the probe gets no answer.
    match eth::retry_rpc(|| p.get_client_version()).await {
        Ok(v) if v.to_ascii_lowercase().starts_with("anvil") => 1,
        Ok(_) => DEFAULT_CONFIRMATIONS,
        Err(_) if chain_id == 31_337 => 1,
        Err(_) => DEFAULT_CONFIRMATIONS,
    }
}

impl Inflight {
    pub fn path(state: &Path) -> PathBuf {
        state.join("inflight.json")
    }

    pub fn load(state: &Path) -> Result<Option<Self>> {
        match std::fs::read(Self::path(state)) {
            Ok(b) => Ok(Some(serde_json::from_slice(&b).context("inflight.json")?)),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(e.into()),
        }
    }

    fn save(&self, state: &Path) -> Result<()> {
        write_atomic(&Self::path(state), &serde_json::to_vec_pretty(self)?)
    }

    fn clear(state: &Path) -> Result<()> {
        match std::fs::remove_file(Self::path(state)) {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => Err(e.into()),
            _ => Ok(()),
        }
    }
}

/// The block of the relayer's last mined transaction and the nonce after it (`<state>/fence.json`): a round reads
/// at a block at or above it, and a nonce below it is never used again, whatever a lagging node answers.
#[derive(Clone, Copy, Debug, Default, serde::Serialize, serde::Deserialize)]
pub struct Fence {
    pub block: u64,
    pub next_nonce: u64,
}

impl Fence {
    fn load(state: &Path) -> Self {
        std::fs::read(state.join("fence.json")).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default()
    }
}

/// A root import sent to LEZ, until `root(cid, n)` holds what its dry run said it writes.
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
struct ImportInflight {
    leaf_count: u64,
    /// `borsh(RootState)` the import writes.
    writes: Bytes,
    tx: String,
    at: u64,
}

/// An `Echo` sent to LEZ (`<state>/echo-inflight.json`), until the zone's blocks show it.
#[derive(serde::Serialize, serde::Deserialize)]
struct EchoInflight {
    nonce: B256,
    tx: String,
    at: u64,
}

struct Daemon {
    p: DynProvider,
    r: Relayer,
    state: PathBuf,
    from_block: u64,
    zone: Option<(Zone, Context)>,
    gasdrop_image_id: Option<[u8; 32]>,
    lez_me: Option<[u8; 32]>,
    drop_amount: u128,
    /// `--drop-wait`, `--drop-max-sends`.
    drop_wait: u64,
    drop_max_sends: u32,
    /// Tokens whose credited fees the relayer collects (ETH, and every token of a release it sent).
    tokens: std::collections::BTreeSet<Address>,
    /// The vault runs rule (B) (`mode() == 1`): candidates are finalised with `finalizeAttested`.
    rule_b: bool,
    /// `--gas-drops-only`.
    gas_drops_only: bool,
    /// A job deferred for longer than this (seconds) is refused.
    max_job_age: u64,
    /// The Groth16 prover command (wrapping), if any.
    wrap_command: Option<PathBuf>,
    /// `--r0vm`, for identity_p254.
    r0vm: Option<PathBuf>,
    /// `--checkpoint-program`: the relayer's own checkpoint prover.
    prover: Option<Prover>,
    /// The beacon nonce whose `Echo` this daemon has seen in a block of the zone (rule (A)): the zone is not read again
    /// for it.
    echo_seen: Option<B256>,
    /// `--receipt-timeout`, `--import-wait`.
    receipt_timeout: u64,
    /// `--confirmations` (resolved: 1 on a local anvil when not given).
    confirmations: u64,
    /// `--chain-id`, checked again before every signing or send route.
    chain_id: u64,
    /// `--replace-after`, `--max-fee-per-gas`.
    replace_after: u64,
    max_fee_per_gas: u128,
    import_wait: u64,
    /// `--max-gas`, `--profit-margin-bps`.
    max_gas: u64,
    profit_margin_bps: Option<u64>,
    /// `--token-wei-per-unit`: (wei, units) per token.
    token_rates: std::collections::BTreeMap<Address, (u128, u128)>,
    /// See [`Fence`]; and the block this round reads at.
    fence: Fence,
    at: Option<u64>,
    /// `--import-roots`.
    import_roots: bool,
    /// `--import-every` (seconds; 0: every round).
    import_every: u64,
    /// The period whose import is done (sent, or nothing to send).
    import_done: Option<u64>,
    /// `--send-via logos`: the Ethereum transactions go through Logos Core's `tx_sender_module`.
    logos: Option<crate::logos_send::Route>,
    sink: Sink,
}

/// Fees for a same-nonce replacement: 12.5% above the previous attempt on both fields, preserving
/// their difference so the maximum covers the priority fee. Nodes commonly require 10% or 12.5%.
fn replacement_fees(old_max: u128, old_priority: u128, ceiling: u128) -> Result<(u128, u128)> {
    ensure!(old_max >= old_priority, "recorded maxFeePerGas {old_max} is below maxPriorityFeePerGas {old_priority}");
    // old + ceil(old / 8): at least 12.5% more, never rounded below it (old * 9 / 8 floored 9 to 10 and 10 to 11, which
    // a node asking for 12.5% refuses every round: a second reviewer's L-1).
    let bump = |old: u128| -> Result<u128> {
        if old == 0 {
            return Ok(0);
        }
        old.checked_add(old.div_ceil(8)).ok_or_else(|| anyhow!("replacement fee overflow"))
    };
    let max = bump(old_max)?;
    let priority = bump(old_priority)?;
    ensure!(
        max <= ceiling && priority <= max,
        "the replacement would exceed the configured fee ceiling (new maxFeePerGas {max} wei, ceiling {ceiling} wei)"
    );
    Ok((max, priority))
}

impl Daemon {
    async fn require_chain(&self) -> Result<()> {
        eth::require_chain(&self.p, self.chain_id).await
    }

    /// One transaction to the vault: [`Relayer::submit`] (the plain path), or through `tx_sender_module` after the
    /// same `eth_call`, the receipt then read on the relayer's own node; what `tx_sender_module` did not broadcast
    /// goes the plain way when the relayer has a key here too (the fallback).
    async fn send(
        &mut self,
        input: Bytes,
        label: &'static str,
        key: &str,
        job: Option<&str>,
        release_fee: Option<U256>,
    ) -> Result<(TransactionReceipt, crate::logos_send::Via)> {
        use crate::logos_send::{Outcome, Via};
        self.require_chain().await?;
        let Some(route) = self.logos.clone() else {
            return Ok((self.send_plain(input, label, key, job, release_fee).await?, Via::Plain));
        };
        let fallback = route.fallback;
        let tx = TransactionRequest::default().with_from(self.r.me).with_to(self.r.vault).with_input(input.clone());
        if let Err(e) = self.p.call(tx.clone()).await {
            match eth::refusal_of(&e, "eth_call before sending") {
                Some(r) => bail!(r),
                None if e.as_error_resp().and_then(|p| p.as_revert_data()).is_some() => {
                    bail!("the vault would revert: {e}")
                }
                None => bail!("the endpoint failed (eth_call before sending): {e}"),
            }
        }
        let at = self.at.map_or(alloy::eips::BlockId::latest(), alloy::eips::BlockId::number);
        let tx = self.with_gas(tx, at, label).await?;
        // The fee fields the check prices are the ones the request names, and tx_sender_module signs at them (as the
        // caller's own, `Route::request_with_fees`). It chose them itself before, so neither --max-fee-per-gas nor the
        // profitability check bound what it signed (an independent review's M2; C-3's residual on this route).
        let (max_fee, priority) = self.fees().await?;
        self.check_release_profit(tx.gas, max_fee, release_fee)?;
        let gas = tx.gas;
        // Journaled as on the plain path (R.06): the record before the request, with the nonce the account takes next;
        // the request's id as soon as `send` answers it; the hash once `send_status` broadcast it. A daemon killed in
        // between finds its request again and drives it to its end (`tx_sender_module` broadcasts only when polled):
        // never a second request while the first is open; one the module cannot account for is settled on the chain at
        // its nonce, and sent again only with that nonce pinned ([`Daemon::resolve_inflight`]).
        let nonce = match Inflight::load(&self.state)? {
            Some(f) if f.key == key => f.nonce,
            Some(f) => {
                bail!("{} is still in flight (nonce {}): nothing else is sent before it resolves", f.key, f.nonce)
            }
            None => {
                eth::retry_rpc(|| self.p.get_transaction_count(self.r.me).pending()).await?.max(self.fence.next_nonce)
            }
        };
        let mut f = Inflight {
            key: key.to_string(),
            label: label.to_string(),
            job: job.map(str::to_string),
            input: input.clone(),
            gas,
            nonce,
            hash: None,
            at: unix_now(),
            from_block: self.at.unwrap_or(self.fence.block),
            via: Some(VIA_LOGOS.into()),
            request: None,
            // The fields the request names: a pinned resend must name more than them (below).
            max_fee_per_gas: Some(max_fee),
            max_priority_fee_per_gas: Some(priority),
            fee_wei: release_fee,
        };
        f.save(&self.state)?;
        let t0 = std::time::Instant::now();
        let (r2, vault, sent) = (route.clone(), self.r.vault, input.clone());
        let fees = Some((max_fee, priority));
        let opened = tokio::task::spawn_blocking(move || r2.open_with_fees(vault, &sent, label, None, gas, fees))
            .await
            .map_err(|e| anyhow!("the request to Logos Core did not finish (kept in flight): {e}"))?;
        let id = match opened {
            Ok(id) => id,
            // No answer: a request may exist; the next round looks for it (`live_sends`).
            Err(Outcome::NotSent(reason)) if reason.contains("did not answer") => {
                bail!("{reason} (kept in flight: the next round looks for the request)")
            }
            Err(Outcome::NotSent(reason)) => {
                return self.logos_not_sent(reason, fallback, input, label, key, job, release_fee).await
            }
            Err(o) => bail!("{o:?} (kept in flight, resolved next round)"),
        };
        f.request = Some(id.clone());
        f.save(&self.state)?;
        let outcome = tokio::task::spawn_blocking(move || route.drive(&id, t0))
            .await
            .map_err(|e| anyhow!("the send through Logos Core did not finish (kept in flight): {e}"))?;
        match outcome {
            Outcome::Broadcast { hash, request_id, polls, millis } => {
                f.hash = Some(hash);
                f.save(&self.state)?;
                let rc = self.wait_receipt(hash).await?;
                let nonce = self.nonce_of(hash).await.unwrap_or(f.nonce);
                self.mined(&rc, nonce)?;
                ensure!(rc.status(), "the transaction {} reverted", rc.transaction_hash);
                Ok((rc, Via::Logos { request_id, polls, millis }))
            }
            Outcome::NotSent(reason) => {
                self.logos_not_sent(reason, fallback, input, label, key, job, release_fee).await
            }
            Outcome::Unknown { reason, nonce, .. } => {
                if let Some(n) = nonce.filter(|n| *n != f.nonce) {
                    // The module's own number for the request: the one the chain is checked at.
                    f.nonce = n;
                    f.save(&self.state)?;
                }
                bail!("{reason} (kept in flight, resolved next round)")
            }
        }
    }

    /// Nothing was signed or broadcast for the call `key` through `tx_sender_module`: the plain path when this
    /// relayer holds a key too (the fallback: the same record and nonce, rewritten for the plain path), otherwise the
    /// record goes and the job is planned again in a later round.
    async fn logos_not_sent(
        &mut self,
        reason: String,
        fallback: bool,
        input: Bytes,
        label: &str,
        key: &str,
        job: Option<&str>,
        release_fee: Option<U256>,
    ) -> Result<(TransactionReceipt, crate::logos_send::Via)> {
        if fallback {
            let rc = self.send_plain(input, label, key, job, release_fee).await?;
            return Ok((rc, crate::logos_send::Via::Fallback { reason }));
        }
        Inflight::clear(&self.state)?;
        bail!("not sent: {reason}")
    }

    /// The nonce of the relayer's transaction `hash`, as the node has it.
    async fn nonce_of(&self, hash: B256) -> Option<u64> {
        use alloy::consensus::Transaction as _;
        self.p.get_transaction_by_hash(hash).await.ok().flatten().map(|tx| tx.nonce())
    }

    /// A mined transaction of the relayer's moves the fence (and keeps it on disk).
    fn mined(&mut self, rc: &TransactionReceipt, nonce: u64) -> Result<()> {
        let block = rc.block_number.unwrap_or(self.fence.block);
        self.fence = Fence { block: self.fence.block.max(block), next_nonce: self.fence.next_nonce.max(nonce + 1) };
        write_atomic(&self.state.join("fence.json"), &serde_json::to_vec(&self.fence)?)
    }

    /// The vault as of the node's head, if the head is at or above the fence; `None` (the round waits) if the node
    /// is behind the relayer's own last transaction.
    async fn pinned_view(&mut self) -> Result<Option<relayer::VaultView>> {
        let head = eth::retry_rpc(|| self.p.get_block_number()).await?;
        if head < self.fence.block {
            log(&self.sink, "node-behind", json!({ "head": head, "fence": self.fence.block }));
            return Ok(None);
        }
        self.at = Some(head);
        Ok(Some(self.r.view_at(&self.p, Some(head)).await?))
    }

    /// The plain path, journaled: the vault's own checks (`eth_call`: a refusal is reported with the vault's
    /// error and nothing is signed), the in-flight record with the nonce, the send, the hash recorded, the
    /// receipt. The record is removed by the caller once the effect is booked ([`Inflight::clear`]).
    async fn send_plain(
        &mut self,
        input: Bytes,
        label: &str,
        key: &str,
        job: Option<&str>,
        release_fee: Option<U256>,
    ) -> Result<TransactionReceipt> {
        let tx = TransactionRequest::default().with_from(self.r.me).with_to(self.r.vault).with_input(input.clone());
        let at = self.at.map_or(alloy::eips::BlockId::latest(), alloy::eips::BlockId::number);
        if let Err(e) = self.p.call(tx.clone()).block(at).await {
            match eth::refusal_of(&e, "eth_call before sending") {
                Some(r) => bail!(r),
                // Revert data the vault's errors do not name: a refusal all the same.
                None if e.as_error_resp().and_then(|p| p.as_revert_data()).is_some() => {
                    bail!("the vault would revert: {e}")
                }
                // No revert: the endpoint's failure (a rate limit, a 5xx, a node behind), retried.
                None => bail!("the endpoint failed (eth_call before sending): {e}"),
            }
        }
        let tx = self.with_gas(tx, at, label).await?;
        // The fee fields the transaction is signed with are the ones priced here: the check bounds what it can cost
        // (gas limit x maxFeePerGas), not one eth_gasPrice sample the filler may later exceed (a second reviewer's M-2).
        let (max_fee, priority) = self.fees().await?;
        self.check_release_profit(tx.gas, max_fee, release_fee)?;
        let tx = tx.with_max_fee_per_gas(max_fee).with_max_priority_fee_per_gas(priority);
        let gas = tx.gas;
        let nonce = match Inflight::load(&self.state)? {
            // The same call, lost by the node, sent again: with its nonce, at most one of them can be mined.
            Some(f) if f.key == key => f.nonce,
            Some(f) => {
                bail!("{} is still in flight (nonce {}): nothing else is sent before it resolves", f.key, f.nonce)
            }
            None => {
                eth::retry_rpc(|| self.p.get_transaction_count(self.r.me).pending()).await?.max(self.fence.next_nonce)
            }
        };
        let mut f = Inflight {
            key: key.to_string(),
            label: label.to_string(),
            job: job.map(str::to_string),
            input: input.clone(),
            gas,
            nonce,
            hash: None,
            at: unix_now(),
            from_block: self.at.unwrap_or(self.fence.block),
            via: None,
            request: None,
            max_fee_per_gas: Some(max_fee),
            max_priority_fee_per_gas: Some(priority),
            fee_wei: release_fee,
        };
        f.save(&self.state)?;
        self.require_chain().await?;
        // The pinned id goes into the signature itself: alloy's chain-id filler would otherwise ask the endpoint once
        // more after this check and keep that answer for the provider's life (a second reviewer's M-1).
        let pending = self.p.send_transaction(tx.with_nonce(nonce).with_chain_id(self.chain_id)).await.map_err(|e| {
            match eth::refusal_of(&e, "eth_sendTransaction") {
                Some(r) => anyhow!(r),
                None => anyhow!("sending (kept in flight, resolved next round): {e}"),
            }
        })?;
        f.hash = Some(*pending.tx_hash());
        f.save(&self.state)?;
        let rc = self.wait_receipt(f.hash.expect("set")).await?;
        self.mined(&rc, nonce)?;
        ensure!(rc.status(), "the transaction {} reverted", rc.transaction_hash);
        Ok(rc)
    }

    /// `tx` with a gas limit of the node's estimate plus 30 % and 20,000: an estimate is the least that passed at
    /// the block it was made at, and a transaction mined later must not run out of gas for a few writes. The whole
    /// padded limit must fit `--max-gas`: clamping it would turn an expensive call into an out-of-gas transaction.
    async fn with_gas(&self, tx: TransactionRequest, at: alloy::eips::BlockId, label: &str) -> Result<TransactionRequest> {
        let est = self.p.estimate_gas(tx.clone()).block(at).await.map_err(|e| anyhow!("eth_estimateGas: {e}"))?;
        let limit = est
            .checked_mul(13)
            .and_then(|n| n.checked_div(10))
            .and_then(|n| n.checked_add(20_000))
            .ok_or_else(|| anyhow!("eth_estimateGas: estimate {est} overflows the gas-limit calculation"))?;
        // Only a release calls out to code the relayer did not choose (its recipient): the ceiling is for it. Bounding
        // the vault's own checkpoint calls at a release's size refused every Sepolia candidate and finalisation (729,349
        // and 844,349 gas there; a second review of these fixes).
        ensure!(
            label != "release" || limit <= self.max_gas,
            "refused: gas ceiling exceeded: estimate {est} needs padded limit {limit}, above --max-gas {}",
            self.max_gas
        );
        Ok(tx.with_gas_limit(limit))
    }

    /// What a release's relay fee is worth in wei: an ETH fee as it is; a token's at its `--token-wei-per-unit` rate,
    /// rounded up. A paid token release without a rate is refused (a second reviewer's M-1: its fee in base units was
    /// compared with wei, refusing a 25-USDC fee and paying gas for a worthless token's large one). Zero is zero.
    fn fee_in_wei(&self, fee: U256, token: Address) -> Result<U256> {
        if token == eth::ETH || fee.is_zero() {
            return Ok(fee);
        }
        let Some(&(wei, units)) = self.token_rates.get(&token) else {
            bail!(
                "refused: the release pays its relay fee in token {token:#x} ({fee} base units) and this relayer has no \
                 --token-wei-per-unit {token:#x}=WEI[/UNITS] to value it"
            );
        };
        // Rounded up to a whole wei: a paid fee is never worth zero, so --accept-unpaid's exception for a release that
        // pays nothing cannot take in one that pays a little (a second review of these fixes).
        fee.checked_mul(U256::from(wei))
            .map(|v| v.div_ceil(U256::from(units)))
            .ok_or_else(|| anyhow!("refused: the relay fee's value in wei overflows ({fee} x {wei} / {units})"))
    }

    /// The EIP-1559 fees a send is signed with: the endpoint's estimate (twice the base fee plus the priority fee), not
    /// above `--max-fee-per-gas` (a price above it waits: the error is a temporary one).
    async fn fees(&self) -> Result<(u128, u128)> {
        let est = self.p.estimate_eip1559_fees().await.map_err(|e| anyhow!("estimating the fees (eth_feeHistory): {e}"))?;
        let priority = est.max_priority_fee_per_gas;
        // The estimate is twice the base fee plus the priority fee. Above the ceiling it is lowered to it, which a block
        // still takes while the base fee and the priority fee fit; only then does the send wait (refusing every estimate
        // above the ceiling held sends that a capped fee would have got in: a second review of these fixes).
        let now = est.max_fee_per_gas.saturating_sub(priority) / 2 + priority;
        ensure!(
            now <= self.max_fee_per_gas,
            "the base fee and the priority fee, {now} wei, are above --max-fee-per-gas {} wei: waiting for the price \
             to fall",
            self.max_fee_per_gas
        );
        let max_fee = est.max_fee_per_gas.min(self.max_fee_per_gas);
        Ok((max_fee, priority.min(max_fee)))
    }

    /// The fee a release is priced with: its value in wei ([`Daemon::fee_in_wei`]) when `--profit-margin-bps` is on;
    /// `None` (no pricing, no valuation) when it is off.
    fn release_fee(&self, fee: U256, token: Address) -> Result<Option<U256>> {
        self.profit_margin_bps.map(|_| self.fee_in_wei(fee, token)).transpose()
    }

    /// A paid release must cover the most its transaction can cost, its gas limit at the maxFeePerGas it is signed with,
    /// with the configured margin. `--accept-unpaid` is the explicit opt-in for zero-fee releases. Not paying is a matter
    /// of the price, so the job waits ([`relayer::TEMPORARY`]) until `--max-job-age` rather than being refused at once.
    fn check_release_profit(&self, gas: Option<u64>, max_fee: u128, release_fee: Option<U256>) -> Result<()> {
        let (Some(bps), Some(gas), Some(fee)) = (self.profit_margin_bps, gas, release_fee) else { return Ok(()) };
        if fee.is_zero() && self.r.accept_unpaid {
            return Ok(());
        }
        let cost = U256::from(gas) * U256::from(max_fee);
        let multiplier = 10_000u64.checked_add(bps).ok_or_else(|| anyhow!("--profit-margin-bps is too large"))?;
        let required = (cost * U256::from(multiplier)).div_ceil(U256::from(10_000u64));
        ensure!(
            fee >= required,
            "not profitable at the current gas price: worst-case cost {cost} wei ({gas} gas at maxFeePerGas {max_fee} wei) with \
             --profit-margin-bps {bps} needs a relay fee of at least {required} wei; the release pays {fee} wei"
        );
        Ok(())
    }

    /// How deep `rc`'s block is on the node's chain, its own block counted: 0 when the node's block at that height is
    /// not `rc`'s (a reorganisation moved or removed it) or is above its head. With `--confirmations 1` the receipt is
    /// taken as it comes, and nothing more is read.
    async fn depth(&self, rc: &TransactionReceipt) -> Result<u64> {
        if self.confirmations <= 1 {
            return Ok(1);
        }
        let (Some(number), Some(hash)) = (rc.block_number, rc.block_hash) else { return Ok(0) };
        let head = eth::retry_rpc(|| self.p.get_block_number()).await?;
        let canonical = eth::retry_rpc(|| self.p.get_block_by_number(number.into())).await?.map(|b| b.header.hash);
        Ok(if canonical == Some(hash) && head >= number { head - number + 1 } else { 0 })
    }

    /// The receipt of `hash` once it may be booked: `--confirmations` deep ([`Daemon::depth`]), the receipt and its
    /// block read again at every poll, so one a reorganisation removed or moved meanwhile is not taken (an independent
    /// review's M1: the first receipt was booked, and a release it no longer held stayed unpaid, its job in done/).
    /// Polled for `--receipt-timeout` seconds; transport errors meanwhile are waited out. The timeout bounds the whole
    /// wait, a request in progress included: the clock was read only after each request came back, so an endpoint that
    /// accepted one and never answered held the round, and every duty behind it, for good (an independent review's
    /// M4). Past it the record stays in flight and the next rounds resolve it.
    async fn wait_receipt(&self, hash: B256) -> Result<TransactionReceipt> {
        let mut seen = None;
        let polls = async {
            loop {
                if let Ok(Some(rc)) = self.p.get_transaction_receipt(hash).await {
                    match self.depth(&rc).await {
                        Ok(depth) if depth >= self.confirmations => return rc,
                        Ok(depth) => seen = Some((rc.block_number, depth)),
                        Err(_) => {}
                    }
                    // Mined: the blocks above it come every few seconds.
                    tokio::time::sleep(Duration::from_secs(2)).await;
                    continue;
                }
                tokio::time::sleep(Duration::from_millis(500)).await;
            }
        };
        let waited = tokio::time::timeout(Duration::from_secs(self.receipt_timeout), polls).await;
        waited.map_err(|_| match seen {
            Some((block, depth)) => anyhow!(
                "{hash:#x} mined (block {}) but {depth} of --confirmations {} deep after {} s: kept in flight, booked \
                 once deep enough",
                block.map_or_else(|| "?".to_string(), |b| b.to_string()),
                self.confirmations,
                self.receipt_timeout
            ),
            None => {
                anyhow!("{hash:#x} not mined within {} s: kept in flight, resolved next round", self.receipt_timeout)
            }
        })
    }

    /// The relayer's transaction with `f`'s nonce in the blocks since `f` was written (at most 2,000), and its
    /// receipt, if it carries `f`'s calldata to the vault.
    async fn find_mined(&self, f: &Inflight) -> Result<Option<TransactionReceipt>> {
        use alloy::consensus::Transaction as _;
        use alloy::network::TransactionResponse as _;
        let head = eth::retry_rpc(|| self.p.get_block_number()).await?;
        let start = f.from_block.max(head.saturating_sub(2_000));
        for n in start..=head {
            let Some(block) = eth::retry_rpc(|| self.p.get_block_by_number(n.into()).full()).await? else { continue };
            for tx in block.transactions.txns() {
                if tx.from() == self.r.me && tx.nonce() == f.nonce {
                    if tx.to() != Some(self.r.vault) || tx.input() != &f.input {
                        return Ok(None);
                    }
                    return Ok(eth::retry_rpc(|| self.p.get_transaction_receipt(tx.tx_hash())).await?);
                }
            }
        }
        Ok(None)
    }

    /// Whether the effect of `f` is on the vault, as of block `at` (the latest if `None`): for a nonce spent without a
    /// receipt for the recorded hash.
    async fn effect_done(&self, f: &Inflight, at: Option<u64>) -> Result<bool> {
        let word = |k: &str| -> Result<B256> {
            k.split_once(':').map(|(_, w)| w).ok_or_else(|| anyhow!("key {k}"))?.parse().map_err(|e| anyhow!("{e}"))
        };
        let (p, vault) = (&self.p, self.r.vault);
        Ok(match f.label.as_str() {
            "submitCandidate" => {
                let new_state = word(&f.key)?;
                !eth::view(p, vault, IRelayVault::candidatesCall { newState: new_state }, at)
                    .await?
                    .submittedAt
                    .is_zero()
                    || eth::view(p, vault, IRelayVault::finalStateCall {}, at).await? == new_state
            }
            // Finalised, not merely gone: a watcher's cancellation also empties the candidate's slot.
            // In ranges of LOG_CHUNK blocks, as the candidates' scan: one query from the record's block to the head
            // after a long outage could exceed an endpoint's range limit or --rpc-timeout at every attempt, and the
            // recovery, with every duty behind it, failed at every round (an independent review of the relayer's fixes).
            "finalizeAttested" | "finalize" => {
                use alloy::sol_types::SolEvent as _;
                let new_state = word(&f.key)?;
                let end = match at {
                    Some(at) => at,
                    None => eth::retry_rpc(|| p.get_block_number()).await?,
                };
                let mut start = f.from_block;
                let mut found = false;
                while start <= end && !found {
                    let stop = start.saturating_add(relayer::LOG_CHUNK - 1).min(end);
                    let filter = alloy::rpc::types::Filter::new()
                        .address(vault)
                        .event_signature(IVault::CheckpointFinalized::SIGNATURE_HASH)
                        .topic2(new_state)
                        .from_block(start)
                        .to_block(stop);
                    found = !eth::retry_rpc(|| p.get_logs(&filter)).await?.is_empty();
                    if stop == end {
                        break;
                    }
                    start = stop + 1;
                }
                found
            }
            "release" => eth::view(p, vault, IVault::nullifierUsedCall { nullifier: word(&f.key)? }, at).await?,
            "claimOwed" => {
                let token: Address = f.key.split_once(':').map(|(_, t)| t).unwrap_or_default().parse()?;
                eth::view(p, vault, IRelayVault::owedCall { payee: self.r.me, token }, at).await?.is_zero()
            }
            _ => false,
        })
    }

    /// Books what a resolved in-flight transaction did: its job moved to `done/` (or `refused/` if it reverted)
    /// when still in the inbox, and the line the uninterrupted daemon would have written, with `"recovered": true`.
    fn book_recovered(&self, inbox: &Path, f: &Inflight, rc: Option<&TransactionReceipt>, done: bool) -> Result<()> {
        let s = &self.sink;
        let tx = rc.map(|r| json!(r.transaction_hash)).unwrap_or(Value::Null);
        let gas = rc.map(|r| json!(r.gas_used)).unwrap_or(Value::Null);
        match &f.job {
            Some(name) => {
                let dir = if done { "done" } else { "refused" };
                let file = inbox.join(name);
                if file.exists() {
                    std::fs::create_dir_all(self.state.join(dir))?;
                    std::fs::rename(&file, self.state.join(dir).join(name))?;
                }
                if done {
                    log(
                        s,
                        "job-done",
                        json!({ "job": name, "recovered": true, "result": { "kind": f.label, "key": f.key, "tx": tx, "gasUsed": gas } }),
                    );
                } else {
                    log(
                        s,
                        "job-refused",
                        json!({ "job": name, "recovered": true, "reason": format!("{} reverted", f.key), "tx": tx }),
                    );
                }
            }
            None => {
                let event = match (f.label.as_str(), done) {
                    ("finalizeAttested", true) => "finalized",
                    ("claimOwed", true) => "fees-collected",
                    (_, true) => "sent",
                    (_, false) => "reverted",
                };
                log(s, event, json!({ "key": f.key, "recovered": true, "tx": tx, "gasUsed": gas }));
            }
        }
        Ok(())
    }

    /// Replace an aged plain-path pending transaction. The nonce, vault and calldata stay exactly the
    /// recorded ones; only the EIP-1559 fees change. This is the node-accepted form of C-7's resend, not
    /// a second nonce for the same duty.
    async fn replace_pending(&mut self, inbox: &Path, mut f: Inflight) -> Result<bool> {
        self.require_chain().await?;
        let previous = f.hash.context("a pending replacement needs the previous hash")?;
        let old = eth::retry_rpc(|| self.p.get_transaction_by_hash(previous))
            .await?
            .context("the pending transaction disappeared")?;
        use alloy::{consensus::Transaction as _, network::TransactionResponse as _};
        ensure!(
            old.from() == self.r.me
                && old.nonce() == f.nonce
                && old.to() == Some(self.r.vault)
                && old.input() == &f.input,
            "the recorded pending transaction does not match its journal; refusing to replace it"
        );
        let (old_max, old_priority) =
            (alloy::consensus::Transaction::max_fee_per_gas(&old), old.max_priority_fee_per_gas().unwrap_or(0));
        let (max_fee, priority) = replacement_fees(old_max, old_priority, self.max_fee_per_gas)?;
        // A transaction already broadcast is seen through to the hard ceiling (--max-fee-per-gas), whether its fee
        // still pays for it or not: refusing the bump left the same refusal at every round, with every later duty
        // behind the stuck nonce (an independent review's M-2). The loss is bounded by the ceiling, and it is said.
        let pays = self.check_release_profit(Some(old.gas_limit()), max_fee, f.fee_wei).err().map(|e| format!("{e:#}"));
        let tx = TransactionRequest::default()
            .with_from(self.r.me)
            .with_to(self.r.vault)
            .with_input(f.input.clone())
            .with_nonce(f.nonce)
            .with_gas_limit(old.gas_limit())
            .with_max_fee_per_gas(max_fee)
            .with_max_priority_fee_per_gas(priority)
            .with_chain_id(self.chain_id);
        self.require_chain().await?;
        let sent =
            self.p.send_transaction(tx).await.map_err(|e| anyhow!("replacing {} (kept in flight): {e}", f.key))?;
        f.hash = Some(*sent.tx_hash());
        f.max_fee_per_gas = Some(max_fee);
        f.max_priority_fee_per_gas = Some(priority);
        f.at = unix_now();
        f.save(&self.state)?;
        log(
            &self.sink,
            "inflight-replaced",
            json!({ "key": f.key, "nonce": f.nonce, "oldHash": previous, "hash": f.hash,
                    "oldMaxFeePerGas": old_max, "maxFeePerGas": max_fee,
                    "oldMaxPriorityFeePerGas": old_priority, "maxPriorityFeePerGas": priority,
                    "bumpPercent": 12.5, "sameNonce": true, "atALoss": pays }),
        );
        let rc = self.wait_receipt(f.hash.expect("set")).await?;
        self.mined(&rc, f.nonce)?;
        self.book_recovered(inbox, &f, Some(&rc), rc.status())?;
        Inflight::clear(&self.state)?;
        Ok(true)
    }

    /// Resolves the in-flight record a killed or cut-off daemon left (module documentation). `Ok(false)`: it
    /// is still pending, and nothing is sent this round.
    async fn resolve_inflight(&mut self, inbox: &Path) -> Result<bool> {
        let Some(mut f) = Inflight::load(&self.state)? else { return Ok(true) };
        self.require_chain().await?;
        let s = self.sink.clone();
        if let (Some(hash), None) = (f.hash, f.max_fee_per_gas) {
            if let Some(tx) = eth::retry_rpc(|| self.p.get_transaction_by_hash(hash)).await? {
                use alloy::consensus::Transaction as _;
                f.max_fee_per_gas = Some(tx.max_fee_per_gas());
                f.max_priority_fee_per_gas = tx.max_priority_fee_per_gas();
                f.save(&self.state)?;
            }
        }
        // Through tx_sender_module without a hash yet: its request (by the recorded id, or the one it holds open for this
        // very call) driven to its end; it broadcasts only when polled, so an open request is never made twice. What the
        // module cannot account for (the second review's M2: a request it no longer holds after a restart, `stuck`, a
        // leg failed after it began to leave) is not "nothing sent": it is settled on the chain below, at its nonce.
        let logos = f.via.as_deref() == Some(VIA_LOGOS);
        if let (true, None, Some(route)) = (logos, f.hash, self.logos.clone()) {
            use crate::logos_send::Outcome;
            if f.request.is_none() {
                let (r2, label, input) = (route.clone(), f.label.clone(), f.input.clone());
                let open = tokio::task::spawn_blocking(move || r2.live(&label, &input))
                    .await
                    .map_err(|e| anyhow!("live_sends did not finish: {e}"))?
                    .map_err(|e| anyhow!("{e} (in flight: {} kept)", f.key))?;
                if let Some(id) = open.last() {
                    f.request = Some(id.clone());
                    f.save(&self.state)?;
                    log(&s, "inflight-request-found", json!({ "key": f.key, "requestId": id, "open": open.len() }));
                }
            }
            if let Some(id) = f.request.clone() {
                let r3 = route.clone();
                let outcome = tokio::task::spawn_blocking(move || r3.drive(&id, std::time::Instant::now()))
                    .await
                    .map_err(|e| anyhow!("send_status did not finish: {e}"))?;
                match outcome {
                    Outcome::Broadcast { hash, request_id, polls, .. } => {
                        f.hash = Some(hash);
                        f.save(&self.state)?;
                        log(
                            &s,
                            "inflight-request-driven",
                            json!({ "key": f.key, "requestId": request_id, "hash": hash, "statusPolls": polls }),
                        );
                    }
                    Outcome::NotSent(reason) => {
                        // Rejected, cancelled, failed before it left, or withdrawn unapproved, on the module's word for
                        // a request it holds: nothing left.
                        log(
                            &s,
                            "inflight-request-ended",
                            json!({ "key": f.key, "requestId": f.request, "reason": reason }),
                        );
                        Inflight::clear(&self.state)?;
                        return Ok(true);
                    }
                    Outcome::Unknown { reason, forgotten: false, nonce } => {
                        f.nonce = nonce.unwrap_or(f.nonce);
                        f.save(&self.state)?;
                        log(
                            &s,
                            "inflight-request-unknown",
                            json!({ "key": f.key, "requestId": f.request, "nonce": f.nonce, "reason": reason }),
                        );
                    }
                    Outcome::Unknown { reason, forgotten: true, .. } => {
                        // The module's durable history: its row for the request is written before the call leaves.
                        let (r4, id) = (route.clone(), f.request.clone().unwrap_or_default());
                        let row = tokio::task::spawn_blocking(move || r4.history_row(&id))
                            .await
                            .map_err(|e| anyhow!("history did not finish: {e}"))?;
                        match row {
                            Ok(None) => {
                                log(
                                    &s,
                                    "inflight-request-forgotten",
                                    json!({ "key": f.key, "requestId": f.request, "reason": reason, "history": "no row: never broadcast" }),
                                );
                                Inflight::clear(&self.state)?;
                                return Ok(true);
                            }
                            Ok(Some((n, hash))) => {
                                (f.nonce, f.hash) = (n, hash);
                                f.save(&self.state)?;
                                log(
                                    &s,
                                    "inflight-request-forgotten",
                                    json!({ "key": f.key, "requestId": f.request, "reason": reason, "history": { "nonce": n, "hash": hash } }),
                                );
                            }
                            Err(e) => {
                                log(
                                    &s,
                                    "inflight-request-forgotten",
                                    json!({ "key": f.key, "requestId": f.request, "nonce": f.nonce, "reason": reason, "history": format!("not read: {e}") }),
                                );
                            }
                        }
                    }
                }
            }
        }
        if let Some(hash) = f.hash {
            if let Some(rc) = eth::retry_rpc(|| self.p.get_transaction_receipt(hash)).await? {
                // Booked only once deep enough (an independent review's M1); until then nothing else is sent.
                let depth = self.depth(&rc).await?;
                if depth < self.confirmations {
                    log(
                        &s,
                        "inflight-confirming",
                        json!({ "key": f.key, "nonce": f.nonce, "hash": hash, "block": rc.block_number, "depth": depth,
                                "confirmations": self.confirmations }),
                    );
                    return Ok(false);
                }
                self.mined(&rc, f.nonce)?;
                self.book_recovered(inbox, &f, Some(&rc), rc.status())?;
                Inflight::clear(&self.state)?;
                return Ok(true);
            }
        }
        let latest = eth::retry_rpc(|| self.p.get_transaction_count(self.r.me).latest()).await?;
        if latest > f.nonce {
            // Spent, but settled only once spent --confirmations deep: a reorganisation that removes the transaction
            // that spent it unspends it (an independent review's M1). The vault is then read at that depth too.
            let at = if self.confirmations > 1 {
                let head = eth::retry_rpc(|| self.p.get_block_number()).await?;
                let at = head.saturating_sub(self.confirmations - 1);
                let deep = eth::retry_rpc(|| self.p.get_transaction_count(self.r.me).number(at)).await?;
                if deep <= f.nonce {
                    log(
                        &s,
                        "inflight-confirming",
                        json!({ "key": f.key, "nonce": f.nonce, "hash": f.hash, "spentAbove": at,
                                "confirmations": self.confirmations }),
                    );
                    return Ok(false);
                }
                Some(at)
            } else {
                None
            };
            // The nonce is spent and no receipt names the recorded hash (the daemon was killed before it had the
            // hash, or sent the call again): the transaction mined under the nonce, found in the blocks since the
            // record, is this call when its calldata is; otherwise this call was never mined.
            match self.find_mined(&f).await? {
                Some(rc) => {
                    let depth = self.depth(&rc).await?;
                    if depth < self.confirmations {
                        log(
                            &s,
                            "inflight-confirming",
                            json!({ "key": f.key, "nonce": f.nonce, "hash": rc.transaction_hash, "depth": depth,
                                    "confirmations": self.confirmations }),
                        );
                        return Ok(false);
                    }
                    self.mined(&rc, f.nonce)?;
                    log(&s, "inflight-found", json!({ "key": f.key, "nonce": f.nonce, "tx": rc.transaction_hash }));
                    self.book_recovered(inbox, &f, Some(&rc), rc.status())?;
                }
                None => {
                    let done = self.effect_done(&f, at).await?;
                    log(&s, "inflight-nonce-spent", json!({ "key": f.key, "nonce": f.nonce, "effectOnVault": done }));
                    if done {
                        self.book_recovered(inbox, &f, None, true)?;
                    }
                }
            }
            self.fence.next_nonce = self.fence.next_nonce.max(f.nonce + 1);
            Inflight::clear(&self.state)?;
            return Ok(true);
        }
        let known = match f.hash {
            Some(h) => eth::retry_rpc(|| self.p.get_transaction_by_hash(h)).await?.is_some(),
            None => false,
        };
        let pending = eth::retry_rpc(|| self.p.get_transaction_count(self.r.me).pending()).await?;
        if known || pending > f.nonce {
            let age = unix_now().saturating_sub(f.at);
            if known && !logos && age >= self.replace_after {
                return self.replace_pending(inbox, f).await;
            }
            log(&s, "inflight-pending", json!({ "key": f.key, "nonce": f.nonce, "hash": f.hash, "ageSecs": age }));
            return Ok(false);
        }
        // Lost: neither mined nor known to the node, its nonce unspent. The same call again, with the same nonce.
        log(&s, "inflight-lost", json!({ "key": f.key, "nonce": f.nonce, "hash": f.hash }));
        let tx = TransactionRequest::default().with_from(self.r.me).with_to(self.r.vault).with_input(f.input.clone());
        if let Err(e) = self.p.call(tx.clone()).await {
            // Spent meanwhile (the call refused because it is done)? The next round books it at its nonce.
            if eth::retry_rpc(|| self.p.get_transaction_count(self.r.me).latest()).await? > f.nonce {
                return Ok(false);
            }
            // The call no longer passes (another relayer did it, a freeze, ...): dropped; its job is planned again.
            let reason =
                eth::refusal_of(&e, "eth_call before sending again").map_or_else(|| e.to_string(), |r| r.to_string());
            log(&s, "inflight-dropped", json!({ "key": f.key, "reason": reason }));
            Inflight::clear(&self.state)?;
            return Ok(true);
        }
        let gas = match f.gas {
            // The limit this transaction was first sent with, accepted then: it may be out there with it, and at most
            // one transaction of this nonce can be mined. A --max-gas lowered since then applies to new sends only;
            // refusing here kept the record, and with it every later duty, stuck (a second reviewer's L-1).
            Some(gas) => {
                if f.label == "release" && gas > self.max_gas {
                    log(&s, "inflight-gas-above-ceiling", json!({ "key": f.key, "nonce": f.nonce, "gas": gas, "maxGas": self.max_gas }));
                }
                gas
            }
            // A record from before the ceiling: priced now. A release whose estimate is above it is dropped like a call
            // that no longer passes (its nonce is unspent: nothing of it was mined), and its job's planning refuses it;
            // an error here instead would stop every later duty at every round.
            None => match self.with_gas(tx.clone(), alloy::eips::BlockId::latest(), &f.label).await {
                Ok(t) => t.gas.expect("with_gas sets it"),
                Err(e) if format!("{e:#}").contains("gas ceiling exceeded") => {
                    log(&s, "inflight-dropped", json!({ "key": f.key, "reason": format!("{e:#}") }));
                    Inflight::clear(&self.state)?;
                    return Ok(true);
                }
                Err(e) => return Err(e),
            },
        };
        f.gas = Some(gas);
        f.save(&self.state)?;
        // Priced again, as a first send is (a second reviewer's M-2), on either route (the module's own resend was
        // not: a second worker's review): above --max-fee-per-gas it stays in flight for a later round; a release that
        // no longer pays for itself is dropped, its job planned again (and waiting).
        let (max_fee, priority) = self.fees().await.map_err(|e| anyhow!("{e:#} (kept in flight)"))?;
        if let Err(e) = self.check_release_profit(Some(gas), max_fee, f.fee_wei) {
            log(&s, "inflight-dropped", json!({ "key": f.key, "reason": format!("{e:#}") }));
            Inflight::clear(&self.state)?;
            return Ok(true);
        }
        if let Some(route) = self.logos.clone().filter(|r| logos && !r.fallback) {
            // tx_sender_module refuses a pinned send whose named fields are not more than 10% above those of its own
            // request still pending at that nonce: priced only again, a release lost while fees were flat was refused
            // at every round, with every later duty behind it (a fresh review of these fixes). Named at least 12.5%
            // above the last fields it was asked for, within --max-fee-per-gas (as the plain path's replacement).
            let fees = match (f.max_fee_per_gas, f.max_priority_fee_per_gas) {
                (Some(old_max), Some(old_tip)) => {
                    let (b_max, b_tip) = replacement_fees(old_max, old_tip, u128::MAX)?;
                    let m = max_fee.max(b_max).min(self.max_fee_per_gas);
                    let t = priority.max(b_tip).min(m);
                    if m < b_max || t < b_tip {
                        // The ceiling leaves no room for a request the module accepts: sending one it must refuse at
                        // every round helps nothing (a review of this bump). It waits, said, for a higher ceiling.
                        log(
                            &s,
                            "inflight-resend-at-ceiling",
                            json!({ "key": f.key, "nonce": f.nonce, "needsMaxFeePerGas": b_max.to_string(),
                                    "maxFeePerGas": self.max_fee_per_gas.to_string() }),
                        );
                        return Ok(false);
                    }
                    if m > max_fee && self.check_release_profit(Some(gas), m, f.fee_wei).is_err() {
                        // Sent at a loss, as the plain path's replacement is: refusing it held every later duty.
                        log(&s, "inflight-resend-at-a-loss", json!({ "key": f.key, "nonce": f.nonce, "maxFeePerGas": m.to_string() }));
                    }
                    (m, t)
                }
                _ => (max_fee, priority),
            };
            return self.resend_pinned(inbox, f, route, fees).await;
        }
        self.require_chain().await?;
        let sent = self
            .p
            .send_transaction(
                tx.with_gas_limit(gas)
                    .with_nonce(f.nonce)
                    .with_chain_id(self.chain_id)
                    .with_max_fee_per_gas(max_fee)
                    .with_max_priority_fee_per_gas(priority),
            )
            .await
            .map_err(|e| anyhow!("sending {} again (kept in flight): {e}", f.key))?;
        f.hash = Some(*sent.tx_hash());
        f.at = unix_now();
        f.max_fee_per_gas = Some(max_fee);
        f.max_priority_fee_per_gas = Some(priority);
        f.save(&self.state)?;
        log(&s, "inflight-resent", json!({ "key": f.key, "nonce": f.nonce, "hash": f.hash }));
        let rc = self.wait_receipt(f.hash.expect("set")).await?;
        self.mined(&rc, f.nonce)?;
        self.book_recovered(inbox, &f, Some(&rc), rc.status())?;
        Inflight::clear(&self.state)?;
        Ok(true)
    }

    /// A lost call of the route through `tx_sender_module`, with no key here: the same call again through the module,
    /// its nonce pinned to the record's, so that at most one of the two can ever be mined (the module takes a number
    /// nothing holds, or one whose transaction began to leave; it refuses one an unbroadcast request holds, and the
    /// record then waits), at the fee fields `fees` priced now (`Route::request_with_fees`). `Ok(false)`: not settled
    /// this round.
    async fn resend_pinned(
        &mut self,
        inbox: &Path,
        mut f: Inflight,
        route: crate::logos_send::Route,
        fees: (u128, u128),
    ) -> Result<bool> {
        use crate::logos_send::Outcome;
        let s = self.sink.clone();
        let (r2, vault, input, label, nonce, gas) =
            (route.clone(), self.r.vault, f.input.clone(), f.label.clone(), f.nonce, f.gas);
        // Kept before the module is asked: a crash after it accepted the request, before its id was saved, left the old
        // fields, and every later resend asked for no more than the module's pending request (a review of this bump).
        // Over-bumping after a crash before the request is the safe side. A request the module did not take (refused, or
        // ended with nothing sent) puts the earlier fields back: kept raised, every refusal raised them 12.5% more, up to
        // the ceiling, where the resend then waited for good (a review of this bump).
        let asked_before = (f.max_fee_per_gas, f.max_priority_fee_per_gas);
        (f.max_fee_per_gas, f.max_priority_fee_per_gas) = (Some(fees.0), Some(fees.1));
        f.save(&self.state)?;
        let opened =
            tokio::task::spawn_blocking(move || r2.open_with_fees(vault, &input, &label, Some(nonce), gas, Some(fees)))
                .await
                .map_err(|e| anyhow!("the request to Logos Core did not finish (kept in flight): {e}"))?;
        let id = match opened {
            Ok(id) => id,
            Err(o) => {
                (f.max_fee_per_gas, f.max_priority_fee_per_gas) = asked_before;
                f.save(&self.state)?;
                log(
                    &s,
                    "inflight-resend-refused",
                    json!({ "key": f.key, "nonce": f.nonce, "reason": format!("{o:?}") }),
                );
                return Ok(false);
            }
        };
        let earlier = f.request.replace(id.clone());
        f.at = unix_now();
        f.save(&self.state)?;
        log(
            &s,
            "inflight-resent",
            json!({ "key": f.key, "nonce": f.nonce, "requestId": id, "pinned": true, "earlierRequest": earlier }),
        );
        let r3 = route.clone();
        let outcome = tokio::task::spawn_blocking(move || r3.drive(&id, std::time::Instant::now()))
            .await
            .map_err(|e| anyhow!("send_status did not finish: {e}"))?;
        match outcome {
            Outcome::Broadcast { hash, .. } => {
                f.hash = Some(hash);
                f.save(&self.state)?;
                let rc = self.wait_receipt(hash).await?;
                self.mined(&rc, f.nonce)?;
                self.book_recovered(inbox, &f, Some(&rc), rc.status())?;
                Inflight::clear(&self.state)?;
                Ok(true)
            }
            Outcome::NotSent(reason) => {
                // This request ended with nothing sent; the earlier one stays what the record follows, with its fields.
                f.request = earlier;
                (f.max_fee_per_gas, f.max_priority_fee_per_gas) = asked_before;
                f.save(&self.state)?;
                log(
                    &s,
                    "inflight-pending",
                    json!({ "key": f.key, "nonce": f.nonce, "requestId": f.request, "reason": reason }),
                );
                Ok(false)
            }
            Outcome::Unknown { reason, .. } => {
                log(
                    &s,
                    "inflight-pending",
                    json!({ "key": f.key, "nonce": f.nonce, "requestId": f.request, "reason": reason }),
                );
                Ok(false)
            }
        }
    }

    /// What a round does with an inbox job it tried: done, deferred, or refused. A job whose transaction is out and not
    /// yet resolved (mined but not `--confirmations` deep, a receipt not come within `--receipt-timeout`, a lost answer)
    /// stays in the inbox with its record, however old it is: refusing it cleared the record, so a release that then
    /// became deep stayed in `refused/` unbooked, and one a reorganisation removed was never sent again (an independent
    /// review of the relayer's fixes, 30 November 2026). The record's resolution books it, as any recovery does.
    fn settle_job(&self, file: &Path, outcome: Result<serde_json::Value>) -> Result<()> {
        let s = &self.sink;
        let name = file.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        let age = file_age(file);
        let dir = match &outcome {
            Ok(_) => "done",
            Err(e) if Inflight::load(&self.state)?.is_some_and(|f| f.job.as_deref() == Some(name.as_str())) => {
                log(
                    s,
                    "job-deferred",
                    json!({ "job": name, "reason": format!("{e:#}"), "ageSecs": age, "inFlight": true }),
                );
                return Ok(());
            }
            // A root not final yet, a delay, a freeze, a cap, a transport failure: retried next round,
            // until the job is older than --max-job-age.
            Err(e) if relayer::temporary(&format!("{e:#}")) && age < self.max_job_age => {
                log(s, "job-deferred", json!({ "job": name, "reason": format!("{e:#}"), "ageSecs": age }));
                return Ok(());
            }
            Err(_) => "refused",
        };
        std::fs::create_dir_all(self.state.join(dir))?;
        std::fs::rename(file, self.state.join(dir).join(&name))?;
        // The line before the record goes: a daemon killed in between books the job again on restart
        // (`"recovered": true`), so a booked job always has its line.
        match outcome {
            Ok(fields) => log(s, "job-done", json!({ "job": name, "result": fields })),
            Err(e) => log(s, "job-refused", json!({ "job": name, "reason": format!("{e:#}") })),
        }
        if Inflight::load(&self.state)?.is_some_and(|f| f.job.as_deref() == Some(name.as_str())) {
            Inflight::clear(&self.state)?;
        }
        Ok(())
    }

    async fn round(&mut self, inbox: &Path) -> Result<()> {
        let s = self.sink.clone();
        // A transaction a killed or cut-off daemon left in flight comes first; while it is pending nothing is sent.
        if !self.resolve_inflight(inbox).await? {
            return Ok(());
        }
        let Some(v) = self.pinned_view().await? else { return Ok(()) };
        // 0. Root imports, once per period: before the inbox, whose gas drops check the imported roots.
        let period = v.now.checked_div(self.import_every);
        if self.import_roots && (period.is_none() || period != self.import_done) {
            match self.import_root().await {
                Ok(true) => {
                    if let Some(p) = period {
                        // Kept in the state directory: a restart does not import twice in one period.
                        std::fs::write(
                            self.state.join("root-import.json"),
                            serde_json::to_vec(&json!({ "every": self.import_every, "period": p }))?,
                        )?;
                    }
                    self.import_done = period;
                }
                Ok(false) => {}
                Err(e) => log(&s, "root-import-failed", json!({ "reason": format!("{e:#}") })),
            }
        }
        // 1. The inbox, in name order.
        let mut files: Vec<PathBuf> = match std::fs::read_dir(inbox) {
            Ok(dir) => dir
                .filter_map(|e| e.ok().map(|e| e.path()))
                .filter(|p| p.extension().is_some_and(|x| x == "json"))
                .collect(),
            Err(_) => Vec::new(),
        };
        files.sort();
        for file in files {
            let outcome = self.job(&file, &v).await;
            self.settle_job(&file, outcome)?;
        }
        // A proof whose job was refused, or taken out of the inbox, is of no use any more.
        if let Some(job) = self.prover.as_mut().and_then(|p| p.stop_without_job(inbox)) {
            log(&s, "proof-stopped", json!({ "job": job, "reason": "its job is no longer in the inbox" }));
        }
        if self.gas_drops_only {
            return Ok(());
        }
        // 2. Candidates whose wait is over.
        let Some(v) = self.pinned_view().await? else { return Ok(()) };
        let mut to_finalize = false;
        for (c, ready_at) in self.r.candidates_at(&self.p, self.from_block, v.block).await? {
            if v.now < ready_at {
                log(&s, "candidate-waiting", json!({ "newState": c.newState, "readyAt": ready_at, "now": v.now }));
                continue;
            }
            if !self.rule_b {
                // Rule (A) finalises with a second proof echoing a beacon.
                match self.rule_a(&c, ready_at, &v).await {
                    Ok(asked) => to_finalize |= asked,
                    Err(e) => log(
                        &s,
                        "candidate-not-finalized",
                        json!({ "newState": c.newState, "reason": format!("{e:#}") }),
                    ),
                }
                continue;
            }
            let input: Bytes = IRelayVault::finalizeAttestedCall { c: c.clone() }.abi_encode().into();
            let key = format!("finalizeAttested:{:#x}", c.newState);
            match self.send(input, "finalizeAttested", &key, None, None).await {
                Ok((rc, via)) => {
                    log(
                        &s,
                        "finalized",
                        json!({ "newState": c.newState, "burnRoot": c.burnRoot, "burnCount": c.burnCount, "tx": rc.transaction_hash, "gasUsed": rc.gas_used, "via": via.to_json() }),
                    );
                    Inflight::clear(&self.state)?;
                }
                Err(e) => {
                    log(&s, "finalize-refused", json!({ "newState": c.newState, "reason": format!("{e:#}") }));
                    self.after_failed_send(&key).await?;
                    break;
                }
            }
        }
        let asked = self.state.join(NEEDS_FINALIZATION);
        if !to_finalize && asked.exists() {
            std::fs::remove_file(&asked)?;
        }
        // 3. Fees credited to this relayer (checkpoint fees always; a relay fee whose push failed).
        for token in self.tokens.clone() {
            let owed =
                eth::view(&self.p, self.r.vault, IRelayVault::owedCall { payee: self.r.me, token }, v.block).await?;
            if owed.is_zero() {
                continue;
            }
            let input: Bytes = IRelayVault::claimOwedCall { token }.abi_encode().into();
            let key = format!("claimOwed:{token:#x}");
            match self.send(input, "claimOwed", &key, None, None).await {
                Ok((rc, via)) => {
                    log(
                        &s,
                        "fees-collected",
                        json!({ "token": token, "amount": owed.to_string(), "tx": rc.transaction_hash, "gasUsed": rc.gas_used, "via": via.to_json() }),
                    );
                    Inflight::clear(&self.state)?;
                }
                Err(e) => {
                    log(&s, "fees-refused", json!({ "token": token, "reason": format!("{e:#}") }));
                    self.after_failed_send(&key).await?;
                    break;
                }
            }
        }
        // 4. Burns on LEZ past the newest accepted burn count.
        if let Some((zone, ctx)) = &self.zone {
            let history = lez::history_of(zone, ctx).await?;
            let accepted = eth::accepted_burn_roots(&self.p, self.r.vault, self.from_block, 10_000).await?;
            let live = self.r.candidates_at(&self.p, self.from_block, v.block).await?;
            let path = self.state.join("needs-checkpoint.json");
            if let Some((burns, covered)) =
                relayer::checkpoint_needed(history.burns.len() as u64, &accepted, live.len())
            {
                std::fs::write(
                    &path,
                    serde_json::to_vec_pretty(
                        &json!({ "burns": burns, "accepted": covered, "finalState": v.final_state }),
                    )?,
                )?;
                log(&s, "checkpoint-needed", json!({ "burns": burns, "accepted": covered }));
            } else if path.exists() {
                std::fs::remove_file(&path)?;
            }
        }
        Ok(())
    }

    /// Rule (A), once the wait of candidate `c` is over (`ready_at`): the beacon, recorded now if the vault has none
    /// from after the wait; its `Echo` on LEZ, sent from this relayer's LEZ account unless one is there already, whoever
    /// sent it; then the word to the collector ([`NEEDS_FINALIZATION`]), whose answer is a `checkpoint-input` job with
    /// `beaconIndex`. One step a round. `Ok(true)`: the collector is asked.
    async fn rule_a(&mut self, c: &IRelayVault::Checkpoint, ready_at: u64, v: &relayer::VaultView) -> Result<bool> {
        let s = self.sink.clone();
        let (true, Some(me)) = (self.prover.is_some() && self.zone.is_some(), self.lez_me) else {
            bail!(
                "rule (A) vault: finalize needs a beacon proof (--checkpoint-program and --wrap-command; a zone and \
                 --lez-account for the Echo)"
            );
        };
        let Some((index, nonce)) = self.r.beacon_after(&self.p, ready_at, v.block).await? else {
            let input: Bytes = IRelayVault::recordBeaconCall {}.abi_encode().into();
            let key = format!("recordBeacon:{:#x}", c.newState);
            match self.send(input, "recordBeacon", &key, None, None).await {
                Ok((rc, via)) => {
                    log(
                        &s,
                        "beacon-recorded",
                        json!({ "newState": c.newState, "tx": rc.transaction_hash, "gasUsed": rc.gas_used, "via": via.to_json() }),
                    );
                    Inflight::clear(&self.state)?;
                }
                Err(e) => {
                    log(&s, "beacon-refused", json!({ "newState": c.newState, "reason": format!("{e:#}") }));
                    self.after_failed_send(&key).await?;
                }
            }
            return Ok(false);
        };
        let (zone, ctx) = self.zone.as_mut().expect("checked above");
        let inflight = self.state.join("echo-inflight.json");
        if self.echo_seen != Some(nonce) && lez::history_of(&*zone, ctx).await?.echoes.contains(&nonce.0) {
            self.echo_seen = Some(nonce);
        }
        if self.echo_seen != Some(nonce) {
            let sent = std::fs::read(&inflight).ok().and_then(|b| serde_json::from_slice::<EchoInflight>(&b).ok());
            if let Some(f) = sent.filter(|f| f.nonce == nonce && unix_now().saturating_sub(f.at) < self.import_wait) {
                log(&s, "echo-pending", json!({ "nonce": nonce, "tx": f.tx, "ageSecs": unix_now().saturating_sub(f.at) }));
                return Ok(false);
            }
            // Kept from before the send: an Echo lost in a kill or a failed answer is sent again after --import-wait; two
            // of one nonce harm nothing (the proof takes the first), and each costs its LEZ fee.
            let mut record = EchoInflight { nonce, tx: "sending".into(), at: unix_now() };
            write_atomic(&inflight, &serde_json::to_vec_pretty(&record)?)?;
            let call = lez::echo_call(ctx.program, ferrata_wallet::AccountId::new(me), nonce.0);
            match zone.submit(&call).await {
                Ok(tx) => {
                    log(&s, "echo-sent", json!({ "newState": c.newState, "beaconIndex": index, "nonce": nonce, "tx": tx }));
                    record.tx = tx;
                    write_atomic(&inflight, &serde_json::to_vec_pretty(&record)?)?;
                }
                Err(e) => log(&s, "echo-failed", json!({ "nonce": nonce, "reason": format!("{e:#}") })),
            }
            return Ok(false);
        }
        if inflight.exists() {
            std::fs::remove_file(&inflight)?;
        }
        let ask = json!({ "newState": c.newState, "burnRoot": c.burnRoot, "burnCount": c.burnCount, "tipId": c.tipId,
                          "tipHash": c.tipHash, "beaconIndex": index, "nonce": nonce });
        write_atomic(&self.state.join(NEEDS_FINALIZATION), &serde_json::to_vec_pretty(&ask)?)?;
        log(&s, "finalization-needed", ask);
        Ok(true)
    }

    /// The vault call a `checkpoint-input` job ends in, with `seal`: a candidate's submission, or rule (A)'s finalisation
    /// when the job names a beacon. Refused before anything is proven when the vault would refuse it.
    async fn plan_checkpoint(
        &self,
        v: &relayer::VaultView,
        journal: &[u8],
        beacon_index: Option<u64>,
        seal: Bytes,
    ) -> Result<Bytes> {
        match beacon_index {
            None => self.r.plan_candidate(&self.p, v, journal, seal).await,
            Some(i) => {
                ensure!(!self.rule_b, "refused: beaconIndex is rule (A)'s, this vault runs rule (B)");
                self.r.plan_finalisation(&self.p, v, journal, i, seal).await
            }
        }
    }

    /// Step 0: the vault's newest deposit root on LEZ, under the newest record of the configuration's instance.
    /// `Ok(true)` when the period's import is done (sent and applied, or nothing to import, or closed).
    async fn import_root(&mut self) -> Result<bool> {
        let s = self.sink.clone();
        let (state_dir, import_wait) = (self.state.clone(), self.import_wait);
        let Some((zone, ctx)) = self.zone.as_mut() else { return Ok(true) };
        // An import sent before a kill or a lost answer: applied, it is booked; within --import-wait it is waited
        // for; older, it is planned again (a second ImportRoot of the same count is refused by the program).
        let inflight = state_dir.join("root-import-inflight.json");
        if let Ok(bytes) = std::fs::read(&inflight) {
            let f: ImportInflight = serde_json::from_slice(&bytes).context("root-import-inflight.json")?;
            let at = ferrata_lez_bridge_wire::root_actor(ctx.program, &ctx.cid, f.leaf_count);
            let applied = match lez::read(&*zone, at).await? {
                Some(BridgeState::Root(r)) => borsh::to_vec(&r)? == f.writes.to_vec(),
                _ => false,
            };
            let age = unix_now().saturating_sub(f.at);
            if applied {
                log(
                    &s,
                    "root-imported",
                    json!({ "leafCount": f.leaf_count, "tx": f.tx, "applied": true, "recovered": true }),
                );
                std::fs::remove_file(&inflight)?;
                return Ok(true);
            }
            if age < import_wait {
                log(&s, "root-import-pending", json!({ "leafCount": f.leaf_count, "tx": f.tx, "ageSecs": age }));
                return Ok(false);
            }
            log(&s, "root-import-expired", json!({ "leafCount": f.leaf_count, "tx": f.tx, "ageSecs": age }));
            std::fs::remove_file(&inflight)?;
        }
        let history = lez::history_of(&*zone, ctx).await?;
        let vault_count = eth::view(&self.p, self.r.vault, IVault::nextLeafIndexCall {}, None).await?;
        let imported = history.roots.iter().copied().max().unwrap_or(0);
        let done = match relayer::plan_root_import(&*zone, &self.p, ctx, &history, vault_count).await {
            Ok(RootImport::UpToDate { .. }) => true,
            Ok(RootImport::Waiting { reason, vault_count, imported }) => {
                log(
                    &s,
                    "root-import-waiting",
                    json!({ "reason": reason, "vaultCount": vault_count, "imported": imported }),
                );
                false
            }
            Ok(RootImport::Closed { reason }) => {
                log(&s, "root-import-closed", json!({ "reason": reason }));
                true
            }
            Ok(RootImport::Planned(plan)) => {
                let mut fields = json!({
                    "leafCount": plan.leaf_count, "root": hx(&plan.root), "recordSlot": plan.record_slot,
                    "block": plan.block_number, "blockHash": hx(&plan.block_hash), "previous": plan.imported,
                    "vaultCount": vault_count, "accounts": plan.call.mentions.len(),
                });
                // Kept from before the send: a kill or a lost answer after it is resolved by the next rounds.
                let mut record = ImportInflight {
                    leaf_count: plan.leaf_count,
                    writes: borsh::to_vec(&plan.writes)?.into(),
                    tx: "sending".into(),
                    at: unix_now(),
                };
                write_atomic(&inflight, &serde_json::to_vec_pretty(&record)?)?;
                match zone.submit(&plan.call).await {
                    Ok(tx) => {
                        record.tx = tx.clone();
                        write_atomic(&inflight, &serde_json::to_vec_pretty(&record)?)?;
                        // Applied when root(cid, n) holds what the dry run said the import writes.
                        let at = ferrata_lez_bridge_wire::root_actor(ctx.program, &ctx.cid, plan.leaf_count);
                        let applied =
                            matches!(lez::read(&*zone, at).await?, Some(BridgeState::Root(r)) if r == plan.writes);
                        if applied {
                            std::fs::remove_file(&inflight)?;
                        }
                        fields["tx"] = json!(tx);
                        fields["applied"] = json!(applied);
                        log(&s, if applied { "root-imported" } else { "root-import-unconfirmed" }, fields);
                        applied
                    }
                    Err(e) => {
                        fields["reason"] = json!(format!("{e:#}"));
                        fields["keptInFlight"] = json!(true);
                        log(&s, "root-import-failed", fields);
                        false
                    }
                }
            }
            Err(e) => {
                log(
                    &s,
                    "root-import-refused",
                    json!({ "reason": format!("{e:#}"), "vaultCount": vault_count, "imported": imported }),
                );
                false
            }
        };
        Ok(done)
    }

    /// After a send that failed: a reverted transaction is resolved now (its record goes, nothing more comes of
    /// it); one that may still be mined stays in flight for the next round.
    async fn after_failed_send(&self, key: &str) -> Result<()> {
        if let Some(f) = Inflight::load(&self.state)?.filter(|f| f.key == key) {
            if let Some(h) = f.hash {
                if let Ok(Some(rc)) = self.p.get_transaction_receipt(h).await {
                    if !rc.status() {
                        Inflight::clear(&self.state)?;
                    }
                }
            }
        }
        Ok(())
    }

    async fn job(&mut self, file: &Path, v: &relayer::VaultView) -> Result<serde_json::Value> {
        let job: Job = serde_json::from_slice(&std::fs::read(file)?).context("not a relayer job")?;
        if self.gas_drops_only && !matches!(job, Job::GasDrop { .. }) {
            bail!("refused: this relayer runs gas drops only (--gas-drops-only)");
        }
        let name = file.file_name().map(|n| n.to_string_lossy().into_owned());
        let name = name.as_deref();
        match job {
            Job::Release { journal, seal } => {
                let (req, input) =
                    self.r.plan_release(&self.p, v, &relayer::unhex(&journal)?, relayer::unhex(&seal)?.into()).await?;
                let key = format!("release:{:#x}", req.nullifier);
                let fee = self.release_fee(req.relayFee, req.token)?;
                let (rc, via) = self.send(input, "release", &key, name, fee).await?;
                self.tokens.insert(req.token);
                let paid = relayer::relay_fee_paid(&rc, self.r.me);
                Ok(json!({
                    "kind": "release", "nullifier": req.nullifier, "recipient": req.recipient, "token": req.token,
                    "relayFee": req.relayFee.to_string(), "paidTo": self.r.me, "paid": paid.map(|(_, f)| f.to_string()),
                    "tx": rc.transaction_hash, "gasUsed": rc.gas_used, "via": via.to_json(),
                }))
            }
            Job::ReleaseSuccinct { receipt } => {
                let Some(cmd) = self.wrap_command.clone() else {
                    bail!("refused: this relayer does not wrap receipts (no --wrap-command)");
                };
                let receipt: risc0_zkvm::Receipt = serde_json::from_value(receipt).context("not a receipt")?;
                let journal = receipt.journal.bytes.clone();
                // The relayer's own checks first: nothing is wrapped for a release it would not send (a token fee it
                // cannot value included).
                let (req, _) = self.r.plan_release(&self.p, v, &journal, Bytes::new()).await?;
                self.release_fee(req.relayFee, req.token)?;
                let image = eth::view(&self.p, self.r.vault, IRelayVault::releaseImageIdCall {}, None).await?;
                let work = self.state.join("wrap").join(hex::encode(&sha2::Sha256::digest(&journal)[..8]));
                let started = std::time::Instant::now();
                let r0vm = self.r0vm.clone();
                let seal = tokio::task::block_in_place(|| {
                    relayer::wrap_receipt(&receipt, image.0, "release", r0vm.as_deref(), &cmd, &work)
                })?;
                let wrap_s = started.elapsed().as_secs_f64();
                let (req, input) = self.r.plan_release(&self.p, v, &journal, seal.into()).await?;
                let key = format!("release:{:#x}", req.nullifier);
                let fee = self.release_fee(req.relayFee, req.token)?;
                let (rc, via) = self.send(input, "release", &key, name, fee).await?;
                self.tokens.insert(req.token);
                let paid = relayer::relay_fee_paid(&rc, self.r.me);
                Ok(json!({
                    "kind": "release", "wrapped": true, "wrapSecs": wrap_s, "nullifier": req.nullifier,
                    "recipient": req.recipient, "token": req.token, "relayFee": req.relayFee.to_string(),
                    "paidTo": self.r.me, "paid": paid.map(|(_, f)| f.to_string()), "tx": rc.transaction_hash,
                    "gasUsed": rc.gas_used, "via": via.to_json(),
                }))
            }
            Job::Checkpoint { journal, seal } => {
                let journal = relayer::unhex(&journal)?;
                let input = self.r.plan_candidate(&self.p, v, &journal, relayer::unhex(&seal)?.into()).await?;
                let c = relayer::checkpoint_from_journal(&journal)?.checkpoint;
                let key = format!("submitCandidate:{:#x}", c.newState);
                let (rc, via) = self.send(input, "submitCandidate", &key, name, None).await?;
                Ok(
                    json!({ "kind": "candidate", "newState": c.newState, "burnRoot": c.burnRoot, "burnCount": c.burnCount, "tx": rc.transaction_hash, "gasUsed": rc.gas_used, "via": via.to_json() }),
                )
            }
            Job::CheckpointInput { input, journal, beacon_index } => {
                let (Some(cmd), true) = (self.wrap_command.clone(), self.prover.is_some()) else {
                    bail!("refused: this relayer proves no checkpoints (--checkpoint-program and --wrap-command)");
                };
                let (input, journal) = (relayer::unhex(&input)?, relayer::unhex(&journal)?);
                // The vault's word first, every round: nothing is proven, or proven on, for a checkpoint it does not take.
                self.plan_checkpoint(v, &journal, beacon_index, Bytes::new()).await?;
                let prover = self.prover.as_mut().expect("checked above");
                let was = prover.proving().is_some();
                let step = prover.step(&input, &journal, name.unwrap_or_default())?;
                if let (false, Some(_)) = (was, prover.proving()) {
                    log(&self.sink, "checkpoint-proving", json!({ "job": name, "inputBytes": input.len() }));
                }
                let (receipt, prove_s) = match step {
                    Step::InFlight(why) => bail!(why),
                    Step::Proven { receipt, secs } => (receipt, secs),
                };
                let image = prover.program().image;
                let work = self.state.join("wrap").join(hex::encode(&sha2::Sha256::digest(&journal)[..8]));
                let (started, r0vm) = (std::time::Instant::now(), self.r0vm.clone());
                let seal = tokio::task::block_in_place(|| {
                    relayer::wrap_receipt(&receipt, image, "checkpoint", r0vm.as_deref(), &cmd, &work)
                })?;
                let wrap_s = started.elapsed().as_secs_f64();
                let call = self.plan_checkpoint(v, &journal, beacon_index, seal.into()).await?;
                let c = relayer::checkpoint_from_journal(&journal)?.checkpoint;
                let (kind, label) =
                    if beacon_index.is_some() { ("finalized", "finalize") } else { ("candidate", "submitCandidate") };
                let key = format!("{label}:{:#x}", c.newState);
                let (rc, via) = self.send(call, label, &key, name, None).await?;
                if let Some(p) = self.prover.as_mut() {
                    p.forget(&input);
                }
                Ok(json!({
                    "kind": kind, "proven": true, "proveSecs": prove_s, "wrapSecs": wrap_s, "newState": c.newState,
                    "burnRoot": c.burnRoot, "burnCount": c.burnCount, "beaconIndex": beacon_index,
                    "tx": rc.transaction_hash, "gasUsed": rc.gas_used, "via": via.to_json(),
                }))
            }
            Job::GasDrop { receipt, one_time_npk, one_time_vpk } => {
                let keys = relayer::OneTimeKeys::from_hex(&one_time_npk, &one_time_vpk).map_err(|e| {
                    anyhow!("refused: the job's one-time account keys (oneTimeNpk, oneTimeVpk) do not decode: {e:#}")
                })?;
                let (Some((zone, ctx)), Some(image_id), Some(me)) =
                    (self.zone.as_mut(), self.gasdrop_image_id, self.lez_me)
                else {
                    bail!(
                        "refused: this relayer runs no gas drops (no --sequencer, --gasdrop-image-id or --lez-account)"
                    );
                };
                let history = lez::history_of(&*zone, ctx).await?;
                let list = eth::deposit_list(&self.p, self.r.vault, self.from_block, 10_000).await?;
                let roots = relayer::imported_roots(&list.deposits, &history.roots)?;
                let mut chain_id = [0u8; 32];
                chain_id[24..].copy_from_slice(&ctx.chain_id.to_be_bytes());
                let dctx = DropContext { image_id, me, chain_id, vault: ctx.vault, imported_roots: &roots };
                let book_path = self.state.join("drops.json");
                let mut book = DropBook::load(&book_path)?;
                let ctx2 = ctx.clone();
                let claimed = |n: &[u8; 32]| lez::is_claimed(&ctx2, &history, n);
                // The journaled drop (R.06): recorded before its credit, resolved from LEZ in the next rounds; the job
                // stays in the inbox ("in flight": deferred) until LEZ shows the credit applied.
                let terms = DropTerms {
                    amount: self.drop_amount,
                    now: unix_now(),
                    drop_wait: self.drop_wait,
                    max_sends: self.drop_max_sends,
                    job_age: file_age(file),
                    max_job_age: self.max_job_age,
                };
                let (j, step) = relayer::gas_drop_step(
                    &serde_json::to_vec(&receipt)?,
                    &keys,
                    &dctx,
                    claimed,
                    &mut book,
                    &book_path,
                    zone,
                    &terms,
                )
                .await?;
                match step {
                    DropStep::Applied { tx, sends, resolved } => Ok(json!({
                        "kind": "gas-drop", "nullifier": hx(&j.nullifier), "oneTimeAddress": hx(&j.one_time_address),
                        "amount": self.drop_amount.to_string(), "sealed": true, "tx": tx, "sends": sends,
                        "applied": true, "resolvedLater": resolved,
                    })),
                    DropStep::InFlight { reason } => bail!("in flight: {reason}"),
                    // The drop account moved and no transaction says whose credit moved it: nothing is booked, and
                    // the operator is told (an independent review's M3).
                    DropStep::Unattributed { reason } => {
                        log(
                            &self.sink,
                            "gas-drop-unattributed",
                            json!({ "job": name, "nullifier": hx(&j.nullifier), "reason": reason }),
                        );
                        bail!("in flight (not attributed): {reason}")
                    }
                    DropStep::GivenUp { why, sends } => {
                        log(
                            &self.sink,
                            "gas-drop-given-up",
                            json!({ "job": name, "nullifier": hx(&j.nullifier), "sends": sends, "why": why }),
                        );
                        bail!("refused: the gas drop for this N was given up with nothing applied: {why}")
                    }
                }
            }
        }
    }
}

/// The sequencer zone: LEZ's wallet with the relayer's seed.
#[cfg(feature = "lez-wallet")]
fn sequencer(cli: &Cli, rpc: &str) -> Result<Zone> {
    let need = |o: &Option<PathBuf>, f: &str| o.clone().ok_or_else(|| anyhow!("{f} is required with --sequencer"));
    let seed = crate::seed::Seed::from_file(&need(&cli.seed, "--seed")?)?;
    let wallet = lez::open_wallet(
        &need(&cli.lez_wallet, "--lez-wallet")?,
        rpc,
        &need(&cli.lez_password_file, "--lez-password-file")?,
        &seed,
    )?;
    let payer = cli.lez_account.as_deref().map(account).transpose()?;
    let drop_from = seed
        .private_account_ids(cli.drop_from_private + 1)?
        .pop()
        .ok_or_else(|| anyhow!("no private account /{} in the relayer's seed", cli.drop_from_private))?;
    Ok(Zone::Sequencer(lez::Sequencer {
        wallet,
        payer,
        bridge_program: None,
        synced: false,
        private_fee_payer: None,
        drop_from: Some(drop_from),
        wallet_span: lez::span::Span::new(lez::WALLET_BLOCK_SPAN),
    }))
}

#[cfg(not(feature = "lez-wallet"))]
fn sequencer(_cli: &Cli, _rpc: &str) -> Result<Zone> {
    bail!("this build has no LEZ wallet (feature `lez-wallet`): --sequencer is not available here, --lez-devnet is")
}

/// `--lez-core`: the zone through Logos Core's `lez_core` (the relayer module only). Checked at the start: `lez_core`'s
/// sequencer runs and answers (`getStatus`), its wallet is open (`get_sequencer_addr`) and holds the payer
/// (`get_account_public` of --lez-account).
fn lez_core_zone(cli: &Cli) -> Result<lez::LezCoreZone> {
    let call = crate::logos_send::installed()
        .ok_or_else(|| anyhow!("--lez-core needs Logos Core: run the relayer as ferrata_relayer_module"))?;
    let payer = account(cli.lez_account.as_deref().ok_or_else(|| {
        anyhow!(
            "--lez-core needs --lez-account: the relayer's LEZ account in lez_core's wallet, which pays its imports"
        )
    })?)?;
    let tier = ferrata_wallet::lezcore::Tier::parse(&cli.lez_final_tier).map_err(|e| anyhow!(e))?;
    let zone = lez::LezCoreZone::new(
        call,
        payer,
        tier,
        Some(cli.state.join("lez-core-scan.json")),
        Duration::from_secs(cli.rpc_timeout.max(30)),
        Duration::from_secs(cli.lez_include_wait),
    );
    zone.preflight()?;
    Ok(zone)
}

/// The start line's `ethVia`: which path the daemon's Ethereum requests take.
fn eth_via_line(cli: &Cli) -> Value {
    match cli.eth_via.as_str() {
        "eth_rpc_module" => json!({ "path": "logos", "module": crate::logos_eth::ETH_RPC, "method": "raw_rpc",
                                    "chainId": cli.chain_id }),
        _ => json!({ "path": "rpc", "url": cli.eth_rpc.as_deref().map(redact_url) }),
    }
}

/// The start and stop lines' `lezVia`: which path the daemon's LEZ reads and sends take (`urls`: --lez-devnet and
/// --sequencer).
fn lez_via_line(urls: &(Option<String>, Option<String>), zone: Option<&Zone>) -> Value {
    match zone {
        Some(Zone::LezCore(z)) => z.describe(),
        Some(z) if z.kind() == "devnet" => json!({ "path": "devnet", "url": urls.0 }),
        Some(_) => json!({ "path": "rpc", "sequencer": urls.1.as_deref().map(redact_url) }),
        None => Value::Null,
    }
}

/// An endpoint's URL as the log shows it: scheme, host and port only (a provider's key may be in its path or query).
fn redact_url(u: &str) -> String {
    match url::Url::parse(u) {
        Ok(p) => format!(
            "{}://{}{}",
            p.scheme(),
            p.host_str().unwrap_or("?"),
            p.port().map_or(String::new(), |n| format!(":{n}"))
        ),
        Err(_) => "(not a URL)".into(),
    }
}

/// The daemon: `ferrata-relayer ARGS` until its rounds are done, or until `stop` holds a reason (the
/// binary's SIGTERM or SIGINT, the module's `stop`), after the round in progress. Every line goes to `sink`.
pub async fn run(cli: Cli, sink: Sink, mut stop: tokio::sync::watch::Receiver<Option<String>>) -> Result<()> {
    // Ethereum through the daemon's own JSON-RPC client of --eth-rpc, or through Logos Core's eth_rpc_module.
    let eth_module = match cli.eth_via.as_str() {
        "eth_rpc_module" => Some(crate::logos_send::installed().ok_or_else(|| {
            anyhow!("--eth-via eth_rpc_module needs Logos Core: run the relayer as ferrata_relayer_module")
        })?),
        _ => None,
    };
    let url = match eth_module {
        Some(_) => String::new(),
        None => cli.eth_rpc.clone().ok_or_else(|| anyhow!("--eth-rpc is required"))?,
    };
    let expected_chain_id = cli.chain_id.ok_or_else(|| anyhow!("--chain-id (or FERRATA_CHAIN_ID) is required"))?;
    let plain_provider = |timeout: Duration| -> Result<DynProvider> {
        match eth_module {
            Some(call) => Ok(crate::logos_eth::provider(call, expected_chain_id, timeout)),
            None => eth::provider_with_timeout(&url, timeout),
        }
    };
    // RISC Zero's dev mode makes fake receipts verify: a relayer paying gas drops under it pays real drops for fake
    // receipts. Refused unless asked for, on a sequencer at a loopback address (a local devnet).
    if cli.gasdrop_image_id.is_some() && risc0_zkvm::VerifierContext::default().dev_mode() {
        let local = cli
            .sequencer
            .as_deref()
            .and_then(|u| url::Url::parse(u).ok())
            .is_some_and(|u| matches!(u.host_str(), Some("127.0.0.1" | "localhost" | "[::1]" | "::1")));
        ensure!(
            cli.accept_dev_mode_receipts && local,
            "RISC0_DEV_MODE is set: gas-drop receipts would verify without a proof; unset it, or on a local devnet add --accept-dev-mode-receipts (with --sequencer at a loopback address)"
        );
    }
    let vault = cli.vault.ok_or_else(|| anyhow!("--vault is required"))?;
    let logos = cli.send_via == "logos";
    // The key: no network yet.
    if cli.gas_drops_only {
        ensure!(
            cli.keystore.is_none() && cli.unlocked.is_none() && !logos,
            "--gas-drops-only sends nothing to Ethereum: give no --keystore, --unlocked or --send-via logos"
        );
        ensure!(!cli.import_roots, "--gas-drops-only makes no root imports (--import-roots)");
        ensure!(
            cli.sequencer.is_some()
                && cli.gasdrop_image_id.is_some()
                && cli.lez_account.is_some()
                && cli.drop_amount > 0,
            "--gas-drops-only needs --sequencer, --gasdrop-image-id, --lez-account and --drop-amount"
        );
    }
    // The network's LEZ first, before the Ethereum side starts or a LEZ wallet is opened (LEZ v0.4.0 changed the
    // formats): a mismatch stops the relayer at once, whatever its Ethereum endpoint does. A build without a LEZ wallet
    // (the relayer module's) refuses --sequencer below, without asking.
    #[cfg(feature = "lez-wallet")]
    if let (Some(rpc), None) = (&cli.sequencer, &cli.lez_devnet) {
        crate::lezver::require(rpc).await?;
    }
    // Every request to the endpoint is bounded (--rpc-timeout), on the signing provider as on the plain one.
    let rpc_timeout = Duration::from_secs(cli.rpc_timeout);
    let (p, me, unlocked) = match (&cli.keystore, &cli.password_file, cli.unlocked) {
        (None, None, None) if cli.gas_drops_only => (plain_provider(rpc_timeout)?, Address::ZERO, false),
        (None, None, None) if logos => {
            let me = cli.from.ok_or_else(|| anyhow!("--send-via logos needs --from (the keystore account)"))?;
            (plain_provider(rpc_timeout)?, me, false)
        }
        (Some(ks), Some(pw), None) => {
            let signer = eth::keystore_signer(ks, pw)?;
            let me = signer.address();
            let p = match eth_module {
                Some(call) => crate::logos_eth::signing_provider(call, expected_chain_id, signer, rpc_timeout),
                None => eth::signing_provider_with_timeout(&url, signer, rpc_timeout)?,
            };
            (p, me, false)
        }
        (None, None, Some(me)) => (plain_provider(rpc_timeout)?, me, true),
        _ => bail!("give --keystore and --password-file, or --unlocked on a local anvil, or --send-via logos --from"),
    };
    let r = Relayer { vault, me, accept_unpaid: cli.accept_unpaid };
    // Before any network read or record: the state directory must be this chain's, vault's and account's. A gas-drop
    // relayer sends no Ethereum transaction (its records are the zone's drops), so a new vault does not orphan them.
    std::fs::create_dir_all(&cli.state)?;
    let identity = StateIdentity { chain_id: expected_chain_id, vault, relayer: me };
    if !cli.gas_drops_only {
        check_state(&cli.state, &identity)?;
        // A directory from before the binding knows no chain: its in-flight call, resolved or resent here, would be
        // another chain's if this start is pointed elsewhere (a second worker's review). Adopted only on the operator's
        // word; one with no record in flight is bound by its first successful start like a new one.
        ensure!(
            cli.adopt_state || cli.state.join("identity.json").exists() || !Inflight::path(&cli.state).exists(),
            "the state directory {} is from before state directories were bound to a chain and holds a transaction in \
             flight: start once with --adopt-state if chain {}, vault {:#x} and account {:#x} are the ones that wrote \
             it; otherwise move the directory aside",
            cli.state.display(),
            identity.chain_id,
            identity.vault,
            identity.relayer
        );
    }
    // The start-up reads, retried while the endpoint fails (it may be down, rate-limited or behind when the daemon
    // starts: R.06), up to --startup-wait seconds; a wrong chain, a node that is not anvil for --unlocked, or a
    // vault that is not one stop it at once. The deadline holds for an attempt in progress too, not only between
    // attempts: an endpoint that accepted a request and never answered held the loop before it read its clock (an
    // independent review's M4). An attempt has at least one --rpc-timeout, so --startup-wait 0 still makes one.
    let t0 = std::time::Instant::now();
    let deadline = tokio::time::Instant::from_std(t0 + Duration::from_secs(cli.startup_wait).max(rpc_timeout));
    let mut delay = 1u64;
    let (v, rule_b) = loop {
        let attempt = async {
            if unlocked {
                // anvil answers anvil_nodeInfo; a public node does not, and must never be asked to sign.
                if let Err(e) = p.raw_request::<_, serde_json::Value>("anvil_nodeInfo".into(), Vec::<u64>::new()).await
                {
                    if e.as_error_resp().is_some() {
                        let chain = p.get_chain_id().await?;
                        return Ok(Err(format!(
                            "--unlocked needs a local anvil (chain {chain} answers no anvil_nodeInfo)"
                        )));
                    }
                    return Err(e.into());
                }
            }
            let v = r.view(&p).await?;
            if let Err(e) = relayer::require_chain(&v, Some(expected_chain_id)) {
                return Ok(Err(format!("{e:#}")));
            }
            let mode = eth::view(&p, vault, IRelayVault::modeCall {}, None).await;
            match mode {
                Ok(m) => Ok(Ok((v, m == 1))),
                Err(e) if format!("{e:#}").contains("revert") => {
                    Ok(Err(format!("{vault} is not a FerrataVault: {e:#}")))
                }
                Err(e) => Err(e),
            }
        };
        let attempt: Result<std::result::Result<(relayer::VaultView, bool), String>> =
            tokio::time::timeout_at(deadline, attempt)
                .await
                .unwrap_or_else(|_| Err(anyhow!("no answer within {} s of the start", t0.elapsed().as_secs())));
        match attempt {
            Ok(Ok(x)) => break x,
            Ok(Err(stop_now)) => bail!(stop_now),
            Err(e) if t0.elapsed().as_secs() < cli.startup_wait && stop.borrow().is_none() => {
                log(
                    &sink,
                    "waiting-for-rpc",
                    json!({ "reason": format!("{e:#}"), "waitedSecs": t0.elapsed().as_secs() }),
                );
                tokio::time::sleep_until(deadline.min(tokio::time::Instant::now() + Duration::from_secs(delay))).await;
                delay = (delay * 2).min(30);
            }
            Err(e) => {
                return Err(e.context(format!("the Ethereum endpoint did not answer within {} s", cli.startup_wait)))
            }
        }
    };
    let logos = if logos {
        let call = crate::logos_send::installed()
            .ok_or_else(|| anyhow!("--send-via logos needs Logos Core: run the relayer as ferrata_relayer_module"))?;
        if let Some(f) = cli.from {
            anyhow::ensure!(f == me, "--from {f} is not the relayer key's address {me}");
        }
        Some(crate::logos_send::Route {
            call,
            chain_id: v.chain_id,
            from: me,
            purpose: "Ferrata relayer",
            fallback: cli.keystore.is_some() || cli.unlocked.is_some(),
            approval_timeout: Duration::from_secs(cli.approval_timeout),
        })
    } else {
        None
    };
    // --confirmations' default: 3 on a live network; 1 on a local anvil, whose automine mines no block without a
    // transaction, so a deeper wait would never end there. Anvil is known by its pinned chain id (31337, its default)
    // or by its client version, read with retries (one transient failure of that probe chose 3 on anvil, where the
    // first release then waited for good: an independent review of the relayer's fixes). An endpoint that does not
    // say what it is counts as live.
    let confirmations = match cli.confirmations {
        Some(n) => n,
        None => default_confirmations(&p, expected_chain_id).await,
    };
    std::fs::create_dir_all(&cli.state)?;
    // One daemon per state directory: two would each think the in-flight record theirs.
    let _lock = if matches!(cli.command, Command::Run { .. }) {
        let lock = std::fs::OpenOptions::new().create(true).truncate(false).write(true).open(cli.state.join("lock"))?;
        lock.try_lock()
            .map_err(|_| anyhow!("another ferrata-relayer runs on {} (its lock is held)", cli.state.display()))?;
        // The endpoint has shown the pinned chain and the vault (the start-up reads above): the directory is now this
        // chain's, vault's and account's.
        if !cli.gas_drops_only {
            record_state(&cli.state, &identity)?;
        }
        Some(lock)
    } else {
        None
    };

    let zone = match (&cli.sequencer, &cli.lez_devnet, cli.lez_core) {
        (None, None, false) => None,
        (Some(_), Some(_), _) | (Some(_), _, true) | (_, Some(_), true) => {
            bail!("give one of --sequencer, --lez-devnet and --lez-core")
        }
        (seq, devnet, _) => {
            let zone = match (seq, devnet) {
                // The network's LEZ was read at the start (above); a build without a LEZ wallet refuses here.
                (Some(rpc), _) => sequencer(&cli, rpc)?,
                (_, Some(url)) => Zone::Devnet(lez::DevnetZone::new(url)?),
                (None, None) => Zone::LezCore(lez_core_zone(&cli)?),
            };
            let program =
                account(cli.bridge_account.as_deref().ok_or_else(|| anyhow!("--bridge-account is required"))?)?;
            let ctx = Context { program, cid: v.cid.0, chain_id: v.chain_id, vault: vault.into_array() };
            Some((zone, ctx))
        }
    };
    if cli.import_roots && zone.is_none() {
        bail!("--import-roots needs a zone: --sequencer or --lez-core, or --lez-devnet for the devnet");
    }
    let prover = match (&cli.checkpoint_program, &cli.command) {
        (Some(elf), Command::Run { .. }) => {
            ensure!(cli.wrap_command.is_some(), "--checkpoint-program needs --wrap-command (the vault takes Groth16 seals)");
            ensure!(!cli.gas_drops_only, "--gas-drops-only proves no checkpoints (--checkpoint-program)");
            let r0vm = cli.r0vm.clone().unwrap_or_else(|| "r0vm".into());
            let program = Program::load(elf, &r0vm, cli.prove_threads.map(usize::from), cli.prove_nice)?;
            let want = eth::view(&p, vault, IRelayVault::checkpointImageIdCall {}, None).await?;
            ensure!(
                want.0 == program.image,
                "--checkpoint-program {}: its image id is {}, the vault's checkpoint program is {want}",
                elf.display(),
                hx(&program.image)
            );
            Some(Prover::new(program, &cli.state)?)
        }
        _ => None,
    };
    let mut d = Daemon {
        p,
        r,
        state: cli.state.clone(),
        from_block: cli.from_block,
        zone,
        gasdrop_image_id: cli.gasdrop_image_id.as_deref().map(h32).transpose()?,
        lez_me: cli.lez_account.as_deref().map(h32).transpose()?,
        drop_amount: cli.drop_amount,
        drop_wait: cli.drop_wait,
        drop_max_sends: cli.drop_max_sends,
        tokens: [Address::ZERO].into_iter().collect(),
        rule_b,
        gas_drops_only: cli.gas_drops_only,
        max_job_age: cli.max_job_age,
        wrap_command: cli.wrap_command.clone(),
        r0vm: cli.r0vm.clone(),
        prover,
        echo_seen: None,
        receipt_timeout: cli.receipt_timeout,
        confirmations,
        chain_id: expected_chain_id,
        replace_after: cli.replace_after,
        max_fee_per_gas: cli.max_fee_per_gas,
        import_wait: cli.import_wait,
        max_gas: cli.max_gas,
        token_rates: cli.token_wei_per_unit.iter().map(|&(t, wei, units)| (t, (wei, units))).collect(),
        profit_margin_bps: cli.profit_margin_bps,
        fence: Fence::load(&cli.state),
        at: None,
        import_roots: cli.import_roots,
        import_every: cli.import_every,
        import_done: std::fs::read(cli.state.join("root-import.json"))
            .ok()
            .and_then(|b| serde_json::from_slice::<Value>(&b).ok())
            .filter(|v| v["every"].as_u64() == Some(cli.import_every))
            .and_then(|v| v["period"].as_u64()),
        logos,
        sink: sink.clone(),
    };
    let zone_kind = d.zone.as_ref().map(|(z, _)| z.kind());
    let lez_urls = (cli.lez_devnet.clone(), cli.sequencer.clone());
    log(
        &sink,
        "start",
        json!({ "vault": vault, "relayer": me, "chainId": v.chain_id, "configId": v.cid, "finalState": v.final_state,
                "gasDrops": zone_kind == Some("sequencer"), "zone": zone_kind, "importRoots": cli.import_roots,
                "importEvery": cli.import_every, "maxGas": d.max_gas, "profitMarginBps": d.profit_margin_bps,
                "confirmations": d.confirmations,
                "checkpointProver": d.prover.as_ref().map(|x| { let p = x.program(); json!({ "image": hx(&p.image),
                    "r0vm": p.version, "threads": p.threads, "nice": p.nice }) }),
                "tokenWeiPerUnit": d.token_rates.iter().map(|(t, (w, u))| (format!("{t:#x}"), format!("{w}/{u}")))
                    .collect::<std::collections::BTreeMap<_, _>>(),
                "sendVia": d.logos.as_ref().map_or_else(|| json!("plain"), |r| json!({ "path": "logos",
                    "module": crate::logos_send::TX_SENDER, "from": r.from, "fallback": r.fallback })),
                "ethVia": eth_via_line(&cli), "lezVia": lez_via_line(&lez_urls, d.zone.as_ref().map(|(z, _)| z)) }),
    );

    match cli.command {
        Command::Status => {
            let candidates = d.r.candidates(&d.p, d.from_block).await?;
            let balance = d.p.get_balance(me).await?;
            let owed = eth::view(&d.p, vault, IRelayVault::owedCall { payee: me, token: Address::ZERO }, None).await?;
            let book = DropBook::load(&d.state.join("drops.json"))?;
            let finalized = eth::view(&d.p, vault, IVault::checkpointCountCall {}, None).await?;
            log(
                &sink,
                "status",
                json!({
                    "finalState": v.final_state, "checkpoints": finalized.to_string(),
                    "candidates": candidates.iter().map(|(c, at)| json!({ "newState": c.newState, "readyAt": at })).collect::<Vec<_>>(),
                    "balanceWei": balance.to_string(), "owedWei": owed.to_string(), "drops": book.drops.len(),
                    "maxGas": d.max_gas, "profitMarginBps": d.profit_margin_bps,
                }),
            );
        }
        Command::CollectFees { token, limit, record_slot } => {
            let Some((zone, ctx)) = d.zone.as_mut() else {
                bail!("collect-fees needs a zone: --sequencer or --lez-core, or --lez-devnet for the devnet")
            };
            let token = token.into_array();
            match relayer::plan_fee_collection(&*zone, &d.p, ctx, token, limit.unwrap_or(u128::MAX), record_slot)
                .await?
            {
                relayer::FeeCollection::Waiting { reason } => {
                    log(&sink, "lez-fee-collection-waiting", json!({ "token": hx(&token), "reason": reason }));
                }
                relayer::FeeCollection::Planned(plan) => {
                    let mut fields = json!({
                        "token": hx(&token), "recordSlot": plan.record_slot, "block": plan.block_number,
                        "blockHash": hx(&plan.block_hash),
                        "vaultTotal": alloy::primitives::U256::from_be_bytes(plan.total).to_string(),
                        "collectedBefore": alloy::primitives::U256::from_be_bytes(plan.collected).to_string(),
                        "amount": plan.amount.to_string(),
                        "accounts": plan.call.mentions.len(),
                    });
                    // The fee recipient's holding of the token under this configuration, at its holder(cid, account).
                    let recipient = ferrata_lez_bridge_wire::holder_actor(
                        ctx.program,
                        &ctx.cid,
                        ferrata_wallet::AccountId::new(plan.fee_recipient),
                    );
                    let held = |state: Option<BridgeState>| match state {
                        Some(BridgeState::Holder(h)) => h.holding(&ctx.cid, &token).map_or(0, |x| x.amount),
                        _ => 0,
                    };
                    let before = held(lez::read(&*zone, recipient).await?);
                    let tx = zone.submit(&plan.call).await?;
                    // Applied when fees(cid, token) holds what the dry run said the collection writes.
                    let at = ferrata_lez_bridge_wire::fees_actor(ctx.program, &ctx.cid, &token);
                    let applied =
                        matches!(lez::read(&*zone, at).await?, Some(BridgeState::Fees(f)) if f == plan.writes);
                    let after = held(lez::read(&*zone, recipient).await?);
                    fields["tx"] = json!(tx);
                    fields["applied"] = json!(applied);
                    fields["feeRecipient"] = json!(hx(&plan.fee_recipient));
                    fields["feeRecipientHoldingBefore"] = json!(before.to_string());
                    fields["feeRecipientHoldingAfter"] = json!(after.to_string());
                    log(&sink, if applied { "lez-fees-collected" } else { "lez-fee-collection-unconfirmed" }, fields);
                    ensure!(
                        applied,
                        "CollectFees sent ({tx}) but not confirmed: fees(cid, token) does not hold what the dry run wrote (its \
                         block not applied yet when read, or the program refused it because the zone moved since the dry run: \
                         a freeze, a bucket, another collection); run it again to see which"
                    );
                }
            }
        }
        Command::Run { inbox, poll_secs, rounds } => {
            std::fs::create_dir_all(&inbox)?;
            let stop_reason = |s: &tokio::sync::watch::Receiver<Option<String>>| s.borrow().clone();
            let mut n = 0u64;
            let mut reason = "rounds".to_string();
            loop {
                if let Err(e) = d.round(&inbox).await {
                    log(&sink, "round-failed", json!({ "reason": format!("{e:#}") }));
                }
                n += 1;
                if rounds != 0 && n >= rounds {
                    break;
                }
                // A stop asked for during the round ends the daemon now.
                if let Some(r) = stop_reason(&stop) {
                    reason = r;
                    break;
                }
                tokio::select! {
                    _ = tokio::time::sleep(Duration::from_secs(poll_secs)) => {}
                    changed = stop.changed() => {
                        if changed.is_err() {
                            // Nobody can ask for a stop any more: the poll goes on.
                            tokio::time::sleep(Duration::from_secs(poll_secs)).await;
                        }
                    }
                }
                if let Some(r) = stop_reason(&stop) {
                    reason = r;
                    break;
                }
            }
            // A proof in progress ends with the daemon; its job stays in the inbox, and the next start proves it again.
            let proof = d.prover.as_mut().and_then(Prover::stop);
            // What a later start would find in flight (nothing, after a stop between rounds), and what the daemon asked
            // of Logos Core's modules (RFP-022 U.3: no connection of its own where it runs through them).
            let in_flight = json!({ "ethereum": Inflight::path(&d.state).exists(),
                                    "rootImport": d.state.join("root-import-inflight.json").exists(),
                                    "proofStopped": proof });
            log(
                &sink,
                "stop",
                json!({ "rounds": n, "reason": reason, "inFlight": in_flight,
                        "moduleCalls": crate::logos_send::call_counts(), "ethRpcCalls": crate::logos_eth::calls(),
                        "lezVia": lez_via_line(&lez_urls, d.zone.as_ref().map(|(z, _)| z)) }),
            );
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use alloy::providers::ProviderBuilder;
    use std::sync::Mutex;
    use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};

    #[test]
    fn replacement_bumps_both_fee_fields_and_obeys_the_ceiling() {
        let (max, priority) = replacement_fees(800_000_000, 80_000_000, 1_000_000_000).unwrap();
        assert_eq!((max, priority), (900_000_000, 90_000_000));
        assert!(replacement_fees(900_000_000, 90_000_000, 1_000_000_000).is_err());
        assert_eq!(replacement_fees(1, 0, 100).unwrap(), (2, 0));
        assert!(replacement_fees(1, 2, 100).is_err());
    }

    /// A second reviewer's L-1: every bump is at least 12.5% (8 x new >= 9 x old), for values that are not multiples
    /// of eight too, and an overflow is an error, not a wrap.
    #[test]
    fn replacement_fees_never_round_below_twelve_and_a_half_percent() {
        for old in [1u128, 2, 7, 8, 9, 10, 15, 16, 17, 1_000_000_007, 99_999_999_999, u128::MAX / 9] {
            let (max, priority) = replacement_fees(old, old, u128::MAX).unwrap();
            assert_eq!(max, priority);
            assert!(U256::from(max) * U256::from(8u8) >= U256::from(old) * U256::from(9u8), "{old} -> {max}");
            assert!(max > old);
        }
        assert_eq!(replacement_fees(9, 9, 100).unwrap(), (11, 11), "9 + ceil(9/8)");
        assert_eq!(replacement_fees(10, 10, 100).unwrap(), (12, 12), "10 + ceil(10/8)");
        assert!(replacement_fees(u128::MAX - 1, 0, u128::MAX).is_err(), "an overflow is refused");
    }

    /// C-8: a missing pin fails before transport or key use; it is not silently inferred from the RPC.
    #[tokio::test]
    async fn chain_id_must_be_configured() {
        let cli = Cli::try_parse_from([
            "ferrata-relayer",
            "--eth-rpc",
            "http://127.0.0.1:1",
            "--vault",
            "0x0000000000000000000000000000000000000001",
            "status",
        ])
        .unwrap();
        let (_stop_tx, stop_rx) = tokio::sync::watch::channel(None);
        let sink: Sink = Arc::new(|_| {});
        let error = run(cli, sink, stop_rx).await.unwrap_err().to_string();
        assert!(error.contains("--chain-id (or FERRATA_CHAIN_ID) is required"), "{error}");
    }

    struct Anvil(std::process::Child);
    impl Drop for Anvil {
        fn drop(&mut self) {
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }

    /// What a real-node test does when its anvil cannot be started: it fails, saying what to do, unless the run opted
    /// out of the real-node tests explicitly (`FERRATA_SKIP_ANVIL_TESTS=1`, said on standard error). An unavailable
    /// dependency is never a pass (an independent review's L1: the replacement test returned green without anvil, so a
    /// host without it could break the replacement unnoticed).
    fn anvil_unavailable(what: &str, why: &str, opted_out: bool) -> std::result::Result<(), String> {
        if opted_out {
            eprintln!("SKIPPED (FERRATA_SKIP_ANVIL_TESTS=1): {what}: {why}");
            return Ok(());
        }
        Err(format!(
            "{what} needs a local anvil, which did not start ({why}): install Foundry's anvil (foundryup; in CI the \
             foundry-rs/foundry-toolchain step), or set FERRATA_SKIP_ANVIL_TESTS=1 to skip the real-node tests explicitly"
        ))
    }

    /// A local anvil on a port of its own, and its URL; `None` only when the run opted out of the real-node tests
    /// ([`anvil_unavailable`]).
    async fn start_anvil(what: &str) -> Option<(Anvil, String)> {
        use std::process::{Command, Stdio};
        let opted_out = std::env::var("FERRATA_SKIP_ANVIL_TESTS").as_deref() == Ok("1");
        let unavailable = |why: String| match anvil_unavailable(what, &why, opted_out) {
            Ok(()) => None,
            Err(e) => panic!("{e}"),
        };
        // The port is free when it is chosen, but another test's stand-in endpoint (bound to port 0 in this same
        // process) can take it before anvil does: the endpoint must answer as anvil, or another port is tried.
        for _ in 0..5 {
            let listener = match std::net::TcpListener::bind("127.0.0.1:0") {
                Ok(l) => l,
                Err(e) => return unavailable(format!("no loopback port: {e}")),
            };
            let port = listener.local_addr().unwrap().port();
            drop(listener);
            let child = match Command::new("anvil")
                .args(["--port", &port.to_string(), "--silent"])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()
            {
                Ok(child) => child,
                Err(e) => return unavailable(format!("anvil: {e}")),
            };
            let guard = Anvil(child);
            let url = format!("http://127.0.0.1:{port}");
            let probe = eth::provider(&url).unwrap();
            let mut version = None;
            for _ in 0..100 {
                if let Ok(v) = probe.get_client_version().await {
                    version = Some(v);
                    break;
                }
                tokio::time::sleep(Duration::from_millis(50)).await;
            }
            if version.is_some_and(|v| v.to_lowercase().contains("anvil")) {
                return Some((guard, url));
            }
        }
        panic!("anvil did not start on a port of its own in five tries");
    }

    /// An independent review's L1: a real-node test whose anvil does not start fails with what to do; it is skipped only
    /// on the explicit opt-out.
    #[test]
    fn a_missing_anvil_fails_the_real_node_tests_unless_they_are_skipped_explicitly() {
        let missing = anvil_unavailable("the replacement test", "anvil: No such file or directory", false);
        assert!(
            missing.as_ref().is_err_and(|e| e.contains("FERRATA_SKIP_ANVIL_TESTS=1") && e.contains("foundry")),
            "a missing anvil passed the test: {missing:?}"
        );
        assert_eq!(anvil_unavailable("the replacement test", "anvil: No such file or directory", true), Ok(()));
    }

    /// C-7 on an actual node: a pending transaction is left alone before --replace-after, an
    /// insufficient ceiling refuses to move the hash, and an allowed replacement keeps nonce and input.
    #[tokio::test]
    async fn pending_transaction_is_replaced_only_after_its_timeout_and_below_the_cap() {
        use alloy::{consensus::Transaction as _, signers::local::PrivateKeySigner};
        let Some((_anvil, url)) = start_anvil("the pending replacement test").await else { return };
        let signer = PrivateKeySigner::random();
        let me = signer.address();
        let p = eth::signing_provider(&url, signer).unwrap();
        let plain = eth::provider(&url).unwrap();
        let chain_id = plain.get_chain_id().await.unwrap();
        let _: () = plain
            .raw_request("anvil_setBalance".into(), (me, alloy::primitives::U256::from(10u128.pow(19))))
            .await
            .unwrap();
        let _: serde_json::Value = plain.raw_request("evm_setAutomine".into(), (false,)).await.unwrap();
        let vault = Address::with_last_byte(0x42);
        let input = Bytes::from_static(&[1, 2, 3, 4]);
        let old_max = 8_000_000_000u128;
        let old_priority = 1_000_000_000u128;
        let pending = p
            .send_transaction(
                TransactionRequest::default()
                    .with_from(me)
                    .with_to(vault)
                    .with_input(input.clone())
                    .with_nonce(0)
                    .with_gas_limit(50_000)
                    .with_max_fee_per_gas(old_max)
                    .with_max_priority_fee_per_gas(old_priority),
            )
            .await
            .unwrap();
        let old_hash = *pending.tx_hash();
        let dir = std::env::temp_dir().join(format!("ferrata-relayerd-replacement-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let inbox = dir.join("inbox");
        std::fs::create_dir_all(&inbox).unwrap();
        let f = Inflight {
            key: "test:pending".into(),
            label: "test".into(),
            job: None,
            input: input.clone(),
            gas: Some(50_000),
            nonce: 0,
            hash: Some(old_hash),
            at: unix_now(),
            from_block: 0,
            via: None,
            request: None,
            max_fee_per_gas: Some(old_max),
            max_priority_fee_per_gas: Some(old_priority),
            // A fee that does not pay for the bump (an independent review's M-2): the bump is sent all the same,
            // within the ceiling, and said to be at a loss, rather than wedging the relayer.
            fee_wei: Some(U256::from(1u64)),
        };
        f.save(&dir).unwrap();
        let lines = Arc::new(std::sync::Mutex::new(Vec::<Value>::new()));
        let captured = lines.clone();
        let sink: Sink = Arc::new(move |v| captured.lock().unwrap().push(v));
        let mut d = Daemon {
            p: p.clone(),
            r: Relayer { vault, me, accept_unpaid: false },
            state: dir.clone(),
            from_block: 0,
            zone: None,
            gasdrop_image_id: None,
            lez_me: None,
            drop_amount: 0,
            drop_wait: 0,
            drop_max_sends: 0,
            tokens: Default::default(),
            rule_b: false,
            gas_drops_only: false,
            max_job_age: 0,
            wrap_command: None,
            r0vm: None,
            prover: None,
            echo_seen: None,
            receipt_timeout: 5,
            confirmations: 1,
            chain_id,
            replace_after: 3600,
            max_fee_per_gas: old_max,
            import_wait: 0,
            max_gas: 600_000,
            profit_margin_bps: Some(1_000),
            token_rates: Default::default(),
            fence: Fence::default(),
            at: None,
            import_roots: false,
            import_every: 0,
            import_done: None,
            logos: None,
            sink,
        };
        assert!(!d.resolve_inflight(&inbox).await.unwrap(), "the configured wait has not elapsed");
        assert_eq!(Inflight::load(&dir).unwrap().unwrap().hash, Some(old_hash));
        d.replace_after = 0;
        let refused = d.resolve_inflight(&inbox).await.expect_err("the fee ceiling must stop the replacement");
        assert!(refused.to_string().contains("fee ceiling"), "{refused:#}");
        assert_eq!(Inflight::load(&dir).unwrap().unwrap().hash, Some(old_hash));
        d.max_fee_per_gas = 100_000_000_000;
        let miner = plain.clone();
        tokio::spawn(async move {
            tokio::time::sleep(Duration::from_millis(300)).await;
            let _: serde_json::Value = miner.raw_request("evm_setAutomine".into(), (true,)).await.unwrap();
            let _: serde_json::Value = miner.raw_request("evm_mine".into(), ()).await.unwrap();
        });
        assert!(d.resolve_inflight(&inbox).await.unwrap());
        let new_hash = lines.lock().unwrap().iter().find(|v| v["event"] == "inflight-replaced").unwrap()["hash"]
            .as_str()
            .unwrap()
            .parse::<B256>()
            .unwrap();
        assert_ne!(new_hash, old_hash);
        let replacement = plain.get_transaction_by_hash(new_hash).await.unwrap().unwrap();
        assert_eq!(replacement.nonce(), 0, "the duty kept its nonce");
        assert_eq!(replacement.input(), &input, "the duty kept its calldata");
        assert_eq!(replacement.to(), Some(vault));
        assert_eq!(alloy::consensus::Transaction::max_fee_per_gas(&replacement), old_max * 9 / 8);
        assert_eq!(replacement.max_priority_fee_per_gas(), Some(old_priority * 9 / 8));
        assert!(Inflight::load(&dir).unwrap().is_none());
        let replaced = lines.lock().unwrap().iter().find(|v| v["event"] == "inflight-replaced").cloned().unwrap();
        assert!(replaced["atALoss"].as_str().is_some_and(|r| r.contains("not profitable")), "{replaced}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// An independent review's M1 on an actual node: a release mined but not --confirmations deep is not booked (the
    /// send ends with its record in flight and its job in the inbox, and the next round waits); a reorganisation that
    /// removes it keeps the record, which the next round finds lost and sends again with its nonce; the job is booked
    /// once that transaction is deep enough: one transaction of the relayer's on the chain, the job in done/.
    #[tokio::test]
    async fn a_release_is_booked_only_once_deep_and_one_reorganised_away_is_sent_again() {
        use alloy::signers::local::PrivateKeySigner;
        let Some((_anvil, url)) = start_anvil("the reorganisation test").await else { return };
        let signer = PrivateKeySigner::random();
        let me = signer.address();
        let plain = eth::provider(&url).unwrap();
        let chain_id = plain.get_chain_id().await.unwrap();
        let _: () = plain.raw_request("anvil_setBalance".into(), (me, U256::from(10u128.pow(19)))).await.unwrap();
        let dir = std::env::temp_dir().join(format!("ferrata-relayerd-reorg-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let inbox = dir.join("inbox");
        std::fs::create_dir_all(&inbox).unwrap();
        std::fs::write(inbox.join("job-1.json"), b"{}").unwrap();
        let lines = Arc::new(Mutex::new(Vec::<Value>::new()));
        let captured = lines.clone();
        let rpc = Rpc::new(0, 0).await; // only for daemon()'s fields; the provider is anvil's
        let mut d = daemon(&rpc, "reorg", 1_000_000);
        d.p = eth::signing_provider(&url, signer).unwrap();
        d.r = Relayer { vault: Address::with_last_byte(0x42), me, accept_unpaid: false };
        d.state = dir.clone();
        d.chain_id = chain_id;
        d.profit_margin_bps = None;
        d.receipt_timeout = 3;
        d.confirmations = 3;
        d.sink = Arc::new(move |v| captured.lock().unwrap().push(v));
        // Mined at once (automine), one block deep; no later block comes.
        let input = Bytes::from_static(&[0xfe, 0x01]);
        let first = d.send(input.clone(), "release", "release:0x01", Some("job-1.json"), None).await;
        let error = first.expect_err("a release one block deep was booked (its job would go to done/)");
        let reason = format!("{error:#}");
        assert!(reason.contains("of --confirmations 3 deep") && relayer::temporary(&reason), "{reason}");
        let hash = Inflight::load(&dir).unwrap().and_then(|f| f.hash).expect("kept in flight with its hash");
        assert!(plain.get_transaction_receipt(hash).await.unwrap().is_some(), "it was mined");
        assert!(!d.resolve_inflight(&inbox).await.unwrap(), "the next round waits for it to be deep enough");
        assert!(lines.lock().unwrap().iter().any(|v| v["event"] == "inflight-confirming"));
        assert!(inbox.join("job-1.json").exists() && !dir.join("done").join("job-1.json").exists());
        // A reorganisation replaces its block with one without it (the chain as high as before).
        let _: Value = plain.raw_request("anvil_reorg".into(), (1u64, Vec::<Value>::new())).await.unwrap();
        assert!(plain.get_transaction_receipt(hash).await.unwrap().is_none(), "reorganised away");
        // The next round: not mined, unknown, its nonce unspent: lost, sent again with its nonce, booked once deep.
        d.receipt_timeout = 8;
        let miner = plain.clone();
        tokio::spawn(async move {
            tokio::time::sleep(Duration::from_millis(1_000)).await;
            for _ in 0..2 {
                let _: serde_json::Value = miner.raw_request("evm_mine".into(), ()).await.unwrap();
            }
        });
        assert!(d.resolve_inflight(&inbox).await.unwrap(), "the record is resolved");
        assert!(Inflight::load(&dir).unwrap().is_none());
        assert!(dir.join("done").join("job-1.json").exists() && !inbox.join("job-1.json").exists(), "booked once");
        let seen = lines.lock().unwrap().clone();
        for event in ["inflight-lost", "inflight-resent", "job-done"] {
            assert!(seen.iter().any(|v| v["event"] == event), "no {event} line: {seen:?}");
        }
        assert_eq!(plain.get_transaction_count(me).await.unwrap(), 1, "one transaction of the relayer's on the chain");
        let _ = std::fs::remove_dir_all(&dir);
    }

    const HASH: &str = "0x1111111111111111111111111111111111111111111111111111111111111111";

    #[derive(Clone)]
    struct RpcState {
        estimate: u64,
        gas_price: u128,
        sent: std::sync::Arc<Mutex<Vec<Value>>>,
        calls: std::sync::Arc<Mutex<Vec<String>>>,
        /// `eth_chainId`'s answers in order; once used up, `chain_id`.
        chain_ids: std::sync::Arc<Mutex<std::collections::VecDeque<u64>>>,
        chain_id: std::sync::Arc<std::sync::atomic::AtomicU64>,
        /// Every signed transaction `eth_sendRawTransaction` was given.
        raw: std::sync::Arc<Mutex<Vec<alloy::consensus::TxEnvelope>>>,
        /// `eth_getTransactionReceipt` answers null (a transaction the node lost).
        no_receipt: std::sync::Arc<std::sync::atomic::AtomicBool>,
        /// Methods whose requests are accepted and never answered (the connection held open).
        held: std::sync::Arc<Mutex<std::collections::BTreeSet<String>>>,
        /// Every eth_getLogs range asked (fromBlock, toBlock); one over 10,000 blocks is refused, as many endpoints do.
        log_ranges: std::sync::Arc<Mutex<Vec<(u64, u64)>>>,
        /// `eth_call`'s answers by calldata (hex); any other call answers `0x`.
        views: std::sync::Arc<Mutex<std::collections::BTreeMap<String, String>>>,
        /// The devnet's zone on the same endpoint (`lez::DevnetZone`): the calls sent to it, and how many of them its
        /// blocks show.
        zone: std::sync::Arc<Mutex<(Vec<Value>, usize)>>,
    }

    struct Rpc {
        url: String,
        state: RpcState,
        task: tokio::task::JoinHandle<()>,
    }

    impl RpcState {
        fn answer(&self, request: &Value) -> Value {
            let method = request["method"].as_str().unwrap_or_default();
            self.calls.lock().unwrap().push(method.to_string());
            let result = match method {
                "eth_chainId" => {
                    let next = self.chain_ids.lock().unwrap().pop_front();
                    json!(format!("0x{:x}", next.unwrap_or_else(|| self.chain_id.load(std::sync::atomic::Ordering::SeqCst))))
                }
                "eth_feeHistory" => json!({
                    "oldestBlock": "0x1",
                    "baseFeePerGas": [format!("0x{:x}", self.gas_price), format!("0x{:x}", self.gas_price)],
                    "gasUsedRatio": [0.5],
                    "reward": [[format!("0x{:x}", 1_000_000u64)]]
                }),
                "eth_blockNumber" => json!("0x1"),
                "web3_clientVersion" => json!("Geth/v1.15.0-stand-in"),
                "eth_getLogs" => {
                    let block = |k: &str| {
                        u64::from_str_radix(request["params"][0][k].as_str().unwrap_or("0x0").trim_start_matches("0x"), 16)
                            .unwrap_or_default()
                    };
                    let (from, to) = (block("fromBlock"), block("toBlock"));
                    self.log_ranges.lock().unwrap().push((from, to));
                    if to.saturating_sub(from) >= 10_000 {
                        return json!({ "jsonrpc": "2.0", "id": request["id"],
                                       "error": { "code": -32005, "message": "query exceeds max block range 10000" } });
                    }
                    json!([])
                }
                "eth_getTransactionByHash" => Value::Null,
                "eth_sendRawTransaction" => {
                    use alloy::eips::eip2718::Decodable2718 as _;
                    let hex = request["params"][0].as_str().unwrap_or_default();
                    let bytes = alloy::primitives::hex::decode(hex).unwrap_or_default();
                    let tx = alloy::consensus::TxEnvelope::decode_2718(&mut bytes.as_slice()).expect("a signed transaction");
                    self.raw.lock().unwrap().push(tx);
                    json!(HASH)
                }
                "eth_call" => {
                    let tx = &request["params"][0];
                    let data = tx["input"].as_str().or(tx["data"].as_str()).unwrap_or_default().to_lowercase();
                    json!(self.views.lock().unwrap().get(&data).map_or("0x", String::as_str))
                }
                "zone.applied" => {
                    let zone = self.zone.lock().unwrap();
                    return json!({ "ok": true, "result": { "applied": &zone.0[..zone.1], "touched": [] } });
                }
                "module.submit" => {
                    let p = &request["params"];
                    let to = &p["accounts"][p["root_index"].as_u64().unwrap_or_default() as usize];
                    self.zone.lock().unwrap().0.push(
                        json!({ "account": to["account"], "program": to["program"], "message": p["message"] }),
                    );
                    return json!({ "ok": true, "result": { "settled": true, "block": 7 } });
                }
                "eth_estimateGas" => json!(format!("0x{:x}", self.estimate)),
                "eth_gasPrice" => json!(format!("0x{:x}", self.gas_price)),
                "eth_getTransactionCount" => json!("0x0"),
                "eth_sendTransaction" => {
                    self.sent.lock().unwrap().push(request["params"][0].clone());
                    json!(HASH)
                }
                "eth_getTransactionReceipt" if self.no_receipt.load(std::sync::atomic::Ordering::SeqCst) => Value::Null,
                "eth_getTransactionReceipt" => json!({
                    "transactionHash": HASH,
                    "transactionIndex": "0x0",
                    "blockHash": HASH,
                    "blockNumber": "0x1",
                    "from": Address::repeat_byte(1),
                    "to": Address::repeat_byte(2),
                    "cumulativeGasUsed": json!(format!("0x{:x}", self.estimate)),
                    "gasUsed": json!(format!("0x{:x}", self.estimate)),
                    "contractAddress": Value::Null,
                    "logs": [],
                    "logsBloom": format!("0x{}", "00".repeat(256)),
                    "status": "0x1",
                    "effectiveGasPrice": json!(format!("0x{:x}", self.gas_price)),
                    "type": "0x0"
                }),
                _ => {
                    return json!({ "jsonrpc": "2.0", "id": request["id"], "error": { "code": -32601, "message": method } })
                }
            };
            json!({ "jsonrpc": "2.0", "id": request["id"], "result": result })
        }
    }

    impl Rpc {
        async fn new(estimate: u64, gas_price: u128) -> Self {
            let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
            let url = format!("http://{}", listener.local_addr().unwrap());
            let state = RpcState {
                estimate,
                gas_price,
                sent: std::sync::Arc::new(Mutex::new(Vec::new())),
                calls: std::sync::Arc::new(Mutex::new(Vec::new())),
                chain_ids: Default::default(),
                chain_id: std::sync::Arc::new(std::sync::atomic::AtomicU64::new(31_337)),
                raw: Default::default(),
                no_receipt: Default::default(),
                held: Default::default(),
                log_ranges: Default::default(),
                views: Default::default(),
                zone: Default::default(),
            };
            let server = state.clone();
            let task = tokio::spawn(async move {
                loop {
                    let Ok((mut stream, _)) = listener.accept().await else { break };
                    let state = server.clone();
                    tokio::spawn(async move {
                        let mut bytes = Vec::new();
                        let mut chunk = [0u8; 4096];
                        let body_start;
                        loop {
                            let Ok(n) = stream.read(&mut chunk).await else { return };
                            if n == 0 {
                                return;
                            }
                            bytes.extend_from_slice(&chunk[..n]);
                            if let Some(at) = bytes.windows(4).position(|w| w == b"\r\n\r\n") {
                                body_start = at + 4;
                                break;
                            }
                        }
                        let headers = String::from_utf8_lossy(&bytes[..body_start]);
                        let length = headers
                            .lines()
                            .find_map(|l| {
                                l.to_ascii_lowercase()
                                    .strip_prefix("content-length:")
                                    .map(str::trim)
                                    .map(str::to_string)
                            })
                            .and_then(|n| n.parse::<usize>().ok())
                            .unwrap_or(0);
                        while bytes.len() < body_start + length {
                            let Ok(n) = stream.read(&mut chunk).await else { return };
                            if n == 0 {
                                return;
                            }
                            bytes.extend_from_slice(&chunk[..n]);
                        }
                        let Ok(request) = serde_json::from_slice::<Value>(&bytes[body_start..body_start + length])
                        else {
                            return;
                        };
                        let method = request["method"].as_str().unwrap_or_default().to_string();
                        if state.held.lock().unwrap().contains(&method) {
                            state.calls.lock().unwrap().push(method);
                            // Accepted, never answered: the connection stays open with nothing coming back.
                            std::future::pending::<()>().await;
                        }
                        let answer = serde_json::to_vec(&state.answer(&request)).unwrap();
                        let head = format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", answer.len());
                        let _ = stream.write_all(head.as_bytes()).await;
                        let _ = stream.write_all(&answer).await;
                    });
                }
            });
            Self { url, state, task }
        }

        fn broadcast_count(&self) -> usize {
            self.state.sent.lock().unwrap().len()
        }

        /// What the vault answers to `call` from now on.
        fn view<C: SolCall>(&self, call: C, returns: Vec<u8>) {
            let hex = |b: &[u8]| alloy::primitives::hex::encode_prefixed(b);
            self.state.views.lock().unwrap().insert(hex(&call.abi_encode()), hex(&returns));
        }

        /// The vault's beacons: (timestamp, nonce).
        fn beacons(&self, list: &[(u64, B256)]) {
            use alloy::sol_types::SolValue as _;
            self.view(IRelayVault::beaconCountCall {}, U256::from(list.len()).abi_encode());
            for (i, (at, nonce)) in list.iter().enumerate() {
                self.view(IRelayVault::beaconsCall { index: U256::from(i) }, (U256::from(*at), *nonce).abi_encode());
            }
        }
    }

    impl Drop for Rpc {
        fn drop(&mut self) {
            self.task.abort();
        }
    }

    fn daemon(rpc: &Rpc, name: &str, max_gas: u64) -> Daemon {
        let state = std::env::temp_dir().join(format!("ferrata-relayerd-tests-{}", std::process::id())).join(name);
        let _ = std::fs::remove_dir_all(&state);
        std::fs::create_dir_all(&state).unwrap();
        let p = ProviderBuilder::new().disable_recommended_fillers().connect_http(rpc.url.parse().unwrap()).erased();
        Daemon {
            p,
            r: Relayer { vault: Address::repeat_byte(2), me: Address::repeat_byte(1), accept_unpaid: false },
            state,
            from_block: 0,
            zone: None,
            gasdrop_image_id: None,
            lez_me: None,
            drop_amount: 0,
            drop_wait: 1,
            drop_max_sends: 1,
            tokens: Default::default(),
            rule_b: true,
            gas_drops_only: false,
            max_job_age: 60,
            wrap_command: None,
            r0vm: None,
            prover: None,
            echo_seen: None,
            receipt_timeout: 2,
            confirmations: 1,
            chain_id: 31_337,
            replace_after: 180,
            max_fee_per_gas: 100_000_000_000,
            import_wait: 60,
            max_gas,
            profit_margin_bps: Some(1_000),
            token_rates: Default::default(),
            fence: Fence::default(),
            at: None,
            import_roots: false,
            import_every: 3_600,
            import_done: None,
            logos: None,
            sink: Arc::new(|_| {}),
        }
    }

    /// A candidate of the vault's, submitted at 1,000 with delta 500, t = 3 and turns of 100 s (over at 1,700), and the
    /// view a round reads.
    fn rule_a_candidate(rpc: &Rpc) -> (IRelayVault::Checkpoint, relayer::VaultView) {
        use alloy::sol_types::SolValue as _;
        let c = IRelayVault::Checkpoint {
            nMin: 4,
            tMin: 3,
            parentState: B256::repeat_byte(1),
            newState: B256::repeat_byte(2),
            burnRoot: B256::repeat_byte(3),
            burnCount: 5,
            importedLeafCount: 6,
            sunset: false,
            echoNonce: B256::ZERO,
            tipId: 7,
            tipHash: B256::repeat_byte(8),
            n: 4,
            t: 3,
        };
        let v = relayer::VaultView {
            chain_id: 31_337,
            cid: B256::repeat_byte(9),
            final_state: c.parentState,
            now: 2_000,
            block: Some(1),
        };
        let digest = B256::from(ferrata_bridge_core::sha256(&relayer::checkpoint_journal(
            v.chain_id,
            Address::repeat_byte(2),
            v.cid,
            &c,
        )));
        rpc.view(
            IRelayVault::candidatesCall { newState: c.newState },
            (digest, c.tipHash, c.tipId, c.t, U256::from(1_000), 500u32, 0u64, Address::ZERO).abi_encode(),
        );
        rpc.view(IRelayVault::turnSecondsCall {}, U256::from(100).abi_encode());
        (c, v)
    }

    /// Rule (A) after a candidate's wait (RFP-022 U.1, R.06): the relayer records the beacon, sends its `Echo` on LEZ,
    /// and asks the collector for the second proof, one step a round. A beacon from before the wait's end does not
    /// count; an `Echo` out is waited for, sent again only after `--import-wait`; one in a block is enough, whoever sent
    /// it. Without a checkpoint program, a zone or a LEZ account it says so and sends nothing.
    #[tokio::test]
    async fn rule_a_records_the_beacon_sends_its_echo_then_asks_for_the_second_proof() -> Result<()> {
        let rpc = Rpc::new(100_000, 1_000_000_000).await;
        let mut d = daemon(&rpc, "rule-a", 600_000);
        d.rule_b = false;
        let lines = Arc::new(Mutex::new(Vec::<Value>::new()));
        let seen = lines.clone();
        d.sink = Arc::new(move |v| seen.lock().unwrap().push(v.clone()));
        let last = || lines.lock().unwrap().last().map(|v| v["event"].as_str().unwrap_or_default().to_string());
        let (c, v) = rule_a_candidate(&rpc);
        let ready_at = relayer::candidate_ready_at(1_000, 500, 3, 100);
        assert_eq!(ready_at, 1_700);
        rpc.beacons(&[(1_699, B256::repeat_byte(0xa0))]);

        let missing = d.rule_a(&c, ready_at, &v).await.unwrap_err().to_string();
        assert!(missing.contains("--checkpoint-program") && missing.contains("--lez-account"), "{missing}");
        assert_eq!(rpc.broadcast_count(), 0);

        d.prover = Some(crate::prover::tests::Stub::new("rule-a-daemon").prover());
        d.lez_me = Some([0x44; 32]);
        let program = ferrata_wallet::AccountId::new([0x55; 32]);
        let ctx = lez::Context { program, cid: v.cid.0, chain_id: v.chain_id, vault: [2; 20] };
        d.zone = Some((Zone::Devnet(lez::DevnetZone::new(&rpc.url)?), ctx));

        // The only beacon is a second too old: a new one is recorded.
        assert!(!d.rule_a(&c, ready_at, &v).await?);
        assert_eq!(last().as_deref(), Some("beacon-recorded"));
        assert_eq!(rpc.broadcast_count(), 1);
        let sent = rpc.state.sent.lock().unwrap()[0]["input"].as_str().unwrap_or_default().to_string();
        assert_eq!(sent, alloy::primitives::hex::encode_prefixed(IRelayVault::recordBeaconCall {}.abi_encode()));
        assert!(Inflight::load(&d.state)?.is_none(), "the beacon's record is cleared");

        // Two beacons from after the wait: the first of them is the one.
        let (nonce, later) = (B256::repeat_byte(0xa1), B256::repeat_byte(0xa2));
        rpc.beacons(&[(1_699, B256::repeat_byte(0xa0)), (1_700, nonce), (1_900, later)]);
        assert_eq!(d.r.beacon_after(&d.p, ready_at, None).await?, Some((1, nonce)));

        // Its Echo goes out once, and is waited for.
        assert!(!d.rule_a(&c, ready_at, &v).await?);
        assert_eq!(last().as_deref(), Some("echo-sent"));
        assert!(!d.rule_a(&c, ready_at, &v).await?);
        assert_eq!(last().as_deref(), Some("echo-pending"));
        let calls = rpc.state.zone.lock().unwrap().0.clone();
        assert_eq!(calls.len(), 1, "{calls:?}");
        assert_eq!(calls[0]["message"], format!("0x03{}", "a1".repeat(32)), "BridgeMessage::Echo of the beacon's nonce");
        assert!(!d.state.join(NEEDS_FINALIZATION).exists());

        // Lost on the way: sent again after --import-wait.
        d.import_wait = 0;
        assert!(!d.rule_a(&c, ready_at, &v).await?);
        assert_eq!(rpc.state.zone.lock().unwrap().0.len(), 2);

        // In a block: the collector is asked, for this candidate and this beacon.
        rpc.state.zone.lock().unwrap().1 = 1;
        assert!(d.rule_a(&c, ready_at, &v).await?);
        let ask: Value = serde_json::from_slice(&std::fs::read(d.state.join(NEEDS_FINALIZATION))?)?;
        assert_eq!((ask["beaconIndex"].as_u64(), &ask["nonce"], &ask["newState"]), (Some(1), &json!(nonce), &json!(c.newState)));
        assert!(!d.state.join("echo-inflight.json").exists());
        assert_eq!(rpc.broadcast_count(), 1, "one Ethereum transaction in all");
        // Seen once, the zone is not read for it again.
        let reads = || rpc.state.calls.lock().unwrap().iter().filter(|m| *m == "zone.applied").count();
        let before = reads();
        assert!(d.rule_a(&c, ready_at, &v).await?);
        assert_eq!(reads(), before);
        Ok(())
    }

    /// The second proof's job is checked against the vault before anything is proven: every check of the vault's
    /// `finalize` but the seal's.
    #[tokio::test]
    async fn a_finalisation_the_vault_would_refuse_is_never_proven() -> Result<()> {
        let rpc = Rpc::new(100_000, 1_000_000_000).await;
        let mut d = daemon(&rpc, "finalisation", 600_000);
        d.rule_b = false;
        let (c, v) = rule_a_candidate(&rpc);
        let (early, nonce) = (B256::repeat_byte(0xa0), B256::repeat_byte(0xa1));
        rpc.beacons(&[(1_699, early), (1_700, nonce)]);
        let journal = |echo: B256, change: fn(&mut IRelayVault::Checkpoint)| {
            let mut c = IRelayVault::Checkpoint { echoNonce: echo, ..c.clone() };
            change(&mut c);
            relayer::checkpoint_journal(v.chain_id, Address::repeat_byte(2), v.cid, &c)
        };
        let same: fn(&mut IRelayVault::Checkpoint) = |_| {};
        let call = d.plan_checkpoint(&v, &journal(nonce, same), Some(1), Bytes::from_static(&[1, 2])).await?;
        let sent = IRelayVault::finalizeCall::abi_decode(&call)?;
        assert_eq!((sent.beaconIndex, sent.c.echoNonce, sent.seal.as_ref()), (U256::from(1), nonce, [1u8, 2].as_slice()));

        for (what, bytes, index) in [
            ("echoes no beacon", journal(B256::ZERO, same), 1),
            ("does not echo beacon 1", journal(early, same), 1),
            ("before the candidate's wait was over (1700)", journal(early, same), 0),
            ("the vault has 2 beacons, none numbered 2", journal(nonce, same), 2),
            ("has another journal", journal(nonce, |c| c.burnCount += 1), 1),
            ("is already final", journal(nonce, |c| c.newState = c.parentState), 1),
            ("(stale)", journal(nonce, |c| c.parentState = B256::repeat_byte(7)), 1),
        ] {
            let e = format!("{:#}", d.plan_checkpoint(&v, &bytes, Some(index), Bytes::new()).await.unwrap_err());
            assert!(e.contains(what), "{what}: {e}");
            assert!(!relayer::temporary(&e), "a final refusal: {e}");
        }
        let gone = journal(nonce, |c| c.newState = B256::repeat_byte(6));
        rpc.view(IRelayVault::candidatesCall { newState: B256::repeat_byte(6) }, vec![0; 256]);
        let e = format!("{:#}", d.plan_checkpoint(&v, &gone, Some(1), Bytes::new()).await.unwrap_err());
        assert!(e.contains("is not a candidate"), "{e}");
        d.rule_b = true;
        let e = format!("{:#}", d.plan_checkpoint(&v, &journal(nonce, same), Some(1), Bytes::new()).await.unwrap_err());
        assert!(e.contains("this vault runs rule (B)"), "{e}");
        Ok(())
    }

    /// An independent review of the relayer's fixes: a job older than --max-job-age whose release went out and is not
    /// yet resolved (here: mined but not --confirmations deep within --receipt-timeout) was moved to refused/ and its
    /// record cleared, so the release was booked nowhere (and, reorganised away, never sent again). It now stays in the
    /// inbox with its record; a job with no transaction out is still refused at that age.
    #[tokio::test]
    async fn an_aged_job_whose_transaction_is_out_keeps_its_record_and_its_place() -> Result<()> {
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let d = daemon(&rpc, "aged-in-flight", 600_000);
        let inbox = d.state.join("inbox");
        std::fs::create_dir_all(&inbox)?;
        let job = inbox.join("0001-release.json");
        std::fs::write(&job, b"{}")?;
        let old = std::time::SystemTime::now() - Duration::from_secs(d.max_job_age + 3_600);
        std::fs::File::options().write(true).open(&job)?.set_modified(old)?;
        let record = Inflight {
            key: "release:aged".into(),
            label: "release".into(),
            job: Some("0001-release.json".into()),
            input: Bytes::from_static(&[1, 2, 3, 4]),
            gas: Some(574_242),
            nonce: 0,
            hash: Some(B256::repeat_byte(0x11)),
            at: 0,
            from_block: 0,
            via: None,
            request: None,
            max_fee_per_gas: None,
            max_priority_fee_per_gas: None,
            fee_wei: None,
        };
        record.save(&d.state)?;
        let waiting = anyhow!("0x11.. mined (block 5) but 1 of --confirmations 3 deep after 2 s: kept in flight");
        d.settle_job(&job, Err(waiting))?;
        assert!(job.exists(), "an aged job whose transaction is out left the inbox");
        assert!(Inflight::load(&d.state)?.is_some(), "its record was cleared before it was resolved");

        // With no transaction of its own out, an aged job is refused as before.
        Inflight::clear(&d.state)?;
        d.settle_job(&job, Err(anyhow!("a root not final yet")))?;
        assert!(!job.exists() && d.state.join("refused/0001-release.json").exists());
        Ok(())
    }

    /// An independent review of the relayer's fixes: the recovery's look for a finalisation event was one eth_getLogs from
    /// the record's block to the head; after a long outage that range exceeds an endpoint's limit (or --rpc-timeout) at
    /// every attempt, and every duty behind the record stopped. It now reads LOG_CHUNK blocks at a time.
    #[tokio::test]
    async fn a_finalisation_is_looked_for_in_bounded_ranges() -> Result<()> {
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let d = daemon(&rpc, "chunked-logs", 600_000);
        let f = Inflight {
            key: format!("finalizeAttested:{}", B256::repeat_byte(7)),
            label: "finalizeAttested".into(),
            job: None,
            input: Bytes::new(),
            gas: None,
            nonce: 0,
            hash: None,
            at: 0,
            from_block: 0,
            via: None,
            request: None,
            max_fee_per_gas: None,
            max_priority_fee_per_gas: None,
            fee_wei: None,
        };
        assert!(!d.effect_done(&f, Some(25_000)).await?, "no finalisation event was served");
        let ranges = rpc.state.log_ranges.lock().unwrap().clone();
        assert_eq!(ranges, vec![(0, 9_999), (10_000, 19_999), (20_000, 25_000)]);
        Ok(())
    }

    /// The same review: --confirmations' default read one client-version answer, and one transient failure of it chose
    /// 3 on anvil, whose automine makes no block without a transaction: the first release waited for good. The probe is
    /// retried; with no answer, anvil's chain id (31337) means 1 and any other chain 3; a client that answers it is not
    /// anvil gets 3 whatever its chain id.
    #[tokio::test]
    async fn the_confirmations_default_is_one_on_anvil_whatever_its_probe_does() -> Result<()> {
        let (url, _silent) = silent_endpoint().await;
        let p = eth::provider_with_timeout(&url, Duration::from_millis(300))?;
        assert_eq!(default_confirmations(&p, 31_337).await, 1, "anvil's chain id with a probe that never answers");
        assert_eq!(default_confirmations(&p, 11_155_111).await, DEFAULT_CONFIRMATIONS, "a live chain, no answer");
        // A client that answers it is not anvil gets the live default, even on chain id 31337 (a review of this default).
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let q = eth::provider_with_timeout(&rpc.url, Duration::from_secs(5))?;
        assert_eq!(default_confirmations(&q, 31_337).await, DEFAULT_CONFIRMATIONS, "a non-anvil client on 31337");
        Ok(())
    }

    async fn release(d: &mut Daemon, fee: u64) -> Result<(TransactionReceipt, crate::logos_send::Via)> {
        d.send(Bytes::from_static(&[1, 2, 3, 4]), "release", "release:test", None, Some(U256::from(fee))).await
    }

    #[tokio::test]
    async fn relayerd_refuses_an_over_ceiling_estimate_before_broadcast() -> Result<()> {
        let rpc = Rpc::new(3_000_000, 1_000_000_000).await;
        let mut d = daemon(&rpc, "over-ceiling", 600_000);
        let error = release(&mut d, 1_000_000_000_000_000).await.unwrap_err();
        let reason = format!("{error:#}");
        assert!(reason.contains("gas ceiling exceeded"), "{reason}");
        assert!(!relayer::temporary(&reason), "a call that needs more gas than the ceiling is refused, not retried");
        assert!(reason.contains("estimate 3000000"), "{reason}");
        assert_eq!(rpc.broadcast_count(), 0, "an over-ceiling release must never be broadcast");
        Ok(())
    }

    #[tokio::test]
    async fn relayerd_refuses_an_unprofitable_release_before_broadcast() -> Result<()> {
        let rpc = Rpc::new(400_000, 1_000_000_000).await;
        let mut d = daemon(&rpc, "unprofitable", 600_000);
        let error = release(&mut d, 1_000_000_000_000).await.unwrap_err();
        let reason = format!("{error:#}");
        assert!(reason.contains("not profitable at the current gas price"), "{reason}");
        // A second reviewer's M-3: a price is not a final refusal; the job waits in the inbox (until --max-job-age)
        // while an over-ceiling gas estimate stays one.
        assert!(relayer::temporary(&reason), "a temporary gas price must not refuse a valid release for good");
        // 540,000 gas at maxFeePerGas 2 x 1 gwei + 0.001 gwei, plus 10%.
        assert!(reason.contains("needs a relay fee of at least 1188594000000000 wei"), "{reason}");
        assert!(reason.contains("release pays 1000000000000 wei"), "{reason}");
        assert_eq!(rpc.broadcast_count(), 0, "an unprofitable release must never be broadcast");
        Ok(())
    }

    #[tokio::test]
    async fn relayerd_sends_a_profitable_release_with_the_bounded_limit() -> Result<()> {
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let mut d = daemon(&rpc, "normal-release", 600_000);
        let receipt = rpc.state.answer(&json!({ "id": 1, "method": "eth_getTransactionReceipt", "params": [HASH] }));
        let _: TransactionReceipt = serde_json::from_value(receipt["result"].clone())?;
        release(&mut d, 10_000_000_000_000_000).await?;
        assert_eq!(rpc.broadcast_count(), 1);
        assert!(rpc.state.calls.lock().unwrap().iter().any(|m| m == "eth_feeHistory"), "the fees were not estimated");
        let sent = rpc.state.sent.lock().unwrap();
        assert_eq!(sent[0]["gas"], "0x8c322"); // 426,340 x 1.30 + 20,000 = 574,242.
        assert_eq!(sent[0]["nonce"], "0x0");
        // A second reviewer's M-2: the transaction carries the fee fields the check priced (2 x 1 gwei + 0.001 gwei).
        assert_eq!(sent[0]["maxFeePerGas"], "0x7744d640");
        assert_eq!(sent[0]["maxPriorityFeePerGas"], "0xf4240");
        let f = Inflight::load(&d.state)?.expect("journaled");
        assert_eq!((f.max_fee_per_gas, f.max_priority_fee_per_gas), (Some(2_001_000_000), Some(1_000_000)));
        assert_eq!(f.fee_wei, Some(U256::from(10_000_000_000_000_000u64)));
        let recorded_gas = u64::from_str_radix(sent[0]["gas"].as_str().unwrap().trim_start_matches("0x"), 16)?;
        assert!(recorded_gas <= d.max_gas);
        assert_eq!(Inflight::load(&d.state)?.and_then(|f| f.gas), Some(recorded_gas));
        Ok(())
    }

    /// A second reviewer's M-1: a send is signed for the pinned chain, whatever an `eth_chainId` answer after the
    /// guard says. alloy's chain-id filler asks once and keeps the answer for the provider's life, so without the pin in
    /// the request the first send would be signed for the other chain and every later one too.
    #[tokio::test]
    async fn relayerd_signs_with_the_pinned_chain_id_not_a_later_answer() -> Result<()> {
        use alloy::consensus::Transaction as _;
        use alloy::signers::local::PrivateKeySigner;
        let rpc = Rpc::new(400_000, 1_000_000_000).await;
        // The two guards of the first send (Daemon::send and send_plain) see the pinned chain; every later answer is
        // chain 1 until the endpoint is "back".
        rpc.state.chain_ids.lock().unwrap().extend([31_337, 31_337]);
        rpc.state.chain_id.store(1, std::sync::atomic::Ordering::SeqCst);
        let signer = PrivateKeySigner::random();
        let mut d = daemon(&rpc, "pinned-chain", 600_000);
        d.r.me = signer.address();
        d.p = eth::signing_provider(&rpc.url, signer)?;
        release(&mut d, 10_000_000_000_000_000).await?;
        // The endpoint answers the pinned chain again: a later send must carry it too (no cached chain 1).
        rpc.state.chain_id.store(31_337, std::sync::atomic::Ordering::SeqCst);
        Inflight::clear(&d.state)?;
        d.send(Bytes::from_static(&[5, 6, 7, 8]), "release", "release:second", None, Some(U256::from(10u64.pow(16))))
            .await?;
        let raw = rpc.state.raw.lock().unwrap();
        assert_eq!(raw.len(), 2, "both sends were signed here");
        assert_eq!(raw[0].chain_id(), Some(31_337), "the first send was signed for another chain");
        assert_eq!(raw[1].chain_id(), Some(31_337), "a later send kept another chain's id");
        Ok(())
    }

    /// The same for `ferrata`'s own sends (`eth::send`: deposits, approvals, releases).
    #[tokio::test]
    async fn eth_send_signs_with_the_pinned_chain_id() -> Result<()> {
        use alloy::consensus::Transaction as _;
        use alloy::signers::local::PrivateKeySigner;
        let rpc = Rpc::new(50_000, 1_000_000_000).await;
        rpc.state.chain_ids.lock().unwrap().push_back(31_337); // eth::send's guard
        rpc.state.chain_id.store(1, std::sync::atomic::Ordering::SeqCst);
        let signer = PrivateKeySigner::random();
        let p = eth::signing_provider(&rpc.url, signer.clone())?;
        // Only the signed bytes matter here: the stand-in serves no confirmations, so the wait is cut short.
        let _ = tokio::time::timeout(
            Duration::from_secs(3),
            eth::send(&p, 31_337, signer.address(), Address::repeat_byte(2), Bytes::new(), U256::ZERO, 1),
        )
        .await;
        let raw = rpc.state.raw.lock().unwrap();
        assert_eq!(raw.len(), 1, "the send was signed");
        assert_eq!(raw[0].chain_id(), Some(31_337), "eth::send signed for the endpoint's later answer");
        Ok(())
    }

    /// A second reviewer's M-2: a price above --max-fee-per-gas sends nothing (and is not a final refusal), and a lost
    /// release is priced again before it is resent: dropped when its fee no longer covers it, resent with the priced
    /// fee fields when it does.
    #[tokio::test]
    async fn sends_are_priced_at_their_signed_max_fee_and_a_lost_release_again() -> Result<()> {
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let mut d = daemon(&rpc, "priced", 1_000_000);
        // The estimate is 2.001 gwei (twice the 1 gwei base fee, plus 0.001 gwei): a ceiling below the base fee and the
        // priority fee (1.001 gwei) waits, sending nothing, and is not a final refusal.
        d.max_fee_per_gas = 1_000_000_000;
        let error = release(&mut d, 10_000_000_000_000_000).await.unwrap_err();
        assert!(format!("{error:#}").contains("above --max-fee-per-gas"), "{error:#}");
        assert!(relayer::temporary(&format!("{error:#}")), "a price spike must not refuse the job for good");
        assert_eq!(rpc.broadcast_count(), 0);
        // A ceiling between the two is the maxFeePerGas signed (a second review of these fixes: refusing it held a
        // send a block would take).
        d.max_fee_per_gas = 1_500_000_000;
        release(&mut d, 10_000_000_000_000_000).await?;
        assert_eq!(rpc.state.sent.lock().unwrap()[0]["maxFeePerGas"], "0x59682f00", "clamped to 1.5 gwei");
        rpc.state.sent.lock().unwrap().clear();
        Inflight::clear(&d.state)?;
        d.max_fee_per_gas = 100_000_000_000;
        let lost = |fee: u64| Inflight {
            key: "release:lost".into(),
            label: "release".into(),
            job: Some("job.json".into()),
            input: Bytes::from_static(&[9]),
            gas: Some(574_242),
            nonce: 0,
            hash: None,
            at: unix_now(),
            from_block: 0,
            via: None,
            request: None,
            max_fee_per_gas: None,
            max_priority_fee_per_gas: None,
            fee_wei: Some(U256::from(fee)),
        };
        let inbox = d.state.join("inbox");
        std::fs::create_dir_all(&inbox)?;
        lost(1_000_000_000_000).save(&d.state)?;
        assert!(d.resolve_inflight(&inbox).await?, "an unpaying lost release is dropped, its job planned again");
        assert!(Inflight::load(&d.state)?.is_none());
        assert_eq!(rpc.broadcast_count(), 0, "a lost release that no longer pays is not resent");
        lost(10_000_000_000_000_000).save(&d.state)?;
        let _ = d.resolve_inflight(&inbox).await;
        let sent = rpc.state.sent.lock().unwrap();
        assert_eq!(sent.len(), 1, "a lost release that still pays is resent");
        assert_eq!((sent[0]["maxFeePerGas"].as_str(), sent[0]["gas"].as_str()), (Some("0x7744d640"), Some("0x8c322")));
        Ok(())
    }

    // A fake Logos Core for the route through tx_sender_module: every call it saw, and a broadcast for every request.
    static LOGOS_SEEN: Mutex<Vec<(String, Value)>> = Mutex::new(Vec::new());
    // The tests that read LOGOS_SEEN run one at a time.
    static LOGOS_SERIAL: Mutex<()> = Mutex::new(());

    fn logos_fake(_module: &str, method: &str, args: &Value, _t: Duration) -> std::result::Result<String, String> {
        LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).push((method.to_string(), args.clone()));
        Ok(match method {
            "send" => json!({ "ok": true, "pending": true, "requestId": "r1", "handle": "h1" }),
            "send_status" => json!({ "ok": true, "status": "broadcast", "final": true, "hashes": [HASH], "hash": HASH }),
            other => json!({ "ok": false, "error": format!("the fake answers no {other}") }),
        }
        .to_string())
    }

    /// A second reviewer's L-2: the route through `tx_sender_module` is priced too (an unpaying release asks the module
    /// nothing) and its request carries the bounded gas limit, as the module's decimal string, and the pinned chain.
    #[tokio::test]
    async fn the_logos_route_is_priced_and_its_request_carries_the_bounded_gas_limit() -> Result<()> {
        let _serial = LOGOS_SERIAL.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let mut d = daemon(&rpc, "logos-route", 600_000);
        d.logos = Some(crate::logos_send::Route {
            call: logos_fake,
            chain_id: 31_337,
            from: d.r.me,
            purpose: "Ferrata relayer",
            fallback: false,
            approval_timeout: Duration::from_secs(5),
        });
        LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clear();
        let error = release(&mut d, 1_000_000_000_000).await.unwrap_err();
        assert!(format!("{error:#}").contains("not profitable at the current gas price"), "{error:#}");
        assert!(LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).is_empty(), "the module was asked");
        let (_, via) = release(&mut d, 10_000_000_000_000_000).await?;
        assert!(matches!(via, crate::logos_send::Via::Logos { .. }), "{via:?}");
        let seen = LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clone();
        let (_, args) = seen.iter().find(|(m, _)| m == "send").expect("a send request");
        let request: Value = serde_json::from_str(args[0].as_str().expect("the request as a string"))?;
        assert_eq!(request["calls"][0]["gasLimit"], "574242", "{request}");
        assert_eq!(request["chainId"], 31_337, "{request}");
        assert_eq!(rpc.broadcast_count(), 0, "the module broadcast it, not the relayer");
        Ok(())
    }

    /// An independent review's M2: on the route through tx_sender_module the module priced and signed the fee fields
    /// itself, so neither --max-fee-per-gas nor the profitability check bound what a release cost. The request now names
    /// the fee fields the check priced (maxFeePerGas within the ceiling), which the module signs at; a lost release sent
    /// again through the module at its nonce names its fields priced again.
    #[tokio::test]
    async fn the_logos_route_asks_the_module_to_sign_the_priced_fee_fields() -> Result<()> {
        let _serial = LOGOS_SERIAL.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let mut d = daemon(&rpc, "logos-fees", 1_000_000);
        d.logos = Some(crate::logos_send::Route {
            call: logos_fake,
            chain_id: 31_337,
            from: d.r.me,
            purpose: "Ferrata relayer",
            fallback: false,
            approval_timeout: Duration::from_secs(5),
        });
        let last_send = || -> Value {
            let seen = LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clone();
            let (_, args) = seen.iter().rev().find(|(m, _)| m == "send").expect("a send request").clone();
            serde_json::from_str(args[0].as_str().expect("the request as a string")).unwrap()
        };
        LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clear();
        release(&mut d, 10_000_000_000_000_000).await?;
        // 2 x 1 gwei + 0.001 gwei, and 0.001 gwei: what the profitability check priced.
        let request = last_send();
        assert_eq!(request["maxFeePerGas"], "2001000000", "the module was left to choose the fees: {request}");
        assert_eq!(request["maxPriorityFeePerGas"], "1000000", "{request}");
        // Under a ceiling below the estimate the request names the ceiling.
        Inflight::clear(&d.state)?;
        d.max_fee_per_gas = 1_500_000_000;
        d.send(Bytes::from_static(&[6]), "release", "release:capped", None, Some(U256::from(10u64.pow(16)))).await?;
        let request = last_send();
        assert_eq!(
            (request["maxFeePerGas"].as_str(), request["maxPriorityFeePerGas"].as_str()),
            (Some("1500000000"), Some("1000000"))
        );
        // A lost release sent again through the module, its nonce pinned: its fee fields priced again.
        Inflight::clear(&d.state)?;
        d.max_fee_per_gas = 100_000_000_000;
        rpc.state.no_receipt.store(true, std::sync::atomic::Ordering::SeqCst);
        let inbox = d.state.join("inbox");
        std::fs::create_dir_all(&inbox)?;
        Inflight {
            key: "release:0x04".into(),
            label: "release".into(),
            job: None,
            input: Bytes::from_static(&[4]),
            gas: Some(574_242),
            nonce: 7,
            hash: Some(B256::repeat_byte(0x44)),
            at: unix_now(),
            from_block: 0,
            via: Some(VIA_LOGOS.into()),
            request: Some("r0".into()),
            max_fee_per_gas: None,
            max_priority_fee_per_gas: None,
            fee_wei: Some(U256::from(10_000_000_000_000_000u64)),
        }
        .save(&d.state)?;
        LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clear();
        let _ = d.resolve_inflight(&inbox).await;
        let request = last_send();
        assert_eq!(request["nonce"], 7, "{request}");
        assert_eq!(
            (request["maxFeePerGas"].as_str(), request["maxPriorityFeePerGas"].as_str()),
            (Some("2001000000"), Some("1000000"))
        );
        // A fresh review of these fixes: the module refuses a pinned resend that names no more than its pending
        // request's fields; with fees flat, priced again only, the release was refused at every round. The resend now
        // names at least 12.5% above the fields the record says were last asked for, within the ceiling.
        let mut f = Inflight::load(&d.state)?.expect("kept in flight");
        assert_eq!((f.max_fee_per_gas, f.max_priority_fee_per_gas), (Some(2_001_000_000), Some(1_000_000)));
        f.request = Some("r1".into());
        f.save(&d.state)?;
        LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clear();
        let _ = d.resolve_inflight(&inbox).await;
        let request = last_send();
        assert_eq!(
            (request["maxFeePerGas"].as_str(), request["maxPriorityFeePerGas"].as_str()),
            (Some("2251125000"), Some("1125000")),
            "a pinned resend named no more than the module's pending request"
        );
        Ok(())
    }

    /// The default ceiling admits what the vault costs on Sepolia (vault/GAS.md rows 32-35: release 661,632, candidate
    /// 729,349, finalisation 844,349 gas) and bounds only releases; a burner's estimate is still refused; a record from
    /// before the ceiling whose release is now above it is dropped (its nonce unspent), not resent and not wedged.
    #[tokio::test]
    async fn the_default_ceiling_admits_sepolia_sized_calls_and_bounds_only_releases() -> Result<()> {
        use clap::Parser as _;
        let cli = Cli::try_parse_from(["ferrata-relayer", "status"]).unwrap();
        assert_eq!(cli.max_gas, 1_000_000, "the documented default");
        for (estimate, label, sent) in [
            (661_632, "release", true),           // padded 880,122
            (729_349, "submitCandidate", true),   // padded 968,153
            (844_349, "finalizeAttested", true),  // padded 1,117,653: over the release ceiling, not bounded
            (3_900_000, "release", false),        // a recipient burning what it is given
        ] {
            let rpc = Rpc::new(estimate, 1_000_000_000).await;
            let mut d = daemon(&rpc, &format!("sepolia-{label}-{estimate}"), cli.max_gas);
            let outcome = d.send(Bytes::from_static(&[1]), label, &format!("{label}:x"), None, None).await;
            assert_eq!(outcome.is_ok(), sent, "{label} at {estimate}: {:?}", outcome.err());
            assert_eq!(rpc.broadcast_count(), usize::from(sent));
        }
        let rpc = Rpc::new(3_900_000, 1_000_000_000).await;
        let mut d = daemon(&rpc, "legacy-lost-release", cli.max_gas);
        let inbox = d.state.join("inbox");
        std::fs::create_dir_all(&inbox)?;
        let legacy = br#"{"key":"release:0x02","label":"release","job":"job.json","input":"0x09","nonce":0,"hash":null,"at":1}"#;
        std::fs::write(Inflight::path(&d.state), legacy)?;
        assert!(d.resolve_inflight(&inbox).await?, "the old record must not stop the round");
        assert!(Inflight::load(&d.state)?.is_none(), "dropped");
        assert_eq!(rpc.broadcast_count(), 0, "not resent above the ceiling");
        Ok(())
    }

    /// A second worker's review: a lost release on the route through tx_sender_module is priced again too before the
    /// module is asked to resend it; one that no longer pays is dropped without a request.
    #[tokio::test]
    async fn a_lost_release_on_the_logos_route_is_priced_before_it_is_resent() -> Result<()> {
        let _serial = LOGOS_SERIAL.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        rpc.state.no_receipt.store(true, std::sync::atomic::Ordering::SeqCst);
        let mut d = daemon(&rpc, "logos-lost", 1_000_000);
        d.logos = Some(crate::logos_send::Route {
            call: logos_fake,
            chain_id: 31_337,
            from: d.r.me,
            purpose: "Ferrata relayer",
            fallback: false,
            approval_timeout: Duration::from_secs(5),
        });
        let inbox = d.state.join("inbox");
        std::fs::create_dir_all(&inbox)?;
        Inflight {
            key: "release:0x03".into(),
            label: "release".into(),
            job: Some("job.json".into()),
            input: Bytes::from_static(&[3]),
            gas: Some(574_242),
            nonce: 0,
            hash: Some(B256::repeat_byte(0x33)),
            at: unix_now(),
            from_block: 0,
            via: Some(VIA_LOGOS.into()),
            request: Some("r1".into()),
            max_fee_per_gas: None,
            max_priority_fee_per_gas: None,
            fee_wei: Some(U256::from(1_000_000_000_000u64)),
        }
        .save(&d.state)?;
        LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clear();
        assert!(d.resolve_inflight(&inbox).await?, "the unpaying lost release is dropped");
        assert!(Inflight::load(&d.state)?.is_none());
        let seen = LOGOS_SEEN.lock().unwrap_or_else(std::sync::PoisonError::into_inner).clone();
        assert!(seen.is_empty(), "the module was asked to resend an unpaying release: {seen:?}");
        Ok(())
    }

    /// A second reviewer's L-1: a lost transaction journaled with a gas limit above a --max-gas lowered since is resent
    /// at the limit it was accepted with, not left to stop every later duty.
    #[tokio::test]
    async fn a_lowered_max_gas_does_not_wedge_a_lost_transaction() -> Result<()> {
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let mut d = daemon(&rpc, "lowered-ceiling", 500_000);
        let lines = Arc::new(Mutex::new(Vec::<Value>::new()));
        let captured = lines.clone();
        d.sink = Arc::new(move |v| captured.lock().unwrap().push(v));
        let inbox = d.state.join("inbox");
        std::fs::create_dir_all(&inbox)?;
        Inflight {
            key: "release:0x01".into(),
            label: "release".into(),
            job: None,
            input: Bytes::from_static(&[7]),
            gas: Some(574_242),
            nonce: 0,
            hash: None,
            at: unix_now(),
            from_block: 0,
            via: None,
            request: None,
            max_fee_per_gas: None,
            max_priority_fee_per_gas: None,
            fee_wei: None,
        }
        .save(&d.state)?;
        let outcome = d.resolve_inflight(&inbox).await;
        assert!(outcome.is_ok(), "the lowered ceiling stopped recovery: {outcome:?}");
        let sent = rpc.state.sent.lock().unwrap();
        assert_eq!(sent.len(), 1, "the lost transaction was resent");
        assert_eq!(sent[0]["gas"], "0x8c322", "at the limit it was first accepted with");
        assert!(lines.lock().unwrap().iter().any(|v| v["event"] == "inflight-gas-above-ceiling"));
        Ok(())
    }

    /// The profitability check is the operator's opt-in (`--profit-margin-bps`): without it a release whose fee does not
    /// cover its gas is still relayed, within `--max-gas` and `--max-fee-per-gas`, and a token fee needs no rate (the
    /// deployed fee schedule's relay fees never cover a release at ordinary gas prices).
    #[tokio::test]
    async fn without_a_profit_margin_releases_are_relayed_within_the_gas_and_fee_ceilings() -> Result<()> {
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let mut d = daemon(&rpc, "no-margin", 600_000);
        d.profit_margin_bps = None;
        assert_eq!(d.release_fee(U256::from(25_000_000u64), Address::repeat_byte(0x55))?, None, "a token needs no rate");
        let fee = d.release_fee(U256::from(2_000_000_000_000u64), eth::ETH)?; // 0.2% of 0.001 ETH
        assert_eq!(fee, None);
        d.send(Bytes::from_static(&[4]), "release", "release:no-margin", None, fee).await?;
        assert_eq!(rpc.broadcast_count(), 1, "the release is relayed: no margin was asked for");
        let sent = rpc.state.sent.lock().unwrap();
        assert_eq!(sent[0]["maxFeePerGas"], "0x7744d640", "still signed with the priced fee fields");
        assert_eq!(sent[0]["gas"], "0x8c322", "still within --max-gas");
        Ok(())
    }

    /// A second reviewer's M-1: a token fee is valued at the operator's rate before it is compared with the gas cost,
    /// and a paid token release without a rate is refused, not compared in base units with wei. The six-decimal case
    /// is the repository's ERC-20 run (fees of 0.25, 2.5 and 25 tokens).
    #[tokio::test]
    async fn token_relay_fees_are_valued_at_the_operators_rate_before_the_profit_check() -> Result<()> {
        let usdc = Address::repeat_byte(0x55);
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        let mut d = daemon(&rpc, "token-fees", 600_000);
        // 25 tokens (25,000,000 base units) at 1 gwei: no longer compared with 631,666,200,000,000 wei as if it were wei.
        let unvalued = d.fee_in_wei(U256::from(25_000_000u64), usdc).unwrap_err().to_string();
        assert!(unvalued.starts_with("refused:") && unvalued.contains("--token-wei-per-unit"), "{unvalued}");
        assert_eq!(d.fee_in_wei(U256::from(7u64), eth::ETH)?, U256::from(7u64), "ETH's fee is wei");
        assert_eq!(d.fee_in_wei(U256::ZERO, usdc)?, U256::ZERO, "a zero fee needs no rate");
        // A token worth 1/3,000 ETH: one base unit (1e-6 token) is 1e18 / 3e9 = 333,333,333 wei.
        d.token_rates.insert(usdc, (1_000_000_000_000_000_000, 3_000_000_000));
        let honest = d.fee_in_wei(U256::from(25_000_000u64), usdc)?;
        assert_eq!(honest, U256::from(8_333_333_333_333_334u64), "25 tokens at 1/3,000 ETH, rounded up");
        d.send(Bytes::from_static(&[1]), "release", "release:honest-token", None, Some(honest)).await?;
        assert_eq!(rpc.broadcast_count(), 1, "an honestly paid token release is sent");
        Inflight::clear(&d.state)?;
        let small = d.fee_in_wei(U256::from(250_000u64), usdc)?; // 0.25 tokens: 83,333,333,333,334 wei
        let error = d.send(Bytes::from_static(&[2]), "release", "release:small-token", None, Some(small)).await.unwrap_err();
        assert!(format!("{error:#}").contains("83333333333334 wei"), "{error:#}");
        assert_eq!(rpc.broadcast_count(), 1, "an underpaid token release is not sent");
        // A token whose base units are many but worthless: a huge fee in base units is worth no wei at all.
        let dust = Address::repeat_byte(0x66);
        d.token_rates.insert(dust, (1, 1_000_000_000_000_000_000_000_000));
        let worthless = d.fee_in_wei(U256::from(10u128.pow(24)), dust)?;
        assert_eq!(worthless, U256::from(1u64));
        assert!(d.send(Bytes::from_static(&[3]), "release", "release:dust", None, Some(worthless)).await.is_err());
        assert_eq!(rpc.broadcast_count(), 1);
        // A paid fee worth less than a wei is worth one, not zero: --accept-unpaid's exception does not apply to it.
        d.r.accept_unpaid = true;
        d.token_rates.insert(dust, (1, 10u128.pow(30)));
        let tiny = d.fee_in_wei(U256::from(1u64), dust)?;
        assert_eq!(tiny, U256::from(1u64));
        assert!(d.send(Bytes::from_static(&[5]), "release", "release:tiny", None, Some(tiny)).await.is_err());
        assert_eq!(rpc.broadcast_count(), 1, "a paid token release passed as unpaid");
        assert!(parse_token_rate("0x5555555555555555555555555555555555555555=333333333").is_ok());
        assert!(parse_token_rate("0x5555555555555555555555555555555555555555=1/0").is_err());
        assert!(parse_token_rate("0x5555555555555555555555555555555555555555=0").is_err(), "a zero rate");
        assert!(parse_token_rate("0x5555555555555555555555555555555555555555=0/7").is_err(), "a zero rate");
        assert!(parse_token_rate("0x0000000000000000000000000000000000000000=1").is_err(), "ETH takes no rate");
        Ok(())
    }

    /// A second reviewer's L-2: a state directory written under one chain is refused under another pin, before any
    /// network read and with its in-flight record untouched; the same identity passes; a fresh directory is bound.
    #[tokio::test]
    async fn a_state_directory_of_another_chain_vault_or_relayer_is_refused_at_start() -> Result<()> {
        let dir = std::env::temp_dir().join(format!("ferrata-relayerd-identity-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir)?;
        let a = StateIdentity { chain_id: 11_155_111, vault: Address::repeat_byte(2), relayer: Address::repeat_byte(1) };
        // A directory from before the binding (no identity.json) holding a transaction in flight is refused unless the
        // operator adopts it; with --adopt-state it passes the check (and goes on to the endpoint, which is not there).
        let legacy = std::env::temp_dir().join(format!("ferrata-relayerd-legacy-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&legacy);
        std::fs::create_dir_all(&legacy)?;
        std::fs::write(Inflight::path(&legacy), br#"{"key":"claimOwed:0x00","label":"claimOwed","job":null,"input":"0x01","nonce":3,"hash":null,"at":1}"#)?;
        for (adopt, refused) in [(false, true), (true, false)] {
            let mut args = vec![
                "ferrata-relayer", "--eth-rpc", "http://127.0.0.1:1", "--chain-id", "11155111", "--vault",
                "0x0202020202020202020202020202020202020202", "--unlocked", "0x0101010101010101010101010101010101010101",
                "--startup-wait", "0", "--state", legacy.to_str().unwrap(),
            ];
            if adopt {
                args.push("--adopt-state");
            }
            args.push("status");
            let (_stop_tx, stop_rx) = tokio::sync::watch::channel(None);
            let error = run(Cli::try_parse_from(args).unwrap(), Arc::new(|_| {}), stop_rx).await.unwrap_err();
            assert_eq!(format!("{error:#}").contains("--adopt-state"), refused, "{error:#}");
        }
        let _ = std::fs::remove_dir_all(&legacy);
        // A start that fails its start-up checks (here a status against no endpoint, with a mistyped chain) binds nothing.
        let (_stop_tx, stop_rx) = tokio::sync::watch::channel(None);
        let fresh = Cli::try_parse_from([
            "ferrata-relayer", "--eth-rpc", "http://127.0.0.1:1", "--chain-id", "11155112", "--vault",
            "0x0202020202020202020202020202020202020202", "--unlocked", "0x0101010101010101010101010101010101010101",
            "--startup-wait", "0", "--state", dir.to_str().unwrap(), "status",
        ])
        .unwrap();
        assert!(run(fresh, Arc::new(|_| {}), stop_rx).await.is_err());
        assert!(!dir.join("identity.json").exists(), "a failed start bound the directory to its mistyped chain");
        record_state(&dir, &a)?;
        record_state(&dir, &a)?;
        check_state(&dir, &a)?;
        let inflight = br#"{"key":"claimOwed:0x0000000000000000000000000000000000000000","label":"claimOwed","job":null,"input":"0x01","nonce":7,"hash":null,"at":1}"#;
        std::fs::write(Inflight::path(&dir), inflight)?;
        let run_on = |chain: &str, vault: &str, me: &str| {
            Cli::try_parse_from([
                "ferrata-relayer", "--eth-rpc", "http://127.0.0.1:1", "--chain-id", chain, "--vault", vault,
                "--unlocked", me, "--startup-wait", "0", "--state", dir.to_str().unwrap(), "status",
            ])
            .unwrap()
        };
        let (v, me) = ("0x0202020202020202020202020202020202020202", "0x0101010101010101010101010101010101010101");
        for (cli, want) in [
            (run_on("560048", v, me), "belongs to chain 11155111"),
            (run_on("11155111", "0x0303030303030303030303030303030303030303", me), "vault 0x0202"),
            (run_on("11155111", v, "0x0404040404040404040404040404040404040404"), "relayer 0x0101"),
        ] {
            let (_stop_tx, stop_rx) = tokio::sync::watch::channel(None);
            let error = run(cli, Arc::new(|_| {}), stop_rx).await.unwrap_err();
            assert!(format!("{error:#}").contains(want), "{error:#}");
            assert!(format!("{error:#}").contains("refusing to resend or book"), "{error:#}");
        }
        assert_eq!(std::fs::read(Inflight::path(&dir))?, inflight, "the other chain's record is left as it was");
        // The same identity gets past the check (and on to the endpoint, which is not there).
        let (_stop_tx, stop_rx) = tokio::sync::watch::channel(None);
        let error = run(run_on("11155111", v, me), Arc::new(|_| {}), stop_rx).await.unwrap_err();
        assert!(!format!("{error:#}").contains("belongs to chain"), "{error:#}");
        // A gas-drop relayer sends nothing on Ethereum: its directory is not bound (the host's gas-drop service keeps its
        // drop book across a new vault in bridge.env).
        let gas_drops = Cli::try_parse_from([
            "ferrata-relayer", "--eth-rpc", "http://127.0.0.1:1", "--chain-id", "560048", "--vault", v,
            "--gas-drops-only", "--startup-wait", "0", "--state", dir.to_str().unwrap(), "status",
        ])
        .unwrap();
        let (_stop_tx, stop_rx) = tokio::sync::watch::channel(None);
        let error = run(gas_drops, Arc::new(|_| {}), stop_rx).await.unwrap_err();
        assert!(!format!("{error:#}").contains("belongs to chain"), "{error:#}");
        let _ = std::fs::remove_dir_all(&dir);
        Ok(())
    }

    /// A second reviewer's L-3: seqnet-chain's stand-in prover sends go through `eth::send` now, whose guard refuses an
    /// endpoint that has moved to another chain mid-run before anything is sent (here the node would sign: no key).
    #[tokio::test]
    async fn eth_send_refuses_an_endpoint_that_moved_to_another_chain() -> Result<()> {
        let rpc = Rpc::new(50_000, 1_000_000_000).await;
        rpc.state.chain_id.store(1, std::sync::atomic::Ordering::SeqCst);
        let p = eth::provider(&rpc.url)?;
        let error = eth::send(&p, 31_337, Address::repeat_byte(1), Address::repeat_byte(2), Bytes::new(), U256::ZERO, 1)
            .await
            .unwrap_err();
        assert!(format!("{error:#}").contains("serves chain 1, not the configured chain 31337"), "{error:#}");
        assert_eq!(rpc.broadcast_count(), 0, "nothing may be sent to the other chain");
        assert!(rpc.state.raw.lock().unwrap().is_empty());
        Ok(())
    }

    /// An endpoint that accepts connections and requests and never answers any (an independent review's M4).
    async fn silent_endpoint() -> (String, tokio::task::JoinHandle<()>) {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let task = tokio::spawn(async move {
            // Held, not dropped: a closed connection would be an error at once, not a request left unanswered.
            let mut held = Vec::new();
            while let Ok((stream, _)) = listener.accept().await {
                held.push(stream);
            }
        });
        (url, task)
    }

    /// An independent review's M4: the providers had no request timeout, so a request to an endpoint that accepts it and
    /// never answers never came back. Each now fails by its timeout, as a transport failure (retried as one).
    #[tokio::test]
    async fn a_request_to_a_silent_endpoint_fails_by_the_rpc_timeout() -> Result<()> {
        use alloy::signers::local::PrivateKeySigner;
        let (url, _silent) = silent_endpoint().await;
        let second = Duration::from_secs(1);
        for p in [
            eth::provider_with_timeout(&url, second)?,
            eth::signing_provider_with_timeout(&url, PrivateKeySigner::random(), second)?,
        ] {
            let t0 = std::time::Instant::now();
            let read = tokio::time::timeout(Duration::from_secs(10), p.get_block_number()).await;
            let error = read.expect("a request to a silent endpoint never came back").unwrap_err();
            assert!(eth::transient(&error), "a timed-out request is the endpoint's failure, retried: {error}");
            assert!(t0.elapsed() < Duration::from_secs(5), "{:?}", t0.elapsed());
        }
        Ok(())
    }

    /// An independent review's M4: the receipt wait read its clock only after each request came back, so a receipt
    /// request never answered held the round, and every duty behind it, for good. The wait now ends by --receipt-timeout
    /// whatever its requests do (the provider here has no request timeout at all), the record kept in flight; the next
    /// round's reads fail by --rpc-timeout, the record still kept; once the endpoint answers, the record is resolved.
    #[tokio::test]
    async fn a_receipt_request_never_answered_holds_no_round_and_keeps_the_record() -> Result<()> {
        let rpc = Rpc::new(426_340, 1_000_000_000).await;
        rpc.state.held.lock().unwrap().insert("eth_getTransactionReceipt".into());
        let mut d = daemon(&rpc, "silent-receipt", 600_000);
        assert_eq!(d.receipt_timeout, 2);
        let t0 = std::time::Instant::now();
        let sent = tokio::time::timeout(Duration::from_secs(20), release(&mut d, 10_000_000_000_000_000)).await;
        let error = sent.expect("the send was held by a receipt request that never came back").unwrap_err();
        assert!(t0.elapsed() < Duration::from_secs(10), "the wait outlived --receipt-timeout: {:?}", t0.elapsed());
        let reason = format!("{error:#}");
        assert!(reason.contains("not mined within 2 s") && relayer::temporary(&reason), "{reason}");
        assert_eq!(rpc.broadcast_count(), 1);
        assert!(rpc.state.calls.lock().unwrap().iter().any(|m| m == "eth_getTransactionReceipt"));
        let kept = Inflight::load(&d.state)?.expect("the transaction is kept in flight");
        assert_eq!(kept.hash, Some(HASH.parse()?));
        // The next round, on the daemon's own provider (--rpc-timeout 1): its read of the receipt fails, retried, and the
        // round ends; nothing is booked or dropped.
        d.p = eth::provider_with_timeout(&rpc.url, Duration::from_secs(1))?;
        let inbox = d.state.join("inbox");
        std::fs::create_dir_all(&inbox)?;
        let t1 = std::time::Instant::now();
        let next = tokio::time::timeout(Duration::from_secs(40), d.resolve_inflight(&inbox)).await;
        assert!(next.expect("the next round was held by the silent endpoint").is_err());
        assert!(t1.elapsed() < Duration::from_secs(20), "{:?}", t1.elapsed());
        assert_eq!(Inflight::load(&d.state)?.and_then(|f| f.hash), Some(HASH.parse()?), "the record is kept");
        // The endpoint answers again: the transaction is found mined, booked, and the record goes.
        rpc.state.held.lock().unwrap().clear();
        assert!(tokio::time::timeout(Duration::from_secs(20), d.resolve_inflight(&inbox)).await??);
        assert!(Inflight::load(&d.state)?.is_none());
        assert_eq!(rpc.broadcast_count(), 1, "nothing was sent again");
        Ok(())
    }

    /// An independent review's M4: --startup-wait was checked only after an attempt's reads came back, so a silent
    /// endpoint held the start for good. The start now ends by its wait, an attempt in progress included.
    #[tokio::test]
    async fn a_silent_endpoint_does_not_hold_the_start_past_the_startup_wait() -> Result<()> {
        let (url, _silent) = silent_endpoint().await;
        let dir = std::env::temp_dir().join(format!("ferrata-relayerd-silent-start-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let cli = Cli::try_parse_from([
            "ferrata-relayer", "--eth-rpc", &url, "--chain-id", "31337", "--vault",
            "0x0202020202020202020202020202020202020202", "--unlocked", "0x0101010101010101010101010101010101010101",
            "--startup-wait", "1", "--rpc-timeout", "1", "--state", dir.to_str().unwrap(), "status",
        ])
        .unwrap();
        let (_stop_tx, stop_rx) = tokio::sync::watch::channel(None);
        let t0 = std::time::Instant::now();
        let started = tokio::time::timeout(Duration::from_secs(20), run(cli, Arc::new(|_| {}), stop_rx)).await;
        let error = started.expect("the start was held by a silent endpoint").unwrap_err();
        assert!(t0.elapsed() < Duration::from_secs(10), "{:?}", t0.elapsed());
        assert!(format!("{error:#}").contains("did not answer within 1 s"), "{error:#}");
        let _ = std::fs::remove_dir_all(&dir);
        Ok(())
    }
}
