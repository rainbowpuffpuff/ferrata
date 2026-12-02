#!/usr/bin/env python3
"""The site's configuration on the host (install-web.sh step 5): the bundles' config files filled with this network's
URLs and the programs and instances it deployed (programs.json), and /AGENTS.md assembled. Standard library only.

    web-config.py WWW PRIMARY HERE RANGE_LIMIT [STAGE [SERVED]]
    web-config.py --check WWW [RC3_ARCHIVE]     (LEZ v0.4.0 and v0.4.1, V040-REDEPLOY.md §3.9: reads only)

  WWW          the web root (/srv/ferrata/www), its bundles already installed from STAGE
  PRIMARY      the site's name (the domain, else the sslip.io name)
  HERE         deploy/testnet (for host/www/AGENTS-limits.md)
  RANGE_LIMIT  the gateway's getBlockRange limit
  STAGE        the unpacked web tarball (for the program streams' AGENTS sections), with live-configs/: the wallet's
               and the messaging module's config as this run found them (wallet-config.json, msg-config.json, the
               host's hand edits included), which install-web.sh copies there before the bundle replaces them
  SERVED       the same two as served after the last run that succeeded: install-web.sh keeps them outside the stage
               and writes them only after this step succeeds; they fill only what the live copies lack or leave null
               (the bundle's raw configs, which a run stopped half way leaves in place)

The messaging module is the messages program's second version's client: it is pointed at `ferrata_msg_v2`
(programs.json), the first version, live and immutable, named as legacy (the module reads its old inboxes); on a host
without the second version it is left off (program null), never pointed at the first, whose messages it would misread.
The wallet's inbox and names panels are pointed at the program their bundled client is written for, which the client's
own seed domains tell (wallet/msg/ferrata-msg.js, wallet/vendor/names.js): the first versions for the wallet as it is
bundled now, the second ones once its clients are; a panel whose program is not deployed, or whose client is not
recognised, is left off (the wallet says no program is configured). The explorer's catalogue keeps the first
versions, whose IDLs and images it reads. What the host set in a served config is kept where the bundle leaves it
empty (null, or a key it does not have): the wallet's bridge settings, hand edits included (deposits closed with
lezReady false stay closed). The live file's values win; the copy last served fills only what the live file lacks or
leaves null. The module's rpc is the site's own, written each run (absolute: its command-line tool reads the file
outside a browser). Each file, /AGENTS.md included, is written whole (a new file renamed over the old).

On LEZ v0.4.0 and v0.4.1 the wallet's bridge settings must be this host's own (V040-REDEPLOY.md H3, R2-H1: a regenesis must not
serve the network before's vault). The host has a started bridge only when its three records agree: bridge.env
(FERRATA_BRIDGE_ENV, default /etc/ferrata/bridge.env, which ferrata-bridge-start writes: FERRATA_VAULT,
FERRATA_FROM_BLOCK, FERRATA_CHAIN_ID) names the vault that config.json describes (FERRATA_BRIDGE_DIR, default
/var/lib/ferrata/bridge: ferrata-bridge-configure's configuration), whose configId is params.json's lezConfigId. A
bridge.env alone (rc3's, left in place) is no started bridge. With one, the wallet's vault (lower case), evmChainId,
configId and fromBlock (the deployment block) are filled or written in the host's form, and the explorer's bridge names
the vault; a value that differs is refused, and so is any vault or configId while there is none. Records that name the
same vault and contradict each other stop the run. A refusal stops the run before any file is written.
--check WWW [RC3_ARCHIVE] compares the served wallet's and explorer's bridge settings field by field with the started
bridge (the bridge program with programs.json's ferrata_bridge) and, given the rc3 archive of V040-REDEPLOY.md §3.2,
refuses a vault or configId rc3 served; it writes nothing and exits 1 on any difference, and stops when there is no
started bridge.

On LEZ v0.4.1 the wallet also pins the chain's zone (LEZ #1168: every signature is bound to it) as its "zoneId", which
its page passes to net.js `connect`, so a network answering another zone (a re-genesis, a wrong endpoint) is refused
read-only before anything is signed: the zone id this host recorded after genesis (V041-REDEPLOY.md §3.5:
/var/lib/ferrata/status/zone/zone-id.txt, 64 lower-case hex digits, no 0x; FERRATA_ZONE_ID_FILE overrides the path),
read verbatim; without the record, or with one that is not a zone id's 64 hex digits, the run stops before any file is
written. On v0.4.0 and rc3 no zoneId is written and the record is not read. --check on v0.4.1 also checks the served
wallet's zoneId is the record's.

The explorer bundle's catalogue names the release candidates' builds (rc3's image ids and hashes, B1's bridge crate). On
LEZ v0.4.0 and v0.4.1 (V040-REDEPLOY.md M3; v0.4.1 is v0.4.0's generation with its own record) its `lez`, each row's
crate, image id, binary sha256 and size, and its known images are those of the tag's record (lez/results/v0.4.0/
ids-v0.4.0.tsv or lez/results/v0.4.1/ids-v0.4.1.tsv, read beside this file, in the repository), no release candidate's
image left; programs.json publishing a program with another image than that record's, or a row with no build of that
tag, is refused before any file is written. Its account labels name this network's faucet (the gateway's accounts
file), not the bundle's rc3 one, or nothing.
"""
import json
import os
import re
import sys


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_text(path, text):
    """The file written whole: a new file renamed over the old, so a reader never sees half of it."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def save(path, value):
    save_text(path, json.dumps(value, indent=2))


def keep(new, old):
    """`new` with what the host had set where `new` is empty: null, or a key `new` does not have (dicts merged)."""
    if isinstance(new, dict) and isinstance(old, dict):
        return {k: keep(new.get(k), old.get(k)) if k in new else old[k] for k in [*new, *(k for k in old if k not in new)]}
    return old if new is None else new


def account(progs, name):
    return ((progs.get("programs") or {}).get(name) or {}).get("program_account")


def current(progs, name):
    """(the second version, whose client the messaging module is, or None; the first version, as legacy, or None)."""
    return account(progs, name + "_v2"), account(progs, name)


# The wallet's panels and the client each bundles: (the panel, the client's file under wallet/, (the program it is
# written for, a seed domain only that version's client holds), the second version first: its messages client also
# holds the first's key salt, to read old inboxes).
WALLET_CLIENTS = (("names", "vendor/names.js", (("ferrata_names_v2", "'ferrata-names/v2/name/'"),
                                                ("ferrata_names", "'ferrata-names/v1/name/'"))),
                  ("msg", "msg/ferrata-msg.js", (("ferrata_msg_v2", "'ferrata-msg/v2/'"),
                                                 ("ferrata_msg", "'ferrata-msg/v1'"))))


def written_for(path, markers):
    """The program (its programs.json name) the client at `path` is written for; None if missing or not recognised."""
    try:
        with open(path, encoding="utf-8") as f:
            src = f.read()
    except OSError:
        return None
    return next((name for name, marker in markers if marker in src), None)


def host_values(stage, served, name):
    """What the host had set in a served config: the live file as this run found it (STAGE/live-configs/NAME) first;
    the copy served after the last good run (SERVED/NAME) fills only what the live file lacks or leaves null."""
    def read(d):
        p = os.path.join(d, name) if d else ""
        return load(p) if p and os.path.exists(p) else {}
    return keep(read(os.path.join(stage, "live-configs") if stage else ""), read(served))


# The bridge program's entry in programs.json (deploy-programs.sh publish): rc3's B1 build, or v0.4.0's and v0.4.1's
# ferrata_bridge (this tree's program; on v0.4.1 the build of lez/results/v0.4.1/ids-v0.4.1.tsv, 0xb6cafbf7…)
BRIDGE_KEY = {"v0.4.0-rc3": "ferrata_bridge_b1", "v0.4.0": "ferrata_bridge", "v0.4.1": "ferrata_bridge"}
SEPOLIA = 11155111


def bridge_dir():
    return os.environ.get("FERRATA_BRIDGE_DIR") or "/var/lib/ferrata/bridge"


def bridge_env():
    return os.environ.get("FERRATA_BRIDGE_ENV") or "/etc/ferrata/bridge.env"


def env_file(path):
    """An env file's KEY=VALUE settings (the last one of a key wins, as systemd reads it); {} when it is missing."""
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return out


