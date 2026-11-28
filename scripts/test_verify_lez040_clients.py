#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_lez040_clients (offline, standard library only).

The three checks pass on the repository and on copies of just their declared inputs; each later case alters exactly one
recorded or stated value and requires FAIL with a diagnostic naming that difference. Copies stay under
.scratch/verify-lez040-clients-tests/.

    python3 -I scripts/test_verify_lez040_clients.py
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_lez040_clients  # noqa: E402,F401 - registers the checks
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-lez040-clients-tests"
WEB, ROUNDTRIP, MATRIX = "lez040-run-web", "lez040-run-roundtrip", "lez040-run-matrix"
RELEASE = "lez040-run-roundtrip-release"
CHECK_IDS = (WEB, ROUNDTRIP, MATRIX, RELEASE)
WEB_RUN = "deploy/testnet/web/results/v040-live-1"
WEB_RUN_2 = "deploy/testnet/web/results/v040-live-2"
RT_RUN = "e2e/runs/v040-roundtrip-1"
RT2 = "e2e/runs/v040-roundtrip-2"
M1, M2 = "cli/results/v040-version-matrix-1", "cli/results/v040-version-matrix-2"


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) < 1:
        raise AssertionError(f"tamper target {path}: no {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _edit_json(path: Path, edit) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    edit(data)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


class Lez040ClientsVerifyTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.checks = {cid: REGISTRY[cid] for cid in CHECK_IDS}

    def _copy(self, cid: str, destination: Path) -> Path:
        for rel in sorted(set(self.checks[cid].inputs)):
            source, target = ROOT / rel, destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)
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

    def _altered_secret(self, cid: str, edit, contains: str, secret: str):
        """As _altered, and the diagnostic never repeats the planted secret (review round 3)."""
        with tempfile.TemporaryDirectory(prefix=cid + "-", dir=SCRATCH) as temporary:
            root = self._copy(cid, Path(temporary))
            edit(root)
            result = self._run(cid, root)
        self.assertEqual(result.status, "FAIL", f"{cid} did not detect the alteration")
        self.assertTrue(any(contains.casefold() in line.casefold() for line in result.lines), f"{cid}: {contains!r}")
        self.assertFalse(any(secret in line for line in result.lines), f"{cid}: the diagnostic repeats the secret")

    def test_01_all_pass_on_the_real_tree(self):
        for cid in CHECK_IDS:
            with self.subTest(check=cid):
                result = self._run(cid)
                self.assertEqual(result.status, "PASS", f"{cid}: {result.lines}")

    def test_02_minimal_input_copies_pass(self):
        for cid in CHECK_IDS:
            with self.subTest(check=cid), tempfile.TemporaryDirectory(prefix=cid + "-clean-", dir=SCRATCH) as temporary:
                result = self._run(cid, self._copy(cid, Path(temporary)))
                self.assertEqual(result.status, "PASS", f"{cid}: {result.lines}")

    def test_03_metadata_and_inputs(self):
        for cid, c in self.checks.items():
            with self.subTest(check=cid):
                self.assertEqual((c.family, c.mode), ("record", "offline"))
                self.assertTrue(c.title and c.what and c.against and c.inputs and c.fn)
                for rel in c.inputs:
                    self.assertFalse(Path(rel).is_absolute() or ".." in Path(rel).parts, rel)
                    self.assertTrue((ROOT / rel).exists(), f"{cid}: missing input {rel}")

    # --- the live web record ---
    def test_10_a_transfer_block_byte(self):
        def edit(root):
            path = root / WEB_RUN / "run/blocks/block-3.json"
            raw = bytearray(base64.b64decode(json.loads(path.read_text())))
            raw[100] ^= 1
            path.write_text(json.dumps(base64.b64encode(raw).decode()))
        self._altered(WEB, edit, "recomputed block hash")

    def test_11_a_recorded_receipt_fee(self):
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN / "run/facts.json",
                                                    lambda d: d["sends"][1]["receipt"]["fee"].update(fee_base=1)),
                      "receipt's fee")

    def test_12_the_page_wire_amount(self):
        def edit(root):
            path = root / WEB_RUN / "page/wires.jsonl"
            w = json.loads(path.read_text().splitlines()[0])
            raw = bytearray(base64.b64decode(w["wire"]))
            raw[raw.index((2_500_000_000).to_bytes(16, "little"))] ^= 1
            w["wire"] = base64.b64encode(raw).decode()
            path.write_text(json.dumps(w) + "\n")
        self._altered(WEB, edit, "wire")

    def test_13_the_explorer_count(self):
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN / "explorer/record.json",
                                                    lambda d: d.update(passed=14)), "15 of 15")

    def test_14_the_recipient_balance_read_back(self):
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN / "page/record.json",
                                                    lambda d: d["sequencer_after"].update(recipientBalance="0")),
                      "sequencer's own answers")

    def test_15_the_readme_count(self):
        self._altered(WEB, lambda root: _replace(root / WEB_RUN / "README.md", "**17 of 17**", "**16 of 17**"),
                      "17 of 17")

    def test_16_the_second_run_asks_for_dead_letters(self):
        self._altered(WEB, lambda root: (root / WEB_RUN_2 / "explorer/replay040.log").open("a").write(
            "RPC getCrossZoneDeadLetters [] (live)\n"), "dead letters")

    def test_17_the_second_run_lists_a_removed_program(self):
        def edit(data):
            check = next(c for c in data["checks"] if c["name"].startswith("registry:"))
            check["detail"] += ", wrapped token"
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN_2 / "explorer/record.json", edit), "registry check")

    # --- the round trip record ---
    def test_20_a_step_not_ok(self):
        self._altered(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "run/steps.tsv", "burn\tok", "burn\tFAILED"),
                      "steps.tsv")

    def test_21_the_holding_after_the_burn(self):
        self._altered(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "run/user/14-recover.txt", '"holdings":[]',
                                                       '"holdings":[{"account":0,"amount":"1","kind":"public"}]'),
                      "14-recover")

    def test_22_the_relayer_found_no_burn(self):
        self._altered(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "run/clients/relayer-lez.jsonl",
                                                       '"burns":1', '"burns":0'), "burn watch")

    def test_23_a_program_binary(self):
        self._altered(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "tools.sha256", "66466e83", "66466e84"),
                      "ferrata_lez_040")

    def test_24_a_recorded_bridge_seed(self):
        self._altered_secret(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "run/clients/chain-calls.jsonl",
                                                              '"bridge_seed":"(not recorded)"', '"bridge_seed": "0x0102"'),
                             "bridge seed", "0102")

    def test_25_the_claim_not_applied(self):
        def edit(root):
            claim = next(l for l in (root / RT_RUN / "run/user/08-claim.txt").read_text().splitlines() if "sent: " in l)
            h = claim.split("sent: ")[1][:64]
            path = root / RT_RUN / "run/lez/transactions.tsv"
            lines = [l.replace("\tfalse\t", "\ttrue\t") if h in l else l for l in path.read_text().splitlines()]
            path.write_text("\n".join(lines) + "\n")
        self._altered(ROUNDTRIP, edit, "not listed applied")

    def test_26_the_v040_notes(self):
        self._altered(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "V040.md", "4 of 4", "3 of 4"), "4 of 4")

    # --- the matrix records ---
    def test_30_a_cell_status(self):
        def edit(data):
            cell = next(c for c in data["results"] if c["status"] == "pass")
            cell["status"] = "skip"
        self._altered(MATRIX, lambda root: _edit_json(root / M1 / "matrix.json", edit), "count")

    def test_31_the_rc3_zone_answer(self):
        self._altered(MATRIX, lambda root: _replace(root / M1 / "logs/rc3-status.json", "-32601", "-32000"), "-32601")

    def test_32_a_refusing_cell_that_received_a_transaction(self):
        def edit(data):
            cell = next(c for c in data["results"] if c["status"] == "pass" and c["expected"] == "refuse")
            cell["received_methods"] = ["getSequencerStatus", "sendTransaction"]
        self._altered(MATRIX, lambda root: _edit_json(root / M2 / "matrix.json", edit), "received a transaction")

    def test_33_the_real_rc3_refusal(self):
        def edit(data):
            cell = next(c for c in data["results"]
                        if (c["client"], c["network"], c["build"]) == ("rust:ferrata:lez-version", "real-rc3", "v0.4.0"))
            cell["exit_code"] = 0
        self._altered(MATRIX, lambda root: _edit_json(root / M1 / "matrix.json", edit), "real rc3")

    def test_34_a_relayer_cell(self):
        def edit(data):
            cell = next(c for c in data["results"] if c["client"] == "rust:ferrata-relayer" and c["build"] == "v0.4.0"
                        and c["network"] == "rc3")
            cell["status"], cell["reason"] = "skip", "not reached"
        self._altered(MATRIX, lambda root: _edit_json(root / M2 / "matrix.json", edit), "relayer")

    # --- review round 2 (M4, M5) and round 1 (findings 3, 4): what the checks did not hold before ---
    def test_40_a_failed_check_removed_from_the_explorer_record(self):
        def edit(data):
            data["checks"] = [c for c in data["checks"] if not c["name"].startswith("home: LEZ's genesis")]
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN / "explorer/record.json", edit), "15 of 15")

    def test_41_a_failed_check_removed_from_both_page_records(self):
        def edit(data):
            data["checks"] = [c for c in data["checks"] if not c["name"].startswith("live: the recipient /1")]
            data["passed"] = data["total"] = 16
        self._altered(WEB, lambda root: [_edit_json(root / run / "page/record.json", edit) for run in (WEB_RUN, WEB_RUN_2)],
                      "17 of 17")

    def test_42_a_check_renamed_in_the_second_run(self):
        def edit(data):
            data["checks"][0]["name"] += " (and more)"
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN_2 / "page/record.json", edit), "v040-live-1's")

    def test_43_the_registry_lists_a_removed_program(self):
        def edit(data):
            check = next(c for c in data["checks"] if c["name"].startswith("registry:"))
            check["detail"] += ", bridge lock"
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN_2 / "explorer/record.json", edit), "registry check")

    def test_44_the_readme_fees(self):
        self._altered(WEB, lambda root: _replace(root / WEB_RUN / "README.md", "fees 4,968, 4,432", "fees 1,968, 1,432"),
                      "fees 4,968, 4,432")

    def test_45_the_readme_block(self):
        self._altered(WEB, lambda root: _replace(root / WEB_RUN / "README.md", "(block 7,", "(block 9,"), "(block 7,")

    def test_46_every_recorded_fee_emptied(self):
        def edit(data):
            for send in data["sends"]:
                send["receipt"]["fee"] = {}
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN / "run/facts.json", edit), "receipt")

    def test_47_a_fee_field_deleted(self):
        self._altered(WEB, lambda root: _edit_json(root / WEB_RUN_2 / "run/facts.json",
                                                    lambda d: d["sends"][0]["receipt"]["fee"].pop("gas_stor")),
                      "receipt")

    def test_50_a_bridge_seed_without_0x(self):
        self._altered_secret(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "run/clients/chain-calls.jsonl",
                                                              '"bridge_seed":"(not recorded)"', '"bridge_seed":"' + "ab" * 32 + '"'),
                             "bridge seed", "ab" * 32)

    def test_51_a_bridge_seed_as_an_array(self):
        self._altered_secret(ROUNDTRIP, lambda root: _replace(root / RT_RUN / "run/clients/chain-calls.jsonl",
                                                              '"bridge_seed":"(not recorded)"', '"bridge_seed":[171,205,239,171]'),
                             "bridge seed", "171, 205")

    def _scrub(self, data: bytes, path_prefix: str = "", seed_phrase: str | None = None):
        """cli/v040/roundtrip-clients.sh's scrub_bridge_seeds (with its placeholder line) run on `data`, with a seed file
        holding `seed_phrase` if given: the log's bytes after it, or None when it removed the log."""
        script = (ROOT / "cli/v040/roundtrip-clients.sh").read_text(encoding="utf-8")
        function = re.search(r"^SEED_LINE=.*?^scrub_bridge_seeds\(\) \{\n.*?^\}\n", script, re.M | re.S).group(0)
        with tempfile.TemporaryDirectory(prefix="scrub-", dir=SCRATCH) as temporary:
            path = Path(temporary) / "chain-calls.jsonl"
            path.write_bytes(data)
            args = [str(path)]
            if seed_phrase is not None:
                (Path(temporary) / "seed.txt").write_text(seed_phrase + "\n", encoding="utf-8")
                args.append(str(Path(temporary) / "seed.txt"))
            subprocess.run(["bash", "-c", path_prefix + function + 'scrub_bridge_seeds "$@"', "_", *args], check=True,
                           stderr=subprocess.DEVNULL)
            return path.read_bytes() if path.exists() else None

    PLACEHOLDER = "a line the seed scrub did not keep, not recorded"

    def test_52_the_recorders_scrub_leaves_no_seed_in_any_form(self):
        # Every bridge_seed value at any depth of a JSON line, however deep and however the key is spelt (escaped),
        # becomes the placeholder; a line that is not JSON is replaced whole, whatever it holds (reviews rounds 3 to 5:
        # a deep line failed open, a regex replaced only a prefix, an escaped key passed a literal check).
        secret = "ab" * 32
        deep = {"bridge_seed": "0x" + secret}
        for _ in range(5000):
            deep = [deep]
        lines = [json.dumps({"reply": {"bridge_seed": "0x" + secret}}), json.dumps({"reply": {"bridge_seed": secret}}),
                 json.dumps({"reply": {"bridge_seed": [171, 205, 239]}}), json.dumps({"a": [{"b": {"bridge_seed": secret}}]}),
                 json.dumps({"reply": {"bridge_seed": [[171], [205]]}}), json.dumps(deep),
                 '{"reply": {"bridge\\u005fseed": "0x' + secret + '"}}',
                 'not json: "bridge_seed" : "0x' + secret + '", more', 'not json: "bridge_seed" : [[171,205],[239,171]], more',
                 'not json: "bridge_seed" : ["abc]TOPSECRET"], more', 'not json: "bridge_seed" : "abc\\"TOPSECRET", more',
                 'not json: "bridge\\u005fseed" : "abc\\"TOPSECRET", more',
                 # A seed inside a string (a serialized reply in an error, at two levels of escaping), a top-level string,
                 # an array, another spelling: the line is not kept (review round 6).
                 json.dumps({"error": "request failed: " + json.dumps({"bridge_seed": "0x" + secret})}),
                 json.dumps({"e": json.dumps({"x": json.dumps({"bridge\\u005fseed": secret})})}),
                 json.dumps("bridge_seed=0x" + secret), json.dumps(["bridge_seed", "0x" + secret]),
                 json.dumps({"e": "BridgeSeed: " + secret}),
                 '{"kept": "a line without a seed"}', '{"reply": {"bridge_seed": "(not recorded)", "ok": true}}']
        out = self._scrub(("\n".join(lines) + "\n").encode()).decode()
        for leak in (secret, "171", "TOPSECRET"):
            self.assertNotIn(leak, out)
        self.assertEqual(out.count('"bridge_seed":"(not recorded)"'), 8, out[:400])
        self.assertEqual(out.count(self.PLACEHOLDER), 10)
        self.assertIn('{"kept":"a line without a seed"}', out)
        self.assertIn('{"reply":{"bridge_seed":"(not recorded)","ok":true}}', out)

    def test_53_the_recorders_scrub_on_a_line_that_is_not_utf8(self):
        secret = "cd" * 32
        data = ('{"r":{"bridge_seed":"0x' + secret + '"}}\n').encode() + b'\xff\xfe {"bridge_seed" : [205, 239]}\n'
        out = self._scrub(data)
        self.assertEqual(out, ('{"r":{"bridge_seed":"(not recorded)"}}\n{"note":"' + self.PLACEHOLDER + '"}\n').encode())

    def test_55_the_recorders_scrub_drops_a_seed_repeated_elsewhere(self):
        # A seed redacted from a bridge_seed field and repeated in another field, compared value by value: under another
        # key, in another case, with 0X, as base64 or base64url, as its bytes (inside a longer list, or nested), and a
        # short or non-hex seed copied as it was given; ordinary lines are kept, also one whose fields joined would
        # spell a seed (reviews rounds 6 and 7).
        secret = "ab" * 31 + "cd"
        raw = bytes.fromhex(secret)
        lines = [{"r": {"bridge_seed": "0x" + secret}}, {"x": secret.upper()}, {"y": "the seed 0X" + secret},
                 {"z": list(raw)}, {"q": [1, 2] + list(raw) + [3]}, {"b": base64.b64encode(raw).decode()},
                 {"u": base64.urlsafe_b64encode(raw).decode().rstrip("=")}, {"n": [[v] for v in raw]},
                 {"bridge_seed": "0102"}, {"copy": "0102"}, {"bridge_seed": "TOPSECRET"}, {"copy": ["TOPSECRET"]},
                 {"bridge_seed": "0123456789abcdef"}, {"x": "01234567", "y": "89abcdef"},
                 {"kept": [171, 171, 3], "tx": "ff" * 32}]
        out = self._scrub("".join(json.dumps(x) + "\n" for x in lines).encode()).decode()
        for leak in (secret, base64.b64encode(raw).decode()[:20], "TOPSECRET", '"0102"', "171,171,171,171"):
            self.assertNotIn(leak, out)
        self.assertEqual(out.count(self.PLACEHOLDER), 9, out)
        self.assertIn('{"x":"01234567","y":"89abcdef"}', out)
        self.assertIn('{"kept":[171,171,3],"tx":"' + "ff" * 32 + '"}', out)

    def test_56_the_recorders_scrub_drops_a_seed_as_a_key_inside_text_or_re_encoded_short(self):
        # Review of the eighth round: a seed copied as an object key; written inside a longer string as base64,
        # base64url or a byte list (nested or not); a short seed re-encoded (0X, a byte list, base64). Ordinary lines
        # are kept.
        secret = "ab" * 31 + "cd"
        raw = bytes.fromhex(secret)
        lines = [{"bridge_seed": secret}, {secret: "copy"}, {base64.b64encode(raw).decode(): 1},
                 {"copy": "the seed is " + base64.b64encode(raw).decode()},
                 {"copy": base64.urlsafe_b64encode(raw).decode().rstrip("=") + " in the reply"},
                 {"copy": str(list(raw))}, {"copy": str([[v] for v in raw])},
                 {"bridge_seed": "0x01020304"}, {"copy": "0X01020304"}, {"copy": [1, 2, 3, 4]}, {"b64": "AQIDBA=="},
                 {"kept": "ordinary", "x": "01234567", "y": "89abcdef"}, {"tx": "ff" * 32, "list": [1, 2, 3]}]
        out = self._scrub("".join(json.dumps(x) + "\n" for x in lines).encode()).decode()
        for leak in (secret, base64.b64encode(raw).decode()[:24], "171, 171, 171", "01020304", "AQIDBA"):
            self.assertNotIn(leak, out)
        self.assertEqual(out.count(self.PLACEHOLDER), 9, out)
        self.assertIn('{"kept":"ordinary","x":"01234567","y":"89abcdef"}', out)
        self.assertIn('{"tx":"' + "ff" * 32 + '","list":[1,2,3]}', out)

    def test_57_the_recorders_scrub_drops_a_short_seed_written_out_as_a_byte_list(self):
        # Review round 9: a short seed copied as a byte list written out in a string, as a whole value or as an object
        # key (flat or nested), passed: as_bytes read only real lists. Other written-out lists are kept.
        lines = [{"bridge_seed": "0x01020304"}, {"[1, 2, 3, 4]": "copied short seed as a byte-list object key"},
                 {"copy": "[1, 2, 3, 4]"}, {"copy": " [[1, 2], [3, 4]] "}, {"copy": "[1,2,3,4]"},
                 {"kept": "[1, 2, 3]"}, {"kept": "[1, 2, 3, 4, 5]"}, {"kept": "[4, 3, 2, 1]"}, {"kept": "[]"},
                 {"kept": "[1, 2, 300, 4]"}]
        out = self._scrub("".join(json.dumps(x) + "\n" for x in lines).encode()).decode().splitlines()
        self.assertEqual(out[0], '{"bridge_seed":"(not recorded)"}')
        self.assertEqual(out[1:5], ['{"note":"' + self.PLACEHOLDER + '"}'] * 4, out)
        self.assertEqual(out[5:], ['{"kept":"[1, 2, 3]"}', '{"kept":"[1, 2, 3, 4, 5]"}', '{"kept":"[4, 3, 2, 1]"}',
                                   '{"kept":"[]"}', '{"kept":"[1, 2, 300, 4]"}'], out)

    # The hook's published test phrase (scripts/ci/sequencer-roundtrip-hook.sh) and what cli/src/seed.rs derives.
    PHRASE = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about"

    @classmethod
    def _secrets(cls):
        import hashlib
        import hmac
        seed64 = hashlib.pbkdf2_hmac("sha512", cls.PHRASE.encode(), b"mnemonic", 2048, 64)
        bridge = hmac.new(seed64, b"ferrata/bridge-seed/v1", hashlib.sha256).digest()
        return seed64, bridge, hmac.new(bridge, b"ferrata/auth/v1", hashlib.sha256).digest()

    def test_58_the_recorders_scrub_knows_the_seed_files_secrets_and_their_spellings(self):
        # Review round 10: a seed is learnt only under the key bridge_seed, as a string or byte list, and several
        # spellings are not decoded. With the seed file seqnet-chain is given, its secrets are known before the log is
        # read; each spelling below is dropped though no line names it; ordinary lines are kept.
        seed64, bridge, k_auth = self._secrets()
        h = bridge.hex()
        pairs = [h[i:i + 2] for i in range(0, 64, 2)]
        forms = [{"method": "module.private", "params": {"key": "0x" + h}},
                 {"error": "derivation failed for [" + ", ".join(pairs) + "]"},
                 {"hex": ":".join(pairs)}, {"hex": " ".join(pairs).upper()},
                 {"list": pairs}, {"list": ["0x" + p for p in pairs]},
                 {str(i): b for i, b in enumerate(bridge)},
                 {"words": [int.from_bytes(bridge[i:i + 4], "little") for i in range(0, 32, 4)]},
                 {"b64": "prefix " + base64.b64encode(b"x" + bridge).decode() + " suffix"},
                 {"b32": base64.b32encode(bridge).decode()}, {"n": str(int.from_bytes(bridge, "big"))},
                 {"csv": ", ".join(str(b) for b in bridge)}, {"k": k_auth.hex()}, {"s": seed64.hex()},
                 {"note": "the words " + self.PHRASE}]
        kept = [{"tx": "ff" * 32, "block": 40, "list": [1, 2, 3]}, {"x": "01234567", "y": "89abcdef"},
                {"method": "module.info", "result": {"name": "ferrata", "version": "0.4.0"}}]
        out = self._scrub("".join(json.dumps(x) + "\n" for x in forms + kept).encode(), seed_phrase=self.PHRASE)
        lines = out.decode().splitlines()
        self.assertEqual(lines[:len(forms)], ['{"note":"' + self.PLACEHOLDER + '"}'] * len(forms), lines)
        self.assertEqual(lines[len(forms):], [json.dumps(x, separators=(",", ":")) for x in kept])
        # Learnt from the log too, under any spelling of the key, nested or not: then repeated elsewhere.
        s2 = "cd" * 32
        learnt = [{"bridgeSeed": "0x" + s2}, {"k": "0x" + s2}, {"r": {"BRIDGE-SEED": {"hex": "0x" + "ef" * 32}}},
                  {"copy": "ef" * 32}, {"bridge_seed": ["0x" + "12" * 32]}, {"copy": base64.b64encode(b"\x12" * 32).decode()}]
        out = self._scrub("".join(json.dumps(x) + "\n" for x in learnt).encode()).decode()
        for leak in ("cd" * 32, "ef" * 32, "12" * 32, base64.b64encode(b"\x12" * 32).decode()[:20]):
            self.assertNotIn(leak, out)

    def test_61_the_recorders_scrub_keeps_lines_when_a_bridge_seed_field_holds_no_seed(self):
        # Review round 10 (Low): a bridge_seed of true, 0x, null or "" was remembered, and every later line with that
        # value was dropped. Those lines are kept now; the field itself is still the placeholder.
        lines = [{"bridge_seed": True}, {"bridge_seed": "0x"}, {"bridge_seed": None}, {"bridge_seed": ""},
                 {"bridge_seed": 0}, {"bridge_seed": 32}, {"bridge_seed": "<redacted>"}, {"bridge_seed": "00"},
                 {"ok": True, "result": {"active": True}}, {"hex": "0x", "v": None, "s": ""},
                 {"lez_head": 0, "len": 32, "password": "<redacted>", "pad": "00"}]
        out = self._scrub("".join(json.dumps(x) + "\n" for x in lines).encode()).decode().splitlines()
        self.assertEqual(out[:8], ['{"bridge_seed":"(not recorded)"}'] * 8, out)
        self.assertEqual(out[8:], ['{"ok":true,"result":{"active":true}}', '{"hex":"0x","v":null,"s":""}',
                                   '{"lez_head":0,"len":32,"password":"<redacted>","pad":"00"}'], out)

    def test_62_the_v040_release_writes_its_journal_beside_the_input_as_rc3_does(self):
        # The owner's live v0.4.0 round trip (deploy/testnet/V040-LIVE-ROUNDTRIP.md, step 2.8): ferrata-bridge-release
        # needs FILE.json beside `ferrata release --input-out FILE.input`; only the rc3 patch wrote it. A LEZ v0.4.0 build
        # writes it now, in the same bytes (cli/src/flow.rs's unit test holds the helper to them), and the rc3 patch
        # still applies to the tree unchanged.
        flow = (ROOT / "cli/src/flow.rs").read_text(encoding="utf-8")
        patch = (ROOT / "deploy/testnet/cli-rc3/cli-rc3.patch").read_text(encoding="utf-8")
        body = re.search(r"^\+\s*let body = (serde_json::json!\(\{ \"kind\": \"release\", \"journal\": hex::encode\()&plan\.journal(\) \}\));$",
                         patch, re.M)
        self.assertTrue(body, "the rc3 patch's journal line")
        helper = re.search(r"(?ms)^pub\(crate\) fn write_release_meta\(input: &Path, journal: &\[u8\]\) -> Result<PathBuf> \{\n"
                           r"    let meta = input\.with_extension\(\"json\"\);\n    let body = (.*?);\n", flow)
        self.assertTrue(helper, "write_release_meta")
        self.assertEqual(helper.group(1), body.group(1) + "journal" + body.group(2))
        release = re.search(r"(?ms)^pub async fn release_burn<.*?^}\n", flow).group(0)
        # The helper sits above release_burn's own doc line and clippy allowance (review round 12: it was between them).
        self.assertIn("/// `ferrata release`.\n#[allow(clippy::too_many_arguments)]\npub async fn release_burn<", flow)
        self.assertRegex(release, r'#\[cfg\(feature = "lez-040"\)\]\n\s*\{\n\s*if let Some\(path\) = &o\.input_out \{\n'
                                  r'\s*let meta = write_release_meta\(path, &plan\.journal\)\?;')
        touched = re.findall(r"^\+\+\+ b/(\S+)$", patch, re.M)
        with tempfile.TemporaryDirectory(prefix="rc3-patch-", dir=SCRATCH) as temporary:
            for rel in touched:
                (Path(temporary) / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, Path(temporary) / rel)
            r = subprocess.run(["patch", "-p1", "--dry-run", "-i", str(ROOT / "deploy/testnet/cli-rc3/cli-rc3.patch")],
                               cwd=temporary, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("FAILED", r.stdout)

    def test_63_the_recorders_scrub_on_long_digit_runs_rust_hex_and_the_words_in_any_form(self):
        # Review round 11: a line with more than 4300 digits made int() raise and the whole log was removed; Rust's
        # {:x?} (one-digit bytes) and the words between other separators or in upper case were kept.
        seed64, bridge, k_auth = self._secrets()
        long_line = {"method": "module.tx", "data": "0x" + "00" * 2600, "n": "9" * 5000}
        rust = "[" + ", ".join(f"{b:x}" for b in k_auth) + "]"
        forms = [{"error": "derivation failed for " + rust}, {"m": self.PHRASE.split()},
                 {"m": "\n".join(self.PHRASE.split())}, {"m": self.PHRASE.upper()}, {"m": "-".join(self.PHRASE.split())}]
        out = self._scrub("".join(json.dumps(x) + "\n" for x in [long_line] + forms).encode(), seed_phrase=self.PHRASE)
        self.assertIsNotNone(out, "the log was removed")
        lines = out.decode().splitlines()
        self.assertEqual(lines[0], json.dumps(long_line, separators=(",", ":")))
        self.assertEqual(lines[1:], ['{"note":"' + self.PLACEHOLDER + '"}'] * len(forms), lines)

    def test_64_the_recorders_scrub_keeps_a_line_with_a_lone_surrogate(self):
        # Review round 12: {"x":"\ud800"} (valid JSON) failed the write and the whole log was removed; a raw 0x80 inside
        # a string was written back as is. Both are kept now, written with escapes, and the log stays UTF-8.
        data = b'{"x":"\\ud800"}\n{"y":"a\x80b"}\n{"z":1}\n'
        out = self._scrub(data)
        self.assertIsNotNone(out, "the log was removed")
        self.assertEqual(out.decode("utf-8").splitlines(), ['{"x":"\\ud800"}', '{"y":"a\\udc80b"}', '{"z":1}'])

    def test_65_a_lone_surrogate_hides_no_seed_and_a_line_separator_cuts_no_line(self):
        # Review round 13: escaping a line with a lone surrogate before the checks hid a seed split across fields with
        # non-ASCII separators; splitlines() cut a JSON line at a raw U+2028 inside a string.
        _, bridge, _ = self._secrets()
        dot = "\u00b7"
        leaking = {"x": "\ud800", "a": dot.join(str(b) for b in bridge[:16]), "b": dot.join(str(b) for b in bridge[16:])}
        lines = [json.dumps(leaking), json.dumps({"note": "a\u2028b", "n": 1}, ensure_ascii=False), '{"z":1}']
        out = self._scrub(("\n".join(lines) + "\n").encode("utf-8", "surrogatepass"), seed_phrase=self.PHRASE)
        self.assertIsNotNone(out, "the log was removed")
        got = out.decode("utf-8").split("\n")
        self.assertEqual(got, ['{"note":"' + self.PLACEHOLDER + '"}', '{"note":"a\u2028b","n":1}', '{"z":1}', ""], got)

    def test_59_the_recorders_scrub_removes_the_log_without_its_seed_file(self):
        script = (ROOT / "cli/v040/roundtrip-clients.sh").read_text(encoding="utf-8")
        function = re.search(r"^SEED_LINE=.*?^scrub_bridge_seeds\(\) \{\n.*?^\}\n", script, re.M | re.S).group(0)
        with tempfile.TemporaryDirectory(prefix="scrub-", dir=SCRATCH) as temporary:
            path = Path(temporary) / "chain-calls.jsonl"
            path.write_text('{"x":1}\n', encoding="utf-8")
            subprocess.run(["bash", "-c", function + 'scrub_bridge_seeds "$1" "$2"', "_", str(path),
                            str(Path(temporary) / "missing-seed.txt")], check=True, stderr=subprocess.DEVNULL)
            self.assertFalse(path.exists(), "the log is still there without the seed file")

    def test_60_the_raw_log_stays_out_of_the_record_until_scrubbed(self):
        # Review round 10: seqnet-chain wrote its log straight into the record, scrubbed only by the EXIT trap; a run cut
        # short left the seed there. It writes in the work directory; only the scrubbed log is moved into the record.
        script = (ROOT / "cli/v040/roundtrip-clients.sh").read_text(encoding="utf-8")
        self.assertRegex(script, r'(?m)^RAW="\$W/chain-calls\.raw\.jsonl"')
        self.assertIn('--log "$RAW"', script)
        self.assertNotIn('--log "$C/', script)
        self.assertRegex(script, r'scrub_bridge_seeds "\$RAW" "\$U/seed\.txt" \|\| rm -f "\$RAW"\n\s+\[ -f "\$RAW" \] && '
                                 r'mv -f "\$RAW" "\$C/chain-calls\.jsonl"')

    def test_54_the_recorders_scrub_removes_the_log_when_python_fails(self):
        # Without a working python3 nothing can say which lines are safe: the log is removed.
        stub = SCRATCH / "no-python"
        stub.mkdir(parents=True, exist_ok=True)
        (stub / "python3").write_text("#!/bin/sh\nexit 1\n")
        (stub / "python3").chmod(0o755)
        secret = "ef" * 32
        data = ('{"bridge\\u005fseed":"0x' + secret + '"}\n{"x":1}\n').encode()
        self.assertIsNone(self._scrub(data, f'PATH="{stub}:$PATH"\n'), "the log is still there")

    # --- the full round trip (deposit through release) ---
    def test_70_the_release_not_paid(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "run/steps.tsv", "release paid\tok", "release paid\tFAILED"),
                      "14 steps")

    def test_71_the_recipients_balance(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/facts.json",
                                                        lambda d: d["release"].update(recipientBalanceWei="998000000000000")),
                      "fresh address")

    def test_72_another_rule_b_guest_ran(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "run/checkpoint/exec.txt", "0x04a6ba29", "0x04a6ba28"),
                      "checkpoint_b_lez040")

    def test_73_the_rule_b_guests_binary(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "tools.sha256", "c6ce9c21", "c6ce9c22"), "checkpoint_b_lez040")

    def test_74_another_ci_zone_adapter(self):
        self._altered(RELEASE, lambda root: _replace(root / "cli/v040/ci-zone-040.sh", '--blocks "$W/crown/blocks.borsh"',
                                                      '--blocks "$exp/blocks.borsh"'), "ci_zone")

    def test_75_the_replay_not_refused(self):
        def edit(root):
            path = root / RT2 / "run/eth/replay.txt"
            path.write_text(path.read_text().replace("0xcad2ae02", "0x00000000"))
        self._altered(RELEASE, edit, "NullifierAlreadyUsed")

    def test_76_a_bridge_seed_in_the_full_run(self):
        self._altered_secret(RELEASE, lambda root: _replace(root / RT2 / "run/clients/chain-calls.jsonl",
                                                            '"bridge_seed":"(not recorded)"', '"bridge_seed":"' + "cd" * 32 + '"'),
                             "bridge seed", "cd" * 32)

    def test_78_a_relinked_chain(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/checkpoint/cp-ci-b.json",
                                                        lambda d: d.update(staleHashes=14, relinkedBlocks=35)), "relinked")

    def test_77_the_v040_notes(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "V040.md", "| release paid | the vault |", "| release paid | ? |"),
                      "release paid")

    # Review round 9 (M1): every statement of the checkpoint is held to the journal's words; one summary edited alone,
    # or all of them edited together, no longer passes.
    def test_79_the_checkpoints_new_state_alone(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/checkpoint/cp-ci-b.json",
                                                        lambda d: d.update(newState="0x" + "00" * 32)), "word 7")

    def test_80_the_facts_new_state_and_the_vaults(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/facts.json", lambda d: d["checkpoint"].update(
            newState="0x" + "11" * 32, vaultFinalState="0x" + "11" * 32)), "word 7")

    def test_81_a_journal_rewritten_with_its_summaries(self):
        def edit(root):
            forged = "11" * 32
            def cp(d):
                d.update(journal=d["journal"].replace(d["newState"].removeprefix("0x"), forged), newState="0x" + forged)
            _edit_json(root / RT2 / "run/checkpoint/cp-ci-b.json", cp)
            _edit_json(root / RT2 / "run/facts.json", lambda d: d["checkpoint"].update(newState="0x" + forged,
                                                                                         vaultFinalState="0x" + forged))
        self._altered(RELEASE, edit, "word 7")

    def test_82_another_tip_hash_in_the_chain(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "run/lez/export/chain.tsv", "bdd5c4c2fc65", "bdd5c4c2fc66"),
                      "word 14")

    def test_83_another_genesis_state(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/params.json",
                                                        lambda d: d.update(genesisState="0x" + "22" * 32)), "word 6")

    def test_84_another_vault(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/identity.json",
                                                        lambda d: d.update(vault="0x" + "33" * 20)), "word 2")

    def test_85_not_a_17_word_journal(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/checkpoint/cp-ci-b.json",
                                                        lambda d: d.update(journal=d["journal"][:-64])), "17-word")

    # Review round 9 (M2): the clients' own outputs, not only their exit statuses.
    def test_86_the_monitor_inactive(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/clients/monitor-state.json",
                                                        lambda d: d.update(active=False, applied=0)), "monitor-state.json")

    def test_87_the_monitor_one_update(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/clients/monitor-state.json",
                                                        lambda d: d.update(applied=1)), "2 updates")

    def test_88_a_module_reply_not_ok(self):
        def edit(root):
            path = root / RT2 / "run/clients/module-replies.jsonl"
            lines = path.read_text().splitlines()
            first = json.loads(lines[0])
            first["ok"] = False
            path.write_text("\n".join([json.dumps(first)] + lines[1:]) + "\n")
        self._altered(RELEASE, edit, "4 replies")

    def test_89_no_version_match(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "run/clients/lez-version.txt", "match: this ferrata",
                                                      "mismatch: this ferrata"), "no match")

    def test_90_the_relayer_finds_a_checkpoint_needed(self):
        def edit(root):
            path = root / RT2 / "run/clients/relayer-lez.jsonl"
            path.write_text(path.read_text() + json.dumps({"accepted": 0, "burns": 1, "event": "checkpoint-needed"}) + "\n")
        self._altered(RELEASE, edit, "nothing left to checkpoint")

    # Review round 10 (M4): the run's own secrets, derived from the hook's test phrase, in any file of either record.
    def _planted(self, cid, record, rel, text, form):
        def edit(root):
            path = root / record / rel
            path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix=cid + "-", dir=SCRATCH) as temporary:
            root = self._copy(cid, Path(temporary))
            edit(root)
            result = self._run(cid, root)
        self.assertEqual(result.status, "FAIL", f"{cid}: {rel} {form}")
        self.assertTrue(any(rel in line and form in line for line in result.lines), result.lines)
        secrets = [v.hex() if isinstance(v, bytes) else v for v in self._secrets()]
        self.assertFalse(any(x in line for x in secrets for line in result.lines), "the diagnostic repeats a secret")

    def test_91_the_bridge_seed_in_the_chain_services_log(self):
        _, bridge, _ = self._secrets()
        self._planted(RELEASE, RT2, "run/clients/seqnet-chain.log", "derived 0x" + bridge.hex() + "\n", "as hex")

    def test_92_kauth_as_base64_in_the_modules_replies(self):
        _, _, k_auth = self._secrets()
        self._planted(RELEASE, RT2, "run/clients/module-replies.jsonl",
                      json.dumps({"k": base64.b64encode(k_auth).decode()}) + "\n", "as base64")

    def test_93_the_bip39_seed_as_bytes_in_after_log(self):
        seed64, _, _ = self._secrets()
        self._planted(RELEASE, RT2, "run/after.log", " ".join(str(b) for b in seed64) + "\n", "as decimal bytes")

    def test_94_the_words_in_the_first_records_hook_log(self):
        self._planted(ROUNDTRIP, "e2e/runs/v040-roundtrip-1", "zone/logs/hook.log", "phrase: " + self.PHRASE + "\n",
                      "as its words")

    def test_95_hex_with_separators_in_the_first_record(self):
        _, bridge, _ = self._secrets()
        self._planted(ROUNDTRIP, "e2e/runs/v040-roundtrip-1", "run/clients/seqnet-chain.log",
                      ":".join(f"{b:02X}" for b in bridge) + "\n", "as hex")

    def test_102_more_forms_of_the_secrets_in_a_record(self):
        # Review round 11: base32, base64 at an offset, one number, 32-bit words, Rust's one-digit hex, the words as a
        # list, a gzip file's content and the raw bytes in a binary file passed the checks.
        import gzip
        seed64, bridge, k_auth = self._secrets()
        rust = "[" + ", ".join(f"{b:x}" for b in k_auth) + "]"
        texts = [(base64.b32encode(bridge).decode(), "as base32"), ("x" + base64.b64encode(b"\x00" + bridge).decode()[1:], "as base64"),
                 (str(int.from_bytes(bridge, "big")), "as one number"),
                 (json.dumps([int.from_bytes(bridge[i:i + 4], "little") for i in range(0, 32, 4)]), "as 32-bit words"),
                 (rust, "as hex"), (json.dumps(self.PHRASE.split()), "as its words"),
                 ('{"m": "' + "\\u0020".join(self.PHRASE.split()) + '"}', "as its words")]
        for text, form in texts:
            with self.subTest(form=form):
                self._planted(RELEASE, RT2, "run/clients/seqnet-chain.log", text + "\n", form)
        for name, data, form in (("extra.log.gz", gzip.compress(k_auth.hex().encode()), "(its gzip content)"),
                                 ("extra.bin", b"\x00\x01" + k_auth + b"\xff", "as raw bytes")):
            with self.subTest(form=form), tempfile.TemporaryDirectory(prefix="release-", dir=SCRATCH) as temporary:
                root = self._copy(RELEASE, Path(temporary))
                (root / RT2 / "run/clients" / name).write_bytes(data)
                result = self._run(RELEASE, root)
                self.assertEqual(result.status, "FAIL")
                self.assertTrue(any(name in line and form in line for line in result.lines), result.lines)

    def test_104_the_users_own_outputs_and_the_relayers_release(self):
        # Review round 11: the release check read the user's results from facts.json alone.
        def recover_zero(root):
            path = root / RT2 / "run/user/09-recover.txt"
            path.write_text(path.read_text().replace('"amount":"1000000000000000"', '"amount":"0"'))

        def claim_reverted(root):
            claim = re.search(r"sent: ([0-9a-f]{64})", (root / RT2 / "run/user/08-claim.txt").read_text()).group(1)
            path = root / RT2 / "run/lez/transactions.tsv"
            lines = path.read_text().splitlines()
            head = lines[0].split("\t")
            i = head.index("reverted")
            out = [lines[0]] + ["\t".join(c[:i] + ["true"] + c[i + 1:]) if claim in l else l
                                for l, c in ((l, l.split("\t")) for l in lines[1:])]
            path.write_text("\n".join(out) + "\n")

        for edit, says in ((recover_zero, "09-recover.txt"), (claim_reverted, "transactions.tsv"),
                           (lambda root: _replace(root / RT2 / "run/user/08-claim.txt", "sent: ", "not sent: x"), "08-claim.txt"),
                           (lambda root: _replace(root / RT2 / "run/eth/relayer.jsonl", '"relayFee":"2000000000000"',
                                                  '"relayFee":"3000000000000"'), "relayer.jsonl"),
                           (lambda root: _replace(root / RT2 / "run/user/01-keys.txt", "0x2e0b7663cf8942fd",
                                                  "0x2e0b7663cf8942fe"), "kView's fingerprint")):
            with self.subTest(says=says):
                self._altered(RELEASE, edit, says)
        self._altered(ROUNDTRIP, lambda root: _replace(root / "e2e/runs/v040-roundtrip-1/run/user/01-keys.txt",
                                                         "0x2837b820ce651723", "0x2837b820ce651724"), "kAuth's fingerprint")

    def test_105_the_monitors_instance_and_the_key_sets_size(self):
        # Review round 11, Low: the monitor's instance id and the journal's n and t were held only to themselves.
        for edit, says in ((lambda root: _edit_json(root / RT2 / "run/clients/monitor-state.json",
                                                    lambda d: d.update(id="0x" + "66" * 32)), "session"),
                           (lambda root: _edit_json(root / RT2 / "run/checkpoint/cp-ci-b.json",
                                                    lambda d: d.update(attestors=2)), "words 15-16")):
            with self.subTest(says=says):
                self._altered(RELEASE, edit, says)
        self._altered(ROUNDTRIP, lambda root: _edit_json(root / "e2e/runs/v040-roundtrip-1/run/clients/monitor-state.json",
                                                          lambda d: d.update(id="0x" + "66" * 32)), "session")

    def test_103_a_long_digit_run_in_a_record_is_not_a_failure(self):
        # Review round 11: int() on more than 4300 digits raised and failed a clean record.
        with tempfile.TemporaryDirectory(prefix="release-", dir=SCRATCH) as temporary:
            root = self._copy(RELEASE, Path(temporary))
            (root / RT2 / "run/clients/extra.log").write_text("data 0x" + "00" * 2600 + " " + "9" * 5000 + "\n")
            result = self._run(RELEASE, root)
        self.assertEqual(result.status, "PASS", result.lines)

    # Review round 10 (M2, M3): what the checkpoint record and V040.md say, each held to the record.
    def test_96_the_relink_counts_missing(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/checkpoint/cp-ci-b.json",
                                                        lambda d: (d.pop("staleHashes"), d.pop("relinkedBlocks"))), "relinked")

    def test_97_another_guest_named(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/checkpoint/cp-ci-b.json",
                                                        lambda d: d.update(guest="checkpoint_b_31")), "checkpoint_b_lez040's checkpoint")

    def test_98_the_vault_pins_another_guest(self):
        self._altered(RELEASE, lambda root: _edit_json(root / RT2 / "run/params.json",
                                                        lambda d: d.update(checkpointImageIdB="0x" + "44" * 32)), "pin")

    def test_99_the_guest_ran_on_another_input(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "run/checkpoint/exec.txt", '"input_bytes":1342651',
                                                      '"input_bytes":1342650'), "another input")

    def test_100_the_sequencers_log_another_tip(self):
        self._altered(RELEASE, lambda root: _replace(root / RT2 / "zone/logs/sequencer.log",
                                                      "block_id=41 pin=bdd5c4c2", "block_id=41 pin=bdd5c4c3"), "word 14")

    def test_101_v040_figures(self):
        for old, new, says in (("the sequencer's 40 blocks from genesis", "the sequencer's 41 blocks from genesis", "40 blocks"),
                               ("(9,519,690 user cycles)", "(1 user cycles)", "user cycles"),
                               ("0.000997 ETH to the fresh address", "0.000998 ETH to the fresh address", "fresh address"),
                               ("refused: `ALREADY_CLAIMED`", "refused: `NOT_FOUND`", "ALREADY_CLAIMED"),
                               ("(none relinked)", "(all relinked)", "none relinked"),
                               ("Sepolia block 12,231,534 forked", "Sepolia block 12,231,535 forked", "12,231,534"),
                               ("`crown-driver` `d43837a8…`", "`crown-driver` `d43837a9…`", "hashes"),
                               ("(`da559d86…`)", "(`da559d87…`)", "adapter")):
            with self.subTest(says=says):
                self._altered(RELEASE, lambda root, o=old, n=new: _replace(root / RT2 / "V040.md", o, n), says)

    def _cell(self, run, match, edit):
        def change(data):
            edit(next(c for c in data["results"] if match(c)))
        return lambda root: _edit_json(root / run / "matrix.json", change)

    def test_60_a_refusing_cell_received_submit_system_approval(self):
        self._altered(MATRIX, self._cell(M2, lambda c: (c["client"], c["network"]) == ("rust:seqnet-txs", "gateway-rc3")
                                         and c["status"] == "pass",
                                         lambda c: c.update(received_methods=["getSequencerStatus", "submitSystemApproval"])),
                      "received a transaction")

    def test_61_a_refusing_cell_read_further(self):
        self._altered(MATRIX, self._cell(M2, lambda c: (c["client"], c["network"]) == ("rust:seqnet-fund", "rc3")
                                         and c["status"] == "pass",
                                         lambda c: c.update(received_methods=["getSequencerStatus", "getAccountsNonces",
                                                                              "getAccountBalance"])),
                      "more than the version probe")

    def test_62_a_relayer_refusal_turned_into_acceptance(self):
        def edit(c):
            c.update(exit_code=0, observed={"version": "accepted"}, output="match accepted; command continued")
        self._altered(MATRIX, self._cell(M2, lambda c: (c["client"], c["network"], c["build"]) ==
                                         ("rust:ferrata-relayer", "rc3", "v0.4.0"), edit), "refuse not shown")

    def test_63_a_lez_read_cell_without_the_version_probe(self):
        self._altered(MATRIX, self._cell(M1, lambda c: (c["client"], c["network"]) == ("py:lez-read", "v040"),
                                         lambda c: c.update(received_methods=["getLastBlockId"])),
                      "version probe was not the first request")


if __name__ == "__main__":
    unittest.main(verbosity=2)
