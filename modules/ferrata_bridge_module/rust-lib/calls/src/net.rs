//! The network session (`wallet {"method": "open_network"}`): the mini-app inside Logos Basecamp against a Ferrata
//! test network's public endpoints, with no chain service. The module itself reads LEZ through the network's gateway
//! (`<network>/rpc`, LEZ's JSON-RPC) and Ethereum through an endpoint the person chooses (a public Sepolia RPC by
//! default), both over HTTPS (rustls, Mozilla's roots); plain `http://` only to this machine.
//!
//! What it accepts: only a deployment this module knows ([`KNOWN`]), checked at open as the web wallet and the
//! `ferrata` tool check it, and refused on any difference: the network's own `/wallet/config.json` must name the
//! known bridge program, configuration, vault and chain; the Ethereum endpoint must answer that chain, with the vault's
//! contract holding that configuration (`lezConfigId()`); on LEZ the bridge program's account must carry the known
//! image id and the configuration must be paired (`config(cid)` ready) with that vault and chain. The LEZ checks are
//! answered by the same host whose configuration they check: they catch a misconfigured network, not a compromised
//! one. What protects the person against a lying host is that the program, the configuration, the vault and the chain
//! are compiled in here and every message signed and every vault call built uses them, never a host's answer; a lying
//! host can still misreport positions, holdings and settlement, or censor.
//!
//! Who may use it (session.rs): only the mini-app's view (`ferrata_bridge_ui`, as Logos Core names the caller), and
//! once open only the view that opened it: every call carries a MAC under a key agreed when it opened (`seal.rs`).
//! An open session is not replaced (close it first) and ends by itself after [`IDLE`] without a call. A LEZ
//! transaction is signed in two steps: [`prepare`] builds it and returns what the person approves (the call, its payer,
//! its fee ceiling, the message hash); [`confirm`] signs exactly that, once.
//!
//! Keys: the person's recovery phrase (BIP-39), sealed by the view to this module's one-time key (`seal.rs`) or made
//! here (its words sealed back to the view, which shows them once). From it the session keeps, in this process's
//! memory only, the signing keys of public accounts `/0`..`/7` (LEZ's key tree, `lezkey.rs`; on a LEZ v0.4.0 build,
//! feature `lez-040`, each account's secret, from which `lezkey040.rs` derives a key per nonce) and the bridge keys
//! (kAuth, kView); the phrase, the 64-byte seed and the bridge seed are wiped as soon as those are derived, and the
//! keys are wiped when the session ends (close, idle, Basecamp quitting). The process is made non-dumpable while it
//! holds them (Linux: `PR_SET_DUMPABLE`, so no core dump and no ptrace or /proc reads by other processes of the user).
//! Nothing is written to disk; no key leaves the module (the network sees signatures, public keys and account ids).
//! Ethereum transactions are never signed here.
//!
//! What runs here: the public side, as the web wallet runs it in a page: the registry, the positions recovered from the
//! phrase, the faucet, the plaintext claim of a deposit to a public account, the public burn, and the release's
//! hand-off (the release proof is the `ferrata` tool's, on the person's machine). A claim is built in the layout of the
//! deployment's program, which the network's program account must carry (checked at open): the test network's
//! `ferrata_bridge_b1` names a fee-schedule range in its claim, this tree's `ferrata_bridge_lezfee` (ADR 0048) does not
//! (`ferrata_wallet::deployed`). A deposit is made in the web wallet (Basecamp has no Logos signer for Sepolia yet).
//! A private claim or burn needs a proof of LEZ's privacy circuit, which this module does not make.

use std::cell::Cell;
use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, Instant};

use borsh::BorshDeserialize as _;
use ferrata_bridge_core::{BridgeKeys, Hash};
use ferrata_lez_bridge_wire::{self as bw, BridgeState, ConfigState};
use ferrata_wallet::deployed::{self, BridgeProgram};
use ferrata_wallet::{AccountId, Actor as WActor};
use serde_json::{json, Value};
use zeroize::Zeroizing;

use crate::lezkey::{self, Fee};
#[cfg(not(feature = "lez-040"))]
use crate::lezkey::{Evidence, Message, PublicAccount};
// LEZ v0.4.0 (feature lez-040): the session's accounts, messages and witnesses in v0.4.0's format (lezkey040.rs).
#[cfg(feature = "lez-040")]
use crate::lezkey040::{self, Authority, Evidence040, Message040, PublicAccount040 as PublicAccount};
use crate::seal;
use crate::zone;
use crate::{fixed, hex, unhex};

/// One deployment this module serves: the bridge program, its configuration, the vault and the chain.
#[derive(Debug)]
pub(crate) struct Deployment {
    pub name: &'static str,
    /// The bridge program's account on LEZ (base58).
    pub bridge_program: &'static str,
    /// The bridge program's image id, as its account on LEZ carries it.
    pub bridge_image_id: &'static str,
    pub config_id: &'static str,
    pub evm_chain_id: u64,
    pub vault: &'static str,
    /// The vault's deployment block (its events start here).
    pub from_block: u64,
    /// The LEZ block that paired the configuration with the vault (the bridge's `Init`), or an earlier one: no burn and no
    /// claim under it is older, so the zone's history is read from here ([`read_zone`]). 1: the zone's first block.
    pub lez_from_block: u64,
    /// LEZ v0.4.1 (LEZ #1168): the zone this deployment's chain runs in, which every signature it signs is bound to
    /// (64 hex digits, `0x` optional), pinned at open against the network's `getZoneId`: another zone is another
    /// chain (a re-genesis, a wrong endpoint), whose transactions this deployment does not sign. `None` — the
    /// release candidates' and v0.4.0's deployments, which sign nothing zone-bound, and a v0.4.1 deployment whose zone
    /// is not pinned — checks nothing: the session then signs for the network's zone, as before this field.
    pub zone_id: Option<&'static str>,
}

/// The deployed B1 bridge's image id (`ferrata_wallet::deployed::B1_IMAGE_ID`). Its claims carry a fee-schedule range.
const B1_IMAGE_ID: &str = "847a4336c202269dbc1f46f67e469186e258a185839ed3ce61425ef99ca17515";
/// `ferrata_bridge_lezfee`, this tree's program (`ferrata_wallet::deployed::F13_IMAGE_ID`, `docs/image-ids.md`):
/// claims without a range (ADR 0046's layout), protocol fees minted on LEZ by `CollectFees` (ADR 0048).
#[cfg(all(test, not(feature = "lez-040")))]
const F13_IMAGE_ID: &str = "9d02d54d56b026079e94c8d9b12db69f3a96b7acccd11283f68e5bc343bfa321";
/// Its LEZ v0.4.0 build (RISC Zero 3.1.0: another image id), as `ferrata_wallet::deployed::F13_IMAGE_ID` with the
/// wallet's `lez-040` (feature `lez-040` here; modules/scripts/v040-calls.sh enables it).
#[cfg(all(test, feature = "lez-040", not(feature = "lez-041")))]
const F13_IMAGE_ID: &str = "7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0";
/// Its LEZ v0.4.1 build, as `ferrata_wallet::deployed::F13_IMAGE_ID` with the wallet's `lez-041`.
#[cfg(all(test, feature = "lez-041"))]
const F13_IMAGE_ID: &str = "b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c";

/// The deployments this module knows: the rc3 test network's configuration as recorded on 23 November 2026
/// (`deploy/testnet/web/basecamp/tests/install-test/live-wallet-config.json` and `live-programs.json`; its program is
/// B1's: claims to it are built in B1's layout, [`bridge_program`], `ferrata_wallet::deployed`), and on a LEZ v0.4.1
/// build LEZ's public testnet ([`PUBLIC_TESTNET_041`], found by its zone). A network that names anything else is
/// refused; a new public deployment needs a new module (a private zone's may be named by this machine's settings,
/// [`DEPLOYMENT_ENV`], and is said to be).
#[cfg(feature = "lez-041")]
pub(crate) const KNOWN: &[Deployment] = &[RC3_TEST_NETWORK, PUBLIC_TESTNET_041];
#[cfg(not(feature = "lez-041"))]
pub(crate) const KNOWN: &[Deployment] = &[RC3_TEST_NETWORK];

const RC3_TEST_NETWORK: Deployment = Deployment {
    name: "Ferrata's LEZ v0.4.0-rc3 test network (vault on Sepolia, RISC Zero 3.1)",
    bridge_program: "36iqVMFpfgHrwoeuVvZhXX3caM1JPBJh56PBw5A4H1rk",
    bridge_image_id: B1_IMAGE_ID,
    config_id: "3773b58836d2fa242e16b3eb580a15630de2a437218a432f52e5b01152ae67cd",
    evm_chain_id: 11_155_111,
    vault: "19499061cec0bac2a3e1869ba5ae6b403aa82787",
    from_block: 12_196_188,
    lez_from_block: 1,
    zone_id: None,
};

/// LEZ's public testnet on v0.4.1 (`https://testnet.lez.logos.co`, a bare LEZ RPC: no Ferrata gateway, no
/// `/wallet/config.json`) and Sepolia: Ferrata's deployment of 18 December 2026, as its run recorded it
/// (`e2e/runs/testnet041-bridge-1/`: `params/inputs.json` the bridge program's header account and image id,
/// `params/config.json` the configuration, its README the vault, its deployment block, the zone and the LEZ block of the
/// bridge's `Init`). Found at open by
/// the zone the RPC answers (`getZoneId`), then checked on both chains as every deployment is ([`check_deployment`]).
#[cfg(feature = "lez-041")]
const PUBLIC_TESTNET_041: Deployment = Deployment {
    name: "LEZ's public testnet v0.4.1 (Ferrata's bridge of 18 December 2026, vault on Sepolia)",
    bridge_program: "4673TYrrsTfpSNBc7itUgcQoNR6eobosAh2tRraEecpg",
    bridge_image_id: "b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c",
    config_id: "1df9bec0cae60359bc4d1e6f293a5704d1ccfc6856c0a92271597aa0650585c5",
    evm_chain_id: 11_155_111,
    vault: "1f4ee38caec1e59427137ee36d47540cb8be7112",
    from_block: 12_365_517,
    lez_from_block: 22_354,
    zone_id: Some("52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb"),
};

/// Where a deployment came from: compiled in here ([`KNOWN`]), or named by this machine's settings.
pub(crate) const COMPILED_IN: &str = "compiled into this module";
pub(crate) const FROM_THIS_MACHINE: &str = "named by this machine's settings (FERRATA_DEPLOYMENT), not one the module ships";

/// The environment variable that names a deployment file (a private zone's, for a run on this machine): a JSON object
/// with [`Deployment`]'s fields (`bridge_program` base58, `bridge_image_id`, `config_id` and `zone_id` 64 hex digits,
/// `vault` 40, `evm_chain_id`, `from_block`, `lez_from_block` 1 when it is left out, `name` optional). The zone id is
/// required: such a deployment is found only
/// by the zone its RPC answers, and pins it.
pub(crate) const DEPLOYMENT_ENV: &str = "FERRATA_DEPLOYMENT";

static LOCAL_DEPLOYMENT: std::sync::OnceLock<Result<Option<&'static Deployment>, String>> = std::sync::OnceLock::new();

/// A deployment file's text read into a [`Deployment`] (its strings kept for the process's life: one file, read once).
pub(crate) fn deployment_of(text: &str) -> Result<Deployment, String> {
    let v: Value = serde_json::from_str(text).map_err(|e| format!("not JSON: {e}"))?;
    let leak = |s: String| -> &'static str { Box::leak(s.into_boxed_str()) };
    let hex_of = |key: &str, len: usize| -> Result<&'static str, String> {
        let s = v[key].as_str().ok_or_else(|| format!("{key}: missing"))?.trim();
        let h = s.strip_prefix("0x").unwrap_or(s).to_ascii_lowercase();
        if h.len() != len || !h.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err(format!("{key}: {len} hex digits"));
        }
        Ok(leak(h))
    };
    let program = v["bridge_program"].as_str().ok_or("bridge_program: missing (base58)")?.trim().to_string();
    lezkey::id_from_string(&program).map_err(|e| format!("bridge_program: {e}"))?;
    let name = v["name"].as_str().map_or_else(|| "a private zone".to_string(), str::to_string);
    Ok(Deployment {
        name: leak(format!("{name} (named by this machine's settings)")),
        bridge_program: leak(program),
        bridge_image_id: hex_of("bridge_image_id", 64)?,
        config_id: hex_of("config_id", 64)?,
        evm_chain_id: v["evm_chain_id"].as_u64().filter(|c| *c > 0).ok_or("evm_chain_id: a positive number")?,
        vault: hex_of("vault", 40)?,
        from_block: v["from_block"].as_u64().ok_or("from_block: a number")?,
        lez_from_block: match &v["lez_from_block"] {
            Value::Null => 1,
            b => b.as_u64().filter(|b| *b > 0).ok_or("lez_from_block: a LEZ block number, 1 or more")?,
        },
        zone_id: Some(hex_of("zone_id", 64).map_err(|e| format!("{e} (required: the deployment is found by its zone)"))?),
    })
}

/// The deployment `FERRATA_DEPLOYMENT` names, if it names one (read once per process).
fn local_deployment() -> Result<Option<&'static Deployment>, String> {
    #[cfg(test)]
    if let Some(d) = *tests::LOCAL_STAND_IN.lock().unwrap() {
        return Ok(Some(d));
    }
    LOCAL_DEPLOYMENT
        .get_or_init(|| {
            let Some(path) = std::env::var_os(DEPLOYMENT_ENV) else { return Ok(None) };
            let text = std::fs::read_to_string(&path).map_err(|e| format!("{DEPLOYMENT_ENV}: {e}"))?;
            let d = deployment_of(&text).map_err(|e| format!("{DEPLOYMENT_ENV} ({}): {e}", std::path::Path::new(&path).display()))?;
            Ok(Some(&*Box::leak(Box::new(d))))
        })
        .clone()
}

/// The deployment whose zone is `zone` (a bare LEZ RPC's open), and where it came from: [`KNOWN`] first, then this
/// machine's. A deployment that names no zone is never found this way.
pub(crate) fn deployment_by_zone(zone: &[u8; 32]) -> Result<(&'static Deployment, &'static str), String> {
    let pins = |d: &Deployment| d.zone_id.and_then(|z| unhex(z).ok()).is_some_and(|z| z == zone);
    if let Some(d) = KNOWN.iter().find(|d| pins(d)) {
        return Ok((d, COMPILED_IN));
    }
    let local = local_deployment()?;
    if let Some(d) = local.filter(|d| pins(d)) {
        return Ok((d, FROM_THIS_MACHINE));
    }
    let known: Vec<String> = KNOWN.iter().chain(local).filter_map(|d| d.zone_id.map(|z| format!("{} (zone {}…)", d.name, &z[..8]))).collect();
    Err(format!(
        "refused before anything was signed or sent: no deployment this module knows runs in zone {}; it knows {}",
        hex(zone),
        if known.is_empty() { "none by zone".to_string() } else { known.join(", ") }
    ))
}

/// The Ethereum endpoint when the person names none: a public Sepolia RPC.
pub(crate) const DEFAULT_SEPOLIA_RPC: &str = "https://ethereum-sepolia-rpc.publicnode.com";

/// Public accounts (and private account ids) of the phrase the session derives: LEZ's recovery window.
pub(crate) const GAP: u32 = 8;

/// Gas limits of the bridge's public calls (the web wallet's; measured ~240k for a claim, ~160k for a burn).
pub(crate) const CLAIM_GAS: u64 = 1_000_000;
pub(crate) const BURN_GAS: u64 = 1_000_000;

/// The most LEZ fee this module signs for one call, in 10^-9 LGO: 1 LGO. At the network's base fees a claim or a burn
/// reserves about 0.064; a host that asks for more than this ceiling is refused, nothing signed.
pub(crate) const MAX_FEE: u128 = 1_000_000_000;

/// How long one call of the view may take here, all its requests together: Basecamp ends a view's call to a module at
/// 20 s, and the module serves one call at a time, so a slow or stalling host must not hold the next call (`close`)
/// behind it for longer.
pub(crate) const CALL_LIMIT: Duration = Duration::from_secs(15);

/// A session nobody has called for this long ends at the next call (its keys wiped): a view that went away without
/// closing it leaves no keys behind for good, and a new session can be opened.
pub(crate) const IDLE: Duration = Duration::from_secs(15 * 60);

/// How long a transaction prepared for the person's approval waits for `confirm`.
const PENDING_TTL: Duration = Duration::from_secs(300);

const TIMEOUT: Duration = Duration::from_secs(30);

pub(crate) const PRIVATE_NEEDS_PROOF: &str = "a private account is not part of a public call signed here: a private claim or \
burn is executed and proven by LEZ's wallet in lez_core (prepare_private), with the account's keys";

pub(crate) const ALREADY_OPEN: &str = "refused: a network session is open in this module; close it first (Close the session in \
the view that opened it, or quit Basecamp; a session left 15 minutes without a call ends at its next call)";

/// What the person is told about their phrase (open_network's reply, the panel).
pub(crate) const PHRASE_NOTE: &str = "your phrase reached ferrata_bridge_module sealed to its one-time key (never in clear on \
Logos Core's IPC), was opened there only to derive the keys of public accounts /0-/7 and the bridge keys, and was wiped; those \
keys stay in the module's memory (its process not dumpable or readable by other processes) until you close the session or quit \
Basecamp (a session left 15 minutes without a call ends at its next call). What you typed or pasted passed through Basecamp's window (its keyboard events, \
a paste through the clipboard), whose memory the module cannot wipe";

// ------------------------------------------------------------------------------------------------ endpoints

fn host_of(authority: &str) -> &str {
    if let Some(rest) = authority.strip_prefix('[') {
        return rest.split(']').next().unwrap_or("");
    }
    authority.rsplit_once(':').map_or(authority, |(h, p)| if p.chars().all(|c| c.is_ascii_digit()) { h } else { authority })
}

/// An endpoint the session may use: `https://`, or plain `http://` to this machine only (127.0.0.0/8, ::1,
/// localhost). Returned without a trailing slash. No credentials, query or fragment in the URL.
pub(crate) fn endpoint(url: &str, what: &str) -> Result<String, String> {
    let u = url.trim().trim_end_matches('/');
    let (scheme, rest) = u.split_once("://").ok_or_else(|| format!("{what} {u:?}: not a URL (https://…)"))?;
    let authority = rest.split('/').next().unwrap_or("");
    if authority.is_empty() || authority.contains('@') || u.chars().any(|c| c.is_whitespace() || c == '?' || c == '#') {
        return Err(format!("{what} {u:?}: not a usable address"));
    }
    match scheme.to_ascii_lowercase().as_str() {
        "https" => Ok(u.to_string()),
        "http" => {
            let host = host_of(authority).to_ascii_lowercase();
            let loopback = host == "localhost"
                || host == "::1"
                || host.parse::<std::net::Ipv4Addr>().is_ok_and(|ip| ip.is_loopback());
            if loopback {
                Ok(u.to_string())
            } else {
                Err(format!("{what} {u:?}: plain http:// is refused for a host other than this machine; use https://"))
            }
        }
        _ => Err(format!("{what} {u:?}: only https:// (or http:// to this machine)")),
    }
}

/// A path the network's configuration names for one of its own endpoints (`/rpc`, `/faucet`): on the same origin.
fn same_origin(base: &str, path: &str, what: &str) -> Result<String, String> {
    if !path.starts_with('/') || path.starts_with("//") || path.contains("://") {
        return Err(format!("the network's configuration names {what} {path:?}: only a path on the network's own address"));
    }
    Ok(format!("{base}{path}"))
}

// ------------------------------------------------------------------------------------------------ one call's deadline

thread_local! {
    static DEADLINE: Cell<Option<Instant>> = const { Cell::new(None) };
}

/// Runs `f` with all the network requests it makes on this thread bounded by `limit` together (session.rs runs each
/// call of the view so; a job's thread has no such bound).
pub(crate) fn within<T>(limit: Duration, f: impl FnOnce() -> T) -> T {
    let before = DEADLINE.with(|d| d.replace(Some(Instant::now() + limit)));
    let out = f();
    DEADLINE.with(|d| d.set(before));
    out
}

/// How long a request may still take: `want`, or less near the call's deadline; an error once it has passed.
fn budget(want: Duration) -> Result<Duration, String> {
    match DEADLINE.with(Cell::get) {
        None => Ok(want),
        Some(end) => {
            let left = end.saturating_duration_since(Instant::now());
            if left < Duration::from_millis(250) {
                Err(format!(
                    "the network did not answer in time (one call here may take {} s; Basecamp ends a call at 20 s): try again",
                    CALL_LIMIT.as_secs()
                ))
            } else {
                Ok(want.min(left))
            }
        }
    }
}

// ------------------------------------------------------------------------------------------------ HTTP(S)

fn agent(timeout: Duration) -> ureq::Agent {
    ureq::Agent::config_builder()
        .timeout_global(Some(timeout))
        .http_status_as_error(false)
        .max_redirects(0)
        .build()
        .into()
}

fn body_of(mut r: ureq::http::Response<ureq::Body>) -> Result<(u16, String, Option<u64>), String> {
    let status = r.status().as_u16();
    let retry = r.headers().get("retry-after").and_then(|v| v.to_str().ok()).and_then(|s| s.trim().parse::<u64>().ok());
    let text = r.body_mut().with_config().limit(16 << 20).read_to_string().map_err(|e| format!("reading the answer: {e}"))?;
    Ok((status, text, retry))
}

fn get(url: &str) -> Result<(u16, String), String> {
    crate::outcalls::count(crate::outcalls::GATEWAY, &format!("GET {}", url.splitn(4, '/').nth(3).map_or("/".to_string(), |p| format!("/{p}"))));
    let r = agent(budget(TIMEOUT)?).get(url).header("Accept", "application/json").call().map_err(|e| format!("{url}: {e}"))?;
    let (s, t, _) = body_of(r)?;
    Ok((s, t))
}

fn post(url: &str, body: &str, timeout: Duration) -> Result<(u16, String, Option<u64>), String> {
    let r = agent(budget(timeout)?)
        .post(url)
        .header("Content-Type", "application/json")
        .header("Accept", "application/json")
        .send(body)
        .map_err(|e| format!("{url}: {e}"))?;
    body_of(r)
}

/// The `https://` client `rpc.rs` uses for Ethereum JSON-RPC (installed by [`open`]).
pub(crate) fn https_post(url: &str, body: &str, timeout_ms: u64) -> Result<String, String> {
    let (status, text, _) = post(url, body, Duration::from_millis(timeout_ms.clamp(1_000, 120_000)))?;
    if status != 200 {
        return Err(format!("HTTP {status} from {url}"));
    }
    Ok(text)
}

// ------------------------------------------------------------------------------------------------ LEZ's JSON-RPC

/// LEZ's sequencer through the network's gateway. A gateway limits requests per address (HTTP 429, Retry-After) and
/// may answer 502/503 while the sequencer restarts: the call waits and tries again, at most four times and never past
/// the call's deadline (nothing reached the sequencer on such an answer, so a resend of `sendTransaction` is safe).
#[derive(Clone)]
pub(crate) struct Lez {
    pub url: String,
}

impl Lez {
    pub(crate) fn call(&self, method: &str, params: Value) -> Result<Value, String> {
        let (status, text) = self.exchange(method, 1, &request(1, method, &params).to_string())?;
        if status != 200 {
            return Err(format!("{method}: HTTP {status} from the network's RPC"));
        }
        let v: Value = serde_json::from_str(&text).map_err(|e| format!("{method}: the answer is not JSON: {e}"))?;
        if let Some(e) = v.get("error").filter(|e| !e.is_null()) {
            return Err(format!("{method}: {}", e["message"].as_str().map_or_else(|| e.to_string(), str::to_string)));
        }
        Ok(v["result"].clone())
    }

    /// `method` for each of `params`, in their order, in one request (a JSON-RPC batch, which LEZ's RPC answers): at two
    /// requests a second a dozen accounts read one by one would take half of what a call may take. An RPC that does not
    /// answer all of them so is asked one by one.
    fn each(&self, method: &str, params: Vec<Value>) -> Result<Vec<Value>, String> {
        if params.len() > 1 {
            let batch = Value::Array(params.iter().enumerate().map(|(id, p)| request(id, method, p)).collect());
            let (status, text) = self.exchange(method, params.len(), &batch.to_string())?;
            let mut answers = vec![None; params.len()];
            if let (200, Ok(Value::Array(list))) = (status, serde_json::from_str(&text)) {
                for a in list.iter().filter(|a| a["error"].is_null()) {
                    if let Some(place) = a["id"].as_u64().and_then(|id| answers.get_mut(id as usize)) {
                        *place = a.get("result").cloned();
                    }
                }
            }
            if let Some(all) = answers.into_iter().collect() {
                return Ok(all);
            }
        }
        params.into_iter().map(|p| self.call(method, p)).collect()
    }

    /// One HTTP request, `body` holding `calls` JSON-RPC calls of `method`: on 429/502/503 it waits and tries again, at most
    /// four times; the last answer's HTTP status and body.
    fn exchange(&self, method: &str, calls: usize, body: &str) -> Result<(u16, String), String> {
        for attempt in 0..5u32 {
            pace(&self.url);
            for _ in 0..calls {
                crate::outcalls::count(crate::outcalls::LEZ_RPC, method);
            }
            let (status, text, retry) = post(&self.url, body, TIMEOUT)?;
            if matches!(status, 429 | 502 | 503) && attempt < 4 {
                let wait = Duration::from_millis(retry.map_or(600 * 2u64.pow(attempt), |s| s.saturating_mul(1000)).min(10_000));
                if budget(Duration::MAX)? < wait + Duration::from_millis(250) {
                    return Err(format!("{method}: the network's RPC asks to wait {} s, more than this call has left: try again", wait.as_secs().max(1)));
                }
                std::thread::sleep(wait);
                continue;
            }
            return Ok((status, text));
        }
        Err(format!("{method}: the network's RPC kept asking to wait"))
    }

    pub(crate) fn head(&self) -> Result<u64, String> {
        self.call("getLastBlockId", json!([]))?.as_u64().ok_or_else(|| "getLastBlockId: not a number".into())
    }

    pub(crate) fn account(&self, id: &[u8; 32]) -> Result<Value, String> {
        self.call("getAccount", json!([lezkey::id_string(id)]))
    }

    /// The account's actor state under `program`, if it has one.
    pub(crate) fn state_of(&self, account: &[u8; 32], program: &[u8; 32]) -> Result<Option<Vec<u8>>, String> {
        let a = self.account(account)?;
        state_bytes(&a["data"]["actor_states"][lezkey::id_string(program)])
    }

    pub(crate) fn state(&self, actor: &WActor) -> Result<Option<Vec<u8>>, String> {
        self.state_of(actor.account_id.value(), actor.program_account_id.value())
    }

    /// The state of each of `actors`, in their order.
    fn states(&self, actors: &[WActor]) -> Result<Vec<Option<Vec<u8>>>, String> {
        let accounts = self.each("getAccount", actors.iter().map(|a| json!([lezkey::id_string(a.account_id.value())])).collect())?;
        let program = |a: &WActor| lezkey::id_string(a.program_account_id.value());
        accounts.iter().zip(actors).map(|(account, a)| state_bytes(&account["data"]["actor_states"][program(a)])).collect()
    }

    pub(crate) fn balance(&self, id: &[u8; 32]) -> Result<u128, String> {
        amount(&self.call("getAccountBalance", json!([lezkey::id_string(id)]))?, "getAccountBalance")
    }

    pub(crate) fn nonce(&self, id: &[u8; 32]) -> Result<u128, String> {
        let v = self.call("getAccountsNonces", json!([[lezkey::id_string(id)]]))?;
        amount(&v[0], "getAccountsNonces")
    }

    pub(crate) fn base_fees(&self) -> Result<(u128, u128), String> {
        let f = self.call("getFeeState", json!([]))?;
        Ok((amount(&f["base_fee_exec"], "base_fee_exec")?, amount(&f["base_fee_stor"], "base_fee_stor")?))
    }

    /// The zone every signature is bound to from v0.4.1 (LEZ #1168): the network's, as its `getZoneId` serves it. A
    /// network whose zone cannot be read is not signed for, rather than signed for zeros.
    #[cfg(feature = "lez-041")]
    pub(crate) fn zone(&self) -> Result<[u8; 32], String> {
        let z = self.call("getZoneId", json!([]))?;
        let s = z.as_str().ok_or("getZoneId: not a zone id")?;
        crate::unhex(s)?.try_into().map_err(|_| "getZoneId: not a 32-byte zone id".to_string())
    }

    /// The block that holds a transaction, once it is in one.
    pub(crate) fn block_of(&self, hash: &str) -> Result<Option<u64>, String> {
        let t = self.call("getTransaction", json!([hash]))?;
        Ok(match &t {
            Value::Null => None,
            Value::Array(a) => a.get(1).and_then(Value::as_u64),
            _ => t["block_id"].as_u64(),
        })
    }

    /// One block's bytes.
    fn block(&self, id: u64) -> Result<Vec<u8>, String> {
        use base64::Engine as _;
        let blocks = self.call("getBlockRange", json!([id, id]))?;
        let b = blocks.get(0).and_then(Value::as_str).ok_or_else(|| format!("the network's RPC gave no block {id}"))?;
        base64::engine::general_purpose::STANDARD.decode(b).map_err(|_| format!("block {id} is not base64"))
    }

    /// Whether the network applied the transaction `hash`, which is in block `id`, and what says so: the block, which names
    /// its reverted transactions. The state after the call does not tell: a call can be applied and change nothing (a
    /// `Tick` at a time already read), and a reverted one can stand beside another that changed the same account. Only
    /// when that block cannot be read, `by_state` is asked.
    fn applied(&self, id: u64, hash: &str, by_state: impl FnOnce() -> Result<Option<bool>, String>) -> Result<(Option<bool>, &'static str), String> {
        let name: Hash = fixed(&json!(hash), "the transaction's hash")?;
        for wait_s in [1, 2, 0] {
            if let Ok(Some(reverted)) = self.block(id).and_then(|b| zone::reverted_in(&b, id, &name)) {
                return Ok((Some(!reverted), "what its block says of it (getBlockRange)"));
            }
            std::thread::sleep(Duration::from_secs(wait_s));
        }
        Ok((by_state()?, "the state it writes (getAccount): its block could not be read"))
    }
}

/// What became of a call that is in a block.
fn outcome(what: &str, block: u64, hash: &str, applied: Option<bool>) -> String {
    let reverted = if applied == Some(false) { ": reverted there, nothing changed but the fee" } else { "" };
    format!("{what} (block {block}, transaction {hash}){reverted}")
}

/// One JSON-RPC call.
fn request(id: usize, method: &str, params: &Value) -> Value {
    json!({ "jsonrpc": "2.0", "id": id, "method": method, "params": params })
}

/// An actor state as the RPC gives it: bytes (each 0..=255) or base64; anything else is refused.
fn state_bytes(v: &Value) -> Result<Option<Vec<u8>>, String> {
    match v {
        Value::Null => Ok(None),
        Value::Array(bytes) => Ok(Some(
            bytes.iter().map(|b| b.as_u64().filter(|x| *x < 256).map(|x| x as u8)).collect::<Option<Vec<u8>>>().ok_or("an actor state that is not bytes")?,
        )),
        Value::String(s) => {
            use base64::Engine as _;
            Ok(Some(base64::engine::general_purpose::STANDARD.decode(s).map_err(|_| "an actor state that is not base64")?))
        }
        _ => Err("an actor state in an unknown form".into()),
    }
}

/// An amount the RPC sends as a JSON number or a decimal string.
fn amount(v: &Value, what: &str) -> Result<u128, String> {
    match v {
        Value::Number(n) => n.as_u64().map(u128::from).ok_or_else(|| format!("{what}: not an amount")),
        Value::String(s) => s.parse::<u128>().map_err(|_| format!("{what}: not an amount")),
        _ => Err(format!("{what}: no amount")),
    }
}

// ------------------------------------------------------------------------------------------------ the session

/// The bridge keys (two HMAC-SHA256 states keyed with kAuth and kView: plain data, no heap, no destructor of their
/// own), overwritten when the session ends: the bridge core's `BridgeKeys` has no zeroize.
struct WipedKeys(Box<std::mem::ManuallyDrop<BridgeKeys>>);

const _: () = assert!(!std::mem::needs_drop::<BridgeKeys>());

