#!/usr/bin/env python3
"""deploy/testnet/V040-LIVE-ROUNDTRIP.md's own shell, taken from the runbook's text and run here (nothing is sent):
- every `sh` block parses (bash -n);
- burn_plan_ok (§2.6) on recorded private burn plans (e2e/runs/seqnet-cli-1/user/12-burn-dry-run.txt,
  e2e/runs/seqnet-gasdrop-5/user/10-burn-dry-run.txt): passes with their recipient and bridge program, and stops on
  another recipient, another amount, a public holder, another program or a recipient that is not an address;
- §2.4's wait for a timer run under way (the host command as the runbook writes it, with a stand-in systemctl): it waits
  while the oneshot service is `activating` and goes on at `inactive` or `failed`;
- §2.0's read of the running relayer's ceiling from its process environment (a stand-in relayer process): the value
  set, the built-in default when none is, and a relayer that is not running;
- §2.4's gate on the importer's stores (a stand-in lez-import directory): stores past the deposit's leaf with results
  pass; stores at or below it, a store without its result, one stage only, or `done:` lines in a log do not;
- §2.8's hand-over of the private release input, the block run with stand-in ferrata, aws and deploy.sh: the input
  goes to the bucket as a file; no command line (the host command included) carries its bytes; the host command names
  the object and its SHA-256 and parses;
- the bounded waits on empty input (a second reviewer, round 2 L-7), with stand-in cast, curl, date and sleep:
  wait_lez with no hash stops at once and otherwise ends by the clock; §2.2 with no B, §2.7 with no state and §2.8
  with a failed read stop without polling;
- §2.8's wait for the release job after a requeue (round 2 L-8), the host command on a scratch relayer tree: an old
  refusal in the log is not taken for the outcome; it waits for the job's file and prints the new line (from the log
  or the one rotated before it); the transaction is read from the Release event for NOUT.
Run: python3 -I deploy/testnet/tests/test_live_roundtrip.py"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUNBOOK = (HERE.parent / "V040-LIVE-ROUNDTRIP.md").read_text()
FAILED = []
# Two recorded private burn plans: the file, its recipient, the bridge program it names.
PLANS = [
    ("e2e/runs/seqnet-cli-1/user/12-burn-dry-run.txt", "0xa0151f0C0b1785fE1687d168a6E824eEb2591dAf",
     "0x8face982c2b7368a23541e8b00f94f163fafd3f47f7ab624db2899255144e68d"),
    ("e2e/runs/seqnet-gasdrop-5/user/10-burn-dry-run.txt", "0x2229441f35243c59534C01514Cb9288De7bcFafd",
     "0x8face982c2b7368a23541e8b00f94f163fafd3f47f7ab624db2899255144e68d"),
]


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def function(name):
    """The runbook's shell function `name`: from its `name() {` line to the first line that is `}`."""
    lines = RUNBOOK.splitlines()
    start = next((i for i, x in enumerate(lines) if x.startswith(f"{name}() {{")), None)
    if start is None:
        return ""
    end = next(i for i in range(start, len(lines)) if lines[i] == "}")
    return "\n".join(lines[start:end + 1]) + "\n"


def remote(prefix):
    """The host command of the runbook's line `"$D" sh '<prefix>...'`: its third word as the shell reads the line (a
    workstation variable spliced in, '"$X"', stays as the text $X)."""
    import shlex
    for line in RUNBOOK.splitlines():
        if line.startswith(f'"$D" sh \'{prefix}'):
            return shlex.split(line, comments=True)[2]
    return ""


SYSTEMCTL_STUB = """#!/usr/bin/env bash
# A stand-in systemctl: the import service is `activating` for the first $BUSY state queries, then $AFTER.
n=$(( $(cat "$STATE" 2>/dev/null || echo 0) )); 
case "$1" in
  stop|start) echo "$*" >> "$LOG"; exit 0 ;;
  show|is-active) n=$((n + 1)); echo "$n" > "$STATE"; [ "$n" -le "$BUSY" ] && st=activating || st="$AFTER"
    echo "$1 $st" >> "$LOG"
    if [ "$1" = show ]; then echo "$st"; exit 0; fi
    [ "$2" = --quiet ] || echo "$st"; [ "$st" = active ] && exit 0 || exit 3 ;;
esac
"""


