#!/usr/bin/env python3
"""deploy/testnet/install-web.sh, its real shell steps, on a scratch copy: the script's absolute paths moved into a
temporary tree beside this file, curl (the instance metadata), caddy and systemctl stubbed, nothing outside the tree
touched. The host's values in the wallet's served config survive both orders:
- after a good run the operator closes deposits by hand (bridge.lezReady false, a later fromBlock): the next install
  keeps both (the live file's values win over the copy served after the last good run; the fault review round 2 found);
- a run stopped after step 3 (the bundle's raw config, bridge settings null, in place), then a good run: the host's
  values come back from the copy served after the last good run, the hand edits included.
The messaging module's hand-set values are kept too; the bundle's and web-config.py's own values are written as before.
On LEZ v0.4.0 the rc3 web root's bridge settings stop the install before Caddy is restarted, and a regenesis's wallet
takes the started bridge's vault, configId and deployment block (V040-REDEPLOY.md H3); the regenesis's three installs
(§3.5, §3.6, §3.9) with rc3's bridge.env in place until §3.7 never serve rc3's vault, §3.9's passes --check, and a served
copy naming rc3's vault is refused until it is moved aside (R2-H1).
Run: python3 -I deploy/testnet/tests/test_install_web.py"""
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE.parent  # deploy/testnet
REPO = SRC.parent.parent
WALLET = SRC / "web" / "wallet"
FAILED = []
BRIDGE, MSG1, MSG2, NAMES1, NAMES2, ATT = ("36iq" + "6" * 40, "ExZx" + "1" * 40, "Gnqr" + "2" * 40, "4EBU" + "3" * 40,
                                           "JCx9" + "4" * 40, "6f9z" + "5" * 40)
LIVE_WALLET = {"network": "Ferrata LEZ testnet (rc3)", "rpc": "/rpc", "faucet": "/faucet", "explorer": "/explorer/",
               "token": {"symbol": "LGO", "decimals": 9}, "gasLimitTransfer": 100000,
               "msg": {"program": MSG1}, "names": {"program": NAMES1},
               "bridge": {"program": BRIDGE, "configId": "0x" + "37" * 32, "vault": "0x" + "19" * 20, "evmChainId": 11155111,
                          "lezReady": True, "fromBlock": 12196188, "token": {"symbol": "ETH", "decimals": 18}}}
