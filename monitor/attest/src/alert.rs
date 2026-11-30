//! Alerts, with the same contract as the watchers' `monitor` (`monitor/src/alert.rs`): one JSON line per event to
//! standard error, to an append-only log file, and to an operator's command (a pager, a webhook, or the consumer's
//! freeze tool, run with `sh -c`, the JSON line on its standard input) at or above a level. Nothing else is sent anywhere.
//! The command runs under a deadline, in a process group of its own, with an explicit environment ([`crate::child`]).

use std::fs::OpenOptions;
use std::io::Write as _;
use std::path::PathBuf;
use std::time::{Duration, Instant};

use crate::child::{run_for_status, shell};

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Level {
    Info,
    Warn,
    Critical,
}

impl std::str::FromStr for Level {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, String> {
        match s {
            "info" => Ok(Level::Info),
            "warn" => Ok(Level::Warn),
            "critical" => Ok(Level::Critical),
            _ => Err(format!("{s:?}: info, warn or critical")),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Alert {
    pub level: Level,
    pub kind: String,
    pub message: String,
    #[serde(flatten)]
    pub fields: Map<String, Value>,
}

impl Alert {
    pub fn new(level: Level, kind: &str, message: &str) -> Self {
        Self { level, kind: kind.into(), message: message.into(), fields: Map::new() }
    }

    pub fn with(mut self, key: &str, value: impl Serialize) -> Self {
        self.fields.insert(key.into(), serde_json::to_value(value).unwrap_or(Value::Null));
        self
    }
}

/// An alert command's deadline unless set (`--alert-cmd-timeout`), as the watchers' `monitor`'s.
pub const DEFAULT_CMD_TIMEOUT: Duration = Duration::from_secs(30);

/// Where alerts go.
#[derive(Clone, Debug)]
pub struct Sink {
    pub log: Option<PathBuf>,
    pub cmd: Option<String>,
    /// The lowest level passed to `cmd` (everything goes to the log and to standard error). Default: warn.
    pub cmd_level: Option<Level>,
    /// The deadline of one run of `cmd` and its descendants; its process group is killed then. Never zero: read as
    /// [`DEFAULT_CMD_TIMEOUT`] when zero.
    pub cmd_timeout: Duration,
    /// Variables of the monitor's environment `cmd` gets besides [`crate::child::KEPT_ENV`] (`--pass-env`).
    pub pass_env: Vec<String>,
}

impl Default for Sink {
    fn default() -> Self {
        Self { log: None, cmd: None, cmd_level: None, cmd_timeout: DEFAULT_CMD_TIMEOUT, pass_env: Vec::new() }
    }
}

impl Sink {
    /// Emits `{ts, level, kind, message, ...fields}`. A failure to deliver is reported on standard error and never
    /// stops the monitor. Returns false when the alert command was due and did not take the alert (it failed to start,
    /// exited non-zero, or did not exit by its deadline and was killed with its process group), so that the daemon can
    /// emit the alert again at its next poll.
    pub fn emit(&self, alert: &Alert) -> bool {
        let ts = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or_default();
        let mut line = serde_json::json!({ "ts": ts });
        if let (Some(obj), Ok(Value::Object(a))) = (line.as_object_mut(), serde_json::to_value(alert)) {
            obj.extend(a);
        }
        let text = line.to_string();
        eprintln!("{text}");
        if let Some(path) = &self.log {
            let written = OpenOptions::new()
                .create(true)
                .append(true)
                .open(path)
                .and_then(|mut f| writeln!(f, "{text}").and_then(|()| f.sync_data()));
            if let Err(e) = written {
                eprintln!("attest-monitor: alert log {}: {e}", path.display());
            }
        }
        let mut delivered = true;
        if let Some(cmd) = &self.cmd {
            if alert.level >= self.cmd_level.unwrap_or(Level::Warn) {
                // One line, newline-terminated: a tool that appends its input to a journal keeps one alert per line. A
                // command that exits without reading its input closes the pipe: its exit status decides.
                let timeout = if self.cmd_timeout.is_zero() { DEFAULT_CMD_TIMEOUT } else { self.cmd_timeout };
                let deadline = Instant::now().checked_add(timeout).unwrap_or_else(|| Instant::now() + DEFAULT_CMD_TIMEOUT);
                let sent = run_for_status(shell(cmd, &self.pass_env), format!("{text}\n").as_bytes(), deadline);
                match sent {
                    Ok(s) if s.success() => {}
                    Ok(s) => {
                        eprintln!("attest-monitor: alert command exited with {s}");
                        delivered = false;
                    }
                    Err(e) => {
                        eprintln!("attest-monitor: alert command: {e:#}");
                        delivered = false;
                    }
                }
            }
        }
        delivered
    }
}
