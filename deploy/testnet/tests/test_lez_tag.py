#!/usr/bin/env python3
# Tests for deploy/testnet/lez-tag.sh. Run with:
#   python3 -I deploy/testnet/tests/test_lez_tag.py
# Reference files are found relative to this test, never downloaded: LEZ's trees beside the repository
# (upstream/lez-<tag>, scripts/fetch-upstream.sh) or copies in .scratch/upstream-lez-<tag>. Tests that need one skip when
# it is absent. Temporary files stay in this repository's ignored .scratch/ directory.
import atexit
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
LIB = TESTNET / "lez-tag.sh"
SCRATCH = ROOT / ".scratch"
REFERENCES = ROOT / ".scratch"

TAGS = {
    "v0.4.0-rc3": {
        "commit": "bafd07be0701398f9bc435f73ab05e9a7936c301",
        "r0vm": "3.0.5",
        "bedrock": "0.3.5-rc.1",
        "import": "--private-key",
    },
    "v0.4.0": {
        "commit": "a255b42c0fc80d1cb219454a3a1f5ec3b5d92115",
        "r0vm": "3.1.0",
        "bedrock": "0.4.0-rc.2",
        "import": "--secret",
    },
    "v0.4.1": {
        "commit": "347821138182b9daf09b5a8472ef003d959f51b2",
        "r0vm": "3.1.0",
        "bedrock": "0.4.0",
        "import": "--secret",
    },
}


def lez_shell(tag, script, *args, default=False, source=None, record=None, record_kind="file"):
    """Source lez-tag.sh in a fresh bash and run script with the supplied positional arguments. RECORD is the host's tag
    record (/etc/ferrata/lez-tag on a host), None for a host without one."""
    env = os.environ.copy()
    env.pop("FERRATA_LEZ_TAG", None)
    env.pop("FERRATA_LEZ_SRC", None)
    env["LEZ_TAG_LIB"] = str(LIB)
    env["FERRATA_LEZ_TAG_FILE"] = host_record(record, record_kind)
    if not default:
        env["FERRATA_LEZ_TAG"] = tag
    if source is not None:
        env["FERRATA_LEZ_SRC"] = source
    return subprocess.run(
        ["bash", "-c", 'set -euo pipefail; . "$LEZ_TAG_LIB"; ' + script, "test-lez-tag", *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )


def host_record(record, kind="file"):
    """Make RECORD under SCRATCH as a plain file, valid or dangling symlink, or directory."""
    SCRATCH.mkdir(exist_ok=True)
    path = SCRATCH / ("test-lez-tag-record-" + str(os.getpid()))
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        path.rmdir()
    if kind == "file":
        if record is not None:
            path.write_text(record + "\n")
    elif kind == "symlink":
        target = SCRATCH / ("test-lez-tag-record-target-" + str(os.getpid()))
        atexit.register(lambda: target.unlink(missing_ok=True))   # no file left in .scratch after the run
        target.write_text(record + "\n")
        path.symlink_to(target)
    elif kind == "dangling":
        path.symlink_to(path.with_name(path.name + "-missing-target"))
    elif kind == "directory":
        path.mkdir()
    return str(path)


def public_keys(path):
    config = json.loads(path.read_text())
    return [
        action["supply_account"]["recipient"]["identified"]["key"]
        for action in config["genesis"]["actions"]
        if "supply_account" in action
    ]


class ReferenceTest(unittest.TestCase):
    def reference(self, tag, relative):
        # LEZ's tree beside the repository (scripts/fetch-upstream.sh), else a copy in .scratch/upstream-lez-<tag>
        for path in (ROOT.parent / "upstream" / ("lez-" + tag) / relative, REFERENCES / ("upstream-lez-" + tag) / relative):
            if path.is_file():
                return path
        self.skipTest("reference copy is absent: " + str(path))


class TemporaryTest(ReferenceTest):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="test-lez-tag-", dir=SCRATCH)
        self.directory = pathlib.Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()


