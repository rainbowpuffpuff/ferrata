#!/usr/bin/env python3
"""Tests of the privacy suite's analysis rules for LEZ v0.4.0 (scripts/privacy/adversary.py). Standard library only;
no data needed: every record here is synthetic.

    python3 -I scripts/privacy/test_v040.py

- The declared actors are a map to each actor's authority on v0.4.0 (`BTreeMap<Actor, Authority>`: 65-byte entries,
  sorted by actor). A fresh actor sorts to a position its own id gives: the gate must pass when only that varies, and
  fail when a cut entry's authority or program differs between records, or two fresh actors swap their authorities;
  the collector's 64-byte view (before this port) reproduces the "differs at byte 5" GitHub saw.
- A receipt's claim is pruned to its digest on v0.4.0: `message_journal` rebuilds the journal from the message's
  public bytes (its first two fields, whose end the v0.4.0 decoder finds), and only that journal's digest is accepted,
  not a shorter prefix's, nor one running into the witness, nor another circuit's.
- A recovery binding's address is cut only as the value of a classified field (the payer's one-time alias), never by
  its name: a stable address there fails the gate.
- The base fee is classed as time only if one pair of base fees prices every record's gas in each group, and the
  refund only then and when refund + fee_base + tip is one value in every group.
- check-results.py's `--no-published` runs only on a run that results.json names as LEZ's wallet shape.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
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


def lez_record(i, fresh, entry_bytes=65, authority_fields=True):
    """A private-claim-like LEZ record: the variant byte, the actors' count and their sorted entries (the constant
    actors and `fresh`: (classified field name, account, program, authority) each), then a constant tail.
    `entry_bytes` 64 is what the collector recorded before this port (account ‖ program, the authority left out)."""
    actors = sorted([(acc + PROGRAM, 0) for acc in CONSTANT_ACCOUNTS] + [(acc + prog, auth) for _, acc, prog, auth in fresh])
    tx = b"\x01" + len(actors).to_bytes(4, "little") + b"".join(a + bytes([auth]) for a, auth in actors) + TAIL
    x = A.Rec(f"lez:claim:private:{i:02}", "lez", "claim", "private", i)
    x.blobs = [("tx", tx), ("receipt", b""), ("block.rest", b"")]
    x.diff = []
    x.fields = []
    for j, (a, auth) in enumerate(actors):
        x.fields.append((f"public_context.actors[{j}]", (a + bytes([auth]))[:entry_bytes]))
        if authority_fields:
            x.fields.append((f"public_context.actors[{j}].authority", bytes([auth])))
    for name, acc, _, _ in fresh:
        x.fields.append((name, acc))  # a classified field: the cut actor's role
    return x


def claim_record(i, first_byte, fresh_authority=0, entry_bytes=65, authority_fields=True, program=PROGRAM):
    """One fresh actor, the claim's nullifier account (classified: a nullifier, a PDA of N)."""
    fresh = [("derived.nullifier_account", fresh_account(first_byte, i), program, fresh_authority)]
    return lez_record(i, fresh, entry_bytes, authority_fields)


