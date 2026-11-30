#!/usr/bin/env python3
"""The gates of V040-REDEPLOY.md (§2 and §6), each checked: run it before moving the test network to LEZ v0.4.0.

    python3 -I deploy/testnet/v040-gates.py [--programs DIR] [--art DIR] [--bridge-bin DIR] [--programs31 DIR]
                                            [--web TGZ] [--root TREE] [--json]

It reads this tree (or --root) and the staged artifacts named by the options; it never runs `aws`, never contacts a
network and changes no file of the tree (its throwaway files go under .scratch/ and are removed; no bytecode is written). A gate is PASS, FAIL (with why), or NOT CHECKED (the option it needs was not given).
The exit status is 0 only when every gate passes; the network must not be moved otherwise (V040-REDEPLOY.md §2).

  selector         lez/scripts/lez-select.sh knows v0.4.0 (its commit), lez/lockfiles/v0.4.0.patch is a patch, and the
                   selector's own tests pass (lez/scripts/test_lez_select.py, run)
  guest-records    the 15 LEZ program records (lez/results/v0.4.0/ids-v0.4.0.tsv), the post-F-1 v0.4.0 checkpoint
                   guests' (docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv: checkpoint_b_lez040,
                   checkpoint_lez040, segment_lez040) and release_31's id in docs/image-ids.md
  programs         --programs DIR (the site's programs, V040-REDEPLOY §2.1): SHA256SUMS holds, and the seven programs the
                   redeploy installs (deploy.sh bundle's four and §3.6's ferrata_names, ferrata_msg, ferrata_msg_v2) and
                   any other recorded one listed are there with the recorded sha256 (so each image id is the recorded one)
  publisher-pins   deploy.sh bundle, deploy-programs.sh (its programs_dir and its publish(), run on stand-in accounts) and
                   lez/testnet04/day1.sh pin v0.4.0's programs on v0.4.0 (rc3's B1 bridge and its ids are not used)
  host-binaries    --art DIR: ferrata-day1, ferrata-updater, attest-monitor, ferrata, ferrata-relayer, ferrata-gasdrop and
                   seqnet-fund are regular ELF files whose sha256 a committed build record names, the clients' record's
                   logs/steps.txt shows each of its build steps exiting 0, then ALL PASSED, its logs/info.log records the
                   archive it built as `git archive` of its commit (the header's commit and the sha256) and the committed
                   build.sh as the script that ran, its build commit's source has internal review C-8 (ferrata's chain
                   pin), its library test session shows the relayer's C-18 to C-22 tests passing, gasdrop.bin is gasdrop_31, and `ferrata keys` of the recorded build prints v0.4.0's typed
                   initial key (§3.8). Of these
                   the host gets ferrata, ferrata-gasdrop, seqnet-fund and gasdrop.bin from them (deploy.sh bundle's
                   ART_DIR, provision.sh fetch); it builds its own ferrata-day1, ferrata-updater and attest-monitor from
                   the bundled source (build-ferrata: Rust builds embed their paths, so the host's are not compared with
                   the records), and ferrata-relayer comes with the bridge binaries under the operator's pins (§3.7)
  bridge-binaries  --bridge-bin DIR and --programs31 DIR: install-bridge.sh's five binaries are regular ELF files,
                   ferrata_attestor and realblocks-crown read v0.4.0's blocks (`layout`), realblocks-crown is the chain
                   build (--parent-state), and checkpoint_b_lez040.bin, checkpoint_lez040.bin and release.bin are the
                   recorded builds
  rule-b-accepted  e2e/runs/zone-bridge-v040/: the historical pre-F-1 round trip on a v0.4.0 zone reached the releases
                   (finalizeAttested and both releases mined with status 1), and verify.py lez040-run-zone-bridge's
                   re-check of that pre-F-1 record passes
  post-f1-rehearsal  vault/results/fork-rehearsal-v040-f1/: the deployment this runbook makes, rehearsed on a Sepolia fork
                   after internal review F-1 (recorded 30 November by vault/script/fork-rehearsal-v040-f1.sh). A check of the record's
                   files, not a rerun: no fork, seal or receipt is re-run or re-verified. params.json passes
                   vault/script/deploy_core.py's own parameter checks (programs(), config_id(), the chain, the bridge
                   build paired with the rule (B) program, genesisState, nMin/tMin, as Run.check() makes them) and pins
                   the current post-F-1 checkpoint_b_lez040 and checkpoint_lez040 and release_31; deployment.json
                   (complete, Sepolia) puts the vault at lezConfig.vault and deploy.txt's read-back names its contract
                   FerrataVaultV040; transcript.txt's FERRATA_OK lines show submitCandidate(c, prover, seal) naming a
                   prover, finalizeAttested, a release paid, claimOwed by that prover paid, a replay refused with
                   NullifierAlreadyUsed, no STOP line, and FORK REHEARSAL 31 OK as its last line. The pre-F-1 record
                   vault/results/fork-rehearsal-v040/ (FerrataVault, 17-word journals) is history and does not count
  private-attest   e2e/runs/ci-sequencer-attest-v040/: CI's own check stage passes the record (the live driver's private
                   attestation applied on v0.4.0)
  gas-drop         ferrata-gasdrop-setup's functions, each defined once and run on stand-in `ferrata keys` output, read
                   and check the relayer's typed initial key on v0.4.0 (§3.8)
  web              --web TGZ: the site archive is this tree's site (README: Artifacts): its five pages and configs regular,
                   non-empty, the configs JSON objects; each file it holds byte for byte this tree's (build/, explorer/,
                   wallet/, msg/ from deploy/testnet/web/, names/js/) and each directory one of this tree's, none outside
                   them, every part there and none of the files install-web.sh serves missing; plain files and
                   directories only, no setuid, setgid, sticky or world-writable file. An archive packed from another
                   tree fails where its site differs (an rc3 tree's: 9 served files against the integrated tree)
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import pathlib
import tarfile
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
V040_COMMIT = "a255b42c0fc80d1cb219454a3a1f5ec3b5d92115"
RELEASE_31 = "0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd"
# The programs the redeploy installs: deploy.sh bundle's four (§3.4, deploy-programs.sh) and §3.6's other three
# (deploy-extra-programs.sh); the record's other eight are test and variant builds the site does not deploy.
SITE_PROGRAMS = ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer", "ferrata_names", "ferrata_msg",
                 "ferrata_msg_v2")
CHECKPOINT_PROGRAMS = ("checkpoint_b_lez040", "checkpoint_lez040", "segment_lez040")
# install-bridge.sh's five binaries (it pins and installs exactly these)
BRIDGE_BINARIES = ("ferrata-relayer", "monitor", "crown-driver", "realblocks-crown", "ferrata_attestor")
# the gas-drop guest the `ferrata` tool pins (docs/image-ids.md gasdrop_31), staged as $ART/gasdrop.bin (§2.2, §3.8)
GASDROP_SHA256 = ("b0a7dab9e24547e3e234e700c64335cb217810e34cbb08d930914b2f72c84395",   # the R0BF program
                  "efa336d2a43323d37dd55d56e96d1491732604e0f28ee66218c6bc880920af10")   # its user ELF
HOST_BINARIES = ("ferrata-day1", "ferrata-updater", "attest-monitor", "ferrata", "ferrata-relayer", "ferrata-gasdrop",
                 "seqnet-fund")
# Foundry's public development mnemonic (its docs and anvil print it): a throwaway seed for `ferrata keys`, offline
PUBLIC_TEST_SEED = "test test test test test test test test test test test junk"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8") as f:
        return f.read()


def lez_records(root):
    """name -> (image id, sha256) of lez/results/v0.4.0/ids-v0.4.0.tsv (the 15 LEZ programs built for v0.4.0)."""
    out = {}
    for line in read(root, "lez/results/v0.4.0/ids-v0.4.0.tsv").splitlines():
        cols = line.split("\t")
        if len(cols) >= 3 and re.fullmatch(r"0x[0-9a-f]{64}", cols[1]) and re.fullmatch(r"[0-9a-f]{64}", cols[2]):
            out[cols[0]] = (cols[1], cols[2])
    return out


CHECKPOINT_RECORD = "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv"
PRE_F1_CHECKPOINT_RECORD = "checkpoint/results/lez-0-4-0/box1/r0bf-ids.jsonl"
# The record's own superseded.json (scripts/verifylib/checks_lez040_ids.py's rule): once a later build supersedes it, its
# ids pin nothing current and the gate must be pointed at the record that replaced it.
CHECKPOINT_SUPERSEDED = os.path.join(os.path.dirname(CHECKPOINT_RECORD), "superseded.json")


def checkpoint_records(root):
    """Current deployment pins: post-F-1 checkpoint guests from the desktop R0BF build's TSV.

    The box1 JSONL is deliberately not used here: it records the superseded pre-F-1 programs.
    """
    out = {}
    if os.path.lexists(os.path.join(root, CHECKPOINT_SUPERSEDED)):
        return out  # superseded: no current pins (guest-records names it)
    for line in read(root, CHECKPOINT_RECORD).splitlines():
        cols = line.split("\t")
        if len(cols) >= 4 and re.fullmatch(r"0x[0-9a-f]{64}", cols[2]) and re.fullmatch(r"[0-9a-f]{64}", cols[3]):
            out[cols[1]] = (cols[2], cols[3])
    return out


def pre_f1_checkpoint_records(root):
    """Historical pre-F-1 pins, only for rechecking the original box1 round trip."""
    out = {}
    for line in read(root, PRE_F1_CHECKPOINT_RECORD).splitlines():
        if line.strip():
            e = json.loads(line)
            out[e["program"].removesuffix(".bin")] = (e["image_id"], e["sha256"])
    return out


def run(cmd, timeout=60, env=None, both=False, cwd=None):
    """(exit status or None, stdout; with both=True stdout and stderr), never raising."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
        return p.returncode, ((p.stdout + "\n" + p.stderr) if both else p.stdout).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)


# ---- the gates: each returns (status, detail) -------------------------------------------------------------------

def gate_selector(root, a):
    sel = read(root, "lez/scripts/lez-select.sh")
    problems = []
    if V040_COMMIT not in sel:
        problems.append(f"lez-select.sh does not name v0.4.0's commit {V040_COMMIT[:8]}")
    patch = os.path.join(root, "lez/lockfiles/v0.4.0.patch")
    if not os.path.isfile(patch):
        problems.append("no lez/lockfiles/v0.4.0.patch")
    elif not read(root, "lez/lockfiles/v0.4.0.patch").lstrip().startswith(("diff ", "--- ")):
        problems.append("lez/lockfiles/v0.4.0.patch is not a patch")
    if not problems:   # the selector's own tests (stand-in trees, its tag table, v0.4.0 among them), run
        test = os.path.join(root, "lez/scripts/test_lez_select.py")
        code, out = run([sys.executable, "-I", "-B", test], timeout=300, both=True) if os.path.isfile(test) else (None, "absent")
        if code != 0:
            tail = [ln for ln in (out or "").splitlines() if ln.strip()][-3:]
            problems.append(f"lez/scripts/test_lez_select.py does not pass ({' / '.join(tail) or 'no output'})")
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "v0.4.0 is a selector tag with its lockfile patch; the selector's tests pass")


