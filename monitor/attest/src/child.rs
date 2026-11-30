//! The commands the monitor runs: the operator's alert command, a `cmd:` state source, and `curl` for every HTTP
//! request. Each runs in a process group of its own under a whole-command deadline; what it writes is read on both pipes
//! at once and bounded, and the group is killed at the deadline or past the bound; an operator's command (`sh -c`) gets
//! an explicit environment, not the monitor's. An independent review of the integrated monitor (30 November 2026, M3)
//! found an alert command or a `cmd:` source that never exited blocking the daemon for good (and with it the status
//! file, the record and every later alert), a `cmd:` source able to fill its memory, and every one of them inheriting
//! the monitor's whole environment. The pattern is the watchers' `monitor`'s (`monitor/src/alert.rs`), copied rather
//! than linked: this workspace links nothing of `monitor/`.

use std::io::{Read, Write as _};
use std::process::{Child, Command, ExitStatus, Output, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::time::{Duration, Instant};

use anyhow::{bail, Context as _, Result};

/// Bytes a command may write to its standard output before it is killed: an instance's state (hex or JSON) is a few
/// hundred kilobytes at most.
pub const MAX_STDOUT: usize = 16 << 20;
/// Bytes a command may write to its standard error (diagnostics only) before it is killed.
pub const MAX_STDERR: usize = 1 << 20;

/// The variables an operator's command keeps from the monitor's environment: what a shell and the usual tools need,
/// nothing that could be a credential. `--pass-env NAME` adds others by name.
pub const KEPT_ENV: &[&str] = &["PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR"];

/// `sh -c command` with an explicit environment: [`KEPT_ENV`] and the variables `pass` names, from the monitor's own;
/// nothing else.
pub fn shell(command: &str, pass: &[String]) -> Command {
    let mut c = Command::new("sh");
    c.arg("-c").arg(command).env_clear();
    for name in KEPT_ENV.iter().copied().chain(pass.iter().map(String::as_str)) {
        if let Some(v) = std::env::var_os(name) {
            c.env(name, v);
        }
    }
    c
}

/// Reads `pipe` to its end, at most `limit` bytes: one more sets `overflow` and ends the read with an error (the
/// caller then kills the command's process group).
fn pipe_reader<R: Read + Send + 'static>(mut pipe: R, limit: usize, overflow: Arc<AtomicBool>) -> mpsc::Receiver<std::io::Result<Vec<u8>>> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let (mut bytes, mut chunk) = (Vec::new(), vec![0u8; 64 * 1024]);
        let result = loop {
            match pipe.read(&mut chunk) {
                Ok(0) => break Ok(bytes),
                Ok(n) if bytes.len() + n > limit => {
                    overflow.store(true, Ordering::SeqCst);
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

/// Kills the command's whole process group (its id: each command is started as the leader of its own), so that
/// `sh -c 'sleep 100'` leaves no `sleep` holding its pipes, then reaps the command.
fn kill_group(child: &mut Child) {
    #[cfg(unix)]
    // SAFETY: kill(2) with a negative pid signals that process group; it touches no memory of this process.
    unsafe {
        libc::kill(-(child.id() as i32), libc::SIGKILL);
    }
    let _ = child.kill();
    let _ = child.wait();
}

fn own_group(command: &mut Command) {
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt as _;
        command.process_group(0);
    }
}

/// Runs `command` with `input` on its standard input, its standard output and error read at once and bounded by
/// `stdout_limit` and [`MAX_STDERR`], until `deadline` for the command and every descendant that keeps its pipes. A
/// timeout is an error, also when the command exits but a descendant keeps a pipe open; so is more output than the
/// bounds; the command's process group is then killed at once.
pub fn run_bounded(mut command: Command, input: Option<&[u8]>, deadline: Instant, stdout_limit: usize) -> Result<Output> {
    command.stdout(Stdio::piped()).stderr(Stdio::piped());
    command.stdin(if input.is_some() { Stdio::piped() } else { Stdio::null() });
    own_group(&mut command);
    let mut child = command.spawn().context("starting the command")?;
    let (out_over, err_over) = (Arc::new(AtomicBool::new(false)), Arc::new(AtomicBool::new(false)));
    let stdout = pipe_reader(child.stdout.take().expect("piped stdout"), stdout_limit, out_over.clone());
    let stderr = pipe_reader(child.stderr.take().expect("piped stderr"), MAX_STDERR, err_over.clone());
    if let (Some(mut pipe), Some(bytes)) = (child.stdin.take(), input) {
        // A command that exits without reading its input only breaks this writer's pipe.
        let bytes = bytes.to_owned();
        std::thread::spawn(move || {
            let _ = pipe.write_all(&bytes);
        });
    }
    let too_much = || {
        if out_over.load(Ordering::SeqCst) {
            Some(format!("the command wrote more than {stdout_limit} bytes to its standard output; it was killed"))
        } else if err_over.load(Ordering::SeqCst) {
            Some(format!("the command wrote more than {MAX_STDERR} bytes to its standard error; it was killed"))
        } else {
            None
        }
    };
    let status = loop {
        if let Some(why) = too_much() {
            kill_group(&mut child);
            bail!(why);
        }
        if let Some(done) = child.try_wait().context("waiting for the command")? {
            break done;
        }
        if Instant::now() >= deadline {
            kill_group(&mut child);
            bail!("the command did not finish by its deadline; it was killed");
        }
        std::thread::sleep(Duration::from_millis(10));
    };
    let collect = |rx: &mpsc::Receiver<std::io::Result<Vec<u8>>>| -> Result<Vec<u8>> {
        rx.recv_timeout(deadline.saturating_duration_since(Instant::now()))
            .context("the command's pipes stayed open past its deadline")?
            .context("reading the command's output")
    };
    let (out, err) = (collect(&stdout), collect(&stderr));
    let collected = match (too_much(), out, err) {
        (Some(why), _, _) => Err(anyhow::anyhow!(why)),
        (None, Ok(stdout), Ok(stderr)) => Ok(Output { status, stdout, stderr }),
        (None, Err(e), _) | (None, _, Err(e)) => Err(e),
    };
    if collected.is_err() {
        kill_group(&mut child);
    }
    collected
}

/// Runs an alert command for its exit status alone: `input` on its standard input, its output discarded, its process
/// group killed if it has not exited by `deadline` (an error). A command that exits 0 has delivered, even if it leaves
/// a child of its own running (a background `curl`, say); that child is not killed.
pub fn run_for_status(mut command: Command, input: &[u8], deadline: Instant) -> Result<ExitStatus> {
    command.stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::null());
    own_group(&mut command);
    let mut child = command.spawn().context("starting the command")?;
    if let Some(mut pipe) = child.stdin.take() {
        let bytes = input.to_owned();
        std::thread::spawn(move || {
            let _ = pipe.write_all(&bytes);
        });
    }
    loop {
        if let Some(status) = child.try_wait().context("waiting for the command")? {
            return Ok(status);
        }
        if Instant::now() >= deadline {
            kill_group(&mut child);
            bail!("the command did not exit by its deadline; it was killed");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn marker(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("ferrata-attest-child-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let f = dir.join(name);
        let _ = std::fs::remove_file(&f);
        f
    }

    fn in_s(s: u64) -> Instant {
        Instant::now() + Duration::from_secs(s)
    }

    /// Output under the bounds is read whole, on both pipes at once; more is an error at once, and the command's whole
    /// process group is killed (the background subshell would write its marker a second later).
    #[test]
    fn output_past_the_bound_kills_the_command_and_its_group() {
        let out = run_bounded(shell("head -c 300000 /dev/zero; head -c 200000 /dev/zero >&2", &[]), None, in_s(10), 1 << 20).unwrap();
        assert_eq!((out.stdout.len(), out.stderr.len()), (300_000, 200_000));
        let late = marker("over-bound");
        let started = Instant::now();
        let cmd = format!("(sleep 1; printf finished > {}) & head -c 50000000 /dev/zero; wait", late.display());
        let e = run_bounded(shell(&cmd, &[]), None, in_s(20), 1 << 20).expect_err("50 MB against a 1 MiB bound");
        assert!(format!("{e:#}").contains("more than 1048576 bytes to its standard output"), "{e:#}");
        assert!(started.elapsed() < Duration::from_secs(3), "not killed at once: {:?}", started.elapsed());
        std::thread::sleep(Duration::from_millis(1500));
        assert!(!late.exists(), "a process of the command's group outlived it");
    }

    /// A command that does not finish (or whose descendant keeps its pipe) is killed at its deadline with its group.
    #[test]
    fn a_hanging_command_is_killed_at_its_deadline_with_its_group() {
        let late = marker("hanging");
        let started = Instant::now();
        let cmd = format!("(sleep 2; printf finished > {}) & sleep 30", late.display());
        let e = run_bounded(shell(&cmd, &[]), None, Instant::now() + Duration::from_millis(300), MAX_STDOUT).unwrap_err();
        assert!(format!("{e:#}").contains("deadline"), "{e:#}");
        let e = run_for_status(shell("sleep 30", &[]), b"x", Instant::now() + Duration::from_millis(300)).unwrap_err();
        assert!(format!("{e:#}").contains("deadline"), "{e:#}");
        assert!(started.elapsed() < Duration::from_secs(2), "{:?}", started.elapsed());
        std::thread::sleep(Duration::from_millis(2500));
        assert!(!late.exists(), "a process of the command's group outlived it");
    }

    /// An operator's command sees the kept variables and those passed by name, not the rest of the monitor's
    /// environment (sentinel names and values, set in this test process only).
    #[test]
    fn an_operators_command_gets_only_the_kept_and_passed_variables() {
        std::env::set_var("FERRATA_ATTEST_TEST_SENTINEL", "sentinel-value-not-a-secret");
        std::env::set_var("FERRATA_ATTEST_TEST_PASSED", "passed-value");
        let probe = "printf '%s|%s|%s' \"${FERRATA_ATTEST_TEST_SENTINEL-unset}\" \"${FERRATA_ATTEST_TEST_PASSED-unset}\" \"${PATH:+path}\"";
        let out = run_bounded(shell(probe, &["FERRATA_ATTEST_TEST_PASSED".into()]), None, in_s(10), MAX_STDOUT).unwrap();
        assert_eq!(String::from_utf8_lossy(&out.stdout), "unset|passed-value|path");
        let got = marker("pager-got");
        let status = run_for_status(shell(&format!("cat > {}; (sleep 5) & exit 0", got.display()), &[]), b"the alert line", in_s(3)).unwrap();
        assert!(status.success(), "a pager that exited 0 delivered, its child left running");
        assert_eq!(std::fs::read_to_string(&got).unwrap(), "the alert line");
    }
}
