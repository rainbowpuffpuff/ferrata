#!/usr/bin/env python3
"""The built-artifact cache of the CI workflows: what each cached artifact is built from, its key, and the stamp that
ties a restored copy to the inputs of the job that restores it.

A cached artifact is one file (a bundle or a tar archive) that a build step of a job makes and that another run, or
another job of the same run, would make again from the same inputs. GitHub's cache (actions/cache/restore and
actions/cache/save, keyed by `key` below) carries it between runs; the build step uses a restored copy only when its
stamp (FILE.json beside it) names this job's key and the file's SHA-256, and otherwise builds. Every input of the
artifact is in the key: the files and trees of this repository it is built from (their content), the upstream trees
beside the repository (their commit, and that they are unmodified), the toolchains (rustc and cargo as each build
resolves them, RISC Zero's installed toolchains and r0vm), the system (the OS release, the C/C++ compilers, protoc,
the libraries the builds link), the CPU's instruction-set extensions (a build script may compile for what the build
machine has), the environment as the key step sees it (the families of variables cargo, rustc, RISC Zero and the C
toolchain read; what the build scripts export themselves, such as the checked archives' directories or RISC0_HOME,
follows from their content and the facts above), how the workflow builds it (the workflow's and the job's `env:`, the
build steps' run lines and `env:`), and for LEZ's bundle the node release LEZ's own resolver would pick and what the
URLs of the release assets its crates download unchecked serve. scripts/ci/test_artifact_cache.py derives each artifact's inputs from the
build scripts and fails when the key leaves one out.

  python3 -I scripts/ci/artifact_cache.py key NAME             key=<NAME>-<digest> and dir=<tmp/ beside the repository,
                                                               absolute> on stdout (for $GITHUB_OUTPUT); the key in
                                                               KEYS/NAME.key, its inputs in KEYS/NAME.inputs
  python3 -I scripts/ci/artifact_cache.py inputs NAME          the inputs, one per line, as the key hashes them
  python3 -I scripts/ci/artifact_cache.py restore NAME FILE    exit 0 when FILE is a copy restored for this job's key
                                                               (FILE.json names KEYS/NAME.key and FILE's SHA-256);
                                                               exit 1 (build) when it is not, 3 when there is no key
                                                               (outside GitHub's jobs: build, as before)
  python3 -I scripts/ci/artifact_cache.py stamp NAME FILE [--node-metadata META]
                                                               after a build: FILE.json (the key, FILE's SHA-256 and
                                                               size, the run that built it); nothing without a key, and
                                                               nothing when META (LEZ's resolver's metadata.json) shows
                                                               another node than the key names

KEYS is tmp/artifact-keys beside the repository (FERRATA_ARTIFACT_KEYS overrides). The build scripts call `restore`
and `stamp` only when KEYS/NAME.key exists, so a run on the build box or a laptop builds exactly as before.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BESIDE = REPO.parent
# Bumped when what a key covers or the stamp's form changes (every cached artifact is built again).
FORMAT = "1"

# What no build reads in the trees below (run records): left out of the key.
NOT_BUILT = ("cli/results/", "lez/results/")
NOT_BUILT_RE = ()

# Each artifact: the repository paths it is built from (a directory counts whole, but NOT_BUILT), the LEZ trees beside
# the repository, the r0vm versions, whether RISC Zero's homes count and the LEZ tag whose node LEZ's resolver picks.
# Every artifact also counts rustup's toolchains (each installed one, and the default: a build takes the one a
# rust-toolchain.toml of its tree names, and those files are among the inputs), the system and the environment.
# What every cargo build of this tree reads outside the trees it compiles: cargo's configuration and its rustc wrapper
# (.cargo/config.toml: scripts/guest-rustc, which runs scripts/guest-rustc.py), the root manifest and lockfile, the
# checked native archives (scripts/fetch_native.py and its pins), the upstream trees' pins (scripts/fetch-upstream.sh) and
# RISC Zero's (scripts/ci/install-risc0.sh).
BUILD_SCRIPTS = (".cargo", "Cargo.toml", "Cargo.lock", "rustfmt.toml", "scripts/guest-rustc", "scripts/guest-rustc.py",
                 "scripts/fetch_native.py", "scripts/native-deps.json", "scripts/fetch-upstream.sh",
                 "scripts/ci/install-risc0.sh")
# The upstream trees beside the repository (scripts/fetch-upstream.sh fetches each at a pinned commit): every artifact
# counts all of them (the manifests of lez/ name rc1's and rc3's, lez-select.sh swaps in v0.4.0's or v0.4.1's and its
# lockfile patches name both, checkpoint/fidelity names the Logos Blockchain tree), each by its commit and whether it
# is unmodified.
UPSTREAM = ("lez-v0.4.0-rc1", "lez-v0.4.0-rc2", "lez-v0.4.0-rc3", "lez-v0.4.0", "lez-v0.4.1", "logos-blockchain-d480efc6")
ARTIFACTS = {}
for _tag in ("v0.4.0", "v0.4.1"):
    # checkpoint/attestor/zone-bundle.sh TAG DIR: LEZ TAG's sequencer_service (and its standalone build), wallet, the
    # Logos Blockchain node by LEZ's resolver, r0vm 3.1.0, the circuits, LEZ's configuration; DIR/bundle.tar.zst.
    # sequencer.yml's sequencer-zone-v040 and sequencer-roundtrip-v040 (each calling zone-bundle.sh) build v0.4.0's,
    # sequencer-zone-v041 and sequencer-roundtrip-v041 v0.4.1's (its lockfile pins the same unchecked downloads).
    ARTIFACTS[f"lez-{_tag}-bundle"] = {
        "paths": ("checkpoint/attestor/zone-bundle.sh", "checkpoint/attestor/zone-lib.sh", "scripts/fetch-upstream.sh",
                  "scripts/ci/install-risc0.sh", "scripts/native-deps.json"),
        # LEZ's crates download these release assets with no checksum while the bundle builds (it does not use the
        # checked archives): what each URL serves now is an input (DOWNLOADS below).
        "downloads": True,
        "upstream": UPSTREAM,
        "r0vm": ("3.1.0",),
        "risc0": True,  # LEZ ships its programs' ELFs (artifacts/); RISC Zero's homes count all the same
        "node": _tag,
    }
    # cli/v040/ci-roundtrip.sh tools TOOLS with FERRATA_CI_LEZ_TAG=TAG (sequencer-roundtrip-v040: v040-tools;
    # sequencer-roundtrip-v041: v041-tools): the release and rule (B) guests, ferrata-e2e, ci_zone and ci_zone_040 or
    # ci_zone_041, the LEZ programs on TAG (guest-ids.sh in a copy of the tree), crown-driver, TAG's `ferrata`,
    # ferrata-relayer, seqnet-fund and seqnet-txs; packed as tools.tar. Path dependencies reach from cli/, lez/ and
    # monitor/ into bridge/, checkpoint/, crates/ and bench/; docs/image-ids.md names checkpoint_b_lez040.
    ARTIFACTS[f"{_tag.replace('.', '')}-tools"] = {
        "paths": ("bench", "bridge", "checkpoint", "cli", "crates", "lez", "monitor", *BUILD_SCRIPTS,
                  "docs/image-ids.md", "idl/ferrata_attestation.idl.json"),
        "upstream": UPSTREAM,
        "r0vm": ("3.0.5", "3.1.0", "3.2.0"),
        "risc0": True,
        "node": None,
        "downloads": False,
    }
# scripts/ci/sequencer-roundtrip.sh's build stage (sequencer-roundtrip, LEZ v0.4.0-rc1): the tools (the release and rule
# (B) guests, ferrata-e2e, ci_zone, the LEZ guests, crown-driver, the `ferrata` tool and its clients), LEZ rc1's
# standalone sequencer, the circuits, cargo's messages (both check-builds run again after a restore); packed. The vault,
# which the run deploys from vault/out, is built by the same stage either way, so it is no input here.
ARTIFACTS["roundtrip-v0.4.0-rc1-build"] = {
    "paths": ("bench", "bridge", "checkpoint", "cli", "crates", "lez", *BUILD_SCRIPTS, "scripts/ci/sequencer-roundtrip.sh",
              "scripts/ci/sequencer-records.sh", "idl/ferrata_attestation.idl.json"),
    "upstream": UPSTREAM,
    "r0vm": ("3.0.5", "3.1.0", "3.2.0"),
    "risc0": True,
    "node": None,
    "downloads": False,  # its LEZ builds take the checked archives (fetch_native.py env; check-build)
}
# scripts/ci/sequencer-attest.sh's build stage (sequencer-attest, sequencer-attest-v040 and sequencer-attest-v041): the
# guests (lez methods), LEZ TAG's standalone sequencer_service, the live driver, the updater's sequencer backend and
# ferrata-day1, the circuits the Logos crates download, cargo's messages (fetch_native.py check-build runs on them again
# after a restore); packed.
for _tag in ("v0.4.0-rc3", "v0.4.0", "v0.4.1"):
    ARTIFACTS[f"attest-{_tag}-build"] = {
        "paths": ("bench", "bridge", "checkpoint", "crates", "lez", *BUILD_SCRIPTS, "scripts/ci/sequencer-attest.sh",
                  "scripts/ci/sequencer-records.sh"),
        "upstream": UPSTREAM,
        "r0vm": ("3.0.5", "3.1.0", "3.2.0"),
        "risc0": True,
        "node": None,
        "downloads": False,  # the checked archives (fetch_native.py env; check-build)
    }

# The environment the builds read: cargo's and rustc's variables, RISC Zero's, this tree's, the C toolchain's.
ENV_PREFIXES = ("CARGO_", "RUSTC", "RUSTFLAGS", "RUSTDOC", "RUSTUP_TOOLCHAIN", "RISC0_", "FERRATA_", "CC", "CXX", "CFLAGS",
                "CXXFLAGS", "LDFLAGS", "CPPFLAGS", "PKG_CONFIG", "LIBRARY_PATH", "LD_LIBRARY_PATH", "SCCACHE_",
                "ZONE_BUNDLE_", "PROTOC", "BINDGEN_", "LIBCLANG_PATH", "LBC_", "RAPIDSNARK_")
ENV_IGNORED = ("FERRATA_ARTIFACT_KEYS",)
# The system: compilers and tools the builds call, the libraries they link (Debian packages on GitHub's runners).
TOOLS = (("cc", "--version"), ("c++", "--version"), ("clang", "--version"), ("ld", "--version"), ("cmake", "--version"),
         ("protoc", "--version"), ("pkg-config", "--version"), ("zstd", "--version"), ("tar", "--version"),
         ("ldd", "--version"), ("python3", "--version"), ("git", "--version"))
PACKAGES = ("libc6", "libc6-dev", "libstdc++6", "libgcc-s1", "libpcsclite-dev", "libpcsclite1", "protobuf-compiler",
            "libprotobuf-dev", "libssl-dev", "libclang-dev", "zstd", "gcc", "g++", "clang", "cmake", "pkg-config")


def keys_dir() -> Path:
    return Path(os.environ.get("FERRATA_ARTIFACT_KEYS") or BESIDE / "tmp" / "artifact-keys")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list, cwd: Path | None = None, env: dict | None = None) -> str:
    """A command's output (stdout and stderr) and exit status, as one text; a missing program is said so."""
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
    except FileNotFoundError:
        return f"{cmd[0]}: not installed"
    except subprocess.TimeoutExpired:
        raise SystemExit(f"artifact_cache: {' '.join(cmd)} timed out")
    return (p.stdout + p.stderr).strip() + f"\n(exit {p.returncode})"


