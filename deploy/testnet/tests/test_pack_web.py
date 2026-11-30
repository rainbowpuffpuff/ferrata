#!/usr/bin/env python3
"""deploy/testnet/pack-web.py, the site archive (WEB_TGZ) packed from a tree: the `web` gate of v040-gates.py passes it
against that tree, the same tree gives the same bytes and each file's mode from its own bits, a changed site file is
caught by the gate, a part with no served file stops it, and in a git work tree only the commit's files go in: an
uncommitted change, an untracked file, a served file git ignores, an assume-unchanged file and a submodule stop it.

    python3 -I deploy/testnet/tests/test_pack_web.py        (git and tar on PATH; a scratch directory, no network)
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
PACK = ROOT / "deploy/testnet/pack-web.py"
GATES = ROOT / "deploy/testnet/v040-gates.py"
SITE = ("deploy/testnet/web/build", "deploy/testnet/web/explorer", "deploy/testnet/web/wallet", "deploy/testnet/web/msg",
        "names/js")


def run(*a, cwd=None):
    return subprocess.run([str(x) for x in a], capture_output=True, text=True, cwd=cwd)


class PackWeb(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp(prefix="pack-web-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        # the tree's committed site, plus the two files the gate runs from, in a tree of its own (not a git tree)
        self.tree = self.d / "tree"
        self.tree.mkdir()
        arch = subprocess.run(["git", "-C", str(ROOT), "archive", "HEAD", *SITE], capture_output=True, check=True).stdout
        subprocess.run(["tar", "-C", str(self.tree), "-xf", "-"], input=arch, check=True)

    def pack(self, tree, out):
        return run(sys.executable, "-I", "-B", PACK, tree, out)

    def gate(self, root, tgz):
        r = run(sys.executable, "-I", "-B", GATES, "--root", root, "--only", "web", "--web", tgz)
        return r.returncode, r.stdout

    def test_the_gate_passes_it_and_the_same_tree_gives_the_same_bytes(self):
        a, b = self.d / "a.tar.gz", self.d / "b.tar.gz"
        self.assertEqual(self.pack(self.tree, a).returncode, 0)
        self.assertEqual(self.pack(self.tree, b).returncode, 0)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        rc, out = self.gate(self.tree, a)
        self.assertEqual(rc, 0, out)
        self.assertIn("PASS", out)
        with tarfile.open(a) as t:
            members = t.getmembers()
        self.assertTrue(members)
        self.assertTrue(all(m.uid == 0 and m.gid == 0 and m.mtime == 0 and not m.mode & 0o7022 for m in members))
        self.assertTrue(all(m.name.split("/")[0] in ("build", "explorer", "wallet", "msg", "names") for m in members))

    def test_an_archive_of_another_tree_fails_the_gate(self):
        other = self.d / "other"
        shutil.copytree(self.tree, other)
        page = other / "deploy/testnet/web/build/index.html"
        page.write_text(page.read_text() + "<!-- another tree -->\n")
        tgz = self.d / "other.tar.gz"
        self.assertEqual(self.pack(other, tgz).returncode, 0)
        rc, out = self.gate(self.tree, tgz)
        self.assertEqual(rc, 1, out)
        self.assertIn("build/index.html", out)

    def test_in_a_git_tree_only_committed_files_go_in(self):
        g = self.d / "git"
        shutil.copytree(self.tree, g)
        (g / "deploy/testnet/web/build/.gitignore").write_text("ignored.html\n")
        git = ("git", "-C", g, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
               "-c", "core.hooksPath=/dev/null")
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "site"]):
            self.assertEqual(run(*git, *args).returncode, 0)
        tgz = self.d / "git.tar.gz"
        self.assertEqual(self.pack(g, tgz).returncode, 0)
        with tarfile.open(tgz) as t:
            self.assertIn("build/.gitignore", t.getnames())   # committed, so packed
        rc, out = self.gate(g, tgz)
        self.assertEqual(rc, 0, out)
        page = g / "deploy/testnet/web/build/index.html"
        before = page.read_text()
        for case, said in (("untracked", "uncommitted changes or untracked files"),
                           ("modified", "uncommitted changes or untracked files"),
                           ("ignored", "is served but not tracked"),
                           ("assume-unchanged", "assume-unchanged or skip-worktree"),
                           ("submodule", "submodules in the site's parts")):
            with self.subTest(case=case):
                if case == "untracked":
                    (g / "deploy/testnet/web/build/stray.html").write_text("<p>not committed</p>\n")
                elif case == "modified":
                    page.write_text(before + "<!-- uncommitted -->\n")
                elif case == "ignored":   # served by the build part, but git ignores it: the gate would want it
                    (g / "deploy/testnet/web/build/ignored.html").write_text("<p>ignored</p>\n")
                elif case == "assume-unchanged":   # git status no longer sees the change
                    self.assertEqual(run(*git, "update-index", "--assume-unchanged",
                                         "deploy/testnet/web/build/index.html").returncode, 0)
                    page.write_text(before + "<!-- hidden from git status -->\n")
                    self.assertEqual(run(*git, "status", "--porcelain").stdout, "")
                else:
                    head = run(*git, "rev-parse", "HEAD").stdout.strip()
                    self.assertEqual(run(*git, "update-index", "--add", "--cacheinfo",
                                         f"160000,{head},deploy/testnet/web/msg/vendored").returncode, 0)
                    self.assertEqual(run(*git, "commit", "-q", "-m", "a submodule").returncode, 0)
                    (g / "deploy/testnet/web/msg/vendored").mkdir()   # as an uninitialised submodule leaves it
                    self.assertEqual(run(*git, "status", "--porcelain").stdout, "")
                out = self.d / f"{case}.tar.gz"
                r = self.pack(g, out)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(said, r.stderr)
                self.assertFalse(out.exists())
                if case == "untracked":
                    (g / "deploy/testnet/web/build/stray.html").unlink()
                elif case == "modified":
                    page.write_text(before)
                elif case == "ignored":
                    (g / "deploy/testnet/web/build/ignored.html").unlink()
                elif case == "assume-unchanged":
                    page.write_text(before)
                    self.assertEqual(run(*git, "update-index", "--no-assume-unchanged",
                                         "deploy/testnet/web/build/index.html").returncode, 0)

    def test_a_part_with_no_served_file_stops_it(self):
        empty = self.d / "empty-part"
        shutil.copytree(self.tree, empty)
        msg = empty / "deploy/testnet/web/msg"
        shutil.rmtree(msg)
        (msg / "empty").mkdir(parents=True)
        r = self.pack(empty, self.d / "empty.tar.gz")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no served file in deploy/testnet/web/msg/", r.stderr)

    def test_a_files_mode_is_its_own_bits(self):
        t = self.d / "modes"
        shutil.copytree(self.tree, t)
        page = t / "deploy/testnet/web/build/index.html"
        for bits, want in ((0o744, 0o755), (0o644, 0o644), (0o600, 0o644)):
            with self.subTest(bits=oct(bits)):
                page.chmod(bits)
                tgz = self.d / f"mode-{bits:o}.tar.gz"
                self.assertEqual(self.pack(t, tgz).returncode, 0)
                with tarfile.open(tgz) as a:
                    self.assertEqual(a.getmember("build/index.html").mode, want)

if __name__ == "__main__":
    unittest.main(verbosity=2)
