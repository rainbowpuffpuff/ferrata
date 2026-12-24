#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_lez040_ids (offline, standard library only).

    python3 -I scripts/test_verify_lez040_ids.py

`lez040-image-ids` runs on the real tree, then on a copy under .scratch/ holding only its inputs (a v0.4.0 image-id
record, the build's input files, LEZ's tags record, docs/image-ids.md), each copy with one thing altered: a guest's
source, a file added to or removed from the build's inputs, the selector's lockfile patch, the record's LEZ commit,
r0vm's cross-check, a v0.4.0 table in docs/image-ids.md that disagrees. Each must FAIL with a line naming what differs;
a record naming a commit this clone lacks, with no sources.tsv, makes the check SKIP, never PASS. The copies are read
with this clone's git objects. Where the clone lacks the commit a record names (GitHub's clone: the port's unpublished
history is not in it), the check reads the record's sources.tsv instead; the tests then expect what it says from that
list, and the one that compares a sources.tsv with git's tree at its commit runs on checkpoint/'s record, whose commit
is published, with a list made from git's tree there. A superseded record (superseded.json: the v0.4.0 checkpoint
guests before internal review F-1) is held to its own commit and to the record it names; the build box's build is held
to it; the pins check holds the pre-F-1 pins to it and the deploy tool's and template's to the current record, and the
post-F-1 proof (e2e/runs/zone-bridge-v040-f1/checkpoint/: its input, journal, receipts, fixture and suite) to the
current record and to the pre-F-1 round trip's input and journal it extends, and the post-F-1 rule (A) proof
(e2e/runs/zone-v040-rule-a-f1/checkpoint/: its receipts, fixture and suite) to the current record and to the input
and meta checkpoint-core writes (vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.*).
"""
from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lez040_ids as M  # noqa: E402 - registers the module's checks
from verifylib.core import REGISTRY, Ctx, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lez040-ids-tests"
CID = "lez040-image-ids"


def record(ws: str = "lez") -> Path:
    """The first current record of workspace `ws` (build.json's "workspace", absent: lez; no superseded.json)."""
    recs = [bj.parent for bj in sorted((ROOT / M.RECORDS).glob("*/build.json"))
            if json.loads(bj.read_text()).get("workspace", "lez") == ws and not (bj.parent / M.SUPERSEDED).is_file()]
    if not recs:
        raise unittest.SkipTest(f"no {ws} record under {M.RECORDS}")
    return recs[0]


def ids_of(rec: Path) -> dict:
    return {c[1]: c[2] for c in (ln.split("\t") for ln in (rec / "ids.tsv").read_text().splitlines()[1:]) if len(c) == 7}


def superseded(ws: str) -> list:
    """The superseded records of workspace `ws` (a superseded.json): those of other programs first, then earlier builds
    of the current record's programs."""
    now = ids_of(record(ws))
    recs = [bj.parent for bj in sorted((ROOT / M.RECORDS).glob("*/build.json"))
            if json.loads(bj.read_text()).get("workspace", "lez") == ws and (bj.parent / M.SUPERSEDED).is_file()]
    return sorted(recs, key=lambda r: all(now.get(n) == i for n, i in ids_of(r).items()))


def copy_inputs(dest: Path, recs: list) -> None:
    """Every input of the records `recs` (their build.json), the records themselves, and the check's other inputs."""
    rels = []
    for rec in recs:
        b = json.loads((rec / "build.json").read_text())
        rels += M._inputs(ROOT, b["crates"], b.get("workspace", "lez"))
    for rel in sorted(set(rels)) + [M.TAGS, M.DOC, M.OTHER_BUILD, M.OTHER_BUILD_CHECKPOINT]:
        src = ROOT / rel
        if src.is_dir():
            shutil.copytree(src, dest / rel, ignore=shutil.ignore_patterns("target", ".scratch"), dirs_exist_ok=True)
        elif src.is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / rel)
    for rec in recs:
        shutil.copytree(rec, dest / rec.relative_to(ROOT), dirs_exist_ok=True)


def run(root: Path):
    return run_check(REGISTRY[CID], Ctx(root=root, git_dir=ROOT, cache=root / ".scratch" / "cache"))


