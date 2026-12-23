#!/usr/bin/env python3
"""The LEZ programs risc0-build made for lez/methods, as a folder that another machine can stage from.

    python3 -I modules/scripts/pack-guests.py OUT_DIR [METHODS_RS]

Writes OUT_DIR/methods.rs, risc0-build's constants with each program named beside it, and the programs. The other
machine takes them with METHODS_RS=OUT_DIR/methods.rs (modules/scripts/stage-updater.sh and check.sh).

ferrata_updater_module embeds these programs, and their ids are those of a build on Linux (docs/image-ids.md): RISC
Zero's compiler for the Mac brings a standard library whose panic messages name other source files, so the same sources
built on a Mac give other programs. METHODS_RS defaults to the newest build under lez/target, as in stage-updater.sh.
"""
import pathlib
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROGRAM = re.compile(r'(pub const ([A-Z0-9_]+)_(?:ELF: &\[u8\] = include_bytes!\(|PATH: &str = ))"([^"]+)"')


def newest(target: pathlib.Path):
    found = target.glob("**/build/methods-*/out/methods.rs")
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def pack(methods_rs: pathlib.Path, out: pathlib.Path) -> list:
    """The names packed. Refuses a build that made no program (RISC0_SKIP_BUILD=1 writes empty ones)."""
    text = methods_rs.read_text(encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    packed = {}

    def beside(m):
        before, name, path = m.groups()
        file = name.lower() + ".bin"
        source = methods_rs.parent / path  # an absolute path stays itself
        if packed.setdefault(file, source) != source:
            raise SystemExit(f"pack-guests.py: {name} names two files in {methods_rs}")
        return f'{before}"{file}"'

    text = PROGRAM.sub(beside, text)
    if not packed:
        raise SystemExit(f"pack-guests.py: no program in {methods_rs}")
    for file, source in packed.items():
        if not source.is_file() or source.stat().st_size == 0:
            raise SystemExit(f"pack-guests.py: {source} is missing or empty")
        shutil.copyfile(source, out / file)
    (out / "methods.rs").write_text(text, encoding="utf-8")
    return sorted(packed)


def main() -> int:
    if len(sys.argv) not in (2, 3):
        print("usage: pack-guests.py OUT_DIR [METHODS_RS]", file=sys.stderr)
        return 2
    methods_rs = pathlib.Path(sys.argv[2]) if len(sys.argv) == 3 else newest(ROOT / "lez" / "target")
    if methods_rs is None or not methods_rs.is_file():
        print("pack-guests.py: no risc0-build output of lez/methods (cd lez && cargo build --locked -p methods)", file=sys.stderr)
        return 1
    names = pack(methods_rs.resolve(), pathlib.Path(sys.argv[1]))
    print(f"pack-guests.py: {len(names)} programs from {methods_rs}: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
