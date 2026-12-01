#!/usr/bin/env python3
"""The loader-cap guards of the deploy scripts (LEZ v0.4.1, LEZ #1165: a program whose user ELF has
more than 8 PT_LOAD segments or more than 4 MiB of summed p_memsz is refused at deploy):
deploy-programs.sh and deploy-extra-programs.sh run lez/scripts/load-limits.py on the v0.4.1 tag
path, before anything is planned or paid, and guest-ids.sh measures every guest it builds on v0.4.1
(the other tags' builds are as before). The guard itself is load-limits.py (lez/scripts/test_load_limits.py tests it); this
checks it is wired, and that the command it runs does refuse an over-cap guest. Nothing is built.

    python3 -I deploy/testnet/tests/test_load_limits_guard.py
"""
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTNET = HERE.parent
ROOT = HERE.parents[2]
LIMITS = ROOT / "lez" / "scripts" / "load-limits.py"
WORK = ROOT / ".scratch" / "test-load-limits-guard"


def elf32(memszs):
    """A minimal ELF32 little-endian file with `len(memszs)` PT_LOAD segments (as the loader reads
    them: e_phoff at 28, e_phentsize at 42, e_phnum at 44, p_memsz at entry offset 20)."""
    header = bytearray(52)
    header[0:4] = b"\x7fELF"
    header[4] = 1
    header[5] = 1
    struct.pack_into("<I", header, 28, 52)
    struct.pack_into("<H", header, 42, 32)
    struct.pack_into("<H", header, 44, len(memszs))
    out = bytes(header)
    for memsz in memszs:
        entry = bytearray(32)
        struct.pack_into("<I", entry, 0, 1)
        struct.pack_into("<I", entry, 20, memsz)
        out += bytes(entry)
    return out


class LoadLimitsGuard(unittest.TestCase):
    def test_deploy_scripts_guard_on_the_v041_tag_path(self):
        programs = (TESTNET / "deploy-programs.sh").read_text()
        self.assertIn('"$LEZ_TAG" = v0.4.1', programs)
        self.assertIn('lez/scripts/load-limits.py" "$FERRATA_DAY1_PROGRAMS"', programs)
        extra = (TESTNET / "deploy-extra-programs.sh").read_text()
        self.assertIn('"$LEZ_TAG" = v0.4.1', extra)
        self.assertIn('lez/scripts/load-limits.py" "$file"', extra)

    def test_guest_ids_measures_on_v041_only(self):
        text = (ROOT / "lez" / "scripts" / "guest-ids.sh").read_text()
        self.assertIn('case "$tag" in\n  v0.4.1)\n', text)
        self.assertNotIn('v0.4.0|v0.4.1)', text)
        self.assertIn('load-limits.py" "$out/bin" > "$out/load-limits.tsv"', text)

    def test_the_command_the_guards_run_refuses_an_over_cap_guest(self):
        WORK.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            fine = Path(d) / "fine.bin"
            fine.write_bytes(elf32([512 << 10]))
            over = Path(d) / "over.bin"
            over.write_bytes(elf32([1] * 9))
            ok = subprocess.run([sys.executable, "-I", str(LIMITS), str(fine)], capture_output=True, text=True)
            self.assertEqual((ok.returncode, ok.stderr), (0, ""), ok.stderr)
            bad = subprocess.run([sys.executable, "-I", str(LIMITS), str(over)], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1)


if __name__ == "__main__":
    unittest.main()
