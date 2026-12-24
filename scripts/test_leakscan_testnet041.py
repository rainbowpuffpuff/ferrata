#!/usr/bin/env python3
"""Offline tests of scripts/leakscan-testnet041.py: a planted link is found, a clean pair is not, the allowed
constants and low-entropy values never count, and secret-named values are picked out (never printed).

    python3 -I scripts/test_leakscan_testnet041.py
"""
import argparse
import hashlib
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("leakscan", HERE / "leakscan-testnet041.py")
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


def h(tag: str) -> bytes:
    return hashlib.sha256(tag.encode()).digest()


class Fake(L.Scan):
    def __init__(self):  # no record, no network: only the comparison
        self.findings, self.lines, self.unrun = [], [], []
        self.data = {"links": [], "notes": [], "secrets": []}

    def say(self, s=""):
        self.lines.append(s)


def test_windows_and_runs():
    hay = b"\x01" * 10 + h("x") + h("y")[:8] + b"\x02" * 5
    runs = L.merge_runs(hay, L.windows(h("x") + h("y")[:8], 32))
    assert runs == [(10, h("x") + h("y")[:8])], runs
    assert not L.entropy_ok(b"\x00" * 31 + b"\x05"), "a small number is low-entropy"
    assert not L.entropy_ok((10**18).to_bytes(32, "big")), "an amount is low-entropy"
    assert L.entropy_ok(h("z"))


def test_pairs():
    config, commitment, depositor = h("config"), h("commitment"), h("addr")[:20]
    dep = {"label": "Deposit A", "blob": config + commitment + b"\x00" * 12 + depositor, "addrs": {depositor}}
    clean = {"label": "claim clean", "blob": b"\x07" * 40 + config + h("nullifier") + h("proof") * 3}
    linked = {"label": "claim linked", "blob": b"\x07" * 40 + h("proof") + commitment[:5] + commitment + h("n2")}
    by_addr = {"label": "claim with the depositor", "blob": h("q") + depositor + h("r")}
    s = Fake()
    n = s.pair_links([dep], [clean, linked, by_addr], {config}, "deposit→claim")
    assert n == 3
    got = {(f["right"], bool(f["shared"]), bool(f["addresses"])) for f in s.findings}
    assert got == {("claim linked", True, False), ("claim with the depositor", False, True)}, got
    assert all("claim clean" != f["right"] for f in s.findings), "the allowed configuration id is not a link"


def test_token_address_with_padding():
    """The same token on both sides is public by design; an identifier right beside its address is still found."""
    token, note = h("token")[:20], h("note")
    burn = {"label": "burn", "blob": h("b1") + token + b"\x00" * 24 + h("b2")}
    release = {"label": "release", "blob": b"\x00" * 12 + token + b"\x00" * 24 + h("r1")}
    s = Fake()
    s.pair_links([burn], [release], {token}, "burn→release")
    s.pair_links([release], [burn], {token}, "release→burn")
    assert not s.findings, s.findings
    s.pair_links([burn], [release], set(), "burn→release")
    assert len(s.findings) == 1, "the same bytes count when the address is not an allowed constant"
    for gap in (0, 1, 12, 24):
        s = Fake()
        a = {"label": "burn", "blob": h("b1") + token + b"\x00" * gap + note + h("b2")}
        b = {"label": "release", "blob": token + b"\x00" * gap + note + h("r1")}
        s.pair_links([a], [b], {token}, "burn→release")
        s.pair_links([b], [a], {token}, "release→burn")
        assert len(s.findings) == 2 and all(f["shared"] for f in s.findings), (gap, s.findings)


def test_secret_values():
    js = {"payer": {"account": "ab" * 32, "s": "0x" + "cd" * 32, "public_key": "ef" * 33},
          "wallet": {"mnemonic": "word " * 12, "seed_hex": "12" * 32}, "notes": [{"secret": "34" * 16}],
          "commitment": "56" * 32, "token": "0x" + "00" * 20}
    got = {p for p, _v in L.secret_values(js)}
    assert got == {"$.payer.s", "$.wallet.mnemonic", "$.wallet.seed_hex", "$.notes[0].secret"}, got


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("all passed")
