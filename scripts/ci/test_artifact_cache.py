#!/usr/bin/env python3
"""scripts/ci/artifact_cache.py: every cached artifact's key covers every input of its build.

For each artifact the workflow caches (sequencer.yml: a key step, actions/cache/restore, the build step, actions/cache/
save), the test reads the build step's script and, through the scripts it calls, everything that build reads: the
repository paths the scripts name, the cargo workspaces they build with every path dependency and guest (followed
through the manifests, the selected LEZ tag's included), the upstream trees those manifests and scripts name, the r0vm
versions, whether RISC Zero's guest toolchains build something, whether LEZ's node resolver runs. Each must be in the
artifact's key (artifact_cache.ARTIFACTS, plus the facts every key holds: rustup's toolchains, the system, the
environment, the workflow's build steps); the test fails naming the input a key leaves out. Mutations (an input
dropped from a key's list) show that it does. Every kind of fact is in every key and a change of any one changes it;
the facts that read the machine (RISC Zero's homes, r0vm, upstream trees, the environment, the workflow's build steps)
are tested on fixtures of their own. The workflow's wiring is held too: the same key, paths and file in the restore and save steps as the
build script restores and stamps, the save only when nothing was restored. And the cache tool itself: a changed
input changes the key, a record does not; a copy is used only under its stamp.

    python3 -I scripts/ci/test_artifact_cache.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


AC = _load("artifact_cache", HERE / "artifact_cache.py")
CM = _load("ci_model", HERE / "ci_model.py")
WORKFLOW = ROOT / ".github/workflows/sequencer.yml"
TRACKED = set(subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
              .stdout.decode("utf-8", "surrogateescape").split("\0")) - {""}
TOPS = sorted({p.split("/", 1)[0] for p in TRACKED if "/" in p})

# The shell variables the build scripts name repository directories by (each script's own definitions: zone-bundle.sh
# HERE/REPO, ci-roundtrip.sh REPO and SRC, a copy of HEAD; sequencer-attest.sh REPO; lez/live/env.sh LIVE_DIR and REPO;
# lez-select.sh and guest-ids.sh lez and repo; cli/v040/build.sh SRC; bash -c '... "$1/lez"' with REPO as $1).
VARS = {"REPO": "", "SRC": "", "repo": "", "1": "", "lez": "lez", "LIVE_DIR": "lez/live"}
# Paths the scripts name that are outputs or the cache's own tool, not inputs of what is built.
NOT_INPUTS = {
    "scripts/ci/artifact_cache.py": "the cache's tool: it computes the key and checks the stamp, it builds nothing",
}
OUTPUT_DIRS = ("e2e/runs/", "lez/target", "bridge/target", "checkpoint/target", "cli/target", ".scratch")


def steps(job: str) -> list:
    doc = CM.load_yaml(WORKFLOW.read_text(encoding="utf-8"))
    return doc["jobs"][job]["steps"]


def cached_builds() -> list:
    """(job, artifact, key step, restore step, build steps, save step) for every artifact the workflow caches."""
    doc = CM.load_yaml(WORKFLOW.read_text(encoding="utf-8"))
    out = []
    for job, spec in doc["jobs"].items():
        st = spec.get("steps") or []
        for i, s in enumerate(st):
            m = re.fullmatch(r'python3 -I scripts/ci/artifact_cache\.py key (\S+) >> "\$GITHUB_OUTPUT"',
                             str(s.get("run", "")).strip())
            if not m:
                continue
            ident = s.get("id", "").removesuffix("-key")
            restore = next(j for j, t in enumerate(st) if t.get("id") == f"{ident}-cache")
            save = next(j for j, t in enumerate(st) if str(t.get("uses", "")).startswith("actions/cache/save@")
                        and f"steps.{ident}-key.outputs.key" in str((t.get("with") or {}).get("key", "")))
            out.append((job, m.group(1), s, st[restore], st[restore + 1:save], st[save]))
    return out


# ---- what a build reads, from its scripts ------------------------------------------------------------------------------

def _code(text: str) -> str:
    """The text without comment lines (shell and Python), Python's docstrings and the shell scripts' messages (the
    double-quoted text of die, say, log and echo: prose, which names paths the build does not read)."""
    text = re.sub(r'(?s)"""(.*?)"""', '""', text)
    text = re.sub(r'\b(die|say|log|echo)\s+"(?:[^"\\]|\\.)*"', r"\1", text)
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def _function(text: str, name: str) -> str:
    m = re.search(rf"(?ms)^{re.escape(name)}\(\) \{{(?: #[^\n]*)?\n(.*?)^\}}\n", text)
    if not m:
        raise AssertionError(f"no function {name}")
    return m.group(1)


def _case(text: str, stage: str) -> str:
    m = re.search(rf"(?ms)^  {re.escape(stage)}\)\n(.*?)^    ;;\n", text)
    if not m:
        raise AssertionError(f"no stage {stage}")
    return m.group(1)


def entry_text(script: str, stage: str | None) -> str:
    """The part of a build step's script that the step runs: a stage of ci-roundtrip.sh, sequencer-attest.sh's build
    stage with the functions it calls and the script's top level, zone-bundle.sh but its add-programs form."""
    text = (ROOT / script).read_text(encoding="utf-8")
    if script == "cli/v040/ci-roundtrip.sh":
        top = text.split('case "$stage" in', 1)[0]
        return top + _case(text, stage)
    if script == "scripts/ci/sequencer-attest.sh":
        assert stage == "build"
        top = re.sub(r"(?ms)^[a-z_]+\(\) \{\n.*?^\}\n", "", text)
        return top + "".join(_function(text, f) for f in ("stage_build", "toolchains", "guest_bin", "guest_ids",
                                                          "run_logged", "restore_selection"))
    if script == "scripts/ci/sequencer-roundtrip.sh":
        assert stage == "build"
        top = re.sub(r"(?ms)^[a-z_]+\(\) \{\n.*?^\}\n", "", text)
        build = _function(text, "stage_build")
        # The vault's build runs before the restore, in both paths: its output (vault/out) is not in the artifact.
        vault = re.search(r'(?m)^  run_logged "vault: libraries and build" .*\n', build)
        assert vault and vault.start() < build.index('restore "$art" "$art_file"'), "the vault's build moved"
        build = build[:vault.start()] + build[vault.end():]
        return top + build + "".join(_function(text, f) for f in ("lez_home", "run_logged"))
    if script == "checkpoint/attestor/zone-bundle.sh":
        return text.split('if [ "${1:-}" = add-programs ]; then', 1)[0] + text.split("\nfi\n", 1)[1]
    raise AssertionError(f"no reader for {script}")


def _named(text: str, script: str) -> set:
    """Repository paths a script's code names: through the variables above, its own directory (HERE, dirname of the
    script), and literal paths under the repository's top-level directories."""
    code = _code(text)
    found = set()
    here = os.path.dirname(script)
    for var, base in list(VARS.items()) + [("HERE", here)]:
        for m in re.finditer(r"\$\{?" + re.escape(var) + r"\}?/([A-Za-z0-9_.][A-Za-z0-9_./-]*)", code):
            found.add(os.path.normpath(os.path.join(base, m.group(1))))
    for m in re.finditer(r"(?<![A-Za-z0-9_./$-])((?:" + "|".join(re.escape(t) for t in TOPS) +
                         r")/[A-Za-z0-9_.][A-Za-z0-9_./-]*)", code):
        found.add(os.path.normpath(m.group(1)))
    for m in re.finditer(r'\$\(dirname "\$(?:\{BASH_SOURCE\[0\]\}|0)"\)/([A-Za-z0-9_.-]+)', code):
        found.add(os.path.normpath(os.path.join(here, m.group(1))))
    out = set()
    for f in found:
        f = f.rstrip(".").rstrip("/")
        while f and f not in TRACKED and not any(t.startswith(f + "/") for t in TRACKED):
            if "/" not in f:  # names nothing tracked (an output, a pattern): its tracked parent counts below
                f = ""
                break
            f = f.rsplit("/", 1)[0]
        if f and f not in TOPS:
            out.add(f)
    return out


