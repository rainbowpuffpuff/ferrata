#!/usr/bin/env python3
"""The host's install path and its tag-gated tools on LEZ v0.4.1.

    python3 -I deploy/testnet/tests/test_v041_install_paths.py

v0.4.1 is v0.4.0's generation on this path: the same key forms and wallet import, the same vault (FerrataVaultV040)
and checkpoint guests, so each script's v0.4.0 rule takes it — with v0.4.1's own programs and ids
(lez/results/v0.4.1/ids-v0.4.1.tsv), the node release 0.4.0 and its tag recorded on the host — and the gated host
artifacts go through v0.4.1's own build records (the host-binaries gate's --tag v0.4.1 on the workstation,
install_host_art's record check on the host), which refuse naming the records until a v0.4.1 one is committed, never
falling back to v0.4.0's or rc3's:
- install.sh writes payer.key.tag and the gateway's FERRATA_LEZ_TAG line and /etc/ferrata/lez-tag on v0.4.1 too (an
  unmarked rc3 key is refused; without the record and the line a v0.4.1 host's gateway falls back to rc3 mode and its
  clients would read the network as a LEZ before v0.4.0), and deploy-extra-programs.sh imports the operator key only
  with the matching marker;
- deploy-programs.sh and lez/testnet04/day1.sh take v0.4.1's programs and ids; deploy.sh bundle packs v0.4.1's seven
  programs and its host artifacts through the host-binaries gate with --tag v0.4.1 (the gate's refusal, naming the
  record, stops the bundle until a v0.4.1 build record is committed); provision.sh's fetch and install_host_art
  install and check them against v0.4.1's records;
- ferrata-bridge-configure, ferrata-bridge-start, ferrata-bridge-identity, ferrata-gasdrop-setup and
  ferrata-sweep-published accept v0.4.1 where their v0.4.0 rule applies;
- install-bridge.sh takes the operator's pins on v0.4.1, install-web.sh serves idl/ferrata_bridge.idl.json, and
  web-config.py reads its catalogue record, its bridge entry, the node release and --check on v0.4.1, and writes the
  wallet's zone pin from the host's zone id record (V041-REDEPLOY.md §3.5), refusing to write anything without it.
Every case runs the script's own code — the whole script with stand-ins (ferrata-bridge-start's RPC endpoint, the gas
drop's cast, r0vm and `ferrata keys`, deploy.sh's aws and its host-binaries gate) or the one function or block it
changes, extracted as the deployed script has it — never a real host, network, key or AWS call; scratch stays in
.scratch/. The v0.4.0 and rc3
paths unchanged beside them are test_v040_pins.py, test_lez_tag.py, test_bridge_tag.py, test_web_config.py,
test_install_web.py, test_bridge_start.py and test_gateway_gasdrop.py's.
"""
import base64
import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import warnings
from contextlib import redirect_stdout
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
SCRATCH = ROOT / ".scratch"
INSTALL = TESTNET / "install.sh"
EXTRA = TESTNET / "deploy-extra-programs.sh"
PROGRAMS = TESTNET / "deploy-programs.sh"
DEPLOY = TESTNET / "deploy.sh"
PROVISION = TESTNET / "provision.sh"
DAY1 = ROOT / "lez/testnet04/day1.sh"
CONFIGURE = TESTNET / "host/bin/ferrata-bridge-configure"
IDENTITY = TESTNET / "host/bin/ferrata-bridge-identity"
BRIDGE_START = TESTNET / "host/bin/ferrata-bridge-start"
GASDROP = TESTNET / "host/bin/ferrata-gasdrop-setup"
WEB_CONFIG = TESTNET / "web-config.py"
INSTALL_WEB = TESTNET / "install-web.sh"
IDS = ROOT / "lez/results/v0.4.1/ids-v0.4.1.tsv"
RC3 = {"ferrata_lez.bin": "ddfde69bea89a5b882f55266fcb4b7c887df7debc1c9d4972d8ebea5a72eaad9",
       "ferrata_bridge_b1.bin": "537cbe7a4c6900419b54e556b9741a9e37d86adf53f5e65683aa2b22c8e9a036",
       "ferrata_holdings.bin": "504a67c071a103b5d99de10163ae97f925151b09b59c49048e50f3d315b710c5",
       "ferrata_consumer.bin": "d02e4aa394f73702fec3e9983f32e8c9743dbaa1a41d2d705fc06f1b63e94ca5"}
# The binaries the host-binaries gate checks in ART_DIR (v040-gates.py's HOST_BINARIES, kept here beside the names
# this file's own cases stage)
HOST_BINARIES = ("ferrata-day1", "ferrata-updater", "attest-monitor", "ferrata", "ferrata-relayer", "ferrata-gasdrop",
                 "seqnet-fund")


def v041_records():
    """lez/results/v0.4.1/ids-v0.4.1.tsv: {guest: (image_id with 0x, binary_sha256)}."""
    out = {}
    for line in IDS.read_text().splitlines()[1:]:
        c = line.split("\t")
        out[c[0]] = (c[1], c[2])
    return out


def run_bash(text, env=None, timeout=60):
    """A script's own extracted block under bash, as its script runs it (set -euo pipefail). stdin is /dev/null: bash
    reads ~/.bashrc when its stdin is a network socket, which could put the machine's own tools before the stand-ins."""
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + text], env=env, capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


