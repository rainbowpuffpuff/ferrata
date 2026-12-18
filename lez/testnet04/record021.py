#!/usr/bin/env python3
"""run-021's record: what a run on LEZ's public testnet kept, copied from its state into a directory of the repository,
every file scrubbed before it is written (lez/testnet04/run-021.sh calls this after each stage and session).

    python3 -I lez/testnet04/record021.py STATE KEYS RECORD URL ACCOUNTS_JSON TOOLS_SHA256 PROGRAMS_SHA256

STATE and KEYS are day1.sh's (FERRATA_DAY1_STATE, FERRATA_DAY1_KEYS); ACCOUNTS_JSON is `ferrata-day1 accounts --keys
KEYS` (ids, initial keys, deposit codes: nothing secret). The record is built in RECORD.new, checked, and only then moved
into place whole; a record that fails a check is not moved (exit 1: the previous one stays).
Environment (run-021.sh sets it): RECORD021_REPO (the tree run-021 was started from; default this file's), RECORD021_TOOL
(ferrata-day1: `secrets-check`), RECORD021_SCRUB (scripts/scrub_records.py), RECORD021_MODE (yes: follow-head),
RECORD021_TITLE (the README's title), RECORD021_KIT (the frozen kit: its SOURCE and run021.env are copied),
RECORD021_KIND (public or rehearsal: what the README calls real), RECORD021_MAX_FEE_CAP (the run's fee cap, for the README).
Written beside the copies: README.md, run.json, transactions.tsv (every transaction: the stages' and the daemon's).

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
# follow-head mode: the head rewinds each follower went back from (live.rs `Live::rewind`), and the operator's notes
put(os.path.join(D, "state", "ledger", "rewinds.tsv"), os.path.join(S, "daemon", "state", "ledger", "rewinds.tsv"))
put(os.path.join(STATE, "ledger", "rewinds.tsv"), os.path.join(S, "ledger", "rewinds.tsv"))
put(os.path.join(STATE, "run021-notes.md"), os.path.join(S, "run021-notes.md"))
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
    if isinstance(x, str) and re.fullmatch(r"[0-9]+", x):
        x = int(x)
    return f"{x:,}" if isinstance(x, int) else ("-" if x in (None, "") else str(x))


def yn(x):
    return {True: "yes", False: "no"}.get(x, "-" if x is None else str(x))


def utc_s(t):
    try:
        return time.mktime(time.strptime(t, "%Y-%m-%dT%H:%M:%SZ")) - time.mktime(time.strptime("1970-01-01T00:00:00Z", "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return None


def secs(a, b):
    x, y = utc_s(a), utc_s(b)
    return None if x is None or y is None else int(y - x)


def median(xs):
    xs = sorted(xs)
    return None if not xs else (xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2)


def dur(sec):
    if sec is None:
        return "-"
    sec = int(sec)
    return f"{sec} s" if sec < 120 else (f"{sec // 60} min {sec % 60} s" if sec < 7200 else f"{sec / 3600:.1f} h")


KIND = os.environ.get("RECORD021_KIND", "public")
CAP = os.environ.get("RECORD021_MAX_FEE_CAP", "")
kit_source = {}
for line in (open(os.path.join(KIT, "SOURCE")).read().splitlines() if KIT and os.path.isfile(os.path.join(KIT, "SOURCE")) else []):
    k, _, v = line.partition(" ")
    kit_source[k] = v
kit_env = {}
for line in (open(os.path.join(KIT, "run021.env")).read().splitlines() if KIT and os.path.isfile(os.path.join(KIT, "run021.env")) else []):
    k, _, v = line.partition("=")
    kit_env[k] = v.strip("'")
kit_sha = {}
for line in (open(TOOLS_SHA).read().splitlines() if os.path.isfile(TOOLS_SHA) else []):
    h, _, f = line.partition("  ")
    kit_sha[f.lstrip("./")] = h
# earlier kits: each `kit` event of run021-events.tsv is one freeze; a kit replaced later was moved to STATE/kit-<commit>-<UTC>
kit_freezes = [(e.get("utc"), (re.search(r"commit ([0-9a-f]{40})", e.get("detail") or "") or [None, None])[1])
               for e in tsv(os.path.join(STATE, "run021-events.tsv")) if e.get("event") == "kit"]
old_kits = {}
for d in sorted(glob.glob(os.path.join(STATE, "kit-*"))):
    src = {k: v for k, _, v in (l.partition(" ") for l in open(os.path.join(d, "SOURCE")).read().splitlines())} \
        if os.path.isfile(os.path.join(d, "SOURCE")) else {}
    sha = {f.lstrip("./"): h for h, _, f in (l.partition("  ") for l in open(os.path.join(d, "kit.sha256")).read().splitlines())} \
        if os.path.isfile(os.path.join(d, "kit.sha256")) else {}
    if src.get("commit"):
        old_kits[src["commit"]] = (os.path.basename(d), sha)
chain = load(os.path.join(KEYS, "init", "chain.json"), {})
attest_stage = load(os.path.join(KEYS, "tx", "attest", "stage.json"), {})
balances = []
for line in (open(os.path.join(STATE, "balances.jsonl")).read().splitlines() if os.path.isfile(os.path.join(STATE, "balances.jsonl")) else []):
    try:
        balances.append(json.loads(line))
    except ValueError:
        pass
fin_by_hash = {r.get("hash"): r for r in finality}


def final_of(h):
    r = fin_by_hash.get(h)
    if not r:
        return "not read yet"
    if r.get("same_block") != "yes":
        return f"MOVED: now {r.get('status_now')} in block {r.get('block_now')}"
    return r.get("status_now") or "-"


# every transaction, the stages' (the payer's) and the daemon's, in the order sent
txs = []
for d in sorted(glob.glob(os.path.join(KEYS, "tx", "*"))):
    if not os.path.isdir(d) or d.endswith(".part"):
        continue
    for m in sorted(glob.glob(os.path.join(d, "[0-9][0-9].json"))):
        meta, res = load(m, {}), load(m[:-5] + ".result.json") or {}
        txs.append({"account": "payer", "stage": os.path.basename(d), "label": meta.get("label"), "hash": meta.get("hash"),
                    "block": res.get("block"), "bytes": meta.get("bytes"), "gas_limit": meta.get("gas_limit"),
                    "max_fee": meta.get("max_fee"), "gas_exec": res.get("gas_exec"), "gas_stor": res.get("gas_stor"),
                    "fee": res.get("fee_base"), "status": res.get("status") or "not settled",
                    "sent_utc": meta.get("signed_utc"), "settled_utc": res.get("settled_utc"),
                    "seconds": secs(meta.get("signed_utc"), res.get("settled_utc")), "seconds_from": "signed",
                    "final": final_of(meta.get("hash"))})
# the daemon's: its manifest, with each one's seconds from submission to its block ("[updater] ... + T s HASH") and the
# time it was seen applied ("UTC [day1 sepolia] LABEL applied (..., block N)"), both from its log
LOG_TX = re.compile(r"^\[updater\] (.+?)\s+(\S+)\s+gas\s+(\d+)\s+block\s+(\d+)\s+\+\s*([0-9.]+)s\s+([0-9a-f]{64})")
LOG_SEEN = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) \[[^\]]*\] (.+) (applied|reverted) \(exit [^)]*block (\d+)\)")
seconds_of, seen_at = {}, {}
try:
    with open(os.path.join(D, "daemon.log"), errors="replace") as f:
        for line in f:
            m = LOG_TX.match(line)
            if m:
                seconds_of[m.group(6)] = float(m.group(5))
                continue
            m = LOG_SEEN.match(line)
            if m:
                seen_at[(m.group(2).strip(), m.group(4))] = m.group(1)
except OSError:
    pass
MAX_FEE_NOTE = re.compile(r"max fee (\d+)")
for r in daemon_rows:
    if not r.get("tx_hash"):
        continue
    h, label, blk = r["tx_hash"], r.get("step", ""), r.get("block", "")
    settled = seen_at.get((label.strip(), blk))
    sec = seconds_of.get(h)
    mf = MAX_FEE_NOTE.search(r.get("note", ""))
    txs.append({"account": "daemon", "stage": r.get("phase"), "label": label, "hash": h, "block": blk,
                "bytes": r.get("stor_gas"), "gas_limit": r.get("gas_limit"), "max_fee": mf.group(1) if mf else None,
                "gas_exec": r.get("exec_gas"), "gas_stor": r.get("stor_gas"), "fee": r.get("fee"), "status": r.get("status"),
                "sent_utc": (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(utc_s(settled) - sec)) if settled and sec is not None else None),
                "settled_utc": settled, "seconds": sec, "seconds_from": "submitted", "final": final_of(h)})
def block_key(t):
    b = t.get("block")
    return int(b) if isinstance(b, int) or (isinstance(b, str) and b.isdigit()) else 1 << 62


txs = [t for _, t in sorted(enumerate(txs), key=lambda it: (block_key(it[1]), it[0]))]
stages.sort(key=lambda st: (min(st["blocks"]) if st["blocks"] and all(isinstance(b, int) for b in st["blocks"]) else 1 << 62, st["stage"]))
COLS = ["account", "stage", "label", "hash", "block", "bytes", "gas_limit", "max_fee", "gas_exec", "gas_stor", "fee", "status",
        "sent_utc", "settled_utc", "seconds", "seconds_from", "final"]
with open(os.path.join(NEW, "transactions.tsv"), "w") as f:
    f.write("\t".join(COLS) + "\n")
    for t in txs:
        f.write("\t".join("" if t.get(c) is None else str(t.get(c)) for c in COLS) + "\n")


def first_event(name, detail_has=""):
    for e in events:
        if e.get("event") == name and detail_has in (e.get("detail") or ""):
            return e.get("utc")
    return None


TITLE = os.environ.get("RECORD021_TITLE") or "RFP-021's deployment on LEZ's public testnet (LEZ v0.4.1)"
prog = (verify.get("inspect") or {}).get("program") or {}
inst_now = (verify.get("inspect") or {}).get("instance") or {}
last_session = sessions[-1] if sessions else {}
L = [f"# {os.path.basename(RECORD)}: {TITLE}{', in follow-head mode' if FOLLOW_HEAD else ''}", ""]
L += [f"Written by `lez/testnet04/run-021.sh` (`record021.py`) at {run['written_utc']}; every figure below is from the files"
      " of this directory." + (" **Follow-head mode** (the owner's decision: the testnet's Bedrock finality lags about 7.8 h):"
      " every transaction counted as settled once it was in a block at the sequencer's head (`settled_on: head`), and"
      " `run-021.sh recheck-final` read each one's block again later (`state/finality.tsv`, `final` in each result)."
      if FOLLOW_HEAD else " Every transaction counted as settled once its block was final on Bedrock."), ""]
L += ["| | |", "|---|---|",
      f"| endpoint | {URL} ({'LEZ public testnet' if KIND == 'public' else 'a local zone: a rehearsal'}) |",
      f"| zone id | `{run['zone_id']}` |", f"| channel | `{run['channel']}` |",
      f"| payer | `{run['accounts']['payer']}` (deposit code `{run['accounts']['payer_deposit_code']}`) |",
      f"| daemon key | `{run['accounts']['daemon']}` (deposit code `{run['accounts']['daemon_deposit_code']}`) |",
      f"| attestation program | `{run['program']}` |",
      f"| Sepolia instance | `{run['instance']}`, from checkpoint `{run['checkpoint']}` (slot {run['checkpoint_slot']}) |",
      f"| newest finalized slot | {n(last_session.get('finalized_slot_after'))} (`state/sessions.tsv`, session ended {last_session.get('finished_utc', '-')}) |",
      f"| first and last event | {run['first_event_utc']} to {run['last_event_utc']} (`state/run021-events.tsv`) |", ""]

L += ["## What ran and where", "",
      f"- **Network:** {URL}, " + ("LEZ's public testnet (LEZ v0.4.1)." if KIND == "public" else
      "a local zone on this machine (a Logos Blockchain node 0.4.0 and LEZ's sequencer v0.4.1 on loopback ports): a rehearsal."),
      f"- **Tools:** frozen into the run's kit at {kit_source.get('frozen', '-')} from commit `{kit_source.get('commit', '-')}`"
      f" ({kit_source.get('uncommitted', 'paths: ?').replace('paths: ', '')} uncommitted paths): ferrata-day1 sha256"
      f" `{kit_sha.get('bin/ferrata-day1', '-')}`, ferrata-updater sha256 `{kit_sha.get('bin/ferrata-updater', '-')}`,"
      f" RISC Zero's {kit_source.get('r0vm', 'r0vm ?')} (`tools.sha256`, `kit/SOURCE`). Built against LEZ v0.4.1.",
      *([f"- **Kits:** the kit was frozen {len(kit_freezes)} times (`state/run021-events.tsv`, events `kit`): "
         + "; ".join(f"at {u} from commit `{(c or '?')[:8]}`"
                     + (f" (ferrata-day1 `{old_kits[c][1].get('bin/ferrata-day1', '?')[:16]}…`, ferrata-updater"
                        f" `{old_kits[c][1].get('bin/ferrata-updater', '?')[:16]}…`; set aside as `STATE/{old_kits[c][0]}`)"
                        if c in old_kits else "")
                     for u, c in kit_freezes)
         + ". Each transaction was made with the kit frozen last before it (the kit's tools and scripts are stopped and"
           " replaced only between sessions)."] if len(kit_freezes) > 1 else []),
      f"- **Command:** `lez/testnet04/run-021.sh start {URL}`, first at {first_event('start') or '-'} (`state/run021-events.tsv`;"
      " the run's settings: `kit/run021.env`).",
      "- **Where:** one PC, one updater daemon, one daemon key. The daemon ran in sessions"
      f" (`run-021.sh sessions`, tmux session `{kit_env.get('TMUX_NAME', '-')}`): {kit_env.get('SESSIONS', '-')} sessions,"
      f" one every {kit_env.get('EVERY_MIN', '-')} min, each at most {kit_env.get('SESSION_MIN', '-')} min."
      f" Beside it, `run-021.sh recheck-loop` (tmux session `{kit_env.get('RECHECK_TMUX', '-')}`) ran recheck-final every"
      f" {kit_env.get('RECHECK_LOOP_MIN', '-')} min (`kit/run021.env`).",
      "- **Sources:** Sepolia's beacon chain through Lodestar's light-client API (ChainSafe), publicnode confirming each"
      " finalized header (`min_agreeing = 2`); Sepolia's execution state through public `eth_getProof` APIs"
      " (`state/fetch/requests.tsv`). Every request without a personal detail (a generic User-Agent).", ""]

L += ["## The program and its image id", "",
      f"- Header account `{prog.get('header', run['program'])}`, immutable: {yn((prog.get('deployed') or {}).get('immutable'))}"
      " (`state/verify.json`).",
      f"- Image id `{(prog.get('deployed') or {}).get('image_id', '-')}` on chain; the binary's"
      f" `{(prog.get('binary') or {}).get('image_id', '-')}`, sha256 `{(prog.get('binary') or {}).get('sha256', '-')}`,"
      f" {(prog.get('binary') or {}).get('chunks', '-')} segments; on chain byte for byte the same:"
      f" {yn((prog.get('binary') or {}).get('on_chain_equal'))}. The build: lez/results/v0.4.1/ids-v0.4.1.tsv"
      " (scripts/reproduce-image-ids.sh with LEZ v0.4.1).",
      f"- The network's built-in programs the same as LEZ v0.4.1's: {yn((disc.get('builtins_vs_reference') or {}).get('same'))}"
      " (`state/discover.json`, `builtins_vs_reference`).", ""]

rc = (chain.get("sources") or {}).get("root_checks") or {}
ws = inst.get("ws_end_ms")
L += ["## The instance and its checkpoint", "",
      f"- Instance id `{inst.get('instance_id', '-')}`, account `{inst_now.get('account', '-')}`; chain id"
      f" {inst.get('chain_id', '-')} (Sepolia), preset {inst.get('preset', '-')}, layout {inst.get('layout', '-')},"
      f" {inst.get('adoption_parts', '-')} adoption parts (`state/instance.json`).",
      f"- Bootstrap checkpoint: block root `0x{inst.get('checkpoint', '-')}`, slot {n(inst.get('checkpoint_slot'))},"
      f" sync-committee period {chain.get('bootstrap_period', '-')}; fetched {chain.get('fetched_utc', '-')} from"
      f" {(chain.get('sources') or {}).get('bootstrap', '-')} (`state/init/chain.json`, `bootstrap.ssz`).",
      "- The root, and that it was finalized, at three beacon providers before Init was signed:"]
for url_, v in rc.items():
    L.append(f"  - {url_}: root `{v.get('root')}`, finalized slot {n(v.get('finalized_slot'))}")
L += [f"- Weak-subjectivity bound: the checkpoint is usable until {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ws / 1000)) if ws else '-'}"
      f" ({inst.get('ws_period_epochs', '-')} epochs).",
      f"- At the last verify ({verify.get('verified_utc', '-')}): active {yn(inst_now.get('active'))}, {inst_now.get('applied', '-')}"
      f" updates applied, finalized slot {n(inst_now.get('finalized_slot'))}.", ""]

L += ["## Stages", "", "| stage | signed | settled | applied | blocks | bytes | exec gas | storage gas | fees | settled on | Finalized |",
      "|---|---|---|---|---|---|---|---|---|---|---|"]
for st in stages:
    L.append(f"| {st['stage']} | {st['signed']} | {st['settled']} | {st['applied']} | {', '.join(map(str, st['blocks'])) or '-'} | "
             f"{n(st['bytes'])} | {n(st['gas_exec'])} | {n(st['gas_stor'])} | {n(st['fees'])} | {', '.join(st['settled_on']) or '-'} | "
             f"{st['finalized']} of {st['settled']} |")

info = attest_stage.get("info") or {}
proof = info.get("eth_getProof") or {}
verdict = info.get("verdict") or {}
att = next((t for t in txs if t["stage"] == "attest"), None)
L += ["", "## The attestation", ""]
if info:
    L += [f"- Vault `{proof.get('address', '-')}` on Sepolia (chain id {verdict.get('chain_id', '-')}), under the instance's"
          f" record of slot {n(info.get('record_slot'))}: execution block {n(verdict.get('block_number'))}, hash"
          f" `{info.get('block_hash', '-')}`; storage root `{proof.get('storage_hash', '-')}` (`state/tx/attest/stage.json`).",
          "- Its slots (FerrataVault: slot 0 the deposit root, slot 1 the leaf count), as `eth_getProof` served them and the"
          " program's own function verified them before signing:"]
    for sl in proof.get("slots") or []:
        L.append(f"  - slot `{sl.get('slot')}`: `{sl.get('value')}`")
    if att:
        L.append(f"- Transaction `{att['hash']}`, block {n(att['block'])}, {att['status']}; recheck-final: {att['final']}.")
else:
    L.append("Not done yet.")

L += ["", "## The daemon's sessions", "",
      f"{run['sessions']} sessions (`state/sessions.tsv`), {run['sessions_applied']} of them applied an update; the daemon"
      f" sent {run['daemon_transactions']} transactions (`state/daemon/state/ledger/run.tsv`), its key debited"
      f" {n(run['daemon_payer_debit'])} in all.", ""]
if sessions:
    L += ["| started | seconds | result | finalized slot before | after | transactions | applied | debit |", "|---|---|---|---|---|---|---|---|"]
    for se in sessions:
        L.append(f"| {se.get('started_utc')} | {se.get('seconds')} | {se.get('result')} | {n(se.get('finalized_slot_before'))} | "
                 f"{n(se.get('finalized_slot_after'))} | {se.get('transactions')} | {se.get('applied')} | {n(se.get('payer_debit'))} |")

L += ["", "## Every transaction", "",
      f"{len(txs)} transactions (also `transactions.tsv`). Seconds: from signing to the block it settled in, for the stages"
      " (a stage's transactions are signed together, then sent one after another); from submission to its block, for the"
      " daemon's (its log). Fees in LEZ's units, as charged (`fee_base`; the daemon's manifest `fee`).", "",
      "| # | account | transaction | tx id | block | bytes | gas limit | exec gas | fee | max fee | seconds | finality |",
      "|---|---|---|---|---|---|---|---|---|---|---|---|"]
for i, t in enumerate(txs, 1):
    L.append(f"| {i} | {t['account']} | {t['label']} | `{t['hash']}` | {n(t['block'])} | {n(t['bytes'])} | {n(t['gas_limit'])} | "
             f"{n(t['gas_exec'])} | {n(t['fee'])} | {n(t['max_fee'])} | {'-' if t['seconds'] is None else (round(t['seconds'], 1) if isinstance(t['seconds'], float) else t['seconds'])} | {t['final']} |")

L += ["", "## Timings", ""]
t_start, t_a, t_b = first_event("start"), first_event("stage-a"), first_event("stage-b")
t_s1 = first_event("session-end", "first-")
t_d, t_v = first_event("stage-d"), first_event("verify")
fin1 = next((t for t in txs if t["account"] == "daemon" and t["label"].endswith("Finish") and t["status"] == "applied"), None)
L += ["| step | at | after the start |", "|---|---|---|"]
for name, at in (("start", t_start), ("(a) the program deployed", t_a), ("(b) Init applied", t_b),
                 ("the first update applied (its Finish)", fin1["settled_utc"] if fin1 else None),
                 ("the first session ended", t_s1), ("(d) the attestation applied", t_d), ("verify", t_v)):
    L.append(f"| {name} | {at or '-'} | {dur(secs(t_start, at)) if at else '-'} |")
ss = [int(se["seconds"]) for se in sessions if (se.get("seconds") or "").isdigit()]
dsec = [t["seconds"] for t in txs if t["account"] == "daemon" and t["seconds"] is not None]
psec = [t["seconds"] for t in txs if t["account"] == "payer" and t["seconds"] is not None]
L += ["",
      f"- Sessions: {len(ss)}; shortest {dur(min(ss)) if ss else '-'}, median {dur(median(ss)) if ss else '-'}, longest"
      f" {dur(max(ss)) if ss else '-'} (`state/sessions.tsv`).",
      f"- The daemon's transactions, submission to block: {len(dsec)}; median {median(dsec) if dsec else '-'} s, longest"
      f" {max(dsec) if dsec else '-'} s (`state/daemon/daemon.log`).",
      f"- The stages' transactions, signing to block: median {median(psec) if psec else '-'} s, longest {max(psec) if psec else '-'} s.",
      f"- The updater ran from {sessions[0].get('started_utc') if sessions else '-'} to"
      f" {last_session.get('finished_utc', '-')}: {dur(secs(sessions[0].get('started_utc'), last_session.get('finished_utc'))) if sessions else '-'}.", ""]

L += ["## LEZ fees", ""]
pay = sum(int(t["fee"] or 0) for t in txs if t["account"] == "payer")
dae = sum(int(t["fee"] or 0) for t in txs if t["account"] == "daemon")
groups = {}
for t in txs:
    if t["account"] != "daemon":
        continue
    g = "Adopt part" if "adopt" in t["label"].lower() else t["label"].split()[-1]
    c, f_ = groups.get(g, (0, 0))
    groups[g] = (c + 1, f_ + int(t["fee"] or 0))
base_fees = sorted({(r.get("base_fee_exec"), r.get("base_fee_stor")) for r in daemon_rows if r.get("tx_hash")}
                   | {tuple(str(x) for x in (load(os.path.join(d, "stage.json"), {}) or {}).get("fee_state", [])) for d in glob.glob(os.path.join(KEYS, "tx", "*"))
                      if (load(os.path.join(d, "stage.json"), {}) or {}).get("fee_state")})
mfs = [int(t["max_fee"]) for t in txs if t["max_fee"] and str(t["max_fee"]).isdigit()]
L += [f"- The payer (day one's stages): {n(pay)} in all; " + ", ".join(f"{st['stage']} {n(st['fees'])}" for st in stages) + ".",
      f"- The daemon key: {n(dae)} in all over {len([t for t in txs if t['account'] == 'daemon'])} transactions; "
      + ", ".join(f"{g} {c} × (mean {n(f_ // c)})" for g, (c, f_) in sorted(groups.items())) + ".",
      f"- Base fees seen (execution, storage): {', '.join(f'{a}/{b}' for a, b in base_fees) or '-'}.",
      f"- The largest maximum fee any transaction declared: {n(max(mfs)) if mfs else '-'}" + (f" (the run's cap: {n(CAP)})." if CAP else "."),
      f"- Balances: first read {balances[0].get('read_utc') if balances else '-'}: payer {n((balances[0].get('payer') or {}).get('balance')) if balances else '-'},"
      f" daemon key {n((balances[0].get('daemon') or {}).get('balance')) if balances else '-'}; last read"
      f" {balances[-1].get('read_utc') if balances else '-'}: payer {n((balances[-1].get('payer') or {}).get('balance')) if balances else '-'},"
      f" daemon key {n((balances[-1].get('daemon') or {}).get('balance')) if balances else '-'} (`state/balances.jsonl`).", ""]

L += ["## Finality, read again later", ""]
if finality:
    L.append(f"`recheck-final` at {run['finality_checked_utc']}: " + ", ".join(f"{v} {k}" for k, v in sorted(fin_counts.items()))
             + f" of {len(finality)} recorded transactions (`state/finality.tsv`).")
else:
    L.append("Not read yet: `lez/testnet04/run-021.sh recheck-final URL` (read-only), about 8 h after the last transaction.")
if FOLLOW_HEAD:
    L += ["", "**The follow-head note.** In follow-head mode a transaction counts as settled once a block at the sequencer's"
          " head holds it; Bedrock finalizes that block about 7.8 h later on this network. Until then a sequencer could still"
          " replace the block. So every figure above that says applied means applied at the head, and the finality column"
          " (`recheck-final`) is the second look: Finalized in the same block, not final yet, or moved."]

rewinds = [("the daemon's follower", r) for r in tsv(os.path.join(D, "state", "ledger", "rewinds.tsv"))] + \
          [("the tools' follower", r) for r in tsv(os.path.join(STATE, "ledger", "rewinds.tsv"))]
L += ["", "## Head rewinds", ""]
if rewinds:
    L += ["The sequencer replaced blocks at its head that a follower had applied; the follower went back to a state it kept"
          " on the new chain and followed that (`rewinds.tsv`; lez/live/driver/src/live.rs `Live::rewind`).", "",
          "| when | follower | it was at | its block's hash | head | last block both chains share | restored at |",
          "|---|---|---|---|---|---|---|"]
    for who, r in rewinds:
        L.append(f"| {r.get('utc')} | {who} | {r.get('follower_was_at')} | `{(r.get('its_hash') or '')[:16]}…` | {r.get('head')} |"
                 f" {r.get('last_shared_block')} | {r.get('restored_at')} |")
else:
    L.append("None recorded by the followers (`rewinds.tsv`).")
if os.path.isfile(os.path.join(STATE, "run021-notes.md")):
    heads = [l[3:].strip() for l in open(os.path.join(STATE, "run021-notes.md")).read().splitlines() if l.startswith("## ")]
    L += ["", "The operator's notes on this run (`state/run021-notes.md`)" + (":" if heads else ".")]
    L += [f"- {h}" for h in heads]
L += ["", "## What is real and what is a stand-in", ""]
if KIND == "public":
    L += ["Real: LEZ's public testnet (its sequencer, its zone, its fee rules); Sepolia's beacon chain (its sync committee's"
          " signatures, verified by the program on chain) and execution state (the vault's storage proof); the attestation"
          " program, deployed immutable; every transaction listed above.", "",
          "Stand-ins:",
          "- **Follow-head mode** in place of waiting for Bedrock finality (the note above): finality is read afterwards.",
          "- **The checkpoint's trust:** Init starts from a finalized Sepolia block root that three public beacon APIs"
          " served alike; nothing more anchors it.",
          "- **One updater, one PC:** one daemon key on one machine, in two-hourly sessions rather than continuously, so the"
          " instance lags Sepolia's finality by up to about two hours between sessions.",
          "- **Test funds:** the payer and the daemon key hold LEZ testnet units, deposited from a Logos Blockchain test"
          " wallet by an automatic depositor; nobody's money.",
          "- **The vault** is a test deployment on Sepolia with test deposits."]
else:
    L += ["A rehearsal: everything as the public run does it, but on a local zone (a Logos Blockchain node 0.4.0 and LEZ's"
          " sequencer v0.4.1 on this machine's loopback ports, blocks every 30 s), funded from LEZ's local test accounts."
          " Sepolia's data (the beacon chain, the vault's storage proof) is real, read from the same public providers."]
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
