#!/usr/bin/env python3
"""Tamper tests for verifylib.checks_basecamp041 (offline, standard library only).

Each check runs against the real repository, then against a minimal copy holding only its named inputs. Raw record values of
the three Basecamp runs and of the public testnet's reading, the runs' READMEs, EVIDENCE rows 356, 360 and 364 and the four
status rows are altered one at a time; every such copy must FAIL. Copies stay under .scratch/, never the system tempdir.

    python3 -I scripts/test_verify_basecamp041.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib import checks_basecamp041  # noqa: E402 - registers the checks
from verifylib.core import Ctx, REGISTRY, run_check  # noqa: E402

SCRATCH = ROOT / ".scratch" / "verify-basecamp041-tests"
TRIP, DROP, OWN, OPEN = checks_basecamp041.TRIP, checks_basecamp041.DROP, checks_basecamp041.OWN, checks_basecamp041.OPEN
B, D, O = f"{TRIP}/run/basecamp", f"{DROP}/run/basecamp", f"{OWN}/run/basecamp"
CLAIM = "75e9206d5c90e12785f60d488ac80670c5c11f33725f0ed36b90798f015124cc"
TICK = "c9651f472fde3ee098daad9eeab65482fae7f59f2733e16c4c3ef413c134c69e"
DROP_BURN_ROW = "e2e/runs/bc041-gd-2/run/lez/transactions.tsv"
OWN_CLAIM = "794d8762ac603c6383efe07a8046ec2715757b28869cbff5259902d9d613f353"
OWN_TICK = "87a7e9124466df1b2fb1d2be66b0659285a73b019c7171f0deb4daa777ee10ef"
OWN_BURN_ROOT = "0xdc1e35528359072689d81f981610bb61302e3b7ebfca3222cc02b1e6d18f8a7d"

# check id -> {what: (relative path, unique old text, replacement)}
TAMPERS = {
    "basecamp041-round-trip": {
        "a step that did not pass": (f"{B}/events.jsonl", '"step":"the private burn to a fresh address (proven by lez_core)","ok":true',
                                     '"step":"the private burn to a fresh address (proven by lez_core)","ok":false'),
        "a step of the recovery": (f"{B}/recover/events.jsonl", '"step":"the host\'s setup and the session from the seed","ok":true',
                                   '"step":"the host\'s setup and the session from the seed","ok":false'),
        "a resumed run": (f"{B}/summary.json", '"resumed_from": null', '"resumed_from": "the release"'),
        "a module not loaded": (f"{B}/loaded.json", '"evm_signer_ui": {', '"evm_signer": {'),
        "dev mode in the sequencer": (f"{TRIP}/zone/config/sequencer-process.txt", "RISC0_DEV_MODE absent", "RISC0_DEV_MODE=1"),
        "the claim's transaction in the zone": (f"{TRIP}/run/lez/transactions.tsv", CLAIM, "00" + CLAIM[2:]),
        "Tick, reverted": (f"{TRIP}/run/lez/transactions.tsv", f"{TICK}\tpublic\tfalse", f"{TICK}\tpublic\ttrue"),
        "the release's request, by another module": (f"{B}/signer/s06-relayer-release.json", "[asked by ferrata_relayer_module]",
                                                     "[asked by ferrata_bridge_module]"),
        "the release's request, another one": (f"{B}/signer/s06-relayer-release.json", '"handle": "smh_e44a', '"handle": "smh_e44b'),
        "the release's nullifier": (f"{B}/relayer-events.jsonl", '"kind":"release","nullifier":"0x869a', '"kind":"release","nullifier":"0x869b'),
        "the recovered burn, not released": (f"{B}/recover/positions.json", '"released": true', '"released": false'),
        "the recovered deposit, not claimed": (f"{B}/recover/positions.json", '"state": "claimed"', '"state": "claimable"'),
        "the first Basecamp's session carried over": (f"{B}/recover/empty-session.json", "no wallet session", "a wallet session"),
        "EVIDENCE row 356": ("docs/EVIDENCE.md", "block 12,394,883, 477,398 gas", "block 12,394,883, 477,389 gas"),
        "the run's README": (f"{TRIP}/README.md", "and it answered 150 calls", "and it answered 15 calls"),
        "RFP-022 U.1": ("docs/requirements-status.md", "in one headless Logos Basecamp with real proofs (row 356:",
                        "in one headless Logos Basecamp with real proofs (row 365:"),
        "RFP-022 U.2": ("docs/requirements-status.md", "and anvil forking Sepolia (row 356)", "and anvil forking Sepolia (row 365)"),
    },
    "basecamp041-gas-drop": {
        "the box, unchecked as the view opens": (f"{D}/events.jsonl", "the gas drop's box is checked as the view opens",
                                                 "the gas drop's box is unchecked as the view opens"),
        "a step that did not pass": (f"{D}/events.jsonl", '"step":"the private burn to a fresh address, paid by what the gas drop left","ok":true',
                                     '"step":"the private burn to a fresh address, paid by what the gas drop left","ok":false'),
        "the credit, not sealed": (f"{DROP}/run/lez/gasdrop-relayer.jsonl", '"sealed":true', '"sealed":false'),
        "the credit's account": (f"{DROP}/run/lez/gasdrop-relayer.jsonl", '"oneTimeAddress":"0xa94c', '"oneTimeAddress":"0xa94d'),
        "dev mode in the sequencer": (f"{DROP}/zone/config/sequencer-process.txt", "RISC0_DEV_MODE absent", "RISC0_DEV_MODE=1"),
        "the claim's transaction in the zone": (DROP_BURN_ROW, "9cf9c728520007399d78889dff5725c6d17aabef176c059643f324c9dfeb49e9",
                                                "00f9c728520007399d78889dff5725c6d17aabef176c059643f324c9dfeb49e9"),
        "EVIDENCE row 360": ("docs/EVIDENCE.md", "paid from the 34,484,922 the drop left", "paid from the 34,484,923 the drop left"),
        "RFP-022 U.5": ("docs/requirements-status.md", "in one headless Logos Basecamp, real proofs (row 360)",
                        "in one headless Logos Basecamp, real proofs"),
        "RFP-022 Priv.7": ("docs/requirements-status.md", "clicked in Logos Basecamp (row 360)", "clicked in Logos Basecamp"),
        "a step left out for another reason": (f"{D}/events.jsonl", '"step":"positions, registry and privacy after the round trip",'
                                               '"skipped":"not in the gas drop\'s run (it ends after the burn)"',
                                               '"step":"positions, registry and privacy after the round trip","skipped":"before the resumed step"'),
    },
    "basecamp041-logos-modules-only": {
        "a step that did not pass": (f"{O}/events.jsonl", '"step":"the private burn to a fresh Sepolia address (proven and sent by lez_core)","ok":true',
                                     '"step":"the private burn to a fresh Sepolia address (proven and sent by lez_core)","ok":false'),
        "a step of the recovery": (f"{O}/recover/events.jsonl", '(Logos modules and LEZ JSON-RPC only)","ok":true',
                                   '(Logos modules and LEZ JSON-RPC only)","ok":false'),
        "the chain service among the tools": (f"{O}/no-chain-service.txt", "in the tools: no", "in the tools: yes"),
        "the chain service running": (f"{O}/no-chain-service.txt", "at the end: 0", "at the end: 1"),
        "a call to something else": (f"{O}/calls-admin-session.json", '"tx_sender_module": {', '"seqnet-chain": {'),
        "a send in the recovery": (f"{O}/recover/calls.json", '"sync_to_block": 2', '"send_generic_private_transaction_with_accounts": 2'),
        "dev mode in the sequencer": (f"{OWN}/zone/config/sequencer-process.txt", "RISC0_DEV_MODE absent", "RISC0_DEV_MODE=1"),
        "the claim's transaction in the zone": (f"{OWN}/run/lez/transactions.tsv", OWN_CLAIM, "00" + OWN_CLAIM[2:]),
        "Tick, reverted": (f"{OWN}/run/lez/transactions.tsv", f"{OWN_TICK}\tpublic\tfalse", f"{OWN_TICK}\tpublic\ttrue"),
        "SetCap from a phrase without the role, sent": (f"{O}/summary.json", "this phrase holds no account that is the configuration's admin",
                                                        "SetCap sent"),
        "Pause, sent": (f"{O}/summary.json", "a Pause is a watcher's call, and this configuration names no watcher (the zone has none)", "sent"),
        "a send not approved": (f"{O}/summary.json", '"handle": "smh_2b20f91b9652dd4f05459e00f93bf8073",\n      "requester": "tx_sender_module",\n'
                                '      "status": "Approved', '"handle": "smh_2b20f91b9652dd4f05459e00f93bf8073",\n      "requester": "tx_sender_module",\n'
                                '      "status": "Rejected'),
        "the checkpoint's burn root": (f"{O}/relayer-events.jsonl", f'"burnRoot":"{OWN_BURN_ROOT}","event":"finalized"',
                                       f'"burnRoot":"0x00{OWN_BURN_ROOT[4:]}","event":"finalized"'),
        "the wallet's own burn root": (f"{O}/state.json", f'"burn_root": "{OWN_BURN_ROOT}",\n   "burns": 3,\n   "from": 1,\n   "head": 1022',
                                       f'"burn_root": "0x00{OWN_BURN_ROOT[4:]}",\n   "burns": 3,\n   "from": 1,\n   "head": 1022'),
        "the release's nullifier": (f"{O}/relayer-events.jsonl", '"kind":"release","nullifier":"0x319b', '"kind":"release","nullifier":"0x319c'),
        "the recovered burn, not released": (f"{O}/recover/positions-recovered.json", '"released": true', '"released": false'),
        "the recovered deposit, not claimed": (f"{O}/recover/positions-recovered.json", '60992a2",\n      "state": "claimed"',
                                               '60992a2",\n      "state": "claimable"'),
        "the mint cap in the recovery": (f"{O}/recover/registry.json", '"capacity": "12000000000"', '"capacity": "12000000001"'),
        "the public testnet's registry": (f"{OPEN}/registry.json", '"level": "29100000000"', '"level": "29100000001"'),
        "the public testnet, not read to its end": (f"{OPEN}/public-open.json", '"read_to": 27607', '"read_to": 27600'),
        "EVIDENCE row 364": ("docs/EVIDENCE.md", "block 12,399,043, 477,362 gas", "block 12,399,043, 477,326 gas"),
        "EVIDENCE row 364, the public testnet": ("docs/EVIDENCE.md", "the zone's blocks 22,354 to 27,607 read in 11 s",
                                                 "the zone's blocks 22,354 to 27,670 read in 11 s"),
        "the run's README": (f"{OWN}/README.md", "1,161 calls over", "1,116 calls over"),
        "RFP-022 U.1": ("docs/requirements-status.md", "with Logos modules only (row 364; ADR 0079)", "with Logos modules only (ADR 0079)"),
        "RFP-022 U.2": ("docs/requirements-status.md", "with Logos modules only and real proofs (row 364:",
                        "with Logos modules only and real proofs (row 365:"),
    },
}


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise AssertionError(f"tamper target {path}: expected one {old!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


class Basecamp041VerifyTamperTests(unittest.TestCase):
    maxDiff = 5000

    @classmethod
    def setUpClass(cls):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def _copy(self, cid: str, destination: Path) -> Path:
        for rel in sorted(set(REGISTRY[cid].inputs)):
            target = destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)
        return destination

    def test_01_pass_on_the_unaltered_repository(self):
        for cid in TAMPERS:
            with self.subTest(check=cid):
                result = run_check(REGISTRY[cid], Ctx(root=ROOT))
                self.assertEqual(result.status, "PASS", result.lines)

    def test_02_pass_on_their_named_inputs_alone(self):
        for cid in TAMPERS:
            with self.subTest(check=cid), tempfile.TemporaryDirectory(prefix=cid + "-", dir=SCRATCH) as temporary:
                result = run_check(REGISTRY[cid], Ctx(root=self._copy(cid, Path(temporary))))
                self.assertEqual(result.status, "PASS", result.lines)

    def test_03_every_tamper_fails(self):
        for cid, tampers in TAMPERS.items():
            for what, (rel, old, new) in tampers.items():
                with self.subTest(check=cid, what=what):
                    with tempfile.TemporaryDirectory(prefix=cid + "-", dir=SCRATCH) as temporary:
                        root = self._copy(cid, Path(temporary))
                        _replace(root / rel, old, new)
                        result = run_check(REGISTRY[cid], Ctx(root=root))
                    self.assertEqual(result.status, "FAIL", f"{what}: not detected: {result.lines}")


if __name__ == "__main__":
    unittest.main()
