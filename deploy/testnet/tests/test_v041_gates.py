#!/usr/bin/env python3
"""The v0.4.1 mode of deploy/testnet/v040-gates.py (--tag v0.4.1): the gates of V041-REDEPLOY.md against this tree's
v0.4.1 records, the records it does not have yet, tampered copies, and the v0.4.0 mode unchanged.

    python3 -I deploy/testnet/tests/test_v041_gates.py

- On this tree, as of today: the selector, the v0.4.1 program records, the v0.4.1 fork rehearsal and the v0.4.1 round
  trip pass; the gates whose artifacts were not given are NOT CHECKED; and every gate whose record or pin the
  redeploy has not made yet FAILs naming what is missing (the deploy scripts' and the day-one kit's v0.4.1 pins, the
  clients' v0.4.1 build record, CI's v0.4.1 attest record, the site's zone pins).
- Tampered trees: a v0.4.0 id where a v0.4.1 one belongs (deploy_core.py's LEZ041_BRIDGES, the v0.4.1 record's
  bridge row, a rehearsal configuration naming v0.4.0's bridge), a widened v0.4.0 pairing set, a loader-cap guard
  removed or left inert, a round-trip record that is only a directory, and the zone pin's halves apart: a
  web-config.py that writes the key from somewhere else than §3.5's host record (or serves a config without it), and
  a wallet client that reads the key but never compares it (or a page that never passes it).
- Without --tag (and with --tag v0.4.0) the script's output and exit status are what they are today, gate for gate.
Nothing leaves this machine, nothing runs `aws`, scratch stays in .scratch/.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
SCRATCH = ROOT / ".scratch"
GATES = TESTNET / "v040-gates.py"
# lez/results/v0.4.0/ids-v0.4.0.tsv and lez/results/v0.4.1/ids-v0.4.1.tsv: {guest: (image id, sha256)}


def tsv(tag):
    out = {}
    for line in (ROOT / f"lez/results/{tag}/ids-{tag}.tsv").read_text().splitlines()[1:]:
        c = line.split("\t")
        out[c[0]] = (c[1], c[2])
    return out


# Whether this tree's web-config.py writes the wallet config's zoneId yet (its v0.4.1 pin's writer): the zone-pins gate
# passes once it does, and the as-of-today expectations follow it.
ZONE_WRITER = "zoneId" in (ROOT / "deploy/testnet/web-config.py").read_text()


# The last committed v0.4.1 box-build record, by number, as the host-binaries gate takes it.
LAST_BOX_RECORD = max((p.relative_to(ROOT).as_posix() for p in ROOT.glob("cli/results/v041-box-builds-*/SHA256SUMS")),
                      key=lambda r: int(re.search(r"v041-box-builds-(\d+)/", r).group(1)), default=None)


class Temporary(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        import tempfile
        self.temp = tempfile.TemporaryDirectory(prefix="test-v041-gates-", dir=SCRATCH)
        self.d = pathlib.Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def gates(self, root, *args, tag="v0.4.1"):
        """v040-gates.py over `root` (a tree or this one): (exit status, {gate: (status, detail)})."""
        argv = [sys.executable, "-I", str(GATES), "--root", str(root), "--tag", tag, "--json", *args]
        r = subprocess.run(argv, capture_output=True, text=True, timeout=580)
        return r.returncode, {g["gate"]: (g["status"], g["detail"]) for g in json.loads(r.stdout)}

    def tree(self):
        """A tree with the files the v0.4.1 gates read (their copies; each case then breaks one)."""
        t = self.d / "tree"
        # the selector gate runs lez-select.sh's own test: a link to this tree's, which then tests this tree's
        # selector and manifests (the test finds them from its resolved path)
        (t / "lez/scripts").mkdir(parents=True)
        shutil.copy(ROOT / "lez/scripts/lez-select.sh", t / "lez/scripts/lez-select.sh")
        (t / "lez/scripts/test_lez_select.py").symlink_to(ROOT / "lez/scripts/test_lez_select.py")
        shutil.copytree(ROOT / "lez/lockfiles", t / "lez/lockfiles")
        (t / "lez/results/v0.4.1").mkdir(parents=True)
        shutil.copy(ROOT / "lez/results/v0.4.1/ids-v0.4.1.tsv", t / "lez/results/v0.4.1/ids-v0.4.1.tsv")
        (t / "lez/results/v0.4.0").mkdir(parents=True)
        shutil.copy(ROOT / "lez/results/v0.4.0/ids-v0.4.0.tsv",
                    t / "lez/results/v0.4.0/ids-v0.4.0.tsv")   # the pairing compares both tags' bridge builds
        for rel in ("docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv", "docs/image-ids.md",
                    "deploy/testnet/deploy.sh", "deploy/testnet/deploy-programs.sh",
                    "deploy/testnet/deploy-extra-programs.sh", "deploy/testnet/web-config.py",
                    "deploy/testnet/host/bin/ferrata-gasdrop-setup", "lez/testnet04/day1.sh",
                    "vault/script/deploy_core.py"):
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, t / rel)
        return t


class ThisTree(Temporary):
    """The v0.4.1 mode on this tree, as of today: what passes, what is NOT CHECKED, and what fails naming the record
    the redeploy still has to make (V041-REDEPLOY.md)."""

    def test_as_of_today(self):
        rc, g = self.gates(ROOT)
        self.assertEqual(rc, 1)
        # the host scripts' v0.4.1 mode (publisher-pins, gas-drop), the round trip's record (roundtrip-v041), the fork
        # rehearsal's (post-f1-rehearsal) and the attest run's (private-attest) are in
        passing = ("selector", "guest-records", "rule-b-accepted", "publisher-pins", "gas-drop", "roundtrip-v041",
                   "post-f1-rehearsal", "private-attest") + (("zone-pins",) if ZONE_WRITER else ())
        for name in passing:
            self.assertEqual(g[name][0], "PASS", (name, g[name]))
        for name in ("programs", "host-binaries", "bridge-binaries", "web"):
            self.assertEqual(g[name][0], "NOT CHECKED", (name, g[name]))
        for name in () if ZONE_WRITER else ("zone-pins",):
            self.assertEqual(g[name][0], "FAIL", (name, g[name]))
        self.assertEqual(sorted(g), sorted(("selector", "guest-records", "programs", "publisher-pins", "host-binaries",
                                            "bridge-binaries", "rule-b-accepted", "post-f1-rehearsal",
                                            "private-attest", "gas-drop", "web", "roundtrip-v041", "zone-pins")))
        # each failure names what is missing, from the tree's records only
        self.assertIn("v0.4.1 is a selector tag", g["selector"][1])
        self.assertIn("15 LEZ programs", g["guest-records"][1])
        self.assertIn(f"(the record: {LAST_BOX_RECORD})", g["host-binaries"][1])
        self.assertIn("vault/results/fork-rehearsal-v041-f1 (a record check, not a rerun)", g["post-f1-rehearsal"][1])
        self.assertNotIn("LEZ040_BRIDGES", g["post-f1-rehearsal"][1])    # the pairing itself passes
        self.assertIn("CI's check stage passes the v0.4.1 attest record", g["private-attest"][1])
        if not ZONE_WRITER:   # the writer's half: web-config.py does not write the wallet config's zoneId yet
            self.assertIn("web-config.py on LEZ v0.4.1 does not write the wallet config's zoneId from the host record",
                          g["zone-pins"][1])
            self.assertIn("/var/lib/ferrata/status/zone/zone-id.txt", g["zone-pins"][1])
            self.assertNotIn("net.js does not pin", g["zone-pins"][1])
            self.assertNotIn("app.js does not pass", g["zone-pins"][1])

    def test_the_gate_table_and_the_v040_only_flags(self):
        """The v0.4.1 mode keeps every v0.4.0 gate name and adds roundtrip-v041 and zone-pins; --only of a v0.4.1-only
        gate is refused by the v0.4.0 mode (as an unknown --always was), and the v0.4.1 mode refuses a v0.4.1 run of
        a gate it does not have (it has them all)."""
        rc, g = self.gates(ROOT, "--only", "roundtrip-v041")
        self.assertEqual(rc, 0)   # the record is in the tree and its check passes
        self.assertEqual(sorted(g), ["roundtrip-v041"])
        for argv, tag in ((["--only", "roundtrip-v041"], "v0.4.0"), (["--only", "zone-pins"], "v0.4.0")):
            with self.subTest(argv=argv, tag=tag):
                r = subprocess.run([sys.executable, "-I", str(GATES), *argv, "--tag", tag], capture_output=True,
                                   text=True, timeout=580)
                self.assertEqual(r.returncode, 2)   # argparse's refusal, as an unknown --only always was
                self.assertIn("not a gate of the v0.4.0 mode", r.stderr)


class V040ModeUnchanged(Temporary):
    """Without --tag (and with --tag v0.4.0) the gates are the v0.4.0 ones with today's statuses and output."""

    def run_gates(self, *argv):
        return subprocess.run([sys.executable, "-I", str(GATES), *argv], capture_output=True, text=True, timeout=580)

    def test_no_flag_is_tag_v040(self):
        plain, tagged = self.run_gates(), self.run_gates("--tag", "v0.4.0")
        self.assertEqual((plain.returncode, plain.stdout, plain.stderr), (tagged.returncode, tagged.stdout, tagged.stderr))
        self.assertEqual(plain.returncode, 1)
        gates = [re.match(r"^(PASS|FAIL|NOT CHECKED) +([^ ]+) +(.*)$", l).groups() for l in plain.stdout.splitlines()]
        self.assertEqual([g[1] for g in gates], ["selector", "guest-records", "programs", "publisher-pins",
                                                 "host-binaries", "bridge-binaries", "rule-b-accepted",
                                                 "post-f1-rehearsal", "private-attest", "gas-drop", "web"])
        self.assertEqual([g[0] for g in gates], ["PASS", "PASS", "NOT CHECKED", "PASS", "NOT CHECKED", "NOT CHECKED",
                                                 "PASS", "PASS", "PASS", "PASS", "NOT CHECKED"])
        self.assertIn("(V040-REDEPLOY.md §2)", plain.stderr)
        self.assertIn("(V041-REDEPLOY.md)", self.run_gates("--tag", "v0.4.1").stderr)