SCRATCH = ROOT / ".scratch"


def bash(script, env=None, timeout=60):
    """The script in a scratch directory of its own (blocks write files such as finalized.json into the directory they
    run in), with the environment given."""
    SCRATCH.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-cwd-", dir=SCRATCH) as cwd:
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=timeout, cwd=cwd,
                           env={**os.environ, **(env or {})})
    return r.returncode, r.stdout + r.stderr


blocks = re.findall(r"^```sh\n(.*?)^```$", RUNBOOK, re.M | re.S)
bad = []
for i, b in enumerate(blocks):
    r = subprocess.run(["bash", "-n"], input=b, capture_output=True, text=True)
    if r.returncode:
        bad.append(f"block {i}: {r.stderr.strip()[:200]}")
check(f"every sh block of the runbook parses ({len(blocks)} blocks)", blocks and not bad, "; ".join(bad))

ok_fn = function("burn_plan_ok")
check("the runbook defines burn_plan_ok and §2.6 calls it on the plan",
      bool(ok_fn) and 'burn_plan_ok burn-plan.txt "$RECIPIENT"' in RUNBOOK)
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-", dir=HERE) as d:
    d = pathlib.Path(d)

    def plan_ok(plan, recipient, program):
        return bash(ok_fn + 'burn_plan_ok "$PLAN" "$RCPT"',
                    {"FERRATA_BRIDGE_ACCOUNT": program, "PLAN": str(plan), "RCPT": recipient})

    for rel, recipient, program in PLANS:
        plan = ROOT / rel
        rc, out = plan_ok(plan, recipient, program)
        check(f"{rel}: the recorded plan passes with its recipient and program", rc == 0 and "burn meant" in out, out)
        rc, out = plan_ok(plan, recipient.lower(), program.upper().replace("0X", "0x"))
        check(f"{rel}: also with the recipient in lower case and the program in upper case", rc == 0, out)
        rc, out = plan_ok(plan, "0x" + "ab" * 20, program)
        check(f"{rel}: another recipient stops", rc == 1 and "STOP" in out, out)
        rc, out = plan_ok(plan, recipient, "0x" + "cd" * 32)
        check(f"{rel}: another bridge program stops", rc == 1 and "STOP" in out, out)
        rc, out = plan_ok(plan, recipient, program[2:])
        check(f"{rel}: the program without 0x (as the CLI takes it) passes", rc == 0 and "burn meant" in out, out)
        for label, bad_recipient in (("empty", ""), ("the runbook's placeholder", "0x..."), ("too short", recipient[:-2])):
            rc, out = plan_ok(plan, bad_recipient, program)
            check(f"{rel}: a recipient that is not an address ({label}) stops", rc == 1 and "STOP" in out, out)
        text = plan.read_text()
        amount = "0.001 ETH (1000000000000000 base units, 18 decimals)"
        check(f"{rel}: the recorded plan prints the amount with its base units", f"  amount       {amount} from your private account /0" in text)
        for label, old, new in (
            ("another amount", amount, "0.01 ETH (10000000000000000 base units, 18 decimals)"),
            ("another token", "0.001 ETH (1000000000000000 base units, 18 decimals)", "0.001 TST (1000000000000000 base units, 18 decimals)"),
            ("a public holder", "from your private account /0", "from your public account /0 (0x" + "8a" * 32 + ")"),
            ("signed in public, not proven", "proven locally by LEZ's wallet", "signed by the holder"),
        ):
            mutated = d / "plan.txt"
            mutated.write_text(text.replace(old, new))
            rc, out = plan_ok(mutated, recipient, program)
            check(f"{rel}: {label} stops", text.count(old) >= 1 and rc == 1 and "STOP" in out, out)

