#!/usr/bin/env python3
"""LEZ v0.4.0's device proofs at the declared minimum, from what lez/results/p4-minimum/minimum.py wrote under
runs/<tag>/<job>/ (jobs `attest-pad` and `bridge-pad`: the private attestation, claim and burn padded as LEZ's wallet
pads every private transaction, which is the shape the binaries prove by default), at 8 CPUs (the declared minimum:
`proofs`) and at 16 CPUs (what an 8-core laptop's 16 threads give: `at_16_cpus`). Beside each proof, the release
candidates' padded pass at the same CPU count (lez/results/p4-minimum/summary-pad.json).

    python3 -I lez/results/v0.4.0/p4-minimum/summarize.py           # prints the tables, writes summary.json
    python3 -I lez/results/v0.4.0/p4-minimum/summarize.py --check   # recomputes and compares with summary.json

The logs are parsed by the release candidates' own parser (lez/results/p4-minimum/summarize.py `parse_log`): the
binary's "REAL PROOF" lines and r0vm's per-session lines (RISC0_INFO=1, RUST_LOG=info). Standard library only.
"""
import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
RC = HERE.parents[1] / "p4-minimum"
sys.path.insert(0, str(RC))
from summarize import parse_log  # noqa: E402
from summarize_scale import cell, machine, short  # noqa: E402

GIB = 1 << 30
LABELS = {"attest-pad": "private attestation", "bridge-pad": "private claim"}
PROOFS = ("private attestation", "private claim", "private burn")


def runs_of(job_dir: pathlib.Path, job: str) -> list:
    c = json.loads((job_dir / "container.json").read_text())
    out = []
    for rd in sorted(job_dir.glob("run-*"), key=lambda p: int(p.name.split("-")[1])):
        r = json.loads((rd / "run.json").read_text())
        parsed = parse_log((rd / "prove.log").read_text(errors="replace"), LABELS[job])
        out.append({"container": str(job_dir.relative_to(HERE)), "machine": machine(c), "cpus": int(c.get("nproc")),
                    "r0vm": c.get("r0vm_version"),
                    "image_ids": c.get("image_ids"), "inputs_equal_manifest": c.get("input_hashes_equal_manifest"),
                    "run": r["run"], "exit_code": r["exit_code"], "wall_s": r["wall_s"], "gnu_time": r["gnu_time"],
                    "sampled_max": r["sampled"]["max"], "settle_exit": r["settle_exit"],
                    "tamper": [t["settle_exit"] for t in r["tamper"]], "proofs": parsed["proofs"]})
    return out


def summary() -> dict:
    runs = []
    for job in ("attest-pad", "bridge-pad"):
        for d in sorted(HERE.glob(f"runs/*/{job}")):
            if (d / "container.json").exists():
                runs.extend({"job": job, **r} for r in runs_of(d, job))
    rc = json.loads((RC / "summary-pad.json").read_text())["proofs"]
    out = {"runs": runs, "proofs": {}}
    for label in PROOFS:
        got = [(r, p) for r in runs for p in r["proofs"] if p["label"] == label and r["cpus"] == 8]
        if not got:
            continue
        times = [p["execute_and_prove_s"] for _, p in got]
        circuit = [max(p["proven_sessions"], key=lambda s: s["user_cycles"]) for _, p in got]
        transitions = [sorted((s for s in p["proven_sessions"] if s is not c), key=lambda s: s["user_cycles"])
                       for (_, p), c in zip(got, circuit)]
        med = round(statistics.median(times), 1)
        rc8 = rc[label]["median_s"]["8"]
        out["proofs"][label] = {
            "execute_and_prove_s": times, "median_s": med,
            "user_cycles": sorted({p["user_cycles"] for _, p in got}),
            "segments": sorted({p["segments"] for _, p in got}),
            "total_cycles": sorted({p["total_cycles"] for _, p in got}),
            "circuit_user_cycles": sorted({s["user_cycles"] for s in circuit}),
            "circuit_segments_total_cycles": sorted({(s["segments"], s["total_cycles"]) for s in circuit}),
            "transitions": sorted({tuple((s["user_cycles"], s["segments"], s["total_cycles"]) for s in t)
                                   for t in transitions}),
            "peak_rss_gib": round(max(int(r["gnu_time"].get("max_rss_kib", 0)) * 1024 for r, _ in got) / GIB, 2),
            "peak_container_gib": round(max(r["sampled_max"]["cgroup_current_bytes"] for r, _ in got) / GIB, 2),
            "receipt_bytes": sorted({p["receipt_bytes"] for _, p in got}),
            "tx_bytes": sorted({p["tx_bytes"] for _, p in got}),
            "settled_with_receipt_verified": sum(1 for r, _ in got if r["settle_exit"] == 0), "of": len(got),
            "tamper_settle_exits": [t for r, _ in got for t in r["tamper"]],
            "release_candidates_padded_median_s_8cpu": rc8,
            "release_candidates_circuit_user_cycles": rc[label]["circuit_user_cycles"],
            "over_release_candidates": round(med / rc8, 2),
        }
    at16 = {}
    for label in PROOFS:
        got = [(r, p) for r in runs for p in r["proofs"] if p["label"] == label and r["cpus"] == 16]
        if not got:
            continue
        times = [p["execute_and_prove_s"] for _, p in got]
        med = round(statistics.median(times), 1)
        rc16 = rc[label]["median_s"]["16"]
        at16[label] = {
            "execute_and_prove_s": times, "median_s": med,
            "user_cycles": sorted({p["user_cycles"] for _, p in got}),
            "circuit_user_cycles": sorted({max(p["proven_sessions"], key=lambda s: s["user_cycles"])["user_cycles"]
                                           for _, p in got}),
            "peak_rss_gib": round(max(int(r["gnu_time"].get("max_rss_kib", 0)) * 1024 for r, _ in got) / GIB, 2),
            "peak_container_gib": round(max(r["sampled_max"]["cgroup_current_bytes"] for r, _ in got) / GIB, 2),
            "receipt_bytes": sorted({p["receipt_bytes"] for _, p in got}),
            "tx_bytes": sorted({p["tx_bytes"] for _, p in got}),
            "settled_with_receipt_verified": sum(1 for r, _ in got if r["settle_exit"] == 0), "of": len(got),
            "release_candidates_padded_median_s_16cpu": rc16,
            "over_release_candidates": round(med / rc16, 2),
        }
    if at16:
        out["at_16_cpus"] = at16
    return out