def load_record(path):
    """A host record (JSON), or a stop naming it when it cannot be read: nothing is written."""
    try:
        return load(path)
    except (OSError, ValueError) as e:
        sys.exit(f"{path} cannot be read ({type(e).__name__}: {e}); nothing written")


def host_bridge():
    """This host's started bridge, only when its three records agree: bridge.env (ferrata-bridge-start: FERRATA_VAULT,
    FERRATA_FROM_BLOCK, FERRATA_CHAIN_ID), config.json (ferrata-bridge-configure's configuration for that vault) and
    params.json (the same configuration's lezConfigId, which the vault was deployed with). Returns (bridge, None), bridge
    = {vault (lower case), fromBlock, evmChainId, configId}, or (None, why) when they describe no started bridge:
    bridge.env without FERRATA_VAULT; no config.json (bridge.env alone is what a regenesis can leave from the network
    before, rc3's above all: V040-REDEPLOY.md R2-H1); config.json naming another vault than bridge.env (a configuration
    made and not started yet, or a bridge.env of another vault). Stops (sys.exit, nothing written) when records that
    name the same vault contradict each other (config.json's configId not params.json's lezConfigId, or no params.json)
    or bridge.env is not a Sepolia bridge's: no tool writes those states in order, and either value could send deposits
    to a configuration the vault does not hold."""
    env = env_file(bridge_env())
    vault = env.get("FERRATA_VAULT", "").lower()
    if not vault:
        return None, f"{bridge_env()} has no FERRATA_VAULT"
    if (not re.fullmatch(r"0x[0-9a-f]{40}", vault) or not env.get("FERRATA_FROM_BLOCK", "").isdigit()
            or env.get("FERRATA_CHAIN_ID") != str(SEPOLIA)):
        sys.exit(f"{bridge_env()}: FERRATA_VAULT, FERRATA_FROM_BLOCK and FERRATA_CHAIN_ID are not a started Sepolia "
                 "bridge's (ferrata-bridge-start writes them): nothing written")
    config_path, params_path = os.path.join(bridge_dir(), "config.json"), os.path.join(bridge_dir(), "params.json")
    if not os.path.exists(config_path):
        return None, (f"{bridge_env()} names the vault {vault} but there is no {config_path} (a bridge.env left from "
                      "another network, V040-REDEPLOY.md §3.3)")
    cfg = load_record(config_path)
    if str(cfg.get("vault", "")).lower() != vault:
        return None, (f"{bridge_env()} names the vault {vault}, {config_path} the vault {cfg.get('vault')} (a configuration "
                      "not started yet, or a bridge.env of another vault)")
    params = load_record(params_path) if os.path.exists(params_path) else {}
    config_id = str(cfg.get("configId", "")).lower()
    if not re.fullmatch(r"0x[0-9a-f]{64}", config_id) or str(params.get("lezConfigId", "")).lower() != config_id:
        sys.exit(f"{config_path}'s configId {cfg.get('configId')} is not {params_path}'s lezConfigId "
                 f"{params.get('lezConfigId')}: this host's bridge records contradict each other; nothing written")
    return {"vault": vault, "fromBlock": int(env["FERRATA_FROM_BLOCK"]), "evmChainId": SEPOLIA, "configId": config_id}, None