def gate_guest_records(root, a):
    problems = []
    lez = lez_records(root)
    if len(lez) != 15:
        problems.append(f"lez/results/v0.4.0/ids-v0.4.0.tsv records {len(lez)} programs, not 15")
    for p in SITE_PROGRAMS:
        if p not in lez:
            problems.append(f"no v0.4.0 record of {p}")
    try:
        ck = checkpoint_records(root)
    except FileNotFoundError:
        ck = {}
    if os.path.lexists(os.path.join(root, CHECKPOINT_SUPERSEDED)):
        problems.append(f"{CHECKPOINT_RECORD}'s record is superseded ({CHECKPOINT_SUPERSEDED}): the gate must pin the "
                        "record that replaced it")
    for p in CHECKPOINT_PROGRAMS:
        if p not in ck:
            problems.append(f"no post-F-1 v0.4.0 record of {p} ({CHECKPOINT_RECORD})")
    if RELEASE_31 not in read(root, "docs/image-ids.md"):
        problems.append("docs/image-ids.md does not name release_31's id")
    if problems:
        return "FAIL", "; ".join(problems)
    return "PASS", (f"15 LEZ programs; rule (B) {ck['checkpoint_b_lez040'][0][:10]}…, rule (A) "
                    f"{ck['checkpoint_lez040'][0][:10]}…, release_31 {RELEASE_31[:10]}…")


def gate_programs(root, a):
    if not a.programs:
        return "NOT CHECKED", "give --programs DIR (the site's v0.4.0 program binaries and their SHA256SUMS)"
    d = a.programs
    if not os.path.isfile(os.path.join(d, "SHA256SUMS")):
        return "FAIL", f"no {d}/SHA256SUMS"
    problems = []
    listed = {}
    for line in read(d, "SHA256SUMS").splitlines():
        m = re.fullmatch(r"([0-9a-f]{64}) [ *](\S+)", line.strip())
        if not m:
            problems.append(f"SHA256SUMS line not in sha256sum format: {line[:60]}")
            continue
        listed[m.group(2)] = m.group(1)
        f = os.path.join(d, m.group(2))
        if not os.path.isfile(f) or sha256(f) != m.group(1):
            problems.append(f"{m.group(2)}: does not match SHA256SUMS")
    lez = lez_records(root)
    for name in sorted(set(SITE_PROGRAMS) | {n.removesuffix(".bin") for n in listed if n.removesuffix(".bin") in lez}):
        f = os.path.join(d, name + ".bin")
        if not os.path.isfile(f):
            problems.append(f"no {name}.bin")
        elif name not in lez:
            problems.append(f"{name}.bin: no v0.4.0 record")
        elif sha256(f) != lez[name][1]:
            problems.append(f"{name}.bin: sha256 is not the v0.4.0 record's ({lez[name][1][:12]}…; image {lez[name][0][:10]}…)")
    if "ferrata_bridge_b1.bin" in listed:
        problems.append("ferrata_bridge_b1.bin is rc3's B1 bridge: v0.4.0's is ferrata_bridge.bin")
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", f"{len(listed)} files, each the v0.4.0 record's")


def gate_publisher_pins(root, a):
    problems = []
    lez = lez_records(root)
    want = {f"{n}.bin": lez[n][1] for n in SITE_PROGRAMS if n in lez}
    got = bundle_selection(root, "v0.4.0")
    if got != want:
        problems.append(f"deploy.sh bundle packs {sorted(got or {})} on v0.4.0, not v0.4.0's seven with their recorded sha256")
    for tag, source in (("v0.4.0", "/opt/ferrata/programs/ferrata_bridge.bin"),
                        ("v0.4.0-rc3", "/opt/ferrata/programs/ferrata_bridge_b1.bin")):
        got = programs_dir_bridge(root, a, tag)
        if got != source:
            problems.append(f"deploy-programs.sh programs_dir gives the kit {got or 'no bridge'} on {tag}, not {source}")
    published = publish_selection(root, a, "v0.4.0")
    want_pub = {"ferrata_attestation": lez.get("ferrata_lez"), "ferrata_bridge": lez.get("ferrata_bridge")}
    if published != want_pub:
        problems.append(f"deploy-programs.sh publish writes {published} on v0.4.0, not the v0.4.0 programs (ferrata_bridge)")
    day1 = day1_selection(root, "v0.4.0")
    for n, key in (("ferrata_lez", "PROGRAM"), ("ferrata_bridge", "BRIDGE")):
        if n in lez and (day1.get(f"{key}_SHA256"), day1.get(f"{key}_IMAGE")) != (lez[n][1], lez[n][0].removeprefix("0x")):
            problems.append(f"lez/testnet04/day1.sh does not know v0.4.0's {n} image {lez[n][0][:10]}…")
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "bundle, program deploy and day-one kit pin v0.4.0's")


def bundle_selection(root, tag):
    """deploy.sh bundle's program list and sha256s for `tag`, as its selection block assigns them (run, not read):
    {file: sha256}, or None if the block is not found or does not run."""
    text = read(root, "deploy/testnet/deploy.sh")
    m = re.search(r'^    if \[ "\$LEZ_TAG" = v0\.4\.0 \]; then\n.*?progs=\(.*?^    fi\n', text, re.MULTILINE | re.DOTALL)
    if not m:
        return None
    p = subprocess.run(["bash", "-c", m.group(0) + 'for i in "${!progs[@]}"; do echo "${progs[$i]} ${sums[$i]}"; done'],
                       env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LEZ_TAG": tag, "ART_DIR": "unused"},
                       capture_output=True,
                       text=True, timeout=30)
    if p.returncode != 0:
        return None
    return dict(l.split() for l in p.stdout.splitlines() if len(l.split()) == 2)


def publish_selection(root, a, tag):
    """deploy-programs.sh's publish() for `tag`, run as the script runs it (its single definition, with stand-ins for
    as_ferrata, chown and install, on stand-in accounts): the programs.json it writes as {name: (image id, sha256)},
    or None if it does not run or writes something else."""
    text = read(root, "deploy/testnet/deploy-programs.sh")
    defs = re.findall(r"^publish\(\) \{\n.*?^\}\n", text, re.MULTILINE | re.DOTALL)
    if len(defs) != 1:   # bash runs the last of several definitions: exactly one is read and run
        return None
    d = os.path.join(a.scratch, "v040-gates-publish")
    shutil.rmtree(d, ignore_errors=True)
    try:
        for sub in ("keys", "state", "status", "programs"):
            os.makedirs(os.path.join(d, sub))
        with open(os.path.join(d, "keys", "accounts.json"), "w") as f:
            json.dump({"program": {"header": "P" * 44}, "bridge": {"header": "B" * 44}}, f)
        script = "set -euo pipefail\nas_ferrata() { :; }\nchown() { :; }\ninstall() { :; }\n" + defs[0] + "publish > /dev/null\n"
        env = {"PATH": "/usr/bin:/bin", "LEZ_TAG": tag, "URL": "http://127.0.0.1:9", "LOG": os.path.join(d, "log"),
               "DATA": d, "FERRATA_DAY1_KEYS": os.path.join(d, "keys"), "FERRATA_DAY1_STATE": os.path.join(d, "state"),
               "FERRATA_DAY1_PROGRAMS": os.path.join(d, "programs")}
        code, _ = run(["bash", "-c", script], env=env)
        if code != 0:
            return None
        with open(os.path.join(d, "status", "programs.json")) as f:
            doc = json.load(f)
        progs = doc.get("programs") if isinstance(doc, dict) else None
        if not isinstance(progs, dict) or not all(isinstance(v, dict) for v in progs.values()):
            return None
        return {k: (v.get("image_id"), v.get("binary_sha256")) for k, v in progs.items()}
    except (OSError, ValueError):
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def day1_selection(root, tag):
    """lez/testnet04/day1.sh's program constants with FERRATA_LEZ_TAG=tag, as its assignments set them (run)."""
    text = read(root, "lez/testnet04/day1.sh")
    m = re.search(r"^PROGRAM_SHA256=.*?^fi\n", text, re.MULTILINE | re.DOTALL)
    if not m:
        return {}
    p = subprocess.run(["bash", "-c", m.group(0) + 'echo "$PROGRAM_SHA256 $PROGRAM_IMAGE $BRIDGE_SHA256 $BRIDGE_IMAGE"'],
                       env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "FERRATA_LEZ_TAG": tag}, capture_output=True,
                       text=True, timeout=30)
    v = p.stdout.split()
    return dict(zip(("PROGRAM_SHA256", "PROGRAM_IMAGE", "BRIDGE_SHA256", "BRIDGE_IMAGE"), v)) if len(v) == 4 else {}


def programs_dir_bridge(root, a, tag):
    """deploy-programs.sh's programs_dir run with LEZ_TAG=tag and a stand-in `install` that records its calls: the
    source file it installs as the kit's ferrata_bridge.bin (None if none)."""
    text = read(root, "deploy/testnet/deploy-programs.sh")
    m = re.search(r"^programs_dir\(\) \{.*?^\}\n", text, re.MULTILINE | re.DOTALL)
    if not m:
        return None
    log = os.path.join(a.scratch, "v040-gates-install.log")
    script = ('install() { printf "%s\\n" "$*" >> "$INSTALL_LOG"; }; chmod() { :; }; REPO=/nonexistent; DATA=/nonexistent; '
              'FERRATA_DAY1_PROGRAMS=/kit; ' + m.group(0) + "programs_dir")
    if os.path.exists(log):
        os.remove(log)
    p = subprocess.run(["bash", "-c", script], env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LEZ_TAG": tag,
                                                     "INSTALL_LOG": log}, capture_output=True, text=True, timeout=30)
    calls = open(log).read().splitlines() if os.path.exists(log) else []
    if os.path.exists(log):
        os.remove(log)
    if p.returncode != 0:
        return None
    for c in calls:
        words = c.split()
        if words and words[-1] == "/kit/ferrata_bridge.bin":
            return words[-2]
    return None