# §2.4, by hand: the wait for a timer run under way. A oneshot service is `activating` while it runs (is-active exits 3
# then, as for a stopped unit): the wait must go on until `inactive` or `failed`, not stop at once.
cmd = remote("systemctl stop ferrata-bridge-import.timer;")
check("§2.4's host command that stops the timer and waits for its run is in the runbook", bool(cmd))
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-", dir=HERE) as d:
    d = pathlib.Path(d)
    (d / "bin").mkdir()
    (d / "bin" / "systemctl").write_text(SYSTEMCTL_STUB)
    (d / "bin" / "systemctl").chmod(0o755)
    (d / "bin" / "sleep").write_text("#!/bin/sh\nexit 0\n")
    (d / "bin" / "sleep").chmod(0o755)
    for busy, after, want in ((3, "inactive", "inactive"), (2, "failed", "failed"), (0, "inactive", "inactive"),
                              (500, "inactive", "activating")):
        for f in ("state", "log"):
            (d / f).unlink(missing_ok=True)
        env = {"PATH": f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}", "STATE": str(d / "state"),
               "LOG": str(d / "log"), "BUSY": str(busy), "AFTER": after}
        rc, out = bash(cmd, env)
        queries = sum(1 for x in (d / "log").read_text().splitlines() if x.startswith(("show", "is-active")))
        check(f"a run under way for {busy} queries then {after}: the wait ends at {want} after {min(busy + 1, 70)} queries",
              f"import service: {want}" in out and queries == min(busy + 1, 70), f"{out.strip()} ({queries} queries)")

# §2.0: the running relayer's ceiling, read from its process's environment (a second reviewer, round 2 L-2: not from a
# log that rotates). A stand-in relayer is a sleeping process with or without FERRATA_MAX_GAS; systemctl names its pid.
cmd = remote("P=$(systemctl show -p MainPID --value ferrata-bridge-relayer);")
check("§2.0's host command that reads the relayer's ceiling from its process is in the runbook",
      bool(cmd) and "/proc/$P/environ" in cmd)
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-", dir=HERE) as d:
    d = pathlib.Path(d)
    (d / "bin").mkdir()
    (d / "bin" / "systemctl").write_text('#!/bin/sh\n[ "$1 $2 $3 $4" = "show -p MainPID --value" ] && echo "$FAKE_PID"\n')
    (d / "bin" / "systemctl").chmod(0o755)
    path = f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}"
    for label, extra, want in (("set by the unit", {"FERRATA_MAX_GAS": "1400000"}, "FERRATA_MAX_GAS=1400000"),
                               ("set by bridge.env over it", {"FERRATA_MAX_GAS": "1350000", "FERRATA_VAULT": "0x19"},
                                "FERRATA_MAX_GAS=1350000"),
                               ("not set", {}, "no FERRATA_MAX_GAS: the built-in 1000000")):
        env = {k: v for k, v in os.environ.items() if k != "FERRATA_MAX_GAS"}
        relayer = subprocess.Popen(["sleep", "30"], env={**env, **extra})
        try:
            rc, out = bash(cmd, {"PATH": path, "FAKE_PID": str(relayer.pid)})
        finally:
            relayer.kill()
            relayer.wait()
        check(f"the relayer's ceiling {label}: {want}", out.strip() == want, out)
    rc, out = bash(cmd, {"PATH": path, "FAKE_PID": "0"})
    check("no relayer running (MainPID 0): says so", out.strip() == "the relayer is not running", out)

