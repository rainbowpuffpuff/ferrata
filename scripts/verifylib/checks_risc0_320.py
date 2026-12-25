"""RISC Zero 3.2.0, the fix for the forged receipts of GHSA-2hwm-f3w3-mqh4 and GHSA-q269-jqj2-29mg (15 December 2026):
e2e/runs/risc0-3.2.0-1, the public return leg's four proofs made again with it, and RISC Zero's own deployments of its
Groth16 verifier 3.2.0 on Ethereum mainnet and Sepolia (ADR 0070); LEZ v0.4.1 itself on 3.2.0, and the bridge's whole
round trip with LEZ, the provers and the vault's verifier on it, both on local networks; the round trip through the second
vault on Sepolia, whose verifier is 3.2.0, with LEZ's public testnet."""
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


def proofs(root, run=RUN, names=PROOFS) -> dict:
    """name -> (seal, image id, journal) of the proofs under run/proofs, in the files testnet041-return-1 keeps."""
    out = {}
    for name, pre in names.items():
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


# ---- LEZ v0.4.1 itself on RISC Zero 3.2.0 --------------------------------------------------------------------------

LEZ_RUN = "e2e/runs/zone-v041-standalone-risc0-3.2.0"
LEZ_BEFORE = "e2e/runs/zone-v041-standalone-1"  # the same run on LEZ v0.4.1 as released
LEZ_PATCH = "lez-v0.4.1-risc0-3.2.0.patch"
LEZ_TOML = {"risc0-zkvm": ("3.1.0", "3.2.0"), "risc0-build": ("3.0.7", "3.0.8")}
REFUSED = "Invalid privacy preserving execution circuit proof"


def patch_versions(text: str) -> tuple:
    """({file}, {package: (from, to)} of Cargo.toml, the same of Cargo.lock, every other changed line) of the LEZ patch."""
    files, toml, lock, other, name, path, was = set(), {}, {}, [], "", "", ""
    for ln in text.splitlines():
        if ln.startswith("+++ b/"):
            path = ln[6:]
            files.add(path)
        elif m := re.fullmatch(r'[ @].*?name = "([^"]+)"', ln):
            name = m[1]
        elif ln[:1] in "-+" and not ln.startswith("---"):
            dep = re.match(r'[-+](risc0-[a-z]+) = (?:\{ version = )?"([^"]+)"(.*)', ln) if path == "Cargo.toml" else None
            ver = re.fullmatch(r'[-+]version = "([^"]+)"', ln) if path == "Cargo.lock" else None
            if dep and ln[0] == "-":
                toml[dep[1]] = (dep[2], None, dep[3])
            elif dep and toml.get(dep[1], (0, 0, 0))[1:] == (None, dep[3]):    # the rest of the line unchanged
                toml[dep[1]] = (toml[dep[1]][0], dep[2])
            elif ver and ln[0] == "-":
                was = ver[1]
            elif ver:
                lock[name] = (was, ver[1])
            elif not (path == "Cargo.lock" and re.fullmatch(r'[-+]checksum = "[0-9a-f]{64}"', ln)):
                other.append(ln)
    return files, toml, lock, other


@check(id="risc0-3.2-lez-zone", family="record", mode="offline", evidence=(350,), rows=("RFP-022 R.8", "RFP-022 Sec.2"),
       title="LEZ v0.4.1 on RISC Zero 3.2.0, a local sequencer: LEZ's released wallet's 3.1.0 proof refused, a 3.2.0 proof accepted",
       what=f"{LEZ_RUN}: the patch to LEZ, the run's facts and logs (the refused transfer, the accepted one and its "
            "receipt, the chain's height), and the control on LEZ as released",
       against=f"the patch moves the RISC Zero crates' versions and nothing else; {LEZ_BEFORE}: the same LEZ commit, the "
               "same wallet binary for the refused transfer, the same gas and fee for the accepted one",
       inputs=(LEZ_RUN, f"{LEZ_BEFORE}/facts.json"))
