"""LEZ v0.4.1 (34782113) as scripts/lez-read.py reads it: v0.4.0's layouts, unchanged, plus its one new read.

A library beside verifylib/lez040.py (v0.4.0's layouts) for scripts/lez-read.py. v0.4.1 changes no byte boundary
that lez040.py decodes — block, header, receipts, transactions, witness entries, private actions, fee fallbacks
all keep v0.4.0's borsh shapes (the whole diff is in values):
- the note keystream is keyed by the post-state's commitment, not its nullifier (LEZ #1165,
  lee/state_machine/core/src/encryption/mod.rs): ciphertext values, same lengths;
- signatures are bound to the zone (LEZ #1168, lee/state_machine/src/transaction_message.rs): auth_data values,
  same length (a Schnorr signature either way);
- sequencer_stake's `Message::InitChannelParams` and `SequencerStakeConfig` gain `salt: [u8; 32]` after
  `channel_id` (lez/programs/sequencer_stake/core/src/lib.rs): message payloads, which lez-read shows raw;
- Logos Blockchain 0.4.0 and zone-sdk v0.2.1 (LEZ #1160, #1174): versions, not layouts.

So decoding is lez040's, re-exported below. What v0.4.1 adds on the wire is `getZoneId`
(lez/sequencer/service/rpc/src/lib.rs: `get_zone_id`), the zone of the head state — a `[u8; 32]` as lowercase hex
(lez/sequencer/service/protocol/src/lib.rs, `ZoneId`, serialized like `ChannelId`) — and that read is also how a
v0.4.1 network is told from a v0.4.0 one: both answer getSequencerStatus, only v0.4.1 answers getZoneId (v0.4.0
answers -32601, method not found, as it does for every method it does not serve). Read-only: Rpc041 sends
nothing but reads.
"""
from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request

from verifylib.lez import DecodeError, Reader, Rpc, RpcError
from verifylib.lez040 import (
    SYSTEM_PROGRAMS,
    SYSTEM_UPGRADER,
    system_program_id,
    decode_block,
    decode_transaction,
    outcome,
    classify,
)

__all__ = [
    "SYSTEM_PROGRAMS", "SYSTEM_UPGRADER", "system_program_id", "decode_block", "decode_transaction", "outcome",
    "classify", "classify_zone", "probe", "zone_id", "Rpc041", "DecodeError", "Reader", "Rpc", "RpcError",
]


class Rpc041(Rpc):
    """lez.Rpc with v0.4.1's three reads (getSequencerStatus, getTransactionReceipt, getZoneId); nothing but reads."""

    ALLOWED = Rpc.ALLOWED | frozenset({"getSequencerStatus", "getTransactionReceipt", "getZoneId"})


def _post(url: str, method: str, timeout: float, user_agent: str) -> tuple[int, bytes]:
    """One JSON-RPC read, answered with whatever HTTP status it got (an `RpcError` is the caller's to raise)."""
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": []}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json", "User-Agent": user_agent})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read()


def classify_zone(status: int, body: bytes) -> bool:
    """Whether the answer to getZoneId is v0.4.1's: `True` when it serves a zone (a result, or -31902, not online
    yet), `False` on -32601 (method not found: v0.4.0, or a gateway that does not forward it). Anything else
    raises RpcError."""
    try:
        reply = json.loads(body)
    except ValueError as e:
        raise RpcError(f"getZoneId: HTTP {status} and no JSON-RPC reply") from e
    err = reply.get("error") if isinstance(reply, dict) else None
    if isinstance(err, dict) and isinstance(err.get("code"), int):
        if err["code"] == -32601:
            return False
        if err["code"] == -31902:
            return True
        raise RpcError(f"getZoneId: error {err['code']} ({err.get('message')})")
    result = reply.get("result") if isinstance(reply, dict) else None
    if 200 <= status < 300 and isinstance(result, str) and len(result) == 64:
        try:
            bytes.fromhex(result)
        except ValueError as e:
            raise RpcError(f"getZoneId: {result!r} is not a zone id") from e
        return True
    raise RpcError(f"getZoneId: HTTP {status} without a zone id or a known error")


def probe(url: str, timeout: float = 30.0, user_agent: str = "ferrata-verify/1") -> str:
    """Asks the endpoint for getSequencerStatus (a read) and then, when that names v0.4.0, for getZoneId: 'v0.4.1'
    when it serves one, 'v0.4.0' when it does not, 'before v0.4.0' on getSequencerStatus's -32601. A getZoneId answer
    that names no version (a gateway's HTML error page, an unknown error, a timeout, a failed connection or a broken
    HTTP reply) leaves 'v0.4.0', whose layouts v0.4.1 keeps,
    as the explorer does: reading is the same either way, and only `zone_id` needs the zone itself."""
    family = classify(*_post(url, "getSequencerStatus", timeout, user_agent))
    if family != "v0.4.0":
        return family
    try:
        return "v0.4.1" if classify_zone(*_post(url, "getZoneId", timeout, user_agent)) else "v0.4.0"
    except (RpcError, OSError, http.client.HTTPException):
        # OSError: the second read timed out or the connection failed (urllib's URLError and socket timeouts are
        # OSErrors). http.client.HTTPException: the reply's HTTP framing broke (a truncated body raises IncompleteRead,
        # a garbage status line BadStatusLine) — neither is an OSError, and both escaped before. The status already
        # named v0.4.0's generation, so its layouts stay, as for an unreadable answer.
        return "v0.4.0"


def zone_id(url: str, timeout: float = 30.0, user_agent: str = "ferrata-verify/1") -> bytes:
    """The zone of the endpoint's head state, as `getZoneId` serves it (32 bytes, lowercase hex)."""
    status, body = _post(url, "getZoneId", timeout, user_agent)
    if not classify_zone(status, body):
        raise RpcError(f"getZoneId: HTTP {status} and no zone id (the network is LEZ v0.4.0)")
    reply = json.loads(body)
    result = reply.get("result")
    if not isinstance(result, str):   # -31902: a v0.4.1 sequencer that is not online yet has no zone to serve
        raise RpcError(f"getZoneId: the sequencer is not online yet ({(reply.get('error') or {}).get('message')}); "
                       "no zone to read")
    return bytes.fromhex(result)