# §2.4: the gate reads the importer's stores (a second reviewer, round 2 L-4: not the log, which keeps rc3's `done:`
# lines after the redeploy and rotates). The host command as written, its store directory moved into a scratch tree.
cmd = remote("S=/var/lib/ferrata/bridge/lez-import;")
check("§2.4's host command that waits for the importer's stores is in the runbook", bool(cmd) and "$LEAF" in cmd)
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-", dir=HERE) as d:
    d = pathlib.Path(d)
    (d / "bin").mkdir()
    (d / "bin" / "sleep").write_text("#!/bin/sh\nexit 0\n")
    (d / "bin" / "sleep").chmod(0o755)
    st = d / "lez-import"
    moved = cmd.replace("S=/var/lib/ferrata/bridge/lez-import;", f"S={st};", 1)

    def store(stage, n, result=True):
        t = st / f"{stage}-n{n}" / "tx" / stage
        t.mkdir(parents=True, exist_ok=True)
        if result:
            (t / "00.result.json").write_text('{\n  "hash": "' + f"{n:02x}" * 32 + '",\n  "status": "applied"\n}\n')

    for label, stores, log, want in (
        ("both stages past the leaf", [("bridge-import", 4), ("bridge-fees", 4)], "", "imported: root to leaf count 4, fees to 4"),
        ("the newest of several", [("bridge-import", 1), ("bridge-import", 5), ("bridge-fees", 2), ("bridge-fees", 5)], "",
         "imported: root to leaf count 5, fees to 5"),
        ("stores at or below the leaf (an older deposit's)", [("bridge-import", 3), ("bridge-fees", 3)], "", "STOP"),
        ("the root only", [("bridge-import", 4)], "", "STOP"),
        ("a store without its result", [("bridge-import", 4), ("bridge-fees", 4, False)], "", "STOP"),
        ("no store, rc3's done: lines in a log", [], "done: bridge-import at leaf count 9 (store x)\ndone: bridge-fees at leaf count 9 (store y)\n", "STOP"),
    ):
        import shutil
        shutil.rmtree(st, ignore_errors=True)
        st.mkdir()
        for args in stores:
            store(*args)
        (d / "bridge-import.log").write_text(log)
        rc, out = bash(moved, {"PATH": f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}", "LEAF": "3"})
        ok = out.startswith(want) if want != "STOP" else out.startswith("STOP: no import past leaf 3")
        if want.startswith("imported"):
            ok = ok and out.count('"status": "applied"') == 2
        check(f"§2.4 gate, {label}: {want}", ok, out[:300])

# §2.8: the private input moves as a file through the bucket (a second reviewer, round 2 L-5: as base64 inside the host
# command it sat in three workstation processes' arguments and in the account's command history).
block = next((b for b in blocks if 'K="hotfix/release-v040-1-' in b), "")
check("§2.8's block that hands the release input to the host is in the runbook", bool(block))
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-", dir=HERE) as d:
    d = pathlib.Path(d)
    (d / "bin").mkdir()
    secret = os.urandom(1500)
    (d / "input.bin").write_bytes(secret)
    stubs = {
        # `ferrata release ... --input-out release.input`: the input and its journal file, and a plan naming NOut
        "ferrata": f"cp {d / 'input.bin'} release.input; printf '{{\\n  \"kind\": \"release\",\\n  \"journal\": \"ab\"\\n}}' > release.json; "
                   "echo '  NOut         0x" + "11" * 32 + "'",
        "aws": f'echo "aws $*" >> {d / "argv.log"}; case "$1 $2" in "cloudformation describe-stacks") echo test-bucket ;; '
               f'"s3 cp") mkdir -p {d / "bucket"} && cp "$4" {d / "bucket"}/"$(basename "$5")" ;; '
               '"s3api list-object-versions") case "$*" in *length*) printf "0\\t0\\n" ;; '
               '*Versions*) printf "k/release.input\\tv1\\nk/release.json\\tv2\\n" ;; '
               '*DeleteMarkers*) printf "k/release.input\\tm1\\n" ;; *) echo None ;; esac ;; esac',
        "deploy-sh": f'echo "deploy.sh $*" >> {d / "argv.log"}; printf "%s" "$2" > {d / "host-command.sh"}',
    }
    for name, body in stubs.items():
        (d / "bin" / name).write_text("#!/usr/bin/env bash\n" + body + "\n")
        (d / "bin" / name).chmod(0o755)
    work = d / "work"
    work.mkdir()
    env = {"PATH": f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}", "D": str(d / "bin" / "deploy-sh"), "BURN_I": "0"}
    r = subprocess.run(["bash", "-c", "umask 077; " + block], cwd=work, capture_output=True, text=True, timeout=60,
                       env={**os.environ, **env})
    host = (d / "host-command.sh").read_text() if (d / "host-command.sh").exists() else ""
    argv = (d / "argv.log").read_text() if (d / "argv.log").exists() else ""
    import base64
    import hashlib
    forms = [base64.b64encode(secret).decode()[:40], secret.hex()[:40]]
    check("§2.8: the input reached the bucket as a file, byte for byte",
          (d / "bucket" / "release.input").exists() and (d / "bucket" / "release.input").read_bytes() == secret, r.stdout + r.stderr)
    check("§2.8: no command line carries the input's bytes (base64 or hex), the host command included",
          bool(host) and not any(f in host or f in argv for f in forms), host[:200])
    check("§2.8: the host command names the object under a random key and the input's SHA-256, and parses",
          re.search(r"s3://test-bucket/hotfix/release-v040-1-[0-9a-f]{32}/release\.input", host) is not None
          and hashlib.sha256(secret).hexdigest() in host
          and subprocess.run(["bash", "-n"], input=host, capture_output=True, text=True).returncode == 0, host[:300])
    check("§2.8: the host copy is removed on every exit (a trap set before the first fetch)",
          "trap 'rm -f $d/release.input' EXIT" in host
          and host.index("trap 'rm -f $d/release.input' EXIT") < host.index("aws s3 cp"), host[:300])
    deletes = re.findall(r"s3api delete-object --bucket test-bucket --key (\S+) --version-id (\S+)", argv)
    check("§2.8: one delete per version and delete marker listed, and the last read says 0 0",
          sorted(deletes) == [("k/release.input", "m1"), ("k/release.input", "v1"), ("k/release.json", "v2")]
          and argv.count("s3api list-object-versions") == 3 and "0\t0" in r.stdout, argv[-400:] + r.stdout[-200:])

# The bounded waits on empty or failed input stop at once instead of polling to their bound.
CAST_STUB = """#!/usr/bin/env bash
echo "cast $*" >> "$LOG"
case "$1 $2" in
  "keccak "*) echo 0x$(printf 'aa%.0s' $(seq 32)) ;;
  "block finalized") echo "${CAST_FINALIZED:-0}" ;;
  "block latest") echo "${CAST_TS:-0}" ;;
  "logs "*) echo "[]" ;;
  "receipt "*) echo '{"status":"0x1"}' ;;
  "call "*) case "$*" in
      *checkpoints*) [ -n "$CAST_FIN_AT" ] && for v in a b c 1 0 false false 0 false "$CAST_FIN_AT" 0x01; do echo "$v"; done ;;
      *releaseDelayFor*) [ -n "$CAST_DELAY" ] && echo "$CAST_DELAY [1.2e2]" ;;
      *revokeWindow*) [ -n "$CAST_WINDOW" ] && echo "$CAST_WINDOW [8.64e4]" ;;
      *finalState*) echo "${CAST_FINAL:-0x00}" ;;
    esac ;;
esac
"""
CURL_STUB = """#!/usr/bin/env bash
echo "curl" >> "$LOG"; echo "$CURL_ANSWER"
"""
DATE_STUB = """#!/usr/bin/env bash
n=$(( $(cat "$CLOCK" 2>/dev/null || echo 0) + 600 )); echo "$n" > "$CLOCK"; echo "$n"
"""
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-", dir=HERE) as d:
    d = pathlib.Path(d)
    (d / "bin").mkdir()
    for name, body in (("cast", CAST_STUB), ("curl", CURL_STUB), ("date", DATE_STUB), ("sleep", "#!/bin/sh\nexit 0\n")):
        (d / "bin" / name).write_text(body)
        (d / "bin" / name).chmod(0o755)
    path = f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}"

    def run_with(script, **env):
        for f in ("log", "clock"):
            (d / f).unlink(missing_ok=True)
        rc, out = bash(script, {"PATH": path, "LOG": str(d / "log"), "CLOCK": str(d / "clock"), **env})
        lines = (d / "log").read_text().splitlines() if (d / "log").exists() else []
        return rc, out, lines

    helpers = function("lez_receipt") + function("wait_lez")
    rc, out, log = run_with(helpers + 'cd "$WORK"; wait_lez "" claim', WORK=str(d))
    check("wait_lez with no hash: STOP at once, nothing asked", rc == 1 and "no transaction hash" in out and not log, out)
    rc, out, log = run_with(helpers + 'cd "$WORK"; wait_lez ab claim', WORK=str(d), CURL_ANSWER='{"result": null}')
    check("wait_lez with no receipt: STOP when the clock passes 30 minutes (a few asks, not 90)",
          rc == 1 and "STOP: claim not applied" in out and 1 <= log.count("curl") <= 4, f"{out} {log}")
    rc, out, log = run_with(helpers + 'cd "$WORK"; wait_lez ab claim', WORK=str(d), CURL_ANSWER='{"result": {"success": true}}')
    check("wait_lez with a successful receipt: applied", rc == 0 and "claim applied" in out, out)
    rc, out, log = run_with(helpers + 'cd "$WORK"; wait_lez ab claim', WORK=str(d), CURL_ANSWER='{"result": {"success": false}}')
    check("wait_lez with a failed receipt: STOP", rc == 1 and "STOP: claim not applied" in out, out)

    def section_block(heading, needle):
        part = RUNBOOK.split(heading, 1)[1]
        return next((b for b in re.findall(r"^```sh\n(.*?)^```$", part, re.M | re.S) if needle in b), "")

    b22 = section_block("### 2.2 ", "cast block finalized")
    rc, out, log = run_with(b22, B="")
    check("§2.2 with no B: STOP, Sepolia not polled", "STOP: B is not a block number" in out and not log, f"{out} {log}")
    rc, out, log = run_with(b22, B="100", CAST_FINALIZED="150")
    check("§2.2 with B and a later finalized head: finalized", "block 100 finalized" in out and len(log) == 1, f"{out} {log}")

    b27 = section_block("### 2.7 ", "CandidateSubmitted")
    rc, out, log = run_with(b27, B="100", NEW_STATE="", VAULT="0x" + "19" * 20)
    polls = [x for x in log if x.startswith(("cast call", "cast logs"))]
    check("§2.7 with no state: STOP, no candidate or finality poll", "STOP: checkpoint-request.txt names no state_digest" in out
          and len(polls) <= 1, f"{out[:300]} {polls[:5]}")

    rc, out, log = run_with(b27, B="", NEW_STATE="0x" + "22" * 32, VAULT="0x" + "19" * 20)
    polls = [x for x in log if x.startswith(("cast call", "cast logs"))]
    check("§2.7 with no B (a new shell): STOP, no candidate or finality poll", "STOP: B () is not the deposit's block" in out
          and not polls, f"{out[:300]} {polls[:5]}")

    b28 = section_block("### 2.8 ", "FIN_AT=")
    rc, out, log = run_with(b28, IDX="0", VAULT="0x" + "19" * 20, CAST_DELAY="120", CAST_WINDOW="86400")
    check("§2.8 with a failed read (no finalizedAt): STOP, the clock not polled", "STOP: a read failed" in out
          and not any(x.startswith("cast block latest") for x in log), f"{out} {log}")
    rc, out, log = run_with(b28, IDX="0", VAULT="0x" + "19" * 20, CAST_FIN_AT="1000", CAST_DELAY="86400",
                            CAST_WINDOW="86400", CAST_TS="99999999")
    check("§2.8 with the three reads: opens at finalizedAt + delay + 1 (delay = window), read once",
          "open at Ethereum time 87401" in out and sum(x.startswith("cast block latest") for x in log) == 1, f"{out} {log}")