class GuestRecords(Temporary):
    """guest-records on v0.4.1: the 15 programs of lez/results/v0.4.1/ids-v0.4.1.tsv, and the checkpoint guests and
    release_31 still the post-F-1 v0.4.0 ones (ADR 0067)."""

    def test_this_tree_passes(self):
        _, g = self.gates(ROOT, "--only", "guest-records")
        self.assertEqual(g["guest-records"][0], "PASS", g["guest-records"])

    def test_refusals(self):
        t = self.tree()
        ids = t / "lez/results/v0.4.1/ids-v0.4.1.tsv"
        rows = ids.read_text().splitlines()
        ids.write_text("\n".join(rows[:-1]) + "\n")   # a program short
        _, g = self.gates(t, "--only", "guest-records")
        self.assertEqual(g["guest-records"][0], "FAIL")
        self.assertIn("records 14 programs, not 15", g["guest-records"][1])
        ids.write_text("\n".join(rows) + "\n")
        ck = t / "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv"
        ck.write_text("\n".join(l for l in ck.read_text().splitlines() if "checkpoint_b_lez040" not in l) + "\n")
        _, g = self.gates(t, "--only", "guest-records")
        self.assertIn("no post-F-1 v0.4.0 record of checkpoint_b_lez040", g["guest-records"][1])
        image_ids = t / "docs/image-ids.md"
        image_ids.write_text(re.sub(r"0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd", "0x" + "00" * 32,
                                    image_ids.read_text()))
        _, g = self.gates(t, "--only", "guest-records")
        self.assertIn("does not name release_31's id", g["guest-records"][1])


class PublisherPins(Temporary):
    """publisher-pins on v0.4.1: the tree's pins (which fail today, naming rc3's B1 bridge) and the loader-cap guard
    (LEZ #1165) the deploy scripts run before anything is planned or paid."""

    def test_this_tree_pins_v041s_programs(self):
        # the host scripts' port: bundle, the program deploy and the day-one kit pin v0.4.1's builds on v0.4.1
        _, g = self.gates(ROOT, "--only", "publisher-pins")
        self.assertEqual(g["publisher-pins"][0], "PASS", g["publisher-pins"])
        self.assertIn("pin v0.4.1's", g["publisher-pins"][1])
        self.assertIn("loader caps", g["publisher-pins"][1])

    def test_the_loader_cap_guard(self):
        t = self.tree()
        programs = t / "deploy/testnet/deploy-programs.sh"
        text = programs.read_text()
        self.assertIn("lez/scripts/load-limits.py", text)
        programs.write_text(re.sub(r"\n  if \[ \"\$LEZ_TAG\" = v0\.4\.1 \]; then\n.*?\n  fi\n", "\n", text,
                                   flags=re.S))
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("does not run lez/scripts/load-limits.py on LEZ v0.4.1", g["publisher-pins"][1])
        programs.write_text(text.replace("caps\" >&2; exit 1; }", "caps\" >&2; }"))   # the refusal left inert
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("keeps deploying when lez/scripts/load-limits.py refuses a program on v0.4.1",
                      g["publisher-pins"][1])
        programs.write_text(text)
        extra = t / "deploy/testnet/deploy-extra-programs.sh"
        extra.write_text(re.sub(r"\n  if \[ \"\$LEZ_TAG\" = v0\.4\.1 \]; then\n.*?\n  fi\n", "\n", extra.read_text(),
                                flags=re.S))
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("deploy-extra-programs.sh does not run lez/scripts/load-limits.py", g["publisher-pins"][1])
        # the guard running on another tag is refused too
        programs.write_text(text.replace('if [ "$LEZ_TAG" = v0.4.1 ]; then',
                                         'if [ "$LEZ_TAG" = v0.4.1 ] || [ "$LEZ_TAG" = v0.4.0 ]; then'))
        _, g = self.gates(t, "--only", "publisher-pins")
        self.assertIn("runs its v0.4.1 loader-cap check on another tag", g["publisher-pins"][1])


