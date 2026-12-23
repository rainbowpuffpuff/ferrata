#!/usr/bin/env python3
"""RFP-022 P.6: the figures of two daemons' runs, rebuilt from their raw records (scripts/verifylib/checks_daemons.py
holds the READMEs and the documents to them).

  daemon_resources.py monitor REC    `monitor run --dry-run` on LEZ's public testnet and Sepolia (e2e/runs/monitor-public-v041-1:
                                     cold/ the adapter's warm-up from T0, run/ the monitor)
  daemon_resources.py importer RUN   `ferrata-relayer --import-roots` on a local LEZ v0.4.1 zone (e2e/runs/importer-daemon-v041-1)

Each prints one JSON object. The raw records: GNU time's -v reports (time-*.txt) and the adapter's one line per call
(`call WALL USER SYS MAXRSS_KIB EXIT`), bench/perf/proc_sample.py's samples (unix, name, pid, cpu_s, rss_kb, hwm_kb,
rchar, wchar), bench/perf/http_relay.py's totals (rpc-*.json) and its running totals each minute (rpc-*.series.jsonl),
the phases (unix TAB name), the importer's JSON lines, and the sequencer's log (`Block created block_id=N`, with its
time). Bytes are HTTP messages each way as the relay counted them: `up` the request from the daemon (request line,
headers, body), `down` the answer to it (status line, headers, body); uncompressed (the relay drops Accept-Encoding),
TLS's own bytes not counted. The relay's `errors` are transport failures only: an endpoint's HTTP 429 is an answer.
"""
from __future__ import annotations

import json
import math
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

DAY = 86_400
MIB = 1024 * 1024


def gnu_time(path: Path) -> dict:
    """GNU time -v: wall, user and system seconds, peak RSS (KiB), exit status."""
    t = path.read_text()

    def field(name: str) -> str:
        m = re.search(rf"^\s*{re.escape(name)}: (.+)$", t, re.M)
        if not m:
            raise ValueError(f"{path}: no '{name}'")
        return m.group(1).strip()

    wall = 0.0
    for part in field("Elapsed (wall clock) time (h:mm:ss or m:ss)").split(":"):
        wall = wall * 60 + float(part)
    user, system = float(field("User time (seconds)")), float(field("System time (seconds)"))
    return {"wall_s": round(wall, 2), "user_s": user, "system_s": system, "cpu_s": round(user + system, 2),
            "max_rss_kib": int(field("Maximum resident set size (kbytes)")), "exit": int(field("Exit status"))}


def adapter_calls(path: Path) -> list[dict]:
    """The adapter's calls: `call WALL USER SYS MAXRSS EXIT` (GNU time -f, appended once a call)."""
    out = []
    for line in path.read_text().splitlines():
        p = line.split()
        if len(p) == 6 and p[0] == "call":
            out.append({"wall_s": float(p[1]), "cpu_s": float(p[2]) + float(p[3]), "rss_kib": int(p[4]), "exit": int(p[5])})
    return out


def phases(path: Path) -> dict:
    out = {}
    for line in path.read_text().splitlines():
        t, _, name = line.partition("\t")
        out.setdefault(name, float(t))
    return out


def samples(path: Path) -> list[dict]:
    rows = path.read_text().splitlines()
    head = rows[0].split("\t")
    return [dict(zip(head, r.split("\t"))) for r in rows[1:] if r.strip()]


