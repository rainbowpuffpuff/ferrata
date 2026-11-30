"""Offline re-checks of the clients' recorded LEZ v0.4.0 runs (the clients piece of the port).

Each check re-derives its run's facts from the raw files the run left (the blocks as the sequencer served them, the
recorded wire, the browsers' check records, the round trip's steps, the user's outputs and the clients' replies, the
matrix's cells) and holds the run's README to them; a README is a second statement, never the source.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re

from . import lez040
from .core import check, fail_if

WEB = "deploy/testnet/web/results/v040-live-1"
WEB_2 = "deploy/testnet/web/results/v040-live-2"
ROUNDTRIP = "e2e/runs/v040-roundtrip-1"
ROUNDTRIP_2 = "e2e/runs/v040-roundtrip-2"
ZONE_ADAPTER = "cli/v040/ci-zone-040.sh"
HOOK = "scripts/ci/sequencer-roundtrip-hook.sh"  # its published test phrase: the round trips' user seed
MATRIX_1 = "cli/results/v040-version-matrix-1"
MATRIX_2 = "cli/results/v040-version-matrix-2"
IMAGE_IDS = "docs/image-ids.md"
# The rule (B) guest of the recorded v0.4.0 round trips, built before internal review F-1: its docs/image-ids.md row.
PRE_F1_ROW = "checkpoint_b_lez040_pre_f1"
RECEIPT_FEE_KEYS = {"gas_exec", "gas_stor", "fee_base", "tip", "refund"}
V040_BUILTINS = "native token, program loader, system upgrader, clock, fee, bridge, sequencer stake, signature"
DECODER = ("scripts/verifylib/lez040.py", "scripts/verifylib/lez.py", "scripts/verifylib/__init__.py")


def _text(ctx, rel: str) -> str:
    return ctx.path(rel).read_text(encoding="utf-8")


def _json(ctx, rel: str):
    return json.loads(_text(ctx, rel))


def _flat(text: str) -> str:
    return " ".join(text.split())


def _block(ctx, rel: str) -> dict:
    return lez040.decode_block(base64.b64decode(_json(ctx, rel), validate=True))


def _transfer(tx: dict):
    """(recipient id, amount) of a native-token transfer's root message, else None."""
    m = tx["root"]["message"]
    if len(m) != 49 or m[0] != 0:
        return None
    return m[1:33], int.from_bytes(m[33:49], "little")


@check(id="lez040-run-web", family="record", mode="offline", rows=(), evidence=(309,),
       title="The web wallet and the explorer in a browser against LEZ v0.4.0's own sequencer",
       what=f"{WEB}: three transfers by the wallet's codec and network layer, each applied with its receipt's fee, in "
            "blocks whose hashes recompute; the wallet page's own send (one recorded wire: a native transfer of 2.5 LGO "
            "at nonce 0, the payer's initial key in its witness) applied by the sequencer with the recipient's balance "
            "read back; the explorer's 15 and the page's 17 browser checks all passed (as many as each record lists, "
            "the same in the second run, which adds the registry's: exactly v0.4.0's eight built-in programs); each "
            "receipt's five fee fields as the block's; the genesis block holds LEZ's own bridge credits",
       against="the blocks as getBlock served them and the page's wire, decoded here (scripts/verifylib/lez040.py, "
               "hashes recomputed); the browsers' records (page/record.json, explorer/record.json) and run/facts.json; "
               "the README's figures (fees, blocks, storage gas, balance, funding) held to those files",
       inputs=(WEB, WEB_2, *DECODER))
def run_web(ctx):
    problems = []
    lines = _web_run(ctx, WEB, problems, explorer_total=15)
    lines += _web_run(ctx, WEB_2, problems, explorer_total=16)
    # The same browser checks in both runs (the second explorer run adds the registry's, before its last), so that a
    # check dropped from one record shows.
    names = lambda run, name: [c.get("name") for c in _json(ctx, f"{run}/{name}/record.json").get("checks", [])]  # noqa: E731
    first, second = names(WEB, "explorer"), names(WEB_2, "explorer")
    if len(second) < 2 or second[:-2] + second[-1:] != first or not str(second[-2]).startswith("registry:"):
        problems.append(f"{WEB_2}/explorer/record.json: its checks are not v040-live-1's and the registry's")
    if names(WEB, "page") != names(WEB_2, "page"):
        problems.append(f"{WEB_2}/page/record.json: its checks are not v040-live-1's")
    # The second run, after the explorer followed v0.4.0's built-in programs: its registry check (LEZ v0.4.0's eight
    # built-in programs exactly), and no dead letters asked of the v0.4.0 network (the first run's log has the calls
    # the change removed).
    explorer2 = _json(ctx, f"{WEB_2}/explorer/record.json")
    registry = [c for c in explorer2.get("checks", []) if c.get("name", "").startswith("registry:")]
    if len(registry) != 1 or not registry[0].get("ok") or registry[0].get("detail") != V040_BUILTINS:
        problems.append(f"{WEB_2}/explorer/record.json: no passed registry check listing exactly v0.4.0's built-in "
                        f"programs ({V040_BUILTINS})")
    if "getCrossZoneDeadLetters" in _text(ctx, f"{WEB_2}/explorer/replay040.log"):
        problems.append(f"{WEB_2}/explorer/replay040.log: the explorer asked a v0.4.0 network for dead letters")
    if "16 of 16" not in _flat(_text(ctx, f"{WEB_2}/README.md")):
        problems.append(f"{WEB_2}/README.md: does not state 16 of 16")
    fail_if(problems, "the live web clients' records differ")
    return lines + ["second run: the registry lists v0.4.0's own built-in programs; no getCrossZoneDeadLetters call"]


