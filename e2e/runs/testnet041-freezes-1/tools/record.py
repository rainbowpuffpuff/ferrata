"""record.py OUT RUN RAW: the record e2e/runs/testnet041-freezes-1 (OUT) from this lane's run/ and raw/ folders.
Copies the raw outputs (no key material is in them: keys are named by path only), writes transactions.tsv (the bridge
record's columns: chain step what transaction block status fee block_hash bedrock tip refund) and actions.tsv (every
refused or passing action, both chains). Standard library only."""
import json, re, shutil, sys
from pathlib import Path

out, run, raw = (Path(p) for p in sys.argv[1:4])
if out.exists():
    shutil.rmtree(out)
(out / "sepolia").mkdir(parents=True)

# --- Sepolia: the driver's outputs ---------------------------------------------------------------------------------
s = run / "sepolia"
for f in ("probes.tsv", "state.jsonl", "sepolia.log"):
    shutil.copy(s / f, out / "sepolia" / f)
shutil.copy(s / "transactions.tsv", out / "sepolia" / "sends.tsv")
shutil.copytree(s / "calls", out / "sepolia" / "calls")
shutil.copytree(s / "tx", out / "sepolia" / "tx")

# --- LEZ: the stages as ferrata-day1 stored them, and the logs ------------------------------------------------------
for st in sorted((run / "store" / "tx").glob("bridge-freeze-*")):
    d = out / "state" / "tx" / st.name
    d.mkdir(parents=True)
    for f in ("00.json", "00.result.json", "00.tx", "stage.json"):
        shutil.copy(st / f, d / f)
shutil.copytree(run / "lez-logs", out / "lez" / "logs")
shutil.copy(run / "day1-state" / "ledger" / "rewinds.tsv", out / "lez" / "rewinds.tsv")
shutil.copytree(run / "cli", out / "cli")
# A burn's dry run prints the note it would make public: r and COut of the wallet's next burn (counter 1), which was
# never sent. Written here they would tie that burn, if it is ever sent, to this wallet and its recipient in advance:
# both are redacted in the record (run/cli/ keeps them, on this machine only).
for f in sorted((out / "cli").glob("*.log")):
    t = f.read_text()
    r = re.sub(r"(note r|COut) 0x[0-9a-f]{64}", r"\1 <redacted: the next burn's, not sent>", t)
    if r != t:
        f.write_text(r)
(out / "reads").mkdir()
for f in sorted((raw / "sepolia").glob("return-*.tx.json")):
    shutil.copy(f, out / "reads" / f.name)
shutil.copytree(run / "fetch" / "proofs" / "11839200", out / "reads" / "record-11839200")
shutil.copy(raw / "recheck" / "lez.jsonl", out / "reads" / "recheck-lez-0109Z.jsonl")
shutil.copy(raw / "recheck" / "sepolia.jsonl", out / "reads" / "recheck-sepolia.jsonl")
# payer-022 before L1 (transcribed: the read went to the terminal only) and after L4 (ferrata-day1 balances: its payer)
shutil.copy(raw / "balances-before-0042Z.txt", out / "reads" / "payer-022-before.txt")
after = sorted(raw.glob("balances-*Z.json"))[-1]
pay = json.loads(after.read_text())
(out / "reads" / "payer-022-after.json").write_text(json.dumps({"read_utc": pay["read_utc"], "payer": pay["payer"]}, indent=2) + "\n")
for f in sorted((raw / "recheck2").glob("lez-*.jsonl")):  # getTransaction after the 01:11Z replacement
    shutil.copy(f, out / "reads" / f"recheck-{f.stem}Z.jsonl")
# Where the transactions are now, read from the blocks themselves (bin/where.sh): the newest scan
# (only its result: the decoded blocks it read name other accounts' transactions too, and stay in raw/where/)
where_dir = sorted((raw / "where").iterdir())[-1]
(out / "reads" / "where-lez").mkdir()
for f in ("where.jsonl", "head.txt"):
    shutil.copy(where_dir / f, out / "reads" / "where-lez" / f)
where = {json.loads(l)["tx"]: json.loads(l) for l in (where_dir / "where.jsonl").read_text().splitlines()}
assert all(w["block"] is not None and w["outcome"] == "applied" and w["hash_ok"] for w in where.values()), where

# The sequencer replaced head blocks twice during the run (lez/rewinds.tsv): the blocks above 24743 (the follower saw
# it at 01:05:48Z: the configuration's lift, first seen in block 24744, is applied in block 24745) and the blocks above
# 24745 (the new block 24746 is stamped 01:11:35Z; the follower saw it at 01:15:37Z: the ETH freeze, first seen in
# block 24746 #0, and the ETH lift, first seen in block 24747 #0, are both applied in the new block 24746, #1 and #3). Each result names the block its transaction is in now (reads/where-lez);
# the first sighting is kept beside it.
for st in sorted((out / "state" / "tx").glob("bridge-freeze-*")):
    res = json.loads((st / "00.result.json").read_text())
    w = where[res["hash"]]
    now_hash = w["block_hash"].removeprefix("0x")
    if (w["block"], now_hash) != (res["block"], res["block_hash"]):
        shutil.copy(st / "00.result.json", st / "00.result.first-seen.json")
        res["first_seen"] = {"block": res["block"], "block_hash": res["block_hash"], "settled_utc": res["settled_utc"],
                             "note": "the sequencer replaced this block (lez/rewinds.tsv); the same transaction "
                                     "is applied in the block named here now, with the same gas and fee"}
        res["block"], res["block_hash"], res["position"] = w["block"], now_hash, w["pos"]
        res["reread_utc"] = (where_dir / "head.txt").read_text().split(" at ")[1].strip()
        for k in ("gas_exec", "gas_stor", "fee_base"):
            assert str(res[k]) == str(w["fee"][k]), (res["hash"], k)
        (st / "00.result.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n")

