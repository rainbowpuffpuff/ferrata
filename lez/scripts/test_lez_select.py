#!/usr/bin/env python3
"""Offline tests of lez/scripts/lez-select.sh: run it on a copy of lez/'s manifests and lockfiles, beside stand-in LEZ
trees, through every tag and back.

    python3 -I lez/scripts/test_lez_select.py

Checks, for v0.4.0-rc1, rc2, rc3, v0.4.0 and v0.4.1: the LEZ paths of every listed manifest (the messages guests on rc3
but under v0.4.0 and v0.4.1), the path of `program_loader_core` (moved in v0.4.0, LEZ #946), the RISC Zero pins (3.1.0
on v0.4.0 and v0.4.1, LEZ #1124), the `# lez-select` default features and that `lez-041` implies `lez-040`, which
implies `lez-rc3`, the lockfile patches (applied
and reverted without leftovers, the committed lockfiles back byte for byte), the refusals (an unknown tag, a LEZ
checkout at another commit), that every lez/ manifest with a LEZ path is listed (a crate left on another tree breaks
the graph: cargo's "package collision"), and that the tags' commits agree with scripts/fetch-upstream.sh and
lez/live/env.sh. Nothing is built or fetched; scratch goes under the repository's .scratch/.
"""
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

LEZ = Path(__file__).resolve().parents[1]
REPO = LEZ.parent
SCRIPT = LEZ / "scripts" / "lez-select.sh"
TAGS = ["v0.4.0-rc1", "v0.4.0-rc2", "v0.4.0-rc3", "v0.4.0", "v0.4.1"]
# The tags with v0.4.0's RISC Zero, loader path, guest twins and moved messages guests.
V040 = ("v0.4.0", "v0.4.1")
# lez/ manifests with a LEZ path that the selector leaves alone, each on purpose: the lab driver and the first names
# wire (kept as the record of v0.4.0-rc1; neither is in a graph the selector moves).
UNLISTED = {"lab/driver", "names-wire-v1"}


def bash_array(name: str) -> list[str]:
    text = SCRIPT.read_text()
    m = re.search(rf"^{name}=\((.*?)\)", text, re.S | re.M)
    assert m, f"no array {name} in lez-select.sh"
    return m.group(1).split()


def commits_in_script() -> dict[str, str]:
    return dict(re.findall(r"^\s+(v0\.4\.[01](?:-rc\d)?)\) echo ([0-9a-f]{40}) ;;$", SCRIPT.read_text(), re.M))


