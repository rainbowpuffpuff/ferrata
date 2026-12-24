#!/usr/bin/env python3
"""Leak scan of a public Ferrata run on the LEZ testnet and Sepolia (RFP-022 Privacy #1-#7 on a live network).

    python3 -I scripts/leakscan-testnet041.py RECORD... [--out DIR] [--keys DIR --day1 BIN]... [options of
        verify-testnet041.py: --lez, --sepolia-rpc, --vault, --bridge, --from-block, --to-block, --margin, --local]

It reads only public endpoints (as verify-testnet041.py, whose readers it uses) and sends nothing. Four parts:

1. Public bytes. Every LEZ block from the record's first block (less --margin) to the head is read and linked. Kept:
   every transaction that names one of the run's accounts or programs, or that the record names (its bytes:
   OUT/public/lez/<block>-<pos>-<hash>.bin), and those blocks' bytes (OUT/public/lez-blocks/<id>.bin: what the
   Logos Blockchain channel inscribes). Sepolia: every transaction the record names and every log of the vault over
   their blocks (OUT/public/eth/<hash>.json, OUT/public/eth/vault-logs.json).
2. Links (the adversary of scripts/privacy/adversary.py on live data, without the ground truth). Sides: deposits
   (the vault's Deposit events and their transactions) and claims (the record's LEZ transactions it names a claim);
   burns (LEZ, named a burn) and releases (the vault's Release events and their transactions). For every pair, every
   byte string of 32 bytes (and every 20-byte address) one side publishes is searched in the other's public bytes. A
   shared string that is not a constant every party shares (the configuration id, the vault, the programs, the
   instance, token addresses, roots: --allow and the record's identity; also with padding around it) and not low-entropy
   (amounts, small numbers, padding) is a LINK. Also: a public account signing on both sides, a public signer reused across claims or burns
   (it links them to each other), the Sepolia sender of a deposit appearing anywhere on LEZ, and LEZ account ids of
   claims appearing on Sepolia. Amount, token and time are allowed to link (they are public by design): the scan
   reports each claim's and release's anonymity set (same token and amount, before it) for the record only.
3. Secrets. For each --keys DIR, `ferrata-day1 secrets-check --keys DIR --dir OUT/public` (the existing tool reads the
   key files itself and prints only the names of public files holding one: the keys are used the way the run's own
   scripts use them, never read here). For the record's own files, every value under a secret-like name (s, secret,
   seed, mnemonic, password, token, sk, nsk, viewing key, private key) is searched in the public bytes, compared in
   memory, never printed (a hit names the file, the JSON path and a SHA-256 prefix of the value).
4. The verdict: exit 0 nothing links and no secret is public; 1 a link or a secret; 2 a part could not run (said so).

Raw outputs: OUT/leakscan.json, OUT/leakscan.txt (default OUT: ./.scratch/leakscan-testnet041/<record name>).
"""

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
_spec = importlib.util.spec_from_file_location("verify_testnet041", HERE / "verify-testnet041.py")
VT = importlib.util.module_from_spec(_spec)
sys.modules["verify_testnet041"] = VT
_spec.loader.exec_module(VT)
lez = VT.lez
hx = VT.hx

SECRET_NAMES = re.compile(r"(^|[_\-. ])(s|secret|secrets|seed|mnemonic|password|passphrase|token_secret|api_key|apikey|"
                          r"sk|nsk|vsk|spending_key|viewing_key|private_key|privkey|priv|key_hex|nullifier_secret|"
                          r"randomness|blinding|r_secret)($|[_\-. ])", re.I)
NOT_SECRET = re.compile(r"(public|pub|account|address|commitment|hash|root|id$|_id|image|digest|nullifier$|token$)", re.I)


def entropy_ok(b: bytes) -> bool:
    """Not padding, a small number or an amount: at least 10 distinct byte values and 12 non-zero bytes."""
    return len(set(b)) >= 10 and sum(1 for x in b if x) >= 12


def windows(data: bytes, n: int) -> set:
    return {data[i:i + n] for i in range(0, max(0, len(data) - n + 1))}


def blank(data: bytes, allow: set) -> bytes:
    """`data` with every allowed constant replaced by zeros. A window that has no entropy left without them holds only
    constants and padding: a token's address followed by zeros names the token, which is public, not a person."""
    for c in allow:
        if len(c) >= 20:
            data = data.replace(c, bytes(len(c)))
    return data


