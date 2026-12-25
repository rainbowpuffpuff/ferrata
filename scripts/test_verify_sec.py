#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_sec, checks_risc0_320 and checks_key_changes (offline, standard library only).

Each check runs on the repository, then on minimal copies holding only the files it reads (under $RUNNER_TEMP or
.scratch/, never /tmp), each with one alteration that must make it fail for the reason the alteration targets:
a verifying-key coordinate, a control id or a selector of groth16.py, the risc0-ethereum pin, one constant of the
installed risc0-ethereum sources, an Ethereum-side lockfile on the old zkVM, LEZ moved to 3.1 with R.8's row unchanged,
and R.8's row no longer naming what LEZ locks. For RISC Zero 3.2.0's record: a journal, a seal and a replay's field; for its
live check, a stand-in for the two networks: a verifier that takes a changed proof, other code, a stopped verifier.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_key_changes as keys, checks_risc0_320 as r320, checks_sec  # noqa: E402 - registers these modules' checks
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = Path(os.environ.get("RUNNER_TEMP") or ROOT / ".scratch") / "verify-sec-tests"
SELECTORS, SPLIT = "r8-risc0-selectors", "r8-phase-split"
G16 = "scripts/verifylib/groth16.py"
SRC = checks_sec.RISC0_SRC


def _replace(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) < count:
        raise AssertionError(f"tamper target {path}: {old!r} found {text.count(old)} times, wanted {count}")
    path.write_text(text.replace(old, new, count), encoding="utf-8")