impl WipedKeys {
    fn new(k: BridgeKeys) -> Self {
        Self(Box::new(std::mem::ManuallyDrop::new(k)))
    }

    fn wipe(&mut self) {
        let p: *mut BridgeKeys = &mut **self.0;
        // SAFETY: `p` is the box's live value, borrowed exclusively here; any byte pattern is a valid `MaybeUninit<u8>`.
        // The value is not read again (wipe runs only on drop) and has no destructor (`ManuallyDrop`, and the assertion
        // above), so nothing observes the zeroed bytes as a `BridgeKeys`.
        let bytes = unsafe { std::slice::from_raw_parts_mut(p.cast::<std::mem::MaybeUninit<u8>>(), std::mem::size_of::<BridgeKeys>()) };
        zeroize::Zeroize::zeroize(bytes);
    }
}

impl Drop for WipedKeys {
    fn drop(&mut self) {
        self.wipe();
    }
}

impl std::ops::Deref for WipedKeys {
    type Target = BridgeKeys;
    fn deref(&self) -> &BridgeKeys {
        &self.0
    }
}

/// The counters of the calls accepted (a window of 64 below the highest): no call is accepted twice.
#[derive(Default)]
struct Seen {
    max: u64,
    bits: u64,
}

impl Seen {
    fn accept(&mut self, n: u64) -> bool {
        if n == 0 {
            return false;
        }
        if n > self.max {
            let shift = n - self.max;
            self.bits = if shift >= 64 { 0 } else { self.bits << shift };
            self.bits |= 1;
            self.max = n;
            return true;
        }
        let d = self.max - n;
        if d >= 64 || self.bits & (1u64 << d) != 0 {
            return false;
        }
        self.bits |= 1u64 << d;
        true
    }
}

/// A LEZ transaction built for the person's approval and not yet signed.
struct Pending {
    id: String,
    kind: &'static str,
    /// The message's borsh, its fee ceiling included: what is signed.
    bytes: Vec<u8>,
    #[cfg(not(feature = "lez-040"))]
    signers: Vec<[u8; 32]>,
    /// What each signer signs: the message's hash up to LEZ v0.4.0-rc3; on v0.4.0 the keyed hash over the message and
    /// every signer's next key state.
    hash: [u8; 32],
    /// The signers' nonces, in account-id order (a v0.4.0 witness entry is made with the key of its signer's nonce).
    #[cfg(feature = "lez-040")]
    nonces: Vec<([u8; 32], u128)>,
    expect: Option<WActor>,
    /// An actor the call changes (a LEZ admin call's configuration or token gate) and its state when the call was
    /// prepared: changed means applied.
    changed: Option<(WActor, Option<Vec<u8>>)>,
    what: String,
    payer: u32,
    max_fee: u128,
    /// The step's reply, completed once the transaction is in a block.
    reply: Value,
    /// The public account whose bridge holding the reply reads again afterwards.
    holding_of: u32,
    /// A private call: executed, proven and sent by LEZ's wallet in lez_core (nothing of it is signed here).
    private: Option<PrivateSend>,
    made: Instant,
}

/// A private call waiting for approval: what LEZ's wallet in lez_core is asked to execute, prove and send.
struct PrivateSend {
    message_hex: String,
    accounts: Value,
    root_index: u64,
    program_hex: String,
    /// The most fee (10^-9 LGO) the call may reserve, as approved: lez_core's dry run must stay under it.
    ceiling: u128,
    /// The most gas (cycles of its public part) it may use, as approved.
    gas_ceiling: u64,
}

/// The bridge program's binary this machine's settings name (`host.program_bin`): its bytes and its image id (or why it
/// has none).
struct ProgramBin {
    path: String,
    elf: Vec<u8>,
    image: Result<[u8; 32], String>,
}

/// The two histories a session reads from their first block on, each by a thread of its own ([`read_on`]).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum What {
    /// The zone's blocks ([`read_zone`]).
    Zone,
    /// The vault's events on Ethereum ([`vault_with_logs`]).
    Vault,
}

/// The reading of one history.
#[derive(Default)]
struct Run {
    /// The last block it goes to.
    to: u64,
    /// A thread is at it.
    reading: bool,
    /// A call waits for the whole of it: the thread does not hold back.
    hurry: bool,
    /// Why the last reading stopped short.
    trouble: Option<String>,
    /// How often the chain behind the RPC was another one than before, so that the reading began again.
    moved: u32,
}

/// The zone's history the session has read so far ([`read_zone`]).
struct History {
    /// The first block a reading starts at (the deployment's [`Deployment::lez_from_block`]).
    first: u64,
    scan: zone::Scan,
    /// How many blocks the next request asks for: halved when the RPC refuses a range, doubled after one it answers.
    span: u64,
    run: Run,
}

impl History {
    /// To be read from block `first` to `to`.
    fn new(first: u64, to: u64) -> Self {
        let first = first.max(1);
        Self { first, scan: zone::Scan::starting_at(first), span: FIRST_SPAN, run: Run { to, ..Run::default() } }
    }
}

/// The vault's events the session has read so far ([`vault_with_logs`]): their logs before block `next`.
struct VaultLogs {
    first: u64,
    next: u64,
    /// The last block read and its hash: while the chain has this block, nothing before it has changed.
    last: Option<(u64, String)>,
    logs: Vec<Value>,
    run: Run,
}

impl VaultLogs {
    /// To be read from block `first` to `to`.
    fn new(first: u64, to: u64) -> Self {
        Self { first, next: first, last: None, logs: Vec::new(), run: Run { to, ..Run::default() } }
    }
}

/// The RISC Zero image id of a guest program: what the zone's program account carries.
fn program_image(elf: &[u8]) -> Result<[u8; 32], String> {
    #[cfg(test)]
    if let Some(f) = *tests::IMAGE_OF.lock().unwrap() {
        return f(elf);
    }
    ferrata_wallet::release::image_id_of(elf)
}

fn eth_via_url(e: &EthVia) -> Value {
    match e {
        EthVia::Http(u) => json!(u),
        EthVia::Module => Value::Null,
    }
}

struct Net {
    /// Which session of this process it is: what a thread read for one never lands in another.
    id: u64,
    lez: Lez,
    faucet: Option<String>,
    program: AccountId,
    cid: Hash,
    vault: [u8; 20],
    chain_id: u64,
    /// The session's Ethereum path (`rpc.rs`): eth_rpc_module's route for the chain, or the module's own client.
    eth: Value,
    from_block: u64,
    /// The deployment's bridge image id: a private call's program binary must run it.
    image: [u8; 32],
    program_bin: Option<ProgramBin>,
    /// The session's private accounts (ids), /0 first: LEZ's wallet in lez_core must hold /0.
    private: Vec<[u8; 32]>,
    history: History,
    vault_logs: VaultLogs,
    /// Every burn counter below it may have been published by this session: its burns are signed or proven from here on.
    burns_from: u64,
    /// The deployment's bridge program, by its recorded image id (which the network's program account carries: checked
    /// at open): the layout its claims are built in.
    bridge: BridgeProgram,
    accounts: Vec<PublicAccount>,
    keys: WipedKeys,
    /// LEZ v0.4.1 (LEZ #1168): the deployment's zone pin (`Deployment::zone_id`), as this session signs: held to the
    /// network's zone at every signature, not only at open (`zone_to_sign`) — the open's own check read it once, and a
    /// chain that moved since behind the same endpoint is another chain. `None`: the deployment names no zone (the rc
    /// and v0.4.0 ones never did), so the session signs for the network's zone, as before this field.
    #[cfg(feature = "lez-041")]
    zone: Option<[u8; 32]>,
    /// The view's channel (`seal.rs`): the calls' MAC key.
    channel: seal::Keys,
    seen: Seen,
    last_call: Instant,
    pending: Option<Pending>,
    account0: String,
}

static NET: Mutex<Option<Net>> = Mutex::new(None);

/// How many sessions this process has opened ([`Net::id`]).
static SESSIONS: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);

/// The session, also after a panic elsewhere held its lock: closing it must always work.
fn lock_net() -> MutexGuard<'static, Option<Net>> {
    NET.lock().unwrap_or_else(|p| p.into_inner())
}

fn with<T>(f: impl FnOnce(&Net) -> Result<T, String>) -> Result<T, String> {
    let g = lock_net();
    f(g.as_ref().ok_or("no network session: open one first")?)
}

fn with_mut<T>(f: impl FnOnce(&mut Net) -> Result<T, String>) -> Result<T, String> {
    let mut g = lock_net();
    f(g.as_mut().ok_or("no network session: open one first")?)
}

/// Makes this process non-dumpable (Linux): no core dump of it, and no other process of the person can read its memory
/// (ptrace, /proc/PID/mem). Called at seal_key, before any secret arrives, and at open; it stays so.
pub(crate) fn not_dumpable() {
    #[cfg(target_os = "linux")]
    // SAFETY: prctl(PR_SET_DUMPABLE, 0) changes only this process's own attribute and touches no memory.
    unsafe {
        libc::prctl(libc::PR_SET_DUMPABLE, 0, 0, 0, 0);
    }
}

/// Whether a network session is open.
pub(crate) fn is_open() -> bool {
    lock_net().is_some()
}

/// The open session's public account /0 (base58): every reply names it, and the view checks it is the one it opened.
pub(crate) fn account0() -> Option<String> {
    lock_net().as_ref().map(|n| n.account0.clone())
}

/// Ends the session: its keys are wiped as they are dropped. Whether one was open.
pub(crate) fn close() -> bool {
    lock_net().take().is_some()
}

/// Ends a session nobody has called for [`IDLE`]. Whether it did.
pub(crate) fn expire_idle() -> bool {
    let mut g = lock_net();
    if g.as_ref().is_some_and(|n| n.last_call.elapsed() >= idle_limit()) {
        *g = None;
        return true;
    }
    false
}

fn idle_limit() -> Duration {
    #[cfg(test)]
    {
        let ms = tests::IDLE_MS.load(std::sync::atomic::Ordering::SeqCst);
        if ms > 0 {
            return Duration::from_millis(ms);
        }
    }
    IDLE
}

/// Accepts call `n` of the session if its MAC holds under the view's key and `n` was not used before.
pub(crate) fn verify_call(n: u64, body: &str, tag: &[u8]) -> Result<(), String> {
    with_mut(|s| {
        if !s.channel.verify_call(n, body, tag) {
            return Err("refused: the call's MAC does not hold: only the view that opened this network session can call it".into());
        }
        if !s.seen.accept(n) {
            return Err(format!("refused: call {n} of this session was made already (a replay)"));
        }
        s.last_call = Instant::now();
        Ok(())
    })
}

/// The session's bridge keys, for `crate::keys` within one verified call of the view (`crate::with_session_keys`):
/// borrowed under the session's lock, never copied out. A caller holding it must not call back into this module's
/// session functions.
pub(crate) struct SessionKeys(MutexGuard<'static, Option<Net>>);

impl std::ops::Deref for SessionKeys {
    type Target = BridgeKeys;
    fn deref(&self) -> &BridgeKeys {
        &self.0.as_ref().expect("a SessionKeys holds an open session").keys
    }
}

pub(crate) fn session_keys() -> Result<SessionKeys, String> {
    let g = lock_net();
    if g.is_none() {
        return Err("no network session: open one first".into());
    }
    Ok(SessionKeys(g))
}

fn same_hex(a: &str, b: &str) -> bool {
    a.trim_start_matches("0x").eq_ignore_ascii_case(b.trim_start_matches("0x"))
}

fn eip55_upper(lower_hex: &str) -> Vec<bool> {
    use tiny_keccak::Hasher as _;
    let mut k = tiny_keccak::Keccak::v256();
    let mut d = [0u8; 32];
    k.update(lower_hex.as_bytes());
    k.finalize(&mut d);
    (0..lower_hex.len()).map(|i| ((d[i / 2] >> (if i % 2 == 0 { 4 } else { 0 })) & 0xf) >= 8).collect()
}

/// The EIP-55 (checksummed) form of an address.
pub(crate) fn eip55(a: &[u8; 20]) -> String {
    let lower = hex(a)[2..].to_string();
    let upper = eip55_upper(&lower);
    let mut out = String::from("0x");
    for (c, up) in lower.chars().zip(upper) {
        out.push(if up { c.to_ascii_uppercase() } else { c });
    }
    out
}

/// An Ethereum address, `0x` and 40 hex digits; a mixed-case one must pass EIP-55 (as the web wallet requires).
pub(crate) fn address(s: &str, what: &str) -> Result<[u8; 20], String> {
    let t = s.trim();
    let h = t.strip_prefix("0x").ok_or_else(|| format!("{what}: an address starts with 0x"))?;
    let b: [u8; 20] = unhex(h).ok().and_then(|v| v.try_into().ok()).ok_or_else(|| format!("{what}: 40 hex digits after 0x"))?;
    if h.chars().any(|c| c.is_ascii_uppercase()) && h.chars().any(|c| c.is_ascii_lowercase()) && eip55(&b)[2..] != *h {
        return Err(format!("{what}: {t} fails its EIP-55 checksum (a mistyped character?)"));
    }
    if b == [0u8; 20] {
        return Err(format!("{what}: the zero address"));
    }
    Ok(b)
}

/// An address the funds go to, which must be typed or pasted in its checksummed (EIP-55) form, as wallets show it: a
/// mistyped character is then caught before anything is signed (an all-lower- or all-upper-case address carries no
/// checksum). An address without a letter (no checksum is possible) is taken as it is.
pub(crate) fn checksummed_address(s: &str, what: &str) -> Result<[u8; 20], String> {
    let t = s.trim();
    if t.is_empty() {
        return Err(format!("{what}: enter the Ethereum address the release pays (yours, as your wallet shows it): there is no default"));
    }
    let b = address(t, what)?;
    let h = &t[2..];
    if h.chars().any(|c| c.is_ascii_alphabetic()) && eip55(&b)[2..] != *h {
        return Err(format!("{what}: enter the address in its checksummed form (EIP-55, upper and lower case as your wallet shows it), so that a mistyped character is caught: {}", eip55(&b)));
    }
    Ok(b)
}

/// How the session reaches Ethereum: through Logos Core's `eth_rpc_module` (its endpoint for the deployment's chain:
/// every vault read; the session's Ethereum sends then go through `tx_sender_module`, each approved by the person in the
/// Logos signer), or through the module's own client at an endpoint the person chose (reads only: no Ethereum send on
/// that path, the module holds no Ethereum key).
#[derive(Clone, Debug)]
pub(crate) enum EthVia {
    Module,
    Http(String),
}

impl EthVia {
    /// The session's `eth` path (`rpc.rs`) for the deployment's chain.
    pub(crate) fn path(&self, chain_id: u64) -> Value {
        match self {
            EthVia::Module => json!({ "via": "eth_rpc_module", "chain_id": chain_id }),
            EthVia::Http(url) => json!({ "via": "http", "rpc_url": url }),
        }
    }

    fn label(&self, chain_id: u64) -> String {
        match self {
            EthVia::Module => format!("Logos Core's eth_rpc_module (its endpoint for chain {chain_id})"),
            EthVia::Http(url) => url.clone(),
        }
    }
}

/// What the network checks at open found: the deployment (and where the module has it from), its endpoints, and what
/// was read.
pub(crate) struct Checked {
    dep: &'static Deployment,
    /// Where the module has the deployment from: [`COMPILED_IN`], or [`FROM_THIS_MACHINE`].
    source: &'static str,
    lez: Lez,
    /// The test network gateway's faucet; none for a bare LEZ RPC address (`lez_rpc`).
    faucet: Option<String>,
    /// The session's Ethereum path (`rpc.rs`), as checked.
    eth: Value,
    vault: [u8; 20],
    cid: Hash,
    program: AccountId,
    head: u64,
    eth_block: u64,
    checks: Vec<String>,
}

/// What [`check_deployment`] read.
struct Read {
    vault: [u8; 20],
    cid: Hash,
    program: AccountId,
    head: u64,
    eth_block: u64,
    eth: Value,
}

#[cfg(not(feature = "lez-040"))]
fn pda_evidence(program: [u8; 32], seed: [u8; 32]) -> Evidence {
    Evidence::Pda { program, seed }
}

#[cfg(feature = "lez-040")]
fn pda_evidence(program: [u8; 32], seed: [u8; 32]) -> Evidence040 {
    Evidence040::Pda { program, seed }
}

/// Whether a sequencer runs LEZ v0.4.0, read from its answer to `getSequencerStatus` (the rule of the ferrata CLI's
/// cli/src/lezver.rs): LEZ v0.4.0's answers it (its state, or its not-online error -31902); an earlier one answers
/// -32601, method not found (the test network's gateway too, with HTTP 403); any other answer names no version, and the
/// network is refused before anything is signed.
fn network_runs_v040(lez: &Lez) -> Result<bool, String> {
    let rpc = &lez.url;
    let (status, text) = lez.exchange("getSequencerStatus", 1, &request(1, "getSequencerStatus", &json!([])).to_string())?;
    let unknown = |what: String| format!("the LEZ sequencer {rpc} answered getSequencerStatus with {what}: its LEZ version is unknown; refused before anything was signed or sent");
    let reply: Value = serde_json::from_str(&text).map_err(|_| unknown(format!("HTTP {status} and no JSON-RPC reply")))?;
    match reply.pointer("/error/code").and_then(Value::as_i64) {
        Some(-31902) => Ok(true),
        Some(-32601) => Ok(false),
        Some(code) => Err(unknown(format!("error {code}"))),
        None if (200..300).contains(&status)
            && matches!(reply.pointer("/result/state").and_then(Value::as_str), Some("online" | "bootstrapping")) => Ok(true),
        None => Err(unknown(format!("HTTP {status} and neither a sequencer status nor an error"))),
    }
}

/// Whether a sequencer that serves getSequencerStatus (LEZ v0.4.0 or later) runs v0.4.1, read from its answer to
/// `getZoneId` (the rule of the ferrata CLI's cli/src/lezver.rs `classify_zone`): v0.4.1 serves it (LEZ #1168 bound every
/// signature to the zone it returns, 64 hex digits, no prefix; a `0x` in front is taken too) and, while it bootstraps,
/// answers it with its not-online error -31902; v0.4.0 answers -32601, method not found; any other answer names no
/// version, and the network is refused before anything is signed.
fn network_runs_v041(lez: &Lez) -> Result<bool, String> {
    let rpc = &lez.url;
    let (status, text) = lez.exchange("getZoneId", 1, &request(1, "getZoneId", &json!([])).to_string())?;
    let unknown = |what: String| format!("the LEZ sequencer {rpc} answered getZoneId with {what}: its LEZ version is unknown; refused before anything was signed or sent");
    let reply: Value = serde_json::from_str(&text).map_err(|_| unknown(format!("HTTP {status} and no JSON-RPC reply")))?;
    match reply.pointer("/error/code").and_then(Value::as_i64) {
        Some(-32601) => Ok(false),
        Some(-31902) => Ok(true),
        Some(code) => Err(unknown(format!("error {code}"))),
        None => {
            let zone = reply.pointer("/result").and_then(Value::as_str).map(|z| z.strip_prefix("0x").unwrap_or(z));
            if (200..300).contains(&status) && zone.is_some_and(|z| z.len() == 64 && z.bytes().all(|b| b.is_ascii_hexdigit())) {
                Ok(true)
            } else {
                Err(unknown(format!("HTTP {status} and neither a zone id nor an error")))
            }
        }
    }
}

/// The LEZ tag a `lez-040` build of this module signs for: v0.4.1 under `lez-041`, else v0.4.0.
const BUILT_FOR_040: &str = if cfg!(feature = "lez-041") { "v0.4.1" } else { "v0.4.0" };

/// The network's LEZ must be the one this module signs for, checked at open on every build: a v0.4.1 build signs for
/// the network's zone (LEZ #1168), a v0.4.0 build in v0.4.0's format with no zone, a release candidate's build (the test
/// network's) in the earlier format, and a sequencer refuses another format only after the person has signed. A
/// v0.4.0 or v0.4.1 build also asks `getZoneId`, which tells the two apart (both serve getSequencerStatus). The line for
/// the open's checks, or the refusal.
fn network_runs_our_lez(lez: &Lez) -> Result<&'static str, String> {
    let rpc = &lez.url;
    let v040_or_later = network_runs_v040(lez)?;
    if !cfg!(feature = "lez-040") {
        return if v040_or_later {
            Err(format!(
                "refused before anything was signed or sent: this module is built for a LEZ before v0.4.0 (the test network's \
                 release candidates), but the sequencer at {rpc} runs LEZ v0.4.0 (it serves getSequencerStatus); use the module \
                 built for LEZ v0.4.0"
            ))
        } else {
            Ok("LEZ: the network's sequencer runs a LEZ before v0.4.0 (it does not serve getSequencerStatus), as this module is built for")
        };
    }
    if !v040_or_later {
        return Err(format!(
            "refused before anything was signed or sent: this module is built for LEZ {BUILT_FOR_040}, but the sequencer at {rpc} runs a LEZ \
             before v0.4.0 (it does not serve getSequencerStatus, which v0.4.0 added); use the module built for that network's LEZ"
        ));
    }
    match (cfg!(feature = "lez-041"), network_runs_v041(lez)?) {
        (false, false) => Ok("LEZ: the network's sequencer runs LEZ v0.4.0 (it serves getSequencerStatus), as this module is built for"),
        (true, true) => Ok("LEZ: the network's sequencer runs LEZ v0.4.1 (it serves getZoneId), as this module is built for"),
        (false, true) => Err(format!(
            "refused before anything was signed or sent: this module is built for LEZ v0.4.0, but the sequencer at {rpc} runs LEZ \
             v0.4.1 (it serves getZoneId, which v0.4.1 added: its signatures are bound to the network's zone); use the module \
             built for LEZ v0.4.1"
        )),
        (true, false) => Err(format!(
            "refused before anything was signed or sent: this module is built for LEZ v0.4.1, but the sequencer at {rpc} runs LEZ \
             v0.4.0 (it does not serve getZoneId, which v0.4.1 added); use the module built for LEZ v0.4.0"
        )),
    }
}

/// LEZ v0.4.1 (LEZ #1168): a deployment that names its zone ([`Deployment::zone_id`]) pins it, checked at open against
/// the network's `getZoneId` before anything is signed: every signature the session makes is bound to the zone its
/// chain runs in, so another zone — a re-genesis, a wrong endpoint — is another chain, whose transactions this module's
/// deployment does not sign. The line for the open's checks, or the refusal. A deployment that names none checks
/// nothing (the rc and v0.4.0 ones never did: their signatures bind no zone).
#[cfg(feature = "lez-041")]
fn deployment_zone(dep: &Deployment, lez: &Lez) -> Result<String, String> {
    let want = dep.zone_id.expect("the caller checked: the deployment names its zone");
    let pinned: [u8; 32] = fixed(&json!(want), "the deployment's zone id")?;
    let zone = lez.zone()?;
    if zone != pinned {
        return Err(format!(
            "refused before anything was signed or sent: this module serves {}, whose zone is {}, but the \
             sequencer at {} answers zone {}: another chain (a re-genesis, or another endpoint); use the module built \
             for that network's deployment",
            dep.name, hex(&pinned), lez.url, hex(&zone)
        ));
    }
    Ok(format!("LEZ: the network's zone is {}, the one this module's deployment pins (every signature is bound to it, LEZ #1168)", hex(&pinned)))
}

/// The zone a signature of this session is bound to (LEZ v0.4.1, LEZ #1168): the network's, read now — at every
/// signature, not only at open ([`deployment_zone`] read it there once) — and held to the deployment's pin
/// ([`Net::zone`]): the zone may move behind the same endpoint after the open (a re-genesis, another endpoint behind a
/// balancer), and a chain that moved is another chain, whose transactions this deployment does not sign. A deployment
/// that names no zone signs for the network's, as before this check.
#[cfg(feature = "lez-041")]
fn zone_to_sign(lez: &Lez) -> Result<[u8; 32], String> {
    let zone = lez.zone()?;
    with(|n| match n.zone {
        Some(pinned) if zone != pinned => Err(format!(
            "refused before anything was signed or sent: the deployment this session serves pins zone {}, but the \
             sequencer at {} answers zone {}: another chain (the zone moved since the session opened: a re-genesis, or \
             another endpoint); open the network again",
            hex(&pinned),
            lez.url,
            hex(&zone)
        )),
        _ => Ok(zone),
    })
}

/// The network's configuration, the vault on Ethereum and the bridge on LEZ, checked against [`KNOWN`] (the file's
/// comment says what each is).
fn check_network(base: &str, eth: &EthVia) -> Result<Checked, String> {
    #[cfg(test)]
    if tests::SKIP_CHECKS.load(std::sync::atomic::Ordering::SeqCst) {
        return tests::checked_stand_in(base).map(|mut c| {
            c.eth = eth.path(c.dep.evm_chain_id);
            c
        });
    }
    let mut checks = Vec::new();
    // 1. The network's own configuration must name a deployment this module knows, field by field.
    let (status, text) = get(&format!("{base}/wallet/config.json"))?;
    if status != 200 {
        return Err(format!("{base}/wallet/config.json: HTTP {status} (is this a Ferrata test network's address?)"));
    }
    let cfg: Value = serde_json::from_str(&text).map_err(|_| format!("{base}/wallet/config.json is not JSON"))?;
    let b = &cfg["bridge"];
    let program_b58 = b["program"].as_str().ok_or("the network's configuration names no bridge program")?;
    let dep = KNOWN.iter().find(|d| d.bridge_program == program_b58).ok_or_else(|| {
        format!(
            "unknown program id {program_b58}: this module serves only {} (bridge program {}); refused",
            KNOWN[0].name, KNOWN[0].bridge_program
        )
    })?;
    for (key, want) in [("configId", dep.config_id), ("vault", dep.vault)] {
        let got = b[key].as_str().unwrap_or("");
        if !same_hex(got, want) {
            return Err(format!("the network's configuration names {key} {got}, not the one this module knows for bridge program {program_b58} (0x{want}); refused"));
        }
    }
    if b["evmChainId"].as_u64() != Some(dep.evm_chain_id) {
        return Err(format!("the network's configuration names chain {}, not {} (Sepolia); refused", b["evmChainId"], dep.evm_chain_id));
    }
    if b["lezReady"] == false {
        return Err("the network says its bridge is not set up yet (lezReady: false)".into());
    }
    checks.push(format!("the network's configuration names {} (program, configuration, vault, chain)", dep.name));
    let lez = Lez { url: same_origin(base, cfg["rpc"].as_str().unwrap_or("/rpc"), "its RPC")? };
    checks.push(network_runs_our_lez(&lez)?.into());
    // LEZ v0.4.1 (LEZ #1168): a deployment that names its zone pins it (the rc and v0.4.0 ones name none, and this
    // whole check is compiled out on their builds).
    #[cfg(feature = "lez-041")]
    if dep.zone_id.is_some() {
        checks.push(deployment_zone(dep, &lez)?);
    }
    let faucet = same_origin(base, cfg["faucet"].as_str().unwrap_or("/faucet"), "its faucet")?;
    let r = check_deployment(dep, &lez, eth, &mut checks)?;
    Ok(Checked { dep, source: COMPILED_IN, lez, faucet: Some(faucet), eth: r.eth, vault: r.vault, cid: r.cid, program: r.program,
                 head: r.head, eth_block: r.eth_block, checks })
}

/// A bare LEZ RPC address (`lez_rpc`, LEZ v0.4.1): no gateway and no `/wallet/config.json`. The sequencer must run this
/// module's LEZ; the deployment is the one that runs in the network's zone (`getZoneId`, LEZ #1168: every signature is
/// bound to it), one this module ships ([`KNOWN`]) or one this machine's settings name ([`DEPLOYMENT_ENV`], said so in
/// the checks), then checked as through a gateway ([`check_deployment`]). No faucet.
fn check_lez_rpc(rpc: &str, eth: &EthVia) -> Result<Checked, String> {
    #[cfg(test)]
    if tests::SKIP_CHECKS.load(std::sync::atomic::Ordering::SeqCst) {
        return tests::checked_stand_in_rpc(rpc).map(|mut c| {
            c.eth = eth.path(c.dep.evm_chain_id);
            c
        });
    }
    let lez = Lez { url: rpc.to_string() };
    let mut checks = vec![format!("LEZ: {rpc} is a bare LEZ RPC address (no gateway, no /wallet/config.json): the deployment is found by the network's zone")];
    checks.push(network_runs_our_lez(&lez)?.into());
    let (dep, source, line) = deployment_in_zone(&lez)?;
    checks.push(line);
    let r = check_deployment(dep, &lez, eth, &mut checks)?;
    Ok(Checked { dep, source, lez, faucet: None, eth: r.eth, vault: r.vault, cid: r.cid, program: r.program, head: r.head,
                 eth_block: r.eth_block, checks })
}

/// The deployment that runs in the network's zone, where the module has it from, and the line for the open's checks.
#[cfg(feature = "lez-041")]
fn deployment_in_zone(lez: &Lez) -> Result<(&'static Deployment, &'static str, String), String> {
    let zone = lez.zone()?;
    let (dep, source) = deployment_by_zone(&zone)?;
    let line = format!("LEZ: the network's zone is {}: {} ({source}); every signature of this session is bound to this zone (LEZ #1168)", hex(&zone), dep.name);
    Ok((dep, source, line))
}

#[cfg(not(feature = "lez-041"))]
fn deployment_in_zone(lez: &Lez) -> Result<(&'static Deployment, &'static str, String), String> {
    Err(format!(
        "refused before anything was signed or sent: a bare LEZ RPC address ({}) is opened by the module built for LEZ v0.4.1, \
         which finds the deployment by the network's zone (getZoneId, LEZ #1168); open the test network's address instead",
        lez.url
    ))
}

/// The deployment checked against the chains: on Ethereum the chain and the vault holding the deployment's
/// configuration; on LEZ the bridge program carrying the deployment's image and its configuration paired with this
/// vault and chain.
fn check_deployment(dep: &'static Deployment, lez: &Lez, eth_via: &EthVia, checks: &mut Vec<String>) -> Result<Read, String> {
    let vault: [u8; 20] = fixed(&json!(dep.vault), "vault")?;
    let cid: Hash = fixed(&json!(dep.config_id), "config_id")?;
    let program = AccountId::new(lezkey::id_from_string(dep.bridge_program)?);
    let path = eth_via.path(dep.evm_chain_id);
    let eth = eth_via.label(dep.evm_chain_id);

    // 2. Ethereum: the chain and the vault's configuration, at the endpoint the person uses.
    let mut v = crate::evm::Vault::new(&path, vault, dep.from_block)?;
    let chain = v.chain_id()?;
    if chain != dep.evm_chain_id {
        return Err(format!("wrong chain id: {eth} answers chain {chain}, not Sepolia ({}); refused", dep.evm_chain_id));
    }
    let code = v.rpc.call("eth_getCode", json!([hex(&vault), "latest"]))?;
    if code.as_str().is_none_or(|c| c.len() <= 2) {
        return Err(format!("wrong vault: no contract at {} on chain {chain}; refused", hex(&vault)));
    }
    let held = crate::evm::word(&v.view("lezConfigId()", &[], None)?, 0)?;
    if held != cid {
        return Err(format!("wrong vault: the contract at {} holds configuration {}, not {}; refused", hex(&vault), hex(&held), hex(&cid)));
    }
    let eth_block = v.block_number()?;
    checks.push(format!("Ethereum: {eth} answers chain {chain}; the vault holds this configuration (block {eth_block})"));

    // 3. LEZ: the program's code and the configuration, paired with this vault and chain (read from the same host).
    let head = lez.head()?;
    let program_account = lez.account(program.value())?;
    let image: [u8; 32] = fixed(&json!(dep.bridge_image_id), "image id")?;
    let mut carries = false;
    for s in program_account["data"]["actor_states"].as_object().into_iter().flat_map(|m| m.values()) {
        if let Some(bytes) = state_bytes(s)? {
            carries |= bytes.len() >= 33 && bytes[1..33] == image;
        }
    }
    if !carries {
        return Err(format!("unknown program id: the bridge program's account on this LEZ network does not carry image id 0x{}; refused", dep.bridge_image_id));
    }
    let config = lez.state(&bw::config_actor(program, &cid))?.ok_or("the bridge's configuration is not on this LEZ network; refused")?;
    match BridgeState::try_from_slice(&config) {
        Ok(BridgeState::Config(ConfigState::Ready { config: c, .. })) => {
            if c.vault != vault || c.evm_chain_id != dep.evm_chain_id || c.bridge_image_id != image {
                return Err("the bridge's configuration on LEZ names another vault, chain or image; refused".into());
            }
        }
        Ok(BridgeState::Config(ConfigState::Pairing { .. })) => return Err("the bridge is still pairing with its vault: try again later".into()),
        _ => return Err("config(cid) on this LEZ network is not a bridge configuration; refused".into()),
    }
    checks.push(format!("LEZ (head {head}): the bridge program carries its image id 0x{}…; its configuration is paired with this vault (as this host reports it)", &dep.bridge_image_id[..12]));
    Ok(Read { vault, cid, program, head, eth_block, eth: path })
}