def bridge_settings(b, host, why, where):
    """The wallet's bridge settings B (after the host's served values were kept) on LEZ v0.4.0, from this host's started
    bridge HOST (host_bridge()): each of vault, evmChainId, configId and fromBlock filled where B leaves it empty and
    written in the host's form (the vault in lower case) where B already has the same value; a value that differs, or
    any vault or configId while there is no started bridge (WHY says why), refused (sys.exit, nothing written). The
    deployment block is the only fromBlock: a later one would hide earlier deposits from the wallet."""
    b = dict(b)
    if host is None:
        named = {k: b[k] for k in ("vault", "configId") if b.get(k) is not None}
        if named:
            sys.exit(f"{where}: the wallet's bridge names {named}, but this host has no started bridge ({why}): a value "
                     "carried from another network or vault (V040-REDEPLOY.md §3.9 says what to do); nothing written")
        return b
    for key in ("vault", "evmChainId", "configId", "fromBlock"):
        want, have = host[key], b.get(key)
        if have is not None and str(have).lower() != str(want).lower():
            sys.exit(f"{where}: the wallet's bridge {key} is {have}, but this host's started bridge has {want} "
                     f"({bridge_env()}, {os.path.join(bridge_dir(), 'config.json')}): a value carried from another "
                     "network or vault (V040-REDEPLOY.md §3.9 says what to do); nothing written")
        b[key] = want
    return b


