//! Alerts: one JSON line per event, to standard error, to an append-only log file, and to an
//! operator's command (a pager or webhook script, run with `sh -c`, the JSON on its standard input).
//! The monitor itself sends nothing anywhere else.

use std::fs::OpenOptions;
use std::io::Write as _;
use std::path::PathBuf;
use std::process::{Command, ExitStatus, Output, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use anyhow::{bail, ensure, Context as _, Result};
use serde::Serialize;
use serde_json::{json, Value};

/// A node or alert command may not hold up the watcher's poll loop indefinitely.
pub const DEFAULT_COMMAND_TIMEOUT: Duration = Duration::from_secs(30);

/// Environment variables no command the monitor runs may see: the one `--key-env` names, registered by
/// `cli::signer` (internal review of 27 November 2026, C-4: alert and node commands inherited the watcher key).
static HIDDEN_ENV: Mutex<Vec<String>> = Mutex::new(Vec::new());

/// Keeps `var` out of every command the monitor runs from now on.
pub fn hide_env(var: &str) {
    let mut hidden = HIDDEN_ENV.lock().unwrap_or_else(|e| e.into_inner());
    if !hidden.iter().any(|v| v == var) {
        hidden.push(var.to_owned());
    }
}

/// `sh -c command`, its environment the monitor's without the hidden variables.
pub fn shell(command: &str) -> Command {
    let mut c = Command::new("sh");
    c.arg("-c").arg(command);
    for var in HIDDEN_ENV.lock().unwrap_or_else(|e| e.into_inner()).iter() {
        c.env_remove(var);
    }
    c
}

fn pipe_reader<R: std::io::Read + Send + 'static>(mut pipe: R) -> std::sync::mpsc::Receiver<std::io::Result<Vec<u8>>> {
    let (tx, rx) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let result = pipe.read_to_end(&mut bytes).map(|_| bytes);
        let _ = tx.send(result);
    });
    rx
}

fn kill_command(child: &mut std::process::Child, process_group: u32) {
    // shell() puts each invocation in its own process group: a command such as `sh -c 'sleep 100'` must not leave
    // `sleep` holding its output pipes after the shell alone is killed.
    #[cfg(unix)]
    unsafe {
        libc::kill(-(process_group as i32), libc::SIGKILL);
    }
    let _ = child.kill();
    let _ = child.wait();
}

fn receive_before<T>(
    rx: &std::sync::mpsc::Receiver<std::io::Result<T>>,
    deadline: Instant,
    timeout: Duration,
) -> Result<T> {
    rx.recv_timeout(deadline.saturating_duration_since(Instant::now()))
        .context("the command timed out before it closed its pipes")?
        .with_context(|| format!("the command failed after {timeout:?}"))
}

/// Runs a command with optional standard input, bounded standard output/error, and a deadline for the command and
/// every descendant that inherits its pipes. A timeout is an error, including when the shell exits but a descendant
/// keeps running. Output is drained concurrently, so a noisy command cannot deadlock on a full pipe.
pub fn run_with_timeout(mut command: Command, input: Option<&[u8]>, timeout: Duration) -> Result<Output> {
    let deadline = Instant::now().checked_add(timeout).context("the command timeout is too large")?;
    command.stdout(Stdio::piped()).stderr(Stdio::piped());
    command.stdin(if input.is_some() { Stdio::piped() } else { Stdio::null() });
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt as _;
        command.process_group(0);
    }
    let mut child = command.spawn().context("starting the command")?;
    let process_group = child.id();
    let stdout = pipe_reader(child.stdout.take().expect("piped stdout"));
    let stderr = pipe_reader(child.stderr.take().expect("piped stderr"));
    let stdin = child.stdin.take().map(|mut pipe| {
        let bytes = input.expect("piped stdin has input").to_owned();
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let _ = tx.send(pipe.write_all(&bytes));
        });
        rx
    });
    let status: ExitStatus;
    loop {
        if let Some(done) = child.try_wait().context("waiting for the command")? {
            status = done;
            break;
        }
        if Instant::now() >= deadline {
            kill_command(&mut child, process_group);
            bail!("the command timed out after {timeout:?}");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    let collected = (|| {
        let stdout = receive_before(&stdout, deadline, timeout)?;
        let stderr = receive_before(&stderr, deadline, timeout)?;
        if let Some(stdin) = &stdin {
            receive_before(stdin, deadline, timeout)?;
        }
        Ok(Output { status, stdout, stderr })
    })();
    if collected.is_err() {
        kill_command(&mut child, process_group);
    }
    collected
}

/// A command's exit status, including timeout handling by [`run_with_timeout`].
pub fn require_success(command: Command, input: Option<&[u8]>, timeout: Duration) -> Result<Output> {
    let out = run_with_timeout(command, input, timeout)?;
    ensure!(out.status.success(), "the command exited with {}", out.status);
    Ok(out)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Level {
    Info,
    Warn,
    Critical,
}

#[derive(Clone, Debug)]
pub struct Alerts {
    pub log: Option<PathBuf>,
    pub cmd: Option<String>,
    /// The minimum level passed to `cmd` (everything goes to the log).
    pub cmd_level: Option<Level>,
    /// The combined deadline for an alert command and its descendants.
    pub cmd_timeout: Duration,
}

impl Default for Alerts {
    fn default() -> Self {
        Self { log: None, cmd: None, cmd_level: None, cmd_timeout: DEFAULT_COMMAND_TIMEOUT }
    }
}

fn rank(l: Level) -> u8 {
    match l {
        Level::Info => 0,
        Level::Warn => 1,
        Level::Critical => 2,
    }
}

impl Alerts {
    /// Emits `{ts, level, kind, chainTime, ...fields}`. Failures to deliver are reported on standard
    /// error and never stop the monitor.
    pub fn emit(&self, level: Level, kind: &str, chain_time: u64, fields: Value) {
        let ts =
            std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or_default();
        let mut line = json!({ "ts": ts, "level": level, "kind": kind, "chainTime": chain_time });
        if let (Some(obj), Value::Object(extra)) = (line.as_object_mut(), fields) {
            obj.extend(extra);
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
                eprintln!("monitor: alert log {}: {e}", path.display());
            }
        }
        if let Some(cmd) = &self.cmd {
            if rank(level) >= rank(self.cmd_level.unwrap_or(Level::Warn)) {
                if let Err(e) = require_success(shell(cmd), Some(text.as_bytes()), self.cmd_timeout) {
                    eprintln!("monitor: alert command failed: {e:#}");
                }
            }
        }
    }
}
