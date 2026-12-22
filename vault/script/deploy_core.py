"""The checks and the deployment that vault/script/deploy_sepolia.py runs in its Modal container, without Modal, so that
scripts/test_deploy_sepolia.py can run them end to end on a local anvil with a throwaway key.

    run(args, dry, rpc, frm, key, vault_dir=..., logs_root=..., deployer=..., state_dir=..., commit=..., fork_port=...)

The record DeployVault writes lives in vault_dir/deployments (forge reads and writes only there); with `state_dir` (the
Modal Volume) it is restored from there before anything else and copied back, then `commit()`ed, every 15 s while
deploy.sh runs and at the end, so that a stop at any step resumes from the last one.

Before anything is sent (decision D1 (a) of docs/design/risc0-3.1-migration.md, the vault deployed by
vault/script/deploy.sh and DeployVault.s.sol):
  - the signer is `deployer`, the endpoint is chain 11155111, nothing of the deployer's is pending;
  - the programs are RISC Zero 3.1's (docs/image-ids.md; LEZ v0.4.0's in checkpoint/results/lez-0-4-0/): a rule (B)
    program and the rule (A) program of the same block layout (LAYOUTS_31), and the release program; lezConfigId and
    genesisState are set; 1 <= tMin <= nMin; LEZ v0.4.0's programs before internal review F-1 (PRE_F1_LEZ040, 17-word
    journals) are refused: no vault deploys them;
  - the vault deployed is the one the rule (B) program's journal is for: FerrataVaultV040 for LEZ v0.4.0's post-F-1
    programs (journal word 17, the checkpoint-fee recipient), FerrataVault (v5) for the release candidates' programs
    (`vault_contract`; DeployVault.s.sol's FERRATA_VAULT_CONTRACT), and read back from the vault's code;
  - lezConfigId is the hash of the LEZ bridge configuration the params carry (`lezConfig`), and that configuration
    names Sepolia and `expect_vault`: a vault deployed with another zone's configuration could never take a checkpoint;
    its bridge build is a recorded one (LEZ040_BRIDGES or RC_BRIDGES; any other is refused), and LEZ v0.4.0's or
    v0.4.1's exactly when the checkpoint program is v0.4.0's (among the release candidates' layouts the bridge build
    does not tell which: LEZ040_BRIDGES's comment);
  - a freeze authority that is none of 0x0, the deployer and the keyless default of the November vaults; one to three
    watchers, none of them 0x0, the deployer, the keyless default or the freeze authority, no two alike;
  - Δ (`delta`, seconds) not below rule (B)'s design wait, 3,600 s (0: that wait);
  - the vault lands on `expect_vault` (the address the LEZ configuration names): predicted from the deployer's nonce
    and refused unless equal; a contract already there with no record of this tool is refused too;
  - without --dry, a preflight first: the whole deployment on an anvil fork of the same endpoint (every transaction
    simulated on its state, as the deployer, with its real balance); nothing is sent unless it completes and reads back.
After it: every value the deployment promises read back from the chain (verifier, stop, vault, roles, timers, caps).
deploy.sh's environment is an allow-list (no inherited FERRATA_* or PUBNET_* variable, no Secret value).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import threading
import time

CHAIN = "11155111"
# docs/image-ids.md, RISC Zero 3.1 (risc0-zkvm 3.1.0, risc0-build 3.0.7).
IDS_31 = {
    "checkpoint_b": "0xdafa6ab9a26841681fd071b8e4cdfae514371f82902426dc9fb1e2c80d29cda0",
    "checkpoint_b_0_3_5": "0x8917f58e76aa805dedc04fc5e2b70404f5078b66b271ec44aaa0c78d9f5eaf04",
    "checkpoint": "0x7c93425e9b6fedbd0d79092b3a0b6c164b9a6ee250b9e2e89b26a7fadc4497c1",
    "checkpoint_0_3_5": "0x9140ec7479debc9b40529b0805095d4cfdef93a1e0500c6687a1d7ec4d7c42de",
    "release": "0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd",
    # The checkpoint guests for LEZ v0.4.0 zones (checkpoint-core's lez-0-4-0 build; the same RISC Zero 3.1 toolchain)
    # since internal review F-1: journal word 17 is the checkpoint-fee recipient, which only FerrataVaultV040 reads
    # (docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/). A v0.4.0 zone's vault pins these two together, with
    # the same release.
    "checkpoint_b_lez040": "0x839ee9f3080e5061d351ad2abd60615fd362048254a603f0870f3cae809cc61b",
    "checkpoint_lez040": "0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f",
}
# LEZ v0.4.0's checkpoint guests before F-1 (17-word journals: FerrataVault credits a candidate's checkpoint fee to its
# sender, so a cancelled or revoked candidate's seal could be submitted again by anyone; the record
# docs/port-v0.4.0/image-ids/laptop-checkpoint-1337812b/, superseded): refused, never deployed.
PRE_F1_LEZ040 = {
    "checkpoint_b_lez040": "0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f",
    "checkpoint_lez040": "0xfb78cb9317aa041ca732dc5c5c56073d80539bcac1f193cd0bfe05cfd3bc8b53",
}
# FerrataVaultV040's submission (the prover its proof names is an argument), whose selector only that vault's code has.
SUBMIT_WITH_PROVER = ("submitCandidate((uint32,uint32,bytes32,bytes32,bytes32,uint64,uint64,bool,bytes32,uint64,bytes32,"
                      "uint32,uint32),address,bytes)")
# The rule (B) and rule (A) programs of each block layout, by rule (B)'s id: a vault records both (rule (A)'s is unused
# under rule (B)), and a pair taken from two layouts records a vault no zone matches.
LAYOUTS_31 = {
    IDS_31["checkpoint_b"]: (IDS_31["checkpoint"], "Logos Blockchain d480efc6 (LEZ v0.4.0-rc1)"),
    IDS_31["checkpoint_b_0_3_5"]: (IDS_31["checkpoint_0_3_5"], "Logos Blockchain 0.3.5-rc.1 (LEZ v0.4.0-rc3)"),
    IDS_31["checkpoint_b_lez040"]: (IDS_31["checkpoint_lez040"], "LEZ v0.4.0 (Logos Blockchain 0.4.0-rc.2)"),
}
# The bridge program's builds on LEZ v0.4.0 and v0.4.1 (lez/results/v0.4.0/ids-v0.4.0.tsv and
# lez/results/v0.4.1/ids-v0.4.1.tsv, `ferrata_bridge`): a zone whose bridge configuration names one of these runs LEZ
# v0.4.0's generation (a release candidate's build cannot run there, nor these builds on a release candidate), and
# v0.4.1 changes no block layout the v0.4.0 checkpoint programs read (ADR 0067), so only their checkpoint program
# (checkpoint_b_lez040) can read such a zone's blocks; a zone whose configuration names a release candidate's
# recorded build (RC_BRIDGES) runs a release candidate, whose blocks v0.4.0's program cannot read (a build in neither
# set is refused). Among the release candidates the
# bridge build does not tell the block layout (the rc1 builds ran on rc3 zones, e2e/runs/zone-bridge-rc3), so there the
# rule (B) program is the deployer's to match to the zone's node.
LEZ040_BRIDGES = {"0x7e39359d8d447d6e98696a4a64266c0d12aaa2a2bdcfd0a3704545fbbfbc26e0"}
# LEZ v0.4.1's build, kept apart so that what reads LEZ040_BRIDGES alone (deploy/testnet/v040-gates.py, the v0.4.0
# redeploy's gate) still accepts v0.4.0's build only; the pairing rule below takes both generations.
LEZ041_BRIDGES = {"0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c"}
V040_GENERATION_BRIDGES = LEZ040_BRIDGES | LEZ041_BRIDGES
# The bridge program's recorded builds for the release candidates' zones (docs/image-ids.md: `ferrata_bridge_lezfee`, this
# tree's; `ferrata_bridge_b1`, the test network's; `ferrata_bridge_f13`, never deployed; `ferrata_bridge`, the live
# runs'). A configuration naming a build in neither set (a zero placeholder, a damaged digit) names a bridge no zone
# runs: its hash is still lezConfigId, but no checkpoint could ever name this vault.
RC_BRIDGES = {
    "0x9d02d54d56b026079e94c8d9b12db69f3a96b7acccd11283f68e5bc343bfa321",  # ferrata_bridge_lezfee
    "0x847a4336c202269dbc1f46f67e469186e258a185839ed3ce61425ef99ca17515",  # ferrata_bridge_b1
    "0xffb47f6eaec6ef13f49505e5e80209f73d38ea53792e77656994f8069dde7675",  # ferrata_bridge_f13
    "0xccde6171026cedff8e94fc20491b0d6e4fc825f127ce71f77016e2d96d3871dd",  # ferrata_bridge
}
RULE_B_DELTA = 3600  # DeployVault.s.sol RULE_B_DELTA: rule (B)'s design wait, the least this tool deploys
ZERO = "0x" + "0" * 40
ETH = ZERO
UNLIMITED = 2**256 - 1
KEYLESS_LABEL = "ferrata testnet: freeze authority (no key)"  # DeployVault.s.sol's default freeze authority
# The Groth16 verifier behind the stop, by its version and selector (script/DeployVault.s.sol's FERRATA_VERIFIER): RISC
# Zero's own deployed 3.2.0, the first release without a known forgery (GHSA-q269-jqj2-29mg, 15 December 2026,
# docs/decisions/0070-risc-zero-3-2-verifier.md). 3.1.0, which accepts forged proofs, is for rehearsals that replay
# recorded 3.1.0 proofs on a fork (script/fork_deploy.py --verifier 3.1.0); attempt() refuses it for anything sent.
VERIFIERS = {"3.2.0": "0x2f34b762", "3.1.0": "0xe71e6620"}
RISC0_VERIFIER_3_2_0 = "0x1C41Bfb0C782a517B68ac7aD6e737aFE3f85d7d3"
CONFIG_TAG = b"ferrata/config/v1"
CONFIG_KEYS = ("bedrockGenesisId", "channelId", "bridgeHeader", "bridgeImageId", "evmChainId", "vault",
               "attestationRootId", "salt")
ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "USER", "FOUNDRY_DIR", "SVM_HOME", "RUSTUP_HOME",
            "CARGO_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")


class Stop(Exception):
    """A refusal or a failure: nothing more is sent."""


def base_env() -> dict:
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    env["FOUNDRY_DISABLE_NIGHTLY_WARNING"] = "1"
    return env


def _sh(args: list[str], env: dict | None = None, check: bool = True, hide: str = "", cwd: str | None = None) -> str:
    p = subprocess.run(args, capture_output=True, text=True, env=env if env is not None else base_env(), cwd=cwd)
    if check and p.returncode:
        msg = (p.stderr.strip() or p.stdout.strip())[-500:]
        raise Stop(f"{args[0]} {args[1] if len(args) > 1 else ''} failed: " + (msg.replace(hide, "<rpc>") if hide else msg))
    return p.stdout.strip()


def _addr(a: str, what: str) -> str:
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", (a or "").strip()):
        raise Stop(f"{what}: not an address: {a!r}")
    return a.strip()


def config_id(c: dict) -> str:
    """lezConfigId of a LEZ bridge configuration, as ferrata-bridge-core computes it (encoding.rs, config_id_preimage):
    sha256 of "ferrata/config/v1" ‖ bedrockGenesisId ‖ channelId ‖ bridgeHeader ‖ bridgeImageId ‖ evmChainId (uint256)
    ‖ vault (20 bytes) ‖ attestationRootId ‖ salt, 261 bytes."""
    if not isinstance(c, dict) or sorted(c) != sorted(CONFIG_KEYS):
        raise Stop(f"params: lezConfig must hold exactly {', '.join(CONFIG_KEYS)}")

    def h32(k: str) -> bytes:
        if not re.fullmatch(r"0x[0-9a-fA-F]{64}", str(c[k])):
            raise Stop(f"params: lezConfig.{k} is not 32 bytes of hex")
        return bytes.fromhex(str(c[k])[2:])

    chain = c["evmChainId"]
    if isinstance(chain, str) and chain.isdigit():
        chain = int(chain)
    if not isinstance(chain, int) or isinstance(chain, bool) or not 0 < chain < 2**64:
        raise Stop(f"params: lezConfig.evmChainId {c['evmChainId']!r} is not a chain id")
    vault = bytes.fromhex(_addr(str(c["vault"]), "params: lezConfig.vault")[2:])
    pre = (CONFIG_TAG + h32("bedrockGenesisId") + h32("channelId") + h32("bridgeHeader") + h32("bridgeImageId")
           + chain.to_bytes(32, "big") + vault + h32("attestationRootId") + h32("salt"))
    assert len(pre) == 261
    return "0x" + hashlib.sha256(pre).hexdigest()


def _int(text: str) -> int:
    """A cast answer: a decimal, perhaps followed by cast's ' [1e18]' gloss."""
    return int(text.split()[0])


