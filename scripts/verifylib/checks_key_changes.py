"""The public LEZ testnet's own key changes, followed by the checkpoint program from the public vault's four keys:
e2e/runs/testnet041-key-changes (EVIDENCE row 352, ADR 0068's correction)."""
from __future__ import annotations

import hashlib
import json

from . import groth16
from .checks_zone import _key_set_hash
from .core import check, fail_if
from .sigs import ed25519_verify

RUN = "e2e/runs/testnet041-key-changes"
CHANGES = "checkpoint/attestor/tests/data/testnet041-key-changes"
INPUTS = "e2e/runs/testnet041-bridge-1/params/inputs.json"      # the public vault's genesis: its keys, T0, configuration
PARAMS = "e2e/runs/testnet041-bridge-1/params/params-A.json"
IMAGE = "250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f"  # checkpoint_lez040, the vault's
TIMEFRAME = 900


def _b(x: str) -> bytes:
    return bytes.fromhex(x.removeprefix("0x"))


def _blake(*parts: bytes) -> bytes:
    return hashlib.blake2b(b"".join(parts), digest_size=32).digest()


def threshold(n: int) -> int:
    """LEZ's threshold for n keys: max(1, min(ceil(2n/3), n - 1))."""
    return max(1, min(-(-2 * n // 3), n - 1))


def state(tip: int, tip_hash: bytes, keys: list, config_tip: bytes) -> bytes:
    """The vault's state digest, for a state with no burn, no import and no sunset."""
    frontier = hashlib.sha256(b"ferrata/burn-frontier/v1" + bytes(32 * 32)).digest()
    return hashlib.sha256(b"ferrata/lez-state/v1" + tip.to_bytes(8, "big") + tip_hash + _key_set_hash(keys, TIMEFRAME)
                          + config_tip + bytes(8) + frontier + bytes(8) + b"\0").digest()


def encode(tx: dict, digest: bytes) -> tuple:
    """(the transaction as hashed: the fork digest, then its operations; the configuration operation's own bytes)."""
    ops = tx["mantle_tx"]["ops"]
    out, config = digest + bytes([len(ops)]), b""
    for op in ops:
        p = op["payload"]
        if op["opcode"] == 0x10:        # ChannelConfigOp
            config = (_b(p["channel"]) + _b(p["parent"]) + len(p["keys"]).to_bytes(2, "little")
                      + b"".join(_b(k) for k in p["keys"]) + p["posting_timeframe"].to_bytes(4, "little")
                      + p["posting_timeout"].to_bytes(4, "little") + p["configuration_threshold"].to_bytes(2, "little")
                      + p["transfer_threshold"].to_bytes(2, "little"))
            out += b"\x10" + config
        elif op["opcode"] == 0:         # the fee's transfer
            out += b"\0" + bytes([len(p["inputs"])]) + b"".join(_b(i) for i in p["inputs"]) + bytes([len(p["outputs"])])
            out += b"".join(int(o["value"]).to_bytes(8, "little") + _b(o["pk"]) for o in p["outputs"])
        else:
            raise ValueError(f"opcode {op['opcode']}: not one a key change carries")
    return out, config


def follow(txs: list, keys: list, config_tip: bytes, digest: bytes, channel: str, problems: list) -> list:
    """Applies each change to (keys, config_tip) by the program's rule; [(keys, config tip, signers)] after each one."""
    out = []
    for name, tx in txs:
        body, op = encode(tx, digest)
        served = tx["mantle_tx"]["hash"]
        payload = next(o["payload"] for o in tx["mantle_tx"]["ops"] if o["opcode"] == 0x10)
        tx_hash = _blake(b"MANTLE_TXHASH_V1", body)
        if tx_hash.hex() != served:
            problems.append(f"{name}: its operations hash to {tx_hash.hex()[:12]}…, not to {served[:12]}…")
        if _b(payload["parent"]) != config_tip:
            problems.append(f"{name}: names the configuration {payload['parent'][:8]}…, not {config_tip.hex()[:8]}…")
        if payload["channel"] != channel.removeprefix("0x") or payload["posting_timeframe"] != TIMEFRAME:
            problems.append(f"{name}: another channel or posting timeframe")
        sigs = tx["ops_proofs"][0]["ChannelMultiSigProof"]["signatures"]
        good = [i for i in sorted(sigs, key=int) if int(i) < len(keys) and ed25519_verify(_b(keys[int(i)]), tx_hash, _b(sigs[i]))]
        if len(good) != len(sigs) or len(good) < threshold(len(keys)):
            problems.append(f"{name}: {len(good)} of {len(sigs)} signatures verify, {threshold(len(keys))} of the "
                            f"{len(keys)} keys before it needed")
        keys, config_tip = [k.removeprefix("0x") for k in payload["keys"]], _blake(op)
        out.append((keys, config_tip, len(good)))
    return out


@check(id="testnet041-key-changes", family="record", mode="offline", evidence=(352,), rows=("RFP-022 F.7",),
       title="The checkpoint program follows the public LEZ testnet's own key changes from the public vault's four keys",
       what=f"{CHANGES}: the channel's four key changes since it was created, each hashed again, its signatures checked "
            f"(Ed25519) against the keys before it, chained from the public vault's genesis keys; {RUN}: the checkpoint of "
            "blocks 15703 to 15713 that carries the first three, its states recomputed, its seal verified",
       against=f"the public vault's genesis ({INPUTS}, {PARAMS}: its genesisState recomputed from the four keys); "
               "verifylib/sigs.py and verifylib/groth16.py (RISC Zero 3.2.0's key)",
       inputs=(RUN, CHANGES, INPUTS, PARAMS))
def _key_changes(ctx):
    problems: list = []
    inputs = json.loads(ctx.path(INPUTS).read_text())
    params = json.loads(ctx.path(PARAMS).read_text())
    channel, t0 = inputs["channel"], inputs["t0"]
    creation, tip0 = [k.removeprefix("0x") for k in channel["keys"]], _b(channel["configTipHash"])
    if state(t0["id"], _b(t0["hash"]), creation, tip0) != _b(params["genesisState"]):
        problems.append(f"{PARAMS}: genesisState is not the state with the four keys of {INPUTS}")
    txs = [(p.name, json.loads(p.read_text())) for p in sorted(ctx.path(CHANGES).glob("*.json"))]
    steps = follow(txs, creation, tip0, _b(params["lezConfig"]["bedrockGenesisId"]), params["lezConfig"]["channelId"], problems)
    if len(txs) != 4:
        problems.append(f"{CHANGES}: {len(txs)} transactions, not 4")
    fail_if(problems, CHANGES)

    meta = json.loads(ctx.path(f"{RUN}/key-changes.json").read_text())
    journal = _b(ctx.path(f"{RUN}/journal.hex").read_text().strip())
    word = [journal[i:i + 32] for i in range(0, len(journal), 32)]
    keys, tip, _ = steps[2]
    parent = state(meta["parentTipId"], _b(meta["parentTipHash"]), creation, tip0)
    new = state(meta["tipId"], _b(meta["tipHash"]), keys, tip)
    want = {"the vault's lezConfigId": (word[3], _b(params["lezConfigId"])), "the parent state, with the four keys": (word[6], parent),
            "the new state, with the five keys of the third change": (word[7], new),
            "the journal of the native run": (journal, _b(meta["journal"])),
            "n and t of the new keys": ((int.from_bytes(word[15], "big"), int.from_bytes(word[16], "big")), (len(keys), threshold(len(keys)))),
            "the changes the input carries": ([c["tx"] for c in meta["keyChanges"]], ["0x" + tx["mantle_tx"]["hash"] for _, tx in txs[:3]]),
            "the supporting keys": (len({s["signer"] for s in meta["support"]} & {"0x" + k for k in keys}), threshold(len(keys)))}
    problems += [f"{RUN}: {what} differs" for what, (got, expected) in want.items() if got != expected]
    fail_if(problems, RUN)
    ok, release, why = groth16.verify_seal(_b(ctx.path(f"{RUN}/seal.hex").read_text().strip()), _b(IMAGE), hashlib.sha256(journal).digest())
    if not ok or release != "3.2.0":
        problems.append(f"{RUN}/seal.hex: {why or f'a seal of RISC Zero {release}, not 3.2.0'}")
    fail_if(problems, RUN)
    names = " → ".join([str(len(creation))] + [str(len(k)) for k, _, _ in steps])
    return [f"the channel's keys, from the public vault's genesis: {names}; signatures of {', '.join(str(n) for _, _, n in steps)} keys "
            f"of those before, all valid; the last configuration {steps[3][1].hex()[:8]}…",
            f"the checkpoint of block {meta['tipId']} continues a state with the {len(creation)} keys and ends in one with {len(keys)}, "
            f"supported by {len(meta['support'])} of them; its seal verifies with RISC Zero 3.2.0's key for the vault's image id"]
