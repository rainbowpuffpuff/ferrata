#!/usr/bin/env python3
"""check_manifests.py on this tree (no difference) and on copies of the four manifests with one thing changed: each
change a later edit of lez/wire or lez/bridge-wire could make without the mirror following must be reported.

    python3 -I fuzz/programs-lez040/test_check_manifests.py
"""
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("check_manifests", HERE / "check_manifests.py")
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)
FILES = ("lez/wire/Cargo.toml", "lez/bridge-wire/Cargo.toml",
         f"{cm.MIRRORS}/v040-wire/wire/Cargo.toml", f"{cm.MIRRORS}/v040-wire/bridge-wire/Cargo.toml")


class CheckManifests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="check-manifests-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        for rel in FILES:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(cm.ROOT / rel, self.root / rel)

    def edit(self, rel, old, new):
        p = self.root / rel
        text = p.read_text()
        self.assertIn(old, text)
        p.write_text(text.replace(old, new, 1))

    def assert_reported(self, fragment):
        found = cm.problems(self.root)
        self.assertTrue(any(fragment in p for p in found), f"{fragment!r} not in {found}")

    def test_the_tree_agrees(self):
        self.assertEqual(cm.problems(), [])
        self.assertEqual(cm.problems(self.root), [])

    def test_a_release_candidate_selection_is_read_as_v040(self):
        # lez/ as committed names upstream/lez-v0.4.0-rc1/; any tag reads as the v0.4.0 selection
        self.edit("lez/wire/Cargo.toml", "upstream/lez-v0.4.0-rc1/", "upstream/lez-v0.4.0-rc3/")
        self.assertEqual(cm.problems(self.root), [])

    def test_a_version_changed_in_lez(self):
        self.edit("lez/wire/Cargo.toml", 'borsh = { version = "=1.6.1"', 'borsh = { version = "=1.6.2"')
        self.assert_reported("v040-wire/wire/Cargo.toml: borsh")

    def test_a_feature_enabled_in_lez(self):
        self.edit("lez/bridge-wire/Cargo.toml", 'ferrata-bridge-core = { path = "../../bridge/crates/ferrata-bridge-core", '
                  'default-features = false }', 'ferrata-bridge-core = { path = "../../bridge/crates/ferrata-bridge-core", '
                  'default-features = false, features = ["std"] }')
        self.assert_reported("v040-wire/bridge-wire/Cargo.toml: ferrata-bridge-core")

    def test_a_dependency_added_in_lez(self):
        self.edit("lez/wire/Cargo.toml", 'sha2 = { version = "0.10", default-features = false }',
                  'sha2 = { version = "0.10", default-features = false }\nhex = "0.4"')
        self.assert_reported("dependency hex is in only one")

    def test_a_table_added_in_lez(self):
        p = self.root / "lez/bridge-wire/Cargo.toml"
        p.write_text(p.read_text() + '\n[features]\nstd = []\n')
        self.assert_reported("[features] is not lez/bridge-wire's")

    def test_a_path_to_another_crate(self):
        self.edit(f"{cm.MIRRORS}/v040-wire/bridge-wire/Cargo.toml", 'ferrata-lez-wire = { path = "../wire" }',
                  'ferrata-lez-wire = { path = "../../../../lez/wire" }')
        self.assert_reported("ferrata-lez-wire names ../../../../lez/wire")

    def test_another_lee_core(self):
        self.edit(f"{cm.MIRRORS}/v040-wire/wire/Cargo.toml", "upstream/lez-v0.4.0/", "upstream/lez-v0.4.0-rc3/")
        self.assert_reported("lee_core names")

    def test_a_lib_elsewhere(self):
        self.edit(f"{cm.MIRRORS}/v040-wire/wire/Cargo.toml", 'path = "../../../../lez/wire/src/lib.rs"',
                  'path = "../../../../lez/bridge-wire/src/lib.rs"')
        self.assert_reported("[lib] path")

    def test_a_package_field(self):
        self.edit("lez/wire/Cargo.toml", 'edition = "2021"', 'edition = "2024"')
        self.assert_reported("package.edition")


if __name__ == "__main__":
    unittest.main()