class TagValues(ReferenceTest):
    def values(self, tag=None, source=None):
        result = lez_shell(
            tag,
            'printf "%s\\n" "$LEZ_TAG" "$LEZ_COMMIT" "$LEZ_SRC" "$R0VM_VERSION" '
            '"$BEDROCK_RELEASE" "$WALLET_IMPORT_FLAG"',
            default=tag is None,
            source=source,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_both_tags(self):
        for tag, expected in TAGS.items():
            with self.subTest(tag=tag):
                self.assertEqual(
                    self.values(tag),
                    [
                        tag,
                        expected["commit"],
                        "/opt/ferrata/src/upstream/lez-" + tag,
                        expected["r0vm"],
                        expected["bedrock"],
                        expected["import"],
                    ],
                )

    def test_unset_is_exactly_todays_rc3_values(self):
        self.assertEqual(
            self.values(),
            [
                "v0.4.0-rc3",
                "bafd07be0701398f9bc435f73ab05e9a7936c301",
                "/opt/ferrata/src/upstream/lez-v0.4.0-rc3",
                "3.0.5",
                "0.3.5-rc.1",
                "--private-key",
            ],
        )

    def test_source_override(self):
        for tag in TAGS:
            with self.subTest(tag=tag):
                self.assertEqual(self.values(tag, "/a/source/tree")[2], "/a/source/tree")

    def test_empty_is_unset(self):
        # as the host's tools have always read it (${FERRATA_LEZ_TAG:-...})
        self.assertEqual(self.values(""), self.values())

    def test_host_record(self):
        # install.sh records v0.4.0 on the host it moves; a command run there by hand without the variable takes it, and
        # a variable that disagrees with it is refused
        r = lez_shell(None, 'printf "%s\\n" "$LEZ_TAG" "$LEZ_COMMIT"', default=True, record="v0.4.0")
        self.assertEqual((r.returncode, r.stdout.split()), (0, ["v0.4.0", TAGS["v0.4.0"]["commit"]]), r.stderr)
        self.assertEqual(lez_shell("v0.4.0", 'echo "$LEZ_TAG"', record="v0.4.0").stdout.strip(), "v0.4.0")
        r = lez_shell("v0.4.0-rc3", ":", record="v0.4.0")
        self.assertEqual(r.returncode, 2)
        self.assertIn("this host runs LEZ v0.4.0", r.stderr)
        # a host moved on to v0.4.1 records it the same way (nothing runs on the network yet; the record is what a
        # future install.sh write would leave)
        r = lez_shell(None, 'printf "%s\\n" "$LEZ_TAG" "$LEZ_COMMIT"', default=True, record="v0.4.1")
        self.assertEqual((r.returncode, r.stdout.split()), (0, ["v0.4.1", TAGS["v0.4.1"]["commit"]]), r.stderr)
        for bad in ("", "garbage"):   # a record that exists must name a tag: never taken for rc3
            r = lez_shell(None, 'echo "$LEZ_TAG"', default=True, record=bad)
            self.assertEqual((r.returncode, r.stdout), (2, ""), bad)
            self.assertIn("not v0.4.0-rc3, v0.4.0 or v0.4.1", r.stderr)
        with open(TESTNET / "install.sh") as f:
            self.assertIn("echo v0.4.0 > /etc/ferrata/lez-tag", f.read())

    def test_symlink_and_directory_host_records(self):
        for tag in (None, "v0.4.0-rc3", "v0.4.0", "v0.4.1"):
            with self.subTest(kind="dangling", tag=tag):
                r = lez_shell(tag, 'echo "$LEZ_TAG"', default=tag is None, record="", record_kind="dangling")
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("this host's tag record", r.stderr)
                self.assertIn("not v0.4.0-rc3, v0.4.0 or v0.4.1", r.stderr)
        with self.subTest(kind="symlink"):
            r = lez_shell(None, 'echo "$LEZ_TAG"', default=True, record="v0.4.0", record_kind="symlink")
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "v0.4.0"), r.stderr)
        with self.subTest(kind="directory"):
            r = lez_shell(None, 'echo "$LEZ_TAG"', default=True, record_kind="directory")
            self.assertEqual((r.returncode, r.stdout), (2, ""))
            self.assertIn("this host's tag record", r.stderr)
            self.assertIn("not v0.4.0-rc3, v0.4.0 or v0.4.1", r.stderr)

    def test_bad_tag_is_an_error(self):
        for bad in ("v0.4.0-rc4", "v0.4.2", "v0.4.0 "):
            with self.subTest(tag=bad):
                result = lez_shell(bad, ":")
                self.assertEqual(result.returncode, 2)
                self.assertIn("FERRATA_LEZ_TAG", result.stderr)
                self.assertIn("v0.4.0-rc3, v0.4.0 or v0.4.1", result.stderr)