class SecChecks(unittest.TestCase):
    maxDiff = 4000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def _run(self, cid: str, root: Path):
        return run_check(REGISTRY[cid], Ctx(root=root, cache=root / ".scratch" / "cache"))

    def _copy(self, cid: str, dest: Path, extra=()) -> Path:
        for rel in sorted(set(REGISTRY[cid].inputs) | set(extra)):
            src, dst = ROOT / rel, dest / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
        return dest

    def _fails(self, cid: str, mutate, contains: str, extra=()):
        with tempfile.TemporaryDirectory(prefix=cid + "-", dir=SCRATCH) as td:
            root = self._copy(cid, Path(td), extra)
            ok = self._run(cid, root)
            self.assertEqual(ok.status, "PASS", f"{cid} on the unaltered copy:\n" + "\n".join(ok.lines))
            mutate(root)
            r = self._run(cid, root)
            self.assertEqual(r.status, "FAIL", f"{cid} should fail:\n" + "\n".join(r.lines))
            self.assertTrue(any(contains in ln for ln in r.lines), f"{cid}: no line names {contains!r}:\n" +
                            "\n".join(r.lines))

    # ---- the repository ---------------------------------------------------------------------------------------------

    def test_both_pass_on_the_repository(self):
        for cid in (SELECTORS, SPLIT):
            with self.subTest(check=cid):
                r = self._run(cid, ROOT)
                self.assertEqual(r.status, "PASS", "\n".join(r.lines))

    def test_the_derivation_is_risc0s(self):
        """Both releases' selectors come out of one derivation; a single bit of any input moves the selector."""
        from verifylib import groth16
        p = groth16.PARAMS["3.1.0"]
        self.assertEqual(checks_sec.selector(p), "e71e6620")
        self.assertEqual(checks_sec.selector(groth16.PARAMS["3.0.0"]), "73c457ba")
        for name, alter in (("control root", lambda q: q.update(control_root="00" + p["control_root"][2:])),
                            ("BN254 control id", lambda q: q.update(bn254_control_id=p["bn254_control_id"][:-2] + "00")),
                            ("alpha", lambda q: q.update(alpha=(p["alpha"][0] ^ 1, p["alpha"][1]))),
                            ("an IC point", lambda q: q.update(ic=p["ic"][:5] + [(p["ic"][5][0], p["ic"][5][1] ^ 1)])),
                            ("beta's x halves swapped", lambda q: q.update(beta=(p["beta"][0][::-1], p["beta"][1])))):
            with self.subTest(altered=name):
                q = dict(p)
                alter(q)
                self.assertNotEqual(checks_sec.selector(q), "e71e6620")

    # ---- r8-risc0-selectors ------------------------------------------------------------------------------------------

    def test_a_verifying_key_coordinate(self):
        # delta's first G2 x coordinate of 3.1.0, one digit changed: the selector no longer comes out
        self._fails(SELECTORS, lambda r: _replace(r / G16, "15776672394616990683767400715354533957990327248900631669473166016258279232588",
                                                  "15776672394616990683767400715354533957990327248900631669473166016258279232589"),
                    "3.1.0: the parameters in groth16.py give selector")

    def test_a_control_root(self):
        self._fails(SELECTORS, lambda r: _replace(r / G16, '"a54dc85ac99f851c', '"a54dc85ac99f851d'),
                    "3.0.0: the parameters in groth16.py give selector")

    def test_a_recorded_selector(self):
        self._fails(SELECTORS, lambda r: _replace(r / G16, '"selector": "e71e6620"', '"selector": "e71e6621"'),
                    "3.1.0: groth16.py records selector e71e6621")

    def test_the_library_pin(self):
        self._fails(SELECTORS, lambda r: _replace(r / checks_sec.LOCK, "risc0/risc0-ethereum@v3.1.0",
                                                  "risc0/risc0-ethereum@v3.0.0"),
                    "no risc0-ethereum@v3.1.0 pin")

    @unittest.skipUnless((ROOT / SRC / "Groth16Verifier.sol").exists(), "vault/lib not installed")
    def test_one_constant_of_the_installed_sources(self):
        extra = (f"{SRC}/Groth16Verifier.sol", f"{SRC}/ControlID.sol")
        self._fails(SELECTORS, lambda r: _replace(r / SRC / "Groth16Verifier.sol", "uint256 constant IC3y = ",
                                                  "uint256 constant IC3y = 1"),
                    "1 constants differ from groth16.py's 3.1.0 (IC3y)", extra=extra)

    # ---- r8-phase-split ----------------------------------------------------------------------------------------------

    def test_an_ethereum_side_prover_on_the_old_zkvm(self):
        def mutate(r):
            _replace(r / "gpu-prover/prover/Cargo.lock", 'name = "risc0-zkvm"\nversion = "3.2.0"',
                     'name = "risc0-zkvm"\nversion = "3.0.5"')
        self._fails(SPLIT, mutate, "gpu-prover/prover/Cargo.lock: risc0-zkvm 3.0.5; the Ethereum side's hosts want risc0-zkvm 3.2.0")

    def test_a_host_back_on_the_forgeable_zkvm(self):
        """GHSA-2hwm-f3w3-mqh4: a host on 3.1.0 makes proofs the 3.2.0 verifier refuses, and may be fooled itself."""
        self._fails(SPLIT, lambda r: _replace(r / "bridge/Cargo.lock", 'name = "risc0-zkvm"\nversion = "3.2.0"',
                                              'name = "risc0-zkvm"\nversion = "3.1.0"'),
                    "bridge/Cargo.lock: risc0-zkvm 3.1.0; the Ethereum side's hosts want risc0-zkvm 3.2.0")

    def test_a_guest_moved_off_its_image_id(self):
        self._fails(SPLIT, lambda r: _replace(r / "bridge/guests/Cargo.lock", 'name = "risc0-zkvm"\nversion = "3.1.0"',
                                              'name = "risc0-zkvm"\nversion = "3.2.0"'),
                    "bridge/guests/Cargo.lock: risc0-zkvm 3.2.0; the Ethereum side's guests want risc0-zkvm 3.1.0")

    def test_lez_moved_but_the_row_did_not(self):
        def mutate(r):
            for rel in checks_sec.PHASE2:
                _replace(r / rel, 'name = "risc0-zkvm"\nversion = "3.0.5"', 'name = "risc0-zkvm"\nversion = "3.1.0"')
        self._fails(SPLIT, mutate, "but R.8's row says LEZ verifies private transactions with 3.0.5: the row is stale")

    def _move_lez(self, r, to="3.1.0"):
        for rel in checks_sec.PHASE2:
            _replace(r / rel, 'name = "risc0-zkvm"\nversion = "3.0.5"', f'name = "risc0-zkvm"\nversion = "{to}"')

    def _row(self, r, old, new):
        text = (r / checks_sec.STATUS).read_text()
        row = text.find("| R.8 |", text.find("## RFP-022:"))
        end = text.find("\n", row)
        line = text[row:end]
        self.assertIn(old, line)
        (r / checks_sec.STATUS).write_text(text[:row] + line.replace(old, new) + text[end:])

    def test_lez_moved_and_the_row_names_another_old_version(self):
        """Review round 2: the row names a 3.0.x other than 3.0.5 after LEZ moved; it passed before."""
        def mutate(r):
            self._move_lez(r)
            self._row(r, "risc0-zkvm 3.0.5", "risc0-zkvm 3.0.4")
        self._fails(SPLIT, mutate, "but R.8's row says LEZ verifies private transactions with 3.0.4: the row is stale")

    def test_lez_moved_and_the_row_names_neither(self):
        def mutate(r):
            self._move_lez(r)
            self._row(r, "risc0-zkvm 3.0.5", "risc0-zkvm 4.0.0")
        self._fails(SPLIT, mutate, "but R.8's row says LEZ verifies private transactions with 4.0.0: the row is stale")

    def test_the_row_drops_phase_2_while_lez_is_on_3_0(self):
        self._fails(SPLIT, lambda r: self._row(r, "phase 2", "phase two"),
                    "R.8's row does not say that LEZ is on risc0-zkvm 3.0.5 until phase 2")

    def test_the_row_says_phase_2_is_complete_while_lez_is_on_3_0(self):
        """Final review round: 'phase 2' elsewhere in the row passed; the LEZ sentence itself must say until phase 2."""
        self._fails(SPLIT, lambda r: self._row(r, "until phase 2 moves that default to LEZ v0.4.x",
                                               "forever; phase 2 is complete"),
                    "R.8's row does not say that LEZ is on risc0-zkvm 3.0.5 until phase 2")

    def test_lez_moved_and_the_row_follows_passes(self):
        """The row rewritten for LEZ on 3.1 (phase 2 done, no 3.0.x named) passes."""
        with tempfile.TemporaryDirectory(prefix="split-follows-", dir=SCRATCH) as td:
            root = self._copy(SPLIT, Path(td))
            self._move_lez(root)
            text = (root / checks_sec.STATUS).read_text()
            row = text.find("| R.8 |", text.find("## RFP-022:"))
            end = text.find("\n", row)
            line = text[row:end].replace("risc0-zkvm 3.0.5", "risc0-zkvm 3.1.0").replace("phase 2", "the LEZ tag")
            (root / checks_sec.STATUS).write_text(text[:row] + line + text[end:])
            r = self._run(SPLIT, root)
            self.assertEqual(r.status, "PASS", "\n".join(r.lines))

    def test_one_lez_linked_workspace_moved_alone(self):
        self._fails(SPLIT, lambda r: _replace(r / "cli/Cargo.lock", 'name = "risc0-zkvm"\nversion = "3.0.5"',
                                              'name = "risc0-zkvm"\nversion = "3.1.0"'),
                    "the LEZ-linked lockfiles disagree")

    def test_the_row_no_longer_says_what_lez_locks(self):
        def mutate(r):
            text = (r / checks_sec.STATUS).read_text()
            start = text.find("## RFP-022:")
            row = text.find("| R.8 |", start)
            end = text.find("\n", row)
            line = text[row:end]
            self.assertIn("risc0-zkvm 3.0.5", line)
            (r / checks_sec.STATUS).write_text(text[:row] + line.replace("risc0-zkvm 3.0.5", "risc0-zkvm 3.0.x") +
                                               text[end:])
        self._fails(SPLIT, mutate, "R.8's row does not say which risc0-zkvm LEZ verifies private transactions with")


