#!/usr/bin/env python3
"""How long the chain itself stood still in one or more bench/perf/gate-sequencer.sh or gate-v041.sh runs, and what the
updates' latency is without it. Usage: python3 -I bench/perf/gate_pauses.py RUN_DIR [RUN_DIR ...]

The updaters read blocks final on Bedrock, one about every 10 s in these zones. LEZ's sequencer pays Bedrock for each block
with a reserve for a rise of the storage price (`priority_fee_percent`, 12 in LEZ v0.4.1). The price may rise by an eighth
at each epoch (60 s on these nodes), so a block paid for just before one can be refused just after it, and with it every
block built on it. The sequencer goes on making blocks none of which becomes final, pays again only after 300 slots (20 min
here; `stale_refund_slots`), and takes its head back then (its log's `Head rewound`). Until then no step of any updater can
become final. gate-v041.sh sets a reserve of 150 % (GATE_FEE_RESERVE; its machine.txt says which a run had); the cause was
read in the sources of both programs, not traced in the node's log.

A pause here is a time of more than 60 s between two advances of the final height in the sequencer's log (`Channel update
... finalized A..=B`), counted from 10 s after the first (the block's own time) to the second. An update's latency is
bench/perf/summarize_gate.py's (from its appearance at the beacon API to the first applied `Finish` that leaves the instance
at least as fresh); "less the pauses" takes away the part of it that lay in one."""

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_abandoned  # noqa: E402
import summarize_gate  # noqa: E402

LONG_S, BLOCK_S = 60, 10


def pauses(final):
    """[(start, end)] of each pause, from the time each block became final."""
    at = sorted(set(final.values()))
    return [(a + BLOCK_S, b) for a, b in zip(at, at[1:]) if b - a > LONG_S]


def latencies(run):
    """[(appeared, covered)] of each revealed finality update that a `Finish` covered, as summarize_gate has them."""
    run = Path(run)
    rows = [r for d in sorted(run.glob("state-*")) for r in summarize_gate.journal(d / "journal.tsv")]
    fin = sorted((r["t"], r["slot"]) for r in rows if r["step"] == "finish" and r["status"] == "applied")
    out = []
    for line in (run / "reveals.tsv").read_text().splitlines()[1:]:
        e = line.split("\t")
        slot, t0 = int(e[4]), float(e[7])
        hit = next((t for t, s in fin if s >= slot and t >= t0 - 1), None)
        if hit is not None and e[2] == "finality":
            out.append((t0, hit))
    return out


def analyse(run):
    final = gate_abandoned.zone_times(run)[1]
    stops = pauses(final)
    lat = latencies(run)
    end = max(max(c for _, c in lat), min(t for t, _ in lat)) if lat else 0
    stops = [(a, min(b, end)) for a, b in stops if a < end]
    net = [(c - t) - sum(max(0, min(c, b) - max(t, a)) for a, b in stops) for t, c in lat]
    return dict(run=Path(run).name, blocks=len(final), pauses=len(stops), still=sum(b - a for a, b in stops),
                longest=max((b - a for a, b in stops), default=0), hours=(end - min(t for t, _ in lat)) / 3600 if lat else 0,
                n=len(lat), med=statistics.median(c - t for t, c in lat), p90=summarize_gate.pct([c - t for t, c in lat], 0.9),
                net_med=statistics.median(net), net_p90=summarize_gate.pct(net, 0.9))


def main():
    print("### The chain's pauses and the latency without them\n")
    print("| run | from the first update to the last one covered | pauses of the final height over 60 s | together | longest | latency median / p90 | less the pauses, median / p90 |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for run in sys.argv[1:]:
        k = analyse(run)
        print(f"| `{k['run']}` | {k['hours']:.2f} h | {k['pauses']} | {k['still'] / 60:.0f} min | {k['longest'] / 60:.0f} min | "
              f"{k['med']:.0f} / {k['p90']:.0f} s | {k['net_med']:.0f} / {k['net_p90']:.0f} s |")


if __name__ == "__main__":
    main()
