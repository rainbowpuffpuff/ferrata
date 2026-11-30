#!/usr/bin/env python3
"""ferrata-bridge-lez-import's lock: one run at a time (a second reviewer of V040-LIVE-ROUNDTRIP.md, M3: the importer
timer's service and a run by hand removed and rebuilt the same lez-import/try-<slot> directory, and two sends of one
root under the operator's key collide). With a stand-in day-one tool and fetch.py (nothing is signed or sent):
- the lock free: the run goes through its steps (follower, target, fetch, sign) and leaves the lock free;
- the lock held by another process: --wait 0 (the timer's) does nothing and exits 0; --wait 2 waits, then exits 1;
- the race itself: while one run is in its sign step, a second run (--wait 0) leaves that run's try directory alone and
  calls nothing; a third (--wait 30) starts its first step only after the first run has ended;
- the send step (a second reviewer, round 2 L-6: no run above reached it): a run whose sign succeeds and whose send
  takes a while holds the lock through the send and the move of its store to bridge-import-n<N>; a --wait 0 run then
  does nothing, and a --wait 30 run starts only after the send and the move.
Run: python3 -I deploy/testnet/tests/test_lez_import.py (Linux: flock(1); not as root, which takes the host's paths)"""
import fcntl
import os
import pathlib
import pwd
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRIPT = HERE.parent / "host" / "bin" / "ferrata-bridge-lez-import"
FAILED = []

DAY1_STUB = """#!/usr/bin/env bash
# A stand-in ferrata-day1: logs each call; sign marks the store it was given, waits, then finds nothing to import, or
# (STUB_SIGN_OK=1) signs: the stage's record with leaf count 5; a send to a store (the import's, not the follower's)
# waits STUB_SEND_SLEEP s and logs its end.
cmd="$1"; shift; store=""; stage=""; prev=""
for a in "$@"; do [ "$prev" = --store ] && store="$a"; [ "$prev" = --stage ] && stage="$a"; prev="$a"; done
echo "${STUB_NAME:-?} $cmd" >> "$STUB_LOG"
case "$cmd" in
  send) [ -n "$store" ] || exit 0
        echo "${STUB_NAME:-?} send-store" >> "$STUB_LOG"; sleep "${STUB_SEND_SLEEP:-0}"
        echo "${STUB_NAME:-?} send-done" >> "$STUB_LOG"; exit 0 ;;
  target) echo '{"slot": 7, "block_hash": "0xab"}' ;;
  sign) touch "$store/marker-${STUB_NAME:-?}"; sleep "${STUB_SIGN_SLEEP:-0}"
        if [ "${STUB_SIGN_OK:-0}" = 1 ]; then
          mkdir -p "$store/tx/$stage" && echo '{"info": {"leaf_count": 5}}' > "$store/tx/$stage/stage.json"; echo signed; exit 0
        fi
        echo "nothing to import (leaf count 0)"; exit 1 ;;
  *) exit 3 ;;
esac
"""


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


if os.getuid() == 0 or not shutil.which("flock"):
    print("skip: needs flock(1) and a user other than root (as root the script takes the host's own paths)")
    sys.exit(0)

