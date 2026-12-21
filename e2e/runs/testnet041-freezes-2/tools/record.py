"""record.py OUT RUN RAW: the record e2e/runs/testnet041-freezes-2 (OUT) from this lane's run/ and raw/ folders, as
out/freezes/bin/record.py makes testnet041-freezes-1. Copies the raw outputs (no key material is in them: keys are named
by path only), writes transactions.tsv (the bridge record's columns: chain step what transaction block status fee
block_hash bedrock tip refund) and actions.tsv (every refused or passing action). Standard library only.

Redacted: the CLI's dry run after the lift plans the recipient's next burn (counter 2): its note r and COut were never
sent, and written here they would tie that burn, if it is ever sent, to this holder and its recipient in advance. The
refused burn's note (counter 1: r 0x4505e19d…, COut 0x5e466e03…) is kept: both values are in its transaction's bytes,
public in block 25288 (checked below)."""
import json, re, shutil, sys
from pathlib import Path

out, run, raw = (Path(p) for p in sys.argv[1:4])
if out.exists():
    shutil.rmtree(out)
out.mkdir(parents=True)

STAGES = [("F1", "bridge-freeze-f2-config-burns-on"), ("B", "bridge-burn-frozen-f2"),
          ("L", "bridge-freeze-f2-config-burns-off")]
T1 = "b32466122ee991c8e08c17b7d136825568b689f148e20f57e61a347067391883"
R1 = "0x4505e19d99236af065db520ec744a8de68c0bd3dd17c46fdf06233d94c188edb"
C1 = "0x5e466e033f6af869d21eabd584d02c2781120cc10e80354d5055a932ef72ffe2"
START = "2026-12-21T11:40"  # this lane's first send (T1) was at 11:44:54Z; the state before is testnet041-freezes-1's

# --- LEZ: the stages as ferrata-day1 stored them, the logs, the follower's replacements -----------------------------
for _step, st in STAGES:
    d = out / "state" / "tx" / st
    d.mkdir(parents=True)
    for f in ("00.json", "00.result.json", "00.tx", "stage.json"):
        shutil.copy(run / "store" / "tx" / st / f, d / f)
burn_tx = (out / "state" / "tx" / "bridge-burn-frozen-f2" / "00.tx").read_bytes()
assert bytes.fromhex(R1[2:]) in burn_tx and bytes.fromhex(C1[2:]) in burn_tx, "the refused burn's note is not in its bytes"
shutil.copytree(run / "lez-logs", out / "lez" / "logs")
rw = (run / "day1-state" / "ledger" / "rewinds.tsv").read_text().splitlines()
(out / "lez").mkdir(exist_ok=True)
(out / "lez" / "rewinds.tsv").write_text("\n".join([rw[0]] + [r for r in rw[1:] if r[:16] >= START]) + "\n")

# --- the ferrata CLI's runs; the next burn's note redacted ----------------------------------------------------------
shutil.copytree(run / "cli", out / "cli")
hidden = set()
for f in sorted((out / "cli").glob("*.log")):
    for m in re.finditer(r"(?:note r|COut) (0x[0-9a-f]{64})", f.read_text()):
        if m.group(1) not in (R1, C1):
            hidden.add(m.group(1))
for f in sorted(p for p in out.rglob("*") if p.is_file()):
    try:
        t = f.read_text()
    except UnicodeDecodeError:
        continue
    r = t
    for v in hidden:
        r = r.replace(v, "<redacted: the next burn's (counter 2), not sent>")
    if r != t:
        f.write_text(r)
assert len(hidden) == 2, hidden  # one r and one COut: the counter-2 plan after the lift

# --- reads ------------------------------------------------------------------------------------------------------------
(out / "reads").mkdir()
shutil.copytree(run / "fetch" / "proofs" / "11843264", out / "reads" / "record-11843264")
for f in sorted((raw / "reads").glob("balances-*.txt")):
    shutil.copy(f, out / "reads" / f.name)
for f in sorted((raw / "reads").glob("recheck-*.jsonl")):
    shutil.copy(f, out / "reads" / f"recheck-lez-{f.stem.removeprefix('recheck-')}.jsonl")
