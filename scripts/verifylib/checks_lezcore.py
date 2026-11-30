"""Offline re-checks of the lez_core records of 29 November 2026: Logos Core's LEZ module built with Nix at its pins on
a 20-core desktop (modules/results/lez-core-v04-2026-11-29/).

Every figure is re-derived from the record's own files (the build's step lines, its full Nix logs, the unit tests'
output) and then compared with what the README states; the README is never the source.
"""
from __future__ import annotations

import gzip
import re

from .core import check, fail_if

BUILD = "modules/results/lez-core-v04-2026-11-29"
STEPS = f"{BUILD}/build/steps.txt"
FAILURE = f"{BUILD}/build/attempt-1-failure.txt"
LOG_1 = f"{BUILD}/build/logs/attempt-1-lez_core-upstream.log.gz"
LOG_2 = f"{BUILD}/build/logs/attempt-2-lez_core-upstream.log.gz"
LOG_2P = f"{BUILD}/build/logs/attempt-2-lez_core-patched.log.gz"
TESTS_UP = f"{BUILD}/build/lez_core-unit-tests-upstream.txt"
TESTS_PATCHED = f"{BUILD}/build/lez_core-unit-tests-patched.txt"
TESTS_CLOSE = f"{BUILD}/build/lez_core-unit-tests-patched-close.txt"
TESTS_MUTATED = f"{BUILD}/build/lez_core-unit-tests-close-mutated.txt"
HASHES = f"{BUILD}/build/lgx-and-logosctl.txt"
ZKR = f"{BUILD}/build/risc0-zkr.txt"
HARNESS = "e2e/seqnet/run.sh"
ZKR_SHA256 = "744b999f0a35b3c86753311c7efb2a0054be21727095cf105af6ee7d3f4d8849"


def _text(ctx, rel: str) -> str:
    return ctx.path(rel).read_text(encoding="utf-8")


def _gz_lines(ctx, rel: str) -> list:
    # Split on "\n" only, as grep numbers lines: the logs hold curl's carriage returns.
    return gzip.decompress(ctx.path(rel).read_bytes()).decode("utf-8", "replace").split("\n")


def _steps(text: str) -> dict:
    """{(attempt, step): (result, seconds)} from build-lezcore's own step lines, prefixed with their attempt."""
    out = {}
    for m in re.finditer(r"(?m)^attempt (\d) \[[0-9:]+\] ([a-z0-9_-]+): (ok|FAILED) \((\d+) s\)$", text):
        out[(int(m.group(1)), m.group(2))] = (m.group(3), int(m.group(4)))
    return out


def _built(ctx) -> dict:
    """The build record's packages by name: `lgx-…` as built (the first entry of a name), and the module by the commit
    a line names it at (`module@<commit>`)."""
    out = {}
    for h, path, rest in re.findall(r"(?m)^([0-9a-f]{64})  (\S+)(.*)$", _text(ctx, HASHES)):
        name = path.split("/")[0]
        out.setdefault(name, h)
        m = re.match(r" \(at ([0-9a-f]{8}):", rest)
        if m:
            out[f"module@{m.group(1)}"] = h
    return out


FINAL_MODULE = "21f9edbd"   # the module's commit the cited U.9 and U.1 runs installed


def _tests(text: str):
    passed = len(re.findall(r"(?m)^logos-lez_core-tests>\s+PASS\s", text))
    failed = len(re.findall(r"(?m)^logos-lez_core-tests>\s+FAIL\s", text))
    m = re.search(r"Results: (\d+) passed", text)
    return passed, failed, int(m.group(1)) if m else None


@check(id="lezcore-build-1129", family="record", mode="offline", rows=(), evidence=(319,),
       title="lez_core built with Nix at its pins on a desktop (29 Nov 2026): the dead recursion-circuit URL, then the build",
       what=f"{BUILD}/README.md: attempt 1's lez_core failed on HTTP 403 for the recursion circuit zip {ZKR_SHA256[:8]}..., "
            "the unit tests passed 60 and 64; attempt 2, with that zip from RISC Zero's repository, built lez_core as "
            "merged and patched; the packages' hashes; the harness's pinned hash and URL",
       against=f"the build's step lines ({STEPS}), the full Nix logs of both attempts (build/logs/*.gz), the unit tests' "
               f"output, {HASHES}, and {HARNESS}'s ZKR_SHA256 (a log record: the build is not repeated offline)",
       inputs=(f"{BUILD}/README.md", STEPS, FAILURE, LOG_1, LOG_2, LOG_2P, TESTS_UP, TESTS_PATCHED, TESTS_CLOSE, TESTS_MUTATED,
               HASHES, ZKR, HARNESS))
