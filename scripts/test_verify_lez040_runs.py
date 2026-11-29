#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_lez040_runs (offline, standard library only).

All four checks pass on the repository and on minimal copies of just their declared inputs.  Each
subsequent case alters exactly one recorded or stated value and requires FAIL with a diagnostic
naming that difference.  Copies stay under .scratch/verify-lez040-runs-tests/.
"""
from __future__ import annotations

import base64
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lez040_runs  # noqa: E402 - registers the checks
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lez040-runs-tests"
STANDALONE = "lez040-run-standalone"
FOUR_KEYS = "lez040-run-four-keys"
VOTE_1 = "lez040-run-vote-1"
VOTE_2 = "lez040-run-vote-2"
CHECK_IDS = (STANDALONE, FOUR_KEYS, VOTE_1, VOTE_2)
VOTE_IDS = (VOTE_1, VOTE_2)
EVIDENCE_ROW = {cid: 303 for cid in CHECK_IDS}  # docs/EVIDENCE.md row 303 names the four
RUN = "e2e/runs/zone-v040-standalone-1"
FOUR = "e2e/runs/zone-v040-four-keys-1"
VOTE_RUNS = {VOTE_1: "e2e/runs/zone-v040-vote-1", VOTE_2: "e2e/runs/zone-v040-vote-2"}


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"tamper target {path}: expected one {old!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")

def _shown(root: Path) -> None:
    """Every v0.4.0 job back to shown (job-level continue-on-error after its timeout), as before any gated: the tamper
    tests start from no job gating and no run of record, whatever this tree gates."""
    for wf, jobs in ((".github/workflows/ci.yml", ("lez-040", "lez-040-privacy", "lez-040-guests")),
                     (".github/workflows/sequencer.yml", ("sequencer-zone-v040", "sequencer-attest-v040",
                                                          "sequencer-roundtrip-v040"))):
        path = root / wf
        text = path.read_text(encoding="utf-8")
        for job in jobs:
            head, rest = text.split(f"\n  {job}:\n", 1)
            body, tail = rest.split("\n    steps:\n", 1)
            lines = body.split("\n")
            if not any(ln.startswith("    continue-on-error:") for ln in lines):
                at = next(i for i, ln in enumerate(lines) if ln.startswith("    timeout-minutes:"))
                lines.insert(at + 1, "    continue-on-error: true")
            text = head + f"\n  {job}:\n" + "\n".join(lines) + "\n    steps:\n" + tail
        path.write_text(text, encoding="utf-8")


def _gating(root: Path) -> None:
    """Every v0.4.0 job without its job-level continue-on-error (each must then qualify on a run of record)."""
    for wf, jobs in ((".github/workflows/ci.yml", ("lez-040", "lez-040-privacy", "lez-040-guests")),
                     (".github/workflows/sequencer.yml", ("sequencer-zone-v040", "sequencer-attest-v040",
                                                          "sequencer-roundtrip-v040"))):
        path = root / wf
        text = path.read_text(encoding="utf-8")
        for job in jobs:
            head, rest = text.split(f"\n  {job}:\n", 1)
            body, tail = rest.split("\n    steps:\n", 1)
            body = "\n".join(ln for ln in body.split("\n") if not ln.startswith("    continue-on-error:"))
            text = head + f"\n  {job}:\n" + body + "\n    steps:\n" + tail
        path.write_text(text, encoding="utf-8")



class Lez040RunVerifyTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.checks = {cid: REGISTRY[cid] for cid in CHECK_IDS}

    def _copy(self, cid: str, destination: Path) -> Path:
        for rel in sorted(set(self.checks[cid].inputs)):
            source = ROOT / rel
            target = destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        return destination

    def _run(self, cid: str, root: Path = ROOT):
        return run_check(self.checks[cid], Ctx(root=root, git_dir=ROOT))

    def _altered(self, cid: str, edit, contains: str):
        with tempfile.TemporaryDirectory(prefix=cid + "-", dir=SCRATCH) as temporary:
            root = self._copy(cid, Path(temporary))
            edit(root)
            result = self._run(cid, root)
        self.assertEqual(result.status, "FAIL", f"{cid} did not detect the alteration: {result.lines}")
        self.assertTrue(any(contains.casefold() in line.casefold() for line in result.lines),
                        f"{cid}: no failure line names {contains!r}: {result.lines}")

    def _replace_and_fail(self, cid: str, rel: str, old: str, new: str, contains: str):
        self._altered(cid, lambda root: _replace(root / rel, old, new), contains)

    def test_01_all_checks_pass_on_the_real_tree(self):
        for cid in CHECK_IDS:
            with self.subTest(check=cid):
                result = self._run(cid)
                self.assertEqual(result.status, "PASS", f"{cid}: {result.lines}")
                if cid == STANDALONE:
                    self.assertTrue(any("p = 8" in line for line in result.lines), result.lines)

    def test_02_minimal_input_copies_also_pass(self):
        for cid in CHECK_IDS:
            with self.subTest(check=cid), tempfile.TemporaryDirectory(prefix=cid + "-clean-", dir=SCRATCH) as temporary:
                result = self._run(cid, self._copy(cid, Path(temporary)))
                self.assertEqual(result.status, "PASS", f"{cid}: {result.lines}")

    def test_03_metadata_and_declared_inputs(self):
        self.assertEqual(set(self.checks), set(CHECK_IDS))
        for cid, registered in self.checks.items():
            with self.subTest(check=cid):
                self.assertEqual(registered.family, "record")
                self.assertEqual(registered.mode, "offline")
                self.assertEqual(registered.rows, ())
                self.assertEqual(registered.evidence, (EVIDENCE_ROW[cid],))  # verify.py evidence:N selects it
                self.assertTrue(registered.title and registered.what and registered.against)
                self.assertTrue(registered.inputs)
                self.assertIsNotNone(registered.fn)
                for rel in registered.inputs:
                    path = Path(rel)
                    self.assertFalse(path.is_absolute(), rel)
                    self.assertNotIn("..", path.parts, rel)
                    self.assertTrue((ROOT / rel).exists(), f"{cid}: missing input {rel}")

    def test_10_a_decoded_byte_of_block_3_fails(self):
        def edit(root: Path) -> None:
            path = root / RUN / "blocks/block-3.json"
            raw = bytearray(base64.b64decode(json.loads(path.read_text(encoding="utf-8")), validate=True))
            raw[100] ^= 1  # transaction material: still decodable, but no longer the recorded block hash
            path.write_text(json.dumps(base64.b64encode(raw).decode("ascii")) + "\n", encoding="utf-8")
        self._altered(STANDALONE, edit, "recomputed block hash")

    def test_11_transfer_receipt_storage_gas_fails(self):
        self._replace_and_fail(STANDALONE, f"{RUN}/facts.json", '"gas_stor": 621', '"gas_stor": 622',
                               "transfer_receipt")

    def test_12_private_receipt_base_fee_fails(self):
        self._replace_and_fail(STANDALONE, f"{RUN}/facts.json", '"fee_base": 5163400', '"fee_base": 5163401',
                               "private fee_base")

    def test_13_a_readme_table_number_fails(self):
        self._replace_and_fail(STANDALONE, f"{RUN}/README.md", "base fee 4,968", "base fee 4,969", "public receipt")

    def test_14_the_ferrata_rebate_image_id_fails(self):
        old = "eddda0baf6daac70d4baf3aa2446b8907578f9f863817ff1353d05511eb18712"
        new = "fddda0baf6daac70d4baf3aa2446b8907578f9f863817ff1353d05511eb18712"
        self._replace_and_fail(STANDALONE, f"{RUN}/facts.json", old, new, "ferrata_rebate image_id")

    def test_15_a_private_wallet_log_line_fails(self):
        self._replace_and_fail(STANDALONE, f"{RUN}/logs/private.log",
                               "Transaction hash is 431ee48182ad222280eea791636f868b224f24346201e72b319bb955ce83b590",
                               "Transaction hash is 531ee48182ad222280eea791636f868b224f24346201e72b319bb955ce83b590",
                               "wallet transaction hash")

    def test_16_storage_gas_must_be_the_serialized_length(self):
        """Only the length identity can catch this: the decoded transfer one byte longer than its receipt's storage gas
        (everything else as recorded). The decoder is wrapped, not the records, so no other check trips first."""
        from unittest import mock
        from verifylib import lez040
        real = lez040.decode_block
        transfer = json.loads((ROOT / RUN / "facts.json").read_text(encoding="utf-8"))["transfer_tx"]

        def longer(raw):
            block = real(raw)
            for tx in block["transactions"]:
                if tx["hash"].hex() == transfer:
                    tx["raw"] = tx["raw"] + b"\x00"
            return block

        with mock.patch.object(checks_lez040_runs.lez040, "decode_block", longer):
            result = self._run(STANDALONE)
        self.assertEqual(result.status, "FAIL", result.lines)
        self.assertTrue(any("serialized transaction length" in line for line in result.lines), result.lines)

    def test_17_the_public_fee_must_be_a_whole_price_times_gas(self):
        """A public fee of 4,969 for 621 gas, forged alike in the decoded block, facts.json, run.log and the README:
        only the whole-price identity can catch it."""
        from unittest import mock
        from verifylib import lez040
        real = lez040.decode_block
        transfer = json.loads((ROOT / RUN / "facts.json").read_text(encoding="utf-8"))["transfer_tx"]

        def forged(raw):
            block = real(raw)
            for i, tx in enumerate(block["transactions"]):
                if tx["hash"].hex() == transfer and i < len(block["receipts"]):
                    block["receipts"][i] = {**block["receipts"][i], "fee_base": 4969}
            return block

        def edit(root: Path) -> None:
            _replace(root / RUN / "facts.json", '"fee_base": 4968', '"fee_base": 4969')
            _replace(root / RUN / "run.log", '"fee_base":4968', '"fee_base":4969')
            _replace(root / RUN / "README.md", "base fee 4,968", "base fee 4,969")

        with mock.patch.object(checks_lez040_runs.lez040, "decode_block", forged):
            self._altered(STANDALONE, edit, "whole-number price")

    def test_20_one_inscription_removed_from_the_node_answers_fails(self):
        def edit(root: Path) -> None:
            path = root / FOUR / "answers/blocks/2584723-2584999.json"
            blocks = json.loads(path.read_text(encoding="utf-8"))
            for block in blocks:
                for transaction in block.get("transactions") or []:
                    mantle = transaction.get("mantle_tx") or {}
                    for index, operation in enumerate(mantle.get("ops") or []):
                        payload = operation.get("payload") or {}
                        if (operation.get("opcode") == 0x11 and
                                str(payload.get("channel_id", "")).removeprefix("0x") == "01" * 32):
                            del mantle["ops"][index]
                            path.write_text(json.dumps(blocks), encoding="utf-8")
                            return
            raise AssertionError("no channel inscription found to remove")
        self._altered(FOUR_KEYS, edit, "channel inscriptions counted from answers")

    def test_25_an_inscribed_lez_block_byte_fails(self):
        """One byte inside one inscribed LEZ block: the counts by signer and turn stay; only the v0.4.0 reading of the
        inscribed blocks (hash, chain) can see it."""
        def edit(root: Path) -> None:
            path = root / FOUR / "answers/blocks/2584723-2584999.json"
            blocks = json.loads(path.read_text(encoding="utf-8"))
            for block in blocks:
                for transaction in block.get("transactions") or []:
                    for operation in (transaction.get("mantle_tx") or {}).get("ops") or []:
                        payload = operation.get("payload") or {}
                        if operation.get("opcode") == 0x11 and payload.get("channel_id") == "01" * 32 and len(
                                payload.get("inscription", "")) > 400:
                            raw = bytearray(bytes.fromhex(payload["inscription"]))
                            raw[150] ^= 1
                            payload["inscription"] = raw.hex()
                            path.write_text(json.dumps(blocks), encoding="utf-8")
                            return
            raise AssertionError("no inscription to alter")
        self._altered(FOUR_KEYS, edit, "inscribed LEZ block")

    def test_26_checkpoint_test_data_differs(self):
        def edit(root: Path) -> None:
            path = root / "checkpoint/crates/checkpoint-core/tests/data/zone-v040-four-keys-1/blocks.hex"
            lines = path.read_text(encoding="utf-8").splitlines()
            lines[5] = lines[5][:-2] + ("00" if lines[5][-2:] != "00" else "01")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self._altered(FOUR_KEYS, edit, "checkpoint-core's v0.4.0 test data")

    def test_26_checkpoint_test_data_missing(self):
        def edit(root: Path) -> None:
            (root / "checkpoint/crates/checkpoint-core/tests/data/zone-v040-four-keys-1/blocks.hex").unlink()
        self._altered(FOUR_KEYS, edit, "parser test data is missing")

    def test_21_the_readmes_107_fails(self):
        self._replace_and_fail(FOUR_KEYS, f"{FOUR}/README.md", "107 channel inscriptions", "106 channel inscriptions",
                               "inscription/node/per-sequencer counts and turns")

    def test_22_a_per_sequencer_count_fails(self):
        self._replace_and_fail(FOUR_KEYS, f"{FOUR}/inscriptions.json", '"seq-0": 38', '"seq-0": 37',
                               "perSequencer counted from answers")

    def test_23_one_byte_of_deployment_settings_fails(self):
        self._replace_and_fail(FOUR_KEYS, f"{FOUR}/deployment-settings.yaml", "num_blend_layers: 1",
                               "num_blend_layers: 2", "deployment-settings.yaml SHA-256")

    def test_24_the_attestor_refusal_fails(self):
        self._replace_and_fail(FOUR_KEYS, f"{FOUR}/attest-run.txt", "NotStrictlyOrdered", "StrictlyOrdered",
                               "rc3 parser refusal")

    def _both_vote_runs(self, edit, contains: str):
        for cid in VOTE_IDS:
            with self.subTest(check=cid):
                self._altered(cid, edit(cid), contains)

    def test_30_the_third_votes_posting_timeframe_fails(self):
        def edit(cid):
            return lambda root: _replace(
                root / VOTE_RUNS[cid] / "logs/vote.log",
                "The channel params are now ChannelParams { minimum_sequencer_stake: 149, posting_timeframe: 90",
                "The channel params are now ChannelParams { minimum_sequencer_stake: 149, posting_timeframe: 91")
        self._both_vote_runs(edit, "third vote's resulting ChannelParams")

    def test_31_the_channel_after_votes_posting_timeframe_fails(self):
        def edit(cid):
            return lambda root: _replace(root / VOTE_RUNS[cid] / "channel-after-vote.json",
                                         '"posting_timeframe":90', '"posting_timeframe":91')
        self._both_vote_runs(edit, "posting_timeframe after third vote")

    def test_32_one_of_the_four_channel_keys_removed_fails(self):
        def edit(cid):
            def remove(root):
                path = root / VOTE_RUNS[cid] / "channel-four-keys.json"
                channel = json.loads(path.read_text(encoding="utf-8"))
                channel["accredited_keys"].pop()
                path.write_text(json.dumps(channel), encoding="utf-8")
            return remove
        self._both_vote_runs(edit, "four accredited setup keys")

    def test_33_a_stake_of_150_fails(self):
        def edit(cid):
            def first_stake(root):
                path = root / VOTE_RUNS[cid] / "logs/stake.log"
                lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
                self.assertTrue(lines[0].startswith("Staking 149 from"), lines[0])
                lines[0] = lines[0].replace("Staking 149 from", "Staking 150 from", 1)
                path.write_text("".join(lines), encoding="utf-8")
            return first_stake
        self._both_vote_runs(edit, "three stakes of 149")

    def test_34_vote_1s_unstake_refusal_text_fails(self):
        self._replace_and_fail(VOTE_1, f"{VOTE_RUNS[VOTE_1]}/logs/unstake.log",
                               "neither a public account nor a bound private address",
                               "neither an existing public account nor a bound private address", "unstake refusal")

    def test_35_vote_2s_paid_height_in_facts_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/facts.json",
                               '"release_node_height": "254"', '"release_node_height": "253"', "paid height")

    def test_36_vote_2s_readme_69_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/README.md",
                               "The release came 69 node blocks", "The release came 68 node blocks",
                               "README's distance")

    def test_37_raw_release_amount_controls_the_balance_after(self):
        """149 -> 148 in unstake.log also changes the independently derived 1,000 -> 1,149 balance statement."""
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/logs/unstake.log",
                               "Releasing 149 to", "Releasing 148 to", "destination balance after raw release")

    def test_38_the_readmes_destination_balance_after_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/README.md", "1,000 → 1,149", "1,000 → 1,150",
                               "destination balance after, paid height and seconds")

    def test_39_genesis_finality_depth_fails(self):
        def edit(cid):
            return lambda root: _replace(root / VOTE_RUNS[cid] / "logs/seq-0.log",
                                         '"finality_depth":35', '"finality_depth":36')
        self._both_vote_runs(edit, "genesis finality_depth")

    def test_40_an_exit_delay_in_genesis_fails(self):
        def edit(cid):
            return lambda root: _replace(root / VOTE_RUNS[cid] / "logs/seq-0.log",
                                         '"finality_depth":35}', '"finality_depth":35,"exit_delay":0}')
        self._both_vote_runs(edit, "exit_delay is present")

    def test_41_vote_1s_first_vote_block_in_the_readme_fails(self):
        self._replace_and_fail(VOTE_1, f"{VOTE_RUNS[VOTE_1]}/README.md", "block 36:", "block 37:",
                               "first two vote blocks")

    def test_42_vote_2s_unstaked_key_in_the_sequencer_log_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/logs/seq-3.log", "public_key=12b87983", "public_key=22b87983",
                               "unstaked key")

    def test_43_vote_2s_landing_height_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/facts.json",
                               '"unstake_node_height": "185"', '"unstake_node_height": "186"',
                               "unstake and removal heights")

    def test_44_vote_2s_removal_height_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/facts.json",
                               '"key_removed_node_height": "185"', '"key_removed_node_height": "184"',
                               "release distance")

    def test_45_vote_2s_paid_seconds_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/facts.json", '"release_after_s": 306',
                               '"release_after_s": 307', "landing/removal and paid seconds")

    def test_46_vote_2s_destination_balance_before_fails(self):
        self._replace_and_fail(VOTE_2, f"{VOTE_RUNS[VOTE_2]}/facts.json", '"release_destination_before": 1000',
                               '"release_destination_before": 1001', "destination balance before funding")

    def test_47_the_recorded_runs_own_checker(self):
        """vote-2's checker must pass it; vote-1 stopped short, so its checker must report that gap (exit 1) and only it."""
        self._replace_and_fail(VOTE_2, "checkpoint/attestor/check_zone_v040.py",
                               "return 1 if bad else 0", "return 1", "exit status 1")
        self._replace_and_fail(VOTE_1, "checkpoint/attestor/check_zone_v040.py",
                               "return 1 if bad else 0", "return 0", "expected exit 1 reporting only")

    def test_48_no_alteration_means_no_failure(self):
        """Mutation-test control: the same minimal-copy path with no altered record stays PASS."""
        for cid in VOTE_IDS:
            with self.subTest(check=cid), tempfile.TemporaryDirectory(prefix=cid + "-control-", dir=SCRATCH) as temporary:
                result = self._run(cid, self._copy(cid, Path(temporary)))
                self.assertEqual(result.status, "PASS", result.lines)
                self.assertFalse(any("differ" in line or "absent" in line for line in result.lines), result.lines)


