#!/usr/bin/env python3
"""Tests of the privacy suite's analysis rules for LEZ v0.4.0 (scripts/privacy/adversary.py). Standard library only;
no data needed: every record here is synthetic.

    python3 -I scripts/privacy/test_v040.py

- The declared actors are a map to each actor's authority on v0.4.0 (`BTreeMap<Actor, Authority>`: 65-byte entries,
  sorted by actor). A fresh actor sorts to a position its own id gives: the gate must pass when only that varies, fail
  when an authority differs between records, and the collector's 64-byte view (before this port) reproduces the
  "differs at byte 5" GitHub saw. Without the authority fields (as the release candidates' collector writes) a planted
  authority goes unseen: they are what the gate compares.
- A receipt's claim is pruned to its digest on v0.4.0: `framed_message_prefix` ties it to the framed prefix of the
  transaction's own message and to nothing else.
- The receipt's refund is classed with the base fee only when refund + fee_base + tip is one value in every group.
"""

import hashlib
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("adversary", HERE / "adversary.py")
A = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A)

PROGRAM = bytes([0x7E]) * 32
CONSTANT_ACCOUNTS = [bytes([b]) * 32 for b in (0x40, 0x80, 0xC0)]  # three actors every record declares
TAIL = b"the rest of the message, the same in every record"


def h(*parts):
    return hashlib.sha256(b"|".join(parts)).digest()


def fresh_account(first_byte, i):
    """A per-record account whose first byte decides where it sorts among the constant ones."""
    return bytes([first_byte]) + h(b"fresh", bytes([i]))[1:]


def claim_record(i, first_byte, fresh_authority=0, entry_bytes=65, authority_fields=True):
    """A private-claim-like LEZ record: the variant byte, the actors' count and their sorted entries, then a constant
    tail. `entry_bytes` 64 is what the collector recorded before this port (account ‖ program, the authority left out)."""
    fresh = fresh_account(first_byte, i)
    actors = sorted([(acc + PROGRAM, 0) for acc in CONSTANT_ACCOUNTS] + [(fresh + PROGRAM, fresh_authority)])
    tx = b"\x01" + len(actors).to_bytes(4, "little") + b"".join(a + bytes([auth]) for a, auth in actors) + TAIL
    x = A.Rec(f"lez:claim:private:{i:02}", "lez", "claim", "private", i)
    x.blobs = [("tx", tx), ("receipt", b""), ("block.rest", b"")]
    x.diff = []
    x.fields = []
    for j, (a, auth) in enumerate(actors):
        x.fields.append((f"public_context.actors[{j}]", (a + bytes([auth]))[:entry_bytes]))
        if authority_fields:
            x.fields.append((f"public_context.actors[{j}].authority", bytes([auth])))
    x.fields.append(("derived.nullifier_account", fresh))  # classified: a nullifier (a PDA of N)
    return x


def gate(recs):
    return A.gate(recs, {"shared": set(), "slot_names": {}, "slot_class": {}, "acct_name": {}, "acct_time": set()})


# Four records whose fresh actor sorts first, second, third and last.
POSITIONS = (0x10, 0x50, 0x90, 0xD0)


class ActorMapGate(unittest.TestCase):
    def test_a_fresh_actor_anywhere_in_the_sorted_map_passes(self):
        recs = [claim_record(i, b) for i, b in enumerate(POSITIONS)]
        positions = {[n for n, v in x.fields if v[:32] == dict(x.fields)["derived.nullifier_account"]][0] for x in recs}
        self.assertEqual(len(positions), 4, "the fresh actor sits at four different positions")
        self.assertEqual(gate(recs), (True, "identical after the cut"))

    def test_an_authority_that_differs_in_one_record_fails(self):
        recs = [claim_record(i, b, fresh_authority=1 if i == 2 else 0) for i, b in enumerate(POSITIONS)]
        ok, why = gate(recs)
        self.assertFalse(ok)
        self.assertIn("public_context.actors[].authority", why)

    def test_the_collectors_64_byte_view_reproduces_githubs_byte_5(self):
        recs = [claim_record(i, b, entry_bytes=64) for i, b in enumerate(POSITIONS)]
        ok, why = gate(recs)
        self.assertFalse(ok)
        self.assertIn("part tx differs at byte 5", why)

    def test_without_the_authority_fields_a_planted_authority_goes_unseen(self):
        recs = [claim_record(i, b, fresh_authority=1 if i == 2 else 0, authority_fields=False)
                for i, b in enumerate(POSITIONS)]
        self.assertTrue(gate(recs)[0], "the entry is cut whole: only the authority fields carry its authority")

    def test_a_constant_actors_authority_is_compared_in_place(self):
        recs = [claim_record(i, 0x10) for i in range(4)]
        tx = bytearray(dict(recs[3].blobs)["tx"])
        tx[5 + 65 + 64] = 1  # the second entry's authority: a constant actor's (the fresh one sorts first)
        recs[3].blobs[0] = ("tx", bytes(tx))
        ok, why = gate(recs)
        self.assertFalse(ok)
        self.assertIn("part tx differs", why)


CIRCUIT = h(b"the privacy circuit's image id")
MESSAGE = h(b"m1") + h(b"m2") + h(b"m3") + h(b"m4")  # 128 bytes standing in for the message
PREFIX = 96  # the journal frames the message's first fields: (public context, execution)


