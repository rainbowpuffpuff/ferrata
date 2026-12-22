"""RFP-022 P.6: two daemons measured for over two hours each, every figure rebuilt from the runs' raw records by
bench/perf/daemon_resources.py and held to the figures stated here, in the runs' READMEs, in EVIDENCE rows 343 and 344,
in the status row and in docs/performance.md's RFP-022 §P.6 table.

  e2e/runs/monitor-public-v041-1   `monitor run --dry-run` on LEZ's public testnet and Sepolia, its node view through
                                   deploy/testnet/host/bin/ferrata-bridge-nodeview (cold/: the adapter's warm-up from T0
                                   with no cache; run/: the monitor)
  e2e/runs/importer-daemon-v041-1  `ferrata-relayer --import-roots` on a local LEZ v0.4.1 zone (blocks every 3 s) and a
                                   local Ethereum (anvil), a deposit and its record every 900 s
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from .core import check, fail_if

MON = "e2e/runs/monitor-public-v041-1"
IMP = "e2e/runs/importer-daemon-v041-1"
TOOL = "bench/perf/daemon_resources.py"
EVIDENCE_DOC = "docs/EVIDENCE.md"
STATUS_DOC = "docs/requirements-status.md"
PERF_DOC = "docs/performance.md"
MIB = 1024 * 1024
PERF_MONITOR = "| `monitor` with its LEZ traffic"
PERF_IMPORTER = "| the root importer as a daemon"

# The figures as the records give them (daemon_resources.py's output); the documents write them rounded (below).
MONITOR = {
    "cold_wall_s": 2184.7, "cold_cpu_s": 3.81, "cold_rss_kib": 25264, "cold_final_height": 26202, "cold_blocks": 4338,
    "cold_keys": 6, "cold_lez_requests": 4361, "cold_lez_up": 1046641, "cold_lez_down": 26200240,
    "phase_s": 7805.7, "monitor_cpu_s": 50.2, "monitor_rss_kib": 26408, "monitor_own_cpu_s": 12.31,
    "monitor_own_hwm_kib": 19000, "adapter_calls": 497, "adapter_failed": 1, "adapter_cpu_s": 31.92,
    "adapter_rss_kib": 26408, "share": 0.00643, "lez_requests": 2235, "lez_up": 536889, "lez_down": 5112829,
    "lez_errors": 0, "eth_requests": 2473, "eth_up": 799326, "eth_down": 11512641,
    "alerts": {"info started": 1, "warn not-a-watcher": 1, "critical finalized-wrong": 1, "warn poll-failed": 12,
               "warn node-unreadable": 1, "info stopped": 1},
}
IMPORTER = {
    "daemon_s": 8103.0, "cpu_s": 12.87, "max_rss_kib": 85060, "exit": 0, "rss_kib_median": 37800, "imports": 8,
    "deposits": 8, "history_reads": 629, "head_start": 70, "head_end": 2771, "lez_requests": 2019, "lez_up": 426212,
    "lez_down": 1977914776, "lez_errors": 0, "eth_requests": 13984, "eth_up": 3262492, "eth_down": 6230122,
    "round_fit": {"fixed_bytes": 1715829, "bytes_per_block": 1006, "minutes": 122},
    "first_quiet_minute": {"t": 118, "rounds": 4.0, "head": 100, "down": 7365901, "round_bytes": 1841475},
    "last_quiet_minute": {"t": 8049, "rounds": 4.0, "head": 2743, "down": 17916871, "round_bytes": 4479218},
}


def _tool(root: Path):
    spec = importlib.util.spec_from_file_location("daemon_resources", root / TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _text(ctx, rel: str) -> str:
    return ctx.path(rel).read_text(encoding="utf-8")


def _rows(ctx) -> dict:
    out = {}
    for line in _text(ctx, EVIDENCE_DOC).splitlines():
        for n in (343, 344):
            if line.startswith(f"| {n} | "):
                out[f"EVIDENCE row {n}"] = line
    rfp = None
    for line in _text(ctx, STATUS_DOC).splitlines():
        if line.startswith("## RFP-02"):
            rfp = line[3:10]
        if rfp == "RFP-022" and line.startswith("| P.6 | "):
            out["RFP-022 P.6"] = line
    return out


def _perf_rows(ctx) -> dict:
    """docs/performance.md's RFP-022 §P.6 table rows of these two runs, by their first cell."""
    section = _text(ctx, PERF_DOC).split("### P.6 Off-chain compute (RFP-022)", 1)[-1].split("\n### ", 1)[0]
    out = {}
    for line in section.splitlines():
        if line.startswith(PERF_MONITOR):
            out["monitor"] = line
        elif line.startswith(PERF_IMPORTER):
            out["importer"] = line
    return out


def _same(problems: list, source: str, name: str, actual, stated) -> None:
    if actual != stated:
        problems.append(f"{source}: {name}: recomputed {actual!r}, stated {stated!r}")


