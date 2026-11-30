"""Offline checks of the bridge's round trip on a LEZ v0.4.0 zone whose light client follows a local devnet's own
consensus layer (e2e/runs/zone-bridge-v040-realcl; the devnet: e2e/realcl/devnet.sh).

:func:`devnet_lc` recomputes, with the Python standard library, what binds the LEZ side to the devnet: the devnet's
configuration as the node answered it (its spec, genesis) against the run's config.yaml and the instance's chain.json;
the hash tree roots and Merkle branches of the bootstrap, the period update and each capture's finality update; that
each capture's execution header is the block its finality update finalizes (keccak of the RLP header against the
light-client header's block hash) and that its account proof hangs from that header's state root; and that the LEZ
instance session A created is the instance of that configuration and checkpoint (its id recomputed from the borsh of
the configuration, as lez/wire's `instance_id`); and the sync committee's BLS signatures: the bootstrap's 512 keys
(decompressed, in G1's r-torsion, summing to its aggregate key) and every recorded update's aggregate signature by its
participants over its signing root, under the devnet's genesis validators root and fork versions (FastAggregateVerify,
scripts/verifylib/bls12381.py; the Rust differential, helios_step_oracle.rs, replays the same files through Helios and
the program's step path); and that the LEZ transactions that applied them carry these files byte for byte
(:func:`lez_applied`: session B's driver export of the zone's blocks, each block from session A's Init to the
checkpoint's tip rehashed and chained to the proven tip). :func:`roundtrip` of checks_zone_v040 runs over the same
record for the zone, the attestations, the proofs and the vault.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import subprocess
import tarfile

from . import bls12381, checks_f7, checks_zone_v040, lez040
from .checks_zone import _uint, _words
from .core import check, fail_if
from .lez import Reader

RUN = "e2e/runs/zone-bridge-v040-realcl"
FORKS = ["GENESIS", "ALTAIR", "BELLATRIX", "CAPELLA", "DENEB", "ELECTRA", "FULU", "GLOAS", "HEZE"]
SLOTS_PER_EPOCH, EPOCHS_PER_PERIOD, COMMITTEE = 32, 256, 512
PK = 48
COMMITTEE_BYTES = COMMITTEE * PK + PK
# crates/ferrata-core/src/merkle.rs
GINDEX = {
    "current_sync_committee": {"electra": 86, "gloas": 2945},
    "next_sync_committee": {"electra": 87, "gloas": 2946},
    "finalized_root": {"electra": 169, "gloas": 735},
    "execution": {"electra": 25},  # the execution payload header's root in the body (Capella to Electra)
    "execution_block_hash": {"gloas": 2856},
}
GLOAS_HEADER = 112 + 32 + 11 * 32
ELECTRA_BOOTSTRAP_FIXED = 4 + COMMITTEE_BYTES + 6 * 32
ELECTRA_UPDATE_FIXED = 4 + COMMITTEE_BYTES + 6 * 32 + 4 + 7 * 32 + 160 + 8
GLOAS_UPDATE = GLOAS_HEADER + COMMITTEE_BYTES + 11 * 32 + GLOAS_HEADER + 9 * 32 + 160 + 8
GLOAS_FINALITY_UPDATE = 2 * GLOAS_HEADER + 9 * 32 + 160 + 8
DOMAIN = b"ferrata-lez/v1/"  # lez/wire's tagged hashes
BRIDGE_DOMAIN = b"ferrata-lez/v1/bridge/"  # lez/bridge-wire's
ZERO = bytes(32)


def sha(*parts: bytes) -> bytes:
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.digest()


def merkleize(chunks: list[bytes], limit: int | None = None) -> bytes:
    n = 1
    while n < max(len(chunks), limit or 1):
        n *= 2
    layer = list(chunks) + [ZERO] * (n - len(chunks))
    while len(layer) > 1:
        layer = [sha(layer[i], layer[i + 1]) for i in range(0, len(layer), 2)]
    return layer[0]


def u64(b: bytes, at: int = 0) -> int:
    return int.from_bytes(b[at:at + 8], "little")


def u32(b: bytes, at: int = 0) -> int:
    return int.from_bytes(b[at:at + 4], "little")


def beacon_root(h: bytes) -> bytes:
    """hash_tree_root(BeaconBlockHeader) of its 112-byte encoding."""
    return merkleize([h[0:8] + bytes(24), h[8:16] + bytes(24), h[16:48], h[48:80], h[80:112]])


def _key_root(k: bytes) -> bytes:
    return sha(k[:32], k[32:48] + bytes(16))


def pubkeys_root(c: bytes) -> bytes:
    """hash_tree_root of a SyncCommittee's 512 public keys (48 bytes each, two chunks)."""
    return merkleize([_key_root(c[i * PK:(i + 1) * PK]) for i in range(COMMITTEE)])


def committee_root(c: bytes) -> bytes:
    """hash_tree_root(SyncCommittee): its 512 public keys and the aggregate key."""
    return sha(pubkeys_root(c), _key_root(c[COMMITTEE * PK:COMMITTEE_BYTES]))


def branch_ok(leaf: bytes, branch: list[bytes], gindex: int, root: bytes) -> bool:
    depth = gindex.bit_length() - 1
    if len(branch) != depth:
        return False
    index, node = gindex - (1 << depth), leaf
    for i, sib in enumerate(branch):
        node = sha(sib, node) if (index >> i) & 1 else sha(node, sib)
    return node == root


def chunks(b: bytes) -> list[bytes]:
    return [b[i:i + 32] for i in range(0, len(b), 32)]


def header(b: bytes, layout: str) -> dict:
    """A LightClientHeader: its beacon header, and what its execution part binds (Electra: the payload header's root
    and block hash; Gloas: the block hash)."""
    beacon = b[:112]
    out = {"beacon": beacon, "slot": u64(beacon), "state_root": beacon[48:80], "body_root": beacon[80:112]}
    if layout == "gloas":
        out.update(block_hash=b[112:144], exec_leaf=b[112:144], exec_branch=chunks(b[144:GLOAS_HEADER]),
                   exec_gindex=GINDEX["execution_block_hash"]["gloas"])
    else:  # Electra: beacon, offset of the execution payload header, its 4-node branch, then the payload header
        off = u32(b, 112)
        payload = b[off:]
        out.update(block_hash=payload[32 + 20 + 32 + 32 + 256 + 32 + 8 * 4 + 4 + 32:][:32], exec_leaf=None,
                   exec_branch=chunks(b[116:116 + 128]), exec_gindex=GINDEX["execution"]["electra"], payload=payload)
    return out


