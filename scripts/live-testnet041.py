#!/usr/bin/env python3
"""Ferrata on the public LEZ testnet (v0.4.1), read live: one local page (or one text report) of what the light
client and the bridge hold right now. Python 3.11+ standard library only; it needs no key and sends no transaction.

    python3 -I scripts/live-testnet041.py            # serves one page on 127.0.0.1 at a free port; prints its address
    python3 -I scripts/live-testnet041.py --text     # prints the same facts once, then exits
    python3 -I scripts/live-testnet041.py --vault 2  # the second vault (24 December 2026, RISC Zero's verifier 3.2.0)

Exit status of --text: 0 when everything read agrees, 1 when something read disagrees (named in the output), 2 when
nothing disagrees but an endpoint did not answer (named too).

What it reads, with scripts/verify-testnet041.py's readers, at most --rate requests a second to each host:
- the LEZ testnet's JSON-RPC: the light client's instance account, every block from the run's first one (each block's
  hash recomputed and linked to the one before; Finalized blocks cached on disk), and the bridge's public accounts;
- one Sepolia JSON-RPC at a time (the next one when it does not answer): the vault's views and events;
- two Sepolia beacon APIs: the block root at the slot the light client holds, and their newest finalized slot.

The committed records (e2e/runs/testnet041-*) are its index: the programs, the instance, the vault, the tokens, the
first blocks to read. Their numbers are shown, marked "from the record", only until the chains answer. A number read
from a chain carries the time it was read and the endpoint that served it. The server binds 127.0.0.1, answers GET on
five fixed paths, refuses any other Host header, relays nothing a client asks for, and sends a strict
Content-Security-Policy; the page loads nothing from outside.
"""
from __future__ import annotations

import argparse
import base64
import html
import http.server
import importlib.util
import json
import re
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from verifylib import lc, lez, lez040  # noqa: E402


def _verifier_module():
    spec = importlib.util.spec_from_file_location("verify_testnet041", ROOT / "scripts/verify-testnet041.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, mod)
    spec.loader.exec_module(mod)
    return mod


VT = _verifier_module()
Unavailable, Answer = VT.Unavailable, VT.Answer

RECORDS = ("e2e/runs/testnet041-1", "e2e/runs/testnet041-bridge-1", "e2e/runs/testnet041-return-1")
# --vault: the light client's record, the vault's own with its way into LEZ, and its way back's (none until it is written;
# testnet041-return-2 is the first vault's second trip)
VAULTS = {1: RECORDS, 2: ("e2e/runs/testnet041-1", "e2e/runs/testnet041-bridge-2", "e2e/runs/testnet041-return-3")}
BRIDGE_DOMAIN = "ferrata-lez/v1/bridge/"
ETH = "0x" + "00" * 20
GROTH16_310 = "0xe71e6620"  # RISC Zero 3.1.0's Groth16 verifier SELECTOR() (vault/script/params/verifier-31.json)
GROTH16_320 = "0x2f34b762"  # RISC Zero 3.2.0's, the first release with the advisory's fix (ADR 0070)
ADVISORY = "https://github.com/risc0/risc0/security/advisories/GHSA-2hwm-f3w3-mqh4"
ADVISORY_DOC = "docs/security/risc0-advisory-2026-12-15/README.md"
ETHERSCAN = "https://sepolia.etherscan.io"
LEZ_EXPLORER_NOTE = ("LEZ transactions are named by hash, not linked: on 22 December 2026 the LEZ Block Explorer at "
                     "explorer.testnet.lez.logos.co answered \"not found\" for this run's blocks and transactions.")
REFRESH = 60.0
MSG = ["Burn", "ImportRoot", "Sunset", "Echo", "Init", "Claim", "ClaimPrivately", "Read", "WriteRoot", "Spend", "Mint",
       "Register", "ImportFees", "WriteToken", "ExtendFees", "Issue", "Admit", "Freeze", "SetCap", "Tick",
       "AttestRetired", "ProposeRoles", "ApplyRoles", "CancelRoles", "Pause", "Cosigned", "Transfer", "Credit",
       "SetDepth", "AttestListing", "SetListing", "CollectFees", "AccrueFees", "MintFees"]  # idl/ferrata_bridge.idl.json
EVENTS = {name: "0x" + VT.keccak256(sig.encode()).hex() for name, sig in {
    "Deposit": "Deposit(address,uint64,uint64,address,uint256,bytes32)",
    "Release": "Release(bytes32,address,address,uint256,address,uint256,bytes32)",
    "CandidateSubmitted": "CandidateSubmitted(bytes32,bytes32,bytes32,uint64,uint64,bool,uint256,uint64,bytes32,uint32,"
                          "uint32)",
    "CheckpointFinalized": "CheckpointFinalized(uint256,bytes32,bytes32,bytes32,uint64,uint64,bool,uint64,bytes32,uint32,"
                           "uint32)",
    "CandidateCancelled": "CandidateCancelled(bytes32,uint64,bytes32)",
    "BeaconRecorded": "BeaconRecorded(uint256,uint256,bytes32)",
}.items()}


def utc(ts: float | None) -> str:
    return "" if ts is None else datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def span(seconds: float) -> str:
    s = int(abs(seconds))
    if s < 90:
        return f"{s} s"
    if s < 5400:
        return f"{round(s / 60)} min"
    if s < 172800:
        return f"{s // 3600} h {s % 3600 // 60} min"
    return f"{s / 86400:.1f} days"


def units(amount: int, decimals: int) -> str:
    whole, frac = divmod(int(amount), 10 ** decimals)
    out = f"{whole:,}"
    if frac:
        out += "." + f"{frac:0{decimals}d}".rstrip("0")
    return out


def host(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc or url


# ---- the network: every request through one transport (the tests put recorded answers in its place) -------------
class LockedPacer(VT.Pacer):
    """verify-testnet041's pacer, safe across the reader threads: one host's requests wait in turn."""

    def __init__(self, rate: float):
        super().__init__(rate)
        self.lock = threading.Lock()
        self.hosts = {}

    def wait(self, url: str):
        with self.lock:
            hl = self.hosts.setdefault(host(url), threading.Lock())
        with hl:
            super().wait(url)

    def note(self, url: str, n: int):
        with self.lock:
            super().note(url, n)


def http_transport(url: str, body, timeout: float, tries: int):
    try:
        return VT.http(url, body, timeout=timeout, tries=tries)
    except AttributeError:  # verify-testnet041's http() names a refused request by its method: a batch has none
        raise Answer(f"{host(url)} refused a batch request") from None


class Net:
    """The transport, and what each endpoint did: its last answer, its last failure, its requests."""

    def __init__(self, transport=http_transport, timeout: float = 20.0, tries: int = 2):
        self.transport = transport
        self.timeout = timeout
        self.tries = tries
        self.lock = threading.Lock()
        self.seen = {}  # host -> {"ok": ts, "fail": ts, "error": str, "requests": n}

    def _mark(self, url, ok, error=""):
        with self.lock:
            s = self.seen.setdefault(host(url), {"ok": None, "fail": None, "error": "", "requests": 0})
            s["requests"] += 1
            if ok:
                s["ok"], s["error"] = time.time(), ""
            else:
                s["fail"], s["error"] = time.time(), str(error)[:160]

    def get(self, url: str, body=None):
        try:
            out = self.transport(url, body, self.timeout, self.tries)
        except Unavailable as e:
            self._mark(url, False, e)
            raise
        except Answer as e:  # the endpoint answered (an error answer): it is up
            self._mark(url, True)
            raise
        self._mark(url, True)
        return out

    def rpc(self, url: str, method: str, params=()):
        out = self.get(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)})
        if isinstance(out, dict) and out.get("error"):
            raise Answer(f"{method}: {out['error']}")
        return out.get("result") if isinstance(out, dict) else None

    def batch(self, url: str, calls: list) -> list:
        """One JSON-RPC batch (one request); each item's result, or an Answer for an item the endpoint refused."""
        if not calls:
            return []
        body = [{"jsonrpc": "2.0", "id": i, "method": m, "params": list(p)} for i, (m, p) in enumerate(calls)]
        out = self.get(url, body)
        if not isinstance(out, list):
            raise Unavailable(f"{host(url)}: a batch answered with {type(out).__name__}")
        by_id = {o.get("id"): o for o in out if isinstance(o, dict)}
        res = []
        for i in range(len(calls)):
            o = by_id.get(i)
            if o is None:
                raise Unavailable(f"{host(url)}: no answer to item {i} of a batch")
            if VT.rate_limited(o.get("error") or {}) and o.get("error"):
                raise Unavailable(f"{host(url)}: rate limited")
            res.append(Answer(str(o["error"])[:200]) if o.get("error") else o.get("result"))
        return res


class LiveLez(VT.Lez):
    """verify-testnet041's LEZ client and block scan, through the live transport."""

    def __init__(self, url: str, cache: Path | None, net: Net):
        super().__init__(url, cache)
        self.net = net
        self.final_done = set()  # Finalized blocks already summarized: neither kept in memory nor read again

    def _cached(self, bid: int):
        if bid in self.final_done:
            return b"\x02"
        return super()._cached(bid)

    def call(self, method: str, params=()):
        if method not in self.READS:
            raise Answer(f"{method}: not a read this tool sends")
        self.calls += 1
        return self.net.rpc(self.url, method, params)

    def forget_unfinal(self):
        """Blocks not Finalized may still change: read them again at the next refresh."""
        for bid in [b for b, raw in self.blocks.items() if not raw or raw[-1] != 2]:
            del self.blocks[bid]


# ---- the record: the index this view starts from ---------------------------------------------------------------------
def read_tsv(f: Path) -> list:
    if not f.is_file():
        return []
    rows = [ln.split("\t") for ln in f.read_text().splitlines() if ln.strip()]
    return [dict(zip(rows[0], r)) for r in rows[1:]] if rows else []


