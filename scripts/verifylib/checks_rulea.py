"""RFP-022 U.1: rule (A)'s two checkpoints of the public testnet's first return trip, made again by two Logos modules
(ferrata_attestor_module's collector and ferrata_relayer_module's prover, in one headless Logos Core), rebuilt from the raw
records of one run and held to the public run's own files.

  e2e/runs/logoscore-rulea-1/run      the two modules' run on private copies of Sepolia (EVIDENCE row 365)
  e2e/runs/testnet041-return-1        the public run they repeat: its inputs' SHA-256, its journals, its releases

What is compared: the input each side built (the finalisation's byte for byte; the candidate's blocks, burns and signers, its
tip the newest block those signers support, where the public run's operator named the block of the last burn), each seal the
vault was sent with its journal (RISC Zero 3.1.0's verifying key, verifylib/groth16.py), the relayer's own lines, and the
figures of the texts.
"""
from __future__ import annotations

import hashlib
import re

from . import groth16
from .checks_basecamp041 import EVIDENCE_DOC, STATUS_DOC, _Told
from .checks_gasdrop import _json, _lines, _read, _row
from .core import check, fail_if

RUN, HERE = "e2e/runs/logoscore-rulea-1/run", "e2e/runs/logoscore-rulea-1"
FIRST = "e2e/runs/testnet041-return-1/proofs"
IMAGE = "250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f"  # checkpoint_lez040, docs/image-ids.md
STEPS = 9
WORDS = 13  # the vault's Checkpoint, a static tuple
# What an input shares with the public run's whatever its tip (run.sh compares the same).
SAME = ("blocks", "burnCount", "burnRoot", "configTipHash", "forkDigest", "journalN", "journalT", "keySetHash", "lezConfigId",
        "parentState", "prover", "support", "inputBytes", "native")
# What view.py may have answered: reads of the zone and of the channel, nothing that sends, nothing refused.
VIEW_LINE = re.compile(r"^\d\d:\d\d:\d\dZ (start 127\.0\.0\.1:\d+: .*|node (/chain/fork|/cryptarchia/info|/time/info|/channel/[0-9a-f]+): kept that day"
                       r"|node blocks_range \d+\.\.\d+: \d+ bytes from our node|lez getLastBlockId: \d+"
                       r"|lez getBlockRange \d+\.\.\d+: (\d+ blocks from the public RPC|from memory)"
                       r"|devnet zone\.applied: \d+ calls of the bridge, 0 refused, blocks \d+\.\.\d+)$")


def _call(ctx, rel: str, before: int, after: int) -> tuple[list[bytes], bytes]:
    """The words of a vault call's arguments and its seal (its last argument, `bytes`): `before` words ahead of the tuple
    (finalize's beacon), `after` words behind it (submitCandidate's prover)."""
    raw = bytes.fromhex(_read(ctx, rel).strip().removeprefix("0x"))[4:]
    words = [raw[i:i + 32] for i in range(0, 32 * (before + WORDS + after + 1), 32)]
    at = int.from_bytes(words[-1], "big")
    return words, raw[at + 32:at + 32 + int.from_bytes(raw[at:at + 32], "big")]


@check(id="rulea-by-modules", family="record", rows=("RFP-022 U.1",), evidence=(365,), mode="offline", tier="quick",
       title="Rule (A)'s two checkpoints of the public testnet made again by two Logos modules, with real proofs",
       what="one run's records: the collector's two inputs, the relayer's lines from the request to the vault's acceptance, the two "
            "seals the vault was sent, the two releases paid under the new checkpoint, and every request to the two public networks",
       against="the public run's inputs (the finalisation's SHA-256; the candidate's blocks, burns and signers), RISC Zero 3.1.0's "
               "verifying key, the public run's seals (which the new ones must differ from), EVIDENCE row 365, the run's README and "
               "RFP-022 row U.1",
       inputs=(f"{RUN}/", f"{HERE}/README.md", f"{FIRST}/cand/", f"{FIRST}/final/", f"{FIRST}/release/", EVIDENCE_DOC, STATUS_DOC))
