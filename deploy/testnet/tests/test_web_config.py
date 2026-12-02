#!/usr/bin/env python3
"""deploy/testnet/web-config.py (install-web.sh's step 5) on a stand-in web root: the messaging module (a messages v2
client) uses v2, v1 named as legacy, and is left off without v2, never pointed at v1. The wallet's inbox and names
panels use the program their bundled client is written for: the wallet as this repository bundles it (v1 clients) gets
v1, also where v2 is deployed and a v2 config was served before (the fault found on the live network: the panels
pointed at programs their clients do not speak); a wallet with v2 clients gets v2 (v1 as legacy) and is left off
without it; an unrecognised client is left off. The explorer's catalogue keeps v1; what the host set in a served config
and the bundle leaves empty is kept, the live file's values first (a hand-set lezReady false stays false) and the copy
served after the last good run filling only what the live file lacks or leaves null, also when the last run stopped
after installing the bundle's raw configs; the module's rpc is the site's own; files, /AGENTS.md included, are written
whole (a new file renamed over the old); the program streams' AGENTS sections and the host's limits are in /AGENTS.md
once, also after a second run. On LEZ v0.4.0 (V040-REDEPLOY.md H3) the wallet's bridge settings are the host's own:
filled from the bridge ferrata-bridge-start started, rc3's served vault and configId refused (before and after that
start, nothing written), the same vault's hand edits kept; the explorer names the vault; --check compares the served
settings field by field with the host's records and the rc3 archive. The explorer's catalogue on v0.4.0 (M3): `lez`,
each row's crate, image id, binary sha256 and size and the known images from lez/results/v0.4.0/ids-v0.4.0.tsv, no
release candidate's image left; programs.json publishing another image, or a row with no v0.4.0 build, refused.
On LEZ v0.4.1 (V041-REDEPLOY.md §3.5, LEZ #1168) the wallet also pins the chain's zone as its "zoneId", written
verbatim from the host's zone id record (a zone carried in a config served before loses to it); without the record,
or with one that is not a zone id's 64 lower-case hex digits, the run stops with nothing written; on rc3 and v0.4.0
no zoneId is written and the record is not read, their outputs unchanged byte for byte (a malformed record ignored);
--check on v0.4.1 refuses a served pin that is not the record's and stops without the record.
Run: python3 -I deploy/testnet/tests/test_web_config.py"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "web-config.py"
SCRATCH = HERE.parents[2] / ".scratch"   # temporary sites go under the tree's ignored .scratch/, never /tmp
SCRATCH.mkdir(exist_ok=True)
BUNDLE = HERE.parent / "web" / "wallet"  # the wallet as this repository bundles it
CLIENTS = ("vendor/names.js", "msg/ferrata-msg.js")
STAND_IN = {"v1": ("const SEED_DOMAIN = enc.encode('ferrata-names/v1/name/');\n", "const SALT = utf8('ferrata-msg/v1');\n"),
            "v2": ("const SEED_DOMAIN = enc.encode('ferrata-names/v2/name/');\n",
                   "const SALT = utf8('ferrata-msg/v1');\nconst PDA_DOMAIN = utf8('ferrata-msg/v2/');\n")}
FAILED = []
MSG1, MSG2, NAMES1, NAMES2 = "ExZx" + "1" * 40, "Gnqr" + "2" * 40, "4EBU" + "3" * 40, "JCx9" + "4" * 40
ATT, BRIDGE = "6f9z" + "5" * 40, "36iq" + "6" * 40
RAW_WALLET = {"network": "bundle", "rpc": "/rpc", "msg": {"program": None}, "names": {"program": None},
              "bridge": {"program": None, "vault": None, "evmChainId": 11155111}}


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def site(root, v2, clients="bundle", served_bridge=True):
    """A web root as install-web.sh leaves it before step 5; `clients`: the wallet's own ("bundle"), stand-ins written
    for v1 or v2, or none (a wallet whose clients are not recognised); `served_bridge`: the wallet config served before
    names a bridge (vault, token), as an rc3 host's does."""
    www, stage, here, served = root / "www", root / "stage", root / "here", root / "served"
    for d in (www / "msg", www / "wallet", stage / "msg", stage / "names", served, here / "host" / "www"):
        d.mkdir(parents=True, exist_ok=True)
    for i, rel in enumerate(CLIENTS):
        dst = www / "wallet" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if clients == "bundle":
            shutil.copyfile(BUNDLE / rel, dst)
        elif clients in STAND_IN:
            dst.write_text(STAND_IN[clients][i])
    progs = {"ferrata_attestation": {"program_account": ATT}, "ferrata_bridge_b1": {"program_account": BRIDGE},
             "ferrata_msg": {"program_account": MSG1}, "ferrata_names": {"program_account": NAMES1}}
    if v2:
        progs |= {"ferrata_msg_v2": {"program_account": MSG2}, "ferrata_names_v2": {"program_account": NAMES2}}
    (www / "programs.json").write_text(json.dumps({"programs": progs, "instances": {"sepolia": {"instance_id": "0x" + "ab" * 32}}}))
    (www / "config.json").write_text(json.dumps({"programs": [{"key": "msg", "account": ""}, {"key": "names", "account": ""},
                                                              {"key": "attestation", "account": ""}]}))
    (www / "msg" / "config.json").write_text(json.dumps({"rpc": None, "program": None, "legacy_program": MSG1, "note": "n"}))
    (www / "wallet" / "config.json").write_text(json.dumps(RAW_WALLET))
    # What the live host served before the fix: the wallet's panels on v2.
    (served / "wallet-config.json").write_text(json.dumps(
        {**({"bridge": {"program": BRIDGE, "vault": "0x1949", "token": {"symbol": "TUSD"}}} if served_bridge else {}),
         "msg": {"program": MSG2, "legacyProgram": MSG1}, "names": {"program": NAMES2}}))
    (served / "msg-config.json").write_text(json.dumps({"rpc": "https://old-name.example/rpc", "program": MSG1}))
    (www / "AGENTS.md").write_text("# AGENTS.md\n\nat most 100 blocks per call on {{HOST}}\n\n## Names (`ferrata_names` v2) — for agents\n\nv2\n")
    (stage / "names" / "AGENTS.md").write_text("## Names (`ferrata_names` v2) — for agents\n\nv2\n")
    (stage / "msg" / "AGENTS-section.md").write_text("## Encrypted messages (`ferrata_msg_v2`)\n\nv2 on {{HOST}}\n")
    (here / "host" / "www" / "AGENTS-limits.md").write_text("## Limits of the public endpoints\n\nlimits\n")
    return www, stage, here, served