class HostBinaries(Temporary):
    """host-binaries on v0.4.1: no clients' build record exists yet, so the gate fails naming it (NOT CHECKED without
    --art) and never passes on v0.4.0's record; a record that appears is held to the v0.4.0 gate's own checks, on the
    v0.4.1 script's own steps (V041_BUILD_STEPS, the host binaries' `hosts` among them)."""

    def stand_ins(self, art):
        art.mkdir(parents=True, exist_ok=True)
        for name in ("ferrata-day1", "ferrata-updater", "attest-monitor", "ferrata", "ferrata-relayer",
                     "ferrata-gasdrop", "seqnet-fund"):
            (art / name).write_bytes(b"\x7fELF stand-in " + name.encode())
        (art / "gasdrop.bin").write_bytes(b"\x7fELF gasdrop_31 stand-in")
        return art

    def sha(self, path):
        import hashlib
        return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()

    def gates_module(self):
        """The gate itself, imported, to run one record check at a time (their `git` reads run on this repository,
        whatever --root's tree holds)."""
        import importlib.util
        from unittest import mock
        spec = importlib.util.spec_from_file_location("v040_gates_v041_under_test", GATES)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(module)
        return module

    def head(self):
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()

    def archive_sha256(self, commit):
        """sha256 of this repository's `git archive --format=tar COMMIT`, as the gate's build_archive_problem runs it
        (git's own variables left out, the settings that change an archive fixed on the command line)."""
        import hashlib
        h = hashlib.sha256()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_ATTR_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
        with subprocess.Popen(["git", "-c", "tar.umask=002", "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                               "-c", "core.attributesFile=" + os.devnull, "-c", "protocol.allow=never",
                               "archive", "--format=tar", commit],
                              cwd=ROOT, stdout=subprocess.PIPE, env=env) as p:
            for chunk in iter(lambda: p.stdout.read(1 << 20), b""):
                h.update(chunk)
            self.assertEqual(p.wait(timeout=300), 0)
        return h.hexdigest()

    def record(self, t, art, commit=None, archive=None, steps=None, drop_test=None, env_names=None):
        """A v0.4.1 clients' record in cli/results/v041-box-builds-1/build.sh's own format, naming the stand-ins:
        logs/steps.txt as that script's step lines end it (ALL PASSED), logs/info.log with its commit line, its
        archive line and its build.sh sha256 line, logs/tests.log with the release-journal test and the relayer's
        C-18 to C-22 tests passing, and both records the gate reads (SHA256SUMS,
        lez/results/v0.4.1/host-binaries.sha256). The commit, the archive digest and the script's sha256 are this
        tree's real values, so the checks that read them pass; the binaries are stand-ins. `commit`, `archive` or
        `steps` override one part for the refusal cases; `drop_test` leaves that test out of the library session."""
        m = self.gates_module()
        head = commit or self.head()
        rec = t / "cli/results/v041-box-builds-1"
        shutil.rmtree(rec, ignore_errors=True)
        (rec / "logs").mkdir(parents=True)
        shutil.copy(ROOT / "cli/results/v041-box-builds-1/build.sh", rec / "build.sh")
        names = list(steps) if steps is not None else list(m.V041_BUILD_STEPS)
        (rec / "logs/steps.txt").write_text("".join(f"{n} exit 0 1 s 00:00:00\n" for n in names) + "ALL PASSED\n")
        (rec / "logs/info.log").write_text(
            f"commit {head}\n"
            f"src.tar sha256 {archive or self.archive_sha256(head)} (git get-tar-commit-id: {head})\n"
            f"build.sh sha256 {self.sha(rec / 'build.sh')}\n"
            "LEZ v0.4.1 347821138182b9daf09b5a8472ef003d959f51b2\n"
            + (f"environment (names): {' '.join(env_names)}\n" if env_names else "")
            # the info step ends with the host binaries' sha256s, as the script's own info.log does (the gate takes
            # host-binaries.sha256's lines for ferrata-day1 and ferrata-updater only where the last record names them)
            + "".join(f"{self.sha(art / b)}  {b}\n" for b in ("ferrata-day1", "ferrata-updater")))
        lib = ["flow::tests::a_release_input_gets_its_journal_beside_it_as_the_rc3_build_writes_it",
               *(name for _, name in m.RELAYER_FIX_TESTS)]
        lib = [n for n in lib if n != drop_test]
        (rec / "logs/tests.log").write_text(
            "     Running unittests src/lib.rs (target/debug/deps/ferrata_cli-55fca00d458b6b03)\n\n"
            f"running {len(lib)} tests\n"
            + "".join(f"test {n} ... ok\n" for n in lib) + "\n"
            f"test result: ok. {len(lib)} passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 3.01s\n\n"
            "     Running tests/lez_version.rs (target/debug/deps/lez_version)\n\n"
            "test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s\n\n"
            "     Running tests/keys.rs (target/debug/deps/keys)\n\n"
            "test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s\n")
        (rec / "SHA256SUMS").write_text("".join(
            self.sha(art / b) + f"  ./tools-v041/{b}\n"
            for b in ("ferrata", "ferrata-relayer", "ferrata-gasdrop", "seqnet-fund", "attest-monitor")))
        hosts = t / "lez/results/v0.4.1/host-binaries.sha256"
        hosts.parent.mkdir(parents=True, exist_ok=True)
        hosts.write_text("".join(self.sha(art / b) + f"  {b}\n" for b in ("ferrata-day1", "ferrata-updater")))
        return rec

    def test_not_checked_without_art(self):
        # this tree has the record (cli/results/v041-box-builds-1): named; a tree without one: its absence named
        _, g = self.gates(ROOT, "--only", "host-binaries")
        self.assertEqual(g["host-binaries"][0], "NOT CHECKED")
        self.assertIn(f"give --art DIR (the v0.4.1 host binaries) (the record: {LAST_BOX_RECORD})",
                      g["host-binaries"][1])
        _, g = self.gates(self.tree(), "--only", "host-binaries")
        self.assertEqual(g["host-binaries"][0], "NOT CHECKED")
        self.assertIn("no LEZ v0.4.1 clients' build record is committed", g["host-binaries"][1])

    def test_a_v040_record_never_stands_for_v041(self):
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        self.assertIn("no LEZ v0.4.1 clients' build record is committed", g["host-binaries"][1])
        self.assertIn("ferrata is not a recorded v0.4.1 build", g["host-binaries"][1])
        # a staged ferrata that a v0.4.0 record does name: said so, not silently unmatched
        record = t / "cli/results/v040-box-builds-5/SHA256SUMS"
        record.parent.mkdir(parents=True)
        record.write_text(self.sha(art / "ferrata") + "  ./tools-v040/ferrata\n")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertIn("(it is a v0.4.0 build, named by the v0.4.0 records)", g["host-binaries"][1])

    def test_a_v041_record_is_held_to_its_own_checks(self):
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        record = t / "cli/results/v041-box-builds-1/SHA256SUMS"
        record.parent.mkdir(parents=True)
        record.write_text(self.sha(art / "ferrata") + "  ./tools-v041/ferrata\n")
        (record.parent / "logs").mkdir()
        (record.parent / "logs/info.log").write_text("commit " + "0" * 40 + "\n")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        for said in ("logs/steps.txt does not show the build's steps", "does not record the archive",
                     "no build.sh sha256 line", "cannot be checked for internal review C-8",
                     "logs/tests.log does not show"):
            self.assertIn(said, g["host-binaries"][1], said)
        self.assertIn("v041-box-builds-1", g["host-binaries"][1])

    def test_the_committed_script_is_the_one_the_steps_name(self):
        """cli/results/v041-box-builds-1/build.sh parses, and its invocation block runs exactly the steps the gate's
        V041_BUILD_STEPS names, in its order — the record's steps.txt is held to what that script runs."""
        m = self.gates_module()
        script = ROOT / "cli/results/v041-box-builds-1/build.sh"
        r = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = script.read_text()
        tail = text[text.rindex("\nstep archive\n"):]   # its step-invocation block, at the end
        self.assertEqual(re.findall(r"(?:^|; then )step (\S+?)[;\n]", tail, re.M), list(m.V041_BUILD_STEPS))
        # the two records one run makes: the host binaries' sha256s in host-binaries.sha256's format (by file name)
        self.assertIn("printf '%s  %s\\n' \"$sum\" \"$b\"", text)
        for tool in ("ferrata-day1", "ferrata-updater", "attest-monitor", "ferrata", "ferrata-relayer",
                     "ferrata-gasdrop", "seqnet-fund"):
            self.assertIn(tool, text)
        self.assertIn("347821138182b9daf09b5a8472ef003d959f51b2", text)

    def test_a_record_in_the_scripts_format_passes_the_record_checks(self):
        """A v0.4.1 record as the committed script writes it (steps.txt, the info step's commit line, the script's
        own sha256, the release-journal test) passes every record check the gate runs on it; only the stand-in
        binaries themselves are left to refuse."""
        m = self.gates_module()
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        rec = self.record(t, art)
        rel = os.path.relpath(rec / "SHA256SUMS", t)
        for check, why in (("steps", m.build_steps_problem(str(t), rel, m.V041_BUILD_STEPS)),
                           ("archive", m.build_archive_problem(str(t), rel)),
                           ("script", m.build_script_problem(str(t), rel)),
                           ("C-8", m.chain_pin_problem(str(t), rel)),
                           ("release journal", m.release_journal_problem(str(t), self.sha(art / "ferrata"), None, rel))):
            self.assertIsNone(why, (check, why))
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")   # the stand-ins are no builds and not executable
        for said in ("logs/steps.txt does not show", "does not record the archive", "no build.sh sha256 line",
                     "does not name the committed", "internal review C-8", "logs/tests.log does not show",
                     "is not in cli/results/v041-box-builds-1/SHA256SUMS", "is not a recorded v0.4.1 build"):
            self.assertNotIn(said, g["host-binaries"][1], said)
        self.assertIn("no executable ferrata-day1", g["host-binaries"][1])   # the stand-ins, not the record

    def test_the_committed_records_pass_the_record_checks(self):
        """Every committed v0.4.1 box-build record (cli/results/v041-box-builds-*), through the gate's own record checks
        (no --art needed): its steps, its archive (git archive of its commit, recomputed), its folder's build.sh, C-8 and
        the release-journal test on its ferrata. A later edit to a record's build.sh, or a step's log, fails here, not
        first at the owner's --art run. The relayer's C-18 to C-22 tests too."""
        m = self.gates_module()
        records = sorted(ROOT.glob("cli/results/v041-box-builds-*/SHA256SUMS"))
        self.assertTrue(records, "no v0.4.1 box-build record is committed")
        for rec in records:
            rel = str(rec.relative_to(ROOT))
            ferrata = next(l.split()[0] for l in rec.read_text().splitlines() if l.endswith("/ferrata"))
            for check, why in (("steps", m.build_steps_problem(str(ROOT), rel, m.V041_BUILD_STEPS)),
                               ("archive", m.build_archive_problem(str(ROOT), rel)),
                               ("script", m.build_script_problem(str(ROOT), rel)),
                               ("C-8", m.chain_pin_problem(str(ROOT), rel)),
                               ("release journal", m.release_journal_problem(str(ROOT), ferrata, None, rel)),
                               ("C-18 to C-22", m.relayer_fixes_problem(str(ROOT), rel))):
                with self.subTest(record=rel, check=check):
                    self.assertIsNone(why, why)

    def test_a_superseded_records_binaries_are_refused(self):
        """Binaries the first record names, with a later record naming other builds: the gate takes the last record
        alone (as the v0.4.0 gate takes v040-box-builds-5), so they are not recorded v0.4.1 builds."""
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        self.record(t, art)
        later = t / "cli/results/v041-box-builds-2/SHA256SUMS"
        later.parent.mkdir(parents=True)
        later.write_text("".join(f"{'cd' * 32}  ./tools-v041/{b}\n"
                                 for b in ("ferrata", "ferrata-relayer", "ferrata-gasdrop", "seqnet-fund", "attest-monitor")))
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        for b in ("ferrata", "seqnet-fund", "ferrata-gasdrop", "ferrata-day1"):
            self.assertIn(f"{b} is not a recorded v0.4.1 build", g["host-binaries"][1])

    def test_the_host_binaries_record_alone_is_not_enough(self):
        """lez/results/v0.4.1/host-binaries.sha256 naming every staged binary, and no clients' record: the record checks
        (steps, archive, build.sh, C-8, the release-journal test) run on a clients' record only, so the gate fails
        saying so rather than passing on checks it never ran."""
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        lines = [f"{self.sha(f)}  {f.name}" for f in sorted(art.iterdir()) if f.is_file()]
        (t / "lez/results/v0.4.1/host-binaries.sha256").write_text("\n".join(lines) + "\n")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        self.assertIn("no LEZ v0.4.1 clients' build record is committed (cli/results/v041-box-builds-*/SHA256SUMS",
                      g["host-binaries"][1])

    def test_the_same_record_with_one_thing_wrong(self):
        """The same record with its info.log naming a v0.4.0 commit (v040-box-builds-4's, where this tree's archive
        belongs), a step missing from steps.txt (v0.4.0's seven, without the host binaries'), or a build.sh that is
        not the one that ran: each is refused."""
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        v040 = (ROOT / "cli/results/v040-box-builds-4/logs/info.log").read_text().splitlines()[0].split()[1]
        self.record(t, art, commit=v040, archive=self.archive_sha256(self.head()))
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertIn(v040[:8], g["host-binaries"][1])
        self.assertIn("git archive", g["host-binaries"][1])
        m = self.gates_module()
        self.record(t, art, steps=[n for n in m.V041_BUILD_STEPS if n != "hosts"])
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertIn("logs/steps.txt does not show the build's steps ("
                      + ", ".join(m.V041_BUILD_STEPS) + ")", g["host-binaries"][1])
        # the committed build.sh is not the one whose sha256 info.log records
        self.record(t, art)
        (t / "cli/results/v041-box-builds-1/build.sh").write_text(
            (ROOT / "cli/results/v041-box-builds-1/build.sh").read_text() + "# changed\n")
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertIn("does not name the committed", g["host-binaries"][1])

    def test_a_record_without_the_relayers_fixes_is_refused(self):
        """The v0.4.1 record's library session must show each test internal review names for the relayer's C-18 to
        C-22 passing, as the v0.4.0 gate requires of build-5 (the redeploy's relayer is this record's build): with one
        left out the gate fails naming it, with all of them it says nothing of them (the stand-ins fail the checks
        that run them); the committed v0.4.1 records have all ten."""
        t = self.tree()
        art = self.stand_ins(self.d / "art")
        m = self.gates_module()
        self.record(t, art)
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertNotIn("C-18 to C-22", g["host-binaries"][1])
        for fix, name in (m.RELAYER_FIX_TESTS[0], m.RELAYER_FIX_TESTS[-1]):
            with self.subTest(left_out=name):
                self.record(t, art, drop_test=name)
                _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
                self.assertEqual(g["host-binaries"][0], "FAIL")
                self.assertIn(f"C-18 to C-22 tested and passing in its library session ({fix} {name})",
                              g["host-binaries"][1])
        # every test present, but run with the real-node tests skipped (cargo prints a skipped one ok): refused
        self.record(t, art, env_names=["CARGO_HOME", "FERRATA_SKIP_ANVIL_TESTS", "PATH"])
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertEqual(g["host-binaries"][0], "FAIL")
        self.assertIn("the tests ran with FERRATA_SKIP_ANVIL_TESTS set", g["host-binaries"][1])
        self.record(t, art, env_names=["CARGO_HOME", "PATH"])
        _, g = self.gates(t, "--only", "host-binaries", "--art", str(art))
        self.assertNotIn("FERRATA_SKIP_ANVIL_TESTS", g["host-binaries"][1])
        records = sorted(ROOT.glob("cli/results/v041-box-builds-*/SHA256SUMS"))
        self.assertTrue(records)
        for rec in records:
            with self.subTest(record=str(rec.relative_to(ROOT))):
                self.assertIsNone(m.relayer_fixes_problem(str(ROOT), str(rec.relative_to(ROOT))))