# Committed records of the v0.4.0 host binaries' builds (sha256sum format, by file name): each staged binary must be one
# of them. cli/results/v040-box-builds-5 is the clients' (built at 64a93fdc, which has f06af1af, internal review C-8 and
# the relayer's C-18 to C-22); not -4 (built at 9ee0aabd, before C-18 to C-22, which relayer_fixes_problem refuses),
# -3 (built at e93fe010, before C-8, so chain_pin_problem refuses it), -2 (built at 9917e26c,
# before the release-journal test compared the rc3 build's bytes) or -1 (its ferrata writes no release journal);
# lez/results/v0.4.0/host-binaries.sha256 the updater's and the day-one tool's.
HOST_RECORDS = ("cli/results/v040-box-builds-5/SHA256SUMS", "lez/results/v0.4.0/host-binaries.sha256")
FERRATA_BUILD_RECORD = HOST_RECORDS[0]
FERRATA_TEST_LOG = os.path.join(os.path.dirname(FERRATA_BUILD_RECORD), "logs/tests.log")
RELEASE_JOURNAL_TEST = "flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it"
# Since this commit the test compares the journal with the rc3 build's bytes written out (before, with the same
# serializer call the code makes, which a format change passes): a record built before it shows only that a journal
# file was written (review k51 M-1). This is the exact assertion line at f06af1af and HEAD. Ancestry is reported for
# provenance only: the behavioral predicate is this line in the named test's source at the record's own build commit.
RELEASE_JOURNAL_TEST_SINCE = "f06af1af5029bae523fd99a3a4e858d93dcf91fa"
RELEASE_JOURNAL_ASSERTION = (r'assert_eq!(std::fs::read(&meta).unwrap(), b"{\n  \"journal\": \"0001abff\",'
                             r'\n  \"kind\": \"release\"\n}".to_vec());')
FERRATA_BUILD_INFO = os.path.join(os.path.dirname(FERRATA_BUILD_RECORD), "logs/info.log")
GATES_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # this file's repository
# The history rewrite of 30 November 2026 gave every commit from 27 November on a new id (docs/history-map.tsv: the old
# full id, a tab, the new one); the records keep the ids that were built. Git objects at a recorded id are read at the
# commit that replaced it.
HISTORY_MAP = "docs/history-map.tsv"
HISTORY_MAP_FILE = os.path.join(GATES_REPO, HISTORY_MAP)  # this checkout's: the same in every clone of the history


def history_rows():
    """{old full id: new full id} from the map ({} without one); a map scripts/verifylib/history.py refuses (a row not two
    full ids, an id twice, an id mapped to itself, a chain) raises ValueError here too."""
    rows = {}
    try:
        f = open(HISTORY_MAP_FILE, encoding="utf-8")
    except OSError:
        return rows
    with f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\r\n")
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.split("\t")
            if (len(fields) != 2 or not all(re.fullmatch(r"[0-9a-f]{40}", x) for x in fields) or fields[0] == fields[1]
                    or fields[0] in rows):
                raise ValueError(f"{HISTORY_MAP}:{n}: not an old and a new full commit id, tab-separated, each old id once")
            rows[fields[0]] = fields[1]
    if set(rows) & set(rows.values()):
        raise ValueError(f"{HISTORY_MAP}: an id is both a new one and an old one (a chain)")
    return rows


def rewritten(commit):
    """The full id that replaced `commit` (a full id) in the history rewrite; `commit` itself when the map has no row."""
    return history_rows().get(commit, commit)
# What `ferrata release --input-out` prints once it has written the journal beside the input (cli/src/flow.rs,
# release_burn, LEZ v0.4.0 builds only): a ferrata without it stops the live round trip at its step 2.8.
RELEASE_META_LINE = b"its journal written to"


def release_journal_problem(root, ferrata_sha, notes=None):
    """Whether this exact ferrata hash has release-journal behavior recorded in its own build session.

    The source at the build commit must contain the fixed literal assertion in the named test. `notes`, when given,
    receives ancestry as provenance only; ancestry never decides acceptance.
    """
    try:
        lines = read(root, FERRATA_BUILD_RECORD).splitlines()
    except FileNotFoundError:
        lines = []
    listed = any(m and m.group(1) == ferrata_sha and os.path.basename(m.group(2)) == "ferrata"
                 for m in (re.fullmatch(r"([0-9a-f]{64}) [ *](\S+)", line.strip()) for line in lines))
    if not listed:
        return (f"staged ferrata sha256 {ferrata_sha} is not in {FERRATA_BUILD_RECORD}; "
                "the exact build must be listed there")
    try:
        log = read(root, FERRATA_TEST_LOG)
    except FileNotFoundError:
        log = None
    session = re.search(r"^\s*Running unittests src/lib\.rs[^\n]*\n(.*?)(?=^\s*Running |\Z)", log or "", re.M | re.S)
    passed = session and re.search(rf"^test {re.escape(RELEASE_JOURNAL_TEST)} \.\.\. ok\s*$", session.group(1), re.M) \
        and re.search(r"^test result: ok\. [1-9][0-9]* passed; 0 failed;", session.group(1), re.M)
    if not passed:
        return (f"{FERRATA_TEST_LOG} does not show {RELEASE_JOURNAL_TEST} running and passing in a successful lib test "
                "session; the build record needs a rerun with that test named")
    try:
        built = re.match(r"commit ([0-9a-f]{40})\s*$", read(root, FERRATA_BUILD_INFO).splitlines()[0])
    except (FileNotFoundError, IndexError):
        built = None
    if not built:
        return f"{FERRATA_BUILD_INFO} does not name the commit the record was built and tested at (its first line)"
    commit = built.group(1)
    # The objects are this file's repository's: the tree under check may be a copy without a .git directory. A missing
    # commit (or missing/unreadable source) is unchecked rather than evidence of either old or fixed behavior.
    code, source = run(["git", "show", f"{rewritten(commit)}:cli/src/flow.rs"], timeout=60, both=True, cwd=GATES_REPO)
    if code != 0:
        return (f"{FERRATA_BUILD_INFO}'s commit {commit[:8]} cannot be checked: it is not a commit of this repository "
                "with readable cli/src/flow.rs (or git failed)")
    # Restrict the source predicate to the named test, so an assertion copied into another function does not stand in
    # for it. Its exact line is the one introduced by f06af1af and retained at HEAD (including the literal rc3 bytes).
    function = re.search(rf"^    fn {re.escape(RELEASE_JOURNAL_TEST.rsplit('::', 1)[-1])}\(\) \{{(.*?)^    \}}$",
                         source, re.M | re.S)
    exact = function and any(line.strip() == RELEASE_JOURNAL_ASSERTION for line in function.group(1).splitlines())
    # History remains useful provenance in the report, but neither a descendant's weakened test nor an independent
    # fixed branch is accepted/refused merely because of it. Failure to answer this optional query cannot fail a gate
    # whose required git show above succeeded.
    has, _ = run(["git", "merge-base", "--is-ancestor", rewritten(RELEASE_JOURNAL_TEST_SINCE), rewritten(commit)],
                 cwd=GATES_REPO)
    note = (f"ancestry note: {RELEASE_JOURNAL_TEST_SINCE[:8]} "
            + ("is an ancestor of" if has == 0 else "is not an ancestor of" if has == 1
               else "ancestry could not be determined for")
            + f" {commit[:8]}; the exact source assertion is decisive")
    if notes is not None:
        notes.append(note)
    if not exact:
        return (f"cli/src/flow.rs at {commit[:8]} does not have {RELEASE_JOURNAL_TEST}'s exact rc3-bytes assertion "
                f"({RELEASE_JOURNAL_ASSERTION}); rebuild and record the clients from a tree whose named test compares "
                f"the literal expected bytes; {note}")
    return None


# Internal review C-8 (lez-040-sec): ferrata requires the chain id for its Ethereum commands, checks the endpoint's chain
# immediately before each send and signs the transaction for that pinned chain. A clients record built from a tree
# without it ships a ferrata that signs for whatever chain its endpoint answers. Its build commit's source (logs/info.log's
# first line) must have these statements in these functions; like the release-journal check, the source decides, not
# ancestry. v040-box-builds-3 was built at e93fe010, before C-8 (refused); -4 at 9ee0aabd, -5 at 64a93fdc. Comments are left
# out and whitespace is normalised before matching (a commented-out statement is refused, a rewrapped one accepted), and a
# function under a #[cfg(...)] attribute is not taken. It is a guard against a stale record, not a Rust parser: code made
# inert on purpose (a raw string, an unreachable statement, a nested function) is beyond it, as a record written whole by
# hand is beyond this gate's other record checks (cli/results/v040-box-builds-5/README.md).
CHAIN_PIN_SOURCE = (
    ("cli/src/eth.rs", "send", ("require_chain(p, expected_chain_id).await?;",
                                "let pending = p.send_transaction(tx.with_chain_id(expected_chain_id))")),
    ("cli/src/main.rs", "eth_side",
     ('let want = need(&c.chain_id, "--chain-id (or FERRATA_CHAIN_ID: the expected Ethereum chain)")?;',)),
)


def rust_code(text):
    """`text` without Rust comments (block comments, nested ones included, and line comments), whitespace collapsed."""
    out, i, depth = [], 0, 0
    while i < len(text):
        two = text[i:i + 2]
        if two == "/*":
            depth, i = depth + 1, i + 2
        elif two == "*/" and depth:
            depth, i = depth - 1, i + 2
        elif depth:
            i += 1
        elif two == "//":
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        else:
            out.append(text[i])
            i += 1
    return " ".join("".join(out).split())


def chain_pin_problem(root):
    """Whether the clients' build record's build commit has internal review C-8 in ferrata's source (CHAIN_PIN_SOURCE)."""
    try:
        lines = read(root, FERRATA_BUILD_INFO).splitlines()
    except FileNotFoundError:
        lines = []
    built = re.fullmatch(r"commit ([0-9a-f]{40})", lines[0].strip()) if lines else None
    if not built:
        return f"{FERRATA_BUILD_INFO} does not name the commit the record was built at (its first line)"
    commit, missing = built.group(1), []
    for rel, function, wanted in CHAIN_PIN_SOURCE:
        code, source = run(["git", "show", f"{rewritten(commit)}:{rel}"], timeout=60, cwd=GATES_REPO)
        if code != 0:
            return (f"{FERRATA_BUILD_INFO}'s commit {commit[:8]} cannot be checked for internal review C-8: it is not a "
                    f"commit of this repository with readable {rel} (or git failed)")
        body = re.search(rf"^(?:pub )?async fn {re.escape(function)}\(.*?^\}}", source, re.M | re.S)
        attributes = source[:body.start()].rstrip().splitlines()[-1:] if body else []
        code = rust_code(body.group(0)) if body and not any(a.lstrip().startswith("#[cfg") for a in attributes) else ""
        at = 0   # in this order: the chain check before the signed send
        for w in wanted:
            found = re.compile(r"(?<![\w.])" + re.escape(" ".join(w.split()))).search(code, at)
            if found:
                at = found.end()
            else:
                missing.append(f"{rel} `{function}`: `{w}`" + (" (after the statements before it)" if at else ""))
    if missing:
        return (f"{os.path.dirname(FERRATA_BUILD_RECORD)} was built at {commit[:8]}, whose ferrata does not have "
                f"internal review C-8 (the chain id required, checked before each send and signed into it; lez-040-sec): "
                f"{'; '.join(missing)}; rebuild and record the clients from a tree that has it")
    return None