def lezcore_build(ctx):
    problems = []
    readme = " ".join(_text(ctx, f"{BUILD}/README.md").split())
    steps = _steps(_text(ctx, STEPS))
    want = {(1, "lez_core-upstream"): "FAILED", (1, "lez_core-patched"): "FAILED", (1, "lez_core-tests-upstream"): "ok",
            (1, "lez_core-tests-patched"): "ok", (1, "check"): "ok", (2, "risc0-zkr"): "ok",
            (2, "lez_core-upstream"): "ok", (2, "lez_core-patched"): "ok", (2, "check"): "ok"}
    for key, result in want.items():
        got = steps.get(key)
        if got is None or got[0] != result:
            problems.append(f"{STEPS}: attempt {key[0]} {key[1]}: {got[0] if got else 'absent'}, the README's {result}")
    for key, label in (((1, "lez_core-upstream"), "failed"), ((2, "lez_core-upstream"), "ok"),
                       ((2, "lez_core-patched"), "ok"), ((1, "lez_core-tests-upstream"), "60 passed")):
        if key in steps and f"| {steps[key][1]} |" not in readme:
            problems.append(f"{BUILD}/README.md: does not state {key[1]}'s {steps[key][1]} s (attempt {key[0]})")
    # Attempt 1: the failure is the recursion zip's download, answered 403, and nothing else failed before it.
    log1 = _gz_lines(ctx, LOG_1)
    forbidden = [i + 1 for i, ln in enumerate(log1) if f"{ZKR_SHA256}.zip> curl: (22) The requested URL returned error: 403" in ln]
    if len(forbidden) < 4:
        problems.append(f"{LOG_1}: {len(forbidden)} 403 answers for {ZKR_SHA256[:8]}....zip, not the four tries")
    if not any(f"cannot download {ZKR_SHA256}.zip from any mirror" in ln for ln in log1):
        problems.append(f"{LOG_1}: no 'cannot download ... from any mirror' for the recursion zip")
    first_error = next((ln for ln in log1 if ln.startswith("error: Cannot build")), "")
    if ZKR_SHA256 not in first_error:
        problems.append(f"{LOG_1}: the first failed derivation is not the recursion zip: {first_error[:160]!r}")
    if not any("logos-execution-zone-core-ffi" in ln and "Cannot build" in ln for ln in log1):
        problems.append(f"{LOG_1}: core_ffi is not among the derivations that could not be built")
    # The excerpt's numbered lines are the full log's lines.
    for ln in _text(ctx, FAILURE).splitlines():
        m = re.match(r"^(\d+):(.*)$", ln)
        if m and (int(m.group(1)) > len(log1) or log1[int(m.group(1)) - 1][:len(m.group(2))] != m.group(2)):
            problems.append(f"{FAILURE}: line {m.group(1)} is not the full log's")
    # Attempt 2: core_ffi compiled and the package made, no failed derivation.
    log2 = _gz_lines(ctx, LOG_2)
    compiled = sum(1 for ln in log2 if re.search(r"^\S+>\s+Compiling \S+ v", ln))
    if any(ln.startswith("error:") for ln in log2):
        problems.append(f"{LOG_2}: an error line")
    if not any(re.match(r"^logos-execution-zone-core-ffi>\s+Finished `release` profile", ln) for ln in log2):
        problems.append(f"{LOG_2}: core_ffi's cargo build does not finish")
    if not any("Done: logos-lez_core-module-lib.lgx" in ln for ln in log2):
        problems.append(f"{LOG_2}: the package is not made")
    if f"{compiled:,} crates compiled" not in readme:
        problems.append(f"{BUILD}/README.md: does not state the {compiled:,} crates attempt 2 compiled")
    if not any("Done: logos-lez_core-module-lib.lgx" in ln for ln in _gz_lines(ctx, LOG_2P)):
        problems.append(f"{LOG_2P}: the patched package is not made")
    # The unit tests.
    for rel, n in ((TESTS_UP, 60), (TESTS_PATCHED, 64)):
        passed, failed, stated = _tests(_text(ctx, rel))
        if (passed, failed, stated) != (n, 0, n):
            problems.append(f"{rel}: {passed} PASS, {failed} FAIL, Results {stated}; the README's {n} passed")
        if f"**{n} passed**" not in readme:
            problems.append(f"{BUILD}/README.md: does not state {n} passed")
    # Attempt 4: with the close patch, 66 tests pass; with close leaving the handle set, exactly its new test fails.
    passed, failed, stated = _tests(_text(ctx, TESTS_CLOSE))
    if (passed, failed, stated) != (66, 0, 66) or "**66 passed**" not in readme:
        problems.append(f"{TESTS_CLOSE}: {passed} PASS, {failed} FAIL, Results {stated}; the README's 66 passed")
    mutated = _text(ctx, TESTS_MUTATED)
    if not re.search(r"Results: 65 passed, 1 failed", mutated) or not re.search(
            r"(?m)^logos-lez_core-tests>\s+FAIL\s+open_refuses_while_a_wallet_is_open_and_close_lets_it_open_again\s", mutated):
        problems.append(f"{TESTS_MUTATED}: not 65 passed and the close test failed")
    if (4, "lez_core-patched") not in steps or steps[(4, "lez_core-patched")][0] != "ok":
        problems.append(f"{STEPS}: attempt 4's lez_core with both patches did not build")
    # The packages' hashes, stated in the README as recorded.
    hashes = dict((p.split("/")[0], h) for h, p in re.findall(r"(?m)^([0-9a-f]{64})  (\S+)$", _text(ctx, HASHES)))
    for name in ("lgx-lez_core-upstream", "lgx-lez_core-patched", "lgx-lez_core-patched-close", "lgx-ferrata_bridge_module"):
        if name not in hashes:
            problems.append(f"{HASHES}: no {name}")
        elif f"`{hashes[name]}`" not in readme:
            problems.append(f"{BUILD}/README.md: does not state {name}'s sha256 {hashes[name][:12]}...")
    # The harness pins the same hash the record names, and the URL it records.
    harness = _text(ctx, HARNESS)
    m = re.search(r"(?m)^ZKR_SHA256=([0-9a-f]{64})$", harness)
    url = re.search(r"(?m)^ZKR_URL=(\S+)$", harness)
    zkr = _text(ctx, ZKR)
    if not m or m.group(1) != ZKR_SHA256:
        problems.append(f"{HARNESS}: ZKR_SHA256 is not {ZKR_SHA256[:12]}...")
    if not url or url.group(1) not in zkr:
        problems.append(f"{ZKR}: does not name {HARNESS}'s ZKR_URL")
    if f"sha256 {ZKR_SHA256}" not in zkr:
        problems.append(f"{ZKR}: does not record the zip's sha256")
    fail_if(problems, "lez_core's build record")
    return [f"attempt 1: lez_core failed after {len(forbidden)} answers 403 for {ZKR_SHA256[:8]}....zip (first failed "
            f"derivation: the zip; core_ffi among those not built), unit tests 60 and 64 passed; attempt 2: lez_core as "
            f"merged ({steps[(2, 'lez_core-upstream')][1]} s, {compiled:,} crates compiled) and patched built; the "
            f"packages' sha256 as the README states; {HARNESS} pins the same hash (a log record: not rebuilt offline)"]


