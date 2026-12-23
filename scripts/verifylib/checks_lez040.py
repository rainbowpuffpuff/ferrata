"""Offline and read-only online re-checks of the LEZ v0.4.0 port's own records.

The selector is parsed as shell text, never run. The SPEL check re-derives its counts from the
committed JSON and vectors. The catalogue check also holds its evidential paths to the inputs of
another lez040 check, so a recorded run cannot be cited without a re-check that reads it.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

from .core import REGISTRY, CheckFailed, Skipped, check, command, fail_if

TAGS = ("v0.4.0-rc1", "v0.4.0-rc2", "v0.4.0-rc3", "v0.4.0")
SELECTOR = "lez/scripts/lez-select.sh"
TAG_RECORD = "docs/port-v0.4.0/lez-tags.json"
PORT_DOC = "docs/port-v0.4.0.md"
PORT_DIR = "docs/port-v0.4.0"
RC5_RECORD = "docs/port-v0.4.0/lez-rc5.json"
LEZ_REMOTE = "https://github.com/logos-blockchain/logos-execution-zone"
RAW_LEZ = "https://raw.githubusercontent.com/logos-blockchain/logos-execution-zone"
RISC0_NAMES = ("risc0-zkvm", "risc0-build", "risc0-zkos-v1compat")
PROGRAMS = ("ferrata_attestation", "ferrata_bridge")
SPEL_RUNS = (
    ("v0.4.0", "lez-a255b42c"),
    ("v0.4.0-rc3", "lez-bafd07be"),
)
# Lock files kept for another LEZ tag beside the committed one: a build for that tag installs them and runs
# `cargo … --locked` (cli/v040/build.sh, deploy/testnet/cli-rc3/build.sh, modules/scripts/live-testnet.sh). A dependency
# added to one of our crates must reach each of them, or that build stops at once.
TAG_LOCKS = {
    "cli/Cargo.lock": ("cli/lockfiles/Cargo.lock.v0.4.0-rc3", "cli/lockfiles/Cargo.lock.v0.4.0", "cli/lockfiles/Cargo.lock.v0.4.1",
                       "deploy/testnet/cli-rc3/Cargo.lock.v0.4.0-rc3"),
    "monitor/attest/Cargo.lock": ("monitor/attest/lockfiles/Cargo.lock.v0.4.0", "monitor/attest/lockfiles/Cargo.lock.v0.4.1"),
    "modules/ferrata_updater_module/rust-lib/Cargo.lock": ("modules/ferrata_updater_module/rust-lib/lockfiles/Cargo.lock.v0.4.0-rc3",),
}


def _array(text: str, name: str) -> list[str]:
    m = re.search(rf"^{re.escape(name)}=\((.*?)\)", text, re.S | re.M)
    if not m:
        raise CheckFailed(f"{SELECTOR}: no shell array {name}")
    return m.group(1).split()


def _commit_map(text: str) -> dict[str, str]:
    m = re.search(r"^commit_of\(\) \{(.*?)^\}", text, re.S | re.M)
    body = m.group(1) if m else ""
    pairs = re.findall(r"^\s+(v0\.4\.0(?:-rc\d+)?)\) echo ([0-9a-f]{40}) ;;$", body, re.M)
    if dict(pairs) != {tag: commit for tag, commit in pairs} or set(dict(pairs)) != set(TAGS) or len(pairs) != 4:
        raise CheckFailed(f"{SELECTOR}: commit_of must name exactly {', '.join(TAGS)}, each with one 40-hex commit")
    return dict(pairs)


def _risc0_map(text: str) -> dict[str, tuple[str, str, str]]:
    m = re.search(
        r'^risc0_of\(\) \{ if \[ "\$1" = v0\.4\.0 \]; then echo "([0-9.]+ [0-9.]+ [0-9.]+)"; '
        r'else echo "([0-9.]+ [0-9.]+ [0-9.]+)"; fi; \}$', text, re.M)
    if not m:
        raise CheckFailed(f"{SELECTOR}: risc0_of is not the expected v0.4.0/other-tag three-pin switch")
    final, earlier = tuple(m.group(1).split()), tuple(m.group(2).split())
    return {tag: final if tag == "v0.4.0" else earlier for tag in TAGS}


def _selector_inputs() -> tuple[str, ...]:
    """The manifests and every lockfile any parsed patch can name (for the minimal tamper copies). Read when the module
    is imported: a missing or unparsable file leaves the inputs at the selector and the record, and the check itself
    then fails on it (the registry of every other check must still load)."""
    root = Path(__file__).resolve().parents[2]
    out = [SELECTOR, TAG_RECORD, *TAG_LOCKS, *(lock for locks in TAG_LOCKS.values() for lock in locks)]
    try:
        text = (root / SELECTOR).read_text(encoding="utf-8")
        for name in ("manifests", "rc3_pinned", "featured", "sourced_040"):
            out.extend(f"lez/{d}/Cargo.toml" for d in _array(text, name))
        for d in _array(text, "sourced_040"):
            for twin in ("src/main_lez040.rs", "src/lib_lez040.rs"):
                if (root / "lez" / d / twin).is_file():
                    out.append(f"lez/{d}/{twin}")
        for tag in TAGS[1:]:
            rel = f"lez/lockfiles/{tag}.patch"
            out.append(rel)
            patch = (root / rel).read_text(encoding="utf-8")
            out.extend(f"lez/{p}" for p in re.findall(r"^(?:--- a/|\+\+\+ b/)([^\n]+)$", patch, re.M))
    except (OSError, CheckFailed):
        pass
    return tuple(dict.fromkeys(out))


def _remote_map(text: str) -> dict[str, str]:
    return {tag: commit for commit, tag in re.findall(
        r"^([0-9a-f]{40})\trefs/tags/(v0\.4\.0(?:-rc\d+)?)(?:\^\{\})?$", text, re.M)}


def _our_dependencies(path: Path) -> dict[str, list[str]]:
    """What each of our own crates in a Cargo.lock depends on, by name (LEZ's crates differ between its tags)."""
    lock = tomllib.loads(path.read_text(encoding="utf-8"))
    return {p["name"]: sorted({d.split()[0] for d in p.get("dependencies", ())}) for p in lock["package"]
            if "source" not in p and (p["name"].startswith("ferrata") or p["name"] in ("harness", "checkpoint-core", "attestor-core"))}


@check(id="lez040-selector", family="hash", mode="offline", rows=(), evidence=(),
       title="The LEZ tag selector against LEZ's published tags and RISC Zero pins",
       what="lez-select.sh's four tag commits, RISC Zero triples, feature selection, manifests, lockfile patches and the "
            "lock files kept for other tags",
       against="docs/port-v0.4.0/lez-tags.json's GitHub record, the committed manifests and patched Cargo.lock files",
       inputs=_selector_inputs())
def lez040_selector(ctx):
    text = (ctx.root / SELECTOR).read_text(encoding="utf-8")
    record = json.loads((ctx.root / TAG_RECORD).read_text(encoding="utf-8"))
    commits, pins = _commit_map(text), _risc0_map(text)
    remote = _remote_map("\n".join(record.get("ls_remote", [])))
    problems = []

    for tag in TAGS:
        entry = record.get("tags", {}).get(tag, {})
        recorded = entry.get("commit")
        raw = remote.get(tag)
        if commits[tag] != recorded:
            problems.append(f"{tag}: selector commit {commits[tag]} differs from the record's {recorded}")
        if raw != recorded:
            problems.append(f"{tag}: record commit {recorded} differs from its raw ls_remote line's {raw}")
        triple = tuple(entry.get("risc0", {}).get(name) for name in RISC0_NAMES)
        if pins[tag] != triple:
            problems.append(f"{tag}: selector RISC Zero triple {pins[tag]} differs from the record's {triple}")

    feature_body = re.search(r"^features_of\(\) \{(.*?)^\}", text, re.S | re.M)
    found = re.findall(r"(v0\.4\.0(?:-rc\d+)?|\*)\) echo (.*?) ;;", feature_body.group(1) if feature_body else "")
    expected_features = {
        "v0.4.0-rc1": '""', "v0.4.0-rc2": '\'"lez-rc2"\'',
        "v0.4.0-rc3": '\'"lez-rc3"\'', "*": '\'"lez-040"\''}
    if len(found) != 4 or dict(found) != expected_features:
        problems.append(f"features_of: expected rc1 no feature, rc2 lez-rc2, rc3 lez-rc3, v0.4.0 lez-040; found {found}")

    for group in ("featured", "manifests", "rc3_pinned"):
        for directory in _array(text, group):
            rel = f"lez/{directory}/Cargo.toml"
            manifest = (ctx.root / rel).read_text(encoding="utf-8")
            if group == "featured":
                feature = re.search(r"^lez-040\s*=\s*\[([^]]*)\]", manifest, re.M)
                if not feature or '"lez-rc3"' not in feature.group(1):
                    problems.append(f"{rel}: lez-040 does not include \"lez-rc3\"")
                if len(re.findall(r"^default = \[\] # lez-select$", manifest, re.M)) != 1:
                    problems.append(f"{rel}: the committed default is not exactly 'default = [] # lez-select'")
            else:
                trees = set(re.findall(r"upstream/lez-([A-Za-z0-9.+-]+)/", manifest))
                wanted = "v0.4.0-rc3" if group == "rc3_pinned" else "v0.4.0-rc1"
                if trees != {wanted}:
                    problems.append(f"{rel}: LEZ trees {sorted(trees)}; expected only upstream/lez-{wanted}/")

    sourced = _array(text, "sourced_040") if re.search(r"^sourced_040=\(", text, re.M) else []
    for directory in sourced:
        rel = f"lez/{directory}/Cargo.toml"
        manifest = (ctx.root / rel).read_text(encoding="utf-8")
        line = re.search(r'^path = "([^"]*/)(main|lib)(_lez040)?\.rs" # lez-select$', manifest, re.M)
        if not line:
            problems.append(f"{rel}: no '# lez-select' source path line")
        elif line.group(3):
            problems.append(f"{rel}: the committed source line names the v0.4.0 twin; the tree commits the release "
                            "candidates' source")
        elif not (ctx.root / "lez" / directory / f"{line.group(1)}{line.group(2)}_lez040.rs").is_file():
            problems.append(f"{rel}: its v0.4.0 twin {line.group(1)}{line.group(2)}_lez040.rs is missing")

    patched = set()
    for tag in TAGS[1:]:
        rel = f"lez/lockfiles/{tag}.patch"
        path = ctx.root / rel
        if not path.is_file():
            problems.append(f"{rel}: missing")
            continue
        paths = re.findall(r"^(?:--- a/|\+\+\+ b/)([^\n]+)$", path.read_text(encoding="utf-8"), re.M)
        if not paths:
            problems.append(f"{rel}: names no files in its --- a/ and +++ b/ lines")
        for name in paths:
            patched.add(name)
            if Path(name).name != "Cargo.lock":
                problems.append(f"{rel}: patches {name}, not a Cargo.lock")
            if not (ctx.root / "lez" / name).is_file():
                problems.append(f"{rel}: patched file lez/{name} does not exist")

    kept = 0
    for base, locks in TAG_LOCKS.items():
        ours = _our_dependencies(ctx.root / base)
        for rel in locks:
            kept += 1
            theirs = _our_dependencies(ctx.root / rel)
            for name in sorted(set(ours) | set(theirs)):
                missing = sorted(set(ours.get(name, ())) - set(theirs.get(name, ())))
                extra = sorted(set(theirs.get(name, ())) - set(ours.get(name, ())))
                if missing or extra or (name in ours) != (name in theirs):
                    problems.append(f"{rel}: {name} is not as in {base} (missing {missing}, more {extra}): a --locked build "
                                    "for that tag would stop")
    fail_if(problems, "the LEZ v0.4.0 selector")
    return [
        f"4 of 4 tags: the selector's commit is LEZ's tag as GitHub listed it at {record['read_at']}",
        "4 of 4 tags: risc0-zkvm, risc0-build and risc0-zkos-v1compat triples equal the record's pins; "
        "features rc1 none, rc2 lez-rc2, rc3 lez-rc3, v0.4.0 lez-040",
        f"{len(_array(text, 'featured'))} featured manifests: lez-040 includes lez-rc3 and the committed default is rc1; "
        f"{len(_array(text, 'manifests'))} moving manifests on rc1, {len(_array(text, 'rc3_pinned'))} pinned on rc3",
        f"3 lockfile patches: every ---/+++ path is an existing Cargo.lock ({len(patched)} distinct paths)",
        f"{kept} lock files kept for another tag: each of our crates depends in them on what the committed lock file says",
        f"{len(sourced)} crates with a v0.4.0 twin of their source: each commits the release candidates' file, the twin "
        "beside it",
    ]


def _ls_remote(url: str) -> str:
    """The one live tag read; replaceable by tests."""
    p = subprocess.run(["git", "ls-remote", "--tags", url, "refs/tags/v0.4.0*"],
                       capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise OSError(f"git ls-remote exited {p.returncode}: {p.stderr.strip()}")
    return p.stdout


def _fetch(url: str) -> str:
    """The one live Cargo.toml read; replaceable by tests."""
    with urllib.request.urlopen(url, timeout=30) as response:
        return response.read().decode("utf-8")


@check(id="lez040-selector-online", family="github", mode="online", rows=(), evidence=(),
       title="LEZ's four selector tags and v0.4.0 RISC Zero pins, read live from GitHub",
       what="the four live v0.4.0 tag commits and the root Cargo.toml's three workspace dependency pins at v0.4.0",
       against="lez-select.sh's commit_of and risc0_of (additional live tags are information only)",
       needs=("python3", "git", "network"), inputs=(SELECTOR,))
def lez040_selector_online(ctx):
    try:
        listing = _ls_remote(LEZ_REMOTE)
    except (OSError, urllib.error.URLError) as e:
        raise Skipped(f"cannot read LEZ's live tags: {e}") from e
    live = _remote_map(listing)
    text = (ctx.root / SELECTOR).read_text(encoding="utf-8")
    commits, pins = _commit_map(text), _risc0_map(text)
    problems = []
    for tag in TAGS:
        if tag not in live:
            problems.append(f"{tag}: absent from git ls-remote's live answer")
        elif live[tag] != commits[tag]:
            problems.append(f"{tag}: live commit {live[tag]} differs from the selector's {commits[tag]}")
    commit = live.get("v0.4.0", commits["v0.4.0"])
    url = f"{RAW_LEZ}/{commit}/Cargo.toml"
    try:
        manifest = _fetch(url)
    except (OSError, urllib.error.URLError) as e:
        raise Skipped(f"cannot read LEZ's root Cargo.toml at v0.4.0: {e}") from e
    try:
        dependencies = tomllib.loads(manifest).get("workspace", {}).get("dependencies", {})
    except tomllib.TOMLDecodeError as e:
        raise CheckFailed(f"{url}: invalid TOML: {e}") from e
    for name, wanted in zip(RISC0_NAMES, pins["v0.4.0"]):
        value = dependencies.get(name)
        version = value.get("version") if isinstance(value, dict) else value
        if not isinstance(version, str) or version.removeprefix("=") != wanted:
            problems.append(f"{url}: {name} pin {version!r} differs from risc0_of v0.4.0's {wanted}")
    fail_if(problems, "LEZ's live v0.4.0 tags")
    lines = [f"4 of 4 selector tags equal git ls-remote's live commits; v0.4.0 is {commits['v0.4.0']}",
             f"{url}: all three RISC Zero pins equal risc0_of v0.4.0"]
    lines.extend(f"information: additional live tag {tag} at {live[tag]} (not one of the selector's four)"
                 for tag in sorted(set(live) - set(TAGS)))
    return lines


def _spel_paths(tree: str):
    prefix = f"idl/generated/spel-v2-f739d8a-{tree}.txt"
    directory = f"idl/generated/at-f739d8a-{tree}"
    return prefix, directory


def _check_spel_log(ctx, tag: str, tree: str, record_commits: dict, problems: list) -> None:
    log_rel, directory = _spel_paths(tree)
    text = (ctx.root / log_rel).read_text(encoding="utf-8")
    lines = text.splitlines()
    header = re.match(r"# lee_core patched to upstream/" + re.escape(tree) + r" \(LEZ commit ([0-9a-f]{40})\)$",
                      lines[1] if len(lines) > 1 else "")
    wanted_commit = record_commits[tag]
    if not header or header.group(1) != wanted_commit:
        problems.append(f"{log_rel}: second-line LEZ commit differs from the record's {tag} commit {wanted_commit}")
    pattern = re.compile(
        r'  generated: IDL version "(\d+)", (\d+) messages, (\d+) types\n'
        r'  wrote ' + re.escape(directory) + r'/(ferrata_(?:attestation|bridge))\.idl-v2\.json')
    matches = list(pattern.finditer(text))
    if len(matches) != 2:
        problems.append(f"{log_rel}: expected two generated-IDL records, found {len(matches)}")
        return
    for i, (m, program) in enumerate(zip(matches, PROGRAMS)):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[m.end():end]
        if m.group(4) != program:
            problems.append(f"{log_rel}: generated record {m.group(4)} is out of order; expected {program}")
            continue
        generated = json.loads((ctx.root / directory / f"{program}.idl-v2.json").read_text(encoding="utf-8"))
        counts = (str(generated.get("version")), len(generated.get("messages", [])), len(generated.get("types", [])))
        stated = (m.group(1), int(m.group(2)), int(m.group(3)))
        if stated != counts:
            problems.append(f"{log_rel}: {program} generated tuple {stated} differs from JSON's {counts}")
        if not re.search(r"against the hand-written IDL: \d+ messages and types compared, 0 difference\(s\)", block):
            problems.append(f"{log_rel}: {program} has no 0 difference(s) line")
        vectors = json.loads((ctx.root / f"idl/vectors/{program}.vectors.json").read_text(encoding="utf-8"))["vectors"]
        decoded = re.search(r"committed vectors: SPEL v2 decoded (\d+) of (\d+) exactly; mutants refused", block)
        if not decoded or (int(decoded.group(1)), int(decoded.group(2))) != (len(vectors), len(vectors)):
            problems.append(f"{log_rel}: {program} decoded counts {decoded.groups() if decoded else None} differ from "
                            f"the vector file's {len(vectors)} of {len(vectors)}")


TUPLE_NAMES = {"Tuple_Root_u128": "FeeShare"}  # SPEL's generated name for `(Root, u128)`, the hand-written IDL's name


def _semantics(generated: dict, hand: dict, program: str) -> list:
    """The generated IDL (SPEL v2) against the hand-written one: each message's name, tag and fields (names and types)
    against the instruction its discriminator names, and the type names both ways (the message enum and the tuple's
    name aside). Returns the differences."""
    def norm(value):
        text = json.dumps(value, sort_keys=True)
        for generated_name, hand_name in TUPLE_NAMES.items():
            text = text.replace(f'"{generated_name}"', f'"{hand_name}"')
        return text
    out = []
    messages, instructions = generated.get("messages", []), hand.get("instructions", [])
    if len(messages) != len(instructions):
        out.append(f"{program}: {len(messages)} generated messages, {len(instructions)} hand-written instructions")
    for message, instruction in zip(messages, instructions):
        where = f"{program}: message {message.get('tag')} ({message.get('name')})"
        if message.get("name") != instruction.get("variant") or [message.get("tag")] != instruction.get("discriminator"):
            out.append(f"{where}: the hand-written instruction there is {instruction.get('variant')} "
                       f"{instruction.get('discriminator')}")
            continue
        fields = [(f.get("name"), norm(f.get("type"))) for f in message.get("fields", [])]
        args = [(a.get("name"), norm(a.get("type"))) for a in instruction.get("args", [])]
        if fields != args:
            out.append(f"{where}: fields {[f[0] for f in fields]} differ from the hand-written arguments "
                       f"{[a[0] for a in args]} (names or types)")
    generated_types = {TUPLE_NAMES.get(t.get("name"), t.get("name")) for t in generated.get("types", [])}
    hand_types = {t.get("name") for t in hand.get("types", [])} | {a.get("name") for a in hand.get("accounts", [])}
    hand_types.discard(hand.get("instruction_type", "").rsplit("::", 1)[-1])
    for name in sorted(generated_types - hand_types):
        out.append(f"{program}: type {name} is generated, not hand-written")
    for name in sorted(hand_types - generated_types):
        out.append(f"{program}: hand-written type {name} is not generated")
    return out


@check(id="lez040-spel", family="hash", mode="offline", rows=("RFP-021 U.4", "RFP-022 U.4"), evidence=(301,),
       title="SPEL's runs on LEZ v0.4.0 and rc3 at the same tree: the generated IDLs against the hand-written ones, the records' figures",
       what="the generated IDLs of the v0.4.0 run against the hand-written IDLs (every message's name, tag and fields, "
            "every type name), byte for byte the rc3 run's; the logs' header commits, counts and '0 difference(s)'; "
            "the two logs equal apart from their headers and the LEZ tree names. The generator itself is rerun by "
            "lez040-spel-rerun (toolchain tier)",
       against="idl/ferrata_attestation.idl.json and idl/ferrata_bridge.idl.json, idl/vectors, "
               "docs/port-v0.4.0/lez-tags.json",
       inputs=(TAG_RECORD,) + tuple(
           rel
           for _, tree in SPEL_RUNS
           for rel in (_spel_paths(tree)[0],) + tuple(f"{_spel_paths(tree)[1]}/{p}.idl-v2.json" for p in PROGRAMS)
       ) + tuple(f"idl/vectors/{p}.vectors.json" for p in PROGRAMS) + tuple(f"idl/{p}.idl.json" for p in PROGRAMS))
def lez040_spel(ctx):
    record = json.loads((ctx.root / TAG_RECORD).read_text(encoding="utf-8"))
    commits = {tag: record["tags"][tag]["commit"] for tag, _ in SPEL_RUNS}
    problems = []
    for program in PROGRAMS:
        final = ctx.root / _spel_paths("lez-a255b42c")[1] / f"{program}.idl-v2.json"
        rc3 = ctx.root / _spel_paths("lez-bafd07be")[1] / f"{program}.idl-v2.json"
        if final.read_bytes() != rc3.read_bytes():
            problems.append(f"{program}.idl-v2.json: v0.4.0 and rc3 generated files are not byte for byte equal")
        problems.extend(_semantics(json.loads(final.read_text(encoding="utf-8")),
                                   json.loads((ctx.root / f"idl/{program}.idl.json").read_text(encoding="utf-8")),
                                   program))
    texts = {}
    for tag, tree in SPEL_RUNS:
        rel, _ = _spel_paths(tree)
        texts[tree] = (ctx.root / rel).read_text(encoding="utf-8")
        _check_spel_log(ctx, tag, tree, commits, problems)
    comparable = []
    for tree, text in texts.items():
        body = text.splitlines()[2:]
        comparable.append("\n".join(line.replace("lez-a255b42c", "<tree>").replace("lez-bafd07be", "<tree>")
                                    for line in body))
    if comparable[0] != comparable[1]:
        first = next((i for i, (a, b) in enumerate(zip(comparable[0].splitlines(), comparable[1].splitlines()), 3)
                      if a != b), "length")
        problems.append(f"the SPEL logs differ beyond the two header lines and tree names (first body line {first})")
    fail_if(problems, "the SPEL records on LEZ v0.4.0")
    return [
        "2 generated program IDLs: v0.4.0 equals rc3 byte for byte, and each equals its hand-written IDL message by "
        "message (name, tag, fields and their types) and type by type; log headers name the recorded v0.4.0 and rc3 "
        "commits",
        "both runs: 15 messages/18 types and 21/21 vectors (attestation), 34 messages/32 types and 60/60 vectors "
        "(bridge), each with 0 differences; bodies equal after setting aside headers and tree names",
    ]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _catalogue_rows(text: str):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("|"):
            continue
        header = _cells(line)
        if "Status" not in header or "Evidence" not in header:
            continue
        status_col, evidence_col = header.index("Status"), header.index("Evidence")
        for row_line in lines[i + 2:]:
            if not row_line.startswith("|"):
                break
            row = _cells(row_line)
            if row and re.fullmatch(r"[CS]\d+", row[0]):
                yield row[0], row[status_col], row[evidence_col]


def _under_root(ctx, token: str):
    token = token.strip("'\"(),;:[]{}<>")
    path = Path(token)
    if path.is_absolute() or ".." in path.parts:
        return None
    candidate = ctx.root / path
    return token if candidate.exists() else None


def _read_by(path: str, inputs: set) -> bool:
    """A cited path is read by a check whose inputs name it, a directory holding it, or a file inside it (a run's
    directory cited, its records read)."""
    p = path.rstrip("/")
    return any(p == i.rstrip("/") or p.startswith(i.rstrip("/") + "/") or i.startswith(p + "/") for i in inputs)


RC5_V040 = "a255b42c0fc80d1cb219454a3a1f5ec3b5d92115"
RC5_HEAD = "cee9f7a7db7d5abb742e3cf1c2efb806b3690407"
RC5_CLASSES = (("integration_tests/", True), ("flake.nix", False), ("lez/core_ffi/", True),
               ("lez/sequencer/service/", True), ("lez/sequencer/core/src/config.rs", False),
               ("Cargo.toml", False), ("Cargo.lock", False))


def _expect(problems: list, what: str, got, wanted) -> None:
    if got != wanted:
        problems.append(f"{what}: {got!r}, expected {wanted!r}")


def _rc5_tree_files(root: Path):
    """Ferrata's checked files, from git at a checkout top level, otherwise from the minimal copy's tree walk."""
    if (root / ".git").exists():
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
        names = out.decode("utf-8").split("\0")
    else:
        names = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()]
    for rel in names:
        path = Path(rel)
        if rel and not (rel.startswith(("docs/", "site/", "deploy/testnet/web/build/")) or rel == RC5_RECORD
                        or path.suffix == ".md" or {"results", "runs"}.intersection(path.parts)):
            yield rel, root / path


def _rc5_record(record: dict, tags: dict, problems: list) -> None:
    releases, branches, compare = record["releases"], record["branches"], record["compare"]
    commits = compare["commits"]
    _expect(problems, "GitHub's latest release of LEZ", record.get("latest_release"), "v0.4.0")
    for tag, wanted in (("v0.4.0", RC5_V040), ("v0.4.0-rc5", RC5_HEAD)):
        _expect(problems, f"{tag} tag commit", record["tags"].get(tag), wanted)
    _expect(problems, "v0.4.0 lez-tags commit", tags["v0.4.0"]["commit"], RC5_V040)
    for tag, wanted in (("v0.4.0", False), ("v0.4.0-rc5", True)):
        _expect(problems, f"{tag} isPrerelease", releases[tag]["isPrerelease"], wanted)
    if releases["v0.4.0-rc5"]["publishedAt"] <= releases["v0.4.0"]["publishedAt"]:
        problems.append("v0.4.0-rc5 was not published after v0.4.0")
    for branch, tag in (("main", "v0.4.0"), ("dev", "v0.4.0-rc5")):
        _expect(problems, f"{branch} branch head", branches.get(branch), record["tags"][tag])
    for key, wanted in (("base", "v0.4.0"), ("head", "v0.4.0-rc5"), ("ahead_by", len(commits))):
        _expect(problems, f"compare {key}", compare.get(key), wanted)
    _expect(problems, "last compare commit", commits[-1]["sha"] if commits else None, RC5_HEAD)
    shas, numbers = {c["sha"] for c in commits}, [p["number"] for p in record["pulls"]]
    for pull in record["pulls"]:
        if pull["merge_commit"] not in shas:
            problems.append(f"#{pull['number']} merge_commit {pull['merge_commit']} is outside the compare commits")
        _expect(problems, f"#{pull['number']} base", pull["base"], "dev")
    notes = releases["v0.4.0-rc5"]["notes"]
    found = re.findall(r"https://github\.com/logos-blockchain/logos-execution-zone/pull/(\d+)", notes)
    _expect(problems, "rc5 notes pull links", sorted(map(int, found)), sorted(numbers))


@check(id="lez040-rc5", family="docs", mode="offline", rows=(), evidence=(),
       title="LEZ rc5's record and why Ferrata's C20 leaves that pre-release unported",
       what="the tag, release, branch, compare and pull records; C20's links and quotations; every changed file's class; "
            "Ferrata's sequencer calls and fee reserve",
       against="docs/port-v0.4.0/lez-rc5.json, C20, the tag record and the checked Ferrata tree",
       inputs=(RC5_RECORD, PORT_DOC, TAG_RECORD, "checkpoint/attestor/zone-lib.sh",
               "checkpoint/attestor/zone-v040.sh", "deploy/testnet/install.sh"))
def lez040_rc5(ctx):
    record = json.loads((ctx.root / RC5_RECORD).read_text(encoding="utf-8"))
    tags = json.loads((ctx.root / TAG_RECORD).read_text(encoding="utf-8"))["tags"]
    releases, branches, compare = record["releases"], record["branches"], record["compare"]
    commits, files, pulls = compare["commits"], compare["files"], record["pulls"]
    row = next((ln for ln in (ctx.root / PORT_DOC).read_text(encoding="utf-8").splitlines()
                if ln.startswith("| C20 |")), "")
    cells, problems = _cells(row) + [""] * 7, []
    _rc5_record(record, tags, problems)
    notes = releases["v0.4.0-rc5"]["notes"]
    _expect(problems, "C20 status", cells[5], "not ported")
    link_re = r"\(https://github\.com/logos-blockchain/logos-execution-zone/pull/(\d+)\)"
    found = sorted(map(int, re.findall(link_re, row)))
    _expect(problems, "C20 pull links", found, sorted(p["number"] for p in pulls))
    quotations = re.findall(r'"([^"\n]{20,})"', row)
    bodies = [p["body"] for p in pulls] + [notes]
    for quotation in quotations:
        if not any(quotation in body for body in bodies):
            problems.append(f"C20 quotation absent from the pull bodies and rc5 notes: {quotation}")
    for citation in (RC5_RECORD, "python3 -I scripts/verify.py lez040-rc5"):
        if citation not in cells[6]:
            problems.append(f"C20 Evidence does not cite {citation}")
    if RC5_HEAD[:8] not in row:
        problems.append(f"C20 does not name {RC5_HEAD[:8]}")
    class_counts = dict.fromkeys((name for name, _ in RC5_CLASSES), 0)
    for entry in files:
        name = entry["filename"]
        kind = next((key for key, prefix in RC5_CLASSES if name.startswith(key) if prefix), None)
        kind = kind or next((key for key, prefix in RC5_CLASSES if name == key if not prefix), None)
        if kind is None:
            problems.append(f"rc5 changes {name}, which no class of C20 decides")
        else:
            class_counts[kind] += 1
    scanned = 0
    ffi_names = tuple("sequencer_ffi_" + name for name in ("start_sequencer", "setup", "is_healthy"))
    for rel, path in _rc5_tree_files(ctx.root):
        scanned += 1
        data = path.read_bytes()
        for name in ffi_names:
            if name.encode() in data:
                problems.append(f"{rel}: contains forbidden core FFI call {name}")
    service = "sequencer_" + "service"
    scripts = [ctx.root / f"checkpoint/attestor/{name}" for name in ("zone-lib.sh", "zone-v040.sh")]
    running = any(re.search(rf"(?<![\w]){service}(?![\w])", line) for path in scripts
                  for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
    if not running:
        problems.append("zone-lib.sh and zone-v040.sh: no non-comment line runs sequencer_service")
    # The reserve the local zones run with: LEZ v0.4.0's devnet configuration, which zone-v040.sh starts from, as
    # recorded (#1157's stall needs a 12% reserve and no re-funding; v0.4.0's devnet re-funds after 300 slots).
    devnet = record.get("v040_devnet_sequencer_config", {})
    _expect(problems, "devnet configuration's commit", devnet.get("commit"), RC5_V040)
    reserve = (devnet.get("bedrock_config") or {})
    zone_v040 = (ctx.root / "checkpoint/attestor/zone-v040.sh").read_text(encoding="utf-8")
    if devnet.get("path", "").rsplit("/", 1)[0] not in zone_v040:
        problems.append(f"zone-v040.sh does not start from {devnet.get('path')!r}'s directory")
    stated = f"(12%, with `stale_refund_slots` 300,"
    wanted = f"({reserve.get('priority_fee_percent')}%, with `stale_refund_slots` {reserve.get('stale_refund_slots')},"
    if wanted not in row:
        problems.append(f"C20 does not state the devnet reserve as recorded: {wanted!r} (the row's form: {stated!r})")
    install = (ctx.root / "deploy/testnet/install.sh").read_text(encoding="utf-8")
    fee = re.search(r'\["priority_fee_percent"\]\s*=\s*(\d+)', install)
    value = int(fee.group(1)) if fee else None
    if value is None or value < 150:
        problems.append(f"deploy/testnet/install.sh priority_fee_percent is {value}, expected at least 150")
    if value is None or f"`priority_fee_percent` {value}" not in row:
        problems.append(f"C20 does not state `priority_fee_percent` {value} as install.sh sets it")
    fail_if(problems, "LEZ v0.4.0-rc5 and C20")
    return [f"{len(commits)} compare commits; main=v0.4.0, dev=rc5 {RC5_HEAD[:8]}, published after v0.4.0",
            f"{len(files)} changed files by C20 class: " + ", ".join(f"{k}={v}" for k, v in class_counts.items()),
            f"{len(pulls)} pulls and {len(quotations)} quotations checked against the record",
            f"{scanned} Ferrata files scanned; zone scripts run {service}; priority_fee_percent={value} in install and C20"]


# The rows the catalogue must hold (more may follow), so that a renamed header cannot leave nothing to check.
EXPECTED_ROWS = tuple(f"C{i}" for i in range(1, 21)) + ("S1", "S2", "S3")
# Where a run's record lives: a "recorded run" path must be one, not any file a check happens to read.
RUN_RECORD_DIRS = ("e2e/runs/", "cli/results/", "docs/port-v0.4.0/image-ids/", "docs/port-v0.4.0/harness-",
                   "docs/port-v0.4.0/ci-", "idl/generated/", "lez/results/")
# A "tested on v0.4.0" row needs at least one command that is about v0.4.0: a lez040 check, or a path or flag that
# names it (any CI test would otherwise do).
V040_MARKERS = ("lez040", "lez_040", "v040", "v0.4.0", "lez-0-4-0", "lez_0_4_0", "lez-a255b42c")


def _words(command: str) -> list:
    """The command's shell words, a `#` comment dropped (a marker in a comment is no part of what runs)."""
    import shlex
    try:
        return shlex.split(command, comments=True)
    except ValueError:
        return command.split("#", 1)[0].split()


def _is_run_record(path: str) -> bool:
    p = path.rstrip("/")
    web = p.startswith("deploy/testnet/web/results/") or (p.startswith("deploy/testnet/web/") and "/test/results/" in p + "/")
    return web or any(p.startswith(d) and len(p) > len(d.rstrip("/")) for d in RUN_RECORD_DIRS)


def _about_v040(command: str) -> bool:
    tokens = _words(command)
    if "scripts/verify.py" in tokens:
        return any(t.startswith("lez040-") for t in tokens)
    return any(marker in token for token in tokens for marker in V040_MARKERS)


CI_FILES = (".github/workflows", "justfile", "scripts/ci")
COMMAND_RE = re.compile(
    r"`((?:[A-Za-z_][A-Za-z0-9_]*=[^\s`]+\s+)*(?:python3|node|cargo|bash|just|forge) [^`]*)`")


def _tested_commands(evidence: str) -> list[str]:
    return COMMAND_RE.findall(evidence)


_CI_MODEL = None


def _load_ci_model():
    global _CI_MODEL
    if _CI_MODEL is None:
        path = Path(__file__).resolve().parents[1] / "ci" / "ci_model.py"
        spec = importlib.util.spec_from_file_location("ferrata_verify_ci_model", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _CI_MODEL = module
    return _CI_MODEL


_ROW_CHECKER = None


def _load_row_checker():
    """scripts/ci/check-row-tests.py, for main_push_filter: the rule by which a job under ci.yml's path filter runs on
    every push to main (the row checker and this catalogue read the jobs alike)."""
    global _ROW_CHECKER
    if _ROW_CHECKER is None:
        path = Path(__file__).resolve().parents[1] / "ci" / "check-row-tests.py"
        spec = importlib.util.spec_from_file_location("ferrata_verify_row_checker", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _ROW_CHECKER = module
    return _ROW_CHECKER


class _CIRuns:
    """The repository copy's CI jobs, with ci_model's root set only while its helpers read that copy. A job whose only
    condition is ci.yml's path filter is read without it: that filter holds on every push to main (check-row-tests.py's
    main_push_filter, which checks the job `changes` that sets it)."""

    def __init__(self, root: Path):
        self.root, self.model, self.traces = root, _load_ci_model(), {}
        previous = self.model.ROOT
        self.model.ROOT = root
        try:
            self.jobs = self.model.jobs(root)
            row_checker = _load_row_checker()
            for name, job in list(self.jobs.items()):
                if row_checker.main_push_filter(self.jobs, name):
                    job.spec = {k: v for k, v in job.spec.items() if k != "if"}
            if (root / ".git").exists():
                self.tracked = self.model.tracked_paths()
            else:
                self.tracked = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        finally:
            self.model.ROOT = previous

    def trace(self, name: str):
        if name not in self.traces:
            previous = self.model.ROOT
            self.model.ROOT = self.root
            try:
                self.traces[name] = self.model.trace(self.jobs[name], self.tracked)
            finally:
                self.model.ROOT = previous
        return self.traces[name]

    def ordered_jobs(self):
        # C1's quick verify citation is the common case; the other jobs need not be traced once it qualifies.
        return sorted(self.jobs.items(), key=lambda item: item[0] != "verify")

    def _cargo_or_forge(self, cmd, path: str):
        probe = self.model.Cmd(cmd.argv, cmd.cwd, cmd.env, cmd.origin)
        previous = self.model.ROOT
        self.model.ROOT = self.root
        try:
            if path.endswith(".rs"):
                return self.model.cargo_runs(probe, path)
            return self.model.forge_runs(probe, path)
        finally:
            self.model.ROOT = previous

    def _selected(self, cmd, path: str, tokens: list[str]):
        """Would this command select path, before considering its guard? (selected, selection reason)."""
        if path.endswith((".rs", ".sol")):
            selected, why = self._cargo_or_forge(cmd, path)
            return selected, "" if selected else why
        if path.endswith(".sh"):
            selected = self.model.script_invoked(cmd, self.tracked) == path
            if selected and path == "scripts/ci/lez-harness.sh":
                wanted = next((tokens[i + 1] for i, token in enumerate(tokens[:-1])
                               if token == "--shard"), None)
                wanted = wanted or next((t.split("=", 1)[1] for t in tokens if t.startswith("--shard=")), None)
                actual = next((cmd.argv[i + 1] for i, token in enumerate(cmd.argv[:-1])
                               if token == "--shard"), None)
                actual = actual or next((t.split("=", 1)[1] for t in cmd.argv if t.startswith("--shard=")), None)
                if wanted is not None and actual != wanted:
                    return False, f"the traced command selects shard {actual!r}, not {wanted!r}"
                for name in ("FERRATA_LEZ_TAG", "FERRATA_CI_LEZ_TAG"):
                    given = next((t.split("=", 1)[1] for t in tokens if t.startswith(name + "=")), None)
                    if given is not None and cmd.env.get(name) != given:
                        return False, f"the traced command's {name} is {cmd.env.get(name)!r}, not {given!r}"
            return selected, "no command of a job invokes it"
        selected = path in cmd.argv
        return selected, "the command's words do not contain the path"

    @staticmethod
    def _trigger_reason(job) -> str:
        triggers = ", ".join(job.triggers) or "no trigger"
        return f"the job runs only on {triggers}, not on push or pull request"

    TAG = "v0.4.0"  # the LEZ tag a gating run must select (checks_lez041's subclass: v0.4.1)

    def _about_here(self, command: str, cmd) -> bool:
        return _about_v040(command) or any(cmd.env.get(name) == "v0.4.0"
                                             for name in ("FERRATA_LEZ_TAG", "FERRATA_CI_LEZ_TAG"))

    def _path_gates(self, command: str, path: str):
        tokens, reasons, misses = _words(command), [], []
        for name, job in self.ordered_jobs():
            for cmd in self.trace(name):
                selected, selection_why = self._selected(cmd, path, tokens)
                if not selected:
                    # Keep selection diagnostics short, and behind guards/triggers of commands that do select the file.
                    if path.endswith((".rs", ".sol")) and cmd.argv[:2] != ["cargo", "test"] and selection_why:
                        continue
                    if selection_why not in ("not cargo", "not cargo test", "not forge test", "no command of a job invokes it",
                                             "the command's words do not contain the path"):
                        misses.append(f"{name}: `{' '.join(cmd.argv)}`: {selection_why}")
                    continue
                if cmd.guard:
                    reasons.append(f"{name}: {cmd.guard}")
                elif not job.on_change:
                    reasons.append(f"{name}: {self._trigger_reason(job)}")
                elif not self._about_here(command, cmd):
                    reasons.append(f"{name}: it runs, but neither the command nor its environment selects LEZ {self.TAG}")
                else:
                    return True, []
        reasons = list(dict.fromkeys(reasons or misses[:3]))
        if not reasons:
            reasons.append("no command of an on_change job runs it")
        return False, "; ".join(reasons)

    def _verify_all_gates(self):
        reasons = []
        for name, job in self.ordered_jobs():
            for cmd in self.trace(name):
                previous = self.model.ROOT
                self.model.ROOT = self.root
                try:
                    selected = self.model.script_invoked(cmd, self.tracked) == "scripts/verify.py" and "--all" in cmd.argv
                finally:
                    self.model.ROOT = previous
                if not selected:
                    continue
                if cmd.guard:
                    reasons.append(f"{name}: {cmd.guard}")
                elif not job.on_change:
                    reasons.append(f"{name}: {self._trigger_reason(job)}")
                else:
                    return True, []
        return False, "; ".join(dict.fromkeys(reasons)) or "no unguarded on_change job runs scripts/verify.py --all"


def _verify_ids(tokens: list[str]):
    """Check IDs of exactly `python3 -I scripts/verify.py ...`, after any leading NAME=value assignments."""
    while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
        tokens = tokens[1:]
    if tokens[:3] != ["python3", "-I", "scripts/verify.py"]:
        return None
    return [t for t in tokens[3:] if not t.startswith("-")]


def _registered_command(command: str) -> bool:
    tokens = _words(command)
    ids = _verify_ids(tokens)
    if ids is not None:
        return bool(ids) and all(i in REGISTRY for i in ids)
    return any(((" ".join(c.argv) if c.argv else c.shell) == command) for c in REGISTRY.values())


def _command_gates(ctx, command: str, ci: _CIRuns | None = None):
    """(qualifies, reason): the cited command gates push/pull-request CI on LEZ v0.4.0."""
    tokens = _words(command)
    ids = _verify_ids(tokens)
    if ids is not None:
        missing = [i for i in ids if i not in REGISTRY]
        if not ids or missing:
            return False, "not every ID is a registered check" + (f": {', '.join(missing)}" if missing else "")
        wrong_tier = [i for i in ids if REGISTRY[i].tier != "quick"]
        if wrong_tier:
            return False, f"not in the quick tier --all runs: {', '.join(wrong_tier)}"
        return (ci or _CIRuns(ctx.root))._verify_all_gates()
    if "scripts/verify.py" in tokens:
        return False, "the verifier command is not exactly python3 -I scripts/verify.py ID ..."
    paths = [Path(_under_root(ctx, t)).as_posix() for t in tokens
             if "/" in t and Path(t).suffix in (".rs", ".sol", ".sh", ".py", ".mjs", ".js") and _under_root(ctx, t)]
    if not paths:
        return False, "it is no quick registered verify command and names no existing test path"
    ci = ci or _CIRuns(ctx.root)
    failures = []
    for path in paths:
        ok, why = ci._path_gates(command, path)
        if ok:
            return True, ""
        failures.append(f"{path}: {why}")
    return False, "; ".join(failures)


def _command_runs_somewhere(ctx, command: str) -> bool:
    """Compatibility name: now specifically a command whose failure gates on-change CI on LEZ v0.4.0."""
    from . import catalog
    from .core import ROOT
    catalog.load(ROOT)
    return _command_gates(ctx, command)[0]


def _commit_exists(git_dir: Path, commit: str) -> bool:
    from .history import resolve  # an id recorded before the history rewrite, read at the commit that replaced it
    p = subprocess.run(["git", "cat-file", "-e", f"{resolve(git_dir, commit)}^{{commit}}"], cwd=git_dir,
                       capture_output=True, text=True)
    return p.returncode == 0


# The records the catalogue's recorded-run rows cite beyond SPEL's (each read by another lez040 check), so that a
# copy of this check's inputs holds them.
CITED_RECORDS = ("e2e/runs/zone-v040-vote-1", "e2e/runs/zone-v040-vote-2", "e2e/runs/ci-sequencer-attest-v040",
                 "cli/results/v040-e2e-1", "e2e/runs/ci-zone-v040", "docs/port-v0.4.0/ci-6a539b7f",
                 "docs/port-v0.4.0/harness-a7a45cb6", "docs/port-v0.4.0/image-ids", "e2e/runs/zone-bridge-v040",
                 "e2e/runs/zone-v040-standalone-1", "lez/results/v0.4.0/costs", "lez/results/v0.4.0/p4-minimum",
                 "docs/port-v0.4.0/ci-box-992bdab0", "cli/results/v040-standalone-1", "e2e/runs/v040-roundtrip-1",
                 "deploy/testnet/web/results/v040-live-1", "e2e/runs/zone-v040-four-keys-1",
                 "e2e/runs/ci-zone-v040-gate-2", "e2e/runs/ci-sequencer-attest-v040-gate-2",
                 # GitHub's runs the table's statuses cite since the evidence wording was dated (k36 M2)
                 "docs/port-v0.4.0/ci-82594a81", "docs/port-v0.4.0/ci-seq-82594a81", "docs/port-v0.4.0/ci-51a246c2",
                 "docs/port-v0.4.0/ci-seq-51a246c2",
                 # the real post-F-1 proofs C19 and S3 cite (30 November; lez040-checkpoint-pins reads them)
                 "e2e/runs/zone-bridge-v040-f1", "e2e/runs/zone-v040-rule-a-f1")

# The port's unpublished development history: ids the catalogue and records name, published as one commit.
UNPUBLISHED = "docs/port-v0.4.0/unpublished-commits.txt"
PUBLISHED_PORT = "6a539b7f"


def _unpublished_ids(root: Path) -> set:
    path = root / UNPUBLISHED
    if not path.is_file():
        return set()
    return {line.split()[0] for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")}


@check(id="lez040-catalogue", family="docs", mode="offline", rows=(), evidence=(),
       title="The v0.4.0 port catalogue's statuses held to the evidence they name",
       what="rows C1-C20 and S1-S3 present, each with an allowed status; building commits in git (or the port's listed "
            "unpublished history, published as 6a539b7f); tested rows with one test an unguarded push/pull-request job "
            "runs on v0.4.0 (a verify.py re-check alone does not count); recorded-run paths a lez040 check reads",
       against="docs/port-v0.4.0.md, this clone's git objects, the cited files, CI's traced jobs and the checks' inputs",
       needs=("python3", "git"),
       inputs=(PORT_DOC, RC5_RECORD, UNPUBLISHED) + tuple(_spel_paths(tree)[0] for _, tree in SPEL_RUNS) + CI_FILES
       + CITED_RECORDS)
def lez040_catalogue(ctx):
    from . import catalog  # a tamper test may import this module without loading the rest
    from .core import ROOT
    catalog.load(ROOT)
    text = (ctx.root / PORT_DOC).read_text(encoding="utf-8")
    problems = []
    if "**Status of " not in text:
        problems.append(f"{PORT_DOC}: no '**Status of ' line")
    rows = list(_catalogue_rows(text))
    row_text = {line.split('|')[1].strip(): line for line in text.splitlines() if re.match(r"\| [CS]\d+ \|", line)}
    missing = [r for r in EXPECTED_ROWS if r not in {row_id for row_id, _, _ in rows}]
    if missing:
        problems.append(f"{PORT_DOC}: no row {', '.join(missing)} in a table with Status and Evidence columns")
    counts = {status: 0 for status in ("not started", "building", "tested on v0.4.0", "recorded run", "not ported")}
    git_dir = getattr(ctx, "git_dir", None) or ctx.root
    needs_git = any(status == "building" for _, status, _ in rows)
    if needs_git and (shutil.which("git") is None or not (git_dir / ".git").exists()):
        raise Skipped(f"building rows need git and the repository objects at {git_dir}")
    checked_commits = {}
    unpublished = _unpublished_ids(ctx.root)
    other_inputs = {rel for cid, registered in REGISTRY.items()
                    if cid.startswith("lez040-") and cid != "lez040-catalogue" for rel in registered.inputs}
    for row_id, status, evidence in rows:
        if status not in counts:
            problems.append(f"{row_id}: unknown status {status!r}")
            continue
        counts[status] += 1
        if status == "building":
            commits = re.findall(r"`([0-9A-Fa-f]{8,40})`", evidence)
            if not commits:
                problems.append(f"{row_id}: building evidence names no backticked commit id")
            for commit in commits:
                if commit not in checked_commits:
                    # A commit of the unpublished history counts when its published commit is in the clone.
                    checked_commits[commit] = _commit_exists(git_dir, commit) or (
                        commit in unpublished and _commit_exists(git_dir, PUBLISHED_PORT))
                if not checked_commits[commit]:
                    problems.append(f"{row_id}: building commit {commit} is not a commit in this repository nor one of "
                                    f"{UNPUBLISHED} (published as {PUBLISHED_PORT})")
        elif status == "tested on v0.4.0":
            commands = _tested_commands(evidence)
            if not commands:
                problems.append(f"{row_id}: tested on v0.4.0 evidence has no backticked command with an allowed runner")
            for command in commands:
                for token in command.split():
                    if "/" in token and _under_root(ctx, token) is None:
                        problems.append(f"{row_id}: command path {token!r} does not exist under the repository root")
            outcomes = {}
            if commands:
                ci = _CIRuns(ctx.root)
                # A quick verify citation is the usual qualifying one; at least one, not every citation, must qualify.
                # Only a test CI runs can make a row tested: a verify.py check re-reads a record or the source, so it
                # is checked (registered, quick tier) but does not qualify the row by itself.
                for command in sorted(commands, key=lambda c: _verify_ids(_words(c)) is not None):
                    ok, why = _command_gates(ctx, command, ci)
                    if ok and _verify_ids(_words(command)) is not None:
                        ok, why = False, "a verify.py re-check, not a test: it backs the row but does not make it tested"
                    outcomes[command] = (ok, why)
                    if ok:
                        break
            if commands and not any(ok for ok, _ in outcomes.values()):
                for command in commands:
                    why = outcomes[command][1]
                    if not _registered_command(command):
                        problems.append(f"{row_id}: the command {command!r} is no registered check, names none, and is no "
                                        f"test CI runs: {why}")
                    else:
                        problems.append(f"{row_id}: the command {command!r} does not gate an on_change CI run on LEZ "
                                        f"v0.4.0: {why}")
            if commands and not any(ok for ok, _ in outcomes.values()) and not any(_about_v040(c) for c in commands):
                problems.append(f"{row_id}: tested on v0.4.0, but no command is about v0.4.0 (a lez040 check, or a "
                                "path or flag naming v0.4.0)")
        elif status == "recorded run":
            paths = re.findall(r"`([^`\s]+/[^`\s]*)`", evidence)
            existing = [_under_root(ctx, path) for path in paths]
            if not any(existing):
                problems.append(f"{row_id}: recorded run names no existing backticked repository path")
            for path, present in zip(paths, existing):
                if present is None:
                    problems.append(f"{row_id}: recorded-run path {path} does not exist under the repository root")
                elif not _is_run_record(path):
                    problems.append(f"{row_id}: recorded-run path {path} is not a run's record (under "
                                    f"{', '.join(RUN_RECORD_DIRS)}, deploy/testnet/web/results/ or deploy/testnet/web/*/test/results/)")
                elif not _read_by(path, other_inputs):
                    problems.append(f"{row_id}: recorded-run path {path} is in no other lez040 check's inputs")
        elif status == "not ported":
            # A change after v0.4.0 decided against: LEZ's pull requests linked, and a record of what LEZ changed
            # (under docs/port-v0.4.0/) that another lez040 check reads and holds the row to.
            if not re.search(r"\(https://github\.com/logos-blockchain/logos-execution-zone/pull/\d+\)", row_text.get(row_id, "")):
                problems.append(f"{row_id}: not ported, but no LEZ pull request is linked in the row")
            records = [p for p in re.findall(r"`([^`\s]+/[^`\s]*)`", evidence) if p.startswith(f"{PORT_DIR}/")]
            if not records:
                problems.append(f"{row_id}: not ported, but the evidence cites no record under {PORT_DIR}/")
            for path in records:
                if _under_root(ctx, path) is None:
                    problems.append(f"{row_id}: not-ported record {path} does not exist under the repository root")
                elif not _read_by(path, other_inputs):
                    problems.append(f"{row_id}: not-ported record {path} is in no other lez040 check's inputs")
    fail_if(problems, "the LEZ v0.4.0 catalogue")
    summary = ", ".join(f"{counts[status]} {status}" for status in counts)
    return [
        f"{len(rows)} catalogue rows: {summary}; the page has its **Status of line",
        f"building: {len(checked_commits)} distinct commit ids found in this clone's git objects; tested on v0.4.0: "
        "every command has an allowed runner and every path it names exists",
        "recorded run: every cited path exists, is a run's record and is an input of another lez040 check (which "
        "CI's verify job runs); tested on v0.4.0: one test path an unguarded on_change job runs on v0.4.0 (a cited "
        "verify.py check must be registered and of the quick tier, but does not qualify a row alone; this check runs "
        "none of them)",
    ]


command(id="lez040-spel-rerun", family="hash", mode="offline", tier="tests", timeout=3600,
        needs=("bash", "cargo", "git"),
        shell="FERRATA_REV=b612b652 bash idl/spel-v2/run-at.sh f739d8a lez-a255b42c && git diff --exit-code -- "
              "idl/generated/at-f739d8a-lez-a255b42c/ferrata_attestation.idl-v2.json "
              "idl/generated/at-f739d8a-lez-a255b42c/ferrata_bridge.idl-v2.json "
              "idl/generated/spel-v2-f739d8a-lez-a255b42c.txt",
        title="SPEL's generator and decoder rerun on LEZ v0.4.0: the committed IDLs and log reproduced",
        what="idl/spel-v2/run-at.sh f739d8a lez-a255b42c (SPEL's head f739d8a, lee_core patched to LEZ v0.4.0), then git "
             "diff of what it wrote against the committed files",
        against="idl/generated/at-f739d8a-lez-a255b42c/*.idl-v2.json and idl/generated/spel-v2-f739d8a-lez-a255b42c.txt "
                "(needs upstream/spel-f739d8a and upstream/lez-a255b42c beside the repository: idl/README.md)",
        inputs=("idl/spel-v2", "idl/generated/at-f739d8a-lez-a255b42c/ferrata_attestation.idl-v2.json",
                "idl/generated/at-f739d8a-lez-a255b42c/ferrata_bridge.idl-v2.json",
                "idl/generated/spel-v2-f739d8a-lez-a255b42c.txt"))
