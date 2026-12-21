"""summaries.py README VERIFY_TXT LEAKSCAN_TXT: put the verifier's and the leak scan's summary lines into the README,
in place of the ``` block that holds VERIFY_SUMMARY / LEAKSCAN_SUMMARY or the lines put there before."""
import re, sys
from pathlib import Path
readme, vt, lt = Path(sys.argv[1]), Path(sys.argv[2]).read_text(), Path(sys.argv[3]).read_text()
rel = lambda s: re.sub(r"\S*/(e2e/runs/)", r"\1", s)  # record paths relative to the repository
v = [rel(vt.splitlines()[0])] + [re.sub(r"\s+\(RFP[^)]*\)", "", x) for x in vt.splitlines()
                                 if re.match(r"^(PASS|FAIL|PENDING|SKIP) ", x) or x.startswith(("10 checks", "requests by host", "exit="))]
keep = ("# leak scan", "LEZ:", "Sepolia:", "sides:", "verdict:", "exit=", "keys of", "the record's files")
l = [rel(x.strip()) for x in lt.splitlines() if x.strip().startswith(keep) or re.match(r"^\d+ pairs compared", x)]
l = [re.sub(r"keys of \S*/keys/", "keys of $W/keys/", x) for x in l]
t = readme.read_text()
for pat, lines in ((r"VERIFY_SUMMARY|verify-testnet041 [^`]*?", v), (r"LEAKSCAN_SUMMARY|# leak scan[^`]*?", l)):
    t, n = re.subn(r"```\n(?:" + pat + r")\n```", lambda m: "```\n" + "\n".join(lines) + "\n```", t, count=1, flags=re.S)
    assert n == 1, pat
readme.write_text(t)
print("\n".join(v + [""] + l))