(ROOT / ".scratch").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix="test-lez-import-", dir=ROOT / ".scratch") as d:
    d = pathlib.Path(d)
    bridge, st, log = d / "bridge", d / "bridge" / "lez-import", d / "calls.log"
    bridge.mkdir()
    (bridge / "config.json").write_text('{"vault": "0x' + "19" * 20 + '"}')
    day1 = d / "ferrata-day1"
    day1.write_text(DAY1_STUB)
    day1.chmod(0o755)
    fetch = d / "fetch.py"
    fetch.write_text("raise SystemExit(0)\n")
    env = {**os.environ, "FERRATA_BRIDGE_DIR": str(bridge), "FERRATA_DAY1": str(day1), "FERRATA_FETCH_PY": str(fetch),
           "FERRATA_IMPORT_TEST_USER": pwd.getpwuid(os.getuid()).pw_name, "STUB_LOG": str(log),
           "PYTHONDONTWRITEBYTECODE": "1"}

    def calls():
        return log.read_text().split("\n")[:-1] if log.exists() else []

    def run(*args, name="?", sleep=0, background=False, sign_ok=False, send_sleep=0):
        e = {**env, "STUB_NAME": name, "STUB_SIGN_SLEEP": str(sleep), "STUB_SIGN_OK": "1" if sign_ok else "0",
             "STUB_SEND_SLEEP": str(send_sleep)}
        cmd = ["bash", str(SCRIPT), *args]
        if background:
            return subprocess.Popen(cmd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        r = subprocess.run(cmd, env=e, capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def held():
        """Whether another process holds the lock (the directory, as the script locks it)."""
        fd = os.open(st, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True
        finally:
            os.close(fd)

    rc, out = run("--wait", "0", name="free")
    check("the lock free: the run goes through follower, target and sign, finds nothing to import, exits 0",
          rc == 0 and calls() == ["free send", "free target", "free sign"], f"rc {rc} {calls()} {out[-300:]}")
    check("the lock free: the run leaves its try directory removed and the lock free",
          not (st / "try-7").exists() and not held(), out[-200:])

    log.unlink(missing_ok=True)
    fd = os.open(st, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        rc, out = run("--wait", "0", name="timer")
        check("the lock held: --wait 0 (the timer's) does nothing and exits 0",
              rc == 0 and "nothing done" in out and calls() == [], f"rc {rc} {calls()} {out[-300:]}")
        t0 = time.monotonic()
        rc, out = run("--wait", "2", name="hand")
        waited = time.monotonic() - t0
        check("the lock held: --wait 2 waits about 2 s, does nothing and exits 1",
              rc == 1 and "nothing done" in out and calls() == [] and 1.5 < waited < 30, f"rc {rc} {waited:.1f} s {out[-300:]}")
    finally:
        os.close(fd)

    # The race: A is in its sign step (its marker in try-7) when B (the timer's) and C (by hand) start.
    log.unlink(missing_ok=True)
    a = run("--wait", "0", name="A", sleep=5, background=True)
    marker = st / "try-7" / "marker-A"
    deadline = time.monotonic() + 30
    while not marker.exists() and time.monotonic() < deadline and a.poll() is None:
        time.sleep(0.1)
    check("A reached its sign step (its marker is in try-7)", marker.exists(), str(calls()))
    rc, out = run("--wait", "0", name="B")
    check("B (--wait 0) while A runs: nothing done, exit 0, no step called", rc == 0 and "nothing done" in out
          and not any(c.startswith("B ") for c in calls()), f"rc {rc} {calls()} {out[-300:]}")
    check("B left A's try directory alone (A's marker still there, A still running)",
          marker.exists() and a.poll() is None, str(calls()))
    c = run("--wait", "30", name="C", background=True)
    a_out, _ = a.communicate(timeout=60)
    c_out, _ = c.communicate(timeout=90)
    seen = calls()
    first_c = next((i for i, x in enumerate(seen) if x.startswith("C ")), None)
    last_a = max((i for i, x in enumerate(seen) if x.startswith("A ")), default=None)
    check("A ended normally (nothing to import, exit 0)", a.returncode == 0, a_out[-300:])
    check("C (--wait 30) waited for the lock and called its first step only after A's last",
          c.returncode == 0 and "waiting for it" in c_out and first_c is not None and last_a is not None
          and first_c > last_a and seen[first_c] == "C send", f"rc {c.returncode} {seen} {c_out[-300:]}")
    check("after both: the lock is free", not held())

    # The send step: A signs and its send takes 4 s; the lock must cover the send and the store's move to its name.
    log.unlink(missing_ok=True)
    a = run("--send", "--wait", "0", name="A", sign_ok=True, send_sleep=4, background=True)
    deadline = time.monotonic() + 30
    while "A send-store" not in calls() and time.monotonic() < deadline and a.poll() is None:
        time.sleep(0.1)
    check("A signed and is in its send step", "A send-store" in calls(), str(calls()))
    rc, out = run("--send", "--wait", "0", name="B")
    check("B (--wait 0) during A's send: nothing done, exit 0, no step called", rc == 0 and "nothing done" in out
          and not any(c.startswith("B ") for c in calls()), f"rc {rc} {calls()} {out[-300:]}")
    c = run("--send", "--wait", "30", name="C", background=True)
    a_out, _ = a.communicate(timeout=60)
    c_out, _ = c.communicate(timeout=90)
    seen = calls()
    first_c = next((i for i, x in enumerate(seen) if x.startswith("C ")), None)
    check("A sent, and its store was moved to bridge-import-n5 (done: line)",
          a.returncode == 0 and "done: bridge-import at leaf count 5" in a_out
          and (st / "bridge-import-n5" / "tx" / "bridge-import" / "stage.json").exists(), a_out[-300:])
    check("C (--wait 30) started only after A's send had ended and its store was moved",
          c.returncode == 0 and "waiting for it" in c_out and first_c is not None and "A send-done" in seen
          and first_c > seen.index("A send-done"), f"rc {c.returncode} {seen} {c_out[-300:]}")
    check("after the sends: the lock is free", not held())

print(f"{'FAILED ' + str(len(FAILED)) if FAILED else 'all passed'}")
sys.exit(1 if FAILED else 0)
