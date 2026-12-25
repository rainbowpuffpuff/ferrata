#!/usr/bin/env python3
"""The return driver's copy for the second vault: before and after waiting for T's support it asks the zone in which block each burn is now
(the zone can replace its newest blocks), writes that block to burns.tsv, and starts the wait again if the last burn has moved."""
import sys
p = sys.argv[1]; s = open(p).read()
def put(old, new):
    global s
    assert s.count(old) == 1, (s.count(old), old[:80]); s = s.replace(old, new)
put('s_support() { # T (the last burn', '''last_burn_block() { awk -F'\\t' 'NR > 1 {print $7}' "$BURNS" | sort -n | tail -n 1; }
locate_burns() { # burns.tsv's lezBlock := the block each burn's transaction is in now; exit 1 if one is in no block or failed
  python3 -I - "$BURNS" "$LEZ_RPC" $W/out/volume/bin/recheck.py <<'PY'
import json, os, subprocess, sys
p, url, tool = sys.argv[1:4]
rows = [l.split("\\t") for l in open(p).read().splitlines() if l]
c = {n: i for i, n in enumerate(rows[0])}; moved = 0
for r in rows[1:]:
    out = subprocess.run(["python3", "-I", tool, "lez", url, r[c["lezTx"]]], capture_output=True, text=True, timeout=300).stdout.strip().splitlines()
    d = json.loads(out[-1]) if out else {}
    if not isinstance(d.get("block"), int) or d.get("success") is not True: sys.exit(f"{r[0]}: its burn {r[c['lezTx']]} is in no block now, or failed: {d}")
    if str(d["block"]) != r[c["lezBlock"]]: print(f"{r[0]}: its burn is in block {d['block']} now, not {r[c['lezBlock']]}"); r[c["lezBlock"]] = str(d["block"]); moved = 1
if moved:
    with open(p + ".new", "w") as f: f.write("\\n".join("\\t".join(r) for r in rows) + "\\n")
    os.replace(p + ".new", p)
PY
}
s_support() { # T (the last burn''')
put('''    local b t out rc i=0
    b=$(awk -F'\\t' 'NR > 1 {print $7}' "$BURNS" | sort -n | tail -n 1); t=${TIP_OVERRIDE:-$b}
''', '''    local b t out rc i=0 m
    m=$(locate_burns 2>&1) || die "$m"; [ -z "$m" ] || say "$m"
    b=$(last_burn_block); t=${TIP_OVERRIDE:-$b}
''')
put('''          [ "$(max_scanned)" -ge $(( last + ${STABLE:-6} )) ] && break
''', '''          if [ "$(max_scanned)" -ge $(( last + ${STABLE:-6} )) ]; then
            m=$(locate_burns 2>&1) || die "$m"
            [ "$(last_burn_block)" = "$b" ] && break
            say "$m; the wait starts again from there"; b=$(last_burn_block); t=${TIP_OVERRIDE:-$b}; continue
          fi
''')
open(p + ".new", "w").write(s)
