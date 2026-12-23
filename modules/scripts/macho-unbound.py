#!/usr/bin/env python3
"""Every name a Mac library needs belongs to a library it loads.

    python3 -I modules/scripts/macho-unbound.py FILE...       (FILE: a .dylib, or an .lgx with a Mac build)

A module's library links on macOS although a name in it belongs to no library: the linker leaves the name to be found
when the library is loaded, nothing has it, and Logos Core answers MODULE_LOAD_FAILED. ferrata_updater_module was
packaged like that until 23 December 2026 (52 names of the PCSC and SystemConfiguration frameworks;
modules/ferrata_updater_module/CMakeLists.txt). This reads the library's symbol table, on any system, and exits 1 when
such a name is left.
"""
import pathlib
import struct
import sys
import tarfile

MAGIC_64 = 0xFEEDFACF
MH_TWOLEVEL = 0x80  # each name is looked for in the library it was linked from, and only there
LC_SYMTAB = 0x2
N_STAB, N_TYPE, N_EXT = 0xE0, 0x0E, 0x01
NO_LIBRARY = (0x00, 0xFE, 0xFF)  # its own, "look everywhere", the main program


def unbound(data: bytes) -> tuple:
    """(names the library needs, those bound to no library)."""
    if len(data) < 32 or struct.unpack_from("<I", data)[0] != MAGIC_64:
        raise ValueError("not a 64-bit Mach-O library")
    commands, _, flags = struct.unpack_from("<III", data, 16)
    table, at = None, 32
    for _ in range(commands):
        command, size = struct.unpack_from("<II", data, at)
        if command == LC_SYMTAB:
            table = struct.unpack_from("<IIII", data, at + 8)
        at += size
    if table is None:
        raise ValueError("no symbol table")
    symbols, count, strings, _ = table
    needed, left = 0, []
    for i in range(count):
        name_at, kind, _, description, _ = struct.unpack_from("<IBBHQ", data, symbols + 16 * i)
        if kind & N_STAB or kind & N_TYPE or not kind & N_EXT:
            continue  # a debugging entry, a name the library defines, or a private one
        needed += 1
        if description >> 8 in NO_LIBRARY or not flags & MH_TWOLEVEL:
            start = strings + name_at
            left.append(data[start:data.index(b"\0", start)].decode("utf-8", "replace"))
    return needed, sorted(left)


def libraries(path: pathlib.Path):
    """(name, bytes) of the Mac libraries in a file."""
    if path.suffix != ".lgx":
        yield path.name, path.read_bytes()
        return
    with tarfile.open(path, "r:gz") as package:
        for member in package:
            name = pathlib.PurePosixPath(member.name)
            if member.isfile() and name.suffix == ".dylib" and any(p.startswith("darwin") for p in name.parts):
                yield f"{path.name}: {name.name}", package.extractfile(member).read()


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: macho-unbound.py FILE...", file=sys.stderr)
        return 2
    bad = 0
    for arg in sys.argv[1:]:
        found = 0
        for name, data in libraries(pathlib.Path(arg)):
            found += 1
            needed, left = unbound(data)
            print(f"{name}: {needed} names from other libraries, {len(left)} belonging to none")
            for symbol in left:
                print(f"  {symbol}")
            bad += bool(left)
        if not found:
            print(f"{arg}: no Mac library in it")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