def _upstreams(text: str) -> set:
    return {m.group(1) for m in re.finditer(r"upstream/((?:lez|logos-blockchain)-[A-Za-z0-9.-]+?)(?=[/\"'\s:})]|$)",
                                            _code(text), re.M)
            if "$" not in m.group(1) and not m.group(1).endswith("-")}


def _manifest_paths(manifest: Path) -> set:
    """Every `path = ...` a manifest names (dependencies of every kind and target, the workspace's, [patch]), and its
    RISC Zero guests (package.metadata.risc0.methods), as paths relative to the manifest's directory."""
    data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    out = set()

    def walk(v):
        if isinstance(v, dict):
            if isinstance(v.get("path"), str):
                out.add(v["path"])
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    for key in ("dependencies", "dev-dependencies", "build-dependencies", "target", "workspace", "patch",
                "replace"):
        walk(data.get(key, {}))
    for m in (((data.get("package") or {}).get("metadata") or {}).get("risc0") or {}).get("methods", []):
        out.add(m)
    return out


def cargo_closure(roots: set) -> tuple:
    """(repository paths, upstream tree names) a cargo build at each root reads: the root's workspace (its manifest,
    lockfile and members), and every path dependency and guest, recursively, each with the manifest of the workspace
    it inherits from."""
    dirs, ups, seen = set(), set(), set()
    todo = [(ROOT / r, True) for r in roots]
    while todo:
        d, is_root = todo.pop()
        d = Path(os.path.normpath(d))
        rel = os.path.relpath(d, ROOT)
        if rel.startswith(".."):  # beside the repository: an upstream tree, named whether it is fetched here or not
            top = os.path.relpath(d, ROOT.parent / "upstream").split("/")[0]
            if not top.startswith(".."):
                ups.add(top)
            continue
        if not (d / "Cargo.toml").is_file() or (d, is_root) in seen:
            continue
        seen.add((d, is_root))
        dirs.add(rel)
        ws_dir, ws, members, _ = CM._workspace_of(d)
        if ws_dir is not None:
            ws_rel = os.path.relpath(ws_dir, ROOT)
            dirs.add(os.path.normpath(os.path.join(ws_rel, "Cargo.toml")))
            if (ws_dir / "Cargo.lock").is_file():
                dirs.add(os.path.normpath(os.path.join(ws_rel, "Cargo.lock")))
            if is_root:
                todo += [(m, False) for m in members] + [(ws_dir, False)]
        for p in _manifest_paths(d / "Cargo.toml"):
            todo.append((d / p, False))
    return dirs, ups


# ci-roundtrip.sh's bundle stage, exactly: zone-bundle.sh v0.4.0 into DIR, with a number of cargo jobs (which changes
# no output), and the bundle's presence checked. Its build's inputs are zone-bundle.sh's.
BUNDLE_STAGE = ('    DIR="$(realpath -m "${1:?DIR}")"\n'
                '    ZONE_BUNDLE_JOBS="${ZONE_BUNDLE_JOBS:-4}" bash "$REPO/checkpoint/attestor/zone-bundle.sh" "$TAG" "$DIR"\n'
                '    [ -f "$DIR/bundle.tar.zst" ] || die "no $DIR/bundle.tar.zst"\n')


# lez/live/run.sh's stages a build runs, and the functions each calls (the rest of run.sh, build-bedrock's node
# resolver and the run, is not built here): sequencer-attest.sh's build stage runs build-standalone and build-driver.
RUN_SH_STAGES = {"build-standalone": ("build_sequencer", "cargo_in"), "build-driver": ("build_driver", "cargo_in")}


def script_text(path: str, caller: str) -> str:
    """The part of a script the build runs: lez/live/run.sh's stages that the caller names (and its top level), any
    other script whole."""
    text = (ROOT / path).read_text(encoding="utf-8")
    if path != "lez/live/run.sh":
        return text
    stages = set(re.findall(r'lez/live/run\.sh"? (build-[a-z]+)', _code(caller)))
    assert stages and stages <= set(RUN_SH_STAGES), f"run.sh stages {stages}: not read by this test"
    top = re.sub(r"(?ms)^[a-z_]+\(\) \{(?: #[^\n]*)?\n.*?^\}\n", "", text).split('case "${1:-}" in', 1)[0]
    return top + "".join(_function(text, f) for st in sorted(stages) for f in RUN_SH_STAGES[st])


_INCLUDE = re.compile(r'(?:include_str|include_bytes|include)!\s*\(\s*(concat!\s*\(\s*env!\s*\(\s*"CARGO_MANIFEST_DIR"\s*\)'
                      r'\s*,\s*)?"([^"]+)"|#\[path\s*=\s*"([^"]+)"\]', re.S)


def compiled_in(crate_dirs: set) -> set:
    """Files the crates' sources pull in at compile time (include_str!, include_bytes!, include!, #[path]), outside the
    crate's own tree: every .rs file of each crate but its tests/, benches/ and examples/ (what `cargo build` compiles)."""
    out = set()
    for d in sorted(crate_dirs):
        if not (ROOT / d / "Cargo.toml").is_file():
            continue
        for f in sorted(TRACKED):
            if not f.startswith(d + "/") or not f.endswith(".rs"):
                continue
            rest = f[len(d) + 1:]
            if rest.split("/", 1)[0] in ("tests", "benches", "examples") or "/tests/" in "/" + rest:
                continue
            owner = os.path.dirname(f)
            while owner != d and not (ROOT / owner / "Cargo.toml").is_file():
                owner = os.path.dirname(owner)
            if owner != d:  # another crate's file below this one: its own entry covers it
                continue
            for m in _INCLUDE.finditer((ROOT / f).read_text(encoding="utf-8", errors="replace")):
                if m.group(2) is not None:
                    base = d if m.group(1) else os.path.dirname(f)
                    target = os.path.normpath(os.path.join(base, m.group(2).lstrip("/") if m.group(1) else m.group(2)))
                else:
                    target = os.path.normpath(os.path.join(os.path.dirname(f), m.group(3)))
                if not target.startswith(d + "/"):
                    out.add(target)
    return out