def _lez_zone(ctx):
    root = ctx.root / LEZ_RUN
    facts, old = (json.loads((ctx.root / r / "facts.json").read_text()) for r in (LEZ_RUN, LEZ_BEFORE))
    run, refused, private, control, readme = ((root / n).read_text() for n in (
        "run.log", "logs/private-3.1.0.log", "logs/private.log", "control-3.1.0-on-v0.4.1.log", "README.md"))
    files, toml, lock, other = patch_versions((root / LEZ_PATCH).read_text())
    went = re.search(r"3\.1\.0 wallet's private transfer: exit (\d+), tx 'none', receipt 'none', blocks (\d+) -> (\d+)", run)
    block = re.search(r"Transaction hash is ([0-9a-f]{64})\s+Transaction is included in block (\d+)", private)
    receipt = facts.get("private_receipt") or {}
    checks = {
        "the patch changes Cargo.toml and Cargo.lock only": files == {"Cargo.toml", "Cargo.lock"} and not other,
        f"Cargo.toml moves {', '.join(LEZ_TOML)} only": toml == LEZ_TOML,
        "Cargo.lock moves RISC Zero packages only": bool(lock) and all(n.startswith("risc0-") or n == "rzup" for n in lock)
            and lock.get("risc0-zkvm") == LEZ_TOML["risc0-zkvm"] and lock.get("risc0-build") == LEZ_TOML["risc0-build"],
        "the README's count of packages": f"and {len(lock)} packages in `Cargo.lock`" in readme,
        "the LEZ commit of the run before": facts["lez"] == old["lez"],
        "a patched sequencer and a patched wallet": all(facts[k] != old[k] for k in (
            "sha256_sequencer_service_standalone", "sha256_wallet", "sha256_r0vm")),
        "the released wallet's transfer refused as an invalid proof": refused.strip().endswith(REFUSED)
            and facts["old_wallet_exit"] not in ("", "0") and not facts["old_wallet_tx"] and not facts["old_wallet_receipt"],
        "the chain went on after the refusal": went is not None and int(went[3]) > int(went[2]),
        "the released wallet is the run before's": f"sha256\n`{old['sha256_wallet'][:8]}…{old['sha256_wallet'][-4:]}`" in readme,
        "the control accepted on LEZ as released": re.search(r"private transfer's receipt: \{\"success\":true", control) is not None,
        "the 3.2.0 transfer accepted": receipt.get("success") is True and block is not None and block[1] == facts["private_tx"],
        "its gas and fee as on 3.1.0": receipt.get("fee") == old["private_receipt"]["fee"],
    }
    fail_if([f"{k}: does not hold" for k, ok in checks.items() if not ok], LEZ_RUN)
    return [f"{len(lock)} RISC Zero packages moved, no source line; the released wallet's 3.1.0 proof refused, the chain "
            f"went on from block {went[2]} to {went[3]}",
            f"a 3.2.0 proof accepted in block {block[2]}, proven in {facts['private_seconds']} s, gas and fee as on 3.1.0"]


# ---- the bridge's whole round trip with LEZ, the provers and the vault's verifier on RISC Zero 3.2.0 ---------------

BRIDGE_RUN = "e2e/runs/zone-bridge-v041-risc0-32"
REPLAY = [("zone-bridge-v041", "3.1.0", 107), ("zone-bridge-v041", "3.2.0", "block 64"),    # the chain, the node, and the
          ("zone-bridge-v041-risc0-32", "3.1.0", "block 88"), ("zone-bridge-v041-risc0-32", "3.2.0", 173)]  # blocks applied or the stop
BRIDGE_REFUSED = {"release-0": "NullifierAlreadyUsed", "release-1": "NullifierAlreadyUsed", "submit": "ParentNotFinal"}


@check(id="risc0-3.2-bridge", family="record", mode="offline", evidence=(351,), rows=("RFP-022 R.8", "RFP-022 Sec.2"),
       title="The bridge's round trip on a LEZ v0.4.1 zone of four with LEZ, provers and verifier on RISC Zero 3.2.0, rebuilt from its record",
       what=f"{BRIDGE_RUN}: as lez041-run-zone-bridge (attestations, burn root, the three Groth16 seals, the journal's 18 "
            "words, the vault's records), with the seals of RISC Zero 3.2.0; the verifier the vault was deployed with; the "
            "LEZ programs; the binaries replaced in the bundle; the calls refused the second time; the replay of this chain "
            "and of the one on 3.1.0 by LEZ's block application on either version",
       against="verifylib's Ed25519 and RISC Zero Groth16 verifiers with 3.2.0's key; RISC Zero's own address of verifier "
               "3.2.0; lez/results/v0.4.1/ids-v0.4.1.tsv (the same programs as on 3.1.0); "
               f"{LEZ_RUN}/facts.json (LEZ built from the same patch)",
       inputs=(BRIDGE_RUN, f"{LEZ_RUN}/facts.json", "lez/results/v0.4.1/ids-v0.4.1.tsv",
               "vault/script/DeployVault.s.sol", "vault/test/real/ZoneBridgeRc3Erc20.t.sol"))