def run(www, stage, here, served, tag=None, bridge=None, args=None, faucet=None, zone=None):
    """web-config.py on the stand-in site; the host's bridge records (bridge.env, config.json) are BRIDGE's, a directory
    (none there by default: no bridge started), never this machine's /etc or /var; the chain's zone id record
    (zone-id.txt, V041-REDEPLOY.md §3.5) holds ZONE's contents, none by default, never /var/lib's."""
    env = os.environ.copy()
    env.pop("FERRATA_LEZ_TAG", None)
    if tag is not None:
        env["FERRATA_LEZ_TAG"] = tag
    bridge = bridge or (www.parent / "no-bridge")
    record = www.parent / "zone-id.txt"
    if zone is not None:
        record.write_text(zone)
    env.update(FERRATA_BRIDGE_DIR=str(bridge), FERRATA_BRIDGE_ENV=str(bridge / "bridge.env"),
               FERRATA_LEZ_TAG_FILE=str(www.parent / "no-host-record"), FERRATA_ZONE_ID_FILE=str(record),
               FERRATA_FAUCET_ACCOUNTS=str(faucet or (www.parent / "no-faucet-accounts.json")))
    argv = args or [str(www), "net.example", str(here), "50", str(stage), str(served)]
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *argv], capture_output=True, text=True, timeout=60, env=env)


def configs(v2, clients, tag=None):
    """(the messaging module's config, the wallet's) after a run on a fresh stand-in site (on v0.4.0 a regenesis: no
    bridge served before)."""
    with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
        www, stage, here, served = site(pathlib.Path(d), v2, clients, served_bridge=tag != "v0.4.0")
        r = run(www, stage, here, served, tag)
        if r.returncode != 0:
            return {}, {"error": r.stderr[-300:]}
        return json.loads((www / "msg" / "config.json").read_text()), json.loads((www / "wallet" / "config.json").read_text())


with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
    www, stage, here, served = site(pathlib.Path(d), v2=True)
    agents_inode = (www / "AGENTS.md").stat().st_ino
    r = run(www, stage, here, served)
    check("runs", r.returncode == 0)
    check("/AGENTS.md written whole: a new file renamed over the old, not rewritten in place",
          (www / "AGENTS.md").stat().st_ino != agents_inode)
    m = json.loads((www / "msg" / "config.json").read_text())
    check("messaging module: the v2 program, v1 as its legacy program, the site's own rpc (not a name served before)",
          m["program"] == MSG2 and m["legacy_program"] == MSG1 and m["rpc"] == "https://net.example/rpc" and m["note"] == "n")
    w = json.loads((www / "wallet" / "config.json").read_text())
    check("wallet as this repository bundles it (v1 clients, by their seed domains): messages and names v1, no legacy "
          "entry, with v2 deployed and over the v2 config served before", w["msg"] == {"program": MSG1} and w["names"] == {"program": NAMES1})
    check("wallet: the host's bridge settings kept where the bundle has none, the bundle's where it has one",
          w["bridge"]["vault"] == "0x1949" and w["bridge"]["token"] == {"symbol": "TUSD"} and w["bridge"]["evmChainId"] == 11155111
          and w["bridge"]["program"] == BRIDGE and w["attestation"]["program"] == ATT)
    e = json.loads((www / "config.json").read_text())
    acc = {p["key"]: p["account"] for p in e["programs"]}
    check("explorer: its catalogue keeps v1 (the IDL and image it reads)", acc["msg"] == MSG1 and acc["attestation"] == ATT)
    a = (www / "AGENTS.md").read_text()
    check("AGENTS.md: each section once (names v2 already there, messages v2 and the limits appended), the host named",
          a.count("## Names (`ferrata_names` v2)") == 1 and a.count("## Encrypted messages (`ferrata_msg_v2`)") == 1
          and a.count("## Limits of the public endpoints") == 1 and "v2 on net.example" in a and "at most 50 blocks per call" in a)
    run(www, stage, here, served)
    check("a second run changes nothing", (www / "AGENTS.md").read_text() == a and json.loads((www / "wallet" / "config.json").read_text()) == w)
    check("each file written whole: no temporary file left", not list(www.rglob("*.tmp")))
    # A run stopped after installing the bundle's raw configs (step 3), before step 5: the configs last served, kept
    # outside the stage, still hold the host's values, and the next run restores them.
    (www / "wallet" / "config.json").write_text(json.dumps(RAW_WALLET))
    (served / "wallet-config.json").write_text(json.dumps(w))
    run(www, stage, here, served)
    check("after a run stopped half way, the next one restores the host's values from the configs last served",
          json.loads((www / "wallet" / "config.json").read_text()) == w)

