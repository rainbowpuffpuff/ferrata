"""Offline re-checks of the LEZ v0.4.1 port's own records (docs/port-v0.4.1.md).

The selector is parsed as shell text, never run; the tag record is GitHub's `git ls-remote` as read once and
committed (docs/port-v0.4.1/lez-tags.json).
"""
from __future__ import annotations

import json
import re

from .core import CheckFailed, check, fail_if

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
