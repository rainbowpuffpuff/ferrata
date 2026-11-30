"""Commit ids recorded before the history rewrite of 30 November 2026, resolved to the commits that replaced them.

The rewrite changed three commit messages and eight files as earlier commits had them (docs/history-map.tsv says
why), so every commit descending from the first one it changed (27 November) has a new id. The records keep the ids
that were built and run (GitHub's runs of record, build records, EVIDENCE rows, ADRs): a check that reads git objects
at a recorded commit resolves the id here first. A rewritten commit's tree differs from the old one's at most in those
eight files (docs/history-map-blobs.tsv lists their old and new blob ids), none of them a file a check here compares;
check_map recomputes every old id from its new commit with them.
"""
from __future__ import annotations

import bisect
import re
from pathlib import Path

from .core import CheckFailed

HISTORY_MAP = "docs/history-map.tsv"
HISTORY_BLOBS = "docs/history-map-blobs.tsv"

_ID = re.compile(r"[0-9a-f]{40}")
_RECORDED = re.compile(r"[0-9A-Fa-f]{7,40}")
_MAPS: dict = {}  # (path, mtime, size) -> (sorted old ids, {old: new})


def _load(git_dir) -> tuple:
    path = Path(git_dir) / HISTORY_MAP
    try:
        st = path.stat()
    except OSError:
        return (), {}
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _MAPS:
        pairs = {}
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 2 or not all(_ID.fullmatch(f) for f in fields):
                raise CheckFailed(f"{HISTORY_MAP}:{n}: not an old and a new full commit id, tab-separated")
            old, new = fields
            if old == new or old in pairs:
                raise CheckFailed(f"{HISTORY_MAP}:{n}: {old[:12]} " + ("maps to itself" if old == new else "twice"))
            pairs[old] = new
        chained = sorted(set(pairs) & set(pairs.values()))
        if chained:  # resolved once, an id must land on a commit of this history, not on another old id
            raise CheckFailed(f"{HISTORY_MAP}: {chained[0][:12]} is both a new id and an old one (a chain)")
        _MAPS[key] = (tuple(sorted(pairs)), pairs)
    return _MAPS[key]


def history_map(git_dir) -> dict:
    """{old full id: new full id} of every rewritten commit, from git_dir's docs/history-map.tsv ({} without one)."""
    return dict(_load(git_dir)[1])


def resolve(git_dir, commit: str) -> str:
    """The id to read git objects at for a recorded commit id: the rewritten commit's full id when `commit` (7 to 40 hex
    digits) begins exactly one old id of the map; anything else (an id the rewrite did not change, HEAD, a ref)
    unchanged. A prefix of two old ids is refused rather than guessed."""
    if not isinstance(commit, str) or not _RECORDED.fullmatch(commit):
        return commit
    olds, pairs = _load(git_dir)
    if not olds:
        return commit
    prefix = commit.lower()
    i = bisect.bisect_left(olds, prefix)
    hits = []
    while i < len(olds) and olds[i].startswith(prefix):
        hits.append(olds[i])
        i += 1
    if len(hits) > 1:
        raise CheckFailed(f"{commit}: begins {len(hits)} old ids of {HISTORY_MAP} ({', '.join(h[:12] for h in hits)})")
    return pairs[hits[0]] if hits else commit


def resolve_spec(git_dir, spec: str) -> str:
    """`<commit>:<path>` with its commit resolved."""
    commit, sep, rest = spec.partition(":")
    return resolve(git_dir, commit) + sep + rest


def _blob_rows(git_dir) -> tuple:
    """({new blob id: old blob id}, {old commit ids whose message the rewrite changed}) from docs/history-map-blobs.tsv."""
    path = Path(git_dir) / HISTORY_BLOBS
    back, messages = {}, set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) == 2 and fields[0] == "message" and _ID.fullmatch(fields[1]):
            messages.add(fields[1])
        elif len(fields) == 2 and all(_ID.fullmatch(f) for f in fields) and fields[1] not in back:
            back[fields[1]] = fields[0]
        else:
            raise CheckFailed(f"{HISTORY_BLOBS}:{n}: not an old and a new blob id, nor `message` and a commit id")
    return back, messages