class ClientsLiveRun(unittest.TestCase):
    """lez040-run-clients: the clients' run on LEZ v0.4.0's standalone sequencer (cli/results/v040-standalone-1),
    re-checked by scripts/test_lez040_decode.py's LiveRun on copies of its declared inputs."""

    CID = "lez040-run-clients"
    RUN = "cli/results/v040-standalone-1"

    def _copy(self, destination: Path) -> Path:
        for rel in REGISTRY[self.CID].inputs:
            source, target = ROOT / rel, destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)
        return destination

    def _result(self, edit=None):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="clients-", dir=SCRATCH) as temporary:
            root = self._copy(Path(temporary))
            if edit:
                edit(root)
            return run_check(REGISTRY[self.CID], Ctx(root=root, git_dir=ROOT))

    def assertFailsWith(self, edit):
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("FAILED" in ln or "Error" in ln for ln in r.lines), r.lines)

    def test_passes_on_the_tree_and_a_copy(self):
        self.assertEqual(run_check(REGISTRY[self.CID], Ctx(root=ROOT)).status, "PASS")
        r = self._result()
        self.assertEqual(r.status, "PASS", r.lines)

    def test_a_block_byte(self):
        def edit(root):
            path = root / self.RUN / "blocks/block-4.json"
            raw = bytearray(base64.b64decode(json.loads(path.read_text(encoding="utf-8"))))
            raw[100] ^= 1
            path.write_text(json.dumps(base64.b64encode(raw).decode("ascii")), encoding="utf-8")
        self.assertFailsWith(edit)

    def test_a_recorded_fee(self):
        self.assertFailsWith(lambda root: _replace(root / self.RUN / "facts.json", '"fee_base": 4432', '"fee_base": 4433'))

    def test_lez_reads_outcome(self):
        self.assertFailsWith(lambda root: _replace(root / self.RUN / "lez-read-block-3.json", '"outcome": "applied"',
                                                   '"outcome": "reverted"'))


class HarnessRecord(unittest.TestCase):
    """lez040-run-harness: docs/port-v0.4.0/harness-a7a45cb6/'s README held to its test lines."""
    CID = "lez040-run-harness"
    RUN = "docs/port-v0.4.0/harness-a7a45cb6"

    def _result(self, edit=None):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="harness-", dir=SCRATCH) as temporary:
            root = Path(temporary)
            for rel in REGISTRY[self.CID].inputs:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, root / rel)
            if edit:
                edit(root)
            return run_check(REGISTRY[self.CID], Ctx(root=root, git_dir=ROOT))

    def assertFails(self, edit, needle):
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any(needle in ln for ln in r.lines), r.lines)

    def test_passes(self):
        self.assertEqual(self._result().status, "PASS")

    def test_a_shard_row(self):
        self.assertFails(lambda root: _replace(root / self.RUN / "README.md", "| harness-2 | 33 | 4 |", "| harness-2 | 34 | 3 |"),
                         "| harness-2 | 33 | 4 |")

    def test_a_failure_turned_ok(self):
        self.assertFails(lambda root: _replace(root / self.RUN / "tests.txt", "test f8_two_deposits_full_diff ... FAILED",
                                               "test f8_two_deposits_full_diff ... ok"), "harness-4")

    def test_a_failed_test_unnamed(self):
        self.assertFails(lambda root: _replace(root / self.RUN / "README.md", "`registry_fees_caps_freezes_and_sunset`",
                                               "`registry_fees`"), "registry_fees_caps_freezes_and_sunset")

    def test_the_title(self):
        self.assertFails(lambda root: _replace(root / self.RUN / "README.md", "140 of 153 tests pass, 13 fail",
                                               "141 of 153 tests pass, 12 fail"), "title")

    def test_updater_gate_failed(self):
        self.assertFails(lambda root: _replace(root / self.RUN / "updater-gate.txt",
                                               "test gate_poll_speeds_share_the_cost ... ok",
                                               "test gate_poll_speeds_share_the_cost ... FAILED"), "updater-gate.txt")

    def test_updater_privacy_counts(self):
        self.assertFails(lambda root: _replace(root / self.RUN / "README.md", "(105, then the remaining 9",
                                               "(106, then the remaining 9"), "105 and 9")

    def test_privacy_failure_unnamed(self):
        self.assertFails(lambda root: _replace(root / self.RUN / "updater-privacy.txt",
                                               "test privacy_suite_lez_half ... FAILED", "test privacy_suite_eth_half ... FAILED"),
                         "privacy_suite_eth_half")


