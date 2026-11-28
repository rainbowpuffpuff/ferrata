"""The privacy suite with real proofs on LEZ v0.4.0 (docs/port-v0.4.0/privacy-real-v0.4.0/), re-read offline.

The record holds what scripts/privacy/real.sh's steps wrote for a run on a 20-core desktop (CPU proving): the analysis
of the run's public data (generated/: adversary.py's results.json and its three tables), proofs.py's proofs.json (each
private LEZ transaction's proof; each release's succinct proof, Groth16 step and verifications; the run's record),
release-journals.json (each release's journal, as `ferrata-e2e groth16` wrote it), controls.json (the unrelated
receipts the analysis compared the seals with), dev/ (the same test binary in dev mode on the same machine), logs/ and
README.md. `lez040-privacy-real` checks, from those files and the tree alone:

- generated/results.json is a real-proof run and passes checks 0-4 of scripts/privacy/check-results.py (the record,
  the gate on every private default, the adversary at chance, no hidden value found, recovery from the seed alone),
  run here over the committed file with that script's own functions; its claim and burn steps are succinct receipts
  whose public checks (claim parsed, journal = the message's frame, claim = ok(circuit, journal), seal outputs = the
  claim digest) hold for every record; its sizes are proofs.json's; generated/summary.md says the same (proofs real,
  the bridge program and circuit, the gate's and the proofs table's sizes);
- the programs: the bridge program is docs/image-ids.md's `ferrata_bridge_040`, the circuit the one the published
  dev-mode tables (docs/privacy/generated-v0.4.0/) name, in proofs.json, results.json and summary.md alike;
- each private LEZ transaction in proofs.json (claims and burns, ids in order) was proven succinct, its claim pruned
  to the digest of `ReceiptClaim::ok` of its exact journal, its seal's outputs carrying that digest; sizes constant per
  kind; results.json's proof summary (records, proving times, sizes) is the one these transactions give; the LEZ half's
  log has one "proven in" line per transaction with its time and sizes, "proofs real", no dev-mode warning, and the
  test's "ok";
- each release: proven with this tree's release program (docs/image-ids.md `release_31`), its Groth16 and succinct
  receipts both verified on the desktop (proofs.json, finish.txt, releases.txt), its seal 260 bytes for verifier
  3.1.0, and verified here in pure Python (verifylib/groth16.py) against `release_31` and the sha256 of its recorded
  journal; each journal names the run's chain, vault and configuration (summary.md's), and no two journals are equal;
  the vault half with the real verifier passed (vault-half.log), and so did the run's steps (steps.txt);
- the run's record: the release id equal to the expected one, r0vm 3.1.0, the LEZ half's exit 0, no GPU, the machine
  README.md names;
- controls.json's receipts are in the tree with those sha256, and they are the analysis' unrelated receipts;
- README.md states the counts, times, sizes and gas this gives;
- dev/ passes checks 0-4 and equals docs/privacy/generated-v0.4.0/ byte for byte apart from proving times
  (check-results.py's check 5).

Not checked here: that the tables are what adversary.py makes of the run's raw public bytes (not committed; the README
gives the raw archive's sha256), and the LEZ receipts themselves (not committed; their verification is the harness's
settlement, recorded in the run's log).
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
MACHINE_RUN = "20-core desktop (Intel Core Ultra 7 265KF)"  # how the run's record (proofs.json gpu_container) names it
KINDS = (("claim", "claim, private (default)"), ("burn", "burn, private holding"))
RELEASE_STEP = "release, NOut of the release statement"
PUBLIC_CHECKS = ("claim_parsed", "journal_is_message_prefix", "claim_is_ok_of_journal", "seal_outputs_carry_claim_digest")
USERS = 20

# The pairing check costs about 0.5 s a seal: each (seal, image id, digest) is verified once per process, so the
# tamper tests re-verify only what they alter (a changed seal, image or journal is a new key).
_verify_seal = functools.lru_cache(maxsize=None)(groth16.verify_seal)


def _check_results(root):
    spec = importlib.util.spec_from_file_location("privacy_check_results", root / CHECK_RESULTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _image_id(text: str, name: str) -> str:
    ids = re.findall(r"^\| [^|\n]*`" + re.escape(name) + r"` \| `(0x[0-9a-f]{64})` \|", text, re.M)
    if len(ids) != 1:
        raise CheckFailed(f"{IMAGE_IDS}: not exactly one `{name}` row")
    return ids[0]


def _header(summary: str) -> dict:
    """The first lines of a summary.md: bridge program, vault, chain, configuration, proofs mode, circuit."""
    m = re.search(r"Bridge program image `([0-9a-f]{64})`; vault `(0x[0-9a-f]{40})` on chain (\d+); configuration "
                  r"`(0x[0-9a-f]{64})`; (\d+) users per direction; proofs: \*\*(\w+)\*\* \(LEZ's privacy-preserving "
                  r"circuit `([0-9a-f]{64})`\)", summary)
    if not m:
        raise CheckFailed("summary.md: no header line naming the bridge program, vault, chain, configuration and proofs")
    return dict(zip(("bridge", "vault", "chain", "config", "users", "proofs", "circuit"), m.groups()))


def _rules_0_to_4(cr, res) -> list:
    n = cr.user_count(res)
    return (cr.record_checks(res, n) + cr.gate_checks(res, n) + cr.adversary_checks(res, n)
            + cr.hidden_checks(res, n) + cr.recovery_checks(res, n))


def _fmt(x: float) -> str:
    return f"{x:.1f}"


def _span(vals, unit="s") -> str:
    return f"{_fmt(min(vals))}–{_fmt(max(vals))} {unit}, median {_fmt(statistics.median(vals))} {unit}"


@check(id="lez040-privacy-real", family="record", mode="offline",
       title="The 20-user privacy suite with real proofs on LEZ v0.4.0 (a 20-core desktop, CPU proving): its tables, "
             "proofs, Groth16 seals and logs",
       what=f"{RECORD}/: generated/ under check-results.py's checks 0-4 and against proofs.json; the programs; the 40 "
            "private LEZ transactions and the LEZ half's log; each release seal verified against release_31 and its "
            "journal, each journal of this run; the releases', finish and vault logs; controls.json; README.md's "
            "figures; dev/ against the published dev-mode tables",
       against=f"{CHECK_RESULTS}'s own rules, {IMAGE_IDS} (ferrata_bridge_040, release_31), RiscZeroGroth16Verifier "
               f"3.1.0's check in verifylib/groth16.py, {DEV_PUBLISHED}/, the control receipts in the tree",
       inputs=(RECORD, CHECK_RESULTS, DEV_PUBLISHED, IMAGE_IDS,
               "gpu-prover/results/gpu-l4-bridge/lez-bridge", "gpu-prover/results/gpu-l4-attest-2/lez-attest",
               "lez/results/v0.4.0/p4-minimum/runs/cpu16"))
def lez040_privacy_real(ctx):
    root = ctx.root
    problems, lines = [], []
    rec = ctx.path(RECORD)
    cr = _check_results(root)
    ids_text = ctx.path(IMAGE_IDS).read_text(encoding="utf-8")
    proofs = json.loads((rec / "proofs.json").read_text(encoding="utf-8"))
    txs = proofs.get("lez_private_transactions") or []
    releases = proofs.get("releases") or []
    readme = (rec / "README.md").read_text(encoding="utf-8")
    log = lambda name: (rec / "logs" / name).read_text(encoding="utf-8") if (rec / "logs" / name).exists() else ""

    # 1. The tables: checks 0-4 of check-results.py on the committed results.json; what it and summary.md say.
    files = cr.load_files(rec / "generated")
    fail_if([f"generated/{f} is missing" for f in cr.FILES if files.get(f) is None], "the record's tables")
    res = cr.parse_results(files["results.json"])
    if not isinstance(res, dict):
        raise CheckFailed("generated/results.json is not a results object")
    rules = _rules_0_to_4(cr, res)
    problems += [f"generated: check-results {name}: {detail}" for name, ok, detail in rules if not ok]
    rproofs = res.get("proofs") or {}
    if rproofs.get("mode") != "real" or proofs.get("proofs") != "real":
        problems.append(f"generated/results.json proofs.mode {rproofs.get('mode')!r} / proofs.json proofs "
                        f"{proofs.get('proofs')!r}: not 'real'")
    summary = files["summary.md"].decode("utf-8", "replace")
    head = _header(summary)
    if head["proofs"] != "real":
        problems.append(f"generated/summary.md says proofs: **{head['proofs']}**, not real")
    steps = rproofs.get("steps") or {}
    for kind, step in KINDS:
        st = steps.get(step) or {}
        if st.get("kinds") != ["succinct"]:
            problems.append(f"results.json proofs.steps[{step!r}].kinds is {st.get('kinds')}, not ['succinct']")
        held = st.get("public_checks") or {}
        bad = [k for k in PUBLIC_CHECKS if held.get(k) != [USERS, USERS]]
        if bad:
            problems.append(f"results.json proofs.steps[{step!r}].public_checks: {', '.join(bad)} not {USERS} of {USERS}")

    # 2. The programs.
    bridge = _image_id(ids_text, "ferrata_bridge_040")[2:]
    dev_head = _header(ctx.path(DEV_PUBLISHED, ).joinpath("summary.md").read_text(encoding="utf-8"))
    for what, got in (("summary.md's bridge program", head["bridge"]), ("proofs.json bridge_image_id", proofs.get("bridge_image_id"))):
        if got != bridge:
            problems.append(f"{what} {got} is not {IMAGE_IDS}'s ferrata_bridge_040 {bridge}")
    for what, got in (("summary.md's circuit", head["circuit"]), ("results.json's circuit", rproofs.get("circuit_image_id")),
                      ("proofs.json circuit_image_id", proofs.get("circuit_image_id"))):
        if got != dev_head["circuit"]:
            problems.append(f"{what} {got} is not the circuit of {DEV_PUBLISHED}/ ({dev_head['circuit']})")
    lines.append(f"generated/: check-results.py checks 0-4, {sum(ok for _, ok, _ in rules)} of {len(rules)} hold; proofs "
                 f"real (results.json, proofs.json, summary.md); bridge ferrata_bridge_040, circuit {dev_head['circuit'][:8]}…")

    # 3. The private LEZ transactions, against results.json, summary.md and the LEZ half's log.
    want_ids = [f"lez:{k}:private:{i:02d}" for k, _ in KINDS for i in range(USERS)]
    if [t.get("id") for t in txs] != want_ids:
        problems.append(f"proofs.json: {len(txs)} private LEZ transactions, not the {len(want_ids)} claims and burns in order")
    bad = [t.get("id") for t in txs if not (t.get("kind") == "succinct" and t.get("claim_is_pruned") is True
                                            and t.get("claim_is_ok_of_journal") is True
                                            and t.get("seal_outputs_carry_claim_digest") is True
                                            and isinstance(t.get("prove_s"), (int, float)) and t["prove_s"] > 0)]
    if bad:
        problems.append(f"proofs.json: {len(bad)} private LEZ transactions not a succinct proof with its claim "
                        f"pruned to ok(image, journal) and carried by the seal: {', '.join(map(str, bad[:4]))}")
    lez_log = log("lez-half.log")
    lez_lines = {m.group(1): m.groups()[1:] for m in re.finditer(
        r"^(lez:\w+:private:\d\d): proven in ([0-9.]+) s \(succinct\), receipt (\d+) bytes, transaction (\d+) bytes$",
        lez_log, re.M)}
    if ("LEZ half: proofs real" not in lez_log or "WARNING" in lez_log or "test result: ok. 1 passed" not in lez_log
            or sorted(lez_lines) != sorted(want_ids)):
        problems.append("logs/lez-half.log: not one 'proven in' line per private transaction, 'proofs real', no "
                        "dev-mode warning and the test's ok")
    for t in txs:
        got = lez_lines.get(t.get("id"))
        if got and (got[0] != _fmt(t["prove_s"]) or int(got[1]) != t.get("proof_bytes") or int(got[2]) != t.get("tx_bytes")):
            problems.append(f"logs/lez-half.log: {t['id']}'s line ({', '.join(got)}) is not proofs.json's")
    sizes = res.get("sizes") or {}
    times = {}
    for kind, step in KINDS:
        subset = [t for t in txs if str(t.get("id", "")).startswith(f"lez:{kind}:")]
        for key in ("proof_bytes", "tx_bytes", "seal_words", "journal_bytes"):
            if len({t.get(key) for t in subset}) != 1:
                problems.append(f"proofs.json: the {kind}s' {key} is not one value across the {len(subset)}")
        if not subset:
            continue
        summary_st = steps.get(step) or {}
        actual = [t["prove_s"] for t in subset if isinstance(t.get("prove_s"), (int, float))]
        reported = summary_st.get("prove_s") or {}
        if not actual or summary_st.get("records") != len(subset) or reported.get("n") != len(actual):
            problems.append(f"results.json proofs.steps[{step!r}]: records/prove_s.n are not proofs.json's {len(subset)}")
            continue
        if not (abs(reported.get("sum", 0) - sum(actual)) < 1e-6 and reported.get("min") == min(actual)
                and reported.get("max") == max(actual) and reported.get("median") == statistics.median(actual)):
            problems.append(f"results.json proofs.steps[{step!r}].prove_s is not the proofs' own times")
        p, x = subset[0].get("proof_bytes"), subset[0].get("tx_bytes")
        for key, v in (("proof_bytes", p), ("tx_bytes", x)):
            if (summary_st.get(key) or {}).get("min") != v or (summary_st.get(key) or {}).get("max") != v:
                problems.append(f"results.json proofs.steps[{step!r}].{key} is not proofs.json's {v}")
        if sizes.get(step) != [x, x]:
            problems.append(f"results.json sizes[{step!r}] is {sizes.get(step)}, not proofs.json's {x}")
        if f"| {step} | {x:,}-{x:,} | yes |" not in summary or f"| {step} | succinct | {p:,} | {x:,} |" not in summary:
            problems.append(f"generated/summary.md: the gate's or the proofs table's row for {step!r} is not "
                            f"{x:,} bytes, succinct, a {p:,}-byte proof")
        times[kind] = (actual, p, x)
    lines.append(f"{len(txs)} private LEZ transactions proven (succinct), claims pruned and carried by their seals, each "
                 "in the LEZ half's log; " + "; ".join(f"{k}s {_span(a)}, receipt {p:,} B, transaction {x:,} B"
                                                     for k, (a, p, x) in times.items()))

    # 4. The releases: release_31, both receipts verified on the desktop, each journal this run's, each seal verified.
    rid = _image_id(ids_text, "release_31")
    journals = json.loads((rec / "release-journals.json").read_text(encoding="utf-8"))
    names = [r.get("name") for r in releases]
    if names != [f"release-{i:02d}" for i in range(USERS)]:
        problems.append(f"proofs.json: releases {names[:3]}... are not release-00 to release-{USERS - 1:02d} in order")
    selector = "0x" + groth16.PARAMS["3.1.0"]["selector"]
    chain_word = int(head["chain"]).to_bytes(32, "big")
    vault, config = bytes.fromhex(head["vault"][2:]), bytes.fromhex(head["config"][2:])
    sealed, seals, seen_journals = [], [], set()
    for r in releases:
        name, succ = r.get("name"), r.get("succinct") or {}
        if succ.get("image_id") != rid:
            problems.append(f"{name}: proven with {succ.get('image_id')}, not release_31 {rid}")
        if not r.get("seal"):
            problems.append(f"{name}: no Groth16 seal")
            continue
        seal = bytes.fromhex(r["seal"].removeprefix("0x"))
        seals.append(seal)
        if sorted(r.get("verified") or []) != ["groth16", "succinct"]:
            problems.append(f"{name}: verified {r.get('verified')}, not both its Groth16 and succinct receipts")
        if r.get("selector") != selector or len(seal) != 260:
            problems.append(f"{name}: selector {r.get('selector')} / {len(seal)} bytes, not verifier 3.1.0's 260-byte seal")
        entry = journals.get(name) or {}
        if not entry.get("journal"):
            problems.append(f"{name}: no journal in release-journals.json")
            continue
        jb = bytes.fromhex(entry["journal"].removeprefix("0x"))
        digest = hashlib.sha256(jb).hexdigest()
        if entry.get("journal_sha256") != digest or entry.get("journal_sha256_succinct") != digest:
            problems.append(f"{name}: release-journals.json's journal_sha256 (Groth16 or succinct) is not its journal's")
        if jb[32:64] != chain_word or jb[76:96] != vault or jb[96:128] != config:
            problems.append(f"{name}: its journal does not name this run's chain {head['chain']}, vault {head['vault']} "
                            f"and configuration {head['config'][:10]}…")
        if jb in seen_journals:
            problems.append(f"{name}: its journal is another release's")
        seen_journals.add(jb)
        ok, rel, why = _verify_seal(seal, bytes.fromhex(rid[2:]), bytes.fromhex(digest))
        if not (ok and rel == "3.1.0"):
            problems.append(f"{name}: its seal does not verify for release_31 and its journal: {why or rel}")
        else:
            sealed.append(name)
    if len(set(seals)) != len(seals):
        problems.append("proofs.json: two releases carry the same seal")
    rel_lines = re.findall(r"^(release-\d\d) prove 0 \d+ s p254 0 \d+ s$", log("releases.txt"), re.M)
    fin_lines = re.findall(r"^(release-\d\d) groth16 0 verify-groth16 0 verify-succinct 0 \d+ s$", log("finish.txt"), re.M)
    if rel_lines != names or fin_lines != names:
        problems.append(f"logs/releases.txt or finish.txt: {len(rel_lines)} and {len(fin_lines)} releases proven / "
                        f"assembled and verified, not the {len(names)} of proofs.json")
    vlog, mlog = log("vault-half.log"), log("vault-half-mock-verifier.log")
    gas_re = r"\[PASS\] test_privacySuite_ethereumHalf\(\) \(gas: (\d+)\)"
    gas, mgas = re.search(gas_re, vlog), re.search(gas_re, mlog)
    if not gas or "Suite result: ok. 1 passed; 0 failed" not in vlog:
        problems.append("logs/vault-half.log: the vault half with the real verifier did not pass")
    elif not mgas or int(gas.group(1)) <= int(mgas.group(1)):
        # The real verifier's pairing checks cost gas the mock does not: the same suite on the mock must cost less.
        problems.append("logs/vault-half.log: its gas is not above the mock-verifier run's (vault-half-mock-verifier.log): "
                        "not the run with RiscZeroGroth16Verifier")
    steps_log = log("steps.txt")
    for line in ("real-lez exit 0 ", f"finish groth16+verify ok {USERS} of {USERS} ", "real-vault-groth16 exit 0 ",
                 "real-full-analysis exit 0 ", "dev-lez exit 0 "):
        if line not in steps_log:
            problems.append(f"logs/steps.txt has no {line.strip()!r}")
    run = proofs.get("gpu_container") or {}
    if run.get("release_image_id") != rid or run.get("release_id_equal_expected") is not True:
        problems.append(f"the run's record: release id {run.get('release_image_id')} not release_31 as expected")
    if "3.1.0" not in str(run.get("r0vm_version")):
        problems.append(f"the run's record: r0vm {run.get('r0vm_version')!r}, not 3.1.0")
    if (run.get("lez_half") or {}).get("exit") != 0:
        problems.append("the run's record: the LEZ half did not exit 0")
    if MACHINE_RUN not in str(run.get("gpu")) or not str(run.get("gpu")).startswith("none") or run.get("nproc") != 20:
        problems.append(f"the run's record: gpu {run.get('gpu')!r}, nproc {run.get('nproc')}: not the CPU-only "
                        f"{MACHINE_RUN} README.md names")
    lines.append(f"{len(sealed)} of {len(releases)} releases' Groth16 seals verify here for release_31 ({rid[:10]}…) "
                 f"and their journals (verifier 3.1.0), {len(seen_journals)} distinct journals of chain {head['chain']}, "
                 f"vault {head['vault'][:10]}…; both receipts verified on the desktop; the vault half passed")

    # 5. The control receipts.
    controls = json.loads((rec / "controls.json").read_text(encoding="utf-8"))
    for c in controls:
        rel = str(c.get("path", ""))
        f = ctx.path(rel)
        if rel.startswith("/") or ".." in rel.split("/") or not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != c.get("sha256"):
            problems.append(f"controls.json: {c.get('path')} is not in the tree with sha256 {str(c.get('sha256'))[:12]}…")
    unrelated = sorted(((rproofs.get("shared_windows_lez_seals") or {}).get("unrelated_receipts") or {}))
    if unrelated != sorted(c.get("path", "").rsplit("/", 1)[-1] for c in controls):
        problems.append(f"results.json's unrelated receipts {unrelated} are not controls.json's")

    # 6. README.md states what the record gives.
    rel_w = [r["succinct"]["wall_s"] for r in releases if (r.get("succinct") or {}).get("wall_s")]
    rel_p = [r["p254_s"] for r in releases if r.get("p254_s")]
    g16 = [r["groth16_prover"]["seconds"] for r in releases if r.get("groth16_prover")]
    phrases = [MACHINE, f"**{len(txs)} of {2 * USERS}** private LEZ transactions", f"**{len(sealed)} of {USERS}** releases",
               f"checks 0-4: {sum(ok for _, ok, _ in rules)} of {len(rules)}"]
    for kind, (a, _, _) in times.items():
        phrases.append(f"{kind}s **{_fmt(min(a))}–{_fmt(max(a))} s**, median {_fmt(statistics.median(a))} s (sum {sum(a):,.0f} s)")
    if rel_w and rel_p:
        phrases += [_span(rel_w), _span(rel_p)]
    if g16:
        phrases.append(f"{min(g16)}–{max(g16)} s, median {statistics.median(g16):g} s")
    if gas:
        phrases.append(f"with the real verifier: {int(gas.group(1)):,}")
    for p in phrases:
        if p not in readme:
            problems.append(f"README.md does not state {p!r}")

    # 7. dev/: the same binary in dev mode, against the published dev-mode tables (check 5).
    if not (rec / "dev").is_dir():
        problems.append("dev/ is missing: the dev-mode run of the same binary README.md compares with")
    else:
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
