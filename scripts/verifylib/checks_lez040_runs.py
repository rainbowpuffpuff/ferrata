"""Offline re-checks of the recorded LEZ v0.4.0 zone runs.

The standalone block, transaction and receipt figures are decoded here, independently of the
run's checker.  The four-sequencer inscription totals are likewise counted directly from the
node answers before the run's own summary program is asked to regenerate its JSON.  The vote
runs' keys, stakes, votes and channel parameters come from their command logs and channel JSON.
In every case the README is a second statement of the records' figures, never their source.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
import tempfile
from pathlib import Path

from . import lez040
from .core import CheckFailed, Skipped, check, command, fail_if, run_script
from .history import resolve  # ids recorded before the history rewrite, read at the commits that replaced them

STANDALONE = "e2e/runs/zone-v040-standalone-1"
FOUR_KEYS = "e2e/runs/zone-v040-four-keys-1"
VOTE_1 = "e2e/runs/zone-v040-vote-1"
VOTE_2 = "e2e/runs/zone-v040-vote-2"
STANDALONE_README = f"{STANDALONE}/README.md"
FOUR_KEYS_README = f"{FOUR_KEYS}/README.md"
FACTS = f"{STANDALONE}/facts.json"
STANDALONE_LOG = f"{STANDALONE}/run.log"
PRIVATE_LOG = f"{STANDALONE}/logs/private.log"
SEQUENCER_LOG = f"{STANDALONE}/logs/sequencer.log"
INSCRIPTIONS = f"{FOUR_KEYS}/inscriptions.json"
CHANNEL = f"{FOUR_KEYS}/answers/channel.json"
DEPLOYMENT = f"{FOUR_KEYS}/deployment-settings.yaml"
DEPLOYMENT_SHA256 = f"{FOUR_KEYS}/deployment-settings.sha256"
ATTEST_RUN = f"{FOUR_KEYS}/attest-run.txt"
ZONE_LOG = f"{FOUR_KEYS}/zone.log"
CKPT_DATA = "checkpoint/crates/checkpoint-core/tests/data/zone-v040-four-keys-1/blocks.hex"  # the v0.4.0 parser's test data
ANSWER_BLOCKS = f"{FOUR_KEYS}/answers/blocks"
STANDALONE_CHECKER = "checkpoint/attestor/check_zone_v040.py"
VOTE_CHECKER = STANDALONE_CHECKER
INSCRIPTION_TOOL = "checkpoint/attestor/zone_inscriptions.py"
IMAGE_RECORDS = "docs/port-v0.4.0/image-ids"
LEZ_TAGS = "docs/port-v0.4.0/lez-tags.json"
CHANNEL_ID = "01" * 32


def _text(ctx, rel: str) -> str:
    return ctx.path(rel).read_text(encoding="utf-8")


def _json(ctx, rel: str):
    return json.loads(_text(ctx, rel))


def _same(problems: list, source: str, name: str, actual, stated) -> None:
    if actual != stated:
        problems.append(f"{source}: {name}: re-derived {actual!r}, recorded/stated {stated!r}")


def _fragment(problems: list, source: str, text: str, name: str, fragment: str) -> None:
    if fragment not in text:
        problems.append(f"{source}: {name} {fragment!r} is absent or differs")


def _pattern(problems: list, source: str, text: str, name: str, pattern: str) -> None:
    if re.search(pattern, text) is None:
        problems.append(f"{source}: {name} does not match the records (expected /{pattern}/)")


def _receipt(record: dict) -> dict:
    """The decoder's flat receipt, compared field by field with the run's nested JSON form."""
    if not isinstance(record, dict) or set(record) != {"success", "fee"}:
        return {"malformed": record}
    fee = record["fee"]
    if not isinstance(fee, dict):
        return {"malformed": record}
    return {"success": record["success"], **{key: fee.get(key) for key in
            ("gas_exec", "gas_stor", "fee_base", "tip", "refund")}}


def _short_account(account: str) -> str:
    prefix, _, address = account.partition("/")
    return f"{prefix}/{address[:8]}…{address[-4:]}"


def _standalone_run_figures(text: str) -> dict:
    """Figures printed by the standalone driver (the receipt JSON is parsed, not sought as text)."""
    patterns = {
        "first": r"standalone sequencer up: block (\d+) after (\d+) s",
        "last": r"standalone sequencer at block (\d+) after (\d+) s",
        "transfer": r"public transfer (\S+) -> (\S+) \((\d+)\): ([0-9a-f]{64})",
        "private": r"private transfer (\S+) -> (\S+) \((\d+)\), proven and sent in (\d+) s: ([0-9a-f]{64})",
        "deploy": (r"deployed (\S+) \(image id ([0-9a-f]{64}), (\d+) bytes\) at header (\S+) with "
                   r"(\d+) segments in (\d+) s"),
    }
    out = {}
    for name, pattern in patterns.items():
        match = re.search(pattern, text)
        if match:
            out[name] = match.groups()
    for name, prefix in (("transfer_receipt", "receipt: "),
                         ("private_receipt", "private transfer's receipt: ")):
        line = next((line for line in text.splitlines() if re.search(r"\] " + re.escape(prefix), line)), None)
        if line is not None:
            try:
                out[name] = json.loads(line.split(prefix, 1)[1])
            except json.JSONDecodeError:
                pass
    return out


def _standalone_records(ctx, run: str = STANDALONE, tag: str = "v0.4.0", lez_tags: str = LEZ_TAGS,
                        image_records: str | None = IMAGE_RECORDS, checker_argv: tuple = ()) -> dict:
    """The standalone zone run's figures, re-derived from its records (v0.4.0's and v0.4.1's zone-v040.sh runs alike):
    every saved Borsh block decoded and its hash recomputed, the public and private transactions and their receipts,
    the shared whole gas price, the wallet's and the sequencer's own lines, the LEZ tag, and the README held to all of
    it.  Raises CheckFailed naming every difference; returns the figures the caller's result lines name.
    `image_records` None: a run that deployed no program (its facts must not name one, and no build record is read);
    `checker_argv`: extra arguments for the run's own checker (a tag it must hold the record to)."""
    problems = []
    facts_rel, readme_rel, log_rel = f"{run}/facts.json", f"{run}/README.md", f"{run}/run.log"
    private_rel, sequencer_rel = f"{run}/logs/private.log", f"{run}/logs/sequencer.log"
    facts = _json(ctx, facts_rel)
    readme = _text(ctx, readme_rel)
    run_text = _text(ctx, log_rel)
    printed = _standalone_run_figures(run_text)
    blocks = {}
    block_paths = sorted(ctx.path(f"{run}/blocks").glob("block-*.json"))
    if not block_paths:
        problems.append(f"{run}/blocks: no block-N.json records")
    for path in block_paths:
        match = re.fullmatch(r"block-(\d+)\.json", path.name)
        if match is None:
            continue
        number = int(match.group(1))
        rel = f"{run}/blocks/{path.name}"
        try:
            raw = base64.b64decode(json.loads(path.read_text(encoding="utf-8")), validate=True)
            block = lez040.decode_block(raw)  # decode_block's Reader.finish requires every byte consumed
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            problems.append(f"{rel}: does not decode as base64/Borsh: {error}")
            continue
        blocks[number] = block
        _same(problems, rel, "block_id", block["header"]["block_id"], number)
        if not block["hash_ok"]:
            problems.append(f"{rel}: recomputed block hash {block['computed_hash'].hex()} differs from "
                            f"{block['header']['hash'].hex()}")

    transfer_block_number = int(facts["transfer_block"])
    transfer_block = blocks.get(transfer_block_number)
    transfer = receipt = None
    transfer_index = None
    if transfer_block is None:
        problems.append(f"{facts_rel}: transfer_block {transfer_block_number} has no decoded block record")
    else:
        matches = [(i, tx) for i, tx in enumerate(transfer_block["transactions"])
                   if tx["hash"].hex() == facts["transfer_tx"]]
        _same(problems, facts_rel, "transfer_tx occurrences in its block", len(matches), 1)
        if len(matches) == 1:
            transfer_index, transfer = matches[0]
            if transfer_index < len(transfer_block["receipts"]):
                receipt = transfer_block["receipts"][transfer_index]
                _same(problems, facts_rel, "transfer_receipt field by field", _receipt(facts["transfer_receipt"]), receipt)
            else:
                problems.append(f"{facts_rel}: transfer transaction {transfer_index} has no receipt in block "
                                f"{transfer_block_number}")
    gas_used = fee_base = None
    if transfer is not None and receipt is not None:
        _same(problems, facts_rel, "public storage gas is serialized transaction length including enum tag",
              len(transfer["raw"]), receipt["gas_stor"])
        gas_used = receipt["gas_exec"] + receipt["gas_stor"]
        fee_base = receipt["fee_base"]
        quotient, remainder = divmod(fee_base, gas_used) if gas_used else (None, fee_base)
        if not gas_used or remainder:
            problems.append(f"{facts_rel}: public fee_base {fee_base} is not a whole-number price times gas {gas_used}")
        else:
            private = _receipt(facts["private_receipt"])
            expected_private_fee = quotient * (private["gas_exec"] + private["gas_stor"])
            _same(problems, facts_rel, "private fee_base at the public transaction's whole gas price",
                  expected_private_fee, private["fee_base"])

    # The wallet's private.log is truncated during its enormous transaction dump after naming the transaction.  The
    # driver wrote the sequencer receipt to run.log; binding that separate record is the most this run can support.
    private_log = _text(ctx, private_rel)
    _fragment(problems, private_rel, private_log, "wallet transaction hash",
              f"Transaction hash is {facts['private_tx']}")
    _same(problems, log_rel, "private transaction hash", printed.get("private", (None,) * 5)[4],
          facts["private_tx"])
    _same(problems, log_rel, "private receipt as printed by the driver", printed.get("private_receipt"),
          facts["private_receipt"])
    _same(problems, log_rel, "public receipt as printed by the driver", printed.get("transfer_receipt"),
          facts["transfer_receipt"])

    # All build records must agree on the named program, so a second build cannot silently supply a different binary.
    image_rows = []
    if image_records is not None:
        for path in sorted(ctx.path(image_records).glob("*/ids.tsv")):
            for row in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")), delimiter="\t"):
                if row.get("name") == "ferrata_rebate":
                    image_rows.append((path, row))
        if not image_rows:
            problems.append(f"{image_records}/*/ids.tsv: no ferrata_rebate row")
    deployed = facts.get("program_deploy")
    if image_records is not None and deployed is None:
        problems.append(f"{facts_rel}: no program_deploy record")
    if image_records is None and deployed is not None:
        problems.append(f"{facts_rel}: names a program_deploy, but the caller gave no image-id records to check it "
                        "against")
        deployed = None
    # deployed is None here when facts.json names no program_deploy (the problem above): there is no record to
    # compare the build records' rows with, so the loop is skipped and that problem is the one reported.
    if deployed is not None:
        for path, row in image_rows:
            rel = str(path.relative_to(ctx.root))
            _same(problems, rel, "ferrata_rebate image_id", deployed["image_id"], row["image_id"].removeprefix("0x"))
            _same(problems, rel, "ferrata_rebate sha256_bin", deployed["sha256"], row["sha256_bin"])
    tags = _json(ctx, lez_tags)
    _same(problems, facts_rel, f"LEZ {tag} tag and commit", facts["lez"],
          f"{tag} {tags['tags'][tag]['commit']}")

    # The sequencer's own publication lines independently bound the first and last heights named by facts/run.log;
    # its startup JSON also carries the finality depth and lack of exit delay stated in the README's first table row.
    sequencer_text = _text(ctx, sequencer_rel)
    published = [int(n) for n in re.findall(r"Publishing block block_id=(\d+)\b", sequencer_text)]
    channel_params = {}
    config_match = re.search(r"Starting with config config=(\{.*\}) channel_signing_key_file=", sequencer_text)
    if config_match is None:
        problems.append(f"{sequencer_rel}: startup config JSON absent")
    else:
        try:
            channel_params = json.loads(config_match.group(1))["genesis"]["channel_params"]
        except (ValueError, KeyError, TypeError) as error:
            problems.append(f"{sequencer_rel}: startup channel params do not parse: {error}")
    if channel_params:
        _fragment(problems, readme_rel, readme, "finality depth and no exit delay",
                  f"finality_depth {channel_params.get('finality_depth')}, no exit_delay")
        if "exit_delay" in channel_params:
            problems.append(f"{sequencer_rel}: exit_delay is present although {readme_rel} says there is none")
    if published:
        _same(problems, sequencer_rel, "contiguous published heights", published,
              list(range(min(published), max(published) + 1)))
        _same(problems, facts_rel, "first/last standalone heights",
              (facts["standalone_first_height"], facts["standalone_last_height"]),
              (min(published), max(published)))
    else:
        problems.append(f"{sequencer_rel}: no published block heights")
    _same(problems, log_rel, "first height", printed.get("first", (None, None))[0],
          str(facts["standalone_first_height"]))
    _same(problems, log_rel, "last height", printed.get("last", (None, None))[0],
          str(facts["standalone_last_height"]))
    if printed.get("transfer"):
        _same(problems, log_rel, "public transfer accounts/hash",
              (printed["transfer"][0], printed["transfer"][1], printed["transfer"][3]),
              (facts["test_account"], facts["new_account"], facts["transfer_tx"]))
    if printed.get("private"):
        _same(problems, log_rel, "private transfer accounts",
              (printed["private"][0], printed["private"][1]), (facts["test_account"], facts["private_account"]))
        _same(problems, facts_rel, "private_seconds", int(printed["private"][3]), facts["private_seconds"])
    if printed.get("deploy") and deployed is not None:
        _same(problems, log_rel, "deployed program/header/image/segments/seconds",
              (printed["deploy"][0], printed["deploy"][1], printed["deploy"][3], int(printed["deploy"][4]),
               int(printed["deploy"][5])),
              (deployed["elf"], deployed["image_id"], deployed["header"], deployed["segments"], deployed["seconds"]))

    # Hold the README to figures rebuilt above, including its thousands separators and abbreviated account ids.
    public = facts["transfer_receipt"]["fee"]
    private = facts["private_receipt"]["fee"]
    first_seconds = printed.get("first", (None, "?"))[1]
    last_seconds = printed.get("last", (None, "?"))[1]
    _fragment(problems, readme_rel, readme, "standalone heights and seconds",
              f"block {facts['standalone_first_height']} {first_seconds} s after start, block "
              f"{facts['standalone_last_height']} after {last_seconds} s")
    _fragment(problems, readme_rel, readme, "test account", _short_account(facts["test_account"]))
    transfer_amount = printed.get("transfer", (None, None, "?"))[2]
    _fragment(problems, readme_rel, readme, "public transfer amount", f"A public transfer of {int(transfer_amount):,}")
    _same(problems, facts_rel, "new account balance", facts["new_account_view"],
          f"Balance {transfer_amount}, nonce 0 ")
    _fragment(problems, readme_rel, readme, "public receipt",
              f"`success: true`; storage gas {public['gas_stor']:,} bytes, base fee {public['fee_base']:,}; "
              f"the new account holds {int(transfer_amount):,}")
    private_amount = printed.get("private", (None, None, "?"))[2]
    _fragment(problems, readme_rel, readme, "private transfer amount and seconds",
              f"A transfer of {int(private_amount):,} into a new private account")
    _fragment(problems, readme_rel, readme, "private receipt and seconds",
              f"proven and sent in {facts['private_seconds']} s; receipt `success: true`, execution gas "
              f"{private['gas_exec']:,}, storage gas {private['gas_stor']:,} bytes")
    _fragment(problems, readme_rel, readme, "private base fee", f"base fee {private['fee_base']:,}")
    if deployed is not None:
        _fragment(problems, readme_rel, readme, "deployment header/segments/seconds",
                  f"header `{_short_account(deployed['header'])}`, {deployed['segments']} segments, "
                  f"{deployed['seconds']} s")
    if image_rows and deployed is not None:
        binary_bytes = {int(row["bytes_bin"]) for _, row in image_rows}
        if len(binary_bytes) == 1:
            size = binary_bytes.pop()
            _fragment(problems, readme_rel, readme, "program binary size", f"{size:,} bytes")
            if printed.get("deploy"):
                _same(problems, image_records, "program binary size as printed by the driver",
                      int(printed["deploy"][2]), size)

    rc, output = run_script(ctx, ["python3", "-I", STANDALONE_CHECKER, *checker_argv, run])
    if rc != 0:
        problems.append(f"{STANDALONE_CHECKER}: exit status {rc}: {' | '.join(output[-8:])}")
    fail_if(problems, f"standalone LEZ {tag} run records differ")
    return {"facts": facts, "blocks": blocks, "transfer": transfer, "receipt": receipt, "public": public,
            "private": private, "price": fee_base // gas_used, "gas_used": gas_used, "fee_base": fee_base,
            "printed": printed, "channel_params": channel_params, "sequencer_text": sequencer_text}


@check(id="lez040-run-standalone", family="record", mode="offline", rows=(), evidence=(303,),
       title="The standalone v0.4.0 public/private transfers, decoded receipts and deployed rebate program",
       what="every saved Borsh block and hash; the public transaction, receipt and storage-size fee; the shared gas "
            "price and private fee; wallet/sequencer log lines; image id, binary digest, LEZ commit and README table",
       against="blocks/block-*.json, facts.json, run.log, logs/private.log and logs/sequencer.log, the v0.4.0 image-id "
               "and tag records, the run README, and checkpoint/attestor/check_zone_v040.py",
       inputs=(STANDALONE_README, FACTS, STANDALONE_LOG, PRIVATE_LOG, SEQUENCER_LOG,
               f"{STANDALONE}/blocks", IMAGE_RECORDS, LEZ_TAGS, STANDALONE_CHECKER))
