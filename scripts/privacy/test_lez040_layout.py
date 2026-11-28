#!/usr/bin/env python3
"""Tests of scripts/privacy/lez040_layout.py, the byte-exact decoder of LEZ v0.4.0 transactions (standard library only).

    python3 -I scripts/privacy/test_lez040_layout.py                                     # synthetic transactions
    FERRATA_PRIVACY_DIR=target/privacy python3 -I scripts/privacy/test_lez040_layout.py  # and a v0.4.0 suite run's data

With data (what the privacy suite's LEZ half wrote on v0.4.0): every transaction decodes with every byte covered once;
every field the collector names in a private claim or burn is exactly the bytes at the place the decoder gives it; and
every byte range whose value varies across a step's 20 private transactions lies inside a named field. Naming is what
this shows, not classing: the gate then cuts a named field only if its class allows (scripts/privacy/adversary.py) and
compares every other byte as it is. And no value the gate cuts as a nullifier or fresh randomness appears in two
different private transactions (claims and burns together): the gate's classes go by field name, so a stable per-user
value in such a field (a reused alias opening, a dummy note's key, a fixed burn memo) would be cut and missed there;
its one public symptom is that it repeats, across that user's transactions.
"""

import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
_SPEC = importlib.util.spec_from_file_location("lez040_layout", Path(__file__).with_name("lez040_layout.py"))
layout = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(layout)
_ASPEC = importlib.util.spec_from_file_location("adversary", Path(__file__).with_name("adversary.py"))
adversary = importlib.util.module_from_spec(_ASPEC)
_ASPEC.loader.exec_module(adversary)


def fresh_values_repeated(records):
    """Values the gate cuts as a nullifier or fresh randomness (a field adversary.classify puts in one of those classes,
    with a value not common to every record of its step, kind and variant) that occur in more than one of `records`
    (lez.json's), each with the records and field names it occurs in. A value's repeats within one record (the fee
    fallback's copy of its action's nullifier, an alias in two boundary steps) do not count."""
    steps = {}
    for record in records:
        steps.setdefault((record["kind"], record["variant"]), []).append(record)
    seen = {}
    for step in steps.values():
        per_record = [{(adversary.norm(n), v) for n, v in r["fields"]} for r in step]
        common = set.intersection(*per_record)
        for record in step:
            for name, value in record["fields"]:
                cls, _ = adversary.classify(name)
                if cls in (adversary.NULLIFIER, adversary.FRESH) and (adversary.norm(name), value) not in common:
                    seen.setdefault(value, {}).setdefault(record["id"], []).append(name)
    return {v: where for v, where in seen.items() if len(where) > 1}


class Synthetic:
    """Independent borsh builder that records the expected absolute ranges."""

    def __init__(self):
        self.data = bytearray()
        self.expected = []

    def leaf(self, path, raw):
        offset = len(self.data)
        self.data.extend(raw)
        self.expected.append((offset, len(raw), path))

    def u32(self, path, value):
        self.leaf(path, value.to_bytes(4, "little"))

    def u64(self, path, value):
        self.leaf(path, value.to_bytes(8, "little"))

    def actor(self, path, tag):
        self.leaf(path + ".account_id", bytes([tag]) * 32)
        self.leaf(path + ".program_account_id", bytes([tag + 1]) * 32)

    def map_actor(self, path, tag):
        self.leaf(path + ".actor", bytes([tag]) * 32 + bytes([tag + 1]) * 32)

    def build(self):
        self.leaf("kind", b"\x01")  # LeeTransaction::PrivacyPreserving
        self.u32("message.public_context.actors.length", 2)
        self.map_actor("message.public_context.actors[0]", 1)
        self.leaf("message.public_context.actors[0].authority", b"\x00")
        self.map_actor("message.public_context.actors[1]", 3)
        self.leaf("message.public_context.actors[1].authority", b"\x01")  # Signer
        self.u32("message.public_context.authorized_accounts.length", 1)
        self.leaf("message.public_context.authorized_accounts[0]", b"\x03" * 32)
        self.u32("message.public_context.promotions.length", 0)  # empty Vec
        self.u32("message.public_context.private_signers.length", 1)
        self.map_actor("message.public_context.private_signers[0]", 5)
        self.u32("message.execution.boundary.length", 0)
        self.u32("message.execution.async_messages.length", 0)
        self.u32("message.execution.recovery_bindings.length", 0)
        self.leaf("message.execution.public_root.option", b"\x01")  # Some
        self.actor("message.execution.public_root.value.to", 7)
        self.u32("message.execution.public_root.value.message.length", 2)
        self.leaf("message.execution.public_root.value.message.payload", b"\x09\x08")
        self.u32("message.execution.private_actions.length", 0)
        self.leaf("message.execution.validity.blocks.from.option", b"\x01")
        self.u64("message.execution.validity.blocks.from.value", 9)
        self.leaf("message.execution.validity.blocks.to.option", b"\x00")  # None
        self.leaf("message.execution.validity.timestamps.from.option", b"\x00")
        self.leaf("message.execution.validity.timestamps.to.option", b"\x00")
        self.u32("message.execution.program_image_claims.length", 0)
        self.leaf("message.execution.proven_fee.option", b"\x00")
        self.u32("message.nonces.length", 1)
        self.leaf("message.nonces[0].account_id", b"\x03" * 32)
        self.leaf("message.nonces[0].nonce", (11).to_bytes(16, "little"))
        self.leaf("message.fee.option", b"\x00")
        self.u32("message.admission_evidence.length", 1)
        self.leaf("message.admission_evidence[0].variant", b"\x01")  # Pda
        self.leaf("message.admission_evidence[0].Pda.program", b"\x0c" * 32)
        self.leaf("message.admission_evidence[0].Pda.seed", b"\x0d" * 32)
        self.u32("witness_set.entries.length", 0)

        # Replace or extend this suffix in the succinct-receipt test.
        self.proof_prefix_length = len(self.data)
        self.u32("witness_set.proof.length", 34)
        self.leaf("witness_set.proof.receipt.kind", b"\x03")  # InnerReceipt::Fake
        self.leaf("witness_set.proof.receipt.Fake.claim.maybe_pruned", b"\x01")
        self.leaf("witness_set.proof.receipt.Fake.claim.Pruned.digest", b"\xee" * 32)
        return bytes(self.data)