class PostF1Rehearsal(Temporary):
    """post-f1-rehearsal on v0.4.1: deploy_core.py pairs the v0.4.1 bridge build with the v0.4.0 checkpoint guests and
    FerrataVaultV040, v0.4.0's pairing set not widened; and the rehearsal record, checked as the v0.4.0 form checks
    its own."""

    def good(self, t):
        """A v0.4.1 rehearsal record that passes: the v0.4.1 bridge in lezConfig, the v0.4.0 post-F-1 guests."""
        import runpy
        core = runpy.run_path(str(t / "vault/script/deploy_core.py"))
        ck = {}
        for line in (t / "docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/ids.tsv").read_text().splitlines()[1:]:
            c = line.split("\t")
            ck[c[1]] = c[2]
        vault, prover = "0x5A" + "5a" * 19, "0x" + "c3" * 20
        config = {"bedrockGenesisId": "0x" + "11" * 32, "channelId": "0x" + "22" * 32, "bridgeHeader": "0x" + "33" * 32,
                  "bridgeImageId": tsv("v0.4.1")["ferrata_bridge"][0], "evmChainId": 11155111, "vault": vault.lower(),
                  "attestationRootId": "0x" + "44" * 32, "salt": "0x" + "55" * 32}
        rec = t / "vault/results/fork-rehearsal-v041-f1"
        rec.mkdir(parents=True, exist_ok=True)
        files = {
            "params.json": {"checkpointImageIdB": ck["checkpoint_b_lez040"], "checkpointImageIdA": ck["checkpoint_lez040"],
                            "releaseImageId": "0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd",
                            "lezConfigId": core["config_id"](config), "lezConfig": config,
                            "genesisState": "0x" + "9a" * 32, "nMin": 4, "tMin": 3},
            "deployment.json": {"chainId": 11155111, "complete": True, "vault": vault},
            "deploy.txt": "fork-dry-x: read back from the chain:\n  vault contract         FerrataVaultV040\n",
            "README.md": "the v0.4.1 rehearsal\n",
            "transcript.txt": (f"13:00:00 FERRATA_OK candidate submitted: submitCandidate(c, prover, seal), prover {prover} (gas 380000)\n"
                               "13:00:01 FERRATA_OK finalizeAttested: final, burn root accepted\n"
                               "13:00:02 FERRATA_OK release 0 paid (wei) 999000000000000\n"
                               f"13:00:03 FERRATA_OK claimOwed by {prover.upper().replace('0X', '0x')} paid (wei) 2000000000000\n"
                               "13:00:03 FERRATA_OK release 0 replayed: refused with NullifierAlreadyUsed\n13:00:04 FORK REHEARSAL 31 OK\n")}
        for name, body in files.items():
            (rec / name).write_text(body if isinstance(body, str) else json.dumps(body))
        return rec, files, config, ck

    def test_this_tree_passes_and_a_tree_without_the_record_fails(self):
        """The record vault/results/fork-rehearsal-v041-f1/ is in this tree and the gate passes on it; a tree copy
        without it (the record is this tree's, not the copy's) fails naming what is missing, as it did before the
        record existed."""
        _, g = self.gates(ROOT, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "PASS", g["post-f1-rehearsal"])
        self.assertIn("vault/results/fork-rehearsal-v041-f1 (a record check, not a rerun)", g["post-f1-rehearsal"][1])
        self.assertIn("the v0.4.1 bridge build paired with the v0.4.0 post-F-1 checkpoint programs",
                      g["post-f1-rehearsal"][1])
        t = self.tree()
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "FAIL")
        self.assertIn("no v0.4.1 fork rehearsal recorded", g["post-f1-rehearsal"][1])
        self.assertIn("the v0.4.1 bridge build paired with the v0.4.0 post-F-1 checkpoint programs",
                      g["post-f1-rehearsal"][1])

    def test_the_record_tampered(self):
        """The record as it stands passes on a tree copy; each tampered copy of it is refused: a transcript without
        its OK line, a params.json whose bridge build is v0.4.0's (its hash made consistent, so the bridge is what is
        refused), a deployment.json naming another vault."""
        t = self.tree()
        rec = t / "vault/results/fork-rehearsal-v041-f1"
        shutil.copytree(ROOT / "vault/results/fork-rehearsal-v041-f1", rec)
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "PASS", g["post-f1-rehearsal"])

        def restore():
            shutil.rmtree(rec)
            shutil.copytree(ROOT / "vault/results/fork-rehearsal-v041-f1", rec)

        tr = rec / "transcript.txt"
        text = tr.read_text()
        tr.write_text("\n".join(l for l in text.splitlines() if not l.endswith("FORK REHEARSAL 31 OK")) + "\n")
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "FAIL", g["post-f1-rehearsal"])
        self.assertIn("does not end with FORK REHEARSAL 31 OK", g["post-f1-rehearsal"][1])
        restore()
        params = json.loads((rec / "params.json").read_text())
        config = dict(params["lezConfig"], bridgeImageId=tsv("v0.4.0")["ferrata_bridge"][0])
        import runpy
        core = runpy.run_path(str(ROOT / "vault/script/deploy_core.py"))
        (rec / "params.json").write_text(
            json.dumps(dict(params, lezConfig=config, lezConfigId=core["config_id"](config))))
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "FAIL", g["post-f1-rehearsal"])
        self.assertIn("is not a recorded LEZ v0.4.1 bridge build", g["post-f1-rehearsal"][1])
        restore()
        dep = json.loads((rec / "deployment.json").read_text())
        (rec / "deployment.json").write_text(json.dumps(dict(dep, vault="0x" + "66" * 20)))
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"][0], "FAIL", g["post-f1-rehearsal"])
        self.assertIn("not a complete Sepolia deployment with its vault at lezConfig.vault",
                      g["post-f1-rehearsal"][1])

    def test_a_v040_id_where_a_v041_one_belongs(self):
        """deploy_core.py's LEZ041_BRIDGES holding v0.4.0's build, or the v0.4.1 record's bridge row replaced by
        v0.4.0's: each is refused, and so is a widened v0.4.0 pairing set (which would let the v0.4.0 gate take a
        v0.4.1 build for a v0.4.0 zone)."""
        b040, b041 = tsv("v0.4.0")["ferrata_bridge"][0], tsv("v0.4.1")["ferrata_bridge"][0]
        t = self.tree()
        core = t / "vault/script/deploy_core.py"
        text = core.read_text()
        core.write_text(text.replace('LEZ041_BRIDGES = {"' + b041 + '"}', 'LEZ041_BRIDGES = {"' + b040 + '"}'))
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertIn("LEZ041_BRIDGES", g["post-f1-rehearsal"][1])
        self.assertIn("is not v0.4.1's recorded bridge build", g["post-f1-rehearsal"][1])
        core.write_text(text.replace('LEZ040_BRIDGES = {"' + b040 + '"}',
                                     'LEZ040_BRIDGES = {"' + b040 + '", "' + b041 + '"}'))
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertIn("LEZ040_BRIDGES", g["post-f1-rehearsal"][1])
        self.assertIn("is not exactly v0.4.0's recorded bridge build", g["post-f1-rehearsal"][1])
        core.write_text(text)   # the record's row instead: a v0.4.0 id where a v0.4.1 one belongs
        ids = t / "lez/results/v0.4.1/ids-v0.4.1.tsv"
        rows = [r.split("\t") for r in ids.read_text().splitlines()]
        ids.write_text("\n".join("\t".join([r[0], b040, tsv("v0.4.0")["ferrata_bridge"][1]] if r[0] == "ferrata_bridge"
                                        else r) for r in rows) + "\n")
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertIn("is not v0.4.1's recorded bridge build", g["post-f1-rehearsal"][1])

    def test_the_record_itself(self):
        t = self.tree()
        rec, files, config, ck = self.good(t)
        _, g = self.gates(t, "--only", "post-f1-rehearsal")
        self.assertEqual(g["post-f1-rehearsal"], ("PASS", g["post-f1-rehearsal"][1]), g["post-f1-rehearsal"])
        self.assertIn("the v0.4.1 bridge build paired with the v0.4.0 post-F-1 checkpoint programs",
                      g["post-f1-rehearsal"][1])

        def write(**changes):
            merged = {**files, **changes}
            for name in files:
                (rec / name).unlink(missing_ok=True)
            for name, body in merged.items():
                if body is not None:
                    (rec / name).write_text(body if isinstance(body, str) else json.dumps(body))
            return self.gates(t, "--only", "post-f1-rehearsal")[1]["post-f1-rehearsal"]

        params = files["params.json"]
        cases = (
            ("v0.4.0's bridge in lezConfig",
             {"params.json": dict(params, lezConfig=dict(config, bridgeImageId=tsv("v0.4.0")["ferrata_bridge"][0]))},
             "is not a recorded LEZ v0.4.1 bridge build"),
            ("rc3's B1 bridge in lezConfig",
             {"params.json": dict(params, lezConfig=dict(config, bridgeImageId="0x847a4336c202269dbc1f46f67e469186e258a185839ed3ce61425ef99ca17515"))},
             "is not a recorded LEZ v0.4.1 bridge build"),
            ("a pre-F-1 checkpoint id",
             {"params.json": dict(params, checkpointImageIdB="0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f")},
             "refuses its programs"),
            ("rc3's rule (B) program: v0.4.1 keeps the v0.4.0 checkpoint guests",
             {"params.json": dict(params, checkpointImageIdB="0x8917f58e76aa805dedc04fc5e2b70404f5078b66b271ec44aaa0c78d9f5eaf04",
                                  checkpointImageIdA="0x9140ec7479debc9b40529b0805095d4cfdef93a1e0500c6687a1d7ec4d7c42de")},
             ("not the post-F-1", "would not deploy FerrataVaultV040")),
            ("no three-argument submission",
             {"transcript.txt": files["transcript.txt"].replace("submitCandidate(c, prover, seal)", "submitCandidate(c, seal)")},
             "submitCandidate(c, prover, seal) naming its prover"),
            ("a STOP line", {"transcript.txt": files["transcript.txt"] + "13:00:05 STOP: x\n"}, "has a STOP line"),
            ("the vault read back as the rc3 contract",
             {"deploy.txt": "  vault contract         FerrataVault\n"}, "contract FerrataVaultV040"),
            ("no transcript", {"transcript.txt": None}, "incomplete"),
        )
        for label, change, said in cases:
            with self.subTest(case=label):
                status, detail = write(**change)
                self.assertEqual(status, "FAIL", label)
                for s in (said,) if isinstance(said, str) else said:
                    self.assertIn(s, detail, label)