def series(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def window(points: list[dict], t0: float, t1: float) -> dict:
    """The relay's running totals between its first point at or after t0 and its last at or before t1."""
    inside = [p for p in points if t0 <= p["t"] <= t1]
    a, b = inside[0], inside[-1]
    s = b["t"] - a["t"]
    return {"from": a["t"], "to": b["t"], "seconds": round(s, 1), "requests": b["requests"] - a["requests"],
            "up": b["up"] - a["up"], "down": b["down"] - a["down"], "errors": b["errors"] - a["errors"],
            "req_per_s": round((b["requests"] - a["requests"]) / s, 3),
            "up_per_day_mib": round((b["up"] - a["up"]) / s * DAY / MIB, 1),
            "down_per_day_mib": round((b["down"] - a["down"]) / s * DAY / MIB, 1)}


def _cpu_between(rows: list[dict], t0: float, t1: float) -> tuple[float, float]:
    inside = [r for r in rows if t0 <= float(r["unix"]) <= t1]
    a, b = inside[0], inside[-1]
    return float(b["cpu_s"]) - float(a["cpu_s"]), float(b["unix"]) - float(a["unix"])


def _totals(path: Path) -> dict:
    d = json.loads(path.read_text())
    return {k: d[k] for k in ("requests", "up", "down", "errors", "seconds")}


def monitor(rec: Path) -> dict:
    """rec/cold: run 1, the adapter's warm-up from T0 with no cache (its monitor phase stopped: no adapter call after
    it, so the relays' totals are the warm-up's); rec/run: run 2, the warm-up from run 1's cache, then the monitor.

    The monitor runs each adapter call as its child (`--node cmd:`, under its own GNU time for `time-adapter.txt`)
    and waits for it, so GNU time's report of the monitor counts those calls too: its CPU seconds are the monitor's,
    the adapter calls' and their timing wrappers', its peak RSS the largest of them. The monitor's own CPU and peak
    are its 5-s samples' (utime + stime, VmHWM)."""
    cold, run = rec / "cold", rec / "run"
    cph = phases(cold / "phases.tsv")
    if (cold / "time-adapter.txt").exists():
        raise ValueError("cold/: the adapter was called after the warm-up; its relays' totals are not the warm-up's")
    view = json.loads((cold / "warmup-view.json").read_text())
    cold_out = {**gnu_time(cold / "time-warmup.txt"), "phase_s": round(cph["warm-up end"] - cph["warm-up start"], 1),
                "final_height": view["finalHeight"], "final_blocks": len(view["finalBlocks"]),
                "keys": len(view["keySets"][0]["keys"]),
                "lez": _totals(cold / "rpc-lez.json"), "node": _totals(cold / "rpc-node.json")}
    ph = phases(run / "phases.tsv")
    warm, mon = gnu_time(run / "time-warmup.txt"), gnu_time(run / "time-monitor.txt")
    calls = adapter_calls(run / "time-adapter.txt")
    walls = sorted(c["wall_s"] for c in calls)
    rows = samples(run / "samples.tsv")
    m0, m1 = ph["monitor start"], ph["monitor stop (SIGTERM)"]
    lez, eth, node = (series(run / f"rpc-{n}.series.jsonl") for n in ("lez", "eth", "node"))
    # Steady state: from the relays' first minute mark a full minute after the monitor started, to their last before
    # the stop.
    steady = {n: window(s, m0 + 60, m1) for n, s in (("lez", lez), ("eth", eth), ("node", node))}
    cpu, span = _cpu_between(rows, steady["lez"]["from"], steady["lez"]["to"])
    adapter_cpu = sum(c["cpu_s"] for c in calls)
    alerts = [json.loads(line) for line in (run / "alerts.jsonl").read_text().splitlines() if line.strip()]
    kinds: dict[str, int] = {}
    for a in alerts:
        kinds[f'{a.get("level")} {a.get("kind")}'] = kinds.get(f'{a.get("level")} {a.get("kind")}', 0) + 1
    return {
        "cold_warmup": cold_out,
        "warmup": {**warm, "phase_s": round(ph["warm-up end"] - ph["warm-up start"], 1)},
        "monitor_phase_s": round(m1 - m0, 1),
        "monitor": mon,
        "monitor_rss_kib_max_sampled": max(int(r["rss_kb"]) for r in rows),
        "monitor_own_cpu_s": float(rows[-1]["cpu_s"]),
        "monitor_own_hwm_kib": max(int(r["hwm_kb"]) for r in rows),
        "monitor_cpu_share_steady": round(cpu / span, 5),
        "adapter": {"calls": len(calls), "exits_nonzero": sum(c["exit"] != 0 for c in calls), "cpu_s_total": round(adapter_cpu, 2),
                    "cpu_s_median": round(statistics.median(c["cpu_s"] for c in calls), 3),
                    "wall_s_median": round(statistics.median(walls), 2), "wall_s_max": walls[-1],
                    "rss_kib_max": max(c["rss_kib"] for c in calls), "calls_per_hour": round(len(calls) / (m1 - m0) * 3600, 1)},
        # GNU time's CPU of the monitor already holds its adapter calls' (see above): not added again.
        "cpu_share_with_adapter": round(mon["cpu_s"] / (m1 - m0), 5),
        "steady": steady,
        "lez_by_method": json.loads((run / "rpc-lez.json").read_text())["by"],
        "alerts": kinds,
    }


def heights(log: Path) -> list[tuple[float, int]]:
    """The sequencer's `Block created block_id=N` lines: (unix time, N)."""
    out = []
    for line in log.read_text(errors="replace").splitlines():
        m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z .*Block created block_id=(\d+)", line)
        if m:
            t = datetime.fromisoformat(m.group(1)[:26]).replace(tzinfo=timezone.utc).timestamp()
            out.append((t, int(m.group(2))))
    return out


def height_at(hs: list[tuple[float, int]], t: float) -> int:
    h = 1
    for ht, n in hs:
        if ht > t:
            break
        h = n
    return h


def importer(run: Path, sequencer_log: Path) -> dict:
    d = run / "importer"
    ph = phases(d / "phases.tsv")
    t0, t1 = ph["daemon start"], ph["daemon stop (SIGTERM)"]
    tv = gnu_time(d / "time-daemon.txt")
    rows = samples(d / "samples.tsv")
    events = [json.loads(line) for line in (d / "daemon.jsonl").read_text().splitlines() if line.startswith("{")]
    imported = [e for e in events if e.get("event") == "root-imported"]
    tx_events = [e for e in events if e.get("event") in ("root-import-unconfirmed", "root-imported")]
    lez, eth = series(d / "rpc-lez.series.jsonl"), series(d / "rpc-eth.series.jsonl")
    lw, ew = window(lez, t0, t1 + 60), window(eth, t0, t1 + 60)
    hs = heights(sequencer_log)
    # Every round reads the zone's blocks from 1 to its head (step 4, burns past the accepted count:
    # cli/src/relayerd.rs `round` -> lez::history_of -> Sequencer::included, cli/src/lez.rs): one getLastBlockId, then
    # getBlockRange calls of at most 1,024 blocks. In the minutes with no import nearby (no import line within 15 s of
    # the minute), rounds = requests / (1 + ceil(head / 1024)) and a round's bytes = down / rounds; fitted by least
    # squares as fixed + per_block x head, the head taken at the minute's middle.
    pts, minutes = [], []
    for a, b in zip(lez, lez[1:]):
        if any(a["t"] - 15 <= e["t"] <= b["t"] + 15 for e in tx_events) or not (t0 <= a["t"] and b["t"] <= t1):
            continue
        h = height_at(hs, (a["t"] + b["t"]) / 2)
        rounds = (b["requests"] - a["requests"]) / (1 + math.ceil(h / 1024))
        if rounds > 0 and h > 0:
            pts.append((h, (b["down"] - a["down"]) / rounds))
            minutes.append({"t": round(b["t"] - t0), "rounds": round(rounds, 2), "head": h, "down": b["down"] - a["down"],
                            "round_bytes": round((b["down"] - a["down"]) / rounds)})
    n = len(pts)
    mh, mb = sum(h for h, _ in pts) / n, sum(v for _, v in pts) / n
    slope = sum((h - mh) * (v - mb) for h, v in pts) / sum((h - mh) ** 2 for h, _ in pts)
    fixed = mb - slope * mh
    cpu_all = float(rows[-1]["cpu_s"]) - float(rows[0]["cpu_s"])
    by = json.loads((d / "rpc-lez.json").read_text())["by"]
    # Each read of the history starts with one getLastBlockId: every round's step 4, and step 0's in an import period.
    reads = by["getLastBlockId"]["n"]
    return {
        "daemon_s": round(t1 - t0, 1),
        "daemon": tv,
        "cpu_share": round(tv["cpu_s"] / (t1 - t0), 5),
        "cpu_s_sampled": round(cpu_all, 2),
        "rss_kib_median": int(statistics.median(int(r["rss_kb"]) for r in rows)),
        "rss_kib_max_sampled": max(int(r["rss_kb"]) for r in rows),
        "imports": len(imported), "deposits_recorded": sum(1 for n in ph if n.startswith("deposit ") and "FAILED" not in n),
        "import_every_s": int(re.search(r"import-every (\d+)", (d / "machine.txt").read_text()).group(1)),
        "poll_s": int(re.search(r"poll-secs (\d+)", (d / "machine.txt").read_text()).group(1)),
        "lez": lw, "eth": ew,
        "lez_by_method": by,
        "history_reads": reads,
        "head_start": height_at(hs, t0), "head_end": height_at(hs, t1),
        "round_fit": {"fixed_bytes": round(fixed), "bytes_per_block": round(slope), "minutes": n},
        "first_quiet_minute": minutes[0], "last_quiet_minute": minutes[-1],
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("monitor", "importer"):
        print(__doc__, file=sys.stderr)
        return 2
    run = Path(argv[1])
    out = monitor(run) if argv[0] == "monitor" else importer(run / "run", run / "zone" / "logs" / "sequencer.log")
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