def _web_run(ctx, WEB, problems, explorer_total):
    facts = _json(ctx, f"{WEB}/run/facts.json")
    summary = _json(ctx, f"{WEB}/summary.json")
    if summary.get("ok") is not True or any(v != 0 for v in summary.get("steps", {}).values()):
        problems.append(f"{WEB}/summary.json: the run's steps did not all pass: {summary}")
    sends = facts.get("sends", [])
    if [s.get("nonce") for s in sends] != ["0", "1", "2"] or [s.get("amount") for s in sends] != ["1000", "2345", "777"]:
        problems.append(f"{WEB}/run/facts.json: the sends are not nonces 0, 1, 2 of 1,000, 2,345 and 777")
    for s in sends:
        rel = f"{WEB}/run/blocks/block-{s['block']}.json"
        b = _block(ctx, rel)
        if not b["hash_ok"]:
            problems.append(f"{rel}: the recomputed block hash differs from the block's")
        hashes = [t["hash"].hex() for t in b["transactions"]]
        if s["hash"] not in hashes:
            problems.append(f"{rel}: transaction {s['hash'][:16]}… is not in the block")
            continue
        i = hashes.index(s["hash"])
        if lez040.outcome(b, i) != "applied":
            problems.append(f"{rel}: transaction {s['hash'][:16]}… is {lez040.outcome(b, i)}, not applied")
        recorded = s.get("receipt") or {}
        if set(recorded.get("fee") or {}) != RECEIPT_FEE_KEYS or recorded.get("success") is not True or \
                not all(isinstance(v, int) and not isinstance(v, bool) for v in recorded["fee"].values()):
            problems.append(f"{WEB}/run/facts.json: send {s['nonce']}'s receipt is not a successful one with "
                            f"{sorted(RECEIPT_FEE_KEYS)}: {recorded}")
        served = b["receipts"][i] if i < len(b["receipts"]) else {}
        fee = {k: served.get(k) for k in RECEIPT_FEE_KEYS}
        if fee != (recorded.get("fee") or {}) or served.get("success") is not True:
            problems.append(f"{rel}: the receipt's fee {fee} is not facts.json's {recorded.get('fee')}")
        tr = _transfer(b["transactions"][i])
        if not tr or str(tr[1]) != s["amount"]:
            problems.append(f"{rel}: transaction {s['hash'][:16]}… is not a native transfer of {s['amount']}")
        auth = len(b["transactions"][i]["entries"][0]["auth_data"])
        if auth != (129 if s["nonce"] == "0" else 96):
            problems.append(f"{rel}: the witness at nonce {s['nonce']} is {auth} bytes")
        read = _json(ctx, f"{WEB}/run/lez-read-block-{s['block']}.json")
        if (read.get("lez"), read.get("hash_ok")) != ("v0.4.0", True) or read["transactions"][i]["outcome"] != "applied":
            problems.append(f"{WEB}/run/lez-read-block-{s['block']}.json: lez-read did not read it as an applied v0.4.0 "
                            "transfer")

    # The genesis block: LEZ's allocations come through its own bridge program (the explorer's activity test).
    genesis = _block(ctx, f"{WEB}/run/blocks/block-1.json")
    bridge = lez040.system_program_id("bridge")
    credits = [t for t in genesis["transactions"] if t["root"]["to"]["program_account_id"] == bridge]
    if not genesis["hash_ok"] or genesis["header"]["block_id"] != 1 or len(credits) < 3:
        problems.append(f"{WEB}/run/blocks/block-1.json: not a genesis block with LEZ's bridge credits "
                        f"(hash_ok {genesis['hash_ok']}, {len(credits)} credits)")

    page = _json(ctx, f"{WEB}/page/record.json")
    if page.get("mode") != "live sequencer" or not (page.get("passed") == page.get("total") == len(page.get("checks", [])) == 17):
        problems.append(f"{WEB}/page/record.json: not 17 of 17 against a live sequencer ({page.get('passed')} of "
                        f"{page.get('total')}, {page.get('mode')})")
    if any(not c.get("ok") for c in page.get("checks", [])):
        problems.append(f"{WEB}/page/record.json: a failed check")
    wires = [json.loads(line) for line in _text(ctx, f"{WEB}/page/wires.jsonl").splitlines() if line.strip()]
    if len(wires) != 1 or "error" in wires[0]:
        problems.append(f"{WEB}/page/wires.jsonl: not one accepted wire ({len(wires)})")
    else:
        tx = lez040.decode_transaction(base64.b64decode(wires[0]["wire"], validate=True))
        tr = _transfer(tx)
        if tx["hash"].hex() != wires[0].get("hash") or tx["hash"].hex() != page.get("transaction_hash"):
            problems.append(f"{WEB}/page/wires.jsonl: the wire's hash is not the recorded transaction's")
        expected = page.get("expected", {})
        if not tr or str(tr[1]) != expected.get("amount") or tr[1] != 2_500_000_000:
            problems.append(f"{WEB}/page/wires.jsonl: the wire is not a native transfer of 2.5 LGO")
        if tx["kind"] != "Public" or [n["nonce"] for n in tx["nonces"]] != [0]:
            problems.append(f"{WEB}/page/wires.jsonl: not a public transaction at nonce 0")
        if len(tx["entries"]) != 1 or len(tx["entries"][0]["auth_data"]) != 129:
            problems.append(f"{WEB}/page/wires.jsonl: its witness does not carry the payer's initial key")
        after = page.get("sequencer_after", {})
        if (after.get("receipt") or {}).get("success") is not True or after.get("outcome") != "applied" \
                or not after.get("hashOk") or after.get("recipientBalance") != expected.get("amount"):
            problems.append(f"{WEB}/page/record.json: the sequencer's own answers do not show the send applied")
    explorer = _json(ctx, f"{WEB}/explorer/record.json")
    if explorer.get("mode") != "live sequencer" or any(not c.get("ok") for c in explorer.get("checks", [])) or \
            not (explorer.get("passed") == explorer.get("total") == len(explorer.get("checks", [])) == explorer_total):
        problems.append(f"{WEB}/explorer/record.json: not {explorer_total} of {explorer_total} against a live sequencer")
    if sends and explorer.get("transfer", {}).get("hash") != sends[0]["hash"]:
        problems.append(f"{WEB}/explorer/record.json: its transfer is not the run's first")
    if "(live)" not in _text(ctx, f"{WEB}/explorer/replay040.log") or \
            re.search(r"RPC (sendTransaction|submit)", _text(ctx, f"{WEB}/explorer/replay040.log")):
        problems.append(f"{WEB}/explorer/replay040.log: not a live read-only session")
    readme = _flat(_text(ctx, f"{WEB}/README.md"))
    for fragment in (f"**{explorer_total} of {explorer_total}**", "**17 of 17**"):
        if fragment not in readme:
            problems.append(f"{WEB}/README.md: does not state {fragment!r}")
    if WEB.endswith("-1"):
        # The first run's README gives the figures; each is held to the file it comes from.
        after = page.get("sequencer_after", {})
        fee = (after.get("receipt") or {}).get("fee") or {}
        funding = page.get("funding") or {}
        base = [int(((s.get("receipt") or {}).get("fee") or {}).get("fee_base") or 0) for s in sends]
        figures = [f"fees {base[0]:,}, {base[1]:,}" if len(base) > 1 else "fees (two sends)",
                   "blocks " + ", ".join(str(s["block"]) for s in sends),
                   f"fee {fee.get('fee_base', 0):,}, storage gas {fee.get('gas_stor')}",
                   f"(block {after.get('block')},",
                   f"balance ({int(after.get('recipientBalance') or 0):,} = 2.5 LGO)",
                   f"paid {(int(funding.get('after', 0)) - int(funding.get('before', 0))) // 10**9} LGO"]
        for fragment in figures:
            if fragment not in readme:
                problems.append(f"{WEB}/README.md: does not state {fragment!r}, the records' figure")
    return [f"{WEB}: 3 transfers applied in blocks {[s['block'] for s in sends]} (hashes recomputed, receipts as recorded); "
            f"the page's wire {page.get('transaction_hash', '')[:16]}… a 2.5 LGO transfer at nonce 0, applied in block "
            f"{page.get('sequencer_after', {}).get('block')}; page 17/17, explorer {explorer_total}/{explorer_total}; "
            f"genesis: {len(credits)} LEZ bridge credits"]


ROUNDTRIP_STEPS = ("fork", "zone: programs and the stand-in instance", "vault deployed on the fork", "deposit",
                   "operator import", "fees", "claim (plaintext)", "claim again refused", "burn")


def _docs_row(image_ids: str, row: str) -> str | None:
    """The sha256 of a program's binary in docs/image-ids.md's row `row`."""
    m = re.search(r"`" + re.escape(row) + r"` \| `0x[0-9a-f]{64}` \| `([0-9a-f]{64})`", image_ids)
    return m.group(1) if m else None


