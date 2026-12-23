//! The relayer's own checkpoint prover (RFP-022 U.1, R.06), prototype, unaudited.
//!
//! A `checkpoint-input` job ([`crate::relayer::Job::CheckpointInput`]) carries what the collector wrote: the input of
//! the vault's checkpoint program and the journal the rule gives for it natively. The daemon proves it with RISC Zero's
//! `r0vm` as a child process of its own, so that no other program of ours is needed beside the relayer, as the binary or
//! as `ferrata_relayer_module`. A proof takes minutes to an hour; the daemon's rounds go on meanwhile (releases, root
//! imports, fees), and the job stays in the inbox, deferred ("in flight").
//!
//! - **One proof at a time.** A second job waits for the first one's end.
//! - **Nothing left running.** The proof ends with the daemon (its stop, the module's unload), and when its job leaves the
//!   inbox: refused meanwhile (another checkpoint was finalised), or taken out by the operator.
//! - **Nothing proven twice.** The receipt is kept in `<state>/prove/<first 8 bytes of SHA-256(input)>/receipt.bin` once it
//!   verifies, until the candidate is on the vault; a daemon that starts again uses it. A daemon that was killed cannot
//!   stop its r0vm: that process holds a lock (the file `<state>/prove/lock` is its standard input), so the next daemon
//!   sees it, waits for it, and takes its receipt.
//! - **Only what the vault takes.** The program's image id is held to the vault's `checkpointImageId` at the start; the
//!   receipt must be succinct, of that image, and carry the job's journal. A dev-mode (fake) receipt never passes, whatever
//!   `RISC0_DEV_MODE` says; r0vm runs without that variable.

use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{Read as _, Seek as _, SeekFrom, Write as _};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::Instant;

use anyhow::{anyhow, ensure, Context as _, Result};
use risc0_zkvm::{Digest, InnerReceipt, Receipt, VerifierContext};

/// Failed proofs of one input after which its job is refused (counted since the daemon's start).
pub const MAX_FAILURES: u32 = 3;

/// The checkpoint program a relayer proves with, and the r0vm that runs it.
#[derive(Clone, Debug)]
pub struct Program {
    /// The program's RISC Zero binary (`--checkpoint-program`), an absolute path.
    pub elf: PathBuf,
    /// Its image id, computed from the file.
    pub image: [u8; 32],
    /// `--r0vm`.
    pub r0vm: PathBuf,
    /// What `r0vm --version` answered.
    pub version: String,
    /// `--prove-threads` (`None`: r0vm's own choice, every core).
    pub threads: Option<usize>,
    /// `--prove-nice`.
    pub nice: u8,
}

impl Program {
    /// Reads the program and asks r0vm its version: a missing file, a file that is no RISC Zero program or an r0vm that
    /// does not run stops the relayer at its start, not at its first checkpoint.
    pub fn load(elf: &Path, r0vm: &Path, threads: Option<usize>, nice: u8) -> Result<Self> {
        let bytes = fs::read(elf).with_context(|| format!("--checkpoint-program {}", elf.display()))?;
        let image = risc0_zkvm::compute_image_id(&bytes)
            .map_err(|e| anyhow!("--checkpoint-program {}: not a RISC Zero program: {e}", elf.display()))?;
        let out = Command::new(r0vm)
            .arg("--version")
            .stdin(Stdio::null())
            .output()
            .with_context(|| format!("--r0vm {}: it does not run", r0vm.display()))?;
        ensure!(out.status.success(), "--r0vm {}: `--version` ended with {}", r0vm.display(), out.status);
        Ok(Self {
            elf: fs::canonicalize(elf)?,
            image: image.into(),
            r0vm: r0vm.to_path_buf(),
            version: String::from_utf8_lossy(&out.stdout).trim().to_string(),
            threads,
            nice,
        })
    }
}

/// What one look at a job's proof found.
#[derive(Debug)]
pub enum Step {
    /// Not there yet: why ("in flight: ...", which defers the job to the next round).
    InFlight(String),
    /// The proof, checked. `secs`: how long it took; `None` when it was kept from an earlier start.
    Proven { receipt: Box<Receipt>, secs: Option<f64> },
}

struct Running {
    key: String,
    job: String,
    child: Child,
    since: Instant,
}