def two_fresh_record(i, first_bytes, authorities):
    """Two fresh actors with two roles (a nullifier account and a burn record account)."""
    fresh = [("derived.nullifier_account", fresh_account(first_bytes[0], i), PROGRAM, authorities[0]),
             ("derived.burn_record_account", fresh_account(first_bytes[1], 100 + i), PROGRAM, authorities[1])]
    return lez_record(i, fresh)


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
        self.assertIn("public_context.actors[] cut", why)

    def test_a_cut_actor_declared_under_another_program_fails(self):
        other = bytes([0x55]) * 32
        recs = [claim_record(i, b, program=other if i == 1 else PROGRAM) for i, b in enumerate(POSITIONS)]
        ok, why = gate(recs)
        self.assertFalse(ok)
        self.assertIn("public_context.actors[] cut", why)

    def test_two_fresh_actors_in_any_order_pass_and_swapping_their_authorities_fails(self):
        # The nullifier account sorts before the record account in some records and after it in others.
        layouts = [(0x10, 0xD0), (0xD0, 0x10), (0x50, 0x90), (0x90, 0x50)]
        same = [two_fresh_record(i, firsts, (1, 0)) for i, firsts in enumerate(layouts)]
        self.assertEqual(gate(same), (True, "identical after the cut"))
        swapped = [two_fresh_record(i, firsts, (0, 1) if i == 3 else (1, 0)) for i, firsts in enumerate(layouts)]
        ok, why = gate(swapped)
        self.assertFalse(ok)
        self.assertIn("public_context.actors[] cut", why)

    def test_the_collectors_64_byte_view_reproduces_githubs_byte_5(self):
        recs = [claim_record(i, b, entry_bytes=64) for i, b in enumerate(POSITIONS)]
        ok, why = gate(recs)
        self.assertFalse(ok)
        self.assertIn("part tx differs at byte 5", why)

    def test_without_the_authority_fields_a_planted_authority_is_still_caught(self):
        recs = [claim_record(i, b, fresh_authority=1 if i == 2 else 0, authority_fields=False)
                for i, b in enumerate(POSITIONS)]
        self.assertFalse(gate(recs)[0], "the gate reads the authority from the cut entry itself")

    def test_a_constant_actors_authority_is_compared_in_place(self):
        recs = [claim_record(i, 0x10) for i in range(4)]
        tx = bytearray(dict(recs[3].blobs)["tx"])
        tx[5 + 65 + 64] = 1  # the second entry's authority: a constant actor's (the fresh one sorts first)
        recs[3].blobs[0] = ("tx", bytes(tx))
        ok, why = gate(recs)
        self.assertFalse(ok)
        self.assertIn("part tx differs", why)


CIRCUIT = h(b"the privacy circuit's image id")
_lspec = importlib.util.spec_from_file_location("test_lez040_layout", HERE / "test_lez040_layout.py")
TL = importlib.util.module_from_spec(_lspec)
_lspec.loader.exec_module(TL)


def pruned_tx(journal_of=None, circuit=CIRCUIT):
    """A v0.4.0 privacy-preserving transaction (the decoder tests' synthetic one: actors, a public root, nonces, admission
    evidence, a fake receipt) whose pruned claim is ReceiptClaim::ok(circuit, frame(the bytes `journal_of` picks)); by
    default the message's first two fields, as LEZ frames them. Returns the transaction, its claim and the exact journal."""
    builder = TL.Synthetic()
    tx = bytearray(builder.build())
    end = next(o for o, _, path in builder.expected if path == "message.nonces.length")
    exact = (end - 1).to_bytes(4, "little") + bytes(tx[1:end])
    body = journal_of(bytes(tx), end) if journal_of else bytes(tx[1:end])
    claim = b"\x01" + A.claim_ok_digest(circuit, len(body).to_bytes(4, "little") + body)
    tx[-32:] = claim[1:]  # the fake receipt's Pruned.digest ends the transaction
    return bytes(tx), claim, exact


def receipt_record_of(tx, claim):
    x = A.Rec("lez:claim:private:00", "lez", "claim", "private", 0)
    x.blobs = [("tx", tx)]
    x.fields = [("proof.length", (34).to_bytes(4, "little")), ("proof.claim", claim)]
    return x