def lez_host_tag():
    """The host's LEZ tag: FERRATA_LEZ_TAG (empty counts as unset), else the tag install.sh records on a v0.4.0 or
    v0.4.1 host (/etc/ferrata/lez-tag), else v0.4.0-rc3; a variable that disagrees with the record is refused (as
    lez-tag.sh does)."""
    env = os.environ.get("FERRATA_LEZ_TAG") or ""
    path = os.environ.get("FERRATA_LEZ_TAG_FILE") or "/etc/ferrata/lez-tag"
    host = ""
    if os.path.lexists(path):   # a record that exists must name a tag: an empty or damaged one is refused, not taken for rc3
        try:
            with open(path) as f:
                host = "".join(f.read().split())
        except OSError as e:
            sys.exit(f"this host's tag record {path} cannot be read: {e}")
        if host not in ("v0.4.0-rc3", "v0.4.0", "v0.4.1"):
            sys.exit(f"this host's tag record {path} holds {host!r}, not v0.4.0-rc3, v0.4.0 or v0.4.1")
    if env and host and env != host:
        sys.exit(f"FERRATA_LEZ_TAG={env}, but this host runs LEZ {host} ({path})")
    tag = env or host or "v0.4.0-rc3"
    if tag not in ("v0.4.0-rc3", "v0.4.0", "v0.4.1"):
        sys.exit(f"FERRATA_LEZ_TAG must be v0.4.0-rc3, v0.4.0 or v0.4.1 (got {tag!r})")
    return tag


# The chain's zone id as V041-REDEPLOY.md §3.5 records it once genesis is final (LEZ #1168: the value every signature
# of a v0.4.1 chain is bound to). Nothing on the host writes it; the wallet pins it (its "zoneId") from this record.
ZONE_ID_RECORD = "/var/lib/ferrata/status/zone/zone-id.txt"


def zone_record():
    """This chain's zone id (64 lower-case hex digits, no 0x, as V041-REDEPLOY.md §3.5 records it from getZoneId;
    FERRATA_ZONE_ID_FILE overrides the path), or a stop naming the record: without it the wallet would sign for
    whatever zone the network answers, and a record that is not a zone id's 64 hex digits cannot be pinned."""
    path = os.environ.get("FERRATA_ZONE_ID_FILE") or ZONE_ID_RECORD
    try:
        with open(path, encoding="utf-8") as f:
            zone = f.read().strip()
    except OSError as e:
        sys.exit(f"{path} cannot be read ({type(e).__name__}: {e}): the chain's zone id is not recorded "
                 "(V041-REDEPLOY.md §3.5); nothing written")
    if not re.fullmatch(r"[0-9a-f]{64}", zone):
        sys.exit(f"{path} holds {zone!r}, not a zone id's 64 lower-case hex digits (no 0x); nothing written")
    return zone