class ImageIdRecord(unittest.TestCase):
    def setUp(self):
        self.rec = record()
        self.rel = self.rec.relative_to(ROOT)
        self.copy = SCRATCH / self._testMethodName
        shutil.rmtree(self.copy, ignore_errors=True)
        copy_inputs(self.copy, [bj.parent for bj in sorted((ROOT / M.RECORDS).glob("*/build.json"))])

    def tearDown(self):
        shutil.rmtree(self.copy, ignore_errors=True)

    def assertStatus(self, status, contains=None):
        r = run(self.copy)
        self.assertEqual(r.status, status, "\n".join(r.lines))
        if contains:
            self.assertTrue(any(contains in ln for ln in r.lines), f"no line names {contains!r}:\n" + "\n".join(r.lines))
        return r

    def record_commit(self) -> tuple:
        """The commit the record names, and whether this clone has it."""
        commit = json.loads((self.rec / "build.json").read_text())["ferrata_commit"]
        return commit, M._has_commit(Ctx(root=ROOT, git_dir=ROOT), commit)

    def edit(self, rel: str, old: str, new: str):
        p = self.copy / rel
        s = p.read_text()
        self.assertIn(old, s, f"{rel}: the test's needle is gone")
        p.write_text(s.replace(old, new, 1))

    def test_passes_on_the_tree(self):
        r = run(ROOT)
        self.assertEqual(r.status, "PASS", "\n".join(r.lines))

    def test_the_copy_passes(self):
        self.assertStatus("PASS")

    def test_a_guest_source_changed(self):
        p = self.copy / "lez/guests/rebate/src/main.rs"
        p.write_bytes(p.read_bytes() + b"\n// one more line\n")
        self.assertStatus("FAIL", "lez/guests/rebate/src/main.rs differs")

    def test_the_selectors_bsd_wc_fix_alone_is_the_builds_selector(self):
        """lez-select.sh with only the BSD wc comparison fix (macOS, 30 November) still counts as the build's input; one
        more change, the fix applied twice, or the fix's comparison changed back with the comment kept, does not."""
        sel = "lez/scripts/lez-select.sh"
        self.assertIn(M.LEZ_SELECT_AFTER, (self.copy / sel).read_text(), "the tree's selector no longer has the fix")
        self.assertStatus("PASS")
        p = self.copy / sel
        fixed = p.read_text()
        p.write_text(fixed + "# one more line\n")
        self.assertStatus("FAIL", f"{sel} differs")
        p.write_text(fixed.replace(M.LEZ_SELECT_AFTER, M.LEZ_SELECT_AFTER * 2, 1))
        self.assertStatus("FAIL", f"{sel} differs")
        p.write_text(fixed.replace('wc -l)" -eq 1 ]', 'wc -l)" -ge 1 ]', 1))
        self.assertStatus("FAIL", f"{sel} differs")

    def test_the_selectors_v041_tag_alone_is_the_builds_selector(self):
        """lez-select.sh with the v0.4.1 tag's edits (ADR 0067) still counts as the build's input; one more change, an
        edit applied twice, an edit undone by hand, or is_040 widened to another tag, does not."""
        sel = "lez/scripts/lez-select.sh"
        text = (self.copy / sel).read_text()
        for _, edited in M.LEZ_SELECT_V041:
            self.assertEqual(text.count(edited), 1, f"the tree's selector no longer has the edit {edited[:60]!r}")
        self.assertStatus("PASS")
        p = self.copy / sel
        p.write_text(text + "# one more line\n")
        self.assertStatus("FAIL", f"{sel} differs")
        built, edited = M.LEZ_SELECT_V041[-1]
        p.write_text(text.replace(edited, edited * 2, 1))
        self.assertStatus("FAIL", f"{sel} differs")
        p.write_text(text.replace(edited, built, 1))
        self.assertStatus("FAIL", f"{sel} differs")
        p.write_text(text.replace("v0.4.0|v0.4.1) return 0", "v0.4.0|v0.4.1|v0.4.2) return 0", 1))
        self.assertStatus("FAIL", f"{sel} differs")

    def test_a_shared_source_changed(self):
        p = self.copy / "crates/ferrata-core/Cargo.toml"
        p.write_bytes(p.read_bytes().replace(b"\n", b"\n\n", 1))
        self.assertStatus("FAIL", "crates/ferrata-core/Cargo.toml differs")

    def test_a_reached_crates_tests_are_no_build_input(self):
        """A dependency's integration tests are not compiled into a guest: a change there leaves the ids standing, a
        change in the same crate's src/ does not."""
        p = self.copy / "crates/ferrata-core/tests"
        p.mkdir(exist_ok=True)
        (p / "one_more.rs").write_text("// one more test file\n")
        self.assertStatus("PASS")
        q = self.copy / "crates/ferrata-core/src/lib.rs"
        q.write_bytes(q.read_bytes() + b"\n// one more line\n")
        self.assertStatus("FAIL", "crates/ferrata-core/src/lib.rs differs")

    def test_a_dev_dependency_is_no_build_input(self):
        """ferrata-spectests is reached only through bench/residue*'s [dev-dependencies]: never built into a guest, so
        a change anywhere in it (its src/ too) leaves the ids standing; the same crate named under [dependencies] is
        an input again."""
        if not (self.copy / "crates/ferrata-spectests").exists():
            shutil.copytree(ROOT / "crates/ferrata-spectests", self.copy / "crates/ferrata-spectests")
        q = self.copy / "crates/ferrata-spectests/src/lib.rs"
        q.write_bytes(q.read_bytes() + b"\n// one more line\n")
        self.assertStatus("PASS")
        m = self.copy / "bench/residue/Cargo.toml"
        text = m.read_text()
        m.write_text(text.replace("[dependencies]\n", '[dependencies]\nferrata-spectests = { path = "../../crates/ferrata-spectests" }\n', 1))
        # The crate is a build input now. Git's tree at the record's commit has it, so the edited src/lib.rs differs
        # from it there. Where this clone lacks the commit, the record's sources.tsv lists only the build's inputs,
        # which did not include the crate: each of its files is reported as new, its Cargo.toml among the twenty lines
        # shown (src/lib.rs sorts after its fixtures).
        _, have = self.record_commit()
        if have:
            self.assertStatus("FAIL", "crates/ferrata-spectests/src/lib.rs differs")
        else:
            self.assertStatus("FAIL", "crates/ferrata-spectests/Cargo.toml is in this tree and was not in the build's "
                                      "source")

    def test_a_file_added(self):
        (self.copy / "lez/rebate-wire/src/extra.rs").write_text("pub const X: u8 = 1;\n")
        self.assertStatus("FAIL", "lez/rebate-wire/src/extra.rs is in this tree and was not")

    def test_a_file_removed(self):
        (self.copy / "lez/methods-rebate/build.rs").unlink()
        self.assertStatus("FAIL", "lez/methods-rebate/build.rs is in the build's source")

    def test_the_lockfile_patch_changed(self):
        p = self.copy / "lez/lockfiles/v0.4.0.patch"
        p.write_bytes(p.read_bytes() + b"\n")
        self.assertStatus("FAIL", "lez/lockfiles/v0.4.0.patch differs")

    def test_the_lez_commit_changed(self):
        self.edit(f"{self.rel}/build.json", "a255b42c0fc80d1cb219454a3a1f5ec3b5d92115",
                  "bafd07be0701398f9bc435f73ab05e9a7936c301")
        self.assertStatus("FAIL", "not v0.4.0")

    def test_r0vm_disagrees(self):
        p = self.copy / self.rel / "ids.tsv"
        lines = p.read_text().splitlines()
        cells = lines[1].split("\t")
        cells[6] = "0x" + "11" * 32
        lines[1] = "\t".join(cells)
        p.write_text("\n".join(lines) + "\n")
        self.assertStatus("FAIL", "r0vm computes")

    def test_a_malformed_id(self):
        p = self.copy / self.rel / "ids.tsv"
        lines = p.read_text().splitlines()
        cells = lines[1].split("\t")
        cells[2] = cells[2][:-2]
        lines[1] = "\t".join(cells)
        p.write_text("\n".join(lines) + "\n")
        self.assertStatus("FAIL", "malformed ids.tsv row")

    def _doc_row(self, name: str) -> str:
        line = next(ln for ln in (self.copy / M.DOC).read_text().splitlines() if f"`{name}_040`" in ln)
        return line

    def test_the_doc_table_disagrees(self):
        row = (self.rec / "ids.tsv").read_text().splitlines()[1].split("\t")
        line = self._doc_row(row[1])
        self.edit(M.DOC, line, line.replace(row[2], "0x" + "00" * 31 + "01"))
        self.assertStatus("FAIL", f"{M.DOC}: {row[1]}: its image id is 0x")

    def test_a_doc_row_no_record_names(self):
        row = (self.rec / "ids.tsv").read_text().splitlines()[1].split("\t")
        line = self._doc_row(row[1])
        self.edit(M.DOC, line, line.replace(f"`{row[1]}_040`", f"`{row[1]}_other_040`"))
        self.assertStatus("FAIL", "is in no build record")

    def test_the_doc_table_agrees(self):
        # every current record's guests are in the section: lez/'s (`*_040`) and checkpoint/'s (`*_lez040`)
        n = sum(len((bj.parent / "ids.tsv").read_text().splitlines()) - 1
                for bj in (ROOT / M.RECORDS).glob("*/build.json") if not (bj.parent / M.SUPERSEDED).is_file())
        self.assertStatus("PASS", f"v0.4.0 section: {n} row(s)")

    def test_a_successor_of_another_workspace(self):
        old = superseded("checkpoint")
        if not old:
            self.skipTest("no superseded checkpoint record")
        p = self.copy / old[0].relative_to(ROOT) / M.SUPERSEDED
        d = json.loads(p.read_text())
        d["by"] = self.rec.name  # the lez record
        p.write_text(json.dumps(d))
        self.assertStatus("FAIL", "a record of the lez workspace, not checkpoint")

    def test_no_doc_section_passes_without_it(self):
        p = self.copy / M.DOC
        s = p.read_text()
        head, rest = s.split(M.DOC_SECTION, 1)
        p.write_text(head + "## " + rest.split("\n## ", 1)[1])
        r = self.assertStatus("PASS")
        self.assertFalse(any("v0.4.0 section" in ln for ln in r.lines), r.lines)

    def _tsv_cell(self, col: int, value: str):
        p = self.copy / self.rel / "ids.tsv"
        lines = p.read_text().splitlines()
        cells = lines[1].split("\t")
        cells[col] = value
        lines[1] = "\t".join(cells)
        p.write_text("\n".join(lines) + "\n")

    def test_a_size_that_is_not_a_number(self):
        self._tsv_cell(4, "not-a-size")
        self.assertStatus("FAIL", "malformed ids.tsv row")

    def test_a_user_elf_hash_that_is_not_one(self):
        self._tsv_cell(5, "not-a-sha256")
        self.assertStatus("FAIL", "malformed ids.tsv row")

    def test_a_guest_recorded_twice(self):
        p = self.copy / self.rel / "ids.tsv"
        lines = p.read_text().splitlines()
        p.write_text("\n".join(lines + [lines[1]]) + "\n")
        self.assertStatus("FAIL", "is recorded twice")

    def test_the_header_changed(self):
        p = self.copy / self.rel / "ids.tsv"
        lines = p.read_text().splitlines()
        lines[0] = lines[0].replace("sha256_bin", "sha_bin")
        p.write_text("\n".join(lines) + "\n")
        self.assertStatus("FAIL", "header")

    def test_each_doc_cell_held_to_the_record(self):
        row = (self.rec / "ids.tsv").read_text().splitlines()[1].split("\t")
        for col, what in ((3, "binary sha256"), (4, "bytes"), (5, "user ELF sha256")):
            with self.subTest(what=what):
                original = (self.copy / M.DOC).read_text()
                line = self._doc_row(row[1])
                if col == 4:
                    changed = line.replace(f"| {int(row[4]):,} |", f"| {int(row[4]) + 1:,} |")
                else:
                    changed = line.replace(row[col], ("1" if row[col][0] != "1" else "2") + row[col][1:])
                self.assertNotEqual(changed, line)
                self.edit(M.DOC, line, changed)
                self.assertStatus("FAIL", f"its {what} is")
                (self.copy / M.DOC).write_text(original)

    def test_the_other_machines_build_missing(self):
        # A declared cross-check (the core piece's build on another machine) cannot drop out without a failure.
        p = self.copy / M.OTHER_BUILD
        self.assertTrue(p.is_file())
        p.unlink()
        self.assertStatus("FAIL", f"{M.OTHER_BUILD}: missing declared cross-check input")

    def test_the_other_machines_build_differs(self):
        rel = M.OTHER_BUILD
        if not (ROOT / rel).is_file():
            self.skipTest(f"no {rel}")
        p = self.copy / rel
        lines = p.read_text().splitlines()
        cells = lines[1].split("\t")
        cells[2] = "00" + cells[2][2:]
        lines[1] = "\t".join(cells)
        p.write_text("\n".join(lines) + "\n")
        self.assertStatus("FAIL", "differs from the build record")

    def _add_current_record(self, reproduced: bool) -> str:
        """A second current LEZ record with one unique guest, optionally reproduced in the other-machine table."""
        name = "extra-current"
        dst = self.copy / M.RECORDS / name
        shutil.copytree(self.copy / self.rel, dst)
        p = dst / "ids.tsv"
        lines = p.read_text().splitlines()
        cells = lines[1].split("\t")
        cells[1] = "extra_guest"
        row = "\t".join(cells)
        p.write_text("\n".join([lines[0], row]) + "\n")
        if reproduced:
            other = self.copy / M.OTHER_BUILD
            other.write_text(other.read_text() + "\t".join(cells[1:6]) + "\n")
        return name

    def test_two_current_records_only_one_reproduced(self):
        """The real record's complete independent build must not excuse a second current record's missing row."""
        extra = self._add_current_record(reproduced=False)
        r = self.assertStatus("FAIL", f"{M.OTHER_BUILD}: extra_guest is not in the other machine's build ({extra})")
        self.assertEqual(len(r.lines), 2, r.lines)  # the extra row is the only problem; the real record still matches

    def test_two_current_records_both_reproduced(self):
        extra = self._add_current_record(reproduced=True)
        r = self.assertStatus("PASS")
        for name in (self.rec.name, extra):
            self.assertTrue(any(f"guests of {name} with the same image id" in ln for ln in r.lines), r.lines)

    def _lacked_commit(self):
        b = self.copy / self.rel / "build.json"
        d = json.loads(b.read_text())
        d["ferrata_commit"] = "f" * 40
        b.write_text(json.dumps(d))

    def test_a_commit_this_clone_lacks_skips(self):
        self._lacked_commit()
        (self.copy / self.rel / M.SOURCES).unlink(missing_ok=True)
        self.assertStatus("SKIP", "lacks commit")

    def test_a_commit_this_clone_lacks_is_read_from_the_records_sources(self):
        if not (self.copy / self.rel / M.SOURCES).is_file():
            self.skipTest(f"{self.rel} has no {M.SOURCES}")
        self._lacked_commit()
        self.assertStatus("PASS", f"equal to {M.SOURCES}'s list (this clone lacks ffffffffffff)")

    def test_the_records_sources_differ_from_the_tree_when_the_commit_is_lacking(self):
        src = self.copy / self.rel / M.SOURCES
        if not src.is_file():
            self.skipTest(f"{self.rel} has no {M.SOURCES}")
        self._lacked_commit()
        first = next(ln for ln in src.read_text().splitlines() if ln and not ln.startswith("#"))
        self.edit(str(self.rel / M.SOURCES), first, first[:-1] + ("0" if first[-1] != "0" else "1"))
        self.assertStatus("FAIL", "differs from the build's source")

    def test_the_records_sources_differ_from_gits_tree_at_the_commit(self):
        rel = self.rel
        commit, have = self.record_commit()
        if not have:
            # This clone lacks the record's commit (the port's unpublished history, as on GitHub): the cross-check runs
            # on checkpoint/'s record, whose commit is published, given a sources.tsv made from git's tree there.
            rec = record("checkpoint")
            rel, b = rec.relative_to(ROOT), json.loads((rec / "build.json").read_text())
            ctx = Ctx(root=ROOT, git_dir=ROOT)
            if not M._has_commit(ctx, b["ferrata_commit"]):
                self.skipTest(f"this clone lacks {commit[:12]} and {b['ferrata_commit'][:12]}, the commits the records "
                              f"name: there is no git tree to compare a {M.SOURCES} with")
            tree = M._tree_at(ctx, b["ferrata_commit"], M._inputs(ROOT, b["crates"], b.get("workspace", "lez")))
            (self.copy / rel / M.SOURCES).write_text("".join(f"{p}\t{h}\n" for p, h in sorted(tree.items())))
            self.assertStatus("PASS")  # that list is git's tree at the commit: nothing to say
        src = self.copy / rel / M.SOURCES
        if not src.is_file():
            self.skipTest(f"{rel} has no {M.SOURCES}")
        first = next(ln for ln in src.read_text().splitlines() if ln and not ln.startswith("#"))
        self.edit(str(rel / M.SOURCES), first + "\n", "")
        self.assertStatus("FAIL", f"{M.SOURCES} differs from git's tree at")

    def test_no_record_fails(self):
        shutil.rmtree(self.copy / M.RECORDS)
        self.assertStatus("FAIL", "no record")