def not_built(rel: str) -> bool:
    return rel.startswith(NOT_BUILT) or any(r.match(rel) for r in NOT_BUILT_RE)


def tracked(paths: tuple) -> list:
    """(path, mode, digest) of every tracked file under `paths` (but NOT_BUILT), each digest the content in the working
    tree (a file changed since the commit counts as it is now); a path git does not track is refused."""
    out = subprocess.run(["git", "ls-files", "-s", "-z", "--", *paths], cwd=REPO, capture_output=True, check=True).stdout
    entries = []
    for rec in out.split(b"\0"):
        if not rec:
            continue
        meta, rel = rec.decode("utf-8", "surrogateescape").split("\t", 1)
        mode = meta.split()[0]
        if not_built(rel):
            continue
        p = REPO / rel
        if mode == "160000":  # a submodule: its commit
            entries.append((rel, mode, meta.split()[1]))
        elif p.is_symlink():
            entries.append((rel, mode, sha256_bytes(os.readlink(p).encode())))
        elif p.is_file():
            entries.append((rel, mode, sha256_file(p)))
        else:
            entries.append((rel, mode, "deleted"))
    seen = {e[0] for e in entries}
    for path in paths:
        if not any(s == path or s.startswith(path.rstrip("/") + "/") for s in seen) and not not_built(path):
            raise SystemExit(f"artifact_cache: {path} is not a tracked file or directory")
    return sorted(entries)