U9 = "e2e/runs/endpoints-lezcore-5"
BUNDLE_SHA256 = "0013bab125141c9daf2bb2e18c857e160e2235adc1e75c4f3ec34beda0593e67"   # crown-live-3 (e2e/seqnet/run.sh)
IMAGE_IDS = "docs/image-ids.md"
R7 = "e2e/runs/seqnet-lezkill-1"
CLOSE_PATCH = "modules/patches/lez_core-cc73ebf-close.patch"


def _jsonl(ctx, rel: str) -> list:
    import json
    return [json.loads(ln) for ln in _text(ctx, rel).splitlines() if ln.strip()]


def _checks(ctx, rel: str):
    lines = [ln for ln in _text(ctx, rel).splitlines() if ln.strip()]
    return [ln for ln in lines if ln.startswith("PASS ")], [ln for ln in lines if not ln.startswith("PASS ")]


@check(id="lezcore-u9-scenario-z", family="record", mode="offline", rows=("RFP-022 U.9",), evidence=(320,),
       title="U.9 live: the view switches the LEZ sequencer through Logos Core's lez_core (scenario Z, endpoints-lezcore-5)",
       what=f"{U9}/README.md: the view's Qt Quick Test 4 of 4 run with test_3_lezcore, scenario Z 13 of 13, three switches "
            "of lez_core's wallet each saving, closing and opening it again on the copy naming the new sequencer and reading "
            "a block through it, every registry read through lez_core equal; the lez_core package the build record made",
       against=f"{U9}/qmltest.txt (QtTest's own output), lezcore/checks.txt, lezcore/calls.jsonl (every module call and "
               f"its reply), lezcore/lez-report.json (the module's own log of lez_core's calls), lezcore/lez_core-lgx-sha256.txt "
               f"and {BUILD}/build/lgx-and-logosctl.txt (a run record: the run is not repeated offline)",
       inputs=(f"{U9}/README.md", f"{U9}/qmltest.txt", f"{U9}/lezcore/checks.txt", f"{U9}/lezcore/calls.jsonl",
               f"{U9}/lezcore/lez-report.json", f"{U9}/lezcore/lez_core-lgx-sha256.txt", f"{U9}/operator-steps.json",
               f"{U9}/artefacts-sha256.txt", HASHES, CLOSE_PATCH, IMAGE_IDS))