def _expand(text: str, values: dict) -> set:
    """`text` with each $var or ${var} replaced by every value the scripts assign to it (none: left out)."""
    m = re.search(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", text)
    if not m:
        return {text}
    return {x for v in values.get(m.group(1), ()) for x in _expand(text[:m.start()] + v + text[m.end():], values)}


def build_inputs(script: str, stage: str | None, tag: str) -> dict:
    """What the build a step runs reads: repository paths, cargo roots, upstream trees, r0vm versions, guests built
    (RISC Zero's homes), the node resolver; read from the scripts, followed into the scripts they run, with the
    build's LEZ tag in place of the variables that hold it."""
    if (script, stage) == ("cli/v040/ci-roundtrip.sh", "bundle"):
        assert _case((ROOT / script).read_text(encoding="utf-8"), "bundle") == BUNDLE_STAGE, "the bundle stage changed"
        return build_inputs("checkpoint/attestor/zone-bundle.sh", None, tag)
    text = entry_text(script, stage)
    seen, texts, paths = {script}, [(script, text)], set()
    i = 0
    while i < len(texts):
        name, body = texts[i]
        i += 1
        for p in _named(body, name):
            paths.add(p)
            if p.endswith((".sh", ".py")) and p not in seen and p in TRACKED and p not in NOT_INPUTS:
                seen.add(p)
                texts.append((p, script_text(p, text)))
            if p == "lez/live/run.sh" and "lez/live/env.sh" not in seen:  # it sources env.sh by LIVE_DIR
                seen.add("lez/live/env.sh")
                texts.append(("lez/live/env.sh", (ROOT / "lez/live/env.sh").read_text(encoding="utf-8")))
    allcode = "\n".join(_code(b) for _, b in texts)
    roots = {p for p in paths if (ROOT / p / "Cargo.toml").is_file()}
    roots |= {os.path.dirname(p) for p in paths if p.endswith("/Cargo.toml")}  # a manifest a script names or edits
    # a cargo call in a directory the scripts reach by `cd`, with the values the scripts assign to a variable in it
    # (cli/v040/build.sh: dir=cli, or dir=monitor/attest; then cd "$SRC/$dir"): lez/ for the guests, and the like
    values: dict = {}
    for m in re.finditer(r"(?:^|[\s;(])([A-Za-z_][A-Za-z0-9_]*)=([A-Za-z0-9_][A-Za-z0-9_./-]*)(?=[\s;)]|$)", allcode, re.M):
        values.setdefault(m.group(1), set()).add(m.group(2))
    for m in re.finditer(r'cd "\$(?:\{?(?:REPO|SRC|1|repo)\}?)/([A-Za-z0-9_./${}-]+)"', allcode):
        for target in _expand(m.group(1), values):
            if (ROOT / target / "Cargo.toml").is_file():
                roots.add(target)
    if re.search(r'cd "\$lez"|\(cd lez &&|cd "\$1/lez"', allcode):
        roots.add("lez")
    dirs, ups = cargo_closure(roots)
    dirs |= compiled_in({p for p in dirs if not p.endswith(("Cargo.toml", "Cargo.lock"))})
    # Every cargo build inside this tree reads .cargo/config.toml, whose rustc wrapper runs scripts/guest-rustc (and it
    # guest-rustc.py, by its own directory). LEZ's own trees, beside the repository, are outside that configuration.
    if roots:
        paths.add(".cargo/config.toml")
        wrapper = tomllib.loads((ROOT / ".cargo/config.toml").read_text(encoding="utf-8"))["build"]["rustc-wrapper"]
        paths.add(wrapper)
        paths |= _named((ROOT / wrapper).read_text(encoding="utf-8"), wrapper)
    ups |= {u for _, b in texts for u in _upstreams(re.sub(r"\$\{?(?:LEZ_)?TAG\}?\b", tag, b))}
    # lez-select.sh points lez/'s manifests at the selected tag's tree; its patches name the trees they swap in
    for _, b in texts:
        if "lez-select.sh" in b:
            for f in [ROOT / "lez/scripts/lez-select.sh", *sorted((ROOT / "lez/lockfiles").glob("*.patch"))]:
                ups |= _upstreams(f.read_text(encoding="utf-8"))
    for tag in re.findall(r"lez-select\.sh\"? (v0\.4\.0(?:-rc\d)?)\b", allcode):
        ups.add(f"lez-{tag}")
    r0vm = set(re.findall(r"r0vm[^\n]{0,40}?\b(3\.\d+\.\d+)\b", allcode))
    if "zl_r0vm_version" in allcode:  # zone-bundle.sh: the r0vm of its tag
        r0vm.add(subprocess.run(["bash", "-c", f'. checkpoint/attestor/zone-lib.sh; zl_r0vm_version {tag}'], cwd=ROOT,
                                capture_output=True, text=True, check=True).stdout.strip())
    guests = bool(re.search(r"-p methods\b|guest-ids\.sh|methods-lez-0-4-0|RISC0_HOME", allcode))
    node = "resolve_bedrock_node.py" in allcode
    return {"paths": paths | dirs, "upstream": ups, "r0vm": r0vm, "risc0": guests, "node": node, "scripts": seen}


def covered(spec: dict, path: str) -> bool:
    if path in NOT_INPUTS or any(path == d.rstrip("/") or path.startswith(d.rstrip("/") + "/") for d in OUTPUT_DIRS):
        return True
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in spec["paths"]) or AC.not_built(path)


def missing(spec: dict, need: dict, tag: str | None) -> list:
    """What `need` (build_inputs) holds that the key of `spec` does not."""
    out = [f"path {p}" for p in sorted(need["paths"]) if not covered(spec, p)]
    out += [f"upstream {u}" for u in sorted(need["upstream"]) if u not in spec["upstream"]]
    out += [f"r0vm {v}" for v in sorted(need["r0vm"]) if v not in spec["r0vm"]]
    if need["risc0"] and not spec["risc0"]:
        out.append("RISC Zero's homes (the build compiles guests)")
    if need["node"] and spec["node"] != tag:
        out.append(f"the node LEZ {tag}'s resolver picks")
    return out


def step_script(run: str) -> tuple:
    """(script, stage, LEZ tag) of a build step's run text."""
    m = re.search(r"(checkpoint/attestor/zone-bundle\.sh) (v[0-9.a-z-]+)", run)
    if m:
        return m.group(1), None, m.group(2)
    m = re.search(r"(cli/v040/ci-roundtrip\.sh) (tools|bundle)", run)
    if m:  # the tag is the job's FERRATA_CI_LEZ_TAG (ci-roundtrip.sh's default v0.4.0)
        return m.group(1), m.group(2), None
    m = re.search(r"(scripts/ci/sequencer-attest\.sh) \S+ (build)", run)
    if m:
        return m.group(1), m.group(2), None
    m = re.search(r"(scripts/ci/sequencer-roundtrip\.sh) \S+ (build)", run)
    if m:  # its build is LEZ v0.4.0-rc1's (sequencer-roundtrip.sh's default tag; the job sets no other)
        return m.group(1), m.group(2), "v0.4.0-rc1"
    raise AssertionError(f"no build script in {run!r}")