class PrunedClaim(unittest.TestCase):
    def test_the_journal_is_the_frame_of_the_messages_first_two_fields(self):
        tx, claim, exact = pruned_tx()
        self.assertEqual(A.message_journal(tx), exact)
        self.assertEqual(A.receipt_checks(receipt_record_of(tx, claim), CIRCUIT),
                         {"claim_parsed": True, "claim_pruned": True, "journal_is_message_prefix": True,
                          "claim_is_ok_of_journal": True})

    def test_a_shorter_prefix_a_prefix_into_the_witness_or_another_circuit_is_refused(self):
        for label, picked, circuit in (
                ("the message's first 10 bytes", lambda tx, end: tx[1:11], CIRCUIT),
                ("the message and the witness set's first bytes", lambda tx, end: tx[1:len(tx) - 33], CIRCUIT),
                ("another circuit", None, h(b"another circuit"))):
            tx, claim, _ = pruned_tx(picked, circuit)
            with self.subTest(label):
                self.assertFalse(A.receipt_checks(receipt_record_of(tx, claim), CIRCUIT)["claim_is_ok_of_journal"])

    def test_a_transaction_that_does_not_decode_has_no_journal(self):
        tx, claim, _ = pruned_tx()
        self.assertIsNone(A.message_journal(tx[:-1]))
        self.assertFalse(A.receipt_checks(receipt_record_of(tx[:-1], claim), CIRCUIT)["claim_is_ok_of_journal"])


class RecoveryAddress(unittest.TestCase):
    def records(self, alias_too):
        recs = []
        for i, first in enumerate(POSITIONS):
            account = fresh_account(first, i)  # one per user: a stable address if nothing classifies it
            x = lez_record(i, [("recovery_bindings[0].address", account, PROGRAM, 0)])
            if alias_too:
                x.fields.append(("boundary[0].out.from", account))  # the payer's one-time alias: fresh randomness
            recs.append(x)
        return recs

    def test_a_stable_recovery_address_fails_the_gate(self):
        self.assertFalse(gate(self.records(alias_too=False))[0])

    def test_one_that_is_the_payers_one_time_alias_is_cut_with_it(self):
        self.assertEqual(gate(self.records(alias_too=True)), (True, "identical after the cut"))


def receipt_record(i, fee_base, tip, refund, kind="claim", gas_exec=561_862, gas_stor=226_358):
    x = A.Rec(f"lez:{kind}:private:{i:02}", "lez", kind, "private", i)
    x.fields = [("receipt.gas_exec", gas_exec.to_bytes(8, "little")), ("receipt.gas_stor", gas_stor.to_bytes(8, "little")),
                ("receipt.fee_base", fee_base.to_bytes(16, "little")), ("receipt.tip", tip.to_bytes(16, "little")),
                ("receipt.refund", refund.to_bytes(16, "little"))]
    return x