def bootstrap(b: bytes) -> dict:
    if len(b) == GLOAS_HEADER + COMMITTEE_BYTES + 11 * 32:
        h = header(b[:GLOAS_HEADER], "gloas")
        return {"layout": "gloas", "header": h, "committee": b[GLOAS_HEADER:GLOAS_HEADER + COMMITTEE_BYTES],
                "branch": chunks(b[GLOAS_HEADER + COMMITTEE_BYTES:])}
    if u32(b) != ELECTRA_BOOTSTRAP_FIXED:
        raise ValueError(f"bootstrap.ssz: not an Electra or Gloas bootstrap ({len(b)} bytes)")
    return {"layout": "electra", "header": header(b[ELECTRA_BOOTSTRAP_FIXED:], "electra"),
            "committee": b[4:4 + COMMITTEE_BYTES], "branch": chunks(b[4 + COMMITTEE_BYTES:ELECTRA_BOOTSTRAP_FIXED])}


def update(b: bytes) -> dict:
    """A LightClientUpdate (Electra or Gloas) or a Gloas LightClientFinalityUpdate."""
    if len(b) == GLOAS_FINALITY_UPDATE:
        H = GLOAS_HEADER
        return {"layout": "gloas", "kind": "finality", "attested": header(b[:H], "gloas"),
                "finalized": header(b[H:2 * H], "gloas"), "finality_branch": chunks(b[2 * H:2 * H + 288]),
                "bits": b[2 * H + 288:2 * H + 352], "signature": b[2 * H + 352:2 * H + 448],
                "signature_slot": u64(b, 2 * H + 448)}
    if len(b) == GLOAS_UPDATE:
        H, C = GLOAS_HEADER, COMMITTEE_BYTES
        fin = H + C + 352
        return {"layout": "gloas", "kind": "period", "attested": header(b[:H], "gloas"), "next": b[H:H + C],
                "next_branch": chunks(b[H + C:fin]), "finalized": header(b[fin:fin + H], "gloas"),
                "finality_branch": chunks(b[fin + H:fin + H + 288]), "bits": b[fin + H + 288:fin + H + 352],
                "signature": b[fin + H + 352:fin + H + 448], "signature_slot": u64(b, len(b) - 8)}
    att, fin = u32(b, 0), u32(b, 4 + COMMITTEE_BYTES + 192)
    if att != ELECTRA_UPDATE_FIXED or not att < fin <= len(b):
        raise ValueError(f"not an Electra or Gloas light-client update ({len(b)} bytes)")
    return {"layout": "electra", "kind": "period", "attested": header(b[att:fin], "electra"),
            "next": b[4:4 + COMMITTEE_BYTES], "next_branch": chunks(b[4 + COMMITTEE_BYTES:4 + COMMITTEE_BYTES + 192]),
            "finalized_raw": b[fin:], "finality_branch": chunks(b[8 + COMMITTEE_BYTES + 192:8 + COMMITTEE_BYTES + 192 + 224]),
            "bits": b[ELECTRA_UPDATE_FIXED - 168:ELECTRA_UPDATE_FIXED - 104],
            "signature": b[ELECTRA_UPDATE_FIXED - 104:ELECTRA_UPDATE_FIXED - 8], "signature_slot": u64(b, ELECTRA_UPDATE_FIXED - 8)}


def rlp_list(b: bytes) -> list[bytes]:
    """The items of an RLP list of byte strings (an execution block header)."""
    def item(at: int) -> tuple[int, int, int]:  # (payload start, payload length, next)
        t = b[at]
        if t < 0x80:
            return at, 1, at + 1
        if t < 0xb8:
            return at + 1, t - 0x80, at + 1 + t - 0x80
        if t < 0xc0:
            n = t - 0xb7
            ln = int.from_bytes(b[at + 1:at + 1 + n], "big")
            return at + 1 + n, ln, at + 1 + n + ln
        if t < 0xf8:
            return at + 1, t - 0xc0, at + 1 + t - 0xc0
        n = t - 0xf7
        ln = int.from_bytes(b[at + 1:at + 1 + n], "big")
        return at + 1 + n, ln, at + 1 + n + ln
    start, length, end = item(0)
    if b[0] < 0xc0 or end != len(b):
        raise ValueError("not one RLP list")
    out, at = [], start
    while at < start + length:
        s0, ln, nxt = item(at)
        out.append(b[s0:s0 + ln])
        at = nxt
    return out


def signers(u: dict) -> int:
    return sum(bin(x).count("1") for x in u["bits"])


DOMAIN_SYNC_COMMITTEE = bytes.fromhex("07000000")
# The vault's deposit tree (bridge/crates/ferrata-bridge-core: encoding.rs, tree.rs): leaf sha256(0x00 ‖ LEAF_TAG ‖
# leafIndex u64 ‖ depositor ‖ token ‖ amount ‖ C), node sha256(0x01 ‖ left ‖ right), depth 32, empty leaves zero.
LEAF_TAG = bytes.fromhex("17b9508a0d0cbf61207c0fcb66f06ed92a6aeec110a54860479f0bf3cd6aff0b")
TREE_DEPTH = 32
DEPOSIT_EVENT = "Deposit(address,uint64,uint64,address,uint256,bytes32)"


def deposit_root(leaves: list[bytes]) -> bytes:
    zero = [ZERO]
    for _ in range(TREE_DEPTH):
        zero.append(sha(b"\x01", zero[-1], zero[-1]))
    level = list(leaves)
    for h in range(TREE_DEPTH):
        if len(level) % 2:
            level.append(zero[h])
        level = [sha(b"\x01", level[i], level[i + 1]) for i in range(0, len(level), 2)] or [zero[h + 1]]
    return level[0] if level else zero[TREE_DEPTH]


