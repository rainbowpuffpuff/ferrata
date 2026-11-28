"""The privacy suite with real proofs on LEZ v0.4.0 (docs/port-v0.4.0/privacy-real-v0.4.0/), re-read offline.

The record holds what scripts/privacy/real.sh's steps wrote for a run on a 20-core desktop (CPU proving): the analysis
of the run's public data (generated/: adversary.py's results.json and its three tables), proofs.py's proofs.json (each
private LEZ transaction's proof; each release's succinct proof, Groth16 step and verifications; the run's record),
release-journals.json (each release's journal, as `ferrata-e2e groth16` wrote it), dev/ (the same test binary in dev
mode on the same machine, if made) and README.md. `lez040-privacy-real` checks, from those files alone:

- generated/results.json is a real-proof run (proofs.mode "real") on LEZ v0.4.0's layout and passes checks 0-4 of
  scripts/privacy/check-results.py (the record, the gate on every private default, the adversary at chance, no hidden
  value found, recovery from the seed alone), run here over the committed file with that script's own functions;
- each private LEZ transaction in proofs.json (claims and burns, ids in order) was proven succinct (no dev-mode fake
  receipt), its claim pruned to the digest of `ReceiptClaim::ok` of its exact journal (v0.4.0), its seal's outputs
  carrying that digest; their sizes constant per kind; results.json's proof summary (records, proving times, sizes)
  is the one these transactions give;
- each release with a Groth16 seal: proven with this tree's release program (docs/image-ids.md `release_31`), its
  Groth16 receipt and its succinct receipt both verified on the desktop, its seal 260 bytes for verifier 3.1.0 and
  unique, and verified here, in pure Python (verifylib/groth16.py), against that image id and the sha256 of its
  recorded journal; the run's record: the release id equal to the expected one, r0vm 3.1.0, the LEZ half exit 0;
- README.md states the counts this gives (private transactions proven and verified, releases with a verified
  Groth16 seal), the proving times' range and median per kind, and the machine as the run describes it;
- dev/, if present, passes checks 0-4 and equals docs/privacy/generated-v0.4.0/ (the published dev-mode tables) byte
  for byte apart from proving times: check-results.py's check 5.

Not checked here: that the tables are what adversary.py makes of the run's raw public bytes (not committed; the
README gives the raw archive's sha256), and the proofs themselves beyond the release seals (the LEZ receipts are not
committed; their verification is the harness's settlement, recorded in the run's log).
"""
from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import re
import statistics

from . import groth16
from .core import CheckFailed, check, fail_if

RECORD = "docs/port-v0.4.0/privacy-real-v0.4.0"
CHECK_RESULTS = "scripts/privacy/check-results.py"
DEV_PUBLISHED = "docs/privacy/generated-v0.4.0"
IMAGE_IDS = "docs/image-ids.md"
MACHINE = "a 20-core desktop (Intel Core Ultra 7 265KF, CPU proving)"
KINDS = (("claim", "claim, private (default)"), ("burn", "burn, private holding"))
USERS = 20

# The pairing check costs about 0.5 s a seal: each (seal, image id, digest) is verified once per process, so the
# tamper tests re-verify only what they alter (a changed seal, image or journal is a new key).
_verify_seal = functools.lru_cache(maxsize=None)(groth16.verify_seal)