# §2.8: after a requeue the old job-refused line is still in the log; the wait must look for the job's file instead.
cmd = remote("J=release-v040-1;")
check("§2.8's host command that waits for the release job is in the runbook", bool(cmd))
with tempfile.TemporaryDirectory(prefix="test-live-roundtrip-", dir=HERE) as d:
    d = pathlib.Path(d)
    rel, prov, logf = d / "relayer-state", d / "prover-requests", d / "bridge-relayer.log"
    moved = (cmd.replace("R=/var/lib/ferrata/bridge/relayer/state;", f"R={rel};", 1)
                .replace("P=/var/lib/ferrata/bridge/prover/requests;", f"P={prov};", 1)
                .replace("L=/var/log/ferrata/bridge-relayer.log;", f"L={logf};", 1))
    (d / "bin").mkdir()
    # The relayer, as seen from the wait: on the second sleep of 60 s it settles the job (OUTCOME), file then line.
    (d / "bin" / "sleep").write_text("""#!/usr/bin/env bash
[ "$1" = 60 ] || exit 0
n=$(( $(cat "$COUNT" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$COUNT"
if [ "$n" = 2 ] && [ -n "$OUTCOME" ]; then
  mkdir -p "$REL/$OUTCOME"; echo '{}' > "$REL/$OUTCOME/release-v040-1.json"
  if [ "$OUTCOME" = done ]; then
    echo "{\\"event\\":\\"job-done\\",\\"job\\":\\"release-v040-1.json\\",\\"result\\":{\\"tx\\":\\"0x$(printf '77%.0s' $(seq 32))\\"},\\"t\\":9}" >> "$LOGF"
  else
    echo "{\\"event\\":\\"job-refused\\",\\"job\\":\\"release-v040-1.json\\",\\"reason\\":\\"refused: the second time\\",\\"t\\":9}" >> "$LOGF"
  fi
fi
""")
    (d / "bin" / "sleep").chmod(0o755)
    old_refusal = '{"event":"job-refused","job":"release-v040-1.json","reason":"refused: gas ceiling exceeded: estimate 990000 needs padded limit 1307000, above --max-gas 1300000","t":1}\n'
    for label, outcome, event, rotated, want in (
        ("after a requeue, done", "done", "done", False, '"event":"job-done"'),
        ("after a requeue, refused again", "refused", "refused", False, '"reason":"refused: the second time"'),
        ("the old line rotated away, done", "done", "done", True, '"event":"job-done"'),
    ):
        import shutil
        for x in (rel, prov):
            shutil.rmtree(x, ignore_errors=True)
            x.mkdir()
        (rel / "inbox").mkdir()
        (rel / "inbox" / "release-v040-1.json").write_text("{}")   # the requeued job
        (d / "count").unlink(missing_ok=True)
        if rotated:
            pathlib.Path(str(logf) + ".1").write_text(old_refusal)
            logf.write_text("")
        else:
            pathlib.Path(str(logf) + ".1").unlink(missing_ok=True)
            logf.write_text(old_refusal)
        rc, out = bash(moved, {"PATH": f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}", "COUNT": str(d / "count"),
                               "OUTCOME": outcome, "OUTCOME_EVENT": event, "REL": str(rel), "LOGF": str(logf)})
        waited = int((d / "count").read_text()) if (d / "count").exists() else 0
        last = out.strip().splitlines()[-1] if out.strip() else ""
        found = out.strip().splitlines()[0] if out.strip() else ""
        check(f"§2.8 wait, {label}: waits for the job's file ({waited} sleeps), names it, prints the new line",
              waited == 2 and found.endswith(f"{outcome}/release-v040-1.json") and want in last and "gas ceiling" not in last,
              out[-400:])
    # The transaction from the chain: the Release event for NOUT (a stand-in cast answers the topic query).
    block = next((b for b in blocks if 'TR="$(cast keccak' in b), "")
    tail = "\n".join(x for x in block.splitlines() if not x.startswith('"$D"'))
    (d / "bin" / "cast").write_text("""#!/usr/bin/env bash
case "$1" in
  keccak) echo 0xtopic ;;
  logs) case "$*" in *"0xtopic $NOUT_WANT"*) echo '[{"transactionHash": "0xabc1"}]' ;; *) echo '[]' ;; esac ;;
esac
""")
    (d / "bin" / "cast").chmod(0o755)
    env = {"PATH": f"{d / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}", "NOUT_WANT": "0x11", "B": "1", "VAULT": "0x19"}
    rc, out = bash(tail, {**env, "NOUT": "0x11"})
    check("§2.8: RELEASE_TX from the vault's Release event for NOUT", "release 0xabc1" in out, out)
    rc, out = bash(tail, {**env, "NOUT": ""})
    check("§2.8: no NOUT, no poll: STOP", "STOP: no Release event" in out, out)



