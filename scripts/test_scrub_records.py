#!/usr/bin/env python3
"""scripts/scrub_records.py and the stage that uses it (checkpoint/attestor/zone-bridge.sh records), without a run.

  A  the helper: every text file at any depth (logs/, net/, zone/) is scrubbed by the rules in order; a binary file
     and the file modes are left alone; nothing that names a home directory or an agent's folder is left;
  B  a path no rule maps (another home directory) refuses (exit 1) and the refusal names the file and line, not the
     path; so does one inside a .gz archive or a binary file, which are checked but never rewritten;
  C  --check-only rewrites nothing and refuses a dirty tree; --skip leaves a directory alone (a run's ignored work/);
  D  FERRATA_SCRUB_DENY (names kept outside the repository) refuses a text file, or an archive's text member, that
     holds one (binary files are not searched for these short names);
  E  zone-bridge.sh records on a run directory holding this machine's paths where the second review found one
     (net/proxy.log: pubnet.py's traceback) and where forge and the box scripts write them (logs/, logs/deploy/,
     zone/): exit 0 and none left anywhere in the run, read by this test, not by the tool; a path the stage cannot
     map makes it exit 1;
  F  what review-integ9d's L10 found let through: a home directory with no slash after it, a symbolic link's target,
     a tar member's name, link target and owner, and the contents of .xz, .bz2 and .zip files; and what the clients'
     round-1 review found: a process's own path (/proc/PID/fd/N, a browser's TMPDIR), while /proc/cpuinfo and the
     written-out /proc/<pid>/fd/<n> pass.

Run from anywhere; scratch goes to $TMPDIR (set it to a directory of yours). E writes e2e/runs/scrub-records-test/
and removes it.
"""
import bz2
import gzip
import io
import json
import lzma
import os
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "scripts", "scrub_records.py")
STAGE = os.path.join(REPO, "checkpoint", "attestor", "zone-bridge.sh")
SCRUB = runpy.run_path(TOOL)
FAILED = []


def check(name, cond, detail=""):
    print(("ok - " if cond else "FAILED - ") + name + ("" if cond else f": {detail}"))
    if not cond:
        FAILED.append(name)


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode())
    os.chmod(path, mode)


def read(path):
    with open(path, "rb") as f:
        return f.read()


def tool(*args, env=None):
    return subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True,
                          env={**os.environ, **(env or {})})


def nested_json_string(value, depth, slash_escape):
    for _ in range(depth):
        value = json.dumps(value).replace("/", slash_escape)
    return value + "\n"


def leftovers(root, needles):
    """Files under root (archives opened) holding any of the byte strings."""
    out = []
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            data = read(p)
            if p.endswith(".gz"):
                data += gzip.decompress(data)
            if any(n in data for n in needles):
                out.append(os.path.relpath(p, root))
    return out


