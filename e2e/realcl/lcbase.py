#!/usr/bin/env python3
"""The light client's starting point on the devnet (e2e/realcl/devnet.sh base), from its beacon node's API.

  lcbase.py --beacon http://127.0.0.1:9596 --config config.yaml --out OUT

Writes into OUT (it must exist and be empty) what `crown-driver --chain devnet --fixture OUT` reads, every answer kept
byte for byte: genesis.json (/eth/v1/beacon/genesis), spec.json (/eth/v1/config/spec), version.json
(/eth/v1/node/version), finality_checkpoints.json; the finalized checkpoint's beacon_header_<slot>.json
(/eth/v1/beacon/headers/<root>) and bootstrap.ssz (/eth/v1/beacon/light_client/bootstrap/<root>, SSZ);
update_<p>.ssz, the best update of the checkpoint's period (/eth/v1/beacon/light_client/updates, SSZ, split as
scripts/fetch-sepolia-gloas.py does: its length and fork digest removed); validators.json (the finalized state's
active validators: the total active balance the weak-subjectivity period is computed from); chain.json (the
instance's configuration: chain id DEPOSIT_CHAIN_ID, the fork versions and epochs, the genesis validators root and
time, the slot length, the total active balance); SOURCE.json (every request, its answer's sha256 and the
Eth-Consensus-Version it named). Only a loopback beacon node is accepted. Python standard library only.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
# The devnet's own loopback endpoints, never through an HTTP proxy the environment names.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location("gloas", os.path.join(HERE, "..", "..", "scripts", "fetch-sepolia-gloas.py"))
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

FORKS = ["GENESIS", "ALTAIR", "BELLATRIX", "CAPELLA", "DENEB", "ELECTRA", "FULU", "GLOAS", "HEZE"]
FAR_FUTURE = 2**64 - 1
SLOTS_PER_EPOCH, EPOCHS_PER_PERIOD = 32, 256  # the mainnet preset (PRESET_BASE)


def config_values(path):
    v = {}
    for line in open(path):
        m = re.match(r"^([A-Z0-9_]+):\s*([^#\n]*)", line)
        if m:
            v[m.group(1)] = m.group(2).strip().strip("'\"")
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--beacon", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    u = urllib.parse.urlsplit(a.beacon)
    if u.scheme != "http" or "@" in u.netloc or u.hostname not in ("127.0.0.1", "localhost"):
        sys.exit(f"refusing {u.hostname}: the devnet's own beacon node only")
    if os.listdir(a.out):
        sys.exit(f"{a.out} is not empty")
    source = []

    def get(path, name, ssz=False):
        req = urllib.request.Request(a.beacon + path, headers={"accept": "application/octet-stream" if ssz else "application/json"})
        with LOCAL.open(req, timeout=60) as r:
            raw, version = r.read(), r.headers.get("Eth-Consensus-Version")
        if name:
            open(os.path.join(a.out, name), "wb").write(raw)
        source.append({"path": path, "file": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                       **({"eth_consensus_version": version} if version else {})})
        return raw if ssz else json.loads(raw)

    cfg = config_values(a.config)
    genesis = get("/eth/v1/beacon/genesis", "genesis.json")["data"]
    spec = get("/eth/v1/config/spec", "spec.json")["data"]
    get("/eth/v1/node/version", "version.json")
    # The node's own configuration is the file's (the values the light client depends on).
    for k in ["SECONDS_PER_SLOT", "SLOTS_PER_EPOCH", "EPOCHS_PER_SYNC_COMMITTEE_PERIOD", "SYNC_COMMITTEE_SIZE",
              "DEPOSIT_CHAIN_ID"] + [f"{f}_FORK_VERSION" for f in FORKS] + [f"{f}_FORK_EPOCH" for f in FORKS[1:]]:
        want = cfg.get(k) or {"SLOTS_PER_EPOCH": "32", "EPOCHS_PER_SYNC_COMMITTEE_PERIOD": "256", "SYNC_COMMITTEE_SIZE": "512"}[k]
        if str(spec.get(k, "")).lower() != want.lower():
            sys.exit(f"the beacon node's {k} is {spec.get(k)!r}, config.yaml's {want!r}")
    fin = get("/eth/v1/beacon/states/head/finality_checkpoints", "finality_checkpoints.json")["data"]["finalized"]
    root = fin["root"]
    if int(fin["epoch"]) < 1 or int(root, 16) == 0:
        sys.exit(f"nothing finalized past genesis yet: {fin}")
    hdr = get(f"/eth/v1/beacon/headers/{root}", None)
    slot = int(hdr["data"]["header"]["message"]["slot"])
    get(f"/eth/v1/beacon/headers/{root}", f"beacon_header_{slot}.json")
    get(f"/eth/v1/beacon/light_client/bootstrap/{root}", "bootstrap.ssz", ssz=True)
    period = slot // (SLOTS_PER_EPOCH * EPOCHS_PER_PERIOD)
    stream = get(f"/eth/v1/beacon/light_client/updates?start_period={period}&count=1", None, ssz=True)
    chunks = g.split_chunks(stream)
    if len(chunks) != 1:
        sys.exit(f"{len(chunks)} updates for period {period}")
    digest, payload = chunks[0]
    upd = g.parse_update(payload)
    # A finality update's finality branch is not zero (validate.rs is_finality_update). The best update of a devnet's
    # first period is attested before the first finality: Lodestar serves it with a zero finality branch, and the
    # policy (finality updates only) refuses it; the instance needs none inside the checkpoint's period.
    fin_at = 4 + 513 * 48 + 6 * 32 + 4 if upd["layout"] == "electra" else 496 + 513 * 48 + 11 * 32 + 496
    nfin = 7 if upd["layout"] == "electra" else 9
    finality = any(payload[fin_at + 32 * i:fin_at + 32 * (i + 1)] != bytes(32) for i in range(nfin))
    split = {"fork_digest": "0x" + digest.hex(), "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload),
             "layout": upd["layout"], "attested_slot": upd["attested"], "signature_slot": upd["signature_slot"],
             "finality_update": finality}
    if finality:
        open(os.path.join(a.out, f"update_{period}.ssz"), "wb").write(payload)
        source[-1].update({"file": f"update_{period}.ssz", "split": split})
    else:
        source[-1].update({"file": None, "split": split, "not_written": "not a finality update (zero finality branch): "
                           "the policy applies finality updates only, and a run inside the checkpoint's period needs none"})
    # the finalized state's validators: the checkpoint's state only if finality did not move meanwhile (checked after)
    vals = get("/eth/v1/beacon/states/finalized/validators?status=active", "validators.json")["data"]
    again = get("/eth/v1/beacon/states/head/finality_checkpoints", None)["data"]["finalized"]
    if again["root"] != root:  # read it all again from the new checkpoint (twice at most)
        tries = int(os.environ.get("REALCL_BASE_TRIES", "0"))
        if tries >= 2:
            sys.exit(f"finality moved from {root} to {again['root']} while reading the base, {tries + 1} times")
        for n in os.listdir(a.out):
            os.remove(os.path.join(a.out, n))
        os.environ["REALCL_BASE_TRIES"] = str(tries + 1)
        print(f"finality moved from {root} to {again['root']} while reading the base: again", file=sys.stderr)
        os.execv(sys.executable, [sys.executable, "-I", os.path.abspath(__file__)] + sys.argv[1:])
    total = sum(int(v["validator"]["effective_balance"]) for v in vals)
    versions = [cfg[f"{f}_FORK_VERSION"] for f in FORKS]
    epochs = [0] + [int(cfg[f"{f}_FORK_EPOCH"]) for f in FORKS[1:]]
    chain = {
        "_source": "e2e/realcl/lcbase.py: the devnet's configuration (config.yaml, checked against the beacon node's "
                   "/eth/v1/config/spec) and the node's genesis; the instance's Config (lez/wire) is built from it",
        "chain_id": int(cfg["DEPOSIT_CHAIN_ID"]),
        "sync_committee_size": 512, "slots_per_epoch": SLOTS_PER_EPOCH, "epochs_per_sync_committee_period": EPOCHS_PER_PERIOD,
        "min_sync_committee_participants": 1,
        "fork_versions": versions, "fork_epochs": [min(e, FAR_FUTURE) for e in epochs],
        "genesis_validators_root": genesis["genesis_validators_root"], "genesis_time": int(genesis["genesis_time"]),
        "seconds_per_slot": int(cfg["SECONDS_PER_SLOT"]),
        "checkpoint": {"root": root, "slot": slot, "epoch": int(fin["epoch"]), "period": period},
        "total_active_balance_gwei": total, "active_validators": len(vals),
    }
    json.dump(chain, open(os.path.join(a.out, "chain.json"), "w"), indent=1)
    json.dump(source, open(os.path.join(a.out, "SOURCE.json"), "w"), indent=1)
    print(f"base: checkpoint slot {slot} (epoch {fin['epoch']}, period {period}) root {root}; period {period}'s best update "
          f"(attested {upd['attested']}, {upd['layout']}): {'update_%d.ssz' % period if finality else 'not a finality update, not written'};"
          f" {len(vals)} active validators, {total} Gwei")


if __name__ == "__main__":
    main()