def _states(problems: list, where: str, text: str | None, fragments) -> None:
    if text is None:
        problems.append(f"{where}: not found")
        return
    for fragment in fragments:
        if fragment not in text:
            problems.append(f"{where}: the figure {fragment!r} is absent")


def _mib(n: float) -> str:
    return f"{n / MIB:.1f} MiB"


def _monitor_fragments(m: dict) -> list[str]:
    """The monitor's figures as the README, EVIDENCE row 343 and the status row write them."""
    s, a = m["steady"], m["adapter"]
    return [
        f"{m['monitor_phase_s'] / 60:.0f} min",
        f"{m['cpu_share_with_adapter']:.4f} of a core",
        f"peak RSS {_mib(m['monitor_own_hwm_kib'] * 1024)}",
        f"{a['calls']:,} adapter calls",
        f"{_mib(a['rss_kib_max'] * 1024)} a call",
        f"LEZ {s['lez']['req_per_s']:.2f} requests a second",
        f"{s['lez']['up_per_day_mib']:,.1f} MiB up and {s['lez']['down_per_day_mib']:,.1f} MiB down a day",
        f"Sepolia {s['eth']['up_per_day_mib']:,.1f} MiB up and {s['eth']['down_per_day_mib']:,.1f} MiB down a day",
        f"{m['cold_warmup']['final_blocks']:,} final blocks",
        f"{m['cold_warmup']['wall_s']:,.1f} s",
        f"{m['cold_warmup']['cpu_s']:.2f} CPU s",
        f"{m['cold_warmup']['lez']['down'] / 1e6:.1f} MB down",
    ]


def _importer_fragments(i: dict) -> list[str]:
    fit, first, last = i["round_fit"], i["first_quiet_minute"], i["last_quiet_minute"]
    return [
        f"{i['daemon_s'] / 60:.0f} min",
        f"{i['cpu_share']:.4f} of a core",
        f"RSS {_mib(i['rss_kib_median'] * 1024)} median",
        f"peak {_mib(i['daemon']['max_rss_kib'] * 1024)}",
        f"{i['imports']} roots imported",
        f"{fit['fixed_bytes'] / 1e6:.2f} MB plus {fit['bytes_per_block']:,} B a block",
        f"{first['round_bytes'] / 1e6:.2f} MB a round at head {first['head']:,}",
        f"{last['round_bytes'] / 1e6:.2f} MB at head {last['head']:,}",
        f"Ethereum {i['eth']['req_per_s']:.2f} requests a second",
    ]


def recompute(root: Path, mon: Path, imp: Path) -> tuple[dict, dict, dict, dict]:
    """daemon_resources.py's figures of both runs (`m`, `i`) and, from them, the ones this module states (`got_m`,
    `got_i`: MONITOR's and IMPORTER's keys)."""
    dr = _tool(root)
    m = dr.monitor(mon)
    i = dr.importer(imp / "run", imp / "zone" / "logs" / "sequencer.log")
    cw, s, a = m["cold_warmup"], m["steady"], m["adapter"]
    got_m = {"cold_wall_s": cw["wall_s"], "cold_cpu_s": cw["cpu_s"], "cold_rss_kib": cw["max_rss_kib"],
             "cold_final_height": cw["final_height"], "cold_blocks": cw["final_blocks"], "cold_keys": cw["keys"],
             "cold_lez_requests": cw["lez"]["requests"], "cold_lez_up": cw["lez"]["up"], "cold_lez_down": cw["lez"]["down"],
             "phase_s": m["monitor_phase_s"], "monitor_cpu_s": m["monitor"]["cpu_s"],
             "monitor_rss_kib": m["monitor"]["max_rss_kib"], "monitor_own_cpu_s": m["monitor_own_cpu_s"],
             "monitor_own_hwm_kib": m["monitor_own_hwm_kib"], "adapter_calls": a["calls"],
             "adapter_failed": a["exits_nonzero"], "adapter_cpu_s": a["cpu_s_total"], "adapter_rss_kib": a["rss_kib_max"],
             "share": m["cpu_share_with_adapter"], "lez_requests": s["lez"]["requests"], "lez_up": s["lez"]["up"],
             "lez_down": s["lez"]["down"], "lez_errors": s["lez"]["errors"], "eth_requests": s["eth"]["requests"],
             "eth_up": s["eth"]["up"], "eth_down": s["eth"]["down"], "alerts": m["alerts"]}
    got_i = {"daemon_s": i["daemon_s"], "cpu_s": i["daemon"]["cpu_s"], "max_rss_kib": i["daemon"]["max_rss_kib"],
             "exit": i["daemon"]["exit"], "rss_kib_median": i["rss_kib_median"], "imports": i["imports"],
             "deposits": i["deposits_recorded"], "history_reads": i["history_reads"], "head_start": i["head_start"],
             "head_end": i["head_end"], "lez_requests": i["lez"]["requests"], "lez_up": i["lez"]["up"],
             "lez_down": i["lez"]["down"], "lez_errors": i["lez"]["errors"], "eth_requests": i["eth"]["requests"],
             "eth_up": i["eth"]["up"], "eth_down": i["eth"]["down"], "round_fit": i["round_fit"],
             "first_quiet_minute": i["first_quiet_minute"], "last_quiet_minute": i["last_quiet_minute"]}
    return m, i, got_m, got_i


