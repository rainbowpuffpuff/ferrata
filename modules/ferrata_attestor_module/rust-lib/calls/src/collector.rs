//! Rule (A)'s collector as a loop of the module (RFP-022 U.1): what `ferrata_rule_a` does by hand, done whenever the
//! relayer asks. `ferrata_relayer_module` writes what its vault needs into its state directory: `needs-checkpoint.json`
//! (burns the vault has not counted) and `needs-finalization.json` (a candidate whose wait is over, with its beacon).
//! Each round looks there; for a request it reads what is new on the zone and on its channel
//! (`ferrata_attestor::rule_a::Collector`), builds the checkpoint program's input, runs the rule on it natively, and puts
//! a `checkpoint-input` job into the relayer's inbox, which the relayer proves, wraps and sends.
//!
//! One request gets one job: the collector remembers it (`last.json`) until the relayer's request is gone. A job the
//! relayer refused is not made again by itself. Nothing here holds a key or sends anything.

use super::*;

use checkpoint_core::state::Config;
use ferrata_attestor::rule_a::{self, config_from_params, parse_hex, Genesis, LezRpcRange, NotYet, Pace, RangeReader, Want};

struct Cfg {
    work_dir: PathBuf,
    relayer_state: PathBuf,
    node: String,
    lez: String,
    config: Config,
    genesis: Genesis,
    prover: [u8; 20],
    config_seen: Vec<String>,
    range: u64,
    pace: Duration,
    poll: Duration,
    max_rounds: Option<u64>,
}

/// What the relayer asks for.
struct Need {
    /// The same request has the same key, whatever else its file says.
    key: String,
    final_state: Hash,
    want: Want,
    beacon: Option<u64>,
}

enum Outcome {
    Idle,
    Waiting(String),
    Built(Value),
    Failed(anyhow::Error),
}

#[derive(Default)]
struct Shared {
    running: bool,
    started_at: u64,
    stopped_at: Option<u64>,
    rounds: u64,
    built: u64,
    errors: u64,
    last_round: Value,
    last_job: Value,
    history: VecDeque<Value>,
}

/// The collector's loop in a thread of the module's process; [`Collector::stop`] ends it between rounds.
pub struct Collector {
    stop: Arc<AtomicBool>,
    shared: Arc<Mutex<Shared>>,
    handle: Option<JoinHandle<()>>,
    config: Value,
}

fn lock(shared: &Mutex<Shared>) -> std::sync::MutexGuard<'_, Shared> {
    shared.lock().unwrap_or_else(|p| p.into_inner())
}

/// `key` inline, or the JSON file `key_file` names.
fn json_or_file(r: &Value, key: &str) -> Result<Value> {
    match opt_text(r, &format!("{key}_file")) {
        Some(p) => read_json(Path::new(p)),
        None if r[key].is_object() => Ok(r[key].clone()),
        None => bail!("give {key} or {key}_file"),
    }
}

impl Collector {
    /// `collector_start(request)`: `{relayer_state, work_dir, node, lez, params | params_file, identity | identity_file,
    /// prover, config_seen?, poll_secs? (60), range? (64), pace_ms? (500), max_rounds?}`. `params` and `identity` are the
    /// vault's deployment files (`lezConfig`, `genesisState`, `nMin`, `tMin`; the block and the channel's keys it started
    /// from); `prover` is the relayer's Ethereum address, which its checkpoint fees go to; `config_seen` names channel
    /// configuration changes the operator accepts (each only if it keeps the vault's keys). Replies at once.
    pub fn start(request: &str) -> Result<Self, String> {
        let r = parse(request).map_err(|f| reply(Err(f)))?;
        Self::start_parsed(&r).map_err(|f| reply(Err(f)))
    }

