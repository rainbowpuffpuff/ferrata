#!/usr/bin/env python3
"""The devnet's execution genesis (e2e/realcl/devnet.sh genesis), or a check of the one prysmctl wrote.

  elgenesis.py --predeploys el-predeploys.json --config config.yaml --deployer ADDR --genesis-time T   > el-genesis.json
  elgenesis.py --check el-genesis.out.json --config config.yaml --genesis-time T

Chain id DEPOSIT_CHAIN_ID of config.yaml (11155111: crown-driver pins Sepolia's; the network has no peers), every
pre-merge fork at block 0, terminal total difficulty 0, Shanghai through Osaka at genesis, Amsterdam (Gloas's
execution half) at GLOAS_FORK_EPOCH's first slot, the blob schedule of Cancun, Prague and Osaka (Sepolia's values),
a gas limit of 100,000,000; the alloc: the system contracts (go-ethereum's runtime code, el-predeploys.json, nonce 1),
RISC Zero's Groth16 verifier 3.2.0 at its own address (vault/test/real/fixtures/risc0-verifier-3.2.0.json: a new vault
uses it, ADR 0070) and the deployer with 1,000 ETH. Python standard library only.
"""
import argparse
import json
import pathlib
import re
import sys

SLOTS_PER_EPOCH = 32  # the mainnet preset


def config_values(path):
    v = {}
    for line in open(path):
        m = re.match(r"^([A-Z0-9_]+):\s*([^#\n]*)", line)
        if m:
            v[m.group(1)] = m.group(2).strip().strip("'\"")
    return v


def amsterdam_time(cfg, t):
    return t + int(cfg["GLOAS_FORK_EPOCH"]) * SLOTS_PER_EPOCH * int(cfg["SECONDS_PER_SLOT"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--predeploys")
    ap.add_argument("--config", required=True)
    ap.add_argument("--deployer")
    ap.add_argument("--genesis-time", type=int, required=True)
    ap.add_argument("--check")
    a = ap.parse_args()
    cfg = config_values(a.config)
    if a.check:
        g = json.load(open(a.check))
        c = g["config"]
        want = {"chainId": int(cfg["DEPOSIT_CHAIN_ID"]), "shanghaiTime": a.genesis_time, "cancunTime": a.genesis_time,
                "pragueTime": a.genesis_time, "osakaTime": a.genesis_time, "amsterdamTime": amsterdam_time(cfg, a.genesis_time)}
        bad = {k: (c.get(k), w) for k, w in want.items() if c.get(k) != w}
        if int(g["timestamp"], 16) != a.genesis_time:
            bad["timestamp"] = (g["timestamp"], a.genesis_time)
        if bad:
            sys.exit(f"{a.check}: {bad}")
        return
    blob = {"target": 6, "max": 9, "baseFeeUpdateFraction": 5007716}
    config = {
        "chainId": int(cfg["DEPOSIT_CHAIN_ID"]),
        **{k: 0 for k in ("homesteadBlock", "eip150Block", "eip155Block", "eip158Block", "byzantiumBlock",
                          "constantinopleBlock", "petersburgBlock", "istanbulBlock", "berlinBlock", "londonBlock",
                          "mergeNetsplitBlock")},
        "terminalTotalDifficulty": 0,
        "terminalTotalDifficultyPassed": True,
        "shanghaiTime": a.genesis_time, "cancunTime": a.genesis_time, "pragueTime": a.genesis_time,
        "osakaTime": a.genesis_time, "amsterdamTime": amsterdam_time(cfg, a.genesis_time),
        "blobSchedule": {"cancun": {"target": 3, "max": 6, "baseFeeUpdateFraction": 3338477}, "prague": blob, "osaka": blob},
        "depositContractAddress": cfg["DEPOSIT_CONTRACT_ADDRESS"],
    }
    alloc = {}
    for c in json.load(open(a.predeploys))["contracts"]:
        alloc[c["address"].lower()[2:]] = {"balance": "0x0", "nonce": "0x1", "code": c["code"]}
    v = json.loads((pathlib.Path(__file__).resolve().parents[2] / "vault/test/real/fixtures/risc0-verifier-3.2.0.json").read_text())
    alloc[v["address"].lower()[2:]] = {"balance": "0x0", "nonce": "0x1", "code": v["runtime"]}
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", a.deployer or ""):
        sys.exit("--deployer: an address")
    alloc[a.deployer.lower()[2:]] = {"balance": hex(1000 * 10**18)}
    g = {"config": config, "nonce": "0x0", "timestamp": hex(a.genesis_time), "extraData": "0x", "gasLimit": hex(100_000_000),
         "difficulty": "0x0", "mixHash": "0x" + "00" * 32, "coinbase": "0x" + "00" * 20, "alloc": alloc,
         "number": "0x0", "gasUsed": "0x0", "parentHash": "0x" + "00" * 32, "baseFeePerGas": hex(1_000_000_000)}
    json.dump(g, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