class CliEndToEnd(unittest.TestCase):
    CID = "lez040-run-cli-e2e"
    RUN = "cli/results/v040-e2e-1"

    def _result(self, edit=None):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="cli-e2e-", dir=SCRATCH) as temporary:
            root = Path(temporary)
            for rel in REGISTRY[self.CID].inputs:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, root / rel)
            if edit:
                edit(root)
            return run_check(REGISTRY[self.CID], Ctx(root=root, git_dir=ROOT))

    def test_passes(self):
        self.assertEqual(self._result().status, "PASS")

    def test_the_round_trip_failed(self):
        r = self._result(lambda root: _replace(root / self.RUN / "e2e.txt",
                         "test deposit_scan_claim_burn_release_and_recovery ... ok",
                         "test deposit_scan_claim_burn_release_and_recovery ... FAILED"))
        self.assertEqual(r.status, "FAIL", r.lines)

    def test_the_readmes_seconds(self):
        r = self._result(lambda root: _replace(root / self.RUN / "README.md", "passed in 87 s", "passed in 86 s"))
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("87 s" in ln for ln in r.lines), r.lines)

    def test_run_3_failed(self):
        r = self._result(lambda root: _replace(root / self.RUN / "e2e-3.txt",
                         "test deposit_scan_claim_burn_release_and_recovery ... ok",
                         "test deposit_scan_claim_burn_release_and_recovery ... FAILED"))
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("e2e-3.txt" in ln for ln in r.lines), r.lines)

    def test_run_3_seconds(self):
        r = self._result(lambda root: _replace(root / self.RUN / "README.md", "(2 in 50.6 s)", "(2 in 50.7 s)"))
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("50.6 s" in ln for ln in r.lines), r.lines)

    def test_run_3_names_a_test_its_log_lacks(self):
        r = self._result(lambda root: _replace(root / self.RUN / "README.md",
                         "`deposit_scan_claim_burn_release_and_recovery` and `names_nothing_catches_every_form` passed (2",
                         "`deposit_scan_claim_burn_release_and_recovery` and `a_test_never_run` passed (2"))
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("run 3 names" in ln for ln in r.lines), r.lines)

    def test_run_2_names_a_test_its_log_lacks(self):
        r = self._result(lambda root: _replace(root / self.RUN / "README.md", "and `names_nothing_catches_every_form`: deposits",
                                               "and `another_test`: deposits"))
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("run 2 names" in ln for ln in r.lines), r.lines)

    def test_attest_faults_count(self):
        r = self._result(lambda root: _replace(root / self.RUN / "README.md", "`attest_faults` 3 passed",
                                               "`attest_faults` 4 passed"))
        self.assertEqual(r.status, "FAIL", r.lines)


class Lez040CiRunTamperTests(unittest.TestCase):
    """lez040-run-ci: GitHub's recorded run of the v0.4.0 jobs. A copy of its inputs passes; a log byte, a conclusion,
    a shard's totals, the privacy summary or the guests' ids altered (with SHA256SUMS made to match where the case is
    about more than the pin) must FAIL with a line naming the difference."""
    CID = "lez040-run-ci"
    BASE = "docs/port-v0.4.0/ci-6a539b7f"

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def _copy(self, destination: Path) -> Path:
        for rel in sorted(set(REGISTRY[self.CID].inputs)):
            source, target = ROOT / rel, destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)
        return destination

    def _result(self, edit=None):
        with tempfile.TemporaryDirectory(prefix="ci-run-", dir=SCRATCH) as temporary:
            root = self._copy(Path(temporary))
            if edit:
                edit(root)
            return run_check(REGISTRY[self.CID], Ctx(root=root, git_dir=ROOT))

    def _repin(self, root: Path, rel: str, raw: bytes | None = None) -> None:
        """Rewrite one recorded file (a log given uncompressed) and SHA256SUMS to match it."""
        import gzip, hashlib
        base = root / self.BASE
        sums = dict(line.split("  ", 1)[::-1] for line in (base / "SHA256SUMS").read_text().splitlines())
        if rel.endswith(".log.gz"):
            packed = gzip.compress(raw, mtime=0)
            (base / rel).write_bytes(packed)
            sums[rel[:-3]] = hashlib.sha256(raw).hexdigest()
            sums[rel] = hashlib.sha256(packed).hexdigest()
        else:
            sums[rel] = hashlib.sha256((base / rel).read_bytes()).hexdigest()
        (base / "SHA256SUMS").write_text("".join(f"{h}  {r}\n" for r, h in sorted(sums.items())))

    def _log_edit(self, job_file: str, old: str, new: str, count: int = 1):
        import gzip
        def edit(root):
            rel = f"logs/{job_file}.log.gz"
            raw = gzip.decompress((root / self.BASE / rel).read_bytes()).decode()
            self.assertEqual(raw.count(old), count, f"{job_file}: {old!r}")
            self._repin(root, rel, raw.replace(old, new, 1).encode())
        return edit

    def _fails(self, edit, contains: str):
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any(contains.casefold() in ln.casefold() for ln in r.lines), r.lines)

    def test_01_passes_on_the_tree_and_on_a_copy(self):
        self.assertEqual(run_check(REGISTRY[self.CID], Ctx(root=ROOT, git_dir=ROOT)).status, "PASS")
        self.assertEqual(self._result().status, "PASS")

    def test_a_log_byte_changed_without_the_pin(self):
        import gzip
        def edit(root):
            path = root / self.BASE / "logs/lez-040__harness-3_.log.gz"
            raw = gzip.decompress(path.read_bytes()).replace(b"test result: ok. ", b"test result: ok.  ", 1)
            path.write_bytes(gzip.compress(raw, mtime=0))
        self._fails(edit, "differs from SHA256SUMS")

    def _edit_run(self, change):
        def edit(root):
            path = root / self.BASE / "run.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            change(record)
            path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            self._repin(root, "run.json")
        return edit

    def test_a_job_conclusion(self):
        def change(record):
            next(j for j in record["jobs"] if j["name"] == "lez-040 (harness-2)")["conclusion"] = "failure"
        self._fails(self._edit_run(change), "harness-2): conclusion")

    def test_another_commit(self):
        def change(record):
            record["run"]["head_sha"] = "6a539b7fd486a34321bdc365600d48a17408f08e"
        self._fails(self._edit_run(change), "head_sha")

    def test_one_job_at_another_commit(self):
        # a job of another run's commit spliced into this record: each job's own head_sha is held to the run's
        def change(record):
            job = next(j for j in record["jobs"] if j["name"] == "lez-040 (harness-2)")
            job["head_sha"] = job["head_sha"][:-1] + ("0" if job["head_sha"][-1] != "0" else "1")
        self._fails(self._edit_run(change), "lez-040 (harness-2): head_sha")

    def test_a_shard_total(self):
        import gzip, re as re_
        def edit(root):
            rel = "logs/lez-040__harness-1_.log.gz"
            raw = gzip.decompress((root / self.BASE / rel).read_bytes()).decode()
            raw = re_.sub(r"test result: ok\. (\d+) passed", lambda m: f"test result: ok. {int(m.group(1)) + 1} passed", raw, count=1)
            self._repin(root, rel, raw.encode())
        self._fails(edit, "harness-1")

    def _count(self, job_file: str, needle: str) -> int:
        import gzip
        raw = gzip.decompress((ROOT / self.BASE / f"logs/{job_file}.log.gz").read_bytes()).decode()
        return raw.count(needle)

    def test_a_failed_test_binary(self):
        n = self._count("lez-040__harness-4_", "test result: ok.")
        self._fails(self._log_edit("lez-040__harness-4_", "test result: ok.", "test result: FAILED.", count=n), "FAILED")

    def test_another_tag_selected(self):
        n = self._count("lez-040__updater-gate_", "LEZ v0.4.0 (lez/scripts/lez-select.sh)")
        def edit(root):
            import gzip
            rel = "logs/lez-040__updater-gate_.log.gz"
            raw = gzip.decompress((root / self.BASE / rel).read_bytes()).decode()
            self._repin(root, rel, raw.replace("LEZ v0.4.0 (lez/scripts/lez-select.sh)", "LEZ v0.4.0-rc3 (lez/scripts/lez-select.sh)").encode())
        self.assertGreaterEqual(n, 1)
        self._fails(edit, "does not select LEZ v0.4.0")

    def test_the_privacy_summary(self):
        self._fails(self._log_edit("lez-040__updater-privacy_", "summary: 6 of 33 checks FAILED", "summary: 5 of 33 checks FAILED"),
                    "privacy suite's summary")

    def test_a_printed_guest_id(self):
        self._fails(self._log_edit("lez-040-guests", "ferrata_msg\t0xcefe3560", "ferrata_msg\t0xcefe3561"),
                    "ids the job printed differ")

    def test_the_recorded_ids_table(self):
        self._fails(lambda root: _replace(root / "lez/results/v0.4.0/ids-v0.4.0.tsv", "ferrata_msg\t0xcefe3560",
                                          "ferrata_msg\t0xcefe3561"), "ids the job printed differ")

    def test_another_workflow_or_event(self):
        for key, other in (("name", "sequencer"), ("event", "workflow_dispatch"), ("head_branch", "lez-040-next")):
            with self.subTest(key=key):
                def change(record, key=key, other=other):
                    record["run"][key] = other
                self._fails(self._edit_run(change), f"run.json: {key}")

    def test_a_side_branch_run_is_held_to_the_branch_its_entry_names(self):
        # a run of a side branch (lez-040-next, before lez-040 is fast-forwarded to it) passes only with its entry's
        # branch: the default is lez-040
        base, run_id, sha, meta, jobs = next(e for e in checks_lez040_runs.CI_RUNS if e[0] == self.BASE)
        with tempfile.TemporaryDirectory(prefix="ci-run-", dir=SCRATCH) as temporary:
            root = self._copy(Path(temporary))
            def change(record):
                record["run"]["head_branch"] = "lez-040-next"
            self._edit_run(change)(root)
            for entry, ok in ((dict(meta), False), (dict(meta, branch="lez-040-next"), True)):
                problems = []
                checks_lez040_runs._ci_record(Ctx(root=root, git_dir=ROOT), base, run_id, sha, entry, jobs, problems)
                self.assertEqual(not any("head_branch" in p for p in problems), ok, problems)

    def test_the_privacy_summary_in_its_passing_form(self):
        # the summary is matched in both forms; the entry states which this run printed
        self._fails(self._log_edit("lez-040__updater-privacy_", "summary: 6 of 33 checks FAILED", "summary: 33 of 33 checks hold"),
                    "privacy suite's summary")

    def test_a_job_the_check_does_not_know_is_refused(self):
        # a v0.4.0 job's log read under another workflow's rules (or any job name the check has no rule for)
        problems = []
        base, run_id, sha, _, jobs = checks_lez040_runs.CI_RUNS[0]
        checks_lez040_runs._ci_record(Ctx(root=ROOT, git_dir=ROOT), base, run_id, sha,
                                      {"workflow": "sequencer", "event": "push"},
                                      {"lez-040 (harness-1)": jobs["lez-040 (harness-1)"]}, problems)
        self.assertTrue(any("not a v0.4.0 job of the sequencer workflow" in p for p in problems), problems)


