"""RISC Zero 3.2.0, the fix for the forged receipts of GHSA-2hwm-f3w3-mqh4 and GHSA-q269-jqj2-29mg (15 December 2026):
e2e/runs/risc0-3.2.0-1, the public return leg's four proofs made again with it, and RISC Zero's own deployments of its
Groth16 verifier 3.2.0 on Ethereum mainnet and Sepolia (ADR 0070)."""
from __future__ import annotations

import hashlib
import json
import re

from . import groth16
from .checks_online import _eth, _first_rpc
from .checks_seals import _catalog_module
from .core import CheckFailed, Skipped, check, fail_if

RUN = "e2e/runs/risc0-3.2.0-1"
PUBLIC = "e2e/runs/testnet041-return-1"  # the same four proofs under 3.1.0, and the Sepolia transactions that carried them
PROOFS = {"candidate": "cand/", "finalize": "final/", "release-b1": "release/b1.", "release-b2": "release/b2."}
TX_NAME = {"candidate": "submit-candidate"}
VERIFIER = "0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3"
CODE_HASH = "0xececb40f39ccc142a3c462146c65a592be21736aa7730c5da04c0b00ca3d8f25"
SELECTOR = "2f34b762"
ROUTERS = {1: "0x8EaB2D97Dfce405A1692a21b3ff3A172d593D319", 11155111: "0x925d8331ddc0a1F0d96E68CF073DFE1d92b69187"}
MISMATCH, FAILED = "0xb8b38d4c", "0x439cc0cd"  # SelectorMismatch(bytes4,bytes4), VerificationFailed()


def _hex(p) -> bytes:
    return bytes.fromhex(p.read_text().strip().removeprefix("0x"))


def proofs(root, run=RUN) -> dict:
    """name -> (seal, image id, journal) of the four proofs under run/proofs, the files testnet041-return-1 keeps."""
    out = {}
    for name, pre in PROOFS.items():
        base = root / run / "proofs"
        if not (base / f"{pre}seal.hex").is_file():
            raise CheckFailed(f"{run}/proofs/{pre}seal.hex: missing")
        m = re.search(r'"image_id"\s*:\s*"0x([0-9a-f]{64})"', (base / f"{pre}exec.out").read_text())
        out[name] = (_hex(base / f"{pre}seal.hex"), bytes.fromhex(m.group(1)), _hex(base / f"{pre}journal.hex"))
    return out


@check(id="risc0-3.2-record", family="record", mode="offline", evidence=(340,), rows=("RFP-022 R.8", "RFP-022 Sec.2"),
       title="The public return leg's four proofs made again with RISC Zero 3.2.0, and their replay on forks of Sepolia",
       what=f"{RUN}: the candidate checkpoint's, the finalisation's and both releases' proofs (seal, image id, "
            "journal), and the replay of the four Sepolia transactions with RISC Zero's verifier 3.2.0 in place",
       against=f"{PUBLIC}: the same image ids and journals, byte for byte, and the same transactions; verifylib/groth16.py: "
               "each new seal verifies with 3.2.0's key and is refused by 3.1.0's, each old one the other way round; the "
               "replay's verdicts recomputed from its fields",
       inputs=(RUN, PUBLIC))
