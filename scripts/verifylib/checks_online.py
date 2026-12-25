"""The online checks: read-only requests to public endpoints (Sepolia, Ethereum mainnet, our public LEZ test network,
the live site, Sepolia beacon APIs). Nothing here signs or sends a transaction. Most wrap the repository's own
re-check scripts, each already the re-check of an EVIDENCE row; the endpoints come from the command line
(--sepolia-rpc, --mainnet-rpc, --beacon, --lez) or scripts/pubnet-endpoints.json and
scripts/reproduce/deployed-programs.json."""
from __future__ import annotations

import json
import re
import os
import subprocess
import sys
import urllib.error
import urllib.request

from .core import CheckFailed, Skipped, check, fail_if


def _run(ctx, argv, timeout=1800, env=None):
    e = dict(os.environ)
    e.update(env or {})
    argv = [sys.executable if a == "python3" else a for a in argv]
    p = subprocess.run(argv, cwd=ctx.root, capture_output=True, text=True, timeout=timeout, env=e)
    out = [ln for ln in (p.stdout + "\n" + p.stderr).splitlines() if ln.strip()]
    return p.returncode, out


def _script(ctx, argv, ok_lines=4, unreadable=(2,), timeout=1800, env=None):
    """Run a re-check script; exit 0 passes, an exit status in `unreadable` (the endpoint could not be read) skips."""
    rc, out = _run(ctx, argv, timeout=timeout, env=env)
    if rc == 0:
        return out[-ok_lines:]
    if rc in unreadable:
        raise Skipped("an endpoint could not be read: " + (out[-1] if out else f"exit {rc}"))
    raise CheckFailed("\n".join([f"exit status {rc}"] + out[-25:]))


def _first_rpc(urls, chain_id: int):
    """The first JSON-RPC of `urls` that answers eth_chainId with `chain_id`."""
    for u in urls:
        try:
            got = _eth(u, "eth_chainId", [])
            if int(got, 16) == chain_id:
                return u
        except (OSError, ValueError, KeyError, urllib.error.URLError):
            continue
    raise Skipped(f"no JSON-RPC of chain {chain_id} answered ({', '.join(urls)})")


def _eth(url, method, params, timeout=30):
    if method not in ("eth_chainId", "eth_call", "eth_blockNumber", "eth_getCode"):
        raise ValueError(f"{method}: not a read this tool sends")
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                          "User-Agent": "ferrata-verify/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    if "error" in out:
        raise ValueError(str(out["error"]))
    return out["result"]


for _run_dir, _ev, _rows in (
        ("crown-live-3", (91, 92), ("RFP-022 F.1", "RFP-022 F.3", "RFP-022 F.4", "RFP-022 F.5", "RFP-022 F.6",
                                    "RFP-022 F.7", "RFP-022 R.10", "RFP-022 S.1")),
        ("crown-live-4", (141, 142), ("RFP-022 R.10", "RFP-022 R.14", "RFP-022 S.1")),
        ("crown-live-1", (41, 42), ("RFP-022 F.1", "RFP-022 F.7", "RFP-022 R.10", "RFP-022 Sec.2", "RFP-022 Sec.6"))):
    def _fn(ctx, _d=_run_dir):
        rpc = _first_rpc(ctx.sepolia_rpc, 11155111)
        return _script(ctx, ["python3", "-I", "scripts/verify-sepolia.py", f"e2e/runs/{_d}", "--rpc", rpc])
    check(id=f"sepolia-{_run_dir}", family="sepolia", mode="online", evidence=_ev, rows=_rows,
          title=f"The live round trip {_run_dir} on Sepolia, re-read from its committed records",
          what=f"every transaction of e2e/runs/{_run_dir} (deployment, deposits, checkpoint, releases): receipts, "
               "events, the vault's code and state, the seals and journals it verified",
          against="a public Sepolia JSON-RPC (scripts/pubnet-endpoints.json, or --sepolia-rpc), read-only",
          inputs=(f"e2e/runs/{_run_dir}", "scripts/verify-sepolia.py"))(_fn)


@check(id="sepolia-live-roundtrip", family="sepolia", mode="online", evidence=(250,),
       rows=("RFP-022 F.3", "RFP-022 F.5", "RFP-022 R.10", "RFP-022 S.1"),
       title="The first full round trip on our public LEZ test network, every fact read again from both chains",
       what="e2e/runs/live-roundtrip-2026-11-24/record.json: the deposit, the root import, the claim, the burn, "
            "the checkpoint, the release, and the links between them",
       against="Sepolia's public JSON-RPC and our LEZ network's public RPC, read-only: rebuilt field by field",
       inputs=("e2e/runs/live-roundtrip-2026-11-24", "scripts/verify-live-roundtrip.py"))
def _live_roundtrip(ctx):
    rpc = _first_rpc(ctx.sepolia_rpc, 11155111)
    return _script(ctx, ["python3", "-I", "scripts/verify-live-roundtrip.py", "--check", "--rpc", rpc,
                         "--lez-rpc", ctx.lez_url + "/rpc"], ok_lines=3)


ESTOP_30 = "0x9F9994Eb4Cb5200198FEfb470f8b50301662e696"  # RiscZeroVerifierEmergencyStop of Groth16 3.0.0 (mainnet)
ROUTER = "0x8EaB2D97Dfce405A1692a21b3ff3A172d593D319"