    fn start_parsed(r: &Value) -> Result<Self, Fail> {
        let (params, identity) = (json_or_file(r, "params").bad()?, json_or_file(r, "identity").bad()?);
        let channel = &identity["channel"];
        let words = |v: &Value, what: &str| -> Result<Vec<String>> {
            let list = v.as_array().with_context(|| format!("{what}: no list"))?;
            list.iter().map(|x| Ok(x.as_str().with_context(|| format!("{what}: not text"))?.to_string())).collect()
        };
        let genesis = Genesis {
            t0: identity["tip"]["id"].as_u64().context("identity.tip.id").bad()?,
            keys: words(&channel["keys"], "identity.channel.keys")
                .bad()?
                .iter()
                .map(|k| parse_hex::<32>(k, "identity.channel.keys"))
                .collect::<Result<_>>()
                .bad()?,
            posting_timeframe: u32::try_from(u64_of(channel, "postingTimeframe").bad()?).context("postingTimeframe").bad()?,
            config_tip: parse_hex::<32>(text(channel, "configTipHash").bad()?, "configTipHash").bad()?,
            state: parse_hex::<32>(text(&params, "genesisState").bad()?, "genesisState").bad()?,
        };
        let cfg = Cfg {
            work_dir: PathBuf::from(text(r, "work_dir").bad()?),
            relayer_state: PathBuf::from(text(r, "relayer_state").bad()?),
            node: text(r, "node").bad()?.to_string(),
            lez: text(r, "lez").bad()?.to_string(),
            config: config_from_params(&params).bad()?,
            genesis,
            prover: parse_hex::<20>(text(r, "prover").bad()?, "prover").bad()?,
            config_seen: if r["config_seen"].is_null() { Vec::new() } else { words(&r["config_seen"], "config_seen").bad()? },
            range: opt_u64(r, "range").bad()?.unwrap_or(64),
            pace: Duration::from_millis(opt_u64(r, "pace_ms").bad()?.unwrap_or(500)),
            poll: Duration::from_millis(match opt_u64(r, "poll_ms").bad()? {
                Some(ms) => ms,
                None => 1_000 * opt_u64(r, "poll_secs").bad()?.unwrap_or(60),
            }),
            max_rounds: opt_u64(r, "max_rounds").bad()?,
        };
        if !cfg.relayer_state.is_dir() {
            return Err(Fail::Invalid(anyhow!("relayer_state {}: no such folder", cfg.relayer_state.display())));
        }
        fs::create_dir_all(cfg.work_dir.join("lez")).with_context(|| cfg.work_dir.display().to_string()).fault()?;
        let config = json!({
            "work_dir": cfg.work_dir, "relayer_state": cfg.relayer_state, "node": cfg.node, "lez": cfg.lez,
            "vault": format!("0x{}", hex::encode(cfg.config.vault)), "lezConfigId": format!("0x{}", hex::encode(cfg.config.config_id())),
            "genesisState": format!("0x{}", hex::encode(cfg.genesis.state)), "t0": cfg.genesis.t0,
            "prover": format!("0x{}", hex::encode(cfg.prover)), "config_seen": cfg.config_seen,
            "poll_ms": cfg.poll.as_millis() as u64, "max_rounds": cfg.max_rounds,
        });
        let stop = Arc::new(AtomicBool::new(false));
        let shared = Arc::new(Mutex::new(Shared { running: true, started_at: now_secs(), ..Shared::default() }));
        let (s2, sh2) = (stop.clone(), shared.clone());
        let handle = std::thread::Builder::new()
            .name("ferrata-collector".into())
            .spawn(move || run_loop(&cfg, &s2, &sh2))
            .context("spawning the collector's thread")
            .fault()?;
        Ok(Self { stop, shared, handle: Some(handle), config })
    }

    pub fn running(&self) -> bool {
        lock(&self.shared).running
    }

    /// `collector_status()`: the rounds, what the last one did, the last job made.
    pub fn status(&self) -> String {
        let s = lock(&self.shared);
        json!({
            "verdict": "ok", "running": s.running, "started_at": s.started_at, "stopped_at": s.stopped_at,
            "stopping": s.running && self.stop.load(Ordering::SeqCst), "rounds": s.rounds, "built": s.built,
            "errors": s.errors, "last_round": s.last_round, "last_job": s.last_job,
            "history": s.history.iter().collect::<Vec<_>>(), "config": self.config,
        })
        .to_string()
    }

