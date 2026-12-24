#!/usr/bin/env python3
"""Re-check Ferrata's run on the PUBLIC LEZ testnet (LEZ v0.4.1) from public endpoints only: no keys, no account,
nothing signed or sent. Python 3.11+ standard library only.

    python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 [e2e/runs/testnet041-bridge-1] [options]

Every fact is read again from the chains, not taken from the record:
- the LEZ testnet's JSON-RPC (https://testnet.lez.logos.co): its blocks (each hash recomputed, each one linked to the
  one before), transactions, receipts and accounts, read paced at about 2 requests a second, block ranges halved on
  the 10 MiB response cap ("-32008 Response is too big") and grown back after clean calls, and cached on disk;
- two or more Sepolia JSON-RPCs (each fact read from two that agree): code, immutables, storage, receipts, logs, and
  the RISC Zero verifier through eth_call;
- three beacon APIs run by three operators: the chain's configuration, the checkpoint, every finalized root;
- the Logos Blockchain explorer: each LEZ block of the run inscribed, byte for byte, in the zone's channel on L1.

Each check prints PASS, FAIL, PENDING (the chain has not got there yet: a block not Finalized, a release not yet
due) or SKIP (the record or an endpoint lacks what it needs, named), with the requirement rows it backs, as
scripts/verify.py names them. Exit status: 1 if any check failed, 0 otherwise; --strict makes PENDING and SKIP fail.
The record is only an index: tx ids, accounts and expected values. A record that lies is caught by the chain.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import lc, lez  # noqa: E402
from verifylib import lez040  # noqa: E402  (v0.4.1 keeps v0.4.0's layouts: verifylib/lez041.py)

UA = "ferrata-verify/1"  # generic: nothing about who asks
LEZ_URL = "https://testnet.lez.logos.co"
EXPLORER = "https://testnet.blockchain.logos.co/web/explorer/api/v1"
CHANNEL = "04" * 32
ZONE_ID = "52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb"
FORK_DIGEST = "c0ec1cf209079fa3a82ef0c86c0525c75594e14e7910328b8f9f78fb32996bbf"
SEPOLIA_CHAIN = 11155111
LOADER = bytes([0xFE]) * 32
FORKS = ("PHASE0", "ALTAIR", "BELLATRIX", "CAPELLA", "DENEB", "ELECTRA", "FULU", "GLOAS", "HEZE")
MESSAGES = ("Init", "Open", "Miller", "Adopt", "Finish", "Read", "ReadPadded", "Attest", "VerifyAll", "JobOpen",
            "Apply", "ApplyVerified", "Record", "Succeed", "Spawn")  # lez/wire/src/lib.rs `Message`, in order
MAX_SPAN = 1024  # LEZ's MAX_BLOCK_RANGE_LEN
FAR_FUTURE = (1 << 64) - 1
CAP = 10 * 1024 * 1024  # the RPC's response cap (jsonrpsee's default)

# The requirement rows each family backs (docs/requirements-status.md, as scripts/verify.py names them).
ROWS = {
    "public": ("RFP-021 F.7", "RFP-021 S.1", "RFP-022 S.1"),
    "program": ("RFP-021 VS.3", "RFP-021 F.13", "RFP-021 S.1"),
    "bridge-program": ("RFP-022 Sec.8", "RFP-022 S.1"),
    "config": ("RFP-021 F.9", "RFP-021 F.10", "RFP-021 F.14"),
    "updates": ("RFP-021 F.1", "RFP-021 F.2", "RFP-021 F.11", "RFP-021 P.3"),
    "roots": ("RFP-021 F.2", "RFP-021 VS.5"),
    "attest": ("RFP-021 F.3", "RFP-021 F.5"),
    "vault": ("RFP-022 Sec.8", "RFP-022 F.15", "RFP-022 Sec.2", "RFP-022 R.8"),
    "deposits": ("RFP-022 F.1", "RFP-022 F.2"),
    "claims": ("RFP-022 F.3", "RFP-022 F.4", "RFP-022 R.3"),
    "transfer": ("RFP-022 F.4", "RFP-022 Priv.7"),
    "burns": ("RFP-022 F.5", "RFP-022 F.6"),
    "checkpoint": ("RFP-022 F.7", "RFP-022 Sec.2", "RFP-022 Sec.3"),
    "releases": ("RFP-022 F.7", "RFP-022 Sec.3", "RFP-022 R.3"),
    "finality": ("RFP-021 S.1", "RFP-022 S.1", "RFP-021 F.1"),
    "l1": ("RFP-021 S.1", "RFP-022 S.1"),
}


# ---- the verify-sepolia helpers (keccak, RLP, Merkle-Patricia proofs), loaded from the script itself ----------
def _sepolia_lib():
    spec = importlib.util.spec_from_file_location("verify_sepolia", ROOT / "scripts" / "verify-sepolia.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VS = _sepolia_lib()
keccak256, mpt_get, rlp_decode, verify_call, selector = VS.keccak256, VS.mpt_get, VS.rlp_decode, VS.verify_call, VS.selector


def hx(b: bytes) -> str:
    return b.hex()


def unhex(s: str) -> bytes:
    return bytes.fromhex(str(s).lower().removeprefix("0x"))


def now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Unavailable(Exception):
    """An endpoint did not answer (transient): never counted as the chain's answer."""


class Answer(Exception):
    """The endpoint's own error answer (a revert, an unknown method, a refused range)."""

    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


# An eth_call's own outcome (a revert, out of gas), as opposed to a trouble of the endpoint's ("internal error", a state it
# does not serve). geth numbers a revert 3, Nethermind a failed execution -32015.
EVM_ERROR = re.compile(r"revert|invalid opcode|out of gas|invalid jump|stack (?:under|over)flow|vm execution", re.I)


def evm_error(e: Answer) -> bool:
    return e.code in (3, -32015) or bool(EVM_ERROR.search(str(e)))


# ---- pacing: at most `rate` requests a second per host ------------------------------------------------------------
class Pacer:
    def __init__(self, rate: float):
        self.gap = 1.0 / rate if rate > 0 else 0.0
        self.last = {}
        self.count = {}
        self.bytes = {}

    def wait(self, url: str):
        host = urllib.parse.urlsplit(url).netloc
        t = self.last.get(host, 0.0) + self.gap - time.monotonic()
        if t > 0:
            time.sleep(t)
        self.last[host] = time.monotonic()
        self.count[host] = self.count.get(host, 0) + 1

    def note(self, url: str, n: int):
        host = urllib.parse.urlsplit(url).netloc
        self.bytes[host] = self.bytes.get(host, 0) + n


PACE = Pacer(2.0)


RATE_LIMITED = re.compile(r"rate.?limit|too many requests|request limit|limit exceeded|exceeded the quota", re.I)


def rate_limited(err) -> bool:
    """A JSON-RPC error that says the endpoint is busy (a rate limit), not what the chain holds."""
    msg = err.get("message", "") if isinstance(err, dict) else str(err)
    code = err.get("code") if isinstance(err, dict) else None
    return code == 429 or bool(RATE_LIMITED.search(str(msg)))