# The explorer's catalogue on LEZ v0.4.0 and v0.4.1 (V040-REDEPLOY.md M3; v0.4.1 is v0.4.0's generation, with its own
# record): the bundle's rows and known images name the release candidates' builds (rc3's image ids and hashes, B1's
# bridge crate); a v0.4.0 or v0.4.1 network runs the builds its tag's record lists.
RESULTS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
V040_IDS = os.path.join(RESULTS, "lez", "results", "v0.4.0", "ids-v0.4.0.tsv")
V041_IDS = os.path.join(RESULTS, "lez", "results", "v0.4.1", "ids-v0.4.1.tsv")
TAG_IDS = {"v0.4.0": V040_IDS, "v0.4.1": V041_IDS}
CATALOGUE_V040 = {"attestation": "ferrata_lez", "bridge": "ferrata_bridge", "consumer": "ferrata_consumer",
                  "holdings": "ferrata_holdings", "names": "ferrata_names", "msg": "ferrata_msg",
                  "statements": "ferrata_statements", "statements-reader": "ferrata_statements_reader",
                  "rebate": "ferrata_rebate"}
PUBLISHED_AS = {"ferrata_attestation": "ferrata_lez"}   # programs.json's name of a guest, where it differs


def v040_records(tag="v0.4.0"):
    """lez/results/<tag>/ids-<tag>.tsv: {guest: {image_id (64 hex, no 0x), binary_sha256, binary_bytes}}."""
    path = TAG_IDS[tag]
    try:
        with open(path, encoding="utf-8") as f:
            rows = [line.rstrip("\n").split("\t") for line in f if line.strip()]
    except OSError as e:
        sys.exit(f"LEZ {tag}'s program record cannot be read ({e}): the explorer's catalogue would name the release "
                 "candidates' builds; nothing written")
    if not rows or rows[0][:4] != ["guest", "image_id", "binary_sha256", "binary_bytes"]:
        sys.exit(f"{path}: not the {tag} program record (guest, image_id, binary_sha256, binary_bytes); nothing written")
    out = {}
    for r in rows[1:]:
        if len(r) < 4 or not re.fullmatch(r"0x[0-9a-f]{64}", r[1]) or not re.fullmatch(r"[0-9a-f]{64}", r[2]) or not r[3].isdigit():
            sys.exit(f"{path}: a malformed row {r!r}; nothing written")
        out[r[0]] = {"image_id": r[1][2:], "binary_sha256": r[2], "binary_bytes": int(r[3])}
    return out


def faucet_account():
    """This network's faucet account id (the gateway's FAUCET_ACCOUNTS, install.sh's keys/faucet/accounts.json "payer"),
    or None when it cannot be read (FERRATA_FAUCET_ACCOUNTS overrides the path)."""
    path = os.environ.get("FERRATA_FAUCET_ACCOUNTS") or "/var/lib/ferrata/keys/faucet/accounts.json"
    try:
        payer = load(path).get("payer")
    except (OSError, ValueError, AttributeError):
        return None
    return payer if isinstance(payer, str) and re.fullmatch(r"[A-Za-z0-9]{20,100}", payer) else None