def case_helper(tmp):
    home = "/home/alice"; spike = f"{home}/work/spike"; repo = f"{spike}/ferrata-wt-demo"
    t = f"{spike}/tmp/zone-bridge"; w = f"{t}/work/run-a"
    rules = ["--map", f"{w}/=work/", "--map", f"{t}/=tmp/", "--map", f"{repo}/=", "--scratch", f"{spike}/tmp=tmp/",
             "--map", f"{spike}/=spike/", "--map", f"{home}/=~/"]
    run = os.path.join(tmp, "run-a")
    write(f"{run}/net/proxy.log", f'  File "{repo}/scripts/pubnet.py", line 1323, in do_POST\n')
    write(f"{run}/logs/deploy/deploy-1.log", f"Transactions saved to: {repo}/vault/broadcast/Deploy.s.sol/1/run-latest.json\n")
    write(f"{run}/zone/attestor-0/attest.log", f"signed {w}/att-0/rounds/96.json\n", mode=0o640)
    write(f"{run}/logs/box-session.log", f"harness tables: 55 rows from {spike}/tmp/agent-7/rc3/tree/lez/results\n")
    write(f"{run}/logs/forge.log", f"compiler {home}/.svm/0.8.26/solc and {spike}/upstream/lez-v0.4.0-rc1/x\n")
    binary = b"\x00\x01receipt" + b"\xff" * 16
    write(f"{run}/checkpoint/receipts/receipt.bin", binary)
    r = tool(run, *rules)
    check("A: exit 0 when every path is mapped", r.returncode == 0, r.stdout + r.stderr)
    check("A: net/proxy.log (the review's file) scrubbed",
          read(f"{run}/net/proxy.log") == b'  File "scripts/pubnet.py", line 1323, in do_POST\n', read(f"{run}/net/proxy.log"))
    check("A: forge's path relative to the repository",
          read(f"{run}/logs/deploy/deploy-1.log") == b"Transactions saved to: vault/broadcast/Deploy.s.sol/1/run-latest.json\n")
    check("A: the stage's work directory, nested", read(f"{run}/zone/attestor-0/attest.log") == b"signed work/att-0/rounds/96.json\n")
    check("A: an agent's scratch folder becomes tmp/",
          read(f"{run}/logs/box-session.log") == b"harness tables: 55 rows from tmp/rc3/tree/lez/results\n")
    check("A: spike/ and the home directory last",
          read(f"{run}/logs/forge.log") == b"compiler ~/.svm/0.8.26/solc and spike/upstream/lez-v0.4.0-rc1/x\n")
    check("A: a binary file is left alone", read(f"{run}/checkpoint/receipts/receipt.bin") == binary)
    check("A: a file's mode is kept", os.stat(f"{run}/zone/attestor-0/attest.log").st_mode & 0o777 == 0o640)
    check("A: nothing left", leftovers(run, [b"/home/", b"ferrata-wt-", b"spike/tmp/"]) == [])
    check("A: no temporary file left", not any(f.startswith(".scrub-") for _, _, fs in os.walk(run) for f in fs))

    write(f"{run}/net/proxy.log", "  File \"/home/bob/elsewhere/pubnet.py\", line 9\n")
    r = tool(run, *rules)
    check("B: a path no rule maps refuses", r.returncode == 1, r.stdout + r.stderr)
    check("B: the refusal names the file and line", "net/proxy.log:1: a home directory" in r.stderr, r.stderr)
    check("B: the refusal does not repeat the path", "/home/bob" not in r.stderr + r.stdout, r.stderr)
    write(f"{run}/net/proxy.log", "clean\n")
    write(f"{run}/zone/logs/seq-0.log.gz", gzip.compress(f"started from {repo}/lez\n".encode()))
    before = read(f"{run}/zone/logs/seq-0.log.gz")
    r = tool(run, *rules)
    check("B: a path inside a .gz refuses", r.returncode == 1 and "seq-0.log:1:" in r.stderr, r.stderr)
    check("B: an archive is never rewritten", read(f"{run}/zone/logs/seq-0.log.gz") == before)
    os.unlink(f"{run}/zone/logs/seq-0.log.gz")
    dirty = b"\x00ELF" + f"{repo}/guest/src/main.rs".encode() + b"\x00"
    write(f"{run}/checkpoint/guest.bin", dirty)
    r = tool(run, *rules)
    check("B: a path inside a binary file refuses, the file untouched",
          r.returncode == 1 and "checkpoint/guest.bin:1:" in r.stderr and read(f"{run}/checkpoint/guest.bin") == dirty, r.stderr)
    os.unlink(f"{run}/checkpoint/guest.bin")

    write(f"{run}/logs/late.log", f"{repo}/vault/out\n")
    r = tool("--check-only", run, *rules)
    check("C: --check-only refuses a dirty tree", r.returncode == 1, r.stdout + r.stderr)
    check("C: --check-only rewrites nothing", read(f"{run}/logs/late.log") == f"{repo}/vault/out\n".encode())
    write(f"{run}/work/checkpoint/input.json", f'{{"from": "{repo}/x"}}')
    r = tool("--skip", "work", run, *rules)
    check("C: --skip leaves work/ alone, the rest scrubbed", r.returncode == 0
          and read(f"{run}/work/checkpoint/input.json") == f'{{"from": "{repo}/x"}}'.encode()
          and read(f"{run}/logs/late.log") == b"vault/out\n", r.stdout + r.stderr)
    shutil.rmtree(f"{run}/work")

    write(f"{run}/logs/box.log", "profile examplews-1 used\n")
    r = tool(run, *rules, env={"FERRATA_SCRUB_DENY": r"\bexamplews-\d\b"})
    check("D: FERRATA_SCRUB_DENY refuses its names", r.returncode == 1 and "logs/box.log:1: a name in FERRATA_SCRUB_DENY" in r.stderr,
          r.stderr)
    r = tool(run, *rules, env={"FERRATA_SCRUB_DENY": ""})
    check("D: without it the same file passes", r.returncode == 0, r.stdout + r.stderr)
    write(f"{run}/zone/logs/box.log.gz", gzip.compress(b"profile examplews-2 used\n"))
    write(f"{run}/checkpoint/receipt-2.bin", b"\x00\x01examplews-3\x00")
    r = tool(run, *rules, env={"FERRATA_SCRUB_DENY": r"\bexamplews-\d\b"})
    check("D: a name inside an archive's text refuses; inside a binary file it does not (short names: text only)",
          r.returncode == 1 and "zone/logs/box.log:1: a name in FERRATA_SCRUB_DENY" in r.stderr
          and "receipt-2.bin" not in r.stderr, r.stderr)