m, w = configs(v2=True, clients="v2")
check("a wallet with v2 clients: messages and names v2, messages v1 as legacy",
      w.get("msg") == {"program": MSG2, "legacyProgram": MSG1} and w.get("names") == {"program": NAMES2})
m, w = configs(v2=False, clients="bundle")
check("v1 alone: the messaging module left off (program null, also over a v1 program served before), v1 kept as legacy; "
      "the wallet as bundled (v1 clients) on v1",
      m.get("program") is None and m.get("legacy_program") == MSG1 and m.get("rpc") == "https://net.example/rpc"
      and w.get("msg") == {"program": MSG1} and w.get("names") == {"program": NAMES1})
m, w = configs(v2=False, clients="v2")
check("v1 alone, a wallet with v2 clients: its panels left off, never pointed at v1",
      (w.get("msg") or {}).get("program", "") is None and (w.get("names") or {}).get("program", "") is None)
m, w = configs(v2=True, clients="none")
check("a wallet whose clients are not recognised: its panels left off, whatever was served before",
      w.get("msg") == {"program": None} and w.get("names") == {"program": None})
m, w = configs(v2=True, clients="v1")
check("stand-in v1 clients read as v1 (the markers, not the bundle's other text)",
      w.get("msg") == {"program": MSG1} and w.get("names") == {"program": NAMES1})
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
    www, stage, here, served = site(pathlib.Path(d), v2=True)
    # The live file as this run found it (install-web.sh copies it into the stage before step 3): the operator closed
    # deposits and moved fromBlock after the last good run, whose served copy still says otherwise.
    (stage / "live-configs").mkdir()
    (stage / "live-configs" / "wallet-config.json").write_text(json.dumps(
        {"bridge": {"program": BRIDGE, "vault": "0x1949", "lezReady": False, "fromBlock": 12200000, "configId": None}}))
    (served / "wallet-config.json").write_text(json.dumps(
        {"bridge": {"program": BRIDGE, "vault": "0x1111", "lezReady": True, "fromBlock": 12196188, "configId": "0x37",
                    "token": {"symbol": "TUSD"}}}))
    run(www, stage, here, served)
    b = json.loads((www / "wallet" / "config.json").read_text())["bridge"]
    check("the live file's values win over the copy served after the last good run (lezReady false stays false, the "
          "vault and fromBlock as set live); that copy fills only what the live file lacks or leaves null (token, configId)",
          (b["lezReady"], b["fromBlock"], b["vault"], b["configId"], b["token"]) == (False, 12200000, "0x1949", "0x37", {"symbol": "TUSD"}))
for tag, network in ((None, "Ferrata LEZ testnet (rc3)"), ("v0.4.0-rc3", "Ferrata LEZ testnet (rc3)"),
                     ("v0.4.0", "Ferrata LEZ testnet (v0.4.0)")):
    m, w = configs(v2=True, clients="v1", tag=tag)
    check("wallet network label for FERRATA_LEZ_TAG=" + repr(tag), w.get("network") == network)
for tag, node in ((None, "0.3.5-rc.1"), ("v0.4.0-rc3", "0.3.5-rc.1"), ("v0.4.0", "0.4.0-rc.2")):
    with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
        www, stage, here, served = site(pathlib.Path(d), v2=True, served_bridge=tag != "v0.4.0")
        r = run(www, stage, here, served, tag)
        e = json.loads((www / "config.json").read_text()) if r.returncode == 0 else {}
    check("explorer: the Logos Blockchain node release for FERRATA_LEZ_TAG=" + repr(tag),
          (e.get("bedrock") or {}).get("node_version") == node)