LIVE_MSG = {"rpc": "https://net.example/rpc", "program": MSG2, "legacy_program": MSG1, "note": "set by the operator"}


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def tree(t):
    """The scratch host: the script (paths moved), web-config.py, the files steps 4 and 6 read, stubs, a web tarball."""
    d = t / "deploy" / "testnet"
    (d / "host" / "www").mkdir(parents=True)
    for p in ("idl", "www/wallet", "www/msg", "status", "caddy", "bin", "web"):
        (t / p).mkdir(parents=True)
    text = (SRC / "install-web.sh").read_text()
    for a, b in (("/etc/ferrata/site.env", f"{t}/site.env"), ("/srv/ferrata/www", f"{t}/www"), ("/opt/ferrata/web-stage", f"{t}/stage"),
                 ("/var/lib/ferrata/web-served", f"{t}/served"), ("/var/lib/ferrata/status/", f"{t}/status/"),
                 ("/etc/caddy/", f"{t}/caddy/"), ("-o ferrata -g ferrata ", "")):
        if a not in text:
            raise SystemExit(f"install-web.sh no longer has {a!r}: this test's copy is out of date")
        text = text.replace(a, b)
    left = re.findall(r"(?<![\w.-])/(?:srv|opt|etc|var)/\S*", text.replace(str(t), "<tree>"))
    if left:
        raise SystemExit(f"install-web.sh names paths outside the scratch tree: {left}")
    (d / "install-web.sh").write_text(text)
    shutil.copy(SRC / "web-config.py", d / "web-config.py")
    (t / "lez" / "results" / "v0.4.0").mkdir(parents=True)   # web-config.py reads it beside itself on v0.4.0
    shutil.copy(REPO / "lez" / "results" / "v0.4.0" / "ids-v0.4.0.tsv", t / "lez" / "results" / "v0.4.0" / "ids-v0.4.0.tsv")
    shutil.copy(SRC / "lez-tag.sh", d / "lez-tag.sh")   # install-web.sh sources it (the tag's bridge interface)
    for f in ("status.html", "health.js", "style.css", "robots.txt", "AGENTS-limits.md"):
        shutil.copy(SRC / "host" / "www" / f, d / "host" / "www" / f)
    shutil.copy(SRC / "host" / "Caddyfile", d / "host" / "Caddyfile")
    for f in ("ferrata_attestation.idl.json", "ferrata_bridge.idl.json", "deployed/ferrata_bridge_b1.idl.json"):
        (t / "idl" / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / "idl" / f, t / "idl" / f)
    for name, body in (("curl", 'case "$*" in *api/token*) echo tok;; *public-ipv4*) echo 192.0.2.10;; esac\n'),
                       ("caddy", "exit 0\n"), ("systemctl", "exit 0\n")):
        (t / "bin" / name).write_text("#!/bin/sh\n" + body)
        (t / "bin" / name).chmod(0o755)
    (t / "status" / "programs.json").write_text(json.dumps({"programs": {
        "ferrata_attestation": {"program_account": ATT}, "ferrata_bridge_b1": {"program_account": BRIDGE},
        "ferrata_msg": {"program_account": MSG1}, "ferrata_names": {"program_account": NAMES1},
        "ferrata_msg_v2": {"program_account": MSG2}, "ferrata_names_v2": {"program_account": NAMES2}}, "instances": {}}))
    files = {"build/index.html": b"<p>build</p>", "explorer/index.html": b"<p>explorer</p>",
             "explorer/config.json": json.dumps({"programs": []}).encode(),
             "wallet/index.html": b"<p>wallet</p>", "wallet/config.json": (WALLET / "config.json").read_bytes(),
             "wallet/vendor/names.js": (WALLET / "vendor" / "names.js").read_bytes(),
             "wallet/msg/ferrata-msg.js": (WALLET / "msg" / "ferrata-msg.js").read_bytes(),
             "msg/config.json": json.dumps({"rpc": None, "program": None, "legacy_program": None}).encode()}
    with tarfile.open(t / "web.tgz", "w:gz") as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    (t / "www" / "wallet" / "config.json").write_text(json.dumps(LIVE_WALLET, indent=2))
    (t / "www" / "msg" / "config.json").write_text(json.dumps(LIVE_MSG, indent=2))