class Temporary(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="test-v041-install-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()


class InstallKeys(Temporary):
    """install.sh's key loop: on v0.4.1, as on v0.4.0, a newly generated payer.key gets a payer.key.tag naming the tag
    and a key without that exact marker is refused (an rc3 private key is not a v0.4.1 public-account secret); rc3
    neither writes nor requires the marker."""

    def loop(self):
        m = re.search(r"^for k in faucet operator; do\n.*?^done\n", INSTALL.read_text(), re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        return m.group(0)

    def install_keys(self, tag, marked=None, fresh=False):
        """(exit status, stderr) of the loop on a scratch host: MARKED is payer.key.tag's contents, None for none, and
        FRESH makes the (stub) keygen run by leaving no payer.key."""
        n = len([q for q in self.d.iterdir()])   # a fresh scratch host per call
        data, opt, stub = self.d / f"data-{n}", self.d / f"opt-{n}", self.d / f"stub-{n}"
        for k in ("faucet", "operator"):
            if not fresh:
                (data / "keys" / k).mkdir(parents=True, exist_ok=True)
                (data / "keys" / k / "payer.key").write_text("a key\n")
                if marked is not None:
                    (data / "keys" / k / "payer.key.tag").write_text(marked + "\n")
        (opt / "bin").mkdir(parents=True, exist_ok=True)
        (stub).mkdir(exist_ok=True)
        keygen = opt / "bin" / "ferrata-day1"
        keygen.write_text('#!/bin/sh\n[ "$1" = keygen ] && { mkdir -p "$3"; : > "$3/payer.key"; }\n')
        keygen.chmod(0o755)
        chown = stub / "chown"
        chown.write_text("#!/bin/sh\nexit 0\n")
        chown.chmod(0o755)
        script = (f'set -euo pipefail\nas_ferrata() {{ "$@"; }}\nOPT="{opt}"\nDATA="{data}"\nLEZ_TAG="{tag}"\n'
                  + self.loop())
        r = run_bash(script, env={**os.environ, "PATH": str(stub) + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")})
        return r, data

    def test_v041_marks_and_refuses(self):
        r, data = self.install_keys("v0.4.1", fresh=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        for k in ("faucet", "operator"):
            self.assertEqual((data / "keys" / k / "payer.key.tag").read_text(), "v0.4.1\n", k)
        for marked in (None, "v0.4.0", "v0.4.0-rc3"):
            with self.subTest(marked=marked):
                r, _ = self.install_keys("v0.4.1", marked=marked)
                self.assertEqual(r.returncode, 1)
                self.assertIn(f"payer.key was not made for LEZ v0.4.1", r.stderr)
        r, data = self.install_keys("v0.4.1", marked="v0.4.1")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_rc3_and_v040_unchanged(self):
        r, data = self.install_keys("v0.4.0-rc3", fresh=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(list(data.rglob("payer.key.tag")), "rc3 wrote a marker")
        r, _ = self.install_keys("v0.4.0-rc3")   # an unmarked rc3 key is fine on rc3
        self.assertEqual(r.returncode, 0)
        r, data = self.install_keys("v0.4.0", fresh=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((data / "keys/faucet/payer.key.tag").read_text(), "v0.4.0\n")


class InstallGateway(Temporary):
    """install.sh's gateway section: on v0.4.1, as on v0.4.0, the gateway's env names the tag and /etc/ferrata/lez-tag
    records it (so a command run by hand without FERRATA_LEZ_TAG takes v0.4.1, and the gateway serves getZoneId); on
    rc3 neither is written; an older tag's line and record are brought to the host's tag."""

    def section(self):
        text = INSTALL.read_text()
        m = re.search(r"^# ---- gateway ---+\n.*?^# ---- site", text, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        etc = self.d / f"etc/ferrata-{len(list(self.d.iterdir()))}"   # a fresh host per run
        etc.mkdir(parents=True)
        return m.group(0).replace("/etc/ferrata/gateway.env", str(etc / "gateway.env")) \
                        .replace("/etc/ferrata/lez-tag", str(etc / "lez-tag")), etc

    def run_section(self, tag, gateway_env=None, record=None):
        section, etc = self.section()
        if gateway_env is not None:
            (etc / "gateway.env").write_text(gateway_env)
        if record is not None:
            (etc / "lez-tag").write_text(record)
        return run_bash(f'LEZ_TAG="{tag}"\n' + section), etc

    def test_v041_writes_the_line_and_the_record(self):
        r, etc = self.run_section("v0.4.1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((etc / "gateway.env").read_text(), "FERRATA_LEZ_TAG=v0.4.1\n")
        self.assertEqual((etc / "lez-tag").read_text(), "v0.4.1\n")

    def test_v041_replaces_an_older_line_and_record(self):
        r, etc = self.run_section("v0.4.1", gateway_env="FERRATA_LEZ_TAG=v0.4.0\nOTHER=x\n",
                                  record="v0.4.0\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((etc / "gateway.env").read_text(), "FERRATA_LEZ_TAG=v0.4.1\nOTHER=x\n")
        self.assertEqual((etc / "lez-tag").read_text(), "v0.4.1\n")

    def test_v040_and_rc3_unchanged(self):
        r, etc = self.run_section("v0.4.0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((etc / "gateway.env").read_text(), "FERRATA_LEZ_TAG=v0.4.0\n")
        self.assertEqual((etc / "lez-tag").read_text(), "v0.4.0\n")
        r, etc = self.run_section("v0.4.0-rc3", gateway_env="")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((etc / "gateway.env").read_text(), "")
        self.assertFalse((etc / "lez-tag").exists(), "rc3 wrote a tag record")


class ExtraProgramsImport(Temporary):
    """deploy-extra-programs.sh imports the operator key on v0.4.1 only when payer.key.tag names v0.4.1 exactly (as on
    v0.4.0; an unmarked rc3 key is never imported with --secret); on rc3 there is no marker to check."""

    def guard(self, tag, marked):
        m = re.search(r'^  case "\$LEZ_TAG" in\n    v0\.4\.0\|v0\.4\.1\)\n.*?^  esac\n', EXTRA.read_text(),
                      re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        data = self.d / f"data-{len(list(self.d.iterdir()))}"
        (data / "keys/operator").mkdir(parents=True)
        (data / "keys/operator/payer.key").write_text("a key\n")
        if marked is not None:
            (data / "keys/operator/payer.key.tag").write_text(marked + "\n")
        return run_bash(f'DATA="{data}"\nLEZ_TAG="{tag}"\n' + m.group(0))

    def test_v041(self):
        for marked, ok in ((None, False), ("v0.4.0", False), ("v0.4.0-rc3", False), ("v0.4.1", True)):
            with self.subTest(marked=marked):
                r = self.guard("v0.4.1", marked)
                self.assertEqual(r.returncode, 0 if ok else 1, r.stderr)
                if not ok:
                    self.assertIn("refusing to import operator/payer.key on v0.4.1", r.stderr)

    def test_rc3_and_v040_unchanged(self):
        self.assertEqual(self.guard("v0.4.0-rc3", None).returncode, 0)   # no marker needed on rc3
        self.assertEqual(self.guard("v0.4.0", "v0.4.0").returncode, 0)
        r = self.guard("v0.4.0", None)
        self.assertEqual(r.returncode, 1)
        self.assertIn("on v0.4.0 without payer.key.tag", r.stderr)


class Publish(Temporary):
    """deploy-programs.sh publish on v0.4.1: programs.json names ferrata_attestation and ferrata_bridge (this tree's
    bridge, not B1) with lez/results/v0.4.1/ids-v0.4.1.tsv's ids and sha256s; rc3's B1 entry is unchanged."""

    def publish(self, tag):
        m = re.search(r"<<'EOF'\n(import json, os, sys\nkeys, state, out, tag = .*?)\nEOF\n", PROGRAMS.read_text(),
                      re.DOTALL)
        self.assertIsNotNone(m)
        keys, state, status = self.d / "keys", self.d / "state", self.d / "status"
        for p in (keys, state, status):
            p.mkdir()
        (keys / "accounts.json").write_text(json.dumps({"program": {"header": "P" * 44}, "bridge": {"header": "B" * 44}}))
        r = subprocess.run([sys.executable, "-I", "-c", m.group(1), str(keys), str(state), str(status / "programs.json"), tag],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((status / "programs.json").read_text())

    def test_v041(self):
        rec = v041_records()
        d = self.publish("v0.4.1")
        self.assertEqual(d["lez"], "v0.4.1")
        self.assertEqual(sorted(d["programs"]), ["ferrata_attestation", "ferrata_bridge"])
        self.assertEqual((d["programs"]["ferrata_bridge"]["image_id"], d["programs"]["ferrata_bridge"]["binary_sha256"]),
                         rec["ferrata_bridge"])
        self.assertEqual((d["programs"]["ferrata_attestation"]["image_id"],
                          d["programs"]["ferrata_attestation"]["binary_sha256"]), rec["ferrata_lez"])
        self.assertIn("lez/results/v0.4.1", d["programs"]["ferrata_bridge"]["note"])

    def test_rc3_unchanged(self):
        d = self.publish("v0.4.0-rc3")
        self.assertEqual(sorted(d["programs"]), ["ferrata_attestation", "ferrata_bridge_b1"])
        self.assertEqual(d["programs"]["ferrata_bridge_b1"]["binary_sha256"], RC3["ferrata_bridge_b1.bin"])


class ProgramsDir(Temporary):
    """deploy-programs.sh programs_dir gives the day-one kit this tree's bridge program on v0.4.1 (as on v0.4.0; rc3's
    B1 build on rc3) and runs the loader-cap guard on the v0.4.1 path only."""

    def programs_dir(self, tag):
        m = re.search(r"^programs_dir\(\) \{.*?^\}\n", PROGRAMS.read_text(), re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        repo = self.d / ("repo-" + tag)
        limits = repo / "lez/scripts/load-limits.py"
        limits.parent.mkdir(parents=True, exist_ok=True)
        log = self.d / ("install-" + tag + ".log")
        limits.write_text("import sys\nopen(sys.argv[1], 'a').write(' '.join(sys.argv[2:]) + chr(10))\n")
        stub = self.d / ("stub-" + tag)
        stub.mkdir(exist_ok=True)
        install = stub / "install"
        install.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\n')
        install.chmod(0o755)
        env = {**os.environ, "PATH": str(stub) + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
               "LEZ_TAG": tag, "REPO": str(repo), "DATA": str(self.d),
               "FERRATA_DAY1_PROGRAMS": str(self.d / "kit"), "INSTALL_LOG": str(log)}
        r = run_bash(m.group(0) + "programs_dir", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = log.read_text().splitlines()
        return [c for c in calls if c.endswith("kit/ferrata_bridge.bin")], calls

    def test_v041(self):
        bridges, calls = self.programs_dir("v0.4.1")
        self.assertEqual(bridges, ["-m 644 /opt/ferrata/programs/ferrata_bridge.bin " + str(self.d / "kit/ferrata_bridge.bin")])
        self.assertIn(str(self.d / "kit"), " ".join(calls))   # the loader-cap guard ran on the kit's programs

    def test_v040_and_rc3_unchanged(self):
        self.assertEqual(self.programs_dir("v0.4.0")[0],
                         ["-m 644 /opt/ferrata/programs/ferrata_bridge.bin " + str(self.d / "kit/ferrata_bridge.bin")])
        self.assertEqual(self.programs_dir("v0.4.0-rc3")[0],
                         ["-m 644 /opt/ferrata/programs/ferrata_bridge_b1.bin " + str(self.d / "kit/ferrata_bridge.bin")])


class DayOne(Temporary):
    """lez/testnet04/day1.sh checks v0.4.1's builds (lez/results/v0.4.1/ids-v0.4.1.tsv), and rc3's defaults are
    unchanged (v0.4.0's are test_v040_pins.py's DayOneKit)."""

    def constants(self, tag):
        m = re.search(r"^PROGRAM_SHA256=.*?^fi\n", DAY1.read_text(), re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        env = {k: v for k, v in os.environ.items() if k != "FERRATA_LEZ_TAG"}
        env["FERRATA_LEZ_TAG"] = tag
        r = run_bash(m.group(0) + 'echo "$PROGRAM_SHA256 $PROGRAM_IMAGE $BRIDGE_SHA256 $BRIDGE_IMAGE"', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def test_v041(self):
        rec = v041_records()
        self.assertEqual(self.constants("v0.4.1"), [rec["ferrata_lez"][1], rec["ferrata_lez"][0][2:],
                                                    rec["ferrata_bridge"][1], rec["ferrata_bridge"][0][2:]])

    def test_rc3_unchanged(self):
        self.assertEqual(self.constants("v0.4.0-rc3")[:2], [RC3["ferrata_lez.bin"],
                                                            "816d1fef464d25493c5bacf6e97dea288419821bc6ab052f9dd7ed29ee4f03df"])


class Bundle(Temporary):
    """deploy.sh bundle on v0.4.1: the seven programs pinned to lez/results/v0.4.1/ids-v0.4.1.tsv's sha256s (checked
    before anything is uploaded), and the host artifacts taken through the host-binaries gate with --tag v0.4.1 — the
    gate's own refusal (a binary the last v0.4.1 record does not name, or no record at all) stops the bundle before
    anything is packed or uploaded; otherwise the same four artifacts as v0.4.0's are packed with their SHA256SUMS
    and host-art.tar.gz uploaded with them. rc3's path is unchanged (v0.4.0's is test_v040_pins.py's Bundle)."""

    def bundle(self, tag, art=True):
        fake = self.d / "fake-bin"
        fake.mkdir()
        (fake / "aws").write_text('#!/bin/sh\necho "$*" >> "$AWS_LOG"\ncase "$*" in *describe-stacks*) echo bucket-x;; esac\n')
        (fake / "aws").chmod(0o755)
        progs = self.d / ("programs-" + tag)
        progs.mkdir()
        for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer", "ferrata_names",
                  "ferrata_msg", "ferrata_msg_v2"):
            (progs / f"{n}.bin").write_bytes(b"not the build " + n.encode())
        env = {k: v for k, v in os.environ.items() if k not in ("FERRATA_LEZ_TAG", "ART_DIR")}
        env.update({"PATH": f"{fake}:{env['PATH']}", "AWS_LOG": str(self.d / "aws.log"), "PROGRAMS_DIR": str(progs),
                    "TMPDIR": str(self.d), "FERRATA_LEZ_TAG": tag, "FERRATA_LEZ_TAG_FILE": str(self.d / "no-record")})
        if art:
            (self.d / "art").mkdir(exist_ok=True)
            env["ART_DIR"] = str(self.d / "art")
        r = subprocess.run(["bash", str(DEPLOY), "bundle"], env=env, capture_output=True, text=True, timeout=120)
        sums = (progs / "SHA256SUMS").read_text() if (progs / "SHA256SUMS").exists() else None
        return r, sums

    def host_art_block(self):
        """deploy.sh bundle's host-artifact section, extracted as the script has it (its gate call included)."""
        m = re.search(r'^    if \[ "\$LEZ_TAG" = v0\.4\.0 \]; then   # the host artifacts.*?^    fi\n', DEPLOY.read_text(),
                      re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        return m.group(0)

    def run_host_art(self, tag, gate_status=0):
        """The host-artifact section on a scratch tree: a stand-in python3 (exiting GATE_STATUS) records the gate's
        arguments, ART_DIR holds the four stand-in artifacts. Returns (the run, the section's scratch tree, ART_DIR,
        the gate's recorded arguments)."""
        art = self.d / f"art-{tag}-{len(list(self.d.iterdir()))}"
        art.mkdir()
        for n in ("ferrata", "ferrata-gasdrop", "seqnet-fund", "gasdrop.bin"):
            (art / n).write_bytes(b"\x7fELF " + n.encode())
        gate_log = self.d / ("gate-" + tag + ".log")
        stub = self.d / ("stub-" + tag)
        stub.mkdir()
        (stub / "python3").write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{gate_log}"\nexit {gate_status}\n')
        (stub / "python3").chmod(0o755)
        tmp = self.d / ("tmp-" + tag)
        tmp.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in ("LEZ_TAG", "A")}
        env.update({"PATH": str(stub) + os.pathsep + env.get("PATH", "/usr/bin:/bin"), "LEZ_TAG": tag, "A": str(art),
                    "tmp": str(tmp), "HERE": str(TESTNET), "REPO": str(ROOT)})
        return run_bash(self.host_art_block(), env=env), tmp, art, gate_log

    def test_v041_pins_the_seven(self):
        rec = v041_records()
        r, sums = self.bundle("v0.4.1")
        want = {f"{n}.bin": rec[n][1] for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer",
                                                "ferrata_names", "ferrata_msg", "ferrata_msg_v2")}
        self.assertEqual(dict(reversed(l.split("  ", 1)) for l in sums.splitlines()), want)
        self.assertNotEqual(r.returncode, 0)   # the stand-in files are not the builds: refused before anything is uploaded
        self.assertFalse((self.d / "aws.log").exists() and "s3 cp" in (self.d / "aws.log").read_text())

    def test_v041_needs_the_host_artifacts(self):
        """On v0.4.1, as on v0.4.0, the bundle carries the gated host artifacts: without ART_DIR it stops first,
        before anything is asked of AWS or written."""
        r, sums = self.bundle("v0.4.1", art=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ART_DIR", r.stderr)
        self.assertIn("the gated v0.4.1 host artifacts", r.stderr)
        self.assertIsNone(sums)
        self.assertFalse((self.d / "aws.log").exists())

    def test_v041_packs_the_gated_artifacts(self):
        """The gate passing (a stand-in), v0.4.1's section runs it with --tag v0.4.1 and --art on ART_DIR, then packs
        the same four artifacts as v0.4.0's with their SHA256SUMS."""
        r, tmp, art, gate_log = self.run_host_art("v0.4.1")
        self.assertEqual(r.returncode, 0, r.stderr)
        args = gate_log.read_text().splitlines()
        self.assertEqual(args, [f"-I {TESTNET / 'v040-gates.py'} --root {ROOT} --tag v0.4.1 --art {art} "
                                "--only host-binaries"])
        tgz = tmp / "host-art.tar.gz"
        self.assertTrue(tgz.is_file(), "nothing packed")
        out = tmp / "unpacked"
        with tarfile.open(tgz) as t:
            t.extractall(out)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["SHA256SUMS", "ferrata", "ferrata-gasdrop", "gasdrop.bin", "seqnet-fund"])
        sums = dict(reversed(l.split("  ", 1)) for l in (out / "SHA256SUMS").read_text().splitlines())
        self.assertEqual(sums, {n: hashlib.sha256((art / n).read_bytes()).hexdigest()
                                for n in ("ferrata", "ferrata-gasdrop", "seqnet-fund", "gasdrop.bin")})

    def test_v041_a_refusing_gate_packs_nothing(self):
        """The gate refusing stops the section before anything is packed or uploaded (the refusal deploy.sh prints)."""
        r, tmp, _, _ = self.run_host_art("v0.4.1", gate_status=1)
        self.assertEqual(r.returncode, 1)
        self.assertIn("does not pass the host-binaries gate (LEZ v0.4.1's records)", r.stderr)
        self.assertFalse((tmp / "host-art.tar.gz").exists())
        self.assertFalse((tmp / "art").exists(), "something was packed")

    def test_v041_the_gate_s_refusal_names_the_record(self):
        """The real gate, run by the section on this tree (which commits the v0.4.1 build records
        cli/results/v041-box-builds-*), refuses stand-in binaries that no v0.4.1 record names: nothing is packed."""
        art = self.d / "art-real-gate"
        art.mkdir()
        for n in (*HOST_BINARIES, "gasdrop.bin"):   # executable ELF stand-ins: the refusal is the record's
            (art / n).write_bytes(b"\x7fELF " + n.encode())
            (art / n).chmod(0o755)
        tmp = self.d / "tmp-real-gate"
        tmp.mkdir()
        env = {k: v for k, v in os.environ.items() if k != "LEZ_TAG"}
        env.update({"LEZ_TAG": "v0.4.1", "A": str(art), "tmp": str(tmp), "HERE": str(TESTNET), "REPO": str(ROOT)})
        r = run_bash(self.host_art_block(), env=env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("does not pass the host-binaries gate (LEZ v0.4.1's records)", r.stderr)
        self.assertIn("ferrata is not a recorded v0.4.1 build", r.stdout + r.stderr)
        self.assertFalse((tmp / "host-art.tar.gz").exists())
        self.assertFalse((tmp / "art").exists(), "something was packed")

    def test_v041_uploads_the_host_artifacts(self):
        """The bundle uploads host-art.tar.gz on v0.4.1 as on v0.4.0, and never on rc3."""
        m = re.search(r'^    if \[ "\$LEZ_TAG" = v0\.4\.0 \] \|\| \[ "\$LEZ_TAG" = v0\.4\.1 \]; then aws s3 cp "\$tmp/host-art\.tar\.gz".*$\n?',
                      DEPLOY.read_text(), re.MULTILINE)
        self.assertIsNotNone(m)
        log = self.d / "aws-host-art.log"
        for tag in ("v0.4.0", "v0.4.1", "v0.4.0-rc3"):   # rc3's condition is false: no upload
            with self.subTest(tag=tag):
                r = run_bash(f'LEZ_TAG={tag}\ntmp=/the-tmp\nbucket=bucket-x\n'
                             f'aws() {{ printf \'%s\\n\' "$*" >> "{log}"; }}\n' + m.group(0))
                self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log.read_text().splitlines(),
                         ["s3 cp /the-tmp/host-art.tar.gz s3://bucket-x/bundle/host-art.tar.gz"] * 2)

    def test_rc3_unchanged(self):
        r, sums = self.bundle("v0.4.0-rc3")
        self.assertEqual(dict(reversed(l.split("  ", 1)) for l in sums.splitlines()), RC3)
        self.assertNotEqual(r.returncode, 0)
        # rc3's section does nothing: no gate run, nothing packed
        r, tmp, _, gate_log = self.run_host_art("v0.4.0-rc3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(gate_log.exists(), "the gate ran on rc3")
        self.assertFalse((tmp / "host-art.tar.gz").exists(), "something was packed on rc3")


class HostArt(Temporary):
    """provision.sh's install_host_art on v0.4.1: it installs and checks ferrata, ferrata-gasdrop, seqnet-fund and
    gasdrop.bin against v0.4.1's own records (a clients' cli/results/v041-box-builds-*/SHA256SUMS and
    lez/results/v0.4.1/host-binaries.sha256, the records the gate's --tag v0.4.1 mode reads), never v0.4.0's or rc3's:
    with no v0.4.1 record in the fetched tree it refuses naming the records, and a binary no v0.4.1 record names (a
    v0.4.0 build, which only v0.4.0's records name) is refused as unrecorded — nothing installed either way. The
    v0.4.0 and rc3 paths are test_v040_pins.py's HostArtifacts."""

    NAMES = ("ferrata", "ferrata-gasdrop", "seqnet-fund", "gasdrop.bin")

    def install_host_art(self, records):
        """install_host_art on a scratch host whose fetched tree holds RECORDS: "v041" (stand-in v0.4.1 records naming
        the staged binaries), "none" (no v0.4.1 record; v0.4.0's records name the staged binaries: a v0.4.0 build) or
        "other" (a v0.4.1 clients' record naming other builds of them, with v0.4.0's naming the staged ones). Returns
        (exit status, stderr, the installed file names)."""
        m = re.search(r"^install_host_art\(\) \{\n.*?^\}\n", PROVISION.read_text(), re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        art, opt, build, src = (self.d / n for n in ("art", "opt", "build", "src"))
        for q in (opt / "bin", opt / "programs", build, art, src / "ferrata/docs"):
            q.mkdir(parents=True, exist_ok=True)
        for n in self.NAMES:
            (art / n).write_bytes(b"\x7fELF " + n.encode())
        sums = {n: hashlib.sha256((art / n).read_bytes()).hexdigest() for n in self.NAMES}
        (art / "SHA256SUMS").write_text("".join(f"{sums[n]}  {n}\n" for n in self.NAMES))
        subprocess.run(["tar", "-czf", str(self.d / "host-art.tar.gz"), "-C", str(art), *self.NAMES, "SHA256SUMS"],
                       check=True)
        # the fetched tree's records: v0.4.1's as the gate's --tag v0.4.1 mode globs them, v0.4.0's as install_host_art
        # reads them (its else branch), each naming the binaries its side built
        clients = src / "ferrata/cli/results/v041-box-builds-1/SHA256SUMS"
        hosts = src / "ferrata/lez/results/v0.4.1/host-binaries.sha256"
        v040 = src / "ferrata/cli/results/v040-box-builds-4/SHA256SUMS"
        v040hosts = src / "ferrata/lez/results/v0.4.0/host-binaries.sha256"
        if records == "v041":
            clients.parent.mkdir(parents=True, exist_ok=True)
            hosts.parent.mkdir(parents=True, exist_ok=True)
            clients.write_text("".join(f"{sums[n]}  ./tools-v041/{n}\n" for n in self.NAMES[:3]))
            hosts.write_text("".join(f"{'ab' * 32}  {n}\n" for n in ("ferrata-day1", "ferrata-updater")))
        elif records == "other":
            clients.parent.mkdir(parents=True, exist_ok=True)
            clients.write_text("".join(f"{'cd' * 32}  ./tools-v041/{n}\n" for n in self.NAMES[:3]))
        elif records == "superseded":   # -1 names the staged binaries, the later -2 other builds of them
            clients.parent.mkdir(parents=True, exist_ok=True)
            clients.write_text("".join(f"{sums[n]}  ./tools-v041/{n}\n" for n in self.NAMES[:3]))
            later = src / "ferrata/cli/results/v041-box-builds-2/SHA256SUMS"
            later.parent.mkdir(parents=True, exist_ok=True)
            later.write_text("".join(f"{'cd' * 32}  ./tools-v041/{n}\n" for n in self.NAMES[:3]))
        v040.parent.mkdir(parents=True, exist_ok=True)   # the v0.4.0 records name the staged binaries either way
        v040hosts.parent.mkdir(parents=True, exist_ok=True)
        v040.write_text("".join(f"{sums[n]}  ./tools-v040/{n}\n" for n in self.NAMES[:3]))
        v040hosts.write_text("".join(f"{'ef' * 32}  {n}\n" for n in ("ferrata-day1", "ferrata-updater")))
        (src / "ferrata/docs/image-ids.md").write_text(
            f"| gas-drop receipt (`bridge/guests`): `gasdrop_31` | `0x{'22' * 32}` | `{sums['gasdrop.bin']}` |"
            " 230,648 | `33...` |\n")
        env = {k: v for k, v in os.environ.items() if k != "LEZ_TAG"}
        env.update(OPT=str(opt), BUILD=str(build), SRC=str(src), LEZ_TAG="v0.4.1")
        r = run_bash(f'OPT="{opt}"; BUILD="{build}"; SRC="{src}"; ' + m.group(0)
                     + f'install_host_art "{self.d}/host-art.tar.gz"', env=env)
        installed = sorted(q.name for q in (opt / "bin").iterdir()) + sorted(q.name for q in (opt / "programs").iterdir())
        return r, r.stderr, installed

    def test_v041_installs_the_checked_artifacts(self):
        r, err, installed = self.install_host_art("v041")
        self.assertEqual(r.returncode, 0, err)
        self.assertEqual(installed, ["ferrata", "ferrata-gasdrop", "host-art.sha256", "seqnet-fund", "gasdrop.bin"])
        self.assertTrue(os.access(self.d / "opt/bin/seqnet-fund", os.X_OK))

    def test_v041_refuses_without_a_record_naming_it(self):
        """No v0.4.1 record in the fetched tree (only v0.4.0's, naming the staged binaries): refused naming v0.4.1's
        records, never falling back to v0.4.0's."""
        r, err, installed = self.install_host_art("none")
        self.assertEqual(r.returncode, 1)
        self.assertIn("LEZ v0.4.1 has no build record of the host binaries", err)
        self.assertIn("cli/results/v041-box-builds-*/SHA256SUMS", err)
        self.assertIn("gasdrop_31", err)
        self.assertEqual(installed, [], "something was installed")
        self.assertFalse((self.d / "build/host-art").exists(), "what was unpacked is not removed")

    def test_v041_refuses_a_v040_build(self):
        """A binary no v0.4.1 record names (a v0.4.0 build, which v0.4.0's records name): refused as unrecorded, not
        installed."""
        r, err, installed = self.install_host_art("other")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not a committed v0.4.1 build of ferrata", err)
        self.assertEqual(installed, [], "something was installed")
        self.assertFalse((self.d / "build/host-art").exists(), "what was unpacked is not removed")

    def test_v041_refuses_a_superseded_records_build(self):
        """Binaries an earlier v0.4.1 record names, when a later record names other builds of them: refused (the last
        record alone counts, as v0.4.0's path names v040-box-builds-4 alone), not installed."""
        r, err, installed = self.install_host_art("superseded")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not a committed v0.4.1 build of ferrata", err)
        self.assertEqual(installed, [], "something was installed")

    def test_fetch_takes_the_host_artifacts(self):
        """fetch fetches bundle/host-art.tar.gz and hands it to install_host_art on v0.4.1 as on v0.4.0; on rc3 the
        block does nothing (no fetch, no install)."""
        m = re.search(r'^  if \[ "\$LEZ_TAG" = v0\.4\.0 \] \|\| \[ "\$LEZ_TAG" = v0\.4\.1 \]; then   # the gated host artifacts.*?^  fi\n',
                      PROVISION.read_text(), re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        log = self.d / "fetch.log"
        stub = self.d / "bin"
        stub.mkdir()
        (stub / "aws").write_text(f'#!/bin/sh\nprintf \'%s\\n\' "aws $*" >> "{log}"\n')
        (stub / "aws").chmod(0o755)
        script = (f'BUILD="{self.d}"; bucket=bucket-x\n'
                  f'install_host_art() {{ printf \'%s\\n\' "install_host_art $1" >> "{log}"; }}\n' + m.group(0))
        env = {**os.environ, "PATH": str(stub) + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")}
        for tag in ("v0.4.0", "v0.4.1"):
            with self.subTest(tag=tag):
                r = run_bash(f'LEZ_TAG={tag}\n' + script, env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log.read_text().splitlines(), [
            f"aws s3 cp --only-show-errors s3://bucket-x/bundle/host-art.tar.gz {self.d}/host-art.tar.gz",
            f"install_host_art {self.d}/host-art.tar.gz"] * 2)
        before = log.read_text()
        r = run_bash('LEZ_TAG=v0.4.0-rc3\n' + script, env=env)   # rc3: the block does nothing
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log.read_text(), before)


class BridgeRuleIds(Temporary):
    """ferrata-bridge-configure on v0.4.1, as on v0.4.0: the operator names the rule (A)/(B) programs and the release
    id is the prover's table's (rc3's three fixed ids only on rc3), and the vault's parameters are filled from
    sepolia-v040.template.json (both tags are FerrataVaultV040's generation)."""

    def functions(self):
        text = CONFIGURE.read_text()
        fns = [re.search(r"^%s\(\) \{\n.*?^\}\n" % name, text, re.MULTILINE | re.DOTALL)
               for name in ("lez_host_tag", "bridge_rule_ids")]
        self.assertTrue(all(fns))
        return "".join(m.group(0) for m in fns)

    def rule_ids(self, tag, **kw):
        path = self.d / "prover-programs.json"
        path.write_text(json.dumps({"release": ["release.bin", kw.get("table_rel", "0x" + "cc" * 32), "ab" * 32, "release"],
                                    "checkpoint-b": ["checkpoint_b.bin", kw.get("table_b", "0x" + "bb" * 32), "cd" * 32,
                                                     "checkpoint"]}))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FERRATA_CHECKPOINT_IMAGE", "FERRATA_LEZ_TAG"))}
        env.update(FERRATA_LEZ_TAG=tag, FERRATA_LEZ_TAG_FILE=str(self.d / "no-record"),
                   FERRATA_CHECKPOINT_IMAGE_A="0x" + "aa" * 32, FERRATA_CHECKPOINT_IMAGE_B="0x" + "bb" * 32,
                   FERRATA_PROVER_PROGRAMS_JSON=str(path))
        return run_bash(self.functions() + f'bridge_rule_ids "{tag}"', env=env)

    def test_v041_takes_the_prover_table(self):
        r = self.rule_ids("v0.4.1", table_rel="0x" + "dd" * 32)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ["0x" + "aa" * 32, "0x" + "bb" * 32, "0x" + "dd" * 32])

    def test_v041_refusals(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FERRATA_CHECKPOINT_IMAGE", "FERRATA_LEZ_TAG"))}
        env.update(FERRATA_LEZ_TAG="v0.4.1", FERRATA_LEZ_TAG_FILE=str(self.d / "no-record"),
                   FERRATA_PROVER_PROGRAMS_JSON=str(self.d / "no-table"))
        r = run_bash(self.functions() + 'bridge_rule_ids v0.4.1', env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("on LEZ v0.4.0 and v0.4.1, FERRATA_CHECKPOINT_IMAGE_A and FERRATA_CHECKPOINT_IMAGE_B", r.stderr)
        env["FERRATA_CHECKPOINT_IMAGE_A"] = "0x" + "aa" * 32
        env["FERRATA_CHECKPOINT_IMAGE_B"] = "0x" + "bb" * 32
        r = run_bash(self.functions() + 'bridge_rule_ids v0.4.1', env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("program table", r.stderr)

    def test_params_source_names_the_v040_template(self):
        m = re.search(r"python3 -I - .*?<<'EOF' > \"\$B/params\.json\"\n(.*?)\nEOF\n", CONFIGURE.read_text(),
                      re.DOTALL)
        self.assertIsNotNone(m)
        ident, config = self.d / "identity.json", self.d / "config.json"
        ident.write_text(json.dumps({"tip": {"id": 7}, "vaultParams": {"genesisState": "0x00", "nMin": 1, "tMin": 1,
                                                                     "postingTimeframe": 60}}))
        config.write_text(json.dumps({"configId": "0x1234"}))
        r = subprocess.run([sys.executable, "-I", "-", str(ident), str(config), "0x" + "11" * 20, "v0.4.1",
                             "0x" + "aa" * 32, "0x" + "bb" * 32, "0x" + "cc" * 32],
                            input=m.group(1), capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sepolia-v040.template.json", json.loads(r.stdout)["_source"])
        self.assertIn("LEZ v0.4.1", json.loads(r.stdout)["_source"])


class Identity(Temporary):
    """ferrata-bridge-identity on v0.4.1: the bridge is programs.json's ferrata_bridge entry (this tree's program, as
    on v0.4.0; rc3's B1 entry on rc3) and the label names the node release the tag runs (Logos Blockchain 0.4.0)."""

    def identity(self, tag):
        loader = importlib.machinery.SourceFileLoader("identity_under_test", str(IDENTITY))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        programs = self.d / "programs.json"
        programs.write_text(json.dumps({
            "programs": {"ferrata_attestation": {"program_account": "1" * 44, "image_id": "0x11"},
                         "ferrata_bridge_b1": {"program_account": "2" * 44, "image_id": "0x22"},
                         "ferrata_bridge": {"program_account": "3" * 44, "image_id": "0xb6"}},
            "instances": {"sepolia": {"instance_id": "33" * 32, "checkpoint": "44" * 32}}}))
        channel = {"accredited_keys": ["55" * 32], "posting_timeframe": 60, "config_tip_hash": "66" * 32,
                   "configuration_threshold": 1}

        def get(path):
            return channel if path.startswith("/channel/") else {"fork_digest": "77" * 32}

        def rpc(method, params):
            if method == "getLastBlockId":
                return 7
            raw = bytearray(73)
            raw[:8] = (7).to_bytes(8, "little")
            raw[40:72] = bytes.fromhex("88" * 32)
            raw[-1] = 2
            return base64.b64encode(raw).decode()

        out = self.d / "identity.json"
        env = {k: v for k, v in os.environ.items() if k != "FERRATA_LEZ_TAG"}
        env["FERRATA_LEZ_TAG"] = tag
        with warnings.catch_warnings(), \
                mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(module, "get", side_effect=get), mock.patch.object(module, "rpc", side_effect=rpc), \
                mock.patch.object(module, "PROGRAMS", str(programs)), \
                mock.patch.object(sys, "argv", [str(IDENTITY), "--out", str(out)]), redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore", ResourceWarning)
            module.main()
        return json.loads(out.read_text())

    def test_v041(self):
        identity = self.identity("v0.4.1")
        self.assertEqual(identity["label"],
                         "ferrata-testnet: LEZ v0.4.1 on Logos Blockchain 0.4.0, one sequencer (AWS)")
        self.assertEqual(identity["bridge"]["imageId"], "0xb6")

    def test_rc3_unchanged(self):
        identity = self.identity("v0.4.0-rc3")
        self.assertEqual(identity["label"],
                         "ferrata-testnet: LEZ v0.4.0-rc3 on Logos Blockchain 0.3.5-rc.1, one sequencer (AWS)")
        self.assertEqual(identity["bridge"]["imageId"], "0x22")


class Rpc(http.server.BaseHTTPRequestHandler):
    """ferrata-bridge-start's endpoint stand-in: Sepolia, the vault's code and slot 2, funded addresses."""

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method, params = q["method"], q.get("params", [])
        if method == "eth_chainId":
            result = hex(11155111)
        elif method == "eth_blockNumber":
            result = hex(100)
        elif method == "eth_getCode":
            result = "0x6000" if not params or int(params[1], 16) >= 100 else "0x"
        elif method == "eth_getStorageAt":
            result = "0x" + "42" * 32
        elif method == "eth_getBalance":
            result = "0x1"
        else:
            result = None
        if result is None:
            self.send_error(500, method)
            return
        body = json.dumps({"jsonrpc": "2.0", "id": q["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class BridgeStart(unittest.TestCase):
    """ferrata-bridge-start on v0.4.1, as on v0.4.0 (the same vault generation): the checkpoint-fee recipient is
    required and the relayer's gas ceiling checked; on rc3 neither is."""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(exist_ok=True)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Rpc)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.rpc = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="test-v041-bridge-start-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)
        bridge = self.d / "bridge"
        bridge.mkdir()
        (bridge / "params.json").write_text(json.dumps({"vault": "0x" + "19" * 20, "lezConfigId": "0x" + "42" * 32}))
        (bridge / "config.json").write_text(json.dumps({"vault": "0x" + "19" * 20}))
        (bridge / "addresses.json").write_text(json.dumps({"watcher": "0x" + "11" * 20, "relayer": "0x" + "22" * 20}))
        stub = self.d / "bin/systemctl"
        stub.parent.mkdir()
        stub.write_text('#!/bin/sh\nexit 0\n')
        stub.chmod(0o755)
        self.env = {**os.environ,
                    "PATH": str(stub.parent) + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
                    "FERRATA_BRIDGE_DIR": str(bridge), "FERRATA_BRIDGE_ENV": str(self.d / "bridge.env"),
                    "FERRATA_LEZ_TAG_FILE": str(self.d / "no-record"),
                    "FERRATA_RELAYER_UNIT": str(TESTNET / "host/systemd/ferrata-bridge-relayer.service")}
        self.env.pop("FERRATA_CHECKPOINT_PROVER", None)

    def tearDown(self):
        self.temp.cleanup()

    def start(self, tag, prover=True):
        self.env["FERRATA_LEZ_TAG"] = tag
        if prover:
            self.env["FERRATA_CHECKPOINT_PROVER"] = "0x" + "3c" * 20
        return subprocess.run([sys.executable, "-I", str(BRIDGE_START), "--vault", "0x" + "19" * 20,
                               "--rpc", self.rpc, "--dry"], env=self.env, capture_output=True, text=True, timeout=30)

    def test_v041_requires_the_prover_and_checks_the_gas_ceiling(self):
        r = self.start("v0.4.1", prover=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FERRATA_CHECKPOINT_PROVER", r.stdout + r.stderr)
        r = self.start("v0.4.1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["relayer_max_gas_from"], str(TESTNET / "host/systemd/ferrata-bridge-relayer.service"))
        self.assertGreaterEqual(out["relayer_max_gas"], 1_301_677)

    def test_rc3_unchanged(self):
        r = self.start("v0.4.0-rc3", prover=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("relayer_max_gas", r.stdout)


class GasdropInit(Temporary):
    """ferrata-gasdrop-setup's init, run offline with stand-ins (as the v0.4.0 gate runs it): on v0.4.1, as on v0.4.0,
    the relayer's typed initial key is required and recorded; on rc3 no key is read."""

    ROOTS = ("/var/lib/ferrata", "/opt/ferrata", "/etc/ferrata", "/var/log/ferrata")
    ID, KEY = "0x" + "ab" * 32, "00" + "cd" * 32

    def init(self, tag, line):
        r = self.d / f"run-{len(list(self.d.iterdir()))}"
        stub, binr, etc = r / "stub", r / "opt/ferrata/bin", r / "etc/ferrata"
        for dd in (stub, binr, etc):
            dd.mkdir(parents=True)
        text = GASDROP.read_text()
        for old in self.ROOTS:
            text = text.replace(old, str(r) + old)
        real_install = shutil.which("install") or "/usr/bin/install"
        files = {stub / "id": "#!/bin/sh\nexit 0\n", stub / "useradd": "#!/bin/sh\nexit 0\n",
                 stub / "usermod": "#!/bin/sh\nexit 0\n", stub / "chown": "#!/bin/sh\nexit 0\n",
                 stub / "install": ("#!/usr/bin/env bash\na=()\nwhile [ $# -gt 0 ]; do case \"$1\" in -o|-g) shift 2 ;; "
                                    "*) a+=(\"$1\"); shift ;; esac; done\nexec " + shlex.quote(real_install)
                                    + ' "${a[@]}"\n'),
                 stub / "systemd-run": ("#!/usr/bin/env bash\nwhile [ $# -gt 0 ] && [ \"$1\" != -- ]; do shift; done\n"
                                        "shift\nexec \"$@\"\n"),
                 binr / "cast": "#!/bin/sh\nprintf '%s\\n' 'Successfully generated a new mnemonic.' 'Phrase:' "
                                "'test test test test test test test test test test test junk'\n",
                 binr / "r0vm": "#!/bin/sh\necho 0x" + "5a" * 32 + "\n",
                 binr / "ferrata-gasdrop": "#!/bin/sh\nexit 0\n",
                 binr / "ferrata": ("#!/bin/sh\nprintf '%s\\n' 'LEZ public accounts (wallet key tree, /a):' "
                                    + shlex.quote(line) + " 'LEZ private accounts (wallet key tree, /a):' '  /0  0x"
                                    + "ef" * 32 + "'\n"),
                 etc / "bridge.env": "FERRATA_CHAIN_ID=11155111\nFERRATA_VAULT=0x" + "77" * 20 + "\n",
                 r / "gasdrop.bin": "a stand-in guest\n", r / "ferrata-gasdrop-setup": text}
        for path, body in files.items():
            path.write_text(body)
            if path.suffix not in (".env", ".bin"):
                path.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("FERRATA_")}
        env.update(PATH=str(stub) + os.pathsep + env.get("PATH", "/usr/bin:/bin"), FERRATA_LEZ_TAG=tag,
                   FERRATA_LEZ_TAG_FILE=str(r / "no-record"))
        p = subprocess.run(["bash", str(r / "ferrata-gasdrop-setup"), "init", str(r / "gasdrop.bin"), "1000",
                            "0x" + "12" * 32], env=env, capture_output=True, text=True, timeout=60)
        envf = etc / "gasdrop.env"
        return p.returncode, (envf.read_text() if envf.is_file() else None)

    def test_v041_records_the_typed_initial_key(self):
        code, written = self.init("v0.4.1", f"  /0  {self.ID}  initial key {self.KEY}")
        self.assertEqual(code, 0)
        self.assertIn(f"FERRATA_RELAYER_LEZ_INITIAL_KEY={self.KEY}\n", written)

    def test_v041_refuses_without_it(self):
        for line in (f"  /0  {self.ID}", f"  /0  {self.ID}  initial key 01{self.KEY[2:]}"):
            with self.subTest(line=line.split("initial key")[-1].strip() or "none"):
                code, written = self.init("v0.4.1", line)
                self.assertNotEqual(code, 0)
                self.assertIsNone(written)

    def test_rc3_unchanged(self):
        code, written = self.init("v0.4.0-rc3", f"  /0  {self.ID}")
        self.assertEqual(code, 0)
        self.assertNotIn("FERRATA_RELAYER_LEZ_INITIAL_KEY", written)


class WebConfig(Temporary):
    """web-config.py on v0.4.1: the wallet's bridge is programs.json's ferrata_bridge and its settings the host's
    started bridge; the wallet's zoneId is the host's zone id record's (V041-REDEPLOY.md §3.5), read verbatim, a zone
    carried in a config served before losing to it, and nothing written without the record or with a malformed one;
    the explorer names the node release 0.4.0, the typed-key faucet form and the catalogue of
    lez/results/v0.4.1/ids-v0.4.1.tsv (another image refused); --check runs as on v0.4.0 and also refuses a served
    zoneId that is not the record's."""

    VAULT, CONFIG_ID, FROM = "0x" + "ab" * 20, "0x" + "c4" * 32, 9_876_543
    ZONE = "b7" * 32
    RECORD = "zone-id.txt"

    def site(self, bridge_image=None):
        """A fresh site per call (each under its own root: the record and bridge records are the root's, the zone
        record self.d's, where run_config reads it)."""
        root = self.d / f"site-{len(list(self.d.iterdir()))}"
        www, stage, served = root / "www", root / "stage", root / "served"
        for dd in (www / "wallet", www / "msg", stage / "msg", served):
            dd.mkdir(parents=True)
        rec = v041_records()
        progs = {"ferrata_attestation": {"program_account": "6f9z" + "5" * 40, "image_id": rec["ferrata_lez"][0]},
                 "ferrata_bridge": {"program_account": "36iq" + "6" * 40,
                                    "image_id": bridge_image or rec["ferrata_bridge"][0]}}
        (www / "programs.json").write_text(json.dumps({"lez": "v0.4.1", "programs": progs, "instances": {}}))
        (www / "config.json").write_text(json.dumps({"programs": [{"key": "attestation"}, {"key": "bridge"}]}))
        (www / "wallet" / "config.json").write_text(json.dumps(
            {"network": "bundle", "rpc": "/rpc", "bridge": {"program": None, "vault": None, "evmChainId": 11155111}}))
        (www / "msg" / "config.json").write_text(json.dumps({"rpc": None, "program": None}))
        bridge = root / "bridge"
        bridge.mkdir()
        (bridge / "config.json").write_text(json.dumps({"vault": self.VAULT, "configId": self.CONFIG_ID, "preimage": "0x00"}))
        (bridge / "params.json").write_text(json.dumps({"lezConfigId": self.CONFIG_ID}))
        (root / "etc").mkdir()
        (root / "etc" / "bridge.env").write_text(f"FERRATA_ETH_RPC=https://rpc.example\nFERRATA_VAULT={self.VAULT}\n"
                                                f"FERRATA_CHAIN_ID=11155111\nFERRATA_FROM_BLOCK={self.FROM}\n")
        (self.d / self.RECORD).write_text(self.ZONE + "\n")   # V041-REDEPLOY.md §3.5's record, after genesis
        return www, stage, served

    def run_config(self, www, stage, served, args=None):
        root = pathlib.Path(www).parent
        env = {k: v for k, v in os.environ.items() if k not in ("FERRATA_LEZ_TAG", "FERRATA_BRIDGE_DIR")}
        env.update(FERRATA_LEZ_TAG="v0.4.1", FERRATA_LEZ_TAG_FILE=str(self.d / "no-record"),
                   FERRATA_BRIDGE_DIR=str(root / "bridge"), FERRATA_BRIDGE_ENV=str(root / "etc" / "bridge.env"),
                   FERRATA_ZONE_ID_FILE=str(self.d / self.RECORD),
                   FERRATA_FAUCET_ACCOUNTS=str(self.d / "no-faucet-accounts.json"))
        argv = args or [str(www), "net.example", str(TESTNET), "50", str(stage), str(served)]
        return subprocess.run([sys.executable, "-I", str(WEB_CONFIG), *argv], env=env, capture_output=True, text=True,
                              timeout=60)

    def test_v041(self):
        www, stage, served = self.site()
        r = self.run_config(www, stage, served)
        self.assertEqual(r.returncode, 0, r.stderr)
        w = json.loads((www / "wallet" / "config.json").read_text())
        self.assertEqual(w["network"], "Ferrata LEZ testnet (v0.4.1)")
        self.assertEqual(w["bridge"], {"program": "36iq" + "6" * 40, "vault": self.VAULT, "evmChainId": 11155111,
                                        "configId": self.CONFIG_ID, "fromBlock": self.FROM})
        e = json.loads((www / "config.json").read_text())
        self.assertEqual(e["bedrock"]["node_version"], "0.4.0")
        self.assertIn("typed initial key", e["faucet_api"])
        self.assertEqual(e["lez"], "v0.4.1")
        rows = {p["key"]: p for p in e["programs"]}
        self.assertEqual(rows["bridge"]["image_id"], v041_records()["ferrata_bridge"][0][2:])

    def test_v041_refuses_another_image(self):
        www, stage, served = self.site(bridge_image="0x7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0")
        before = (www / "wallet" / "config.json").read_text()
        r = self.run_config(www, stage, served)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not LEZ v0.4.1's recorded build", r.stderr)
        self.assertEqual((www / "wallet" / "config.json").read_text(), before, "something was written")

    def test_check_runs_on_v041(self):
        www, stage, served = self.site()
        self.run_config(www, stage, served)
        r = self.run_config(www, stage, served, args=["--check", str(www)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("FAIL", r.stdout)

    def test_v041_writes_the_wallets_zone_pin(self):
        www, stage, served = self.site()
        (served / "wallet-config.json").write_text(json.dumps({"zoneId": "0x" + "66" * 32}))   # a zone served before
        r = self.run_config(www, stage, served)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((www / "wallet" / "config.json").read_text()).get("zoneId"), self.ZONE)

    def test_v041_refuses_without_the_zone_record(self):
        www, stage, served = self.site()
        os.unlink(self.d / self.RECORD)
        before = (www / "wallet" / "config.json").read_text()
        r = self.run_config(www, stage, served)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(self.RECORD, r.stderr)
        self.assertIn("nothing written", r.stderr)
        self.assertEqual((www / "wallet" / "config.json").read_text(), before, "something was written")

    def test_v041_refuses_a_malformed_zone_record(self):
        for bad in ("0x" + self.ZONE, self.ZONE[:-1], self.ZONE.upper()):
            with self.subTest(bad=bad[:14]):
                www, stage, served = self.site()
                (self.d / self.RECORD).write_text(bad + "\n")
                before = (www / "wallet" / "config.json").read_text()
                r = self.run_config(www, stage, served)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("not a zone id's 64 lower-case hex digits", r.stderr)
                self.assertIn(self.RECORD, r.stderr)
                self.assertEqual((www / "wallet" / "config.json").read_text(), before, "something was written")

    def test_check_refuses_a_differing_zone_id(self):
        www, stage, served = self.site()
        self.run_config(www, stage, served)
        w = json.loads((www / "wallet" / "config.json").read_text())
        for value in ("0x" + "66" * 32, None):   # another zone (a re-genesis), no pin at all
            with self.subTest(value=value):
                if value is None:
                    w.pop("zoneId")
                else:
                    w["zoneId"] = value
                (www / "wallet" / "config.json").write_text(json.dumps(w))
                r = self.run_config(www, stage, served, args=["--check", str(www)])
                self.assertEqual(r.returncode, 1)
                self.assertIn("FAIL wallet zoneId", r.stdout)
        os.unlink(self.d / self.RECORD)
        r = self.run_config(www, stage, served, args=["--check", str(www)])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(self.RECORD, r.stderr)


class InstallWebIdl(Temporary):
    """install-web.sh serves the bridge's interface from idl/ferrata_bridge.idl.json on v0.4.1, as on v0.4.0 (rc3's
    frozen B1 interface on rc3)."""

    def idl(self, tag):
        m = re.search(r'^case "\$LEZ_TAG" in\n  v0\.4\.0\|v0\.4\.1\)\n.*?^esac\n', INSTALL_WEB.read_text(),
                      re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        log = self.d / ("install-" + tag + ".log")
        stub = self.d / "bin"
        stub.mkdir(exist_ok=True)
        install = stub / "install"
        install.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\n')
        install.chmod(0o755)
        env = {"PATH": str(stub) + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"), "LEZ_TAG": tag,
               "REPO": str(ROOT), "WWW": str(self.d / "www"), "INSTALL_LOG": str(log)}
        r = run_bash(m.group(0), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [c for c in log.read_text().splitlines() if c.endswith("ferrata_bridge.idl.json")]

    def test_v041_and_rc3(self):
        self.assertEqual(self.idl("v0.4.1"), ["-m 644 " + str(ROOT / "idl/ferrata_bridge.idl.json")
                                              + " " + str(self.d / "www/idl/ferrata_bridge.idl.json")])
        self.assertEqual(self.idl("v0.4.0"), ["-m 644 " + str(ROOT / "idl/ferrata_bridge.idl.json")
                                             + " " + str(self.d / "www/idl/ferrata_bridge.idl.json")])
        self.assertEqual(self.idl("v0.4.0-rc3"), ["-m 644 " + str(ROOT / "idl/deployed/ferrata_bridge_b1.idl.json")
                                                  + " " + str(self.d / "www/idl/ferrata_bridge.idl.json")])


class InstallSite(Temporary):
    """install.sh's site step: on v0.4.1 the staged bundle is installed only once V041-REDEPLOY.md §3.5's zone id record
    exists (web-config.py refuses to write the wallet's config without it, and §3.5 records it after install.sh's
    genesis); until then the placeholder page is, as on any tag without a bundle. rc3 and v0.4.0 install the bundle as
    before, record or not."""

    def run_section(self, tag, bundle=True, record=None):
        text = INSTALL.read_text()
        m = re.search(r"^# ---- site and Caddy.*?^fi\n", text, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m)
        root = self.d / f"host-{len(list(self.d.iterdir()))}"   # a fresh host per run
        (root / "opt/ferrata").mkdir(parents=True)
        (root / "zone").mkdir()
        if bundle:
            (root / "opt/ferrata/web.tar.gz").write_bytes(b"bundle")
        if record is not None:
            (root / "zone/zone-id.txt").write_text(record)
        section = m.group(0).replace("/opt/ferrata/", f"{root}/opt/ferrata/") \
                            .replace("/var/lib/ferrata/status/zone/zone-id.txt", str(root / "zone/zone-id.txt"))
        log = root / "install-web.log"
        stub = f'HERE={root}; bash() {{ printf "%s\\n" "$*" >> {log}; }}\n'   # install-web.sh's calls recorded
        r = run_bash(f'LEZ_TAG="{tag}"\n' + stub + section)
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = log.read_text().splitlines() if log.exists() else []
        self.assertEqual(len(calls), 1, calls)
        return "bundle" if calls[0].endswith("/opt/ferrata/web.tar.gz") else "placeholder"

    def test_v041_waits_for_the_zone_record(self):
        self.assertEqual(self.run_section("v0.4.1"), "placeholder")
        self.assertEqual(self.run_section("v0.4.1", record=""), "placeholder")   # an empty record is none
        self.assertEqual(self.run_section("v0.4.1", record="41" * 32 + "\n"), "bundle")

    def test_rc3_and_v040_unchanged(self):
        for tag in ("v0.4.0-rc3", "v0.4.0"):
            with self.subTest(tag=tag):
                self.assertEqual(self.run_section(tag), "bundle")
                self.assertEqual(self.run_section(tag, bundle=False), "placeholder")
        self.assertEqual(self.run_section("v0.4.1", bundle=False, record="41" * 32), "placeholder")


class InstallWebWalletConfig(Temporary):
    """install-web.sh copies the wallet's config without reading a value of it (live-configs, the served copy), so the
    zoneId web-config.py writes on v0.4.1 is carried by those copies alone and no v0.4.1 branch is needed there: the
    zone record's path stays web-config.py's own (FERRATA_ZONE_ID_FILE's default), step 5 running it unaltered."""

    def test_no_zone_handling_of_its_own(self):
        text = INSTALL_WEB.read_text()
        self.assertNotIn("zoneId", text)
        self.assertNotIn("zone-id", text)
        self.assertNotIn("FERRATA_ZONE_ID_FILE", text)
        self.assertRegex(text, r'python3 -I "\$HERE/web-config\.py"')   # step 5 runs it with no record path of its own


class ScriptsStillParse(unittest.TestCase):
    """Every script this round touches still parses (bash -n / python's ast): the light check the sandbox allows."""

    def test_bash_and_python(self):
        for path in (INSTALL, EXTRA, PROGRAMS, DEPLOY, PROVISION, DAY1, CONFIGURE, GASDROP, INSTALL_WEB,
                     TESTNET / "host/bin/ferrata-sweep-published", TESTNET / "host/bin/ferrata-bridge-configure"):
            self.assertEqual(subprocess.run(["bash", "-n", str(path)], capture_output=True).returncode, 0, path)
        for path in (IDENTITY, BRIDGE_START, WEB_CONFIG):
            self.assertEqual(subprocess.run(["python3", "-I", "-c",
                                             "import ast,sys; ast.parse(open(sys.argv[1]).read())", str(path)],
                                            capture_output=True).returncode, 0, path)


if __name__ == "__main__":
    unittest.main(verbosity=1)