# LEZ v0.4.0 (V040-REDEPLOY.md H3): the wallet's bridge settings are this host's own. RC3_VAULT and RC3_ID: what the rc3
# network's wallet served; VAULT, CONFIG_ID, FROM: the v0.4.0 bridge ferrata-bridge-start started.
RC3_VAULT, RC3_ID = "0x" + "19" * 20, "0x" + "37" * 32
VAULT, CONFIG_ID, FROM, BRIDGE040 = "0x" + "ab" * 20, "0x" + "c4" * 32, 9_876_543, "7e39" + "7" * 40


def v040_site(root, served_bridge=None, started=True):
    """A v0.4.0 host's web root (programs.json publishing ferrata_bridge) and, STARTED, its bridge records as
    ferrata-bridge-configure and ferrata-bridge-start leave them (the vault in checksum case, as an operator types it)."""
    www, stage, here, served = site(root, v2=True, served_bridge=False)
    progs = json.loads((www / "programs.json").read_text())
    progs["programs"]["ferrata_bridge"] = {"program_account": BRIDGE040}
    (www / "programs.json").write_text(json.dumps(progs))
    (www / "config.json").write_text(json.dumps({"programs": [], "bridge": {"chain_id": 11155111, "vault": ""}}))
    if served_bridge is not None:
        (served / "wallet-config.json").write_text(json.dumps({"bridge": served_bridge}))
    bridge = root / "bridge"
    bridge.mkdir()
    if started:
        (bridge / "config.json").write_text(json.dumps({"vault": VAULT, "configId": CONFIG_ID, "preimage": "0x00"}))
        (bridge / "params.json").write_text(json.dumps({"lezConfigId": CONFIG_ID}))
        (bridge / "bridge.env").write_text(f"FERRATA_ETH_RPC=https://rpc.example\nFERRATA_VAULT=0x{'AB' * 20}\n"
                                           f"FERRATA_CHAIN_ID=11155111\nFERRATA_FROM_BLOCK={FROM}\n")
    return www, stage, here, served, bridge


def wallet_bridge(www):
    return json.loads((www / "wallet" / "config.json").read_text())["bridge"]


def rc3_env(bridge, vault=RC3_VAULT, chain=11155111, from_block=12196188):
    """bridge.env as ferrata-bridge-start wrote it for VAULT (rc3's: what a regenesis can leave in place)."""
    (bridge / "bridge.env").write_text(f"FERRATA_ETH_RPC=https://rpc.example\nFERRATA_VAULT={vault}\n"
                                       f"FERRATA_CHAIN_ID={chain}\nFERRATA_FROM_BLOCK={from_block}\n")


def unchanged(www, before):
    return all((www / f).read_bytes() == b for f, b in before.items())


def snapshot(www):
    return {f: (www / f).read_bytes() for f in ("wallet/config.json", "config.json", "msg/config.json")}


with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # the regenesis as V040-REDEPLOY.md §3.3 leaves it: nothing served
    www, stage, here, served, bridge = v040_site(pathlib.Path(d), started=False)
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0, no bridge started yet, nothing carried: runs, the wallet names no vault and no configId",
          r.returncode == 0 and wallet_bridge(www).get("vault") is None and wallet_bridge(www).get("configId") is None)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # R2-H1: rc3's bridge.env left in place, no v0.4.0 records yet
    www, stage, here, served, bridge = v040_site(pathlib.Path(d), started=False)
    rc3_env(bridge)
    r = run(www, stage, here, served, "v0.4.0", bridge)
    e = json.loads((www / "config.json").read_text())
    check("v0.4.0, rc3's bridge.env alone (no config.json): no started bridge, so nothing of rc3's filled into the "
          "wallet or the explorer", r.returncode == 0 and wallet_bridge(www).get("vault") is None
          and wallet_bridge(www).get("fromBlock") is None and e["bridge"]["vault"] == "", r.stderr)
    (bridge / "config.json").write_text(json.dumps({"vault": VAULT, "configId": CONFIG_ID, "preimage": "0x00"}))
    (bridge / "params.json").write_text(json.dumps({"lezConfigId": CONFIG_ID}))
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0, the new configuration made, rc3's bridge.env still there (another vault): no started bridge, "
          "nothing filled from either (not the new configId either)", r.returncode == 0
          and (wallet_bridge(www).get("vault"), wallet_bridge(www).get("configId"), wallet_bridge(www).get("fromBlock")) == (None, None, None),
          r.stderr)
    (served / "wallet-config.json").write_text(json.dumps({"bridge": {"vault": VAULT, "configId": CONFIG_ID}}))
    before = snapshot(www)
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0, a wallet naming a vault while the records describe no started bridge: refused with why, no file "
          "written", r.returncode != 0 and "has no started bridge" in r.stderr and "names the vault" in r.stderr
          and unchanged(www, before), r.stderr)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # H3: the rc3 web root left in place, no v0.4.0 bridge yet
    www, stage, here, served, bridge = v040_site(pathlib.Path(d), {"program": BRIDGE, "vault": RC3_VAULT, "configId": RC3_ID,
                                                                   "lezReady": True, "fromBlock": 12196188}, started=False)
    before = snapshot(www)
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0, rc3's served vault and configId carried, no bridge started: refused, no file written",
          r.returncode != 0 and "has no started bridge" in r.stderr and "Traceback" not in r.stderr and unchanged(www, before),
          r.stderr)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # records that name the same vault and contradict each other
    www, stage, here, served, bridge = v040_site(pathlib.Path(d))
    (bridge / "params.json").write_text(json.dumps({"lezConfigId": "0x" + "d5" * 32}))
    before = snapshot(www)
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0, config.json's configId not params.json's lezConfigId: stops, no file written",
          r.returncode != 0 and "contradict each other" in r.stderr and unchanged(www, before), r.stderr)
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www)])
    check("--check on contradicting records: stops", c.returncode != 0 and "contradict each other" in c.stderr, c.stderr)
    (bridge / "params.json").unlink()
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0, no params.json beside config.json: stops", r.returncode != 0 and "contradict each other" in r.stderr, r.stderr)
    (bridge / "params.json").write_text(json.dumps({"lezConfigId": CONFIG_ID}))
    rc3_env(bridge, vault="0x" + "ab" * 20, chain=1)
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0, a bridge.env naming another chain than Sepolia: stops", r.returncode != 0
          and "are not a started Sepolia bridge's" in r.stderr and unchanged(www, before), r.stderr)
