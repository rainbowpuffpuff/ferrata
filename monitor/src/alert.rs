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

/// Variables no command gets whatever the arguments: the RPC URL commonly holds a provider's API key or credentials
/// (a second reviewer's L-2 on C-4).
const ALWAYS_HIDDEN: &[&str] = &["MONITOR_RPC_URL", "FERRATA_ETH_RPC"];

/// `sh -c command`, its environment the monitor's without the hidden variables.
pub fn shell(command: &str) -> Command {
    let mut c = Command::new("sh");
    c.arg("-c").arg(command);
    for var in ALWAYS_HIDDEN {
        c.env_remove(var);
    }
    for var in HIDDEN_ENV.lock().unwrap_or_else(|e| e.into_inner()).iter() {
        c.env_remove(var);
    }
    c
}

/// The parts of an RPC URL an alert must not repeat: the URL itself (as given and with a trailing slash, the form an
/// HTTP client's error prints), its user information, and a path or query beyond `/` (where providers put API keys).
pub fn url_secrets(url: &str) -> Vec<String> {
    let url = url.trim();
    let mut out = Vec::new();
    let Some((_, rest)) = url.split_once("://") else { return out };
    out.push(url.to_owned());
    if !url.ends_with('/') {
        out.push(format!("{url}/"));
    }
    let end = rest.find(['/', '?', '#']).unwrap_or(rest.len());
    let (authority, path) = rest.split_at(end);
    if let Some((userinfo, _)) = authority.rsplit_once('@') {
        out.push(userinfo.to_owned());
    }
    if path.len() > 1 {
        out.push(path.to_owned());
    }
    out.retain(|s| !s.is_empty());
    out
}

/// Bytes a command may write to its standard output (a node view is far smaller) before it is killed: a deadline bounds
/// a command's time, not what it writes meanwhile (a second reviewer's M-3 on C-4).
pub const MAX_STDOUT: usize = 16 << 20;
/// Bytes a command may write to its standard error (diagnostics only) before it is killed.
pub const MAX_STDERR: usize = 1 << 20;