with tempfile.TemporaryDirectory(dir=HERE) as d:
    t = pathlib.Path(d)
    tree(t)
    env = {**os.environ, "PATH": f"{t / 'bin'}:{os.environ['PATH']}"}

    def run():
        r = subprocess.run(["bash", str(t / "deploy" / "testnet" / "install-web.sh"), str(t / "web.tgz")], env=env,
                           capture_output=True, text=True, timeout=120)
        return r.returncode, (r.stdout + r.stderr)[-400:]

    def wallet():
        return json.loads((t / "www" / "wallet" / "config.json").read_text())

    def served():
        return json.loads((t / "served" / "wallet-config.json").read_text())

    rc, out = run()
    w = wallet()
    check("a good run: completes", rc == 0, out)
    check("a good run: the host's bridge settings kept where the bundle leaves them empty, the program from programs.json",
          {k: w["bridge"].get(k) for k in ("vault", "configId", "lezReady", "fromBlock", "token", "program")}
          == {k: LIVE_WALLET["bridge"][k] for k in ("vault", "configId", "lezReady", "fromBlock", "token", "program")})
    check("a good run: the copy served after it is the file served", served() == w)

    w["bridge"]["lezReady"], w["bridge"]["fromBlock"] = False, 12200000  # the operator closes deposits by hand
    (t / "www" / "wallet" / "config.json").write_text(json.dumps(w, indent=2))
    m = json.loads((t / "www" / "msg" / "config.json").read_text())
    m["note"] = "edited by the operator"
    (t / "www" / "msg" / "config.json").write_text(json.dumps(m, indent=2))
    rc, out = run()
    w2 = wallet()
    check("hand edits after a good run, then a good run: lezReady false and the later fromBlock stay (the live file's "
          "values win over the copy served after the last good run)",
          rc == 0 and w2["bridge"]["lezReady"] is False and w2["bridge"]["fromBlock"] == 12200000, out)
    check("... and the messaging module's hand-set value stays",
          json.loads((t / "www" / "msg" / "config.json").read_text()).get("note") == "edited by the operator")

    status = t / "deploy" / "testnet" / "host" / "www" / "status.html"
    status.rename(status.with_suffix(".away"))  # step 4 fails: the run stops after step 3
    rc, out = run()
    raw = wallet()
    check("a run stopped after step 3: fails, the bundle's raw config in place (bridge settings null), the copy served "
          "after the last good run untouched",
          rc != 0 and raw["bridge"].get("vault") is None and "lezReady" not in raw["bridge"]
          and served()["bridge"]["lezReady"] is False, out)
    status.with_suffix(".away").rename(status)
    rc, out = run()
    w3 = wallet()
    check("then a good run: the host's values come back from the copy served after the last good run, hand edits included",
          rc == 0 and {k: w3["bridge"].get(k) for k in ("vault", "configId", "lezReady", "fromBlock", "token")}
          == {"vault": LIVE_WALLET["bridge"]["vault"], "configId": LIVE_WALLET["bridge"]["configId"], "lezReady": False,
              "fromBlock": 12200000, "token": LIVE_WALLET["bridge"]["token"]}, out)
    check("... and the messaging module's", json.loads((t / "www" / "msg" / "config.json").read_text()).get("note") == "edited by the operator")
    check("the wallet's panels on the programs its bundled clients speak (v1), whatever was set",
          (w3["msg"], w3["names"]) == ({"program": MSG1}, {"program": NAMES1}))
# A host on LEZ v0.4.0 (FERRATA_LEZ_TAG; on a host its record): its bridge is this tree's ferrata_bridge, published as
# programs.json's "ferrata_bridge" (deploy-programs.sh), and the explorer decodes it with idl/ferrata_bridge.idl.json, not
# rc3's frozen B1 interface. Its wallet's bridge settings are its own (V040-REDEPLOY.md H3, R2-H1): with the rc3
# network's web root left in place (its served vault and configId) the install stops at the config step, before Caddy
# is restarted; with the web root moved aside as §3.3 does, the wallet takes the vault, configId and deployment block of
# the bridge ferrata-bridge-start started, and only once bridge.env, config.json and params.json agree. The host's
# records are in a scratch directory here, never this machine's /etc or /var.
NEW_VAULT, NEW_ID, NEW_FROM = "0x" + "ab" * 20, "0x" + "c4" * 32, 9876543
RC3_VAULT, RC3_FROM = "0x" + "19" * 20, 12196188
IMAGE = "0x7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0"


def v040_host(t):
    """The scratch host on v0.4.0: systemctl recorded, the host's bridge records under t/bridge and t/etc-ferrata."""
    tree(t)
    (t / "bin" / "systemctl").write_text(f'#!/bin/sh\necho "$*" >> {t}/systemctl.log\n')
    (t / "bridge").mkdir()
    (t / "etc-ferrata").mkdir()
    return {**os.environ, "PATH": f"{t / 'bin'}:{os.environ['PATH']}", "FERRATA_LEZ_TAG": "v0.4.0",
            "FERRATA_LEZ_TAG_FILE": str(t / "no-host-record"), "FERRATA_BRIDGE_DIR": str(t / "bridge"),
            "FERRATA_BRIDGE_ENV": str(t / "etc-ferrata" / "bridge.env"), "FERRATA_FAUCET_ACCOUNTS": str(t / "no-faucet-accounts.json")}