@check(id="p6-daemons-resources", family="record", rows=("RFP-022 P.6",), evidence=(343, 344), mode="offline", tier="quick",
       title="The importer as a daemon and `monitor` with its LEZ traffic: CPU, memory and bytes each way, two hours each",
       what="every figure of the two runs rebuilt from their raw records by bench/perf/daemon_resources.py: GNU time's "
            "reports, the adapter's line a call, the 5-s process samples, the counting relays' totals and minute series, "
            "the phases, the importer's lines and the zone's sequencer log",
       against="the figures stated here, the runs' READMEs, EVIDENCE rows 343 and 344, RFP-022 P.6's status row and "
               "the two rows of docs/performance.md's RFP-022 §P.6 table",
       inputs=(TOOL, f"{MON}/README.md", f"{IMP}/README.md", f"{IMP}/zone/logs/sequencer.log", EVIDENCE_DOC, STATUS_DOC,
               PERF_DOC,
               *(f"{MON}/cold/{f}" for f in ("phases.tsv", "time-warmup.txt", "warmup-view.json", "rpc-lez.json",
                                               "rpc-node.json")),
               *(f"{MON}/run/{f}" for f in ("phases.tsv", "time-warmup.txt", "time-monitor.txt", "time-adapter.txt",
                                              "samples.tsv", "rpc-lez.json", "rpc-lez.series.jsonl", "rpc-eth.series.jsonl",
                                              "rpc-node.series.jsonl", "alerts.jsonl")),
               *(f"{IMP}/run/importer/{f}" for f in ("phases.tsv", "time-daemon.txt", "samples.tsv", "daemon.jsonl",
                                                       "machine.txt", "rpc-lez.json", "rpc-lez.series.jsonl",
                                                       "rpc-eth.series.jsonl"))))
def daemons_resources(ctx):
    problems: list[str] = []
    m, i, got_m, got_i = recompute(ctx.root, ctx.path(MON), ctx.path(IMP))
    for k, v in MONITOR.items():
        _same(problems, MON, k, got_m.get(k), v)
    for k, v in IMPORTER.items():
        _same(problems, IMP, k, got_i.get(k), v)
    if set(MONITOR) != set(got_m) or set(IMPORTER) != set(got_i):
        problems.append(f"{__name__}: the stated figures name {sorted(set(MONITOR) ^ set(got_m))} "
                        f"{sorted(set(IMPORTER) ^ set(got_i))} differently from what is recomputed")
    _same(problems, MON, "the monitor phase at least two hours", m["monitor_phase_s"] >= 7200, True)
    _same(problems, IMP, "the daemon's phase at least two hours", i["daemon_s"] >= 7200, True)
    rows = _rows(ctx)
    mf, imf = _monitor_fragments(m), _importer_fragments(i)
    _states(problems, f"{MON}/README.md", _text(ctx, f"{MON}/README.md"), mf)
    _states(problems, f"{IMP}/README.md", _text(ctx, f"{IMP}/README.md"), imf)
    _states(problems, "EVIDENCE row 343", rows.get("EVIDENCE row 343"), mf)
    _states(problems, "EVIDENCE row 344", rows.get("EVIDENCE row 344"), imf)
    _states(problems, "RFP-022 P.6", rows.get("RFP-022 P.6"), [mf[1], mf[6], imf[1], imf[5]])
    perf = _perf_rows(ctx)
    _states(problems, f"{PERF_DOC} §P.6, the monitor's row", perf.get("monitor"), [mf[1], mf[2], mf[6], mf[7]])
    _states(problems, f"{PERF_DOC} §P.6, the importer's row", perf.get("importer"), [imf[1], imf[2], imf[3], imf[5]])
    fail_if(problems, "the daemons' resource records differ from what is stated")
    cw = m["cold_warmup"]
    return [f"monitor: {m['monitor_phase_s']} s with {m['adapter']['calls']} adapter calls; {mf[1]}; LEZ "
            f"{m['steady']['lez']['requests']} requests, {m['steady']['lez']['up']:,} B up, {m['steady']['lez']['down']:,} B "
            f"down in the steady window; the adapter's cold start {cw['final_blocks']} blocks in {cw['wall_s']} s",
            f"importer: {i['daemon_s']} s, {i['imports']} roots imported, {i['history_reads']} reads of the history; {imf[1]}; LEZ "
            f"{i['lez']['down']:,} B down; a round {imf[5]} (fit over {i['round_fit']['minutes']} quiet minutes)"]