def catalogue_v040(c, progs, tag="v0.4.0"):
    """The explorer config C's catalogue for LEZ v0.4.0 or v0.4.1 (TAG): `lez`, and each row's crate, image id, binary
    sha256 and size from the tag's record, and known_images rebuilt from those rows (no release candidate's image
    left). Refused (sys.exit, nothing written) when programs.json publishes a program with another image than the
    record's, or a row has no build of that tag."""
    rec = v040_records(tag)
    for name, entry in (progs.get("programs") or {}).items():
        guest = PUBLISHED_AS.get(name, name)
        img = str((entry or {}).get("image_id") or "").lower().removeprefix("0x")
        if img and guest in rec and img != rec[guest]["image_id"]:
            sys.exit(f"programs.json publishes {name} with the image {img}, not LEZ {tag}'s recorded build "
                     f"{rec[guest]['image_id']} ({TAG_IDS[tag]}); nothing written")
    known = {}
    for prog in c.get("programs", []):
        guest = CATALOGUE_V040.get(prog.get("key"))
        if guest not in rec:
            sys.exit(f"the explorer's catalogue row {prog.get('key')!r} has no LEZ {tag} build in {TAG_IDS[tag]}; nothing written")
        r = rec[guest]
        prog.update({"crate": guest, "image_id": r["image_id"], "binary_sha256": r["binary_sha256"],
                     "binary_bytes": r["binary_bytes"]})
        known[r["image_id"]] = {"key": prog.get("key"), "name": prog.get("name", guest), "idl": prog.get("idl", "")}
    c["lez"] = tag
    c["known_images"] = known
    # The bundle labels rc3's faucet account; a regenesis has another (R2-L5): this network's, or no label at all.
    faucet = faucet_account()
    c["accounts"] = {faucet: "faucet"} if faucet else {}
    return c


def explorer_config(www, site, progs, range_limit):
    """The explorer's config.json as it is to be written, or None without one (nothing written here)."""
    p = os.path.join(www, "config.json")
    if not os.path.exists(p):
        return None
    tag = lez_host_tag()
    c = load(p)
    c.update({"public_rpc": f"{site}/rpc", "site": site, "wallet": "/wallet/", "faucet": "/faucet",
              "faucet_api": "POST /faucet {\"account\": \"<base58 public account id>\", \"public_key\": \""
                            + ("<66 hex: the typed initial key, 00 and the public key, for an account never used>"
                               if tag != "v0.4.0-rc3" else "<64 hex, for an account never used>") + "\"}",
              "status_api": "/status/status.json", "range_limit": range_limit})
    # the Logos Blockchain node release the host runs per LEZ tag (lez-tag.sh's BEDROCK_RELEASE)
    node_version = {"v0.4.0-rc3": "0.3.5-rc.1", "v0.4.0": "0.4.0-rc.2", "v0.4.1": "0.4.0"}[tag]
    c.setdefault("bedrock", {}).update({"anchored": True, "node_version": node_version,
                                        "channel_id": "0101010101010101010101010101010101010101010101010101010101010101"})
    accounts = {k: (v or {}).get("program_account") for k, v in (progs.get("programs") or {}).items()}
    # The catalogue's entries are the programs the explorer reads (their image and IDL): the first versions.
    key_of = {"ferrata_attestation": "attestation", BRIDGE_KEY[tag]: "bridge", "ferrata_consumer": "consumer",
              "ferrata_holdings": "holdings", "ferrata_msg": "msg"}
    for prog in c.get("programs", []):
        for name, acct in accounts.items():
            if key_of.get(name) == prog.get("key") and acct:
                prog["account"] = acct
    inst = (progs.get("instances") or {}).get("sepolia")
    if inst and inst.get("instance_id"):
        c["instances"] = [{"label": "Sepolia", "program": accounts.get("ferrata_attestation"), "instance_id": inst.get("instance_id"),
                           "account": inst.get("instance_account"), "chain_id": 11155111}]
    host = host_bridge()[0] if tag != "v0.4.0-rc3" else None   # the started bridge the v0.4.0 generation checks
    if host:   # the explorer names the vault this host's bridge runs with
        c.setdefault("bridge", {}).update({"chain_id": SEPOLIA, "vault": host["vault"]})
    if tag != "v0.4.0-rc3":   # the catalogue names this tag's recorded builds (V040-REDEPLOY.md M3)
        catalogue_v040(c, progs, tag)
    return c