def upstream_fact(name: str) -> str:
    tree = BESIDE / "upstream" / name
    if not (tree / ".git").exists():
        raise SystemExit(f"artifact_cache: no {name} at {tree} (scripts/fetch-upstream.sh first)")
    head = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "-C", str(tree), "status", "--porcelain", "--untracked-files=all", "--ignored"],
                            capture_output=True, text=True).stdout
    # an index flag that hides a tracked file's edits from status (assume-unchanged: a lowercase tag; skip-worktree: S)
    flags = [ln for ln in subprocess.run(["git", "-C", str(tree), "ls-files", "-v"], capture_output=True,
                                          text=True).stdout.splitlines() if ln[:1].islower() or ln[:1] == "S"]
    status += "".join(f"flag {ln}\n" for ln in flags)
    # A modified tree (the builds refuse a modified LEZ tree; none other is checked) is not described by its status:
    # its key is one no other run has, so nothing is restored for it.
    return f"{head} " + ("clean" if not status else f"modified {os.urandom(16).hex()}")


def rust_fact() -> str:
    """rustup's toolchains: the default, and rustc -vV and cargo -V of each installed one (a build in a tree takes the
    toolchain its rust-toolchain.toml names, an exact version: scripts/ci/test_artifact_cache.py holds that)."""
    env = {k: v for k, v in os.environ.items() if k != "RUSTUP_TOOLCHAIN"}
    listed = subprocess.run(["rustup", "toolchain", "list"], capture_output=True, text=True, env=env, cwd=BESIDE)
    lines = [run(["rustup", "default"], env=env).splitlines()[0]]
    for ln in sorted(listed.stdout.splitlines()):
        tc = ln.split()[0] if ln.strip() else ""
        if tc:
            lines.append(f"toolchain {tc}\n" + run(["rustc", f"+{tc}", "-vV"], env=env) + "\n"
                         + run(["cargo", f"+{tc}", "-V"], env=env))
    return "\n".join(lines)