@check(id="mainnet-risc0-3.0-stopped", family="sepolia", mode="online", evidence=(149,),
       title="RISC Zero's Groth16 verifier 3.0.0 is stopped on Ethereum mainnet (its emergency stop paused)",
       what="the 3.0.0 emergency stop's paused() and the router's verifier for selector 0x73c457ba",
       against="Ethereum mainnet by eth_call (read-only), the addresses of risc0-ethereum v3.0.0's deployment.toml "
               "(e2e/runs/mainnet-risc0-verify/upstream/); EVIDENCE row 149's run of 18 November found every "
               "recorded seal accepted through this router, before the stop; since the stop the router refuses "
               "every 3.0.0 seal (scripts/verify-mainnet-risc0.py reports them as FAIL: EnforcedPause)",
       inputs=("e2e/runs/mainnet-risc0-verify/upstream/deployment.toml",))
def _mainnet_stopped(ctx):
    rpc = _first_rpc(ctx.mainnet_rpc, 1)
    block = _eth(rpc, "eth_blockNumber", [])
    paused = int(_eth(rpc, "eth_call", [{"to": ESTOP_30, "data": "0x5c975abb"}, block]), 16)
    got = _eth(rpc, "eth_call", [{"to": ROUTER, "data": "0x3cadf449" + "73c457ba" + "0" * 56}, block])
    via = "0x" + got[-40:]
    if via.lower() != ESTOP_30.lower():
        raise CheckFailed(f"the router's verifier for 0x73c457ba is {via}, not the 3.0.0 emergency stop {ESTOP_30}")
    if paused != 1:
        raise CheckFailed(f"the 3.0.0 emergency stop {ESTOP_30} is not paused at block {int(block, 16)}")
    return [f"at mainnet block {int(block, 16):,} ({rpc}): the router's verifier for 0x73c457ba is the 3.0.0 emergency "
            f"stop {ESTOP_30[:10]}…, and it is paused: every 3.0.0 seal is refused through the router"]


VAULTS = {"v3": "0xd0B5fcC0B47D8E6f514f9D246Bb0b416b2048AF7", "live1": "0xfE3199fa2634413CbAC317371076Cae3EB2d9E54",
          "live3": "0x04eE8FF19cC11CEE4aE65d03e12b9888043de44c", "live4": "0x80555Fe53CCcEf46951B23A3c75643a4C9283470"}
GLOBAL_CAP = "0x0eb2d6fe"  # globalCap(uint8) -> (capacity, refillPerSecond, available)


@check(id="sepolia-vaults-closed", family="sepolia", mode="online", evidence=(154,),
       rows=("RFP-022 R.8", "RFP-022 Sec.4"),
       title="The four RISC Zero 3.0 vaults on Sepolia stay closed: every deposit and release cap reads zero",
       what="globalCap(deposit) and globalCap(release) of the four vaults closed on 21 November 2026 "
            "(docs/security/risc0-groth16-advisory-2026-11-21/)",
       against="Sepolia at its latest block, eth_call (read-only): capacity, refill and available all zero",
       inputs=("docs/security/risc0-groth16-advisory-2026-11-21",))
def _vaults_closed(ctx):
    rpc = _first_rpc(ctx.sepolia_rpc, 11155111)
    block = _eth(rpc, "eth_blockNumber", [])
    problems, lines = [], []
    for name, addr in VAULTS.items():
        for d, label in ((0, "deposit"), (1, "release")):
            data = GLOBAL_CAP + f"{d:064x}"
            r = _eth(rpc, "eth_call", [{"to": addr, "data": data}, block])
            words = [int(r[2 + 64 * i: 2 + 64 * (i + 1)], 16) for i in range(3)]
            if any(words):
                problems.append(f"{name} {addr}: globalCap({label}) = {words}, not zero")
        lines.append(f"{name} {addr[:10]}…: deposit and release caps zero")
    fail_if(problems, "the closed vaults")
    return [f"at Sepolia block {int(block, 16):,} ({rpc}):"] + lines


@check(id="lez-network-programs", family="lez-network", mode="online", evidence=(238, 248),
       rows=("RFP-021 S.1", "RFP-022 S.1"),
       title="The programs deployed on our public LEZ test network are the ones the repository rebuilds",
       what="each program's loader header on the network (the image id LEZ runs, immutable) and the network's "
            "/programs.json",
       against="scripts/reproduce/deployed-programs.json (the image ids and binaries the repository's reproducible "
               "build gives)", inputs=("scripts/reproduce/check_network.py", "scripts/reproduce/deployed-programs.json"))
def _network_programs(ctx):
    rc, out = _run(ctx, ["python3", "-I", "scripts/reproduce/check_network.py", "chain", "--network", ctx.lez_url])
    if rc == 0:
        return out[-12:]
    fails = [ln for ln in out if "FAIL" in ln]
    unlisted = [ln.split()[0] for ln in fails if "not in the list" in ln]
    unread = [ln.split()[0] for ln in fails if "unread:" in ln]
    if rc == 1 and unread and len(unread) + len(unlisted) == len(fails):
        # The chain could not be read (the RPC timed out): nothing was compared, so this is a skip, and it says what
        # it could not check, the programs the network lists beyond deployed-programs.json among them.
        raise Skipped(f"the network's RPC could not be read: {len(unread)} listed program(s) unread "
                      f"({', '.join(unread)})" + (f"; {len(unlisted)} deployed but not in the list, not checked "
                                                  f"either ({', '.join(unlisted)})" if unlisted else ""))
    if rc != 1 or len(unlisted) != len(fails):
        raise CheckFailed("\n".join([f"exit status {rc}"] + out[-25:]))
    # Deployed programs the reproduction list does not hold yet: each must be a build docs/image-ids.md records
    # (image id and binary SHA-256 both equal), and its loader header on chain must name that id, immutable.
    from . import lez
    ids = (ctx.root / "docs/image-ids.md").read_text()
    pub = json.loads(urllib.request.urlopen(urllib.request.Request(
        ctx.lez_url + "/programs.json", headers={"User-Agent": "ferrata-verify/1"}), timeout=30).read())["programs"]
    rpc = lez.Rpc(ctx.lez_url + "/rpc")
    loader = lez.b58encode(bytes([0xFE]) * 32)
    lines, problems = [], []
    for name in unlisted:
        p = pub.get(name) or {}
        img, sha = str(p.get("image_id", "")).removeprefix("0x"), str(p.get("binary_sha256", ""))
        row = next((ln for ln in ids.splitlines() if img and img in ln and sha and sha in ln), None)
        view = rpc.call("getAccountView", [{"account_id": p.get("program_account", ""), "program_account_id": loader}])
        hdr = bytes((view or {}).get("data", {}).get("actor_states", {}).get(loader, []))
        on_chain = len(hdr) == 66 and hdr[0] == 0 and hdr[1:33].hex() == img and hdr[65] == 1
        if row is None or not on_chain:
            problems.append(f"{name}: deployed, not in the list, and " + ("its header on chain is not an immutable "
                            "header naming its published id" if not on_chain else "no build of docs/image-ids.md "
                            "has its image id and binary SHA-256"))
        else:
            lines.append(f"{name}: deployed ({img[:16]}…, immutable on chain), equal to a build docs/image-ids.md "
                         "records; not yet in deployed-programs.json (its rebuild by scripts/reproduce/deployed.sh "
                         "is not recorded)")
    fail_if(problems, "the deployed programs")
    return [ln for ln in out if "ok" in ln.split()[-1:] or "programs ok" in ln][-12:] + lines