def messaging(www, site, progs, stage, served):
    m = os.path.join(www, "msg", "config.json")
    if not os.path.exists(m):
        return
    c = keep(load(m), host_values(stage, served, "msg-config.json"))
    program, legacy = current(progs, "ferrata_msg")
    c["program"] = program  # null without the second version: the module is left off
    if legacy:
        c["legacy_program"] = legacy
    c["rpc"] = f"{site}/rpc"
    save(m, c)


def agents(www, primary, here, range_limit, stage):
    a = os.path.join(www, "AGENTS.md")
    if not os.path.exists(a):
        return
    with open(a, encoding="utf-8") as f:
        t = f.read()
    t2 = t.replace("{{HOST}}", primary)
    t2 = re.sub(r"at most \d+ blocks per call", f"at most {range_limit} blocks per call", t2)
    # The program streams' own AGENTS sections (messaging, names) and this host's limits, appended once each.
    for sp in (os.path.join(stage, "msg/AGENTS-section.md"), os.path.join(stage, "names/AGENTS.md"),
               os.path.join(here, "host/www/AGENTS-limits.md")):
        if stage and os.path.exists(sp):
            with open(sp, encoding="utf-8") as f:
                body = f.read().strip().replace("{{HOST}}", primary)
            first = next((line for line in body.splitlines() if line.strip()), "")
            if first and first not in t2:
                t2 = t2.rstrip() + "\n\n" + body + "\n"
    if t2 != t:
        save_text(a, t2)


def wallet(www, progs, stage, served):
    w = os.path.join(www, "wallet", "config.json")
    if not os.path.exists(w):
        return
    tag = lez_host_tag()
    c = keep(load(w), host_values(stage, served, "wallet-config.json"))
    c.update({"network": "Ferrata LEZ testnet (rc3)" if tag == "v0.4.0-rc3" else f"Ferrata LEZ testnet ({tag})",
              "rpc": "/rpc", "faucet": "/faucet", "explorer": "/explorer/"})
    a = account(progs, "ferrata_attestation")
    inst = (progs.get("instances") or {}).get("sepolia")
    if a:
        c["attestation"] = {"program": a, "instances": ([{"id": "0x" + inst["instance_id"].removeprefix("0x"), "chainId": 11155111,
                            "name": "Sepolia"}] if inst and inst.get("instance_id") else [])}
    b = account(progs, BRIDGE_KEY[tag])
    if b:
        c.setdefault("bridge", {})["program"] = b
    if tag != "v0.4.0-rc3":   # the v0.4.0 generation: the wallet's bridge settings are this host's own
        c["bridge"] = bridge_settings(c.get("bridge") or {}, *host_bridge(), w)
    if tag == "v0.4.1":   # LEZ #1168: the wallet pins the chain's zone, the host record's and nothing else's
        c["zoneId"] = zone_record()
    # The encrypted inbox and names panels turn on when their program is set: the one their bundled client is written
    # for, never another version, whose accounts and messages the client would misread.
    for key, client, markers in WALLET_CLIENTS:
        name = written_for(os.path.join(www, "wallet", client), markers)
        p = c[key] = c[key] if isinstance(c.get(key), dict) else {}
        p["program"] = account(progs, name) if name else None
        legacy = account(progs, "ferrata_msg") if name == "ferrata_msg_v2" else None
        if legacy:
            p["legacyProgram"] = legacy
        else:
            p.pop("legacyProgram", None)
    save(w, c)


