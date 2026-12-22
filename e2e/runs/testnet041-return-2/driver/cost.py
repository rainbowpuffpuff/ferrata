#!/usr/bin/env python3
"""cost.py FROM TO OPS.jsonl...: the proof cost of rule (A) over LEZ blocks FROM+1..=TO, predicted from the channel's
inscriptions that l1scan.py indexed (each op's `len` is the inscribed block's size in bytes).

The model, measured on this PC with checkpoint_lez040 (r0vm 3.1.0, 10 threads, nice 5, other agents' load present):
  cycles   = 5.0 M (signature checks and fixed work) + 36 cycles per LEZ byte
             (runs/span-15706: 10,776 B -> 5,030,961 cycles; span-12542: 12,968 B -> 3,902,971; span-12593: 845 KB ->
             33,590,716; standin-burn: 3,891,990 for 12 stand-in blocks)
  segments = cycles / 2^20 (rounded up)
  STARK    = 86 s a segment (515.5 s / 6, 429.8 s / 5, 329.2 s / 4 measured)
  then     + 45 s (identity_p254 about 33 s, the Groth16 wrap about 12 s)
Prints the blocks, bytes, whether every block in the range was indexed, and the predicted cycles and time.
"""
import json, math, sys

lo, hi = int(sys.argv[1]), int(sys.argv[2])
size = {}
for f in sys.argv[3:]:
    for line in open(f):
        o = json.loads(line)
        if o.get("opcode") == 17 and o.get("lez") is not None and lo < o["lez"] <= hi:
            size.setdefault(o["lez"], o["len"])
want = hi - lo
missing = [i for i in range(lo + 1, hi + 1) if i not in size]
b = sum(size.values())
cycles = 5.0e6 + 36 * b
seg = math.ceil(cycles / 2**20)
secs = seg * 86 + 45
print(json.dumps({
    "blocks": f"{lo + 1}..={hi}", "indexed": len(size), "missing": len(missing),
    "bytes": b, "cycles_predicted": int(cycles), "segments": seg,
    "prove_minutes_10_threads": round(secs / 60, 1),
}))