class Coverage(unittest.TestCase):
    """Every input the build scripts show is in the key of the artifact they build."""

    def test_every_cached_build_is_found(self):
        got = sorted((j, a) for j, a, *_ in cached_builds())
        self.assertEqual(got, sorted([
            ("sequencer-attest", "attest-v0.4.0-rc3-build"), ("sequencer-attest-v040", "attest-v0.4.0-build"),
            ("sequencer-zone-v040", "lez-v0.4.0-bundle"), ("sequencer-roundtrip-v040", "v040-tools"),
            ("sequencer-roundtrip-v040", "lez-v0.4.0-bundle"), ("sequencer-roundtrip", "roundtrip-v0.4.0-rc1-build"),
            ("sequencer-attest-v041", "attest-v0.4.1-build"), ("sequencer-zone-v041", "lez-v0.4.1-bundle"),
            ("sequencer-roundtrip-v041", "v041-tools"), ("sequencer-roundtrip-v041", "lez-v0.4.1-bundle")]))
        self.assertNotIn("FERRATA_CI_LEZ_TAG", CM.jobs(ROOT)["sequencer-roundtrip"].env)
        self.assertEqual(set(AC.ARTIFACTS), {a for _, a, *_ in cached_builds()})

    def _need(self, job, art, build):
        runs = [s["run"] for s in build if "run" in s]
        self.assertEqual(len(runs), 1, f"{job} {art}: one build step between the restore and the save")
        script, stage, tag = step_script(runs[0])
        if tag is None and script == "cli/v040/ci-roundtrip.sh":  # the job's FERRATA_CI_LEZ_TAG, its default v0.4.0
            tag = CM.jobs(ROOT)[job].env.get("FERRATA_CI_LEZ_TAG", "v0.4.0")
            if stage == "tools":
                self.assertEqual(art, f"{tag.replace('.', '')}-tools")
        elif tag is None:  # the attest jobs: the tag is the job's FERRATA_CI_LEZ_TAG (sequencer-attest.sh's default rc3)
            env = CM.jobs(ROOT)[job].env
            tag = env.get("FERRATA_CI_LEZ_TAG", "v0.4.0-rc3")
            self.assertEqual(art, f"attest-{tag}-build")
        elif script == "checkpoint/attestor/zone-bundle.sh":
            self.assertEqual(art, f"lez-{tag}-bundle")
        return build_inputs(script, stage, tag), tag

    def test_each_key_covers_its_builds_inputs(self):
        for job, art, *_rest in cached_builds():
            build = _rest[2]
            with self.subTest(job=job, artifact=art):
                need, tag = self._need(job, art, build)
                self.assertEqual(missing(AC.ARTIFACTS[art], need, tag), [], f"{job}: the key of {art} leaves out")

    def test_the_inputs_found_are_the_expected_ones(self):
        """The reader finds what is known to be read (so a reader that finds nothing cannot pass): ci_zone's Logos
        Blockchain tree, the image ids' table, the guests' msg crates' rc3 tree, the CLI's lockfile, LEZ's resolver."""
        found = {a: self._need(j, a, r[2])[0] for j, a, *r in cached_builds()}
        tools, bundle, attest = found["v040-tools"], found["lez-v0.4.0-bundle"], found["attest-v0.4.0-build"]
        for p in ("docs/image-ids.md", "idl/ferrata_attestation.idl.json", "checkpoint/fidelity",
                  "checkpoint/fidelity-lez-0-4-0", "lez/crown/driver",
                  "cli/v040/build.sh", "monitor/attest", "lez/scripts/guest-ids.sh", "scripts/fetch_native.py",
                  "bench", "crates", "bridge"):
            self.assertTrue(any(x == p or x.startswith(p + "/") for x in tools["paths"]), p)
        self.assertTrue({"logos-blockchain-d480efc6", "lez-v0.4.0-rc3", "lez-v0.4.0", "lez-v0.4.0-rc1"}
                        <= tools["upstream"], tools["upstream"])
        self.assertTrue(tools["risc0"] and attest["risc0"] and bundle["node"])
        self.assertIn("checkpoint/attestor/zone-lib.sh", bundle["paths"])
        self.assertEqual(bundle["r0vm"], {"3.1.0"})
        for p in ("lez/live/run.sh", "lez/live/env.sh", "lez/updater/sequencer", "lez/live/driver",
                  "lez/scripts/lez-select.sh", "scripts/ci/sequencer-records.sh"):
            self.assertTrue(any(x == p or x.startswith(p + "/") for x in attest["paths"]), p)
        # LEZ v0.4.1's (2 December 2026): its own tree, its zone-reading tool's crate, its node and r0vm
        tools1, bundle1, attest1 = found["v041-tools"], found["lez-v0.4.1-bundle"], found["attest-v0.4.1-build"]
        self.assertTrue(any(x.startswith("checkpoint/fidelity-lez-0-4-1/") for x in tools1["paths"]))
        self.assertTrue({"lez-v0.4.1", "lez-v0.4.0", "logos-blockchain-d480efc6"} <= tools1["upstream"], tools1["upstream"])
        self.assertIn("lez-v0.4.1", attest1["upstream"])
        self.assertTrue(bundle1["node"] and bundle1["r0vm"] == {"3.1.0"} and "lez-v0.4.1" in bundle1["upstream"])

    def test_a_key_without_an_input_fails(self):
        """Mutations: each input taken out of a key's list is reported."""
        found = {a: self._need(j, a, r[2]) for j, a, *r in cached_builds()}
        cases = [("v040-tools", "paths", "docs/image-ids.md"), ("v040-tools", "paths", "monitor"),
                 ("v040-tools", "paths", "scripts/guest-rustc.py"), ("v040-tools", "upstream", "logos-blockchain-d480efc6"),
                 ("lez-v0.4.0-bundle", "paths", "checkpoint/attestor/zone-lib.sh"),
                 ("lez-v0.4.0-bundle", "upstream", "lez-v0.4.0"), ("lez-v0.4.0-bundle", "r0vm", "3.1.0"),
                 ("attest-v0.4.0-build", "paths", "bench"), ("attest-v0.4.0-build", "paths", "scripts/ci/sequencer-records.sh"),
                 ("attest-v0.4.0-rc3-build", "upstream", "lez-v0.4.0-rc3"), ("attest-v0.4.0-rc3-build", "paths", "lez"),
                 ("roundtrip-v0.4.0-rc1-build", "paths", "cli"), ("roundtrip-v0.4.0-rc1-build", "upstream", "logos-blockchain-d480efc6"),
                 ("roundtrip-v0.4.0-rc1-build", "paths", "scripts/ci/sequencer-roundtrip.sh"),
                 ("v040-tools", "paths", "idl/ferrata_attestation.idl.json"),
                 ("roundtrip-v0.4.0-rc1-build", "paths", "idl/ferrata_attestation.idl.json"),
                 ("v041-tools", "upstream", "lez-v0.4.1"), ("v041-tools", "paths", "checkpoint"),
                 ("lez-v0.4.1-bundle", "upstream", "lez-v0.4.1"), ("attest-v0.4.1-build", "upstream", "lez-v0.4.1")]
        for art, field, value in cases:
            with self.subTest(artifact=art, drop=value):
                spec = dict(AC.ARTIFACTS[art])
                spec[field] = tuple(v for v in spec[field] if v != value)
                need, tag = found[art]
                self.assertTrue(missing(spec, need, tag), f"{art} without {value} still passes")
        for art, field, value in (("v040-tools", "risc0", False), ("lez-v0.4.0-bundle", "node", None)):
            with self.subTest(artifact=art, field=field):
                need, tag = found[art]
                self.assertTrue(missing(dict(AC.ARTIFACTS[art], **{field: value}), need, tag))

    def test_the_bundles_downloads_are_the_pinned_archives_urls(self):
        """LEZ v0.4.0's crates download, unchecked, the release assets of circuits-build v0.5.7 (ebf7ddf5) and
        rust-rapidsnark e91187f8: the same as scripts/native-deps.json's archives (whose URLs the bundle's key reads).
        Its lockfile is read when the tree is fetched (the job that builds the bundle has it)."""
        pins = json.loads((ROOT / "scripts/native-deps.json").read_text(encoding="utf-8"))
        used = " ".join(a["used_by"] for a in pins["archives"])
        self.assertIn("logos-blockchain-circuits-build v0.5.7 (ebf7ddf5", used)
        self.assertIn("logos-blockchain-rust-rapidsnark e91187f8", used)
        for tag in ("v0.4.0", "v0.4.1"):  # LEZ v0.4.1's lockfile pins the same two (its bundle's key reads the same URLs)
            with self.subTest(tag=tag):
                self.assertTrue(AC.ARTIFACTS[f"lez-{tag}-bundle"]["downloads"])
                lock = ROOT.parent / f"upstream/lez-{tag}/Cargo.lock"
                if not lock.is_file():
                    self.skipTest(f"LEZ {tag} is not beside the repository (scripts/fetch-upstream.sh)")
                text = lock.read_text(encoding="utf-8")
                self.assertIn('name = "logos-blockchain-circuits-build"\nversion = "0.5.7"\nsource = "git+https://github.com/'
                              'logos-blockchain/logos-blockchain-circuits.git?tag=v0.5.7#ebf7ddf5', text)
                self.assertIn("logos-blockchain-rust-rapidsnark.git?rev=e91187f8", text)

    def test_toolchain_files_pin_exact_versions(self):
        """A build takes the toolchain its tree's rust-toolchain.toml names: an exact version (the key holds rustup's
        installed toolchains, so a channel that moves, like `stable`, would not be pinned by it)."""
        spec_paths = {p for s in AC.ARTIFACTS.values() for p in s["paths"]}
        for f in sorted(TRACKED):
            if os.path.basename(f) in ("rust-toolchain", "rust-toolchain.toml") and any(
                    f == p or f.startswith(p + "/") for p in spec_paths):
                with self.subTest(file=f):
                    text = (ROOT / f).read_text(encoding="utf-8")
                    ch = re.search(r'channel\s*=\s*"([^"]+)"', text)
                    self.assertTrue(ch and re.fullmatch(r"\d+\.\d+\.\d+|nightly-\d{4}-\d\d-\d\d", ch.group(1)), text)
        for f in ("cli/v040/ci-roundtrip.sh", "scripts/ci/sequencer-attest.sh"):
            for tc in re.findall(r"cargo \+(\S+)", _code((ROOT / f).read_text(encoding="utf-8"))):
                self.assertRegex(tc, r"^\d+\.\d+\.\d+$", f)


