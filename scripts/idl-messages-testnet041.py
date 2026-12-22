#!/usr/bin/env python3
"""Every message a transaction sent to Ferrata's two programs on the public LEZ testnet (v0.4.1), read from its blocks,
as vectors for the IDL check (RFP-021 U.4, RFP-022 U.4).

    python3 -I scripts/idl-messages-testnet041.py OUT.json [--first 22130] [--last N] [--cache DIR] [--list FILE]
    RECORDED=OUT.json bash idl/spel-v2/run-at.sh v0.8.1 lez-v0.4.1   # SPEL's decoder reads them

It reads blocks FIRST to LAST (the head by default) with scripts/verify-testnet041.py's client: at most 2 requests a
second, each block's hash recomputed and its link to the one before checked. It sends nothing. OUT.json holds the bytes
(about 1 MB; not committed). `--list FILE` writes one line for each message: block, position, transaction, program,
message, outcome, length, SHA-256.

A transaction's message is the one its root call carries. What one program sends another inside a transaction
(`ImportRoot`'s `Attest`, for example) is not in the block, and neither are a private transaction's own messages.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from verifylib import lez, lez040  # noqa: E402



def verifier():
    spec = importlib.util.spec_from_file_location("verify_testnet041", ROOT / "scripts/verify-testnet041.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def programs(vt) -> dict:
    """{program account (32 bytes): (IDL name, message enum, messages in tag order)} from the run records and IDLs."""
    record = vt.Record([ROOT / "e2e/runs/testnet041-1", ROOT / "e2e/runs/testnet041-bridge-1"])
    out = {}
    for name, account in (("ferrata_attestation", record.run["program"]), ("ferrata_bridge", vt.record_bridge(record))):
        idl = json.loads((ROOT / f"idl/{name}.idl.json").read_text())
        enum = idl["instruction_type"].rsplit("::", 1)[-1]
        variants = next(t for t in idl["types"] if t["name"] == enum)["variants"]
        out[lez.b58decode(account)] = (name, enum, [v["name"] for v in variants])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--first", type=int, default=22130, help="before the attestation program's deployment (block 22,180)")
    ap.add_argument("--last", type=int)
    ap.add_argument("--lez", default="https://testnet.lez.logos.co")
    ap.add_argument("--cache", type=Path, default=ROOT / ".scratch/verify-testnet041")
    ap.add_argument("--list", type=Path)
    a = ap.parse_args()
    vt = verifier()
    ours = programs(vt)
    client = vt.Lez(a.lez, a.cache)
    last = a.last or client.call("getLastBlockId")
    client.scan(a.first, last)
    vectors, lines, counts, prev = [], [], {}, None
    for block_id in range(a.first, last + 1):
        raw = client.blocks[block_id] if block_id in client.blocks else client._cached(block_id)
        block = lez040.decode_block(raw)
        head = block["header"]
        if head["block_id"] != block_id or not block["hash_ok"] or (prev and head["prev_block_hash"] != prev):
            print(f"block {block_id}: its hash, id or link does not check", file=sys.stderr)
            return 1
        prev = head["hash"]
        for i, tx in enumerate(block["transactions"]):
            root = tx.get("root")
            if not root or root["to"]["program_account_id"] not in ours:
                continue
            name, enum, variants = ours[root["to"]["program_account_id"]]
            message = root["message"]
            kind = variants[message[0]] if message and message[0] < len(variants) else "?"
            outcome = lez040.outcome(block, i)
            tx_hash = tx["hash"].hex()
            vectors.append({"name": f"{kind} {block_id}/{i} {tx_hash[:12]}", "program": name, "type": enum,
                            "hex": message.hex()})
            lines.append(f"{block_id}\t{i}\t{tx_hash}\t{name}\t{kind}\t{outcome}\t{len(message)}\t"
                         f"{lez.sha256(message).hex()}")
            counts.setdefault(name, {}).setdefault(kind, 0)
            counts[name][kind] += 1
    a.out.write_text(json.dumps({"vectors": vectors}) + "\n")
    if a.list:
        a.list.write_text("block\tposition\ttransaction\tprogram\tmessage\toutcome\tbytes\tsha256\n" + "\n".join(lines) + "\n")
    print(f"blocks {a.first} to {last} of {a.lez}")
    for name, kinds in sorted(counts.items()):
        print(f"{name}: {sum(kinds.values())} messages: " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