class Lez040CiRunAt82594a81TamperTests(Lez040CiRunTamperTests):
    """lez040-run-ci on GitHub's run of ci.yml at 82594a81 (every v0.4.0 job success): the cases of the base class that
    name this run's own lines, with its values."""
    BASE = "docs/port-v0.4.0/ci-82594a81"

    def test_another_commit(self):
        def change(record):
            record["run"]["head_sha"] = "82594a81414465e6c218d548cd7b37d7f6f9ab57"
        self._fails(self._edit_run(change), "head_sha")

    def test_the_privacy_summary(self):
        self._fails(self._log_edit("lez-040__updater-privacy_", "summary: 33 of 33 checks hold", "summary: 32 of 33 checks hold"),
                    "privacy suite's summary")

    def test_the_privacy_summary_in_its_passing_form(self):
        self._fails(self._log_edit("lez-040__updater-privacy_", "summary: 33 of 33 checks hold", "summary: 6 of 33 checks FAILED"),
                    "privacy suite's summary")

    def test_the_privacy_job_failed(self):
        def change(record):
            next(j for j in record["jobs"] if j["name"] == "lez-040 (updater-privacy)")["conclusion"] = "failure"
        self._fails(self._edit_run(change), "updater-privacy): conclusion")


class Lez040CiSequencerRunTamperTests(unittest.TestCase):
    """lez040-run-ci on GitHub's run of sequencer.yml's v0.4.0 jobs at 82594a81: a copy of its inputs passes; a step's
    conclusion, a step renamed or missing, CI's Check line gone from the log, a record byte changed (pinned or not), a
    record the run did not write (the checkout's), a record file SHA256SUMS does not pin, the clock of the Check step,
    a guest id, or a round-trip step must FAIL with a line naming it."""
    CID = "lez040-run-ci"
    BASE = "docs/port-v0.4.0/ci-seq-82594a81"
    ZONE = "artifacts/ci-zone-v040-records"
    ATTEST = "artifacts/ci-sequencer-attest-v040-records"
    TRIP = "artifacts/ci-sequencer-roundtrip-v040-records"

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    _copy = Lez040CiRunTamperTests._copy
    _result = Lez040CiRunTamperTests._result
    _repin = Lez040CiRunTamperTests._repin
    _log_edit = Lez040CiRunTamperTests._log_edit
    _edit_run = Lez040CiRunTamperTests._edit_run
    _fails = Lez040CiRunTamperTests._fails

    def _record_edit(self, rel: str, old: str, new: str, repin: bool = True):
        def edit(root):
            _replace(root / self.BASE / rel, old, new)
            if repin:
                self._repin(root, rel)
        return edit

    def _job(self, record, name):
        return next(j for j in record["jobs"] if j["name"] == name)

    def test_01_passes_on_the_tree_and_on_a_copy(self):
        self.assertEqual(run_check(REGISTRY[self.CID], Ctx(root=ROOT, git_dir=ROOT)).status, "PASS")
        r = self._result()
        self.assertEqual(r.status, "PASS", r.lines)
        self.assertTrue(any("the private attestation applied" in ln for ln in r.lines), r.lines)

    def test_a_step_conclusion(self):
        def change(record):
            self._job(record, "sequencer-attest-v040")["steps"][14]["conclusion"] = "failure"
        self._fails(self._edit_run(change), "sequencer-attest-v040: step")

    def test_a_step_renamed_or_missing(self):
        def renamed(record):
            self._job(record, "sequencer-zone-v040")["steps"][11]["name"] += " (another)"
        def missing(record):
            del self._job(record, "sequencer-roundtrip-v040")["steps"][13]
        self._fails(self._edit_run(renamed), "sequencer-zone-v040: its steps in order")
        self._fails(self._edit_run(missing), "sequencer-roundtrip-v040: its steps in order")

    def test_the_check_line_gone_from_the_log(self):
        self._fails(self._log_edit("sequencer-zone-v040", "Z vote/facts.json: ok", "Z vote/facts.json: not ok"),
                    "did not print 'vote/facts.json: ok'")

    def test_a_record_byte_without_the_pin(self):
        def edit(root):
            path = root / self.BASE / self.TRIP / "run/steps.tsv"
            data = path.read_bytes()
            path.write_bytes(data[:-1] + (b" " if data[-1:] != b" " else b"\n"))
        self._fails(edit, "differs from SHA256SUMS")

    def test_a_zone_fact_ci_refuses(self):
        import json as json_
        def edit(root):
            path = root / self.BASE / self.ZONE / "vote/facts.json"
            facts = json_.loads(path.read_text())
            facts["posting_timeframe_voted"] = facts["posting_timeframe_before"] + 31   # not the one in force + 30
            path.write_text(json_.dumps(facts, indent=1) + "\n")
            self._repin(root, f"{self.ZONE}/vote/facts.json")
        self._fails(edit, "CI's check here")

    def test_the_checkouts_record_instead_of_the_runs(self):
        import subprocess
        def edit(root):
            old = subprocess.run(["git", "show", "82594a81:e2e/runs/ci-zone-v040/standalone/facts.json"], cwd=ROOT,
                                 capture_output=True, check=True).stdout
            (root / self.BASE / self.ZONE / "standalone/facts.json").write_bytes(old)
            self._repin(root, f"{self.ZONE}/standalone/facts.json")
        self._fails(edit, "not written by this run")

    def test_a_record_file_not_pinned(self):
        self._fails(lambda root: (root / self.BASE / self.TRIP / "extra.txt").write_text("x\n"), "does not pin")

    def test_the_check_steps_clock(self):
        # a day later than GitHub's Check step began: the data's age bounds no longer hold
        self._fails(self._log_edit("sequencer-attest-v040", "2026-11-28T23:36:02.4221693Z ##[group]Run scripts/ci/sequencer-attest.sh",
                                   "2026-11-29T23:36:02.4221693Z ##[group]Run scripts/ci/sequencer-attest.sh"),
                    "CI's check here")

    def test_a_guest_id(self):
        import re as re_
        def edit(root):
            path = root / self.BASE / self.ATTEST / "guest-ids.tsv"
            text = path.read_text()
            line = next(ln for ln in text.splitlines() if ln.startswith("ferrata_consumer\t"))
            cells = line.split("\t")
            cells[1] = cells[1][:-1] + ("0" if cells[1][-1] != "0" else "1")
            path.write_text(text.replace(line, "\t".join(cells)))
            self._repin(root, f"{self.ATTEST}/guest-ids.tsv")
        self._fails(edit, "guest-ids.tsv")

    def test_a_round_trip_step(self):
        def edit(root):
            path = root / self.BASE / self.TRIP / "run/steps.tsv"
            lines = path.read_text().splitlines(keepends=True)
            path.write_text("".join(lines[:-1]))
            self._repin(root, f"{self.TRIP}/run/steps.tsv")
        self._fails(edit, "CI's check here")


