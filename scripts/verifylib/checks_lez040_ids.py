"""The image ids of Ferrata's LEZ guests built on LEZ v0.4.0, held to the source they were built from (offline).

A record under docs/port-v0.4.0/image-ids/<name>/ holds what one build wrote: `ids.tsv` (scripts/reproduce/
guest_ids.py's table: workspace, name, image id, sha256 and size of the R0BF binary, sha256 of the user ELF, r0vm's id)
and `build.json` (the Ferrata commit built, the LEZ tag and commit, the methods crates built, the toolchains, the
command, where and when). `lez040-image-ids` checks every record:

- its LEZ commit is the v0.4.0 tag's as docs/port-v0.4.0/lez-tags.json records it;
- every input of the build in this tree is byte for byte the file at the recorded commit (git's blob at that commit
  against the file here, both ways: a file changed, removed or added fails): the methods crates built, the guests they
  build, every crate of this repository those guests reach by path, lez/'s workspace manifest, lockfile and toolchain
  file, the selector and its v0.4.0 lockfile patch, and the build wrapper (.cargo/config.toml, scripts/guest-rustc*). So the recorded ids are this tree's: a change to a
  guest's source needs the build again before its id can be cited;
- the table is well formed: each guest once, a 32-byte id, r0vm's cross-check "= id" or "?" (r0vm not installed);
- the guests' ids that docs/image-ids.md's v0.4.0 section states, if it has one, are the record's;
- the core piece's own build of the guests on another machine (lez/results/v0.4.0/ids-v0.4.0.tsv; for checkpoint
  records the box's, checkpoint/results/lez-0-4-0/box1/ids.tsv) has the same id, binary sha256 and size for every
  recorded guest; that table missing while records of its workspace exist is a failure, not a skipped cross-check.
  The current checkpoint record's rebuild-other-machine.txt is required too: its recorded and rebuilt ids are both the
  current ids, and every line says the R0BF binary sha256 is equal and the result is the same.

A record whose build.json says `"workspace": "checkpoint"` is a build of checkpoint/'s methods crates (the checkpoint
guests for LEZ v0.4.0 zones, `methods-lez-0-4-0`): its inputs are those crates, the guests and every crate they reach by
path, each guest workspace's manifest and lockfile (and what that manifest reaches by path), checkpoint/'s workspace
manifest and lockfile and the build wrapper; the other machine's build it is held to is
checkpoint/results/lez-0-4-0/box1/ids.tsv (the core piece's build box).

A record with a `superseded.json` ({"by": <record>, "why": <text>}) describes programs this tree no longer builds (the
v0.4.0 checkpoint guests before internal review F-1 added journal word 17, which records and fixtures still pin): it is
held to its own commit (git's tree there, or its sources.tsv where the clone lacks the commit), not to this tree; it
must name another record, itself current, of the same workspace, that lists every guest it lists. "Each guest once"
and docs/image-ids.md's v0.4.0 section count current records only. An other machine's build is held to the record it
reproduces completely, current or superseded (the build box built the pre-F-1 checkpoint guests); if it reproduces
none, every difference from the record it comes closest to fails.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path

from .core import Check, CheckFailed, Skipped, check, command, fail_if, register

RECORDS = "docs/port-v0.4.0/image-ids"
TAGS = "docs/port-v0.4.0/lez-tags.json"
FIXED_INPUTS = ("lez/Cargo.toml", "lez/Cargo.lock", "lez/rust-toolchain.toml", "lez/scripts/lez-select.sh",
                "lez/lockfiles/v0.4.0.patch", ".cargo/config.toml", "scripts/guest-rustc", "scripts/guest-rustc.py")
DOC = "docs/image-ids.md"
OTHER_BUILD = "lez/results/v0.4.0/ids-v0.4.0.tsv"  # the core piece's build of every guest on the build box
# checkpoint/'s records (build.json "workspace": "checkpoint"): their fixed inputs and the core piece's box build.
FIXED_INPUTS_CHECKPOINT = ("checkpoint/Cargo.toml", "checkpoint/Cargo.lock", ".cargo/config.toml", "scripts/guest-rustc",
                           "scripts/guest-rustc.py")
OTHER_BUILD_CHECKPOINT = "checkpoint/results/lez-0-4-0/box1/ids.tsv"
SECOND_MACHINE_CHECKPOINT_RECORD = "laptop-checkpoint-110637f6"
SECOND_MACHINE_CHECKPOINT = f"{RECORDS}/{SECOND_MACHINE_CHECKPOINT_RECORD}/rebuild-other-machine.txt"
WORKSPACES = ("lez", "checkpoint")
DOC_SECTION = "## LEZ v0.4.0"


def _git(ctx):
    return getattr(ctx, "git_dir", None) or ctx.root


def _blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


# scripts/guest-rustc's compile-cache hook (CI, 29 November 2026): a host rustc call through $FERRATA_RUSTC_CACHE when it
# is set. The wrapper sends every zkVM unit to guest-rustc.py before it, and with the variable unset it runs as before,
# so a build's guests are the same with the hook as without: the file counts as the build's when it is the build's copy
# with exactly this block added once (lez040-image-ids here, lez040-ci-gates in checks_lez040_runs). Any other change to
# the file counts.
GUEST_RUSTC = "scripts/guest-rustc"
GUEST_RUSTC_CACHE_HOOK = (
    "# The compile cache (CI sets FERRATA_RUSTC_CACHE=sccache): a host rustc call, never a zkVM unit's, through the cache.\n"
    'case "${FERRATA_RUSTC_CACHE:-}:$1" in\n'
    '  ?*:rustc | ?*:*/rustc) exec "$FERRATA_RUSTC_CACHE" "$@" ;;\n'
    "esac\n")


GUEST_RUSTC_TAIL = 'exec "$@"\n'


def guest_rustc_with_hook_only(now: bytes, then_blob: str) -> bool:
    """Whether `now` (scripts/guest-rustc's bytes) is the file whose git blob is `then_blob` with the hook added once,
    directly before its last line `exec "$@"` (after the zkVM case: no guest unit reaches the hook)."""
    hook, tail = GUEST_RUSTC_CACHE_HOOK.encode(), GUEST_RUSTC_TAIL.encode()
    return (now.count(hook) == 1 and now.endswith(hook + tail)
            and _blob(now[:-len(hook + tail)] + tail) == then_blob)


# lez/scripts/lez-select.sh's BSD wc fix (macOS, 30 November 2026): selected()'s count of LEZ trees compared as an
# integer (`-eq 1`, with a comment line before it) instead of as a string (`= 1`). GNU wc prints the count unpadded, so on
# the Linux builds both comparisons give the same answer for every count (a non-number fails both), and the selector
# selects what it selected: the file counts as the build's when it is the build's copy with exactly this edit, once (here
# only: lez040-ci-gates counts it, since CI runs the selector). Any other change counts.
LEZ_SELECT = "lez/scripts/lez-select.sh"
LEZ_SELECT_BEFORE = ('  [ "$(echo "$found" | wc -l)" = 1 ] || die "the manifests point at several LEZ trees: $(echo $found)"\n')
LEZ_SELECT_AFTER = ("  # BSD wc pads its count with spaces; an integer comparison is portable to macOS and GNU.\n"
                    '  [ "$(echo "$found" | wc -l)" -eq 1 ] || die "the manifests point at several LEZ trees: $(echo $found)"\n')


def lez_select_with_wc_fix_only(now: bytes, then_blob: str) -> bool:
    """Whether `now` (lez/scripts/lez-select.sh's bytes) is the file whose git blob is `then_blob` with the BSD wc
    comparison fix applied once (the build's line replaced by the two of LEZ_SELECT_AFTER)."""
    before, after = LEZ_SELECT_BEFORE.encode(), LEZ_SELECT_AFTER.encode()
    return now.count(after) == 1 and before not in now and _blob(now.replace(after, before, 1)) == then_blob


# lez/scripts/lez-select.sh's v0.4.1 tag (the LEZ v0.4.1 port, 1 December 2026; ADR 0067): the tag in the usage and
# the comments, its commit, its feature `lez-041`, is_040/generation_of where the selector tested `= v0.4.0` (and
# pinned_tag_of through is_040), and a dry run of the tag's lockfile patch before it is applied. For v0.4.0 every edit
# answers as before: is_040 v0.4.0 is the old test's true, generation_of v0.4.0 and pinned_tag_of v0.4.0 are v0.4.0,
# features_of v0.4.0 still falls to "lez-040", commit_of v0.4.0 is unchanged, and a patch that applies passes its dry run
# and is then applied as before; so the selector selects what the build's selected. The file counts as the build's when
# undoing exactly these edits, each once (the text after each edit found exactly once), gives the build's copy, or its
# copy with the BSD wc fix above. Any other change counts. The pairs are (the build's text, the text with the edit),
# each with a line of context.
LEZ_SELECT_V041 = (
    ('#   lez/scripts/lez-select.sh TAG     # TAG: v0.4.0-rc1 (the default; what the repository commits)\n#                                     #      or v0.4.0-rc2, v0.4.0-rc3, v0.4.0\n',
     '#   lez/scripts/lez-select.sh TAG     # TAG: v0.4.0-rc1 (the default; what the repository commits)\n#                                     #      or v0.4.0-rc2, v0.4.0-rc3, v0.4.0, v0.4.1\n'),
    ("# - the messages guests (guests/msg/, guests/msg-v2/, `rc3_pinned`), built against v0.4.0-rc3 (the test network's\n#   tag) whatever the tag, except v0.4.0, which moves them too;\n",
     "# - the messages guests (guests/msg/, guests/msg-v2/, `rc3_pinned`), built against v0.4.0-rc3 (the test network's\n#   tag) whatever the tag, except v0.4.0 and v0.4.1, which move them too;\n"),
    ("# - LEZ's crates that moved: v0.4.0 moved `program_loader_core` from lez/programs/program_loader/core to\n#   lee/program_loader (LEZ #946), so its path follows the tag;\n",
     "# - LEZ's crates that moved: v0.4.0 moved `program_loader_core` from lez/programs/program_loader/core to\n#   lee/program_loader (LEZ #946), so its path follows the tag (v0.4.1 keeps v0.4.0's);\n"),
    ('#   `risc0-build = { version = "=…" }` and the drivers\' `risc0-zkos-v1compat = "=…"` are LEZ\'s: 3.0.5, 3.0.5 and\n#   2.2.2 up to v0.4.0-rc3, 3.1.0, 3.0.7 and 2.2.3 on v0.4.0 (LEZ #1124);\n',
     '#   `risc0-build = { version = "=…" }` and the drivers\' `risc0-zkos-v1compat = "=…"` are LEZ\'s: 3.0.5, 3.0.5 and\n#   2.2.2 up to v0.4.0-rc3, 3.1.0, 3.0.7 and 2.2.3 on v0.4.0 (LEZ #1124) and v0.4.1 (unchanged there);\n'),
    ('#   `# lez-select`): `lez-rc2` on v0.4.0-rc2, `lez-rc3` (which implies `lez-rc2`) on v0.4.0-rc3, `lez-040` (which\n#   implies `lez-rc3`) on v0.4.0, none on v0.4.0-rc1 (the calls whose LEZ API differs between the tags);\n',
     '#   `# lez-select`): `lez-rc2` on v0.4.0-rc2, `lez-rc3` (which implies `lez-rc2`) on v0.4.0-rc3, `lez-040` (which\n#   implies `lez-rc3`) on v0.4.0, `lez-041` (which implies `lez-040`) on v0.4.1, none on v0.4.0-rc1 (the calls whose\n#   LEZ API differs between the tags);\n'),
    ("#   `lib.rs`): their v0.4.0 twins `main_lez040.rs` / `lib_lez040.rs` on v0.4.0 (lez/scripts/lez040-sources.py generates\n#   them for LEZ #1144's API), the originals on the release candidates, whose builds and image ids stay what they were;\n",
     "#   `lib.rs`): their v0.4.0 twins `main_lez040.rs` / `lib_lez040.rs` on v0.4.0 (lez/scripts/lez040-sources.py generates\n#   them for LEZ #1144's API; v0.4.1 builds the same twins), the originals on the release candidates, whose builds and\n#   image ids stay what they were;\n"),
    ("# - the lockfiles: lockfiles/<tag>.patch holds what the tag changes in the committed lockfiles (dependency edges of\n#   LEZ's own crates; on v0.4.0 also the RISC Zero, Logos Blockchain and zone-sdk versions, in the guests' lockfiles\n#   too); it is applied, or reverted for v0.4.0-rc1.\n",
     "# - the lockfiles: lockfiles/<tag>.patch holds what the tag changes in the committed lockfiles (dependency edges of\n#   LEZ's own crates; on v0.4.0 and v0.4.1 also the RISC Zero, Logos Blockchain and zone-sdk versions, in the guests'\n#   lockfiles too); it is applied, or reverted for v0.4.0-rc1.\n"),
    ('sourced_040=(names-wire guests/bridge guests/consumer guests/consumer-keccak-accel guests/msg guests/msg-v2)\ntags="v0.4.0-rc1, v0.4.0-rc2, v0.4.0-rc3, v0.4.0"\n',
     'sourced_040=(names-wire guests/bridge guests/consumer guests/consumer-keccak-accel guests/msg guests/msg-v2)\ntags="v0.4.0-rc1, v0.4.0-rc2, v0.4.0-rc3, v0.4.0, v0.4.1"\n'),
    ('    v0.4.0) echo a255b42c0fc80d1cb219454a3a1f5ec3b5d92115 ;;\n    *) return 1 ;;\n',
     '    v0.4.0) echo a255b42c0fc80d1cb219454a3a1f5ec3b5d92115 ;;\n    v0.4.1) echo 347821138182b9daf09b5a8472ef003d959f51b2 ;;\n    *) return 1 ;;\n'),
    ('features_of() {\n  case "$1" in v0.4.0-rc1) echo "" ;; v0.4.0-rc2) echo \'"lez-rc2"\' ;; v0.4.0-rc3) echo \'"lez-rc3"\' ;; *) echo \'"lez-040"\' ;; esac\n',
     'features_of() {\n  case "$1" in v0.4.0-rc1) echo "" ;; v0.4.0-rc2) echo \'"lez-rc2"\' ;; v0.4.0-rc3) echo \'"lez-rc3"\' ;; v0.4.1) echo \'"lez-041"\' ;; *) echo \'"lez-040"\' ;; esac\n'),
    ('}\npinned_tag_of() { if [ "$1" = v0.4.0 ]; then echo v0.4.0; else echo v0.4.0-rc3; fi; }\n',
     '}\n# v0.4.0 and v0.4.1 (its successor): RISC Zero 3.1.0, the loader in LEE, the guests\' v0.4.0 twins, the messages guests\n# moved. generation_of names the tag whose RISC Zero pins a tag has (v0.4.1 kept v0.4.0\'s).\nis_040() { case "$1" in v0.4.0|v0.4.1) return 0 ;; *) return 1 ;; esac; }\ngeneration_of() { if is_040 "$1"; then echo v0.4.0; else echo "$1"; fi; }\npinned_tag_of() { if is_040 "$1"; then echo "$1"; else echo v0.4.0-rc3; fi; }\n'),
    ('  sed -i -E -e "s#upstream/lez-[A-Za-z0-9.+-]*/#upstream/lez-$2/#g" "$1"\n  if [ "$2" = v0.4.0 ]; then\n',
     '  sed -i -E -e "s#upstream/lez-[A-Za-z0-9.+-]*/#upstream/lez-$2/#g" "$1"\n  if is_040 "$2"; then\n'),
    ('  local zkvm build v1compat\n  read -r zkvm build v1compat <<< "$(risc0_of "$2")"\n',
     '  local zkvm build v1compat\n  read -r zkvm build v1compat <<< "$(risc0_of "$(generation_of "$2")")"\n'),
    ('for m in "${sourced_040[@]}"; do\n  if [ "$tag" = v0.4.0 ]; then\n',
     'for m in "${sourced_040[@]}"; do\n  if is_040 "$tag"; then\n'),
    ('[ "$from" = v0.4.0-rc1 ] || lockpatch "$from" revert\n[ "$tag" = v0.4.0-rc1 ] || lockpatch "$tag" apply\n',
     '[ "$from" = v0.4.0-rc1 ] || lockpatch "$from" revert\n# the tag\'s patch is tried before it is applied: a patch that no longer fits (the committed lockfiles changed without\n# lockfiles/<tag>.patch) must not be applied in part, leaving .rej files beside the lockfiles\n[ "$tag" = v0.4.0-rc1 ] || lockpatch "$tag" apply --dry-run \\\n  || die "lockfiles/$tag.patch does not apply to the lockfiles (regenerate it, or restore lez/ with git checkout and select again)"\n[ "$tag" = v0.4.0-rc1 ] || lockpatch "$tag" apply\n'),
)


def lez_select_as_built(now: bytes, then_blob: str) -> bool:
    """Whether `now` (lez/scripts/lez-select.sh's bytes) selects what the build's selector (git blob `then_blob`)
    selected: the same file, the file with the BSD wc fix only, or either with exactly the v0.4.1 tag's edits."""
    if _blob(now) == then_blob or lez_select_with_wc_fix_only(now, then_blob):
        return True
    text = now
    for built, edited in LEZ_SELECT_V041:
        if text.count(edited.encode()) != 1:
            return False
        text = text.replace(edited.encode(), built.encode(), 1)
    return _blob(text) == then_blob or lez_select_with_wc_fix_only(text, then_blob)


def _crate_dir(root: Path, p: Path) -> Path | None:
    """The directory of the crate a path (a manifest's `path = ...`) points into: itself or the nearest parent with a
    Cargo.toml, within the repository."""
    p = p.resolve()
    for d in [p] + list(p.parents):
        if d == root or root not in d.parents:
            return None
        if d.is_dir() and (d / "Cargo.toml").is_file():
            return d
    return None


def _built_sections(manifest: str) -> str:
    """A Cargo.toml without its dev-dependency tables (`[dev-dependencies]`, `[dev-dependencies.X]`,
    `[target.'cfg(..)'.dev-dependencies]`): cargo builds a crate's dev-dependencies only for that crate's own tests,
    examples and benches, never when it builds the crate as a dependency or a guest binary."""
    kept, dev = [], False
    for line in manifest.splitlines():
        header = re.match(r"\s*\[+\s*([^\]]+?)\s*\]+\s*(#.*)?$", line)
        if header:
            name = header.group(1)
            dev = name == "dev-dependencies" or name.startswith("dev-dependencies.") or ".dev-dependencies" in name
        if not dev:
            kept.append(line)
    return "\n".join(kept)


def _workspace_root(root: Path, d: Path, ws: str) -> Path | None:
    """The guest workspace a crate of checkpoint/ belongs to (the nearest parent below checkpoint/ whose manifest has a
    [workspace] table), or None (checkpoint/'s own, a fixed input)."""
    top = root / ws
    for p in [d] + list(d.parents):
        if p == top or top not in p.parents:
            return None
        m = p / "Cargo.toml"
        if m.is_file() and re.search(r"^\[workspace\]", m.read_text(), re.M):
            return p
    return None


def _inputs(root: Path, crates: list, ws: str = "lez") -> list:
    """Repository-relative directories and files the build of the methods crates `crates` of workspace `ws` (lez/ or
    checkpoint/) reads from this tree."""
    if ws not in WORKSPACES:
        raise CheckFailed(f"build.json's workspace {ws!r} is not one of {', '.join(WORKSPACES)}")
    root = root.resolve()
    todo, seen, files = [], set(), set()
    for name in crates:
        d = root / ws / name
        if not (d / "Cargo.toml").is_file():
            raise CheckFailed(f"build.json names the methods crate {name}, which is not at {ws}/{name}/")
        todo.append(d)
    while todo:
        d = todo.pop()
        if d in seen:
            continue
        seen.add(d)
        text = (d / "Cargo.toml").read_text()
        refs = re.findall(r'path\s*=\s*"([^"]+)"', _built_sections(text))
        for block in re.findall(r"^methods\s*=\s*\[([^\]]*)\]", text, re.M | re.S):  # risc0-build's guest list
            refs += re.findall(r'"([^"]+)"', block)
        for ref in refs:
            c = _crate_dir(root, d / ref)
            if c is not None and c not in seen:
                todo.append(c)
        # checkpoint/'s guests take their dependencies from their own workspace's manifest (`x.workspace = true`):
        # that manifest, its lockfile and what it reaches by path are inputs too.
        w = _workspace_root(root, d, ws) if ws == "checkpoint" else None
        if w is not None and w != d and w not in seen:
            files.update(str((w / f).relative_to(root)) for f in ("Cargo.toml", "Cargo.lock") if (w / f).is_file())
            for ref in re.findall(r'path\s*=\s*"([^"]+)"', (w / "Cargo.toml").read_text()):
                c = _crate_dir(root, w / ref)
                if c is not None and c not in seen:
                    todo.append(c)
    rels = sorted(str(d.relative_to(root)) for d in seen)
    fixed = FIXED_INPUTS if ws == "lez" else FIXED_INPUTS_CHECKPOINT
    if ws == "checkpoint":
        # Cargo reads configuration and toolchain files from every directory above where it builds (the methods crates,
        # risc0-build's inner build in each guest workspace): each such path is an input, present or not, so that a file
        # added after the record's build fails the comparison too (a second reviewer's finding).
        for d in sorted(seen | {_workspace_root(root, d, ws) or d for d in seen}):
            for a in [d] + list(d.parents):
                if a == root.parent or root not in [a] + list(a.parents):
                    break
                for name in (".cargo/config", ".cargo/config.toml", "rust-toolchain", "rust-toolchain.toml"):
                    files.add(str((a / name).relative_to(root)))
    return rels + sorted(files - set(rels)) + [f for f in fixed]


# What cargo does not compile when it builds a crate as a dependency (or a guest as a binary): its integration tests,
# benches and examples. A change there (e.g. a replay block in crates/ferrata-spectests/tests/) cannot change an id.
NOT_BUILT = ("tests", "benches", "examples")


def _built(root: Path, paths: list, f: str) -> bool:
    """Whether file `f` (repository-relative) under the inputs `paths` is part of a crate's build: not under the
    tests/, benches/ or examples/ directory of the innermost crate holding it."""
    crates = [p for p in paths if (root / p / "Cargo.toml").is_file()]
    holders = [c for c in crates if f.startswith(c.rstrip("/") + "/")]
    if not holders:
        return True
    rel = Path(f).relative_to(max(holders, key=len))
    return rel.parts[0] not in NOT_BUILT


# A record's sources.tsv: `path<TAB>blob` of each input file of the build at its commit, for clones that lack the commit
# (a commit of the port's unpublished history). Where the commit is present, the list must equal git's tree there.
SOURCES = "sources.tsv"


# A record this tree no longer builds names the record that replaces it (see the module's docstring).
SUPERSEDED = "superseded.json"


def _superseded(rec: Path, problems: list) -> dict | None:
    """The record's superseded.json ({"by": <record>, "why": <text>}); None: the record is current. A malformed one is
    a problem, and the record is then taken as superseded by nothing ({})."""
    f = rec / SUPERSEDED
    if not f.is_file():
        return None
    try:
        d = json.loads(f.read_text())
    except ValueError as e:
        problems.append(f"{rec.name}: {SUPERSEDED} does not parse ({e})")
        return {}
    if not isinstance(d, dict) or not isinstance(d.get("by"), str) or not d["by"] \
            or not isinstance(d.get("why"), str) or not d["why"].strip():
        problems.append(f"{rec.name}: {SUPERSEDED} needs \"by\" (the record that replaces it) and \"why\"")
        return {}
    return d


def _has_commit(ctx, commit: str) -> bool:
    from .history import resolve  # an id recorded before the history rewrite, read at the commit that replaced it
    p = subprocess.run(["git", "cat-file", "-e", f"{resolve(_git(ctx), commit)}^{{commit}}"], cwd=_git(ctx),
                       capture_output=True)
    return p.returncode == 0


def _listed_sources(rec: Path, paths: list) -> dict | None:
    """{path: blob} of the record's sources.tsv under `paths` (None: the record has none)."""
    f = rec / SOURCES
    if not f.is_file():
        return None
    out = {}
    for ln in f.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        path, blob = ln.split("\t")
        if any(path == q.rstrip("/") or path.startswith(q.rstrip("/") + "/") for q in paths):
            out[path] = blob
    return out


def _tree_at(ctx, commit: str, paths: list) -> dict:
    """{path: blob} of the files under `paths` at `commit`, from the repository's git objects."""
    if not _has_commit(ctx, commit):
        raise Skipped(f"this clone lacks commit {commit[:12]} the record names (`git fetch` and run again)")
    from .history import resolve
    p = subprocess.run(["git", "ls-tree", "-r", "-z", resolve(_git(ctx), commit), "--"] + paths, cwd=_git(ctx),
                       capture_output=True)
    if p.returncode != 0:
        raise CheckFailed(f"git ls-tree {commit[:12]} failed: {p.stderr.decode().strip()[-200:]}")
    out = {}
    for entry in p.stdout.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode, kind, sha = meta.decode().split()
        if kind == "blob":
            out[path.decode()] = sha
    return out


def _tree_here(root: Path, paths: list) -> dict:
    """{path: blob} of the files under `paths` in this tree (build output directories left out)."""
    out = {}
    for rel in paths:
        p = root / rel
        files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else []
        for f in files:
            parts = f.relative_to(root).parts
            if "target" in parts or ".scratch" in parts:
                continue
            out[str(Path(*parts))] = _blob(f.read_bytes())
    return out


TSV_HEADER = "workspace\tname\timage_id\tsha256_bin\tbytes_bin\tsha256_user_elf\tr0vm_id"


def _doc_rows(text: str, problems: list) -> dict:
    """name -> (image id, binary sha256, bytes, user ELF sha256) from the v0.4.0 section of docs/image-ids.md (absent:
    {}). The section names a lez/ guest with the suffix `_040` (`ferrata_rebate_040`): the document names each program
    once (scripts/test_image_ids.py), and the release candidates' rows keep the plain names; checkpoint/'s v0.4.0 guests
    keep their records' names (`checkpoint_b_lez040`)."""
    if DOC_SECTION not in text:
        return {}
    sec = text.split(DOC_SECTION, 1)[1].split("\n## ", 1)[0]
    out = {}
    for ln in sec.splitlines():
        if not ln.startswith("|"):
            continue
        names = re.findall(r"`([a-z0-9_]+_(?:lez)?040)`", ln)
        if not names:
            continue
        cells = [c.strip().strip("`") for c in ln.strip().strip("|").split("|")]
        # lez/'s guests carry `_040` beside their release candidates' names; checkpoint/'s v0.4.0 guests are named
        # `*_lez040` in their own record (checkpoint/results/lez-0-4-0/), which the table uses as it is.
        name = names[0] if names[0].endswith("_lez040") else names[0].removesuffix("_040")
        if len(cells) != 5 or not re.fullmatch(r"0x[0-9a-f]{64}", cells[1]) or not re.fullmatch(r"[0-9a-f]{64}", cells[2]) \
                or not re.fullmatch(r"[0-9]{1,3}(,[0-9]{3})*", cells[3]) or not re.fullmatch(r"[0-9a-f]{64}|-", cells[4]):
            problems.append(f"{DOC}: malformed v0.4.0 row for {name}: {ln[:120]}")
            continue
        if name in out:
            problems.append(f"{DOC}: {name} appears twice in the v0.4.0 section")
        out[name] = (cells[1], cells[2], int(cells[3].replace(",", "")), cells[4])
    return out


def _second_machine_checkpoint(root: Path, rows: dict, problems: list) -> str | None:
    """Hold the post-F-1 checkpoint rebuild on a second machine to the current record: each guest's recorded and rebuilt
    image ids must be the record's, and the rebuild must say the R0BF binary sha256 is equal and the result is the same."""
    rel = SECOND_MACHINE_CHECKPOINT
    f = root / rel
    if not f.is_file():
        problems.append(f"{rel}: missing declared cross-check input for the current checkpoint record")
        return None
    try:
        text = f.read_text()
    except (OSError, UnicodeError) as e:
        problems.append(f"{rel}: cannot be read ({e})")
        return None
    before = len(problems)
    rebuilt, exits = {}, []
    pattern = re.compile(re.escape(SECOND_MACHINE_CHECKPOINT_RECORD) +
                         r": ([a-z0-9_]+): recorded (0x[0-9a-f]{64}), rebuilt (0x[0-9a-f]{64}), "
                         r"binary sha256 (equal|different): (same|DIFFERENT)")
    last = 0  # the last line that is neither blank nor a comment: the rebuild's status line must be it
    for lineno, ln in enumerate(text.splitlines(), 1):
        if not ln.strip() or ln.startswith("#"):
            continue
        last = lineno
        if ln.startswith("exit "):  # the rebuild command's own status and the time it ended, recorded after its output
            e = re.fullmatch(r"exit (\d+) \d\d:\d\d:\d\dZ", ln)
            exits.append((lineno, int(e.group(1)) if e else None))
            continue
        m = pattern.fullmatch(ln)
        if m is None:
            problems.append(f"{rel}:{lineno}: does not parse as a recorded/rebuilt id and binary-equality line")
            continue
        name, recorded, got, binary, verdict = m.groups()
        if name in rebuilt:
            problems.append(f"{rel}:{lineno}: {name} is recorded twice")
            continue
        rebuilt[name] = (recorded, got, binary, verdict)
    if len(exits) != 1:
        problems.append(f"{rel}: {len(exits)} exit lines; the rebuild's record ends with exactly one (exit 0 HH:MM:SSZ)")
    elif exits[0][1] != 0:
        problems.append(f"{rel}:{exits[0][0]}: the rebuild did not exit 0 ({text.splitlines()[exits[0][0] - 1]!r})")
    elif exits[0][0] != last:
        problems.append(f"{rel}:{exits[0][0]}: the exit line is not the record's last line (line {last} is): the "
                        "status ends the rebuild's output")
    for name in sorted(set(rows) | set(rebuilt)):
        if name not in rebuilt:
            problems.append(f"{rel}: {name} of the current checkpoint record has no second-machine rebuild line")
        elif name not in rows:
            problems.append(f"{rel}: {name} is not in the current checkpoint record")
        else:
            recorded, got, binary, verdict = rebuilt[name]
            if recorded != rows[name][0]:
                problems.append(f"{rel}: {name}: recorded id {recorded}, current record {rows[name][0]}")
            if got != recorded:
                problems.append(f"{rel}: {name}: recorded id {recorded}, rebuilt id {got}")
            if binary != "equal" or verdict != "same":
                problems.append(f"{rel}: {name}: second-machine rebuild says binary sha256 {binary}: {verdict}")
    if len(problems) != before:
        return None
    return (f"{rel} (the post-F-1 checkpoint guests rebuilt on a second machine): {len(rows)} of {len(rows)} guests "
            "with recorded and rebuilt image ids equal to the current record's and equal R0BF binary sha256")


@check(id="lez040-image-ids", family="hash", mode="offline", needs=("python3", "git"), evidence=(302, 307),
       title="The LEZ guests' image ids built on LEZ v0.4.0, held to this tree's source",
       what="each record of docs/port-v0.4.0/image-ids/: its ids.tsv (a build's image ids, binaries' sha256, r0vm's "
            "cross-check) and build.json (the commit built, LEZ's commit, the toolchains); a superseded record "
            "(superseded.json) and the record it names",
       against="git's blobs at the recorded commit against this tree's files, for every input of those guests' build "
               "(the guests, the crates they reach by path, the methods crates, the selector, the v0.4.0 lockfile "
               "patch, the build wrapper; a superseded record: its own commit's, not this tree's); LEZ's v0.4.0 commit "
               f"in {TAGS}; {DOC}; the other machines' builds, including {SECOND_MACHINE_CHECKPOINT} against the current "
               "checkpoint record's ids.tsv (recorded and rebuilt ids and binary equality)",
       inputs=(RECORDS, SECOND_MACHINE_CHECKPOINT, TAGS, DOC, "lez", "checkpoint", ".cargo/config.toml",
               "scripts/guest-rustc", "scripts/guest-rustc.py", "crates"))
def lez040_image_ids(ctx):
    base = ctx.root / RECORDS
    recs = sorted(base.glob("*/build.json")) if base.is_dir() else []
    if not recs:
        raise CheckFailed(f"no record under {RECORDS}/ (a build.json and an ids.tsv per build)")
    want_lez = json.loads((ctx.root / TAGS).read_text())["tags"]["v0.4.0"]["commit"]
    problems, lines, all_ids, full = [], [], {}, {}
    doc_rows = _doc_rows((ctx.root / DOC).read_text(), problems) if (ctx.root / DOC).is_file() else {}
    sup = {bj.parent.name: _superseded(bj.parent, problems) for bj in recs}
    ws_of, guests = {}, {}
    for bj in recs:
        name = bj.parent.name
        b = json.loads(bj.read_text())
        ws_of[name] = str(b.get("workspace", "lez"))
        old = sup[name] is not None
        if b.get("lez_tag") != "v0.4.0" or b.get("lez_commit") != want_lez:
            problems.append(f"{name}: built on LEZ {b.get('lez_tag')} {str(b.get('lez_commit'))[:12]}, not v0.4.0 "
                            f"{want_lez[:12]}")
        commit = str(b.get("ferrata_commit", ""))
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            problems.append(f"{name}: build.json's ferrata_commit {commit!r} is not a 40-hex commit")
            continue
        paths = _inputs(ctx.root, list(b.get("crates", [])), ws_of[name])
        listed = _listed_sources(bj.parent, paths)
        if listed is not None and not _has_commit(ctx, commit):
            then, source = listed, f"{SOURCES}'s list (this clone lacks {commit[:12]})"
        else:
            then, source = _tree_at(ctx, commit, paths), "the commit's"
            if listed is not None and listed != then:
                odd = sorted(f for f in set(listed) | set(then) if listed.get(f) != then.get(f))
                problems.append(f"{name}: {SOURCES} differs from git's tree at {commit[:12]} ({len(odd)} file(s), "
                                f"first {odd[0]})")
        then = {f: b for f, b in then.items() if _built(ctx.root, paths, f)}
        if old:
            # A superseded record: held to its own commit, which must hold its build's inputs; this tree has moved on.
            if not then:
                problems.append(f"{name}: no input of its build at {commit[:12]}")
        else:
            now = _tree_here(ctx.root, paths)
            now = {f: b for f, b in now.items() if _built(ctx.root, paths, f)}
            for f in sorted(set(then) | set(now)):
                if f not in now:
                    problems.append(f"{name}: {f} is in the build's source ({commit[:12]}) and not in this tree")
                elif f not in then:
                    problems.append(f"{name}: {f} is in this tree and was not in the build's source ({commit[:12]})")
                elif then[f] != now[f]:
                    if f == GUEST_RUSTC and guest_rustc_with_hook_only((ctx.root / f).read_bytes(), then[f]):
                        continue  # the build's wrapper with the compile cache's hook only (no zkVM unit reaches it)
                    if f == LEZ_SELECT and lez_select_as_built((ctx.root / f).read_bytes(), then[f]):
                        continue  # the build's selector with the BSD wc fix and/or the v0.4.1 tag only (same selection)
                    problems.append(f"{name}: {f} differs from the build's source ({commit[:12]}): rebuild before "
                                    "citing the ids")
        tsv = (bj.parent / "ids.tsv").read_text().splitlines()
        if not tsv or tsv[0] != TSV_HEADER:
            problems.append(f"{name}: ids.tsv's header is not scripts/reproduce/guest_ids.py's")
        rows = [ln.split("\t") for ln in tsv[1:] if ln.strip()]
        if not rows:
            problems.append(f"{name}: ids.tsv lists no guest")
        mine = set()
        for r in rows:
            if len(r) != 7 or not r[1] or not re.fullmatch(r"0x[0-9a-f]{64}", r[2]) \
                    or not re.fullmatch(r"[0-9a-f]{64}", r[3]) or not re.fullmatch(r"[1-9][0-9]*", r[4]) \
                    or not re.fullmatch(r"[0-9a-f]{64}|-", r[5]):
                problems.append(f"{name}: malformed ids.tsv row {r!r}")
                continue
            if r[6] not in ("= id", "?"):
                problems.append(f"{name}: {r[1]}: r0vm computes {r[6]} from the binary, not the recorded {r[2]}")
            key = r[1]
            if key in (mine if old else all_ids):
                problems.append(f"{name}: {r[1]} is recorded twice (each guest once in all the current records)")
            mine.add(key)
            if not old:
                all_ids[key] = r[2]
                full[key] = (r[2], r[3], int(r[4]), r[5])
        guests[name] = mine
        listing = ", ".join(r[1] + " " + r[2][:12] + "…" for r in rows if len(r) == 7)
        if old:
            lines.append(f"{name}: superseded by {sup[name].get('by', '?')} ({sup[name].get('why', '?')}): "
                         f"{len(rows)} guest(s) built at {commit[:12]} on LEZ v0.4.0 {want_lez[:8]} ({listing}), held "
                         f"to {source} {len(then)} input files, not to this tree")
        else:
            lines.append(f"{name}: {len(rows)} guest(s) built at {commit[:12]} on LEZ v0.4.0 {want_lez[:8]} "
                         f"({listing}); {len(now)} input files of the build equal to {source}")
    for name, s in sup.items():
        if not s:
            continue
        by = s["by"]
        if by == name or by not in sup:
            problems.append(f"{name}: superseded by {by!r}, which names no other record under {RECORDS}/")
        elif sup[by] is not None:
            problems.append(f"{name}: superseded by {by}, which is superseded itself (name the current record)")
        elif ws_of.get(by) != ws_of.get(name):
            problems.append(f"{name}: superseded by {by}, a record of the {ws_of.get(by)} workspace, not "
                            f"{ws_of.get(name)}")
        elif guests.get(name, set()) - guests.get(by, set()):
            problems.append(f"{name}: superseded by {by}, which does not list "
                            f"{', '.join(sorted(guests[name] - guests.get(by, set())))}")
    for ws, other_rel in (("lez", OTHER_BUILD), ("checkpoint", OTHER_BUILD_CHECKPOINT)):
        other = ctx.root / other_rel
        mine_recs = [bj for bj in recs if ws_of.get(bj.parent.name, "lez") == ws]
        if not mine_recs:
            continue
        if not other.is_file():
            problems.append(f"{other_rel}: missing declared cross-check input for the {ws} records")
            continue
        theirs = {}
        for ln in other.read_text().splitlines()[1:]:
            c = ln.split("\t")
            if ws == "lez" and len(c) >= 4:  # lez/results/v0.4.0/ids-v0.4.0.tsv: name, id, sha256, bytes
                theirs[c[0]] = (c[1], c[2], c[3])
            elif ws == "checkpoint" and len(c) == 7 and c[0] == "checkpoint":  # guest_ids.py's table
                theirs[c[1]] = (c[2], c[3], c[4])
        # Each record's rows against the independent table. A complete table match is one way to reproduce a current
        # record; the parsed second-machine checkpoint record below is the other. Never let one record's match stand
        # for another's.
        per = []
        for bj in mine_recs:
            rows = {}
            for ln in (bj.parent / "ids.tsv").read_text().splitlines()[1:]:
                c = ln.split("\t")
                if len(c) == 7:
                    rows[c[1]] = (c[2], c[3], c[4])
            same = [n for n, m in rows.items() if theirs.get(n) == m]
            per.append((bj.parent.name, rows, same, sup.get(bj.parent.name) is not None))
        whole = [p for p in per if p[1] and len(p[2]) == len(p[1])]
        second_machine = set()
        if ws == "checkpoint":
            p = next((p for p in per if p[0] == SECOND_MACHINE_CHECKPOINT_RECORD and not p[3]), None)
            if p is not None:
                line = _second_machine_checkpoint(ctx.root, p[1], problems)
                if line is not None:
                    second_machine.add(p[0])
                    lines.append(line)

        def differences(p):
            name, rows, _, _ = p
            for n, mine in sorted(rows.items()):
                if n not in theirs:
                    problems.append(f"{other_rel}: {n} is not in the other machine's build ({name})")
                elif theirs[n] != mine:
                    problems.append(f"{other_rel}: {n} differs from the build record ({name}): {theirs[n][0][:18]}… "
                                    f"(binary {theirs[n][1][:12]}…, {theirs[n][2]} B) there, {mine[0][:18]}… "
                                    f"(binary {mine[1][:12]}…, {mine[2]} B) here")

        table_current = False
        for p in per:
            name, rows, same, old = p
            if old:
                continue
            complete = bool(rows) and len(same) == len(rows)
            if complete:
                table_current = True
                lines.append(f"{other_rel} (another machine's build, the core piece's): {len(rows)} of {len(rows)} "
                             f"guests of {name} with the same image id, binary sha256 and size")
            elif name not in second_machine:
                # This current record has no declared independent reproduction. Report its own missing and different
                # rows, even when another current record was reproduced completely.
                differences(p)
        if not table_current:
            old_whole = [p for p in whole if p[3]]
            if old_whole:
                p = old_whole[0]
                lines.append(f"{other_rel} (another machine's build, the core piece's): {len(p[1])} of {len(p[1])} "
                             f"guests of the superseded record {p[0]} with the same image id, binary sha256 and size")
            else:
                # The independent table must still account for a declared superseded record when it has one, even if a
                # separate second-machine record reproduces all current records.
                # A superseded record of the very programs a current record lists is reproduced where that one is.
                old_per = [p for p in per if p[3] and not any(q[1] == p[1] for q in per if not q[3])]
                if old_per:
                    differences(max(old_per, key=lambda p: len(p[2])))
    for n, cells in sorted(doc_rows.items()):
        if n not in full:
            problems.append(f"{DOC}: {n}'s v0.4.0 id {cells[0][:18]}… is in no build record (no current one)")
            continue
        for what, there, here in zip(("image id", "binary sha256", "bytes", "user ELF sha256"), cells, full[n]):
            if there != here:
                problems.append(f"{DOC}: {n}: its {what} is {there} there, {here} in the build record")
    fail_if(problems, "the v0.4.0 guests' image ids")
    if doc_rows:
        lines.append(f"{DOC}'s v0.4.0 section: {len(doc_rows)} row(s), each one's id, binary sha256, size and user ELF "
                     "sha256 the current record's")
    return lines


command(id="lez040-image-ids-rebuild", family="hash", mode="offline", tier="tests", timeout=3600, evidence=(302,),
        needs=("bash", "git", "cargo", "python3"), argv=("bash", "scripts/verify-lez040-ids.sh"),
        title="The v0.4.0 image-id records rebuilt from source: each recorded guest's id and binary equal",
        what="each record of docs/port-v0.4.0/image-ids/: the guests it names, rebuilt at its commit on LEZ v0.4.0 in "
             "a clean worktree beside the repository (scripts/verify-lez040-ids.sh)",
        against="the record's ids.tsv: image id and the R0BF binary's sha256 per guest",
        inputs=(RECORDS, "scripts/verify-lez040-ids.sh"))


# ---- the v0.4.0 checkpoint programs where the vault and its tools pin them -----------------------------------------

# Two generations of the v0.4.0 checkpoint programs (internal review F-1 added journal word 17, the checkpoint-fee
# recipient): the pre-F-1 programs are the superseded checkpoint record's, which the four-key proof, its fixture, its
# suite and the build box's build pin; the post-F-1 programs are the current checkpoint record's, which the deploy tool,
# the v0.4.0 template and the post-F-1 proofs' fixtures and suites (rule (B)'s and rule (A)'s) pin.
CP_FIXTURE = "vault/test/real/fixtures/zone-v040-four-keys.json"
CP_FIXTURE_INPUT = "vault/test/real/inputs/zone-v040-four-keys-1"
CP_PROOF = "checkpoint/results/lez-0-4-0/proof-four-keys"
CP_SUITE = "vault/test/real/ZoneV040.t.sol"
CP_DEPLOY_CORE = "vault/script/deploy_core.py"
CP_DEPLOY_TOOL = "vault/script/deploy_sepolia.py"  # what imports deploy_core.py to deploy
CP_TEMPLATE = "vault/script/params/sepolia-v040.template.json"
# The post-F-1 real proof: the v0.4.0 round trip's checkpoint input (CP_F1_PRE_INPUT, proven before F-1) followed by a
# prover, proven by the post-F-1 checkpoint_b_lez040 (the record CP_F1_RUN/), and its vault fixture and suite. The
# fixture's "imageId" is the current checkpoint_b_lez040, its "journal" (576 bytes, word 17 its "prover": 12 zero bytes,
# then a nonzero address), "journalSha256" and "seal" (260 bytes behind RISC Zero 3.1's selector 0xe71e6620) are the
# record's receipts'; the meta's journal is the pre-F-1 meta's followed by the prover's word, the proven input that input
# followed by the prover's 20 bytes; the suite's CHECKPOINT_B_LEZ040_F1_IMAGE_ID is the current checkpoint_b_lez040.
CP_F1_FIXTURE = "vault/test/real/fixtures/zone-bridge-v040-f1.json"
CP_F1_SUITE = "vault/test/real/ZoneBridgeV040F1.t.sol"
CP_F1_RUN = "e2e/runs/zone-bridge-v040-f1/checkpoint"
CP_F1_META = f"{CP_F1_RUN}/zone-25-114-f1.json"
CP_F1_PRE_INPUT = "e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.input"
CP_F1_PRE_META = "e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.json"
# The post-F-1 rule (A) real proof: checkpoint-core's rule (A) input over the four-key zone followed by the prover
# (CP_A_F1_INPUT, written and held by its test the_v040_rule_a_f1_fixture_is_this_checkpoint, as is its meta
# CP_A_F1_META with the native 576-byte journal), proven by the post-F-1 checkpoint_lez040 (the record CP_A_F1_RUN/),
# and its vault fixture and suite. The fixture is the meta word for word plus "imageId" (the current checkpoint_lez040),
# "seal" (260 bytes behind RISC Zero 3.1's selector) and a "_proof" note; its journal, digest and seal are the record's
# receipts'; the meta's fields that are journal words (CP_A_F1_WORDS) are those words; the meta's journal ends with the
# prover's word and the input with the prover's 20 bytes, the rest of the input being the rule's (its preF1 digests); the
# suite's CHECKPOINT_LEZ040_F1_IMAGE_ID is the current checkpoint_lez040, and its constants for the programs its refusals
# name (the pre-F-1 rule (A), the post-F-1 rule (B)) are the records'.
CP_A_F1_FIXTURE = "vault/test/real/fixtures/zone-v040-rule-a-f1.json"
CP_A_F1_SUITE = "vault/test/real/ZoneV040RuleAF1.t.sol"
CP_A_F1_RUN = "e2e/runs/zone-v040-rule-a-f1/checkpoint"
CP_A_F1_INPUT = f"{CP_FIXTURE_INPUT}/cp-lez040-a-f1.input"
CP_A_F1_META = f"{CP_FIXTURE_INPUT}/cp-lez040-a-f1.json"
CP_A_F1_EXTRA = {"imageId", "seal", "_proof"}  # what the fixture adds to the meta
GROTH16_31_SELECTOR = "e71e6620"
# The fixture's fields that are the input's (its meta), word for word.
CP_SHARED = ("journal", "journalSha256", "keys", "postingTimeframe", "configTipHash", "parentTipId", "parentTipHash",
             "tipId", "tipHash", "lezConfigId", "parentState", "newState")


def _checkpoint_record_ids(root: Path, problems: list, before: dict | None = None) -> dict:
    """name -> image id over the current checkpoint records (build.json "workspace": "checkpoint"), or, given those as
    `before`, over the superseded ones (a superseded.json) with other programs; a disagreement within either is a
    problem. A superseded record with the current ids is an earlier build of the same programs (22 December 2026: the
    host build crates moved and the guests did not), not a generation before them."""
    ids, superseded = {}, before is not None
    for bj in sorted((root / RECORDS).glob("*/build.json")):
        if json.loads(bj.read_text()).get("workspace", "lez") != "checkpoint":
            continue
        if (bj.parent / SUPERSEDED).is_file() != superseded:
            continue
        rows = [ln.split("\t") for ln in (bj.parent / "ids.tsv").read_text().splitlines()[1:]]
        if superseded and all(before.get(c[1]) == c[2] for c in rows if len(c) == 7):
            continue
        for c in rows:
            if len(c) != 7:
                continue
            if c[1] in ids and ids[c[1]] != c[2]:
                problems.append(f"{bj.parent.name}: {c[1]} is {c[2]}, another checkpoint record says {ids[c[1]]}")
            ids.setdefault(c[1], c[2])
    return ids


# Registered in verify.py's catalogue (CI's verify job runs it with every quick check); `scripts/check-lez040-pins.py`
# and its tamper tests run the same object, `PINS_CHECK` (at the end of this file).
PINS = dict(id="lez040-checkpoint-pins", family="hash", mode="offline", needs=("python3",), rows=("RFP-022 Sec.2",),
            evidence=(323,),
       title="The v0.4.0 checkpoint programs' ids where the vault and its tools pin them; the real-proof fixture held "
             "to its input",
       what=f"before F-1: {CP_SUITE}'s CHECKPOINT_B_LEZ040_IMAGE_ID, the fixture {CP_FIXTURE} (its imageId, journal "
            f"and fields), the proof's records in {CP_PROOF}/, {CP_DEPLOY_CORE}'s PRE_F1_LEZ040 (the pair it refuses); "
            f"since F-1: {CP_DEPLOY_CORE}'s v0.4.0 pair (its IDS_31 literals, read from the source, with a syntactic "
            f"hold over it and {CP_DEPLOY_TOOL}: plain and reflective changes to the table refused, not a guarantee of "
            f"the value the running tool uses), {CP_TEMPLATE}, {CP_SUITE}'s CHECKPOINT_B_LEZ040_POST_F1_IMAGE_ID and "
            f"CHECKPOINT_LEZ040_POST_F1_IMAGE_ID, the post-F-1 proof's fixture {CP_F1_FIXTURE} (imageId, journal, "
            f"journalSha256, prover, seal), {CP_F1_SUITE}'s CHECKPOINT_B_LEZ040_F1_IMAGE_ID and its record {CP_F1_RUN}/ "
            "(the meta, execution and proof outcomes, both binary receipts' sizes and digests, and the receipts' "
            f"groth16.json, journal.hex and seal.hex); the same for the post-F-1 rule (A) proof: {CP_A_F1_FIXTURE} "
            f"(the input's meta plus the proof; the meta's fields against the journal's words), {CP_A_F1_SUITE}'s "
            f"three program constants and the record {CP_A_F1_RUN}/",
       against=f"the checkpoint records' ids.tsv ({RECORDS}/, held to the source by lez040-image-ids): the superseded "
               f"record's (the pre-F-1 programs) and the build box's {OTHER_BUILD_CHECKPOINT} for the first group, the "
               f"current record's for the second; the fixture input's meta ({CP_FIXTURE_INPUT}/cp-lez040-b.json, held "
               "to checkpoint-core by its test) and the input's sha256; for the post-F-1 proof, the pre-F-1 round "
               f"trip's input and meta ({CP_F1_PRE_INPUT}, {CP_F1_PRE_META}) and the prover; for the post-F-1 rule "
               f"(A) proof, its input and meta ({CP_A_F1_INPUT}, {CP_A_F1_META}, held to checkpoint-core by its test)",
       inputs=(RECORDS, OTHER_BUILD_CHECKPOINT, CP_FIXTURE, CP_FIXTURE_INPUT, CP_PROOF, CP_SUITE, CP_DEPLOY_CORE,
               CP_DEPLOY_TOOL, CP_TEMPLATE, CP_F1_FIXTURE, CP_F1_SUITE, CP_F1_RUN, CP_F1_PRE_INPUT, CP_F1_PRE_META,
               CP_A_F1_FIXTURE, CP_A_F1_SUITE, CP_A_F1_RUN))


_DYNAMIC = {"globals", "locals", "vars", "exec", "eval", "compile", "setattr", "delattr", "getattr", "__import__",
            "__builtins__", "import_module", "reload"}
# Modules through which a module's names are reached by other means than its own statements.
_REFLECTIVE = {"builtins", "importlib", "inspect", "gc", "ctypes", "types", "operator", "sys"}


def _reflective_uses(tree: ast.AST, allow_modules: set) -> list:
    """The constructs of `tree` that reach a module's names dynamically: the names and attributes of `_DYNAMIC`, any
    dunder attribute (`__dict__`, `__globals__`, ...), any dunder name but `__file__` and `__name__`, `.modules`, and an
    import of a `_REFLECTIVE` module (by any alias) other than `allow_modules`."""
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and (node.id in _DYNAMIC or (node.id.startswith("__")
                                                                   and node.id not in ("__file__", "__name__"))):
            bad.append(f"line {node.lineno}: {node.id}")
        if isinstance(node, ast.Attribute) and (node.attr in _DYNAMIC | {"modules"} or node.attr.startswith("__")):
            bad.append(f"line {node.lineno}: .{node.attr}")
        if isinstance(node, ast.Import):
            bad += [f"line {node.lineno}: import {a.name}" for a in node.names
                    if a.name.split(".")[0] in _REFLECTIVE - allow_modules]
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in _REFLECTIVE - allow_modules:
            bad.append(f"line {node.lineno}: from {node.module} import ...")
    return bad


def _deploy_pins(root: Path, problems: list) -> dict:
    """deploy_core.py's IDS_31, read from its source without running it (a second reviewer, rounds 4 to 6: its first
    literal is not what the tool uses if a later statement changes it, and loading the module would run the input under
    check). Held: one top-level `IDS_31 = {...}` of string literals, each id `0x` and 64 lowercase hex digits, no key
    twice; every other use of the name a read `IDS_31["<literal>"]`; and, in deploy_core.py and in the deploy tool that
    imports it, none of the constructs that reach a module's names dynamically (`_reflective_uses`: globals(), exec,
    getattr, dunder attributes such as `__dict__`, imports of builtins, importlib, inspect, ...; the tool may import
    sys) nor the name IDS_31 in the tool. Anything else is refused, and the pair then counts as absent. A syntactic
    hold: it refuses the plain and the usual dynamic ways to change the table, not every program that could (a value
    passed through other objects); such a change to the deploy tool is a reviewer's to catch."""
    path = root / CP_DEPLOY_CORE
    try:
        tree = ast.parse(path.read_text(), filename=CP_DEPLOY_CORE)
    except (SyntaxError, ValueError) as e:
        problems.append(f"{CP_DEPLOY_CORE}: does not parse ({e})")
        return {}
    bad, found, reads = [], [], set()
    for st in tree.body:
        if isinstance(st, ast.Assign) and [type(t) for t in st.targets] == [ast.Name] and st.targets[0].id == "IDS_31":
            found.append(st)
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == "IDS_31":
            if isinstance(node.ctx, ast.Load) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                reads.add(id(node.value))
        if isinstance(node, (ast.Global, ast.Nonlocal)) and "IDS_31" in node.names:
            bad.append(f"line {node.lineno}: {type(node).__name__.lower()} IDS_31")
        if isinstance(node, ast.Attribute) and node.attr == "IDS_31":
            bad.append(f"line {node.lineno}: .IDS_31")
        if isinstance(node, ast.alias) and "IDS_31" in (node.name, node.asname):
            bad.append(f"line {node.lineno}: an import naming IDS_31")
        if isinstance(node, ast.Constant) and node.value == "IDS_31":
            bad.append(f"line {node.lineno}: the string 'IDS_31'")
    bad += _reflective_uses(tree, set())
    targets = {id(st.targets[0]) for st in found}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "IDS_31" and id(node) not in targets | reads:
            bad.append(f"line {node.lineno}: IDS_31 changed, aliased or passed on (only IDS_31[\"<literal>\"] reads are held)")
    if len(found) != 1:
        bad.append(f"{len(found)} top-level assignments of IDS_31, not one")
    pins = {}
    if len(found) == 1:
        d = found[0].value
        ok = isinstance(d, ast.Dict) and all(
            isinstance(k, ast.Constant) and isinstance(k.value, str) and isinstance(v, ast.Constant)
            and isinstance(v.value, str) for k, v in zip(d.keys, d.values))
        if not ok:
            bad.append(f"line {found[0].lineno}: IDS_31 is not a literal dict of strings")
        else:
            for k, v in zip(d.keys, d.values):
                if k.value in pins:
                    bad.append(f"line {k.lineno}: IDS_31 gives {k.value!r} twice")
                if not re.fullmatch(r"0x[0-9a-f]{64}", v.value):
                    bad.append(f"line {v.lineno}: IDS_31[{k.value!r}] is not 0x and 64 lowercase hex digits")
                pins[k.value] = v.value
    tool = root / CP_DEPLOY_TOOL
    if tool.is_file():
        text = tool.read_text()
        if "IDS_31" in text:
            bad.append(f"{CP_DEPLOY_TOOL} names IDS_31 (the check reads deploy_core.py's alone)")
        try:
            bad += [f"{CP_DEPLOY_TOOL} {b}" for b in _reflective_uses(ast.parse(text, filename=CP_DEPLOY_TOOL), {"sys"})]
        except (SyntaxError, ValueError) as e:
            bad.append(f"{CP_DEPLOY_TOOL} does not parse ({e})")
    for b in bad:
        problems.append(f"{CP_DEPLOY_CORE}: {b}")
    return {} if bad else pins


def _pre_f1_pins(root: Path, problems: list) -> dict | None:
    """deploy_core.py's PRE_F1_LEZ040, the pre-F-1 v0.4.0 pair it refuses, read from the source: one top-level literal
    dict of strings, or None (absent)."""
    try:
        tree = ast.parse((root / CP_DEPLOY_CORE).read_text(), filename=CP_DEPLOY_CORE)
    except (SyntaxError, ValueError):
        return None  # _deploy_pins reports it
    found = [st for st in tree.body if isinstance(st, ast.Assign) and [type(t) for t in st.targets] == [ast.Name]
             and st.targets[0].id == "PRE_F1_LEZ040"]
    if not found:
        return None
    d = found[-1].value
    if len(found) != 1 or not isinstance(d, ast.Dict) or not all(
            isinstance(k, ast.Constant) and isinstance(k.value, str) and isinstance(v, ast.Constant)
            and isinstance(v.value, str) for k, v in zip(d.keys, d.values)):
        problems.append(f"{CP_DEPLOY_CORE}: PRE_F1_LEZ040 is not one top-level literal dict of strings")
        return {}
    return {k.value: v.value for k, v in zip(d.keys, d.values)}


_UNREADABLE = object()  # what a proof check's read() gives for a file it reported it could not read


def _not_objects(problems: list, named: dict) -> bool:
    """True, with a problem for each, if any of `named` (path -> parsed JSON) is not a JSON object (null, a list ...)."""
    bad = [rel for rel, value in named.items() if not isinstance(value, dict)]
    for rel in bad:
        problems.append(f"{rel}: is not a JSON object")
    return bool(bad)


def _is_listed(value, digests: set) -> bool:
    """`value` is one of `digests` (strings): False for anything else, a list or an object included, never a TypeError."""
    return isinstance(value, str) and value in digests


def _checkpoint_binary_sha256(root: Path, guest: str, image_id: str, problems: list) -> set[str]:
    """The binary SHA-256 cells of current checkpoint records for `guest` at `image_id`."""
    digests = set()
    for bj in sorted((root / RECORDS).glob("*/build.json")):
        if json.loads(bj.read_text()).get("workspace", "lez") != "checkpoint" or (bj.parent / SUPERSEDED).is_file():
            continue
        for line in (bj.parent / "ids.tsv").read_text().splitlines()[1:]:
            cells = line.split("\t")
            if len(cells) == 7 and cells[1:3] == [guest, image_id]:
                digests.add(cells[3])
    if len(digests) != 1:
        problems.append(f"{RECORDS}: no unique binary sha256 for current {guest} at {image_id}")
    return digests


def _f1_proof(root: Path, b: str, problems: list) -> None:
    """The post-F-1 real proof's fixture, suite and record held to each other, to the current checkpoint_b_lez040 `b`,
    and to the pre-F-1 round trip's input and journal they extend (see CP_F1_FIXTURE's comment)."""
    def read(rel: str, how):
        try:
            return how((root / rel))
        except (OSError, ValueError, RecursionError) as e:
            problems.append(f"{rel}: {type(e).__name__}: {str(e)[:120]}")
            return _UNREADABLE

    def unhex(text) -> bytes | None:
        try:
            return bytes.fromhex(str(text or "").strip().removeprefix("0x"))
        except ValueError:
            return None

    fx = read(CP_F1_FIXTURE, lambda p: json.loads(p.read_text()))
    suite = read(CP_F1_SUITE, lambda p: p.read_text())
    meta = read(CP_F1_META, lambda p: json.loads(p.read_text()))
    prove = read(f"{CP_F1_RUN}/prove.json", lambda p: json.loads(p.read_text()))
    prove_copy = read(f"{CP_F1_RUN}/receipts/prove.json", lambda p: json.loads(p.read_text()))
    execution = read(f"{CP_F1_RUN}/exec.json", lambda p: json.loads(p.read_text()))
    g = read(f"{CP_F1_RUN}/receipts/groth16.json", lambda p: json.loads(p.read_text()))
    succinct = read(f"{CP_F1_RUN}/receipts/receipt-succinct.bin", lambda p: p.read_bytes())
    groth16 = read(f"{CP_F1_RUN}/receipts/receipt-groth16.bin", lambda p: p.read_bytes())
    jhex = read(f"{CP_F1_RUN}/receipts/journal.hex", lambda p: p.read_text())
    shex = read(f"{CP_F1_RUN}/receipts/seal.hex", lambda p: p.read_text())
    old_input = read(CP_F1_PRE_INPUT, lambda p: p.read_bytes())
    old_meta = read(CP_F1_PRE_META, lambda p: json.loads(p.read_text()))
    if any(x is _UNREADABLE for x in (fx, suite, meta, prove, prove_copy, execution, g, succinct, groth16, jhex, shex,
                                      old_input, old_meta)):
        return
    if _not_objects(problems, {CP_F1_FIXTURE: fx, CP_F1_META: meta, f"{CP_F1_RUN}/prove.json": prove,
                               f"{CP_F1_RUN}/receipts/prove.json": prove_copy, f"{CP_F1_RUN}/exec.json": execution,
                               f"{CP_F1_RUN}/receipts/groth16.json": g, CP_F1_PRE_META: old_meta}):
        return
    for rel, data, d in ((f"{CP_F1_RUN}/receipts/receipt-succinct.bin", succinct, prove),
                         (f"{CP_F1_RUN}/receipts/receipt-groth16.bin", groth16, g)):
        if d.get("receipt_bytes") != len(data):
            problems.append(f"{rel}: byte length {len(data)} is not its metadata's receipt_bytes "
                            f"{d.get('receipt_bytes')}")
        digest = hashlib.sha256(data).hexdigest()
        if d.get("receipt_sha256") != digest:
            problems.append(f"{rel}: sha256 {digest} is not its metadata's receipt_sha256 "
                            f"{d.get('receipt_sha256')}")
    program_digests = _checkpoint_binary_sha256(root, "checkpoint_b_lez040", b, problems)
    for rel, d in ((f"{CP_F1_RUN}/prove.json", prove), (f"{CP_F1_RUN}/receipts/prove.json", prove_copy)):
        if not _is_listed(d.get("program_sha256"), program_digests):
            problems.append(f"{rel}: program_sha256 {d.get('program_sha256')} is not the current checkpoint "
                            "record's checkpoint_b_lez040 binary sha256")
        if d.get("receipt_bytes") != prove.get("receipt_bytes") \
                or d.get("receipt_sha256") != prove.get("receipt_sha256"):
            problems.append(f"{rel}: receipt_bytes or receipt_sha256 is not {CP_F1_RUN}/prove.json's")
    m = re.search(r"CHECKPOINT_B_LEZ040_F1_IMAGE_ID\s*=\s*(0x[0-9a-fA-F]{64})", suite)
    if not m or m.group(1).lower() != b:
        problems.append(f"{CP_F1_SUITE}: CHECKPOINT_B_LEZ040_F1_IMAGE_ID is {m.group(1) if m else 'absent'}, not {b}")
    if fx.get("imageId") != b:
        problems.append(f"{CP_F1_FIXTURE}: imageId {fx.get('imageId')} is not checkpoint_b_lez040's {b}")
    for rel, d in ((f"{CP_F1_RUN}/prove.json", prove), (f"{CP_F1_RUN}/receipts/groth16.json", g)):
        if d.get("image_id") != b:
            problems.append(f"{rel}: image_id {d.get('image_id')} is not checkpoint_b_lez040's {b}")
    # The fixture's journal: 18 words, word 17 its prover; the receipts' journal, digest and seal.
    j1, seal1, prover = unhex(fx.get("journal")), unhex(fx.get("seal")), str(fx.get("prover", ""))
    if j1 is None or len(j1) != 18 * 32:
        problems.append(f"{CP_F1_FIXTURE}: its journal is not 18 words")
        j1 = j1 or b""
    elif j1[17 * 32:17 * 32 + 12] != bytes(12) or j1[-20:] == bytes(20) \
            or not re.fullmatch(r"0x[0-9a-fA-F]{40}", prover) or j1[-20:].hex() != prover[2:].lower():
        problems.append(f"{CP_F1_FIXTURE}: journal word 17 is not its prover {prover!r} (12 zero bytes, then a nonzero "
                        "address)")
    if "0x" + hashlib.sha256(j1).hexdigest() != fx.get("journalSha256"):
        problems.append(f"{CP_F1_FIXTURE}: journalSha256 is not the sha256 of its journal")
    if seal1 is None or len(seal1) != 260 or seal1[:4].hex() != GROTH16_31_SELECTOR:
        problems.append(f"{CP_F1_FIXTURE}: its seal is not 260 bytes behind RISC Zero 3.1's selector "
                        f"0x{GROTH16_31_SELECTOR}")
    if unhex(jhex) != j1:
        problems.append(f"{CP_F1_FIXTURE}: its journal is not {CP_F1_RUN}/receipts/journal.hex")
    if "0x" + str(g.get("journal_sha256")) != fx.get("journalSha256"):
        problems.append(f"{CP_F1_FIXTURE}: journalSha256 is not {CP_F1_RUN}/receipts/groth16.json's journal_sha256")
    if unhex(shex) != seal1:
        problems.append(f"{CP_F1_FIXTURE}: its seal is not {CP_F1_RUN}/receipts/seal.hex")
    # The meta: the pre-F-1 round trip's journal followed by the prover's word; the proven input that input followed
    # by the prover's 20 bytes.
    if str(meta.get("prover", "")).lower() != prover.lower():
        problems.append(f"{CP_F1_META}: prover {meta.get('prover')} is not the fixture's {prover}")
    p20 = unhex(meta.get("prover"))
    old_j = unhex(old_meta.get("journal"))
    mj = unhex(meta.get("journal"))
    if p20 is None or len(p20) != 20 or old_j is None or len(old_j) != 17 * 32 or mj != old_j + bytes(12) + p20:
        problems.append(f"{CP_F1_META}: its journal is not {CP_F1_PRE_META}'s followed by the prover's word")
    if mj != j1:
        problems.append(f"{CP_F1_META}: its journal is not the fixture's (the receipts')")
    if meta.get("journal_sha256") != hashlib.sha256(mj or b"").hexdigest():
        problems.append(f"{CP_F1_META}: journal_sha256 is not the sha256 of its journal")
    if meta.get("pre_f1_journal_sha256") != old_meta.get("journal_sha256"):
        problems.append(f"{CP_F1_META}: pre_f1_journal_sha256 is not {CP_F1_PRE_META}'s journal_sha256")
    if meta.get("pre_f1_input_sha256") != hashlib.sha256(old_input).hexdigest():
        problems.append(f"{CP_F1_META}: pre_f1_input_sha256 is not the sha256 of {CP_F1_PRE_INPUT}")
    new_input = old_input + (p20 or b"")
    if prove.get("input_sha256") != hashlib.sha256(new_input).hexdigest() or meta.get("input_bytes") != len(new_input):
        problems.append(f"{CP_F1_RUN}/prove.json: input_sha256 {str(prove.get('input_sha256'))[:16]}… (or the meta's "
                        f"input_bytes {meta.get('input_bytes')}) is not that of {CP_F1_PRE_INPUT} followed by the "
                        "prover's 20 bytes")
    for rel, d in ((f"{CP_F1_RUN}/prove.json", prove), (f"{CP_F1_RUN}/receipts/prove.json", prove_copy)):
        if d.get("receipt_kind") != "succinct" or d.get("verifies") is not True \
                or d.get("journal_equals_native") is not True:
            problems.append(f"{rel}: receipt_kind, verifies or journal_equals_native does not record a verified, "
                            "journal-equal succinct proof")
    if execution.get("image_id") != b:
        problems.append(f"{CP_F1_RUN}/exec.json: image_id {execution.get('image_id')} is not checkpoint_b_lez040's {b}")
    if execution.get("input_bytes") != len(new_input) or execution.get("journal_bytes") != len(j1) \
            or execution.get("journal_equals_native") is not True:
        problems.append(f"{CP_F1_RUN}/exec.json: input_bytes, journal_bytes or journal_equals_native disagrees with "
                        "the proven input and journal")
    for exec_key, prove_key in (("padded_cycles", "total_cycles"), ("segments", "segments"),
                                ("user_cycles", "user_cycles")):
        if execution.get(exec_key) != prove.get(prove_key):
            problems.append(f"{CP_F1_RUN}/exec.json: {exec_key} is not {CP_F1_RUN}/prove.json's {prove_key}")
    segments = execution.get("segments")
    if not (isinstance(segments, int) and not isinstance(segments, bool) and 0 < segments <= 1 << 16) \
            or execution.get("po2") != [20] * segments:
        problems.append(f"{CP_F1_RUN}/exec.json: po2 is not one power of 20 per recorded segment")
    if g.get("verifies") is not True or g.get("seal_bytes") != len(seal1 or b"") \
            or g.get("selector") != "0x" + GROTH16_31_SELECTOR:
        problems.append(f"{CP_F1_RUN}/receipts/groth16.json: verifies, seal_bytes or selector does not record this "
                        "verified Groth16 seal")
    if (prove_copy.get("image_id"), prove_copy.get("input_sha256")) != (prove.get("image_id"), prove.get("input_sha256")):
        problems.append(f"{CP_F1_RUN}/receipts/prove.json: its image id or input sha256 is not prove.json's")


# The checkpoint journal's words that the input's meta also states (FerrataVault's 17 words, then the prover's).
CP_A_F1_WORDS = {"lezConfigId": 3, "parentState": 6, "newState": 7, "burnCount": 9, "tipId": 13, "tipHash": 14, "n": 15,
                 "t": 16}


def _rule_a_f1_proof(root: Path, a: str, a0: str, b: str, problems: list) -> None:
    """The post-F-1 rule (A) real proof's fixture, suite and record held to each other, to the current checkpoint_lez040
    `a`, and to the input and meta checkpoint-core writes (see CP_A_F1_FIXTURE's comment); the suite's constants for
    the pre-F-1 rule (A) program and the post-F-1 rule (B) program (its refusals) to `a0` and `b`."""
    def read(rel: str, how):
        try:
            return how((root / rel))
        except (OSError, ValueError, RecursionError) as e:
            problems.append(f"{rel}: {type(e).__name__}: {str(e)[:120]}")
            return _UNREADABLE

    def unhex(text) -> bytes | None:
        """`text` as the writers write hex and Foundry's parseJsonBytes reads it ("0x" and lower-case pairs; a file's
        trailing newline aside), else None."""
        text = text.strip() if isinstance(text, str) else ""
        return bytes.fromhex(text[2:]) if re.fullmatch(r"0x(?:[0-9a-f]{2})*", text) else None

    run = CP_A_F1_RUN
    fx = read(CP_A_F1_FIXTURE, lambda p: json.loads(p.read_text()))
    suite = read(CP_A_F1_SUITE, lambda p: p.read_text())
    meta = read(CP_A_F1_META, lambda p: json.loads(p.read_text()))
    data = read(CP_A_F1_INPUT, lambda p: p.read_bytes())
    prove = read(f"{run}/prove.json", lambda p: json.loads(p.read_text()))
    prove_copy = read(f"{run}/receipts/prove.json", lambda p: json.loads(p.read_text()))
    execution = read(f"{run}/exec.json", lambda p: json.loads(p.read_text()))
    g = read(f"{run}/receipts/groth16.json", lambda p: json.loads(p.read_text()))
    succinct = read(f"{run}/receipts/receipt-succinct.bin", lambda p: p.read_bytes())
    groth16 = read(f"{run}/receipts/receipt-groth16.bin", lambda p: p.read_bytes())
    jhex = read(f"{run}/receipts/journal.hex", lambda p: p.read_text())
    shex = read(f"{run}/receipts/seal.hex", lambda p: p.read_text())
    if any(x is _UNREADABLE for x in (fx, suite, meta, data, prove, prove_copy, execution, g, succinct, groth16, jhex,
                                      shex)):
        return
    if _not_objects(problems, {CP_A_F1_FIXTURE: fx, CP_A_F1_META: meta, f"{run}/prove.json": prove,
                               f"{run}/receipts/prove.json": prove_copy, f"{run}/exec.json": execution,
                               f"{run}/receipts/groth16.json": g}):
        return
    # Both binary receipts are the ones their metadata names.
    for rel, blob, d in ((f"{run}/receipts/receipt-succinct.bin", succinct, prove),
                         (f"{run}/receipts/receipt-groth16.bin", groth16, g)):
        if d.get("receipt_bytes") != len(blob):
            problems.append(f"{rel}: byte length {len(blob)} is not its metadata's receipt_bytes {d.get('receipt_bytes')}")
        digest = hashlib.sha256(blob).hexdigest()
        if d.get("receipt_sha256") != digest:
            problems.append(f"{rel}: sha256 {digest} is not its metadata's receipt_sha256 {d.get('receipt_sha256')}")
    # The program: the current checkpoint_lez040, by id and binary.
    program_digests = _checkpoint_binary_sha256(root, "checkpoint_lez040", a, problems)
    for rel, d in ((f"{run}/prove.json", prove), (f"{run}/receipts/prove.json", prove_copy)):
        if d != prove:
            problems.append(f"{rel}: is not {run}/prove.json")
        if not _is_listed(d.get("program_sha256"), program_digests):
            problems.append(f"{rel}: program_sha256 {d.get('program_sha256')} is not the current checkpoint record's "
                            "checkpoint_lez040 binary sha256")
        if d.get("receipt_kind") != "succinct" or d.get("verifies") is not True \
                or d.get("journal_equals_native") is not True:
            problems.append(f"{rel}: receipt_kind, verifies or journal_equals_native does not record a verified, "
                            "journal-equal succinct proof")
    for const, want in (("CHECKPOINT_LEZ040_F1_IMAGE_ID", a), ("CHECKPOINT_LEZ040_PRE_F1_IMAGE_ID", a0),
                        ("CHECKPOINT_B_LEZ040_F1_IMAGE_ID", b)):
        m = re.search(r"\b" + const + r"\s*=\s*(0x[0-9a-fA-F]{64})", suite)
        if not m or m.group(1).lower() != want:
            problems.append(f"{CP_A_F1_SUITE}: {const} is {m.group(1) if m else 'absent'}, not {want}")
    for rel, value in ((CP_A_F1_FIXTURE + ": imageId", fx.get("imageId")),
                       (f"{run}/prove.json: image_id", prove.get("image_id")),
                       (f"{run}/exec.json: image_id", execution.get("image_id")),
                       (f"{run}/receipts/groth16.json: image_id", g.get("image_id"))):
        if value != a:
            problems.append(f"{rel} {value} is not checkpoint_lez040's {a}")
    # The fixture: the meta word for word, plus the proof.
    if set(fx) - set(meta) != CP_A_F1_EXTRA \
            or any(k not in fx or type(fx[k]) is not type(v) or fx[k] != v for k, v in meta.items()):
        problems.append(f"{CP_A_F1_FIXTURE}: is not {CP_A_F1_META} word for word plus {sorted(CP_A_F1_EXTRA)}")
    if (meta.get("kind"), meta.get("guest")) != ("checkpoint-a", "checkpoint_lez040"):
        problems.append(f"{CP_A_F1_META}: kind and guest are not checkpoint-a and checkpoint_lez040")
    # The journal: 18 words, word 17 the prover; the receipts' journal, digest and seal.
    j, seal, prover = unhex(fx.get("journal")), unhex(fx.get("seal")), str(fx.get("prover", ""))
    if j is None or len(j) != 18 * 32:
        problems.append(f"{CP_A_F1_FIXTURE}: its journal is not 18 words")
        j = j or b""
    elif j[17 * 32:17 * 32 + 12] != bytes(12) or j[-20:] == bytes(20) \
            or not re.fullmatch(r"0x[0-9a-fA-F]{40}", prover) or j[-20:].hex() != prover[2:].lower():
        problems.append(f"{CP_A_F1_FIXTURE}: journal word 17 is not its prover {prover!r} (12 zero bytes, then a "
                        "nonzero address)")
    if "0x" + hashlib.sha256(j).hexdigest() != fx.get("journalSha256"):
        problems.append(f"{CP_A_F1_FIXTURE}: journalSha256 is not the sha256 of its journal")
    if len(j) == 18 * 32:
        for key, w in CP_A_F1_WORDS.items():
            word, value = j[32 * w:32 * w + 32], meta.get(key)
            if isinstance(value, bool) or not (isinstance(value, int) and 0 <= value < 1 << 256
                                               and word == value.to_bytes(32, "big")
                                               or isinstance(value, str) and value == "0x" + word.hex()):
                problems.append(f"{CP_A_F1_META}: {key} {value!r} is not the journal's word {w}")
    if seal is None or len(seal) != 260 or seal[:4].hex() != GROTH16_31_SELECTOR:
        problems.append(f"{CP_A_F1_FIXTURE}: its seal is not 260 bytes behind RISC Zero 3.1's selector "
                        f"0x{GROTH16_31_SELECTOR}")
    if unhex(jhex) != j:
        problems.append(f"{CP_A_F1_FIXTURE}: its journal is not {run}/receipts/journal.hex")
    if "0x" + str(g.get("journal_sha256")) != fx.get("journalSha256"):
        problems.append(f"{CP_A_F1_FIXTURE}: journalSha256 is not {run}/receipts/groth16.json's journal_sha256")
    if unhex(shex) != seal:
        problems.append(f"{CP_A_F1_FIXTURE}: its seal is not {run}/receipts/seal.hex")
    if g.get("verifies") is not True or g.get("seal_bytes") != len(seal or b"") \
            or g.get("selector") != "0x" + GROTH16_31_SELECTOR:
        problems.append(f"{run}/receipts/groth16.json: verifies, seal_bytes or selector does not record this verified "
                        "Groth16 seal")
    # The proven input: the rule's input followed by the prover's 20 bytes, the meta's digests of both.
    p20 = unhex(prover) if re.fullmatch(r"0x[0-9a-fA-F]{40}", prover) else None
    input_sha = hashlib.sha256(data).hexdigest()
    if meta.get("inputSha256") != "0x" + input_sha or prove.get("input_sha256") != input_sha:
        problems.append(f"{CP_A_F1_INPUT}: sha256 {input_sha[:16]}… is not the meta's inputSha256 and "
                        f"{run}/prove.json's input_sha256")
    if p20 is None or data[-20:] != p20:
        problems.append(f"{CP_A_F1_INPUT}: does not end with the prover's 20 bytes")
    if meta.get("preF1InputSha256") != "0x" + hashlib.sha256(data[:-20]).hexdigest():
        problems.append(f"{CP_A_F1_META}: preF1InputSha256 is not the sha256 of {CP_A_F1_INPUT} without the prover")
    if len(j) == 18 * 32 and meta.get("preF1JournalSha256") != "0x" + hashlib.sha256(j[:17 * 32]).hexdigest():
        problems.append(f"{CP_A_F1_META}: preF1JournalSha256 is not the sha256 of the journal's first 17 words")
    # The executor's run: this input and journal, and the cycles and segments the proof recorded.
    if execution.get("input_bytes") != len(data) or execution.get("journal_bytes") != len(j) \
            or execution.get("journal_equals_native") is not True:
        problems.append(f"{run}/exec.json: input_bytes, journal_bytes or journal_equals_native disagrees with the "
                        "proven input and journal")
    for exec_key, prove_key in (("padded_cycles", "total_cycles"), ("segments", "segments"),
                                ("user_cycles", "user_cycles")):
        if execution.get(exec_key) != prove.get(prove_key):
            problems.append(f"{run}/exec.json: {exec_key} is not {run}/prove.json's {prove_key}")
    po2 = execution.get("po2")
    if not isinstance(po2, list) or len(po2) != execution.get("segments") \
            or not all(isinstance(x, int) and 0 < x <= 24 for x in po2) \
            or sum(1 << x for x in po2) != execution.get("padded_cycles"):
        problems.append(f"{run}/exec.json: po2 is not one segment size per recorded segment adding up to padded_cycles")


def lez040_checkpoint_pins(ctx):
    root = ctx.root
    problems, lines = [], []
    ids = _checkpoint_record_ids(root, problems)
    old = _checkpoint_record_ids(root, problems, before=ids)
    b, a = ids.get("checkpoint_b_lez040"), ids.get("checkpoint_lez040")
    if not (b and a):
        raise CheckFailed(f"no current checkpoint record under {RECORDS}/ lists checkpoint_b_lez040 and checkpoint_lez040")
    b0, a0 = old.get("checkpoint_b_lez040"), old.get("checkpoint_lez040")
    if not (b0 and a0):
        raise CheckFailed(f"no superseded checkpoint record under {RECORDS}/ lists checkpoint_b_lez040 and "
                          "checkpoint_lez040 (the pre-F-1 programs the four-key proof, its fixture and suite pin)")
    if b0 == b or a0 == a:
        problems.append("the superseded checkpoint record lists the current record's checkpoint ids: nothing superseded")
    # ---- before F-1: the four-key proof, its fixture and suite, the build box ----------------------------------------
    box = {}
    for ln in (root / OTHER_BUILD_CHECKPOINT).read_text().splitlines()[1:]:
        c = ln.split("\t")
        if len(c) == 7 and c[0] == "checkpoint":
            box[c[1]] = c[2]
    for name in ("segment_lez040", "checkpoint_lez040", "checkpoint_b_lez040"):
        if old.get(name) != box.get(name):
            problems.append(f"{OTHER_BUILD_CHECKPOINT}: {name} is {box.get(name)}, the superseded record says "
                            f"{old.get(name)}")
    fx = json.loads((root / CP_FIXTURE).read_text())
    if fx.get("imageId") != b0:
        problems.append(f"{CP_FIXTURE}: imageId {fx.get('imageId')} is not the pre-F-1 checkpoint_b_lez040's {b0}")
    suite = (root / CP_SUITE).read_text()
    m = re.search(r"CHECKPOINT_B_LEZ040_IMAGE_ID\s*=\s*(0x[0-9a-fA-F]{64})", suite)
    if not m or m.group(1).lower() != b0:
        problems.append(f"{CP_SUITE}: CHECKPOINT_B_LEZ040_IMAGE_ID is {m.group(1) if m else 'absent'}, not the pre-F-1 "
                        f"{b0}")
    # The same suite holds the template to the post-F-1 pair (its test of the deployment parameters).
    for const, want in (("CHECKPOINT_B_LEZ040_POST_F1_IMAGE_ID", b), ("CHECKPOINT_LEZ040_POST_F1_IMAGE_ID", a)):
        m = re.search(const + r"\s*=\s*(0x[0-9a-fA-F]{64})", suite)
        if not m or m.group(1).lower() != want:
            problems.append(f"{CP_SUITE}: {const} is {m.group(1) if m else 'absent'}, not the current record's {want}")
    meta = json.loads((root / CP_FIXTURE_INPUT / "cp-lez040-b.json").read_text())
    for key in CP_SHARED:
        if fx.get(key) != meta.get(key):
            problems.append(f"{CP_FIXTURE}: {key} differs from the input's meta ({CP_FIXTURE_INPUT}/cp-lez040-b.json)")
    journal = bytes.fromhex(str(fx.get("journal", "")).removeprefix("0x"))
    if "0x" + hashlib.sha256(journal).hexdigest() != fx.get("journalSha256"):
        problems.append(f"{CP_FIXTURE}: journalSha256 is not the sha256 of its journal")
    data = (root / CP_FIXTURE_INPUT / "cp-lez040-b.input").read_bytes()
    input_sha = hashlib.sha256(data).hexdigest()
    prove = json.loads((root / CP_PROOF / "prove.json").read_text())
    if "0x" + input_sha != meta.get("inputSha256") or input_sha != prove.get("input_sha256"):
        problems.append(f"{CP_FIXTURE_INPUT}/cp-lez040-b.input: sha256 {input_sha} is not the meta's inputSha256 and "
                        f"the proof's input_sha256 ({CP_PROOF}/prove.json)")
    if prove.get("image_id") != b0:
        problems.append(f"{CP_PROOF}/prove.json: proven under {prove.get('image_id')}, not {b0}")
    g = json.loads((root / CP_PROOF / "groth16.json").read_text())
    seal = (root / CP_PROOF / "seal.hex").read_text().strip()
    if g.get("image_id") != b0 or "0x" + str(g.get("journal_sha256")) != fx.get("journalSha256"):
        problems.append(f"{CP_PROOF}/groth16.json: its image id or journal digest is not the fixture's")
    if seal != fx.get("seal"):
        problems.append(f"{CP_FIXTURE}: its seal is not {CP_PROOF}/seal.hex")
    # ---- since F-1: what deploys the v0.4.0 vault, and the post-F-1 proof's fixture and suite --------------------
    effective = _deploy_pins(root, problems)
    for name, want in (("checkpoint_b_lez040", b), ("checkpoint_lez040", a)):
        got = effective.get(name, "absent")
        if got != want:
            problems.append(f"{CP_DEPLOY_CORE}: IDS_31[{name!r}] is {got}, not {want}")
    pre = _pre_f1_pins(root, problems)
    if pre is not None and pre != {"checkpoint_b_lez040": b0, "checkpoint_lez040": a0}:
        problems.append(f"{CP_DEPLOY_CORE}: PRE_F1_LEZ040 is {pre}, not the superseded record's pair "
                        f"(checkpoint_b_lez040 {b0}, checkpoint_lez040 {a0})")
    t = json.loads((root / CP_TEMPLATE).read_text())
    for key, want in (("checkpointImageIdB", b), ("checkpointImageIdA", a)):
        if str(t.get(key, "")).lower() != want:
            problems.append(f"{CP_TEMPLATE}: {key} is {t.get(key)}, not {want}")
    _f1_proof(root, b, problems)
    _rule_a_f1_proof(root, a, a0, b, problems)
    fail_if(problems, "the v0.4.0 checkpoint programs' pins")
    lines.append(f"before F-1: checkpoint_b_lez040 {b0[:18]}… and checkpoint_lez040 {a0[:18]}… (the superseded "
                 f"record, the box's build) are what {CP_SUITE}, the four-key fixture and its proof pin"
                 + (f", and what {CP_DEPLOY_CORE} refuses" if pre is not None else ""))
    lines.append(f"since F-1: checkpoint_b_lez040 {b[:18]}… and checkpoint_lez040 {a[:18]}… (the current record) are "
                 f"what {CP_DEPLOY_CORE}, {CP_TEMPLATE}, {CP_SUITE}'s POST_F1 constants, {CP_F1_SUITE} and the "
                 f"post-F-1 proof ({CP_F1_RUN}/, its fixture {CP_F1_FIXTURE}) pin")
    lines.append(f"the post-F-1 proof: its input is {CP_F1_PRE_INPUT} followed by the prover's 20 bytes, its journal the "
                 "pre-F-1 meta's followed by the prover's word; the fixture's journal, digest and seal are the receipts'")
    lines.append(f"the post-F-1 rule (A) proof ({CP_A_F1_RUN}/, its fixture {CP_A_F1_FIXTURE}, {CP_A_F1_SUITE}): "
                 f"checkpoint_lez040 {a[:18]}… over {CP_A_F1_INPUT} (the rule's input followed by the prover's 20 "
                 "bytes); the fixture is the input's meta plus the receipts' seal, its journal and digest the receipts', "
                 "the meta's fields the journal's words; the suite's three program constants are the records'")
    lines.append(f"the four-key fixture's {len(CP_SHARED)} shared fields are its input's meta's; the input's sha256 is "
                 "the meta's and the proof's; the seal and journal digest are the proof's")
    return lines


# The check as an object of verify's kind, registered in its catalogue (see `PINS`).
PINS_CHECK = register(Check(fn=lez040_checkpoint_pins, **PINS))