class LayoutSyntheticTests(unittest.TestCase):
    def assert_coverage(self, tx, ranges):
        offset = 0
        paths = set()
        for start, length, path in ranges:
            self.assertEqual(start, offset, path)
            self.assertNotIn(path, paths)
            paths.add(path)
            offset += length
        self.assertEqual(offset, len(tx))

    def test_fake_pruned_transaction_exact_ranges_and_rejections(self):
        builder = Synthetic()
        tx = builder.build()
        decoded = layout.decode(tx)
        self.assertEqual(decoded, builder.expected)
        self.assert_coverage(tx, decoded)
        self.assertTrue(any(path.endswith("actors[1].authority") and tx[o] == 1 for o, _, path in decoded))
        with self.assertRaises(ValueError):
            layout.decode(tx[:-1])
        with self.assertRaises(ValueError):
            layout.decode(tx + b"\x00")
        with self.assertRaises(ValueError):
            layout.decode(b"\x01")

    def test_succinct_receipt_fields(self):
        builder = Synthetic()
        fake = builder.build()
        prefix = fake[:builder.proof_prefix_length]
        receipt = bytearray(b"\x01")  # InnerReceipt::Succinct
        receipt += (3).to_bytes(4, "little")
        receipt += b"\x01\x00\x00\x00\x02\x00\x00\x00\x03\x00\x00\x00"
        receipt += b"\x11" * 32                       # control_id
        receipt += b"\x01" + b"\x22" * 32            # Pruned ReceiptClaim
        receipt += (7).to_bytes(4, "little") + b"sha-256"
        receipt += b"\x33" * 32                       # verifier_parameters
        receipt += (5).to_bytes(4, "little")           # MerkleProof.index
        receipt += (2).to_bytes(4, "little") + b"\x44" * 32 + b"\x55" * 32
        tx = prefix + len(receipt).to_bytes(4, "little") + receipt
        ranges = layout.decode(tx)
        self.assert_coverage(tx, ranges)
        by_path = {p: (o, n) for o, n, p in ranges}
        self.assertEqual(by_path["witness_set.proof.receipt.kind"][1], 1)
        self.assertEqual(by_path["witness_set.proof.receipt.Succinct.seal.length"][1], 4)
        self.assertEqual(len([p for p in by_path if ".Succinct.seal[" in p]), 3)
        self.assertEqual(len([p for p in by_path if ".control_inclusion_proof.digests[" in p]), 2)
        self.assertEqual(tx[slice(*self._slice(by_path["witness_set.proof.receipt.Succinct.hashfn"]))], b"sha-256")
        with self.assertRaises(ValueError):
            layout.decode(tx[:-1])
        with self.assertRaises(ValueError):
            layout.decode(tx + b"\x00")

    @staticmethod
    def _slice(item):
        offset, length = item
        return offset, offset + length


