#!/usr/bin/env python3
"""Measure guest binaries against LEZ v0.4.1's program-loader caps (LEZ #1165).

    python3 -I lez/scripts/load-limits.py GUEST...      # a guest: a RISC Zero program binary
                                                       # (risc0-build's `.bin`) or a bare user ELF;
                                                       # or a directory of them

Prints one TSV row per guest (guest, file, kind, PT_LOAD count, summed p_memsz, each cap and the
margin) and exits 1 when any guest is over a cap, 2 when one does not parse. The caps are LEZ
v0.4.1's, read as its loader reads them (upstream/lez-v0.4.1/lee/program_loader/src/lib.rs):
a program whose user ELF has more than MAX_LOAD_SEGMENTS (8) PT_LOAD segments or more than
MAX_LOADABLE_MEMORY (4 MiB) of summed p_memsz is refused at deploy, when the loader computes the
program's image id. The user ELF of a program binary is measured the same way as a bare one.

The ELF is read exactly as the loader's `loadable_memory` reads an ELF32 little-endian file:
e_phoff at 28, e_phentsize at 42, e_phnum at 44, p_type == 1 (PT_LOAD) at the start of each entry
and p_memsz at entry offset 20; a program-header table that does not parse is an error (the loader
panics on it at deploy). ELF64 and big-endian files are refused (the loader assumes risc0's ELF32
guests and reads those offsets blindly).

A RISC Zero program binary is the format risc0-binfmt's `ProgramBinary::encode` writes
(risc0-build writes it as `<name>.bin`): the magic "R0BF", a u32 little-endian format version (1),
a u32 little-endian header length, the header, a u32 little-endian user-ELF length, the user ELF
and the kernel ELF to the end of the file (risc0-binfmt 3.0.4/3.0.5/3.0.6, src/elf.rs
`ProgramBinary::decode`; 3.0.7, which LEZ v0.4.0 and v0.4.1 build the guests with, was not in the
local registry: the framing is read from its 3.0.x siblings, and only the framing, which is what
locates the user ELF — the header's key-value payload is length-checked, not decoded). Anything
else is refused.
"""
import sys
from pathlib import Path

# LEZ v0.4.1, lee/program_loader/src/lib.rs: MAX_LOAD_SEGMENTS, MAX_LOADABLE_MEMORY (LEZ #1165).
MAX_LOAD_SEGMENTS = 8
MAX_LOADABLE_MEMORY = 4 << 20

PT_LOAD = 1
R0BF_MAGIC = b"R0BF"
R0BF_VERSION = 1


class BadBinary(Exception):
    """A file that is neither a parseable ELF32 nor a RISC Zero program binary."""


def u16(data, at):
    end = at + 2
    if at < 0 or end > len(data):
        raise BadBinary("truncated")
    return int.from_bytes(data[at:end], "little")


def u32(data, at):
    end = at + 4
    if at < 0 or end > len(data):
        raise BadBinary("truncated")
    return int.from_bytes(data[at:end], "little")


def slice_at(data, at, length):
    if at < 0 or length < 0 or at + length > len(data):
        raise BadBinary("truncated")
    return data[at : at + length]


def user_elf_of_program_binary(data, name):
    """The user ELF inside a risc0-binfmt `ProgramBinary`, as `ProgramBinary::decode` locates it."""
    if data[:4] != R0BF_MAGIC:
        raise BadBinary(f"{name}: not a RISC Zero program binary (no {R0BF_MAGIC!r} magic)")
    at = 4
    version = u32(data, at)
    if version != R0BF_VERSION:
        raise BadBinary(f"{name}: program binary format version {version}, not {R0BF_VERSION}")
    at += 4
    header_len = u32(data, at)
    at += 4
    header = slice_at(data, at, header_len)
    at += header_len
    # The header's framing only (ProgramBinaryHeader::decode): a count, then that many
    # length-prefixed key-value pairs, no trailing bytes. The payload itself is not decoded.
    pairs = u32(header, 0)
    h = 4
    for _ in range(pairs):
        length = u32(header, h)
        h += 4
        slice_at(header, h, length)
        h += length
    if h != len(header):
        raise BadBinary(f"{name}: program binary header has trailing bytes")
    user_len = u32(data, at)
    at += 4
    user_elf = slice_at(data, at, user_len)
    at += user_len
    if not user_elf:
        raise BadBinary(f"{name}: program binary has an empty user ELF")
    if at >= len(data):
        raise BadBinary(f"{name}: program binary has an empty kernel ELF")
    return user_elf


def loadable_memory(elf, name):
    """(PT_LOAD count, summed p_memsz) of an ELF32, as LEZ's `loadable_memory` computes them.

    `None` in the loader (a table that does not parse) is an error here: the loader panics on
    such a program at deploy.
    """
    if elf[:4] != b"\x7fELF":
        raise BadBinary(f"{name}: not an ELF")
    if len(elf) < 16:
        raise BadBinary(f"{name}: not an ELF32: shorter than an ELF header")
    if elf[4] != 1:
        raise BadBinary(f"{name}: not an ELF32 (EI_CLASS {elf[4]})")
    if elf[5] != 1:
        raise BadBinary(f"{name}: not little-endian (EI_DATA {elf[5]})")
    try:
        table = u32(elf, 28)
        entry_len = u16(elf, 42)
        phnum = u16(elf, 44)
        segments = 0
        memory = 0
        for index in range(phnum):
            header = table + index * entry_len
            if u32(elf, header) == PT_LOAD:
                segments += 1
                memory += u32(elf, header + 20)
        return segments, memory
    except BadBinary:
        raise BadBinary(f"{name}: the program-header table does not parse") from None


def measure(path):
    """One guest: (guest name, file name, kind, PT_LOAD count, summed p_memsz)."""
    data = path.read_bytes()
    if data[:4] == R0BF_MAGIC:
        return path.stem, path.name, "program-binary", *loadable_memory(
            user_elf_of_program_binary(data, path.name), path.name
        )
    return path.stem, path.name, "elf32", *loadable_memory(data, path.name)


def guests_of(args):
    for arg in args:
        p = Path(arg)
        if p.is_dir():
            for f in sorted(p.iterdir()):
                if f.is_file():
                    yield f
        else:
            yield p


def main(argv):
    if not argv:
        print(__doc__.splitlines()[2].strip(), file=sys.stderr)
        return 2
    rows = []
    bad = 0
    for path in guests_of(argv):
        try:
            row = measure(path)
        except BadBinary as e:
            print(f"load-limits: {e}", file=sys.stderr)
            bad = 2
            continue
        except OSError as e:
            print(f"load-limits: {path}: {e}", file=sys.stderr)
            bad = 2
            continue
        rows.append(row)
        guest, _, _, segments, memory = row
        if segments > MAX_LOAD_SEGMENTS or memory > MAX_LOADABLE_MEMORY:
            bad = 1
    if rows:
        print("guest\tfile\tkind\tpt_load\tp_memsz\tseg_cap\tseg_margin\tmem_cap\tmem_margin\tverdict")
        for guest, file, kind, segments, memory in rows:
            print(
                f"{guest}\t{file}\t{kind}\t{segments}\t{memory}\t{MAX_LOAD_SEGMENTS}"
                f"\t{MAX_LOAD_SEGMENTS - segments}\t{MAX_LOADABLE_MEMORY}\t{MAX_LOADABLE_MEMORY - memory}"
                f"\t{'over' if segments > MAX_LOAD_SEGMENTS or memory > MAX_LOADABLE_MEMORY else 'ok'}"
            )
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