class LezSelect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifests = bash_array("manifests")
        cls.pinned = bash_array("rc3_pinned")
        cls.methods = bash_array("methods")
        cls.featured = bash_array("featured")
        cls.sourced_040 = bash_array("sourced_040")
        scratch = REPO / ".scratch"
        scratch.mkdir(exist_ok=True)
        cls.tmp = Path(tempfile.mkdtemp(prefix="test-lez-select-", dir=scratch))
        cls.work = cls.tmp / "work"
        cls.lez = cls.work / "ferrata" / "lez"
        (cls.lez / "scripts").mkdir(parents=True)
        shutil.copy2(SCRIPT, cls.lez / "scripts" / "lez-select.sh")
        shutil.copytree(LEZ / "lockfiles", cls.lez / "lockfiles")
        cls.files = ["Cargo.lock"]
        for d in sorted(set(cls.manifests + cls.pinned + cls.methods + cls.featured + cls.sourced_040)):
            for f in ("Cargo.toml", "Cargo.lock"):
                if (LEZ / d / f).exists():
                    cls.files.append(f"{d}/{f}")
        for f in cls.files:
            (cls.lez / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(LEZ / f, cls.lez / f)
        for tag in TAGS:  # stand-in LEZ trees: no .git, so the commit check is skipped
            (cls.work / "upstream" / f"lez-{tag}").mkdir(parents=True)
            (cls.work / "upstream" / f"lez-{tag}" / "Cargo.toml").write_text("[workspace]\n")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_select(self, *args, ok=True, path=None):
        # TMPDIR comes with the environment: patch(1) writes its temporary files there, and a machine whose /tmp is
        # not writable (or whose TMPDIR points elsewhere) would fail the suite for no reason of the selector's.
        env = {"PATH": path or os.environ["PATH"]}
        if "TMPDIR" in os.environ:
            env["TMPDIR"] = os.environ["TMPDIR"]
        p = subprocess.run(["bash", str(self.lez / "scripts" / "lez-select.sh"), *args], capture_output=True,
                           text=True, env=env)
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def snapshot(self) -> dict[str, bytes]:
        return {f: (self.lez / f).read_bytes() for f in self.files}

    def leftovers(self) -> list[str]:
        return [str(p) for p in self.lez.rglob("*") if p.suffix in (".orig", ".rej")]

    def check_tag(self, tag: str):
        self.assertEqual(self.run_select("--show").stdout.strip(), tag)
        zkvm, build, v1compat = ("3.1.0", "3.0.7", "2.2.3") if tag in V040 else ("3.0.5", "3.0.5", "2.2.2")
        for d, want in [(d, tag) for d in self.manifests] + [(d, tag if tag in V040 else "v0.4.0-rc3")
                                                              for d in self.pinned]:
            text = (self.lez / d / "Cargo.toml").read_text()
            trees = set(re.findall(r"upstream/lez-([A-Za-z0-9.+-]+)/", text))
            self.assertEqual(trees, {want}, f"{d} on {tag}")
            for line in re.findall(r'^risc0-zkvm = \{ version = "=([0-9.]+)"', text, re.M):
                self.assertEqual(line, zkvm, f"{d} risc0-zkvm on {tag}")
            for line in re.findall(r'^risc0-zkos-v1compat = "=([0-9.]+)"', text, re.M):
                self.assertEqual(line, v1compat, f"{d} risc0-zkos-v1compat on {tag}")
            loaders = re.findall(r'upstream/lez-[^/]+/([a-z_/]+program_loader[a-z_/]*)"', text)
            for path in loaders:
                self.assertEqual(path, "lee/program_loader" if tag in V040 else "lez/programs/program_loader/core",
                                 f"{d} program_loader_core on {tag}")
        for d in self.methods:
            pins = re.findall(r'^risc0-build = \{ version = "=([0-9.]+)"', (self.lez / d / "Cargo.toml").read_text(),
                              re.M)
            self.assertEqual(pins, [build], f"{d} risc0-build on {tag}")
        feature = {"v0.4.0-rc1": "", "v0.4.0-rc2": '"lez-rc2"', "v0.4.0-rc3": '"lez-rc3"', "v0.4.0": '"lez-040"',
                   "v0.4.1": '"lez-041"'}[tag]
        for d in self.featured:
            text = (self.lez / d / "Cargo.toml").read_text()
            self.assertIn(f"default = [{feature}] # lez-select\n", text, d)
            self.assertIn('lez-041 = ["lez-040"]\n', text, d)
            self.assertIn('lez-040 = ["lez-rc3"]\n', text, d)
            self.assertIn('lez-rc3 = ["lez-rc2"]\n', text, d)
        for d in self.sourced_040:  # the guests: their v0.4.0 twins on v0.4.0 and v0.4.1 only, the originals otherwise
            text = (self.lez / d / "Cargo.toml").read_text()
            paths = re.findall(r'^path = "([^"]+)" # lez-select$', text, re.M)
            self.assertEqual(len(paths), 1, d)
            twin = re.search(r"_lez040\.rs$", paths[0]) is not None
            self.assertEqual(twin, tag in V040, f"{d} builds {paths[0]} on {tag}")
            self.assertNotIn("lez-040", text, f"{d}: a guest's feature would change its release-candidate build")
        self.assertEqual(self.leftovers(), [])

    def test_every_tag_and_back(self):
        start = self.run_select("--show").stdout.strip()
        if start != "v0.4.0-rc1":
            self.run_select("v0.4.0-rc1")
        self.check_tag("v0.4.0-rc1")
        rc1 = self.snapshot()
        seen = {}
        for tag in ["v0.4.0", "v0.4.0-rc3", "v0.4.0-rc2", "v0.4.0-rc1", "v0.4.0-rc3", "v0.4.0", "v0.4.0-rc2",
                    "v0.4.0", "v0.4.1", "v0.4.0", "v0.4.1", "v0.4.0-rc3", "v0.4.1", "v0.4.0-rc1"]:
            out = self.run_select(tag).stdout
            self.assertIn(f"-> {tag} (", out)
            self.check_tag(tag)
            snap = self.snapshot()
            if tag in seen:  # the same tag from another tag gives the same files
                self.assertEqual(snap, seen[tag], f"{tag} differs when selected again")
            seen[tag] = snap
            self.assertIn("already", self.run_select(tag).stdout)
            self.assertEqual(self.snapshot(), snap)
        self.assertEqual(self.snapshot(), rc1)
        changed = [f for f in self.files if f.endswith(".lock") and seen["v0.4.0"][f] != rc1[f]]
        self.assertIn("Cargo.lock", changed)
        self.assertIn("guests/program/Cargo.lock", changed)  # risc0-zkvm 3.1.0 in the guests' own lockfiles
        # v0.4.1's drivers' lockfiles are their own (Logos Blockchain 0.4.0, zone-sdk v0.2.1, LEZ #1160, #1174), not
        # v0.4.0's; the workspace's (harness, updater, wire) is v0.4.0's, as nothing it locks changed.
        for f in ("live/driver/Cargo.lock", "crown/driver/Cargo.lock", "updater/sequencer/Cargo.lock"):
            self.assertNotEqual(seen["v0.4.1"][f], seen["v0.4.0"][f], f)
            self.assertIn(b'tag=0.4.0#445493b010c45601f4f38fb99e4b124f0668aa1c', seen["v0.4.1"][f], f)
        self.assertEqual(seen["v0.4.1"]["Cargo.lock"], seen["v0.4.0"]["Cargo.lock"])
        if start != "v0.4.0-rc1":
            self.run_select(start)

    def test_bsd_wc_padding_preserves_single_tree_rule(self):
        # macOS's BSD wc prints leading spaces. Its one-tag result must not look like several trees,
        # while a real mixture must still be refused.
        real_wc = shlex.quote(shutil.which("wc"))
        bindir = self.tmp / "bsd-wc" / "bin"
        bindir.mkdir(parents=True)
        wc = bindir / "wc"
        wc.write_text(f"""#!/bin/sh
if [ "${{1:-}}" = -l ]; then
  n=$({real_wc} -l)
  printf '       %s\\n' "$n"
else
  exec {real_wc} "$@"
fi
""")
        wc.chmod(0o755)
        path = f"{bindir}{os.pathsep}{os.environ['PATH']}"
        self.assertEqual(self.run_select("--show", path=path).stdout.strip(), "v0.4.0-rc1")

        manifest = self.lez / "updater" / "Cargo.toml"
        before = manifest.read_text()
        try:
            manifest.write_text(before.replace("upstream/lez-v0.4.0-rc1/", "upstream/lez-v0.4.0-rc2/", 1))
            p = self.run_select("--show", ok=False, path=path)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("the manifests point at several LEZ trees", p.stderr)
            self.assertIn("v0.4.0-rc1", p.stderr)
            self.assertIn("v0.4.0-rc2", p.stderr)
        finally:
            manifest.write_text(before)

    def test_refusals(self):
        p = self.run_select("v0.3.9", ok=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("unknown LEZ tag v0.3.9", p.stderr)
        before = self.snapshot()
        tree = self.work / "upstream" / "lez-v0.4.0"
        try:
            subprocess.run(["git", "init", "-q", str(tree)], check=True)
            subprocess.run(["git", "-C", str(tree), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                            "--allow-empty", "-m", "x"], check=True)
            p = self.run_select("v0.4.0", ok=False)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("expected a255b42c0fc80d1cb219454a3a1f5ec3b5d92115 (v0.4.0)", p.stderr)
        finally:
            shutil.rmtree(tree / ".git")
        self.assertEqual(self.snapshot(), before, "a refused selection wrote files")

    def test_every_lez_manifest_listed(self):
        listed = set(self.manifests + self.pinned)
        tracked = subprocess.run(["git", "-C", str(LEZ), "ls-files", "--", "*Cargo.toml"], capture_output=True,
                                 text=True, check=True).stdout.split()
        for f in tracked:
            d = str(Path(f).parent)
            if re.search(r"upstream/lez-v0\.4\.0", (LEZ / f).read_text()) and d not in UNLISTED:
                self.assertIn(d, listed, f"lez/{f} has a LEZ path but lez-select.sh does not list it")

    def test_shared_sources_switch_alike(self):
        # A guest that builds another guest's source (`[[bin]] path = "../X/src/main.rs"`) must switch to that
        # source's v0.4.0 twin too, or its v0.4.0 build takes the release candidates' code.
        for d in self.manifests + self.pinned:
            m = re.search(r'^path = "\.\./([a-z0-9-]+)/src/main\.rs"', (LEZ / d / "Cargo.toml").read_text(), re.M)
            if m and f"guests/{m.group(1)}" in self.sourced_040:
                self.assertIn(d, self.sourced_040, f"lez/{d} builds guests/{m.group(1)}'s source")

    def test_every_twin_exists_and_is_current(self):
        for d in self.sourced_040:
            path = re.search(r'^path = "([^"]+)" # lez-select$', (LEZ / d / "Cargo.toml").read_text(), re.M).group(1)
            original = (LEZ / d / path).resolve()
            self.assertTrue(original.exists(), f"lez/{d}: {path}")
            self.assertTrue(original.with_name(f"{original.stem}_lez040.rs").exists(), f"lez/{d}: no v0.4.0 twin")
        p = subprocess.run(["python3", "-I", str(LEZ / "scripts" / "lez040-sources.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_selector_sees_the_environments_tmpdir(self):
        # patch(1) writes its temporary files where TMPDIR points. A child environment that drops TMPDIR silently
        # needs a writable /tmp; this shim refuses to run without one, the way a machine with a read-only /tmp does.
        real_patch = shutil.which("patch")
        bindir = self.tmp / "need-tmpdir" / "bin"
        bindir.mkdir(parents=True)
        shim = bindir / "patch"
        shim.write_text(f"""#!/bin/sh
if [ -z "${{TMPDIR:-}}" ]; then
  echo "patch: no TMPDIR in the environment" >&2
  exit 1
fi
exec {shlex.quote(real_patch)} "$@"
""")
        shim.chmod(0o755)
        before = self.snapshot()
        old = os.environ.get("TMPDIR")
        os.environ["TMPDIR"] = str(self.tmp)
        try:
            out = self.run_select("v0.4.0", path=f"{bindir}{os.pathsep}{os.environ['PATH']}")
            self.assertIn("-> v0.4.0 (", out.stdout)
        finally:
            if old is None:
                del os.environ["TMPDIR"]
            else:
                os.environ["TMPDIR"] = old
        self.run_select("v0.4.0-rc1")  # back to what the repository commits
        self.assertEqual(self.snapshot(), before)

    def test_a_patch_that_no_longer_fits_is_refused_whole(self):
        # the committed lockfiles can change without lockfiles/<tag>.patch following: a selection from another tag
        # (whose revert is checked up front) must refuse the stale patch before applying any of it, not apply it in
        # part and leave .rej files beside the lockfiles
        self.run_select("v0.4.0")
        patch = self.lez / "lockfiles" / "v0.4.1.patch"
        text = patch.read_text()
        stale = text.replace(' "borsh",\n', ' "borsh-stale",\n', 1)  # a context line no lockfile carries
        self.assertNotEqual(stale, text)
        try:
            patch.write_text(stale)
            p = self.run_select("v0.4.1", ok=False)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("does not apply", p.stderr)
            self.assertEqual(self.leftovers(), [], "the stale patch was applied in part")
        finally:
            patch.write_text(text)
        for f in self.files:  # the refused selection left the manifests moved: back to what the repository commits
            shutil.copy2(LEZ / f, self.lez / f)
        self.assertEqual(self.run_select("--show").stdout.strip(), "v0.4.0-rc1")
        self.assertEqual(self.snapshot(), {f: (LEZ / f).read_bytes() for f in self.files})

    def test_commits_agree(self):
        commits = commits_in_script()
        self.assertEqual(sorted(commits), sorted(TAGS))
        fetch = (REPO / "scripts" / "fetch-upstream.sh").read_text()
        env = (LEZ / "live" / "env.sh").read_text()
        for tag, commit in commits.items():
            self.assertIn(f"{tag}:{commit}", fetch, f"scripts/fetch-upstream.sh: {tag}")
            self.assertIn(f'{tag}) LEZ_COMMIT="${{LEZ_COMMIT:-{commit}}}" ;;', env, f"lez/live/env.sh: {tag}")


if __name__ == "__main__":
    unittest.main()
