"""Offline re-checks of the LEZ v0.4.1 port's own records (docs/port-v0.4.1.md).

The selector is parsed as shell text, never run; the tag record is GitHub's `git ls-remote` as read once and
committed (docs/port-v0.4.1/lez-tags.json). The catalogue check holds the page's Status column to the evidence it
names, as `lez040-catalogue` does for v0.4.0, without v0.4.0's CI tracing (no v0.4.1 row is tested yet).
"""
from __future__ import annotations

import json
import re
import shutil

from .core import CheckFailed, Skipped, check, fail_if

SELECTOR = "lez/scripts/lez-select.sh"
TAG_RECORD = "docs/port-v0.4.1/lez-tags.json"
LOCK_PATCH = "lez/lockfiles/v0.4.1.patch"
FETCH = "scripts/fetch-upstream.sh"
LIVE_ENV = "lez/live/env.sh"
TAG = "v0.4.1"
# Logos Blockchain 0.4.0 and zone-sdk v0.2.1 as LEZ v0.4.1's Cargo.lock pins them (LEZ #1160, #1174).
LOGOS_BLOCKCHAIN = "git+https://github.com/logos-blockchain/logos-blockchain.git?tag=0.4.0#445493b010c45601f4f38fb99e4b124f0668aa1c"
ZONE_SDK_TAG = "v0.2.1"
DRIVER_LOCKS = ("live/driver/Cargo.lock", "crown/driver/Cargo.lock", "updater/sequencer/Cargo.lock")


def _array(text: str, name: str) -> list[str]:
    m = re.search(rf"^{re.escape(name)}=\((.*?)\)", text, re.S | re.M)
    if not m:
        raise CheckFailed(f"{SELECTOR}: no shell array {name}")
    return m.group(1).split()


def _function(text: str, name: str) -> str:
    m = re.search(rf"^{re.escape(name)}\(\) \{{(.*?)\}}$", text, re.S | re.M)
    if not m:
        raise CheckFailed(f"{SELECTOR}: no function {name}")
    return m.group(1)


def _selector_inputs() -> tuple[str, ...]:
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    out = [SELECTOR, TAG_RECORD, LOCK_PATCH, FETCH, LIVE_ENV]
    try:
        text = (root / SELECTOR).read_text(encoding="utf-8")
        out.extend(f"lez/{d}/Cargo.toml" for d in _array(text, "featured"))
        patch = (root / LOCK_PATCH).read_text(encoding="utf-8")
        out.extend(f"lez/{p}" for p in re.findall(r"^(?:--- a/|\+\+\+ b/)([^\n]+)$", patch, re.M))
    except (OSError, CheckFailed):
        pass
    return tuple(dict.fromkeys(out))


@check(id="lez041-selector", family="hash", mode="offline", rows=(), evidence=(),
       title="The LEZ tag selector's v0.4.1 against LEZ's published tag, pins and lockfiles",
       what="lez-select.sh's v0.4.1 commit, feature, RISC Zero generation, the featured manifests' lez-041 and "
            "lockfiles/v0.4.1.patch",
       against="docs/port-v0.4.1/lez-tags.json (GitHub's tag list and LEZ's root Cargo.toml at the tag), the committed "
               "manifests and lockfiles, scripts/fetch-upstream.sh and lez/live/env.sh",
       inputs=_selector_inputs())
def lez041_selector(ctx):
    text = (ctx.root / SELECTOR).read_text(encoding="utf-8")
    record = json.loads((ctx.root / TAG_RECORD).read_text(encoding="utf-8"))
    problems = []

    commit = re.findall(rf"^\s+{re.escape(TAG)}\) echo ([0-9a-f]{{40}}) ;;$", _function(text, "commit_of"), re.M)
    entry = record.get("tags", {}).get(TAG, {})
    raw = {c: t for c, t in (line.split("\t") for line in record.get("ls_remote", []) if "\t" in line)}
    raw_commit = next((c for c, ref in raw.items() if ref in (f"refs/tags/{TAG}", f"refs/tags/{TAG}^{{}}")), None)
    if len(commit) != 1:
        problems.append(f"commit_of: expected one {TAG} line with a 40-hex commit, found {len(commit)}")
    elif commit[0] != entry.get("commit") or commit[0] != raw_commit:
        problems.append(f"{TAG}: selector commit {commit[0]}, record {entry.get('commit')}, raw ls_remote {raw_commit}")

    features = _function(text, "features_of")
    if not re.search(rf"{re.escape(TAG)}\) echo '\"lez-041\"' ;;", features):
        problems.append(f"features_of: {TAG} does not select feature lez-041")
    if not re.search(r"\*\) echo '\"lez-040\"' ;;", features):
        problems.append("features_of: the default branch is no longer lez-040 (v0.4.0's selection would change)")
    if not re.search(rf"case \"\$1\" in v0\.4\.0\|{re.escape(TAG)}\) return 0", _function(text, "is_040")):
        problems.append(f"is_040: {TAG} is not in v0.4.0's generation (RISC Zero, loader path, guest twins)")
    gen = _function(text, "generation_of")
    if "is_040" not in gen or "echo v0.4.0" not in gen:
        problems.append("generation_of: does not map v0.4.0's generation to v0.4.0's RISC Zero pins")
    if 'risc0_of "$(generation_of "$2")"' not in text:
        problems.append("repin: the RISC Zero pins are not chosen by generation_of")
    triple = (entry.get("risc0") or {})
    v040 = record.get("tags", {}).get("v0.4.0", {}).get("risc0") or {}
    m = re.search(r'^risc0_of\(\) \{ if \[ "\$1" = v0\.4\.0 \]; then echo "([0-9.]+) ([0-9.]+) ([0-9.]+)"', text, re.M)
    pins = dict(zip(("risc0-zkvm", "risc0-build", "risc0-zkos-v1compat"), m.groups())) if m else {}
    if not pins or triple != pins or v040 != pins:
        problems.append(f"{TAG}'s RISC Zero pins {triple} (record), v0.4.0's {v040} (record), risc0_of v0.4.0 {pins}: "
                        "not all equal")
    if entry.get("zone_sdk_tag") != ZONE_SDK_TAG:
        problems.append(f"{TAG}: the record's zone-sdk tag is {entry.get('zone_sdk_tag')!r}, not {ZONE_SDK_TAG}")

    for directory in _array(text, "featured"):
        rel = f"lez/{directory}/Cargo.toml"
        manifest = (ctx.root / rel).read_text(encoding="utf-8")
        if not re.search(r'^lez-041 = \["lez-040"\]$', manifest, re.M):
            problems.append(f'{rel}: no line lez-041 = ["lez-040"]')

    patch = (ctx.root / LOCK_PATCH).read_text(encoding="utf-8")
    paths = re.findall(r"^\+\+\+ b/([^\n]+)$", patch, re.M)
    for name in paths:
        if not name.endswith("Cargo.lock") or not (ctx.root / "lez" / name).is_file():
            problems.append(f"{LOCK_PATCH}: patches {name}, not an existing lez/ Cargo.lock")
    sections = dict(re.findall(r"^\+\+\+ b/([^\n]+)\n(.*?)(?=^--- a/|\Z)", patch, re.S | re.M))
    for name in DRIVER_LOCKS:
        body = sections.get(name, "")
        if f'+source = "{LOGOS_BLOCKCHAIN}"' not in body:
            problems.append(f"{LOCK_PATCH}: {name} does not move to Logos Blockchain 0.4.0 (445493b0)")
        if f"logos-zone-sdk.git?tag={ZONE_SDK_TAG}#" not in body:
            problems.append(f"{LOCK_PATCH}: {name} does not move to zone-sdk {ZONE_SDK_TAG}")
        if re.search(r"^\+source = .*tag=0\.4\.0-rc\.2#", body, re.M):
            problems.append(f"{LOCK_PATCH}: {name} still adds a Logos Blockchain 0.4.0-rc.2 source")

    c = commit[0] if len(commit) == 1 else "?"
    if f"{TAG}:{c}" not in (ctx.root / FETCH).read_text(encoding="utf-8"):
        problems.append(f"{FETCH}: does not fetch {TAG} at {c}")
    if f'{TAG}) LEZ_COMMIT="${{LEZ_COMMIT:-{c}}}" ;;' not in (ctx.root / LIVE_ENV).read_text(encoding="utf-8"):
        problems.append(f"{LIVE_ENV}: does not name {TAG} at {c}")
    fail_if(problems, "the LEZ v0.4.1 selector")
    return [
        f"{TAG}: the selector's commit {c[:8]} is LEZ's tag as GitHub listed it at {record['read_at']}",
        f"{TAG}: feature lez-041; RISC Zero pins v0.4.0's ({' '.join(pins.values())}), as LEZ's root Cargo.toml at the tag; "
        f"zone-sdk {ZONE_SDK_TAG}",
        f"{len(_array(text, 'featured'))} featured manifests: lez-041 implies lez-040",
        f"{LOCK_PATCH}: {len(paths)} existing lockfiles; the three drivers' on Logos Blockchain 0.4.0 and zone-sdk "
        f"{ZONE_SDK_TAG}",
    ]