def _record(ctx):
    new, old = proofs(ctx.root), proofs(ctx.root, PUBLIC)
    problems, lines = [], []
    for name, (_, image, journal) in new.items():
        if (image, journal) != old[name][1:]:
            problems.append(f"{name}: not the image id and journal of {PUBLIC}")
    sent = {ln.split("\t")[1]: ln.split("\t") for ln in (ctx.root / PUBLIC / "transactions.tsv").read_text().splitlines() if ln}
    replay = {r["name"]: r for r in json.loads((ctx.root / RUN / "replay.json").read_text())}
    for name in PROOFS:
        r, t = replay.get(name), sent[TX_NAME.get(name, name)]
        if r is None:
            problems.append(f"{name}: not replayed")
            continue
        facts = {"the transaction": r["tx"] == t[2], "its block": str(r["sepolia_block"]) == t[3],
                 "its gas on Sepolia": str(r["gas_used_on_sepolia"]) == t[5],
                 "the fork's block": r["fork_block"] == r["sepolia_block"] - 1,
                 "the 3.1.0 seal accepted by 3.1.0": r["sent_seal_with_3_1_0"] == "accepted",
                 "the 3.1.0 seal refused by 3.2.0 (SelectorMismatch)": r["sent_seal_with_3_2_0"].startswith(MISMATCH),
                 "a changed byte refused (VerificationFailed)": r["new_seal_one_byte_changed"].startswith(FAILED),
                 "the 3.2.0 seal accepted": r["new_seal_status"] == "0x1" and r["new_seal_error"] is None,
                 # submitCandidate also records a beacon, whose nonce comes from the block's prevrandao: no fork reproduces it
                 "the vault's events as on Sepolia": r["logs"] > 0 and r["logs_equal_the_real_ones" if name != "candidate"
                                                                        else "logs_equal_but_for_the_beacon_nonce"] is True}
        problems += [f"{name}, replay: {k} does not hold" for k, ok in facts.items() if not ok]
        lines.append(f"{name}: gas {r['gas_used']:,} on the fork, {r['gas_used_on_sepolia']:,} on Sepolia")
    fail_if(problems, RUN)      # the cheap facts first: the pairings take about 10 s
    for name, (seal, image, journal) in new.items():
        oseal, digest = old[name][0], hashlib.sha256(journal).digest()
        for s, want in ((seal, "3.2.0"), (oseal, "3.1.0")):
            ok, rel, why = groth16.verify_seal(s, image, digest)
            if not ok or rel != want:
                problems.append(f"{name}: the {want} seal does not verify: {why or rel}")
        for s, tag in ((oseal, SELECTOR), (seal, "e71e6620")):      # the other release's key, whatever the selector says
            if groth16.verify_seal(bytes.fromhex(tag) + s[4:], image, digest)[0]:
                problems.append(f"{name}: a seal of one release verifies with the other's key")
    fail_if(problems, RUN)
    return [f"{len(new)} of {len(new)} proofs: the public run's image ids and journals; each seal verifies with its own release's key only"] + lines


@check(id="risc0-3.2-live", family="sepolia", mode="online", evidence=(340,), rows=("RFP-022 R.8", "RFP-022 Sec.2"),
       title="RISC Zero's own verifier 3.2.0, on Ethereum mainnet and Sepolia, accepts the four new proofs",
       what=f"{RUN}/proofs: each seal with its image id and journal digest, and the same seal with one byte changed",
       against="verify() of the contract RISC Zero's router names for selector 0x2f34b762 on each chain, by eth_call "
               "(read-only); the verifier behind its stop held to its address and code hash, the ones "
               "vault/script/DeployVault.s.sol pins",
       inputs=(RUN,))
def _live(ctx):
    mod = _catalog_module(ctx.root)
    ps = proofs(ctx.root)
    lines, problems, read = [], [], 0
    for chain, urls in ((1, ctx.mainnet_rpc), (11155111, ctx.sepolia_rpc)):
        name = {1: "Ethereum mainnet"}.get(chain, "Sepolia")
        try:
            rpc = _first_rpc(urls, chain)
            block = _eth(rpc, "eth_blockNumber", [])
        except Skipped as e:
            lines.append(f"{name}: {e}")
            continue
        read += 1

        def word(to, data):
            return "0x" + _eth(rpc, "eth_call", [{"to": to, "data": data}, block])[-40:]

        stop = word(ROUTERS[chain], "0x3cadf449" + SELECTOR + "0" * 56)          # getVerifier(bytes4)
        got = word(stop, "0x2b7ac3f3")                                           # verifier()
        code = bytes.fromhex(_eth(rpc, "eth_getCode", [got, block])[2:])
        if got.lower() != VERIFIER.lower() or mod.hx(mod.keccak256(code)) != CODE_HASH:
            problems.append(f"{name}: behind the router's stop {stop} is {got}, not the pinned verifier 3.2.0")
            continue
        if int(_eth(rpc, "eth_call", [{"to": stop, "data": "0x5c975abb"}, block]), 16):
            problems.append(f"{name}: RISC Zero has stopped its verifier 3.2.0 ({stop})")
            continue
        for n, (seal, image, journal) in ps.items():
            digest = hashlib.sha256(journal).digest()
            for s, good in ((seal, True), (mod.flip_last(seal), False)):
                try:
                    _eth(rpc, "eth_call", [{"to": stop, "data": "0x" + mod.enc_verify(s, image, digest).hex()}, block])
                    ok = True
                except ValueError as e:
                    if FAILED not in str(e):
                        raise Skipped(f"{rpc} did not answer the call: {str(e)[:120]}") from None
                    ok = False
                if ok is not good:
                    problems.append(f"{name}: {n}{'' if good else ' with one byte changed'}: {'accepted' if ok else 'refused'}")
        lines.append(f"{name}, block {int(block, 16):,}: {len(ps)} of {len(ps)} accepted by {got[:10]}… behind {stop[:10]}…, "
                     f"{len(ps)} of {len(ps)} refused with one byte changed ({rpc})")
    fail_if(problems, "RISC Zero's verifier 3.2.0")
    if not read:
        raise Skipped("; ".join(lines))
    return lines