def lezcore_u9(ctx):
    import json
    problems = []
    readme = " ".join(_text(ctx, f"{U9}/README.md").split())
    qml = _text(ctx, f"{U9}/qmltest.txt")
    for name in ("test_1_local", "test_3_lezcore"):
        if not re.search(rf"(?m)^PASS\s+: \S+::{name}\(\)$", qml):
            problems.append(f"{U9}/qmltest.txt: {name} did not pass")
    totals = re.search(r"(?m)^Totals: (\d+) passed, (\d+) failed, (\d+) skipped", qml)
    if not totals or totals.group(2) != "0":
        problems.append(f"{U9}/qmltest.txt: no Totals with 0 failed")
    elif f"{totals.group(1)} of {totals.group(1)} run" not in readme:
        problems.append(f"{U9}/README.md: does not state the view's {totals.group(1)} of {totals.group(1)} run")
    passed, other = _checks(ctx, f"{U9}/lezcore/checks.txt")
    if other or len(passed) != 13:
        problems.append(f"{U9}/lezcore/checks.txt: {len(passed)} PASS and {len(other)} other lines, not 13 PASS")
    if "13 of 13" not in readme:
        problems.append(f"{U9}/README.md: does not state scenario Z's 13 of 13")
    # The switches, from the module's own record of lez_core's calls: each from an open wallet saved, closed, reopened.
    report = json.loads(_text(ctx, f"{U9}/lezcore/lez-report.json"))["result"]
    switches = [e for e in report.get("log", []) if e.get("kind") == "switch"]
    ok = [e for e in switches if isinstance(e.get("read"), dict)]
    if len(ok) != 3 or len(switches) != 3:
        problems.append(f"{U9}/lezcore/lez-report.json: {len(switches)} switches, {len(ok)} taken; not three taken")
    for e in ok:
        calls = e["read"].get("calls", [])
        names = [c.get("method") for c in calls]
        replies = [str(c.get("reply", "")).strip() for c in calls]
        want = ["get_sequencer_addr", "save", "close", "open", "get_sequencer_addr", "get_current_block_height"]
        to = str(e.get("to", "")).rstrip("/")
        if names != want or not replies[0] or replies[1:4] != ["0", "0", "0"] or replies[4].rstrip("/") != to \
                or not replies[5].isdigit() or int(replies[5]) <= 0:
            problems.append(f"{U9}/lezcore/lez-report.json: the switch to {to}: {list(zip(names, replies))}, not an open wallet "
                            "saved (0), closed (0), opened (0), naming the new sequencer and reading a block")
        if str(e["read"].get("sequencer", "")).rstrip("/") != to or int(e["read"].get("head", 0)) <= 0:
            problems.append(f"{U9}/lezcore/lez-report.json: the switch to {to} does not name it or read a block")
    reads, equal = report.get("reads"), report.get("reads_equal")
    if not isinstance(reads, int) or reads <= 0 or equal != reads or report.get("reads_failed") != 0:
        problems.append(f"{U9}/lezcore/lez-report.json: reads {reads}, equal {equal}, failed {report.get('reads_failed')}")
    elif f"{reads} reads, {equal} equal" not in readme:
        problems.append(f"{U9}/README.md: does not state lez_core's {reads} reads, {equal} equal")
    # Every registry reply of the scenario says its LEZ states were read through lez_core and all were equal.
    regs = [c for c in _jsonl(ctx, f"{U9}/lezcore/calls.jsonl") if c.get("method") == "registry"]
    vias = [((c.get("reply") or {}).get("result") or {}).get("tokens", [{}])[0].get("lez_read_via", {}) for c in regs]
    if len(regs) != 4 or any(v.get("via") != "lez_core" or v.get("reads", 0) == 0 or v.get("equal") != v.get("reads") for v in vias):
        problems.append(f"{U9}/lezcore/calls.jsonl: registry reads through lez_core {vias}")
    # The lez_core package is the build record's, with both patches; the operator's steps applied.
    lgx = re.findall(r"(?m)^([0-9a-f]{64}) ", _text(ctx, f"{U9}/lezcore/lez_core-lgx-sha256.txt"))
    close_lgx = re.search(r"(?m)^([0-9a-f]{64})  lgx-lez_core-patched-close/", _text(ctx, HASHES))
    if not lgx or not close_lgx or lgx[0] != close_lgx.group(1):
        problems.append(f"{U9}: the lez_core package installed is not the build record's with both patches")
    steps = json.loads(_text(ctx, f"{U9}/operator-steps.json"))
    if [s[1] for s in steps] != ["applied", "applied", "applied"] or not all(
            s[0].startswith(w) for s, w in zip(steps, ("bridge Init", "bridge Register ETH", "bridge ImportRoot"))):
        problems.append(f"{U9}/operator-steps.json: Init, Register ETH and ImportRoot not all applied, in that order")
    # Provenance, hashed by the run when it started: the view's runner, the packages, the services, the zone's bundle
    # and program, lez_core's package; the bundle and program the ones the repository names.
    arts = dict((p, h) for h, p in re.findall(r"(?m)^([0-9a-f]{64})  (.+)$", _text(ctx, f"{U9}/artefacts-sha256.txt")))
    for name in ("bin/ferrata_miniapp_logos", "bin/seqnet-chain", "bin/crown-driver", "bundle bundle-crown-live-3.tar.zst",
                 "program/ferrata_bridge.bin (U9_BRIDGE_BIN)"):
        if name not in arts:
            problems.append(f"{U9}/artefacts-sha256.txt: no hash of {name}")
    if not any(p.startswith("stack/lgx-eth_rpc_module/") for p in arts) or not any(p.startswith("logos/lgx-ferrata_bridge_module/") for p in arts):
        problems.append(f"{U9}/artefacts-sha256.txt: no hash of eth_rpc_module's or the module's package")
    if arts.get("bundle bundle-crown-live-3.tar.zst") != BUNDLE_SHA256:
        problems.append(f"{U9}/artefacts-sha256.txt: the bundle is not crown-live-3's ({BUNDLE_SHA256[:12]}...)")
    program = arts.get("program/ferrata_bridge.bin (U9_BRIDGE_BIN)")
    if not program or program not in _text(ctx, IMAGE_IDS):
        problems.append(f"{U9}/artefacts-sha256.txt: the bridge program's sha256 is not one docs/image-ids.md records")
    if not close_lgx or arts.get("lez_core/logos-lez_core-module-lib.lgx") != close_lgx.group(1):
        problems.append(f"{U9}/artefacts-sha256.txt: lez_core's package is not the build record's with both patches")
    module = [h for p, h in arts.items() if p.startswith("logos/lgx-ferrata_bridge_module/")]
    if module != [_built(ctx).get(f"module@{FINAL_MODULE}")]:
        problems.append(f"{U9}/artefacts-sha256.txt: the module installed is not the build record's at {FINAL_MODULE}")
    if "int64_t close();" not in _text(ctx, CLOSE_PATCH):
        problems.append(f"{CLOSE_PATCH}: no close() in lez_core's interface")
    fail_if(problems, "U.9's scenario Z record")
    return [f"the view's Qt Quick Test {totals.group(1)} passed, 0 failed (test_3_lezcore among them); scenario Z 13 of 13; "
            f"three switches of lez_core's wallet, each save, close, open and a block read; {len(regs)} registry replies "
            f"read through lez_core, all equal; the lez_core package {lgx[0][:12]}... = the build record's with both patches"]