IDS_V041 = "lez/results/v0.4.1/ids-v0.4.1.tsv"
IDS_V040 = "lez/results/v0.4.0/ids-v0.4.0.tsv"
IDS_RECORD = "lez/results/v0.4.1/image-ids.md"
CROWN = "lez/crown/driver/src/crown.rs"
WALLET = "cli/wallet/src/deployed.rs"
MODULE = "modules/ferrata_bridge_module/rust-lib/calls/src/net.rs"


def _ids(text: str) -> dict[str, list[str]]:
    rows = [line.split("\t") for line in text.splitlines() if line.strip()]
    if not rows or rows[0] != ["guest", "image_id", "binary_sha256", "binary_bytes", "elf_sha256"]:
        raise CheckFailed("an ids table without guest-ids.sh's header")
    return {r[0]: r for r in rows[1:]}


@check(id="lez041-image-ids", family="hash", mode="offline", rows=(), evidence=(),
       title="The lez/ guests' v0.4.1 image ids: the table, its record and the drivers' pins agree",
       what="lez/results/v0.4.1/ids-v0.4.1.tsv (guest-ids.sh's table, which CI's lez-041-guests diffs a fresh build with), "
            "the record's table and loader caps, the v0.4.1 bridge pins of crown-driver, the CLI wallet and the bridge module",
       against="lez/results/v0.4.1/image-ids.md, lez/results/v0.4.0/ids-v0.4.0.tsv, lez/crown/driver/src/crown.rs, "
               "cli/wallet/src/deployed.rs, the bridge module's net.rs",
       inputs=(IDS_V041, IDS_V040, IDS_RECORD, CROWN, WALLET, MODULE))
def lez041_image_ids(ctx):
    v041 = _ids((ctx.root / IDS_V041).read_text(encoding="utf-8"))
    v040 = _ids((ctx.root / IDS_V040).read_text(encoding="utf-8"))
    record = (ctx.root / IDS_RECORD).read_text(encoding="utf-8")
    problems = []
    if set(v041) != set(v040):
        problems.append(f"{IDS_V041} names {sorted(set(v041) ^ set(v040))} unlike {IDS_V040}")
    rows = {}
    for m in re.finditer(r"^\| `([a-z0-9_]+)` \| `(0x[0-9a-f]{10})…` \| `(0x[0-9a-f]{64})` \| `([0-9a-f]{64})` \| ([0-9,]+) \| (\d+) \| ([0-9,]+) \|$",
                         record, re.M):
        rows[m.group(1)] = m.groups()
    for guest, row in v041.items():
        r = rows.get(guest)
        if r is None:
            problems.append(f"{IDS_RECORD}: no row for {guest}")
            continue
        if (r[2], r[3], int(r[4].replace(",", ""))) != (row[1], row[2], int(row[3])):
            problems.append(f"{IDS_RECORD}: {guest}'s id, binary sha256 or size differ from {IDS_V041}")
        if guest in v040 and not v040[guest][1].startswith(r[1]):
            problems.append(f"{IDS_RECORD}: {guest}'s v0.4.0 id {r[1]}… is not {IDS_V040}'s")
        if guest in v040 and v040[guest][1] == row[1]:
            problems.append(f"{guest}: the v0.4.1 id equals the v0.4.0 one; the record says every id changed")
        if int(r[5]) > 8 or int(r[6].replace(",", "")) > 4 << 20:
            problems.append(f"{IDS_RECORD}: {guest} is over LEZ v0.4.1's loader caps (8 segments, 4 MiB)")
    if len(rows) != len(v041):
        problems.append(f"{IDS_RECORD}: {len(rows)} table rows for {len(v041)} guests")
    crown = (ctx.root / CROWN).read_text(encoding="utf-8")
    pin = re.search(r'#\[cfg\(feature = "lez-041"\)\]\npub const BRIDGE_IMAGE_ID: &str = "([0-9a-f]{64})";', crown)
    bridge = v041.get("ferrata_bridge", [None, None])[1]
    if not pin or "0x" + pin.group(1) != bridge:
        problems.append(f"{CROWN}: the lez-041 BRIDGE_IMAGE_ID is not {IDS_V041}'s ferrata_bridge")
    wallet = re.search(r'#\[cfg\(feature = "lez-041"\)\]\npub const F13_IMAGE_ID: \[u8; 32\] = hex32\("([0-9a-f]{64})"\);',
                       (ctx.root / WALLET).read_text(encoding="utf-8"))
    if not wallet or "0x" + wallet.group(1) != bridge:
        problems.append(f"{WALLET}: the lez-041 F13_IMAGE_ID is not {IDS_V041}'s ferrata_bridge")
    module = re.search(r'#\[cfg\(all\(test, feature = "lez-041"\)\)\]\nconst F13_IMAGE_ID: &str = "([0-9a-f]{64})";',
                       (ctx.root / MODULE).read_text(encoding="utf-8"))
    if not module or "0x" + module.group(1) != bridge:
        problems.append(f"{MODULE}: the lez-041 F13_IMAGE_ID is not {IDS_V041}'s ferrata_bridge")
    fail_if(problems, "the v0.4.1 image ids")
    worst = max(rows.values(), key=lambda r: int(r[6].replace(",", "")))
    return [f"{len(v041)} guests: {IDS_V041}, {IDS_RECORD}'s table and the v0.4.1 bridge pins (crown-driver, the CLI "
            f"wallet, the bridge module's tests) agree; every id differs from its v0.4.0 build's",
            f"loader caps: at most {max(int(r[5]) for r in rows.values())} PT_LOAD segments of 8 and "
            f"{int(worst[6].replace(',', '')):,} bytes ({worst[0]}) of 4 MiB"]


PORT_DOC = "docs/port-v0.4.1.md"
EXPECTED_ROWS = tuple(f"C{i}" for i in range(1, 11)) + ("S1", "S2", "S3")
# The page's Status words ("How the port is done"): the same five v0.4.0 allows, with v0.4.1 in the tested one.
STATUSES = ("not started", "building", "tested on v0.4.1", "recorded run", "not ported")
# A counts sentence, if the page has one: "Of the N rows, K are <status>, ... and K is <status>."
COUNTS_HEAD = re.compile(r"Of the (\d+) rows,")
COUNTS_CLAUSE = re.compile(r"(\d+)\s+(?:are|is)\s+(not started|building|tested on v0\.4\.1|recorded runs?|not ported)")


V041_MARKERS = ("lez041", "lez_041", "v041", "v0.4.1", "lez-0-4-1", "lez_0_4_1", "conformance041", "lez-34782113")


def _about_v041(command: str) -> bool:
    """Whether a cited command is about v0.4.1: a lez041 check, or a path or flag naming v0.4.1."""
    from .checks_lez040 import _words
    tokens = _words(command)
    if "scripts/verify.py" in tokens:
        return any(t.startswith("lez041-") for t in tokens)
    return any(marker in token for token in tokens for marker in V041_MARKERS)


def _ci_runs_041():
    """The v0.4.0 catalogue's model of CI's jobs, asking that a gating run select v0.4.1."""
    from .checks_lez040 import _CIRuns

    class CIRuns041(_CIRuns):
        TAG = "v0.4.1"

        def _about_here(self, command: str, cmd) -> bool:
            # The run must be on v0.4.1, not only the citation: the traced command CI runs for the cited test has to
            # name v0.4.1 itself (a path or a flag of its own) or run under FERRATA_LEZ_TAG / FERRATA_CI_LEZ_TAG
            # v0.4.1. A stray `v0.4.1` word in the citation (a flag CI never passes) must not borrow an unguarded job
            # that runs the same test on another tag: ci.yml's unit job runs scripts/test_verify.py without any
            # v0.4.1, and sequencer-zone-v040 runs checkpoint/attestor/check_zone_v040.py on a v0.4.0 record while
            # only the continue-on-error sequencer-zone-v041 passes --tag v0.4.1.
            env_041 = any(cmd.env.get(name) == "v0.4.1" for name in ("FERRATA_LEZ_TAG", "FERRATA_CI_LEZ_TAG"))
            return env_041 or (_about_v041(command) and _about_v041(" ".join(cmd.argv)))
    return CIRuns041


def _CIRuns041(root):
    return _ci_runs_041()(root)


@check(id="lez041-catalogue", family="docs", mode="offline", rows=(), evidence=(),
       title="The v0.4.1 port catalogue's statuses held to the evidence they name",
       what="rows C1-C10 and S1-S3 present, each with an allowed status; building commits in git; tested-on-v0.4.1 "
            "rows name a backticked command whose paths exist, one of them a test an unguarded on-change CI job runs on "
            "v0.4.1 (a verify.py re-check alone does not count); recorded-run rows name a path that exists; the counts "
            "sentence, if any, agrees with the rows",
       against=f"{PORT_DOC}, this clone's git objects, the cited files and CI's traced jobs",
       needs=("python3", "git"),
       inputs=(PORT_DOC, ".github/workflows", "justfile", "scripts/ci"))
