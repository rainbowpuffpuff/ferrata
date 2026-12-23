#!/usr/bin/env python3
"""The view's registry beside the LEZ accounts it shows: every token's caps, levels and freezes, read and decoded a second time.

    python3 -I e2e/basecamp041/own/registry-check.py REGISTRY_JSON OUT_JSON [--lez URL]

REGISTRY_JSON is what the mini-app's registry held (`public-open.mjs`). Each token's account `token(config, token)` is read
from the LEZ network's RPC and decoded by `scripts/live-testnet041.py`, which shares no code with the module, then compared
field by field. OUT_JSON keeps the accounts' bytes, so `compare` can be run again without a network
(`scripts/verify.py basecamp041-logos-modules-only`). Exit 0 when every field agrees, 1 when one does not.
"""
import argparse
import base64
import importlib.util
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def reader():
    spec = importlib.util.spec_from_file_location("live_testnet041", ROOT / "scripts/live-testnet041.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, mod)
    spec.loader.exec_module(mod)
    return mod


def shown(token: dict) -> dict:
    """A token's LEZ side as the view's registry has it."""
    t = token["lez"]
    bucket = lambda b: {"capacity": int(b["capacity"]), "refill": int(b["refill_per_second"]), "level": int(b["level"]), "last_ms": int(b["last_ms"])}
    return {"now_ms": int(t["now_ms"]), "mints_until": int(t["mints_frozen_until_ms"]), "burns_until": int(t["burns_frozen_until_ms"]),
            "mint": bucket(t["mint_cap"]), "burn": bucket(t["burn_cap"]), "known_until": int(t["known_until_leaf"]), "decimals": int(token["decimals"])}


def held(state: bytes, live) -> dict:
    """The same from the account's bytes."""
    s = live.bridge_state(state)
    if s["role"] != "token":
        raise ValueError(f"not a token's account: {s}")
    return {**s["gate"], "known_until": s["known_until"], "decimals": s["decimals"], "token": s["token"]}


def compare(registry: dict, accounts: dict, live) -> list:
    """Every difference between the registry and the accounts; none when they agree."""
    out = []
    if {t["token"].lower() for t in registry["tokens"]} != set(accounts):
        out.append(f"the tokens: {[t['token'] for t in registry['tokens']]} and {sorted(accounts)}")
    for t in registry["tokens"]:
        mine = shown(t)
        theirs = held(base64.b64decode(accounts[t["token"].lower()]["state"]), live)
        if theirs.pop("token") != t["token"].lower():
            out.append(f"{t['symbol']}: the account is another token's")
        out += [f"{t['symbol']} {k}: the view {mine[k]}, the account {theirs[k]}" for k in mine if mine[k] != theirs[k]]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("registry")
    ap.add_argument("out")
    ap.add_argument("--lez", default="https://testnet.lez.logos.co")
    a = ap.parse_args()
    live, registry = reader(), json.loads(Path(a.registry).read_text())
    program = live.Index().bridge  # the bridge program of the committed records
    cid = bytes.fromhex(registry["lez_config"]["config_id"].removeprefix("0x"))
    accounts = {}
    for t in registry["tokens"]:
        account = live.lez.b58encode(live.token_account(live.lez.b58decode(program), cid, t["token"].lower()))
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getAccount", "params": [account]}).encode()
        with urllib.request.urlopen(urllib.request.Request(a.lez, body, {"content-type": "application/json"}), timeout=30) as r:
            got = json.loads(r.read())["result"]
        state = live.VT.account_actor_state(got, program)
        accounts[t["token"].lower()] = {"account": account, "state": base64.b64encode(state or b"").decode()}
    differ = compare(registry, accounts, live)
    Path(a.out).write_text(json.dumps({"read": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "from": a.lez, "accounts": accounts, "differ": differ}, indent=1) + "\n")
    for t in registry["tokens"]:
        s = shown(t)
        print(f"{t['symbol']}: mint {s['mint']['level']:,} of {s['mint']['capacity']:,}, burn {s['burn']['level']:,} of {s['burn']['capacity']:,} LEZ units, "
              f"frozen until {s['mints_until']} and {s['burns_until']}")
    print("\n".join(differ) or f"every field of {len(accounts)} tokens agrees with the LEZ accounts")
    return 1 if differ else 0


if __name__ == "__main__":
    raise SystemExit(main())