def case_stage():
    name = "scrub-records-test"
    run = os.path.join(REPO, "e2e", "runs", name)
    spike = os.path.dirname(REPO); home = os.environ["HOME"]
    t = os.environ.get("ZB_TMP") or f"{spike}/tmp/zone-bridge"; w = f"{t}/work/{name}"
    shutil.rmtree(run, ignore_errors=True)
    try:
        write(f"{run}/net/proxy.log", f'  File "{REPO}/scripts/pubnet.py", line 1323, in do_POST\n')
        write(f"{run}/logs/deploy/deploy-11155111-B-1.log", f"Transactions saved to: {REPO}/vault/broadcast/Crown.s.sol/11155111/x.json\n")
        write(f"{run}/logs/box-verify.log", f'{{"program":"{spike}/tmp/some-agent/rc3/programs-rc3/checkpoint_b_0_3_5.bin"}}\n')
        write(f"{run}/zone/attestor-0/attest.log", f"round 3: {w}/att-0/rounds/96.json (cargo {home}/.cargo/bin)\n")
        write(f"{run}/work/checkpoint/input.json", f'{{"ignored scratch": "{w}"}}')
        env = {k: v for k, v in os.environ.items() if k != "FERRATA_SCRUB_DENY"}
        r = subprocess.run(["bash", STAGE, "records", run], capture_output=True, text=True, env=env, cwd=REPO)
        check("E: zone-bridge.sh records exits 0", r.returncode == 0, r.stdout + r.stderr)
        needles = [p.encode() for p in (REPO, spike, home)] + [b"ferrata-wt-", b"spike/tmp/", b"/home/"]
        left = [f for f in leftovers(run, needles) if not f.startswith("work/")]
        check("E: no path of this machine or agent's folder left in the run (net/ included)", left == [], left)
        check("E: net/proxy.log reads as the fixed tool writes it",
              read(f"{run}/net/proxy.log") == b'  File "scripts/pubnet.py", line 1323, in do_POST\n', read(f"{run}/net/proxy.log"))
        check("E: the ignored work/ is not touched", read(f"{run}/work/checkpoint/input.json") == f'{{"ignored scratch": "{w}"}}'.encode())
        write(f"{run}/net/proxy.log", '  File "/home/someone-else/x/pubnet.py", line 1\n')
        r = subprocess.run(["bash", STAGE, "records", run], capture_output=True, text=True, env=env, cwd=REPO)
        check("E: a path the stage cannot map: exit 1", r.returncode == 1 and "net/proxy.log:1: a home directory" in r.stderr,
              r.stdout + r.stderr)
        check("E: and the stage says so in its log", re.search(r"STOP: the records name this machine",
                                                                read(f"{run}/logs/zone-bridge.log").decode()) is not None)
    finally:
        shutil.rmtree(run, ignore_errors=True)