def _bridge(ctx):
    from . import checks_lez041 as lez041, checks_zone_v040 as zone
    root = ctx.root / BRIDGE_RUN
    load = lambda n: json.loads((root / n).read_text())  # noqa: E731
    burns = load("checkpoint/burns.json")
    prover = str(load(f"checkpoint/zone-{burns['parent_tip']}-{burns['tip']}.json").get("prover"))
    log, bundle = (root / "logs/zone-bridge.log").read_text(), (root / "bundle.txt").read_text()
    was, now = (dict((m[2], m[1]) for m in re.finditer(rf"^{c} ([0-9a-f]{{64}})  \./bin/(\S+)$", bundle, re.M)) for c in "<>")
    built = json.loads((ctx.root / LEZ_RUN / "facts.json").read_text())
    rows = [ln.split("\t") for ln in (ctx.root / lez041.IDS_V041).read_text().splitlines()]
    programs = {r[0]: (r[1], r[2]) for r in rows if len(r) > 2}
    session = load("lez/session-a/session-a.json")
    proofs_of = [load("checkpoint/receipts/prove.json"), load("releases/release-public-0.prove.json"),
                 load("releases/release-private-1.prove.json")]
    checks = {
        "deploy.json: the vault's verifier is RISC Zero's own 3.2.0": load("deploy.json").get("groth16Verifier") == VERIFIER,
        "the zone ran the bundle that bundle.txt names": (m := re.search(
            r"bundle sha256 ([0-9a-f]{64})", log)) is not None and f"\n{m[1]}  " in bundle,
        "bundle.txt: the sequencers, the wallet and r0vm replaced, nothing else": set(was) == set(now) == {
            "r0vm", "sequencer_service", "sequencer_service_standalone", "wallet"} and all(was[k] != now[k] for k in now),
        "bundle.txt: r0vm and the standalone sequencer are those of the run before, with the same patch": all(
            now.get(k) == built[f"sha256_{k}"] for k in ("r0vm", "sequencer_service_standalone")),
        "the three proofs were made by risc0-zkvm 3.2.0": all(
            p["risc0_zkvm"] == "3.2.0" and p["verifies"] and p["journal_equals_native"] for p in proofs_of),
        "vault-checks.json: both releases and the candidate refused the second time": {
            r["what"]: r["refused"] for r in load("vault-checks.json")["replaysRefused"]} == BRIDGE_REFUSED,
    }
    replays = re.split(r"^== chain ", (root / "replay/replay.log").read_text(), flags=re.M)[1:]
    for want, text in zip(REPLAY, replays):
        chain, node, end = want
        passed = isinstance(end, int)
        checks[f"replay.log: the chain of {chain} on a node with {node}: {end}{' blocks applied' if passed else ', refused'}"] = (
            text.startswith(f"{chain}, node on RISC Zero {node}\n") and f"\nexit {0 if passed else 1} after " in text
            and (f"; {end} blocks applied by LEZ's chain_state" if passed else f"\nError: {end}, transaction 0: State transition "
                 f"failed at transaction 0: {REFUSED}\n") in text)
    checks["replay.log: four replays"] = len(replays) == len(REPLAY)
    for guest, key in (("ferrata_lez", "attestation"), ("ferrata_bridge", "bridge")):
        checks[f"{guest}: the program of the runs on 3.1.0, file and image id"] = (
            f"LEZ program {guest}.bin sha256 {programs[guest][1]}\n" in log and session[key]["imageId"] == programs[guest][0])
    problems = [f"{k}: does not hold" for k, ok in checks.items() if not ok]
    fail_if(problems, BRIDGE_RUN)
    return [f"LEZ's sequencers and wallet, the provers and the vault's verifier {VERIFIER[:10]}… on RISC Zero 3.2.0; the LEZ "
            "programs and the image ids of the runs on 3.1.0",
            "a node on either version applies its own recorded chain whole and stops at the first private transaction proven "
            "with the other"] + list(zone.roundtrip(
                ctx, BRIDGE_RUN, lez041.IMAGE_B_F1, zone.RELEASE_ID, require_release="3.2.0", prover=prover))


VAULT2, BACK2 = "e2e/runs/testnet041-bridge-2", "e2e/runs/testnet041-return-3"  # the second vault, and its way back
TRIP = {"candidate": "cand/", "finalisation": "final/", "release": "release/v32b1."}
SENT = ["finalize", "record-beacon", "release-v32b1", "submit-candidate"]
CHECKPOINT_FEE = 10 ** 12  # wei a burn, in force on the vault; the relay fee is the release journal's last word


@check(id="testnet041-second-vault", family="record", mode="offline", evidence=(366, 367),
       rows=("RFP-022 F.7", "RFP-022 R.8", "RFP-022 Sec.2", "RFP-022 Sec.3"),
       title="The second vault's round trip with LEZ's public testnet, with proofs of RISC Zero 3.2.0",
       what=f"{BACK2}: the candidate's, the finalisation's and the release's proofs (seal, image id, journal), the "
            "transactions on Sepolia, the probes and the recipient's balance",
       against=f"{VAULT2}: the vault's address, configuration id, image ids and starting state, and the burn's transaction; the "
               "three journals against each other; verifylib/groth16.py: each seal verifies with 3.2.0's key, and not with "
               "3.1.0's or with one byte changed",
       inputs=(VAULT2, BACK2))