def pruned_tx(digest_of=None):
    """`01` ‖ message ‖ witness set (no signatures, the proof's u32 length, the receipt: tag 3, a pruned claim)."""
    journal = PREFIX.to_bytes(4, "little") + (digest_of or MESSAGE[:PREFIX])
    claim = b"\x01" + A.claim_ok_digest(CIRCUIT, journal)
    receipt = b"\x03" + claim
    tx = b"\x01" + MESSAGE + (0).to_bytes(4, "little") + len(receipt).to_bytes(4, "little") + receipt
    return tx, claim, len(receipt)


class PrunedClaim(unittest.TestCase):
    def test_the_framed_prefix_is_found(self):
        tx, claim, _ = pruned_tx()
        journal = A.framed_message_prefix(tx, claim[1:], CIRCUIT, len(MESSAGE))
        self.assertEqual(journal, PREFIX.to_bytes(4, "little") + MESSAGE[:PREFIX])

    def test_another_circuit_a_changed_byte_or_a_short_limit_finds_nothing(self):
        tx, claim, _ = pruned_tx()
        self.assertIsNone(A.framed_message_prefix(tx, claim[1:], h(b"another circuit"), len(MESSAGE)))
        changed = tx[:10] + bytes([tx[10] ^ 1]) + tx[11:]
        self.assertIsNone(A.framed_message_prefix(changed, claim[1:], CIRCUIT, len(MESSAGE)))
        self.assertIsNone(A.framed_message_prefix(tx, claim[1:], CIRCUIT, PREFIX - 1))

    def test_a_digest_of_bytes_that_are_not_the_message_prefix_finds_nothing(self):
        tx, claim, _ = pruned_tx(digest_of=MESSAGE[1:PREFIX + 1])
        self.assertIsNone(A.framed_message_prefix(tx, claim[1:], CIRCUIT, len(MESSAGE)))

    def test_receipt_checks_tie_a_pruned_claim_to_the_message(self):
        tx, claim, receipt_len = pruned_tx()
        x = A.Rec("lez:claim:private:00", "lez", "claim", "private", 0)
        x.blobs = [("tx", tx)]
        x.fields = [("proof.length", receipt_len.to_bytes(4, "little")), ("proof.claim", claim)]
        self.assertEqual(A.receipt_checks(x, CIRCUIT), {"claim_parsed": True, "claim_pruned": True,
                                                        "journal_is_message_prefix": True,
                                                        "claim_is_ok_of_journal": True})
        x.fields = [("proof.length", receipt_len.to_bytes(4, "little")), ("proof.claim", b"\x01" + h(b"x"))]
        checks = A.receipt_checks(x, CIRCUIT)
        self.assertFalse(checks["journal_is_message_prefix"] or checks["claim_is_ok_of_journal"])


def receipt_record(i, fee_base, tip, refund, kind="claim"):
    x = A.Rec(f"lez:{kind}:private:{i:02}", "lez", kind, "private", i)
    x.fields = [("receipt.fee_base", fee_base.to_bytes(16, "little")), ("receipt.tip", tip.to_bytes(16, "little")),
                ("receipt.refund", refund.to_bytes(16, "little"))]
    return x


class Refund(unittest.TestCase):
    RESERVE = 100_000_000

    def test_the_reserve_less_the_fee_follows_the_fee(self):
        claims = [receipt_record(i, fee, 0, self.RESERVE - fee) for i, fee in enumerate((6_269_152, 6_305_760, 6_305_760))]
        burns = [receipt_record(i, 5_926_992, 0, self.RESERVE - 5_926_992, "burn") for i in range(3)]
        self.assertTrue(A.refund_follows_fee([claims, burns]))

    def test_a_tip_kept_comes_out_of_the_refund(self):
        claims = [receipt_record(i, 6_305_760, tip, self.RESERVE - 6_305_760 - tip) for i, tip in enumerate((0, 1_000, 0))]
        self.assertTrue(A.refund_follows_fee([claims]))

    def test_a_refund_off_by_one_in_one_record_does_not(self):
        claims = [receipt_record(i, 6_305_760, 0, self.RESERVE - 6_305_760 + (i == 1)) for i in range(3)]
        self.assertFalse(A.refund_follows_fee([claims]))

    def test_records_without_a_refund_are_not_explained(self):
        x = A.Rec("lez:claim:private:00", "lez", "claim", "private", 0)
        x.fields = [("receipt.fee_base", (1).to_bytes(16, "little"))]
        self.assertFalse(A.refund_follows_fee([[x]]))


_cspec = importlib.util.spec_from_file_location("check_results", HERE / "check-results.py")
C = importlib.util.module_from_spec(_cspec)
_cspec.loader.exec_module(C)


class PublishedCopy(unittest.TestCase):
    """check-results.py compares a run with the published copy of the LEZ tag lez/harness is built against."""

    def test_the_tag_comes_from_the_one_lez_tree_the_manifest_names(self):
        v040 = 'lee = { path = "../../../upstream/lez-v0.4.0/lee/state_machine" }\nx = { path = "../../../upstream/lez-v0.4.0/lez/common" }'
        rc1 = 'lee = { path = "../../../upstream/lez-v0.4.0-rc1/lee/state_machine" }'
        self.assertEqual(C.lez_tag_of(v040), "v0.4.0")
        self.assertEqual(C.lez_tag_of(rc1), "v0.4.0-rc1")
        self.assertIsNone(C.lez_tag_of(v040 + "\n" + rc1))
        self.assertIsNone(C.lez_tag_of("[package]"))

    def test_this_checkouts_harness_picks_its_own_copy(self):
        tag = C.selected_lez_tag()
        self.assertEqual(C.committed_default(), C.COMMITTED_V040 if tag == "v0.4.0" else C.COMMITTED_DEFAULT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
