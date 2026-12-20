#!/usr/bin/env python3
"""timeline.py: burn -> release for the public return leg under rule (A), at three zone rates, from the measured
proving model (bin/cost.py) and the waits in RUN-ORDER.md. Prints one table row per rate and key set.

Assumptions (each from a measurement or from RUN-ORDER.md):
  rates      quiet: only empty blocks, 3600/73 blocks an hour x 724 B (raw/zone-rates-1724Z.txt: 73.1 s a block;
             an empty block's inscription is 724 B, raw/l1scan-d/ops.jsonl); 7 days: 74,841,777 B / 168 h;
             24 h: 19,181,648 B / 24 h (raw/zone-rates-1724Z.txt)
  proving    cycles = 5.0 M + 36 a byte; segments = ceil(cycles / 2^20); 86 s a segment + 45 s (bin/cost.py)
  candidate  its span is CAND_H hours of blocks: T0 is about 8 h old at the deployment (P3), and the inbound leg runs
             before the burns (RUN-ORDER.md, "What the times add up to"). The support time is inside this span.
  steps      support SUPPORT_MIN each time (today: median 38 min, 90% within 57 min, raw/support-times-1800Z.txt;
             bin/support.py says when); build 5 min; submit, beacon, finalize and the release transaction 1 min each; the Echo
             reaches a block 2 min after the beacon; the release delay 121 s
  W          39,660 + (t - 1) x 900 s: 41,460 s for t = 3 (the creation set), 42,360 s for t = 4 (the live set)
Usage: timeline.py [CAND_H] [SUPPORT_MIN]   (defaults 14 and 40)
"""
import math, sys

cand_h = float(sys.argv[1]) if len(sys.argv) > 1 else 14.0
support_s = 60 * float(sys.argv[2]) if len(sys.argv) > 2 else 40 * 60.0
RATES = [("quiet (empty blocks only)", 3600 / 73 * 724), ("last 7 days", 74_841_777 / 168), ("last 24 h", 19_181_648 / 24)]
BUILD, TX, ECHO, DELAY = 5 * 60, 60, 2 * 60, 121


def prove_s(nbytes):
    cycles = 5.0e6 + 36 * nbytes
    return math.ceil(cycles / 2**20) * 86 + 45


def hm(s):
    m = round(s / 60)
    return f"{m // 60} h {m % 60:02d} min"


print(f"candidate span {cand_h} h of blocks; support {support_s / 60:.0f} min each time")
print("| rate | t | candidate: bytes, proof | finalisation: span, bytes, proof | burn -> release |")
print("|---|---|---|---|---|")
for name, per_h in RATES:
    for t in (3, 4):
        w = 39_660 + (t - 1) * 900
        b_c = per_h * cand_h
        p_c = prove_s(b_c)
        # From the candidate's last support block to the finalisation's: build, prove, submit, W, beacon, Echo, support.
        after = BUILD + p_c + TX + w + TX + ECHO + support_s
        span_f_h = cand_h + after / 3600
        b_f = per_h * span_f_h
        p_f = prove_s(b_f)
        total = support_s + BUILD + p_c + TX + w + TX + ECHO + support_s + BUILD + p_f + TX + DELAY + TX
        print(f"| {name}, {per_h / 1000:.1f} KB/h | {t} | {b_c / 1e6:.2f} MB, {hm(p_c)} | {span_f_h:.1f} h, "
              f"{b_f / 1e6:.2f} MB, {hm(p_f)} | **{hm(total)}** ({total / 3600:.1f} h) |")