def _second_vault(ctx):
    def rows(run, name):
        return [ln.split("\t") for ln in (ctx.root / run / name).read_text().splitlines() if ln]

    def word(x) -> bytes:
        return int(x).to_bytes(32, "big") if isinstance(x, int) else bytes.fromhex(x.removeprefix("0x").rjust(64, "0"))

    params = json.loads((ctx.root / VAULT2 / "params/params-A.json").read_text())
    ps = proofs(ctx.root, BACK2, TRIP)
    c, f, r = ([j[i:i + 32] for i in range(0, len(j), 32)] for _, _, j in ps.values())
    head, *burns = rows(BACK2, "burns.tsv")
    burn = dict(zip(head, burns[0]))
    lez = {t[3]: t for t in rows(VAULT2, "transactions.tsv") if t[0] == "lez"}
    sent = {(t[1], t[2], t[6]) for t in rows(BACK2, "transactions.tsv")}
    probes = {t[1]: t[2:5] for t in rows(BACK2, "probes.tsv")}
    echo = json.loads((ctx.root / BACK2 / "reads/echo-store-stage/stage.json").read_text())
    _, _, to, before, after, got, _ = rows(BACK2, "balances.tsv")[0]
    due = int(burn["amount"]) - CHECKPOINT_FEE - int.from_bytes(r[10], "big")
    images = [word(params["checkpointImageIdA"])] * 2 + [word(params["releaseImageId"])]
    facts = {
        "the vault's image ids": [i for _, i, _ in ps.values()] == images,
        "Sepolia, this vault and its configuration in all three journals":
            all(w[1:4] == [word(11155111), word(params["lezConfig"]["vault"]), word(params["lezConfigId"])] for w in (c, f, r)),
        "the candidate continues the vault's starting state": c[6] == word(params["genesisState"]),
        "one burn, one deposit imported": c[9] == c[10] == word(1),
        "the finalisation is the candidate's, with a nonce": f[:12] + f[13:] == c[:12] + c[13:] and c[12] == word(0) != f[12],
        "the nonce is the Echo's on LEZ": f[12] == word(echo["info"]["nonce"]),
        "one burn, in the block the vault's record gives": len(burns) == 1 and burn["lezTx"] in lez
            and lez[burn["lezTx"]][4] == burn["lezBlock"] and int(burn["lezBlock"]) <= int.from_bytes(c[13], "big"),
        "the release is of the checkpoint's burn root": r[4] == c[8],
        "the release's token, amount and recipient are the burn's":
            r[6:9] == [word(burn["token"]), word(int(burn["amount"])), word(burn["recipient"])],
        "four transactions on Sepolia, each successful": sorted(n for n, _, _ in sent) == SENT and {s for _, _, s in sent} == {"0x1"},
        "every probe as expected": bool(probes) and all(p[2] == "PASS" for p in probes.values()),
        "the release refused before the finalisation, and again after it was paid": [probes.get(f"release v32b1 {k}", [""])[0] for k in (
            "while the candidate waits (its burn root not final)", "again (replay)")] == ["BurnRootNotAccepted", "NullifierAlreadyUsed"],
        "the recipient got the amount less the fees": to.lower() == burn["recipient"].lower() and int(after) - int(before) == int(got) == due,
    }
    fail_if([f"does not hold: {k}" for k, ok in facts.items() if not ok], BACK2)   # the cheap facts first
    problems = []
    for name, (seal, image, journal) in ps.items():
        digest = hashlib.sha256(journal).digest()
        ok, rel, why = groth16.verify_seal(seal, image, digest)
        if not ok or rel != "3.2.0":
            problems.append(f"{name}: the seal does not verify with 3.2.0's key: {why or rel}")
        for s, what in ((bytes.fromhex("e71e6620") + seal[4:], "3.1.0's key"), (seal[:-1] + bytes([seal[-1] ^ 1]), "one byte changed")):
            if groth16.verify_seal(s, image, digest)[0]:
                problems.append(f"{name}: the seal also verifies with {what}")
    fail_if(problems, BACK2)
    return [f"{len(facts)} of {len(facts)} facts of the trip agree; 3 of 3 seals verify with RISC Zero 3.2.0's key only",
            f"{int(burn['amount']) / 1e18:g} ETH burned in LEZ block {int(burn['lezBlock']):,}, {due / 1e18:g} ETH paid to {burn['recipient']}"]