@check(id="lez-network-head", family="lez-network", mode="online", evidence=(242,), rows=("RFP-021 S.7",),
       title="The test network's head block and each light-client instance against a public beacon API",
       what="the head block (its hash recomputed from its bytes) and each instance's finalized Ethereum header, "
            "read from the instance's account and hashed to its block root",
       against="a public Sepolia beacon API's root at the same slot (the providers the network's config.json names)",
       inputs=("deploy/testnet/web/explorer/agents/ferrata_check.py",))
def _network_head(ctx):
    return _script(ctx, ["python3", "-I", "deploy/testnet/web/explorer/agents/ferrata_check.py", ctx.lez_url + "/"],
                   ok_lines=8)


def _balance(ctx, account):
    """An account's balance on the test network; no answer from its RPC is a skip that says so (the gateway answered,
    the chain did not), any answer is the check's to judge."""
    from . import lez
    try:
        return lez.Rpc(ctx.lez_url + "/rpc", budget_s=60).call("getAccountBalance", [account])
    except lez.RpcError as e:
        if "no answer within" in str(e):
            raise Skipped(f"the network's RPC could not be read: {e}") from e
        raise


_FETCH_ERR = re.compile(r"(?:cannot fetch \(|cannot read the served manifest \S+: )(\w+): (\S+)")


def _transient(line: str) -> bool:
    """A failure line of site-manifest.py that says the host could not be reached, not what it served: a transport
    error, or HTTP 408, 429 or 5xx. A definite answer (HTTP 404 and every other 4xx) is a finding."""
    m = _FETCH_ERR.search(line)
    if not m:
        return False
    kind, detail = m.group(1), m.group(2).rstrip(")")
    if kind == "HTTPError":
        return detail.isdigit() and (int(detail) in (408, 429) or 500 <= int(detail) < 600)
    return kind != "ValueError"


@check(id="site-manifest-online", family="site", mode="online", evidence=(239,),
       title="The live site serves the files the repository holds",
       what="the manifest the host serves and every file it lists, hashed here",
       against="the committed manifest (deploy/testnet/web/trust/bridge/verify/manifest.json) and the git blobs it "
               "names", needs=("python3", "git", "network"), inputs=("scripts/site-manifest.py",))
def _site_manifest(ctx):
    # A file the host did not serve in time is not a file that differs: read once more, and if only transport
    # failures remain, the check is a skip (it could not see those files), never a pass; any definite answer fails.
    argv = ["python3", "-I", "scripts/site-manifest.py", "verify", "--site", ctx.lez_url, "--no-second"]
    for attempt in (1, 2):
        rc, out = _run(ctx, argv, timeout=1800)
        if rc == 0:
            return out[-4:]
        fails = [ln for ln in out if ln.lstrip().startswith("FAIL ")]
        if not fails or not all(_transient(ln) for ln in fails):
            raise CheckFailed("\n".join([f"exit status {rc}"] + out[-25:]))
    raise Skipped(f"{len(fails)} file(s) could not be fetched from the host, twice: " + fails[0].strip()[:160])


def _unanswered(path):
    """What the host said to the probe's first five questions when it answered none of them: no connection, or HTTP
    408, 429 or 5xx each time (its gateway, when the sequencer behind it is down). None when any answer was definite."""
    methods = ("checkHealth", "getLastBlockId", "getFeeState", "getProgramIds", "getChannelId")
    try:
        said = [json.loads(path.read_text())[m] for m in methods]
    except (OSError, ValueError, KeyError):
        return None
    def lost(answer):
        code = answer.get("http_error", 0)
        return "transport_error" in answer or code in (408, 429) or 500 <= code < 600
    return f"{len(methods)} calls, the first answered by {said[0]}" if all(map(lost, said)) else None


@check(id="day1-discover-online", family="lez-network", mode="online", evidence=(248,),
       title="The day-one kit's read-only probe of the test network: what the endpoint is",
       what="lez/testnet04/day1.sh discover: health, the head and fee state, the program ids the endpoint holds, "
            "its channel, the clock, whether it is a v0.4 network at all (a method v0.3 lacks)",
       against="the endpoint's own answers, read only: JSON-RPC reads (checkHealth, getLastBlockId, getFeeState, "
               "getProgramIds, getChannelId, getBlock, getPublications) and no transaction (the script's own "
               "header says it sends none)",
       needs=("bash", "python3", "curl", "network"), inputs=("lez/testnet04/day1.sh",))