/// Reads `pipe` to its end into memory, at most `limit` bytes: one byte more sets `overflow` and ends the read with an
/// error (the caller then kills the command's process group).
fn pipe_reader<R: std::io::Read + Send + 'static>(
    mut pipe: R,
    limit: usize,
    overflow: std::sync::Arc<std::sync::atomic::AtomicBool>,
) -> std::sync::mpsc::Receiver<std::io::Result<Vec<u8>>> {
    let (tx, rx) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let mut chunk = vec![0u8; 64 * 1024];
        let result = loop {
            match pipe.read(&mut chunk) {
                Ok(0) => break Ok(bytes),
                Ok(n) if bytes.len() + n > limit => {
                    overflow.store(true, std::sync::atomic::Ordering::SeqCst);
                    break Err(std::io::Error::other(format!("more than {limit} bytes")));
                }
                Ok(n) => bytes.extend_from_slice(&chunk[..n]),
                Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
                Err(e) => break Err(e),
            }
        };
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

/// Runs a command with optional standard input, bounded standard output/error ([`MAX_STDOUT`], [`MAX_STDERR`]), and a
/// deadline for the command and every descendant that inherits its pipes. A timeout is an error, including when the
/// shell exits but a descendant keeps running; so is more output than the bounds, and the command's process group is
/// then killed at once. Output is drained concurrently, so a noisy command cannot deadlock on a full pipe.
pub fn run_with_timeout(command: Command, input: Option<&[u8]>, timeout: Duration) -> Result<Output> {
    run_with_limits(command, input, timeout, MAX_STDOUT, MAX_STDERR)
}

/// [`run_with_timeout`] with the output bounds given.
pub fn run_with_limits(
    mut command: Command,
    input: Option<&[u8]>,
    timeout: Duration,
    stdout_limit: usize,
    stderr_limit: usize,
) -> Result<Output> {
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
    let (out_over, err_over) = (std::sync::Arc::default(), std::sync::Arc::default());
    let stdout =
        pipe_reader(child.stdout.take().expect("piped stdout"), stdout_limit, std::sync::Arc::clone(&out_over));
    let stderr =
        pipe_reader(child.stderr.take().expect("piped stderr"), stderr_limit, std::sync::Arc::clone(&err_over));
    let too_much = |out: &std::sync::atomic::AtomicBool, err: &std::sync::atomic::AtomicBool| {
        if out.load(std::sync::atomic::Ordering::SeqCst) {
            Some(format!("the command wrote more than {stdout_limit} bytes to its standard output; it was killed"))
        } else if err.load(std::sync::atomic::Ordering::SeqCst) {
            Some(format!("the command wrote more than {stderr_limit} bytes to its standard error; it was killed"))
        } else {
            None
        }
    };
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
        if let Some(why) = too_much(&out_over, &err_over) {
            kill_command(&mut child, process_group);
            bail!(why);
        }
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
        let stdout = receive_before(&stdout, deadline, timeout);
        let stderr = receive_before(&stderr, deadline, timeout);
        if let Some(why) = too_much(&out_over, &err_over) {
            bail!(why);
        }
        let (stdout, stderr) = (stdout?, stderr?);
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

/// Runs an alert command for its exit status alone: `input` on its standard input, its output discarded, its process
/// group killed if it has not exited by the deadline. A pager that exits 0 has delivered, even if it leaves a child
/// running (a background `curl`, say): waiting for that child to close captured pipes counted such a pager as failed
/// and paged again at every retry (a second review of the fixes). Its children are not killed after a success.
pub fn run_for_status(mut command: Command, input: &[u8], timeout: Duration) -> Result<ExitStatus> {
    let deadline = Instant::now().checked_add(timeout).context("the command timeout is too large")?;
    command.stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt as _;
        command.process_group(0);
    }
    let mut child = command.spawn().context("starting the command")?;
    let process_group = child.id();
    if let Some(mut pipe) = child.stdin.take() {
        let bytes = input.to_owned();
        // A command that exits without reading its input only breaks this writer's pipe.
        std::thread::spawn(move || {
            let _ = pipe.write_all(&bytes);
        });
    }
    loop {
        if let Some(status) = child.try_wait().context("waiting for the command")? {
            return Ok(status);
        }
        if Instant::now() >= deadline {
            kill_command(&mut child, process_group);
            bail!("the command timed out after {timeout:?}");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

/// A command's exit status, including timeout handling by [`run_with_timeout`].
pub fn require_success(command: Command, input: Option<&[u8]>, timeout: Duration) -> Result<Output> {
    let out = run_with_timeout(command, input, timeout)?;
    ensure!(out.status.success(), "the command exited with {}", out.status);
    Ok(out)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, serde::Deserialize)]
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
    /// Strings no alert line repeats (the RPC URL's secrets, [`url_secrets`]): replaced by `<redacted>`.
    pub redact: Vec<String>,
}

impl Default for Alerts {
    fn default() -> Self {
        Self { log: None, cmd: None, cmd_level: None, cmd_timeout: DEFAULT_COMMAND_TIMEOUT, redact: Vec::new() }
    }
}

impl Level {
    /// Info 0, warn 1, critical 2.
    pub fn rank(self) -> u8 {
        match self {
            Level::Info => 0,
            Level::Warn => 1,
            Level::Critical => 2,
        }
    }
}

impl Alerts {
    /// The alert's line, `{ts, level, kind, chainTime, ...fields}`, with [`Alerts::redact`]'s strings replaced.
    pub fn line(&self, level: Level, kind: &str, chain_time: u64, fields: Value) -> String {
        let ts =
            std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or_default();
        let mut line = json!({ "ts": ts, "level": level, "kind": kind, "chainTime": chain_time });
        if let (Some(obj), Value::Object(extra)) = (line.as_object_mut(), fields) {
            obj.extend(extra);
        }
        let mut text = line.to_string();
        // Longest first, so a URL is replaced whole before its parts are looked for.
        let mut redact: Vec<&String> = self.redact.iter().filter(|r| !r.is_empty()).collect();
        redact.sort_by_key(|r| std::cmp::Reverse(r.len()));
        for r in redact {
            text = text.replace(r.as_str(), "<redacted>");
        }
        text
    }

    /// Whether a line of `level` goes to the alert command.
    pub fn wants_cmd(&self, level: Level) -> bool {
        self.cmd.is_some() && level.rank() >= self.cmd_level.unwrap_or(Level::Warn).rank()
    }

    /// Appends `line` to the alert log and syncs it (nothing without a log).
    pub fn write_log(&self, line: &str) -> Result<()> {
        let Some(path) = &self.log else { return Ok(()) };
        OpenOptions::new()
            .create(true)
            .append(true)
            .open(path)
            .and_then(|mut f| writeln!(f, "{line}").and_then(|()| f.sync_data()))
            .with_context(|| format!("the alert log {}", path.display()))
    }

    /// Passes `line` to the alert command on its standard input; an error unless it exits 0 within `timeout`
    /// (nothing without a command).
    pub fn run_cmd(&self, line: &str, timeout: Duration) -> Result<()> {
        let Some(cmd) = &self.cmd else { return Ok(()) };
        let status = run_for_status(shell(cmd), line.as_bytes(), timeout).context("the alert command")?;
        ensure!(status.success(), "the alert command exited with {status}");
        Ok(())
    }

    /// Emits `{ts, level, kind, chainTime, ...fields}` to every sink at once. Failures to deliver are reported on
    /// standard error and never stop the monitor; nothing is retried (the daemon's own alerts go through its store,
    /// which keeps and retries what was not delivered: `daemon`).
    pub fn emit(&self, level: Level, kind: &str, chain_time: u64, fields: Value) {
        let text = self.line(level, kind, chain_time, fields);
        eprintln!("{text}");
        if let Err(e) = self.write_log(&text) {
            eprintln!("monitor: {e:#}");
        }
        if self.wants_cmd(level) {
            if let Err(e) = self.run_cmd(&text, self.cmd_timeout) {
                eprintln!("monitor: alert command failed: {e:#}");
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn marker(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("ferrata-monitor-alert-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let f = dir.join(name);
        let _ = std::fs::remove_file(&f);
        f
    }

    /// A second reviewer's M-3 on C-4: output under the bounds is read whole, on both pipes at once.
    #[test]
    fn noisy_output_under_the_bounds_is_read_whole() {
        let out = run_with_limits(
            shell("head -c 300000 /dev/zero; head -c 200000 /dev/zero >&2"),
            None,
            Duration::from_secs(10),
            1 << 20,
            1 << 20,
        )
        .unwrap();
        assert_eq!((out.stdout.len(), out.stderr.len()), (300_000, 200_000));
    }

    /// M-3: more output than the bound is an error at once, and the command's whole process group is killed (the
    /// background subshell would write its marker a second later).
    #[test]
    fn output_over_the_bound_kills_the_command_and_its_group() {
        let late = marker("over-bound");
        let started = Instant::now();
        let e = run_with_limits(
            shell(&format!("(sleep 1; printf finished > {}) & head -c 50000000 /dev/zero; wait", late.display())),
            None,
            Duration::from_secs(20),
            1 << 20,
            1 << 20,
        )
        .expect_err("50 MB against a 1 MiB bound");
        assert!(format!("{e:#}").contains("more than 1048576 bytes to its standard output"), "{e:#}");
        assert!(started.elapsed() < Duration::from_secs(3), "not killed at once: {:?}", started.elapsed());
        std::thread::sleep(Duration::from_millis(1500));
        assert!(!late.exists(), "a process of the command's group outlived it");
        let e =
            run_with_limits(shell("head -c 3000000 /dev/zero >&2"), None, Duration::from_secs(20), 1 << 20, 1 << 20)
                .expect_err("3 MB of standard error against a 1 MiB bound");
        assert!(format!("{e:#}").contains("to its standard error"), "{e:#}");
    }

    /// The default bound applies to every node and alert command.
    #[test]
    fn the_default_standard_output_bound_is_sixteen_mebibytes() {
        assert_eq!(MAX_STDOUT, 16 << 20);
        let e = run_with_timeout(shell("head -c 17000000 /dev/zero"), None, Duration::from_secs(20)).unwrap_err();
        assert!(format!("{e:#}").contains("more than 16777216 bytes"), "{e:#}");
    }

    /// A second review of the fixes: a pager that exits 0 has delivered, even with a child of its own still running
    /// on its output; one that fails or hangs has not.
    #[test]
    fn an_alert_command_is_judged_by_its_exit_status() {
        let got = marker("pager-got");
        let alerts = Alerts {
            cmd: Some(format!("cat > {}; (sleep 5) & exit 0", got.display())),
            cmd_level: Some(Level::Info),
            ..Alerts::default()
        };
        let started = Instant::now();
        alerts.run_cmd("the alert line", Duration::from_secs(3)).expect("a pager that exited 0 delivered");
        assert!(started.elapsed() < Duration::from_secs(2), "waited for the pager's child: {:?}", started.elapsed());
        assert_eq!(std::fs::read_to_string(&got).unwrap(), "the alert line");
        let failing = Alerts { cmd: Some("cat > /dev/null; exit 3".into()), ..Alerts::default() };
        assert!(failing.run_cmd("x", Duration::from_secs(3)).is_err(), "exit 3 is not a delivery");
        let hanging = Alerts { cmd: Some("sleep 30".into()), ..Alerts::default() };
        let started = Instant::now();
        assert!(hanging.run_cmd("x", Duration::from_millis(200)).is_err());
        assert!(started.elapsed() < Duration::from_secs(2));
    }

    #[test]
    fn an_rpc_urls_credentials_and_key_path_are_secrets() {
        let s = url_secrets("https://user:pw@rpc.example.invalid/v2/KEY123?x=1");
        assert!(s.contains(&"https://user:pw@rpc.example.invalid/v2/KEY123?x=1".to_owned()));
        assert!(s.contains(&"user:pw".to_owned()) && s.contains(&"/v2/KEY123?x=1".to_owned()), "{s:?}");
        assert_eq!(url_secrets("http://127.0.0.1:8545"), vec!["http://127.0.0.1:8545", "http://127.0.0.1:8545/"]);
        assert!(url_secrets("not a url").is_empty());
    }

    /// A second reviewer's L-2 on C-4: an RPC error carrying the endpoint's URL must not put its key in an alert line
    /// (the log, and a pager that may be a third party's webhook).
    #[test]
    fn an_alert_line_never_repeats_the_rpc_urls_secrets() {
        let dir = std::env::temp_dir().join(format!("ferrata-monitor-redact-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let (log, piped) = (dir.join("alerts.jsonl"), dir.join("piped.jsonl"));
        let _ = std::fs::remove_file(&log);
        let url = "https://watcher:hunter2@rpc.example.invalid/v3/0123456789abcdef";
        let alerts = Alerts {
            log: Some(log.clone()),
            cmd: Some(format!("cat > {}", piped.display())),
            cmd_level: Some(Level::Info),
            redact: url_secrets(url),
            ..Alerts::default()
        };
        let error = format!("eth_getLogs 1..2: error sending request for url ({url}/)");
        alerts.emit(Level::Critical, "poll-failed", 0, json!({ "error": error }));
        for f in [&log, &piped] {
            let line = std::fs::read_to_string(f).unwrap();
            assert!(line.contains("<redacted>"), "{line}");
            assert!(
                !line.contains("hunter2") && !line.contains("0123456789abcdef"),
                "{} repeats a secret: {line}",
                f.display()
            );
        }
        std::fs::remove_dir_all(&dir).ok();
    }
}