# Internal review C-18 to C-22 (the relayer's fixes of 30 November 2026, docs/security/internal-review-2026-11-27.md):
# the clients' record must show, in its own library test session, every test the review names for each fix passing,
# those its reviews of the fixes added too. The gate's other checks would pass a record built before them
# (v040-box-builds-4, at 9ee0aabd, has C-8): this one refuses it. It sees tests by name, so a later change inside an
# existing test's body (as C-19's review made) is not seen; like the release-journal check it reads the record's log,
# which a record written whole by hand could fake: it is a guard against a stale record.
RELAYER_FIX_TESTS = (
    ("C-18", "relayerd::tests::a_release_is_booked_only_once_deep_and_one_reorganised_away_is_sent_again"),
    ("C-18", "relayerd::tests::an_aged_job_whose_transaction_is_out_keeps_its_record_and_its_place"),
    ("C-18", "relayerd::tests::the_confirmations_default_is_one_on_anvil_whatever_its_probe_does"),
    ("C-19", "relayerd::tests::the_logos_route_asks_the_module_to_sign_the_priced_fee_fields"),
    ("C-20", "relayer::tests::a_late_credit_of_a_drop_given_up_is_not_booked_to_the_next_drop"),
    ("C-21", "relayerd::tests::a_request_to_a_silent_endpoint_fails_by_the_rpc_timeout"),
    ("C-21", "relayerd::tests::a_receipt_request_never_answered_holds_no_round_and_keeps_the_record"),
    ("C-21", "relayerd::tests::a_silent_endpoint_does_not_hold_the_start_past_the_startup_wait"),
    ("C-21", "relayerd::tests::a_finalisation_is_looked_for_in_bounded_ranges"),
    ("C-22", "relayerd::tests::a_missing_anvil_fails_the_real_node_tests_unless_they_are_skipped_explicitly"),
)


def relayer_fixes_problem(root):
    """Whether the clients' build record's library test session shows the relayer's C-18 to C-22 tests passing."""
    try:
        log = read(root, FERRATA_TEST_LOG)
    except FileNotFoundError:
        log = ""
    session = re.search(r"^\s*Running unittests src/lib\.rs[^\n]*\n(.*?)(?=^\s*Running |\Z)", log, re.M | re.S)
    body = session.group(1) if session else ""
    results = re.findall(r"^test result: .*$", body, re.M)   # the session's own verdict is its last result line
    passed = results and re.match(r"test result: ok\. [1-9][0-9]* passed; 0 failed;", results[-1])
    missing = [f"{fix} {name}" for fix, name in RELAYER_FIX_TESTS
               if not re.search(rf"^test {re.escape(name)} \.\.\. ok\s*$", body, re.M)]
    if missing or not passed:
        return (f"{FERRATA_TEST_LOG} does not show the relayer's fixes of internal review C-18 to C-22 tested and "
                f"passing in its library session ({'; '.join(missing) or 'the session did not pass'}): rebuild and record "
                "the clients from a tree that has them")
    return None


# The clients' build record's own step log: its build.sh writes each step's exit status there and ends it in ALL PASSED
# only when every step passed (review k29 L-2), so a record whose build failed or skipped a step is refused whatever its
# other logs show.
FERRATA_BUILD_STEPS = os.path.join(os.path.dirname(FERRATA_BUILD_RECORD), "logs/steps.txt")
BUILD_STEPS = ("archive", "tools", "monitor", "stage", "tests", "info", "checks")


def build_steps_problem(root):
    """Whether the clients' build record's logs/steps.txt shows each build step, in order, exiting 0, then ALL PASSED."""
    try:
        lines = [line.strip() for line in read(root, FERRATA_BUILD_STEPS).splitlines() if line.strip()]
    except FileNotFoundError:
        lines = []
    steps = [re.fullmatch(r"(\S+) exit (\d+) \d+ s \d\d:\d\d:\d\d", line) for line in lines[:-1]]
    if lines[-1:] == ["ALL PASSED"] and all(steps) and tuple(m.group(1) for m in steps) == BUILD_STEPS \
            and all(m.group(2) == "0" for m in steps):
        return None
    return (f"{FERRATA_BUILD_STEPS} does not show the build's steps ({', '.join(BUILD_STEPS)}) each exiting 0, then "
            "ALL PASSED: the record's build failed or skipped a step, or it has no step log")


# The archive the build unpacked, as the record's build.sh writes it in logs/info.log: its sha256 and the commit its own
# header names (`git get-tar-commit-id`)
ARCHIVE_LINE = re.compile(r"src\.tar sha256 ([0-9a-f]{64}) \(git get-tar-commit-id: ([0-9a-f]{40})\)")
GIT_ARCHIVE_TIMEOUT = 300   # seconds
# git's settings that change what `git archive` writes, fixed; no transport (a partial clone's missing objects are not
# fetched: the gate contacts no network)
GIT_ARCHIVE_CONFIG = ("-c", "tar.umask=002", "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                      "-c", "core.attributesFile=" + os.devnull, "-c", "protocol.allow=never")


def git_archive_env():
    """This process's environment without git's own variables (GIT_DIR, GIT_CONFIG_PARAMETERS, GIT_CONFIG_COUNT, ...)
    and the system's attributes; the user's configuration stays (safe.directory), the settings that change an archive
    are fixed by GIT_ARCHIVE_CONFIG on the command line, which wins over every configuration file."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_ATTR_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    return env


def build_archive_problem(root):
    """Whether the clients' build record binds its build commit (logs/info.log's first line) to what it built: the
    archive it unpacked names that commit in its header (one such line, as build.sh writes it), and this repository's
    `git archive` of that commit (git's variables and the system's and user's attributes left out, the settings that
    change an archive fixed) has the sha256 recorded. A record whose first line was edited, or one built from another or
    a changed tree, is refused; a record written whole by hand is not caught (plain text). The repository needs the
    commit: a shallow clone without it is refused."""
    try:
        lines = read(root, FERRATA_BUILD_INFO).splitlines()
    except FileNotFoundError:
        lines = []
    built = re.fullmatch(r"commit ([0-9a-f]{40})", lines[0].strip()) if lines else None
    archives = [m for m in map(ARCHIVE_LINE.fullmatch, (line.strip() for line in lines)) if m]
    archive = archives[0] if len(archives) == 1 else None
    if not (built and archive and archive.group(2) == built.group(1)):
        return (f"{FERRATA_BUILD_INFO} does not record the archive its build unpacked as one of its first line's commit "
                "(one line `src.tar sha256 <64 hex> (git get-tar-commit-id: <that commit>)`, as the record's build.sh writes "
                "it)")
    commit, recorded, env = built.group(1), archive.group(1), git_archive_env()
    # the repository's own attributes file applies to `git archive` whatever the configuration says
    try:
        q = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-path", "info/attributes"], cwd=GATES_REPO,
                           env=env, capture_output=True, text=True, timeout=60)
        attributes = q.stdout.strip() if q.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        attributes = ""
    if attributes and os.path.isfile(attributes):
        with open(attributes, errors="replace") as f:
            sets = any(line.strip() and not line.lstrip().startswith("#") for line in f)
    else:
        sets = False
    if sets:
        return (f"{FERRATA_BUILD_INFO}'s archive cannot be verified here: this repository's info/attributes sets "
                "attributes that change what `git archive` writes (move it aside and run the gate again)")
    h, fired = hashlib.sha256(), []
    # A commit the history rewrite replaced: the archive of the new commit names the new id in its pax header (what git
    # get-tar-commit-id reads), the recorded one the old id. With the old id written back, every byte is the archive the
    # build unpacked exactly when the rewrite left that commit's tree as it was (its dates it always kept); a commit whose
    # tree the rewrite changed cannot match and is refused below.
    at = rewritten(commit)
    swap = [b"comment=" + at.encode(), b"comment=" + commit.encode()] if at != commit else None
    try:
        with subprocess.Popen(["git", *GIT_ARCHIVE_CONFIG, "archive", "--format=tar", at], cwd=GATES_REPO, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            timer = threading.Timer(GIT_ARCHIVE_TIMEOUT, lambda: (fired.append(True), p.kill()))
            timer.start()
            try:
                swapped = False
                for chunk in iter(lambda: p.stdout.read(1 << 20), b""):
                    if swap:  # the first chunk holds the 1024-byte pax global header (read() fills it, or ends the tar)
                        if chunk[:1024].count(swap[0]) == 1:
                            chunk = chunk[:1024].replace(swap[0], swap[1]) + chunk[1024:]
                            swapped = True
                        swap = None
                    h.update(chunk)
                error = p.stderr.read().decode(errors="replace").strip()
                code = p.wait()
            finally:
                timer.cancel()
                if p.poll() is None:
                    p.kill()
                    p.wait()
    except OSError as e:   # no git
        return f"{FERRATA_BUILD_INFO}'s archive cannot be checked here ({e})"
    if fired:
        return f"`git archive {commit[:8]}` did not finish within {GIT_ARCHIVE_TIMEOUT} s here: the record is not checked"
    if code != 0:
        return (f"{FERRATA_BUILD_INFO}'s commit {commit[:8]} cannot be archived here (git: "
                f"{error.splitlines()[0] if error else 'exit ' + str(code)}): it is not a commit of this repository (run "
                "the gate in a full clone, not a shallow one), or git failed")
    if h.hexdigest() != recorded:
        _, version = run(["git", "--version"], env=env)
        if at != commit and not swapped:
            return (f"{FERRATA_BUILD_INFO}'s archive cannot be checked here: {commit[:8]} is now {at[:8]} (the history "
                    f"rewrite of 30 November 2026, {HISTORY_MAP}), and `git archive {at[:8]}` does not name {at[:8]} once "
                    "in its pax header")
        if at != commit:
            return (f"{FERRATA_BUILD_INFO}'s archive cannot be re-derived after the history rewrite of 30 November 2026: "
                    f"{commit[:8]} is now {at[:8]} ({HISTORY_MAP}), and its `git archive` with {commit[:8]} written back "
                    f"into the header here has sha256 {h.hexdigest()}, not the recorded {recorded}: the rewrite changed "
                    f"this commit's tree, or the record's build did not unpack it (or this git, {version}, writes tar "
                    "archives otherwise)")
        return (f"`git archive {commit[:8]}` here has sha256 {h.hexdigest()}, not the {recorded} that {FERRATA_BUILD_INFO} "
                f"records: the record's build did not unpack that commit's tree (or this git, {version}, writes tar "
                "archives otherwise)")
    return None


# The record's own script: logs/info.log names the sha256 of the build.sh that ran, which must be the committed one
FERRATA_BUILD_SCRIPT = os.path.join(os.path.dirname(FERRATA_BUILD_RECORD), "build.sh")


def build_script_problem(root):
    """Whether the build.sh committed with the clients' build record is the script that ran (logs/info.log's
    `build.sh sha256 <hex>`), so that its logs mean what that script's steps check."""
    try:
        logged = [m.group(1) for m in (re.fullmatch(r"build\.sh sha256 ([0-9a-f]{64})", line.strip())
                                       for line in read(root, FERRATA_BUILD_INFO).splitlines()) if m]
    except FileNotFoundError:
        logged = []
    script = os.path.join(root, FERRATA_BUILD_SCRIPT)
    have = sha256(script) if os.path.isfile(script) else None
    if len(logged) != 1 or logged[0] != have:
        return (f"{FERRATA_BUILD_INFO} does not name the committed {FERRATA_BUILD_SCRIPT} (sha256 {have or 'none'}) as "
                f"the script that ran ({', '.join(logged) or 'no build.sh sha256 line'})")
    return None