    /// `collector_stop()`: the loop ends after the round in hand, which may read a zone for minutes: the reply comes at
    /// once, and `collector_status` gives the end (`running` false).
    pub fn stop(&mut self) -> String {
        self.stop.store(true, Ordering::SeqCst);
        if !self.running() {
            if let Some(h) = self.handle.take() {
                let _ = h.join();
            }
        }
        self.status()
    }

    /// The host is unloading the module: the loop is asked to stop, and its thread handed over to be waited for.
    pub fn stop_for_unload(&mut self) -> Option<JoinHandle<()>> {
        self.stop.store(true, Ordering::SeqCst);
        self.handle.take()
    }
}

impl Drop for Collector {
    fn drop(&mut self) {
        if let Some(h) = self.stop_for_unload() {
            let _ = h.join();
        }
    }
}

fn run_loop(cfg: &Cfg, stop: &AtomicBool, shared: &Mutex<Shared>) {
    let (mut round, mut zone) = (0u64, None);
    while !stop.load(Ordering::SeqCst) {
        round += 1;
        let at = now_secs();
        let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| one_round(cfg, &mut zone)))
            .unwrap_or_else(|_| Outcome::Failed(anyhow!("the round panicked")));
        let mut record = json!({ "round": round, "at": at, "seconds": now_secs() - at });
        {
            let mut s = lock(shared);
            s.rounds = round;
            match outcome {
                Outcome::Idle => record["outcome"] = json!("idle"),
                Outcome::Waiting(why) => {
                    record["outcome"] = json!("waiting");
                    record["reason"] = json!(why);
                }
                Outcome::Built(job) => {
                    record["outcome"] = json!("built");
                    record["job"] = job["job"].clone();
                    s.built += 1;
                    s.last_job = job;
                }
                Outcome::Failed(e) => {
                    // The zone is opened again next round: from its folder, which holds what was checked.
                    zone = None;
                    record["outcome"] = json!("error");
                    record["error"] = json!(format!("{e:#}"));
                    s.errors += 1;
                }
            }
            s.last_round = record.clone();
            s.history.push_back(record.clone());
            while s.history.len() > 50 {
                s.history.pop_front();
            }
        }
        if record["outcome"] != "idle" {
            append_log(&cfg.work_dir.join("collector.log"), &record);
        }
        if cfg.max_rounds.is_some_and(|m| round >= m) {
            break;
        }
        let mut slept = Duration::ZERO;
        while slept < cfg.poll && !stop.load(Ordering::SeqCst) {
            let step = Duration::from_millis(100).min(cfg.poll - slept);
            std::thread::sleep(step);
            slept += step;
        }
    }
    let mut s = lock(shared);
    s.running = false;
    s.stopped_at = Some(now_secs());
}

/// The relayer's request, a candidate's second proof first.
fn need(state: &Path) -> Result<Option<Need>> {
    let asked = |name: &str| -> Result<Option<Value>> {
        match fs::read(state.join(name)) {
            Ok(b) => Ok(Some(serde_json::from_slice(&b).with_context(|| name.to_string())?)),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(e).with_context(|| name.to_string()),
        }
    };
    let hash = |v: &Value, k: &str| hexa::<32>(&v[k], k);
    if let Some(v) = asked("needs-finalization.json")? {
        let (new_state, index) = (hash(&v, "newState")?, u64_of(&v, "beaconIndex")?);
        return Ok(Some(Need {
            key: format!("finalize {} {index}", hex::encode(new_state)),
            final_state: hash(&v, "finalState")?,
            want: Want::Finalization { tip: u64_of(&v, "tipId")?, new_state, nonce: hash(&v, "nonce")? },
            beacon: Some(index),
        }));
    }
    if let Some(v) = asked("needs-checkpoint.json")? {
        let final_state = hash(&v, "finalState")?;
        return Ok(Some(Need {
            key: format!("checkpoint {}", hex::encode(final_state)),
            final_state,
            want: Want::Candidate { burns: u64_of(&v, "burns")? },
            beacon: None,
        }));
    }
    Ok(None)
}

