"""RFP-022 U.5 and Priv.7: a private claim and a private burn whose LEZ fees the network's gas-drop relayer pays, with no
gas-drop setting and real proofs on a LEZ v0.4.1 sequencer, rebuilt from the raw records of two runs and held to the
figures of EVIDENCE rows 345 and 359, of the runs' READMEs and to the two status rows.

  e2e/runs/tool-gasdrop-v041-1      the `ferrata` tool's `claim` and `burn` (row 359), with the opt-out and four refusals
  e2e/runs/miniapp-gasdrop-v041-2   the mini-app's module, driven headless (row 345)
"""
from __future__ import annotations

import json
import re

from .core import check, fail_if

TOOL_RUN = "e2e/runs/tool-gasdrop-v041-1"
APP_RUN = "e2e/runs/miniapp-gasdrop-v041-2"
EVIDENCE_DOC = "docs/EVIDENCE.md"
STATUS_DOC = "docs/requirements-status.md"
STEPS = {
    TOOL_RUN: ["anvil (no fork)", "zone: programs and the stand-in instance", "vault deployed on the fork",
               "deposit (private, 0.01 ETH)", "operator import", "the network's gas-drop relayer (gasdrop.sh) and gateway",
               "no native LEZ", "claim: the dry run", "the opt-out, sent", "a dev-mode receipt", "the claim", "the job again",
               "burn: the dry runs", "the burn"],
    APP_RUN: ["anvil (no fork)", "zone: programs and the stand-in instance", "vault deployed on the fork",
              "deposit (private, 0.01 ETH)", "operator import", "the network's gas-drop relayer (gasdrop.sh) and gateway",
              "the chain service (seqnet-chain, sequencer: the gateway)", "the mini-app's private claim (gas drop by default)"],
}
GUEST = "0xce3ad533d2c72b38c9779f1c692dd784e3fd754612808696e1362da49c7f8125"
DROP = 50_000_000
USER = {n: f"{TOOL_RUN}/run/user/{f}.txt" for n, f in {
    "held": "03-claim-held", "opt-out": "04-claim-opt-out", "dev": "05-claim-dev-receipt", "claim": "06-claim",
    "burn dry": "08-burn-dry-run", "burn opt-out": "09-burn-dry-run-opt-out", "no drop": "10-burn-no-drop", "burn": "11-burn",
    "after": "13-burn-dry-run"}.items()}
SETTINGS = ("--gas-drop-inbox", "--relayer", "--no-gas-drop", "--no-delay")
FACTS, CHECKER = f"{TOOL_RUN}/run/tool/facts.json", f"{TOOL_RUN}/run/tool/checker.jsonl"
NATIVE = [f"{TOOL_RUN}/run/tool/user-native-{w}.json" for w in ("before", "after-claim", "after-burn")]
APP_NATIVE = [f"{APP_RUN}/run/miniapp/user-native-{w}.json" for w in ("before", "after")]
ANSWERS = [f"{TOOL_RUN}/run/tool/{f}.json" for f in ("dev-receipt-answer", "repost-answer")]
TERMS = [f"{TOOL_RUN}/run/tool/{f}.json" for f in ("terms-served", "terms-after-dev-receipt")]


def _run_files(run: str) -> list[str]:
    return [f"{run}/README.md", f"{run}/run/steps.tsv", f"{run}/run/lez/transactions.tsv",
            f"{run}/run/lez/gasdrop-relayer.jsonl", f"{run}/zone/config/sequencer-process.txt"]


INPUTS = (*_run_files(TOOL_RUN), *_run_files(APP_RUN), *USER.values(), FACTS, CHECKER, *NATIVE, *APP_NATIVE, *ANSWERS, *TERMS,
          f"{APP_RUN}/run/miniapp/replies.jsonl", f"{APP_RUN}/run/miniapp/calls.jsonl", EVIDENCE_DOC, STATUS_DOC)


def _read(ctx, rel: str) -> str:
    return ctx.path(rel).read_text(encoding="utf-8")


def _json(ctx, rel: str):
    return json.loads(_read(ctx, rel))


def _lines(ctx, rel: str) -> list[dict]:
    return [json.loads(x) for x in _read(ctx, rel).splitlines() if x.strip()]


def _row(ctx, doc: str, start: str, rfp: str | None = None) -> str:
    at = None
    for line in _read(ctx, doc).splitlines():
        if line.startswith("## RFP-02"):
            at = line[3:10]
        if line.startswith(start) and (rfp is None or at == rfp):
            return line
    return ""