def _docs_image_id(image_ids: str, row: str) -> str | None:
    """The image id in docs/image-ids.md's row `row`."""
    m = re.search(r"`" + re.escape(row) + r"` \| `(0x[0-9a-f]{64})`", image_ids)
    return m.group(1) if m else None


def _eth(wei) -> str:
    """An amount in wei as V040.md writes it in ETH (0.000997)."""
    from decimal import Decimal
    return format(Decimal(int(wei)) / Decimal(10) ** 18, "f").rstrip("0").rstrip(".")


def _run_secrets(ctx) -> list:
    """What the round trip's user seed derives (the hook's published test phrase; cli/src/seed.rs and
    ferrata-bridge-core's derive_keys): the BIP-39 seed, the bridge seed, kAuth and kView, with their names; and the
    phrase's words. None of them is published by a record (review round 10: the check read only bridge_seed fields)."""
    import hmac
    import unicodedata
    m = re.search(r'(?m)^PHRASE="([a-z ]+)"', _text(ctx, HOOK))
    if not m:
        return []
    phrase = m.group(1)
    seed64 = hashlib.pbkdf2_hmac("sha512", unicodedata.normalize("NFKD", phrase).encode(), b"mnemonic", 2048, 64)
    bridge = hmac.new(seed64, b"ferrata/bridge-seed/v1", hashlib.sha256).digest()
    return [("the BIP-39 seed", seed64), ("the bridge seed", bridge),
            ("kAuth", hmac.new(bridge, b"ferrata/auth/v1", hashlib.sha256).digest()),
            ("kView", hmac.new(bridge, b"ferrata/view/v1", hashlib.sha256).digest()), ("the seed words", phrase)]


def _secrets_are_the_records(ctx, run: str, secrets: list, problems: list) -> None:
    """The keys derived from the hook's phrase are the run's own: their fingerprints (the first 8 bytes of each key's
    sha256) are the ones `ferrata keys` printed in the record (review round 11: kView's derivation was tested nowhere,
    and the phrase was read from today's hook, not from the record)."""
    keys = _text(ctx, f"{run}/user/01-keys.txt")
    for name in ("kAuth", "kView"):
        m = re.search(rf"(?m)^{name}\s+fingerprint 0x([0-9a-f]{{16}})", keys)
        derived = next((v for n, v in secrets if n == name), b"")
        if not m or hashlib.sha256(derived).hexdigest()[:16] != m.group(1):
            problems.append(f"{run}/user/01-keys.txt: {name}'s fingerprint is not that of the key the hook's phrase derives")


def _secret_forms(data: bytes, secrets: list) -> list:
    """Which secrets `data` holds, and how: the raw bytes; hex (any case, separators or 0x per byte, or one-digit bytes as
    Rust prints them); base64 or base64url (at any offset of a run); base32; decimal bytes or 32-bit words in a row; one
    number; or the words, in any case and between any separators (review round 11: these passed)."""
    text = data.decode("utf-8", "replace")
    low = text.lower()
    bare = re.sub(r"[^0-9a-f]", "", low.replace("0x", ""))
    toks = bytes(int(t, 16) for t in re.findall(r"(?<![0-9a-z])(?:0x)?([0-9a-f]{1,2})(?![0-9a-z])", low))
    nums = [int(x) if len(x) <= 10 else -1 for x in re.findall(r"\d+", text)]
    runs = []
    for m in re.finditer(r"[A-Za-z0-9+/_-]{16,}", text):
        for cut in range(4):
            u = m.group(0)[cut:]
            u = u[:-1] if len(u) % 4 == 1 else u
            for alt in (None, b"-_"):
                try:
                    runs.append(base64.b64decode(u + "=" * (-len(u) % 4), altchars=alt, validate=True))
                except ValueError:
                    pass
    # JSON escapes are separators (\n, \u0020; round 12: words joined by \u0020 passed)
    letters = " ".join(re.findall(r"[a-z]+", re.sub(r"\\(?:u[0-9a-f]{4}|[nrtbf])", " ", low)))

    def in_a_row(want):
        return any(nums[i:i + len(want)] == want for i in range(len(nums) - len(want) + 1))

    found = []
    for name, value in secrets:
        if isinstance(value, str):
            if " ".join(re.findall(r"[a-z]+", value.lower())) in letters:
                found.append((name, "its words"))
            continue
        words = [[int.from_bytes(value[i:i + 4], o) for i in range(0, len(value), 4)] for o in ("little", "big")]
        for form, hit in (("raw bytes", value in data), ("hex", value.hex() in bare or value in toks),
                          ("base64", any(value in r for r in runs)),
                          ("base32", base64.b32encode(value).decode().rstrip("=") in text.upper()),
                          ("decimal bytes", in_a_row(list(value))), ("32-bit words", any(in_a_row(w) for w in words)),
                          ("one number", str(int.from_bytes(value, "big")) in text
                           or str(int.from_bytes(value, "little")) in text)):
            if hit:
                found.append((name, form))
    return found


def _secret_hits(ctx, record: str, secrets: list) -> list:
    """Every file of the record holding one of the secrets in any form _secret_forms knows, a gzip file's content too.
    The diagnostics name the file, the secret and the form, never the value (review round 3)."""
    import gzip
    hits = []
    root = ctx.path(record)
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        data = path.read_bytes()
        rel = f"{record}/{path.relative_to(root)}"
        if len(data) > 64 << 20:
            hits.append(f"{rel}: too large to search for the run's secrets")
            continue
        views = [("", data)]
        if data[:2] == b"\x1f\x8b":
            try:
                views.append((" (its gzip content)", gzip.decompress(data)))
            except (OSError, EOFError):
                hits.append(f"{rel}: a gzip file that cannot be read")
        for where, view in views:
            hits += [f"{rel}{where}: holds {name} of the round trip's test seed as {form}"
                     for name, form in _secret_forms(view, secrets)]
    return hits


def _user_outputs(ctx, run: str, problems: list, denomination: str) -> dict:
    """The user's own outputs of a round trip (run/user/, the hook's raw files; facts.json summarises them): the
    holding of /0 after the claim and after the burn (`ferrata --json recover`), the deposit naming the sequencer and
    sent, the claim and the burn sent and applied (run/lez/transactions.tsv), the claim refused again, the v0.4.0 keys.
    Returns the claim's and the burn's transaction hashes."""
    user = lambda name: _text(ctx, f"{run}/user/{name}")  # noqa: E731

    # The holding of the user's public /0, as `ferrata --json recover` reported it (the hook writes facts.json only
    # at the end of a whole round trip).
    def holding(name):
        lines = [l for l in user(name).splitlines() if l.startswith('{"command"')]
        try:
            found = json.loads(lines[-1])["result"]["holdings"]
        except (IndexError, KeyError, ValueError):
            problems.append(f"{run}/user/{name}: no `ferrata --json recover` result")
            return None
        return next((h["amount"] for h in found if h.get("kind") == "public" and h.get("account") == 0), "0")

    if (holding("09-recover.txt"), holding("14-recover.txt")) != (denomination, "0"):
        problems.append(f"{run}/user/09-recover.txt, 14-recover.txt: the public /0 does not hold 0.001 ETH "
                        "after the claim and 0 after the burn")
    deposit = user("04-deposit.txt")
    if "--sequencer http://127.0.0.1:" not in deposit.splitlines()[0] or not re.search(r"sent: 0x[0-9a-f]{64}", deposit):
        problems.append(f"{run}/user/04-deposit.txt: the deposit did not name the sequencer or was not sent")
    sent = {}
    for name in ("08-claim.txt", "13-burn.txt"):
        m = re.search(r"sent: ([0-9a-f]{64})", user(name))
        if not m:
            problems.append(f"{run}/user/{name}: no LEZ transaction sent")
        else:
            sent[name] = m.group(1)
    if "ALREADY_CLAIMED" not in user("10-claim-again.txt"):
        problems.append(f"{run}/user/10-claim-again.txt: the second claim was not refused as claimed")
    keys = user("01-keys.txt")
    if not re.search(r"/0  0x[0-9a-f]{64}  initial key 00[0-9a-f]{64}", keys):
        problems.append(f"{run}/user/01-keys.txt: the v0.4.0 keys do not show account /0's initial key")
    zone = list(csv.DictReader(io.StringIO(_text(ctx, f"{run}/lez/transactions.tsv")), delimiter="\t"))
    for name, h in sent.items():
        row = next((r for r in zone if r.get("tx_hash") == h), None)
        if row is None or row.get("reverted") != "false":
            problems.append(f"{run}/lez/transactions.tsv: {name}'s transaction {h[:16]}… is not listed applied")

    return sent