def host_records(root):
    """binary name -> set of recorded sha256 (from every HOST_RECORDS file the tree has)."""
    out = {}
    for rel in HOST_RECORDS:
        path = os.path.join(root, rel)
        if os.path.isfile(path):
            for line in read(root, rel).splitlines():
                m = re.fullmatch(r"([0-9a-f]{64}) [ *](\S+)", line.strip())
                if m:
                    out.setdefault(os.path.basename(m.group(2)), set()).add(m.group(1))
    return out


def gate_host_binaries(root, a):
    if not a.art:
        return "NOT CHECKED", "give --art DIR (the v0.4.0 host binaries)"
    problems = [f"no executable {b}" for b in HOST_BINARIES if not os.access(os.path.join(a.art, b), os.X_OK)]
    records = host_records(root)
    for b in HOST_BINARIES:
        path = os.path.join(a.art, b)
        if not os.path.isfile(path):
            if os.path.exists(path):
                problems.append(f"{b} is not a regular file")
            continue
        with open(path, "rb") as f:
            if f.read(4) != b"\x7fELF":
                problems.append(f"{b} is not an ELF executable")
                continue
        if b not in records:
            problems.append(f"no committed build record names {b} ({', '.join(HOST_RECORDS)})")
        elif sha256(path) not in records[b]:
            problems.append(f"{b} is not a recorded v0.4.0 build (its sha256 is in no record)")
    for why in (build_steps_problem(root), build_archive_problem(root), build_script_problem(root), chain_pin_problem(root),
                relayer_fixes_problem(root)):
        if why:
            problems.append(why)
    guest = os.path.join(a.art, "gasdrop.bin")
    if not os.path.isfile(guest) or sha256(guest) not in GASDROP_SHA256:
        problems.append("no gasdrop.bin with gasdrop_31's sha256 (docs/image-ids.md), the guest §3.8 installs")
    ferrata = os.path.join(a.art, "ferrata")
    ferrata_sha = sha256(ferrata) if os.path.isfile(ferrata) else None
    recorded = ferrata_sha in records.get("ferrata", set())
    journal_notes = []
    if ferrata_sha is not None:
        why = release_journal_problem(root, ferrata_sha, journal_notes)
        if why:
            problems.append(why)
    if os.access(ferrata, os.X_OK) and recorded:   # run only a build a committed record names
        seed = os.path.join(a.scratch, "v040-gates-public-test-seed.txt")
        with open(seed, "w") as f:
            f.write(PUBLIC_TEST_SEED + "\n")
        code, out = run([ferrata, "--json", "--seed", seed, "keys", "--accounts", "1"])
        os.remove(seed)
        key = None
        if code == 0:
            try:
                key = json.loads(out)["result"]["public"][0]["initialKey"]
            except (ValueError, KeyError, IndexError, TypeError):
                key = None
        if not (isinstance(key, str) and re.fullmatch(r"00[0-9a-f]{64}", key)):
            problems.append("ferrata keys prints no typed initial key: not a v0.4.0 build (cli/v040/build.sh)")
        with open(ferrata, "rb") as f:
            if RELEASE_META_LINE not in f.read():
                problems.append("ferrata writes no release journal beside --input-out (a build before fce182ac): the "
                                "round trip's release, V040-LIVE-ROUNDTRIP.md step 2.8, would stop")
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "all present; ferrata's exact recorded build passed "
                                                                   "the release-journal test in its build record and "
                                                                   "its build source has the exact rc3-bytes assertion"
                                                                   + ("; " + "; ".join(journal_notes) if journal_notes else ""))


def gate_bridge_binaries(root, a):
    if not (a.bridge_bin and a.programs31):
        return "NOT CHECKED", "give --bridge-bin DIR and --programs31 DIR (the bridge's v0.4.0 binaries and programs)"
    problems = [f"no executable {b} in {a.bridge_bin}" for b in BRIDGE_BINARIES
                if not os.access(os.path.join(a.bridge_bin, b), os.X_OK)]
    for b in BRIDGE_BINARIES:   # builds, not stand-ins (their sha256s are the operator's pins, install-bridge.sh)
        path = os.path.join(a.bridge_bin, b)
        if os.path.exists(path) and not os.path.isfile(path):
            problems.append(f"{b} is not a regular file")
        elif os.path.isfile(path):
            with open(path, "rb") as f:
                if f.read(4) != b"\x7fELF":
                    problems.append(f"{b} is not an ELF executable")
    for b, flag in (("ferrata_attestor", "layout"), ("realblocks-crown", "--layout")):
        path = os.path.join(a.bridge_bin, b)
        code, out = run([path, flag]) if os.access(path, os.X_OK) else (None, "absent")
        if code != 0 or out != "v0.4.0":
            problems.append(f"{b} reads LEZ layout '{out if code == 0 else 'none'}', not v0.4.0 (checkpoint/'s feature lez-0-4-0)")
    crown = os.path.join(a.bridge_bin, "realblocks-crown")   # ferrata-bridge-checkpoint chains checkpoints with it
    if os.path.isfile(crown) and os.access(crown, os.X_OK):
        why = chain_build_problem(root, a, crown)
        if why:
            problems.append(why)
    ck = checkpoint_records(root)
    for name, (image, sha) in (("checkpoint_b_lez040", ck.get("checkpoint_b_lez040", (None, None))),
                               ("checkpoint_lez040", ck.get("checkpoint_lez040", (None, None))),
                               ("release", (RELEASE_31, "d0fdcac9fa71ee87d22014ccfbb90f4ac543ae2559838d85a9dd0315c7cae2ac"))):
        f = os.path.join(a.programs31, name + ".bin")
        if not os.path.isfile(f):
            problems.append(f"no {name}.bin in {a.programs31}")
        elif sha is None or sha256(f) != sha:
            problems.append(f"{name}.bin is not the recorded build (image {str(image)[:10]}…)")
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "the attestor and realblocks-crown (the chain build) read v0.4.0; rule (A)/(B) and release are the recorded builds")


RUN_B = "e2e/runs/zone-bridge-v040"   # the round trip on a v0.4.0 zone of four (rule-b-accepted, the chain build)
# Any nonzero checkpoint-fee recipient for the chain-build check (internal review F-1: LEZ v0.4.0's realblocks-crown needs
# --prover and appends it to the input): an anvil development account.
CHAIN_CHECK_PROVER = "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc"