# --- transactions.tsv ------------------------------------------------------------------------------------------------
rows = ["chain\tstep\twhat\ttransaction\tblock\tstatus\tfee\tblock_hash\tbedrock\ttip\trefund"]
sep = {json.loads(l)["tx"]: json.loads(l) for l in (raw / "recheck" / "sepolia.jsonl").read_text().splitlines()}
whats = {
    "D1": "setDepositsFrozen(true): deposits of the whole vault frozen, by the freeze authority",
    "D3": "setDepositsFrozen(false): lifted, by the freeze authority",
    "R1": "setReleasesFrozen(true): releases of the whole vault frozen, by the freeze authority",
    "R3": "setReleasesFrozen(false): lifted, by the freeze authority",
    "K1": "setCheckpointsFrozen(true): checkpoints frozen, by the freeze authority",
    "K3": "setCheckpointsFrozen(false): lifted, by the freeze authority",
    "TD1": "setTokenDepositsFrozen(ETH, true): ETH deposits frozen, by the freeze authority",
    "TD3": "setTokenDepositsFrozen(ETH, false): lifted, by the freeze authority",
    "TR1": "setTokenReleasesFrozen(ETH, true): ETH releases frozen, by the freeze authority",
    "TR3": "setTokenReleasesFrozen(ETH, false): lifted, by the freeze authority",
    "P1": "pauseCheckpoints(): checkpoints paused for 12 h, by watcher 1",
    "P3": "setCheckpointsFrozen(false): the pause lifted, by the freeze authority",
}
for ln in (s / "transactions.tsv").read_text().splitlines():
    c = ln.split("\t")
    step = c[1].split()[0]
    r = sep[c[4]]
    assert r["status"] == 1 and r["block"] == int(c[5]), c
    rows.append("\t".join(["sepolia", step, whats[step], c[4], str(r["block"]), "success", r["cost_eth"],
                           r["block_hash"], "", "", ""]))
lez_steps = [("L1", "bridge-freeze-config-mb-on"), ("L2", "bridge-freeze-config-mb-off"),
             ("L3", "bridge-freeze-token-eth-mb-on"), ("L4", "bridge-freeze-token-eth-mb-off")]
for step, st in lez_steps:
    m = json.loads((out / "state" / "tx" / st / "00.json").read_text())
    w = where[m["hash"]]
    what = m["label"] + " (signed by the freeze authority; payer-022 co-signs and pays the fee)"
    rows.append("\t".join(["lez", step, what, m["hash"], str(w["block"]), "applied", str(w["fee"]["fee_base"]),
                           w["block_hash"], w["bedrock"], str(w["fee"]["tip"]), str(w["fee"]["refund"])]))
(out / "transactions.tsv").write_text("\n".join(rows) + "\n")

# --- actions.tsv: every refused or passing action ---------------------------------------------------------------------
acts = ["chain\tstep\taction\tchecked_as\tat\texpected\tgot\tverdict"]
for ln in (s / "probes.tsv").read_text().splitlines():
    utc, name, frm, val, blk, ts, want, got, verdict = ln.split("\t")
    acts.append("\t".join(["sepolia", name.split()[0] if re.match(r"^[A-Z]+[0-9]*b?\b", name) else "", name,
                           f"eth_call from {frm}" + (f", value {val} wei" if val != "0" else ""),
                           f"block {blk} (time {ts})", want, got, verdict]))
for f in sorted((out / "cli").glob("*.log")):
    t = f.read_text()
    name = re.search(r"^## \S+ (\S+)", t).group(1)
    err = re.search(r"^error: (.*)$", t, re.M)
    got = err.group(1) if err else ("dry run planned; not sent" if "not sent: a dry run" in t else
                                    ("status read" if "freezes of the whole configuration" in t else "?"))
    utc = re.search(r"^## (\S+)", t).group(1)
    acts.append("\t".join(["lez", "", f"ferrata {name}", "the CLI (dry run: nothing signed or sent)", utc, "", got, ""]))
for f in sorted((out / "lez" / "logs").glob("*-check-*.log")):
    t = f.read_text()
    i = t.find("{")
    if i < 0:
        continue
    try:
        d = json.loads(t[i:t.rfind("}") + 1])
    except ValueError:
        continue
    if "admit_now" not in d:
        continue
    a = d["admit_now"]
    got = (f"config gate: mint {a['config']['mint']}, burn {a['config']['burn']}; ETH gate: mint "
           f"{a['token']['mint'] if a['token'] else '-'}, burn {a['token']['burn'] if a['token'] else '-'}")
    acts.append("\t".join(["lez", "", f"Gate::admit (the program's function) on the zone's gates: {f.name}",
                           "ferrata-day1 bridge-freeze --check-only (nothing stored or sent)", f.name[:16], "", got, ""]))
(out / "actions.tsv").write_text("\n".join(acts) + "\n")
print(f"record: {sum(1 for _ in out.rglob('*') if _.is_file())} files; {len(rows) - 1} transactions; "
      f"{len(acts) - 1} actions")