class Risc0320Checks(unittest.TestCase):
    """risc0-3.2-record and risc0-3.2-live (EVIDENCE row 340)."""
    maxDiff = 4000
    setUpClass, _run, _copy = SecChecks.setUpClass, SecChecks._run, SecChecks._copy
    RECORD, LIVE = "risc0-3.2-record", "risc0-3.2-live"

    def test_record_and_its_tampers(self):
        with tempfile.TemporaryDirectory(prefix="risc0-3.2-", dir=SCRATCH) as td:
            root = self._copy(self.RECORD, Path(td))
            r = self._run(self.RECORD, root)
            self.assertEqual(r.status, "PASS", "\n".join(r.lines))
            run = root / r320.RUN

            def fails(path, text, contains):
                before = path.read_text()
                self.assertNotEqual(before, text)
                path.write_text(text)
                try:
                    got = self._run(self.RECORD, root)
                finally:
                    path.write_text(before)
                self.assertEqual(got.status, "FAIL", "\n".join(got.lines))
                self.assertTrue(any(contains in ln for ln in got.lines), f"no line names {contains!r}:\n" + "\n".join(got.lines))

            j = run / "proofs/release/b1.journal.hex"
            text = j.read_text()
            fails(j, text.replace(text.strip()[-2:], "00" if text.strip()[-2:] != "00" else "01"), "release-b1: not the image id and journal")
            rep = run / "replay.json"
            for name, key, value, want in (("candidate", "logs_equal_but_for_the_beacon_nonce", False, "candidate, replay: the vault's events"),
                                           ("finalize", "logs_equal_the_real_ones", False, "finalize, replay: the vault's events"),
                                           ("release-b1", "sent_seal_with_3_2_0", "accepted", "release-b1, replay: the 3.1.0 seal refused"),
                                           ("release-b2", "tx", "0x" + "00" * 32, "release-b2, replay: the transaction")):
                with self.subTest(replay=name, field=key):
                    rows = json.loads(rep.read_text())
                    next(x for x in rows if x["name"] == name)[key] = value
                    fails(rep, json.dumps(rows), want)
            seal = run / "proofs/cand/seal.hex"
            text = seal.read_text().strip()
            fails(seal, text[:-1] + ("0" if text[-1] != "0" else "1"), "candidate: the 3.2.0 seal does not verify")

    def test_lez_zone_and_its_tampers(self):
        """risc0-3.2-lez-zone (EVIDENCE row 350)."""
        cid = "risc0-3.2-lez-zone"
        with tempfile.TemporaryDirectory(prefix="risc0-3.2-lez-", dir=SCRATCH) as td:
            root = self._copy(cid, Path(td))
            r = self._run(cid, root)
            self.assertEqual(r.status, "PASS", "\n".join(r.lines))
            run = root / r320.LEZ_RUN

            def facts(**kw):
                return lambda t: json.dumps({**json.loads(t), **kw})
            old_wallet = json.loads((ROOT / r320.LEZ_BEFORE / "facts.json").read_text())["sha256_wallet"]
            for name, alter, contains in (
                    (r320.LEZ_PATCH, lambda t: t + "--- a/lee/x.rs\n+++ b/lee/x.rs\n-a\n+b\n", "Cargo.toml and Cargo.lock only"),
                    (r320.LEZ_PATCH, lambda t: t.replace("features = ['std'] }\n-", "features = ['std', 'x'] }\n-", 1), "Cargo.toml moves"),
                    (r320.LEZ_PATCH, lambda t: t.replace(' name = "rzup"', ' name = "tokio"'), "Cargo.lock moves RISC Zero packages only"),
                    ("logs/private-3.1.0.log", lambda t: t.replace("Invalid privacy", "Valid privacy"), "refused as an invalid proof"),
                    ("facts.json", facts(old_wallet_tx="00" * 32), "refused as an invalid proof"),
                    ("facts.json", facts(sha256_wallet=old_wallet), "a patched sequencer and a patched wallet"),
                    ("facts.json", facts(private_receipt={"success": False, "fee": {}}), "the 3.2.0 transfer accepted"),
                    ("facts.json", facts(private_tx="00" * 32), "the 3.2.0 transfer accepted"),
                    ("run.log", lambda t: t.replace("blocks 4 -> 7", "blocks 4 -> 4"), "the chain went on"),
                    ("control-3.1.0-on-v0.4.1.log", lambda t: t.replace('"success":true', '"success":false'), "the control accepted"),
                    ("README.md", lambda t: t.replace("and 12 packages", "and 13 packages"), "count of packages")):
                with self.subTest(file=name, contains=contains):
                    before = (run / name).read_text()
                    self.assertNotEqual(before, alter(before))
                    (run / name).write_text(alter(before))
                    got = self._run(cid, root)
                    (run / name).write_text(before)
                    self.assertEqual(got.status, "FAIL", "\n".join(got.lines))
                    self.assertTrue(any(contains in ln for ln in got.lines), f"no line names {contains!r}:\n" + "\n".join(got.lines))

    def test_bridge_and_its_tampers(self):
        """risc0-3.2-bridge (EVIDENCE row 351)."""
        cid = "risc0-3.2-bridge"
        with tempfile.TemporaryDirectory(prefix="risc0-3.2-bridge-", dir=SCRATCH) as td:
            root = self._copy(cid, Path(td))
            r = self._run(cid, root)
            self.assertEqual(r.status, "PASS", "\n".join(r.lines))
            run = root / r320.BRIDGE_RUN

            def nibble(t):
                return t.strip()[:-1] + ("0" if t.strip()[-1] != "0" else "1")

            def without_replay(t):
                d = json.loads(t)
                d["replaysRefused"].pop()
                return json.dumps(d)
            for name, alter, contains in (
                    ("deploy.json", lambda t: t.replace(r320.VERIFIER, "0x" + "11" * 20), "RISC Zero's own 3.2.0"),
                    ("bundle.txt", lambda t: t.replace("> 5cbe8546", "> 5cbe8547"), "with the same patch"),
                    ("bundle.txt", lambda t: re.sub(r"\n> [0-9a-f]{64}  \./bin/wallet", "", t), "nothing else"),
                    ("bundle.txt", lambda t: t.replace("c95197e0", "c95197e1"), "the bundle that bundle.txt names"),
                    ("checkpoint/receipts/prove.json", lambda t: t.replace('"3.2.0"', '"3.1.0"'), "made by risc0-zkvm 3.2.0"),
                    ("logs/zone-bridge.log", lambda t: t.replace("ferrata_bridge.bin sha256 7", "ferrata_bridge.bin sha256 8"), "ferrata_bridge: the program"),
                    ("vault-checks.json", without_replay, "refused the second time"),
                    ("replay/replay.log", lambda t: t.replace("Error: block 64,", "Error: block 65,"), "zone-bridge-v041 on a node with 3.2.0"),
                    ("replay/replay.log", lambda t: t.replace("; 173 blocks applied", "; 172 blocks applied"), "173 blocks applied"),
                    ("replay/replay.log", lambda t: t[:t.rindex("== chain ")], "four replays"),
                    ("checkpoint/receipts/seal.hex", nibble, "seal"),
                    ("releases/receipts/release-public-0/seal.hex", nibble, "seal")):
                with self.subTest(file=name, contains=contains):
                    before = (run / name).read_text()
                    self.assertNotEqual(before, alter(before))
                    (run / name).write_text(alter(before))
                    got = self._run(cid, root)
                    (run / name).write_text(before)
                    self.assertEqual(got.status, "FAIL", "\n".join(got.lines))
                    self.assertTrue(any(contains in ln for ln in got.lines), f"no line names {contains!r}:\n" + "\n".join(got.lines))

    def test_key_changes_and_their_tampers(self):
        """testnet041-key-changes (EVIDENCE row 352)."""
        cid = "testnet041-key-changes"

        def tx(**kw):        # one field of the configuration operation changed
            def alter(t):
                d = json.loads(t)
                d["mantle_tx"]["ops"][0]["payload"].update(kw)
                return json.dumps(d)
            return alter

        def signatures(change):
            def alter(t):
                d = json.loads(t)
                change(d["ops_proofs"][0]["ChannelMultiSigProof"]["signatures"])
                return json.dumps(d)
            return alter

        def meta(**kw):
            return lambda t: json.dumps({**json.loads(t), **kw})
        first, second = f"{keys.CHANGES}/5389358-e1eac192c40c75f8.json", f"{keys.CHANGES}/5420080-13bbf762b82ecee3.json"
        with tempfile.TemporaryDirectory(prefix="key-changes-", dir=SCRATCH) as td:
            root = self._copy(cid, Path(td))
            r = self._run(cid, root)
            self.assertEqual(r.status, "PASS", "\n".join(r.lines))
            genesis = json.loads((ROOT / keys.INPUTS).read_text())
            genesis["channel"]["keys"].reverse()
            for rel, alter, contains in (
                    (first, tx(configuration_threshold=1), "its operations hash to"),
                    (second, tx(parent="00" * 32), "names the configuration 00000000"),
                    (first, signatures(lambda x: x.pop("0")), "2 of 2 signatures verify, 3 of the 4 keys before it needed"),
                    (first, signatures(lambda x: x.update({"0": x["1"]})), "2 of 3 signatures verify"),
                    (keys.INPUTS, lambda t: json.dumps(genesis), "genesisState is not the state with the four keys"),
                    (f"{keys.RUN}/journal.hex", lambda t: t.strip()[:-1] + ("0" if t.strip()[-1] != "0" else "1"), "the journal of the native run"),
                    (f"{keys.RUN}/key-changes.json", meta(tipId=15707), "the new state, with the five keys"),
                    (f"{keys.RUN}/key-changes.json", meta(parentTipHash="0x" + "00" * 32), "the parent state, with the four keys"),
                    (f"{keys.RUN}/key-changes.json", meta(support=[]), "the supporting keys"),
                    (f"{keys.RUN}/seal.hex", lambda t: t.strip()[:-1] + ("0" if t.strip()[-1] != "0" else "1"), "seal.hex:")):
                with self.subTest(file=rel, contains=contains):
                    before = (root / rel).read_text()
                    self.assertNotEqual(before, alter(before))
                    (root / rel).write_text(alter(before))
                    got = self._run(cid, root)
                    (root / rel).write_text(before)
                    self.assertEqual(got.status, "FAIL", "\n".join(got.lines))
                    self.assertTrue(any(contains in ln for ln in got.lines), f"no line names {contains!r}:\n" + "\n".join(got.lines))

    def _networks(self, takes_all=False, code="0x6001", stopped=False):
        """The live check against a stand-in for both networks; the pinned code hash is that of 0x6001."""
        mod = r320._catalog_module(ROOT)
        good = {("0x" + mod.enc_verify(s, i, r320.hashlib.sha256(j).digest()).hex()) for s, i, j in r320.proofs(ROOT).values()}
        word = lambda a: "0x" + "0" * 24 + a[2:].lower()  # noqa: E731

        def eth(_rpc, method, params):
            if method == "eth_blockNumber":
                return "0x10"
            if method == "eth_getCode":
                return code
            data = params[0]["data"]
            if data.startswith("0x3cadf449"):
                return word("0x" + "11" * 20)
            if data.startswith("0x2b7ac3f3"):
                return word(r320.VERIFIER)
            if data.startswith("0x5c975abb"):
                return "0x" + "0" * 63 + ("1" if stopped else "0")
            if takes_all or data in good:
                return "0x"
            raise ValueError("execution reverted " + r320.FAILED)

        with mock.patch.object(r320, "_eth", eth), mock.patch.object(r320, "_first_rpc", lambda urls, chain: "stand-in"), \
                mock.patch.object(r320, "CODE_HASH", mod.hx(mod.keccak256(bytes.fromhex("6001")))):
            return self._run(self.LIVE, ROOT)

    def test_second_vault_and_its_tampers(self):
        """testnet041-second-vault (EVIDENCE rows 366 and 367)."""
        name = "testnet041-second-vault"
        with tempfile.TemporaryDirectory(prefix="second-vault-", dir=SCRATCH) as td:
            root = self._copy(name, Path(td))
            r = self._run(name, root)
            self.assertEqual(r.status, "PASS", "\n".join(r.lines))
            back, vault = root / r320.BACK2, root / r320.VAULT2
            journal = (back / "proofs/final/journal.hex").read_text()
            at = journal.index("0x") + 2 if "0x" in journal else 0
            burn = (back / "burns.tsv").read_text().splitlines()[1].split("\t")
            seal = (back / "proofs/release/v32b1.seal.hex").read_text().strip()
            nonce = json.loads((back / "reads/echo-store-stage/stage.json").read_text())["info"]["nonce"]
            for path, old, new, want in (
                    (back / "burns.tsv", burn[7], "0x" + "11" * 20, "the release's token, amount and recipient are the burn's"),
                    (back / "transactions.tsv", "\t0x1\n", "\t0x0\n", "four transactions on Sepolia, each successful"),
                    (back / "probes.tsv", "\tPASS\n", "\tFAIL\n", "every probe as expected"),
                    (back / "probes.tsv", "NullifierAlreadyUsed", "accepted", "and again after it was paid"),
                    (back / "balances.tsv", "997000000000000", "998000000000000", "the recipient got the amount less the fees"),
                    (back / "reads/echo-store-stage/stage.json", nonce, "0x" + "22" * 32, "the nonce is the Echo's on LEZ"),
                    (back / "proofs/final/journal.hex", journal[at + 12 * 64:at + 13 * 64], "0" * 64, "the finalisation is the candidate's, with a nonce"),
                    (back / "proofs/cand/exec.out", "250c31ce", "250c31cf", "the vault's image ids"),
                    (vault / "params/params-A.json", '"lezConfigId": "0x0dd80303', '"lezConfigId": "0x0dd80304', "this vault and its configuration in all three journals"),
                    (vault / "params/params-A.json", '"genesisState": "0x8c8d9bdc', '"genesisState": "0x8c8d9bdd', "the candidate continues the vault's starting state"),
                    (vault / "transactions.tsv", f"{burn[5]}\t{burn[6]}", f"{burn[5]}\t28897", "one burn, in the block the vault's record gives"),
                    (back / "proofs/release/v32b1.seal.hex", seal, seal[:-1] + ("0" if seal[-1] != "0" else "1"), "release: the seal does not verify with 3.2.0's key")):
                with self.subTest(want):
                    before = path.read_text()
                    self.assertIn(old, before)
                    path.write_text(before.replace(old, new, 1))
                    try:
                        got = self._run(name, root)
                    finally:
                        path.write_text(before)
                    self.assertEqual(got.status, "FAIL", "\n".join(got.lines))
                    self.assertTrue(any(want in ln for ln in got.lines), f"no line names {want!r}:\n" + "\n".join(got.lines))

    def test_live_against_a_stand_in(self):
        for want, contains, kw in (("PASS", "4 of 4 accepted", {}), ("FAIL", "with one byte changed: accepted", {"takes_all": True}),
                                   ("FAIL", "not the pinned verifier 3.2.0", {"code": "0x6002"}),
                                   ("FAIL", "has stopped its verifier 3.2.0", {"stopped": True})):
            with self.subTest(want=want, **kw):
                r = self._networks(**kw)
                self.assertEqual(r.status, want, "\n".join(r.lines))
                self.assertTrue(any(contains in ln for ln in r.lines), "\n".join(r.lines))


if __name__ == "__main__":
    unittest.main(verbosity=2)
