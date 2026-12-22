"""Rule (A) support for one tip T, as checkpoint-core's lez_0_4_0/rule.rs (run_checkpoint) counts it: the first LEZ
block after Y inscribed by each key of the set other than T's producer. Y = T for a candidate (echo nonce 0); for a
finalisation, Y is the block that carries the Echo.

Usage: support.py T Y KEYS_CSV OPS.jsonl...
  T, Y      LEZ block ids (Y >= T)
  KEYS_CSV  the vault's key set, as hex prefixes (8 hex digits are enough)
  OPS       ops.jsonl files from l1scan.py (the channel's inscriptions, with their LEZ block ids)

Prints T's producer, each other key's first block after Y (or "missing"), and LAST: the block that completes the
support, i.e. the --to of the build. Exit 0 when the support is complete, 1 when it is not, 2 on bad input.
The build (`ferrata_rule_a build`) is the authority; this only says when to run it."""
import json, sys

if len(sys.argv) < 5:
    sys.exit(__doc__)
t_id, y_id = int(sys.argv[1]), int(sys.argv[2])
keys = [k.lower().removeprefix("0x") for k in sys.argv[3].split(",") if k]
if y_id < t_id or len(set(keys)) != len(keys) or not keys:
    print("bad input: Y must be >= T, and the keys distinct and non-empty", file=sys.stderr)
    sys.exit(2)

by_lez = {}
for f in sys.argv[4:]:
    for line in open(f):
        o = json.loads(line)
        if o.get("opcode") != 17 or o.get("lez") is None:
            continue
        by_lez.setdefault(o["lez"], o)


def key(o):
    hits = [k for k in keys if o["signer"].lower().startswith(k)]
    return hits[0] if len(hits) == 1 else None


if t_id not in by_lez:
    print(f"block {t_id} is not in the scan", file=sys.stderr)
    sys.exit(2)
producer = key(by_lez[t_id])
if producer is None:
    print(f"T = {t_id} was inscribed by {by_lez[t_id]['signer'][:8]}, which is not in the key set", file=sys.stderr)
    sys.exit(2)
n = len(keys)
need = max(1, min(-(-2 * n // 3), n - 1))  # t(n), checkpoint-core/src/hash.rs:37-42
first = {}
for u in sorted(i for i in by_lez if i > y_id):
    k = key(by_lez[u])
    if k is not None and k != producer and k not in first:
        first[k] = u
    if len(first) >= need:
        break
gaps = [i for i in range(t_id, max(by_lez) + 1) if i not in by_lez]
print(f"T {t_id} (slot {by_lez[t_id]['slot']}), producer {producer}; Y {y_id}; n {n}, t {need}")
for k in keys:
    if k == producer:
        continue
    print(f"  {k}: " + (f"LEZ {first[k]} (slot {by_lez[first[k]]['slot']})" if k in first else "missing"))
if gaps:
    print(f"  note: {len(gaps)} LEZ ids from T on are not in the scan (first {gaps[:5]}); scan wider if a key looks missing")
if len(first) >= need:
    last = max(first.values())
    print(f"complete: {len(first)} of {need}; LAST = {last} (slot {by_lez[last]['slot']}), {last - t_id} blocks after T")
    sys.exit(0)
print(f"not yet: {len(first)} of {need}; scanned to LEZ {max(by_lez)} (slot {max(o['slot'] for o in by_lez.values())})")
sys.exit(1)