# Where the transactions are now, read from the blocks themselves (bin/where.sh): the newest scan
# (only its result: the decoded blocks it read name other accounts' transactions too, and stay in raw/where/)
where_dir = sorted(p for p in (raw / "where").iterdir() if (p / "where.jsonl").is_file())[-1]
(out / "reads" / "where-lez").mkdir()
for f in ("where.jsonl", "head.txt"):
    shutil.copy(where_dir / f, out / "reads" / "where-lez" / f)
where = {json.loads(l)["tx"]: json.loads(l) for l in (where_dir / "where.jsonl").read_text().splitlines()}
assert all(w["block"] is not None and w["hash_ok"] for w in where.values()), where
for _step, st in STAGES:  # each result names the block its transaction is in now, with the receipt's gas and fee
    res = json.loads((out / "state" / "tx" / st / "00.result.json").read_text())
    w = where[res["hash"]]
    assert (w["block"], w["block_hash"].removeprefix("0x")) == (res["block"], res["block_hash"]), (st, w)
    assert w["outcome"] == {"refused": "reverted"}.get(res["status"], res["status"]), (st, w)
    for k in ("gas_exec", "gas_stor", "fee_base"):
        assert str(res[k]) == str(w["fee"][k]), (st, k)

# --- transactions.tsv -------------------------------------------------------------------------------------------------
rows = ["chain\tstep\twhat\ttransaction\tblock\tstatus\tfee\tblock_hash\tbedrock\ttip\trefund"]
w = where[T1]
assert w["outcome"] == "applied"
rows.append("\t".join(["lez", "T1", "ferrata transfer: 0.001 ETH (1000000000000000 base units) from run-022's user's "
                       "private account /0 to holder(cid, 0x475363e3…0280), the recipient's public account /0 "
                       "(proven on this PC; the fee paid by a gas drop's one-time account)", T1, str(w["block"]),
                       "applied", str(w["fee"]["fee_base"]), w["block_hash"], w["bedrock"], str(w["fee"]["tip"]),
                       str(w["fee"]["refund"])]))
for step, st in STAGES:
    m = json.loads((out / "state" / "tx" / st / "00.json").read_text())
    res = json.loads((out / "state" / "tx" / st / "00.result.json").read_text())
    w = where[m["hash"]]
    if step == "B":
        what = (m["label"] + f"; in its block: failed, exit code {res['exit_code']} ({res['reason']}), the fee "
                "charged, the holding unchanged")
        status = "reverted"
    else:
        what = m["label"] + " (signed by the freeze authority; payer-022 co-signs and pays the fee)"
        status = "applied"
    rows.append("\t".join(["lez", step, what, m["hash"], str(w["block"]), status, str(w["fee"]["fee_base"]),
                           w["block_hash"], w["bedrock"], str(w["fee"]["tip"]), str(w["fee"]["refund"])]))
(out / "transactions.tsv").write_text("\n".join(rows) + "\n")

# --- actions.tsv: every refused or passing action ---------------------------------------------------------------------
acts = ["chain\tstep\taction\tchecked_as\tat\texpected\tgot\tverdict"]


def act(step, action, how, at, expected, got, ok, verdict=None):
    acts.append("\t".join(["lez", step, action, how, at, expected, got,
                           verdict or ("as expected" if ok else "NOT as expected")]))


CLI = {  # log name: (step, expected, a test of what it printed)
    "t1-transfer-dry-run": ("T1", "planned", lambda g: g.startswith("dry run planned")),
    "t1-transfer": ("T1", "sent", lambda g: g == f"sent: {T1}"),
    "burn-planned-before": ("", "planned (before the freeze)", lambda g: g.startswith("dry run planned")),
    "burn-frozen-cli": ("", "refused: 242 FROZEN, before sending", lambda g: "242 FROZEN" in g),
    "burn-planned-after": ("", "planned (after the lift)", lambda g: g.startswith("dry run planned")),
}
for f in sorted((out / "cli").glob("*.log")):
    t = f.read_text()
    utc, name = re.search(r"^## (\S+) (\S+)", t).groups()
    err = re.search(r"^error: (.*)$", t, re.M)
    sent = re.search(r"^sent: ([0-9a-f]{64})$", t, re.M)
    counter = re.search(r"burn counter (\d+)", t)
    got = (f"error: {err.group(1)}" if err else f"sent: {sent.group(1)}" if sent else
           "dry run planned; not sent" + (f" (burn counter {counter.group(1)})" if counter else "")
           if "not sent: a dry run" in t else "?")
    step, expected, test = CLI[name]
    act(step, f"ferrata {name}", "the CLI" + ("" if sent else " (dry run: nothing signed or sent)"), utc, expected,
        got, test(got))


