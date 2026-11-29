#!/usr/bin/env python3
"""Record a finished GitHub Actions run of this repository: its jobs and the logs of the jobs named.

    python3 -I scripts/fetch-ci-run.py RUN_ID OUT_DIR [JOB_NAME_PREFIX ...]

Reads with the GitHub CLI (`gh api`, read-only calls of public data): the run, every job of it (name, conclusion,
times, steps with their conclusions) and, for each job whose name starts with one of the prefixes given (all jobs
when none is given), its log as GitHub serves it, stored gzip-compressed byte for byte (`logs/<job>.log.gz`, the
job name's characters other than letters, digits, '.', '-' and '_' replaced by '_'). Each job also says where it ran:
`labels` (the runner labels the jobs API lists for it) and `ran_on`, "desktop" when they include `self-hosted` (the
owner's desktop runners, the repository's only self-hosted ones: .github/workflows/ci.yml's header), "hosted" (GitHub's
runners) otherwise, null for a job no runner took (skipped, or cancelled before it started). Writes OUT_DIR/run.json and
OUT_DIR/SHA256SUMS (every file written, SHA-256 of the bytes as stored; of each log also of its uncompressed bytes,
as `<sha256>  logs/<job>.log`). Refuses a run that is not completed. Nothing is sent but these reads.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = "rainbowpuffpuff/ferrata"


def gh(path: str, raw: bool = False):
    out = subprocess.run(["gh", "api", path], capture_output=True, check=True).stdout
    return out if raw else json.loads(out)


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def where(job: dict) -> tuple:
    """(the job's runner labels, where it ran: "desktop" for the self-hosted desktop runners, "hosted" for GitHub's
    runners, None when no runner took it: the jobs API gives such a job no runner name)."""
    labels = list(job.get("labels") or [])
    if not job.get("runner_name"):
        return labels, None
    return labels, ("desktop" if "self-hosted" in labels else "hosted")


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    run_id, out = argv[1], Path(argv[2])
    prefixes = argv[3:]
    run = gh(f"repos/{REPO}/actions/runs/{run_id}")
    if run["status"] != "completed":
        print(f"run {run_id} is {run['status']}, not completed", file=sys.stderr)
        return 1
    jobs = []
    page = 1
    while True:
        got = gh(f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100&page={page}")
        jobs += got["jobs"]
        if len(jobs) >= got["total_count"] or not got["jobs"]:
            break
        page += 1
    record = {
        "repository": REPO,
        "run": {k: run[k] for k in ("id", "name", "event", "head_branch", "head_sha", "status", "conclusion",
                                    "run_attempt", "created_at", "run_started_at", "updated_at", "html_url")},
        "jobs": [],
    }
    (out / "logs").mkdir(parents=True, exist_ok=True)
    sums = []
    for job in sorted(jobs, key=lambda j: j["name"]):
        entry = {k: job[k] for k in ("id", "name", "status", "conclusion", "started_at", "completed_at", "head_sha")}
        entry["labels"], entry["ran_on"] = where(job)
        entry["steps"] = [{k: s[k] for k in ("number", "name", "status", "conclusion")} for s in job["steps"]]
        if not prefixes or any(job["name"].startswith(p) for p in prefixes):
            text = gh(f"repos/{REPO}/actions/jobs/{job['id']}/logs", raw=True)
            rel = f"logs/{safe(job['name'])}.log"
            packed = gzip.compress(text, mtime=0)
            (out / f"{rel}.gz").write_bytes(packed)
            entry["log"] = f"{rel}.gz"
            sums.append((hashlib.sha256(packed).hexdigest(), f"{rel}.gz"))
            sums.append((hashlib.sha256(text).hexdigest(), rel))
        record["jobs"].append(entry)
    body = (json.dumps(record, indent=1, ensure_ascii=False) + "\n").encode()
    (out / "run.json").write_bytes(body)
    sums.append((hashlib.sha256(body).hexdigest(), "run.json"))
    (out / "SHA256SUMS").write_text("".join(f"{h}  {p}\n" for h, p in sorted(sums, key=lambda x: x[1])))
    print(f"run {run_id} ({run['head_sha'][:8]}, {run['conclusion']}): {len(jobs)} jobs, "
          f"{sum(1 for j in record['jobs'] if 'log' in j)} logs -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