def install(t, env):
    """install-web.sh once: (exit status, Caddy restarted, output's tail)."""
    log = t / "systemctl.log"
    log.write_text("")
    r = subprocess.run(["bash", str(t / "deploy" / "testnet" / "install-web.sh"), str(t / "web.tgz")], env=env,
                       capture_output=True, text=True, timeout=120)
    return r.returncode, "restart caddy" in log.read_text(), (r.stdout + r.stderr)[-500:]


def bridge_of(path):
    return (json.loads(path.read_text()).get("bridge") or {}) if path.exists() else {}


def started(t, vault, config_id, from_block, keep=""):
    """§3.7's records: ferrata-bridge-configure's config.json and params.json, then ferrata-bridge-start's bridge.env
    (it rewrites its four keys and keeps the file's other lines, KEEP)."""
    (t / "bridge" / "config.json").write_text(json.dumps({"vault": vault, "configId": config_id, "preimage": "0x00"}))
    (t / "bridge" / "params.json").write_text(json.dumps({"lezConfigId": config_id}))
    (t / "etc-ferrata" / "bridge.env").write_text(f"{keep}FERRATA_ETH_RPC=https://rpc.example\nFERRATA_VAULT={vault}\n"
                                                  f"FERRATA_CHAIN_ID=11155111\nFERRATA_FROM_BLOCK={from_block}\n")


for regenesis in (False, True):
    with tempfile.TemporaryDirectory(dir=HERE) as d:
        t = pathlib.Path(d)
        env = v040_host(t)
        progs = json.loads((t / "status" / "programs.json").read_text())
        progs["programs"]["ferrata_bridge"] = {"program_account": "B" * 44}
        (t / "status" / "programs.json").write_text(json.dumps(progs))
        if regenesis:
            for f in ("wallet", "msg"):   # §3.3: the rc3 web root is in the archive, not at /srv/ferrata/www
                (t / "www" / f / "config.json").unlink()
            started(t, NEW_VAULT, NEW_ID, NEW_FROM)
        rc, restarted, out = install(t, env)
        if not regenesis:
            check("v0.4.0 with the rc3 web root in place: stops at the config step (rc3's vault and configId refused), "
                  "Caddy not restarted, the wallet's raw config served with no vault",
                  rc != 0 and "has no started bridge" in out and not restarted
                  and bridge_of(t / "www" / "wallet" / "config.json").get("vault") is None, out)
            continue
        check("v0.4.0: completes", rc == 0 and restarted, out)
        check("v0.4.0: the explorer's bridge interface is idl/ferrata_bridge.idl.json",
              (t / "www" / "idl" / "ferrata_bridge.idl.json").read_bytes() == (REPO / "idl" / "ferrata_bridge.idl.json").read_bytes()
              and (REPO / "idl" / "ferrata_bridge.idl.json").read_bytes() != (REPO / "idl" / "deployed" / "ferrata_bridge_b1.idl.json").read_bytes())
        b = bridge_of(t / "www" / "wallet" / "config.json")
        check("v0.4.0: the wallet's bridge is the host's: programs.json's ferrata_bridge, the started vault, its configId "
              "and deployment block",
              (b["program"], b.get("vault"), b.get("configId"), b.get("fromBlock")) == ("B" * 44, NEW_VAULT, NEW_ID, NEW_FROM))

