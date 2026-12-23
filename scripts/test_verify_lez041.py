#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_lez041 (offline, standard library only).

`lez041-selector` passes on the repository and on a copy of just its declared inputs; each later case alters exactly one
value of such a copy and requires FAIL naming what differs. Copies stay under .scratch/verify-lez041-tests/.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lez041 as c41  # noqa: E402 - registers the checks
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lez041-tests"


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise AssertionError(f"tamper target {path}: no {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class SelectorTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-selector"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        for rel in sorted(set(self.check.inputs)):
            target = self.tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_on(self, root: Path):
        return run_check(self.check, Ctx(root=root))

    def assert_fails(self, *needles: str):
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        for n in needles:
            self.assertIn(n, text)

    def test_passes_on_the_tree_and_on_the_copy(self):
        self.assertEqual(self.run_on(ROOT).status, "PASS", self.run_on(ROOT).lines)
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_another_commit_in_the_selector(self):
        _replace(self.tmp / c41.SELECTOR, "v0.4.1) echo 3478211", "v0.4.1) echo 3478212")
        self.assert_fails("v0.4.1: selector commit 3478212")

    def test_another_commit_in_the_record(self):
        _replace(self.tmp / c41.TAG_RECORD, '"commit": "347821138182b9daf09b5a8472ef003d959f51b2"',
                 '"commit": "447821138182b9daf09b5a8472ef003d959f51b2"')
        self.assert_fails("record 447821138182")

    def test_v041_selects_v040s_feature(self):
        _replace(self.tmp / c41.SELECTOR, "v0.4.1) echo '\"lez-041\"' ;;", "v0.4.1) echo '\"lez-040\"' ;;")
        self.assert_fails("v0.4.1 does not select feature lez-041")

    def test_v041_left_out_of_v040s_generation(self):
        _replace(self.tmp / c41.SELECTOR, 'case "$1" in v0.4.0|v0.4.1) return 0', 'case "$1" in v0.4.0) return 0')
        self.assert_fails("is_040: v0.4.1 is not in v0.4.0's generation")

    def test_other_risc0_pins_recorded_for_v041(self):
        record = self.tmp / c41.TAG_RECORD
        text = record.read_text(encoding="utf-8")
        at = text.index('"v0.4.1": {')
        record.write_text(text[:at] + text[at:].replace('"risc0-zkvm": "3.1.0"', '"risc0-zkvm": "3.1.1"', 1),
                          encoding="utf-8")
        self.assert_fails("not all equal")

    def test_a_featured_manifest_without_lez041(self):
        _replace(self.tmp / "lez/harness/Cargo.toml", 'lez-041 = ["lez-040"]\n', 'lez-041 = []\n')
        self.assert_fails('lez/harness/Cargo.toml: no line lez-041 = ["lez-040"]')

    def test_a_driver_lockfile_left_on_rc2(self):
        patch = self.tmp / c41.LOCK_PATCH
        text = patch.read_text(encoding="utf-8")
        at = text.index("+++ b/live/driver/Cargo.lock")
        end = text.index("--- a/", at)
        section = text[at:end].replace("tag=0.4.0#445493b010c45601f4f38fb99e4b124f0668aa1c",
                                       "tag=0.4.0-rc.2#32eda982664b717d786d002bd301ee0dc7282454")
        patch.write_text(text[:at] + section + text[end:], encoding="utf-8")
        self.assert_fails("live/driver/Cargo.lock does not move to Logos Blockchain 0.4.0",
                          "live/driver/Cargo.lock still adds a Logos Blockchain 0.4.0-rc.2 source")

    def test_the_fetch_script_forgets_v041(self):
        _replace(self.tmp / c41.FETCH, "v0.4.1:347821138182b9daf09b5a8472ef003d959f51b2", "v0.4.1:0")
        self.assert_fails("does not fetch v0.4.1")

    def test_the_default_branch_selects_another_feature(self):
        # v0.4.0's selection would change with it: the check holds the default branch to lez-040
        _replace(self.tmp / c41.SELECTOR, '*) echo \'"lez-040"\' ;;', '*) echo \'"lez-041"\' ;;')
        self.assert_fails("the default branch is no longer lez-040")


class ImageIdsTamperTests(SelectorTamperTests):
    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-image-ids"]

    # The selector's cases do not apply to this check's inputs.
    test_another_commit_in_the_selector = test_another_commit_in_the_record = None
    test_v041_selects_v040s_feature = test_v041_left_out_of_v040s_generation = None
    test_other_risc0_pins_recorded_for_v041 = test_a_featured_manifest_without_lez041 = None
    test_a_driver_lockfile_left_on_rc2 = test_the_fetch_script_forgets_v041 = None
    test_the_default_branch_selects_another_feature = None

    def test_another_id_in_the_table(self):
        _replace(self.tmp / c41.IDS_V041, "0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c",
                 "0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3d")
        self.assert_fails("ferrata_bridge's id, binary sha256 or size differ", "BRIDGE_IMAGE_ID is not")

    def test_a_guest_over_the_loader_cap(self):
        _replace(self.tmp / c41.IDS_RECORD, "| 5 | 445,088 |", "| 9 | 445,088 |")
        self.assert_fails("ferrata_lez is over LEZ v0.4.1's loader caps")

    def test_the_crown_pin_left_on_v040(self):
        _replace(self.tmp / c41.CROWN, '#[cfg(feature = "lez-041")]\npub const BRIDGE_IMAGE_ID: &str = "b6cafbf7',
                 '#[cfg(feature = "lez-041")]\npub const BRIDGE_IMAGE_ID: &str = "7e39359d')
        self.assert_fails("BRIDGE_IMAGE_ID is not")

    def test_the_wallet_pin_left_on_v040(self):
        _replace(self.tmp / c41.WALLET, '#[cfg(feature = "lez-041")]\npub const F13_IMAGE_ID: [u8; 32] = hex32("b6cafbf7',
                 '#[cfg(feature = "lez-041")]\npub const F13_IMAGE_ID: [u8; 32] = hex32("7e39359d')
        self.assert_fails("the lez-041 F13_IMAGE_ID is not")

    def test_a_row_dropped_from_the_record(self):
        path = self.tmp / c41.IDS_RECORD
        path.write_text("\n".join(l for l in path.read_text().splitlines() if not l.startswith("| `scripted` |")) + "\n")
        self.assert_fails("no row for scripted")

    def test_the_bridge_id_set_to_v040s(self):
        # every table and the pin agree, but on the v0.4.0 id: only the "every id differs from its v0.4.0 build's"
        # half of the check catches that
        v041 = "b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c"
        v040 = "7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0"
        for rel, old, new in ((c41.IDS_V041, "0x" + v041, "0x" + v040), (c41.IDS_RECORD, "`0x" + v041 + "`", "`0x" + v040 + "`"),
                              (c41.CROWN, '"' + v041 + '"', '"' + v040 + '"')):
            _replace(self.tmp / rel, old, new)
        self.assert_fails("ferrata_bridge: the v0.4.1 id equals the v0.4.0 one")


def _row(root: Path, row_id: str, status: str | None = None, evidence: str | None = None) -> None:
    """Rewrite one catalogue row of the copy's docs/port-v0.4.1.md (its Status and Evidence cells, or drop it with
    status=None)."""
    path = root / c41.PORT_DOC
    lines = path.read_text(encoding="utf-8").splitlines()
    where = next((i for i, l in enumerate(lines) if l.startswith(f"| {row_id} |")), None)
    if where is None:
        raise AssertionError(f"no catalogue row {row_id}")
    if status is None and evidence is None:  # drop the row
        path.write_text("\n".join(l for i, l in enumerate(lines) if i != where) + "\n", encoding="utf-8")
        return
    header = next(h for h in reversed(lines[:where]) if h.startswith("| # |"))  # the row's own table's
    cells_of = lambda line: [cell.strip() for cell in line.strip().strip("|").split("|")]
    names = cells_of(header)
    cells = cells_of(lines[where])
    cells[names.index("Status")] = status if status is not None else cells[names.index("Status")]
    cells[names.index("Evidence")] = evidence if evidence is not None else cells[names.index("Evidence")]
    lines[where] = "| " + " | ".join(cells) + " |"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _with_counts_sentence(root, _sentence(_statuses(root)))


def _copy_into(root: Path, rel: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if (ROOT / rel).is_dir():
        shutil.copytree(ROOT / rel, target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    else:
        shutil.copy2(ROOT / rel, target)


def _statuses(root: Path) -> dict[str, int]:
    """How many catalogue rows of the copy's page carry each status (the cell before the last of each row)."""
    import collections
    rows = [l for l in (root / c41.PORT_DOC).read_text(encoding="utf-8").splitlines()
            if l.startswith("| C") or l.startswith("| S")]
    return dict(collections.Counter(l.strip().strip("|").split("|")[-2].strip() for l in rows))


def _sentence(counts: dict[str, int], total: int | None = None, drop: str | None = None,
              off: tuple[str, int] | None = None) -> str:
    """A counts sentence for `counts`: its row total (or `total`), each status's count (one shifted by `off`), one
    status left out (`drop`)."""
    words = {"recorded run": "recorded runs"}
    parts = [f"{n + (off[1] if off and off[0] == st else 0)} {'are ' if st != 'recorded run' else 'are '}"
             f"{words.get(st, st)}" for st, n in sorted(counts.items()) if st != drop]
    return f"Of the {total if total is not None else sum(counts.values())} rows, {', '.join(parts)}."


def _copy_cited(root: Path) -> None:
    """Every repository path the page cites (backticked, in a backticked command, or a relative link from docs/), so that
    the copy's recorded runs and commands find what they name, as in the tree; and what the model of CI's jobs reads,
    which the tested rows need."""
    import re as _re
    for rel in (".github/workflows", "justfile", "scripts/ci"):
        _copy_into(root, rel)
    text = (root / c41.PORT_DOC).read_text(encoding="utf-8")
    words = {w for command in _re.findall(r"`([^`\n]+)`", text) for w in command.split() if "/" in w and w[0] not in "/-"}
    for token in words | {
            str((Path("docs") / link).as_posix()) for link in _re.findall(r"\]\((\.\./[^)#\s]+)", text)}:
        rel = Path(token)
        try:
            rel = (ROOT / rel).resolve().relative_to(ROOT)
        except (ValueError, OSError):
            continue
        source = ROOT / rel
        if source.is_file():
            _copy_into(root, str(rel))
        elif source.is_dir() and not (root / rel).exists():
            shutil.copytree(source, root / rel)


def _with_counts_sentence(root: Path, sentence: str) -> None:
    """Put a counts sentence in place of the page's own."""
    import re as _re
    path = root / c41.PORT_DOC
    text, n = _re.subn(r"Of the \d+ rows,.*?\.(?=\s)", lambda _: sentence, path.read_text(encoding="utf-8"), count=1, flags=_re.S)
    if n != 1:
        raise AssertionError(f"{c41.PORT_DOC}: no counts sentence")
    path.write_text(text, encoding="utf-8")


class CatalogueTamperTests(unittest.TestCase):
    """`lez041-catalogue`: the copy of the page passes as the tree does; each case alters one status, row or count and
    requires FAIL naming it. Building rows' commits are read from the real repository's objects (Ctx.git_dir)."""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-catalogue"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        target = self.tmp / c41.PORT_DOC
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / c41.PORT_DOC, target)
        _copy_cited(self.tmp)
        self.counts = _statuses(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_on(self, root: Path):
        return run_check(self.check, Ctx(root=root, git_dir=ROOT))

    def assert_fails(self, *needles: str):
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        for n in needles:
            self.assertIn(n, text)

    def test_passes_on_the_tree_and_on_the_copy(self):
        self.assertEqual(self.run_on(ROOT).status, "PASS")
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_a_row_dropped(self):
        _row(self.tmp, "C5")
        self.assert_fails("no row C5")

    def test_an_unknown_status(self):
        _row(self.tmp, "S2", status="in progress")
        self.assert_fails("S2: unknown status 'in progress'")

    def test_a_building_rows_commit_does_not_exist(self):
        _row(self.tmp, "C5", evidence="`deadbeef` (nothing built this)")
        self.assert_fails("C5: building commit deadbeef is not a commit in this repository")

    def test_a_building_row_without_any_commit(self):
        _row(self.tmp, "C5", evidence="work on this branch, unnamed")
        self.assert_fails("C5: building evidence names no backticked commit id")

    def test_a_recorded_run_citing_a_missing_path(self):
        _row(self.tmp, "S3", status="recorded run", evidence="`e2e/runs/zone-v041-1` (a run that is not recorded)")
        self.assert_fails("S3: recorded-run path e2e/runs/zone-v041-1 does not exist under the repository root",
                          "S3: recorded run names no existing backticked repository path")

    def test_a_recorded_run_citing_an_existing_path_passes(self):
        _copy_into(self.tmp, "lez/results/v0.4.1/ids-v0.4.1.tsv")
        _row(self.tmp, "S3", status="recorded run", evidence="`lez/results/v0.4.1/ids-v0.4.1.tsv`")
        self.assertEqual(self.run_on(self.tmp).status, "PASS")

    def test_a_tested_row_whose_command_path_is_missing(self):
        (self.tmp / "scripts/test_lez041_decode.py").unlink()
        _row(self.tmp, "S2", status="tested on v0.4.1", evidence="`python3 -I scripts/test_lez041_decode.py`")
        self.assert_fails("S2: command path 'scripts/test_lez041_decode.py' does not exist under the repository root")

    def test_a_tested_row_needs_a_test_gating_ci_runs_on_v041(self):
        # The test exists, but no CI job of the copy runs it (the copy has no workflows): not tested on v0.4.1.
        shutil.rmtree(self.tmp / ".github")
        _row(self.tmp, "S2", status="tested on v0.4.1", evidence="`python3 -I scripts/test_lez041_decode.py`")
        self.assert_fails("S2: tested on v0.4.1, but no cited test is run on v0.4.1 by an unguarded on-change CI job")

    def test_a_tested_row_whose_test_gating_ci_runs_passes(self):
        # With CI's files, the same test qualifies: ci.yml runs it in an unguarded on-change job, and it is about v0.4.1.
        for rel in ("scripts/test_lez041_decode.py", ".github/workflows", "justfile", "scripts/ci"):
            _copy_into(self.tmp, rel)
        _row(self.tmp, "S2", status="tested on v0.4.1", evidence="`python3 -I scripts/test_lez041_decode.py`")
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "PASS", r.lines)

    def test_a_gating_test_about_another_tag_does_not_make_a_row_tested(self):
        # CI runs scripts/test_verify.py on every push, but nothing in it or its environment selects v0.4.1.
        for rel in ("scripts/test_verify.py", ".github/workflows", "justfile", "scripts/ci"):
            _copy_into(self.tmp, rel)
        _row(self.tmp, "S2", status="tested on v0.4.1", evidence="`python3 -I scripts/test_verify.py`")
        self.assert_fails("neither the command nor its environment selects LEZ v0.4.1")

    def test_a_stray_v041_word_borrows_no_unguarded_job(self):
        # ci.yml's unit job runs scripts/test_verify.py unguarded, on every push, but on no LEZ tag at all: a stray
        # `v0.4.1` word in the citation, one CI never passes to it, must not make that job count as running the
        # test on v0.4.1 (the row is not tested on v0.4.1).
        for rel in ("scripts/test_verify.py", ".github/workflows", "justfile", "scripts/ci"):
            _copy_into(self.tmp, rel)
        _row(self.tmp, "S2", status="tested on v0.4.1", evidence="`python3 -I scripts/test_verify.py v0.4.1`")
        self.assert_fails("neither the command nor its environment selects LEZ v0.4.1")

    def test_a_command_only_a_continue_on_error_v041_job_runs_does_not_make_a_row_tested(self):
        # Only sequencer-zone-v041 runs check_zone_v040.py with --tag v0.4.1; the sequencer-zone-v040 job that runs
        # the same script does so on a v0.4.0 record, without the flag. With the v0.4.1 job made informational here
        # (it gates since 23 December 2026), citing the v0.4.1 form must not borrow the v0.4.0 job.
        for rel in ("checkpoint/attestor/check_zone_v040.py", ".github/workflows", "justfile", "scripts/ci"):
            _copy_into(self.tmp, rel)
        _replace(self.tmp / ".github/workflows/sequencer.yml", "\n  sequencer-zone-v041:\n    runs-on: ubuntu-latest\n",
                 "\n  sequencer-zone-v041:\n    runs-on: ubuntu-latest\n    continue-on-error: true\n")
        record = self.tmp / "e2e/runs/ci-zone-v041"
        record.mkdir(parents=True)
        (record / "record").write_text("the run record the citation names", encoding="utf-8")
        _row(self.tmp, "S2", status="tested on v0.4.1",
             evidence="`python3 -I checkpoint/attestor/check_zone_v040.py --tag v0.4.1 e2e/runs/ci-zone-v041`")
        self.assert_fails("continue-on-error")

    def test_a_verify_recheck_alone_does_not_make_a_row_tested(self):
        for rel in (".github/workflows", "justfile", "scripts/ci"):
            _copy_into(self.tmp, rel)
        _row(self.tmp, "S2", status="tested on v0.4.1", evidence="`python3 -I scripts/verify.py lez041-selector`")
        self.assert_fails("python3 -I scripts/verify.py lez041-selector: a verify.py re-check, not a test")

    def test_a_tested_row_without_any_command(self):
        _row(self.tmp, "S2", status="tested on v0.4.1", evidence="the suite, run by hand")
        self.assert_fails("S2: tested on v0.4.1 evidence names no backticked command")

    def test_a_count_that_disagrees(self):
        status, n = max(self.counts.items(), key=lambda kv: kv[1])
        _with_counts_sentence(self.tmp, _sentence(self.counts, off=(status, -1)))
        self.assert_fails(f"the counts sentence says {n - 1} {status}, the tables have {n}")

    def test_a_row_total_that_disagrees(self):
        total = sum(self.counts.values())
        _with_counts_sentence(self.tmp, _sentence(self.counts, total=total - 1))
        self.assert_fails(f"the counts sentence says {total - 1} rows, the tables have {total}")

    def test_a_count_that_leaves_out_a_status(self):
        status, n = min(self.counts.items(), key=lambda kv: kv[1])
        _with_counts_sentence(self.tmp, _sentence(self.counts, drop=status))
        self.assert_fails(f"the counts sentence leaves out the {n} {status} rows")

    def test_an_agreeing_counts_sentence_passes(self):
        _with_counts_sentence(self.tmp, _sentence(self.counts))
        self.assertEqual(self.run_on(self.tmp).status, "PASS", self.run_on(self.tmp).lines)



class RoundTripV041TamperTests(unittest.TestCase):
    """`lez041-run-zone-bridge`: the v0.4.1 round trip's record passes as committed; a record that names another
    checkpoint-fee recipient than its proven journal's word 17, another zone tag, bundle, program or image id than the
    v0.4.1 ones, a v0.4.0 record under the v0.4.1 path, or no record, fails."""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-run-zone-bridge"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        for rel in (c41.RT_V041, "vault/script/DeployVault.s.sol", "vault/test/real/ZoneBridgeRc3Erc20.t.sol",
                    c41.IDS_V041, c41.TAG_RECORD_041, c41.RT_BUNDLE_FACTS):
            _copy_into(self.tmp, rel)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_on(self, root: Path):
        return run_check(self.check, Ctx(root=root))

    def test_the_record_passes(self):
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "PASS", r.lines)
        self.assertTrue(any("journal word 17" in l for l in r.lines), r.lines)

    def test_no_record_fails(self):
        (self.tmp / c41.RT_V041 / "checkpoint" / "burns.json").unlink()
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("no record", "\n".join(r.lines))

    def test_a_v040_record_under_the_v041_path(self):
        # the v0.4.0 record of the post-F-1 checkpoint proof, consistent with itself, placed under the v0.4.1 path:
        # not a v0.4.1 round trip, and the check must name why (its README names another tag's round trip; the files
        # that name v0.4.1 — params.json's zone, the zone stage's log, session A, the identity — are absent) before
        # the round trip's own "no record"
        shutil.rmtree(self.tmp / c41.RT_V041)
        shutil.copytree(ROOT / "e2e/runs/zone-bridge-v040-f1", self.tmp / c41.RT_V041)
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("does not name LEZ v0.4.1", text)
        self.assertIn("params.json: absent", text)
        self.assertIn("logs/zone-bridge.log: absent", text)
        self.assertIn("identity.json: absent", text)

    def test_another_zone_tag_in_params(self):
        _replace(self.tmp / c41.RT_PARAMS, "(lez-v0.4.1)", "(lez-v0.4.0)")
        self.assert_fails("does not name the zone's LEZ lez-v0.4.1")

    def test_another_bundle_sha_in_the_zone_log(self):
        _replace(self.tmp / c41.RT_BRIDGE_LOG, "bundle sha256 ddef59d09d816a54a2395d2e5dbc816c675948f2b7d202b27b29a02c1270f42e",
                 "bundle sha256 4def59d09d816a54a2395d2e5dbc816c675948f2b7d202b27b29a02c1270f42e")
        self.assert_fails("the bundle sha256 the zone stage ran with is not this record's")

    def test_another_program_sha_in_the_log(self):
        _replace(self.tmp / c41.RT_BRIDGE_LOG, "LEZ program ferrata_bridge.bin sha256 7d07e586dbd5c968c94790e3809533b10e4a486da7068554d133043d80b2c031",
                 "LEZ program ferrata_bridge.bin sha256 6d07e586dbd5c968c94790e3809533b10e4a486da7068554d133043d80b2c031")
        self.assert_fails("ferrata_bridge.bin's sha256 is not")

    def test_the_deployed_bridge_id_left_on_v040(self):
        # session A's bridge program is the v0.4.1 build: the v0.4.0 image id there is another tag's zone
        import json
        path = self.tmp / c41.RT_SESSION_A
        session = json.loads(path.read_text())
        session["bridge"]["imageId"] = "0x7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0"
        path.write_text(json.dumps(session))
        self.assert_fails("its bridge program's deployed image id is not")

    def test_the_driver_log_names_another_image(self):
        _replace(self.tmp / c41.RT_DRIVER_LOG,
                 "[deploy] bridge: image b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c",
                 "[deploy] bridge: image 7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0")
        self.assert_fails("the bridge image the sequencer's loader computed is not")

    def test_the_readme_names_another_tag(self):
        readme = self.tmp / c41.RT_README
        readme.write_text(readme.read_text().replace("on a LEZ v0.4.1 zone of four", "on a LEZ v0.4.0 zone of four", 1))
        self.assert_fails("does not name LEZ v0.4.1")

    def test_the_readme_names_another_lez_commit(self):
        _replace(self.tmp / c41.RT_README, "LEZ v0.4.1 `34782113`, unmodified", "LEZ v0.4.1 `a255b42c`, unmodified")
        self.assert_fails("the LEZ commit the README names")

    def test_another_prover_in_the_checkpoint_meta(self):
        # the prover is read from the checkpoint meta's own field: another one there (with the README naming it, so
        # the v0.4.1 names pass and the round trip itself runs) differs from the proven journal's word 17
        import json
        path = self.tmp / c41.RT_V041 / "checkpoint" / "zone-25-107.json"
        meta = json.loads(path.read_text())
        meta["prover"] = "0x" + "34" * 20
        path.write_text(json.dumps(meta))
        readme = self.tmp / c41.RT_README
        text = readme.read_text()
        self.assertIn("here the run's deployer `0x30aaBBF5…Dfb682`", text)
        readme.write_text(text.replace(
            "here the run's deployer `0x30aaBBF5…Dfb682`",
            "here the prover `0x34343434…343434` (the run's deployer `0x30aaBBF5…Dfb682`)"))
        self.assert_fails("word 17, the checkpoint-fee recipient")

    def test_another_deployer_in_the_identity(self):
        # identity.json's deployer is the README's, not the prover's: another one there differs from the README
        import json
        path = self.tmp / c41.RT_IDENTITY
        identity = json.loads(path.read_text())
        identity["deployer"] = "0x" + "12" * 20
        path.write_text(json.dumps(identity))
        self.assert_fails("the run's deployer the README names")

    def test_a_run_with_zb_prover_set_passes(self):
        # zone-bridge.sh never records ZB_PROVER in identity.json (no prover key is written): a run whose
        # checkpoint-fee recipient is not its deployer must pass, the prover read from the checkpoint meta — the
        # identity's deployer differs, and the README names them both as such a run's would
        import json
        path = self.tmp / c41.RT_IDENTITY
        identity = json.loads(path.read_text())
        identity["deployer"] = "0x" + "12" * 20
        path.write_text(json.dumps(identity))
        readme = self.tmp / c41.RT_README
        text = readme.read_text()
        self.assertIn("here the run's deployer `0x30aaBBF5…Dfb682`", text)
        readme.write_text(text.replace(
            "here the run's deployer `0x30aaBBF5…Dfb682`",
            "here the prover `0x30aaBBF5…Dfb682` (the run's deployer `0x12121212…121212`)"))
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "PASS", r.lines)

    def assert_fails(self, *needles: str):
        r = self.run_on(self.tmp)
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        for n in needles:
            self.assertIn(n, text)