class RoundtripV041(Temporary):
    """roundtrip-v041: PASS only when e2e/runs/zone-bridge-v041/ exists and scripts/verify.py
    lez041-run-zone-bridge passes on it; today neither does."""

    def test_this_tree(self):
        _, g = self.gates(ROOT, "--only", "roundtrip-v041")
        self.assertEqual(g["roundtrip-v041"][0], "PASS", g["roundtrip-v041"])

    def test_missing(self):
        t = self.tree()
        (t / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "scripts/verify.py", t / "scripts/verify.py")
        shutil.copytree(ROOT / "scripts/verifylib", t / "scripts/verifylib")
        _, g = self.gates(t, "--only", "roundtrip-v041")
        self.assertEqual(g["roundtrip-v041"][0], "FAIL")
        self.assertIn("no e2e/runs/zone-bridge-v041/", g["roundtrip-v041"][1])
        self.assertIn("real proofs", g["roundtrip-v041"][1])

    def test_a_directory_alone_is_not_a_record(self):
        t = self.tree()
        (t / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "scripts/verify.py", t / "scripts/verify.py")
        shutil.copytree(ROOT / "scripts/verifylib", t / "scripts/verifylib")
        (t / "e2e/runs/zone-bridge-v041").mkdir(parents=True)
        _, g = self.gates(t, "--only", "roundtrip-v041")
        self.assertEqual(g["roundtrip-v041"][0], "FAIL")
        self.assertIn("scripts/verify.py lez041-run-zone-bridge refuses the record", g["roundtrip-v041"][1])