def risc0_homes() -> list:
    homes = [Path.home() / ".risc0"]
    for h in (os.environ.get("RISC0_HOME_LEZ"), BESIDE / "risc0-home-lez", Path.home() / "risc0-home-lez"):
        if h and Path(h).is_dir() and Path(h).resolve() not in [x.resolve() for x in homes]:
            homes.append(Path(h))
    return homes


def risc0_fact() -> str:
    """RISC Zero's homes: every file and symlink under each installed toolchain and extension (rzup's versioned
    directories), recursively, by its relative path, its mode and the SHA-256 of its content (a symlink's target): the
    guest sysroots' rlibs, the C toolchain's nested compilers and every executable among them."""
    lines = []
    for i, home in enumerate(risc0_homes()):
        for sub in ("toolchains", "extensions"):
            d = home / sub
            if not d.is_dir():
                lines.append(f"home{i}/{sub}: none")
                continue
            for entry in sorted(d.iterdir()):
                lines.append(f"home{i}/{sub}/{entry.name}")
                h = hashlib.sha256()
                for root, dirs, files in os.walk(entry):
                    dirs.sort()
                    for name in sorted(files + [x for x in dirs if os.path.islink(os.path.join(root, x))]):
                        f = Path(root) / name
                        rel = f.relative_to(entry)
                        if f.is_symlink():
                            h.update(f"{rel} -> {os.readlink(f)}\n".encode())
                        elif f.is_file():
                            mode = "x" if os.access(f, os.X_OK) else "-"
                            h.update(f"{rel} {mode} {sha256_file(f)}\n".encode())
                lines.append(f"  {h.hexdigest()}")
    return "\n".join(lines)