def _client_outputs(ctx, run: str, problems: list, denomination: str):
    """What the clients after the round trip printed (cli/v040/roundtrip-clients.sh), beyond their exit statuses: the
    version check's match, the monitor's instance, the bridge module's four replies (its scan showing the burn); the
    relayer's events for the caller to read."""
    clients = {r[0]: r for r in csv.reader(io.StringIO(_text(ctx, f"{run}/clients/summary.tsv")), delimiter="\t")}
    for name in ("ferrata lez-version", "attest-monitor state", "ferrata-relayer --sequencer", "seqnet-chain",
                 "bridge module (calls through seqnet-chain)"):
        if name not in clients or clients[name][1] != "0":
            problems.append(f"{run}/clients/summary.tsv: {name} did not exit 0")
    # `ferrata lez-version`'s own lines (cli/src/main.rs): both sides LEZ v0.4.0, then the match line as a line of its own
    # (review round 9: a "mismatch: …" line held the words).
    version = _text(ctx, f"{run}/clients/lez-version.txt").splitlines()
    if (len(version) != 3 or version[0] != "this ferrata: LEZ v0.4.0"
            or not re.fullmatch(r"the sequencer at http://127\.0\.0\.1:\d+: LEZ v0\.4\.0", version[1])
            or version[2] != "match: this ferrata may sign and send there"):
        problems.append(f"{run}/clients/lez-version.txt: no match (both sides LEZ v0.4.0)")
    monitor = _json(ctx, f"{run}/clients/monitor-state.json")
    if monitor.get("active") is not True or not isinstance(monitor.get("applied"), int) or monitor["applied"] < 1:
        problems.append(f"{run}/clients/monitor-state.json: not an active instance with an update applied")
    # The instance crown-driver initialised (its session record), not another one (review round 11).
    if str(monitor.get("id", "")).lower() != str(_json(ctx, f"{run}/lez/session-a.json").get("instance", {}).get("id", "-")).lower():
        problems.append(f"{run}/clients/monitor-state.json: not the instance of the session (run/lez/session-a.json)")
    replies = [json.loads(l) for l in _text(ctx, f"{run}/clients/module-replies.jsonl").splitlines() if l.strip()]
    burns = replies[2].get("result", {}).get("burns", []) if len(replies) > 2 else []
    if len(replies) != 4 or not all(r.get("ok") for r in replies) or [b.get("amount") for b in burns] != [denomination]:
        problems.append(f"{run}/clients/module-replies.jsonl: not 4 replies ok with the scan showing the burn")
    events = [json.loads(l) for l in _text(ctx, f"{run}/clients/relayer-lez.jsonl").splitlines() if l.strip()]
    return monitor, events


CHECKPOINT_DOMAIN = hashlib.sha256(b"ferrata/vault/checkpoint/v3").hexdigest()  # checkpoint-core's journal, word 0


def _journal_words(value) -> list:
    """checkpoint-core's checkpoint journal (journal.rs: seventeen 32-byte words), or [] if the value is not one."""
    try:
        raw = bytes.fromhex(str(value).removeprefix("0x"))
    except ValueError:
        return []
    return [raw[i:i + 32] for i in range(0, len(raw), 32)] if len(raw) == 17 * 32 else []


def _h32(value) -> str | None:
    """A hash or an address as one journal word's hex (an address left-padded), or None."""
    t = str(value).lower().removeprefix("0x")
    return t.rjust(64, "0") if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", t) else None