class FreshRepeats(unittest.TestCase):
    """fresh_values_repeated on synthetic records: what it reports and what it leaves alone."""

    @staticmethod
    def record(kind, i, fields):
        return {"id": f"lez:{kind}:private:{i:02}", "kind": kind, "variant": "private",
                "fields": [[n, v] for n, v in fields]}

    def records(self, burn_alias_of_claim=None):
        alias = lambda tag, i: f"{tag:02x}{i:02x}" * 16  # 32 bytes, distinct per record
        claims = [self.record("claim", i, [("boundary[0].out.from", alias(1, i)), ("boundary[2].out.from", alias(1, i)),
                                           ("private_actions[0].nullifier", alias(2, i)),
                                           ("fee.fallback.action.nullifier", alias(2, i)),
                                           ("boundary[0].out.to", "ae" * 32)]) for i in range(3)]
        burns = [self.record("burn", i, [("boundary[0].out.from", alias(3, i)), ("boundary[0].out.message.Burn.memo",
                                          alias(4, i)[:40])]) for i in range(3)]
        if burn_alias_of_claim is not None:  # the user of claim 1 burns with the alias of that claim (a reused opening)
            burns[2]["fields"][0][1] = claims[burn_alias_of_claim]["fields"][0][1]
        return claims + burns

    def test_honest_records_repeat_nothing_across_transactions(self):
        # Same-transaction copies (the alias in two boundary steps, the fallback's nullifier) and a constant public end
        # (boundary[0].out.to, cut by nothing) are not repeats.
        self.assertEqual(fresh_values_repeated(self.records()), {})

    def test_an_alias_reused_across_a_claim_and_a_burn_is_reported(self):
        repeated = fresh_values_repeated(self.records(burn_alias_of_claim=1))
        self.assertEqual([sorted(where) for where in repeated.values()],
                         [["lez:burn:private:02", "lez:claim:private:01"]])

    def test_a_repeated_nullifier_is_reported(self):
        records = self.records()
        records[2]["fields"][2][1] = records[0]["fields"][2][1]  # claim 2 spends claim 0's private-action nullifier
        records[2]["fields"][3][1] = records[0]["fields"][3][1]  # (and its fee fallback names it too)
        self.assertEqual([sorted(where) for where in fresh_values_repeated(records).values()],
                         [["lez:claim:private:00", "lez:claim:private:02"]])

    def test_one_value_under_two_field_names_is_reported(self):
        records = self.records()
        burn = records[3]
        burn["fields"].append(["boundary[0].out.message.Burn.c_out", records[0]["fields"][0][1]])  # COut = a claim's alias
        self.assertEqual([sorted(where) for where in fresh_values_repeated(records).values()],
                         [["lez:burn:private:00", "lez:claim:private:00"]])


@unittest.skipUnless(os.environ.get("FERRATA_PRIVACY_DIR"), "FERRATA_PRIVACY_DIR is unset")
class RecordedDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(os.environ["FERRATA_PRIVACY_DIR"]) / "lez.json"
        with source.open("rb") as f:
            cls.records = json.load(f)["records"]

    def test_every_record_has_full_exact_coverage(self):
        self.assertGreater(len(self.records), 0)
        for record in self.records:
            with self.subTest(record=record["id"]):
                tx = bytes.fromhex(record["tx"])
                ranges = layout.decode(tx)
                offset = 0
                for start, length, path in ranges:
                    self.assertEqual(start, offset, path)
                    offset += length
                self.assertEqual(offset, len(tx))

    def private(self):
        selected = [r for r in self.records if r["variant"] == "private" and r["kind"] in ("claim", "burn")]
        self.assertEqual(len(selected), 40)
        return selected

    def test_private_collector_fields_are_their_bytes(self):
        for record in self.private():
            tx = bytes.fromhex(record["tx"])
            ranges = layout.decode(tx)
            for name, expected_hex in record["fields"]:
                if name.startswith(("receipt.", "derived.")):
                    continue  # settlement's receipt and derived account ids: not bytes of the transaction
                with self.subTest(record=record["id"], field=name):
                    selected = layout.field_ranges(record, ranges, name)
                    self.assertTrue(selected, f"no decoded place for {name}: extend collector_candidates")
                    self.assertEqual(layout.field_bytes(tx, ranges, record, name), bytes.fromhex(expected_hex))

    def test_no_nullifier_or_fresh_value_repeats_across_private_transactions(self):
        repeated = fresh_values_repeated(self.private())
        self.assertEqual(repeated, {}, "a value the gate cuts as fresh or a nullifier occurs in two transactions")

    def test_every_varying_leaf_lies_inside_a_named_field(self):
        for kind in ("claim", "burn"):
            group = sorted((r for r in self.private() if r["kind"] == kind), key=lambda r: r["seq"])
            decoded = [layout.decode(bytes.fromhex(r["tx"])) for r in group]
            values = [{p: bytes.fromhex(r["tx"])[o:o + n] for o, n, p in d} for r, d in zip(group, decoded)]
            varying = {p for p in set().union(*values) if len({v.get(p) for v in values}) > 1}
            self.assertTrue(varying, f"{kind}: nothing varies (not a suite run?)")
            for record, ranges in zip(group, decoded):
                covered = set()
                for name, _ in record["fields"]:
                    for o, n, _ in layout.field_ranges(record, ranges, name):
                        covered.update(range(o, o + n))
                for o, n, p in ranges:
                    if p in varying:
                        with self.subTest(record=record["id"], leaf=p):
                            self.assertTrue(set(range(o, o + n)) <= covered, f"{p} varies and no field names it")


if __name__ == "__main__":
    unittest.main(verbosity=2)