for label, carried, said in (
        ("rc3's vault carried while another bridge runs", {"vault": RC3_VAULT, "configId": RC3_ID}, "bridge vault is"),
        ("the right vault carried with another configuration's configId", {"vault": VAULT, "configId": RC3_ID}, "bridge configId is"),
        ("the right vault carried naming another chain, under a bundle that leaves the chain empty",
         {"vault": VAULT, "evmChainId": 1}, "bridge evmChainId is"),
        ("the right vault carried with a later fromBlock (it would hide earlier deposits)", {"vault": VAULT, "fromBlock": FROM + 100},
         "bridge fromBlock is")):
    with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
        www, stage, here, served, bridge = v040_site(pathlib.Path(d), carried)
        if "evmChainId" in carried:   # this tree's bundle names Sepolia, so a carried chain only reaches a bundle without one
            (www / "wallet" / "config.json").write_text(json.dumps({**RAW_WALLET, "bridge": {"program": None, "vault": None}}))
        before = snapshot(www)
        r = run(www, stage, here, served, "v0.4.0", bridge)
        check(f"v0.4.0, {label}: refused, no file written", r.returncode != 0 and said in r.stderr
              and "a value carried from another network or vault" in r.stderr and unchanged(www, before), r.stderr)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
    www, stage, here, served, bridge = v040_site(pathlib.Path(d))
    r = run(www, stage, here, served, "v0.4.0", bridge)
    b = wallet_bridge(www)
    check("v0.4.0, the bridge started, nothing carried: the wallet's program, vault (lower case), configId, chain and "
          "fromBlock are the host's records'",
          r.returncode == 0 and (b.get("program"), b.get("vault"), b.get("configId"), b.get("evmChainId"), b.get("fromBlock"))
          == (BRIDGE040, VAULT, CONFIG_ID, 11155111, FROM))
    e = json.loads((www / "config.json").read_text())
    check("v0.4.0: the explorer's bridge names the host's vault", e["bridge"] == {"chain_id": 11155111, "vault": VAULT})
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www)])
    check("--check: every field the host's (seven rows)", c.returncode == 0 and "FAIL" not in c.stdout
          and c.stdout.count("\nok ") + c.stdout.startswith("ok ") == 7, c.stdout)
    rc3 = pathlib.Path(d) / "rc3"
    (rc3 / "etc" / "ferrata").mkdir(parents=True)
    (rc3 / "srv" / "www" / "wallet").mkdir(parents=True)
    (rc3 / "etc" / "ferrata" / "bridge.env").write_text(f"FERRATA_VAULT={RC3_VAULT}\n")
    (rc3 / "srv" / "www" / "wallet" / "config.json").write_text(json.dumps({"bridge": {"vault": RC3_VAULT, "configId": RC3_ID}}))
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www), str(rc3)])
    check("--check with the rc3 archive: the vault and configId are not rc3's (nine rows)",
          c.returncode == 0 and c.stdout.count("ok ") == 9, c.stdout)
    (rc3 / "etc" / "ferrata" / "bridge.env").write_text(f"FERRATA_VAULT={VAULT}\n")
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www), str(rc3)])
    check("--check: a vault the rc3 network had refused", c.returncode == 1 and "FAIL the vault is none of the rc3" in c.stdout, c.stdout)
    (rc3 / "etc" / "ferrata" / "bridge.env").write_text(f"FERRATA_VAULT={RC3_VAULT}\n")
    (rc3 / "srv" / "www" / "wallet" / "config.json").write_text(json.dumps({"bridge": {"vault": RC3_VAULT, "configId": CONFIG_ID}}))
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www), str(rc3)])
    check("--check: a configId the rc3 wallet served refused", c.returncode == 1 and "FAIL the configId is not the rc3" in c.stdout, c.stdout)
    for field, value, said in (("fromBlock", FROM + 1, "bridge.fromBlock"), ("vault", "0x" + "AB" * 20, "bridge.vault"),
                               ("configId", RC3_ID, "bridge.configId"), ("program", BRIDGE, "bridge.program"),
                               ("evmChainId", 1, "bridge.evmChainId")):
        w = json.loads((www / "wallet" / "config.json").read_text())
        good = w["bridge"][field]
        w["bridge"][field] = value
        (www / "wallet" / "config.json").write_text(json.dumps(w))
        c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www)])
        check(f"--check: the wallet's {field} changed refused", c.returncode == 1 and f"FAIL wallet {said}" in c.stdout, c.stdout)
        w["bridge"][field] = good
        (www / "wallet" / "config.json").write_text(json.dumps(w))
    for field, value, said in (("vault", "0x" + "66" * 20, "FAIL explorer bridge.vault"), ("chain_id", 1, "FAIL explorer bridge.chain_id")):
        e = json.loads((www / "config.json").read_text())
        good = e["bridge"][field]
        e["bridge"][field] = value
        (www / "config.json").write_text(json.dumps(e))
        c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www)])
        check(f"--check: the explorer's {field} changed refused", c.returncode == 1 and said in c.stdout, c.stdout)
        e["bridge"][field] = good
        (www / "config.json").write_text(json.dumps(e))
    progs = json.loads((www / "programs.json").read_text())
    (www / "programs.json").write_text(json.dumps({**progs, "programs": {k: v for k, v in progs["programs"].items() if k != "ferrata_bridge"}}))
    w = json.loads((www / "wallet" / "config.json").read_text())
    w["bridge"]["program"] = None
    (www / "wallet" / "config.json").write_text(json.dumps(w))
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www)])
    check("--check: no bridge program published and none in the wallet refused (an empty value never matches)",
          c.returncode == 1 and "FAIL wallet bridge.program" in c.stdout, c.stdout)
    (www / "programs.json").write_text(json.dumps(progs))
    (bridge / "config.json").write_text(json.dumps({"vault": "0x" + "66" * 20, "configId": CONFIG_ID}))
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www)])
    check("--check when config.json describes another vault than bridge.env: no started bridge, stops",
          c.returncode != 0 and "no started bridge to check against" in c.stderr, c.stderr)
    c = run(www, stage, here, served, None, bridge, ["--check", str(www)])
    check("--check on an rc3 host: refused (the v0.4.0 redeploy's check)", c.returncode != 0 and "not on LEZ v0.4.0" in c.stderr)
    (bridge / "config.json").write_text(json.dumps({"vault": VAULT, "configId": CONFIG_ID}))
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www), str(pathlib.Path(d) / "rc3-typo")])
    check("--check with a path that is not the rc3 archive: refused, not passed", c.returncode != 0 and "not the rc3 archive" in c.stderr)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # the same bridge's hand edits after a good run
    www, stage, here, served, bridge = v040_site(pathlib.Path(d), {"vault": VAULT.upper().replace("0X", "0x"), "configId": CONFIG_ID.upper(),
                                                                   "evmChainId": "11155111", "lezReady": False, "fromBlock": FROM})
    r = run(www, stage, here, served, "v0.4.0", bridge)
    b = wallet_bridge(www)
    check("v0.4.0: the same vault's hand edits kept (deposits closed), its values written in the host's form (the vault and "
          "configId in lower case, the chain a number)",
          r.returncode == 0 and b.get("lezReady") is False and (b.get("vault"), b.get("configId"), b.get("evmChainId"), b.get("fromBlock"))
          == (VAULT, CONFIG_ID, 11155111, FROM), r.stderr)
    c = run(www, stage, here, served, "v0.4.0", bridge, ["--check", str(www)])
    check("--check agrees with that install (L6)", c.returncode == 0, c.stdout)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # an rc3 host: unchanged, the served bridge settings kept as before
    www, stage, here, served = site(pathlib.Path(d), v2=True)
    r = run(www, stage, here, served, "v0.4.0-rc3")
    check("rc3: the served bridge settings kept, nothing checked against bridge records",
          r.returncode == 0 and wallet_bridge(www).get("vault") == "0x1949")