class Refund(unittest.TestCase):
    RESERVE = 100_000_000

    def test_the_base_fee_follows_the_gas(self):
        claims = [receipt_record(i, fee, 0, self.RESERVE - fee, gas_exec=gas)
                  for i, (gas, fee) in enumerate(((557_286, 6_269_152), (561_862, 6_305_760), (561_862, 6_305_760)))]
        self.assertTrue(A.fee_follows_gas([claims]))

    def test_a_base_fee_off_its_price_line_is_not_time_even_when_every_gas_differs(self):
        # Every record's gas distinct (equal gas never recurs), the fourth record's base fee one more than its gas costs.
        claims = [receipt_record(i, 8 * (gas + 226_358) + (i == 3), 0, 0, gas_exec=gas)
                  for i, gas in enumerate((557_286, 561_862, 566_438, 571_014))]
        self.assertFalse(A.fee_follows_gas([claims]))
        claims[3] = receipt_record(3, 8 * (571_014 + 226_358), 0, 0, gas_exec=571_014)
        self.assertTrue(A.fee_follows_gas([claims]))

    def test_a_line_only_fractional_prices_draw_is_not_a_price(self):
        # A reviewer's case: execution gas 550,000 + i and base fee 6,305,760 + i lie on a line, but only with a
        # storage price of 5,755,760 / 226,358 per unit: no base fee LEZ charges.
        claims = [receipt_record(i, 6_305_760 + i, 0, self.RESERVE - 6_305_760 - i, gas_exec=550_000 + i)
                  for i in range(4)]
        self.assertTrue(A.refund_follows_fee([claims]))
        self.assertFalse(A.fee_follows_gas([claims]))
        # The same with the storage gas moving instead, and a base fee that follows a permutation of the users while
        # the gas follows the position.
        claims = [receipt_record(i, 6_305_760 + i, 0, 0, gas_stor=226_358 + i) for i in range(4)]
        self.assertFalse(A.fee_follows_gas([claims]))
        users = (2, 0, 3, 1)
        claims = [receipt_record(i, 8 * (550_000 + i + 226_358) + users[i], 0, 0, gas_exec=550_000 + i) for i in range(4)]
        self.assertFalse(A.fee_follows_gas([claims]))

    def test_one_gas_needs_whole_prices_and_one_fee(self):
        # A reviewer's case: execution and storage base fees of 8 and 4 (LEZ prices them apart) over one gas pair.
        honest = 8 * 819_528 + 4 * 226_358
        one = lambda i, fee: receipt_record(i, fee, 0, 0, gas_exec=819_528, gas_stor=226_358)
        self.assertTrue(A.fee_follows_gas([[one(i, honest) for i in range(4)]]))
        self.assertFalse(A.fee_follows_gas([[one(0, honest), one(1, honest + 1)]]))
        # Gas (3, 5) charged 8 (prices 1, 1) in one record and 9 (prices 3, 0) in another: each alone has whole
        # prices, but one gas has one fee.
        self.assertFalse(A.fee_follows_gas([[receipt_record(0, 8, 0, 0, gas_exec=3, gas_stor=5),
                                             receipt_record(1, 9, 0, 0, gas_exec=3, gas_stor=5)]]))
        # No whole non-negative prices make 7 from gases 3 and 5 (the Frobenius number of 3 and 5).
        self.assertFalse(A.fee_follows_gas([[receipt_record(0, 7, 0, 0, gas_exec=3, gas_stor=5)]]))
        self.assertTrue(A.fee_follows_gas([[receipt_record(0, 8, 0, 0, gas_exec=3, gas_stor=5)]]))

    def test_a_negative_price_is_not_a_price(self):
        # Gases (1, 1) and (2, 1) charged 4 and 9 lie on p_exec = 5, p_stor = -1 only.
        claims = [receipt_record(0, 4, 0, 0, gas_exec=1, gas_stor=1), receipt_record(1, 9, 0, 0, gas_exec=2, gas_stor=1)]
        self.assertFalse(A.fee_follows_gas([claims]))

    def test_every_group_must_be_priced_and_one_without_fees_is_skipped(self):
        good = [receipt_record(i, 8 * (gas + 226_358), 0, 0, gas_exec=gas) for i, gas in enumerate((557_286, 561_862))]
        bad = [receipt_record(i, 8 * (515_033 + 225_841) + i, 0, 0, "burn", gas_exec=515_033, gas_stor=225_841)
               for i in range(2)]
        self.assertFalse(A.fee_follows_gas([good, bad]))
        feeless = A.Rec("lez:import-root:private:0", "lez", "import-root", "private", 0)
        feeless.fields = [("receipt.gas_exec", (1).to_bytes(8, "little"))]
        self.assertTrue(A.fee_follows_gas([[feeless], good]))

    def test_gases_that_are_multiples_of_one_another_scale_their_fee(self):
        # Base fees 8 and 4: gas (100, 50) costs 1,000 and (200, 100) costs 2,000.
        claims = [receipt_record(0, 1_000, 0, 0, gas_exec=100, gas_stor=50),
                  receipt_record(1, 2_000, 0, 0, gas_exec=200, gas_stor=100)]
        self.assertTrue(A.fee_follows_gas([claims]))
        claims[1] = receipt_record(1, 2_001, 0, 0, gas_exec=200, gas_stor=100)
        self.assertFalse(A.fee_follows_gas([claims]))

    def test_a_base_fee_and_refund_that_vary_with_the_user_at_equal_gas_are_not_time(self):
        # A reviewer's counter-example: user i charged 6,305,760 + i and refunded the rest; the reserve still adds up.
        claims = [receipt_record(i, 6_305_760 + i, 0, self.RESERVE - 6_305_760 - i) for i in range(4)]
        self.assertTrue(A.refund_follows_fee([claims]), "the sum alone cannot tell")
        self.assertFalse(A.fee_follows_gas([claims]))
        saved = dict(A.EXPLAINED)
        try:
            A.explain_fees([claims])
            self.assertEqual(A.classify("receipt.fee_base"), (None, None))
            self.assertEqual(A.classify("receipt.refund"), (None, None))
            A.EXPLAINED.clear()
            honest = [receipt_record(i, 6_305_760, 0, self.RESERVE - 6_305_760) for i in range(4)]
            A.explain_fees([honest])
            self.assertEqual(A.classify("receipt.refund")[0], A.TIME)
        finally:
            A.EXPLAINED.clear()
            A.EXPLAINED.update(saved)

    def test_the_reserve_less_the_fee_follows_the_fee(self):
        claims = [receipt_record(i, fee, 0, self.RESERVE - fee) for i, fee in enumerate((6_269_152, 6_305_760, 6_305_760))]
        burns = [receipt_record(i, 5_926_992, 0, self.RESERVE - 5_926_992, "burn") for i in range(3)]
        self.assertTrue(A.refund_follows_fee([claims, burns]))

    def test_a_tip_kept_comes_out_of_the_refund(self):
        claims = [receipt_record(i, 6_305_760, tip, self.RESERVE - 6_305_760 - tip) for i, tip in enumerate((0, 1_000, 0))]
        self.assertTrue(A.refund_follows_fee([claims]))

    def test_every_group_must_hold_not_just_one(self):
        good = [receipt_record(i, 6_305_760, 0, self.RESERVE - 6_305_760) for i in range(3)]
        bad = [receipt_record(i, 5_926_992, 0, self.RESERVE - 5_926_992 + (i == 2), "burn") for i in range(3)]
        self.assertFalse(A.refund_follows_fee([good, bad]))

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

    def test_v040s_copy_on_v040_and_the_release_candidates_otherwise(self):
        real = C.selected_lez_tag
        try:
            for tag, expected in (("v0.4.0", C.COMMITTED_V040), ("v0.4.0-rc1", C.COMMITTED_DEFAULT),
                                  ("v0.4.0-rc3", C.COMMITTED_DEFAULT), (None, C.COMMITTED_DEFAULT)):
                C.selected_lez_tag = lambda tag=tag: tag
                self.assertEqual(C.committed_default(), expected, tag)
        finally:
            C.selected_lez_tag = real
        self.assertNotEqual(C.COMMITTED_V040, C.COMMITTED_DEFAULT)

    def test_both_published_copies_are_in_the_repository(self):
        for directory in (C.COMMITTED_DEFAULT, C.COMMITTED_V040):
            for name in C.FILES:
                self.assertTrue((directory / name).is_file(), f"{directory.name}/{name}")


class NoPublished(unittest.TestCase):
    """`--no-published` (check 5 left out) only for a run that results.json names as LEZ's wallet shape."""

    def setUp(self):
        self.dir = HERE.parents[1] / "target" / "test-v040-no-published"  # target/: ignored by git
        self.dir.mkdir(parents=True, exist_ok=True)
        self.base = json.loads((C.COMMITTED_V040 / "results.json").read_text())

    def tearDown(self):
        for f in self.dir.iterdir():
            f.unlink()
        self.dir.rmdir()

    def run_with(self, results, *args):
        (self.dir / "results.json").write_text(json.dumps(results))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return C.main([str(self.dir), *args])

    def test_a_run_in_the_wallet_shape_runs_every_other_check(self):
        self.assertEqual(self.run_with({**self.base, "shape": "wallet"}, "--no-published"), 0)

    def test_a_run_that_repeats_byte_for_byte_is_refused(self):
        self.assertEqual(self.run_with(self.base, "--no-published"), 2)

    def test_with_committed_it_is_refused(self):
        self.assertEqual(self.run_with({**self.base, "shape": "wallet"}, "--no-published", "--committed", str(self.dir)), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
