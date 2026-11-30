"""Offline re-check of the clients' v0.4.0 build record the host gate takes (deploy/testnet/v040-gates.py, HOST_RECORDS):
the record's own metadata, through the gate's own functions, without the binaries (they are not committed).

The gate is loaded from this repository's deploy/testnet/v040-gates.py, so its git reads (the build commit's source and
`git archive`) are this repository's objects; the record's files are read from the tree under check, so a tampered copy
is caught. A shallow clone without the build commit is refused, as the gate refuses it.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from .core import check, fail_if

GATES = "deploy/testnet/v040-gates.py"
RECORD = "cli/results/v040-box-builds-5"
_REPO = Path(__file__).resolve().parent.parent.parent
_SUMS_LINE = re.compile(r"([0-9a-f]{64})  \./(?:tools-v040/)?([A-Za-z0-9._-]+)")
_HASH_LINE = re.compile(r"[0-9A-Fa-f]{64}\s.*")
# The seven client tools the record builds (its build.sh stages them; the host gate takes five of them, the round
# trip the two seqnet ones) and their sha256s as the record was committed (30 November 2026, at 64a93fdc, with the
# relayer's fixes C-18 to C-22: all seven differ from v040-box-builds-4's), pinned here so that a coherent rewrite of the
# record's three lists is refused; a new build record needs its own pins.
PINNED = {
    "attest-monitor": "b495a45bb4dcb4192ff656b36d236411f7a0886149df49129ae3997d55b777b2",
    "ferrata": "da862b030f9dbc62c90b119fb5ba756cf0438b27dbc1f999f23e044ea915d2ee",
    "ferrata-gasdrop": "62e902b4522e68bdd0b7cded42a80cd415f0fdd724b0e62442f09d2c06004812",
    "ferrata-relayer": "b21ba0b7b6be9eed04fee84fa1435bac401400fbf1980fb89d90828e44cce082",
    "seqnet-chain": "644ec442fdbc0c465b40a91884c33bac7e884daa50f8d3eeea64c29942219b5b",
    "seqnet-fund": "c2c3ead85b2766e7ea31988b21a35383d4e6dd614298bf966cd7c2730c0cc9d4",
    "seqnet-txs": "f71346fa94afafb76545755759cf1babaf703a6be0f15ee0d3164964591f86c2",
}
TOOLS = tuple(PINNED)


def _gates():
    spec = importlib.util.spec_from_file_location("v040_gates_for_verify", _REPO / GATES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sums(text: str) -> tuple:
    """({tool: {sha256}}, [hash lines of another form]) of a record file."""
    out, odd = {}, []
    for line in text.splitlines():
        m = _SUMS_LINE.fullmatch(line.strip())
        if m:
            out.setdefault(m.group(2), set()).add(m.group(1))
        elif _HASH_LINE.fullmatch(line.strip()):
            odd.append(line.strip())
    return out, odd


@check(id="v040-client-build-record", family="record", mode="offline", needs=("python3", "git"), rows=(), evidence=(),
       title="The clients' v0.4.0 build record the host gate takes: its steps, its archive's commit, its script, C-8, "
             "the release-journal test and the relayer's C-18 to C-22 tests",
       what=f"{RECORD}/: logs/steps.txt (each build step exit 0, then ALL PASSED), logs/info.log's commit, archive digest "
            "and build.sh digest, the seven tools' sha256s (exactly attest-monitor, ferrata, ferrata-gasdrop, ferrata-relayer, "
            "the three seqnet tools) in SHA256SUMS, logs/stage.log and logs/info.log (one value each, the same in all three and "
            "equal to the values this check pins, no sha256 line of another form), the release-journal test and the relayer's C-18 to C-22 tests passing in its lib session, and that the gate's "
            "HOST_RECORDS names this record",
       against=f"{GATES}'s own predicates (build_steps_problem, build_archive_problem: this repository's `git archive` of "
               "the commit; build_script_problem: the committed build.sh; chain_pin_problem: internal review C-8 in that "
               "commit's source; release_journal_problem: the named test's literal assertion at that commit; relayer_fixes_problem: the "
               "tests internal review names for C-18 to C-22). The "
               "binaries are not committed, so their sha256s are not recomputed here; deploy/testnet/tests/test_v040_pins.py "
               "runs the same predicates on altered records",
       inputs=(GATES, f"{RECORD}/SHA256SUMS", f"{RECORD}/build.sh", f"{RECORD}/logs/info.log", f"{RECORD}/logs/steps.txt",
               f"{RECORD}/logs/stage.log", f"{RECORD}/logs/tests.log"))
def client_build_record(ctx):
    g = _gates()
    root = str(ctx.root)
    problems = []
    if g.FERRATA_BUILD_RECORD != f"{RECORD}/SHA256SUMS":
        problems.append(f"{GATES}: HOST_RECORDS names {g.FERRATA_BUILD_RECORD}, not {RECORD}/SHA256SUMS (this check's record)")
    for why in (g.build_steps_problem(root), g.build_archive_problem(root), g.build_script_problem(root),
                g.chain_pin_problem(root), g.relayer_fixes_problem(root)):
        if why:
            problems.append(why)
    (sums, odd_sums), (stage, odd_stage), (info, odd_info) = (
        _sums(ctx.path(f"{RECORD}/{rel}").read_text()) for rel in ("SHA256SUMS", "logs/stage.log", "logs/info.log"))
    tools = sorted(sums)
    if tools != sorted(TOOLS) or any(len(v) != 1 for v in sums.values()):
        problems.append(f"{RECORD}/SHA256SUMS: the tools {tools}, not the seven {list(TOOLS)} with one sha256 each")
    else:
        for tool, pinned in PINNED.items():
            if sums[tool] != {pinned}:
                problems.append(f"{RECORD}/SHA256SUMS: {tool} {next(iter(sums[tool]))}, not the {pinned} this check pins")
    for name, odd in (("SHA256SUMS", odd_sums), ("logs/stage.log", odd_stage), ("logs/info.log", odd_info)):
        if odd:
            problems.append(f"{RECORD}/{name}: a sha256 line of another form: {odd[0]!r}")
    for name, other in (("logs/stage.log", stage), ("logs/info.log", info)):
        if other != sums:
            problems.append(f"{RECORD}/{name}: its sha256s differ from SHA256SUMS'")
    ferrata = next(iter(sums.get("ferrata", set())), None)
    notes = []
    why = g.release_journal_problem(root, ferrata, notes) if ferrata else f"{RECORD}/SHA256SUMS lists no ferrata"
    if why:
        problems.append(why)
    fail_if(problems, "the clients' build record")
    commit = ctx.path(f"{RECORD}/logs/info.log").read_text().splitlines()[0].split()[1]
    return [f"{RECORD}: built at {commit[:8]}, every step exit 0 then ALL PASSED; `git archive {commit[:8]}` here has the "
            f"recorded digest; the committed build.sh is the one that ran; C-8 in that commit's ferrata; the release-"
            f"journal test and the relayer's C-18 to C-22 tests passed in the record's lib session ({'; '.join(notes)}); seven tools, one sha256 each, the same "
            "in SHA256SUMS, stage.log and info.log (the binaries are not committed: not recomputed)"]