def standalone(ctx):
    figures = _standalone_records(ctx)
    facts, private, receipt, transfer = (figures["facts"], figures["private"], figures["receipt"],
                                         figures["transfer"])
    return [f"{len(figures['blocks'])} saved blocks decode completely, ids equal filenames and recomputed hashes match; "
            f"transfer {facts['transfer_tx'][:12]}… in block {facts['transfer_block']}: receipt equals facts.json, "
            f"storage gas {receipt['gas_stor']} = {len(transfer['raw'])} serialized bytes including enum tag",
            f"gas price p = {figures['price']}: public {figures['gas_used']} gas -> {figures['fee_base']} base fee; "
            f"private {private['gas_exec']} + {private['gas_stor']} gas -> {private['fee_base']} base fee",
            f"{PRIVATE_LOG} names the private hash; its receipt is not in that truncated log but equals the JSON in "
            f"{STANDALONE_LOG}; ferrata_rebate image id and binary SHA-256 equal every build record; "
            f"{STANDALONE_CHECKER} exits 0"]


def _read_node_blocks(ctx) -> list:
    blocks = []
    for path in sorted(ctx.path(ANSWER_BLOCKS).glob("*.json")):
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, list):
            raise CheckFailed(f"{path.relative_to(ctx.root)}: node block answer is not a JSON list")
        blocks.extend(value)
    return sorted(blocks, key=lambda block: block["header"]["slot"])


def _channel_inscriptions(node_blocks: list) -> list:
    """Independent walk of Mantle operations: [(slot, signer)], without importing the run's summarizer."""
    found = []
    for block in node_blocks:
        for transaction in block.get("transactions") or []:
            for operation in (transaction.get("mantle_tx") or {}).get("ops") or []:
                if operation.get("opcode") != 0x11:
                    continue
                payload = operation.get("payload") or {}
                if str(payload.get("channel_id", "")).lower().removeprefix("0x") != CHANNEL_ID:
                    continue
                found.append((block["header"]["slot"],
                              str(payload.get("signer", "")).lower().removeprefix("0x")))
    return found


def _sequencers(zone_log: str) -> dict:
    return {key: f"seq-{number}" for number, key in
            re.findall(r"seq-(\d+) set up: ([0-9a-f]{64})\b", zone_log)}


def _summarize_inscriptions(found: list, names: dict) -> tuple:
    per, turns = {}, []
    for slot, signer in found:
        who = names.get(signer, signer[:16])
        per[who] = per.get(who, 0) + 1
        if turns and turns[-1]["sequencer"] == who:
            turns[-1]["inscriptions"] += 1
            turns[-1]["toSlot"] = slot
        else:
            turns.append({"sequencer": who, "inscriptions": 1, "fromSlot": slot, "toSlot": slot})
    return per, turns


@check(id="lez040-run-four-keys", family="record", mode="offline", rows=(), evidence=(303,),
       title="The four-key v0.4.0 zone's 107 inscriptions, V2 node settings and ordered-actors refusal",
       what="node blocks and channel inscription totals counted independently; per-sequencer counts and turns; the "
            "summary regenerated by its own tool; channel parameters, deployment digest/schema, refusal and README",
       against="answers/blocks/*.json, answers/channel.json, zone.log, inscriptions.json, deployment-settings.yaml "
               "and .sha256, attest-run.txt, the run README, and checkpoint/attestor/zone_inscriptions.py",
       inputs=(FOUR_KEYS_README, INSCRIPTIONS, CHANNEL, DEPLOYMENT, DEPLOYMENT_SHA256, ATTEST_RUN, ZONE_LOG,
               ANSWER_BLOCKS, INSCRIPTION_TOOL, CKPT_DATA))
def four_keys(ctx):
    problems = []
    readme = _text(ctx, FOUR_KEYS_README)
    committed = _json(ctx, INSCRIPTIONS)
    channel = _json(ctx, CHANNEL)
    node_blocks = _read_node_blocks(ctx)
    found = _channel_inscriptions(node_blocks)
    names = _sequencers(_text(ctx, ZONE_LOG))
    per, turns = _summarize_inscriptions(found, names)
    _same(problems, INSCRIPTIONS, "nodeBlocks counted from answers", len(node_blocks), committed["nodeBlocks"])
    _same(problems, INSCRIPTIONS, "channel inscriptions counted from answers", len(found), committed["inscriptions"])
    _same(problems, INSCRIPTIONS, "perSequencer counted from answers", per, committed["perSequencer"])
    _same(problems, INSCRIPTIONS, "turns counted from answers", turns, committed["turns"])

    # The LEZ blocks inside the inscriptions, read with LEZ v0.4.0's layout (scripts/verifylib/lez040.py): each decodes
    # whole, its hash recomputes, the ids run 1, 2, ... and each names the previous block's hash. This is the layout
    # the checkpoint's own LEZ parser (rc1's, checkpoint-core) does not read yet (attest-run.txt).
    inscribed = []
    for block in node_blocks:
        for transaction in block.get("transactions") or []:
            for operation in (transaction.get("mantle_tx") or {}).get("ops") or []:
                payload = operation.get("payload") or {}
                if operation.get("opcode") == 0x11 and \
                        str(payload.get("channel_id", "")).lower().removeprefix("0x") == CHANNEL_ID:
                    try:
                        inscribed.append(lez040.decode_block(bytes.fromhex(str(payload.get("inscription", "")))))
                    except ValueError as error:
                        problems.append(f"{ANSWER_BLOCKS}: an inscribed LEZ block (slot {block['header']['slot']}) "
                                        f"does not decode with LEZ v0.4.0's layout: {error}")
    inscription_hex = []
    for block in node_blocks:
        for transaction in block.get("transactions") or []:
            for operation in (transaction.get("mantle_tx") or {}).get("ops") or []:
                payload = operation.get("payload") or {}
                if operation.get("opcode") == 0x11 and \
                        str(payload.get("channel_id", "")).lower().removeprefix("0x") == CHANNEL_ID:
                    inscription_hex.append(str(payload.get("inscription", "")).lower())
    if not ctx.path(CKPT_DATA).is_file():
        problems.append(f"{CKPT_DATA}: checkpoint-core's v0.4.0 parser test data is missing")
    else:
        test_data = [ln.strip().lower() for ln in _text(ctx, CKPT_DATA).splitlines() if ln.strip()]
        if test_data != inscription_hex:
            problems.append(f"{CKPT_DATA}: checkpoint-core's v0.4.0 test data is not the run's {len(inscription_hex)} "
                            f"inscriptions in order ({len(test_data)} lines)")
    for index, lez_block in enumerate(inscribed):
        header = lez_block["header"]
        if not lez_block["hash_ok"]:
            problems.append(f"{ANSWER_BLOCKS}: inscribed LEZ block {header['block_id']}: its hash does not recompute")
        if header["block_id"] != index + 1:
            problems.append(f"{ANSWER_BLOCKS}: inscribed LEZ block {index + 1} of the channel has id {header['block_id']}")
        previous = inscribed[index - 1]["header"]["hash"] if index else bytes(32)
        if header["prev_block_hash"] != previous:
            problems.append(f"{ANSWER_BLOCKS}: inscribed LEZ block {header['block_id']} does not name the previous "
                            "block's hash")

    scratch = ctx.root / ".scratch" / "verify-lez040-runs"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="four-keys-", dir=scratch) as temporary:
        regenerated_path = Path(temporary) / "inscriptions.json"
        rc, output = run_script(ctx, ["python3", "-I", INSCRIPTION_TOOL, FOUR_KEYS,
                                     "--out", str(regenerated_path)])
        if rc != 0 or not regenerated_path.is_file():
            problems.append(f"{INSCRIPTION_TOOL}: exit status {rc}: {' | '.join(output[-8:])}")
        else:
            regenerated = json.loads(regenerated_path.read_text(encoding="utf-8"))
            if regenerated != committed:
                problems.append(f"{INSCRIPTIONS}: differs from JSON regenerated by {INSCRIPTION_TOOL}; "
                                f"regenerated summary {regenerated.get('nodeBlocks')} blocks/"
                                f"{regenerated.get('inscriptions')} inscriptions/{regenerated.get('perSequencer')}")

    _pattern(problems, FOUR_KEYS_README, readme, "inscription/node/per-sequencer counts and turns",
             rf"{len(found)} channel inscriptions in the node's {len(node_blocks)} final blocks, "
             rf"seq-0 {per.get('seq-0')}\s+\(two turns\), seq-3 {per.get('seq-3')}, "
             rf"seq-2 {per.get('seq-2')}, seq-1 {per.get('seq-1')}, in five consecutive turns")
    _same(problems, FOUR_KEYS_README, "number of turns (the README's five)", len(turns), 5)
    _pattern(problems, FOUR_KEYS_README, readme, "channel threshold/timeframe/timeout",
             rf"configuration threshold\s+{channel['configuration_threshold']}, posting timeframe "
             rf"{channel['posting_timeframe']} slots, posting timeout {channel['posting_timeout']}")

    yaml_bytes = ctx.path(DEPLOYMENT).read_bytes()
    digest = hashlib.sha256(yaml_bytes).hexdigest()
    stated_digest = _text(ctx, DEPLOYMENT_SHA256).strip()
    _same(problems, DEPLOYMENT_SHA256, "deployment-settings.yaml SHA-256", digest, stated_digest)
    yaml_text = yaml_bytes.decode("utf-8")
    _pattern(problems, DEPLOYMENT, yaml_text, "era zero's V2 schema tag", r"(?m)^eras:\n\s+0:\s+!V2\s*$")
    _fragment(problems, FOUR_KEYS_README, readme, "deployment schema statement", "V2 era schema")

    refusal = 'block 2: parser refused it: NotStrictlyOrdered { what: "actors" }'
    _fragment(problems, ATTEST_RUN, _text(ctx, ATTEST_RUN), "rc3 parser refusal", refusal)
    _fragment(problems, FOUR_KEYS_README, readme, "quoted rc3 parser refusal", refusal)
    fail_if(problems, "four-key LEZ v0.4.0 run records differ")
    return [f"answers: {len(node_blocks)} node blocks and {len(found)} channel inscriptions counted directly; "
            f"per sequencer {per}; {len(turns)} turns; {INSCRIPTION_TOOL} regenerates inscriptions.json exactly",
            f"channel: threshold {channel['configuration_threshold']}, posting timeframe "
            f"{channel['posting_timeframe']}, timeout {channel['posting_timeout']}; deployment SHA-256 {digest[:12]}… "
            "and era 0 !V2; all figures stated by the README",
            f"{len(inscribed)} inscribed LEZ blocks read with LEZ v0.4.0's layout: ids 1-{len(inscribed)}, each hash "
            f"recomputed and chained, {sum(len(b['transactions']) for b in inscribed)} transactions, "
            f"{sum(len(b['receipts']) for b in inscribed)} receipts; checkpoint-core's v0.4.0 parser test data "
            f"({CKPT_DATA}) is these inscriptions byte for byte" if ctx.path(CKPT_DATA).is_file() else
            f"{sum(len(b['receipts']) for b in inscribed)} receipts",
            f"{ATTEST_RUN}: {refusal}"]


def _vote_inputs(run: str) -> tuple:
    return (f"{run}/README.md", f"{run}/facts.json", f"{run}/channel-four-keys.json",
            f"{run}/channel-after-vote.json", f"{run}/run.log", f"{run}/logs/stake.log",
            f"{run}/logs/vote.log", f"{run}/logs/unstake.log", f"{run}/logs/wallet.log",
            f"{run}/logs/seq-0.log", *(f"{run}/logs/setup-{i}.log" for i in range(4)), VOTE_CHECKER)


def _channel_params(text: str) -> dict:
    """The integer fields of one Rust-displayed ChannelParams value."""
    match = re.search(r"ChannelParams \{([^{}]*)\}", text)
    if match is None:
        return {}
    return {key: int(value) for key, value in re.findall(r"(\w+): (\d+)", match.group(1))}


def _vote_records(text: str) -> list:
    """The three command records as (requested parameters, vote block, outcome), in log order."""
    pattern = re.compile(r"(?m)^Voting for (ChannelParams \{[^\n]+\}): ([0-9a-f]{64})\n"
                         r"Included in block (\d+)\n([^\n]+)$")
    return [(_channel_params(match.group(1)), match.group(2), int(match.group(3)), match.group(4))
            for match in pattern.finditer(text)]


def _stake_records(text: str) -> list:
    pattern = re.compile(r"(?m)^Staking (\d+) from (\S+) into (\S+): ([0-9a-f]{64})\n"
                         r"Included in block (\d+)$")
    return [(int(match.group(1)), match.group(2), match.group(3), match.group(4), int(match.group(5)))
            for match in pattern.finditer(text)]


def _setup_keys(ctx, run: str, problems: list) -> list:
    """Keys read from setup-N.log, cross-checked against the driver's surviving setup lines."""
    keys = []
    for i in range(4):
        rel = f"{run}/logs/setup-{i}.log"
        found = re.findall(r"(?m)^\s*channel signing public key\s+([0-9a-f]{64})\s*$", _text(ctx, rel))
        _same(problems, rel, "channel signing key occurrence count", len(found), 1)
        keys.append(found[0] if len(found) == 1 else None)
    run_rel = f"{run}/run.log"
    printed = {int(i): key for i, key in re.findall(r"seq-(\d+) set up: channel key ([0-9a-f]{64})\b",
                                                    _text(ctx, run_rel))}
    for i, key in enumerate(keys):
        if key is not None:
            _same(problems, run_rel, f"seq-{i} setup key", printed.get(i), key)
    return keys


def _genesis_params(ctx, run: str, problems: list) -> dict:
    rel = f"{run}/logs/seq-0.log"
    text = _text(ctx, rel)
    match = re.search(r"Starting with config config=(\{.*\}) channel_signing_key_file=", text)
    if match is None:
        problems.append(f"{rel}: startup config JSON absent")
        return {}
    try:
        genesis = json.loads(match.group(1))["genesis"]
        params = genesis["channel_params"]
    except (ValueError, KeyError, TypeError) as error:
        problems.append(f"{rel}: genesis channel params do not parse: {error}")
        return {}
    if "exit_delay" in params or "exit_delay" in genesis:
        problems.append(f"{rel}: exit_delay is present in the zone genesis; LEZ v0.4.0 uses L1 finality instead")
    return params