def programs(b: str, ca: str, r: str) -> str:
    """The block layout a deployment's programs read (`b` checkpointImageIdB, `ca` checkpointImageIdA, `r`
    releaseImageId; lower-case hex), or Stop: a RISC Zero 3.1 rule (B) program, the rule (A) program of the same layout
    (LAYOUTS_31), and the release program; never LEZ v0.4.0's programs before F-1 (PRE_F1_LEZ040)."""
    for key, given in (("checkpointImageIdB", b), ("checkpointImageIdA", ca)):
        for name, old in PRE_F1_LEZ040.items():
            if given == old:
                raise Stop(f"{key} {given} is {name} before internal review F-1 (a 17-word journal: the checkpoint fee "
                           "would go to whoever submits a candidate, and anyone could resubmit a cancelled one's seal); "
                           f"LEZ v0.4.0's programs are checkpoint_b_lez040 {IDS_31['checkpoint_b_lez040']} and "
                           f"checkpoint_lez040 {IDS_31['checkpoint_lez040']}, for FerrataVaultV040")
    if b not in LAYOUTS_31:
        raise Stop(f"checkpointImageIdB {b} is not a RISC Zero 3.1 checkpoint_b (docs/image-ids.md, "
                   "checkpoint/results/lez-0-4-0/README.md)")
    if r != IDS_31["release"]:
        raise Stop(f"releaseImageId {r} is not the RISC Zero 3.1 release program {IDS_31['release']}")
    want, layout = LAYOUTS_31[b]
    if ca not in {a for a, _ in LAYOUTS_31.values()}:
        raise Stop(f"checkpointImageIdA {ca} is not a RISC Zero 3.1 checkpoint program (unused under rule B, recorded)")
    if ca != want:
        v040 = IDS_31["checkpoint_lez040"] in (ca, want)
        raise Stop(f"checkpointImageIdA {ca} and checkpointImageIdB {b} are two block layouts' programs: the rule (A) "
                   f"program of {layout} is {want}" + ("; LEZ v0.4.0's programs go together (checkpoint_lez040 and "
                   "checkpoint_b_lez040, checkpoint/results/lez-0-4-0/README.md)" if v040 else ""))
    return layout