def _int(value) -> int | None:
    """A count as a record writes it (a number, a decimal string, or a 0x word), or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    t = str(value)
    try:
        return int(t, 16) if t.startswith("0x") else int(t)
    except ValueError:
        return None


@check(id="lez040-run-roundtrip", family="record", mode="offline", rows=(), evidence=(309,),
       title="The ferrata tool's bridge path on LEZ v0.4.0's own sequencer, deposit through burn, and the other clients",
       what=f"{ROUNDTRIP}: CI's round trip on v0.4.0: its nine steps from the fork to the burn ok in order and the "
            "checkpoint journal the one failed step after them; the deposit, claim and burn sent by the ferrata tool "
            "(the deposit naming the sequencer), the claim refused again, the holding 0.001 ETH after the claim and 0 "
            "after the burn (its own recover outputs); the programs those of docs/image-ids.md's v0.4.0 rows; on the same zone the monitor's "
            "decoded instance, the relayer's burn watch finding the burn, the bridge module's 4 replies through the "
            "chain service (its scan showing the burn), and no bridge seed recorded (every bridge_seed field the "
            "placeholder; none of the round trip's own secrets, derived from the hook's test phrase, in any file)",
       against="steps.tsv, the user's outputs (run/user/: the commands, their sent transactions, recover's holdings), "
               "the zone's transactions (run/lez/), the clients' outputs (run/clients/), tools.sha256 against "
               "docs/image-ids.md, every file against the secrets the hook's phrase derives, and three of V040.md's "
               "statements (the checkpoint journal stopped, the relayer's burn, the module's 4 of 4)",
       inputs=(ROUNDTRIP, IMAGE_IDS, HOOK))
def run_roundtrip(ctx):
    problems = []
    rows = list(csv.reader(io.StringIO(_text(ctx, f"{ROUNDTRIP}/run/steps.tsv")), delimiter="\t"))
    names = tuple(r[0] for r in rows)
    if names[:len(ROUNDTRIP_STEPS)] != ROUNDTRIP_STEPS or any(r[1] != "ok" for r in rows[:len(ROUNDTRIP_STEPS)]):
        problems.append(f"{ROUNDTRIP}/run/steps.tsv: the steps fork … burn are not all ok in order: {names}")
    if names[len(ROUNDTRIP_STEPS):] != ("checkpoint journal",) or rows[-1][1] != "FAILED":
        problems.append(f"{ROUNDTRIP}/run/steps.tsv: the record does not end at a failed checkpoint journal: "
                        f"{names[len(ROUNDTRIP_STEPS):]}")
    denomination = "1000000000000000"
    sent = _user_outputs(ctx, f"{ROUNDTRIP}/run", problems, denomination)

    image_ids = _text(ctx, IMAGE_IDS)
    tools = {}
    for line in _text(ctx, f"{ROUNDTRIP}/tools.sha256").splitlines():
        parts = line.split()
        if len(parts) == 2:
            tools[parts[1].removeprefix("./")] = parts[0]
    for binary, row in (("ferrata_lez.bin", "ferrata_lez_040"), ("ferrata_bridge.bin", "ferrata_bridge_040"),
                        ("scripted.bin", "scripted_040"), ("checkpoint_b.bin", "checkpoint_b_31"),
                        ("release.bin", "release_31")):
        if tools.get(binary) is None or tools.get(binary) != _docs_row(image_ids, row):
            problems.append(f"{ROUNDTRIP}/tools.sha256: {binary} is not docs/image-ids.md's {row}")

    monitor, events = _client_outputs(ctx, f"{ROUNDTRIP}/run", problems, denomination)
    if not any(e.get("event") == "checkpoint-needed" and e.get("burns") == 1 for e in events):
        problems.append(f"{ROUNDTRIP}/run/clients/relayer-lez.jsonl: the relayer's burn watch did not find the burn")
    # Every bridge_seed field the chain service answered is the recorder's placeholder, whatever its form or depth.
    def seeds(value):
        if isinstance(value, dict):
            for k, v in value.items():
                if k == "bridge_seed":
                    yield v
                yield from seeds(v)
        elif isinstance(value, list):
            for v in value:
                yield from seeds(v)
    calls = [json.loads(l) for l in _text(ctx, f"{ROUNDTRIP}/run/clients/chain-calls.jsonl").splitlines() if l.strip()]
    found = [v for c in calls for v in seeds(c)]
    recorded = [v for v in found if v != "(not recorded)"]
    if not found or recorded:
        # Never the value itself: the diagnostic must not publish the seed it found (review round 3).
        problems.append(f"{ROUNDTRIP}/run/clients/chain-calls.jsonl: a bridge seed is recorded ({len(recorded)} of "
                        f"{len(found)} bridge_seed fields, of types {sorted({type(v).__name__ for v in recorded})}), or "
                        "there is no bridge_seed field at all")
    readme = _flat(_text(ctx, f"{ROUNDTRIP}/V040.md"))
    for fragment in ("| checkpoint journal | ci_zone | **stopped**", "`checkpoint-needed`, 1 burn", "4 of 4"):
        if fragment not in readme:
            problems.append(f"{ROUNDTRIP}/V040.md: does not state {fragment!r}")
    secrets = _run_secrets(ctx)
    problems += _secret_hits(ctx, ROUNDTRIP, secrets) if secrets else [f"{HOOK}: no PHRASE line to derive the seed from"]
    _secrets_are_the_records(ctx, f"{ROUNDTRIP}/run", secrets, problems)
    fail_if(problems, "the v0.4.0 round trip's record differs")
    return [f"{len(ROUNDTRIP_STEPS)} steps ok (fork … burn), then the checkpoint journal failed; claim "
            f"{sent.get('08-claim.txt', '')[:12]}… and burn {sent.get('13-burn.txt', '')[:12]}… applied; programs = the "
            f"*_040 rows; clients: lez-version match, monitor applied {monitor.get('applied')}, relayer found 1 burn, "
            "module 4 of 4"]


# Writes a sequencer serves: rc3's sendTransaction, and v0.4.0's sendTransaction and submitSystemApproval (LEZ v0.4.0's
# sequencer/service/rpc), with the other names version-matrix.py's SUBMITTING counts.
TRANSACTIONS = {"sendTransaction", "submitSystemApproval", "send_transaction", "submitTransaction", "submit_transaction",
                "sendRawTransaction", "sendRawTransactionSync", "send", "submit"}
# What a client may ask a network whose generation it does not sign for, after the version probe: lez-read reads the
# head (and reports the read error); nothing else.
READS_AFTER_PROBE = {"py:lez-read": {"getLastBlockId"}}


def _rust_verdict(c: dict) -> str | None:
    """Re-derive a Rust client's stand-in cell from its output and exit status (not its recorded status)."""
    out, code, seen = c.get("output", ""), c.get("exit_code"), (c.get("observed") or {}).get("version")
    expected = c.get("expected")
    if expected == "refuse":
        ok = code == 1 and seen == "refused" and "refused before anything was signed or sent" in out
    elif expected == "unknown":
        ok = code == 1 and seen == "unknown" and ("its LEZ version is unknown" in out or "no JSON-RPC reply" in out)
    elif expected == "match":
        ok = "refused before" not in out and "version is unknown" not in out and (
            (code == 0 and "match:" in out) if c.get("client") == "rust:ferrata:lez-version"
            else seen == "past version check")
    else:
        return None
    return None if ok else f"{c.get('client')} {c.get('network')}: {expected} not shown (exit {code}, observed {seen})"


FULL_STEPS = ROUNDTRIP_STEPS + ("checkpoint journal", "checkpoint accepted", "release journal", "release paid",
                               "release again refused")


@check(id="lez040-run-roundtrip-release", family="record", mode="offline", rows=(), evidence=(),
       title="The ferrata tool's whole bridge path on LEZ v0.4.0's own sequencer, deposit through release",
       what=f"{ROUNDTRIP_2}: CI's round trip on v0.4.0, its 14 steps from the fork to the release replay ok in order; the "
            "holding 0.001 ETH after the claim and 0 after the burn; a rule (B) checkpoint over the sequencer's own "
            "blocks (each with its own hash, none relinked) with one burn, by the guest checkpoint_b_lez040 (its "
            "journal equal to the native one), accepted by "
            "the vault (its final state the checkpoint's new state, the burn root accepted); the ferrata tool's release "
            "paying out the burnt amount less the relay fee and credited fees, and the same release refused "
            "(NullifierAlreadyUsed); the programs and guests those of docs/image-ids.md's v0.4.0 rows (the rule (B) guest "
            "its pre-F-1 build's, checkpoint_b_lez040_pre_f1); ci_zone the "
            "committed adapter around ci_zone_040; every statement of the checkpoint (its record, the facts, the vault's "
            "parameters, the relayer's events, the exported chain's tip hash) the words of the journal the guest "
            "computed; the other clients' own outputs (the version match, the monitor's instance with its 2 updates, "
            "the bridge module's 4 replies, the relayer finding nothing left to checkpoint); no bridge seed recorded, and "
            "none of the round trip's own secrets (derived from the hook's test phrase, held to the record's key "
            "fingerprints) in any file of the record; the user's own outputs and the relayer's release events; "
            "V040.md's statements of: the blocks from genesis and the transactions the checkpoint read, the user "
            "cycles, the fork block, the release's three amounts, the refusal code, the relink counts, six tools' and "
            "the adapter's hashes",
       against="steps.tsv, facts.json, params.json, identity.json, checkpoint/ (cp-ci-b.json and its journal, exec.txt), "
               "eth/ (replay.txt, relayer.jsonl), lez/export/chain.tsv, the user's outputs (run/user/), the clients' "
               "outputs (run/clients/), zone/logs/sequencer.log, tools.sha256 against docs/image-ids.md and the "
               "adapter's own bytes, every file against the secrets the hook's phrase derives, and V040.md's figures",
       inputs=(ROUNDTRIP_2, IMAGE_IDS, ZONE_ADAPTER, HOOK))
