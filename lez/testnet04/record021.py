#!/usr/bin/env python3
"""run-021's record: what a run on LEZ's public testnet kept, copied from its state into a directory of the repository,
every file scrubbed before it is written (lez/testnet04/run-021.sh calls this after each stage and session).

    python3 -I lez/testnet04/record021.py STATE KEYS RECORD URL ACCOUNTS_JSON TOOLS_SHA256 PROGRAMS_SHA256

STATE and KEYS are day1.sh's (FERRATA_DAY1_STATE, FERRATA_DAY1_KEYS); ACCOUNTS_JSON is `ferrata-day1 accounts --keys
KEYS` (ids, initial keys, deposit codes: nothing secret). The record is built in RECORD.new, checked, and only then moved
into place whole; a record that fails a check is not moved (exit 1: the previous one stays).
Environment (run-021.sh sets it): RECORD021_REPO (the tree run-021 was started from; default this file's), RECORD021_TOOL
(ferrata-day1: `secrets-check`), RECORD021_SCRUB (scripts/scrub_records.py), RECORD021_MODE (yes: follow-head),
RECORD021_TITLE (the README's title), RECORD021_KIT (the frozen kit: its SOURCE and run021.env are copied).

Copied (as the rc3 rehearsal's record, lez/testnet04/results/rehearsal-1, lays them out under state/):
  state/discover.json, run-log.txt, sessions.tsv, verify.json, finality.tsv, run021-events.tsv, run021-loop.tsv,
  run021.log, balances.jsonl, fund-daemon*.json*; kit/SOURCE, kit/run021.env, tools.sha256 (the kit's files);
  state/tx/<stage>/NN.tx (the signed bytes, public on the chain; not a deployment's, which are the program's segments:
  rebuilt by scripts/reproduce-image-ids.sh), NN.json, NN.result.json, stage.json (the store's);
  state/init/chain.json, requests.tsv, bootstrap.ssz (the checkpoint Init was signed from, kept beside the keys);
  state/instance.json; state/fetch/requests.tsv and proofs/ (every beacon and execution read, the storage proofs);
  state/daemon/updater.toml, daemon.log (gzip beyond 4 MB), state/<chain>/journal.tsv, state/ledger/run.tsv.
Never copied: any key file (*.key), the wallets' storage (storage.json: a seed), the followers' blocks and state
(blocks.borsh, follower.borsh: tens of MB, rebuilt by any replay).

Scrubbing, before a byte is written: this machine's paths (STATE, KEYS, the repository, the home directory, any
/home/<name>) become `STATE/`, `KEYS/`, `` and `~/`; a URL's userinfo, a query parameter or assignment named like a key,
token, secret or password, and a PEM private key block become `[redacted]`. Then, in RECORD.new: `ferrata-day1
secrets-check` searches every file for each key of KEYS (hex in either case, or raw) before anything is compressed, and
a file holding one is removed (named in scrub.txt); the files above 4 MB are gzipped; scripts/scrub_records.py
--check-only must pass. Both outputs go to scrub.txt.
"""
import csv
import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import time

STATE, KEYS, RECORD, URL, ACCOUNTS, TOOLS_SHA, PROGRAMS_SHA = sys.argv[1:8]
STATE, KEYS, RECORD = (os.path.realpath(p) for p in (STATE, KEYS, RECORD))
REPO = os.path.realpath(os.environ.get("RECORD021_REPO") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
HOME = os.path.realpath(os.path.expanduser("~"))
FOLLOW_HEAD = os.environ.get("RECORD021_MODE", "yes") == "yes"
KIT = os.environ.get("RECORD021_KIT", "")
NEW = RECORD + ".new"
NEVER = re.compile(r"(\.key$|(^|/)storage\.json$|(^|/)blocks\.borsh$|(^|/)follower\.borsh$|(^|/)wallet(/|$))")
SECRET_ASSIGN = re.compile(r"(?i)\b([A-Za-z_]*(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|secret[_-]?key|"
                           r"private[_-]?key|password|passwd|mnemonic)[A-Za-z_]*)(\s*[=:]\s*)(\"?)([^\s\",&]+)")
URL_USERINFO = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s@\"']+@")
URL_QUERY = re.compile(r"(?i)([?&](?:key|apikey|api_key|token|access_token|auth|secret)=)[^&\s\"']+")
PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)
ANY_HOME = re.compile(r"/(?:home|Users)/[^/\s\"']+")
GZIP_ABOVE = 4 * 1024 * 1024
scrubbed = []