class HarnessRunV041TamperTests(unittest.TestCase):
    """`lez041-run-harness`: the v0.4.1 harness record passes as committed; a README that claims another count, or a
    test line turned FAILED, fails."""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-run-harness"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        for rel in c41.HARNESS_RUNS_041:
            _copy_into(self.tmp, rel)
        self.run_dir = self.tmp / c41.HARNESS_RUNS_041[0]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def status(self):
        return run_check(self.check, Ctx(root=self.tmp))

    def test_the_record_passes(self):
        r = self.status()
        self.assertEqual(r.status, "PASS", r.lines)

    def test_a_count_the_tests_do_not_show(self):
        readme = self.run_dir / "README.md"
        readme.write_text(readme.read_text().replace("| harness-3 | 53 | 0 |", "| harness-3 | 54 | 0 |"))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("| harness-3 | 53 | 0 |", "\n".join(r.lines))

    def test_a_failed_test(self):
        tests = self.run_dir / "tests.txt"
        text = tests.read_text()
        first_ok = next(l for l in text.splitlines() if l.startswith("test ") and l.endswith(" ... ok"))
        tests.write_text(text.replace(first_ok, first_ok[: -len("ok")] + "FAILED", 1))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)

    def test_a_v040_record_under_the_v041_path(self):
        # A record of another tag, consistent with itself, is not a v0.4.1 one: no lez041 suites, a v0.4.0 title.
        shutil.rmtree(self.run_dir)
        shutil.copytree(ROOT / "docs/port-v0.4.0/harness-cec9d834", self.run_dir)
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("its title does not name LEZ v0.4.1", text)
        self.assertIn("no command runs --test lez041", text)

    def test_a_v041_suite_test_failed(self):
        tests = self.run_dir / "tests.txt"
        text = tests.read_text()
        line = "test the_same_transaction_signed_for_another_zone_is_refused ... ok"
        self.assertIn(line, text)
        tests.write_text(text.replace(line, line[: -len("ok")] + "FAILED"))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("tests/lez041.rs has a test that is not ok", "\n".join(r.lines))