def _vote_common(ctx, run: str, checker_gap: str = "", checker_argv: tuple = ()) -> tuple:
    """Re-derive the common vote records; the final result lines are made by each run's wrapper.  `checker_argv`:
    extra arguments for the run's own checker (a tag it must hold the record to)."""
    problems = []
    facts = _json(ctx, f"{run}/facts.json")
    readme = _text(ctx, f"{run}/README.md")
    flat_readme = " ".join(readme.split())
    before = _json(ctx, f"{run}/channel-four-keys.json")
    after = _json(ctx, f"{run}/channel-after-vote.json")
    keys = _setup_keys(ctx, run, problems)
    key_set = set(keys)
    _same(problems, f"{run}/run.log and setup logs", "four distinct setup keys", len(key_set), 4)
    _same(problems, f"{run}/facts.json", "channel_keys in setup order", facts.get("channel_keys"), keys)

    expected_keys = sorted(key for key in keys if key is not None)
    _same(problems, f"{run}/channel-four-keys.json", "four accredited setup keys",
          sorted(before.get("accredited_keys") or []), expected_keys)
    _same(problems, f"{run}/channel-after-vote.json", "same four accredited setup keys",
          sorted(after.get("accredited_keys") or []), expected_keys)
    _same(problems, f"{run}/channel-four-keys.json", "configuration_threshold before vote",
          before.get("configuration_threshold"), 3)
    _same(problems, f"{run}/channel-after-vote.json", "configuration_threshold after vote",
          after.get("configuration_threshold"), before.get("configuration_threshold"))
    _same(problems, f"{run}/channel-four-keys.json", "posting_timeframe before vote",
          before.get("posting_timeframe"), 60)
    _same(problems, f"{run}/channel-four-keys.json", "posting_timeframe in facts",
          facts.get("posting_timeframe_before"), before.get("posting_timeframe"))
    _same(problems, f"{run}/channel-after-vote.json", "posting_timeframe after third vote",
          after.get("posting_timeframe"), 90)
    _same(problems, f"{run}/facts.json", "posting_timeframe_voted",
          facts.get("posting_timeframe_voted"), after.get("posting_timeframe"))
    _same(problems, f"{run}/facts.json", "bedrock_took_params", facts.get("bedrock_took_params"), True)
    for i, expected in enumerate((60, 60, 90), 1):
        _same(problems, f"{run}/facts.json", f"channel posting timeframe after vote {i}",
              facts.get(f"channel_posting_timeframe_after_vote_{i}"), str(expected))

    vote_rel = f"{run}/logs/vote.log"
    vote_text = _text(ctx, vote_rel)
    votes = _vote_records(vote_text)
    _same(problems, vote_rel, "ordered vote command count", len(votes), 3)
    expected_outcomes = ("1 of the 3 accredited keys these params need have voted for them",
                         "2 of the 3 accredited keys these params need have voted for them", None)
    genesis = _genesis_params(ctx, run, problems)
    depth = genesis.get("finality_depth")
    expected_params = {"minimum_sequencer_stake": 149, "posting_timeframe": 90, "posting_timeout": 25,
                       "max_block_size": 1048576, "finality_depth": depth}
    for i, vote in enumerate(votes[:3], 1):
        requested, _, block, outcome = vote
        _same(problems, vote_rel, f"vote {i} requested ChannelParams", requested, expected_params)
        expected = expected_outcomes[i - 1]
        if expected is not None:
            _same(problems, vote_rel, f"vote {i} outcome", outcome, expected)
        else:
            outcome_params = _channel_params(outcome)
            _same(problems, vote_rel, "third vote's resulting ChannelParams", outcome_params, expected_params)
            _fragment(problems, vote_rel, outcome, "third vote outcome prefix", "The channel params are now ")
        fact_vote = f"Included in block {block} {outcome} "
        _same(problems, f"{run}/facts.json", f"vote_{i} exact log record", facts.get(f"vote_{i}"), fact_vote)
    _same(problems, f"{run}/logs/seq-0.log", "genesis finality_depth", depth, 35)
    _same(problems, vote_rel, "voted finality_depth equals genesis",
          votes[2][0].get("finality_depth") if len(votes) == 3 else None, depth)
    if "finality_depth" in facts:
        _same(problems, f"{run}/facts.json", "finality_depth from genesis", facts.get("finality_depth"), depth)

    stake_rel = f"{run}/logs/stake.log"
    stakes = _stake_records(_text(ctx, stake_rel))
    _same(problems, stake_rel, "stake command count", len(stakes), 3)
    _same(problems, stake_rel, "three stakes of 149 in log order", [row[0] for row in stakes], [149, 149, 149])
    wallet_rel = f"{run}/logs/wallet.log"
    imported = re.findall(r"(?m)^Imported public account Public/(\S+)$", _text(ctx, wallet_rel))
    if len(imported) >= 2:
        _same(problems, stake_rel, "stake payers are the imported published accounts in order",
              [row[1] for row in stakes], [imported[(i - 1) % 2] for i in range(1, len(stakes) + 1)])
    else:
        problems.append(f"{wallet_rel}: fewer than two imported public accounts")

    _fragment(problems, f"{run}/README.md", flat_readme, "before-vote channel",
              "configuration threshold 3, posting timeframe 60")
    _fragment(problems, f"{run}/README.md", flat_readme, "first/second vote outcomes",
              '"1 of the 3 accredited keys')
    _fragment(problems, f"{run}/README.md", flat_readme, "second vote outcome", '"2 of the 3')
    if len(votes) == 3:
        result_text = "The channel params are now ChannelParams { minimum_sequencer_stake: 149, " \
                      "posting_timeframe: 90, posting_timeout: 25, max_block_size: 1048576, finality_depth: 35 }"
        _fragment(problems, f"{run}/README.md", flat_readme, "third vote's ChannelParams", result_text)
        _fragment(problems, f"{run}/README.md", flat_readme, "third vote block", f"block {votes[2][2]}")
        if run == VOTE_1:
            _same(problems, f"{run}/README.md", "first two vote blocks named in order",
                  [int(n) for n in re.findall(r"\| block (\d+):", readme)], [vote[2] for vote in votes])
    _fragment(problems, f"{run}/README.md", flat_readme, "Bedrock read after vote 3",
              "90 at the first read after the third vote")

    rc, output = run_script(ctx, ["python3", "-I", VOTE_CHECKER, *checker_argv, run])
    if not checker_gap and rc != 0:
        problems.append(f"{VOTE_CHECKER}: exit status {rc}: {' | '.join(output[-8:])}")
    elif checker_gap:
        # A run that stopped short: the run's own checker must report exactly that gap, and nothing else.
        reported = [ln for ln in output if ln.strip()]
        if rc != 1 or len(reported) != 1 or checker_gap not in reported[0]:
            problems.append(f"{VOTE_CHECKER}: expected exit 1 reporting only '{checker_gap}', got {rc}: "
                            f"{' | '.join(output[-8:])}")
    return problems, facts, readme, keys, votes, genesis, stakes, after


@check(id="lez040-run-vote-1", family="record", mode="offline", rows=(), evidence=(303,),
       title="The four-sequencer v0.4.0 committee vote and the refused unstake",
       what="setup keys, three stakes, ordered vote blocks and ChannelParams, before/after Bedrock channels, genesis "
            "finality depth without exit_delay, and LEZ's unstake refusal",
       against="raw setup/stake/vote/unstake/sequencer logs and channel JSON, then facts.json, the run README, and "
               "checkpoint/attestor/check_zone_v040.py",
       inputs=_vote_inputs(VOTE_1))
def vote_one(ctx):
    run = VOTE_1
    problems, _, readme, _, votes, _, stakes, after = _vote_common(
        ctx, run, checker_gap="the unstake under L1 finality (run by default) has no record: it did not complete")
    refusal = "it is neither a public account nor a bound private address"
    _pattern(problems, f"{run}/logs/unstake.log", _text(ctx, f"{run}/logs/unstake.log"), "unstake refusal",
             r"FinalizeUnstake cannot pay \S+: " + re.escape(refusal))
    _fragment(problems, f"{run}/README.md", " ".join(readme.split()), "README says unstake was refused",
              "was refused by LEZ's own transaction builder")
    _fragment(problems, f"{run}/README.md", " ".join(readme.split()), "README quotes unstake refusal", refusal)
    fail_if(problems, "LEZ v0.4.0 vote-1 run records differ")
    blocks = [vote[2] for vote in votes]
    return [f"setup logs: four keys; three stakes of 149; votes at blocks {blocks} change posting_timeframe "
            f"60 -> {after['posting_timeframe']}, with threshold 3 and the same keys",
            f"genesis finality_depth {votes[2][0]['finality_depth']} and no exit_delay; unstake refused: {refusal}; "
            f"{VOTE_CHECKER} reports that gap and only it"]


@check(id="lez040-run-vote-2", family="record", mode="offline", rows=(), evidence=(303,),
       title="The four-sequencer v0.4.0 committee vote and the L1-final stake release",
       what="setup keys, stakes and ordered votes; channel configuration; genesis finality; the unstaked key and raw "
            "release; recorded poll heights, seconds and destination balances; 69 = 2 x finality_depth - 1",
       against="raw setup/stake/vote/unstake/sequencer logs and channel JSON, then facts.json, the run README, and "
               "checkpoint/attestor/check_zone_v040.py",
       inputs=_vote_inputs(VOTE_2) + (f"{VOTE_2}/logs/seq-3.log",))
def vote_two(ctx):
    run = VOTE_2
    problems, facts, readme, keys, votes, genesis, _, after = _vote_common(ctx, run)
    flat_readme = " ".join(readme.split())
    unstake_rel = f"{run}/logs/unstake.log"
    unstake_text = _text(ctx, unstake_rel)
    release = re.search(r"(?m)^Releasing (\d+) to (\S+): ([0-9a-f]{64})$", unstake_text)
    included = re.search(r"(?m)^Included in block (\d+)$", unstake_text[release.end():] if release else "")
    _same(problems, unstake_rel, "release command count",
          len(re.findall(r"(?m)^Releasing \d+ to \S+: [0-9a-f]{64}$", unstake_text)), 1)
    paid = int(release.group(1)) if release else -1
    destination = release.group(2) if release else ""
    release_tx = release.group(3) if release else ""
    landing_block = int(included.group(1)) if included else -1
    if release is None:
        problems.append(f"{unstake_rel}: raw Releasing amount/destination/transaction line absent")
    _same(problems, f"{run}/facts.json", "release_paid equals raw Releasing amount", facts.get("release_paid"), paid)
    _same(problems, f"{run}/facts.json", "unstake destination equals raw log", facts.get("unstake_destination"),
          f"Public/{destination}")
    _same(problems, f"{run}/facts.json", "unstake_out exact raw release and inclusion",
          facts.get("unstake_out"), f"Releasing {paid} to {destination}: {release_tx} Included in block {landing_block} ")

    # The run always unstakes sequencer 3; its setup and startup key are raw records, unlike the poll values below.
    key = keys[3] if len(keys) == 4 else None
    seq3_rel = f"{run}/logs/seq-3.log"
    loaded = re.findall(r"Channel signing key loaded public_key=([0-9a-f]{64})\b", _text(ctx, seq3_rel))
    _same(problems, seq3_rel, "seq-3 loaded key is setup's unstaked key", sorted(set(loaded)), [key])
    if key is not None:
        _fragment(problems, f"{run}/README.md", flat_readme, "unstaked key", f"(`{key[:8]}…`) unstaked")

    # These poll values exist only in facts/README: run.log was overwritten before the lines that printed them.
    # Deriving the final balance still uses the raw log's release amount, not facts.json's release_paid.
    def integer(name):
        try:
            return int(facts[name])
        except (KeyError, TypeError, ValueError):
            problems.append(f"{run}/facts.json: {name} is not an integer: {facts.get(name)!r}")
            return -1

    landing_height = integer("unstake_node_height")
    removed_height = integer("key_removed_node_height")
    paid_height = integer("release_node_height")
    landing_seconds = integer("key_removed_after_s")
    paid_seconds = integer("release_after_s")
    before_balance = integer("release_destination_before")
    after_balance = before_balance + paid
    depth = genesis.get("finality_depth")
    distance = paid_height - removed_height
    _same(problems, f"{run}/facts.json", "unstake and removal heights", (landing_height, removed_height), (185, 185))
    _same(problems, f"{run}/facts.json", "paid height", paid_height, 254)
    _same(problems, f"{run}/facts.json", "landing/removal and paid seconds", (landing_seconds, paid_seconds), (30, 306))
    _same(problems, f"{run}/facts.json", "destination balance before funding", before_balance, 1000)
    _same(problems, unstake_rel, "destination balance after raw release", after_balance, 1149)
    _same(problems, f"{run}/facts.json", "node_info_end height at paid observation",
          (facts.get("node_info_end") or {}).get("cryptarchia_info", {}).get("height"), paid_height)
    _same(problems, f"{run}/facts.json and genesis", "release distance 254 - 185 = 69",
          (paid_height, removed_height, distance), (254, 185, 69))
    if isinstance(depth, int):
        _same(problems, f"{run}/facts.json and genesis", "69 = 2 x finality_depth - 1", distance, 2 * depth - 1)
    else:
        problems.append(f"{run}/logs/seq-0.log: no integer genesis finality_depth for the release identity")

    _fragment(problems, f"{run}/README.md", flat_readme, "landing height/seconds and raw release",
              f'| the unstake request lands ("Releasing {paid} to …") | {landing_height} | {landing_seconds} '
              "(the command returns once it is included) |")
    _fragment(problems, f"{run}/README.md", flat_readme, "removal height and seconds",
              f"| the channel drops the key (three accredited keys) | {removed_height} (seen at the first poll) | "
              f"{landing_seconds} |")
    _fragment(problems, f"{run}/README.md", flat_readme, "destination balance after, paid height and seconds",
              f"| the stake is paid (the destination's balance {before_balance:,} → {after_balance:,}) | "
              f"{paid_height} | {paid_seconds} |")
    if isinstance(depth, int):
        for name, fragment in (("README's distance", f"The release came {distance} node blocks after the key's removal"),
                               ("README's 2 x finality_depth - 1", f"2 × `finality_depth` − 1 = {2 * depth - 1}"),
                               ("README's finality_depth", f"`finality_depth` {depth}")):
            _fragment(problems, f"{run}/README.md", flat_readme, name, fragment)
    fail_if(problems, "LEZ v0.4.0 vote-2 run records differ")
    return [f"setup/vote/channel: four keys and threshold 3, three stakes of 149, votes at "
            f"{[vote[2] for vote in votes]}, posting_timeframe 60 -> {after['posting_timeframe']}",
            f"key {key[:8]}… released {paid} to {destination[:8]}…; destination {before_balance:,} -> "
            f"{after_balance:,}; landing/removal {landing_height}/{removed_height} at {landing_seconds} s; paid at "
            f"{paid_height} after {paid_seconds} s; {paid_height} - {removed_height} = {distance} = 2 x {depth} - 1; "
            f"{VOTE_CHECKER} exits 0",
            "the poll heights, seconds and the balance before are the run's facts.json (its run.log was cut short): "
            "held to the README and the node's end height, not re-derived from a raw log; the release itself (149, "
            "its transaction, block) is the raw unstake.log's"]


CLIENTS_RUN = "cli/results/v040-standalone-1"
command(id="lez040-run-clients", family="record", mode="offline", rows=(), evidence=(304,),
        argv=("python3", "-I", "scripts/test_lez040_decode.py", "LiveRun"),
        title="The clients against LEZ v0.4.0's standalone sequencer: two wallet transfers, the second on a rotated key",
        what=f"{CLIENTS_RUN}: the recorded blocks hold the three transfers: two the web wallet's v0.4.0 codec built and "
             "signed (nonces 0 and 1), a third through the page's network layer (nonce 2), each applied, each receipt's fee as recorded, the witness carrying the initial key at "
             "nonce 0 only, and lez-read's v0.4.0 reading of the same blocks",
        against="the blocks as the sequencer served them (decoded by scripts/verifylib/lez040.py, hashes recomputed), "
                "facts.json and lez-read's recorded output (scripts/test_lez040_decode.py, class LiveRun)",
        inputs=(CLIENTS_RUN, "scripts/test_lez040_decode.py", "scripts/verifylib/lez040.py", "scripts/verifylib/lez.py",
                "scripts/verifylib/__init__.py", "deploy/testnet/web/wallet/test/fixtures/lez-v040-vectors.json",
                "deploy/testnet/web/wallet/test/fixtures/lez-v040-standalone-blocks.json"))


CLI_E2E = "cli/results/v040-e2e-1"


@check(id="lez040-run-cli-e2e", family="record", mode="offline", rows=(), evidence=(305,),
       title="The ferrata CLI's end-to-end round trip on LEZ v0.4.0 (dev mode): the README held to the test logs",
       what=f"{CLI_E2E}/README.md's results: deposit_scan_claim_burn_release_and_recovery passed in 87 s, attest_faults "
            "3 passed in 52.8 s, and run 3 (after the deposit's version check) 2 passed in 50.6 s",
       against=f"{CLI_E2E}/e2e.txt, attest-faults.txt and e2e-3.txt, cargo's own test output (a log record: the run "
               "itself is not repeated offline; dev mode, as CI runs these tests)",
       inputs=(f"{CLI_E2E}/README.md", f"{CLI_E2E}/e2e.txt", f"{CLI_E2E}/attest-faults.txt", f"{CLI_E2E}/e2e-3.txt"))
def cli_e2e(ctx):
    problems = []
    readme = " ".join(_text(ctx, f"{CLI_E2E}/README.md").split())
    e2e = _text(ctx, f"{CLI_E2E}/e2e.txt")
    faults = _text(ctx, f"{CLI_E2E}/attest-faults.txt")
    if "test deposit_scan_claim_burn_release_and_recovery ... ok" not in e2e:
        problems.append(f"{CLI_E2E}/e2e.txt: the round trip's test is not reported ok")
    summary = re.search(r"test result: ok\. (\d+) passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in "
                        r"([0-9.]+)s", e2e)
    if not summary or re.search(r"(?m)^test .* \.\.\. FAILED$", e2e):
        problems.append(f"{CLI_E2E}/e2e.txt: no passing test summary, or a failed test")
    elif f"passed in {round(float(summary.group(2)))} s" not in readme:
        problems.append(f"{CLI_E2E}/README.md: does not state the round trip's {round(float(summary.group(2)))} s")
    first = re.search(r"test result: ok\. (\d+) passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in "
                      r"([0-9.]+)s", faults)
    if not first or re.search(r"(?m)^test .* \.\.\. FAILED$", faults):
        problems.append(f"{CLI_E2E}/attest-faults.txt: no passing attest_faults summary, or a failed test")
    elif f"`attest_faults` {first.group(1)} passed in {float(first.group(2)):.1f} s" not in readme:
        problems.append(f"{CLI_E2E}/README.md: does not state attest_faults' {first.group(1)} passed in "
                        f"{float(first.group(2)):.1f} s")
    e2e3 = _text(ctx, f"{CLI_E2E}/e2e-3.txt")
    third = re.search(r"test result: ok\. (\d+) passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in "
                      r"([0-9.]+)s", e2e3)
    if ("test deposit_scan_claim_burn_release_and_recovery ... ok" not in e2e3 or not third
            or re.search(r"(?m)^test .* \.\.\. FAILED$", e2e3)):
        problems.append(f"{CLI_E2E}/e2e-3.txt: run 3's round trip is not reported ok with a passing summary")
    elif f"passed ({third.group(1)} in {float(third.group(2)):.1f} s)" not in readme:
        problems.append(f"{CLI_E2E}/README.md: does not state run 3's {third.group(1)} passed in "
                        f"{float(third.group(2)):.1f} s")
    # Runs 2 and 3 name the tests that passed: each row's names (the backticked test names before its result) must be
    # exactly the tests its log reports ok, so a row cannot name a test the log does not hold.
    rows = {ln.split("|")[1].strip(): ln.split("|")[3] for ln in _text(ctx, f"{CLI_E2E}/README.md").splitlines()
            if re.match(r"^\| [0-9]+ \|", ln) and ln.count("|") >= 4}
    for n, log_name, log, cut in (("2", "e2e.txt", e2e, ":"), ("3", "e2e-3.txt", e2e3, " passed (")):
        cell = rows.get(n)
        if cell is None or cut not in cell:
            problems.append(f"{CLI_E2E}/README.md: no run {n} row naming its tests")
            continue
        named = set(re.findall(r"`([a-z][a-z0-9_]*)`", cell.split(cut, 1)[0]))
        logged = set(re.findall(r"(?m)^test ([a-z][a-z0-9_]*) \.\.\. ok$", log))
        if not named or named != logged:
            problems.append(f"{CLI_E2E}/README.md: run {n} names {sorted(named)}, {log_name} reports ok "
                            f"{sorted(logged)}")
    fail_if(problems, "the CLI's v0.4.0 end-to-end record")
    return [f"e2e.txt: deposit_scan_claim_burn_release_and_recovery ok, {summary.group(1)} passed, 0 failed in "
            f"{summary.group(2)} s; attest-faults.txt: {first.group(1)} passed in {first.group(2)} s; e2e-3.txt (after "
            f"the deposit's version check): {third.group(1)} passed in {third.group(2)} s; the README states all three "
            "(a log record: dev mode, not repeated offline; the version reads are the test's code, tests/e2e.rs, not "
            "lines of the log)"]