def run_roundtrip_release(ctx):
    import hashlib
    problems = []
    R = f"{ROUNDTRIP_2}/run"
    rows = list(csv.reader(io.StringIO(_text(ctx, f"{R}/steps.tsv")), delimiter="\t"))
    if tuple(r[0] for r in rows) != FULL_STEPS or any(len(r) < 2 or r[1] != "ok" for r in rows):
        problems.append(f"{R}/steps.tsv: not the 14 steps fork … release again refused, each once, in order, all ok: "
                        f"{[(r[0], r[1] if len(r) > 1 else '') for r in rows]}")
    f = _json(ctx, f"{R}/facts.json")
    d, c, r, rp = f.get("deposit", {}), f.get("checkpoint", {}), f.get("release", {}), f.get("release", {}).get("replay", {})
    denomination = "1000000000000000"
    replay = _text(ctx, f"{R}/eth/replay.txt").lower()
    need = {
        "the denomination is 0.001 ETH": d.get("denominationWei") == denomination,
        "the holder was minted the denomination, then debited all of it":
            f.get("claim", {}).get("holdingAfterClaim") == denomination and f.get("burn", {}).get("holdingAfterBurn") == "0",
        "the checkpoint counted the one burn": str(c.get("burnCount")) == "1",
        "the vault's final state is the checkpoint's new state":
            str(c.get("vaultFinalState", "")).lower() == str(c.get("newState", "-")).lower(),
        "the vault accepted the checkpoint's burn root": c.get("burnRootAccepted") is True,
        "the Release event pays out the denomination burnt": r.get("amountWei") == denomination,
        "the fresh address holds that amount less the relay fee and the credited fees":
            int(r.get("recipientBalanceWei", 0)) == int(r.get("amountWei", 0)) - int(r.get("relayFeeWei", 0))
            - int(r.get("creditedFeesWei", 0)) and int(r.get("recipientBalanceWei", 0)) > 0,
        "the same release refused with NullifierAlreadyUsed (eth/replay.txt), the nullifier marked used":
            rp.get("callExit", 0) != 0 and rp.get("revertSelector") == "0xcad2ae02" and "0xcad2ae02" in replay
            and rp.get("nullifierUsed") is True and r.get("replayRefused") is True,
    }
    problems += [f"{R}/facts.json: {k}" for k, v in need.items() if not v]
    cp = _json(ctx, f"{R}/checkpoint/cp-ci-b.json")
    if str(cp.get("burnCount")) != "1" or str(cp.get("burnRoot", "")).lower() != str(c.get("burnRoot", "-")).lower():
        problems.append(f"{R}/checkpoint/cp-ci-b.json: not one burn under facts.json's burn root")
    # The journal the guest computed (cp-ci-b.json's, equal to the native one per exec.txt) is what the vault reads:
    # every other statement of the checkpoint (cp-ci-b.json's fields, facts.json, the vault's parameters, the relayer's
    # events, the sequencer's chain as exported) is held to its words (review round 9: a summary edited alone passed).
    params, identity = _json(ctx, f"{R}/params.json"), _json(ctx, f"{R}/identity.json")
    events = [json.loads(l) for l in _text(ctx, f"{R}/eth/relayer.jsonl").splitlines() if l.strip()]
    starts = [e for e in events if e.get("event") == "start"]
    finalized = [e for e in events if e.get("event") == "finalized"]
    chain = {row.get("block"): row.get("hash") for row in
             csv.DictReader(io.StringIO(_text(ctx, f"{R}/lez/export/chain.tsv")), delimiter="\t")}
    w = _journal_words(cp.get("journal"))
    if not w or len(starts) < 2 or len(finalized) != 1:
        problems.append(f"{R}/checkpoint/cp-ci-b.json, eth/relayer.jsonl: no 17-word journal, or not the relayer's rounds "
                        "before and after one finalized checkpoint")
    else:
        u = lambda i: int.from_bytes(w[i], "big")  # noqa: E731
        x = lambda i: w[i].hex()  # noqa: E731
        fin, first, last = finalized[0], starts[0], starts[-1]
        for name, got, wants in (
                ("word 0, the checkpoint domain", x(0), [CHECKPOINT_DOMAIN]),
                ("word 1, Sepolia's chain id", u(1), [11155111, identity.get("chainId"), _int(cp.get("evmChainId"))]),
                ("word 2, the vault", x(2), [_h32(identity.get("vault")), _h32(f.get("vault")), _h32(cp.get("vault")),
                                             _h32(first.get("vault"))]),
                ("word 3, the configuration", x(3), [_h32(params.get("lezConfigId")), _h32(identity.get("configId")),
                                                     _h32(f.get("configId")), _h32(cp.get("lezConfigId")),
                                                     _h32(first.get("configId"))]),
                ("words 4-5, the floors", (u(4), u(5)), [(params.get("nMin"), params.get("tMin")),
                                                         (cp.get("nMin"), cp.get("tMin"))]),
                ("word 6, the parent state (the vault's genesis, its state before)", x(6),
                 [_h32(params.get("genesisState")), _h32(identity.get("genesisState")), _h32(cp.get("parentState")),
                  _h32(first.get("finalState"))]),
                ("word 7, the new state (the vault's state after)", x(7),
                 [_h32(cp.get("newState")), _h32(c.get("newState")), _h32(c.get("vaultFinalState")),
                  _h32(fin.get("newState")), _h32(last.get("finalState"))]),
                ("word 8, the burn root", x(8), [_h32(cp.get("burnRoot")), _h32(cp.get("burnRootCheck")),
                                                 _h32(c.get("burnRoot")), _h32(fin.get("burnRoot"))]),
                ("word 9, one burn", u(9), [1, _int(cp.get("burnCount")), _int(c.get("burnCount")),
                                            _int(fin.get("burnCount"))]),
                ("word 10, the imported leaves", u(10), [1, _int(cp.get("importedLeafCount"))]),
                ("word 11, not a sunset", u(11), [0, int(cp.get("sunset") is not False)]),
                ("word 12, the echo nonce (zero under rule (B))", u(12), [0, _int(cp.get("echoNonce"))]),
                ("word 13, the tip (the chain's whole length)", u(13), [_int(cp.get("tipId")), _int(cp.get("blocks")),
                                                                         _int(c.get("tipId"))]),
                ("word 14, the tip's hash (the exported chain's, the sequencer's own log's)", x(14),
                 [_h32(cp.get("tipHash")), _h32(chain.get(str(u(13)), "")),
                  _h32(next(iter(re.findall(rf"Publishing block block_id={u(13) + 1} pin=([0-9a-f]{{64}})",
                                            _text(ctx, f"{ROUNDTRIP_2}/zone/logs/sequencer.log"))), ""))]),
                ("words 15-16, the key set", (u(15), u(16)),
                 [(cp.get("n"), cp.get("t")), (cp.get("n"), cp.get("attestors")),
                  tuple(int(x) for x in (re.findall(r"n = (\d+), t = (\d+)", str(cp.get("description"))) or [("-1", "-1")])[0])])):
            if any(got != want for want in wants):
                problems.append(f"{R}: the checkpoint journal's {name} is not what the records say "
                                f"({got} against {wants})")
    # The sequencer's own chain: every block with its own hash, none relinked (a relinked chain is a rewritten one).
    if any(type(cp.get(k)) is not int or cp.get(k) != 0 for k in ("staleHashes", "relinkedBlocks")):
        problems.append(f"{R}/checkpoint/cp-ci-b.json: the checkpoint's chain was relinked ({cp.get('staleHashes')} stale "
                        f"hashes, {cp.get('relinkedBlocks')} relinked blocks): not the sequencer's own")
    exec_line = [l for l in _text(ctx, f"{R}/checkpoint/exec.txt").splitlines() if l.startswith("{")]
    image_ids = _text(ctx, IMAGE_IDS)
    # The run's rule (B) guest is checkpoint_b_lez040 before internal review F-1 (17-word journal): docs/image-ids.md
    # keeps that build under Superseded as `checkpoint_b_lez040_pre_f1` (its v0.4.0 table holds the post-F-1 one).
    lez040_id = re.search(r"`" + PRE_F1_ROW + r"` \| `(0x[0-9a-f]{64})`", image_ids)
    try:
        ex = json.loads(exec_line[-1])
    except (IndexError, ValueError):
        ex = {}
    if not lez040_id or ex.get("image_id") != lez040_id.group(1) or ex.get("journal_equals_native") is not True:
        problems.append(f"{R}/checkpoint/exec.txt: the rule (B) guest that ran is not docs/image-ids.md's {PRE_F1_ROW}, "
                        "or its journal is not the native one")
    if (cp.get("guest") != "checkpoint_b_lez040" or ex.get("input_bytes") != cp.get("inputBytes")
            or ex.get("journal_bytes") != 17 * 32):
        problems.append(f"{R}/checkpoint/cp-ci-b.json, exec.txt: not checkpoint_b_lez040's checkpoint, or the guest ran on "
                        "another input or journal size")
    if (str(params.get("checkpointImageIdB", "")).lower() != _docs_image_id(image_ids, PRE_F1_ROW)
            or str(params.get("releaseImageId", "")).lower() != _docs_image_id(image_ids, "release_31")):
        problems.append(f"{R}/params.json: the vault does not pin docs/image-ids.md's {PRE_F1_ROW} and release_31")
    user = lambda name: _text(ctx, f"{R}/user/{name}")  # noqa: E731
    _user_outputs(ctx, R, problems, denomination)  # review round 11: not facts.json's summary alone
    # The relayer's own events of the release: its transaction, the relay fee it was paid, the fees it collected.
    rel = next((e.get("result", {}) for e in events if e.get("event") == "job-done" and e.get("job") == "release.json"), {})
    fees = [e for e in events if e.get("event") == "fees-collected"]
    if (rel.get("tx") != r.get("tx") or rel.get("relayFee") != r.get("relayFeeWei") or rel.get("paid") != r.get("relayFeeWei")
            or len(fees) != 1 or fees[0].get("amount") != r.get("creditedFeesWei")
            or str(rel.get("recipient", "")).lower() != str(f.get("burn", {}).get("recipient", "-")).lower()):
        problems.append(f"{R}/eth/relayer.jsonl: the relayer's release (its transaction, relay fee, recipient) or the fees "
                        "it collected are not facts.json's")
    if "journal equal to the native one" not in user("16-release.txt") or " release " not in user("16-release.txt").splitlines()[0] + " ":
        problems.append(f"{R}/user/16-release.txt: not the ferrata tool's release with its journal equal to the native one")
    tools = {}
    for line in _text(ctx, f"{ROUNDTRIP_2}/tools.sha256").splitlines():
        parts = line.split()
        if len(parts) == 2:
            tools[parts[1].removeprefix("./")] = parts[0]
    for binary, row in (("ferrata_lez.bin", "ferrata_lez_040"), ("ferrata_bridge.bin", "ferrata_bridge_040"),
                        ("scripted.bin", "scripted_040"), ("checkpoint_b.bin", PRE_F1_ROW),
                        ("release.bin", "release_31")):
        if tools.get(binary) is None or tools.get(binary) != _docs_row(image_ids, row):
            problems.append(f"{ROUNDTRIP_2}/tools.sha256: {binary} is not docs/image-ids.md's {row}")
    adapter = hashlib.sha256(ctx.path(ZONE_ADAPTER).read_bytes()).hexdigest()
    if tools.get("ci_zone") != adapter or not tools.get("ci_zone_040"):
        problems.append(f"{ROUNDTRIP_2}/tools.sha256: ci_zone is not {ZONE_ADAPTER} ({adapter[:12]}…) beside a ci_zone_040")
    monitor, relayer = _client_outputs(ctx, R, problems, denomination)
    if monitor.get("applied") != 2:
        problems.append(f"{R}/clients/monitor-state.json: not the 2 updates V040.md states")
    # The relayer after the round trip finds the vault at the checkpoint's new state and nothing left to checkpoint.
    rstarts = [e for e in relayer if e.get("event") == "start"]
    if (not rstarts or _h32(rstarts[0].get("finalState")) != _h32(c.get("newState"))
            or any(e.get("event") == "checkpoint-needed" for e in relayer)):
        problems.append(f"{R}/clients/relayer-lez.jsonl: the relayer did not find the vault at the checkpoint's new "
                        "state with nothing left to checkpoint")
    calls = [json.loads(l) for l in _text(ctx, f"{R}/clients/chain-calls.jsonl").splitlines() if l.strip()]
    found = []
    stack = list(calls)
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            found += [x for k, x in v.items() if k == "bridge_seed"]
            stack += list(v.values())
        elif isinstance(v, list):
            stack += v
    if not found or any(x != "(not recorded)" for x in found):
        problems.append(f"{R}/clients/chain-calls.jsonl: a bridge seed is recorded ({sum(x != '(not recorded)' for x in found)} "
                        f"of {len(found)} bridge_seed fields), or there is none")
    readme = _flat(_text(ctx, f"{ROUNDTRIP_2}/V040.md"))
    # V040.md's figures, each derived from the record (review round 10: only four fragments were read).
    figures = [f"the sequencer's {cp.get('blocks')} blocks from genesis", f"({ex.get('user_cycles', 0):,} user cycles)",
               f"Sepolia at block {f.get('fork', {}).get('block', 0):,}", f"Sepolia block {f.get('fork', {}).get('block', 0):,} forked",
               f"{_eth(r.get('recipientBalanceWei', 0))} ETH to the fresh address, {_eth(r.get('relayFeeWei', 0))} ETH relay fee, "
               f"{_eth(r.get('creditedFeesWei', 0))} ETH credited fees", "refused: `ALREADY_CLAIMED`",
               "{} transactions with the sequencer's per-block system transactions".format(
                   (re.findall(r"\((\d+) transactions\)", str(cp.get("description"))) or ["-"])[0])]
    if cp.get("staleHashes") == 0 and cp.get("relinkedBlocks") == 0:
        figures += ["(none relinked)", "(`staleHashes` and `relinkedBlocks` are 0 here)"]
    named = {"ferrata_lez_040": "ferrata_lez.bin", "ferrata_bridge_040": "ferrata_bridge.bin", "scripted_040": "scripted.bin",
             "checkpoint_b_lez040": "checkpoint_b.bin", "crown-driver": "crown-driver", "ci_zone_040": "ci_zone_040"}
    pairs = re.findall(r"`([\w.-]+)` \(?`([0-9a-f]{8})…`", readme)
    stated = {name: prefix for name, prefix in pairs if name in named}
    if len(stated) != len(named) or any(tools.get(named[n], "")[:8] != p for n, p in stated.items()):
        problems.append(f"{ROUNDTRIP_2}/V040.md: the tools' hashes it states are not tools.sha256's ({stated})")
    if adapter[:8] + "…" not in readme:
        problems.append(f"{ROUNDTRIP_2}/V040.md: does not state the adapter's hash {adapter[:8]}…")
    problems += [f"{ROUNDTRIP_2}/V040.md: does not state {x!r}" for x in figures if x not in readme]
    secrets = _run_secrets(ctx)
    problems += _secret_hits(ctx, ROUNDTRIP_2, secrets) if secrets else [f"{HOOK}: no PHRASE line to derive the seed from"]
    _secrets_are_the_records(ctx, R, secrets, problems)
    for fragment in ("| release paid | the vault |", "| release again refused | eth_call |", "4 of 4",
                     "the instance active, 2 updates applied",
                     f"checkpoint_b_lez040` `{(lez040_id.group(1) if lez040_id else '-')[:10]}…`"):
        if fragment not in readme:
            problems.append(f"{ROUNDTRIP_2}/V040.md: does not state {fragment!r}")
    fail_if(problems, "the full v0.4.0 round trip's record differs")
    return [f"14 steps ok, fork … release again refused; checkpoint by checkpoint_b_lez040 over the sequencer's own "
            f"blocks, 1 burn, accepted; the ferrata tool's release paid {int(r.get('recipientBalanceWei', 0)):,} wei and "
            "refused again; programs = the *_040 rows; clients exit 0; no bridge seed"]