/// Opens the session (see the file's comment for what is checked) with the view's channel (`seal.rs`): the phrase
/// sealed to it (`phrase_sealed: {ct, mac}`), or a new one made here (`generate: true`, its words sealed back in
/// `words_sealed`). Returns the session's record for `session.rs` (`s`; it holds no secret) and what the view shows.
pub(crate) fn open(params: &Value, channel: seal::Keys) -> Result<(Value, Value), String> {
    if is_open() {
        return Err(ALREADY_OPEN.into());
    }
    // Where the network is: a Ferrata test network's gateway (`network`: its /wallet/config.json names the deployment), or
    // a bare LEZ RPC address (`lez_rpc`, LEZ v0.4.1: the deployment found by the network's zone).
    let given = |k: &str| params[k].as_str().filter(|s| !s.trim().is_empty());
    let (base, bare) = match (given("network"), given("lez_rpc")) {
        (Some(_), Some(_)) => return Err("open_network takes `network` (a Ferrata test network's address) or `lez_rpc` (a LEZ RPC address), not both".into()),
        (Some(g), None) => (endpoint(g, "network")?, false),
        (None, Some(r)) => (endpoint(r, "lez_rpc")?, true),
        (None, None) => return Err("open_network needs `network`: the test network's address (https://…), or `lez_rpc`: a LEZ RPC address".into()),
    };
    // Ethereum: Logos Core's eth_rpc_module (reads; sends through tx_sender_module, approved in the Logos signer), or the
    // module's own client at the endpoint given (reads only).
    let eth_via = match params["eth_via"].as_str().unwrap_or("http") {
        "eth_rpc_module" => EthVia::Module,
        "http" | "" => EthVia::Http(endpoint(given("eth_rpc").unwrap_or(DEFAULT_SEPOLIA_RPC), "eth_rpc")?),
        other => return Err(format!("eth_via {other:?}: \"eth_rpc_module\" (Logos Core's: reads, and sends approved in the Logos signer) or \"http\" (the module's own client: reads only)")),
    };
    // The bridge program's binary this machine's settings name (`host.program_bin`), which LEZ's wallet in lez_core
    // executes and proves a private claim or burn with: read now, its image held to the deployment's at every private
    // call (`private_ready`).
    let program_bin = match params["host"]["program_bin"].as_str().filter(|s| !s.is_empty()) {
        Some(path) => Some((path.to_string(), std::fs::read(path).map_err(|e| format!("host.program_bin {path}: {e}"))?)),
        None => None,
    };
    // Every input is checked, and the network too, before the phrase is opened or a seed derived (review round 2, MF3:
    // a refused open leaves nothing of them behind).
    let sealed = match (params.get("phrase_sealed").filter(|p| !p.is_null()), params["generate"] == true) {
        (Some(_), true) => return Err("open_network takes either a sealed phrase or generate, not both".into()),
        (Some(p), false) => Some((unhex(p["ct"].as_str().ok_or("phrase_sealed.ct")?)?, unhex(p["mac"].as_str().ok_or("phrase_sealed.mac")?)?)),
        (None, true) => None,
        (None, false) => return Err("open_network needs your recovery phrase sealed (phrase_sealed), or generate: true for a new one".into()),
    };
    let depositor = match params["depositor"].as_str().filter(|s| !s.trim().is_empty()) {
        Some(a) => Some(address(a, "depositor")?),
        None => None,
    };
    if base.starts_with("https://") || matches!(&eth_via, EthVia::Http(u) if u.starts_with("https://")) {
        crate::rpc::set_https(https_post);
    }
    let mut c = if bare { check_lez_rpc(&base, &eth_via)? } else { check_network(&base, &eth_via)? };
    let image: [u8; 32] = fixed(&json!(c.dep.bridge_image_id), "image id")?;
    let program_bin = program_bin.map(|(path, elf)| {
        let image_of = program_image(&elf);
        c.checks.push(match &image_of {
            Ok(i) if *i == image => format!("the bridge program's binary this machine names ({path}) runs the deployment's image 0x{}…: private calls are executed and proven with it", &hex(i)[2..14]),
            Ok(i) => format!("the bridge program's binary this machine names ({path}) runs image {}, not the deployment's 0x{}: every private call is refused", hex(i), c.dep.bridge_image_id),
            Err(e) => format!("the bridge program's binary this machine names ({path}) is not a guest program ({e}): every private call is refused"),
        });
        ProgramBin { path, elf, image: image_of }
    });

    // The phrase, only now: opened from its seal or made here (its bytes wiped when this function returns), then the
    // seed and the keys. The process is not dumpable since seal_key (no core dump of it, and no other process of the
    // person reads its memory: ptrace, /proc/PID/mem).
    not_dumpable();
    let (phrase, made): (Zeroizing<Vec<u8>>, bool) = match sealed {
        Some((ct, tag)) => (channel.open_phrase(&ct, &tag)?, false),
        None => {
            let words = lezkey::new_phrase()?;
            (Zeroizing::new(words.as_bytes().to_vec()), true)
        }
    };
    let seed = lezkey::seed_of_phrase(std::str::from_utf8(&phrase).map_err(|_| "not a valid BIP-39 English recovery phrase (not text)".to_string())?)?;
    #[cfg(not(feature = "lez-040"))]
    let accounts = lezkey::public_accounts(&seed, GAP)?;
    #[cfg(feature = "lez-040")]
    let accounts = lezkey040::public_accounts(&seed, GAP)?;
    let private: Vec<[u8; 32]> = lezkey::private_account_ids(&seed, GAP).into_iter().collect();
    let keys = {
        let bridge_seed = Zeroizing::new(lezkey::hmac256(seed.as_ref(), crate::BRIDGE_SEED_LABEL));
        WipedKeys::new(BridgeKeys::from_bridge_seed(bridge_seed.as_ref()))
    };
    drop(seed);
    let account0 = lezkey::id_string(&accounts[0].id);
    let s = json!({
        "chain_id": c.dep.evm_chain_id,
        "vault": hex(&c.vault),
        "config_id": hex(&c.cid),
        "program": hex(c.program.value()),
        "depositor": depositor.map(|d| hex(&d)),
        "gap": GAP,
        "public_accounts": accounts.iter().map(|a| hex(&a.id)).collect::<Vec<_>>(),
        "private_accounts": private.iter().map(|p| hex(p)).collect::<Vec<_>>(),
        "proofs": "none",
        "eth_rpc": eth_via_url(&eth_via),
        "eth_path": c.eth,
        "eth_via": match eth_via { EthVia::Module => "eth_rpc_module", EthVia::Http(_) => "http" },
        "sequencer": c.lez.url,
        "network": base,
        "network_kind": if bare { "lez_rpc" } else { "gateway" },
        "network_session": true,
        "from_block": c.dep.from_block,
        "bridge_image_id": c.dep.bridge_image_id,
        "deployment": c.dep.name,
        "deployment_source": c.source,
    });
    let mut summary = json!({
        "network": c.dep.name,
        "deployment_source": c.source,
        "address": base,
        "network_kind": if bare { "lez_rpc" } else { "gateway" },
        "lez_rpc": c.lez.url,
        "eth_rpc": eth_via_url(&eth_via),
        "eth_via": eth_via.label(c.dep.evm_chain_id),
        "faucet": c.faucet.is_some(),
        "chain_id": c.dep.evm_chain_id,
        "vault": hex(&c.vault),
        "config_id": hex(&c.cid),
        "program": c.dep.bridge_program,
        "lez_head": c.head,
        "eth_block": c.eth_block,
        "checks": c.checks,
        "account0": account0,
        "public_accounts": accounts.iter().map(|a| json!({ "index": a.index, "id": lezkey::id_string(&a.id) })).collect::<Vec<_>>(),
        "private_accounts": private.iter().enumerate().map(|(i, p)| json!({ "index": i, "id": hex(p) })).collect::<Vec<_>>(),
        "depositor": depositor.map(|d| hex(&d)),
        "phrase": PHRASE_NOTE,
        "idle_minutes": IDLE.as_secs() / 60,
    });
    if made {
        // Shown once by the view: sealed to it, the module keeps no copy of the words.
        let (ct, tag) = channel.seal_words(&phrase);
        summary["words_sealed"] = json!({ "ct": hex(&ct), "mac": hex(&tag) });
    }
    drop(phrase);
    // LEZ v0.4.1 (LEZ #1168): the deployment's zone pin, as the session signs for it (checked at every signature,
    // `zone_to_sign`; `deployment_zone` checked it at open). None where the deployment names no zone.
    #[cfg(feature = "lez-041")]
    let zone = c.dep.zone_id.map(|z| fixed(&json!(z), "the deployment's zone id")).transpose()?;
    let mut g = lock_net();
    if g.is_some() {
        return Err(ALREADY_OPEN.into());
    }
    *g = Some(Net {
        id: SESSIONS.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1,
        lez: c.lez,
        faucet: c.faucet,
        program: c.program,
        cid: c.cid,
        vault: c.vault,
        chain_id: c.dep.evm_chain_id,
        eth: c.eth,
        from_block: c.dep.from_block,
        bridge: BridgeProgram::of_image_id(&image)?,
        image,
        program_bin,
        private,
        history: History::new(c.dep.lez_from_block, c.head),
        vault_logs: VaultLogs::new(c.dep.from_block, c.eth_block.saturating_sub(VAULT_SETTLED)),
        burns_from: 0,
        accounts,
        keys,
        #[cfg(feature = "lez-041")]
        zone,
        channel,
        seen: Seen::default(),
        last_call: Instant::now(),
        pending: None,
        account0,
    });
    Ok((s, summary))
}

fn lez() -> Result<Lez, String> {
    with(|n| Ok(n.lez.clone()))
}

/// The session's public account `/index`: (id, the key a never-used account is admitted by, in hex: its public key up to
/// LEZ v0.4.0-rc3, its initial key state, 66 hex, on LEZ v0.4.0).
pub(crate) fn public_account(index: u32) -> Result<([u8; 32], String), String> {
    with(|n| n.accounts.get(index as usize).map(|a| (a.id, admission_hex(a))).ok_or_else(|| format!("account /{index} is outside the recovery window")))
}

#[cfg(not(feature = "lez-040"))]
fn admission_hex(a: &PublicAccount) -> String {
    hex(&a.pk)[2..].to_string()
}

#[cfg(feature = "lez-040")]
fn admission_hex(a: &PublicAccount) -> String {
    hex(&a.initial)[2..].to_string()
}

/// Which of the session's public accounts `id` is, if one.
pub(crate) fn index_of(id: &[u8; 32]) -> Option<u32> {
    with(|n| Ok(n.accounts.iter().find(|a| &a.id == id).map(|a| a.index))).ok().flatten()
}

/// The amount of `token` account `/index` holds on the bridge (its `holder(cid, account)`).
pub(crate) fn holding(index: u32, token: &[u8; 20]) -> Result<u128, String> {
    let (id, _) = public_account(index)?;
    let (program, cid) = with(|n| Ok((n.program, n.cid)))?;
    Ok(match lez()?.state(&bw::holder_actor(program, &cid, AccountId::new(id)))? {
        Some(b) => match BridgeState::try_from_slice(&b) {
            Ok(BridgeState::Holder(h)) => h.holdings.iter().find(|x| x.config_id == cid && x.token == *token).map_or(0, |x| x.amount),
            _ => 0,
        },
        None => 0,
    })
}

/// At most two requests a second to each RPC host that is not on this machine: the LEZ RPC (a shared public testnet asks
/// for no more) and a public Ethereum RPC the module reads over https:// (rpc.rs; one answered a faster registry read
/// with HTTP 429), across every thread of the module: each request takes its host's next turn and waits for it, and holds
/// back no other host's.
const PUBLIC_RPC_GAP: Duration = Duration::from_millis(500);
static NEXT_TURN: Mutex<Vec<(String, Instant)>> = Mutex::new(Vec::new());

pub(crate) fn pace(url: &str) {
    if is_loopback(url) {
        return;
    }
    let rest = url.split("://").nth(1).unwrap_or("");
    let host = host_of(rest.split('/').next().unwrap_or("")).to_ascii_lowercase();
    let now = Instant::now();
    let turn = {
        let mut hosts = NEXT_TURN.lock().unwrap_or_else(|p| p.into_inner());
        let at = match hosts.iter().position(|(h, _)| *h == host) {
            Some(at) => at,
            None => {
                hosts.push((host, now));
                hosts.len() - 1
            }
        };
        let turn = hosts[at].1.max(now);
        hosts[at].1 = turn + PUBLIC_RPC_GAP;
        turn
    };
    std::thread::sleep(turn - now);
}

fn is_loopback(url: &str) -> bool {
    let rest = url.split("://").nth(1).unwrap_or("");
    let host = host_of(rest.split('/').next().unwrap_or(""));
    matches!(host, "127.0.0.1" | "localhost" | "[::1]" | "::1")
}

// ------------------------------------------------------------------------------------------------ the two histories

/// Blocks a request asks for: the first one, and the most (LEZ's own limit; its answers end at 10 MiB, so a range of
/// large blocks is refused and asked again in halves).
const FIRST_SPAN: u64 = 128;
const MAX_SPAN: u64 = 1024;

/// How often a session begins the reading again because the blocks no longer link to those it has read.
const MOST_MOVES: u32 = 3;

/// How long a call that shows the positions waits for the reading before it answers with what there is: enough for the
/// few blocks that are new since the last call.
const SOON: Duration = Duration::from_secs(2);

/// Between two ranges read from an RPC that is not on this machine: the view's own calls share its two requests a second
/// ([`pace`]).
const READER_GAP: Duration = Duration::from_millis(1500);

/// The session keeps the vault's events up to this many blocks before the newest: an Ethereum chain hardly ever gives up
/// that many (when it does, what is kept is read again: [`vault_with_logs`]).
const VAULT_SETTLED: u64 = 64;

/// How many of the newest blocks each call reads for itself before the session's reader takes them in.
const VAULT_TAIL: u64 = 2048;

/// How far a call needs the zone's history read ([`read_zone`]).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Reach {
    /// What the session has read; no request.
    AsRead,
    /// To the zone's head if that takes no longer than [`SOON`], else what has been read by then.
    Soon,
    /// To the zone's head as the call finds it, or an error.
    Head,
}

/// What the session has read of the zone's history, and how far that is.
pub(crate) struct ZoneNow {
    pub scan: zone::Scan,
    /// The first block of the history, and the zone's head when it was last looked at.
    pub first: u64,
    pub head: u64,
    /// Why the reading stopped short, when it did.
    pub trouble: Option<String>,
    config_id: Hash,
}

impl ZoneNow {
    /// Whether every block up to the head is read.
    pub(crate) fn whole(&self) -> bool {
        self.scan.next > self.head
    }

    /// How far the reading is and what it found, for the view: the zone's burns and the root of their tree, which the
    /// vault's accepted checkpoints can be compared with.
    pub(crate) fn progress(&self) -> Value {
        json!({ "from": self.first, "read_to": self.scan.next.saturating_sub(1), "head": self.head, "whole": self.whole(), "trouble": self.trouble,
                "burns": self.scan.applied.len(), "refused_burns": self.scan.refused.len(), "burn_root": hex(&self.scan.burn_root(&self.config_id)) })
    }
}

/// The session `id` ([`Net::id`]), or an error once it is closed or another one is open.
fn with_session<T>(id: u64, f: impl FnOnce(&mut Net) -> Result<T, String>) -> Result<T, String> {
    with_mut(|n| if n.id == id { f(n) } else { Err("the network session was closed meanwhile".into()) })
}

/// Reads the next range of blocks into session `id`'s history. False once it reaches the block the reading goes to: the
/// reading is over then. A range the RPC refuses is asked again in halves.
fn read_range(id: u64) -> Result<bool, String> {
    use base64::Engine as _;
    let Some((lez, of, mut part, span, to)) = with_session(id, |n| {
        if n.history.scan.next > n.history.run.to {
            n.history.run.reading = false;
            n.history.run.hurry = false;
            return Ok(None);
        }
        let mut chain_id = [0u8; 32];
        chain_id[24..].copy_from_slice(&n.chain_id.to_be_bytes());
        let of = zone::Of { program: *n.program.value(), config_id: n.cid, chain_id, vault: n.vault };
        Ok(Some((n.lez.clone(), of, n.history.scan.onward(), n.history.span, n.history.run.to)))
    })?
    else {
        return Ok(false);
    };
    let next = part.next;
    let blocks = match lez.call("getBlockRange", json!([next, to.min(next.saturating_add(span - 1))])) {
        Ok(v) => v,
        Err(e) if span == 1 => return Err(format!("the zone's block {next}: {e}")),
        Err(_) => {
            return with_session(id, |n| {
                n.history.span = span / 2;
                Ok(true)
            })
        }
    };
    let blocks = blocks.as_array().ok_or("getBlockRange: the network's RPC did not answer with a list of blocks")?;
    if blocks.is_empty() {
        return Err(format!("the network's RPC gave no block from {next} on, though it named block {to} as the zone's head"));
    }
    let fault = blocks.iter().find_map(|b| {
        let bytes = b.as_str().and_then(|b| base64::engine::general_purpose::STANDARD.decode(b).ok());
        bytes.ok_or_else(|| zone::Fault::Bad("getBlockRange: a block that is not base64".into())).and_then(|bytes| part.take(&bytes, &of)).err()
    });
    with_session(id, |n| {
        let h = &mut n.history;
        if let Some(zone::Fault::Moved(why)) = fault {
            if h.run.moved >= MOST_MOVES {
                return Err(format!("{why}: the network's RPC answers from more than one chain; open the network again"));
            }
            h.scan = zone::Scan::starting_at(h.first);
            h.run.moved += 1;
            return Ok(true);
        }
        // The blocks before a bad one stay read.
        h.scan.join(part);
        if let Some(zone::Fault::Bad(why)) = fault {
            return Err(why);
        }
        h.span = (span * 2).min(MAX_SPAN);
        Ok(true)
    })
}

/// Reads the next range of blocks into session `id`'s events of the vault. False once it reaches the block the reading
/// goes to.
fn read_vault_range(id: u64) -> Result<bool, String> {
    let Some((eth, vault, next, to, moved)) = with_session(id, |n| {
        let l = &mut n.vault_logs;
        if l.next > l.run.to {
            l.run.reading = false;
            l.run.hurry = false;
            return Ok(None);
        }
        Ok(Some((n.eth.clone(), n.vault, l.next, l.run.to, l.run.moved)))
    })?
    else {
        return Ok(false);
    };
    let mut v = crate::evm::Vault::new(&eth, vault, next)?;
    let end = to.min(next + v.chunk - 1);
    let logs = v.logs_between(next, end)?;
    let hash = v.block_hash(end)?.ok_or_else(|| format!("the Ethereum RPC has no block {end}"))?;
    with_session(id, |n| {
        let l = &mut n.vault_logs;
        // Not when the reading began again meanwhile.
        if (l.next, l.run.moved) == (next, moved) {
            l.logs.extend(logs);
            l.next = end + 1;
            l.last = Some((end, hash));
        }
        Ok(true)
    })
}

impl Net {
    fn run(&mut self, what: What) -> &mut Run {
        match what {
            What::Zone => &mut self.history.run,
            What::Vault => &mut self.vault_logs.run,
        }
    }

    /// The first block of `what` not read yet.
    fn next(&self, what: What) -> u64 {
        match what {
            What::Zone => self.history.scan.next,
            What::Vault => self.vault_logs.next,
        }
    }

    /// Whether the RPC `what` is read from is on this machine.
    fn local(&self, what: What) -> bool {
        match what {
            What::Zone => is_loopback(&self.lez.url),
            What::Vault => self.eth["rpc_url"].as_str().is_some_and(is_loopback),
        }
    }
}

/// Has session `id`'s `what` read up to block `to` by a thread of its own, unless it is, or one is at it already.
fn read_on(id: u64, what: What, to: u64, hurry: bool) -> Result<(), String> {
    let start = with_session(id, |n| {
        let next = n.next(what);
        let r = n.run(what);
        r.to = r.to.max(to);
        r.hurry |= hurry;
        let start = !r.reading && next <= r.to;
        if start {
            r.reading = true;
            r.trouble = None;
        }
        Ok(start)
    })?;
    if !start {
        return Ok(());
    }
    // Nothing is left to tell when the session is closed.
    let stopped = move |why: String| {
        let _ = with_session(id, |n| {
            let r = n.run(what);
            r.reading = false;
            r.trouble = Some(why);
            Ok(())
        });
    };
    let read = move || loop {
        match if what == What::Zone { read_range(id) } else { read_vault_range(id) } {
            Ok(false) => return,
            Ok(true) => {}
            Err(e) => return stopped(e),
        }
        let t0 = Instant::now();
        while t0.elapsed() < READER_GAP && with_session(id, |n| Ok(!n.run(what).hurry && !n.local(what))) == Ok(true) {
            std::thread::sleep(Duration::from_millis(100));
        }
    };
    std::thread::Builder::new().name(format!("ferrata-{what:?}").to_lowercase()).spawn(read).map(|_| ()).map_err(|e| {
        let why = format!("no thread to read the {what:?}'s history: {e}");
        stopped(why.clone());
        why
    })
}

/// Begins to read both histories when a session opens (to the heads its checks found), so that the positions are there
/// when the person looks. An error is left to the first call that needs them.
pub(crate) fn read_ahead() {
    if let Ok((id, zone, vault)) = with(|n| Ok((n.id, n.history.run.to, n.vault_logs.run.to))) {
        let _ = read_on(id, What::Zone, zone, false);
        let _ = read_on(id, What::Vault, vault, false);
    }
}

/// How far the session has read both histories, from its memory: the view asks while it waits.
pub(crate) fn reading() -> Result<Value, String> {
    let zone = read_zone(Reach::AsRead)?.progress();
    let vault = with(|n| {
        let l = &n.vault_logs;
        Ok(json!({ "from": l.first, "read_to": l.next.saturating_sub(1), "head": l.run.to, "whole": l.next > l.run.to,
                   "trouble": if l.run.reading { None } else { l.run.trouble.clone() } }))
    })?;
    Ok(json!({ "zone": zone, "vault": vault }))
}

/// The session's vault for a call that lists its events (deposits, releases, refunds, tokens, accepted roots): the lists
/// go on from the logs the session has read, so that a call reads only the newest blocks. A vault's history grows by
/// 7,200 blocks a day and a public RPC gives 10,000 a request, so reading it anew each time would soon outlast a call.
/// While the reader has more than one range to go, this waits for it, as long as the call may take.
pub(crate) fn vault_with_logs() -> Result<crate::evm::Vault, String> {
    let (id, eth, vault, from_block) = with(|n| Ok((n.id, n.eth.clone(), n.vault, n.from_block)))?;
    let mut v = crate::evm::Vault::new(&eth, vault, from_block)?;
    loop {
        let head = v.block_number()?;
        let settled = head.saturating_sub(VAULT_SETTLED);
        let far = |next: u64| head >= next.saturating_add(v.chunk);
        let next = with_session(id, |n| Ok(n.vault_logs.next))?;
        if next.saturating_add(VAULT_TAIL) <= settled {
            read_on(id, What::Vault, settled, far(next))?;
        }
        let (logs, next, last) = loop {
            let (next, stopped) = with_session(id, |n| Ok((n.vault_logs.next, if n.vault_logs.run.reading { None } else { n.vault_logs.run.trouble.clone() })))?;
            if !far(next) {
                break with_session(id, |n| Ok((n.vault_logs.logs.clone(), n.vault_logs.next, n.vault_logs.last.clone())))?;
            }
            let short = |why: String| format!("the vault's events are not all read yet (Ethereum block {} of {head}): {why}", next.saturating_sub(1));
            if let Some(e) = stopped {
                return Err(short(e));
            }
            budget(Duration::MAX).map_err(|_| short("this session is reading them, try again in a moment".into()))?;
            std::thread::sleep(Duration::from_millis(20));
        };
        let Some((block, hash)) = last else { return Ok(v.knowing(logs, next, head)) };
        match v.block_hash(block)? {
            Some(now) if now == hash => return Ok(v.knowing(logs, next, head)),
            None => return Err(format!("the Ethereum RPC does not have block {block}, which it had before: try again")),
            Some(_) => with_session(id, |n| {
                // Another chain, or one that gave up more blocks than ever: what was read is not its history.
                let l = &mut n.vault_logs;
                if l.last.as_ref().is_some_and(|(b, h)| (*b, h) == (block, &hash)) {
                    if l.run.moved >= MOST_MOVES {
                        return Err(format!("Ethereum's block {block} is another one than before: the RPC answers from more than one chain; open the network again"));
                    }
                    (l.next, l.last, l.logs, l.run.to) = (l.first, None, Vec::new(), 0);
                    l.run.moved += 1;
                }
                Ok(())
            })?,
        }
    }
}

/// The zone's history under the deployment's configuration ([`zone::Scan`]): its burns in the order of the checkpoint's
/// burn tree, the burns LEZ refused and the claims, read by this module from the zone's blocks through its RPC
/// (`getBlockRange`) and kept for the session, so that only new blocks are read again.
pub(crate) fn read_zone(reach: Reach) -> Result<ZoneNow, String> {
    let (id, lez) = with(|n| Ok((n.id, n.lez.clone())))?;
    let now = |head: Option<u64>, trouble| {
        with_session(id, |n| {
            let h = &n.history;
            Ok(ZoneNow { scan: h.scan.clone(), first: h.first, head: head.unwrap_or(h.run.to), trouble, config_id: n.cid })
        })
    };
    if reach == Reach::AsRead {
        let stopped = with_session(id, |n| Ok(if n.history.run.reading { None } else { n.history.run.trouble.clone() }))?;
        return now(None, stopped);
    }
    let head = lez.head()?;
    read_on(id, What::Zone, head, reach == Reach::Head)?;
    let t0 = Instant::now();
    loop {
        let (next, stopped) = with_session(id, |n| {
            let h = &n.history;
            Ok((h.scan.next, if h.run.reading { None } else { h.run.trouble.clone() }))
        })?;
        if next > head {
            return now(Some(head), None);
        }
        let short = |why: String| format!("the zone's blocks are not all read yet ({} of {head}): {why}", next - 1);
        match (reach, stopped) {
            (Reach::Head, Some(e)) => return Err(short(e)),
            (Reach::Head, None) => {
                budget(Duration::MAX).map_err(|_| short("this session is reading them, try again in a moment".into()))?;
            }
            (_, Some(e)) => return now(Some(head), Some(e)),
            (_, None) if t0.elapsed() >= SOON => return now(Some(head), None),
            _ => {}
        }
        std::thread::sleep(Duration::from_millis(20));
    }
}

/// The burn counter for the next burn, from the first one the zone has not seen (`unseen`): above every burn this session
/// has signed or had proven too, whether or not it reached a block. A tag is never used twice.
pub(crate) fn unused_burn_counter(unseen: u64) -> Result<u64, String> {
    let i = with(|n| Ok(n.burns_from.max(unseen)))?;
    // Recovery from the phrase looks 20 counters past the last one it finds.
    if i - unseen >= 20 {
        return Err("refused: 20 burns of this session are not in any block of the zone; nothing was signed. Open the network again once they are, or have failed".into());
    }
    Ok(i)
}

/// Marks a burn's counter as used, before its transaction leaves the module.
fn burn_leaves(n: &mut Net, p: &Pending) {
    if let ("burn", Some(i)) = (p.kind, p.reply["i"].as_u64()) {
        n.burns_from = n.burns_from.max(i + 1);
    }
}

/// `module.*` of a chain service, answered here for the network session: the LEZ side alone (`lez_only`; the session
/// reads Ethereum itself through its `eth` path).
pub(crate) fn answer(method: &str, params: &Value) -> Result<Value, String> {
    match method {
        "module.info" => Ok(json!({ "lez_head": lez()?.head()?, "relayer": null, "sequencer": lez()?.url })),
        "module.inputs" => inputs(params),
        // A private account's state is LEZ's wallet's to decrypt: read by the wallet lez_core holds (checked for this
        // session first), or not at all.
        "module.private" => private_read(params["account"].as_str().ok_or("module.private: account")?),
        m => Err(format!("{m}: not part of the network session")),
    }
}

/// A private account's state as LEZ's wallet in lez_core reads it (it decrypts it), after the session's checks of that
/// wallet ([`private_ready`]); none read when no such wallet serves this session.
fn private_read(account: &str) -> Result<Value, String> {
    if with(|n| Ok(n.program_bin.is_none()))? && !crate::lez::active() {
        return Ok(json!({ "known": false, "bridge_state": "0x",
                          "not_read": "no LEZ wallet in lez_core serves this session (this machine names no bridge program binary): a private account is read by LEZ's wallet, which decrypts it" }));
    }
    private_ready()?;
    let program = with(|n| Ok(hex(n.program.value())))?;
    crate::lez::private_read(account, &program)
}

/// Whether the session's private calls can go through LEZ's wallet in lez_core now, checked before a private call is
/// prepared and again before it is sent, and before a private account is read (nothing is signed or sent otherwise):
/// the bridge program's binary this machine names runs the deployment's image; lez_core holds a wallet that is a client
/// of this session's sequencer and holds its private account /0 (`lez.rs check_held`); and that sequencer still runs the
/// session's zone (v0.4.1, LEZ #1168: read again here, at the same address). The first time, the session takes that
/// wallet (`lez.rs use_held`: no password, and the phrase never crosses Logos Core's IPC). The checks, as said.
pub(crate) fn private_ready() -> Result<Value, String> {
    let (lez, private0, image, program_bin) = with(|n| {
        let bin = match &n.program_bin {
            None => return Err("refused before anything was signed or sent: this machine names no bridge program binary (host.program_bin), which LEZ's wallet executes and proves a private call with".to_string()),
            Some(b) => match &b.image {
                Ok(i) if *i == n.image => (b.path.clone(), hex(i)),
                Ok(i) => return Err(format!(
                    "refused before anything was signed or sent: the bridge program's binary this machine names ({}) runs image {}, not the deployment's {}: a private call proven with it would not be this deployment's program",
                    b.path, hex(i), hex(&n.image))),
                Err(e) => return Err(format!("refused before anything was signed or sent: the bridge program's binary this machine names ({}) is not a guest program: {e}", b.path)),
            },
        };
        Ok((n.lez.clone(), hex(&n.private[0]), hex(&n.image), bin))
    })?;
    let held = crate::lez::check_held(&lez.url, &private0)?;
    #[cfg(feature = "lez-041")]
    let zone = json!(hex(&zone_to_sign(&lez)?));
    #[cfg(not(feature = "lez-041"))]
    let zone = Value::Null;
    if !crate::lez::active() {
        let elf = with(|n| Ok(n.program_bin.as_ref().map(|b| b.elf.clone()).unwrap_or_default()))?;
        crate::lez::use_held(&held, elf)?;
    }
    Ok(json!({ "wallet": held, "zone": zone, "program_bin": program_bin.0, "image_id": image,
               "by": "LEZ's wallet in lez_core (opened or restored there from this phrase): no password and no phrase over Logos Core's IPC" }))
}