def rulea_by_modules(ctx):
    told = _Told()
    steps = [line.split("\t") for line in _read(ctx, f"{RUN}/steps.tsv").splitlines()]
    told.same("the steps, all passed", [s[1] for s in steps], ["ok"] * STEPS)
    facts = _json(ctx, f"{RUN}/facts.json")
    out, figures = [], []
    for name, public, part, before, after, kind in (("A", "cand", "candidate", 0, 1, "candidate"), ("B", "final", "finalisation", 1, 0, "finalized")):
        theirs = _json(ctx, f"{FIRST}/{public}/checkpoint-a.json")
        status, ours = _json(ctx, f"{RUN}/collector-{name}.json"), facts[part]
        job, made = status["last_job"], _json(ctx, f"{RUN}/{'candidate' if name == 'A' else 'finalize'}-input.json")
        told.same(f"{name}: the collector's input", {k: made[k] for k in SAME}, {k: theirs[k] for k in SAME})
        told.same(f"{name}: its description", (made["inputSha256"], made["tipId"], made["newState"]), (job["inputSha256"], job["tipId"], job["newState"]))
        if name == "A":
            told.want(made["tipId"] >= theirs["tipId"] and made["echoNonce"] == theirs["echoNonce"], f"A: tip {made['tipId']}")
        else:
            told.same("B: the input and its journal, byte for byte", (made["inputSha256"], made["journal"]), (theirs["inputSha256"], theirs["journal"]))
        told.same(f"{name}: the collector's rounds", (status["built"], status["errors"]), (1, 0))
        # The relayer: it asked, was given the job, proved it itself and sent it.
        lines = _lines(ctx, f"{RUN}/relayer-{name}.jsonl")
        events = [e["event"] for e in lines]
        asked = "checkpoint-needed" if name == "A" else "finalization-needed"
        done = [e for e in lines if e["event"] == "job-done" and e["result"].get("kind") == kind]
        order = [events.index(e) if e in events else -1 for e in (asked, "checkpoint-proving", "job-done")]  # it asks every round
        # An attempt that r0vm ended with an error is a line of its own, and the relayer starts the proof again.
        again = [e["reason"] for e in lines if e["event"] == "job-deferred" and "the proof failed" in e["reason"]]
        told.want(len(done) == 1 and -1 not in order and order == sorted(order) and events.count("checkpoint-proving") == 1 + len(again)
                  and events[-1] == "stop" and "job-refused" not in events, f"{name}: the relayer's lines: {sorted(set(events))}")
        if again:
            told.stated(f"{HERE}/README.md", _read(ctx, f"{HERE}/README.md"), ["started it again by itself"])
        result = done[0]["result"] if done else {}
        told.same(f"{name}: what it proved", (done[0]["job"] if done else None, result.get("proven"), result.get("newState"), result.get("burnRoot")),
                  (job["job"], True, made["newState"], theirs["burnRoot"]))
        told.same(f"{name}: facts.json", (ours["newState"], ours["tx"], ours["gasUsed"], ours["input"]["inputSha256"]),
                  (result.get("newState"), result.get("tx"), result.get("gasUsed"), job["inputSha256"]))
        # The seal the vault was sent: of the public vault's program and this journal, and not the public run's.
        stem = "candidate" if name == "A" else "finalize"
        receipt = _json(ctx, f"{RUN}/{stem}-receipt.json")
        told.same(f"{name}: the transaction", (receipt["status"], receipt["transactionHash"], receipt["to"].lower()),
                  ("0x1", result.get("tx"), facts["vault"].lower()))
        words, seal = _call(ctx, f"{RUN}/{stem}-calldata.hex", before, after)
        told.same(f"{name}: the checkpoint sent", (words[before + 2].hex(), words[before + 3].hex(), words[before + 4].hex(), words[before + 8].hex()),
                  tuple(made[k].removeprefix("0x") for k in ("parentState", "newState", "burnRoot", "echoNonce")))
        if after:
            told.same(f"{name}: the prover it names", words[WORDS][12:].hex(), made["prover"].lower().removeprefix("0x"))
        journal = bytes.fromhex(made["journal"].removeprefix("0x"))
        good, release, why = groth16.verify_seal(seal, bytes.fromhex(IMAGE), hashlib.sha256(journal).digest())
        told.want(good and release == "3.1.0", f"{name}: the seal does not verify for its journal: {why or release}")
        told.want(seal.hex() != _read(ctx, f"{FIRST}/{public}/seal.hex").strip().removeprefix("0x"), f"{name}: the seal is the public run's own")
        # The two networks: read only.
        view = _read(ctx, f"{RUN}/view-{name}.log").splitlines()
        odd = [line for line in view if not VIEW_LINE.match(line)]
        told.want(view and not odd, f"{name}: view.py answered something else: {odd[:2]}")
        figures += [f"{ours['input']['inputBytes']:,} bytes", f"{round(ours['proveSecs']):,} s", f"{int(ours['gasUsed']):,} gas"]
        what = "the public run's blocks, burns and signers" if name == "A" else "the public run's, byte for byte"
        out.append(f"{part}: input {job['inputSha256'][:10]}… ({job['inputBytes']:,} bytes, tip {job['tipId']:,}): {what}; proof "
                   f"{round(ours['proveSecs']):,} s{f' after {len(again)} failed attempt' if again else ''}, seal verified, {len(view)} requests, all reads")
    told.same("the beacon the finalisation answers", int.from_bytes(_call(ctx, f"{RUN}/finalize-calldata.hex", 1, 0)[0][0], "big"),
              facts["finalisation"]["beaconIndex"])
    # The releases: the public run's two, paid what the public vault paid.
    paid = [e["result"] for e in _lines(ctx, f"{RUN}/relayer-B.jsonl") if e["event"] == "job-done" and e["result"].get("kind") == "release"]
    asked = [_json(ctx, f"{FIRST}/release/{b}.request.json") for b in ("b1", "b2")]
    told.same("the releases", sorted((r["nullifier"], r["recipient"].lower()) for r in paid), sorted((a["nullifier"], a["recipient"].lower()) for a in asked))
    told.same("what they paid", {r["recipient"].lower(): int(r["wei"]) for r in facts["releases"]},
              {a["recipient"].lower(): 10 ** 15 - int(a["relayFee"]) - 10 ** 12 for a in asked})
    figures += [f"{int(facts['releases'][0]['wei']):,} wei"]
    told.stated("EVIDENCE row 365", _row(ctx, EVIDENCE_DOC, "| 365 | "), figures)
    told.stated(f"{HERE}/README.md", _read(ctx, f"{HERE}/README.md"), figures)
    told.stated("RFP-022 U.1", _row(ctx, STATUS_DOC, "| U.1 | ", "RFP-022"), ["row 365", ", 365;"])
    fail_if(told.bad, "the two modules' run differs from the public run or from what is stated")
    return out + [f"both releases of that day paid under the new checkpoint: {figures[-1]} each"]