def _day1_discover(ctx):
    # The state the probe writes goes to .scratch: the script's default is beside the repository.
    state = ctx.root / ".scratch" / "day1-discover"
    state.mkdir(parents=True, exist_ok=True)
    (state / "discover.json").unlink(missing_ok=True)
    rc, out = _run(ctx, ["bash", "lez/testnet04/day1.sh", "discover", ctx.lez_url.rstrip("/") + "/rpc"],
                   env={"FERRATA_DAY1_STATE": str(state)})
    if rc != 0:
        # The probe ends with 3 both for a network that is no v0.4 one and for one it could not read.
        lost = _unanswered(state / "discover.json") if rc == 3 else None
        if lost:
            raise Skipped(f"the endpoint could not be read: {lost}")
        raise CheckFailed("\n".join([f"exit status {rc}"] + out[-10:]))
    try:
        d = json.loads((state / "discover.json").read_text())
    except (OSError, ValueError) as e:
        raise CheckFailed(f"discover wrote no readable answer at {state / 'discover.json'}: {e}")
    head = d.get("getLastBlockId", {})
    if not isinstance(head.get("result"), int) or "error" in d.get("checkHealth", {}):
        raise Skipped(f"the endpoint could not be read: checkHealth {d.get('checkHealth')}, "
                      f"getLastBlockId {head}")
    return out[-6:]


SOURCIFY_FIELDS = ("vault", "registry", "token", "emergencyStop", "groth16Verifier")


def _sourcify_rows(lines):
    """(field, address, match) for each contract line the script prints; match None when the reply was unreadable
    (the script prints `unreadable` where a readable reply gives `exact_match`, `match` or `none`)."""
    out = []
    for ln in lines:
        parts = ln.split()
        if parts and parts[0] in SOURCIFY_FIELDS:
            out.append((parts[0], parts[1],
                        next((w for w in parts[2:] if w in ("exact_match", "match", "none")), None)))
    return out


@check(id="sourcify-status-online", family="sepolia", mode="online", evidence=(122,),
       title="What Sourcify holds for every contract of the live round trip (the crown-live-3 deployment)",
       what="vault/script/sourcify.sh status: each of the five addresses' match (exact, a match, or nothing) and "
            "the fully qualified name Sourcify shows for it, every one of the five asked about at its recorded "
            "address",
       against="the exact matches EVIDENCE row 122 records for crown-live-3's five contracts (vault, registry, token, "
               "emergency stop, Groth16 verifier; five of the row's twelve, which cover three deployments); GET "
               "requests only (the script's `risc0` and `vault` modes publish, and are not run here)",
       needs=("bash", "curl", "jq", "network"), inputs=("vault/script/sourcify.sh", "e2e/runs/crown-live-3"))
def _sourcify_status(ctx):
    # exit 0 either way: the verdict is read from what it prints, one line per contract.
    rc, out = _run(ctx, ["bash", "vault/script/sourcify.sh", "status"])
    if rc != 0:
        raise CheckFailed("\n".join([f"exit status {rc}"] + out[-10:]))
    rows = _sourcify_rows(out)
    if not rows:
        raise Skipped("the script named no contract (the deployment record names none)")
    if any(m is None for _, _, m in rows):
        raise Skipped("sourcify.dev could not be read: " + out[0].strip()[:160])
    # Every one of the five contracts, each exactly once, each asked about at the address the deployment record
    # holds for it: the script itself skips a field the record lacks, so seeing one row is not seeing them all.
    deploy = json.loads((ctx.root / "e2e/runs/crown-live-3/deploy.json").read_text())
    problems = []
    for field in SOURCIFY_FIELDS:
        own = [r for r in rows if r[0] == field]
        address = deploy.get(field)
        if len(own) != 1:
            problems.append(f"{field}: {len(own)} rows in the script's answer, one expected")
            continue
        _, asked, match = own[0]
        if not address:
            problems.append(f"{field}: the deployment record names no address for it")
        elif asked != address:
            problems.append(f"{field}: asked about {asked}, the deployment record holds {address}")
        elif match != "exact_match":
            problems.append(f"{field} {address}: Sourcify holds {match}")
    fail_if(problems, "the contracts")
    return [f"{f:16} {deploy[f]}  exact_match" for f in SOURCIFY_FIELDS if deploy.get(f)]


@check(id="updater-live-sepolia-beacon", family="beacon", mode="online", evidence=(99, 104),
       rows=("RFP-021 U.3", "RFP-021 R.4", "RFP-021 R.5"),
       title="The updater's 8 h live run on LEZ sequencers: its record re-checked, every applied root against Sepolia",
       what="lez/updater/results/live-sepolia (zone-2): the journal against the manifest, the jobs' steps in order, "
            "the instance at the end; every applied job's finalized root",
       against="a public Sepolia beacon API: the canonical block at each slot",
       inputs=("lez/updater/results/live-sepolia",))
def _updater_beacon(ctx):
    for b in ctx.beacon:
        rc, out = _run(ctx, ["python3", "-I", "lez/updater/results/live-sepolia/check.py",
                             "lez/updater/results/live-sepolia/zone-2", "--beacon", b], timeout=1800)
        if rc == 0:
            return out[-4:]
        if any("Traceback" in ln for ln in out) or rc not in (1, 2):
            continue
        raise CheckFailed("\n".join([f"exit status {rc} ({b})"] + out[-20:]))
    raise Skipped(f"no beacon API answered ({', '.join(ctx.beacon)})")


CATALOG_INDEX = "https://raw.githubusercontent.com/landclimber/ferrata-modules/refs/heads/main/index/index.json"


