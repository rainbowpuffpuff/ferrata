#!/usr/bin/env python3
"""The one params file of the RFP-022 run's Sepolia vault on the public LEZ testnet (rule (A), FerrataVaultV040).

    python3 -I deploy/testnet041/make-params.py --inputs deploy/testnet041/inputs.json --crown-driver BIN \
        --out-dir DIR [--cast BIN]

Writes, into DIR:
  identity.json  the zone's identity as `crown-driver config-id` reads it (ferrata-bridge-identity's layout);
  config.json    what `crown-driver config-id --identity identity.json --vault VAULT` prints, with CROWN_ADMIN,
                 CROWN_FREEZE_AUTHORITY and CROWN_FEE_RECIPIENT from inputs.lezControls: the bridge's configuration,
                 the file `ferrata-day1 sign --stage bridge-init --bridge-config` takes;
  params-A.json  vault/script/params/sepolia-v040.template.json filled: lezConfig (its attestationRootId and salt read
                 from config.json's 261-byte preimage), lezConfigId (crown-driver's configId, checked against
                 vault/script/deploy_core.py's config_id), genesisState (rule (A)'s state at T0, as
                 ferrata-bridge-identity computes it), nMin = the channel's key count, tMin = its configuration
                 threshold, postingTimeframe, and _placeholders: every input still unknown.

The vault's address is the deployer's CREATE address at inputs.sepolia.deployerNonce + 3 (deploy.sh's order:
verifier, emergency stop, library, vault, test token). A "PLACEHOLDER: <what>" input becomes sha256 of that text:
never a real value, so a configuration made from one binds nothing that exists. Standard library only.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TEMPLATE = os.path.join(ROOT, "vault", "script", "params", "sepolia-v040.template.json")
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
SEPOLIA = 11155111


def b58_32(s: str) -> str:
    """A LEZ account id (base58 of 32 bytes, as ferrata-bridge-identity decodes it) as 0x and 64 hex digits."""
    n = 0
    for c in s:
        n = n * 58 + B58.index(c)
    return "0x" + n.to_bytes(32, "big").hex()


def word(v: str) -> str:
    v = v.lower()
    if not (v.startswith("0x") and len(v) == 66):
        raise SystemExit(f"not 32 bytes: {v}")
    bytes.fromhex(v[2:])
    return v


def genesis_state(tip_id: int, tip_hash: bytes, keys: list, timeframe: int, config_tip_hash: bytes) -> bytes:
    """deploy/testnet/host/bin/ferrata-bridge-identity's (e2e/crown/identity.py): the checkpoint state at T0."""
    key_set = hashlib.sha256(b"ferrata/keyset/v2" + len(keys).to_bytes(4, "big") + timeframe.to_bytes(4, "big")
                             + b"".join(keys)).digest()
    frontier = hashlib.sha256(b"ferrata/burn-frontier/v1" + bytes(32 * 32)).digest()
    return hashlib.sha256(b"ferrata/lez-state/v1" + tip_id.to_bytes(8, "big") + tip_hash + key_set + config_tip_hash
                          + (0).to_bytes(8, "big") + frontier + (0).to_bytes(8, "big") + b"\x00").digest()


