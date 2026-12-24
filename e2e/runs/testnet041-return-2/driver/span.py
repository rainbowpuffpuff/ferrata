"""Find rule (A) spans: a block T by key p, then the first blocks by every other live key.
Usage: span.py MIN_SLOT KEYS_CSV OPS.jsonl...   (keys as hex prefixes)"""
import json, sys, collections
min_slot = int(sys.argv[1]); keys = sys.argv[2].split(","); files = sys.argv[3:]
by_lez = {}; dup = collections.Counter()
for f in files:
    for line in open(f):
        o = json.loads(line)
        if o.get("opcode") != 17 or o.get("lez") is None or o["slot"] < min_slot: continue
        if o["lez"] in by_lez and by_lez[o["lez"]]["tx"] != o["tx"]: dup[o["lez"]] += 1
        by_lez.setdefault(o["lez"], o)
ids = sorted(by_lez)
print("blocks", len(ids), "from", ids[0], "to", ids[-1], "re-inscribed", len(dup))
gaps = [b for a, b in zip(ids, ids[1:]) if b != a + 1]
print("missing ids after gaps:", len(gaps), gaps[:10])
def key(o):
    for k in keys:
        if o["signer"].startswith(k): return k
    return "other:" + o["signer"][:8]
best = []
for i, t in enumerate(ids):
    p = key(by_lez[t]); need = set(keys) - {p}; got = {}
    for u in ids[i + 1:]:
        if u != ids[ids.index(t)] + (u - t): pass
        k = key(by_lez[u])
        if k in need and k not in got: got[k] = u
        if len(got) == len(need): break
    if len(got) == len(need):
        end = max(got.values())
        contiguous = all(x in by_lez for x in range(t, end + 1))
        best.append((end - t + 1, t, p, got, by_lez[t]["slot"], by_lez[end]["slot"], contiguous))
best.sort()
print("candidates:", len(best))
for b in best[:12]: print(b)
per = collections.Counter(key(by_lez[i]) for i in ids); print("per key:", dict(per))