def scrub_text(t):
    for path, to in sorted(((STATE, "STATE"), (KEYS, "KEYS"), (REPO, ""), (HOME, "~")), key=lambda p: -len(p[0])):
        t = t.replace(path + "/", (to + "/") if to else "").replace(path, to or ".")
    t = ANY_HOME.sub("~", t)
    t = PEM.sub("[redacted private key]", t)
    t = URL_USERINFO.sub(r"\1[redacted]@", t)
    t = URL_QUERY.sub(r"\1[redacted]", t)
    # an assignment that names a key FILE (the daemon's payer_key_file = "KEYS/daemon.key") keeps its path: a path is
    # not the key, and the scrubbed path names no machine
    t = SECRET_ASSIGN.sub(lambda m: m.group(0) if m.group(4).startswith(("KEYS/", "STATE/", "~/")) or m.group(4).endswith(".key")
                          else f"{m.group(1)}{m.group(2)}{m.group(3)}[redacted]", t)
    return t


def put(src, rel):
    """src copied to NEW/rel: any text (UTF-8, no NUL byte), whatever its name, scrubbed; binaries as they are; never a
    key, a wallet or a follower."""
    if not os.path.isfile(src) or NEVER.search(rel) or NEVER.search(src):
        return
    dst = os.path.join(NEW, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    data = open(src, "rb").read()
    try:
        t = data.decode("utf-8") if b"\0" not in data else None
    except UnicodeDecodeError:
        t = None
    if t is not None:
        s = scrub_text(t)
        if s != t:
            scrubbed.append(rel)
        open(dst, "wb").write(s.encode())
    else:
        open(dst, "wb").write(data)


# A deployment's signed bytes are the program's own segments (hundreds of kB, on chain, rebuilt byte for byte by
# scripts/reproduce-image-ids.sh; the build's paths inside them, a crate's source path for a panic message, are the
# pinned image's): not copied. Each one's hash, signers and nonces, size and result are (NN.json, NN.result.json).
DEPLOY_TX = re.compile(r"(^|/)deploy-[a-z]+/[0-9]{2}\.tx$")


def tree(src_dir, rel_dir, pattern="**/*"):
    for f in sorted(glob.glob(os.path.join(src_dir, pattern), recursive=True)):
        rel = os.path.join(rel_dir, os.path.relpath(f, src_dir))
        if os.path.isfile(f) and not DEPLOY_TX.search(rel):
            put(f, rel)


def load(path, default=None):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def tsv(path):
    try:
        return list(csv.DictReader(open(path), delimiter="\t"))
    except OSError:
        return []


shutil.rmtree(NEW, ignore_errors=True)
os.makedirs(NEW)
S = "state"
for name in ["discover.json", "run-log.txt", "sessions.tsv", "verify.json", "finality.tsv", "run021-events.tsv",
             "run021-loop.tsv", "run021.log", "balances.jsonl", "plan.txt", "inspect-discover.json", "fund-daemon.jsonl"]:
    put(os.path.join(STATE, name), os.path.join(S, name))
if KIT:
    put(os.path.join(KIT, "SOURCE"), os.path.join("kit", "SOURCE"))
    put(os.path.join(KIT, "run021.env"), os.path.join("kit", "run021.env"))
for f in sorted(glob.glob(os.path.join(STATE, "fund-daemon-*.json"))):
    put(f, os.path.join(S, "funding", os.path.basename(f)))
tree(os.path.join(KEYS, "tx"), os.path.join(S, "tx"))
tree(os.path.join(KEYS, "init"), os.path.join(S, "init"))
put(os.path.join(KEYS, "instance.json"), os.path.join(S, "instance.json"))
put(os.path.join(STATE, "fetch", "requests.tsv"), os.path.join(S, "fetch", "requests.tsv"))
tree(os.path.join(STATE, "fetch", "proofs"), os.path.join(S, "fetch", "proofs"))
D = os.path.join(STATE, "daemon")
put(os.path.join(D, "updater.toml"), os.path.join(S, "daemon", "updater.toml"))
put(os.path.join(D, "daemon.log"), os.path.join(S, "daemon", "daemon.log"))
for f in sorted(glob.glob(os.path.join(D, "state", "*", "journal.tsv"))):
    put(f, os.path.join(S, "daemon", os.path.relpath(f, D)))
put(os.path.join(D, "state", "ledger", "run.tsv"), os.path.join(S, "daemon", "state", "ledger", "run.tsv"))
put(ACCOUNTS, "accounts.json")
put(TOOLS_SHA, "tools.sha256")
put(PROGRAMS_SHA, "programs.sha256")

# ---- run.json and README.md, from the copied files ---------------------------------------------------------------
disc = load(os.path.join(STATE, "discover.json"), {})
acc = load(ACCOUNTS, {})
inst = load(os.path.join(KEYS, "instance.json"), {})
stages = []
for d in sorted(glob.glob(os.path.join(KEYS, "tx", "*"))):
    if not os.path.isdir(d) or d.endswith(".part"):
        continue
    metas = sorted(glob.glob(os.path.join(d, "[0-9][0-9].json")))
    results = [load(m.replace(".json", ".result.json")) for m in metas]
    done = [r for r in results if r]
    stages.append({
        "stage": os.path.basename(d), "signed": len(metas), "settled": len(done),
        "applied": sum(1 for r in done if r.get("status") == "applied"),
        "blocks": sorted({r.get("block") for r in done}),
        "gas_exec": sum(int(r.get("gas_exec") or 0) for r in done), "gas_stor": sum(int(r.get("gas_stor") or 0) for r in done),
        "fees": sum(int(r.get("fee_base") or 0) for r in done),
        "settled_on": sorted({r.get("settled_on", "final") for r in done}),
        "finalized": sum(1 for r in done if (r.get("final") or {}).get("finalized")),
        "bytes": sum(int(load(m, {}).get("bytes") or 0) for m in metas),
    })
sessions = tsv(os.path.join(STATE, "sessions.tsv"))
finality = tsv(os.path.join(STATE, "finality.tsv"))
daemon_rows = tsv(os.path.join(D, "state", "ledger", "run.tsv"))
events = tsv(os.path.join(STATE, "run021-events.tsv"))
verify = load(os.path.join(STATE, "verify.json"), {})
fin_counts = {}
for r in finality:
    k = "Finalized" if r.get("same_block") == "yes" and r.get("status_now") == "Finalized" else \
        ("moved or missing" if r.get("same_block") != "yes" else "not final yet")
    fin_counts[k] = fin_counts.get(k, 0) + 1
run = {
    "url": URL, "lez_tag": "v0.4.1", "mode": "follow-head" if FOLLOW_HEAD else "final",
    "zone_id": disc.get("zone_id"), "channel": (disc.get("getChannelId") or {}).get("result"),
    "accounts": {k: acc.get(k) for k in ("payer", "payer_public_key", "payer_deposit_code", "daemon", "daemon_public_key",
                                          "daemon_deposit_code")},
    "program": (acc.get("program") or {}).get("header"), "instance": inst.get("instance_id"),
    "checkpoint": inst.get("checkpoint"), "checkpoint_slot": inst.get("checkpoint_slot"),
    "stages": stages, "sessions": len(sessions),
    "sessions_applied": sum(1 for s in sessions if s.get("result") == "applied"),
    "daemon_transactions": len([r for r in daemon_rows if r.get("tx_hash")]),
    "daemon_payer_debit": sum(int(r.get("payer_debit") or 0) for r in daemon_rows),
    "finality": fin_counts, "finality_checked_utc": max((r.get("checked_utc", "") for r in finality), default=None),
    "verify": [{"check": c.get("check"), "ok": c.get("ok")} for c in verify.get("checks", [])],
    "first_event_utc": events[0]["utc"] if events else None, "last_event_utc": events[-1]["utc"] if events else None,
    "written_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
json.dump(run, open(os.path.join(NEW, "run.json"), "w"), indent=1)


def n(x):
    return f"{x:,}" if isinstance(x, int) else str(x)


TITLE = os.environ.get("RECORD021_TITLE") or "RFP-021's deployment on LEZ's public testnet (LEZ v0.4.1)"
L = [f"# {os.path.basename(RECORD)}: {TITLE}{', in follow-head mode' if FOLLOW_HEAD else ''}", ""]
L += [f"Written by `lez/testnet04/run-021.sh` (`record021.py`) at {run['written_utc']}; every figure below is from the files"
      " of this directory." + (" **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h):"
      " every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and"
      " `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result)."
      if FOLLOW_HEAD else " Every transaction counted as settled once its block was final on Bedrock."), ""]
L += ["| | |", "|---|---|",
      f"| endpoint | {URL} |", f"| zone id | `{run['zone_id']}` |", f"| channel | `{run['channel']}` |",
      f"| payer | `{run['accounts']['payer']}` (deposit code `{run['accounts']['payer_deposit_code']}`) |",
      f"| daemon key | `{run['accounts']['daemon']}` (deposit code `{run['accounts']['daemon_deposit_code']}`) |",
      f"| attestation program | `{run['program']}` |",
      f"| Sepolia instance | `{run['instance']}`, from checkpoint `{run['checkpoint']}` (slot {run['checkpoint_slot']}) |",
      f"| first and last event | {run['first_event_utc']} to {run['last_event_utc']} (`state/run021-events.tsv`) |", ""]
L += ["## Stages", "", "| stage | signed | settled | applied | blocks | bytes | exec gas | storage gas | fees | settled on | Finalized |",
      "|---|---|---|---|---|---|---|---|---|---|---|"]
for s in stages:
    L.append(f"| {s['stage']} | {s['signed']} | {s['settled']} | {s['applied']} | {', '.join(map(str, s['blocks'])) or '-'} | "
             f"{n(s['bytes'])} | {n(s['gas_exec'])} | {n(s['gas_stor'])} | {n(s['fees'])} | {', '.join(s['settled_on']) or '-'} | "
             f"{s['finalized']} of {s['settled']} |")
L += ["", "## The daemon's sessions", "",
      f"{run['sessions']} sessions (`state/sessions.tsv`), {run['sessions_applied']} of them applied an update; the daemon"
      f" sent {run['daemon_transactions']} transactions (`state/daemon/state/ledger/run.tsv`), its key debited"
      f" {n(run['daemon_payer_debit'])} in all.", ""]
if sessions:
    L += ["| started | seconds | result | finalized slot before | after | transactions | applied | debit |", "|---|---|---|---|---|---|---|---|"]
    for s in sessions[-12:]:
        L.append(f"| {s.get('started_utc')} | {s.get('seconds')} | {s.get('result')} | {s.get('finalized_slot_before')} | "
                 f"{s.get('finalized_slot_after')} | {s.get('transactions')} | {s.get('applied')} | {s.get('payer_debit')} |")
    if len(sessions) > 12:
        L.append(f"| … the {len(sessions) - 12} earlier sessions in `state/sessions.tsv` | | | | | | | |")
L += ["", "## Finality, read again later", ""]
if finality:
    L.append(f"`recheck-final` at {run['finality_checked_utc']}: " + ", ".join(f"{v} {k}" for k, v in sorted(fin_counts.items()))
             + f" of {len(finality)} recorded transactions (`state/finality.tsv`).")
else:
    L.append("Not read yet: `lez/testnet04/run-021.sh recheck-final URL` (read-only), about 8 h after the last transaction.")
L += ["", "## Checks", ""]
L += [f"- [{'ok' if c['ok'] else 'FAIL'}] {c['check']}" for c in run["verify"]] or ["- `day1.sh verify` not run yet."]
L += ["", "## Scrubbing", "",
      "Every file was scrubbed as it was copied (`record021.py`: this machine's paths, URL credentials, keys and tokens);"
      " no key file, wallet storage or follower state is copied, nor a deployment's signed bytes (the program's segments:"
      " on chain, and rebuilt byte for byte by scripts/reproduce-image-ids.sh; each one's hash, signers, nonces and size"
      " are in its `NN.json`). `scrub.txt`: `ferrata-day1 secrets-check` (every key of the run's key directory searched"
      " for in every file) and scripts/scrub_records.py --check-only on this directory.", ""]
L += ["## Re-check", "", "```sh",
      "python3 -I -m json.tool e2e/runs/" + os.path.basename(RECORD) + "/run.json",
      "lez/testnet04/run-021.sh recheck-final " + URL + "   # read-only: every recorded block Finalized?",
      "lez/testnet04/day1.sh verify " + URL + "             # read-only: the program, the instance, the attestation", "```", ""]
open(os.path.join(NEW, "README.md"), "w").write("\n".join(L))
open(os.path.join(NEW, "scrubbed-files.txt"), "w").write("".join(f"{r}\n" for r in sorted(set(scrubbed))))

# ---- the checks, in RECORD.new, before it replaces the record ----------------------------------------------------
report = []
tool = os.environ.get("RECORD021_TOOL")
if tool:
    # every key of KEYS searched for in every file, before anything is compressed (a key in a .gz would be hidden)
    for attempt in (1, 2):
        r = subprocess.run([tool, "secrets-check", "--keys", KEYS, "--dir", NEW], capture_output=True, text=True)
        report.append(f"$ ferrata-day1 secrets-check --keys KEYS --dir RECORD   (exit {r.returncode})\n{r.stdout.strip()}")
        if r.returncode == 0:
            break
        try:
            holding = json.loads(r.stdout.strip().splitlines()[-1])["holding_a_key"]
        except (ValueError, IndexError, KeyError):
            holding = None
        if attempt == 2 or not holding:
            open(os.path.join(NEW, "scrub.txt"), "w").write(scrub_text("\n\n".join(report) + "\n" + r.stderr))
            sys.exit(f"record021: secrets-check failed (exit {r.returncode}); the record was not replaced ({NEW})")
        for rel in holding:
            os.remove(os.path.join(NEW, rel))
            report.append(f"removed (it held a key): {rel}")
else:
    report.append("secrets-check not run (no RECORD021_TOOL)")
for root, _, files in os.walk(NEW):
    for name in files:
        f = os.path.join(root, name)
        if os.path.getsize(f) > GZIP_ABOVE and not name.endswith(".gz"):
            with open(f, "rb") as src, gzip.open(f + ".gz", "wb", mtime=0) as g:
                shutil.copyfileobj(src, g)
            os.remove(f)
            report.append(f"gzipped (above {GZIP_ABOVE} bytes): {os.path.relpath(f, NEW)}")
scrub = os.environ.get("RECORD021_SCRUB") or os.path.join(REPO, "scripts", "scrub_records.py")
open(os.path.join(NEW, "scrub.txt"), "w").write(scrub_text("\n\n".join(report) + "\n"))
r = subprocess.run([sys.executable, "-I", scrub, NEW, "--check-only"], capture_output=True, text=True)
report.append(f"$ python3 -I scripts/scrub_records.py RECORD --check-only   (exit {r.returncode})\n{(r.stdout + r.stderr).strip()}")
open(os.path.join(NEW, "scrub.txt"), "w").write(scrub_text("\n\n".join(report) + "\n"))
if r.returncode != 0:
    sys.exit(f"record021: scrub_records.py refused the record (exit {r.returncode}; scrub.txt); the record was not replaced ({NEW})")

if os.path.isdir(RECORD):
    old = RECORD + ".old"
    shutil.rmtree(old, ignore_errors=True)
    os.rename(RECORD, old)
    os.rename(NEW, RECORD)
    shutil.rmtree(old)
else:
    os.rename(NEW, RECORD)
print(json.dumps({"record": RECORD, "stages": len(stages), "sessions": len(sessions), "finality": fin_counts,
                  "scrubbed_files": len(set(scrubbed))}))
