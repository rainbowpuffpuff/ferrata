#!/usr/bin/env python3
"""The v0.4.0 checkpoint programs' ids where the vault and its tools pin them, and the real-proof fixture held to its
input and proof (offline, standard library only). Exit 1 on any difference.

    python3 -I scripts/check-lez040-pins.py

What it compares: scripts/verifylib/checks_lez040_ids.py `lez040_checkpoint_pins`. Before internal review F-1 (the
superseded checkpoint record's ids and the build box's): vault/test/real/ZoneV040.t.sol's CHECKPOINT_B_LEZ040_IMAGE_ID,
the fixture vault/test/real/fixtures/zone-v040-four-keys.json (its fields, the input's sha256 and the seal against the
input's meta and checkpoint/results/lez-0-4-0/proof-four-keys/), vault/script/deploy_core.py's PRE_F1_LEZ040. Since F-1
(the current checkpoint record's ids): deploy_core.py's v0.4.0 pair, vault/script/params/sepolia-v040.template.json,
ZoneV040.t.sol's two POST_F1 constants, and the post-F-1 proof's fixture and suite where committed.
Tamper tests: scripts/test_verify_lez040_ids.py CheckpointPins.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verifylib.checks_lez040_ids import PINS_CHECK  # noqa: E402
from verifylib.core import Ctx, run_check  # noqa: E402


def main() -> int:
    r = run_check(PINS_CHECK, Ctx(root=ROOT, git_dir=ROOT, cache=ROOT / ".scratch" / "cache"))
    print(f"{PINS_CHECK.id}: {r.status}")
    for line in r.lines:
        print(f"  {line}")
    return 0 if r.status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