def _matrix(ctx, run: str, problems: list, want: dict) -> dict:
    m = _json(ctx, f"{run}/matrix.json")
    results = m.get("results", [])
    counted = {s: sum(1 for c in results if c.get("status") == s) for s in ("pass", "fail", "skip")}
    if counted != m.get("summary") or counted != want:
        problems.append(f"{run}/matrix.json: its cells count {counted}; its summary says {m.get('summary')}; the "
                        f"record states {want}")
    if m.get("audit"):
        problems.append(f"{run}/matrix.json: audit findings {m['audit']}")
    for c in results:
        if c.get("status") != "pass":
            continue
        cell = f"{c.get('client')} {c.get('network')} {c.get('build')}"
        if c.get("reason"):
            problems.append(f"{run}/matrix.json: a passed cell carries a failure reason: {cell}")
        methods = c.get("received_methods") or []
        if c.get("expected") != "match":
            if TRANSACTIONS & set(methods):
                problems.append(f"{run}/matrix.json: a refusing cell received a transaction: {cell}: {methods}")
            extra = set(methods) - {"getSequencerStatus"} - READS_AFTER_PROBE.get(c.get("client"), set())
            if extra:
                problems.append(f"{run}/matrix.json: a refusing cell received more than the version probe: {cell}: "
                                f"{sorted(extra)}")
        if not c.get("network", "").startswith("real-"):
            # A stand-in records what it received: the version probe comes first, for every client.
            if methods[:1] != ["getSequencerStatus"]:
                problems.append(f"{run}/matrix.json: {cell}: the version probe was not the first request ({methods[:3]})")
            if c.get("client", "").startswith("rust:"):
                wrong = _rust_verdict(c)
                if wrong:
                    problems.append(f"{run}/matrix.json: {wrong}")
    real = {(c["client"], c["network"], c["build"]): c for c in results if c.get("network", "").startswith("real-")}
    rc3 = real.get(("rust:ferrata:lez-version", "real-rc3", "v0.4.0"))
    v040 = real.get(("rust:ferrata:lez-version", "real-v040", "v0.4.0"))
    if not rc3 or rc3.get("status") != "pass" or rc3.get("exit_code") != 1 or \
            "refused before anything was signed or sent" not in rc3.get("output", ""):
        problems.append(f"{run}/matrix.json: the v0.4.0 build did not refuse the real rc3 zone")
    if not v040 or v040.get("status") != "pass" or v040.get("exit_code") != 0 or "match:" not in v040.get("output", ""):
        problems.append(f"{run}/matrix.json: the v0.4.0 build did not match the real v0.4.0 sequencer")
    for client in ("js:explorer", "js:ferrata-msg", "py:lez-read"):
        for network, tag in (("real-rc3", "v0.4.0-rc3"), ("real-v040", "v0.4.0")):
            c = real.get((client, network, "auto"))
            if not c or c.get("status") != "pass" or not str((c.get("observed") or {}).get("version", "")).startswith(tag):
                problems.append(f"{run}/matrix.json: {client} did not read {network} as {tag}")
    status = _json(ctx, f"{run}/logs/rc3-status.json")
    if (status.get("error") or {}).get("code") != -32601:
        problems.append(f"{run}/logs/rc3-status.json: the rc3 zone did not answer getSequencerStatus with -32601")
    return m