# Both runbooks set D to an absolute path in the clone: §2.0 moves into the run's own directory before any "$D" (a final
# review, Low-3: with D relative every host command failed there).
for name, text in (("V040-LIVE-ROUNDTRIP.md", RUNBOOK), ("V040-REDEPLOY.md", (HERE.parent / "V040-REDEPLOY.md").read_text())):
    check(f"{name}: D is the clone's absolute path to deploy.sh",
          'D="$(git rev-parse --show-toplevel)/deploy/testnet/deploy.sh"' in text and "D=deploy/testnet/deploy.sh" not in text)
part = RUNBOOK.split("### 2.4 ", 1)[1]
b24 = next((b for b in re.findall(r"^```sh\n(.*?)^```$", part, re.M | re.S) if "lez-import" in b), "")
first = b24.splitlines()[0] if b24 else ""
for label, leaf in (("empty", ""), ("with cast's gloss", "12345 [1.234e4]")):
    rc, out = bash(first, {"LEAF": leaf})
    check(f"§2.4 with LEAF {label}: STOP before the host wait", "STOP: LEAF" in out, out)
rc, out = bash(first, {"LEAF": "7"})
check("§2.4 with a numeric LEAF: no STOP", "STOP" not in out, out)

print(f"{'FAILED ' + str(len(FAILED)) if FAILED else 'all passed'}")
sys.exit(1 if FAILED else 0)