HARNESS_RUNS = ("docs/port-v0.4.0/harness-a7a45cb6", "docs/port-v0.4.0/harness-cec9d834")
HARNESS_RUN = HARNESS_RUNS[0]
SHARDS = ("harness-1", "harness-2", "harness-3", "harness-4")
_OK = re.compile(r"(?m)^test (\S+) \.\.\. ok$")
_FAILED = re.compile(r"(?m)^test (\S+) \.\.\. FAILED$")
_IGNORED = re.compile(r"(?m)^test (\S+) \.\.\. ignored")


def _harness_record(ctx, run: str, problems: list) -> str:
    """One record of CI's v0.4.0 shards: its README held to its cargo lines. Returns the summary line."""
    readme = _text(ctx, f"{run}/README.md")
    flat = " ".join(readme.split())
    counts, failed, ignored, shard = {}, [], [], None
    for ln in _text(ctx, f"{run}/tests.txt").splitlines():
        m = re.match(r"^== (harness-\d)$", ln)
        if m:
            shard = m.group(1)
            counts.setdefault(shard, [0, 0])
            continue
        if shard is None:
            continue
        if _OK.match(ln):
            counts[shard][0] += 1
        m = _FAILED.match(ln)
        if m:
            counts[shard][1] += 1
            failed.append(m.group(1))
        m = _IGNORED.match(ln)
        if m:
            ignored.append(m.group(1))
    if tuple(sorted(counts)) != SHARDS:
        problems.append(f"{run}/tests.txt: shards {sorted(counts)}, not {list(SHARDS)}")
    for name, (ok, bad) in sorted(counts.items()):
        if f"| {name} | {ok} | {bad} |" not in readme:
            problems.append(f"{run}/README.md: no row | {name} | {ok} | {bad} | (tests.txt's counts)")
    ok = sum(c[0] for c in counts.values())
    bad = sum(c[1] for c in counts.values())
    if f"| all four | {ok} | {bad} |" not in readme:
        problems.append(f"{run}/README.md: no row | all four | {ok} | {bad} |")
    if f"{ok} of {ok + bad} tests pass, {bad} fail" not in readme.splitlines()[0]:
        problems.append(f"{run}/README.md: its title does not say {ok} of {ok + bad} tests pass, {bad} fail")
    for name in failed + ignored:
        if f"`{name}`" not in flat:
            problems.append(f"{run}/README.md: does not name the {'failed' if name in failed else 'ignored'} test {name}")
    if ignored and f"{len(ignored)} ignored" not in flat:
        problems.append(f"{run}/README.md: does not say {len(ignored)} ignored")
    gate = _text(ctx, f"{run}/updater-gate.txt")
    gate_ok = len(_OK.findall(gate))
    if _FAILED.search(gate) or gate.count("-- exit 0") != 2 or re.search(r"(?m)^-- exit [1-9]", gate):
        problems.append(f"{run}/updater-gate.txt: a failure, or not both commands exiting 0")
    elif f"passed ({gate_ok} of {gate_ok}," not in flat:
        problems.append(f"{run}/README.md: does not state updater-gate's {gate_ok} of {gate_ok}")
    privacy = _text(ctx, f"{run}/updater-privacy.txt")
    before, _, after = privacy.partition("-- bash scripts/privacy/run.sh")
    blocks = re.split(r"(?m)^-- exit \d+$", before)
    updater_ok = [len(_OK.findall(b)) for b in blocks if _OK.search(b)]
    if _FAILED.search(before) or len(updater_ok) != 2:
        problems.append(f"{run}/updater-privacy.txt: the updater's tests are not two passing runs")
    elif f"({updater_ok[0]}, then the remaining {updater_ok[1]} recorded-data tests; none failed)" not in flat:
        problems.append(f"{run}/README.md: does not state the updater's {updater_ok[0]} and {updater_ok[1]}")
    lost = _FAILED.findall(after)
    for name in lost:
        if f"`{name}`" not in flat:
            problems.append(f"{run}: updater-privacy's failed test {name} is not named in its README")
    if not after.strip():
        problems.append(f"{run}/updater-privacy.txt: no privacy suite step")
    return (f"{run.rsplit('/', 1)[-1]}: {', '.join(f'{k} {v[0]}/{v[1]}' for k, v in sorted(counts.items()))} "
            f"(passed/failed), {ok} passed, {bad} failed, {len(ignored)} ignored, each failed or ignored test named; "
            f"updater-gate {gate_ok} passed and the demo; the updater's "
            f"{' + '.join(str(n) for n in updater_ok)} passed; the privacy suite's failures {lost or 'none'}")


@check(id="lez040-run-harness", family="record", mode="offline", rows=(), evidence=(),
       title="CI's v0.4.0 harness shards run on a laptop: each record's README held to its test lines",
       what="each record under docs/port-v0.4.0/harness-*/: passed and failed per shard and in all, every failed or "
            "ignored test named, the updater shards' results",
       against="each record's tests.txt, updater-gate.txt and updater-privacy.txt, cargo's own lines from the run "
               "(a log record: the run is not repeated offline; dev mode)",
       inputs=tuple(f"{run}/{name}" for run in HARNESS_RUNS
                    for name in ("README.md", "tests.txt", "updater-gate.txt", "updater-privacy.txt")))
def harness_run(ctx):
    problems = []
    lines = [_harness_record(ctx, run, problems) for run in HARNESS_RUNS]
    fail_if(problems, "the v0.4.0 harness records")
    return lines + ["log records: dev mode, not repeated offline"]


