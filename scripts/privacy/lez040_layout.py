#!/usr/bin/env python3
"""Byte-exact LEZ v0.4.0 LeeTransaction layout decoder.

The source of truth is logos-execution-zone a255b42c (v0.4.0), plus
risc0-zkvm 3.1.0 and its risc0-binfmt 3.0.6 dependency. No third-party
packages are used. Ranges are absolute offsets in the supplied transaction;
``length`` leaves are borsh's u32 count/prefix, not part of the payload.

Ferrata's delivery ``MessageData`` is an opaque Vec<u8> to LEZ. For field
correlation, this module additionally recognises the bridge messages used by
the privacy suite, native-token Credit, and StateReply. Unrecognised payloads
remain a single ``payload`` leaf.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Callable, Iterable, Sequence

Range = tuple[int, int, str]


class _Reader:
    def __init__(self, data: bytes, start: int = 0, end: int | None = None):
        self.data = data
        self.pos = start
        self.end = len(data) if end is None else end
        self.out: list[Range] = []
        if not 0 <= start <= self.end <= len(data):
            raise ValueError("invalid reader bounds")

    def fail(self, message: str) -> ValueError:
        return ValueError(f"offset {self.pos}: {message}")

    def take(self, size: int, path: str) -> int:
        if size < 0 or self.pos + size > self.end:
            raise self.fail(f"need {size} bytes for {path}, have {self.end - self.pos}")
        start = self.pos
        self.pos += size
        if path:
            self.out.append((start, size, path))
        return start

    def fixed(self, size: int, path: str) -> None:
        self.take(size, path)

    def integer(self, size: int, path: str) -> int:
        start = self.take(size, path)
        return int.from_bytes(self.data[start:self.pos], "little")

    def count(self, path: str) -> int:
        value = self.integer(4, path)
        # Every collection decoded here has elements of at least one byte.
        if value > self.end - self.pos:
            raise self.fail(f"implausible count {value} at {path}")
        return value

    def variant(self, path: str, maximum: int) -> int:
        value = self.integer(1, path)
        if value > maximum:
            raise self.fail(f"invalid variant {value} at {path}; maximum is {maximum}")
        return value

    def sub(self, size: int) -> "_Reader":
        if size < 0 or self.pos + size > self.end:
            raise self.fail(f"declared subobject of {size} bytes exceeds input")
        child = _Reader(self.data, self.pos, self.pos + size)
        self.pos += size
        return child

    def adopt(self, child: "_Reader") -> None:
        if child.pos != child.end:
            raise ValueError(f"offset {child.pos}: {child.end - child.pos} trailing subobject bytes")
        self.out.extend(child.out)

    def done(self) -> None:
        if self.pos != self.end:
            raise self.fail(f"{self.end - self.pos} unconsumed bytes")

    def vector(self, path: str, item: Callable[[str, int], None]) -> None:
        count = self.count(path + ".length")
        for index in range(count):
            item(f"{path}[{index}]", index)

    def option(self, path: str, value: Callable[[str], None]) -> bool:
        tag = self.variant(path + ".option", 1)
        if tag:
            value(path + ".value")
        return bool(tag)


def _actor(r: _Reader, path: str, combined: bool = False) -> None:
    if combined:
        r.fixed(64, path + ".actor")
    else:
        r.fixed(32, path + ".account_id")
        r.fixed(32, path + ".program_account_id")


def _bytes(r: _Reader, path: str) -> None:
    size = r.count(path + ".length")
    r.fixed(size, path)


def _validity_window(r: _Reader, path: str) -> None:
    r.option(path + ".from", lambda p: r.integer(8, p))
    r.option(path + ".to", lambda p: r.integer(8, p))


def _validity(r: _Reader, path: str) -> None:
    _validity_window(r, path + ".blocks")
    _validity_window(r, path + ".timestamps")


def _note(r: _Reader, path: str) -> None:
    _bytes(r, path + ".ciphertext")
    _bytes(r, path + ".epk")


def _public_context(r: _Reader, path: str) -> None:
    count = r.count(path + ".actors.length")
    for i in range(count):
        p = f"{path}.actors[{i}]"
        _actor(r, p, combined=True)
        r.variant(p + ".authority", 1)
    r.vector(path + ".authorized_accounts", lambda p, _: r.fixed(32, p))
    r.vector(path + ".promotions", lambda p, _: r.integer(8, p))
    r.vector(path + ".private_signers", lambda p, _: _actor(r, p, combined=True))


def _delivery(r: _Reader, path: str) -> None:
    _actor(r, path + ".envelope.from")
    _actor(r, path + ".envelope.to")
    _message_data(r, path + ".envelope.message")
    r.vector(path + ".grants", lambda p, _: _actor(r, p, combined=True))
    r.vector(path + ".pda_seeds", lambda p, _: r.fixed(32, p))


def _boundary(r: _Reader, path: str) -> None:
    def step(p: str, _: int) -> None:
        kind = r.variant(p + ".variant", 3)
        if kind == 0:
            _delivery(r, p + ".out")
        elif kind == 1:
            _delivery(r, p + ".in")
        # EndPrivateSubtree and EndPublicSubtree have no payload.

    r.vector(path, step)


def _root_call(r: _Reader, path: str) -> None:
    _actor(r, path + ".to")
    _message_data(r, path + ".message")


def _publication(r: _Reader, p: str, _: int) -> None:
    kind = r.variant(p + ".variant", 1)
    if kind == 0:
        _actor(r, p + ".Clear.from")
        _actor(r, p + ".Clear.to")
        _message_data(r, p + ".Clear.message")
    else:
        r.fixed(32, p + ".Sealed.commitment")
        _note(r, p + ".Sealed.note")


def _private_action(r: _Reader, p: str, _: int) -> None:
    r.fixed(32, p + ".nullifier")
    r.fixed(32, p + ".root")
    r.fixed(32, p + ".commitment")
    _note(r, p + ".encrypted_post_state")


def _program_image_claim(r: _Reader, p: str, _: int) -> None:
    kind = r.variant(p + ".variant", 1)
    if kind == 0:
        r.fixed(32, p + ".Disclosed.account_id")
        r.fixed(32, p + ".Disclosed.image_id")
    else:
        r.fixed(32, p + ".Undisclosed.root")


def _fee_fallback(r: _Reader, p: str) -> None:
    r.fixed(32, p + ".nullifier")
    r.fixed(32, p + ".root")
    r.fixed(32, p + ".commitment")
    _bytes(r, p + ".ciphertext")
    _boundary(r, p + ".boundary")


def _proven_fee(r: _Reader, p: str) -> None:
    r.option(p + ".refund_to", lambda q: r.fixed(32, q))
    r.integer(8, p + ".tip")
    r.option(p + ".fallback", lambda q: _fee_fallback(r, q))


def _private_execution(r: _Reader, p: str) -> None:
    _boundary(r, p + ".boundary")
    r.vector(p + ".async_messages", lambda q, i: _publication(r, q, i))
    r.vector(
        p + ".recovery_bindings",
        lambda q, _: (r.fixed(32, q + ".address"), _note(r, q + ".note")),
    )
    r.option(p + ".public_root", lambda q: _root_call(r, q))
    r.vector(p + ".private_actions", lambda q, i: _private_action(r, q, i))
    _validity(r, p + ".validity")
    r.vector(p + ".program_image_claims", lambda q, i: _program_image_claim(r, q, i))
    r.option(p + ".proven_fee", lambda q: _proven_fee(r, q))


def _fee_declaration(r: _Reader, p: str) -> None:
    r.fixed(32, p + ".payer")
    r.integer(8, p + ".gas_limit")
    r.integer(8, p + ".tip")
    r.integer(16, p + ".max_fee")


def _admission_evidence(r: _Reader, p: str, _: int) -> None:
    kind = r.variant(p + ".variant", 1)
    if kind == 0:
        r.variant(p + ".Key.key_type", 0)
        r.fixed(32, p + ".Key.key_commitment")
    else:
        r.fixed(32, p + ".Pda.program")
        r.fixed(32, p + ".Pda.seed")


def _signing_key(r: _Reader, p: str) -> None:
    r.variant(p + ".key_type", 0)
    r.fixed(32, p + ".key_commitment")


def _public_witness_entry(r: _Reader, p: str, _: int) -> None:
    _bytes(r, p + ".auth_data")
    _signing_key(r, p + ".next")


def _system_state(r: _Reader, p: str) -> None:
    r.integer(4, p + ".pc")
    r.fixed(32, p + ".merkle_root")


def _perhaps(r: _Reader, p: str, value: Callable[[str], None]) -> None:
    kind = r.variant(p + ".maybe_pruned", 1)
    if kind == 0:
        value(p + ".Value")
    else:
        r.fixed(32, p + ".Pruned.digest")


def _receipt_claim(r: _Reader, p: str) -> None:
    _perhaps(r, p + ".pre", lambda q: _system_state(r, q))
    _perhaps(r, p + ".post", lambda q: _system_state(r, q))
    exit_code = r.variant(p + ".exit_code.variant", 3)
    if exit_code in (0, 1):
        r.integer(4, p + ".exit_code.user_exit")

    # Input is uninhabited in risc0-binfmt 3.0.6. Value(Some(Input)) is malformed.
    def input_value(q: str) -> None:
        if r.option(q, lambda unused: r.fail("uninhabited Input cannot be present")):
            raise r.fail("uninhabited Input cannot be present")

    _perhaps(r, p + ".input", input_value)
    _perhaps(r, p + ".output", lambda q: r.option(q, lambda s: _output(r, s)))


def _output(r: _Reader, p: str) -> None:
    _perhaps(r, p + ".journal", lambda q: _bytes(r, q))
    _perhaps(r, p + ".assumptions", lambda q: _assumptions(r, q))


def _assumptions(r: _Reader, p: str) -> None:
    def assumption(q: str, _: int) -> None:
        _perhaps(
            r,
            q,
            lambda s: (r.fixed(32, s + ".claim"), r.fixed(32, s + ".control_root")),
        )

    r.vector(p, assumption)


def _inner_receipt(parent: _Reader, size: int, p: str) -> None:
    r = parent.sub(size)
    kind = r.variant(p + ".kind", 3)
    if kind == 1:
        word_count = r.count(p + ".Succinct.seal.length")
        if word_count > (r.end - r.pos) // 4:
            raise r.fail("seal word count exceeds receipt")
        for i in range(word_count):
            r.integer(4, f"{p}.Succinct.seal[{i}]")
        r.fixed(32, p + ".Succinct.control_id")
        _perhaps(r, p + ".Succinct.claim", lambda q: _receipt_claim(r, q))
        _bytes(r, p + ".Succinct.hashfn")
        hash_range = next((x for x in reversed(r.out) if x[2] == p + ".Succinct.hashfn"), None)
        if hash_range is not None:
            off, length, _ = hash_range
            try:
                r.data[off:off + length].decode("utf-8")
            except UnicodeDecodeError as exc:
                raise r.fail("hashfn is not UTF-8") from exc
        r.fixed(32, p + ".Succinct.verifier_parameters")
        r.integer(4, p + ".Succinct.control_inclusion_proof.index")
        r.vector(
            p + ".Succinct.control_inclusion_proof.digests",
            lambda q, _: r.fixed(32, q),
        )
    elif kind == 2:
        raise r.fail("Groth16 receipts are not canonical for LEZ privacy transactions")
    elif kind == 3:
        _perhaps(r, p + ".Fake.claim", lambda q: _receipt_claim(r, q))
    else:
        raise r.fail("Composite receipts are not canonical for LEZ privacy transactions")
    parent.adopt(r)


def _message(r: _Reader, private: bool) -> None:
    _public_context(r, "message.public_context")
    if private:
        _private_execution(r, "message.execution")
    else:
        _root_call(r, "message.execution.root")
    count = r.count("message.nonces.length")
    for i in range(count):
        p = f"message.nonces[{i}]"
        r.fixed(32, p + ".account_id")
        r.integer(16, p + ".nonce")
    r.option("message.fee", lambda p: _fee_declaration(r, p))
    r.vector("message.admission_evidence", lambda p, i: _admission_evidence(r, p, i))


def decode(tx: bytes) -> list[Range]:
    """Decode one canonical LEZ v0.4.0 transaction into nonoverlapping leaves.

    Every byte is covered exactly once and the final range ends at len(tx).
    Composite/Groth16 proofs are rejected because LEZ's Proof::is_valid_for
    explicitly rejects them for this transaction kind.
    """
    if not isinstance(tx, bytes):
        raise TypeError("tx must be bytes")
    r = _Reader(tx)
    kind = r.variant("kind", 1)
    private = kind == 1
    _message(r, private)
    if private:
        r.vector("witness_set.entries", lambda p, i: _public_witness_entry(r, p, i))
        proof_size = r.count("witness_set.proof.length")
        _inner_receipt(r, proof_size, "witness_set.proof.receipt")
    else:
        r.vector("witness_set.entries", lambda p, i: _public_witness_entry(r, p, i))
    r.done()
    expected = 0
    for offset, length, path in r.out:
        if offset != expected:
            raise ValueError(f"internal coverage error at {offset} for {path}")
        expected += length
    if expected != len(tx):
        raise ValueError("decode did not cover the complete transaction")
    return r.out


# ---- Ferrata application payloads (strict, opportunistic sub-decoding) ----


def _app_attempt(data: bytes, start: int, end: int, parse: Callable[[_Reader], None]) -> list[Range] | None:
    r = _Reader(data, start, end)
    try:
        parse(r)
        r.done()
    except ValueError:
        return None
    return r.out


def _bridge_message(data: bytes, start: int, end: int, p: str) -> list[Range] | None:
    def parse_claim(r: _Reader, q: str) -> None:
        r.fixed(32, q + ".config_id")
        r.integer(8, q + ".leaf_count")
        w = q + ".witness"
        r.fixed(20, w + ".depositor")
        r.fixed(20, w + ".token")
        r.fixed(32, w + ".amount")
        r.integer(8, w + ".leaf_index")
        r.vector(w + ".path", lambda s, _: r.fixed(32, s))
        r.fixed(32, w + ".s")
        r.integer(1, w + ".kind")
        r.fixed(32, w + ".dest")
        r.option(q + ".relayer", lambda s: r.fixed(32, s))

    def run(r: _Reader) -> None:
        kind = r.variant(p + ".variant", 33)
        if kind == 0:
            q = p + ".Burn"
            r.fixed(32, q + ".config_id")
            r.fixed(32, q + ".r")
            r.fixed(20, q + ".memo")
            r.fixed(16, q + ".mac")
            r.fixed(20, q + ".token")
            r.fixed(32, q + ".amount")
            r.fixed(32, q + ".c_out")
        elif kind == 1:
            q = p + ".ImportRoot"
            r.fixed(32, q + ".config_id")
            r.integer(8, q + ".record_slot")
            r.fixed(32, q + ".root")
            r.integer(8, q + ".leaf_count")
            # ImportProof is not needed to name a collector field. Keep its
            # nested Merkle-Patricia proof vectors as one opaque leaf.
            r.fixed(r.end - r.pos, q + ".proof")
        elif kind == 5:
            parse_claim(r, p + ".Claim")
        elif kind == 7:
            r.take(0, p + ".Read")
        elif kind == 15:
            q = p + ".Issue"
            r.fixed(32, q + ".config_id")
            r.fixed(20, q + ".token")
            r.fixed(32, q + ".nullifier")
            r.integer(16, q + ".amount")
            r.integer(8, q + ".leaf_count")
            r.option(q + ".mint_to", lambda s: r.fixed(32, s))
            r.option(q + ".relayer", lambda s: r.fixed(32, s))
        else:
            raise r.fail("bridge variant not needed by the privacy records")

    return _app_attempt(data, start, end, run)


def _native_message(data: bytes, start: int, end: int, p: str) -> list[Range] | None:
    def run(r: _Reader) -> None:
        kind = r.variant(p + ".native.variant", 2)
        if kind != 1:
            raise r.fail("only native Credit is named by the collector")
        r.integer(16, p + ".native.Credit")

    return _app_attempt(data, start, end, run)


def _state_reply(data: bytes, start: int, end: int, p: str) -> list[Range] | None:
    def run(r: _Reader) -> None:
        _bytes(r, p + ".StateReply.state")

    return _app_attempt(data, start, end, run)


def _message_data(r: _Reader, p: str) -> None:
    size = r.count(p + ".length")
    start = r.take(size, "")  # reserve payload; the recognised parser names it below
    end = start + size
    result = None
    for parser in (_bridge_message, _native_message, _state_reply):
        result = parser(r.data, start, end, p) if size else None
        if result is not None:
            break
    if result is None:
        result = [(start, size, p + ".payload")]
    r.out.extend(result)


# ---- Collector field mapping, shared by the CLI and tests ----


def collector_candidates(name: str, private: bool = True) -> tuple[str, ...]:
    """Return decoded path (or subtree prefix) candidates for a collector name.

    A subtree prefix means the collector value concatenates consecutive leaves,
    e.g. validity or MaybePruned<ReceiptClaim>. Settlement receipt and derived
    fields are deliberately not in the tx map.
    """
    if name.startswith("receipt.") or name.startswith("derived."):
        return ()
    if name.startswith("public_context.actors["):
        if name.endswith(".authority"):
            return ("message." + name,)
        # The collector's entry: the actor and its authority, as the transaction carries it.
        return ("message." + name + ".actor", "message." + name + ".authority")
    if name.startswith("recovery_bindings["):
        return ("message.execution." + name,)
    if name == "validity":
        return ("message.execution.validity",)
    if name == "witness_set.signatures":
        return ("witness_set.entries.length",)
    if name == "proof.length":
        return ("witness_set.proof.length",)
    if name == "proof.kind":
        return ("witness_set.proof.receipt.kind",)
    if name == "proof.claim":
        return (
            "witness_set.proof.receipt.Fake.claim",
            "witness_set.proof.receipt.Succinct.claim",
        )
    if name.startswith("proof."):
        suffix = name[len("proof."):]
        if suffix == "seal.length":
            return ("witness_set.proof.receipt.Succinct.seal.length",)
        if suffix == "hashfn":
            return ("witness_set.proof.receipt.Succinct.hashfn",)
        if suffix.startswith("seal."):
            part = suffix[len("seal."):]
            indices = {"control_root": range(0, 16), "claim_digest": range(16, 32)}.get(part)
            if indices is not None:
                return tuple(
                    f"witness_set.proof.receipt.Succinct.seal[{i}]" for i in indices
                )
            if part == "stark":
                return ("witness_set.proof.receipt.Succinct.seal.stark",)
        return ("witness_set.proof.receipt.Succinct." + suffix,)

    if name.startswith("boundary["):
        name = "message.execution." + name
    elif name.startswith("private_actions["):
        name = "message.execution." + name
    elif name == "fee.refund_to":
        return ("message.execution.proven_fee.value.refund_to.value",)
    elif name.startswith("fee.fallback.boundary["):
        name = "message.execution.proven_fee.value.fallback.value." + name[len("fee.fallback."):]
    elif name.startswith("fee.fallback.action."):
        suffix = name[len("fee.fallback.action."):]
        if suffix == "note.epk":
            # v0.4.0 FeeFallback has no epk: the collector takes the payer action's, the private action whose nullifier
            # the fallback spends, wherever it sits (field_ranges finds it per record).
            return ()
        if suffix == "note.ciphertext":
            return ("message.execution.proven_fee.value.fallback.value.ciphertext",)
        if suffix == "commitment_root":
            suffix = "root"
        return ("message.execution.proven_fee.value.fallback.value." + suffix,)
    elif not private:
        if name == "root.to":
            return ("message.execution.root.to.account_id",)
        if name.startswith("root.message."):
            return ("message.execution.root.message." + name[len("root.message."):],)
        if name == "fee":
            return ("message.fee",)
        if name == "nonces":
            return ("message.nonces",)
        if name == "witness_set":
            return ("witness_set",)

    name = re.sub(r"(\.(?:out|in))\.from$", r"\1.envelope.from.account_id", name)
    name = re.sub(r"(\.(?:out|in))\.to$", r"\1.envelope.to.account_id", name)
    name = re.sub(r"(\.(?:out|in))\.message\.", r"\1.envelope.message.", name)
    name = name.replace(".note.", ".encrypted_post_state.")
    name = name.replace(".commitment_root", ".root")
    if name.endswith(".relayer"):
        name += ".value"
    return (name,)


def selected_ranges(ranges: Sequence[Range], candidates: Iterable[str]) -> list[Range]:
    """Resolve candidates to one leaf, several explicit leaves, or a subtree."""
    choices = tuple(candidates)
    if choices and all(any(path == wanted for _, _, path in ranges) for wanted in choices):
        exact = []
        for wanted in choices:
            exact.extend(x for x in ranges if x[2] == wanted)
        return exact
    for wanted in choices:
        prefix_dot = wanted + "."
        prefix_bracket = wanted + "["
        selected = [x for x in ranges if x[2].startswith((prefix_dot, prefix_bracket))]
        if selected:
            return selected
    return []


def field_ranges(record: dict, ranges: Sequence[Range], name: str) -> list[Range]:
    if name == "fee.fallback.action.note.epk":
        # The payer action: the private action whose nullifier the fee fallback spends (the first one in the bare
        # shape; anywhere among the dummies in LEZ's wallet shape).
        tx = bytes.fromhex(record["tx"])
        at = {path: tx[o:o + n] for o, n, path in ranges}
        spent = at.get("message.execution.proven_fee.value.fallback.value.nullifier")
        for path, value in at.items():
            m = re.fullmatch(r"message\.execution\.private_actions\[(\d+)\]\.nullifier", path)
            if m and spent is not None and value == spent:
                return selected_ranges(ranges, (f"message.execution.private_actions[{m.group(1)}].encrypted_post_state.epk",))
        return []
    return selected_ranges(ranges, collector_candidates(name, record.get("variant") != "plaintext"))


def _span(items: Sequence[Range]) -> tuple[int, int] | None:
    if not items:
        return None
    start = items[0][0]
    end = start
    for offset, length, _ in items:
        if offset != end:
            return None
        end += length
    return start, end


def field_bytes(tx: bytes, ranges: Sequence[Range], record: dict, name: str) -> bytes | None:
    items = field_ranges(record, ranges, name)
    span = _span(items)
    if span is None:
        return None
    start, end = span
    return tx[start:end]


def _groups(records: Sequence[dict]) -> list[tuple[str, list[dict]]]:
    wanted = [("claim", "private"), ("burn", "private"), ("claim", "naive"), ("claim", "plaintext")]
    return [
        (f"{variant} {kind}", [r for r in records if r["kind"] == kind and r["variant"] == variant])
        for kind, variant in wanted
    ]


def print_report(data_dir: Path) -> None:
    with (data_dir / "lez.json").open("rb") as f:
        data = json.load(f)
    for title, records in _groups(data["records"]):
        print(f"\n== {title} ({len(records)} records) ==")
        if not records:
            continue
        decoded = [decode(bytes.fromhex(r["tx"])) for r in records]
        paths = [path for _, _, path in decoded[0]]
        if any([path for _, _, path in other] != paths for other in decoded[1:]):
            raise ValueError(f"{title}: leaf schemas differ; indexed paths need per-record reporting")
        print("path | bytes min-max | value varies | offset varies | collector field")
        print("--- | ---: | :---: | :---: | ---")
        for path in paths:
            triples = []
            values = []
            collector = []
            for record, ranges in zip(records, decoded):
                tx = bytes.fromhex(record["tx"])
                item = next(x for x in ranges if x[2] == path)
                triples.append(item)
                values.append(tx[item[0]:item[0] + item[1]])
                for field_name, field_hex in record["fields"]:
                    mapped = field_ranges(record, ranges, field_name)
                    if len(mapped) == 1 and mapped[0] == item and bytes.fromhex(field_hex) == values[-1]:
                        collector.append(field_name)
                        break
            lengths = [x[1] for x in triples]
            offsets = [x[0] for x in triples]
            names = list(dict.fromkeys(collector))
            print(
                f"{path} | {min(lengths)}-{max(lengths)} | "
                f"{'yes' if len(set(values)) > 1 else 'no'} | "
                f"{'yes' if len(set(offsets)) > 1 else 'no'} | {', '.join(names) or '-'}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path, help="directory containing lez.json")
    args = parser.parse_args()
    print_report(args.data_dir)


if __name__ == "__main__":
    main()