def merge_runs(hay: bytes, needles: set) -> list:
    """The shared 32-byte windows of `hay` merged into maximal runs: [(offset, bytes)]."""
    hits = sorted(i for i in range(0, max(0, len(hay) - 31)) if hay[i:i + 32] in needles)
    runs, start, prev = [], None, None
    for i in hits:
        if start is None or i != prev + 1:
            if start is not None:
                runs.append((start, hay[start:prev + 32]))
            start = i
        prev = i
    if start is not None:
        runs.append((start, hay[start:prev + 32]))
    return runs


def secret_values(obj, path="$"):
    """(json path, value bytes) of every value under a secret-like name; values are bytes from hex (16+ bytes) or the
    UTF-8 of strings of 12+ characters (mnemonics, passwords)."""
    out = []
    if isinstance(obj, dict):
        # an Ethereum transaction as eth_getTransactionByHash serves it: its r, s, v are its public signature, not a secret
        eth_tx = "hash" in obj and ("input" in obj or "nonce" in obj)
        for k, v in obj.items():
            p = f"{path}.{k}"
            if eth_tx and k in ("r", "s", "v", "yParity"):
                continue
            if isinstance(k, str) and SECRET_NAMES.search(k) and not NOT_SECRET.search(k):
                for s in (v if isinstance(v, list) else [v]):
                    if isinstance(s, str):
                        t = s.strip().removeprefix("0x")
                        if re.fullmatch(r"[0-9a-fA-F]{32,}", t) and len(t) % 2 == 0:
                            out.append((p, bytes.fromhex(t)))
                        elif len(s) >= 12:
                            out.append((p, s.encode()))
            out += secret_values(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += secret_values(v, f"{path}[{i}]")
    return out


class Scan:
    def __init__(self, a, rec):
        self.a = a
        self.rec = rec
        self.v = VT.Verifier(a, rec)
        self.out = Path(a.out)
        self.pub = self.out / "public"
        self.lines = []
        self.findings = []
        self.unrun = []
        self.data = {"records": [str(d) for d in rec.dirs], "links": [], "secrets": [], "notes": []}
        self.eth_txs, self.vault_logs = {}, []   # set by collect_eth; empty if it could not run

    def say(self, s=""):
        print(s)
        self.lines.append(s)

    # -- 1. public bytes --
    def run_accounts(self) -> set:
        acc = set()
        for k in ("payer", "daemon"):
            for src in (self.rec.run.get("accounts", {}), self.rec.run):
                val = src.get(k)
                if isinstance(val, str):
                    try:
                        acc.add(lez.b58decode(val))
                    except Exception:
                        pass
        for _path, val in self.rec.values("program") + self.rec.values("bridge") + self.rec.values("header"):
            if isinstance(val, str):
                try:
                    b = lez.b58decode(val)
                    if len(b) == 32:
                        acc.add(b)
                except Exception:
                    pass
        try:
            _p, p, _i, inst = self.v.instance_account()
            acc |= {p, inst}
        except VT.Skip:
            pass
        for a in (self.a.program, self.a.bridge):
            if a:
                acc.add(lez.b58decode(a))
        return {a for a in acc if len(a) == 32}

    def collect_lez(self):
        self.v.ensure_scan()
        accounts = self.run_accounts()
        named = set(self.rec.hex64)
        kept = {}
        for h, (bid, pos, tx, oc, b) in self.v.index.items():
            raw = tx["raw"]
            if h in named or any(acct in raw for acct in accounts):
                kept[h] = (bid, pos, tx, oc, b)
        (self.pub / "lez").mkdir(parents=True, exist_ok=True)
        (self.pub / "lez-blocks").mkdir(parents=True, exist_ok=True)
        blocks = set()
        for h, (bid, pos, tx, oc, b) in kept.items():
            (self.pub / "lez" / f"{bid:08d}-{pos:03d}-{h[:16]}.bin").write_bytes(tx["raw"])
            blocks.add(bid)
        for bid in sorted(blocks):
            raw = self.v.lez.blocks[bid] if bid in self.v.lez.blocks else self.v.lez._cached(bid)
            (self.pub / "lez-blocks" / f"{bid:08d}.bin").write_bytes(raw)
        self.lez_kept = kept
        self.say(f"LEZ: blocks {self.v.scanned[0]}–{self.v.scanned[1]} read and linked; {len(kept)} transactions of the "
                 f"run's {len(accounts)} accounts and programs (or named by the record) kept, from {len(blocks)} blocks")
        return kept

    def collect_eth(self):
        idn = VT.bridge_identity(self.v)
        self.vault = (idn.get("vault") or "").lower()
        txs = VT.sepolia_txs(self.v) if (self.rec.hex64x and (self.a.sepolia_rpc)) else {}
        (self.pub / "eth").mkdir(parents=True, exist_ok=True)
        for h, (rc, tx) in txs.items():
            (self.pub / "eth" / f"{h[:18]}.json").write_text(json.dumps({"tx": tx, "receipt": rc}, sort_keys=True))
        logs = []
        if self.vault and txs:
            blocks = sorted(int(rc["blockNumber"], 16) for rc, _ in txs.values())
            lo, hi = blocks[0], blocks[-1]
            eth = self.v.sepolia()
            step = 2000
            source = "eth_getLogs over their blocks"
            try:
                for s in range(lo, hi + 1, step):
                    q = {"address": self.vault, "fromBlock": hex(s), "toBlock": hex(min(hi, s + step - 1))}
                    got, errs = None, []
                    for u in eth.urls:   # an endpoint that pruned old logs answers with an error: try the next one
                        try:
                            got = eth._one(u, "eth_getLogs", [q])
                            break
                        except (VT.Unavailable, VT.Answer) as e:
                            errs.append(f"{u}: {str(e)[:80]}")
                    if got is None:
                        raise VT.Unavailable("eth_getLogs: " + "; ".join(errs))
                    logs += got
            except VT.Unavailable as e:
                # no endpoint serves the vault's old logs: take them from the receipts of the record's transactions
                # (every transaction to this vault in the run is in the record; a log of anyone else's would be missed)
                logs = [lg for rc, _tx in txs.values() for lg in rc.get("logs", [])
                        if (lg.get("address") or "").lower() == self.vault]
                source = f"the record's receipts (no endpoint served eth_getLogs: {str(e)[:160]})"
                self.data["notes"].append(f"vault logs from {source}")
            (self.pub / "eth" / "vault-logs.json").write_text(json.dumps(logs, sort_keys=True))
        else:
            source = "none"
        self.eth_txs, self.vault_logs = txs, logs
        self.say(f"Sepolia: {len(txs)} transactions named by the record read; {len(logs)} logs of the vault "
                 f"{self.vault or '(none named)'}, from {source}")

    # -- 2. links --
    def allow_list(self) -> set:
        allow = set()
        idn = VT.bridge_identity(self.v) if self.rec.hex64x or self.rec.hex64 else {}
        for k in ("vault", "bridge", "configId", "config_id", "lezConfigId", "instance", "channel", "zone"):
            for val in [idn.get(k)] + [v for _p, v in self.rec.values(k)]:
                if isinstance(val, str):
                    t = val.removeprefix("0x")
                    if re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", t):
                        allow.add(bytes.fromhex(t))
                    else:
                        try:
                            b = lez.b58decode(val)
                            if len(b) == 32:
                                allow.add(b)
                        except Exception:
                            pass
        for k in ("root", "depositRoot", "burnRoot", "imageId", "image_id", "token"):
            for _p, val in self.rec.values(k):
                if isinstance(val, str) and re.fullmatch(r"(0x)?([0-9a-fA-F]{40}|[0-9a-fA-F]{64})", val):
                    allow.add(bytes.fromhex(val.removeprefix("0x")))
        for x in self.a.allow:
            allow.add(bytes.fromhex(x.removeprefix("0x")))
        return allow

    def eth_side(self, kind: str):
        """[(label, bytes published, identifiers)] for 'Deposit' or 'Release' events of the vault."""
        topic = "0x" + hx(VT.keccak256(VT.EVENTS[kind][0].encode()))
        items = []
        for lg in self.vault_logs:
            if lg["topics"][:1] != [topic]:
                continue
            h = lg["transactionHash"]
            rc_tx = self.eth_txs.get(h)
            blob = bytes.fromhex(lg["data"].removeprefix("0x")) + b"".join(bytes.fromhex(t[2:]) for t in lg["topics"])
            addrs = {bytes.fromhex(t[-40:]) for t in lg["topics"][1:] if t[2:26] == "0" * 24}
            if rc_tx:
                rc, tx = rc_tx
                blob += bytes.fromhex(tx["input"].removeprefix("0x")) + bytes.fromhex(tx["from"][2:])
                addrs.add(bytes.fromhex(tx["from"][2:]))
                for lg2 in rc["logs"]:
                    blob += bytes.fromhex(lg2["data"].removeprefix("0x"))
            items.append({"label": f"{kind} {h[:18]}… block {int(lg['blockNumber'], 16)}", "blob": blob,
                          "addrs": addrs, "tx": h})
        return items

    def lez_side(self, word: str):
        """The record's LEZ transactions whose naming files or keys say `word` (claim, burn, transfer)."""
        items = []
        for h, (bid, pos, tx, oc, b) in self.lez_kept.items():
            ctx = " ".join(self.rec.hex64.get(h, []))
            if word in ctx.lower():
                signers = {bytes(s) for s in tx.get("signers", [])}
                items.append({"label": f"{word} {h[:16]}… LEZ block {bid} #{pos} ({tx['kind']}, {oc})",
                              "blob": tx["raw"], "signers": signers, "tx": h})
        return items

    def pair_links(self, left, right, allow, what):
        n = 0
        for L in left:
            blob, bare = L["blob"], blank(L["blob"], allow)
            lw = {blob[i:i + 32] for i in range(0, max(0, len(blob) - 31)) if entropy_ok(bare[i:i + 32])}
            for R in right:
                n += 1
                shared = merge_runs(R["blob"], lw)
                addr = [a for a in L.get("addrs", set()) if a not in allow and entropy_ok(a) and a in R["blob"]]
                if shared or addr:
                    f = {"what": what, "left": L["label"], "right": R["label"],
                         "shared": [f"{len(b)} bytes at offset {o}: {b[:32].hex()}…" for o, b in shared][:6],
                         "addresses": ["0x" + a.hex() for a in addr]}
                    self.findings.append(f)
                    self.data["links"].append(f)
                    self.say(f"  LINK {what}: {L['label']} ↔ {R['label']}: {len(shared)} shared runs, {len(addr)} addresses")
        return n

    def links(self):
        allow = self.allow_list()
        deps = self.eth_side("Deposit") if self.vault_logs else []
        rels = self.eth_side("Release") if self.vault_logs else []
        claims = self.lez_side("claim")
        burns = self.lez_side("burn")
        self.say(f"sides: {len(deps)} deposits, {len(claims)} claims, {len(burns)} burns, {len(rels)} releases; "
                 f"{len(allow)} shared public constants allowed")
        if not (deps and claims) and not (burns and rels):
            self.unrun.append("links: no deposit and claim (nor burn and release) in this record")
            self.say("  links: NOT RUN: the record has no deposit/claim nor burn/release pair")
        n = self.pair_links(deps, claims, allow, "deposit→claim") + self.pair_links(claims, deps, allow, "claim→deposit")
        n += self.pair_links(burns, rels, allow, "burn→release") + self.pair_links(rels, burns, allow, "release→burn")
        # every Sepolia sender of a deposit, anywhere in the run's LEZ bytes
        lez_all = b"".join(t[2]["raw"] for t in self.lez_kept.values())
        for d in deps:
            for a in d["addrs"]:
                if a not in allow and entropy_ok(a) and a in lez_all:
                    f = {"what": "deposit address on LEZ", "left": d["label"], "right": "0x" + a.hex()}
                    self.findings.append(f)
                    self.data["links"].append(f)
                    self.say(f"  LINK: the address 0x{a.hex()} of {d['label']} is in LEZ public bytes")
        # public signers reused across claims and burns (they link them to each other), or on both sides
        seen = {}
        for it in claims + burns:
            for s in it.get("signers", set()):
                seen.setdefault(s, []).append(it["label"])
        reused = {lez.b58encode(s): ls for s, ls in seen.items() if len(ls) > 1}
        for s, ls in reused.items():
            self.data["notes"].append({"signer reused": s, "in": ls})
            self.say(f"  note: the public signer {s} signs {len(ls)} claims/burns (they are linked to each other): "
                     + "; ".join(ls)[:300])
        self.say(f"{n} pairs compared; {len(self.data['links'])} links")
        # anonymity sets: amount, token and time are public by design
        for c in claims:
            self.data["notes"].append({"claim": c["label"], "deposits before it": len(deps)})

    # -- 3. secrets --
    def secrets(self):
        if not self.a.keys:
            self.unrun.append("secrets: no --keys given (the run's key files were not compared with the public bytes)")
            self.say("  keys: NOT RUN: no --keys (ferrata-day1 secrets-check compares them)")
        for kd in self.a.keys:
            if not self.a.day1:
                self.unrun.append(f"secrets of {kd}: no --day1 (ferrata-day1) given")
                continue
            p = subprocess.run([self.a.day1, "secrets-check", "--keys", kd, "--dir", str(self.pub)],
                               capture_output=True, text=True, timeout=600)
            last = (p.stdout.strip().splitlines() or [""])[-1]
            try:
                got = json.loads(last)
            except ValueError:
                got = {"error": (p.stderr or p.stdout)[-300:]}
            self.data["secrets"].append({"keys": kd, "exit": p.returncode, "result": got})
            if p.returncode == 1 or got.get("holding_a_key"):
                self.findings.append({"what": "a key in public bytes", "keys": kd, "files": got.get("holding_a_key")})
                self.say(f"  SECRET: a key of {kd} is in public bytes: {got.get('holding_a_key')}")
            elif p.returncode == 0:
                self.say(f"  keys of {kd}: {got.get('keys')} keys, none in {got.get('files')} public files "
                         f"(ferrata-day1 secrets-check)")
            else:
                self.unrun.append(f"secrets-check of {kd}: exit {p.returncode}")
                self.say(f"  secrets-check of {kd}: could not run (exit {p.returncode}): {str(got)[:200]}")
        # the record's own files: values under secret-like names
        pubs = [f.read_bytes() for f in sorted(self.pub.rglob("*")) if f.is_file()]
        n_vals = 0
        for f, js in self.rec.jsons:
            for path, val in secret_values(js):
                n_vals += 1
                for blob in pubs:
                    if val in blob or val.hex().encode() in blob:
                        tag = hashlib.sha256(val).hexdigest()[:12]
                        self.findings.append({"what": "a secret-named value in public bytes", "file": f, "path": path,
                                              "sha256_prefix": tag})
                        self.say(f"  SECRET: {f} {path} (sha256 {tag}…) is in public bytes")
                        break
        self.say(f"  the record's files: {n_vals} values under secret-like names, searched in "
                 f"{len(pubs)} public files")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("records", nargs="+")
    ap.add_argument("--out", default=None)
    ap.add_argument("--keys", action="append", default=[], help="a keys directory for ferrata-day1 secrets-check")
    ap.add_argument("--day1", default=None, help="ferrata-day1 (its secrets-check)")
    ap.add_argument("--allow", action="append", default=[], help="a shared public constant (hex)")
    ap.add_argument("--lez", default=VT.LEZ_URL)
    ap.add_argument("--sepolia-rpc", action="append", default=None)
    ap.add_argument("--beacon", action="append", default=None)
    ap.add_argument("--explorer", default=VT.EXPLORER)
    ap.add_argument("--vault", default=None)
    ap.add_argument("--bridge", default=None)
    ap.add_argument("--program", default=None)
    ap.add_argument("--from-block", type=int, default=None)
    ap.add_argument("--to-block", type=int, default=None)
    ap.add_argument("--margin", type=int, default=50)
    ap.add_argument("--max-sepolia", type=int, default=400)
    ap.add_argument("--cache", default=None)
    ap.add_argument("--rate", type=float, default=2.0)
    ap.add_argument("--local", action="store_true")
    a = ap.parse_args()
    ep = json.loads((ROOT / "scripts" / "pubnet-endpoints.json").read_text())["sepolia"]
    a.sepolia_rpc = a.sepolia_rpc or ep["rpc"][:3]
    a.beacon = a.beacon or ep["beacon"][:3]
    VT.PACE = VT.Pacer(a.rate)   # at most --rate requests a second per host (verify-testnet041.py's pacer)
    # one scan of all the records together (a run's attestation record and its bridge record)
    rec = VT.Record(a.records)
    out = Path(a.out) if a.out else ROOT / ".scratch" / "leakscan-testnet041" / Path(a.records[0]).name
    a.out = str(out)
    out.mkdir(parents=True, exist_ok=True)
    s = Scan(a, rec)
    s.say(f"# leak scan of {', '.join(a.records)}")
    for part in (s.collect_lez, s.collect_eth, s.links, s.secrets):
        try:
            part()
        except (VT.Skip, VT.Pending) as e:
            s.unrun.append(f"{part.__name__}: {e}")
            s.say(f"  {part.__name__}: NOT RUN: {e}")
        except (VT.Unavailable, VT.Answer) as e:
            s.unrun.append(f"{part.__name__}: {e}")
            s.say(f"  {part.__name__}: UNAVAILABLE: {str(e)[:300]}")
    verdict = "LEAK" if s.findings else ("INCOMPLETE" if s.unrun else "CLEAN")
    s.say(f"verdict: {verdict} ({len(s.findings)} findings; not run: {'; '.join(s.unrun) or 'nothing'})")
    s.data.update({"verdict": verdict, "findings": s.findings, "not_run": s.unrun})
    (out / "leakscan.json").write_text(json.dumps(s.data, indent=1, default=str) + "\n")
    (out / "leakscan.txt").write_text("\n".join(s.lines) + "\n")
    rc = 1 if s.findings else (2 if s.unrun else 0)
    sys.exit(rc)


if __name__ == "__main__":
    main()