/// The prover of one daemon: its program, its folder `<state>/prove`, the proof in progress.
pub struct Prover {
    program: Program,
    root: PathBuf,
    running: Option<Running>,
    failures: BTreeMap<String, u32>,
}

/// The folder name of an input: the first 8 bytes of its SHA-256.
fn key_of(input: &[u8]) -> String {
    hex::encode(&ferrata_bridge_core::sha256(input)[..8])
}

impl Prover {
    pub fn new(program: Program, state: &Path) -> Result<Self> {
        let root = fs::canonicalize(state)?.join("prove");
        fs::create_dir_all(&root)?;
        Ok(Self { program, root, running: None, failures: BTreeMap::new() })
    }

    pub fn program(&self) -> &Program {
        &self.program
    }

    /// The job whose proof is in progress, and for how many seconds.
    pub fn proving(&self) -> Option<(&str, u64)> {
        self.running.as_ref().map(|r| (r.job.as_str(), r.since.elapsed().as_secs()))
    }

    /// The proof of `input`, whose journal must be `journal`, for the inbox job `job`: started when nothing else is being
    /// proven, looked at when it is in progress, given when it is there.
    pub fn step(&mut self, input: &[u8], journal: &[u8], job: &str) -> Result<Step> {
        let key = key_of(input);
        let dir = self.root.join(&key);
        let (kept, part) = (dir.join("receipt.bin"), dir.join("receipt.part"));
        if kept.exists() {
            match self.read(&kept) {
                Ok(receipt) => return given(receipt, journal, None),
                // Damaged since it was checked: proven again.
                Err(_) => fs::remove_file(&kept)?,
            }
        }
        if let Some(r) = self.running.as_mut() {
            if r.key != key {
                return Ok(Step::InFlight(format!("in flight: waits for the proof of {}", r.job)));
            }
            let Some(status) = r.child.try_wait().context("looking at r0vm")? else {
                return Ok(Step::InFlight(format!("in flight: proving for {} s", r.since.elapsed().as_secs())));
            };
            let secs = r.since.elapsed().as_secs_f64();
            self.running = None;
            let outcome =
                if status.success() { self.read(&part) } else { Err(anyhow!("r0vm ended with {status}")) };
            return match outcome {
                Ok(receipt) => {
                    fs::rename(&part, &kept)?;
                    given(receipt, journal, Some(secs))
                }
                Err(e) => self.failed(&key, &e),
            };
        }
        fs::create_dir_all(&dir)?;
        let mut lock =
            File::options().create(true).truncate(false).read(true).write(true).open(self.root.join("lock"))?;
        if lock.try_lock().is_err() {
            let mut who = String::new();
            let _ = lock.read_to_string(&mut who);
            return Ok(Step::InFlight(format!(
                "in flight: r0vm of an earlier start of this relayer still runs ({}); its receipt is taken when it ends",
                who.trim()
            )));
        }
        // The proof of a daemon that was killed: its r0vm ended without it.
        if part.exists() {
            match self.read(&part) {
                Ok(receipt) => {
                    fs::rename(&part, &kept)?;
                    return given(receipt, journal, None);
                }
                Err(_) => fs::remove_file(&part)?,
            }
        }
        let child = self.start(&dir, input, &lock)?;
        // For whoever finds the lock held: which process, and which job. The lock itself stays with r0vm, whose standard
        // input the file is.
        lock.set_len(0)?;
        lock.seek(SeekFrom::Start(0))?;
        write!(lock, "process {}, job {job}, {key}", child.id())?;
        self.running = Some(Running { key, job: job.to_string(), child, since: Instant::now() });
        Ok(Step::InFlight("in flight: proving, just started".into()))
    }