fn inputs(params: &Value) -> Result<Value, String> {
    let lez = lez()?;
    let (program, cid, vault, chain_id, eth, from_block) = with(|n| Ok((n.program, n.cid, n.vault, n.chain_id, n.eth.clone(), n.from_block)))?;
    let token: [u8; 20] = if params["token"].is_null() { [0u8; 20] } else { fixed(&params["token"], "token")? };
    // Every state in one request ([`Lez::each`]): the configuration, the token, the newest root the zone can hold (at the
    // vault's leaf count), and what this call asks for besides.
    let count = crate::evm::Vault::new(&eth, vault, from_block)?.next_leaf_index(None)?;
    let list = |key: &str| params[key].as_array().into_iter().flatten();
    let tokens = list("tokens").map(|t| fixed(t, "a token")).collect::<Result<Vec<[u8; 20]>, _>>()?;
    let holders = list("public_holders").map(|h| fixed(h, "a public holder")).collect::<Result<Vec<[u8; 32]>, _>>()?;
    let nullifier = params["nullifier"].as_str().map(|n| fixed::<32>(&json!(n), "nullifier")).transpose()?;
    let mut actors = vec![bw::config_actor(program, &cid), bw::token_actor(program, &cid, &token), bw::root_actor(program, &cid, count)];
    actors.extend(tokens.iter().map(|t| bw::token_actor(program, &cid, t)));
    actors.extend(holders.iter().map(|h| bw::holder_actor(program, &cid, AccountId::new(*h))));
    actors.extend(nullifier.iter().map(|n| bw::nullifier_actor(program, &cid, chain_id, &vault, n)));
    let state_hex = |s: Option<Vec<u8>>| s.map_or_else(|| "0x".to_string(), |b| hex(&b));
    let mut states = lez.states(&actors)?.into_iter();
    let mut next = || states.next().flatten();
    let (config_state, token_state, at_count) = (next(), next(), next());
    let mut out = json!({
        "program": hex(program.value()),
        "config_id": hex(&cid),
        "chain_id": chain_id,
        "vault": hex(&vault),
        "config_state": state_hex(config_state),
        "token_state": state_hex(token_state),
        "lez_only": true,
        "read_by": "ferrata_bridge_module (network session), through the network's RPC: the bridge's states by their accounts (getAccount); claims and burns from the zone's blocks (getBlockRange), by the checkpoint program's own parser and rule",
    });
    if !tokens.is_empty() {
        out["token_states"] = tokens.iter().map(|_| json!(state_hex(next()))).collect();
    }
    if params["public_holders"].is_array() {
        out["public_holder_states"] = holders.iter().map(|h| json!({ "account": hex(h), "state": state_hex(next()) })).collect();
    }
    if nullifier.is_some() {
        out["nullifier_state"] = json!(state_hex(next()));
    }
    // The newest imported root: the one at the vault's leaf count, or the first below it (at most 64 counts, as the web
    // wallet looks).
    let mut newest = at_count.filter(|_| count > 0).map(|root| (count, root));
    let below: Vec<u64> = (count.saturating_sub(63).max(1)..count).rev().collect();
    for counts in [&below[..below.len().min(7)], &below[below.len().min(7)..]] {
        if newest.is_none() && !counts.is_empty() {
            let roots = lez.states(&counts.iter().map(|k| bw::root_actor(program, &cid, *k)).collect::<Vec<_>>())?;
            newest = counts.iter().zip(roots).find_map(|(k, root)| Some((*k, root?)));
        }
    }
    let imported = newest.as_ref().map(|(k, _)| *k);
    out["imported"] = json!(imported.into_iter().collect::<Vec<_>>());
    out["vault_leaf_count"] = json!(count);
    if let Some(n) = params["leaf_count"].as_u64().or(imported) {
        out["leaf_count"] = json!(n);
        out["root_state"] = json!(state_hex(match newest {
            Some((k, root)) if k == n => Some(root),
            _ => lez.state(&bw::root_actor(program, &cid, n))?,
        }));
    }
    let note_json = |note: &bw::Note| json!({ "r": hex(&note.r), "memo": hex(&note.memo), "mac": hex(&note.mac), "token": hex(&note.token),
                                               "amount": hex(&note.amount), "c_out": hex(&note.c_out) });
    // The zone's history: `zone` "head", all of it or an error; "soon", what is read within moments; left out, what the
    // session has read.
    let zone = read_zone(match params["zone"].as_str() {
        Some("head") => Reach::Head,
        Some("soon") => Reach::Soon,
        _ => Reach::AsRead,
    })?;
    out["burns"] = zone.scan.applied.iter().enumerate().map(|(k, n)| json!({ "burn_index": k, "note": note_json(n) })).collect();
    out["refused_burns"] = zone.scan.refused.iter().map(|n| json!({ "note": note_json(n) })).collect();
    out["claimed_plaintext"] = zone.scan.claimed.iter().map(|n| json!(hex(n))).collect();
    out["touched_privately"] = zone.scan.touched.iter().map(|a| json!(hex(a))).collect();
    out["zone_read"] = zone.progress();
    Ok(out)
}

fn named(id: &[u8; 32]) -> String {
    match index_of(id) {
        Some(i) => format!("public /{i} ({})", lezkey::id_string(id)),
        None => lezkey::id_string(id),
    }
}

/// The session's deployment's bridge program: the layout its claims are built in (the test network's B1 names a
/// fee-schedule range, this tree's program does not). An image id the module does not know is refused at open.
pub(crate) fn bridge_program() -> Result<BridgeProgram, String> {
    with(|n| Ok(n.bridge))
}

/// Builds the module's message as a LEZ public transaction paid (and co-signed) by public account `/payer`, for the
/// person's approval, and signs nothing: the transaction waits under a new id (one at a time; a new one replaces it)
/// until [`confirm`]. Returns what the approval shows: the call, its payer and signers, the fee ceiling, the message
/// hash. `expect`: the actor the call writes (a claim's nullifier, a burn's record): written means applied. `reply`: the
/// step's reply, completed by `confirm`; `holding_of`: the account whose bridge holding it reads again.
#[allow(clippy::too_many_arguments)]
pub(crate) fn prepare(kind: &'static str, message: &[u8], accounts: &Value, root_index: usize, what: &str, payer: u32,
                      expect: Option<WActor>, gas_limit: u64, reply: Value, holding_of: u32) -> Result<Value, String> {
    prepare_inner(kind, message, accounts, root_index, what, payer, expect, None, gas_limit, reply, holding_of)
}

/// [`prepare`] for a call whose effect is a change of `changed` (a LEZ admin call: the configuration or a token's gate),
/// read now and again once the call is in a block.
#[allow(clippy::too_many_arguments)]
pub(crate) fn prepare_changing(kind: &'static str, message: &[u8], accounts: &Value, root_index: usize, what: &str, payer: u32,
                               changed: WActor, gas_limit: u64, reply: Value) -> Result<Value, String> {
    prepare_inner(kind, message, accounts, root_index, what, payer, None, Some(changed), gas_limit, reply, payer)
}

/// The most gas this module lets one call ask for: ten times a claim's.
pub(crate) const MAX_GAS: u64 = 10_000_000;

fn gas_ceiling(gas_limit: u64) -> Result<(), String> {
    if gas_limit > MAX_GAS {
        return Err(format!("refused: the call asks for a gas limit of {gas_limit}, above this module's ceiling of {MAX_GAS}: nothing was signed or sent"));
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn prepare_inner(kind: &'static str, message: &[u8], accounts: &Value, root_index: usize, what: &str, payer: u32,
                 expect: Option<WActor>, changed: Option<WActor>, gas_limit: u64, reply: Value, holding_of: u32) -> Result<Value, String> {
    gas_ceiling(gas_limit)?;
    if kind == "claim" {
        // Signed only in the layout of the deployment's program: a claim the program cannot read is refused there, and
        // a claim it misreads must not be signed (the test network's B1 reads a range this tree's layout dropped).
        let bridge = bridge_program()?;
        match deployed::decode_claim(message) {
            Some(c) if !c.private && c.range.is_some() == (bridge == BridgeProgram::B1) => {}
            _ => {
                return Err(format!(
                    "refused: this claim's message is not a plaintext claim in the layout of the deployment's program ({}); \
                     nothing was signed or sent",
                    bridge.name()
                ))
            }
        }
    }
    let lez = lez()?;
    let (payer_id, _) = public_account(payer)?;
    let list = accounts.as_array().ok_or("accounts")?;
    let mut actors = Vec::new();
    let mut evidence = Vec::new();
    let mut signers = vec![payer_id];
    // Per actor, whether the call relies on its account's signature (on LEZ v0.4.0 that actor's authority is Signer).
    let mut signs = Vec::new();
    for (i, a) in list.iter().enumerate() {
        let actor = lezkey::Actor { account: fixed(&a["account"], &format!("accounts[{i}].account"))?, program: fixed(&a["program"], &format!("accounts[{i}].program"))? };
        signs.push(a["kind"] == "signer");
        match a["kind"].as_str().unwrap_or("") {
            "pda" => evidence.push(pda_evidence(actor.program, fixed(&a["seed"], &format!("accounts[{i}].seed"))?)),
            "signer" => {
                if index_of(&actor.account).is_none() {
                    return Err("the call needs the signature of an account this phrase does not hold".into());
                }
                signers.push(actor.account);
            }
            "public" => {}
            "private_self" => return Err(PRIVATE_NEEDS_PROOF.into()),
            k => return Err(format!("accounts[{i}]: kind {k:?}")),
        }
        actors.push(actor);
    }
    let to = *actors.get(root_index).ok_or("root_index is outside the call's accounts")?;
    signers.sort();
    signers.dedup();
    let mut nonces = Vec::new();
    for s in &signers {
        nonces.push((*s, lez.nonce(s)?));
    }
    let (be, bs) = lez.base_fees()?;
    let ceiling = |max_fee: u128| -> Result<u128, String> {
        if max_fee > MAX_FEE {
            return Err(format!(
                "refused: at the network's fee state this call may cost up to {max_fee} units (10^-9 LGO), above this module's ceiling of {MAX_FEE}: nothing was signed"
            ));
        }
        let balance = lez.balance(&payer_id)?;
        if balance < max_fee {
            return Err(format!("{what} needs up to {max_fee} units (10^-9 LGO) in LEZ fees; account /{payer} holds {balance}: use the faucet first"));
        }
        Ok(balance)
    };
    #[cfg(not(feature = "lez-040"))]
    let (bytes, hash, max_fee, balance) = {
        let _ = &signs;
        let build = |max_fee: u128| Message {
            actors: actors.clone(),
            signers: signers.clone(),
            to,
            data: message.to_vec(),
            fee: Some(Fee { payer: payer_id, gas_limit, tip: 0, max_fee }),
            nonces: nonces.clone(),
            evidence: evidence.clone(),
        };
        let size = lezkey::encode_transaction(&lezkey::encode_message(&build(0)), &vec![([0u8; 64], [0u8; 32]); signers.len()]).len() + 1;
        let (_, max_fee) = lezkey::fee_for(gas_limit, size, be, bs);
        let balance = ceiling(max_fee)?;
        let bytes = lezkey::encode_message(&build(max_fee));
        let hash = lezkey::message_hash(&bytes);
        (bytes, hash, max_fee, balance)
    };
    // LEZ v0.4.0: every actor with its authority (Signer where the call relies on the account's signature; the payer
    // co-signs without one unless it is such an actor), the nonces of every signer, the fee after them; each signer
    // signs the keyed hash over the message and every signer's next key state (LEZ #1135, #1144, #1080).
    #[cfg(all(feature = "lez-040", not(feature = "lez-041")))]
    let (bytes, hash, max_fee, balance) = {
        let build = |max_fee: u128| Message040 {
            actors: actors.iter().zip(&signs).map(|(a, s)| (*a, if *s { Authority::Signer } else { Authority::None })).collect(),
            to,
            data: message.to_vec(),
            nonces: nonces.clone(),
            fee: Some(Fee { payer: payer_id, gas_limit, tip: 0, max_fee }),
            evidence: evidence.clone(),
        };
        // Its size as sent: the message, each signer's witness entry at its nonce, the transaction's tag byte.
        let entries: usize = nonces.iter().map(|(_, n)| lezkey040::entry_size(*n)).sum();
        let size = lezkey040::encode_message(&build(0))?.len() + 4 + entries + 1;
        let (_, max_fee) = lezkey::fee_for(gas_limit, size, be, bs);
        let balance = ceiling(max_fee)?;
        let bytes = lezkey040::encode_message(&build(max_fee))?;
        let next = with(|n| {
            nonces
                .iter()
                .map(|(id, nonce)| {
                    let a = n.accounts.iter().find(|a| &a.id == id).ok_or_else(|| "a signer outside the session".to_string())?;
                    lezkey040::next_key_state(a, *nonce)
                })
                .collect::<Result<Vec<_>, String>>()
        })?;
        let hash = lezkey040::message_with_keys(&bytes, &next);
        (bytes, hash, max_fee, balance)
    };
    // LEZ v0.4.1: the same call, and every signature bound to the zone the chain runs in (LEZ #1168): the network's,
    // read here before anything is signed — a network whose zone cannot be read is not signed for — and held to the
    // deployment's pin, which the open checked once (`zone_to_sign`).
    #[cfg(feature = "lez-041")]
    let (bytes, hash, max_fee, balance) = {
        let zone = zone_to_sign(&lez)?;
        let build = |max_fee: u128| Message040 {
            actors: actors.iter().zip(&signs).map(|(a, s)| (*a, if *s { Authority::Signer } else { Authority::None })).collect(),
            to,
            data: message.to_vec(),
            nonces: nonces.clone(),
            fee: Some(Fee { payer: payer_id, gas_limit, tip: 0, max_fee }),
            evidence: evidence.clone(),
        };
        // Its size as sent: the message, each signer's witness entry at its nonce, the transaction's tag byte.
        let entries: usize = nonces.iter().map(|(_, n)| lezkey040::entry_size(*n)).sum();
        let size = lezkey040::encode_message(&build(0))?.len() + 4 + entries + 1;
        let (_, max_fee) = lezkey::fee_for(gas_limit, size, be, bs);
        let balance = ceiling(max_fee)?;
        let bytes = lezkey040::encode_message(&build(max_fee))?;
        let next = with(|n| {
            nonces
                .iter()
                .map(|(id, nonce)| {
                    let a = n.accounts.iter().find(|a| &a.id == id).ok_or_else(|| "a signer outside the session".to_string())?;
                    lezkey040::next_key_state(a, *nonce)
                })
                .collect::<Result<Vec<_>, String>>()
        })?;
        let hash = lezkey040::message_with_keys(&bytes, &zone, &next);
        (bytes, hash, max_fee, balance)
    };
    let changed = match changed {
        Some(a) => Some((a, lez.state(&a)?)),
        None => None,
    };
    let id = pending_id()?;
    let signer_names: Vec<String> = signers.iter().map(named).collect();
    let record = json!({
        "pending_id": id,
        "kind": kind,
        "what": what,
        "payer": named(&payer_id),
        "signers": signer_names,
        "gas_limit": gas_limit,
        "max_fee": max_fee.to_string(),
        "fee_unit": "10^-9 LGO",
        "payer_balance": balance.to_string(),
        "message_hash": hex(&hash),
        "expires_in_s": PENDING_TTL.as_secs(),
        "signed": false,
    });
    with_mut(|n| {
        n.pending = Some(Pending {
            id,
            kind,
            bytes,
            #[cfg(not(feature = "lez-040"))]
            signers,
            hash,
            #[cfg(feature = "lez-040")]
            nonces,
            expect,
            changed,
            what: what.to_string(),
            payer,
            max_fee,
            reply,
            holding_of,
            private: None,
            made: Instant::now(),
        });
        Ok(())
    })?;
    Ok(record)
}

fn pending_id() -> Result<String, String> {
    let mut raw = [0u8; 16];
    getrandom::getrandom(&mut raw).map_err(|e| format!("no randomness from the operating system: {e}"))?;
    Ok(hex(&raw)[2..].to_string())
}

/// The most a private call's transaction is taken to weigh when its fee ceiling is priced (a succinct receipt and its
/// public part with room to spare): 2 MiB.
pub(crate) const PRIVATE_TX_BYTES: usize = 2 << 20;

/// Builds a private call (a claim to a private account, a private burn) for the person's approval, and sends nothing:
/// LEZ's wallet in lez_core executes, proves and sends it only after [`confirm`] with its id, as approved. Checked first,
/// before anything is shown for approval ([`private_ready`]): the program binary runs the deployment's image, lez_core's
/// wallet is this session's (its sequencer, its private /0) and the zone is the session's. Its fee is paid inside its
/// proof by the private account (no gas drop on this path): the approval names the most it may reserve, priced at the
/// network's fee state now for [`MAX_GAS`] and [`PRIVATE_TX_BYTES`], and the call is refused above [`MAX_FEE`].
/// `hidden` and `public`: what stays hidden and what LEZ sees, shown with it. `expect`: the actor it writes (a claim's
/// nullifier, a burn's record): written means applied.
#[allow(clippy::too_many_arguments)]
pub(crate) fn prepare_private(kind: &'static str, message: &[u8], accounts: &Value, root_index: usize, what: &str,
                              expect: WActor, reply: Value, hidden: Value, public: Value) -> Result<Value, String> {
    let list = accounts.as_array().ok_or("accounts")?;
    let first = list.first().ok_or("a private call names its private account first")?;
    let owner: [u8; 32] = fixed(&first["account"], "accounts[0].account")?;
    let index = with(|n| Ok(n.private.iter().position(|p| *p == owner)))?;
    if first["kind"] != "private_self" || index.is_none() {
        return Err("refused: a private call of this session starts at one of its own private accounts; nothing was signed or sent".into());
    }
    for (i, a) in list.iter().enumerate().skip(1) {
        if !matches!(a["kind"].as_str(), Some("pda" | "public")) {
            return Err(format!("refused: accounts[{i}] of a private call is {}: a private call here names its private account and the bridge's accounts only; nothing was signed or sent", a["kind"]));
        }
    }
    let ready = private_ready()?;
    let lez = lez()?;
    let (be, bs) = lez.base_fees()?;
    let (_, ceiling) = lezkey::fee_for(MAX_GAS, PRIVATE_TX_BYTES, be, bs);
    if ceiling > MAX_FEE {
        return Err(format!(
            "refused: at the network's fee state this private call may reserve up to {ceiling} units (10^-9 LGO), above this module's ceiling of {MAX_FEE}: nothing was signed or sent"
        ));
    }
    let id = pending_id()?;
    let hash = ferrata_bridge_core::sha256(message);
    let program_hex = with(|n| Ok(hex(n.program.value())))?;
    let a = index.expect("checked above");
    let record = json!({
        "pending_id": id,
        "kind": kind,
        "what": what,
        "private": true,
        "payer": format!("your private account /{a}, inside the call's proof (no gas drop here): the surplus over the fee charged comes back to it"),
        "signers": [],
        "by": "LEZ's wallet in lez_core executes and proves it with your private account's keys, then sends it; nothing of it is signed by this module",
        "gas_limit": MAX_GAS,
        "max_fee": ceiling.to_string(),
        "fee_unit": "10^-9 LGO",
        "fee_rule": "before it is proven lez_core prices it (a dry run): above this ceiling it is refused, nothing signed or sent",
        "message_hash": hex(&hash),
        "message_hash_is": "SHA-256 of the bridge message LEZ's wallet is asked to execute (the transaction's own hash is known once it is proven)",
        "hidden": hidden,
        "public_on_lez": public,
        "checks": ready,
        "expires_in_s": PENDING_TTL.as_secs(),
        "signed": false,
    });
    with_mut(|n| {
        n.pending = Some(Pending {
            id,
            kind,
            bytes: message.to_vec(),
            #[cfg(not(feature = "lez-040"))]
            signers: Vec::new(),
            hash,
            #[cfg(feature = "lez-040")]
            nonces: Vec::new(),
            expect: Some(expect),
            changed: None,
            what: what.to_string(),
            payer: a as u32,
            max_fee: ceiling,
            reply,
            holding_of: 0,
            private: Some(PrivateSend { message_hex: hex(message), accounts: accounts.clone(), root_index: root_index as u64, program_hex,
                                        ceiling, gas_ceiling: MAX_GAS }),
            made: Instant::now(),
        });
        Ok(())
    })?;
    Ok(record)
}

/// The private call `p` sent through LEZ's wallet in lez_core, as approved: the session's checks again, then lez_core's
/// dry run (its fee reserve and gas held to the approved ceilings; the program's own refusal named), then the send
/// (executed, proven and sent there), its block (`getTransaction`) and whether it applied (the actor it writes exists).
/// No other path: a failure is said with its reason, and nothing else is sent.
fn confirm_private(p: Pending, ps: PrivateSend) -> Result<Value, String> {
    let checks = private_ready()?;
    let lez = lez()?;
    crate::jobs::phase("pricing", json!({ "by": "lez_core: a dry run of the call (executed unproven, nothing sent)" }));
    let dry = crate::lez::dry_run_private(&ps.message_hex, &ps.accounts, ps.root_index, &ps.program_hex)?;
    let reserve: u128 = dry["reserve"].as_str().and_then(|r| r.parse().ok()).ok_or_else(|| format!("lez_core's dry run named no fee reserve: {dry}"))?;
    let cycles: u64 = dry["cycles"].as_str().and_then(|c| c.parse().ok()).unwrap_or(0);
    if let Some(why) = dry["revert_reason"].as_str() {
        return Err(format!("refused before anything was signed or sent: the bridge program refuses this call in lez_core's dry run: {why}"));
    }
    if reserve > ps.ceiling || reserve > MAX_FEE {
        return Err(format!(
            "refused before anything was signed or sent: LEZ's wallet would reserve {reserve} units (10^-9 LGO) for this call's fee, above the {} you approved (this module's ceiling is {MAX_FEE})",
            ps.ceiling
        ));
    }
    if cycles > ps.gas_ceiling {
        return Err(format!("refused before anything was signed or sent: the call's public part takes {cycles} cycles, above the gas ceiling of {} you approved", ps.gas_ceiling));
    }
    with_mut(|n| {
        burn_leaves(n, &p);
        Ok(())
    })?;
    let sent = crate::lez::send_private(&ps.message_hex, &ps.accounts, ps.root_index, &ps.program_hex, &p.what)?;
    let hash = sent["reply"]["tx_hash"].as_str().unwrap_or("").trim_start_matches("0x").to_string();
    crate::jobs::phase("sent", json!({ "tx_hash": hash, "prove_ms": sent["prove_ms"], "by": "lez_core (LEZ's wallet: executed, proven and sent there)",
                                         "waiting_for": "the block that applies it" }));
    let t0 = Instant::now();
    let block = loop {
        if let Some(b) = lez.block_of(&hash)? {
            break b;
        }
        if t0.elapsed() > Duration::from_secs(600) {
            return Err(format!("{}: transaction {hash} is not in a LEZ block after ten minutes; check before trying again", p.what));
        }
        std::thread::sleep(Duration::from_secs(2));
    };
    let (applied, per) = lez.applied(block, &hash, || p.expect.as_ref().map(|a| Ok(lez.state(a)?.is_some())).transpose())?;
    let mut out = p.reply;
    out["settled"] = json!(applied.unwrap_or(true));
    out["reverted"] = json!(applied == Some(false));
    out["private"] = json!(true);
    out["what"] = json!(outcome(&p.what, block, &hash, applied));
    out["tx_hash"] = json!(hash);
    out["block"] = json!(block);
    out["fee"] = json!({ "reserved_at_most": reserve.to_string(), "approved_ceiling": ps.ceiling.to_string(), "unit": "10^-9 LGO",
                         "paid_by": format!("your private account /{} (inside the proof)", p.payer), "dry_run": dry });
    out["proof"] = json!({ "by": "LEZ's wallet inside Logos Core (lez_core.send_generic_private_transaction_with_accounts): executed and proven there, verified by the sequencer",
                           "prove_ms": sent["prove_ms"], "program_bin_sha256": sent["program_bin_sha256"] });
    out["lez"] = json!({ "via": "lez_core", "synced_to": sent["synced_to"], "attempts": sent["attempts"], "checks": checks,
                         "poll_transaction_status": crate::lez::poll(&hash), "applied_per": format!("this module: getTransaction (its block), then {per}") });
    out["approved"] = json!({ "pending_id": p.id, "message_hash": hex(&p.hash) });
    Ok(out)
}

const NOT_PENDING: &str = "refused: no transaction waits for approval under this id (it was sent, replaced by a newer one, or \
the session closed): prepare it again";

/// The kind ("claim", "burn") of the transaction waiting under `id`.
pub(crate) fn pending_kind(id: &str) -> Result<&'static str, String> {
    with(|n| n.pending.as_ref().filter(|p| p.id == id).map(|p| p.kind).ok_or_else(|| NOT_PENDING.to_string()))
}

/// Signs the transaction waiting under `id` exactly as [`prepare`] built it (once: it no longer waits), sends it to
/// the network's RPC and waits for its block; the step's reply, completed. Run in a job's thread.
pub(crate) fn confirm(id: &str) -> Result<Value, String> {
    let lez = lez()?;
    let private = with_mut(|n| {
        if !matches!(&n.pending, Some(p) if p.id == id && p.private.is_some()) {
            return Ok(None);
        }
        let mut p = n.pending.take().expect("checked above");
        if p.made.elapsed() >= PENDING_TTL {
            return Err("refused: the approval waited more than five minutes (fees and the chain move): prepare it again".to_string());
        }
        let ps = p.private.take().expect("checked above");
        Ok(Some((p, ps)))
    })?;
    if let Some((p, ps)) = private {
        return confirm_private(p, ps);
    }
    let (p, tx) = with_mut(|n| {
        match &n.pending {
            Some(p) if p.id == id => {}
            _ => return Err(NOT_PENDING.into()),
        }
        let p = n.pending.take().expect("checked above");
        if p.made.elapsed() >= PENDING_TTL {
            return Err("refused: the approval waited more than five minutes (nonces and fees move): prepare it again".into());
        }
        #[cfg(not(feature = "lez-040"))]
        let tx = {
            let witnesses = p
                .signers
                .iter()
                .map(|s| {
                    let a = n.accounts.iter().find(|a| &a.id == s).ok_or("a signer outside the session")?;
                    Ok((a.sign(&p.hash)?, a.pk))
                })
                .collect::<Result<Vec<_>, String>>()?;
            lezkey::encode_transaction(&p.bytes, &witnesses)
        };
        // LEZ v0.4.0: one witness entry per signer, in account-id order, each with the key of its nonce.
        #[cfg(feature = "lez-040")]
        let tx = {
            let entries = p
                .nonces
                .iter()
                .map(|(s, nonce)| {
                    let a = n.accounts.iter().find(|a| &a.id == s).ok_or("a signer outside the session")?;
                    let mut aux = [0u8; 32];
                    getrandom::getrandom(&mut aux).map_err(|e| format!("no randomness from the operating system: {e}"))?;
                    a.entry(&p.hash, *nonce, &aux)
                })
                .collect::<Result<Vec<_>, String>>()?;
            lezkey040::encode_transaction(&p.bytes, &entries)?
        };
        burn_leaves(n, &p);
        Ok((p, tx))
    })?;
    let (wire, hash) = lezkey::wire(&tx);
    crate::jobs::phase("sent", json!({ "by": "ferrata_bridge_module (network session): signed here after your approval, sent to the network's RPC", "tx_hash": hash }));
    let answered = lez.call("sendTransaction", json!([wire]))?;
    if answered.as_str().is_some_and(|a| !a.trim_start_matches("0x").eq_ignore_ascii_case(&hash)) {
        return Err(format!("{}: the RPC named the transaction {answered}, not {hash}", p.what));
    }
    let t0 = Instant::now();
    let block = loop {
        if let Some(b) = lez.block_of(&hash)? {
            break b;
        }
        if t0.elapsed() > Duration::from_secs(180) {
            return Err(format!("{}: transaction {hash} is not in a LEZ block after three minutes; check before trying again", p.what));
        }
        std::thread::sleep(Duration::from_secs(2));
    };
    let (applied, per) = lez.applied(block, &hash, || {
        Ok(match (&p.expect, &p.changed) {
            (Some(a), _) => Some(lez.state(a)?.is_some()),
            (None, Some((a, before))) => Some(lez.state(a)? != *before),
            (None, None) => None,
        })
    })?;
    let mut out = p.reply;
    out["settled"] = json!(applied.unwrap_or(true));
    out["reverted"] = json!(applied.map(|x| !x));
    out["applied_per"] = json!(per);
    out["what"] = json!(outcome(&p.what, block, &hash, applied));
    out["tx_hash"] = json!(hash);
    out["block"] = json!(block);
    out["tx_bytes"] = json!(tx.len());
    out["max_fee"] = json!(p.max_fee.to_string());
    out["payer"] = json!(format!("public /{}", p.payer));
    out["approved"] = json!({ "pending_id": p.id, "message_hash": hex(&p.hash) });
    out["balance"] = json!(holding(p.holding_of, &[0u8; 20]).map_or_else(|e| format!("not read again: {e}"), |h| h.to_string()));
    Ok(out)
}

/// One claim at the network's faucet for public account `/index` (its id and public key: a never-used account needs
/// the key as LEZ's admission evidence; on LEZ v0.4.0 its initial key state, 66 hex). The faucet's limits are its own (one claim per account per day). Its credit
/// is looked for while the call has time; the reply says when it was not seen yet.
pub(crate) fn faucet(index: u32) -> Result<Value, String> {
    let (id, key) = public_account(index)?;
    let (url, lez) = with(|n| Ok((n.faucet.clone(), n.lez.clone())))?;
    let url = url.ok_or("no faucet: this session was opened at a bare LEZ RPC address, which names none (fund the account another way)")?;
    let before = lez.balance(&id).unwrap_or(0);
    // A never-used account's admission key: its public key up to LEZ v0.4.0-rc3; its initial key state (66 hex) on
    // v0.4.0, which the test network's faucet takes on a v0.4.0 network.
    let body = json!({ "account": lezkey::id_string(&id), "public_key": key }).to_string();
    crate::outcalls::count(crate::outcalls::GATEWAY, "POST faucet");
    let (status, text, retry) = post(&url, &body, Duration::from_secs(120))?;
    let reply: Value = serde_json::from_str(&text).unwrap_or_else(|_| json!({ "ok": false, "error": format!("HTTP {status}") }));
    if reply["ok"] != true {
        let wait = retry.map(|s| format!(" (again in {s} s)")).unwrap_or_default();
        return Err(format!("the faucet answered: {}{wait}", reply["error"].as_str().unwrap_or("no reason given")));
    }
    let mut after = lez.balance(&id).unwrap_or(before);
    let t0 = Instant::now();
    while after <= before && t0.elapsed() < Duration::from_secs(30) && budget(Duration::MAX).is_ok_and(|left| left > Duration::from_secs(4)) {
        std::thread::sleep(Duration::from_secs(2));
        after = lez.balance(&id).unwrap_or(after);
    }
    Ok(json!({
        "account": index,
        "id": lezkey::id_string(&id),
        "tx_hash": reply["hash"],
        "credited": reply["credited"],
        "balance_before": before.to_string(),
        "balance": after.to_string(),
        "seen": after > before,
        "unit": "10^-9 LGO",
        "faucet": url,
    }))
}

/// The LGO balances (LEZ's native token, for fees) of the session's public accounts.
pub(crate) fn lgo_balances() -> Result<Vec<Value>, String> {
    let lez = lez()?;
    let ids = with(|n| Ok(n.accounts.iter().map(|a| (a.index, lezkey::id_string(&a.id))).collect::<Vec<_>>()))?;
    let balances = lez.each("getAccountBalance", ids.iter().map(|(_, id)| json!([id])).collect())?;
    let shown = |((index, id), balance): (&(u32, String), &Value)| Ok(json!({ "index": index, "id": id, "balance": amount(balance, "getAccountBalance")?.to_string() }));
    ids.iter().zip(&balances).map(shown).collect()
}

/// The header fields of an `eth_getBlockByHash` answer in the header's order (`true`: an integer); a block carries a
/// prefix of them (each fork appends). The relayer's list (`cli/src/relayer.rs` `HEADER_FIELDS`).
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

/// A block's RLP header rebuilt from an `eth_getBlockByHash` answer, as the relayer's `header_rlp`; the caller checks
/// its keccak against the hash it expects.
fn header_rlp(block: &Value) -> Result<Vec<u8>, String> {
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
        return Err(format!("the block's header fields are not a prefix of the known order ({late} without the fields before it)"));
    }
    if present < 15 {
        return Err(format!("the block has {present} of a header's 15 fields at least"));
    }
    let mut payload = Vec::new();
    for (name, int) in &HEADER_FIELDS[..present] {
        let text = block[*name].as_str().ok_or_else(|| format!("the block's {name} is not hex"))?;
        let digits = text.strip_prefix("0x").ok_or_else(|| format!("the block's {name} is not 0x-hex"))?;
        let bytes = if *int {
            // A quantity: big-endian without leading zero bytes (zero is the empty string).
            let even = if digits.len() % 2 == 1 { format!("0{digits}") } else { digits.to_string() };
            crate::unhex(&even)?.into_iter().skip_while(|b| *b == 0).collect::<Vec<u8>>()
        } else {
            crate::unhex(digits)?
        };
        payload.extend(item(&bytes));
    }
    let mut out = prefix(payload.len(), 0xc0);
    out.extend(payload);
    Ok(out)
}