def r0vm_fact(version: str) -> str:
    for home in risc0_homes():
        for f in sorted(home.glob(f"extensions/v{version}-cargo-risczero-*/r0vm")):
            if f.is_file():
                return sha256_file(f)
    return "not installed"


def node_fact(tag: str) -> str:
    """The node LEZ's resolver (bedrock/tools/resolve_bedrock_node.py, in the LEZ tree) would take for the revision the
    tree's Cargo.lock pins: the published release asset and its SHA-256 if one matches, else a source build of that
    revision. Its own functions decide, on the releases GitHub lists now (GITHUB_TOKEN, as the build step reads it)."""
    tree = BESIDE / "upstream" / f"lez-{tag}"
    sys.path.insert(0, str(tree / "bedrock" / "tools"))
    try:
        import resolve_bedrock_node as r  # the pinned LEZ tree's code
    finally:
        sys.path.pop(0)
    sources = re.findall(r'^source = "([^"]+)"$', (tree / "Cargo.lock").read_text(encoding="utf-8"), re.M)
    revisions = {rev for s in sources if (rev := r.logos_revision_from_source(s))}
    if len(revisions) != 1:
        raise SystemExit(f"artifact_cache: LEZ {tag}'s Cargo.lock pins {len(revisions)} Logos revisions")
    revision = revisions.pop()
    platform_ = r.target_platform_asset_prefix("host")
    failed = []

    def commit_of(tag: str) -> str:  # the resolver's own lookup; a failure it would skip is noted here
        try:
            return r.release_commit(tag)
        except r.ResolverError:
            failed.append(tag)
            raise

    for attempt in range(3):
        failed.clear()
        try:
            release = r.matching_release(revision, r.published_releases(), commit_of, platform_)
        except r.ResolverError as e:
            failed.append(str(e))
        if not failed:
            break
        time.sleep(10 * (attempt + 1))
    else:
        # The resolver itself would skip what it could not look up and might build from source: the answer is not
        # known, so the key is one no other run has (nothing is restored; the build's own resolution stands).
        return f"{revision} {platform_} unknown ({len(failed)} lookups failed) {os.urandom(16).hex()}"
    if release is None:
        return f"{revision} {platform_} source-build"
    return f"{revision} {platform_} release {release['tag']} {release['asset']} {release['sha256']}"