class GasDrop(Temporary):
    """gas-drop on v0.4.1: the setup refuses the tag today; taught it (v0.4.1 keeps v0.4.0's typed initial key), the
    gate passes."""

    def test_this_tree(self):
        # ferrata-gasdrop-setup takes v0.4.1 since the host scripts' port
        _, g = self.gates(ROOT, "--only", "gas-drop")
        self.assertEqual(g["gas-drop"][0], "PASS", g["gas-drop"])
        self.assertIn("records the relayer's typed initial key on v0.4.1 as on v0.4.0", g["gas-drop"][1])

    def test_taught_v041(self):
        t = self.tree()
        setup = t / "deploy/testnet/host/bin/ferrata-gasdrop-setup"
        text = setup.read_text()
        taught = text.replace("case \"$host\" in v0.4.0-rc3|v0.4.0)", "case \"$host\" in v0.4.0-rc3|v0.4.0|v0.4.1)") \
                     .replace("case \"$tag\" in v0.4.0-rc3|v0.4.0) echo \"$tag\"",
                                          "case \"$tag\" in v0.4.0-rc3|v0.4.0|v0.4.1) echo \"$tag\"") \
                     .replace('if [ "$LEZ_TAG" = v0.4.0 ]; then RLK="$(relayer_v040_key)" || exit 1; fi',
                              'if [ "$LEZ_TAG" = v0.4.0 ] || [ "$LEZ_TAG" = v0.4.1 ]; then RLK="$(relayer_v040_key)" || exit 1; fi')
        self.assertNotEqual(taught, text)
        setup.write_text(taught)
        _, g = self.gates(t, "--only", "gas-drop")
        self.assertEqual(g["gas-drop"][0], "PASS", g["gas-drop"])
        self.assertIn("records the relayer's typed initial key on v0.4.1 as on v0.4.0", g["gas-drop"][1])


