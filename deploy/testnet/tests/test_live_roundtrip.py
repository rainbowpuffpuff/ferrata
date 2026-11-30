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
  pass; stores at or below it, a store without its result, one stage only, or `done:` lines in a log do not.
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


def bash(script, env=None, timeout=60):
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=timeout,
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

print(f"{'FAILED ' + str(len(FAILED)) if FAILED else 'all passed'}")
sys.exit(1 if FAILED else 0)