# GitHub's own runs of the v0.4.0 CI jobs, recorded by scripts/fetch-ci-run.py: run.json (the run and every job with
# its steps, as GitHub's API listed them) and the v0.4.0 jobs' logs, gzipped byte for byte, both pinned by SHA256SUMS
# (with, for sequencer.yml's jobs, the records each job uploaded, under artifacts/). Each entry: the record's directory,
# the run, its commit, what the run is (workflow, event, its branch when not lez-040, e.g. a side branch's run before the
# fast-forward; for ci.yml the privacy suite's summary line: its two numbers and its last word), and per job its conclusion and, for a shard, the passed/failed/ignored totals of cargo's
# `test result` lines in its log.
CI_RUNS = (
    ("docs/port-v0.4.0/ci-6a539b7f", 46129891225, "6a539b7fd486a34321bdc365600d48a17408f08f",
     {"workflow": "ci", "event": "push", "privacy": ("6", "33", "FAILED")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (45, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (8, 0, 0)),
         "lez-040 (updater-privacy)": ("failure", (115, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    ("docs/port-v0.4.0/ci-82594a81", 46193290442, "82594a81414465e6c218d548cd7b37d7f6f9ab56",
     {"workflow": "ci", "event": "push", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (13, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (115, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    ("docs/port-v0.4.0/ci-seq-82594a81", 46193311538, "82594a81414465e6c218d548cd7b37d7f6f9ab56",
     {"workflow": "sequencer", "event": "workflow_dispatch"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # lez-040-next at 51a246c2 (lez-040-r3-inputs, pushed to a side branch so that GitHub runs the gated jobs on the
    # inputs it changes): every v0.4.0 job of ci.yml passed; the run failed on verify's lez040-ci-gates alone, as planned.
    ("docs/port-v0.4.0/ci-51a246c2", 46222296900, "51a246c2bae26c712b35445946683bfdaef02ee8",
     {"workflow": "ci", "event": "push", "branch": "lez-040-next", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (13, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (115, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # lez-040-next at 51a246c2: sequencer.yml dispatched there; its three v0.4.0 jobs passed, with the records they
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-51a246c2", 46222303871, "51a246c2bae26c712b35445946683bfdaef02ee8",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "lez-040-next"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # lez-040-next at 8489a055: ci.yml's run of this tree; every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-8489a055", 46243331664, "8489a055fe54a2a6e0438da8bbaecfd2c5d47439",
     {"workflow": "ci", "event": "push", "branch": "lez-040-next", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (13, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (115, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # lez-040-next at 8489a055: sequencer.yml dispatched there; passed, with the records they uploaded:
    # sequencer-zone-v040, sequencer-attest-v040, sequencer-roundtrip-v040.
    ("docs/port-v0.4.0/ci-seq-8489a055", 46243337345, "8489a055fe54a2a6e0438da8bbaecfd2c5d47439",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "lez-040-next"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # lez-040-next at e7583f49: sequencer.yml dispatched there; passed, with the records they uploaded:
    # sequencer-zone-v040, sequencer-attest-v040, sequencer-roundtrip-v040.
    ("docs/port-v0.4.0/ci-seq-e7583f49", 46252903543, "e7583f49c277fa89609ca43dafbe1eaf52d4dffb",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "lez-040-next"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # lez-040-next at 9ee0aabd: ci.yml's run of this tree; every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-9ee0aabd", 46339821575, "9ee0aabdb84dcf615507a2d927fdd97ae9e74d67",
     {"workflow": "ci", "event": "push", "branch": "lez-040-next", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (13, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (115, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # lez-040-next at 9ee0aabd: sequencer.yml dispatched there; passed, with the records they uploaded:
    # sequencer-zone-v040, sequencer-attest-v040, sequencer-roundtrip-v040.
    ("docs/port-v0.4.0/ci-seq-9ee0aabd", 46339826017, "9ee0aabdb84dcf615507a2d927fdd97ae9e74d67",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "lez-040-next"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # lez-040-next at e267e2c7: ci.yml's run of this tree; every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-e267e2c7", 46353321300, "e267e2c7dbf338cda356d3bbae48302189e850be",
     {"workflow": "ci", "event": "push", "branch": "lez-040-next", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (13, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (115, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # lez-040-next at e267e2c7: sequencer.yml dispatched there; passed, with the records they uploaded:
    # sequencer-zone-v040, sequencer-attest-v040, sequencer-roundtrip-v040.
    ("docs/port-v0.4.0/ci-seq-e267e2c7", 46353329421, "e267e2c7dbf338cda356d3bbae48302189e850be",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "lez-040-next"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # lez-040-next at 64a93fdc: ci.yml's run of this tree; every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-64a93fdc", 46480308604, "64a93fdcf5b66576643487ddbba1da5568ddacc2",
     {"workflow": "ci", "event": "push", "branch": "lez-040-next", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (13, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (125, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # lez-040-next at 64a93fdc: sequencer.yml dispatched there; passed, with the records they uploaded:
    # sequencer-zone-v040, sequencer-attest-v040, sequencer-roundtrip-v040.
    ("docs/port-v0.4.0/ci-seq-64a93fdc", 46480314903, "64a93fdcf5b66576643487ddbba1da5568ddacc2",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "lez-040-next"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # lez-040-next at f078d040 (2 December: LEZ v0.4.1, the built-artifact cache, client build-5): ci.yml's run of
    # this tree; every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-f078d040", 46888000080, "f078d04030084523bf8a0166d57f9ce8e50a8980",
     {"workflow": "ci", "event": "push", "branch": "lez-040-next", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (13, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (125, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # lez-040-next at f078d040: sequencer.yml dispatched there; the run passed (sequencer-zone-v041, informational,
    # failed), with the records the three v0.4.0 jobs uploaded.
    ("docs/port-v0.4.0/ci-seq-f078d040", 46887990993, "f078d04030084523bf8a0166d57f9ce8e50a8980",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "lez-040-next"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at 3ddf5c24 (21 December: the public LEZ v0.4.1 testnet run's records, the return leg's seals and
    # day1.sh's hardened daemon check): ci.yml's run of this tree; every v0.4.0 job passed (updater-gate now 19 tests).
    ("docs/port-v0.4.0/ci-3ddf5c24", 50713418809, "3ddf5c24fb0f741c55e6ecb66bfd40db693bc133",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (125, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at 3ddf5c24: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-3ddf5c24", 50713465336, "3ddf5c24fb0f741c55e6ecb66bfd40db693bc133",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at aba973eb (the rc3 patch without its zone-read hunk, a file the sequencer jobs may read):
    # sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs uploaded.
    ("docs/port-v0.4.0/ci-seq-aba973eb", 50730906544, "aba973eb3a68fe0aee1e5ffc716a5fa51b117e95",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at bad8d7ca (21 December: testnet041-freezes-2, a LEZ burn refused in a block, and ferrata-day1's
    # stage bridge-burn-frozen in lez/updater/sequencer, files both workflows' v0.4.0 jobs may read): ci.yml's run of
    # this tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-bad8d7ca", 50804866825, "bad8d7cada66f4f05b20eacde5ea22a2647a7d00",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (125, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at bad8d7ca: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-bad8d7ca", 50804874044, "bad8d7cada66f4f05b20eacde5ea22a2647a7d00",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at 3cca62f7 (22 December: the front page, docs/trust.md on RISC Zero's advisory of 15 December, and
    # SPEL v0.8.1's tools, files both workflows' v0.4.0 jobs may read): ci.yml's run of this tree, every v0.4.0 job
    # passed.
    ("docs/port-v0.4.0/ci-3cca62f7", 51086085833, "3cca62f7f0653ff5c7525c746bb19465653e343b",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (125, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at 3cca62f7: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-3cca62f7", 51086111919, "3cca62f7f0653ff5c7525c746bb19465653e343b",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at f4ec1aac (the mini-app's gas drop by default in `modules/`, the record of 18 more crossings and the script that reads the public run live, the monitor's anvil test): ci.yml's run of this tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-f4ec1aac", 51138866361, "f4ec1aac1fe45af23f945cbfd885283979bba9bc",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (36, 0, 0)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (125, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at f4ec1aac: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-f4ec1aac", 51138914693, "f4ec1aac1fe45af23f945cbfd885283979bba9bc",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at c0be052a (the relayer's and monitor's wait for the keystore, the root importer as a daemon, monitor's
    # founding committee, the updater module's staging, the updater's wait for `Open`s not final yet): ci.yml's run of this
    # tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-c0be052a", 51224752237, "c0be052aedd43f182345905f65e4e192a8b47d22",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (39, 0, 1)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (128, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at c0be052a: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-c0be052a", 51224751534, "c0be052aedd43f182345905f65e4e192a8b47d22",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at 3fc1253d (the relayer, the monitor and the attestor through Logos Core's modules, the mini-app's
    # network session with Logos modules only, the updater's jobs shared between updaters, checkpoints after the first,
    # the modules' build on macOS): ci.yml's run of this tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-3fc1253d", 51419259377, "3fc1253dbca86852ad000ba500704fa1892817cb",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (39, 0, 1)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (134, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at 3fc1253d: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-3fc1253d", 51419254989, "3fc1253dbca86852ad000ba500704fa1892817cb",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at 18d2ea27 (the checkpoint's prover in the relayer, rule (A)'s collector in the attestor's module,
    # the monitor's test with a fixed gas limit): ci.yml's run of this tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-18d2ea27", 51472897456, "18d2ea2731e4cdcb0bbf09619e7845e0c056a73c",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (39, 0, 1)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (134, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at 18d2ea27: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-18d2ea27", 51472930977, "18d2ea2731e4cdcb0bbf09619e7845e0c056a73c",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at 3e67041e (one transaction at a time in the devnet's deployment): ci.yml's run of this tree, every
    # v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-3e67041e", 51519566657, "3e67041ef3188003e91fa984aad54a38ced1421c",
     {"workflow": "ci", "event": "workflow_dispatch", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (39, 0, 1)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (134, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at 3e67041e: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-3e67041e", 51519570858, "3e67041ef3188003e91fa984aad54a38ced1421c",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at 72939ed6 (RISC Zero 3.2.0 on the Ethereum side, the second vault's record, two test fixes and the
    # status page): ci.yml's run of this tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-72939ed6", 51623652750, "72939ed6559149a21c69f729a9cea36c17b0427a",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (39, 0, 1)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (134, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at 72939ed6: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-72939ed6", 51629206825, "72939ed6559149a21c69f729a9cea36c17b0427a",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at cb631796 (the live report of both vaults, and a retry when an Ethereum node is a block behind):
    # ci.yml's run of this tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-cb631796", 51653748766, "cb631796324f52834186ad7550104e27e6e9ba52",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (39, 0, 1)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (134, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at cb631796: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-cb631796", 51653766483, "cb631796324f52834186ad7550104e27e6e9ba52",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
    # testnet-041 at d8a725f4 (the test network's rc3 patch without the retry that cli/src/eth.rs now has, and the
    # second vault's steps on LEZ): ci.yml's run of this tree, every v0.4.0 job passed.
    ("docs/port-v0.4.0/ci-d8a725f4", 51674319951, "d8a725f4d6eb2b62a770b9e23e4bbdfdf562a4d8",
     {"workflow": "ci", "event": "push", "branch": "testnet-041", "privacy": ("33", "33", "hold")}, {
         "lez-040 (harness-1)": ("success", (45, 0, 0)),
         "lez-040 (harness-2)": ("success", (37, 0, 0)),
         "lez-040 (harness-3)": ("success", (47, 0, 0)),
         "lez-040 (harness-4)": ("success", (39, 0, 1)),
         "lez-040 (updater-gate)": ("success", (19, 0, 0)),
         "lez-040 (updater-privacy)": ("success", (134, 0, 0)),
         "lez-040-guests": ("success", None),
     }),
    # testnet-041 at d8a725f4: sequencer.yml dispatched there; the run passed, with the records the three v0.4.0 jobs
    # uploaded.
    ("docs/port-v0.4.0/ci-seq-d8a725f4", 51674340075, "d8a725f4d6eb2b62a770b9e23e4bbdfdf562a4d8",
     {"workflow": "sequencer", "event": "workflow_dispatch", "branch": "testnet-041"}, {
         "sequencer-zone-v040": ("success", None),
         "sequencer-attest-v040": ("success", None),
         "sequencer-roundtrip-v040": ("success", None),
     }),
)
IDS_V040 = "lez/results/v0.4.0/ids-v0.4.0.tsv"
_GH_STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z ", re.M)
_TEST_RESULT = re.compile(r"test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored")
_PRIVACY_SUMMARY = re.compile(r"^summary: (\d+) of (\d+) checks (FAILED|hold)$", re.M)
# sequencer.yml's v0.4.0 jobs as GitHub runs them: the record their Records step uploads (artifacts/<name>/), the
# directory it was in on the runner (the checkout's copy of that path, which the run's stages overwrite in part), the
# files the run must have written (not the checkout's), and what CI's own Check step printed when it passed.
GH_SEQ_JOBS = {
    "sequencer-zone-v040": ("ci-zone-v040-records", "e2e/runs/ci-zone-v040",
                            ("standalone/facts.json", "vote/facts.json"),
                            ("standalone/facts.json: ok", "vote/facts.json: ok")),
    "sequencer-attest-v040": ("ci-sequencer-attest-v040-records", "e2e/runs/ci-sequencer-attest-v040",
                              ("fresh/check.json", "records/run.tsv"),
                              ("check: every phase as designed",
                               '"fresh private attestation (consumer AttestPrivately), real proof" applied')),
    "sequencer-roundtrip-v040": ("ci-sequencer-roundtrip-v040-records", "e2e/runs/ci-sequencer-roundtrip-v040",
                                 ("run/facts.json", "run/steps.tsv"),
                                 ("check: every step of the round trip as designed",)),
}
GH_SETUP_STEPS = ("Set up job", "Complete job")


def _workflow_steps(workflow: str, job: str) -> list:
    """(display name, run text) of the job's steps as GitHub shows them: the step's `name:`, else `Run <uses>`; a step
    with neither, or a job not found, gives None in its place (refused by the caller)."""
    part = workflow.split(f"\n  {job}:\n", 1)
    if len(part) != 2:
        return [None]
    body = re.split(r"\n  [A-Za-z0-9_-]+:\n", "\n" + part[1], maxsplit=1)[0]
    steps_part = body.split("\n    steps:\n", 1)
    if len(steps_part) != 2:
        return [None]
    items = re.split(r"\n(?=      - )", "\n" + steps_part[1])
    out = []
    for item in items:
        if not item.strip().startswith("- "):
            continue
        keys = {}
        for ln in item.splitlines():
            m = re.match(r"^      - ([a-z-]+): ?(.*)$|^        ([a-z-]+): ?(.*)$", ln)
            if m:
                k, v = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
                keys.setdefault(k, v.split(" # ", 1)[0].strip())
        if keys.get("name"):
            out.append((keys["name"], keys.get("run", "")))
        elif keys.get("uses"):
            out.append((f"Run {keys['uses']}", ""))
        else:
            out.append(None)
    return out


# The built-artifact cache's save steps (scripts/ci/artifact_cache.py): skipped when the job restored the artifact
# for its key (`if: steps.<id>-cache.outputs.cache-hit != 'true'`); no check runs in them, so a skipped one is no step
# the job left out. Exactly the steps that use this action; every other step must succeed.
_CACHE_SAVE_USES = "actions/cache/save@"


def _cache_save_steps(workflow: str, job: str) -> set:
    """The positions (0-based, among the job's steps as written) of the steps that save to GitHub's cache
    (actions/cache/save): GitHub's step names need not be unique, so the allowance goes by position, the run's steps
    being held to the workflow's in order."""
    part = workflow.split(f"\n  {job}:\n", 1)
    if len(part) != 2:
        return set()
    body = re.split(r"\n  [A-Za-z0-9_-]+:\n", "\n" + part[1], maxsplit=1)[0]
    steps_part = body.split("\n    steps:\n", 1)
    if len(steps_part) != 2:
        return set()
    out, n = set(), 0
    for item in re.split(r"\n(?=      - )", "\n" + steps_part[1]):
        if not item.strip().startswith("- "):
            continue
        uses = re.search(r"^      - uses: (\S+)|^        uses: (\S+)", item, re.M)
        if uses and (uses.group(1) or uses.group(2)).startswith(_CACHE_SAVE_USES):
            out.add(n)
        n += 1
    return out


def _step_conclusions(steps: list, saves: set) -> list:
    """Problems with a job's steps as GitHub ran them (in the workflow's order): every step `success`, but a cache save
    step (its position in `saves`), which may be `skipped` (an exact entry was there)."""
    return [f"step {s.get('name')!r} concluded {s.get('conclusion')!r}" for i, s in enumerate(steps)
            if s.get("conclusion") != "success" and not (s.get("conclusion") == "skipped" and i in saves)]


def _gh_step_output(raw: str, run_text: str) -> tuple:
    """(the timestamp of the log line opening the step that runs `run_text`, the lines the step printed, stamps cut)."""
    lines = raw.splitlines()
    for i, ln in enumerate(lines):
        m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\.\d+Z ##\[group\]Run (.*)$", ln)
        if m and m.group(2).strip() == run_text:
            out = []
            for later in lines[i + 1:]:
                text = _GH_STAMP.sub("", later)
                if text.startswith("##[group]Run "):
                    break
                out.append(text)
            return m.group(1), out
    return None, []


def _gh_sequencer_job(ctx, base: str, name: str, job: dict, raw: str, sha: str, problems: list) -> str:
    """A sequencer.yml v0.4.0 job as GitHub ran it, held as the box rule holds a box run: every step of the job as
    sequencer.yml writes it at the run's commit, in order, each `success` (GitHub's own set-up, post and completion
    steps aside); CI's Check step's lines in the log; and CI's check run again here on the records the job uploaded
    (pinned by SHA256SUMS), with its clock at the moment GitHub's Check step began, those records being this run's (the
    files it writes differ from the checkout's copy at that commit)."""
    import datetime
    import os
    import shutil
    import subprocess
    artifact, rundir, written, printed = GH_SEQ_JOBS[name]
    git_dir = getattr(ctx, "git_dir", None) or ctx.root
    at = resolve(git_dir, sha)
    then = subprocess.run(["git", "show", f"{at}:.github/workflows/sequencer.yml"], cwd=git_dir, capture_output=True,
                          text=True)
    if then.returncode != 0:
        problems.append(f"{base}: {name}: sequencer.yml at {sha[:8]} is not in this clone")
        return f"{name}: not checked"
    want = _workflow_steps(then.stdout, name)
    if None in want:
        problems.append(f"{base}: {name}: sequencer.yml at {sha[:8]} has a step with no name or uses (or no such job)")
        return f"{name}: not checked"
    got = [s for s in job.get("steps", []) if s.get("name") not in GH_SETUP_STEPS
           and not str(s.get("name", "")).startswith("Post ")]
    _same(problems, f"{base}: {name}", "its steps in order (sequencer.yml at the run's commit)",
          [s.get("name") for s in got], [w[0] for w in want])
    problems += [f"{base}: {name}: {p}" for p in _step_conclusions(got, _cache_save_steps(then.stdout, name))]
    check = [w for w in want if w[0].startswith("Check (")]
    if len(check) != 1 or not check[0][1]:
        problems.append(f"{base}: {name}: sequencer.yml has not one Check step with a run text")
        return f"{name}: not checked"
    began, lines = _gh_step_output(raw, check[0][1])
    for line in printed:
        if not any(line in ln for ln in lines):
            problems.append(f"{base}: {name}: CI's Check step did not print {line!r}")
    rec = f"{base}/artifacts/{artifact}"
    if not ctx.path(rec).is_dir():
        problems.append(f"{base}: {name}: no records of the job ({rec})")
        return f"{name}: not checked"
    for rel in written:
        old = subprocess.run(["git", "show", f"{at}:{rundir}/{rel}"], cwd=git_dir, capture_output=True)
        mine = ctx.path(f"{rec}/{rel}")
        if not mine.is_file():
            problems.append(f"{rec}: no {rel}")
        elif old.returncode == 0 and old.stdout == mine.read_bytes():
            problems.append(f"{rec}/{rel}: the checkout's copy at {sha[:8]}, not written by this run")
    if began is None:
        problems.append(f"{base}: {name}: the log has no Check step to take the clock from")
        return f"{name}: not checked"
    now = int(datetime.datetime.strptime(began, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp())
    env = dict(os.environ, FERRATA_CI_NOW=str(now), FERRATA_CI_LEZ_TAG="v0.4.0")
    env.pop("GITHUB_ACTIONS", None)
    work = ctx.root / ".scratch" / "verify-gh-seq"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as d:
        copy = Path(d) / Path(rundir).name  # the stages log into the directory they check
        shutil.copytree(ctx.path(rec), copy, symlinks=False)
        relcopy = os.path.relpath(copy, ctx.root)
        cmd = {"sequencer-zone-v040": ["python3", "-I", "checkpoint/attestor/check_zone_v040.py", relcopy],
               "sequencer-attest-v040": ["bash", "scripts/ci/sequencer-attest.sh", relcopy, "check"],
               "sequencer-roundtrip-v040": ["bash", "scripts/ci/sequencer-roundtrip.sh", relcopy, "check"]}[name]
        p = subprocess.run(cmd, cwd=ctx.root, env=env, capture_output=True, text=True, timeout=300)
    out = [ln.strip() for ln in (p.stdout + p.stderr).splitlines() if ln.strip()]
    if p.returncode != 0:
        problems += [f"{rec}: CI's check here: {ln}" for ln in out if "MISSING" in ln or "STOP" in ln or "FAIL" in ln
                     or "not ok" in ln] or [f"{rec}: CI's check here exits {p.returncode}: {out[-2:]}"]
    for line in printed:
        if not any(line in ln for ln in out):
            problems.append(f"{rec}: CI's check here does not print {line!r}")
    if name == "sequencer-attest-v040":
        doc = (ctx.root / "docs/image-ids.md").read_text(encoding="utf-8").split("## LEZ v0.4.0", 1)[-1].split("\n## ", 1)[0]
        for ln in _text(ctx, f"{rec}/guest-ids.tsv").splitlines():
            cells = ln.split("\t")
            if len(cells) >= 2 and cells[0] in ("ferrata_lez", "ferrata_consumer", "scripted"):
                if f"`{cells[0]}_040` | `0x{cells[1].removeprefix('0x')}`" not in doc:
                    problems.append(f"{rec}/guest-ids.tsv: {cells[0]} {cells[1][:16]}… is not docs/image-ids.md's "
                                    "v0.4.0 id")
    oks = sum(1 for ln in out if ln.startswith("ok:") or ln.endswith(": ok"))
    skipped = [s.get("name") for s in got if s.get("conclusion") == "skipped"]
    return (f"{name} success: {len(got)} steps as sequencer.yml writes them, each success"
            + (f" but {len(skipped)} cache save(s) skipped, an exact entry present ({', '.join(skipped)})" if skipped else "")
            + "; CI's check again on its "
            f"records, clock {began}Z: {oks} conditions hold" + (", the private attestation applied"
                                                                  if name == "sequencer-attest-v040" else ""))


def _ci_record(ctx, base: str, run_id: int, sha: str, meta: dict, jobs: dict, problems: list) -> str:
    import gzip
    sums = {}
    for line in _text(ctx, f"{base}/SHA256SUMS").splitlines():
        digest, _, rel = line.partition("  ")
        sums[rel] = digest
    logs = {}
    for rel, digest in sorted(sums.items()):
        if rel.endswith(".log") and rel.startswith("logs/"):
            continue  # the uncompressed log's digest, checked below with its .gz
        data = ctx.path(f"{base}/{rel}").read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            problems.append(f"{base}/{rel}: SHA-256 differs from SHA256SUMS")
        if rel.endswith(".log.gz"):
            raw = gzip.decompress(data)
            if hashlib.sha256(raw).hexdigest() != sums.get(rel[:-3]):
                problems.append(f"{base}/{rel}: the uncompressed log's SHA-256 differs from SHA256SUMS")
            logs[rel] = raw.decode("utf-8", "replace")
    pinned = {rel for rel in sums if rel.startswith("artifacts/")}
    on_disk = {str(f.relative_to(ctx.path(base))) for f in ctx.path(f"{base}/artifacts").rglob("*") if f.is_file()} \
        if ctx.path(f"{base}/artifacts").is_dir() else set()
    for rel in sorted(on_disk - pinned):
        problems.append(f"{base}/{rel}: a record file SHA256SUMS does not pin")
    record = _json(ctx, f"{base}/run.json")
    run = record.get("run", {})
    _same(problems, f"{base}/run.json", "repository", record.get("repository"), "rainbowpuffpuff/ferrata")
    for key, want in (("id", run_id), ("head_sha", sha), ("status", "completed"), ("event", meta.get("event")),
                      ("head_branch", meta.get("branch", "lez-040")), ("name", meta.get("workflow"))):
        _same(problems, f"{base}/run.json", key, run.get(key), want)
    by_name = {j.get("name"): j for j in record.get("jobs", [])}
    shown = []
    for name, (conclusion, totals) in jobs.items():
        job = by_name.get(name)
        if job is None:
            problems.append(f"{base}/run.json: no job {name!r}")
            continue
        _same(problems, f"{base}/run.json", f"{name}: conclusion", job.get("conclusion"), conclusion)
        _same(problems, f"{base}/run.json", f"{name}: head_sha", job.get("head_sha"), sha)
        text = logs.get(job.get("log", ""))
        if text is None:
            problems.append(f"{base}: no log of {name} pinned by SHA256SUMS")
            continue
        body = _GH_STAMP.sub("", text)
        if re.fullmatch(r"lez-040 \([a-z0-9-]+\)", name) and meta.get("workflow") == "ci":
            if "LEZ v0.4.0 (lez/scripts/lez-select.sh)" not in body:
                problems.append(f"{base}: {name}: the log does not select LEZ v0.4.0 first")
            found = _TEST_RESULT.findall(body)
            sums_ = tuple(sum(int(r[i]) for r in found) for i in (1, 2, 3))
            _same(problems, f"{base}: {name}", "passed/failed/ignored of cargo's test results", sums_, totals)
            if any(r[0] != "ok" for r in found):
                problems.append(f"{base}: {name}: a test binary's result is FAILED")
            if name.endswith("(updater-privacy)"):
                summary = _PRIVACY_SUMMARY.findall(body)
                _same(problems, f"{base}: {name}", "the privacy suite's summary", summary, [meta.get("privacy")])
            shown.append(f"{name.split('(')[1].rstrip(')')} {conclusion} {sums_[0]} passed")
        elif name == "lez-040-guests" and meta.get("workflow") == "ci":
            table = body.split("guest-ids: 15 guests -> ", 1)
            printed = table[1].split("\n", 1)[1].split("##[group]Run diff", 1)[0] if len(table) == 2 else ""
            want = _text(ctx, IDS_V040)
            if printed.strip().splitlines() != want.strip().splitlines():
                problems.append(f"{base}: {name}: the ids the job printed differ from {IDS_V040}")
            steps = {s.get("name", ""): s.get("conclusion") for s in job.get("steps", [])}
            diff_step = [v for k, v in steps.items() if k.startswith("The image ids as recorded")]
            _same(problems, f"{base}: {name}", "the diff step against the recorded ids", diff_step, ["success"])
            shown.append(f"guests {conclusion}: 15 ids equal {IDS_V040}")
        elif name in GH_SEQ_JOBS and meta.get("workflow") == "sequencer":
            if conclusion != "success":
                problems.append(f"{base}: {name}: only a passing run of a sequencer job is recorded here")
                continue
            shown.append(_gh_sequencer_job(ctx, base, name, job, text, sha, problems))
        else:
            problems.append(f"{base}: {name}: not a v0.4.0 job of the {meta.get('workflow')} workflow this check knows")
    return f"run {run_id} ({meta.get('workflow')}, {meta.get('event')}) at {sha[:8]}: " + "; ".join(shown)


@check(id="lez040-run-ci", family="record", mode="offline", rows=(), evidence=(306, 318), needs=("python3", "bash", "git"),
       title="GitHub's runs of the v0.4.0 CI jobs: the recorded runs, their jobs' conclusions, logs and records",
       what="each record under docs/port-v0.4.0/ci-*/ (the runs of CI_RUNS): run.json, the logs and the uploaded records "
            "against SHA256SUMS, the run's workflow, event and commit, each v0.4.0 job's conclusion; for ci.yml each "
            "shard's selection of v0.4.0 and the totals of its cargo test results, the privacy suite's summary, the "
            "guests' printed ids against the recorded table; for sequencer.yml's jobs every step as the workflow writes "
            "it at the run's commit, each success (a cache save step may be skipped: its artifact was restored), "
            "CI's Check step's lines, and CI's check run again on the job's own "
            "records with its clock at that step",
       against="run.json, the gzipped logs and the jobs' records as GitHub served them (scripts/fetch-ci-run.py, gh run "
               "download), sequencer.yml at the run's commit (git), CI's own check scripts, "
               "lez/results/v0.4.0/ids-v0.4.0.tsv, docs/image-ids.md",
       inputs=tuple(f"{base}/{name}" for base, *_ in CI_RUNS for name in ("run.json", "SHA256SUMS", "logs"))
       + tuple(f"{base}/artifacts" for base, _, _, meta, _ in CI_RUNS if meta.get("workflow") == "sequencer")
       + (IDS_V040, "docs/image-ids.md", "checkpoint/attestor/check_zone_v040.py", "scripts/ci/sequencer-attest.sh",
          "scripts/ci/sequencer-records.sh", "scripts/ci/sequencer-roundtrip.sh"))
def ci_runs(ctx):
    problems = []
    lines = [_ci_record(ctx, base, run_id, sha, meta, jobs, problems) for base, run_id, sha, meta, jobs in CI_RUNS]
    fail_if(problems, "the recorded GitHub runs of the v0.4.0 jobs")
    return lines + ["GitHub's runners, dev mode; lez-040's jobs were continue-on-error in the run at 6a539b7f; at "
                    "82594a81, and on lez-040-next at 51a246c2, every v0.4.0 job of both workflows passed"]


# sequencer.yml's job sequencer-zone-v040, its run steps executed on the build box as GitHub runs them (the zone piece's
# record): CI's own check step re-run on the record, each step's exit in order, and the job's run texts in its README.
CI_ZONE = "e2e/runs/ci-zone-v040"
CI_ZONE_STEPS = ("fetch", "risc0", "bundle", "standalone", "vote", "check")
# The workflow's own order (RISC Zero's toolchains before the upstream fetch): a gating run's; the rehearsal ran the
# fetch first (neither reads the other's output).
CI_ZONE_STEPS_WORKFLOW = ("risc0", "fetch", "bundle", "standalone", "vote", "check")
CI_ZONE_SETUP = ("sudo rm -rf ", "sudo apt-get ", "rustup toolchain install ")
# The built-artifact cache's key step (scripts/ci/artifact_cache.py key; its restore and save steps run no command): a
# GitHub job's own, which a box run, building everything, has no use for.
CI_CACHE_STEPS = ("python3 -I scripts/ci/artifact_cache.py key ",)
CI_ZONE_JOB_INPUTS = ("checkpoint/attestor/zone-bundle.sh", "checkpoint/attestor/zone-v040.sh",
                      "checkpoint/attestor/zone-lib.sh", "checkpoint/attestor/check_zone_v040.py",
                      "scripts/fetch-upstream.sh", "scripts/ci/install-risc0.sh", "scripts/ci/artifact_cache.py",
                      ".github/workflows/sequencer.yml")


def _zone_job_steps(workflow: str) -> list:
    """sequencer-zone-v040's steps as written (names, run texts, working directories, timeouts, env), its comments out."""
    job = workflow.split("\n  sequencer-zone-v040:\n", 1)[-1].split("\n\n  # ", 1)[0]
    return [ln.strip() for ln in job.splitlines() if ln.strip() and not ln.strip().startswith("#")
            and not ln.strip().startswith("continue-on-error")]


def _ci_zone_record(ctx, rel: str):
    import subprocess
    problems = []
    p = subprocess.run(["python3", "-I", "checkpoint/attestor/check_zone_v040.py", rel], cwd=ctx.root,
                       capture_output=True, text=True, timeout=120)
    got = (p.stdout + p.stderr).strip().splitlines()
    if p.returncode != 0 or got != ["standalone/facts.json: ok", "vote/facts.json: ok"]:
        problems.append(f"{rel}: check_zone_v040.py says {got[-3:]} (exit {p.returncode})")
    steps = [ln.split() for ln in _text(ctx, f"{rel}/ci/steps.txt").splitlines() if ln.strip()]
    names = [s[1] for s in steps if len(s) >= 4]
    _same(problems, f"{rel}/ci/steps.txt", "the steps in order", tuple(names),
          CI_ZONE_STEPS_WORKFLOW if tuple(names) == CI_ZONE_STEPS_WORKFLOW else CI_ZONE_STEPS)
    for s in steps:
        if len(s) < 4 or s[2] != "exit" or s[3] != "0":
            problems.append(f"{rel}/ci/steps.txt: step {' '.join(s[1:4])} did not exit 0")
    readme = _text(ctx, f"{rel}/README.md")
    commit = re.search(r"The tree was `[A-Za-z0-9._/-]+` at `([0-9a-f]{8,40})`", readme)
    workflow = _text(ctx, ".github/workflows/sequencer.yml")
    job = workflow.split("\n  sequencer-zone-v040:\n", 1)[-1].split("\n\n  # ", 1)[0]
    runs = [ln.split("run: ", 1)[1].strip() for ln in job.splitlines() if ln.strip().startswith("run: ")]
    # The runner's own setup, which the box has already (the README says so): disk space, apt packages, toolchains.
    setup = [r for r in runs if r.startswith(CI_ZONE_SETUP)]
    cache = [r for r in runs if r.startswith(CI_CACHE_STEPS)]
    runs = [r for r in runs if not r.startswith(CI_ZONE_SETUP + CI_CACHE_STEPS)]
    for run in runs:
        if run not in readme.replace("\\|", "|"):
            problems.append(f"{rel}/README.md: the job's step `{run[:80]}` is not among the commands it ran")
    if len(runs) != len(CI_ZONE_STEPS):
        problems.append(f".github/workflows/sequencer.yml: sequencer-zone-v040 has {len(runs)} run steps besides the "
                        f"runner's setup, the record {len(CI_ZONE_STEPS)} ({', '.join(CI_ZONE_STEPS)})")
    changed = []
    if commit:
        git_dir = getattr(ctx, "git_dir", None) or ctx.root
        at = resolve(git_dir, commit.group(1))
        known = subprocess.run(["git", "cat-file", "-e", f"{at}^{{commit}}"], cwd=git_dir,
                               capture_output=True).returncode == 0
        for inp in CI_ZONE_JOB_INPUTS:
            then = subprocess.run(["git", "show", f"{at}:{inp}"], cwd=git_dir, capture_output=True, text=True)
            now = ctx.root / inp
            if then.returncode != 0 and known and now.is_file():
                changed.append(f"{inp} (new since that run)")
            elif then.returncode != 0 or not now.is_file():
                changed.append(f"{inp} (not comparable here)")
            elif inp.endswith(".yml"):  # the job's own steps, not the workflow's comments or other jobs
                if _zone_job_steps(then.stdout) != _zone_job_steps(now.read_text(encoding="utf-8")):
                    changed.append(f"{inp} (the job's steps)")
            elif then.stdout != now.read_text(encoding="utf-8"):
                changed.append(inp)
    else:
        problems.append(f"{rel}/README.md: names no run commit")
    fail_if(problems, "the box run of sequencer-zone-v040")
    return [f"{rel}: CI's check step on the record: standalone and vote facts ok; steps "
            f"{', '.join(names)} each exit 0 at {commit.group(1) if commit else '?'}; the job's {len(runs)} run steps "
            f"among the README's commands ({len(setup)} setup steps of the runner not run: the box has what they install"
            + (f"; {len(cache)} cache key step{'s' if len(cache) != 1 else ''} not run: a box run builds" if cache else "")
            + ")",
            "LIMIT: the job's inputs changed since that run: " + (", ".join(changed) if changed else "none")
            + " (a change needs the run again before the record stands for this tree)"]


@check(id="lez040-run-ci-zone", family="record", mode="offline", rows=(), evidence=(308,), needs=("python3", "git"),
       title="sequencer.yml's job sequencer-zone-v040 run on the build box as GitHub runs it: its record",
       what=f"{CI_ZONE}/: CI's check step (checkpoint/attestor/check_zone_v040.py) on the record's facts; the six steps "
            "in order, each exit 0; every run text of the job in .github/workflows/sequencer.yml among the README's "
            "commands; the job's inputs changed since the run's commit, listed",
       against="the record's facts.json files, ci/steps.txt and README.md; the workflow; git's blobs at the run's commit",
       inputs=(CI_ZONE, "checkpoint/attestor/check_zone_v040.py", ".github/workflows/sequencer.yml"))
def ci_zone_run(ctx):
    return _ci_zone_record(ctx, CI_ZONE)


@check(id="lez040-run-ci-zone-gate", family="record", mode="offline", rows=(), evidence=(317,), needs=("python3", "git"),
       title="sequencer.yml's job sequencer-zone-v040 run as written at the integrated tree: its record (the run that lets "
             "the job gate)",
       what=f"{CI_ZONE}-gate/: the same as lez040-run-ci-zone (CI's check step on the record's facts, the steps in the "
            "workflow's order each exit 0, every run text of the job among the README's commands), on the zone piece's "
            "run at the tree with the round-7 scrub fix; and -gate-2/, the same on its run at 61d40bde, whose files "
            "the job reads equal the integrated tree's",
       against="the record's facts.json files, ci/steps.txt and README.md; the workflow; git's blobs at the run's commit",
       inputs=(CI_ZONE + "-gate", CI_ZONE + "-gate-2", "checkpoint/attestor/check_zone_v040.py",
               ".github/workflows/sequencer.yml"))
def ci_zone_gate_run(ctx):
    return _ci_zone_record(ctx, CI_ZONE + "-gate") + _ci_zone_record(ctx, CI_ZONE + "-gate-2")


# sequencer.yml's job sequencer-attest-v040, its commands run on the build box as GitHub runs them (the zone piece's
# record): CI's own check stage re-run on the record offline, its clock at the run's end, and the run's guest ids tied to
# docs/image-ids.md's LEZ v0.4.0 rows (the stage itself compares the deployed images with the run's guest-ids.tsv).
SEQ_ATTEST = "e2e/runs/ci-sequencer-attest-v040"
SEQ_ATTEST_STEPS = ("fetch", "risc0", "checkpoint", "build", "data", "run", "check", "summary")
SEQ_ATTEST_STEPS_WORKFLOW = ("risc0", "fetch", "checkpoint", "build", "data", "run", "check", "summary")


def _seq_attest_record(ctx, rel: str):
    import datetime
    import os
    import shutil
    import subprocess
    import tempfile
    problems = []
    steps = [ln.split() for ln in _text(ctx, f"{rel}/ci/steps.txt").splitlines() if ln.strip()]
    names = tuple(s[1] for s in steps if len(s) > 3)
    _same(problems, f"{rel}/ci/steps.txt", "the steps in order", names,
          SEQ_ATTEST_STEPS_WORKFLOW if names == SEQ_ATTEST_STEPS_WORKFLOW else SEQ_ATTEST_STEPS)
    for s in steps:
        if len(s) > 3 and s[1] in SEQ_ATTEST_STEPS[:6] and s[3] != "0":
            problems.append(f"{rel}/ci/steps.txt: step {s[1]} exit {s[3]}")
    run_end = next((s[0] for s in steps if len(s) > 1 and s[1] == "run"), None)
    day = _json(ctx, f"{rel}/fresh/check.json")["checkedAt"][:10]
    at = datetime.datetime.strptime(f"{day}T{run_end}Z", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    env = dict(os.environ, FERRATA_CI_NOW=str(int(at.timestamp())), FERRATA_CI_LEZ_TAG="v0.4.0")
    env.pop("GITHUB_ACTIONS", None)
    work = ctx.root / ".scratch" / "verify-seq-attest"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as d:
        copy = Path(d) / Path(rel).name
        shutil.copytree(ctx.root / rel, copy, symlinks=False)  # the stage logs into the directory it checks
        p = subprocess.run(["bash", "scripts/ci/sequencer-attest.sh", str(copy.relative_to(ctx.root)), "check"],
                           cwd=ctx.root, env=env, capture_output=True, text=True, timeout=300)
    out = [ln.strip() for ln in (p.stdout + p.stderr).splitlines() if ln.strip()]
    if p.returncode != 0:
        problems += [f"{rel}: {ln}" for ln in out if "MISSING" in ln or "STOP" in ln] or [f"{rel}: {out[-1:]}"]
    if not any('"fresh private attestation (consumer AttestPrivately), real proof" applied' in ln for ln in out):
        problems.append(f"{rel}: the private attestation is not among the conditions the check stage met")
    doc = (ctx.root / "docs/image-ids.md").read_text(encoding="utf-8").split("## LEZ v0.4.0", 1)[-1].split("\n## ", 1)[0]
    for ln in _text(ctx, f"{rel}/guest-ids.tsv").splitlines():
        cells = ln.split("\t")
        if len(cells) >= 2 and cells[0] in ("ferrata_lez", "ferrata_consumer", "scripted"):
            if f"`{cells[0]}_040` | `0x{cells[1].removeprefix('0x')}`" not in doc:
                problems.append(f"{rel}/guest-ids.tsv: {cells[0]} {cells[1][:16]}… is not docs/image-ids.md's "
                                "v0.4.0 id")
    fail_if(problems, "the box run of sequencer-attest-v040")
    oks = [ln for ln in out if ln.startswith("ok:")]
    summary = next((ln for ln in out if ln.startswith("==") and "applied" in ln), "")
    recorded = next((s[3] for s in steps if len(s) > 3 and s[1] == "check"), "?")
    return [f"{rel}: CI's check stage on the record, its clock at the run's end ({at:%Y-%m-%dT%H:%M:%SZ}): "
            f"{len(oks)} conditions hold, {summary.strip('= ')}; the private attestation applied",
            ("the steps fetch to run each exit 0; the run's own check step exited 0"
             if recorded == "0" else
             f"the steps fetch to run each exit 0; the run's own check step exited {recorded} (the count of fresh-private "
             "on v0.4.0, corrected in scripts/ci/sequencer-attest.sh since)") + "; the deployed images are "
            "docs/image-ids.md's v0.4.0 ones"]


@check(id="lez040-run-sequencer-attest", family="record", mode="offline", rows=(), evidence=(308,), needs=("bash", "python3"),
       title="sequencer.yml's job sequencer-attest-v040 run on the build box as GitHub runs it: CI's check stage on its "
             "record",
       what=f"{SEQ_ATTEST}/: scripts/ci/sequencer-attest.sh's check stage (every phase's outcomes by exact count and name, "
            "the private attestation applied, the images, instance A at Sepolia's root, the data's age), its clock at the "
            "run's end; the steps up to the run each exit 0; the run's guest ids are docs/image-ids.md's v0.4.0 ones",
       against="the record's records/, fresh/, guest-ids.tsv and ci/steps.txt; docs/image-ids.md",
       inputs=(SEQ_ATTEST, "scripts/ci/sequencer-attest.sh", "scripts/ci/sequencer-records.sh", "docs/image-ids.md"))
def seq_attest_run(ctx):
    return _seq_attest_record(ctx, SEQ_ATTEST)


@check(id="lez040-run-sequencer-attest-gate", family="record", mode="offline", rows=(), evidence=(317,), needs=("bash", "python3"),
       title="sequencer.yml's job sequencer-attest-v040 run as written at the integrated tree: CI's check stage on its "
             "record (the run that lets the job gate)",
       what=f"{SEQ_ATTEST}-gate/: the same as lez040-run-sequencer-attest (CI's check stage with its clock at the run's "
            "end, every phase's outcomes, the private attestation applied, the steps each exit 0, the guest ids the "
            "documented v0.4.0 ones), on the zone piece's run at the core piece's run commit; and -gate-2/, the same "
            "on its run at 61d40bde, whose files the job reads equal the integrated tree's",
       against="the record's records/, fresh/, guest-ids.tsv and ci/steps.txt; docs/image-ids.md",
       inputs=(SEQ_ATTEST + "-gate", SEQ_ATTEST + "-gate-2", "scripts/ci/sequencer-attest.sh", "scripts/ci/sequencer-records.sh",
               "docs/image-ids.md"))
def seq_attest_gate_run(ctx):
    return _seq_attest_record(ctx, SEQ_ATTEST + "-gate") + _seq_attest_record(ctx, SEQ_ATTEST + "-gate-2")


# Rule (4) of the port: a v0.4.0 CI job runs without continue-on-error only when a run of it passed exactly as the
# workflow runs it, on a tree whose files the job may read equal this tree's. GATE_JOBS: each job's workflow and the
# display name its runs have (with the matrix shard).
CI_YML_JOBS = ("lez-040", "lez-040-privacy", "lez-040-guests")
# Other jobs of the same workflow a job's own code reads: lez-040's and lez-040-privacy's first step,
# scripts/ci/check-lez-shards.py, checks the lez-harness job's shard matrix against the shard map.
PARSED_JOBS = {"lez-040": ("lez-harness",), "lez-040-privacy": ("lez-harness",)}
GATE_JOBS = {
    "lez-040": (".github/workflows/ci.yml", "lez-040 ({shard})"),
    "lez-040-privacy": (".github/workflows/ci.yml", "lez-040 ({shard})"),
    "lez-040-guests": (".github/workflows/ci.yml", "lez-040-guests"),
    "sequencer-zone-v040": (".github/workflows/sequencer.yml", "sequencer-zone-v040"),
    "sequencer-attest-v040": (".github/workflows/sequencer.yml", "sequencer-attest-v040"),
    "sequencer-roundtrip-v040": (".github/workflows/sequencer.yml", "sequencer-roundtrip-v040"),
}


def _yaml_lines(text: str) -> list:
    """Lines as written (indentation kept), comment lines dropped except inside block scalars (`run: |` and the like,
    whose lines are data), blank lines dropped."""
    out, block = [], None
    for ln in text.splitlines():
        indent = len(ln) - len(ln.lstrip(" "))
        if block is not None and (not ln.strip() or indent > block):
            out.append(ln.rstrip())
            continue
        block = None
        if not ln.strip() or ln.strip().startswith("#"):
            continue
        out.append(ln.rstrip())
        m = re.match(r"^(\s*)(?:- )?[A-Za-z0-9_.-]+:\s*[|>][-+0-9]*\s*(#.*)?$", ln)
        if m:
            block = len(m.group(1))
    return [ln for ln in out if ln.strip()]


def _job_spec_steps(workflow_text: str, job: str) -> list:
    """What must be equal between a run's tree and this one for a job: the workflow's own settings before `jobs:`
    (env, defaults, permissions, triggers) and the job's lines as written (its steps, names, run texts, env, conditions,
    timeouts, each step's continue-on-error; indentation kept), comments outside block scalars and the job's own
    continue-on-error left out. A job using YAML aliases or merge keys is not comparable (empty)."""
    part = workflow_text.split(f"\n  {job}:\n", 1)
    if len(part) != 2 or "\njobs:\n" not in part[0] + "\n":
        return []
    globals_ = _yaml_lines(part[0].split("\njobs:\n", 1)[0])
    body = re.split(r"\n  [A-Za-z0-9_-]+:\n", "\n" + part[1], maxsplit=1)[0]
    lines = [ln for ln in _yaml_lines(body) if not re.match(r"    continue-on-error:", ln)]
    if any(re.search(r"(^|[\s:\[,])\*[A-Za-z0-9_-]+\s*$|<<:", ln) for ln in lines):
        return []
    return ["(workflow) " + ln for ln in globals_] + _without_cache_and_filter(lines)


# The compile cache and the path filter of ci.yml's jobs (29 November 2026) decide neither the commands a job runs nor
# the tree it runs them on, so they are left out of what must be equal: the sccache setup step exactly as pinned (the
# action's commit, sccache's version), the three variables that send a host rustc call through it (scripts/guest-rustc
# reads FERRATA_RUSTC_CACHE; a zkVM unit never goes through it, so no guest does), an `env:` those alone filled, and the
# pair `needs: changes` + `if: needs.changes.outputs.heavy == 'true'` (ci_gates also requires that this tree's job
# `changes` makes it true on every push to main: check-row-tests.py's main_push_filter). Exactly these lines; any other
# line of the step, the env or the conditions, another pin or another output still counts.
_CACHE_STEP = ("      - uses: mozilla-actions/sccache-action@fc920bf0ec8de6ee65d409111f7ec508035751ba # v0.0.11",
               "        with:", "          version: v0.19.0")
_CACHE_ENV = ("      FERRATA_RUSTC_CACHE: sccache", '      SCCACHE_GHA_ENABLED: "true"',
              '      SCCACHE_IGNORE_SERVER_IO_ERROR: "1"')
_FILTER_PAIR = ("    needs: changes", "    if: needs.changes.outputs.heavy == 'true'")


def _has_filter_pair(lines: list) -> bool:
    return any(tuple(lines[i:i + 2]) == _FILTER_PAIR for i in range(len(lines)))


def _without_cache_and_filter(lines: list) -> list:
    out, i = [], 0
    while i < len(lines):
        if (tuple(lines[i:i + 3]) == _CACHE_STEP
                and (i + 3 == len(lines) or not lines[i + 3].startswith("        ") or lines[i + 3].startswith("      - "))):
            i += 3
            continue
        if tuple(lines[i:i + 2]) == _FILTER_PAIR:
            i += 2
            continue
        if lines[i] in _CACHE_ENV:
            i += 1
            continue
        out.append(lines[i])
        i += 1
    return [ln for j, ln in enumerate(out)
            if not (ln == "    env:" and (j + 1 == len(out) or not out[j + 1].startswith("      ")))]


def _main_push_filtered(root: Path, workflow: str) -> set:
    """The jobs of `workflow` whose only condition is ci.yml's path filter and which so run on every push to main
    (scripts/ci/check-row-tests.py's main_push_filter, on this tree's workflows)."""
    from .checks_lez040 import _load_ci_model, _load_row_checker
    model, rows = _load_ci_model(), _load_row_checker()
    jobs = {n: j for n, j in model.jobs(root).items() if j.workflow.name == Path(workflow).name}
    return {n for n in jobs if rows.main_push_filter(jobs, n)}


# A box run of ci.yml's v0.4.0 jobs (the core piece's format): steps*.txt, one line per step '<step> exit <code> ...'
# (steps of a box first: '<n>-check-shards', '<n>-install-risc0', '<n>-fetch-upstream', '<n>-vault-libs'), each step's
# log '<step>.log' beside it. What each job's run must show, step by step (the guests' fidelity step and the updater's day1
# step too since 23 December 2026: until then ci.yml let them fail).
BOX_JOB_STEPS = {
    "lez-040-guests": ("guests-ids", "guests-diff", "guests-fidelity"),
}
BOX_SETUP_STEPS = ("check-shards", "install-risc0", "fetch-upstream")


def _box_job_ok(rec: Path, name: str) -> bool:
    """Whether a box record shows the job `name` passing: its steps (the shard's build and run, the job's other steps)
    in one steps file with that box's setup steps, each exit 0, each with its log; a harness shard's log ending in the
    harness's pass line, with no failed test result."""
    shard = re.fullmatch(r"lez-040 \(([a-z0-9-]+)\)", name)
    if shard:
        s = shard.group(1)
        need = (f"{s}-build", s) + {"updater-privacy": ("updater-privacy-layout",),
                                    "updater-gate": ("updater-gate-day1",)}.get(s, ())
        setup = BOX_SETUP_STEPS + ("vault-libs",)
    elif name in BOX_JOB_STEPS:
        need = BOX_JOB_STEPS[name]
        setup = BOX_SETUP_STEPS
    else:
        return False
    for steps_file in sorted(rec.glob("steps*.txt")):
        rows = [ln.split() for ln in steps_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        got = {r[0]: r[2] for r in rows if len(r) > 2 and r[1] == "exit"}
        if not all(n in got for n in need):
            continue
        boxes = {k.split("-", 1)[0] for k in got if re.fullmatch(r"\d+-[a-z0-9-]+", k)}
        ok = all(got[n] == "0" and (rec / f"{n}.log").is_file() for n in need)
        ok = ok and any(all(got.get(f"{b}-{u}") == "0" and (rec / f"{b}-{u}.log").is_file() for u in setup)
                        for b in boxes)
        if ok and shard:
            log = (rec / f"{shard.group(1)}.log").read_text(encoding="utf-8", errors="replace")
            ok = f"passed shard {shard.group(1)}" in log and "test result: FAILED" not in log
        return ok
    return False


def _gate_runs(ctx) -> list:
    """(record, commit, {run display name: passed}) of every run record that may qualify a v0.4.0 job: GitHub's runs
    (docs/port-v0.4.0/ci-*/run.json), box runs of ci.yml's jobs (docs/port-v0.4.0/ci-box-*/: jobs.txt, one line
    '<job's display name> exit <code>' per job; README.md naming the tree) and the sequencer jobs' box runs."""
    runs = []
    base = ctx.root / "docs/port-v0.4.0"
    for rel, run_id, sha, meta, jobs in CI_RUNS:  # GitHub's runs: only those lez040-run-ci holds to their records
        if not (ctx.root / rel / "run.json").is_file():
            continue
        problems = []
        try:
            _ci_record(ctx, rel, run_id, sha, meta, jobs, problems)
        except (CheckFailed, OSError, ValueError, KeyError):
            problems.append("unreadable")
        if not problems:
            runs.append((rel, sha, {name: want[0] == "success" for name, want in jobs.items()}))
    boxes = [(str(d.relative_to(ctx.root)), None) for d in sorted(base.glob("ci-box-*"))] if base.is_dir() else []
    seq = [(str(d.relative_to(ctx.root)), job) for pattern, job in ((CI_ZONE + "*", "sequencer-zone-v040"),
                                                                   (SEQ_ATTEST + "*", "sequencer-attest-v040"))
           for d in sorted((ctx.root / "e2e/runs").glob(Path(pattern).name)) if d.is_dir()]
    for rel, job in boxes + seq:
        readme = ctx.root / rel / "README.md"
        files = sorted((ctx.root / rel).glob("jobs*.txt")) if job is None else [ctx.root / rel / "ci/steps.txt"]
        if not (readme.is_file() and files and all(f.is_file() for f in files)):
            continue
        commit = re.search(r"The tree was `[A-Za-z0-9._/-]+` at `([0-9a-f]{8,40})`", readme.read_text(encoding="utf-8"))
        rows = [ln.split() for f in files for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not commit or not rows:
            continue
        if job is None:  # one line per job: '<display name> exit <code>'; a name given twice counts as failed;
            # and the job's own steps shown passing in the record's steps files and logs (_box_job_ok)
            names = [" ".join(r[:-2]) for r in rows if len(r) > 2]
            outcomes = {" ".join(r[:-2]): r[-2:] == ["exit", "0"] and names.count(" ".join(r[:-2])) == 1
                        and _box_job_ok(ctx.root / rel, " ".join(r[:-2]))
                        for r in rows if len(r) > 2}
        else:  # one line per step of the job ('<n> <step> exit <code> ...'): the job's steps in order, each exit 0,
            # and the record's own check (CI's check stage on it) passing
            want = CI_ZONE_STEPS_WORKFLOW if job == "sequencer-zone-v040" else SEQ_ATTEST_STEPS_WORKFLOW
            passed = tuple(r[1] for r in rows if len(r) > 3) == tuple(want) \
                and all(len(r) > 3 and r[2] == "exit" and r[3] == "0" for r in rows)
            if passed:
                try:
                    (_ci_zone_record if job == "sequencer-zone-v040" else _seq_attest_record)(ctx, rel)
                except (CheckFailed, Skipped, OSError, ValueError, KeyError):
                    passed = False
            outcomes = {job: passed}
        runs.append((rel, commit.group(1), outcomes))
    return runs


# What a v0.4.0 job cannot read, so may change after the run that qualifies it: the docs (not docs/privacy/, which the
# privacy suite's gate compares), verify.py's checks and their tests, the run records, the workflows (each job's own
# steps are compared separately), the justfile and Markdown outside the trees the jobs build. Anything else changed since
# the run's commit means the run no longer stands for this tree.
NOT_READ_BY_JOBS = ("docs/", "site/", "scripts/verifylib/", ".github/workflows/", "lez/results/v0.4.0/ci-")
# (the sequencer jobs' earlier records are read: checkpoint/fidelity-lez-0-4-0 read the attest record's blocks, the
# Helios oracle its .ssz; their gating records are new directories under e2e/runs/, which _changed_since lets in)
NOT_READ_FILES = ("README.md", "justfile", "scripts/ci/test_ci_model.py", "scripts/ci/row-tests.toml",
                  "scripts/ci/check-row-tests.py")  # not scripts/ci/ci_model.py: check-lez-shards.py imports it
BUILT_TREES = ("lez/", "crates/", "bridge/", "checkpoint/", "vault/", "scripts/privacy/", "docs/privacy/")


CODE_TREES = ("lez", "crates", "bridge", "checkpoint", "vault", "scripts/ci", "scripts/privacy", "bench")


def _docs_named_by_code(git_dir, head: str | None = None) -> tuple:
    """The docs/ paths that code the v0.4.0 jobs build or run names in a string (a test or script may read them): every
    `docs/...` inside a quoted string on a line that is not a comment, in those trees' files other than Markdown, records
    and NOT_READ_FILES (the CI checkers' own tests and map, which no v0.4.0 job runs). In HEAD's tree, or `head`'s."""
    import subprocess
    rev = resolve(git_dir, head) if head else "HEAD"
    out = subprocess.run(["git", "grep", "-h", "-I", "-E", r"[\"'][^\"' ]*docs/[A-Za-z0-9_./-]+", rev, "--", *CODE_TREES,
                          ":!*.md", ":!*.json", ":!*.txt", ":!*.log", ":!*.tsv", ":!*.jsonl", ":!*.toml",
                          *(f":!{f}" for f in NOT_READ_FILES)],  # (files no job reads name no doc a job reads)
                         cwd=git_dir, capture_output=True, text=True).stdout
    found = set()
    for ln in out.splitlines():
        text = ln.split(":", 1)[-1].strip() if ln.startswith(rev + ":") else ln.strip()
        if text.startswith(("//", "#", "*", "--", ";")):
            continue
        found.update(m.rstrip("./") for m in re.findall(r"[\"'][^\"' ]*?(docs/[A-Za-z0-9_./-]+)", text))
    return tuple(sorted(found))


def _read_by_jobs(path: str, docs_read: tuple = ()) -> bool:
    if path.startswith("docs/privacy/generated"):  # the published tables the privacy suite's gate compares
        return True
    if path.startswith("docs/") and any(path == d or path.startswith(d + "/") for d in docs_read):
        return True
    if path.startswith(NOT_READ_BY_JOBS) or path in NOT_READ_FILES:
        return False
    if re.fullmatch(r"scripts/test_verify[^/]*\.py", path):
        return False
    return not (path.endswith(".md") and not path.startswith(BUILT_TREES))


def _changed_since(git_dir, commit: str, head: str | None = None) -> list | None:
    """Paths a v0.4.0 job may read that differ between the run's commit and this tree (HEAD and what is uncommitted;
    given `head`, that commit's tree alone); None: the commit is not in this clone."""
    import subprocess
    commit, head = resolve(git_dir, commit), (resolve(git_dir, head) if head else head)
    if subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=git_dir, capture_output=True).returncode:
        return None
    committed = subprocess.run(["git", "diff", "--name-only", "-z", "--no-renames", commit, head or "HEAD"],
                               cwd=git_dir, capture_output=True, text=True).stdout.split("\0")
    fields = [] if head else subprocess.run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                                            cwd=git_dir, capture_output=True,
                                            text=True).stdout.split("\0")  # untracked too (ignored ones not)
    pending, i = [], 0
    while i < len(fields):
        entry = fields[i]
        if len(entry) > 3:
            pending.append(entry[3:])
            if entry[0] in "RC" or entry[1] in "RC":  # a rename or copy: its source path follows
                i += 1
                pending.append(fields[i] if i < len(fields) else "")
        i += 1
    docs_read = _docs_named_by_code(git_dir, head)
    pending = [f for f in pending if not (f.startswith(".") and f.split("/")[0] not in (".cargo", ".github"))]
    changed = {f for f in set(committed) | set(pending) if f and _read_by_jobs(f, docs_read)}
    # A run record added since in a directory of its own under e2e/runs/ (no job's code lists e2e/runs/, it only
    # checks that a run directory it is given lies there): a directory the run's commit did not have.
    new_dirs = {f.split("/")[2] for f in changed if f.startswith("e2e/runs/") and f.count("/") >= 3}
    existed = set(subprocess.run(["git", "ls-tree", "--name-only", f"{commit}:e2e/runs"], cwd=git_dir,
                                 capture_output=True, text=True).stdout.split())
    fresh = {d for d in new_dirs if d not in existed}
    if GUEST_RUSTC in changed and _guest_rustc_hook_only(git_dir, commit, head):
        changed.discard(GUEST_RUSTC)
    return sorted(f for f in changed if not (f.startswith("e2e/runs/") and f.count("/") >= 3
                                             and f.split("/")[2] in fresh))


# scripts/guest-rustc's compile-cache hook (checks_lez040_ids.GUEST_RUSTC_CACHE_HOOK, the cache's lines above): the file
# counts as unchanged since a run when it is that run's copy with exactly this block added once (its mode unchanged);
# any other change counts.
from .checks_lez040_ids import GUEST_RUSTC, GUEST_RUSTC_CACHE_HOOK, GUEST_RUSTC_TAIL  # noqa: E402


def _guest_rustc_hook_only(git_dir, commit: str, head: str | None = None) -> bool:
    import os
    import subprocess
    commit, head = resolve(git_dir, commit), (resolve(git_dir, head) if head else head)
    then = subprocess.run(["git", "show", f"{commit}:{GUEST_RUSTC}"], cwd=git_dir, capture_output=True, text=True)
    mode = subprocess.run(["git", "ls-tree", commit, "--", GUEST_RUSTC], cwd=git_dir, capture_output=True, text=True)
    if head:  # the file as `head`'s tree has it
        blob = subprocess.run(["git", "show", f"{head}:{GUEST_RUSTC}"], cwd=git_dir, capture_output=True, text=True)
        if blob.returncode:
            return False
        now = blob.stdout
        executable = subprocess.run(["git", "ls-tree", head, "--", GUEST_RUSTC], cwd=git_dir, capture_output=True,
                                    text=True).stdout.startswith("100755 ")
    else:
        try:
            now = (Path(git_dir) / GUEST_RUSTC).read_text(encoding="utf-8")
        except OSError:
            return False
        executable = os.access(Path(git_dir) / GUEST_RUSTC, os.X_OK)
    return (then.returncode == 0 and _hook_only(now, then.stdout)
            and mode.stdout.startswith("100755 ") == executable)


def _hook_only(now: str, then: str) -> bool:
    """Whether `now` is `then` with GUEST_RUSTC_CACHE_HOOK added once, directly before its last line `exec "$@"` (after
    the zkVM case, so no guest unit reaches it), and nothing else changed."""
    tail = GUEST_RUSTC_TAIL
    return (now.count(GUEST_RUSTC_CACHE_HOOK) == 1 and then.endswith(tail)
            and now == then[:-len(tail)] + GUEST_RUSTC_CACHE_HOOK + tail)


# sequencer.yml's v0.4.0 jobs build LEZ v0.4.0's sequencer, wallet, node and the live driver, and run the zone and
# attestation scripts (checkpoint/attestor/, scripts/ci/, lez/live/): the same rule with these trees.
SEQ_TREES = ("lez/", "crates/", "bridge/", "checkpoint/", "scripts/", ".cargo/", "Cargo.toml", "Cargo.lock",
             "rust-toolchain.toml", "rust-toolchain", "docs/privacy/generated")
SEQ_JOBS = ("sequencer-zone-v040", "sequencer-attest-v040", "sequencer-roundtrip-v040")
# sequencer-roundtrip-v040 builds and runs more than the other two: the `ferrata` tool and its clients from cli/
# (cli/v040/ci-roundtrip.sh archives HEAD and builds them with cli/v040/build.sh; roundtrip.sh and roundtrip-clients.sh
# run them, the release through cli/src/flow.rs), the vault with Foundry (vault/), attest-monitor (monitor/) and the
# bridge module's calls example (modules/): those trees count whole for it, but cli/results/ (records it never reads).
SEQ_JOB_TREES = {"sequencer-roundtrip-v040": ("cli/", "vault/", "monitor/", "modules/")}
SEQ_JOB_NOT_READ = {"sequencer-roundtrip-v040": ("cli/results/",)}


def _seq_trees(job: str) -> tuple:
    """The trees whose every file sequencer.yml's job `job` counts as read (SEQ_TREES, and the job's own)."""
    return SEQ_TREES + SEQ_JOB_TREES.get(job, ())
# ci.yml's v0.4.0 jobs (lez-040, lez-040-privacy, lez-040-guests) build and run only these trees (the harness and
# updater workspaces with their path dependencies, the guests, the privacy suite's two halves, the shard map, the
# fetch and toolchain scripts they call). A changed file outside them counts as read by those jobs only if a
# non-comment line of that code, or of the job's own lines in the workflow, names it or a directory below the top
# level holding it (a file a job's code never names, e.g. a script only the sequencer jobs run, cannot change what
# these jobs do). The sequencer jobs count all of scripts/ and the trees in SEQ_TREES, and outside them what their
# code names (their scripts call into far more of the tree, the attestation job's dynamic load among them).
CI_YML_TREES = ("lez/", "crates/", "bridge/", "checkpoint/crates/", "checkpoint/fidelity-lez-0-4-0/", "vault/",
                "scripts/ci/", "scripts/privacy/", "scripts/guest-rustc", "bench/", ".cargo/", "Cargo.toml",
                "Cargo.lock", "rust-toolchain.toml", "rust-toolchain", "docs/privacy/generated")
# (Not scripts/ whole, as for the sequencer jobs: nothing ci.yml's v0.4.0 jobs run loads a scripts/ file by a computed
# path; the loaders there, lez/scripts/fetch-*.py and bench/perf's tools, fetch fixtures or summarize and are run by no
# job. scripts/guest-rustc runs guest-rustc.py by its own directory, so both are in. Other scripts/ files count when
# the jobs' code or steps name them, e.g. scripts/fetch-upstream.sh and scripts/vault_libs.py.)
_CODE_SKIP = (".md", ".json", ".txt", ".log", ".tsv", ".jsonl", ".ssz", ".bin", ".gz", ".zst", ".tar")
# Scripts run only when something names them (a step, a built source, or a script already counted): a Python test or a
# shell script in the same trees that the job never runs cannot change what it does.
SCRIPT_KINDS = (".sh",)  # Python loads modules by name (importlib, sys.path): counted whole


_BLOBS: dict = {}  # (git_dir, commit) -> {path: its text, or None when not UTF-8}: the files _named_by_code read there


def _blobs_at(git_dir, commit: str, paths: list) -> dict:
    """The text of each of `paths` in `commit`'s tree (None for a file that is not UTF-8 text), read with one
    `git cat-file --batch` for those not read before (a commit's files do not change)."""
    import subprocess
    commit = resolve(git_dir, commit)
    cache = _BLOBS.setdefault((str(git_dir), commit), {})
    wanted = [p for p in paths if p not in cache]
    if wanted:
        out = subprocess.run(["git", "cat-file", "--batch"], cwd=git_dir, capture_output=True,
                             input="".join(f"{commit}:{p}\n" for p in wanted).encode()).stdout
        at = 0
        for p in wanted:
            end = out.index(b"\n", at)
            header = out[at:end].split()
            at = end + 1
            if len(header) != 3:  # "<query> missing" (or ambiguous): no content follows
                cache[p] = None
                continue
            size = int(header[2])
            data = out[at:at + size]
            at += size + 1  # every object --batch prints is followed by its content, a tree's or a commit's too
            if header[1] != b"blob":  # not a file
                cache[p] = None
                continue
            try:
                cache[p] = data.decode("utf-8")
            except UnicodeDecodeError:
                cache[p] = None
    return {p: cache[p] for p in paths}


def _named_by_ci_yml_code(git_dir, wf_text: str, jobs: tuple, paths: list) -> list:
    return _named_by_code(git_dir, wf_text, jobs, paths, CI_YML_TREES)


def _named_by_code(git_dir, wf_text: str, jobs: tuple, paths: list, trees: tuple = None,
                   head: str | None = None, memo: dict | None = None) -> list:
    """Those of `paths` (outside `trees`, default CI_YML_TREES) that the jobs' code or steps name. The code is every
    file of those trees but scripts (shell, Python), and a script there only once the steps or code already counted
    name it (a script nothing the jobs run names, such as a live run's hook or another job's test, is not run by them).
    The code is the working tree's (git's index), or, given `head`, that commit's tree. `memo`: a dict that one run of a
    check passes to all its calls, so that the same code is read, and each name searched in it, once."""
    if not paths:
        return []
    trees = trees or CI_YML_TREES
    memo, key = ({} if memo is None else memo), (str(git_dir), wf_text, jobs, trees, head)
    if key not in memo:
        memo[key] = (_code_of_jobs(git_dir, wf_text, jobs, trees, head), {})
    blob, seen = memo[key]

    # the file's path, or a directory holding it (below the top level), named as a whole: not as the start of a longer
    # path (code naming deploy/testnet/web/... names that directory, not deploy/testnet/)
    def named(k):
        if k not in seen:  # (the plain search first: it is much faster, and most names are nowhere in the code)
            seen[k] = k in blob and re.search(re.escape(k) + r"/?(?![A-Za-z0-9_./-])", blob) is not None
        return seen[k]

    def names(f):
        parts = f.split("/")
        return [f] + ["/".join(parts[:i]) for i in range(2, len(parts))]
    return [f for f in paths if any(named(k) for k in names(f))]


def _code_of_jobs(git_dir, wf_text: str, jobs: tuple, trees: tuple, head: str | None) -> str:
    """The code _named_by_code searches, as one text."""
    import subprocess
    roots = [t.rstrip("/") for t in trees]
    if head:  # the tree at `head`: its paths under the trees (a pathspec's match: the path, or a path below it)
        head = resolve(git_dir, head)
        listed = [f for f in subprocess.run(["git", "ls-tree", "-r", "-z", "--name-only", head], cwd=git_dir,
                                            capture_output=True, text=True).stdout.split("\0")
                  if any(f == r or f.startswith(r + "/") for r in roots)]
    else:
        listed = subprocess.run(["git", "ls-files", "-z", "--", *roots], cwd=git_dir, capture_output=True,
                                text=True).stdout.split("\0")
    files = [f for f in listed
             if f and not f.endswith(_CODE_SKIP) and f != "scripts/ci/row-tests.toml"
             and not f.startswith("scripts/verifylib/") and not re.match(r"scripts/test_verify[^/]*\.py$", f)]
    bodies = _blobs_at(git_dir, head, files) if head else {}

    def code_lines(rel):
        try:
            body = bodies[rel] if head else (Path(git_dir) / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError, KeyError):
            return []
        if body is None:
            return []
        return [ln for ln in body.splitlines() if not ln.strip().startswith(("#", "//", "*", "--", ";"))]

    # (verify.py's checks and their tamper tests name records and sources to re-check them; no job runs them)
    lines = [ln for j in jobs for ln in _job_spec_steps(wf_text, j)]
    for rel in files:
        if not rel.endswith(SCRIPT_KINDS):
            lines += code_lines(rel)
    scripts, blob, grew = [f for f in files if f.endswith(SCRIPT_KINDS)], "\n".join(lines), True
    while grew:  # scripts named by what counts so far, until no more
        grew = False
        for rel in list(scripts):
            if rel in blob:
                blob += "\n" + "\n".join(code_lines(rel))
                scripts.remove(rel)
                grew = True
    return blob


@check(id="lez040-ci-gates", family="docs", mode="offline", rows=(), evidence=(314, 317), needs=("python3", "git"),
       title="The v0.4.0 CI jobs gate only on a run that passed as written, on a tree with this tree's inputs",
       what="each v0.4.0 job of ci.yml and sequencer.yml (lez-040, lez-040-privacy, lez-040-guests, sequencer-zone-v040, "
            "sequencer-attest-v040, sequencer-roundtrip-v040): without continue-on-error only if a recorded run of it (every matrix shard) passed "
            "at a commit whose job steps in the workflow equal this tree's and where no file a job may read differs from "
            "this tree (docs other than the privacy tables and those the jobs' code names, verify.py's checks and tests, "
            "run records, the workflows' other lines and Markdown outside the built trees may; for ci.yml's jobs also a "
            "file outside the trees they build that their code never names)",
       against="the workflows; GitHub's run records (docs/port-v0.4.0/ci-*/run.json) and the box runs' records "
               "(e2e/runs/ci-zone-v040*/, e2e/runs/ci-sequencer-attest-v040*/); git's trees at the runs' commits",
       # The run records it reads, by name (not docs/port-v0.4.0/ whole: lez040-catalogue counts a record as re-checked
       # when another lez040 check has it among its inputs).
       inputs=(".github/workflows/ci.yml", ".github/workflows/sequencer.yml", "docs/port-v0.4.0/ci-6a539b7f",
               "docs/port-v0.4.0/ci-82594a81", "docs/port-v0.4.0/ci-seq-82594a81", "docs/port-v0.4.0/ci-51a246c2",
               "docs/port-v0.4.0/ci-seq-51a246c2",
               "docs/port-v0.4.0/ci-8489a055",
               "docs/port-v0.4.0/ci-seq-8489a055",
               "docs/port-v0.4.0/ci-seq-e7583f49",
               "docs/port-v0.4.0/ci-9ee0aabd",
               "docs/port-v0.4.0/ci-seq-9ee0aabd",
               "docs/port-v0.4.0/ci-e267e2c7",
               "docs/port-v0.4.0/ci-seq-e267e2c7",
               "docs/port-v0.4.0/ci-64a93fdc",
               "docs/port-v0.4.0/ci-seq-64a93fdc",
               "docs/port-v0.4.0/ci-f078d040",
               "docs/port-v0.4.0/ci-seq-f078d040",
               "docs/port-v0.4.0/ci-3ddf5c24",
               "docs/port-v0.4.0/ci-seq-3ddf5c24",
               "docs/port-v0.4.0/ci-seq-aba973eb",
               "docs/port-v0.4.0/ci-bad8d7ca",
               "docs/port-v0.4.0/ci-seq-bad8d7ca",
               "docs/port-v0.4.0/ci-3cca62f7",
               "docs/port-v0.4.0/ci-seq-3cca62f7",
               "docs/port-v0.4.0/ci-f4ec1aac",
               "docs/port-v0.4.0/ci-seq-f4ec1aac",
               "docs/port-v0.4.0/ci-c0be052a",
               "docs/port-v0.4.0/ci-seq-c0be052a",
               "docs/port-v0.4.0/ci-3fc1253d",
               "docs/port-v0.4.0/ci-seq-3fc1253d",
               "docs/port-v0.4.0/ci-18d2ea27",
               "docs/port-v0.4.0/ci-seq-18d2ea27",
               "docs/port-v0.4.0/ci-3e67041e",
               "docs/port-v0.4.0/ci-seq-3e67041e",
               "docs/port-v0.4.0/ci-72939ed6",
               "docs/port-v0.4.0/ci-seq-72939ed6",
               "docs/port-v0.4.0/ci-cb631796",
               "docs/port-v0.4.0/ci-seq-cb631796",
               "docs/port-v0.4.0/ci-d8a725f4",
               "docs/port-v0.4.0/ci-seq-d8a725f4",
               "docs/port-v0.4.0/ci-box-992bdab0", CI_ZONE,
               SEQ_ATTEST, CI_ZONE + "-gate", SEQ_ATTEST + "-gate", CI_ZONE + "-gate-2", SEQ_ATTEST + "-gate-2",
               # what lez040-run-ci reads to hold GitHub's records (_ci_record, through _gate_runs)
               IDS_V040, "docs/image-ids.md", "checkpoint/attestor/check_zone_v040.py", "scripts/ci/sequencer-attest.sh",
               "scripts/ci/sequencer-records.sh", "scripts/ci/sequencer-roundtrip.sh"))
def ci_gates(ctx):
    import subprocess
    git_dir = getattr(ctx, "git_dir", None) or ctx.root
    # Tests only (the command line never sets it): the commit whose tree is under check instead of HEAD and the working
    # tree, with ctx.root holding that commit's workflows (a fixture pinned to the commit its runs of record stand for).
    head = getattr(ctx, "git_head", None)
    head = resolve(git_dir, head) if head else head
    problems, lines = [], []
    runs = _gate_runs(ctx)
    filtered, memo, since = {}, {}, {}  # memo, since: what this run has read of the tree and of each run's changes
    for job, (wf, display) in GATE_JOBS.items():
        text = (ctx.root / wf).read_text(encoding="utf-8")
        steps_now = _job_spec_steps(text, job)
        if not steps_now:
            problems.append(f"{wf}: no job {job}")
            continue
        part = text.split(f"\n  {job}:\n", 1)[1]
        if _has_filter_pair(_yaml_lines(re.split(r"\n  [A-Za-z0-9_-]+:\n", "\n" + part, maxsplit=1)[0])):
            if wf not in filtered:
                filtered[wf] = _main_push_filtered(ctx.root, wf)
            if job not in filtered[wf]:
                problems.append(f"{wf}: {job} runs under `needs.changes.outputs.heavy`, but that does not hold on every "
                                "push to main (check-row-tests.py's main_push_filter)")
                continue
        header = text.split(f"\n  {job}:\n", 1)[1].split("\n    steps:\n", 1)[0]
        flag = re.search(r"^    continue-on-error:\s*(.+?)\s*$", header, re.M)
        guarded = bool(flag) and flag.group(1).strip("'\"").lower() == "true"  # an expression needs a run like false
        shards = re.search(r"shard: \[([^\]]*)\]", "\n".join(steps_now))
        names = [display.format(shard=s.strip()) for s in shards.group(1).split(",")] if shards else [display]
        if guarded:
            lines.append(f"{job}: continue-on-error (shown, not gating)")
            continue
        qualified = []
        for name in names:
            ok, why = None, []
            for rel, commit, outcomes in runs:
                if not outcomes.get(name):
                    continue
                at = resolve(git_dir, commit)  # the run's commit as GitHub ran it, read at the commit that replaced it
                then = subprocess.run(["git", "show", f"{at}:{wf}"], cwd=git_dir, capture_output=True, text=True)
                if then.returncode != 0:
                    why.append(f"{rel}: commit {commit[:8]} not in this clone")
                    continue
                if any(_job_spec_steps(then.stdout, j) != _job_spec_steps(text, j) for j in (job,) + PARSED_JOBS.get(job, ())):
                    why.append(f"{rel}: the job's steps (or a job its code parses) changed since {commit[:8]}")
                    continue
                if subprocess.run(["git", "merge-base", "--is-ancestor", at, head or "HEAD"], cwd=git_dir,
                                  capture_output=True).returncode:
                    why.append(f"{rel}: {commit[:8]} is not an ancestor of this tree")
                    continue
                if at not in since:
                    since[at] = _changed_since(git_dir, at, head)
                changed = since[at]
                if changed:  # files outside the trees the workflow's v0.4.0 jobs build count only if their code names them
                    trees, jobs = (CI_YML_TREES, CI_YML_JOBS) if wf.endswith("ci.yml") else (_seq_trees(job), SEQ_JOBS)
                    outside = [f for f in changed if not f.startswith(trees)]
                    named = set(_named_by_code(git_dir, text, (job,) + PARSED_JOBS.get(job, ()), outside, trees, head,
                                               memo))
                    changed = [f for f in changed if (f.startswith(trees) or f in named)
                               and not f.startswith(SEQ_JOB_NOT_READ.get(job, ()))]
                if changed:
                    why.append(f"{rel}: {len(changed)} file(s) a job may read changed since {commit[:8]} "
                               f"({', '.join(changed[:3])}{', ...' if len(changed) > 3 else ''})")
                    continue
                ok = f"{rel} at {commit[:8]}"
                break
            if ok is None:
                problems.append(f"{wf}: {job} gates, but no recorded run of '{name}' passed on a tree with this tree's "
                                f"files and the job's steps" + (": " + "; ".join(why) if why else ""))
            else:
                qualified.append(f"{name}: {ok}")
        if qualified:
            lines.append(f"{job}: gates; " + "; ".join(qualified))
    fail_if(problems, "the v0.4.0 jobs' gating")
    return lines
