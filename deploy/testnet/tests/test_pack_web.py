#!/usr/bin/env python3
"""deploy/testnet/pack-web.py, the site archive (WEB_TGZ) packed from a tree: the `web` gate of v040-gates.py passes it
against that tree, the same tree gives the same bytes, a changed site file is caught by the gate, and in a git work tree
only committed files go in (an uncommitted change or an untracked file stops it; an ignored file is left out).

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
        ignored = g / "deploy/testnet/web/build/ignored.html"   # ignored: of a kind the build part serves, left out
        ignored.write_text("<p>ignored</p>\n")
        tgz = self.d / "git.tar.gz"
        self.assertEqual(self.pack(g, tgz).returncode, 0)
        with tarfile.open(tgz) as t:
            names = t.getnames()
        self.assertNotIn("build/ignored.html", names)
        self.assertIn("build/.gitignore", names)   # committed, so packed
        for change in ("untracked", "modified"):
            with self.subTest(change=change):
                if change == "untracked":
                    target = g / "deploy/testnet/web/build/stray.html"
                    target.write_text("<p>not committed</p>\n")
                else:
                    target = g / "deploy/testnet/web/build/index.html"
                    before = target.read_text()
                    target.write_text(before + "<!-- uncommitted -->\n")
                out = self.d / f"{change}.tar.gz"
                r = self.pack(g, out)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("uncommitted changes or untracked files", r.stderr)
                self.assertFalse(out.exists())
                if change == "untracked":
                    target.unlink()
                else:
                    target.write_text(before)

if __name__ == "__main__":
    unittest.main(verbosity=2)