class HostTagCopies(unittest.TestCase):
    """The host's tools read the tag as lez-tag.sh does (each carries its own copy: they are installed on their own):
    the variable, else the host's record, else rc3; an empty variable is unset; a disagreement is refused. Every tool
    knows v0.4.1 (the LEZ v0.4.1 port: each takes its v0.4.0-generation rule on it, install.sh records the tag, and the
    gateway serves v0.4.0's reads plus getZoneId); before the port only the gateway did, and the other tools refused
    v0.4.1 while lez-tag.sh accepted it."""
    # (variable, record contents, record kind, the tag; or None and the refusal's words)
    CASES = ((None, None, "file", "v0.4.0-rc3"), ("", None, "file", "v0.4.0-rc3"),
             ("v0.4.0", None, "file", "v0.4.0"), (None, "v0.4.0", "file", "v0.4.0"),
             ("", "v0.4.0", "file", "v0.4.0"), ("v0.4.0", "v0.4.0", "file", "v0.4.0"),
             (None, "v0.4.0-rc3", "file", "v0.4.0-rc3"),
             ("v0.4.1", None, "file", "v0.4.1"), (None, "v0.4.1", "file", "v0.4.1"),
             ("", "v0.4.1", "file", "v0.4.1"), ("v0.4.1", "v0.4.1", "file", "v0.4.1"),
             ("v0.4.0-rc3", "v0.4.0", "file", None, "this host runs LEZ v0.4.0"),
             ("v0.4.1", "v0.4.0", "file", None, "this host runs LEZ v0.4.0"),
             ("v0.4.2", None, "file", None, "must be v0.4.0-rc3, v0.4.0 or v0.4.1"),   # no unknown tag taken for rc3
             (None, "", "file", None, "not v0.4.0-rc3, v0.4.0 or v0.4.1"),             # an empty record is not rc3
             (None, "garbage", "file", None, "not v0.4.0-rc3, v0.4.0 or v0.4.1"),
             (None, "", "dangling", None, "this host's tag record"),
             ("v0.4.0-rc3", "", "dangling", None, "this host's tag record"),
             ("v0.4.0", "", "dangling", None, "this host's tag record"),
             ("v0.4.1", "", "dangling", None, "this host's tag record"),
             (None, "v0.4.0", "symlink", "v0.4.0"),
             (None, "v0.4.1", "symlink", "v0.4.1"),
             (None, None, "directory", None, "this host's tag record"))
    # the gateway, which serves a v0.4.1 network (its READ_METHODS): v0.4.1 is a tag to it, not a refusal
    GATEWAY_CASES = ((None, None, "file", "v0.4.0-rc3"), ("", None, "file", "v0.4.0-rc3"),
                     ("v0.4.0", None, "file", "v0.4.0"), (None, "v0.4.0", "file", "v0.4.0"),
                     ("", "v0.4.0", "file", "v0.4.0"), ("v0.4.0", "v0.4.0", "file", "v0.4.0"),
                     ("v0.4.1", None, "file", "v0.4.1"), (None, "v0.4.1", "file", "v0.4.1"),
                     ("", "v0.4.1", "file", "v0.4.1"), ("v0.4.1", "v0.4.1", "file", "v0.4.1"),
                     (None, "v0.4.0-rc3", "file", "v0.4.0-rc3"),
                     ("v0.4.0-rc3", "v0.4.0", "file", None, "this host runs LEZ v0.4.0"),
                     ("v0.4.1", "v0.4.0", "file", None, "this host runs LEZ v0.4.0"),
                     ("v0.4.2", None, "file", None, "must be v0.4.0-rc3, v0.4.0 or v0.4.1"),
                     (None, "", "file", None, "not v0.4.0-rc3, v0.4.0 or v0.4.1"),
                     (None, "garbage", "file", None, "not v0.4.0-rc3, v0.4.0 or v0.4.1"),
                     (None, "", "dangling", None, "this host's tag record"),
                     ("v0.4.1", "", "dangling", None, "this host's tag record"),
                     (None, "v0.4.0", "symlink", "v0.4.0"),
                     (None, None, "directory", None, "this host's tag record"))

    def env(self, tag, record, kind):
        env = {k: v for k, v in os.environ.items() if k != "FERRATA_LEZ_TAG"}
        env["FERRATA_LEZ_TAG_FILE"] = host_record(record, kind)
        if tag is not None:
            env["FERRATA_LEZ_TAG"] = tag
        return env

    def test_bash_copies(self):
        for tool in ("host/bin/ferrata-bridge-configure", "host/bin/ferrata-sweep-published", "host/bin/ferrata-gasdrop-setup"):
            text = (TESTNET / tool).read_text()
            m = re.search(r"^lez_host_tag\(\) \{\n.*?^\}\n", text, re.MULTILINE | re.DOTALL)
            self.assertIsNotNone(m, tool)
            for tag, record, kind, want, *said in self.CASES:
                with self.subTest(tool=tool, tag=tag, record=record, kind=kind):
                    r = subprocess.run(["bash", "-c", m.group(0) + "lez_host_tag"], capture_output=True, text=True,
                                       env=self.env(tag, record, kind), timeout=20)
                    if want:
                        self.assertEqual((r.returncode, r.stdout.strip()), (0, want), r.stderr)
                    else:
                        self.assertEqual((r.returncode, r.stdout.strip()), (2, ""))
                        self.assertIn(said[0], r.stderr)

    def test_python_copies(self):
        probe = ("import importlib.machinery, importlib.util, sys\n"
                 "loader = importlib.machinery.SourceFileLoader('tool_under_test', sys.argv[1])\n"
                 "spec = importlib.util.spec_from_loader(loader.name, loader)\n"
                 "m = importlib.util.module_from_spec(spec); loader.exec_module(m)\n"
                 "print(m.lez_host_tag())\n")
        for tool, cases in (("host/bin/ferrata-bridge-identity", self.CASES), ("web-config.py", self.CASES),
                            ("host/bin/ferrata-gateway", self.GATEWAY_CASES)):
            for tag, record, kind, want, *said in cases:
                with self.subTest(tool=tool, tag=tag, record=record, kind=kind):
                    r = subprocess.run([sys.executable, "-I", "-B", "-c", probe, str(TESTNET / tool)], capture_output=True,
                                       text=True, env=self.env(tag, record, kind), timeout=20)
                    if want:
                        self.assertEqual((r.returncode, r.stdout.strip()), (0, want), r.stderr)
                    else:
                        self.assertNotEqual(r.returncode, 0)
                        self.assertIn(said[0], r.stderr)