# LEZ v0.4.1 (V041-REDEPLOY.md §3.5, LEZ #1168): the wallet pins the chain's zone from the host's zone id record alone.
ZONE = "5a" * 32

with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # the record read verbatim into the wallet's zoneId
    www, stage, here, served, bridge = v040_site(pathlib.Path(d))
    r = run(www, stage, here, served, "v0.4.1", bridge, zone=ZONE + "\n")
    w = json.loads((www / "wallet" / "config.json").read_text())
    check("v0.4.1: the wallet's zoneId is the zone record's, read verbatim (no 0x, as recorded), the network's own label",
          r.returncode == 0 and w.get("zoneId") == ZONE and w.get("network") == "Ferrata LEZ testnet (v0.4.1)", r.stderr)
    c = run(www, stage, here, served, "v0.4.1", bridge, ["--check", str(www)], zone=ZONE + "\n")
    check("--check on v0.4.1: the zone row is the record's (eight rows)", c.returncode == 0 and "FAIL" not in c.stdout
          and c.stdout.count("ok ") == 8, c.stdout)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # a zone carried in a config served before (a re-genesis)
    www, stage, here, served, bridge = v040_site(pathlib.Path(d), {"program": BRIDGE040, "vault": VAULT, "configId": CONFIG_ID,
                                                                   "lezReady": True, "fromBlock": FROM, "zoneId": "0x" + "66" * 32})
    r = run(www, stage, here, served, "v0.4.1", bridge, zone=ZONE)
    check("v0.4.1: a zoneId carried in the config served before loses to the record's",
          r.returncode == 0 and json.loads((www / "wallet" / "config.json").read_text()).get("zoneId") == ZONE, r.stderr)
