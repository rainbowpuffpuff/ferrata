#!/usr/bin/env python3
"""The fidelity crates' own sources point at real files: every include_str!/include_bytes! and #[path] literal, every
concat!(env!("CARGO_MANIFEST_DIR"), "...") the tests and binaries build, and the path dependencies of their
Cargo.tomls (which is what says the 0-4-1 crate's differential really decodes with LEZ v0.4.1's own `common`, and the
0-4-0 crate's with v0.4.0's). A path a level off — as one was, pointing past the repository's root — is a compile
error the first build hits, far from where it was written; here it is caught before anything is built.

    python3 -I checkpoint/test_fidelity_crates.py
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CRATES = ("fidelity-lez-0-4-0", "fidelity-lez-0-4-1")

INCLUDE = re.compile(r'(?:include_str|include_bytes)!\("([^"]+)"\)')
MANIFEST = re.compile(r'concat!\(\s*env!\("CARGO_MANIFEST_DIR"\),\s*"([^"]+)"\)')
MOD_PATH = re.compile(r'#\[path = "([^"]+)"\]')
DEP_PATH = re.compile(r'path = "([^"]+)"')


def sources(crate):
    for root, _, names in os.walk(os.path.join(HERE, crate)):
        for name in names:
            if name.endswith(".rs"):
                yield os.path.join(root, name)


class Files(unittest.TestCase):
    def test_included_and_shared_files_exist(self):
        for crate in CRATES:
            for path in sources(crate):
                with open(path) as f:
                    text = f.read()
                where = os.path.dirname(path)
                # include_str! and #[path] are relative to the file; CARGO_MANIFEST_DIR to the crate
                for pattern, base in ((INCLUDE, where), (MOD_PATH, where), (MANIFEST, os.path.join(HERE, crate))):
                    for literal in pattern.findall(text):
                        resolved = os.path.normpath(os.path.join(base, literal.lstrip("/")))
                        with self.subTest(crate=crate, file=os.path.relpath(path, HERE), literal=literal):
                            self.assertTrue(os.path.isfile(resolved), f"{literal} resolves to no file ({resolved})")
                            self.assertGreater(os.path.getsize(resolved), 0, literal)

    def test_path_dependencies_exist(self):
        for crate in CRATES:
            with open(os.path.join(HERE, crate, "Cargo.toml")) as f:
                text = f.read()
            for literal in DEP_PATH.findall(text):
                resolved = os.path.normpath(os.path.join(HERE, crate, literal))
                with self.subTest(crate=crate, literal=literal):
                    self.assertTrue(os.path.isdir(resolved), f"{literal} resolves to no directory ({resolved})")

    def test_builds_stay_in_checkpoint_target(self):
        # a plain `cargo test` in a crate of its own writes target/ beside it, which .gitignore does not cover
        # (only /checkpoint/target is ignored): both crates keep their builds there, as .cargo/config.toml says
        for crate in CRATES:
            with open(os.path.join(HERE, crate, ".cargo", "config.toml")) as f:
                text = f.read()
            with self.subTest(crate=crate):
                self.assertIn('target-dir = "../target"', text)
            self.assertFalse(os.path.isdir(os.path.join(HERE, crate, "target")), crate)

    def test_the_differential_decodes_with_each_tags_own_tree(self):
        # the crates share their source by #[path]; what differs is the LEZ tree their `common` and `lee_core` point
        # at, which is the decoder the differential runs (borsh::from_slice::<common::block::Block>)
        for crate, tag in (("fidelity-lez-0-4-0", "v0.4.0"), ("fidelity-lez-0-4-1", "v0.4.1")):
            with open(os.path.join(HERE, crate, "Cargo.toml")) as f:
                text = f.read()
            for dep, suffix in (("common", "/lez/common"), ("lee_core", "/lee/state_machine/core")):
                want = f"upstream/lez-{tag}{suffix}"
                with self.subTest(crate=crate, dep=dep):
                    self.assertIn(want, text, f"{crate}: {dep} does not depend on LEZ {tag}'s own tree")
        # the shared source of the 0-4-1 crate is the 0-4-0 crate's own lib.rs (not a copy of its own)
        with open(os.path.join(HERE, "fidelity-lez-0-4-1", "src", "lib.rs")) as f:
            self.assertIn('#[path = "../../fidelity-lez-0-4-0/src/lib.rs"]', f.read())


if __name__ == "__main__":
    unittest.main(verbosity=1)