class ZonePins(Temporary):
    """zone-pins: the site's zone pin in two halves, each failed alone — web-config.py writing the wallet config's
    zoneId from §3.5's host record /var/lib/ferrata/status/zone/zone-id.txt (refusing to write a config without it,
    and the zone id, not the genesis salt beside it), and the wallet's bundled client reading and pinning that key
    (app.js passes it to net.js's connect, which refuses a network answering another zone). Today only the writer's
    half is missing (web-config.py has no v0.4.1 entry); the halves are taken apart with stand-ins and tampered
    copies, no network contacted (the reader runs against a stub sequencer)."""

    # A stand-in web-config.py ported to v0.4.1 as the gate holds the port: the zone id from the host record, refused
    # (nothing written) without a record or with one that holds no zone id. The host's roots in it are moved under the
    # gate's throwaway root before it runs, as they are in the real script.
    WRITER = ('#!/usr/bin/env python3\n'
              'import json, os, re, sys\n'
              'www = sys.argv[1]\n'
              'tag = os.environ.get("FERRATA_LEZ_TAG", "")\n'
              'if tag != "v0.4.1":\n'
              '    sys.exit(f"FERRATA_LEZ_TAG must be v0.4.1 (got {tag!r}); nothing written")\n'
              'record = "/var/lib/ferrata/status/zone/zone-id.txt"\n'
              'if not os.path.exists(record):\n'
              '    sys.exit(f"no {record}: the zone pin cannot be written; nothing written")\n'
              'zone = open(record).read().strip()\n'
              'if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", zone):\n'
              '    sys.exit(f"{record} holds no zone id; nothing written")\n'
              'w = os.path.join(www, "wallet", "config.json")\n'
              'c = json.load(open(w))\n'
              'c["zoneId"] = zone\n'
              'tmp = w + ".tmp"\n'
              'json.dump(c, open(tmp, "w"), indent=2)\n'
              'os.replace(tmp, w)\n')

    def wallet_tree(self):
        """A tree with the files both halves read: web-config.py and the records (self.tree), and the wallet's
        bundled client (app.js and net.js with the modules it imports)."""
        t = self.tree()
        w = t / "deploy/testnet/web/wallet"
        (w / "vendor").mkdir(parents=True)
        for rel in ("app.js", "net.js", "lez.js", "lez040.js", "lez041.js"):
            shutil.copy(ROOT / "deploy/testnet/web/wallet" / rel, w / rel)
        shutil.copy(ROOT / "deploy/testnet/web/wallet/vendor/noble.js", w / "vendor/noble.js")
        return t

    def test_this_tree_fails_on_the_writer_s_half_only(self):
        _, g = self.gates(ROOT, "--only", "zone-pins")
        if ZONE_WRITER:   # web-config.py writes the pin now: both halves are in, the gate passes
            self.assertEqual(g["zone-pins"][0], "PASS", g["zone-pins"])
            return
        self.assertEqual(g["zone-pins"][0], "FAIL")
        self.assertIn("web-config.py on LEZ v0.4.1 does not write the wallet config's zoneId from the host record",
                      g["zone-pins"][1])
        self.assertIn("/var/lib/ferrata/status/zone/zone-id.txt", g["zone-pins"][1])
        self.assertNotIn("net.js does not pin", g["zone-pins"][1])   # the reader's half is not the gap
        self.assertNotIn("app.js does not pass", g["zone-pins"][1])

    def test_a_writer_and_a_reader_pass(self):
        t = self.wallet_tree()
        (t / "deploy/testnet/web-config.py").write_text(self.WRITER)
        _, g = self.gates(t, "--only", "zone-pins")
        self.assertEqual(g["zone-pins"], ("PASS", g["zone-pins"][1]), g["zone-pins"])
        self.assertIn("writes the wallet config's zoneId from the host record", g["zone-pins"][1])
        self.assertIn("net.js/app.js read that key and pin it", g["zone-pins"][1])

    def test_a_writer_that_takes_the_key_from_somewhere_else(self):
        """A writer that writes the key but not from the host record: the genesis salt recorded beside the zone id
        (or in the sequencer's home, which §3.5's salt command reads), or a constant — each is refused, the salt by
        name."""
        t = self.wallet_tree()
        cfg = t / "deploy/testnet/web-config.py"
        for change, said in ((self.WRITER.replace('zone-id.txt"', 'genesis-salt.txt"'), "it wrote the genesis salt"),
                             (self.WRITER.replace('record = "/var/lib/ferrata/status/zone/zone-id.txt"',
                                                  'record = "/var/lib/ferrata/sequencer/sequencer_config.json"\n'
                                                  'zone = json.load(open(record))["genesis"]["salt"]').replace(
                                  'zone = open(record).read().strip()\n', ''),
                              "it wrote the genesis salt"),
                             (self.WRITER.replace('zone = open(record).read().strip()', 'zone = "30" * 32'),
                              "does not write the wallet config's zoneId from the host record")):
            with self.subTest(change=said):
                cfg.write_text(change)
                _, g = self.gates(t, "--only", "zone-pins")
                self.assertEqual(g["zone-pins"][0], "FAIL", g["zone-pins"])
                self.assertIn(said, g["zone-pins"][1])
                self.assertNotIn("net.js does not pin", g["zone-pins"][1])   # the writer's half alone is named

    def test_a_writer_that_serves_a_config_without_the_pin(self):
        """Without the host record (or with one that holds no zone id), a writer must refuse before any file is
        written; one that writes the config anyway — with no zoneId, or copying a malformed record through — is
        refused."""
        t = self.wallet_tree()
        cfg = t / "deploy/testnet/web-config.py"
        no_refusal = self.WRITER.replace(
            'if not os.path.exists(record):\n'
            '    sys.exit(f"no {record}: the zone pin cannot be written; nothing written")\n'
            'zone = open(record).read().strip()\n'
            'if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", zone):\n'
            '    sys.exit(f"{record} holds no zone id; nothing written")\n',
            'zone = open(record).read().strip() if os.path.exists(record) else None\n')
        for change in (no_refusal, self.WRITER.replace(
                'if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", zone):\n'
                '    sys.exit(f"{record} holds no zone id; nothing written")\n', '')):
            with self.subTest(change=change[:40]):
                cfg.write_text(change)
                _, g = self.gates(t, "--only", "zone-pins")
                self.assertEqual(g["zone-pins"][0], "FAIL", g["zone-pins"])
                self.assertIn("writes the wallet's config anyway", g["zone-pins"][1])
                self.assertIn("must refuse before any file is written", g["zone-pins"][1])

    def test_a_reader_that_reads_the_key_but_never_compares_it(self):
        t = self.wallet_tree()
        (t / "deploy/testnet/web-config.py").write_text(self.WRITER)
        net = t / "deploy/testnet/web/wallet/net.js"
        text = net.read_text()
        never = text.replace("&& !rc3.equalBytes(answeredZone(answered), pin);", "&& false;")
        self.assertNotEqual(never, text)
        net.write_text(never)
        _, g = self.gates(t, "--only", "zone-pins")
        self.assertEqual(g["zone-pins"][0], "FAIL")
        self.assertIn("the wallet's net.js does not pin the configured zone", g["zone-pins"][1])
        self.assertIn("another zone than the pinned one", g["zone-pins"][1])
        self.assertNotIn("web-config.py on LEZ v0.4.1 does not write", g["zone-pins"][1])   # the writer's half passed

    def test_a_page_that_never_passes_the_key_to_connect(self):
        t = self.wallet_tree()
        (t / "deploy/testnet/web-config.py").write_text(self.WRITER)
        app = t / "deploy/testnet/web/wallet/app.js"
        text = app.read_text()
        no_pass = text.replace(", zoneId: cfg.zoneId", "")
        self.assertNotEqual(no_pass, text)
        app.write_text(no_pass)
        _, g = self.gates(t, "--only", "zone-pins")
        self.assertEqual(g["zone-pins"][0], "FAIL")
        self.assertIn("wallet/app.js does not pass config.json's zoneId to net.js's connect", g["zone-pins"][1])
        self.assertNotIn("web-config.py on LEZ v0.4.1 does not write", g["zone-pins"][1])