class GasdropRelayerKey(TemporaryTest):
    """ferrata-gasdrop-setup reads the relayer's public account /0 from `ferrata keys`: its id (field 2) on every tag,
    and on v0.4.0 its typed initial key (the line's `initial key <66 hex>`, lez-040r-clients 6bb8cf1e), which init records
    as FERRATA_RELAYER_LEZ_INITIAL_KEY for the first transfer to the never-used account (V040-REDEPLOY §3.8)."""
    TOOL = TESTNET / "host/bin/ferrata-gasdrop-setup"
    ID = "0x" + "ab" * 32
    KEY = "00" + "cd" * 32

    def functions(self):
        text = self.TOOL.read_text()
        out = []
        for name in ("relayer_line", "relayer_public", "relayer_initial_key", "relayer_v040_key"):
            # bash runs the last of several definitions: the one tested here must be the only one (review round 3)
            self.assertEqual(len(re.findall(r"^" + name + r"\(\) \{", text, re.MULTILINE)), 1, name)
            m = re.search(r"^" + name + r"\(\) \{(?:[^\n]*\}\n|.*?^\}\n)", text, re.MULTILINE | re.DOTALL)
            self.assertIsNotNone(m, name)
            out.append(m.group(0))
        return "".join(out)

    def keys_output(self, line):
        # `ferrata keys` as cli/src/main.rs prints it: the public accounts' header, /0's line, the private accounts
        fake = self.directory / "ferrata"
        fake.write_text("#!/bin/sh\nprintf '%s\\n' 'LEZ public accounts (wallet key tree, /a):' '" + line
                        + "' 'LEZ private accounts (wallet key tree, /a):' '  /0  0x" + "ef" * 32 + "'\n")
        fake.chmod(0o755)
        script = ('as_gasdrop() { "$@"; }; BIN="$1"; B="$1"; ' + self.functions()
                  + 'echo "id=$(relayer_public)"; echo "key=$(relayer_initial_key)"; '
                  + 'if v="$(relayer_v040_key 2>/dev/null)"; then echo "v040=$v"; else echo "v040=refused"; fi')
        r = subprocess.run(["bash", "-c", "set -euo pipefail; " + script, "t", str(self.directory)], capture_output=True,
                           text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return dict(l.split("=", 1) for l in r.stdout.splitlines())

    def test_v040_line_gives_id_and_initial_key(self):
        self.assertEqual(self.keys_output(f"  /0  {self.ID}  initial key {self.KEY}"),
                         {"id": self.ID, "key": self.KEY, "v040": self.KEY})

    def test_rc3_line_gives_the_id_alone_and_v040_refuses_it(self):
        self.assertEqual(self.keys_output(f"  /0  {self.ID}"), {"id": self.ID, "key": "", "v040": "refused"})

    def test_a_malformed_key_is_refused(self):
        for bad in ("01" + "cd" * 32, "00" + "cd" * 31, "00" + "CD" * 32):
            with self.subTest(key=bad):
                self.assertEqual(self.keys_output(f"  /0  {self.ID}  initial key {bad}")["v040"], "refused")

    def test_init_refuses_a_relayer_id_it_cannot_read(self):
        """init's read of the relayer's account, run with the real functions (review round 3: on rc3 a header-only
        output recorded the account 'public' and exited 0; a failing `ferrata keys` exited without a word)."""
        text = self.TOOL.read_text()
        start = text.index('  RL="$(relayer_public)"')
        read = text[start:text.index("\n  RLK=", start) + 1]
        self.assertIn("^0x[0-9a-f]{64}$", read)
        for name, body, rc, said in (
                ("good", f"printf '%s\\n' 'LEZ public accounts (wallet key tree, /a):' '  /0  {self.ID}'", 0, self.ID),
                ("header only", "printf '%s\\n' 'LEZ public accounts (wallet key tree, /a):'", 1, "gave 'public'"),
                ("no public line", "printf '%s\\n' 'LEZ public accounts (wallet key tree, /a):' "
                                   "'LEZ private accounts (wallet key tree, /a):'", 1, "gave 'private'"),
                ("keys fails", f"printf '%s\\n' 'LEZ public accounts (wallet key tree, /a):' '  /0  {self.ID}'; exit 1",
                 1, "ferrata keys failed")):
            with self.subTest(case=name):
                fake = self.directory / "ferrata"
                fake.write_text("#!/bin/sh\n" + body + "\n")
                fake.chmod(0o755)
                script = ('as_gasdrop() { "$@"; }; BIN="$1"; B="$1"; ' + self.functions() + read + 'echo "RL=$RL"')
                r = subprocess.run(["bash", "-c", "set -euo pipefail; " + script, "t", str(self.directory)],
                                   capture_output=True, text=True, timeout=20)
                self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
                self.assertIn(said, r.stdout if rc == 0 else r.stderr)

    def init(self, text, tag, line):
        """`init` itself, run by v040-gates.py's harness (the host's roots under a throwaway root, stand-ins for the
        system commands and binaries): (exit code, the gasdrop.env it wrote or None)."""
        spec = importlib.util.spec_from_file_location("v040_gates", TESTNET / "v040-gates.py")
        gates = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gates)
        code, written, out = gates.gasdrop_init(text, str(self.directory), tag, line)
        self.assertIsNotNone(code, out)
        return code, written

    def test_init_records_the_key_on_v040_only_and_refuses_a_malformed_one(self):
        text, key_line = self.TOOL.read_text(), f"  /0  {self.ID}  initial key {self.KEY}"
        for tag, line, want in (("v0.4.0", key_line, self.KEY), ("v0.4.0-rc3", key_line, None),
                                ("v0.4.0-rc3", f"  /0  {self.ID}", None)):
            with self.subTest(tag=tag, line=line):
                code, written = self.init(text, tag, line)
                self.assertEqual(code, 0)
                self.assertIn(f"FERRATA_RELAYER_LEZ_ACCOUNT={self.ID}", written.splitlines())
                keys = [l for l in written.splitlines() if l.startswith("FERRATA_RELAYER_LEZ_INITIAL_KEY=")]
                self.assertEqual(keys, [f"FERRATA_RELAYER_LEZ_INITIAL_KEY={want}"] if want else [])
        for line in (f"  /0  {self.ID}", f"  /0  {self.ID}  initial key 01{self.KEY[2:]}"):
            with self.subTest(refused=line):   # stopped before its configuration is written
                self.assertEqual(self.init(text, "v0.4.0", line), (1, None))
        branch = '  if [ "$LEZ_TAG" = v0.4.0 ]; then RLK="$(relayer_v040_key)" || exit 1; fi\n'
        self.assertEqual(text.count(branch), 1)
        disabled = text.replace(branch, "  if false; then\n" + branch + "  fi\n")   # a review's reproduction
        code, written = self.init(disabled, "v0.4.0", key_line)
        self.assertNotIn(f"FERRATA_RELAYER_LEZ_INITIAL_KEY={self.KEY}", (written or "").splitlines())