def _transactions(ctx, run: str) -> dict:
    head, *rows = _read(ctx, f"{run}/run/lez/transactions.tsv").splitlines()
    names = head.split("\t")
    return {r["tx_hash"]: r for r in (dict(zip(names, line.split("\t"))) for line in rows)}


def _short(h: str) -> str:
    return f"{h[:8]}…{h[-4:]}"


@check(id="gasdrop-v041-real-proofs", family="record", rows=("RFP-022 U.5", "RFP-022 Priv.7"), evidence=(345, 359),
       mode="offline", tier="quick",
       title="The network's gas-drop relayer pays a private claim and a private burn by default, real proofs, LEZ v0.4.1",
       what="two runs' steps, commands and output, the relayer's lines, the gateway's and the receipt checker's answers, the "
            "module's replies, the zone's transactions and the user's own native LEZ: no gas-drop setting in any command, the "
            "fee payer named before each send, one sealed credit, the opt-out stopped unpaid, a dev-mode receipt, a second "
            "posting and three altered jobs refused",
       against="EVIDENCE rows 345 and 359, the tool run's README and the RFP-022 rows U.5 and Priv.7",
       inputs=INPUTS)
def gasdrop_v041(ctx):
    bad: list[str] = []

    def want(ok, what):
        if not ok:
            bad.append(what)

    def stated(where, text, fragments):
        for f in fragments:
            if f not in text:
                bad.append(f"{where}: {f!r} is absent")

    # Both runs: every step ok, proofs verified, and one sealed credit of the relayer.
    credit = {}
    for run in (TOOL_RUN, APP_RUN):
        steps = [line.split("\t") for line in _read(ctx, f"{run}/run/steps.tsv").splitlines()]
        want([s[0] for s in steps] == STEPS[run], f"{run}: the steps are {[s[0] for s in steps]}")
        want(all(s[1] == "ok" for s in steps), f"{run}: a step is not ok")
        want("RISC0_DEV_MODE absent" in _read(ctx, f"{run}/zone/config/sequencer-process.txt"),
             f"{run}: the sequencer does not say that it verifies every receipt")
        done = [x for x in _lines(ctx, f"{run}/run/lez/gasdrop-relayer.jsonl") if x.get("event") == "job-done"]
        want(len(done) == 1, f"{run}: {len(done)} gas drops, not 1")
        r = done[0]["result"] if done else {}
        want((r.get("amount"), r.get("applied"), r.get("sealed"), r.get("sends")) == (str(DROP), True, True, 1),
             f"{run}: the relayer's drop: {r}")
        credit[run] = r

    # The tool's run.
    f, tx = _json(ctx, FACTS), _transactions(ctx, TOOL_RUN)
    user = {n: _read(ctx, p) for n, p in USER.items()}
    command = {n: t.splitlines()[0] for n, t in user.items()}
    for n in ("held", "claim", "burn dry", "burn", "after"):
        want(not any(s in command[n] for s in SETTINGS), f"{USER[n]}: the command has a gas-drop or delay setting")
    pays = "fee payer: a fresh one-time private account, credited (sealed) by the network's gas-drop relayer " + f["relayer"]
    want(pays in user["held"] and pays in user["claim"], "the claim's fee payer line does not name the network's relayer")
    want("error: held by your claim delay" in user["held"], "the claim right after its deposit is not held")
    want("--no-gas-drop --send --yes" in command["opt-out"] and "fee payer: your private account that proves" in user["opt-out"]
         and re.search(r"holds 0, short of the fee of \d+", user["opt-out"]) and "\nsent: " not in user["opt-out"],
         "the opt-out does not name the user's own account and stop unpaid")
    want("RISC0_DEV_MODE=1" in command["dev"] and "\nsent: " not in user["dev"], "the dev-mode receipt's command")
    want(_json(ctx, ANSWERS[0]).get("error", "").startswith("the receipt does not check: refused"), "the dev-mode receipt's answer")
    want(_json(ctx, TERMS[0]) == _json(ctx, TERMS[1]), "the refused job changed the terms the gateway serves")
    want("was taken already" in _json(ctx, ANSWERS[1]).get("error", ""), "the job's second posting")
    checker = _lines(ctx, CHECKER)
    want([(c["exit"], c["answer"]["ok"]) for c in checker] == [(0, True)] + [(1, False)] * 3, "the checker's four answers")
    want(_json(ctx, TERMS[0])["imageId"] == GUEST == f["guest"], "the gas-drop guest")
    one = re.search(r"receives the relayer's credit \(transaction ([0-9a-f]{64})\)", user["claim"])
    got = re.search(r"the relayer's credit of (\d+) native LEZ, sealed, pending to it after (\d+) s \(receipt proven in ([\d.]+) s\)",
                    user["claim"])
    want(one and got, "the claim's gas-drop lines")
    fail_if(bad, "the gas-drop runs' records differ from what is stated")
    received, wait_s, receipt_s = int(got.group(1)), got.group(2), got.group(3)
    after_claim, after_burn = int(f["left_after_claim"]), int(f["left_after_burn"])
    want(credit[TOOL_RUN]["oneTimeAddress"] == f["one_time"] and credit[TOOL_RUN]["tx"] == f["drop"]["tx"], "the drop's account")
    for n, h in (("claim", f["claim_tx"]), ("burn", f["burn_tx"])):
        want(user[n].count(f"\nsent: {h}\n") == 1, f"{USER[n]}: the transaction sent is not {h}")
    for h in (f["drop"]["tx"], one.group(1), f["claim_tx"], f["burn_tx"]):
        t = tx.get(h, {})
        want(t.get("kind") == "private" and t.get("reverted", "") in ("", "false", "0", "no"), f"{h}: {t}")
    for n, left in (("burn dry", after_claim), ("burn", after_claim), ("after", after_burn)):
        want(f"fee payer: the one-time account {f['one_time']} of a gas drop, from the {left} native LEZ" in user[n],
             f"{USER[n]}: the fee payer line")
    want("fee payer: your private account that proves" in user["burn opt-out"], "the burn's opt-out")
    want("add --no-gas-drop to confirm that" in user["no drop"] and "\nsent: " not in user["no drop"], "a burn with no drop left")
    for p in [*NATIVE, *APP_NATIVE]:
        n = _json(ctx, p)
        want((n["public_0"], n["private_0"]) == ("0", "0"), f"{p}: the user holds native LEZ")
    row = _row(ctx, EVIDENCE_DOC, "| 359 | ")
    figures = [_short(f["claim_tx"]), _short(f["burn_tx"]), f"{f['claim_s']} s", f"{f['burn_s']} s", f"{DROP:,}", f"{received:,}",
               f"{DROP - received:,}", f"{received - after_claim:,}", f"{after_claim - after_burn:,}", f"{after_claim:,}",
               f"{after_burn:,}", f"{wait_s} s", f"{receipt_s} s"]
    stated("EVIDENCE row 359", row, figures)
    stated(f"{TOOL_RUN}/README.md", _read(ctx, f"{TOOL_RUN}/README.md"), figures)

    # The mini-app's run.
    atx = _transactions(ctx, APP_RUN)
    calls, replies = _lines(ctx, f"{APP_RUN}/run/miniapp/calls.jsonl"), _lines(ctx, f"{APP_RUN}/run/miniapp/replies.jsonl")
    want(all(r["ok"] for r in replies), "a call of the module failed")
    want(not any("no_gas_drop" in c["params"] for c in calls if c["method"] in ("claim", "burn")), "the module's calls opt out")
    jobs = [r["result"] for r in replies if "phases" in r["result"]]
    want([(j["kind"], j["state"], j["error"]) for j in jobs] == [("claim", "settled", None), ("burn", "settled", None)],
         f"the module's jobs: {[(j['kind'], j['state'], j['error']) for j in jobs]}")
    row = _row(ctx, EVIDENCE_DOC, "| 345 | ")
    for j in jobs:
        t = atx.get(j.get("tx_hash") or "", {})
        want(t.get("kind") == "private", f"the module's {j['kind']} {j.get('tx_hash')} is not a private transaction of the zone")
        stated("EVIDENCE row 345", row, [_short(j["tx_hash"] or "?" * 64), f"{j['elapsed_ms'] / 1000:,.0f} s"])

    # The two status rows.
    for name in ("U.5", "Priv.7"):
        text = _row(ctx, STATUS_DOC, f"| {name} | ", "RFP-022")
        stated(f"RFP-022 {name}", text, ["(row 359)", "row 345", "345, 359"])
    fail_if(bad, "the gas-drop runs' records differ from what is stated")
    return [f"tool: claim {_short(f['claim_tx'])} after {f['claim_s']} s and burn {_short(f['burn_tx'])} after {f['burn_s']} s, "
             f"paid by the drop's account ({DROP:,} → {received:,} → {after_claim:,} → {after_burn:,} native LEZ); the user held none",
            f"mini-app: claim {_short(jobs[0]['tx_hash'])} and burn {_short(jobs[1]['tx_hash'])} settled the same way"]