/// The newest record of the configuration's attestation instance on LEZ, as a `Freeze`, `Pause` or `Tick` names it
/// (`{record_slot, header}`), and the attested time it gives in ms (`bw::record_time`, the bridge program's own rule):
/// the instance's finalized slot, its `header(id, slot)` record, and, for a record in the Gloas layout (it binds the
/// execution block's hash only), that block's RLP header, read through the session's Ethereum path and checked
/// against the recorded hash. Read only: nothing is signed or sent.
pub(crate) fn newest_record(config: &bw::BridgeConfig) -> Result<(Value, u64), String> {
    use ferrata_core::witness::{CompactStore, ExecutionSummary};
    let refused = |why: String| format!("refused before anything was signed or sent: {why}");
    let lez = lez()?;
    let eth = with(|n| Ok(n.eth.clone()))?;
    let instance = lez
        .state(&ferrata_lez_wire::instance_actor(config.attestation, &config.instance_id))?
        .filter(|b| !b.is_empty())
        .ok_or_else(|| refused("the zone holds no instance of the configuration's attestation program".into()))?;
    let instance = ferrata_lez_wire::InstanceState::try_from_slice(&instance).map_err(|e| format!("instance(id) holds no instance state: {e}"))?;
    if !instance.active {
        return Err(refused("the configuration's attestation instance is not active yet".into()));
    }
    let slot = CompactStore::decode(&instance.store).map_err(|e| format!("instance(id)'s store does not decode: {e:?}"))?.finalized.slot;
    let state = lez.state(&ferrata_lez_wire::header_actor(config.attestation, &config.instance_id, slot))?.unwrap_or_default();
    if state.is_empty() {
        return Err(refused(format!("no record at header(id, {slot}), the instance's finalized slot")));
    }
    let record = ferrata_lez_wire::RecordState::try_from_slice(&state).map_err(|e| format!("header(id, {slot}) holds no record: {e}"))?;
    let recorded = record.header().map_err(|c| format!("header(id, {slot})'s record does not decode (code {c})"))?;
    let header = match recorded.execution {
        ExecutionSummary::BlockHash(h) => {
            let mut rpc = crate::rpc::Rpc::from_request(&json!({ "eth": eth }), 15_000)?;
            let block = rpc.call("eth_getBlockByHash", json!([hex(&h), false]))?;
            if block.is_null() {
                return Err(refused(format!("this session's Ethereum endpoint does not serve block {}, which the record of slot {slot} binds", hex(&h))));
            }
            let rlp = header_rlp(&block)?;
            if crate::evm::keccak(&rlp) != h {
                return Err(refused(format!("the header this session's Ethereum endpoint gave for block {} does not hash to it", hex(&h))));
            }
            Some(rlp)
        }
        _ => None,
    };
    let now_ms = bw::record_time(&config.instance_id, config.evm_chain_id, &state, header.as_deref())
        .map_err(|c| refused(format!("the record at slot {slot} gives no attested time (the bridge program's code {c})")))?;
    Ok((json!({ "record_slot": slot, "header": header.map(|h| hex(&h)) }), now_ms))
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    /// A Freeze, Pause or Tick timed by a Gloas-layout record carries its execution block's RLP header, rebuilt here
    /// from an `eth_getBlockByHash` answer and checked against the recorded hash: a mainnet block of 9 Nov 2026 (the
    /// header fields of crates/ferrata-spectests/fixtures/mainnet-e2e-2026-11-09/block_26371634.json).
    /// A LEZ RPC that is not on this machine gets at most two requests a second from the module; a local one is not
    /// held back.
    #[test]
    fn a_public_lez_rpc_gets_at_most_two_requests_a_second() {
        let t0 = Instant::now();
        for _ in 0..3 {
            pace("https://lez.example");
        }
        assert!(t0.elapsed() >= Duration::from_millis(1000), "{:?}", t0.elapsed());
        let t1 = Instant::now();
        for _ in 0..3 {
            pace("http://127.0.0.1:9");
        }
        assert!(t1.elapsed() < Duration::from_millis(100), "{:?}", t1.elapsed());
    }

    /// Each public host is paced on its own: the same host again waits its half second, and a second https:// Ethereum RPC
    /// host is not held back while others wait for the first.
    #[test]
    fn a_public_ethereum_rpc_is_paced_per_host() {
        pace("https://eth-a.example/rpc");
        let t0 = Instant::now();
        pace("https://eth-a.example/rpc");
        assert!(t0.elapsed() >= Duration::from_millis(400), "{:?}", t0.elapsed());
        // Four requests wait for the first host's next turns; the second host's request goes before any of them. A busy
        // machine may hold this thread up for half a second itself: three tries.
        let goes_first = (0..3).any(|_| {
            let since = Instant::now();
            let waiting: Vec<_> = (0..4).map(|_| std::thread::spawn(|| pace("https://eth-a.example/rpc"))).collect();
            while NEXT_TURN.lock().unwrap().iter().find(|(h, _)| h == "eth-a.example").unwrap().1 < since + PUBLIC_RPC_GAP * 4 - Duration::from_millis(100) {
                std::thread::sleep(Duration::from_millis(1)); // until each of them has its turn
            }
            pace("https://eth-b.example/rpc");
            let first = waiting.iter().all(|w| !w.is_finished());
            for w in waiting {
                w.join().unwrap();
            }
            assert!(since.elapsed() >= PUBLIC_RPC_GAP * 3, "four turns in {:?}", since.elapsed());
            first
        });
        assert!(goes_first, "a request to one host waited for another host's");
    }

    /// LEZ's RPC answers several calls in one request; an RPC that does not answer all of them so is asked one by one.
    #[test]
    fn several_lez_reads_are_one_request_and_an_rpc_without_batches_is_asked_one_by_one() {
        // An account's balance is the number it is named by; "9" has none.
        fn balance(method: &str, p: &Value) -> Value {
            assert_eq!(method, "getAccountBalance");
            match p[0].as_str().unwrap() {
                "9" => json!({ "error": { "code": -32000, "message": "no such account" } }),
                n => json!(n.parse::<u64>().unwrap()),
            }
        }
        let ask = |how: &'static str, names: &[&str]| {
            let requests = Arc::new(Mutex::new(Vec::new()));
            let seen = requests.clone();
            let url = http_stand_in(move |req| {
                seen.lock().unwrap().push(req.as_array().map_or(1, Vec::len));
                let mut answer = rpc_answer(req, &balance);
                if let Value::Array(list) = &mut answer {
                    match how {
                        "in another order" => list.reverse(),
                        "one left out" => drop(list.pop()),
                        "one of them twice" => *list.last_mut().unwrap() = list[0].clone(),
                        "refused" => return (400, json!("no batches here")),
                        "one error for all" => return (200, json!({ "jsonrpc": "2.0", "id": null, "error": { "code": -32005, "message": "Batch requests are not supported" } })),
                        _ => {}
                    }
                }
                (200, answer)
            });
            let answers = Lez { url }.each("getAccountBalance", names.iter().map(|n| json!([n])).collect());
            let asked = requests.lock().unwrap().clone();
            (answers.map(|a| a.iter().map(|v| v.as_u64().unwrap()).collect::<Vec<_>>()), asked)
        };
        assert_eq!(ask("in another order", &["1", "2", "3"]), (Ok(vec![1, 2, 3]), vec![3]));
        for how in ["one left out", "one of them twice", "refused", "one error for all"] {
            assert_eq!(ask(how, &["1", "2", "3"]), (Ok(vec![1, 2, 3]), vec![3, 1, 1, 1]), "{how}");
        }
        assert_eq!(ask("as it is", &["4"]), (Ok(vec![4]), vec![1]), "one call is no batch");
        assert_eq!(ask("as it is", &[]), (Ok(vec![]), vec![]));
        let (e, asked) = ask("as it is", &["1", "9", "3"]);
        assert!(e.unwrap_err().contains("no such account"));
        assert_eq!(asked, [3, 1, 1], "the call that fails is asked by itself, and says why");
    }

    /// The open session reads Ethereum at `url` from now on, its vault's events from block `from`, those up to `newest`'s
    /// settled block by its reader.
    pub(crate) fn ethereum_at(url: &str, from: u64, newest: u64) {
        with_mut(|n| {
            n.eth = json!({ "via": "http", "rpc_url": url });
            n.from_block = from;
            n.vault_logs = VaultLogs::new(from, newest - VAULT_SETTLED);
            Ok(())
        })
        .unwrap();
    }

    /// What a LEZ sequencer answers for an account of the stand-in's bridge program that holds `state`.
    pub(crate) fn account_holding(state: Option<&Vec<u8>>) -> Value {
        json!({ "data": { "actor_states": { KNOWN[0].bridge_program: state } } })
    }

    /// The states a call needs come in few requests, each under its own name; the newest imported root is the one at the
    /// vault's leaf count or the first below it.
    #[test]
    fn a_calls_lez_states_come_in_few_requests_and_the_newest_root_is_the_nearest_to_the_count() {
        let _s = crate::jobs::tests::serial();
        let program = AccountId::new(lezkey::id_from_string(KNOWN[0].bridge_program).unwrap());
        let cid: Hash = fixed(&json!(KNOWN[0].config_id), "c").unwrap();
        let vault: [u8; 20] = fixed(&json!(KNOWN[0].vault), "vault").unwrap();
        let name = |a: WActor| lezkey::id_string(a.account_id.value());
        // `imported` roots on LEZ, the vault at `count` leaves: what the inputs are, and the calls of each request to LEZ.
        let read = |imported: &[u64], count: u64, params: Value| {
            close();
            let mut held: std::collections::HashMap<String, Vec<u8>> = imported.iter().map(|k| (name(bw::root_actor(program, &cid, *k)), vec![1, *k as u8])).collect();
            for (actor, state) in [
                (bw::config_actor(program, &cid), vec![2]),
                (bw::token_actor(program, &cid, &[0; 20]), vec![3, 0]),
                (bw::token_actor(program, &cid, &[0xc0; 20]), vec![3, 1]),
                (bw::holder_actor(program, &cid, AccountId::new([7; 32])), vec![4, 7]),
                (bw::nullifier_actor(program, &cid, KNOWN[0].evm_chain_id, &vault, &[8; 32]), vec![5, 8]),
            ] {
                held.insert(name(actor), state);
            }
            let asked = Arc::new(Mutex::new(Vec::new()));
            let log = asked.clone();
            let url = http_stand_in(move |req| {
                let answer = rpc_answer(req, &|method, p| match method {
                    "getAccount" => account_holding(held.get(p[0].as_str().unwrap())),
                    "eth_call" => json!(hex(&[[0u8; 24].as_slice(), &count.to_be_bytes()].concat())),
                    _ => Value::Null,
                });
                let first = req.get(0).unwrap_or(req);
                if first["method"] == "getAccount" {
                    log.lock().unwrap().push(req.as_array().map_or(1, Vec::len));
                }
                (200, answer)
            });
            SKIP_CHECKS.store(true, Ordering::SeqCst);
            let opened = open_sealed(&sealed(json!({ "network": url, "eth_rpc": "http://127.0.0.1:9" }), Some(PHRASE)).0);
            SKIP_CHECKS.store(false, Ordering::SeqCst);
            opened.unwrap();
            ethereum_at(&url, 1, 1_000);
            let out = inputs(&params).unwrap();
            close();
            let asked = asked.lock().unwrap().clone();
            (out, asked)
        };
        for (imported, count, newest, requests) in [
            (&[3, 20][..], 20, Some(20u64), vec![3]),
            (&[3, 15], 20, Some(15), vec![3, 7]),
            (&[3, 12], 20, Some(12), vec![3, 7, 12]),
            (&[1], 64, Some(1), vec![3, 7, 56]),
            (&[1], 65, None, vec![3, 7, 56]),
            (&[30], 20, None, vec![3, 7, 12]),
            (&[], 1, None, vec![3]),
            (&[0], 0, None, vec![3]),
        ] {
            let (out, asked) = read(imported, count, json!({}));
            let what = format!("{imported:?} of {count}");
            assert_eq!(asked, requests, "{what}");
            assert_eq!(out["imported"], json!(newest.into_iter().collect::<Vec<_>>()), "{what}");
            assert_eq!((&out["leaf_count"], &out["vault_leaf_count"]), (&json!(newest), &json!(count)), "{what}");
            assert_eq!(out["root_state"], json!(newest.map(|k| hex(&[1, k as u8]))), "{what}");
            assert_eq!((&out["config_state"], &out["token_state"]), (&json!("0x02"), &json!("0x0300")), "{what}");
            assert!(["token_states", "public_holder_states", "nullifier_state"].iter().all(|k| out[k].is_null()), "{out}");
        }
        // Another root than the newest, when a claim asks for its own; and what else a call can ask for.
        let coin = hex(&[0xc0; 20]);
        let (out, asked) = read(&[15, 20], 20, json!({ "leaf_count": 15, "token": coin, "tokens": [hex(&[0; 20]), coin, hex(&[0xd0; 20])],
                                                      "public_holders": [hex(&[6; 32]), hex(&[7; 32])], "nullifier": hex(&[8; 32]) }));
        assert_eq!(asked, [9, 1]);
        assert_eq!((&out["leaf_count"], &out["root_state"], &out["imported"]), (&json!(15), &json!("0x010f"), &json!([20])));
        assert_eq!((&out["token_state"], &out["token_states"]), (&json!("0x0301"), &json!(["0x0300", "0x0301", "0x"])));
        assert_eq!(out["public_holder_states"], json!([{ "account": hex(&[6; 32]), "state": "0x" }, { "account": hex(&[7; 32]), "state": "0x0407" }]));
        assert_eq!(out["nullifier_state"], "0x0508");
    }

    #[test]
    fn a_block_header_is_rebuilt_to_the_hash_a_record_binds() {
        let block: Value = serde_json::from_str(BLOCK_26371634).unwrap();
        let rlp = header_rlp(&block).unwrap();
        assert_eq!(hex(&crate::evm::keccak(&rlp)), block["hash"].as_str().unwrap());
        let mut gap = block.clone();
        gap.as_object_mut().unwrap().remove("withdrawalsRoot");
        assert!(header_rlp(&gap).unwrap_err().contains("not a prefix"));
        let mut other = block.clone();
        other["gasUsed"] = json!("0x1");
        assert_ne!(crate::evm::keccak(&header_rlp(&other).unwrap()), crate::evm::keccak(&rlp));
    }
    const BLOCK_26371634: &str = r#"{"parentHash":"0xe7cadd2b9f5026a08e5e5a1a81d6e435e6f4616c695c78431cd73cec053e2e0c","sha3Uncles":"0x1dcc4de8dec75d7aab85b567b6ccd41ad312451b948a7413f0a142fd40d49347","miner":"0x396343362be2a4da1ce0c1c210945346fb82aa49","stateRoot":"0x71679847dc5838e6e300f70c4a4e6e3d8790bb1ee91b06fcc902a2ecf1c54d95","transactionsRoot":"0x0ea6ad2864871e3c54a5b697109ef169efb5b6dde13c36a5eb398a26186f18b9","receiptsRoot":"0x524ef4d36445254b992159cb1d71c560dce2fb0c9b8547b09b7fda98c38a01a6","logsBloom":"0xfffefffff7fffffffbfdffffffbffffffffffffdffffffffffffffffffffffffffffffffffffffffffffffffffffffffffdffffffffffffff7fffffffffffffffffffffffffeffffffefff7ffffffffffffffffffffffffffffffffffffffffffffefffffffffffeffffffffffbfffeffffffffffffffffffffffffffffffffffffffffffffffffdf7ffffffffffffbffffffffffdffffffff7ffffffffffffffffffffffffffffffffffffffffeffffffffffffffffffffdfffffffffffffffffffffffffbfffffffffffffffffff7fffffffffffffff7ffffffffffffffffff7ffffffffffffffffffffffffffff7fffffffffffffffffffffffffffffffff","difficulty":"0x0","number":"0x1926632","gasLimit":"0x392a1e7","gasUsed":"0x1488569","timestamp":"0x6af0b05f","extraData":"0xe29ca82051756173617220287175617361722e77696e2920e29ca8","mixHash":"0x202540ddd3286d988d5537972574d6f7a37214f0f2a89d2b4063f58ffe3998b9","nonce":"0x0000000000000000","baseFeePerGas":"0x3e493f3","withdrawalsRoot":"0x03ebb51a0241d6818bfb4c0ed9ddaf54a8ab3f8eb85063de4c07fd8dfd1fb96a","blobGasUsed":"0x160000","excessBlobGas":"0xa82d1c1","parentBeaconBlockRoot":"0xb9d63c55779ccbfe6fad37d421747dcc03234e11614b24e6ec7afd6f581b9ea9","requestsHash":"0xe3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","hash":"0x91eb9e93780736ae07d61531b1be110908d8f45ecf807dedefa221339e2633f2"}"#;
    use std::io::{Read as _, Write as _};
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;

    /// Tests that open the network session without a network (session.rs's): the checks are replaced by
    /// [`checked_stand_in`] while this is set.
    pub(crate) static SKIP_CHECKS: AtomicBool = AtomicBool::new(false);
    /// A shorter idle limit for a test (milliseconds; 0: [`IDLE`]).
    pub(crate) static IDLE_MS: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    /// Select the internal F13 deployment for the next checked stand-in. Never compiled into the module.
    pub(crate) static F13_STAND_IN_DEPLOYMENT: AtomicBool = AtomicBool::new(false);

    pub(crate) const PHRASE: &str = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about";

    /// The zone the stand-in LEZ RPC serves on v0.4.1 (LEZ #1168): non-zero, so a signer that forgets the zone and
    /// signs for zeros fails the tests.
    #[cfg(feature = "lez-041")]
    pub(crate) const STAND_IN_ZONE: [u8; 32] = [0x41; 32];

    /// [`STAND_IN_ZONE`] as the deployment's `zone_id` names it (64 hex digits, `0x` optional for the parser).
    #[cfg(feature = "lez-041")]
    const STAND_IN_ZONE_HEX: &str = "4141414141414141414141414141414141414141414141414141414141414141";

    /// Select a deployment that pins its zone (the stand-in's, [`STAND_IN_ZONE_HEX`]) for the next checked stand-in:
    /// the signature-time zone check's tests. Never compiled into the module.
    #[cfg(feature = "lez-041")]
    static ZONE_PINNED_STAND_IN: AtomicBool = AtomicBool::new(false);

    /// Same loopback fixture coordinates as B1, but explicitly named this tree's program image. This deployment
    /// exists only in unit tests; production `KNOWN` is untouched, so no fictitious F13 network is advertised.
    static F13_DEPLOYMENT: Deployment = Deployment {
        name: "internal F13 stand-in (ferrata_bridge_lezfee)",
        bridge_program: "36iqVMFpfgHrwoeuVvZhXX3caM1JPBJh56PBw5A4H1rk",
        bridge_image_id: F13_IMAGE_ID,
        config_id: "3773b58836d2fa242e16b3eb580a15630de2a437218a432f52e5b01152ae67cd",
        evm_chain_id: 11_155_111,
        vault: "19499061cec0bac2a3e1869ba5ae6b403aa82787",
        from_block: 12_196_188,
        lez_from_block: 1,
        zone_id: None,
    };

    /// The network's deployment with its zone pinned to the stand-in's (LEZ #1168): only the signature-time zone
    /// check's tests open it, through [`checked_stand_in`] under [`ZONE_PINNED_STAND_IN`].
    #[cfg(feature = "lez-041")]
    static ZONE_PINNED_DEPLOYMENT: Deployment = Deployment {
        name: "internal stand-in (zone pinned)",
        bridge_program: "36iqVMFpfgHrwoeuVvZhXX3caM1JPBJh56PBw5A4H1rk",
        bridge_image_id: B1_IMAGE_ID,
        config_id: "3773b58836d2fa242e16b3eb580a15630de2a437218a432f52e5b01152ae67cd",
        evm_chain_id: 11_155_111,
        vault: "19499061cec0bac2a3e1869ba5ae6b403aa82787",
        from_block: 12_196_188,
        lez_from_block: 1,
        zone_id: Some(STAND_IN_ZONE_HEX),
    };

    /// The network as checked, for a stand-in LEZ RPC at `base/rpc` (no Ethereum side).
    pub(crate) fn checked_stand_in(base: &str) -> Result<Checked, String> {
        #[cfg(feature = "lez-041")]
        let dep = if ZONE_PINNED_STAND_IN.load(Ordering::SeqCst) {
            &ZONE_PINNED_DEPLOYMENT
        } else if F13_STAND_IN_DEPLOYMENT.load(Ordering::SeqCst) {
            &F13_DEPLOYMENT
        } else {
            &KNOWN[0]
        };
        #[cfg(not(feature = "lez-041"))]
        let dep = if F13_STAND_IN_DEPLOYMENT.load(Ordering::SeqCst) { &F13_DEPLOYMENT } else { &KNOWN[0] };
        Ok(Checked {
            dep,
            source: COMPILED_IN,
            lez: Lez { url: format!("{base}/rpc") },
            faucet: Some(format!("{base}/faucet")),
            eth: Value::Null,
            vault: fixed(&json!(dep.vault), "vault")?,
            cid: fixed(&json!(dep.config_id), "config_id")?,
            program: AccountId::new(lezkey::id_from_string(dep.bridge_program)?),
            head: 5,
            eth_block: 1,
            checks: vec!["(a test: the network's checks were not run)".into()],
        })
    }

    /// The deployment this machine's settings name, for a test (instead of reading [`DEPLOYMENT_ENV`]).
    pub(crate) static LOCAL_STAND_IN: Mutex<Option<&'static Deployment>> = Mutex::new(None);

    /// The image id a test's program binary runs (instead of RISC Zero's computation, which needs a real guest).
    pub(crate) static IMAGE_OF: Mutex<Option<fn(&[u8]) -> Result<[u8; 32], String>>> = Mutex::new(None);

    /// A bare LEZ RPC's checks, for a stand-in at `rpc`: the deployment this machine's settings name when a test set one
    /// ([`LOCAL_STAND_IN`]), else the stand-in's (no faucet; no Ethereum side).
    pub(crate) fn checked_stand_in_rpc(rpc: &str) -> Result<Checked, String> {
        let local = *LOCAL_STAND_IN.lock().unwrap();
        let mut c = checked_stand_in(rpc.trim_end_matches("/rpc"))?;
        c.lez = Lez { url: rpc.to_string() };
        c.faucet = None;
        if let Some(d) = local {
            c.dep = d;
            c.source = FROM_THIS_MACHINE;
            c.vault = fixed(&json!(d.vault), "vault")?;
            c.cid = fixed(&json!(d.config_id), "config_id")?;
            c.program = AccountId::new(lezkey::id_from_string(d.bridge_program)?);
        }
        Ok(c)
    }

    /// The view's side of a new channel: open_network's parameters (`params` with key_id, view_key and the sealed
    /// phrase, or generate) and the view's keys; the module's one-time key waits in seal.rs.
    pub(crate) fn sealed(mut params: Value, phrase: Option<&str>) -> (Value, seal::Keys) {
        let (id, module_pk) = seal::new_key().unwrap();
        let (view, view_pk) = seal::view_side(&[9u8; 32], &module_pk);
        params["key_id"] = json!(id);
        params["view_key"] = json!(hex(&view_pk));
        match phrase {
            Some(p) => {
                let (ct, tag) = view.seal_phrase(p.as_bytes());
                params["phrase_sealed"] = json!({ "ct": hex(&ct), "mac": hex(&tag) });
            }
            None => params["generate"] = json!(true),
        }
        (params, view)
    }

    /// `open` as the module runs it: the one-time key of `params` agreed first.
    fn open_sealed(params: &Value) -> Result<(Value, Value), String> {
        let view_pk: [u8; 32] = fixed(&params["view_key"], "view_key")?;
        let (channel, _) = seal::agree(params["key_id"].as_u64().unwrap(), &view_pk)?;
        open(params, channel)
    }

    /// A stand-in LEZ JSON-RPC at `<url>/rpc`: public account /0 of the test phrase holds `held` base units of ETH on
    /// the bridge; any other account has no state until a `sendTransaction` arrives (then every one has, so that the
    /// call's actor reads as written). Each request waits `delay` first. Returns the URL and the methods asked, with
    /// the transactions sent.
    pub(crate) struct StandIn {
        pub url: String,
        pub methods: Arc<Mutex<Vec<String>>>,
        pub sent: Arc<Mutex<Vec<String>>>,
        /// Claims a strict stand-in decoded, in its program's layout, from accepted public transactions.
        pub decoded: Arc<Mutex<Vec<deployed::DecodedClaim>>>,
        pub base_fee: Arc<std::sync::atomic::AtomicU64>,
        /// The nonce getAccountsNonces answers for every account (0 unless a test sets it).
        pub nonce: Arc<std::sync::atomic::AtomicU64>,
        /// The zone's blocks from block 1 on (five without a transaction until a test sets others), and with them its head.
        pub blocks: Arc<Mutex<Vec<Vec<u8>>>>,
        /// Whether the next transactions are applied: each then gets a block of its own that says so. `None` (until a test
        /// sets it): a transaction is said to be in block 6, which the network does not give.
        pub receipt: Arc<Mutex<Option<bool>>>,
        /// The zone this stand-in answers for getZoneId now (v0.4.1, LEZ #1168): [`STAND_IN_ZONE`] until a test moves
        /// it, so the signature-time zone check can meet a network whose zone moved after the session opened.
        #[cfg(feature = "lez-041")]
        pub zone: Arc<Mutex<[u8; 32]>>,
    }

    /// A LEZ v0.4.0 public message as `lezkey040::encode_message` writes it, read back field by field (every byte).
    #[cfg(feature = "lez-040")]
    #[derive(Debug)]
    pub(crate) struct Message040View {
        pub actors: Vec<([u8; 32], [u8; 32], u8)>,
        pub authorized: Vec<[u8; 32]>,
        pub to: ([u8; 32], [u8; 32]),
        pub data: Vec<u8>,
        pub nonces: Vec<([u8; 32], u128)>,
        pub fee: Option<([u8; 32], u64, u64, u128)>,
        pub evidence: Vec<Vec<u8>>,
    }

    #[cfg(feature = "lez-040")]
    pub(crate) fn decode_message040(m: &[u8]) -> Message040View {
        let mut at = 0usize;
        let mut take = |n: usize| -> Vec<u8> {
            let s = m.get(at..at + n).expect("the message ends early").to_vec();
            at += n;
            s
        };
        let id = |b: Vec<u8>| -> [u8; 32] { b.try_into().unwrap() };
        let count = |b: Vec<u8>| u32::from_le_bytes(b.try_into().unwrap()) as usize;
        let n = count(take(4));
        // execution_state.rs `Authority`: None (0) or Signer (1), no other.
        let authority = |b: Vec<u8>| match b[0] {
            a @ (0 | 1) => a,
            a => panic!("authority {a}: not an Authority variant"),
        };
        let actors = (0..n).map(|_| (id(take(32)), id(take(32)), authority(take(1)))).collect();
        let n = count(take(4));
        let authorized = (0..n).map(|_| id(take(32))).collect();
        assert_eq!(count(take(4)), 0, "no promotions");
        assert_eq!(count(take(4)), 0, "no private signers");
        let to = (id(take(32)), id(take(32)));
        let n = count(take(4));
        let data = take(n);
        let n = count(take(4));
        let nonces = (0..n).map(|_| (id(take(32)), u128::from_le_bytes(take(16).try_into().unwrap()))).collect();
        let fee = match take(1)[0] {
            0 => None,
            1 => Some((
                id(take(32)),
                u64::from_le_bytes(take(8).try_into().unwrap()),
                u64::from_le_bytes(take(8).try_into().unwrap()),
                u128::from_le_bytes(take(16).try_into().unwrap()),
            )),
            t => panic!("fee option tag {t}"),
        };
        let n = count(take(4));
        let evidence = (0..n)
            .map(|_| match take(1)[0] {
                // A key state: signing_key.rs `KeyType` Schnorr (0) is the only one, then its commitment.
                0 => {
                    let key = take(33);
                    assert_eq!(key[0], 0, "evidence key type {}: not a KeyType variant", key[0]);
                    key
                }
                1 => take(64),
                t => panic!("evidence tag {t}"),
            })
            .collect();
        assert_eq!(at, m.len(), "bytes after the message's last field");
        // LEZ's maps refuse any repeat and are written in key order; the authorized accounts are the nonce map's keys.
        let (actors, nonces): (Vec<([u8; 32], [u8; 32], u8)>, Vec<([u8; 32], u128)>) = (actors, nonces);
        assert!(actors.windows(2).all(|w| (w[0].0, w[0].1) < (w[1].0, w[1].1)), "actors repeated or out of order");
        assert!(nonces.windows(2).all(|w| w[0].0 < w[1].0), "nonces repeated or out of order");
        let authorized: Vec<[u8; 32]> = authorized;
        assert_eq!(authorized, nonces.iter().map(|n| n.0).collect::<Vec<_>>(), "authorized accounts = the nonce keys");
        // transaction_message.rs `check_signers` (UnsignedAuthority) and fees.rs `is_fee_authorized`: a Signer actor's
        // account and the fee's payer are in the nonce map (review round 6).
        assert!(actors.iter().all(|a| a.2 == 0 || authorized.contains(&a.0)), "a Signer actor that does not sign");
        let fee: Option<([u8; 32], u64, u64, u128)> = fee;
        assert!(fee.is_none_or(|f| authorized.contains(&f.0)), "a fee payer that does not sign");
        Message040View { actors, authorized, to, data, nonces, fee, evidence }
    }

    /// The tests' v0.4.0 decoder refuses what LEZ refuses (review round 4): a third evidence variant, a repeated actor.
    #[cfg(feature = "lez-040")]
    #[test]
    #[should_panic(expected = "a Signer actor that does not sign")]
    fn decode040_refuses_a_signer_outside_the_nonces() {
        let mut bytes = a_message040(1, false);
        bytes[4 + 65 + 64] = 1; // the second actor (account [2; 32], no nonce) made a Signer
        decode_message040(&bytes);
    }

    #[cfg(feature = "lez-040")]
    #[test]
    #[should_panic(expected = "a fee payer that does not sign")]
    fn decode040_refuses_a_payer_outside_the_nonces() {
        use crate::lezkey040::{encode_message, Authority, Message040};
        let a = lezkey::Actor { account: [1; 32], program: [9; 32] };
        let m = Message040 { actors: vec![(a, Authority::Signer)], to: a, data: vec![], nonces: vec![([1; 32], 0)],
                             fee: Some(Fee { payer: [3; 32], gas_limit: 5, tip: 0, max_fee: 9 }), evidence: vec![] };
        decode_message040(&encode_message(&m).unwrap());
    }

    #[cfg(feature = "lez-040")]
    #[test]
    #[should_panic(expected = "authority 2")]
    fn decode040_refuses_an_unknown_authority() {
        let mut bytes = a_message040(1, false);
        bytes[4 + 64] = 2; // the first actor's authority byte
        decode_message040(&bytes);
    }

    #[cfg(feature = "lez-040")]
    #[test]
    #[should_panic(expected = "evidence key type 2")]
    fn decode040_refuses_an_unknown_key_type() {
        use crate::lezkey040::{encode_message, Authority, Evidence040, Message040};
        let a = lezkey::Actor { account: [1; 32], program: [9; 32] };
        let mut key = [5u8; 33];
        key[0] = 2;
        let m = Message040 { actors: vec![(a, Authority::Signer)], to: a, data: vec![], nonces: vec![([1; 32], 0)], fee: None,
                             evidence: vec![Evidence040::Key(key)] };
        decode_message040(&encode_message(&m).unwrap());
    }

    #[cfg(feature = "lez-040")]
    fn a_message040(evidence_tag: u8, repeat_actor: bool) -> Vec<u8> {
        use crate::lezkey040::{encode_message, Authority, Evidence040, Message040};
        let a = |n: u8| lezkey::Actor { account: [n; 32], program: [9; 32] };
        let m = Message040 {
            actors: vec![(a(1), Authority::Signer), (a(2), Authority::None)],
            to: a(1),
            data: vec![7],
            nonces: vec![([1; 32], 0)],
            fee: Some(Fee { payer: [1; 32], gas_limit: 5, tip: 0, max_fee: 9 }),
            evidence: vec![Evidence040::Pda { program: [9; 32], seed: [3; 32] }],
        };
        let mut bytes = encode_message(&m).unwrap();
        let tail = bytes.len() - 65; // the evidence: its tag, then program and seed
        bytes[tail] = evidence_tag;
        if repeat_actor {
            // The second actor (account [2; 32]) written again in the first's place: the list keeps its length.
            let second = bytes[4 + 65..4 + 130].to_vec();
            bytes[4..4 + 65].copy_from_slice(&second);
        }
        bytes
    }

    #[cfg(feature = "lez-040")]
    #[test]
    fn decode040_reads_a_well_formed_message() {
        let v = decode_message040(&a_message040(1, false));
        assert_eq!((v.actors.len(), v.evidence.len(), v.nonces), (2, 1, vec![([1; 32], 0)]));
    }

    #[cfg(feature = "lez-040")]
    #[test]
    #[should_panic(expected = "evidence tag 2")]
    fn decode040_refuses_an_unknown_evidence_tag() {
        decode_message040(&a_message040(2, false));
    }

    #[cfg(feature = "lez-040")]
    #[test]
    #[should_panic(expected = "actors repeated or out of order")]
    fn decode040_refuses_a_repeated_actor() {
        decode_message040(&a_message040(1, true));
    }

    /// Account /0 of a seed, in the build's LEZ generation.
    pub(crate) fn account0(seed: &[u8; 64]) -> [u8; 32] {
        #[cfg(not(feature = "lez-040"))]
        return lezkey::public_accounts(seed, 1).unwrap()[0].id;
        #[cfg(feature = "lez-040")]
        return crate::lezkey040::public_accounts(seed, 1).unwrap()[0].id;
    }

    /// The root call's data out of a captured public LEZ transaction.
    fn captured_bridge_data(wire: &str) -> Result<Vec<u8>, String> {
        use base64::Engine as _;
        let raw = base64::engine::general_purpose::STANDARD.decode(wire).map_err(|e| e.to_string())?;
        let tx = raw.get(1..).ok_or("short public transaction")?;
        let mut at = 0usize;
        let mut take = |n: usize| -> Result<&[u8], String> {
            let out = tx.get(at..at + n).ok_or("truncated transaction message")?;
            at += n;
            Ok(out)
        };
        let count = |b: &[u8]| -> Result<usize, String> {
            Ok(u32::from_le_bytes(b.try_into().map_err(|_| "u32 length")?) as usize)
        };
        // An actor is its two account ids, and on LEZ v0.4.0 its authority byte; v0.4.0 adds the private signers' list.
        let actor_bytes = if cfg!(feature = "lez-040") { 65 } else { 64 };
        let actors = count(take(4)?)?;
        take(actors.checked_mul(actor_bytes).ok_or("actor count overflow")?)?;
        let signers = count(take(4)?)?;
        take(signers.checked_mul(32).ok_or("signer count overflow")?)?;
        if count(take(4)?)? != 0 {
            return Err("promoted actors in a public bridge call".into());
        }
        if cfg!(feature = "lez-040") && count(take(4)?)? != 0 {
            return Err("private signers in a public bridge call".into());
        }
        take(64)?;
        let data_len = count(take(4)?)?;
        Ok(take(data_len)?.to_vec())
    }

    /// A captured transaction's bridge call read as a plaintext claim in `layout`'s program's layout, and only that:
    /// a claim of the other layout, or any other message, fails rather than settling by send count.
    fn captured_claim(wire: &str, layout: BridgeProgram) -> Result<deployed::DecodedClaim, String> {
        let data = captured_bridge_data(wire)?;
        match deployed::decode_claim(&data) {
            Some(c) if !c.private && c.range.is_some() == (layout == BridgeProgram::B1) => Ok(c),
            Some(_) => Err(format!("{} stand-in: a claim in another layout", layout.name())),
            None => Err(format!("{} stand-in accepts a plaintext Claim only", layout.name())),
        }
    }

    /// token(cid, `token`) of deployment `dep` on LEZ: one denomination, `amount`, and no limits; every leaf below
    /// `known_until` under a known fee schedule.
    pub(crate) fn token_state(dep: &Deployment, token: [u8; 20], amount: u128, known_until: u64) -> Vec<u8> {
        let unlimited = bw::CapParams { capacity: u128::MAX, refill_per_second: u128::MAX };
        borsh::to_vec(&BridgeState::Token(bw::TokenState {
            config_id: fixed(&json!(dep.config_id), "config id").unwrap(),
            evm_chain_id: dep.evm_chain_id,
            vault: fixed(&json!(dep.vault), "vault").unwrap(),
            attestation: AccountId::new([6; 32]),
            instance_id: [7; 32],
            entry: bw::TokenEntry {
                token,
                lez_definition: [0; 32],
                decimals: 18,
                lez_unit: 1,
                unit_weight: 1,
                denominations: vec![amount],
                relay_fees: vec![0],
            },
            schedules: vec![bw::FeeSchedule {
                index: 0,
                from_leaf: 0,
                announced_at: 0,
                effective_at: 0,
                mint_fees: vec![5],
                burn_fees: vec![0],
                checkpoint_fees: vec![0],
            }],
            known_until,
            controls: bw::Controls {
                admin: [1; 32],
                freeze_authority: [2; 32],
                fee_recipient: [3; 32],
                floor: bw::CapParams { capacity: 1, refill_per_second: 1 },
                token_cap: unlimited,
                global_cap: unlimited,
            },
            gate: bw::Gate::new(unlimited, 0),
            pending: None,
            delisted: false,
            listing_slot: 0,
        }))
        .unwrap()
    }

    pub(crate) fn stand_in_lez(holder: [u8; 32], held: u128, delay: Duration) -> StandIn {
        stand_in_lez_impl(holder, held, delay, None)
    }

    fn stand_in_claims(holder: [u8; 32], held: u128, layout: BridgeProgram) -> StandIn {
        stand_in_lez_impl(holder, held, Duration::ZERO, Some(layout))
    }

    /// A JSON-RPC server on 127.0.0.1: `f` takes a request (one call, or a batch of them) and gives the HTTP status and
    /// the answer.
    pub(crate) fn http_stand_in(f: impl Fn(&Value) -> (u16, Value) + Send + Sync + 'static) -> String {
        let f = Arc::new(f);
        let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", l.local_addr().unwrap());
        std::thread::spawn(move || {
            for s in l.incoming() {
                let Ok(mut s) = s else { break };
                let f = f.clone();
                std::thread::spawn(move || {
                    let mut buf = Vec::new();
                    let mut chunk = [0u8; 8192];
                    let body = loop {
                        let n = s.read(&mut chunk).unwrap_or(0);
                        buf.extend_from_slice(&chunk[..n]);
                        if let Some(h) = buf.windows(4).position(|w| w == b"\r\n\r\n") {
                            let head = String::from_utf8_lossy(&buf[..h]).to_lowercase();
                            let len = head.lines().find_map(|l| l.strip_prefix("content-length:").and_then(|v| v.trim().parse::<usize>().ok())).unwrap_or(0);
                            if buf.len() >= h + 4 + len {
                                break buf[h + 4..h + 4 + len].to_vec();
                            }
                        }
                        if n == 0 {
                            break Vec::new();
                        }
                    };
                    let (status, answer) = f(&serde_json::from_slice(&body).unwrap_or(Value::Null));
                    let text = answer.to_string();
                    let _ = write!(s, "HTTP/1.1 {status} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}", text.len(), text);
                });
            }
        });
        url
    }

    /// JSON-RPC's answer to `req` by `f(method, params)` (a `result`, or `{"error": …}`): to one call, or to each of a batch.
    pub(crate) fn rpc_answer(req: &Value, f: &dyn Fn(&str, &Value) -> Value) -> Value {
        if let Value::Array(calls) = req {
            return calls.iter().map(|call| rpc_answer(call, f)).collect();
        }
        let out = f(req["method"].as_str().unwrap_or(""), &req["params"]);
        match out.get("error") {
            Some(e) => json!({ "jsonrpc": "2.0", "id": req["id"], "error": e }),
            None => json!({ "jsonrpc": "2.0", "id": req["id"], "result": out }),
        }
    }

    fn stand_in_lez_impl(holder: [u8; 32], held: u128, delay: Duration, claims: Option<BridgeProgram>) -> StandIn {
        let methods = Arc::new(Mutex::new(Vec::new()));
        let sent = Arc::new(Mutex::new(Vec::new()));
        let decoded = Arc::new(Mutex::new(Vec::new()));
        let base_fee = Arc::new(std::sync::atomic::AtomicU64::new(8));
        let nonce = Arc::new(std::sync::atomic::AtomicU64::new(0));
        let blocks = Arc::new(Mutex::new(zone::tests::empty_chain(5)));
        let receipt = Arc::new(Mutex::new(None));
        #[cfg(feature = "lez-041")]
        let zone = Arc::new(Mutex::new(STAND_IN_ZONE));
        let (m, tx, fee, messages, at_nonce, the_blocks, applied) =
            (methods.clone(), sent.clone(), base_fee.clone(), decoded.clone(), nonce.clone(), blocks.clone(), receipt.clone());
        #[cfg(feature = "lez-041")]
        let at_zone = zone.clone();
        let dep = &KNOWN[0];
        let cid: Hash = fixed(&json!(dep.config_id), "c").unwrap();
        let holder_state = borsh::to_vec(&BridgeState::Holder(bw::HolderState {
            holdings: vec![bw::Holding { config_id: cid, token: [0u8; 20], amount: held }],
            pending: None,
        }))
        .unwrap();
        let url = http_stand_in(move |req| {
            std::thread::sleep(delay);
            (200, rpc_answer(req, &|method, params| {
                m.lock().unwrap().push(method.to_string());
                let program = KNOWN[0].bridge_program;
                match method {
                    "getAccountsNonces" => json!([at_nonce.load(Ordering::SeqCst)]),
                    "getFeeState" => json!({ "base_fee_exec": fee.load(Ordering::SeqCst), "base_fee_stor": 8 }),
                    "getAccountBalance" => json!(10_000_000_000u64),
                    "getLastBlockId" => json!(the_blocks.lock().unwrap().len()),
                    "getBlockRange" => block_range(&the_blocks.lock().unwrap(), params),
                    // LEZ v0.4.1's zone RPC (LEZ #1168): the stand-in's zone as it stands now (`StandIn::zone`),
                    // what its transactions are signed for.
                    #[cfg(feature = "lez-041")]
                    "getZoneId" => json!(crate::hex(&*at_zone.lock().unwrap())),
                    "getTransaction" if applied.lock().unwrap().is_some() => json!(["tx", the_blocks.lock().unwrap().len()]),
                    "getTransaction" => json!(["tx", 6]),
                    "sendTransaction" => {
                        let wire = params[0].as_str().unwrap_or("").to_string();
                        if let Some(layout) = claims {
                            match captured_claim(&wire, layout) {
                                Ok(claim) => messages.lock().unwrap().push(claim),
                                Err(e) => return json!({ "error": { "code": -32000, "message": e } }),
                            }
                        }
                        if let Some(applied) = *applied.lock().unwrap() {
                            seal_block(&mut the_blocks.lock().unwrap(), &wire, applied);
                        }
                        tx.lock().unwrap().push(wire);
                        Value::Null
                    }
                    "getAccount" => {
                        let id = params[0].as_str().unwrap_or("");
                        let state = if id == lezkey::id_string(&holder) {
                            json!(holder_state)
                        } else if !tx.lock().unwrap().is_empty() {
                            json!([5, 0, 0])
                        } else {
                            Value::Null
                        };
                        json!({ "data": { "actor_states": { program: state } } })
                    }
                    _ => Value::Null,
                }
            }))
        });
        StandIn { url, methods, sent, decoded, base_fee, nonce, blocks, receipt, #[cfg(feature = "lez-041")] zone }
    }

    /// The zone's next block, holding the transaction sent as `wire`, applied or reverted.
    fn seal_block(blocks: &mut Vec<Vec<u8>>, wire: &str, applied: bool) {
        use base64::Engine as _;
        let sent = base64::engine::general_purpose::STANDARD.decode(wire).unwrap();
        let prev = blocks.last().unwrap()[40..72].try_into().unwrap();
        let tx = zone::tests::Tx { refused: !applied, ..zone::tests::tx(zone::tests::By::Sent, sent) };
        let id = blocks.len() as u64 + 1;
        blocks.push(zone::tests::encode_block(id, prev, &[tx]).0);
    }

    /// LEZ's answer to getBlockRange `[first, last]` over `blocks`, block 1 the first: each block's borsh in base64, those
    /// there are.
    fn block_range(blocks: &[Vec<u8>], params: &Value) -> Value {
        use base64::Engine as _;
        let (first, last) = (params[0].as_u64().unwrap() as usize, params[1].as_u64().unwrap() as usize);
        assert!(first >= 1 && last >= first && last - first < 1024, "LEZ refuses the range {first}..={last}");
        blocks.iter().take(last).skip(first - 1).map(|b| json!(base64::engine::general_purpose::STANDARD.encode(b))).collect()
    }

    #[test]
    fn endpoints_https_or_this_machine() {
        assert_eq!(endpoint("https://example.org/", "network").unwrap(), "https://example.org");
        assert!(endpoint("http://127.0.0.1:8080", "network").is_ok());
        assert!(endpoint("http://localhost:3040/rpc", "network").is_ok());
        assert!(endpoint("http://[::1]:3040", "network").is_ok());
        for bad in ["http://example.org", "http://10.0.0.5:8545", "http://192.168.1.2", "ftp://example.org", "example.org",
                    "https://user@example.org", "http://127.0.0.1.example.org", "https://n.example/?x=1", "https://n.example/#a"] {
            assert!(endpoint(bad, "network").is_err(), "{bad}");
        }
        assert!(same_origin("https://n.example", "//evil.example/rpc", "its RPC").is_err());
        assert!(same_origin("https://n.example", "https://evil.example/rpc", "its RPC").is_err());
        assert_eq!(same_origin("https://n.example", "/rpc", "its RPC").unwrap(), "https://n.example/rpc");
    }

    /// A stand-in network on 127.0.0.1: its `/wallet/config.json`, and an Ethereum JSON-RPC (any other path) answering
    /// `chain` for eth_chainId and `held` for the vault's lezConfigId(). One request per connection.
    fn stand_in(config: Value, chain: &'static str, held: String) -> String {
        stand_in_status(config, chain, held, 200, own_lez_status())
    }

    /// The answer to getSequencerStatus (the version check at open, on every build) of a sequencer of this build's LEZ: a
    /// v0.4.0 one's status, or a release candidate's method not found.
    fn own_lez_status() -> Value {
        if cfg!(feature = "lez-040") {
            json!({ "result": { "state": "online", "height": 16, "isOurTurn": true } })
        } else {
            json!({ "error": { "code": -32601, "message": "Method not found" } })
        }
    }

    /// The answer to getZoneId (asked at open by a v0.4.0 or v0.4.1 build) of a sequencer of this build's LEZ: v0.4.1's
    /// zone, or method not found (v0.4.0 and earlier do not serve it).
    fn own_lez_zone() -> Value {
        if cfg!(feature = "lez-041") {
            json!({ "result": "41".repeat(32) })
        } else {
            json!({ "error": { "code": -32601, "message": "Method not found" } })
        }
    }

    /// The stand-in network, answering getSequencerStatus with `reply` (a `result` or an `error`) and HTTP `code`, and
    /// getZoneId as this build's LEZ does.
    fn stand_in_status(config: Value, chain: &'static str, held: String, code: u16, reply: Value) -> String {
        stand_in_network(config, chain, held, code, reply, own_lez_zone())
    }

    /// [`stand_in_status`] with getZoneId answered by `zone` (a `result` or an `error`), with HTTP 200.
    fn stand_in_network(config: Value, chain: &'static str, held: String, code: u16, reply: Value, zone: Value) -> String {
        let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://{}", l.local_addr().unwrap());
        std::thread::spawn(move || {
            for s in l.incoming() {
                let Ok(mut s) = s else { break };
                let mut buf = Vec::new();
                let mut tmp = [0u8; 8192];
                loop {
                    let n = s.read(&mut tmp).unwrap_or(0);
                    if n == 0 {
                        break;
                    }
                    buf.extend_from_slice(&tmp[..n]);
                    if let Some(h) = buf.windows(4).position(|w| w == b"\r\n\r\n") {
                        let head = String::from_utf8_lossy(&buf[..h]).to_lowercase();
                        let len = head.lines().find_map(|l| l.strip_prefix("content-length:").and_then(|v| v.trim().parse::<usize>().ok())).unwrap_or(0);
                        if buf.len() >= h + 4 + len {
                            break;
                        }
                    }
                }
                let text = String::from_utf8_lossy(&buf).to_string();
                let body = if text.starts_with("GET /wallet/config.json") {
                    config.to_string()
                } else {
                    let b = text.find("\r\n\r\n").map_or("", |i| &text[i + 4..]);
                    let req: Value = serde_json::from_str(b).unwrap_or(Value::Null);
                    if req["method"] == "getSequencerStatus" {
                        let mut answer = reply.clone();
                        answer["jsonrpc"] = json!("2.0");
                        answer["id"] = req["id"].clone();
                        let body = answer.to_string();
                        let _ = write!(s, "HTTP/1.1 {code} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}", body.len(), body);
                        continue;
                    }
                    if req["method"] == "getZoneId" {
                        let mut answer = zone.clone();
                        answer["jsonrpc"] = json!("2.0");
                        answer["id"] = req["id"].clone();
                        let body = answer.to_string();
                        let _ = write!(s, "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}", body.len(), body);
                        continue;
                    }
                    let result = match req["method"].as_str().unwrap_or("") {
                        "eth_chainId" => json!(chain),
                        "eth_getCode" => json!("0x6080"),
                        "eth_call" => json!(held.clone()),
                        "eth_blockNumber" => json!("0x10"),
                        _ => Value::Null,
                    };
                    json!({ "jsonrpc": "2.0", "id": req["id"], "result": result }).to_string()
                };
                let _ = write!(s, "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}", body.len(), body);
            }
        });
        base
    }

    fn live_config() -> Value {
        json!({ "rpc": "/rpc", "faucet": "/faucet", "bridge": { "program": KNOWN[0].bridge_program, "configId": format!("0x{}", KNOWN[0].config_id),
                "vault": "0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787", "evmChainId": 11155111, "lezReady": true, "fromBlock": 12196188 } })
    }

    fn open_at(base: &str) -> String {
        let _s = crate::jobs::tests::serial();
        let (params, _) = sealed(json!({ "network": base, "eth_rpc": format!("{base}/eth") }), Some(PHRASE));
        let e = open_sealed(&params).err().expect("refused");
        assert!(!e.contains("abandon"), "the phrase must never appear in an error: {e}");
        e
    }

    #[test]
    fn refuses_an_unknown_program_id() {
        let mut c = live_config();
        c["bridge"]["program"] = json!("11111111111111111111111111111111");
        let e = open_at(&stand_in(c, "0xaa36a7", format!("0x{}", KNOWN[0].config_id)));
        assert!(e.contains("unknown program id 11111111111111111111111111111111"), "{e}");
    }

    #[test]
    fn refuses_a_vault_it_does_not_know() {
        let mut c = live_config();
        c["bridge"]["vault"] = json!("0x00000000000000000000000000000000000000aa");
        let e = open_at(&stand_in(c, "0xaa36a7", format!("0x{}", KNOWN[0].config_id)));
        assert!(e.contains("names vault 0x00000000000000000000000000000000000000aa") && e.contains("refused"), "{e}");
    }

    #[test]
    fn refuses_a_wrong_chain_id() {
        let e = open_at(&stand_in(live_config(), "0x1", format!("0x{}", KNOWN[0].config_id)));
        assert!(e.contains("wrong chain id") && e.contains("answers chain 1,"), "{e}");
    }

    /// LEZ v0.4.0 build: a network whose sequencer runs a LEZ before v0.4.0 (getSequencerStatus unknown: -32601, also
    /// behind the gateway's HTTP 403) or answers neither a status nor an error is refused at open.
    #[cfg(feature = "lez-040")]
    #[test]
    fn refuses_a_sequencer_of_another_lez() {
        let before = json!({ "error": { "code": -32601, "message": "Method not found" } });
        for code in [200, 403] {
            let e = open_at(&stand_in_status(live_config(), "0xaa36a7", format!("0x{}", KNOWN[0].config_id), code, before.clone()));
            assert!(e.contains("runs a LEZ before v0.4.0") && e.contains("before anything was signed"), "{code}: {e}");
        }
        for reply in [json!({ "result": null }), json!({ "result": { "state": "sleeping" } }), json!({ "error": { "code": -32000, "message": "x" } })] {
            let e = open_at(&stand_in_status(live_config(), "0xaa36a7", format!("0x{}", KNOWN[0].config_id), 200, reply.clone()));
            assert!(e.contains("its LEZ version is unknown") && e.contains("before anything was signed"), "{reply}: {e}");
        }
        // Not online yet (-31902) is still v0.4.0: the open goes on to the next check (here the vault's configuration).
        let e = open_at(&stand_in_status(live_config(), "0xaa36a7", format!("0x{}", "11".repeat(32)), 200,
                                         json!({ "error": { "code": -31902, "message": "not online" } })));
        assert!(e.contains("wrong vault"), "{e}");
    }

    /// LEZ v0.4.0 build: a network whose sequencer runs LEZ v0.4.1 (it serves getZoneId: a zone id, or the not-online
    /// error of a v0.4.1 sequencer still bootstrapping) is refused at open, before anything is signed (a v0.4.0
    /// signature is bound to no zone, and v0.4.1 refuses it, LEZ #1168); a getZoneId answer that names no version too.
    #[cfg(all(feature = "lez-040", not(feature = "lez-041")))]
    #[test]
    fn refuses_a_sequencer_of_lez_v041() {
        let cid = format!("0x{}", KNOWN[0].config_id);
        let online = json!({ "result": { "state": "online", "height": 16, "isOurTurn": true } });
        for zone in [json!({ "result": "41".repeat(32) }), json!({ "result": format!("0x{}", "41".repeat(32)) }),
                     json!({ "error": { "code": -31902, "message": "not online" } })] {
            let e = open_at(&stand_in_network(live_config(), "0xaa36a7", cid.clone(), 200, online.clone(), zone.clone()));
            assert!(e.contains("runs LEZ v0.4.1") && e.contains("built for LEZ v0.4.0") && e.contains("before anything was signed"), "{zone}: {e}");
        }
        for zone in [json!({ "result": null }), json!({ "result": "41" }), json!({ "error": { "code": -32000, "message": "x" } })] {
            let e = open_at(&stand_in_network(live_config(), "0xaa36a7", cid.clone(), 200, online.clone(), zone.clone()));
            assert!(e.contains("answered getZoneId") && e.contains("its LEZ version is unknown"), "{zone}: {e}");
        }
    }

    /// LEZ v0.4.1 build: a network whose sequencer runs LEZ v0.4.0 (getZoneId method not found) is refused at open, before
    /// anything is signed; one that serves a zone id goes on to the next check (here the vault's configuration).
    #[cfg(feature = "lez-041")]
    #[test]
    fn refuses_a_sequencer_of_lez_v040_on_v041() {
        let online = json!({ "result": { "state": "online", "height": 16, "isOurTurn": true } });
        let e = open_at(&stand_in_network(live_config(), "0xaa36a7", format!("0x{}", KNOWN[0].config_id), 200, online.clone(),
                                      json!({ "error": { "code": -32601, "message": "Method not found" } })));
        assert!(e.contains("runs LEZ v0.4.0") && e.contains("built for LEZ v0.4.1") && e.contains("before anything was signed"), "{e}");
        let e = open_at(&stand_in_network(live_config(), "0xaa36a7", format!("0x{}", "11".repeat(32)), 200, online,
                                      json!({ "result": "41".repeat(32) })));
        assert!(e.contains("wrong vault"), "{e}");
    }

    /// LEZ v0.4.1 build: a deployment that names its zone (LEZ #1168) pins it — the network's `getZoneId` must answer
    /// it before anything is signed, both zones named in the refusal; one that names none is never checked here (only
    /// [`check_network`]'s `is_some()` reaches [`deployment_zone`]), and the session signs for the network's zone as
    /// before the field.
    #[cfg(feature = "lez-041")]
    #[test]
    fn a_deployment_that_names_its_zone_pins_it() {
        // The stand-in LEZ RPC answers STAND_IN_ZONE for getZoneId (what its transactions are signed for).
        let stand_in = stand_in_lez([0u8; 32], 0, Duration::ZERO);
        let lez = Lez { url: stand_in.url.clone() };
        // A deployment pinned to the stand-in's zone, and one pinned to another: the same deployment otherwise.
        let with_zone = |zone: &'static str| Deployment {
            name: "a deployment that pins its zone",
            bridge_program: KNOWN[0].bridge_program,
            bridge_image_id: KNOWN[0].bridge_image_id,
            config_id: KNOWN[0].config_id,
            evm_chain_id: KNOWN[0].evm_chain_id,
            vault: KNOWN[0].vault,
            from_block: KNOWN[0].from_block,
            lez_from_block: 1,
            zone_id: Some(zone),
        };
        // The stand-in's zone as the deployment's `zone_id` names it (64 hex digits, `0x` optional for the parser).
        let zone_hex: &'static str = Box::leak(hex(&STAND_IN_ZONE)[2..].to_string().into_boxed_str());
        let line = deployment_zone(&with_zone(zone_hex), &lez).unwrap();
        assert!(line.contains(&format!("0x{zone_hex}")) && line.contains("pins"), "{line}");
        // With a `0x` and upper case, the pin is the same zone.
        let pinned = Box::leak(format!("0x{}", zone_hex.to_uppercase()).into_boxed_str());
        assert_eq!(deployment_zone(&with_zone(pinned), &lez).unwrap(), line);
        let e = deployment_zone(&with_zone(Box::leak("27".repeat(32).into_boxed_str())), &lez).unwrap_err();
        assert!(
            e.contains("refused before anything was signed or sent") && e.contains("another chain")
                && e.contains(&format!("whose zone is 0x{}", "27".repeat(32)))
                && e.contains(&format!("answers zone 0x{zone_hex}")),
            "{e}"
        );
        // A getZoneId answer that is no zone id names no chain to check against: refused (Lez::zone's own error).
        let null = stand_in_network(live_config(), "0xaa36a7", format!("0x{}", KNOWN[0].config_id), 200,
                                    json!({ "result": { "state": "online", "height": 16, "isOurTurn": true } }),
                                    json!({ "result": null }));
        let e = deployment_zone(&with_zone(Box::leak("27".repeat(32).into_boxed_str())), &Lez { url: format!("{null}/rpc") }).unwrap_err();
        assert!(e.contains("getZoneId: not a zone id"), "{e}");
    }

    /// LEZ v0.4.1 (LEZ #1168): the deployment's zone pin holds at every signature, not only at open. A session whose
    /// deployment pins its zone (here the stand-in's, through [`ZONE_PINNED_STAND_IN`]; `KNOWN`'s names none, so the
    /// check is latent there) prepares a call as before while the network answers the pinned zone; when the zone moves
    /// behind the same endpoint — a re-genesis after the open — the next call is refused before anything is signed,
    /// both zones named, and the earlier approval still waits untouched.
    #[cfg(feature = "lez-041")]
    #[test]
    fn a_signature_is_refused_when_the_networks_zone_moves_after_open() {
        let _s = crate::jobs::tests::serial();
        close();
        SKIP_CHECKS.store(true, Ordering::SeqCst);
        ZONE_PINNED_STAND_IN.store(true, Ordering::SeqCst);
        let seed = lezkey::seed_of_phrase(PHRASE).unwrap();
        let id0 = account0(&seed);
        let dep = &KNOWN[0];
        let program = AccountId::new(lezkey::id_from_string(dep.bridge_program).unwrap());
        let cid: Hash = fixed(&json!(dep.config_id), "c").unwrap();
        let holder = *bw::holder_actor(program, &cid, AccountId::new(id0)).account_id.value();
        let net = stand_in_lez(holder, 1_000_000_000_000_000, Duration::ZERO);
        let (methods, sent) = (net.methods.clone(), net.sent.clone());
        let (params, _) = sealed(json!({ "network": net.url, "eth_rpc": "http://127.0.0.1:9" }), Some(PHRASE));
        let (s, _) = open_sealed(&params).unwrap();
        assert!(s.get("chain_id").is_some(), "a session opened: {s}");
        SKIP_CHECKS.store(false, Ordering::SeqCst);
        ZONE_PINNED_STAND_IN.store(false, Ordering::SeqCst);
        let me = bw::own_actor(program, AccountId::new(id0));
        let accounts = json!([
            { "account": hex(me.account_id.value()), "program": hex(me.program_account_id.value()), "kind": "signer" },
            { "account": hex(bw::config_actor(program, &cid).account_id.value()), "program": hex(program.value()), "kind": "pda",
              "seed": hex(bw::config_seed(&cid).as_bytes()) },
        ]);
        // The network answers the pinned zone: the burn is prepared for the person's approval as before.
        let record = prepare("burn", b"a burn", &accounts, 0, "Burn (public) of /0", 0, None, BURN_GAS, json!({ "i": 0 }), 0).unwrap();
        let waiting = record["pending_id"].as_str().unwrap().to_string();
        // The zone moves behind the same endpoint (a re-genesis after the open): the next call is refused before
        // anything is signed, both zones named.
        *net.zone.lock().unwrap() = [0x27; 32];
        let e = prepare("burn", b"a burn", &accounts, 0, "Burn (public) of /0", 0, None, BURN_GAS, json!({ "i": 1 }), 0).unwrap_err();
        assert!(
            e.contains("refused before anything was signed or sent") && e.contains("another chain")
                && e.contains(&format!("pins zone 0x{}", "41".repeat(32)))
                && e.contains(&format!("answers zone 0x{}", "27".repeat(32)))
                && e.contains("moved since the session opened"),
            "{e}"
        );
        // The zone was read again for the refused call, and nothing was signed or sent: the earlier approval still
        // waits, and no transaction left the stand-in.
        assert_eq!(methods.lock().unwrap().iter().filter(|m| *m == "getZoneId").count(), 2, "the zone read at every signature");
        assert_eq!(with(|n| Ok(n.pending.as_ref().map(|p| p.id.clone()))).unwrap(), Some(waiting));
        assert!(sent.lock().unwrap().is_empty(), "nothing was sent");
        close();
        assert!(!is_open());
    }

    /// A release candidate's build (the test network's): a network whose sequencer runs LEZ v0.4.0 (it answers
    /// getSequencerStatus with its state, or with v0.4.0's not-online error) is refused at open (check_network, before the
    /// phrase is opened or any session exists, so nothing can be prepared or signed), as a v0.4.0 build refuses an earlier
    /// LEZ; an answer that names no version is refused too. Method not found (an rc sequencer, or the test network's
    /// gateway with HTTP 403) goes on to the next check.
    #[cfg(not(feature = "lez-040"))]
    #[test]
    fn refuses_a_sequencer_of_lez_v040() {
        let cid = format!("0x{}", KNOWN[0].config_id);
        for reply in [json!({ "result": { "state": "online", "height": 16, "isOurTurn": true } }),
                      json!({ "result": { "state": "bootstrapping", "targetSlot": 9, "replayedUpToSlot": null, "height": null } }),
                      json!({ "error": { "code": -31902, "message": "not online" } })] {
            let e = open_at(&stand_in_status(live_config(), "0xaa36a7", cid.clone(), 200, reply.clone()));
            assert!(e.contains("runs LEZ v0.4.0") && e.contains("before anything was signed"), "{reply}: {e}");
        }
        for reply in [json!({ "result": null }), json!({ "result": { "state": "sleeping" } }), json!({ "error": { "code": -32000, "message": "x" } })] {
            let e = open_at(&stand_in_status(live_config(), "0xaa36a7", cid.clone(), 200, reply.clone()));
            assert!(e.contains("its LEZ version is unknown") && e.contains("before anything was signed"), "{reply}: {e}");
        }
        // Method not found, directly or behind the gateway's HTTP 403: an rc network, so the open goes on (here to the
        // vault's configuration, which this stand-in does not hold).
        for code in [200, 403] {
            let e = open_at(&stand_in_status(live_config(), "0xaa36a7", format!("0x{}", "11".repeat(32)), code,
                                             json!({ "error": { "code": -32601, "message": "Method not found" } })));
            assert!(e.contains("wrong vault"), "{code}: {e}");
        }
    }

    #[test]
    fn refuses_a_vault_that_holds_another_configuration() {
        let e = open_at(&stand_in(live_config(), "0xaa36a7", format!("0x{}", "11".repeat(32))));
        assert!(e.contains("wrong vault") && e.contains("holds configuration 0x1111"), "{e}");
    }

    #[test]
    fn refuses_plain_http_to_another_host() {
        let _s = crate::jobs::tests::serial();
        let (params, _) = sealed(json!({ "network": "http://example.org" }), Some(PHRASE));
        let e = open_sealed(&params).err().unwrap();
        assert!(e.contains("plain http:// is refused"), "{e}");
        let base = stand_in(live_config(), "0xaa36a7", format!("0x{}", KNOWN[0].config_id));
        let (params, _) = sealed(json!({ "network": base, "eth_rpc": "http://10.1.2.3:8545" }), Some(PHRASE));
        let e = open_sealed(&params).err().unwrap();
        assert!(e.contains("eth_rpc") && e.contains("plain http:// is refused"), "{e}");
        // Neither reached anything: no session.
        assert!(!is_open());
    }

    #[test]
    fn a_bad_phrase_is_refused_without_naming_a_word() {
        let _s = crate::jobs::tests::serial();
        // The phrase is opened only after the network's checks (review round 2, MF3): those pass here (a stand-in).
        let (params, _) = sealed(json!({ "network": "http://127.0.0.1:9", "eth_rpc": "http://127.0.0.1:9" }), Some("abandon abandon zebra"));
        SKIP_CHECKS.store(true, Ordering::SeqCst);
        let e = open_sealed(&params).err().unwrap();
        SKIP_CHECKS.store(false, Ordering::SeqCst);
        assert!(e.contains("not a valid BIP-39") && !e.contains("zebra") && !e.contains("abandon"), "{e}");
    }

    #[test]
    fn addresses_and_eip55() {
        assert!(address("0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787", "a").is_ok());
        assert!(address("0x19499061cec0bac2a3e1869ba5ae6b403aa82787", "a").is_ok());
        assert!(address("0x19499061CEC0BaC2a3E1869Ba5AE6B403aA82787", "a").is_err());
        assert!(address("0x0000000000000000000000000000000000000000", "a").is_err());
        assert!(address("19499061cec0bac2a3e1869ba5ae6b403aa82787", "a").is_err());
        assert_eq!(eip55(&address("0x19499061cec0bac2a3e1869ba5ae6b403aa82787", "a").unwrap()), "0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787");
    }

    /// Review M3: the release's address is the person's, typed in its checksummed form; none is made up.
    #[test]
    fn m3_a_release_address_must_be_entered_checksummed() {
        let e = checksummed_address("", "recipient").unwrap_err();
        assert!(e.contains("there is no default"), "{e}");
        let e = checksummed_address("0x19499061cec0bac2a3e1869ba5ae6b403aa82787", "recipient").unwrap_err();
        assert!(e.contains("checksummed form") && e.contains("0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787"), "{e}");
        assert!(checksummed_address("0x19499061CEC0BaC2a3E1869Ba5AE6B403aA82787", "recipient").unwrap_err().contains("fails its EIP-55"));
        assert!(checksummed_address(" 0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787 ", "recipient").is_ok());
        assert!(checksummed_address("0x1111111111111111111111111111111111111111", "recipient").is_ok(), "no letter: nothing to check");
    }

    #[test]
    fn each_call_counter_is_accepted_once() {
        let mut s = Seen::default();
        assert!(!s.accept(0));
        assert!(s.accept(1) && s.accept(3) && s.accept(2));
        assert!(!s.accept(2) && !s.accept(3) && !s.accept(1));
        assert!(s.accept(100));
        assert!(!s.accept(36), "below the window");
        assert!(s.accept(37) && !s.accept(37));
    }

    /// Review M2: the bridge keys are overwritten when the session ends.
    #[test]
    fn m2_the_bridge_keys_are_wiped() {
        let mut k = WipedKeys::new(BridgeKeys::from_bridge_seed(&[0x5a; 32]));
        let p: *const u8 = (&*k as *const BridgeKeys).cast();
        let n = std::mem::size_of::<BridgeKeys>();
        // SAFETY: the box is alive until `k` is dropped below; these reads are of its own bytes.
        let before = unsafe { std::slice::from_raw_parts(p, n) }.iter().filter(|b| **b != 0).count();
        assert!(before >= 32, "the keys are there: {before} of {n} bytes non-zero");
        k.wipe();
        // SAFETY: as above; `wipe` zeroed them in place.
        assert!(unsafe { std::slice::from_raw_parts(p, n) }.iter().all(|b| *b == 0), "every byte of the keys is zero after wipe");
        drop(k);
    }

    /// Review L2: a slow or stalling host cannot hold a call (and the `close` queued behind it) past the call's limit.
    #[test]
    fn l2_a_slow_host_cannot_hold_a_call_past_its_limit() {
        let net = stand_in_lez([0u8; 32], 0, Duration::from_millis(900));
        let (methods, lez) = (net.methods.clone(), Lez { url: format!("{}/rpc", net.url) });
        let t0 = Instant::now();
        let r = within(Duration::from_secs(2), || -> Result<(), String> {
            for _ in 0..20 {
                lez.head()?;
            }
            Ok(())
        });
        let took = t0.elapsed();
        let e = r.unwrap_err();
        assert!(e.contains("did not answer in time") || e.contains("timed out") || e.contains("imeout"), "{e}");
        assert!(took < Duration::from_secs(4), "the call ended after {took:?}, not at its limit");
        assert!(methods.lock().unwrap().len() <= 3, "it stopped asking: {:?}", methods.lock().unwrap());
        // Outside a call's deadline (a job's thread) the same reads are not cut short.
        assert!(lez.head().is_ok());
    }

    /// A plaintext claim through the network session's approval for a deployment running `layout`'s program: built by
    /// the tool's claim builder in that program's layout, approved, signed once confirmed, and decoded by the stand-in
    /// in that layout (and only that one) before it exposes the claim's actor state. The other layout's bytes are refused
    /// at approval, unsigned and unsent.
    fn claim_is_approved_signed_and_decoded_in_the_programs_layout(layout: BridgeProgram) {
        use ferrata_bridge_core::{chain_id_u256, inbound, tree::Tree};

        let _s = crate::jobs::tests::serial();
        close();
        let dep = match layout {
            BridgeProgram::F13 => &F13_DEPLOYMENT,
            BridgeProgram::B1 => &KNOWN[0],
        };
        assert_eq!(dep.bridge_image_id, &hex(&layout.image_id())[2..]);
        let program = AccountId::new(lezkey::id_from_string(dep.bridge_program).unwrap());
        let cid: Hash = fixed(&json!(dep.config_id), "config id").unwrap();
        let vault: [u8; 20] = fixed(&json!(dep.vault), "vault").unwrap();
        let seed = lezkey::seed_of_phrase(PHRASE).unwrap();
        let dest = account0(&seed);
        let holder = *bw::holder_actor(program, &cid, AccountId::new(dest)).account_id.value();
        let net = stand_in_claims(holder, 0, layout);
        SKIP_CHECKS.store(true, Ordering::SeqCst);
        F13_STAND_IN_DEPLOYMENT.store(layout == BridgeProgram::F13, Ordering::SeqCst);
        let (params, _view) = sealed(json!({ "network": net.url, "eth_rpc": "http://127.0.0.1:9" }), Some(PHRASE));
        let opened = open_sealed(&params);
        F13_STAND_IN_DEPLOYMENT.store(false, Ordering::SeqCst);
        SKIP_CHECKS.store(false, Ordering::SeqCst);
        opened.expect("the stand-in opens");
        assert_eq!(bridge_program().unwrap(), layout);

        let depositor = [0x98u8; 20];
        let amount = 1_000u128;
        let mut amount_word = [0u8; 32];
        amount_word[16..].copy_from_slice(&amount.to_be_bytes());
        let secret = with(|n| {
            Ok(inbound::deposit_secret(&n.keys.auth, &chain_id_u256(dep.evm_chain_id), &vault, &depositor, 0))
        })
        .unwrap();
        let commitment = inbound::commitment(&secret, inbound::DestKind::Public, &dest);
        let leaf = inbound::deposit_leaf(0, &depositor, &[0u8; 20], &amount_word, &commitment);
        let deposit_root = Tree::from_leaves(vec![leaf]).unwrap().root();
        let root_state = borsh::to_vec(&BridgeState::Root(bw::RootState {
            config_id: cid,
            evm_chain_id: dep.evm_chain_id,
            vault,
            leaf_count: 1,
            root: deposit_root,
            record_slot: 1,
            block_number: 42,
        }))
        .unwrap();
        let token_state = token_state(dep, [0u8; 20], amount, 1);
        let req = json!({
            "chain_id": dep.evm_chain_id,
            "vault": hex(&vault),
            "config_id": hex(&cid),
            "program": hex(program.value()),
            "depositor": hex(&depositor),
            "j": 0,
            "leaf_index": 0,
            "token": hex(&[0u8; 20]),
            "amount": amount.to_string(),
            "kind": "public",
            "dest": hex(&dest),
            "private": false,
            "leaves": [hex(&leaf)],
            "imported": [1],
            "root_state": hex(&root_state),
            "token_state": hex(&token_state),
            "nullifier_state": "0x",
            "bridge_image_id": hex(&layout.image_id()),
        });
        let built = crate::with_session_keys(|| crate::wallet::claim_with_state(&req)).unwrap();
        assert_eq!(built["verdict"], "claimable", "{built}");
        assert_eq!(built["variant"], "Claim");
        assert_eq!(built["program"], layout.name());
        let message = unhex(built["message"].as_str().unwrap()).unwrap();
        let claim = deployed::decode_claim(&message).expect("a claim");
        assert!(!claim.private);
        match layout {
            BridgeProgram::F13 => {
                assert!(matches!(bw::BridgeMessage::try_from_slice(&message), Ok(bw::BridgeMessage::Claim { .. })));
                assert_eq!(claim.range, None);
                assert!(built["fee_schedule_range"].is_null() && built["mint_fee"].is_null());
            }
            BridgeProgram::B1 => {
                assert!(bw::BridgeMessage::try_from_slice(&message).is_err(), "B1's claim is not this tree's layout");
                assert_eq!(claim.range, Some(deployed::ScheduleRange { index: 0, from_leaf: 0, until_leaf: 1 }));
                assert_eq!(built["fee_schedule_range"], json!({ "index": 0, "from_leaf": 0, "until_leaf": 1 }));
                assert_eq!(built["mint_fee"], "5");
            }
        }
        // The other program's layout of the same claim is refused at approval: nothing signed, nothing sent.
        let other = match layout {
            BridgeProgram::F13 => deployed::encode_b1(
                &bw::BridgeMessage::try_from_slice(&message).unwrap(),
                &deployed::ScheduleRange { index: 0, from_leaf: 0, until_leaf: 1 },
            )
            .unwrap(),
            BridgeProgram::B1 => {
                let c = claim.clone();
                borsh::to_vec(&bw::BridgeMessage::Claim {
                    config_id: c.config_id,
                    leaf_count: c.leaf_count,
                    witness: c.witness,
                    relayer: c.relayer,
                })
                .unwrap()
            }
        };
        let e = prepare("claim", &other, &built["accounts"], 0, "the other layout", 0, None, CLAIM_GAS, json!({}), 0)
            .unwrap_err();
        assert!(e.contains("not a plaintext claim in the layout of the deployment's program") && e.contains(layout.name()), "{e}");
        assert!(net.sent.lock().unwrap().is_empty(), "the refused layout sent nothing");
        let nullifier: Hash = fixed(&built["nullifier"], "nullifier").unwrap();
        let expect = bw::nullifier_actor(program, &cid, dep.evm_chain_id, &vault, &nullifier);
        let approval = prepare(
            "claim",
            &message,
            &built["accounts"],
            built["root_index"].as_u64().unwrap() as usize,
            "stand-in claim",
            0,
            Some(expect),
            CLAIM_GAS,
            json!({ "variant": built["variant"] }),
            0,
        )
        .unwrap();
        assert_eq!(approval["signed"], false);
        assert!(net.sent.lock().unwrap().is_empty(), "approval itself sent nothing");
        let done = confirm(approval["pending_id"].as_str().unwrap()).unwrap();
        assert_eq!(done["settled"], true, "{done}");
        assert_eq!(done["approved"]["message_hash"], approval["message_hash"]);
        assert_eq!(net.sent.lock().unwrap().len(), 1);
        assert_eq!(net.decoded.lock().unwrap().as_slice(), &[claim.clone()]);
        assert_eq!(captured_bridge_data(&net.sent.lock().unwrap()[0]).unwrap(), message);
        close();
    }

    /// Review r1 M1: on an F13 stand-in, claim preparation and confirmation use this tree's actual claim builder, and
    /// the stand-in decodes the captured transaction with this tree's wire.
    #[test]
    fn m1_f13_claim_is_approved_signed_and_decoded_with_the_current_wire() {
        claim_is_approved_signed_and_decoded_in_the_programs_layout(BridgeProgram::F13);
    }

    /// The test network runs B1: its claim is built in B1's layout (the fee schedule range its token state gives),
    /// approved, signed once confirmed, and decoded in B1's layout by the stand-in; this tree's layout is refused.
    #[test]
    fn b1_claim_is_approved_signed_and_decoded_in_b1s_layout() {
        claim_is_approved_signed_and_decoded_in_the_programs_layout(BridgeProgram::B1);
    }

    /// A LEZ call is applied or reverted as its block says, not as the state after it looks: a `Tick` at a time already read
    /// changes nothing and is applied (run abc-5 of 23 December 2026 called one "not settled"), and a reverted call can stand
    /// beside another that changed the same account, or written the record it was to write.
    #[test]
    fn a_call_is_applied_or_reverted_as_its_block_says() {
        let _s = crate::jobs::tests::serial();
        close();
        SKIP_CHECKS.store(true, Ordering::SeqCst);
        let id0 = AccountId::new(account0(&lezkey::seed_of_phrase(PHRASE).unwrap()));
        let program = AccountId::new(lezkey::id_from_string(KNOWN[0].bridge_program).unwrap());
        let cid: Hash = fixed(&json!(KNOWN[0].config_id), "c").unwrap();
        // The stand-in gives this account the same state always, and every other one a state once something was sent.
        let unchanged = bw::holder_actor(program, &cid, id0);
        let net = stand_in_lez(*unchanged.account_id.value(), 1, Duration::ZERO);
        open_sealed(&sealed(json!({ "network": net.url, "eth_rpc": "http://127.0.0.1:9" }), Some(PHRASE)).0).unwrap();
        SKIP_CHECKS.store(false, Ordering::SeqCst);
        let me = bw::own_actor(program, id0);
        let accounts = json!([{ "account": hex(me.account_id.value()), "program": hex(me.program_account_id.value()), "kind": "signer" }]);
        let sent = |rec: Result<Value, String>| confirm(rec.unwrap()["pending_id"].as_str().unwrap()).unwrap();
        let admin = |what: &str, changed| prepare_changing("admin", b"an admin call", &accounts, 0, what, 0, changed, BURN_GAS, json!({}));
        let said = |done: &Value| (done["settled"].as_bool(), done["reverted"].as_bool(), done["applied_per"].as_str().unwrap().contains("its block says"));

        *net.receipt.lock().unwrap() = Some(false);
        let done = sent(admin("SetCap", bw::config_actor(program, &cid)));
        assert_eq!(said(&done), (Some(false), Some(true), true), "reverted, though the account's state is another than before: {done}");
        assert!(done["what"].as_str().unwrap().ends_with("reverted there, nothing changed but the fee"), "{done}");
        let burnt = bw::burn_actor(program, &cid, &[7; 32]);
        let done = sent(prepare("burn", b"a burn", &accounts, 0, "Burn", 0, Some(burnt), BURN_GAS, json!({}), 0));
        assert_eq!(said(&done), (Some(false), Some(true), true), "reverted, though the record it was to write is there: {done}");

        *net.receipt.lock().unwrap() = Some(true);
        let done = sent(admin("Tick", unchanged.clone()));
        assert_eq!(said(&done), (Some(true), Some(false), true), "applied, though it changed nothing: {done}");
        assert_eq!(done["block"], 8, "each in a block of its own, after the stand-in's five: {done}");

        // A network that does not give the block: the state decides, and the reply says so.
        *net.receipt.lock().unwrap() = None;
        let done = sent(admin("Freeze", unchanged));
        assert_eq!(said(&done), (Some(false), Some(true), false), "{done}");
        close();
    }

    /// The module's image ids are the wallet's (`ferrata_wallet::deployed`), which its own tests hold to the records.
    #[test]
    fn the_module_names_the_wallets_image_ids() {
        assert_eq!(B1_IMAGE_ID, &hex(&deployed::B1_IMAGE_ID)[2..]);
        assert_eq!(F13_IMAGE_ID, &hex(&deployed::F13_IMAGE_ID)[2..]);
        assert_eq!(KNOWN[0].bridge_image_id, B1_IMAGE_ID);
    }

    /// Review H1 and L3: a burn is built for the person's approval and signed only when confirmed, exactly as approved,
    /// once; a fee above the ceiling is refused. Also review M2: the session's record holds no bridge seed, and the
    /// process is not dumpable once keys are held.
    #[test]
    fn h1_a_lez_transaction_is_signed_only_when_confirmed_as_prepared() {
        let _s = crate::jobs::tests::serial();
        close();
        SKIP_CHECKS.store(true, Ordering::SeqCst);
        let seed = lezkey::seed_of_phrase(PHRASE).unwrap();
        let id0 = account0(&seed);
        let dep = &KNOWN[0];
        let program = AccountId::new(lezkey::id_from_string(dep.bridge_program).unwrap());
        let cid: Hash = fixed(&json!(dep.config_id), "c").unwrap();
        let holder = *bw::holder_actor(program, &cid, AccountId::new(id0)).account_id.value();
        let net = stand_in_lez(holder, 1_000_000_000_000_000, Duration::ZERO);
        let (methods, sent) = (net.methods.clone(), net.sent.clone());
        let (params, _view) = sealed(json!({ "network": net.url, "eth_rpc": "http://127.0.0.1:9" }), Some(PHRASE));
        let (s, summary) = open_sealed(&params).unwrap();
        SKIP_CHECKS.store(false, Ordering::SeqCst);
        assert!(s.get("bridge_seed").is_none() && !s.to_string().contains("43bff369"), "no bridge seed in the session's record: {s}");
        assert_eq!(summary["account0"], json!(lezkey::id_string(&id0)));
        #[cfg(target_os = "linux")]
        // SAFETY: reads this process's own attribute.
        assert_eq!(unsafe { libc::prctl(libc::PR_GET_DUMPABLE, 0, 0, 0, 0) }, 0, "not dumpable while keys are held");

        let me = bw::own_actor(program, AccountId::new(id0));
        let r = [7u8; 32];
        let accounts = json!([
            { "account": hex(me.account_id.value()), "program": hex(me.program_account_id.value()), "kind": "signer" },
            { "account": hex(bw::config_actor(program, &cid).account_id.value()), "program": hex(program.value()), "kind": "pda",
              "seed": hex(bw::config_seed(&cid).as_bytes()) },
        ]);
        let record = prepare("burn", b"a burn", &accounts, 0, "Burn (public) of /0", 0, Some(bw::burn_actor(program, &cid, &r)), BURN_GAS,
                             json!({ "i": 0 }), 0).unwrap();
        assert_eq!(record["signed"], false);
        assert!(sent.lock().unwrap().is_empty(), "nothing is sent before the approval");
        assert!(!methods.lock().unwrap().contains(&"sendTransaction".to_string()));
        let id = record["pending_id"].as_str().unwrap().to_string();
        assert_eq!(pending_kind(&id).unwrap(), "burn");
        assert!(confirm("not-the-id").unwrap_err().starts_with("refused: no transaction waits"));
        let done = confirm(&id).unwrap();
        assert_eq!(done["settled"], true, "{done}");
        assert_eq!(done["approved"]["message_hash"], record["message_hash"]);
        // The one transaction sent is the message approved, signed by /0 over that hash.
        let wires = sent.lock().unwrap().clone();
        assert_eq!(wires.len(), 1);
        use base64::Engine as _;
        let raw = base64::engine::general_purpose::STANDARD.decode(&wires[0]).unwrap();
        let tx = &raw[1..];
        #[cfg(not(feature = "lez-040"))]
        {
            let (message, rest) = tx.split_at(tx.len() - 4 - 96);
            assert_eq!(rest[..4], 1u32.to_le_bytes(), "one witness");
            let hash = lezkey::message_hash(message);
            assert_eq!(hex(&hash), record["message_hash"].as_str().unwrap());
            let sig = k256::schnorr::Signature::try_from(&rest[4..68]).unwrap();
            let vk = k256::schnorr::VerifyingKey::from_bytes(&rest[68..100]).unwrap();
            assert!(vk.verify_raw(&hash, &sig).is_ok(), "signed by the payer over the approved hash");
        }
        // LEZ v0.4.0: one witness entry (the stand-in's nonce is 0: the initial key state, the signature by the nonce-0
        // key, that key), the next key state; the approved hash is the keyed hash, and the entry's signature is over it.
        #[cfg(feature = "lez-040")]
        {
            let account = crate::lezkey040::PublicAccount040::at(&seed, 0).unwrap();
            let next = crate::lezkey040::next_key_state(&account, 0).unwrap();
            let tail = 4 + 4 + 129 + 33;
            let (message, rest) = tx.split_at(tx.len() - tail);
            assert_eq!((&rest[..4], &rest[4..8]), (&1u32.to_le_bytes()[..], &129u32.to_le_bytes()[..]), "one entry at nonce 0");
            assert_eq!(&rest[8..41], &account.initial[..], "the initial key state first");
            assert_eq!(&rest[137..], &next[..], "the next key state");
            #[cfg(feature = "lez-041")]
            let keyed = crate::lezkey040::message_with_keys(message, &STAND_IN_ZONE, &[next]);
            #[cfg(not(feature = "lez-041"))]
            let keyed = crate::lezkey040::message_with_keys(message, &[next]);
            assert_eq!(hex(&keyed), record["message_hash"].as_str().unwrap());
            let sig = k256::schnorr::Signature::try_from(&rest[41..105]).unwrap();
            let vk = k256::schnorr::VerifyingKey::from_bytes(&rest[105..137]).unwrap();
            assert!(vk.verify_raw(&keyed, &sig).is_ok(), "signed by the payer over the approved keyed hash");
            assert_eq!(crate::lezkey040::key_state_of(&rest[105..137].try_into().unwrap()), account.initial, "the nonce-0 key");
            // What the message declares (review round 3): the burn's own actor signs (Signer), the configuration's PDA
            // does not (None); the authorized accounts and the nonces are /0's alone, at the stand-in's nonce; /0 pays
            // the declared gas; the fee ceiling is priced at the size sent.
            let m = decode_message040(message);
            let mut actors = vec![
                (*me.account_id.value(), *me.program_account_id.value(), 1u8),
                (*bw::config_actor(program, &cid).account_id.value(), *program.value(), 0u8),
            ];
            actors.sort();
            assert_eq!(m.actors, actors, "the burn's own actor Signer, the configuration's PDA None");
            assert_eq!((m.authorized.clone(), m.nonces.clone()), (vec![id0], vec![(id0, 0u128)]), "/0 alone signs, at nonce 0");
            assert_eq!(m.to, (*me.account_id.value(), *me.program_account_id.value()));
            assert_eq!(m.evidence.len(), 1, "the configuration's PDA admitted by its seed");
            let (payer, gas, tip, max_fee) = m.fee.expect("a fee declaration");
            assert_eq!((payer, gas, tip), (id0, BURN_GAS, 0));
            assert_eq!(max_fee, lezkey::fee_for(BURN_GAS, raw.len(), 8, 8).1, "the ceiling priced at the size sent");
            assert_eq!(record["max_fee"], json!(max_fee.to_string()));
        }
        assert!(confirm(&id).unwrap_err().starts_with("refused: no transaction waits"), "used once");
        // LEZ v0.4.0 at a later nonce (3): the entry is the signature and the nonce-3 key (96 bytes, no initial key
        // state), the next state that of nonce 4, the ceiling priced at that smaller size (review round 3: the stand-ins
        // answered nonce 0 only, so this path had not run).
        #[cfg(feature = "lez-040")]
        {
            net.nonce.store(3, Ordering::SeqCst);
            let record = prepare("burn", b"a burn", &accounts, 0, "Burn (public) of /0", 0, Some(bw::burn_actor(program, &cid, &r)),
                                 BURN_GAS, json!({ "i": 1 }), 0).unwrap();
            let done = confirm(record["pending_id"].as_str().unwrap()).unwrap();
            assert_eq!(done["settled"], true, "{done}");
            net.nonce.store(0, Ordering::SeqCst);
            let wires = sent.lock().unwrap().clone();
            assert_eq!(wires.len(), 2);
            let raw = base64::engine::general_purpose::STANDARD.decode(&wires[1]).unwrap();
            let tx = &raw[1..];
            let account = crate::lezkey040::PublicAccount040::at(&seed, 0).unwrap();
            let next = crate::lezkey040::next_key_state(&account, 3).unwrap();
            let (message, rest) = tx.split_at(tx.len() - (4 + 4 + 96 + 33));
            assert_eq!((&rest[..4], &rest[4..8]), (&1u32.to_le_bytes()[..], &96u32.to_le_bytes()[..]), "one entry, 96 bytes");
            assert_eq!(&rest[104..], &next[..], "the next key state: nonce 4's");
            #[cfg(feature = "lez-041")]
            let keyed = crate::lezkey040::message_with_keys(message, &STAND_IN_ZONE, &[next]);
            #[cfg(not(feature = "lez-041"))]
            let keyed = crate::lezkey040::message_with_keys(message, &[next]);
            assert_eq!(hex(&keyed), record["message_hash"].as_str().unwrap());
            let sig = k256::schnorr::Signature::try_from(&rest[8..72]).unwrap();
            let vk = k256::schnorr::VerifyingKey::from_bytes(&rest[72..104]).unwrap();
            assert!(vk.verify_raw(&keyed, &sig).is_ok(), "signed over the approved keyed hash");
            assert_eq!(crate::lezkey040::key_state_of(&rest[72..104].try_into().unwrap()),
                       crate::lezkey040::next_key_state(&account, 2).unwrap(), "by the nonce-3 key");
            let m = decode_message040(message);
            assert_eq!(m.nonces, vec![(id0, 3u128)]);
            let (_, _, _, max_fee) = m.fee.unwrap();
            assert_eq!(max_fee, lezkey::fee_for(BURN_GAS, raw.len(), 8, 8).1, "the ceiling priced at the size sent");
        }
        // Fees above the ceiling (review L3: the host sets the base fee): refused, nothing waits for approval.
        net.base_fee.store(1_000, Ordering::SeqCst);
        let e = prepare("burn", b"a burn", &accounts, 0, "Burn (public) of /0", 0, None, BURN_GAS, json!({}), 0).unwrap_err();
        assert!(e.contains("above this module's ceiling") && e.contains("nothing was signed"), "{e}");
        assert!(with(|n| Ok(n.pending.is_none())).unwrap());
        // Nothing sent after the refusal (the v0.4.0 build sent its nonce-3 burn above).
        assert_eq!(sent.lock().unwrap().len(), if cfg!(feature = "lez-040") { 2 } else { 1 });
        close();
        assert!(!is_open());
    }

    // ---- the network session without a chain service (RFP-022 U.1, U.2): a bare LEZ RPC address, private calls
    // through LEZ's wallet in lez_core, the zone's burns read from its blocks, and the refusals before anything is signed.
    #[cfg(feature = "lez-041")]
    mod own {
        use super::*;
        use crate::lez::fake::{self, FakeLez};

        fn deployment_image(_elf: &[u8]) -> Result<[u8; 32], String> {
            fixed(&json!(KNOWN[0].bridge_image_id), "image")
        }

        fn another_image(_elf: &[u8]) -> Result<[u8; 32], String> {
            Ok([0xee; 32])
        }

        fn private0() -> String {
            let seed = lezkey::seed_of_phrase(PHRASE).unwrap();
            hex(&lezkey::private_account_ids(&seed, 1)[0])
        }

        fn program_and_cid() -> (AccountId, Hash) {
            (AccountId::new(lezkey::id_from_string(KNOWN[0].bridge_program).unwrap()), fixed(&json!(KNOWN[0].config_id), "c").unwrap())
        }

        /// A private call's accounts: the session's private /0, then config(cid).
        fn private_accounts(owner: &str) -> Value {
            let (program, cid) = program_and_cid();
            json!([
                { "account": owner, "program": hex(program.value()), "kind": "private_self" },
                { "account": hex(bw::config_actor(program, &cid).account_id.value()), "program": hex(program.value()), "kind": "pda",
                  "seed": hex(bw::config_seed(&cid).as_bytes()) },
            ])
        }

        /// lez_core holding this session's wallet at the stand-in `net`.
        fn held(net: &StandIn) -> FakeLez {
            FakeLez { sequencer: format!("{}/rpc", net.url), private: vec![private0()], reserve: 1_000, cycles: 10,
                      tx_hash: "ab".repeat(32), ..Default::default() }
        }

        /// A session at the stand-in LEZ `net` (the network's checks skipped), with a program binary this machine names
        /// (its image `image`), lez_core answering as `lez`; `pinned`: a deployment that pins the stand-in's zone.
        fn open_with(net: &StandIn, pinned: bool, image: fn(&[u8]) -> Result<[u8; 32], String>, lez: FakeLez, bin: bool) -> Value {
            close();
            fake::install(lez);
            *IMAGE_OF.lock().unwrap() = Some(image);
            let dir = std::env::temp_dir().join(format!("own-net-test-{}", std::process::id()));
            std::fs::create_dir_all(&dir).unwrap();
            let path = dir.join("bridge.bin");
            std::fs::write(&path, b"a guest").unwrap();
            SKIP_CHECKS.store(true, Ordering::SeqCst);
            ZONE_PINNED_STAND_IN.store(pinned, Ordering::SeqCst);
            let host = if bin { json!({ "program_bin": path }) } else { json!({}) };
            let (params, _) = sealed(json!({ "network": net.url, "eth_rpc": "http://127.0.0.1:9", "host": host }), Some(PHRASE));
            let opened = open_sealed(&params);
            SKIP_CHECKS.store(false, Ordering::SeqCst);
            ZONE_PINNED_STAND_IN.store(false, Ordering::SeqCst);
            opened.unwrap().1
        }

        fn done() {
            close();
            fake::remove();
            *IMAGE_OF.lock().unwrap() = None;
            *LOCAL_STAND_IN.lock().unwrap() = None;
        }

        fn prepare_claim() -> Result<Value, String> {
            let (program, cid) = program_and_cid();
            prepare_private("claim", b"a private claim", &private_accounts(&private0()), 0, "ClaimPrivately of leaf 0",
                            bw::config_actor(program, &cid), json!({ "leaf_index": 0 }), json!(["the destination"]), json!(["N"]))
        }

        fn sends() -> Vec<Value> {
            fake::calls("send_generic_private_transaction_with_accounts")
        }

        /// lez_core's transaction too is applied or reverted as its block says: what the call writes is there both times.
        #[test]
        fn a_private_call_is_applied_or_reverted_as_its_block_says() {
            use base64::Engine as _;
            let _s = crate::jobs::tests::serial();
            for applied in [false, true] {
                let net = stand_in_lez([0; 32], 0, Duration::ZERO);
                let sent = zone::tests::encode_tx(&zone::tests::tx(zone::tests::By::Private, zone::tests::burn(zone::tests::CID, &zone::tests::note(1))));
                let name = hex(&lezkey::sha256(&[&sent[1..]]));
                open_with(&net, false, deployment_image, FakeLez { tx_hash: name.clone(), ..held(&net) }, true);
                *net.receipt.lock().unwrap() = Some(applied);
                seal_block(&mut net.blocks.lock().unwrap(), &base64::engine::general_purpose::STANDARD.encode(&sent), applied);
                let out = confirm(prepare_claim().unwrap()["pending_id"].as_str().unwrap()).unwrap();
                assert_eq!((&out["tx_hash"], &out["block"]), (&json!(name.trim_start_matches("0x")), &json!(6)), "{out}");
                assert_eq!((&out["settled"], &out["reverted"]), (&json!(applied), &json!(!applied)), "{out}");
                assert_eq!(out["what"].as_str().unwrap().contains("reverted there"), !applied, "{out}");
                assert!(out["lez"]["applied_per"].as_str().unwrap().contains("its block says"), "{out}");
            }
            done();
        }

        #[test]
        fn a_private_call_is_approved_then_proven_and_sent_by_lez_core() {
            let _s = crate::jobs::tests::serial();
            crate::outcalls::reset();
            let net = stand_in_lez([0; 32], 0, Duration::ZERO);
            let summary = open_with(&net, false, deployment_image, held(&net), true);
            assert!(summary["checks"].to_string().contains("runs the deployment's image"), "{summary}");
            let rec = prepare_claim().unwrap();
            assert_eq!(rec["private"], true, "{rec}");
            assert!(rec["payer"].as_str().unwrap().contains("your private account /0, inside the call's proof"), "{rec}");
            assert_eq!(rec["hidden"], json!(["the destination"]));
            assert_eq!(rec["public_on_lez"], json!(["N"]));
            assert_eq!(rec["message_hash"], json!(hex(&ferrata_bridge_core::sha256(b"a private claim"))));
            assert_eq!(rec["signed"], false);
            assert!(rec["max_fee"].as_str().unwrap().parse::<u128>().unwrap() <= MAX_FEE);
            // Prepared: lez_core was asked nothing that proves or sends.
            assert!(sends().is_empty(), "nothing goes to lez_core's send before the approval");
            net.sent.lock().unwrap().push("applied".into());
            let id = rec["pending_id"].as_str().unwrap().to_string();
            let out = confirm(&id).unwrap();
            assert_eq!(out["settled"], true, "{out}");
            assert_eq!(out["block"], 6);
            assert_eq!(out["tx_hash"], json!("ab".repeat(32)));
            assert_eq!(out["leaf_index"], 0, "the step's reply is completed");
            let s = sends();
            assert_eq!(s.len(), 2, "a dry run, then the send");
            assert_eq!((s[0][9].clone(), s[1][9].clone()), (json!(true), json!(false)));
            assert_eq!(s[1][2], crate::lez::bytes_arg(b"a private claim"), "the message approved is the one sent");
            let r = crate::outcalls::report();
            assert_eq!(r["targets"]["lez_core"]["methods"]["send_generic_private_transaction_with_accounts"], 2, "{r}");
            assert!(r["targets"]["LEZ JSON-RPC"]["methods"]["getTransaction"].as_u64() >= Some(1), "{r}");
            assert!(r["targets"].get(crate::outcalls::CHAIN_SERVICE).is_none(), "{r}");
            assert!(confirm(&id).unwrap_err().contains("no transaction waits"), "approved once, sent once");
            done();
        }

        #[test]
        fn refuses_a_lez_core_wallet_of_another_sequencer() {
            let _s = crate::jobs::tests::serial();
            let net = stand_in_lez([0; 32], 0, Duration::ZERO);
            open_with(&net, false, deployment_image, FakeLez { sequencer: "http://127.0.0.1:9/rpc".into(), ..held(&net) }, true);
            let e = prepare_claim().unwrap_err();
            assert!(e.starts_with("refused before anything was signed or sent") && e.contains("is a client of http://127.0.0.1:9/rpc"), "{e}");
            assert!(sends().is_empty() && with(|n| Ok(n.pending.is_none())).unwrap());
            done();
        }

        #[test]
        fn refuses_a_lez_core_wallet_without_the_sessions_private_account() {
            let _s = crate::jobs::tests::serial();
            let net = stand_in_lez([0; 32], 0, Duration::ZERO);
            open_with(&net, false, deployment_image, FakeLez { private: vec![hex(&[0x5au8; 32])], ..held(&net) }, true);
            let e = prepare_claim().unwrap_err();
            assert!(e.starts_with("refused before anything was signed or sent") && e.contains("does not hold this session's private account /0"), "{e}");
            open_with(&net, false, deployment_image, FakeLez { sequencer: String::new(), ..held(&net) }, true);
            let e = prepare_claim().unwrap_err();
            assert!(e.contains("lez_core holds no LEZ wallet"), "{e}");
            assert!(sends().is_empty());
            done();
        }

        #[test]
        fn refuses_a_private_call_when_the_zone_moved_after_open() {
            let _s = crate::jobs::tests::serial();
            let net = stand_in_lez([0; 32], 0, Duration::ZERO);
            open_with(&net, true, deployment_image, held(&net), true);
            // The pinned zone: prepared.
            let rec = prepare_claim().unwrap();
            // The sequencer lez_core's wallet is a client of now runs another zone (a re-genesis behind the same address):
            // the approved call is refused before lez_core proves or sends anything, and so is a new one.
            *net.zone.lock().unwrap() = [0x27; 32];
            let e = confirm(rec["pending_id"].as_str().unwrap()).unwrap_err();
            assert!(e.starts_with("refused before anything was signed or sent") && e.contains("another chain")
                    && e.contains(&format!("answers zone 0x{}", "27".repeat(32))), "{e}");
            assert!(prepare_claim().unwrap_err().contains("another chain"));
            assert!(sends().is_empty(), "nothing went to lez_core's send, not even a dry run");
            done();
        }

        #[test]
        fn refuses_a_program_binary_that_is_not_the_deployments_image() {
            let _s = crate::jobs::tests::serial();
            let net = stand_in_lez([0; 32], 0, Duration::ZERO);
            let summary = open_with(&net, false, another_image, held(&net), true);
            assert!(summary["checks"].to_string().contains("every private call is refused"), "{summary}");
            let e = prepare_claim().unwrap_err();
            assert!(e.starts_with("refused before anything was signed or sent") && e.contains(&format!("runs image 0x{}", "ee".repeat(32)))
                    && e.contains(&format!("not the deployment's 0x{}", KNOWN[0].bridge_image_id)), "{e}");
            // No binary named at all: refused too.
            open_with(&net, false, deployment_image, held(&net), false);
            assert!(prepare_claim().unwrap_err().contains("names no bridge program binary"));
            assert!(sends().is_empty() && fake::calls("get_sequencer_addr").is_empty(), "refused before lez_core is asked");
            done();
        }

        #[test]
        fn refuses_gas_or_a_fee_above_the_ceiling() {
            let _s = crate::jobs::tests::serial();
            let net = stand_in_lez([0; 32], 0, Duration::ZERO);
            open_with(&net, false, deployment_image, held(&net), true);
            // The network's base fee climbed: the call's ceiling is above the module's.
            net.base_fee.store(1_000, Ordering::SeqCst);
            let e = prepare_claim().unwrap_err();
            assert!(e.starts_with("refused") && e.contains(&format!("above this module's ceiling of {MAX_FEE}")) && e.contains("nothing was signed or sent"), "{e}");
            net.base_fee.store(8, Ordering::SeqCst);
            // lez_core would reserve more than was approved: refused after its dry run, nothing proven or sent.
            open_with(&net, false, deployment_image, FakeLez { reserve: 2_000_000_000, ..held(&net) }, true);
            let rec = prepare_claim().unwrap();
            let e = confirm(rec["pending_id"].as_str().unwrap()).unwrap_err();
            assert!(e.starts_with("refused before anything was signed or sent") && e.contains("would reserve 2000000000"), "{e}");
            assert_eq!(sends().len(), 1, "the dry run only");
            // Its public part takes more gas than approved.
            open_with(&net, false, deployment_image, FakeLez { cycles: MAX_GAS + 1, ..held(&net) }, true);
            let rec = prepare_claim().unwrap();
            let e = confirm(rec["pending_id"].as_str().unwrap()).unwrap_err();
            assert!(e.starts_with("refused before anything was signed or sent") && e.contains("above the gas ceiling"), "{e}");
            assert_eq!(sends().len(), 1, "the dry run only");
            // The program refuses it in the dry run: said, nothing sent.
            open_with(&net, false, deployment_image, FakeLez { revert: Some("exit code 7 NULLIFIER_SPENT".into()), ..held(&net) }, true);
            let rec = prepare_claim().unwrap();
            let e = confirm(rec["pending_id"].as_str().unwrap()).unwrap_err();
            assert!(e.contains("refuses this call in lez_core's dry run: exit code 7 NULLIFIER_SPENT"), "{e}");
            // A public call asking for more gas than the module's ceiling.
            let seed = lezkey::seed_of_phrase(PHRASE).unwrap();
            let (program, cid) = program_and_cid();
            let me = bw::own_actor(program, AccountId::new(account0(&seed)));
            let accounts = json!([{ "account": hex(me.account_id.value()), "program": hex(program.value()), "kind": "signer" }]);
            let e = prepare_changing("admin", b"an admin call", &accounts, 0, "SetCap", 0, bw::config_actor(program, &cid), MAX_GAS + 1, json!({})).unwrap_err();
            assert!(e.contains(&format!("gas limit of {}, above this module's ceiling of {MAX_GAS}", MAX_GAS + 1)), "{e}");
            assert!(net.sent.lock().unwrap().is_empty(), "nothing was sent to the network");
            done();
        }

        #[test]
        fn a_bare_lez_rpc_finds_the_deployment_by_its_zone() {
            let _s = crate::jobs::tests::serial();
            done();
            // The public testnet's zone: its deployment, compiled in.
            let public: [u8; 32] = fixed(&json!(PUBLIC_TESTNET_041.zone_id.unwrap()), "z").unwrap();
            let (d, source) = deployment_by_zone(&public).unwrap();
            assert_eq!((d.bridge_program, source), (PUBLIC_TESTNET_041.bridge_program, COMPILED_IN));
            // A zone nobody named: refused, the zone said.
            let e = deployment_by_zone(&[0x41; 32]).unwrap_err();
            assert!(e.starts_with("refused before anything was signed or sent") && e.contains(&"41".repeat(32)), "{e}");
            // This machine's settings name it: taken, and said so.
            *LOCAL_STAND_IN.lock().unwrap() = Some(&ZONE_PINNED_DEPLOYMENT);
            let (d, source) = deployment_by_zone(&[0x41; 32]).unwrap();
            assert_eq!((d.name, source), (ZONE_PINNED_DEPLOYMENT.name, FROM_THIS_MACHINE));
            // Its settings are read field by field: a zone is required, the program is a LEZ account id.
            let text = json!({ "name": "run", "bridge_program": KNOWN[0].bridge_program, "bridge_image_id": KNOWN[0].bridge_image_id,
                               "config_id": KNOWN[0].config_id, "evm_chain_id": 31337, "vault": "0x".to_string() + KNOWN[0].vault,
                               "from_block": 1, "zone_id": "41".repeat(32) });
            assert_eq!(deployment_of(&text.to_string()).unwrap().zone_id, Some("41".repeat(32).as_str()));
            let mut no_zone = text.clone();
            no_zone.as_object_mut().unwrap().remove("zone_id");
            assert!(deployment_of(&no_zone.to_string()).unwrap_err().contains("zone_id"));
            let mut bad = text.clone();
            bad["bridge_program"] = json!("not base58 0OIl");
            assert!(deployment_of(&bad.to_string()).is_err());
            // Open at a bare LEZ RPC address, the network's own checks run: the zone found the deployment this machine
            // names, then its Ethereum side is checked (here: another chain), before any phrase is opened.
            let base = stand_in_network(json!({}), "0x1", "0x".into(), 200, own_lez_status(), own_lez_zone());
            let (params, _) = sealed(json!({ "lez_rpc": base, "eth_rpc": format!("{base}/eth") }), Some(PHRASE));
            let e = open_sealed(&params).unwrap_err();
            assert!(e.contains("wrong chain id") && e.contains("answers chain 1"), "{e}");
            *LOCAL_STAND_IN.lock().unwrap() = None;
            let e = open_sealed(&sealed(json!({ "lez_rpc": base, "eth_rpc": format!("{base}/eth") }), Some(PHRASE)).0).unwrap_err();
            assert!(e.contains("no deployment this module knows runs in zone") && e.contains(&"41".repeat(32)), "{e}");
            assert!(!is_open());
            // Checks skipped (a test): the session opened at the bare address says where its deployment came from, has
            // no faucet, and takes `network` or `lez_rpc`, not both.
            *LOCAL_STAND_IN.lock().unwrap() = Some(&ZONE_PINNED_DEPLOYMENT);
            SKIP_CHECKS.store(true, Ordering::SeqCst);
            let both = sealed(json!({ "lez_rpc": base, "network": base }), Some(PHRASE)).0;
            assert!(open_sealed(&both).unwrap_err().contains("not both"));
            let (s, summary) = open_sealed(&sealed(json!({ "lez_rpc": base, "eth_rpc": format!("{base}/eth") }), Some(PHRASE)).0).unwrap();
            SKIP_CHECKS.store(false, Ordering::SeqCst);
            assert_eq!((s["network_kind"].as_str(), s["deployment_source"].as_str()), (Some("lez_rpc"), Some(FROM_THIS_MACHINE)), "{s}");
            assert_eq!(summary["faucet"], false);
            assert!(faucet(0).unwrap_err().contains("no faucet"));
            done();
        }

        /// A LEZ JSON-RPC stand-in answering with `f(method, params)` (a `result`, or `{"error": …}`).
        fn rpc_stand_in(f: impl Fn(&str, &Value) -> Value + Send + Sync + 'static) -> String {
            http_stand_in(move |req| (200, rpc_answer(req, &f)))
        }

        /// A session on a stand-in RPC that serves `blocks` (block 1 the first), at most `most` a request (LEZ refuses an
        /// answer above its size), each request after `delay`; and what it was asked.
        fn zone_session(blocks: &Arc<Mutex<Vec<Vec<u8>>>>, most: u64, delay: Duration) -> Arc<Mutex<Vec<(String, Value)>>> {
            done();
            let asked = Arc::new(Mutex::new(Vec::new()));
            let (log, blocks) = (asked.clone(), blocks.clone());
            let base = rpc_stand_in(move |method, params| {
                log.lock().unwrap().push((method.to_string(), params.clone()));
                match method {
                    "getLastBlockId" => json!(blocks.lock().unwrap().len()),
                    "getBlockRange" => {
                        if params[1].as_u64().unwrap() - params[0].as_u64().unwrap() >= most {
                            return json!({ "error": { "code": -32008, "message": "Response is too big" } });
                        }
                        std::thread::sleep(delay);
                        block_range(&blocks.lock().unwrap(), params)
                    }
                    _ => Value::Null,
                }
            });
            SKIP_CHECKS.store(true, Ordering::SeqCst);
            let opened = open_sealed(&sealed(json!({ "network": base, "eth_rpc": "http://127.0.0.1:9" }), Some(PHRASE)).0);
            SKIP_CHECKS.store(false, Ordering::SeqCst);
            opened.unwrap();
            asked
        }

        /// The ranges of blocks asked for and answered, in order.
        fn ranges(asked: &Mutex<Vec<(String, Value)>>, most: u64) -> Vec<(u64, u64)> {
            asked
                .lock()
                .unwrap()
                .iter()
                .filter(|(m, _)| m == "getBlockRange")
                .map(|(_, p)| (p[0].as_u64().unwrap(), p[1].as_u64().unwrap()))
                .filter(|(a, b)| b - a < most)
                .collect()
        }

        /// A burn of the stand-in's deployment, run `by` a public call or a private transaction.
        fn burn_tx(by: zone::tests::By, b: u8) -> zone::tests::Tx {
            let (program, cid) = program_and_cid();
            zone::tests::Tx { program: *program.value(), ..zone::tests::tx(by, zone::tests::burn(cid, &zone::tests::note(b))) }
        }

        #[test]
        fn the_zones_burns_are_read_from_its_blocks_in_the_order_the_checkpoint_counts_them() {
            use zone::tests::{chain, note, refused, By};
            let _s = crate::jobs::tests::serial();
            // A public burn before a private one in one block, and a burn refused in one block that a later one applies, with
            // another burn between: in both cases the bytes appear in another order than the burn tree has.
            let blocks = || {
                vec![
                    vec![burn_tx(By::Public, 1), burn_tx(By::Private, 2)],
                    vec![refused(burn_tx(By::Public, 3))],
                    vec![],
                    vec![burn_tx(By::Private, 4)],
                    vec![burn_tx(By::Public, 3)],
                ]
            };
            let served = Arc::new(Mutex::new(chain(1, &blocks())));
            let asked = zone_session(&served, 2, Duration::ZERO);
            let z = read_zone(Reach::Head).unwrap();
            assert_eq!(z.scan.applied, vec![note(1), note(2), note(4), note(3)]);
            assert_eq!(z.scan.refused, vec![note(3)]);
            assert!(z.whole());
            assert_eq!(ranges(&asked, 2), [(1, 2), (3, 4), (5, 5)], "asked in halves until the RPC answers, then on from there");
            assert!(asked.lock().unwrap().iter().all(|(m, _)| m == "getLastBlockId" || m == "getBlockRange"), "no query about any one burn");

            // Two blocks more: only they are read.
            let mut more = blocks();
            more.extend([vec![burn_tx(By::Private, 5)], vec![]]);
            *served.lock().unwrap() = chain(1, &more);
            let z = read_zone(Reach::Head).unwrap();
            assert_eq!(z.scan.applied, vec![note(1), note(2), note(4), note(3), note(5)]);
            assert_eq!(ranges(&asked, 2)[3..], [(6, 7)]);
            let progress = z.progress();
            assert_eq!((&progress["read_to"], &progress["head"], &progress["whole"]), (&json!(7), &json!(7), &json!(true)));
            assert_eq!((&progress["burns"], &progress["refused_burns"]), (&json!(5), &json!(1)));

            // What the session has read is there without a request: whole, up to the head it last looked at.
            let calls = asked.lock().unwrap().len();
            let z = read_zone(Reach::AsRead).unwrap();
            assert_eq!((z.scan.applied.len(), z.head, z.whole(), asked.lock().unwrap().len()), (5, 7, true, calls));
            done();
        }

        #[test]
        fn another_chain_behind_the_rpc_is_read_from_its_start_and_never_mixed_in() {
            use zone::tests::{chain, note, By};
            let _s = crate::jobs::tests::serial();
            let one = |b: u8, more: usize| {
                let mut blocks = vec![vec![burn_tx(By::Public, b)]];
                blocks.extend((0..more).map(|_| Vec::new()));
                chain(1, &blocks)
            };
            let served = Arc::new(Mutex::new(one(1, 1)));
            let _asked = zone_session(&served, 1024, Duration::ZERO);
            assert_eq!(read_zone(Reach::Head).unwrap().scan.applied, vec![note(1)]);
            for (b, more) in [(2, 2), (3, 3), (4, 4)] {
                *served.lock().unwrap() = one(b, more);
                assert_eq!(read_zone(Reach::Head).unwrap().scan.applied, vec![note(b)], "the other chain's burns alone");
            }
            *served.lock().unwrap() = one(5, 5);
            let e = read_zone(Reach::Head).err().unwrap();
            assert!(e.contains("not all read yet (5 of 6)") && e.contains("answers from more than one chain"), "{e}");
            done();
        }

        #[test]
        fn a_call_does_not_wait_for_a_long_history_and_a_burn_does_not_go_on_without_it() {
            use zone::tests::empty_chain;
            let _s = crate::jobs::tests::serial();
            // Forty blocks, one a request, a fifth of a second each: eight seconds.
            let served = Arc::new(Mutex::new(empty_chain(40)));
            let asked = zone_session(&served, 1, Duration::from_millis(200));
            let t0 = Instant::now();
            let z = read_zone(Reach::Soon).unwrap();
            assert!(!z.whole() && z.trouble.is_none() && z.scan.next > 1, "{:?}", (z.scan.next, z.trouble));
            assert!(t0.elapsed() < Duration::from_secs(6), "{:?}", t0.elapsed());
            // What signs waits for all of it, for as long as its call has time.
            let e = within(Duration::from_millis(600), || read_zone(Reach::Head)).err().unwrap();
            assert!(e.contains("not all read yet") && e.contains("of 40") && e.contains("try again in a moment"), "{e}");
            assert!(read_zone(Reach::Head).unwrap().whole());
            let read = ranges(&asked, 1);
            assert_eq!(read, (1..=40).map(|b| (b, b)).collect::<Vec<_>>(), "one thread reads, each block once");
            done();
        }

        #[test]
        fn a_reading_that_fails_says_why_and_the_next_call_goes_on() {
            use zone::tests::{chain, note, By};
            let _s = crate::jobs::tests::serial();
            let good = chain(1, &[vec![burn_tx(By::Public, 1)], vec![], vec![burn_tx(By::Public, 2)]]);
            let mut bad = good.clone();
            bad[2][72] ^= 1; // block 3's time, under its old hash
            let served = Arc::new(Mutex::new(bad));
            let _asked = zone_session(&served, 1, Duration::ZERO);
            let z = read_zone(Reach::Soon).unwrap();
            assert_eq!((z.scan.next, z.whole()), (3, false));
            assert!(z.trouble.as_ref().unwrap().contains("block 3's hash is not the hash of its contents"), "{:?}", z.trouble);
            let kept = read_zone(Reach::AsRead).unwrap();
            assert_eq!((kept.whole(), kept.trouble), (false, z.trouble), "said again without another try");
            let e = read_zone(Reach::Head).err().unwrap();
            assert!(e.contains("not all read yet (2 of 3)") && e.contains("block 3's hash"), "{e}");
            *served.lock().unwrap() = good;
            assert_eq!(read_zone(Reach::Head).unwrap().scan.applied, vec![note(1), note(2)]);
            done();
        }

        #[test]
        fn a_closed_sessions_reading_never_lands_in_the_next_session() {
            use zone::tests::{chain, note, By};
            let _s = crate::jobs::tests::serial();
            let first = Arc::new(Mutex::new(chain(1, &[vec![burn_tx(By::Public, 1)], vec![burn_tx(By::Public, 2)]])));
            let _a = zone_session(&first, 1, Duration::from_millis(300));
            read_ahead(); // the first block is asked for now, and answered when the next session is open
            std::thread::sleep(Duration::from_millis(100));
            let second = Arc::new(Mutex::new(chain(1, &[vec![burn_tx(By::Public, 9)]])));
            let _b = zone_session(&second, 1024, Duration::ZERO);
            std::thread::sleep(Duration::from_millis(600));
            assert!(read_zone(Reach::AsRead).unwrap().scan.applied.is_empty());
            assert_eq!(read_zone(Reach::Head).unwrap().scan.applied, vec![note(9)]);
            done();
        }

        /// An Ethereum chain: its newest block, what makes its block hashes, and the blocks of the vault's deposits;
        /// `down`: its RPC gives no logs.
        struct Eth {
            newest: u64,
            salt: u8,
            deposits: Vec<u64>,
            down: bool,
        }

        impl Eth {
            /// What the chain answers; every block of it is named by its number and the salt.
            fn answer(&self, method: &str, p: &Value) -> Value {
                use crate::evm::{keccak, selector, EV_DEPOSIT};
                let number = |v: &Value| u64::from_str_radix(v.as_str().unwrap().trim_start_matches("0x"), 16).unwrap();
                let word = |n: u64| [[0u8; 24].as_slice(), &n.to_be_bytes()].concat();
                let made = |k: usize| [word(k as u64), word(k as u64), word(1000), vec![k as u8 + 1; 32]].concat();
                match method {
                    "eth_getLogs" if self.down => json!({ "error": { "code": -32000, "message": "no logs today" } }),
                    "eth_blockNumber" => json!(format!("0x{:x}", self.newest)),
                    "eth_getBlockByNumber" => json!({ "number": p[0], "hash": hex(&[word(number(&p[0])), vec![self.salt]].concat()) }),
                    "eth_getLogs" => {
                        let (from, to) = (number(&p[0]["fromBlock"]), number(&p[0]["toBlock"]));
                        assert!(to - from < 10_000, "a range a public RPC refuses: {from} to {to}");
                        let of = |k: usize, b: u64| json!({ "topics": [hex(&keccak(EV_DEPOSIT.as_bytes())), hex(&[0; 32]), hex(&[0; 32])], "data": hex(&made(k)),
                                                            "blockNumber": format!("0x{b:x}"), "address": KNOWN[0].vault });
                        self.deposits.iter().enumerate().filter(|(_, b)| (from..=to).contains(*b)).map(|(k, b)| of(k, *b)).collect()
                    }
                    "eth_call" if p[0]["data"] == json!(hex(&selector("nextLeafIndex()"))) => json!(hex(&word(self.deposits.len() as u64))),
                    "eth_call" if p[0]["data"] == json!(hex(&selector("depositRoot()"))) => {
                        let mut tree = ferrata_bridge_core::tree::IncrementalTree::new();
                        for k in 0..self.deposits.len() {
                            let amount: [u8; 32] = word(1000).try_into().unwrap();
                            tree.append(ferrata_bridge_core::inbound::deposit_leaf(k as u64, &[0; 20], &[0; 20], &amount, &[k as u8 + 1; 32])).unwrap();
                        }
                        json!(hex(&tree.root()))
                    }
                    _ => Value::Null,
                }
            }
        }

        /// A session whose vault began at block `from` of `chain` (one RPC serves both sides), each request for logs
        /// answered after `delay`; and what it was asked.
        fn vault_session(chain: &Arc<Mutex<Eth>>, from: u64, delay: Duration) -> Arc<Mutex<Vec<(String, Value)>>> {
            done();
            let asked = Arc::new(Mutex::new(Vec::new()));
            let (log, eth) = (asked.clone(), chain.clone());
            let base = rpc_stand_in(move |method, params| {
                log.lock().unwrap().push((method.to_string(), params.clone()));
                if method == "eth_getLogs" {
                    std::thread::sleep(delay);
                }
                eth.lock().unwrap().answer(method, params)
            });
            SKIP_CHECKS.store(true, Ordering::SeqCst);
            let opened = open_sealed(&sealed(json!({ "network": base, "eth_rpc": base }), Some(PHRASE)).0);
            SKIP_CHECKS.store(false, Ordering::SeqCst);
            opened.unwrap();
            let newest = chain.lock().unwrap().newest;
            ethereum_at(&base, from, newest);
            asked
        }

        /// The blocks whose logs were asked for, by range, in order.
        fn log_ranges(asked: &Mutex<Vec<(String, Value)>>) -> Vec<(u64, u64)> {
            let number = |v: &Value| u64::from_str_radix(v.as_str().unwrap().trim_start_matches("0x"), 16).unwrap();
            let asked = asked.lock().unwrap();
            asked.iter().filter(|(m, _)| m == "eth_getLogs").map(|(_, p)| (number(&p[0]["fromBlock"]), number(&p[0]["toBlock"]))).collect()
        }

        /// The blocks of the vault's deposits, as a call lists them now.
        fn deposits_listed() -> Result<Vec<u64>, String> {
            let mut v = vault_with_logs()?;
            let (_, deposits, _) = v.deposit_list()?;
            assert!(v.released_nullifiers()?.is_empty() && v.refunded_leaves()?.is_empty() && v.accepted_roots()?.is_empty());
            Ok(deposits.iter().map(|d| d.block).collect())
        }

        #[test]
        fn the_vaults_events_are_read_once_and_a_call_reads_only_the_newest_blocks() {
            let _s = crate::jobs::tests::serial();
            let chain = Arc::new(Mutex::new(Eth { newest: 35_000, salt: 1, deposits: vec![1_500, 12_000, 34_990], down: false }));
            let asked = vault_session(&chain, 1_000, Duration::ZERO);
            read_ahead();
            assert_eq!(deposits_listed().unwrap(), [1_500, 12_000, 34_990]);
            let reader = |to: u64| -> Vec<(u64, u64)> { log_ranges(&asked).into_iter().filter(|(_, b)| *b <= to).collect() };
            assert_eq!(reader(30_999), [(1_000, 10_999), (11_000, 20_999), (21_000, 30_999)], "the settled blocks, each once");
            // The last range too is the reader's in the end.
            let t0 = Instant::now();
            while reading().unwrap()["vault"]["whole"] != true {
                assert!(t0.elapsed() < Duration::from_secs(10), "{}", reading().unwrap());
                std::thread::sleep(Duration::from_millis(10));
            }
            assert_eq!(reading().unwrap()["vault"], json!({ "from": 1_000, "read_to": 34_936, "head": 34_936, "whole": true, "trouble": null }));

            // Later: a call asks for the blocks since, once for all its lists, and nothing older.
            {
                let mut c = chain.lock().unwrap();
                c.newest = 35_010;
                c.deposits.push(35_005);
            }
            asked.lock().unwrap().clear();
            assert_eq!(deposits_listed().unwrap(), [1_500, 12_000, 34_990, 35_005]);
            assert_eq!(log_ranges(&asked), [(34_937, 35_010)]);
            assert_eq!(asked.lock().unwrap().len(), 5, "the newest block, the last one kept, its logs, the vault's count and root: {:?}", asked.lock().unwrap());

            // Much later, the reader takes the older of them in, and the next call begins after them.
            chain.lock().unwrap().newest = 40_000;
            assert_eq!(deposits_listed().unwrap().len(), 4);
            while reading().unwrap()["vault"]["read_to"] != 39_936 {
                assert!(t0.elapsed() < Duration::from_secs(20), "{}", reading().unwrap());
                std::thread::sleep(Duration::from_millis(10));
            }
            asked.lock().unwrap().clear();
            assert_eq!(deposits_listed().unwrap().len(), 4);
            assert_eq!(log_ranges(&asked), [(39_937, 40_000)]);
            done();
        }

        #[test]
        fn another_ethereum_chain_behind_the_rpc_is_read_from_the_vaults_first_block() {
            let _s = crate::jobs::tests::serial();
            let chain = Arc::new(Mutex::new(Eth { newest: 25_000, salt: 1, deposits: vec![1_500, 12_000], down: false }));
            let _asked = vault_session(&chain, 1_000, Duration::ZERO);
            assert_eq!(deposits_listed().unwrap(), [1_500, 12_000]);
            for salt in 2..=4 {
                // As many deposits, in other blocks: only the hash of the last block kept tells the two apart.
                *chain.lock().unwrap() = Eth { newest: 25_000 - u64::from(salt), salt, deposits: vec![2_000 + u64::from(salt), 13_000], down: false };
                assert_eq!(deposits_listed().unwrap(), [2_000 + u64::from(salt), 13_000]);
            }
            chain.lock().unwrap().salt = 5;
            assert!(deposits_listed().unwrap_err().contains("answers from more than one chain"));
            done();
        }

        #[test]
        fn a_call_says_how_far_the_vaults_events_are_read_and_goes_on_later() {
            let _s = crate::jobs::tests::serial();
            // Forty ranges, a tenth of a second each: four seconds.
            let chain = Arc::new(Mutex::new(Eth { newest: 400_000, salt: 1, deposits: vec![5, 399_990], down: false }));
            let asked = vault_session(&chain, 1, Duration::from_millis(100));
            let e = within(Duration::from_millis(700), deposits_listed).unwrap_err();
            assert!(e.contains("not all read yet (Ethereum block ") && e.contains("of 400000") && e.contains("try again in a moment"), "{e}");
            let r = reading().unwrap()["vault"].clone();
            assert_eq!((&r["whole"], &r["trouble"], &r["head"]), (&json!(false), &Value::Null, &json!(399_936)), "{r}");
            // The RPC gives no logs any more: said with why, by a call and by what the view asks.
            chain.lock().unwrap().down = true;
            let e = deposits_listed().unwrap_err();
            assert!(e.contains("not all read yet (Ethereum block ") && e.contains("no logs today"), "{e}");
            let r = reading().unwrap()["vault"].clone();
            assert!(r["trouble"].as_str().unwrap().contains("no logs today") && r["whole"] == false, "{r}");
            // Again: from where it stopped.
            chain.lock().unwrap().down = false;
            assert_eq!(deposits_listed().unwrap(), [5, 399_990]);
            let mut read = log_ranges(&asked);
            read.dedup();
            assert_eq!(read.iter().filter(|(a, _)| *a == 1).count(), 1, "the first range once: {read:?}");
            done();
        }
    }
}