class PrivateAttest(Temporary):
    """private-attest on v0.4.1: CI's check stage passes the v0.4.1 attest record (e2e/runs/ci-sequencer-attest-v041/,
    the job's commands run on the build machine); without the record, or with a copy CI's check refuses (no channel id,
    AttestPrivately refused), the gate fails."""

    RECORD = "e2e/runs/ci-sequencer-attest-v041"

    def attest_tree(self, change=None):
        """A tree with CI's check stage and, if CHANGE is given, a copy of the record CHANGE then alters (a fresh tree
        on each call)."""
        shutil.rmtree(self.d / "tree", ignore_errors=True)
        t = self.tree()
        for rel in ("scripts/ci/sequencer-attest.sh", "scripts/ci/sequencer-records.sh"):
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, t / rel)
        if change is not None:
            shutil.copytree(ROOT / self.RECORD, t / self.RECORD)
            change(t / self.RECORD)
        return t

    def test_this_tree(self):
        _, g = self.gates(ROOT, "--only", "private-attest")
        self.assertEqual(g["private-attest"][0], "PASS", g["private-attest"])

    def test_the_record_unchanged_in_a_copy(self):   # the copy's tree is enough for the check (no hidden input)
        _, g = self.gates(self.attest_tree(lambda rec: None), "--only", "private-attest")
        self.assertEqual(g["private-attest"][0], "PASS", g["private-attest"])

    def test_missing(self):
        _, g = self.gates(self.attest_tree(), "--only", "private-attest")
        self.assertEqual(g["private-attest"][0], "FAIL")
        self.assertIn("no e2e/runs/ci-sequencer-attest-v041/", g["private-attest"][1])

    def test_refused_copies(self):
        def no_channel_id(rec):
            (rec / "records/channel-id.txt").unlink()

        def attest_privately_refused(rec):
            run = rec / "records/run.tsv"
            rows = run.read_text().splitlines()
            name = "fresh private attestation (consumer AttestPrivately), real proof"
            hit = [i for i, row in enumerate(rows) if row.split("\t")[1:2] == [name]]
            self.assertEqual(len(hit), 1)
            cells = rows[hit[0]].split("\t")
            cells[5], cells[6] = "refused", "1"
            rows[hit[0]] = "\t".join(cells)
            run.write_text("\n".join(rows) + "\n")

        for change in (no_channel_id, attest_privately_refused):
            with self.subTest(change=change.__name__):
                _, g = self.gates(self.attest_tree(change), "--only", "private-attest")
                self.assertEqual(g["private-attest"][0], "FAIL", g["private-attest"])
                self.assertIn("CI's check stage refuses the v0.4.1 attest record", g["private-attest"][1])


class Programs(Temporary):
    """programs on v0.4.1: --programs DIR is held to v0.4.1's records (a stand-in, or v0.4.0's build, is refused)."""

    def stand_ins(self):
        import hashlib
        d = self.d / "programs"
        d.mkdir()
        for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer", "ferrata_names",
                  "ferrata_msg", "ferrata_msg_v2"):
            (d / f"{n}.bin").write_bytes(b"\x7fELF stand-in " + n.encode())
        sums = {f"{n}.bin": hashlib.sha256((d / f"{n}.bin").read_bytes()).hexdigest()
                for n in ("ferrata_lez", "ferrata_bridge", "ferrata_holdings", "ferrata_consumer", "ferrata_names",
                          "ferrata_msg", "ferrata_msg_v2")}
        (d / "SHA256SUMS").write_text("".join(f"{s}  {n}\n" for n, s in sorted(sums.items())))
        return d, sums

    def test_stand_ins_refused_against_the_v041_records(self):
        d, _ = self.stand_ins()
        _, g = self.gates(ROOT, "--only", "programs", "--programs", str(d))
        self.assertEqual(g["programs"][0], "FAIL")
        self.assertIn("ferrata_bridge.bin: sha256 is not the v0.4.1 record's", g["programs"][1])
        # v0.4.0's build staged where v0.4.1's belongs: refused with v0.4.1's record named
        (d / "ferrata_bridge.bin").write_bytes(b"\x7fELF v0.4.0's bridge build")
        (d / "SHA256SUMS").write_text("")
        _, g = self.gates(ROOT, "--only", "programs", "--programs", str(d))
        self.assertIn("ferrata_bridge.bin: sha256 is not the v0.4.1 record's", g["programs"][1])
        self.assertIn("image 0xb6cafbf7", g["programs"][1])





if __name__ == "__main__":
    unittest.main(verbosity=1)