@check(id="lez040-run-matrix", family="record", mode="offline", rows=(), evidence=(309,),
       title="The clients' LEZ-version check on both generations' real sequencers and on unknown answers",
       what=f"{MATRIX_1} and {MATRIX_2}: every cell's status counted (111/0/175 and 120/0/166), no failed cell, no "
            "audit finding; a refusing cell received the version probe and nothing else (lez-read: and the head), no "
            "transaction (sendTransaction, submitSystemApproval); every stand-in cell's first request the probe; each "
            "Rust client's stand-in verdict re-derived from its output and exit status; against the real rc3 zone (which answers "
            "getSequencerStatus -32601) the v0.4.0 ferrata refuses and the explorer, messages CLI and lez-read read "
            "rc3; against the real v0.4.0 sequencer they read v0.4.0 and ferrata matches; in the second run the "
            "relayer's nine stand-in cells pass, getSequencerStatus their only method",
       against="matrix.json's cells (outputs, exit codes, the methods each stand-in received), the rc3 zone's own answer "
               "(logs/rc3-status.json) and the READMEs' counts",
       inputs=(MATRIX_1, MATRIX_2))
def run_matrix(ctx):
    problems = []
    _matrix(ctx, MATRIX_1, problems, {"pass": 111, "fail": 0, "skip": 175})
    m2 = _matrix(ctx, MATRIX_2, problems, {"pass": 120, "fail": 0, "skip": 166})
    relayer = [c for c in m2.get("results", []) if c.get("client") == "rust:ferrata-relayer" and c.get("build") == "v0.4.0"
               and not c.get("network", "").startswith("real-")]
    if len(relayer) != 9 or any(c.get("status") != "pass" or c.get("received_methods") != ["getSequencerStatus"]
                                for c in relayer):
        problems.append(f"{MATRIX_2}/matrix.json: the relayer's nine stand-in cells do not all pass on the version "
                        "probe alone")
    for run, fragment in ((MATRIX_1, "**111 pass, 0 fail, 175 skip**"), (MATRIX_2, "**120 pass, 0 fail, 166 skip**")):
        if fragment not in _flat(_text(ctx, f"{run}/README.md")):
            problems.append(f"{run}/README.md: does not state {fragment}")
    fail_if(problems, "the version matrix's records differ")
    return ["matrix 1: 111 pass, 0 fail, 175 skip; matrix 2: 120 pass, 0 fail, 166 skip; the real rc3 zone refused by "
            "the v0.4.0 ferrata and read as rc3 by the read clients; the real v0.4.0 sequencer matched; the relayer's 9 "
            "stand-in cells pass"]