class StandaloneRunV041TamperTests(unittest.TestCase):
    """`lez041-run-standalone`: the v0.4.1 standalone record passes as committed; a README figure changed, the salt or
    the zone id changed in facts.json, or a v0.4.0 record put under the v0.4.1 path, fails."""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-run-standalone"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        for rel in sorted(set(self.check.inputs)):
            _copy_into(self.tmp, rel)
        self.run_dir = self.tmp / c41.STANDALONE_041

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def status(self):
        return run_check(self.check, Ctx(root=self.tmp))

    def test_the_record_passes(self):
        r = self.status()
        self.assertEqual(r.status, "PASS", r.lines)

    def test_a_changed_figure_in_the_readme(self):
        readme = self.run_dir / "README.md"
        readme.write_text(readme.read_text().replace("storage gas 621 bytes, base fee 4,968",
                                                     "storage gas 622 bytes, base fee 4,968"))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("public receipt", "\n".join(r.lines))

    def test_a_changed_zone_id(self):
        import json
        facts = self.run_dir / "facts.json"
        record = json.loads(facts.read_text())
        record["zone_id"] = record["zone_id"][:-1] + ("0" if record["zone_id"][-1] != "0" else "1")
        facts.write_text(json.dumps(record, indent=1, sort_keys=True))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("the zone id the run's log records", text)
        self.assertIn("the zone id re-derived from the genesis block's hash", text)

    def test_a_changed_salt(self):
        import json
        facts = self.run_dir / "facts.json"
        record = json.loads(facts.read_text())
        record["genesis_salt"] = record["genesis_salt"][:-1] + ("0" if record["genesis_salt"][-1] != "0" else "1")
        facts.write_text(json.dumps(record, indent=1, sort_keys=True))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("the genesis salt the run's log records", text)
        self.assertIn("the salt the sequencer's genesis ran with", text)

    def test_a_v040_record_under_the_v041_path(self):
        shutil.rmtree(self.run_dir)
        shutil.copytree(ROOT / "e2e/runs/zone-v040-standalone-1", self.run_dir)
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("is not the run's tag v0.4.1", text)
        self.assertIn("names a program_deploy", text)

    def test_a_deployment_line_in_run_log(self):
        # facts.json names no program_deploy, but run.log reports one: the run claims a deployment this check
        # holds no record of (it would have nowhere to check the image id against)
        runlog = self.run_dir / "run.log"
        runlog.write_text(runlog.read_text() + "[14:36:20] deployed ferrata_rebate.bin (image id "
                          "b6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c, 445088 bytes) at header "
                          "Public/2diWPJ77qp6RzLCzwLgrHaRUEoPsxntt3sAsrbnnb7eH with 9 segments in 40 s\n")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("reports deploying ferrata_rebate.bin", "\n".join(r.lines))

    def test_the_readme_gas_price_arithmetic(self):
        readme = self.run_dir / "README.md"
        readme.write_text(readme.read_text().replace("8 per gas unit (4,968 = 8 × 621;",
                                                     "9 per gas unit (4,968 = 9 × 621;"))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the README's whole gas price", "\n".join(r.lines))

    def test_the_readme_blocks_row(self):
        _replace(self.tmp / c41.STANDALONE_041 / "README.md", "block 2 and the transfer's block 3, read",
                 "block 2 and the transfer's block 4, read")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the README's blocks row", "\n".join(r.lines))

    def test_the_readme_derivation_paragraphs_zone_id(self):
        # the zone id appears twice in the README (the table row and the derivation paragraph): changing only the
        # paragraph's copy must fail, which the plain zone-id fragment cannot tell
        import re
        readme = self.run_dir / "README.md"
        text = readme.read_text()
        zone = re.search(r"SHA-256 of the three gives\n`([0-9a-f]{64})`", text).group(1)
        _replace(readme, f"SHA-256 of the three gives\n`{zone}`",
                 f"SHA-256 of the three gives\n`{zone[:-1]}{'0' if zone[-1] != '0' else '1'}`")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("derivation paragraph's zone id", "\n".join(r.lines))

    def test_the_readme_run_log_span(self):
        _replace(self.tmp / c41.STANDALONE_041 / "README.md", "own lines span 14:33:12–14:36:18",
                 "own lines span 14:33:12–14:36:19")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the README's run.log span", "\n".join(r.lines))