def log_json(t):
    i = t.find("{")
    return json.loads(t[i:t.rfind("}") + 1]) if i >= 0 else None


for f in sorted((out / "lez" / "logs").glob("*.log")):
    t = f.read_text()
    at = re.search(r"^## (\S+)", t).group(1)
    err = re.search(r"^Error: (.*)$", t, re.M)
    if "-freeze-check-" in f.name:
        d = log_json(t) if not err else None
        if d is None:
            act("F1", f"bridge-freeze --check-only: {f.name}", "ferrata-day1 (nothing stored or sent)", at,
                "the gates read", f"error: {err.group(1)[:160]}…", False,
                "failed: the record's block header was not fetched yet; fetched (fetch.py proof), then run again")
            continue
        a = d["admit_now"]
        got = (f"configuration gate: mint {a['config']['mint']}, burn {a['config']['burn']}; "
               f"{d['scope'] if d['token'] else 'ETH'} gate: mint {a['token']['mint']}, burn {a['token']['burn']}; "
               f"freeze authority nonce {d['freeze_authority_nonce']}")
        ok = all(a[g][k] == "ok" for g in ("config", "token") for k in ("mint", "burn"))
        act("F1" if "burns-on" in f.name else "L", f"Gate::admit (the program's function) on the zone's gates: {f.name}",
            "ferrata-day1 bridge-freeze --check-only (nothing stored or sent)", at, "ok (no freeze)", got, ok)
    elif "-burn-check-" in f.name:
        d = log_json(t)
        g, dr = d["gates"], d["wallet_dry_run"]
        got = (f"configuration gate: burn {g['config']['admit_burn']}; token gate: burn {g['token']['admit_burn']}; "
               f"held {d['held']} base units; note is the CLI's: {d['note_is_the_clis']}; the wallet's dry run: "
               f"{dr.get('revert_reason') or 'no revert'}, {dr['cycles']} cycles")
        ok = d["first_refusal"] is None and not dr.get("revert_reason") and d["note_is_the_clis"]
        act("B", f"the burn (counter {d['burn_counter']}) checked: {f.name}",
            "ferrata-day1 sign --stage bridge-burn-frozen-* --check-only (Gate::admit natively, the wallet's dry run; "
            "nothing signed)", at, "ok: the zone would burn it", got, ok)
    elif "-burn-sign-" in f.name:
        if err:
            act("B", f"the burn signed before the freeze: {f.name}", "ferrata-day1 sign --stage bridge-burn-frozen-*",
                at, "nothing signed: it signs only a burn Gate::admit refuses", f"error: {err.group(1)}",
                "nothing signed" in err.group(1))
        else:
            info = json.loads((out / "state" / "tx" / "bridge-burn-frozen-f2" / "stage.json").read_text())["info"]
            fr, dr = info["first_refusal"], info["wallet_dry_run"]
            h = json.loads((out / "state" / "tx" / "bridge-burn-frozen-f2" / "00.json").read_text())["hash"]
            got = (f"signed {h}; first refusal at the {fr['at']} gate, code {fr['code']}; "
                   f"the wallet's dry run: {dr['revert_reason']}")
            act("B", f"the burn signed under the freeze: {f.name}", "ferrata-day1 sign --stage bridge-burn-frozen-f2",
                at, "signed only if Gate::admit gives 242", got, fr["code"] == 242)
res = json.loads((out / "state" / "tx" / "bridge-burn-frozen-f2" / "00.result.json").read_text())
act("B", "the burn in its block", "the block's receipt (lez-read.py; ferrata-day1 send re-executes the block for the "
    "exit code)", where[res["hash"]]["block_time_utc"], "failed, exit code 242, the fee charged",
    f"block {res['block']} #{where[res['hash']]['pos']}: {where[res['hash']]['outcome']}, exit code {res['exit_code']} "
    f"({res['reason']}); fee {res['fee_base']} charged", res["exit_code"] == 242 and
    where[res["hash"]]["outcome"] == "reverted")
(out / "actions.tsv").write_text("\n".join(acts) + "\n")
print(f"record: {sum(1 for _ in out.rglob('*') if _.is_file())} files; {len(rows) - 1} transactions; "
      f"{len(acts) - 1} actions; {len(hidden)} values redacted")
