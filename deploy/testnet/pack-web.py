#!/usr/bin/env python3
"""The site archive (WEB_TGZ of V040-REDEPLOY.md; README: Artifacts) packed from a tree, as deploy/testnet/v040-gates.py's
`web` gate and install-web.sh read it.

    python3 -I deploy/testnet/pack-web.py TREE OUT.tar.gz      (then: v040-gates.py --only web --web OUT.tar.gz)

TREE: a checkout (or `git archive` extraction) of the tree to deploy. In a git work tree it stops on anything under the
site's parts that is not the commit's: an uncommitted change or an untracked file (`git status`), a file git is told
not to look at (assume-unchanged, skip-worktree), a served file git ignores, or a submodule. In any tree it stops when a
part has no served file (the gate would find the part missing). The archive holds build/, explorer/, wallet/, msg/
(from TREE/deploy/testnet/web/<part>/) and names/js/ (from TREE/names/js/), each with exactly the files the gate's
SITE_PARTS calls served (install-web.sh serves them; the table is read from the gate), byte for byte, plus their directories; nothing else. Entries are
sorted, owned by 0:0, mode 0644 (0755 for directories and executables), mtime 0, gzip header mtime 0: the same tree
gives the same bytes.
"""
import gzip
import io
import os
import runpy
import subprocess
import sys
import tarfile


HERE = os.path.dirname(os.path.abspath(__file__))
# The site's parts and which of each part's files install-web.sh serves: the gate's own table, not a copy of it.
PARTS = runpy.run_path(os.path.join(HERE, "v040-gates.py"))["SITE_PARTS"]


def git(tree, *args):
    return subprocess.run(["git", "-C", tree, *args], capture_output=True, check=True).stdout.decode()


def tracked(tree):
    """In a git work tree: the tracked files of the site's parts, refusing anything there that is not the commit's
    (see the module's docstring); else None (not a git work tree: every file is taken)."""
    if not os.path.exists(os.path.join(tree, ".git")):
        return None
    subs = [sub for _, sub, _ in PARTS]
    dirty = git(tree, "status", "--porcelain", "--", *subs).strip()
    if dirty:
        sys.exit(f"pack-web: uncommitted changes or untracked files in the site's parts:\n{dirty}")
    entries = [e for e in git(tree, "ls-files", "-s", "-z", "--", *subs).split("\0") if e]
    links = [e.split("\t", 1)[1] for e in entries if e.startswith("160000 ")]
    if links:
        sys.exit(f"pack-web: submodules in the site's parts are not packed: {', '.join(links)}")
    flagged = [e[2:] for e in git(tree, "ls-files", "-v", "-z", "--", *subs).split("\0") if e and (e[0].islower() or e[0] == "S")]
    if flagged:
        sys.exit(f"pack-web: files git is told not to look at (assume-unchanged or skip-worktree): {', '.join(flagged)}")
    return {os.path.normpath(os.path.join(tree, e.split("\t", 1)[1])) for e in entries}


def main():
    tree, out = sys.argv[1], sys.argv[2]
    files, dirs = {}, set()
    only = tracked(tree)
    for pre, sub, served in PARTS:
        base = os.path.join(tree, sub)
        if not os.path.isdir(base):
            sys.exit(f"pack-web: no {sub} in {tree}")
        for d, ds, fs in os.walk(base):
            ds[:] = sorted(x for x in ds if x != "node_modules")
            for fn in fs:
                path = os.path.join(d, fn)
                rel = os.path.relpath(path, base).replace(os.sep, "/")
                if os.path.islink(path) or not os.path.isfile(path):
                    sys.exit(f"pack-web: {sub}{rel} is not a regular file")
                if served(rel) and only is not None and os.path.normpath(path) not in only:
                    sys.exit(f"pack-web: {sub}{rel} is served but not tracked (ignored?): the gate needs it in the archive")
                if served(rel):
                    name = pre + rel
                    files[name] = path
                    parts = name.split("/")[:-1]
                    for i in range(1, len(parts) + 1):
                        dirs.add("/".join(parts[:i]))
        if not any(name.startswith(pre) for name in files):
            sys.exit(f"pack-web: no served file in {sub}: the gate would find {pre} missing")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as t:
        for name in sorted(dirs | set(files)):
            info = tarfile.TarInfo(name)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = 0
            if name in files:
                with open(files[name], "rb") as f:
                    data = f.read()
                info.size = len(data)
                info.mode = 0o755 if os.stat(files[name]).st_mode & 0o111 else 0o644   # the file's bits, not the caller's access
                t.addfile(info, io.BytesIO(data))
            else:
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                t.addfile(info)
    with open(out, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as g:
        g.write(buf.getvalue())
    print(f"pack-web: {len(files)} files, {len(dirs)} directories -> {out}")


if __name__ == "__main__":
    main()