def chain_build_problem(root, a, crown):
    """'' if `crown` behaves as checkpoint-chain/build.sh's v0.4.0 realblocks-crown on the round trip's record
    (e2e/runs/zone-bridge-v040, zone-bridge.sh's arguments, with --prover): without --parent-state it re-derives the
    input checkpoint_b_lez040 proved, byte for byte, followed by the checkpoint-fee recipient it was given (internal
    review F-1: the post-F-1 programs read it after the rule's input), and it refuses a malformed --parent-state file;
    else why not."""
    run_dir = os.path.join(root, RUN_B)
    answers = os.path.join(run_dir, "zone/node-answers.tar.zst")
    if not os.path.isfile(answers):
        return f"no {RUN_B}/zone/node-answers.tar.zst to check realblocks-crown against"
    d = os.path.join(a.scratch, "v040-gates-chain")
    shutil.rmtree(d, ignore_errors=True)
    try:
        os.makedirs(d)
        code, out = run(["sh", "-c", 'zstd -q -d -c "$1" | tar -C "$2" -xf -', "sh", answers, d], timeout=120, both=True)
        if code != 0:
            return f"the record's node answers did not unpack (zstd, tar): {out[-200:]}"
        with open(os.path.join(run_dir, "identity.json")) as f:
            identity = json.load(f)
        with open(os.path.join(run_dir, "zone/attestor-0/final.json")) as f:
            tip = str(json.load(f)["tip_id"])
        att = ",".join(os.path.join(run_dir, f"zone/attestor-{i}/final.json") for i in range(3))
        args = [crown, "--node", os.path.join(d, "node"), "--genesis",
                os.path.join(run_dir, "lez/session-a/deployment-settings.yaml"), "--session-a",
                os.path.join(run_dir, "lez/session-a/session-a.json"), "--vault", identity["vault"], "--config-id",
                identity["configId"], "--genesis-state", identity["genesisState"], "--tip", tip, "--n-min", "4",
                "--t-min", "3", "--att", att, "--name", "zone-25-114", "--prover", CHAIN_CHECK_PROVER]
        code, out = run(args + ["--out", os.path.join(d, "out")], timeout=300, both=True)
        got = os.path.join(d, "out", "zone-25-114.input")
        with open(os.path.join(run_dir, "checkpoint/zone-25-114.input"), "rb") as f:
            want = hashlib.sha256(f.read() + bytes.fromhex(CHAIN_CHECK_PROVER[2:])).hexdigest()
        if code != 0 or not os.path.isfile(got) or sha256(got) != want:
            return ("realblocks-crown does not re-derive the round trip's proven input (zone-bridge-v040, byte for byte) "
                    "followed by the --prover it was given: not a post-F-1 v0.4.0 build of checkpoint/realblocks")
        with open(os.path.join(run_dir, "checkpoint/zone-25-114.json")) as f:
            proved = json.load(f)
        try:   # the state the next checkpoint starts from (ferrata-bridge-checkpoint's --parent-state)
            with open(os.path.join(d, "out", "state.json")) as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = None
        norm = lambda h: str(h).lower().removeprefix("0x")
        if not isinstance(state, dict) or state.get("tip_id") != int(tip) \
                or norm(state.get("digest")) != norm(proved["new_state"]):
            return ("realblocks-crown is not the chain build ferrata-bridge-checkpoint needs: it wrote no state.json whose "
                    "digest is the proven journal's new state (FERRATA_LEZ_TAG=v0.4.0 deploy/testnet/checkpoint-chain/build.sh)")
        bad = os.path.join(d, "bad-state.json")
        with open(bad, "w") as f:
            f.write('{"tip_id": "not a state"}\n')
        code, out = run(args + ["--out", os.path.join(d, "out-bad"), "--parent-state", bad], timeout=300, both=True)
        if code == 0 or "--parent-state" not in out:
            return ("realblocks-crown is not the chain build ferrata-bridge-checkpoint needs: it did not refuse a malformed "
                    "--parent-state file (FERRATA_LEZ_TAG=v0.4.0 deploy/testnet/checkpoint-chain/build.sh)")
        return ""
    except (OSError, ValueError, KeyError) as e:
        return f"realblocks-crown could not be checked against the record: {type(e).__name__}: {e}"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def gate_rule_b(root, a):
    run = RUN_B
    load = lambda rel: json.loads(read(root, f"{run}/{rel}"))
    try:
        manifest, params, identity = load("manifest.json"), load("params.json"), load("identity.json")
        vault, burns = load("vault-checks.json"), load("checkpoint/burns.json")
        meta = load(f"checkpoint/zone-{burns['parent_tip']}-{burns['tip']}.json")
        journal = read(root, f"{run}/checkpoint/receipts/journal.hex").strip().removeprefix("0x")
    except (FileNotFoundError, ValueError, KeyError) as e:
        return "FAIL", f"the v0.4.0 bridge run's records are incomplete ({type(e).__name__}: {e})"
    # This gate rechecks the original, explicitly historical pre-F-1 round trip. Current deployments use
    # checkpoint_records() and must never take this record's image ids or binary hashes.
    ck = pre_f1_checkpoint_records(root)
    problems = []
    stages = manifest.get("stages", {})
    missing = [s for s in ("submit", "finalizeAttested", "release-0", "release-1")
               if not stages.get(s) or stages[s][-1].get("status") != "0x1"]
    if missing:
        problems.append("not mined: " + ", ".join(missing))
    if params.get("checkpointImageIdB") != ck["checkpoint_b_lez040"][0] or params.get("releaseImageId") != RELEASE_31:
        problems.append("the run's vault does not pin checkpoint_b_lez040 and release_31")
    if not re.fullmatch(r"[0-9a-f]{64}", str(identity.get("forkDigest", ""))):
        problems.append("the run's identity has no fork digest (not a 0.4.0-rc.2 zone)")
    if journal != meta.get("journal") or not journal:
        problems.append("the checkpoint receipt's journal is not the native run's")
    if vault.get("burnRootAccepted") is not True or str(vault.get("finalState")).lower() != str(meta.get("new_state")).lower():
        problems.append("vault-checks.json: the burn root not accepted, or the final state is not the checkpoint's")
    if str(vault.get("burnRoot")).lower() != str(burns.get("burn_root")).lower():
        problems.append("vault-checks.json: another burn root than burns.json's")
    releases = vault.get("releases") or []
    if len(releases) != len(burns.get("burns", [])) or len(releases) != 2 or not all(int(r.get("paidWei", 0)) > 0 for r in releases):
        problems.append("vault-checks.json: not two paid releases, one per burn")
    if not problems:   # and the record re-checked as verify.py lez040-run-zone-bridge does it: signatures, burns, seals
        why = roundtrip_problems(root, run, ck["checkpoint_b_lez040"][0])
        if why:
            problems.append("verify.py lez040-run-zone-bridge refuses the record: " + why)
    if problems:
        return "FAIL", "the historical pre-F-1 v0.4.0 bridge run: " + "; ".join(problems)
    return "PASS", (f"historical pre-F-1 checkpoint_b_lez040's checkpoint of blocks {meta['first_block']}..={meta['tip']} accepted by the vault; "
                    "both burns released (submit, finalizeAttested, two releases mined); the attestations, burns and "
                    "three Groth16 seals (RISC Zero 3.1.0) re-checked (scripts/verifylib/checks_zone_v040.py)")


def roundtrip_problems(root, record, image_b):
    """scripts/verifylib/checks_zone_v040.py's roundtrip() on the record (RISC Zero 3.1.0's seals): '' or why not."""
    code = ("import sys; sys.path.insert(0, sys.argv[1] + '/scripts')\n"
            "from pathlib import Path\n"
            "try:\n"
            "    from verifylib import checks_zone_v040 as m\n    from verifylib.core import Ctx, CheckFailed\n"
            "    m.roundtrip(Ctx(root=Path(sys.argv[1])), sys.argv[2], sys.argv[3], sys.argv[4], require_release='3.1.0')\n"
            "except Exception as e:\n"
            "    lines = [ln.strip() for ln in str(e).splitlines() if ln.strip()]\n"
            "    print((type(e).__name__ + ': ' if type(e).__name__ != 'CheckFailed' else '')"
            " + '; '.join(lines[:2])[:400]); sys.exit(1)\n")
    rc, out = run([sys.executable, "-I", "-B", "-c", code, root, record, image_b, RELEASE_31], timeout=300)
    return "" if rc == 0 else (out or "it did not run")


POST_F1_REHEARSAL = "vault/results/fork-rehearsal-v040-f1"
DEPLOY_CORE = "vault/script/deploy_core.py"
# The evidence a post-F-1 rehearsal's transcript holds, each on a FERRATA_OK line (the rehearsal's own success marker,
# as fork-rehearsal-31.sh prints them): what the gate requires, and why.
REHEARSAL_EVIDENCE = (
    (re.compile(r"FERRATA_OK .*submitCandidate\(c, prover, seal\).*\bprover (0x[0-9a-fA-F]{40})\b"),
     "submitCandidate(c, prover, seal) naming its prover (the three-argument post-F-1 submission)"),
    (re.compile(r"FERRATA_OK .*\bfinalizeAttested\b"), "finalizeAttested (the checkpoint final)"),
    (re.compile(r"FERRATA_OK .*\brelease \d+ paid\b"), "a release paid"),
    (re.compile(r"FERRATA_OK .*\bclaimOwed\b.*\bpaid \(wei\) [1-9][0-9]*"), "claimOwed paid a positive amount"),
    (re.compile(r"FERRATA_OK .*\bNullifierAlreadyUsed\b"), "a replay refused with NullifierAlreadyUsed"),
)


def gate_post_f1_rehearsal(root, a):
    """V040-REDEPLOY.md §3.7: the post-F-1 deployment (FerrataVaultV040, the current checkpoint programs, the
    three-argument submitCandidate(c, prover, seal), the prover's claimOwed) rehearsed on a Sepolia fork and recorded.
    The record's files are read and checked; nothing is rerun or re-verified."""
    rec = os.path.join(root, POST_F1_REHEARSAL)
    if not os.path.isdir(rec):
        return "FAIL", (f"no post-F-1 fork rehearsal recorded ({POST_F1_REHEARSAL}/): FerrataVaultV040 with the post-F-1 "
                        "checkpoint programs, submitCandidate(c, prover, seal) and the prover's claimOwed have not been "
                        "rehearsed (the pre-F-1 vault/results/fork-rehearsal-v040/ is history)")
    try:
        params = json.loads(read(root, f"{POST_F1_REHEARSAL}/params.json"))
        deployment = json.loads(read(root, f"{POST_F1_REHEARSAL}/deployment.json"))
        deploy_txt = read(root, f"{POST_F1_REHEARSAL}/deploy.txt")
        transcript = read(root, f"{POST_F1_REHEARSAL}/transcript.txt")
        read(root, f"{POST_F1_REHEARSAL}/README.md")
        import runpy
        core = runpy.run_path(os.path.join(root, DEPLOY_CORE))
    except (FileNotFoundError, ValueError) as e:
        return "FAIL", f"{POST_F1_REHEARSAL}: incomplete ({type(e).__name__}: {e})"
    if not isinstance(params, dict) or not isinstance(deployment, dict):
        return "FAIL", f"{POST_F1_REHEARSAL}: params.json and deployment.json must be JSON objects"
    stop, problems = core["Stop"], []
    # params.json, as deploy_core.py's Run.check() checks parameters before anything is sent
    b, ca, r = (str(params.get(k, "")).lower() for k in ("checkpointImageIdB", "checkpointImageIdA", "releaseImageId"))
    try:
        core["programs"](b, ca, r)
    except stop as e:
        problems.append(f"params.json: deploy_core.py refuses its programs ({e})")
    ck = checkpoint_records(root)
    want = (ck.get("checkpoint_b_lez040", ("",))[0], ck.get("checkpoint_lez040", ("",))[0], RELEASE_31)
    if not want[0] or (b, ca, r) != want:
        problems.append(f"params.json pins {(b, ca, r)}, not the post-F-1 checkpoint_b_lez040, checkpoint_lez040 and "
                        f"release_31 {want}")
    if core["vault_contract"](b) != "FerrataVaultV040":
        problems.append("params.json: deploy_core.py would not deploy FerrataVaultV040 for its rule (B) program")
    for k in ("lezConfigId", "genesisState"):
        if not re.fullmatch(r"0x[0-9a-fA-F]{64}", str(params.get(k, ""))) or int(params[k], 16) == 0:
            problems.append(f"params.json: {k} is not 32 nonzero bytes")
    n, tm = params.get("nMin"), params.get("tMin")
    if not (isinstance(n, int) and isinstance(tm, int) and not isinstance(n, bool) and 1 <= tm <= n):
        problems.append(f"params.json: nMin {n!r}, tMin {tm!r}: not 1 <= tMin <= nMin")
    c, vault = params.get("lezConfig"), ""
    try:
        cid = core["config_id"](c)
    except (stop, KeyError, TypeError, ValueError) as e:
        cid = None
        problems.append(f"params.json: deploy_core.py refuses its lezConfig ({type(e).__name__}: {e})")
    if cid is not None:
        vault = str(c["vault"]).lower()
        if cid != str(params.get("lezConfigId", "")).lower():
            problems.append(f"params.json: lezConfigId is not the hash of lezConfig ({cid})")
        if int(c["evmChainId"]) != int(core["CHAIN"]):
            problems.append(f"params.json: lezConfig names chain {c['evmChainId']}, not Sepolia ({core['CHAIN']})")
        if str(c.get("bridgeImageId", "")).lower() not in core["LEZ040_BRIDGES"]:
            problems.append(f"params.json: lezConfig.bridgeImageId {c.get('bridgeImageId')} is not a recorded LEZ v0.4.0 "
                            "bridge build, the only kind deploy_core.py pairs with checkpoint_b_lez040")
    # deployment.json (forge's record of the deployment) and deploy.txt (the deploy tool's read-back of the vault's code)
    if (str(deployment.get("chainId")) != str(core["CHAIN"]) or deployment.get("complete") is not True
            or not vault or str(deployment.get("vault", "")).lower() != vault):
        problems.append(f"deployment.json: not a complete Sepolia deployment with its vault at lezConfig.vault "
                        f"({deployment.get('vault')}, chain {deployment.get('chainId')}, complete {deployment.get('complete')})")
    if not re.search(r"^\s*vault contract\s+FerrataVaultV040\s*$", deploy_txt, re.MULTILINE):
        problems.append("deploy.txt: the read-back does not name the vault's contract FerrataVaultV040")
    # transcript.txt: the round trip on that vault, from the rehearsal's own success lines
    lines = [line.strip() for line in transcript.splitlines() if line.strip()]
    if not lines or not lines[-1].endswith("FORK REHEARSAL 31 OK"):
        problems.append("transcript.txt does not end with FORK REHEARSAL 31 OK")
    if any("STOP:" in line for line in lines):
        problems.append("transcript.txt has a STOP line")
    # One FERRATA_OK message at a time: fork-rehearsal-31.sh joins a forge step's messages on one line, and the script
    # logs expected refusals as FERRATA_OK too ("... refused as expected"), so a pattern may not reach across them.
    messages = ["FERRATA_OK " + part.strip() for line in lines for part in line.split("FERRATA_OK ")[1:]]
    found = {}
    for pattern, what in REHEARSAL_EVIDENCE:
        hit = next((m for m in map(pattern.match, messages) if m), None)
        if hit is None:
            problems.append(f"transcript.txt shows no {what}")
        found[what] = hit
    submit = found[REHEARSAL_EVIDENCE[0][1]]
    claim = found[REHEARSAL_EVIDENCE[3][1]]
    if submit and claim and submit.group(1).lower() not in claim.group(0).lower():
        problems.append(f"transcript.txt: claimOwed is not the submission's prover's ({submit.group(1)})")
    if problems:
        return "FAIL", f"{POST_F1_REHEARSAL}: " + "; ".join(problems)
    return "PASS", (f"{POST_F1_REHEARSAL} (a record check, not a rerun): params.json passes deploy_core.py's checks with the "
                    "post-F-1 programs and release_31; FerrataVaultV040 deployed at lezConfig.vault; submission with its "
                    "prover, finalisation, a release, the prover's claimOwed and a refused replay in the transcript")


