#!/usr/bin/env python3
"""Tamper tests for lez040-rc5 and its C20 catalogue rules (offline, standard library only)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lez040  # noqa: E402,F401
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lez040-rc5-tests"
RECORD = "docs/port-v0.4.0/lez-rc5.json"
PORT = "docs/port-v0.4.0.md"
INSTALL = "deploy/testnet/install.sh"
LEZ_RS = "cli/src/lez.rs"
PULL_URL = "https://github.com/logos-blockchain/logos-execution-zone/pull/"


def _replace(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != count:
        raise AssertionError(f"{path}: expected {count} of {old!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def _change_record(root: Path, edit) -> None:
    path = root / RECORD
    record = json.loads(path.read_text(encoding="utf-8"))
    edit(record)
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


class Lez040Rc5TamperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.check = REGISTRY["lez040-rc5"]
        cls.catalogue = REGISTRY["lez040-catalogue"]

    def _copy(self, registered, destination: Path) -> Path:
        rels = list(registered.inputs)
        if registered is self.check:  # an extra checked-tree file: the FFI-call tamper case adds its call here
            rels.append(LEZ_RS)
        else:  # paths named by tested rows' commands, as in the existing catalogue tamper tests
            text = (ROOT / PORT).read_text(encoding="utf-8")
            for _, status, evidence in checks_lez040._catalogue_rows(text):
                if status == "tested on v0.4.0":
                    for command in checks_lez040._tested_commands(evidence):
                        rels += [word for word in command.split() if "/" in word and (ROOT / word).exists()]
            shells = subprocess.run(["git", "ls-files", "*.sh"], cwd=ROOT, capture_output=True, text=True, check=True)
            rels += shells.stdout.splitlines()
        for rel in dict.fromkeys(rels):
            source, target = ROOT / rel, destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        return destination

    def _run(self, registered, root: Path = ROOT):
        return run_check(registered, Ctx(root=root, git_dir=ROOT))

    def _altered(self, registered, edit, contains: str):
        with tempfile.TemporaryDirectory(prefix=registered.id + "-", dir=SCRATCH) as temporary:
            root = self._copy(registered, Path(temporary))
            edit(root)
            result = self._run(registered, root)
        self.assertEqual(result.status, "FAIL", f"alteration was not detected: {result.lines}")
        self.assertTrue(any(contains.lower() in line.lower() for line in result.lines),
                        f"no line names {contains!r}: {result.lines}")

    def _record_fail(self, edit, contains: str):
        self._altered(self.check, lambda root: _change_record(root, edit), contains)

    def test_01_real_tree_passes_rc5_and_catalogue(self):
        for registered in (self.check, self.catalogue):
            with self.subTest(check=registered.id):
                result = self._run(registered)
                self.assertEqual(result.status, "PASS", result.lines)

    def test_02_minimal_rc5_copy_passes(self):
        with tempfile.TemporaryDirectory(prefix="clean-", dir=SCRATCH) as temporary:
            result = self._run(self.check, self._copy(self.check, Path(temporary)))
        self.assertEqual(result.status, "PASS", result.lines)
        self.assertTrue(any("4 Ferrata files scanned" in line for line in result.lines), result.lines)

    def test_10_rc5_marked_not_a_prerelease(self):
        def edit(record):
            record["releases"]["v0.4.0-rc5"]["isPrerelease"] = False
        self._record_fail(edit, "v0.4.0-rc5 isPrerelease")

    def test_11_main_moved_to_another_commit(self):
        self._record_fail(lambda record: record["branches"].update(main="1" * 40), "main branch head")

    def test_12_a_commit_is_dropped(self):
        self._record_fail(lambda record: record["compare"]["commits"].pop(0), "compare ahead_by")

    def test_13_pull_merge_commit_is_outside_the_range(self):
        def edit(record):
            record["pulls"][0]["merge_commit"] = "2" * 40
        self._record_fail(edit, "#1157 merge_commit")

    def test_14_notes_link_a_fifth_pull(self):
        def edit(record):
            record["releases"]["v0.4.0-rc5"]["notes"] += "\n" + PULL_URL + "1162"
        self._record_fail(edit, "rc5 notes pull links")

    def test_15_c20_status_building(self):
        old = " | not ported | `docs/port-v0.4.0/lez-rc5.json`"
        new = " | building | `docs/port-v0.4.0/lez-rc5.json`"
        self._altered(self.check, lambda root: _replace(root / PORT, old, new), "C20 status")

    def test_16_a_pull_link_is_removed_from_c20(self):
        old = f"[#1157]({PULL_URL}1157)"
        self._altered(self.check, lambda root: _replace(root / PORT, old, "#1157"), "C20 pull links")

    def test_17_one_word_changed_inside_a_quotation(self):
        old = "No source changes were needed, and the deployment-settings format is unchanged between rc.2 and rc.4."
        new = "No sources changes were needed, and the deployment-settings format is unchanged between rc.2 and rc.4."
        self._altered(self.check, lambda root: _replace(root / PORT, old, new), "C20 quotation absent")

    def test_18_an_undecided_changed_file_is_added(self):
        def edit(record):
            record["compare"]["files"].append({"filename": "lez/wallet/src/lib.rs", "status": "modified"})
        self._record_fail(edit, "lez/wallet/src/lib.rs, which no class of C20 decides")

    def test_19_an_ffi_setup_call_is_added_to_the_cli(self):
        def edit(root):
            with (root / LEZ_RS).open("a", encoding="utf-8") as source:
                source.write("\n// " + "sequencer_ffi_" + "setup(handle);\n")
        self._altered(self.check, edit, LEZ_RS + ": contains forbidden core FFI call")

    def test_20_install_fee_reserve_is_set_to_12(self):
        old = 'c["bedrock_config"]["priority_fee_percent"] = 900'
        new = 'c["bedrock_config"]["priority_fee_percent"] = 12'
        self._altered(self.check, lambda root: _replace(root / INSTALL, old, new), "at least 150")

    def test_21_latest_release_is_another(self):
        self._record_fail(lambda record: record.update(latest_release="v0.4.0-rc5"), "latest release")

    def test_22_devnet_reserve_differs_from_the_row(self):
        def edit(record):
            record["v040_devnet_sequencer_config"]["bedrock_config"]["stale_refund_slots"] = 0
        self._record_fail(edit, "devnet reserve as recorded")

    def test_23_zone_script_starts_elsewhere(self):
        old = "lez/configs/docker-all-in-one/devnet"
        self._altered(self.check, lambda root: _replace(root / "checkpoint/attestor/zone-v040.sh", old, "lez/configs/other"),
                      "does not start from")

    def test_30_catalogue_not_ported_row_without_pull_links(self):
        def edit(root):
            path = root / PORT
            text = path.read_text(encoding="utf-8")
            for number in (1157, 1159, 1160, 1161):
                text = text.replace(f"[#{number}]({PULL_URL}{number})", f"#{number}")
            path.write_text(text, encoding="utf-8")
        self._altered(self.catalogue, edit, "not ported, but no LEZ pull request is linked")

    def test_31_catalogue_record_read_by_no_other_lez040_check(self):
        def edit(root):
            other = "docs/port-v0.4.0/lez-rc5-unread.json"
            _replace(root / PORT, f"`{RECORD}`", f"`{other}`")
            shutil.copy2(ROOT / RECORD, root / other)
        self._altered(self.catalogue, edit, "is in no other lez040 check's inputs")


if __name__ == "__main__":
    unittest.main(verbosity=2)