class Index:
    """What the committed records say: the identities to read, and the numbers shown until the chains answer."""

    def __init__(self, root: Path = ROOT, records=RECORDS):
        dirs = [root / d for d in records]
        self.names = records
        self.which = next((n for n, r in VAULTS.items() if tuple(records) == r), 1)
        self.back = records[2] if dirs[2].is_dir() else "no way back recorded yet"
        self.rec = VT.Record(dirs[:2] + [d for d in dirs[2:] if d.is_dir()])
        run = self.rec.run
        self.program = run["program"]
        self.instance = run["instance"]
        self.checkpoint_slot = run.get("checkpoint_slot")
        self.bridge = VT.record_bridge(self.rec)
        self.vault = self.rec.value("vault", "FERRATA_VAULT")
        if isinstance(self.vault, dict):
            self.vault = self.vault.get("address")
        self.cid = (self.rec.value("lezConfigId", "configId") or "").lower().removeprefix("0x")
        summary = VT.load_json(dirs[1] / "params/deploy-summary.json") or {}
        created = summary.get("created") or {}
        self.tusd = (created.get("token") or "").lower()
        self.stop = (created.get("emergencyStop") or "").lower()
        self.groth16 = (created.get("groth16Verifier") or "").lower()
        bridge_rows = read_tsv(dirs[1] / "transactions.tsv")
        vault_rows = [r for r in bridge_rows if r.get("chain") == "sepolia" and r.get("what") == "vault"]
        self.vault_block = int(vault_rows[0]["block"]) if vault_rows else None
        lez_blocks = [int(r["block"]) for r in read_tsv(dirs[0] / "transactions.tsv") if r.get("block", "").isdigit()]
        self.lez_first = min(lez_blocks) if lez_blocks else 22180
        self.bridge_first = min((int(r["block"]) for r in bridge_rows if r.get("chain") == "lez"
                                 and r.get("block", "").isdigit()), default=self.lez_first)
        # the numbers of the records, each with where it comes from
        ledger = self.rec.daemon_txs
        fins = [d for d in ledger if d.get("step", "").endswith("Finish") and d.get("status") == "applied"]
        sessions = read_tsv(dirs[0] / "state/sessions.tsv")
        self.r_slot = max([int(s["finalized_slot_after"]) for s in sessions if s.get("finalized_slot_after", "").isdigit()]
                          + [self.checkpoint_slot or 0])
        self.r_updates = len(fins)
        self.r_update_block = int(fins[-1]["block"]) if fins else None
        self.r_until = run.get("last_event_utc") or run.get("written_utc")
        deps = [r for r in bridge_rows if r.get("chain") == "sepolia" and r.get("what", "").startswith("deposit ")]
        self.r_deposits = [r["what"].split(" (")[0].removeprefix("deposit ") for r in deps]
        self.r_claims = sum(1 for r in bridge_rows if r.get("chain") == "lez" and r.get("what", "").startswith("claim"))
        self.r_burns = [m.group(1) for r in bridge_rows if r.get("chain") == "lez"
                        for m in [re.match(r"burn ([0-9.]+ [A-Z]+)", r.get("what", ""))] if m]
        ret = [ln.split("\t") for ln in (dirs[2] / "transactions.tsv").read_text().splitlines()] \
            if (dirs[2] / "transactions.tsv").is_file() else []
        self.r_releases = [r for r in ret if len(r) > 2 and r[1].startswith("release")]
        self.r_finalized = [r for r in ret if len(r) > 2 and r[1] == "finalize"]
        self.r_imported = max([int(m.group(1)) for r in bridge_rows
                               for m in [re.search(r"ImportRoot n=(\d+)", r.get("what", ""))] if m] or [0])

    def tokens(self) -> dict:
        out = {ETH: {"name": "ETH", "decimals": 18}}
        if self.tusd:
            out[self.tusd] = {"name": "TUSD", "decimals": 18}
        return out


# ---- decoding the bridge's public accounts (lez/bridge-wire/src/lib.rs: BridgeState, borsh) -----------------------
def gate(r: lez.Reader) -> dict:
    g = {"now_ms": r.u64(), "mints_until": r.u64(), "burns_until": r.u64()}
    for side in ("mint", "burn"):
        g[side] = {"capacity": r.u128(), "refill": r.u128(), "level": r.u128(), "last_ms": r.u64()}
    return g


def controls(r: lez.Reader):
    r.take(96)
    for _ in range(3):
        r.u128()
        r.u128()


def bridge_state(data: bytes) -> dict:
    """The fields this view shows of a bridge account: its role, and for a configuration or a token its gate."""
    r = lez.Reader(data)
    tag = r.u8()
    if tag == 0:  # Config: Pairing (0) or Ready (1) { config, pending, gate, sunset, roles }
        if r.u8() != 1:
            return {"role": "config", "pairing": True}
        r.take(32 * 5)
        r.u64()
        r.take(20)
        controls(r)
        if r.u8() != 0:
            return {"role": "config", "pending": True}
        g = gate(r)
        return {"role": "config", "gate": g, "sunset": r.flag()}
    if tag == 1:
        return {"role": "root"}
    if tag == 2:  # Nullifier { config_id, token, leaf_count, amount: u128 }
        config = r.take(32).hex()
        token = "0x" + r.take(20).hex()
        return {"role": "claim", "config": config, "token": token, "leaf_count": r.u64(), "amount": r.u128()}
    if tag == 3:
        return {"role": "holder"}
    if tag == 4:  # Burn { config_id, note { r, memo, mac, token, amount: big-endian word, c_out } }
        config = r.take(32).hex()
        r.take(32 + 20 + 16)
        token = "0x" + r.take(20).hex()
        return {"role": "burn", "config": config, "token": token, "amount": int.from_bytes(r.take(32), "big")}
    if tag == 5:  # Token { config_id, chain, vault, attestation, instance, entry, schedules, known_until, controls, gate }
        r.take(32)
        r.u64()
        r.take(20 + 32 + 32)
        token = "0x" + r.take(20).hex()
        r.take(32)
        decimals = r.u8()
        r.u128()
        r.u128()
        r.vec(lambda x: x.u128())
        r.vec(lambda x: x.u128())
        r.vec(lambda x: (x.u64(), x.u64(), x.u64(), x.u64(), x.vec(lambda y: y.u128()), x.vec(lambda y: y.u128()),
                         x.vec(lambda y: y.u128())))
        known = r.u64()
        controls(r)
        return {"role": "token", "token": token, "decimals": decimals, "known_until": known, "gate": gate(r)}
    if tag == 6:
        return {"role": "fees"}
    return {"role": f"unknown {tag}"}


def config_account(bridge: bytes, cid: bytes) -> bytes:
    return lez.ferrata_pda(bridge, "config", cid, domain=BRIDGE_DOMAIN)


def token_account(bridge: bytes, cid: bytes, token: str) -> bytes:
    return lez.ferrata_pda(bridge, "token", cid, bytes.fromhex(token[2:]), domain=BRIDGE_DOMAIN)


# ---- the reader ----------------------------------------------------------------------------------------------------
def fact(value, src="chain", at=None, via="", note=""):
    return {"v": value, "src": src, "at": at if at is not None else (time.time() if src == "chain" else None),
            "via": via, "note": note}


