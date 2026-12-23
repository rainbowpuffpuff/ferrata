"""RFP-022 U.1, U.2, U.5 and Priv.7: the mini-app clicked inside one headless Logos Basecamp, with real proofs, against a LEZ
v0.4.1 sequencer and an anvil fork of Sepolia, rebuilt from the raw records of three runs and held to the figures of EVIDENCE
rows 356, 360 and 364, of the runs' READMEs and to the four status rows.

  e2e/runs/bc041-12      the round trip, both chains' admin actions, and the recovery in a second, empty Basecamp (row 356)
  e2e/runs/bc041-gd-2    the same view through the network's gas-drop relayer (row 360)
  e2e/runs/bc041-own-1   the round trip, the admin's session and the recovery with Logos modules only: no chain service (row 364)
  e2e/basecamp041/own/records/d-public-open   LEZ's public testnet opened in the same view, read only (row 364)

What the checks compare is what each party wrote: the view's own steps and module calls, the Logos signer's requests, the
relayer module's lines, the vault as read on anvil, and the zone's transactions as read from its blocks.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from .checks_gasdrop import _json, _lines, _read, _row, _short
from .core import check, fail_if

TRIP, DROP, OWN = "e2e/runs/bc041-12", "e2e/runs/bc041-gd-2", "e2e/runs/bc041-own-1"
OPEN = "e2e/basecamp041/own/records/d-public-open"
EVIDENCE_DOC, STATUS_DOC = "docs/EVIDENCE.md", "docs/requirements-status.md"
MODULES = {"ferrata_bridge_module", "ferrata_relayer_module", "lez_core", "eth_rpc_module", "tx_sender_module",
           "signer_manager_module", "keystore_module", "fee_module", "evm_keystore_cli", "evm_signer_ui"}
APPROVALS = ["deposit", "vault-freeze", "vault-lift", "relayer-submitCandidate", "relayer-finalizeAttested", "relayer-release",
             "relayer-claimOwed", "vault-revoke"]
RECOVERY = ["a second Basecamp, empty: the mini-app opens", "the modules loaded by the Module Inspector; the session is empty",
            "the host's setup and the session from the seed",
            "connect and recover from the seed: the deposit claimed, the burn released",
            "the registry: caps and utilisation, read again in the second Basecamp"]
ALREADY_USED = "0xcad2ae02"  # the first four bytes of keccak256("NullifierAlreadyUsed()")
CREDIT = 50_000_000
LEFT_OUT = "not in the gas drop's run (it ends after the burn)"  # its driver names each step of the round trip that it leaves out
# The network session (row 364): what it may call, and what a person approved in Logos's signer. The relayer withdraws its
# own fee (claimOwed) when it finds it credited: before or after the admin's two.
LOGOS_ONLY = {"lez_core", "eth_rpc_module", "tx_sender_module", "ferrata_relayer_module", "LEZ JSON-RPC"}
READS_ONLY = LOGOS_ONLY - {"tx_sender_module", "ferrata_relayer_module"}
SENDING = ("send_generic_private_transaction_with_accounts", "sendTransaction", "eth_sendRawTransaction", "eth_sendTransaction")
OWN_APPROVALS = {"deposit-private", "deposit-public", "relayer-submitCandidate", "relayer-finalizeAttested", "relayer-release",
                 "vault-freeze", "vault-lift"}
OWN_RECOVERY = ["a second, empty Basecamp opens the mini-app",
                "the modules of the recovery loaded (Module Inspector); no chain service",
                "the host's setup: the Ethereum endpoint, lez_core's wallet from the phrase, the module's host settings",
                "the user opens the network session with the phrase",
                "everything found again from the phrase: both deposits claimed, both burns, the private one released",
                "the registry as the admin left it; the module's calls (Logos modules and LEZ JSON-RPC only)"]


def _run_files(run: str) -> list[str]:
    return [f"{run}/README.md", f"{run}/zone/config/sequencer-process.txt", f"{run}/run/lez/transactions.tsv",
            *(f"{run}/run/basecamp/{f}" for f in ("events.jsonl", "loaded.json", "summary.json", "approvals.json"))]


def _signer(n: int, name: str) -> str:
    return f"{TRIP}/run/basecamp/signer/s{n:02d}-{name}.json"


TRIP_INPUTS = (*_run_files(TRIP), *(_signer(n, a) for n, a in enumerate(APPROVALS, 1)), f"{TRIP}/run/params.json",
               *(f"{TRIP}/run/basecamp/{f}" for f in ("chain-checks.jsonl", "chain-calls.jsonl", "lez-admin-tries.json",
                                                      "relayer-events.jsonl", "recover/events.jsonl", "recover/positions.json",
                                                      "recover/empty-session.json")),
               EVIDENCE_DOC, STATUS_DOC)
DROP_INPUTS = (*_run_files(DROP), f"{DROP}/run/lez/gasdrop-relayer.jsonl", EVIDENCE_DOC, STATUS_DOC)
OWN_INPUTS = (*_run_files(OWN),
              *(f"{OWN}/run/basecamp/{f}" for f in ("state.json", "no-chain-service.txt", "chain-checks.jsonl", "relayer-events.jsonl",
                                                    "calls-user-session.json", "calls-admin-session.json", "recover/events.jsonl",
                                                    "recover/calls.json", "recover/positions-recovered.json", "recover/registry.json")),
              *(f"{OPEN}/{f}" for f in ("public-open.json", "registry.json", "registry-check.json")),
              f"{OWN}/run/lez/deployment.json", EVIDENCE_DOC, STATUS_DOC)


class _Told:
    """The differences found, and the wording for the two kinds: a fact of the records, and a figure a text must give."""

    def __init__(self):
        self.bad: list[str] = []

    def want(self, ok, what: str) -> None:
        if not ok:
            self.bad.append(what)

    def same(self, what: str, got, wanted) -> None:
        if got != wanted:
            self.bad.append(f"{what}: {got!r}, not {wanted!r}")

    def stated(self, where: str, text: str, figures) -> None:
        self.bad += [f"{where}: {f!r} is absent" for f in figures if f not in text]

    def close(self) -> None:
        fail_if(self.bad, "the Basecamp runs' records differ from what is stated")


def _zone(ctx, run: str) -> dict:
    head, *rows = _read(ctx, f"{run}/run/lez/transactions.tsv").splitlines()
    names = head.split("\t")
    return {r["tx_hash"]: r for r in (dict(zip(names, line.split("\t"))) for line in rows)}


def _common(ctx, told: _Told, run: str, steps: int) -> tuple[dict, dict, set]:
    """What the runs must show: every step passed in one go, the modules loaded, real proofs. Its summary, zone, checks."""
    events = _lines(ctx, f"{run}/run/basecamp/events.jsonl")
    done = [e for e in events if "step" in e and "skipped" not in e]
    told.same(f"{run}: the steps that ran", len(done), steps)
    told.want(all(e.get("ok") is True for e in done), f"{run}: a step did not pass")
    told.want(not any("resumed_at" in e or e.get("skipped", LEFT_OUT) != LEFT_OUT for e in events), f"{run}: a step was skipped (a resumed run)")
    summary = _json(ctx, f"{run}/run/basecamp/summary.json")
    if run != OWN:  # its driver writes neither: a resume shows in the events, a call that was cut fails its step
        told.same(f"{run}: resumed from", summary["resumed_from"], None)
        told.same(f"{run}: calls of the view the host cut", summary["view_calls_cut"], [])
    loaded = _json(ctx, f"{run}/run/basecamp/loaded.json")["loaded"]
    told.same(f"{run}: the modules loaded", set(loaded), MODULES)
    told.want("RISC0_DEV_MODE absent" in _read(ctx, f"{run}/zone/config/sequencer-process.txt"),
              f"{run}: the sequencer does not say that it verifies every receipt")
    return summary, _zone(ctx, run), {e["check"] for e in events if "check" in e}


def _applied(told: _Told, zone: dict, what: str, tx: str, kind: str, block: int, variant: str | None = None) -> None:
    t = zone.get(tx, {})
    told.same(f"{what} in the zone's blocks", (t.get("kind"), t.get("reverted"), t.get("block")), (kind, "false", str(block)))
    if variant:
        told.same(f"{what}: the bridge program's instruction", t.get("bridge_variant"), variant)


def _job_tx(job: dict) -> tuple[str, str]:
    sent = next(p for p in job["phases"] if p["state"] == "sent")["detail"]
    return sent["tx_hash"], sent["by"]


@check(id="basecamp041-round-trip", family="record", rows=("RFP-022 U.1", "RFP-022 U.2"), evidence=(356,), mode="offline",
       tier="quick",
       title="The mini-app's round trip, both chains' admin and the recovery, clicked in one headless Logos Basecamp",
       what="one run's records: 20 steps and the recovery's 5 in one go, the ten modules, eight Ethereum sends each approved in "
            "evm_signer_ui, the private claim and burn sent by lez_core, LEZ SetCap, Freeze, its lift and Tick in the zone's "
            "blocks, Pause refused, the release sent by ferrata_relayer_module, its replay refused, the revocation, and the "
            "positions found from the seed in a second, empty Basecamp",
       against="the zone's transactions, the vault as read on anvil, EVIDENCE row 356, the run's README, RFP-022 rows U.1 and U.2",
       inputs=TRIP_INPUTS)
def basecamp041_round_trip(ctx):
    told = _Told()
    summary, zone, checks = _common(ctx, told, TRIP, 20)

    # The recovery's own Basecamp: five steps, nothing carried over.
    second = _lines(ctx, f"{TRIP}/run/basecamp/recover/events.jsonl")
    told.same("the recovery's steps", [(e["step"], e.get("ok")) for e in second if "step" in e], [(s, True) for s in RECOVERY])
    empty = _json(ctx, f"{TRIP}/run/basecamp/recover/empty-session.json")
    told.want("no wallet session" in str(empty), "the second Basecamp did not start without a session")

    # Every Ethereum send: one request in the Logos signer, asked by Logos's sender, approved.
    approvals = _json(ctx, f"{TRIP}/run/basecamp/approvals.json")
    told.same("the approvals", [a["name"] for a in approvals], APPROVALS)
    for n, a in enumerate(approvals, 1):
        told.want(a["status"].startswith("Approved") and a["requester"] == "tx_sender_module", f"approval {a['name']}: {a}")
        if a["name"] not in APPROVALS:
            continue
        shown = _json(ctx, _signer(n, a["name"]))
        told.same(f"{a['name']}: the request approved", a["handle"], shown["handle"])
        purpose = " ".join(shown["sections"]["claimLine"])
        told.same(f"{a['name']}: asked by the relayer module", "[asked by ferrata_relayer_module]" in purpose,
                  a["name"].startswith("relayer-"))

    # The claim and the burn: proven and sent by lez_core, private, in the zone's blocks.
    lines = []
    for name in ("claim", "burn"):
        job = summary[f"{name}_job"]
        tx, by = _job_tx(job)
        told.same(f"the {name}'s job", (job["state"] if "state" in job else job["phases"][-1]["state"], job["error"], by),
                  ("settled", None, "lez_core"))
        _applied(told, zone, f"the {name}", tx, "private", summary[name]["block"])
        lines.append((name, tx, summary[name]["block"], job["elapsed_ms"]))
    told.want("the delay was waited out, not overridden" in checks, "the random delay was not waited out")

    # LEZ admin: each message in the zone's blocks, with the state read after it; Pause never sent.
    admin = _json(ctx, f"{TRIP}/run/basecamp/lez-admin-tries.json")
    setcap, out = summary["setcap"], admin["outcome"]
    _applied(told, zone, "SetCap", setcap["tx_hash"], "public", setcap["block"], "SetCap")
    told.same("the mint cap after SetCap", setcap["after"]["mint_cap"]["capacity"], "12000000000")
    for name, variant, until in (("freeze", "Freeze", admin["freeze_until_ms"]), ("lift", "Freeze", 0), ("tick", "Tick", 0)):
        job = out[name]["job"]
        told.same(f"{name}: its job", (job["state"], job["error"]), ("settled", None))
        _applied(told, zone, name, job["tx_hash"], "public", job["block"], variant)
        told.same(f"mints frozen after {name}", out[name]["token_gate_after"]["mints_frozen_until_ms"], until)
    pause = out["pause"]["job"]
    told.want(pause["tx_hash"] is None and 'the configuration\'s "watcher" is not one key ([])' in str(pause["error"]),
              f"Pause: {pause}")

    # The checkpoint, the release and its replay, the revocation: the relayer's lines beside the vault's state.
    vault = {c["label"]: c["eth"] for c in _lines(ctx, f"{TRIP}/run/basecamp/chain-checks.jsonl")}
    relayer = _lines(ctx, f"{TRIP}/run/basecamp/relayer-events.jsonl")
    cp, genesis = summary["checkpoint"], _json(ctx, f"{TRIP}/run/params.json").get("genesisState")
    final = [x for x in relayer if x.get("event") == "finalized"]
    told.same("the relayer's finalized checkpoint", [(x["newState"], x["burnRoot"]) for x in final], [(cp["newState"], cp["burnRoot"])])
    told.same("the vault's final state after it", vault["after finalizeAttested"]["final_state"], cp["newState"])
    told.want(genesis in (None, cp["parentState"]), "the checkpoint is not built on the vault's genesis state")
    released = [x["result"] for x in relayer if x.get("event") == "job-done" and x["result"].get("kind") == "release"]
    told.same("the relayer's releases", len(released), 1)
    r = released[0] if released else {}
    told.same("the release's recipient", r.get("recipient"), summary["fresh"])
    replay = summary["replay"]
    told.same("the same release again", (replay["tx"], replay["reverted"], replay["selector"]), (r.get("tx"), True, ALREADY_USED))
    told.same("the final state after the revocation", vault["after the revocation"]["final_state"], cp["parentState"])
    told.same("the revocation's own reading", summary["revocation"]["final_state"], cp["parentState"])

    # What the seed alone gave back in the second Basecamp.
    found = _json(ctx, f"{TRIP}/run/basecamp/recover/positions.json")
    told.same("the deposits recovered", [(d["leaf_index"], d["state"]) for d in found["deposits"]], [(summary["leaf"], "claimed")])
    told.same("the burns recovered", [(b["nullifier"], b["recipient"], b["released"]) for b in found["burns"]],
              [(r.get("nullifier"), summary["fresh"], True)])

    # The texts.
    calls = _lines(ctx, f"{TRIP}/run/basecamp/chain-calls.jsonl")
    figures = [f"{b}" for _, _, b, _ in lines] + [f"{ms:,} ms" for *_, ms in lines] + [
        f"block {setcap['block']}", *(f"block {out[n]['job']['block']}" for n in ("freeze", "lift", "tick")),
        f"{int(r.get('gasUsed', 0)):,} gas", f"{int(r.get('relayFee', 0)):,} wei", "NullifierAlreadyUsed()", f"{len(calls)} calls"]
    told.stated("EVIDENCE row 356", _row(ctx, EVIDENCE_DOC, "| 356 | "), figures)
    told.stated(f"{TRIP}/README.md", _read(ctx, f"{TRIP}/README.md"), figures)
    for name in ("U.1", "U.2"):
        told.stated(f"RFP-022 {name}", _row(ctx, STATUS_DOC, f"| {name} | ", "RFP-022"), ["(row 356", "Pause", "356"])
    told.close()
    return [f"{n}: {_short(tx)} in LEZ block {b}, private, by lez_core, {ms / 1000:,.0f} s" for n, tx, b, ms in lines] + [
        f"LEZ SetCap, Freeze, lift, Tick: blocks {setcap['block']}, " + ", ".join(str(out[n]['job']['block']) for n in ("freeze", "lift", "tick"))
        + "; Pause refused before sending",
        f"release {r['tx'][:10]}… by ferrata_relayer_module, its replay {ALREADY_USED}; eight sends approved; "
        "the second Basecamp found the claimed deposit and the released burn"]


@check(id="basecamp041-gas-drop", family="record", rows=("RFP-022 U.5", "RFP-022 Priv.7"), evidence=(360,), mode="offline",
       tier="quick",
       title="The mini-app through the network's gas drop in Logos Basecamp, by default, the user holding no native LEZ",
       what="one run's records: the box checked as the view opens, the acknowledgement asked when it is unchecked, the private "
            "claim and burn asked for with no opt-out, one sealed credit of the network's relayer, both paid from its one-time "
            "account, and the user's own native LEZ 0 before and after",
       against="the relayer's lines, the zone's transactions, EVIDENCE row 360, the run's README, RFP-022 rows U.5 and Priv.7",
       inputs=DROP_INPUTS)
def basecamp041_gas_drop(ctx):
    told = _Told()
    summary, zone, checks = _common(ctx, told, DROP, 12)
    for c in ("the gas drop's box is checked as the view opens", "the view's indicator: a gas drop pays the LEZ fee",
              "unchecked: the view asks for the acknowledgement, not given", "the indicator: no gas drop pays",
              "checked again: no acknowledgement asked; a gas drop pays"):
        told.want(c in checks, f"the view's check {c!r} is not in the record")
    g = summary["gas_drop"]
    relayer = g["info"]["published"]["relayer"]
    told.want(f"the network's gas-drop relayer {relayer}" in g["claim_fee_payer_shown"], "the claim screen does not name the relayer")
    told.same("the exposure with the drop and without", (g["deposit_leaks_on"].split(":")[1], g["deposit_leaks_off"].split(":")[1]),
              (" Minimal", " Elevated"))
    credits = [x["result"] for x in _lines(ctx, f"{DROP}/run/lez/gasdrop-relayer.jsonl") if x.get("event") == "job-done"]
    told.same("the relayer's drops", [(c["amount"], c["applied"], c["sealed"], c["sends"]) for c in credits],
              [(str(CREDIT), True, True, 1)])
    one = credits[0]["oneTimeAddress"] if credits else "?"
    out = []
    for name in ("claim", "burn"):
        job = summary[f"{name}_job"]
        told.same(f"the {name}'s opt-out", job["params"]["no_gas_drop"], False)
        tx, by = _job_tx(job)
        told.same(f"the {name} was sent by", by, "the chain service")
        told.same(f"the {name}'s last phase", (job["phases"][-1]["state"], job["error"]), ("settled", None))
        _applied(told, zone, f"the {name}", tx, "private", summary[name]["block"])
        out.append((name, tx, summary[name]["block"], job["elapsed_ms"]))
    told.want(f"the relayer credited the one-time account {one} with " in " ".join(checks), "the credit's account")
    told.want(f"the one-time account {one} of a gas drop, from the " in summary["burn"]["fee_payer"], "the burn's fee payer")
    left = summary["burn"]["fee_payer"].split("from the ")[1].split(" ")[0]
    for when in ("native_before", "native_after"):
        told.same(f"the user's own native LEZ, {when}", (g[when]["public_0"], g[when]["private_0"]), ("0", "0"))
    figures = [f"{int(left):,}", *(str(b) for _, _, b, _ in out), *(f"{ms:,} ms" for *_, ms in out)]
    told.stated("EVIDENCE row 360", _row(ctx, EVIDENCE_DOC, "| 360 | "), figures + [f"{relayer[:10]}…{relayer[-5:]}", f"{one[:10]}…{one[-4:]}"])
    told.stated(f"{DROP}/README.md", _read(ctx, f"{DROP}/README.md"), figures)
    for name in ("U.5", "Priv.7"):
        told.stated(f"RFP-022 {name}", _row(ctx, STATUS_DOC, f"| {name} | ", "RFP-022"), ["(row 360)", "359, 360", "no relayer"])
    told.close()
    return [f"{n}: {_short(tx)} in LEZ block {b}, private, {ms / 1000:,.0f} s" for n, tx, b, ms in out] + [
        f"one sealed credit of {CREDIT:,} from {relayer[:10]}… to {one[:10]}…; {int(left):,} left after the claim; the user held none"]


def _targets(told: _Told, what: str, calls: dict, allowed: set) -> int:
    """The module's own count of the calls it made outside itself: only to `allowed`. How many."""
    targets = calls["targets"]
    told.want(targets and set(targets) <= allowed, f"{what}: the module called {sorted(targets)}")
    told.same(f"{what}: the calls in all", calls["total"], sum(t["calls"] for t in targets.values()))
    return calls["total"]