def _release_rows(text: str) -> dict:
    """(module, version) -> (rootHash, sha256) from releases/RELEASE-INTEGRITY.md's tables."""
    out = {}
    for ln in text.splitlines():
        m = re.match(r"^\| `(ferrata_[a-z_]+)` \| `(\d+\.\d+\.\d+)` \| https://github\.com/landclimber/", ln)
        if not m:
            continue
        hexes = re.findall(r"`([0-9a-f]{64})`", ln)
        if len(hexes) >= 2:
            out[(m.group(1), m.group(2))] = (hexes[-2], hexes[-1])
    return out


@check(id="catalog-index-online", family="signature", mode="online", evidence=(253, 262),
       rows=("RFP-021 S.9", "RFP-021 S.10", "RFP-022 U.10", "RFP-022 S.3"),
       title="The published module catalog's index names the packages the release record gives",
       what="every package version of landclimber/ferrata-modules' index/index.json: its rootHash and sha256",
       against="releases/RELEASE-INTEGRITY.md's tables (each row the release sidecar's values, recorded at "
               "publication); every recorded release still offered", inputs=("releases/RELEASE-INTEGRITY.md",))
def _catalog_index(ctx):
    want = _release_rows((ctx.root / "releases/RELEASE-INTEGRITY.md").read_text())
    if not want:
        raise CheckFailed("releases/RELEASE-INTEGRITY.md holds no release rows")
    try:
        req = urllib.request.Request(CATALOG_INDEX, headers={"User-Agent": "ferrata-verify/1"})
        idx = json.loads(urllib.request.urlopen(req, timeout=30).read())
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise Skipped(f"the catalog's index could not be read: {e}") from e
    got = {}
    for p in idx.get("packages", []):
        for v in p.get("versions", []):
            ref = v.get("publisherRef", "")
            ver = ref.rsplit("-v", 1)[-1] if "-v" in ref else v.get("version", "")
            got[(p["name"], ver)] = (v.get("rootHash", ""), v.get("sha256", ""))
    problems = []
    for key, (root, sha) in sorted(want.items()):
        g = got.get(key)
        if g is None:
            problems.append(f"{key[0]} {key[1]}: in the release record, not in the published index")
        elif g != (root, sha):
            problems.append(f"{key[0]} {key[1]}: the index says rootHash {g[0][:12]}…, sha256 {g[1][:12]}…; the "
                            f"record {root[:12]}…, {sha[:12]}…")
    extra = sorted(set(got) - set(want))
    fail_if(problems, "the published catalog")
    return [f"{len(want)} of {len(want)} recorded releases in the published index with the same rootHash and sha256 "
            f"({len(got)} versions published" + (f"; not in the record: {', '.join(f'{a} {b}' for a, b in extra)})"
                                                 if extra else ")")]


@check(id="gasdrop-terms-online", family="lez-network", mode="online", evidence=(258,),
       rows=("RFP-022 U.5", "RFP-022 Priv.7"),
       title="The test network publishes its gas-drop terms, and its guest is the one the repository builds",
       what="the gateway's /relayer/gas-drop terms (the relayer's LEZ account, the gas-drop guest's image id, the "
            "native LEZ a drop gives, its inbox)",
       against="docs/image-ids.md's gas-drop guest row; the relayer's balance on the network (at least one drop)",
       inputs=("docs/image-ids.md",))