def check(www, rc3):
    """--check: the served wallet's and explorer's bridge settings against this host's records, field by field; with
    RC3 (the rc3 archive, V040-REDEPLOY.md §3.2) also that none is the rc3 network's, and on v0.4.1 the served wallet's
    zoneId against the host's zone id record. Reads only; 1 on a difference."""
    tag = lez_host_tag()
    if tag not in ("v0.4.0", "v0.4.1"):
        sys.exit("--check is the v0.4.0-generation redeploy's (V040-REDEPLOY.md §3.9): this host is not on LEZ v0.4.0 or v0.4.1")
    host, why = host_bridge()
    if host is None:
        sys.exit(f"no started bridge to check against: {why}")
    print(f"the host's started bridge (bridge.env, config.json and params.json agree): vault {host['vault']}, configId "
          f"{host['configId']}, deployment block {host['fromBlock']}")
    progs = load(os.path.join(www, "programs.json"))
    wc = load(os.path.join(www, "wallet", "config.json"))
    w = wc.get("bridge") or {}
    e = load(os.path.join(www, "config.json")).get("bridge") or {}
    rows = [("wallet bridge.program = programs.json's ferrata_bridge", w.get("program"), account(progs, "ferrata_bridge")),
            ("wallet bridge.configId = config.json's configId (params.json's lezConfigId)", str(w.get("configId")).lower(),
             host["configId"]),
            ("wallet bridge.vault = bridge.env's FERRATA_VAULT (lower case)", w.get("vault"), host["vault"]),
            ("wallet bridge.evmChainId = Sepolia", w.get("evmChainId"), SEPOLIA),
            ("wallet bridge.fromBlock = the vault's deployment block (FERRATA_FROM_BLOCK)", w.get("fromBlock"), host["fromBlock"]),
            ("explorer bridge.vault = bridge.env's FERRATA_VAULT", str(e.get("vault")).lower(), host["vault"]),
            ("explorer bridge.chain_id = Sepolia", e.get("chain_id"), SEPOLIA)]
    if tag == "v0.4.1":   # the wallet's zone pin is the host record's (LEZ #1168), read as the page reads it
        rows.append(("wallet zoneId = the host's zone id record (V041-REDEPLOY.md §3.5)",
                     str(wc.get("zoneId") or "").strip().lower().removeprefix("0x"), zone_record()))
    bad = 0
    for name, have, want in rows:
        ok = have == want and want not in (None, "", "none")
        bad += not ok
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {have!r}, not {want!r}"))
    if rc3:
        if not os.path.isdir(os.path.join(rc3, "etc", "ferrata")):
            sys.exit(f"{rc3}: not the rc3 archive V040-REDEPLOY.md §3.2 makes (no etc/ferrata in it)")
        old = {str(env_file(os.path.join(rc3, "etc", "ferrata", "bridge.env")).get("FERRATA_VAULT", "")).lower()}
        p = os.path.join(rc3, "srv", "www", "wallet", "config.json")
        old_wallet = (load(p).get("bridge") or {}) if os.path.exists(p) else {}
        old |= {str(old_wallet.get("vault") or "").lower()}
        old_ids = {str(old_wallet.get("configId") or "").lower()}
        for name, ok in (("the vault is none of the rc3 network's " + str(sorted(v for v in old if v)), host["vault"] not in old),
                         ("the configId is not the rc3 wallet's", host["configId"] not in old_ids)):
            bad += not ok
            print(("ok   " if ok else "FAIL ") + name)
    print("the served bridge settings are this host's" if not bad else f"{bad} difference(s): do not open ingress")
    return 1 if bad else 0


def main(argv):
    if len(argv) > 1 and argv[1] == "--check":
        return check(argv[2], argv[3] if len(argv) > 3 else "")
    www, primary, here, range_limit = argv[1], argv[2], argv[3], int(argv[4])
    stage = argv[5] if len(argv) > 5 else ""
    served = argv[6] if len(argv) > 6 else ""
    site = f"https://{primary}"
    progs = load(os.path.join(www, "programs.json"))
    # The explorer's config computed and the wallet's checked before anything is written: a refusal of either (another
    # network's bridge settings, a catalogue the v0.4.0 record does not hold) stops the run with no file written.
    e = explorer_config(www, site, progs, range_limit)
    wallet(www, progs, stage, served)
    if e is not None:
        save(os.path.join(www, "config.json"), e)
    messaging(www, site, progs, stage, served)
    agents(www, primary, here, range_limit, stage)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
