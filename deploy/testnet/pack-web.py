#!/usr/bin/env python3
"""The site archive (WEB_TGZ of V040-REDEPLOY.md; README: Artifacts) packed from a tree, as deploy/testnet/v040-gates.py's
`web` gate and install-web.sh read it.

    python3 -I deploy/testnet/pack-web.py TREE OUT.tar.gz      (then: v040-gates.py --only web --web OUT.tar.gz)

TREE: a checkout (or `git archive` extraction) of the tree to deploy. In a git work tree an uncommitted change or an
untracked file under the site's parts stops it, and only tracked files are taken (an ignored one is left out). The archive holds build/, explorer/, wallet/, msg/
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


def tracked(tree):
    """In a git work tree: the tracked files of the site's parts, refusing a change or an untracked file there; else
    None (not a git work tree: every file is taken)."""
    if not os.path.exists(os.path.join(tree, ".git")):
        return None
    subs = [sub for _, sub, _ in PARTS]
    dirty = subprocess.run(["git", "-C", tree, "status", "--porcelain", "--", *subs], capture_output=True, text=True,
                           check=True).stdout.strip()
    if dirty:
        sys.exit(f"pack-web: uncommitted changes or untracked files in the site's parts:\n{dirty}")
    out = subprocess.run(["git", "-C", tree, "ls-files", "-z", "--", *subs], capture_output=True, check=True).stdout
    return {os.path.normpath(os.path.join(tree, f)) for f in out.decode().split("\0") if f}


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
                if served(rel) and (only is None or os.path.normpath(path) in only):
                    name = pre + rel
                    files[name] = path
                    parts = name.split("/")[:-1]
                    for i in range(1, len(parts) + 1):
                        dirs.add("/".join(parts[:i]))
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
                info.mode = 0o755 if os.access(files[name], os.X_OK) else 0o644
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