@check(id="lezcore-r7-kill", family="record", mode="offline", rows=("RFP-022 R.7",), evidence=(321,),
       title="R.7: the module and lez_core killed between a private claim's proof and its sending (seqnet-lezkill-1)",
       what=f"{R7}/README.md: the claim's proven sendTransaction trapped and never forwarded, the two module hosts killed "
            "(the module first), no private transaction and no bridge Issue on LEZ until the claim was made again, then "
            "one private claim with Read,Issue, the burn, and one Release of 0.001 ETH paying 997000000000000 wei",
       against=f"{R7}/lezkill/holdproxy.jsonl (the proxy's own log), kills.log, the chain readings chain-*.json "
               "(the sequencer's blocks and anvil, read beside the module), lez/transactions.tsv, lezkill/calls.jsonl and "
               "checks.txt; the two packages it names (lezkill/lgx-sha256.txt) against the build record's first-patch "
               f"lez_core and the module built with it ({HASHES}) (a run record: the run is not repeated offline; "
               "dev-mode proofs)",
       inputs=(f"{R7}/README.md", f"{R7}/lezkill/checks.txt", f"{R7}/lezkill/holdproxy.jsonl", f"{R7}/lezkill/kills.log",
               f"{R7}/lezkill/chain-before.json", f"{R7}/lezkill/chain-after-kill.json", f"{R7}/lezkill/chain-after-claim.json",
               f"{R7}/lezkill/chain-end.json", f"{R7}/lezkill/calls.jsonl", f"{R7}/lez/transactions.tsv",
               f"{R7}/lezkill/lgx-sha256.txt", HASHES))
