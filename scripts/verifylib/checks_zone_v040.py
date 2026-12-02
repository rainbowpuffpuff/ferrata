"""Offline round-trip checks of the four-sequencer LEZ v0.4.0 zone-bridge run.

The public entry point is :func:`roundtrip`, parameterized by both the record directory and the
expected rule-(B)/release image ids so tests can exercise the same code against the rc3 stand-in.
All record reads go through ``ctx.root``.  No EVM, native guest execution, or network is used.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import checks_f7, groth16
from .checks_zone import (CHECKPOINT_DOMAIN, _address, _attestation_verifies, _deployment_prefix, _hex32, _key_set_hash,
                          _uint, _words)
from .core import CheckFailed, check, fail_if

RUN = "e2e/runs/zone-bridge-v040"
# The vault's ETH schedule as vault/script/DeployVault.s.sol `_ethParams` deploys it: denomination -> checkpoint fee
# (0.1% of each); a release pays its amount less its relay fee and that fee.
ETH_CHECKPOINT_FEES = {10**15: 10**12, 10**16: 10**13, 10**17: 10**14}
IMAGE_B = "0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f"
RELEASE_ID = "0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd"

# checkpoint-core/src/hash.rs: sha256("ferrata/burn/leaf/v2"), used by tree.rs::burn_leaf.
BURN_TAG = bytes.fromhex("93474c5ad2f57f5fc610ad22e3f6d50e51b98a4c0eb611dde536a7317c0e8cf2")
DEPTH = 32


def _text(ctx, rel: str) -> str:
    return ctx.path(rel).read_text(encoding="utf-8")


def _json(ctx, rel: str):
    return json.loads(_text(ctx, rel))


def _bytes(value) -> bytes:
    if isinstance(value, str):
        return bytes.fromhex(value.removeprefix("0x"))
    return bytes(value)


def _hex_file(ctx, rel: str) -> bytes:
    return _bytes(_text(ctx, rel).strip())


def _same_hex(a, b) -> bool:
    return _bytes(a) == _bytes(b)


def _expect(problems: list, condition: bool, message: str) -> None:
    if not condition:
        problems.append(message)


def _same(problems: list, source: str, name: str, actual, expected) -> None:
    _expect(problems, actual == expected,
            f"{source}: {name}: recomputed {actual!r}, recorded {expected!r}")


def _same_hash(problems: list, source: str, name: str, actual, expected) -> None:
    _expect(problems, _same_hex(actual, expected),
            f"{source}: {name}: recomputed {_bytes(actual).hex()}, recorded {_bytes(expected).hex()}")


def _node(left: bytes, right: bytes) -> bytes:
    """checkpoint-core tree.rs::node, H(0x01 || left || right)."""
    return hashlib.sha256(b"\x01" + left + right).digest()


def _burn_leaf(config_id, burn: dict) -> bytes:
    """checkpoint-core tree.rs::burn_leaf, including big-endian u64/u256 fields."""
    amount = int(burn["amount"], 16) if isinstance(burn["amount"], str) else int(burn["amount"])
    return hashlib.sha256(
        b"\x02" + BURN_TAG + _bytes(config_id) + int(burn["burn_index"]).to_bytes(8, "big")
        + _bytes(burn["token"]) + amount.to_bytes(32, "big") + _bytes(burn["c_out"])
        + _bytes(burn["r"])
    ).digest()


def _frontier_root(leaves: list[bytes]) -> bytes:
    """Append leaves to tree.rs::Frontier and rebuild its canonical depth-32 root."""
    zeros = [bytes(32)]
    for _ in range(DEPTH):
        zeros.append(_node(zeros[-1], zeros[-1]))
    nodes = [bytes(32) for _ in range(DEPTH)]
    count = 0
    for leaf in leaves:
        carry = leaf
        for height in range(DEPTH):
            if not (count >> height) & 1:
                nodes[height] = carry
                break
            carry = _node(nodes[height], carry)
            nodes[height] = bytes(32)
        count += 1
    root = zeros[0]
    for height in range(DEPTH):
        root = (_node(nodes[height], root) if (count >> height) & 1
                else _node(root, zeros[height]))
    return root


def _release_records(ctx, run: str) -> list[tuple[str, dict]]:
    release_dir = ctx.path(f"{run}/releases")
    out = []
    for path in sorted(release_dir.glob("release-*.json")):
        # release-<name>.json only; not release-<name>.exec.json or .prove.json.
        if "." in path.stem.removeprefix("release-"):
            continue
        rel = f"{run}/releases/{path.name}"
        out.append((rel, _json(ctx, rel)))
    return out


def _f7_required(stem: str) -> list:
    """The record files checks_f7._record reads in a zone run."""
    required = [
        "params.json", "deploy.json", "identity.json", "crown.json", "vault-checks.json", "manifest.json",
        "README.md", "logs/zone-bridge.log", "checkpoint/attestor.json", "checkpoint/burns.json",
        "checkpoint/exec.json", "checkpoint/exec-all.json", "checkpoint/collect-all.txt",
        "checkpoint/collect-below.txt", "checkpoint/exec-below.txt", "checkpoint/realblocks-crown.txt",
        "checkpoint/refusals/native.txt", "checkpoint/refusals/guest.txt", "checkpoint/receipts/journal.hex",
        f"checkpoint/{stem}.json", f"checkpoint/{stem}-all.json", f"checkpoint/{stem}-below.json",
        f"checkpoint/{stem}.input",
    ]
    required += [f"checkpoint/refusals/{stem}-refuse-{name}.json"
                 for name in ("below-t", "outsider", "repeated", "stale-tip")]
    required += [f"prover/{name}" for name in ("calls.tsv", "summary.txt")]
    return required


def _f7_limit(ctx, run: str, stem: str) -> str | None:
    """Why _record cannot run unchanged, or None when its whole non-rotation path applies.

    In particular, silently catching selected _record failures would weaken it.  Preflight its
    required layout and its explicit rc3/ERC-20 assumptions instead; when applicable, call it as-is
    and propagate every comparison it makes into this check's problems.
    """
    required = _f7_required(stem)
    missing = [rel for rel in required if not ctx.path(f"{run}/{rel}").is_file()]
    missing += [rel for rel in (checks_f7.DEPLOY_SCRIPT, checks_f7.TEST_ERC20)
                if not ctx.path(rel).is_file()]
    if missing:
        return "required _record inputs are absent: " + ", ".join(missing)
    if not _json(ctx, f"{run}/params.json").get("selectedToken"):
        return ("its non-rotation path contains ERC-20 schedule/test/log/README assertions, while this ETH run has "
                "no selectedToken")
    if "LEZ v0.4.0-rc3" not in _text(ctx, f"{run}/README.md"):
        return "it explicitly requires the README text 'LEZ v0.4.0-rc3', not final v0.4.0"
    return None


def _f7_lost(ctx, run: str, stem: str) -> list:
    """Files _f7_limit needs that this clone's HEAD holds in the record but the tree checked lacks: lost evidence,
    a failure (the ones the run never wrote stay a LIMIT)."""
    import subprocess
    from .core import ROOT
    git_dir = ctx.git_dir or ROOT
    lost = []
    for rel in _f7_required(stem):
        if ctx.path(f"{run}/{rel}").is_file():
            continue
        if subprocess.run(["git", "cat-file", "-e", f"HEAD:{run}/{rel}"], cwd=git_dir,
                          capture_output=True).returncode == 0:
            lost.append(rel)
    return lost


def _f7_record(ctx, run: str, stem: str, problems: list, lines: list) -> None:
    lost = _f7_lost(ctx, run, stem)
    if lost:
        problems.append(f"{run}: files of the committed record are missing: {', '.join(lost)}")
        return
    limit = _f7_limit(ctx, run, stem)
    if limit is not None:
        lines.append(f"LIMIT: checks_f7._record(ctx, run) was not applicable unchanged: {limit}; none of its "
                     "comparisons is claimed here (the independent roundtrip comparisons above still ran)")
        return
    try:
        record_lines = checks_f7._record(ctx, run)
    except CheckFailed as exc:
        problems.extend(f"checks_f7._record: {line}" for line in str(exc).splitlines())
    else:
        lines.extend(f"checks_f7._record: {line}" for line in record_lines)


def _attestations(ctx, run: str, meta: dict, t1: int, problems: list) -> tuple[int, int, int]:
    deployment_rel = f"{run}/zone/deployment.json"
    channel_rel = f"{run}/zone/channel-end.json"
    collector_rel = f"{run}/checkpoint/attestor.json"
    deployment = _json(ctx, deployment_rel)
    channel = _json(ctx, channel_rel)
    collector = _json(ctx, collector_rel)
    live = [_bytes(key).hex() for key in channel["accredited_keys"]]
    _same(problems, channel_rel, "distinct accredited keys", len(set(live)), len(live))
    key_hash = _key_set_hash(live, int(channel["posting_timeframe"]))

    paths = sorted(ctx.path(f"{run}/zone").glob("attestor-*/final.json"))
    finals = [(f"{run}/zone/{path.parent.name}/final.json", _json(ctx, f"{run}/zone/{path.parent.name}/final.json"))
              for path in paths]
    _expect(problems, bool(finals), f"{run}/zone: no attestor-*/final.json records")
    tips = [(int(final["tip_id"]), _bytes(final["tip_hash"]).hex(), _bytes(final["final_msg_id"]).hex())
            for _, final in finals]
    common_tip = tips[0] if tips else (t1, "", "")
    verified = 0
    final_keys = []
    for (rel, final), tip in zip(finals, tips):
        key = _bytes(final["channel_key"]).hex()
        final_keys.append(key)
        _expect(problems, key in live, f"{rel}: channel key is not accredited by {channel_rel}")
        _same(problems, rel, "deployment equals zone/deployment.json",
              _deployment_prefix(b"", final["deployment"]), _deployment_prefix(b"", deployment))
        _same(problems, rel, "key set equals channel-end accredited keys, in order",
              [_bytes(k).hex() for k in final["key_set"]], live)
        _same_hash(problems, rel, "recomputed channel key-set hash", key_hash, final["key_set_hash"])
        _same(problems, rel, "all attestors name one tip", tip, common_tip)
        _expect(problems, tip[0] >= t1, f"{rel}: attested tip {tip[0]} is below session B T1 {t1}")
        certified, signed = _attestation_verifies(
            deployment, key_hash, final, final["tip_hash"], final["final_msg_id"])
        _expect(problems, certified, f"{rel}: certificate does not verify")
        _expect(problems, signed, f"{rel}: attestation signature does not verify")
        verified += bool(certified and signed and key in live)
    _same(problems, f"{run}/zone/attestor-*/final.json", "distinct final channel keys",
          len(set(final_keys)), len(final_keys))

    used = collector["attestations"]
    used_keys = [_bytes(entry["channel_key"]).hex() for entry in used]
    _same(problems, collector_rel, "n equals the accredited key count", collector["n"], len(live))
    _same(problems, collector_rel, "collector key set equals channel-end, in order",
          [_bytes(k).hex() for k in collector["key_set"]], live)
    _same_hash(problems, collector_rel, "recomputed channel key-set hash", key_hash, collector["key_set_hash"])
    _same(problems, collector_rel, "deployment equals zone/deployment.json",
          _deployment_prefix(b"", collector["deployment"]), _deployment_prefix(b"", deployment))
    _same(problems, collector_rel, "t attestations selected", len(used), collector["t"])
    _expect(problems, 0 < collector["t"] <= collector["n"], f"{collector_rel}: invalid t/n threshold")
    _same(problems, collector_rel, "distinct selected channel keys", len(set(used_keys)), len(used_keys))
    _expect(problems, set(used_keys) <= set(live), f"{collector_rel}: selected key outside accredited set")
    by_key = {_bytes(final["channel_key"]).hex(): (rel, final) for rel, final in finals}
    selected = 0
    for entry in used:
        key = _bytes(entry["channel_key"]).hex()
        found = by_key.get(key)
        _expect(problems, found is not None, f"{collector_rel}: selected {key[:12]} has no final.json")
        if found is None:
            continue
        rel, final = found
        for field in ("attestation_key", "certificate", "channel_key", "signature"):
            _expect(problems, _same_hex(entry[field], final[field]),
                    f"{collector_rel}: selected {key[:12]} {field} differs from {rel}")
        _same(problems, collector_rel, f"selected {key[:12]} tip id", entry["tip_id"], final["tip_id"])
        selected += 1
    _same(problems, collector_rel, "selected attestations found among final.json", selected, len(used))
    _same(problems, collector_rel, "collector tip id is the common final tip", collector["tip_id"], common_tip[0])
    _same_hash(problems, collector_rel, "collector tip hash is the common final tip hash",
               common_tip[1], collector["tip_hash"])
    _same_hash(problems, collector_rel, "collector final message is the common final message",
               common_tip[2], collector["final_msg_id"])
    _same(problems, f"{run}/checkpoint/{Path(meta['_rel']).name}", "checkpoint tip equals common attested tip",
          meta["tip"], common_tip[0])
    return len(finals), verified, len(used)


def _burns(ctx, run: str, meta: dict, burns: dict, vault: dict, problems: list) -> bytes:
    leaves = []
    for position, burn in enumerate(burns["burns"]):
        _same(problems, f"{run}/checkpoint/burns.json", f"burn {position} index", burn["burn_index"], position)
        leaf = _burn_leaf(burns["config_id"], burn)
        _same_hash(problems, f"{run}/checkpoint/burns.json", f"burn {burn['burn_index']} leaf", leaf, burn["leaf"])
        leaves.append(leaf)
    root = _frontier_root(leaves)
    _same_hash(problems, f"{run}/checkpoint/burns.json", "recomputed frontier burn_root", root, burns["burn_root"])
    _same(problems, f"{run}/checkpoint/burns.json", "burn_count", burns["burn_count"], len(leaves))
    _same_hash(problems, meta["_rel"], "checkpoint burn_root equals recomputed frontier", root, meta["burn_root"])
    _same(problems, meta["_rel"], "burn_count", meta["burn_count"], len(leaves))
    _same_hash(problems, f"{run}/vault-checks.json", "burnRoot equals recomputed frontier", root, vault["burnRoot"])
    return root


def _proofs(ctx, run: str, meta: dict, releases: list[tuple[str, dict]], image_b: str, release_id: str,
            problems: list, require_release: str | None = None) -> int:
    params_rel = f"{run}/params.json"
    params = _json(ctx, params_rel)
    _expect(problems, _same_hex(params["checkpointImageIdB"], image_b),
            f"{params_rel}: checkpointImageIdB differs from expected image_b {image_b}")
    _expect(problems, _same_hex(params["releaseImageId"], release_id),
            f"{params_rel}: releaseImageId differs from expected release_id {release_id}")

    jobs = [("checkpoint", f"{run}/checkpoint/receipts", meta["_rel"], meta, image_b)]
    jobs += [(statement["name"], f"{run}/releases/receipts/release-{statement['name']}", rel, statement, release_id)
             for rel, statement in releases]
    verified = 0
    for name, receipt_dir, statement_rel, statement, image in jobs:
        seal_rel, journal_rel = f"{receipt_dir}/seal.hex", f"{receipt_dir}/journal.hex"
        seal, journal = _hex_file(ctx, seal_rel), _hex_file(ctx, journal_rel)
        _same(problems, journal_rel, "journal equals statement", journal, _bytes(statement["journal"]))
        ok, version, why = groth16.verify_seal(seal, _bytes(image), hashlib.sha256(journal).digest())
        _expect(problems, ok,
                f"{seal_rel}: Groth16 verification of {name} for expected image and journal failed: {why or version}")
        if require_release is not None:
            _expect(problems, version == require_release,
                    f"{seal_rel}: {name}'s seal is RISC Zero {version or 'unknown'}'s, not {require_release}'s")
        verified += bool(ok)
    _same(problems, f"{run}/checkpoint/receipts/journal.hex", "journal equals checkpoint meta",
          _hex_file(ctx, f"{run}/checkpoint/receipts/journal.hex"), _bytes(meta["journal"]))
    return verified


def _vault(ctx, run: str, meta: dict, burns: dict, releases: list[tuple[str, dict]], vault: dict,
           problems: list) -> None:
    manifest_rel = f"{run}/manifest.json"
    manifest = _json(ctx, manifest_rel)
    for stage in ("submit", "finalizeAttested", "release-0", "release-1"):
        mined = manifest["stages"].get(stage, [])
        _expect(problems, len(mined) == 1 and mined[0].get("status") == "0x1",
                f"{manifest_rel}: {stage} is not exactly one successful mined transaction (status 0x1)")
    checks_rel = f"{run}/vault-checks.json"
    _expect(problems, vault["burnRootAccepted"] is True, f"{checks_rel}: burn root was not accepted")
    _same_hash(problems, checks_rel, "finalState equals checkpoint new_state", vault["finalState"], meta["new_state"])
    paid_rows = vault["releases"]
    _same(problems, checks_rel, "one paid row per burn", len(paid_rows), len(burns["burns"]))
    for burn in burns["burns"]:
        matches = [(rel, statement) for rel, statement in releases
                   if statement["burn_index"] == burn["burn_index"]]
        _expect(problems, len(matches) == 1,
                f"{run}/releases: burn {burn['burn_index']} has {len(matches)} release statements, expected one")
        if len(matches) != 1:
            continue
        statement_rel, statement = matches[0]
        _same_hash(problems, statement_rel, "release burn root", statement["burn_root"], burns["burn_root"])
        _same_hash(problems, statement_rel, "release token equals burn token", statement["token"], burn["token"])
        _expect(problems, int(statement["amount"], 16) == int(burn["amount"], 16),
                f"{statement_rel}: release amount differs from burn {burn['burn_index']} amount")
        paid = [row for row in paid_rows if _same_hex(row["nullifier"], statement["nullifier"])]
        _expect(problems, len(paid) == 1,
                f"{checks_rel}: burn {burn['burn_index']} release nullifier paid {len(paid)} times, expected once")
        if len(paid) == 1:
            _same_hash(problems, checks_rel, f"burn {burn['burn_index']} paid recipient",
                       paid[0]["recipient"], statement["recipient"])
            amount, relay_fee = int(statement["amount"], 16), int(statement["relay_fee"], 16)
            fee = ETH_CHECKPOINT_FEES.get(amount) if int(statement["token"], 16) == 0 else None
            _expect(problems, fee is not None,
                    f"{statement_rel}: release amount {amount} is not an ETH denomination of the deploy's schedule")
            if fee is not None:
                _same(problems, checks_rel, f"burn {burn['burn_index']} paid wei (its amount less the relay fee and the "
                      "0.1% checkpoint fee)", int(paid[0]["paidWei"]), amount - relay_fee - fee)


def _journal_words(ctx, run: str, meta: dict, burns: dict, problems: list, prover=None) -> None:
    """The proven journal's 17 words (checkpoint-core journal.rs) against every record: chain, vault, configuration,
    floors, parent and new state, burn root and counts, sunset, the tip, n and t (as checks_zone.py holds rc3's).
    With `prover` (a post-F-1 record: a LEZ v0.4.1 zone runs the v0.4.0 checkpoint guests built after internal review
    F-1) the journal is 18 words, and word 17 is the checkpoint-fee recipient — twelve zero bytes then the address,
    as Crown.s.sol's _prover reads it — held to the given `prover` and to the record's own `prover` field, which
    FerrataVaultV040's three-argument submission takes from it."""
    rel = meta["_rel"]
    journal = _bytes(meta["journal"])
    count = 18 if prover is not None else 17
    words = _words(journal, count)
    _expect(problems, bool(words), f"{rel}: the journal is not {count} words")
    if not words:
        return
    identity, params = _json(ctx, f"{run}/identity.json"), _json(ctx, f"{run}/params.json")
    collector = _json(ctx, f"{run}/checkpoint/attestor.json")
    imports = sorted(burns.get("imports", []), key=lambda row: row["block"])
    imported = imports[-1]["leaf_count"] if imports else 0
    tip_rows = [ln.split("\t") for ln in (ctx.root / run / "checkpoint/blocks.tsv").read_text(encoding="utf-8").splitlines()]
    tip_row = next((r for r in tip_rows[1:] if r and r[0] == str(meta["tip"])), [])
    for name, got, want in (
            ("word 0, the checkpoint domain", words[0].hex(), CHECKPOINT_DOMAIN.hex()),
            ("words 1-3, chain, vault, configuration (the run's)", (_uint(words[1]), _address(words[2]), words[3].hex()),
             (int(identity["chainId"]), _hex32(identity["vault"]), _hex32(params["lezConfigId"]))),
            ("words 1-3 (the checkpoint record's)", (_uint(words[1]), _address(words[2]), words[3].hex()),
             (int(meta["evm_chain_id"]), _hex32(meta["vault"]), _hex32(meta["lez_config_id"]))),
            ("words 4-5, the floors (the run's)", (_uint(words[4]), _uint(words[5])),
             (int(params["nMin"]), int(params["tMin"]))),
            ("words 4-5, the floors (the checkpoint record's)", (_uint(words[4]), _uint(words[5])),
             (int(meta["n_min"]), int(meta["t_min"]))),
            ("word 6, the parent state (the vault's genesis)", words[6].hex(), _hex32(params["genesisState"])),
            ("word 6, the parent state (the record's)", words[6].hex(), _hex32(meta["parent_state"])),
            ("word 7, the new state", words[7].hex(), _hex32(meta["new_state"])),
            ("word 8, the burn root", words[8].hex(), _hex32(burns["burn_root"])),
            ("words 9-10, burns and imported leaves", (_uint(words[9]), _uint(words[10])),
             (len(burns["burns"]), int(meta["imported_leaf_count"]))),
            ("word 10, imported leaves (burns.json's last import)", _uint(words[10]), int(imported)),
            ("word 11, sunset", _uint(words[11]), int(bool(meta["sunset"]))),
            ("word 12, the echo nonce (zero under rule (B))", _uint(words[12]), 0),
            ("words 13-14, the tip (the collector's)", (_uint(words[13]), words[14].hex()),
             (int(collector["tip_id"]), _hex32(collector["tip_hash"]))),
            ("words 13-14, the tip (the checkpoint record's)", (_uint(words[13]), words[14].hex()),
             (int(meta["tip"]), _hex32(meta["tip_hash"]))),
            ("word 14, the tip's hash (blocks.tsv's row of the tip)", words[14].hex(),
             _hex32(tip_row[1]) if len(tip_row) > 1 else "no row"),
            ("words 15-16, n and t (the collector's)", (_uint(words[15]), _uint(words[16])),
             (int(collector["n"]), int(collector["t"]))),
            ("words 15-16, n and t (the checkpoint record's)", (_uint(words[15]), _uint(words[16])),
             (int(meta["n"]), int(meta["t"])))):
        _same(problems, rel, f"the proven journal's {name}", got, want)
    if prover is not None:
        _same(problems, rel, "word 17, the checkpoint-fee recipient (the prover the proof names)",
              words[17], bytes(12) + _bytes(prover))
        _expect(problems, _same_hex(meta.get("prover", ""), prover),
                f"{rel}: the record's prover field {_bytes(meta.get('prover', '')).hex()} is not the expected "
                f"prover {prover}")


def roundtrip(ctx, run, image_b, release_id, require_release=None, prover=None):
    """Recompute the v0.4.0 round trip for ``run`` and the two expected image ids (and, when given, the RISC Zero
    release every Groth16 seal must be of: the v0.4.0 run's are 3.1.0's). With ``prover``, the record is a post-F-1
    one (a LEZ v0.4.1 zone's: the checkpoint guests are v0.4.0's built after internal review F-1, and the journal has
    18 words, word 17 the checkpoint-fee recipient, which must be that address); without it the journal is 17 words,
    the pre-F-1 v0.4.0 record's, unchanged."""
    problems, lines = [], []
    burns_rel = f"{run}/checkpoint/burns.json"
    burns = _json(ctx, burns_rel)
    stem = f"zone-{burns['parent_tip']}-{burns['tip']}"
    meta = _json(ctx, f"{run}/checkpoint/{stem}.json")
    meta = dict(meta, _rel=f"{run}/checkpoint/{stem}.json")
    vault = _json(ctx, f"{run}/vault-checks.json")
    releases = _release_records(ctx, run)
    t1 = int(_json(ctx, f"{run}/lez/session-b/session-b.json")["tipT1"]["id"])

    final_count, final_verified, selected = _attestations(ctx, run, meta, t1, problems)
    root = _burns(ctx, run, meta, burns, vault, problems)
    proof_count = _proofs(ctx, run, meta, releases, image_b, release_id, problems, require_release)
    _journal_words(ctx, run, meta, burns, problems, prover)
    _vault(ctx, run, meta, burns, releases, vault, problems)
    _f7_record(ctx, run, stem, problems, lines)

    lines[:0] = [
        f"attestations: {final_verified}/{final_count} final certificates and signatures recomputed with Ed25519 over "
        f"zone/deployment.json and the channel's SHA-256 key-set hash; one tip at/above session-B T1 {t1}; {selected} "
        "distinct accredited attestations selected by checkpoint/attestor.json (t of n)",
        f"burns: recomputed {len(burns['burns'])} H(0x02 || BURN_TAG || fields) leaves and the depth-32 incremental "
        f"frontier root 0x{root.hex()}, bound to burns.json, checkpoint meta and vault-checks.json",
        f"proofs: {proof_count}/{len(releases) + 1} Groth16 seals verified with their selector's RISC Zero release "
        "against expected image ids and SHA-256 "
        "of their receipt journals; checkpoint/release journals equal their statements and params image ids are expected",
        "vault: submit/finalizeAttested/release-0/release-1 each have one 0x1 mined record; accepted burn root, final "
        "state equals new_state, and exactly one paid vault row per burn's release nullifier, paying the release's amount "
        "less its relay fee and the deploy's 0.1% checkpoint fee",
        f"journal: the proven journal's {18 if prover is not None else 17} words hold the run's chain, vault, "
        "configuration, floors, parent and new state, "
        "burn root and counts, sunset, tip and n/t against identity.json, params.json, attestor.json, burns.json (its "
        "burns and last import), blocks.tsv (the tip's row) and the checkpoint record (as checks_zone.py holds rc3's)"
        + (", and word 17 the checkpoint-fee recipient, as the given prover" if prover is not None else ""),
        "LIMIT: manifest/vault records are reconciled offline; their EVM calls and balance changes are not replayed",
        "LIMIT: signed tip identity and T1 height are checked, but LEZ ancestry/descendance is not independently rebuilt "
        "from zone blocks; native checkpoint/release execution and receipt-succinct.bin are not rerun/reparsed",
        "LIMIT: verifylib.sigs implements RFC 8032 verification but does not repeat ed25519-dalek verify_strict's "
        "small-order-key refusal",
    ]
    fail_if(problems, f"{run} v0.4.0 roundtrip records differ")
    return lines


@check(id="lez040-run-zone-bridge", family="record", mode="offline", tier="quick", rows=("RFP-022 F.7",), evidence=(310,),
       title="LEZ v0.4.0 four-sequencer bridge round trip rebuilt from its record",
       what="every final attestation certificate/signature and t-of-n selection, burn leaves/frontier, expected-image "
            "Groth16 checkpoint/release proofs, checkpoint/vault bindings and mined releases; F.7's generic record when "
            "it applies unchanged",
       against="the run's retained zone, checkpoint, release receipt, manifest and vault records; attestor-core/"
               "checkpoint-core encodings and verifylib's pure-Python Ed25519 and RISC Zero verifier",
       inputs=(RUN, checks_f7.DEPLOY_SCRIPT, checks_f7.TEST_ERC20))
def zone_v040_roundtrip(ctx):
    return roundtrip(ctx, RUN, IMAGE_B, RELEASE_ID, require_release="3.1.0")