def _registry_check():
    """e2e/basecamp041/own/registry-check.py: the view's registry beside the tokens' LEZ accounts, decoded by other code."""
    path = Path(__file__).resolve().parents[2] / "e2e/basecamp041/own/registry-check.py"
    spec = importlib.util.spec_from_file_location("registry_check", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@check(id="basecamp041-logos-modules-only", family="record", rows=("RFP-022 U.1", "RFP-022 U.2"), evidence=(364,), mode="offline",
       tier="quick",
       title="The mini-app's round trip, both chains' admin and the recovery in Logos Basecamp with Logos modules only",
       what="one run's records: 23 steps and the recovery's 6 in one go, no chain service in the tools or among the processes, "
            "every call of ferrata_bridge_module to a Logos module or to LEZ's JSON-RPC, the private claim and burn proven and sent "
            "by lez_core, the plaintext claim and the public burn signed by the module, a role's call refused for a phrase without "
            "the role, SetCap, Freeze, its lift and Tick in the zone's blocks, Pause refused, the release sent by "
            "ferrata_relayer_module, its replay refused, and everything found again from the phrase in a second, empty Basecamp; and "
            "LEZ's public testnet opened in the same view, read only, its registry beside the tokens' LEZ accounts",
       against="the zone's transactions, the vault as read on anvil, EVIDENCE row 364, the run's README, RFP-022 rows U.1 and U.2",
       inputs=OWN_INPUTS)
def basecamp041_logos_modules_only(ctx):
    told = _Told()
    summary, zone, checks = _common(ctx, told, OWN, 23)
    base = f"{OWN}/run/basecamp"
    state = _json(ctx, f"{base}/state.json")

    # No chain service, and what the module called instead.
    told.same("the chain service", _read(ctx, f"{base}/no-chain-service.txt").split("\n")[:2],
              ["seqnet-chain in the tools: no", "seqnet-chain processes at the end: 0"])
    user, both = (_json(ctx, f"{base}/calls-{who}-session.json") for who in ("user", "admin"))
    part, made = _targets(told, "the user's session", user, LOGOS_ONLY), _targets(told, "both sessions", both, LOGOS_ONLY)
    told.want(both["since_ms"] == user["since_ms"] and made > part, f"one count over both sessions: {part} calls, then {made}")
    again = _json(ctx, f"{base}/recover/calls.json")
    _targets(told, "the recovery", again, READS_ONLY)
    told.same("the recovery's sends", [m for t in again["targets"].values() for m in t["methods"] if m.split(" ")[-1] in SENDING], [])

    # The sessions: a bare LEZ RPC address, the deployment found by the zone's id.
    zone_id = _json(ctx, f"{OWN}/run/lez/deployment.json")["zone_id"].removeprefix("0x")
    for who in ("userSession", "adminSession"):
        told.same(f"{who}: the network", state[who]["network_kind"], "lez_rpc")
        told.want(any(f"zone is 0x{zone_id}" in c for c in state[who]["checks"]), f"{who}: the zone {zone_id} is not in its checks")

    # Every Ethereum send, approved in Logos's signer.
    approvals = summary["approvals"]
    told.same("the approvals", {a["name"] for a in approvals} - {"relayer-claimOwed"}, OWN_APPROVALS)
    # The signer's line reads "Approved" until another request takes its place ("1 waiting"): the relayer's own withdrawal
    # is asked for beside others, so its lines show whether it was sent.
    told.want(all((a["status"].startswith("Approved") or a["name"] == "relayer-claimOwed") and a["requester"] == "tx_sender_module"
                  for a in approvals), f"the approvals: {approvals}")

    # The two private calls by lez_core; the two public ones signed by the module.
    lines = []
    for name, reply, job, by, kind in (("private claim", "claim", "claimJob", "lez_core", "private"),
                                       ("private burn", "burn", "burnJob", "lez_core", "private"),
                                       ("plaintext claim", "plain_claim", "plainJob", "ferrata_bridge_module", "public"),
                                       ("public burn", "public_burn", "pubBurnJob", "ferrata_bridge_module", "public")):
        j = state[job]
        tx, sender = _job_tx(j)
        told.same(f"the {name}'s job", (j["state"], j["error"], sender.split(" ")[0]), ("settled", None, by))
        _applied(told, zone, f"the {name}", tx, kind, summary[reply]["block"])
        lines.append((name, tx, summary[reply]["block"], j["elapsed_ms"]))

    # LEZ admin: refused without the role; each message in the zone's blocks, with the state read after it; Pause refused.
    told.want("this phrase holds no account that is the configuration's admin" in summary["user_admin_refusal"], "the user's SetCap was not refused")
    setcap, admin = summary["setcap"], summary["lez_admin"]
    _applied(told, zone, "SetCap", setcap["tx_hash"], "public", setcap["block"], "SetCap")
    told.same("the mint cap after SetCap", str(admin["freeze"]["gate_after"]["mint_cap"]["capacity"]), "12000000000")
    for name, variant in (("freeze", "Freeze"), ("lift", "Freeze"), ("tick", "Tick")):
        told.same(f"{name}: its job", (admin[name]["state"], admin[name]["error"]), ("settled", None))
        _applied(told, zone, name, admin[name]["result"]["tx_hash"], "public", admin[name]["result"]["block"], variant)
    until = [int(admin[n]["gate_after"]["mints_frozen_until_ms"] or 0) for n in ("freeze", "lift", "tick")]
    told.want(until[0] > 0 and until[1:] == [0, 0], f"mints frozen until {until} after the Freeze, its lift and Tick")
    told.want("watcher" in admin["pause"]["refused"], f"Pause: {admin['pause']}")

    # The checkpoint and the release: the relayer's lines beside the vault's state; the wallet's own burn tree is the vault's.
    vault = {c["label"]: c["eth"] for c in _lines(ctx, f"{base}/chain-checks.jsonl")}
    relayer, cp = _lines(ctx, f"{base}/relayer-events.jsonl"), summary["checkpoint"]
    told.same("the relayer's finalized checkpoint", [(x["newState"], x["burnRoot"]) for x in relayer if x.get("event") == "finalized"],
              [(cp["newState"], cp["burnRoot"])])
    told.same("the vault's final state after it", vault["after finalizeAttested"]["final_state"], cp["newState"])
    told.same("the relayer's withdrawals of its fee", len([x for x in relayer if x.get("event") == "fees-collected"]),
              len([a for a in approvals if a["name"] == "relayer-claimOwed"]))
    told.same("the burn root the wallet read from the zone's blocks", state["positionsAfter"]["zone_read"]["burn_root"], cp["burnRoot"])
    released = [x["result"] for x in relayer if x.get("event") == "job-done" and x["result"].get("kind") == "release"]
    told.same("the relayer's releases", [r["recipient"] for r in released], [summary["fresh"].lower()])
    r, paid = released[0] if released else {}, summary["release_job"]["result"]
    told.same("the release the view names", (paid["tx_hash"], paid["nullifier"], paid["relayer"]["module"]),
              (r.get("tx"), r.get("nullifier"), "ferrata_relayer_module"))
    replay = summary["replay"]
    told.same("the same release again", (replay["tx"], replay["reverted"], replay["selector"]), (r.get("tx"), True, ALREADY_USED))

    # What the phrase alone gave back in the second Basecamp.
    second = _lines(ctx, f"{base}/recover/events.jsonl")
    told.same("the recovery's steps", [(e["step"], e.get("ok")) for e in second if "step" in e], [(s, True) for s in OWN_RECOVERY])
    found = _json(ctx, f"{base}/recover/positions-recovered.json")
    told.same("the deposits recovered", {(d["leaf_index"], d["state"]) for d in found["deposits"]},
              {(summary["deposits"][k]["leaf"], "claimed") for k in ("private", "public")})
    told.same("the burns recovered", [(b["i"], b["burn_index"], b["recipient"], b["released"]) for b in sorted(found["burns"], key=lambda b: b["i"])],
              [(0, 1, summary["fresh"].lower(), True), (1, 2, summary["fresh2"].lower(), False)])
    told.same("the mint cap read back", str(_json(ctx, f"{base}/recover/registry.json")["tokens"][0]["lez"]["mint_cap"]["capacity"]), "12000000000")

    # LEZ's public testnet in the same view, read only: what was called, and its registry beside the tokens' own accounts.
    public, other = _json(ctx, f"{OPEN}/public-open.json"), _registry_check()
    told.same("the public testnet's calls", set(public["calls"]["targets"]), {"LEZ JSON-RPC", "Ethereum JSON-RPC (direct)"})
    told.same("the public testnet's sends", [m for t in public["calls"]["targets"].values() for m in t["methods"] if m in SENDING], [])
    zone_read = public["positions"]["zone_read"]
    told.want(zone_read["whole"] and zone_read["read_to"] == zone_read["head"], f"the public testnet's blocks, not all read: {zone_read}")
    registry = _json(ctx, f"{OPEN}/registry.json")
    told.same("the public testnet's tokens", [t["symbol"] for t in registry["tokens"]], ["ETH", "TUSD"])
    told.same("the public testnet's registry beside the tokens' accounts",
              other.compare(registry, _json(ctx, f"{OPEN}/registry-check.json")["accounts"], other.reader()), [])
    told.stated("EVIDENCE row 364", _row(ctx, EVIDENCE_DOC, "| 364 | "), [
        f"{public['calls']['total']:,} calls", f"{zone_read['from']:,} to {zone_read['read_to']:,}", f"{zone_read['burns']:,} burns"])

    # The texts.
    figures = [f"block {b}" for _, _, b, _ in lines] + [f"{ms:,} ms" for *_, ms in lines[:2]] + [f"block {setcap['block']}"] + [
        f"block {admin[n]['result']['block']}" for n in ("freeze", "lift", "tick")] + [
        f"{int(r.get('gasUsed', 0)):,} gas", f"{int(paid['paid_wei']):,} wei", f"{made:,} calls", "NullifierAlreadyUsed()"]
    told.stated("EVIDENCE row 364", _row(ctx, EVIDENCE_DOC, "| 364 | "), figures)
    told.stated(f"{OWN}/README.md", _read(ctx, f"{OWN}/README.md"), figures)
    for name in ("U.1", "U.2"):
        told.stated(f"RFP-022 {name}", _row(ctx, STATUS_DOC, f"| {name} | ", "RFP-022"), ["row 364", "Pause", ", 364;"])
    told.close()
    blocks = [str(setcap["block"]), *(str(admin[n]["result"]["block"]) for n in ("freeze", "lift", "tick"))]
    return [f"{n}: {_short(tx)} in LEZ block {b}, {ms / 1000:,.0f} s" for n, tx, b, ms in lines] + [
        f"LEZ SetCap, Freeze, lift, Tick: blocks {', '.join(blocks)}; Pause refused, and SetCap from a phrase without the role",
        f"{made:,} calls outside itself, all to {', '.join(sorted(LOGOS_ONLY))}; no chain service",
        f"release {str(r.get('tx'))[:10]}… by ferrata_relayer_module, its replay {ALREADY_USED}; the second Basecamp found both "
        "deposits and both burns",
        f"LEZ's public testnet, read only: {public['calls']['total']} calls, blocks {zone_read['from']:,} to {zone_read['read_to']:,}, "
        "the registry of ETH and TUSD equal to their LEZ accounts"]