for label, zone in (("no zone record at all", None), ("a record with the 0x the record never has", "0x" + ZONE),
                    ("a record in upper case", ZONE.upper()), ("a record one digit short", ZONE[:-1])):
    with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
        www, stage, here, served, bridge = v040_site(pathlib.Path(d))
        before = snapshot(www)
        r = run(www, stage, here, served, "v0.4.1", bridge, zone=zone)
        check(f"v0.4.1, {label}: refused naming the record, no file written",
              r.returncode != 0 and "zone-id.txt" in r.stderr and "nothing written" in r.stderr
              and unchanged(www, before), r.stderr)
for tag in (None, "v0.4.0-rc3", "v0.4.0"):   # on rc3 and v0.4.0 nothing changes: no field, no read
    with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
        root = pathlib.Path(d)
        wwwa, stagea, herea, serveda = site(root / "a", v2=True, served_bridge=tag != "v0.4.0")
        wwwb, stageb, hereb, servedb = site(root / "b", v2=True, served_bridge=tag != "v0.4.0")
        ra = run(wwwa, stagea, herea, serveda, tag)                    # no zone record on the host
        rb = run(wwwb, stageb, hereb, servedb, tag, zone="0x" + ZONE)  # one there, and malformed: never read
        check(f"on {'rc3' if tag in (None, 'v0.4.0-rc3') else tag} no zoneId is written and the record is not read "
              "(a malformed one ignored, the wallet's config byte for byte as without one)",
              ra.returncode == 0 and rb.returncode == 0 and "zoneId" not in (wwwa / "wallet" / "config.json").read_text()
              and (wwwa / "wallet" / "config.json").read_bytes() == (wwwb / "wallet" / "config.json").read_bytes(),
              ra.stderr + rb.stderr)
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:   # --check: a served pin that is not the record's
    www, stage, here, served, bridge = v040_site(pathlib.Path(d))
    run(www, stage, here, served, "v0.4.1", bridge, zone=ZONE)
    w = json.loads((www / "wallet" / "config.json").read_text())
    for value in ("0x" + "66" * 32, "66" * 32, None):   # another zone, another zone without its 0x, no pin at all
        if value is None:
            w.pop("zoneId")
        else:
            w["zoneId"] = value
        (www / "wallet" / "config.json").write_text(json.dumps(w))
        c = run(www, stage, here, served, "v0.4.1", bridge, ["--check", str(www)], zone=ZONE)
        check(f"--check on v0.4.1: a served zoneId that is not the record's refused ({value!r})",
              c.returncode == 1 and "FAIL wallet zoneId" in c.stdout, c.stdout)
    w["zoneId"] = "0x" + ZONE.upper()   # the page's own form of the same pin (0x, any case) is the record's
    (www / "wallet" / "config.json").write_text(json.dumps(w))
    c = run(www, stage, here, served, "v0.4.1", bridge, ["--check", str(www)], zone=ZONE)
    check("--check on v0.4.1: a served zoneId in the page's own form (0x, upper case) passes",
          c.returncode == 0 and "FAIL" not in c.stdout, c.stdout)
    (www.parent / "zone-id.txt").unlink()   # the record gone (a run above wrote it)
    c = run(www, stage, here, served, "v0.4.1", bridge, ["--check", str(www)])
    check("--check on v0.4.1 without the zone record: stops naming it",
          c.returncode != 0 and "zone-id.txt" in c.stderr and "cannot be read" in c.stderr, c.stderr)

# LEZ v0.4.0 (V040-REDEPLOY.md M3): the explorer bundle's catalogue (this tree's deploy/testnet/web/explorer/config.json,
# which names rc3's builds) is rewritten from lez/results/v0.4.0/ids-v0.4.0.tsv; on rc3 it is left as bundled.
EXPLORER = HERE.parent / "web" / "explorer" / "config.json"
REC = {r.split("\t")[0]: r.split("\t")[1:4] for r in (HERE.parents[2] / "lez/results/v0.4.0/ids-v0.4.0.tsv").read_text().splitlines()[1:]}
GUEST = {"attestation": "ferrata_lez", "bridge": "ferrata_bridge", "consumer": "ferrata_consumer", "holdings": "ferrata_holdings",
         "names": "ferrata_names", "msg": "ferrata_msg", "statements": "ferrata_statements",
         "statements-reader": "ferrata_statements_reader", "rebate": "ferrata_rebate"}
