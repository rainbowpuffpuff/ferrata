#!/usr/bin/env python3
"""Offline tests of lez/scripts/load-limits.py (it measures guest binaries against LEZ v0.4.1's
program-loader caps): every cap's under/at/over case, a program binary wrapping a user ELF, a
program-header table that does not parse, a 64-bit ELF refused. Nothing is built; the guests are
synthetic ELF32 files written beside the tests (never /tmp).

    python3 -I lez/scripts/test_load_limits.py
"""
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LEZ = Path(__file__).resolve().parents[1]
SCRIPT = LEZ / "scripts" / "load-limits.py"
WORK = LEZ.parent / ".scratch" / "test-load-limits"

CAP_SEGMENTS = 8
CAP_MEMORY = 4 << 20


def run(*args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True)


def elf32(memszs, phentsize=32, phoff=52, other_entries=0):
    """An ELF32 little-endian file whose PT_LOAD segments carry the given p_memsz values, with
    `other_entries` non-PT_LOAD entries before them."""
    header = bytearray(52)
    header[0:4] = b"\x7fELF"
    header[4] = 1  # EI_CLASS: ELF32
    header[5] = 1  # EI_DATA: little-endian
    struct.pack_into("<I", header, 28, phoff)  # e_phoff
    struct.pack_into("<H", header, 42, phentsize)  # e_phentsize
    struct.pack_into("<H", header, 44, other_entries + len(memszs))  # e_phnum
    entries = [bytearray(phentsize) for _ in range(other_entries)]
    entries += [bytearray(phentsize) for _ in memszs]
    for entry in entries[:other_entries]:
        struct.pack_into("<I", entry, 0, 6)  # p_type: PT_PHDR, not PT_LOAD
    for entry, memsz in zip(entries[other_entries:], memszs):
        struct.pack_into("<I", entry, 0, 1)  # p_type: PT_LOAD
        if phentsize >= 24:
            struct.pack_into("<I", entry, 20, memsz)  # p_memsz
    return bytes(header) + b"".join(bytes(e) for e in entries)


def program_binary(user_elf, header_pairs=None, version=1, cut=0, header_trailing=b""):
    """A risc0-binfmt `ProgramBinary` blob: R0BF magic, format version, header, user ELF, kernel
    ELF. `header_pairs` defaults to one pair: the reader checks the framing, not the payload."""
    if header_pairs is None:
        header_pairs = [bytes([0, 1, 0, 0, 0])]
    header = struct.pack("<I", len(header_pairs))
    for pair in header_pairs:
        header += struct.pack("<I", len(pair)) + pair
    header += header_trailing  # bytes ProgramBinaryHeader::decode refuses as trailing
    blob = (
        b"R0BF"
        + struct.pack("<I", version)
        + struct.pack("<I", len(header))
        + header
        + struct.pack("<I", len(user_elf))
        + user_elf
        + b"\x7fELFkernel-elf-not-read"
    )
    return blob[: len(blob) - cut] if cut else blob