def lezcore_r7(ctx):
    import json
    problems = []
    readme = " ".join(_text(ctx, f"{R7}/README.md").split())
    passed, other = _checks(ctx, f"{R7}/lezkill/checks.txt")
    if other or len(passed) != 18:
        problems.append(f"{R7}/lezkill/checks.txt: {len(passed)} PASS and {len(other)} other lines, not 18 PASS")
    if "18 passed, 0 failed" not in readme:
        problems.append(f"{R7}/README.md: does not state 18 passed, 0 failed")
    # The proxy: the claim's send trapped, its client gone, nothing forwarded until after; then the claim and the burn.
    sends = [e for e in _jsonl(ctx, f"{R7}/lezkill/holdproxy.jsonl") if e.get("method") == "sendTransaction"]
    actions = [e.get("action") for e in sends]
    if actions[:2] != ["trapped (not forwarded)", "trapped request's client gone"] or actions[2:] != ["forwarded", "forwarded"]:
        problems.append(f"{R7}/lezkill/holdproxy.jsonl: sendTransaction actions {actions}")
    kills = [ln.split("\t")[0] for ln in _text(ctx, f"{R7}/lezkill/kills.log").splitlines() if ln.strip()]
    if kills != ["ferrata_bridge_module", "lez_core"]:
        problems.append(f"{R7}/lezkill/kills.log: killed {kills}, not the module then lez_core")
    chain = {k: json.loads(_text(ctx, f"{R7}/lezkill/chain-{k}.json")) for k in ("before", "after-kill", "after-claim", "end")}
    priv = {k: [t for t in v["lez"]["txs"] if t.get("kind") == "private"] for k, v in chain.items()}
    if len(priv["after-kill"]) != len(priv["before"]) or any("Issue" in (t.get("visible") or "") for t in chain["after-kill"]["lez"]["txs"]):
        problems.append(f"{R7}: a private transaction or a bridge Issue applied between the kill and the claim made again")
    if chain["after-kill"]["lez"]["head"] <= chain["before"]["lez"]["head"]:
        problems.append(f"{R7}: the zone made no block while the claim was held")
    old = {t["tx"] for t in priv["after-kill"]}
    new = [t for t in priv["after-claim"] if t["tx"] not in old]
    if len(new) != 1 or new[0].get("reverted") or new[0].get("visible") != "Read,Issue":
        problems.append(f"{R7}: the claim made again is not one private Read,Issue transaction: {new}")
    elif f"LEZ block {new[0]['block']}" not in readme:
        problems.append(f"{R7}/README.md: does not state the claim's LEZ block {new[0]['block']}")
    # The burn: exactly one new private transaction after the claim, not reverted, the bridge's Burn visible.
    claimed = {t["tx"] for t in priv["after-claim"]}
    burns = [t for t in priv["end"] if t["tx"] not in claimed]
    if len(burns) != 1 or burns[0].get("reverted") or burns[0].get("visible") != "Burn" \
            or not new or int(burns[0]["block"]) <= int(new[0]["block"]):
        problems.append(f"{R7}/lezkill/chain-end.json: not one private Burn after the claim: {burns}")
    elif f"LEZ block {burns[0]['block']}" not in readme:
        problems.append(f"{R7}/README.md: does not state the burn's LEZ block {burns[0]['block']}")
    # The transactions table holds that claim and the burn after it.
    tsv = [ln.split("\t") for ln in _text(ctx, f"{R7}/lez/transactions.tsv").splitlines()[1:] if ln.strip()]
    private_rows = [(int(r[0]), r[9]) for r in tsv if len(r) > 9 and r[5] == "private"]
    if new and (int(new[0]["block"]), "Read,Issue") not in private_rows or not any(v == "Burn" for _, v in private_rows):
        problems.append(f"{R7}/lez/transactions.tsv: private rows {private_rows}")
    # Ethereum: one Release to the fresh address of the whole denomination; what it holds.
    end = chain["end"]["eth"]
    fresh = (end.get("fresh") or {}).get("address", "").lower()[2:]
    rel = [l for l in end["logs"].get("Release", []) if l["topics"][2][-40:].lower() == fresh]
    amount = int(rel[0]["data"][2:66], 16) if len(rel) == 1 else None
    held = (end.get("fresh") or {}).get("balance_wei")
    if amount != 10**15 or held != "997000000000000":
        problems.append(f"{R7}/lezkill/chain-end.json: Release amount {amount}, the fresh address holds {held}")
    elif f"**{held} wei**" not in readme:
        problems.append(f"{R7}/README.md: does not state the {held} wei paid")
    # The calls: the first claim failed (its module killed), the one made again went through lez_core.
    claims = [c for c in _jsonl(ctx, f"{R7}/lezkill/calls.jsonl") if c.get("method") == "claim"]
    if len(claims) != 2 or claims[0]["reply"].get("ok") is not False or claims[1]["reply"].get("ok") is not True \
            or ((claims[1]["reply"].get("result") or {}).get("lez") or {}).get("via") != "lez_core":
        problems.append(f"{R7}/lezkill/calls.jsonl: the two claims' replies are not a failure, then lez_core's success")
    # The packages the run installed are the build record's first-patch lez_core and the module built beside it (the
    # first entries of their names there), not U.9's two-patch lez_core (lgx-lez_core-patched-close) or a later module.
    built = _built(ctx)
    want = {"lgx-ferrata_bridge_module": built.get("lgx-ferrata_bridge_module"),
            "lgx-lez_core-patched": built.get("lgx-lez_core-patched")}
    listed = re.findall(r"(?m)^([0-9a-f]{64})  (\S+)$", _text(ctx, f"{R7}/lezkill/lgx-sha256.txt"))
    installed = {path.split("/")[0]: h for h, path in listed}
    if None in want.values() or len(listed) != 2 or installed != want:
        problems.append(f"{R7}/lezkill/lgx-sha256.txt: the packages {installed} are not the build record's first-patch "
                        f"lez_core and module {want}")
    else:
        for name, h in want.items():
            if f"`{h[:8]}" not in readme:
                problems.append(f"{R7}/README.md: does not name {name}'s package {h[:8]}...")
    fail_if(problems, "R.7's kill record")
    return [f"18 of 18 checks; the claim's sendTransaction trapped then its client gone, nothing forwarded until the claim "
            f"made again and the burn; killed {kills}; no private transaction while held (heads "
            f"{chain['before']['lez']['head']}..{chain['after-kill']['lez']['head']}); the claim made again in LEZ block "
            f"{new[0]['block'] if new else '?'} (Read,Issue) through lez_core; one Release of {amount} wei, "
            f"{held} wei paid; lez_core {want['lgx-lez_core-patched'][:12]}... and the module "
            f"{want['lgx-ferrata_bridge_module'][:12]}..., the build record's (dev-mode proofs; a run record, not repeated "
            "offline)"]


U1 = "e2e/runs/seqnet-logoseth-6"
U1_DECISIONS = ("deposit", "deposit-unmined", "deposit-again", "release", "accept-admin", "admin-setcap", "admin-setcap-reverts",
                "admin-freeze", "admin-unfreeze", "admin-set-deposits-enabled-1", "admin-announce-fees-0", "admin-set-release-delay-0")


@check(id="lezcore-u1-logoseth", family="record", mode="offline", rows=("RFP-022 U.1",), evidence=(322,),
       title="U.1, the module at 21f9edbd: the mini-app's round trip and admin through Logos's send stack and lez_core (seqnet-logoseth-6)",
       what=f"{U1}/README.md: the view's Qt Quick Test 13 of 13; LEZ through lez_core (every read beside the chain service's, "
            "none failed; the private claim and burn its two sends, applied with Read,Issue and Burn); Ethereum through "
            "tx_sender_module: three deposits, the release, the vault's admin calls, one setTokenCap reverting on purpose; "
            "LEZ SetCap approved and applied, Sunset rejected; the packages the build record made",
       against=f"{U1}/miniapp/qmltest.txt (QtTest's own output), miniapp/lez-report.json, lez/transactions.tsv and "
               "eth/transactions.tsv (the chains' own transactions, read beside the module), approver/ (each decision), "
               f"miniapp/lgx-sha256.txt and {BUILD}/build/lgx-and-logosctl.txt (a run record, not repeated offline; dev mode)",
       inputs=(f"{U1}/README.md", f"{U1}/miniapp/qmltest.txt", f"{U1}/miniapp/lez-report.json", f"{U1}/lez/transactions.tsv",
               f"{U1}/eth/transactions.tsv", f"{U1}/approver/lez-setcap.decision.json", f"{U1}/approver/lez-sunset.decision.json",
               f"{U1}/miniapp/lgx-sha256.txt", f"{U1}/approver/prompts.jsonl", f"{U1}/run.log", HASHES)
       + tuple(f"{U1}/approver/{n}.decision.json" for n in U1_DECISIONS))