bundled = json.loads(EXPLORER.read_text())
rc_images = {row["image_id"] for row in bundled["programs"]} | set(bundled["known_images"])
FAUCET = "Fauc" + "7" * 40
for tag in ("v0.4.0", "v0.4.0-rc3"):
    with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
        www, stage, here, served, bridge = v040_site(pathlib.Path(d), started=False)
        shutil.copyfile(EXPLORER, www / "config.json")
        (pathlib.Path(d) / "faucet-accounts.json").write_text(json.dumps({"payer": FAUCET, "payer_public_key": "00" + "ab" * 32}))
        r = run(www, stage, here, served, tag, bridge, faucet=pathlib.Path(d) / "faucet-accounts.json")
        text = (www / "config.json").read_text()
        e = json.loads(text)
        shutil.copyfile(EXPLORER, www / "config.json")
        r2 = run(www, stage, here, served, tag, bridge)   # no faucet accounts file
        e2 = json.loads((www / "config.json").read_text())
    if tag == "v0.4.0-rc3":
        check("rc3: the explorer's catalogue as bundled (rc3's builds)", r.returncode == 0 and e["lez"] == "v0.4.0-rc3"
              and [row["image_id"] for row in e["programs"]] == [row["image_id"] for row in bundled["programs"]], r.stderr)
        check("rc3: the explorer's account labels as bundled (rc3's faucet)", e["accounts"] == bundled["accounts"])
        continue
    check("v0.4.0: the explorer labels this network's faucet account, not rc3's (R2-L5)",
          r.returncode == 0 and e.get("accounts") == {FAUCET: "faucet"}, str(e.get("accounts")))
    check("v0.4.0 with no faucet accounts file: no account label at all (rc3's gone)", r2.returncode == 0 and e2.get("accounts") == {},
          str(e2.get("accounts")))
    rows = {row["key"]: row for row in e.get("programs", [])}
    check("v0.4.0: the explorer says LEZ v0.4.0", r.returncode == 0 and e.get("lez") == "v0.4.0", r.stderr)
    check("v0.4.0: every catalogue row is its v0.4.0 build (crate, image id, binary sha256 and size), the bridge "
          "ferrata_bridge, not B1",
          set(rows) == set(GUEST) and all((row["crate"], "0x" + row["image_id"], row["binary_sha256"], str(row["binary_bytes"]))
                                          == (GUEST[k], *REC[GUEST[k]]) for k, row in rows.items())
          and rows["bridge"]["crate"] == "ferrata_bridge")
    check("v0.4.0: known_images are the rows' v0.4.0 images, with their keys and IDLs",
          e["known_images"] == {row["image_id"]: {"key": k, "name": row["name"], "idl": row["idl"]} for k, row in rows.items()})
    check("v0.4.0: no release candidate's image id left in the explorer's config", not [i for i in rc_images if i in text])
with tempfile.TemporaryDirectory(dir=SCRATCH) as d:
    www, stage, here, served, bridge = v040_site(pathlib.Path(d))
    progs = json.loads((www / "programs.json").read_text())
    progs["programs"]["ferrata_bridge"]["image_id"] = "0x" + "ee" * 32
    (www / "programs.json").write_text(json.dumps(progs))
    before = {f: (www / f).read_bytes() for f in ("wallet/config.json", "config.json", "msg/config.json")}
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0: programs.json publishing another bridge image than the record's: refused, no file written",
          r.returncode != 0 and "not LEZ v0.4.0's recorded build" in r.stderr
          and all((www / f).read_bytes() == b for f, b in before.items()), r.stderr)
    progs["programs"]["ferrata_bridge"]["image_id"] = REC["ferrata_bridge"][0]
    progs["programs"]["ferrata_attestation"]["image_id"] = "0x" + "ee" * 32   # published as ferrata_attestation: ferrata_lez's build
    (www / "programs.json").write_text(json.dumps(progs))
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0: programs.json publishing another attestation image than ferrata_lez's record: refused, no file written",
          r.returncode != 0 and "publishes ferrata_attestation with the image" in r.stderr
          and all((www / f).read_bytes() == b for f, b in before.items()), r.stderr)
    progs["programs"]["ferrata_attestation"]["image_id"] = REC["ferrata_lez"][0]
    progs["programs"]["ferrata_bridge"]["image_id"] = "0x" + REC["ferrata_bridge"][0][2:].upper()
    (www / "programs.json").write_text(json.dumps(progs))
    (www / "config.json").write_text(json.dumps({"programs": [{"key": "unknown-program", "account": ""}]}))
    r = run(www, stage, here, served, "v0.4.0", bridge)
    check("v0.4.0: a catalogue row with no v0.4.0 build refused (the recorded image in another case accepted)",
          r.returncode != 0 and "has no LEZ v0.4.0 build" in r.stderr, r.stderr)
print("all passed" if not FAILED else f"FAILED {len(FAILED)}")
sys.exit(1 if FAILED else 0)