# R2-H1: the regenesis's install-web.sh runs at §3.5 (install.sh), §3.6 (programs handover) and §3.9, with the rc3
# network's /etc/ferrata/bridge.env left in place until §3.7 rewrites it (as before §3.3 moved it aside): rc3's vault is
# never served, and §3.9's install takes the new bridge and passes --check.
with tempfile.TemporaryDirectory(dir=HERE) as d:
    t = pathlib.Path(d)
    env = v040_host(t)
    for f in ("wallet", "msg"):
        (t / "www" / f / "config.json").unlink()   # §3.3: the rc3 web root and web-served moved into the archive
    (t / "status" / "programs.json").unlink()      # /var/lib/ferrata/status moved too: nothing published yet
    rc3_env = f"FERRATA_ETH_RPC=https://rpc.example\nFERRATA_VAULT={RC3_VAULT}\nFERRATA_CHAIN_ID=11155111\nFERRATA_FROM_BLOCK={RC3_FROM}\n"
    (t / "etc-ferrata" / "bridge.env").write_text("FERRATA_RC3_ONLY=yes\n" + rc3_env)
    seen = []
    rc, restarted, out = install(t, env)   # §3.5
    w, e = bridge_of(t / "www" / "wallet" / "config.json"), bridge_of(t / "www" / "config.json")
    seen += [w.get("vault"), w.get("fromBlock"), e.get("vault"), bridge_of(t / "served" / "wallet-config.json").get("vault")]
    check("§3.5 with rc3's bridge.env: completes, the wallet and the explorer name no vault, no deployment block",
          rc == 0 and restarted and w.get("vault") is None and w.get("fromBlock") is None and not e.get("vault"), out)
    (t / "status" / "programs.json").write_text(json.dumps({"lez": "v0.4.0", "programs": {
        "ferrata_bridge": {"program_account": "B" * 44, "image_id": IMAGE}}, "instances": {}}))
    rc, restarted, out = install(t, env)   # §3.6
    w = bridge_of(t / "www" / "wallet" / "config.json")
    seen += [w.get("vault"), w.get("fromBlock")]
    check("§3.6 with rc3's bridge.env: completes, the new bridge program with no vault", rc == 0 and w.get("program") == "B" * 44
          and w.get("vault") is None, out)
    check("§3.5-§3.6: rc3's vault and deployment block never in the wallet, the explorer or the served copy",
          RC3_VAULT not in seen and RC3_FROM not in seen, str(seen))
    started(t, NEW_VAULT, NEW_ID, NEW_FROM, keep="FERRATA_RC3_ONLY=yes\n")   # §3.7
    rc, restarted, out = install(t, env)   # §3.9
    w, e = bridge_of(t / "www" / "wallet" / "config.json"), bridge_of(t / "www" / "config.json")
    check("§3.9: completes with the new bridge: its vault, configId, chain and deployment block in the wallet, its vault in "
          "the explorer", rc == 0 and (w.get("vault"), w.get("configId"), w.get("evmChainId"), w.get("fromBlock"), e.get("vault"))
          == (NEW_VAULT, NEW_ID, 11155111, NEW_FROM, NEW_VAULT), out)
    archive = t / "rc3"
    (archive / "etc" / "ferrata").mkdir(parents=True)
    (archive / "etc" / "ferrata" / "bridge.env").write_text(rc3_env)
    c = subprocess.run([sys.executable, "-I", str(t / "deploy" / "testnet" / "web-config.py"), "--check", str(t / "www"), str(archive)],
                       env=env, capture_output=True, text=True, timeout=60)
    check("§3.9's --check with the rc3 archive: passes", c.returncode == 0 and "FAIL" not in c.stdout, c.stdout + c.stderr)
    # §3.9's recovery: a served copy that still names rc3's vault (left by an earlier tree's install) is refused on
    # every run until it is moved aside, as the runbook says; the next run then completes.
    (t / "served" / "wallet-config.json").write_text(json.dumps({"bridge": {"vault": RC3_VAULT, "fromBlock": RC3_FROM}}))
    (t / "www" / "wallet" / "config.json").write_text(json.dumps({"bridge": {"vault": None}}))
    results = [install(t, env) for _ in range(2)]
    check("§3.9 with rc3's vault in the served copy: refused on every run, Caddy not restarted",
          all(rc != 0 and not restarted and "a value carried from another network or vault" in out for rc, restarted, out in results),
          results[-1][2])
    (t / "served" / "wallet-config.json").rename(archive / "web-served-wallet-config.json")
    rc, restarted, out = install(t, env)
    check("... and completes once that copy is moved aside", rc == 0 and restarted
          and bridge_of(t / "www" / "wallet" / "config.json").get("vault") == NEW_VAULT, out)
print("all passed" if not FAILED else f"FAILED {len(FAILED)}")
sys.exit(1 if FAILED else 0)
