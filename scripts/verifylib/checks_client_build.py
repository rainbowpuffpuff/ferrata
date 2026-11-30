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
RECORD = "cli/results/v040-box-builds-4"
_REPO = Path(__file__).resolve().parent.parent.parent
_SUMS_LINE = re.compile(r"([0-9a-f]{64})  \./(?:tools-v040/)?([A-Za-z0-9._-]+)")
_HASH_LINE = re.compile(r"[0-9A-Fa-f]{64}\s.*")
# The seven client tools the record builds (its build.sh stages them; the host gate takes five of them, the round
# trip the two seqnet ones) and their sha256s as the record was committed (30 November 2026, three runs on the desktop
# giving the same seven; attest-monitor byte for byte build-3's), pinned here so that a coherent rewrite of the record's
# three lists is refused; a new build record needs its own pins.
PINNED = {
    "attest-monitor": "105baad74b3619f94a6b3b0712c60d519c11a135392ca247250ee3064a36374c",
    "ferrata": "f02ff6d66941dc7c16d271bbe31556a94161bd8d1f5109bc379081b94d47cecb",
    "ferrata-gasdrop": "1400c074795c9172e3a9a1ea30d908ca542f675153b1bfb8e6f1c64854b245dc",
    "ferrata-relayer": "dc327d2d8e5aa41352e84042075af8c091777c49791d8315828e062c06908e21",
    "seqnet-chain": "8cb38c6206f015f3647523aa2678ed76dfad23ce730f0a0e39a810fd556858bc",
    "seqnet-fund": "299b0d91ffdae96003ed111bacdb3bcd65c204f1c332d72a21d0e6c04159db98",
    "seqnet-txs": "16c82a995750bfc9afcb45efa45a20b833633e0d0c2f64ecf6256996b87595e9",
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
       title="The clients' v0.4.0 build record the host gate takes: its steps, its archive's commit, its script, C-8 and "
             "the release-journal test",
       what=f"{RECORD}/: logs/steps.txt (each build step exit 0, then ALL PASSED), logs/info.log's commit, archive digest "
            "and build.sh digest, the seven tools' sha256s (exactly attest-monitor, ferrata, ferrata-gasdrop, ferrata-relayer, "
            "the three seqnet tools) in SHA256SUMS, logs/stage.log and logs/info.log (one value each, the same in all three and "
            "equal to the values this check pins, no sha256 line of another form), the release-journal test passing in its lib session, and that the gate's HOST_RECORDS "
            "names this record",
       against=f"{GATES}'s own predicates (build_steps_problem, build_archive_problem: this repository's `git archive` of "
               "the commit; build_script_problem: the committed build.sh; chain_pin_problem: internal review C-8 in that "
               "commit's source; release_journal_problem: the named test's literal assertion at that commit). The "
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
                g.chain_pin_problem(root)):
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
            f"journal test passed in the record's lib session ({'; '.join(notes)}); seven tools, one sha256 each, the same "
            "in SHA256SUMS, stage.log and info.log (the binaries are not committed: not recomputed)"]