fn one_round(cfg: &Cfg, zone: &mut Option<rule_a::Collector<LezRpcRange>>) -> Outcome {
    match round(cfg, zone) {
        Ok(o) => o,
        Err(e) => match e.downcast_ref::<NotYet>() {
            Some(why) => Outcome::Waiting(why.to_string()),
            None => Outcome::Failed(e),
        },
    }
}

fn round(cfg: &Cfg, zone: &mut Option<rule_a::Collector<LezRpcRange>>) -> Result<Outcome> {
    let last = cfg.work_dir.join("last.json");
    let Some(need) = need(&cfg.relayer_state)? else {
        if last.exists() {
            fs::remove_file(&last)?;
        }
        return Ok(Outcome::Idle);
    };
    if last.exists() {
        let made = read_json(&last)?;
        if made["key"] == json!(need.key) {
            return Ok(Outcome::Waiting(whereabouts(cfg, made["job"].as_str().unwrap_or_default())));
        }
    }
    if zone.is_none() {
        let source = LezRpcRange { url: cfg.lez.clone(), dir: cfg.work_dir.join("lez"), pace: Pace::new(cfg.pace) };
        *zone = Some(rule_a::Collector::open(
            &cfg.work_dir.join("zone"),
            cfg.config.clone(),
            &cfg.node,
            RangeReader::new(source, cfg.range),
            &cfg.genesis,
            cfg.prover,
            cfg.config_seen.clone(),
        )?);
    }
    let (input, meta) = zone.as_mut().expect("opened above").round(&need.final_state, &need.want)?;
    let tip = meta["tipId"].as_u64().context("tipId")?;
    let name = match need.beacon {
        None => format!("checkpoint-{tip}.json"),
        Some(i) => format!("finalize-{tip}-{i}.json"),
    };
    let mut job = json!({ "kind": "checkpoint-input", "input": format!("0x{}", hex::encode(&input)), "journal": meta["journal"] });
    if let Some(i) = need.beacon {
        job["beaconIndex"] = json!(i);
    }
    // Remembered before it is handed over: a crash in between costs a job made by hand, never one proven twice.
    write_json(&cfg.work_dir.join(format!("{name}.meta")), &meta)?;
    write_atomic(&last, json!({ "key": need.key, "job": name, "at": now_secs() }).to_string().as_bytes())?;
    let inbox = cfg.relayer_state.join("inbox");
    fs::create_dir_all(&inbox)?;
    // The relayer takes what ends in `.json`: the job gets that name once it is whole.
    let part = inbox.join(format!("{name}.part"));
    fs::write(&part, serde_json::to_vec(&job)?)?;
    fs::rename(&part, inbox.join(&name))?;
    Ok(Outcome::Built(json!({
        "job": name, "tipId": tip, "newState": meta["newState"], "burnCount": meta["burnCount"], "blocks": meta["blocks"],
        "beaconIndex": need.beacon, "inputBytes": input.len(), "inputSha256": meta["inputSha256"], "finality": meta["finality"],
    })))
}

/// Where the job made for the relayer's present request is.
fn whereabouts(cfg: &Cfg, job: &str) -> String {
    let at = |dir: &str| cfg.relayer_state.join(dir).join(job).exists();
    if at("inbox") {
        format!("{job} is with the relayer")
    } else if at("refused") {
        format!(
            "the relayer refused {job} (its line `job-refused` says why); to have it made again, remove {}",
            cfg.work_dir.join("last.json").display()
        )
    } else if at("done") {
        format!("{job} is done; the relayer has not looked again yet")
    } else {
        format!("{job} was made for this request and is no longer in the relayer's inbox")
    }
}