def deposit_logs(logs: list, vault: str, topic: str) -> list[dict]:
    """The recorded Deposit logs decoded (crown-driver's add_captures reads them the same way); ValueError if one is
    not the vault's Deposit event."""
    out = []
    for lg in logs:
        if lg["address"].lower() != vault or lg["topics"][0].lower() != topic or len(lg["topics"]) != 3:
            raise ValueError(f"not the vault's Deposit event: {lg.get('transactionHash')}")
        data = bytes.fromhex(lg["data"].removeprefix("0x"))
        if len(data) != 128:
            raise ValueError("a Deposit log's data is not four words")
        w = [data[32 * k:32 * (k + 1)] for k in range(4)]
        out.append({"j": int.from_bytes(w[0], "big"), "leaf_index": int.from_bytes(w[1], "big"),
                    "depositor": bytes.fromhex(lg["topics"][1][-40:]), "token": bytes.fromhex(lg["topics"][2][-40:]),
                    "amount": w[2], "commitment": w[3], "tx": lg["transactionHash"].lower(),
                    "block": int(lg["blockNumber"], 16)})
    return out


def sync_signing_root(attested_beacon: bytes, chain: dict, signature_slot: int) -> bytes:
    """compute_signing_root(attested header, DOMAIN_SYNC_COMMITTEE at the fork of signature_slot - 1's epoch, the
    chain's genesis validators root): the message the sync committee signs (validate_light_client_update)."""
    epoch = (max(signature_slot, 1) - 1) // SLOTS_PER_EPOCH
    version = None
    for v, e in zip(chain["fork_versions"], chain["fork_epochs"]):
        if epoch >= e:
            version = bytes.fromhex(v.removeprefix("0x"))
    gvr = bytes.fromhex(chain["genesis_validators_root"].removeprefix("0x"))
    fork_data_root = sha(version + bytes(28), gvr)
    return sha(beacon_root(attested_beacon), DOMAIN_SYNC_COMMITTEE + fork_data_root[:28])


_COMMITTEES: dict = {}  # committee bytes -> points (pure functions of public data: memoized within one process)
_VERIFIED: dict = {}


def committee_points(committee: bytes) -> list:
    """The 512 public keys of a SyncCommittee as G1 points (each distinct key decompressed and subgroup-checked once);
    ValueError if a key is invalid or the keys do not sum to its aggregate key."""
    if committee in _COMMITTEES:
        return _COMMITTEES[committee]
    cache, pts = {}, []
    for i in range(COMMITTEE):
        k = committee[i * PK:(i + 1) * PK]
        if k not in cache:
            cache[k] = bls12381.g1_decompress(k)
            if cache[k] is None:  # KeyValidate: not the point at infinity
                raise ValueError(f"key {i} is the point at infinity")
        pts.append(cache[k])
    total = None
    for pt in pts:
        total = bls12381.g1_add(total, pt)
    if total != bls12381.g1_decompress(committee[COMMITTEE * PK:COMMITTEE_BYTES]):
        raise ValueError("the keys do not sum to the committee's aggregate key")
    _COMMITTEES[committee] = pts
    return pts