class VoteRunV041TamperTests(unittest.TestCase):
    """`lez041-run-vote`: the v0.4.1 vote record passes as committed; a README figure changed, the salt or the zone id
    changed in facts.json, or a v0.4.0 record put under the v0.4.1 path, fails."""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-run-vote"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
        for rel in sorted(set(self.check.inputs)):
            _copy_into(self.tmp, rel)
        self.run_dir = self.tmp / c41.VOTE_041

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def status(self):
        return run_check(self.check, Ctx(root=self.tmp))

    def test_the_record_passes(self):
        r = self.status()
        self.assertEqual(r.status, "PASS", r.lines)

    def test_a_changed_figure_in_the_readme(self):
        readme = self.run_dir / "README.md"
        readme.write_text(readme.read_text().replace("four keys 10 s after the last stake, heights 34/34/34/34",
                                                     "four keys 11 s after the last stake, heights 34/34/34/34"))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("four-keys line", "\n".join(r.lines))

    def test_a_changed_release_figure_in_the_readme(self):
        readme = self.run_dir / "README.md"
        readme.write_text(readme.read_text().replace(
            "| the stake is paid (the destination's balance 1,000 → 1,149) | 196 | 324 |",
            "| the stake is paid (the destination's balance 1,000 → 1,149) | 196 | 323 |"))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the paid row", "\n".join(r.lines))

    def test_a_changed_zone_id(self):
        import json
        facts = self.run_dir / "facts.json"
        record = json.loads(facts.read_text())
        record["zone_id"] = record["zone_id"][:-1] + ("0" if record["zone_id"][-1] != "0" else "1")
        facts.write_text(json.dumps(record, indent=1, sort_keys=True))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the zone id the run's log records", "\n".join(r.lines))

    def test_a_changed_salt(self):
        import json
        facts = self.run_dir / "facts.json"
        record = json.loads(facts.read_text())
        record["genesis_salt"] = record["genesis_salt"][:-1] + ("0" if record["genesis_salt"][-1] != "0" else "1")
        facts.write_text(json.dumps(record, indent=1, sort_keys=True))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("the genesis salt the run's log records", text)
        self.assertIn("the salt the sequencer's genesis ran with", text)

    def test_a_v040_record_under_the_v041_path(self):
        shutil.rmtree(self.run_dir)
        shutil.copytree(ROOT / "e2e/runs/zone-v040-vote-1", self.run_dir)
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("is not the run's tag v0.4.1", text)
        self.assertIn("genesis_salt", text)

    def test_seq3s_loaded_key(self):
        # seq-3's own log must have loaded the key the run unstakes (setup-3's), as v0.4.0's vote-2 check holds
        _replace(self.run_dir / "logs/seq-3.log", "public_key=4ebc1eef", "public_key=52c2a7e7")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("seq-3 loaded key is setup's unstaked key", "\n".join(r.lines))

    def test_the_readme_unstaked_key(self):
        _replace(self.run_dir / "README.md", "(`4ebc1eef…`, sequencer", "(`52c2a7e7…`, sequencer")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the README's unstaked key", "\n".join(r.lines))

    def test_the_paid_destination(self):
        # run.log's "the stake … was paid to Public/…" line: its destination must be the raw release's
        _replace(self.run_dir / "run.log",
                 "was paid to Public/8b65P2bvsWWfSQEJiy9kvEE1KBdHqZbedxnRWJ9E3Vkm",
                 "was paid to Public/6AtC7ekAeMXh9QgiBoUnsb69SVEnCy9DMhCy4nmJDbkh")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the paid destination as the run states it", "\n".join(r.lines))

    def test_the_landed_lines_release(self):
        # the landing line's trailing "Releasing 149 to …: <tx>" must be the raw command log's release
        _replace(self.run_dir / "run.log", "to 8b65P2bvsWWfSQEJiy9kvEE1KBdHqZbedxnRWJ9E3Vkm: 67062e53",
                 "to 8b65P2bvsWWfSQEJiy9kvEE1KBdHqZbedxnRWJ9E3Vkm: 77062e53")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the landed line's release as the raw command log states it", "\n".join(r.lines))

    def test_the_readme_first_two_vote_blocks(self):
        # v0.4.0's vote-1 check holds its README's first two vote blocks; this run's README names them too
        readme = self.run_dir / "README.md"
        readme.write_text(readme.read_text().replace('| block 36: "1 of the 3', '| block 37: "1 of the 3')
                              .replace('| block 39: "2 of the 3', '| block 40: "2 of the 3'))
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        text = "\n".join(r.lines)
        self.assertIn("vote 1's block", text)
        self.assertIn("vote 2's block", text)

    def test_the_readme_stake_blocks(self):
        _replace(self.run_dir / "README.md", "blocks 3, 6 and 32;", "blocks 3, 7 and 32;")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the stake blocks", "\n".join(r.lines))

    def test_the_readme_funding_transaction(self):
        _replace(self.run_dir / "README.md", "the funding transaction `cd67a1ed…` in block 45,",
                 "the funding transaction `cd67a1ee…` in block 46,")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the README's funding and release transactions", "\n".join(r.lines))

    def test_the_readme_release_transaction(self):
        _replace(self.run_dir / "README.md", "the release `67062e53…` in block 48",
                 "the release `67062e52…` in block 49")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the README's funding and release transactions", "\n".join(r.lines))

    def test_the_readme_channel_creation_row(self):
        _replace(self.run_dir / "README.md", "| 14:36:38, height 2 |", "| 14:36:39, height 2 |")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the channel's creation row", "\n".join(r.lines))

    def test_the_readme_run_log_span(self):
        _replace(self.run_dir / "README.md", "own lines span 14:36:23–14:49:50",
                 "own lines span 14:36:23–14:49:51")
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the README's run.log span", "\n".join(r.lines))

    def test_another_lez_commit_in_the_tag_record(self):
        # the check names docs/port-v0.4.1/lez-tags.json among its inputs: facts.json's lez must be held to it
        _replace(self.tmp / c41.TAG_RECORD_041,
                 '"v0.4.1": {\n      "commit": "347821138182b9daf09b5a8472ef003d959f51b2"',
                 '"v0.4.1": {\n      "commit": "447821138182b9daf09b5a8472ef003d959f51b2"')
        r = self.status()
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("LEZ v0.4.1 tag and commit", "\n".join(r.lines))