class CheckpointRecord(unittest.TestCase):
    """A record of checkpoint/'s methods crates (build.json "workspace": "checkpoint"), alone in a copy of its inputs."""

    def setUp(self):
        self.rec = record("checkpoint")
        self.rel = self.rec.relative_to(ROOT)
        self.old = superseded("checkpoint")  # the pre-F-1 record, which the build box reproduces
        self.copy = SCRATCH / ("cp-" + self._testMethodName)
        shutil.rmtree(self.copy, ignore_errors=True)
        copy_inputs(self.copy, [self.rec] + self.old)
        # docs/image-ids.md's v0.4.0 section names the LEZ record's guests, which this copy leaves out.
        (self.copy / M.DOC).unlink()

    def tearDown(self):
        shutil.rmtree(self.copy, ignore_errors=True)

    def assertStatus(self, status, contains=None):
        r = run(self.copy)
        self.assertEqual(r.status, status, "\n".join(r.lines))
        if contains:
            self.assertTrue(any(contains in ln for ln in r.lines), f"no line names {contains!r}:\n" + "\n".join(r.lines))
        return r

    def test_the_copy_passes(self):
        r = self.assertStatus("PASS")
        self.assertTrue(any(M.OTHER_BUILD_CHECKPOINT in ln and "3 of 3" in ln for ln in r.lines), r.lines)
        self.assertTrue(any(M.SECOND_MACHINE_CHECKPOINT in ln and "3 of 3" in ln for ln in r.lines), r.lines)
        if self.old:
            # The box built the pre-F-1 guests: held to the superseded record. The separate second-machine record holds
            # the current, post-F-1 guests.
            self.assertTrue(any(M.OTHER_BUILD_CHECKPOINT in ln and f"superseded record {self.old[0].name}" in ln
                                for ln in r.lines), r.lines)

    def test_the_second_machine_rebuild_agrees(self):
        self.assertStatus("PASS", "recorded and rebuilt image ids equal to the current record's")

    def test_the_second_machine_rebuild_id_differs(self):
        p = self.copy / M.SECOND_MACHINE_CHECKPOINT
        row = next(ln.split("\t") for ln in (self.rec / "ids.tsv").read_text().splitlines()
                   if "\tcheckpoint_b_lez040\t" in ln)
        other = row[2][:-1] + ("0" if row[2][-1] != "0" else "1")
        text = p.read_text()
        needle = f"recorded {row[2]}, rebuilt {row[2]}"
        self.assertIn(needle, text)
        p.write_text(text.replace(needle, f"recorded {row[2]}, rebuilt {other}", 1))
        self.assertStatus("FAIL", f"checkpoint_b_lez040: recorded id {row[2]}, rebuilt id {other}")

    def test_the_second_machine_rebuild_missing(self):
        (self.copy / M.SECOND_MACHINE_CHECKPOINT).unlink()
        self.assertStatus("FAIL", f"{M.SECOND_MACHINE_CHECKPOINT}: missing declared cross-check input")

    def test_the_second_machine_rebuild_must_have_exited_0_once(self):
        # k51 L-1: the rebuild command's own status is part of the record, not a line to skip.
        p = self.copy / M.SECOND_MACHINE_CHECKPOINT
        text = p.read_text()
        last = next(ln for ln in text.splitlines() if ln.startswith("exit "))
        self.assertTrue(last.startswith("exit 0 "), last)
        for case, changed, needle in (
                ("nonzero", text.replace(last, "exit 1" + last[len("exit 0"):]), "the rebuild did not exit 0"),
                ("missing", text.replace(last + "\n", ""), "0 exit lines"),
                ("duplicate", text.replace(last, last + "\n" + last), "2 exit lines"),
                ("malformed", text.replace(last, "exit zero"), "the rebuild did not exit 0"),
                ("not last", last + "\n" + text.replace(last + "\n", ""), "the exit line is not the record's last line")):
            with self.subTest(case=case):
                self.assertNotEqual(changed, text)
                p.write_text(changed)
                self.assertStatus("FAIL", needle)
        p.write_text(text)
        self.assertStatus("PASS")

    def test_the_second_machine_rebuild_binary_differs(self):
        p = self.copy / M.SECOND_MACHINE_CHECKPOINT
        text = p.read_text()
        self.assertIn("binary sha256 equal: same", text)
        p.write_text(text.replace("binary sha256 equal: same", "binary sha256 different: DIFFERENT", 1))
        self.assertStatus("FAIL", "second-machine rebuild says binary sha256 different: DIFFERENT")

    # ---- a superseded record (superseded.json) -------------------------------------------------------------------
    def _old(self) -> Path:
        if not self.old:
            self.skipTest("no superseded checkpoint record")
        return self.copy / self.old[0].relative_to(ROOT)

    def _set_superseded(self, rec: Path, **d):
        (rec / M.SUPERSEDED).write_text(json.dumps(d))

    def test_a_superseded_record_without_a_successor(self):
        self._set_superseded(self._old(), by="no-such-record", why="a test")
        self.assertStatus("FAIL", "superseded by 'no-such-record', which names no other record")

    def test_a_superseded_record_naming_itself(self):
        old = self._old()
        self._set_superseded(old, by=old.name, why="a test")
        self.assertStatus("FAIL", "which names no other record")

    def test_a_successor_superseded_itself(self):
        old = self._old()
        self._set_superseded(self.copy / self.rel, by=old.name, why="a test")
        self.assertStatus("FAIL", "which is superseded itself")

    def test_a_malformed_superseded_json(self):
        for text in ('{"by": "x"}', '{"by": "", "why": "w"}', "not json", '["x"]'):
            with self.subTest(text=text):
                (self._old() / M.SUPERSEDED).write_text(text)
                self.assertStatus("FAIL", M.SUPERSEDED)

    def test_a_successor_missing_a_guest(self):
        p = self.copy / self.rel / "ids.tsv"
        lines = p.read_text().splitlines()
        p.write_text("\n".join(ln for ln in lines if "\tsegment_lez040\t" not in ln) + "\n")
        self._old()
        self.assertStatus("FAIL", f"superseded by {self.rec.name}, which does not list segment_lez040")

    def test_without_its_superseded_json_the_old_record_counts_again(self):
        (self._old() / M.SUPERSEDED).unlink()
        r = self.assertStatus("FAIL", "is recorded twice")
        self.assertTrue(any(f"{self.old[0].name}: checkpoint/guests-lez-0-4-0/checkpoint-b/src/main.rs differs" in ln
                            for ln in r.lines), r.lines)

    def test_a_superseded_record_is_held_to_its_commit_not_to_this_tree(self):
        # A change to a guest's source: the current record fails, the superseded one is not compared with this tree.
        self._old()
        p = self.copy / "checkpoint/guests-lez-0-4-0/checkpoint/src/main.rs"
        p.write_bytes(p.read_bytes() + b"\n")
        r = self.assertStatus("FAIL", f"{self.rec.name}: checkpoint/guests-lez-0-4-0/checkpoint/src/main.rs differs")
        self.assertFalse(any(ln.startswith(f"{self.old[0].name}: checkpoint/") for ln in r.lines), r.lines)

    def test_a_superseded_record_naming_a_commit_without_its_inputs(self):
        old = self._old()
        b = old / "build.json"
        d = json.loads(b.read_text())
        d["ferrata_commit"] = "f" * 40  # this clone lacks it: read from its sources.tsv, which it has none of
        b.write_text(json.dumps(d))
        (old / M.SOURCES).unlink(missing_ok=True)
        self.assertStatus("SKIP", "lacks commit")
        (old / M.SOURCES).write_text("# no files\n")
        self.assertStatus("FAIL", "no input of its build at ffffffffffff")

    def test_the_second_machine_record_reproduces_current_without_the_box_record(self):
        # The box matches the pre-F-1 generation, but the parsed second-machine record independently reproduces
        # the current generation. Removing the superseded record therefore does not make the current one unreproduced.
        shutil.rmtree(self._old())
        self.assertStatus("PASS", M.SECOND_MACHINE_CHECKPOINT)

    def _doc_with_checkpoint_rows(self, alter=None) -> None:
        """docs/image-ids.md reduced to its v0.4.0 section's checkpoint/ rows (named `*_lez040`, as their record)."""
        real = (ROOT / M.DOC).read_text()
        rows = [ln for ln in real.split(M.DOC_SECTION, 1)[1].split("\n## ", 1)[0].splitlines()
                if ln.startswith("|") and "_lez040`" in ln]
        self.assertEqual(len(rows), 3, rows)
        if alter:
            rows = [alter(ln) for ln in rows]
        (self.copy / M.DOC).write_text(f"{M.DOC_SECTION}\n\n| Program | Image id | sha256 of the binary | Bytes | "
                                       "sha256 of the user ELF |\n|---|---|---|---:|---|\n" + "\n".join(rows) + "\n")

    def test_the_doc_rows_of_the_checkpoint_guests_agree(self):
        self._doc_with_checkpoint_rows()
        r = self.assertStatus("PASS")
        self.assertTrue(any("3 row(s)" in ln for ln in r.lines), r.lines)

    def test_a_doc_row_of_a_checkpoint_guest_disagrees(self):
        row = next(ln.split("\t") for ln in (self.rec / "ids.tsv").read_text().splitlines()
                   if "\tcheckpoint_b_lez040\t" in ln)
        other = row[2][:-1] + ("0" if row[2][-1] != "0" else "1")
        self._doc_with_checkpoint_rows(lambda ln: ln.replace(row[2], other))
        self.assertStatus("FAIL", f"{M.DOC}: checkpoint_b_lez040: its image id is {other}")

    def test_a_doc_row_of_the_superseded_record_fails(self):
        # The section lists the current record's guests: the pre-F-1 id there is in no current record.
        if not self.old:
            self.skipTest("no superseded checkpoint record")
        new = next(ln.split("\t") for ln in (self.rec / "ids.tsv").read_text().splitlines()
                   if "\tcheckpoint_b_lez040\t" in ln)
        old = next(ln.split("\t") for ln in (self.old[0] / "ids.tsv").read_text().splitlines()
                   if "\tcheckpoint_b_lez040\t" in ln)
        self._doc_with_checkpoint_rows(lambda ln: ln.replace(new[2], old[2]))
        self.assertStatus("FAIL", f"{M.DOC}: checkpoint_b_lez040: its image id is {old[2]} there")

    def test_its_inputs_are_the_guests_and_checkpoint_core(self):
        b = json.loads((self.rec / "build.json").read_text())
        rels = M._inputs(ROOT, b["crates"], "checkpoint")
        for want in ("checkpoint/methods-lez-0-4-0", "checkpoint/methods-segment-lez-0-4-0", "checkpoint/guests-lez-0-4-0/segment",
                     "checkpoint/guests-lez-0-4-0/checkpoint-b", "checkpoint/guests-lez-0-4-0/Cargo.lock",
                     "checkpoint/guests-lez-0-4-0/Cargo.toml", "checkpoint/crates/checkpoint-core",
                     "checkpoint/crates/attestor-core", "checkpoint/Cargo.lock", "scripts/guest-rustc"):
            self.assertIn(want, rels)
        self.assertNotIn("lez/Cargo.lock", rels)

    def test_the_v040_parser_changed(self):
        p = self.copy / "checkpoint/crates/checkpoint-core/src/lez_0_4_0/rule.rs"
        p.write_bytes(p.read_bytes() + b"\n// one more line\n")
        self.assertStatus("FAIL", "checkpoint/crates/checkpoint-core/src/lez_0_4_0/rule.rs differs")

    def test_the_guest_workspace_lockfile_changed(self):
        p = self.copy / "checkpoint/guests-lez-0-4-0/Cargo.lock"
        p.write_bytes(p.read_bytes() + b"\n")
        self.assertStatus("FAIL", "checkpoint/guests-lez-0-4-0/Cargo.lock differs")

    def test_a_guest_source_changed(self):
        p = self.copy / "checkpoint/guests-lez-0-4-0/checkpoint-b/src/main.rs"
        p.write_bytes(p.read_bytes() + b"\n")
        self.assertStatus("FAIL", "checkpoint/guests-lez-0-4-0/checkpoint-b/src/main.rs differs")

    def test_a_cargo_config_added_above_a_build_fails(self):
        # Absent at the record's commit, present now: cargo would read it (a second reviewer's finding).
        for rel in ("checkpoint/.cargo/config.toml", "checkpoint/guests-lez-0-4-0/rust-toolchain.toml"):
            with self.subTest(rel=rel):
                p = self.copy / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("# added after the record's build\n")
                self.assertStatus("FAIL", f"{rel} is in this tree and was not in the build's source")
                p.unlink()

    def test_the_box_build_missing(self):
        # The same for the checkpoint workspace's build on the box.
        p = self.copy / M.OTHER_BUILD_CHECKPOINT
        self.assertTrue(p.is_file())
        p.unlink()
        self.assertStatus("FAIL", f"{M.OTHER_BUILD_CHECKPOINT}: missing declared cross-check input")

    def test_the_box_build_differs(self):
        p = self.copy / M.OTHER_BUILD_CHECKPOINT
        lines = p.read_text().splitlines()
        i = next(k for k, ln in enumerate(lines) if "\tcheckpoint_b_lez040\t" in ln)
        cells = lines[i].split("\t")
        cells[3] = "00" + cells[3][2:]
        lines[i] = "\t".join(cells)
        p.write_text("\n".join(lines) + "\n")
        # held to the record it comes closest to: the superseded one (the other two guests still equal)
        want = f"checkpoint_b_lez040 differs from the build record ({self.old[0].name if self.old else self.rec.name})"
        self.assertStatus("FAIL", want)

    def test_a_crate_not_in_checkpoint_fails(self):
        b = self.copy / self.rel / "build.json"
        d = json.loads(b.read_text())
        d["crates"] = ["methods-rebate"]
        b.write_text(json.dumps(d))
        self.assertStatus("FAIL", "not at checkpoint/methods-rebate/")