def _gasdrop_terms(ctx):
    try:
        req = urllib.request.Request(ctx.lez_url + "/relayer/gas-drop", headers={"User-Agent": "ferrata-verify/1",
                                                                                "Accept": "application/json"})
        terms = json.loads(urllib.request.urlopen(req, timeout=30).read())
    except urllib.error.HTTPError as e:
        raise CheckFailed(f"{ctx.lez_url}/relayer/gas-drop answered HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise Skipped(f"the gateway could not be read: {e}") from e
    from . import lez
    img = str(terms.get("imageId", "")).lower().removeprefix("0x")
    rows = [ln for ln in (ctx.root / "docs/image-ids.md").read_text().splitlines()
            if ln.startswith("|") and img and img in ln.lower()]
    if not rows or not any("gasdrop" in ln.lower() or "gas-drop" in ln.lower() or "gas drop" in ln.lower()
                           for ln in rows):
        raise CheckFailed(f"the published gas-drop guest {img[:16]}… is not a gas-drop row of docs/image-ids.md")
    try:
        amount = int(terms.get("amount"))
        relayer = lez.b58encode(bytes.fromhex(str(terms.get("relayer", "")).removeprefix("0x")))
    except (TypeError, ValueError) as e:
        raise CheckFailed(f"the published terms name no usable drop or relayer: {e}") from e
    if amount <= 0:
        raise CheckFailed(f"the published drop is {amount} native units: not a drop")
    bal = _balance(ctx, relayer)
    if not isinstance(bal, int) or bal < amount:
        raise CheckFailed(f"the relayer's account {relayer} holds {bal}, less than one drop ({amount})")
    return [f"terms: relayer {relayer[:10]}…, guest {img[:16]}… (docs/image-ids.md: a gas-drop row), "
            f"{amount:,} native units a drop, covers {', '.join(terms.get('covers', []))}",
            f"the relayer's account holds {bal:,} native units ({bal // amount:,} drops)"]


@check(id="faucet-terms-online", family="lez-network", mode="online", evidence=(243, 248),
       title="The test network's faucet publishes its terms; its balance on chain is the published one and covers a "
             "day of grants",
       what="the gateway's GET /faucet: its account, its balance (read live), the grant and its limits",
       against="the account's balance as the network's RPC serves it right after (getAccountBalance): equal to the "
               "published balance within five grants (grants or a top-up between the two reads), and at least a day "
               "of grants at the published global hourly limit (100 grants if none is published)", inputs=())
def _faucet_terms(ctx):
    from . import lez
    try:
        req = urllib.request.Request(ctx.lez_url + "/faucet", headers={"User-Agent": "ferrata-verify/1",
                                                                      "Accept": "application/json"})
        terms = json.loads(urllib.request.urlopen(req, timeout=30).read())
    except urllib.error.HTTPError as e:
        raise CheckFailed(f"{ctx.lez_url}/faucet answered HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise Skipped(f"the gateway could not be read: {e}") from e
    acct = terms.get("faucet_account")
    if terms.get("balance") is None and acct:
        # The gateway reads the faucet's balance from the network: with no balance published, the network's RPC is
        # read first, and no answer from it is a skip (_balance's); an answer leaves the missing balance a failure.
        _balance(ctx, acct)
    try:
        grant, published = int(terms.get("amount", 0)), int(terms.get("balance"))
    except (TypeError, ValueError) as e:
        raise CheckFailed(f"/faucet publishes no usable grant or balance: {terms}") from e
    bal = _balance(ctx, acct)
    hourly = (terms.get("limits") or {}).get("global_per_hour")
    need = 24 * int(hourly) if isinstance(hourly, int) and hourly > 0 else 100
    problems = []
    if not isinstance(bal, int) or grant <= 0:
        raise CheckFailed(f"the faucet {acct} holds {bal!r} on chain; a grant is {grant}")
    if abs(published - bal) > 5 * grant:
        problems.append(f"/faucet publishes a balance of {published:,}; the chain holds {bal:,} for {acct}")
    if bal < need * grant:
        problems.append(f"the faucet holds {bal:,}: {bal // grant:,} grants, under a day at the hourly limit ({need:,})")
    fail_if(problems, "the faucet")
    return [f"faucet {acct[:10]}…: a grant of {grant:,} native units (1 LGO = 10^9), limits {terms.get('limits')}",
            f"its balance on chain {bal:,}, the published {published:,}: {bal // grant:,} grants, at least {need:,} "
            "(a day at the global hourly limit)"]


@check(id="sepolia-31-vault", family="sepolia", mode="online", evidence=(232,), rows=("RFP-022 R.8",),
       title="The RISC Zero 3.1 vault of our test network, deployed on Sepolia, read back against its record",
       what="vault/deployments/sepolia-31-B.json and vault/script/params/sepolia-31.json: every address the "
            "deployer's creation at its nonce, the verifier 3.1.0, the emergency stop, the programs, configuration, "
            "roles, delta, floors and caps", needs=("bash", "cast", "network"),
       against="Sepolia by cast call (read-only), through vault/deployments/sepolia-31-B.check.sh",
       inputs=("vault/deployments/sepolia-31-B.json", "vault/deployments/sepolia-31-B.check.sh"))
def _sepolia_31(ctx):
    # Two of its reads are at past blocks (the vault's code before and at its creation block): an endpoint that
    # prunes history cannot answer them, so the endpoints are tried in turn until one serves them.
    history = ("pruned", "missing trie node", "header not found", "historical state", "is not available")
    tried = []
    for rpc in ctx.sepolia_rpc:
        rc, out = _run(ctx, ["bash", "vault/deployments/sepolia-31-B.check.sh", "."], env={"RPC": rpc}, timeout=900)
        fails = [ln for ln in out if ln.startswith("FAIL")]
        if rc == 0 and not fails:
            return [f"{sum(1 for ln in out if ln.startswith('ok'))} reads equal the record ({rpc})"] + out[-1:]
        pruned = any(h in ln for ln in fails for h in history)
        if pruned and all(any(h in ln for h in history) or "has code at block" in ln for ln in fails):
            tried.append(rpc)
            continue
        raise CheckFailed("\n".join([f"exit status {rc} ({rpc})"] + (fails or out)[-20:]))
    raise Skipped(f"no Sepolia endpoint served the past blocks the record names ({', '.join(tried)}): give an "
                  "archive endpoint with --sepolia-rpc")


@check(id="sepolia-verifiers", family="sepolia", mode="online", evidence=(154, 232), rows=("RFP-022 R.8",),
       title="Each Sepolia vault's Groth16 verifier: 3.1.0, or 3.0.0 only behind closed caps",
       what="the verifier behind each vault's emergency stop (its SELECTOR) for the four 3.0 vaults and the 3.1 vault",
       against="vault/script/check-verifier.sh's rule: 3.1.0 ok; 3.0.0 (which accepts forged claims) ok only while "
               "the vault's deposit and release caps both read 0", needs=("bash", "cast", "network"),
       inputs=("vault/script/check-verifier.sh",))
def _sepolia_verifiers(ctx):
    rpc = _first_rpc(ctx.sepolia_rpc, 11155111)
    lines, problems = [], []
    for name, addr in list(VAULTS.items()) + [("test-network", "0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787")]:
        rc, out = _run(ctx, ["bash", "vault/script/check-verifier.sh", addr, rpc], timeout=300)
        (lines if rc == 0 else problems).append(f"{name} {addr[:10]}…: " + (out[-1] if out else f"exit {rc}"))
    fail_if(problems, "the vaults' verifiers")
    return lines


# The runs the requirement rows and the release record cite, with the conclusion they record (two are recorded as
# failures, and say why: docs/requirements-status.md RFP-022 S.2; releases/RELEASE-INTEGRITY.md "Partial releases").
GITHUB_RUNS = (
    # (repository, run id, workflow file, conclusion, head commit prefix or "", what the documents say)
    ("rainbowpuffpuff/ferrata", 43730879603, "ci.yml", "success", "", "R.12: ci passed on main"),
    ("rainbowpuffpuff/ferrata", 44172503761, "ci.yml", "success", "", "R.12: ci passed on main"),
    ("rainbowpuffpuff/ferrata", 45075900693, "ci.yml", "success", "8c38d723", "R.12: all 13 jobs, second attempt"),
    ("rainbowpuffpuff/ferrata", 45110242188, "ci.yml", "success", "907736e8", "R.12: the sharded workflow"),
    ("rainbowpuffpuff/ferrata", 45113163918, "lez-full.yml", "success", "907736e8", "R.12: the unsharded backstop"),
    ("rainbowpuffpuff/ferrata", 45154960642, "ci.yml", "success", "0f4232d7", "R.12: ci at main's head"),
    ("rainbowpuffpuff/ferrata", 45154960663, "macos.yml", "success", "0f4232d7", "R.12, RFP-022 S.2: macos"),
    ("rainbowpuffpuff/ferrata", 46141961725, "ci.yml", "success", "4ca8d7c6", "R.12: ci at main's head, 28 November"),
    ("rainbowpuffpuff/ferrata", 46141961734, "sequencer.yml", "success", "4ca8d7c6", "R.12: sequencer at main's head"),
    ("rainbowpuffpuff/ferrata", 46141961708, "macos.yml", "success", "4ca8d7c6", "R.12, RFP-022 S.2: macos at main's head"),
    ("rainbowpuffpuff/ferrata", 45110242235, "macos.yml", "failure", "907736e8", "RFP-022 S.2: macos's first run failed"),
    ("rainbowpuffpuff/ferrata", 45149028056, "macos.yml", "success", "", "RFP-022 S.2: macos green after the fix"),
    ("rainbowpuffpuff/ferrata", 46312159068, "macos.yml", "failure", "733085cb",
     "RFP-022 S.2: the six-module run failed in the updater's export (BSD wc)"),
    ("rainbowpuffpuff/ferrata", 46339947926, "macos.yml", "success", "3dd17af7",
     "RFP-022 S.2: six modules built, five loaded and called in Logos Core on macOS"),
    ("rainbowpuffpuff/ferrata", 45333224944, "sequencer.yml", "success", "", "S.2, RFP-022 R.10: sequencer jobs"),
    ("rainbowpuffpuff/ferrata", 45355193681, "sequencer.yml", "success", "", "S.2, RFP-022 R.10: sequencer jobs"),
    ("rainbowpuffpuff/ferrata", 45426641262, "sequencer.yml", "success", "", "S.2, RFP-022 R.10: sequencer jobs"),
    ("landclimber/ferrata-modules", 45438763159, "release-all.yml", "failure", "",
     "S.9/S.10: release-all, six releases published, two legs failed or never ran"),
    ("landclimber/ferrata-modules", 45454593821, "rebuild-index.yml", "success", "", "S.9/S.10: the index"),
    ("landclimber/ferrata-modules", 45543214624, "release-ferrata_bridge_module.yml", "success", "",
     "RFP-022 U.10, S.3: the update"),
    ("landclimber/ferrata-modules", 45543219299, "release-ferrata_bridge_ui.yml", "success", "",
     "RFP-022 U.10, S.3: the mini-app"),
)


@check(id="github-ci-runs", family="github", mode="online", evidence=(165, 207, 230, 251, 252, 253, 262, 326),
       rows=("RFP-021 R.12", "RFP-021 S.2", "RFP-022 R.10", "RFP-022 S.2", "RFP-021 S.9", "RFP-021 S.10",
             "RFP-022 U.10", "RFP-022 S.3"),
       title="The GitHub Actions runs the documents cite concluded as they say",
       what="each run id the requirement rows and the release record cite: its workflow, its head commit where the "
            "row names one, its conclusion (two are recorded as failures, with their causes)",
       against="GitHub's public API (api.github.com/repos/…/actions/runs/ID), read-only, no token",
       inputs=(".github/workflows/ci.yml", ".github/workflows/macos.yml", "releases/RELEASE-INTEGRITY.md"))
def _github_runs(ctx):
    status = (ctx.root / "docs/requirements-status.md").read_text()
    record = (ctx.root / "releases/RELEASE-INTEGRITY.md").read_text() + (ctx.root / "docs/EVIDENCE.md").read_text()
    problems, lines = [], []
    for repo, run, wf, want, sha, note in GITHUB_RUNS:
        if str(run) not in status and str(run) not in record:
            problems.append(f"{run}: no longer cited by docs/requirements-status.md, docs/EVIDENCE.md or the release record")
            continue
        try:
            req = urllib.request.Request(f"{ctx.github_api}/repos/{repo}/actions/runs/{run}",
                                         headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": "ferrata-verify/1"})
            d = json.loads(urllib.request.urlopen(req, timeout=30).read())
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise Skipped(f"GitHub's API refused (HTTP {e.code}: its unauthenticated rate limit)") from e
            problems.append(f"{repo} run {run}: HTTP {e.code}")
            continue
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise Skipped(f"GitHub's API could not be read: {e}") from e
        got = (str(d.get("path", "")).rsplit("/", 1)[-1], d.get("conclusion"), str(d.get("head_sha", "")))
        if got[0] != wf or got[1] != want or (sha and not got[2].startswith(sha)):
            problems.append(f"{repo} run {run} ({note}): {got[0]}, {got[1]}, {got[2][:8]}; the documents say {wf}, "
                            f"{want}" + (f", {sha}" if sha else ""))
        else:
            lines.append(f"{repo} {run}: {wf} {want} at {got[2][:8]} ({note})")
    fail_if(problems, "the cited GitHub runs")
    return [f"{len(lines)} of {len(GITHUB_RUNS)} cited runs concluded as the documents say"] + lines


# ---- Ferrata on LEZ's public testnet (LEZ v0.4.1), docs/testnet041.md ------------------------------------------------

TESTNET041_RECORDS = ("e2e/runs/testnet041-1", "e2e/runs/testnet041-bridge-1", "e2e/runs/testnet041-probes-1",
                      "e2e/runs/testnet041-return-1", "e2e/runs/testnet041-freezes-1", "e2e/runs/testnet041-freezes-2",
                      "e2e/runs/testnet041-volume-1", "e2e/runs/testnet041-return-2")
# the second vault's (RISC Zero 3.2.0): a run of the checker takes one vault, so its records are read apart
TESTNET041_SECOND = ("e2e/runs/testnet041-1", "e2e/runs/testnet041-bridge-2", "e2e/runs/testnet041-return-3")
# The rows docs/testnet041.md's table names for the checks of scripts/verify-testnet041.py, every one of them.
TESTNET041_ROWS = ("RFP-021 F.1", "RFP-021 F.2", "RFP-021 F.3", "RFP-021 F.5", "RFP-021 F.7", "RFP-021 F.9",
                   "RFP-021 F.10", "RFP-021 F.11", "RFP-021 F.13", "RFP-021 F.14", "RFP-021 P.3", "RFP-021 VS.3",
                   "RFP-021 VS.5", "RFP-021 S.1",
                   "RFP-022 F.1", "RFP-022 F.2", "RFP-022 F.3", "RFP-022 F.4", "RFP-022 F.7", "RFP-022 F.15",
                   "RFP-022 R.3", "RFP-022 R.8", "RFP-022 Sec.2", "RFP-022 Sec.3", "RFP-022 Sec.8", "RFP-022 S.1")
_SUMMARY = re.compile(r"^(\d+) checks: (\d+) PASS, (\d+) FAIL, (\d+) PENDING, (\d+) SKIP$")


def not_passed(out: list) -> list:
    """Each FAIL, PENDING and SKIP line of scripts/verify-testnet041.py's output with the first lines under it: its title
    and why."""
    kept, left = [], 0
    for ln in out:
        if re.match(r"^(PASS|FAIL|PENDING|SKIP)\s", ln):
            left = 0 if ln.startswith("PASS") else 7
        elif not ln.startswith("  "):
            left = 0
        if left:
            kept.append(ln)
            left -= 1
    return kept


@check(id="testnet041-online", family="lez-testnet", mode="online", evidence=(334, 335, 336, 337, 338, 339, 341, 342),
       rows=TESTNET041_ROWS,
       title="Ferrata's run on LEZ's public testnet (v0.4.1) and Sepolia, read back from public endpoints",
       what="scripts/verify-testnet041.py over the eight records of docs/testnet041.md: the network, both programs' "
            "immutable headers and image ids, every recorded LEZ transaction, the light client's configuration, "
            "checkpoint, updates and roots, the attestation, the vault, the deposits, the bridge's LEZ transactions "
            "and nullifiers, the seals (eth_call), the releases, finality and the blocks' inscriptions on the Logos "
            "Blockchain; any FAIL fails this check, PENDING and SKIP are listed",
       against="the LEZ testnet's JSON-RPC (https://testnet.lez.logos.co), three Sepolia JSON-RPCs and three beacon "
               "APIs (the first three of --sepolia-rpc and --beacon, then scripts/pubnet-endpoints.json's) and the "
               "Logos Blockchain explorer, read-only, at most 2 requests a second to each host",
       inputs=("scripts/verify-testnet041.py", "docs/testnet041.md") + TESTNET041_RECORDS, timeout=3600)
def _testnet041(ctx):
    return _read_back(ctx, TESTNET041_RECORDS)


@check(id="testnet041-second-vault-online", family="lez-testnet", mode="online", evidence=(366, 367),
       rows=("RFP-022 F.7", "RFP-022 R.8", "RFP-022 S.1", "RFP-022 Sec.2", "RFP-022 Sec.3"),
       title="The second vault's round trip with LEZ's public testnet, read back from public endpoints",
       what="scripts/verify-testnet041.py over the light client's record and the second vault's two: what testnet041-online "
            "reads, for the vault on RISC Zero's verifier 3.2.0",
       against="as testnet041-online",
       inputs=("scripts/verify-testnet041.py", "docs/testnet041.md") + TESTNET041_SECOND, timeout=3600)
def _testnet041_second(ctx):
    return _read_back(ctx, TESTNET041_SECOND)


def _read_back(ctx, records) -> list:
    """scripts/verify-testnet041.py over the records: its summary and what did not pass; any FAIL fails."""
    cache = (ctx.cache or ctx.root / ".scratch" / "verify-cache") / "verify-testnet041"
    cache.mkdir(parents=True, exist_ok=True)
    argv = ["python3", "-I", "scripts/verify-testnet041.py", *records, "--expect-delta", "39660",
            "--l1-max", "12", "--cache", str(cache)]
    for url in ctx.sepolia_rpc[:3]:
        argv += ["--sepolia-rpc", url]
    for url in ctx.beacon[:3]:
        argv += ["--beacon", url]
    rc, out = _run(ctx, argv, timeout=3600)
    summary = next((m for m in map(_SUMMARY.match, out) if m), None)
    if summary is None:
        raise CheckFailed("\n".join([f"exit status {rc}: no summary line"] + out[-25:]))
    total, passed, failed, pending, skipped = (int(g) for g in summary.groups())
    if rc != 0 or failed:
        raise CheckFailed("\n".join([f"exit status {rc}: {summary.group(0)}"] + not_passed(out) +
                                    [ln for ln in out if ln.startswith("requests by host")]))
    if passed == 0:
        raise Skipped(f"no check could read the chains: {summary.group(0)}")
    return [summary.group(0)] + not_passed(out) + [ln for ln in out if ln.startswith("requests by host")]