ATTEST_RUN = "e2e/runs/ci-sequencer-attest-v040"


def gate_private_attest(root, a):
    """CI's own check stage (scripts/ci/sequencer-attest.sh check, LEZ v0.4.0) on a copy of the v0.4.0 run's record, its
    clock an hour after the record's finalized block (as scripts/ci/test-sequencer-records.sh runs it): every phase as
    designed, the private attestation's row by name among them."""
    rec = os.path.join(root, ATTEST_RUN)
    try:
        fin = json.loads(read(rec, "fresh/check.json"))["finalizedTime"]
    except (FileNotFoundError, ValueError, KeyError):
        return "FAIL", f"no {ATTEST_RUN}/fresh/check.json"
    import datetime
    now = int(datetime.datetime.strptime(fin, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()) + 3600
    copy = os.path.join(a.scratch, "v040-gates-attest-record")
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(rec, copy)
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY")}
    env.update({"FERRATA_CI_NOW": str(now), "FERRATA_CI_LEZ_TAG": "v0.4.0"})
    try:
        p = subprocess.run(["bash", os.path.join(root, "scripts/ci/sequencer-attest.sh"), copy, "check"], env=env,
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "FAIL", f"CI's check stage did not run: {e}"
    finally:
        shutil.rmtree(copy, ignore_errors=True)
    out = p.stdout + p.stderr
    named = '"fresh private attestation (consumer AttestPrivately), real proof" applied' in out
    if p.returncode != 0 or not named or "check: every phase as designed" not in out:
        missing = [l.strip() for l in out.splitlines() if "MISSING" in l][:3]
        return "FAIL", "CI's check stage refuses the v0.4.0 attest record" + (": " + "; ".join(missing) if missing else "")
    return "PASS", ("CI's check stage passes the v0.4.0 attest record: every phase as designed, AttestPrivately applied "
                    "(a real proof, verified by the sequencer)")


GASDROP_ROOTS = ("/var/lib/ferrata", "/opt/ferrata", "/etc/ferrata", "/var/log/ferrata")


def gasdrop_init(setup, scratch, tag, line):
    """ferrata-gasdrop-setup's `init` itself, run offline: the host's roots it writes (GASDROP_ROOTS) moved under a
    throwaway root, the system commands it calls (id, useradd, usermod, chown, install's owner flags, systemd-run) and
    the binaries it runs (cast, r0vm, ferrata-gasdrop, ferrata: `ferrata keys` printing `line` as the relayer's public
    account /0) stand-ins, LEZ tag `tag`. Returns (exit code, /etc/ferrata/gasdrop.env's text or None, the output)."""
    r = tempfile.mkdtemp(prefix="v040-gates-gasdrop-", dir=scratch)
    try:
        stub, binr, etc = os.path.join(r, "stub"), os.path.join(r, "opt/ferrata/bin"), os.path.join(r, "etc/ferrata")
        for d in (stub, binr, etc):
            os.makedirs(d)
        text = setup
        for old in GASDROP_ROOTS:
            text = text.replace(old, r + old)
        real_install = shutil.which("install") or "/usr/bin/install"
        files = {
            os.path.join(stub, "id"): "#!/bin/sh\nexit 0\n",
            os.path.join(stub, "useradd"): "#!/bin/sh\nexit 0\n",
            os.path.join(stub, "usermod"): "#!/bin/sh\nexit 0\n",
            os.path.join(stub, "chown"): "#!/bin/sh\nexit 0\n",
            # the host's owners dropped (here every file is the caller's); the rest as install does it
            os.path.join(stub, "install"): ("#!/usr/bin/env bash\na=()\nwhile [ $# -gt 0 ]; do case \"$1\" in -o|-g) shift 2 ;; "
                                            "*) a+=(\"$1\"); shift ;; esac; done\nexec " + shlex.quote(real_install)
                                            + ' "${a[@]}"\n'),
            # as_gasdrop's sandbox: the command after `--`, as the caller
            os.path.join(stub, "systemd-run"): ('#!/usr/bin/env bash\nwhile [ $# -gt 0 ] && [ "$1" != -- ]; do shift; done\n'
                                                'shift\nexec "$@"\n'),
            os.path.join(binr, "cast"): "#!/bin/sh\nprintf '%s\\n' 'Successfully generated a new mnemonic.' 'Phrase:' "
                                        "'test test test test test test test test test test test junk'\n",
            os.path.join(binr, "r0vm"): "#!/bin/sh\necho 0x" + "5a" * 32 + "\n",
            os.path.join(binr, "ferrata-gasdrop"): "#!/bin/sh\nexit 0\n",
            os.path.join(binr, "ferrata"): ("#!/bin/sh\nprintf '%s\\n' 'LEZ public accounts (wallet key tree, /a):' "
                                            + shlex.quote(line) + " 'LEZ private accounts (wallet key tree, /a):' '  /0  0x"
                                            + "ef" * 32 + "'\n"),
            os.path.join(etc, "bridge.env"): "FERRATA_CHAIN_ID=11155111\nFERRATA_VAULT=0x" + "77" * 20 + "\n",
            os.path.join(r, "gasdrop.bin"): "a stand-in guest\n",
            os.path.join(r, "ferrata-gasdrop-setup"): text,
        }
        for path, body in files.items():
            with open(path, "w") as f:
                f.write(body)
            if not path.endswith((".env", ".bin")):
                os.chmod(path, 0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("FERRATA_")}
        env.update(PATH=stub + os.pathsep + env.get("PATH", "/usr/bin:/bin"), FERRATA_LEZ_TAG=tag)
        try:
            p = subprocess.run(["bash", os.path.join(r, "ferrata-gasdrop-setup"), "init", os.path.join(r, "gasdrop.bin"),
                                "1000", "0x" + "12" * 32], env=env, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, None, str(e)
        envf = os.path.join(etc, "gasdrop.env")
        written = open(envf).read() if os.path.isfile(envf) else None
        return p.returncode, written, p.stdout + p.stderr
    finally:
        shutil.rmtree(r, ignore_errors=True)


def gate_gas_drop(root, a):
    setup = read(root, "deploy/testnet/host/bin/ferrata-gasdrop-setup")
    fns = []
    for name in ("relayer_line", "relayer_public", "relayer_initial_key", "relayer_v040_key"):
        count = len(re.findall(r"^" + name + r"\(\) \{", setup, re.MULTILINE))
        if count != 1:   # bash runs the last definition; the one read here must be the only one
            return "FAIL", f"ferrata-gasdrop-setup defines {name} {count} times, not once"
        m = re.search(r"^" + name + r"\(\) \{(?:[^\n]*\}\n|.*?^\}\n)", setup, re.MULTILINE | re.DOTALL)
        if not m:
            return "FAIL", f"ferrata-gasdrop-setup has no {name}"
        fns.append(m.group(0))
    rid, key = "0x" + "ab" * 32, "00" + "cd" * 32
    problems = []
    # (the line, what init reads from it: the id, the key, and on v0.4.0 the key or a refusal)
    for line, want in ((f"  /0  {rid}  initial key {key}", (rid, key, key)), (f"  /0  {rid}", (rid, "", "refused")),
                       (f"  /0  {rid}  initial key 01{key[2:]}", (rid, "01" + key[2:], "refused"))):
        fake = os.path.join(a.scratch, "v040-gates-ferrata")
        with open(fake, "w") as f:   # `ferrata keys` as cli/src/main.rs prints it
            f.write("#!/bin/sh\nprintf '%s\\n' 'LEZ public accounts (wallet key tree, /a):' '" + line + "'"
                    " 'LEZ private accounts (wallet key tree, /a):' '  /0  0x" + "ef" * 32 + "'\n")
        os.chmod(fake, 0o755)
        script = ('as_gasdrop() { "$@"; }; BIN="$1"; B="$1"; ' + "".join(fns)
                  + 'mv "$BIN/v040-gates-ferrata" "$BIN/ferrata"; '
                  + 'v="$(relayer_v040_key 2>/dev/null)" || v=refused; '
                  + 'echo "$(relayer_public) $(relayer_initial_key) $v"; rm -f "$BIN/ferrata"')
        p = subprocess.run(["bash", "-c", "set -euo pipefail; " + script, "g", a.scratch], capture_output=True, text=True,
                           timeout=30)
        words = p.stdout.split()
        got = (tuple(words) if len(words) == 3 else (words[0], "", words[1]) if len(words) == 2 else None) \
            if p.returncode == 0 else None
        if got != want:
            problems.append(f"from {line.strip()!r} the setup reads {got}, not {want}")
    # init itself, with stand-ins: what it records from each line on each tag (the key, None: no key line, or a refusal
    # before /etc/ferrata/gasdrop.env is written)
    for tag, line, want in (("v0.4.0", f"  /0  {rid}  initial key {key}", key), ("v0.4.0", f"  /0  {rid}", "refused"),
                            ("v0.4.0", f"  /0  {rid}  initial key 01{key[2:]}", "refused"),
                            ("v0.4.0-rc3", f"  /0  {rid}", None), ("v0.4.0-rc3", f"  /0  {rid}  initial key {key}", None)):
        code, written, out = gasdrop_init(setup, a.scratch, tag, line)
        if code is None:
            problems.append(f"init on {tag} did not run: {out}")
            continue
        lines = (written or "").splitlines()
        keys = [ln.split("=", 1)[1] for ln in lines if ln.startswith("FERRATA_RELAYER_LEZ_INITIAL_KEY=")]
        if want == "refused":
            got = "refused" if code != 0 and written is None else (f"exit {code}, initial key {keys or None}"
                                                                   if written is not None else f"exit {code}")
        elif code != 0 or f"FERRATA_RELAYER_LEZ_ACCOUNT={rid}" not in lines:
            got = f"exit {code}" + ("" if written is None else ", no FERRATA_RELAYER_LEZ_ACCOUNT=" + rid)
        else:
            got = keys[0] if len(keys) == 1 else None if not keys else f"{len(keys)} initial keys"
        if got != want:
            tail = [ln.strip() for ln in out.splitlines() if ln.strip()][-1:] if code else []
            problems.append(f"init on {tag} from {line.strip()!r} records {got!r}, not {want!r}"
                            + (f" ({tail[0]})" if tail else ""))
    if problems:
        return "FAIL", "; ".join(problems)
    return "PASS", ("init itself (run with stand-ins) records the relayer's typed initial key on v0.4.0 (--to-pk), refuses "
                    "a missing or malformed one before writing its configuration, and on rc3 records none")


WEB_REQUIRED = ("build/index.html", "explorer/index.html", "explorer/config.json", "wallet/index.html", "wallet/config.json")
def _package_json(rel):   # install-web.sh's `-name 'package*.json'`, at any depth
    base = rel.rsplit("/", 1)[-1]
    return base.startswith("package") and base.endswith(".json")


# The site archive's parts and where this tree keeps each (deploy/testnet/README.md, Artifacts: packed from this tree),
# with the files install-web.sh serves from it: (archive prefix, tree directory, is a file under it served?).
SITE_PARTS = (
    ("build/", "deploy/testnet/web/build/", lambda rel: True),
    ("explorer/", "deploy/testnet/web/explorer/", lambda rel: not rel.startswith("test/") and rel != "package.json"),
    ("wallet/", "deploy/testnet/web/wallet/", lambda rel: not rel.startswith("test/")
     and rel.rsplit("/", 1)[-1] not in ("README.md", "build.sh", "entry.js") and not _package_json(rel)),
    ("msg/", "deploy/testnet/web/msg/", lambda rel: not rel.startswith("test/") and rel.rsplit("/", 1)[-1] != "README.md"
     and not _package_json(rel)),
    ("names/js/", "names/js/", lambda rel: not rel.startswith("test/") and rel.endswith((".js", ".mjs"))),
)


def site_dir_problems(root, dirs):
    """Directories the archive declares under a site part that are not directories of this tree's site (an empty one,
    or one where the tree has a file, would make install-web.sh stop half way)."""
    bad = []
    for name in sorted(dirs):
        for pre, tree, _ in SITE_PARTS:
            if (name + "/").startswith(pre) and len(name) + 1 > len(pre):
                if not os.path.isdir(os.path.join(root, tree, name[len(pre):])):
                    bad.append(name)
                break
    return [f"directories that are not this tree's: {', '.join(bad[:5])}{' ...' if len(bad) > 5 else ''} ({len(bad)})"] if bad else []


def site_problems(root, t, by_name):
    """The archive against this tree's site: each file it holds under a part is this tree's, byte for byte; it holds no
    file outside the parts; and every file install-web.sh would serve from a part it carries is there (an rc3 archive,
    packed from an rc3 tree, differs in the files the port changed)."""
    problems, differ, absent, outside = [], [], [], []
    present = set()
    for name, member in sorted(by_name.items()):
        part = next(((pre, tree) for pre, tree, _ in SITE_PARTS if name.startswith(pre)), None)
        if part is None:
            outside.append(name)
            continue
        present.add(part[0])
        local = os.path.join(root, part[1], name[len(part[0]):])
        if not os.path.isfile(local):
            differ.append(f"{name} (not in this tree)")
            continue
        with open(local, "rb") as f:
            if f.read() != t.extractfile(member).read():
                differ.append(name)
    for pre, tree, served in SITE_PARTS:
        base = os.path.join(root, tree)
        if not os.path.isdir(base):
            continue
        if pre not in present:   # a part left out would leave the host serving its old copy
            absent.append(pre)
            continue
        for d, dirs, files in os.walk(base):
            dirs[:] = sorted(x for x in dirs if x != "node_modules")
            for fn in sorted(files):
                rel = os.path.relpath(os.path.join(d, fn), base).replace(os.sep, "/")
                if served(rel) and pre + rel not in by_name:
                    absent.append(pre + rel)
    for label, items in (("files that are not this tree's", differ), ("not part of the site", outside),
                         ("this tree's served files missing", absent)):
        if items:
            problems.append(f"{label}: {', '.join(items[:5])}{' ...' if len(items) > 5 else ''} ({len(items)})")
    return problems


def gate_web(root, a):
    if not a.web:
        return "NOT CHECKED", "give --web TGZ (the v0.4.0 site archive)"
    try:
        with tarfile.open(a.web, "r:gz") as t:
            members = t.getmembers()
            names = {m.name.removeprefix("./") for m in members if m.isfile()}
            members = [m for m in members if m.name not in (".", "./")]   # the root of `tar -C stage .`
            problems = [f"{m.name}: not a plain relative path" for m in members
                        if m.name.startswith("/") or ".." in pathlib.PurePosixPath(m.name).parts or m.issym() or m.islnk()
                        or any(c in ("", ".") for c in m.name.removeprefix("./").rstrip("/").split("/"))]
            # install-web.sh unpacks as root and copies build/ into the web root: plain files and directories only, no
            # file setuid, setgid, sticky or writable by others than its owner
            problems += [f"{m.name}: not a regular file or directory" for m in members if not (m.isfile() or m.isdir())]
            problems += [f"{m.name}: mode {m.mode:o}" for m in members if m.isfile() and m.mode & 0o7002]
            dirs = {m.name.removeprefix("./").rstrip("/") for m in members if m.isdir()}
            problems += site_dir_problems(root, dirs)
            problems += [f"no {n} (a regular file)" for n in WEB_REQUIRED if n not in names]
            by_name = {m.name.removeprefix("./"): m for m in members if m.isfile()}
            for n in WEB_REQUIRED:
                if n in by_name and by_name[n].size == 0:
                    problems.append(f"{n} is empty")
            for n in ("wallet/config.json", "explorer/config.json"):
                if n in by_name and by_name[n].size:
                    try:
                        cfg = json.load(t.extractfile(by_name[n]))
                    except ValueError:
                        cfg = None
                    if not isinstance(cfg, dict):
                        problems.append(f"{n} is not a JSON object")
            problems += site_problems(root, t, by_name)
    except (OSError, tarfile.TarError, ValueError) as e:
        return "FAIL", f"{a.web}: {e}"
    return ("FAIL", "; ".join(problems)) if problems else (
        "PASS", f"{len(names)} files, each this tree's site file byte for byte, none of its served files missing")


GATES = (("selector", gate_selector), ("guest-records", gate_guest_records), ("programs", gate_programs),
         ("publisher-pins", gate_publisher_pins), ("host-binaries", gate_host_binaries),
         ("bridge-binaries", gate_bridge_binaries), ("rule-b-accepted", gate_rule_b),
         ("post-f1-rehearsal", gate_post_f1_rehearsal), ("private-attest", gate_private_attest),
         ("gas-drop", gate_gas_drop), ("web", gate_web))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(HERE)))
    ap.add_argument("--programs")
    ap.add_argument("--art")
    ap.add_argument("--bridge-bin")
    ap.add_argument("--programs31")
    ap.add_argument("--web")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--only", action="append", choices=[name for name, _ in GATES],
                    help="check only this gate (repeatable): deploy.sh bundle runs --only host-binaries")
    a = ap.parse_args()
    a.scratch = os.path.join(a.root, ".scratch")   # the throwaway seed file only; never /tmp
    os.makedirs(a.scratch, exist_ok=True)
    results = []
    for name, gate in GATES:
        if a.only and name not in a.only:
            continue
        try:
            status, detail = gate(a.root, a)
        except Exception as e:   # one gate's crash is that gate's FAIL; the others still report
            status, detail = "FAIL", f"the gate did not finish: {type(e).__name__}: {e}"
        results.append({"gate": name, "status": status, "detail": detail})
    if a.json:
        print(json.dumps(results, indent=1))
    else:
        for r in results:
            print(f"{r['status']:<12} {r['gate']:<16} {r['detail']}")
    ok = all(r["status"] == "PASS" for r in results)
    print(("the selected gates pass (--only: the others were not run)" if ok and a.only else "all gates pass" if ok
           else "NOT READY: the network must not be moved (V040-REDEPLOY.md §2)"), file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