def sync_signature_ok(u: dict, keys: list, chain: dict) -> bool:
    """FastAggregateVerify of the update's sync aggregate by the participants among `keys` (bit i: byte i // 8, bit
    i % 8) over its signing root."""
    part = [keys[i] for i in range(COMMITTEE) if u["bits"][i // 8] >> (i % 8) & 1]
    root = sync_signing_root(u["attested"]["beacon"], chain, u["signature_slot"])
    memo = (tuple(part), root, bytes(u["signature"]))
    if memo not in _VERIFIED:
        _VERIFIED[memo] = bls12381.fast_aggregate_verify(part, root, u["signature"])
    return _VERIFIED[memo]


def config_values(text: str) -> dict:
    v = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9_]+):\s*([^#\n]*)", line)
        if m:
            v[m.group(1)] = m.group(2).strip().strip("'\"")
    return v


def ws_period(total_gwei: int) -> int:
    """crates/ferrata-core/src/ws.rs compute_weak_subjectivity_period on the mainnet configuration (Electra)."""
    churn = max(128_000_000_000, total_gwei // 65_536)
    churn -= churn % 1_000_000_000
    return 256 + 10 * total_gwei // (churn * 2 * 100)


FORK_BYTE = {"electra": 3, "gloas": 4}  # ferrata-core's Fork, as the compact witnesses and Config's store fork name it
ATTEST = {0: "Init", 1: "Open", 2: "Miller", 3: "adoption part", 4: "Finish"}  # the attestation program's instructions


def le32(n: int) -> bytes:
    return n.to_bytes(4, "little")


def summary(c: bytes) -> bytes:
    """ferrata-core's CommitteeSummary of a SyncCommittee: its public keys' root and its aggregate key."""
    return pubkeys_root(c) + c[COMMITTEE * PK:COMMITTEE_BYTES]


def compact_bootstrap(b: bytes) -> bytes:
    """The Init's bootstrap (ferrata-core CompactBootstrap) of a bootstrap.ssz: the fork byte, the light-client header
    (length-prefixed), the committee's summary, its branch."""
    bt = bootstrap(b)
    if bt["layout"] == "electra":
        h, branch = b[ELECTRA_BOOTSTRAP_FIXED:], b[4 + COMMITTEE_BYTES:ELECTRA_BOOTSTRAP_FIXED]
    else:
        h, branch = b[:GLOAS_HEADER], b[GLOAS_HEADER + COMMITTEE_BYTES:]
    return bytes([FORK_BYTE[bt["layout"]]]) + le32(len(h)) + h + summary(bt["committee"]) + branch


def compact_update(b: bytes) -> bytes:
    """An Open's update (ferrata-core CompactUpdate, as scripts/verifylib/lc.py decodes it) of an update's SSZ: the fork
    byte, the attested header, the next committee's summary and branch (a finality update: none, its branch zero), the
    finalized header, the finality branch, the sync aggregate, the signature slot."""
    u, C, H = update(b), COMMITTEE_BYTES, GLOAS_HEADER
    if u["layout"] == "gloas" and u["kind"] == "finality":
        att, fin, nxt = b[:H], b[H:2 * H], b"\0" + bytes(11 * 32)
    elif u["layout"] == "gloas":
        f0 = H + C + 352
        att, fin, nxt = b[:H], b[f0:f0 + H], b"\1" + summary(b[H:H + C]) + b[H + C:f0]
    else:
        a0, f0 = u32(b, 0), u32(b, 4 + C + 192)
        att, fin, nxt = b[a0:f0], b[f0:], b"\1" + summary(b[4:4 + C]) + b[4 + C:4 + C + 192]
    return (bytes([FORK_BYTE[u["layout"]]]) + le32(len(att)) + att + nxt + le32(len(fin)) + fin
            + b"".join(u["finality_branch"]) + u["bits"] + u["signature"] + u["signature_slot"].to_bytes(8, "little"))


def adoption_ok(msg: bytes, committee: bytes, parts: int) -> bool:
    """An adoption part (instruction 3: the part, u32 n, n keys uncompressed as x ‖ y) is its share of `committee`:
    each key's x its compressed key's, y on the curve, with the sign the compressed key's flag names."""
    per = COMMITTEE // parts
    part = msg[1] if len(msg) > 1 else parts
    if part >= parts or len(msg) < 6 or u32(msg, 2) != per or len(msg) != 6 + 96 * per:
        return False
    P = bls12381.P
    for i in range(per):
        pk, k = committee[(part * per + i) * PK:(part * per + i + 1) * PK], msg[6 + 96 * i:6 + 96 * (i + 1)]
        x, y = int.from_bytes(k[:48], "big"), int.from_bytes(k[48:], "big")
        if k[:48] != bytes([pk[0] & 0x1F]) + pk[1:] or not y < P or (y * y - x ** 3 - 4) % P or (y > P - y) != bool(pk[0] & 0x20):
            return False
    return True


def _unzstd(raw: bytes) -> bytes:
    try:
        from compression import zstd  # Python 3.14's standard library
    except ImportError:  # earlier Pythons: the zstd tool, as scripts/scrub_records.py
        return subprocess.run(["zstd", "-q", "-d", "-c"], input=raw, capture_output=True, check=True).stdout
    return zstd.decompress(raw)


def export_blocks(ctx, run: str) -> list[dict]:
    """Session B's driver export (lez/session-b/driver-export.tar.zst, export/blocks.borsh): the zone's blocks from 1 as
    its sequencer served them (borsh Vec<Block>, the program bytecode elided), each read by lez040.decode_block."""
    data = _unzstd(ctx.path(f"{run}/lez/session-b/driver-export.tar.zst").read_bytes())
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        raw = t.extractfile("export/blocks.borsh").read()
    r, out = Reader(raw), []
    for _ in range(r.u32()):
        start = r.pos
        r.take(80)  # the header: id, parent hash, hash, timestamp
        r.vec(lez040.read_transaction)
        r.vec(lez040._receipt)
        r.u8()
        out.append(lez040.decode_block(raw[start:r.pos]))
    r.finish("blocks.borsh")
    return out


def lez_applied(ctx, run: str, exp, config: bytes, cp: bytes, boot_raw: bytes, updates: list, parts: int) -> list[str]:
    """The attestation program's transactions on the zone carry the recorded files byte for byte: the Init the
    configuration, the checkpoint and the compact bootstrap.ssz; each Open the compact form of its update's SSZ (in
    the order the updates were signed: update_<p>, then the captures); the adoption parts the committees' keys, each
    part once and in order. Each block from the Init to the proven tip (the checkpoint journal's words 13 and 14, the
    journal its Groth16 seal proves: checks_zone_v040) recomputes its hash and names its parent's, so the export's
    blocks are the proven chain's; blocks.tsv's rows (one per block) and session A's tip name the same hashes."""
    read = lambda rel: ctx.path(rel).read_bytes()
    blocks = export_blocks(ctx, run)
    ids = [b["header"]["block_id"] for b in blocks]
    if not exp(ids == list(range(1, len(ids) + 1)), "LEZ: the driver export's blocks are not 1.. in order"):
        return []
    a = json.loads(read(f"{run}/lez/session-a/session-a.json"))
    program = bytes.fromhex(a["attestation"]["account"].removeprefix("0x"))
    txs = [(b, i, t) for b in blocks for i, t in enumerate(b["transactions"])
           if t.get("root") and t["root"]["to"]["program_account_id"] == program]
    if not exp(txs, "LEZ: no transaction to the attestation program in the driver export"):
        return []
    first = txs[0][0]["header"]["block_id"]
    # the proven tip: the checkpoint journal's words 13 (id) and 14 (hash)
    burns = json.loads(read(f"{run}/checkpoint/burns.json"))
    meta = json.loads(read(f"{run}/checkpoint/zone-{burns['parent_tip']}-{burns['tip']}.json"))
    words = _words(checks_zone_v040._bytes(meta["journal"]), 17)
    if not exp(words, "LEZ: the checkpoint's journal is not 17 words"):
        return []
    tip, tip_hash = _uint(words[13]), words[14]
    if not exp(first <= tip <= len(blocks), f"LEZ: the driver export does not hold the proven tip {tip} at or above "
               f"the Init's block {first} (it ends at block {len(blocks)})"):
        return []
    exp(blocks[tip - 1]["header"]["hash"] == tip_hash, f"LEZ: the export's block {tip} is not the proven tip (journal word 14)")
    for b in blocks[first - 1:tip]:
        n = b["header"]["block_id"]
        exp(b["hash_ok"], f"LEZ: block {n}'s hash does not recompute from its bytes")
        exp(n == first or b["header"]["prev_block_hash"] == blocks[n - 2]["header"]["hash"],
            f"LEZ: block {n} does not name block {n - 1}'s hash as its parent")
    exp(all(b["header"]["block_id"] <= tip for b, _, _ in txs), f"LEZ: an attestation-program transaction above the proven tip {tip}")
    rows = [ln.split("\t") for ln in read(f"{run}/checkpoint/blocks.tsv").decode().splitlines()[1:]]
    nums = [int(r[0]) for r in rows if len(r) > 1]
    exp(len(nums) == len(set(nums)), "LEZ: checkpoint/blocks.tsv names a block more than once")
    for n, h in ((int(r[0]), r[1]) for r in rows if len(r) > 1):
        if n <= tip:
            exp(blocks[n - 1]["header"]["hash"].hex() == h, f"LEZ: block {n}'s hash is not checkpoint/blocks.tsv's")
    tip_a = int(a["tip"]["id"])
    exp(first <= tip_a <= tip and "0x" + blocks[tip_a - 1]["header"]["hash"].hex() == a["tip"]["hash"],
        f"LEZ: session A's tip {tip_a} is not the export's block between the Init's {first} and the proven tip {tip}")
    # the instructions in order: the Init and its adoption; per update its Open, Miller, the next committee's adoption
    # (a period update), its Finish
    want = [0] + [3] * parts
    for w, raw in updates:
        want += [1, 2] + ([3] * parts if update(raw)["kind"] == "period" else []) + [4]
    got = [t["root"]["message"][:1] for _, _, t in txs]
    if not exp(got == [bytes([d]) for d in want], "LEZ: the attestation program's transactions are "
               f"{[ATTEST.get(g[0], g.hex()) if g else '-' for g in got]}, not {[ATTEST[d] for d in want]}"):
        return []
    committees, at = [bootstrap(boot_raw)["committee"]], []
    opens = iter(updates)
    current, part = None, 0
    for b, i, t in txs:
        n, msg = b["header"]["block_id"], t["root"]["message"]
        exp(lez040.outcome(b, i) == "applied", f"LEZ: block {n}'s {ATTEST[msg[0]]} was not applied")
        if msg[0] == 0:
            L = u32(msg, 235) if len(msg) >= 239 else -1
            exp(len(msg) == 239 + L and msg[1:203] == config, f"LEZ: the Init (block {n}) does not carry the devnet's configuration")
            exp(msg[203:235] == cp, f"LEZ: the Init (block {n}) does not carry the checkpoint")
            exp(msg[239:] == compact_bootstrap(boot_raw), f"LEZ: the Init (block {n}) does not carry bootstrap.ssz byte for byte")
            at.append(f"Init {n}")
            part = 0
        elif msg[0] == 1:
            current = next(opens)
            L = u32(msg, 1) if len(msg) >= 5 else -1
            L2 = u32(msg, 5 + L) if 0 <= L and len(msg) >= 9 + L else -1
            exp(0 <= L2 and len(msg) == 9 + L + L2 and msg[5:5 + L] == compact_update(current[1]),
                f"LEZ: the Open at block {n} does not carry {current[0]}'s update byte for byte")
            if update(current[1])["kind"] == "period":
                committees.append(update(current[1])["next"])
            at.append(f"Open {n} ({current[0]})")
            part = 0
        elif msg[0] == 3:
            exp(msg[1:2] == bytes([part]) and adoption_ok(msg, committees[-1], parts), f"LEZ: the adoption part at block "
                f"{n} is not part {part} of {'the bootstrap' if current is None else current[0]}'s committee's keys")
            part += 1
        else:
            exp(len(msg) == 1, f"LEZ: block {n}'s {ATTEST[msg[0]]} carries data")
    return [f"LEZ: the zone's blocks {first}..{tip} (session B's driver export) recompute their hashes and each names its "
            f"parent's, up to the proven tip {tip} (the checkpoint journal's words 13 and 14); checkpoint/blocks.tsv's rows "
            f"and session A's tip {tip_a} name the same hashes; the attestation program's {len(txs)} transactions there, all applied, carry "
            f"these files byte for byte: {', '.join(at)}: the configuration, the checkpoint and the compact bootstrap; "
            "the compact updates; the adoption parts the bootstrap's and the period update's next committee's keys "
            "(x and the sign of y each)"]


def config_borsh(chain: dict, store_fork: int, adoption_parts: int) -> bytes:
    """borsh(lez/wire Config) in field order."""
    le = lambda v, n: int(v).to_bytes(n, "little")
    out = le(chain["chain_id"], 8) + le(chain["sync_committee_size"], 4) + le(chain["slots_per_epoch"], 8)
    out += le(chain["epochs_per_sync_committee_period"], 8) + le(chain["min_sync_committee_participants"], 8)
    out += b"".join(bytes.fromhex(v.removeprefix("0x")) for v in chain["fork_versions"])
    out += b"".join(le(e, 8) for e in chain["fork_epochs"])
    out += bytes.fromhex(chain["genesis_validators_root"].removeprefix("0x"))
    out += le(chain["genesis_time"], 8) + le(chain["seconds_per_slot"], 8) + le(store_fork, 1) + le(adoption_parts, 1)
    out += le(ws_period(chain["total_active_balance_gwei"]), 8)
    return out


def _mpt(ctx):
    """e2e/crown/mpt.py: eth_getProof's account path and storage paths checked against a state root."""
    spec = importlib.util.spec_from_file_location("crown_mpt", ctx.path("e2e/crown/mpt.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _keccak(ctx):
    spec = importlib.util.spec_from_file_location("fetch_mainnet_e2e", ctx.path("scripts/fetch-mainnet-e2e.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.keccak256


def devnet_lc(ctx, run: str, captures=("capture-1", "capture-2"), adoption_parts: int = 2) -> list[str]:
    problems, lines = [], []
    exp = lambda c, m: c or problems.append(m)
    E, L = f"{run}/eth", f"{run}/eth/lc"
    read = lambda rel: ctx.path(rel).read_bytes()
    js = lambda rel: json.loads(read(rel))
    # -- the pinned clients, the configuration and the node's own answers
    exp(read(f"{E}/PINS") == read("e2e/realcl/PINS"), f"{E}/PINS is not e2e/realcl/PINS")
    cfg = config_values(read(f"{E}/config.yaml").decode())
    chain, spec, gen = js(f"{L}/chain.json"), js(f"{L}/spec.json")["data"], js(f"{L}/genesis.json")["data"]
    for i, f in enumerate(FORKS):
        exp(chain["fork_versions"][i].lower() == cfg[f"{f}_FORK_VERSION"].lower() == str(spec[f"{f}_FORK_VERSION"]).lower(),
            f"{f}_FORK_VERSION: chain.json, config.yaml and the node's spec differ")
        if i:
            exp(chain["fork_epochs"][i] == int(cfg[f"{f}_FORK_EPOCH"]) == int(spec[f"{f}_FORK_EPOCH"]),
                f"{f}_FORK_EPOCH: chain.json, config.yaml and the node's spec differ")
    exp(chain["genesis_validators_root"] == gen["genesis_validators_root"], "genesis validators root: chain.json is not the node's")
    exp(chain["genesis_time"] == int(gen["genesis_time"]) == int(read(f"{E}/genesis-time").decode().strip()),
        "genesis time: chain.json, the node's and the devnet's differ")
    exp(chain["seconds_per_slot"] == int(cfg["SECONDS_PER_SLOT"]) == int(spec["SECONDS_PER_SLOT"]), "SECONDS_PER_SLOT")
    exp(cfg["PRESET_BASE"] == "mainnet" and int(spec["SYNC_COMMITTEE_SIZE"]) == COMMITTEE
        and int(spec["SLOTS_PER_EPOCH"]) == SLOTS_PER_EPOCH and int(spec["EPOCHS_PER_SYNC_COMMITTEE_PERIOD"]) == EPOCHS_PER_PERIOD,
        "not the mainnet preset")
    exp(chain["chain_id"] == int(cfg["DEPOSIT_CHAIN_ID"]) == json.loads(read(f"{E}/el-genesis.out.json"))["config"]["chainId"],
        "chain id: chain.json, config.yaml and the execution genesis differ")
    vals = js(f"{L}/validators.json")["data"]
    exp(len(vals) == chain["active_validators"] and sum(int(v["validator"]["effective_balance"]) for v in vals)
        == chain["total_active_balance_gwei"], "validators.json does not sum to chain.json's total active balance")
    for row in js(f"{L}/SOURCE.json"):
        if row.get("file"):
            body = read(f"{L}/{row['file']}")
            want = row.get("split", {}).get("sha256", row["sha256"])
            exp(hashlib.sha256(body).hexdigest() == want, f"{row['file']}: not the sha256 SOURCE.json recorded")
    # -- the bootstrap: the checkpoint's root and its committee under the header's state root
    boot = bootstrap(read(f"{L}/bootstrap.ssz"))
    cp = bytes.fromhex(chain["checkpoint"]["root"].removeprefix("0x"))
    exp(beacon_root(boot["header"]["beacon"]) == cp, "bootstrap.ssz does not hash to the checkpoint")
    slot = boot["header"]["slot"]
    hdr = js(f"{L}/beacon_header_{slot}.json")["data"]
    exp(hdr["root"] == chain["checkpoint"]["root"], f"beacon_header_{slot}.json is not the checkpoint's")
    gloas_epoch = chain["fork_epochs"][FORKS.index("GLOAS")]
    want_layout = "gloas" if slot // SLOTS_PER_EPOCH >= gloas_epoch else "electra"
    exp(boot["layout"] == want_layout, f"the bootstrap is {boot['layout']}, the fork at slot {slot} is {want_layout}")
    exp(branch_ok(committee_root(boot["committee"]), boot["branch"], GINDEX["current_sync_committee"][boot["layout"]],
                  boot["header"]["state_root"]), "the bootstrap's committee branch does not verify")
    lines.append(f"devnet: {cfg['CONFIG_NAME']}, mainnet preset, {chain['seconds_per_slot']}-second slots, Gloas at epoch "
                 f"{gloas_epoch}, genesis validators root {chain['genesis_validators_root'][:12]}…, {chain['active_validators']} "
                 f"validators ({chain['total_active_balance_gwei'] // 10**9} ETH: weak-subjectivity period "
                 f"{ws_period(chain['total_active_balance_gwei'])} epochs); chain.json = config.yaml = the node's spec and genesis")
    lines.append(f"bootstrap: slot {slot} ({boot['layout']}) hashes to the checkpoint {chain['checkpoint']['root'][:12]}…; "
                 "its 512-key committee's root verifies under the header's state root")
    try:
        keys = committee_points(boot["committee"])
    except ValueError as e:
        keys = None
        problems.append(f"the bootstrap's committee: {e}")
    distinct = len({boot["committee"][i * PK:(i + 1) * PK] for i in range(COMMITTEE)})
    signed = []  # (what, update) whose BLS signature is verified below
    # -- the period update(s): the next committee under the attested state root
    period = chain["checkpoint"]["period"]
    if ctx.path(f"{L}/update_{period}.ssz").exists():
        upd = update(read(f"{L}/update_{period}.ssz"))
        exp(branch_ok(committee_root(upd["next"]), upd["next_branch"], GINDEX["next_sync_committee"][upd["layout"]],
                      upd["attested"]["state_root"]), f"update_{period}: the next committee's branch does not verify")
        exp((upd["signature_slot"] // SLOTS_PER_EPOCH) // EPOCHS_PER_PERIOD == period, f"update_{period}: not signed in period {period}")
        exp(signers(upd) * 3 >= 2 * COMMITTEE, f"update_{period}: {signers(upd)}/512 signers, below two thirds")
        # a finality update (lcbase.py writes no other): its finalized header under the attested state root
        fin_beacon = upd["finalized_raw"][:112] if upd["layout"] == "electra" else upd["finalized"]["beacon"]
        fin_slot = u64(fin_beacon)
        exp(fin_slot > 0 and branch_ok(beacon_root(fin_beacon), upd["finality_branch"],
                                       GINDEX["finalized_root"][upd["layout"]], upd["attested"]["state_root"]),
            f"update_{period}: not a finality update whose finality branch verifies")
        exp(fin_slot <= upd["attested"]["slot"], f"update_{period}: finalized after its attested slot")
        exp(upd["attested"]["slot"] < upd["signature_slot"], f"update_{period}: signed at or before its attested slot")
        signed.append((f"update_{period}", upd))
        lines.append(f"update_{period}: {upd['layout']}, attested slot {upd['attested']['slot']}, signed at {upd['signature_slot']} "
                     f"by {signers(upd)}/512; it finalizes slot {fin_slot}"
                     + (" (the checkpoint)" if beacon_root(fin_beacon) == cp else "")
                     + " (finality branch verified) and its next committee verifies under the attested state root")
    else:
        served = [r for r in js(f"{L}/SOURCE.json") if "/light_client/updates" in r["path"]]
        exp(len(served) == 1 and served[0].get("split", {}).get("finality_update") is False,
            f"no update_{period}.ssz, and SOURCE.json does not record the served one as a non-finality update")
        if served:
            sp = served[0].get("split", {})
            lines.append(f"period {period}'s best update as served (attested slot {sp.get('attested_slot')}, {sp.get('layout')}, "
                         f"sha256 {str(sp.get('sha256'))[:12]}…) is not a finality update: not used; every update the instance "
                         "applies is a finality update signed by the checkpoint period's committee")
    last_period = period
    # -- the captures: each finality update's finalized header binds the capture's execution block
    keccak = _keccak(ctx)
    mpt = _mpt(ctx)
    ident = js(f"{run}/identity.json")
    vault_addr, deployer = ident["vault"].lower(), ident["deployer"].lower()
    manifest = js(f"{run}/manifest.json")["stages"]
    deposit_txs = {t["hash"].lower() for k, rows in manifest.items() if k.startswith("deposit-") for t in rows}
    want_c = {x["j"]: x["commitment"].lower() for x in js(f"{run}/crown.json")["deposits"]}
    last = slot
    for c in captures:
        d = f"{run}/lez/inputs/{c}"
        fu = update(read(f"{d}/finality_update.ssz"))
        fx = js(f"{d}/fixture.json")
        rlp = read(f"{d}/header.rlp")
        fin, att = fu["finalized"], fu["attested"]
        exp(fu["layout"] == "gloas" and fu["kind"] == "finality", f"{c}: not a Gloas finality update")
        exp(keccak(rlp) == fin["block_hash"], f"{c}: header.rlp is not the block the finality update finalizes")
        exp(fx["block_hash"] == "0x" + fin["block_hash"].hex(), f"{c}: fixture.json names another block")
        exp(branch_ok(fin["exec_leaf"], fin["exec_branch"], fin["exec_gindex"], fin["body_root"]),
            f"{c}: the finalized header's block hash branch does not verify")
        exp(branch_ok(att["exec_leaf"], att["exec_branch"], att["exec_gindex"], att["body_root"]),
            f"{c}: the attested header's block hash branch does not verify")
        exp(branch_ok(beacon_root(fin["beacon"]), fu["finality_branch"], GINDEX["finalized_root"]["gloas"], att["state_root"]),
            f"{c}: the finality branch does not verify")
        exp(last < fin["slot"] <= att["slot"] < fu["signature_slot"], f"{c}: slots out of order ({last}, {fin['slot']}, "
            f"{att['slot']}, {fu['signature_slot']})")
        exp(signers(fu) * 3 >= 2 * COMMITTEE, f"{c}: {signers(fu)}/512 signers, below two thirds")
        signed.append((c, fu))
        exp((fu["signature_slot"] // SLOTS_PER_EPOCH) // EPOCHS_PER_PERIOD == last_period,
            f"{c}: signed outside the checkpoint's period (the instance knows only that period's committee)")
        fields = rlp_list(rlp)  # parent, ommers, coinbase, state root, ..., number (index 8)
        exp(int.from_bytes(fields[8], "big") == fx["block"], f"{c}: header.rlp's number is not fixture.json's block")
        exp("0x" + fields[3].hex() == fx["state_root"], f"{c}: header.rlp's state root is not fixture.json's")
        raw_fu = read(f"{d}/finality_update.ssz")
        exp(fx.get("finality_update", {}).get("sha256") == hashlib.sha256(raw_fu).hexdigest(),
            f"{c}: fixture.json records another finality update than finality_update.ssz")
        exp(fx["storage"][0]["address"].lower() == vault_addr, f"{c}: the proof is not of the run's vault")
        proof = js(f"{d}/proof_{fx['storage'][0]['address']}_{fx['block']}.json")["result"]
        try:  # the account's whole path from header.rlp's state root, then each slot's path from its storage root
            got = mpt.check_account_and_slots(fields[3], proof)
            exp(proof["address"].lower() == vault_addr, f"{c}: eth_getProof's address is not the vault")
            want = {x["slot"]: int(x["value"], 16) for x in fx["storage"][0]["slots"]}
            exp(got["slots"] == want, f"{c}: the proven slots are not fixture.json's")
        except ValueError as e:
            problems.append(f"{c}: the vault's proof does not verify under header.rlp's state root: {e}")
            got = {"slots": {}}
        # the deposits: the recorded Deposit logs rebuild the deposit root and count proven at this block (slots 0, 1)
        topic = "0x" + keccak(DEPOSIT_EVENT.encode()).hex()
        try:
            deps = deposit_logs(js(f"{d}/deposits_{fx['block']}.json"), vault_addr, topic)
        except (OSError, ValueError, KeyError) as e:
            deps = []
            problems.append(f"{c}: the deposit logs: {e}")
        leaves = [sha(b"\x00", LEAF_TAG, x["leaf_index"].to_bytes(8, "big"), x["depositor"], x["token"], x["amount"],
                      x["commitment"]) for x in deps]
        proven = got["slots"]
        exp([x["leaf_index"] for x in deps] == list(range(len(deps))), f"{c}: the deposit logs are not leaves 0..n-1")
        exp(len(deps) == proven.get("0x" + "00" * 31 + "01"), f"{c}: {len(deps)} deposit logs, the proven leaf count is "
            f"{proven.get('0x' + '00' * 31 + '01')}")
        exp(deposit_root(leaves) == proven.get("0x" + "00" * 32, -1).to_bytes(32, "big") if proven else False,
            f"{c}: the deposit logs do not rebuild the proven deposit root (slot 0)")
        exp(all(x["block"] <= fx["block"] for x in deps), f"{c}: a deposit log after the captured block")
        exp(all("0x" + x["depositor"].hex() == deployer for x in deps), f"{c}: a deposit not by the run's deployer")
        exp(all(x["tx"] in deposit_txs and "0x" + x["commitment"].hex() == want_c.get(x["j"]) for x in deps),
            f"{c}: a deposit log is not one of the run's deposits (manifest.json, crown.json)")
        lines.append(f"{c}: {len(deps)} Deposit log(s) (the run's deployer and commitments, mined in the manifest's deposit "
                     "transactions) rebuild the deposit root and leaf count proven at the block (slots 0 and 1)")
        lines.append(f"{c}: block {fx['block']} {fx['block_hash'][:12]}… finalized at slot {fin['slot']} (attested {att['slot']},"
                     f" signed at {fu['signature_slot']} by {signers(fu)}/512): keccak(header.rlp) is the finalized header's "
                     "block hash, its branches and the finality branch verify; the vault's account path and its "
                     f"{len(fx['storage'][0]['slots'])} slots verify under that header's state root (e2e/crown/mpt.py)")
        last = fin["slot"]
    # -- the sync committee's signatures: every update's aggregate signature by its participants, over its signing root
    # under the devnet's genesis validators root and fork versions (every update here is signed in the checkpoint's
    # period, by the bootstrap's committee: checked above)
    if keys is not None and not problems:  # (the pairings cost seconds: only over records that hold so far)
        for what, u in signed:
            exp(sync_signature_ok(u, keys, chain), f"{what}: the sync committee's BLS signature does not verify")
        lines.append(f"BLS: the bootstrap's 512 keys ({distinct} distinct) decompressed, in G1's r-torsion and summing to "
                     f"its aggregate key; {len(signed)} sync aggregate signature(s) ({', '.join(w for w, _ in signed)}) "
                     "verified by FastAggregateVerify over each update's signing root (DOMAIN_SYNC_COMMITTEE, the fork "
                     "version at its signature slot - 1, the devnet's genesis validators root): scripts/verifylib/bls12381.py")
    # -- the LEZ instance session A created: the instance of this configuration and checkpoint
    a = js(f"{run}/lez/session-a/session-a.json")
    store_fork = FORK_BYTE[boot["layout"]]
    iid = sha(DOMAIN, b"instance-id", config_borsh(chain, store_fork, adoption_parts), cp)
    account = bytes.fromhex(a["attestation"]["account"].removeprefix("0x"))
    root_id = sha(BRIDGE_DOMAIN, b"attestation-root", account, iid)
    exp(a.get("chain") == "devnet", f"session-a.json: chain {a.get('chain')!r}, not devnet")
    exp(a["instance"]["id"] == "0x" + iid.hex(), "session-a.json's instance is not the devnet configuration's")
    exp(a["instance"]["checkpoint"] == chain["checkpoint"]["root"], "session-a.json's checkpoint is not chain.json's")
    b = js(f"{run}/lez/session-b/session-b.json")
    exp(b.get("instance") == a["instance"]["id"], "session-b.json names another instance than session A's")
    exp(a["attestationRootId"] == "0x" + root_id.hex(),
        "session-a.json's attestationRootId is not H(attestation program, instance of the devnet's configuration)")
    lines.append(f"LEZ instance: session A's attestationRootId {a['attestationRootId'][:12]}… = H(program ‖ instance id), the "
                 "instance id H(config ‖ checkpoint) recomputed over chain.json (genesis validators root, fork versions "
                 "and epochs, slot length, weak-subjectivity period) and the bootstrap's checkpoint")
    # -- the LEZ transactions that applied these files (only over records that hold so far: it reads every block)
    if not problems:
        applied = [(w, f"{L}/{w}.ssz" if w.startswith("update_") else f"{run}/lez/inputs/{w}/finality_update.ssz")
                   for w, _ in signed]
        lines += lez_applied(ctx, run, exp, config_borsh(chain, store_fork, adoption_parts), cp,
                             read(f"{L}/bootstrap.ssz"), [(w, read(rel)) for w, rel in applied], adoption_parts)
    fail_if(problems, f"{run}: the devnet's light-client records differ")
    return lines


def replays(ctx, run: str) -> list[str]:
    """The vault leg's replays: each release's and the candidate's mined calldata called again, each refused with the
    vault's error for it, as vault-checks.json and the run's log record them for the manifest's mined transactions."""
    problems = []
    vc = json.loads(ctx.path(f"{run}/vault-checks.json").read_bytes())
    stages = json.loads(ctx.path(f"{run}/manifest.json").read_bytes())["stages"]
    log = ctx.path(f"{run}/logs/zone-bridge.log").read_text()
    releases = sorted(k for k in stages if k.startswith("release-"))
    want = {k: "NullifierAlreadyUsed" for k in releases} | {"submit": "ParentNotFinal"}
    got = {r["what"]: r for r in vc.get("replaysRefused", [])}
    if set(got) != set(want):
        problems.append(f"replays recorded for {sorted(got)}, expected {sorted(want)}")
    for what, err in want.items():
        r = got.get(what)
        mined = stages[what][-1]["hash"].lower() if what in stages else None
        if r is None:
            continue
        if r["refused"] != err or r["transaction"].lower() != mined:
            problems.append(f"{what}: replay row {r} is not {err} for the mined {mined}")
        if f"{what} (transaction {mined}) called again: refused ({err})" not in log:
            problems.append(f"{what}: the run's log does not record its replay refused with {err}")
    fail_if(problems, f"{run}: the replays differ")
    return [f"replays: {', '.join(f'{w} {e}' for w, e in want.items())}, each for the manifest's mined transaction, as "
            "vault-checks.json and the run's log record them (an eth_call of the mined calldata; not re-executed here)"]


@check(id="lez040-run-zone-bridge-realcl", family="record", mode="offline", tier="quick", rows=("RFP-022 F.7",),
       evidence=(315,), title="LEZ v0.4.0 bridge round trip on a devnet with a real consensus layer, rebuilt from its record",
       what="the devnet's configuration against its node's answers; the sync committee's BLS signatures of every recorded "
            "update (FastAggregateVerify, standard library); the bootstrap's, period update's and finality "
            "updates' roots and branches; each capture's block bound to its finality update; the LEZ instance's id over "
            "the devnet's configuration; the LEZ transactions that applied these files carry them byte for byte (session "
            "B's driver export, its blocks chained to the proven tip); then the round trip's attestations, burns, proofs and vault (checks_zone_v040)",
       against="the run's eth/ (config, genesis, the beacon node's light-client answers), lez/ (session A, the captures) "
               "and the round trip's zone, checkpoint, release and vault records",
       inputs=(RUN, "e2e/realcl/PINS", "e2e/crown/mpt.py", "scripts/fetch-mainnet-e2e.py", checks_f7.DEPLOY_SCRIPT,
               checks_f7.TEST_ERC20))
def zone_v040_realcl(ctx):
    lines = devnet_lc(ctx, RUN)
    # the whole round trip: without the vault leg's records roundtrip() fails (it reads vault-checks.json)
    # (roundtrip's ancestry limit does not hold here: lez_applied rebuilt the chain from the Init to the proven tip)
    lines += [x.replace("but LEZ ancestry/descendance is not independently rebuilt from zone blocks",
                        "and LEZ ancestry is rebuilt above from session B's driver export (the Init's block to the proven tip)")
              for x in checks_zone_v040.roundtrip(ctx, RUN, checks_zone_v040.IMAGE_B, checks_zone_v040.RELEASE_ID,
                                                  require_release="3.1.0")]
    lines += replays(ctx, RUN)
    return lines