def lez041_catalogue(ctx):
    # v0.4.0's own catalogue helpers: the row reader (tables with Status and Evidence columns), the path-under-root
    # test, the commit-existence test and the backticked-command parser. The stricter parts of `lez040-catalogue`
    # (CI gating of tested rows, run-record directories, being read by another check) wait until a row earns them.
    from .checks_lez040 import (_catalogue_rows, _command_gates, _commit_exists, _tested_commands, _under_root,
                                _verify_ids, _words)

    text = (ctx.root / PORT_DOC).read_text(encoding="utf-8")
    problems = []
    if "**Status of " not in text:
        problems.append(f"{PORT_DOC}: no '**Status of ' line")
    rows = list(_catalogue_rows(text))
    missing = [r for r in EXPECTED_ROWS if r not in {row_id for row_id, _, _ in rows}]
    if missing:
        problems.append(f"{PORT_DOC}: no row {', '.join(missing)} in a table with Status and Evidence columns")
    counts = {status: 0 for status in STATUSES}
    git_dir = getattr(ctx, "git_dir", None) or ctx.root
    if any(status == "building" for _, status, _ in rows) and (
            shutil.which("git") is None or not (git_dir / ".git").exists()):
        raise Skipped(f"building rows need git and the repository objects at {git_dir}")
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
                if not _commit_exists(git_dir, commit):
                    problems.append(f"{row_id}: building commit {commit} is not a commit in this repository")
        elif status == "tested on v0.4.1":
            commands = _tested_commands(evidence)
            if not commands:
                problems.append(f"{row_id}: tested on v0.4.1 evidence names no backticked command")
            for command in commands:
                for token in _words(command):
                    if "/" in token and _under_root(ctx, token) is None:
                        problems.append(f"{row_id}: command path {token!r} does not exist under the repository root")
            # The page's definition: a named test passes against v0.4.1 and a CI job runs it on v0.4.1 on every push
            # without continue-on-error. One cited test must be such (the v0.4.0 catalogue's CI model, its tag v0.4.1).
            if commands:
                ci, why_not = _CIRuns041(ctx.root), []
                for command in commands:
                    if _verify_ids(_words(command)) is not None:
                        why_not.append(f"{command}: a verify.py re-check, not a test")
                        continue
                    ok, why = _command_gates(ctx, command, ci)
                    if ok:
                        break
                    why_not.append(f"{command}: {why}")
                else:
                    problems.append(f"{row_id}: tested on v0.4.1, but no cited test is run on v0.4.1 by an unguarded "
                                    f"on-change CI job: {'; '.join(why_not)}")
        elif status == "recorded run":
            paths = re.findall(r"`([^`\s]+/[^`\s]*)`", evidence)
            existing = [_under_root(ctx, path) for path in paths]
            if not any(existing):
                problems.append(f"{row_id}: recorded run names no existing backticked repository path")
            for path, present in zip(paths, existing):
                if present is None:
                    problems.append(f"{row_id}: recorded-run path {path} does not exist under the repository root")
    sentence = COUNTS_HEAD.search(text)
    if sentence:
        # The sentence runs to the first period that ends it (a dot inside "v0.4.1" never ends a word).
        end = re.search(r"\.(?=\s|$)", text[sentence.end():])
        body = text[sentence.end():sentence.end() + end.start()] if end else text[sentence.end():]
        said = {status.replace("recorded runs", "recorded run"): int(n)
                for n, status in COUNTS_CLAUSE.findall(body)}
        if int(sentence.group(1)) != len(rows):
            problems.append(f"{PORT_DOC}: the counts sentence says {sentence.group(1)} rows, the tables have {len(rows)}")
        for status, n in sorted(said.items()):
            if status not in counts:
                problems.append(f"{PORT_DOC}: the counts sentence names {status!r}, not a status of this port")
            elif n != counts[status]:
                problems.append(f"{PORT_DOC}: the counts sentence says {n} {status}, the tables have {counts[status]}")
        for status, n in counts.items():
            if n and status not in said:
                problems.append(f"{PORT_DOC}: the counts sentence leaves out the {n} {status} rows")
    fail_if(problems, "the LEZ v0.4.1 catalogue")
    summary = ", ".join(f"{counts[status]} {status}" for status in counts if counts[status])
    out = [f"{len(rows)} catalogue rows ({summary}); the page has its **Status of line"]
    if sentence:
        out.append("the counts sentence agrees with the rows")
    return out


# ---- the bridge's round trip on a LEZ v0.4.1 zone (ADR 0067; docs/port-v0.4.1.md C10) ----------------------------------

RT_V041 = "e2e/runs/zone-bridge-v041"
TAG_RECORD_041 = "docs/port-v0.4.1/lez-tags.json"
RT_README = f"{RT_V041}/README.md"
RT_PARAMS = f"{RT_V041}/params.json"
RT_IDENTITY = f"{RT_V041}/identity.json"
RT_SESSION_A = f"{RT_V041}/lez/session-a/session-a.json"
RT_BRIDGE_LOG = f"{RT_V041}/logs/zone-bridge.log"
RT_DRIVER_LOG = f"{RT_V041}/zone/logs/driver-a.log"
# The standalone v0.4.1 run's facts.json: its bundle_sha256 is the base bundle this run's README names (both are
# zone-bundle.sh v0.4.1's bundle of LEZ v0.4.1's tree).
RT_BUNDLE_FACTS = "e2e/runs/zone-v041-standalone-1/facts.json"
# The post-F-1 rule (B) program the v0.4.1 round trip's vault pins (docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/
# ids.tsv; ADR 0063: it commits the checkpoint-fee recipient as journal word 17): the v0.4.0 program, kept on v0.4.1.
IMAGE_B_F1 = "0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b"
# The bundle the run's zone stage ran (ZB_LEZ): LEZ v0.4.1's bundle with this tree's v0.4.1 programs added by
# `zone-bundle.sh add-programs` — the sha256 its own log records (whole) and its README names (truncated). The base
# bundle (before add-programs) is pinned by the standalone run's facts.json.
BUNDLE_041 = "ddef59d09d816a54a2395d2e5dbc816c675948f2b7d202b27b29a02c1270f42e"


def _read_rel(ctx, rel: str, problems: list) -> str:
    """REL's text, or '' with a problem naming its absence (the record a copy of another tag's would not have it)."""
    try:
        return (ctx.root / rel).read_text(encoding="utf-8")
    except OSError:
        problems.append(f"{rel}: absent (a LEZ v0.4.1 round trip's record has it)")
        return ""


def _load_rel(ctx, rel: str, problems: list):
    text = _read_rel(ctx, rel, problems)
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError as error:
        problems.append(f"{rel}: does not parse: {error}")
        return None


def _short(value: str, head: int, tail: int) -> str:
    """A 0x-hex value as the README shortens it (its first HEAD characters, …, its last TAIL)."""
    return f"{value[:head]}…{value[-tail:]}"


def _fragment_ci(problems: list, source: str, text: str, name: str, fragment: str) -> None:
    """As checks_lez040_runs._fragment, case-insensitively (an address the README prints checksummed and the
    checkpoint meta lowercase)."""
    if fragment.lower() not in text.lower():
        problems.append(f"{source}: {name} {fragment!r} is absent or differs")