class DevModeRefusal(TemporaryTest):
    """host/bin/ferrata-devmode-check refuses a sequencer that could verify in RISC Zero's dev mode (RISC0_DEV_MODE in the
    sequencer_service process's environment, its unit or drop-ins, or an /etc/ferrata env file), and install.sh runs it
    before the gateway and caddy open ingress, stopping both when it refuses (V040-REDEPLOY §3.5: a failing check used to
    run only after `run install` had opened ingress)."""
    CHECK = TESTNET / "host/bin/ferrata-devmode-check"
    INSTALL = TESTNET / "install.sh"

    def check(self, environ=b"PATH=/usr/bin\0HOME=/var/lib/ferrata\0", unit="", dropin=None, envfile=None, pid="4242",
              second=None, template_dropin=None, run_dropin=None):
        proc, units, etc, run = (self.directory / n for n in ("proc", "units", "etc", "run"))
        for d in (proc / "4242", proc / "4343", units, etc, run):
            d.mkdir(parents=True, exist_ok=True)
        (proc / "4242/environ").write_bytes(environ)
        (proc / "4343/environ").write_bytes(second or b"PATH=/usr/bin\0")
        (units / "ferrata-sequencer.service").write_text("[Service]\nUnsetEnvironment=RISC0_DEV_MODE\n" + unit)
        if dropin is not None:
            (units / "ferrata-sequencer.service.d").mkdir(exist_ok=True)
            (units / "ferrata-sequencer.service.d/x.conf").write_text(dropin)
        if template_dropin is not None:  # a further sequencer of the zone (ferrata-sequencer@.service)
            (units / "ferrata-sequencer@.service").write_text("[Service]\nUnsetEnvironment=RISC0_DEV_MODE\n")
            (units / "ferrata-sequencer@2.service.d").mkdir(exist_ok=True)
            (units / "ferrata-sequencer@2.service.d/x.conf").write_text(template_dropin)
        if run_dropin is not None:  # a runtime drop-in (systemctl set-environment --runtime, a transient edit)
            (run / "ferrata-sequencer.service.d").mkdir(exist_ok=True)
            (run / "ferrata-sequencer.service.d/50-x.conf").write_text(run_dropin)
        if envfile is not None:
            (etc / "sequencer.env").write_text(envfile)
        env = dict(os.environ, FERRATA_DEVMODE_PID=pid if second is None else pid + " 4343",
                   FERRATA_DEVMODE_PROC=str(proc), FERRATA_DEVMODE_UNITS=str(units), FERRATA_DEVMODE_RUNUNITS=str(run),
                   FERRATA_DEVMODE_ETC=str(etc))
        r = subprocess.run(["bash", str(self.CHECK)], env=env, capture_output=True, text=True, timeout=20)
        return r.returncode, r.stdout + r.stderr

    def test_the_check_passes_a_verifying_sequencer_and_refuses_dev_mode_wherever_it_is_set(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        for name, kw, said in (
                ("process", {"environ": b"PATH=/usr/bin\0RISC0_DEV_MODE=1\0"}, "runs with RISC0_DEV_MODE"),
                ("unit", {"unit": "Environment=RISC0_DEV_MODE=1\n"}, "set in a sequencer unit or an env file"),
                ("drop-in", {"dropin": "[Service]\n  Environment=\"RISC0_DEV_MODE=true\"\n"}, "set in a sequencer unit"),
                ("env file", {"envfile": "export RISC0_DEV_MODE=1\n"}, "an env file"),
                ("no process", {"pid": ""}, "no sequencer_service process"),
                # every process and every sequencer unit is read (a fresh reviewer: only the first match and the
                # standalone unit were): a second sequencer_service, a further sequencer's drop-in, a runtime drop-in
                ("second process", {"second": b"PATH=/usr/bin\0RISC0_DEV_MODE=1\0"}, "sequencer_service 4343"),
                ("template unit", {"template_dropin": "[Service]\nEnvironment=RISC0_DEV_MODE=1\n"}, "set in a sequencer unit"),
                ("runtime drop-in", {"run_dropin": "[Service]\nEnvironment=RISC0_DEV_MODE=1\n"}, "set in a sequencer unit")):
            with self.subTest(name=name):
                code, out = self.check(**kw)
                self.assertEqual(code, 1, out)
                self.assertIn(said, out)

    def test_install_checks_before_opening_ingress_and_closes_it_on_refusal(self):
        text = self.INSTALL.read_text()
        start = text.index("systemctl enable --now ferrata-sequencer.service")
        call = text.index('bash "$OPT/bin/ferrata-devmode-check"')
        self.assertLess(start, call, "the check runs once the sequencer is started")
        self.assertLess(call, text.index("systemctl enable --now ferrata-gateway.service"), "before the gateway opens")
        self.assertLess(call, text.index("systemctl enable caddy; systemctl restart caddy"), "before caddy opens")
        # and it runs on every install: at the script's top level, not behind a condition, a loop or in a function
        # (a fresh reviewer wrapped it in `if [ "${FERRATA_NEVER:-}" = yes ]; then ... fi` and this test still passed)
        self.assertTrue(text[:call].endswith("\n"), "the call starts its own line, unindented")
        depth = 0
        for ln in text[:call].split("\n"):
            code = re.sub(r"\$\{[^}]*\}", "", re.sub(r"(^|\s)#.*$", "", ln)).strip()  # comments and ${...} out
            depth += len(re.findall(r"(?:^|[;&|]\s*)(?:if|case|while|until|for)\b", code)) + code.count("{")
            depth -= len(re.findall(r"(?:^|[;&|]\s*)(?:fi|esac|done)\b", code)) + code.count("}")
        self.assertEqual(depth, 0, "install.sh's ferrata-devmode-check call sits inside a block")
        # the call and its failure path, run as install.sh runs them (set -euo pipefail), with a stand-in systemctl
        lines = text[call:].split("\n")
        stmt = lines[0] + "\n" + lines[1] if lines[0].endswith("\\") else lines[0]
        opt = self.directory / "opt"
        (opt / "bin").mkdir(parents=True)
        for refuses, want_code, want_calls in ((True, 1, ["stop ferrata-gateway.service caddy"]), (False, 0, [])):
            with self.subTest(refuses=refuses):
                (opt / "bin/ferrata-devmode-check").write_text("#!/bin/sh\nexit %d\n" % (1 if refuses else 0))
                calls = self.directory / "calls"
                calls.write_text("")
                script = ('set -euo pipefail; OPT="$1"; C="$2"; systemctl() { echo "$*" >> "$C"; }; ' + stmt
                          + '\necho "ingress would open"')
                r = subprocess.run(["bash", "-c", script, "t", str(opt), str(calls)], capture_output=True, text=True,
                                   timeout=20)
                self.assertEqual(r.returncode, want_code, r.stdout + r.stderr)
                self.assertEqual(calls.read_text().splitlines(), want_calls)
                self.assertEqual("ingress would open" in r.stdout, not refuses)


class NodeConfig(TemporaryTest):
    def test_real_configs_keep_allowed_hosts_untouched(self):
        for tag in TAGS:
            with self.subTest(tag=tag):
                source = self.reference(tag, "bedrock/node-config.yaml")
                target = self.directory / (tag + ".yaml")
                original = source.read_text()
                target.write_text(original)
                result = lez_shell(tag, 'lez_node_config "$1" 18080', str(target))
                self.assertEqual(result.returncode, 0, result.stderr)
                expected = original.replace(
                    "listen_address: 0.0.0.0:18080", "listen_address: 127.0.0.1:18080"
                ).replace("    swarm:\n", "    swarm:\n      host: 127.0.0.1\n")
                self.assertEqual(target.read_text(), expected)
                before_hosts = re.findall(r"^\s*allowed_hosts:.*$", original, re.MULTILINE)
                after_hosts = re.findall(r"^\s*allowed_hosts:.*$", target.read_text(), re.MULTILINE)
                self.assertEqual(after_hosts, before_hosts)
                for line in after_hosts:
                    self.assertIsNone(re.search(r"(?<![0-9])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9])", line))
                if tag == "v0.4.0":
                    self.assertEqual(after_hosts, ["    allowed_hosts: [logos-blockchain-node-0]"])

    def test_port_argument(self):
        target = self.directory / "custom.yaml"
        target.write_text("api:\n  backend:\n    listen_address: 0.0.0.0:18555\n")
        for tag in TAGS:
            with self.subTest(tag=tag):
                target.write_text("api:\n  backend:\n    listen_address: 0.0.0.0:18555\n")
                result = lez_shell(tag, 'lez_node_config "$1" 18555', str(target))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("listen_address: 127.0.0.1:18555", target.read_text())


class DeploymentSettings(ReferenceTest):
    def test_real_files_and_mismatches(self):
        for tag, expected in (("v0.4.0-rc3", "V1"), ("v0.4.0", "V2"), ("v0.4.1", "V2")):
            with self.subTest(tag=tag):
                path = self.reference(tag, "bedrock/deployment-settings.yaml")
                self.assertIn("  0: !" + expected + "\n", path.read_text())
                result = lez_shell(tag, 'lez_check_deployment "$1"', str(path))
                self.assertEqual(result.returncode, 0, result.stderr)
                other = "v0.4.0-rc3" if expected == "V2" else "v0.4.0"
                mismatch = lez_shell(other, 'lez_check_deployment "$1"', str(path))
                self.assertNotEqual(mismatch.returncode, 0)
                self.assertIn("expected 0: !", mismatch.stderr)


class DeploymentSettingsSpelling(TemporaryTest):
    def test_comment_and_indentation(self):
        for tag, era in (("v0.4.0-rc3", "V1"), ("v0.4.0", "V2"), ("v0.4.1", "V2")):
            path = self.directory / f"{tag}.yaml"
            path.write_text("eras:\n    0: !" + era + "   # the first era\n")
            self.assertEqual(lez_shell(tag, 'lez_check_deployment "$1"', str(path)).returncode, 0, tag)
            path.write_text("eras:\n  10: !" + era + "\n")
            self.assertNotEqual(lez_shell(tag, 'lez_check_deployment "$1"', str(path)).returncode, 0, tag)


class DeployForwarding(unittest.TestCase):
    def test_deploy_sh_forwards_the_tag(self):
        # deploy.sh runs the host's scripts over SSM: the chain stage (systemd-run), `run` and `programs` must carry the
        # tag, or the host builds and installs rc3 whatever the workstation asked for
        text = (TESTNET / "deploy.sh").read_text()
        self.assertIn('. "$HERE/lez-tag.sh"', text)
        self.assertIn("-E FERRATA_LEZ_TAG=$LEZ_TAG", text)
        lines = text.splitlines()
        start = next(i for i, l in enumerate(lines) if l.lstrip().startswith("run)"))
        run = "\n".join(lines[start:next(i for i in range(start, len(lines)) if lines[i].rstrip().endswith(";;")) + 1])
        ssms = [l for l in run.splitlines() if l.lstrip().startswith('ssm "')]
        self.assertEqual(len(ssms), 2, run)
        v040, ssm = ssms   # the v0.4.0 command (stops at a failed stage), then rc3's (as it was)
        self.assertEqual(ssm.count("FERRATA_LEZ_TAG=$LEZ_TAG"), 2, ssm)
        self.assertTrue(v040.lstrip().startswith('ssm "set -o pipefail; ${pre}'), v040)
        self.assertIn("| tail -n 40 || exit 1; done", v040)
        self.assertNotIn("pipefail", ssm)
        # on v0.4.0 and v0.4.1 an rc3 host's installed provision.sh (which predates lez-tag.sh) is replaced before fetch
        # runs again
        self.assertIn('if [ "$LEZ_TAG" = v0.4.0 ] || [ "$LEZ_TAG" = v0.4.1 ]; then', run)
        pre_block = run[run.index('    pre=""'):run.index("    fi\n") + len("    fi\n")]
        for tag, replaced in (("v0.4.0", True), ("v0.4.1", True), ("v0.4.0-rc3", False)):
            r = subprocess.run(["bash", "-c", "out() { echo bucket; }\n" + pre_block + 'printf %s "$pre"'],
                               env={"PATH": "/usr/bin:/bin", "LEZ_TAG": tag}, capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual("install -m 755 /opt/ferrata/src/ferrata/deploy/testnet/provision.sh" in r.stdout, replaced,
                             (tag, r.stdout))
        self.assertIn("install -m 755 /opt/ferrata/src/ferrata/deploy/testnet/provision.sh /opt/ferrata/provision.sh", run)
        self.assertIn("install -m 644 /opt/ferrata/src/ferrata/deploy/testnet/lez-tag.sh /opt/ferrata/lez-tag.sh", run)
        self.assertTrue(ssm.lstrip().startswith('ssm "${pre}FERRATA_LEZ_TAG=$LEZ_TAG /opt/ferrata/provision.sh fetch'), ssm)
        programs = next(l for l in text.splitlines() if l.lstrip().startswith("programs)"))
        self.assertIn("FERRATA_LEZ_TAG=$LEZ_TAG /opt/ferrata/src/ferrata/deploy/testnet/deploy-programs.sh", programs)


class DeploySsmStatus(TemporaryTest):
    def run_sh(self, status):
        # deploy.sh sh against a stand-in `aws` whose SSM command ends with `status`
        bindir = self.directory / "bin"
        bindir.mkdir(exist_ok=True)
        aws = bindir / "aws"
        aws.write_text(
            "#!/bin/sh\n"
            'case "$*" in\n'
            '  *describe-stacks*) echo i-0abc ;;\n'
            '  *send-command*) echo cmd-1 ;;\n'
            '  *"--query Status"*) echo "$FAKE_STATUS" ;;\n'
            '  *get-command-invocation*) printf "%s\\tout\\terr\\n" "$FAKE_STATUS" ;;\n'
            "esac\n")
        aws.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith("FERRATA_")}
        env.update({"PATH": f"{bindir}:{env.get('PATH', '/usr/bin:/bin')}", "FAKE_STATUS": status})
        return subprocess.run(["bash", str(TESTNET / "deploy.sh"), "sh", "true"], capture_output=True, text=True,
                              env=env, timeout=60)

    def test_success_and_failure(self):
        self.assertEqual(self.run_sh("Success").returncode, 0)
        for status in ("Failed", "Cancelled", "TimedOut"):
            r = self.run_sh(status)
            self.assertNotEqual(r.returncode, 0, status)
            self.assertIn("the host's command ended " + status, r.stderr)


class GenesisKeys(TemporaryTest):
    def test_real_keys_and_cross_tag_refusal(self):
        real = {tag: public_keys(self.reference(tag, "lez/sequencer/service/networks/local.json")) for tag in TAGS}
        self.assertTrue(all(len(keys) >= 2 for keys in real.values()))
        for tag, keys in real.items():
            for key in keys:
                with self.subTest(tag=tag, key=key):
                    expected_length = 64 if tag == "v0.4.0-rc3" else 66
                    self.assertEqual(len(key), expected_length)
                    if tag != "v0.4.0-rc3":
                        self.assertTrue(key.startswith("00"))
                    result = lez_shell(tag, 'lez_genesis_key_ok "$1"', key)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    # the typed keys are shared by v0.4.0 and v0.4.1 (the same form), so only a key of the other form
                    # is refused; rc3's untyped keys are refused by both, and theirs by rc3
                    for other_tag, other_keys in real.items():
                        if other_tag == tag or (other_tag != "v0.4.0-rc3" and tag != "v0.4.0-rc3"):
                            continue
                        for other_key in other_keys:
                            refused = lez_shell(tag, 'lez_genesis_key_ok "$1"', other_key)
                            self.assertNotEqual(refused.returncode, 0)

    def test_malformed_keys_are_refused(self):
        for tag in TAGS:
            for bad in ("", "00", "gg" * 32, "ab" * 31, "ab" * 33):
                with self.subTest(tag=tag, key=bad):
                    self.assertNotEqual(lez_shell(tag, 'lez_genesis_key_ok "$1"', bad).returncode, 0)
            if tag != "v0.4.0-rc3":
                wrong_type = "01" + "ab" * 32
                with self.subTest(tag=tag, key=wrong_type):
                    self.assertNotEqual(lez_shell(tag, 'lez_genesis_key_ok "$1"', wrong_type).returncode, 0)


class GenesisSalt(TemporaryTest):
    """LEZ v0.4.1's genesis salt (LEZ #1168): the form lez-tag.sh checks, what a set-up home's own config carries
    (setup --create-channel draws a fresh one into it), and a fresh salt for a config written without one to pin.
    Every tag answers; before v0.4.1 a home reads as empty (no config carries a salt)."""

    def test_salt_form(self):
        for good in ("00" * 32, "ab" * 32):
            for tag in TAGS:
                with self.subTest(tag=tag, salt=good):
                    self.assertEqual(lez_shell(tag, 'lez_genesis_salt_ok "$1"', good).returncode, 0)
        for bad in ("", "00" * 31, "00" * 33, "0x" + "00" * 32, "zz" * 32):
            with self.subTest(bad=bad):
                self.assertNotEqual(lez_shell("v0.4.1", 'lez_genesis_salt_ok "$1"', bad).returncode, 0)

    def test_home_genesis_salt(self):
        def home(genesis):
            path = self.directory / "home"
            path.mkdir(exist_ok=True)
            config = {"bedrock_config": {"channel_id": "01" * 32}, "genesis": genesis}
            (path / "sequencer_config.json").write_text(json.dumps(config))
            return path

        salted = home({"channel_params": {"finality_depth": 35}, "salt": "65" * 32, "actions": []})
        for tag in TAGS:  # the reader is tag-independent: it reads whatever the home's config carries
            with self.subTest(tag=tag):
                r = lez_shell(tag, 'lez_home_genesis_salt "$1"', str(salted))
                self.assertEqual((r.returncode, r.stdout.strip()), (0, "65" * 32), r.stderr)
        # a home with no genesis (a joiner's), no config at all, or a broken one: empty, never an error
        joiner = self.directory / "joiner"
        joiner.mkdir()
        for path in (joiner, self.directory / "missing", home(None)):
            with self.subTest(path=path.name):
                r = lez_shell("v0.4.1", 'lez_home_genesis_salt "$1"', str(path))
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        (salted / "sequencer_config.json").write_text("{")
        r = lez_shell("v0.4.1", 'lez_home_genesis_salt "$1"', str(salted))
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_fresh_genesis_salt(self):
        for tag in TAGS:
            with self.subTest(tag=tag):
                r = lez_shell(tag, 'lez_fresh_genesis_salt')
                salt = r.stdout.strip()
                self.assertEqual((r.returncode, len(salt)), (0, 64), r.stderr)
                self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", salt), salt)
                other = lez_shell(tag, 'lez_fresh_genesis_salt').stdout.strip()
                self.assertNotEqual(salt, other, "a fresh salt is drawn every time")
                self.assertEqual(lez_shell(tag, 'lez_genesis_salt_ok "$1"', salt).returncode, 0)

    def test_v041_local_json_carries_a_salt(self):
        # the config install.sh writes for a new chain starts from LEZ's local.json, which names its salt at v0.4.1
        path = self.reference("v0.4.1", "lez/sequencer/service/networks/local.json")
        salt = json.loads(path.read_text())["genesis"]["salt"]
        self.assertRegex(salt, r"^[0-9a-f]{64}$")
        self.assertEqual(lez_shell("v0.4.1", 'lez_genesis_salt_ok "$1"', salt).returncode, 0)
        for tag in ("v0.4.0-rc3", "v0.4.0"):
            with self.subTest(tag=tag):
                other = self.reference(tag, "lez/sequencer/service/networks/local.json")
                self.assertNotIn("salt", json.loads(other.read_text())["genesis"])


class R0vm(TemporaryTest):
    def make_r0vm(self, home, version, target="x86_64-unknown-linux-gnu"):
        binary = home / "extensions" / ("v" + version + "-cargo-risczero-" + target) / "r0vm"
        binary.parent.mkdir(parents=True, exist_ok=True)
        binary.write_text("#!/bin/sh\n")
        binary.chmod(0o755)
        return binary

    def test_version_and_first_home(self):
        for tag, expected in TAGS.items():
            with self.subTest(tag=tag):
                first = self.directory / (tag + "-first")
                second = self.directory / (tag + "-second")
                other_version = "3.1.0" if expected["r0vm"] == "3.0.5" else "3.0.5"
                self.make_r0vm(first, other_version)
                wanted = self.make_r0vm(second, expected["r0vm"])
                result = lez_shell(tag, 'lez_find_r0vm "$1" "$2"', str(first), str(second))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), str(wanted))
                also = self.make_r0vm(first, expected["r0vm"], "another-target")
                result = lez_shell(tag, 'lez_find_r0vm "$1" "$2"', str(first), str(second))
                self.assertEqual(result.stdout.strip(), str(also))
                missing = lez_shell(tag, 'lez_find_r0vm "$1"', str(self.directory / "missing"))
                self.assertEqual(missing.returncode, 1)
                self.assertEqual(missing.stdout, "")


