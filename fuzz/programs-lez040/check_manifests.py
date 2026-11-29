#!/usr/bin/env python3
"""fuzz/programs-lez040's two wire manifests (v040-wire/wire, v040-wire/bridge-wire) are lez/wire's and
lez/bridge-wire's as `lez/scripts/lez-select.sh v0.4.0` leaves them. The selector rewrites `upstream/lez-<tag>/` to
`upstream/lez-v0.4.0/` there and nothing else (neither is in its `sourced_040`), so each mirror must have the same
package (but its description), the same top-level tables, the same dependencies with the same version, features,
default-features and optional, each path dependency naming the same crate (the mirror, for a crate that has one),
and a [lib] path to the real crate's source. Any difference there is drift: the fuzz target would build other
declarations than v0.4.0's. Not compared: the resolved versions (the fuzz crate's Cargo.lock against lez/'s v0.4.0
lockfile patch), which may differ within the declared requirements.

    python3 -I fuzz/programs-lez040/check_manifests.py      # exit 1 with the differences; 0 when they agree
"""
from __future__ import annotations

import os
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIRRORS = "fuzz/programs-lez040"
PAIRS = (("v040-wire/wire", "lez/wire"), ("v040-wire/bridge-wire", "lez/bridge-wire"))
TAG_PATH = re.compile(r"upstream/lez-[A-Za-z0-9.+-]*/")  # lez-select.sh: s#upstream/lez-[A-Za-z0-9.+-]*/#upstream/lez-$2/#g


def selected_v040(text: str) -> str:
    return TAG_PATH.sub("upstream/lez-v0.4.0/", text)


def _norm(base: Path, rel: str) -> str:
    return os.path.normpath(os.path.join(base, rel))


def problems(root: Path = ROOT) -> list[str]:
    out = []
    # a dependency on a crate that has a mirror must take the mirror (the real one is the committed selection's)
    mirror_of = {_norm(root, r): _norm(root / MIRRORS, m) for m, r in PAIRS}
    for mirror_rel, real_rel in PAIRS:
        md, rd = root / MIRRORS / mirror_rel, root / real_rel
        name = f"{MIRRORS}/{mirror_rel}/Cargo.toml"
        try:
            m = tomllib.loads((md / "Cargo.toml").read_text(encoding="utf-8"))
            r = tomllib.loads(selected_v040((rd / "Cargo.toml").read_text(encoding="utf-8")))
        except (OSError, tomllib.TOMLDecodeError) as e:
            out.append(f"{name}: unreadable pair ({e})")
            continue
        for key in sorted((set(m) | set(r)) - {"package", "lib", "dependencies"}):
            if m.get(key) != r.get(key):
                out.append(f"{name}: [{key}] is not {real_rel}'s")
        mp, rp = dict(m.get("package", {})), dict(r.get("package", {}))
        mp.pop("description", None)
        rp.pop("description", None)
        for k in sorted(set(mp) | set(rp)):
            if mp.get(k) != rp.get(k):
                out.append(f"{name}: package.{k} {mp.get(k)!r}, {real_rel} has {rp.get(k)!r}")
        lib = m.get("lib", {}).get("path")
        want = _norm(rd, r.get("lib", {}).get("path", "src/lib.rs"))
        if lib is None or _norm(md, lib) != want:
            out.append(f"{name}: [lib] path {lib!r} is not {real_rel}'s source")
        mdeps, rdeps = m.get("dependencies", {}), r.get("dependencies", {})
        for dep in sorted(set(mdeps) ^ set(rdeps)):
            out.append(f"{name}: dependency {dep} is in only one of it and {real_rel}")
        for dep in sorted(set(mdeps) & set(rdeps)):
            a = {"version": mdeps[dep]} if isinstance(mdeps[dep], str) else dict(mdeps[dep])
            b = {"version": rdeps[dep]} if isinstance(rdeps[dep], str) else dict(rdeps[dep])
            pa, pb = a.pop("path", None), b.pop("path", None)
            if a != b:
                out.append(f"{name}: {dep} {a}, {real_rel} has {b}")
            if (pa is None) != (pb is None):
                out.append(f"{name}: {dep} is a path dependency in only one of it and {real_rel}")
            elif pa is not None:
                want = mirror_of.get(_norm(rd, pb), _norm(rd, pb))
                if _norm(md, pa) != want:
                    out.append(f"{name}: {dep} names {pa}, not {os.path.relpath(want, md)} (what {real_rel}'s {pb} "
                               "is on v0.4.0)")
    return out


def main() -> int:
    found = problems()
    for p in found:
        print(p)
    print(f"check_manifests: {len(PAIRS)} pairs, {len(found)} difference(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