def _v041_names(ctx, problems: list) -> None:
    """What of the round trip's record names LEZ v0.4.1 itself, held to it (the round trip's own re-derivation would
    take any post-F-1 record: the record predates the salt and zone-id recording its README names). The README's
    title and LEZ commit, params.json's zone, the bundle the zone stage's log records (and the base one the standalone
    run's facts hold), the two programs' sha256s as the v0.4.1 image-id table pins them, the image ids session A and
    the driver's deploy lines name, and the identity's deployer the README names."""
    from . import checks_lez040_runs as runs
    raw = _read_rel(ctx, RT_README, problems)
    readme = " ".join(raw.split())
    title = raw.splitlines()[0] if raw else ""
    if "LEZ v0.4.1" not in title:
        problems.append(f"{RT_README}: its title {title[:60]!r}… does not name LEZ v0.4.1")

    record = _load_rel(ctx, TAG_RECORD_041, problems) or {}
    commit = str(((record.get("tags") or {}).get(TAG) or {}).get("commit") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        problems.append(f"{TAG_RECORD_041}: no {TAG} commit")
    else:
        runs._fragment(problems, RT_README, readme, "the LEZ commit the README names",
                       f"LEZ v0.4.1 `{commit[:8]}`, unmodified")

    params = _load_rel(ctx, RT_PARAMS, problems)
    if params is not None and "lez-v0.4.1" not in str(params.get("_source", "")):
        problems.append(f"{RT_PARAMS}: its _source {params.get('_source')!r} does not name the zone's LEZ lez-v0.4.1")

    facts = _load_rel(ctx, RT_BUNDLE_FACTS, problems) or {}
    base = str(facts.get("bundle_sha256") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", base):
        problems.append(f"{RT_BUNDLE_FACTS}: no bundle_sha256")
    else:
        runs._fragment(problems, RT_README, readme, "the base bundle's sha256 the README names",
                       f"`{_short(base, 8, 5)}`")

    log = _read_rel(ctx, RT_BRIDGE_LOG, problems)
    found = re.search(r"zone-bridge-v041: bundle sha256 ([0-9a-f]{64})", log)
    if found is None or found.group(1) != BUNDLE_041:
        problems.append(f"{RT_BRIDGE_LOG}: the bundle sha256 the zone stage ran with is not this record's "
                        f"{_short(BUNDLE_041, 8, 4)}")
    else:
        runs._fragment(problems, RT_README, readme, "the programs-added bundle's sha256 the README names",
                       f"`{_short(BUNDLE_041, 8, 4)}`")

    ids_text = _read_rel(ctx, IDS_V041, problems)
    ids = _ids(ids_text) if ids_text else {}
    for guest in ("ferrata_lez", "ferrata_bridge"):
        found = re.search(rf"LEZ program {guest}\.bin sha256 ([0-9a-f]{{64}})", log)
        row = ids.get(guest)
        if found is None:
            problems.append(f"{RT_BRIDGE_LOG}: no 'LEZ program {guest}.bin sha256 …' line")
        elif row is None or found.group(1) != row[2]:
            problems.append(f"{RT_BRIDGE_LOG}: {guest}.bin's sha256 is not {IDS_V041}'s")
    if re.search(r"crown-driver \(this tree\) sha256 [0-9a-f]{64}", log) is None:
        problems.append(f"{RT_BRIDGE_LOG}: no 'crown-driver (this tree) sha256 …' line")

    session = _load_rel(ctx, RT_SESSION_A, problems) or {}
    driver = _read_rel(ctx, RT_DRIVER_LOG, problems)
    deploy = {name: re.search(rf"^\[deploy\] {name}: image ([0-9a-f]{{64}}) at (\S+) "
                              rf"\(computed by the sequencer's loader\), immutable$", driver, re.M)
              for name in ("attest", "bridge")}
    crown = re.search(r"crown STAND-IN: attestation program (\S+), bridge (\S+), instance (0x[0-9a-f]{64})$",
                      driver, re.M)
    for name, guest, key in (("attest", "ferrata_lez", "attestation"), ("bridge", "ferrata_bridge", "bridge")):
        want = ids.get(guest, [None, None, None])[1]
        got = (session.get(key) or {}).get("imageId") if isinstance(session.get(key), dict) else None
        if want is None or got != want:
            problems.append(f"{RT_SESSION_A}: its {key} program's deployed image id is not {IDS_V041}'s {guest}")
        found = deploy[name]
        if found is None:
            problems.append(f"{RT_DRIVER_LOG}: no '[deploy] {name}: image …' line")
        elif want is None or "0x" + found.group(1) != want:
            problems.append(f"{RT_DRIVER_LOG}: the {name} image the sequencer's loader computed is not "
                            f"{IDS_V041}'s {guest}")
    if crown is None:
        problems.append(f"{RT_DRIVER_LOG}: no crown STAND-IN configuration line")
    else:
        for name, index in (("attestation program", 1), ("bridge", 2)):
            found = deploy["attest" if index == 1 else "bridge"]
            if found is not None and crown.group(index) != found.group(2):
                problems.append(f"{RT_DRIVER_LOG}: the crown configuration's {name} is not the deployed one")
        instance = session.get("instance", {}).get("id") if isinstance(session.get("instance"), dict) else None
        if instance is not None and crown.group(3) != instance:
            problems.append(f"{RT_DRIVER_LOG}: the crown configuration's instance is not session A's")

    identity = _load_rel(ctx, RT_IDENTITY, problems) or {}
    deployer = str(identity.get("deployer") or "")
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", deployer):
        problems.append(f"{RT_IDENTITY}: no deployer")
    else:
        runs._fragment(problems, RT_README, readme, "the run's deployer the README names",
                       f"the run's deployer `{_short(deployer, 10, 6)}`")
    lez, bridge = ids.get("ferrata_lez", [None, None]), ids.get("ferrata_bridge", [None, None])
    if lez[1] and bridge[1]:
        runs._fragment(problems, RT_README, readme, "the programs' image ids the README names",
                       f"`ferrata_lez` `{_short(lez[1], 10, 4)}` and `ferrata_bridge` `{_short(bridge[1], 10, 4)}`")
    runs._fragment(problems, RT_README, readme, "the v0.4.1 build the README names",
                   "with `lez-select.sh v0.4.1` (feature `lez-041`")


@check(id="lez041-run-zone-bridge", family="record", mode="offline", tier="quick", rows=(), evidence=(328,),
       title="The bridge's round trip on a LEZ v0.4.1 zone of four, rebuilt from its record",
       what="as lez040-run-zone-bridge (every final attestation certificate and signature, t of n, burn leaves and root, "
            "the checkpoint's and the releases' Groth16 seals under RISC Zero 3.1.0, the checkpoint and vault bindings, "
            "the mined releases), for the post-F-1 checkpoint_b_lez040 kept on v0.4.1: its 18-word journal, word 17 the "
            "checkpoint-fee recipient the checkpoint meta records (ZB_PROVER, the run's deployer by default; identity.json "
            "never records it); and what of the record names LEZ v0.4.1 itself: the README's LEZ commit and bundle "
            "sha256s, params.json's zone (lez-v0.4.1), the zone stage's bundle and program sha256s (the programs the "
            "v0.4.1 image-id table pins), the image ids session A and the driver's deploy lines name, the identity's "
            "deployer the README names",
       against=f"{RT_V041}/'s zone, checkpoint, release and vault records; {IDS_V041}, {TAG_RECORD_041}, "
               f"{RT_BUNDLE_FACTS}; verifylib's Ed25519 and RISC Zero Groth16 verifiers",
       inputs=(RT_V041, IDS_V041, TAG_RECORD_041, RT_BUNDLE_FACTS,
               "vault/script/DeployVault.s.sol", "vault/test/real/ZoneBridgeRc3Erc20.t.sol"))
def lez041_run_zone_bridge(ctx):
    from . import checks_zone_v040
    problems = []
    _v041_names(ctx, problems)
    prover = None
    burns_rel = f"{RT_V041}/checkpoint/burns.json"
    if not (ctx.root / burns_rel).is_file():
        problems.append(f"{RT_V041}: no record (checkpoint/burns.json)")
    else:
        # the checkpoint-fee recipient the run proved with: the checkpoint meta's own prover field (what ZB_PROVER
        # gave stage input, the identity's deployer by default — identity.json itself never records it), also held to
        # the proven journal's word 17 by the round trip below
        burns = _load_rel(ctx, burns_rel, problems) or {}
        stem = f"zone-{burns.get('parent_tip')}-{burns.get('tip')}"
        meta = _load_rel(ctx, f"{RT_V041}/checkpoint/{stem}.json", problems) or {}
        prover = str(meta.get("prover") or "")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", prover):
            problems.append(f"{RT_V041}/checkpoint/{stem}.json: prover {meta.get('prover')!r} is not a 20-byte address")
            prover = None
        else:
            from . import checks_lez040_runs as runs
            readme = " ".join(_read_rel(ctx, RT_README, problems).split())
            _fragment_ci(problems, RT_README, readme, "the checkpoint-fee recipient the README names",
                         _short(prover, 10, 6))
    fail_if(problems, f"{RT_V041}: what names its LEZ v0.4.1")
    lines = checks_zone_v040.roundtrip(ctx, RT_V041, IMAGE_B_F1, checks_zone_v040.RELEASE_ID,
                                       require_release="3.1.0", prover=prover)
    return [f"LEZ v0.4.1 ({RT_V041}): the post-F-1 checkpoint_b_lez040 {IMAGE_B_F1[:12]}…, journal word 17 = "
            f"{prover}; the zone's LEZ lez-v0.4.1, the bundle {_short(BUNDLE_041, 8, 4)} and the v0.4.1 programs "
            "the run's own records name"] + list(lines)


# ---- CI's harness shards on LEZ v0.4.1, run on the build machine (docs/port-v0.4.1.md C1, C3) --------------------------

HARNESS_RUNS_041 = ("docs/port-v0.4.1/harness-0c87938d",)


@check(id="lez041-run-harness", family="record", mode="offline", tier="quick", rows=(), evidence=(329,),
       title="CI's v0.4.1 harness shards run on the build machine: each record's README held to its test lines",
       what="each record of docs/port-v0.4.1/harness-*/ (lez040-run-harness's reading): passed and failed per shard and "
            "in all, every failed or ignored test named, updater-gate's passes and its demo, the updater's two runs, "
            "the privacy suite's step",
       against="the records' tests.txt, updater-gate.txt and updater-privacy.txt (cargo's lines, each command's exit)",
       inputs=HARNESS_RUNS_041)
def lez041_run_harness(ctx):
    from .checks_lez040_runs import _harness_record
    problems, lines = [], []
    for run in HARNESS_RUNS_041:
        lines.append(_harness_record(ctx, run, problems))
        _v041_harness(ctx, run, problems)
    fail_if(problems, "the v0.4.1 harness records")
    return lines


# The v0.4.1 suites a v0.4.1 harness record must have run, each to its end with every test ok (_harness_record alone
# would take any tag's record: these suites exist only under lez-041).
V041_SUITES = ("lez041", "lez041_notes")


def _v041_harness(ctx, run: str, problems: list) -> None:
    """That RUN is a v0.4.1 record: its README's title names LEZ v0.4.1 and no failed test, and its tests.txt ran the
    v0.4.1 suites (`--test lez041 --test lez041_notes`), each `Running tests/<suite>.rs` followed by its tests, all ok,
    and a `test result: ok.` with 0 failed."""
    readme = ctx.path(f"{run}/README.md").read_text(encoding="utf-8")
    title = readme.splitlines()[0] if readme else ""
    if "LEZ v0.4.1" not in title:
        problems.append(f"{run}/README.md: its title does not name LEZ v0.4.1")
    if not re.search(r"\b0 fail\b", title):
        problems.append(f"{run}/README.md: its title does not say 0 fail")
    text = ctx.path(f"{run}/tests.txt").read_text(encoding="utf-8")
    for suite in V041_SUITES:
        if not re.search(rf"^-- .*--test {suite}(\s|\))", text, re.MULTILINE):
            problems.append(f"{run}/tests.txt: no command runs --test {suite}")
        m = re.search(rf"^Running tests/{suite}\.rs\n((?:test .*\n)+)(test result: .*)$", text, re.MULTILINE)
        if not m:
            problems.append(f"{run}/tests.txt: no run of tests/{suite}.rs with its tests and result")
            continue
        tests, result = m.group(1).splitlines(), m.group(2)
        if not all(re.fullmatch(r"test \S+ \.\.\. ok", line) for line in tests):
            problems.append(f"{run}/tests.txt: tests/{suite}.rs has a test that is not ok")
        if not re.match(rf"test result: ok\. {len(tests)} passed; 0 failed; 0 ignored;", result):
            problems.append(f"{run}/tests.txt: tests/{suite}.rs's result is not {len(tests)} passed, 0 failed")


# ---- the two v0.4.1 zone runs of checkpoint/attestor/zone-v040.sh (docs/port-v0.4.1.md C2) ----------------------------

STANDALONE_041 = "e2e/runs/zone-v041-standalone-1"
VOTE_041 = "e2e/runs/zone-v041-vote-1"
ZONE_CHECKER = "checkpoint/attestor/check_zone_v040.py"
# The zone a chain enters once its genesis applies: sha256 of this domain, the channel id (the state's zone until then,
# lez/sequencer/genesis/src/lib.rs build_initial_state) and the genesis block's hash (lez/chain_state/src/apply.rs,
# genesis_zone) — LEZ v0.4.1 34782113, lez/chain_state/src/apply.rs:323-333.
GENESIS_ZONE_DOMAIN = b"/LEZ/v0.4/GenesisZone"
HEX32 = re.compile(r"^[0-9a-f]{64}$")


def _startup_config(text: str, source: str, problems: list) -> dict:
    """The config a sequencer started with, as its own `Starting with config` line states it (its genesis salt and
    channel id among it): a record of what the run's chain actually was created from."""
    match = re.search(r"Starting with config config=(\{.*\}) channel_signing_key_file=", text)
    if match is None:
        problems.append(f"{source}: startup config JSON absent")
        return {}
    try:
        return json.loads(match.group(1))
    except ValueError as error:
        problems.append(f"{source}: the startup config does not parse: {error}")
        return {}


def _zone_of(genesis_hash: bytes, channel_id: bytes) -> str:
    import hashlib
    return hashlib.sha256(GENESIS_ZONE_DOMAIN + channel_id + genesis_hash).hexdigest()


def _salt_and_zone(ctx, run: str, problems: list, facts: dict, run_text: str, sequencer_text: str,
                   sequencer_rel: str) -> tuple:
    """LEZ #1168's two new facts of a v0.4.1 run: the chain's genesis salt (held to the sequencer's own startup config
    and the run's log line) and its zone id (held to the run's getZoneId answer).  Returns (salt, zone), each '' when
    the record does not name it in facts.json."""
    from . import checks_lez040_runs as runs
    salt, zone = str(facts.get("genesis_salt", "")), str(facts.get("zone_id", ""))
    for name, value in (("genesis_salt", salt), ("zone_id", zone)):
        if not HEX32.match(value):
            problems.append(f"{run}/facts.json: {name} {facts.get(name)!r} is not 32 bytes in hex")
    for name, pattern, value in (("genesis salt", r"the chain's genesis salt \(drawn by (?:setup|seq-0's setup)\): "
                                                      r"([0-9a-f]{64})", salt),
                                 ("zone id", r"the chain's zone id: ([0-9a-f]{64})", zone)):
        found = re.findall(pattern, run_text)
        runs._same(problems, f"{run}/run.log", f"the {name} the run's log records", found,
                   [value] if HEX32.match(value) else found)
    config = _startup_config(sequencer_text, sequencer_rel, problems)
    runs._same(problems, sequencer_rel, "the salt the sequencer's genesis ran with",
              (config.get("genesis") or {}).get("salt"), salt)
    return salt, zone


@check(id="lez041-run-standalone", family="record", mode="offline", tier="quick", rows=(), evidence=(330,),
       title="LEZ v0.4.1's standalone sequencer run, re-checked: the v0.4.0 figures, no program deployed, the salt and "
             "the zone id re-derived",
       what="as lez040-run-standalone (every saved Borsh block decoded and its hash recomputed, the public and private "
            "transactions and their receipts, the shared whole gas price, the wallet's and the sequencer's own lines, "
            "the LEZ tag, the README held to every figure, its gas-price arithmetic and its blocks row included), with "
            "no program deployed (its facts must not name one, nor its run.log report one); v0.4.1's own: the genesis "
            "salt held to the sequencer's startup config and log line, and the zone id "
            "re-derived as sha256 of '/LEZ/v0.4/GenesisZone', the channel id and the genesis block's hash (block 2's "
            "prev hash in the record), as the run's getZoneId answered and the README's derivation paragraph repeats",
       against=f"{STANDALONE_041}/'s blocks, facts.json, run.log, logs/private.log and logs/sequencer.log, "
               f"{TAG_RECORD_041}, the run README, and {ZONE_CHECKER}",
       inputs=(f"{STANDALONE_041}/README.md", f"{STANDALONE_041}/facts.json", f"{STANDALONE_041}/run.log",
               f"{STANDALONE_041}/blocks", f"{STANDALONE_041}/logs/private.log", f"{STANDALONE_041}/logs/sequencer.log",
               TAG_RECORD_041, ZONE_CHECKER))
def lez041_run_standalone(ctx):
    from . import checks_lez040_runs as runs
    figures = runs._standalone_records(ctx, STANDALONE_041, TAG, TAG_RECORD_041, None, ("--tag", TAG))
    facts, problems = figures["facts"], []
    readme_rel = f"{STANDALONE_041}/README.md"
    flat = " ".join(runs._text(ctx, readme_rel).split())
    salt, zone = _salt_and_zone(ctx, STANDALONE_041, problems, facts,
                                runs._text(ctx, f"{STANDALONE_041}/run.log"), figures["sequencer_text"],
                                f"{STANDALONE_041}/logs/sequencer.log")
    # The zone re-derived from the record itself: block 2's prev hash is the genesis block's hash (its own hash
    # recomputed above), the channel id is in the sequencer's startup config.
    block_two = (figures["blocks"] or {}).get(2)
    config = _startup_config(figures["sequencer_text"], f"{STANDALONE_041}/logs/sequencer.log", problems)
    channel_id = str((config.get("bedrock_config") or {}).get("channel_id", "")).lower().removeprefix("0x")
    if block_two is None:
        problems.append(f"{STANDALONE_041}/blocks: no block 2, whose prev hash is the genesis block's")
    elif not re.fullmatch(r"[0-9a-f]{64}", channel_id):
        problems.append(f"{STANDALONE_041}/logs/sequencer.log: the startup config names no channel id")
    else:
        derived = _zone_of(block_two["header"]["prev_block_hash"], bytes.fromhex(channel_id))
        runs._same(problems, f"{STANDALONE_041}/blocks/block-2.json",
                  "the zone id re-derived from the genesis block's hash and the channel id", derived, zone)
    runs._fragment(problems, readme_rel, flat, "the README's genesis salt", f"`{salt}`")
    runs._fragment(problems, readme_rel, flat, "the README's zone id", f"`{zone}`")
    # The zone id appears twice (the table row above and the derivation paragraph): hold the paragraph's own copy,
    # which the fragment above cannot tell from the table row's.
    runs._fragment(problems, readme_rel, flat, "the README's derivation paragraph's zone id",
                  f"SHA-256 of the three gives `{zone}`, the zone id the run's `getZoneId` answered")
    # The README's own arithmetic on the shared whole gas price, rebuilt from the receipts above.
    private = figures["private"]
    runs._fragment(problems, readme_rel, flat, "the README's whole gas price and its arithmetic",
                  f"the same whole gas price, {figures['price']} per gas unit ({figures['fee_base']:,} = "
                  f"{figures['price']} × {figures['gas_used']}; {private['fee_base']:,} = {figures['price']} × "
                  f"({private['gas_exec']:,} + {private['gas_stor']:,}))")
    runs._fragment(problems, readme_rel, flat, "the README's blocks row",
                  f"block {facts['standalone_first_height']} and the transfer's block {facts['transfer_block']}")
    # The README's own statement of run.log's span: the run's window, seconds and exit status are the build machine's
    # step log's, which no record here holds (the README says so).
    stamps = re.findall(r"(?m)^\[(\d\d:\d\d:\d\d)\] ", runs._text(ctx, f"{STANDALONE_041}/run.log"))
    if not stamps:
        problems.append(f"{STANDALONE_041}/run.log: no timestamped lines")
    else:
        runs._fragment(problems, readme_rel, flat, "the README's run.log span",
                       f"own lines span {stamps[0]}–{stamps[-1]}")
    runs._fragment(problems, readme_rel, flat, "the README says no program was deployed",
                  "No `ZONE_PROGRAM` was given, so no program was deployed")
    # No program was deployed: run.log must not report one either (its facts name none to check it against).
    printed_deploy = figures["printed"].get("deploy")
    if facts.get("program_deploy") is None and printed_deploy is not None:
        problems.append(f"{STANDALONE_041}/run.log: reports deploying {printed_deploy[0]} (image id "
                        f"{printed_deploy[1]}), although its facts.json names no program_deploy: no program was "
                        "deployed in this run")
    fail_if(problems, f"the LEZ {TAG} standalone run records differ")
    return [f"LEZ v0.4.1 ({STANDALONE_041}): the figures lez040-run-standalone re-derives (blocks, transactions, "
            f"receipts, the whole gas price {figures['price']}, the wallet's and the sequencer's lines), with no "
            f"program deployed and none claimed by facts.json or run.log",
            f"the genesis salt {salt[:8]}… is the sequencer's own startup config's; the zone id {zone[:8]}… is "
            f"sha256('/LEZ/v0.4/GenesisZone' || channel id || block 2's prev hash), re-derived from the record and "
            f"equal to the run's getZoneId answer; {ZONE_CHECKER} --tag {TAG} exits 0"]


@check(id="lez041-run-vote", family="record", mode="offline", tier="quick", rows=(), evidence=(330,),
       title="LEZ v0.4.1's committee vote and L1-final stake release on a zone of four, re-checked with its salt and zone id",
       what="as lez040-run-vote-2 (the four setup keys, three stakes, the ordered votes and ChannelParams, the "
            "before/after Bedrock channels, the raw release and its funding, the destination's balance, the release no "
            "sooner than 2 x finality_depth - 1 blocks after the key's removal; seq-3's own loaded key, the LEZ tag and "
            "commit held to the tag record), with this run's whole run.log re-deriving the poll heights and seconds "
            "v0.4.0's cut record could not, and every README figure held to it (the channel's creation, the stake and "
            "vote blocks, the funding and release transactions); and v0.4.1's own: the genesis salt "
            "held to seq-0's startup config and the zone id to the run's getZoneId answer",
       against=f"{VOTE_041}/'s facts.json, channel JSONs, run.log, logs/ (setup, stake, vote, unstake, wallet, the "
               f"sequencers'), {TAG_RECORD_041}, the run README, and {ZONE_CHECKER}",
       inputs=(f"{VOTE_041}/README.md", f"{VOTE_041}/facts.json", f"{VOTE_041}/channel-four-keys.json",
               f"{VOTE_041}/channel-after-vote.json", f"{VOTE_041}/run.log", f"{VOTE_041}/logs/stake.log",
               f"{VOTE_041}/logs/vote.log", f"{VOTE_041}/logs/unstake.log", f"{VOTE_041}/logs/wallet.log",
               f"{VOTE_041}/logs/seq-0.log", f"{VOTE_041}/logs/seq-3.log",
               *(f"{VOTE_041}/logs/setup-{i}.log" for i in range(4)), ZONE_CHECKER, TAG_RECORD_041))
def lez041_run_vote(ctx):
    from . import checks_lez040_runs as runs
    problems, facts, readme, keys, votes, genesis, stakes, after = runs._vote_common(
        ctx, VOTE_041, checker_argv=("--tag", TAG))
    flat = " ".join(readme.split())
    readme_rel = f"{VOTE_041}/README.md"
    run_rel = f"{VOTE_041}/run.log"
    run_text = runs._text(ctx, run_rel)
    salt, zone = _salt_and_zone(ctx, VOTE_041, problems, facts, run_text,
                                runs._text(ctx, f"{VOTE_041}/logs/seq-0.log"), f"{VOTE_041}/logs/seq-0.log")
    # The zone is the run's getZoneId answer; this record holds no LEZ block (no getBlock answer was kept, and its
    # logs name Bedrock message ids, not block hashes), so it is not re-derived here — the README must say so.
    if (ctx.root / VOTE_041 / "blocks").is_dir():
        problems.append(f"{VOTE_041}: holds a blocks/ record although its README says it kept no getBlock answer")
    runs._fragment(problems, readme_rel, flat, "the README's zone id not re-derived", "not re-derived from the salt")
    runs._fragment(problems, readme_rel, flat, "the README's genesis salt", f"`{salt}`")
    runs._fragment(problems, readme_rel, flat, "the README's zone id", f"`{zone}`")
    # The README's own statement of run.log's span: the run's window, seconds and exit status are the build machine's
    # step log's, which no record here holds (the README says so).
    stamps = re.findall(r"(?m)^\[(\d\d:\d\d:\d\d)\] ", run_text)
    if not stamps:
        problems.append(f"{run_rel}: no timestamped lines")
    else:
        runs._fragment(problems, readme_rel, flat, "the README's run.log span",
                       f"own lines span {stamps[0]}–{stamps[-1]}")
    # The LEZ tag and commit, held to the tag record as the standalone run's check does (not only through the run's
    # own checker, which reads facts.json's copy of it).
    tags = runs._json(ctx, TAG_RECORD_041)
    commit = ((tags.get("tags") or {}).get(TAG) or {}).get("commit")
    if not commit:
        problems.append(f"{TAG_RECORD_041}: no {TAG} commit")
    else:
        runs._same(problems, f"{VOTE_041}/facts.json", f"LEZ {TAG} tag and commit", facts.get("lez"),
                   f"{TAG} {commit}")

    # The channel's creation and the four keys: the run's own lines, held to the facts and the README.
    created = facts.get("channel_created") or {}
    runs._same(problems, f"{VOTE_041}/facts.json", "the channel created by seq-0's key alone",
              created.get("accredited_keys"), [keys[0]] if keys and keys[0] else None)
    runs._same(problems, f"{VOTE_041}/facts.json", "configuration_threshold at creation",
              created.get("configuration_threshold"), 1)
    created_line = re.search(r"\[(\d\d:\d\d:\d\d)\] channel created by seq-0 \(one key, its own genesis stake\): "
                             r"(\d+) (\d+) (\d+); height (\d+)", run_text)
    if created_line is None:
        problems.append(f"{run_rel}: no channel-created line")
    else:
        runs._same(problems, run_rel, "the channel-created line's threshold, timeframe and tip slot",
                  (int(created_line.group(2)), int(created_line.group(3)), int(created_line.group(4))),
                  (created.get("configuration_threshold"), created.get("posting_timeframe"),
                   created.get("tip_slot")))
        runs._fragment(problems, readme_rel, flat, "the channel's creation row",
                      f"{created_line.group(1)}, height {created_line.group(5)}")
    four = re.search(r"the channel accredits four keys (\d+) s after the last stake; heights (\d+/\d+/\d+/\d+)", run_text)
    if four is None:
        problems.append(f"{run_rel}: no four-keys line")
    else:
        runs._same(problems, f"{VOTE_041}/facts.json", "four_keys_after_s", facts.get("four_keys_after_s"),
                   int(four.group(1)))
        runs._fragment(problems, readme_rel, flat, "the four-keys line",
                      f"four keys {four.group(1)} s after the last stake, heights {four.group(2)}")
    bedrock = re.search(r"the Bedrock channel's posting timeframe is (\d+), (\d+) s after the third vote", run_text)
    if bedrock is None:
        problems.append(f"{run_rel}: no Bedrock-params line")
    else:
        runs._same(problems, run_rel, "the Bedrock channel's new posting timeframe", bedrock.group(1),
                   str(after.get("posting_timeframe")))
        runs._fragment(problems, readme_rel, flat, "Bedrock's read after the third vote",
                      f"90 at the first read after the third vote, {bedrock.group(2)} s after it")
    # v0.4.0's vote-1 README names its first two vote blocks and its check holds them; this run's README does the
    # same, and its stake blocks too — held to the raw command logs the facts' vote records were read from.
    if len(votes) >= 2:
        for i in (1, 2):
            runs._fragment(problems, readme_rel, flat, f"vote {i}'s block", f"block {votes[i - 1][2]}:")
    if len(stakes) == 3:
        runs._fragment(problems, readme_rel, flat, "the stake blocks",
                       f"blocks {stakes[0][4]}, {stakes[1][4]} and {stakes[2][4]};")

    # The unstake and the release: the raw command log for what was sent, the run's whole log for the poll figures.
    unstake_rel = f"{VOTE_041}/logs/unstake.log"
    unstake = runs._text(ctx, unstake_rel)
    release = re.search(r"(?m)^Releasing (\d+) to (\S+): ([0-9a-f]{64})$", unstake)
    included = re.search(r"(?m)^Included in block (\d+)$", unstake[release.end():] if release else "")
    runs._same(problems, unstake_rel, "release command count",
              len(re.findall(r"(?m)^Releasing \d+ to \S+: [0-9a-f]{64}$", unstake)), 1)
    paid = int(release.group(1)) if release else -1
    destination = release.group(2) if release else ""
    release_tx = release.group(3) if release else ""
    landing_block = int(included.group(1)) if included else -1
    if release is None:
        problems.append(f"{unstake_rel}: raw Releasing amount/destination/transaction line absent")
    runs._same(problems, f"{VOTE_041}/facts.json", "release_paid equals raw Releasing amount", facts.get("release_paid"), paid)
    runs._same(problems, f"{VOTE_041}/facts.json", "unstake destination equals raw log", facts.get("unstake_destination"),
              f"Public/{destination}")
    runs._same(problems, f"{VOTE_041}/facts.json", "unstake_out exact raw release and inclusion",
              facts.get("unstake_out"), f"Releasing {paid} to {destination}: {release_tx} Included in block {landing_block} ")
    funded = re.search(r"(?m)^Transaction hash is ([0-9a-f]{64})\nTransaction is included in block (\d+)$",
                       unstake[:release.start()] if release else "")
    if funded is None:
        problems.append(f"{unstake_rel}: no funding transaction before the release (v0.4.0's vote-1 refusal)")
    elif release is not None:
        runs._fragment(problems, readme_rel, flat, "the README's funding and release transactions",
                       f"the funding transaction `{funded.group(1)[:8]}…` in block {funded.group(2)}, "
                       f"the release `{release_tx[:8]}…` in block {landing_block}")

    landed = re.search(r"unstake of ([0-9a-f]{16})… to (\S+) landed at node height (\d+) \(finality_depth (\d+)\): "
                       r"Releasing (\d+) to (\S+): ([0-9a-f]{64})$", run_text, re.M)
    dropped = re.search(r"the channel dropped the key: 3 keys, node height (\d+), (\d+) s after the unstake", run_text)
    paid_line = re.search(r"the stake \((\d+)\) was paid to (\S+) at node height (\d+), (\d+) s after the unstake", run_text)
    for name, match in (("unstake's landing line", landed), ("key's removal line", dropped), ("release line", paid_line)):
        if match is None:
            problems.append(f"{run_rel}: no {name}")
    key = keys[3] if len(keys) == 4 else None
    # The run always unstakes sequencer 3: its own sequencer log must have loaded that key (as v0.4.0's vote-2
    # check holds its record's), and the README names it as sequencer 3's.
    seq3_rel = f"{VOTE_041}/logs/seq-3.log"
    loaded = re.findall(r"Channel signing key loaded public_key=([0-9a-f]{64})\b", runs._text(ctx, seq3_rel))
    runs._same(problems, seq3_rel, "seq-3 loaded key is setup's unstaked key", sorted(set(loaded)), [key])
    if key is not None:
        runs._fragment(problems, readme_rel, flat, "the README's unstaked key",
                       f"(`{key[:8]}…`, sequencer 3's) unstaked")
    before = facts.get("release_destination_before")
    if landed is not None and dropped is not None and paid_line is not None:
        runs._same(problems, run_rel, "the unstaked key is sequencer 3's", landed.group(1), (key or "")[:16])
        runs._same(problems, run_rel, "the release's destination", landed.group(2), f"Public/{destination}")
        runs._same(problems, run_rel, "the landed line's release as the raw command log states it",
                   (landed.group(5), landed.group(6), landed.group(7)), (str(paid), destination, release_tx))
        runs._same(problems, run_rel, "the release's amount as the run states it", paid_line.group(1), str(paid))
        runs._same(problems, run_rel, "the paid destination as the run states it", paid_line.group(2),
                   f"Public/{destination}")
        landing_height, removed_height, paid_height = int(landed.group(3)), int(dropped.group(1)), int(paid_line.group(3))
        removal_seconds, paid_seconds = int(dropped.group(2)), int(paid_line.group(4))
        depth = int(landed.group(4))
        runs._same(problems, f"{VOTE_041}/facts.json", "finality_depth", facts.get("finality_depth"), depth)
        for name, match, fact in (("landing height", landed.group(3), "unstake_node_height"),
                                   ("removal height", dropped.group(1), "key_removed_node_height"),
                                   ("paid height", paid_line.group(3), "release_node_height")):
            runs._same(problems, f"{VOTE_041}/facts.json", f"the {name}", facts.get(fact), match)
        for name, fact, value in (("the removal seconds", "key_removed_after_s", removal_seconds),
                                  ("the paid seconds", "release_after_s", paid_seconds)):
            try:
                runs._same(problems, f"{VOTE_041}/facts.json", name, int(facts.get(fact)), value)
            except (TypeError, ValueError):
                problems.append(f"{VOTE_041}/facts.json: {fact} {facts.get(fact)!r} is not an integer")
        node_end = (facts.get("node_info_end") or {}).get("cryptarchia_info", {}).get("height")
        runs._same(problems, f"{VOTE_041}/facts.json", "node_info_end height at the paid observation", node_end, paid_height)
        if not isinstance(before, int):
            problems.append(f"{VOTE_041}/facts.json: release_destination_before {before!r} is not an integer")
            before = -1
        after_balance = before + paid
        distance = paid_height - removed_height
        if not (landing_height <= removed_height <= paid_height):
            problems.append(f"{run_rel}: the heights {landing_height}/{removed_height}/{paid_height} are not in order")
        if distance < 2 * depth - 1:
            problems.append(f"{run_rel}: the release at node height {paid_height} came {distance} blocks after the key's "
                            f"removal at {removed_height}, sooner than 2 x finality_depth - 1 = {2 * depth - 1}")
        runs._fragment(problems, readme_rel, flat, "the landing row",
                      f'| the unstake request lands ("Releasing {paid} to …") | {landing_height} |')
        runs._fragment(problems, readme_rel, flat, "the removal row",
                      f"| the channel drops the key (three accredited keys) | {removed_height} | {removal_seconds} |")
        runs._fragment(problems, readme_rel, flat, "the paid row",
                      f"| the stake is paid (the destination's balance {before:,} → {after_balance:,}) | {paid_height} | "
                      f"{paid_seconds} |")
        runs._fragment(problems, readme_rel, flat, "the funding of the destination", f"funded with {before:,} first")
        runs._fragment(problems, readme_rel, flat, "the README's release distance",
                      f"The release came {distance} node blocks after the key's removal was seen")
        runs._fragment(problems, readme_rel, flat, "the README's finality identity",
                      f"2 × `finality_depth` − 1 = {2 * depth - 1}")
    fail_if(problems, f"the LEZ {TAG} vote run records differ")
    blocks = [vote[2] for vote in votes]
    return [f"LEZ v0.4.1 ({VOTE_041}): setup/vote/channel as lez040-run-vote-2: four keys and threshold 3, three "
            f"stakes of 149, votes at blocks {blocks} change posting_timeframe 60 -> {after['posting_timeframe']}; "
            f"seq-3's own log loaded the unstaked key; the LEZ tag and commit equal {TAG_RECORD_041}'s",
            f"key {(key or '?')[:8]}… released {paid} to {destination[:8]}… (funded first with {before:,}); the "
            f"destination {before:,} -> {after_balance:,}; landing/removal {landing_height}/{removed_height} at "
            f"{removal_seconds} s, paid at {paid_height} after {paid_seconds} s: {paid_height} - {removed_height} = "
            f"{distance} >= 2 x {depth} - 1 = {2 * depth - 1}; the whole run.log re-derives the poll heights and "
            f"seconds (v0.4.0's vote-2 record was cut short and could not)",
            f"the genesis salt {salt[:8]}… is seq-0's own startup config's; the zone id {zone[:8]}… is the run's "
            f"getZoneId answer, not re-derived (this record holds no LEZ block); {ZONE_CHECKER} --tag {TAG} exits 0"]


# ---- SPEL's released v0.8.1 on LEZ v0.4.1 (EVIDENCE row 333) --------------------------------------------------------

SPEL_LOG = "idl/generated/spel-v2-v0.8.1-lez-v0.4.1.txt"
SPEL_DIR = "idl/generated/at-v0.8.1-lez-v0.4.1"
SPEL_NAMED = f"{SPEL_DIR}/named/ferrata_bridge.idl-v2.json"
SPEL_MESSAGES = "idl/generated/testnet041-messages.tsv"
SPEL_V040_DIR = "idl/generated/at-f739d8a-lez-a255b42c"  # #301 at f739d8a on LEZ v0.4.0 (row 301)
SPEL_COMMIT = "2258072f167dbde78ce0d5566bcc5b06ed8b4675"  # SPEL's tag v0.8.1, as GitHub's API names it
SPEL_PROGRAMS = ("ferrata_attestation", "ferrata_bridge")
SPEL_GENERATED = (f"{SPEL_DIR}/ferrata_attestation.idl-v2.json", f"{SPEL_DIR}/ferrata_bridge.idl-v2.json", SPEL_NAMED)
SPEL_TUPLE_FAILURE = ("cannot describe `(Root , u128)` (in `BridgeMessage::Spend`): only paths and arrays are "
                      "supported")


def _types_by_name(idl: dict) -> dict:
    """The IDL with SPEL's derived tuple name read as the hand-written one and its types in name order."""
    text = json.dumps(idl, sort_keys=True).replace('"Tuple_Root_u128"', '"FeeShare"')
    out = json.loads(text)
    out["types"] = sorted(out.get("types", []), key=lambda t: t.get("name", ""))
    return out


@check(id="lez041-spel", family="hash", mode="offline", rows=("RFP-021 U.4", "RFP-022 U.4"), evidence=(333,),
       title="Released SPEL v0.8.1, unmodified, on LEZ v0.4.1: the generated IDLs against the hand-written ones, and "
             "the public testnet's messages it decoded",
       what="the run's log: SPEL v0.8.1's commit and LEZ v0.4.1's; its three generated IDLs (the attestation "
            "program's from lez/wire, the bridge's with the tuple patch, the bridge's from the copy whose tuple has a "
            "name) message by message and type by type against the hand-written IDLs; the named copy's IDL equal to "
            "the patched one but for the tuple's name; both IDLs byte for byte #301's on LEZ v0.4.0; the released "
            "generator's stop at the unnamed tuple; the decoded counts against idl/vectors and against the public "
            "messages listed in idl/generated/testnet041-messages.tsv",
       against="idl/ferrata_attestation.idl.json and idl/ferrata_bridge.idl.json, idl/vectors, "
               "docs/port-v0.4.1/lez-tags.json, idl/generated/at-f739d8a-lez-a255b42c (row 301)",
       inputs=(SPEL_LOG, SPEL_MESSAGES, TAG_RECORD) + SPEL_GENERATED
       + tuple(f"idl/vectors/{p}.vectors.json" for p in SPEL_PROGRAMS)
       + tuple(f"idl/{p}.idl.json" for p in SPEL_PROGRAMS)
       + tuple(f"{SPEL_V040_DIR}/{p}.idl-v2.json" for p in SPEL_PROGRAMS))
def lez041_spel(ctx):
    from .checks_lez040 import _semantics
    problems = []
    text = ctx.path(SPEL_LOG).read_text(encoding="utf-8")
    lines = text.splitlines()
    first = re.match(r'# idl/spel-v2/run-at\.sh: SPEL v0\.8\.1 \(released, commit ([0-9a-f]{40})\) '
                     r'\(LEZ tag = "v0\.4\.1"\)', lines[0] if lines else "")
    if not first or first.group(1) != SPEL_COMMIT:
        problems.append(f"{SPEL_LOG}: its first line does not name SPEL v0.8.1, released, at {SPEL_COMMIT[:8]}, on "
                        "LEZ tag v0.4.1")
    lez = json.loads(ctx.path(TAG_RECORD).read_text(encoding="utf-8"))["tags"][TAG]["commit"]
    second = re.match(r"# lee_core patched to upstream/lez-v0\.4\.1 \(LEZ commit ([0-9a-f]{40})\)$",
                      lines[1] if len(lines) > 1 else "")
    if not second or second.group(1) != lez:
        problems.append(f"{SPEL_LOG}: its second line's LEZ commit is not v0.4.1's {lez[:8]} ({TAG_RECORD})")
    if SPEL_TUPLE_FAILURE not in text:
        problems.append(f"{SPEL_LOG}: no record of the released generator stopping at the bridge's unnamed tuple")
    gen = list(re.finditer(r'  generated: IDL version "(\d+)", (\d+) messages, (\d+) types\n  wrote (\S+)', text))
    if [g.group(4) for g in gen] != list(SPEL_GENERATED):
        problems.append(f"{SPEL_LOG}: generated {[g.group(4) for g in gen]}, expected {list(SPEL_GENERATED)}")
        fail_if(problems, "SPEL v0.8.1 on LEZ v0.4.1")
    hand = {p: json.loads(ctx.path(f"idl/{p}.idl.json").read_text(encoding="utf-8")) for p in SPEL_PROGRAMS}
    vectors = {p: len(json.loads(ctx.path(f"idl/vectors/{p}.vectors.json").read_text(encoding="utf-8"))["vectors"])
               for p in SPEL_PROGRAMS}
    rows = [ln.split("\t") for ln in ctx.path(SPEL_MESSAGES).read_text(encoding="utf-8").splitlines()[1:] if ln]
    sent = {p: sum(1 for r in rows if len(r) > 3 and r[3] == p) for p in SPEL_PROGRAMS}
    variants = {p: {i.get("variant") for i in hand[p].get("instructions", [])} for p in SPEL_PROGRAMS}
    for n, r in enumerate(rows, 2):
        if len(r) != 8 or r[3] not in SPEL_PROGRAMS or r[4] not in variants[r[3]] or r[5] not in ("applied", "reverted") \
                or not re.fullmatch(r"[0-9a-f]{64}", r[2]) or not re.fullmatch(r"[0-9a-f]{64}", r[7]):
            problems.append(f"{SPEL_MESSAGES}:{n}: not a message of the two programs' IDLs as the table lists them")
    generated = {}
    for i, (g, rel) in enumerate(zip(gen, SPEL_GENERATED)):
        program = SPEL_PROGRAMS[0] if i == 0 else SPEL_PROGRAMS[1]
        block = text[g.end():gen[i + 1].start() if i + 1 < len(gen) else len(text)]
        idl = json.loads(ctx.path(rel).read_text(encoding="utf-8"))
        generated[rel] = idl
        counts = (str(idl.get("version")), len(idl.get("messages", [])), len(idl.get("types", [])))
        if (g.group(1), int(g.group(2)), int(g.group(3))) != counts:
            problems.append(f"{SPEL_LOG}: {rel} stated as {g.groups()[:3]}, the file holds {counts}")
        if not re.search(r"against the hand-written IDL: \d+ messages and types compared, 0 difference\(s\)", block):
            problems.append(f"{SPEL_LOG}: {rel} has no '0 difference(s)' line")
        got = re.search(r"committed vectors: SPEL v2 decoded (\d+) of (\d+) exactly; mutants refused", block)
        if not got or (int(got.group(1)), int(got.group(2))) != (vectors[program], vectors[program]):
            problems.append(f"{SPEL_LOG}: {rel}: vectors decoded {got.groups() if got else None}, the vector file "
                            f"holds {vectors[program]}")
        if i != 1:  # the attestation program's IDL and the named copy's read the public messages
            got = re.search(r"recorded messages: SPEL v2 decoded (\d+) of (\d+) exactly; mutants refused", block)
            if not got or (int(got.group(1)), int(got.group(2))) != (sent[program], sent[program]):
                problems.append(f"{SPEL_LOG}: {rel}: public messages decoded {got.groups() if got else None}, "
                                f"{SPEL_MESSAGES} lists {sent[program]} sent to {program}")
        problems.extend(f"{rel}: {d}" for d in _semantics(idl, hand[program], program))
    if _types_by_name(generated[SPEL_GENERATED[1]]) != _types_by_name(generated[SPEL_NAMED]):
        problems.append(f"{SPEL_NAMED}: differs from the patched crate's IDL beyond the tuple's name")
    for p, rel in zip(SPEL_PROGRAMS, SPEL_GENERATED[:2]):
        if ctx.path(rel).read_bytes() != ctx.path(f"{SPEL_V040_DIR}/{p}.idl-v2.json").read_bytes():
            problems.append(f"{rel}: not byte for byte #301's run on LEZ v0.4.0 ({SPEL_V040_DIR})")
    fail_if(problems, "SPEL v0.8.1 on LEZ v0.4.1")
    return [f"SPEL v0.8.1 ({SPEL_COMMIT[:8]}) on LEZ v0.4.1 ({lez[:8]}): 3 generated IDLs, each equal to its "
            "hand-written IDL message by message and type by type, the vectors decoded "
            f"({vectors['ferrata_attestation']} and {vectors['ferrata_bridge']})",
            f"the public testnet's messages decoded: {sent['ferrata_attestation']} of the attestation program's and "
            f"{sent['ferrata_bridge']} of the bridge's ({SPEL_MESSAGES}, {len(rows)} rows)",
            "the named copy's bridge IDL = the patched crate's but for the tuple's name; both IDLs byte for byte "
            "#301's on LEZ v0.4.0; the released generator stops at the unnamed tuple, as recorded"]
