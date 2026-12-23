#!/usr/bin/env python3
"""Offline checks of what a Mac package needs: `python3 -I modules/scripts/test_mac_package.py`.

- pack-guests.py and stage-updater.sh: the LEZ programs built on Linux reach the updater module's build unchanged, with
  their ids, from a packed folder as from risc0-build's own output.
- macho-unbound.py: a Mac library with a name that belongs to no library is refused, in a .dylib and in an .lgx.

No build, no network, nothing written outside a temporary folder.
"""
import contextlib
import importlib.util
import io
import json
import pathlib
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_").removesuffix(".py"), HERE / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


packer, macho = load("pack-guests.py"), load("macho-unbound.py")


def methods_rs(folder, programs):
    """risc0-build's output for {NAME: (bytes, id words)}: the programs somewhere else, named by absolute paths."""
    built = folder / "target" / "riscv-guest"
    built.mkdir(parents=True)
    lines = []
    for name, (data, words) in programs.items():
        path = built / f"{name.lower()}.bin"
        path.write_bytes(data)
        lines += [f'pub const {name}_ELF: &[u8] = include_bytes!("{path}");',
                  f'pub const {name}_PATH: &str = "{path}";',
                  f"pub const {name}_ID: [u32; 8] = {list(words)};"]
    out = folder / "methods.rs"
    out.write_text("\n".join(lines) + "\n")
    return out


def staged(methods, out):
    """What stage-updater.sh's own Python step writes from a methods.rs: (lib.rs, the programs, the ids)."""
    script = (HERE / "stage-updater.sh").read_text(encoding="utf-8")
    step = re.search(r"^python3 -I - \"\$methods_rs\" .*?<<'PY'\n(.*?)^PY$", script, re.M | re.S).group(1)
    for d in ("src", "guests"):
        (out / d).mkdir(parents=True)
    subprocess.run([sys.executable, "-I", "-", str(methods), str(out), str(out / "ids.json")], input=step, text=True,
                   check=True, stdout=subprocess.DEVNULL)
    return ((out / "src" / "lib.rs").read_text(), {p.name: p.read_bytes() for p in (out / "guests").iterdir()},
            json.loads((out / "ids.json").read_text()))


def library(names, flags=macho.MH_TWOLEVEL):
    """A Mach-O library with nothing but a symbol table: names = [(name, kind, library's number)]."""
    strings, entries = b"\0", b""
    for name, kind, number in names:
        entries += struct.pack("<IBBHQ", len(strings), kind, 0, number << 8, 0)
        strings += name.encode() + b"\0"
    at = 32 + 24
    header = struct.pack("<IIIIIIII", macho.MAGIC_64, 0x0100000C, 0, 6, 1, 24, flags, 0)
    return header + struct.pack("<IIIIII", macho.LC_SYMTAB, 24, at, len(names), at + len(entries), len(strings)) + entries + strings


NEEDED, DEFINED = 0x01, 0x0F  # another library's name; a name of its own


class Programs(unittest.TestCase):
    PROGRAMS = {"FERRATA_LEZ": (b"R0BF one", range(1, 9)), "FERRATA_LEZ_KECCAK_SOFT": (b"R0BF two", range(11, 19))}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)

    def test_packed_programs_stage_like_the_build_they_come_from(self):
        built = methods_rs(self.dir / "linux", self.PROGRAMS)
        self.assertEqual(packer.pack(built, self.dir / "packed"), ["ferrata_lez.bin", "ferrata_lez_keccak_soft.bin"])
        moved = self.dir / "mac" / "programs"
        moved.parent.mkdir()
        (self.dir / "packed").rename(moved)
        (self.dir / "linux").rename(self.dir / "gone")  # the Mac has the folder only
        self.assertNotIn(str(self.dir), (moved / "methods.rs").read_text())
        lib, files, ids = staged(moved / "methods.rs", self.dir / "a")
        self.assertEqual(files, {"ferrata_lez.bin": b"R0BF one", "ferrata_lez_keccak_soft.bin": b"R0BF two"})
        self.assertEqual(ids["ferrata_lez"], "0x" + struct.pack("<8I", *range(1, 9)).hex())
        (self.dir / "gone").rename(self.dir / "linux")
        self.assertEqual((lib, files, ids), staged(built, self.dir / "b"))

    def test_a_build_without_programs_is_refused(self):
        built = methods_rs(self.dir / "linux", {"FERRATA_LEZ": (b"", [0] * 8)})  # RISC0_SKIP_BUILD=1
        with self.assertRaisesRegex(SystemExit, "missing or empty"):
            packer.pack(built, self.dir / "packed")
        (self.dir / "none.rs").write_text("// nothing\n")
        with self.assertRaisesRegex(SystemExit, "no program"):
            packer.pack(self.dir / "none.rs", self.dir / "packed")


class Libraries(unittest.TestCase):
    def test_names_and_the_libraries_they_belong_to(self):
        good = library([("_malloc", NEEDED, 1), ("_CFRelease", NEEDED, 2), ("_mine", DEFINED, 0)])
        self.assertEqual(macho.unbound(good), (2, []))
        bad = library([("_malloc", NEEDED, 1), ("_SCardConnect", NEEDED, 0xFE), ("_mine", DEFINED, 0)])
        self.assertEqual(macho.unbound(bad), (2, ["_SCardConnect"]))
        self.assertEqual(macho.unbound(library([("_malloc", NEEDED, 1)], flags=0)), (1, ["_malloc"]))  # no libraries named
        with self.assertRaisesRegex(ValueError, "not a 64-bit Mach-O"):
            macho.unbound(b"\x7fELF" + bytes(60))

    def run_on(self, *paths):
        out = io.StringIO()
        argv, sys.argv = sys.argv, ["macho-unbound.py", *map(str, paths)]
        try:
            with contextlib.redirect_stdout(out):
                return macho.main(), out.getvalue()
        finally:
            sys.argv = argv

    def test_a_package_is_read_and_judged(self):
        with tempfile.TemporaryDirectory() as folder:
            def package(name, member, data):
                path = pathlib.Path(folder) / name
                with tarfile.open(path, "w:gz") as tar:
                    info = tarfile.TarInfo(member)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
                return path

            member = "variants/darwin-arm64/x_plugin.dylib"
            good = package("good.lgx", member, library([("_malloc", NEEDED, 1)]))
            bad = package("bad.lgx", member, library([("_SCardConnect", NEEDED, 0xFE)]))
            linux = package("linux.lgx", "variants/linux-amd64/x_plugin.so", b"\x7fELF")
            self.assertEqual(self.run_on(good), (0, "good.lgx: x_plugin.dylib: 1 names from other libraries, 0 belonging to none\n"))
            code, text = self.run_on(good, bad)
            self.assertEqual(code, 1)
            self.assertIn("  _SCardConnect\n", text)
            self.assertEqual(self.run_on(linux)[0], 1)  # nothing to judge is no pass


if __name__ == "__main__":
    unittest.main()