class SpelTamperTests(SelectorTamperTests):
    """lez041-spel: released SPEL v0.8.1's records on LEZ v0.4.1 and the public testnet's messages."""

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez041-spel"]

    # The selector's cases do not apply to this check's inputs.
    test_another_commit_in_the_selector = test_another_commit_in_the_record = None
    test_v041_selects_v040s_feature = test_v041_left_out_of_v040s_generation = None
    test_other_risc0_pins_recorded_for_v041 = test_a_featured_manifest_without_lez041 = None
    test_a_driver_lockfile_left_on_rc2 = test_the_fetch_script_forgets_v041 = None
    test_the_default_branch_selects_another_feature = None

    def test_a_message_row_dropped(self):
        tsv = self.tmp / "idl/generated/testnet041-messages.tsv"
        lines = tsv.read_text(encoding="utf-8").splitlines(keepends=True)
        tsv.write_text("".join(lines[:-1]), encoding="utf-8")
        self.assert_fails()

    def test_a_difference_in_the_log(self):
        _replace(self.tmp / "idl/generated/spel-v2-v0.8.1-lez-v0.4.1.txt",
                 "33 messages and types compared, 0 difference(s)", "33 messages and types compared, 1 difference(s)")
        self.assert_fails()

    def test_the_named_idl_not_the_patched_one(self):
        _replace(self.tmp / "idl/generated/at-v0.8.1-lez-v0.4.1/named/ferrata_bridge.idl-v2.json", '"amount"',
                 '"amount_"')
        self.assert_fails()

    def test_the_released_generator_no_longer_stops_at_the_tuple(self):
        _replace(self.tmp / "idl/generated/spel-v2-v0.8.1-lez-v0.4.1.txt",
                 "only paths and arrays are supported", "generated")
        self.assert_fails()


if __name__ == "__main__":
    unittest.main()