def check_map(git_dir) -> dict:
    """Recompute each old id of docs/history-map.tsv from its new commit: the commit object as it is, but its tree with
    the rewritten files' old blob ids put back (trees hold blob ids, not text) and its parents mapped back. A row whose
    new commit this clone lacks (a branch not fetched) is counted absent; a row whose message the rewrite changed cannot
    be recomputed and counts when a verified child names its old id as a parent. Returns {"verified", "by_child",
    "absent": counts, "problems": [...]}."""
    import hashlib
    import subprocess
    _, pairs = _load(git_dir)
    back = {new: old for old, new in pairs.items()}
    blob_back, messages = _blob_rows(git_dir)
    problems = [f"{HISTORY_BLOBS}: message row {m[:12]} is no row of {HISTORY_MAP}"
                for m in sorted(messages - set(pairs))]
    news = list(pairs.values())
    kinds = subprocess.run(["git", "cat-file", "--batch-check=%(objecttype)"], cwd=git_dir, capture_output=True,
                           text=True, input="".join(f"{n}\n" for n in news)).stdout.splitlines()
    present = {n for n, k in zip(news, kinds) if k == "commit"}
    cat = subprocess.Popen(["git", "cat-file", "--batch"], cwd=git_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def read(oid):
        cat.stdin.write(oid.encode() + b"\n")
        cat.stdin.flush()
        head = cat.stdout.readline().split()
        if len(head) != 3:
            raise CheckFailed(f"{oid[:12]}: not in this clone")
        data = cat.stdout.read(int(head[2]))
        cat.stdout.read(1)
        return head[1], data

    trees = {}

    def old_tree(oid):
        if oid not in trees:
            kind, data = read(oid)
            out, i, changed = [], 0, False
            while i < len(data):
                sp = data.index(b" ", i)
                nul = data.index(b"\0", sp)
                mode, name, sha = data[i:sp], data[sp + 1:nul], data[nul + 1:nul + 21].hex()
                i = nul + 21
                was = old_tree(sha) if mode == b"40000" else blob_back.get(sha, sha) if mode != b"160000" else sha
                changed |= was != sha
                out.append(mode + b" " + name + b"\0" + bytes.fromhex(was))
            body = b"".join(out)
            trees[oid] = hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest() if changed else oid
        return trees[oid]

    verified, bound = 0, set()
    try:
        for old, new in sorted(pairs.items()):
            if new not in present:
                continue
            _, data = read(new)
            head, sep, message = data.partition(b"\n\n")
            lines, parents = [], []
            for ln in head.split(b"\n"):
                if ln.startswith(b"tree "):
                    ln = b"tree " + old_tree(ln[5:].decode()).encode()
                elif ln.startswith(b"parent "):
                    parents.append(back.get(ln[7:].decode(), ln[7:].decode()))
                    ln = b"parent " + parents[-1].encode()
                lines.append(ln)
            body = b"\n".join(lines) + sep + message
            got = hashlib.sha1(b"commit %d\0" % len(body) + body).hexdigest()
            if got == old:
                verified += 1
                bound.update(p for p in parents if p in messages)
            elif old not in messages:
                problems.append(f"{old[:12]} -> {new[:12]}: that commit with the old blobs put back is {got[:12]}")
    finally:
        cat.stdin.close()
        cat.wait()
    absent = len(pairs) - len(present)
    problems += [f"{m[:12]}: its message changed, and no verified child names it as a parent"
                 for m in sorted(messages & set(pairs)) if pairs[m] in present and m not in bound]
    return {"verified": verified, "by_child": len(bound), "absent": absent, "problems": problems}