class CheckpointPins(unittest.TestCase):
    """`lez040-checkpoint-pins` on a copy of its inputs, each copy with one pin or one fixture field altered."""

    def setUp(self):
        reg = M.PINS_CHECK
        self.copy = SCRATCH / ("pins-" + self._testMethodName)
        shutil.rmtree(self.copy, ignore_errors=True)
        for rel in reg.inputs:
            src = ROOT / rel
            if src.is_dir():
                shutil.copytree(src, self.copy / rel, ignore=shutil.ignore_patterns("target", ".scratch"))
            elif src.is_file():
                (self.copy / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, self.copy / rel)

    def tearDown(self):
        shutil.rmtree(self.copy, ignore_errors=True)

    def status(self):
        return run_check(M.PINS_CHECK, Ctx(root=self.copy, git_dir=ROOT, cache=self.copy / ".scratch"))

    def alter(self, rel: str, old: str, new: str, contains: str):
        p = self.copy / rel
        text = p.read_text()
        self.assertIn(old, text, f"{rel}: the needle is gone")
        p.write_text(text.replace(old, new, 1))
        r = self.status()
        self.assertEqual(r.status, "FAIL", "\n".join(r.lines))
        self.assertTrue(any(contains in ln for ln in r.lines), f"no line names {contains!r}:\n" + "\n".join(r.lines))

    # Before F-1 (the superseded record: the four-key proof, its fixture and suite, the box) and since (the current
    # record: the deploy tool and the template).
    B0 = "0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f"
    A0 = "0xfb78cb9317aa041ca732dc5c5c56073d80539bcac1f193cd0bfe05cfd3bc8b53"
    B = "0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b"
    A = "0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f"
    OTHER = "0x" + "11" * 32

    def test_the_copy_passes(self):
        r = self.status()
        self.assertEqual(r.status, "PASS", "\n".join(r.lines))

    def test_the_suites_constant_moved(self):
        self.alter("vault/test/real/ZoneV040.t.sol", self.B0, self.OTHER, "CHECKPOINT_B_LEZ040_IMAGE_ID")

    def test_the_suite_or_fixture_on_the_post_f1_id_fails(self):
        # The four-key proof was made by the pre-F-1 guest: its suite and fixture pin that one.
        self.alter("vault/test/real/ZoneV040.t.sol", self.B0, self.B, "not the pre-F-1")
        self.setUp()
        self.alter("vault/test/real/fixtures/zone-v040-four-keys.json", f'"imageId": "{self.B0}"',
                   f'"imageId": "{self.B}"', "is not the pre-F-1 checkpoint_b_lez040's")

    def test_the_suites_post_f1_constants_moved(self):
        self.alter("vault/test/real/ZoneV040.t.sol", f"CHECKPOINT_LEZ040_POST_F1_IMAGE_ID =\n        {self.A}",
                   f"CHECKPOINT_LEZ040_POST_F1_IMAGE_ID =\n        {self.A0}", "CHECKPOINT_LEZ040_POST_F1_IMAGE_ID is")
        self.setUp()
        self.alter("vault/test/real/ZoneV040.t.sol", f"CHECKPOINT_B_LEZ040_POST_F1_IMAGE_ID =\n        {self.B}",
                   f"CHECKPOINT_B_LEZ040_POST_F1_IMAGE_ID =\n        {self.OTHER}", "CHECKPOINT_B_LEZ040_POST_F1_IMAGE_ID is")

    def test_the_deploy_tool_on_the_pre_f1_pair_fails(self):
        self.alter("vault/script/deploy_core.py", f'    "checkpoint_b_lez040": "{self.B}",',
                   f'    "checkpoint_b_lez040": "{self.B0}",', f"IDS_31['checkpoint_b_lez040'] is {self.B0}")

    def test_the_refused_pair_moved(self):
        p = self.copy / "vault/script/deploy_core.py"
        self.assertEqual(p.read_text().count(self.A0), 1, "PRE_F1_LEZ040 holds the pre-F-1 rule (A) id once")
        self.alter("vault/script/deploy_core.py", self.A0, self.OTHER, "PRE_F1_LEZ040 is")

    def test_the_superseded_record_is_needed(self):
        for bj in (self.copy / M.RECORDS).glob("*/build.json"):
            if (bj.parent / M.SUPERSEDED).is_file():
                shutil.rmtree(bj.parent)
        r = self.status()
        self.assertEqual(r.status, "FAIL", "\n".join(r.lines))
        self.assertTrue(any("no superseded checkpoint record" in ln for ln in r.lines), r.lines)

    def test_an_earlier_build_of_the_same_programs_is_not_the_generation_before(self):
        # Without the pre-F-1 record, a superseded record with the current ids does not stand in for it.
        old = superseded("checkpoint")
        same = [r for r in old if ids_of(r) == ids_of(record("checkpoint"))]
        self.assertTrue(same and len(same) < len(old), [r.name for r in old])
        for r in old:
            if r not in same:
                shutil.rmtree(self.copy / r.relative_to(ROOT))
        r = self.status()
        self.assertEqual(r.status, "FAIL", "\n".join(r.lines))
        self.assertTrue(any("no superseded checkpoint record" in ln for ln in r.lines), r.lines)

    # ---- the post-F-1 proof (e2e/runs/zone-bridge-v040-f1/checkpoint/, its fixture and suite) -------------------------
    F1_FIXTURE = "vault/test/real/fixtures/zone-bridge-v040-f1.json"
    F1_RUN = "e2e/runs/zone-bridge-v040-f1/checkpoint"

    def fails(self, contains: str):
        r = self.status()
        self.assertEqual(r.status, "FAIL", "\n".join(r.lines))
        self.assertTrue(any(contains in ln for ln in r.lines), f"no line names {contains!r}:\n" + "\n".join(r.lines))

    def json_edit(self, rel: str, change):
        p = self.copy / rel
        d = json.loads(p.read_text())
        change(d)
        p.write_text(json.dumps(d, indent=2))

    @staticmethod
    def flip(h: str, at: int = -1) -> str:
        """`h` with the hex digit at `at` changed (the length kept)."""
        i = at % len(h)
        return h[:i] + ("0" if h[i] != "0" else "1") + h[i + 1:]

    def test_the_post_f1_proof_is_held(self):
        r = self.status()
        self.assertEqual(r.status, "PASS", "\n".join(r.lines))
        self.assertTrue(any(self.F1_RUN in ln and self.F1_FIXTURE in ln for ln in r.lines), r.lines)

    def test_the_post_f1_fixtures_image_and_the_suites_constant(self):
        self.alter(self.F1_FIXTURE, f'"imageId": "{self.B}"', f'"imageId": "{self.B0}"', "imageId")
        self.setUp()
        self.alter(M.CP_F1_SUITE, self.B, self.B0, "CHECKPOINT_B_LEZ040_F1_IMAGE_ID")

    def test_the_post_f1_proofs_image_ids(self):
        for rel in (f"{self.F1_RUN}/prove.json", f"{self.F1_RUN}/receipts/groth16.json"):
            with self.subTest(rel=rel):
                self.setUp()
                self.json_edit(rel, lambda d: d.update(image_id=self.B0))
                self.fails(f"{rel}: image_id")

    def test_the_fixtures_journal_digest_and_seal_are_the_receipts(self):
        # One word of the fixture's journal (its digest moved with it): not the receipts' journal.
        def journal(d):
            d["journal"] = self.flip(d["journal"], 100)
            d["journalSha256"] = "0x" + __import__("hashlib").sha256(bytes.fromhex(d["journal"][2:])).hexdigest()
        self.json_edit(self.F1_FIXTURE, journal)
        self.fails("its journal is not e2e/runs/zone-bridge-v040-f1/checkpoint/receipts/journal.hex")
        self.setUp()
        self.json_edit(f"{self.F1_RUN}/receipts/groth16.json", lambda d: d.update(journal_sha256="00" * 32))
        self.fails("journalSha256 is not e2e/runs/zone-bridge-v040-f1/checkpoint/receipts/groth16.json")
        self.setUp()
        p = self.copy / self.F1_RUN / "receipts/seal.hex"
        p.write_text(self.flip(p.read_text().strip()) + "\n")
        self.fails("its seal is not e2e/runs/zone-bridge-v040-f1/checkpoint/receipts/seal.hex")
        self.setUp()
        self.json_edit(self.F1_FIXTURE, lambda d: d.update(seal="0x" + "ab" * 260))
        self.fails("its seal is not 260 bytes behind")

    def test_the_fixtures_prover_is_its_journals_word_17_and_the_metas(self):
        self.json_edit(self.F1_FIXTURE, lambda d: d.update(prover="0x" + "22" * 20))
        self.fails("journal word 17 is not its prover")
        self.setUp()
        self.json_edit(f"{self.F1_RUN}/zone-25-114-f1.json", lambda d: d.update(prover="0x" + "22" * 20))
        self.fails("zone-25-114-f1.json: prover 0x2222")

    def test_the_metas_journal_is_the_pre_f1_journal_and_the_provers_word(self):
        self.json_edit(f"{self.F1_RUN}/zone-25-114-f1.json", lambda d: d.update(journal=self.flip(d["journal"], 50)))
        self.fails("its journal is not e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.json's followed by")
        self.setUp()
        self.json_edit(f"{self.F1_RUN}/zone-25-114-f1.json", lambda d: d.update(journal_sha256="00" * 32))
        self.fails("journal_sha256 is not the sha256 of its journal")
        self.setUp()
        self.json_edit(f"{self.F1_RUN}/zone-25-114-f1.json", lambda d: d.update(pre_f1_journal_sha256="00" * 32))
        self.fails("pre_f1_journal_sha256 is not")
        self.setUp()
        # The pre-F-1 meta's journal changed: the post-F-1 one no longer extends it.
        self.json_edit(M.CP_F1_PRE_META, lambda d: d.update(journal=self.flip(d["journal"], 60)))
        self.fails("followed by the prover's word")

    def test_the_proven_input_is_the_pre_f1_input_and_the_prover(self):
        self.json_edit(f"{self.F1_RUN}/prove.json", lambda d: d.update(input_sha256="00" * 32))
        self.fails("is not that of e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.input followed by")
        self.setUp()
        self.json_edit(f"{self.F1_RUN}/zone-25-114-f1.json", lambda d: d.update(input_bytes=d["input_bytes"] + 1))
        self.fails("input_bytes")
        self.setUp()
        self.json_edit(f"{self.F1_RUN}/zone-25-114-f1.json", lambda d: d.update(pre_f1_input_sha256="00" * 32))
        self.fails("pre_f1_input_sha256 is not the sha256 of")
        self.setUp()
        p = self.copy / M.CP_F1_PRE_INPUT
        p.write_bytes(p.read_bytes() + b"\0")  # the pre-F-1 input changed: neither digest holds
        self.fails("pre_f1_input_sha256 is not the sha256 of")
        self.setUp()
        self.json_edit(f"{self.F1_RUN}/receipts/prove.json", lambda d: d.update(input_sha256="00" * 32))
        self.fails("receipts/prove.json: its image id or input sha256 is not prove.json's")

    def test_a_seal_that_is_not_hex_fails_without_an_error(self):
        # The Groth16 metadata's seal_bytes is compared with the fixture's seal: an unreadable seal is a problem, not a
        # TypeError in the check.
        self.json_edit(self.F1_FIXTURE, lambda d: d.update(seal="0xzz"))
        self.fails("its seal is not 260 bytes behind")
        r = self.status()
        self.assertFalse(any("Error" in ln or "Traceback" in ln for ln in r.lines), "\n".join(r.lines))

    def test_the_binary_receipts_refuse_corruption(self):
        for name in ("receipt-succinct.bin", "receipt-groth16.bin"):
            with self.subTest(receipt=name):
                self.setUp()
                p = self.copy / self.F1_RUN / "receipts" / name
                data = bytearray(p.read_bytes())
                data[len(data) // 2] ^= 1
                p.write_bytes(data)
                self.fails(f"{name}: sha256")

    def test_the_binary_receipts_refuse_truncation(self):
        for name in ("receipt-succinct.bin", "receipt-groth16.bin"):
            with self.subTest(receipt=name):
                self.setUp()
                p = self.copy / self.F1_RUN / "receipts" / name
                p.write_bytes(p.read_bytes()[:-1])
                self.fails(f"{name}: byte length")

    def test_the_binary_receipts_cannot_be_swapped(self):
        receipts = self.copy / self.F1_RUN / "receipts"
        succinct = receipts / "receipt-succinct.bin"
        groth16 = receipts / "receipt-groth16.bin"
        succinct_data, groth16_data = succinct.read_bytes(), groth16.read_bytes()
        succinct.write_bytes(groth16_data)
        groth16.write_bytes(succinct_data)
        self.fails("receipt-succinct.bin: byte length")

    def test_the_receipt_and_program_metadata_fields_are_checked(self):
        cases = (
            (f"{self.F1_RUN}/prove.json", "program_sha256", "00" * 32, "program_sha256"),
            (f"{self.F1_RUN}/prove.json", "receipt_sha256", "00" * 32, "receipt-succinct.bin: sha256"),
            (f"{self.F1_RUN}/prove.json", "receipt_bytes", 224379, "receipt-succinct.bin: byte length"),
            (f"{self.F1_RUN}/receipts/groth16.json", "receipt_sha256", "00" * 32,
             "receipt-groth16.bin: sha256"),
            (f"{self.F1_RUN}/receipts/groth16.json", "receipt_bytes", 1650, "receipt-groth16.bin: byte length"),
        )
        for rel, key, value, message in cases:
            with self.subTest(relative=rel, key=key):
                self.setUp()
                self.json_edit(rel, lambda d, key=key, value=value: d.update({key: value}))
                self.fails(message)

    def test_the_execution_and_proof_outcomes_are_checked(self):
        cases = (
            (f"{self.F1_RUN}/prove.json", "verifies", False, "verifies"),
            (f"{self.F1_RUN}/prove.json", "journal_equals_native", False, "journal_equals_native"),
            (f"{self.F1_RUN}/exec.json", "user_cycles", 1, "user_cycles"),
            (f"{self.F1_RUN}/receipts/groth16.json", "verifies", False, "verifies"),
        )
        for rel, key, value, message in cases:
            with self.subTest(relative=rel, key=key):
                self.setUp()
                self.json_edit(rel, lambda d, key=key, value=value: d.update({key: value}))
                self.fails(message)

    def test_the_post_f1_proof_is_required(self):
        for rel in (self.F1_FIXTURE, M.CP_F1_SUITE, f"{self.F1_RUN}/receipts/receipt-succinct.bin",
                    f"{self.F1_RUN}/receipts/receipt-groth16.bin", f"{self.F1_RUN}/receipts/seal.hex",
                    M.CP_F1_PRE_INPUT):
            with self.subTest(rel=rel):
                self.setUp()
                (self.copy / rel).unlink()
                self.fails(rel)

    # ---- the post-F-1 rule (A) proof (e2e/runs/zone-v040-rule-a-f1/checkpoint/, its fixture, input and suite) ------
    A_FIXTURE = "vault/test/real/fixtures/zone-v040-rule-a-f1.json"
    A_RUN = "e2e/runs/zone-v040-rule-a-f1/checkpoint"
    A_META = "vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.json"
    A_INPUT = "vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-a-f1.input"

    def test_the_rule_a_proof_is_held(self):
        r = self.status()
        self.assertEqual(r.status, "PASS", "\n".join(r.lines))
        self.assertTrue(any(self.A_RUN in ln and self.A_FIXTURE in ln for ln in r.lines), r.lines)

    def test_the_rule_a_fixtures_image_and_the_suites_constant(self):
        self.alter(self.A_FIXTURE, f'"imageId": "{self.A}"', f'"imageId": "{self.A0}"', "imageId")
        self.setUp()
        self.alter(M.CP_A_F1_SUITE, f"CHECKPOINT_LEZ040_F1_IMAGE_ID =\n        {self.A}",
                   f"CHECKPOINT_LEZ040_F1_IMAGE_ID =\n        {self.A0}", "CHECKPOINT_LEZ040_F1_IMAGE_ID is")

    def test_the_rule_a_proofs_image_ids(self):
        for rel in (f"{self.A_RUN}/prove.json", f"{self.A_RUN}/exec.json", f"{self.A_RUN}/receipts/groth16.json"):
            with self.subTest(rel=rel):
                self.setUp()
                self.json_edit(rel, lambda d: d.update(image_id=self.A0))
                self.fails(f"{rel}: image_id")

    def test_the_rule_a_fixtures_journal_digest_and_seal_are_the_receipts(self):
        def journal(d):
            d["journal"] = self.flip(d["journal"], 100)
            d["journalSha256"] = "0x" + __import__("hashlib").sha256(bytes.fromhex(d["journal"][2:])).hexdigest()
        self.json_edit(self.A_FIXTURE, journal)
        self.fails(f"its journal is not {self.A_RUN}/receipts/journal.hex")
        self.setUp()
        self.json_edit(f"{self.A_RUN}/receipts/groth16.json", lambda d: d.update(journal_sha256="00" * 32))
        self.fails(f"journalSha256 is not {self.A_RUN}/receipts/groth16.json")
        self.setUp()
        p = self.copy / self.A_RUN / "receipts/seal.hex"
        p.write_text(self.flip(p.read_text().strip()) + "\n")
        self.fails(f"its seal is not {self.A_RUN}/receipts/seal.hex")
        self.setUp()
        self.json_edit(self.A_FIXTURE, lambda d: d.update(seal="0x" + "ab" * 260))
        self.fails("its seal is not 260 bytes behind")
        self.setUp()
        self.json_edit(self.A_FIXTURE, lambda d: d.update(seal="0xzz"))
        self.fails("its seal is not 260 bytes behind")
        self.assertFalse(any("Error" in ln or "Traceback" in ln for ln in self.status().lines))

    def test_the_rule_a_fixture_is_the_input_meta_plus_the_proof(self):
        for change in (lambda d: d.update(tipId=25), lambda d: d.update(extra=1), lambda d: d.pop("keys"),
                       lambda d: d.pop("_proof")):
            with self.subTest(change=change):
                self.setUp()
                self.json_edit(self.A_FIXTURE, change)
                self.fails("word for word plus")
        self.setUp()
        self.json_edit(self.A_META, lambda d: d.update(kind="checkpoint-b"))
        self.fails("kind and guest are not checkpoint-a and checkpoint_lez040")

    def test_the_rule_a_prover_is_journal_word_17_and_the_inputs_end(self):
        self.json_edit(self.A_FIXTURE, lambda d: d.update(prover="0x" + "22" * 20))
        self.fails("journal word 17 is not its prover")
        self.setUp()
        p = self.copy / self.A_INPUT
        data = bytearray(p.read_bytes())
        data[-1] ^= 1
        p.write_bytes(data)
        self.fails("does not end with the prover's 20 bytes")
        self.assertTrue(any("is not the meta's inputSha256" in ln for ln in self.status().lines))

    def test_the_rule_a_metas_digests_of_the_rule_input_and_journal(self):
        for key, message in (("preF1InputSha256", "preF1InputSha256 is not"),
                             ("preF1JournalSha256", "preF1JournalSha256 is not"),
                             ("inputSha256", "is not the meta's inputSha256")):
            with self.subTest(key=key):
                self.setUp()
                # The fixture moves with the meta, so only the digest's own check can fail.
                for rel in (self.A_META, self.A_FIXTURE):
                    self.json_edit(rel, lambda d, key=key: d.update({key: "0x" + "00" * 32}))
                self.fails(message)

    def test_the_rule_a_binary_receipts_refuse_corruption_and_truncation(self):
        for name in ("receipt-succinct.bin", "receipt-groth16.bin"):
            for how in ("corrupt", "truncate"):
                with self.subTest(receipt=name, how=how):
                    self.setUp()
                    p = self.copy / self.A_RUN / "receipts" / name
                    data = bytearray(p.read_bytes())
                    if how == "corrupt":
                        data[len(data) // 2] ^= 1
                    else:
                        data = data[:-1]
                    p.write_bytes(data)
                    self.fails(f"{name}: " + ("sha256" if how == "corrupt" else "byte length"))

    def test_the_rule_a_execution_and_proof_records_are_checked(self):
        cases = (
            (f"{self.A_RUN}/prove.json", "verifies", False, "verifies"),
            (f"{self.A_RUN}/prove.json", "program_sha256", "00" * 32, "program_sha256"),
            (f"{self.A_RUN}/receipts/prove.json", "wall_s", 1.0, "is not e2e/runs/zone-v040-rule-a-f1/checkpoint/prove.json"),
            (f"{self.A_RUN}/exec.json", "user_cycles", 1, "user_cycles"),
            (f"{self.A_RUN}/exec.json", "po2", [20, 20, 20, 20, 20], "po2 is not"),
            (f"{self.A_RUN}/exec.json", "journal_bytes", 544, "journal_bytes"),
            (f"{self.A_RUN}/receipts/groth16.json", "selector", "0x73c457ba", "selector"),
        )
        for rel, key, value, message in cases:
            with self.subTest(relative=rel, key=key):
                self.setUp()
                self.json_edit(rel, lambda d, key=key, value=value: d.update({key: value}))
                self.fails(message)

    def test_the_rule_a_proof_is_required_and_a_list_is_no_record(self):
        for rel in (self.A_FIXTURE, M.CP_A_F1_SUITE, self.A_INPUT, f"{self.A_RUN}/receipts/receipt-groth16.bin",
                    f"{self.A_RUN}/receipts/seal.hex", f"{self.A_RUN}/exec.json"):
            with self.subTest(rel=rel):
                self.setUp()
                (self.copy / rel).unlink()
                self.fails(rel)
        self.setUp()
        (self.copy / self.A_FIXTURE).write_text("[]")
        self.fails(f"{self.A_FIXTURE}: is not a JSON object")

    def test_a_json_null_is_no_record_in_either_proof(self):
        # Before, a file holding JSON null ended the comparison early and the check reported nothing.
        for rel in (self.A_FIXTURE, self.A_META, f"{self.A_RUN}/prove.json", f"{self.A_RUN}/receipts/prove.json",
                    f"{self.A_RUN}/exec.json", f"{self.A_RUN}/receipts/groth16.json", self.F1_FIXTURE,
                    f"{self.F1_RUN}/zone-25-114-f1.json", f"{self.F1_RUN}/prove.json",
                    f"{self.F1_RUN}/receipts/prove.json", f"{self.F1_RUN}/exec.json",
                    f"{self.F1_RUN}/receipts/groth16.json", M.CP_F1_PRE_META):
            with self.subTest(rel=rel):
                self.setUp()
                (self.copy / rel).write_text("null")
                self.fails(f"{rel}: is not a JSON object")

    def test_a_program_digest_that_is_not_a_string_fails_without_an_error(self):
        for rel in (f"{self.A_RUN}/prove.json", f"{self.F1_RUN}/prove.json"):
            with self.subTest(rel=rel):
                self.setUp()
                self.json_edit(rel, lambda d: d.update(program_sha256=["00" * 32]))
                self.fails(f"{rel}: program_sha256")
                self.assertFalse(any("Error" in ln or "Traceback" in ln for ln in self.status().lines))

    def test_the_rule_a_metas_fields_are_the_journals_words(self):
        # The same change in the meta and the fixture (so the fixture is still the meta plus the proof): only the
        # comparison with the journal's words can fail.
        for key, value, word in (("tipId", 25, 13), ("n", 5, 15), ("t", 2, 16), ("burnCount", 1, 9),
                                 ("tipHash", "0x" + "11" * 32, 14), ("parentState", "0x" + "22" * 32, 6),
                                 ("newState", "0x" + "33" * 32, 7), ("lezConfigId", "0x" + "44" * 32, 3),
                                 ("tipId", 1 << 300, 13), ("tipId", -1, 13), ("burnCount", False, 9),
                                 ("n", True, 15), ("tipHash", None, 14), ("tipHash", "0x" + "AB" * 32, 14)):
            with self.subTest(key=key, value=value):
                self.setUp()
                for rel in (self.A_META, self.A_FIXTURE):
                    self.json_edit(rel, lambda d, key=key, value=value: d.update({key: value}))
                self.fails(f"{key} {value!r} is not the journal's word {word}")
                self.assertFalse(any("Error" in ln or "Traceback" in ln for ln in self.status().lines))

    def test_the_rule_a_fixture_equals_the_meta_type_for_type(self):
        # JSON false equals 0 in Python: the fixture must hold the meta's own values, not equal ones of another type.
        self.json_edit(self.A_FIXTURE, lambda d: d.update(burnCount=False))
        self.fails("word for word plus")

    def test_the_rule_a_hex_is_as_the_writers_write_it(self):
        # Foundry's parseJsonBytes reads "0x" and hex pairs; a seal or journal in another spelling is refused here too.
        seal = json.loads((self.copy / self.A_FIXTURE).read_text())["seal"]
        for bad in (seal[2:], "0x" + seal[2:].upper(), "0x" + " ".join(seal[i:i + 2] for i in range(2, len(seal), 2))):
            with self.subTest(seal=bad[:12]):
                self.setUp()
                self.json_edit(self.A_FIXTURE, lambda d, bad=bad: d.update(seal=bad))
                self.fails("its seal is not 260 bytes behind")
        self.setUp()
        for rel in (self.A_META, self.A_FIXTURE):  # the same spelling in both: only the hex check can fail
            self.json_edit(rel, lambda d: d.update(journal="0x" + d["journal"][2:].upper()))
        self.fails("its journal is not 18 words")

    def test_malformed_records_are_problems_not_errors(self):
        # A segment count that would size a huge list, and JSON nested past the recursion limit.
        self.json_edit(f"{self.F1_RUN}/exec.json", lambda d: d.update(segments=1 << 64))
        self.fails("po2 is not one power of 20 per recorded segment")
        self.assertFalse(any("Error" in ln or "Traceback" in ln for ln in self.status().lines))
        for rel in (f"{self.A_RUN}/exec.json", f"{self.F1_RUN}/exec.json"):
            with self.subTest(rel=rel):
                self.setUp()
                (self.copy / rel).write_text("[" * 100_000 + "]" * 100_000)
                # Refused as a problem naming the file, never a traceback: a Python whose parser stops at the
                # recursion limit says RecursionError; one that parses the nesting finds no JSON object.
                r = self.status()
                self.assertEqual(r.status, "FAIL", "\n".join(r.lines))
                named = [ln for ln in r.lines if ln.startswith(f"{rel}: ")]
                self.assertTrue(any("RecursionError" in ln or "is not a JSON object" in ln for ln in named),
                                "\n".join(r.lines))
                self.assertFalse(any("Traceback" in ln for ln in r.lines), "\n".join(r.lines))

    def test_the_rule_a_suites_other_programs_are_the_records(self):
        self.alter(M.CP_A_F1_SUITE, f"CHECKPOINT_LEZ040_PRE_F1_IMAGE_ID =\n        {self.A0}",
                   f"CHECKPOINT_LEZ040_PRE_F1_IMAGE_ID =\n        {self.OTHER}", "CHECKPOINT_LEZ040_PRE_F1_IMAGE_ID is")
        self.setUp()
        self.alter(M.CP_A_F1_SUITE, f"CHECKPOINT_B_LEZ040_F1_IMAGE_ID =\n        {self.B}",
                   f"CHECKPOINT_B_LEZ040_F1_IMAGE_ID =\n        {self.B0}", "CHECKPOINT_B_LEZ040_F1_IMAGE_ID is")

    def test_the_deploy_tools_pair_moved(self):
        self.alter("vault/script/deploy_core.py", self.A, self.OTHER, "IDS_31['checkpoint_lez040'] is")

    def refused(self, appended: str, contains: str, rel: str = "vault/script/deploy_core.py"):
        p = self.copy / rel
        p.write_text(p.read_text() + appended)
        r = self.status()
        self.assertEqual(r.status, "FAIL", "\n".join(r.lines))
        self.assertTrue(any(contains in ln for ln in r.lines), f"no line names {contains!r}:\n" + "\n".join(r.lines))

    def test_a_later_assignment_moves_the_deploy_tools_pair(self):
        # The literal stays; what the tool uses is another (a second reviewer's surviving mutation, round 4).
        self.refused(f'\nIDS_31["checkpoint_b_lez040"] = "{self.OTHER}"\n', "IDS_31 changed, aliased or passed on")

    def test_an_override_under_the_tools_module_name(self):
        # Round 5: only when imported as the tool imports it (`import deploy_core`).
        self.refused(f'\nif __name__ == "deploy_core":\n    IDS_31["checkpoint_b_lez040"] = "{self.OTHER}"\n',
                     "IDS_31 changed, aliased or passed on")

    def test_an_update_call_an_alias_and_a_second_assignment(self):
        for appended in (f'\nIDS_31.update(checkpoint_b_lez040="{self.OTHER}")\n', "\n_ids = IDS_31\n",
                         f'\nIDS_31 = {{"checkpoint_b_lez040": "{self.OTHER}"}}\n'):
            with self.subTest(appended=appended):
                self.setUp()
                self.refused(appended, "deploy_core.py:")

    def test_dynamic_access_to_the_modules_names(self):
        for appended, name in (("\nglobals()['IDS' + '_31']['checkpoint_b_lez040'] = '0x'\n", "globals"),
                               ("\nimport sys\nsys.modules[__name__].IDS_31.clear()\n", ".modules"),
                               ("\nimport deploy_core\ndeploy_core.IDS_31.clear()\n", ".IDS_31")):
            with self.subTest(name=name):
                self.setUp()
                self.refused(appended, name)

    def test_reflective_routes_reviewer_round_6(self):
        # Round 6's two reproduced bypasses and a function alias: refused, whatever the alias or string pieces.
        for rel, appended, name in (
                ("vault/script/deploy_core.py",
                 "\nfrom builtins import globals as g\ng()['IDS' + '_31']['checkpoint_b_lez040'] = '0x'\n", "from builtins"),
                ("vault/script/deploy_core.py", "\ndef f():\n    pass\nf.__globals__['IDS' + '_31'].clear()\n",
                 ".__globals__"),
                ("vault/script/deploy_core.py", "\nimport operator as o\n", "import operator"),
                ("vault/script/deploy_sepolia.py", "\ncore.__dict__['IDS' + '_31']['checkpoint_b_lez040'] = '0x'\n",
                 "deploy_sepolia.py line"),
                ("vault/script/deploy_sepolia.py", "\nimport importlib\n", "import importlib")):
            with self.subTest(name=name):
                self.setUp()
                self.refused(appended, name, rel=rel)

    def test_a_key_given_twice_and_an_id_not_hex(self):
        p = self.copy / "vault/script/deploy_core.py"
        text = p.read_text()
        p.write_text(text.replace(f'    "checkpoint_lez040": "{self.A}",',
                                  f'    "checkpoint_lez040": "{self.A}",\n    "checkpoint_lez040": "{self.OTHER}",', 1))
        r = self.status()
        self.assertEqual(r.status, "FAIL")
        self.assertTrue(any("gives 'checkpoint_lez040' twice" in ln for ln in r.lines), r.lines)
        p.write_text(text.replace(self.A, self.A.upper().replace("0X", "0x"), 1))
        r = self.status()
        self.assertEqual(r.status, "FAIL")
        self.assertTrue(any("not 0x and 64 lowercase hex digits" in ln for ln in r.lines), r.lines)

    def test_the_deploy_tool_naming_the_pins(self):
        self.refused('\ncore.IDS_31["checkpoint_b_lez040"] = "0x"\n', "deploy_sepolia.py names IDS_31",
                     rel="vault/script/deploy_sepolia.py")

    def test_the_module_is_read_not_run(self):
        # Round 5: loading it ran it; an exit at its end ended the check with status 0. Read, it changes nothing.
        p = self.copy / "vault/script/deploy_core.py"
        p.write_text(p.read_text() + "\nimport os\nos._exit(0)\n")
        r = self.status()
        self.assertEqual(r.status, "PASS", "\n".join(r.lines))
        self.assertTrue(any("deploy_core.py" in ln for ln in r.lines), r.lines)

    def test_a_deploy_tool_that_does_not_parse(self):
        self.refused("\ndef (\n", "does not parse")

    def test_the_template_moved(self):
        self.alter("vault/script/params/sepolia-v040.template.json", self.B, self.OTHER, "checkpointImageIdB")

    def test_the_fixtures_image_moved(self):
        self.alter("vault/test/real/fixtures/zone-v040-four-keys.json", f'"imageId": "{self.B0}"',
                   f'"imageId": "{self.OTHER}"', "imageId")

    def test_a_fixture_field_moved(self):
        p = self.copy / "vault/test/real/fixtures/zone-v040-four-keys.json"
        d = json.loads(p.read_text())
        d["tipId"] = d["tipId"] + 1
        p.write_text(json.dumps(d))
        r = self.status()
        self.assertEqual(r.status, "FAIL")
        self.assertTrue(any("tipId differs" in ln for ln in r.lines), r.lines)

    def test_the_input_changed(self):
        p = self.copy / "vault/test/real/inputs/zone-v040-four-keys-1/cp-lez040-b.input"
        p.write_bytes(p.read_bytes() + b"\0")
        r = self.status()
        self.assertEqual(r.status, "FAIL")
        self.assertTrue(any("cp-lez040-b.input: sha256" in ln for ln in r.lines), r.lines)

    def test_the_seal_is_not_the_proofs(self):
        p = self.copy / "checkpoint/results/lez-0-4-0/proof-four-keys/seal.hex"
        t = p.read_text().strip()
        p.write_text(t[:-1] + ("0" if t[-1] != "0" else "1") + "\n")
        r = self.status()
        self.assertEqual(r.status, "FAIL")
        self.assertTrue(any("its seal is not" in ln for ln in r.lines), r.lines)


class CompareRebuild(unittest.TestCase):
    """scripts/reproduce/compare_lez040_ids.py, which lez040-image-ids-rebuild's script ends with."""

    HEAD = "workspace\tname\timage_id\tsha256_bin\tbytes_bin\tsha256_user_elf\tr0vm_id\n"

    def compare(self, recorded: list, rebuilt: list):
        import subprocess
        d = SCRATCH / "compare"
        d.mkdir(parents=True, exist_ok=True)
        (d / "rec.tsv").write_text(self.HEAD + "".join("\t".join(r) + "\n" for r in recorded))
        (d / "got.tsv").write_text(self.HEAD + "".join("\t".join(r) + "\n" for r in rebuilt))
        p = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/reproduce/compare_lez040_ids.py"),
                            str(d / "rec.tsv"), str(d / "got.tsv"), "t"], capture_output=True, text=True)
        shutil.rmtree(d, ignore_errors=True)
        return p.returncode, p.stdout

    def row(self, name="ferrata_rebate", img="0x" + "ab" * 32, sha="cd" * 32):
        return ["lez", name, img, sha, "1", "ef" * 32, "= id"]

    def test_equal(self):
        rc, out = self.compare([self.row()], [self.row()])
        self.assertEqual(rc, 0, out)
        self.assertIn("same", out)

    def test_another_id(self):
        rc, out = self.compare([self.row()], [self.row(img="0x" + "ac" * 32)])
        self.assertEqual(rc, 1, out)
        self.assertIn("DIFFERENT", out)

    def test_another_binary(self):
        rc, out = self.compare([self.row()], [self.row(sha="ce" * 32)])
        self.assertEqual(rc, 1, out)
        self.assertIn("binary sha256 different", out)

    def test_not_rebuilt(self):
        rc, out = self.compare([self.row(), self.row(name="ferrata_lez_class")], [self.row()])
        self.assertEqual(rc, 1, out)
        self.assertIn("ferrata_lez_class: recorded", out)
        self.assertIn("not rebuilt", out)

    def test_empty_record(self):
        rc, out = self.compare([], [self.row()])
        self.assertEqual(rc, 1, out)


if __name__ == "__main__":
    unittest.main()