def http(url: str, body: dict | None = None, timeout: float = 90.0, tries: int = 5) -> object:
    """One JSON request (POST when `body`), paced, retried with a backoff on transient failures (429 with its
    Retry-After, 5xx, timeouts, refused connections, rate limits answered as JSON-RPC errors). Other JSON-RPC error
    answers are raised as `Answer`; an endpoint that never answers raises `Unavailable` (callers then ask another)."""
    data = json.dumps(body).encode() if body is not None else None
    delay = 2.0
    last = None
    for _ in range(tries):
        PACE.wait(url)
        req = urllib.request.Request(url, data=data, headers={
            "Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            PACE.note(url, len(raw))
            out = json.loads(raw)
            if body is not None and isinstance(out, dict) and "error" in out:
                err = out["error"] or {}
                if not rate_limited(err):
                    raise Answer(f"{body.get('method')}: {err.get('message', err)}", err.get("code"))
                # a rate limit answered as a JSON-RPC error is not the endpoint's answer: wait and ask again
                last = f"rate limited ({str(err.get('message', err) if isinstance(err, dict) else err)[:60]})"
                time.sleep(delay)
            else:
                return out
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            wait = None
            try:
                payload = json.loads(e.read() or b"{}")
                if isinstance(payload, dict) and "error" in payload and body is not None:
                    err = payload["error"] or {}
                    if e.code != 429 and not rate_limited(err):
                        raise Answer(f"{body.get('method')}: {err.get('message', err)}", err.get("code"))
            except (ValueError, AttributeError):
                pass
            if e.code == 429:
                try:
                    wait = float(e.headers.get("Retry-After") or 0) or None
                except ValueError:
                    wait = None
            elif e.code not in (500, 502, 503, 504, 408):
                raise Answer(f"{url}: HTTP {e.code}", e.code) from None
            time.sleep(min(wait or delay, 60))
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = str(e)
            time.sleep(delay)
        except json.JSONDecodeError as e:
            last = f"not JSON: {e}"
            time.sleep(delay)
        delay = min(delay * 2, 30)
    raise Unavailable(f"{url}: no answer after {tries} tries ({last})")


# ---- LEZ: read-only JSON-RPC, block scans under the response cap ---------------------------------------------------
class Lez:
    READS = {"getLastBlockId", "getBlock", "getBlockRange", "getTransaction", "getTransactionReceipt", "getAccount",
             "getAccountBalance", "getAccountsNonces", "getChannelId", "getZoneId", "getProgramIds",
             "getSequencerStatus", "getFeeState", "checkHealth"}

    def __init__(self, url: str, cache: Path | None):
        self.url = url
        self.cache = cache
        self.span = 256
        self.clean = 0
        self.halvings = []
        self.blocks = {}  # id -> raw bytes
        self.calls = 0

    def call(self, method: str, params=()):
        if method not in self.READS:
            raise Answer(f"{method}: not a read this tool sends")
        self.calls += 1
        out = http(self.url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)})
        return out.get("result")

    # A block once Finalized never changes: those are cached; any other block is read again on every run.
    def _cache_file(self, bid: int) -> Path | None:
        return self.cache / "lez-blocks" / f"{bid // 1000:06d}" / f"{bid}.b64" if self.cache else None

    def _keep(self, bid: int, raw: bytes):
        self.blocks[bid] = raw
        f = self._cache_file(bid)
        if f is not None and raw and raw[-1] == 2:  # bedrock_status Finalized
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".part")
            tmp.write_text(base64.b64encode(raw).decode())
            tmp.replace(f)

    def _cached(self, bid: int) -> bytes | None:
        if bid in self.blocks:
            return self.blocks[bid]
        f = self._cache_file(bid)
        if f is not None and f.exists():
            raw = base64.b64decode(f.read_text())
            self.blocks[bid] = raw
            return raw
        return None

    def block(self, bid: int, fresh: bool = False) -> bytes | None:
        if not fresh:
            raw = self._cached(bid)
            if raw is not None:
                return raw
        got = self.call("getBlock", [bid])
        if got is None:
            return None
        raw = base64.b64decode(got)
        self._keep(bid, raw)
        return raw

    def scan(self, first: int, last: int, progress=None) -> None:
        """Every block in [first, last] into memory (and the cache): getBlockRange, its span halved on any error
        (the 10 MiB cap answers -32008) down to single getBlock calls, doubled again after 4 clean calls."""
        bid = first
        while bid <= last:
            if self._cached(bid) is not None:
                bid += 1
                continue
            end = bid
            while end + 1 <= last and end + 1 - bid < self.span and self._cached(end + 1) is None:
                end += 1
            try:
                if end == bid:
                    raw = self.block(bid, fresh=True)
                    if raw is None:
                        raise Answer(f"getBlock {bid}: null")
                    got = [raw]
                else:
                    res = self.call("getBlockRange", [bid, end])
                    if not isinstance(res, list):
                        raise Answer(f"getBlockRange [{bid}, {end}]: {type(res).__name__}")
                    got = [base64.b64decode(x) for x in res]
                    for raw in got:
                        self._keep(int.from_bytes(raw[:8], "little"), raw)
                if len(got) != end - bid + 1:
                    raise Answer(f"blocks [{bid}, {end}]: {len(got)} served")
                self.clean += 1
                if self.clean >= 4 and self.span < MAX_SPAN:
                    self.span = min(self.span * 2, MAX_SPAN)
                    self.clean = 0
                bid = end + 1
                if progress:
                    progress(bid - 1, last, self)
            except (Answer, Unavailable) as e:
                if self.span == 1:
                    raise
                self.halvings.append((bid, end, str(e)[:120]))
                self.span = max(1, (end - bid + 1) // 2)
                self.clean = 0


def account_actor_state(acct: dict | None, program_b58: str) -> bytes | None:
    if not acct:
        return None
    st = (acct.get("data") or {}).get("actor_states") or {}
    v = st.get(program_b58)
    if v is None:
        return None
    if isinstance(v, list):
        return bytes(v)
    if isinstance(v, str):
        try:
            return base64.b64decode(v)
        except ValueError:
            return unhex(v)
    raise ValueError(f"actor state of {program_b58}: {type(v).__name__}")


def loader_entry(data: bytes) -> dict:
    """program_loader_core's `LoaderEntry` (borsh): Header{image_id, first_segment, immutable} or Segment{bytecode,
    next_segment}."""
    r = lez.Reader(data)
    t = r.u8()
    if t == 0:
        out = {"kind": "header", "image_id": r.take(32), "first_segment": r.take(32), "immutable": r.flag()}
    elif t == 1:
        out = {"kind": "segment", "bytecode": r.bytes_vec(), "next": r.option(lambda rr: rr.take(32))}
    else:
        raise lez.DecodeError(f"LoaderEntry tag {t}")
    r.finish("LoaderEntry")
    return out


def config_borsh(r: lez.Reader) -> dict:
    c = {"chain_id": r.u64(), "sync_committee_size": r.u32(), "slots_per_epoch": r.u64(),
         "epochs_per_sync_committee_period": r.u64(), "min_sync_committee_participants": r.u64(),
         "fork_versions": [r.take(4) for _ in range(9)], "fork_epochs": [r.u64() for _ in range(9)],
         "genesis_validators_root": r.take(32), "genesis_time": r.u64(), "seconds_per_slot": r.u64(),
         "store_fork": r.u8(), "adoption_parts": r.u8(), "ws_period_epochs": r.u64()}
    return c


def instance_state(data: bytes) -> dict:
    r = lez.Reader(data)
    st = {"id": r.take(32)}
    start = r.pos
    st["config"] = config_borsh(r)
    st["config_bytes"] = data[start:r.pos]
    st["active"] = r.flag()
    st["store"] = r.bytes_vec()
    st["applied"] = r.u64()
    st["root_id"] = r.take(32)
    st["parent_id"] = r.take(32)
    r.finish("InstanceState")
    st["finalized_slot"] = int.from_bytes(st["store"][1:9], "little") if len(st["store"]) >= 9 else None
    return st


def tagged(tag: bytes, *parts: bytes) -> bytes:
    return lez.sha256(b"ferrata-lez/v1/", tag, *parts)


def wire_message(msg: bytes) -> dict:
    """The attestation program's message, as far as this tool needs it: its variant, and an Open's update."""
    if not msg:
        raise lez.DecodeError("empty message")
    v = msg[0]
    name = MESSAGES[v] if v < len(MESSAGES) else f"variant {v}"
    out = {"kind": name}
    if name == "Open":
        r = lez.Reader(msg, 1)
        update = r.bytes_vec()
        r.bytes_vec()  # signers
        r.finish("Open")
        out["update"] = lc.compact_update(update, 512)
    elif name == "Adopt":
        out["part"] = msg[1] if len(msg) > 1 else None
    return out


# ---- Sepolia: each fact from two endpoints that agree ----------------------------------------------------------------
class Eth:
    READS = {"eth_chainId", "eth_blockNumber", "eth_getCode", "eth_call", "eth_getStorageAt", "eth_getBalance",
             "eth_getTransactionReceipt", "eth_getTransactionByHash", "eth_getBlockByNumber", "eth_getBlockByHash",
             "eth_getLogs", "eth_getProof"}

    def __init__(self, urls: list):
        self.urls = []
        self.notes = []
        for u in urls:
            try:
                cid = int(self._one(u, "eth_chainId", []), 16)
            except (Answer, Unavailable, ValueError) as e:
                self.notes.append(f"{u}: {str(e)[:80]}")
                continue
            if cid == SEPOLIA_CHAIN:
                self.urls.append(u)
            else:
                self.notes.append(f"{u}: chain {cid}")

    def _one(self, url, method, params):
        if method not in self.READS:
            raise Answer(f"{method}: not a read this tool sends")
        return http(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, tries=3).get("result")

    def first(self, method, *params):
        """The first answer that is not null. A null (an endpoint that does not know a transaction or receipt, such as
        one that pruned old receipts) moves on to the next endpoint; null only if every endpoint that answered says so."""
        last, null_from = None, None
        for u in self.urls:
            try:
                got = self._one(u, method, list(params))
            except Unavailable as e:
                last = e
                continue
            if got is not None:
                return got, u
            null_from = null_from or u
        if null_from:
            return None, null_from
        raise Unavailable(f"{method}: no Sepolia endpoint answered ({last})")

    def agreed(self, method, *params, need: int = 2):
        """What the first `need` endpoints with an answer of the chain's say, which must be equal; (value, [urls]). A
        revert is the chain's answer; an endpoint that does not answer, or answers with a trouble of its own, is passed
        over for the next one."""
        got, used, errs = [], [], []
        for u in self.urls:
            try:
                v = self._one(u, method, list(params))
            except Unavailable as e:
                errs.append(str(e)[:80])
                continue
            except Answer as e:
                if not evm_error(e):
                    errs.append(f"{u}: {str(e)[:80]}")
                    continue
                v = {"error": str(e)[:200]}
            got.append(v)
            used.append(u)
            if len(got) >= need:
                break
        if not got:
            raise Unavailable(f"{method}: no Sepolia endpoint answered ({'; '.join(errs)})")
        if all(isinstance(g, dict) and set(g) == {"error"} for g in got):  # endpoints word one revert differently
            raise Answer(got[0]["error"])
        if any(json.dumps(g, sort_keys=True) != json.dumps(got[0], sort_keys=True) for g in got[1:]):
            raise Answer(f"{method}{list(params)[:2]}: the endpoints disagree: "
                         + " | ".join(f"{u}: {json.dumps(g)[:120]}" for u, g in zip(used, got)))
        return got[0], used

    def call(self, to: str, data: str, block="latest", need=2):
        v, used = self.agreed("eth_call", {"to": to, "data": data}, block, need=need)
        return v, used

    def word(self, to: str, sig: str, *args, need=2) -> str:
        data = "0x" + selector(sig) + "".join(VS.enc_word(a) for a in args)
        v, _ = self.call(to, data, need=need)
        if not isinstance(v, str) or len(v) < 66:
            # an empty answer: no code at `to`, or no such function there
            raise Fail(f"{to}.{sig}: no 32-byte answer ({str(v)[:20]!r}): no contract there, or not this function")
        return v


def abi_words(data: str) -> list:
    d = data.removeprefix("0x")
    return ["0x" + d[i:i + 64] for i in range(0, len(d), 64)]


def abi_bytes_arg(calldata: bytes, arg_index: int) -> bytes:
    """A dynamic `bytes` argument of a call (its head word is an offset from the start of the arguments)."""
    args = calldata[4:]
    off = int.from_bytes(args[32 * arg_index:32 * arg_index + 32], "big")
    n = int.from_bytes(args[off:off + 32], "big")
    return args[off + 32:off + 32 + n]


# ---- beacon APIs -------------------------------------------------------------------------------------------------
class Beacon:
    def __init__(self, urls: list):
        self.urls = [u.rstrip("/") for u in urls]

    def get(self, url, path):
        return http(f"{url}{path}", tries=3)

    def each(self, path):
        out = {}
        for u in self.urls:
            try:
                out[u] = self.get(u, path)
            except (Unavailable, Answer) as e:
                out[u] = e
        return out


# ---- the Logos Blockchain explorer -----------------------------------------------------------------------------------
class Explorer:
    def __init__(self, base: str, cache: Path | None):
        self.base = base.rstrip("/")
        self.cache = cache
        self.page_size = 100
        self.pages = {}

    def page(self, p: int) -> dict:
        if p in self.pages:
            return self.pages[p]
        d = http(f"{self.base}/channels/{CHANNEL}?page={p}&page-size={self.page_size}", tries=3)
        self.pages[p] = d
        return d

    @staticmethod
    def block_ids(d: dict) -> list:
        out = []
        for o in d.get("operations") or []:
            c = o.get("content") or {}
            if c.get("type") == "ChannelInscribe" and len(c.get("inscription", "")) >= 16:
                out.append((int.from_bytes(bytes.fromhex(c["inscription"][:16]), "little"), o))
        return out

    def find(self, bid: int) -> dict | None:
        """The inscription of LEZ block `bid` in the channel: located by the block ids inscribed on each page, in a
        bisection over the pages (the channel's ops are in order; deposits and configuration ops sit between)."""
        first = self.page(0)
        total = int(first.get("op_count") or 0)
        lo, hi = 0, max(0, (total - 1) // self.page_size)
        for _ in range(40):
            if lo > hi:
                return None
            mid = (lo + hi) // 2
            ids = self.block_ids(self.page(mid))
            if not ids:
                lo = mid + 1
                continue
            got = [o for b, o in ids if b == bid]
            if got:
                return got[-1]  # a block posted again after a lost posting: the last one
            if bid < min(b for b, _ in ids):
                hi = mid - 1
            elif bid > max(b for b, _ in ids):
                lo = mid + 1
            else:
                return None
        return None


# ---- the record: an index of what to read again --------------------------------------------------------------------
HEX64 = re.compile(r"(?<![0-9a-fA-Fx])([0-9a-f]{64})(?![0-9a-fA-F])")
HEX64X = re.compile(r"0x([0-9a-fA-F]{64})(?![0-9a-fA-F])")
TEXT_EXT = {".json", ".jsonl", ".tsv", ".txt", ".md", ".log", ".csv", ".env", ""}


def text_files(d: Path):
    for f in sorted(d.rglob("*")):
        if f.is_file() and f.stat().st_size < 64 * 1024 * 1024:
            try:
                yield f, f.read_text(errors="strict")
            except (UnicodeDecodeError, OSError):
                continue


def load_json(f: Path):
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return None


def find_key(obj, names: set, out: list, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names and isinstance(v, (str, int)):
                out.append((f"{path}.{k}", v))
            find_key(v, names, out, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            find_key(v, names, out, f"{path}[{i}]")
    return out


def line_at(text: str, pos: int, width: int = 240) -> str:
    """The line of `text` holding position `pos`, tabs as spaces, at most `width` characters."""
    a = text.rfind("\n", 0, pos) + 1
    b = text.find("\n", pos)
    return text[a:b if b >= 0 else len(text)].replace("\t", " ")[:width]


class Record:
    def __init__(self, dirs: list):
        self.dirs = [Path(d) for d in dirs]
        self.run = {}
        self.stage_txs = []  # (stage, i, meta, result)
        self.daemon_txs = []  # run.tsv rows
        self.instance = {}
        self.attests = []  # (stage dir, stage.json info)
        self.hex64 = {}  # lowercase hex -> [file:key context]
        self.hex64x = {}
        self.jsons = []
        for d in self.dirs:
            if not d.is_dir():
                raise SystemExit(f"verify-testnet041: {d} is not a record folder")
            rj = load_json(d / "run.json")
            if isinstance(rj, dict) and not self.run:
                self.run = rj
            ij = load_json(d / "state" / "instance.json")
            if isinstance(ij, dict) and not self.instance:
                self.instance = ij
            for st in sorted((d / "state" / "tx").glob("*")) if (d / "state" / "tx").is_dir() else []:
                for m in sorted(st.glob("[0-9][0-9].json")):
                    res = load_json(m.with_name(m.stem + ".result.json")) or {}
                    self.stage_txs.append((st.name, m.stem, load_json(m) or {}, res))
                sj = load_json(st / "stage.json")
                if st.name == "attest" and isinstance(sj, dict):
                    self.attests.append((st, sj.get("info") or {}))
            tsv = d / "state" / "daemon" / "state" / "ledger" / "run.tsv"
            if tsv.exists():
                lines = tsv.read_text().splitlines()
                head = lines[0].split("\t") if lines else []
                for ln in lines[1:]:
                    cells = ln.split("\t")
                    if len(cells) == len(head):
                        self.daemon_txs.append(dict(zip(head, cells)))
            for f, text in text_files(d):
                rel = f"{d.name}/{f.relative_to(d)}"
                # each value with the line that names it (a transactions.tsv row says what the transaction was)
                for m in HEX64.finditer(text):
                    self.hex64.setdefault(m.group(1), []).append(f"{rel}: {line_at(text, m.start())}")
                for m in HEX64X.finditer(text):
                    self.hex64x.setdefault(m.group(1).lower(), []).append(f"{rel}: {line_at(text, m.start())}")
                if f.suffix == ".json":
                    j = load_json(f)
                    if j is not None:
                        self.jsons.append((rel, j))

    def values(self, *names) -> list:
        out = []
        for rel, j in self.jsons:
            for path, v in find_key(j, set(names), []):
                out.append((f"{rel}{path}", v))
        return out

    def value(self, *names):
        vals = self.values(*names)
        return vals[0][1] if vals else None


# ---- the checks ------------------------------------------------------------------------------------------------------
class Pending(Exception):
    pass


class Skip(Exception):
    pass


class Fail(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Fail(msg)


RESULTS = []


def run_check(cid: str, title: str, family: str, fn, verbose=False):
    t0 = time.monotonic()
    try:
        lines = fn() or []
        status = "PASS"
    except Pending as e:
        status, lines = "PENDING", [str(e)]
    except Skip as e:
        status, lines = "SKIP", [str(e)]
    except Fail as e:
        status, lines = "FAIL", [str(e)]
    except Unavailable as e:
        status, lines = "SKIP", [f"an endpoint did not answer: {e}"]
    except Exception as e:  # a decoding or protocol error is a failure of the evidence, never a pass
        status, lines = "FAIL", [f"{type(e).__name__}: {e}"]
    if isinstance(lines, str):
        lines = [lines]
    r = {"id": cid, "title": title, "family": family, "rows": list(ROWS.get(family, ())), "status": status,
         "seconds": round(time.monotonic() - t0, 1), "lines": lines}
    RESULTS.append(r)
    print(f"{status:7} {cid}  ({', '.join(r['rows'])})  {r['seconds']} s")
    print(f"        {title}")
    for ln in lines[: (None if verbose else 40)]:
        print(f"        {ln}")
    if not verbose and len(lines) > 40:
        print(f"        … {len(lines) - 40} more lines (--verbose, or the JSON)")
    sys.stdout.flush()
    return r


def ids_v041() -> dict:
    out = {}
    for ln in (ROOT / "lez/results/v0.4.1/ids-v0.4.1.tsv").read_text().splitlines()[1:]:
        c = ln.split("\t")
        out[c[0]] = {"image_id": c[1].lower().removeprefix("0x"), "sha256": c[2], "bytes": int(c[3]),
                     "elf_sha256": c[4]}
    return out


def image_ids_md() -> dict:
    """Name -> image id from docs/image-ids.md's tables (release_31, checkpoint_lez040, …)."""
    out = {}
    for ln in (ROOT / "docs/image-ids.md").read_text().splitlines():
        m = re.match(r"\|.*`([a-z0-9_]+)`\s*\|\s*`0x([0-9a-f]{64})`\s*\|\s*`([0-9a-f]{64})`", ln)
        if m:
            out.setdefault(m.group(1), {"image_id": m.group(2), "sha256": m.group(3)})
    return out


def r0bf_user_elf(binary: bytes) -> tuple[bytes, bytes, bytes]:
    """risc0_binfmt's ProgramBinary encoding: b"R0BF", version u32, header length u32, the header, the user ELF's
    length u32, the user ELF, then the kernel ELF. Returns (prefix up to the ELF length, user ELF, kernel)."""
    if binary[:4] != b"R0BF":
        raise ValueError("not a RISC Zero ProgramBinary (R0BF)")
    hl = int.from_bytes(binary[8:12], "little")
    at = 12 + hl
    n = int.from_bytes(binary[at:at + 4], "little")
    return binary[:at], binary[at + 4:at + 4 + n], binary[at + 4 + n:]


def r0vm_exe(given: str | None) -> str | None:
    for c in (given, shutil.which("r0vm"), os.environ.get("RISC0_SERVER_PATH")):
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return c
    return None


def r0vm_id(binary: bytes, work: Path, exe: str | None) -> str | None:
    """The image id `r0vm --id` (RISC Zero's own tool) computes for a ProgramBinary."""
    if not exe:
        return None
    work.mkdir(parents=True, exist_ok=True)
    f = work / "program-from-chain.bin"
    f.write_bytes(binary)
    try:
        p = subprocess.run([exe, "--id", "--elf", str(f)], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"([0-9a-f]{64})", p.stdout + p.stderr)
    return m.group(1) if (p.returncode == 0 and m) else None


class Verifier:
    def __init__(self, args, rec: Record):
        self.a = args
        self.rec = rec
        self.lez = Lez(args.lez, Path(args.cache) if args.cache else None)
        self.eth = None
        self.beacon = Beacon(args.beacon)
        self.explorer = Explorer(args.explorer, None)
        self.index = {}  # tx hash hex -> (block id, position, tx, outcome)
        self.scanned = None
        self.head = None
        self.ids = ids_v041()
        self.md = image_ids_md()
        self.program = None
        self.bridge = None
        self.state = None

    # -- shared reads --
    def sepolia(self) -> Eth:
        if self.eth is None:
            self.eth = Eth(self.a.sepolia_rpc)
            if len(self.eth.urls) < 1:
                raise Unavailable("no Sepolia JSON-RPC answered with chain 11155111: " + "; ".join(self.eth.notes))
        return self.eth

    def lez_blocks_of_record(self) -> list:
        bl = []
        for _s, _i, _m, res in self.rec.stage_txs:
            if isinstance(res.get("block"), int):
                bl.append(res["block"])
        for row in self.rec.daemon_txs:
            if row.get("block", "").isdigit():
                bl.append(int(row["block"]))
        return sorted(set(bl))

    def ensure_scan(self):
        if self.scanned is not None:
            return
        self.head = self.lez.call("getLastBlockId")
        blocks = self.lez_blocks_of_record()
        first = self.a.from_block or (max(1, blocks[0] - self.a.margin) if blocks else max(1, self.head - 2000))
        last = self.head if not self.a.to_block else min(self.a.to_block, self.head)
        t0 = time.monotonic()

        def progress(done, total, lz):
            if (done - first) % 2048 < lz.span or done == total:
                print(f"        … LEZ blocks {first}–{done} of {total} read (span {lz.span}, {lz.calls} calls, "
                      f"{time.monotonic() - t0:.0f} s)", file=sys.stderr)
        self.lez.scan(first, last, progress)
        prev = None
        for bid in range(first, last + 1):
            raw = self.lez.blocks[bid] if bid in self.lez.blocks else self.lez._cached(bid)
            b = lez040.decode_block(raw)
            h = b["header"]
            if h["block_id"] != bid or not b["hash_ok"]:
                raise Fail(f"LEZ block {bid}: {'its hash does not recompute' if not b['hash_ok'] else 'another id'}")
            if prev is not None and h["prev_block_hash"] != prev:
                raise Fail(f"LEZ block {bid} does not link to block {bid - 1}")
            prev = h["hash"]
            for i, tx in enumerate(b["transactions"]):
                self.index[hx(tx["hash"])] = (bid, i, tx, lez040.outcome(b, i), b)
        self.scanned = (first, last)

    def tx(self, h: str):
        """(block, position, decoded tx, outcome, block) from the scan; None if no scanned block holds it."""
        self.ensure_scan()
        return self.index.get(h.lower())

    def instance_account(self):
        prog = self.rec.run.get("program") or self.rec.instance.get("program") or self.a.program
        inst = self.rec.run.get("instance") or self.rec.instance.get("instance_id")
        if not prog or not inst:
            raise Skip("the record names no attestation program or instance (run.json, state/instance.json)")
        p = lez.b58decode(prog)
        acct = lez.for_public_pda(p, tagged(b"instance", unhex(inst)))
        return prog, p, inst, acct

    def read_instance(self):
        if self.state is None:
            prog, p, inst, acct = self.instance_account()
            got = self.lez.call("getAccount", [lez.b58encode(acct)])
            data = account_actor_state(got, prog)
            if data is None:
                raise Fail(f"the instance account {lez.b58encode(acct)} holds no state of program {prog}")
            self.state = instance_state(data)
        return self.state


# ---- check bodies ----------------------------------------------------------------------------------------------------
def c_network(v: Verifier):
    zone = v.lez.call("getZoneId")
    chan = v.lez.call("getChannelId")
    status = v.lez.call("getSequencerStatus")
    ids = v.lez.call("getProgramIds") or {}
    lines = [f"zone {zone}, channel {chan}, status {json.dumps(status)}"]
    exp_zone = v.rec.run.get("zone_id") or v.a.zone
    need(str(chan).lower() == (v.rec.run.get("channel") or CHANNEL), f"channel {chan}, the record says "
         f"{v.rec.run.get('channel') or CHANNEL}")
    need(str(zone).lower() == exp_zone.lower(), f"zone {zone}, the record (or --zone) says {exp_zone}")
    circ = ids.get("privacy_preserving_circuit")
    words = circ if isinstance(circ, list) else None
    if words:
        circ_hex = b"".join(int(w).to_bytes(4, "little") for w in words).hex()
        lines.append(f"privacy circuit {circ_hex[:16]}… (LEZ v0.4.1's is d56f31b3e58d05db…)")
        need(circ_hex.startswith("d56f31b3e58d05db") or v.a.local, "not LEZ v0.4.1's privacy circuit")
    return lines


def c_program(v: Verifier, name: str, account: str, guest: str):
    exp = v.ids.get(guest)
    need(exp, f"lez/results/v0.4.1/ids-v0.4.1.tsv has no row {guest}")
    hdr_raw = account_actor_state(v.lez.call("getAccount", [account]), lez.b58encode(LOADER))
    need(hdr_raw is not None, f"{account}: no program loader state (not deployed)")
    hdr = loader_entry(hdr_raw)
    need(hdr["kind"] == "header", f"{account}: the loader holds a {hdr['kind']}, not a header")
    lines = [f"{name} at {account}: header image {hx(hdr['image_id'])}, immutable {hdr['immutable']}, first segment "
             f"{lez.b58encode(hdr['first_segment'])}"]
    need(hdr["immutable"], f"{account}: the header is NOT immutable")
    need(hx(hdr["image_id"]) == exp["image_id"], f"image {hx(hdr['image_id'])} is not the v0.4.1 row's "
         f"{exp['image_id']} ({guest}, lez/results/v0.4.1/ids-v0.4.1.tsv; docs/image-ids.md)")
    seg, chunks, seen = hdr["first_segment"], [], set()
    while seg is not None:
        need(seg not in seen and len(seen) < 64, "the segment chain loops")
        seen.add(seg)
        e = loader_entry(account_actor_state(v.lez.call("getAccount", [lez.b58encode(seg)]), lez.b58encode(LOADER))
                         or b"\xff")
        need(e["kind"] == "segment", f"segment {lez.b58encode(seg)} is not a loader segment")
        chunks.append(e["bytecode"])
        seg = e["next"]
    elf = b"".join(chunks)
    digest = hashlib.sha256(elf).hexdigest()
    lines.append(f"{len(chunks)} segments read back: the user ELF, {len(elf):,} bytes, sha256 {digest}")
    need(digest == exp["elf_sha256"], f"the program's ELF on chain ({len(elf)} B, {digest[:16]}…) is not the v0.4.1 "
         f"build's user ELF ({exp['elf_sha256'][:16]}…, lez/results/v0.4.1/ids-v0.4.1.tsv)")
    lines.append(f"= the v0.4.1 row's user ELF (elf_sha256 {exp['elf_sha256'][:16]}…); the header's image id is the "
                 "loader's own computation from these bytes and RISC Zero's v1compat kernel "
                 "(LEZ lee/program_loader/src/lib.rs:352, 390)")
    ref = Path(v.a.binaries) / f"{guest}.bin" if v.a.binaries else None
    exe = None if v.a.no_r0vm else r0vm_exe(v.a.r0vm)
    if ref and ref.is_file():
        rb = ref.read_bytes()
        need(hashlib.sha256(rb).hexdigest() == exp["sha256"], f"{ref}: not the v0.4.1 row's binary")
        pre, user, kernel = r0bf_user_elf(rb)
        rebuilt = pre + len(elf).to_bytes(4, "little") + elf + kernel
        need(rebuilt == rb, f"the ELF on chain with {ref.name}'s kernel is not {ref.name}")
        got = r0vm_id(rebuilt, Path(v.a.cache or ".") / "r0vm", exe)
        if got:
            need(got == exp["image_id"] == hx(hdr["image_id"]), f"r0vm --id of the chain's ELF with the kernel: {got}")
            lines.append(f"r0vm --id of the chain's ELF with the v1compat kernel of {ref.name}: {got} (equal to the "
                         "header's and the row's)")
        else:
            lines.append(f"the chain's ELF with {ref.name}'s kernel = {ref.name} byte for byte (sha256 "
                         f"{exp['sha256'][:16]}…); r0vm not found, its id not recomputed")
    else:
        lines.append("no reference binary given (--binaries DIR, as scripts/reproduce-image-ids.sh builds them): "
                     "r0vm --id not run")
    return lines


def beacon_spec(v: Verifier):
    out = {}
    for u, r in v.beacon.each("/eth/v1/config/spec").items():
        out[u] = r if isinstance(r, Exception) else r.get("data") or {}
    gen = {u: (r if isinstance(r, Exception) else r.get("data") or {}) for u, r in v.beacon.each(
        "/eth/v1/beacon/genesis").items()}
    return out, gen


def c_config(v: Verifier):
    st = v.read_instance()
    prog, p, inst, acct = v.instance_account()
    c = st["config"]
    lines = [f"instance {inst} at {lez.b58encode(acct)}: active {st['active']}, applied {st['applied']}, "
             f"store's finalized slot {st['finalized_slot']}, root id {hx(st['root_id'])[:16]}…"]
    need(hx(st["id"]) == inst.lower(), f"the account holds instance {hx(st['id'])}, not {inst}")
    cp = v.rec.run.get("checkpoint") or v.rec.instance.get("checkpoint")
    need(cp, "the record names no checkpoint")
    again = tagged(b"instance-id", st["config_bytes"], unhex(cp))
    need(hx(again) == inst.lower(), f"instance id recomputed from the on-chain config and the checkpoint: "
         f"{hx(again)}, not {inst}")
    lines.append("instance id = tagged_hash(instance-id, config ‖ checkpoint), recomputed from the account (equal)")
    need(c["chain_id"] == SEPOLIA_CHAIN, f"chain id {c['chain_id']}")
    specs, gens = beacon_spec(v)
    agree = 0
    for u in v.beacon.urls:
        s, g = specs.get(u), gens.get(u)
        if isinstance(s, Exception) or isinstance(g, Exception) or not s or not g:
            lines.append(f"{u}: no answer ({s if isinstance(s, Exception) else g})"[:160])
            continue
        diffs = []
        if unhex(g["genesis_validators_root"]) != c["genesis_validators_root"]:
            diffs.append("genesis_validators_root")
        if int(g["genesis_time"]) != c["genesis_time"]:
            diffs.append(f"genesis_time {g['genesis_time']} ≠ {c['genesis_time']}")
        for k, want in (("SECONDS_PER_SLOT", c["seconds_per_slot"]), ("SLOTS_PER_EPOCH", c["slots_per_epoch"]),
                        ("EPOCHS_PER_SYNC_COMMITTEE_PERIOD", c["epochs_per_sync_committee_period"]),
                        ("SYNC_COMMITTEE_SIZE", c["sync_committee_size"]),
                        ("MIN_SYNC_COMMITTEE_PARTICIPANTS", c["min_sync_committee_participants"]),
                        ("DEPOSIT_CHAIN_ID", c["chain_id"])):
            if k in s and int(s[k]) != want:
                diffs.append(f"{k} {s[k]} ≠ {want}")
        compared, unscheduled = [], []
        for i, f in enumerate(FORKS):
            vk = "GENESIS_FORK_VERSION" if f == "PHASE0" else f"{f}_FORK_VERSION"
            ek = None if f == "PHASE0" else f"{f}_FORK_EPOCH"
            if ek and ek in s and int(s[ek]) == FAR_FUTURE and c["fork_epochs"][i] == FAR_FUTURE:
                unscheduled.append(f.lower())  # scheduled on neither side: its version is a placeholder
                continue
            if vk in s:
                if unhex(s[vk]) != c["fork_versions"][i]:
                    diffs.append(f"{vk} {s[vk]} ≠ 0x{hx(c['fork_versions'][i])}")
                if ek and ek in s and int(s[ek]) != c["fork_epochs"][i]:
                    diffs.append(f"{ek} {s[ek]} ≠ {c['fork_epochs'][i]}")
                compared.append(f.lower())
        if diffs:
            raise Fail(f"{u}: the instance's configuration differs: {'; '.join(diffs)}")
        agree += 1
        lines.append(f"{u}: genesis root and time, slot timing, committee size and threshold, deposit chain id and "
                     f"the fork versions and epochs of {', '.join(compared)}: equal to the instance's"
                     + (f" ({', '.join(unscheduled)} scheduled on neither)" if unscheduled else ""))
    need(agree >= min(3, len(v.beacon.urls)) or (agree >= 2 and v.a.allow_two_beacons),
         f"only {agree} beacon providers answered and agreed (3 wanted)")
    return lines


def c_checkpoint(v: Verifier):
    cp = (v.rec.run.get("checkpoint") or v.rec.instance.get("checkpoint") or "").lower()
    slot = v.rec.run.get("checkpoint_slot") or v.rec.instance.get("checkpoint_slot")
    need(cp and slot, "the record names no checkpoint and slot")
    lines, ok = [], 0
    for u in v.beacon.urls:
        try:
            h = v.beacon.get(u, f"/eth/v1/beacon/headers/0x{cp}")["data"]
            fin = v.beacon.get(u, "/eth/v1/beacon/headers/finalized")["data"]
            at = v.beacon.get(u, f"/eth/v1/beacon/headers/{slot}")["data"]
        except (Unavailable, Answer, KeyError, TypeError) as e:
            lines.append(f"{u}: {str(e)[:120]}")
            continue
        hs = int(h["header"]["message"]["slot"])
        fs = int(fin["header"]["message"]["slot"])
        need(hs == int(slot), f"{u}: the checkpoint {cp[:16]}… is at slot {hs}, not {slot}")
        need(at["root"].lower().removeprefix("0x") == cp and at.get("canonical", True),
             f"{u}: the canonical block at slot {slot} is {at['root']}, not the checkpoint")
        need(fs >= int(slot), f"{u}: finalized slot {fs} is below the checkpoint's {slot}")
        ok += 1
        lines.append(f"{u}: block {cp[:16]}… at slot {slot}, canonical, below the finalized slot {fs}")
    need(ok >= min(3, len(v.beacon.urls)) or (ok >= 2 and v.a.allow_two_beacons),
         f"only {ok} beacon providers confirmed the checkpoint (3 wanted)")
    return lines


def attestation_txs(v: Verifier):
    """Every applied or reverted transaction to the attestation program in the scanned blocks, decoded."""
    prog = lez.b58decode(v.rec.run.get("program") or v.rec.instance.get("program"))
    out = []
    for h, (bid, i, tx, oc, _b) in v.index.items():
        root = tx.get("root")
        if root and root["to"]["program_account_id"] == prog:
            try:
                msg = wire_message(root["message"])
            except (lez.DecodeError, IndexError, ValueError) as e:
                msg = {"kind": f"undecodable ({e})"}
            out.append({"hash": h, "block": bid, "pos": i, "outcome": oc, "msg": msg,
                        "actors": [a["account_id"] for a in tx["public_context"]["actors"]],
                        "signers": tx["signers"]})
    return sorted(out, key=lambda x: (x["block"], x["pos"]))


def c_recorded_txs(v: Verifier):
    """Every LEZ transaction the record names (stages and the daemon's ledger) is in a scanned block, at the block
    and with the outcome the record says, signed by the accounts it says."""
    v.ensure_scan()
    lines, problems, n = [], [], 0
    rows = [(f"{s}/{i}", m.get("hash"), r.get("block"), r.get("status"), m.get("label", ""),
             [x["account"] for x in m.get("signers", [])], r) for s, i, m, r in v.rec.stage_txs]
    rows += [(f"daemon/{d.get('step')}", d.get("tx_hash"), int(d["block"]) if d.get("block", "").isdigit() else None,
              d.get("status"), d.get("step", ""), [v.rec.run.get("accounts", {}).get("daemon")], {})
             for d in v.rec.daemon_txs]
    for name, h, blk, status, label, signers, res in rows:
        if not h:
            continue
        n += 1
        got = v.tx(h)
        if got is None:
            problems.append(f"{name} {h[:16]}…: in no block {v.scanned[0]}–{v.scanned[1]}")
            continue
        bid, pos, tx, oc, b = got
        bad = []
        if blk is not None and bid != blk:
            bad.append(f"block {bid}, the record says {blk}")
        # ferrata-day1 says `refused` for what the block's receipt says failed (its fee charged): `reverted` here
        if status and oc != {"refused": "reverted"}.get(status, status):
            bad.append(f"{oc}, the record says {status}")
        signed = [lez.b58encode(s) for s in tx["signers"]]
        for s in signers:
            if s and s not in signed:
                bad.append(f"not signed by {s}")
        # the gas and the fee the record names = the block's receipt
        rc = b["receipts"][pos] if pos < len(b["receipts"]) else None
        for key in ("gas_exec", "gas_stor", "fee_base"):
            if rc is not None and res.get(key) is not None and str(res[key]) != str(rc[key]):
                bad.append(f"{key} {rc[key]}, the record says {res[key]}")
        if bad:
            problems.append(f"{name} {h[:16]}…: " + "; ".join(bad))
        else:
            fee = f"; exec gas {rc['gas_exec']:,}, storage gas {rc['gas_stor']:,}, fee {rc['fee_base']:,}" if rc else ""
            code = (f"; exit code {res['exit_code']} (the record's, from re-executing the block: a receipt holds "
                    f"none)") if oc == "reverted" and res.get("exit_code") is not None else ""
            lines.append(f"{name}: {h[:16]}… block {bid} #{pos} {oc}{fee}{code}  {label[:70]}")
    need(n > 0, "the record names no LEZ transaction")
    if problems:
        raise Fail("; ".join(problems[:12]) + (f" (+{len(problems) - 12})" if len(problems) > 12 else ""))
    return [f"{n} recorded LEZ transactions read again from the chain, each at its recorded block with its outcome "
            f"and signers"] + lines


def c_updates(v: Verifier):
    """The instance on chain against every transaction to the program in the scanned blocks: its applied counter
    = 1 (Init's activation) + the applied Finishes on it; its store's finalized slot = the newest of the
    checkpoint's and the applied updates' (an older update applies for the committee it brings);
    each update's finalized root returned for the beacon checks."""
    v.ensure_scan()
    st = v.read_instance()
    prog, p, inst, acct = v.instance_account()
    txs = attestation_txs(v)
    mine = [t for t in txs if acct in t["actors"]]
    opens = {}
    finishes, applied_updates, lines = 0, [], []
    for t in mine:
        k = t["msg"]["kind"]
        if k == "Open" and t["outcome"] == "applied":
            # the job account is the Open's other actor: keyed by the actors (instance, job)
            opens[tuple(sorted(t["actors"]))] = t
            last_open = t
        if k == "Finish" and t["outcome"] == "applied":
            finishes += 1
            # the Finish's job: the open with the same actor set
            o = opens.get(tuple(sorted(t["actors"])))
            if o is None:
                o = last_open if "last_open" in locals() else None
            if o is not None:
                applied_updates.append((o, t))
    kinds = {}
    for t in mine:
        kinds[(t["msg"]["kind"], t["outcome"])] = kinds.get((t["msg"]["kind"], t["outcome"]), 0) + 1
    lines.append(f"transactions on the instance in blocks {v.scanned[0]}–{v.scanned[1]}: "
                 + ", ".join(f"{k} {o} {n}" for (k, o), n in sorted(kinds.items())))
    inits = [t for t in mine if t["msg"]["kind"] == "Init" and t["outcome"] == "applied"]
    if inits:
        need(st["applied"] == 1 + finishes, f"the instance's counter says {st['applied']} applied jobs; the chain's "
             f"applied Finishes give 1 + {finishes}")
        lines.append(f"counter {st['applied']} = 1 (Init) + {finishes} applied Finishes in the chain's blocks")
    else:
        lines.append(f"Init is before block {v.scanned[0]}: counter {st['applied']} (not reconciled: give "
                     "--from-block at or before Init's block)")
    need(st["active"], "the instance is not active (its committee was never adopted)")
    if applied_updates:
        # An update older than the store's finality still applies for the next sync committee it brings (the
        # light client's rule): the store's finalized slot is the newest of the checkpoint's and the updates'.
        newest = max(u["msg"]["update"]["finalized_slot"] for u, _f in applied_updates)
        cp = v.rec.run.get("checkpoint_slot", v.rec.instance.get("checkpoint_slot"))
        if isinstance(cp, int):
            expect = max(newest, cp)
            need(st["finalized_slot"] == expect, f"the store's finalized slot {st['finalized_slot']} is not the newest "
                 f"of the checkpoint's ({cp}) and the applied updates' ({newest})")
            lines.append(f"{len(applied_updates)} updates applied (Open … Finish); the store's finalized slot "
                         f"{st['finalized_slot']} = the newest of the checkpoint's {cp} and the updates' {newest}"
                         + ("" if newest >= cp else " (the updates brought committees; finality is the checkpoint's)"))
        else:
            need(st["finalized_slot"] >= newest, f"the store's finalized slot {st['finalized_slot']} is older than an "
                 f"applied update's {newest}")
            lines.append(f"{len(applied_updates)} updates applied (Open … Finish); the store's finalized slot "
                         f"{st['finalized_slot']} ≥ the newest applied update's {newest} (the record names no "
                         f"checkpoint slot)")
        for u, f in applied_updates:
            up = u["msg"]["update"]
            lines.append(f"  Open {u['hash'][:12]}… b{u['block']} → Finish {f['hash'][:12]}… b{f['block']}: "
                         f"finalized slot {up['finalized_slot']}, root {hx(up['finalized_root'])[:16]}…, "
                         f"{up['participants']}/512 signed at slot {up['signature_slot']}")
    v.updates = applied_updates
    rec_finish = sum(1 for d in v.rec.daemon_txs if "Finish" in d.get("step", "") and d.get("status") == "applied")
    if rec_finish:
        lines.append(f"the record's ledger lists {rec_finish} applied Finishes; the chain shows {finishes}"
                     + ("" if finishes >= rec_finish else " (FEWER)"))
        need(finishes >= rec_finish, "the chain shows fewer applied Finishes than the record lists")
    return lines


def c_roots(v: Verifier):
    if not hasattr(v, "updates"):
        c_updates(v)
    ups = getattr(v, "updates", [])
    if not ups:
        raise Skip("no applied update found in the scanned blocks")
    lines, k = [], 0
    for u, _f in ups:
        up = u["msg"]["update"]
        slot, root = up["finalized_slot"], hx(up["finalized_root"])
        got = None
        for j in range(len(v.beacon.urls)):
            url = v.beacon.urls[(k + j) % len(v.beacon.urls)]
            try:
                got = (url, v.beacon.get(url, f"/eth/v1/beacon/headers/{slot}")["data"])
                break
            except (Unavailable, Answer, KeyError):
                continue
        k += 1
        need(got, f"no beacon provider served slot {slot}")
        url, d = got
        need(d["root"].lower().removeprefix("0x") == root, f"slot {slot}: the update's finalized root {root[:16]}… "
             f"is not {url}'s {d['root'][:18]}…")
        need(d.get("canonical", True), f"slot {slot}: {url} says the block is not canonical")
        lines.append(f"slot {slot}: root {root[:16]}… = {url.split('//')[1].split('/')[0]}'s canonical block")
    return [f"{len(ups)} finalized roots, each equal to a public beacon provider's (providers in turn)"] + lines


def c_attest(v: Verifier):
    if not v.rec.attests:
        raise Skip("the record holds no attestation stage (state/tx/attest/stage.json)")
    eth = v.sepolia()
    lines = []
    for st_dir, info in v.rec.attests:
        verdict = info.get("verdict") or {}
        bn, bh = verdict.get("block_number"), (verdict.get("block_hash") or "").lower()
        need(bn and bh, f"{st_dir}: no verdict block")
        blk, used = eth.agreed("eth_getBlockByNumber", hex(bn), False)
        need(blk and blk["hash"].lower() == bh, f"Sepolia block {bn} is {blk and blk['hash']}, not the verdict's {bh}")
        lines.append(f"Sepolia block {bn} = {bh[:18]}… at {', '.join(u.split('//')[1].split('/')[0] for u in used)}")
        state_root = unhex(blk["stateRoot"])
        # The record's eth_getProof, checked against that block's state root (no archive node needed).
        proofs = sorted(st_dir.parent.parent.glob("fetch/proofs/*/proof.json"))
        proven = None
        for pf in proofs:
            pj = load_json(pf) or {}
            cand = pj.get("result", pj) if isinstance(pj, dict) else None
            if isinstance(cand, dict) and cand.get("accountProof"):
                try:
                    proven = VS.proven_account(state_root, cand)
                    lines.append(f"{pf.relative_to(st_dir.parent.parent.parent)}: the account and storage proofs "
                                 f"verify against block {bn}'s state root")
                    break
                except ValueError as e:
                    raise Fail(f"{pf.name}: the proof does not verify against block {bn}'s state root: {e}")
        stmts = verdict.get("statements") or []
        for s in stmts:
            fct = s.get("fact") or {}
            if "slot" in fct:
                want = int(fct["value"], 16)
                key = "0x" + int(fct["slot"], 16).to_bytes(32, "big").hex()
                if proven is not None:
                    need(proven["slots"].get(key) == want, f"slot {fct['slot']}: proven {proven['slots'].get(key)}, "
                         f"the attestation says {want:#x}")
                    lines.append(f"storage {fct['storage'][:10]}… slot {int(fct['slot'], 16)} = {want:#x}: proven")
                else:
                    try:
                        got, used = eth.agreed("eth_getStorageAt", fct["storage"], fct["slot"], hex(bn))
                    except (Answer, Unavailable) as e:
                        raise Skip(f"no proof in the record and no endpoint serves state at block {bn}: {e}")
                    need(int(got, 16) == want, f"slot {fct['slot']}: Sepolia says {got}, the attestation {want:#x}")
                    lines.append(f"storage slot {int(fct['slot'], 16)} = {want:#x} at two endpoints")
            elif "storage_root" in fct and proven is not None:
                need(proven["codeHash"] == fct["code_hash"].lower(), "the account's code hash")
                lines.append(f"account {fct['account'][:10]}…: code hash and storage root proven")
        # The attestation transaction itself applied on LEZ, with its event.
        for s, i, m, r in v.rec.stage_txs:
            if s == "attest":
                got = v.tx(m["hash"])
                need(got and got[3] == "applied", f"the Attest transaction {m['hash'][:16]}… is not applied")
                lines.append(f"Attest {m['hash'][:16]}… applied in LEZ block {got[0]}")
    return lines


def c_finality(v: Verifier):
    """Each recorded LEZ transaction's block, read again now: Finalized, with the same hash."""
    v.ensure_scan()
    rows = [(m.get("hash"), r.get("block_hash")) for _s, _i, m, r in v.rec.stage_txs]
    rows += [(d.get("tx_hash"), None) for d in v.rec.daemon_txs]
    rows += [(h, None) for h in getattr(v, "bridge_lez_txs", [])]
    final, pending, lines = 0, [], []
    for h, bh in rows:
        if not h:
            continue
        got = v.tx(h)
        need(got, f"{h[:16]}…: in no scanned block")
        bid = got[0]
        raw = v.lez.block(bid, fresh=True)
        if raw is None:
            # the RPC serves no block there now: the sequencer is replacing its head (seen on 21 Dec), so not final yet
            pending.append(f"{h[:12]}… block {bid} not served now (head being replaced)")
            continue
        b = lez040.decode_block(raw)
        need(any(hx(t["hash"]) == h for t in b["transactions"]), f"{h[:16]}…: block {bid} no longer holds it")
        if bh:
            need(hx(b["header"]["hash"]) == bh, f"block {bid}'s hash changed since the record")
        if b["bedrock_status"] == "Finalized":
            final += 1
        else:
            pending.append(f"{h[:12]}… block {bid} {b['bedrock_status']}")
    lines.append(f"{final} of {final + len(pending)} recorded transactions in Finalized blocks (same hash as recorded)")
    if pending:
        raise Pending(lines[0] + "; not yet: " + ", ".join(pending[:20]))
    return lines


def c_l1(v: Verifier):
    v.ensure_scan()
    blocks = sorted({v.tx(m["hash"])[0] for _s, _i, m, _r in v.rec.stage_txs if m.get("hash") and v.tx(m["hash"])})
    if not blocks:
        raise Skip("no recorded LEZ transaction to look for on L1")
    lines, missing = [], []
    for bid in blocks[: v.a.l1_max]:
        o = v.explorer.find(bid)
        if o is None:
            missing.append(bid)
            continue
        ins = bytes.fromhex(o["content"]["inscription"])
        raw = v.lez.block(bid)
        need(ins[:-1] == raw[:-1], f"LEZ block {bid}: the L1 inscription (L1 height {o['height']}) is not the "
             "served block's bytes")
        lines.append(f"LEZ block {bid}: inscribed byte for byte at L1 height {o['height']} slot {o['slot']}, "
                     f"tx {o['transaction_hash'][:16]}…, signer {o['content']['signer'][:16]}…")
    if missing:
        raise Pending(f"{len(missing)} of {len(blocks[:v.a.l1_max])} blocks not yet found in the channel: "
                      f"{missing[:10]}; " + "; ".join(lines[:3]))
    return lines


# ---- the vault and the bridge (RFP-022) ------------------------------------------------------------------------------
def record_bridge(r: "Record") -> str | None:
    """The bridge program's header account (base58) named by the record: a `bridge` object's `header`, given in
    base58 (params/inputs.json) or as 32 bytes of hex (params/identity.json); else the vault's `bridgeHeader`."""
    for _path, b in r.values("bridge"):
        h = b.get("header") if isinstance(b, dict) else None
        if isinstance(h, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", h):
            return lez.b58encode(unhex(h))
        if isinstance(h, str) and re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", h):
            return h
    h = r.value("bridgeHeader")
    return lez.b58encode(unhex(h)) if isinstance(h, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", h) else None


def bridge_identity(v: Verifier) -> dict:
    """The run's Sepolia vault and LEZ bridge identity: the record's values, or the options'."""
    r = v.rec
    out = {"vault": v.a.vault or r.value("vault", "FERRATA_VAULT"),
           "bridge": v.a.bridge or r.value("bridgeHeaderB58", "bridge_account", "bridgeAccount") or record_bridge(r),
           "attestationRootId": r.value("attestationRootId"), "salt": r.value("salt"),
           "bedrockGenesisId": r.value("bedrockGenesisId") or "0x" + FORK_DIGEST,
           "lezConfigId": r.value("lezConfigId", "configId"), "bridgeHeader": r.value("bridgeHeader")}
    if isinstance(out["vault"], dict):
        out["vault"] = out["vault"].get("address")
    return out


def c_vault(v: Verifier):
    idn = bridge_identity(v)
    vault = idn["vault"]
    if not vault:
        raise Skip("the record names no vault (and no --vault)")
    eth = v.sepolia()
    code, used = eth.agreed("eth_getCode", vault, "latest")
    need(code and code != "0x", f"{vault}: no code")
    lines = [f"vault {vault}: {len(code) // 2 - 1:,} bytes of code, keccak {hx(keccak256(unhex(code)))[:16]}… "
             f"(equal at {len(used)} endpoints)"]
    w = lambda sig, *a: eth.word(vault, sig, *a)  # noqa: E731
    imm = {k: w(f"{k}()") for k in ("lezConfigId", "checkpointImageId", "releaseImageId", "genesisState",
                                     "deltaFloor", "mode", "verifier", "nMin", "tMin", "turnSeconds",
                                     "minReleaseDelay", "feeRecipient")}
    lines.append("immutables: " + ", ".join(f"{k} {imm[k][:18] if len(imm[k]) > 20 and int(imm[k], 16) > 1 << 64 else int(imm[k], 16)}"
                                            for k in imm))
    need(int(imm["mode"], 16) == 0, f"mode {int(imm['mode'], 16)}: not rule (A)")
    md = v.md
    need(imm["checkpointImageId"][2:] == md.get("checkpoint_lez040", {}).get("image_id"),
         f"checkpointImageId {imm['checkpointImageId']} is not checkpoint_lez040's (rule A, docs/image-ids.md)")
    need(imm["releaseImageId"][2:] == md.get("release_31", {}).get("image_id"),
         f"releaseImageId {imm['releaseImageId']} is not release_31's (docs/image-ids.md)")
    if v.a.expect_delta is not None:
        need(int(imm["deltaFloor"], 16) == v.a.expect_delta, f"deltaFloor {int(imm['deltaFloor'], 16)} s, expected "
             f"{v.a.expect_delta} s")
    slot2, _ = eth.agreed("eth_getStorageAt", vault, "0x2", "latest")
    need(int(slot2, 16) == int(imm["lezConfigId"], 16), "storage slot 2 is not lezConfigId")
    # lezConfigId recomputed: sha256("ferrata/config/v1" ‖ fork digest ‖ channel ‖ bridge header ‖ bridge image ‖
    # chain id ‖ vault ‖ attestation root id ‖ salt) (bridge/crates/ferrata-bridge-core/src/encoding.rs:166-181).
    bridge = idn["bridge"] or v.a.bridge
    bh = lez.b58decode(bridge) if bridge else (unhex(idn["bridgeHeader"]) if idn["bridgeHeader"] else None)
    need(bh is not None, "the record names no bridge program account (and no --bridge)")
    need(idn["attestationRootId"] and idn["salt"], "the record names no attestationRootId and salt (identity.json)")
    fork = unhex(v.a.fork_digest)
    pre = (b"ferrata/config/v1" + fork + unhex(CHANNEL) + bh + unhex(v.ids["ferrata_bridge"]["image_id"])
           + SEPOLIA_CHAIN.to_bytes(32, "big") + unhex(vault) + unhex(idn["attestationRootId"]) + unhex(idn["salt"]))
    cid = hashlib.sha256(pre).hexdigest()
    need(cid == imm["lezConfigId"][2:], f"lezConfigId {imm['lezConfigId']} ≠ {cid}, recomputed with fork digest "
         f"{v.a.fork_digest[:16]}…, channel 04…04, bridge {lez.b58encode(bh)}, image ferrata_bridge v0.4.1, chain "
         f"11155111, the vault, the attestation root id and salt")
    lines.append(f"lezConfigId recomputed (fork digest {v.a.fork_digest[:12]}…, channel 04…04, bridge "
                 f"{lez.b58encode(bh)[:10]}…, image {v.ids['ferrata_bridge']['image_id'][:12]}…, chain 11155111, the "
                 f"vault, attestation root {idn['attestationRootId'][:12]}…, salt): equal")
    # attestationRootId = H(attestation-root ‖ attestation program ‖ instance id), the bridge's tagged hash
    # (lez/bridge-wire/src/lib.rs BridgeConfig::attestation_root_id, DOMAIN "ferrata-lez/v1/bridge/"): the vault's
    # configuration names the very program and instance of the attestation record.
    try:
        prog, p, inst, _acct = v.instance_account()
        want = hashlib.sha256(b"ferrata-lez/v1/bridge/attestation-root" + p + unhex(inst)).hexdigest()
        need(want == idn["attestationRootId"].lower().removeprefix("0x"),
             f"attestationRootId {idn['attestationRootId']} is not H(attestation-root ‖ {prog} ‖ {inst[:16]}…) = {want}")
        lines.append(f"attestationRootId = H(attestation-root ‖ program {prog[:10]}… ‖ instance {inst[:12]}…): the "
                     f"vault trusts the records of the attestation record's instance")
    except Skip:
        lines.append("attestation instance not in this record: attestationRootId not bound to it")
    # The verifier: RISC Zero's Groth16 verifier 3.1.0 (the vault of 18 December 2026) or its own 3.2.0 (a vault deployed
    # since ADR 0070) behind its emergency stop (vault/script/check-verifier.sh).
    pins = json.loads((ROOT / "vault/script/params/verifier-31.json").read_text())
    stop = "0x" + imm["verifier"][-40:]
    g16 = "0x" + eth.word(stop, "verifier()")[-40:]
    sel = eth.word(g16, "SELECTOR()")[:10]
    release = {"0xe71e6620": "3.1.0", "0x2f34b762": "3.2.0"}.get(sel)
    need(release is not None, f"Groth16 verifier {g16}: SELECTOR {sel}, neither 3.1.0's 0xe71e6620 nor 3.2.0's 0x2f34b762")
    code_pin = pins["groth16CodeHash"] if release == "3.1.0" else json.loads(
        (ROOT / "vault/script/params/verifier-32.json").read_text())["groth16CodeHash"]
    gcode, _ = eth.agreed("eth_getCode", g16, "latest")
    need("0x" + hx(keccak256(unhex(gcode))) == code_pin.lower(), f"{g16}: not RISC Zero {release}'s code")
    scode, _ = eth.agreed("eth_getCode", stop, "latest")
    masked = scode.lower().replace(g16[2:].lower(), "00" * 20)
    need("0x" + hx(keccak256(unhex(masked))) == pins["stopMaskedCodeHash"].lower(), f"{stop}: not RISC Zero's stop")
    need(int(eth.word(stop, "owner()"), 16) == 0, f"{stop}: the emergency stop has an owner")
    need(int(eth.word(stop, "paused()"), 16) == 0, f"{stop}: the emergency stop is tripped")
    lines.append(f"verifier: RISC Zero Groth16 {release} at {g16} (selector {sel}, code hash as pinned in "
                 f"vault/script/params/verifier-{release[0]}{release[2]}.json) behind its emergency stop {stop} (no owner, not "
                 "tripped)" + ("; 3.1.0 accepts forged receipts since GHSA-q269-jqj2-29mg (15 December 2026): test tokens "
                               "only" if release == "3.1.0" else ""))
    v.vault_imm = imm
    v.vault_verifier = stop
    return lines


def sepolia_txs(v: Verifier) -> dict:
    """The record's 0x-prefixed 32-byte values that are Sepolia transactions: hash -> (receipt, tx)."""
    if hasattr(v, "_sep_txs"):
        return v._sep_txs
    eth = v.sepolia()
    out = {}
    # a record whose transactions.tsv has a `chain` column lists its Sepolia transactions there: look up only those
    listed = []
    for d in v.rec.dirs:
        if not (d / "transactions.tsv").is_file():
            continue
        rows = [ln.split("\t") for ln in (d / "transactions.tsv").read_text().splitlines()]
        if rows and rows[0] and rows[0][0] == "chain":
            listed += [r[3].lower().removeprefix("0x") for r in rows if len(r) > 3 and r[0] == "sepolia"
                       and re.fullmatch(r"0x[0-9a-fA-F]{64}", r[3])]
        else:
            # the return leg's driver lists Sepolia transactions only: time, step, hash, block, time, gas, status
            listed += [r[2].lower().removeprefix("0x") for r in rows if len(r) > 2
                       and re.fullmatch(r"0x[0-9a-fA-F]{64}", r[2])]
    if listed:
        hs = list(dict.fromkeys(listed))
    else:
        # values found only in fetched chain data (beacon and execution blocks, proofs: state/fetch/) are not the run's
        hs = [h for h, ctx in v.rec.hex64x.items() if not all("fetch/" in c for c in ctx)]
    for h in hs[: v.a.max_sepolia]:
        try:
            rc, _ = eth.first("eth_getTransactionReceipt", "0x" + h)
        except (Unavailable, Answer):
            continue
        if rc:
            tx, _ = eth.first("eth_getTransactionByHash", "0x" + h)
            out["0x" + h] = (rc, tx)
    v._sep_txs = out
    return out


EVENTS = {
    # FerrataVault.sol:373 (FerrataVaultV040 inherits it): depositor and token indexed
    "Deposit": ("Deposit(address,uint64,uint64,address,uint256,bytes32)",),
    "CandidateSubmitted": ("CandidateSubmitted(bytes32,bytes32,bytes32,uint64,uint64,bool,uint256,uint64,bytes32,"
                           "uint32,uint32)",),
    "Release": ("Release(bytes32,address,address,uint256,address,uint256,bytes32)",),
}


def c_deposits(v: Verifier):
    idn = bridge_identity(v)
    if not idn["vault"]:
        raise Skip("no vault in the record")
    txs = sepolia_txs(v)
    vault = idn["vault"].lower()
    deps = []
    # FerrataVault.sol:684 deposit(address,uint8,bytes32,uint64), :705 depositETH(uint8,bytes32,uint64); the event :373
    sels = {"0x" + selector("deposit(address,uint8,bytes32,uint64)"), "0x" + selector("depositETH(uint8,bytes32,uint64)")}
    t_dep = "0x" + hx(keccak256(EVENTS["Deposit"][0].encode()))
    for h, (rc, tx) in txs.items():
        if (tx.get("to") or "").lower() != vault:
            continue
        if tx["input"][:10] in sels or any(lg["address"].lower() == vault and lg["topics"][:1] == [t_dep]
                                           for lg in rc["logs"]):
            deps.append((h, rc, tx))
    if not deps:
        raise Pending("no deposit transaction to the vault found among the record's Sepolia transactions")
    lines = []
    for h, rc, tx in deps:
        need(int(rc["status"], 16) == 1, f"deposit {h[:18]}… reverted")
        evs = [lg for lg in rc["logs"] if lg["address"].lower() == vault and lg["topics"][:1] == [t_dep]]
        need(evs, f"deposit {h[:18]}…: no Deposit event of the vault")
        d = abi_words(evs[0]["data"])  # index, leafIndex, amount, commitment (depositor, token: topics)
        lines.append(f"deposit {h[:18]}… block {int(rc['blockNumber'], 16)}: status 1; Deposit leaf {int(d[1], 16)}, "
                     f"token 0x{evs[0]['topics'][2][-40:]}, amount {int(d[2], 16)} units, commitment {d[3][:18]}…")
    return lines


def lez_bridge_txs(v: Verifier):
    idn = bridge_identity(v)
    if not idn["bridge"]:
        raise Skip("the record names no bridge program account (and no --bridge)")
    v.ensure_scan()
    bp = lez.b58decode(idn["bridge"])
    out = []
    for h in v.rec.hex64:
        got = v.index.get(h)
        if not got:
            continue
        bid, pos, tx, oc, _b = got
        acts = [a["program_account_id"] for a in tx["public_context"]["actors"]]
        root = tx.get("root")
        to_bridge = (root and root["to"]["program_account_id"] == bp) or bp in acts
        out.append({"hash": h, "block": bid, "pos": pos, "tx": tx, "outcome": oc, "bridge": bool(to_bridge),
                    "kind": tx["kind"], "files": v.rec.hex64[h]})
    v.bridge_lez_txs = [t["hash"] for t in out]
    return sorted(out, key=lambda t: (t["block"], t["pos"]))


def c_bridge_lez(v: Verifier):
    txs = lez_bridge_txs(v)
    if not txs:
        raise Pending("no LEZ transaction of the bridge record found in the scanned blocks")
    lines, nulls = [], {}
    for t in txs:
        acts = t["tx"].get("execution", {}).get("private_actions", []) if t["kind"] == "PrivacyPreserving" else []
        for a in acts:
            nulls.setdefault(hx(a["nullifier"]), []).append(t["hash"])
        lines.append(f"{t['hash'][:16]}… block {t['block']} #{t['pos']} {t['kind']} {t['outcome']}"
                     f"{' (bridge program)' if t['bridge'] else ''}: {len(acts)} private actions; named in "
                     f"{', '.join(sorted(set(t['files'])))[:80]}")
    # A bridge transaction the record itself records as refused (a ferrata-day1 stage whose result is `refused`: one sent
    # to be refused, testnet041-freezes-2's burn while burns are frozen) is reverted on chain; `recorded-txs` holds it to
    # that recorded outcome. Every other bridge transaction must be applied.
    refused = {(m.get("hash") or "").lower() for _s, _i, m, r in v.rec.stage_txs if r.get("status") == "refused"}
    bad = [t for t in txs if t["bridge"] and t["outcome"] != "applied" and not (t["hash"] in refused and t["outcome"] == "reverted")]
    need(not bad, "bridge transactions not applied: " + ", ".join(t["hash"][:16] for t in bad))
    n_refused = sum(1 for t in txs if t["bridge"] and t["hash"] in refused and t["outcome"] == "reverted")
    # every nullifier of the run's private transactions appears in exactly one transaction of the scanned chain
    seen = {}
    for h, (bid, pos, tx, oc, _b) in v.index.items():
        if tx["kind"] == "PrivacyPreserving" and oc == "applied":
            for a in tx["execution"]["private_actions"]:
                seen.setdefault(hx(a["nullifier"]), []).append(h)
    dup = {n: hs for n, hs in nulls.items() if len(seen.get(n, [])) != 1}
    need(not dup, f"nullifiers spent more than once (or not at all) in blocks {v.scanned}: {list(dup)[:4]}")
    each = "each applied" + (f", but {n_refused} the records name as refused, reverted as named" if n_refused else "")
    lines.insert(0, f"{len(txs)} LEZ transactions named by the records read again, {sum(t['bridge'] for t in txs)} of "
                    f"them to the bridge program ({each}); {len(nulls)} nullifiers of their private actions, "
                    f"each spent exactly once in the scanned blocks {v.scanned[0]}–{v.scanned[1]}")
    return lines


def c_seals(v: Verifier):
    """Each recorded (seal, journal) of the return leg verified by the vault's own verifier through eth_call; the seal
    equal to the one sent on chain where the record names its Sepolia transaction; a changed seal refused (control)."""
    idn = bridge_identity(v)
    if not idn["vault"]:
        raise Skip("no vault in the record")
    eth = v.sepolia()
    if not hasattr(v, "vault_imm"):
        c_vault(v)
    pairs = []
    for rel, j in v.rec.jsons:
        def walk(o, path=""):
            if isinstance(o, dict):
                if isinstance(o.get("seal"), str) and isinstance(o.get("journal"), str):
                    pairs.append((f"{rel}{path}", o))
                for k, x in o.items():
                    walk(x, f"{path}.{k}")
            elif isinstance(o, list):
                for i, x in enumerate(o):
                    walk(x, f"{path}[{i}]")
        walk(j)
    # the return leg's record keeps each proof's seal and journal as files: proofs/<name>/seal.hex, journal.hex (the
    # checkpoints) and proofs/release/<burn>.seal.hex, <burn>.journal.hex (the releases)
    for d in v.rec.dirs:
        for sp in sorted(d.rglob("*seal.hex")):
            jp = sp.with_name(sp.name[:-len("seal.hex")] + "journal.hex")
            if jp.is_file():
                pre = sp.name[:-len(".seal.hex")] if sp.name != "seal.hex" else ""
                pairs.append((str(sp.parent.relative_to(d.parent)) + (f"/{pre}" if pre else ""),
                              {"seal": "0x" + sp.read_text().strip().removeprefix("0x"),
                               "journal": "0x" + jp.read_text().strip().removeprefix("0x")}))
    if not pairs:
        raise Pending("the record holds no seal and journal yet (the return leg's checkpoint and releases)")
    sent = sepolia_txs(v)
    calldata_seals = {}
    for h, (rc, tx) in sent.items():
        inp = unhex(tx.get("input", "0x"))
        if len(inp) > 4 + 96:
            # every head word: a static struct argument (the Checkpoint) puts the seal's offset far down the head
            for k in range(0, min(64, (len(inp) - 4) // 32)):
                try:
                    s = abi_bytes_arg(inp, k)
                except (ValueError, IndexError):
                    continue
                if 200 <= len(s) <= 2000:
                    calldata_seals[s.hex()] = h
    lines = []
    for where, o in pairs:
        journal = unhex(o["journal"])
        dig = "0x" + hashlib.sha256(journal).hexdigest()
        words = len(journal) // 32
        image = v.vault_imm["checkpointImageId"] if words in (17, 18) else v.vault_imm["releaseImageId"]
        kind = "checkpoint" if words in (17, 18) else "release"
        try:
            eth.call(v.vault_verifier, verify_call(o["seal"], image, dig))
        except Answer as e:
            raise Fail(f"{where}: the verifier refuses the {kind} seal: {e}")
        bad = o["seal"][:-2] + ("00" if o["seal"][-2:] != "00" else "01")
        try:
            eth.call(v.vault_verifier, verify_call(bad, image, dig))
            raise Fail(f"{where}: the verifier accepts a changed seal (control failed)")
        except Answer:
            pass
        on_chain = calldata_seals.get(o["seal"].lower().removeprefix("0x"))
        if kind == "checkpoint":
            jw = abi_words("0x" + journal.hex())
            need(jw[2][-40:] == idn["vault"].lower()[2:], f"{where}: the journal names another vault")
            need(jw[3][2:] == v.vault_imm["lezConfigId"][2:], f"{where}: the journal names another configuration")
        lines.append(f"{where}: {kind} seal ({len(unhex(o['seal']))} B) verified by {v.vault_verifier} for image "
                     f"{image[:12]}…, journal {words} words; a changed seal refused"
                     + (f"; sent in Sepolia tx {on_chain[:18]}…" if on_chain else "; its Sepolia tx not in the record"))
    return lines


def c_releases(v: Verifier):
    idn = bridge_identity(v)
    if not idn["vault"]:
        raise Skip("no vault in the record")
    sent = sepolia_txs(v)
    t_rel = "0x" + hx(keccak256(EVENTS["Release"][0].encode()))
    t_cand = "0x" + hx(keccak256(EVENTS["CandidateSubmitted"][0].encode()))
    vault = idn["vault"].lower()
    rel, cand, lines = [], [], []
    for h, (rc, tx) in sent.items():
        for lg in rc["logs"]:
            if lg["address"].lower() != vault:
                continue
            if lg["topics"][0] == t_rel:
                rel.append((h, rc, lg))
            if lg["topics"][0] == t_cand:
                cand.append((h, rc, lg))
    for h, rc, lg in cand:
        lines.append(f"CandidateSubmitted in {h[:18]}… block {int(rc['blockNumber'], 16)}: new state "
                     f"{lg['topics'][1][:18]}…")
    eth = v.sepolia()
    for h, rc, lg in rel:
        null = lg["topics"][1]
        used = int(eth.word(idn["vault"], "nullifierUsed(bytes32)", null), 16)
        need(used == 1, f"release {h[:18]}…: nullifier {null[:18]}… not spent on the vault")
        w = abi_words(lg["data"])
        lines.append(f"Release in {h[:18]}… block {int(rc['blockNumber'], 16)}: {int(w[0], 16)} to "
                     f"0x{lg['topics'][3][-40:]}, nullifier {null[:18]}… spent")
    if not cand and not rel:
        raise Pending("no checkpoint candidate or release among the record's Sepolia transactions yet")
    if cand and not rel:
        raise Pending("checkpoint submitted, no release yet: " + "; ".join(lines))
    return lines


# ---- main ------------------------------------------------------------------------------------------------------------
def main(argv=None) -> int:
    ep = json.loads((ROOT / "scripts/pubnet-endpoints.json").read_text())["sepolia"]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records", nargs="+", help="record folders: e2e/runs/testnet041-1 and/or testnet041-bridge-1")
    ap.add_argument("--lez", default=LEZ_URL, help=f"the LEZ testnet's JSON-RPC (default {LEZ_URL})")
    ap.add_argument("--sepolia-rpc", action="append", default=[], metavar="URL",
                    help="a Sepolia JSON-RPC; give two or more (default: scripts/pubnet-endpoints.json's)")
    ap.add_argument("--beacon", action="append", default=[], metavar="URL",
                    help="a Sepolia beacon API; give three (default: Lodestar, publicnode, ethpandaops)")
    ap.add_argument("--explorer", default=EXPLORER, help="the Logos Blockchain explorer's API")
    ap.add_argument("--zone", default=ZONE_ID, help="the expected zone id (the record's run.json wins)")
    ap.add_argument("--fork-digest", default=FORK_DIGEST, help="the Logos Blockchain network's fork digest")
    ap.add_argument("--vault", help="the Sepolia vault (the bridge record's wins)")
    ap.add_argument("--bridge", help="the bridge program's account, base58 (the bridge record's wins)")
    ap.add_argument("--program", help="the attestation program's account, base58 (the record's wins)")
    ap.add_argument("--expect-delta", type=int, default=None, help="the vault's expected deltaFloor in seconds "
                    "(the run's: 39660)")
    ap.add_argument("--from-block", type=int, help="first LEZ block to scan (default: the record's first, less --margin)")
    ap.add_argument("--to-block", type=int, help="last LEZ block to scan (default: the head)")
    ap.add_argument("--margin", type=int, default=0, help="blocks to scan before the record's first")
    ap.add_argument("--rate", type=float, default=2.0, help="requests a second per host (default 2)")
    ap.add_argument("--cache", default=os.environ.get("VERIFY041_CACHE") or str(ROOT / ".scratch/verify-testnet041"),
                    help="where finalized LEZ blocks are cached (default .scratch/verify-testnet041)")
    ap.add_argument("--l1-max", type=int, default=40, help="at most this many LEZ blocks looked up on L1")
    ap.add_argument("--max-sepolia", type=int, default=400, help="at most this many record values looked up on Sepolia")
    ap.add_argument("--only", action="append", default=[], help="run only these check ids (repeatable)")
    ap.add_argument("--skip", action="append", default=[], help="skip these check ids (repeatable)")
    ap.add_argument("--no-r0vm", action="store_true", help="do not recompute the program's image id with r0vm")
    ap.add_argument("--r0vm", help="RISC Zero's r0vm 3.1.0 (default: on PATH, or $RISC0_SERVER_PATH)")
    ap.add_argument("--binaries", help="a folder with ferrata_lez.bin and ferrata_bridge.bin as "
                    "scripts/reproduce-image-ids.sh builds them: the chain's ELF is rebuilt into each and r0vm --id run")
    ap.add_argument("--allow-two-beacons", action="store_true", help="accept 2 of 3 beacon providers")
    ap.add_argument("--local", action="store_true", help="a local rehearsal zone (no public-network expectations)")
    ap.add_argument("--strict", action="store_true", help="PENDING and SKIP count as failures")
    ap.add_argument("--json", metavar="FILE", help="write the results as JSON")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    global PACE
    PACE = Pacer(a.rate)
    a.sepolia_rpc = a.sepolia_rpc or ep["rpc"][:3]
    a.beacon = a.beacon or ep["beacon"][:3]
    rec = Record(a.records)
    v = Verifier(a, rec)
    print(f"verify-testnet041 {now_utc()}: records {', '.join(str(d) for d in rec.dirs)}")
    print(f"  LEZ {a.lez}; Sepolia {', '.join(a.sepolia_rpc)}; beacons {', '.join(a.beacon)}; explorer {a.explorer}")
    print(f"  at most {a.rate} requests a second per host; LEZ block cache {a.cache}\n")
    prog = rec.run.get("program") or a.program
    bridge = bridge_identity(v)["bridge"]
    checks = [
        ("network", "The endpoint is the public LEZ v0.4.1 testnet: its zone, channel and privacy circuit", "public",
         lambda: c_network(v)),
    ]
    if prog:
        checks.append(("program", "The attestation program: header immutable, image id = the v0.4.1 row, the bytes "
                                  "on chain = the reproducible binary", "program",
                       lambda: c_program(v, "attestation program", prog, "ferrata_lez")))
    if bridge:
        checks.append(("bridge-program", "The bridge program: header immutable, image id = the v0.4.1 row, the "
                                         "bytes on chain = the reproducible binary", "bridge-program",
                       lambda: c_program(v, "bridge program", bridge, "ferrata_bridge")))
    if rec.stage_txs or rec.daemon_txs:
        checks.append(("recorded-txs", "Every recorded LEZ transaction is in a block, at the recorded block, with "
                                       "the recorded outcome and signers", "updates", lambda: c_recorded_txs(v)))
    if rec.run.get("instance") or rec.instance:
        checks += [
            ("config", "The instance's configuration on chain = what three beacon providers serve; its id "
                       "recomputed", "config", lambda: c_config(v)),
            ("checkpoint", "The bootstrap checkpoint: canonical and finalized at three beacon providers", "config",
             lambda: c_checkpoint(v)),
            ("updates", "Every update on the instance applied; the instance's counter and finalized slot = the "
                        "chain's applied updates", "updates", lambda: c_updates(v)),
            ("roots", "Each applied update's finalized root = a public beacon provider's canonical root", "roots",
             lambda: c_roots(v)),
            ("attestation", "Each attestation's values = Sepolia's state at that block (the record's proof checked "
                            "against the block's state root from two endpoints)", "attest", lambda: c_attest(v)),
        ]
    if bridge_identity(v)["vault"] or bridge:
        checks += [
            ("vault", "The vault: code, immutables, lezConfigId recomputed (fork digest, bridge, image), rule (A), "
                      "deltaFloor, release program, verifier", "vault", lambda: c_vault(v)),
            ("deposits", "The deposits: Sepolia transactions to the vault, each succeeded", "deposits",
             lambda: c_deposits(v)),
            ("bridge-lez", "The claims, the transfer and the burns on LEZ: applied; every nullifier spent exactly "
                           "once", "claims", lambda: c_bridge_lez(v)),
            ("seals", "The checkpoint's and the releases' seals verified by the vault's verifier (eth_call); a "
                      "changed seal refused", "checkpoint", lambda: c_seals(v)),
            ("releases", "The checkpoint candidate and the releases on the vault: events, nullifiers spent",
             "releases", lambda: c_releases(v)),
        ]
    checks += [
        ("finality", "Each recorded LEZ transaction's block is now Finalized, with its recorded hash", "finality",
         lambda: c_finality(v)),
        ("l1-inscription", "Each LEZ block of the run is inscribed byte for byte in channel 04…04 on the Logos "
                           "Blockchain (its explorer)", "l1", lambda: c_l1(v)),
    ]
    only = {c.strip() for o in a.only for c in o.split(",") if c.strip()}
    skip = {c.strip() for o in a.skip for c in o.split(",") if c.strip()}
    known = {c[0] for c in checks}
    unknown = (only | skip) - known
    if unknown:
        print(f"unknown check ids: {', '.join(sorted(unknown))} (this record's checks: {', '.join(c[0] for c in checks)})",
              file=sys.stderr)
        return 2
    selected = [c for c in checks if (not only or c[0] in only) and c[0] not in skip]
    if not selected:
        print("no check selected (--only/--skip)", file=sys.stderr)
        return 2
    for cid, title, fam, fn in selected:
        run_check(cid, title, fam, fn, a.verbose)
    n = {s: sum(1 for r in RESULTS if r["status"] == s) for s in ("PASS", "FAIL", "PENDING", "SKIP")}
    reads = ", ".join(f"{h} {c}" for h, c in sorted(PACE.count.items()))
    print(f"\n{len(RESULTS)} checks: {n['PASS']} PASS, {n['FAIL']} FAIL, {n['PENDING']} PENDING, {n['SKIP']} SKIP")
    print(f"requests by host: {reads}")
    if v.lez.halvings:
        print(f"LEZ block ranges halved {len(v.lez.halvings)} times (the response cap): "
              + "; ".join(f"[{x}, {y}] {e[:60]}" for x, y, e in v.lez.halvings[:5]))
    if a.json:
        Path(a.json).write_text(json.dumps({"checked_utc": now_utc(), "records": [str(d) for d in rec.dirs],
                                            "endpoints": {"lez": a.lez, "sepolia": a.sepolia_rpc, "beacon": a.beacon,
                                                          "explorer": a.explorer},
                                            "requests": PACE.count, "bytes": PACE.bytes,
                                            "lez_range_halvings": v.lez.halvings, "results": RESULTS}, indent=1) + "\n")
    if n["FAIL"] or (a.strict and (n["PENDING"] or n["SKIP"])):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