    /// r0vm on `input`, its receipt to `<dir>/receipt.part`, what it prints to `<dir>/r0vm.log`.
    fn start(&self, dir: &Path, input: &[u8], lock: &File) -> Result<Child> {
        // The program reads a little-endian u32 length, then the bytes (checkpoint/host's `env_for`).
        let len = u32::try_from(input.len()).map_err(|_| anyhow!("refused: the input has {} bytes", input.len()))?;
        let stdin = dir.join("input.bin");
        fs::write(&stdin, [len.to_le_bytes().as_slice(), input].concat())?;
        // r0vm's temporary files in the state directory, not in a /tmp that may be memory; what a killed one left goes.
        let tmp = dir.join("tmp");
        if tmp.exists() {
            fs::remove_dir_all(&tmp)?;
        }
        fs::create_dir(&tmp)?;
        let log = File::create(dir.join("r0vm.log"))?;
        let p = &self.program;
        let mut cmd = if p.nice > 0 {
            let mut c = Command::new("nice");
            c.arg("-n").arg(p.nice.to_string()).arg(&p.r0vm);
            c
        } else {
            Command::new(&p.r0vm)
        };
        cmd.arg("--elf").arg(&p.elf).arg("--initial-input").arg(&stdin);
        cmd.arg("--receipt").arg(dir.join("receipt.part")).args(["--receipt-kind", "succinct"]);
        cmd.current_dir(dir).env("TMPDIR", &tmp).env_remove("RISC0_DEV_MODE");
        if let Some(n) = p.threads {
            cmd.env("RAYON_NUM_THREADS", n.to_string());
        }
        cmd.stdin(Stdio::from(lock.try_clone()?)).stdout(Stdio::from(log.try_clone()?)).stderr(Stdio::from(log));
        cmd.spawn().with_context(|| format!("starting {}", p.r0vm.display()))
    }

    /// A receipt file, checked: succinct and of the vault's checkpoint program.
    fn read(&self, path: &Path) -> Result<Receipt> {
        let receipt: Receipt = bincode::deserialize(&fs::read(path)?).context("r0vm's receipt does not decode")?;
        ensure!(matches!(receipt.inner, InnerReceipt::Succinct(_)), "r0vm's receipt is not a succinct one");
        receipt
            .verify_with_context(&VerifierContext::default().with_dev_mode(false), Digest::from(self.program.image))
            .map_err(|e| anyhow!("r0vm's receipt does not verify: {e}"))?;
        Ok(receipt)
    }

    /// A proof that failed: tried again in the next round, the job refused after [`MAX_FAILURES`]. The reasons name r0vm's
    /// output, never quote it: the daemon tells a refusal from a delay by words ([`crate::relayer::temporary`]).
    fn failed(&mut self, key: &str, e: &anyhow::Error) -> Result<Step> {
        let n = self.failures.entry(key.to_string()).or_insert(0);
        *n += 1;
        let log = format!("prove/{key}/r0vm.log in the state directory");
        ensure!(*n < MAX_FAILURES, "refused: the checkpoint's proof failed {n} times (r0vm's output: {log})");
        Ok(Step::InFlight(format!(
            "in flight: the proof failed ({n} of {MAX_FAILURES}: {e:#}; r0vm's output: {log}) and is started again"
        )))
    }

    /// Ends the proof in progress, if there is one: the job it was for.
    pub fn stop(&mut self) -> Option<String> {
        let mut r = self.running.take()?;
        let _ = r.child.kill();
        let _ = r.child.wait();
        Some(r.job)
    }

    /// Ends the proof in progress when its job is no longer in `inbox`.
    pub fn stop_without_job(&mut self, inbox: &Path) -> Option<String> {
        let gone = self.running.as_ref().is_some_and(|r| !inbox.join(&r.job).exists());
        if gone {
            self.stop()
        } else {
            None
        }
    }

    /// The candidate of `input` is on the vault: its folder (the input, the receipt, r0vm's output) goes.
    pub fn forget(&mut self, input: &[u8]) {
        let key = key_of(input);
        self.failures.remove(&key);
        if self.running.as_ref().is_none_or(|r| r.key != key) {
            let _ = fs::remove_dir_all(self.root.join(key));
        }
    }
}

impl Drop for Prover {
    fn drop(&mut self) {
        self.stop();
    }
}

