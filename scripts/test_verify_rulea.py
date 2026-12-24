#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_rulea (offline, standard library only).

The check runs against the real repository, then against a minimal copy holding only its named inputs. Raw record values of
the two modules' run, the public run's seal, the run's README, EVIDENCE row 365 and RFP-022's row U.1 are altered one at a
time; every such copy must FAIL. What is altered is read from the records themselves, so a new run needs no new texts here.
Copies stay under .scratch/, never the system tempdir.

    python3 -I scripts/test_verify_rulea.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_rulea  # noqa: E402 - registers the check
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

CID = "rulea-by-modules"
SCRATCH = ROOT / ".scratch" / "verify-rulea-tests"
RUN, HERE, FIRST = checks_rulea.RUN, checks_rulea.HERE, checks_rulea.FIRST


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _other(value: str) -> str:
    """The same value with its last hex or decimal digit changed."""
    return value[:-1] + ("1" if value[-1] != "1" else "2")


def _seal_byte(rel: str) -> tuple[str, str]:
    """A call's data with one byte of its seal changed (the seal ends the data; its last 28 bytes are padding)."""
    text = _text(rel).strip()
    at = len(text) - 2 * 60
    return text, text[:at] + ("00" if text[at:at + 2] != "00" else "01") + text[at + 2:]


def _tampers() -> dict[str, tuple[str, str, str]]:
    facts = json.loads(_text(f"{RUN}/facts.json"))
    c, b = facts["candidate"], facts["finalisation"]
    made = {n: json.loads(_text(f"{RUN}/{n}-input.json")) for n in ("candidate", "finalize")}
    lines = {n: _text(f"{RUN}/relayer-{n}.jsonl").splitlines() for n in "AB"}
    done = {n: next(x for x in lines[n] if '"kind":"' + k + '"' in x and '"job-done"' in x) for n, k in (("A", "candidate"), ("B", "finalized"))}
    cand, seal = _seal_byte(f"{RUN}/candidate-calldata.hex")
    final = _text(f"{RUN}/finalize-calldata.hex").strip()
    view = _text(f"{RUN}/view-A.log").splitlines()
    new_seal = checks_rulea._call(Ctx(root=ROOT), f"{RUN}/finalize-calldata.hex", 1, 0)[1]
    public = _text(f"{FIRST}/final/seal.hex").strip()
    gas = f"{int(b['gasUsed']):,} gas"
    return {
        "a step that did not pass": (f"{RUN}/steps.tsv", _text(f"{RUN}/steps.tsv").splitlines()[3],
                                     _text(f"{RUN}/steps.tsv").splitlines()[3].replace("\tok\t", "\tFAILED\t", 1)),
        "the candidate's burns": (f"{RUN}/candidate-input.json", made["candidate"]["burnRoot"], _other(made["candidate"]["burnRoot"])),
        "the second input, another one": (f"{RUN}/finalize-input.json", made["finalize"]["inputSha256"], _other(made["finalize"]["inputSha256"])),
        "the collector's own account of it": (f"{RUN}/collector-B.json", made["finalize"]["inputSha256"], _other(made["finalize"]["inputSha256"])),
        "a round of the collector that failed": (f"{RUN}/collector-A.json", '"errors": 0', '"errors": 1'),
        "a proof the relayer was handed": (f"{RUN}/relayer-A.jsonl", done["A"], done["A"].replace('"proven":true', '"proven":false')),
        "another state finalised": (f"{RUN}/relayer-B.jsonl", done["B"], done["B"].replace(b["newState"], _other(b["newState"]))),
        "the candidate's seal": (f"{RUN}/candidate-calldata.hex", cand, seal),
        "the beacon of the finalisation": (f"{RUN}/finalize-calldata.hex", final[:10 + 64], final[:10 + 63] + ("0" if final[10 + 63] != "0" else "7")),
        "a reverted finalisation": (f"{RUN}/finalize-receipt.json", '"status":"0x1"', '"status":"0x0"'),
        "the gas of facts.json": (f"{RUN}/facts.json", f'"{c["gasUsed"]}"' if isinstance(c["gasUsed"], str) else f'"gasUsed": {c["gasUsed"]}',
                                  f'"{_other(c["gasUsed"])}"' if isinstance(c["gasUsed"], str) else f'"gasUsed": {c["gasUsed"] + 1}'),
        "what a release paid": (f"{RUN}/facts.json", f'"wei": "{facts["releases"][0]["wei"]}"\n    }},', '"wei": "1"\n    },'),
        "a request that sends": (f"{RUN}/view-A.log", view[1] + "\n", view[1] + "\n" + view[1][:10] + "lez sendTransaction: refused\n"),
        "the public run's own seal": (f"{FIRST}/final/seal.hex", public, "0x" * public.startswith("0x") + new_seal.hex()),
        "EVIDENCE row 365": ("docs/EVIDENCE.md", gas, f"{int(b['gasUsed']) + 1:,} gas"),
        "the run's README": (f"{HERE}/README.md", gas, f"{int(b['gasUsed']) + 1:,} gas"),
        "RFP-022 U.1": ("docs/requirements-status.md", "(row 365; ADR 0080)", "(ADR 0080)"),
        "RFP-022 U.1's list of rows": ("docs/requirements-status.md", "360, 364, 365; ", "360, 364; "),
    }


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1 or old == new:
        raise AssertionError(f"tamper target {path}: expected one {old[:80]!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class RuleaVerifyTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def _copy(self, destination: Path) -> Path:
        for rel in sorted(set(REGISTRY[CID].inputs)):
            source, target = ROOT / rel, destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target, dirs_exist_ok=True)
            else:
                shutil.copy2(source, target)
        return destination

    def test_01_pass_on_the_unaltered_repository(self):
        result = run_check(REGISTRY[CID], Ctx(root=ROOT))
        self.assertEqual(result.status, "PASS", result.lines)

    def test_02_pass_on_its_named_inputs_alone(self):
        with tempfile.TemporaryDirectory(prefix=CID + "-", dir=SCRATCH) as temporary:
            result = run_check(REGISTRY[CID], Ctx(root=self._copy(Path(temporary))))
            self.assertEqual(result.status, "PASS", result.lines)

    def test_03_every_tamper_fails(self):
        for what, (rel, old, new) in _tampers().items():
            with self.subTest(what=what), tempfile.TemporaryDirectory(prefix=CID + "-", dir=SCRATCH) as temporary:
                root = self._copy(Path(temporary))
                _replace(root / rel, old, new)
                result = run_check(REGISTRY[CID], Ctx(root=root))
                self.assertEqual(result.status, "FAIL", f"{what}: not detected: {result.lines}")


if __name__ == "__main__":
    unittest.main()