class Lez040CiRunWhereTests(unittest.TestCase):
    """Where each recorded job ran (scripts/fetch-ci-run.py's labels and ran_on; checks_lez040_runs._ran_on): printed by
    lez040-run-ci; a record made after the desktop runners existed must say it, and as its labels say; a job on the
    desktop runners is checked and shown like any other, its steps for the other runners skipped, and gates nothing."""
    CID = "lez040-run-ci"
    BASE = "docs/port-v0.4.0/ci-6a539b7f"
    SEQ = "docs/port-v0.4.0/ci-seq-51a246c2"
    DESKTOP_LABELS = ["self-hosted", "Linux", "X64", "pc"]

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    _copy = Lez040CiRunTamperTests._copy
    _result = Lez040CiRunTamperTests._result
    _repin = Lez040CiRunTamperTests._repin
    _fails = Lez040CiRunTamperTests._fails

    def _edit(self, base, change):
        def edit(root):
            path = root / base / "run.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            change(record)
            path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            saved, self.BASE = self.BASE, base
            try:
                self._repin(root, "run.json")
            finally:
                self.BASE = saved
        return edit

    def test_each_job_says_where_it_ran(self):
        r = run_check(REGISTRY[self.CID], Ctx(root=ROOT, git_dir=ROOT))
        self.assertEqual(r.status, "PASS", r.lines)
        listed = sum(len(jobs) for *_, jobs in checks_lez040_runs.CI_RUNS)
        self.assertEqual(sum(ln.count(" on GitHub's runners") for ln in r.lines if ln.startswith("run ")), listed, r.lines)

    def test_ran_on_from_the_record(self):
        ran_on = checks_lez040_runs._ran_on
        self.assertEqual(ran_on({}, {}, hosted_only=True), "hosted")  # fetched before labels; the workflow GitHub's only
        self.assertIsNone(ran_on({}, {}))  # the workflow could send a job to the desktop: it must say
        gh = {"labels": ["ubuntu-latest"], "runner_group": "GitHub Actions"}
        self.assertEqual(ran_on({}, dict(gh, ran_on="hosted")), "hosted")
        self.assertEqual(ran_on({}, {"labels": self.DESKTOP_LABELS, "runner_group": "Default", "ran_on": "desktop"}),
                         "desktop")
        self.assertIsNone(ran_on({}, {"labels": self.DESKTOP_LABELS, "runner_group": "Default", "ran_on": "hosted"}))
        self.assertIsNone(ran_on({}, dict(gh, ran_on="desktop")))  # against its labels and group
        # a hosted label on a runner of another group (a self-hosted runner can carry any label) is no hosted run
        self.assertIsNone(ran_on({}, {"labels": ["ubuntu-latest"], "runner_group": "Default", "ran_on": "hosted"}))
        self.assertIsNone(ran_on({}, {"labels": ["ubuntu-latest"], "ran_on": "hosted"}, hosted_only=True))  # no group
        self.assertIsNone(ran_on({}, dict(gh, ran_on=None), hosted_only=True))  # no runner took it
        self.assertIsNone(ran_on({}, {"ran_on": "hosted"}, hosted_only=True))  # labels missing beside it

    def test_hosted_only_from_the_workflow_at_the_commit(self):
        hosted_only = checks_lez040_runs._hosted_only
        self.assertTrue(hosted_only(ROOT, "37769a33", "sequencer"))  # before the desktop routing
        self.assertTrue(hosted_only(ROOT, "37769a33", "ci"))
        self.assertFalse(hosted_only(ROOT, "ed1b50d3", "sequencer"))  # the routing's first commit
        self.assertFalse(hosted_only(ROOT, "ed1b50d3", "ci"))
        self.assertFalse(hosted_only(ROOT, "37769a33", "no-such-workflow"))
        self.assertFalse(hosted_only(ROOT, "0" * 40, "ci"))

    def test_fetch_ci_run_records_where(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("fetch_ci_run", ROOT / "scripts" / "fetch-ci-run.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        gh = {"labels": ["ubuntu-latest"], "runner_group_name": "GitHub Actions"}
        self.assertEqual(mod.where(dict(gh, runner_name="GitHub Actions 1000001")),
                         (["ubuntu-latest"], "GitHub Actions", "hosted"))
        self.assertEqual(mod.where({"labels": self.DESKTOP_LABELS, "runner_group_name": "Default", "runner_name": "runner-b"}),
                         (self.DESKTOP_LABELS, "Default", "desktop"))
        self.assertEqual(mod.where({"labels": ["ubuntu-latest"], "runner_group_name": "Default", "runner_name": "runner-b"}),
                         (["ubuntu-latest"], "Default", "desktop"))  # a hosted label on another group's runner
        self.assertEqual(mod.where(dict(gh, runner_name=None)), (["ubuntu-latest"], "GitHub Actions", None))
        self.assertEqual(mod.where(dict(gh, runner_name="")), (["ubuntu-latest"], "GitHub Actions", None))

    def test_a_record_whose_workflow_could_reach_the_desktop_must_say_where(self):
        # the same record held to a commit whose ci.yml can send a job to the desktop runners (the entry's commit
        # changed with the run's): without labels, where its jobs ran is not known
        problems = []
        base, run_id, sha, meta, jobs = next(e for e in checks_lez040_runs.CI_RUNS if e[0] == self.BASE)
        real = checks_lez040_runs._hosted_only
        try:
            checks_lez040_runs._hosted_only = lambda *a: False
            checks_lez040_runs._ci_record(Ctx(root=ROOT, git_dir=ROOT), base, run_id, sha, meta, jobs, problems)
        finally:
            checks_lez040_runs._hosted_only = real
        self.assertTrue(any("where it ran is not recorded" in p for p in problems), problems)

    def test_ran_on_against_its_labels(self):
        def change(record):
            job = next(j for j in record["jobs"] if j["name"] == "lez-040 (harness-1)")
            job["labels"], job["ran_on"] = self.DESKTOP_LABELS, "hosted"
        self._fails(self._edit(self.BASE, change), "harness-1): where it ran is not recorded, or not as its labels say")

    def test_a_job_on_the_desktop_runners_is_shown_so(self):
        def change(record):
            job = next(j for j in record["jobs"] if j["name"] == "lez-040 (harness-1)")
            job["labels"], job["ran_on"] = self.DESKTOP_LABELS, "desktop"
        r = self._result(self._edit(self.BASE, change))
        self.assertEqual(r.status, "PASS", r.lines)
        self.assertTrue(any("harness-1 success 45 passed on the desktop runners" in ln for ln in r.lines), r.lines)

    def test_the_steps_each_kind_of_runner_skips(self):
        # sequencer.yml as this tree writes it: on GitHub's runners the desktop's prepare step is skipped, on the desktop
        # the steps only GitHub's runners take (disk, apt-get, sccache, the home's and the Rust caches)
        text = (ROOT / ".github/workflows/sequencer.yml").read_text(encoding="utf-8")
        for job, desktop_skips in (("sequencer-attest-v040", 6), ("sequencer-zone-v040", 5), ("sequencer-roundtrip-v040", 6)):
            with self.subTest(job=job):
                steps = checks_lez040_runs._workflow_steps(text, job)
                self.assertNotIn(None, steps)
                on = {w: [checks_lez040_runs._step_conclusion(s[2], w) for s in steps] for w in ("hosted", "desktop")}
                self.assertEqual(on["hosted"].count("skipped"), 1)
                self.assertEqual(steps[on["hosted"].index("skipped")][1], "scripts/ci/desktop.sh prepare")
                self.assertEqual(on["desktop"].count("skipped"), desktop_skips)
                self.assertTrue(all(steps[i][0].startswith(("Free disk space", "System libraries", "RISC Zero's toolchains (restored",
                                                            "The checked native archives", "Run mozilla-actions/sccache-action",
                                                            "Run Swatinem/rust-cache"))
                                    for i, c in enumerate(on["desktop"]) if c == "skipped"), steps)
                check = [s for s in steps if s[0].startswith("Check (")]
                self.assertEqual([checks_lez040_runs._step_conclusion(s[2], w) for s in check for w in ("hosted", "desktop")],
                                 ["success", "success"])
        self.assertEqual(checks_lez040_runs._step_conclusion("always()", "desktop"), "success")

    def test_a_command_as_githubs_runners_run_it(self):
        # desktop.sh isolate runs its command as it is off the desktop runners; nothing else is rewritten
        h = checks_lez040_runs._hosted_command
        self.assertEqual(h('TMPDIR="$RUNNER_TEMP" ../scripts/ci/desktop.sh isolate attestor/zone-v040.sh vote a b'),
                         'TMPDIR="$RUNNER_TEMP" attestor/zone-v040.sh vote a b')
        self.assertEqual(h("scripts/ci/desktop.sh isolate cli/v040/ci-roundtrip.sh run x"), "cli/v040/ci-roundtrip.sh run x")
        for same in ("scripts/ci/desktop.sh prepare", "other/desktop.sh isolate x", "xscripts/ci/desktop.sh isolate x",
                     "attestor/zone-v040.sh vote a b"):
            self.assertEqual(h(same), same)

    def test_a_skipped_step_is_held_to_the_runner(self):
        # the run at 51a246c2 (no step guarded there): a step skipped fails on either kind of runner
        def change(record, where):
            job = next(j for j in record["jobs"] if j["name"] == "sequencer-zone-v040")
            job["labels"], job["ran_on"] = (self.DESKTOP_LABELS, "desktop") if where == "desktop" else (["ubuntu-latest"], "hosted")
            job["runner_group"] = "Default" if where == "desktop" else "GitHub Actions"
            next(s for s in job["steps"] if s["name"].startswith("Free disk space"))["conclusion"] = "skipped"
        for where in ("hosted", "desktop"):
            with self.subTest(where=where):
                self._fails(self._edit(self.SEQ, lambda r: change(r, where)), "concluded 'skipped'")


class Lez040CiZoneTamperTests(unittest.TestCase):
    """lez040-run-ci-zone: the box run of sequencer.yml's sequencer-zone-v040. A copy of its inputs passes; a step that
    did not exit 0, a step missing, a job command the README lacks, or a fact the checker refuses must FAIL."""
    CID = "lez040-run-ci-zone"
    REC = "e2e/runs/ci-zone-v040"

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def _result(self, edit=None):
        with tempfile.TemporaryDirectory(prefix="ci-zone-", dir=SCRATCH) as temporary:
            root = Path(temporary)
            for rel in sorted(set(REGISTRY[self.CID].inputs)):
                source, target = ROOT / rel, root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)
            if edit:
                edit(root)
            return run_check(REGISTRY[self.CID], Ctx(root=root, git_dir=ROOT))

    def _fails(self, edit, contains):
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any(contains.casefold() in ln.casefold() for ln in r.lines), r.lines)

    def test_01_passes(self):
        self.assertEqual(run_check(REGISTRY[self.CID], Ctx(root=ROOT, git_dir=ROOT)).status, "PASS")
        self.assertEqual(self._result().status, "PASS")

    def test_a_step_failed(self):
        self._fails(lambda root: _replace(root / self.REC / "ci/steps.txt", "vote exit 0", "vote exit 1"),
                    "step vote exit 1 did not exit 0")

    def test_a_step_missing(self):
        def edit(root):
            path = root / self.REC / "ci/steps.txt"
            path.write_text("".join(ln + "\n" for ln in path.read_text().splitlines() if " risc0 " not in ln))
        self._fails(edit, "the steps in order")

    def test_a_job_command_not_run(self):
        self._fails(lambda root: _replace(root / self.REC / "README.md", "ZONE_BUNDLE_JOBS=4 checkpoint/attestor/zone-bundle.sh",
                                          "ZONE_BUNDLE_JOBS=8 checkpoint/attestor/zone-bundle.sh"),
                    "is not among the commands it ran")

    def test_a_fact_the_checker_refuses(self):
        def edit(root):
            path = root / self.REC / "vote/facts.json"
            facts = json.loads(path.read_text())
            text = json.dumps(facts)
            path.write_text(text.replace('"bedrock_took_params": true', '"bedrock_took_params": false'))
            self.assertNotEqual(path.read_text(), text if '"bedrock_took_params": true' in text else "")
        self._fails(edit, "check_zone_v040.py says")


class Lez040SeqAttestTamperTests(unittest.TestCase):
    """lez040-run-sequencer-attest: CI's check stage on the box record of sequencer-attest-v040. A copy of its inputs
    passes; a failed step before the check, the private attestation's row gone, or a guest id that is not the
    documented one must FAIL."""
    CID = "lez040-run-sequencer-attest"
    REC = "e2e/runs/ci-sequencer-attest-v040"

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def _result(self, edit=None):
        with tempfile.TemporaryDirectory(prefix="seq-attest-", dir=SCRATCH) as temporary:
            root = Path(temporary)
            for rel in sorted(set(REGISTRY[self.CID].inputs)):
                source, target = ROOT / rel, root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)
            if edit:
                edit(root)
            return run_check(REGISTRY[self.CID], Ctx(root=root, git_dir=ROOT))

    def _fails(self, edit, contains):
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any(contains.casefold() in ln.casefold() for ln in r.lines), r.lines)

    def test_01_passes(self):
        self.assertEqual(run_check(REGISTRY[self.CID], Ctx(root=ROOT, git_dir=ROOT)).status, "PASS")
        r = self._result()
        self.assertEqual(r.status, "PASS", r.lines)

    def test_a_step_before_the_check_failed(self):
        self._fails(lambda root: _replace(root / self.REC / "ci/steps.txt", " build exit 0 ", " build exit 2 "),
                    "step build exit 2")

    def test_the_private_attestation_row_gone(self):
        def edit(root):
            path = root / self.REC / "records/run.tsv"
            path.write_text("".join(ln + "\n" for ln in path.read_text().splitlines()
                                    if "AttestPrivately" not in ln))
        self._fails(edit, "private attestation")

    def test_a_guest_id_not_the_documented_one(self):
        self._fails(lambda root: _replace(root / self.REC / "guest-ids.tsv", "ferrata_consumer\t41a36bde",
                                          "ferrata_consumer\t41a36bdf"), "is not docs/image-ids.md's v0.4.0 id")


