"""fill_readme.py README RAW: record-src/README.md with its check outputs pasted in from raw/ (the record's paths
shortened: the worktree's to the repository's own, this machine's workspace to $W). Standard library only."""
import re, sys
from pathlib import Path

src, raw = Path(sys.argv[1]), Path(sys.argv[2])


def short(t):
    return t.replace("$V/wt-freezes2/", "").replace("$W/", "$W/")


def verify_summary(f, detail=()):
    out = []
    for ln in f.read_text().splitlines():
        if (ln.startswith("verify-testnet041 ") or re.match(r"^(PASS|FAIL|PENDING|SKIP)\s", ln)
                or re.match(r"^\d+ checks: ", ln) or ln.startswith("requests by host") or ln.startswith("exit=")):
            out.append(re.sub(r"\s+\(RFP-[^)]*\)", "", ln))
        elif any(d in ln for d in detail):
            out.append(ln)
    return "\n".join(out)


def leak_summary(f):
    lines = f.read_text().splitlines()
    i = next(n for n, ln in enumerate(lines) if ln.startswith("# leak scan"))
    return "\n".join(lines[i:])


main = verify_summary(raw / "verify-freezes2.txt") + "\n\n" + leak_summary(raw / "leakscan-freezes2.txt")
margin = verify_summary(raw / "verify-freezes2-margin6.txt", detail=("LEZ transactions named by the records", "b32466122ee991c8"))
wide = leak_summary(raw / "leakscan-freezes2-from22191.txt")
t = src.read_text()
for k, v in (("CHECKS_MAIN", main), ("CHECKS_MARGIN", margin), ("LEAK_WIDE", wide)):
    assert t.count(k) == 1, k
    t = t.replace(k, short(v).strip())
sys.stdout.write(t)