class DeploymentSources(ReferenceTest):
    def test_program_loader_deploy_flags_did_not_change(self):
        source = "lez/wallet/src/cli/programs/program_loader.rs"
        rc3 = self.reference("v0.4.0-rc3", source).read_bytes()
        v040 = self.reference("v0.4.0", source).read_bytes()
        self.assertEqual(v040, rc3)
        v041 = self.reference("v0.4.1", source).read_bytes()
        self.assertEqual(v041, rc3)   # v0.4.1 changes none of the wallet's program-loader CLI
        for flag in ("elf", "header", "segments", "immutable", "payer"):
            self.assertRegex(v040.decode(), r"#\[arg\(long[^]]*\)\]\s+" + flag + ":")

    def test_no_active_rc3_path_or_commit_outside_shared_library(self):
        literal = re.compile(r"lez-v0\.4\.0-rc3|bafd07be0701398f9bc435f73ab05e9a7936c301")
        failures = []
        # Executable deployment code only. Historical generated evidence and test fixtures are data, not
        # configuration used by the tag-selected deployment path. Their comments may also name old pins.
        for path in TESTNET.rglob("*"):
            if not path.is_file() or path == LIB or "tests" in path.parts or "test" in path.parts:
                continue
            is_script = path.suffix in (".sh", ".py") or path.parent == TESTNET / "host" / "bin"
            if not is_script:
                continue
            for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                if literal.search(line):
                    failures.append(str(path.relative_to(ROOT)) + ":" + str(number))
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