def vault_contract(b: str) -> str:
    """The vault for the rule (B) program `b` (lower-case hex): FerrataVaultV040 for LEZ v0.4.0's and v0.4.1's (both
    generations' zones pin the v0.4.0 checkpoint programs, 18-word journals with the prover word 17), FerrataVault for
    the release candidates' (17 words)."""
    return "FerrataVaultV040" if b == IDS_31["checkpoint_b_lez040"] else "FerrataVault"


class Run:
    def __init__(self, a: dict, rpc: str, frm: str, key: tuple[str, str] | None, *, vault_dir: str, logs_root: str,
                 deployer: str, state_dir: str | None = None, commit=None, fork_port: int = 8545):
        self.a, self.rpc, self.frm, self.key = a, rpc, frm, key
        self.vault_dir, self.logs_root, self.deployer = vault_dir, logs_root, deployer
        self.state_dir, self.commit, self.fork_port = state_dir, commit, fork_port
        self.out: list[str] = []
        self.validated_params: dict | None = None  # check() sets it, after its last check passed
        self.validated_roles: tuple | None = None

    def _restore(self) -> None:
        """The record of this name from the Volume (the source of truth between containers), if it holds one."""
        if self.state_dir and pathlib.Path(self.state_dir, f"{self.name}.json").exists():
            self.record.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(pathlib.Path(self.state_dir, f"{self.name}.json"), self.record)

    def _persist(self) -> None:
        """The record to the Volume, then committed."""
        if self.state_dir and self.record.exists():
            os.makedirs(self.state_dir, exist_ok=True)
            tmp = pathlib.Path(self.state_dir, f".{self.name}.json.tmp")
            shutil.copy(self.record, tmp)
            os.replace(tmp, pathlib.Path(self.state_dir, f"{self.name}.json"))
        if self.commit:
            self.commit()

    def say(self, line: str) -> None:
        print(line, flush=True)
        self.out.append(line)

    def cast(self, *x: str, rpc: str | None = None) -> str:
        return _sh(["cast", *x, *(["--rpc-url", rpc] if rpc else [])], hide=self.rpc)

    # ---- checks ---------------------------------------------------------------------------------------------------
    PROGRAM_KEYS = ("checkpointImageIdB", "checkpointImageIdA", "releaseImageId")

    def validate_programs(self, p: dict) -> tuple[str, str, str]:
        """`programs` on the parameters' triple (lower-cased), which then becomes authoritative: kept as `self.programs`
        (immutable) and written back into `p`, and what Forge is given comes from it (`forge_params`)."""
        b, ca, r = (str(p.get(k, "")).lower() for k in self.PROGRAM_KEYS)
        self.layout = programs(b, ca, r)
        self.programs = (b, ca, r)
        for k, v in zip(self.PROGRAM_KEYS, self.programs):
            p[k] = v
        return self.programs

    def forge_params(self) -> dict:
        """A copy of the whole parameter set `check` validated and froze, refused if anything in the working set
        (`self.params`, whose nested lezConfig is mutable too) changed after that: Forge and the read-back take their
        values from this copy only. Before `check` has passed nothing is validated and nothing is handed over."""
        if self.validated_params is None:
            raise Stop("params: not validated (check() has not passed): nothing is sent")
        p = copy.deepcopy(self.validated_params)
        for k, want in zip(self.PROGRAM_KEYS, self.programs):
            if str(self.params.get(k, "")).lower() != want:
                raise Stop(f"params: {k} is {self.params.get(k)}, not the {want} that was validated: nothing is sent")
        if self.params != self.validated_params:
            raise Stop("params: parameters changed after validation: nothing is sent")
        if self.validated_roles is not None and self.validated_roles != self._roles():  # check() sets both
            raise Stop("the freeze authority, watchers, delta, expected vault or verifier changed after validation: nothing "
                       "is sent")
        return p

    def _roles(self) -> tuple:
        """What check() validated beside the parameters, which attempt() hands deploy.sh and read_back compares."""
        return (self.freeze, tuple(self.watchers), self.delta, self.expect, self.verifier)

    def check(self) -> None:
        a, frm, rpc = self.a, self.frm, self.rpc
        if frm.lower() != self.deployer.lower():
            raise Stop(f"ETH_FROM is {frm}, not the vault deployer {self.deployer}")
        chain = self.cast("chain-id", rpc=rpc)
        if chain != CHAIN:
            raise Stop(f"the endpoint is chain {chain}, not Sepolia ({CHAIN})")
        p = self.params = dict(a["params"])
        b, ca, r = self.validate_programs(p)
        for k in ("lezConfigId", "genesisState"):
            if not re.fullmatch(r"0x[0-9a-fA-F]{64}", str(p.get(k, ""))) or int(p[k], 16) == 0:
                raise Stop(f"params: {k} must be the LEZ side's (32 bytes, not zero)")
        n, t = p.get("nMin"), p.get("tMin")
        if not (isinstance(n, int) and isinstance(t, int) and 1 <= t <= n):
            raise Stop(f"params: nMin {n!r}, tMin {t!r}: need 1 <= tMin <= nMin (the zone's key set and threshold)")
        keyless = "0x" + self.cast("keccak", KEYLESS_LABEL)[-40:]
        self.freeze = _addr(a.get("freeze_authority", ""), "--freeze-authority")
        refused = {ZERO: "0x0", frm.lower(): "the deployer", keyless.lower(): "the keyless default freeze authority"}
        if self.freeze.lower() in refused:
            raise Stop(f"decision D1 (a): the freeze authority cannot be {refused[self.freeze.lower()]}: a key someone holds")
        self.watchers = [_addr(w, "--watchers") for w in str(a.get("watchers", "")).split(",") if w.strip()]
        if not 1 <= len(self.watchers) <= 3:
            raise Stop("decision D1 (a): one to three watchers (--watchers, comma-separated)")
        refused[self.freeze.lower()] = "the freeze authority"
        for w in self.watchers:
            if w.lower() in refused:
                raise Stop(f"decision D1 (a): a watcher cannot be {refused[w.lower()]} ({w})")
        if len({w.lower() for w in self.watchers}) != len(self.watchers):
            raise Stop("decision D1 (a): the same watcher twice")
        self.delta = int(a.get("delta") or 0)
        if self.delta and self.delta < RULE_B_DELTA:
            raise Stop(f"--delta {self.delta} s is below rule (B)'s design wait, {RULE_B_DELTA} s (watchers need the time)")
        self.expect = _addr(a.get("expect_vault", ""), "--expect-vault")
        self.verifier = str(a.get("verifier") or "3.2.0")
        if self.verifier not in VERIFIERS:
            raise Stop(f"verifier {self.verifier}: 3.2.0, or 3.1.0 for a rehearsal that replays recorded 3.1.0 proofs")
        c = p.get("lezConfig")
        if c is None:
            raise Stop("params: no lezConfig (the LEZ bridge configuration whose hash is lezConfigId): without it nothing "
                       "shows that lezConfigId names this vault")
        if config_id(c) != str(p["lezConfigId"]).lower():
            raise Stop(f"params: lezConfigId {p['lezConfigId']} is not the hash of lezConfig ({config_id(c)})")
        if int(c["evmChainId"]) != int(CHAIN):
            raise Stop(f"params: lezConfig names chain {c['evmChainId']}, not Sepolia ({CHAIN})")
        if str(c["vault"]).lower() != self.expect.lower():
            raise Stop(f"params: lezConfig names the vault {c['vault']}, not --expect-vault {self.expect}: no checkpoint "
                       "of that configuration could name this vault")
        bridge = str(c.get("bridgeImageId", "")).lower()
        if bridge not in V040_GENERATION_BRIDGES | RC_BRIDGES:
            raise Stop(f"params: lezConfig.bridgeImageId {bridge} is no recorded build of the bridge program (docs/image-ids.md; "
                       "LEZ v0.4.0's and v0.4.1's: lez/results/v0.4.0/ids-v0.4.0.tsv and lez/results/v0.4.1/ids-v0.4.1.tsv): "
                       "a configuration naming it is a typo or a build no record shows, so no checkpoint of a zone we know "
                       "could name this vault's lezConfigId")
        if (bridge in V040_GENERATION_BRIDGES) != (b == IDS_31["checkpoint_b_lez040"]):
            raise Stop(f"params: lezConfig.bridgeImageId {bridge} and checkpointImageIdB {b} are not the same LEZ version's: "
                       f"a zone running LEZ v0.4.0's or v0.4.1's bridge build ({', '.join(sorted(V040_GENERATION_BRIDGES))}) needs "
                       "checkpoint_b_lez040, any other zone a release candidate's checkpoint_b (the vault could never take "
                       "a checkpoint, so its deposits could never leave)")
        self.name = str(a.get("name", ""))
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", self.name) or self.name.startswith("fork-dry-"):
            raise Stop(f"--name {self.name!r}: letters, digits, '.', '_', '-' (and not fork-dry-*)")
        self.say(f"chain {chain}; deployer {frm}; balance {self.cast('balance', '--ether', frm, rpc=rpc)} ETH")
        self.say(f"programs (RISC Zero 3.1): checkpoint_b {b} ({self.layout}), release {r}; lezConfigId "
                 f"{p['lezConfigId']} (= lezConfig's hash; it names chain {CHAIN} and the vault {self.expect}), "
                 f"genesisState {p['genesisState']}, nMin {n}, tMin {t}")
        self.say(f"D1 (a): freeze authority {self.freeze}, watchers {', '.join(self.watchers)}; Δ "
                 f"{self.delta or RULE_B_DELTA} s; the stop's owner renounced before the token registrations")
        self.latest = int(self.cast("nonce", "--block", "latest", frm, rpc=rpc))
        pending = int(self.cast("nonce", "--block", "pending", frm, rpc=rpc))
        if pending != self.latest:
            raise Stop(f"the deployer has a pending transaction (latest nonce {self.latest}, pending {pending}): wait")
        self.record = pathlib.Path(self.vault_dir, "deployments", f"{self.name}.json")
        self._restore()
        rec = json.loads(self.record.read_text()) if self.record.exists() else None
        if rec:
            if rec.get("deployer", "").lower() != frm.lower() or str(rec.get("chainId")) != CHAIN:
                raise Stop(f"the record {self.name} is of another deployer or chain")
            if rec.get("vault") not in (None, ZERO) and rec["vault"].lower() != self.expect.lower():
                raise Stop(f"the record's vault {rec['vault']} is not --expect-vault {self.expect}")
            self.say(f"resuming the record {self.name}: last step {rec.get('lastStep')}, complete {rec.get('complete')}")
        else:
            if self.cast("code", self.expect, rpc=rpc) not in ("0x", ""):
                raise Stop(f"a contract is already at --expect-vault {self.expect} and there is no record {self.name}: "
                           "find the record (the Volume) before anything else is sent")
            names = ["emergency stop", "library FerrataRegistry", f"vault ({vault_contract(self.programs[0])})", "test token"]
            if self.verifier == "3.1.0":  # deployed by this run; 3.2.0 is RISC Zero's own contract
                names.insert(0, "Groth16 verifier 3.1.0")
            else:
                self.say(f"  the Groth16 verifier: RISC Zero's own 3.2.0 at {RISC0_VERIFIER_3_2_0}")
            at_vault = len(names) - 2
            predicted = [self.cast("compute-address", frm, "--nonce", str(self.latest + i)).split()[-1]
                         for i in range(len(names))]
            for i, (n_, x) in enumerate(zip(names, predicted)):
                self.say(f"  nonce {self.latest + i}: {n_} at {x}")
            if predicted[at_vault].lower() != self.expect.lower():
                raise Stop(f"from nonce {self.latest} the vault would be at {predicted[at_vault]}, not --expect-vault "
                           f"{self.expect}: the LEZ configuration must name the address the deployer's nonce gives")
        self.validated_params = copy.deepcopy(p)
        self.validated_roles = self._roles()

    # ---- one attempt: on a fork (dry, or the preflight) or on the endpoint -----------------------------------------
    def attempt(self, dry: bool, label: str) -> dict:
        if not dry and self.verifier != "3.2.0":
            raise Stop(f"{label}: verifier {self.verifier} accepts forged proofs (GHSA-q269-jqj2-29mg): a vault on it is for "
                       "rehearsals on a fork only, nothing is sent")
        rec_name = f"fork-dry-{self.name}" if dry else self.name
        deps = pathlib.Path(self.vault_dir, "deployments")
        deps.mkdir(parents=True, exist_ok=True)
        rec_path = deps / f"{rec_name}.json"
        if dry:  # the fork resumes exactly as the endpoint would: from the record of this name, if there is one
            rec_path.unlink(missing_ok=True)
            if self.record.exists():
                shutil.copy(self.record, rec_path)
        logs = pathlib.Path(self.logs_root, rec_name, time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
        logs.mkdir(parents=True, exist_ok=True)
        (deps / f"{rec_name}.params.json").write_text(json.dumps(self.forge_params()))  # forge may read ./deployments
        env = base_env()
        env.update(FERRATA_MODE="B", FERRATA_GAS_RULE="eip8037", FERRATA_PARAMS=f"deployments/{rec_name}.params.json",
                   ETH_FROM=self.frm, FERRATA_FREEZE_AUTHORITY=self.freeze, FERRATA_WATCHERS=",".join(self.watchers),
                   FERRATA_EXPECT_VAULT=self.expect, FERRATA_OUT=f"deployments/{rec_name}.json",
                   FERRATA_LOG_DIR=str(logs), FERRATA_GAS_MARGIN_PCT="125",
                   FERRATA_VAULT_CONTRACT=vault_contract(self.programs[0]), FERRATA_VERIFIER=self.verifier)
        if self.delta:
            env["FERRATA_DELTA"] = str(self.delta)
        anvil, keydir, stop_commits, committer = None, None, threading.Event(), None
        target = self.rpc
        try:
            if dry:
                # Five blocks behind the head: a load-balanced endpoint may not serve the head yet ("block not found").
                at = max(int(self.cast("block-number", rpc=self.rpc)) - 5, 0)
                anvil = subprocess.Popen(["anvil", "--fork-url", self.rpc, "--fork-block-number", str(at), "--port",
                                          str(self.fork_port), "--silent"], stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, env=base_env())
                target = f"http://127.0.0.1:{self.fork_port}"
                for _ in range(120):
                    if subprocess.run(["cast", "chain-id", "--rpc-url", target], capture_output=True,
                                      env=base_env()).returncode == 0:
                        break
                    time.sleep(0.5)
                else:
                    raise Stop("the fork did not start")
                _sh(["cast", "rpc", "--rpc-url", target, "anvil_impersonateAccount", self.frm])
                if int(self.cast("nonce", self.frm, rpc=target)) != self.latest:
                    raise Stop(f"{label}: the deployer's nonce at block {at} is not its latest {self.latest} (a "
                               "transaction in the last blocks): wait a minute and run the same command again")
                self.say(f"{label}: an anvil fork of the endpoint at block {at}, the deployer impersonated with its real "
                         "balance; nothing is sent to the endpoint")
                env.update(FERRATA_RPC_URL=target, FERRATA_UNLOCKED="1", PUBNET_LAG="0")
            else:
                keydir = tempfile.mkdtemp(prefix="k-")
                os.chmod(keydir, 0o700)
                for fname, data in (("key.json", self.key[0]), ("pw", self.key[1])):
                    fd = os.open(os.path.join(keydir, fname), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w") as f:
                        f.write(data)
                env.update(FERRATA_RPC_URL=self.rpc, ETH_KEYSTORE=os.path.join(keydir, "key.json"),
                           ETH_PASSWORD=os.path.join(keydir, "pw"))
                self.say(f"{label}: signing with the deployer key; every transaction journaled before it leaves")
                if self.state_dir or self.commit:  # the record and the journal reach the Volume while deploy.sh runs
                    def loop():
                        while not stop_commits.wait(15):
                            try:
                                self._persist()
                            except Exception as e:  # noqa: BLE001 (a failed background copy is retried)
                                print(f"(background copy of the record failed: {e})", flush=True)
                    committer = threading.Thread(target=loop, daemon=True)
                    committer.start()
            n0 = int(self.cast("nonce", self.frm, rpc=target))
            t0 = time.time()
            proc = subprocess.run(["bash", "script/deploy.sh"], cwd=self.vault_dir, env=env, capture_output=True, text=True)
            log = (proc.stdout + proc.stderr).replace(self.rpc, "<rpc>")
            (logs / "deploy.txt").write_text(log)
            sent = [line for line in log.splitlines() if line.startswith("FERRATA_SENT")]
            for line in sent:
                self.say("  " + line)
            warnings = sorted({w.strip() for f in logs.glob("deploy-*.log")
                               for w in f.read_text(errors="replace").splitlines() if "warning:" in w})
            for w in warnings:
                self.say("  " + w)
            if proc.returncode:
                self.say(f"deploy.sh stopped (exit {proc.returncode}); its last lines:")
                for line in log.strip().splitlines()[-12:]:
                    self.say("    " + line)
                raise Stop(f"{label}: not complete; nothing more is sent. Look at the lines above, then run the same "
                           "command again (it resumes from the record)")
            for i, line in enumerate(sent):  # explicit nonces: this attempt's transactions, in order, from n0
                h = re.search(r"0x[0-9a-fA-F]{64}", line).group(0)
                n = int(_sh(["cast", "tx", h, "nonce", "--rpc-url", target], hide=self.rpc))
                if n != n0 + i:
                    raise Stop(f"{label}: transaction {h} has nonce {n}, not {n0 + i}")
            rec = json.loads(rec_path.read_text())
            if rec.get("uncapped") is not False or not rec.get("complete"):
                raise Stop(f"{label}: the record says uncapped={rec.get('uncapped')}, complete={rec.get('complete')}")
            self.say(f"{label}: complete in {time.time() - t0:.0f} s, {len(sent)} transaction(s) by this start")
            self.read_back(rec, target, label)
            return rec
        finally:
            stop_commits.set()
            if committer:
                committer.join(timeout=30)
            if anvil:
                anvil.kill()
                anvil.wait()
            if keydir:
                shutil.rmtree(keydir, ignore_errors=True)
            if dry:
                rec_path.unlink(missing_ok=True)
                (deps / f"{rec_name}.params.json").unlink(missing_ok=True)
            if not dry:
                self._persist()

    # ---- what the chain holds ----------------------------------------------------------------------------------
    def read_back(self, rec: dict, rpc: str, label: str) -> None:
        p = self.forge_params()
        g, s, v = rec["groth16Verifier"], rec["emergencyStop"], rec["vault"]
        c = lambda addr, sig, *args: self.cast("call", addr, sig, *args, rpc=rpc)  # noqa: E731
        got = {
            "verifier VERSION": c(g, "VERSION()(string)").strip('"'),
            "verifier SELECTOR": c(g, "SELECTOR()(bytes4)"),
            "stop owner": c(s, "owner()(address)"),
            "stop paused": c(s, "paused()(bool)"),
            "stop verifier": c(s, "verifier()(address)"),
            "vault verifier": c(v, "verifier()(address)"),
            "checkpointImageId": c(v, "checkpointImageId()(bytes32)"),
            # FerrataVaultV040's code alone holds PUSH4 <selector> of SUBMIT_WITH_PROVER in its dispatcher.
            "vault contract": "FerrataVaultV040" if "63" + self.cast("sig", SUBMIT_WITH_PROVER)[2:].lower()
                              in self.cast("code", v, rpc=rpc).lower() else "FerrataVault",
            "releaseImageId": c(v, "releaseImageId()(bytes32)"),
            "lezConfigId": c(v, "lezConfigId()(bytes32)"),
            "genesisState": c(v, "genesisState()(bytes32)"),
            "mode": c(v, "mode()(uint8)"),
            "admin": c(v, "admin()(address)"),
            "freezeAuthority": c(v, "freezeAuthority()(address)"),
            "watchers": [c(v, "watchers(uint256)(address)", str(i)) for i in range(3)],
            "nMin, tMin": (_int(c(v, "nMin()(uint32)")), _int(c(v, "tMin()(uint32)"))),
            "delta, deltaFloor": (_int(c(v, "delta()(uint256)")), _int(c(v, "deltaFloor()(uint256)"))),
            "revokeWindow": _int(c(v, "revokeWindow()(uint256)")),
            "maxFreeze": _int(c(v, "maxFreeze()(uint256)")),
            "minReleaseDelay": _int(c(v, "minReleaseDelay()(uint256)")),
            "releaseCapFloor": _int(c(v, "releaseCapFloor()(uint256)")),
            "feeRecipient": c(v, "feeRecipient()(address)"),
            "globalCap deposit": [_int(x) for x in c(v, "globalCap(uint8)(uint256,uint256,uint256)", "0").splitlines()],
            "globalCap release": [_int(x) for x in c(v, "globalCap(uint8)(uint256,uint256,uint256)", "1").splitlines()],
            "ETH cap deposit": [_int(x) for x in c(v, "tokenCap(address,uint8)(uint256,uint256,uint256)", ETH, "0").splitlines()],
            "ETH cap release": [_int(x) for x in c(v, "tokenCap(address,uint8)(uint256,uint256,uint256)", ETH, "1").splitlines()],
        }
        low = str.lower
        want_watchers = [w.lower() for w in self.watchers] + [ZERO] * (3 - len(self.watchers))
        checks = [
            (f"verifier {self.verifier}, selector {VERIFIERS[self.verifier]}",
             got["verifier VERSION"] == self.verifier and got["verifier SELECTOR"] == VERIFIERS[self.verifier]
             and (self.verifier == "3.1.0" or low(g) == low(RISC0_VERIFIER_3_2_0))),
            ("stop: owner renounced, not paused, wraps the verifier",
             got["stop owner"] == ZERO and got["stop paused"] == "false" and low(got["stop verifier"]) == low(g)),
            ("vault -> stop", low(got["vault verifier"]) == low(s)),
            ("programs, and the vault for their journal",
             low(got["checkpointImageId"]) == self.programs[0] and low(got["releaseImageId"]) == self.programs[2]
             and got["vault contract"] == vault_contract(self.programs[0])),
            ("configuration and genesis", low(got["lezConfigId"]) == low(p["lezConfigId"]) and low(got["genesisState"]) == low(p["genesisState"])),
            ("rule (B), nMin/tMin", got["mode"] == "1" and got["nMin, tMin"] == (p["nMin"], p["tMin"])),
            ("admin = deployer, freeze authority, watchers",
             low(got["admin"]) == low(self.frm) and low(got["freezeAuthority"]) == low(self.freeze)
             and [low(w) for w in got["watchers"]] == want_watchers),
            ("Δ", got["delta, deltaFloor"] == ((self.delta or RULE_B_DELTA),) * 2),
            ("capped", all(cap[0] != UNLIMITED for k, cap in got.items() if "cap" in k.lower() and isinstance(cap, list))
             and got["releaseCapFloor"] > 0),
        ]
        self.say(f"{label}: read back from the chain:")
        for k, val in got.items():
            self.say(f"  {k:22} {val}")
        bad = [name for name, ok in checks if not ok]
        if bad:
            raise Stop(f"{label}: read back, not as deployed: {', '.join(bad)}")
        self.say(f"{label}: {len(checks)} of {len(checks)} checks hold")

    def verify_list(self, rec: dict) -> None:
        n = self.name
        self.say("addresses:")
        for k in ("groth16Verifier", "emergencyStop", "registry", "vault", "token"):
            self.say(f"  {k:16} {rec[k]}")
        self.say("no RISC Zero router: the vault calls the stop, the stop calls the verifier (decision D1 (a))")
        self.say("to verify (from a checkout of this tree, vault/):")
        self.say(f"  the record:  modal volume get ferrata-deploy {n}.json deployments/{n}.json")
        self.say(f"  Sourcify:    FERRATA_FIXTURE=deployments/{n}.json script/sourcify.sh risc0   (RISC Zero's sources)")
        self.say(f"               FERRATA_FIXTURE=deployments/{n}.json FERRATA_PUBLISH_SOURCES=yes script/sourcify.sh vault"
                 "   (publishes this repository's vault sources)")
        self.say(f"               FERRATA_FIXTURE=deployments/{n}.json script/sourcify.sh status")
        self.say("  Etherscan (https://sepolia.etherscan.io): each address above; once Sourcify holds the sources, "
                 "Read Contract shows the values read back above")


def run(a: dict, dry: bool, rpc: str, frm: str, key: tuple[str, str] | None, *, vault_dir: str, logs_root: str,
        deployer: str, state_dir: str | None = None, commit=None, fork_port: int = 8545) -> list[str]:
    """The checks, then --dry: the deployment on a fork; else the preflight on a fork, then the deployment."""
    r = Run(a, rpc, frm, key, vault_dir=vault_dir, logs_root=logs_root, deployer=deployer, state_dir=state_dir,
            commit=commit, fork_port=fork_port)
    r.check()
    if dry:
        rec = r.attempt(True, "--dry")
    else:
        if not key:
            raise Stop("no key: only --dry runs without one")
        r.attempt(True, "preflight")
        rec = r.attempt(False, "deployment")
    r.verify_list(rec)
    return r.out