class Wiring(unittest.TestCase):
    """The workflow's steps around each cached build."""

    def test_restore_and_save_agree_with_the_build_script(self):
        files = {"lez-v0.4.0-bundle": "zone-v040/bundle.tar.zst", "v040-tools": "artifact-v040-tools.tar",
                 "lez-v0.4.1-bundle": "zone-v041/bundle.tar.zst", "v041-tools": "artifact-v041-tools.tar",
                 "attest-v0.4.1-build": "artifact-attest-v0.4.1-build.tar",
                 "attest-v0.4.0-build": "artifact-attest-v0.4.0-build.tar",
                 "attest-v0.4.0-rc3-build": "artifact-attest-v0.4.0-rc3-build.tar",
                 "roundtrip-v0.4.0-rc1-build": "artifact-roundtrip-v0.4.0-rc1-build.tar"}
        for job, art, key, restore, build, save in cached_builds():
            with self.subTest(job=job, artifact=art):
                ident = key["id"].removesuffix("-key")
                self.assertTrue(restore["uses"].startswith("actions/cache/restore@"))
                self.assertEqual(restore["with"]["key"], f"${{{{ steps.{ident}-key.outputs.key }}}}")
                self.assertEqual(save["with"]["key"], restore["with"]["key"])
                self.assertEqual(save["with"]["path"], restore["with"]["path"])
                # saved only when nothing was restored and the build stamped what it built
                self.assertEqual(str(save.get("if")), f"steps.{ident}-cache.outputs.cache-hit != 'true' && "
                                                      f"steps.{ident}-build.outputs.stamped == 'true'")
                self.assertEqual([b.get("id") for b in build], [f"{ident}-build"])
                f = files[art]
                # an absolute directory from the key step: actions/cache refuses a path with `.` or `..` (it warns,
                # "Cache save failed.", and the step still succeeds: run 46443596165 saved nothing that way)
                paths = [ln.strip() for ln in restore["with"]["path"].strip().splitlines()]
                self.assertEqual(paths, [f"${{{{ steps.{ident}-key.outputs.dir }}}}/{f}",
                                         f"${{{{ steps.{ident}-key.outputs.dir }}}}/{f}.json"])
                self.assertFalse(any(re.search(r"(^|/)\.\.?(/|$)", p) for p in paths), paths)
                self.assertNotIn("restore-keys", restore["with"])  # an exact key only
                self.assertEqual(restore["uses"].split("@")[1], save["uses"].split("@")[1])
                if art in ("lez-v0.4.0-bundle", "lez-v0.4.1-bundle"):
                    self.assertIn("GITHUB_TOKEN", key.get("env") or {})  # the resolver's lookup, as the build's

    def test_the_build_scripts_restore_and_stamp_that_file(self):
        z = (ROOT / "checkpoint/attestor/zone-bundle.sh").read_text(encoding="utf-8")
        self.assertIn('restore "$ART" "$OUT/bundle.tar.zst"', z)
        self.assertIn('stamp "$ART" "$OUT/bundle.tar.zst" --node-metadata "$OUT/node-resolved/metadata.json"', z)
        self.assertIn('ART="lez-$TAG-bundle"', z)
        r = (ROOT / "cli/v040/ci-roundtrip.sh").read_text(encoding="utf-8")
        self.assertIn('ART_FILE="$(dirname "$TOOLS")/artifact-$ART.tar"', r)
        self.assertIn("ART=v040-tools ;;", r)
        self.assertIn("ART=v041-tools ;;", r)
        rt = (ROOT / "scripts/ci/sequencer-roundtrip.sh").read_text(encoding="utf-8")
        self.assertIn('art_file="$BESIDE/tmp/artifact-roundtrip-$LEZ_TAG-build.tar"', rt)
        restored = rt.split('restore "$art" "$art_file"', 1)[1].split("return 0", 1)[0]
        self.assertEqual(restored.count('fetch_native.py" check-build'), 2)  # both checks run on a restored build
        for script, art in (("checkpoint/attestor/zone-bundle.sh", '"$ART"'), ("cli/v040/ci-roundtrip.sh", '"$ART"'),
                            ("scripts/ci/sequencer-attest.sh", '"$art"'), ("scripts/ci/sequencer-roundtrip.sh", '"$art"')):
            with self.subTest(script=script):  # each build path stamps what it built (an unstamped copy is never used)
                self.assertRegex(_code((ROOT / script).read_text(encoding="utf-8")),
                                 r'artifact_cache\.py" stamp ' + re.escape(art))
        a = (ROOT / "scripts/ci/sequencer-attest.sh").read_text(encoding="utf-8")
        self.assertIn('art_file="$BESIDE/tmp/artifact-attest-$LEZ_TAG-build.tar"', a)
        # the native-code check runs on a restored build too
        restored = a.split('restore "$art" "$art_file"', 1)[1].split("return 0", 1)[0]
        self.assertIn("fetch_native.py\" check-build \"$messages\"", restored)
        self.assertIn("guest_ids", restored)

    def test_the_roundtrip_job_keys_the_bundle_before_its_tools(self):
        """Each round trip job's bundle key is taken before the tools' build changes anything on the runner, as the zone
        job's of its tag is before its build: both jobs then hold the same inputs and share the bundle."""
        for job in ("sequencer-roundtrip-v040", "sequencer-roundtrip-v041"):
            with self.subTest(job=job):
                ids = [s.get("id") or s.get("name") for s in steps(job)]
                self.assertLess(ids.index("bundle-key"), ids.index("tools-cache"))
                self.assertLess(ids.index("tools-key"), ids.index("tools-cache"))