def lezcore_u1(ctx):
    import json
    problems = []
    readme = " ".join(_text(ctx, f"{U1}/README.md").split())
    qml = _text(ctx, f"{U1}/miniapp/qmltest.txt")
    totals = re.search(r"(?m)^Totals: (\d+) passed, (\d+) failed, (\d+) skipped", qml)
    for name in ("test_05_private_claim", "test_06_private_burn_on_defaults", "test_07_checkpoint_and_private_release",
                 "test_07b_vault_admin_through_the_send_stack", "test_07c_admin_lez_and_every_vault_setting"):
        if not re.search(rf"(?m)^PASS\s+: \S+::{name}\(\)$", qml):
            problems.append(f"{U1}/miniapp/qmltest.txt: {name} did not pass")
    if not totals or totals.group(2) != "0" or totals.group(3) != "0":
        problems.append(f"{U1}/miniapp/qmltest.txt: not every test passed")
    elif f"{totals.group(1)} of {totals.group(1)}" not in readme:
        problems.append(f"{U1}/README.md: does not state {totals.group(1)} of {totals.group(1)}")
    rep = json.loads(_text(ctx, f"{U1}/miniapp/lez-report.json"))
    rep = rep.get("result", rep)
    if rep.get("via") != "lez_core" or rep.get("reads_failed") != 0 or rep.get("sends") != 2 or rep.get("sends_sent") != 2 \
            or not rep.get("private_reads") or rep.get("private_reads") != rep.get("private_reads_equal"):
        problems.append(f"{U1}/miniapp/lez-report.json: not lez_core's reads none failed and its two sends sent: "
                        f"{ {k: rep.get(k) for k in ('via', 'reads_failed', 'sends', 'sends_sent', 'private_reads', 'private_reads_equal')} }")
    elif f"{rep.get('reads')} reads: {rep.get('reads_equal')} equal, {rep.get('reads_unanswered')} unanswered" not in readme \
            or f"0 failed; the private holding {rep.get('private_reads')} of {rep.get('private_reads')} equal" not in readme:
        problems.append(f"{U1}/README.md: does not state lez_core's {rep.get('reads')} reads: {rep.get('reads_equal')} equal, "
                        f"{rep.get('reads_unanswered')} unanswered, 0 failed, the private holding {rep.get('private_reads')} of "
                        f"{rep.get('private_reads')} equal")
    # Every read is equal or unanswered, as the totals and each logged read say: none answered with another value, and
    # none unanswered where the chain service read a value (an account the zone does not hold: it read nothing either).
    # Each private read equal and each send sent, by the log as by the totals.
    log_ = [e for e in rep.get("log", []) if isinstance(e, dict)]
    reads_log = [e for e in log_ if e.get("kind") == "read"]
    answered = [e for e in reads_log if e.get("answered") is not False]
    held = [e for e in reads_log if e.get("answered") is False and (e.get("plain_bytes") != 0 or "bytes" in e)]
    privates = [e for e in log_ if e.get("kind") == "private"]
    sends = [e for e in log_ if e.get("kind") == "send"]
    if held:
        problems.append(f"{U1}/miniapp/lez-report.json: {len(held)} reads unanswered by lez_core where the chain service "
                        f"read a value")
    if len(privates) != rep.get("private_reads") or any(e.get("equal") is not True for e in privates):
        problems.append(f"{U1}/miniapp/lez-report.json: {len(privates)} private reads logged, "
                        f"{sum(e.get('equal') is not True for e in privates)} not equal (totals: {rep.get('private_reads')})")
    if len(sends) != rep.get("sends") or not all(isinstance(e.get("reply"), dict) and e["reply"].get("success") is True
                                                 for e in sends):
        problems.append(f"{U1}/miniapp/lez-report.json: {len(sends)} sends logged, not each sent (totals: {rep.get('sends')})")
    if not isinstance(rep.get("reads"), int) or rep.get("reads", 0) <= 0 \
            or rep.get("reads_equal", 0) + rep.get("reads_unanswered", -1) != rep.get("reads") \
            or len(reads_log) != rep.get("reads") or len(reads_log) - len(answered) != rep.get("reads_unanswered") \
            or any(e.get("equal") is not True for e in answered):
        problems.append(f"{U1}/miniapp/lez-report.json: not every read equal or unanswered: "
                        f"{ {k: rep.get(k) for k in ('reads', 'reads_equal', 'reads_unanswered')} }, {len(reads_log)} logged, "
                        f"{sum(e.get('equal') is not True for e in answered)} answered and not equal")
    lez = [ln.split("\t") for ln in _text(ctx, f"{U1}/lez/transactions.tsv").splitlines()[1:] if ln.strip()]
    priv = [(r[0], r[6], r[9]) for r in lez if len(r) > 9 and r[5] == "private" and r[9] != "-"]
    if [v for _, rv, v in priv if rv == "false"] != ["Read,Issue", "Burn"]:
        problems.append(f"{U1}/lez/transactions.tsv: the private bridge transactions are {priv}, not a claim then a burn")
    eth = [ln.split("\t") for ln in _text(ctx, f"{U1}/eth/transactions.tsv").splitlines()[1:] if ln.strip()]
    calls = [(r[3].split(" ")[0] if " 0x" in r[3] else r[3], r[5], r[7]) for r in eth if len(r) > 7]
    def count(who, call, status="ok"):
        return sum(1 for w, c, s_ in calls if w.startswith(who) and c == call and s_ == status)
    want = [("user", "depositETH", "ok", 3), ("release", "release", "ok", 1), ("admin", "acceptAdmin", "ok", 1),
            ("admin", "setTokenCap", "ok", 1), ("admin", "setTokenCap", "REVERTED", 1), ("freeze", "setTokenDepositsFrozen", "ok", 2),
            ("admin", "setDepositsEnabled", "ok", 2), ("admin", "announceFees", "ok", 1), ("admin", "setReleaseDelay", "ok", 1)]
    for who, call, st, n in want:
        if count(who, call, st) != n:
            problems.append(f"{U1}/eth/transactions.tsv: {count(who, call, st)} {call} by {who} {st}, not {n}")
    if f"{len(eth)} Ethereum transactions" not in readme:
        problems.append(f"{U1}/README.md: does not state the {len(eth)} Ethereum transactions")
    setcap = json.loads(_text(ctx, f"{U1}/approver/lez-setcap.decision.json")).get("result") or {}
    sunset = json.loads(_text(ctx, f"{U1}/approver/lez-sunset.decision.json")).get("result") or {}
    if setcap.get("settled") is not True or setcap.get("reverted") is not False:
        problems.append(f"{U1}/approver/lez-setcap.decision.json: the approved SetCap is not settled")
    elif f"LEZ block {setcap.get('block')}" not in readme:
        problems.append(f"{U1}/README.md: does not state the SetCap's LEZ block")
    if sunset.get("state") != "rejected":
        problems.append(f"{U1}/approver/lez-sunset.decision.json: the Sunset was not rejected")
    lgx = {}
    for h, p in re.findall(r"(?m)^([0-9a-f]{64})  (\S+)$", _text(ctx, f"{U1}/miniapp/lgx-sha256.txt")):
        m = re.search(r"(lgx-[a-z_-]+)/", p)
        if m:
            lgx[m.group(1)] = h
    built = _built(ctx)
    for name, want_h in (("lgx-ferrata_bridge_module", built.get(f"module@{FINAL_MODULE}")),
                         ("lgx-lez_core-patched", built.get("lgx-lez_core-patched-close"))):
        if not want_h or lgx.get(name) != want_h:
            problems.append(f"{U1}/miniapp/lgx-sha256.txt: {name} is not the build record's package (the module at "
                            f"{FINAL_MODULE}, lez_core with both patches)")
    # Every Ethereum send asked through tx_sender_module by the module and approved once at evm_signer_cli.
    prompts = {}
    for ln in _text(ctx, f"{U1}/approver/prompts.jsonl").splitlines():
        d = json.loads(ln) if ln.strip() else {}
        a = d.get("data") if isinstance(d.get("data"), dict) else {}
        if a.get("arg0"):
            t = a.get("arg1", "")
            prompts[a["arg0"]] = "Requested by: tx_sender_module" in t and "[asked by ferrata_bridge_module]" in t
    module_sends = sum(n for _, _, _, n in want)
    if sum(prompts.values()) != module_sends or not all(prompts.values()):
        problems.append(f"{U1}/approver/prompts.jsonl: {sum(prompts.values())} of {len(prompts)} signing requests from "
                        f"tx_sender_module asked by the module, not the {module_sends} sends")
    # The approver's own log: one approval per send, each of a request the module asked (12 decision files: the
    # delisting's was replaced by the listing's, both named admin-set-deposits-enabled-1).
    approvals = re.findall(r"(?m)approver: approve \S+ \(handle (\S+), requested by tx_sender_module\)$",
                           _text(ctx, f"{U1}/run.log"))
    if len(approvals) != module_sends or len(set(approvals)) != len(approvals) or not all(prompts.get(h) for h in approvals):
        problems.append(f"{U1}/run.log: {len(approvals)} approvals ({len(set(approvals))} requests), not one for each "
                        f"of the {module_sends} sends the module asked")
    for name in U1_DECISIONS:
        d = json.loads(_text(ctx, f"{U1}/approver/{name}.decision.json"))
        r = json.loads(d.get("result") or "{}") if isinstance(d.get("result"), str) else {}
        if (d.get("method"), d.get("module"), d.get("status"), r.get("ok"), r.get("signed_count")) != ("approve", "evm_signer_cli", "ok", True, 1) \
                or not prompts.get(r.get("handle")):
            problems.append(f"{U1}/approver/{name}.decision.json: not one approval at evm_signer_cli of a request the module asked through tx_sender_module")
    fail_if(problems, "U.1's logoseth record")
    return [f"the view's Qt Quick Test {totals.group(1)} of {totals.group(1)}; lez_core {rep.get('reads')} reads "
            f"({rep.get('reads_equal')} equal, {rep.get('reads_unanswered')} unanswered, 0 failed), its two sends the claim (Read,Issue) and the burn; Ethereum: three "
            "deposits, the release and the admin calls through tx_sender_module, one setTokenCap reverting on purpose; "
            "LEZ SetCap applied, Sunset rejected; the module and lez_core the build record's packages (dev mode; a run "
            "record, not repeated offline)"]