def table(s: dict) -> str:
    rng = lambda xs: f"{xs[0]:,}" if len(xs) == 1 else f"{xs[0]:,}–{xs[-1]:,}"  # noqa: E731
    rows = ["| proof (padded, LEZ v0.4.0) | 8 CPUs: `execute_and_prove` (s), each run | median | release candidates' "
            "median (s) | user cycles proven (segments) | LEZ's circuit: user cycles | its segments (cycles with padding) "
            "| peak GiB, r0vm RSS / container | receipt (B) | transaction (B) | settled, receipt verified |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for label, p in s["proofs"].items():
        rows.append(
            f"| {label} | {cell(p['execute_and_prove_s'])} | {p['median_s']} | "
            f"{p['release_candidates_padded_median_s_8cpu']} ({p['over_release_candidates']}×) | "
            f"{rng(p['user_cycles'])} ({'/'.join(map(str, p['segments']))}) | {rng(p['circuit_user_cycles'])} | "
            f"{', '.join(f'{a} ({b:,})' for a, b in p['circuit_segments_total_cycles'])} | "
            f"{p['peak_rss_gib']:.2f} / {p['peak_container_gib']:.2f} | {rng(p['receipt_bytes'])} | "
            f"{rng(p['tx_bytes'])} | {p['settled_with_receipt_verified']} of {p['of']} |")
    if s.get("at_16_cpus"):
        rows += ["", "| proof (padded, LEZ v0.4.0) | 16 CPUs: `execute_and_prove` (s), each run | median | release "
                 "candidates' median (s) | LEZ's circuit: user cycles | peak GiB, r0vm RSS / container | receipt (B) | "
                 "transaction (B) | settled, receipt verified |",
                 "|---|---|---:|---:|---:|---:|---:|---:|---|"]
        for label, p in s["at_16_cpus"].items():
            rows.append(
                f"| {label} | {cell(p['execute_and_prove_s'])} | {p['median_s']} | "
                f"{p['release_candidates_padded_median_s_16cpu']} ({p['over_release_candidates']}×) | "
                f"{rng(p['circuit_user_cycles'])} | {p['peak_rss_gib']:.2f} / {p['peak_container_gib']:.2f} | "
                f"{rng(p['receipt_bytes'])} | {rng(p['tx_bytes'])} | {p['settled_with_receipt_verified']} of {p['of']} |")
    rows += ["", "| container (job, run) | CPUs | CPU, cloud region | r0vm | `execute_and_prove` (s) | tamper: settle exit |",
             "|---|---:|---|---|---|---|"]
    for r in s["runs"]:
        times = "; ".join(f"{p['label']} {p['execute_and_prove_s']:.1f}" for p in r["proofs"])
        rows.append(f"| `{r['container']}` run {r['run']} | {r['machine']['nproc']} | {short(r['machine'])} | "
                    f"{r['r0vm']} | {times} | {r['tamper'] or '–'} |")
    return "\n".join(rows)


def main() -> int:
    s = json.loads(json.dumps(summary()))  # tuples as JSON gives them back
    if sys.argv[1:] == ["--check"]:
        committed = json.loads((HERE / "summary.json").read_text())
        if committed != s:
            print("summarize.py --check: summary.json differs from the runs' logs")
            return 1
        print(f"summarize.py --check: summary.json is what runs/ gives ({len(s['runs'])} runs)")
        return 0
    print(table(s))
    (HERE / "summary.json").write_text(json.dumps(s, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