class Tool(unittest.TestCase):
    """artifact_cache.py on a small repository of its own."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / ".scratch" if (ROOT / ".scratch").is_dir() else None)
        d = Path(self.tmp.name)
        self.repo = d / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "src/a.rs").write_text("fn a() {}\n")
        (self.repo / "src/b.rs").write_text("fn b() {}\n")
        (self.repo / "lez/results").mkdir(parents=True)
        (self.repo / "lez/results/run.txt").write_text("a record\n")
        (self.repo / "lez/lib.rs").write_text("x\n")
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        self.old = (AC.REPO, AC.BESIDE)
        AC.REPO, AC.BESIDE = self.repo, d
        os.environ["FERRATA_ARTIFACT_KEYS"] = str(d / "keys")

    def tearDown(self):
        AC.REPO, AC.BESIDE = self.old
        os.environ.pop("FERRATA_ARTIFACT_KEYS", None)
        self.tmp.cleanup()

    def test_a_changed_file_changes_the_key_a_record_or_untracked_file_does_not(self):
        base = AC.digest([("f", e) for e in AC.tracked(("src", "lez"))])
        (self.repo / "src/a.rs").write_text("fn a() { 1 }\n")
        changed = AC.digest([("f", e) for e in AC.tracked(("src", "lez"))])
        self.assertNotEqual(base, changed)
        (self.repo / "lez/results/run.txt").write_text("another record\n")
        (self.repo / "src/untracked.rs").write_text("not in git\n")
        self.assertEqual(changed, AC.digest([("f", e) for e in AC.tracked(("src", "lez"))]))
        os.chmod(self.repo / "src/b.rs", 0o755)  # the mode git records is in the key
        subprocess.run(["git", "-C", str(self.repo), "add", "src/b.rs"], check=True)
        self.assertNotEqual(changed, AC.digest([("f", e) for e in AC.tracked(("src", "lez"))]))
        with self.assertRaises(SystemExit):
            AC.tracked(("nothing-here",))

    def test_the_environment_counts_what_builds_read(self):
        os.environ["CARGO_PROFILE_RELEASE_LTO"] = "true"
        os.environ["GITHUB_TOKEN"] = "x"
        try:
            env = AC.env_fact()
            self.assertIn("CARGO_PROFILE_RELEASE_LTO=true", env)
            self.assertNotIn("GITHUB_TOKEN", env)
            self.assertNotIn("FERRATA_ARTIFACT_KEYS", env)
        finally:
            os.environ.pop("CARGO_PROFILE_RELEASE_LTO")
            os.environ.pop("GITHUB_TOKEN")

    def test_a_copy_is_used_only_under_its_stamp(self):
        keys = Path(os.environ["FERRATA_ARTIFACT_KEYS"])
        keys.mkdir()
        f = Path(self.tmp.name) / "a.tar"
        f.write_bytes(b"built")
        name = "v040-tools"
        self.assertEqual(AC.cmd_restore(name, f), 3)  # no key: build
        (keys / f"{name}.key").write_text("v040-tools-1\n")
        self.assertEqual(AC.cmd_restore(name, f), 1)  # no stamp
        f.write_bytes(b"built")
        AC.cmd_stamp(name, f)
        self.assertEqual(AC.cmd_restore(name, f), 0)
        f.write_bytes(b"other")
        self.assertEqual(AC.cmd_restore(name, f), 1)  # its SHA-256 is not the stamp's
        self.assertFalse(f.exists())
        f.write_bytes(b"built")
        AC.cmd_stamp(name, f)
        (keys / f"{name}.key").write_text("v040-tools-2\n")
        self.assertEqual(AC.cmd_restore(name, f), 1)  # another key

    def test_the_bundle_is_stamped_only_with_the_node_its_key_names(self):
        keys = Path(os.environ["FERRATA_ARTIFACT_KEYS"])
        keys.mkdir()
        name = "lez-v0.4.0-bundle"
        (keys / f"{name}.key").write_text("k\n")
        meta = Path(self.tmp.name) / "metadata.json"
        f = Path(self.tmp.name) / "bundle.tar.zst"
        f.write_bytes(b"b")
        rev = "32eda982664b717d786d002bd301ee0dc7282454"
        for fact, resolved, stamped in (
                (f"{rev} linux-x86_64 source-build", {"resolution": "source-build"}, True),
                (f"{rev} linux-x86_64 release 0.4.0-rc.2 node.tar.gz {'0' * 64}",
                 {"resolution": "release", "release_tag": "0.4.0-rc.2", "release_asset": "node.tar.gz"}, True),
                (f"{rev} linux-x86_64 release 0.4.0-rc.2 node.tar.gz {'0' * 64}", {"resolution": "source-build"}, False),
                (f"{rev} linux-x86_64 unknown (1 lookups failed) ab", {"resolution": "source-build"}, False)):
            with self.subTest(fact=fact[41:80], resolved=resolved):
                (keys / f"{name}.inputs").write_text(f"node lez-v0.4.0\t{json.dumps(fact)}\n"
                                                     f"downloads\t{json.dumps('d')}\n")
                meta.write_text(json.dumps({"resolved_sha": rev, "target_platform": "linux-x86_64", **resolved}))
                Path(str(f) + ".json").unlink(missing_ok=True)
                saved = (AC.downloads_fact, AC.node_fact)
                AC.downloads_fact, AC.node_fact = (lambda: "d"), (lambda t, fact=fact: fact)  # unchanged since the key
                try:
                    AC.cmd_stamp(name, f, meta)
                finally:
                    AC.downloads_fact, AC.node_fact = saved
                self.assertEqual(Path(str(f) + ".json").exists(), stamped)

    def test_every_kind_of_input_is_in_every_key(self):
        """Each fact of an artifact's spec is among its inputs, and a change of any one changes its key (stubs for the
        facts that read the machine or the network)."""
        stubs = {"tracked": lambda paths: [("f", "100644", "x")], "upstream_fact": lambda d: "u", "rust_fact": lambda: "r",
                 "r0vm_fact": lambda v: "v", "risc0_fact": lambda: "z", "node_fact": lambda t: "n",
                 "downloads_fact": lambda: "d", "system_fact": lambda: "s", "cpu_fact": lambda: "c", "env_fact": lambda: "e",
                 "workflow_fact": lambda n: "w"}
        saved = {k: getattr(AC, k) for k in stubs}
        try:
            for k, f in stubs.items():
                setattr(AC, k, f)
            for name, spec in AC.ARTIFACTS.items():
                with self.subTest(artifact=name):
                    kinds = {k.split(" ", 1)[0] for k, _ in AC.inputs(name)}
                    want = {"format", "artifact", "file", "upstream", "rust", "r0vm", "system", "cpu", "environment",
                            "workflow"}
                    want |= {"risc0"} if spec["risc0"] else set()
                    want |= {"node"} if spec["node"] else set()
                    want |= {"downloads"} if spec["downloads"] else set()
                    self.assertEqual(kinds, want)
                    base = AC.digest(AC.inputs(name))
                    for k, f in stubs.items():
                        setattr(AC, k, (lambda *a, _f=f: [("f", "100644", "y")]) if k == "tracked"
                                else (lambda *a, _f=f: _f(*a) + "!"))
                        changed = AC.digest(AC.inputs(name))
                        setattr(AC, k, f)
                        used = {"tracked": "file", "upstream_fact": "upstream", "rust_fact": "rust", "r0vm_fact": "r0vm",
                                "risc0_fact": "risc0", "node_fact": "node", "downloads_fact": "downloads",
                                "system_fact": "system", "cpu_fact": "cpu", "env_fact": "environment",
                                "workflow_fact": "workflow"}[k] in want
                        self.assertEqual(changed != base, used, f"{name}: {k}")
        finally:
            for k, f in saved.items():
                setattr(AC, k, f)

    def test_risc0_homes_and_r0vm_are_hashed_by_content(self):
        home = Path(self.tmp.name) / "risc0-home-lez"
        ext = home / "extensions" / "v3.1.0-cargo-risczero-x86_64"
        ext.mkdir(parents=True)
        (home / "toolchains").mkdir()
        r0vm = ext / "r0vm"
        r0vm.write_bytes(b"one")
        r0vm.chmod(0o755)
        saved = AC.risc0_homes
        AC.risc0_homes = lambda: [home]
        try:
            import hashlib
            self.assertEqual(AC.r0vm_fact("3.1.0"), hashlib.sha256(b"one").hexdigest())
            self.assertEqual(AC.r0vm_fact("3.0.5"), "not installed")
            before = AC.risc0_fact()
            self.assertIn("extensions/v3.1.0-cargo-risczero-x86_64", before)
            r0vm.write_bytes(b"two")
            self.assertNotEqual(before, AC.risc0_fact())
            self.assertEqual(AC.r0vm_fact("3.1.0"), hashlib.sha256(b"two").hexdigest())
        finally:
            AC.risc0_homes = saved

    def test_the_cpu_fact_is_what_build_scripts_detect(self):
        """ADX (blst's build script compiles for it when the build machine has it) splits keys; AVX-512 and the other
        flags GitHub's runners differ in do not (two jobs of one run on different runners share a key)."""
        amd = "flags\t\t: fpu sse2 avx avx2 adx bmi2 sha_ni\n"
        intel = "flags\t\t: fpu sse2 avx avx2 adx bmi2 avx512f avx512bw avx512vl sha_ni\n"
        old = "flags\t\t: fpu sse2 avx avx2 bmi2\n"
        self.assertEqual(AC.cpu_fact(amd), AC.cpu_fact(intel))
        self.assertNotEqual(AC.cpu_fact(amd), AC.cpu_fact(old))
        self.assertIn("adx", AC.cpu_fact(amd))

    def test_what_no_key_counts_is_only_the_run_records(self):
        """The module's exemptions are the test's, not the other way round (widening them would drop files from every
        key while the coverage test, which asks the module, still passed)."""
        self.assertEqual(AC.NOT_BUILT, ("cli/results/", "lez/results/"))
        self.assertEqual(AC.NOT_BUILT_RE, ())

    def test_the_workflows_build_steps_are_in_the_key(self):
        wf = (ROOT / AC.WORKFLOW).read_text(encoding="utf-8")
        base = AC.workflow_fact("lez-v0.4.0-bundle", wf)
        zone = "        run: ZONE_BUNDLE_JOBS=4 checkpoint/attestor/zone-bundle.sh v0.4.0 ../tmp/zone-v040\n"
        self.assertEqual(wf.count(zone), 2)  # both jobs build it alike
        both = wf.replace(zone, zone.replace("ZONE_BUNDLE_JOBS=4 ", "RUSTFLAGS=-Ctarget-cpu=native ZONE_BUNDLE_JOBS=4 "))
        self.assertNotEqual(AC.workflow_fact("lez-v0.4.0-bundle", both), base)
        one = wf.replace(zone, zone.replace("ZONE_BUNDLE_JOBS=4 ", "ZONE_BUNDLE_JOBS=8 "), 1)
        with self.assertRaises(SystemExit):  # one key, one build: two jobs building it otherwise are refused
            AC.workflow_fact("lez-v0.4.0-bundle", one)
        env = "        env:\n          GITHUB_TOKEN: ${{ github.token }} # LEZ's resolver's release lookup, as the build step makes it\n"
        self.assertIn(env, wf)
        for job_env in ('      FERRATA_CI_LEZ_TAG: v0.4.0\n',):
            self.assertNotEqual(AC.workflow_fact("attest-v0.4.0-build", wf.replace(job_env, '      FERRATA_CI_LEZ_TAG: v0.4.0\n      CC: clang\n')),
                                AC.workflow_fact("attest-v0.4.0-build", wf))
        for name in AC.ARTIFACTS:
            with self.subTest(artifact=name):
                self.assertIn('"build"', AC.workflow_fact(name, wf))

    def test_a_modified_upstream_tree_matches_no_key(self):
        up = Path(self.tmp.name) / "upstream" / "lez-x"
        up.mkdir(parents=True)
        (up / "a").write_text("1\n")
        subprocess.run(["git", "init", "-q", str(up)], check=True)
        subprocess.run(["git", "-C", str(up), "add", "a"], check=True)
        subprocess.run(["git", "-C", str(up), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"],
                       check=True)
        clean = AC.upstream_fact("lez-x")
        self.assertTrue(clean.endswith(" clean"), clean)
        self.assertEqual(clean, AC.upstream_fact("lez-x"))
        (up / "a").write_text("2\n")
        one, two = AC.upstream_fact("lez-x"), AC.upstream_fact("lez-x")
        self.assertIn(" modified ", one)
        self.assertNotEqual(one, two)  # the same modified paths, other contents: never the same key

    def test_each_family_of_variables_is_in_the_key(self):
        names = ("CARGO_BUILD_TARGET", "RUSTFLAGS", "RUSTC_WRAPPER", "RUSTDOCFLAGS", "RUSTUP_TOOLCHAIN", "RISC0_DEV_MODE",
                 "FERRATA_CI_LEZ_TAG", "CC", "CXX", "CFLAGS", "CXXFLAGS", "LDFLAGS", "CPPFLAGS", "PKG_CONFIG_PATH",
                 "LIBRARY_PATH", "LD_LIBRARY_PATH", "SCCACHE_GHA_ENABLED", "ZONE_BUNDLE_LEZ", "PROTOC", "BINDGEN_EXTRA",
                 "LIBCLANG_PATH", "LBC_ROOT_DIR", "RAPIDSNARK_LIB_DIR")
        old = {n: os.environ.get(n) for n in names}
        try:
            for n in names:
                os.environ[n] = "x"
            env = AC.env_fact()
            for n in names:
                self.assertIn(f"{n}=x", env, n)
        finally:
            for n, v in old.items():
                if v is None:
                    os.environ.pop(n, None)
                else:
                    os.environ[n] = v

    def test_a_malformed_stamp_is_refused_not_a_crash(self):
        keys = Path(os.environ["FERRATA_ARTIFACT_KEYS"])
        keys.mkdir()
        (keys / "v040-tools.key").write_text("k\n")
        f = Path(self.tmp.name) / "a.tar"
        for stamp in ("null", "[]", '"x"', "3", "{}", '{"key": "k"}', '{"key": 1, "sha256": "s", "bytes": 1}',
                      '{"key": "k", "sha256": "s", "bytes": "1"}', '{"key": "k", "sha256": "s", "bytes": 1, "built": []}',
                      "\xff\xfe"):
            with self.subTest(stamp=stamp):
                f.write_bytes(b"x")
                Path(str(f) + ".json").write_bytes(stamp.encode("latin-1"))
                self.assertEqual(AC.cmd_restore("v040-tools", f), 1)
                self.assertFalse(f.exists())

    def test_the_key_step_names_an_absolute_directory(self):
        keys = Path(os.environ["FERRATA_ARTIFACT_KEYS"])
        import contextlib
        import io
        saved = AC.inputs
        AC.inputs = lambda name: [("format", AC.FORMAT), ("artifact", name)]
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                AC.cmd_key("v040-tools")
        finally:
            AC.inputs = saved
        lines = dict(ln.split("=", 1) for ln in buf.getvalue().splitlines())
        self.assertEqual(set(lines), {"key", "dir"})
        self.assertTrue(lines["dir"].startswith("/") and ".." not in lines["dir"].split("/"), lines["dir"])
        self.assertEqual(Path(lines["dir"]), (AC.BESIDE / "tmp").resolve())
        self.assertTrue((keys / "v040-tools.key").is_file())

    def test_risc0_homes_are_hashed_whole(self):
        """Not only the executables at a toolchain's top: a guest sysroot's rlib, a nested compiler, a symlink."""
        home = Path(self.tmp.name) / "home-x"
        tc = home / "toolchains" / "v1.91.1-rust-x86_64-unknown-linux-gnu"
        rlib = tc / "lib/rustlib/riscv32im-risc0-zkvm-elf/lib/libcore-x.rlib"
        gcc = home / "toolchains" / "v2024.1.5-cpp-x86_64" / "riscv32im-linux-x86_64/bin/riscv32-unknown-elf-gcc"
        for f in (rlib, gcc):
            f.parent.mkdir(parents=True)
            f.write_bytes(b"a")
        (home / "extensions").mkdir()
        saved = AC.risc0_homes
        AC.risc0_homes = lambda: [home]
        try:
            facts = [AC.risc0_fact()]
            rlib.write_bytes(b"b")
            facts.append(AC.risc0_fact())
            gcc.write_bytes(b"b")
            facts.append(AC.risc0_fact())
            gcc.chmod(0o755)
            facts.append(AC.risc0_fact())
            (tc / "lib/link").symlink_to("rustlib")
            facts.append(AC.risc0_fact())
            self.assertEqual(len(set(facts)), len(facts), facts)
        finally:
            AC.risc0_homes = saved

    def test_index_flags_and_ignored_files_count_as_modified(self):
        up = Path(self.tmp.name) / "upstream" / "lez-y"
        up.mkdir(parents=True)
        (up / "Cargo.toml").write_text("[package]\nname = \"a\"\n")
        (up / ".gitignore").write_text("target/\n")
        subprocess.run(["git", "init", "-q", str(up)], check=True)
        subprocess.run(["git", "-C", str(up), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(up), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"],
                       check=True)
        self.assertTrue(AC.upstream_fact("lez-y").endswith(" clean"))
        for flag in ("--skip-worktree", "--assume-unchanged"):
            with self.subTest(flag=flag):
                subprocess.run(["git", "-C", str(up), "update-index", flag, "Cargo.toml"], check=True)
                (up / "Cargo.toml").write_text("[package]\nname = \"b\"\n")
                self.assertIn(" modified ", AC.upstream_fact("lez-y"))
                subprocess.run(["git", "-C", str(up), "update-index", flag.replace("--", "--no-"), "Cargo.toml"], check=True)
                subprocess.run(["git", "-C", str(up), "checkout", "-q", "--", "Cargo.toml"], check=True)
        self.assertTrue(AC.upstream_fact("lez-y").endswith(" clean"))
        (up / "target").mkdir()
        (up / "target" / "x").write_text("ignored\n")
        self.assertIn(" modified ", AC.upstream_fact("lez-y"))

    def test_a_build_whose_downloads_or_node_changed_is_not_stamped(self):
        keys = Path(os.environ["FERRATA_ARTIFACT_KEYS"])
        keys.mkdir()
        name = "lez-v0.4.0-bundle"
        (keys / f"{name}.key").write_text("k\n")
        (keys / f"{name}.inputs").write_text(f"downloads\t{json.dumps('d1')}\nnode lez-v0.4.0\t{json.dumps('n1')}\n")
        f = Path(self.tmp.name) / "bundle.tar.zst"
        f.write_bytes(b"b")
        out = Path(self.tmp.name) / "github_output"
        saved = (AC.downloads_fact, AC.node_fact)
        os.environ["GITHUB_OUTPUT"] = str(out)
        try:
            for d, n, stamped in (("d1", "n1", True), ("d2", "n1", False), ("d1", "n2", False)):
                with self.subTest(downloads=d, node=n):
                    AC.downloads_fact, AC.node_fact = (lambda d=d: d), (lambda t, n=n: n)
                    Path(str(f) + ".json").unlink(missing_ok=True)
                    out.write_text("")
                    AC.cmd_stamp(name, f)
                    self.assertEqual(Path(str(f) + ".json").exists(), stamped)
                    self.assertEqual("stamped=true" in out.read_text(), stamped)
        finally:
            AC.downloads_fact, AC.node_fact = saved
            os.environ.pop("GITHUB_OUTPUT", None)

    def test_the_downloads_fact_is_what_each_url_serves(self):
        import io
        import urllib.request
        served = {}

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout=None):
            return Answer(served[req.full_url])
        saved = urllib.request.urlopen
        urllib.request.urlopen = urlopen
        try:
            pins = json.loads((ROOT / "scripts/native-deps.json").read_text(encoding="utf-8"))
            urls = [a["url"] for a in pins["archives"]]
            AC.REPO = ROOT  # the pins are the tree's
            for u in urls:
                served[u] = b"one"
            first = AC.downloads_fact()
            self.assertEqual(len(first.splitlines()), len(urls))
            served[urls[-1]] = b"two"
            self.assertNotEqual(first, AC.downloads_fact())
        finally:
            urllib.request.urlopen = saved

    def test_the_key_step_prints_each_kind_of_input(self):
        import contextlib
        import io
        saved = AC.inputs
        AC.inputs = lambda name: [("format", AC.FORMAT), ("artifact", name), ("file a 100644", "1"), ("cpu", "x86_64 adx")]
        try:
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                AC.cmd_key("v040-tools")
        finally:
            AC.inputs = saved
        lines = err.getvalue().splitlines()
        for kind in ("format", "artifact", "file"):
            self.assertTrue(any(re.fullmatch(rf"artifact_cache: v040-tools: {kind}: 1 input\(s\), [0-9a-f]{{16}}", ln)
                                for ln in lines), (kind, lines))
        self.assertIn("artifact_cache: v040-tools: cpu: 1 input(s), x86_64 adx", lines)

    def test_the_key_of_an_artifact_is_its_inputs_digest(self):
        entries = [("format", AC.FORMAT), ("artifact", "x"), ("file a", "1")]
        self.assertNotEqual(AC.digest(entries), AC.digest(entries[:2] + [("file a", "2")]))
        self.assertNotEqual(AC.digest(entries), AC.digest([("format", "2")] + entries[1:]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
