#!/usr/bin/env python3
"""The rehearsal's capture against Sepolia (deploy/testnet/V040-LIVE-ROUNDTRIP.md §4), checked offline with the Python
standard library and this tree's verifylib:

- update_<p>.ssz (the period update before the finality update's period) names period p+1's sync committee under its
  attested header's state root (the next-committee branch), and its finality branch verifies;
- finality_update.ssz: its finalized header under its attested header's state root (the finality branch), the execution
  block it binds (keccak of header.rlp is the header's block hash and its branch verifies), the same block hash and the
  same finalized beacon root as a second provider served them, and its sync aggregate: at least two thirds of that
  committee, the participants' keys decompressed, in G1's r-torsion and summing to the aggregate key, FastAggregateVerify
  over the signing root under Sepolia's genesis validators root and the fork version at its signature slot
  (scripts/verifylib/bls12381.py, as lez040-run-zone-bridge-realcl checks the devnet's).

What it does not show: that the committee is Sepolia's. update_<p>'s own signature (by period p's committee) is not
verified, and nothing here is chained to a trusted Sepolia checkpoint; the attestation program's instance on LEZ is (its
Init from a checkpoint, then every period update). Here the committee is the one Sepolia's period-p update names, and
the finalized root is the one two providers serve. Nor does it re-verify the vault's eth_getProof proofs or its
deposits (fetch-attest-fixture.py checked the proofs' values against eth_call when it fetched them).

  python3 -I deploy/testnet/results/v040-live-roundtrip-dryrun/check-capture.py [capture.tar]

Sepolia's fork schedule and genesis validators root: modules/ferrata_attest_module/rust-lib/calls/tests/fixtures/
verify-checkpoint-sepolia.json (its config, as Sepolia's /eth/v1/config/spec served it).
"""
import io
import json
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True
from verifylib import checks_zone_v040_realcl as m  # noqa: E402
from verifylib.core import Ctx  # noqa: E402

SEPOLIA = ROOT / "modules/ferrata_attest_module/rust-lib/calls/tests/fixtures/verify-checkpoint-sepolia.json"


def main() -> int:
    tar = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "capture.tar"
    with tarfile.open(tar) as t:
        files = {Path(x.name).name: t.extractfile(x).read() for x in t.getmembers() if x.isfile()}
    chain = json.loads(SEPOLIA.read_text())["config"]
    keccak = m._keccak(Ctx(root=ROOT))
    problems = []
    exp = lambda c, msg: c or problems.append(msg)
    fu = m.update(files["finality_update.ssz"])
    exp(fu["kind"] == "finality" and fu["layout"] == "gloas", "finality_update.ssz: not a Gloas finality update")
    period = fu["signature_slot"] // (32 * 256)
    name = f"update_{period - 1}.ssz"
    pu = m.update(files[name])
    exp(pu["kind"] == "period", f"{name}: not a period update")
    exp(pu["attested"]["slot"] // (32 * 256) == period - 1, f"{name}: not attested in period {period - 1}")
    exp(m.branch_ok(m.committee_root(pu["next"]), pu["next_branch"], m.GINDEX["next_sync_committee"][pu["layout"]],
                    pu["attested"]["state_root"]), f"{name}: the next committee's branch does not verify")
    exp(m.branch_ok(m.beacon_root(pu["finalized"]["beacon"]), pu["finality_branch"], m.GINDEX["finalized_root"]["gloas"],
                    pu["attested"]["state_root"]), f"{name}: the finality branch does not verify")
    fin = fu["finalized"]
    exp(m.branch_ok(m.beacon_root(fin["beacon"]), fu["finality_branch"], m.GINDEX["finalized_root"]["gloas"],
                    fu["attested"]["state_root"]), "finality_update.ssz: the finality branch does not verify")
    exp(m.branch_ok(fin["exec_leaf"], fin["exec_branch"], fin["exec_gindex"], fin["body_root"]),
        "finality_update.ssz: the finalized header's block-hash branch does not verify")
    exp(keccak(files["header.rlp"]) == fin["block_hash"], "header.rlp is not the block the finalized header binds")
    number = int.from_bytes(m.rlp_list(files["header.rlp"])[8], "big")
    second = json.loads(files[f"beacon_header_{fin['slot']}_second.json"])["data"]
    exp(second["root"] == "0x" + m.beacon_root(fin["beacon"]).hex() and second.get("canonical") is True,
        "a second beacon provider serves another root for the finalized slot")
    block2 = json.loads(files["block_second.json"])
    exp((block2.get("result") or block2).get("hash") == "0x" + fin["block_hash"].hex(),
        "a second execution provider serves another block hash")
    keys = m.committee_points(pu["next"])
    n = m.signers(fu)
    exp(3 * n >= 2 * m.COMMITTEE, f"finality_update.ssz: {n}/512 signers, under two thirds")
    tried = not problems  # (the pairings only over a capture that holds so far)
    ok = tried and m.sync_signature_ok(fu, keys, chain)
    exp(ok or not tried, "finality_update.ssz: the sync committee's BLS signature does not verify")
    distinct = len({pu["next"][i * m.PK:(i + 1) * m.PK] for i in range(m.COMMITTEE)})
    print(f"{name}: attested slot {pu['attested']['slot']}, period {period}'s committee ({distinct} distinct keys) under "
          "its attested state root (next-committee and finality branches verified; its own signature not checked here)")
    print(f"finality_update.ssz: attested slot {fu['attested']['slot']}, signed at {fu['signature_slot']} by {n}/512; it "
          f"finalizes slot {fin['slot']}, execution block {number} 0x{fin['block_hash'].hex()} (keccak of header.rlp; "
          "finality and block-hash branches verified; a second provider serves the same finalized root and block hash)")
    print("BLS: " + ("the aggregate signature by the committee update_" + str(period - 1) + " names verifies "
                     "(FastAggregateVerify, Sepolia's genesis validators root and fork version at the signature slot)"
                     if ok else "NOT verified" if tried else "not tried (the checks above failed)"))
    for p in problems:
        print("FAIL: " + p)
    print("CAPTURE OK" if not problems else "CAPTURE FAILED")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