class Inputs:
    def __init__(self, raw: dict):
        self.raw, self.placeholders = raw, []

    def value(self, v, what: str):
        """A placeholder's stand-in (sha256 of its text, as 0x and 64 hex digits), recorded; else the value itself."""
        if isinstance(v, str) and v.startswith("PLACEHOLDER:"):
            self.placeholders.append({"what": what, "text": v[len("PLACEHOLDER:"):].strip()})
            return "0x" + hashlib.sha256(v.encode()).hexdigest()
        return v


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--crown-driver", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--cast", default="cast")
    a = ap.parse_args()
    with open(a.inputs) as f:
        raw = json.load(f)
    if raw.get("mode") != "A":
        raise SystemExit("inputs.mode: this run's vault is rule (A)")
    i = Inputs(raw)
    s = raw["sepolia"]
    # The deployer's transactions before the vault: its own Groth16 verifier (none where the inputs name RISC Zero's
    # deployed one, which vault/script/DeployVault.s.sol then uses), the emergency stop, the registry library.
    first = int(s["deployerNonce"])
    nonce = first + (2 if s.get("groth16Verifier") else 3)
    vault = subprocess.run([a.cast, "compute-address", s["deployer"], "--nonce", str(nonce)], capture_output=True,
                           text=True, check=True).stdout.split()[-1]
    ch = raw["channel"]
    keys = [word(k) for k in ch["keys"]]
    t0_id = i.value(raw["t0"]["id"], "t0.id")
    if isinstance(t0_id, str):  # a placeholder: its stand-in's first 8 bytes as a block number
        t0_id = int(t0_id[2:18], 16) % (1 << 63)
    t0_hash = word(i.value(raw["t0"]["hash"], "t0.hash"))
    config_tip = word(i.value(ch["configTipHash"], "channel.configTipHash"))
    identity = {
        "label": "ferrata testnet041: the public LEZ testnet (LEZ v0.4.1), channel 0404..04",
        "chain": "sepolia",
        "tip": {"id": t0_id, "hash": t0_hash},
        "channel": {"id": word(ch["id"]), "keys": keys, "postingTimeframe": int(ch["postingTimeframe"]),
                    "configTipHash": config_tip},
        "bedrockGenesisId": word(i.value(raw["bedrockGenesisId"], "bedrockGenesisId")),
        "evmChainId": SEPOLIA,
        "attestation": {"account": b58_32(raw["attestation"]["account"]), "imageId": word(raw["attestation"]["imageId"])},
        "bridge": {"header": b58_32(raw["bridge"]["header"]), "imageId": word(raw["bridge"]["imageId"])},
        "instance": {"id": word(i.value(raw["instance"]["id"], "instance.id")),
                     "checkpoint": word(i.value(raw["instance"]["checkpoint"], "instance.checkpoint"))},
    }
    os.makedirs(a.out_dir, exist_ok=True)
    idp = os.path.join(a.out_dir, "identity.json")
    with open(idp, "w") as f:
        json.dump(identity, f, indent=2)
        f.write("\n")
    c = raw["lezControls"]
    fee = c["feeRecipient"]
    env = dict(os.environ, CROWN_ADMIN=word(c["admin"]), CROWN_FREEZE_AUTHORITY=word(c["freezeAuthority"]),
               CROWN_FEE_RECIPIENT=fee if fee.startswith("0x") else b58_32(fee))
    env.pop("FERRATA_UNCAPPED", None)
    env.pop("CROWN_TOKEN_CAP", None)
    env.pop("CROWN_GLOBAL_CAP", None)
    out = subprocess.run([a.crown_driver, "config-id", "--identity", idp, "--vault", vault], capture_output=True,
                         text=True, env=env)
    if out.returncode:
        raise SystemExit(f"crown-driver config-id failed: {out.stderr.strip()}")
    config = json.loads(out.stdout)
    if config["controls"]["feeRecipient"] != env["CROWN_FEE_RECIPIENT"]:
        raise SystemExit("crown-driver ignored CROWN_FEE_RECIPIENT: build it from testnet-041-sepolia (5ccd0af7 or later)")
    with open(os.path.join(a.out_dir, "config.json"), "w") as f:
        json.dump(config, f, indent=2)
        f.write("\n")
    pre = bytes.fromhex(config["preimage"].removeprefix("0x"))
    if len(pre) != 261 or not pre.startswith(b"ferrata/config/v1"):
        raise SystemExit("config.json's preimage is not the 261-byte configId preimage")
    if hashlib.sha256(pre).hexdigest() != config["configId"].removeprefix("0x"):
        raise SystemExit("config.json's configId is not the sha256 of its preimage")
    attestation_root_id, salt = "0x" + pre[197:229].hex(), "0x" + pre[229:261].hex()
    with open(TEMPLATE) as f:
        params = json.load(f)
    params["_source"] = ("deploy/testnet041/make-params.py: vault/script/params/sepolia-v040.template.json filled from "
                         "deploy/testnet041/inputs.json (the public LEZ testnet, rule (A)); lezConfigId is "
                         "crown-driver config-id's configId for config.json")
    params["lezConfig"] = {
        "bedrockGenesisId": identity["bedrockGenesisId"], "channelId": identity["channel"]["id"],
        "bridgeHeader": identity["bridge"]["header"], "bridgeImageId": identity["bridge"]["imageId"],
        "evmChainId": SEPOLIA, "vault": vault, "attestationRootId": attestation_root_id, "salt": salt,
    }
    params["lezConfigId"] = config["configId"]
    params["genesisState"] = "0x" + genesis_state(t0_id, bytes.fromhex(t0_hash[2:]), [bytes.fromhex(k[2:]) for k in keys],
                                                  int(ch["postingTimeframe"]), bytes.fromhex(config_tip[2:])).hex()
    params["nMin"] = len(keys)
    params["tMin"] = int(ch["configurationThreshold"])
    params["postingTimeframe"] = int(ch["postingTimeframe"])
    params["_placeholders"] = i.placeholders
    params["_vault"] = {"address": vault, "deployer": s["deployer"], "nonce": nonce, "firstNonce": first}
    if s.get("groth16Verifier"):
        params["_vault"]["groth16Verifier"] = s["groth16Verifier"]
    sys.path.insert(0, os.path.join(ROOT, "vault", "script"))
    import deploy_core  # noqa: E402  (the owner's deploy tool's configId)
    if deploy_core.config_id(params["lezConfig"]).lower() != params["lezConfigId"].lower():
        raise SystemExit("deploy_core.config_id(lezConfig) is not crown-driver's configId")
    with open(os.path.join(a.out_dir, "params-A.json"), "w") as f:
        json.dump(params, f, indent=2)
        f.write("\n")
    print(json.dumps({"vault": vault, "configId": config["configId"], "genesisState": params["genesisState"],
                      "placeholders": [p["what"] for p in i.placeholders]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