def downloads_fact() -> str:
    """What the release assets LEZ's crates download at build time (no checksum of theirs) are now: for each archive of
    scripts/native-deps.json (the same URLs: circuits-build v0.5.7 and rust-rapidsnark e91187f8, which the lockfiles
    of LEZ v0.4.0 and v0.4.1 pin; scripts/ci/test_artifact_cache.py holds that), the SHA-256 and size of what its URL serves. A failed
    download gives a key no other run has (nothing is restored)."""
    import urllib.request
    pins = json.loads((REPO / "scripts/native-deps.json").read_text(encoding="utf-8"))
    lines = []
    for a in pins["archives"]:
        got = None
        for attempt in range(3):
            try:
                h, n = hashlib.sha256(), 0
                req = urllib.request.Request(a["url"], headers={"User-Agent": "ferrata-ci-artifact-cache"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    for chunk in iter(lambda: r.read(1 << 20), b""):
                        h.update(chunk)
                        n += len(chunk)
                got = f"{h.hexdigest()} {n}"
                break
            except OSError:
                time.sleep(10 * (attempt + 1))
        lines.append(f"{a['url']} " + (got or f"unknown {os.urandom(16).hex()}"))
    return "\n".join(lines)


def system_fact() -> str:
    lines = []
    try:
        lines.append(Path("/etc/os-release").read_text(encoding="utf-8").strip())
    except OSError:
        lines.append(f"{platform.system()} {platform.release()}")
    lines.append(f"machine {platform.machine()}")
    for tool, flag in TOOLS:
        lines.append(f"$ {tool} {flag}\n" + "\n".join(run([tool, flag]).splitlines()[:2]))
    if shutil.which("dpkg-query"):
        lines.append(run(["dpkg-query", "-W", "-f", "${Package} ${Version} ${Architecture}\\n", *PACKAGES]))
    return "\n".join(lines)


# The instruction-set extensions a build script detects on the build machine and compiles for: of every build script in
# the cargo registry and git checkouts these trees are built from (searched 30 November 2026 for is_x86_feature_detected,
# cpuid, -march=native, target-cpu=native), only blst's does, turning ADX on (__ADX__) when the build machine has it;
# httparse reads the target's features (CARGO_CFG_TARGET_FEATURE), ring chooses at run time. So the key holds ADX, not
# every flag: GitHub's runners differ in others (AVX-512 among them), which split the keys of one run's jobs before.
CPU_FLAGS = ("adx",)


def cpu_fact(text: str | None = None) -> str:
    if text is None:
        try:
            text = Path("/proc/cpuinfo").read_text(encoding="utf-8")
        except OSError:
            return f"{platform.machine()} (no /proc/cpuinfo)"
    m = re.search(r"^flags\s*:\s*(.*)$", text, re.M)
    have = set(m.group(1).split()) if m else set()
    return f"{platform.machine()} " + " ".join(f for f in CPU_FLAGS if f in have)


WORKFLOW = ".github/workflows/sequencer.yml"


def workflow_fact(name: str, text: str | None = None) -> str:
    """How the workflow builds the artifact: the workflow's and the job's `env:` and the build steps between its
    restore and its save (each step's run text, `env:`, working directory and shell), as sequencer.yml writes them.
    Every job that builds it must build it alike (two jobs share one key); a workflow that does not, or that has no
    such steps, is refused. The key step's environment (env_fact) cannot see a step's own `env:` or its run line."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("ferrata_ci_model", Path(__file__).resolve().parent / "ci_model.py")
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    doc = model.load_yaml(text if text is not None else (REPO / WORKFLOW).read_text(encoding="utf-8"))
    found = {}
    for job, jspec in (doc.get("jobs") or {}).items():
        steps = jspec.get("steps") or []
        for i, st in enumerate(steps):
            m = re.fullmatch(r'python3 -I scripts/ci/artifact_cache\.py key (\S+) >> "\$GITHUB_OUTPUT"',
                             str(st.get("run", "")).strip())
            if not m or m.group(1) != name:
                continue
            ident = str(st.get("id", "")).removesuffix("-key")
            restore = [j for j, t in enumerate(steps) if t.get("id") == f"{ident}-cache"]
            save = [j for j, t in enumerate(steps) if str(t.get("uses", "")).startswith("actions/cache/save@")
                    and f"steps.{ident}-key.outputs.key" in str((t.get("with") or {}).get("key", ""))]
            if len(restore) != 1 or len(save) != 1 or not restore[0] < save[0]:
                raise SystemExit(f"artifact_cache: {WORKFLOW}: job {job}: no restore and save around {name}'s build")
            build = [{k: t.get(k) for k in ("run", "env", "working-directory", "shell")}
                     for t in steps[restore[0] + 1:save[0]]]
            if not build or any(b["run"] is None for b in build):
                raise SystemExit(f"artifact_cache: {WORKFLOW}: job {job}: {name}'s build is not run steps alone")
            found[job] = {"workflow env": doc.get("env") or {}, "job env": jspec.get("env") or {},
                          "runs-on": jspec.get("runs-on"), "build": build}
    if not found:
        raise SystemExit(f"artifact_cache: {WORKFLOW} builds no {name}")
    shapes = {json.dumps(v, sort_keys=True) for v in found.values()}
    if len(shapes) != 1:
        raise SystemExit(f"artifact_cache: {WORKFLOW}: jobs {', '.join(sorted(found))} build {name} differently "
                         "(one key needs one build)")
    return shapes.pop()


def env_fact() -> str:
    return "\n".join(f"{k}={v}" for k, v in sorted(os.environ.items())
                     if k.startswith(ENV_PREFIXES) and k not in ENV_IGNORED)


def inputs(name: str) -> list:
    """The artifact's inputs, (kind and name, digest or value), in a fixed order."""
    spec = ARTIFACTS[name]
    out = [("format", FORMAT), ("artifact", name)]
    out += [(f"file {rel} {mode}", digest) for rel, mode, digest in tracked(spec["paths"])]
    out += [(f"upstream {d}", upstream_fact(d)) for d in spec["upstream"]]
    out.append(("rust", rust_fact()))
    out += [(f"r0vm {v}", r0vm_fact(v)) for v in spec["r0vm"]]
    if spec["risc0"]:
        out.append(("risc0 homes", risc0_fact()))
    if spec["node"]:
        out.append((f"node lez-{spec['node']}", node_fact(spec["node"])))
    if spec["downloads"]:
        out.append(("downloads", downloads_fact()))
    out += [("system", system_fact()), ("cpu", cpu_fact()), ("environment", env_fact()),
            ("workflow", workflow_fact(name))]
    return out


def digest(entries: list) -> str:
    h = hashlib.sha256()
    for k, v in entries:
        h.update(json.dumps([k, v]).encode() + b"\n")
    return h.hexdigest()


def cmd_key(name: str) -> int:
    entries = inputs(name)
    key = f"{name}-{digest(entries)}"
    d = keys_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.inputs").write_text("".join(f"{k}\t{json.dumps(v)}\n" for k, v in entries), encoding="utf-8")
    (d / f"{name}.key").write_text(key + "\n", encoding="utf-8")
    files = sum(1 for k, _ in entries if k.startswith("file "))
    print(f"key={key}")
    # Where the build scripts keep the cached files (tmp/ beside the repository), as an absolute path without `..`:
    # actions/cache refuses a path with `.` or `..` in it (it warns and saves nothing).
    print(f"dir={(BESIDE / 'tmp').resolve()}")
    print(f"artifact_cache: {name}: {files} files and {len(entries) - files} other inputs -> {key}", file=sys.stderr)
    # Each kind of input's own digest (and the CPU's extensions in full): two runs whose keys differ show here which
    # kind of input differed. Printing only; the key is the digest above.
    kinds: dict = {}
    for k, v in entries:
        kinds.setdefault(k.split(" ", 1)[0], []).append((k, v))
    for kind, part in kinds.items():
        shown = part[0][1] if kind == "cpu" else digest(part)[:16]
        print(f"artifact_cache: {name}: {kind}: {len(part)} input(s), {shown}", file=sys.stderr)
    return 0


def this_key(name: str) -> str | None:
    f = keys_dir() / f"{name}.key"
    return f.read_text(encoding="utf-8").strip() if f.is_file() else None


def cmd_restore(name: str, file: Path) -> int:
    key = this_key(name)
    if key is None:
        print(f"artifact_cache: {name}: no key in {keys_dir()} (a run outside GitHub's jobs): build", file=sys.stderr)
        return 3
    stamp = Path(str(file) + ".json")
    if not file.is_file() or not stamp.is_file():
        print(f"artifact_cache: {name}: not in the cache for key {key}: build")
        return 1
    try:
        meta = json.loads(stamp.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        meta = None
    why = None
    if not isinstance(meta, dict) or not isinstance(meta.get("key"), str) or not isinstance(meta.get("sha256"), str) \
            or not isinstance(meta.get("bytes"), int) or not isinstance(meta.get("built", {}), dict):
        why = "its stamp is not a stamp this tool writes"
    elif meta["key"] != key:
        why = f"its stamp names key {meta['key']!r}, this job's is {key}"
    elif file.stat().st_size != meta["bytes"] or sha256_file(file) != meta["sha256"]:
        why = "its SHA-256 or size is not the one its stamp names"
    if why:
        print(f"artifact_cache: {name}: the restored copy is not used ({why}): build")
        if os.environ.get("GITHUB_ACTIONS"):
            # GitHub's entry for this key is bad and stays so (entries are immutable, and the save step is skipped
            # after a restore): every run builds until it is deleted (gh cache delete KEY) or the key changes.
            print(f"::warning title=artifact cache::{name}: the cache entry {key} is not a copy this job can use; "
                  f"delete it (gh cache delete {key}) so that a run can save a good one")
        file.unlink()
        stamp.unlink()
        return 1
    b = meta.get("built", {})
    print(f"artifact_cache: {name}: restored for key {key}: {file.name} sha256 {meta['sha256']} ({meta['bytes']} "
          f"bytes), built by run {b.get('run')} (job {b.get('job')}, commit {b.get('commit')}) at {b.get('time')}")
    return 0


def node_agrees(name: str, metadata: Path) -> str | None:
    """Why the node a bundle holds (LEZ's resolver's metadata.json) is not the one its key names, or None."""
    line = next((v for k, v in (ln.split("\t", 1) for ln in
                                (keys_dir() / f"{name}.inputs").read_text(encoding="utf-8").splitlines())
                 if k.startswith("node ")), None)
    if line is None:
        return "the key names no node"
    want = json.loads(line).split()
    try:
        meta = json.loads(metadata.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"no readable {metadata.name}"
    got = [meta.get("resolved_sha"), meta.get("target_platform")]
    got += ["release", meta.get("release_tag"), meta.get("release_asset")] if meta.get("resolution") == "release" \
        else [meta.get("resolution")]
    have = want[:5] if len(want) >= 6 and want[2] == "release" else want[:3]
    return None if got == have else f"the key names {' '.join(have)}, the build resolved {' '.join(map(str, got))}"


def recorded(name: str, kind: str) -> str | None:
    """The value the key step recorded for an input of this kind (KEYS/NAME.inputs), or None."""
    for ln in (keys_dir() / f"{name}.inputs").read_text(encoding="utf-8").splitlines():
        k, _, v = ln.partition("\t")
        if k == kind or k.startswith(kind + " "):
            return json.loads(v)
    return None


def changed_since_key(name: str) -> str | None:
    """Why the inputs read from the network at key time are not what they are now, after the build (the release
    assets LEZ's crates download, the node LEZ's resolver picks), or None. A build that ran between two answers is not
    known to have had the key's: it is not stamped."""
    spec = ARTIFACTS[name]
    if spec.get("downloads") and recorded(name, "downloads") != downloads_fact():
        return "the release assets' URLs serve other bytes now than at the key step"
    if spec.get("node") and recorded(name, "node") != node_fact(spec["node"]):
        return "LEZ's resolver picks another node now than at the key step"
    return None


def cmd_stamp(name: str, file: Path, node_metadata: Path | None = None) -> int:
    key = this_key(name)
    if key is None:
        return 0
    if node_metadata is not None:
        why = node_agrees(name, node_metadata)
        if why:  # unstamped, the copy is never used (cmd_restore wants the stamp)
            print(f"artifact_cache: {name}: not stamped: {why}")
            return 0
    why = changed_since_key(name)
    if why:
        print(f"artifact_cache: {name}: not stamped: {why}")
        return 0
    meta = {"artifact": name, "key": key, "sha256": sha256_file(file), "bytes": file.stat().st_size,
            "built": {"run": os.environ.get("GITHUB_RUN_ID"), "attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
                      "job": os.environ.get("GITHUB_JOB"), "commit": os.environ.get("GITHUB_SHA"),
                      "ref": os.environ.get("GITHUB_REF"),
                      "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}
    Path(str(file) + ".json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"artifact_cache: {name}: built for key {key}: {file.name} sha256 {meta['sha256']} ({meta['bytes']} bytes)")
    if os.environ.get("GITHUB_OUTPUT"):  # the build step's output: its save step saves only a stamped copy
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write("stamped=true\n")
    return 0


def main(argv: list) -> int:
    if len(argv) < 2 or argv[0] not in ("key", "inputs", "restore", "stamp") or argv[1] not in ARTIFACTS \
            or (argv[0] in ("restore", "stamp")) != (len(argv) >= 3) or len(argv) > (5 if argv[0] == "stamp" else 3) \
            or (len(argv) > 3 and argv[3] != "--node-metadata"):
        print(__doc__.split("\n\n")[2] if len(__doc__.split("\n\n")) > 2 else __doc__, file=sys.stderr)
        print(f"artifacts: {', '.join(ARTIFACTS)}", file=sys.stderr)
        return 2
    cmd, name = argv[0], argv[1]
    if cmd == "key":
        return cmd_key(name)
    if cmd == "inputs":
        for k, v in inputs(name):
            print(f"{k}\t{json.dumps(v)}")
        return 0
    if cmd == "stamp":
        return cmd_stamp(name, Path(argv[2]).resolve(), Path(argv[4]) if len(argv) == 5 else None)
    return cmd_restore(name, Path(argv[2]).resolve())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