def _check_results(root):
    spec = importlib.util.spec_from_file_location("privacy_check_results", root / CHECK_RESULTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _release_31(text: str) -> str:
    ids = re.findall(r"^\| release \(`bridge/guests`\): `release_31` \| `(0x[0-9a-f]{64})` \|", text, re.M)
    if len(ids) != 1:
        raise CheckFailed(f"{IMAGE_IDS}: not exactly one `release_31` row")
    return ids[0]


def _rules_0_to_4(cr, res) -> list:
    n = cr.user_count(res)
    return (cr.record_checks(res, n) + cr.gate_checks(res, n) + cr.adversary_checks(res, n)
            + cr.hidden_checks(res, n) + cr.recovery_checks(res, n))


def _fmt(x: float) -> str:
    return f"{x:.1f}"


@check(id="lez040-privacy-real", family="record", mode="offline",
       title="The 20-user privacy suite with real proofs on LEZ v0.4.0 (a 20-core desktop, CPU proving): its tables, "
             "proofs and Groth16 seals",
       what=f"{RECORD}/: generated/results.json under check-results.py's checks 0-4; proofs.json's private LEZ "
            "transactions and releases; each release seal verified against release_31 and its journal; README.md's "
            "counts and times; dev/ against the published dev-mode tables",
       against=f"{CHECK_RESULTS}'s own rules, {IMAGE_IDS} (release_31), RiscZeroGroth16Verifier 3.1.0's check in "
               f"verifylib/groth16.py, {DEV_PUBLISHED}/",
       inputs=(RECORD, CHECK_RESULTS, DEV_PUBLISHED, IMAGE_IDS))
def lez040_privacy_real(ctx):
    root = ctx.root
    problems, lines = [], []
    rec = ctx.path(RECORD)
    cr = _check_results(root)

    # 1. The tables: checks 0-4 of check-results.py, on the committed results.json of the real run.
    files = cr.load_files(rec / "generated")
    missing = [f for f in cr.FILES if files.get(f) is None]
    fail_if([f"generated/{f} is missing" for f in missing], "the record's tables")
    res = cr.parse_results(files["results.json"])
    if not isinstance(res, dict):
        raise CheckFailed("generated/results.json is not a results object")
    rules = _rules_0_to_4(cr, res)
    problems += [f"generated: check-results {name}: {detail}" for name, ok, detail in rules if not ok]
    mode = (res.get("proofs") or {}).get("mode")
    if mode != "real":
        problems.append(f"generated/results.json: proofs.mode is {mode!r}, not 'real'")
    lines.append(f"generated/: check-results.py checks 0-4, {sum(ok for _, ok, _ in rules)} of {len(rules)} hold; "
                 f"proofs.mode {mode!r}")

    # 2. The private LEZ transactions.
    proofs = json.loads((rec / "proofs.json").read_text(encoding="utf-8"))
    txs = proofs.get("lez_private_transactions") or []
    want_ids = [f"lez:{k}:private:{i:02d}" for k, _ in KINDS for i in range(USERS)]
    ids = [t.get("id") for t in txs]
    if ids != want_ids[:len(ids)] or len(ids) != len(want_ids):
        problems.append(f"proofs.json: {len(ids)} private LEZ transactions, not the {len(want_ids)} claims and burns in order")
    bad = [t.get("id") for t in txs if not (t.get("kind") == "succinct" and t.get("claim_is_pruned") is True
                                            and t.get("claim_is_ok_of_journal") is True
                                            and t.get("seal_outputs_carry_claim_digest") is True
                                            and isinstance(t.get("prove_s"), (int, float)) and t["prove_s"] > 0)]
    if bad:
        problems.append(f"proofs.json: {len(bad)} private LEZ transactions not a succinct proof with its claim "
                        f"pruned to ok(image, journal) and carried by the seal: {', '.join(map(str, bad[:4]))}")
    steps = (res.get("proofs") or {}).get("steps") or {}
    times = {}
    for kind, step in KINDS:
        subset = [t for t in txs if str(t.get("id", "")).startswith(f"lez:{kind}:")]
        for key in ("proof_bytes", "tx_bytes", "seal_words", "journal_bytes"):
            if len({t.get(key) for t in subset}) != 1:
                problems.append(f"proofs.json: the {kind}s' {key} is not one value across the {len(subset)}")
        summary = steps.get(step) or {}
        actual = [t["prove_s"] for t in subset if isinstance(t.get("prove_s"), (int, float))]
        reported = summary.get("prove_s") or {}
        if not actual or summary.get("records") != len(subset) or reported.get("n") != len(actual):
            problems.append(f"results.json proofs.steps[{step!r}]: records/prove_s.n are not proofs.json's {len(subset)}")
            continue
        if not (abs(reported.get("sum", 0) - sum(actual)) < 1e-6 and reported.get("min") == min(actual)
                and reported.get("max") == max(actual) and reported.get("median") == statistics.median(actual)):
            problems.append(f"results.json proofs.steps[{step!r}].prove_s is not the proofs' own times")
        for key in ("proof_bytes", "tx_bytes"):
            vals = [t.get(key) for t in subset]
            if (summary.get(key) or {}).get("min") != min(vals) or (summary.get(key) or {}).get("max") != max(vals):
                problems.append(f"results.json proofs.steps[{step!r}].{key} is not proofs.json's")
        times[kind] = (min(actual), statistics.median(actual), max(actual), subset[0].get("proof_bytes"),
                       subset[0].get("tx_bytes"))
    lines.append(f"{len(txs)} private LEZ transactions proven (succinct), claims pruned and carried by their seals; "
                 + "; ".join(f"{k}s {_fmt(a)}-{_fmt(c)} s, median {_fmt(b)}, receipt {p:,} B, transaction {x:,} B"
                             for k, (a, b, c, p, x) in times.items()))

    # 3. The releases: release_31, both receipts verified on the desktop, each seal verified here.
    rid = _release_31(ctx.path(IMAGE_IDS).read_text(encoding="utf-8"))
    journals = json.loads((rec / "release-journals.json").read_text(encoding="utf-8"))
    releases = proofs.get("releases") or []
    names = [r.get("name") for r in releases]
    if names != [f"release-{i:02d}" for i in range(len(names))]:
        problems.append(f"proofs.json: release names {names[:3]}... are not release-00 onwards in order")
    selector = "0x" + groth16.PARAMS["3.1.0"]["selector"]
    sealed, seals = [], []
    for r in releases:
        name, succ = r.get("name"), r.get("succinct") or {}
        if succ.get("image_id") != rid:
            problems.append(f"{name}: proven with {succ.get('image_id')}, not release_31 {rid}")
        if not r.get("seal"):
            continue
        seal = bytes.fromhex(r["seal"].removeprefix("0x"))
        seals.append(seal)
        if sorted(r.get("verified") or []) != ["groth16", "succinct"]:
            problems.append(f"{name}: verified {r.get('verified')}, not both its Groth16 and succinct receipts")
        if r.get("selector") != selector or len(seal) != 260:
            problems.append(f"{name}: selector {r.get('selector')} / {len(seal)} bytes, not verifier 3.1.0's 260-byte seal")
        journal = (journals.get(name) or {}).get("journal")
        if not journal:
            problems.append(f"{name}: no journal in release-journals.json")
            continue
        jb = bytes.fromhex(journal.removeprefix("0x"))
        digest = hashlib.sha256(jb).hexdigest()
        if (journals.get(name) or {}).get("journal_sha256") != digest:
            problems.append(f"{name}: release-journals.json's journal_sha256 is not its journal's")
        ok, rel, why = _verify_seal(seal, bytes.fromhex(rid[2:]), bytes.fromhex(digest))
        if not (ok and rel == "3.1.0"):
            problems.append(f"{name}: its seal does not verify for release_31 and its journal: {why or rel}")
        else:
            sealed.append(name)
    if len(set(seals)) != len(seals):
        problems.append("proofs.json: two releases carry the same seal")
    run = proofs.get("gpu_container") or {}
    if run.get("release_image_id") != rid or run.get("release_id_equal_expected") is not True:
        problems.append(f"the run's record: release id {run.get('release_image_id')} not release_31 as expected")
    if "3.1.0" not in str(run.get("r0vm_version")):
        problems.append(f"the run's record: r0vm {run.get('r0vm_version')!r}, not 3.1.0")
    if (run.get("lez_half") or {}).get("exit") != 0:
        problems.append("the run's record: the LEZ half did not exit 0")
    lines.append(f"{len(sealed)} of {len(releases)} releases' Groth16 seals verify here for release_31 ({rid[:10]}…) "
                 f"and their journals (verifier 3.1.0); each verified on the desktop with its succinct receipt")

    # 4. README.md states what the record gives.
    readme = (rec / "README.md").read_text(encoding="utf-8")
    phrases = [MACHINE, f"**{len(txs)} of {2 * USERS}** private LEZ transactions",
               f"**{len(sealed)} of {USERS}** releases"]
    for kind, (a, b, c, _, _) in times.items():
        phrases.append(f"{kind}s **{_fmt(a)}–{_fmt(c)} s**, median {_fmt(b)} s")
    for p in phrases:
        if p not in readme:
            problems.append(f"README.md does not state {p!r}")

    # 5. dev/: the same binary in dev mode, against the published dev-mode tables (check 5).
    if (rec / "dev").is_dir():
        dfiles = cr.load_files(rec / "dev")
        dres = cr.parse_results(dfiles.get("results.json") or b"")
        pub = ctx.path(DEV_PUBLISHED)
        pfiles = cr.load_files(pub)
        drules = _rules_0_to_4(cr, dres) if isinstance(dres, dict) else [("results.json", False, "not parsed")]
        same = cr.file_checks(dfiles, pfiles, dres, cr.parse_results(pfiles["results.json"]), pub)
        problems += [f"dev: check-results {name}: {detail}" for name, ok, detail in drules + same if not ok]
        lines.append(f"dev/: checks 0-4 {sum(ok for _, ok, _ in drules)} of {len(drules)}; equal to {DEV_PUBLISHED}/ "
                     f"apart from proving times: {sum(ok for _, ok, _ in same)} of {len(same)} files")
    fail_if(problems, "the real-proof privacy record on LEZ v0.4.0")
    return lines
