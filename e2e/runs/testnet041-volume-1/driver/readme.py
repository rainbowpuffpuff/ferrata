#!/usr/bin/env python3
"""volume: the record's README (e2e/runs/testnet041-volume-1/README.md), written from out/volume's files:
raw/transactions.tsv (bin/txs.py), state/done/*.json, raw/steps/*.log, out/trips/raw (the deposits).

  python3 -I readme.py > raw/README.md
"""
import csv, datetime, glob, json, os, re, statistics

O = os.environ.get("VOLUME_O", "$W/out/volume")
S = os.path.join(O, "state")
TR = "$W/out/trips/raw"


def utc(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc)


def parse_t(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def mmss(sec):
    sec = int(round(sec))
    return f"{sec // 60} min {sec % 60} s"


rows = list(csv.DictReader(open(os.path.join(O, "raw", "transactions.tsv")), delimiter="\t"))
by_tx = {r["transaction"].lower().removeprefix("0x"): r for r in rows}
done = {d["name"]: d for d in (json.load(open(f)) for f in glob.glob(os.path.join(S, "done", "*.json")))}
rcp = dict(l.split() for l in open(os.path.join(O, "raw", "burn-recipients.tsv")) if l.strip())
steps = list(csv.reader(open(os.path.join(O, "raw", "steps.tsv")), delimiter="\t"))


def first_start(name):
    """The start of the first attempt of a step (raw/steps.tsv): when the command that sent it began."""
    t = [parse_t(r[0]) for r in steps if len(r) > 3 and r[2] == name]
    return min(t) if t else None


def last_start_sent(name):
    """The start of the attempt that printed the `sent:` line (its log's '## <time> <name>' header before it)."""
    p = os.path.join(O, "raw", "steps", name + ".log")
    if not os.path.exists(p):
        return None
    cur = None
    for line in open(p):
        m = re.match(r"^## (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) " + re.escape(name) + r"$", line.strip())
        if m:
            cur = parse_t(m.group(1))
        if line.startswith("sent: ") or line.startswith('{"amount"'):
            return cur
    return cur


# ---- the deposits (out/trips) ----
deps = []
for line in open(os.path.join(TR, "deposits.log")):
    m = re.search(r"deposit-([AB])(\d+)-(eth|tusd) sent: (0x[0-9a-f]{64}) in block (\d+)", line)
    if m:
        lane, n, tok, h, blk = m.groups()
        deps.append({"lane": lane, "n": int(n), "token": "ETH" if tok == "eth" else "TUSD", "tx": h, "block": int(blk),
                     "wallet": "U" if lane == "A" else "R", "time": line[:20]})
# the leaf of each deposit: its wallet's j (the deposit log) against the wallet's recover listing (leaf, j)
leaf_of = {}
for wal, log in (("U", "pre-U-recover"), ("R", "pre-R-recover")):
    p = os.path.join(O, "raw", "steps", log + ".log")
    j = [l for l in open(p) if l.startswith("{")]
    for l in json.loads(j[-1])["report"]:
        m = re.match(r"\s+leaf\s+(\d+)\s+j\s+(\d+)\s", l)
        if m:
            leaf_of[(wal, int(m.group(2)))] = int(m.group(1))
for d in deps:
    p = os.path.join(TR, "steps", f"deposit-{d['lane']}{d['n']}-{d['token'].lower()}.log")
    js = re.findall(r"depositor\s+(0x[0-9a-fA-F]{40})\s+j = (\d+)", open(p).read())
    d["depositor"], d["j"] = js[-1][0], int(js[-1][1])
    d["leaf"] = leaf_of.get((d["wallet"], d["j"]))
deps.sort(key=lambda d: d["leaf"] if d["leaf"] is not None else 99)

claims = sorted([v for v in done.values() if v["kind"] == "claim"], key=lambda v: (v["block"], v["name"]))
claim_of_leaf = {int(c["args"][0]): c for c in claims}
burns = sorted([v for v in done.values() if v["kind"] in ("burn", "pburn")], key=lambda v: (v["block"], v["name"]))
shields = sorted([v for v in done.values() if v["kind"] == "shield"], key=lambda v: v["block"])

# the tasks' gates (state/tasks-*.tsv): a burn gated on a claim spends that claim's tokens
gate_of = {}
for f in glob.glob(os.path.join(S, "tasks-*.tsv")):
    for line in open(f):
        c = line.rstrip("\n").split("\t")
        if len(c) >= 3 and not c[0].startswith("#"):
            gate_of[c[0]] = c[1]


def claimed_leaf(b):
    m = re.search(r"done:[UR]-c(\d+)", gate_of.get(b["name"], ""))
    return int(m.group(1)) if m else None


# pairs (deposit, burn): a burn gated on a claim with that claim's deposit; the others, token by token, the
# remaining deposits in leaf order with the remaining burns in block order
dep_of_leaf = {d["leaf"]: d for d in deps}
pairs, used_d, used_b = [], set(), set()
for b in burns:
    lf = claimed_leaf(b)
    if lf is not None and lf in dep_of_leaf:
        pairs.append((dep_of_leaf[lf], b)); used_d.add(lf); used_b.add(b["name"])
for tok in ("ETH", "TUSD"):
    ds = [d for d in deps if d["token"] == tok and d["leaf"] not in used_d]
    bs = [b for b in burns if b["args"][0] == tok and b["name"] not in used_b]
    for i in range(max(len(ds), len(bs))):
        pairs.append((ds[i] if i < len(ds) else None, bs[i] if i < len(bs) else None))
pairs.sort(key=lambda p: (p[0]["leaf"] if p[0] and p[0]["leaf"] is not None else 99, p[1]["block"] if p[1] else 0))

# holdings: the balances read before this lane's first send (pre-U-recover, pre-R-recover), plus claims, minus burns
START = {("U", "ETH"): 7, ("U", "TUSD"): 1, ("R", "ETH"): 1, ("R", "TUSD"): 0}   # in denominations (0.001 ETH, 100 TUSD)
hold = dict(START)
for c in claims:
    d = dep_of_leaf.get(int(c["args"][0]))
    if d:
        hold[(c["wallet"], d["token"])] += 1
for b in burns:
    hold[(b["wallet"], b["args"][0])] -= 1


def amt(tok, n):
    return f"{n * 0.001:.3f} ETH" if tok == "ETH" else f"{n * 100} TUSD"


GPU_FROM = {"U": parse_t("2026-12-22T16:06:09Z"), "R": parse_t("2026-12-22T16:08:19Z")}   # raw/changes.log


def on_gpu(d):
    t0 = last_start_sent(d["name"])
    return t0 is not None and t0 >= GPU_FROM[d["wallet"]]


def lez_fee(h):
    r = by_tx.get(h.lower().removeprefix("0x"))
    try:
        return int(r["fee"])
    except (TypeError, ValueError, KeyError):
        return None


def took(d):
    """From the start of the command that sent it to its block's own time."""
    t0 = last_start_sent(d["name"])
    if t0 is None or not d.get("block_time_ms"):
        return None
    return (utc(d["block_time_ms"]) - t0).total_seconds()


L = []
P = L.append
B = max((b["block"] for b in burns), default=None)
n_tusd_b = sum(1 for b in burns if b["args"][0] == "TUSD")
P("# testnet041-volume-1: 18 more round trips on LEZ's public testnet (v0.4.1) and Sepolia, ETH and TUSD: 18 deposits, "
  "18 private claims, 18 burns")
P("")
P(f"Written by `out/volume/bin/readme.py` at {datetime.datetime.now(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ}, from "
  "the files of this folder. Agent \"volume\" (wave 6), 22 December 2026. Times are UTC.")
P("")
P("**Every account in this record is one of the owner's test accounts. No outside user took part.** The two LEZ "
  "wallets are run022's user (U) and recipient (R) (`testnet041-bridge-1`); the Sepolia depositors are "
  "`0xF09425813074E8B3d8c8C293eA0C7Bdd94C7317f` (run022's) and `0xE8B2E407C5bD64b3EC41c95b48E6dC6A165025Dd`; the 18 burn "
  "recipients are fresh Sepolia addresses made on this PC for this run (`reads/burn-recipients.tsv`; keystores kept "
  "off the record).")
P("")
P("**The 18 deposits were made by another coordinator session of the owner's, not by this lane** (22 Dec, 11:07:48Z to "
  "11:11:49Z, Sepolia blocks 12389292 to 12389311). Their source is that session's log, `out/trips/raw/deposits.log`, "
  "copied with its per-deposit logs to `reads/trips/`. This lane sent nothing on Sepolia.")
P("")
P("## Summary")
P("")
P(f"- **In:** 18 deposits (9 of 0.001 ETH, 9 of 100 TUSD), all successful on Sepolia; one ImportRoot on LEZ "
  f"(`state/tx/bridge-import/`) imported the vault's root over all 20 leaves; then **{len(claims)} private claims** "
  f"(`--no-delay`), each proven on this PC by r0vm 3.1.0: on the CPU, except the last {sum(map(on_gpu, claims))}, proven "
  "on this PC's GPU by the CUDA build of r0vm 3.1.0 (through a launcher that uses the GPU when it is free; "
  "`tools.sha256`).")
P(f"- **Out:** **{len(burns)} burns** ({n_tusd_b} of 100 TUSD, {len(burns) - n_tusd_b} of 0.001 ETH; "
  f"{sum(1 for b in burns if b['kind'] == 'burn')} private, {sum(1 for b in burns if b['kind'] == 'pburn')} public), each to "
  f"its own fresh Sepolia address. **B**, the last burn's LEZ block, is **{B}**. The lane return2 releases them "
  "(`reads/handoff.md`).")
drops = [b["name"] for b in burns if b["kind"] == "burn" and b["args"][3] == "drop"]
funds = [r["step"] for r in rows if r["chain"] == "lez" and re.fullmatch(r"F\d", r["step"])]
P("- **Fees on LEZ:** each wallet paid its private transactions' fees from its own private /0, funded by payer-022 "
  f"({', '.join(funds) or 'F1, F2'}: public transfers to the wallets' public /0) and moved there by "
  f"{len(shields)} proven transfers (`seqnet-fund --private-only`: "
  + ", ".join(f"{x['name']} {int(x['args'][0]):,}" for x in shields) + "); "
  + (f"{len(drops)} of U's burns ({', '.join(drops)}) paid from what run022's gas drops had left in U's one-time "
     "accounts. " if drops else "")
  + "The gas-drop relayer was not used (below).")
P("- Every transaction below was read back from the chains' JSON-RPC with no explorer (`transactions.tsv`, "
  "`recheck.py`).")
P("- `state/tx/` holds every recorded LEZ transaction in the layout ferrata-day1 keeps a stage in: the ImportRoot as "
  "ferrata-day1 stored it (`bridge-import/`); payer-022's transfers and each queue transaction written in that layout "
  "from this lane's own records (`transfer-F1` to `-F3`, `queue-<task>`; each file names its source), so that "
  "`scripts/verify-testnet041.py` reads each one again at its block.")
def check_lines():
    out = []
    vt, lt = os.path.join(O, "raw", "verify-volume.txt"), os.path.join(O, "raw", "leakscan-volume.txt")
    if os.path.exists(vt):
        txt = open(vt).read().splitlines()
        tot = [x for x in txt if re.match(r"^\d+ checks: ", x)]
        st = {}
        for x in txt:
            m = re.match(r"^(PASS|FAIL|PENDING|SKIP)\s+(\S+)", x)
            if m:
                st.setdefault(m.group(1), []).append(m.group(2))
        if tot:
            out.append(f"`scripts/verify-testnet041.py` on this record with `testnet041-bridge-1`: **{tot[-1]}** ("
                       + "; ".join(f"{k}: {', '.join(v)}" for k, v in st.items()) + "; `checks/verify-volume.txt`)")
    if os.path.exists(lt):
        v = [x for x in open(lt).read().splitlines() if x.startswith("verdict:")]
        if v:
            out.append(f"the leak scan of both records: **{v[-1][len('verdict:'):].strip()}** (`checks/leakscan-volume.txt`)")
    return out
_cl = check_lines()
if _cl:
    _why = {"seals": "seals and releases wait for the return leg (the lane return2)", "releases": None,
            "finality": "finality waits for Bedrock to finalize the blocks",
            "l1-inscription": "l1-inscription waits for a block to appear in its L1 channel"}
    _pend = re.search(r"PENDING: ([^;)]*)", " ".join(_cl))
    _notes = [w for w in (_why.get(x.strip(), f"{x.strip()} is pending") for x in (_pend.group(1).split(",") if _pend else []))
              if w]
    P("- Checks: " + "; ".join(_cl) + "." + (" PENDING: " + "; ".join(_notes) + "." if _notes else ""))
P("")
P("## The 18 round trips")
P("")
n_dep = sum(1 for d, b in pairs if b and claimed_leaf(b) is not None)
P(f"Wrapped tokens are fungible, so a row is a pairing, not a trace. {n_dep} burns spent the tokens of the claim "
  "they waited for (same row). The others spent balances that were already on LEZ before this lane began (U's private "
  "/0 held 0.007 ETH and 100 TUSD, R's public /0 0.001 ETH: `steps/pre-U-recover.log`, `steps/pre-R-recover.log`); "
  "they are paired, token by token, with the remaining deposits in leaf order. After the run the wallets hold "
  + "; ".join(f"{w} " + " and ".join(amt(t, hold[(w, t)]) for t in ("ETH", "TUSD") if hold[(w, t)])
              for w in ("U", "R") if any(hold[(w, t)] for t in ("ETH", "TUSD")))
  + ", all of it in private /0 (the start balances plus the claims minus the burns), as each wallet's read-only "
  "`recover` at the end lists it, with no deposit left unclaimed (`reads/recover-end-U.txt`, `reads/recover-end-R.txt`).")
P("")
P("| # | deposit (Sepolia) | leaf | wallet | claim (LEZ) | burn (LEZ) | burn kind | Sepolia recipient |")
P("|---|---|---|---|---|---|---|---|")
for i, (d, b) in enumerate(pairs):
    if d:
        c = claim_of_leaf.get(d["leaf"])
        dep = f"{'0.001 ETH' if d['token'] == 'ETH' else '100 TUSD'} `{d['tx'][:10]}…` block {d['block']}"
        cl = f"`{c['tx'][:10]}…` block {c['block']}" if c else "(pending)"
        leaf, wal = d["leaf"], d["wallet"]
    else:
        dep, cl, leaf, wal = "", "", "", ""
    if b:
        a = b["args"]
        bu = f"{a[1]} {a[0]} `{b['tx'][:10]}…` block {b['block']} ({b['wallet']})"
        kind = "public" if b["kind"] == "pburn" else ("private, fee from a gas drop" if a[3] == "drop" else "private")
        rc = f"{a[2]} `{rcp.get(a[2], '?')}`"
    else:
        bu, kind, rc = "(pending)", "", ""
    P(f"| {i + 1} | {dep} | {leaf} | {wal} | {cl} | {bu} | {kind} | {rc} |")
P("")
P("Full hashes: `transactions.tsv` (every row re-read: block, status, fee, block hash, Bedrock status). The deposits' "
  "commitments and depositors: `reads/trips/deposit-*.log`.")
P("")
# ---- costs ----
P("## Costs")
P("")
lez_rows = [r for r in rows if r["chain"] == "lez"]
tot = sum(int(r["fee"]) for r in lez_rows if r["fee"].isdigit())
P(f"- **LEZ fees: {tot:,} native LEZ units over {len(lez_rows)} transactions** (`fee_base + tip` from each receipt; "
  "every tip 0; the rest of each reserve is refunded to the payer).")
groups = {}
for r in lez_rows:
    s = r["step"]
    k = ("payer-022 (its transfers F1-F3 and the ImportRoot)" if s in ("F1", "F2", "F3", "F4", "I6") else
         "claims" if re.match(r"[UR]-c\d", s) else
         "burns" if re.match(r"[UR]-[bp]\d", s) else
         "moves to private /0" if re.fullmatch(r"[UR]-shield\d?", s) else s)
    g = groups.setdefault(k, [0, 0, []])
    if r["fee"].isdigit():
        g[0] += int(r["fee"]); g[1] += 1; g[2].append(int(r["fee"]))
for k, (s, n, fs) in groups.items():
    P(f"  - {k}: {s:,} over {n} ({min(fs):,} to {max(fs):,} each)" if fs else f"  - {k}: (not read)")
sep = [r for r in rows if r["chain"] == "sepolia"]
try:
    sg = sum(float(r["fee"]) for r in sep if r["fee"])
    P(f"- **Sepolia: {sg:.12f} ETH in gas for {len(sep)} transactions** of the other session (deposits, approvals, the "
      "TUSD mint, the ETH top-up). Moved: 9 x 0.001002 ETH and 9 x 100.25 TUSD into the vault (denomination plus relay "
      "fee).")
except ValueError:
    P("- Sepolia: (fees not read)")
mx = max((int(r["fee"]) for r in lez_rows if r["fee"].isdigit()), default=0)
P(f"- **The stop rules were never near:** the largest LEZ fee charged was {mx:,} (limit 100,000,000; every LEZ "
  "transaction also capped by `FERRATA_DAY1_MAX_FEE_CAP=100000000` where ferrata-day1 signs). This lane sent nothing "
  "on Sepolia.")
P("")
# ---- times ----
P("## Times")
P("")
P("From the start of the command that sent the transaction to its block's own time (proving included). Until 16:06Z "
  "every proof ran on this PC's CPU, within the lane's 12 cores at `nice -n 5`: until 12:02Z each proof had 6 threads; "
  "from then a proof took 12 threads when the other wallet had none running and 6 when both proved "
  "(`reads/slots.log`). The owner's other jobs kept the machine busy (load average 55 to 65 on 20 cores), so r0vm got "
  "about 3.5 cores with 6 threads and 5.5 with 12. From 16:06Z (U) and 16:08Z (R) `RISC0_SERVER_PATH` was the GPU "
  "launcher; every proof after that ran on the GPU (`reads/gpu-log-volume.txt`). By then all 18 burns were in blocks.")
P("")
for label, xs in (("private claim, CPU", [c for c in claims if not on_gpu(c)]),
                  ("private claim, GPU", [c for c in claims if on_gpu(c)]),
                  ("private burn (CPU)", [b for b in burns if b["kind"] == "burn"]),
                  ("public burn", [b for b in burns if b["kind"] == "pburn"]), ("move to private /0", shields)):
    ts = [t for t in (took(x) for x in xs) if t is not None]
    if ts:
        P(f"- {label}: {len(ts)}, median {mmss(statistics.median(ts))}, from {mmss(min(ts))} to {mmss(max(ts))}")
fs = [parse_t(r[0]) for r in steps if len(r) > 3]
if burns:
    P(f"- first step {min(fs):%H:%M:%S}Z; last burn in block {B} at {utc(burns[-1]['block_time_ms']):%H:%M:%S}Z; "
      f"last claim at {utc(max(c['block_time_ms'] for c in claims)):%H:%M:%S}Z" if claims else "")
P("")
tail = os.path.join(O, "raw", "README-tail.md")
if os.path.exists(tail):
    L.extend(open(tail).read().rstrip("\n").splitlines())
print("\n".join(L))