/// A checked receipt as the job's proof: its journal must be the one the job names. The program gives one journal per
/// input, so another one is the job's fault, and final.
fn given(receipt: Receipt, journal: &[u8], secs: Option<f64>) -> Result<Step> {
    ensure!(receipt.journal.bytes == journal, "refused: the program's journal for this input is not the job's");
    Ok(Step::Proven { receipt: Box::new(receipt), secs })
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::relayer::temporary;
    use risc0_zkvm::sha::Digestible as _;
    use risc0_zkvm::FakeReceipt;
    use std::time::Duration;

    const INPUT: &[u8] = b"a checkpoint's input";

    /// A recorded real succinct receipt of the RISC Zero release this build verifies: for LEZ v0.4.x (3.1.0) the first
    /// checkpoint candidate of the public testnet's return leg (EVIDENCE row 336), for the release candidates (3.0.5)
    /// the release of `bridge/artifacts/eth`. Its bytes as r0vm writes them, its image id, its journal.
    fn recorded() -> (Vec<u8>, [u8; 32], Vec<u8>) {
        let file = if cfg!(feature = "lez-040") {
            "testdata/testnet041-candidate-1.receipt.bin"
        } else {
            "../bridge/artifacts/eth/receipt-succinct.bin"
        };
        let bytes = fs::read(Path::new(env!("CARGO_MANIFEST_DIR")).join(file)).unwrap();
        let receipt: Receipt = bincode::deserialize(&bytes).unwrap();
        let image = receipt.claim().unwrap().value().unwrap().pre.digest().into();
        (bytes, image, receipt.journal.bytes)
    }

    /// A stand-in for r0vm in a folder of its own: it notes each start and what it was given, waits while `hold` exists,
    /// fails while `fail` exists, and writes the file `receipt` where it was told to.
    pub(crate) struct Stub {
        dir: PathBuf,
        program: Program,
        journal: Vec<u8>,
    }

    impl Stub {
        pub(crate) fn new(name: &str) -> Self {
            let dir = std::env::temp_dir().join(format!("ferrata-prover-{}-{name}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            for d in ["state", "inbox"] {
                fs::create_dir_all(dir.join(d)).unwrap();
            }
            let (bytes, image, journal) = recorded();
            fs::write(dir.join("receipt"), bytes).unwrap();
            let text = format!(
                "#!/bin/sh\nD='{}'\necho \"$*\" >> \"$D/starts\"\necho $$ > \"$D/pid\"\n\
                 echo \"${{RISC0_DEV_MODE-unset}} $RAYON_NUM_THREADS $(nice)\" > \"$D/env\"\n\
                 while [ $# -gt 0 ]; do [ \"$1\" = --receipt ] && out=$2; shift; done\n\
                 while [ -e \"$D/hold\" ]; do sleep 0.05; done\n\
                 if [ -e \"$D/fail\" ]; then echo 'the guest panicked: connection timed out' >&2; exit 101; fi\n\
                 cp \"$D/receipt\" \"$out\"\n",
                dir.display()
            );
            fs::write(dir.join("r0vm.sh"), text).unwrap();
            // Copied by another process: a file this one has just written cannot always be run at once ("text file busy",
            // while another test's fork still holds it open).
            let made = Command::new("sh")
                .arg("-c")
                .arg("cp r0vm.sh r0vm && chmod 755 r0vm")
                .current_dir(&dir)
                .status()
                .unwrap();
            assert!(made.success());
            let program = Program {
                elf: dir.join("program.bin"),
                image,
                r0vm: dir.join("r0vm"),
                version: "stub".into(),
                threads: Some(3),
                nice: 1,
            };
            Self { dir, program, journal }
        }

        pub(crate) fn prover(&self) -> Prover {
            Prover::new(self.program.clone(), &self.dir.join("state")).unwrap()
        }

        fn flag(&self, name: &str, on: bool) {
            let f = self.dir.join(name);
            if on {
                fs::write(f, "").unwrap();
            } else {
                let _ = fs::remove_file(f);
            }
        }

        fn read(&self, name: &str) -> String {
            fs::read_to_string(self.dir.join(name)).unwrap_or_default()
        }

        fn starts(&self) -> usize {
            self.read("starts").lines().count()
        }

        /// Waits until the stand-in's `n`th start is noted: its process id.
        fn started(&self, n: usize) -> String {
            for _ in 0..200 {
                if self.starts() == n && !self.read("env").is_empty() {
                    return self.read("pid").trim().to_string();
                }
                std::thread::sleep(Duration::from_millis(50));
            }
            panic!("the stand-in did not start {n} times: {:?}", self.read("starts"));
        }
    }

    impl Drop for Stub {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.dir);
        }
    }

    fn alive(pid: &str) -> bool {
        let ps = Command::new("ps").args(["-o", "stat=", "-p", pid]).output().unwrap();
        let stat = String::from_utf8_lossy(&ps.stdout).trim().to_string();
        !stat.is_empty() && !stat.starts_with('Z')
    }

    fn why(step: Result<Step>) -> String {
        match step.unwrap() {
            Step::InFlight(why) => {
                assert!(temporary(&why), "a proof in progress must defer its job: {why}");
                why
            }
            Step::Proven { .. } => panic!("proven already"),
        }
    }

    /// Looks once a "round" until the proof is there (or the job's refusal comes).
    fn rounds(p: &mut Prover, input: &[u8], journal: &[u8]) -> Result<(Box<Receipt>, Option<f64>)> {
        for _ in 0..400 {
            match p.step(input, journal, "a.json")? {
                Step::Proven { receipt, secs } => return Ok((receipt, secs)),
                Step::InFlight(why) => assert!(temporary(&why), "{why}"),
            }
            std::thread::sleep(Duration::from_millis(25));
        }
        panic!("no proof");
    }

    #[test]
    fn a_proof_runs_beside_the_rounds_and_is_kept_until_it_is_used() {
        let s = Stub::new("runs");
        let mut p = s.prover();
        s.flag("hold", true);
        assert!(why(p.step(INPUT, &s.journal, "a.json")).contains("just started"));
        s.started(1);
        assert!(why(p.step(INPUT, &s.journal, "a.json")).contains("proving for"));
        assert_eq!(p.proving().unwrap().0, "a.json");
        // One proof at a time.
        assert!(why(p.step(b"another input", &s.journal, "b.json")).contains("waits for the proof of a.json"));
        // What r0vm was given: the program, the input behind its length, a succinct receipt; no dev mode, the threads and
        // the nice value asked for.
        let dir = s.dir.join("state/prove").join(key_of(INPUT));
        let input = fs::read(dir.join("input.bin")).unwrap();
        assert_eq!((&input[..4], &input[4..]), (&(INPUT.len() as u32).to_le_bytes()[..], INPUT));
        let given = s.read("starts");
        for x in ["--elf", "program.bin", "--initial-input", "input.bin", "--receipt-kind succinct"] {
            assert!(given.contains(x), "{given}");
        }
        let env = s.read("env");
        let env: Vec<&str> = env.split_whitespace().collect();
        assert_eq!(&env[..2], ["unset", "3"]);
        assert!(env[2].parse::<i32>().unwrap() >= 1, "{env:?}");
        s.flag("hold", false);
        let (receipt, secs) = rounds(&mut p, INPUT, &s.journal).unwrap();
        assert_eq!(receipt.journal.bytes, s.journal);
        assert!(secs.is_some() && p.proving().is_none());
        // Kept: neither this daemon's next round nor another start proves it again.
        assert!(rounds(&mut p, INPUT, &s.journal).unwrap().1.is_none());
        drop(p);
        let mut p = s.prover();
        assert!(rounds(&mut p, INPUT, &s.journal).unwrap().1.is_none());
        assert_eq!(s.starts(), 1);
        // The candidate is on the vault: nothing of it stays.
        p.forget(INPUT);
        assert!(!dir.exists());
    }

    #[test]
    fn a_proof_ends_with_its_job_and_with_its_relayer() {
        let s = Stub::new("ends");
        let (mut p, inbox) = (s.prover(), s.dir.join("inbox"));
        s.flag("hold", true);
        fs::write(inbox.join("a.json"), "{}").unwrap();
        why(p.step(INPUT, &s.journal, "a.json"));
        let first = s.started(1);
        assert_eq!(p.stop_without_job(&inbox), None);
        assert!(alive(&first), "its job is in the inbox");
        fs::remove_file(inbox.join("a.json")).unwrap();
        assert_eq!(p.stop_without_job(&inbox).as_deref(), Some("a.json"));
        assert!(!alive(&first) && p.proving().is_none(), "its job left the inbox");
        // The stand-in's own child (`sleep`) holds the lock a moment longer than the stand-in: the next rounds see it.
        let started = (0..100).any(|_| {
            std::thread::sleep(Duration::from_millis(50));
            why(p.step(INPUT, &s.journal, "a.json")).contains("just started")
        });
        assert!(started, "nothing is left of the first proof");
        let second = s.started(2);
        assert!(alive(&second));
        drop(p);
        assert!(!alive(&second), "the relayer ended");
    }

    #[test]
    fn the_r0vm_of_a_killed_relayer_is_waited_for_not_doubled() {
        let s = Stub::new("killed");
        let mut p = s.prover();
        s.flag("hold", true);
        why(p.step(INPUT, &s.journal, "a.json"));
        let pid = s.started(1);
        // Killed: nothing of the daemon runs any more, not its clean-up either.
        std::mem::forget(p);
        let mut p = s.prover();
        for (input, job) in [(INPUT, "a.json"), (b"another input", "b.json")] {
            let w = why(p.step(input, &s.journal, job));
            assert!(w.contains("an earlier start") && w.contains(&format!("process {pid}, job a.json")), "{w}");
        }
        s.flag("hold", false);
        let (_, secs) = rounds(&mut p, INPUT, &s.journal).unwrap();
        assert_eq!((secs, s.starts()), (None, 1), "its receipt is taken, and nothing proven twice");
    }

    #[test]
    fn a_failing_proof_is_tried_three_times_then_its_job_is_refused() {
        let s = Stub::new("fails");
        let mut p = s.prover();
        s.flag("fail", true);
        let e = rounds(&mut p, INPUT, &s.journal).unwrap_err().to_string();
        assert!(e.starts_with("refused: the checkpoint's proof failed 3 times"), "{e}");
        assert!(!temporary(&e), "final, whatever words r0vm printed: {e}");
        assert_eq!(s.starts(), 3);
        // Once it works again, one failure is not the end.
        let (mut p, mut seen) = (s.prover(), false);
        why(p.step(INPUT, &s.journal, "a.json"));
        for _ in 0..200 {
            let w = why(p.step(INPUT, &s.journal, "a.json"));
            if w.contains("the proof failed (1 of 3") {
                seen = true;
                break;
            }
            std::thread::sleep(Duration::from_millis(25));
        }
        assert!(seen);
        s.flag("fail", false);
        rounds(&mut p, INPUT, &s.journal).unwrap();
    }

    #[test]
    fn only_a_receipt_of_the_vaults_program_for_this_input_counts() {
        // Another program's receipt.
        let mut s = Stub::new("image");
        s.program.image = [7; 32];
        let e = rounds(&mut s.prover(), INPUT, &s.journal).unwrap_err().to_string();
        assert!(e.contains("failed 3 times"), "{e}");
        // A dev-mode receipt of the right claim: refused in a process that runs in dev mode too.
        let s = Stub::new("fake");
        let real: Receipt = bincode::deserialize(&fs::read(s.dir.join("receipt")).unwrap()).unwrap();
        let claim = real.claim().unwrap().value().unwrap();
        let fake = Receipt::new(InnerReceipt::Fake(FakeReceipt::new(claim)), s.journal.clone());
        fs::write(s.dir.join("receipt"), bincode::serialize(&fake).unwrap()).unwrap();
        let e = rounds(&mut s.prover(), INPUT, &s.journal).unwrap_err().to_string();
        assert!(e.contains("failed 3 times"), "{e}");
        // The right program, another journal than the job names: final at once, now and from the kept receipt.
        let s = Stub::new("journal");
        let (mut p, mut other) = (s.prover(), s.journal.clone());
        other[40] ^= 1;
        for _ in 0..2 {
            let e = rounds(&mut p, INPUT, &other).unwrap_err().to_string();
            assert!(e.contains("journal for this input is not the job's") && !temporary(&e), "{e}");
        }
        assert_eq!(s.starts(), 1);
        // A kept receipt damaged on the disk is not used: proven again.
        let kept = s.dir.join("state/prove").join(key_of(INPUT)).join("receipt.bin");
        let mut bytes = fs::read(&kept).unwrap();
        let at = bytes.len() / 2;
        bytes[at] ^= 0x10;
        fs::write(&kept, bytes).unwrap();
        assert!(rounds(&mut p, INPUT, &s.journal).unwrap().1.is_some());
        assert_eq!(s.starts(), 2);
    }

    #[test]
    fn a_program_that_cannot_be_used_stops_the_start() {
        let s = Stub::new("load");
        let no = |elf: &Path, r0vm: &Path| Program::load(elf, r0vm, None, 0).unwrap_err().to_string();
        assert!(no(&s.dir.join("absent.bin"), &s.program.r0vm).contains("absent.bin"));
        fs::write(s.dir.join("text.bin"), "not a program").unwrap();
        assert!(no(&s.dir.join("text.bin"), &s.program.r0vm).contains("not a RISC Zero program"));
    }
}