def case_paths_let_through(tmp):
    def refused(run, what, needle, env=None):
        r = tool("--check-only", run, env=env)
        check(f"F: {what} refuses", r.returncode == 1 and needle in r.stderr, r.stdout + r.stderr)
    run = os.path.join(tmp, "f-slashless")
    write(f"{run}/logs/env.log", "HOME=/home/bob\n")
    refused(run, "a home directory with no slash after it", "logs/env.log:1: a home directory")
    write(f"{run}/logs/env.log", "a/root/b and ./root-cause: not a home\n")
    r = tool("--check-only", run)
    check("F: a path segment named root inside another path does not", r.returncode == 0, r.stdout + r.stderr)
    run = os.path.join(tmp, "f-link")
    write(f"{run}/logs/a.log", "clean\n")
    os.symlink("/home/bob/work/x", f"{run}/logs/latest")
    refused(run, "a symbolic link whose target is a home directory", "logs/latest (a symbolic link's target): a home directory")
    for kind in ("name", "link target", "owner"):
        run = os.path.join(tmp, f"f-tar-{kind.replace(' ', '-')}")
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            info = tarfile.TarInfo("node/x.json" if kind != "name" else "home/bob/x.json")
            if kind == "name":
                info.name = "/home/bob/x.json"
            body = b"{}"
            info.size = len(body)
            if kind == "owner":
                info.uname = "somebody-private"
            if kind == "link target":
                link = tarfile.TarInfo("node/latest")
                link.type = tarfile.SYMTYPE
                link.linkname = "/home/bob/x.json"
                t.addfile(link)
            t.addfile(info, io.BytesIO(body))
        os.makedirs(f"{run}/zone", exist_ok=True)
        with open(f"{run}/zone/answers.tar", "wb") as f:
            f.write(buf.getvalue())
        env = dict(os.environ, FERRATA_SCRUB_DENY="somebody-private") if kind == "owner" else None
        refused(run, f"a tar member's {kind}", f"its {kind}", env=env)
    for ext, pack in ((".xz", lzma.compress), (".bz2", bz2.compress)):
        run = os.path.join(tmp, "f" + ext.replace(".", "-"))
        os.makedirs(f"{run}/logs", exist_ok=True)
        with open(f"{run}/logs/seq.log{ext}", "wb") as f:
            f.write(pack(b"started in /home/bob/run\n"))
        refused(run, f"a home directory inside a {ext} file", "seq.log:1: a home directory")
    run = os.path.join(tmp, "f-zip")
    os.makedirs(f"{run}/logs", exist_ok=True)
    with zipfile.ZipFile(f"{run}/logs/bundle.zip", "w") as z:
        z.writestr("inner.log", "cargo at /home/bob/.cargo/bin\n")
    refused(run, "a home directory inside a .zip file", "bundle.zip!inner.log:1: a home directory")
    run = os.path.join(tmp, "f-proc")
    write(f"{run}/page/record.json", '{\n "browser_tmp": {\n  "path": "/proc/3934125/fd/5"\n }\n}\n')
    refused(run, "a process's own path", "page/record.json:3: a process's path")
    for bare in ('{"browser_tmp": "/proc/3934125"}\n', "pid dir /proc/3934125\n", "at /proc/3934125.\n",
                 '{"p": "/proc//3934125/fd/5"}\n', '{"p": "/proc/./3934125/fd/5"}\n',
                 '{"p": "/proc/self/../3934125/fd/5"}\n', '{"p": "/proc/self/../../proc/3934125"}\n',
                 '{"p": "/proc/self/root/proc/3934125/fd/5"}\n', '{"p": "/proc/thread-self/root/proc//3934125"}\n',
                 "at /proc/self/root/proc/3934125.\n", "at /proc/self/root/proc/3934125: no such file\n",
                 "at /proc/self/../../proc/3934125.\n", "/proc/123/root\n",
                 "/proc/self/root" * 17 + "/proc/3934125\n", "/proc/self/root/../proc/1/status\n",
                 "/proc/thread-self/root/../../proc/3934125\n", "/proc/123/../cpuinfo\n", "/proc/123/..\n",
                 "/tmp/../proc/3934125/fd/5\n",
                 # review round 10: an escape, a NUL or punctuation right after the number (72da094c refused these)
                 '{"stderr": "error at /proc/3934125\\nnext"}\n', '{"msg": "{\\"p\\": \\"/proc/3934125\\"}"}\n',
                 '{"msg": "/proc/3934125\\tx"}\n', '"/proc/3934125\\u0022\n', "see /proc/3934125...\n",
                 "/proc/3934125|grep\n", "/proc/3934125=x\n", "/proc/3934125:12:3\n", "/proc/3934125!\n",
                 "/proc/3934125?x=1\n", "/proc/3934125#frag\n", "/proc/3934125\u2026\n",
                 # a path right after a JSON escape, or after a path that ends at one
                 '{"e": "a\\n/proc/3934125"}\n', '{"e": "x\\u000a/proc/3934125/fd/5"}\n',
                 '{"e": "/proc/self/root\\n/proc/3934125"}\n',
                 # review round 11: a letter outside ASCII after the number; dots and slashes written as JSON escapes
                 "/proc/3934125\u4e2d\n", '{"p": "/proc/self/\\u002e\\u002e/3934125"}\n', '{"p": "\\/proc\\/3934125"}\n',
                 '{"p": "/proc/\\u0033934125/fd/5"}\n'):
        write(f"{run}/page/record.json", bare)
        refused(run, f"a bare process path ({bare.strip()!r})", "page/record.json:1: a process's path")
    for home in ('{"e": "a\\n/home/alice/x"}\n', '{"e": "a\\u000a/Users/bob"}\n', '{"e": "x\\t/root"}\n',
                 # review round 12: a name written with JSON escapes (json.dumps' default for non-ASCII letters)
                 '{"p": "/home/\\u00e9mile/x"}\n', '{"p": "/Users/\\u5f20\\u4f1f/work"}\n', '{"p": "/home/\\u00e9mile"}\n',
                 # review round 13: a name starting with any other escape (JSON in JSON, a bytes repr, octal, \/)
                 '{"r": "{\\"cwd\\": \\"/home/\\\\u00e9mile/ferrata\\"}"}\n', "b'/home/\\xc3\\xa9mile/x\\n'\n",
                 '"/home/\\303\\251mile/x"\n', '{"p": "/home/\\/alice/x"}\n',
                 # every JSON escape decoded before matching: slashes all escaped, and a path start after \b
                 '{"p": "\\/home\\/alice"}\n', '{"p": "before\\b\\/home\\/alice"}\n',
                 # a JSON string inside a JSON string, its slashes escaped: decoded at each level (review round 1)
                 json.dumps({"m": json.dumps({"p": "/home/alice/x"}).replace("/", "\\/")}) + "\n",
                 json.dumps({"m": json.dumps({"p": "/home/alice"}).replace("/", "\\u002f")}) + "\n"):
        write(f"{run}/page/record.json", home)
        refused(run, f"a home directory after a JSON escape ({home.strip()!r})", "page/record.json:1: a home directory")
    depth_bound = SCRUB["JSON_DEPTH"]
    for depth in (3, 4, 5, depth_bound + 1):
        for spelling, escape in (("escaped slashes", r"\/"), ("Unicode-escaped slashes", r"\u002f")):
            nested = nested_json_string("/home/alice/x", depth, escape)
            write(f"{run}/page/record.json", nested)
            needle = "page/record.json:" if depth > depth_bound else "page/record.json:1: a home directory"
            refused(run, f"{spelling} inside {depth} nested JSON strings", needle)
    # Each wrapper's escaped slashes take one decoding: depth_bound + 1 wrappers need one level more than the bound.
    for spelling, escape, depth in (("escaped slashes", r"\/", depth_bound + 1),
                                    ("Unicode-escaped slashes", r"\u002f", depth_bound + 1)):
        nested = nested_json_string("/srv/empty", depth, escape)
        write(f"{run}/page/record.json", nested)
        refused(run, f"decoding past the depth bound with {spelling}", "depth bound")
    for spelling, escape in (("escaped slashes", r"\/"), ("Unicode-escaped slashes", r"\u002f")):
        nested = nested_json_string("/home/alice/x", 5, escape)
        write(f"{run}/page/nested.json.gz", gzip.compress(nested.encode()))
        refused(run, f"five nested JSON strings with {spelling} in a gzip archive", "nested.json:1: a home directory")
    os.remove(f"{run}/page/nested.json.gz")
    nested = nested_json_string("/srv/empty", depth_bound, r"\/")
    write(f"{run}/page/record.json", nested)
    r = tool("--check-only", run)
    check("F: a fixed point exactly at the JSON depth bound is not refused", r.returncode == 0, r.stdout + r.stderr)
    size_bound = SCRUB.get("JSON_MAX_BYTES", 4 * 1024 * 1024)  # the fallback also lets the old tool run this test
    oversized = b'"' + b"\\/" * (size_bound // 2 + 1) + b'"\n'
    write(f"{run}/page/record.json", oversized)
    refused(run, "JSON escape decoding over its size bound", "size bound")
    os.remove(f"{run}/page/record.json")
    # Review round 1: a member past the bounds is named, and the archive's other members are still checked.
    with zipfile.ZipFile(f"{run}/page/two.zip", "w") as z:
        z.writestr("deep.json", nested_json_string("/srv/empty", depth_bound + 1, r"\/"))
        z.writestr("home.txt", "/home/alice/x\n")
    r = tool("--check-only", run)
    check("F: a member past the decoding bounds is named and the archive's other members still checked",
          r.returncode == 1 and "two.zip!deep.json: JSON escape decoding exceeds" in r.stderr
          and "two.zip!home.txt:1: a home directory" in r.stderr, r.stdout + r.stderr)
    os.remove(f"{run}/page/two.zip")
    with open(f"{run}/page/profile.db", "wb") as f:
        f.write(b"SQLite format 3\x00\x00\x00/proc/3934125\x00\x00\x01\x02")
    refused(run, "a process path as a C string in a binary file", "page/profile.db:1: a process's path")
    os.remove(f"{run}/page/profile.db")
    write(f"{run}/page/record.json",
          '{"path": "/proc/<pid>/fd/<n>", "cpu": "/proc/cpuinfo", "self": "/proc/self/fd/3", "odd": "/proc/12ab", '
          '"root": "/proc/self/root/etc/hosts", "end": "see /proc/cpuinfo.", "other": "/usr/lib/1/2", '
          '"sup": "/proc/\u00b2/status", "dot": "/proc/1.0/x", "dash": "/proc/123-foo", "esc": "x\\t/proc/cpuinfo"}\n')
    r = tool("--check-only", run)
    check("F: /proc/cpuinfo, /proc/self/, /proc/12ab, /proc/self/root/etc, a written-out /proc/<pid>/, /proc/<not ASCII "
          "digits> and /proc/1.0, /proc/123-foo pass",
          r.returncode == 0, r.stdout + r.stderr)


def main():
    with tempfile.TemporaryDirectory(prefix="scrub-records-") as tmp:
        case_helper(tmp)
        case_paths_let_through(tmp)
    case_stage()
    print(f"{'FAILED' if FAILED else 'passed'}: {len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