class Lez040CiGatesTamperTests(unittest.TestCase):
    """lez040-ci-gates: a v0.4.0 job runs without continue-on-error only on a recorded passing run of it whose tree has
    this tree's inputs of the job. With every job shown (continue-on-error) it passes; a job that gates on GitHub's run
    at another tree, on a failed box run, or on a run before its steps changed must FAIL; a passing box run at this
    tree (HEAD) qualifies it."""
    CID = "lez040-ci-gates"
    # The job's header as ci.yml writes it, the path filter's two lines included (the job runs on every push to main).
    GUESTS = ("  lez-040-guests:\n    needs: changes\n    if: needs.changes.outputs.heavy == 'true'\n    runs-on: ubuntu-latest\n    timeout-minutes: 90\n"
              "    continue-on-error: true\n")
    # GitHub's runs of record (left out unless a test copies them)
    GITHUB_AT_TREE = ("docs/port-v0.4.0/ci-82594a81", "docs/port-v0.4.0/ci-seq-82594a81",
                      "docs/port-v0.4.0/ci-51a246c2",
                      "docs/port-v0.4.0/ci-seq-51a246c2",
                      "docs/port-v0.4.0/ci-8489a055",
                      "docs/port-v0.4.0/ci-seq-8489a055")
    # The positive fixtures are pinned to the commits whose runs of record stand for their trees, not to HEAD, so that an
    # integration changing the jobs' inputs needs no edit here (HEAD's own verdict: test_this_trees_gates_...):
    # lez-040-next at 51a246c2, where GitHub's runs of ci.yml and sequencer.yml passed every v0.4.0 job; and lez-040 at
    # 2a141c65, whose cli/ and modules/ changed since GitHub's runs at 82594a81 while no other file their jobs read did.
    PIN = "51a246c2bae26c712b35445946683bfdaef02ee8"
    PIN_H1 = "2a141c65f9834cc644f4e36003fea8b49372d7e4"
    _pinned = None

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        import subprocess
        cls.HEAD = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                                  check=True).stdout.strip()

    def _result(self, edit=None, at=None):
        """The check on a copy of its inputs, every job shown, then `edit`. `at`: an ancestor commit whose tree is under
        check instead of this one (its workflows here; git's tree at it for the files the jobs read, the check's
        git_head); the run records and the checkers that hold them stay this tree's."""
        import subprocess
        with tempfile.TemporaryDirectory(prefix="ci-gates-", dir=SCRATCH) as temporary:
            root = Path(temporary)
            for rel in sorted(set(REGISTRY[self.CID].inputs)):
                source, target = ROOT / rel, root / rel
                if not source.exists():  # a record not yet made (the -gate runs)
                    continue
                if rel.startswith("docs/port-v0.4.0/ci-box-") or rel.endswith("-gate-2") or rel in self.GITHUB_AT_TREE:
                    continue  # this tree's runs of record: each test makes the runs it needs
                target.parent.mkdir(parents=True, exist_ok=True)
                (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)
            if at:
                for wf in (".github/workflows/ci.yml", ".github/workflows/sequencer.yml"):
                    (root / wf).write_bytes(subprocess.run(["git", "show", f"{at}:{wf}"], cwd=ROOT, capture_output=True,
                                                           check=True).stdout)
            _shown(root)
            if edit:
                edit(root)
            ctx = Ctx(root=root, git_dir=ROOT)
            if at:
                ctx.git_head = at
            return run_check(REGISTRY[self.CID], ctx)

    def _pinned_gating(self):
        """As of PIN, every job gating, GitHub's runs copied in (computed once)."""
        if Lez040CiGatesTamperTests._pinned is None:
            Lez040CiGatesTamperTests._pinned = self._result(self._with_github_runs, at=self.PIN)
        return Lez040CiGatesTamperTests._pinned

    def _box(self, root, line, gate_guests=True, step_edit=None, steps=None):
        if gate_guests:
            _replace(root / ".github/workflows/ci.yml", self.GUESTS, self.GUESTS.replace("    continue-on-error: true\n", ""))
        if step_edit:
            _replace(root / ".github/workflows/ci.yml", *step_edit)
        box = root / "docs/port-v0.4.0/ci-box-test"
        box.mkdir(parents=True)
        (box / "README.md").write_text(f"The tree was `lez-040-pub` at `{self.HEAD}`.\n")
        (box / "jobs.txt").write_text(line + "\n")
        if steps is None:
            steps = ["1-check-shards exit 0", "1-install-risc0 exit 0", "1-fetch-upstream exit 0", "guests-ids exit 0",
                     "guests-diff exit 0", "guests-fidelity exit 101"]
        (box / "steps-1.txt").write_text("".join(f"{ln} 1 s 00:00:00\n" for ln in steps))
        for ln in steps:
            (box / f"{ln.split()[0]}.log").write_text("log\n")

    def test_01_passes(self):
        """Every job shown: PASS. As of PIN, every job gating on GitHub's runs of that tree: PASS."""
        self.assertEqual(self._result().status, "PASS")
        r = self._pinned_gating()
        self.assertEqual(r.status, "PASS", r.lines)

    def test_this_trees_gates_pass_or_name_only_runs_whose_inputs_changed(self):
        """This tree (HEAD and what is uncommitted): the check passes, or it fails only because a gating job has no run
        of record on this tree's inputs, each such problem naming a run of record whose files the job reads changed
        since (what an integration that changes those inputs shows until its own runs are recorded); no other kind of
        problem (no job missing, no unreadable record, no gating job without any passing run). A job whose own steps
        changed since its runs of record (the desktop runners' routing, 29 November 2026) names those runs so too."""
        import re
        r = run_check(REGISTRY[self.CID], Ctx(root=ROOT, git_dir=ROOT))
        if r.status == "PASS":
            return
        self.assertEqual(r.status, "FAIL", r.lines)
        head = re.fullmatch(r"the v0\.4\.0 jobs' gating: (\d+) problem\(s\)", r.lines[0])
        self.assertTrue(head, r.lines)
        problems = [ln for ln in r.lines[1:] if not re.fullmatch(r"\.\.\. and \d+ more", ln)]
        self.assertEqual(len(problems), min(int(head.group(1)), 20), r.lines)
        shape = re.compile(r"\.github/workflows/(ci|sequencer)\.yml: ([a-z0-9-]+) gates, but no recorded run of '([^']+)' "
                           r"passed on a tree with this tree's files and the job's steps: (.+)")
        changed = re.compile(r"\S+: (\d+ file\(s\) a job may read changed since [0-9a-f]{8} \(|the job's steps \(or a job "
                             r"its code parses\) changed since [0-9a-f]{8}$)")
        for ln in problems:
            with self.subTest(problem=ln[:120]):
                m = shape.fullmatch(ln)
                self.assertTrue(m, ln)
                self.assertIn(m.group(2), checks_lez040_runs.GATE_JOBS, ln)
                self.assertTrue(any(changed.match(why) for why in m.group(4).split("; ")), ln)

    def test_a_gate_on_githubs_run_at_another_tree(self):
        def edit(root):
            head = ("  lez-040:\n    name: lez-040 (${{ matrix.shard }})\n    needs: changes\n    if: needs.changes.outputs.heavy == 'true'\n"
                    "    runs-on: ubuntu-latest\n    timeout-minutes: 120\n")
            _replace(root / ".github/workflows/ci.yml", head + "    continue-on-error: true\n", head)
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("no recorded run of 'lez-040 (harness-1)'" in ln for ln in r.lines), r.lines)

    def _with_github_runs(self, root, change=None):
        for rel in self.GITHUB_AT_TREE:
            shutil.copytree(ROOT / rel, root / rel)
        _gating(root)
        if change:
            change(root)

    def test_githubs_passing_runs_qualify_every_job(self):
        """As of PIN, GitHub's runs of that tree (ci and sequencer, every v0.4.0 job success) qualify all six jobs, each
        gating: the round trip too, whose cli/, vault/, monitor/ and modules/ are the run's. As of PIN_H1, GitHub's runs
        at 82594a81 qualify the five jobs whose read files that tree keeps, but not the round trip: it builds and runs
        the ferrata tool and its clients from cli/ (and modules/), which changed since 82594a81 (review H1: the shared
        sequencer trees left cli/ out, and a change there passed)."""
        self.assertTrue(all(t in checks_lez040_runs._seq_trees("sequencer-roundtrip-v040")
                            for t in ("cli/", "vault/", "monitor/", "modules/")))
        self.assertNotIn("cli/", checks_lez040_runs._seq_trees("sequencer-zone-v040"))
        r = self._pinned_gating()
        self.assertEqual(r.status, "PASS", r.lines)
        for job, rec in (("lez-040", "ci-51a246c2"), ("lez-040-privacy", "ci-51a246c2"), ("lez-040-guests", "ci-51a246c2"),
                         ("sequencer-zone-v040", "ci-seq-51a246c2"), ("sequencer-attest-v040", "ci-seq-51a246c2"),
                         ("sequencer-roundtrip-v040", "ci-seq-51a246c2")):
            with self.subTest(job=job, at="51a246c2"):
                self.assertTrue(any(ln.startswith(f"{job}: gates;") and f"docs/port-v0.4.0/{rec} at 51a246c2" in ln
                                    for ln in r.lines), r.lines)
        # as of PIN_H1, every job gating: the round trip's is the one problem, for files it reads under cli/
        r = self._result(self._with_github_runs, at=self.PIN_H1)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the v0.4.0 jobs' gating: 1 problem(s)", r.lines)
        self.assertTrue(any("sequencer-roundtrip-v040 gates, but no recorded run" in ln and "changed since 82594a81 (cli/" in ln
                            for ln in r.lines), r.lines)

        def round_trip_shown(root):  # the round trip keeps its continue-on-error: the other five gate on the records
            self._with_github_runs(root)
            path = root / ".github/workflows/sequencer.yml"
            head = "  sequencer-roundtrip-v040:\n    runs-on: ubuntu-latest\n"
            _replace(path, head, head + "    continue-on-error: true\n")
        r = self._result(round_trip_shown, at=self.PIN_H1)
        self.assertEqual(r.status, "PASS", r.lines)
        for job, rec in (("lez-040", "ci-82594a81"), ("lez-040-privacy", "ci-82594a81"), ("lez-040-guests", "ci-82594a81"),
                         ("sequencer-zone-v040", "ci-seq-82594a81"), ("sequencer-attest-v040", "ci-seq-82594a81")):
            with self.subTest(job=job):
                self.assertTrue(any(ln.startswith(f"{job}: gates;") and f"docs/port-v0.4.0/{rec} at 82594a81" in ln
                                    for ln in r.lines), r.lines)

    def test_a_run_on_the_desktop_runners_does_not_gate(self):
        """As of PIN, where GitHub's runs qualify every job: the same run with sequencer-zone-v040 recorded as run on the
        desktop runners (its record otherwise as GitHub served it, pins renewed) qualifies that job no more, and the
        problem says why (the only problem); unchanged, each job gates on its run on GitHub's runners."""
        base = "docs/port-v0.4.0/ci-seq-51a246c2"

        def change(root):
            path = root / base / "run.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            job = next(j for j in record["jobs"] if j["name"] == "sequencer-zone-v040")
            job["labels"], job["ran_on"] = ["self-hosted", "Linux", "X64", "pc"], "desktop"
            path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            import hashlib
            sums = root / base / "SHA256SUMS"
            sums.write_text("".join(
                (f"{hashlib.sha256(path.read_bytes()).hexdigest()}  run.json\n" if ln.endswith("  run.json") else ln + "\n")
                for ln in sums.read_text().splitlines()))
        r = self._result(lambda root: self._with_github_runs(root, change), at=self.PIN)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertIn("the v0.4.0 jobs' gating: 1 problem(s)", r.lines)
        self.assertTrue(any("sequencer-zone-v040 gates, but no recorded run" in ln and f"{base}: ran on the desktop runners" in ln
                            for ln in r.lines), r.lines)
        # unchanged, every job gates on GitHub's runs, and says so
        r = self._pinned_gating()
        self.assertEqual(r.status, "PASS", r.lines)
        for job in checks_lez040_runs.GATE_JOBS:
            with self.subTest(job=job):
                self.assertTrue(any(ln.startswith(f"{job}: gates;") and "at 51a246c2 on GitHub's runners" in ln
                                    for ln in r.lines), r.lines)

    def test_a_github_run_whose_record_fails_does_not_qualify(self):
        """As of PIN, where GitHub's runs qualify every job (test_githubs_...), the sequencer run's record with the round
        trip's own step failed (pins renewed) is no record lez040-run-ci holds: it qualifies none of its three jobs, while
        ci.yml's jobs still gate on their own run."""
        base = "docs/port-v0.4.0/ci-seq-51a246c2"

        def change(root):
            path = root / base / "run.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            job = next(j for j in record["jobs"] if j["name"] == "sequencer-roundtrip-v040")
            step = next(s for s in job["steps"] if s["name"].startswith("The round trip ("))  # the round trip's own step
            step["conclusion"] = "failure"
            path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            Lez040CiRunTamperTests._repin(type("T", (), {"BASE": base})(), root, "run.json")
        r = self._result(lambda root: self._with_github_runs(root, change), at=self.PIN)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertEqual(r.lines[0], "the v0.4.0 jobs' gating: 3 problem(s)", r.lines)
        for job in checks_lez040_runs.SEQ_JOBS:
            with self.subTest(job=job):
                self.assertTrue(any(f"no recorded run of '{job}'" in ln and base not in ln for ln in r.lines[1:]), r.lines)

    def test_blobs_at_reads_past_a_tree_and_a_missing_path(self):
        """The pinned-commit reader (one git cat-file --batch): a directory's tree object printed between two files, and
        a path the commit lacks, leave the files after them read whole."""
        import subprocess
        paths = ["README.md", "scripts", "no/such/file", ".github/workflows/ci.yml"]
        got = checks_lez040_runs._blobs_at(ROOT, self.PIN, paths)
        self.assertIsNone(got["scripts"])
        self.assertIsNone(got["no/such/file"])
        for rel in ("README.md", ".github/workflows/ci.yml"):
            want = subprocess.run(["git", "show", f"{self.PIN}:{rel}"], cwd=ROOT, capture_output=True, text=True).stdout
            self.assertEqual(got[rel], want, rel)

    def test_a_passing_box_run_at_this_tree_qualifies(self):
        r = self._result(lambda root: self._box(root, "lez-040-guests exit 0"))
        self.assertEqual(r.status, "PASS", r.lines)
        self.assertTrue(any(ln.startswith("lez-040-guests: gates; lez-040-guests: docs/port-v0.4.0/ci-box-test")
                            for ln in r.lines), r.lines)

    def test_a_box_record_without_the_jobs_steps_does_not_qualify(self):
        """Round 4 of review: jobs.txt alone (or a step failed, or a step's log missing) is no run of the job."""
        cases = {
            "no steps": ["1-check-shards exit 0", "1-install-risc0 exit 0", "1-fetch-upstream exit 0"],
            "diff failed": ["1-check-shards exit 0", "1-install-risc0 exit 0", "1-fetch-upstream exit 0",
                            "guests-ids exit 0", "guests-diff exit 1"],
            "no setup": ["guests-ids exit 0", "guests-diff exit 0"],
        }
        for label, steps in cases.items():
            with self.subTest(case=label):
                r = self._result(lambda root, steps=steps: self._box(root, "lez-040-guests exit 0", steps=steps))
                self.assertEqual(r.status, "FAIL", r.lines)

    def test_a_shard_log_without_the_harness_pass_line_does_not_qualify(self):
        from verifylib import checks_lez040_runs as R
        import tempfile as tf
        with tf.TemporaryDirectory(prefix="box-shard-", dir=SCRATCH) as temporary:
            rec = Path(temporary)
            steps = ["1-check-shards", "1-install-risc0", "1-fetch-upstream", "1-vault-libs", "harness-3-build", "harness-3"]
            (rec / "steps-1.txt").write_text("".join(f"{n} exit 0 1 s 00:00:00\n" for n in steps))
            for n in steps:
                (rec / f"{n}.log").write_text("ok\n")
            self.assertFalse(R._box_job_ok(rec, "lez-040 (harness-3)"))
            (rec / "harness-3.log").write_text("test result: ok. 3 passed; 0 failed\n[9 s] passed shard harness-3\n")
            self.assertTrue(R._box_job_ok(rec, "lez-040 (harness-3)"))
            (rec / "harness-3.log").write_text("test result: FAILED. 2 passed; 1 failed\n[9 s] passed shard harness-3\n")
            self.assertFalse(R._box_job_ok(rec, "lez-040 (harness-3)"))

    def test_scripts_count_whole_for_the_sequencer_jobs(self):
        """Review round 5: scripts/fetch-sepolia-checkpoint.py, which the attestation job runs, loads
        fetch-sepolia-gloas.py by its directory, so all of scripts/ counts for the sequencer jobs. ci.yml's jobs run no
        loader of that kind: for them scripts/ci/, scripts/privacy/ and guest-rustc count whole, and another scripts/
        file only when their code names it (scrub_records.py: no)."""
        from verifylib import checks_lez040_runs as R
        for f in ("scripts/scrub_records.py", "scripts/fetch-sepolia-gloas.py", "scripts/guest-rustc.py"):
            self.assertTrue(f.startswith(R.SEQ_TREES), f)
        self.assertTrue("scripts/guest-rustc.py".startswith(R.CI_YML_TREES))
        self.assertFalse("scripts/scrub_records.py".startswith(R.CI_YML_TREES))
        wf = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertEqual(R._named_by_code(ROOT, wf, ("lez-040",), ["scripts/scrub_records.py"], R.CI_YML_TREES), [])
        self.assertEqual(R.SCRIPT_KINDS, (".sh",))

    def test_the_sequencer_jobs_read_what_their_code_names(self):
        """A file outside the sequencer jobs' trees counts when their code names it: a harness test opens
        deploy/testnet/web/msg/client.js by its full path."""
        from verifylib import checks_lez040_runs as R
        wf = (ROOT / ".github/workflows/sequencer.yml").read_text()
        self.assertIn("deploy/testnet/web/msg/client.js",
                      R._named_by_code(ROOT, wf, R.SEQ_JOBS, ["deploy/testnet/web/msg/client.js"], R.SEQ_TREES))

    def test_second_audit_cases_refuse_the_gate(self):
        """The gate's second audit: a continue-on-error step missing from the record; a record at a commit that is not
        an ancestor of this tree."""
        r = self._result(lambda root: self._box(root, "lez-040-guests exit 0", steps=[
            "1-check-shards exit 0", "1-install-risc0 exit 0", "1-fetch-upstream exit 0", "guests-ids exit 0",
            "guests-diff exit 0"]))
        self.assertEqual(r.status, "FAIL", r.lines)
        import subprocess
        orphan = subprocess.run(["git", "commit-tree", "HEAD^{tree}", "-m", "orphan"], cwd=ROOT, capture_output=True,
                                text=True, env={**__import__("os").environ, "GIT_AUTHOR_NAME": "t",
                                                "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                                                "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()
        def edit(root):
            self._box(root, "lez-040-guests exit 0")
            readme = root / "docs/port-v0.4.0/ci-box-test/README.md"
            readme.write_text(readme.read_text().replace(self.HEAD, orphan))
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("is not an ancestor of this tree" in ln for ln in r.lines), r.lines)

    def test_the_lez_harness_matrix_is_read_by_lez_040(self):
        from verifylib import checks_lez040_runs as R
        self.assertEqual(R.PARSED_JOBS["lez-040"], ("lez-harness",))
        wf = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertTrue(R._job_spec_steps(wf, "lez-harness"))

    def test_a_setup_steps_log_missing_does_not_qualify(self):
        from verifylib import checks_lez040_runs as R
        import tempfile as tf
        with tf.TemporaryDirectory(prefix="box-setup-", dir=SCRATCH) as temporary:
            rec = Path(temporary)
            steps = ["1-check-shards", "1-install-risc0", "1-fetch-upstream", "guests-ids", "guests-diff", "guests-fidelity"]
            (rec / "steps-1.txt").write_text("".join(f"{n} exit 0 1 s 00:00:00\n" for n in steps))
            for n in steps:
                (rec / f"{n}.log").write_text("ok\n")
            self.assertTrue(R._box_job_ok(rec, "lez-040-guests"))
            (rec / "1-install-risc0.log").unlink()
            self.assertFalse(R._box_job_ok(rec, "lez-040-guests"))

    def test_a_failed_box_run(self):
        r = self._result(lambda root: self._box(root, "lez-040-guests exit 1"))
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("no recorded run of 'lez-040-guests'" in ln for ln in r.lines), r.lines)

    def test_files_a_job_reads_changed_since_the_run(self):
        import subprocess
        from verifylib import checks_lez040_runs as R
        last = subprocess.run(["git", "log", "-1", "--format=%H", "--", "lez/"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
        parent = subprocess.run(["git", "rev-parse", f"{last}^1"], cwd=ROOT, capture_output=True, text=True,
                                check=True).stdout.strip()
        then = subprocess.run(["git", "show", f"{parent}:.github/workflows/ci.yml"], cwd=ROOT, capture_output=True,
                              text=True).stdout
        if R._job_spec_steps(then, "lez-040-guests") != R._job_spec_steps(
                (ROOT / ".github/workflows/ci.yml").read_text(), "lez-040-guests"):
            self.skipTest("the guests job's steps differ at that commit too")

        def edit(root):
            self._box(root, "lez-040-guests exit 0")
            readme = root / "docs/port-v0.4.0/ci-box-test/README.md"
            readme.write_text(readme.read_text().replace(self.HEAD, parent))
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any(f"a job may read changed since {parent[:8]}" in ln for ln in r.lines), r.lines)

    def test_a_sequencer_record_of_one_passing_line_does_not_qualify(self):
        def edit(root):
            wf = root / ".github/workflows/sequencer.yml"
            text = wf.read_text()
            head = text.split("\n  sequencer-zone-v040:\n", 1)
            body, rest = head[1].split("\n    steps:\n", 1)
            body = "\n".join(ln for ln in body.splitlines() if not ln.strip().startswith("continue-on-error"))
            wf.write_text(head[0] + "\n  sequencer-zone-v040:\n" + body + "\n    steps:\n" + rest)
            rec = root / "e2e/runs/ci-zone-v040-gate-test"  # its own directory (the real gating record may be present)
            (rec / "ci").mkdir(parents=True)
            (rec / "README.md").write_text(f"The tree was `lez-040-pub` at `{self.HEAD}`.\n")
            (rec / "ci/steps.txt").write_text("1 only-this-line exit 0\n")
        r = self._result(edit)
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("no recorded run of 'sequencer-zone-v040'" in ln for ln in r.lines), r.lines)

    def test_a_doc_a_job_reads_changed_since_the_run(self):
        import subprocess
        from verifylib import checks_lez040_runs as R
        last = subprocess.run(["git", "log", "-1", "--format=%H", "--", "docs/image-ids.md"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()
        parent = subprocess.run(["git", "rev-parse", f"{last}^1"], cwd=ROOT, capture_output=True, text=True,
                                check=True).stdout.strip()
        self.assertIn("docs/image-ids.md", R._docs_named_by_code(ROOT))
        changed = R._changed_since(ROOT, parent)
        self.assertIn("docs/image-ids.md", changed)
        self.assertNotIn("docs/port-v0.4.0.md", changed)

    def test_a_steps_continue_on_error_removed_since_the_run(self):
        steps = "        continue-on-error: true\n        timeout-minutes: 45\n        working-directory: checkpoint/fidelity-lez-0-4-0\n"
        if steps not in (ROOT / ".github/workflows/ci.yml").read_text():
            self.skipTest("the guests job has no step-level continue-on-error")
        r = self._result(lambda root: self._box(root, "lez-040-guests exit 0", step_edit=(
            steps, "        timeout-minutes: 45\n        working-directory: checkpoint/fidelity-lez-0-4-0\n")))
        self.assertEqual(r.status, "FAIL", r.lines)
        self.assertTrue(any("the job's steps (or a job its code parses) changed since" in ln for ln in r.lines), r.lines)

    def test_audit_cases_refuse_the_gate(self):
        """The gate audit's cases: a workflow-wide env added, a job's continue-on-error an expression, a job listed as
        failed then passed, a comment line inside a run block changed: each refuses the gate."""
        guests_flag = "    timeout-minutes: 90\n    continue-on-error: true\n"
        cases = {
            "workflow env": lambda root: (self._box(root, "lez-040-guests exit 0"), _replace(
                root / ".github/workflows/ci.yml", "\nenv:\n", "\nenv:\n  RUSTFLAGS: -Dwarnings\n")),
            "expression flag": lambda root: _replace(root / ".github/workflows/ci.yml", guests_flag,
                                                     "    timeout-minutes: 90\n    continue-on-error: ${{ false }}\n"),
            "duplicate lines": lambda root: self._box(root, "lez-040-guests exit 1\nlez-040-guests exit 0"),
        }
        for label, edit in cases.items():
            with self.subTest(case=label):
                r = self._result(edit)
                self.assertEqual(r.status, "FAIL", r.lines)
                self.assertTrue(any("no recorded run of 'lez-040-guests'" in ln for ln in r.lines), r.lines)

    def test_block_scalar_lines_are_compared_and_ci_model_is_read(self):
        from verifylib import checks_lez040_runs as R
        wf = "name: x\njobs:\n  a:\n    steps:\n      - run: |\n          echo one\n          # payload\n  b:\n    x: 1\n"
        self.assertNotEqual(R._job_spec_steps(wf, "a"), R._job_spec_steps(wf.replace("# payload", "# other"), "a"))
        self.assertEqual(R._job_spec_steps(wf, "a"), R._job_spec_steps(wf.replace("  b:\n", "  # note\n  b:\n"), "a"))
        self.assertTrue(R._read_by_jobs("scripts/ci/ci_model.py"))

    def test_a_new_record_directory_under_e2e_runs_is_not_read_but_an_existing_one_is(self):
        import subprocess
        from verifylib import checks_lez040_runs as R
        first = subprocess.run(["git", "log", "--diff-filter=A", "--format=%H", "--",
                                "e2e/runs/zone-bridge-v040/README.md"], cwd=ROOT, capture_output=True,
                               text=True).stdout.split()
        if not first:
            self.skipTest("no commit adding e2e/runs/zone-bridge-v040/")
        before = subprocess.run(["git", "rev-parse", first[-1] + "^1"], cwd=ROOT, capture_output=True,
                                text=True).stdout.strip()
        self.assertFalse([f for f in R._changed_since(ROOT, before) if f.startswith("e2e/runs/zone-bridge-v040/")])
        # once it existed at the run's commit, a later change to it counts
        changes = subprocess.run(["git", "log", "--format=%H", "--", "e2e/runs/zone-bridge-v040/", ":!*.md"],
                                 cwd=ROOT, capture_output=True, text=True).stdout.split()  # Markdown there may differ
        if len(changes) > 1:
            older = subprocess.run(["git", "rev-parse", changes[0] + "^1"], cwd=ROOT, capture_output=True,
                                   text=True).stdout.strip()
            self.assertTrue([f for f in R._changed_since(ROOT, older) if f.startswith("e2e/runs/zone-bridge-v040/")])

    def test_a_step_changed_since_the_run(self):
        r = self._result(lambda root: self._box(root, "lez-040-guests exit 0", step_edit=(
            "  lez-040-guests:\n    needs: changes\n    if: needs.changes.outputs.heavy == 'true'\n    runs-on: ubuntu-latest\n    timeout-minutes: 90\n",
            "  lez-040-guests:\n    needs: changes\n    if: needs.changes.outputs.heavy == 'true'\n    runs-on: ubuntu-latest\n    timeout-minutes: 91\n")))
        self.assertEqual(r.status, "FAIL", r.lines)


class Lez040CiGatesCacheAndFilterTests(unittest.TestCase):
    """lez040-ci-gates leaves out exactly the compile cache's and the path filter's lines (the sccache step, its three
    variables, `needs: changes` and the `if:` on one of its outputs) and scripts/guest-rustc's cache hook; any other
    change to those lines, or beside them, still counts."""
    JOB = ("  lez-040-guests:\n    runs-on: ubuntu-latest\n    timeout-minutes: 90\n    steps:\n"
           "      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4\n"
           "      - name: Build\n        run: cargo build\n")
    CACHED = ("  lez-040-guests:\n    needs: changes\n    if: needs.changes.outputs.heavy == 'true'\n"
              "    runs-on: ubuntu-latest\n    timeout-minutes: 90\n    env:\n      FERRATA_RUSTC_CACHE: sccache\n"
              "      SCCACHE_GHA_ENABLED: \"true\"\n      SCCACHE_IGNORE_SERVER_IO_ERROR: \"1\"\n    steps:\n"
              "      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4\n"
              "      - uses: mozilla-actions/sccache-action@fc920bf0ec8de6ee65d409111f7ec508035751ba # v0.0.11\n"
              "        with:\n          version: v0.19.0\n"
              "      - name: Build\n        run: cargo build\n")

    @staticmethod
    def _spec(job_text):
        from verifylib import checks_lez040_runs as R
        return R._job_spec_steps("name: ci\non:\n  push:\njobs:\n" + job_text + "  other:\n    runs-on: x\n",
                                 "lez-040-guests")

    def test_the_cache_and_filter_lines_are_left_out(self):
        self.assertEqual(self._spec(self.CACHED), self._spec(self.JOB))

    def test_this_trees_jobs_equal_the_runs_of_record(self):
        """The v0.4.0 jobs of this ci.yml, cache and filter left out, as at the box run of record (992bdab0)."""
        import subprocess
        from verifylib import checks_lez040_runs as R
        then = subprocess.run(["git", "show", "992bdab0:.github/workflows/ci.yml"], cwd=ROOT, capture_output=True,
                              text=True)
        if then.returncode:
            self.skipTest("992bdab0 is not in this clone")
        now = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        # Since then the workflow's manual run has the input `hosted` (the desktop runners, 29 November 2026): the
        # workflow's own lines differ by exactly those five, which the comparison counts (so a run before it qualifies
        # no job of ci.yml); the jobs' own lines are as then.
        hosted = ["(workflow)     inputs:", "(workflow)       hosted:",
                  "(workflow)         description: \"Every job on GitHub's runners, none on the desktop runners (a run of record)\"",
                  "(workflow)         type: boolean", "(workflow)         default: false"]
        for job in ("lez-040", "lez-040-privacy", "lez-040-guests", "lez-harness"):
            with self.subTest(job=job):
                steps_now, steps_then = R._job_spec_steps(now, job), R._job_spec_steps(then.stdout, job)
                self.assertTrue(steps_now)
                self.assertEqual([ln for ln in steps_now if ln not in hosted], steps_then)
                self.assertEqual([ln for ln in steps_now if ln in hosted], hosted)

    def test_any_other_change_still_counts(self):
        cases = {
            "another input of the cache step": ("          version: v0.19.0\n",
                                                "          version: v0.19.0\n          token: x\n"),
            "an unpinned cache step": ("sccache-action@fc920bf0ec8de6ee65d409111f7ec508035751ba", "sccache-action@v0.0.11"),
            "RUSTC_WRAPPER beside the cache variables": ("      FERRATA_RUSTC_CACHE: sccache\n",
                                                         "      FERRATA_RUSTC_CACHE: sccache\n      RUSTC_WRAPPER: sccache\n"),
            "another cache tool": ("FERRATA_RUSTC_CACHE: sccache", "FERRATA_RUSTC_CACHE: other"),
            "a condition beside the filter": ("outputs.heavy == 'true'\n", "outputs.heavy == 'true' && false\n"),
            "another output of changes": ("outputs.heavy == 'true'", "outputs.lez == 'true'"),
            "the condition without needs: changes": ("    needs: changes\n", ""),
            "needs of another job": ("    needs: changes\n", "    needs: [changes, test]\n"),
            "the cache action at another commit": ("fc920bf0ec8de6ee65d409111f7ec508035751ba",
                                                   "0000000000000000000000000000000000000000"),
            "another sccache version": ("version: v0.19.0", "version: v0.20.1"),
            "a changed run text": ("run: cargo build", "run: cargo build --release"),
        }
        for label, (old, new) in cases.items():
            with self.subTest(case=label):
                self.assertIn(old, self.CACHED)
                self.assertNotEqual(self._spec(self.CACHED.replace(old, new, 1)), self._spec(self.JOB))

    def test_guest_rustc_counts_unchanged_with_the_hook_alone(self):
        from verifylib import checks_lez040_runs as R
        now = (ROOT / R.GUEST_RUSTC).read_text(encoding="utf-8")
        self.assertEqual(now.count(R.GUEST_RUSTC_CACHE_HOOK), 1, "this tree's scripts/guest-rustc carries the hook")
        then = now.replace(R.GUEST_RUSTC_CACHE_HOOK, "", 1)
        self.assertTrue(R._hook_only(now, then))
        self.assertFalse(R._hook_only(now + now[-40:], then), "another change beside the hook")
        self.assertFalse(R._hook_only(now.replace("exec \"$@\"\n", "exec nice \"$@\"\n"), then))
        self.assertFalse(R._hook_only(now.replace("?*:rustc | ?*:*/rustc", "*:rustc | *:*/rustc"), then),
                         "a changed hook")
        self.assertFalse(R._hook_only(now + R.GUEST_RUSTC_CACHE_HOOK, then), "the hook twice")
        self.assertFalse(R._hook_only(then, then), "no hook: an equal file is not this case")
        # The hook above the zkVM case would send guest units to the cache: refused.
        first_case = now.index("case ")
        moved = now[:first_case] + R.GUEST_RUSTC_CACHE_HOOK + now[first_case:].replace(R.GUEST_RUSTC_CACHE_HOOK, "", 1)
        self.assertEqual(moved.count(R.GUEST_RUSTC_CACHE_HOOK), 1)
        self.assertFalse(R._hook_only(moved, then), "the hook before the zkVM case")

    def test_the_image_id_records_take_guest_rustc_with_the_hook_alone(self):
        """lez040-image-ids holds the guests' recorded ids to their build's inputs, scripts/guest-rustc among them: the
        build's copy with the hook added once counts as the build's; any other change does not."""
        from verifylib import checks_lez040_ids as I
        now = (ROOT / I.GUEST_RUSTC).read_bytes()
        then = I._blob(now.replace(I.GUEST_RUSTC_CACHE_HOOK.encode(), b"", 1))
        self.assertTrue(I.guest_rustc_with_hook_only(now, then))
        self.assertFalse(I.guest_rustc_with_hook_only(now.replace(b'exec "$@"', b'exec nice "$@"'), then))
        self.assertFalse(I.guest_rustc_with_hook_only(now + I.GUEST_RUSTC_CACHE_HOOK.encode(), then))
        self.assertFalse(I.guest_rustc_with_hook_only(now.replace(b"guest-rustc.py", b"guest-rustc2.py"), then))
        self.assertFalse(I.guest_rustc_with_hook_only(now, I._blob(now)), "a blob of another file")
        hook = I.GUEST_RUSTC_CACHE_HOOK.encode()
        first_case = now.index(b"case ")
        moved = now[:first_case] + hook + now[first_case:].replace(hook, b"", 1)
        self.assertFalse(I.guest_rustc_with_hook_only(moved, then), "the hook before the zkVM case")

    def test_a_filter_that_does_not_hold_on_main_does_not_gate(self):
        """A v0.4.0 job under the filter pair gates only while this tree's job `changes` runs it on every push to main."""
        from verifylib import checks_lez040_runs as R
        from verifylib.core import Ctx, REGISTRY, run_check
        import tempfile as tf
        with tf.TemporaryDirectory(prefix="ci-gates-filter-", dir=SCRATCH) as temporary:
            root = Path(temporary)
            for rel in (".github/workflows/ci.yml", ".github/workflows/sequencer.yml"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, root / rel)
            self.assertTrue({"lez-040", "lez-040-privacy", "lez-040-guests"} <= R._main_push_filtered(root, "ci.yml"))
            _replace(root / ".github/workflows/ci.yml", "github.ref == 'refs/heads/main' || ", "")
            self.assertFalse(R._main_push_filtered(root, "ci.yml") & {"lez-040", "lez-040-privacy", "lez-040-guests"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
