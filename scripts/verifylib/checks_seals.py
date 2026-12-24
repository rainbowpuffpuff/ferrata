"""The seal family, offline: every Groth16 seal the repository records, verified locally against the image id and
journal its records give (verifylib/groth16.py, RISC Zero's verifier in pure Python, releases 3.0.0 and 3.1.0).

The seals are found the way scripts/verify-mainnet-risc0.py finds them (its `Catalog`: crown runs, receipt
directories, the vault's real fixtures, the bridge's release guest runs), once for each release's selector.
"""
from __future__ import annotations

import importlib.util
import time
from pathlib import Path

from . import groth16
from .core import CheckFailed, check, fail_if

GHSA = ("RISC Zero's verifier 3.0.0 accepts forged claims (GHSA-mm6c-35cm-g4x2, 11 November 2026; "
        "docs/security/risc0-groth16-advisory-2026-11-21/): a 3.0.0 seal that verifies is well-formed for those "
        "circuits, not evidence of a sound proof")


def _catalog_module(root: Path):
    path = root / "scripts" / "verify-mainnet-risc0.py"
    spec = importlib.util.spec_from_file_location("verify_mainnet_risc0", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def recorded_seals(root: Path, release: str):
    """(entries, nojournal, unmapped) of the recorded seals of `release`: each entry a seal with the image id and the
    journal its records give (one entry per distinct pair)."""
    mod = _catalog_module(root)
    selector = bytes.fromhex(groth16.PARAMS[release]["selector"])
    entries, nojournal, unmapped, _found, _skipped, _notes = mod.Catalog(str(root), selector).build()
    return entries, nojournal, unmapped


LIVE_PROOFS = "e2e/runs/live-roundtrip-2026-11-24/proofs.json"  # EVIDENCE row 250: the proofs the vault verified


def _live_proofs(root: Path) -> list:
    """The test network's live round trip: the prover client's records of the checkpoint and release proofs (seal,
    image id, journal), which scripts/verify-live-roundtrip.py holds to the vault's transactions."""
    import hashlib
    import json
    f = root / LIVE_PROOFS
    if not f.exists():
        return []
    d = json.loads(f.read_text())
    out = []
    for name in ("checkpoint", "release"):
        x = d.get(name) or {}
        if x.get("seal") and x.get("image_id") and x.get("journal"):
            journal = bytes.fromhex(x["journal"].removeprefix("0x"))
            out.append({"seal": bytes.fromhex(x["seal"].removeprefix("0x")),
                        "image": bytes.fromhex(x["image_id"].removeprefix("0x")),
                        "digest": hashlib.sha256(journal).digest(), "label": f"{LIVE_PROOFS} {name}"})
    return out


PRIVACY_REAL040 = "docs/port-v0.4.0/privacy-real-v0.4.0"  # the privacy suite's release proofs on LEZ v0.4.0


def _privacy_real040_proofs(root: Path) -> list:
    """The release proofs of the privacy suite with real proofs on LEZ v0.4.0: proofs.json's seals and image ids with
    release-journals.json's journals (`lez040-privacy-real` holds the rest of that record)."""
    import hashlib
    import json
    d = root / PRIVACY_REAL040
    if not (d / "proofs.json").exists() or not (d / "release-journals.json").exists():
        return []
    proofs = json.loads((d / "proofs.json").read_text())
    journals = json.loads((d / "release-journals.json").read_text())
    out = []
    for r in proofs.get("releases") or []:
        j = (journals.get(r.get("name")) or {}).get("journal")
        image = (r.get("succinct") or {}).get("image_id")
        if r.get("seal") and image and j:
            out.append({"seal": bytes.fromhex(r["seal"].removeprefix("0x")), "image": bytes.fromhex(image.removeprefix("0x")),
                        "digest": hashlib.sha256(bytes.fromhex(j.removeprefix("0x"))).digest(),
                        "label": f"{PRIVACY_REAL040} {r['name']}"})
    return out


# the public LEZ v0.4.1 testnet's two return legs (rule A)
RETURN041 = ("e2e/runs/testnet041-return-1/proofs", "e2e/runs/testnet041-return-2/proofs")


def _testnet041_return_proofs(root: Path) -> list:
    """The return legs on the public LEZ v0.4.1 testnet: each proof's seal and journal (proofs/<name>/seal.hex and
    journal.hex for the two checkpoints, proofs/release/<burn>.seal.hex and .journal.hex for the releases), its image id
    from the executor's report beside them (exec.out). scripts/verify-testnet041.py's `seals` check holds the same seals
    to the vault's verifier and to the calldata of their Sepolia transactions."""
    import hashlib
    import re
    out = []
    for sp in (p for d in RETURN041 for p in sorted((root / d).rglob("*seal.hex"))):
        pre = sp.name[:-len("seal.hex")]
        jp, xp = sp.with_name(pre + "journal.hex"), sp.with_name(pre + "exec.out")
        if not (jp.is_file() and xp.is_file()):
            continue
        m = re.search(r'"image_id"\s*:\s*"0x([0-9a-fA-F]{64})"', xp.read_text())
        if not m:
            continue
        journal = bytes.fromhex(jp.read_text().strip().removeprefix("0x"))
        out.append({"seal": bytes.fromhex(sp.read_text().strip().removeprefix("0x")), "image": bytes.fromhex(m.group(1)),
                    "digest": hashlib.sha256(journal).digest(), "label": str(sp.relative_to(root))})
    return out


def _round_trip_checkpoints(root: Path) -> list:
    """The checkpoints of the recorded round trips that keep their seal (e2e/runs/<run>/run/checkpoint/): seal.hex, the
    journal the checkpoint tool computed (cp-ci-b.json) and the rule (B) image id the run's vault took (params.json)."""
    import hashlib
    import json
    out = []
    for sp in sorted(root.glob("e2e/runs/*/run/checkpoint/seal.hex")):
        cp, params = sp.with_name("cp-ci-b.json"), sp.parent.parent / "params.json"
        if not (cp.is_file() and params.is_file()):
            continue
        journal, image = json.loads(cp.read_text()).get("journal"), json.loads(params.read_text()).get("checkpointImageIdB")
        if journal and image:
            out.append({"seal": bytes.fromhex(sp.read_text().strip().removeprefix("0x")),
                        "image": bytes.fromhex(image.removeprefix("0x")),
                        "digest": hashlib.sha256(bytes.fromhex(journal.removeprefix("0x"))).digest(),
                        "label": str(sp.relative_to(root))})
    return out


def _extra_proofs(root: Path) -> list:
    """The 3.1.0 proofs recorded outside the catalog's rules: the live round trip's, the privacy suite's on v0.4.0, the
    public testnet's return leg and the recorded round trips' checkpoints,
    each (seal, image id, journal digest) once (recorded by both sources, it is counted and verified under the first)."""
    out, seen = [], set()
    for e in _live_proofs(root) + _privacy_real040_proofs(root) + _testnet041_return_proofs(root) + _round_trip_checkpoints(root):
        key = (e["seal"], e["image"], e["digest"])
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out


def _seal_check(ctx, release: str):
    t0 = time.monotonic()
    entries, nojournal, unmapped = recorded_seals(ctx.root, release)
    if release == "3.1.0":
        live = _extra_proofs(ctx.root)
        seen = {e["seal"] for e in entries}
        entries = entries + [e for e in live if e["seal"] not in seen]
        unmapped = {k: v for k, v in unmapped.items() if bytes.fromhex(k) not in {e["seal"] for e in live}}
    if not entries:
        raise CheckFailed(f"no recorded {release} seal with its image id and journal was found")
    problems, runs = [], {}
    for e in entries:
        ok, rel, why = groth16.verify_seal(e["seal"], e["image"], e["digest"])
        if not ok or rel != release:
            problems.append(f"{e['label']}: seal {e['seal'][:10].hex()}… does not verify for image "
                            f"{e['image'].hex()[:16]}… and its journal: {why or rel}")
        top = "/".join(e["label"].split("/")[:3])
        runs[top] = runs.get(top, 0) + 1
    fail_if(problems, f"the recorded {release} seals")
    lines = [f"{len(entries)} of {len(entries)} recorded (seal, image id, journal) verify locally with release "
             f"{release}'s verifying key and control root, in {time.monotonic() - t0:.0f} s",
             "from: " + ", ".join(f"{k} ({n})" for k, n in sorted(runs.items()))]
    if nojournal:
        lines.append(f"{len(nojournal)} more recorded without their journal (not verifiable here): "
                     + ", ".join(sorted({x['label'] for x in nojournal}))[:300])
    if unmapped:
        lines.append(f"{len(unmapped)} more found in files no record rule maps to an image id: "
                     + ", ".join(sorted({f for fs in unmapped.values() for f in fs}))[:300])
    return lines


@check(id="seals-v3.0", family="seal", mode="offline", evidence=(149, 41, 91, 141, 273),
       rows=("RFP-022 F.7",),
       title="Every recorded RISC Zero 3.0.0 Groth16 seal verified locally (pure Python)",
       what="each Groth16 seal of release 3.0.0 the tree records (the crown runs' checkpoints and releases, the "
            "zone-bridge runs, the vault's real fixtures, the bridge's release runs) with its image id and journal",
       against="RiscZeroGroth16Verifier 3.0.0's own check, in verifylib/groth16.py: the claim digest, the control "
               "root and BN254 control id of risc0-ethereum v3.0.0, its verifying key, the pairing check. " + GHSA,
       inputs=("scripts/verify-mainnet-risc0.py", "e2e/runs", "vault/test/real", "bridge/artifacts"))
def seals_v30(ctx):
    return _seal_check(ctx, "3.0.0")


@check(id="seals-v3.1", family="seal", mode="offline", evidence=(231, 232, 250, 266, 273, 307, 316, 323, 342, 356, 364),
       rows=("RFP-022 R.8", "RFP-022 R.10", "RFP-022 F.7", "RFP-022 Sec.2"),
       title="Every recorded RISC Zero 3.1.0 Groth16 seal verified locally (pure Python)",
       what="each Groth16 seal of release 3.1.0 the tree records with its image id and journal: the vault's 3.1 "
            "fixtures, the four-key rc3 run (e2e/runs/zone-bridge-rc3-multi) and the test network's live round trip (its checkpoint and release proofs, e2e/runs/"
            "live-roundtrip-2026-11-24/proofs.json, the ones the vault verified on Sepolia) and the privacy suite's "
            "release proofs on LEZ v0.4.0 (docs/port-v0.4.0/privacy-real-v0.4.0/, with their journals), the public testnet's "
            "return leg and the mini-app's Basecamp runs' checkpoints (e2e/runs/bc041-*/run/checkpoint/)",
       against="RiscZeroGroth16Verifier 3.1.0's own check (risc0-ethereum v3.1.0, selector 0xe71e6620, the verifier "
               "our test network's vault pins), in verifylib/groth16.py",
       inputs=("scripts/verify-mainnet-risc0.py", LIVE_PROOFS, PRIVACY_REAL040, "vault/test/real"))
def seals_v31(ctx):
    return _seal_check(ctx, "3.1.0")