class LoadLimits(unittest.TestCase):
    def setUp(self):
        WORK.mkdir(parents=True, exist_ok=True)
        self.dir = tempfile.TemporaryDirectory(dir=WORK)
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name)

    def write(self, name, data):
        p = self.path / name
        p.write_bytes(data)
        return p

    def rows(self, p):
        out = run(str(p))
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = out.stdout.strip().splitlines()
        self.assertTrue(lines and lines[0].startswith("guest\t"), out.stdout)
        return [line.split("\t") for line in lines[1:]]

    def test_under_the_caps(self):
        p = self.write("under.bin", elf32([512 << 10, 256 << 10, 16], other_entries=2))
        row = self.rows(p)[0]
        self.assertEqual(row[0], "under")
        self.assertEqual(row[2], "elf32")
        self.assertEqual(row[3], "3")  # only PT_LOAD counts
        self.assertEqual(row[4], str((512 << 10) + (256 << 10) + 16))
        self.assertEqual(row[5], str(CAP_SEGMENTS))
        self.assertEqual(row[6], str(CAP_SEGMENTS - 3))  # the segment margin
        self.assertEqual(row[7], str(CAP_MEMORY))
        self.assertEqual(row[8], str(CAP_MEMORY - ((512 << 10) + (256 << 10) + 16)))
        self.assertEqual(row[9], "ok")

    def test_at_the_caps(self):
        p = self.write("at.bin", elf32([512 << 10] * CAP_SEGMENTS))  # 8 segments, exactly 4 MiB
        row = self.rows(p)[0]
        self.assertEqual((row[3], row[4]), (str(CAP_SEGMENTS), str(CAP_MEMORY)))
        self.assertEqual((row[6], row[8]), ("0", "0"))
        self.assertEqual(row[9], "ok")  # the caps are inclusive

    def test_over_each_cap(self):
        p = self.write("over-segments.bin", elf32([1] * (CAP_SEGMENTS + 1)))
        out = run(str(p))
        self.assertEqual(out.returncode, 1)
        row = out.stdout.strip().splitlines()[1].split("\t")
        self.assertEqual(row[3], str(CAP_SEGMENTS + 1))
        self.assertEqual(row[6], "-1")
        self.assertEqual(row[9], "over")

        p = self.write("over-memory.bin", elf32([2 << 20, (2 << 20) + 1]))
        out = run(str(p))
        self.assertEqual(out.returncode, 1)
        row = out.stdout.strip().splitlines()[1].split("\t")
        self.assertEqual(row[4], str(CAP_MEMORY + 1))
        self.assertEqual(row[8], "-1")
        self.assertEqual(row[9], "over")

    def test_a_program_binary_is_measured_by_its_user_elf(self):
        elf = elf32([512 << 10, 512 << 10], other_entries=1)
        bare = self.rows(self.write("bare", elf))[0]
        wrapped = self.rows(self.write("wrapped.bin", program_binary(elf)))[0]
        self.assertEqual(wrapped[2], "program-binary")
        self.assertEqual(wrapped[0], "wrapped")
        self.assertEqual(bare[3:], wrapped[3:])

    def test_a_directory_measures_every_file(self):
        self.write("a.bin", elf32([1]))
        self.write("b.bin", elf32([1, 2]))
        out = run(str(self.path))
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = [line.split("\t") for line in out.stdout.strip().splitlines()[1:]]
        self.assertEqual([r[0] for r in rows], ["a", "b"])

    def test_a_table_that_does_not_parse_is_an_error(self):
        p = self.write("truncated.bin", elf32([1], phoff=1000))  # the header table past the file
        out = run(str(p))
        self.assertEqual(out.returncode, 2)
        self.assertIn("does not parse", out.stderr)

        p = self.write("short-entries.bin", elf32([1], phentsize=8))  # p_memsz out of the entry
        out = run(str(p))
        self.assertEqual(out.returncode, 2)
        self.assertIn("does not parse", out.stderr)

    def test_a_64_bit_elf_is_refused(self):
        elf = bytearray(elf32([1]))
        elf[4] = 2  # EI_CLASS: ELF64
        out = run(str(self.write("elf64.bin", bytes(elf))))
        self.assertEqual(out.returncode, 2)
        self.assertIn("not an ELF32", out.stderr)

        elf = bytearray(elf32([1]))
        elf[5] = 2  # EI_DATA: big-endian
        out = run(str(self.write("be.bin", bytes(elf))))
        self.assertEqual(out.returncode, 2)
        self.assertIn("not little-endian", out.stderr)

    def test_refuses_what_is_not_a_guest(self):
        # kernel = b"\x7fELFkernel-elf-not-read" (23 bytes): cut=23 leaves a program binary whose user ELF ends at
        # the file's end, which risc0-binfmt's decode refuses ("Malformed ProgramBinary": an empty kernel ELF);
        # cut=28 cuts into the user ELF. A file without the R0BF magic is not a program binary at all, so it is
        # read as a bare ELF and refused as one.
        cases = [
            ("garbage.bin", b"not an elf at all", "not an ELF"),
            ("bad-magic.bin", b"R0BX" + b"\x00" * 40, "not an ELF"),
            ("bad-version.bin", program_binary(elf32([1]), version=2), "format version"),
            ("empty-user.bin", program_binary(b""), "empty user ELF"),
            ("cut.bin", program_binary(elf32([1]), cut=28), "truncated"),  # into the user ELF
            ("no-kernel.bin", program_binary(elf32([1]), cut=23), "empty kernel ELF"),
            ("header-trailing.bin", program_binary(elf32([1]), header_trailing=b"junk"), "trailing bytes"),
        ]
        for name, data, message in cases:
            with self.subTest(name=name):
                out = run(str(self.write(name, data)))
                self.assertEqual(out.returncode, 2, out.stderr)
                self.assertIn(message, out.stderr)

    def test_no_arguments(self):
        self.assertEqual(run().returncode, 2)


if __name__ == "__main__":
    unittest.main()