class Live:
    """Reads the chains in three threads (LEZ, Sepolia, the beacon APIs); `snapshot()` is what the page shows."""

    def __init__(self, args, net: Net, index: Index):
        self.a = args
        self.net = net
        self.ix = index
        self.lock = threading.Lock()
        self.cache = Path(args.cache) if args.cache else None
        self.lez = LiveLez(args.lez, self.cache, net)
        self.bridge = lez.b58decode(index.bridge)
        self.cid = bytes.fromhex(index.cid)
        self.tokens = index.tokens()
        self.started = time.time()
        self.refreshes = 0
        self.last_refresh = None
        self.state = {"lez": {}, "sepolia": {}, "beacon": {}, "errors": {}, "done": set()}
        self.accounts = self._load_accounts()  # account (b58) -> decoded role, for the write-once ones
        self.summaries = {}  # block id -> (hash, summary) of decoded blocks
        self.logs_name = "vault-logs.json" if index.which == 1 else f"vault-logs-{index.which}.json"
        self.logs = self._load_logs()
        self.immutables = {}

    # -- small disk caches: write-once bridge accounts, the vault's events up to Sepolia's finalized block --
    def _cfile(self, name):
        return self.cache / "live-testnet041" / name if self.cache else None

    def _load_accounts(self):
        f = self._cfile("accounts.json")
        try:
            return json.loads(f.read_text()) if f and f.is_file() else {}
        except ValueError:
            return {}

    def _load_logs(self):
        f = self._cfile(self.logs_name)
        try:
            d = json.loads(f.read_text()) if f and f.is_file() else None
        except ValueError:
            d = None
        if isinstance(d, dict) and d.get("vault") == self.ix.vault and isinstance(d.get("logs"), list):
            return {"to": int(d["to"]), "logs": d["logs"]}
        return {"to": (self.ix.vault_block or 0) - 1, "logs": []}

    def _save(self, name, obj):
        f = self._cfile(name)
        if f is None:
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".part")
        tmp.write_text(json.dumps(obj))
        tmp.replace(f)

    def put(self, part, key, value):
        with self.lock:
            self.state[part][key] = value

    def fail(self, part, what, err):
        with self.lock:
            self.state["errors"][f"{part}:{what}"] = str(err)[:200]

    def clear_fail(self, part, what):
        with self.lock:
            self.state["errors"].pop(f"{part}:{what}", None)

    def snapshot(self) -> dict:
        with self.lock:
            s = json.loads(json.dumps({k: v for k, v in self.state.items() if k != "done"}, default=str))
            s["done"] = sorted(self.state["done"])
        with self.net.lock:
            s["endpoints"] = json.loads(json.dumps(self.net.seen))
        s["refreshes"], s["last_refresh"], s["started"] = self.refreshes, self.last_refresh, self.started
        return s

    # -- one refresh: the three readers side by side --
    def refresh(self):
        t0 = time.time()
        threads = [threading.Thread(target=self._guard, args=(name, fn), daemon=True)
                   for name, fn in (("lez", self.read_lez), ("sepolia", self.read_sepolia))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        with self.lock:
            if "beacon" not in self.state["done"]:  # read after the light client's slot: not read when LEZ failed
                self.state["errors"]["beacon:read"] = "not read: the light client's slot did not come from LEZ"
                self.state["done"].add("beacon")
        self.refreshes += 1
        self.last_refresh = t0

    def _guard(self, part, fn):
        try:
            fn()
            self.clear_fail(part, "read")
        except (Unavailable, Answer, OSError) as e:
            self.fail(part, "read", e)
        except Exception as e:  # a decoding error is shown, never taken for the chain's answer
            self.fail(part, "read", f"{type(e).__name__}: {e}")
        finally:
            with self.lock:
                self.state["done"].add(part)

    # -- LEZ --
    def read_lez(self):
        url = self.a.lez
        head = self.lez.call("getLastBlockId")
        self.put("lez", "head", fact(head, via=host(url)))
        inst_acct = lez.for_public_pda(lez.b58decode(self.ix.program), VT.tagged(b"instance", bytes.fromhex(self.ix.instance)))
        got = self.lez.call("getAccount", [lez.b58encode(inst_acct)])
        data = VT.account_actor_state(got, self.ix.program)
        if data is None:
            raise Answer(f"the instance account {lez.b58encode(inst_acct)} holds no state of {self.ix.program}")
        st = VT.instance_state(data)
        hdr = lc._beacon(st["store"][1:113])
        c = st["config"]
        slot_time = c["genesis_time"] + hdr["slot"] * c["seconds_per_slot"]
        self.put("lez", "instance", fact({
            "slot": hdr["slot"], "root": "0x" + lc.beacon_root(hdr).hex(), "applied": st["applied"],
            "active": st["active"], "slot_time": slot_time, "account": lez.b58encode(inst_acct)}, via=host(url)))
        # the beacon APIs read as soon as the slot is known, beside the block scan
        bt = threading.Thread(target=self._guard, args=("beacon", lambda: self.read_beacon(hdr["slot"])), daemon=True)
        bt.start()
        try:
            n = self.scan(head, inst_acct)
            if n is not None and n < st["applied"] - 1:
                # an update applied after the head was read is in the account and not yet in the blocks: read on
                head = self.lez.call("getLastBlockId")
                n = self.scan(head, inst_acct)
            self.put("lez", "head", fact(head, via=host(url)))
        finally:
            bt.join()

    def scan(self, head: int, inst_acct: bytes):
        first = self.a.lez_from or self.ix.lez_first
        self.lez.forget_unfinal()
        self.lez.scan(first, head)
        prev, updates, last_update = None, 0, None
        imports, kinds, bridge_accts, finalized_to = [], {}, {}, None
        for bid in range(first, head + 1):
            if bid in self.lez.final_done:
                s = self.summaries[bid]
            else:
                s = self.summary(bid, self.lez.blocks.get(bid) or self.lez._cached(bid))
                if s["final"]:
                    self.lez.final_done.add(bid)
                    self.lez.blocks.pop(bid, None)
            if not s["hash_ok"] or (prev is not None and s["prev"] != prev):
                raise Answer(f"LEZ block {bid}: its hash does not recompute, or it does not link to block {bid - 1}")
            prev = s["hash"]
            if s["final"]:
                finalized_to = bid
            for t in s["txs"]:
                if t["instance"] and t["kind"] == "Finish" and t["outcome"] == "applied":
                    updates += 1
                    last_update = (bid, s["ts"], t["hash"])
                if t["bridge"]:
                    kinds[(t["kind"], t["outcome"])] = kinds.get((t["kind"], t["outcome"]), 0) + 1
                    if t["kind"] == "ImportRoot" and t["outcome"] == "applied" and t.get("config") == self.cid.hex():
                        imports.append((bid, t["leaf_count"], t["hash"]))
                    if t["outcome"] == "applied":
                        for a in t["accounts"]:
                            bridge_accts.setdefault(a, (bid, s["ts"], t["hash"], t["kind"]))
        self.put("lez", "scan", fact({"first": first, "last": head, "finalized_to": finalized_to,
                                      "halvings": len(self.lez.halvings)}, via=host(self.a.lez)))
        self.put("lez", "updates", fact({"applied_in_scan": updates, "last": last_update}, via=host(self.a.lez)))
        self.put("lez", "imports", fact(imports, via=host(self.a.lez)))
        self.put("lez", "kinds", fact({f"{k} {o}": n for (k, o), n in sorted(kinds.items())}, via=host(self.a.lez)))
        self.classify(bridge_accts)
        self.read_gates()
        return updates if first <= self.ix.lez_first else None

    def summary(self, bid: int, raw: bytes) -> dict:
        if raw is None:
            raise Answer(f"LEZ block {bid}: not served")
        b = lez040.decode_block(raw)
        h = b["header"]
        prog = lez.b58decode(self.ix.program)
        inst = lez.for_public_pda(prog, VT.tagged(b"instance", bytes.fromhex(self.ix.instance)))
        txs = []
        for i, tx in enumerate(b["transactions"]):
            actors = tx["public_context"]["actors"]
            root = tx.get("root")
            t = {"hash": tx["hash"].hex(), "outcome": lez040.outcome(b, i), "kind": tx["kind"], "instance": False,
                 "bridge": False, "accounts": []}
            if root and root["to"]["program_account_id"] == prog:
                t["kind"] = VT.wire_message(root["message"])["kind"] if root["message"] else "?"
                t["instance"] = any(a["account_id"] == inst for a in actors)
            mine = [a["account_id"] for a in actors if a["program_account_id"] == self.bridge]
            if (root and root["to"]["program_account_id"] == self.bridge) or mine:
                t["bridge"] = True
                t["accounts"] = [lez.b58encode(a) for a in mine]
                msg = root["message"] if root and root["to"]["program_account_id"] == self.bridge else b""
                if msg:
                    t["kind"] = MSG[msg[0]] if msg[0] < len(MSG) else f"variant {msg[0]}"
                    if t["kind"] == "ImportRoot" and len(msg) >= 81:
                        t["config"] = bytes(msg[1:33]).hex()
                        t["leaf_count"] = int.from_bytes(msg[73:81], "little")
                elif tx["kind"] == "PrivacyPreserving":
                    t["kind"] = "private"
            txs.append(t)
        s = {"hash": h["hash"], "prev": h["prev_block_hash"], "hash_ok": b["hash_ok"], "ts": h["timestamp"] / 1000,
             "final": b["bedrock_status"] == "Finalized", "txs": txs}
        self.summaries[bid] = s
        return s

    def classify(self, seen: dict):
        """Each bridge account an applied transaction touched, by its role: a claim's nullifier record or a burn
        record (each written once, so read once and kept), or the configuration, a token, a root, a holder. One bridge
        program serves every vault: a claim or burn names its configuration, and another's is counted apart."""
        todo = [a for a in seen if a not in self.accounts
                or self.accounts[a]["role"] in ("claim", "burn") and "config" not in self.accounts[a]]
        url = self.a.lez
        for i in range(0, len(todo), 25):
            part = todo[i:i + 25]
            res = self.net.batch(url, [("getAccount", [a]) for a in part])
            for a, got in zip(part, res):
                if isinstance(got, Exception):
                    raise got
                data = VT.account_actor_state(got, self.ix.bridge)
                role = bridge_state(data) if data else {"role": "none"}
                if role["role"] in ("claim", "burn", "root"):
                    self.accounts[a] = role
                elif role["role"] != "none":  # an account with no state yet is read again next time
                    self.accounts[a] = {"role": role["role"]}
        if todo:
            self._save("accounts.json", self.accounts)
        claims, burns, others = [], [], {}
        for a, (bid, ts, txh, kind) in seen.items():
            r = self.accounts.get(a, {})
            if r.get("role") in ("claim", "burn") and r["config"] != self.cid.hex():
                n = others.setdefault(r["config"], {"claim": 0, "burn": 0})
                n[r["role"]] += 1
            elif r.get("role") == "claim":
                claims.append({"block": bid, "ts": ts, "tx": txh, "token": r["token"], "amount": r["amount"],
                               "public": kind == "Claim"})
            elif r.get("role") == "burn":
                burns.append({"block": bid, "ts": ts, "tx": txh, "token": r["token"], "amount": r["amount"],
                              "public": kind == "Burn"})
        key = lambda x: (x["block"], x["tx"])  # noqa: E731
        self.put("lez", "claims", fact(sorted(claims, key=key), via=host(url)))
        self.put("lez", "burns", fact(sorted(burns, key=key), via=host(url)))
        self.put("lez", "others", fact(dict(sorted(others.items())), via=host(url)))

    def read_gates(self):
        url = self.a.lez
        accts = [("config", config_account(self.bridge, self.cid))]
        accts += [(t, token_account(self.bridge, self.cid, t)) for t in self.tokens]
        res = self.net.batch(url, [("getAccount", [lez.b58encode(a)]) for _n, a in accts])
        out = {}
        for (name, a), got in zip(accts, res):
            if isinstance(got, Exception):
                raise got
            data = VT.account_actor_state(got, self.ix.bridge)
            out[name] = bridge_state(data) if data else {"role": "none"}
        self.put("lez", "gates", fact(out, via=host(url)))

    # -- the beacon APIs --
    def read_beacon(self, slot: int):
        answers = []
        for url in self.a.beacon:
            if len([x for x in answers if "root" in x]) >= 2:
                break
            try:
                d = self.net.get(f"{url.rstrip('/')}/eth/v1/beacon/headers/{slot}")["data"]
                answers.append({"via": host(url), "root": d["root"].lower(), "canonical": d.get("canonical", True),
                                "at": time.time()})
            except (Unavailable, Answer, KeyError, TypeError) as e:
                answers.append({"via": host(url), "error": str(e)[:160], "at": time.time()})
        self.put("beacon", "at_slot", fact({"slot": slot, "answers": answers}, via=", ".join(x["via"] for x in answers)))
        for url in self.a.beacon:
            try:
                d = self.net.get(f"{url.rstrip('/')}/eth/v1/beacon/headers/finalized")["data"]
                self.put("beacon", "finalized", fact(int(d["header"]["message"]["slot"]), via=host(url)))
                break
            except (Unavailable, Answer, KeyError, TypeError, ValueError):
                continue

    # -- Sepolia --
    def eth_batch(self, calls):
        """The batch from the first Sepolia endpoint that answers it whole."""
        last = None
        for url in self.a.sepolia_rpc:
            try:
                res = self.net.batch(url, calls)
                return res, url
            except (Unavailable, Answer) as e:
                last = e
        raise Unavailable(f"no Sepolia endpoint answered ({last})")

    def call(self, to, sig, *args):
        return ("eth_call", [{"to": to, "data": "0x" + VT.selector(sig) + "".join(VT.VS.enc_word(a) for a in args)},
                             "latest"])

    def read_sepolia(self):
        v = self.ix.vault
        toks = list(self.tokens)
        calls = [("eth_blockNumber", []), ("eth_getBlockByNumber", ["latest", False]),
                 ("eth_getBlockByNumber", ["finalized", False]),
                 self.call(v, "nextLeafIndex()"), ("eth_getBalance", [v, "latest"]),
                 self.call(v, "depositsFrozenUntil()"), self.call(v, "releasesFrozenUntil()"),
                 self.call(v, "checkpointsFrozenUntil()"), self.call(v, "retired()"),
                 self.call(v, "checkpointCount()"), self.call(v, "finalState()"), self.call(v, "beaconCount()"),
                 self.call(v, "verifier()"), self.call(v, "deltaFloor()"), self.call(v, "turnSeconds()"),
                 self.call(v, "mode()")]
        for t in toks:
            calls += [self.call(v, "escrowed(address)", t), self.call(v, "tokenDepositsFrozenUntil(address)", t),
                      self.call(v, "tokenReleasesFrozenUntil(address)", t)]
        if self.ix.tusd:
            calls += [self.call(self.ix.tusd, "balanceOf(address)", v), self.call(self.ix.tusd, "decimals()")]
        res, url = self.eth_batch(calls)
        bad = [(c[0], c[1][0].get("data", "")[:10] if c[0] == "eth_call" else "", r)
               for c, r in zip(calls, res) if isinstance(r, Exception)]
        if bad:
            raise Answer(f"{host(url)} refused {len(bad)} reads: {bad[0][0]} {bad[0][1]} {bad[0][2]}")
        num = lambda x: int(x, 16)  # noqa: E731
        latest, fin = res[1], res[2]
        now = num(latest["timestamp"])
        base = {"block": num(res[0]), "time": now, "finalized_block": num(fin["number"]) if fin else None,
                "leaves": num(res[3]), "eth_balance": num(res[4]),
                "frozen": {"deposits": num(res[5]), "releases": num(res[6]), "checkpoints": num(res[7])},
                "retired": num(res[8]) != 0, "checkpoint_count": num(res[9]), "final_state": res[10],
                "beacon_count": num(res[11]), "verifier": "0x" + res[12][-40:], "delta_floor": num(res[13]),
                "turn_seconds": num(res[14]), "mode": num(res[15]), "tokens": {}}
        k = 16
        for t in toks:
            base["tokens"][t] = {"escrowed": num(res[k]), "deposits_frozen": num(res[k + 1]),
                                 "releases_frozen": num(res[k + 2])}
            k += 3
        if self.ix.tusd:
            base["tusd_balance"] = num(res[k])
            with self.lock:
                self.tokens[self.ix.tusd]["decimals"] = num(res[k + 1])  # the ERC-20's own decimals()
        self.put("sepolia", "vault", fact(base, via=host(url)))
        # the verifier behind the vault's stop, and the newest checkpoint and beacon
        stop = base["verifier"]
        calls = [self.call(stop, "verifier()"), self.call(stop, "paused()"), self.call(stop, "owner()")]
        if base["checkpoint_count"]:
            calls.append(self.call(v, "checkpoints(uint256)", base["checkpoint_count"] - 1))
        if base["beacon_count"]:
            calls.append(self.call(v, "beacons(uint256)", base["beacon_count"] - 1))
        res, url = self.eth_batch(calls)
        if any(isinstance(r, Exception) for r in res):
            raise Answer(f"{host(url)} refused a read of the verifier or the checkpoints")
        g16 = "0x" + res[0][-40:]
        (sel,), url2 = self.eth_batch([self.call(g16, "SELECTOR()")])
        ver = {"stop": stop, "groth16": g16, "paused": num(res[1]) != 0, "owner": "0x" + res[2][-40:],
               "selector": None if isinstance(sel, Exception) else sel[:10]}
        self.put("sepolia", "verifier", fact(ver, via=host(url)))
        i = 3
        if base["checkpoint_count"]:
            w = VT.abi_words(res[i])
            self.put("sepolia", "checkpoint", fact({
                "index": base["checkpoint_count"] - 1, "new_state": w[1], "burn_count": num(w[3]),
                "imported": num(w[4]), "revoked": num(w[6]) != 0, "finalized_at": num(w[9])}, via=host(url)))
            i += 1
        if base["beacon_count"]:
            w = VT.abi_words(res[i])
            self.put("sepolia", "beacon", fact({"index": base["beacon_count"] - 1, "time": num(w[0])}, via=host(url)))
        self.read_logs(base)

    def read_logs(self, base):
        """The vault's events, from its deployment (the record names its block) to the head; the part up to Sepolia's
        finalized block kept on disk, so a refresh reads only what is new."""
        v, head = self.ix.vault, base["block"]
        fin = base.get("finalized_block") or head
        start = self.logs["to"] + 1
        topics = [list(EVENTS.values())]
        got, frm, step, used = [], start, 5000, set()
        while frm <= head:
            to = min(head, frm + step - 1)
            res, url, errs = None, None, []
            # each endpoint in turn: some public ones have pruned old logs ("pruned history unavailable")
            for u in self.a.sepolia_rpc:
                try:
                    (r,) = self.net.batch(u, [("eth_getLogs", [{"address": v, "fromBlock": hex(frm),
                                                                "toBlock": hex(to), "topics": topics}])])
                except (Unavailable, Answer) as e:
                    errs.append(f"{host(u)}: {str(e)[:80]}")
                    continue
                if isinstance(r, Exception) or not isinstance(r, list):
                    errs.append(f"{host(u)}: {str(r)[:80]}")
                    continue
                res, url = r, u
                break
            if res is None:
                if step <= 500:
                    raise Unavailable("the vault's events: " + "; ".join(errs))
                step //= 2
                continue
            used.add(host(url))
            got += res
            frm = to + 1
        logs = self.logs["logs"] + [lg for lg in got if not lg.get("removed")]
        keep = [lg for lg in logs if int(lg["blockNumber"], 16) <= fin]
        self.logs = {"to": min(fin, head), "logs": keep}
        self._save(self.logs_name, {"vault": v, "to": self.logs["to"], "logs": keep})
        ev = {name: [] for name in EVENTS}
        names = {t: n for n, t in EVENTS.items()}
        for lg in logs:
            n = names.get(lg["topics"][0])
            if n:
                ev[n].append(lg)
        num = lambda x: int(x, 16)  # noqa: E731
        deposits = [{"block": num(lg["blockNumber"]), "tx": lg["transactionHash"], "token": "0x" + lg["topics"][2][-40:],
                     "amount": num(VT.abi_words(lg["data"])[2]), "leaf": num(VT.abi_words(lg["data"])[1])}
                    for lg in ev["Deposit"]]
        releases = [{"block": num(lg["blockNumber"]), "tx": lg["transactionHash"], "token": "0x" + lg["topics"][2][-40:],
                     "amount": num(VT.abi_words(lg["data"])[0])} for lg in ev["Release"]]
        cands = []
        for lg in ev["CandidateSubmitted"]:
            w = VT.abi_words(lg["data"])
            cands.append({"block": num(lg["blockNumber"]), "tx": lg["transactionHash"], "new_state": lg["topics"][1],
                          "burn_count": num(w[1]), "imported": num(w[2]), "delta": num(w[4]), "tip": num(w[5]),
                          "t": num(w[8])})
        finals = [{"block": num(lg["blockNumber"]), "tx": lg["transactionHash"], "index": num(lg["topics"][1]),
                   "new_state": lg["topics"][2]} for lg in ev["CheckpointFinalized"]]
        cancelled = {lg["topics"][1] for lg in ev["CandidateCancelled"]}
        done = {f["new_state"] for f in finals}
        open_c = [c for c in cands if c["new_state"] not in done and c["new_state"] not in cancelled]
        pending = []
        if open_c:
            res, url = self.eth_batch([self.call(v, "candidates(bytes32)", c["new_state"]) for c in open_c])
            for c, r in zip(open_c, res):
                if isinstance(r, Exception):
                    continue
                w = VT.abi_words(r)
                submitted, delta, t = int(w[4], 16), int(w[5], 16), int(w[3], 16)
                if submitted:
                    c.update(submitted=submitted, wait_ends=submitted + delta + (t - 1) * base["turn_seconds"])
                    pending.append(c)
        via = ", ".join(sorted(used)) or "the cache"
        self.put("sepolia", "deposits", fact(deposits, via=via))
        self.put("sepolia", "releases", fact(releases, via=via))
        self.put("sepolia", "finals", fact(finals, via=via))
        self.put("sepolia", "candidates", fact(pending, via=via))
        self.put("sepolia", "logs_to", fact(head, via=via))


# ---- what the view shows: one model, rendered as text or HTML ---------------------------------------------------------
def tokname(model, t):
    return model["tokens"].get(t, {}).get("name", t[:10] + "…")


def per_token(items, tokens) -> dict:
    out = {}
    for x in items:
        d = out.setdefault(x["token"], {"n": 0, "amount": 0})
        d["n"] += 1
        d["amount"] += x["amount"]
    return out


def build(s: dict, ix: Index, tokens: dict, now: float | None = None) -> dict:
    """Everything the page and the text show, with each value's source; `disagree` and `unanswered` are the lists that
    decide the exit status."""
    now = now or time.time()
    lz, sp, bc = s["lez"], s["sepolia"], s["beacon"]
    m = {"now": now, "tokens": tokens, "disagree": [], "unanswered": [], "sections": {}}
    errs = s.get("errors", {})
    for k, e in errs.items():
        m["unanswered"].append(f"{k.split(':')[0]}: {e}")
    ok_lez = "lez" in s["done"] and "lez:read" not in errs

    def rec(v, note=""):
        return {"v": v, "src": "record", "at": None, "via": "", "note": note}

    # 1. the light client
    lc_ = {}
    inst = lz.get("instance")
    if inst:
        i = inst["v"]
        lc_["slot"] = {**inst, "v": i["slot"]}
        lc_["slot_time"] = {**inst, "v": i["slot_time"]}
        lc_["root"] = {**inst, "v": i["root"]}
        lc_["updates"] = {**inst, "v": i["applied"] - 1, "note": "the instance's counter less its Init"}
        if i["slot"] < ix.r_slot:
            m["disagree"].append(f"the light client's finalized slot {i['slot']:,} is older than the record's {ix.r_slot:,}")
        if i["applied"] - 1 < ix.r_updates:
            m["disagree"].append(f"the light client counts {i['applied'] - 1} updates, fewer than the record's "
                                 f"{ix.r_updates}")
    else:
        lc_["slot"] = rec(ix.r_slot, f"e2e/runs/testnet041-1, to {ix.r_until}")
        lc_["updates"] = rec(ix.r_updates, f"e2e/runs/testnet041-1, to {ix.r_until}")
    up = lz.get("updates")
    if up and up["v"]["last"]:
        bid, ts, txh = up["v"]["last"]
        lc_["last_block"] = {**up, "v": {"block": bid, "time": ts, "tx": txh}}
        if inst and up["v"]["applied_in_scan"] != inst["v"]["applied"] - 1 and not s.get("lez_from"):
            m["disagree"].append(f"the blocks read hold {up['v']['applied_in_scan']} applied updates of the instance; "
                                 f"its counter says {inst['v']['applied'] - 1}")
    elif ix.r_update_block:
        lc_["last_block"] = rec({"block": ix.r_update_block, "time": None, "tx": ""}, "e2e/runs/testnet041-1")
    at = bc.get("at_slot")
    if at and inst and at["v"]["slot"] == inst["v"]["slot"]:
        rows, agree = [], 0
        for a in at["v"]["answers"]:
            if "root" in a:
                same = a["root"] == inst["v"]["root"]
                agree += same
                rows.append({"via": a["via"], "root": a["root"], "same": same, "at": a["at"]})
                if not same:
                    m["disagree"].append(f"{a['via']} serves root {a['root'][:18]}… at slot {inst['v']['slot']:,}; the "
                                         f"light client on LEZ holds {inst['v']['root'][:18]}…")
            else:
                rows.append({"via": a["via"], "error": a["error"], "at": a["at"]})
                m["unanswered"].append(f"beacon API {a['via']}: {a['error']}")
        lc_["beacons"] = {"v": rows, "src": "chain", "at": at["at"], "via": at["via"], "note": ""}
        if agree < 2 and not any(not r.get("same", True) for r in rows):
            m["unanswered"].append(f"only {agree} beacon API answered for slot {inst['v']['slot']:,} (2 wanted)")
    if bc.get("finalized"):
        lc_["beacon_finalized"] = bc["finalized"]
    m["sections"]["lc"] = lc_

    # 2. the bridge
    br = {}
    dep = sp.get("deposits")
    vault = sp.get("vault")
    if dep:
        br["deposits"] = dep
        if vault and len(dep["v"]) != vault["v"]["leaves"]:
            m["disagree"].append(f"the vault's events hold {len(dep['v'])} deposits; its nextLeafIndex() says "
                                 f"{vault['v']['leaves']}")
    else:
        br["deposits"] = rec(ix.r_deposits, ix.names[1])
    if vault:
        br["leaves"] = {**vault, "v": vault["v"]["leaves"]}
    imp = lz.get("imports")
    if imp and imp["v"]:
        br["imported"] = {**imp, "v": max(x[1] for x in imp["v"]), "note": f"{len(imp['v'])} ImportRoot transactions"}
    elif not imp:
        br["imported"] = rec(ix.r_imported, ix.names[1])
    partial = bool(s.get("lez_from")) and s["lez_from"] > ix.lez_first  # --lez-from: only part of LEZ was read
    for side, key, r_val in (("claims", "claims", ix.r_claims), ("burns", "burns", ix.r_burns)):
        got = lz.get(key)
        br[side] = got if got else rec(r_val, ix.names[1])
        if got and partial:
            br[side] = {**got, "note": f"only LEZ blocks from {s['lez_from']:,} (--lez-from)"}
    if lz.get("others") and lz["others"]["v"]:
        br["others"] = lz["others"]
    rel = sp.get("releases")
    br["releases"] = rel if rel else rec([r[1] for r in ix.r_releases], ix.back)
    if vault:
        bal = {ETH: vault["v"]["eth_balance"]}
        if "tusd_balance" in vault["v"]:
            bal[ix.tusd] = vault["v"]["tusd_balance"]
        br["balances"] = {**vault, "v": {"balance": bal, "escrowed": {t: x["escrowed"] for t, x in
                                                                       vault["v"]["tokens"].items()}}}
    # what must hold between the two sides' totals, token by token (counts only: nothing links one item to another)
    if dep and lz.get("claims") and br.get("imported", {}).get("src") == "chain" and not partial:
        d_tok, c_tok = per_token(dep["v"], tokens), per_token(lz["claims"]["v"], tokens)
        if len(lz["claims"]["v"]) > br["imported"]["v"]:
            m["disagree"].append(f"{len(lz['claims']['v'])} claims on LEZ, but only {br['imported']['v']} deposits imported")
        for t, c in c_tok.items():
            if c["amount"] > d_tok.get(t, {"amount": 0})["amount"]:
                m["disagree"].append(f"claims of {tokname(m, t)} on LEZ ({c['amount']}) exceed its deposits on Sepolia")
    if rel and lz.get("burns") and not partial:
        b_tok, r_tok = per_token(lz["burns"]["v"], tokens), per_token(rel["v"], tokens)
        for t, r in r_tok.items():
            if r["n"] > b_tok.get(t, {"n": 0})["n"]:
                m["disagree"].append(f"{r['n']} releases of {tokname(m, t)} on Sepolia, but {b_tok.get(t, {'n': 0})['n']} "
                                     "burns on LEZ")
    m["sections"]["bridge"] = br

    # 3. the return leg
    rt = {}
    if sp.get("checkpoint"):
        rt["checkpoint"] = sp["checkpoint"]
        fins = (sp.get("finals") or {}).get("v") or []
        tx = [f for f in fins if f["index"] == sp["checkpoint"]["v"]["index"]]
        rt["checkpoint_tx"] = tx[0]["tx"] if tx else None
    elif vault and vault["v"]["checkpoint_count"] == 0:
        rt["checkpoint"] = {**vault, "v": None}
    else:
        rt["checkpoint"] = rec({"index": len(ix.r_finalized) - 1, "finalized_at": None, "when": ix.r_finalized[-1][0]}
                               if ix.r_finalized else None, ix.back)
    if sp.get("candidates") is not None:
        rt["candidates"] = sp["candidates"]
    if sp.get("beacon"):
        rt["beacon"] = sp["beacon"]
    if vault:
        rt["rule"] = {**vault, "v": {"mode": vault["v"]["mode"], "delta_floor": vault["v"]["delta_floor"],
                                     "turn_seconds": vault["v"]["turn_seconds"], "time": vault["v"]["time"]}}
    m["sections"]["return"] = rt

    # 4. state: freezes, the verifier
    stt = {}
    if vault:
        vv, t_now = vault["v"], vault["v"]["time"]
        frozen = [f"the vault's {k}, until {utc(u)}" for k, u in vv["frozen"].items() if u > t_now]
        for t, x in vv["tokens"].items():
            for k in ("deposits_frozen", "releases_frozen"):
                if x[k] > t_now:
                    frozen.append(f"the vault's {tokname(m, t)} {k.split('_')[0]}, until {utc(x[k])}")
        if vv["retired"]:
            frozen.append("the vault is retired")
        stt["vault_frozen"] = {**vault, "v": frozen}
    gates = lz.get("gates")
    if gates:
        frozen, unregistered, now_ms = [], [], now * 1000
        for name, g in gates["v"].items():
            label = "the whole configuration" if name == "config" else tokname(m, name)
            if name != "config" and g.get("role") == "none":
                unregistered.append(label)
                if any(c["token"] == name for c in (lz.get("claims") or {}).get("v", [])):
                    m["disagree"].append(f"claims of {label} on LEZ, but its account there holds nothing")
                continue
            if "gate" not in g:
                frozen.append(f"{label}: its gate could not be read ({g.get('role')})")
                continue
            for k in ("mints", "burns"):
                if g["gate"][f"{k}_until"] > now_ms:
                    frozen.append(f"{k} of {label}, until {utc(g['gate'][f'{k}_until'] / 1000)}")
            if g.get("sunset"):
                frozen.append("the configuration is sunset")
        stt["lez_frozen"] = {**gates, "v": frozen}
        if unregistered:
            stt["unregistered"] = {**gates, "v": unregistered}
    ver = sp.get("verifier")
    if ver:
        stt["verifier"] = ver
        if ix.groth16 and ver["v"]["groth16"] != ix.groth16:
            m["disagree"].append(f"the vault's verifier is {ver['v']['groth16']}; the record deployed {ix.groth16}")
        if ix.stop and ver["v"]["stop"] != ix.stop:
            m["disagree"].append(f"the vault's emergency stop is {ver['v']['stop']}; the record deployed {ix.stop}")
    m["sections"]["state"] = stt
    m["complete"] = {"lez", "sepolia", "beacon"} <= set(s["done"])
    m["ok_lez"] = ok_lez
    m["endpoints"] = s.get("endpoints", {})
    m["kinds"] = (lz.get("kinds") or {}).get("v", {})
    m["scan"] = (lz.get("scan") or {}).get("v")
    m["head"] = lz.get("head")
    m["last_refresh"] = s.get("last_refresh")
    return m


def has_the_fix(state: dict, ix: Index) -> bool:
    """Whether the vault's verifier is RISC Zero 3.2.0's: as Sepolia says, or, until it answers, as the vault was deployed."""
    return state["verifier"]["v"]["selector"] == GROTH16_320 if "verifier" in state else ix.which == 2


def verifier_name(v: dict) -> str:
    if v["selector"] == GROTH16_310:
        return "RISC Zero's Groth16 verifier 3.1.0"
    if v["selector"] == GROTH16_320:
        return "RISC Zero's Groth16 verifier 3.2.0"
    return f"a Groth16 verifier with selector {v['selector']} (not 3.1.0's {GROTH16_310})"


STALE = 150.0  # seconds: a value older than two refreshes says it was not read again


def stale(f: dict, now: float | None = None) -> bool:
    return bool(f.get("at")) and (now or time.time()) - f["at"] > STALE


def src_text(f: dict) -> str:
    if f.get("src") == "record":
        return f"from the record ({f['note']})" if f.get("note") else "from the record"
    if not f.get("at"):
        return ""
    return (f"read {utc(f['at'])} from {f['via']}" + (f", {f['note']}" if f.get("note") else "")
            + (", not read again since" if stale(f) else ""))


def others_text(others: dict) -> str:
    """The claims and burns of the bridge program's other configurations, one vault each: {configuration: {role: number}}."""
    def n(k, word):
        return f"{k} {word}" + ("" if k == 1 else "s")
    return "; ".join(f"configuration 0x{c[:8]}…: {n(x['claim'], 'claim')}, {n(x['burn'], 'burn')}" for c, x in others.items())


def amounts(model, items) -> str:
    pt = per_token(items, model["tokens"])
    if not pt:
        return "none"
    return "; ".join(f"{d['n']} of {tokname(model, t)}, {units(d['amount'], model['tokens'].get(t, {}).get('decimals', 18))} "
                     f"{tokname(model, t)}" for t, d in sorted(pt.items(), key=lambda kv: tokname(model, kv[0])))


def vault_title(ix: Index) -> str:
    return f"{'the second' if ix.which == 2 else 'the first'} vault ({ix.vault[:6]}…{ix.vault[-4:]})"


def render_text(m: dict, ix: Index) -> str:
    out = [f"Ferrata on the public LEZ testnet (v0.4.1), {vault_title(ix)}, read {utc(m['now'])}. Nothing was sent.", ""]
    L, B, R, S = (m["sections"][k] for k in ("lc", "bridge", "return", "state"))
    out.append("1. The light client (RFP-021)")
    if "slot" in L:
        f = L["slot"]
        age = f" ({span(m['now'] - L['slot_time']['v'])} old)" if "slot_time" in L else ""
        out.append(f"   newest finalized Sepolia slot it holds on LEZ: {f['v']:,}{age}  [{src_text(f)}]")
    if "root" in L:
        out.append(f"   its block root: {L['root']['v']}")
    for b in (L.get("beacons") or {}).get("v", []):
        out.append(f"   {b['via']}: " + (f"root at that slot {b['root']}: {'the same' if b['same'] else 'DIFFERENT'}"
                                         if "root" in b else f"no answer ({b['error']})"))
    if "beacon_finalized" in L:
        f = L["beacon_finalized"]
        out.append(f"   Sepolia's newest finalized slot now: {f['v']:,}  [{src_text(f)}]")
    if "updates" in L:
        out.append(f"   updates applied: {L['updates']['v']:,}  [{src_text(L['updates'])}]")
    if "last_block" in L:
        f = L["last_block"]
        when = f", {utc(f['v']['time'])}" if f["v"].get("time") else ""
        out.append(f"   the last one in LEZ block {f['v']['block']:,}{when}  [{src_text(f)}]")
    out.append("")
    out.append("2. The bridge (RFP-022). Deposits and claims are counted apart, and so are burns and releases: nothing")
    out.append("   public links one to the other. That is what the design is for.")
    for key, label in (("deposits", "deposits on Sepolia"), ("claims", "claims on LEZ"), ("burns", "burns on LEZ"),
                       ("releases", "releases on Sepolia")):
        f = B[key]
        if f["src"] == "chain":
            val = amounts(m, f["v"])
        elif isinstance(f["v"], list):
            val = f"{len(f['v'])}" + (f" ({', '.join(f['v'])})" if f["v"] else "")
        else:
            val = str(f["v"])
        out.append(f"   {label}: {val}  [{src_text(f)}]")
    if "imported" in B:
        out.append(f"   deposits imported on LEZ (the newest ImportRoot's leaf count): {B['imported']['v']}  "
                   f"[{src_text(B['imported'])}]")
    if "others" in B:
        out.append(f"   another vault's, on the same bridge program and not counted above: {others_text(B['others']['v'])}  "
                   f"[{src_text(B['others'])}]")
    if "balances" in B:
        f = B["balances"]
        out.append("   the vault holds: " + "; ".join(
            f"{units(v, m['tokens'].get(t, {}).get('decimals', 18))} {tokname(m, t)}" for t, v in f["v"]["balance"].items())
            + f"  [{src_text(f)}]")
    out.append("")
    out.append("3. The return leg (rule A)")
    f = R.get("checkpoint")
    if f and f["v"] and f["src"] == "chain":
        out.append(f"   newest finalised checkpoint: #{f['v']['index']}, finalised {utc(f['v']['finalized_at'])}, "
                   f"{f['v']['burn_count']} burns, {f['v']['imported']} deposits imported  [{src_text(f)}]")
    elif f and f["v"] and f["src"] == "record":
        out.append(f"   newest finalised checkpoint: #{f['v']['index']} ({f['v']['when']})  [{src_text(f)}]")
    elif f:
        out.append(f"   no checkpoint finalised yet  [{src_text(f)}]")
    c = R.get("candidates")
    if c is not None:
        if not c["v"]:
            out.append(f"   no candidate waiting  [{src_text(c)}]")
        for x in c["v"]:
            left = x["wait_ends"] - m["now"]
            out.append(f"   candidate {x['new_state'][:18]}… submitted {utc(x['submitted'])}: its wait ends "
                       f"{utc(x['wait_ends'])} ({'in ' + span(left) if left > 0 else 'over'})")
    out.append("")
    out.append("4. State")
    for key, label in (("vault_frozen", "frozen on the vault"), ("lez_frozen", "frozen on LEZ")):
        if key in S:
            out.append(f"   {label}: {'; '.join(S[key]['v']) or 'nothing'}  [{src_text(S[key])}]")
    if "verifier" in S:
        v = S["verifier"]["v"]
        out.append(f"   the vault's verifier: {verifier_name(v)} at {v['groth16']}, behind an emergency stop "
                   f"({'tripped' if v['paused'] else 'not tripped'}, {'no owner' if int(v['owner'], 16) == 0 else 'owner ' + v['owner']})")
    if "unregistered" in S:
        out.append(f"   not registered on LEZ, so not bridged: {', '.join(S['unregistered']['v'])}  [{src_text(S['unregistered'])}]")
    fixed = has_the_fix(S, ix)
    out.append("   RISC Zero's advisory of 15 December 2026: verifier 3.1.0 accepts forged receipts"
               + (", 3.2.0 has the fix; LEZ v0.4.1 itself still uses 3.1.0" if fixed else "") + f"; {ADVISORY_DOC}")
    out.append("")
    for e in m["unanswered"]:
        out.append(f"NOT ANSWERED: {e}")
    for d in m["disagree"]:
        out.append(f"DISAGREES: {d}")
    if not m["disagree"] and not m["unanswered"]:
        out.append("Everything read agrees.")
    reqs = ", ".join(f"{h} {e['requests']}" for h, e in sorted(m["endpoints"].items()))
    out.append(f"requests: {reqs}")
    out.append(LEZ_EXPLORER_NOTE)
    return "\n".join(out) + "\n"


# ---- HTML -------------------------------------------------------------------------------------------------------------
E = html.escape


def a_ext(url: str, text: str) -> str:
    return f'<a href="{E(url)}" rel="noopener noreferrer" data-k="{E(url)}">{E(text)}</a>'


def tx_link(h: str) -> str:
    return a_ext(f"{ETHERSCAN}/tx/{h}", h[:10] + "…" + h[-4:])


def src_html(f: dict) -> str:
    if not f:
        return ""
    if f.get("src") == "record":
        return f'<span class="src rec">from the record{": " + E(f["note"]) if f.get("note") else ""}</span>'
    if not f.get("at"):
        return ""
    old = '<strong class="badt">: not read again since</strong>' if stale(f) else ""
    note = f", {E(f['note'])}" if f.get("note") else ""
    return (f'<span class="src">read <time datetime="{E(utc(f["at"]))}">{E(utc(f["at"])[11:])}</time> from '
            f'{E(f["via"])}{note}{old}</span>')


def row(label: str, value_html: str, f: dict | None) -> str:
    return f"<tr><th scope=\"row\">{E(label)}</th><td>{value_html}</td><td>{src_html(f) if f else ''}</td></tr>"


def table(caption: str, rows: list) -> str:
    return (f'<div class="tw" tabindex="0" role="region" aria-label="{E(caption)}" data-k="{E(caption)}"><table>'
            f'<caption>{E(caption)}</caption>'
            "<thead><tr><th scope=\"col\">What</th><th scope=\"col\">Now</th><th scope=\"col\">Source</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>")


def items_list(m, items, chain, limit=12) -> str:
    if not items:
        return "<p>None.</p>"
    lis = []
    for x in sorted(items, key=lambda x: (-x["block"], x["tx"]))[:limit]:
        name = tokname(m, x["token"])
        amt = units(x["amount"], m["tokens"].get(x["token"], {}).get("decimals", 18))
        where = tx_link(x["tx"]) if chain == "sepolia" else f'<code>{E(x["tx"][:10])}…</code>'
        extra = " (public)" if x.get("public") else (" (private)" if chain == "lez" else "")
        lis.append(f"<li>{E(amt)} {E(name)}{E(extra)}: block {x['block']:,}, {where}</li>")
    more = f"<p>and {len(items) - limit} older.</p>" if len(items) > limit else ""
    return f"<ul class=\"items\">{''.join(lis)}</ul>{more}"


def side_html(m, title, f, chain) -> str:
    if f["src"] == "chain":
        return (f"<h4>{E(title)}: {len(f['v'])}</h4><p class=\"sum\">{E(amounts(m, f['v']))}</p>"
                f"<p>{src_html(f)}</p>{items_list(m, f['v'], chain)}")
    val = f["v"] if isinstance(f["v"], int) else len(f["v"])
    return f"<h4>{E(title)}: {val}</h4><p>{src_html(f)}</p>"


def render_fragment(m: dict, ix: Index) -> str:
    L, B, R, S = (m["sections"][k] for k in ("lc", "bridge", "return", "state"))
    now = m["now"]
    if m["disagree"]:
        status = f'<p class="bad" role="alert"><strong>Something read disagrees:</strong> {E("; ".join(m["disagree"]))}</p>'
    elif not m["complete"]:
        status = '<p class="wait">Reading the chains: values marked "from the record" are replaced as they arrive.</p>'
    elif m["unanswered"]:
        status = '<p class="warn">Everything read agrees, but not every endpoint answered (below).</p>'
    else:
        status = '<p class="good">Everything read agrees.</p>'
    unans = "".join(f"<li>{E(u)}</li>" for u in m["unanswered"])
    out = [f'<div id="frag" data-complete="{1 if m["complete"] else 0}">',
           f'<p class="meta">Page made {E(utc(now))}. '
           + (f'Last read of the chains began {E(utc(m["last_refresh"]))}; the next begins within 60 s.'
              if m.get("last_refresh") else "The first read of the chains is running.") + "</p>", status]
    if unans:
        out.append(f'<div class="warn"><p>Did not answer:</p><ul>{unans}</ul></div>')

    # 1
    rows = []
    if "slot" in L:
        f = L["slot"]
        age = f" ({span(now - L['slot_time']['v'])} old: {utc(L['slot_time']['v'])})" if "slot_time" in L else ""
        rows.append(row("Newest finalized Sepolia slot it holds", f"<strong>{f['v']:,}</strong>{E(age)}", f))
    if "root" in L:
        rows.append(row("Its block root", f"<code class=\"h\">{E(L['root']['v'])}</code>", L["root"]))
    for b in (L.get("beacons") or {}).get("v", []):
        if "root" in b:
            verdict = "<strong>the same root</strong>" if b["same"] else '<strong class="badt">a different root</strong>'
            rows.append(row(f"The same slot at {b['via']}", verdict, {"src": "chain", "at": b["at"], "via": b["via"]}))
        else:
            rows.append(row(f"The same slot at {b['via']}", f"no answer: {E(b['error'])}", None))
    if "beacon_finalized" in L:
        f = L["beacon_finalized"]
        behind = f" ({(f['v'] - L['slot']['v']) // 32:,} epochs ahead of LEZ's)" if "slot" in L and \
            L["slot"]["src"] == "chain" else ""
        rows.append(row("Sepolia's newest finalized slot now", f"{f['v']:,}{E(behind)}", f))
    if "updates" in L:
        rows.append(row("Updates applied", f"<strong>{L['updates']['v']:,}</strong>", L["updates"]))
    if "last_block" in L:
        f = L["last_block"]
        when = f", {utc(f['v']['time'])} ({span(now - f['v']['time'])} ago)" if f["v"].get("time") else ""
        rows.append(row("The last one, in LEZ block", f"{f['v']['block']:,}{E(when)}", f))
    out.append('<section aria-labelledby="h-lc"><h2 id="h-lc">1. The light client</h2>'
               f"<p>Program <code>{E(ix.program)}</code>, instance <code>{E(ix.instance[:16])}…</code>. "
               "It checks Sepolia's sync-committee signatures on LEZ and keeps each finalized header it accepts.</p>"
               + table("The light client on LEZ", rows) + "</section>")

    # 2
    bal = ""
    if "balances" in B:
        f = B["balances"]
        bal = "<p>The vault holds " + E("; ".join(
            f"{units(v, m['tokens'].get(t, {}).get('decimals', 18))} {tokname(m, t)}" for t, v in f["v"]["balance"].items())
        ) + f" ({a_ext(f'{ETHERSCAN}/address/{ix.vault}', 'the vault on Etherscan')}). {src_html(f)}</p>"
    imp = ""
    if "imported" in B:
        f = B["imported"]
        imp = (f"<p>Deposits imported on LEZ: <strong>{f['v']}</strong> (the leaf count of the newest "
               f"<code>ImportRoot</code>). {src_html(f)}</p>")
        if "leaves" in B:
            imp += f"<p>Deposits the vault counts (<code>nextLeafIndex</code>): {B['leaves']['v']}. {src_html(B['leaves'])}</p>"
    oth = ""
    if "others" in B:
        oth = (f"<p>Another vault's, on the same bridge program and not counted here: {E(others_text(B['others']['v']))}. "
               f"{src_html(B['others'])}</p>")
    out.append('<section aria-labelledby="h-br"><h2 id="h-br">2. The bridge</h2>'
               '<p class="design">Deposits and claims are listed apart, and so are burns and releases. Nothing public '
               "links a deposit to its claim, or a burn to its release: that is what the design is for. Only the "
               "totals, token by token, can be compared.</p>" + bal +
               '<div class="cols"><div class="col"><h3>Into LEZ</h3>'
               + side_html(m, "Deposits on Sepolia", B["deposits"], "sepolia") + imp
               + side_html(m, "Claims on LEZ", B["claims"], "lez")
               + '</div><div class="col"><h3>Back to Ethereum</h3>'
               + side_html(m, "Burns on LEZ", B["burns"], "lez")
               + side_html(m, "Releases on Sepolia", B["releases"], "sepolia") + "</div></div>" + oth + "</section>")

    # 3
    rows = []
    f = R.get("checkpoint")
    if f and f["v"] and f["src"] == "chain":
        v = f["v"]
        link = f" ({tx_link(R['checkpoint_tx'])})" if R.get("checkpoint_tx") else ""
        rows.append(row("Newest finalised checkpoint", f"#{v['index']}, finalised {E(utc(v['finalized_at']))}: "
                        f"{v['burn_count']} burns, {v['imported']} deposits imported{link}", f))
    elif f and f["v"] and f["src"] == "record":
        rows.append(row("Newest finalised checkpoint", f"#{f['v']['index']} ({E(str(f['v']['when']))})", f))
    elif f:
        rows.append(row("Newest finalised checkpoint", "none yet", f))
    c = R.get("candidates")
    if c is not None:
        if not c["v"]:
            rows.append(row("Candidate", "none waiting", c))
        for x in c["v"]:
            left = x["wait_ends"] - now
            rows.append(row("Candidate", f"submitted {E(utc(x['submitted']))} ({tx_link(x['tx'])}), {x['burn_count']} "
                            f"burns: its wait ends <strong>{E(utc(x['wait_ends']))}</strong> "
                            f"({E('in ' + span(left) if left > 0 else 'over: a beacon, then the finalisation')})", c))
    if R.get("beacon"):
        rows.append(row("Newest beacon", f"#{R['beacon']['v']['index']}, {E(utc(R['beacon']['v']['time']))}", R["beacon"]))
    if R.get("rule"):
        v = R["rule"]["v"]
        rule = "A" if v["mode"] == 0 else "B"
        wait = v["delta_floor"] + 2 * v["turn_seconds"]
        rows.append(row("Rule", f"({rule}): a candidate waits deltaFloor {v['delta_floor']:,} s + (t − 1) × "
                        f"{v['turn_seconds']:,} s; with t = 3, {wait:,} s ({E(span(wait))})", R["rule"]))
    out.append('<section aria-labelledby="h-rt"><h2 id="h-rt">3. The return leg</h2>' + table("Checkpoints on the vault",
                                                                                             rows) + "</section>")

    # 4
    rows = []
    for key, label in (("vault_frozen", "Frozen on the vault"), ("lez_frozen", "Frozen on LEZ (the bridge's gates)")):
        if key in S:
            v = S[key]["v"]
            rows.append(row(label, "<strong>nothing</strong>" if not v else '<strong class="badt">' + E("; ".join(v))
                            + "</strong>", S[key]))
    if "verifier" in S:
        v = S["verifier"]["v"]
        rows.append(row("The vault's verifier", E(f"{verifier_name(v)} at ") + a_ext(f"{ETHERSCAN}/address/{v['groth16']}",
                        v["groth16"][:10] + "…") + E(f", behind an emergency stop: {'tripped' if v['paused'] else 'not tripped'}"
                        f", {'no owner' if int(v['owner'], 16) == 0 else 'owner ' + v['owner']}"), S["verifier"]))
    if "unregistered" in S:
        rows.append(row("Not registered on LEZ, so not bridged", E(", ".join(S["unregistered"]["v"])), S["unregistered"]))
    fixed = has_the_fix(S, ix)
    rows.append(row("RISC Zero's advisory of 15 December 2026", "In RISC Zero 3.1.0 and earlier a prover can forge "
                    "receipts; " + ("this vault checks proofs with 3.2.0, which has the fix, but LEZ v0.4.1 still checks "
                                    "private transactions with 3.1.0. " if fixed else
                                    "the vault checks proofs with 3.1.0, and LEZ v0.4.1 checks private transactions with it. ")
                    +
                    f"What it means here: <code>{E(ADVISORY_DOC)}</code>; the advisory: "
                    + a_ext(ADVISORY, "GHSA-2hwm-f3w3-mqh4") + ".", None))
    out.append('<section aria-labelledby="h-st"><h2 id="h-st">4. State</h2>' + table("Freezes and the verifier", rows)
               + "</section>")

    # endpoints
    lis = []
    for h, e in sorted(m["endpoints"].items()):
        st = (f"answered {utc(e['ok'])[11:]}" if e["ok"] else "never answered") + \
            (f"; failed {utc(e['fail'])[11:]}: {e['error']}" if e["fail"] and (not e["ok"] or e["fail"] > e["ok"]) else "")
        n = e["requests"]
        lis.append(f"<li><code>{E(h)}</code>: {n} request{'' if n == 1 else 's'}, {E(st)}</li>")
    scan = m.get("scan")
    scan_p = (f"<p>LEZ blocks read: {scan['first']:,} to {scan['last']:,} (each hash recomputed and linked); Finalized "
              f"up to {scan['finalized_to']:,}.</p>") if scan and scan.get("finalized_to") else ""
    out.append('<section aria-labelledby="h-ep"><h2 id="h-ep">Where it was read</h2>' + scan_p
               + f"<ul>{''.join(lis)}</ul><p>At most 2 requests a second to each host. Nothing was signed or sent.</p>"
               f"<p>{E(LEZ_EXPLORER_NOTE)}</p></section></div>")
    return "\n".join(out)


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Ferrata on the public LEZ testnet, live</title>
<link rel="stylesheet" href="/app.css">
<script src="/app.js" defer></script>
</head>
<body>
<a class="skip" href="#live">Skip to the facts</a>
<header>
<h1>Ferrata on the public LEZ testnet (v0.4.1), live</h1>
<p>Read by this program on this computer from public endpoints: LEZ's testnet (<code>testnet.lez.logos.co</code>),
Sepolia and two Sepolia beacon APIs. It needs no key and sends nothing. Ferrata is a prototype, not audited.</p>
</header>
<main id="live" tabindex="-1" aria-live="off">
__FRAGMENT__
</main>
<footer><p><code>scripts/live-testnet041.py</code>. Each number says where it comes from: read from a chain, with the time
and the endpoint, or "from the record" (<code>e2e/runs/testnet041-*</code>) until a chain answers.</p></footer>
<noscript><p>Without JavaScript this page does not refresh itself: reload it.</p></noscript>
</body>
</html>
"""

CSS = """
:root { color-scheme: light dark; --bg: #ffffff; --fg: #1b1f24; --mute: #57606a; --line: #d0d7de; --card: #f6f8fa;
  --good: #1a7f37; --bad: #cf222e; --warn: #9a6700; --link: #0550ae; --focus: #0969da; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #0d1117; --fg: #e6edf3; --mute: #9da7b3; --line: #30363d; --card: #161b22; --good: #3fb950;
    --bad: #ff7b72; --warn: #d29922; --link: #79c0ff; --focus: #58a6ff; } }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 72rem; padding: 1rem; background: var(--bg); color: var(--fg);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
h1 { font-size: 1.5rem; margin: .5rem 0; } h2 { font-size: 1.2rem; margin: 1.5rem 0 .5rem; }
h3 { font-size: 1.05rem; margin: .5rem 0; } h4 { font-size: 1rem; margin: .75rem 0 .25rem; }
a { color: var(--link); } a:focus-visible, .tw:focus-visible, main:focus-visible { outline: 3px solid var(--focus);
  outline-offset: 2px; }
code { font: .9em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; overflow-wrap: anywhere; }
.skip { position: absolute; left: -999px; } .skip:focus { position: static; display: inline-block; padding: .25rem; }
.meta, .src, footer { color: var(--mute); font-size: .875rem; }
.src.rec { color: var(--warn); font-style: italic; }
.tw { overflow-x: auto; border: 1px solid var(--line); border-radius: 6px; }
table { border-collapse: collapse; width: 100%; } caption { text-align: left; padding: .5rem; font-weight: 600; }
th, td { text-align: left; vertical-align: top; padding: .4rem .5rem; border-top: 1px solid var(--line); }
thead th { font-size: .875rem; color: var(--mute); } tbody th { font-weight: 500; width: 30%; }
td:last-child { width: 25%; }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
.col { background: var(--card); border: 1px solid var(--line); border-radius: 6px; padding: .5rem 1rem; min-width: 0; }
.items { padding-left: 1.2rem; margin: .25rem 0; } .items li { overflow-wrap: anywhere; }
.design { border-left: 4px solid var(--link); padding-left: .75rem; }
.good { color: var(--good); font-weight: 600; } .bad, .badt { color: var(--bad); } .warn, .wait { color: var(--warn); }
@media (max-width: 760px) {
  body { padding: .5rem; } .cols { grid-template-columns: 1fr; }
  table, thead, tbody, tr, th, td, caption { display: block; width: 100% !important; }
  thead { position: absolute; left: -999px; } tbody th { border-top: 1px solid var(--line); padding-bottom: 0; }
  td { border-top: 0; padding-top: .1rem; } }
"""

JS = """'use strict';
(function () {
  var main = document.getElementById('live');
  var last = null;
  function complete() { var f = document.getElementById('frag'); return f && f.getAttribute('data-complete') === '1'; }
  function later() { setTimeout(tick, complete() ? 30000 : 3000); }
  function tick() {
    fetch('/fragment', { cache: 'no-store', credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) { throw new Error('HTTP ' + r.status); }
      return r.text();
    }).then(function (text) {
      if (text !== last) {
        var active = document.activeElement;
        var keep = active && main.contains(active) && active.getAttribute('data-k');
        var y = window.scrollY;
        var doc = new DOMParser().parseFromString(text, 'text/html');
        main.replaceChildren.apply(main, Array.prototype.slice.call(doc.body.childNodes));
        last = text;
        if (keep) {
          var all = main.querySelectorAll('[data-k]');
          for (var i = 0; i < all.length; i++) { if (all[i].getAttribute('data-k') === keep) { all[i].focus(); break; } }
        }
        window.scrollTo(0, y);
      }
    }).catch(function (e) {
      var p = document.getElementById('frag');
      if (p) { p.insertAdjacentHTML('afterbegin', '<p class="bad">This page\\'s own server did not answer.</p>'); }
    }).then(later);
  }
  later();
})();
"""

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


# ---- the server -----------------------------------------------------------------------------------------------------
class View:
    """The model, built from the reader's newest snapshot when asked."""

    def __init__(self, live: Live, ix: Index):
        self.live, self.ix = live, ix

    def model(self):
        s = self.live.snapshot()
        s["lez_from"] = self.live.a.lez_from
        return build(s, self.ix, self.live.tokens)


def make_handler(view: View, port_box: list):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "ferrata-live"
        sys_version = ""

        def log_message(self, fmt, *args):  # quiet: the console shows the address only
            pass

        def _send(self, code, body: bytes, ctype="text/plain; charset=utf-8", extra=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _host_ok(self):
            port = port_box[0]
            return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self):
            if not self._host_ok():
                return self._send(421, b"unknown Host\n")
            path = self.path
            if path == "/":
                m = view.model()
                body = PAGE.replace("__FRAGMENT__", render_fragment(m, view.ix)).encode()
                return self._send(200, body, "text/html; charset=utf-8")
            if path == "/fragment":
                return self._send(200, render_fragment(view.model(), view.ix).encode(), "text/html; charset=utf-8")
            if path == "/app.css":
                return self._send(200, CSS.encode(), "text/css; charset=utf-8")
            if path == "/app.js":
                return self._send(200, JS.encode(), "text/javascript; charset=utf-8")
            if path == "/facts.json":
                m = view.model()
                return self._send(200, json.dumps(m, default=str, indent=1).encode(), "application/json")
            return self._send(404, b"not found\n")

        def _refuse(self):
            self._send(405, b"only GET\n", extra=(("Allow", "GET"),))

        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = do_CONNECT = do_TRACE = _refuse

    return Handler


def serve(view: View, port: int):
    box = [port]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), make_handler(view, box))
    srv.daemon_threads = True
    box[0] = srv.server_address[1]
    return srv, box[0]


def refresher(live: Live, stop: threading.Event):
    while not stop.is_set():
        t0 = time.monotonic()
        live.refresh()
        stop.wait(max(5.0, REFRESH - (time.monotonic() - t0)))


def main(argv=None) -> int:
    ep = json.loads((ROOT / "scripts/pubnet-endpoints.json").read_text())["sepolia"]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--text", action="store_true", help="print the facts once and exit (0 agree, 1 disagree, 2 an "
                    "endpoint did not answer)")
    ap.add_argument("--vault", type=int, choices=sorted(VAULTS), default=1, help="which of our two vaults: 1 (default; "
                    "RISC Zero's verifier 3.1.0) or 2 (3.2.0, deployed on 24 December 2026)")
    ap.add_argument("--port", type=int, default=0, help="the local port (default: a free one)")
    ap.add_argument("--open", action="store_true", help="open the page in the default browser")
    ap.add_argument("--lez", default=VT.LEZ_URL, help=f"the LEZ testnet's JSON-RPC (default {VT.LEZ_URL})")
    ap.add_argument("--sepolia-rpc", action="append", default=[], metavar="URL",
                    help="a Sepolia JSON-RPC, tried in order (default: scripts/pubnet-endpoints.json's first three)")
    ap.add_argument("--beacon", action="append", default=[], metavar="URL",
                    help="a Sepolia beacon API (default: scripts/pubnet-endpoints.json's three)")
    ap.add_argument("--rate", type=float, default=2.0, help="requests a second to each host (default 2, at most 2)")
    ap.add_argument("--cache", default=str(ROOT / ".scratch/verify-testnet041"),
                    help="Finalized LEZ blocks and the vault's final events, on disk (shared with verify-testnet041.py)")
    ap.add_argument("--lez-from", type=int, help="the first LEZ block to read (default: the records' first, 22,180)")
    ap.add_argument("--timeout", type=float, default=20.0, help="seconds to wait for one answer (default 20)")
    a = ap.parse_args(argv)
    a.rate = min(a.rate, 2.0)
    a.sepolia_rpc = a.sepolia_rpc or ep["rpc"][:3]
    a.beacon = a.beacon or ep["beacon"][:3]
    VT.PACE = LockedPacer(a.rate)
    ix = Index(records=VAULTS[a.vault])
    live = Live(a, Net(timeout=a.timeout), ix)
    view = View(live, ix)
    if a.text:
        live.refresh()
        m = view.model()
        sys.stdout.write(render_text(m, ix))
        return 1 if m["disagree"] else (2 if m["unanswered"] else 0)
    srv, port = serve(view, a.port)
    url = f"http://127.0.0.1:{port}/"
    print(f"Ferrata on the public LEZ testnet, live: {url}  (Ctrl-C stops it)", flush=True)
    stop = threading.Event()
    threading.Thread(target=refresher, args=(live, stop), daemon=True).start()
    if a.open:
        webbrowser.open(url)
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
